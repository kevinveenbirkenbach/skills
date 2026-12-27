#!/bin/sh
printf '%s' "$GIT_TERMINAL_PROMPT" > "$0.prompt"
exec sleep 30
