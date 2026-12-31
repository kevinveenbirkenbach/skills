# 377 - Script Pages on Command Cards

## User Story

As the operator, I want every script a command card would run to show as
its own page on the card, checked against the hash it was pinned with, so
that I read exactly what will run before I accept it.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **Script as its own page** (card 22acd553): every script the command
   runs (`bash <path>`, `sh <path>`, `python3 <path>`, an executable path
   as the first word) or pins (`--pin <absolute path>=<sha256>`) shows as
   a page of the card, with the same viewer, dot, seen mark and verdicts as
   a diff file (376). Rejected: following scripts the script calls (more to
   read, the pin already fixes the entry point); path and hash only (the
   operator would leave the hub to read it).
2. **Pin parsing**: a `--pin` operand is split at its last `=` into path
   and sha256; today the whole word is taken as the path and the file is
   never found.
3. **Readable roots**: the hub reads scripts under the rows directory
   (`~/.local/state/agents-shared/rows`), the installed operator scripts
   directory and `/tmp`; every other path, and every path under a sandbox
   `denyRead` root, shows as refused with its reason and no content.
4. **Pin check**: the page shows the file's sha256 next to the pinned one;
   a mismatch, a missing file or a refused read of a pinned script marks
   the page red and blocks Accept with the reason.
5. **Bound into the card**: the script text is part of the card's payload
   hash, so an accept approves exactly the text shown; a script changed
   after the card was drawn re-issues the card as partly new.
6. **Limits stay**: at most 8 files of 64 KiB each per card, as for named
   files today; a larger script shows its size and is refused.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔎 A · Read the scripts"]
        A1["✂️ Split --pin path=sha256"] --> A2["📂 Read under rows, opscripts, /tmp"]
        A2 --> A3["🔐 Compare sha256 with the pin"]
        A3 --> A4{"🧪 Unit tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🪪 B · Show them on the card"]
        B1["📄 Script page with dot and seen mark"] --> B2["🛑 Mismatch red, Accept blocked"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Reading

- [x] `payloads.named_paths` returns `<path>` for the operand
      `--pin <path>=<sha256>` and keeps the pinned sha256 with it.
      (now `shown_files.named_paths` with `scriptpins.pins_of`;
      `tests/test_pinned_scripts.py`)
- [x] A command `bash <rows dir>/x.sh` with `--pin <rows dir>/x.sh=<sha>`
      yields one card file with state `ok`, its content and its sha256.
      (the state is called `read`; `tests/test_pinned_scripts.py`)
- [ ] A script under the installed operator scripts directory is read the
      same way. (open: the list an approval signs would change with it;
      until then its page shows both hashes and no text, and its pin
      counts)
- [x] A script under `~/.ssh` or any other `denyRead` root yields state
      `refused` with the reason and no content.
- [x] A script outside the three roots yields state `refused`.
      (`tests/test_pinned_scripts.py`)
- [x] A script over 64 KiB yields state `refused` with its size.

### Pin check

- [x] A pinned script whose sha256 differs from the pin yields state
      `mismatch`, and the card's Accept is refused with "script differs
      from its pin". (`tests/test_pinned_scripts.py`)
- [x] A pinned script that is missing yields state `missing` and blocks
      Accept the same way. (`tests/test_pinned_scripts.py`)
- [x] Changing the script after the card was drawn changes the card's
      payload hash and re-issues the card with that page partly new.

### Card

- [x] The script shows as a page of the card with its own dot, its path
      in the header, its content, its sha256 and the pinned sha256.
      (`tests/e2e/test_match_script_pages_e2e.py`, Chromium)
- [x] Fine, Flag and the went-over mark work on the script page as on a
      diff file and are stored as in 376.
      (`tests/e2e/test_match_script_pages_e2e.py`, Chromium, after a
      reload)
- [x] A mismatch page is drawn red and its dot is red.
      (`tests/e2e/test_match_script_pages_e2e.py`, Chromium)

### Tests

- Unit: pin operand parsing; reads per root, refusal per denied root,
  outside root and size; sha256 match, mismatch and missing; payload hash
  changes with the script text.
- Integration: a command card built through the running hub from an
  operator row with a pinned script carries the script page; Accept is
  refused for a mismatching pin.
- E2E: the script page with its dot and hashes, the red mismatch page and
  the refused Accept; Fine on the script page stored after a reload;
  Chromium and Firefox.
