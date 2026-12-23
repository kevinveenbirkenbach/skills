# In a cloud session

The table of hotfixes lives on the laptop, so every verb of `hotfix.py` exits
2 here, and nothing is recorded, announced, merged or stopped. One question is
left, and it comes before any triage of a failure: has the base repaired it
since this branch started?

1. **Base**: `gh api 'repos/{owner}/{repo}/pulls?state=open&head={owner}:{branch}'
   --jq '.[].base.ref'` names the branch your pull request goes into; `gh`
   fills in the braces itself.
2. **Look**, with the line of the log that names a test, file or message, not
   the summary below it:

   ```bash
   ${CLAUDE_SKILL_DIR}/scripts/repairs.py --line '<failing log line>' --base <base>
   ```

   It fetches the base and lists its commits this branch lacks that touch what
   the line names, most hits first. Exit 1: none does. Exit 2 says what to
   repair, such as the command that completes a shallow clone. Is the broken
   function not in the line, add `--term <name>`. Several failures: one call
   and one verdict for each.
3. **Judge** each one by `git show <sha>`, a hit is only a lead: it repairs
   the same failure when its diff changes what makes the line appear. Proof is
   the failing test at two more commits, each in `git worktree add --detach
   <new folder> <commit>`, removed after with `git worktree remove <new
   folder>`:

   | `git merge-base HEAD origin/<base>` | `origin/<base>` | Meaning |
   | --- | --- | --- |
   | red | green | the base has repaired it since |
   | red | red | nobody has repaired it yet |
   | green | green | this branch broke it itself |
   | green | red | broken here and, since, on the base too |

4. **Name them** and end:

   | Commit | Subject | Same failure | Proof |

   Build no second repair for a failure a listed commit repairs. Bringing the
   commit over is a step of its own, by the `kvb-git-merge-fix` skill and only
   on your own branch. A failure without a match is yours or still open: name
   it beside the table and go on with its triage.
