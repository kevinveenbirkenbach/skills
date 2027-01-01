# The five steps of a cloud agent

Keep them in this order for every package with the state `ready`. The line
that ordered it reads and checks the package again; what you prove here it
does not have to look for.

Unpack the skills once, at exactly the commit your order names. `<skills>`
below is that folder, `<base>` the commit your work starts from:

```bash
mkdir -p /tmp/skills
curl -fsSL https://codeload.github.com/kevinveenbirkenbach/skills/tar.gz/<commit> | tar -xz -C /tmp/skills --strip-components=1
```

Read `cloud.md` of a skill where it has one, else its `SKILL.md`. Hooks,
queue, radio, hub, cards and pushes belong to the laptop: leave them out.
Where a page speaks of a draft pull request or calls `cloud-agent`, write
the result into `EVIDENCE.md` instead.

## 1. Requirement

Write or change the document your order names under `Requirement:`: the goal,
the decisions with the one who took them and where that stands, one box per
criterion that a command can prove. With `none`, go on.

## 2. Build

Small commits. Every new behaviour gets a test that fails without it.

## 3. Check

- **static**: every command under `Static:`. When one is red, run it on
  `<base>` too: only what is red there as well is not yours, and you name it.
- **quality**: `python3 <skills>/skills/kvb-code-clean/scripts/clean_cloud.py
  --repo . --base <base>`. When a workflow of the repository pins another
  version of `quality`, run that one as well. Never `--staged` alone, it
  misses copied code.
- **medusa**: when `~/.cloud-ready.json` names it under `installed`, call that
  one. Otherwise install it into an environment of its own, since on `PATH`
  it hangs some tests. Scan each folder that holds a change of yours whole:

  ```bash
  python3 -m venv /tmp/medusa
  /tmp/medusa/bin/pip install --require-hashes --only-binary=:all: --requirement <skills>/skills/kvb-check-security/scripts/cloud/medusa.txt
  /tmp/medusa/bin/medusa scan <folder> --format json -o /tmp/medusa-report --no-cache
  ```

- **lenses**: each by a fresh subagent that does not know your reasons:
  `kvb-check-principles` for architecture and design, `kvb-code-review` for
  bugs, security and standards, `kvb-check-legal`, `kvb-check-break-risk`.
  When a page for people changes, one more looks at it with pictures at 390
  and 1280 pixels.

Repair what is true, commit, check again. Set no waiver, accept no finding
and reword no code only to silence a tool: a false alarm is listed with its
reason, and the line judges it. What `medusa` or the security lens finds stands
in `PRIVATE.md` only, a false alarm too, as you may err; `EVIDENCE.md` gets the
count.

## 4. Package

Hand in by `package.md` with `checks` and `e2e` in `package.json`:

| Field | Words |
| ----- | ----- |
| `checks.static`, `.quality`, `.medusa`, `.lenses` | `passed`, `failed`, `not run` |
| `e2e` | `not run`, `running`, `passed`, `failed`, `line`, `none` |

- `passed` means nothing red is left that is yours. What was red on `<base>`
  too and each false alarm of `static` and `quality` stand in `EVIDENCE.md`
  with their reason; `failed` is what you could not repair.
- A check that did not run is `not run`, never `passed`. `not run`, `line`
  and `none` need a line in `EVIDENCE.md`: `medusa: not run, no network`.
- With something `failed` the package is `working` or a `proposal`.
- `tests.skipped` counts the tests that were skipped: they prove nothing.
  More `failed` than `failed_before` is not `ready`.

## 5. End to end

- `Minutes:` below 60 and your machine can do it: hand in with `running`,
  run the command under `E2E:`, stop it after 60 minutes, repair, repeat
  step 3 for what you changed, then hand in the next version with the result.
- Your machine cannot do it, for want of Docker or memory: `line`, with the
  reason. Look for no way around it and write no weaker test.
- The run was stopped after 60 minutes: `line`, with how far it came.
- `Minutes:` 60 or more, or `unknown`: `line`. `E2E: none`: `none`.

A command of this page that does not work goes into `LESSONS.md`.
