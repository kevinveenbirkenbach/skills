#!/usr/bin/env bash
set -euo pipefail

RUNNER="kvb-runner"
COUNT=65536
FLOOR=100000

if ((EUID != 0)); then
	echo "subids.sh: run it as root through its operator row (make runner-check)" >&2
	exit 2
fi
getent passwd "${RUNNER}" >/dev/null || {
	echo "subids.sh: no user ${RUNNER}; run the user step first" >&2
	exit 1
}
touch /etc/subuid /etc/subgid
start="$(awk -F: -v floor="${FLOOR}" 'BEGIN { top = floor } NF >= 3 && $2 + $3 > top { top = $2 + $3 } END { print top }' /etc/subuid /etc/subgid)"
last=$((start + COUNT - 1))
if ! grep -q "^${RUNNER}:" /etc/subuid; then
	usermod --add-subuids "${start}-${last}" "${RUNNER}"
fi
if ! grep -q "^${RUNNER}:" /etc/subgid; then
	usermod --add-subgids "${start}-${last}" "${RUNNER}"
fi
grep "^${RUNNER}:" /etc/subuid /etc/subgid
