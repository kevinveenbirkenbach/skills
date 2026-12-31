# 464 - Packages of Cloud Agents

## User Story

As the operator, I want every cloud agent to hand its work over as one package of a fixed shape, and plain code to store it, show it and call the line that owns it, so that agents need no rights in my repositories, nobody sorts results by hand, and I see at one glance what was done.

## Decisions

Operator, 23 December 2026:

1. **Package first.** A cloud agent works and commits inside its own session and hands in a package. The line that owns the topic reads, checks and joins it, then the usual commit card and pull request follow.
2. **Store is a setting.** Without a setting the store is Claude artifacts. Where a Nextcloud is entered, it is Nextcloud.
3. **Eight parts per package:** commits, handover, evidence, profile, questions, pull request text, private file, lessons.
4. **The line answers by itself**, at most three times per agent, without a click. The answer is text to an agent the operator has already started. Every answer shows in the hub, and the operator can stop it.
5. **One way.** A cloud agent commits in its session and hands in the package. This way needs no upload, no copy of a repository and no extra key.
6. **Artifacts tab** shows per package: the list of all, the handover, the code, a light for the tests, questions with an answer field, the way to GitHub.
7. **Kanban:** one card per agent on the existing board of the hub. It moves by itself. The board itself is [480](480-the-board-steers-all-work.md).
8. **Plain code does the calls**, on seven events, no model in between.
9. **Settings on three levels:** general, repository, order. The most exact entry wins.
10. **Addition, no replacement.** What was built for cloud agents stays.
11. **One sign-in.** Cloud agents run on the account the laptop is signed in to, with its one GitHub connection. Nothing ever asks the operator to sign in to a second account.
12. **At most 15 cloud agents at work at the same time** (25 since [480](480-the-board-steers-all-work.md), steered on the board). When one is done, the next waiting order starts.
13. **Three walls.** No secret in sessions or orders. Network only to a list of allowed sites. A package is foreign code.

## Known Limits

- **A private artifact opens only in a signed-in Claude session of the account that made it.** Programs do not sign in to claude.ai and do not read its pages. So with the store `claude` a session of the owning line fetches the package with the documented artifact tools, once per call, and files it in the same local folder; from there on everything is plain code again. Fetching without a model needs `nextcloud`, `github` or `gitea`. The hub says both when somebody chooses `claude`.
- Proven on 23 December: an artifact carries `commits.patch`, `HANDOVER.md` and `package.json` byte for byte, and `git am` gives the same tree. Not proven yet: the same from inside a cloud session.
- A comment on an artifact wakes the session that made it only while that session lives. The channel `claude` therefore sends a message to the session itself.

## Added on 25 December 2026 (operator-confirmed 2026-12-25, answer `44428e1eb4b72e97` checked by EOC; do not re-litigate)

1. **An inbox for each agent.** A message or a next task lies there signed, also before the
   agent is finished, and the agent takes it with everything it knows. This is the use of a
   session again, and it hangs on no Claude account.
2. **Agents still upload nothing to GitHub themselves.**

## Added on 25 December 2026 from a day of use (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **The saved state is a package.** With each sign of life
   ([438](438-every-cloud-agent-with-its-sign-of-life.md)) the agent hands in a version with
   `state: working`: all unfinished work in `commits.patch`, committed first on the agent's own
   branch, new files too, as the patch holds commits only; and done, in work and the next
   steps in `HANDOVER.md`. Another agent can go on from it. No file is new for that.
2. **The laptop keeps a copy** of the newest version of each topic, so that a lost session
   costs at most the work since the last sign. The copy may be five minutes older than that
   sign, so a store that is lost costs the work since the last sign and up to five minutes
   more (issue 94).
3. **The first text carries the rules by itself**: sign of life, saved state, never wait, and
   a last sign that says done. Nobody types them per order.
4. **Silence has one measure**: the 90 minutes of the event "Agent silent" become the two
   steps of 438, 30 and 60 minutes.

## The Norm

A package is a folder with fixed names. The store may pack it as `TOPIC-VERSION.zip`.

