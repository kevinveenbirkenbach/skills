from __future__ import annotations

import json
import re
import time
from collections.abc import Container

from . import readonly
from .asking import IN_CLAUDE, IN_CLAUDE_WORDS
from .cloudlenses import with_lenses
from .council import NEWS, read_claims
from .denying import LAPSED, requester_of
from .diffs import bound_diff, stored_diff
from .errors import Conflict, Missing, ToolError, Unsigned
from .fields import decode, expect, field
from .foldreasons import diff_folds, payload_folds
from .frozen import derived
from .github import GITHUB
from .handover import (
    APPROVAL_EXPIRED,
    done_recently,
    handed_kind,
    lapsed_kind,
    lapsed_words,
    latest_handed,
)
from .inbox import decision_item, item_base
from .jobs import (
    blocked_kinds,
    cli_fields,
    cli_marks,
    consoles_of,
    open_of,
    open_tasks,
    row_blocked,
    row_blocked_by,
    row_blocked_kind,
)
from .matchcards import isolated, listed_card
from .payloads import awaited_in, listing_hash
from .prdiffs import wanted, with_diffs
from .previewing import TREE, merge_hash, preview_line, review_card
from .progresscards import Backdrop, done_card, handover_of, progress_card
from .records import digest, iso_epoch, linked_status
from .register import REGISTER, adder, operator_rows, read_register
from .reviewruns import with_heads
from .scores import metric_chips, score_labels
from .scriptpicks import choices
from .scriptpins import blocks, pages
from .seen import hunks_of
from .sharedrows import read_rows
from .signed import segments, signing
from .sudoflag import hands_sudo, runs_sudo
from .tree import inside

OPERATOR = "operator/"
WAITING = ("ask", "decision", "rule")
SHELL = "Bash"
EXPIRED = "expired"
READING = "reading"
UNREAD = "The files it names are still being read."
DECK = "match"
EXPIRED_REASONS = {
    "ask": f"{LAPSED.capitalize()}: its tool call went back to the terminal, only Reject is left",
    "decision": f"{LAPSED.capitalize()}: its agent stopped waiting for the answer, only Reject is left",
}

HEADLINE = 120
SHORTENED = "nr|no|dr|mr|ms|st|vs|ca|cf|al|pp|fr|hr|fa|bd|jr|sr|sg"
NUMBERED = r"prs?|mrs?|requests?|issues?|tickets?|merges?|steps?|schritte?|versions?|releases?|tasks?|aufgab\w*|jobs?|rows?|zeilen?|requirements?|anforderung(?:en)?|points?|punkte?|numbers?|nummern?|runs?|parts?|teile?|pages?|seiten?|phases?|rounds?|runden?"
SENTENCE = re.compile(rf"(?:(?:[^\W\d_]{{3}}|\d\.\d+|(?<![\w.])(?!(?i:{SHORTENED})\.)[^\W\d_]{{2}}|(?:(?<!\w)#|\b(?i:{NUMBERED})\s+#?)\d+|\w\s+\d+(?=\.\s*$))\.|[!?])(?=\s+[^\sa-z]|\s*$)")
MARKS = re.compile(r"\[([^\[\]\n]+)\]\(https?://[^\s()]+\)|`([^`\n]+)`|\*\*([^*\n]+)\*\*")
SCORED = ("scores", "overall")


def asked(options: list | None) -> list:
    """Args:
        options: a waiting item's options, dicts for a choice, strings for a
            decision row.

    Returns:
        The options without SCORED keys, which the score fill adds after the
        card is shown; a card's hash binds what was asked, not its scores.
    """
    return [{key: value for key, value in option.items() if key not in SCORED} if isinstance(option, dict) else option for option in options or []]


