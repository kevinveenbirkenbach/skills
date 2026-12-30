# 441 - Cloud Agents Work With the Same Skills

## User Story

On the laptop every change passes the same checks: review, security, clean up,
legal. In the cloud 17 agents looked for these checks in one night, and the
review ran through for none of them. After this change the skills lie ready
before an agent starts, they work without the laptop, and a pull request only
counts as finished once it names the checks that ran.

As the operator, I want cloud agents to work with my skills and those of the
repository, so that their work is as good as the work on the laptop.

## Decisions (operator-confirmed 2026-12-23, answers `d74c600065de85f4`, `46a31695a67968f2` and `7bdf6b176ad864b4` checked by the coordinator; do not re-litigate)

1. **The important ones first**: review, security, clean up, legal and
   requirement run in the cloud with this change. The others follow as tasks
   for cloud agents.
2. **They come before the start**, from the setup script of the environment,
   in a checked version: the operator's skills and those of the repository.
3. **Duty before every finished pull request**: it names the skills that ran.
   Without them it does not count as finished.

## Decisions of this document (operator-confirmed 2026-12-23, answer `c00f9b982be2fa6a`; do not re-litigate)

1. **A text with checksums instead of a clone**: a cloud session reaches only
   the repositories it was started with, so the clone of 347 fails. The setup
   script names one commit and one checksum over the names and the content of
   all its files, loads them from the public address GitHub offers for that,
   and stops at a difference. This replaces decision 1 of 347. `cloud/setup.sh
   COMMIT ACCOUNT LOGIN OPERATOR` prints the text; a branch or a tag is
   refused, for it can move.
2. **The skills of the repository come from its own checkout**: the first call
   of `cloud-agent` links its folder `skills/`, so their version is always the
   one of the code.
3. **Stand-ins instead of rewritten skills**: the tools of the laptop that
   skills call exist in the cloud under the same names. The queue runs the
   command at once, a radio post becomes a comment, the register keeps its
   entries in the session, and a card or row becomes an open question (437).
   A stand-in for signing, pushing to main or releasing does not exist; such a
   call is refused with the reason.
4. **Every skill says where it runs**: `cloud: true` or `cloud: false` in its
   head. A skill without that line fails the tests, so nobody forgets one.
5. **Fixed tools**: MEDUSA, the clone finder, the markdown check and Quality
   come in one version each, installed once and kept by the environment. A
   tool that cannot be loaded never keeps a session from starting: the setup
   names it, and the skill that needs it prints the same command. Quality is
   such a case until its scanners come without `nix`: its Python package
   alone brings none of them.
6. **The laptop checks the duty**: the merge gate refuses a pull request of
   the cloud user whose status does not name the five skills for its last
   commit, each with its result or the reason why it does not apply.
7. **Changing the version is an act of the operator**: a new text is made from
   a pushed commit and pasted once per account. The page shows which version
   each agent runs.
8. **Four addresses**: the environment lets the setup reach
   `codeload.github.com`, `pypi.org`, `files.pythonhosted.org` and
   `registry.npmjs.org`. Programs a package wants to run while it is
   installed by `npm` stay switched off. The address for packages is a
   variable of the environment, `CLOUD_AGENT_UPLOAD`, and never part of the
   text: who knows it can write there.
9. **Without the skills of others**: `caveman` and `ponytail` shape how an
   agent talks to the operator on the laptop. Their installer loads whatever
   is newest, so the cloud goes without them.

## The skills

