#!/usr/bin/env bash
# Args:
#   $1: the prompt sudo shows; Ansible's become password file call passes none.
# Environment:
#   KVB_ASKPASS: the graphical askpass desktop.askpass() found.
# Returns:
#   The dialog's secret on stdout and exit 0; "askpass cancelled" on stderr
#   and exit 1 when the dialog is cancelled or fails.
set -u
prompt="${1:-Password for the Orchestrator row:}"
program="${KVB_ASKPASS:-}"
[[ -n "${program}" ]] || {
	echo "askpass cancelled: KVB_ASKPASS is not set" >&2
	exit 1
}
case "${program##*/}" in
kdialog) "${program}" --title "Orchestrator" --password "${prompt}" ;;
zenity) "${program}" --password --title "${prompt}" ;;
*) "${program}" "${prompt}" ;;
esac || {
	echo "askpass cancelled" >&2
	exit 1
}
