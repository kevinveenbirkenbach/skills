#!/bin/sh
printf '%s\n' "$*" >> "$0.calls"
exec "$STUB_REAL_GIT" "$@"
