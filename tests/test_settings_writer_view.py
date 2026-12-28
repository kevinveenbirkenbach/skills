from __future__ import annotations

import contextlib
import io
import json
import os
import secrets
import sys
import unittest
import unittest.mock

from _settings_writer_support import ADD_LINT, ORIGINAL, WriterCase, host, sha
from hub_support import ORIGIN, signing, verifier


class TestSettingsWriter(WriterCase):
    def test_a_poisoned_file_fails_only_its_job_and_the_unit_applies_the_next_and_rewrites_the_view(self):
        second = self.base / "second" / ".claude" / "settings.json"
        second.parent.mkdir(parents=True)
        self.tree.write_text(json.dumps({"repos": [{"path": str(self.project), "known": True, "default": "main"}, {"path": str(second.parent.parent), "known": True, "default": "main"}]}), encoding="utf-8")
        self.project_settings.write_text('{"model": "\\ud800"}\n', encoding="utf-8")
        second.write_text('{"model": ' + "[" * 600 + "]" * 600 + "}\n", encoding="utf-8")
        poisoned = {path: path.read_bytes() for path in (self.project_settings, second)}
        jobs = {"0" * 16: self.item(self.project_settings, [ADD_LINT]), "1" * 16: self.item(second, [ADD_LINT]), "f" * 16: self.item(self.settings, [ADD_LINT])}
        for job_id, item in jobs.items():
            self.write_job(job_id, [item], self.proof([item], self.signer))
        view = self.base / "state" / "view.json"
        done = self.unit(view, {})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(list(self.jobs.iterdir()), [])
        found = [(self.result(job_id)["items"][0]["status"], self.result(job_id)["items"][0]["reason"]) for job_id in jobs]
        self.assertEqual([status for status, _ in found], ["failed", "failed", "done"], found)
        self.assertIn("lone surrogate", found[0][1])
        self.assertIn("nests deeper than 64", found[1][1])
        self.assertEqual({path: path.read_bytes() for path in poisoned}, poisoned)
        self.assertEqual([sorted(child.name for child in path.parent.iterdir()) for path in poisoned], [["settings.json"], ["settings.json"]])
        self.assertIn("Bash(make lint:*)", json.loads(self.settings.read_text(encoding="utf-8"))["permissions"]["allow"])
        shown = {entry["path"]: entry for entry in json.loads(view.read_text(encoding="utf-8"))["files"]}
        self.assertEqual(shown[str(self.settings)]["sha256"], sha(self.settings.read_bytes()))
        self.assertIn("lone surrogate", shown[str(self.project_settings)]["error"])
        self.assertIn("nests deeper than 64", shown[str(second)]["error"])

    def test_a_bad_tree_path_or_a_deep_tree_marks_only_itself_and_the_unit_still_applies_and_rewrites_the_view(self):
        nul, surrogate = f"{self.base}/nul\x00dir", f"{self.base}/\ud800dir"
        for name, text, bad, error in (
            ("NUL in a path", json.dumps({"repos": [{"path": nul, "known": True}]}), f"{nul}{signing.SETTINGS_FILE}", "unreadable: ValueError"),
            ("lone surrogate in a path", json.dumps({"repos": [{"path": surrogate, "known": True}]}), f"{surrogate}{signing.SETTINGS_FILE}", "unreadable: UnicodeEncodeError"),
            ("tree nested 100000 levels", '{"repos": ' + "[" * 100000 + "]" * 100000 + "}", None, None),
        ):
            with self.subTest(name=name):
                self.tree.write_text(text, encoding="utf-8")
                self.settings.write_text(json.dumps(ORIGINAL, indent=2) + "\n", encoding="utf-8")
                item = self.item(self.settings, [ADD_LINT])
                job_id = secrets.token_hex(8)
                self.write_job(job_id, [item], self.proof([item], self.signer))
                view = self.base / "state" / f"{job_id}.json"
                done = self.unit(view, {})
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(self.result(job_id)["items"][0]["status"], "done")
                shown = {entry["path"]: entry for entry in json.loads(view.read_text(encoding="utf-8"))["files"]}
                self.assertEqual(sorted(shown), sorted([str(self.settings), *([bad] if bad else [])]))
                self.assertEqual((shown[str(self.settings)]["sha256"], shown[str(self.settings)]["error"]), (sha(self.settings.read_bytes()), ""))
                if bad:
                    self.assertEqual((shown[bad]["error"], shown[bad]["settings"]), (error, {}))

    def test_the_view_is_rewritten_even_when_a_result_cannot_be_written(self):
        item = self.item(self.settings, [ADD_LINT])
        job_id = secrets.token_hex(8)
        self.write_job(job_id, [item], self.proof([item], self.signer))
        self.results.chmod(0o500)
        self.addCleanup(self.results.chmod, 0o700)
        view = self.base / "state" / "view.json"
        done = self.unit(view, {})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"no result for {job_id}.json", done.stderr)
        self.assertEqual((list(self.jobs.iterdir()), list(self.results.iterdir())), ([], []))
        self.assertEqual(json.loads(view.read_text(encoding="utf-8"))["files"][0]["sha256"], sha(self.settings.read_bytes()))

    def names_written(self, job_id: str) -> tuple[list[str], dict]:
        """Returns:
            The names main() wrote for the view and the result of that job, in their order, and the view.
        """
        view = self.base / "state" / "view.json"
        written = []
        write = verifier.write_at

        def watched(folder: int, name: str, value: dict) -> None:
            written.append(name)
            write(folder, name, value)

        arguments = ["settings_writer", "--port", ORIGIN.rsplit(":", 1)[1], "--jobs", str(self.jobs), "--results", str(self.results), "--view", str(view),
                     "--approvers", str(self.approvers), "--replay", str(self.trust.replay), "--tree", str(self.tree)]
        with unittest.mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin", "HOME": str(self.home)}, clear=True), unittest.mock.patch.object(sys, "argv", arguments), unittest.mock.patch.object(verifier, "write_at", watched):
            self.assertEqual(host.main(), 0)
        return [name for name in written if name in {"view.json", f"{job_id}.json"}], json.loads(view.read_text(encoding="utf-8"))

    def test_the_view_lists_a_change_before_its_result_says_done(self):
        item = self.item(self.settings, [ADD_LINT])
        job_id = secrets.token_hex(8)
        self.write_job(job_id, [item], self.proof([item], self.signer))
        names, view = self.names_written(job_id)
        self.assertEqual(names, ["view.json", f"{job_id}.json"])
        self.assertEqual(view["files"][0]["sha256"], sha(self.settings.read_bytes()))

    def test_a_job_that_changes_nothing_costs_no_view_of_its_own(self):
        job_id = secrets.token_hex(8)
        self.write_job(job_id, [], {})
        self.assertEqual(self.names_written(job_id)[0], [f"{job_id}.json", "view.json"])

    def test_a_view_that_cannot_be_written_ends_the_unit_with_one_line_and_keeps_the_results(self):
        item = self.item(self.settings, [ADD_LINT])
        job_id = secrets.token_hex(8)
        self.write_job(job_id, [item], self.proof([item], self.signer))
        view = self.base / "state" / "view.json"
        view.mkdir(mode=0o700, parents=True)
        done = self.unit(view, {})
        self.assertEqual((done.returncode, "Traceback" in done.stderr), (0, False), done.stderr)
        self.assertIn("view not written", done.stderr)
        self.assertEqual((self.result(job_id)["items"][0]["status"], view.is_dir()), ("done", True))

    def test_the_unit_makes_no_directory_and_writes_nothing_through_a_linked_spool(self):
        victim = self.base / "victim"
        victim.mkdir(mode=0o700)
        spool = self.base / "spool"
        spool.symlink_to(victim)
        self.jobs, self.results = spool / "jobs", spool / "results"
        done = self.unit(spool / "view.json", {})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("refused, nothing done", done.stderr)
        self.assertIn("view not written", done.stderr)
        self.assertEqual(list(victim.iterdir()), [])

    def test_a_view_in_a_linked_or_foreign_spool_is_refused_and_a_linked_view_file_replaced(self):
        victim = self.base / "victim"
        victim.mkdir(mode=0o700)
        (victim / "view.json").write_text("victim", encoding="utf-8")
        linked, shared, real = self.base / "linked", self.base / "shared", self.base / "real"
        linked.symlink_to(victim)
        shared.mkdir()
        shared.chmod(0o770)
        real.mkdir(mode=0o700)
        (real / "view.json").symlink_to(victim / "view.json")
        for folder in (linked, shared, real):
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                host.write_view(folder / "view.json", self.writer.view())
            with self.subTest(folder=folder.name):
                self.assertEqual("view not written" in stderr.getvalue(), folder != real, stderr.getvalue())
        self.assertEqual(([path.name for path in victim.iterdir()], (victim / "view.json").read_text(encoding="utf-8"), list(shared.iterdir())), (["view.json"], "victim", []))
        self.assertFalse((real / "view.json").is_symlink())
        self.assertEqual(json.loads((real / "view.json").read_text(encoding="utf-8"))["files"][0]["path"], str(self.settings))

    def test_the_view_lists_the_fixed_files_with_only_permissions_and_sandbox(self):
        view = self.writer.view()
        self.assertEqual([entry["path"] for entry in view["files"]], [str(self.settings), str(self.project_settings)])
        own, project = view["files"]
        self.assertEqual((own["exists"], own["sha256"], own["error"]), (True, sha(self.settings.read_bytes()), ""))
        self.assertEqual(own["settings"], {"permissions": ORIGINAL["permissions"], "sandbox": ORIGINAL["sandbox"]})
        self.assertEqual((project["exists"], project["sha256"], project["settings"]), (False, "", {}))
        self.assertNotIn("fixture-value-not-a-secret", json.dumps(view))
        self.assertEqual((own["ask_hook"], project["ask_hook"]), (False, False))
        hook = {"matcher": "*", "hooks": [{"type": "command", "command": f"python3 /h/.local/share/{signing.ASK_HOOK} --port 1"}]}
        self.settings.write_text(json.dumps({**ORIGINAL, "hooks": {"PermissionRequest": [hook]}}), encoding="utf-8")
        own = self.writer.view()["files"][0]
        self.assertTrue(own["ask_hook"])
        self.assertNotIn("hooks", own["settings"])

    def test_the_view_marks_the_own_file_and_names_known_servers_and_plugins_but_no_value(self):
        config = {
            "mcpServers": {"user-server": {"env": {"TOKEN": "fixture-secret-one"}}},
            "projects": {"/p": {"mcpServers": {"project-server": {"command": "run --token fixture-secret-two"}}}, "/q": "junk"},
            "claudeAiMcpEverConnected": ["claude.ai Google Drive", "hid\u200bden", 5],
            "oauthAccount": {"key": "fixture-secret-three"},
        }
        (self.home / ".claude.json").write_text(json.dumps(config), encoding="utf-8")
        (self.home / ".claude" / "plugins").mkdir()
        (self.home / ".claude" / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {"caveman@caveman": [{"installPath": "/x"}], "no id": []}}), encoding="utf-8")
        capabilities = {"deniedMcpServers": [{"serverName": "blender"}, {"serverUrl": "https://h/fixture-secret-four"}], "enabledPlugins": {"caveman@caveman": True, "x@y": "yes"}, "enableArtifact": False}
        self.settings.write_text(json.dumps({**ORIGINAL, **capabilities}), encoding="utf-8")
        view = self.writer.view()
        self.assertEqual(view["known"], {"servers": ["claude.ai Google Drive", "project-server", "user-server"], "plugins": ["caveman@caveman"]})
        self.assertEqual([entry["own"] for entry in view["files"]], [True, False])
        shown = view["files"][0]["settings"]
        self.assertEqual({name: shown[name] for name in capabilities}, {"deniedMcpServers": [{"serverName": "blender"}], "enabledPlugins": {"caveman@caveman": True, "x@y": None}, "enableArtifact": False})
        self.assertNotIn("fixture-secret", json.dumps(view))
        config_file = self.home / ".claude.json"
        for name, make in (("no json", lambda: config_file.write_text("{not json", encoding="utf-8")), ("fifo", lambda: os.mkfifo(config_file)), ("link to /dev/zero", lambda: config_file.symlink_to("/dev/zero"))):
            with self.subTest(name=name):
                config_file.unlink()
                make()
                self.assertEqual(self.writer.view()["known"]["servers"], [])

    def test_a_missing_directory_shows_in_the_view_as_the_writer_handles_it(self):
        self.project_settings.parent.rmdir()
        shown = self.writer.view()["files"][1]
        self.assertEqual((shown["exists"], shown["folder"], shown["error"]), (False, False, host.MISSING_DIRECTORY))
        self.assertTrue(self.writer.view()["files"][0]["folder"])
        result = self.signed({"file": str(self.project_settings), "base": "", "changes": [ADD_LINT]})
        self.assertEqual((result["status"], self.project_settings.parent.exists()), ("refused", False), result)
        self.project_settings.parent.mkdir()
        self.assertEqual((self.writer.view()["files"][1]["error"], self.writer.view()["files"][1]["folder"]), ("", True))
        self.assertEqual(self.signed({"file": str(self.project_settings), "base": "", "changes": [ADD_LINT]})["status"], "done")


if __name__ == "__main__":
    unittest.main()
