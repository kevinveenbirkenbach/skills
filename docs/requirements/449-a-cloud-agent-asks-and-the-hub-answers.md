# 449 - A Cloud Agent Asks and the Hub Answers

## User Story

An agent in the cloud stopped at the question "may I run this command?", and
only its own window showed it. Two of them stood still for a whole morning, and
nobody knew. After this change every such question lands as a card in the hub,
the answer travels back by itself, and an agent that gets none goes on.

As the operator, I want every approval of a cloud agent as a Match card, so
that I decide in one place and no agent waits in a window I do not see.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **Every question that stops an agent becomes a card**, "may I run this
   command?" included. A small question of the work still goes to the agent on
   the laptop ([437](437-a-cloud-agent-never-waits-for-an-answer.md); answer
   `a157abfbd84f732e`).
2. **Without an answer the preset counts** (answer `a157abfbd84f732e`). The
   preset is Yes, it counts after ten minutes, and both can be changed in the
   hub.
3. **Approved on the laptop only** (answer `a10aced5a03bd40b`). Nothing of the
   hub can be reached from outside.
4. **GitHub first, the operator's own Gitea after it** (answer
   `716699a1d97a0cf9`). Test runs, CodeRabbit and security scans stay on GitHub
   either way.
5. **The preset never says Yes to what cannot be undone** (same answer): a push
   to another branch, a tag, a deletion, a secret, money and publishing. There no
   answer means No, and the agent goes on with something else.

## Decisions of the agent (not confirmed)

Security 2.0 read the design on 2026-12-23; points 1, 2, 4, 5, 7 and 9 to 12
hold what came out of it.

1. **Silence says Yes to a short list only**: reading, a change in the checkout,
   the tests and formatters the table of
   [450](450-one-list-says-what-a-cloud-agent-may-do.md) names, and a choice whose
   options can all be undone. A command on no list gets the preset only in a
   session that passed the check at its start: the cloud user of
   [436](436-cloud-agents-reach-main-only-through-a-pull-request.md), no
   connector that writes, no secret in its environment. Everywhere else silence
   means No. Rejected: a list of what never gets a Yes; it is never complete,
   for a command can hide in a script.
2. **Two hooks of Claude Code carry it, and they fail closed**:
   `PermissionRequest` answers "may I", `PreToolUse` answers a choice. The
   documentation says that hooks run in cloud sessions. A hook that crashes,
   takes too long or answers nonsense refuses (`onFailure: "block"`), its own
   limit is a minute longer than the preset, and the answer is always the
   `decision` object. Rejected: reading the window of a session, which is not
   documented.
3. **Where it cannot work**: a session with several repositories and a thread
   of Claude Projects load no hooks. Such a session is not started for our
   agents, and the page says so when it sees one.
4. **The hub signs, the agent checks**: each answer carries a signature of the
   hub's key over question, session, answer and time. The agent knows only the
   public key, from its setup. Agents write under the login of the operator, so
   without a signature each of them could write its own Yes. The tool is
   `ssh-keygen -Y verify` with a list of allowed signers and a namespace of its
   own. The key signs nothing but these answers, no agent on the laptop can read
   it, the setup knows two public keys so that one can be exchanged, and a
   switch in the hub ends all answers at once. Rejected: trusting the login.
5. **An answer fits one question and counts once**: the waiting process makes a
   random number for each question and keeps it to itself. Signed are the
   version, repository, session, that number, the tool, a checksum of its whole
   input, the answer, its time and its end. The hub computes the checksum from
   what it showed, the agent from what will run. What the hub cannot show whole
   gets no Yes there, only No and the link to the session.
6. **The same way as before**: the question stands in the status comment, the
   answer is a comment ([435](435-talk-with-a-cloud-agent-on-its-pull-request.md)).
   With Gitea only the place changes. Rejected: a role with a database, a second
   place for the same talk.
7. **Public means careful**: in a public repository stand only the tool, the
   first word of the command, the first twelve characters of its checksum and
   the link to the session. In a private one stands the whole command, once it
   was searched for keys and addresses. Never stand there what a command
   printed, what a file holds or the environment. The card shows all of it as
   plain text.
8. **The ten minutes run in the session**, so they also end while the laptop is
   off.
9. **What the signature protects**: it stops a stranger, another session and an
   agent that misread a comment. It does not stop an agent that a text has
   turned, for that one rules its own machine, the hook included. So nothing of
   decision 5 rests on the hook: it rests on the deny lines of the settings, on
   the rights of the cloud user and on GitHub.
10. **[436](436-cloud-agents-reach-main-only-through-a-pull-request.md) comes
    first**: nobody gets a Yes by silence before the session runs as the cloud
    user, and the hub checks that at its start.
11. **A lost No stays a No**: the hub reports an answer that changed or went
    away, and writes every No also into the status it signs itself, so the same
    question is refused the next time.
