#!/usr/bin/env bash
# Param: $@ - options of xvfb-run and the command of a display.
echo "$*" >"$(dirname -- "$0")/display"
