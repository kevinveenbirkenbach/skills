# 210 - Documents on Decision Cards

## User Story

As the operator, I want a decision that asks me to approve requirements to
carry those documents, rendered on its Match card and in the inbox, so
that I can inspect what I approve without opening the repository.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Carried by the request**: `decision_request` takes an optional
   `documents` list of `{path, text}`: relative `.md` paths, at most 12,
   within the hub's whole-file limit. Rejected: the hub reading the
   repository (it runs without the worktrees).
2. **Rendered with File mode**: each document shows folded under the
   options, the first one open, through the Markdown and Mermaid renderer
   of the File mode; the text stays on the hub until the decision is
   decided or expires, then it is deleted like a review's whole files.
3. **Requirement drafts as commit cards** (operator 2026-12-04): a
   requirement draft is approved through a review of only its files, whose
   card renders them; approving it is `Write it` and the commit at once, a
   rejection's comment is `Revise it`. `documents` stays for decisions that
   need a document beside their options. Rejected: a decision card first
   and a commit card after (two clicks for one word), the AskUserQuestion
   bridge guessing paths from the question (Claude only, a heuristic).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Hub"]
        A1["📎 documents on decision_request, file route, card block"] --> A2{"🧪 Unit, integration and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Hub

- [x] `decision_request` with `documents` stores them; without it nothing
      changes; an absolute, `..`, non-`.md` or non-text entry is refused.
- [x] `/api/files/decision/<id>?path=<p>&side=new` answers the rendered
      Markdown while the decision is pending and 404 once it is decided.
- [x] The Match card and the inbox row of the decision show one folded
      block per document, the first one open and rendered.

### Skill

- [x] `kvb-create-requirement` step 5 asks through a review of only the
      draft files in the Orchestrator.

### Tests

- Unit:
  - [x] `tests/test_hub_mcp.py`: `documents` is the one optional argument.
- Integration:
  - [x] `tests/test_hub_file_mode.py`: documents served rendered, refused
        when malformed, deleted once decided.
- E2E:
  - [x] `tests/e2e/test_decision_documents_e2e.py`: the Match card shows
        the document rendered with its diagram.
