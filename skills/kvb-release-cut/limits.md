# Limits

- `cut.py` refuses an attestation whose tree, range (from the tag's
  commit), profile, budget or upstream differ from the request, any
  unknown key or non-integer count, and one from an install off the pin.
- `cut.py` refuses a repository whose local config or attributes name a
  program git would run (filters, drivers, hooks, credential helpers,
  includes, URL rewrites); clear them, never work around the refusal.
  Its git ignores `/etc/gitconfig`, and submodule state is not checked.
- A pkgmgr below the `pin.json` minimum stops `cut.py row` before the row
  and names the version: its update is an operator row too.
- pkgmgr is the operator's own tool: the row shows its resolved absolute
  path, but its install, often a user-writable venv, is not hashed.
- A push that lands between `verify` and pkgmgr's own fetch still ships;
  only a pkgmgr `--expect-tree` option closes that window.
- The interpreter and node digests and the quality package root in
  `pin.json` are host-specific; a null digest refuses until it is pinned.
- The row's `$'...'` message needs bash or zsh as the operator's shell.
- The row never uploads a package (`--no-publish`): the repository's CI
  publishes from the tag, and a repository without such a job publishes in
  its own operator row.
