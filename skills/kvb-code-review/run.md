# Script run and waiver

## Script run (step 3)

`review.py run --target <spec> --task <register task> [--measure "<command>"]`
runs in the background (`--measure` only for runnable code). It takes one
`queue.py hold --kind review/<s|m|l>` (changed files up to 20, 150, more) itself and runs every due lens inside
it, one at a time, `quality` included; never wrap it in `queue.py hold`
(refused: nested holds deadlocked for 6 h on 2026-12-05). The hold books the
RAM the queue learned for `review.py held-staged`, `held-all` or `held-base`
of this repository, 20 GB until it learned it, and ends the whole tree past
32 GB (`--max-gb`). One run per session; `--dry-run` prints the hold and the
lens commands. A lens whose own process tree passes 30 GB resident is
killed first and reported `capped`, which leaves the verdict pending; the
next lens still runs. Binary files and files over 1 MiB stay out of the file lists the
lenses get (`left out:` in the verdict). `security` scans a change of more
than 50 files in parts, one after another in the same hold, and answers for
the whole change; the verdict names a part without an answer. Generated
gettext catalogs (`locale/<lang>/LC_MESSAGES/<name>.po` or `.pot`) count as
one file together and go to no other lens: the `catalogs` lens runs `msgfmt
--check-format --check-header` on each changed one and checks that every
catalog of its domain carries the same msgid set; a failure is a high
finding, and without `msgfmt` the lens stays unreviewed, so the verdict
stays pending. `security` and `waivers` scan the whole range and get each
catalog as `--exclude`; `quality` has no such flag, so its gitleaks pass
still reads them and its folder-items rule still counts `locale/`.

## Waiver (step 7)

`review.py question` prints the question, options and recommended option
for the hub's `decision_request` (your agent name); once `decision_wait`
returns `message` and `answer`, call the MCP tool `operator_message` with
`id` <message>, `text` <answer> and `purpose` `waive`, write its answer to a
file, then `review.py waive --message <message> --answer <answer> --agent
<name> --hub <file>` records it. The push row's hook re-reads the waiver
through your session's MCP proxy, so only your own session's push row
passes.
