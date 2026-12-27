#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"${SUDO_LOG:?}"
cp -- "${@: -2:1}" "${@: -1}"