12. **Yes for the same command** holds for the same checksum, ends with the
    session and at the latest after two hours. It is not offered for a command
    that runs a file of the checkout, for the file can change while the command
    stays the same. The hub takes questions only from sessions it started, and
    only so many an hour that nobody can fill Match.

## Added on 25 December 2026 (operator-confirmed 2026-12-25, answer `44428e1eb4b72e97` checked by EOC; do not re-litigate)

1. **The program against waiting goes into every repository with cloud agents.**

## Added on 25 December 2026 from a day of use (not confirmed)

What was seen: an agent stood still at its first prompt and nobody could tell, for the
window shows only in the browser of the account that started it. Most prompts came from
harmless reading, because an ask rule matches a word such as "create" anywhere in a command,
also inside a search text.

1. **First a program that refuses instead of waiting.** Until the hub can answer, the hook
   `PermissionRequest` allows what the short list in the decisions of the agent holds and refuses the
   rest at once with a reason the agent reads. Deny rules stay above it. The answer of the
   hub later takes the place of the refusal.
2. **`PermissionRequest`, not `PreToolUse`, for "may I"**: a `PreToolUse` hook that says
   allow does not skip an ask rule.
3. **Nothing rests on the allow rules of a repository**: by the documentation a cloud session
   takes hooks, deny rules and ask rules from its repository, but not the allow rules. Not
   tried by us.
4. **Text and program together**: the first text tells the agent to leave out what asks,
   to go on with something else and to note what it left out.
5. **One source for every repository**: the program and its tests live here, and the one
   setup of all cloud agents brings them.

## Approach

```mermaid
flowchart TD
    subgraph A["☁️ A · In the cloud"]
        A1["✋ Claude wants to ask"] --> A2["🪝 Hook: cloud-agent permit"]
        A2 --> A3["💬 Question in the status comment"]
    end
    A3 --> B1
    subgraph B["🖥️ B · On the laptop"]
        B1["🃏 Match card: agent, command, link"] --> B2["🔑 Operator signs with the passkey"]
        B2 --> B3["✍️ Hub signs the answer and sends it"]
    end
    B3 --> C1
    A3 --> C2
    subgraph C["↩️ C · Back in the cloud"]
        C1{"🔏 Signature, question and session fit?"} -- "yes" --> C4["▶️ Yes or No, the agent goes on"]
        C1 -- "no" --> C5["🗑️ Ignored and reported"]
        C2["⏱️ Ten minutes without an answer"] --> C3{"⚠️ Can it be undone?"}
        C3 -- "yes" --> C6["🎚️ The preset"]
        C3 -- "no" --> C7["⛔ No, work goes on with something else"]
    end
```

## Acceptance Criteria

### The question

- [ ] A tool call that would ask in the window stands in the status comment
      within ten seconds, in a private repository with its command, in a public
      one in the short form of point 7.
- [ ] A choice of an agent arrives with its options, and the picked one goes
      back into the session.
- [ ] A command that holds a key or a mail address is not written down in a
      private repository either; the card has the short form.
- [ ] On the laptop the hooks do nothing.

### The answer

- [ ] The card offers Yes, Yes for the same command in this session, and No
      with a reason the agent reads.
- [ ] An answer without a signature, with one of another key, for another
      question or session, or a second time changes nothing and is reported.
- [ ] A subagent's question names the subagent and its agent.

### Without an answer

- [ ] After the time the preset counts, and the status comment says that it did.
- [ ] A push to another branch, a tag, a deletion on GitHub, a secret and a
      writing connector get No without an answer, whatever the preset says.
- [ ] Preset and minutes are set in the Controls and hold for running agents.
- [ ] A question answered by the preset leaves Match by itself.

### Before the hub answers

- [ ] A command on the short list runs in a cloud session without a prompt, although an ask
      rule matches it; one on no list is refused within a second with a reason.
- [ ] A command under a deny rule stays refused, whatever the program says.
- [ ] One real cloud session goes on after a refused command and names it in its handover.

### Tests

- Unit:
  - [ ] The hook answers from recorded inputs of both events, with each case
        above.
  - [ ] Each of these is refused, and its test fails once the check is taken
        out: an answer for another session, one sent twice, a command changed
        after the question, an answer by another key, one by the right key in
        another namespace.
  - [ ] The hook refuses after a crash, a time limit, broken JSON, without
        network and without `ssh-keygen`.
- Integration:
  - [ ] Question, card, signature and answer run once through a stand-in for
        GitHub.
- E2E:
  - [ ] The test agent of [442](442-the-cloud-opens-in-three-steps.md) asks for
        a command, gets a Yes, a No and no answer.
- Review:
  - [x] Security 2.0 has read the key design before the first line is built.
  - [ ] Security 2.0 has read the code of hook, signature and check before it is
        switched on.
