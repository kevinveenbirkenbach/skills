# 428 - Reviews Book What They Take

## User Story

Two reviews wait for an hour and a half although more than half of the
memory is free. Each needs 22 GB at most, but the queue sets 44 GB aside for
it, because a busy processor had kept its memory reserve high. After this
change memory is learned from memory alone, so a review starts as soon as its
real share fits, and one that cannot start holds nobody else back.

As the operator, I want a review to wait only for memory it really takes, so
that I neither lower a limit by hand nor find forty jobs behind one.

## Decisions (order of message `715e3e97ec2e9b71` through the coordinator, 2026-12-22; do not re-litigate)

1. **Memory learns from memory, processor from processor**: a signature
   keeps one margin per resource. This replaces the largest of both ratios in
   decision 4 of requirement 417. Evidence: a run that took 28 % of its booked
   memory left the margin at 2.0, because it had met its processor share, so
   review-28857 booked 65.5 % where its runs took 33 %.
2. **Never above the hold's own limit**: hold ends a review at `--max-gb`, so
   no margin books more than that. Other kinds keep what they learned, since
   Docker may hold memory for them that the limit never sees.
3. **The floor stays at 20 %**: only the booking becomes true. Rejected: a
   lower floor, and a smaller margin for every kind.
4. **A head the floor holds**: it keeps its slot from a later review and its
   memory from a long job, and lets short jobs pass. When the floor would
   hold it even after every running job has ended, it reserves nothing, an
   urgent one neither, and the next job that could start takes its place at
   the head, as behind a job whose disk need can never fit. A reading that
   moves around the floor by up to 3 % costs it no place. A running job gives
   back what it holds, not what it booked. Evidence: on 2026-12-22 forty jobs
   stood still behind one review with 34 GB free. Rejected: everyone waits.
5. **Quality uses the cores the queue gave**: without a limit it starts one
   scanner per core of the host and took 24 GB on a job's four cores, with
   `--threads 4` it took 6 GB. Commit checks and reviews pass that number.
6. **The scan learns apart**: a review with the quality lens takes several
   times the memory of one without, so its subkind ends in `-quality`
   (requirement 417, decision 5).
7. **Disk that others booked is no shortage**: a job that waits only for
   space running jobs give back says so and asks nobody to clean up.
   Evidence: a job that needed 2 GB asked for a cleanup with 30 GB reachable.
8. **A run the floor stopped teaches nothing**: it ended before its peak, so
   its number would book the next review too small.
9. **Free memory is given once**: what a job that just started has booked and
   not taken yet counts as gone, so two reviews never start on the same free
   memory. Smaller bookings would otherwise make that likelier.
10. **A new command starts at 12 GB, and the operator's limit binds it too**
    (card `409ecb3038411762`): a review of a worktree with fewer than five
    runs booked a fixed 20 GB, 32 % of this host, and the limit of 20 % never
    reached that value, so it waited for 52 % free memory. Since decision 5 a
    review took 2 to 6 GB.
11. **A job that waits for a slot of its own kind holds back only its kind**:
    it keeps its rank and reserves nothing until a slot is free, as one that
    waits in line does (requirement 288); the next job that could start
    reserves in its place. Evidence: at 23:17 UTC every job stood still behind
    one review that waited for one of two review slots, with 34 GB free.
    Rejected: a reserve for the time until the slot is free, which leaves
    memory idle that nobody can use yet. The price: a long job may start just
    before the slot is free, and the job then waits for memory until running
    ones end; from there on decision 4 protects it. A job the operator starts
    at once skips the slots and keeps its reserve.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📊 Measure what 21,000 runs took and booked"] --> P2{"🔎 Cause proven?"}
        P2 -- "🔁 no: measure again" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧠 A · Booking"]
        A1["⚖️ One margin per resource"] --> A2["🧢 Cap at --max-gb"]
        A2 --> A3["🧵 Quality with the given cores"]
        A3 --> A4["🚪 Floor-held head lets others pass"]
        A4 --> A5{"🧪 Tests green, old rule red?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["🚚 B · Live"]
        B1["🔍 Independent review"] --> B2["🖊️ Commit card, install card"]
        B2 --> B3{"⏱️ Reviews start with 55 % free?"}
        B3 -- "🔴 no: fix" --> A1
    end
    B3 -- "🟢 yes" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Booking

- [x] A run that meets its processor share and takes a quarter of its booked
      memory lowers the memory margin and leaves the processor margin alone.
- [x] The runs of review-28857 book 33 % and start with 58 % available.
- [x] A review with `--max-gb` never books more than that, learned or not; a
      deploy with it books what it learned.
- [x] A run the floor stopped changes no booking, one its own limit ended
      does.
- [x] A limit of 20 % for the kind also binds the start value of a review
      nobody ran yet.
- [x] The wait reason names both numbers: `review RAM floor 20 %: books 33 %
      of 50 % available`.

### Line

- [x] Behind a review the floor holds, a later review and a test of two hours
      wait, and a short test starts.
- [x] A review that no ending job can help reserves nothing, and the queue
      drains for the next job that could start; with `--hotfix` it holds
      nobody back either.
- [x] A reading 1 % under the floor costs the waiting review no place, one
      5 % under it does.
- [x] A running job that booked 12 % and holds 1 % gives back 1 %; once it
      grew it tells its new share, and with work handed to Docker its
      booking counts.
- [x] Of two reviews that book 12 % each, one starts with 40 % available.
- [x] Behind a review that waits for a review slot a test of two hours starts,
      also behind an urgent one and one the load guard holds; once a slot is
      free the review starts before the jobs behind it.
- [x] A job that waits for disk running jobs booked starts no cleanup and
      sends no notice; one the floor holds still does.

### Quality

- [x] Inside a hold `quality check` gets `--threads` with the job's cores,
      outside none, in the commit check and in the review lens.
- [x] A review with the quality lens learns under `review/<size>-quality`.

### Live

- [ ] After the install no waiting review names a booking above what its
      last five runs took.
- [ ] The row `ram_cap_percent.review 36` that bridged the fault is gone.

### Tests

- Unit:
  - [x] `tests/kvb_org_queue/test_review_starvation.py` with the measured
        runs; negative control: one margin over both resources books 66 % and
        the review waits.
  - [x] `tests/kvb_org_queue/test_trace_escalation.py`,
        `tests/test_quality_check.py`, `tests/test_code_review.py`.
- Integration:
  - [x] `tests/test_code_review_hold.py`: the real queue grants the hold of
        both subkinds.
- E2E:
  - n/a: no page changes; the live criteria above are read from
    `queue.py list`.
