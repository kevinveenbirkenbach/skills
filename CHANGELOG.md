# Changelog

## [0.6.0] - 2027-01-01

Added:

- Hub: Artifacts shows each package a cloud agent hands in, already checked
- Hub: an agent's owner answers it three times without a click, then by card
- Hub: your answer reaches the agent's session, else its pull request
- Hub: a second card on one subject is refused until its agent read the first
- Hub: OpenProject can take large tasks, requirements, releases; off at first
- Hub: the board shows issues, requirements and packages that wait
- Accounts: the use of the signed-in account is read, with its age
- Cloud: a new setup text brings skills, Quality, scanners and linters
- Cloud: *before_start.py* names an agent or a package you can reuse

Changed:

- Rows: a row is checked before its card: programs, files and pins
- Rows: one that waits for an answer is refused, and says the way out
- Queue: a job without Docker goes on when its Claude window closes
- Queue: a job you moved ahead stays ahead; running reviews stand on top
- Reviews: read only what a rule applies to and remember their answers
- Hub: an agent shows its window's name, the older name in brackets
- Hub: the reason of a card keeps its paragraphs and points
- Accounts: a pin ends when another account signs in
- Security: trivy's database loads only when two servers name one digest
- Security: an accepted finding counts in its own repository only

Fixed:

- Security: trivy's database comes from three servers at once, so faster
- Security: sandboxed scans share one copy when the timer's copy is missing
- Security: a lock nobody gives back no longer stops a scan for good
- Flows: a repository inside a worktree starts no program during a merge
- Postbox: a message of a cloud agent cannot choose where its file lands
- Radio: a message to several agents reaches each of them
- Rows: a pinned file behind *git add* is staged under its own path again
- OpenProject: a long text can be edited, a person can be taken out
- Runner, queue and install say what they could not read or start

Upgrade notes:

- Put *CLAUDE_CODE_AUTO_COMPACT_WINDOW* in *~/.claude/settings.json* first
- Run *make install* with an empty queue; hub and skills belong together
- Reload every open page of the hub once after the install
- All pins of accounts end once with this update
- Cards that are hard to read get a warning for 14 days, then are refused
- Two new timers run: account use every 15 minutes, packages every 2 minutes
- Install *trivy* or stop *kvb-trivy-database.timer*, else its service fails
- Hosts a sandbox needs: *HOSTS* in *kvb-check-security/scripts/trivyfetch.py*
- Without *curl* each scan lets trivy load its own database, which is slow
- Cloud: print a new setup text with *cloud/setup.sh* and paste it, see README

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world)

## [0.5.1] - 2026-12-31

Changed:

- Hub: a page older than the hub says so and signs nothing until reloaded
- Hub: a command card is titled by the first sentence of its reason
- Hub: named links in the reason of a card are links
- Hub: OpenProject is read in parallel; what 200 seconds do not reach stays as it was
- Install: agents compact at 500000 tokens, no longer at 280000, unless you set it
- Security: a new systemd timer keeps the database of trivy fresh, about 150 MB a load

Fixed:

- Hub: saving a work package no longer clears fields you did not touch
- Hub: OpenProject shows work packages again when many projects are ticked
- Hub: a failed OpenProject request no longer drops linked pull requests
- Hub: a failed read no longer removes OpenProject fields from the filters
- Hub: a new OpenProject address no longer shows data of the old instance
- Hub: the OpenProject token button opens the page that exists
- Hub: belts work for people with more than 1000 merged pull requests
- Hub: a menu at the right edge of its button opens inside the window
- Install: writes no compaction size into projects when your user settings hold one
- Security: a scan in a sandbox works again, with the database the timer loads

Upgrade notes:

- Run *make install* with an empty queue; hub and skills belong together
- Reload every open page of the hub once after the install
- To keep compaction at 280000, set it in *~/.claude/settings.json*
- Allow *semgrep.dev* and *metrics.semgrep.dev* for reviews in a sandbox
- Begin the reason of a row with a sentence that can be its title

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world)

