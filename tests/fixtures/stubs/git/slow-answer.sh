#!/bin/sh
PATH="${PATH#*:}"
case "$*" in
	*hash-object* | *HEAD:*) sleep 5 ;;
esac
exec git "$@"
