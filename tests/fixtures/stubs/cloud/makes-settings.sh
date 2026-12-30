#!/bin/sh
mkdir -p .claude
exec "$(dirname "$0")/claude" "$@"
