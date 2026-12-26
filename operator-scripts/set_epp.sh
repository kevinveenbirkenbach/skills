#!/usr/bin/env bash
# Param: $1 - energy performance preference, one of the manifest's enum; runs as root through kvb-opscript.
set -euo pipefail
epp="$1"
grep -qw -- "${epp}" /sys/devices/system/cpu/cpufreq/policy0/energy_performance_available_preferences
echo "${epp}" | tee /sys/devices/system/cpu/cpufreq/policy*/energy_performance_preference >/dev/null
echo "w /sys/devices/system/cpu/cpufreq/policy*/energy_performance_preference - - - - ${epp}" >/etc/tmpfiles.d/90-epp.conf
grep -H . /sys/devices/system/cpu/cpufreq/policy*/energy_performance_preference
