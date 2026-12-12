#!/usr/bin/env bash
# Args:
#   install: copy the claude-scope launcher to ~/.local/bin/claude-scope, agents.slice and the editor's oomd drop-in to
#     ~/.config/systemd/user, reload the user manager when one runs, and print the editor terminal profile, a one-time
#     operator step (requirement 328).
# Environment:
#   KVB_SYSTEMCTL: the systemctl binary, systemctl unless set.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNITS="${HOME}/.config/systemd/user"
BIN="${HOME}/.local/bin"
DROPIN="app-code-oss-.scope.d"

if [[ "${1:-}" != "install" ]]; then
	printf 'usage: agent-scopes.sh install\n' >&2
	exit 2
fi
mkdir -p "${BIN}" "${UNITS}/${DROPIN}"
install -m 0755 "${REPO_ROOT}/scripts/claude-scope.sh" "${BIN}/claude-scope"
install -m 0644 "${REPO_ROOT}/skills/kvb-org-organize/systemd/agents.slice" "${UNITS}/agents.slice"
install -m 0644 "${REPO_ROOT}/skills/kvb-org-organize/systemd/${DROPIN}/kvb-oomd.conf" "${UNITS}/${DROPIN}/kvb-oomd.conf"
systemctl="${KVB_SYSTEMCTL:-systemctl}"
if command -v "${systemctl}" &>/dev/null && "${systemctl}" --user show-environment &>/dev/null; then
	"${systemctl}" --user daemon-reload
fi
printf 'skills: installed %s, agents.slice and the editor oomd drop-in.\n' "${BIN}/claude-scope"
printf 'skills: one-time step: in Code OSS settings set the integrated terminal profile to run %s (args: --name <agent>), then start each session there and connect it with /ide.\n' "${BIN}/claude-scope"
