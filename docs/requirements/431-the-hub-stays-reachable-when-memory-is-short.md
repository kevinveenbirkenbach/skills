# 431 - The Hub Stays Reachable When Memory Is Short

## User Story

I want to approve a card, but the hub does not move any more. I wait an hour,
then it is gone and nobody tells me why. Now it gives way before that
happens, and if it hangs all the same, it comes back alone and says what
was wrong.

As the operator, I want the hub to answer even while the computer is short of
memory, and to recover by itself when it cannot, so that my approvals never
wait for a program that hangs.

## Decisions (operator order of 2026-12-22, message `715e3e97ec2e9b71`; do not re-litigate)

1. **No swap**: the container gets 4 GB of memory and none of it as swap,
   and 8 processors. A hub that needs more is ended in seconds instead of
   crawling for an hour.
2. **Reading aloud gives way**: one line at a time, at the lowest priority.
   While less than 1 GB is free in the container no new line is rendered,
   and a line that waited longer than 30 seconds is dropped. The page stays
   quiet about it. Lines rendered before still play.
3. **A real health check**: the container's check asks the hub a question
   over HTTP. It ends the hub, so that the restart policy starts it again,
   only when all three hold: the hub has run for at least 15 minutes, it
   gave no answer for 5 minutes, and the check has not ended it within the
   last 60 minutes. A restart empties every cache and drops all bindings,
   and the first builds after a start are slow under load, so restarting
   too early makes a slow hub slower. A sleeping computer does not count as
   silence. An answer within 10 seconds is a sign of life. A later one is
   not: nobody can work with a hub that needs longer for its smallest
   question, and waiting without a limit would never notice one that hangs.
   Docker gives the check 20 seconds, so it is never cut off between
   stopping the hub and ending it.
4. **Every silence is named**: after an unclean stop the next start writes
   one line into the stream, and each browser shows one notice, with the
   time of the last answer and the likely cause. A silent hub the check
   leaves alone gets the notice too, with the reason why it was left alone;
   the page shows it as soon as the hub answers again.
5. **Learned queue times never make anyone wait**: readers get the last
   answer while one thread fetches the new one.
6. **Hook reports stay as they are** while a report that closes nothing
   costs under 5 ms. Measured with 6,000 asks: 2.0 ms in the middle, 2.6 ms
   at most, 8 ms for the first report after a write.
7. **Waiting readers share one build**: a reader takes every build that
   began after it asked, and a hook report asks for a new build only when it
   closed a card.
8. **Agent bindings do not survive a restart**: [385](385-match-cards-never-silently-missing.md)
   decision 4 keeps session keys in memory only. Rejected: keys on disk.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2["✅ Operator order 715e3e97"]
    end
    P2 --> A1
    P2 --> B1
    subgraph A["🛠️ A · Need less"]
        A1["🔁 Waiting readers share one build"] --> A2["🔊 Reading aloud gives way"]
        A2 --> A3["⏱️ Learned times refreshed in the background"]
    end
    subgraph B["🩺 B · Recover alone"]
        B1["📦 Memory limit without swap"] --> B2["❓ Health check asks over HTTP"]
        B2 --> B3{"⏳ Five minutes without an answer?"}
        B3 -- "no" --> B2
        B3 -- "yes" --> B6{"🛡️ Runs 15 minutes and not ended within 60?"}
        B6 -- "yes" --> B4["🔄 Hub ended, Docker starts it again"]
        B6 -- "no" --> B5
        B4 --> B5["📣 One notice names the cause"]
    end
    A3 --> C1{"🧪 Unit + E2E green?"}
    B5 --> C1
    C1 -- "🔴 no: fix" --> A1
    C1 -- "🟢 yes" --> D1["🏁 Review, commit card, hand-over"]
```

## Acceptance Criteria

### Sharing builds

- [x] Twelve readers who wait while a post arrives during every build share
      builds instead of each making their own, and none gets an answer older
      than its question (unit).
- [x] A hook report rebuilds the deck only when it closed a card (unit).

### Reading aloud

- [x] The voice program runs at the lowest priority (unit).
- [x] With under 1 GB free a new line is refused and a line rendered before
      still plays; without a memory limit nothing is refused (unit).
- [x] A line that waited too long for the one before it is dropped (unit).

### Health check

- [x] A hub that takes the connection but never answers is ended, and only
      once the five minutes are over (unit, negative control).
- [x] A hub that started less than 15 minutes ago is not ended; one notice
      says so, and an older one is ended (unit, negative control).
- [x] A hub the check ended less than 60 minutes ago is not ended again; one
      notice says so, and after the hour it is ended (unit, negative
      control).
- [x] When the check cannot note that it ends the hub, it ends nothing
      (unit).
- [x] Any answer, also a refusal, counts as life and starts the five minutes
      anew (unit).
- [x] An answer after four seconds counts as life (unit, negative control).
- [x] Docker's time limit for the check is at least five seconds longer than
      the check needs (unit over `compose.yml`, negative control).
- [x] The container has a memory limit equal to its swap limit, and a
      processor limit (unit over `compose.yml`).
- [ ] In the running container Docker starts the hub again after the check
      ended it (needs Docker; to be seen at the installed hub).

### After an unclean stop

- [x] The real server, killed and started again, writes one stream line with
      time and cause; after a clean stop it writes none (unit, real
      process).
- [x] Each browser shows the notice once (E2E).

### Learned times and hook reports

- [x] Readers get the last answer while a slow refresh runs, and only one
      refresh runs at a time (unit).
- [x] A hook report that closes nothing costs under 5 ms with 6,000 asks
      (measured, decision 6).

### Tests

- Unit: `tests/test_hub_livestate.py`, `tests/test_hub_match_cache.py`,
  `tests/test_hub_speech.py`, `tests/test_hub_speech_gate.py`,
  `tests/test_hub_idle_cost.py`.
- Integration: `tests/test_hub_health.py` starts the real server three
  times.
- E2E: `tests/e2e/test_hub_stopped_e2e.py`, Chromium at 1366.
