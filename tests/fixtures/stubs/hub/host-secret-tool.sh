#!/bin/sh
touch "${0%/*}/asked"
cat "${0%/*}/stored"
