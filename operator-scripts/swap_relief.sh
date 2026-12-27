#!/usr/bin/env bash
# Param: $1 - headroom in MB that must stay available after swap is pulled back into RAM; runs as root through kvb-opscript.
set -euo pipefail
headroom_mb="$1"
sysctl -w vm.swappiness=10
echo 'vm.swappiness=10' >/etc/sysctl.d/90-swappiness.conf
available_mb=$(awk '/^MemAvailable:/ {print int($2/1024)}' /proc/meminfo)
swap_used_mb=$(awk '/^SwapTotal:/ {t=$2} /^SwapFree:/ {f=$2} END {print int((t-f)/1024)}' /proc/meminfo)
echo "MemAvailable ${available_mb} MB, swap used ${swap_used_mb} MB, headroom ${headroom_mb} MB"
if ((available_mb < swap_used_mb + headroom_mb)); then
	echo "refused: not enough RAM to pull swap back safely; swappiness 10 is set, retry after idle stacks are gone"
	exit 3
fi
swapoff -a
swapon -a
free -m
