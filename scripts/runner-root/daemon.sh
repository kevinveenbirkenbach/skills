#!/usr/bin/env bash
set -euo pipefail

RUNNER="kvb-runner"
RUNNER_HOME="/var/lib/kvb-runner"

if ((EUID != 0)); then
	echo "daemon.sh: run it as root through its operator row (make runner-check)" >&2
	exit 2
fi
command -v dockerd-rootless-setuptool.sh >/dev/null || {
	echo "daemon.sh: dockerd-rootless-setuptool.sh not found; install docker's rootless extras first" >&2
	exit 1
}
uid="$(id -u "${RUNNER}")"
systemctl start "user@${uid}.service"
as_runner() {
	runuser -u "${RUNNER}" -- env -i PATH=/usr/bin:/bin HOME="${RUNNER_HOME}" XDG_RUNTIME_DIR="/run/user/${uid}" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${uid}/bus" "$@"
}
as_runner dockerd-rootless-setuptool.sh install
as_runner systemctl --user enable --now docker.service
as_runner docker --host "unix:///run/user/${uid}/docker.sock" info --format '{{json .SecurityOptions}}'
