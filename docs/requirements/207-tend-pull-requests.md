# 207 - Tend Pull Requests

## User Story

As the operator, I want an agent to answer every review comment on an
open pull request, fix the valid ones, resolve the threads and then ask me
to merge once everything is green, so that pull requests reach the default
branch without me reading each comment.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Skill**: `kvb-ci-tend-prs`, routed by the `kvb-ci-tend` skill, woken
   by the tend trigger (206). Rejected: an `--act` mode on
   `kvb-ci-observe-comments` (watcher and fixer in one skill).
2. **Every thread gets a verdict**, from CodeRabbit, people and bots alike:
   - **valid**: fix in the pull request's sidetree, reply with the commit
     link, resolve the thread;
   - **invalid**: reply with the evidence (`file:line`, a test, a log
     line), resolve the thread;
   - **out of scope**: open an issue, reply with its link, resolve;
   - **disputed**: the `kvb-think-dialectic` skill decides first.
3. **Merge card, never a merge**: the agent adds a Merge card in the hub
   only when every thread is resolved, every required check is green with
   its log line as evidence (CI evidence rule: a skipped spec is no
   evidence) and the `kvb-code-review` stamp covers the head. The operator
   merges by passkey. Rejected: `gh pr merge --auto` (merges without the
   operator); only reporting (the operator collects the evidence again).
4. **Token budget**: one pass per woken fingerprint; a fingerprint is
   acked with its verdict, so no thread is judged twice.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["💬 A · Threads"]
        A1["🧩 Verdict per thread, fix, reply, resolve"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🔀 B · Merge card"]
        B1["🃏 Card when threads, checks and stamp are green"] --> B2{"🧪 Integration and E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Threads

- [x] Every unresolved thread gets one reply holding its verdict.
- [x] A valid thread's reply links the fixing commit; the thread is
      resolved.
- [x] An out-of-scope thread's reply links the new issue.

### Merge card

- [x] No Merge card while a thread is open, a required check is not green
      or the review stamp is missing.
- [x] The card names each required check with its evidence line.
- [x] Nothing merges without the operator's passkey.

### Tests

- Unit:
  - [x] `tests/test_tend_prs.py`: verdict routing, the merge gate per
        missing condition, ack per fingerprint; negative controls.
- Integration:
  - [x] `tests/test_hub_tend_merge.py`: the Merge card appears only at a
        full gate and merges only after the passkey.
- E2E:
  - [x] `test_tend_merge_e2e.py`: the Merge card with its check evidence.
