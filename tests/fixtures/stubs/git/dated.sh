#!/bin/sh
GIT_COMMITTER_DATE="$(cat "$0.date")"
export GIT_COMMITTER_DATE
PATH="${PATH#*:}"
exec git "$@"
