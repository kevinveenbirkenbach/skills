# Keep forks level with their upstream

`${CLAUDE_SKILL_DIR}/scripts/forks/cli.py` needs `python3`, `git` 2.40 or
newer and `GITHUB_TOKEN`, no model. Every command takes `--config <file>`
first.

| Command | Does |
| --- | --- |
| `check <project>` or `check --all` | says `current`, `behind`, `ahead`, `diverged` or `unreadable`; changes nothing on GitHub |
| `sync <project>` or `sync --all` | moves a default branch that is only behind forward; opens a pull request inside a fork that diverged |
| `start <project> --clone <dir> --branch <new> --path <new dir>` | the command before any work: syncs, then opens a worktree at the verified upstream commit |
| `use <project> --commit <sha> --current <sha> --area <area>` | decides whether a new state may be used; installs nothing |

`--all` takes the active forks: `listed` in the settings, an open pull
request of the account upstream, or a push to another branch than the default
one within `active_days`. An active fork without a pin is shown and left
alone.

## Rules

- Start work only through `start`. On exit 2 report its line and stop; never
  branch around it.
- `sync` never forces, never merges and never writes to an upstream or a
  local clone. A person decides on and merges the pull request it opens from
  `sync/upstream`, with a merge commit: a squash leaves both sides diverged.
- `use` answers `yes` for an own project, and for a foreign one only when
  the CI of exactly that commit is green. Areas other than `tool`, projects
  pinned as `operator` and changes to guarded paths answer
  `needs the operator` (exit 3). Keep the `fallback` commit until the new
  state has proven itself.
- A new upstream name or number is no typo to correct in the pin: the
  operator confirms it first.
- After the required checks passed, offer the change upstream with
  `kvb-git-pr-create`.

## Settings

```json
{
 "login": "example-robot",
 "api": "https://api.github.com",
 "git": "https://github.com",
 "active_days": 30,
 "state": "/absolute/path/forks-state.json",
 "messages": {
  "diverged": "{name}: both sides have commits of their own. {pull}",
  "conflict": "{name}: conflict in {files}. {pull}",
  "identity": "{name}: the upstream is no longer {upstream}.",
  "unreadable": "{name}: three failed reads in a row.",
  "refused": "{name}: GitHub refused to move the default branch forward."
 },
 "forks": {
  "example-tool": {
   "upstream": "example-owner/example-tool", "id": 1, "branch": "main",
   "use": "foreign", "listed": false, "guarded": []
  }
 }
}
```

- `id`: `gh api repos/<upstream> --jq .id`. A new repository under the old
  name has another one.
- `use`: `own`, `foreign` or `operator`.
- `guarded`: path patterns that need the operator, beside the built-in rule:
  every folder or file with `access`, `charter`, `soul`, `secret`,
  `credential`, `vault`, `env`, `deploy`, `deployment` or `inventory`, or its
  plural, as a word in its name. The rule has no exception.
- `messages`: in the operator's language.

## Schedule and board

`sync --all --schedule` once a day prints `{"wakeAgent": false}`, or one line
for forks that diverged, conflict, changed their upstream, failed three
reads in a row or could not be moved forward, each once until it is solved. `check --all --schedule` does
the same without moving or proposing anything.

`state` is the file for a board: `written`, `listing` (why unknown forks could
not be listed) and per fork `status`, `reason`, `ahead`, `behind`,
`conflicts`, `pull`, `checked` (last good read) and `failed`.
