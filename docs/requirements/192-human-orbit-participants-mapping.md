# 192 - Human Orbit: Participants and Mapping

Source: operator request of 2026-12-03 ~11:20, relayed by Stage 2.0.

## User Story

As the operator, I want the Human Orbit on the Agents overview to show every
participant the active filters cover, with a mapping from person to identities
and accounts I can edit, so that I see who takes part and as whom.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **All participants**, subject to the active filters.
2. **Editable mapping**: person to identities or accounts.

3. **Identities** (operator pick 2026-12-04): git author e-mails, GitHub
   logins, Matrix ids, OpenProject users and Claude accounts.
4. **A database, not a file** (operator 2026-12-04: "more databases than
   files"): people and identities are relational (one person, many
   identities, each identity at most one person), so they live as two
   SQLite tables next to the audit database of 212, written only by the
   hub after validation; other tools read the database. The SQLite
   handling of `audit.py` moves into one shared module both use. Rejected:
   the hub settings, a JSON file in the shared agents directory.
5. **It feeds 190**: the avatar e-mail comes from the mapping.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + questions"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🗄️ A · Store"]
        A1["🧱 sqlitedb.py shared by audit and people, people.db with people + identities"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🪐 B · Orbit and editor"]
        B1["🪐 Participants on the human ring, signed mapping editor"] --> B2{"🧪 Integration and E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Store

- [x] `sqlitedb.Database` holds the connection, schema and transaction
      handling; `audit.Audit` and `people.People` both derive from it.
- [x] `people.db` lives in the hub state directory next to `audit.db` with
      the tables `people` and `identities`.
- [x] An identity kind is one of `git_email`, `github`, `matrix`,
      `openproject`, `claude`.
- [x] The database refuses a second person for the same identity
      (`UNIQUE (kind, folded)`), whatever the case of the value.
- [x] The person records of the former `humans.json` move into the database
      once, and the file is renamed with `.imported`.
- [x] The audit store behaves as before: `tests/test_audit_store.py` and
      `tests/test_hub_audit.py` stay green.

### Mapping

- [x] `POST /api/humans/identities/sign` and `POST /api/humans/identities`
      assign an identity to a person or release it, only with the
      operator's passkey signature over exactly that change, like a person
      record.
- [x] Assigning an identity another person holds moves it; the answer names
      the person that held it before.
- [x] A change without a valid signature, or naming a person that does not
      exist, changes nothing.

### Orbit

- [x] `/api/state` serves `humans.participants`: every identity a person
      holds or the GitHub sample, the OpenProject sample or the Claude
      accounts name, each with its person or `""`.
- [x] Every unmapped participant sits on the human ring of the Agents
      Orbit as its own node; a mapped one is drawn as its person.
- [ ] ~~The All / Human / Artificial filter shows the participants under All
      and Human and hides them under Artificial.~~ superseded by 226
      (operator pick 2026-12-09)
- [x] A click on a participant opens a popup that maps it to a person; the
      person popup lists its identities with a release button and a form
      that maps one more.

### Tests

- Unit:
  - [x] the participants under each filter (`tests/test_hub_people_mapping.py`
        `TestOrbit`).
  - [x] mapping merge: assign moves, release drops, the database refuses a
        second holder (negative control).
- Integration:
  - [x] a mapping round trip through the hub: sign, assign, read the
        participants, release; an unsigned or foreign signature changes
        nothing.
- E2E:
  - [x] Chromium: editing a mapping moves an identity to its person in the
        orbit (`tests/e2e/test_human_orbit_mapping_e2e.py`).
