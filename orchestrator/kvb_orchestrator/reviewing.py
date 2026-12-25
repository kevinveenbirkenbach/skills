from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import time
import unicodedata
from pathlib import Path

from .council import HUMAN, read_claims
from .council import agent as radio_name
from .denying import requester_of
from .diffs import (
    DIFF_SUFFIX,
    FILES_SUFFIX,
    SEALED_SUFFIX,
    bound_diff,
    bound_documents,
    diff_bytes,
    drop_sealed,
    files_bytes,
    parent_of,
    part_of,
    rules_of,
    salt_of,
    sealed_bytes,
    stored_diff,
    stored_files,
    upstream_of,
    valid_diff,
    valid_files,
    valid_sealed,
    view_of,
)
from .errors import Conflict, Missing, ToolError, Unsigned
from .fields import MCP_WAIT_CAP, bounded, decode, expect, field, seconds, visible
from .foldreasons import FILE_KIND, diff_folds, file_digest, file_item
from .handover import PLACEHOLDER, add_args, row_spec
from .records import iso_epoch, linked_status
from .rendering import HTML, framed, kind_of, rendered
from .review_page import review_files
from .seen import REJECTED, SEEN, hunks_of, whole_hunks
from .signed import limits, review_signed, signing
from .skill_scripts import OPERATOR_SCRIPT, RADIO

PAGE_LIMIT = 32 << 20
NOTES_LIMIT = limits.NOTES_LIMIT
SCORE_LIMIT = 500
GATES = ("pass", "fail")
REQUEST = ("repo", "worktree", "branch", "tree", "title", "page", "notes", "gate", "score")
PART_DIGESTS = ("sealed_sha256", "files_sha256")
UNCOMMITTABLE = ("a review without a commit message cannot be committed (approval.py commit refuses it): "
                 "send the card with approval.py request --message, see the kvb-git-diff skill")
OPTIONAL = ("agent", "agent_session", "diff", "sealed", "files", "salt", *PART_DIGESTS, "rules_sha256", "message", "parent", "view", "upstream", "row")
SIDES = ("old", "new")
LISTED = ("id", "created", "worktree", "branch", "tree", "title")
STATE = ("id", "status", "tree", "decided")
PLACE = ("repo", "worktree", "branch")
CONTENT = ("tree", "parent")
DENIAL = ("channel", "reason", "to")
SETTLED = ("superseded_by", "withdrawn_reason", "withdrawn_by", *DENIAL)
APPROVED = "Operator approved"
WITHDRAWN = "withdrawn"
WITHDRAW_ROUTE = re.compile(r"/api/reviews/([0-9a-f]{16})/withdraw")
WITHDRAW_DIGEST = "withdraw_sha256"
TOKEN_BYTES = 16
WITHDRAW_TOKEN = re.compile(f"[0-9a-f]{{{TOKEN_BYTES * 2}}}")
WITHDRAWN_SHOWN = 600
BY_TOKEN = "token over HTTP"
BY_MCP = "{agent} (declared, over MCP)"
WITHDRAW_AUDIT = "review.withdrawn"
REFUSED_AUDIT = "review.withdraw_refused"
REFUSED_WINDOW = 60


def found(review: dict | None, review_id: str) -> dict:
    if review is None:
        raise ToolError(f"no review {review_id}")
    return review


def state_of(review: dict) -> dict:
    """Returns:
        The review's id, status, tree and decision time, its diff_sha256
        and the salt, commit message, parent, view and upstream approval.py verify
        recomputes it with, superseded_by
        once a newer review of its worktree and branch replaced it,
        withdrawn_reason and withdrawn_by, how the withdraw was proven,
        once it was withdrawn (245), and
        channel, reason and to of a denial with a note.
    """
    return {**{key: review[key] for key in STATE}, "diff_sha256": review.get("diff_sha256", ""), "salt": review.get("salt", ""), "message": review.get("message", ""), "parent": review.get("parent", ""), **{key: review[key] for key in ("view", "upstream") if review.get(key)}, **{key: review[key] for key in SETTLED if key in review}}


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def token_matches(review: dict, token: object) -> bool:
    """Returns:
        Whether token is the withdraw_token the review's request answered:
        its sha256 equals the stored digest (hmac.compare_digest); a review
        sent before 245 stores none and matches no token.
    """
    stored = review.get(WITHDRAW_DIGEST)
    if not isinstance(stored, str) or not isinstance(token, str) or not WITHDRAW_TOKEN.fullmatch(token):
        return False
    return hmac.compare_digest(token_digest(token), stored)


