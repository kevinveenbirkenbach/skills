# Reboot check

`rasci.py audit --since-boot` lists running tasks and claims that started
before the host's last boot. `reboot_check.py` adds your failed operator
rows, your queue jobs that died with the boot and your trees with
uncommitted or unpushed work; the SessionStart hook runs it once per boot
and agent.
