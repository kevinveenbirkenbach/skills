# Operator: a row's outcome

Operator tells you once per outcome of
your row in one short line, `✅ <slug> exit 0` (a post), `❌ <slug> exit <n>`
or `🚫 <slug> cancelled exit 130` (calls); the operator's Agent feedback
settings may change channel and content. `⛔ <slug> did not start: <why>`
says that the hub refused an approved row before its start, for one because
the approval ran out while the row waited for a place: the row stays open and
its card asks for a new approval, so add it again only when why names
something you must change. Read the details with
`operator.py show <slug>`; `operator.py wait <slug>` blocks until the row
closes and exits with its code (75 after `--timeout`). A failed row stays
listed as FAILED until you settle it in the same turn the call arrives: fix
its cause and re-add the corrected command under the same slug, or drop the
step with `operator.py dismiss <slug>`; never re-add it unchanged. The Stop
hook (`operator.py remind`) names every failed row of yours still open. A commit row whose review approval expired is skipped until the
operator re-approves the review in the hub.
