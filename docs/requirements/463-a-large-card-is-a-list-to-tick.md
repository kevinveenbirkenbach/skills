# 463 - A Large Card Is a List to Tick

## User Story

As the operator, I want a card with thousands of files to show me only the list of
its files, so that I can accept or reject them in groups instead of opening each one.

Evidence: on 2026-12-23 a merge card held 4185 files. Every one was drawn as a row
and a dot, and Accept stayed grey until each had been opened once. The way around it,
Select mode (416), takes the whole card or nothing and is not visible on the card.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **A list from a limit on** (operator chat): a larger card shows its files, not
   their changes. The operator ticks some or all and accepts them, or rejects them
   with one comment, which sends the card with these files back to its agent.
2. **The limit is a rule** (operator chat): it starts at 100 files and is changed
   under Rules.
3. **What goes away** (card d7f5a0715b8bd056, verified message d995885723ea0c51,
   like decisions 4 to 7): on a large card nobody has to open every file. The
   signature says how many files were accepted without being opened.
4. **Sensitive files one by one**: rights, install scripts and workflows of GitHub
   cannot be accepted in a group; they stand on top.
5. **Ticks per folder**: one on a folder takes everything in it; a click on a file
   shows its change. Rejected: a flat list only.
6. **Moved files are one line** with their number, when nothing in them changed.
7. **Lines count too**: the list also comes from 5000 changed lines on.

Rejected in the brainstorm: a sample of 20 files that has to be opened. It protects
little and costs many clicks.

## Decisions of the agent (not confirmed)

1. **One setting for every browser**: both numbers live in the hub's `match`
   settings, not in one browser as the 1000 of 416. The sheet of 416 takes the same
   number of files, so there is one limit.
2. **Sensitive** is `DiffModes.risky()`, which knows workflows, hooks, settings,
   secret rules and deletions, plus scripts that install or run as root, plus every
   file with a masked block. A pure move or a deletion that belongs to one is judged
   by its old and its new path. There is one list of patterns, not two.
3. **The facts come from git**: the marks `parent` and `moved` of 416 decision 4,
   never a guess of the browser. A merge also gets one line for the files that equal
   the merged side.
4. **Only what is visible is drawn**: the list holds the rows in view, folders start
   closed, and the change of a file is fetched when it is opened. The strip of dots
   gives way to one bar with the shares accepted, rejected and open.
5. **Accept needs every file**: ticked, or opened and judged fine. A rejected file
   rejects the card, as today. Nothing is accepted by scrolling past it.
6. **The proof stays the same**: one passkey signature over the card's hash. The
   number of unopened files and the names of the groups go into the signed text and
   into the ledger entry.
7. **Below the limit nothing changes.** A card can be switched to the list or back
   by hand; the choice holds for that card.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm, picked by card"] --> P2["📋 Requirement"]
    end
    P2 --> A1
    subgraph A["📏 A · The limit"]
        A1["🃏 Card arrives"] --> A2{"📦 Over 100 files or 5000 lines?"}
        A2 -- "no" --> A3["🔎 File by file, as today"]
        A2 -- "yes" --> A4["🗂️ List: sensitive, moved, folders"]
    end
    A4 --> B1
    subgraph B["☑️ B · Tick"]
        B1["⚠️ Open the sensitive ones"] --> B2["☑️ Tick folders and lines"]
        B2 --> B3{"👍 All fine?"}
        B3 -- "yes" --> B4["🔑 One signature, unopened files counted"]
        B3 -- "no" --> B5["💬 One comment, back to the agent"]
        B4 --> B6{"🧪 Unit and E2E green?"}
        B5 --> B6
        B6 -- "🔴 no: fix" --> A4
        B6 -- "🟢 yes" --> BF{"💬 Feedback on screenshots?"}
        BF -- "✏️ changes" --> A4
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install card"]
```

## Acceptance Criteria

### The limit

- [ ] A card with 100 files and 5000 lines opens as today; one with 101 files, and
      one with 5001 lines, opens as the list.
- [ ] Both numbers are fields under Rules, checked by the hub, and hold in every
      browser after a reload; the sheet of 416 uses the same number of files.
- [ ] The switch on the card shows the other view and keeps ticks and verdicts.

### The list

- [ ] Sensitive files stand on top, have no tick for a group and keep Accept grey
      until each was opened; the reason of each is named.
- [ ] A tick on a folder takes every file in it but the sensitive ones, and shows a
      half tick when only some are taken; taking it back works the same way.
- [ ] Files that only moved are one line with their number, which opens to old and
      new path; a moved file with a changed line is not among them.
- [ ] A click on a file shows its change below its row, fetched only then.
- [ ] With 5000 files the page holds at most 200 rows, opens within one second and
      answers a tick within 100 ms on the laptop (measured, numbers in the pull
      request).

### The answer

- [ ] Accept works once every file is ticked or judged fine, asks for one passkey and
      gives the proof `approval.py verify` takes.
- [ ] The signed text and the ledger entry name how many files were accepted without
      being opened; a card below the limit still needs every file opened.
- [ ] Reject sends one comment with the ticked files, folders written as folders, to
      the agent; the agent reads the paths from the message.
- [ ] The keys of the file view (X, Shift+X, C) do the same in the list.

### Tests

- Unit: both limits at the number and one above it; sorting into sensitive, moved,
  equal to the merged side and rest, with negative controls; the tick of a folder;
  the gate of Accept with one sensitive file left closed.
- Integration: from the card over the signature to `approval.py verify` and the
  ledger with the number of unopened files; a reject with 300 files.
- E2E: a card of 5000 files at 1920 and 390 with screenshots: tick a folder, open a
  sensitive file, accept; a second one rejected with a comment.