def headline(card: dict) -> dict:
    """Args:
        card: a Match card with its uncut title.

    Returns:
        The card with title cut to at most HEADLINE characters at the last
        word boundary (inside a single long word when there is none) and
        ended by "…", plus title_full with the uncut title; unchanged when
        the title fits. A command card with a reason takes the reason's
        first sentence as title, of a link only its words, and its command as
        title_full.
    """
    title = card["title"]
    said = (card.get("reason") or "").strip() if card.get("kind") == "command" else ""
    if said not in ("", "-"):
        line = MARKS.sub(lambda mark: mark[mark.lastindex], said.splitlines()[0])
        end = SENTENCE.search(line)
        return {**card, "title": headline({"title": line[: end.end()] if end else line})["title"], "title_full": title}
    if len(title) <= HEADLINE:
        return card
    cut = title[: HEADLINE - 1]
    space = cut.rstrip().rfind(" ")
    return {**card, "title": f"{(cut[:space] if space > 0 else cut).rstrip()}…", "title_full": title}


def expired_card(card: dict, expires: float) -> dict:
    """Args:
        card: the waiting_card() of an ask or decision lapsed_of() keeps.
        expires: when it expired, in epoch seconds.

    Returns:
        The card greyed with blocked_kind EXPIRED, the EXPIRED_REASONS line of
        its kind and its expires time.
    """
    return {**card, "blocked": EXPIRED_REASONS[card["kind"]], "blocked_kind": EXPIRED, "expires": expires}


def claude_card(card: dict, expires: float) -> dict:
    """Args:
        card: the waiting_card() of a bound ask or decision lapsed_of()
            keeps (inbox.lapsed_item()).
        expires: when its hook stopped waiting, in epoch seconds.

    Returns:
        The card greyed with blocked_kind IN_CLAUDE, IN_CLAUDE_WORDS and its
        expires time: no stale or expired stamp, as its dialog is still open
        in Claude until a hook closes it.
    """
    return {**card, "blocked": IN_CLAUDE_WORDS, "blocked_kind": IN_CLAUDE, "expires": expires}


def lapsed_card(card: dict, item: dict) -> dict:
    return (claude_card if item["claude"] else expired_card)(card, item["expires"])


def repository_of(common_dir: str) -> str:
    return common_dir.removesuffix("/.git") if common_dir.endswith("/.git") else common_dir


def born_of(agent: str, names: list[dict], claims: list[dict]) -> float | None:
    """Returns:
        When the agent was first seen: its earliest name sighting, else its
        earliest claim; None when neither knows it.
    """
    seen = [entry["first_seen"] for entry in names if entry["name"] == agent and isinstance(entry.get("first_seen"), int | float)]
    claimed = [iso_epoch(claim["since"]) for claim in claims if agent and agent in (claim["agent"], claim["session"])]
    found = seen or [moment for moment in claimed if moment is not None]
    return min(found) if found else None


def place_of(directory: str, scan: dict) -> tuple[str, str, str]:
    """Returns:
        The repository, branch and worktree of the deepest worktree of the
        branch tree that holds directory; empty texts outside every one.
    """
    found = [(repo["path"], branch["name"], tree["path"]) for repo in scan.get("repos", []) for branch in repo["branches"] for tree in branch["worktrees"] if tree["path"] and inside(directory, tree["path"])]
    return max(found, key=lambda place: len(place[2])) if found else ("", "", directory)


def env_chips(item: dict) -> list[dict]:
    """Args:
        item: an inbox item waits() keeps.

    Returns:
        The {name, value} of each variable a Bash ask's plain env prefixes
        set, [] for any other item.
    """
    if item["kind"] != "ask" or item.get("tool") != SHELL:
        return []
    return [{"name": name, "value": value} for name, value in segments.settings(item["command"])]


