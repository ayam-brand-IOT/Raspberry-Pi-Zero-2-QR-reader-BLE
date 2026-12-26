# Rspi_QR_BLE

Servidor BLE GATT para Raspberry Pi (Zero 2 W o 3B+) que lee códigos QR por cámara y los entrega al ESP32 (`tote_inbound` / `tote_outbound`) mediante el protocolo `GET → NOTIFY → ACK`.

Reemplaza al proyecto anterior `QR-Reader-BLE`, manteniendo el mismo contrato BLE para no modificar el firmware del ESP32.

---

## Contrato BLE

| Parámetro | Valor |
|---|---|
| Nombre BLE | `QR-Reader` (configurable) |
| Service UUID | `12345678-1234-1234-1234-123456789abc` |
| Data characteristic | `12345678-1234-1234-1234-123456789abd` — READ + NOTIFY |
| Request characteristic | `12345678-1234-1234-1234-123456789abe` — WRITE |

### Protocolo GET / ACK

```
ESP32 (central)               Pi (peripheral)
     │                              │
     │── write "GET" ─────────────► │
     │                              │ (busca QR en buffer)
     │ ◄──────── notify "TOTE001" ──│   o "NO_QR" si vacío
     │                              │
     │── write "ACK" ─────────────► │  (limpia buffer)
     │                              │
```

- Si el ESP32 no envía `ACK` dentro de `ACK_TIMEOUT_MS` (por defecto 15 s), el QR queda **rearmado** para el siguiente `GET`.
- **QR vencido:** si un tote se va sin que su QR se use (por ejemplo, llenado en modo manual), el siguiente tote no hereda su ID. Un `GET` solo entrega el QR si la cámara lo vio en los últimos `QR_FRESH_MS`; si no, responde `NO_QR` y el ESP32 vuelve a pedir a los 3 s. Además, un QR que nadie ha visto en `QR_TTL_MS` se borra del buffer. Ambos tiempos cuentan desde la última vez que la cámara vio el código, así que un tote quieto frente a la cámara no se vence.
- El ESP32 (`tote_inbound`, desde `net-2.0.10`) hace un `GET` mientras cae el hielo y otro mientras cae el agua. Si ninguno trajo el ID, hace un `GET` cada 3 segundos en `WAITING_TOTE_ID`, como antes. Un QR entregado antes de tiempo también recibe su `ACK` y se borra del buffer. Si se cancela ese ciclo y el tote no se mueve, el lector no vuelve a entregar ese código hasta que salga de la vista ~1.2 s (`QR_DISAPPEAR_RESET_MS`).
- **`PING` → `PONG`:** la estación (firmware `net-2.0.6` o más nuevo) escribe `PING` cada 5 s y el lector responde `PONG` por notify, sin tocar el buffer ni contar como `ACK`. Así la estación distingue un enlace vivo de uno muerto.

### Enlace con la estación

Desde noviembre 2026 el lector cuida que un enlace muerto no deje a la estación sin poder reconectar:

- **Al arrancar** cierra cualquier conexión que quedó de una ejecución anterior (apunta a una aplicación GATT vieja: la estación quedaría "conectada" pero sorda).
- **Enlace silencioso:** si una central conectada no escribe nada (ni el `PING` de cada 5 s) durante `BLE_SILENT_LINK_S` (20 s), el lector la desconecta. Un enlace a medias impide que el lector se anuncie y que la estación lo vuelva a encontrar.
- **Anuncio rápido:** se anuncia cada 100–150 ms (`ADV_MIN_INTERVAL_MS` / `ADV_MAX_INTERVAL_MS`) para que la estación lo encuentre pronto tras perder el enlace.
- **Watchdog de systemd:** si el ciclo BLE deja de avanzar `BLE_WATCHDOG_S` (30 s), el proceso termina y systemd lo reinicia. También sale (y se reinicia) si BlueZ libera el anuncio o si `bluetoothd` se reinicia, para registrar todo de nuevo.

Medido en planta (2026-11-19): tras reiniciar el servicio del lector, la estación vuelve a estar conectada en 12–14 s.

---

## Arquitectura

