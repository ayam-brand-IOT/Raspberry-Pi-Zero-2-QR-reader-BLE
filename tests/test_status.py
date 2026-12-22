"""The reader's status file (src/rspi_qr_ble/status.py)."""
from __future__ import annotations

import json
import types

from rspi_qr_ble.config import Settings
from rspi_qr_ble.qr_buffer import QRBuffer
from rspi_qr_ble.status import StatusReporter


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make(clock):
    server = types.SimpleNamespace(
        adapter_address="B8:27:EB:00:00:01", gatt_registered=True, advertising=False,
        last_tick=clock.now, centrals={"78:21:84:AA:BB:CC": clock.now - 50},
        counts={"connects": 1, "disconnects": 0, "reaped": 0, "ack_timeouts": 0, "expired": 0},
        last_disconnect=0.0,
        request_characteristic=types.SimpleNamespace(
            last_write=clock.now - 2, counts={"get": 4, "qr_sent": 1, "no_qr": 3, "ack": 1, "ping": 20},
            last={"get": clock.now - 30, "qr_sent": clock.now - 30, "ack": clock.now - 29,
                  "ping": clock.now - 2},
            last_qr_sent="T0042"),
        data_characteristic=types.SimpleNamespace(notifying=True),
    )
    scanner = types.SimpleNamespace(
        camera_up=True, frames=0, last_frame_at=clock.now, scans=2, last_seen_qr="T0042",
        last_seen_at=clock.now - 31, camera_errors=0, last_error="")
    buffer = QRBuffer(15000, fresh_ms=5000, ttl_ms=180000, clock=clock)
    return server, scanner, buffer


def test_snapshot_reports_link_camera_and_buffer(tmp_path):
    clock = Clock()
    server, scanner, buffer = make(clock)
    reporter = StatusReporter(Settings(), server, scanner, buffer, clock=clock)
    clock.now += 5
    scanner.frames = 150
    buffer.store_scan("T0043")

    path = tmp_path / "status.json"
    reporter.write(path)
    status = json.loads(path.read_text())

    assert status["uptime_s"] == 5
    ble = status["ble"]
    assert ble["centrals"] == [{"address": "78:21:84:AA:BB:CC", "connected_s": 55}]
    assert ble["notifying"] is True
    assert ble["counts"]["get"] == 4 and ble["counts"]["connects"] == 1
    assert ble["last_ping_s_ago"] == 7.0 and ble["last_disconnect_s_ago"] is None
    assert ble["last_qr_sent"] == "T0042"
    assert status["camera"]["fps"] == 30.0
    assert status["camera"]["last_qr_seen_s_ago"] == 36.0
    assert status["buffer"] == {"has_qr": True, "qr": "T0043", "sent_waiting_ack": False,
                                "seen_s_ago": 0.0}
    assert not (tmp_path / "status.json.tmp").exists()


def test_snapshot_before_gatt_objects_exist():
    clock = Clock()
    server, scanner, buffer = make(clock)
    server.request_characteristic = server.data_characteristic = None
    status = StatusReporter(Settings(), server, scanner, buffer, clock=clock).snapshot()
    assert status["ble"]["last_write_s_ago"] is None and status["ble"]["notifying"] is False


def test_note_connected_counts_links():
    from rspi_qr_ble.ble_gatt_server import BLEServer

    server = BLEServer(Settings(), QRBuffer(15000))
    server.note_connected(["AA"], 10.0)
    server.note_connected(["AA"], 12.0)
    assert server.centrals == {"AA": 10.0} and server.counts["connects"] == 1
    server.note_connected([], 20.0)
    assert server.centrals == {} and server.counts["disconnects"] == 1
    assert server.last_disconnect == 20.0
