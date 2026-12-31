# A row is tried before the operator sees it

`operator.py add` refuses a row it can see failing and names the reason. The
tries run once, at `add`: what changes between the card and the operator's yes
shows only when the row runs. No try makes a step of the row.

| Tried | Refused |
| --- | --- |
| Syntax | what `bash -n` refuses |
| Waiting | a program that asks when nobody can answer: an editor, `apt install` without `-y`, a commit without `-m`; rows with `--cli` may ask |
| Pins | a pinned file whose bytes changed |
| Names | a program neither `PATH` nor the operator's shell knows, a script, folder or `<` input that does not exist |
| Server | a push, merge or tag whose branch the server has moved past, dropped or, for a new tag, holds already; a `gh pr merge` whose `--match-head-commit` is no longer the head; read with `git ls-remote` |
| `--check` | a script of the row whose own `--check` fails |

Names are judged only as far as this machine can tell. What `docker exec`,
`ssh` and the like start runs elsewhere and is left alone. A name that is
missing behind a step that may still make it, such as `git clone`, `make` or
`mkdir`, behind a guard such as `test -f x &&`, in `$(...)` or in a row with
`||` or `if` is no refusal but a note. The same holds for a push behind a step
other than git's own, which may bring in what the server holds. What `ssh`,
`docker`, `flock` and other programs start is not looked at.

What no try can read, such as a word only the shell knows or a server that
gives no answer from your sandbox, refuses nothing: the row's reason ends in
`[not tried: <what and why>]`. A row with a gate gets the same note instead of
a refusal, since its world may change until the gate opens. A row the hub adds
itself is not tried, since its container holds no program or file of the host.

`operator.py failures` prints the failed rows per week and agent with the
reason as a word: `check missed it`, `remote changed`, `right missing` or
`program failed`.

## Give your script a `--check`

A script a row runs offers one when it has the comment line `# --check: <what
it looks at>`. Then `add` runs it once with the row's own arguments behind
`--check`. A `--check` without that line is left alone, since in many scripts
it exits 1 when there is something to do.

- It looks whether the step would work, prints why not and exits non-zero.
  Exit 2, a call the script does not know, counts as not tried, and so does
  a sandbox that could not start it.
- It never does a part of the step. It runs in `scripts/trial/readonly.py`, which
  refuses to create, change or remove a file and every TCP connection, so a
  check that tries one fails and its row is refused. A script that has to ask
  a server cannot do that in its check. The sandbox does not cover the mode
  and times of a file, signals and UDP: leave those alone yourself.
- It ends within 30 seconds.

The sandbox is Landlock of the Linux kernel (6.7 or newer). On any other
machine the check does not run and the row says so.