```
Rspi_QR_BLE/
├── src/rspi_qr_ble/
│   ├── app.py              # Punto de entrada: arranca scanner + servidor BLE
│   ├── config.py           # Settings leídas desde variables de entorno
│   ├── camera_scanner.py   # Captura Picamera2/OpenCV + decodificación zbar en paralelo
│   ├── scan_gate.py        # Deduplicador: evita re-emitir el mismo QR por frames
│   ├── qr_buffer.py        # Buffer thread-safe con lógica de ACK y timeout
│   ├── ble_gatt_server.py  # Servidor GATT sobre BlueZ D-Bus
│   ├── __main__.py
│   └── __init__.py
├── systemd/
│   ├── rspi-qr-ble.service
│   ├── rspi-qr-ble.outbound.conf  # Drop-in: nombre y UUIDs del outbound
│   └── qr-live.service     # Preview en :8081; se turna la cámara con el escáner
├── tools/
│   ├── ble_tester.py       # Simula un cliente BLE (ESP32) desde otra máquina
│   ├── qr_debug_live.py    # Preview MJPEG con el pipeline del servicio
│   └── install_pi.sh       # Instalación completa en la Pi (sudo)
├── tests/
│   ├── test_decode_frame.py
│   ├── test_polarity.py
│   ├── test_qr_buffer.py
│   └── test_scan_gate.py
└── pyproject.toml
```

### Flujo interno

```
CameraScanner (hilo) → ScanGate → QRBuffer.store_scan()
                                        │
BLEServer (GLib MainLoop)               │
  ├─ recibe "GET"  → QRBuffer.request_payload() → notify al central
  └─ recibe "ACK"  → QRBuffer.acknowledge()
                                        │
                        (timeout) → QRBuffer.rearm_if_timed_out()
```

**ScanGate** resuelve el problema de cámara vs. lector UART: la misma etiqueta QR puede estar visible durante cientos de frames. El `ScanGate` solo emite un evento al buffer cuando el código aparece por primera vez, y lo vuelve a habilitar solo después de que desaparece de cámara durante `QR_DISAPPEAR_RESET_MS`.

---

## Diagnóstico de reinicios

El instalador de diagnóstico guarda el journal en la microSD y registra cada
minuto el identificador del arranque, uptime, memoria, temperatura, indicadores
de alimentación/frecuencia, contadores WiFi y estado de sincronización del reloj.
Se instala de forma independiente con Python del sistema.

```bash
sudo bash tools/install_boot_diagnostics.sh
sudo /usr/local/sbin/tote-boot-diagnostics report
```

El journal tiene un límite de 100 MiB, reserva 256 MiB de espacio libre y conserva
como máximo 14 días, sujeto al espacio disponible. Sincroniza cada 30 segundos.
El instalador verifica que la primera muestra se haya guardado en disco.
Para revisar el último arranque después de un reinicio, usar el comando `report`.
Para consultar las muestras actuales o el temporizador, ejecutar

```bash
journalctl -t tote-boot-health -b -n 10 -o cat
systemctl status tote-boot-health.timer
```

Un apagado brusco puede perder las últimas muestras. El final del journal y las
muestras previas ayudan a investigar cortes, bloqueos, problemas de alimentación
y solicitudes de reinicio. La causa exacta depende de la evidencia conservada.
El diagnóstico también enumera archivos de fallo persistente en `pstore` cuando
el kernel y el hardware los proporcionan. Los registros anteriores a la
instalación que estaban únicamente en RAM se perdieron al reiniciar.

## Health de la cámara (`tote-cam-health`)

Un servicio aparte toma una muestra cada minuto del estado de la Pi. La guarda
en la microSD y la manda al backend, donde sale en `GET /api/stations/health`
(campo `cameras`).

| Qué | De dónde |
|---|---|
| Enlace BLE con la estación: dirección conectada y desde cuándo, si se anuncia, último `GET` / `PING` / `ACK`, último QR entregado, conexiones y desconexiones | Archivo de estado del lector |
| Cámara: si corre, fps, último QR visto, errores | Archivo de estado del lector |
| Buffer: QR guardado, esperando `ACK` | Archivo de estado del lector |
| Temperatura, under-voltage / throttling (`vcgencmd get_throttled`), RAM, microSD, carga, reloj sincronizado | Sistema |
| WiFi: SSID, AP (BSSID), canal, señal, bitrate, reintentos y fallos de envío, IP | `iw` |
| Ping (pérdida, latencia, **respuestas duplicadas**) al router, al servidor y a la estación ESP32 de esta cámara | `ping` |
| Servicios `rspi-qr-ble`, `qr-live`, `bluetooth` (activo y reinicios) y adaptador Bluetooth | `systemctl`, BlueZ |