## [0.5.0] - 2026-12-30

Breaking:

- Hub: the setting *board.columns* is gone; columns come from the cards
- Hub: where no files show, Run checks a row's named files and may refuse it
- Hub: a merge row stops when the repository's git settings name programs
- Hub: page, diff and pictures of an answered card go after 30 days
- Security: a scan without a usable vulnerability database stops, exit 4
- Review: models of the review edited by hand no longer count

Added:

- Hub: Controls, Notes keeps every version of the agents' notes
- Hub: Controls, Circles says who shares notes; off until you sign it on
- Hub: the board fills the page, folds, and has a limit per column
- Hub: remote agents and subagents have cards on the board
- Hub: a waiting list fills free places of remote agents, Priority first
- Hub: a question shows headings, lists, tables, links and pictures
- Hub: a card shows the disk a row needs, and the passkey signs it
- Hub: a row that waits for GitHub shows its green, running and red jobs
- Hub: an agent can take back or replace its own open question
- Hub: the clock of the queue can be pinned to Home on its own
- Hub: loading and lost connection are shown in the stream
- Hub: two lists say why no remote agent starts and what accounts used
- Queue: short jobs pass long ones through a lane of their own
- Cloud: orders and packages can travel over a sealed postbox
- Autonomy: *kvb-check-autonomy* asks what still works without AI agents
- Plugin: the portable skills are a Claude Code plugin
- Make: *make portable* installs the portable skills for other harnesses

Changed:

- Queue: one waiting job decides for all, so waiting costs almost nothing
- Hub: jobs that ended a week ago move to an archive file
- Hub: a question nobody answered leaves the list after a week
- Hub: agents show under their present name, also in older messages
- Hub: a commit card appears at once when its files were scanned already
- Hub: a file counts as seen only when opened in this window
- Review: one table of models serves every part of *kvb-code-review*
- Release: *kvb-release-cut* works where main takes only pull requests
- Install: third-party tools come in fixed versions with checksums
- Memory: remembered text is data; a permission in a note never counts

Fixed:

- Hub: pages answer faster when the history is long
- Hub: a question sent twice shows one card
- Hub: a row whose files changed comes back with the reason
- Hub: an empty queue page says why it is empty
- Hub: the data view shows jobs again when the file is over 16 MiB
- Hub: the data view shows the newest job first and adds new ones live
- Queue: the alarm of a queue that stands still is not lost
- Install: *kvb-skill-cleanup* names every entry that was never shipped
- Git: *kvb-git-merge-fix* names a failed *gh* call, no empty result

Upgrade notes:

- From 0.3.0: follow the notes of 0.4.0 and the README, Upgrade from 0.3.0
- Install Node.js 22.20 or later; the pinned plugins need Claude Code 2.1.324
- Run *make install* while no row runs; hub and skills belong together
- Set your review models again: Controls, Rules, Routing
- A MEDUSA that is installed already keeps its version
- The first start deletes pages of cards answered over 30 days ago for good
- Sign the chair once in the hub so that the chairman can steer the board
- Approve a row on its Match card when the inbox refuses to run it
- A refused merge row names the git setting; *diff* and *merge* count too

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world)

## [0.4.0] - 2026-12-27

Breaking:

- Skills: *kvb-git-changelog* is now *kvb-release-changelog*
- Skills: *kvb-git-branch-gc* is now *kvb-git-branch-cleanup*
- Skills: *kvb-org-split* is now *kvb-org-parallel*, alias *kvb-org-swarm*
- Skills: *kvb-code-no-comments* and *-no-defaults* are *kvb-code-clean*

Added:

