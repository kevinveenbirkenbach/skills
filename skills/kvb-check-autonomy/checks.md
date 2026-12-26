# Autonomy: the checks

The `kvb-check-autonomy` skill and the `autonomy` lens of `kvb-code-review`
read this file. "Agent" means any AI agent or language model that acts, writes
or decides, wherever it runs.

## The question

Switch every agent off: what stops working? Agents may write, review and
speed up. What they leave behind has to be deterministic, documented and
usable by a person without them.

## Check 1: model calls in the product

A call to a language model or an agent in shipped code is a finding, unless
both hold:

- the AI is the declared purpose of that feature, and
- without the model the rest of the product keeps working: a time limit, a
  defined answer for "no model" and a test that runs that path.

Fix: a fixed rule, a parser, a table, a query. Ask what the model decides
that code cannot; "it was quicker to write" is no reason.

## Check 2: same input, same result

Behaviour, tests, gates and releases must not hang on generated text. Look
for a model that decides pass or fail alone, tests that compare with a live
model, and parsing of free model text without a schema and a refusal. A
temperature of 0 does not make a model deterministic.

## Check 3: build, deploy and update without agents

One documented command per step, runnable by a person. Look for steps that
start an agent, steps only a skill or a prompt describes, unpinned inputs
(`latest`, a branch as a version, a download without a checksum) and
generated files without their generator or its input.

## Check 4: knowledge outside of prompts

What is needed to run, repair or change the software stands in the
repository's documents or code, not only in a prompt, a skill, an agent's
memory or a chat. Look for "ask the agent" as an instruction, runbooks only an
agent can follow and magic values nobody explains.

## Check 5: upkeep without agents

Scheduled jobs, restarts, clean-up, rotation and alerts run by timers and
scripts. Look for an agent as watcher, scheduler or only receiver of an alert,
errors that name no cause or place, and a recovery nobody could do by hand.

## Check 6: outside services

An outside service is fine while it can be replaced. Look for a service
without a documented replacement or export, an address or vendor format
spread through the code instead of one configured place, data that exists only
there, and a core function that fails because an optional service is away.

## Severity

Grade by what happens with every agent off, not by how much AI is involved:

- **critical**: a core function of the running product stops or data is lost,
  and no way without an agent exists.
- **high**: the product runs on, but a phase below (build, deploy, update,
  debug or another) cannot be done without an agent; or an outside service
  holds the only copy of the data.
- **medium**: a way exists, but it is undocumented, untested or much worse; or
  a result varies between runs.
- **low**: a small gap with an obvious way around it.

A side feature that stops is one step lower than a core function.

## Kill switch test

| Phase | Question with every agent off |
| --- | --- |
| `run` | Does the product start and do its core work? |
| `build` | Does a clean checkout build with the documented command? |
| `test` | Do the tests run and decide without a model? |
| `deploy` | Can a person install or roll out a version? |
| `operate` | Do timers, clean-up, backups and alerts go on? |
| `update` | Can a person raise a dependency and release? |
| `debug` | Do logs and documents lead a person to the fault? |

Answers: `works`, `degraded` (works, but worse), `stops`, `unchecked`.

How to test:

- Use a throwaway clone or container without agent programs on `PATH`, without
  model keys and without a route to model hosts. Then run the documented
  command of the phase.
- Never switch off real agents, services or accounts, never test on a live
  system, never deploy or release for this test. Where that would be needed,
  read the path instead and mark the evidence `derived`.
- A path nobody ran or read is `unchecked`, never `works`.

## Evidence

- Every finding names a `file:line` you read and the concrete thing that
  stops. For something missing, name the line that needs it: the call without
  a fallback, the document that breaks off. "Feels dependent" is deleted.
- Evidence starts with `proven:` (run or read; give the command or the quoted
  line) or `derived:` (reasoned).
- One cause is one finding, at its worst place; list the other places in it.

## Score

`scripts/autonomy.py score` computes it, so the same report always gives the
same number: 100 minus 50 for each critical, 25 for each high, 10 for each
medium and 2 for each low finding, never below 0. Only findings that survived
step 5 of the skill go in.

```json
{
  "phases": {"run": "works", "build": "works", "test": "works", "deploy": "works",
             "operate": "works", "update": "stops", "debug": "works"},
  "findings": [{"phase": "update", "severity": "high", "path": "docs/release.md", "line": 12,
                "message": "the release steps exist only in an agent prompt",
                "evidence": "proven: line 12 says to ask the agent"}]
}
```

The script refuses a report that contradicts itself: a phase that `stops`
needs a critical or high finding, a phase with such a finding is not `works`,
and every finding needs evidence and a line that exists. The number compares
one repository with itself over time; it is no ranking of projects.

## Not a finding

- Code an agent wrote, a commit trailer that says so, or `AGENTS.md` beside
  full documents for people.
- An agent as an extra: a review, a draft or a suggestion that a person or a
  deterministic check can replace, while the gate holds without it.
- A product whose declared purpose is AI, such as a chat client or a skill
  collection. Its installer, tests, storage and scripts are still checked.
- A model that runs offline with a pinned file: no outside service. Checks 1
  and 2 still apply.
- A name alone: a variable `agent`, a user agent, a monitoring or SSH agent, a
  model host in a test fixture, a block list or a document.
- A standard protocol with several providers (SMTP, S3, OIDC, Git) behind one
  configured address.
- A documented, accepted exception with its reason, until it is exceeded.
