# Journal

Each `--message-block` render appends one row to
`scores.jsonl` in the council root that `councilroot.py root` prints: time, origin
remote, top level path, branch, `sha` null, the six values, the block's
digest and the author: the session's name in the rasci register, else its
id, null outside a Claude Code session. The commit table after the commit (`--commit-table <repo> --commit
<sha>`) appends the same row for that repository with the full sha and the
commit time, unless the journal holds one for that remote and sha already;
the hub counts each such row once as a commit. The hub's burndown draws the
rows as overlays and fills a decision option's missing scores only from the
asker's own rows; no gate reads them. A failed
append prints one stderr line and keeps the exit code; a linked council
root or a link, FIFO or other non-regular file at the journal fails it
without blocking, through `nofollow.py` of `kvb-org-organize`; when that
helper or `councilroot.py` is missing or unusable, the line names it. A new council root gets mode
0700, a new journal 0600.

The journal survives a reboot, but another PC starts empty. Refill
it from the blocks in git history, without a model:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/backfill.py --repo <dir>... [--since <rev>] [--labels <file>]
```

It reads every local and origin branch, takes the last block of each commit
message, old labels included, and adds one row without an author per commit
not yet keyed by (remote, sha), so a second run or another clone adds nothing. The branch is
the one whose first-parent line holds the commit, the default branch first,
else the one a merge subject names. An unknown label is reported once and
skipped.
