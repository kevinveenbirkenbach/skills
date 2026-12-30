# 255 - One Global Filter, Bottom Left

## User Story

As the operator, I want one filter for the whole hub at the bottom left,
applied to whatever view I look at, so that a filter set in one place holds
everywhere and I never meet two funnels with different counts.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshots 2026-12-06 ~19:20. Match shows two
   funnels (`#funnel-top` in the header with 11, the task filter in the
   dock with 12, the extra one being a shared-query token) and a hidden
   eye; Stream, Agents, Artifacts, Resources, Data and Controls › Queue
   ignore the shared filter (`filter.query`).
2. **Hub-wide, each view uses what it knows** (card 4a3eb430a419ce1d): one
   filter state for every page and widget; each view applies the keys it
   understands (`agent:`, `repo:`, `kind:`, `status:` …); a key a view
   cannot use shows as a greyed chip `not used here`; switching tabs keeps
   the filter. Rejected: only `agent:` and `repo:` hub-wide, per-view
   filters with opt-in global chips.
3. **One funnel, eye folded in** (card dd23fa382d74b461): one funnel with
   a count at the bottom left of the dock. Its menu holds the filter query
   (global) on top, `This view` (the view's Show checkboxes, range and own
   switches) below, and `N hidden · Show all` at the bottom. The header
   funnel and the hidden eye go. Rejected: a separate eye, two buttons for
   filter and view.
4. **Views' own filters become `This view`**: the Stream's kind and view
   chips and the Artifacts type filter move into the funnel's `This view`
   section.
5. **Out of scope**: the widgets' tile picks (requirement 250 already
   ties them to their page), the sub-view switchers (requirement 253).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Analysis + two decision cards"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔽 A · One funnel"]
        A1["📍 Funnel bottom left, header funnel and eye removed"] --> A2["📋 Menu: query, This view, hidden"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🌍 B · Every view"]
        B1["🔑 Each view declares its keys"] --> B2["🩶 Unknown keys greyed: not used here"]
        B2 --> B3["🧭 Stream, Agents, Queue, Artifacts, Resources, Data apply it"]
        B3 --> B4{"🧪 E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Funnel

- [x] Exactly one funnel button exists in the page, at the bottom left of
      `#dock`; no `#funnel-top` remains, and `#page-hidden` holds only the
      hidden eye that 266 decision 7 keeps (robot decision 2026-12-11: the
      code ships it).
- [x] Its count equals the active query tokens plus the view's changed
      Show picks; with cards hidden it shows `N hidden · Show all` in its
      menu.

### Every view

- [x] `agent:Skills` set in Controls › Queue shows only Skills' jobs there,
      only Skills' events in Stream, only Skills in Agents, and only
      Skills' cards in Match.
- [x] In Match the lifetime of agents (262) hides no card at all (operator,
      chat 2026-12-29), and `agent:` and `repo:` hide no
      question or choice of an agent, no binding card, no CLI card and none
      that waits for input: an agent may stand still until the operator
      acts, and a new or renamed one is in no older filter (operator, chat
      of 2026-12-24 01:41 UTC, on CLI cards; EOC, radio of 01:46 UTC, on
      questions and binding cards). The Show filter hides them still;
      commits, commands and rules follow `agent:` and `repo:`.
- [x] A key a view does not understand shows greyed with `not used here`
      in that view's funnel menu and filters nothing there.
- [x] The Stream's kind and view chips and the Artifacts type filter sit
      in the funnel's `This view` section.

### Tests

- Unit:
  - [x] each view's key set applies known keys and reports unknown ones;
        negative control: without the per-view key set an unknown key
        hides everything.
- Integration:
  - n/a: the view store's `filter.query` is unchanged.
- E2E:
  - [x] Chromium at 1366 and 390 px: set `agent:` in Queue, switch to
        Stream, Agents and Match, each filtered; one funnel bottom left;
        screenshots.