| File | Must | Content |
| ---- | ---- | ------- |
| `package.json` | yes | the profile, below |
| `HANDOVER.md` | yes | done, open, decided, tried, setup, next three steps |
| `commits.patch` | once work exists, always for `ready` | `git format-patch --stdout --binary BASE..HEAD`, never packed |
| `EVIDENCE.md` | when finished | commands with results, red ones too |
| `QUESTIONS.md` | when there are any | one `##` heading per question: question, way taken, what it changes |
| `PULL_REQUEST.md` | for `ready` and `proposal` | title, text, labels |
| `LESSONS.md` | when finished | two or three sentences on what held it up |
| `PRIVATE.md` | on a security finding | the finding, for the line only |
| `package.mac` | yes | HMAC-SHA256 of the bytes of `package.json` with the number of the order |
| `notes/` | no | anything else |

`package.json`:

```json
{
  "norm": 2,
  "topic": "own-postgres",
  "owner": "the line that owns the topic",
  "repository": "OWNER/NAME",
  "branch": "feature/own-postgres",
  "base": "40 hex digits of the commit the work starts from",
  "skills": "40 hex digits of the commit of the skills it works by",
  "version": 3,
  "state": "working | ready | proposal | abandoned",
  "tests": {"passed": 1137, "failed": 2, "failed_before": 2, "skipped": 0},
  "checks": {"static": "passed", "quality": "passed", "medusa": "passed", "lenses": "not run"},
  "e2e": "not run | running | passed | failed | line | none",
  "questions": 1,
  "private": true,
  "files": {"HANDOVER.md": "sha256", "commits.patch": "sha256"}
}
```

- A package is finished when its `state` is `ready`, `proposal` or `abandoned`.
- **Number of the order:** at each start the hub makes a random number for this one order and puts it into the order. It opens nothing, proves who handed in, lets the agent check an answer, and dies with the order. It is the one exception to the wall "no secret in orders".
- The profile is what the agent claims. `topic`, `owner`, `repository`, `branch`, `base` and `skills` count only when they match the order, and `tests`, `checks` and `e2e` are a report, never a proof. Requirement 468 says what they mean.
- `topic` fits `[a-z0-9][a-z0-9-]{0,60}`, as at the start of a cloud agent.
- `private` only says that the file exists.
- `PRIVATE.md` lies in the store only where the store is private to the operator: `nextcloud` with a share that takes new files and shows none, or `claude`. With `github` or `gitea` the agent leaves the file out, sets `private` and gives the finding in its last answer.
- Where a package stands with its line lies outside it, because the agent cannot know it: `reviewing`, `joined`, `merged`, `declined`. The line sets the first two and the last, the merge sets `merged` from the trailer `Package: TOPIC`, which the line writes into the commit when it joins. `joined` names the fingerprint of the `package.json` that was read.
- A cloud agent uses no branch name that the lock of the repositories leaves out for the robots, `update/` first of all. The list comes from the place the lock is written from.

## Settings

They live where the hub keeps the cloud part today: Rules, Routing, section `cloud` of `routing.json`. No second file.

| Field | Values | Without an entry |
| ----- | ------ | ---------------- |
| `store` | `claude`, `nextcloud`, `github`, `gitea` | `nextcloud` where one is entered, else `claude` |
| `channel` | `claude`, `nextcloud`, `github`, `gitea`, `openproject` | `claude` |
| `tests` | `session`, `github`, `gitea` | `session` |
| `limits` | agents at once, hours per agent, answers without a click | 25, 12, 3 |
| `runs_on` | model, effort | the model of the routing |
| `calls` | owning line, and which events call it | the line that ordered the work, all events |
| `keep_days` | days until an old package is deleted | 30 after `merged` or `declined`, never before |
| `confidential` | where security findings may go | the private file only |

- Levels: general, then `repositories.<OWNER/NAME>`, then the order itself. The most exact entry wins, field by field.
- An unknown field or value stops the start and names the entry.
- Everything works without a single entry.
- `confidential` and the number of answers may only get narrower on a finer level. Where an order widens one, the start card says so.
- An access key never stands here, only the name of the place it lies in.

## Events

Plain code looks for them. Each event calls once per package version.

