# 311 - Belts

## User Story

As the operator, I want every human and every agent to carry a belt that
reflects its experience compared with everyone else active, so that I see
at a glance who has proven itself, and I can set a belt myself whenever I
know better than the numbers.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Nine belts**: White, Yellow, Orange, Purple, Blue, Green, Brown, Red,
   Black, in that order. It keeps the order of the belts page
   (hub.infinito.nexus, "educational journey for developers") and adds Red
   before Black. Rejected: the operator's first nine-belt list order, the
   page's eight belts.
2. **Relative basis**: the belt follows the experience score's percentile
   among all active members of its pool. Rejected: absolute thresholds
   (such as the page's Black at 42 merged PRs, since one active
   contributor already has 51), age only.
3. **Two pools**: humans are ranked among humans, agents among agents.
   Rejected: one shared pool, since the scores use different units.
4. **Active member**: a principal with an event in the last 30 days: a
   commit, a PR, a review, a task or a radio message. Rejected: live
   sessions only.
5. **Human score**: PRs merged into foreign repositories × 3 + reviews in
   foreign repositories × 2 + merges into own repositories × 0.5 + active
   months × 1, from public GitHub across ALL repositories, never from core
   only. A repository is own when its owner is the login. The merged-PR
   probe is `search/issues?q=author:<login>+type:pr+is:merged` (no
   `repo:` or `org:` qualifier). Reviews: verdicts only, not on own PRs
   (operator pick 2026-12-09).
6. **Agent score**: the agent's own commits, found by their co-author
   trailer; its done tasks in the RASCI register; its lifetime (born to
   died or now, `lifetimes.py:38-49`). GitHub confirms: count only commits
   GitHub reports on a repository's default branch; local refs earn
   nothing. A repository whose GitHub answer is missing or failed is
   unknown, never zero by silence: the belt shows what it knew last and
   says so (operator pick 2026-12-09).
7. **Deterministic**: the hub recomputes once a day and caches the result
   with its timestamp; the same inputs always give the same belts.
8. **Local override always wins**: `~/.config/kvb-orchestrator/belts.yml`,
   keyed `github:<login>` or the agent name, plus a passkey-signed belt
   field in the principal sheet (`page-principals.js` `principalSheet()`).
   The UI marks every overridden belt.
9. **Shown as ring 3**: the belt is the outermost avatar ring of 310.
10. **Bands**: spread over the whole range (operator pick 2026-12-09): in a
    pool of 2 or more the lowest is White, the highest Black, the rest
    evenly between (rank × 8 / (members − 1), rounded); a pool of one is
    White. A member's rank is the count of members scoring lower, so a tie
    shares the lower rank and the belt.
11. **Agent weights** (proposal, operator may revise): commits × 1 + done
    tasks × 3 + lifetime months × 1.
12. **Active months of a human** (proposal, operator may revise): the
    distinct calendar months with a merged PR or a review.
13. **Signed field over file** (proposal, operator may revise): when both
    `belts.yml` and the signed field name a belt, the signed field wins,
    since it carries the passkey.
14. **Anonymous search** (proposal, operator may revise): the daily GitHub
    search runs anonymously (10 requests per minute), paced over the day.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧮 A · Scores"]
        A1["🐙 Human score from public GitHub, all repos"] --> A2["🤖 Agent score: trailer commits, done tasks, lifetime"]
        A2 --> A3["📊 Percentile per pool, belt per band"]
        A3 --> A4{"🧪 Unit tests with fixtures green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on the belt table of today's members?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🗓️ B · Daily cache and overrides"]
        B1["💾 belts.json with computed_at"] --> B2["📝 belts.yml override"]
        B2 --> B3["🔑 Signed belt field in the principal sheet"]
        B3 --> B4{"🧪 Unit + integration green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots of the sheet?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🥋 C · Belt ring"]
        C1["💍 Ring 3 of 310 from the belt"] --> C2["✏️ Override mark in tooltip and sheet"]
        C2 --> C3{"🧪 E2E + 306 check green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Belts

- [ ] The belt list in code holds exactly the nine names of decision 1 in
      that order (unit test).
- [ ] A fixture of nine members with distinct scores in one pool gives
      each of them a different belt, lowest White, highest Black.
- [x] A human and an agent with the same raw score are ranked in separate
      pools (unit test with two pools).
- [ ] A principal whose last event is 31 days old is not active and gets
      no computed belt; one at 29 days is active.

### Scores

- [ ] Human fixture of the real contributor (11 foreign merged PRs, 40 own
      merged PRs, R foreign reviews, M active months) scores
      `33 + 20 + 2R + M`.
- [x] The built GitHub query string holds `author:<login>`,
      `type:pr` and `is:merged` and no `repo:` or `org:` qualifier.
- [x] A merged PR in a repository owned by the login counts × 0.5; one
      owned by anyone else × 3.
- [ ] An agent fixture with three commits carrying its co-author trailer
      and one without counts three commits.
- [x] Bots (`humans.py` `BOTS`) get no belt.

### Cache and determinism

- [x] `belts.json` holds `computed_at` and one entry per principal; a
      second run within 24 h (fake clock) makes no network request.
- [x] Two runs over the same fixture write byte-identical `belts.json`.

### Overrides

- [x] `belts.yml` with `github:alice: Black` shows Alice as Black whatever
      her score; an unknown belt name is refused with a reason.
- [x] The principal sheet's belt field saves only with a passkey
      signature; an unsigned post is refused (HTTP 403).
- [x] An overridden belt's tooltip ends in `(override)` and the principal
      sheet shows the override icon.

### Tests

- Unit: belt order, band mapping, two pools, the 30-day activity window,
  human score with the contributor fixture, own versus foreign
  repositories, agent score from trailers, tasks and lifetime, bots
  excluded, cache reuse within 24 h, byte-identical output, `belts.yml`
  parsing and refusal; each with a negative control (`repo:` qualifier
  added fails, override ignored fails, one shared pool fails).
- Integration: the daily job over a recorded GitHub search fixture writes
  `belts.json`; the hub's state carries `belt` per principal; a signed
  override from the principal sheet reaches the store and beats the score.
- E2E: `tests/e2e/test_belts_e2e.py` (CDP/BiDi driver, `make e2e`): an
  agent, a human and the operator show the ring 3 colour of their belt;
  setting an override in the principal sheet asks the passkey once and
  changes the ring after the signature; the tooltip names the belt and
  `(override)`.
