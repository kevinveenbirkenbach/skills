# After the merge

A merged sidetree leaves nothing behind, so the next round starts from a clean
machine. Work through the list in this order, verifying each step instead of
assuming it:

1. **Stop its jobs**: background runs, watchers, scheduled loops and agents
   that belong to the sidetree.
2. **Tear down its stacks**: compose projects and swarm or test clusters
   together with their volumes and networks, and the containers and images
   built only for it. Leave anything another worktree still uses.
3. **Clear files the containers left**: count the entries the user does not
   own (`find <worktree> -not -user "$USER" -prune | wc -l`). If the count is
   not zero, delete them through the container that wrote them, or hand the
   operator one privileged removal, before removing the worktree; otherwise
   the removal fails halfway after git has already dropped the registration.
4. **Remove the worktree** and its registration. Name the worktree; never run
   a broad prune, which also drops other worktrees' stale registrations.
5. **Delete the merged branch**, locally and on the remote, but a remote branch
   only once every one of its commits is reachable from a pushed branch.
6. **Release what it held**: slots, port or subnet reservations, locks, its
   `kvb-org-organize` claims and every claim announced to other agents. The
   freed slot and the released claims go to the chair and the peers as one
   `${CLAUDE_SKILL_DIR}/../kvb-org-radio/scripts/radio.py post "<text>"`,
   not as wakes. Drop each removed item from the `kvb-org-rasci` register
   with `--drop-artifact <kind>:<ref>` and set the subagent's task `done` or
   `stopped`.
7. **Remove its temporary files**: right after the hand-back, save the lane's
   final message to a file and run `${CLAUDE_SKILL_DIR}/scripts/lanes.py
   teardown <task> --scratch <session scratchpad> --logs <log directory>
   --message <file>`: it copies every log the message cites out of the lane
   folder `<session scratchpad>/lanes/<task>/` into the log directory, then
   removes the folder. While the lane's background work still runs, pass
   `--running`: the folder stays (exit 3) until that work reports, then run
   it again without. Remove other logs and message files that have served
   their purpose; keep the evidence the report cites until the report is
   delivered. A cloud round's folder, `rows/cloud-<round>/` below the council
   root, goes once each of its lanes is merged or given up: until then the
   hub's page Agents lists the ones that are not.

A proposal keeps its branch, because that is where the work lives, but loses
its worktree, stacks and temporary files the same way. An abandoned sidetree is
torn down completely; keep its branch only when its commits exist nowhere else.