- Hub: the Agent Orchestrator, an optional local page to steer all agents
- Hub: a passkey signs every commit, command, question and rule
- Hub: Match shows open requests as cards, one decision at a time
- Hub: tasks as list, board, Gantt, burn chart, RASCI matrix and 3D graph
- Hub: radio with speech output, voice input and live stations
- Hub: reads tasks from Matrix, GitHub and OpenProject
- Hub: resources page for CPU, memory, disk, heat and their limits
- Hub: Harbour, a 3D galaxy of the work in progress
- Queue: *kvb-org-queue* runs heavy jobs one after another within limits
- Radio: *kvb-org-radio* carries messages between agents, now or later
- Review: *kvb-code-review* checks a change before every push
- Gate: *kvb-check-gate* proves the full test run for one exact commit
- Leaks: *kvb-check-leaks* finds leaked credentials and tracks rotation
- CI: *kvb-ci-tend* wakes the owner of a repository only on news
- Git: new skills for push, pull requests, issues, hotfixes and worktrees
- Release: *kvb-release* leads from the changelog to article and posts
- Night: *kvb-org-drain*, *-suspend* and *-resume* pause and restart agents
- Agents: *kvb-org-route* picks model and effort of every subagent
- Cloud: one setup script brings the skills into cloud agents
- Install: adds the codebase-memory code graph and TokenEconomizer
- Make: targets *unit*, *e2e*, *check*, *budget*, *security* and *cloud*

Changed:

- Commits: approval moves from the chat to a signed card when the hub runs
- CI: *kvb-ci-observe* also watches comments, issues and alerts
- State: the council moved out of */tmp*, so a reboot no longer wipes it
- Resources: the install now sets limits, so heavy commands go to the queue
- Coach: the hourly reminder is off until you switch it on
- Coach: lives at <https://github.com/kevinveenbirkenbach/coach> now
- Coach: *make install* still brings it

Fixed:

- CI: an Ansible error the play tolerates is no longer named as the cause
- Install: Claude no longer lists plugin skills twice
- Register: *kvb-org-rasci* no longer follows a link planted in its place

Upgrade notes:

- First stop every agent: the install refuses while the council is in use
- Then open the sandbox list *allowWrite* in *~/.claude/settings.json*
- Add *~/.local/state/agents-shared* and *~/.local/state/agents-release*
- Without these two paths the install refuses
- Run *make install*; it writes a new council *config.json* with defaults
- Its new folder is *~/.claude/agents-council*; put your old values in there
- The old one was *~/.config/agents-council*; copying the file as it is fails
- Start the agents again
- Delete the folders of old skill names that *kvb-skill-cleanup* lists
- The hub needs Docker; with it, *make install* brings the hub too
- In the hub choose *Register passkey*, then run *make orchestrator-pin*

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world)

## [0.3.0] - 2026-11-03

Breaking:

- Skills: every skill is now *kvb-category-name*; the old names are gone
- Skills: the category *skills* is now *skill*, e.g. *kvb-skill-tune*
- Skills: *kvb-create-feature* is now *kvb-think-gaps*
- Skills: *kvb-skill-dream* is now *kvb-dream*
- Skills: *kvb-skills-shortcuts* and tokens such as *sobu* are gone

Added:

- Org: *kvb-org-rasci* keeps one RASCI/OKR register of every agent task
- Org: *kvb-org-artefacts* tracks images, volumes and worktrees per task
- Org: *kvb-org-wsjf* ranks the register by WSJF from Fibonacci estimates
- Org: *kvb-org-operator* lists every command only the operator can run
- Commit: commit skills show worktree, branch, confidence and risk first
- Transcend: *kvb-transcend* carries session scripts and tests into repos
- Requirements: *kvb-create-requirement* with user story, Mermaid and tests
- Think: *kvb-think-brainstorm* scores options from seven fixed lenses
- Skills: *kvb-skill-compile* turns deterministic steps into scripts
- Skills: *kvb-skill-cleanup* deletes legacy skills that renames left behind
- Dream: *kvb-optimize* runs all nine optimization skills in one pass
- Dream: a GNOME notification recommends */kvb-dream* daily at 17:00
- Coach: *kvb-coach* suggests the next step for mind, body, food and tasks
- Coach: *kvb-coach-meditation* plays alpha-wave music with fractals
- Coach: a short coach note at the first prompt of every full hour

