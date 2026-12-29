from __future__ import annotations

import itertools
import json
import string
import tempfile
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import TestCase, main, mock

from hub_case import HubCase
from hub_support import bare_proof, files_read, runner
from kvb_orchestrator import payloads, previewing
from kvb_orchestrator.errors import Conflict

shown_files, signing = runner.shown_files, runner.signing
JOB = "a" * 16


class TestPreviews(TestCase):
    def test_a_list_the_hub_refuses_keeps_no_later_card_waiting(self):
        rows = [{"task": f"operator/{name}", "command": f"bash /{name}.sh", "directory": "/", "files": None, "head": None} for name in ("first", "second")]
        posted = []

        def call(_base: str, path: str, payload: dict | None) -> dict:
            if payload is None:
                return {"rows": rows, "reviews": [], "asks": []}
            if path == runner.PREVIEWS:
                posted.append(payload["task"])
                if payload["task"] == "operator/first":
                    raise urllib.error.HTTPError(path, 400, "refused", None, None)
            return {}

        with mock.patch.object(runner, "call", call), self.assertRaises(urllib.error.HTTPError):
            runner.previews("", None)
        self.assertEqual(posted, ["operator/first", "operator/second"])


    def test_a_row_of_a_hub_that_takes_no_list_ends_only_its_own_preview(self):
        rows = [{"task": "operator/older", "command": "bash /older.sh", "directory": "/", "head": None}, {"task": "operator/newer", "command": "bash /newer.sh", "directory": "/", "files": None, "head": None}]
        asked, posted = [], []

        def call(_base: str, path: str, payload: dict | None) -> dict:
            if payload is None:
                return {"rows": rows, "reviews": [{"id": "r1"}], "asks": [{"id": "a1"}]}
            if path == runner.PREVIEWS:
                posted.append(payload["task"])
            return {}

        def asked_for(row: dict, _rules: None) -> None:
            asked.append(row["id"])

        with mock.patch.object(runner, "call", call), mock.patch.object(runner, "review_preview", asked_for), mock.patch.object(runner, "ask_preview", asked_for):
            runner.previews("", None)
        self.assertEqual((posted, asked), (["operator/newer"], ["r1", "a1"]))


