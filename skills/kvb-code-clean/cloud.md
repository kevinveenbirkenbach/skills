# Cleaning in a cloud session

The `kvb-code-clean` skill reads this file when `CLAUDE_CODE_REMOTE=true`. A
cloud agent commits all the time, so the change is the whole branch: every
line added since its base, committed or not, new files included.

## Run, repair, run again

1. Run `python3 scripts/clean_cloud.py --repo <dir> --base <ref>` of this
   skill, `<ref>` being the branch the pull request goes to, such as
   `origin/main`. It runs the four steps of `SKILL.md` and prints each hit
   with file and line, then one table and the line to run next.
2. Repair every hit in the code: comments by `comments.md`, defaults by
   `defaults.md`, the rest by "What to judge" in `reference.md`. Then run the
   script again, until no hit is left.
3. A step that reads `open` did not run. Run the command printed after
   `run:`, then the script again. The other steps have run and their hits
   count already.
4. Judge what no script sees: the other lenses of `kvb-check-principles` and
   the repository's own comment lint.
5. Run the last line the script printed, `cloud-agent skill kvb-code-clean
   clean|open "<counts>"`. `clean` means that no hit is left and every step
   ran, exit 0. Exit 1 is hits left, exit 2 a step that did not run.

Never get to `clean` another way: no waiver, no higher limit, no nearer base,
no file moved out of sight.

## What stays open

Write a hit down as open only when you may not change it:

- a comment of one of the three kinds `comments.md` allows, or a default whose
  comment meets the bar of `defaults.md`: the script lists both, because it
  cannot judge them;
- a repair outside the files of your task, or one that would change behaviour
  the task did not ask for;
- a step whose command after `run:` failed too.

One line each in the report and the pull request: file and line, the hit, why
it stays, who decides. Where the owner has to decide, ask with `cloud-agent
ask --way "<way taken>" "<question>"` and go on; never wait for the answer.

## What the machine needs

- `ruff`, `lizard` and `jscpd` on `PATH`; the script prints the install of a
  missing one.
- `quality` at `$HOME/.nix-profile/bin/quality` with the scanners it calls.
  The install the script prints brings all of them. The Python wheel brings
  none and ends with `missing tool: <name>`; `quality doctor` lists them.
- quality's vulnerability database: 5 GB of disk, half a minute to load, and
  refused after 7 days. `scripts/load_quality_db.sh` loads it.
- The history down to the merge base. A shallow clone stops with exit 2 and
  the `git fetch` that brings it.
