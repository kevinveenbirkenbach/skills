#!/bin/sh
: > "$0.ran"
exec "/usr/bin/$(basename "$0")" "$@"
