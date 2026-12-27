# operator.py run

Per step `run` shows directory, command, reason, check and a preview of the
change (commits and diffstat to push, files an install changes, what a
removal deletes, the repository state), and runs the command only on `y`;
`d` shows the full diff, `s` skips, `c` cancels with a reason the operator
must give (empty goes back), `q` stops. Nothing answers for the operator.

Every outcome below goes to each agent holding A, to the name and session
`add` stored (a row without one: the name), on the channel of the
operator's feedback settings (`feedback.py`, 205): failure and cancel as a
call, success as a call when `add` stored the session, since that agent
waits on the row, else as a post; `off` sends nothing. `radio.py feedback`
plays no part. The message names slug, outcome and exit, never command
output. A row that closes outside `run` calls the same way, once:
its check passing in the sweep of `list`, `run` or `granted` ("... done:
check passed (<check>)"), or `done` ("... marked done by <name>").

- **Done**: exit 0 sets the row `done` once its check passes and sends
  "Operator ran operator/<slug>: done, exit 0"; a check not passing yet
  keeps the row open and says so.
- **Cancel**: sets the row `stopped` with the reason under `cancelled` and
  sends "Operator cancelled operator/<slug> (...): <reason>". That agent
  treats it as the operator's rejection of exactly that step.
- **Failure**: a command that exits non-zero or cannot start leaves the
  queue the same way. The row is set `stopped` with the exit, or `no
  start` and the errno name, under `failed` and sent with the request to
  queue the corrected command.
  No output line goes into the call: `failed.where` and the call name
  where it stays. For `run` that is
  `~/.local/state/agents-shared/operator-logs/<slug>.log` (mode 0600):
  the last 60 lines, secrets masked with the kvb-check-leaks patterns and
  the value of any password, secret, token, key or credential key; a run
  that exits 0 keeps nothing. For the hub it is the job's console.
  Stdout and stderr pass through to the terminal while the command runs,
  stdout through a pseudo-terminal when `run` has one; stdin stays the
  terminal's, so prompts keep working.
- **Interrupt**: exit 130 or a signal is the operator's own abort; the row
  stays open and nothing is sent.
- **Queue**: a heavy command can be held in `queue.py`; on the grant `run`
  asks again. Exit 75 from a held step means nothing ran, never a failure.

`add` under the same slug reopens the row and clears `cancelled` and
`failed`.

The hub's runner runs the command as `$SHELL -ic` too and reports through
`ran` and `failed`, as the same calls: after exit 0 it runs `checked` on
the host, and the row closes from any status but done only when that
passes; otherwise `ran --check-failed` keeps it open. Exit 130 and signals
count as failures. Any agent of the same user can forge `ran`, `failed` or
`done`: the register and the radio are writable by every agent already.

## CLI runs in Match

While `run` executes a row, or holds it in the queue, the row carries a
`cli` mark (`scripts/climark.py`), and the hub's Match greys its card with
RUNNING or QUEUED "in CLI" and refuses its release. A row's command pasted
into a shell is marked too once the operator adds this line, by hand, to
`~/.bashrc` and `~/.zshrc` (no installer edits rc files):

```bash
source ~/.agents/skills/kvb-org-operator/hooks/cli-mark.sh
```

It marks a row running only when the command line equals its command,
whitespace normalized, in its directory, and the next prompt drops the
mark; the hub's runner drops a mark whose shell or `run` is gone.

## Hub runs in the CLI

The mark names its source, `cli` or `gui`. While the hub's runner runs a
row, the row carries a `gui` mark with the runner's process id; it goes
when the job ends and at every runner start. `run`, `granted` and the
blocks of `list` skip such a row with "running in the hub since N min",
and the shell hook prints that warning for a pasted command of the row
but cannot stop it. The runner refuses a row a live `cli` mark holds, so
no row runs twice.
