# 499 - A Question Reads Like a Page

## User Story

A session tells the operator on a decision card what is new and where to look:
three headings, eight numbered points, four addresses. The card shows one fat
block of text with `⟨U+000A⟩` where a line ended. After this change the card
opens with its first paragraph, sets the headings apart, draws the points as a
list, and every address and every file in it opens with a click.

As the operator, I want the question of a card to read like a page, so that I
see at a glance what I decide.

## Decisions (operator-confirmed 2026-12-28; do not re-litigate)

1. **Addresses open with a click** (operator chat, with a picture of the card).
2. **Files open with a click too.**
3. **No raw marks for line breaks**: a line break is a line break.
4. **A better design in general**, not only the line breaks.

5. **The reason of a card reads the same way** (operator chat of 2026-12-30, with a
   picture of a command card whose links stood there as `[156](address)`).
6. **The text of a command card has a form** (operator chat of 2026-12-30, with a
   picture of a reason of twenty lines without a break): `operator.py add` keeps the
   lines of a reason, so its paragraphs and points reach the card.

## Decisions of the agent (not confirmed)

1. **The words stay as they are**: the card draws headings, lists and marks, it
   never drops or moves a word, because the passkey signs the text of the
   agent. A list keeps the numbers its agent gave.
2. **Agents write plain text**: a line in capitals or behind `#` is a heading,
   `1.` or `-` starts a point, an empty line ends a paragraph, two backticks
   hold a name, two pairs of stars something important. Rejected: the Markdown
   of the documents on a card (260), which joins lines and lets a link hide its
   target.
3. **The first paragraph leads** and is the only one in bold.
4. **A file is an absolute path** below a folder of the host; it opens in VS
   Code, as the paths of a diff do. A shortened path and a route of the hub
   stay text.
5. **Hidden characters stay visible** as marks, as in 427.
6. **The same for the words of an option**; a click on a file in it picks
   nothing.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["🖼️ Picture of the operator"] --> P2["📋 Requirement"]
    end
    P2 --> A1
    subgraph A["📝 A · The text"]
        A1["🔎 Split into paragraphs, headings, points"] --> A2["🔗 Files and addresses"]
        A2 --> A3{"🧪 Every word still there?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🃏 B · The card"]
        B1["🎨 Draw it on card, inbox and sheet"] --> B2{"🧪 Unit and E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on the card?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Text

- [x] Headings, numbered points, bullets and paragraphs of a question come out
      as such, in the order of the agent, with the numbers of the agent.
- [x] No word of the question is lost.
- [x] An indented line goes on with the point above it.
- [x] A point that stands further in is drawn below the point above it, and an
      empty line between two points does not end their list.
      (`tests/test_hub_card_text.py`, `tests/e2e/test_card_text_e2e.py`)
- [x] A heading takes one to six `#`, and the line ends of Windows are line ends.
      (`tests/test_hub_card_text.py`)
- [x] A named link opens also inside bold words, with bold words or a name as its
      label and with brackets in its address.
      (`tests/test_hub_card_text.py`)

### Files

- [x] An absolute path opens in VS Code, also in brackets, at the end of a
      sentence and with a line number behind it.
- [x] A shortened path, a route such as `/api/state` and the path inside a web
      address are no file link.

### Card

- [x] The card of the operator's picture shows no `U+000A`, three headings and
      eight points, and its four addresses open.
- [x] A click on a file in an option picks nothing.
- [x] A named link in the reason of a command or decision card shows its words and
      opens with a click.
- [x] The lines of a reason reach the card and the list of the operator's tasks as
      paragraphs, headings and points; the terminal shows them in one line.
- [x] A long reason scrolls in a box of at most a quarter of the window, so the command
      follows close behind it.
- [x] Nothing leaves the card on a phone or on a wide screen.
- [ ] The operator finds the card easy to read.

### Tests

- Unit:
  - [x] `tests/test_hub_card_text.py`, `tests/test_hub_match_reason.py`,
        `tests/test_operator_adding.py`
- Integration:
  - n/a: the server sends the same text as before.
- E2E:
  - [x] `tests/e2e/test_card_text_e2e.py`: the card of the picture in a real
        browser, on a phone and on wide screens.