def folded(name: str) -> str:
    """Returns:
        The name as council.agent() reads it, NFKC-normalised first and
        case-folded after, so "Operator session" and "Operator (hub)" fold
        to the same name as HUMAN.
    """
    return radio_name(unicodedata.normalize("NFKC", name)).casefold()


def picked(review: dict, names: tuple[str, ...]) -> list:
    return [review.get(name) for name in names]


def declared_agent(arguments: dict) -> str:
    """Returns:
        The agent a request or MCP withdraw declares, stripped, "" without
        one; ToolError for a name that folded() turns into HUMAN, the hub's
        name for the human.
    """
    agent = field(arguments, "agent").strip() if "agent" in arguments else ""
    if folded(agent) == folded(HUMAN):
        raise ToolError(f"agent names the calling agent; {HUMAN} is the hub's name for the human")
    return agent


def withdraw_arguments(arguments: dict, names: tuple[str, ...]) -> tuple[str, object]:
    """Args:
        arguments: the MCP arguments or the HTTP body of a withdraw.
        names: the further argument names it must carry, id for MCP.

    Returns:
        (reason, token): the one-line reason of at most REASON_LIMIT visible
        characters, ToolError otherwise; the token as sent, None when
        absent, which withdraw() refuses as unsigned, not as malformed.
    """
    expect(arguments, (*names, "reason", *(("token",) if "token" in arguments else ())))
    return field(arguments, "reason"), arguments.get("token")


def withdrawn_rows(reviews: list[dict], begin: float, end: float) -> list[dict]:
    """Returns:
        id, by (withdrawn_by: how the withdraw was proven), title, reason
        and decided of each review withdrawn between begin and end; an open
        hub toasts each once (245).
    """
    rows = []
    for review in reviews:
        decided = iso_epoch(review.get("decided"))
        if review["status"] == WITHDRAWN and decided is not None and begin <= decided <= end:
            rows.append({"id": review["id"], "by": review.get("withdrawn_by", ""), "title": review["title"], "reason": review.get("withdrawn_reason", ""), "decided": decided})
    return rows


def proven(review: dict) -> dict:
    return {**state_of(review), "proof": review.get("proof")}


def review_row(review: dict) -> dict:
    created = datetime.datetime.fromisoformat(review["created"]).timestamp()
    return {**{key: review[key] for key in LISTED}, "notes": review["notes"], "created_ts": created, "files": review.get("files")}


