#!/usr/bin/python3
"""
Health of a Tote camera Pi: link, temperature, BLE and camera, in one record.

    cam_health.py run      # the service: sample every HEALTH_INTERVAL_S, keep, send
    cam_health.py once     # take one sample now and print it (nothing kept or sent)
    cam_health.py show     # print the last sample and the recent problem changes

Each sample is kept on the Pi (~/.local/state/tote-cam-health/: latest.json and
history.jsonl, which rotates and survives reboots) and sent to the backend,
which shows it in GET /api/stations/health under "cameras". The station link,
the reader's BLE state and the camera come from the reader's status file
(src/rspi_qr_ble/status.py); the rest is read here from the system.

Standard library only, so it runs on the system python3 and keeps working
when the reader's virtualenv is broken.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional


REPO_DIR = Path(__file__).resolve().parents[1]
VERSION = 1

# iw and ip live in /usr/sbin, which a plain user's PATH (an SSH session, a
# user unit) may not include.
for _dir in ("/usr/sbin", "/sbin"):
    if _dir not in os.environ.get("PATH", "").split(":"):
        os.environ["PATH"] = os.environ.get("PATH", "") + ":" + _dir


# ── configuration ────────────────────────────────────────────────────────────

def load_env_file() -> None:
    """Same Rspi_QR_BLE/.env the reader uses; the service's environment wins."""
    path = Path(os.getenv("RSPI_QR_BLE_ENV", REPO_DIR / ".env"))
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def config() -> dict:
    env = os.environ.get
    state = Path(env("XDG_STATE_HOME") or Path.home() / ".local/state") / "tote-cam-health"
    return {
        "role": env("CAM_ROLE", "inbound"),
        "interval_s": float(env("HEALTH_INTERVAL_S", "60")),
        "push_url": env("HEALTH_URL", "http://10.20.30.100:3000/api/cameras/health"),
        "server": env("HEALTH_SERVER", "10.20.30.100"),
        #  The ESP32 station this camera feeds (pinged from here too: the Pi is
        #  a fixed witness of the station's WiFi). Empty = skip.
        "station_ip": env("STATION_IP", ""),
        "iface": env("WIFI_IFACE", "wlan0"),
        "status_file": Path(env("STATUS_FILE", "/dev/shm/rspi-qr-ble-status.json")),
        "state_dir": Path(env("HEALTH_STATE_DIR", str(state))),
        "history_max_bytes": int(env("HEALTH_HISTORY_MAX_BYTES", str(2 * 1024 * 1024))),
        "history_keep": int(env("HEALTH_HISTORY_KEEP", "4")),
    }


# ── small helpers ────────────────────────────────────────────────────────────

def run(args: List[str], timeout: float = 10) -> Optional[str]:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def read(path) -> Optional[str]:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ── parsers (pure, tested in tests/test_cam_health.py) ───────────────────────

THROTTLE_BITS = {
    0: "under_voltage_now", 1: "freq_capped_now", 2: "throttled_now", 3: "soft_temp_limit_now",
    16: "under_voltage_since_boot", 17: "freq_capped_since_boot",
    18: "throttled_since_boot", 19: "soft_temp_limit_since_boot",
}


def parse_throttled(text: Optional[str]) -> Optional[dict]:
    """`vcgencmd get_throttled` -> {"raw": "0x50005", "under_voltage_now": True, ...}."""
    match = re.search(r"0x[0-9a-fA-F]+", text or "")
    if not match:
        return None
    value = int(match.group(0), 16)
    flags = {name: bool(value & (1 << bit)) for bit, name in THROTTLE_BITS.items()}
    return {"raw": match.group(0), **flags}


def parse_iw_link(text: Optional[str]) -> dict:
    """`iw dev wlan0 link`."""
    if not text or "Not connected" in text:
        return {"connected": False}
    out: Dict[str, object] = {"connected": True}
    if m := re.search(r"Connected to ([0-9a-fA-F:]{17})", text):
        out["bssid"] = m.group(1).upper()
    if m := re.search(r"SSID: (.+)", text):
        out["ssid"] = m.group(1).strip()
    if m := re.search(r"freq: ([\d.]+)", text):
        freq = int(float(m.group(1)))
        out["freq_mhz"] = freq
        out["channel"] = freq_to_channel(freq)
    if m := re.search(r"signal: (-?\d+) dBm", text):
        out["signal_dbm"] = int(m.group(1))
    if m := re.search(r"tx bitrate: ([\d.]+) MBit/s", text):
        out["tx_mbps"] = float(m.group(1))
    if m := re.search(r"rx bitrate: ([\d.]+) MBit/s", text):
        out["rx_mbps"] = float(m.group(1))
    return out


