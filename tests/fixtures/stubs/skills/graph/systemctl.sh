#!/bin/sh
echo "$*" >> "$FAKE_SYSTEMCTL_LOG"
if [ "$2" = is-active ]; then
  if [ "$FAKE_UNIT" = active ]; then echo active; exit 0; fi
  echo inactive
  exit 3
fi
exit 0
