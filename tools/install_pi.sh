#!/usr/bin/env bash
# Installs Rspi_QR_BLE on a Raspberry Pi as a systemd service.
#
#   sudo bash tools/install_pi.sh             # inbound: QR-Reader, default UUIDs
#   sudo bash tools/install_pi.sh outbound    # QR-Reader-OUT, its own UUIDs
#
# Outbound gets systemd/rspi-qr-ble.outbound.conf as a drop-in; inbound has
# it removed, so re-running with the other role switches a Pi cleanly.
#
# Runs as root but installs for the user who called sudo, from wherever the
# repo sits, so the unit file's /home/pi paths are rewritten on the way in.
# Safe to re-run.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo" >&2
  exit 1
fi

RUN_USER="${SUDO_USER:-pi}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROLE="${1:-inbound}"
DROPIN=/etc/systemd/system/rspi-qr-ble.service.d/outbound.conf

case "${ROLE}" in
  inbound|outbound) ;;
  *) echo "Unknown role '${ROLE}': expected inbound or outbound" >&2; exit 1 ;;
esac

echo "== [1/6] System packages"
apt-get update
# Trixie renamed it in the time64 transition; Bookworm still has libzbar0.
ZBAR_PKG=libzbar0t64
apt-cache show "${ZBAR_PKG}" >/dev/null 2>&1 || ZBAR_PKG=libzbar0
apt-get install -y \
  bluetooth bluez bluez-tools \
  python3-dbus python3-gi python3-opencv python3-picamera2 \
  python3-venv "${ZBAR_PKG}"

echo "== [2/6] BlueZ in experimental mode (custom GATT server + advertisement)"
BLUETOOTHD="$(command -v bluetoothd || echo /usr/libexec/bluetooth/bluetoothd)"
mkdir -p /etc/systemd/system/bluetooth.service.d
cat > /etc/systemd/system/bluetooth.service.d/experimental.conf <<EOF
[Service]
ExecStart=
ExecStart=${BLUETOOTHD} -E
EOF
rfkill unblock bluetooth || true
systemctl daemon-reload
systemctl restart bluetooth

echo "== [3/6] Groups for ${RUN_USER}"
usermod -aG bluetooth,video "${RUN_USER}"

echo "== [4/6] Virtualenv in ${REPO_DIR}/.venv"
sudo -u "${RUN_USER}" bash -c "
  set -e
  cd '${REPO_DIR}'
  python3 -m venv --system-site-packages .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -e '.[zbar]'
  .venv/bin/python -c 'import cv2, pyzbar.pyzbar, picamera2, dbus, gi; print(\"imports ok, OpenCV\", cv2.__version__)'
"

echo "== [5/6] systemd units"
for unit in rspi-qr-ble.service qr-live.service; do
  sed -e "s|^User=.*|User=${RUN_USER}|" \
      -e "s|/home/pi/Tote/Rspi_QR_BLE|${REPO_DIR}|g" \
      "${REPO_DIR}/systemd/${unit}" > "/etc/systemd/system/${unit}"
done
if [[ "${ROLE}" == outbound ]]; then
  mkdir -p "$(dirname "${DROPIN}")"
  cp "${REPO_DIR}/systemd/rspi-qr-ble.outbound.conf" "${DROPIN}"
else
  rm -f "${DROPIN}"
fi
echo "Role: ${ROLE}"
systemctl daemon-reload
# qr-live is never enabled: a reboot always comes back up as the scanner.
systemctl enable rspi-qr-ble.service
systemctl restart rspi-qr-ble.service

echo "== [6/6] Status"
sleep 10
systemctl --no-pager status rspi-qr-ble.service || true
journalctl -u rspi-qr-ble --no-pager -n 20 || true

echo "== Health service (tote-cam-health)"
bash "${REPO_DIR}/tools/install_cam_health.sh" "${ROLE}"

echo "== LISTO"
