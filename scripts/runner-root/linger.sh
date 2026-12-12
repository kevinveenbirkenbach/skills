#!/usr/bin/env bash
set -euo pipefail

RUNNER="kvb-runner"

if ((EUID != 0)); then
	echo "linger.sh: run it as root through its operator row (make runner-check)" >&2
	exit 2
fi
loginctl enable-linger "${RUNNER}"
loginctl show-user "${RUNNER}" -p Linger
