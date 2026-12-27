# 447 - The Cleanup Empties Swap

## User Story

The laptop was slow because 34 GB of its memory had moved to the disk, and the
cleanup had nothing to offer: it only knew one big step, and for that there was
too little free memory. Much of what lay there was old scratch of agents that
nobody needed any more. After this change the cleanup throws away that scratch
first, says which programs hold the rest, and offers the big step once it fits.

As the operator, I want the cleanup to free swap as well, so that one command
brings the machine back and I need not know why it is slow.

## Decisions (from the task, 2026-12-23)

1. **Place**: swap cleanup goes into the cleanup skill where that is possible
   (message 832e6b78e84d3621).

## Decisions of the agent (not confirmed)

1. **The RAM disk first**: `/tmp` lies in memory, so files nobody reads move
   to swap. Deleting them frees both at once, without root and without a
   standstill. Rejected: `swapoff` as the first step, which needs as much free
   memory as swap is used.
2. **Two days**: an entry is old when nobody read or wrote a file in it for
   two days the machine was awake. The kernel notes a reading at least once a
   day, so one day would be a guess. Rejected: the age of the folder alone,
   which says nothing about its files.
   Where `/tmp` is mounted with `noatime`, as on the operator's machine, no
   reading is noted. Then only the folder of a session that has ended may go.
   With `relatime` in `/etc/fstab` the rule holds for everything from the next
   start on.
3. **What stays**: a repository, a socket, a mount, what a process of this
   user has open, runs, has loaded or was started with, the folder of an open
   session, what a task that has not ended names, and what cannot be read or
   deleted whole. Rejected: deleting old clones too, since a commit in one may
   exist nowhere else. A folder that only a container uses is not seen.
4. **Judged twice**: each entry is judged again right before it goes, because
   somebody may have taken it up since the list was made.
5. **Never in a sandbox**: there the processes that may use an entry are not
   visible, so `expire` refuses. The report still runs and says so.
6. **One item, one pick**: the plan offers the scratch as one item of medium
   risk, and nothing goes without a pick. The pick counts for exactly the
   entries of the plan. Rejected: a timer.
7. **Who holds swap**: when the big step does not fit, the plan names the
   missing memory and the programs with the most swap, so that closing one
   idle window helps. Closing it stays with the operator.
8. **The big step stays as it is**: `swap_relief` of
   [307](307-operator-scripts-folder.md) as an operator script, offered while
   free memory exceeds used swap plus 4096 MB. Rejected: a smaller reserve.
9. **The pile stops at its source**: each approval left the file of its call
   behind, 6036 files with 511 MB on 2026-12-23. The relay deletes the file
   once the hub took the call; after a refusal it stays for another try.
   Rejected: only the daily cleanup, which a day of approvals outruns.
10. **A script of the skill, not a command of `pkgmgr`**: what may go depends
    on the register of the agents and on their sessions, and `pkgmgr` knows
    neither.

## Approach

```mermaid
flowchart TD
    subgraph A["🔍 A · Look"]
        A1["📋 Cleanup plan"] --> A2["🧮 ramswap.py: old scratch and holders"]
    end
    A2 --> B1
    subgraph B["🧹 B · Free"]
        B1{"🗑️ Old scratch in /tmp?"} -- "yes" --> B2["👆 Pick: RAM disk"]
        B2 --> B3["🔁 Judge each entry again, delete"]
    end
    B1 -- "no" --> C1
    B3 --> C1
    subgraph C["💾 C · Swap"]
        C1{"📏 Does all swap fit into memory?"} -- "yes" --> C2["🔑 Operator script swap_relief"]
        C1 -- "no" --> C3["🪟 Name what is missing and who holds it"]
        C3 --> C4["🙋 Operator closes an idle window"]
        C4 --> C1
    end
    C2 --> D1["🏁 Swap empty"]
```

## Acceptance Criteria

### Old scratch

- [x] An entry of a megabyte or more that nobody used for two days is listed,
      a smaller one and one read a minute ago are not.
- [x] Each session folder of a project counts on its own.
- [x] A repository, a bare repository, a socket and a folder that cannot be
      read stay, each with its reason.
- [x] What a process has open, stands in, has loaded or was started with
      stays.
- [x] A folder a running task names stays, that of a finished task may go, and
      without the register nothing is judged.
- [x] Where `/tmp` is no RAM disk, nothing is listed.
- [x] Without a note of readings only the folder of an ended session is offered.
- [x] The folder of an open session, an entry with a mount or a write-protected
      folder stay, and time the machine slept makes nothing old.

### Deleting

- [x] `expire` deletes the listed entries and nothing else; the target of a
      link inside one stays.
- [x] An entry used after the list was made stays.
- [x] In a sandbox `expire` ends with 2 and deletes nothing.
- [x] Every deleted entry is named with its size.

### The source

- [x] A prepared call is gone after the hub took it, and stays after a refusal.
- [x] The relay deletes no file of another name and none that took the place of
      the call.

### The plan

- [x] The plan offers one item "RAM disk" with number, size and the largest
      entries, and it appears after the fast items.
- [x] Without enough free memory the plan names the missing megabytes and the
      programs with the most swap.
- [ ] On the operator's machine `free -m` shows less used swap after the pick
      than before.

### Tests

- Unit:
  - [x] `tests/test_ramswap.py`, `tests/test_master_memory.py` and
        `tests/test_mcp_proxy.py` are green.
- Integration:
  - [x] `tests/test_master_cleanup.py` shows the RAM disk among the sources
        that appear one after another.
- E2E:
  - [ ] One cleanup on the operator's machine, with `free -m` before and
        after.
