# 412 - Merge cards show the resolution for pushed lines

## User Story

As the operator, I want the merge card of a line that merges another pushed and reviewed line to show only what the merge itself decided, so that big line merges such as IAM into WALL-E fit on one card and I review the merge, not the whole other line again.

## Decisions (operator-confirmed 2026-12-19; do not re-litigate)

1. **Trigger** (pick 8cc25429, report by Walle Integrator 12:48): today `staged_tree.reviewed_view()` in `orchestrator/client/staged_tree.py` gives a merge of two parents the resolution view only when every commit on the merged-in side is approved in the ledger (`~/.local/state/kvb-orchestrator-approvals/commits.json`) or is an ancestor of the default `HEAD` of an allowlisted upstream (`--upstream <url> <head>`, read by `remote_head()` with `git ls-remote <url> HEAD`). Every other merge falls back to the first-parent view. The merge of IAM fd8dcb29 into feature/walle brought 3659 files, so the card was refused at the 2 MiB cap of `diffs.valid_diff()`.
2. **Trust source: an allowlisted upstream branch**: the ancestors of a named branch head of an allowlisted upstream count as reviewed too, through `--upstream <url> <head> --upstream-branch <branch>`. The hub reads that head with `git ls-remote <url> refs/heads/<branch>` under the same safety as `remote_head()`: https only, TLS verified, no config, credential helper or prompt, refused on any failure. The branch must stand beside its URL in the upstream allowlist that `committing.listed_upstream()` reads next to the ledger. Rejected: every branch of an allowlisted upstream, because a push alone proves no review.
3. **The card names the trust**: beside the resolution view the card names the upstream, branch and head the merged-in side was reviewed through, as it names the upstream head today.
4. **Holds until the commit**: as `upstream_holds()` does today for the default head, the commit refuses when the branch head moved to a commit that does not descend from the reviewed head, and asks for a new review.
5. **Nothing else changes**: the 2 MiB cap stays, a merge without a trusted side keeps the first-parent view, and a resolution diff over the cap still goes in parts.
6. **Bind each entry to a head** (pick c5510f02, 2026-12-19): a branch entry in the allowlist is `<url> <branch> <head>`; only that head and its ancestors count as reviewed, and only while the branch still holds that head. A merged-in side that reaches past it keeps the first-parent view, and the card's notes name the first commit past it, until the operator raises the entry. URL-only entries keep counting the default `HEAD`. The commit re-checks that exact entry. Branch names follow `git check-ref-format`: no `..`, `//`, `/.`, `.lock` component, trailing `/` or `.`, leading `refs/`, or the name `HEAD`. Rejected: entries that expire, and keeping the unbound `<url> <branch>` entry as first decided.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement 412"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔐 A · Trust"]
        A1["📜 Allowlist holds branches beside each URL"] --> A2["🌐 Branch head read like the default head"]
        A2 --> A3["🧩 reviewed_view counts the branch head's ancestors"]
        A3 --> A4["⏱️ Commit refuses a moved, non-descending head"]
        A4 --> A5{"🧪 Unit and integration green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["🗂️ B · Card"]
        B1["🏷️ Card names upstream, branch and head"] --> B2{"🧪 e2e green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on a real line merge with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Trust

- [x] A merge whose merged-in side descends only from an allowlisted branch head gets the resolution view; the same merge without the branch in the allowlist keeps the first-parent view and names the first unreviewed commit (unit over a fixture repository).
- [x] The branch head is read with `ls-remote <url> refs/heads/<branch>`; no head, two heads, a non-https URL or a failed call is refused (unit with a stubbed git).
- [x] A commit after the branch head moved to a non-descending commit is refused with "request a new review"; a descending move passes (unit).

- [x] A branch counts only through exactly one `<url> <branch> <head>` entry; an unbound entry, two heads for one branch, or a side past the bound head keeps the first-parent view and the notes name the first commit past it (unit).
- [x] A commit is refused when the branch entry is removed while its URL stays, raised to another head after the review, or joined by a second head for the branch (unit).
- [x] A branch name `git check-ref-format --branch` refuses (`a..b`, `x.lock`, `x/`, `a//b`, `a/.b`, `refs/heads/x`, `HEAD`) is refused by the client and the hub (unit).
- [x] Past the bound head the notes name the oldest uncovered commit, and ask to raise the entry only for a branch gap on the merged-in side (unit).

### Card

- [x] `approval.py request` on a fixture merge that brings over 3000 files from an allowlisted branch makes a card under the cap with the resolution view (integration).
- [x] The card names the upstream, branch and head of the merged-in side (e2e) (`tests/e2e/test_match_trust_line_e2e.py` `test_chromium_names_the_upstream_branch_and_head_the_merged_in_side_was_reviewed_through_at_every_width`).
- [x] A branch named `default` never reads like the default branch on the card: a branch shows as `refs/heads/<branch>` (unit).

### Tests

- **Unit**: the allowlist format with head-bound branch entries, the branch head read and its refusals, the branch name rules, `reviewed_view()` with a branch head, the moved-head and entry re-checks at commit.
- **Integration**: `approval.py request` on a fixture line merge.
- **E2E**: Chromium on a merge card with the trust line.