Changed:

- Dream: covers every repository and session, then optimizes and cleans up
- Dream: one hint per agent every 12 h replaces the tune and dream hints
- Tune: *kvb-code-tune* always checks language, framework and recursion
- Cleanup: worktrees are listed by size and integration line
- Coordination: hotfix gates take the next free test slot
- Coordination: an agent may end its own job after 60 min without progress

Upgrade notes:

- Install: run *make install* and restart the agent to load the new names
- Install: run *make install-skills* in each project to drop old copies
- Install: */kvb-skill-cleanup* lists any legacy skill left behind
- Install: the global install enables the *kvb-dream-notify.timer* unit
- Settings: remove *autotune* and *dream* hooks from *~/.claude/settings.json*

## [0.2.0] - 2026-10-31

Added:

- Git: *branch-gc* clears merged branches and worktrees with *pkgmgr*
- Agents: *subagent-model* uses a cheaper model only at 90 % same result
- Agents: *subagent-model* hooks log every spawn and its rated quality

Changed:

- Coordination: never cut a running job or agent short, not even at its cap
- Resources: *watch.py admit* grants test slots only below CPU and RAM limits
- Coordination: a relayer writes an operator rule to shared memory first

Fixed:

- Resources: stop-stage cleanup now skips worktrees where *make* still runs
- Resources: the block hook ignores heavy commands in quotes and heredocs
- Update: *make update* now updates every locked source, not just the first
- Update: *make update* installs for Claude Code only
- CI: *ci-artifacts* signs lint failures by finding, ignores later steps
- Release: *changelog* warns when a workflow on HEAD already failed
- CI: ruff pinned in *pyproject.toml*; local and CI lint now agree

Upgrade notes:

- 0.1.0 was never published (its CI failed); its upgrade notes follow
- Install: restart the agent after *make install* to load skills and hooks
- Resources: *watch.py* needs *~/.config/agents-council/config.json*
- Resources: add *busy_processes* and *load_limits* to that config

## [0.1.0] - 2026-10-30

Added:

- Install: *make install* and *make project* install every locked skill
- Install: enables caveman and ponytail; adds autotune and dream reminders
- Commit: *commit-next* commits a bundle and stages the next one
- Commit: *comments-clean* and *advocate* audit every commit before it lands
- Commit: *confidence* and *break-risk* report measured fix and break numbers
- Coordination: *democracy* elects the first agent to claim work as its owner
- Coordination: *council.py* claims work; a hook blocks edits without a claim
- Coordination: *funnel* keeps agent work in worktrees until it clears 90/5
- Resources: *watch.py* blocks heavy jobs and cleans up before the disk fills
- Cleanup: *cleanup* frees disk space after asking every peer agent
- CI: *triage*, *observe* and *ci-artifacts* with *ci_failures.py* clustering
- CI: *tune* finds speed-ups that never cut logic, coverage or correctness
- Git: *merge-fix* with *find_fix.py* finds a fix on any branch and merges it
- Reasoning: *active-listening* and *dialectic* pin requirements and causes
- Review: *criticize* and *sceptic* give critique hardened by dialectic
- Autonomy: *plan* hands an objective-oriented plan to *robot*
- Quality: *test* runs Makefile targets; *--fix* loops until they are green
- Quality: *refactor*, *no-defaults* and *scope-guard* keep changes lean
- Skills: *autotune*, *autoskill*, *dream* and *essence* improve the skills
- Release: *changelog* writes the pkgmgr release message since the last tag
- Status: *status-matrix* lists everything in flight with its confidence
- Help: *explain* and *help-skills* explain code and the skill set
- Chat: *shortcuts* expands operator tokens such as *sobu* and *socon*
- Security: *medusa* runs the MEDUSA scanner on repos and secret stores
- Docs: the README skill map shows how the skills invoke each other

Upgrade notes:

- Install: restart the agent after *make install* to load skills and hooks
- Resources: *watch.py* needs *~/.config/agents-council/config.json*
