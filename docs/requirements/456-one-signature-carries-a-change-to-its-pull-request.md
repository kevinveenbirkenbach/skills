# 456 - One Signature Carries a Change to Its Pull Request

## User Story

A change needs two clicks today: the commit card, and some time later the row
that uploads it. Between them lie minutes or hours in which nothing happens.

As the operator, I want to sign the commit and its pull request together, so
that a change I have read reaches GitHub without a second question.

## Decisions (order of the operator through EOC, 2026-12-23; do not re-litigate)

1. **The checks stay the same**, only the click is saved.
2. **Main, a merge, a tag and a release stay outside**
   ([450](450-one-list-says-what-a-cloud-agent-may-do.md), decision 6).

## Decisions of the agent (not confirmed)

1. **One card, two texts**: the commit message and the text of the pull request,
   below them the repository, the branch and the base.
2. **The signature covers exactly these**: tree, parent, message, repository,
   branch, base, text of the pull request. Another tree or another branch needs
   a new signature. It builds on the row of
   [173](173-approval-row-handover.md).
3. **The upload starts by itself** when the commit is made, its review stamp
   covers it and the quality check is green. Anything else stops it, and the
   card says what is missing.
4. **Only a branch that is not protected**, never with force, never a branch of
   someone else. The hub reads the protection from GitHub, not from a list.
5. **It ends after two hours**, like every approval. What is not uploaded by then
   needs the row as today.
6. **It is a choice on the card**: "commit" stays there beside "commit and
   upload".
7. **Security 2.0 reads the signature before it is built.**

## Approach

```mermaid
flowchart TD
    A1["🃏 Card: commit and pull request"] --> A2{"🔑 What is signed?"}
    A2 -- "commit" --> A3["💾 Commit, as today"]
    A2 -- "commit and upload" --> B1["💾 Commit"]
    B1 --> B2{"🧪 Review stamp and quality green?"}
    B2 -- "no" --> B3["⛔ Stops, says what is missing"]
    B2 -- "yes" --> B4{"🔒 Branch free, unmoved?"}
    B4 -- "no" --> B3
    B4 -- "yes" --> B5["🚀 Upload and pull request"]
```

## Acceptance Criteria

- [ ] One signature leads to a commit, a branch on GitHub and a pull request with
      exactly the texts of the card.
- [ ] A changed tree, message, branch, base or text after the signature uploads
      nothing.
- [ ] A missing stamp or a red quality check uploads nothing and shows on the
      card.
- [ ] A protected branch and a branch that moved are refused.
- [ ] After two hours nothing is uploaded any more.
- [ ] "Commit" alone works as before.

### Tests

- Unit: the signed fields one by one, each with a changed value as negative
  control; the time limit.
- Integration: a local bare repository: upload, moved branch, protected branch.
- E2E: the card with both choices; screenshots at 1920 and 390.
