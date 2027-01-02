# Script run and waiver

## Script run (step 3)

`review.py run --target <spec> --task <register task> [--measure "<command>"]`
runs in the background (`--measure` only for runnable code). It takes one
`queue.py hold --kind review/<s|m|l>` (changed files up to 20, 150, more) itself and runs every due lens inside
it, one at a time; never wrap it in `queue.py hold`
(refused: nested holds deadlocked for 6 h on 2026-12-05). The hold books the
RAM the queue learned for `review.py held-staged`, `held-all` or `held-base`
of this repository, 12 GB until it learned it, and ends the whole tree past
32 GB (`--max-gb`). One run per session; `--dry-run` prints the hold and the
lens commands. `secrets` looks through every commit of the range, of a merge
only its own; what the default branch of the push remote holds already never
counts, so a branch that takes main in answers for its own lines alone, and the
answer for a staged merge holds for its commit. Without its answer the verdict stays pending, a file it
cannot read (over 5 MiB, a submodule) is a high finding for a skeptic, a first
push needs one single commit. The hook compares the last tree, not the commits
before it: a push to another remote than the branch's own needs a review from
where that one ends, which `stamp` takes as a wider range. A commit message is
never searched. `quality` is left to GitHub before a push where
`review_github.json` pins the workflow that runs it, by the blob somebody read;
one that changed there or in the change runs it here again until it is read and
pinned anew: `scripts/review_pins.py --write <owner/repo> ...`, with every
repository of the list, reads the workflows on GitHub and writes it. Merge such a branch only with a green Quality check on GitHub; to
push the merge or a release from here, first review `range
origin/<default>..HEAD --occasion merge` on the branch. A lens whose own process tree passes 30 GB resident is
killed first and reported `capped`, which leaves the verdict pending; the
next lens still runs. Binary files and files over 1 MiB stay out of the file lists the
lenses get (`left out:` in the verdict). `security` scans a change of more
than 50 files in parts, one after another in the same hold, and answers for
the whole change; in a sandbox it needs `semgrep.dev` and
`metrics.semgrep.dev`, which gets Semgrep's usage report. A lens that broke off, in one part or because its program is
not on `PATH`, is named, ends the run with exit 1 and leaves the verdict
pending; a change without a file the scanner reads is only named. Generated
gettext catalogs (`locale/<lang>/LC_MESSAGES/<name>.po` or `.pot`) count as
one file together and go to no other lens: the `catalogs` lens runs `msgfmt
--check-format --check-header` on each changed one and checks that every
catalog of its domain carries the same msgid set; a failure is a high
finding, and without `msgfmt` the lens stays unreviewed, so the verdict
stays pending. `security` and `waivers` scan the whole range and get each
catalog as `--exclude`; `quality` has no such flag, so its gitleaks pass
still reads them and its folder-items rule still counts `locale/`.

A change that touches a page, a style or a script of a page runs the `design`
lens as well: follow `kvb-check-design` before this run. It compares the marks a
fresh reader gave the pictures of each page with the limits. In a repository
that names a camera in `.design.json`, before or after the change, a missing
picture or mark leaves it unreviewed, so the verdict stays pending and names
what is missing; without a camera, or for foreign work, it is `skipped` and says
so, and only a changed limit or a mark somebody took all the same still counts. It also runs
when a change only deletes such a file, and its answer holds for both whole
trees, not for the patch. A script no page is known to run asks for no reader.
Its high findings go to no skeptic, who would get no picture: `plan` lists none
for them, a `refuted` changes nothing, and only a repair or the waiver below
clears them.

## What a reader gets

`review.py brief` holds the parts of the change nobody judged yet, each with
three lines around it. A part is known by its content: a change elsewhere in the
file, or the part moving, asks nothing again, a changed line always does. An
answer to `record` may name any line; what lies outside of the parts stays with
all of them until its line changes.

A file over 200 KiB, and data, settings or a generated file over 50 KiB, stands
there by path, size, checksum, changed lines and first lines. The reader opens
what it needs; the scanners still read every byte.

A rule file (`AGENTS.md`, `CONTRIBUTING.md`, `docs/contributing/*`, the tests.md
beside this page, the checks of `kvb-check-legal`) may say for which files it is,
in a line of its own before its second heading:

```text
Applies to: programs, tests
```

The kinds are `programs`, `tests`, `documents`, `settings` and `data`, told by
the name of a file; a name that tells nothing counts as every kind. Without the
line, or with another word in it, the rules are for every file. The `AGENTS.md`
of a role is for the files of that role. A new or changed rule file asks again
for the files it applies to and for no other.

## Accepted findings

What `security.py accept` lists is taken out when a verdict is read, so an accept
voids no stamp. It counts for its repository, rule and line. On a changed path it
makes the security lens due once more. `review.py findings --target <spec>`
prints every raw finding, the accepted ones marked.

## The scan on GitHub

A push of the skills repository itself leaves `security` to GitHub too, where
`.github/workflows/scan.yml` scans each pushed branch. It stays here for a
merge, a release, with `--here`, and for a change of the scan itself, its
certificate or the scanner, whose answer would not count. The public log says
green or red alone, and green means only that the scan ran to its end. Before
the merge, in a clone at the pushed commit:

1. `scripts/review_answer.py --repo <root> --key <key>` takes the locked
   answer into the memory. `no answer: <why>` means the next step scans here.
2. `review.py run --here --target "range <base>..HEAD" --task <task>`, the
   base being the branch the pull request goes into, so that every push of the
   branch is covered.
3. Skeptics, verdict and stamp as for any review.

Until then the merge gate refuses the merge, also while a finding is confirmed.

## A receipt from the cloud

`scripts/review_receipt.py signed --receipt <file>` says whether a receipt comes from a sender
this laptop knows, before anything in it is read; the signature lies beside it as
`<file>.sig`. The senders stand in `~/.config/kvb-orchestrator/review-senders`, which only the
operator writes. A refused receipt counts for nothing: never open it to look why. Nothing
takes a receipt into the memory yet (requirement 530), so a known one is read like any other
claim and changes no lens.

## Before the commits exist

A range can be checked while its commit cards are still open, as `run` keeps
its answers by the content of the change, not by its commits: in
a clone of its own, `git reset --soft <base of the range>`, stage the final
state, note `git write-tree`, then `run --target staged`. Once the commits
stand, compare: `git rev-parse HEAD^{tree}` is the noted tree and the range
starts at the same base. Then `run` on the range starts `secrets`, which reads
every commit, and for a change with a page `design`, whose answer is kept by the
trees of both ends; the marks it reads are kept, so no reader looks again. With
another tree or base the early answers do not count.

## Waiver (step 7)

`review.py question` prints the question, options and recommended option
for the hub's `decision_request` (your agent name); once `decision_wait`
returns `message` and `answer`, call the MCP tool `operator_message` with
`id` <message>, `text` <answer> and `purpose` `waive`, write its answer to a
file, then `review.py waive --message <message> --answer <answer> --agent
<name> --hub <file>` records it. The push row's hook re-reads the waiver
through your session's MCP proxy, so only your own session's push row
passes.
