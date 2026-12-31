# 349 - Context Packs and Hand-backs

## User Story

As the operator, I want every swarm lane, local or in the cloud, to start from
one compact context pack and to return one fixed hand-back, so that a lane
knows the rules it needs without my memory leaving the host, and I read
fifteen lines instead of a transcript.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **One builder** (pick 0cb1168e): `brief.py` of kvb-org-parallel (kvb-org-swarm
   is its alias; plan pick dbe62393 D6) builds the
   brief from the register task (objective, key results, branch, base), the
   `route.py resolve` lines (class, model, effort, where), the files and
   claims, the caps and the curated memory rules. Rejected: prose briefs with
   only a fixed hand-back (a cloud lane lacks the rules); a full memory dump
   (tokens, private details leave the host); a memory mirror in a private
   repository (leak and drift).
2. **Curated memory by tag**: a memory file declares `applies:` tags
   (repository, area, path glob); the builder takes only rules whose tags
   match the task's repository or files, at most 40 lines in total, most
   specific first. An untagged file is never taken. Tags grow over time:
   `brief.py --report` lists untagged files and kvb-dream tags them; there is
   no one-off pass over all memory files (plan pick dbe62393 D7).
3. **Prompt only, never git**: the brief is the cloud session's prompt or the
   Agent tool's prompt; it is never committed. leaks.py scans it before any
   start, and a brief over 6 KB is refused.
4. **Hand-back in the last commit body**: Verdict, the score block, Evidence
   (proven, derived), Residuals, CI runs and Commands. `handback.py` of
   kvb-org-parallel reads it
   from the lane branch's last commit and prints at most 15 lines; the card
   step refuses a lane branch without it.
5. **One format for local and cloud**: a local subagent gets the same brief;
   its final message carries the same hand-back block, and its commit body
   does once it commits.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧳 A · Context pack"]
        A1["🏷️ applies: tags on memory files"] --> A2["🧱 brief.py: task, route, files, claims, rules, caps"]
        A2 --> A3["🔐 leaks.py scan and 6 KB cap"]
        A3 --> A4{"🧪 Unit tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["📥 B · Hand-back"]
        B1["📝 Hand-back block in the last commit body"] --> B2["🔎 handback.py: at most 15 lines"]
        B2 --> B3["🚫 Card step refuses a branch without it"]
        B3 --> B4{"🧪 Integration green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on one real brief and hand-back?"}
        BF -- "✏️ changes" --> A2
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Context pack

- [x] `brief.py <task>` builds a brief from the register task and
      `route.py resolve`; the same task and register state give the same
      brief.
      Evidence: brief.py:211 routed() calls route.py resolve(); tests/test_brief_route.py:15, 25;
      tests/test_brief.py:157.
- [x] A memory rule whose `applies:` tags match neither the task's
      repository nor its files is not in the brief.
      Evidence: tests/test_brief.py:82.
- [x] An untagged memory file is never taken, and `brief.py --report` lists
      it.
      Evidence: tests/test_brief.py:93.
- [x] The memory part of a brief never exceeds 40 lines.
      Evidence: tests/test_brief.py:107.
- [x] A brief over 6 KB is refused with its size.
      Evidence: tests/test_brief.py:129.
- [x] A brief with a leaks.py finding is refused before any start.
      Evidence: tests/test_brief.py:142.

### Hand-back

- [x] `handback.py <branch>` prints at most 15 lines from the hand-back block
      of the branch's last commit.
      Evidence: tests/test_handback.py:67, 105.
- [x] `handback.py` exits non-zero and names the missing field when the block
      or one of its fields is missing.
      Evidence: tests/test_handback.py:86, 93.
- [x] The card step refuses a lane branch whose last commit has no hand-back
      block.
      Evidence: handbackgate.py:27 required, approval.py:506 (request_review refuses before the
      card exists; it checks the message the commit will carry as its body);
      tests/test_handback_gate.py:37, 72.

### Tests

- Unit:
  - [x] Tag matching, the 40-line and 6 KB caps, the leak stop, hand-back
        parsing with each field missing once (`tests/test_brief.py`
        (`TestTags`, `TestCaps`, `TestLeaks`) and `tests/test_handback.py`
        `test_each_missing_field_is_refused_by_name`).
- Integration:
  - [x] A brief drives a stubbed lane that commits with a hand-back block,
        and `handback.py` reads it back.
- E2E:
  - [ ] One real cloud lane started from a `brief.py` brief returns a branch
        whose hand-back `handback.py` reads.
