#!/usr/bin/env bash
# Param: $@ - as git takes them
# Environment:
#   REAL_GIT  the git behind this one
#   LACKS     log, for a git whose log fails, or format, for one that does not know --show-object-format
set -euo pipefail
if [ "$LACKS" = log ] && [[ " $* " == *" log "* && " $* " == *" --raw "* ]]; then exit 128; fi
if [ "$LACKS" = format ] && [[ " $* " == *" --show-object-format "* ]]; then
	echo --show-object-format
	exit 0
fi
exec "$REAL_GIT" "$@"
