#!/usr/bin/env bash
# Installs the camera health service (tools/cam_health.py) on a reader Pi.
#
#   sudo bash tools/install_cam_health.sh inbound    # station 192.168.100.21
#   sudo bash tools/install_cam_health.sh outbound   # station 192.168.100.22
#
# Runs as the user who called sudo, from wherever the repo sits. Safe to
# re-run. A reader started before this version writes no status file; the
# script restarts it once in that case (the station relinks in ~15 s, so do it
# when no tote is waiting for its ID).
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo" >&2
  exit 1
fi

RUN_USER="${SUDO_USER:-pi}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROLE="${1:-inbound}"
case "${ROLE}" in
  inbound)  STATION_IP=192.168.100.21 ;;
  outbound) STATION_IP=192.168.100.22 ;;
  *) echo "Unknown role '${ROLE}': expected inbound or outbound" >&2; exit 1 ;;
esac

for tool in iw ping ip systemctl busctl; do
  command -v "${tool}" >/dev/null || echo "warning: ${tool} not found, that part of the report stays empty"
done

sed -e "s|^User=.*|User=${RUN_USER}|" \
    -e "s|/home/pi/Tote/Rspi_QR_BLE|${REPO_DIR}|g" \
    -e "s|^Environment=CAM_ROLE=.*|Environment=CAM_ROLE=${ROLE}|" \
    -e "s|^Environment=STATION_IP=.*|Environment=STATION_IP=${STATION_IP}|" \
    "${REPO_DIR}/systemd/tote-cam-health.service" > /etc/systemd/system/tote-cam-health.service
systemctl daemon-reload
systemctl enable tote-cam-health.service
systemctl restart tote-cam-health.service

STATUS=/dev/shm/rspi-qr-ble-status.json
if [[ ! -f "${STATUS}" ]] && systemctl is-active --quiet rspi-qr-ble; then
  echo "Restarting the reader once so it starts writing ${STATUS}"
  systemctl restart rspi-qr-ble
fi

sleep 20
sudo -u "${RUN_USER}" /usr/bin/python3 "${REPO_DIR}/tools/cam_health.py" show || true
echo "== Health service installed (role ${ROLE}). Timeline: journalctl -t tote-cam-health"
