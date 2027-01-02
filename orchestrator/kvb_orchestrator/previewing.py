from __future__ import annotations

import re
import time

from .diffimages import store_images, taken_images
from .diffs import (
    bound,
    bound_diff,
    bound_part,
    part_of,
    rules_of,
    sealed_file,
    store_diff,
    store_files,
    store_sealed,
    valid_diff,
    valid_files,
    valid_sealed,
)
from .errors import Conflict, Missing, ToolError
from .fields import bounded, decode, expect, field
from .payloads import listing_hash, shown_files, valid_listing
from .register import OPERATOR, REGISTER, operator_rows, read_register
from .signed import segments, signing

OBJECT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
ERROR_LIMIT = 500
SHOWN = ("task", "command", "head", "base", "target", "diff")
FAILED = ("task", "command", "head", "error")
REVIEW_SHOWN = ("id", "head", "diff")
REVIEW_PARTS = ("files", "images", "sealed", "sealed_sha256", "files_sha256", "rules_sha256")
SEALING_FAILED = "sealing_failed"
REVIEW_FAILED = ("id", "head", "error")
ASK_SHOWN = ("ask", "head", "base", "target", "diff")
ASK_FAILED = ("ask", "head", "error")
MERGE = "merge"
TREE = "commit-tree"
KINDS = (MERGE, TREE)
FILES = "files"
LISTED = ("task", "command", "directory", "files")
SHELL = "Bash"
FILES_ON_CARD = "Its command names files that only its Match card shows"
MERGE_ON_CARD = "Only its Match card shows what this merge brings"
merge_hash = shown_files.preview_hash


def card_id(task: str) -> str:
    return f"operator:{task}"


def review_card(review_id: str) -> str:
    return f"review:{review_id}"


def ask_card(ask_id: str) -> str:
    return f"ask:{ask_id}"


def previewable(ask: dict, now: float) -> bool:
    """Returns:
        Whether the runner may preview an ask: a pending, unexpired Bash ask
        in an absolute directory whose hook shipped no diff.
    """
    return ask["status"] == "pending" and ask["expires"] > now and ask["tool"] == SHELL and ask.get("diff_files") is None and ask["cwd"].startswith("/")


def preview_line(preview: dict | None) -> dict | None:
    """Returns:
        What a Match card shows of a runner preview: its kind, MERGE or
        TREE, with head, base, target and error, "" for each it lacks; None
        without a preview.
    """
    return None if preview is None else {"kind": preview.get("kind", MERGE), **{key: preview.get(key, "") for key in ("head", "base", "target", "error")}}


def object_id(payload: dict, name: str, empty: bool) -> str:
    value = payload[name]
    if not isinstance(value, str) or not (OBJECT_ID.fullmatch(value) or (empty and value == "")):
        raise ToolError(f"{name} must be a full git object id")
    return value


