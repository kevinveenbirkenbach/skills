#!/usr/bin/env bash
set -euo pipefail

sudo apt-get update
sudo apt-get install -y --no-install-recommends xvfb xauth libgl1-mesa-dri libglx-mesa0 libegl-mesa0 pulseaudio
pulseaudio --start --exit-idle-time=-1
exec xvfb-run --auto-servernum --server-args="-screen 0 1920x1080x24" make e2e
