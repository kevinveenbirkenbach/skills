# 246 - Match: E switches between card mode and file mode

## User Story

As the operator, I want one key to switch Match between walking the cards
and walking the files of a card, with W, A, S and D meaning the same moves
in each mode, so that I can hold D through many files without ever
deciding a card by accident.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **E toggles, Enter and Escape stay** (card 5343e4d3ec8d7c7f): E opens
   file mode (today's focus mode) on the front card and closes it again;
   Enter still opens it and Escape still closes it. Rejected: E as the
   only switch, E plus Escape without Enter.
2. **Card mode: W previous card, S next card** (card 53a7a6b4115dc69c):
   W shows the card before the front card, S the card after it, without a
   decision and without Later's mark; D, A, Q and Backspace keep their
   meaning (requirement 244: D accepts, or opens the next unseen file while
   one is unseen). Jumping between file heads moves to file mode;
   requirement 244's W and S head jumps in card mode end. Rejected: W and
   S scrolling the front card, W as Later and S as Undo. Exception,
   needs-you stays in front: requirement 277 decision 5 wins; S and W do
   not move past a needs-you card, the key shows a short hint why, and
   Later remains the way to put it aside (operator pick 2026-12-09).
3. **File mode: W and S between files, D Fine, A Flag, Undo on Backspace**
   (card c4a9cdc49eabe099): W opens the file before, S the file after,
   without a verdict; D judges the file fine and opens the next one; A
   flags it and opens its comment field; Backspace takes back the last
   verdict. Rejected: verdicts by button only, Undo on U.
4. **After the last file only Space goes on** (card 1247d1fc5ab10281):
   the page after the last file is the card's accept page. D, also held,
   stops there and the page shows `Space accepts`; Space accepts the card
   only on a fresh press (a keydown with `repeat` set is ignored); A still
   opens the reject with its feedback. Rejected: any Space, Space plus
   Shift+A only.
5. **The next card opens in file mode** (card dc8f1fa58f35d09d): after
   Space accepts, the next card opens in file mode at its first file; a
   card without files opens in card mode. E switches to card mode at any
   time. Rejected: every new card in card mode.
6. **A passkey prompt keeps the view** (card c6b7e80e0b5317d6): while and
   after KeePassXC asks for a passkey for a file or a card, Match keeps the
   mode, the front card, the file page and the scroll position it showed
   before the prompt; nothing jumps back to the file. Rejected: card mode
   at the top of that card.
7. **Out of scope**: the release card and GitHub cards keep their own
   keys; touch swipes and the buttons keep their meaning.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + six cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["⌨️ A · Keys per mode"]
        A1["🔀 E toggle, mode chip"] --> A2["🃏 Card mode W/S between cards"]
        A2 --> A3["📄 File mode W/S, D Fine, A Flag, Backspace Undo"]
        A3 --> A4["⏸️ Accept page: D stops, fresh Space accepts, next card in file mode"]
        A4 --> A5{"🧪 Unit green, negative controls red?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["🔐 B · View across the passkey"]
        B1["🔎 Reproduce the jump in E2E"] --> B2["📌 Keep mode, card, page, scroll"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Switch

- [x] E on a card with files opens file mode at its first file; E in file
      mode returns to card mode with every verdict and comment kept.
- [x] Enter opens and Escape closes file mode as before.
- [x] The mode shows on the page (card mode or file mode) and in the key
      help.

### Card mode

- [x] W makes the card before the front card the front card, S the card
      after it; neither records a decision nor Later.
- [x] D, A, Q and Backspace act as requirement 244 defines.

### File mode

- [x] W opens the file before, S the file after, without a verdict.
- [x] D marks the file fine and opens the next; A flags it and opens its
      comment field; Backspace takes back the last verdict.

### Accept page

- [x] D pressed or held on the last file reaches the accept page and stops
      there; no card is accepted by D in file mode.
- [x] A fresh Space on the accept page accepts the card; a repeated
      Space keydown does nothing.
- [x] After the accept the next card opens in file mode at its first file;
      a card without files opens in card mode.

### Passkey

- [x] A passkey prompt started from file mode leaves mode, front card,
      file page and scroll position as they were before it.

### Tests

- Unit:
  - [x] key maps per mode (E, W, S, A, D, Space, Backspace) and the
        repeat guard; negative control: with the guard removed a held
        Space accepts two cards.
- Integration:
  - n/a: the change lives in the page script; the hub API is unchanged.
- E2E:
  - [ ] Chromium at 1366 and 390 px: E toggles, W/S walk cards then
        files, held D stops on the accept page, Space accepts and the next
        card opens in file mode; a stubbed passkey prompt keeps the view;
        screenshots of both modes and the accept page.
