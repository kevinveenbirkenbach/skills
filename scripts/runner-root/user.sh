#!/usr/bin/env bash
set -euo pipefail

RUNNER="kvb-runner"
RUNNER_HOME="/var/lib/kvb-runner"

if ((EUID != 0)); then
	echo "user.sh: run it as root through its operator row (make runner-check)" >&2
	exit 2
fi
if ! getent passwd "${RUNNER}" >/dev/null; then
	useradd --system --user-group --create-home --home-dir "${RUNNER_HOME}" --shell "$(command -v nologin || echo /usr/bin/nologin)" "${RUNNER}"
fi
chmod 0700 "${RUNNER_HOME}"
for group in docker wheel sudo; do
	if id -nG "${RUNNER}" | tr ' ' '\n' | grep -qx "${group}"; then
		gpasswd -d "${RUNNER}" "${group}"
	fi
done
id "${RUNNER}"
