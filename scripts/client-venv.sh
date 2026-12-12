#!/usr/bin/env bash
# Param: $1 - the installed hub directory, whose client-venv is rebuilt from client/requirements.txt,
#   hash-pinned wheels only, unless the venv already holds that file's pins for this python3.
# Exit codes:
#   1  the rebuild failed.
set -euo pipefail

hub="${1:?usage: client-venv.sh <hub directory>}"
venv="${hub}/client-venv"
stamp="${venv}/.requirements.sha256"
want="$({ python3 --version; cat "${hub}/client/requirements.txt"; } | sha256sum | cut -d' ' -f1)"
if [[ -x "${venv}/bin/python3" && -f "${stamp}" && "$(cat "${stamp}")" == "${want}" ]]; then
	exit 0
fi
rm -rf "${venv}"
PYTHONDONTWRITEBYTECODE=1 python3 -m venv "${venv}"
PYTHONDONTWRITEBYTECODE=1 "${venv}/bin/pip" install --quiet --no-compile --require-hashes --only-binary=:all: -r "${hub}/client/requirements.txt"
find "${venv}" \( -name __pycache__ -o -name '*.py[co]' \) -prune -exec rm -rf {} +
printf '%s\n' "${want}" >"${stamp}"
