# A plan in a cloud session

Nobody gives a go here. The plan goes into the description of your pull
request, each item with its proof, and the work starts at once. Every step of
`SKILL.md` stays, except where a point below replaces it. A skill named there
that is not installed: do its step by hand.

- **Step 1, no interview.** Take the answers from the task text, the code and
  the history. For a question that stays open take the way that can be undone,
  write it down and go on; the call returns at once, and an answer comes later
  through `cloud-agent read`:

  ```bash
  cloud-agent ask --way "<way taken>" "<question>"
  ```

  Both texts are one line in your own words, at most 500 characters, without
  a backtick, a `$` or a double quote. Only what the owner alone decides gets
  `--operator` with one word: `money`, `access` (rights, passwords), `delete`
  (what others made), `public-name` (public under the owner's name) or `risk`
  (legal, security).

- **Step 3, no code graph.** Without its tools read with grep and `git log`.
- **Step 6, the pull request is the register.** It outlives this machine.
- **Step 7, no stop.** Write the plan as below, then go on with step 8. Only a
  task that asks for the plan alone ends here.
- **Step 9, your own loop.** Run, observe, fix, until every proof holds. Tick
  an item when its proof ran, never before, and write its result beside it.

## The plan in the description

Read the description into `$plan`, a file outside the repository. What comes
out is the number of the pull request. A shell forgets its variables, so set
`plan` and `number` in each call that uses them. Without a pull request the
call ends with that reason: push the branch, open a draft, then read again.

```bash
branch=$(git branch --show-current)
number=$(gh api --method GET "repos/{owner}/{repo}/pulls" -f state=open -F head="{owner}:${branch:?no branch is checked out}" --jq '.[0].number // empty')
gh api "repos/{owner}/{repo}/pulls/${number:?this branch has no open pull request yet}" --jq '.body // ""' > "${plan:?}.old" && cp "$plan.old" "$plan" && echo "$number"
```

Put the plan into the section `## Plan` of that file, at its end when there is
none yet, and leave every other line as it is, others write there too:

```markdown
## Plan

Objective: <end state, true or false>. Proof: <command or observation>.

- [ ] 1. <outcome>. Proof: <command or observation>.
- [ ] 2. <outcome>. Proof: <command or observation>. Needs 1.

Out of scope: <what stays undone, and why>
Assumptions: <what the plan rests on>
Open questions: <question, way taken>
```

Then write it back, and do both again at every tick. Everybody can read it: an
unfixed security hole goes only into `PRIVATE.md`, the file of the hand-over
package that never reaches GitHub. When the call says `differ`, somebody wrote
in between and nothing was sent: read again and put your change into the new
text.

```bash
gh api "repos/{owner}/{repo}/pulls/${number:?}" --jq '.body // ""' | cmp - "${plan:?}.old" && gh api --method PATCH "repos/{owner}/{repo}/pulls/$number" -F body=@"$plan" --jq .html_url
```

## What stays undone here

Every item is one commit, pushed to your own branch at once: this machine and
all it holds are gone after the session. A push to another branch, a merge, a
tag, a release, a publication, a deploy, a change of settings, rights, secrets
or another repository are not yours, also when the task asks for one: prepare
it up to that step and name the step in one line under "Out of scope".
