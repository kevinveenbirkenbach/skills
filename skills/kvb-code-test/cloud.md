# Tests in a cloud session

Nobody picks a target here and nobody comes back for the rest. Every step of
`SKILL.md` stays, except where a point below replaces it.

## Before the first run

A fresh machine holds few of the project's tools. Run the steps of the CI
workflow that install them, so a target fails for the code and not for a
missing program. Without a Makefile or a `test*` target take the runner that
workflow calls, do not ask, and name it in the report.

## Step 2: no selection

- **After every step of your work**: what the change touches. List its files;
  `$base` is the branch your pull request goes to, its `.base.ref`:

  ```bash
  git fetch -q origin "${base:?}"
  git diff --no-renames --name-only "$(git merge-base HEAD FETCH_HEAD)"
  git ls-files --others --exclude-standard
  ```

  No merge base: the clone is shallow, `git fetch --unshallow origin` first.

  Find the tests that load or call these files and run them with the smallest
  target that covers them, through its filter when the recipe takes one. The
  other targets wait for the end. Green: commit and push to your own branch.
  Red through your own step: repair it by `fix.md` before the next one. Red
  on the base too: report it and go on.
- **Once at the end**: the whole list of step 1. Leave out an aggregate whose
  parts all stand in that list themselves.

## Step 3: one after the other

The queue has nobody to wait for: its `hold` runs the command at once, plain
`make` does the same. Never run two targets at the same time. At the end go on
past a red one; `$targets` is the list, `$logs` a folder outside the repository:

```bash
mkdir -p "${logs:?}"
for target in ${targets:?}; do
  start=$SECONDS
  make "$target" > "$logs/$target.log" 2>&1 && code=0 || code=$?
  echo "$target: exit $code, $((SECONDS - start)) s"
  [ "$code" = 0 ] || tail -n 20 "$logs/$target.log"
done
grep -a -m 20 -nHiE 'skip|not installed|not found|up to date|nothing to be done' "$logs"/*.log || true
```

A shell call ends after a few minutes: run what may take longer in the
background.

## Step 4: what this machine cannot run

Read what the loop prints: the end of each red log, then every line that tells
of skipped work. A target can end with 0 and still have skipped its work ("not
installed - skipped", "nothing to be done"): that is not a pass. Install a
missing program the way the project does and run the target once more. A Docker
daemon, a display, a refused host or a secret is not yours to add: the result
is then `not run`, neither `pass` nor `fail`. So is a target that deploys or
publishes; do not start it.

The table goes into the description of the pull request, below what stands
there. Everybody can read it: say what is missing in your own words, without a
host, an address, a login or a path.

| Target | Result | Seconds | Not run here, and why |

## Fix mode

What `fix.md` leaves to the operator stays undone, and the target stays red:
`cloud-agent ask --way "left it red" "<the fix in one plain sentence>"`. A
green fix is a commit on your own branch; uncommitted work is gone with the
machine.
