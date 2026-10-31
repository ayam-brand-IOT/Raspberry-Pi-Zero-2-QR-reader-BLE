#!/usr/bin/env python3
"""
Vista en vivo para ajustar la camara, con el mismo pipeline que el servicio.

La version anterior capturaba en RGB888, decodificaba con OpenCV en un solo
hilo, probaba ambas polaridades en cada cuadro vacio y comprimia un JPEG por
cuadro: unos 1.3 fps en la Pi Zero 2 W, demasiado lento para enfocar. Ahora
usa la captura YUV420 (plano Y), zbar, PolarityPlanner y DecodePipeline del
servicio: lo que se ve es lo que el servicio lee, a la velocidad a la que lo
lee. Dibujar y comprimir el JPEG va en otro hilo y limitado aparte
(--stream-fps): hecho en el hilo de captura bajaba de 26 a 15 fps, y la
decodificacion es justo lo que se esta midiendo.

Ademas del QR, la imagen muestra lo que sirve para ajustar: el porcentaje de
cuadros que leen, la nitidez (varianza del Laplaciano: subir al enfocar) y el
brillo medio.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
from collections import deque
from http import server
from typing import Deque, Optional, Sequence, Tuple

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from rspi_qr_ble.camera_scanner import (  # noqa: E402
    DecodePipeline, PolarityPlanner, _OpenCVCapture, _Picamera2Capture,
)
from rspi_qr_ble.config import Settings  # noqa: E402


LOG = logging.getLogger("qr_debug_live")

Detection = Tuple[str, np.ndarray]


# ── Decodificador que tambien devuelve donde esta el QR ──────────────────────

class _LocatingDecoder:
    """
    Igual que los decodificadores del servicio, pero devuelve tambien el
    poligono del simbolo para dibujarlo. Uno por hilo, como en el servicio:
    el QRCodeDetector de OpenCV no es thread-safe.
    """

    def __init__(self, preference: str) -> None:
        self._pyzbar = None
        if preference in ("auto", "zbar"):
            try:
                from pyzbar import pyzbar
                self._pyzbar = pyzbar
                self._symbols = [pyzbar.ZBarSymbol.QRCODE]
            except ImportError:
                if preference == "zbar":
                    raise
        if self._pyzbar is None:
            self._detector = cv2.QRCodeDetector()
        self.name = "zbar" if self._pyzbar is not None else "OpenCV"

    def __call__(self, frame) -> Optional[Detection]:
        gray = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if self._pyzbar is not None:
            for result in self._pyzbar.decode(gray, symbols=self._symbols):
                text = result.data.decode("utf-8", errors="replace").strip()
                if text:
                    return text, np.array([(p.x, p.y) for p in result.polygon], dtype=np.int32)
            return None
        try:
            text, points, _straight = self._detector.detectAndDecode(gray)
        except cv2.error as exc:   # OpenCV 4.10 lanza asserts con cuadros raros
            LOG.debug("detectAndDecode fallo en este cuadro: %s", exc)
            return None
        text = (text or "").strip()
        if text and points is not None:
            return text, np.rint(points.reshape(-1, 2)).astype(np.int32)
        return None


# ── Metricas y dibujo ────────────────────────────────────────────────────────

class Meter:
    """fps y porcentaje de lectura sobre los ultimos cuadros decodificados."""

    def __init__(self, window: int = 60) -> None:
        self._stamps: Deque[float] = deque(maxlen=window)
        self._hits: Deque[bool] = deque(maxlen=window)

    def add(self, hit: bool) -> None:
        self._stamps.append(time.monotonic())
        self._hits.append(hit)

    @property
    def fps(self) -> float:
        if len(self._stamps) < 2:
            return 0.0
        return (len(self._stamps) - 1) / max(self._stamps[-1] - self._stamps[0], 1e-6)

    @property
    def read_rate(self) -> float:
        return 100.0 * sum(self._hits) / len(self._hits) if self._hits else 0.0


def _render(frame, detection: Optional[Detection], meter: Meter,
            last_code: Optional[str], last_code_at: float, scale: float = 1.0) -> np.ndarray:
    gray = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    #  A media resolucion: cuesta la cuarta parte y sigue subiendo al enfocar.
    #  Siempre sobre el cuadro completo, aunque la vista vaya reducida.
    sharpness = cv2.Laplacian(cv2.pyrDown(gray), cv2.CV_16S).var()
    brightness = float(gray.mean())
    if scale != 1.0:
        frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    image = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR) if frame.ndim == 2 else frame.copy()

    if detection is not None:
        polygon = np.rint(detection[1] * scale).astype(np.int32)
        cv2.polylines(image, [polygon], True, (0, 255, 0), 3)

    def text(line: str, y: int, color) -> None:
        cv2.putText(image, line, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(image, line, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)

    text(f"{meter.fps:4.1f} fps   lectura {meter.read_rate:3.0f}%", 24, (0, 200, 255))
    text(f"nitidez {sharpness:6.0f}   brillo {brightness:3.0f}/255", 50, (0, 200, 255))
    if detection is not None:
        text(f"QR: {detection[0]}", 76, (0, 255, 0))
    elif last_code is not None:
        text(f"ultimo QR: {last_code} (hace {time.monotonic() - last_code_at:.1f}s)", 76, (0, 0, 255))
    return image


# ── Servidor MJPEG ───────────────────────────────────────────────────────────

class FrameStore:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._jpeg: Optional[bytes] = None
        self._sequence = 0

    def update(self, jpeg: bytes) -> None:
        with self._condition:
            self._jpeg = jpeg
            self._sequence += 1
            self._condition.notify_all()

    def wait_next(self, last_sequence: int, timeout_s: float = 2.0) -> Tuple[Optional[bytes], int]:
        with self._condition:
            if self._sequence == last_sequence:
                self._condition.wait(timeout=timeout_s)
            return self._jpeg, self._sequence


class MjpegHandler(server.BaseHTTPRequestHandler):
    frame_store: FrameStore

    def do_GET(self) -> None:  # pragma: no cover - runtime path
        if self.path in ("/", "/index.html"):
            body = (
                "<html><body style='background:#111;color:#ddd;font-family:monospace;'>"
                "<h3>QR Debug Live</h3>"
                "<img src='/stream.mjpg' style='max-width:100%;height:auto;'/>"
                "</body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path != "/stream.mjpg":
            self.send_error(404)
            return

        self.send_response(200)
        self.send_header("Age", "0")
        self.send_header("Cache-Control", "no-cache, private")
        self.send_header("Pragma", "no-cache")
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()

        last_sequence = -1
        try:
            while True:
                frame, sequence = self.frame_store.wait_next(last_sequence)
                if frame is None or sequence == last_sequence:
                    continue
                last_sequence = sequence
                self.wfile.write(b"--frame\r\n")
                self.wfile.write(b"Content-Type: image/jpeg\r\n")
                self.wfile.write(f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii"))
                self.wfile.write(frame)
                self.wfile.write(b"\r\n")
        except (BrokenPipeError, ConnectionResetError):
            return

    def log_message(self, fmt, *args) -> None:  # pragma: no cover - avoid noisy HTTP logs
        LOG.debug("HTTP: " + fmt, *args)


class Renderer:
    """
    Dibuja y comprime en su propio hilo el cuadro mas reciente. Si se atrasa,
    los cuadros intermedios se descartan: la vista puede saltarse cuadros, la
    decodificacion no.

    El limite real suele ser el WiFi, no la Pi: en CFPP-Iot la Pi Zero 2 W
    entrega ~390 KB/s a una laptop, y un cuadro de 640x480 a calidad 80 pesa
    ~38 KB (4 fps). A calidad 50 pesa ~21 KB; a 0.75 de escala, ~14 KB.
    """

    def __init__(self, frame_store: FrameStore, meter: Meter, fps: float, window: bool,
                 quality: int, scale: float) -> None:
        self._store = frame_store
        self._meter = meter
        self._interval_s = 1.0 / max(fps, 0.5)
        self._quality = quality
        self._scale = scale
        self._window = window
        self._condition = threading.Condition()
        self._latest: Optional[tuple] = None
        self._stopped = False
        self.quit_requested = False
        self._thread = threading.Thread(target=self._run, name="qr-render", daemon=True)
        self._thread.start()

    def offer(self, frame, detection, last_code, last_code_at) -> None:
        with self._condition:
            self._latest = (frame, detection, last_code, last_code_at)
            self._condition.notify()

    def stop(self) -> None:
        with self._condition:
            self._stopped = True
            self._condition.notify()
        self._thread.join(timeout=2.0)

    def _run(self) -> None:  # pragma: no cover - runtime path
        while True:
            with self._condition:
                while self._latest is None and not self._stopped:
                    self._condition.wait()
                if self._stopped:
                    return
                item, self._latest = self._latest, None
            started = time.monotonic()
            image = _render(item[0], item[1], self._meter, item[2], item[3], self._scale)
            ok, jpeg = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), self._quality])
            if ok:
                self._store.update(jpeg.tobytes())
            if self._window:
                cv2.imshow("QR Debug Live", image)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    self.quit_requested = True
            time.sleep(max(0.0, self._interval_s - (time.monotonic() - started)))


def _run_http_server(host: str, port: int, frame_store: FrameStore):  # pragma: no cover - runtime path
    class _Handler(MjpegHandler):
        pass

    _Handler.frame_store = frame_store
    httpd = server.ThreadingHTTPServer((host, port), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    LOG.info("Preview web: http://%s:%d", host, port)
    return httpd


# ── Main ─────────────────────────────────────────────────────────────────────

def main() -> None:  # pragma: no cover - runtime path
    defaults = Settings()
    parser = argparse.ArgumentParser(description="Vista en vivo para ajustar la camara, con el pipeline del servicio.")
    parser.add_argument("--backend", choices=["picamera2", "opencv"], default=defaults.camera_backend)
    parser.add_argument("--width", type=int, default=defaults.camera_width)
    parser.add_argument("--height", type=int, default=defaults.camera_height)
    parser.add_argument("--camera-index", type=int, default=defaults.camera_index)
    parser.add_argument("--decoder", choices=["auto", "zbar", "opencv"], default=defaults.qr_decoder)
    parser.add_argument("--workers", type=int, default=defaults.decode_workers,
                        help="hilos de decodificacion (como DECODE_WORKERS)")
    parser.add_argument("--no-invert", action="store_true",
                        help="no probar etiquetas blanco sobre negro (como QR_TRY_INVERTED=0)")
    parser.add_argument("--stream-fps", type=float, default=12.0,
                        help="cuadros por segundo que se comprimen y envian; la decodificacion no se limita")
    parser.add_argument("--stream-quality", type=int, default=50,
                        help="calidad JPEG de la vista; bajarla si la red no da")
    parser.add_argument("--stream-scale", type=float, default=1.0,
                        help="escala de la vista (p. ej. 0.75); la decodificacion usa el cuadro completo")
    parser.add_argument("--mode", choices=["window", "mjpeg"], default="mjpeg")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, str(args.log_level).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    settings = Settings(camera_backend=args.backend, camera_width=args.width,
                        camera_height=args.height, camera_index=args.camera_index)
    capture = _Picamera2Capture(settings) if args.backend == "picamera2" else _OpenCVCapture(settings)
    decoders: Sequence[_LocatingDecoder] = [_LocatingDecoder(args.decoder) for _ in range(max(args.workers, 1))]
    pipeline = DecodePipeline(decoders, PolarityPlanner(not args.no_invert))

    frame_store = FrameStore()
    httpd = _run_http_server(args.host, args.port, frame_store) if args.mode == "mjpeg" else None
    LOG.info("Debug QR en vivo: %s %dx%d, %s en %d hilo(s), invertidos %s",
             args.backend, args.width, args.height, decoders[0].name, len(decoders),
             "no" if args.no_invert else "si")

    # Los resultados salen en orden de captura, asi que cada uno corresponde
    # al cuadro mas viejo que sigue en vuelo.
    in_flight: Deque[np.ndarray] = deque()
    meter = Meter()
    renderer = Renderer(frame_store, meter, args.stream_fps, args.mode == "window",
                        args.stream_quality, args.stream_scale)
    last_code: Optional[str] = None
    last_code_at = 0.0
    last_status_at = time.monotonic()

    try:
        while not renderer.quit_requested:
            frame = capture.read()
            in_flight.append(frame)
            for detection in pipeline.feed(frame):
                shown = in_flight.popleft()
                meter.add(detection is not None)
                if detection is not None:
                    if detection[0] != last_code or time.monotonic() - last_code_at > 2.0:
                        LOG.info("QR detectado: %s", detection[0])
                    last_code, last_code_at = detection[0], time.monotonic()
                renderer.offer(shown, detection, last_code, last_code_at)

            if time.monotonic() - last_status_at >= 5.0:
                last_status_at = time.monotonic()
                LOG.info("%.1f fps, lectura %.0f%%", meter.fps, meter.read_rate)
    except KeyboardInterrupt:
        LOG.info("Detenido por usuario.")
    finally:
        renderer.stop()
        pipeline.close()
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        capture.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
