# Push row arguments

- `<sha>` and `<tree>` are the `git rev-parse HEAD` and `HEAD^{tree}`
  output of step 3.
- `<url>` is the literal URL `git remote get-url --push <remote>` prints
  once now; the row, and so the card, shows it, never a remote name the
  worktree's config resolves. It must be an ssh URL (`git@host:owner/repo.git`):
  the push runs without a credential helper, so an https URL is refused.
- `<remote-head>` is the full id `git ls-remote <url> refs/heads/<branch>`
  prints now, fetched into the worktree.
- For a branch the remote lacks, add `--new` and name the head of another
  remote ref the branch starts from (the push reads the remote with `git
  ls-remote` and refuses any other), and record every commit for this
  branch: a ledger commit made for another branch or repository refuses the
  push.

## What the push guards

The push runs from a fresh bare repository that borrows the worktree's
objects, refuses a commit of another tree, and uses only ssh or https, no
hook, credential helper, global or repository config, with
`--force-with-lease` on `<remote-head>`. Every commit after `<remote-head>`
must be one `approval.py commit` or a granted commit ask recorded, in one
line with one parent each, signed by the operator's global signing setup; a
merge or any other commit refuses the push.
