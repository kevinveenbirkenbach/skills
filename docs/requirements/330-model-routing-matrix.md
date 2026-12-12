# 330 - Model Routing Matrix

## User Story

As the operator, I want every agent, in any harness, to pick model, effort and execution mode per work package through one router that reads a matrix and my point in the quality, speed and tokens triangle, so that the trade-off is resolved by evidence instead of habit and as few tokens as possible are spent.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Matrix plus evidence loop** (card c28cf27b78d461ec): one matrix maps a task class to tier, effort and budget. Every spawn logs class, tier, model, effort, mode, tokens, wall time and outcome; per cell the router knows runs, success rate, tokens per run and minutes per run. When a cell holds at least 90 % success over at least 20 runs on a cheaper tier, a decision card proposes the downgrade; nothing changes without the pick. Rejected: a learned router (LLMRouterBench: learned routers often do not beat simple baselines; needs training data and an ML dependency), a cascade on every class (pays twice on hard tasks).
2. **Abstract tiers plus adapters** (card bdfba5f886e01fd2): the matrix knows tiers `fast`, `balanced`, `deep` and efforts `low`, `medium`, `high`. One adapter table per harness maps a tier to a model id and an effort to the harness flag: Claude Code Agent `model` and `effort`; Codex `spawn_agent` model and reasoning_effort, and `codex exec -c model_reasoning_effort=<level>` because `codex exec` ignores the effort of `config.toml`; Hermes and OpenClaw their config keys. An adapter may map a tier or effort to `inherit`, the caller's own model or effort, so the session default stays untouched. Rejected: Claude only.
3. **Tier plus optional model pin** (card 9d5f6ada96f29c38): a cell holds tier and effort as its default and may pin a concrete `harness:model`, for example a review lens on another provider for an independent view. Without a pin, the adapter resolves the tier. Rejected: two tables without pins, models without tiers.
4. **Planner/editor plus one escalation** (card 16d915e0e3b7ff62): a class marked `planned` gets a `deep` planner whose brief a cheaper executor runs; a class marked `checked` (tests, lint, schema) starts one tier lower and escalates once, on red, to its cell tier; effort `medium` is the default, `high` only for judgement classes. Rejected: escalation only, hard budgets that stop agents.
5. **Triangle corners Quality, Speed, Tokens** (card 8a1d896090a302a8): tokens stand for cost, whether a subscription limit or API euros. Rejected: cost and tokens as separate corners, quality as a fixed floor.
6. **The point weights the evidence** (card 8ff7d60c44e0b4b6): the point gives weights `q + s + t = 1`. For each work package the router scores every allowed tier and mode, `score = q * ok - s * minutes_norm - t * tokens_norm`, from the live cell numbers normalised over the cells of that class, picks the highest score, and prints why. A cell with fewer than 20 runs uses its matrix tier. Minutes and tokens count per finished task, rework and escalation included, and a tier under 80 % `ok` is never picked, whatever the point; a harness that reports no token count logs `unknown`, which the score skips. Rejected: seven fixed presets, guidance only.
7. **One router skill** (card 094e7dbb836d8e3f): `kvb-org-route` resolves model, effort and mode; it absorbs `kvb-org-perform`, which stays as an alias until every caller is migrated. The execution modes are requirement 331, the hub settings requirement 332.
8. **Script plus hook** (card 5e8d955dc8a73f91): a spawning skill carries one line, "spawn through `kvb-org-route`"; `route.py` prints the finished spawn parameters. Where the harness has a pre-spawn hook (Claude Code PreToolUse on Agent, Codex hooks), the hook fills a missing model and effort from the router and logs the spawn, so a skill spends no tokens on the table. Without a hook the one line applies. Rejected: script only (one call per spawn everywhere), hook only (harnesses without hooks do not route).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Matrix and adapters"]
        A1["🗂️ Matrix schema: class, tier, effort, pin, flags"] --> A2["🔌 Adapters: claude-code, codex, hermes, openclaw"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🧮 B · Router"]
        B1["🔺 Triangle weights from the effective setting"] --> B2["📊 Score tiers and modes from cell numbers"]
        B2 --> B3["🖨️ route.py prints model, effort, mode and why"]
        B3 --> B4{"🧪 Unit tests green?"}
        B4 -- "🔴 no: fix" --> B1
    end
    B4 -- "🟢 yes" --> C1
    subgraph C["📈 C · Evidence and includes"]
        C1["📝 Spawn log per run"] --> C2["🃏 Downgrade card at 20 runs and 90 %"]
        C2 --> C3["🪝 Pre-spawn hook fills model and effort"]
        C3 --> C4["✂️ Spawning skills reduced to one line"]
        C4 --> C5{"🧪 Tests green?"}
        C5 -- "🔴 no: fix" --> C1
        C5 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Matrix and adapters

- [x] One matrix schema holds per task class: tier, effort, optional pin `harness:model`, flags `planned` and `checked`; the shipped default lives in one file of `kvb-org-route`.
- [x] `route.py resolve <class> --harness <h>` prints model id and effort flag for `claude-code`, `codex`, `hermes` and `openclaw`; a pin of another harness resolves to that harness and says so.
- [x] For `codex`, `resolve` prints `-c model_reasoning_effort=<level>`.
- [x] Without a hub, `resolve` uses the shipped default and exits 0; an unknown class exits 2.

### Router

- [x] `route.py resolve` reads the effective triangle point and mode of requirement 332 and prints model, effort, mode and one line of reasons naming the winning score.
- [x] A cell with fewer than 20 runs resolves to its matrix tier, whatever the point.
- [x] A tier under 80 % `ok` is never resolved; minutes and tokens of a cell sum rework and escalation of the same task; `unknown` token counts are skipped, not read as 0.
- [x] A tier the adapter maps to `inherit` prints no model flag, and the hook sets none.
- [x] Moving the point from the Quality corner to the Tokens corner on a class whose cheaper tier has evidence changes the resolved tier; a test proves both ends.
- [x] `kvb-org-perform` calls resolve through `kvb-org-route` and prints a one-line alias note.

### Evidence and includes

- [ ] Every spawn through the router or the hook appends one log record with class, tier, model, effort, mode, tokens, wall time and outcome (`ok`, `rework`, `failed`, `escalated`). (Foreground spawns: `log.py done` PostToolUse hook writes it; background launches still need `log.py run`.)
- [x] A cell with at least 20 runs and at least 90 % `ok` on the next cheaper tier raises one downgrade decision card; 19 runs or 89 % raise none.
- [x] A class marked `checked` starts one tier lower and escalates at most once; a class marked `planned` links planner and executor records.
- [x] The Claude Code pre-spawn hook fills a missing `model` and `effort` of an Agent call from `route.py` and never overrides values the call sets.
- [ ] Every skill that spawns agents names the router in one line and carries no model table; `grep` for the old table rows outside `kvb-org-route` finds nothing.

### Tests

- [ ] Unit: resolve per harness, pin, fallback without hub, unknown class; score at both triangle corners; 20-run and 90 % boundaries; one escalation and no second.
- [ ] Integration: a spawn through the hook appears in the spawn log with its resolved tier; a picked downgrade card changes the matrix.
- [ ] E2E: n/a here; the hub views are requirement 332.
