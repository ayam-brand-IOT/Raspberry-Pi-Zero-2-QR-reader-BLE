#!/usr/bin/env bash
# Installs the camera health service (tools/cam_health.py) on a reader Pi.
#
#   sudo bash tools/install_cam_health.sh inbound    # system unit, station 192.168.100.21
#   bash tools/install_cam_health.sh outbound        # no sudo: user unit, station 192.168.100.22
#
# Without sudo it installs a systemd *user* unit. That needs lingering for the
# user (`loginctl enable-linger <user>`, already on for the camera Pis because
# tote-thermal runs the same way) so it starts at boot without a login.
#
# Safe to re-run. A reader started before this version writes no status file;
# the script restarts it once in that case (the station relinks in ~15 s, so do
# it when no tote is waiting for its ID). The reader runs as the Pi's user, so
# killing its process is enough: systemd starts it again (Restart=always).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROLE="${1:-inbound}"
case "${ROLE}" in
  inbound)  STATION_IP=192.168.100.21 ;;
  outbound) STATION_IP=192.168.100.22 ;;
  *) echo "Unknown role '${ROLE}': expected inbound or outbound" >&2; exit 1 ;;
esac

for tool in iw ping ip systemctl busctl; do
  PATH="${PATH}:/usr/sbin:/sbin" command -v "${tool}" >/dev/null \
    || echo "warning: ${tool} not found, that part of the report stays empty"
done

render() {
  sed -e "s|/home/pi/Tote/Rspi_QR_BLE|${REPO_DIR}|g" \
      -e "s|^Environment=CAM_ROLE=.*|Environment=CAM_ROLE=${ROLE}|" \
      -e "s|^Environment=STATION_IP=.*|Environment=STATION_IP=${STATION_IP}|" \
      "$@" "${REPO_DIR}/systemd/tote-cam-health.service"
}

if [[ $EUID -eq 0 ]]; then
  RUN_USER="${SUDO_USER:-pi}"
  render -e "s|^User=.*|User=${RUN_USER}|" > /etc/systemd/system/tote-cam-health.service
  systemctl daemon-reload
  systemctl enable tote-cam-health.service
  systemctl restart tote-cam-health.service
  AS_USER=(sudo -u "${RUN_USER}")
else
  RUN_USER="$(id -un)"
  if [[ ! -e "/var/lib/systemd/linger/${RUN_USER}" ]]; then
    echo "warning: lingering is off for ${RUN_USER}: the service only runs while logged in." >&2
    echo "         Fix once with: sudo loginctl enable-linger ${RUN_USER}" >&2
  fi
  UNIT_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/systemd/user"
  mkdir -p "${UNIT_DIR}"
  # A user manager has no User=, no network-online.target and no multi-user.target.
  render -e "/^User=/d" -e "/network-online.target/d" -e "/^After=/d" \
         -e "s|^WantedBy=multi-user.target|WantedBy=default.target|" \
         > "${UNIT_DIR}/tote-cam-health.service"
  systemctl --user daemon-reload
  systemctl --user enable tote-cam-health.service
  systemctl --user restart tote-cam-health.service
  AS_USER=()
fi

STATUS=/dev/shm/rspi-qr-ble-status.json
PID="$(systemctl show rspi-qr-ble -p MainPID --value 2>/dev/null || echo 0)"
if [[ ! -f "${STATUS}" && "${PID}" != 0 ]]; then
  echo "Restarting the reader once so it starts writing ${STATUS}"
  if [[ $EUID -eq 0 ]]; then systemctl restart rspi-qr-ble; else kill "${PID}"; fi
fi

sleep 75     # the reader needs ~15 s, the first sample comes after one interval
"${AS_USER[@]}" /usr/bin/python3 "${REPO_DIR}/tools/cam_health.py" show || true
echo "== Health service installed (role ${ROLE}, ${RUN_USER}). Timeline: journalctl -t tote-cam-health"