Cada muestra trae un `status` (`ok` / `warn` / `fail`) y la lista de problemas
con un código fijo. Algunos ejemplos: `ble_no_station` (la estación no está
enlazada por BLE), `camera_no_frames`, `preview_running` (el preview `qr-live`
tiene la cámara), `under_voltage`, `temp_high`, `wifi_roamed`,
`gateway_duplicates` (respuestas duplicadas: posible bucle en la red) y
`station_unreachable`. La lista completa está en `evaluate()` de
`tools/cam_health.py`.

**Cómo funciona.** El lector escribe su estado cada 5 s en
`/dev/shm/rspi-qr-ble-status.json`. Como está en RAM, no gasta la microSD.
`tools/cam_health.py` corre con el Python del sistema y solo usa la librería
estándar, así que sigue reportando aunque el venv del lector esté roto. Guarda
`~/.local/state/tote-cam-health/latest.json` y `history.jsonl`: una línea
compacta por minuto, con rotación a 2 MB × 5 archivos, unas dos semanas. Al
journal solo escribe **cuando cambia** la lista de problemas, así que
`journalctl -t tote-cam-health` se lee como una línea de tiempo.

```bash
bash tools/install_cam_health.sh inbound         # o outbound. Sin sudo: servicio de usuario (systemctl --user)
sudo bash tools/install_cam_health.sh inbound    # con sudo: servicio del sistema; install_pi.sh ya lo llama
python3 tools/cam_health.py show                 # última muestra + cambios recientes
python3 tools/cam_health.py once                 # muestra nueva ahora (no guarda ni envía)
journalctl -t tote-cam-health --since today      # cuándo empezó y terminó cada problema
```

Desde cualquier equipo de la red, sin entrar a la Pi:
`curl http://10.20.30.100:3000/api/cameras/health?history=60`. Muestra la
última muestra completa de cada cámara y la última hora compacta. Si una Pi
deja de reportar 3 minutos, el backend la marca `fail` con `no_reports`.

| Variable | Default | Descripción |
|---|---|---|
| `CAM_ROLE` | `inbound` | Nombre con el que reporta (lo pone el instalador) |
| `STATION_IP` | `192.168.100.21` / `.22` | ESP32 al que también se hace ping (lo pone el instalador; vacío = no) |
| `HEALTH_INTERVAL_S` | `60` | Segundos entre muestras |
| `HEALTH_URL` | `http://10.20.30.100:3000/api/cameras/health` | A dónde se envía; vacío = solo local |
| `HEALTH_SERVER` | `10.20.30.100` | Servidor al que se hace ping |
| `STATUS_FILE` / `STATUS_INTERVAL_S` | `/dev/shm/rspi-qr-ble-status.json` / `5` | Archivo de estado del lector (lo usan el lector y el servicio) |

Se pueden poner en el `.env` del repo, igual que las del lector.

## Variables de entorno

Todas tienen valor por defecto. En producción se configuran en el unit de systemd o, para ajustes de una sola Pi sin `sudo`, en el archivo `Rspi_QR_BLE/.env` (líneas `CLAVE=valor`; otra ruta con `RSPI_QR_BLE_ENV`). Lo que ya venga en el entorno del servicio gana sobre el `.env`. Tras cambiar el `.env` hay que reiniciar el servicio: como corre con el usuario de la Pi, basta con `kill <MainPID>` (`systemctl show -p MainPID --value rspi-qr-ble`) y systemd lo levanta otra vez (`Restart=always`).

