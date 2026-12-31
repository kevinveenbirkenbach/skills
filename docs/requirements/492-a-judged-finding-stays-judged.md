# 492 - A Judged Finding Stays Judged

## User Story

Before each release an audit reads what changed, and each time it finds the same false alarms and
asks for the same answer. A quick yes to the twentieth of them is how a real weakness slips
through. After this change a finding is judged once and stays judged as long as the code it speaks
about is the same, and the first changed character brings it back.

As the operator, I want to see only findings nobody has judged for exactly this code, so that I
read the few that matter.

As the line that prepares a release, I want a list with verdict, reason and code, so that the
audit costs no reader for what is known.

As somebody who installs the software, I want no accepted finding to outlive the code it was
accepted for, so that an old yes hides no new hole.

## What Exists and What Is Missing

| Part | Where | State |
| --- | --- | --- |
| Audit of the range before a release, bound to the tree | `kvb-release-cut`, [076](076-release-cut.md); the audit itself in `quality` | there; verdicts end with the tree |
| Accepted false alarms of the scanner | `security.py accept`: rule, path, checksum of the line, its neighbours | there, for this one scanner |
| Memory of verdicts in a review | `review_memory.py`, [178](178-shared-review-memory-levels.md): lens, rule, path, whole file, line | there; the audit takes its scan from it (076, decision 6), not its verdicts |
| Waivers of the quality program | `.qualityignore.yml` | there, bound to a path, not to code |
| One list for the audit, bound also to the code a reason leans on | nowhere | **this document** |

## Decisions (from the task, 2026-12-27)

The tool is one of seven picked with the signed answer `dd9a303fda38db6f`, as the task says.

1. **The audit before a release** comes "with a list of findings already judged, each bound to the
   exact code it was judged on."
2. **No tool may make a signature, a pin or a deny rule weaker.**

## Decisions of the agent (not confirmed)

1. **076 keeps the audit**, this document only gives it a memory. Rejected: an audit of its own.
2. **One list, in the store of 178** on the laptop. The rows of `security.py accept` carry no
   signature. They arrive as proposals and hide nothing from the audit. `security.py` and
   `review_accepted.py` count such a row as today until it is judged: signed it moves over, proven
   true or declined it ends. 90 days after the installation the rest ends too. `accept` writes only
   proposals from then on. `.qualityignore.yml` stays: the quality program reads it on GitHub too.
3. **What a verdict is bound to**: the rule, the path, the checksum of the marked lines, that of
   the block around them, and that of **every place its reason names**. "Harmless, because `load()`
   checks the path" ends when `load()` changes. A reason that names no place is bound to the whole
   file. A pure move carries a verdict along only as `security.py` does it today: same file name,
   same top folder, same bytes, same rights.
4. **Four verdicts**: false alarm, wanted, repaired, open. Only the first two keep a finding away
   from the next audit. A repaired one whose old code comes back is shown as "came back".
5. **Two pairs of eyes, then a click.** The agent proposes, a fresh reader who does not see the
   reason tries to prove the finding true and looks for places the reason forgot. What stays is
   signed one by one, never in a group ([181](181-review-waivers-signed-alone.md)). An entry without
   a valid signature hides nothing. 076, decision 4, wants no such round by hand and takes the
   audit's own verdict; here a program starts it. Open question: is the second reader wanted?
6. **The next release needs no new click for the same code**, since the signature covers exactly
   this code. A rule whose text or weight changed is judged anew. Open question: does a verdict
   also end with time?
7. **An open finding stops the release and stays on the laptop**, also away from the task of a
   cloud agent. A card, a log and a pull request show its number and weight only.
8. **The audit says what it left out**: how many findings the list answered, each with its rule and
   the day of its verdict. When the list is missing or damaged, the audit counts everything as new.
9. **In the cloud the list is not there.** [482](482-agents-spend-fewer-tokens.md), decision 2,
   allows audits of public projects there. What such an audit finds for the first time goes into the
   `PRIVATE.md` of [464](464-packages-of-cloud-agents.md) and nowhere else, and the laptop compares.
   Where the store is not private, no such audit starts.

## Alone and With a Click

| Alone | Only with a signed click | Never |
| --- | --- | --- |
| scan, compare with the list, propose a verdict, ask the second reader, mark a repaired finding, throw out an entry whose code changed | false alarm, wanted, each on its own | accept in a group, accept in the cloud, widen an entry to a folder or a rule, show an open finding in public or send it to the cloud |

## Approach

```mermaid
flowchart TD
    subgraph A["🔎 A · Audit"]
        A1["🧪 Findings of the range"] --> A2{"📒 In the list, signed, same code?"}
        A2 -- "yes" --> A3["🗂️ Counted, named with its day"]
        A2 -- "no" --> A4["🧑‍⚖️ Agent proposes a verdict"]
    end
    A4 --> B1
    subgraph B["⚖️ B · Judge once"]
        B1{"🕵️ Fresh reader proves it true?"}
        B1 -- "yes" --> B2["🔒 Open: stays on the laptop"]
        B2 --> B3["🔧 Repair, then audit again"]
        B1 -- "no" --> B4["🔑 One card, one signature"]
        B4 --> B5["📒 Entry: rule, code, every place of the reason"]
    end
    B3 --> A1
    A3 --> C1{"🚦 Nothing open?"}
    B5 --> C1
    C1 -- "yes" --> C2["🏷️ Green, release by 488"]
    C1 -- "no" --> C3["⛔ No release card"]
```

## Acceptance Criteria

### Bound to the Code

- [ ] A judged finding stays away from the next audit while its lines, its block and every place
      of its reason are the same.
- [ ] One changed character in the lines, in the block or in a place of the reason brings it back;
      one elsewhere in the file does not, unless the reason named no place.
- [ ] The same lines at another path are a new finding; a pure move carries the verdict along, one
      with a changed byte, name, top folder or right does not.
- [ ] A repaired finding whose old code returns is shown as "came back".

### No Way Around

- [ ] An entry without a signature, with a wrong one or with a changed field hides nothing.
- [ ] A grant for all green cards signs no verdict.
- [ ] With a missing or damaged list the audit reports every finding.
- [ ] Adding an entry in a cloud session is refused, and so is an audit there without a private
      store.
- [ ] An open finding leads to no release card, and card, log and every file of a package but
      `PRIVATE.md` hold its number and weight but not one word of a planted text.

### Effort

- [ ] A second audit after a change in one of 20 files starts readers only for the findings of
      that file and of the reasons that lean on it.
- [ ] Every accepted row of today is in the new list once, with its reason, as a proposal, and
      hides nothing from the audit before its signature. One that is declined, or that nobody
      judged in 90 days, hides nothing anywhere.

### Tests

- Unit: each part of the binding with one changed character as counter-check; the four verdicts;
  the move of the old rows.
- Integration: a repository with planted findings over three made-up releases: judged, changed,
  repaired, came back.
- E2E: a verdict card carries the mark of 181, so "Grant all green" and the batch bar skip it.
