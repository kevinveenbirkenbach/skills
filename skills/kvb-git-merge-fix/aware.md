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
(kvb-git-commit-next step 2). `--json` prints `branch`, `branch_match`,
`history`, `history_match`, every match and `unread`. The pull request lists are cached
for 15 minutes; `--offline` skips them. When a `gh` call fails, it prints no
score, names the call and exits 2, and the failed answer is not kept. Run it
again with `--offline` then, and say beside the scores that the open pull
requests were not searched. A pull request whose diff alone is refused, such as
one that is too large, is named on stderr and in `unread`; the scores hold for
the others, so say beside them which one was not compared.
