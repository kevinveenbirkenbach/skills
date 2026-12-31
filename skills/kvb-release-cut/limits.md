# Limits

- `cut.py` refuses an attestation whose tree, range (from the tag's
  commit), profile, budget or upstream differ from the request, any
  unknown key or non-integer count, and one from an install off the pin.
- `cut.py` refuses a repository whose local config or attributes name a
  program git would run (filters, drivers, hooks, credential helpers,
  includes, URL rewrites); clear them, never work around the refusal.
  Its git ignores `/etc/gitconfig`, and submodule state is not checked.
- Manifests in `.claude-plugin` that link a release need the new tag before
  the audit: settle the bump, run the repository's own step (`make plugin
  TAG=vX.Y.Z` in skills) and commit. `cut.py` refuses every other tag.
- The linters medusa starts come from your PATH and are not hashed. Folders
  of the audited repository are left out; a link you keep elsewhere to a
  program inside it, such as in `~/.local/bin`, still counts as yours.
- A pkgmgr below the `pin.json` minimum stops `cut.py row` before the row
  and names the version: its update is an operator row too.
- pkgmgr is the operator's own tool: the row shows its resolved absolute
  path, but its install, often a user-writable venv, is not hashed.
- A push that lands between `verify` and pkgmgr's own fetch still ships,
  and the row then ends with 1; only a pkgmgr `--expect-tree` option closes
  that window.
- The row counts only the release it was signed for: the newest `vX.Y.Z` tag
  in the history of the attested commit plus the bump, on the one commit
  after it, with the row's message in the tag. That commit changes only
  files pkgmgr writes: a changelog, and in any other one the version alone.
  Another version, message or commit ends it with 1 and is named, also when
  it was there before the run.
- What follows `%changelog` in a spec file is not compared after a release in
  one step, so keep its other sections above. A version in a Python module
  counts only in an `__init__.py`; from any other module the row ends with 1
  after its release.
- The finish row compares a merged release byte for byte with what pkgmgr
  writes; only the day and the author of an entry are free. It refuses a
  `flake.nix` in which the version of the project was not the last release's
  or where pkgmgr raised that of a dependency, and a `CHANGELOG.md` that has
  text but no heading: correct those before the audit.
- `cut.py row` asks GitHub alone, about the branch that is checked out and
  the repository its remote is fetched from; other push addresses are not
  asked, and a remote on another server gets the row in one step. A protection that only forbids a force push counts as closed too:
  the four steps work there as well.
- Where a branch closes after its row was printed, that row ends with 0 once
  the tag is out; the release commit still needs its pull request. Merge it
  with a merge commit before the next release: a remote release tag outside
  the history stops the row before pkgmgr, which would count on from it, and
  a squash or rebase leaves the tag outside for good.
- The finish row counts a merge commit, a squash or a rebase of one commit
  right after the attested commit. A pull request that ever held a file no
  release writes is refused, also when a later commit took it back, and so
  is a commit that reached the branch first: audit the new tree then.
- Both rows of the steps pin the skill as it was installed when they were
  printed. After an update of the skills in between, the finish row refuses;
  install the earlier commit for it.
- Version files ahead of the newest tag make pkgmgr cut a higher version, so
  the row ends with 1 after that release; only a first release may start
  from them.
- The interpreter and node digests and the quality package root in
  `pin.json` are host-specific; a null digest refuses until it is pinned.
- The row's `$'...'` message needs bash or zsh as the operator's shell.
- The row never uploads a package (`--no-publish`): the repository's CI
  publishes from the tag, and a repository without such a job publishes in
  its own operator row.
