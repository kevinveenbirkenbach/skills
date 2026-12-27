# 282 - Queue Runner Under Its Own User With a Rootless Daemon

## User Story

As the operator, I want every Docker job of the agents to run through the
queue runner under its own unprivileged OS user with its own rootless Docker
daemon, so that no agent and no code inside a test stack can reach root on
my host through the Docker socket.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: security review of 2026-12-07, finding 1 "Docker socket =
   host root", operator pick 11a5671f (09:06): rootless runner now, VM as
   target. The dialectic refuted a socket-policy-only fix (E+B): a policy
   cannot forbid `privileged` without breaking systemd and Docker-in-Docker,
   and an image-name exception is spoofable.
2. **Owners**: Skills builds the runner side (this requirement), Quality owns
   the policy and the VM mode, core requirement 073 makes the stack itself
   run rootless (cgroup, ports, network, refusal of swarm/NFS/LUKS/filesystem
   axis). Open decisions 1 to 8 of core 073 are decided there, not here.
3. **Own OS user**: the runner runs as a dedicated system user
   (`kvb-runner`), not as the operator (uid 1000). Its rootless daemon
   listens on `/run/user/<runner-uid>/docker.sock` (lingering user manager).
   Rejected: rootless Docker as the operator user (container root still
   reads the operator's home, option F), dockerd `userns-remap` (breaks the
   privileged DinD runners, option H).
4. **Agents leave the docker group**: after the cutover no agent and no
   operator shell reaches `/var/run/docker.sock`; agents reach Docker only by
   queue jobs, and get read-only status (containers, logs) through the hub.
5. **Reviewed trees only**: the runner never executes an agent-editable
   worktree. A Docker job names a repository and a tree sha; the runner
   checks that tree out into its own workspace and runs there. Without a
   tree the operator signed (a hub card or row) the job is refused.
6. **Policy residue**: Quality's bind-source allowlist and image digest pin
   (option B, reduced) are enforced by the runner before it starts a job;
   the lists live in Quality's policy file, the runner only reads them.
7. **VM as target**: jobs core 073 routes to the VM profile (swarm, NFS,
   LUKS, filesystem axis, GPU) are refused by the runner with a message that
   names the VM profile, until the VM profile exists.
8. **Order**: queue line, after 249; the hub line's 279 (rows through the
   queue) is its base.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from security review + pick 11a5671f"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["👤 A · Runner user"]
        A1["👤 System user kvb-runner + linger"] --> A2["🐳 Rootless daemon under kvb-runner"]
        A2 --> A3["⚙️ Runner unit runs as kvb-runner, DOCKER_HOST set"]
        A3 --> A4{"🧪 Unit + integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🌳 B · Reviewed trees"]
        B1["🔏 Job carries repo + signed tree sha"] --> B2["📦 Runner checks the tree out into its workspace"]
        B2 --> B3["🛂 Bind-source allowlist + digest pin check"]
        B3 --> B4["⛔ VM-only jobs refused with the VM message"]
        B4 --> B5{"🧪 Tests green?"}
        B5 -- "🔴 no: fix" --> B1
    end
    B5 -- "🟢 yes" --> C1
    subgraph C["🚪 C · Cutover"]
        C1["📜 Operator rows: user, daemon, group removal"] --> C2["🔍 Read-only check target"]
        C2 --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Runner user and daemon

- [ ] `id kvb-runner` names a system user that is in no `docker`, `wheel`
      or `sudo` group, and `loginctl show-user kvb-runner -p Linger` prints
      `Linger=yes`.
- [ ] `docker --host unix:///run/user/<runner-uid>/docker.sock info --format
      '{{json .SecurityOptions}}'` contains `name=rootless`.
- [ ] The runner unit runs with `User=kvb-runner` and
      `DOCKER_HOST=unix:///run/user/<runner-uid>/docker.sock`; `systemctl
      show` of the unit prints both.
- [x] Every one-time root step (user, subuid/subgid, linger, daemon install,
      group removal) is a `CLI ONLY` operator row with a sha-pinned script,
      and `make runner-check` (read-only) lists each step as done or missing.

### Agents without the socket

- [ ] After the cutover `id -nG` of the operator user lists no `docker`
      group, and `docker ps` against `/var/run/docker.sock` from an agent
      shell fails with permission denied.
- [x] The hub shows the runner daemon's containers and a job's container
      logs read-only; no hub route starts, stops or execs a container.

### Reviewed trees only

- [x] A queue job without a repository and tree sha, or with a tree the
      operator did not sign, is refused before any Docker call, with a
      message that names the missing signature.
- [x] A signed job runs in the runner's own checkout of exactly that tree:
      `git rev-parse HEAD^{tree}` there equals the signed sha, and an edit
      to the agent's worktree after signing does not reach the run.
- [x] A compose config whose bind source lies outside Quality's allowlist,
      or whose image is not digest-pinned on the list, is refused with the
      offending entry named.
- [x] A swarm, NFS, LUKS, filesystem-axis or GPU job is refused at entry
      with a message that names the VM profile, without starting a
      container.

### Tests

- Unit:
  - [x] job admission: unsigned tree, signed tree, tree mismatch, VM-only
        job; negative control: the old runner admits all four.
  - [x] bind-source allowlist and digest pin parsing with an allowed, an
        outside and an unpinned entry.
- Integration:
  - [x] the runner with a fake rootless `docker` on PATH runs a signed job in
        its own checkout and refuses an unsigned one, against a test hub.
- E2E:
  - [ ] on a host with the runner user set up: `make compose-up` through a
        signed queue job succeeds on the rootless daemon while
        `docker.service` is inactive, and an agent shell cannot reach any
        Docker socket.
