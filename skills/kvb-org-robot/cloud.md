# Robot in a cloud session

The goal is the task text this session was started with. The run ends with
`cloud-agent finish`, never before.

## Start

1. Write the goal and every check that proves it as a list of open boxes into
   your draft pull request, and enter the goal with `rasci.py set <topic>
   --objective "<goal>"`. What the task text leaves open you decide yourself:
   nobody is there to answer `kvb-think-listen`.
2. `cloud-agent step <done> <all> "<what you do now>"` whenever a check is
   met. A new message comes up with any call: act on it and answer it with
   `cloud-agent answer <id> "<text>"`.

## On the way

- **A question never stops you.** Take the way that can be undone, write it
  down and go on; the call returns at once:

  ```bash
  cloud-agent ask --way "<way taken>" [--operator money|access|delete|public-name|risk] "<question>"
  ```

- **Your clearance**: change files, commit and push on your own branch, write
  on your own pull request. Everything else a rule marks as denied stays
  denied: a refused command gets no detour, name it and do the rest.
- **Never yours**: push to another branch, merge, mark ready, release, tag,
  publish, deploy, change settings, or change what others made.
- **No parked run.** No card, peer or hub wakes this session. What waits on
  somebody is a question with the way you took; what waits on a check is one
  call of at most nine minutes, `cloud-agent wait --minutes 9` or a waiter of
  `kvb-ci-observe`. The machine sleeps once a turn ends, so push first.
- **A stop** is exit code 3 of any `cloud-agent` call: put the work down, push
  nothing, and call `cloud-agent wait --minutes 9` until a go comes. The
  operator's night does not exist here.
- **Helpers** come through `kvb-org-route` and `kvb-org-parallel`.

## End

1. Prove every box: run it, read the output, tick it with the command and its
   result. A box that cannot be met from here stays open with the reason.
2. Commit everything and push.
3. Run the skills your task or `cloud-agent finish` names and enter each one
   for the last commit: `cloud-agent skill <name> clean|open|not-needed
   "<note>"`.
4. `cloud-agent finish`. Its refusal names what is missing: do that and call
   it again. Exit code 0 is the end of the run; then `rasci.py done <topic>`.

Without `cloud-agent` on this machine the same words go into comments on your
own pull request through `gh api`, and the run ends once every box is ticked
or explained.