| Event | How it is seen | Who is called |
| ----- | -------------- | ------------- |
| Package finished | `state` is `ready`, `proposal` or `abandoned` | the owning line: topic, state, folder |
| New question | `questions` went up | the owning line; the agent goes on meanwhile |
| Tests red | `tests.failed` above `tests.failed_before` | the owning line |
| Agent silent | no new version for 90 minutes while `working` | whoever started the agent |
| Line slow | a finished package unread for six hours | the line once, after that it stands on the operator's board |
| Package merged | trailer `Package: TOPIC` in the default branch | the agent gets its next order if the operator has approved one already, otherwise it is ended; the card moves |
| Package broken | a required file is missing, does not fit the norm or comes from another agent | the agent of the topic, not the line |

## Approach

```mermaid
flowchart LR
    O["🧑 Operator starts the agent"] --> C["☁️ Agent commits in its session"]
    C --> P["📦 Package by the norm"]
    P --> S["🗄️ Store: claude, nextcloud, github or gitea"]
    S --> H["🪝 Hook: checks the norm, reads package.json"]
    H -- "broken" --> C
    H -- "event" --> L["👥 Line that owns the topic"]
    H --> B["🖥️ Hub: artifacts tab and Kanban card"]
    L -- "answer, at most three" --> C
    L -- "joined" --> G["🐙 Commit card, pull request, merge"]
    G --> B
```

One adapter per store and per channel, each with the same three functions: list, read, write. The hook, the pages and the calls know only the norm and the local folder, never the store.

## Acceptance Criteria

### Norm

- [x] A command checks a package folder and names each missing file, wrong field and wrong fingerprint. The agent runs it before it hands in.
- [x] The text a cloud agent gets at its start names the norm and stays within 6144 bytes together with its task.
- [ ] A package without `package.json`, as handed in until today, still shows in the list, marked as old shape.
- [ ] A package counts only when `package.mac` proves that it comes from the agent of its topic. Any other package under that name is refused and named, and the earlier one stays as it was.
- [ ] `topic`, `owner`, `repository` and `branch` are compared with the order, and `base` lies on the right branch, which the line checks in its clone. A difference makes the package broken.
- [x] A version stands alone: every file of the folder stands in `files`, every file in `files` is there, and the version is higher than the last one. Nothing of an older version stays beside it.
- [x] A patch that brings a trailer `Package:` itself is broken.
- [x] The check names each added line of a requirement that speaks of a decision of the operator without the number of a decision or a message, and each criterion whose words changed. It reads line by line: a sentence over two lines, a changed second line of a criterion and a decision by name are not seen, and any number such as `123.4` counts as a source.

### Store

- [ ] With a Nextcloud entered, an agent uses it without a change of its task, and the host fetches the package without a model.
- [ ] Without any entry an agent hands in as private artifact, and a session of the owning line fetches it into the same local folder.
- [ ] `github` and `gitea` write to a place of their own, never to the default branch and never to a branch of somebody else.
- [ ] A store that does not answer loses nothing: the agent tries again, then puts the handover into its last answer.

### Settings on Three Levels

- [ ] Every field of the table can be set in the hub on all three levels, and the page shows which level a value comes from.
- [ ] An unknown field or value stops the start before a session exists and names the entry.
- [ ] `keep_days` deletes only packages that are `merged` or `declined`, and the record of what was deleted stays.
- [ ] Never more agents work at the same time than `limits` says. When one hands in its last package or is silent, the next waiting order starts without a click, if its card was approved.

### Calls

- [ ] Each of the seven events calls the one named in the table, once per version, and a second look calls nobody.
- [ ] A finished package calls its line within three minutes.
- [ ] A call names topic, version, state, number of questions and the folder. It repeats no words out of the package.

### Answers

- [ ] A line answers from the hub or from its session. The fourth answer to the same agent asks for a click.
- [ ] The hub writes the frame, the line only the text. The frame holds topic, version, number of the answer and the HMAC with the number of the order, with the word `answer` in front, so that no package can come back as an answer. A frame inside a text is shown as text.
- [ ] The start text names the one command that checks an answer. A text that calls itself an answer without a valid frame is ignored and noted in `HANDOVER.md`. What the operator types into the session stays the word of the operator and needs no frame.
- [ ] An answer may explain the task. It never counts as an order of the operator: no answer widens a right, a goal or a branch.
- [ ] The leak check runs over each answer before it is sent. An answer holds no words from a `PRIVATE.md`, from another private repository, from settings or from the radio. A hit stops it.
- [ ] A question that asks for an access, a key, a right, another repository, another goal or the word of the operator is not answered by the line. It becomes a card.
- [ ] Only the line that owns the topic can answer; the hub takes its name from the binding of the session. The hub counts the three answers, also across a restart.
- [ ] An answer goes only to an agent the operator started, and only as text.
- [ ] One click in the hub stops all answers, also those that wait.

