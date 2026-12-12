#!/bin/sh
case "$*" in
  *"$FAKE_SLOW_ON"*)
    echo x >> "$0.count"
    if [ "$(wc -l < "$0.count")" -le "$FAKE_SLOW_TIMES" ]; then sleep 8; fi
    ;;
esac
exec "$FAKE_REAL_GIT" "$@"
