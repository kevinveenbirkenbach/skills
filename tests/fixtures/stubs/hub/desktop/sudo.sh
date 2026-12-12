#!/bin/sh
[ "$1" = -A ] || exit 90
shift
answer=$("$SUDO_ASKPASS" "[sudo] password:") || exit 1
[ "$answer" = "$DESKTOP_STUB_SECRET" ] || { echo "sudo: wrong password" >&2; exit 1; }
exec "$@"
