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

## Proposed, not confirmed yet

- **12. Where the mail client reads its servers** (1 January 2027):
    `~/.config/kvb-orchestrator/mail.json`
    holds `{"address", "user", "smtp", "imap"}`, both servers as
    `smtps://host:port` or `imaps://host:port`, or `smtp://` and `imap://`,
    which go on only after STARTTLS; the password stays in the keyring
    (`service kvb-orchestrator account mail`). Without the file or the
    password nothing is sent and the page says why.
- **13. A channel opens no radio to an external agent** (1 January 2027):
    what an external agent may
    read on the radio is signed for that agent alone (318). A channel sends
    to the members of its circles one by one and leaves that list as it is,
    so putting somebody into a circle never lets an outsider read more.
    Rejected for now: deriving the ACL from the circles, as decision 9 says,
    because one signature about a circle would then change what an outsider
    reads without naming it.
- **14. The host reads only a room the operator signed for** (1 January
    2027): `client/matrix.py` checks
    the signed mapping itself before it asks who is in a room, once and
    within the 15 minutes a signature counts, and keeps what it checked out
    of the hub's reach. So a room is mapped only while the Matrix client can
    read one; later it is mapped again. A room it cannot read shows why and
    what to do in place of its members.
- **15. A channel carries words** (1 January 2027): a recording or a picture
    goes to one agent or person; the
    composer says so and keeps it. The passkey names every address outside
    the hub the message goes to.
- **16. The names of a mirrored group go with the mapping** (2 January 2027):
    once no circle mirrors a room or group any more, who was in it is
    deleted: the hub does it at once for a Matrix room, the laptop at its
    next run, within five minutes, for a group of OpenProject. Of a group no
    circle mirrors only the name is kept. While the laptop cannot read which
    groups the circles mirror, the members stay and the page says why. A
    group that is gone or may not be read says why and what to do.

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

- [x] `people.db` holds the tables `circles`, `circle_members`,
      `channels`, `channel_circles` and `channel_transports`.
      Evidence: tests/test_hub_circles.py,
      test_the_data_page_names_the_columns_it_shows_of_every_table_with_people_in_it,
      reads every one of them; circles and circle_members came with 451.
- [x] A circle or channel edit without the passkey proof is refused with
      400 and stores nothing; with the proof it is stored.
      Evidence: tests/test_hub_circle_channels.py,
      test_a_channel_is_stored_only_with_the_passkey; for a circle
      tests/test_hub_circles.py.
- [x] A circle holds an agent, a human and an external agent at once, and
      a subcircle; the served state lists all four.
      Evidence: tests/test_hub_circle_channels.py,
      test_a_circle_serves_an_agent_a_person_an_external_agent_and_a_circle_at_once.
- [x] A subcircle edge closing a cycle, and a ninth nesting level, are
      refused at sign time (`tests/test_hub_circles.py`
      `test_a_circle_holds_agents_people_and_circles_and_never_itself` and
      `test_the_ninth_level_of_circles_is_refused`).

### Mapped circles

- [x] A circle mapped to a stubbed Matrix room lists that room's joined
      members after one Matrix timer run; a member who leaves is gone
      after the next.
      Evidence: tests/test_hub_circle_channels.py,
      test_a_circle_mirrors_the_members_of_a_room_and_who_leaves_is_gone,
      and for decision 14
      test_the_host_reads_no_room_the_operator_did_not_sign_for and
      test_a_room_the_host_cannot_read_says_why_until_it_can, for decision 16
      test_the_names_of_a_room_go_with_the_last_circle_that_mirrors_it.
- [x] A circle mapped to a stubbed OpenProject group lists its users after
      one OpenProject timer run.
      Evidence: tests/test_hub_circle_channels.py,
      test_a_circle_mirrors_a_group_of_openproject_as_its_host_client_wrote_it,
      and tests/test_openproject_groups.py for the run of the timer. For
      decision 16 test_a_group_the_host_cannot_read_says_why_and_what_ends_that
      and, in the second file,
      test_the_members_go_with_the_last_circle_also_while_nobody_answers.
- [x] A member with no identity in `identities` shows as unmapped.
      Evidence: both tests of mirrored circles above, and
      tests/e2e/test_circles_channels_e2e.py on the page.
- [x] No hub route writes a Matrix or OpenProject membership (route list
      check).
      Evidence: tests/test_hub_circle_channels.py,
      test_no_route_of_the_hub_changes_who_is_in_a_room_or_a_group.

### Radio and transports

- [x] The radio set offers the operator's channels; a post to a channel
      reaches every resolved radio name and no other.
      Evidence: tests/test_hub_circle_channels.py,
      test_one_message_reaches_each_member_once_per_way_and_names_who_cannot_be_reached,
      and the composer in tests/e2e/test_circles_channels_e2e.py.
- [x] An external Matrix account added to a radio channel receives that
      channel's posts in its Matrix room.
      Evidence: the same test: Carol has a Matrix account and no name on the
      radio, and gets the message in her direct room. This holds for what a
      person signs to the channel; what agents post on the radio reaches no
      Matrix account.
- [x] A channel bound to radio, a Matrix room and email delivers one
      message to each resolved individual on each transport where it has
      an endpoint, and lists the others as unreachable.
      Evidence: the same test, against a made-up homeserver and made-up mail
      servers.
- [x] An individual reachable through two circles of one channel gets the
      message once per transport.
      Evidence: the same test; Alice is in both circles of the channel.
- [x] No SMTP credential reaches the hub's state, settings, page or logs.
      Evidence: tests/test_hub_circle_channels.py,
      test_the_password_of_the_mail_server_reaches_neither_the_hub_nor_a_page.

### Tests

- Unit:
  - [x] `tests/test_hub_circles.py`: resolution with subcircles and
        dedup, cycle and depth refusal, unreachable listing; negative
        control: resolution without dedup sends twice and fails.
        Evidence: TestReach of tests/test_hub_circle_channels.py and
        tests/test_hub_circles.py; without the one rule for two names the
        message goes out twice and the test fails.
  - [ ] The radio ACL derived from channels equals the resolution;
        negative control: a stale ACL entry fails.
        Open: see decision 13: the ACL of an external agent stays what its
        own signature says until the operator decides otherwise.
- Integration:
  - [x] Stubbed homeserver, OpenProject API and SMTP server: mapped
        circles fill, one channel message goes out on three transports.
        Evidence: tests/test_hub_circle_channels.py and
        tests/test_openproject_groups.py with tests/_mail_stub.py.
- E2E:
  - [x] `tests/e2e/test_circles_channels_e2e.py` (`make e2e`): create a
        native circle with a subcircle, map a Matrix room, bind a channel,
        sign, post from the radio set; screenshots of the circle editor
        and the radio set at 1920 and 390.
        Evidence: every step by mouse and by keyboard at 390 and 1920 px,
        the circle editor itself in tests/e2e/test_circles_tab_e2e.py.
