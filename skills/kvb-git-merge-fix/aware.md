# aware.py: branch and history awareness

`aware.py` scores a staged change against every ref of the last year, the
sibling worktrees and clones and the open pull requests of origin and
upstream, from one SQLite index per repository (`AWARE_DB`, default
`<council root>/aware.sqlite3`, keyed by the root commit, so every clone and
fork shares it):

```bash
${CLAUDE_SKILL_DIR}/scripts/aware.py score [--subject '<planned subject>'] [--offline] [--json]
${CLAUDE_SKILL_DIR}/scripts/aware.py index
```

It prints 🌿 Branch and 📜 History, 0 to 100 each, with the worst match:
the same patch elsewhere (twin), a similar new file or path, similar content,
a file in an open pull request, a revert or re-apply, a re-add of a deleted
file, churn, a repeated subject. Below 80 is a stop for the caller
(kvb-git-commit-next step 2); `kvb-check-branch` and `kvb-check-history` say how
to judge a match. `--json` prints `branch`, `branch_match`,
`history`, `history_match` and every match. The pull request lists are cached
for 15 minutes; `--offline` skips them.
