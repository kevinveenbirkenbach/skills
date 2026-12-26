# 277 - Commands That Need the Operator Stop and Say So

## User Story

As the operator, I want every card whose command waits for my input to stop
with a clear stamp that opens exactly the window I need, and to step aside
so the other jobs run on, so that one login never blocks the hub runner
and I never have to guess why a job hangs.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: 2026-12-07 the row `operator/rotate-gh-token-1207`
   (`gh auth refresh`) waited for a browser login for over 30 minutes; the
   one-job hub runner queued every other row behind it and the hub showed
   "Runner down".
2. **Detect before and during**: before a run, `operator.py`'s `PROMPTED`
   pattern grows (`gh auth login|refresh`, `ssh-keygen`, `passwd`,
   `git credential`, `ansible -K`/`--ask-become-pass`, `sudo`, `gpg`), and a
   matching row becomes a CLI row at once. During a run, the runner watches
   the job's output for prompt shapes (a device code with a URL, `Press
   Enter`, `Password:`/`Passphrase`, `[y/N]`, `Open this URL`) and for a job
   that waits without output on a known prompt; a hit marks the job
   `needs_you` with the prompt kind. Rejected: the static list alone, the
   live watch alone.
3. **What a click opens**:
   - browser or device flow: a sheet with the one-time code, a copy
     button and an Open button for the URL in a new tab; the job runs on
     once the flow is done there;
   - yes/no or Enter prompt: two buttons that write the answer to the
     job's input;
   - password or passphrase: never through the hub; the job is cancelled
     and requeued as a CLI row with its command to copy.
   Rejected: everything to CLI, the hub answering every prompt.
4. **Park, run the rest**: a job that needs the operator is parked beside
   the runner, which takes the next job at once. After 15 minutes without
   input the parked job is cancelled and requeued as a CLI row. Rejected:
   no timeout, CLI at once.
5. **Everywhere, deck stops**: the same `✋ Needs you` stamp with a gently
   moving hand shows on the Match card, the release card's state pill
   (273), the Stream task overview, Waits on Operator, the Controls queue
   and the dock (count badge). The Match deck brings that card to the front
   and pauses there until the operator acts or skips. Reduced motion keeps
   the hand still.
6. **No secret in the hub**: the prompt text shown is cut to the prompt
   line; output lines after a password prompt are never stored.
7. **Order**: hub line, right after 279 and before 276, as it fixes a live
   runner jam. Rejected: after 276.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from today's runner jam and brainstorm"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔎 A · Detect and park"]
        A1["📜 PROMPTED grows, CLI rows at once"] --> A2["👂 Live prompt watch in the runner"]
        A2 --> A3["🅿️ Park the job, next job runs, 15 min to CLI"]
        A3 --> A4{"🧪 Unit + integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["✋ B · Stamp and sheet"]
        B1["✋ Stamp in Match, release pill, Stream, Waits, Controls, dock"] --> B2["🪟 Sheet: code + Open, yes/no buttons, CLI handoff"]
        B2 --> B3["⏸️ Match deck pauses on the card"]
        B3 --> B4{"🧪 E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Detect

- [x] `operator.py add` with the command `gh auth refresh --hostname
      github.com` stores the row with `terminal: true`; `gh pr view 1`
      does not.
- [x] Such a program marks the row wherever the command or a pinned shell
      script runs it, also in the code for `eval`, `trap`, `su -c`, `runuser
      -c`, `script -c` or `flock -c` and from a variable that holds it; as
      an argument, in a message or in a pinned file of another kind it is
      data and marks none. A pinned file is a shell script by its suffix
      (`.sh`, `.bash`, `.dash`, `.ksh`, `.zsh`), by a `#!` line that names a
      shell, or as text with neither, as in `bash /x/run`.
- [x] A job printing `First copy your one-time code: ABCD-1234` and
      `https://github.com/login/device` is marked `needs_you` with kind
      `device`, code `ABCD-1234` and that URL within one beat.
- [x] A job printing `Password:` is marked kind `secret`, cancelled and
      requeued as a CLI row; no output after that line is stored.
- [x] A job printing `Continue? [y/N]` is marked kind `confirm`.

### Park

- [x] While a `needs_you` job is parked, the next queued job starts within
      one poll.
- [x] A parked job without input for 15 minutes is cancelled and its row
      becomes a CLI row; its card says so.

### Stamp and sheet

- [x] The stamp shows on the Match card, the release state pill, the Stream
      task row, Waits on Operator, the Controls queue and as a dock badge.
- [x] A click on a `device` stamp opens the sheet with the code, a copy
      button and an Open link to the URL; a `confirm` stamp offers Yes and
      No, and the answer reaches the job's input.
- [x] The Match deck shows the card in front and does not rotate past it
      until it is acted on or skipped.

### Tests

- Unit:
  - [x] the extended `PROMPTED` pattern for each listed command and three
        look-alikes that must not match; negative control: today's pattern
        misses `gh auth refresh`.
  - [x] every way a script runs such a program and every way it only names
        it; negative control: without the handed code and the variables
        those forms stay unseen: `tests/test_needs_you_prompted.py`.
  - [x] the prompt classifier for device, confirm, secret and plain output.
- Integration:
  - [x] a fake job that prints a device code is parked, the next job runs,
        the timeout requeues it as a CLI row; a fake `[y/N]` job receives
        `y` through the hub.
- E2E:
  - [x] Chromium at 1366 and 390 px: the stamp in each view, the device
        sheet, the confirm buttons, the paused deck; screenshots.
