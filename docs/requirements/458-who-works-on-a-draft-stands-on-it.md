# 458 - Who Works on a Draft Stands on It

## User Story

An agent in the cloud finished a draft, a line on the laptop took it over and
repaired it, and the cloud agent went on with the same work. Three lines had
this on one day, and the work was done twice.

As the operator, I want a draft to say who works on it now, so that nobody does
the work of another.

## Decisions (order of the operator through EOC, 2026-12-23; do not re-litigate)

1. **What stops the agents is prevented by mechanisms**, not by rules in a text.

## Decisions of the agent (not confirmed)

1. **One line in the status comment** of the draft
   ([438](438-every-cloud-agent-with-its-sign-of-life.md)): taken over by whom,
   from which commit on, since when. No second place.
2. **It is read before each push.** An agent that is no longer the one named
   there does not push. It writes what it has into its package and ends.
3. **Taking over is one command** on the laptop. It names the last commit it
   took, so that what the cloud agent pushed after it is seen and not lost.
4. **The words of the hub count**, as in
   [435](435-talk-with-a-cloud-agent-on-its-pull-request.md). A comment of a
   stranger that says the same changes nothing.
5. **The package names its last commit.** A package without one, or with another
   than the draft shows, is not joined.

## Decisions of the agent while building (not confirmed)

1. **Every push asks**, also a plain `git push`: a hook of git that
   `cloud-agent open` links into the repository. A hook the repository has
   already stays, and the agent is told to ask by itself.
2. **A silent GitHub keeps the push back.** Nobody knows then who holds the
   draft, so the agent hears that its commits are safe and pushes later.
3. **The command is the message `takeover`** of the hub's tool
   `cloud_message`; its answer names each commit pushed after the taken one,
   and `cloudstat.py` names a draft that moved on later.
4. **The last commit of a package** stands in the status comment beside its
   name and checksum. When the draft was taken over, a refused package is
   unpacked all the same, for it holds what the agent never pushed.
5. **A draft is never handed back** to a cloud agent: new work gets a new
   branch.

## Approach

```mermaid
flowchart TD
    A1["💻 Line takes the draft over"] --> A2["📝 Status comment: who, from which commit"]
    A2 --> B1["☁️ Cloud agent before its next push"]
    B1 --> B2{"👤 Still me?"}
    B2 -- "yes" --> B3["🚀 Push"]
    B2 -- "no" --> B4["📦 Package with its last commit, end"]
    B4 --> C1["🔎 Line sees what came after"]
```

## Acceptance Criteria

- [x] After a take-over the next push of the cloud agent does not happen, and its
      package names the last commit it made (`tests/test_cloud_takeover.py`).
- [x] A comment by another account with the same words changes nothing
      (`tests/test_cloud_takeover.py`, `tests/test_cloud_takeover_laptop.py`).
- [x] A commit pushed after the one that was taken over is named to the line
      (`tests/test_cloud_takeover_laptop.py`).
- [x] A package whose last commit differs from the draft is refused
      (`tests/test_cloud_takeover_laptop.py`).

### Tests

- Unit: the line of the status comment, read and written; the foreign account as
  negative control.
- Integration: a draft on a local bare repository: take-over between two pushes.
- E2E: n/a: the agent page of the hub shows the status comment already.
