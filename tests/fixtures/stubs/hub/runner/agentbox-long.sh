#!/usr/bin/env bash
set -euo pipefail
sleep 300 &
echo $! > "$(dirname "$0")/helper.pid"
echo "long agent began"
wait
