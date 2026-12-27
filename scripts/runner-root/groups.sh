#!/usr/bin/env bash
# Environment:
#   SUDO_USER  the operator removed from the docker group (root step 7 of requirement 282, the cutover); new logins
#     pick the change up, a running session keeps its groups until it ends.
# Exit codes:
#   1  kvb-orchestrator-docker-runner.service is not active, so Docker jobs would lose their runner.
#   2  not run as root.
set -euo pipefail

UNIT="kvb-orchestrator-docker-runner.service"

if ((EUID != 0)); then
	echo "groups.sh: run it as root through its operator row (make runner-check)" >&2
	exit 2
fi
operator="${SUDO_USER:?groups.sh: run it with sudo from the operator account}"
if [[ "$(systemctl is-active "${UNIT}")" != "active" ]]; then
	echo "groups.sh: ${UNIT} is not active; start the rootless runner before the cutover" >&2
	exit 1
fi
if id -nG "${operator}" | tr ' ' '\n' | grep -qx docker; then
	gpasswd -d "${operator}" docker
fi
id -nG "${operator}"
