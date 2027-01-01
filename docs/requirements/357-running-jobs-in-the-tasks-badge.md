# 357 - Running Jobs in the Tasks Badge

## User Story

As the operator, I want the Tasks icon to show, beside the number of cards
waiting for me, the number of running queue jobs, so that I see at a glance
how busy the host is.

## Decisions (operator-confirmed 2026-12-14; do not re-litigate)

1. **Split pill** (card b9881ef3): one badge with two halves, the blue card
   count left and the green running count with ▶ right. Rejected: two
   badges, a progress ring around the icon.
2. **Tooltip**: "5 cards wait on you · 5 queue jobs running, 19 waiting".
3. **Click targets**: the card half opens Match, the running half opens
   Tasks › Queue.
4. **Zero hides**: a half whose count is 0 hides; both 0 hide the badge.
5. **Source**: the queue state the hub already holds; no new probe.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Implementation"]
        A1["💊 Split pill, tooltip, targets"] --> A2{"🧪 Unit, integration, E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Badge

- [x] With 5 waiting cards and 5 running jobs, the Tasks icon shows one
      pill "5 │ ▶5", blue left and green right
      (`tests/e2e/test_tasks_pill_e2e.py`
      `test_five_cards_and_five_running_jobs_show_one_split_pill_whose_halves_open_match_and_the_queue`).
- [x] With 0 running jobs only the blue half shows; with 0 cards only the
      green half; with both 0 no badge.
- [x] The tooltip names the cards, the running and the waiting jobs.
- [x] A click on the green half opens Tasks › Queue, on the blue half
      Match.

### Tests

- Unit:
  - [x] The pill's halves for (5, 5), (5, 0), (0, 5) and (0, 0).
- Integration:
  - [x] The running count the page receives equals the queue's jobs in the
        running state.
- E2E:
  - [x] A 5/5 fixture: the pill, the tooltip and both click targets.
