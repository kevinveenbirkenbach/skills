# 241 - Why a file is folded

## User Story

As the operator, I want every folded or closed file in a diff or in File
mode to tell me why it is closed, with the audit history one click away, so
that I never wonder whether a file was hidden from me.

## Decisions (operator-confirmed 2026-12-05; do not re-litigate)

1. **Audit emoji and reason tooltip** (card 5c7da1149bbd8997): a file folded
   because the operator saw or signed it carries 🧾; a click opens that
   file's audit rows (who saw, signed or folded it, when, with the digest).
   Every other reason carries ℹ️ with a plain-words tooltip, one fixed text
   per reason: checkout state, binary or opaque, external (LFS, filter,
   working-tree encoding), over the size limit, submodule, hidden by a rule,
   unshown. Rejected: a reason line under every closed file (longer lists),
   tooltips only without audit history.
2. **One reason list**: the reasons and their texts live in one place that
   the diff, File mode, Match and inbox cards read. Rejected: per-page
   texts.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧾 A · Reasons and audit"]
        A1["🗂️ Reason list, fold reason per file, audit rows per file digest"] --> A2["🖥️ 🧾 and ℹ️ on diff, File mode, Match, inbox"]
        A2 --> A3{"🧪 Unit, integration and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Hub

- [x] Every folded or closed file row carries exactly one marker: 🧾 for a
      seen or signed fold, ℹ️ for every other reason.
- [x] A click on 🧾 lists that file's audit rows newest first, each with
      actor, time, action and digest (`/api/audit/file`, `page-diff.js`
      openFileAudit).
- [x] Each ℹ️ tooltip text comes from the one reason list; a file closed
      for a reason missing from the list fails the unit test
      (`templates/fold-reasons.json`, `foldreasons.py`, `foldreasons.js`).
- [x] The diff, File mode, Match and inbox cards show the same marker for
      the same file.

### Tests

- Unit:
  - [x] `tests/test_hub_fold_reasons.py`: every reason the server can emit
        has a text; seen and signed map to 🧾.
- Integration:
  - [x] `tests/test_hub_fold_reasons.py`: audit rows per file digest
        returned for a seen file, none for an unseen one.
- E2E:
  - [x] `tests/e2e/test_fold_reasons_e2e.py`: a binary file shows ℹ️ with
        its tooltip; a seen file shows 🧾 and opens its audit rows.
