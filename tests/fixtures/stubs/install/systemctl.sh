#!/bin/sh
root="$HOME/.."
echo "$*" >> "$root/systemctl.log"
if [ -e "$root/systemctl.fail-now" ]; then
	case "$*" in *--now*kvb-code-graph*) exit 1 ;; esac
fi
case "$*" in *try-restart*kvb-code-graph*)
	unit=$(while IFS= read -r line; do echo "$line"; done < "$HOME/.config/systemd/user/kvb-code-graph.service")
	case "$unit" in *KillMode=process*) ;; *) echo "cgroup killed the daemon" >> "$root/daemon.log" ;; esac
esac
exit 0
