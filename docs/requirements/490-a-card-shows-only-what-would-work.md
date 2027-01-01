# 490 - A Card Shows Only What Would Work

## User Story

A card says "upload this", the operator signs, and a moment later it is red because the branch
on the server moved an hour ago. The click was wasted, and nobody could tell beforehand. After
this change a card brings a check that only looks, it shows only while that check passes, and a
card that would fail steps aside before somebody clicks it.

As the operator, I want to see only cards whose click would work now, so that every click does
something.

As an agent that sends a card, I want to learn at once that my step would fail and why, so that I
repair it before anybody looks at it.

## What Exists and What Is Missing

| Part | Where | State |
| --- | --- | --- |
| A row is checked when it is added and again after the click | [455](455-a-row-is-tried-before-it-reaches-the-operator.md) | there when it is added; the second look is open |
| Some checks when a row is added: syntax, tools, pins | `operator.py add` | there |
| A gate at the card and again at the merge | [424](424-merge-a-round-with-one-signature.md), [433](433-proven-pull-requests-come-to-the-merge-card.md) | there, merges only |
| Fixed kinds of checks without a shell command | `kvb-org-operator/checks.md` | there, for "is it done" |
| A row held back until such a check passes | `operator.py add --after-check` | there; once free, it stays free |
| A waiting card turns STALE when tree, HEAD or a file it names changed, and signing it is refused | [012](012-match-review.md), decision 8, `matching.py` | there, for what lies on the laptop |
| A lapsed approval keeps its place | [420](420-expired-approval-declines-to-the-agent.md) | there |
| What a server says while a card waits, cards that are no rows, a look after their click | nowhere | **this document** |

455 holds the row, this document every other card and what changes on a server between sending and
click. Both are built as one piece.

## Decisions (from the task, 2026-12-27)

The tool is one of seven picked with the signed answer `dd9a303fda38db6f`, as the task says.

1. **Proven first**: "the row or card brings a check that only reads, and shows only when it
   passes."
2. **No tool may make a signature, a pin or a deny rule weaker.**

## Decisions of the agent (not confirmed)

1. **Every card that does something after the click brings a check**: commit, upload, merge,
   release, installation, start of a round. An info card
   ([462](462-an-info-card-explains-and-asks-nothing.md)) and a question whose answers run
   nothing bring none.
2. **Two kinds of checks, two places.** The `--check` of a script runs once, when the card is
   sent, in the sandbox of its agent and without the rights of the row (455, decision 3). What is
   repeated while the card waits runs outside that sandbox, so it is only a fixed kind of an
   installed program, never a command out of the card. Rejected: repeating the script, since it
   would run the code of an agent again and again without a click.
3. **The fixed kinds**: head of a branch, head of a pull request, its checks and threads, a tag
   that is not there yet, a checksum of a file, a program that is there. A new kind is a change of
   the installed program with its tests. In `operator.py add` the option is called `--ready`, since
   `--check` there already says when a step is done.
4. **A failed check moves the card, it does not delete it.** It stands folded under "Not ready"
   with its reason, its agent is told once, and it comes back to its place when the check passes.
   STALE stays as it is, and a card whose approval lapsed keeps its place, as 420 says.
5. **No answer is not a yes.** When GitHub is silent, the card waits under "Not ready" with the
   age of the last look.
6. **A passed check gives no right.** The signature covers what it covers today, the pins and the
   deny rules stay. The card shows time and result beside the button, outside of what is signed.
   A script ran in the sandbox of its agent, who could forge its result, so that one reads
   "reported by the agent"; only a fixed kind reads "seen by the hub".
7. **After the click the fixed kinds look once more**, for every kind of card and right before its
   first step. A part whose check fails does not run, and nothing that builds on it. Independent
   parts of a card, such as the answers of 487, go on, and the card names what was left out.
8. **Scripts of our own have to know `--check`.** For a foreign program the fixed kinds of
   decision 3 and the checks of 455 are enough, and the card says that only these ran. Open
   question: is a script without it refused or marked?
9. **One look at GitHub for all cards**, from the sync the host already runs
   ([474](474-a-row-shows-what-it-waits-for.md), decision 2).

## Alone and With a Click

| Alone | Only with a signed click | Never |
| --- | --- | --- |
| run a check that reads, hide a card that is not ready, show it again, tell its agent | the step itself, a new kind of check through its installation | a part of the step as a trial, a command out of a card, a check instead of a signature |

## Approach

```mermaid
flowchart TD
    subgraph A["🤖 A · Agent sends"]
        A1["🃏 Card with its check"] --> A2{"🧪 Passes in the sandbox?"}
        A2 -- "🔴 no" --> A3["↩️ Reason to the agent, no card"]
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["⏳ B · Card waits"]
        B1["👀 Shown with time of the check"] --> B2{"🔎 Fixed kinds, every look: still true?"}
        B2 -- "🟢 yes" --> B1
        B2 -- "🔴 no" --> B3["📁 Not ready, with the reason"]
        B2 -- "❔ no answer" --> B3
        B3 --> B2
    end
    B1 --> C1["🔑 Click"]
    subgraph C["▶️ C · After the click"]
        C1 --> C2{"🔎 Fixed kinds once more"}
        C2 -- "no" --> C3["⛔ This part does not run, says why"]
        C2 -- "yes" --> C4["▶️ Runs"]
    end
```

## Acceptance Criteria

### Sending

- [ ] A card of each kind of decision 1 without a check is refused, and the answer names what is
      missing.
- [ ] A card whose check fails never stands in the deck, and its agent gets the reason in the
      answer to its call.
- [ ] A check that tries to write a file, a branch or a comment changes nothing, and the card is
      refused.
- [ ] A shell command in the place of a fixed kind is refused.

### Waiting

- [ ] A card whose branch moves on the server leaves the deck with the next look and stands under
      "Not ready" with the reason; its agent is told once.
- [ ] The same card is back at its old place after the first look that passes.
- [ ] While GitHub gives no answer, the card stands under "Not ready" and shows the age of its last
      look.
- [ ] 50 waiting cards cause one look at GitHub per round, not 50.

### Nothing Gets Weaker

- [ ] A changed command, tree or pin after the signature is refused, also when the check passed.
- [ ] The tests of signatures, pins and deny rules pass without a change to them.
- [ ] The result of a script reads "reported by the agent", also when the agent sends other words.
- [ ] A commit, an upload, a merge, a release and a round whose fixed check turns false between the
      last look and the click do not run and say why.
- [ ] A card whose approval lapsed stays where it was.

### Result

- [ ] In the week after the installation no row fails with the reason "check missed it" of 455 for a
      state that one of the fixed kinds reads.

### Tests

- Unit: each fixed kind with a counter-check; the way of a card out of the deck and back.
- Integration: a local bare repository whose branch moves while a card waits; a check that writes.
- E2E: a card that becomes "Not ready" while it is in front, at 390 and 1280 pixels.
