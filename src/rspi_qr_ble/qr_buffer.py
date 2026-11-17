from __future__ import annotations

from dataclasses import dataclass
import logging
import threading
import time
from typing import Callable, Optional


NO_QR = "NO_QR"

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class BufferSnapshot:
    value: str
    has_qr: bool
    qr_sent: bool
    seen_age_s: Optional[float] = None


class QRBuffer:
    """
    Holds the last QR the camera read until the ESP32 confirms it with ACK.

    Two guards keep a tote that never ran the BLE sequence (for example one
    filled in manual mode) from handing its ID to the next tote:

    - freshness (``fresh_ms``): a GET only gets the QR if the camera saw it in
      the last ``fresh_ms``. Otherwise the answer is NO_QR and the ESP32 keeps
      asking every 3 s until the tote under the spout is in view.
    - TTL (``ttl_ms``): a QR nobody has seen for ``ttl_ms`` is dropped.

    Both count from the last time the camera saw the code, so a tote parked in
    view never expires. Zero turns either guard off.
    """

    def __init__(
        self,
        ack_timeout_ms: int,
        fresh_ms: int = 0,
        ttl_ms: int = 0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ack_timeout_s = ack_timeout_ms / 1000.0
        self._fresh_s = fresh_ms / 1000.0
        self._ttl_s = ttl_ms / 1000.0
        self._clock = clock
        self._lock = threading.Lock()
        self._qr_data = ""
        self._has_qr = False
        self._qr_sent = False
        self._sent_at = 0.0
        self._seen_at = 0.0

    def store_scan(self, value: str) -> bool:
        text = value.strip()
        if not text:
            return False

        with self._lock:
            self._qr_data = text
            self._has_qr = True
            self._qr_sent = False
            self._sent_at = 0.0
            self._seen_at = self._clock()
        return True

    def mark_seen(self, value: Optional[str]) -> None:
        """Called on every decoded frame: refreshes the buffered code's sighting time."""
        text = (value or "").strip()
        if not text:
            return
        with self._lock:
            if self._has_qr and text == self._qr_data:
                self._seen_at = self._clock()

    def current_value(self) -> str:
        with self._lock:
            now = self._clock()
            self._expire_locked(now)
            if self._has_qr and self._is_fresh_locked(now):
                return self._qr_data
            return NO_QR

    def request_payload(self) -> str:
        with self._lock:
            now = self._clock()
            self._expire_locked(now)
            if not self._has_qr:
                return NO_QR
            if not self._is_fresh_locked(now):
                LOG.info(
                    "[BUF] %s retenido: no se ve hace %.1f s (> %.1f s) - respondo NO_QR",
                    self._qr_data, now - self._seen_at, self._fresh_s,
                )
                return NO_QR
            self._qr_sent = True
            self._sent_at = now
            return self._qr_data

    def acknowledge(self) -> bool:
        with self._lock:
            if not (self._has_qr and self._qr_sent):
                return False

            self._clear_locked()
            return True

    def rearm_if_timed_out(self) -> bool:
        with self._lock:
            if not self._qr_sent:
                return False

            if (self._clock() - self._sent_at) <= self._ack_timeout_s:
                return False

            self._qr_sent = False
            self._sent_at = 0.0
            return True

    def expire(self) -> bool:
        """Drops the buffered QR if its TTL ran out. Returns True when it did."""
        with self._lock:
            return self._expire_locked(self._clock())

    def snapshot(self) -> BufferSnapshot:
        with self._lock:
            return BufferSnapshot(
                value=self._qr_data if self._has_qr else NO_QR,
                has_qr=self._has_qr,
                qr_sent=self._qr_sent,
                seen_age_s=(self._clock() - self._seen_at) if self._has_qr else None,
            )

    def _is_fresh_locked(self, now: float) -> bool:
        return self._fresh_s <= 0 or (now - self._seen_at) <= self._fresh_s

    def _expire_locked(self, now: float) -> bool:
        if not self._has_qr or self._ttl_s <= 0 or self._qr_sent:
            return False
        if (now - self._seen_at) <= self._ttl_s:
            return False
        LOG.info(
            "[BUF] %s descartado: no se ve hace %.0f s (TTL %.0f s)",
            self._qr_data, now - self._seen_at, self._ttl_s,
        )
        self._clear_locked()
        return True

    def _clear_locked(self) -> None:
        self._has_qr = False
        self._qr_sent = False
        self._sent_at = 0.0
        self._seen_at = 0.0
