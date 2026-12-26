#!/usr/bin/env bash
set -uo pipefail
echo "== date"
date -Is
echo "== loadavg"
cat /proc/loadavg
echo "== pressure"
grep -H . /proc/pressure/cpu /proc/pressure/io /proc/pressure/memory
echo "== free"
free -m
echo "== vmstat 5s x3 (si/so = swap in/out pages)"
vmstat -w 5 3
echo "== swap per command (MB, top 20)"
grep -H VmSwap /proc/[0-9]*/status 2>/dev/null | awk '{split($1,p,"/"); kb=$2; if (kb>0) { c=""; f="/proc/" p[3] "/comm"; getline c < f; close(f); s[c]+=kb } } END { for (k in s) printf "%8.0f %s\n", s[k]/1024, k }' | sort -rn | head -20
echo "== rss per command (MB, top 20)"
ps -eo comm=,rss= | awk '{s[$1]+=$2; n[$1]++} END { for (k in s) printf "%8.0f %4d %s\n", s[k]/1024, n[k], k }' | sort -rn | head -20
echo "== cpu per command (% summed, top 20)"
ps -eo comm=,pcpu= | awk '{s[$1]+=$2} END { for (k in s) printf "%7.1f %s\n", s[k], k }' | sort -rn | head -20
echo "== process count per command (top 15)"
ps -eo comm= | sort | uniq -c | sort -rn | head -15
echo "== docker containers"
docker ps --format '{{.Names}}' | wc -l
docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}}' | sort -k2 -rn | head -25
echo "== disk io (5s)"
before="$(cat /proc/diskstats)"
sleep 5
after="$(cat /proc/diskstats)"
paste <(echo "${before}") <(echo "${after}") | awk '$3 !~ /loop|ram/ { r=($20-$6)*512/5/1048576; w=($24-$10)*512/5/1048576; t=($27-$13)/50; if (r+w>0.1) printf "%-12s read %6.1f MB/s write %6.1f MB/s busy %5.1f %%\n", $3, r, w, t }'
echo "== cpu governor / freq"
cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null
grep -m3 MHz /proc/cpuinfo
echo "== zram / swappiness"
cat /proc/sys/vm/swappiness
cat /proc/swaps
