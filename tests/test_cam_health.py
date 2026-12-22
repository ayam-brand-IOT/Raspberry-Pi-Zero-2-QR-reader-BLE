"""Parsers and problem rules of the camera health service (tools/cam_health.py)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "cam_health", Path(__file__).resolve().parents[1] / "tools" / "cam_health.py")
cam_health = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cam_health)


# Real output from the ffa-station on CFPP-Iot, 2026-12-22.
PING_DUPLICATES = """
--- 192.168.100.166 ping statistics ---
10 packets transmitted, 10 received, +8 duplicates, +6 errors, 0% packet loss, time 9012ms
rtt min/avg/max/mdev = 12.104/141.338/530.902/150.112 ms, pipe 2
"""
PING_DEAD = """
--- 192.168.100.22 ping statistics ---
5 packets transmitted, 0 received, 100% packet loss, time 4091ms
"""
IW_LINK = """Connected to ec:1b:5f:82:57:61 (on wlan0)
\tSSID: CFPP-Iot
\tfreq: 2462.0
\tRX: 51012 bytes (450 packets)
\tTX: 2093 bytes (20 packets)
\tsignal: -50 dBm
\trx bitrate: 65.0 MBit/s MCS 7
\ttx bitrate: 72.2 MBit/s MCS 7 short GI
"""
IW_STATION = """Station ec:1b:5f:82:57:61 (on wlan0)
\trx packets:\t1200
\ttx packets:\t1000
\ttx retries:\t150
\ttx failed:\t3
\trx drop misc:\t7
\tbeacon loss:\t2
"""


def test_parse_ping_counts_duplicates_and_errors():
    out = cam_health.parse_ping(PING_DUPLICATES)
    assert out == {"sent": 10, "received": 10, "duplicates": 8, "errors": 6, "loss_pct": 0.0,
                   "rtt_min_ms": 12.104, "rtt_avg_ms": 141.338, "rtt_max_ms": 530.902}


def test_parse_ping_dead_host_and_no_output():
    assert cam_health.parse_ping(PING_DEAD)["loss_pct"] == 100.0
    assert cam_health.parse_ping("")["loss_pct"] == 100.0


def test_parse_iw_link():
    out = cam_health.parse_iw_link(IW_LINK)
    assert out == {"connected": True, "bssid": "EC:1B:5F:82:57:61", "ssid": "CFPP-Iot",
                   "freq_mhz": 2462, "channel": 11, "signal_dbm": -50,
                   "tx_mbps": 72.2, "rx_mbps": 65.0}
    assert cam_health.parse_iw_link("Not connected.") == {"connected": False}


def test_parse_iw_station():
    assert cam_health.parse_iw_station(IW_STATION) == {
        "tx_retries": 150, "tx_failed": 3, "beacon_loss": 2,
        "tx_packets": 1000, "rx_packets": 1200, "rx_drop_misc": 7}


def test_parse_throttled():
    out = cam_health.parse_throttled("throttled=0x50005")
    assert out["raw"] == "0x50005"
    assert out["under_voltage_now"] and out["throttled_now"]
    assert out["under_voltage_since_boot"] and out["throttled_since_boot"]
    assert not out["freq_capped_now"]
    assert cam_health.parse_throttled(None) is None


def healthy_sample(**over):
    sample = {
        "system": {"temp_c": 55.0, "throttled": cam_health.parse_throttled("0x0"),
                   "disk_free_pct": 60, "mem_available_mb": 300, "clock_synced": True},
        "services": {"rspi-qr-ble": {"active": "active", "restarts": 0},
                     "qr-live": {"active": "inactive"}},
        "bluetooth": {"present": True, "powered": True},
        "reader": {"available": True, "stale_s": 2, "uptime_s": 600,
                   "ble": {"advertising": False, "centrals": [{"address": "AA", "connected_s": 300}],
                           "last_write_s_ago": 3},
                   "camera": {"up": True, "fps": 29.5}},
        "wifi": {"connected": True, "signal_dbm": -55, "bssid": "EC:1B:5F:82:57:61"},
        "network": {"gateway": {"host": "192.168.100.254", "loss_pct": 0, "duplicates": 0, "rtt_avg_ms": 9},
                    "server": {"host": "10.20.30.100", "loss_pct": 0, "duplicates": 0, "rtt_avg_ms": 9}},
        "push": {"failures": 0},
    }
    for path, value in over.items():
        node = sample
        keys = path.split("__")
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] = value
    return sample


def codes(sample, previous=None):
    return [p["code"] for p in cam_health.evaluate(sample, previous)]


def test_healthy_sample_has_no_problems():
    sample = healthy_sample()
    assert codes(sample) == []
    assert cam_health.overall(cam_health.evaluate(sample)) == "ok"


def test_today_network_is_flagged():
    sample = healthy_sample(network__gateway={"host": "gw", "loss_pct": 0, "duplicates": 8, "rtt_avg_ms": 141},
                            network__station={"host": "192.168.100.21", "loss_pct": 100})
    assert codes(sample) == ["gateway_duplicates", "station_unreachable"]
    # The ESP32 is someone else's: unreachable is a warning, not a camera failure.
    assert cam_health.overall(cam_health.evaluate(sample)) == "warn"


def test_station_not_linked_fails_after_a_minute():
    assert "ble_no_station" in codes(healthy_sample(reader__ble__centrals=[], reader__ble__advertising=True))
    assert codes(healthy_sample(reader__ble__centrals=[], reader__ble__advertising=True,
                                reader__uptime_s=20)) == []


def test_linked_but_silent_station_warns():
    assert codes(healthy_sample(reader__ble__last_write_s_ago=40)) == ["ble_link_quiet"]


def test_camera_problems():
    assert codes(healthy_sample(reader__camera={"up": False, "last_error": "busy"})) == ["camera_down"]
    assert codes(healthy_sample(reader__camera={"up": True, "fps": 0})) == ["camera_no_frames"]
    assert codes(healthy_sample(reader__camera={"up": True, "fps": 3})) == ["camera_slow"]


def test_reader_down_and_preview():
    assert codes(healthy_sample(services__rspi_qr_ble=None)) == []  # unknown key, ignored
    down = healthy_sample()
    down["services"]["rspi-qr-ble"] = {"active": "inactive"}
    assert codes(down) == ["reader_down"]
    down["services"]["qr-live"] = {"active": "active"}
    assert codes(down) == ["preview_running"]


def test_stale_status_file_means_reader_stuck():
    assert codes(healthy_sample(reader__stale_s=90)) == ["reader_stuck"]
    assert codes(healthy_sample(reader={"available": False})) == ["reader_no_status"]


def test_power_and_temperature():
    sample = healthy_sample(system__temp_c=82.0, system__throttled=cam_health.parse_throttled("0x50005"))
    assert codes(sample) == ["temp_high", "under_voltage", "throttled"]
    assert codes(healthy_sample(system__temp_c=72.0,
                                system__throttled=cam_health.parse_throttled("0x10000"))) == [
        "temp_warm", "under_voltage_seen"]


def test_soft_temperature_limit_warns():
    # cam-inbound (Pi 3B+) on 2026-12-22: 64.5 °C and throttled=0x80008.
    sample = healthy_sample(system__temp_c=64.5, system__throttled=cam_health.parse_throttled("0x80008"))
    assert codes(sample) == ["soft_temp_limit"]


def test_changes_against_previous_sample():
    previous = healthy_sample()
    sample = healthy_sample(wifi__bssid="EC:1B:5F:82:62:81")
    sample["services"]["rspi-qr-ble"]["restarts"] = 2
    assert codes(sample, previous) == ["reader_restarted", "wifi_roamed"]


def test_fail_sorts_before_warn():
    sample = healthy_sample(wifi__signal_dbm=-80, reader__camera={"up": False})
    assert [p["level"] for p in cam_health.evaluate(sample)] == ["fail", "warn"]


def test_history_rotates(tmp_path):
    cfg = {"state_dir": tmp_path, "history_max_bytes": 200, "history_keep": 2}
    for i in range(30):
        cam_health.append_history(cfg, {"i": i, "pad": "x" * 20})
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["history.jsonl", "history.jsonl.1", "history.jsonl.2"]
    last = json.loads((tmp_path / "history.jsonl").read_text().splitlines()[-1])
    assert last["i"] == 29


def test_compact_line():
    sample = healthy_sample()
    sample.update(utc="2026-12-22T03:00:00Z", status="ok", problems=[])
    line = cam_health.compact(sample)
    assert line["gw"] == [0, 9, 0] and line["esp"] is None and line["ble"] == ["AA"]
