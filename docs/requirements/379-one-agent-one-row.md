# 379 - One Agent, One Row

## User Story

As the operator, I want every agent to appear exactly once in the hub, under
its current name, whatever it was called before, so that a rename never
splits an agent's order, claims or tasks across two rows.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Session id is the identity** (card 57e1809b): every name the hub reads
   (session title, claim, radio sender, register worker and party) resolves
   on the server to exactly one session id. Rejected: a stable agent record
   that sessions attach to (a new table and bind step for a restart case
   nobody asked for); merging rows only in the overview (the orphaned order
   and claims would stay).
2. **Old names are aliases**: when a session's title changes, its previous
   name stays an alias of that session until another session takes that
   name; the newest holder wins, as `Directory.find` does today.
3. **Stores keep the session id**: agent order, register workers and
   parties, and claims store the session id beside the name; existing
   name-only entries are migrated once by resolving them through the
   aliases.
4. **No row from a bare name**: the page never builds an agent entry from a
   raw name; a name that resolves to no session shows as unknown text, not
   as an agent row.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🪪 A · Identity"]
        A1["🔗 Aliases: old names to session id"] --> A2["💾 Stores keep the session id, one migration"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · Page"]
        B1["🚫 No row from a bare name"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Identity

- [x] After a session's title changes from `A` to `B`, `Directory.key("A")`
      and `Directory.key("B")` return the same session id.
- [x] When another session later takes the name `A`, `A` resolves to that
      session and `B` still to the first.
- [x] No graph node has a `name:` pseudo key for a name that any session
      ever held.

### Stores

- [x] `agent-order.json` entries carry the session id; a renamed agent keeps
      its place (`tests/test_hub_one_agent_one_row.py`,
      `test_a_renamed_agent_keeps_its_place_and_is_one_entry` and
      `test_pin_writes_the_session_beside_each_name_once`).
- [x] Register workers and parties and claim files carry the session id;
      the renamed agent's tasks and claims show under its new name
      (`tests/test_hub_one_agent_one_row.py`,
      `test_tasks_and_parties_show_under_the_new_name` and
      `test_a_running_hub_serves_one_node_and_one_order_entry_for_a_renamed_session`).
- [x] The one-time migration resolves every name-only entry it can and
      leaves the rest unchanged, listing them
      (`tests/test_hub_one_agent_one_row.py`,
      `test_the_hubs_pass_writes_the_session_beside_every_name_it_can_and_lists_the_rest_unchanged`).

### Page

- [x] The agent overview shows one row for a renamed session, with its new
      name, its order place and its rings
      (`tests/e2e/test_one_agent_one_row_e2e.py`, also after another session
      took the old name).
- [x] The tasks filter lists each agent once (the same tests).
- [x] An open card shows the name of the window, also when its agent was
      bound under an older one (operator chat of 2026-12-30), with the bound
      name behind it in brackets, since a window takes any title. A title
      that is not short and plain leaves the bound name alone. A name two
      agents held stays as the card says it, and a Bind card shows the name
      it binds (`tests/test_hub_window_names.py`,
      `test_a_card_shows_the_window_name_with_the_bound_one_behind_it_and_a_bind_card_what_it_binds`;
      `tests/e2e/test_one_agent_one_row_e2e.py`,
      `test_chromium_the_longest_title_a_card_shows_leaves_the_bound_name_in_sight`).
- [x] A window title that stands only in the transcript is read from there
      (the same file,
      `test_the_title_a_transcript_says_last_is_the_name_of_its_session`).

### Tests

- Unit: alias resolution over a rename, a later takeover of the old name,
  and an unknown name; the store migration.
- Integration: a running hub renames a session and serves one node for it.
- E2E: the overview and the tasks filter after a rename show one entry;
  Chromium and Firefox.
