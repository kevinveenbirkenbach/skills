# 437 - A Cloud Agent Never Waits for an Answer

## User Story

At two in the night an agent asks a question, and then it sits there until the
morning, although nine other steps were waiting. After this change it takes
the way that can be undone, writes its question down and goes on. In the
morning the colleagues on the laptop have answered most of it, and only the
few questions that one person alone can decide lie before the operator.

As the operator, I want cloud agents to go on while a question is open, so
that a night is never lost and I only see what needs me.

## Decisions (operator-confirmed 2026-12-23, answer `0eb8aea4e2724259` checked by the coordinator; do not re-litigate)

1. **Go on and write it down**: the agent takes the way that can be undone and
   puts the question with that way into its status.
2. **The laptop answers first**: the agent that ordered the work answers. Only
   what the operator alone can decide becomes a card.

## Decisions of this document (operator-confirmed 2026-12-23, answer `c00f9b982be2fa6a`; do not re-litigate)

1. **What only the operator decides** is a fixed list: money and contracts,
   access rights and passwords, deleting what others made, anything public
   under the operator's name, and accepting a legal or security risk. Everything else
   goes to the agent on the laptop, which may pass it on. This replaces
   decision 6 of the first version in 423, where every question became a card.
2. **The rules stand in one place**: the setup script (441) writes them to
   `~/.claude/CLAUDE.md` of the cloud machine, which Claude Code loads. A task
   text only says what to do, so a changed rule is changed once.
3. **What a skill wants to ask**: where a skill stops for a question, a card
   or a row of the operator, the rules say how to go on without it.
4. **What no answer can allow**: merging, pushing to another branch, tags,
   settings, secrets, a second repository. An agent that needs one of them
   says so and does the rest of its task.
5. **Hooks help, but nothing rests on them**: whether a cloud session loads
   hooks of its machine is not documented. The rules alone must be enough;
   where hooks load, they give the sign of life and hand over messages by
   themselves.
6. **Finished is finished**: an agent ends only after its last look for
   messages and with the state `done`, so silence always means trouble.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🤖 A · The agent"]
        A1["❓ Question comes up"] --> A2["↩️ Take the way that can be undone"]
        A2 --> A3["📝 cloud-agent ask: question and way"]
        A3 --> A4["🏃 Go on with the task"]
    end
    A3 --> B1
    subgraph B["🖥️ B · The laptop"]
        B1{"👤 On the operator's list?"} -- "no" --> B2["💬 The ordering agent answers"]
        B1 -- "yes" --> B3["🃏 One card, signed answer"]
    end
    B2 --> C1["📨 Comment reaches the agent"]
    B3 --> C1
    C1 --> C2{"🧪 Tests green, test agent went on?"}
    C2 -- "🔴 no: fix" --> A1
    C2 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
    CF -- "✏️ changes" --> A1
    CF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### In the cloud

- [x] `cloud-agent ask` needs the question and the way taken, and refuses one
      without the other.
- [x] `cloud-agent ask --operator` needs one word of the fixed list and
      refuses every other.
- [ ] A cloud session and a thread of a project both name the loaded rules
      when asked, proven by the test agent.
- [ ] The test agent leaves a question open and finishes its task without an
      answer.

### On the laptop

- [x] A question for the laptop reaches the ordering agent as one message,
      once, with topic, question, way taken and link.
- [x] A question for the operator becomes one card, and no other question does.
      Evidence: tests/test_cloud_whole_way.py,
      test_a_question_to_the_operator_becomes_a_card_and_the_signed_answer_goes_below_the_pull_request;
      tests/test_cloud_reply.py; tests/test_hub_cloud_agents.py,
      test_only_a_question_to_the_operator_becomes_a_card_which_names_the_way_taken_and_each_one_has_its_own.
- [x] An answer closes the question in the list, and the agent names it as
      read.

### Tests

- Unit:
  - [x] Asking with and without a way, the fixed list, one message per
        question, one card per question of the operator.
- Integration:
  - [x] A question of the stand-in agent reaches the ordering agent, and its
        answer comes back as a comment.
        Evidence: tests/test_cloud_whole_way.py,
        test_a_question_reaches_the_ordering_agent_and_its_answer_comes_back_as_a_comment.
- E2E:
  - [ ] The test agent of 442 goes on with an open question.
