# 460 - A Review Reads Only What the Change Needs

## User Story

A data file of 1 MB stood in every brief of a review. A README of eight lines
was read against all rules. An accepted finding in one repository made finished
reviews of other repositories old, and approved cards failed after the click.

As the operator, I want a review to read what the change needs and a verdict to
last as long as its lines, so that reviews are cheap and do not expire for
nothing.

## Decisions (order of the operator through EOC, 2026-12-23; do not re-litigate)

1. **No finding is lost, and a changed line is judged anew.**
2. **A new rule still makes everything due.**

## Decisions of the agent (not confirmed)

1. **Large files are named, not quoted**: above 200 KB, and data or generated
   files above 50 KB, the brief holds path, size, checksum and the first lines.
   The reader opens what it needs. The scanners still read every byte.
   The checksum is the id git gives the content, so the reader opens it by that.
2. **Only rules that can apply**: each rule file says for which kinds of files it
   is. One without that line applies to all, so a forgotten line reads too much
   and never too little. The line reads `Applies to: programs, tests`.
3. **A verdict belongs to the changed parts** and the lines around them, by their
   content. When another part of the file changes, the verdict stays. When the
   file around it moves, it is found again by content.
4. **Raw findings are kept, the accept list is applied when the verdict is
   read.** So an accept opens no review again and closes no new one. Since
   2026-12-23 an accept already touches only reviews of the same path; this is
   the second half.
5. **An accept counts for repository, rule and content of the line.** The same
   line in another repository is judged there. An older row counts for the
   repository of the folder it names, a row without a folder for none.
6. Parts of large changes stay as in
   [443](443-large-changes-are-reviewed-in-parts.md), the memory as in
   [178](178-shared-review-memory-levels.md).

## Approach

```mermaid
flowchart TD
    A1["🧾 Change"] --> A2["✂️ Changed parts by content"]
    A2 --> A3{"🧠 Verdict for this part?"}
    A3 -- "yes" --> A6["♻️ Reused"]
    A3 -- "no" --> A4["📚 Rules for this kind of file, large files by path"]
    A4 --> A5["🔎 Lenses, raw findings kept"]
    A5 --> B1["✅ Accept list applied when read"]
    A6 --> B1
```

## Acceptance Criteria

- [x] A brief with a data file of 1 MB is smaller than 20 KB and names the file.
  (`tests/test_review_brief.py`)
- [x] A change to a README reads no rule that is only for programs.
  (`tests/test_review_brief.py`)
- [x] A change in the last function of a file keeps the verdict on the first.
  (`tests/test_review_reuse.py`)
- [x] An accept in one repository leaves every stamp of the others valid.
  (`tests/test_code_review_accepts.py`)
- [x] An accepted line that changes is judged again.
  (`tests/test_code_review_accepts.py`)
- [x] A new or changed rule file makes the parts it applies to due.
  (`tests/test_review_reuse.py`)
- [ ] The raw findings of a run can be read after an accept. `review.py
  findings` prints them, but an accept on a changed path still makes the
  security lens due, so they show again only after its next run.

### Tests

- Unit: size rule, choice of rules, parts by content, accept by repository, rule
  and line; negative controls: a changed line with an old verdict fails.
- Integration: two repositories with one accept between two reviews.
- E2E: n/a: no page changes.