def freq_to_channel(freq: int) -> Optional[int]:
    if 2412 <= freq <= 2472:
        return (freq - 2407) // 5
    if freq == 2484:
        return 14
    if 5000 <= freq <= 5900:
        return (freq - 5000) // 5
    return None


def parse_iw_station(text: Optional[str]) -> dict:
    """Retry and loss counters from `iw dev wlan0 station dump` (cumulative)."""
    out = {}
    for key, name in (("tx retries", "tx_retries"), ("tx failed", "tx_failed"),
                      ("beacon loss", "beacon_loss"), ("tx packets", "tx_packets"),
                      ("rx packets", "rx_packets"), ("rx drop misc", "rx_drop_misc")):
        if m := re.search(rf"{key}:\s+(\d+)", text or ""):
            out[name] = int(m.group(1))
    return out


def parse_ping(text: Optional[str]) -> dict:
    """iputils ping summary -> sent, received, duplicates, errors, loss %, rtt."""
    out: Dict[str, object] = {}
    text = text or ""
    if m := re.search(r"(\d+) packets transmitted, (\d+) (?:packets )?received", text):
        out["sent"], out["received"] = int(m.group(1)), int(m.group(2))
    if m := re.search(r"\+(\d+) duplicates", text):
        out["duplicates"] = int(m.group(1))
    else:
        out["duplicates"] = 0
    if m := re.search(r"\+(\d+) errors", text):
        out["errors"] = int(m.group(1))
    if m := re.search(r"([\d.]+)% packet loss", text):
        out["loss_pct"] = float(m.group(1))
    if m := re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+) ms", text):
        out["rtt_min_ms"], out["rtt_avg_ms"], out["rtt_max_ms"] = (
            float(m.group(1)), float(m.group(2)), float(m.group(3)))
    if "sent" not in out:
        out["loss_pct"] = 100.0
    return out


# ── collectors ───────────────────────────────────────────────────────────────

def ping(host: str, count: int = 5) -> dict:
    # Not run(): ping exits 1 when replies are missing, and that output is
    # exactly the one we want. -q still prints duplicates and errors.
    try:
        out = subprocess.run(["ping", "-n", "-q", "-c", str(count), "-i", "0.3", "-W", "2",
                              "-w", str(count + 3), host],
                             capture_output=True, text=True, timeout=count + 6).stdout
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    return {"host": host, **parse_ping(out)}


def default_gateway() -> Optional[str]:
    m = re.search(r"default via (\S+)", run(["ip", "route", "show", "default"]) or "")
    return m.group(1) if m else None


def iface_ip(iface: str) -> Optional[str]:
    m = re.search(r"inet (\S+?)/", run(["ip", "-4", "-o", "addr", "show", iface]) or "")
    return m.group(1) if m else None


def unit_state(name: str) -> dict:
    text = run(["systemctl", "show", name, "-p", "ActiveState", "-p", "SubState",
                "-p", "NRestarts", "-p", "ActiveEnterTimestampMonotonic"]) or ""
    props = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    state = {"active": props.get("ActiveState"), "sub": props.get("SubState")}
    if props.get("NRestarts", "").isdigit():
        state["restarts"] = int(props["NRestarts"])
    since = props.get("ActiveEnterTimestampMonotonic", "0")
    if since.isdigit() and int(since):
        state["active_s"] = round(time.clock_gettime(time.CLOCK_MONOTONIC) - int(since) / 1e6)
    return state


def bluetooth_adapter() -> dict:
    out = run(["busctl", "get-property", "org.bluez", "/org/bluez/hci0",
               "org.bluez.Adapter1", "Powered"], timeout=5)
    return {
        "present": Path("/sys/class/bluetooth/hci0").exists(),
        "powered": None if out is None else out.strip().endswith("true"),
    }


def reader_status(path: Path) -> dict:
    """The reader's own status file; `stale_s` says how old it is."""
    try:
        stat = path.stat()
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"available": False}
    data["available"] = True
    data["stale_s"] = round(time.time() - stat.st_mtime, 1)
    return data


