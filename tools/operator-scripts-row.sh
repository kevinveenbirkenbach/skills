#!/usr/bin/env bash
# Param: $1 the port of the hub.
# Outputs:
#   the terminal row of the first operator-scripts install (requirement 307): it copies the installer and its library
#   to /root, compares both with the checksums they have now, and installs only a tree with the digest it has now.
#   Changes nothing.
set -euo pipefail

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALLER="${REPO_ROOT}/operator-scripts/install.py"
LIBRARY="${REPO_ROOT}/orchestrator/client/opscripts.py"
ROOT="/root/kvb-operator-install"

digest="$(/usr/bin/python3 -I -B "${INSTALLER}" digest --repo "${REPO_ROOT}")"
sums="$(printf '%s  %s\n%s  %s' "$(sha256sum <"${INSTALLER}" | cut -d' ' -f1)" "${ROOT}/install.py" "$(sha256sum <"${LIBRARY}" | cut -d' ' -f1)" "${ROOT}/lib/opscripts.py")"
printf 'sudo install -D -m 0600 %q %q && sudo install -D -m 0600 %q %q && echo %q | sudo sha256sum -c - && ' "${INSTALLER}" "${ROOT}/install.py" "${LIBRARY}" "${ROOT}/lib/opscripts.py" "${sums}"
printf 'sudo /usr/bin/python3 -I -B %q --bootstrap --digest %q --repo %q --user %q --approvers %q --origin %q\n' "${ROOT}/install.py" "${digest}" "${REPO_ROOT}" "$(id -un)" "${HOME}/.config/kvb-orchestrator/approvers.json" "http://localhost:$1"