| Variable | Default | Descripción |
|---|---|---|
| `BLE_DEVICE_NAME` | `QR-Reader` | Nombre BLE anunciado. Outbound: `QR-Reader-OUT` (ver *Inbound y outbound*) |
| `BLE_SERVICE_UUID` | `12345678-...abc` | UUID del servicio GATT |
| `BLE_QR_DATA_CHAR_UUID` | `12345678-...abd` | UUID de la characteristic de datos |
| `BLE_QR_REQ_CHAR_UUID` | `12345678-...abe` | UUID de la characteristic de request |
| `ACK_TIMEOUT_MS` | `15000` | Ms sin ACK antes de rearmar el QR |
| `QR_FRESH_MS` | `5000` | Un `GET` solo recibe el QR si la cámara lo vio en estos ms; si no, `NO_QR`. `0` = desactivado |
| `QR_TTL_MS` | `180000` | Borra del buffer un QR que nadie ha visto en estos ms. `0` = desactivado |
| `SCAN_INTERVAL_MS` | `0` | Pausa extra entre frames (ms). La captura ya espera el siguiente frame de la cámara |
| `DECODE_WORKERS` | `2` | Hilos decodificando en paralelo; ver *Rendimiento* |
| `QR_DECODER` | `auto` | `auto` (zbar si está, si no OpenCV), `zbar` u `opencv`. Nombrar uno explícitamente falla al arrancar si no está instalado |
| `QR_TRY_INVERTED` | `1` | Leer también etiquetas blanco sobre negro. La polaridad alterna por frame y se queda fija al leer: sin decodificación extra |
| `QR_DETECT_MULTI` | `0` | Buscar varios QR por frame. ~1.8× más caro y OpenCV 4.10 truena en él con frames reales |
| `QR_DISAPPEAR_RESET_MS` | `1200` | Ms sin ver el QR para considerarlo nuevo |
| `CAMERA_WIDTH` | `640` | Resolución horizontal de captura |
| `CAMERA_HEIGHT` | `480` | Resolución vertical de captura (720p da 1.3 fps en la Zero 2 W) |
| `CAMERA_INDEX` | `0` | Índice de cámara OpenCV (solo si `CAMERA_BACKEND=opencv`) |
| `CAMERA_BACKEND` | `picamera2` | `picamera2` (Pi CSI, captura YUV420) o `opencv` (USB/webcam) |
| `ADV_MIN_INTERVAL_MS` / `ADV_MAX_INTERVAL_MS` | `100` / `150` | Intervalo de anuncio BLE. `0` = el de BlueZ |
| `BLE_WATCHDOG_S` | `30` | Segundos sin avanzar el ciclo BLE antes de salir para que systemd reinicie |
| `BLE_SILENT_LINK_S` | `20` | Desconecta una central que no escribe nada (ni `PING`) en estos segundos. `0` = desactivado |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |

---

## Rendimiento

Mismo pipeline que `../Rspi_QR_ESPNOW`, medido ahí en la Pi Zero 2 W + OV5647
(`cam-inbound`): zbar tarda ~64 ms por frame de 640×480, así que un solo hilo
llega a ~15 fps. zbar corre en C y suelta el GIL, de modo que `DecodePipeline`
reparte los frames entre `DECODE_WORKERS` hilos y devuelve los resultados en
orden de captura (`ScanGate` y `PolarityPlanner` dependen de ese orden). Cada
hilo tiene su propio decodificador: el de OpenCV no es thread-safe. La captura
pide YUV420 y entrega el plano Y, que ya es la imagen en gris que quiere zbar.

| Pipeline (QR a la vista) | fps | CPU (de 400%) |
|---|---|---|
| Antes (ESPNOW): RGB888, 2 × `cvtColor`, zbar, sleep de 40 ms | 8.8 | — |
| YUV + zbar, 1 hilo | 13.2 | 117% |
| **YUV + zbar, 2 hilos (default)** | **26** | **218%** |

La versión anterior de este repo era más lenta que la primera fila: OpenCV
(~3.4× más lento que zbar), 1280×720 y 120 ms de sleep por frame.

Dos hilos alcanzan los 30 fps del sensor y dejan dos núcleos para BlueZ.
`import cv2` congela el proceso ~6 s con el GIL tomado, por eso `app.main()`
lo carga antes de arrancar cualquier hilo.

---

## Despliegue en Raspberry Pi (Zero 2 W / 3B+)

Probado en Raspberry Pi OS Bookworm y en Debian/Raspbian 13 (trixie) con cámara
CSI y Bluetooth integrado.

### Instalación rápida

Copiar el repo a la Pi (por ejemplo `~/Tote/Rspi_QR_BLE`) y correr:

```bash
sudo bash tools/install_pi.sh             # inbound
sudo bash tools/install_pi.sh outbound    # outbound
```

