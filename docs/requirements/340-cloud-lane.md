# 340 - Cloud Lane for Delegated Tasks

## User Story

As the operator, I want agents to hand suitable tasks to Claude Code cloud
sessions, so that light, self-contained work runs on Anthropic VMs instead
of my host, while my review, signing and merge rules still apply to every
result.

## Decisions (operator-confirmed 2026-12-12; do not re-litigate)

1. **Trigger, measured 12-12**: the Agent tool's `isolation: "remote"` ran
   the test subagent on the operator's own machine (`CLAUDE_CODE_REMOTE`
   unset) without an error, so it is not a cloud path on this account.
   `claude --cloud` refuses a piped stdout ("requires an interactive
   terminal"); started under `script` it created a cloud session (exit 0).
   The first lanes therefore started through operator CLI rows that wrapped
   `claude --cloud` in `script`; today `cloud_round.py` gives it a terminal
   of its own.
2. **Main stays protected**: no cloud run on infinito-nexus/core before a
   ruleset on `main` without bypass for the GitHub access the cloud uses.
   The Claude GitHub proxy blocks branch deletion and tags only, and GitHub
   lets a bypassing credential push.
3. **GitHub, not bundles**: a cloud run clones from GitHub (Claude GitHub
   App installed on the repository). Without the App, `claude --cloud`
   uploaded the local checkout as a bundle on 12-12; that path is not used.
4. **Results are proposals**: a cloud session pushes only to
   `cloud/<topic>` and opens no merge. The result returns as that branch;
   the local review stamp, card and merge rules apply unchanged.
5. **Scope**: cloud-fit is a task that reads from and writes to GitHub
   only, needs under 16 GB RAM, no secrets, no queue, radio, cards, deploys
   or unpushed local state. Everything else stays local.
6. **Cap, set in the hub**: the number of cloud sessions open at once is a
   hub setting the operator changes without a release; it starts at 3 until
   usage is measured, since the rate limit is shared with all local work.
7. **Push target is the fork, never upstream**: the Claude GitHub App is
   installed on the operator's fork only, not on infinito-nexus/core. A
   cloud session can then not write to any upstream branch whatever bypass
   the operator's account holds, and its upstream PR runs like any fork PR:
   without repository secrets and only after approval. The `main` ruleset
   of decision 2 stays as a second layer.
8. **No secrets reach the session**: the cloud environment has no network
   secrets and no environment variables with credentials, network level
   Limited without extra domains. Prompt injection from repository or issue
   text can then exfiltrate nothing but the repository itself.
9. **Scanned before a card**: a returned `cloud/<topic>` branch passes the
   MEDUSA scan (kvb-check-security) and the leak check (kvb-check-leaks)
   besides the review stamp before any commit or merge card is raised.
10. **No trace left behind**: after the result has landed or been dropped,
    the cloud session is deleted on claude.ai/code and never shared;
    sharing a session exposes every file and command output it read.
11. **Harnesses**: the lane runs Claude Code cloud sessions only. Another
    harness (Codex, Hermes, OpenClaw, Gemini) gets `where: cloud` only after
    its own cloud path passes the same smoke test as decision 1; until then
    `route.py` resolves it to `local`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> G1
    subgraph G["🛡️ A · Guards"]
        G1["🍴 Claude GitHub App on the fork only (operator)"] --> G2["🔒 Ruleset on core main without bypass (operator)"]
    end
    G2 --> R1
    subgraph R["☁️ B · Routing and start"]
        R1["🧮 kvb-org-route: where = local | cloud per class and harness"] --> R2["📜 cloud_round.py: claude --cloud on a terminal of its own, log, session id"]
        R2 --> R3["📝 Operator row per cloud task, register entry with session URL, hub cap"]
        R3 --> R4{"🧪 Unit and integration green?"}
        R4 -- "🔴 no: fix" --> R1
    end
    R4 -- "🟢 yes" --> C1
    subgraph C["📥 C · Return"]
        C1["🌿 Fetch cloud/<topic> from the fork"] --> C2["🔍 MEDUSA, leak check, review stamp, card, merge"]
        C2 --> C3["🗑️ Operator deletes the session"]
        C3 --> CF{"💬 Operator check after one real cloud task?"}
        CF -- "✏️ changes" --> R1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Guards

- [x] A cloud row for infinito-nexus/core refuses while the operator has
      not confirmed the `main` ruleset.
      Evidence: refs.py:128 confirm_refusal (confirmed.ruleset per repository, hub setting,
      routing.py:275); tests/test_route_cloud_gates.py:61, tests/test_routing_cloud_confirmed.py:17.
- [x] A cloud row refuses when the session would start from a bundle upload
      instead of a GitHub clone.
      Evidence: cloud_round.py QUESTIONS; tests/test_cloud_round.py,
      test_the_upload_question_ends_the_start_and_holds_back_only_its_repository.
- ~~A cloud row refuses a repository whose push target is not the fork (the Claude GitHub App
  reaches no upstream repository).~~ Superseded by 436 decisions 1 and 2: the GitHub user of the
  cloud agents is invited to the repositories of one list and pushes to no other.
- [ ] The cloud environment check finds no network secret and no
      credential-like environment variable.
- [x] `route.py resolve --harness <other than claude-code>` never prints
      `where: cloud` before that harness passed its smoke test.
      Evidence: place.py unsuited() smoke check; tests/test_route_cloud.py:270.

### Routing and start

- [x] `matrix.json` of kvb-org-route carries `where` per task class;
      `route.py resolve` prints a `where:` line.
      Evidence: matrix.json agent places, route.py where: line; tests/test_route_cloud.py:121.
- [x] One script starts `claude --cloud` on a terminal of its own, writes
      the log to a named file and prints the session id and URL from it.
      Evidence: cloud_round.py watched(); tests/test_cloud_round.py, TestStart.
- [x] The cloud brief names the `cloud/<topic>` branch and forbids pushes
      to other branches, merges and tags.
      Evidence: cloud_round.py refuses a brief that does not name its whole branch:
      tests/test_cloud_round.py,
      test_a_brief_silent_on_its_branch_or_that_reads_as_an_option_is_refused; the names are those
      of 348 decision 3. Pushes elsewhere, merges and tags are forbidden in cloud/CLAUDE.md, which
      every session gets byte for byte: tests/test_cloud_install.py,
      test_make_cloud_installs_the_set_and_the_contract_then_runs_the_repositorys_agent_setup.
- ~~The hub settings show the cloud session cap, default 3; a change there applies to the next cloud
  row without a release.~~ Superseded by 348 decision 4, which replaces the fixed cap, and by the
  limit of the column Remote of 480 decision 7.
- ~~A cloud task beyond the hub's cap is refused while the cap is reached.~~ Superseded like the
  line above; the door of 442 refuses a start past its step: tests/test_cloud_round.py, TestDoor.

### Return

- ~~The register entry of a cloud task holds its session URL and branch.~~ Superseded by 423
  decision 3: the list of cloud agents took the place of the register entry; it shows the address
  of the session from the start log and the branch: tests/test_cloudstat.py and
  tests/test_cloud_board.py.
- ~~A cloud branch cannot be carded or merged without the local review stamp, a clean MEDUSA scan
  and a clean leak check.~~ Superseded by 441 decisions 3 and 6: the merge gate holds the pull
  request until its status names the five skills, review, security and clean up among them, for its
  last commit; tests/test_cloud_duty.py,
  test_each_missing_or_empty_result_holds_the_merge_and_is_named.
- [ ] Closing a cloud task asks the operator to delete its session; the
      register keeps the task open until the operator confirms.

### Tests

- Unit:
  - [x] `where` resolution per class and harness, the hub cap, the
        ruleset, fork and bundle refusals, session id parsing from a
        recorded `claude --cloud` log.
        Evidence: tests/test_route_cloud.py, tests/test_route_cloud_gates.py (class, harness,
        ruleset) and tests/test_cloud_round.py (upload question, session address from the log of a
        start); hub cap and fork are superseded as above.
- Integration:
  - [x] A stubbed `claude` records that it runs on a terminal, and the brief.
- E2E:
  - [ ] One real docs-only cloud task returns as `cloud/<topic>` and lands
        through the local review stamp.
