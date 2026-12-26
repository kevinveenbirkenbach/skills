#!/usr/bin/env bash
# Environment:
#   SUDO_USER  the operator whose installed Orchestrator client (~/.local/share/kvb-orchestrator/client) goes to the
#     root-owned /opt/kvb-runner/client and whose pinned passkeys go to /etc/kvb-runner/approvers.json (root step 5
#     of requirement 282); rerun after every make orchestrator-install, which make runner-check names as stale code.
# Exit codes:
#   1  the operator's hub .env names no KVB_ORCHESTRATOR_PORT.
#   2  not run as root.
set -euo pipefail

RUNNER="kvb-runner"
RUNNER_HOME="/var/lib/kvb-runner"
UNIT="kvb-orchestrator-docker-runner.service"
CODE="/opt/kvb-runner"
CONFIG="/etc/kvb-runner"

if ((EUID != 0)); then
	echo "unit.sh: run it as root through its operator row (make runner-check)" >&2
	exit 2
fi
operator="${SUDO_USER:?unit.sh: run it with sudo from the operator account}"
operator_home="$(getent passwd "${operator}" | cut -d: -f6)"
hub="${operator_home}/.local/share/kvb-orchestrator"
uid="$(id -u "${RUNNER}")"
port="$(sed -n 's/^KVB_ORCHESTRATOR_PORT=//p' "${hub}/.env" | tail -n 1)"
[[ "${port}" =~ ^[0-9]+$ ]] || {
	echo "unit.sh: ${hub}/.env names no KVB_ORCHESTRATOR_PORT; run make orchestrator-install first" >&2
	exit 1
}
install -d -o root -g root -m 0755 "${CODE}" "${CONFIG}"
rm -rf "${CODE}/client"
cp -rL "${hub}/client" "${CODE}/client"
find "${CODE}/client" \( -name __pycache__ -o -name '*.py[co]' \) -prune -exec rm -rf {} +
chown -R root:root "${CODE}/client"
chmod -R go-w "${CODE}/client"
install -o root -g root -m 0644 "${operator_home}/.config/kvb-orchestrator/approvers.json" "${CONFIG}/approvers.json"
install -d -o "${RUNNER}" -g "${RUNNER}" -m 0700 "${RUNNER_HOME}/state" "${RUNNER_HOME}/workspaces"
sed -e "s|@UID@|${uid}|g" -e "s|@PORT@|${port}|g" "${hub}/systemd/${UNIT}" >"/etc/systemd/system/${UNIT}"
chmod 0644 "/etc/systemd/system/${UNIT}"
systemctl daemon-reload
systemctl enable "${UNIT}"
systemctl restart "${UNIT}"
systemctl show "${UNIT}" -p User -p Environment -p ActiveState
