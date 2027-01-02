#!/bin/sh
printf '%s\n' "$@" "size=${CLAUDE_CODE_AUTO_COMPACT_WINDOW:-none}"
