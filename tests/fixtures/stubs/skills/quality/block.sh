#!/bin/sh
echo "QUALITY $*" >> "$FAKE_LOG"
cat "$0.report"
exit 1
