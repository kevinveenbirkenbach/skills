# 443 - Large changes are reviewed in parts

## User Story

An agent joins eight finished pieces of work into one pull request, so that the operator clicks once and not fourteen times, and then the review tool says: too many files. The only way out is a waiver, a click that means "let it through unread". Now the tool reads a large change in parts of at most 50 files, one after another, and answers for the whole change, so nobody waives a review that could have been done.

## Decisions (Skills and Security 2.0, 2026-12-23)

1. **Only the security scan gets parts**: its time and memory grow with the number of files. `principles` compares the change with the whole tree anyway, `quality`, `waivers` and `catalogs` judge the change as a whole; parts would hide a finding between two files or repeat the same work.
2. **Files are dealt out in turn** (`review_run.parts()`), so every part mixes the kinds of files the change mixes. Slices of the sorted list were rejected: one of them can hold only documents, which the scanner never reads and answers with an error.
3. **One answer for the whole change**: a lens is recorded once its last part ended. A finding two parts report counts once. A part without an answer is named in the verdict, the findings of the others stay, and the next run repeats the lens; the scanner's own cache answers for the parts that were done.
4. **The memory caps stay** (requirement 417): a part or a lens stopped at its cap gets no record, so the verdict stays pending. The size limit of 2026-12-01 protected the host before the queue hold and the caps did.
5. **An accept counts only for the change it touches**: the key of the security lens holds the accepted findings on the changed paths, not both lists as a whole. A row that names no path counts for every change.
6. **A lens that broke off is no answer** (Main 2.0's finding, 2026-12-24): until then a scan without its program on `PATH` was listed as skipped and the verdict still said clean. Now such a lens is named and unreviewed, the run ends with exit 1 and nothing is stamped clean. A change without any file the scanner reads is only named. A file over the scanner's own limits stays without an answer; it is split, or the operator waives it.
7. **A branch built again on a newer default** starts its push at that default, not at the old common commit, so the review does not read what others already merged. A merge base others pushed past stays.

## Acceptance Criteria

### Parts

- [x] The parts of a change of 122 files hold every changed file once, and none holds more than `PART_FILES` (unit, `test_code_review_parts.py`).
- [x] Every other lens sees the whole change once (unit).
- [x] The findings of all parts are the result of the whole change, and the lens counts as done (unit).
- [x] A part without an answer is named, keeps the other findings and is repeated by the next run (unit).
- [x] A capped part leaves the lens unreviewed and the verdict pending (unit).
- [x] A change of 122 files is reviewed and stamped clean without a waiver (unit).
- [x] A change of up to `PART_FILES` files, and one of 186 generated catalogs, is scanned once (unit, negative controls).

### A lens without an answer

- [x] A lens that broke off is named, leaves the verdict pending and ends the run with exit 1 (unit, `test_code_review_parts.py`).
- [x] A change, or a part of one, without a file the scanner reads is named and holds nothing up; beside a part that broke off the verdict stays pending (unit, `test_code_review_parts.py`, `test_security.py`).

### Keys and range

- [x] An accept on a changed path voids the security result, one on another path and the kept copy catching up do not, and a row without a path voids every one (unit, `test_code_review_accept_key.py`).
- [x] A branch built again on a newer default starts at that default, with and without an upstream (unit, `test_code_review.py`).
- [x] An upstream others pushed to meanwhile still starts at the merge base (unit, negative control).

### Tests

- **Unit**: `tests/test_code_review_parts.py`, `tests/test_code_review_accept_key.py`, `tests/test_code_review.py` (`TestPushBase`), `tests/test_code_review_catalogs.py`.
- **Integration**: n/a: the scan and the queue are requirements 064 and 257.
- **E2E**: n/a: no page shows the parts.
