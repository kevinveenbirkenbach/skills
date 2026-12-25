# 461 - A Command Card Says What It Is For

## User Story

As the operator, I want a command card to say in large words what it is for and
to show its command once and short, so that I decide by its purpose and not by
reading folders and checksums.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **Origin** (operator chat, screenshot of a card of Cosmos): the command stood
   there twice, as the title and in its box, while the sentence on what it is for
   stood small and grey between them.
2. **Profile** (card 40e36bf060897afd, verified message 42233ed370272fc2): one
   large sentence, below it one line with a symbol per step, repository, branch,
   commit and folder in a column on the right. Rejected: every part of the command
   with a name of its own (more to read), the steps as a picture side by side
   (empty for a single step).
3. **Once**: the command never is the title. It stands in one place, at the end
   of the card.
4. **Short and larger**: long folders and checksums are shortened, the text is
   larger, symbols carry the lines.
5. **Three colours**: red runs as root, orange waits for a signature, blue is only
   information (462). Commit and decision cards lose their blue label for orange.

## Decisions of the agent (not confirmed)

1. **The words come with the row**: `operator.py add --title "<what it is for>"`,
   at most 90 characters, and up to six `--step <symbol>:<text>` with symbols from
   one list: upload, sign, wait, merge, stop, install, delete, start, check,
   restart. A new row without a title is refused with an example. An older row
   shows the first sentence of its reason, without one the name of its script.
2. **The words are the agent's**: title and steps are part of the card's payload
   hash, so the release signs what was shown. The card names whose words they are.
3. **Only what is certain is shortened**: the home folder as `~`, a path to its
   last two parts, a commit to seven characters, `pins.py run` with its pins to
   "2 files checked", and that only when the hub read every pinned file and its
   sha256 fits. Every other word stands uncut. A pin that does not fit is red and
   blocks the accept (377).
4. **The whole command is one click or one key away**, the release sheet still
   shows it whole, and copying always copies the whole one. What the accept signs
   does not change (215, 232).
5. **Pinned files can be read**: the hub reads the folders 377 names, which it
   refused until now with "outside /tmp", and the pages folder beside them.
6. **Below 760 pixels** the column on the right goes below the steps.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["🎨 Drafts, picked by card"] --> P2["📋 Requirement"]
    end
    P2 --> A1
    subgraph A["📝 A · The words"]
        A1["🏷️ operator.py --title and --step"] --> A2["🔐 Both in the payload hash"]
    end
    A2 --> B1
    subgraph B["🃏 B · The card"]
        B1["🔎 Large sentence and steps"] --> B2["✂️ Command once and short"]
        B2 --> B3["📂 Pinned files are read"]
        B3 --> B4{"🧪 Unit and E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install card"]
```

## Acceptance Criteria

### The words

- [ ] `operator.py add` without `--title`, with 91 characters, a seventh step or an
      unknown symbol is refused, each with its own reason.
- [ ] A card whose title or step changed after it was drawn is partly new, and its
      former accept no longer holds.

### The card

- [ ] The command stands exactly once on the card, and never in the title.
- [ ] A row from before this requirement shows the first sentence of its reason as
      the title.
- [ ] A word the rules do not know stands uncut in the short line; two pins that
      fit read "2 files checked", and one that does not fit is red and blocks the
      accept.
- [ ] A click and a key open the whole command; the copy button copies it whole.
- [ ] A pinned file below the rows and pages folders opens on the card; one behind
      a symlink or below a denied folder stays refused.
- [ ] Commit and decision labels are orange, and no card that waits for a
      signature is blue.

### Tests

- Unit: each shortening with its negative control; the refusals of the tool; the
  payload hash with a changed title; the readable folders.
- Integration: a row from `operator.py add` to the drawn card.
- E2E: the card of the screenshot at 1920 and 390 with screenshots; the whole
  command opened by key.
