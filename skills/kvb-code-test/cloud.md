# Tests in a cloud session

Nobody picks a target here and nobody comes back for the rest. Every step of
`SKILL.md` stays, except where a point below replaces it.

## Before the first run

A fresh machine holds few of the project's tools. Run the commands the CI
workflow runs before its tests, so a target fails for the code and not for a
missing program. Without a Makefile or a `test*` target take the runner that
workflow calls, do not ask, and name it in the report.

## Step 2: no selection

- **After every step of your work**: what the change touches. List its files;
  `$base` is the branch your pull request goes to:

  ```bash
  git fetch -q origin "${base:?}"
  git diff --no-renames --name-only "$(git merge-base HEAD FETCH_HEAD)"
  git ls-files --others --exclude-standard
  ```

  No merge base: the clone is shallow, `git fetch --unshallow origin` first.

  Find the tests that load or call these files, and the target that runs them.
  When its recipe takes a filter, pass these tests to it, else run the
  smallest target that covers them.
- **Once at the end**: the whole list of step 1. Leave out an aggregate whose
  parts all run on their own.

## Step 3: one after the other

The queue has nobody to wait for: its `hold` runs the command at once and
returns its exit code. Never run two targets at the same time. At the end go on
past a red one; `$targets` is the list, `$logs` a folder outside the repository:

```bash
for target in ${targets:?}; do
  start=$SECONDS
  make "$target" > "${logs:?}/$target.log" 2>&1 && code=0 || code=$?
  echo "$target: exit $code, $((SECONDS - start)) s"
done
grep -m 20 -nHiE 'skip|not installed|not found|cannot connect' "$logs"/*.log || true
```

A shell call ends after ten minutes: run what takes longer in the background.

## Step 4: what this machine cannot run

Read the lines the last command prints. A target can end with 0 and still have
skipped its work ("not installed - skipped"): that is not a pass. Install what
is missing the way the project does and run it once more. What still does not
run gets a line of its own: target, what is missing (program, Docker daemon,
display, host, secret), the line that says so. The table goes into the
description of the pull request:

| Target | Result | Seconds | Not run here, and why |

## Fix mode

What `fix.md` leaves to the operator stays undone, and the target stays red:
`cloud-agent ask --way "left it red" "<the fix and its minimal diff>"`. A green
fix is a commit on your own branch; uncommitted work is gone with the machine.
