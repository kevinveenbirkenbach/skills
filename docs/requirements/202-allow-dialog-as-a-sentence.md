# 202 - Allow Dialog as a Sentence

Refined by [237](237-allow-similar-describe-first.md): one column, the
sentence first, the chip line behind "Adjust words".

## User Story

As the operator, I want the "Allow similar commands" dialog to show the
command as one line of word chips and the rule as a plain sentence with
allowed and refused examples, so that I understand what I sign without
reading a regex.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Chip line**: the command shows once, as one wrapping line of word
   chips: fixed words grey, variable words coloured and shown as their class
   (‹number›, ‹sha›, ‹word›, ‹path below …›). A click on a chip opens a menu
   of the classes its word allows. It replaces the per-word select column of
   136 and 164. Rejected: a three-step stepper (more clicks); a layout fix
   alone (thirteen selects stay).
2. **Presets mark their difference**: each preset card of 164 shows the
   command with its own variable words highlighted instead of one shared
   example; a count of 0 reads "No other recent ask".
3. **Sentence**: above Sign the rule reads "Allows <agents> until <date>:
   <command with placeholders>", with up to two ✅ recent asks it allows and
   up to two ❌ near misses it refuses (recent asks with the same first word
   that the regex does not match).
4. **Experts fold**: regex, tool glob and directory glob move behind a
   closed "For experts" fold.
5. **Expiry chips**: 1 day, 7 days (preselected), 30 days, next to the
   date field.
6. **Nothing overflows**: chips and code wrap inside their box; one column
   below 900 px; "active" sits next to Sign.
7. **Validation unchanged**: the hub still builds the regex from the picks
   through `/api/rules/suggest`; every cap of 136 holds.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Server"]
        A1["🔎 Near misses in suggest"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🎨 B · Dialog"]
        B1["🏷️ Chip line, sentence, experts fold, expiry chips"] --> B2{"🧪 E2E green at 1920, 1366, 390?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Server

- [x] `/api/rules/suggest` answers `refused`: up to two recent asks with the
      same first word that the pattern does not match.

### Dialog

- [x] `.allow-words` holds one `.allow-chip` per word; no `select` outside
      `.allow-experts`.
- [x] A chip click opens a menu with exactly its word's classes; a pick
      recounts.
- [ ] ~~Each `.allow-preset` highlights its variable words; no two cards show
      identical markup.~~ superseded by 237 (operator pick 2026-12-09)
- [x] `.allow-sentence` names agents, date and the placeholder command, plus
      its ✅ and ❌ lists.
- [x] `.allow-experts` is closed on open and holds regex, tool and directory.
- [x] The expiry chips set the date field; 7 days is pressed on open.
- [x] At 1920, 1366 and 390 px no descendant's box leaves the sheet's box.

### Tests

- Unit:
  - [x] `tests/test_rules_suggest.py`: `refused` lists near misses only, at
        most two; negative control without the field.
- Integration:
  - n/a: the unit test drives the route through the hub's request handler.
- E2E:
  - [x] `test_rules_regex_wizard_e2e.py`: chips, sentence, fold closed, no
        overflow at three widths, a chip pick then Sign creates the rule.
