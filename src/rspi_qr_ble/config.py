from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


def _load_env_file() -> None:
    """
    Per-host overrides without touching the systemd unit (which needs root):
    KEY=VALUE lines in Rspi_QR_BLE/.env, or the file named by RSPI_QR_BLE_ENV.
    Variables already set in the environment win.
    """
    path = Path(os.getenv("RSPI_QR_BLE_ENV", Path(__file__).resolve().parents[2] / ".env"))
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    return int(raw)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    ble_device_name: str = os.getenv("BLE_DEVICE_NAME", "QR-Reader")
    service_uuid: str = os.getenv("BLE_SERVICE_UUID", "12345678-1234-1234-1234-123456789abc")
    qr_data_char_uuid: str = os.getenv("BLE_QR_DATA_CHAR_UUID", "12345678-1234-1234-1234-123456789abd")
    qr_req_char_uuid: str = os.getenv("BLE_QR_REQ_CHAR_UUID", "12345678-1234-1234-1234-123456789abe")
    ack_timeout_ms: int = _env_int("ACK_TIMEOUT_MS", 15000)
    #  A GET only gets the QR if the camera saw it this recently; otherwise
    #  NO_QR, so a tote that left without its QR being used (manual fill)
    #  can't hand its ID to the next tote. 0 = off.
    qr_fresh_ms: int = _env_int("QR_FRESH_MS", 5000)
    #  Drop a buffered QR nobody has seen for this long. 0 = off.
    qr_ttl_ms: int = _env_int("QR_TTL_MS", 180000)
    #  Extra pause between frames. Zero: the capture blocks until the camera's
    #  next frame, so the loop paces itself at the sensor's rate.
    scan_interval_ms: int = _env_int("SCAN_INTERVAL_MS", 0)
    #  Threads decoding in parallel. zbar releases the GIL, so on the Zero 2 W
    #  (4 cores, 640x480, ~64 ms per decode) one worker tops out at ~15 fps
    #  and two reach the camera's 30 fps using about two cores.
    decode_workers: int = _env_int("DECODE_WORKERS", 2)
    qr_disappear_reset_ms: int = _env_int("QR_DISAPPEAR_RESET_MS", 1200)
    #  640x480: 720p runs at 1.3 fps on the Zero 2 W and is not viable.
    camera_width: int = _env_int("CAMERA_WIDTH", 640)
    camera_height: int = _env_int("CAMERA_HEIGHT", 480)
    camera_index: int = _env_int("CAMERA_INDEX", 0)
    camera_backend: str = os.getenv("CAMERA_BACKEND", "picamera2").lower()
    #  The multi-symbol pass costs ~1.8x a single one and OpenCV 4.10 crashes
    #  in it on real frames; one tote label is in view at a time.
    qr_detect_multi: bool = _env_bool("QR_DETECT_MULTI", False)
    #  "auto" prefers zbar (3.4x faster, reads labels 2.5x smaller) and falls
    #  back to OpenCV; naming one explicitly fails at boot if it is missing.
    qr_decoder: str = os.getenv("QR_DECODER", "auto").lower()
    #  Also read white-on-black labels: the polarity alternates per frame and
    #  sticks on a hit, so it costs no extra decode.
    qr_try_inverted: bool = _env_bool("QR_TRY_INVERTED", True)
    #  Advertising interval (ms). Faster than BlueZ's default so a station that
    #  lost the link finds the reader again quickly. 0 = BlueZ default.
    adv_min_interval_ms: int = _env_int("ADV_MIN_INTERVAL_MS", 100)
    adv_max_interval_ms: int = _env_int("ADV_MAX_INTERVAL_MS", 150)
    #  Restart the process if the BLE main loop stops ticking this long.
    ble_watchdog_s: int = _env_int("BLE_WATCHDOG_S", 30)
    #  Drop a connected central that has written nothing (not even the
    #  station's PING every 5 s) for this long: a half-dead link keeps the
    #  reader from advertising and the station could not reconnect. 0 = off.
    ble_silent_link_s: int = _env_int("BLE_SILENT_LINK_S", 20)
    #  Live status for the health service (tools/cam_health.py). In RAM so it
    #  costs the SD card nothing. Empty or 0 = off.
    status_file: str = os.getenv("STATUS_FILE", "/dev/shm/rspi-qr-ble-status.json")
    status_interval_s: int = _env_int("STATUS_INTERVAL_S", 5)
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()

