#!/usr/bin/env sh
# Param: $1 the folder of the test, whose bin/docker starts once `turn` stands there
touch "$1/ready"
while [ ! -e "$1/turn" ]; do sleep 0.1; done
"$1/bin/docker" 600
