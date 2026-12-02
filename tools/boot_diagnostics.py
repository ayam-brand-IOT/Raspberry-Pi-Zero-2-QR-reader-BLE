#!/usr/bin/python3
"""Capture Pi health and inspect the evidence surrounding a reboot."""

import argparse
import datetime
import json
from pathlib import Path
import socket
import subprocess


def read_value(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def command_output(arguments):
    try:
        result = subprocess.run(
            arguments, capture_output=True, text=True, timeout=15, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"Unavailable: {error}"
    if result.returncode:
        return result.stderr.strip() or result.stdout.strip() or (
            f"Command exited with status {result.returncode}"
        )
    return result.stdout.strip()


def snapshot():
    memory = {}
    for line in (read_value("/proc/meminfo") or "").splitlines():
        name, value = line.split(":", 1)
        if name in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
            memory[name] = value.strip()
    wireless = next(
        (line.strip() for line in (read_value("/proc/net/wireless") or "").splitlines()
         if "wlan0:" in line),
        None,
    )
    return {
        "timestamp": datetime.datetime.now().astimezone().isoformat(),
        "hostname": socket.gethostname(),
        "boot_id": read_value("/proc/sys/kernel/random/boot_id"),
        "uptime": read_value("/proc/uptime"),
        "loadavg": read_value("/proc/loadavg"),
        "memory": memory,
        "memory_pressure": read_value("/proc/pressure/memory"),
        "throttled": command_output(["/usr/bin/vcgencmd", "get_throttled"]),
        "temperature": command_output(["/usr/bin/vcgencmd", "measure_temp"]),
        "watchdog_bootstatus": read_value("/sys/class/watchdog/watchdog0/bootstatus"),
        "wifi_counters": wireless,
        "clock_synchronized": command_output(
            ["timedatectl", "show", "--property=NTPSynchronized", "--value"]
        ),
    }


def report():
    print("Current health", flush=True)
    print(json.dumps(snapshot(), indent=2), flush=True)
    sections = [
        ("Retained boots", ["journalctl", "--list-boots", "--no-pager"]),
        ("End of previous boot", [
            "journalctl", "-b", "-1", "-n", "120", "-o", "short-iso", "--no-pager",
        ]),
        ("Previous boot restart and failure events", [
            "journalctl", "-b", "-1", "-n", "80", "-o", "short-iso", "--no-pager",
            "--case-sensitive=no", "--grep",
            "reboot|shutdown|watchdog|voltage|panic|out of memory|oom-kill|"
            "segfault|I/O error|EXT4-fs error",
        ]),
        ("Previous boot health samples", [
            "journalctl", "-b", "-1", "-t", "tote-boot-health", "-n", "10",
            "-o", "cat", "--no-pager",
        ]),
        ("Current boot kernel warnings", [
            "journalctl", "-b", "-k", "-p", "warning", "-n", "40",
            "-o", "short-iso", "--no-pager",
        ]),
    ]
    for title, arguments in sections:
        print(f"\n{title}", flush=True)
        print(command_output(arguments), flush=True)
    for directory in (Path("/sys/fs/pstore"), Path("/var/lib/systemd/pstore")):
        print(f"\nCrash archive {directory}", flush=True)
        try:
            files = sorted(str(path) for path in directory.iterdir())
            print("\n".join(files) or "No archived files", flush=True)
        except OSError as error:
            print(f"Unavailable: {error}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "report"))
    action = parser.parse_args().action
    if action == "snapshot":
        print(json.dumps(snapshot()), flush=True)
    else:
        report()


if __name__ == "__main__":
    main()
