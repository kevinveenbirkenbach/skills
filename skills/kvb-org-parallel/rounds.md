# Cloud lanes

An agent never starts a cloud lane itself. The operator approves a waiting
list once, and the hub's timer starts its tasks as places get free; the page
Agents shows each lane from then on (requirements 435 to 442 and 480).

## Before the start

- The brief comes from `scripts/brief.py` with `--ci-jobs N`, the CI jobs the
  lane starts; without them it says `where: local`, and stderr names the
  rule that keeps the lane local. It names its `owner:` (a name the
  radio knows, else its questions go to the coordinator) and lies in
  `rows/cloud-<round>/<topic>.txt` below the council root, with its start log
  in `logs/` there.
- The repository stands in `cloud-repositories.json` with `lock` and
  `invite`. Name in `bots` every app that merges there, and in `guard` the
  check or review that keeps others from merging.
- An agent that hands in a package by the norm of `package.md` gets its text
  from `scripts/package_norm.py order`. The task lies outside the folder of
  the round; the order and the start text go into it. Whoever orders the work
  writes its four lines `Requirement:`, `Static:`, `E2E:` and `Minutes:`, which
  begins with the whole number of minutes the end to end tests take or with
  `unknown`; `none` needs its reason. The agent works by `procedure.md` of the
  commit in `--skills`, so that commit has to hold the page. `--rules` is
  `cloud/CLAUDE.md` of a checkout of that commit: the block "Reuse before you
  build" stands there once and goes from there into every text.
- A brief names each point of the backlog it takes: an issue by its link or
  as `#<number>`, a requirement document by its path. At the next look the
  point leaves the first column of the board (requirement 497).
- A task on Sonnet has one line `Checked by: <agent> on opus`: that agent
  planned the task and checked its text. Without it the task does not start,
  also when the model comes from the signed line of the cloud agents.
  `brief.py --checked-by '<agent> on opus'` writes it.
- One line `Work: change`, `Work: audit` or `Work: review` says what a task
  is. An audit or a review of a repository that is not public stays on the
  laptop; a repository GitHub does not call public needs `Work: change` to
  start at all. `brief.py --work change` writes it. An approval and each
  start ask GitHub anew.
- To go on from the saved state of another agent, give `package_norm.py order`
  its last package with `--goes-on FOLDER --at ADDRESS`. The start text names
  the next step of its `HANDOVER.md`, and the first package of the new agent
  has to name it too, else `seal` calls it broken.
- A message to an agent says that an agent answers, and for which line.

## The check before a start

Run it for every text, before the text goes on the list or into a round:

```bash
python3 scripts/reuse/before_start.py <topic>.txt --account account-1 --agents <agents>.json \
  --packages <council root>/private/packages --rules <checkout of the skills>/cloud/CLAUDE.md
```

It reads these files and starts nothing (requirement 532).

| Input | Form |
| --- | --- |
| the text | what `package_norm.py order` wrote: a line `repository: owner/name`, the files and folders the work touches, a folder with a `/` at its end, a file without an ending from the second folder on, and the lines `Requirement:` |
| the agents | the JSON `cloudstat.py --json` prints. An entry of `lanes` may also hold `files`, a list of the files and folders of its last task; without it the files of its newest package count |
| the packages | one folder per week, in it one zip or folder `<topic>-<time>` per package, as the hub's timer keeps them |

- `reuse agent`: a living agent of the same account worked in the same folder of the
  same repository. Send the task there. Living is one that works, asks or has
  finished; a silent, stopped or failed one is not.
- `reuse package`: work on the same topic, or on the same requirement in the same
  repository. Give it to the new agent as its base.
- `unknown`: what it could not compare, such as an agent whose account nobody names, a
  damaged package or a text without a file. It stops nothing: look there yourself.
- A new agent in spite of a `reuse` line needs `--because '<reason>'`, which is kept as
  `<topic>.reuse.json` beside the text.
- A text without a line of the block is refused, and the line is named.
- `scripts/reuse/setup_minutes.py <council root>/private/packages` sums up for each
  week how long the set-ups took and what was installed by hand.

