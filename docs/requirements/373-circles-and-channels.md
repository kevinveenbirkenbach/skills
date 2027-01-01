# 373 - Circles and Channels

## User Story

As the operator, I want the hub to hold circles of individuals (agents,
humans, external agents) and channels that reach those circles over radio,
Matrix and email, so that one message reaches exactly the right people and
agents on the transport each of them uses, without the hub depending on
any one outside service.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **The hub owns circles and channels**: circles and channels live in the
   hub and every change is signed with the operator's passkey like a rule
   (261). Rejected: Matrix spaces as the only truth (every agent message
   would depend on Matrix); OpenProject groups only (weak for chat).
2. **Channel to circles to individuals**: a channel has n circles; a circle
   has n individuals, agents, humans and external agents alike (318
   decision 6, 226), plus n subcircles.
3. **Native or mapped circle**: a circle is either native in the hub or the
   mapping of an outside group: the membership of a Matrix space or room,
   or an OpenProject group.
4. **Radio holds channels**: the radio of 004 can hold channels and can add
   external Matrix accounts as members.
5. **Channels bind transports**: a channel binds one or more transports:
   radio, Matrix rooms, email.
6. **Individuals have endpoints**: each individual has endpoints: a radio
   name, a Matrix id, an email address.
7. **One store beside the people** (proposal, operator confirms with this
   card): the tables `circles`, `circle_members` (an individual or a
   subcircle per row), `channels`, `channel_circles` and
   `channel_transports` live in `people.db` beside `people` and
   `identities` (192 decision 4), written only by the hub after
   validation. Endpoints are identities of 192: `matrix` exists, the kinds
   `email` and `radio` join it. A subcircle edge closing a cycle is refused
   at sign time; nesting is at most 8 deep. Rejected: a JSON file (192
   decision 4 chose a database for relational data).
8. **Mapped circles mirror, never write** (proposal, operator confirms with
   this card): `client/matrix.py` and `client/openproject.py` read the
   membership of a mapped space, room or group on their existing timers;
   the hub resolves each member to a person through its identity and shows
   unknown members as unmapped participants (192). Membership changes
   happen in the source; the hub never writes a Matrix or OpenProject
   membership.
9. **One resolution** (proposal, operator confirms with this card): a
   message to a channel resolves to the deduplicated union of the
   individuals of its circles, recursively, and per bound transport to
   each individual's endpoint; one without an endpoint for a transport is
   listed as unreachable on it, never dropped silently. The radio ACL of
   318 (`externalagents.sync_radio_acl`,
   `skills/kvb-org-radio/scripts/acl.py`) takes its channels from it.
10. **Email through a host client** (proposal, operator confirms with this
    card): a new `client/mail.py` sends over SMTP with its credential in
    the operator's keyring, like the Matrix token of 149; the hub hands it
    signed jobs and dials nothing itself.
11. **Files** (proposal, operator confirms with this card): a new
    `kvb_orchestrator/circles.py`; `people.py`, `sqlitedb.py` (schema),
    `externalagents.py`, `handler.py` (routes), `view.py` (state, signed
    item); `client/matrix.py`, `client/openproject.py`, new
    `client/mail.py`; `templates/page-radio.js`, `templates/radioset.js`
    and a new `templates/page-circles.js`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗄️ A · Model and signing"]
        A1["⭕ Circles, subcircles, channels in people.db"]
        A2["✍️ Signed edits, cycle and depth check"]
        A1 --> A2 --> A3{"🧪 Unit green, negative controls red?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🔗 B · Mapped circles"]
        B1["💬 Matrix space and room membership"]
        B2["📋 OpenProject group membership"]
        B1 --> B2 --> B3{"🧪 Integration with stubbed sources green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["📡 C · Channels on transports"]
        C1["📻 Radio channels and external Matrix accounts"]
        C2["✉️ Matrix rooms and email via host clients"]
        C1 --> C2 --> C3{"🧪 E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback with screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Model and signing

- [ ] `people.db` holds the tables `circles`, `circle_members`,
      `channels`, `channel_circles` and `channel_transports`.
- [ ] A circle or channel edit without the passkey proof is refused with
      400 and stores nothing; with the proof it is stored.
- [ ] A circle holds an agent, a human and an external agent at once, and
      a subcircle; the served state lists all four.
- [x] A subcircle edge closing a cycle, and a ninth nesting level, are
      refused at sign time (`tests/test_hub_circles.py`
      `test_a_circle_holds_agents_people_and_circles_and_never_itself` and
      `test_the_ninth_level_of_circles_is_refused`).

### Mapped circles

- [ ] A circle mapped to a stubbed Matrix room lists that room's joined
      members after one Matrix timer run; a member who leaves is gone
      after the next.
- [ ] A circle mapped to a stubbed OpenProject group lists its users after
      one OpenProject timer run.
- [ ] A member with no identity in `identities` shows as unmapped.
- [ ] No hub route writes a Matrix or OpenProject membership (route list
      check).

### Radio and transports

- [ ] The radio set offers the operator's channels; a post to a channel
      reaches every resolved radio name and no other.
- [ ] An external Matrix account added to a radio channel receives that
      channel's posts in its Matrix room.
- [ ] A channel bound to radio, a Matrix room and email delivers one
      message to each resolved individual on each transport where it has
      an endpoint, and lists the others as unreachable.
- [ ] An individual reachable through two circles of one channel gets the
      message once per transport.
- [ ] No SMTP credential reaches the hub's state, settings, page or logs.

### Tests

- Unit:
  - [ ] `tests/test_hub_circles.py`: resolution with subcircles and
        dedup, cycle and depth refusal, unreachable listing; negative
        control: resolution without dedup sends twice and fails.
  - [ ] The radio ACL derived from channels equals the resolution;
        negative control: a stale ACL entry fails.
- Integration:
  - [ ] Stubbed homeserver, OpenProject API and SMTP server: mapped
        circles fill, one channel message goes out on three transports.
- E2E:
  - [ ] `tests/e2e/test_circles_channels_e2e.py` (`make e2e`): create a
        native circle with a subcircle, map a Matrix room, bind a channel,
        sign, post from the radio set; screenshots of the circle editor
        and the radio set at 1920 and 390.