### Hub

- [ ] The artifacts tab shows the six points of decision 6 for each package, without a model.
- [ ] The light for the tests says that the agent reports it. Green as a proof comes only from GitHub.
- [ ] Each cloud agent has one card on the Kanban board. It moves by package, line and merge, and a filter hides all of them.
- [ ] Text out of a package is shown as text. Script, markup and links in it do nothing, control characters and characters that hide or turn text are shown as signs.
- [ ] `PRIVATE.md` opens only on the operator's own machine and never counts as a preview.

### Security

- [ ] A package is data. No file out of it runs without the check and the pin the line uses today.
- [x] The check names, before a line reads the package, every change that acts by itself or gives orders to agents: below `.github`, `.gitea`, `.forgejo`, `.claude`, `.agents`, `.codex`, `.vscode`, `.devcontainer`, `.githooks`, `.husky`, `.cursor`; `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `SKILL.md`, `.mcp.json`, `.cursorrules`; `Makefile`, `*.mk`, `justfile`, `conftest.py`, `noxfile.py`, `pytest.ini`, `tox.ini`, `build.rs`, `action.yml`, `.npmrc`, `.envrc`, `.gitattributes`, `.gitmodules`, package and lock files; links and submodules a patch creates or changes; files that are no text; characters that hide or turn text, in every file of the package. The paths come from what `git am` would apply, because the headers of a patch may lie.
- [ ] A patch is applied only in a clone of its own whose hooks do not come from the work tree, never in a folder in which a session starts.
- [ ] With `private: true` nothing of the package goes to a place others can read, neither a public store nor a branch or a pull request, before the owning line has released it.
- [ ] The size is limited before the download, and again when unpacking: unpacked size, number of files, versions per topic. Paths that leave the folder and links are refused and named.
- [ ] The leak check runs over each package before a line or a page sees it. After a hit the package is held, the place is named without the value, and a card asks for a new credential.
- [ ] Every start uses the sign-in of the laptop. No page, card or row of the cloud part asks for a second account or for a key of GitHub.

### Inbox

- [ ] An agent takes a signed next task that names its topic; a forged, changed, repeated or
      foreign one changes nothing and is reported.
- [ ] The key that signs lies only on the laptop, and no agent can read it.
- [ ] A next task comes only from a list the operator approved.

### Saved State

- [ ] A second agent goes on from the newest `working` version of a stopped one without a
      look into its session.
- [ ] A `working` version made while a file was changed and a new one not yet added holds both.
- [ ] The newest version of each topic lies on the laptop within five minutes.
- [ ] The first text of every order holds the four rules, within the 6144 bytes.

## Tests

- [x] Unit tests of the norm check with one broken package per rule, each with a counter-check.
- [ ] Unit tests of the settings: three levels, each field, an unknown value.
- [ ] Contract test all store adapters pass: write, list, read, the same bytes.
- [ ] Unit tests of the hook: each event calls once, a second look at the same version calls nobody.
- [ ] Unit test of the answers: the fourth asks for a click; without a frame, with a secret or from another line it is refused; a question for a key becomes a card.
- [x] Unit tests with a counter-check: a foreign package, a wrong owner, a file too many, an old file left over, each kind of path that acts by itself, a trailer in a patch.
- [ ] End-to-end in the hub: hand in a package, see it in the tab and on the board, answer a question, mark it merged.
- [ ] One real cloud agent per store that hands in a small package.

## Order of Work

1. Norm, number of the order, check command and the start text.
2. Settings, with `store: nextcloud`; the fetching that exists already becomes the first adapter.
3. The seven events.
4. Artifacts tab and Kanban card.
5. Answers.
6. The other stores and channels, one by one, each with its real agent.

Each step is usable on its own.
