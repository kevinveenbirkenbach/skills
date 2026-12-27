#!/bin/sh
for word in "$@"; do
  case "$word" in
    --user-data-dir=*) profile=${word#*=} ;;
  esac
  if [ "$before" = --profile ]; then
    profile=$word
  fi
  before=$word
done
trap 'sleep 0.6; mkdir -p "$profile/Default"; echo late >"$profile/Default/State"; touch "$0.ended"; exit 0' TERM
cat "$0.banner" >&2
while :; do
  sleep 0.1
done