class Matching:
    def match_cards(self) -> dict:
        """Returns:
            {"now", "cards"}: every card waiting on the operator, none held
            by a release in its undo window or while it applies, none another
            card hands over (replaced_rows()) and none dismissed
            (Triage.hidden_refs()); such a command card keeps its snapshot;
            an expired ask or decision stays, greyed by lapsed_card(),
            until the operator denies it or, for a bound one, a hook closes
            it.
        """
        now = time.time()
        claims = read_claims(self.council)
        names = self.names.listed()
        reviews = self.reviews.pending()
        labels = score_labels(self.scripts.skills)
        senders = {review["id"]: review.get("agent", "") for review in reviews}
        hidden = self.hidden_refs()
        jobs = self.jobs.rows()
        consoles = consoles_of(jobs)
        cards = [{**self.commit_card(review, born_of(senders[review["id"]], names, claims), labels), "to": requester_of(claims, senders[review["id"]])[0]} for review in reviews if not self.batches.holds("review", review["id"]) and not self.review_hidden(hidden, review["id"])]
        tasks = read_register(self.council / REGISTER)
        directory = self.directory(claims, read_rows(self.council / NEWS), now)
        self.ask_lanes()
        items = self.inbox_of(jobs, now, tasks, directory)
        marks, hub = cli_marks(tasks), open_tasks(jobs)
        blocked, kinds = self.blocked_rows(jobs, marks, now), blocked_kinds(open_of(jobs), marks)
        rows = [row for row in operator_rows(tasks) if row["check"] != "decision"]
        releasing = {f"operator:{row['task']}" for row in rows if self.batches.holds("operator", row["task"])} | {f"operator:{task}" for task in self.replaced_rows(tasks, items)}
        scan = self.tree.get()
        verified = {review_id for row in rows for review_id in signing.verified_reviews(row["command"])}
        approved = {review_id for review_id in verified if (review := self.reviews.get(review_id)) is not None and review["status"] == "approved"}
        expired = {review_id for review_id in approved if linked_status(self.reviews.get(review_id), now) == EXPIRED}
        handed = derived(jobs, latest_handed)
        backdrop = Backdrop(names, claims, scan, labels)
        for row in rows:
            if f"operator:{row['task']}" in releasing or self.row_hidden(hidden, row, consoles):
                continue
            owner = adder(tasks[row["task"]])
            lapsed = [review_id for review_id in signing.verified_reviews(row["command"]) if review_id in expired]
            kind = lapsed_kind(handed_kind(row, row_blocked_kind(row, kinds), approved), lapsed)
            why = lapsed_words(lapsed) if kind == APPROVAL_EXPIRED else row_blocked(row, blocked)
            if not why and self.awaits_files(row):
                kind, why = READING, UNREAD
            card = {**self.command_card(row, owner, born_of(owner, names, claims), scan, labels), "to": requester_of(claims, owner)[0], "blocked": why, "blocked_kind": kind, "declinable": kind == APPROVAL_EXPIRED, "blocked_by": row_blocked_by(row, marks, hub), "cli_since": cli_fields(row["task"], marks, hub).get("cli_since"), "not_before": row["not_before"] if row["waits"] else None,
                    "awaits": [review_id for review_id in signing.verified_reviews(row["command"]) if review_id not in approved]}
            cards.append(self.handed_card(card, handed.get(row["task"]), backdrop))
        cards += self.done_cards(handed, rows, now, backdrop)
        cards += [self.waiting_card(item, born_of(item["agent"], names, claims), scan, labels) for item in items if self.waits(item)]
        cards += [lapsed_card(self.waiting_card(item, born_of(item["agent"], names, claims), scan, labels), item) for item in self.lapsed_items(now, directory) if self.waits(item)]
        asked = {row["task"] for row in operator_rows(tasks) if row["check"] == "decision"}
        for answer in self.answers.listed():
            if answer["id"] not in asked:
                self.answers.remove(answer["id"])
        listed = {card["id"] for card in cards} | releasing | {review_card(review["id"]) for review in reviews}
        for store in (self.match_snapshots, self.merge_previews):
            for snapshot in store.listed():
                if snapshot["id"] not in listed:
                    store.remove(snapshot["id"])
        return {"now": now, "cards": self.with_work(with_lenses(with_heads(with_diffs([headline(card) for card in cards], self.kept / GITHUB), scan), self.council), now)}

    def match_served(self, watched: bool) -> dict:
        """Args:
            watched: whether a browser asks while its tab is visible and its
                Match deck shows, not a host script, a hidden tab or another
                page; only such a read counts as the operator's poll
                (match_visible()).

        Returns:
            {"cards", "bindings", "places"}: every match_cards() card as
            listed_card() lists it, and the agent name, fingerprint and per
            rebind replaces, per contested ask contested, of each binding that waits for the
            passkey, which lead the deck after a hub restart, nothing more; and
            places() of the approved rows that wait for the runner; no
            clock, so an unchanged deck answers the same bytes and its ETag
            holds; built once per live_state generation and ttl (DECK key).
        """
        if watched:
            self.match_watch.polled = time.time()
        return self.live_state.shared(DECK, lambda: {"cards": [listed_card(card) for card in self.match_watch.serve(self.match_cards()["cards"])], "bindings": [{name: row[name] for name in ("agent", "fingerprint", "replaces", "contested") if name in row} for row in self.callers_view()["pending"]], "places": self.places()})

    def match_diff(self, card_id: str) -> dict:
        """Returns:
            {"id", "hash", "files", "pr_diffs"} of the listed card card_id,
            with the text listed_card() leaves out, from MatchWatch.recent(),
            which match_served() fills anew once it does not hold the card;
            Missing for a card the deck does not list.
        """
        card = self.match_watch.recent(card_id)
        if card is None:
            self.match_served(False)
            card = self.match_watch.recent(card_id)
        if card is None:
            raise Missing(card_id)
        return {"id": card["id"], "hash": card["hash"], "files": card.get("files"), "pr_diffs": card.get("pr_diffs", [])}

    def match_visible(self, arguments: dict) -> dict:
        """Args:
            arguments: {"id"}: a card id such as decision:<id>, or the id
                its request returned.

        Returns:
            {"id", "listed", "operator_polled_s_ago"}: whether the deck lists
            that card now, and how many seconds ago a browser last read
            /api/match, None when none did since the hub started.
        """
        expect(arguments, ("id",))
        wanted = arguments["id"]
        if not isinstance(wanted, str) or not wanted:
            raise ToolError("id must be a card id or the id its request returned")
        listed = any(wanted in (card["id"], card["ref"]) for card in self.match_served(False)["cards"])
        polled = self.match_watch.polled
        return {"id": wanted, "listed": listed, "operator_polled_s_ago": None if polled is None else round(time.time() - polled, 1)}

    def pr_wanted(self) -> dict:
        """Returns:
            {refs}: the pull requests the open Match cards name, for the
            host GitHub client to fetch their diffs (requirement 135), read
            from the build match_served() shares with the browsers.
        """
        return wanted(self.match_served(False)["cards"])

    def match_closed(self) -> dict:
        """Returns:
            {"closed"}: how many asks, decisions and reviews left pending
            and hub jobs moved, so an approved card's stamp walks (383),
            and how often the places of the runner filled up or freed,
            since the hub started, read from the ledgers' counters without
            building a card or the state; a page that sees it move fetches
            Match and the state at once instead of at its next interval.
        """
        return {"closed": self.asks.moves + self.decisions.moves + self.reviews.moves + self.jobs.moves + self.runner_seen.moves}

    def handed_card(self, card: dict, job: dict | None, backdrop: Backdrop) -> dict:
        """Returns:
            card as progress_card() fronts it under the job a handover
            queued for its row; card itself for a row with no such job.
        """
        if job is None:
            return card
        return progress_card(card, job, self.source_face(job["source"], backdrop))

    def done_cards(self, handed: dict[str, dict], rows: list[dict], now: float, backdrop: Backdrop) -> list[dict]:
        """Args:
            handed: latest_handed().
            rows: the open command rows, whose own cards stand.

        Returns:
            The done_card() of every handover job that ended done and closed
            its row, while done_recently(), for a source whose record stays.
        """
        shown = {row["task"] for row in rows}
        faced = [(job, self.source_face(job["source"], backdrop)) for task, job in handed.items() if task not in shown and done_recently(job, now)]
        return [done_card(job, face) for job, face in faced if face is not None]

    def source_face(self, source: str, backdrop: Backdrop) -> dict | None:
        """Args:
            source: the card id of a handover job (handover.SOURCES).
            backdrop: what the cards of the page are built against.

        Returns:
            The card that review or decision showed when it was approved,
            None once its record is gone.
        """
        kind_name, _, source_id = source.partition(":")
        if kind_name == "review" and (review := self.reviews.get(source_id)) is not None:
            agent = review.get("agent", "")
            return {**self.commit_card(review, born_of(agent, backdrop.names, backdrop.claims), backdrop.labels), "to": requester_of(backdrop.claims, agent)[0], "review_repo": review.get("repo", "")}
        if kind_name == "decision" and (decision := self.decisions.get(source_id)) is not None:
            item = {**decision_item(item_base(), decision), "to": requester_of(backdrop.claims, decision["agent"])[0]}
            return self.waiting_card(item, born_of(decision["agent"], backdrop.names, backdrop.claims), backdrop.scan, backdrop.labels)
        return None

    def decidable(self, row: dict, held: Container[str]) -> bool:
        """Args:
            row: an operator row whose card the deck may show.
            held: the tasks an open job holds.

        Returns:
            Whether its card can be decided: declined (declinable()), also
            while a job of it waits, or accepted, without a row_blocked()
            reason once the runner has read its files or merge
            (awaits_files()).
        """
        return self.declinable(row) if row["task"] in held else not row_blocked(row, {}) and (not self.awaits_files(row) or self.declinable(row))

    def match_open(self, inbox: list[dict]) -> tuple[int, int]:
        """Returns:
            How many cards match_cards() lists that wait on the operator, by
            its filters without building them, as (decide, cli): decide the
            cards that can be decided, pending reviews, command rows that are
            decidable(), the inbox items waits() keeps
            and the sessions that wait for the passkey, each a Bind card
            (385 decision 6); cli the command cards of terminal rows (CLI
            only), which row_blocked() keeps out of decide.
        """
        hidden, replaced = self.hidden_refs(), self.replaced_rows(read_register(self.council / REGISTER), inbox)
        consoles = self.consoles()
        reviews = sum(1 for review in self.reviews.pending() if not self.batches.holds("review", review["id"]) and not self.review_hidden(hidden, review["id"]))
        held = self.open_jobs()
        dealt = [row for row in operator_rows(read_register(self.council / REGISTER)) if row["check"] != "decision" and row["task"] not in replaced and not self.batches.holds("operator", row["task"]) and not self.row_hidden(hidden, row, consoles)]
        rows = [row for row in dealt if row["task"] not in held]
        free = sum(1 for row in dealt if self.decidable(row, held))
        binds = len(self.callers_view()["pending"])
        return reviews + free + binds + sum(1 for item in inbox if self.waits(item)), sum(1 for row in rows if row["terminal"])

    @isolated(lambda review: (f"review:{review.get('id', '')}", "commit", str(review.get("id", ""))))
    def commit_card(self, review: dict, born: float | None, labels: dict | None) -> dict:
        live = review.get("live_tree")
        reason = "the staged tree changed since it was added" if live not in (None, review["tree"]) else ""
        try:
            files = bound_diff(self.reviews.pages, review)["diff"]
        except Missing:
            files = None
        preview = self.review_preview(review["id"])
        if preview is not None:
            files = preview.get("diff")
            reason = reason or ("HEAD moved since it was added" if preview.get("moved") else "")
        place = {"repo": repository_of(review.get("repo", "")), "branch": review["branch"], "worktree": review["worktree"]}
        return {
            "id": f"review:{review['id']}", "kind": "commit", "ref": review["id"], "agent": review.get("agent", ""), "born": born, "created_ts": iso_epoch(review["created"]),
            **place, "title": review["title"], "score": review.get("score", ""), "metrics": metric_chips(review.get("score", ""), labels, True), "gate": review.get("gate", ""),
            "hash": review["tree"], "live_hash": live or review["tree"],
            "stale": bool(reason), "stale_reason": reason, "files": files, "folds": diff_folds(files), "verdicts": self.seen_hunks.of(f"review:{review['id']}", files or []), "hunks": hunks_of(files or []), "command": "", "directory": review["worktree"], "reason": "",
            "diff_error": None if preview is None else preview.get("error"), "diff_sha256": review.get("diff_sha256", ""),
            "sealed_sha256": review.get("sealed_sha256", ""), "files_sha256": review.get("files_sha256", ""), "rules_sha256": review.get("rules_sha256", ""),
            "message": review.get("message", ""), "parent": review.get("parent", ""), "view": review.get("view", ""), "upstream": review.get("upstream", ""),
            "handover": handover_of(review), "root": hands_sudo([{"handover": handover_of(review)}]), "undrawn": self.waiting_gap(review),
        }

    def card_payload(self, row: dict) -> tuple[list[dict], str, dict | None]:
        """Returns:
            What a command card shows and is bound to: the runner's merge
            preview diff and merge_hash() for a git merge or commit-tree it previewed, else
            the files the runner listed for it and their hash; and the
            preview.
        """
        preview = self.preview_of(row)
        if preview is not None:
            return preview.get("diff", []), merge_hash(row, preview), preview
        files = self.card_files(row)
        return pages(row["command"], files) if self.files_of(row) is not None else [], listing_hash(row, files), None

    def waits(self, item: dict) -> bool:
        """Returns:
            Whether an inbox item is a Match card of its own: an ask, a
            choice, a rule request, or a decision row not yet answered with
            its current question, none held by a release in its undo window
            nor snoozed in Waits on Operator; commits and commands have their
            own cards.
        """
        if item["held"] or item["until"]:
            return False
        if item["kind"] == "operator":
            return item["check"] == "decision" and not item["settled"] and item["job"] is None and not item["answered"]
        return item["kind"] in WAITING

    @isolated(lambda item: (f"{item.get('kind', '')}:{item.get('id', '')}", "decision" if item.get("kind") == "operator" else str(item.get("kind", "")), str(item.get("id", ""))))
    def waiting_card(self, item: dict, born: float | None, scan: dict, labels: dict | None) -> dict:
        """Args:
            item: an inbox item waits() keeps.
            born: when its agent was first seen.
            scan: the branch tree.
            labels: the score labels.

        Returns:
            Its card: kind ask, decision (a choice or a decision row) or rule;
            entry names the inbox kind a release signs, metrics the scores
            its question, command or reason carries, message the commit
            message an ask's digest binds for a -F file, "" for none, raw
            whether the ask is a raw one, env the {name, value} of each
            variable a Bash ask's plain env prefixes set
            (shell_segments.settings()), which the card lists above the
            command, wants_diff whether its Accept waits for the diff of a
            pull request it names: for every ask but a readonly.harmless()
            one, undrawn why the page offers no Accept of a commit question
            and where to answer it (undrawn_words()), "" for any other.
        """
        files = []
        if item["kind"] == "ask" and item["diff"]:
            try:
                files = None if item["undrawn"] else stored_diff(self.reviews.pages, "ask", item["id"])["diff"]
            except Missing:
                files = None
        preview = self.ask_preview(item["id"]) if item["kind"] == "ask" and item["diff"] is None else None
        if preview is not None:
            files = preview.get("diff", [])
        repo, branch, worktree = place_of(item["directory"], scan) if item["directory"] else ("", "", "")
        shown = digest(json.dumps([item["title"], item["command"], item["detail"], asked(item["options"]), item["rule"]], sort_keys=True))
        return {
            "id": f"{item['kind']}:{item['id']}", "kind": "decision" if item["kind"] == "operator" else item["kind"], "entry": item["kind"], "ref": item["id"], "agent": item["agent"], "to": item["to"],
            "born": born, "created_ts": item["ts"], "repo": repo, "branch": branch, "worktree": worktree, "title": item["title"], "score": "",
            "metrics": metric_chips("\n".join((item["title"], item["command"], item["detail"])), labels, False), "gate": "", "hash": shown, "live_hash": shown, "stale": False, "stale_reason": "",
            "files": files, "folds": diff_folds(files), "verdicts": self.seen_hunks.of(f"{item['kind']}:{item['id']}", files or []), "hunks": hunks_of(files or []), "command": item["command"], "directory": item["directory"], "reason": item["detail"], "sha256": item["sha256"], "options": item["options"],
            "recommended": item["recommended"], "multi": item["multi"], "warnings": item["warnings"], "rule": item["rule"], "dry_run": item["dry_run"], "merge": preview_line(preview),
            "documents": item["documents"], "documents_sha256": item.get("documents_sha256", ""), **{key: item[key] for key in ("pictures", "window") if key in item}, "tool": item.get("tool", ""), "message": item.get("message", ""), "diff_sha256": item.get("diff_sha256", ""), "raw": bool(item.get("raw")), "undrawn": item.get("undrawn", ""),
            "env": env_chips(item), "root": hands_sudo(item["options"]), "wants_diff": item["kind"] != "ask" or not readonly.harmless(self.settings.get()["readonly"], item.get("tool", ""), item["command"]),
        }

    @isolated(lambda row: (f"operator:{row.get('task', '')}", "command", str(row.get("task", ""))))
    def command_card(self, row: dict, agent: str, born: float | None, scan: dict, labels: dict | None) -> dict:
        card_id = f"operator:{row['task']}"
        files, live, preview = self.card_payload(row)
        awaited = preview is None and self.files_of(row) is None
        snapshot = self.match_snapshots.get(card_id)
        same = snapshot is not None and snapshot["command_sha256"] == digest(row["command"])
        if not same or (preview is not None and not snapshot.get("previewed")) or (not awaited and awaited_in(snapshot)):
            self.match_snapshots.remove(card_id)
            snapshot = self.match_snapshots.insert(card_id, {"command_sha256": digest(row["command"]), "hash": live, "files": files, "previewed": preview is not None, "awaited": awaited, "taken": snapshot["taken"] if same else time.time()})
        stale = snapshot["hash"] != live
        merge = preview_line(preview)
        moved = "a payload file changed since it was added" if merge is None else "its diff changed since it was added" if merge["kind"] == TREE else "HEAD or the merge base moved since it was added"
        repo, branch, worktree = place_of(row["directory"], scan)
        return {
            "id": card_id, "kind": "command", "ref": row["task"], "agent": agent, "born": born, "created_ts": snapshot["taken"], "repo": repo, "branch": branch, "worktree": worktree,
            "title": row["command"], "score": "", "metrics": metric_chips(f"{row['command']}\n{row['why']}", labels, False), "gate": "", "hash": snapshot["hash"], "live_hash": live, "stale": stale,
            "stale_reason": moved if stale else "", "files": snapshot["files"], "folds": (diff_folds if snapshot.get("previewed") else payload_folds)(snapshot["files"]), "hunks": hunks_of(snapshot["files"]), "command": row["command"], "directory": row["directory"],
            "reason": row["why"], "sha256": digest(row["command"]), "merge": merge, "script": row["script"], "params": row["params"], "choices": choices(row),
            "root": runs_sudo(row["command"]), "refused": row["refused"], "need_gb": row["need_gb"],
            "pin_blocks": blocks(snapshot["files"]),
        }

    def live_payload(self, row: dict) -> str:
        return "" if self.awaits_files(row) else self.card_payload(row)[1]

    def bound_of(self, row: dict, raw: dict) -> list[dict]:
        """Args:
            row: the open operator row raw answers.
            raw: a checked inbox entry of kind operator.

        Returns:
            payload_bound() of the hash raw carries, [] without one.

        Raises:
            ToolError for an approval of a row whose pinned script blocks()
            names (377).
        """
        why = blocks(self.card_payload(row)[0]) if raw["verb"] == "approve" else ""
        if why:
            raise ToolError(why)
        return self.payload_bound(row, raw["payload"]) if "payload" in raw else []

    def payload_bound(self, row: dict, shown: object) -> list[dict]:
        """Args:
            row: the open operator row a Match release approves.
            shown: the payload hash its card showed the operator.

        Returns:
            The match item binding the approval to that hash.

        Raises:
            ToolError for a hash that is no hex digest; Conflict when the
            card's snapshot is gone or retaken, or a payload file changed
            since the card showed it.
        """
        if not isinstance(shown, str) or not signing.HASH.fullmatch(shown):
            raise ToolError("payload must be the hash the card showed")
        snapshot = self.match_snapshots.get(f"operator:{row['task']}")
        if snapshot is None or snapshot["command_sha256"] != digest(row["command"]) or snapshot["hash"] != shown or self.live_payload(row) != shown:
            raise Conflict({"id": row["task"], "status": "stale"})
        return [signing.match_item(f"operator:{row['task']}", shown)]

    def match_stale(self, body: bytes) -> dict:
        """Args:
            body: {"id", "tree"}: a pending review and the tree git
                write-tree prints in its worktree now; a tree other than the
                review's marks its card stale.
        """
        payload = decode(body)
        expect(payload, ("id", "tree"))
        review_id, tree = field(payload, "id"), field(payload, "tree")
        review = self.reviews.get(review_id)
        if review is None or review["status"] != "pending":
            raise Missing(review_id)
        self.reviews.change(review_id, {"live_tree": tree})
        return {"id": review_id, "stale": tree != review["tree"]}

    def match_opened(self, body: bytes, operator: str) -> dict:
        """Args:
            body: {"record", "ask"}: the hunk hashes (the card's hunks) of a
                file the operator opened in the Match detail view, and the
                hashes whose marks the page wants.
            operator: the signed-in operator's principal.

        Returns:
            {"seen": the hashes of ask that operator has opened, "kept":
            whether the store keeps marks}; while the hub enforces no SSO it
            keeps none and answers none, and a non-empty record raises
            Unsigned without touching the store.
        """
        payload = decode(body)
        expect(payload, ("record", "ask"))
        if self.sso_enforced():
            return {"seen": self.opened_hunks.opened(operator, payload["record"], payload["ask"]), "kept": True}
        if payload["record"]:
            raise Unsigned("the seen store keeps marks under single sign-on only; without it they stay in the page")
        return {"seen": [], "kept": False}

    def match_marks(self, body: bytes, operator: str) -> dict:
        """Args:
            body: {"card", "record", "verdict", "ask"}: the went-over marks
                and file verdicts of the Match detail view as
                seen.HunkMarks.mark() takes them, kept with or without
                single sign-on.
            operator: the signed-in operator's principal, seen.OPERATOR
                without single sign-on.

        Returns:
            What HunkMarks.mark() returns.
        """
        payload = decode(body)
        expect(payload, ("card", "record", "verdict", "ask"))
        self.seen_hunks.marks.inherit(operator, payload["card"], lambda: self.earlier_versions(payload["card"]))
        return self.seen_hunks.marks.mark(operator, payload["card"], payload["record"], payload["verdict"], payload["ask"])

    def match_snapshot(self, body: bytes) -> dict:
        """Args:
            body: {"task"}: an open operator row whose card takes its payload
                files as they are now.
        """
        payload = decode(body)
        expect(payload, ("task",))
        task = payload["task"]
        if not isinstance(task, str) or not task.startswith(OPERATOR) or not signing.TASK.fullmatch(task):
            raise ToolError("task must be an operator row")
        self.match_snapshots.remove(f"operator:{task}")
        card = next((card for card in self.match_cards()["cards"] if card["id"] == f"operator:{task}"), None)
        if card is None:
            raise Missing(task)
        return {"id": card["id"], "hash": card["hash"], "stale": card["stale"]}