class Previewing:
    def open_rows(self) -> list[dict]:
        held = self.open_jobs()
        return [row for row in operator_rows(read_register(self.council / REGISTER)) if row["check"] != "decision" and row["task"] not in held]

    def preview_of(self, row: dict) -> dict | None:
        """Returns:
            The runner's merge preview of the row's command, None when it
            sent none for this command.
        """
        found = self.merge_previews.get(card_id(row["task"]))
        return found if found is not None and found["command"] == row["command"] and found.get("kind") != FILES else None

    def shown_anew(self, task: str) -> None:
        """Args:
            task: the row of a job about to be booked refused, before the
                booking, so a hub that stops in between hears of it again:
                its card is built from what the runner finds next, not from
                what it refused, and still says when a file of the row
                changed.
        """
        key = card_id(task)
        found = self.merge_previews.get(key)
        self.merge_previews.remove(key)
        if found is not None and found.get("kind") != FILES:
            self.match_snapshots.remove(key)

    def files_of(self, row: dict) -> dict | None:
        """Returns:
            What the runner listed for the files the row's command names:
            {command, directory, files, hash}; None when it listed none for
            this command in this directory.
        """
        found = self.merge_previews.get(card_id(row["task"]))
        return found if found is not None and found.get("kind") == FILES and all(found[key] == row[key] for key in ("command", "directory")) else None

    def card_files(self, row: dict) -> list[dict]:
        """Returns:
            The files of files_of() the row, none before the runner listed any.
        """
        found = self.files_of(row)
        return [] if found is None else found["files"]

    def awaits_files(self, row: dict) -> bool:
        """Returns:
            Whether the runner has neither listed the files of the row's
            command nor previewed its merge, so no card shows it yet.
        """
        return self.preview_of(row) is None and self.files_of(row) is None and row["directory"].startswith("/")

    def on_card(self, row: dict) -> str:
        """Returns:
            Why the row can only be approved on its Match card, as the runner
            refuses it otherwise: MERGE_ON_CARD for a git merge or
            commit-tree, FILES_ON_CARD once the runner said so of the files
            it listed; "" for a row any place can approve, and while the
            runner has not read its files.
        """
        words = segments.git_words(row["command"], row["directory"])
        if words is not None and words[1][0] in KINDS:
            return MERGE_ON_CARD
        found = self.files_of(row)
        return FILES_ON_CARD if found is not None and found.get("needs_card") else ""

    def signed_evidence(self, item: dict) -> dict | None:
        """Args:
            item: a release's operator item.

        Returns:
            {"shown"}, what its Match card showed, for the runner to compare
            again before the command starts: the command and
            shown_files.bound() of the files it listed, or, for a merge, the
            command, HEAD, error ("" for none) and merge_hash() of its
            preview; null for a row released without its card. None once the
            hub holds nothing whose hash is the signed one.
        """
        if not item.get("bound"):
            return {"shown": None}
        row = next((row for row in operator_rows(read_register(self.council / REGISTER)) if row["task"] == item["id"]), None)
        if row is None:
            return None
        signed = {bound["hash"] for bound in item["bound"]}
        preview, files = self.preview_of(row), self.card_files(row)
        if preview is not None and signed == {merge_hash(row, preview)}:
            return {"shown": {"command": row["command"], "head": preview["head"], "error": preview.get("error", ""), "hash": merge_hash(row, preview)}}
        return {"shown": {"command": row["command"], "files": shown_files.bound(files)}} if signed == {listing_hash(row, files)} else None

    def unsealed(self, review: dict, seen: dict) -> bool:
        """Returns:
            Whether the hub binds sealed patches for the preview-built review
            yet holds none to reveal, and has not failed to take them from
            the runner, so preview_rows() asks the runner for them again.
        """
        bound_some = review.get("diff_sha256") and review.get("sealed_sha256") not in (None, "", signing.part_digest({}, review.get("salt", "")))
        return bool(bound_some) and not seen.get(SEALING_FAILED) and not sealed_file(self.reviews.pages, "review", review["id"]).is_file()

    def reseal(self, review: dict, found: dict, payload: dict) -> None:
        """Args:
            review: a preview-built review the hub bound, holding no sealed patches (unsealed()).
            found: its bound preview, whose diff the sealed patches must belong to.
            payload: a later runner preview of the same HEAD shipping sealed.
        """
        try:
            sealed = valid_sealed(payload["sealed"], found["diff"])
            matches = part_of(payload, "sealed", sealed, review.get("salt", "")) == review["sealed_sha256"]
        except ToolError:
            matches = False
        if matches:
            with self.reviews.changed:
                if (self.reviews.get(review["id"]) or {}).get("status") == "pending":
                    store_sealed(self.reviews.pages, "review", review["id"], sealed)
        else:
            self.merge_previews.change(review_card(review["id"]), {SEALING_FAILED: True})

    def shipped(self, review_id: str) -> bool:
        return bool((self.reviews.get(review_id) or {}).get("diff_files"))

    def review_preview(self, review_id: str) -> dict | None:
        """Returns:
            The runner's diff of a review that shipped none, its staged tree
            against its worktree's HEAD: {head, diff} or {head, error}, with
            moved, the HEAD it saw later, once HEAD moved; None before any,
            and None for a diff that is not the one the review's
            diff_sha256 binds (record_review_preview() binds the first).
        """
        found = None if self.shipped(review_id) else self.merge_previews.get(review_card(review_id))
        review = self.reviews.get(review_id)
        if found is None or "diff" not in found:
            return found
        return found if review is not None and bound(found["diff"], review) else None

    def bound_review(self, review: dict, part: str, value: dict) -> dict:
        """Returns:
            bound_part() of the review's stored sealed patches or whole
            files, while the diff the hub serves for it, its own or its
            runner preview's, is the one its diff_sha256 binds; Missing
            otherwise.
        """
        if self.shipped(review["id"]):
            bound_diff(self.reviews.pages, review)
        elif "diff" not in (self.review_preview(review["id"]) or {}):
            raise Missing(review["id"])
        return bound_part(review, part, value)

    def ask_preview(self, ask_id: str) -> dict | None:
        """Returns:
            The runner's commit-tree preview of an ask whose hook shipped no
            diff: {kind, head, base, target, diff} or {kind, head, error};
            None before any.
        """
        return self.merge_previews.get(ask_card(ask_id))

    def row_to_preview(self, row: dict) -> dict:
        """Returns:
            The row for preview_rows(); a list whose needs_card nobody said,
            as an older hub or runner left it, counts as none, so the runner
            sends it again with it.
        """
        preview, files = self.preview_of(row), self.files_of(row)
        return {"task": row["task"], "command": row["command"], "directory": row["directory"], "head": None if preview is None else preview.get("head"), "files": files.get("hash") if files is not None and isinstance(files.get("needs_card"), bool) else None}

    def review_to_preview(self, review: dict) -> dict:
        seen = self.merge_previews.get(review_card(review["id"])) or {}
        return {"id": review["id"], "worktree": review["worktree"], "tree": review["tree"], "salt": review.get("salt", ""),
                "head": None if self.unsealed(review, seen) else seen.get("moved") or seen.get("head")}

    def ask_to_preview(self, ask: dict) -> dict:
        preview = self.ask_preview(ask["id"])
        return {"id": ask["id"], "command": ask["command"], "cwd": ask["cwd"], "head": None if preview is None else preview.get("head")}

    def preview_rows(self) -> dict:
        """Returns:
            {"rows", "reviews"}: every open operator row in an absolute
            directory with the HEAD of the preview the hub holds and the
            hash of the files it holds, each None for none, for the runner
            to preview the git merges among them and to list the files the
            others name; and
            every pending review in an absolute worktree that shipped no
            diff, with its tree, its salt and the HEAD the hub last saw, for
            the runner to diff the tree against HEAD; and "asks", every ask
            previewable() keeps, with the parent of the preview the hub
            holds, None for none, for the runner to preview the git
            commit-trees among them.
        """
        now = time.time()
        return {
            "rows": [self.row_to_preview(row) for row in self.open_rows() if row["directory"].startswith("/")],
            "reviews": [self.review_to_preview(review) for review in self.reviews.pending() if review["worktree"].startswith("/") and not self.shipped(review["id"])],
            "asks": [self.ask_to_preview(ask) for ask in self.asks.waiting(now) if previewable(ask, now)],
        }

    def record_ask_preview(self, payload: dict) -> dict:
        expect(payload, ASK_FAILED if "error" in payload else ASK_SHOWN)
        ask_id = payload["ask"]
        ask = self.asks.get(ask_id) if isinstance(ask_id, str) else None
        if ask is None or not previewable(ask, time.time()):
            raise Missing(str(ask_id))
        record = {"kind": TREE, "head": object_id(payload, "head", False), "taken": time.time()}
        if "error" in payload:
            record["error"] = bounded(payload, "error", ERROR_LIMIT)
        else:
            record.update(base=object_id(payload, "base", False), target=object_id(payload, "target", False), diff=valid_diff(payload["diff"], self.settings.get()["diffs"]["never"]))
        key = ask_card(ask["id"])
        self.merge_previews.remove(key)
        self.merge_previews.insert(key, record)
        return {"id": key, "head": record["head"]}

    def record_review_preview(self, payload: dict) -> dict:
        """Args:
            payload: {id, head, diff} with files, the whole files of the
                File mode (valid_files), and images, its changed pictures
                (diffimages.valid_images()), when the runner shipped them,
                sealed_sha256 and files_sha256 (diffs.part_of()) for the
                sealed patches it keeps and whole files it left out, and
                rules_sha256 (diffs.rules_of()); or {id, head, error}.

        Returns:
            {id, head}; the first diff binds the review: its
            signing.bound_digest() with the part digests becomes the
            review's diff_sha256, with head as the parent it binds, which
            the operator's signature covers and approval.py verify
            recomputes, and no later preview replaces it.
        """
        expect(payload, REVIEW_FAILED if "error" in payload else REVIEW_SHOWN + tuple(name for name in REVIEW_PARTS if name in payload))
        review_id = field(payload, "id")
        review = self.reviews.get(review_id)
        if review is None or review["status"] != "pending":
            raise Missing(review_id)
        head = object_id(payload, "head", "error" in payload)
        key = review_card(review_id)
        found = self.merge_previews.get(key)
        if found is not None and "diff" in found and found["head"] != head:
            self.merge_previews.change(key, {"moved": head})
            return {"id": key, "head": head}
        if review.get("diff_sha256"):
            if found is not None and "diff" in found and "sealed" in payload and self.unsealed(review, found):
                self.reseal(review, found, payload)
            return {"id": key, "head": found["head"] if found is not None else head}
        record = {"head": head, "taken": time.time()}
        if "error" in payload:
            record["error"] = bounded(payload, "error", ERROR_LIMIT)
        else:
            record["diff"] = valid_diff(payload["diff"], self.settings.get()["diffs"]["never"])
            files = valid_files(payload["files"], record["diff"]) if "files" in payload else None
            sealed = valid_sealed(payload["sealed"], record["diff"]) if "sealed" in payload else None
            images = taken_images(payload, record["diff"], files)
            salt = review.get("salt", "")
            parts = {"sealed_sha256": part_of(payload, "sealed", sealed, salt), "files_sha256": part_of(payload, "files", files, salt), "rules_sha256": rules_of(payload)}
            with self.reviews.changed:
                if (self.reviews.get(review_id) or {}).get("status") != "pending":
                    raise Missing(review_id)
                if files:
                    store_files(self.reviews.pages, "review", review_id, files)
                store_images(self.reviews.pages, "review", review_id, images)
                if sealed:
                    store_sealed(self.reviews.pages, "review", review_id, sealed)
                store_diff(self.reviews.pages, "review", review_id, record["diff"])
                self.reviews.change(review_id, {**parts, "drawn_files": len(record["diff"]), "parent": head, "diff_sha256": signing.bound_digest(record["diff"], parts["sealed_sha256"], parts["files_sha256"], parts["rules_sha256"], review.get("message", ""), head, "", "")})
        self.merge_previews.remove(key)
        self.merge_previews.insert(key, record)
        return {"id": key, "head": head}

    def previewed_row(self, payload: dict) -> dict:
        task = payload["task"]
        if not isinstance(task, str) or not task.startswith(OPERATOR) or not signing.TASK.fullmatch(task):
            raise ToolError("task must be an operator row")
        row = next((row for row in self.open_rows() if row["task"] == task), None)
        if row is None:
            raise Missing(task)
        if any(payload[key] != row[key] for key in ("command", "directory") if key in payload):
            raise Conflict({"id": task, "status": "changed"})
        return row

    def record_files(self, payload: dict) -> dict:
        """Args:
            payload: LISTED, and needs_card, whether the runner refuses the
                row without that list, None from an older runner.
        """
        needs_card = payload.pop("needs_card", None)
        if needs_card is not None and not isinstance(needs_card, bool):
            raise ToolError("needs_card must be true or false")
        expect(payload, LISTED)
        row = self.previewed_row(payload)
        files = valid_listing(payload["files"])
        key = card_id(row["task"])
        self.merge_previews.remove(key)
        self.merge_previews.insert(key, {"command": row["command"], "directory": row["directory"], "kind": FILES, "files": files, "needs_card": needs_card, "hash": listing_hash(row, files), "taken": time.time()})
        return {"id": key}

    def record_preview(self, body: bytes) -> dict:
        """Args:
            body: from the runner, {task, command, head, base, target, diff}
                for a git merge row, or {task, command, head, error} when it
                could not preview it, each with kind TREE for a git
                commit-tree row (head and base its parent, target its
                tree); {id, head, diff} or {id, head, error} for a review
                that shipped no diff; {ask, head, base, target, diff} or
                {ask, head, error} for the commit-tree of an ask
                previewable() keeps; {task, command, directory, files,
                needs_card} with kind FILES for the files any other row names
                (record_files()); head is empty when HEAD is unreadable.
        """
        payload = decode(body)
        if "id" in payload:
            return self.record_review_preview(payload)
        if "ask" in payload:
            return self.record_ask_preview(payload)
        kind = payload.pop("kind", MERGE)
        if kind == FILES:
            return self.record_files(payload)
        if kind not in KINDS:
            raise ToolError(f"kind must be one of {', '.join((*KINDS, FILES))}")
        expect(payload, FAILED if "error" in payload else SHOWN)
        row = self.previewed_row(payload)
        words = segments.git_words(row["command"], row["directory"])
        if words is None or words[1][0] != kind:
            raise ToolError(f"the row's command is no git {kind}")
        task = row["task"]
        record = {"command": row["command"], "kind": kind, "head": object_id(payload, "head", "error" in payload), "taken": time.time()}
        if "error" in payload:
            record["error"] = bounded(payload, "error", ERROR_LIMIT)
        else:
            record.update(base=object_id(payload, "base", False), target=object_id(payload, "target", False), diff=valid_diff(payload["diff"], self.settings.get()["diffs"]["never"]))
        self.merge_previews.remove(card_id(task))
        self.merge_previews.insert(card_id(task), record)
        return {"id": card_id(task), "head": record["head"]}
