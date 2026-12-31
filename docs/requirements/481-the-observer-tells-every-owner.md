# 481 - The Observer Tells Every Owner What Is Open

## User Story

As the operator, I want one program that looks over all repositories of both accounts and
tells each agent what is open in its own, so that nothing is overlooked and no agent spends
tokens on looking.

Evidence: on 25 December each line still looked by itself, and the timer of `kvb-ci-tend`
knew four repositories of about 143. The program `observe.py` of EOC does it since then: its
first message to Skills named five open points in one line.

## Decisions (operator-confirmed 2026-12-25, answers `aa708c99a6aaef5e` and `0f7a09dfebd0d63f` checked by EOC, and chat with EOC; do not re-litigate)

1. **All repositories of both accounts, every 60 minutes**, core every ten
   ([466](466-a-repository-is-watched-and-the-right-line-is-told.md)): issues, comments on
   pull requests, security notices and failed runs.
2. **No model looks.** A program finds, compares and tells; an agent only reads its news.
3. **A skill of its own and a part of the hub.** It takes the place of the timer of
   `kvb-ci-tend` and runs without an open session. This replaces decision 1 of the agent in
   466.
4. **Each owner is told once.** The owners stand in a table from the start; what nobody owns
   goes to the chairman, who solves or hands it on.
5. **Four classes of work**, releases with one of their own.
6. **A page "Open points" in the hub**, by agent and class, with links.
7. **Security notices of the private account too**, as soon as the login that asks may read
   them.
8. **Old branches of finished cloud agents as a list**: only what the operator ticks is
   deleted.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **Two programs become one.** The rules of 466 on what counts as open, who is told, no
   foreign sentences and the names of runs hold for all repositories. `observe.py` brings the
   table, the classes and the bundling. `kvb-ci-tend-prs`, `-issues` and `-security` stay:
   they say what the called agent does.
2. **The classes**: P0 a red default branch, a major security notice or a breaking fault; P1
   what a release waits for; P2 a red run or an open comment on a pull request; P3 the rest.
   P0 is a call, everything else a post. An open comment on a hotfix pull request stays a
   call, as in [466](466-a-repository-is-watched-and-the-right-line-is-told.md), although an
   open comment is P2 (issue 94).
3. **One table**: `owners.json` moves into the settings of the hub, with owner per
   repository and per pull request and with words that point to a domain.
4. **What cannot be seen is said**: forks, archived repositories and those whose notices the
   login may not read stand on the page with the reason.
5. **A security notice shows its number and class only**, on the page and in a message.
6. **It spares GitHub**: at most a tenth of the hourly limit, and when GitHub refuses, the
   last list stays with its age.
7. **A branch is offered for deletion** when its pull request is merged or closed, no open one
   builds on it and nothing was pushed for seven days. The row that deletes compares the
   commit again and skips a branch that moved.
8. **The programs of EOC run on** until this is installed, then they go, so that nobody is
   told twice.

## Added on 27 December 2026 (by EOC, not yet confirmed by the operator)

1. **One repository, one call per round.** However many notices a repository has, a round
   sends at most one bundled call for it, with the counts by class and the command that lists
   them. On 27 December the first full scan of this repository brought 7045 notices, and the
   timer of 206 sent about 700 calls in four minutes, which pushed the messages of the other
   agents out of the radio.
2. **A style rule wakes nobody.** Notices of style rules count on the page only.

## Added on 28 December 2026 (from the review of pull request 135, not yet confirmed by the operator)

1. **Bundling names no channel.** The one call for a repository of 27 December means one
   bundled message for each channel. The class says how it goes out: P0 as a call, P1, P2 and
   P3 together as a post. Thousands of notices without a P0 among them are one post.
2. **Several owners of one repository.** When its points belong to more than one owner by
   the one table, each owner gets the bundle of their own points. Urgent points of two
   owners are therefore two calls, one to each.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔭 A · Look"]
        A1["⏱️ Timer without a session"] --> A2["🐙 Both accounts: issues, comments, notices, runs"]
        A2 --> A3["🗂️ Owner and class"]
        A3 --> A4{"🧪 Same points as observe.py and 466?"}
        A4 -- "🔴 no: fix" --> A2
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["📣 B · Tell"]
        B1["✉️ One bundle per owner and channel"] --> B2["🖥️ Page: open points"]
        B2 --> B3["🧹 List of old branches"]
        B3 --> B4{"💬 Operator feedback?"}
        B4 -- "✏️ changes" --> B2
    end
    B4 -- "👍 fits" --> D1["🏁 Old timer and programs go"]
```

## Acceptance Criteria

### Look

- [ ] A new issue, comment, security notice or red run in any repository of both accounts is
      told within 60 minutes, in core within ten; a notice of a style rule only counts on
      the page.
- [ ] The timer runs after a restart of the computer without an open session.
- [ ] A repository the login may not read stands on the page with the reason.
- [ ] A round over 150 repositories stays below a tenth of the hourly limit of GitHub.

### Tell

- [ ] A point, but no notice of a style rule, is told once to its owner; a second round with
      the same state tells nobody.
- [ ] A point without an owner reaches the session that holds the office of chairman.
- [ ] The most urgent class stands first, and one round sends an owner at most one call, which
      holds P0 only, and one post with the rest.
- [ ] Urgent points of one repository that belong to two owners reach each of them in a call
      with their own points only.
- [ ] No message and no line of the page holds words from a comment, a title or a notice.
- [ ] A repository with several thousand new notices causes one bundled message per owner and
      channel in a round, a call for P0 and a post for the rest, and it names how many there
      are.
- [ ] A round that is stopped halfway tells nobody the same point again in the next round.

### Page

- [ ] "Open points" filters by agent and class with the keyboard alone, and every point is a
      link that opens in a new tab.
- [ ] A point leaves the page with the first round after GitHub shows it settled.
- [ ] The page says how old its data is.

### Old Branches

- [ ] Only a branch the operator ticked is deleted, and one that moved since then is skipped
      and named.
- [ ] A branch with an open pull request never stands on the list.

### Change of the Old Way

- [ ] After the installation one timer looks at GitHub, not two, and no point known before is
      told again.

### Tests

- Unit:
  - [ ] Owner by table, pull request, domain and chairman; each class; a point told, settled
        and opened again; a refused and an empty answer of GitHub.
- Integration:
  - [ ] Two rounds against a stand-in for GitHub with 150 repositories of two accounts.
  - [ ] A deletion of three ticked branches of which one moved.
- E2E:
  - [ ] The page at three widths, light and dark, with 200 points.
