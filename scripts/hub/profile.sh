#!/usr/bin/env bash
# Args:
#   <seconds>: how long to watch the running Orchestrator before profile.py names its dearest requests
set -euo pipefail

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
hub="${HOME}/.local/share/kvb-orchestrator"

if [[ $# -ne 1 || ! "$1" =~ ^[1-9][0-9]*$ ]]; then
	echo "usage: make orchestrator-profile SECONDS=<seconds>" >&2
	exit 2
fi
box="$(docker compose --file "${hub}/compose.yml" ps --status running --quiet hub)"
if [[ -z "${box}" ]]; then
	echo "skills: the container of the Orchestrator does not run; start it with: scripts/orchestrator.sh start" >&2
	exit 1
fi
init="$(docker inspect --format '{{.State.Pid}}' "${box}")"
port="$(sed -n 's/^KVB_ORCHESTRATOR_PORT=//p' "${hub}/.env")"
python3 -B "${here}/profile.py" "${port}" "$(pgrep --oldest --parent "${init}")" "$1" docker logs --since '{since}' "${box}"
