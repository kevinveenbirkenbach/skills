# 418 - inotify Limits on the Machine Panel

## User Story

As the operator, I want the Machine panel to show how many inotify watches
and instances my user holds against the kernel limits, to warn me before
they run out and to let me raise the limit from the hub, so that the hub's
path units and services never fail silently again because an editor or an
agent watched a million files.

## Decisions (operator-confirmed 2026-12-21; do not re-litigate)

Context: on 2026-12-21 the user held 1 004 083 inotify watches against
`fs.inotify.max_user_watches` 524 288 (Code OSS 605 112, one claude session
231 411). systemd logged "inotify watch limit reached"; eight hub path
units (flows Run now, offices, branch cleanup, firewall, master cleanup,
queue cleanup, schedules) stayed `failed (Result: resources)` and the hub
services lost their cgroup watches. Nothing in the hub showed it. A sudo
row raised the limit to 4 194 304 by `/etc/sysctl.d/90-inotify-instances.conf`.

1. **Sample**: `client/resources.py` adds four host fields per sample:
   `inotify_watches` (the sum of `inotify` lines in `/proc/<pid>/fdinfo/<fd>`
   over every inotify fd of the user's processes), `inotify_watches_max`
   (`/proc/sys/fs/inotify/max_user_watches`), `inotify_instances` (the
   count of those fds) and `inotify_instances_max`
   (`/proc/sys/fs/inotify/max_user_instances`). A process the sampler may
   not read is skipped; the sample never fails for it. Rejected: counting
   only instances (that was the wrong lead on 2026-12-21: 105 of 1024).
2. **Panel**: Resources › Machine shows one gauge per limit (used / max,
   percent) with the top three watch holders by process name in its
   tooltip. Rejected: a separate leaf; the Machine panel already holds the
   host limits.
3. **Adjust**: the panel offers a watch limit dropdown (524288, 1048576,
   2097152, 4194304, 8388608) that runs the root operator script
   `set_inotify` of 307 through the passkey, like `set_epp`. The script
   writes `fs.inotify.max_user_watches` and `fs.inotify.max_user_instances`
   (8192) into `/etc/sysctl.d/90-inotify-instances.conf`, loads it with
   `sysctl --load`, then runs `systemctl --user reset-failed` and `start`
   on the hub's path units. Rejected: a free number (the enum bounds kernel
   memory at about 1 KB per watch), the hub container writing sysctl (it
   runs unprivileged).
4. **Warn**: `watch.py` posts `RESOURCE INOTIFY WARN` to the alerts once
   watches or instances reach 80 % of their limit, naming the top three
   holders, and `RESOURCE INOTIFY STOP` at 95 %; it repeats only on a stage
   change, like the memory stages. Rejected: blocking heavy jobs (a full
   watch table does not slow jobs, it breaks watchers).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Sample and warn"]
        A1["📈 resources.py inotify fields"] --> A2["🚨 watch.py WARN / STOP stage"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🎛️ B · Panel and script"]
        B1["🖥️ Machine gauges + holders"] --> B2["🔧 set_inotify operator script"]
        B2 --> B3{"🧪 Unit + E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshot)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Sample

- [x] A resources sample written after the change carries
  `inotify_watches`, `inotify_watches_max`, `inotify_instances` and
  `inotify_instances_max` as integers.
- [x] With a fake `/proc` of two processes holding 3 and 5 watches in two
  inotify fds, the sampler reports 8 watches and 2 instances.
- [x] An unreadable `fdinfo` entry is skipped and the sample is still
  written.

### Panel

- [x] Resources › Machine shows a watch gauge and an instance gauge with
  used, max and percent from the newest sample.
- [x] The watch gauge's tooltip names the top three holders by process
  name.
- [x] The watch limit dropdown offers exactly the five values of decision 3
  and its Save runs `set_inotify` with the chosen value under the passkey.

### Script

- [x] `operator-scripts/manifest.json` lists `set_inotify` with
  `needs_root: true`, an integer enum param of the five values and the
  script's sha256.
- [x] `inotify_limit.sh` (manifest name `set_inotify`) refuses a value outside the enum and writes both
  keys into `/etc/sysctl.d/90-inotify-instances.conf`.

### Warn

- [x] At 80 % of either limit `watch.py` writes one `RESOURCE INOTIFY WARN`
  alert naming the top three holders; at 95 % one `RESOURCE INOTIFY STOP`;
  no repeat while the stage holds.

### Tests

- Unit: the sampler test of the fake `/proc` (sum, skip); the watch stage
  test (ok → warn → stop, no repeat, back to ok); the manifest test
  (enum, root, sha256); the Dockerfile client copy test of
  `tests/test_orchestrator_image_clients.py` stays green.
- Integration: the hub serves the four fields in its machine payload from
  a sample file.
- E2E: the Machine panel shows both gauges and the dropdown; the Save signs
  and queues `set_inotify` (the existing operator scripts E2E pattern).