| Where | Skills |
| --- | --- |
| Cloud with this change | code-review, check-security, code-clean, check-legal, create-requirement |
| Cloud already | check-break-risk, check-confidence, check-principles, check-score, code-refactor, think-brainstorm, think-criticize, think-dialectic, think-explain, think-gaps, think-listen |
| Task 1, checks | check-ansible, check-efficiency, check-gate, check-leaks |
| Task 2, CI | ci-artifacts, ci-observe, ci-observe-branch, ci-observe-comments, ci-observe-issues, ci-observe-prs, ci-observe-secrets, ci-track, ci-triage |
| Task 3, code | code-scope-guard, code-test, code-transcend, code-tune, create-plan |
| Task 4, GitHub | git-hotfix, git-issue-close, git-issue-solve, git-merge-fix, git-pr-create, git-pr-label |
| Task 5, working alone | help, org-coordinate, org-parallel, org-perform, org-robot, org-route, org-serial, org-swarm |
| Task 6, release texts | release, release-article, release-changelog, release-post |
| Task 7, skills and thinking | agent-optimize, optimize, skill-auto, skill-compile, skill-essence, skill-transcend, skill-tune, think-choice, transcend |
| Laptop only | agent-drain, agent-resume, agent-suspend, agent-workspace, ci-tend, ci-tend-issues, ci-tend-prs, ci-tend-security, cleanup, dream, git-branch-cleanup, git-commit-next, git-commit-no-verify, git-diff, git-flow, git-gc, git-pr-merge, git-push, git-update-branches, git-worktree-cleanup, git-worktree-orphans, git-worktree-up, match, org-artefacts, org-drain, org-matrix, org-operator, org-organize, org-priority, org-queue, org-queue-cleanup, org-queue-estimate, org-radio, org-rasci, org-resume, org-suspend, org-unify, org-update, org-wsjf, release-cut, skill-cleanup, skill-silence |

Every name carries the prefix `kvb-`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧰 A · The set"]
        A1["🏷️ Every skill says where it runs"] --> A2["🧩 Stand-ins for queue, radio, register, cards"]
        A2 --> A3["🔍 Five skills run without the laptop"]
        A3 --> A4{"🧪 Run in an empty container green?"}
        A4 -- "🔴 no: fix" --> A2
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🌐 B · The environment"]
        B1["🧾 Setup text: commit, checksums, tools"] --> B2["📋 Operator pastes it once per account"]
        B2 --> B3["🧑‍🚀 Test agent lists the skills and runs the review"]
        B3 --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> C1["☁️ C · Seven tasks for cloud agents"]
    C1 --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### The set

- [x] A test names every skill whose head does not say where it runs.
      Proof: `cloud_skills/test_real_set.py`, `test_every_skill_says_where_it_runs`.
- [x] The setup text installs exactly the skills marked for the cloud, the
      stand-ins and the rules. Where a program of the laptop runs in the
      cloud as it is, like the register, `carry` in `cloud/cloud.json` brings
      it along instead of a stand-in. A file names a tool or a path of the
      laptop only where `cloud/cloud.json` allows that file that name, and an
      allowance no file needs stops the installer.
      Proof: `test_real_set.py`, `test_every_marked_skill_arrives_with_all_its_files_but_the_excluded_ones`;
      `test_cloud_install.py`, `test_a_carried_file_comes_without_its_skill` and
      `test_an_allowance_nothing_needs_stops_the_installer`.
- [x] One changed byte in one loaded file stops the setup before anything is
      installed.
- [x] The setup ends within five minutes on a machine of the cloud's size, so
      that the environment keeps it.
      Measured on 2026-12-28 in a cloud session with four cores and an empty home: 13 seconds,
      exit 0, 58 skills.

### The five skills

- [ ] In an empty container without hub, queue and register the review runs
      from its target to its verdict on a branch with a planted bug, and
      names the bug.
- [ ] Security, clean up, legal and requirement each run to their result in the
      same container.
- [ ] None of them stops for a question; each open question stands in the
      status with the way taken.

### The duty

- [x] `cloud-agent finish` refuses while one of the five is missing for the
      last commit, and names it.
      Proof: `test_cloud_agent.py`, `test_the_end_needs_a_clean_pushed_tree_and_the_five_skills`.
- [x] The merge gate on the laptop refuses the same pull request.

### The other skills

- [x] Seven task texts stand ready, each with its own folders, at most
      6,144 bytes and a check that proves it done.
- [x] A text for GitHub leaves a cloud session only by `cloud-agent publish`,
      which refuses a key, a token and a mail address; without that tool
      nothing is published.
      Proof: `test_cloud_publish.py`, `test_a_text_strangers_may_not_read_is_never_published`;
      `test_cloud_agent.py`, `test_a_key_never_reaches_a_comment`.
- [x] `cloud-agent` takes every call exactly as a page of a skill writes it.

### Tests

- Unit:
  - [x] Heads, setup text, checksums, each stand-in, the duty.
        Proof: `cloud_skills/`, `test_cloud_setup.py`, `test_cloud_install.py`, `test_cloud_agent.py`.
- Integration:
  - [ ] The setup text in a fresh Ubuntu 24.04 container, then the five skills.
- E2E:
  - [ ] The test agent of 442 lists the skills and finishes with all five.
