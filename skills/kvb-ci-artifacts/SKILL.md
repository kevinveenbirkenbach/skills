---
name: kvb-ci-artifacts
metadata:
  cloud: true
description: >
  Pull failed CI job logs, clustered by error line, and cause-holding
  artifacts. Trigger to explain a CI failure.
---

A job log tells you what broke. An artifact tells you why. In a cloud session
(`CLAUDE_CODE_REMOTE=true`) read `cloud.md` next to this file first.

## Getting the log

For a GitHub Actions run, one call does it:

    ${CLAUDE_SKILL_DIR}/scripts/ci_failures.py <RUN_ID> [--repo <owner>/<repo>] [--artifacts]

It prints how far HEAD moved since the run's commit, saves every finished
failed job's log to `<logs>/ci-logs-<run>/` (`<logs>`: what
`${CLAUDE_SKILL_DIR}/../kvb-org-organize/scripts/councilroot.py logs` prints;
colour stripped, even while the run
is still in progress), and clusters the jobs by the normalised error line that
ended them. Results that `failed_when: false` or `ignore_errors` tolerate never
end a job. Jobs still running are listed, not fetched: their API log can stop
hours early. The clustering is a heuristic; check each boundary against the
logs.

Grep the saved files repeatedly instead of re-fetching a log.

## Getting the artifacts

    gh api /repos/<owner>/<repo>/actions/runs/<RUN_ID>/artifacts --paginate \
      --jq '.artifacts[] | "\(.name)\t\(.size_in_bytes)"'
    gh run download <RUN_ID> --repo <owner>/<repo> -n <NAME> -D <DIR>

Choose by content, not by name length:

- **Rescue / diagnostics bundles** carry the reverse-proxy access and error log,
  the per-service and per-container logs, the journal, and the event stream.
  This is where causes live. Prefer them.
- **Test-report bundles** (Playwright and friends) are mostly video and traces
  and can run to hundreds of megabytes for one assertion string. Pull one only
  when you need the assertion text or the error-context file.
- **Inventory / runtime dumps** settle "what was actually deployed" questions.

Inside a rescue bundle, read in this order: the reverse-proxy log (it shows
status code, upstream, and time-to-response for the exact failing request), the
application container log, then the journal and event stream for restarts and
OOM kills.

An access-log line is a timing witness. A `499` means the *client* gave up; the
server was still working. A `504` or an `upstream timed out ... while reading
upstream` means your backend never answered. `ReqTime` versus `UpstreamTime`
tells you whether the proxy or the upstream burned the seconds.

## Grep hygiene

Two failure modes turn a search into a false conclusion:

- **Clustered flags silently change the pattern.** Write them separately:
  `grep -r -a -i -l -F "needle" dir/`, not `-ariel`. A cluster where one letter
  takes an argument consumes your pattern and searches for something else, and
  the run still exits successfully.
- **Substring matches lie.** A protocol token like `h2c` matches inside
  `veth2cb3f8c`; a short id matches inside a hash. Before concluding anything
  from a hit, print its context (`grep -o ".\{30\}needle.\{30\}"`) and look at
  it. Before concluding anything from a *miss*, prove the command was
  well-formed by searching for a string you know is present.

Binary-ish logs need `-a`, or grep reports "binary file matches" and you see
nothing.

## Rules

- Download before theorising. Do it even when the job log looks conclusive: a
  log that explains the symptom rarely explains the cause.
- Quote literally, with the file path and line number. Never paraphrase a log
  line you did not read, and never reconstruct one from memory.
- A negative result is a finding only when the search was verified sound.
- "The artifact does not settle this" is a legitimate answer. Say it instead of
  filling the gap with a plausible mechanism.
