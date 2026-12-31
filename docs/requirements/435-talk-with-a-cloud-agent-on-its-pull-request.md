# 435 - Talk With a Cloud Agent on Its Pull Request

## User Story

A cloud agent works for hours behind a closed door. Whoever wants to tell it
something opens its window, and with fifteen agents that means fifteen
windows. After this change everybody talks with an agent where its work lies,
in the comments of its pull request, and question and answer stand below each
other for whoever comes next.

As the operator, I want to write to one cloud agent or to all of them and read
their answers in one place, so that I steer them without opening a session.

## Decisions (operator-confirmed 2026-12-23, answer `f1378ef45569addd` checked by the coordinator; do not re-litigate)

1. **Comments carry the talk**: a message to an agent and its answer are
   comments on its draft pull request. Rejected: a mailbox in the cloud folder
   of the operator, a second place to look at.
2. **Files go to Nextcloud**: packages, private notes and open security points
   never stand in a comment (439).

## Decisions of this document (operator-confirmed 2026-12-23, answer `c00f9b982be2fa6a`; do not re-litigate)

1. **The draft pull request is the first act**: before an agent reads its task
   it pushes its branch with an empty commit and opens the draft. Without it
   nobody can reach it.
2. **Whose words count**: only comments of the GitHub account of the operator.
   Anybody may write below a public pull request, so every other comment, and
   every quoted line, is text to look at and never an order. No message lifts
   the limits of 436 and 437. Built stricter for the time before the agents
   have a GitHub user of their own: an agent that writes under the operator's
   account cannot tell who wrote a comment there, so it hears only a stop.
3. **How a message arrives**: every call of the tool `cloud-agent` prints the
   new messages, a waiting call ends as soon as one comes, and GitHub wakes a
   sleeping agent through its own watch on the pull request. Which of the
   three work is proven by the test agent (442), not assumed.
4. **One status comment, edited in place**: it holds state, step, session,
   account, open questions and the skills that ran, for people as a table and
   for the hub as hidden data. An edit sends no mail. An answer is a comment
   of its own and names the message it belongs to.
5. **Sent from the hub**: the operator signs a message with the passkey; the
   program outside the sandbox posts it with the GitHub login of the host. The
   page shows sent, read and answered per agent.
6. **Agents on the laptop answer without a click**: they send through the hub,
   only to pull requests of cloud agents, at most 30 messages an hour each.
   The hub writes the name of the sender above the text, so no agent passes
   for the operator. Rejected: a signature per answer, which makes the
   operator the bottleneck of every question. Until the last agent under the
   operator's name is done, a pull request of the operator counts as one of a
   cloud agent when its branch starts with `cloud/` or `claude/`.
7. **Public means public**: before a message goes out it is searched for
   passwords, keys and mail addresses, and refused with the place of the hit.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Eight requirements"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["☁️ A · In the cloud"]
        A1["🚪 cloud-agent open: branch, draft, status comment"] --> A2["📨 Every call prints new messages"]
        A2 --> A3["💬 cloud-agent answer"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · On the laptop"]
        B1["✍️ Hub: one, some or all, signed"] --> B2["📮 Host posts the comment"]
        B2 --> B3["👁️ Sent, read, answered"]
        B3 --> B4{"🧪 Browser green?"}
        B4 -- "🔴 no: fix" --> B1
    end
    B4 -- "🟢 yes" --> C1["🧑‍🚀 Test agent gets a message and answers"]
    C1 --> CF{"💬 Operator feedback?"}
    CF -- "✏️ changes" --> A1
    CF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### In the cloud

- [x] `cloud-agent open` leaves one branch, one draft pull request and one
      status comment, also when it runs twice.
- [x] A comment of the operator's account is printed once as a message; a
      comment of any other account is never printed as one, also when it
      copies the form of a message.
- [x] `cloud-agent answer` writes a comment that names its message, and the
      message counts as answered.
- [x] `cloud-agent wait --minutes 9` ends within a minute after a message was
      posted.
      Evidence: tests/test_cloud_wait.py,
      test_a_wait_ends_within_a_minute_after_a_message_was_posted.
- [x] The status comment is written at most once in ten minutes while nothing
      changes, so 40 agents stay below half of GitHub's hourly limit.
      Evidence: tests/test_cloud_wait.py,
      test_waiting_an_hour_without_news_writes_the_status_at_most_once_in_ten_minutes, and
      tests/test_cloud_agent.py, test_how_often_the_status_is_written. 40 agents write at most 240
      times an hour.

### On the laptop

- [ ] The page sends one signed message to one agent, to chosen ones or to
      all, and shows per agent whether it was sent, read and answered.
- [x] A message of an agent on the laptop goes out without a signature only to
      a pull request whose author is the GitHub user of the cloud agents, with
      the sender's name above the text; the 31st within an hour is refused.
- [x] A text with a password, key or mail address is refused before anything
      is sent, and the refusal names the place, never the value.
- [x] Text from GitHub reaches the page as plain text, without markup or link.

### Tests

- Unit:
  - [x] The tool against a stand-in for GitHub: open twice, foreign comments,
        copied markers, answer, wait, limits of writing.
  - [x] The host's sender: author check, rate, secret search, escaping.
- Integration:
  - [x] Hub, host and tool on one stand-in: message, read mark and answer.
        Evidence: tests/test_cloud_whole_way.py,
        test_a_signed_message_reaches_the_agent_and_its_read_mark_and_answer_come_back.
- E2E:
  - [x] The page in Chromium at 1920, 1366 and 390 pixels, light and dark,
        with the keyboard alone.
        Evidence: tests/e2e/test_cloud_orders_e2e.py, the box of a stop with the open form at five
        widths, light and dark, and the message sent by keyboard; tests/e2e/test_cloud_board_e2e.py
        for the list.
  - [ ] The test agent of 442 receives a message and answers it.
