#!/usr/bin/env bash
# Args:
#   install: copy the claude-scope launcher to ~/.local/bin/claude-scope, agents.slice and the editor's oomd drop-in to
#     ~/.config/systemd/user, reload the user manager when one runs, and print the editor terminal profile, a one-time
#     operator step (requirement 328). With them the regulator kvb-cpu-reserve.service, enabled and started again, so
#     that the new code runs (requirement 448).
# Environment:
#   KVB_SYSTEMCTL: the systemctl binary, systemctl unless set.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNITS="${HOME}/.config/systemd/user"
BIN="${HOME}/.local/bin"
DROPIN="app-code-oss-.scope.d"
RESERVE="kvb-cpu-reserve.service"

if [[ "${1:-}" != "install" ]]; then
	printf 'usage: agent-scopes.sh install\n' >&2
	exit 2
fi
mkdir -p "${BIN}" "${UNITS}/${DROPIN}"
install -m 0755 "${REPO_ROOT}/scripts/claude-scope.sh" "${BIN}/claude-scope"
install -m 0644 "${REPO_ROOT}/skills/kvb-org-organize/systemd/agents.slice" "${UNITS}/agents.slice"
install -m 0644 "${REPO_ROOT}/skills/kvb-org-organize/systemd/${DROPIN}/kvb-oomd.conf" "${UNITS}/${DROPIN}/kvb-oomd.conf"
install -m 0644 "${REPO_ROOT}/skills/kvb-org-organize/systemd/${RESERVE#kvb-}" "${UNITS}/${RESERVE}"
systemctl="${KVB_SYSTEMCTL:-systemctl}"
if command -v "${systemctl}" &>/dev/null && "${systemctl}" --user show-environment &>/dev/null; then
	"${systemctl}" --user daemon-reload
	"${systemctl}" --user enable "${RESERVE}"
	"${systemctl}" --user restart "${RESERVE}"
fi
printf 'skills: installed %s, agents.slice, the editor oomd drop-in and the processor reserve.\n' "${BIN}/claude-scope"
printf 'skills: one-time step: in Code OSS settings set the integrated terminal profile to run %s (args: --name <agent>), then start each session there and connect it with /ide.\n' "${BIN}/claude-scope"
