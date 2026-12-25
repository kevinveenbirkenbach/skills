# 388 - Open Work Counts Everywhere

## User Story

As the operator, I want every place in the hub that holds work waiting on
me to show its count, with every such item as a Match card I can act on or
hide, so that the numbers always tell me what is left to do and the cards
make me set everything up directly.

## Decisions (operator-confirmed 2026-12-16; do not re-litigate)

1. **Sources, configurable** (pick d37486ba, operator's own answer): three
   scopes exist: (a) work that needs your hand: Match cards of every kind,
   agent sessions waiting for a binding, unconnected accounts, open leaks;
   (b) a plus alarm states: hooks down, runner down, radio deaf,
   unreachable agents, passkey signing off; (c) b plus unread radio
   messages addressed to the operator. The default is (b). The scope is
   set per source in a sub-view of the Controls (`rules`) tab. Queue jobs
   running and waiting are shown as information in the cycle and never
   count as to-do.
2. **Hidden is hub-wide** (pick 3ee399e2): hiding a card, session, account
   or leak is stored in the hub, undoable through the eye's Unhide, and
   expires after 7 days like dropped keys. Every count, every browser and
   the agents' `match_visible` leave a hidden item out. Rejected: per
   browser (another browser would still count it).
3. **New card kinds: D does it, A hides** (pick 984de1c1): agent session
   (D binds it under the passkey), account (D opens its Set up flow in
   place), leak (D starts the rotation as today's Rotate), alarm (D opens
   its fix: log or rows); A hides each. Rejected: A refuses (destructive
   by a swipe); cards only pointing to their page (one click more).
4. **A count opens the open-work sheet** (pick 52acbfcf): one sheet "Open
   for you", a row per source with its count and a filter, and a jump to
   the Match deck pre-filtered to that source; the same sheet from every
   badge and from the avatar count.
5. **Agents badge counts your work** (pick a4485a87): agent sessions
   waiting for a binding plus unreachable agents; the number of active
   agents joins the badge's cycle as information with its own icon.
6. **One badge, cycling** (operator chat 2026-12-16): a tab with more than
   one number shows one count dot that cycles through them about every
   3 s with an overlapping fade, each number with its icon; the split pill
   "13 | ▶2" goes. Reduced motion shows the to-do number only.
7. **Counts in the submenus** (operator chat): every flyout item shows its
   own count; Match becomes an item of the Tasks flyout with its count
   always shown.
8. **Avatar count** (operator chat): the account avatar carries the sum of
   unconnected accounts and agent sessions waiting for a binding, minus
   hidden ones; the account menu shows the count per section.
9. **Filters**: the Match show filter gains a checkbox per new kind; the
   open-work sheet filters per source.
10. **Bug** (seen 2026-12-16): the account menu renders the text `null`
    under "No session waits for a binding." (`page-principals.js`, a
    `null` child in `replaceChildren`).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧮 A · One open-work model"]
        A1["🗂️ Sources, scope setting, hub-wide hide"] --> A2{"🧪 Unit + integration green, negative control red?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🃏 B · New card kinds"]
        B1["🔐 session, 🔗 account, 🔑 leak, 🚨 alarm cards"] --> B2{"🧪 Unit + E2E green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["🔢 C · Counts in the UI"]
        C1["💫 cycling badge, flyout counts, avatar count, open-work sheet, null fix"] --> C2{"🧪 E2E green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit card, install from local"]
```

## Acceptance Criteria

### Model

- [ ] `/api/state` serves one `open` map: per source the to-do count and
      the item ids, after hiding and scope (integration).
- [ ] With the default scope, alarm states count and radio messages do not;
      switching the scope in Controls changes the served counts without a
      restart (integration).
- [ ] Queue jobs running and waiting are served as information and are in
      no to-do total (unit).
- [ ] A hidden item leaves every count and `match_visible`, Unhide brings it
      back, and a hide expires after 7 days (integration).

### Cards

- [ ] Each waiting agent session, unconnected account, open leak and alarm
      in scope is a Match card of its kind (integration).
- [ ] D on a session card binds it under a passkey signature; on an account
      card opens its Set up flow; on a leak card starts the rotation; on an
      alarm card opens its fix (E2E).
- [ ] A on any of these cards hides it hub-wide (E2E: the count drops in a
      second browser context).
- [ ] The Match show filter lists every new kind with its count (E2E).

### Counts in the UI

- [ ] A tab with two or more numbers shows one dot cycling through them
      with an overlapping fade; no split pill remains (E2E).
- [ ] With `prefers-reduced-motion`, the dot shows the to-do number only
      (E2E).
- [ ] Every flyout item shows its count; the Tasks flyout lists Match with
      its count (E2E).
- [ ] The avatar shows the sum of unconnected accounts and waiting
      sessions; each account-menu section shows its own count (E2E).
- [ ] A click on any count opens the open-work sheet with a row per source
      and a working jump into the pre-filtered deck (E2E).
- [ ] The account menu never renders the text `null` (E2E).

### Tests

- Unit: the open-work model over every source, the scope switch, the hide
  expiry; a negative control proving the tests fail on the base code.
- Integration: `/api/state` `open`, the scope setting, hub-wide hide and
  Unhide, each new card kind built from its source.
- E2E: one Chromium spec per area (cycle, flyout, avatar, sheet, new
  cards, null), with screenshots for the operator's feedback checkpoint.