def system_info() -> dict:
    mem = {}
    for line in (read("/proc/meminfo") or "").splitlines():
        name, _, value = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            mem[name] = int(value.split()[0]) // 1024
    disk = os.statvfs("/")
    temp = read("/sys/class/thermal/thermal_zone0/temp")
    load = (read("/proc/loadavg") or "").split()
    return {
        "hostname": socket.gethostname(),
        "model": (read("/proc/device-tree/model") or "").rstrip("\x00") or None,
        "boot_id": read("/proc/sys/kernel/random/boot_id"),
        "uptime_s": round(float((read("/proc/uptime") or "0").split()[0])),
        "temp_c": round(int(temp) / 1000, 1) if temp and temp.lstrip("-").isdigit() else None,
        "throttled": parse_throttled(run(["vcgencmd", "get_throttled"], timeout=5)),
        "load_1m": float(load[0]) if load else None,
        "mem_total_mb": mem.get("MemTotal"),
        "mem_available_mb": mem.get("MemAvailable"),
        "disk_free_pct": round(100 * disk.f_bavail / disk.f_blocks, 1) if disk.f_blocks else None,
        "clock_synced": (run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"]) or "").strip() == "yes",
    }


def reader_version() -> Optional[str]:
    """Commit of the repo the reader runs from, without needing git installed."""
    head = read(REPO_DIR / ".git/HEAD")
    if not head:
        return None
    if head.startswith("ref: "):
        ref = head[5:]
        commit = read(REPO_DIR / ".git" / ref)
        if not commit:
            for line in (read(REPO_DIR / ".git/packed-refs") or "").splitlines():
                if line.endswith(" " + ref):
                    commit = line.split()[0]
        head = commit or ""
    return head[:7] or None


# ── evaluation ───────────────────────────────────────────────────────────────

def evaluate(sample: dict, previous: Optional[dict] = None) -> List[dict]:
    """
    Problems found in a sample, worst first. Each is {"level": "fail"|"warn",
    "code": ..., "text": ...}; codes stay stable so the backend and the
    history can be searched for them.
    """
    problems: List[dict] = []

    def add(level, code, text):
        problems.append({"level": level, "code": code, "text": text})

    sysinfo = sample.get("system", {})
    temp = sysinfo.get("temp_c")
    if temp is not None and temp >= 80:
        add("fail", "temp_high", f"CPU at {temp} °C (throttles at 80-85)")
    elif temp is not None and temp >= 70:
        add("warn", "temp_warm", f"CPU at {temp} °C")
    throttled = sysinfo.get("throttled") or {}
    if throttled.get("under_voltage_now"):
        add("fail", "under_voltage", "Power supply too weak right now (under-voltage)")
    elif throttled.get("under_voltage_since_boot"):
        add("warn", "under_voltage_seen", "Under-voltage happened since boot: check the power supply")
    if throttled.get("throttled_now"):
        add("warn", "throttled", "CPU is being throttled")
    elif throttled.get("soft_temp_limit_now"):
        # The Pi 3B+ slows its CPU from 60 °C: scanning gets slower before
        # anything else shows it.
        add("warn", "soft_temp_limit", f"CPU slowed down by heat (soft limit) at {temp} °C")
    if (sysinfo.get("disk_free_pct") or 100) < 10:
        add("warn", "disk_low", f"SD card {sysinfo['disk_free_pct']}% free")
    if (sysinfo.get("mem_available_mb") or 1000) < 50:
        add("warn", "mem_low", f"{sysinfo['mem_available_mb']} MB of RAM free")
    if sysinfo.get("clock_synced") is False:
        add("warn", "clock_not_synced", "Clock not synchronised (timestamps may be off)")

    services = sample.get("services", {})
    reader_unit = services.get("rspi-qr-ble", {})
    if reader_unit.get("active") != "active":
        if services.get("qr-live", {}).get("active") == "active":
            add("fail", "preview_running", "Live preview is on: the scanner is stopped")
        else:
            add("fail", "reader_down", f"Reader service is {reader_unit.get('active') or 'unknown'}")
    prev_restarts = ((previous or {}).get("services", {}).get("rspi-qr-ble", {}) or {}).get("restarts")
    if prev_restarts is not None and (reader_unit.get("restarts") or 0) > prev_restarts:
        add("warn", "reader_restarted",
            f"Reader restarted {reader_unit['restarts'] - prev_restarts} time(s) since the last sample")

    bt = sample.get("bluetooth", {})
    if bt.get("present") is False or bt.get("powered") is False:
        add("fail", "bt_adapter_down", "Bluetooth adapter missing or off")

    reader = sample.get("reader", {})
    if reader_unit.get("active") == "active":
        if not reader.get("available"):
            add("fail", "reader_no_status", "Reader gives no status (old version or stuck)")
        elif (reader.get("stale_s") or 0) > 30:
            add("fail", "reader_stuck", f"Reader status not updated for {reader['stale_s']:.0f} s")
        else:
            ble = reader.get("ble", {})
            cam = reader.get("camera", {})
            if not ble.get("advertising") and not ble.get("centrals"):
                add("fail", "ble_not_advertising", "Reader is not advertising: the station can't find it")
            if not ble.get("centrals"):
                if (reader.get("uptime_s") or 0) > 60:
                    add("fail", "ble_no_station", "Station not linked over BLE")
            elif (ble.get("last_write_s_ago") or 0) > 15:
                add("warn", "ble_link_quiet", f"Station linked but silent for {ble['last_write_s_ago']:.0f} s")
            if not cam.get("up"):
                add("fail", "camera_down", f"Camera not running: {cam.get('last_error') or 'unknown'}")
            elif not cam.get("fps"):
                add("fail", "camera_no_frames", "Camera gives no frames")
            elif cam["fps"] < 5:
                add("warn", "camera_slow", f"Camera at {cam['fps']} fps")

    wifi = sample.get("wifi", {})
    if not wifi.get("connected"):
        add("fail", "wifi_down", "WiFi not connected")
    elif (wifi.get("signal_dbm") or 0) <= -75:
        add("warn", "wifi_weak", f"WiFi signal {wifi['signal_dbm']} dBm")
    prev_bssid = ((previous or {}).get("wifi") or {}).get("bssid")
    if prev_bssid and wifi.get("bssid") and wifi["bssid"] != prev_bssid:
        add("warn", "wifi_roamed", f"WiFi changed access point {prev_bssid} -> {wifi['bssid']}")

    for name, label, critical in (("gateway", "router", True), ("server", "server", True),
                                  ("station", "station ESP32", False)):
        result = (sample.get("network") or {}).get(name)
        if not result:
            continue
        loss = result.get("loss_pct", 100)
        if loss >= 50:
            add("fail" if critical else "warn", f"{name}_unreachable",
                f"{label} {result['host']}: {loss:.0f}% loss")
        elif loss >= 10:
            add("warn", f"{name}_loss", f"{label} {result['host']}: {loss:.0f}% loss")
        if result.get("duplicates"):
            add("warn", f"{name}_duplicates",
                f"{label} {result['host']}: {result['duplicates']} duplicate replies (network loop?)")
        if (result.get("rtt_avg_ms") or 0) >= 200:
            add("warn", f"{name}_slow", f"{label} {result['host']}: {result['rtt_avg_ms']:.0f} ms")

    if (sample.get("push") or {}).get("failures", 0) >= 3:
        add("warn", "push_failing", "Can't send health to the server")

    problems.sort(key=lambda p: p["level"] != "fail")
    return problems


def overall(problems: List[dict]) -> str:
    if any(p["level"] == "fail" for p in problems):
        return "fail"
    return "warn" if problems else "ok"


# ── one sample ───────────────────────────────────────────────────────────────

def collect(cfg: dict, previous: Optional[dict] = None, push_state: Optional[dict] = None) -> dict:
    gateway = default_gateway()
    targets = {"gateway": gateway, "server": cfg["server"], "station": cfg["station_ip"]}
    with ThreadPoolExecutor(4) as pool:
        pings = {name: pool.submit(ping, host) for name, host in targets.items() if host}
        station_dump = pool.submit(run, ["iw", "dev", cfg["iface"], "station", "dump"])
        link = parse_iw_link(run(["iw", "dev", cfg["iface"], "link"]))
        counters = parse_iw_station(station_dump.result())
        network = {name: future.result() for name, future in pings.items()}

    prev_counters = ((previous or {}).get("wifi") or {}).get("counters") or {}
    if prev_counters and counters:
        sent = counters.get("tx_packets", 0) - prev_counters.get("tx_packets", 0)
        retries = counters.get("tx_retries", 0) - prev_counters.get("tx_retries", 0)
        if sent > 0 and retries >= 0:
            link["tx_retry_pct"] = round(100 * retries / sent, 1)
        failed = counters.get("tx_failed", 0) - prev_counters.get("tx_failed", 0)
        if failed >= 0:
            link["tx_failed_delta"] = failed
    link["counters"] = counters
    link["ip"] = iface_ip(cfg["iface"])
    link["gateway"] = gateway

    sample = {
        "v": VERSION,
        "utc": utc_now(),
        "role": cfg["role"],
        "reader_version": reader_version(),
        "system": system_info(),
        "wifi": link,
        "network": network,
        "bluetooth": bluetooth_adapter(),
        "services": {name: unit_state(name) for name in ("rspi-qr-ble", "qr-live", "bluetooth")},
        "reader": reader_status(cfg["status_file"]),
        "push": dict(push_state or {}),
    }
    sample["problems"] = evaluate(sample, previous)
    sample["status"] = overall(sample["problems"])
    return sample


def compact(sample: dict) -> dict:
    """The line kept in history.jsonl and in the backend's short history."""
    reader = sample.get("reader") or {}
    ble = reader.get("ble") or {}
    net = sample.get("network") or {}
    wifi = sample.get("wifi") or {}
    sysinfo = sample.get("system") or {}
    return {
        "utc": sample["utc"],
        "status": sample["status"],
        "problems": [p["code"] for p in sample["problems"]],
        "temp_c": sysinfo.get("temp_c"),
        "throttled": (sysinfo.get("throttled") or {}).get("raw"),
        "rssi": wifi.get("signal_dbm"),
        "bssid": wifi.get("bssid"),
        "retry_pct": wifi.get("tx_retry_pct"),
        "gw": [net.get("gateway", {}).get("loss_pct"), net.get("gateway", {}).get("rtt_avg_ms"),
               net.get("gateway", {}).get("duplicates")],
        "srv": [net.get("server", {}).get("loss_pct"), net.get("server", {}).get("rtt_avg_ms"),
                net.get("server", {}).get("duplicates")],
        "esp": [net.get("station", {}).get("loss_pct"), net.get("station", {}).get("rtt_avg_ms"),
                net.get("station", {}).get("duplicates")] if "station" in net else None,
        "ble": [c["address"] for c in ble.get("centrals", [])],
        "gets": (ble.get("counts") or {}).get("get"),
        "fps": (reader.get("camera") or {}).get("fps"),
        "uptime_s": sysinfo.get("uptime_s"),
    }


# ── keeping and sending ──────────────────────────────────────────────────────

def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def append_history(cfg: dict, line: dict) -> None:
    path = cfg["state_dir"] / "history.jsonl"
    try:
        if path.stat().st_size >= cfg["history_max_bytes"]:
            for index in range(cfg["history_keep"] - 1, 0, -1):
                older = path.with_name(f"history.jsonl.{index}")
                if older.exists():
                    os.replace(older, path.with_name(f"history.jsonl.{index + 1}"))
            os.replace(path, path.with_name("history.jsonl.1"))
    except OSError:
        pass
    with path.open("a") as sink:
        sink.write(json.dumps(line, separators=(",", ":")) + "\n")


def push(cfg: dict, sample: dict) -> Optional[str]:
    """Sends the sample; returns None on success or a short error."""
    if not cfg["push_url"]:
        return None
    body = json.dumps(sample, separators=(",", ":")).encode()
    request = urllib.request.Request(cfg["push_url"], data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return None if 200 <= response.status < 300 else f"HTTP {response.status}"
    except Exception as exc:  # URLError, timeouts, resets
        return str(getattr(exc, "reason", exc))[:120]


def serve(cfg: dict) -> None:
    cfg["state_dir"].mkdir(parents=True, exist_ok=True)
    previous = None
    try:
        previous = json.loads((cfg["state_dir"] / "latest.json").read_text())
    except (OSError, ValueError):
        pass
    push_state = {"failures": 0, "last_ok_utc": None, "last_error": None}
    last_codes: Optional[set] = None
    print(f"tote-cam-health: role={cfg['role']} every {cfg['interval_s']:.0f}s -> {cfg['push_url'] or 'no push'}",
          flush=True)

    while True:
        started = time.monotonic()
        try:
            sample = collect(cfg, previous, push_state)
            write_atomic(cfg["state_dir"] / "latest.json", json.dumps(sample, indent=1))
            append_history(cfg, compact(sample))

            codes = {p["code"] for p in sample["problems"]}
            if codes != last_codes:
                # Only changes go to the journal: `journalctl -t tote-cam-health`
                # reads as a timeline of what went wrong and when it cleared.
                texts = "; ".join(p["text"] for p in sample["problems"]) or "all good"
                print(f"{sample['status'].upper()}: {texts}", flush=True)
                last_codes = codes

            error = push(cfg, sample)
            if error:
                push_state["failures"] += 1
                push_state["last_error"] = error
            else:
                push_state.update(failures=0, last_ok_utc=sample["utc"], last_error=None)
            previous = sample
        except Exception as exc:  # keep sampling whatever happens
            print(f"sample failed: {exc!r}", file=sys.stderr, flush=True)
        time.sleep(max(1.0, cfg["interval_s"] - (time.monotonic() - started)))


def show(cfg: dict) -> None:
    try:
        sample = json.loads((cfg["state_dir"] / "latest.json").read_text())
    except (OSError, ValueError):
        print("No sample yet. Is tote-cam-health running?  systemctl status tote-cam-health")
        return
    print_sample(sample)
    print("\nRecent changes (history.jsonl):")
    changes, last = [], None
    try:
        lines = (cfg["state_dir"] / "history.jsonl").read_text().splitlines()
    except OSError:
        lines = []
    for raw in lines:
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        key = (line["status"], tuple(line["problems"]))
        if key != last:
            changes.append(f"  {line['utc']}  {line['status']:<4}  {', '.join(line['problems']) or '-'}")
            last = key
    print("\n".join(changes[-15:]) or "  (none)")


def print_sample(sample: dict) -> None:
    sysinfo, wifi, reader = sample["system"], sample["wifi"], sample.get("reader") or {}
    ble, cam = reader.get("ble") or {}, reader.get("camera") or {}
    print(f"{sample['utc']}  {sysinfo['hostname']} ({sample['role']})  STATUS {sample['status'].upper()}")
    for problem in sample["problems"]:
        print(f"  [{problem['level']}] {problem['text']}")
    th = sysinfo.get("throttled") or {}
    print(f"System   {sysinfo.get('model') or '?'} · up {sysinfo['uptime_s'] // 3600} h · "
          f"{sysinfo.get('temp_c')} °C · throttled {th.get('raw', '?')} · "
          f"RAM free {sysinfo.get('mem_available_mb')} MB · SD free {sysinfo.get('disk_free_pct')}%")
    if wifi.get("connected"):
        print(f"WiFi     {wifi.get('ssid')} AP {wifi.get('bssid')} ch {wifi.get('channel')} · "
              f"{wifi.get('signal_dbm')} dBm · tx {wifi.get('tx_mbps')} Mb/s · "
              f"retries {wifi.get('tx_retry_pct', '?')}% · ip {wifi.get('ip')}")
    else:
        print("WiFi     not connected")
    for name, result in (sample.get("network") or {}).items():
        print(f"Ping     {name:<8} {result['host']:<16} loss {result.get('loss_pct')}% · "
              f"avg {result.get('rtt_avg_ms', '-')} ms · dup {result.get('duplicates', 0)}")
    centrals = ", ".join(f"{c['address']} ({c['connected_s']} s)" for c in ble.get("centrals", [])) or "none"
    if reader.get("available"):
        print(f"BLE      {reader.get('ble_name')} · advertising {ble.get('advertising')} · station {centrals} · "
              f"last write {ble.get('last_write_s_ago')} s ago · GETs {ble.get('counts', {}).get('get')} · "
              f"last QR sent {ble.get('last_qr_sent')}")
        print(f"Camera   up {cam.get('up')} · {cam.get('fps')} fps · last QR seen {cam.get('last_qr_seen')} "
              f"{cam.get('last_qr_seen_s_ago')} s ago · errors {cam.get('errors')}")
    else:
        print("Reader   no status file")
    services = sample.get("services", {})
    print("Services " + " · ".join(f"{name} {state.get('active')} (restarts {state.get('restarts', '?')})"
                                   for name, state in services.items()))
    push_state = sample.get("push") or {}
    if push_state:
        print(f"Push     last ok {push_state.get('last_ok_utc')} · failures {push_state.get('failures')}"
              + (f" · {push_state['last_error']}" if push_state.get("last_error") else ""))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("run", "once", "show"))
    parser.add_argument("--json", action="store_true", help="once: print raw JSON")
    args = parser.parse_args()
    load_env_file()
    cfg = config()
    if args.action == "run":
        serve(cfg)
    elif args.action == "show":
        show(cfg)
    else:
        previous = None
        try:
            previous = json.loads((cfg["state_dir"] / "latest.json").read_text())
        except (OSError, ValueError):
            pass
        sample = collect(cfg, previous)
        print(json.dumps(sample, indent=1) if args.json else "", end="")
        if not args.json:
            print_sample(sample)


if __name__ == "__main__":
    main()