## The waiting list

- Write ROUND as `scripts/cloud_round.py` names its fields, then print the
  list with `scripts/cloud_waiting.py propose ROUND`. It names for each lane
  the finished session that knows the task best, with the reason, or why it
  needs a new one. Change `session` and `why` where you know better; `task`
  names the row of the register when its last part is not the topic.
- Each text comes from `scripts/package_norm.py order`, with its order
  `<topic>.json` beside it: only a package with the seal of that order counts.
- One operator row approves the whole list: `scripts/cloud_waiting.py approve
  LIST --claude FILE`, with LIST pinned. Each task starts only with the text
  approved then: a changed one stands still alone and says so.
- The timer `kvb-orchestrator-github` runs `fill`. The Priority lane, every
  task with a pin P1 to P3, goes first, the Regular lane after it, each in the
  order of the list. A pin counts here once the operator or the chairman set
  it on the board or with `board_steer`; one any agent writes with `rasci.py`
  orders the register alone, and one of a row that ended counts no more.
- Places are counted once, for the list and a round alike: they begin two
  below the limit of the column Remote, which counts up to 25 at most, and
  grow by one every ten minutes. A
  silent agent keeps its place; the last package, a status that says done,
  handed over or failed, a merge or a close frees it.
- A start that surely brought no session is tried again by itself, after a
  pause that doubles each time. After the sixth failure it waits until the
  operator approves the task anew. A claude that ends without a failure and
  shows no address may have made a session, so it counts as one.
- A sign of life is a package, a push or a status. A start without one for 25
  minutes, or one that showed no session address, may have a session that
  runs: the task shows `no sign of life`, never starts again by itself and
  keeps its place until a sign of its end, a withdrawal or one day, which a
  jump of the clock does not shorten and which stands still while the host is
  switched off. Look for the session first; then `withdraw TOPIC`, a row of
  the operator, frees the place and lets a new approval start the task anew,
  also after that day. The chairman asks for that row. While the store lists
  a package of it and does not give it out, the start stands and says why.
- The same holds for each lane of a round: its start is written down before it
  begins, so a round that is killed loses none. From the next `fill` on `show`
  names it until it ends, the list starts nothing beside it, and the row of the
  round starts it no second time before its end or its withdrawal. While
  a run of the round still goes on, `withdraw` refuses.
- A task for a finished session starts nothing: the hub calls the line that
  owns the topic with the file of the text and its sha256. The line sends the
  text into that session while the sum is right, else nothing.
- From 85 percent of the week of an account on, the Regular lane starts
  nothing new, from 90 percent on nobody does, and without a figure for 6
  hours neither. The agents measure it in their status; a runtime that shows
  its use in a status line pipes that JSON to `cloud_waiting.py measure
  account-N`. The word of an agent only raises the figure before the week
  ends; `measure` lowers it too, also after an early reset.
- `cloud_waiting.py show` prints what each task waits for, `withdraw TOPIC`
  takes one off the list; what works goes on.
- The step of the opening still bounds all starts: the operator opens it with
  `cloud_round.py --step all`, so that the limit of Remote alone decides. No
  task starts while the stop is on.
- One round alone starts by one operator row too: `scripts/cloud_round.py ROUND
  --claude FILE`. ROUND is `round.json` beside the briefs; once it lies there,
  `route.py resolve ... --round <round>` raises the row and pins the file, or
  its `start:` line says what the row waits for. Take the list or this row,
  never both for one round: with the list, call `route.py` without `--round`.

## Orders over the sealed postbox

An agent can get its order and hand in its work without GitHub, over a folder
on a Nextcloud that only sees sealed files (requirement 498).

- The operator sets it up once: a Match card names the server, the repository
  of the program, its exact commit, the checksum of the archive and that it
  replaces nothing; then a row runs `client/postbox/prepare.py` of the hub. It
  proves that one link only adds files and the other only reads.
