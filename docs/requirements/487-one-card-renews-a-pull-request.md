# 487 - One Card Renews a Pull Request

## User Story

A repair of an open pull request costs one click for the commit, one for the upload, and
after that somebody still writes the new text and an answer under every remark. Six lines wrote
a script of their own for it. After this change one card shows all of it, one signature carries
it out, and a remark that has to wait becomes an issue instead of being forgotten.

As the operator, I want to read a repair, its new text and all its answers on one card, so
that one signature brings the pull request up to date.

As a line on the laptop, I want one tool for this way, so that I neither write nor repair a
script of my own.

As a reviewer, a person or a program, I want an answer under each of my remarks with a link to
the commit or the issue, so that I do not have to ask what became of it.

## What Exists and What Is Missing

| Part | Where | State |
| --- | --- | --- |
| Commit, upload and a new pull request with one signature | [456](456-one-signature-carries-a-change-to-its-pull-request.md) | planned, not built |
| The text of a pull request | `body.py` of `kvb-git-pr-create` | there |
| A verdict for each thread | `tend_prs.py` of `kvb-ci-tend-prs`, [207](207-tend-pull-requests.md) | there; `answer` writes to GitHub at once, no card shows the words, and the signed merge round of 433 calls it too |
| Signed writes to GitHub from the hub | `github_actions.py`, [126](126-github-signed-actions.md) | there |
| One issue with the small remarks of a pull request | `routine_issues.py`, [433](433-proven-pull-requests-come-to-the-merge-card.md) | there |
| Renewing an open pull request, its answers and its issues in the same signature | nowhere | **this document** |

## Decisions (from the task, 2026-12-27)

The tool is one of seven picked with the signed answer `dd9a303fda38db6f`, as the task says.

1. **One card**: "one card that commits, uploads and opens or renews a pull request, and
   answers its review threads".
2. **Nothing is forgotten**: "a remark that waits becomes one issue, linked in the answer".
3. **Every public write needs a signed click.**

## Decisions of the agent (not confirmed)

1. **It adds to 456 and repeats nothing of it.** Checks, time limit and the ban on protected
   and foreign branches hold as they stand there. Both are built as one piece. Rejected: a
   second way to upload.
2. **The card shows the exact words**: per remark the remark, the verdict and the answer. Two
   things do not exist yet, so the answer holds the marks `{commit}` and `{issue}`. Nothing takes
   their place but the full number of the signed commit and the address of the issue that this
   signature opened.
3. **The signature covers, beside the fields of 456**: number and head of the pull request,
   its old text as a checksum and its new text, and per remark its id, its newest comment, the
   answer, whether it is resolved, and title and text of its issue. Remarks outside of threads,
   such as the text of a review, count too, as the merge gate of
   [214](214-pr-merge-gate.md) asks for them.
4. **The order is fixed**: commit, upload, issues, text, answers, resolve. So no answer says
   "repaired" before GitHub holds the repair. Where the upload stops, nothing else is written.
5. **What moved is left alone**: a thread with a newer comment and a text somebody changed
   meanwhile stay as they are, and the card names them. The other answers go out.
6. **One issue per waiting remark**, found again by a mark with the id of the remark, so a
   second run opens none. When the issue of 433 already holds the remark, the answer links it.
7. **A remark that names a weakness never becomes a public issue.** The card shows its number
   only and the line takes the private way. The thread stays open and holds the merge until the
   repair is public; then it is answered like any other. The round of 433 puts small remarks into
   a public issue and merges, so it has to count each marked weakness as Major.
8. **Answers without a commit use the same card**, a tick per pull request, as in
   [424](424-merge-a-round-with-one-signature.md). `tend_prs.py answer` itself refuses to write
   outside of a signed row, in every runtime; a hook only says so earlier. Inside of one, as in
   433, it writes and marks the finding as seen. That changes 207. The issues 433 opens
   without asking (its decision 3, card `ec8af994eb4c6ef0`) stay as they are until this is
   answered. Open question: may an agent write on GitHub without a click at all?
9. **The six scripts go** when this is installed, as [482](482-agents-spend-fewer-tokens.md)
   says for scripts that write to GitHub.

## Alone and With a Click

| Alone | Only with a signed click | Never |
| --- | --- | --- |
| read threads, sort them, write texts, look for an issue, build the card, report | commit, upload, open or change a pull request, answer, resolve, open an issue | merge, main, force, a branch of someone else, a weakness in public |

## Approach

```mermaid
flowchart TD
    subgraph A["🧾 A · Without a click"]
        A1["📥 Threads of the pull request"] --> A2{"⚖️ Verdict per thread"}
        A2 -- "right" --> A3["🔧 Repair, answer with the mark for the commit"]
        A2 -- "wrong" --> A4["🔎 Answer with the proof"]
        A2 -- "waits" --> A5["📌 Issue and answer with its link"]
        A2 -- "a weakness" --> A6["🔒 Number only, private way"]
        A3 --> A7["🃏 One card with every word"]
        A4 --> A7
        A5 --> A7
        A6 --> A7
    end
    A7 --> B1{"🔑 Signed?"}
    B1 -- "no" --> A2
    B1 -- "yes" --> C1
    subgraph C["🚀 C · In this order"]
        C1["💾 Commit and upload by 456"] --> C2{"🧪 GitHub holds the commit?"}
        C2 -- "no" --> C3["⛔ Nothing else is written"]
        C2 -- "yes" --> C4["📌 Issues, then the text"]
        C4 --> C5["💬 Answers, then resolve"]
        C5 --> C6["🧾 What was left alone, and why"]
    end
```

## Acceptance Criteria

### Card and Signature

- [ ] One signature on the card of an open pull request leads to the commit, the upload, the
      new text and one answer per listed remark, word for word as on the card but for the two
      marks.
- [ ] A changed answer, issue text, thread or pull request number after the signature writes
      nothing.
- [ ] A card without a commit answers threads of two pull requests with one signature.

### Order and Doubt

- [ ] A refused upload leaves no answer, no issue and no new text on GitHub.
- [ ] Every answer that names a commit names one the branch on GitHub holds.
- [ ] A thread with a comment newer than the card gets no answer and is named; the others do.
- [ ] A text changed on GitHub after the card was sent stays as it is and is named.

### Remarks That Wait

- [ ] A waiting remark leads to exactly one issue, and its answer links it; the same card run
      a second time opens none.
- [ ] A remark the issue of 433 holds already is linked there and opens no new one.
- [ ] Until its repair is public a remark marked as a weakness causes no answer, no issue and no
      merge, also in the round of 433, and none of its words stand on the card.

### The Old Ways

- [ ] `tend_prs.py answer` outside of a signed row writes nothing, also when another script calls
      it, and the signed merge round of 433 still answers its small remarks with it.
- [ ] After the card the merge gate of 214 names none of the remarks the card answered, a thread
      and the text of a review among them.

### Tests

- Unit: each signed field with a changed value as counter-check; the two marks; the
  search for an existing issue; the filter for a weakness, with a planted word.
- Integration: a local bare repository and a stand-in for GitHub: whole way, refused upload,
  moved thread, changed text, second run.
- E2E: the card with four kinds of threads at 390 and 1280 pixels, by keyboard alone.
