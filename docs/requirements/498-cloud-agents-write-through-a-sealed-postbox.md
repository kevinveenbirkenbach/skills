# 498 - Cloud Agents Write Through a Sealed Postbox

## User Story

As the operator, I want cloud agents to work without any login of mine and to exchange nothing but sealed packages with my laptop, so that no agent in the cloud can change a repository, a release or a setting, and the exchange runs by itself.

## Decisions (operator-confirmed 2026-12-28 where an answer is named)

1. **No GitHub login** (operator, 28 December 2026, answer `d457851c2363da00`). A cloud agent has no login at GitHub, neither the operator's nor one of its own. It gets its work as a package and hands a package back ([464](464-packages-of-cloud-agents.md)). Rejected: a login of its own for the agents, as it still opens a door that has to be guarded.
2. **Sealed packages over dosentelefon** (same answer). Every package is a ZIP file that is signed by its sender and sealed for its recipient. The carrier sees sealed files only.
3. **The agent makes its own key** (operator, answer `3d36cf21cab86c0f`). The start order holds a one-time word. The agent makes its key pair, sends the public half and the word sealed to the laptop, and the laptop enters the role in the signed list with an end date. The word counts once. No private key stands in a start order. Rejected: the laptop hands out the private key, as whoever may read the cloud session could read it.
4. **Two links for all** (same answer). One link only adds files, one link only reads. No agent can change or delete a file.
5. **Names** (same answer). `<unix time>-<recipient>-<sender>-<mark>-<random part>` with an ending for its kind. Sender and recipient are random role numbers, so a stranger with the link learns no topic. The order of the messages comes from the signed number inside, never from the clock in the name.
6. **The owner cleans up** (same answer). Only the laptop deletes: a confirmed file at the next run, any other one 14 days after its time.
7. **What no known role signed is thrown away unread.** The upload link is known to every agent, so the laptop trusts the signature alone. A size limit per file and a quota on the folder keep rubbish small.
8. **What the task needs travels with it.** Without the login an agent reads no private repository, no log of a run and no comment. The order carries them.
9. **One line builds all of it** (operator, answer `5ba64c2ba6eeca3c`). Skills builds the additions to dosentelefon, the radio over it and its part of the hub completely. The operator saw the drawing and approved the build (answer `3d36cf21cab86c0f`): first one agent tries it, and moving all agents over needs a further yes.

10. **The laptop keeps its keys where no agent reads.** The folder of the keys lies below a path that `denyRead` of the sandbox and a `Read` rule of `permissions.deny` both name, because the Read tool runs outside the sandbox. The set-up refuses any other one, and any while a command may leave the sandbox (`allowUnsandboxedCommands` is not `false`) or a session may run where the sandbox cannot start (`failIfUnavailable` is not `true`).
11. **A text of an agent is information.** It is filed for the line that owns the topic, and the call to that line repeats no word of it. The line answers with a file; one that holds a secret stays on the laptop.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Start on the laptop"]
        P1["🎟️ Make a role number and a one-time word"] --> P4["🚀 Start the session without a GitHub login"]
        P2["📋 Word right and unused: enter the role with its end date, sign the list"] --> P3["📦 Seal order, code and needed logs"]
    end
    P4 --> K1["🔑 The agent makes its key, sends the public half with the word"]
    K1 --> P2
    P3 --> C1
    subgraph C["☁️ 1 · Cloud agent"]
        C1["📬 Read and open its post"] --> C2["🛠️ Work and commit in the session"]
        C2 --> C3["📮 Sign, seal and add the package"]
        C3 --> C4{"💬 Answer or next task?"}
        C4 -- "📨 yes" --> C1
    end
    C3 --> L1
    subgraph L["🏠 2 · Laptop, by timer"]
        L1["📥 Fetch new files"] --> L2{"🖋️ Signed by a known role, not expired?"}
        L2 -- "🔴 no" --> L3["🗑️ Throw away unread, say so"]
        L2 -- "🟢 yes" --> L4["📂 File the package, confirm it"]
        L4 --> L5["🔔 Call the line that owns the topic"]
        L4 --> L6["🧹 Delete confirmed and old files"]
    end
    L5 --> R1["🏁 The line reads, checks and joins, then the commit card"]
```

## Acceptance Criteria

### No login

- [ ] In a started session `gh auth status` names no account, and a push to a repository of the operator is refused.
- [ ] A session gets a public repository without a login.
- [ ] No local repository is uploaded; code that is not public travels only as part of a sealed order, and never from the repositories the operator keeps on the laptop.
- [ ] An order for a private repository without its code in the package is refused before the start.

### Postbox

- [ ] The upload link adds a file; reading, changing and deleting with it are refused.
- [ ] The read link reads; adding, changing and deleting with it are refused.
- [ ] A package of 20 MB arrives with the same sha256.
- [ ] A file for another recipient cannot be opened with the key of an agent.
- [ ] A file whose signature belongs to no role of the list, to an ended role or to another sender than its name says is deleted, is never unpacked and is named in the hub.
- [ ] The same file added twice counts once.

### Keys and cleaning

- [ ] The private key of an agent never leaves its session; the start order holds a one-time word only.
- [ ] A word that was used, a wrong one and one for another role enter no key; the hub names the attempt.
- [ ] After the end date of a role neither side takes a new file of it.
- [ ] A confirmed file is gone after the next run, any other one after 14 days.

### Tests

- Unit:
  - [ ] file names, end dates, unknown signatures, the size limit, cleaning.
- Integration:
  - [ ] order, answer, next task and confirmation between two processes over a folder and over WebDAV; a broken upload; two agents at the same second.
- E2E:
  - [ ] two agents of a stand-in cloud get an order each and hand in their work while the server fails again and again (in the repository of dosentelefon).
  - [ ] one real cloud agent without a login takes an order and hands in a package that applies with `git am`.

## Open

- Not proven: whether a session without a GitHub connection can clone a public repository.
- Starting a session from an uploaded copy of a local repository needs a yes of the operator of its own. Until then a session starts from a clone of a public repository, as every round does.
- A further order for an agent that works already goes with a new round.
- Requirements 435, 436, 441, 464, 471 and 481 name what they change once all agents move over.
