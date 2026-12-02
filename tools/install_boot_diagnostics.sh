#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo" >&2
  exit 1
fi

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
for executable in python3 systemctl journalctl systemd-tmpfiles; do
  command -v "${executable}" >/dev/null
done

install -D -m 0755 "${REPO_DIR}/tools/boot_diagnostics.py" \
  /usr/local/sbin/tote-boot-diagnostics
install -D -m 0644 "${REPO_DIR}/systemd/60-tote-reboot-diagnostics.conf" \
  /etc/systemd/journald.conf.d/60-tote-reboot-diagnostics.conf
for unit in tote-boot-health.service tote-boot-health.timer; do
  install -m 0644 "${REPO_DIR}/systemd/${unit}" "/etc/systemd/system/${unit}"
done

systemd-tmpfiles --create --prefix /var/log/journal
systemctl daemon-reload
systemctl restart systemd-journald.service
journalctl --flush
systemctl enable --now tote-boot-health.timer
systemctl start tote-boot-health.service
journalctl --sync

systemctl is-active --quiet tote-boot-health.timer
record="$(journalctl --directory=/var/log/journal -t tote-boot-health -n 1 -o cat --no-pager)"
printf '%s\n' "${record}" | python3 -c \
  'import json, sys; record = json.load(sys.stdin); assert record.get("boot_id")'
echo "Persistent journal and health timer verified."
echo "Inspect reboot evidence with: sudo /usr/local/sbin/tote-boot-diagnostics report"
