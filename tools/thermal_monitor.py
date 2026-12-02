#!/usr/bin/python3
"""Keep short, durable windows of CPU temperature around unexpected resets."""

import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import time
from datetime import datetime, timezone
from contextlib import closing


SENSOR = Path("/sys/class/thermal/thermal_zone0/temp")
SAMPLE_SECONDS = 5
FLUSH_SECONDS = 15
EARLY_FLUSH_C = 75


def monitor():
    boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    state_dir = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "tote-thermal"
    state_dir.mkdir(parents=True, exist_ok=True)
    with closing(RotatingFileHandler(
        state_dir / "samples.jsonl", maxBytes=1024 * 1024, backupCount=7
    )) as sink:
        collect_samples(boot_id, sink)


def collect_samples(boot_id, sink):
    window = []
    last_flush = None
    was_hot = False
    was_missing = False
    while True:
        now = time.monotonic()
        try:
            current = int(SENSOR.read_text()) / 1000
        except (OSError, ValueError):
            current = None
        hot = current is not None and current >= EARLY_FLUSH_C
        missing = current is None
        window.append(current)
        if (last_flush is None or now - last_flush >= FLUSH_SECONDS
                or (hot and not was_hot) or missing != was_missing):
            valid = [sample for sample in window if sample is not None]
            line = json.dumps({
                "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "boot_id": boot_id,
                "uptime_s": round(time.clock_gettime(time.CLOCK_BOOTTIME), 1),
                "last_c": current,
                "min_c": min(valid) if valid else None,
                "max_c": max(valid) if valid else None,
                "samples": len(window),
                "missing": len(window) - len(valid),
            }, separators=(",", ":"))
            print(line, flush=True)
            sink.emit(logging.LogRecord("tote-thermal", logging.INFO, "", 0, line, (), None))
            os.fsync(sink.stream.fileno())
            window.clear()
            last_flush = now
        was_hot = hot
        was_missing = missing
        time.sleep(SAMPLE_SECONDS)


if __name__ == "__main__":
    monitor()
