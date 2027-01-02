# 551 - A Note Never Shows a Key

## User Story

As the operator, I want a key that stands in the note of an account to be covered everywhere the
hub shows or hands out that note, so that a screenshot, a shared screen or an export never gives
it away.

Evidence: a screenshot of the accounts table showed keys in the column Note in plain text.

## Decisions (operator-confirmed 2026-12-31, answer `1e320d87f1aa3c87`; do not re-litigate)

1. **Keys in the column Note are covered.** Rejected: leaving the column as it is.

## Norms

- **WCAG 2.2 level AA** for the new button: name, focus and keyboard.
- **OWASP ASVS 5.0.0 level 1** is the norm of the hub for security. The build read chapter V14,
  Data Protection, on 2027-01-01 from the repository of OWASP. Chapter V16 on logging was not read.
  - Level 1 asks for no sensitive data in a URL (14.2.1): the plain note travels in the body of an
    answer to a POST. It asks that such data leave the page when the session ends (14.3.1): the
    page covers the note when it is left.
  - Covering itself is level 3 (14.2.6): sensitive data stays masked until a person asks to see
    it. The hub goes beyond its own level here; there is no deviation.
  - Level 2 asks for `no-store` (14.3.2) and for no sensitive data in the storage of the browser
    (14.3.3): both hold for the note. Its field no longer keeps a history.

## Decisions of the agent (not confirmed)

1. **The programs that find secrets elsewhere find them here too.** Two rules for notes stand
   beside them, because a person writes a note: a word of 20 characters or more is covered unless
   it is a web or e-mail address, and so is the rest of the line after a word such as password,
   Passwort, PIN or key and a colon or an equals sign; "token limit: 40 million" stays readable. Covering too much costs one click,
   covering too little shows a key.
2. **The words before the key stay readable**: "key for the laptop: ••••".
3. **The server covers it**, not the page. The plain text leaves the hub only through decision 4.
4. **One button shows one note** for 30 seconds, after the passkey, and the audit log names the
   account and the time, never the key.
5. **The export always covers it.** An import that brings back a covered note leaves the stored
   note as it is, and so does a file without a column for notes, so nothing is lost.
6. **Typing a key into a note is answered with a hint**: the note is no safe place, the password
   store is. The hub saves it all the same, because the text may only look like a key.
7. **Nothing stored is changed.** The operator takes old keys out by hand and renews them.

## Findings of the build

- **The diff rules are not in the hub.** They belong to the scanner on the host. The server uses
  the two programs it already has: `leaks.py` of `kvb-check-leaks`, which refuses a key in a leak
  report, and the one that covers the output of a job. Both had to say where a key stands, which
  they now do with the patterns they had.
- **A cover takes the whole word.** No rest of a key stays beside it.
- **Words changed around a cover are refused.** The hub cannot know what the covered part should
  become, so it names the next step: write the whole note anew.

## Limits

- A key below 20 characters without a word such as "password" and a colon before it looks like any
  other word and stays visible, and so does a key inside a web address that looks like a word.
- The same holds when a comma, a semicolon or a time stands between such a word and its colon.
- What follows such a word is covered also if it is no key; of several words after one of 20
  characters or more only the first is.
- A page that was open while somebody else put a key into a note still holds the old note, and a
  save from it writes the old note back.
- While the installed `leaks.py` is older than this hub, every note is covered whole.
- A row that is not stored yet shows what was just typed into it.
- Notes the browser kept in its field history before this build stay in its storage until the
  operator clears it; the page no longer offers them.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Cover"]
        A1["🖥️ Server covers keys in every answer"] --> A2["📤 Export and import"]
        A2 --> A3["👁️ Button, passkey, 30 seconds"]
        A3 --> A4{"🧪 Tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1["📸 Table shown with invented keys"]
    B1 --> B2{"💬 Operator feedback?"}
    B2 -- "✏️ changes" --> A1
    B2 -- "👍 fits" --> D1["🏁 Review, commit card, hand-over"]
```

## Acceptance Criteria

### Cover

- [x] A note with an invented key shows its words and covers the key in the table, in its form and
      in its tooltip.
- [x] No answer of the hub holds the key before the passkey was used, seen in the recorded answers.
- [x] A note without a key looks as it does today.
- [x] The export holds the covered note, and importing that file again leaves the stored note as it
      was.

### Show

- [x] The button shows one note after the passkey and covers it again after 30 seconds, and at once
      when the page is left.
- [x] Without the passkey the hub refuses, also for an agent that asks over the interface.
- [x] The audit log names account and time and holds no part of the key.

### Hint

- [x] Saving a note that looks like it holds a key shows the hint once and saves the note.

### Tests

- [x] **Unit**: notes with no key, one key, two keys and a key at the edge of the text.
- [x] **Integration**: every answer of the hub that carries an account, export, import.
- [x] **E2E**: show and cover one note by mouse and by keyboard, wide and narrow.
