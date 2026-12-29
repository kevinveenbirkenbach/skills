#!/usr/bin/env bash
# Param: $1 - the file that takes how the write ended: closed or written.
# Environment:
#   KVB_ROW_VERDICT  the file of the runner, whose folder is mounted read-only here as in an agent's sandbox.
set -euo pipefail
root="$(dirname -- "$(dirname -- "${KVB_ROW_VERDICT}")")"
mount --bind "${root}" "${root}"
mount -o remount,bind,ro "${root}"
if printf 'refused: an agent says so\n' >"${KVB_ROW_VERDICT}"; then echo written; else echo closed; fi >"$1"
