#!/bin/sh
[ "$1" = -ic ] || exit 97
exec /bin/sh -c "$2"
