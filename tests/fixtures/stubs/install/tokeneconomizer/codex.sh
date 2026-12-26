#!/bin/sh
echo "$*" >> "$CALLS/codex.log"
case "$*" in
  "plugin marketplace list") cat "$CALLS/codex.marketplaces" 2>/dev/null ;;
  "plugin marketplace add "*) echo "$4" >> "$CALLS/codex.marketplaces" ;;
esac
exit 0