class Reviewing:
    def read_page(self, page: str) -> bytes:
        path = Path(page)
        resolved = path.resolve()
        inside = ".." not in path.parts and path.is_relative_to(self.pages) and resolved.is_relative_to(self.pages.resolve())
        if not inside or path.suffix != ".html" or resolved.suffix != ".html":
            raise ToolError(f"page must be an .html file under {self.pages}")
        try:
            descriptor = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError as error:
            raise ToolError(f"page {page}: {error.strerror}") from error
        with os.fdopen(descriptor, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise ToolError(f"page {page} is not a regular file")
            data = handle.read(PAGE_LIMIT + 1)
        if len(data) > PAGE_LIMIT:
            raise ToolError(f"page {page} exceeds {PAGE_LIMIT} bytes")
        return data

    def request(self, arguments: dict) -> dict:
        expect(arguments, (*REQUEST, *(name for name in OPTIONAL if name in arguments)))
        fields = {name: field(arguments, name) for name in ("repo", "worktree", "branch", "tree", "title")}
        notes, message = arguments["notes"], arguments.get("message", "")
        for name, text in (("notes", notes), ("message", message)):
            if not isinstance(text, str) or len(text) > NOTES_LIMIT:
                raise ToolError(f"{name} must be text of at most {NOTES_LIMIT} characters")
        if not message.strip():
            raise ToolError(UNCOMMITTABLE)
        visible([{"message": line} for line in message.split("\n")])
        if arguments["gate"] not in GATES:
            raise ToolError("gate must be pass or fail")
        score = " ".join(bounded(arguments, "score", SCORE_LIMIT).split())
        agent = declared_agent(arguments)
        agent_session = field(arguments, "agent_session") if "agent_session" in arguments else ""
        diff = valid_diff(arguments["diff"], self.settings.get()["diffs"]["never"]) if "diff" in arguments else None
        sealed = valid_sealed(arguments["sealed"], diff) if "sealed" in arguments else None
        files = valid_files(arguments["files"], diff) if "files" in arguments else None
        if diff is None and any(name in arguments for name in PART_DIGESTS):
            raise ToolError("sealed_sha256 and files_sha256 bind the parts of a shipped diff; a review without diff names neither")
        salt = salt_of(arguments)
        parts = {**{name: part_of(arguments, name.removesuffix("_sha256"), value, salt) for name, value in zip(PART_DIGESTS, (sealed, files), strict=True)}, "rules_sha256": rules_of(arguments)}
        page = self.read_page(field(arguments, "page"))
        row = self.checked_row(arguments["row"], "review", agent, agent_session) if "row" in arguments else None
        parent = parent_of(arguments)
        view = view_of(arguments, diff, parent)
        upstream = upstream_of(arguments, view)
        bound = {**parts, "diff_sha256": signing.bound_digest(diff, parts["sealed_sha256"], parts["files_sha256"], parts["rules_sha256"], message, parent, view, upstream)}
        extra = {"notes": notes, "message": message, "parent": parent, **({"view": view} if view else {}), **({"upstream": upstream} if upstream else {}), "gate": arguments["gate"], "score": score, "agent": agent, **({"agent_session": agent_session} if agent_session else {}), "diff_files": None if diff is None else len(diff), "salt": salt, **bound, **({"row": row} if row else {})}
        attached = {} if diff is None else {DIFF_SUFFIX["review"]: diff_bytes(diff)}
        if sealed:
            attached[SEALED_SUFFIX["review"]] = sealed_bytes(sealed)
        if files:
            attached[FILES_SUFFIX["review"]] = files_bytes(files)
        token = secrets.token_hex(TOKEN_BYTES)
        review = self.reviews.submit({**fields, "title": fields["title"].strip(), **extra, WITHDRAW_DIGEST: token_digest(token)}, page, review_files(page), attached)
        self.automate("review", review)
        return {"id": review["id"], "status": review["status"], "url": self.url(), "withdraw_token": token}

    def checked_row(self, raw: object, kind_name: str, agent: str, agent_session: str) -> dict:
        """Args:
            kind_name: the source kind (handover.SOURCES) that hands it over.

        Returns:
            The row_spec() of raw once operator.py add --dry-run takes it
            (173), so a row the approval could not add fails the request.
        """
        spec = row_spec(raw)
        done = self.scripts.run(OPERATOR_SCRIPT, add_args(spec, f"{kind_name}:{PLACEHOLDER}", agent, agent_session, True))
        if done["code"] != 0:
            raise ToolError(f"the row is refused: {done['stderr'].strip()[-500:]}")
        return spec

    def check_bound_rows(self, options: list[dict], asker: str) -> None:
        """Args:
            options: the parsed options of a decision.
            asker: the asking agent, whose rows they may bind.
        """
        for option in options:
            if option.get("row"):
                self.checked_row(option["row"], "decision", asker, "")

    def diff_of(self, kind_name: str, item_id: str) -> dict:
        """Returns:
            The stored diff with verdicts: per path and hunk what another
            card decided on it, seen or rejected, when and on which card
            (179, 231), and folds: per path why the hub ships it closed and
            the digest its audit rows are kept under (241), and hunks: per
            path its hunk hashes (seen.hunks_of()), which the page asks the
            operator's seen memory about (321); a review's only while it is
            the diff its record binds (diffs.bound_diff()).
        """
        review = self.reviews.get(item_id) if kind_name == "review" else None
        found = bound_diff(self.reviews.pages, review) if review is not None else stored_diff(self.reviews.pages, kind_name, item_id)
        return {**found, "verdicts": self.seen_hunks.of(f"{kind_name}:{item_id}", found["diff"]), "folds": diff_folds(found["diff"]), "hunks": hunks_of(found["diff"])}

    def remember_hunks(self, kind_name: str, item_id: str, title: str, verdict: str) -> None:
        """Args:
            kind_name: the decided card's kind.
            item_id: its id.
            title: its title, named in the fold tooltip.
            verdict: seen.SEEN once accepted, seen.REJECTED once rejected;
                each file of the card's diff gets one audit row of it under
                its foldreasons.file_digest() (241).
        """
        try:
            diff = stored_diff(self.reviews.pages, kind_name, item_id)["diff"]
        except Missing:
            return
        card = f"{kind_name}:{item_id}"
        self.seen_hunks.decide(card, title, diff, verdict)
        self.audit.extend(FILE_KIND, "operator", [(file_item(file_digest(entry)), {"action": verdict, "path": entry["path"], "card": card, "title": title}) for entry in diff])

    def whole_text(self, kind_name: str, item_id: str, query: dict[str, list[str]]) -> tuple[str, str, str]:
        """Returns:
            The path, side and stored whole text that query names: one path
            and side old or new of the item's whole files.

        Raises:
            ToolError for a query without exactly one path and side; Missing
            for an item, path or side that has no whole text, and for an
            item no longer pending, whose sealed and whole files are then
            deleted.
        """
        paths, sides = query.get("path", []), query.get("side", [])
        if len(paths) != 1 or len(sides) != 1 or sides[0] not in SIDES:
            raise ToolError("name exactly one path and one side, old or new")
        record, status = self.sealed_status(kind_name, item_id, time.time())
        if status != "pending":
            if record is not None:
                drop_sealed(self.reviews.pages, kind_name, item_id)
            raise Missing(item_id)
        text = self.bound_files(kind_name, record, stored_files(self.reviews.pages, kind_name, item_id)).get(paths[0], {}).get(sides[0])
        if not isinstance(text, str):
            raise Missing(paths[0])
        return paths[0], sides[0], text

    def bound_files(self, kind_name: str, record: dict, files: dict[str, dict]) -> dict[str, dict]:
        """Returns:
            files, the item's stored whole files: a review's while
            bound_review() holds, a decision's while bound_documents()
            holds; Missing otherwise.
        """
        if kind_name == "review":
            return self.bound_review(record, "files", files)
        return bound_documents(record, files) if kind_name == "decision" else files

    def file_of(self, kind_name: str, item_id: str, query: dict[str, list[str]]) -> dict:
        """Returns:
            The whole text query names, rendered; a decision document's also
            as text, from which the page recomputes the documents digest a
            pick signs (signing.documents_digest()).
        """
        path, side, text = self.whole_text(kind_name, item_id, query)
        return {"kind": kind_name, "id": item_id, "path": path, "side": side, **rendered(path, text), **({"text": text} if kind_name == "decision" else {})}

    def frame_of(self, kind_name: str, item_id: str, query: dict[str, list[str]], nonce: str) -> bytes:
        path, _, text = self.whole_text(kind_name, item_id, query)
        if kind_of(path) != HTML:
            raise ToolError("only an .html file renders in a frame")
        return framed(text, nonce)

    def review_proof(self, review_id: str) -> dict:
        review = self.reviews.get(review_id)
        if review is None:
            raise Missing(review_id)
        return proven(review)

    def verdict(self, review_id: str, status: str, body: bytes) -> dict:
        review = self.reviews.get(review_id)
        if review is None:
            raise Missing(review_id)
        proof = None
        if status == "approved":
            payload = decode(body)
            expect(payload, ("proof",))
            proof = self.covered(payload["proof"], [review_signed(review)], time.time())
        decided, changed = self.reviews.decide(review_id, {"status": status, "proof": proof})
        if not changed:
            raise Conflict(state_of(decided))
        self.remember_hunks("review", review_id, decided["title"], SEEN if status == "approved" else REJECTED)
        if status == "approved":
            self.tell_approved(decided, proof)
        return state_of(decided)

    def tell_approved(self, review: dict, proof: dict | None) -> str:
        """Returns:
            The radio address that got one call naming the approved review,
            its title, tree, the approval's expiry and, for a review with a
            row, that the hub runs that row (383); empty when the requesting
            agent is unknown or the call failed.
        """
        address = requester_of(read_claims(self.council), review.get("agent", ""))[1]
        if not address:
            return ""
        expires = (proof or {}).get("payload", {}).get("expires")
        until = datetime.datetime.fromtimestamp(expires, datetime.UTC).strftime("%Y-%m-%d %H:%M UTC") if isinstance(expires, (int, float)) else "unknown"
        row = f"; the hub runs its row operator/{review['row']['slug']}, its outcome reaches you, add no commit row" if review.get("row") else ""
        text = f"{APPROVED}: review {review['id']} ({review['title']}), tree {review['tree']}, approval expires {until}{row}"
        return address if self.scripts.run(RADIO, ["send", "call", "--to", address, "--session", HUMAN, text])["code"] == 0 else ""

    def status(self, arguments: dict) -> dict:
        expect(arguments, ("id",))
        review_id = field(arguments, "id")
        return proven(found(self.reviews.get(review_id), review_id))

    def wait(self, arguments: dict) -> dict:
        expect(arguments, ("id", "timeout_seconds"))
        review_id = field(arguments, "id")
        timeout = seconds(arguments, "timeout_seconds", MCP_WAIT_CAP)
        return proven(found(self.reviews.wait(review_id, timeout), review_id))

    def pending(self, arguments: dict) -> dict:
        expect(arguments, ())
        return {"reviews": [{key: review[key] for key in LISTED} for review in self.reviews.pending()]}

    def carded(self, card: object) -> dict | None:
        """Returns:
            The review of a commit card a page names, None for any other id.
        """
        return self.reviews.get(card.removeprefix("review:")) if isinstance(card, str) and card.startswith("review:") else None

    def earlier_versions(self, card: object) -> dict[str, set[str]]:
        """Args:
            card: the Match card id a page names.

        Returns:
            Per card id of a review sent before it for the same repository,
            worktree and branch, newest first, the hashes of card's hunks
            whose marks from there still hold: every one when that review
            has the same tree and parent, else its whole_hunks(); {} for any
            card but a commit card the deck lists.
        """
        review = self.carded(card)
        if review is None:
            return {}
        try:
            files = self.match_diff(card)["files"] or []
        except Missing:
            return {}
        every = {value for hashes in hunks_of(files).values() for value in hashes}
        whole = whole_hunks(files)
        older = self.reviews.copied(lambda each: picked(each, PLACE) == picked(review, PLACE) and each["created"] < review["created"])
        return {f"review:{each['id']}": every if picked(each, CONTENT) == picked(review, CONTENT) else whole for each in sorted(older, key=lambda each: each["created"], reverse=True)}

    def withdraw(self, review_id: str, token: object, reason: str, by: str, now: float) -> dict:
        """Args:
            review_id: the review to withdraw.
            token: its withdraw_token as sent.
            reason: the checked one-line reason.
            by: how the withdraw is proven, BY_TOKEN or BY_MCP filled in;
                stored as withdrawn_by and the actor of its audit row.
            now: the time of the call, epoch seconds.

        Returns:
            state_of() the review once withdrawn: the pending only transition
            (ledger.decide) to withdrawn with withdrawn_reason and
            withdrawn_by, which also deletes its sealed patches and whole
            files; one WITHDRAW_AUDIT row records it.

        Raises:
            Missing for an unknown review; Unsigned unless token_matches(),
            after refused(); Conflict with state_of() a review no longer
            pending, unchanged, its status as a commit row sees it
            (records.linked_status()).
        """
        review = self.reviews.get(review_id)
        if review is None:
            raise Missing(review_id)
        if not token_matches(review, token):
            self.refused(review_id, by, now)
            raise Unsigned("forbidden: the token is not the withdraw_token of this review")
        decided, changed = self.reviews.decide(review_id, {"status": WITHDRAWN, "withdrawn_reason": reason, "withdrawn_by": by})
        if decided is None:
            raise Missing(review_id)
        if not changed:
            raise Conflict({**state_of(decided), "status": linked_status(decided, now)})
        self.audit.append(WITHDRAW_AUDIT, by, f"review:{review_id}", {"by": by, "reason": reason, "title": decided["title"]})
        return state_of(decided)

    def refused(self, review_id: str, by: str, now: float) -> None:
        """Args:
            review_id: the review a wrong token was sent for.
            by: how the withdraw was tried, the actor of the row.
            now: the time of the try; a REFUSED_AUDIT row stamped with it is
                written unless the review got one less than REFUSED_WINDOW
                seconds before, so a burst of wrong tokens writes one row a
                minute.
        """
        item = f"review:{review_id}"
        with self.reviews.changed:
            if not any(row["kind"] == REFUSED_AUDIT and now - json.loads(row["payload"]).get("at", 0) < REFUSED_WINDOW for row in self.audit.item_rows(item)):
                self.audit.append(REFUSED_AUDIT, by, item, {"by": by, "at": now})

    def withdraw_review(self, review_id: str, body: bytes) -> dict:
        reason, token = withdraw_arguments(decode(body), ())
        return self.withdraw(review_id, token, reason, BY_TOKEN, time.time())

    def review_withdraw(self, arguments: dict) -> dict:
        """Returns:
            withdraw() for the MCP tool, proven by the token and the agent
            the calling session declares; its refusals become ToolError, the
            text the tool answers with isError.
        """
        reason, token = withdraw_arguments(arguments, ("id", "agent"))
        review_id = field(arguments, "id")
        try:
            return self.withdraw(review_id, token, reason, BY_MCP.format(agent=declared_agent(arguments)), time.time())
        except Missing:
            raise ToolError(f"no review {review_id}") from None
        except Unsigned as error:
            raise ToolError(str(error)) from None
        except Conflict as error:
            raise ToolError(f"review {review_id} is {error.payload['status']}, not pending; nothing changed") from None