Hace los pasos 1–6 de abajo para el usuario que llamó a `sudo` y desde donde
esté el repo, e instala también `qr-live`. Se puede volver a correr.

### Inbound y outbound

Cada puerta tiene su propio nombre y UUIDs, para que el ESP32 outbound nunca se
empareje con el lector inbound:

| Variable | Inbound (default) | Outbound |
|---|---|---|
| `BLE_DEVICE_NAME` | `QR-Reader` | `QR-Reader-OUT` |
| `BLE_SERVICE_UUID` | `12345678-1234-1234-1234-123456789abc` | `12345678-1234-1234-1234-223456789abc` |
| `BLE_QR_DATA_CHAR_UUID` | `12345678-1234-1234-1234-123456789abd` | `12345678-1234-1234-1234-223456789abd` |
| `BLE_QR_REQ_CHAR_UUID` | `12345678-1234-1234-1234-123456789abe` | `12345678-1234-1234-1234-223456789abe` |

Outbound los recibe de `systemd/rspi-qr-ble.outbound.conf`, que el instalador
pone como drop-in en `/etc/systemd/system/rspi-qr-ble.service.d/outbound.conf`;
con el rol inbound lo quita. Para ver qué valores tiene el servicio:
`systemctl show rspi-qr-ble -p Environment`.

Despliegues actuales (diciembre 2026):

| Host | Usuario | Hardware | Notas |
|---|---|---|---|
| `cam-inbound` | `tristan` | Raspberry Pi 3B+ con OV5647 (desde 2026-11-25; antes Zero 2 W, misma microSD) | `.env` con `QR_FRESH_MS=5000` y `QR_TTL_MS=180000` (los mismos valores por defecto que usa outbound; caducidad activada el 2026-12-01). WiFi CFPP-Iot fijado al AP `EC:1B:5F:82:57:61` (canal 11) |
| `cam-outbound` | `cam` | Raspberry Pi Zero 2 W con OV5647 | Sin `.env`: usa los valores por defecto |

Desde el 2026-12-22, en las dos Pi `~/Tote/Rspi_QR_BLE` es un checkout de git de la rama `fix/stale-qr-buffer`. Antes era una copia de archivos. Para actualizar, hay que entrar a la Pi y hacer:

1. `git pull`.
2. Reiniciar el lector, solo si cambió `src/`: `kill $(systemctl show -p MainPID --value rspi-qr-ble)`.
3. Reiniciar el servicio de health, solo si cambió `tools/cam_health.py`: `systemctl --user restart tote-cam-health`.

Ninguno de estos pasos necesita `sudo`. En las dos Pi `tote-cam-health` corre como servicio de usuario.

### Cambiar la Pi de un lector

Se puede pasar la microSD a otra Pi, pero **la dirección Bluetooth cambia** con el hardware. La estación guarda la dirección del último lector con el que conectó y la intenta primero:

- Con firmware **`net-2.0.9` o más nuevo** no hay que hacer nada: si nadie contesta en esa dirección, la estación escanea por nombre/UUID, encuentra la Pi nueva en segundos y guarda su dirección. Se ve en `GET /api/stations/health` como `ble_scan_found addr=… known=…` y luego `ble_up … via=scan`; el heartbeat muestra la dirección guardada en `ble_addr`.
- Con firmware anterior la estación se queda intentando la dirección vieja (sale como `ble_setup_failed discovery timeout`) y no se recupera sola. Actualizar el firmware de la estación.

Para ver la dirección de la Pi: `hciconfig hci0` (`BD Address`).


### Instalación paso a paso

### 1. Dependencias del sistema

```bash
sudo apt update
sudo apt install -y \
  bluetooth bluez bluez-tools \
  python3-dbus python3-gi python3-opencv python3-picamera2 \
  python3-venv libzbar0
```

### 2. Verificaciones previas

```bash
# Cámara
rpicam-hello -t 3000

# Bluetooth
bluetoothctl show
```

### 3. Habilitar modo experimental en BlueZ

Necesario para registrar un GATT server y advertisement personalizados.

```bash
sudo systemctl edit bluetooth
```

Añadir:

```ini
[Service]
ExecStart=
ExecStart=/usr/libexec/bluetooth/bluetoothd -E
```

