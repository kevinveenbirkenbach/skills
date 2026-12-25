# Hub approval in detail

The `kvb-git-diff` skill reads this file for its placeholders, fallbacks and
the approval's lifetime.

## Placeholders

- `<repo>`: the repository's name.
- `<branch>`: the branch with every `/` as `-`.
- `<base>`: the branch's base.
- `<logs>`: the folder `${CLAUDE_SKILL_DIR}/../kvb-org-organize/scripts/councilroot.py logs`
  prints, `<council root>/logs/<agent>/` (mode 0700), the home of every
  evidence file below. Delete your own files there once the card or task
  citing them is done; `councilroot.py expire-logs` removes what is older
  than 14 days.
- `<table>`: a file under `<logs>` holding the `kvb-check-score` commit table.
- `<pages>`, `<approvals>`: the directories
  `${CLAUDE_SKILL_DIR}/../kvb-org-organize/scripts/councilroot.py dir pages`
  and `... dir approvals` print: the pages in the council root the hub
  reads, the approvals in `~/.local/state/kvb-orchestrator-approvals`, the
  only place `approval.py` accepts a `--replay` store.
- `<id>`: the review id `approval.py request` returns.
- `<gate>`: `pass` or `fail` from step 2; step 4 passes the same value.
- `<message>`: a file under `<logs>` holding the full commit message.
- `<agent>`: your agent name, which inline feedback is posted to.

## The request

The request ships the staged diff; every file MEDUSA's secret rules or an
armour line flag goes by stat only, so the hub shows it on the card. Only a
`pass` review can be approved in bulk or by a rule. Chat links do not open
for this operator, so the `url` goes out as plain text. The MCP tool
`review_request` refuses a call without a commit message, and a card sent
through it binds no diff digest and no parent, so `approval.py commit`
refuses it: a commit card always goes through `approval.py request`, as an
operator row where the sandbox cannot reach port 8737.

A terminal row may run `request` too: its printed line goes to the agent
the same way. To commit through an operator row add `--row <spec.json>`
(`{"slug", "command", "dir", "reason"}` as `operator.py add` takes them,
`{review}` in the command for the review id); approval adds the row and
hands it to the runner, the card stays stamped APPROVED, RUNNING, DONE (or
red with Retry), step 4 is its job. `operator.py add` refuses an
`approval.py commit` row any other way (383).

## Withdraw

Step 5 uses the `withdraw_token` the request printed, via MCP
`review_withdraw` or `approval.py withdraw --port 8737 --review <id>
--reason "<one line>"` (token on stdin or in `--token-file <file>`); the
review then reads `withdrawn`.

## Verify and lifetime

- Step 4 verifies the operator's pinned passkey signature; any exit but 0
  means no commit, and the printed reason goes to the operator.
- `approval.py commit` builds the commit object of the verified tree on
  the signed parent with the signed message from the GLOBAL git config
  only (identity, signing key), so no repository config changes a byte,
  then moves the signed branch by compare and swap: a branch moved since
  the request or the check refuses. The index is left as it is.
- Sandboxed without port 8737: save `review_wait`'s answer under `<logs>` and
  add `--record <file>` to the step 4 call.
- `superseded`: a newer request for the same worktree and branch replaced
  the review.
- A review's approval holds two hours; signed in one Match release with
  other cards, it holds the 15 minutes of that signature. A lapsed one is
  renewed by `Re-approve n and run` on its row, which runs the row again
  while the tree is unchanged.
- A `kvb-org-operator` row chaining `approval.py verify` runs only once
  every review is approved: `operator.py run` skips it until then, and its
  hub card offers `Approve n and run`. An `approval.py commit` row comes only
  with its card (`--row`).
