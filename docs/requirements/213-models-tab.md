# 213 - Models Tab

## User Story

As the operator, I want one place under Controls that shows and sets which
model and effort every purpose uses, for every harness and provider, so
that I configure models once instead of in scattered tables and
environment variables.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **One file, one resolver**: `models.json` in the hub's state directory
   maps each purpose to a tier (`fast`, `standard`, `deep`, `local`) and an
   effort; a provider map turns a tier into the concrete model per harness.
   `models.py resolve <purpose> --harness <harness>` and a hub API answer
   every consumer. Rejected: the tab editing every source directly (many
   writers), a read-only listing (no SPOT), LiteLLM aliases only (Claude
   Code and Codex subagents do not run through the proxy).
2. **Tier `fast` is the cheapest and fastest** model of the harness's
   provider, read from `prices.json`; 211's gap filling uses it.
3. **Purposes**: subagent classes of `kvb-org-perform` (`lookup`,
   `mechanical-edit`, `judgement`), review lenses, 211 gap filling, the
   hub's natural-language commands, speech (TTS, STT). A new purpose is one
   entry.
4. **Harness and provider agnostic, by adapters**: Claude Code (the skills
   ask the resolver instead of their own tables), Codex (a rendered profile
   in its config), Hermes, OpenClaw and the n8n AI agent node (LiteLLM
   aliases `kvb-fast`, `kvb-standard`, `kvb-deep` the hub writes from
   `models.json`). A new harness is one adapter.
5. **Discovered, then owned**: the tab reads today's sources (the
   `kvb-org-perform` table, `review_tiers.py`, the hub's LLM environment,
   the speech engines) and shows each deviation from `models.json` with an
   "adopt" action; once adopted, the source reads from the resolver.

   Confirmed as written (operator pick 2026-12-09): the hub language model
   and the speech engines take their model from the resolver in a lane of
   its own after this line; until then the hub language model row shows
   its deviation without Adopt.

   Speech rows (operator pick 2026-12-09): the speech output and speech
   input rows show their engine and model; no deviation mark, no Adopt.
6. **Place**: Controls → Models, a matrix of purpose by harness with tier
   and effort selects.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Resolver"]
        A1["📄 models.json, 🔎 discovery, 🧭 resolve CLI and API"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🔌 B · Adapters"]
        B1["🤖 Claude skills, 📦 Codex profile, 🔀 LiteLLM aliases"] --> B2{"🧪 Adapter tests green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["🎛️ C · Controls → Models"]
        C1["🗺️ matrix purpose × harness, deviations, adopt"] --> C2{"🧪 E2E green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback with screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Resolver

- [x] `models.py resolve <purpose> --harness <h>` prints model and effort
      from `models.json`; an unknown purpose or harness exits 2.
- [x] Tier `fast` resolves to the cheapest model of the harness's provider
      in `prices.json`.
- [x] Discovery lists every source of decision 5 with its current value
      and whether it deviates.

### Adapters

- [x] `kvb-org-perform` takes model and effort from the resolver.
- [x] The Codex profile and the LiteLLM aliases are rendered from
      `models.json`; a change there changes them on the next render.

### Controls → Models

- [x] The tab shows the matrix with tier and effort per purpose and
      harness; a change persists to `models.json`.
- [x] Each deviation shows its source and an adopt action.

### Tests

- Unit:
  - [x] resolve, the `fast` pick and refusals over fixed files.
- Integration:
  - [ ] discovery over fixture sources; Codex and LiteLLM rendering.
- E2E:
  - [x] Chromium: the tab shows the matrix, saves a change, adopts a
        deviation.
