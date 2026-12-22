from __future__ import annotations

import logging
import os
import threading
import time

from .ble_gatt_server import BLEServer
from .camera_scanner import CameraScanner
from .config import Settings
from .qr_buffer import QRBuffer
from .status import StatusReporter


def _start_watchdog(server: BLEServer, timeout_s: int, log: logging.Logger) -> None:
    """
    Exit (and let systemd restart us) if the BLE main loop stops ticking: a
    wedged GLib/D-Bus loop never recovers by itself and the station would keep
    a dead reader until someone rebooted the Pi.
    """
    if timeout_s <= 0:
        return

    def watch() -> None:
        while True:
            time.sleep(5)
            stalled = time.monotonic() - server.last_tick
            if stalled > timeout_s:
                log.critical("[SYS] BLE main loop stalled %.0fs: exiting so systemd restarts us", stalled)
                logging.shutdown()
                os._exit(1)

    threading.Thread(target=watch, name="ble-watchdog", daemon=True).start()


def main() -> None:
    settings = Settings()

    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    log = logging.getLogger(__name__)
    log.info("[SYS] Rspi_QR_BLE iniciando...")
    log.info("[SYS] BLE name: %s", settings.ble_device_name)
    log.info("[SYS] Camera backend: %s", settings.camera_backend)

    # picamera2 + zbar never touch OpenCV, and `import cv2` costs ~14 s on a
    # Zero 2 W while holding the GIL: the reader used to be invisible over BLE
    # for that long after every boot or restart. Load it only when a backend
    # that needs it is configured (paid here, before any thread exists, so it
    # cannot stall the BLE server).
    if settings.camera_backend == "opencv" or settings.qr_decoder == "opencv":
        started = time.monotonic()
        try:
            import cv2  # noqa: F401
        except ImportError:
            log.warning("[SYS] OpenCV is not installed — the camera will not start")
        else:
            log.info("[SYS] OpenCV loaded in %.1fs", time.monotonic() - started)

    qr_buffer = QRBuffer(
        settings.ack_timeout_ms,
        fresh_ms=settings.qr_fresh_ms,
        ttl_ms=settings.qr_ttl_ms,
    )
    log.info("[BUF] QR_FRESH_MS=%d QR_TTL_MS=%d", settings.qr_fresh_ms, settings.qr_ttl_ms)
    scanner = CameraScanner(settings, qr_buffer.store_scan, on_seen=qr_buffer.mark_seen)

    server = BLEServer(settings, qr_buffer)
    _start_watchdog(server, settings.ble_watchdog_s, log)
    StatusReporter(settings, server, scanner, qr_buffer).start(
        settings.status_file, settings.status_interval_s
    )

    try:
        scanner.start()
        server.run()
    except KeyboardInterrupt:
        log.info("Interrupted by user")
    except Exception as exc:
        log.exception("Fatal error: %s", exc)
        raise
    finally:
        scanner.stop()


if __name__ == "__main__":
    main()
