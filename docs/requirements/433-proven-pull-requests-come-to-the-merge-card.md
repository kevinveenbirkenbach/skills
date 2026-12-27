# 433 - Proven Pull Requests Come to the Merge Card

## User Story

A fix waits in a pull request. The job that runs exactly this fix passed an
hour ago, but forty other jobs still run and one is red because its runner
died. Today the fix waits for all of them and holds the runners; after this
change a script finds the proof, puts the pull request on one card with all
others that are proven, and stops the leftover jobs after the merge.

As the operator, I want every pull request whose change is proven on one card,
so that good work lands early and the runners become free.

## Decisions (operator-confirmed 2026-12-22 with card `ec8af994eb4c6ef0`; do not re-litigate)

1. **Proven is enough**: a job that really ran the changed code and passed on
   the exact head commit makes a pull request ready for the card, also while
   other jobs run or are red for another reason. Rejected: waiting until every
   check is green, which holds the runners for hours.
2. **The script finds the proof**: it maps the changed files to the passed
   jobs whose log shows that code running. A line
   `Proof: <job> | <text of its log>` in the pull request may name it, and the
   script checks that line like its own find. A named proof that is not in the
   log counts as none.
3. **A lost runner counts neither way**: a job whose runner went away proves
   nothing and blocks nothing. A failure with another cause than the pull
   request gets one issue per cause, without asking.
4. **A comment weighs what it says**: Major or worse blocks until it is fixed.
   Minor ones of a proven pull request go into one issue and are fixed in a
   separate pull request; without a proof they are fixed in the pull request
   itself. This holds for CodeRabbit, Quality, code scanning and every other
   review tool alike. A comment whose weight the script cannot read counts as
   Major, and so does every open comment of a person.
5. **One card for all repositories**: a tick per pull request, never one card
   each. A new round replaces the card that still waits.
6. **Every 30 minutes, without AI**: the host timer collects the facts. An
   agent is called only when the card would change, and only sends what the
   script wrote.
7. **Leftover jobs stop after the merge**: only runs of the merged head
   commit, never a run of the target branch.
8. **The tick is the approval**: the card says when a tick merges past checks
   that still run or are red. The signed row asks for the facts again and
   merges exactly the commit the card named, or says why not.
9. **Foreign text stays text**: titles, comments and logs are cut to one line
   and escaped. A pull request of a stranger, one from a fork and one that
   changes a workflow file or the proof rules never comes up as proven; the
   card lists it for a look. Rejected: trusting the job names of such a pull
   request, because it writes them itself.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Rules of the operator"] --> P2{"✅ Card confirmed?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔎 A · Facts, every 30 minutes"]
        A1["📥 Checks, logs, comments"] --> A2{"🧾 Proven on this commit?"}
        A2 -- "🔴 no" --> A3["🛠️ Fix in the pull request"]
        A2 -- "🟢 yes" --> A4{"💬 Major comment open?"}
        A4 -- "🔴 yes" --> A3
        A4 -- "🟢 no" --> A5["🗂️ Issues for other causes and minor comments"]
        A5 --> A6{"🧪 Tests green?"}
        A6 -- "🔴 no: fix" --> A1
    end
    A6 -- "🟢 yes" --> B1
    subgraph B["🖊️ B · Merge"]
        B1["🃏 One card, a tick each"] --> B2["🔁 Row asks again, merges that commit"]
        B2 --> B3["🧹 Stop leftover jobs"]
    end
    B3 --> BF{"💬 Operator feedback?"}
    BF -- "✏️ changes" --> A1
    BF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Proof

- [x] A pull request whose changed role ran in a passed job is proven, with
      the job's link and the log line, while other jobs still run.
- [x] A passed job that never ran the changed code is no proof.
- [x] A `Proof:` line is accepted only when that job passed on the head commit
      and its log holds the text.
- [x] A new push takes the proof away until a job of the new commit passes.

### Failures

- [x] A job whose runner was lost neither proves nor blocks.
- [x] Two pull requests with the same failure of another cause lead to one
      issue that names both, and a second round opens none.
- [x] A failure in the changed code keeps its pull request off the card.

### Comments

- [x] An open Major comment keeps a proven pull request off the card, a Minor
      one does not.
- [x] The minor comments of one pull request stand in one issue; each is
      answered with its link.
- [x] A comment without a readable weight and an open comment of a person
      block.

### Card

- [x] One card lists the proven pull requests of all registered repositories,
      each with its proof, the jobs it does not wait for and its risk.
- [x] A required check that was skipped or never started stands on the tick by
      name; such a tick is not recommended, and its row merges past no other.
- [x] A round without a change calls no agent.
- [x] A tick merges only the named commit into the named branch; after a new
      push or with another target it merges nothing and says so.
- [x] A draft whose merge fails for any reason, also a silent GitHub, is a
      draft again.
- [x] After the merge the runs of that commit are cancelled and the runs of
      the target branch go on.

### Safety

- [x] A pull request from a fork, of a stranger, or with a changed workflow
      file or proof rule is listed for a look and never ticked as proven.
- [x] Text from GitHub never reaches a shell, a link or markdown unescaped.

### Tests

- [x] Unit: `tests/test_merge_routine.py` with stand-ins for GitHub; a
      negative control per rule.
- [x] Integration: a round over two stand-in repositories writes one card and
      the issues; the row merges one of them.
- [x] E2E: n/a: no page changes; the card is the decision card of 414.
