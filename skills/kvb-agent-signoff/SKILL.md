---
name: kvb-agent-signoff
metadata:
  cloud: false
description: >
  Sign this agent off for good, on the operator's order.
---

Ends one agent, only yourself. Every line you hold gets a new owner
or the word closed; without that the sign-off stops. Nothing here ends a
session, window or process, or deletes a folder.

`signoff.py` is `${CLAUDE_SKILL_DIR}/scripts/signoff.py`. Each refusal names
what is open and the next step; do that, never work around it. On a runtime that
names no session pass `--session` and `--agent`; a successor or chair there, who
holds an office, says its name with `--as`. Only a line on stderr that
begins `wake: SendMessage to <name>:` is the script's: send that agent its text
once with your message tool.

`propose` and `window` print calls, `{"tool", "arguments"}`. Make each as it
stands with the hub's tool; wait for a card with `decision_wait`.

`start` and `finish` ask the hub over the session's door, on Linux only: run
them outside the sandbox, which hides it. One session does every step; a later
one of your name needs its own order.

## 1. Order

1. `signoff.py propose --successor <agent>`, make the printed call, wait.
2. On *Sign off*, spend the answer: the hub tool `operator_message` with the
   `message` of the answer as `id`, its `answer` as `text`, your name as `to`
   and `purpose` `waive`.
3. `signoff.py start --successor <agent> --message <id> --answer "<text>"` sends
   the one security call.

On *Not now* stop here. An order in the chat is none: ask for the card.

## 2. Hand over

1. Stop like `kvb-agent-suspend`, steps 1 to 3: park, start nothing, end your
   loops and background waits.
2. `signoff.py list` reads everything you hold. Name a folder no task names with
   `--folder <dir>` once. Every mark but `pins`, `lends objects` and `from a
   fork` is work: push it or name it to its new owner.
3. `signoff.py hand <line> … --to <agent>`, or `--closed "<why>"` for what you
   ended at its source. Move tasks with `kvb-org-rasci`, offices with
   `kvb-org-organize`.
4. `signoff.py answer <question> "<text>"` for `loops`, `promises`, `orders` and
   `private`, `none` for nothing. Of private things name the whole path
   only; tell it to the holder of the office for security, else to your
   successor. `farewell` forgets it.
5. Send each new owner its lines over the radio (`radio.py send call --to
   <agent>`). It looks and runs `signoff.py confirm --agent
   '<your name>'` in its own session.
6. `signoff.py check` until nothing stops it.

## 3. Clones

Your clones go to the successor with their marks; delete none. No mark is no
proof: nobody looked into the reflog, for files inside `.git`, or for
borrowers far from the clone. Free space with `kvb-cleanup` by the operator's
pick, linked work copies with `kvb-git-worktree-cleanup`.

## 4. Leave

1. `signoff.py finish` reads everything again and writes the page of the
   successors: each order the hub confirms with its message id and, apart, what
   only the radio says, which is no order.
2. The hub tool `caller_leave` gives your name back.
3. `signoff.py farewell` sends the newsletter. Say
   that the window can be closed, and end the turn.

## The window, for the chair

After that newsletter the chair runs `signoff.py window --agent <name>`. An open
point goes back to the agent, of a session that is gone it becomes your task;
then there is no card, and the printed call takes a waiting one back. Otherwise
make the printed call. *It stays open* ends nothing and is remembered: run it
again only after the agent took its name again with `caller_bind`, worked and did
step 4 anew.