```bash
sudo systemctl daemon-reload
sudo systemctl restart bluetooth
```

### 4. Instalar el paquete

```bash
cd /home/pi/Tote/Rspi_QR_BLE
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e ".[zbar]"
```

### 5. Probar manualmente

```bash
python -m rspi_qr_ble
```

Para el canal outbound:

```bash
BLE_DEVICE_NAME=QR-Reader-OUT \
BLE_SERVICE_UUID=12345678-1234-1234-1234-223456789abc \
BLE_QR_DATA_CHAR_UUID=12345678-1234-1234-1234-223456789abd \
BLE_QR_REQ_CHAR_UUID=12345678-1234-1234-1234-223456789abe \
python -m rspi_qr_ble
```

### 6. Instalar como servicio systemd

```bash
sudo cp systemd/rspi-qr-ble.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rspi-qr-ble.service

# Solo outbound:
sudo mkdir -p /etc/systemd/system/rspi-qr-ble.service.d
sudo cp systemd/rspi-qr-ble.outbound.conf /etc/systemd/system/rspi-qr-ble.service.d/outbound.conf
sudo systemctl daemon-reload && sudo systemctl restart rspi-qr-ble
```

Si el usuario no es `pi`, ajustar `User=` y las rutas de la unidad; el
instalador ya lo hace.

Verificar:

```bash
sudo systemctl status rspi-qr-ble
journalctl -u rspi-qr-ble -f
```

---

## Herramientas de desarrollo

### `tools/ble_tester.py` — Simula el cliente ESP32

Conecta como central BLE, envía `GET` y muestra la respuesta. Útil para validar el servidor sin necesidad del hardware ESP32.

```bash
pip install bleak>=0.22
python tools/ble_tester.py
```

### `tools/qr_debug_live.py` — Stream visual de detección QR

Muestra en tiempo real el overlay de detección (recuadro, texto decodificado),
los fps de decodificación, el % de cuadros que leen, la nitidez (varianza del
Laplaciano: girar el lente hasta que llegue al máximo) y el brillo medio.

Usa el mismo pipeline que el servicio (YUV420, zbar, `DecodePipeline` en
`--workers` hilos, polaridad alterna, mismos `CAMERA_*` / `DECODE_WORKERS`), así
que lo que lee el preview es lo que lee producción, a la misma velocidad: 30 fps
en la Pi Zero 2 W de `cam-inbound`. Dibujar y comprimir el JPEG va en otro hilo,
limitado por `--stream-fps` (12); si la imagen se atrasa por Wi-Fi, bajar
`--stream-quality` (50) o usar `--stream-scale 0.75`. El decodificador siempre ve
el cuadro completo.

### Como servicio: `qr-live`

Solo un proceso puede tener la cámara, así que el preview y el escáner se turnan:

```bash
sudo systemctl start qr-live    # detiene rspi-qr-ble (Conflicts=) y abre :8081
sudo systemctl stop qr-live     # vuelve a arrancar rspi-qr-ble solo
```

`qr-live` nunca se habilita: un reinicio siempre regresa al escáner, y si el
preview se cae o se detiene, `ExecStopPost` vuelve a poner el escáner en
producción. `tools/install_pi.sh` instala las dos unidades.

A mano, desde laptop/navegador:

```bash
python tools/qr_debug_live.py --backend picamera2 --mode mjpeg --port 8081
# Abrir en navegador: http://<IP_DE_LA_PI>:8081
```

Ventana local (si hay monitor conectado a la Pi):

```bash
python tools/qr_debug_live.py --backend picamera2 --mode window
# Pulsar 'q' para salir
```

---

## Tests

```bash
pip install pytest
pytest tests/
```

Los tests cubren la lógica pura, sin hardware: `QRBuffer`, `ScanGate`, el enlace BLE, el archivo de estado (`test_status.py`) y los parsers y reglas del servicio de health (`test_cam_health.py`).

---

## Notas de campo

- El ajuste más crítico en producción es el enfoque/exposición de la cámara y la iluminación del área de escaneo.
- Si BlueZ rechaza el registro del GATT, revisar que el flag `-E` esté activo (`journalctl -u bluetooth`).
- El usuario que corre el servicio debe pertenecer al grupo `bluetooth` para acceder al D-Bus del sistema.
