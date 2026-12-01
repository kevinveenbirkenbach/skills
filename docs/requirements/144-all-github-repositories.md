# 144 - All GitHub Repositories

## User Story

As the operator, I want the hub to read every GitHub repository I am part
of, not only two owners, so that no issue, PR or event of mine is missed.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **All you touch by default**: the sampler reads repositories the gh user
   owns, administers or is a member of, plus every repository where the
   user authored or is involved in issues or PRs. An optional switch
   narrows it to owned and administered repositories.
2. **Hide in the funnel**: repositories and owners can be hidden through
   the funnel menu (req 142).
3. **Events in the Stream**: new and changed PRs, issues, reviews and merges
   of read repositories appear as events in the Stream.
4. **Act where GitHub lets you**: actions (approve, merge, comment, labels)
   are allowed on every sampled repository, still passkey-signed per
   action; GitHub refuses what the user's role does not permit.
5. **Rate budget kept**: the existing share of the GitHub rate limit stays
   the cap; long repository lists are split across searches.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🐙 A · Scope"]
        A1["🔎 Membership pass plus involves searches"] --> A2["🧩 Switch, hide, Stream events, action scope"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Scope

- [x] With default settings, a PR the user opened in a repository of a
      third owner appears in the hub.
- [x] A repository the user is a member of, without own issues or PRs,
      is read.
- [x] The switch "owned and administered only" drops both.
- [ ] Hiding an owner in the funnel removes its items from every view.

### Stream and actions

- [x] A newly sampled review, merge or issue shows as a Stream event.
- [ ] An action on a sampled third-party repository is sent; GitHub's
      refusal shows on the card.

### Tests

- Unit:
  - [x] Query building for both modes, list splitting under the length
        limit, the action scope check, negative control with the owner
        filter forced.
- Integration:
  - [x] Stubbed gh: sampled items from three owners reach the hub and the
        Stream.
- E2E:
  - [ ] The funnel hides an owner; Stream shows seeded GitHub events.
