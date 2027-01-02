# 516 - A Skeptic Looks at Every Changed Page

## User Story

As the operator, I want every change of a page to get a mark for its look and its use before
it reaches me, so that badly structured or ugly pages no longer land on my desk.

## Decisions (operator-confirmed 2026-12-30, answers `bf7bda094b32c1c2`, `aa80eb2aecfe316e`; do not re-litigate)

1. **A bad mark stops the change too**, not only a measured fault.
2. **The general design skill lies in this repository.** The one for Infinito.Nexus, which
   downloads the pictures of the CI and looks at them in a loop, lies with infinito-nexus and
   looks at use as well as beauty.
3. **First look which foreign skills can be reused.**

## What could be reused, looked for on 31 December 2026

Nothing was taken over: no text, no question, no notice. The builder had no access to the first two
repositories, so the licences below are what the search named, not checked.

| Skill | Licence, not checked | What it has | Use |
| --- | --- | --- | --- |
| [some_claude_skills, design-critic](https://github.com/curiositech/some_claude_skills/blob/main/.claude/skills/design-critic/SKILL.md) | MIT | six weighted marks from 0 to 100, one total | nothing taken over; weighted marks are our own, without "modernity": a trend is no fault |
| [claude-design-skills, design-critique](https://github.com/richhemsley3/claude-design-skills/blob/main/skills/design-critique/SKILL.md) | MIT | ten heuristics of the Nielsen Norman Group and the laws of UX, starts from a picture | nothing taken over; the questions of `reader.md` are our own |
| [claude-for-designers, design-review](https://github.com/mshadmanrahman/claude-for-designers) | MIT | needs a design brief, three levels | not read in full, not used |
| [claude-code-kit, ui-ux-review](https://github.com/escapeboy/claude-code-kit) | MIT | checks code, not pictures | not read in full, not used |

By their description none of them is wired to a commit, compares with the state before or stops a
change. So the questions and the gate are both our own.

## Norms

- **WCAG 2.2 level AA** for what can be measured.
- **ISO 9241-110**, principles of interaction, for the marks on use. Its text was not read for
  this document, so no mark claims to follow it.

## Decisions of the agent (point 5 confirmed by the operator 2026-12-31, answer `8902c0c9396285a9`)

1. **Name: `kvb-check-design`.** It runs as a lens of `kvb-code-review` when a change touches a
   page, a style or a script of a page, and never otherwise.
2. **Two parts.** What can be measured comes from the value `ux` of Quality and is not measured
   twice. The mark for the look comes from one reader who sees pictures.
3. **The reader sees pictures, not code**: before and after, wide and narrow, light and dark,
   taken by the browser test of the project. Without pictures the lens says "not looked at" and
   the change does not pass as good. This holds from the first day for a repository that names its
   camera in `.design.json`; one that names none is told so and not stopped. Work of somebody else
   is not shown here: the review says "foreign work, nobody looked", and a person looks at the
   preview on GitHub or takes the change into a commit of their own after reading it.
4. **Five marks from 0 to 100**: order on the page, readability, colour, use, fit with the other
   pages. Each has one sentence that names the place on the picture.
5. **It stops** when the total is below 70, when one mark is below 50, or when the total is more
   than 5 lower than before. The limits lie in one file, and only the operator changes them.
6. **Old faults do not stop a small change.** A page that was bad before must not get worse; its
   faults become an issue.
7. **A second reader** looks only when the total is within 5 of the limit. The lower mark
   counts.
8. **The same picture is judged once.** The mark is stored with the sum of the picture, so a
   second run costs no tokens.
9. **The operator can wave a change through** with a click and a reason, like any other finding, and
   nobody else: no skeptic clears a bad mark or a changed limit.
10. **The commit card shows** the total beside `ux`, both pictures and the worst sentence.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎨 A · Skeptic"]
        A1["📸 Pictures before and after"] --> A2["🔢 Measured faults of Quality"]
        A2 --> A3["👁️ Reader gives five marks"]
        A3 --> A4{"🚦 Below a limit?"}
        A4 -- "🔴 yes" --> A5["🛠️ Repair and look again"]
        A5 --> A1
    end
    A4 -- "🟢 no" --> B1
    subgraph B["⚖️ B · Calibration"]
        B1["🗂️ Ten pages he has judged"] --> B2{"💬 Marks fit his judgement?"}
        B2 -- "✏️ no" --> A3
    end
    B2 -- "👍 yes" --> D1["🏁 Review, commit card, hand-over"]
```

## Acceptance Criteria

### When it runs

- [x] A change without a page file starts no reader and costs no tokens.
  Proof: `TestWhichPages` in `tests/test_check_design.py`, and `tests/test_code_review_design.py`:
  the review has no such lens then. A script no page is known to run is named and asks for nothing.
- [x] A change of a style file starts it for each page that uses the file.
  Proof: `TestWhichPages`, also through a layout and an import. A page or a style no page is found
  for is looked at by itself, and so is what named a deleted file. A program file or a template
  counts as a page only with markup in it, a link is no use, and a file over the size limit is named.
  The pictures and fonts a page loads belong to its state, so a new one asks for new pictures.
- [x] Without pictures the review is not clean and says which picture is missing.
  Proof: `TestPictures` and `tests/test_code_review_design.py`, in a repository that names its camera.
  Without one the review says so and goes on, also when it cannot read the files (`TestCamera`).
  Only pictures the program took on this computer count; ones a change brings along are refused.
- [x] The pictures from before are taken by the camera of now, with the packages installed here; a
  page it cannot show counts as new, and the review says so. Of the change it gets the
  files its command names and, from its tests and the files it adds, the programs and their data, but
  never a picture, a font or what a page shows.
  Proof: `TestStateBefore`.
- [x] The camera runs only after somebody said that the change is their own and that they read it.
  Proof: `TestWhoseWork`. A second look refuses a commit that neither the default branch of origin
  holds nor somebody made in this clone; the switch is the decision, not this look.

### The mark

- [x] Each of the five marks has a sentence that names a place on the picture.
  Proof: `TestReader`; an answer without the place is refused.
- [x] A total below 70, a mark below 50 and a loss of more than 5 each stop the change.
  Proof: `TestLimits`, on each limit and one beyond it. Each page keeps a finding of its own
  (`TestSeveralPages`), and only the operator's waiver clears it
  (`test_no_skeptic_clears_a_bad_mark` in `tests/test_code_review_design.py`).
- [x] The same pictures give the stored mark, without a second reader.
  Proof: `TestReader`. Other questions in `reader.md` start anew, or a calibration could not repeat.
- [x] A page that was below the limit before and did not get worse passes, and an issue lists
      its faults.
  Proof: `TestLimits` and `TestReader`; `TestMovedPage` for a page that only moved. "Not worse" is
  a loss of at most 5; the program prints the text, and the skill opens the issue.

### Calibration

- [ ] Ten pages the operator has already praised or refused are judged; every refused one is
      below the limit, every praised one above it. The result stands in the pull request.
  Reason: only the operator has these ten pages. The comparing program is built and proven
  with invented marks (`TestCalibration`).

### Rights of others

- [ ] Whatever is taken over from another skill stands with its notice in the list of licences.
  Reason: nothing was taken over, so there is no notice to keep, and no licence was checked. Who
  takes something over later reads the licence first and ticks this.

### Tests

- [x] **Unit**: choice of pages for a change; the three limits; the stored mark.
  Proof: `tests/test_check_design.py` and `tests/test_check_design_kept.py`.
- [x] **Integration**: a review with a stand-in for the reader that gives a good, a bad and no
      mark.
  Proof: `tests/test_code_review_design.py`, through the real review.
- [x] **E2E**: a page with a broken layout is stopped, repaired and passes.
  Proof: `tests/e2e/test_design_e2e.py`, with pictures of a real browser.

### Open

- [ ] The commit card shows the total beside `ux`, both pictures and the worst sentence (decision
  10). Reason: the card belongs to the hub, which this work does not touch.
- [ ] The browser test of this repository takes the pictures of its own pages. Reason: the pages
  belong to the hub, which this work does not touch. Until it does, this repository names no camera,
  and the review of a change of the hub says that nobody looked at its pages.
- [ ] A reader follows ISO 9241-110. Reason: its text was not read; the marks on use rest on the
  questions of `reader.md` alone.
- [ ] Every page is found. Reason: the choice reads files with a page, a style or a script. It does
  not see a page a program writes as text, nor one below a folder such as `dist`, `build` or
  `vendor`; the skill tells the agent to say so.
