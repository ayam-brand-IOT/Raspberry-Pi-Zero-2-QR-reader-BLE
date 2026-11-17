from __future__ import annotations

import logging
import time

from .ble_gatt_server import BLEServer
from .camera_scanner import CameraScanner
from .config import Settings
from .qr_buffer import QRBuffer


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

    # `import cv2` takes ~6 s on a Pi and holds the GIL for most of it; paid
    # here, before any thread exists, it cannot stall the BLE server.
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

    try:
        scanner.start()
        BLEServer(settings, qr_buffer).run()
    except KeyboardInterrupt:
        log.info("Interrupted by user")
    except Exception as exc:
        log.exception("Fatal error: %s", exc)
        raise
    finally:
        scanner.stop()


if __name__ == "__main__":
    main()
