#!/usr/bin/env bash
# Param: $1 - the option --kill-after of the real timeout.
# Param: $2 - the seconds the caller grants; one passes here in their place.
# Param: $@ - the command after them.
set -euo pipefail
shift 2
real="$(PATH="$(getconf PATH)" command -v timeout)"
exec "$real" --kill-after=1 1 "$@"
