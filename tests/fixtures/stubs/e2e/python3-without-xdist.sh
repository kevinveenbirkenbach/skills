#!/usr/bin/env bash
set -euo pipefail

case "$*" in
*"import xdist"*) exit 1 ;;
*) exit 97 ;;
esac
