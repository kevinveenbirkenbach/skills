# A job without its session

A session can end before its job: the editor closes, crashes or is resumed.
`queue.py hold` then leaves a second process behind, the keeper, which is
already the parent of the job. Nothing is started again and nothing is read
back: a waiting job starts on its turn, a running one goes on, as the same
process with the same files, network, variables and limits.

## Which job goes on

| Job | When its session ends | `list` says |
| --- | --- | --- |
| any other command | goes on | nothing before, `goes on without its session, which is gone` after |
| a command that names Docker, or starts a Docker client later | ends with it, as Docker reaches the whole machine | `ends with its session, as it uses Docker` |
| a command in a sandbox that ends with its parent | ends with it | `ends with its session, as its sandbox ends with it` |
| a hold whose session the queue cannot see | ends with the program that asked | nothing |

The hold decides per job, from the processes above it and from the record of the
session, `{sessionId, pid, procStart}` in `~/.claude/sessions`, and not from the
name of the runtime. A runtime that writes such a record gets what Claude Code
gets:

| Runtime | Outside its own sandbox | Inside its own sandbox |
| --- | --- | --- |
| Claude Code | goes on; the queue finds the session by `~/.claude/sessions` | ends with it where the sandbox is `bwrap` with `--die-with-parent`, else goes on |
| Codex | ends with the program that asked: it writes no record the queue can read | the same |
| Gemini CLI | ends with the program that asked: it writes no record the queue can read | the same |

## What stays the same

- An agent that ends its own command ends the job, as long as the session lives.
- The limits of memory and of standstill end a job as before.
- A program of the session the job needs, such as the filter of the network,
  may end with the session. The job then fails; it never gets more than it had.
- The job stays in the control group of its session, and so below that group's
  limits. When systemd ends that whole group, for example because its memory ran
  out, the job ends too. `claude-scope` gives each session a group of its own,
  so the end of the editor's group does not reach it.

## The result

- The log stays in `<root>/logs`; the exit code waits in `queue.json` below
  `ended`, for 7 days and at most 100 jobs.
- The next start of the session names the jobs that ended meanwhile, once, with
  exit code and log, and the jobs that still go on. `queue.py ended` prints the
  same on a runtime without the hook, for the session that calls it.
- A session that is resumed while its job goes on gets a radio call at the end
  of the job, sent by the queue. The result stays until the session reads it.
- An update that replaces a queue without a keeper keeps the place and the marks
  of every waiting job.
- A job whose keeper died, as after a restart of the computer, counts as ended
  without a result. It never runs twice: the queue starts nothing from an entry.
