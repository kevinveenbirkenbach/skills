# Register priority

The rank of the circle a task is done for comes first, once the operator
signed an order of the circles in the hub. A task names its circle with
`set <task> --circle <id>` (`""` takes it back), else it belongs to the
first circle of its agent. `get` prints which layer placed a task.

Inside one circle priority follows the agent order of `kvb-org-priority`:
listed agents' tasks in that order, unlisted agents after them. Within one agent
and among the unlisted, the rank of the `kvb-org-wsjf` skill decides: an
operator's pin (`--prio`) first, then WSJF from the estimates the chair
collects; `show` prints the rank as Prio and the score as WSJF. The
Operator's business value, also recorded alone, replaces the median.

Waiting moves no job. One that waits longer than `policy.warn_minutes` of
the queue (60 unless set) raises a warning with Jump in the hub.
