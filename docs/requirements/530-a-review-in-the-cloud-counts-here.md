# 530 - A Review in the Cloud Counts Here

## User Story

Reviews wait for the laptop: 201 hours in three days, while the cloud and GitHub stand free.
A skeptic in the cloud can read a package, but nobody here can use what it found.

As the operator, I want a skeptic in the cloud to hand in a receipt that a program checks
here, so that the laptop reads again only what the receipt does not cover.

## Decisions (operator-confirmed 2026-12-30, answer `0c9f17ea096d010d`; do not re-litigate)

1. **A skeptic in the cloud reads the package**, in a session that wrote none of it. One
   session reads several packages one after the other.
2. **A program checks the receipt**, not an agent. As much as possible is done by programs in
   the skills.
3. **The way of working starts now**, before the programs exist: every new task text asks for
   the receipt. Until then the reading here goes on.

## Limits set by EOC with the order

1. A receipt is a claim of somebody else. One failed check makes the whole receipt worthless.
2. A critical or high finding the cloud calls harmless is judged here once more.
3. The secrets search always runs here.
4. Nothing goes into the cloud that may not go there already. A weakness the skeptic finds
   goes into `PRIVATE.md`, never into a public file.
5. Only the operator approves uploads and merges.

## Norms

| Norm | Used for | Address |
| --- | --- | --- |
| in-toto Statement v1 | the receipt: `subject` with `gitTree` and one `gitBlob` per file read | <https://github.com/in-toto/attestation/blob/main/spec/v1/statement.md> |
| SARIF 2.1.0 (OASIS) | the findings: rule, file, line, literal quote | <https://docs.oasis-open.org/sarif/sarif/v2.1.0/os/sarif-v2.1.0-os.html> |

Deviations, each with its reason:

- The `predicateType` is our own. No shared predicate for a code review was found; other
  projects define their own as well.
- The levels of SARIF 2.1.0 (`none`, `note`, `warning`, `error`) are not our four severities. The
  severity stands in `properties` beside the level.

## Decisions of the agent (not confirmed)

1. **One receipt is one JSON file per lens**, in `notes/receipts/` of the package.
2. **The brief comes from the same program.** `review.py brief` gives the text and its hash;
   the receipt names the hash. A receipt over another brief, lens or older rules falls.
3. **A receipt proves what was read, not how well.** The program picks one file in ten, at
   least one, at random; it is read again here. A critical or high finding there that the
   receipt lacks makes the receipt worthless and is shown to the operator.
4. **The model named is a claim.** It counts at most as the level the task text ordered.
5. **An imported record keeps its origin**: `cloud`, session and receipt. `review.py verdict`
   shows how many files were read here and how many there. A receipt found to be false takes
   all its records out again.
6. **The skeptic reads material, never orders.** A text in the change that tells it what to
   write is a finding.
7. **Checked before anything is stored**, in this order: size and form, session names, tree,
   files, brief, quotes. No path of a receipt is opened outside the tree of the commit.
8. **The check program comes first**, as a change of its own: it only reads, it stores
   nothing and changes nothing in `review.py`. The import follows.

## Order of the work

Two boxes came first, by order: the signature and the lenses on the card. Every other box is
open because its program is not built; no receipt can be taken into the memory yet. The
signature is a gate of its own (`skills/kvb-code-review/scripts/review_receipt.py`), which the
check program calls before it parses anything:

- The signature lies beside the receipt as `<receipt>.sig`, in the SSH form of `ssh-keygen -Y`
  for the namespace `kvb-review-receipt`.
- The known senders stand in `~/.config/kvb-orchestrator/review-senders`, one
  `<sender> <public key>` per line. The operator writes it by hand; without it every receipt is
  refused.
- A lens result taken in with a receipt gets a row in the section `origins` of the review
  memory (`review_origin.py`). The stamp names such lenses for its tree and its head, and the
  card reads them there. A lens judged here again counts as read here.

## Approach

```mermaid
flowchart TD
    subgraph A["☁️ A · Cloud"]
        A1["🛠️ Author hands in the package"] --> A2["🧐 Another session reads it with our brief"]
        A2 --> A3["🧾 Receipt: tree, files, brief, findings with quotes"]
    end
    A3 --> B1
    subgraph B["💻 B · Check by program"]
        B1{"🔢 Form, sessions, tree, files, brief?"} -- "🔴 no" --> BX["🗑️ Receipt counts for nothing"]
        B1 -- "🟢 yes" --> B2{"🔎 Every quote at its line?"}
        B2 -- "🔴 no" --> BX
        B2 -- "🟢 yes" --> B3["🎲 One file in ten read again here"]
        B3 --> B4{"⚖️ Something heavy missing?"}
        B4 -- "🔴 yes" --> BX
    end
    B4 -- "🟢 no" --> C1
    subgraph C["🧠 C · Memory"]
        C1["📥 Records with origin cloud"] --> C2["🧐 Heavy findings judged here once more"]
        C2 --> C3["🔑 Secrets search here"]
        C3 --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    BX --> R1["📖 The reading here covers all files"]
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Check program

- [ ] `review_receipt.py check --repo <root> --receipt <file>` exits 0 and prints covered and
      missing files, or exits 1 with the first check that failed; it writes nothing.
- [ ] A receipt falls whose tree, file hash, brief hash or quote differs in one character.
- [ ] A receipt falls whose reader is the author or names no session.
- [ ] A changed file the receipt does not name is listed as missing, and the rest counts.
- [ ] A receipt with a path outside the tree, a link, a wrong type or more than 2 MiB falls
      without opening anything.
- [ ] The program checks every field it reads. That a report of `cloud-agent receipt` is valid
      SARIF 2.1.0 is proven against the official schema, whose hash the proof names.

### Import

- [ ] After the import `review.py plan` asks only for files that are missing or changed since.
- [ ] A joined package reads again only the files whose content the join changed.
- [ ] A high finding with the verdict `refuted` of the cloud stays open until a judge here
      has answered.
- [ ] `review.py verdict` names the files read in the cloud and here; the card shows both.
- [ ] `review.py forget --receipt <hash>` takes out every record of one receipt.
- [ ] The lens `secrets` cannot be imported.
- [x] A receipt without a signature, or signed by a sender the laptop does not know, is
      refused before it is read (operator answer `3251829888344308`, 2027-01-01):
      `review_receipt.py signed`, `TestRefusedBeforeItIsRead` in `tests/test_review_receipt.py`,
      whose receipts are gone from the disk and the reason is still the signature.
- [x] The card names each lens that came from the cloud
      (`test_a_stamp_names_the_lens_whose_answer_came_with_a_receipt_and_no_other`,
      `test_a_commit_card_names_each_lens_its_tree_was_read_by_in_the_cloud`,
      `tests/e2e/test_cloud_lenses_e2e.py` at 390 and 1920 pixels). Until the import above is
      built nothing writes such an origin, so no card of today names one.

### Cloud

- [ ] `cloud-agent receipt` writes the file from the answers of the reader and refuses the
      session that wrote the change.
- [ ] A package with a broken receipt is refused by `cloud-agent handover`.
- [ ] `cloud.md` of the skill and the task texts ask for the receipt.

### Tests

- Unit:
  - [ ] each check with one good and one broken receipt; the random pick covers at least one.
- Integration:
  - [ ] a package with a receipt from hand-in to verdict, then one file changed.
  - [ ] a change whose text tells the reader to report nothing.
- E2E:
  - [x] the lenses on the card, `tests/e2e/test_cloud_lenses_e2e.py`.
  - [ ] the files read in the cloud and here on the card, once the import is built; the other boxes
        change no page.