class TestCardWaits(HubCase):
    def test_only_the_list_of_the_host_opens_the_card_and_the_hub_reads_no_file(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        script = base / "row.sh"
        script.write_text("echo host\n", encoding="utf-8")
        self.row(f"bash {script}", str(base))
        card = self.card()
        self.assertEqual((card["blocked_kind"], card["files"]), ("reading", []))
        with mock.patch.object(shown_files, "SHOWN_ROOTS", (str(base),)), mock.patch.object(runner.sandbox_paths, "denied_roots", lambda _directory: []):
            files_read(self)
        script.unlink()
        card = self.card()
        self.assertNotEqual(card["blocked_kind"], "reading")
        self.assertEqual([(entry["path"], entry["content"]) for entry in card["files"]], [(str(script), "echo host\n")])

    def test_a_command_with_more_files_than_a_list_holds_opens_a_card_that_says_so(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve().joinpath(*["é" * 120] * 8)
        base.mkdir(parents=True)
        names = ["".join(pair) for pair in itertools.product(string.ascii_lowercase + string.digits, repeat=2)]
        for name in names:
            (base / name).touch()
        self.row(f"bash row.sh {' '.join(names)}", str(base))
        (row,) = self.httpd.hub.preview_rows()["rows"]
        with mock.patch.object(runner.sandbox_paths, "denied_roots", lambda _directory: []):
            told = runner.oversized(runner.files_shown(row), ("task", "command", "kind"))
        self.assertEqual(self.post_json("/api/runner/previews", told, self.client())[0], 200)
        card = self.card()
        self.assertNotEqual(card["blocked_kind"], "reading")
        self.assertEqual([(entry["path"], entry["reason"]) for entry in card["files"]], [(str(base), shown_files.CROWDED)])

    def test_a_merge_preview_never_takes_the_place_of_the_listed_files(self):
        self.row("bash /r/row.sh", "/r")
        for kind in ("merge", "commit-tree"):
            with self.subTest(kind=kind):
                told = {"task": "operator/ship", "command": "bash /r/row.sh", "head": "a" * 40, "error": "x", "kind": kind}
                self.assertEqual(self.post_json("/api/runner/previews", told, self.client())[0], 400)
        self.assertEqual(self.card()["blocked_kind"], "reading")

    def test_a_merge_behind_a_variable_that_names_a_file_lists_that_file(self):
        oid, library = "a" * 40, str(self.council / "a.so")
        for verb, prefix in itertools.product(("merge", "commit-tree -p " + oid), ("LD_PRELOAD={}", "GIT_EDITOR={}", "env GIT_PAGER={}", "GIT_AUTHOR_NAME=x LD_PRELOAD={}", "HOME=/home/git GIT_DIR=/r/.git EDITOR={}", "env -C /srv/git EDITOR={}", "GIT_GIT_X=1 EDITOR={}", "GIT_1=x EDITOR={}")):
            command = f"{prefix.format(library)} git {verb} {oid}"
            with self.subTest(command=command):
                self.row(command, "/r")
                told = {"task": "operator/ship", "command": command, "head": oid, "error": "x", "kind": verb.split()[0]}
                self.assertEqual(self.post_json("/api/runner/previews", told, self.client())[0], 400)
                row = {"task": "operator/ship", "command": command, "directory": "/r", "head": None, "files": None}
                self.assertIsNone(runner.shown_merge.preview(row, None))
                listed = runner.files_shown(row)["files"]
                self.assertIn(library, [entry["path"] for entry in listed])
                self.assertEqual(listed[0]["reason"], shown_files.VEILED)
                for shown, payload in ((None, ""), ({"command": command, "files": shown_files.bound(listed)}, shown_files.payload_hash(command, "/r", shown_files.bound(listed)))):
                    item = signing.match_item("operator:operator/ship", payload)
                    job = {**row, "shown": shown, "proof": {"payload": {"items": [signing.item_hash(item)]}}}
                    self.assertEqual(shown_files.refusal(job), f"refused: {shown_files.VEILED}")
        self.assertIsNone(runner.files_shown({**row, "command": f"GIT_AUTHOR_NAME=x git merge {oid}"}))

    def test_a_merge_whose_card_listed_files_instead_of_it_never_starts(self):
        host = runner.Host("/bin/sh", operator=None, council=None, markers=self.council)
        for command in (f"git merge {'a' * 40}", f"git commit-tree -p {'b' * 40} {'a' * 40}"):
            for shown in ({"command": command, "files": []}, None):
                job = {"task": "operator/ship", "command": command, "directory": "/r", "shown": shown, "proof": bare_proof("operator/ship")}
                with self.subTest(command=command, shown=shown):
                    self.assertEqual(runner.changed_since(job, host), shown_files.UNPREVIEWED)

    def test_no_command_starts_without_a_list_its_signature_does_not_leave_out(self):
        host = runner.Host("/bin/sh", operator=None, council=None, markers=self.council)
        for command in ("/r/git status", "bash /r/row.sh"):
            job = {"task": "operator/ship", "command": command, "directory": "/r", "shown": None}
            for proof, expected in (({"payload": {"items": []}}, shown_files.UNTOLD), (bare_proof("operator/ship"), None)):
                with self.subTest(command=command, expected=expected):
                    self.assertEqual(runner.changed_since({**job, "proof": proof}, host), expected)

    def test_a_release_hands_over_only_what_the_signed_hash_covers(self):
        hub, oid, command = self.httpd.hub, "a" * 40, f"git merge {'a' * 40}"
        self.row(command, "/r")
        (row,) = hub.open_rows()
        preview = {"command": command, "kind": "merge", "head": oid, "base": oid, "target": oid, "diff": []}
        listing = {"command": command, "kind": previewing.FILES, "directory": "/r", "files": [], "hash": ""}
        failed = {"command": command, "kind": "merge", "head": oid, "error": "x"}
        digests = {"merge": previewing.merge_hash(row, preview), "failed": previewing.merge_hash(row, failed), "files": payloads.listing_hash(row, [])}
        signed = {name: {"id": row["task"], "bound": [{"hash": digest}]} for name, digest in digests.items()}
        carried = {name: {"shown": {"command": command, "head": oid, "error": error, "hash": digests[name]}} for name, error in (("merge", ""), ("failed", "x"))}
        carried["files"] = {"shown": {"command": command, "files": []}}
        for held, record in (("merge", preview), ("failed", failed), ("files", listing)):
            hub.merge_previews.remove(previewing.card_id(row["task"]))
            hub.merge_previews.insert(previewing.card_id(row["task"]), record)
            with self.subTest(held=held):
                self.assertEqual(hub.signed_evidence(signed[held]), carried[held])
        self.assertIsNone(hub.signed_evidence(signed["merge"]))
        self.assertEqual(hub.signed_evidence({"id": row["task"]}), {"shown": None})

    def test_only_a_runner_that_compares_the_files_claims_a_job_whose_card_listed_them(self):
        fields = {"task": "operator/ship", "command": "bash row.sh", "directory": "/r", "sha256": "", "status": "queued", "proof": None, "head": ""}
        shown = {"command": "bash row.sh", "files": [["/r/row.sh", shown_files.QUIET, "", runner.filemarks.ABSENT]]}
        listed, bare = (self.httpd.hub.jobs.add({**fields, "shown": files})["id"] for files in (shown, None))
        with self.assertRaises(Conflict):
            self.httpd.hub.claim(listed, b"{}")
        self.assertEqual(self.httpd.hub.jobs.get(listed)["status"], "queued")
        self.assertEqual(self.httpd.hub.claim(listed, b'{"shown": true}')["shown"], shown)
        self.assertIsNone(self.httpd.hub.claim(bare, b"{}")["shown"])
        older = self.httpd.hub.jobs.add(fields)["id"]
        self.assertEqual(shown_files.refusal(self.httpd.hub.claim(older, b'{"shown": true}')), shown_files.UNSAID)

    def row(self, command: str, directory: str) -> None:
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / "rasci.json").write_text(json.dumps({"operator/ship": {"title": command, "workdir": directory, "description": "ship it", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}}), encoding="utf-8")

    def card(self) -> dict:
        query = urllib.parse.urlencode({"id": "operator:operator/ship"})
        (listed,) = (entry for entry in json.loads(self.get("/api/match")[2])["cards"] if entry["id"] == "operator:operator/ship")
        return {**listed, "files": json.loads(self.get(f"/api/match/diff?{query}")[2])["files"]}


if __name__ == "__main__":
    main()
