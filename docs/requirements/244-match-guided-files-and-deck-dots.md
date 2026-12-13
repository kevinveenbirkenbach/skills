# 244 - Match: guided file walk, matte Accept and a dot row for the deck

## User Story

As the operator, I want Accept and the D key to walk me through a card's
unseen files and a compact dot row in place of the chip bar, so that I see
at once what is left to look at and where I stand in the deck, without a
crowded row of chips.

## Decisions (operator-confirmed 2026-12-05; do not re-litigate)

1. **Accept is matte green with a counter while files are unseen**: as long
   as a commit card holds a file the operator has not opened (✅/⬜ of the
   file heads) or a masked block not revealed, Accept is a desaturated light
   green, stays clickable and shows `n/m seen` under its face; it turns full
   green once every file is seen. Rejected: grey (reads as forbidden, while
   a click guides), a progress ring (harder to read than a number).
2. **D walks through the files**: while files are unseen, D and a click on
   Accept scroll to the next unseen file, open it and mark it ✅ (masked
   blocks: reveal first, as today); once all are seen, D accepts. W and S
   jump to the previous and the next file head; A stays Reject; Undo moves
   from S to Backspace; Later moves from W to Q (operator pick, one fixed
   key beside W; rejected: Space, W meaning Later only on cards without
   files). Scrolling a file head into view marks it seen as
   today. Rejected: W/S with Later on Space (two keys move away from their
   habit), opening the focus mode automatically (a second screen for a
   one-file card).
3. **The chip bar becomes a dot row**: one dot per waiting card in deck
   order, coloured by kind (Commit, Command, Ask, Decision, Rule), a blocked
   or stale card red, the front card ringed, `k / n` beside the dots. Hover
   or focus shows the card title, agent and kind; a click brings that card
   to the front. Released cards no longer appear in the row: their result
   stays a stamp on the release card (230). Rejected: a counter per kind
   (hides order and position), the next three as a list (still a list of
   titles), no row at all (no position in the deck).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🟢 A · Matte Accept and D walk"]
        A1["🧩 seen counter, matte tone, D next file, W/S file jump, Undo on Backspace"] --> A2{"🧪 Unit + E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🔵 B · Dot row"]
        B1["🧩 dots by kind, ring on front, k / n, hover title, click to front"] --> B2{"🧪 Unit + E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, install, commit with operator OK"]
```

## Acceptance Criteria

### Accept and the file walk

- [ ] ~~A commit card with 2 of 5 files opened shows Accept in the matte tone (`data-seen="partial"`), enabled, with `2/5 seen` under its face.~~ superseded by 321 (operator pick 2026-12-09)
- [ ] ~~With every file opened and every masked block revealed, Accept has `data-seen="all"`, full green, and the counter is gone.~~ superseded by 321 (operator pick 2026-12-09)
- [ ] ~~D on that card scrolls the next unseen file head into view, opens it and turns its ⬜ into ✅; the card stays the front card.~~ superseded by 321 (operator pick 2026-12-09)
- [x] D on a card with every file seen accepts it, as Accept did before.
- [ ] ~~W scrolls to the previous file head, S to the next; neither accepts, rejects or undoes.~~ superseded by 246 and 296 (operator pick 2026-12-09)
- [x] Backspace undoes the last step on the deck; S no longer does.
- [x] Q sends the front card to the back (Later); W no longer does.
- [x] The `?` sheet and the palette list D, W, S, Q and Backspace with their new labels (shortcuts.js table).
- [x] A command, ask, decision or rule card keeps D = Accept and has no counter.

### Dot row

- [ ] ~~The chip row (`.match-peeks` with `.match-peek` chips) is gone from the deck; `.match-dots` holds one dot per waiting card in `matchView.order`.~~ superseded by 297 (operator pick 2026-12-09)
- [ ] ~~Each dot carries `data-kind` of its card; a blocked or stale card's dot has `data-tone="bad"`; the front card's dot has `aria-current="true"`.~~ superseded by 297 (operator pick 2026-12-09)
- [ ] ~~`k / n` beside the dots names the front card's position and the deck size.~~ superseded by 297 (operator pick 2026-12-09)
- [ ] ~~Hover or keyboard focus on a dot shows title, agent and kind in its tooltip and aria-label.~~ superseded by 297 (operator pick 2026-12-09)
- [ ] ~~A click on a dot brings that card to the front.~~ superseded by 297 (operator pick 2026-12-09)
- [ ] ~~Released cards add no dot; a failed release shows only as the stamp on the release card.~~ superseded by 297 (operator pick 2026-12-09)
- [ ] ~~At 390 px width the row fits in one line without horizontal scroll for 30 cards (dots shrink), and shows `+N` past 40.~~ superseded by 297 (operator pick 2026-12-09)

### Tests

- Unit: the seen counter and tone from a card's files and opened set; D's choice between next file and Accept; the dot list from an order with kinds, blocked and stale cards; a negative control each (counter ignores masked blocks, D accepts with unseen files, released card adds a dot).
- Integration: n/a: no hub API changes; the card fields (`files`, `diff_sha256`, `blocked`, `stale`) exist.
- E2E: Chromium at 1366 and 390 px: D walks three files then accepts; W/S jump between file heads; Backspace undoes; the dot row shows the right count, ring and tones, and a click brings the clicked card to the front; screenshots for the operator checkpoints.
