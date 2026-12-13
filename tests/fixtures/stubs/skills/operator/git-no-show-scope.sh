#!/bin/sh
case " $* " in *" --show-scope "*) exit 129;; esac
exec "$(dirname "$0")/git.real" "$@"
