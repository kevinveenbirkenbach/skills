# 347 - Cloud Environment Bootstrap

## User Story

As the operator, I want every Claude Code cloud session of my swarm to start
with the same skills, the cloud lane contract and its repository's own setup,
so that a cloud lane works like a local one without me preparing anything per
session.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

Decision 1 is replaced by requirement 441 (operator-confirmed 2026-12-23,
answer `c00f9b982be2fa6a`): the setup text of each Claude account loads the
skills, no script of the single repository does.

1. **One environment setup script** (pick d4a2e74a): the claude.ai cloud
   environment `swarm` runs a one-line setup script that clones this
   repository at a signed tag and runs `make cloud REPO="$PWD"`. Rejected: a
   SessionStart hook per repository (runs every session without the snapshot
   cache, needs skill hot reload, one hook to keep per repository); skills
   checked into every repository's `.claude/skills` (about 100 folders each,
   drift, breaks 339 decision 2); claude.ai skill uploads (manual per skill,
   no versions).
2. **Documented ground** (code.claude.com cloud-environments, read
   2026-12-13): the setup script runs after the clone and before Claude Code
   launches, as root on Ubuntu 24.04; a `/root/.claude/CLAUDE.md` it writes is
   loaded as user instructions; a setup that ends within about five minutes is
   snapshotted and reused for about two days; repository plugins and
   marketplaces do not load in Anthropic-hosted environments. 339's
   marketplace path is therefore not the cloud path; 339 decisions 3, 4, 6, 7
   and 8 bind what `make cloud` installs.
3. **Cloud skill set**: `make cloud` installs only skills whose frontmatter
   carries `metadata: {cloud: true}` (inside 339's key allowlist) into
   `$HOME/.claude/skills`: the portable set of 339 decision 3 plus the check
   and score skills a lane reports with. Third-party skills (caveman,
   ponytail) enter through `cloud.json`, an allowlist in this repository,
   since their frontmatter is not ours; `cloud.json` also lists per-file
   exclusions, and kvb-check-score ships without its host journal
   (`journal.py`). Host-bound skills (queue, radio, hub, operator rows,
   memory, council) never reach a VM (plan pick dbe62393, D1 and D2).
4. **One cloud contract** (pick 783345c2): `cloud/CLAUDE.md` in this
   repository is the contract of every cloud lane: the brief is the task;
   push only the branch the brief names; tests in the VM, stacks only after
   measuring that they fit, else through the repository's CI wrapper; the
   hand-back block of 349 in the last commit body; no secrets, no
   inventories, no other repositories. `make cloud` writes it to
   `$HOME/.claude/CLAUDE.md`. A repository with workstation assumptions adds a
   short "Cloud sessions" section to its own AGENTS.md; kvb-agent-optimize
   writes and checks it.
5. **Repository part**: when the cloned repository has a Makefile target
   `agent-setup`, `make cloud` runs it after the skills (Infinito.Nexus core:
   core requirement 146).
6. **Pinned, never auto-updated** (339 decision 7): the environment names a
   signed tag. The operator records that tag in Controls › Routing (350),
   which flags a newer signed tag; the operator moves the pin.
7. **Smoke first**: one operator-started session proves the documented ground
   and the open facts before phase A, and its record lands in this file:
   skills listed, contract loaded, setup seconds, `docker run --privileged`,
   whether an ask rule stops an auto-mode session, and a `gh api` read
   without a token: the VM holds no GitHub credentials (340 decision 8), so
   CI dispatches run from a host row (plan pick dbe62393, D5). A fact that
   fails returns to the operator as a card.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation and smoke"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
        P2 -- "🤖 yes" --> P3["☁️ Smoke session through one operator row"]
        P3 --> P4{"📏 Every fact holds?"}
        P4 -- "❓ no" --> P5["🃏 Card with the measurements"]
        P5 --> P1
    end
    P4 -- "✅ yes" --> A1
    subgraph A["🧰 A · Cloud set and contract"]
        A1["🏷️ metadata cloud flag, cloud.json and build refusals"] --> A2["📜 cloud/CLAUDE.md contract"]
        A2 --> A3["🛠️ make cloud: skills, contract, agent-setup"]
        A3 --> A4{"🧪 Unit and integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🌐 B · Environment"]
        B1["⚙️ Operator sets environment swarm: Limited network, setup line with signed tag"] --> B2["🔍 New session lists the skills and loads the contract"]
        B2 --> BF{"💬 Operator feedback with session screenshots?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Smoke

- [ ] The smoke record in this file names, per fact, the command and its
      output line: the skills `/skills` lists, `/root/.claude/CLAUDE.md` in
      `/context`, the setup duration, the exit code of
      `docker run --rm --privileged alpine true`, an ask-rule command stopping
      or not, and a `gh api repos/<repo>` read without a token.

### Cloud skill set

- [x] `make cloud` installs exactly the skills whose frontmatter carries
      `metadata: {cloud: true}` plus the third-party skills `cloud.json`
      lists, without the files `cloud.json` excludes.
- [x] The build refuses a cloud skill that calls queue.py, radio.py,
      operator.py, the hub's MCP server, a hook, an MCP server, a `!` line or
      the network, naming the skill and the rule.
      Evidence: cloud/install.py; tests/test_cloud_install.py,
      test_each_rule_refuses_its_skill_by_name_and_installs_nothing.
- [x] No installed file contains a path of the operator's host (`/home/`,
      `.local/state`, `agents-shared`).
      Evidence: tests/test_cloud_install.py,
      test_make_cloud_installs_the_set_and_the_contract_then_runs_the_repositorys_agent_setup reads
      every installed file; the only files left with such a path are those cloud/cloud.json allows
      by name (441).

### Contract and repository part

- [x] `make cloud` writes `cloud/CLAUDE.md` to `$HOME/.claude/CLAUDE.md`
      byte for byte.
- [x] With an `agent-setup` target in `$REPO`, `make cloud` runs it after the
      skills and exits non-zero when it fails; without the target it prints
      that it skipped it.
- [ ] `make cloud` ends within 300 seconds on the cloud VM (smoke record).

### Pin

- ~~The environment's setup line names a signed tag, and Controls › Routing flags a newer signed tag
  than the recorded pin.~~ Superseded by 441 decisions 1 and 7: the setup text names one commit and
  one checksum and a tag is refused; tests/test_cloud_setup.py. That the page shows the version of
  each agent belongs to 441.

### Tests

- Unit:
  - [x] Frontmatter selection, each build refusal, the host-path check and
        the contract copy.
        Evidence: tests/test_cloud_install.py, TestSelection and TestRefusals.
- Integration:
  - [x] `make cloud REPO=<fixture>` with a temporary `HOME` installs the set,
        writes the contract and runs the fixture's `agent-setup`.
- E2E:
  - [ ] The phase 0 smoke session and one real cloud lane after phase B list
        the cloud skills and load the contract.
