#!/bin/sh
PATH="${PATH#*:}"
sleep 0.4
exec git "$@"
