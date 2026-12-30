#!/usr/bin/env bash
set -euo pipefail
store="${HOME}/keyring"
case "$1" in
	lookup) cat "${store}" ;;
	store) cat >"${store}" ;;
	*) exit 64 ;;
esac
