#!/usr/bin/env bash
profile=$1
mkdir -p "$profile/Default"
(
  trap '' HUP
  end=$((SECONDS + 2))
  while ((SECONDS < end)); do
    : 2>/dev/null >"$profile/Default/$RANDOM"
  done
) &
exec sleep 60
