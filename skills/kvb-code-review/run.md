# Script run and waiver

## Script run (step 3)

`review.py run --target <spec> --task <register task> [--measure "<command>"]`
runs in the background (`--measure` only for runnable code); its lenses run
one at a time, each in `queue.py hold` unless the review settings' `queued`
list names fewer. One run per session, never inside a hold itself
(refused); `--dry-run` prints the commands. A hold only admits: the lens
still runs in this session's memory, so a lens whose process tree passes
30 GB resident is killed and reported `capped`, which leaves the verdict
pending. Binary files and files over 1 MiB stay out of the file lists the
lenses get (`left out:` in the verdict). A target of more than 50 files is
refused: review the part this side wrote as its own range, or ask for the
waiver (step 7). Generated gettext catalogs
(`locale/<lang>/LC_MESSAGES/<name>.po` or `.pot`) count as one file
together and go to no other lens: the `catalogs` lens runs `msgfmt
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