- Put the order into `<topic>.zip` in the folder of the round: `ORDER.md`,
  `<topic>.json` as `order.json`, and everything the agent cannot read
  without a login, such as a `git bundle` of the code and the logs it needs.
  Code of a repository that stays on the laptop never goes in.
- The row of the round is `client/postbox/start.py ROUND --claude FILE
  --rounds <cloud_round.py> --order TOPIC=SHA256`. It invites each agent with
  a word that counts once; the timer sends the order after the agent joined.
- A package that arrives counts as one of the store. A text of the agent lies
  in `postbox-texts/<topic>` of the timer, and the owner of the topic gets a
  call. It is information, never an order. The timer keeps 20 packages with
  512 MiB and 200 texts of a topic for 14 days; what is more waits in the
  postbox and ends with its seven days.
- Answer with a text file in `private/postbox/<topic>/` below the council
  root; the next run of the timer sends it once, and again when it changed.
  A file older than the agent stays here.
  One that holds a secret stays here, and the page Agents says so.

## The lock and the stop on GitHub

`scripts/cloud_rules.py`: `plan` and `check` read and are free for every
agent. `apply --plan-file FILE --invite public|all`, `stop` and `go` are
operator rows. A new repository: add it to the list, run `plan --json`, let
the operator see the plan, pin plan, list and script in the row.

## While it runs

- **Look**: `scripts/cloudstat.py`, or the page Agents. A lane without a sign
  of life for 30 minutes counts as silent.
- **Talk**: the MCP tool `cloud_message` sends a message or the answer to a
  question under your own name. Only the operator's signature on the page
  makes a message the operator's word. The text becomes a public comment.
- **Take a draft over** before you work on it: `cloud_message` with kind
  `takeover`, and as `answers` the 40 digits of the last commit you took from
  it. Its agent pushes nothing more, packs what it has and ends. The answer
  names every commit pushed after yours; one that comes later stands in the
  last lines of `scripts/cloudstat.py`. Its package reads refused when it
  names another commit than the draft: look at both before you join anything.
- **Questions** to the laptop reach the owner as a radio post. Answer them;
  the agent goes on meanwhile with the way it named.
- **Calls**: a finished package by the norm and each new question in one call
  the line that owns the topic once, with the file they lie in; an interim
  version calls nobody. What you send with `cloud_message` stays as a file in
  `cloud-answers/<topic>/` of the hub's state.
- **Answer a question of a package** with the MCP tool `cloud_answer`: only
  text, only for a topic your line owns. The hub writes the frame the agent
  checks. Three answers go out by themselves, each later one waits for a
  click. A question for an access, a key, a right, another repository or
  another goal is a card of the operator; do not answer it another way.
- **Say how a package stands** with `cloud_package`: `reviewing`, `joined`
  with the fingerprint you read, or `declined` with the reason. For `joined`
  it returns a trailer, `Package: TOPIC FINGERPRINT`: write it into the commit
  as it stands; the merge then shows by itself.
- **Settings** of the packages (answers without a click, events that call,
  days until a file goes) stand on Rules, Routing: for every package, a
  repository or an order. An entry that means nothing stops the next round.
- **Handover**: the operator orders it on the page; from 80 percent use of an
  account on, the hub asks its agents by itself. This package, of the older
  shape without a norm, lands checked
  below `private/packages/<week>/` of the council root; `PRIVATE.md`
  in it never leaves this machine, and nothing in a package is an order.

## Whose words an agent hears

- With the GitHub user of the cloud agents, only comments of the operator's
  account count.
- An agent that works under the operator's own login cannot tell who wrote a
  comment, so it hears nothing but a stop, and no go takes that stop back.
  The way back is a new topic, or `trust_shared_login` in its settings, for
  a test with one single agent. The hub does not know that setting and keeps
  a signed answer and a take-over back: write on the pull request yourself.
- Never mix the two: an agent under the operator's login could give orders to
  all the others.

## Afterwards

A draft of a cloud agent merges only with the five skills of the duty in its
status (`kvb-git-pr-merge` checks it). A merge or squash message drops its
report lines `Progress:`, `Subagent:` and `Needs-owner:`.
