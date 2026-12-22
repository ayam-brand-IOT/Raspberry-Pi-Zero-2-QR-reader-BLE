"""
Live status of the reader for the health service (tools/cam_health.py).

Every few seconds the reader writes one small JSON file with what only this
process knows: whether the station is linked over BLE, when it last asked for
a QR, whether the camera is delivering frames and at what rate. The file sits
in RAM (/dev/shm by default) so writing it every 5 s costs the SD card nothing.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable, Optional


LOG = logging.getLogger(__name__)


def _age(now: float, then: float) -> Optional[float]:
    """Seconds since a monotonic timestamp, None when it never happened."""
    return round(now - then, 1) if then else None


class StatusReporter:
    def __init__(self, settings, server, scanner, buffer,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._settings = settings
        self._server = server
        self._scanner = scanner
        self._buffer = buffer
        self._clock = clock
        self._started = clock()
        self._prev_frames = 0
        self._prev_at = self._started

    def snapshot(self) -> dict:
        now = self._clock()
        server, scanner = self._server, self._scanner

        elapsed = now - self._prev_at
        frames = scanner.frames
        fps = round((frames - self._prev_frames) / elapsed, 1) if elapsed > 0 else None
        self._prev_frames, self._prev_at = frames, now

        req = server.request_characteristic
        data = server.data_characteristic
        buf = self._buffer.snapshot()
        return {
            "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "pid": os.getpid(),
            "uptime_s": round(now - self._started),
            "ble_name": self._settings.ble_device_name,
            "ble": {
                "adapter": server.adapter_address or None,
                "gatt_registered": server.gatt_registered,
                "advertising": server.advertising,
                "loop_stalled_s": round(now - server.last_tick, 1),
                "centrals": [
                    {"address": address, "connected_s": round(now - since)}
                    for address, since in server.centrals.items()
                ],
                "notifying": bool(data and data.notifying),
                "last_disconnect_s_ago": _age(now, server.last_disconnect),
                "counts": dict(server.counts, **(req.counts if req else {})),
                "last_write_s_ago": _age(now, req.last_write) if req else None,
                "last_get_s_ago": _age(now, req.last["get"]) if req else None,
                "last_ping_s_ago": _age(now, req.last["ping"]) if req else None,
                "last_ack_s_ago": _age(now, req.last["ack"]) if req else None,
                "last_qr_sent": (req.last_qr_sent or None) if req else None,
                "last_qr_sent_s_ago": _age(now, req.last["qr_sent"]) if req else None,
            },
            "camera": {
                "up": scanner.camera_up,
                "fps": fps,
                "frames": frames,
                "last_frame_s_ago": _age(now, scanner.last_frame_at),
                "scans": scanner.scans,
                "last_qr_seen": scanner.last_seen_qr or None,
                "last_qr_seen_s_ago": _age(now, scanner.last_seen_at),
                "errors": scanner.camera_errors,
                "last_error": scanner.last_error or None,
            },
            "buffer": {
                "has_qr": buf.has_qr,
                "qr": buf.value if buf.has_qr else None,
                "sent_waiting_ack": buf.qr_sent,
                "seen_s_ago": round(buf.seen_age_s, 1) if buf.seen_age_s is not None else None,
            },
        }

    def write(self, path: Path) -> None:
        """Atomic: the health service never reads half a file."""
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(self.snapshot(), separators=(",", ":")))
        os.replace(tmp, path)

    def start(self, path: str, interval_s: float) -> None:
        if not path or interval_s <= 0:
            return
        target = Path(path)

        def loop() -> None:
            failing = False
            while True:
                time.sleep(interval_s)
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    self.write(target)
                    failing = False
                except Exception as exc:     # never take the reader down
                    if not failing:
                        LOG.warning("[SYS] No se pudo escribir el estado en %s: %s", target, exc)
                    failing = True

        threading.Thread(target=loop, name="status-reporter", daemon=True).start()
        LOG.info("[SYS] Estado en %s cada %.0f s", target, interval_s)
