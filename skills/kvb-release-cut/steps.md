# A release where the branch takes only pull requests

`cut.py row` prints `closed`, which says why the branch takes no direct push,
and `steps`, for a `pkgmgr` of the `two_steps` version in `pin.json` or later.
Take the steps in order, keep the document until the last one is done, and add
a row only when its turn comes.

1. `prepare`: its row verifies the attested tree as the row in one step does,
   then writes the version and its changelog entry on the new branch `from`
   and stages them. It pushes nothing.
2. `pull request`: commit what is staged, nothing else, and open the pull
   request from `from` into `into` with `kvb-git-pr-create`.
3. `merge`: `kvb-git-pr-merge`, with no other change on `into` since the audit.
   Then check `into` out in the root and pull it.
4. `finish`: its row tags the merged commit with `pkgmgr release --finish` and
   ends as the row in one step does. A commit or a change after the audit
   stops it: only the version, the changelog entry and this message may lie
   between the attested tree and the merged one.
