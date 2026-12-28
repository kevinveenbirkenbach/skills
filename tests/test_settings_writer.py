from __future__ import annotations

import errno
import json
import os
import secrets
import stat
import time
import unittest
from pathlib import Path
from unittest import mock

import test_hub_spool_links as spool_links
from _settings_writer_support import ADD_LINT, ORIGINAL, WriterCase, host, sha
from hub_support import ORIGIN, key, signing, verifier


class TestSettingsWriter(WriterCase):
    def test_a_signed_change_writes_exactly_it_keeps_every_other_key_and_a_backup_with_the_mode(self):
        before = self.settings.read_bytes()
        changes = [ADD_LINT, {"list": "permissions.deny", "op": "remove", "entry": "Read(~/.ssh/**)"}, {"list": "sandbox.network.allowedDomains", "op": "add", "entry": "example.org"}]
        result = self.signed(self.item(self.settings, changes))
        self.assertEqual((result["status"], result["reason"]), ("done", ""), result)
        expected = json.loads(json.dumps(ORIGINAL))
        expected["permissions"]["allow"].append("Bash(make lint:*)")
        expected["permissions"]["deny"] = []
        expected["sandbox"]["network"] = {"allowedDomains": ["example.org"]}
        written = self.settings.read_bytes()
        self.assertEqual(json.loads(written), expected)
        self.assertEqual(list(json.loads(written)), list(ORIGINAL))
        self.assertEqual(result["sha256"], sha(written))
        backup = Path(result["backup"])
        self.assertEqual((backup.parent, backup.read_bytes()), (self.settings.parent, before))
        self.assertEqual({path.name: path.stat().st_mode & 0o777 for path in self.settings.parent.iterdir()}, {"settings.json": 0o640, backup.name: 0o640})

    def test_a_missing_project_file_is_created_private_with_only_the_change(self):
        result = self.signed(self.item(self.project_settings, [ADD_LINT]))
        self.assertEqual((result["status"], result["backup"]), ("done", ""), result)
        self.assertEqual(json.loads(self.project_settings.read_text(encoding="utf-8")), {"permissions": {"allow": ["Bash(make lint:*)"]}})
        self.assertEqual(self.project_settings.stat().st_mode & 0o777, 0o600)

    def test_a_forged_changed_stale_unlisted_or_impossible_job_changes_nothing(self):
        good = self.item(self.settings, [ADD_LINT])
        rule = self.signer.proof(signing.rule_payload(secrets.token_hex(8), ["settings"], "", "*", "*", int(time.time()) + 600), ORIGIN)
        swapped = {**good, "changes": [{**ADD_LINT, "entry": "Bash(rm -rf:*)"}]}
        stale = {**good, "base": sha(b"{}")}
        unlisted = self.item(self.elsewhere, [ADD_LINT])
        twice = self.item(self.settings, [{**ADD_LINT, "entry": "Bash(make test:*)"}])
        absent = self.item(self.settings, [{**ADD_LINT, "op": "remove"}])
        cases = (
            ("forged signature", good, self.proof([good], key(-7, "intruder")), "no valid operator signature"),
            ("missing signature", good, None, "no signature"),
            ("rule instead of an approval", good, rule, "no valid operator signature"),
            ("changed after signing", swapped, self.proof([good], self.signer), "does not list this item"),
            ("stale base", stale, self.proof([stale], self.signer), "changed since the signature"),
            ("unlisted file", unlisted, self.proof([unlisted], self.signer), "unlisted file"),
            ("added twice", twice, self.proof([twice], self.signer), "lists Bash(make test:*)"),
            ("removed absent", absent, self.proof([absent], self.signer), "does not list"),
        )
        for name, item, proof, reason in cases:
            with self.subTest(name=name):
                before = self.files()
                result = self.run_job([item], proof)["items"][0]
                self.assertEqual(result["status"], "refused", result)
                self.assertIn(reason, result["reason"])
                self.assertEqual(self.files(), before)

    def test_the_host_refuses_to_add_a_hidden_character_and_removes_one_already_in_the_file(self):
        hidden = f"Bash(make{chr(0x202E)} build:*)"
        before = self.files()
        addition = self.item(self.settings, [{**ADD_LINT, "entry": hidden}])
        self.assertEqual(self.run_job([addition], self.proof([addition], self.signer))["error"], "malformed job: refused, nothing changed")
        self.assertEqual(self.files(), before)
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        settings["permissions"]["allow"].append(hidden)
        self.settings.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        result = self.signed(self.item(self.settings, [{"list": "permissions.allow", "op": "remove", "entry": hidden}]))
        self.assertEqual(result["status"], "done", result)
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8"))["permissions"]["allow"], ORIGINAL["permissions"]["allow"])

    def test_a_replayed_signature_changes_nothing_even_when_the_file_is_back_at_its_base(self):
        before = self.settings.read_bytes()
        item = self.item(self.settings, [ADD_LINT])
        proof = self.proof([item], self.signer)
        self.assertEqual(self.run_job([item], proof)["items"][0]["status"], "done")
        self.settings.write_bytes(before)
        again = self.run_job([item], proof)["items"][0]
        self.assertEqual(again["status"], "refused")
        self.assertIn("already used", again["reason"])
        self.assertEqual(self.settings.read_bytes(), before)

    def test_a_link_on_the_path_or_at_the_file_is_refused(self):
        outside = self.base / "outside"
        (outside / ".claude").mkdir(parents=True)
        target = outside / ".claude" / "settings.json"
        target.write_text("{}\n", encoding="utf-8")
        self.project_settings.parent.rmdir()
        (self.project / ".claude").symlink_to(outside / ".claude")
        result = self.signed({"file": str(self.project_settings), "base": sha(b"{}\n"), "changes": [ADD_LINT]})
        self.assertEqual(result["status"], "refused", result)
        self.assertIn("link", result["reason"])
        (self.project / ".claude").unlink()
        (self.project / ".claude").mkdir()
        self.project_settings.symlink_to(target)
        result = self.signed({"file": str(self.project_settings), "base": sha(b"{}\n"), "changes": [ADD_LINT]})
        self.assertEqual(result["status"], "refused", result)
        self.assertIn("link", result["reason"])
        self.assertEqual((target.read_text(encoding="utf-8"), self.project_settings.is_symlink()), ("{}\n", True))

    def test_a_failed_replace_keeps_the_file_and_leaves_no_temporary(self):
        before = self.settings.read_bytes()
        replace = os.replace

        def failing(source: str, target: str, **kwargs: int) -> None:
            if target == "settings.json":
                raise OSError(errno.EIO, "disk gone")
            replace(source, target, **kwargs)

        with mock.patch.object(host.os, "replace", failing):
            result = self.signed(self.item(self.settings, [ADD_LINT]))
        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(sorted(path.name for path in self.settings.parent.iterdir() if path.name.startswith(".")), [])

    def test_a_malformed_or_linked_job_writes_nothing(self):
        good = self.item(self.settings, [ADD_LINT])
        before = self.files()
        for name, items in (
            ("command smuggled in", [{**good, "command": "rm -rf ~"}]),
            ("local settings", [{**good, "file": str(self.settings.with_name("settings.local.json"))}]),
            ("climbing path", [{**good, "file": f"{self.home}/../home/.claude/settings.json"}]),
            ("no changes", [{**good, "changes": []}]),
            ("hooks list", [{**good, "changes": [{**ADD_LINT, "list": "hooks.PermissionRequest"}]}]),
            ("replace op", [{**good, "changes": [{**ADD_LINT, "op": "replace"}]}]),
            ("two lines", [{**good, "changes": [{**ADD_LINT, "entry": "a\nb"}]}]),
            ("lone surrogate entry", [{**good, "changes": [{**ADD_LINT, "entry": "Bash(make \ud800:*)"}]}]),
            ("lone surrogate path", [{**good, "file": f"{self.home}/\ud800/.claude/settings.json"}]),
            ("twice the same entry", [{**good, "changes": [ADD_LINT, ADD_LINT]}]),
            ("no items", []),
        ):
            with self.subTest(name=name):
                result = self.run_job(items, self.proof([good], self.signer))
                self.assertEqual(result["items"], [])
                self.assertIn("malformed job", result["error"])
        job_id = secrets.token_hex(8)
        planted = self.base / "planted.json"
        planted.write_text(json.dumps({"v": 1, "id": job_id, "created": "x", "items": [good], "proof": self.proof([good], self.signer)}), encoding="utf-8")
        (self.jobs / f"{job_id}.json").symlink_to(planted)
        self.assertEqual(host.cycle(self.jobs, self.results, self.writer), 1)
        self.assertIn("unreadable job", self.result(job_id)["error"])
        pipe = secrets.token_hex(8)
        os.mkfifo(self.jobs / f"{pipe}.json")
        renamed = secrets.token_hex(8)
        self.write_job(renamed, [good], self.proof([good], self.signer))
        (self.jobs / f"{renamed}.json").rename(self.jobs / f"{'0' * 16}.json")
        self.assertEqual(host.cycle(self.jobs, self.results, self.writer), 2)
        self.assertIn("not a regular file", self.result(pipe)["error"])
        self.assertEqual((self.result("0" * 16)["items"], self.result("0" * 16)["error"]), ([], "malformed job: refused, nothing changed"))
        self.assertEqual((list(self.jobs.iterdir()), self.files()), ([], before))

    def test_a_file_json_readers_could_read_differently_fails_and_stays_byte_identical(self):
        for name, text, reason in (
            ("overflowing number", '{"model": 1e400}', "beyond the double range"),
            ("NaN", '{"model": NaN}', "holds NaN"),
            ("Infinity", '{"model": Infinity}', "holds Infinity"),
            ("minus Infinity", '{"model": -Infinity}', "holds -Infinity"),
            ("repeated key", '{"permissions": {"allow": []}, "permissions": {"deny": []}}', "repeats a key"),
            ("lone surrogate", '{"model": "\\ud800"}', "lone surrogate"),
            ("600 levels", '{"model": ' + "[" * 600 + "]" * 600 + "}", "nests deeper than 64"),
            ("no object", "[]", "no JSON object"),
            ("no JSON", "{", "no strict JSON"),
        ):
            with self.subTest(name=name):
                self.settings.write_text(text + "\n", encoding="utf-8")
                before = self.files()
                result = self.signed(self.item(self.settings, [ADD_LINT]))
                self.assertEqual(result["status"], "failed", result)
                self.assertIn(reason, result["reason"])
                self.assertNotIn("model", result["reason"])
                self.assertEqual(self.files(), before)
                shown = self.writer.view()["files"][0]
                self.assertEqual((reason in shown["error"], shown["settings"]), (True, {}), shown)

    def test_a_directory_sync_failing_after_the_replace_reports_the_written_change(self):
        real = os.fsync

        def failing(fd: int) -> None:
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError(errno.EIO, "Input/output error")
            real(fd)

        with mock.patch.object(host.os, "fsync", side_effect=failing):
            result = self.signed(self.item(self.settings, [ADD_LINT]))
        self.assertEqual(result["status"], "done", result)
        self.assertIn("written, but its directory sync failed: Input/output error", result["reason"])
        self.assertIn("Bash(make lint:*)", json.loads(self.settings.read_text(encoding="utf-8"))["permissions"]["allow"])
        self.assertEqual(result["sha256"], sha(self.settings.read_bytes()))

    def test_an_unexpected_crash_fails_only_its_job_or_item_and_names_only_its_kind(self):
        apply, problem = signing.apply_changes, signing.settings_problem
        crashes = iter([RecursionError("planted depth"), UnicodeEncodeError("utf-8", "planted text", 0, 1, "planted")])
        checked = []

        def crashing_apply(settings: dict, changes: list[dict]) -> dict:
            error = next(crashes, None)
            if error is not None:
                raise error
            return apply(settings, changes)

        def crashing_problem(item: object) -> str | None:
            checked.append(item)
            if len(checked) == 1:
                raise KeyError("planted key")
            return problem(item)

        item = self.item(self.settings, [ADD_LINT])
        for job_id in ("0" * 16, "1" * 16, "2" * 16, "f" * 16):
            self.write_job(job_id, [item], self.proof([item], self.signer))
        with mock.patch.object(host.signing, "apply_changes", crashing_apply), mock.patch.object(host.signing, "settings_problem", crashing_problem):
            self.assertEqual(host.cycle(self.jobs, self.results, self.writer), 4)
        self.assertEqual((self.result("0" * 16)["items"], self.result("0" * 16)["error"]), ([], "failed: KeyError; nothing changed"))
        found = [(self.result(job_id)["items"][0]["status"], self.result(job_id)["items"][0]["reason"]) for job_id in ("1" * 16, "2" * 16, "f" * 16)]
        self.assertEqual(found, [("failed", "RecursionError; the file kept its content"), ("failed", "UnicodeEncodeError; the file kept its content"), ("done", "")])
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8"))["permissions"]["allow"].count("Bash(make lint:*)"), 1)
        self.assertEqual(list(self.jobs.iterdir()), [])

    def test_a_non_finite_number_never_reaches_the_file_even_past_the_parser(self):
        before = self.files()
        with mock.patch.object(host, "parsed", return_value={"model": float("inf")}):
            result = self.signed(self.item(self.settings, [ADD_LINT]))
        self.assertEqual((result["status"], result["reason"]), ("failed", "ValueError; the file kept its content"))
        self.assertEqual(self.files(), before)

    def test_a_planted_temporary_link_is_never_followed(self):
        outside = self.base / "outside.json"
        outside.write_text("{}\n", encoding="utf-8")
        before = self.settings.read_bytes()
        item = self.item(self.settings, [ADD_LINT])
        job_id = secrets.token_hex(8)
        self.write_job(job_id, [item], self.proof([item], self.signer))
        fixed = "0" * 16
        (self.settings.parent / f".settings.json.{fixed}").symlink_to(outside)
        with mock.patch.object(host.secrets, "token_hex", return_value=fixed):
            self.assertEqual(host.cycle(self.jobs, self.results, self.writer), 1)
        self.assertEqual(self.result(job_id)["items"][0]["status"], "failed")
        self.assertEqual((self.settings.read_bytes(), self.settings.is_symlink(), outside.read_text(encoding="utf-8")), (before, False, "{}\n"))

    def test_a_file_of_another_uid_is_refused(self):
        before = self.files()
        item = self.item(self.settings, [ADD_LINT])
        proof = self.proof([item], self.signer)
        with mock.patch.object(host.os, "getuid", return_value=os.getuid() + 1):
            result = self.run_job([item], proof)["items"][0]
        self.assertEqual(result["status"], "refused", result)
        self.assertIn(f"belongs to uid {os.getuid()}", result["reason"])
        self.assertEqual(self.files(), before)

    def test_a_settings_path_that_is_no_regular_file_is_refused(self):
        os.mkfifo(self.project_settings)
        result = self.signed({"file": str(self.project_settings), "base": sha(b""), "changes": [ADD_LINT]})
        self.assertEqual(result["status"], "refused", result)
        self.assertIn("no regular file", result["reason"])
        self.assertTrue(stat.S_ISFIFO(self.project_settings.lstat().st_mode))

    def test_a_signed_tool_switch_changes_only_its_key_of_the_own_file_and_never_a_project_file(self):
        url = {"serverUrl": "https://mcp.example.org/fixture-token-not-a-secret"}
        self.settings.write_text(json.dumps({**ORIGINAL, "deniedMcpServers": [url], "enabledPlugins": {"a@m": True, "b@m": False}}), encoding="utf-8")
        off = [
            {"list": "deniedMcpServers", "op": "add", "entry": "claude.ai Google Drive"},
            {"list": "enabledPlugins", "op": "remove", "entry": "a@m"},
            {"list": "enabledPlugins", "op": "add", "entry": "b@m"},
            {"list": "switches", "op": "remove", "entry": "enableArtifact"},
        ]
        self.assertEqual(self.signed(self.item(self.settings, off))["status"], "done")
        written = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(written, {**ORIGINAL, "deniedMcpServers": [url, {"serverName": "claude.ai Google Drive"}], "enabledPlugins": {"a@m": False, "b@m": True}, "enableArtifact": False})
        for name, changes in (("blocked twice", off[:1]), ("disabled twice", off[1:2]), ("off twice", off[3:])):
            with self.subTest(name=name):
                self.assertIn("already", self.signed(self.item(self.settings, changes))["reason"])
        back = [{**off[0], "op": "remove"}, {**off[3], "op": "add"}]
        self.assertEqual(self.signed(self.item(self.settings, back))["status"], "done")
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8")), {key: value for key, value in written.items() if key != "enableArtifact"} | {"deniedMcpServers": [url]})
        result = self.signed({"file": str(self.project_settings), "base": "", "changes": off[3:]})
        self.assertEqual((result["status"], result["reason"], self.project_settings.exists()), ("refused", "MCP servers, plugins and switches change only in ~/.claude/settings.json", False))
        for name, change in (("chained name", {**off[0], "entry": "x;rm -rf /"}), ("hidden character", {**off[0], "entry": "blen\u200bder"}), ("unknown switch", {**off[3], "entry": "hooks"}), ("no plugin id", {**off[1], "entry": "a"})):
            with self.subTest(name=name):
                self.assertEqual(self.run_job([self.item(self.settings, [change])], None)["error"], "malformed job: refused, nothing changed")

    def test_a_tool_value_of_the_wrong_type_is_refused_in_the_view_as_in_the_file_and_an_unblock_drops_every_copy(self):
        for name, value, change in (
            ("plugins null", {"enabledPlugins": None}, {"list": "enabledPlugins", "op": "add", "entry": "a@m"}),
            ("plugins list", {"enabledPlugins": []}, {"list": "enabledPlugins", "op": "add", "entry": "a@m"}),
            ("plugin value list", {"enabledPlugins": {"a@m": ["x"]}}, {"list": "enabledPlugins", "op": "add", "entry": "a@m"}),
            ("servers null", {"deniedMcpServers": None}, {"list": "deniedMcpServers", "op": "add", "entry": "blender"}),
            ("switch text", {"enableArtifact": "false"}, {"list": "switches", "op": "remove", "entry": "enableArtifact"}),
        ):
            with self.subTest(name=name):
                self.settings.write_text(json.dumps({**ORIGINAL, **value}), encoding="utf-8")
                shown = self.writer.view()["files"][0]["settings"]
                for settings in (shown, json.loads(self.settings.read_text(encoding="utf-8"))):
                    with self.assertRaisesRegex(signing.Refused, "holds the wrong type"):
                        signing.apply_changes(settings, [change])
                self.assertEqual(self.signed(self.item(self.settings, [change]))["status"], "refused")
        self.settings.write_text(json.dumps({**ORIGINAL, "deniedMcpServers": [{"serverName": "dup"}, {"serverName": "dup"}]}), encoding="utf-8")
        self.assertEqual(self.signed(self.item(self.settings, [{"list": "deniedMcpServers", "op": "remove", "entry": "dup"}]))["status"], "done")
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8"))["deniedMcpServers"], [])
        for entry in ("https://u:tok@h/p", "a  b", "a ", "x" * 129):
            with self.subTest(entry=entry):
                self.assertIsNotNone(signing.change_problem({"list": "deniedMcpServers", "op": "add", "entry": entry}))

    def test_the_unit_runs_once_outside_any_agent_and_refuses_inside_one(self):
        item = self.item(self.settings, [ADD_LINT])
        before = self.settings.read_bytes()
        job_id = secrets.token_hex(8)
        self.write_job(job_id, [item], self.proof([item], self.signer))
        view = self.base / "state" / "view.json"
        for marker in host.AGENT_MARKERS:
            with self.subTest(marker=marker):
                inside = self.unit(view, {marker: "1"})
                self.assertEqual(inside.returncode, 2, inside.stderr)
                self.assertIn("refused", inside.stderr)
                self.assertEqual((self.settings.read_bytes(), view.exists(), len(list(self.jobs.iterdir()))), (before, False, 1))
        done = self.unit(view, {})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(list(self.jobs.iterdir()), [])
        result = self.result(job_id)
        self.assertEqual(result["items"][0]["status"], "done", result)
        self.assertIn("Bash(make lint:*)", json.loads(self.settings.read_text(encoding="utf-8"))["permissions"]["allow"])
        self.assertEqual(((self.results / f"{job_id}.json").stat().st_mode & 0o777, view.stat().st_mode & 0o777), (0o600, 0o600))
        self.assertEqual(json.loads(view.read_text(encoding="utf-8"))["files"][0]["sha256"], sha(self.settings.read_bytes()))


class TestSettingsWriterSpoolLinks(spool_links.SpoolLinks, unittest.TestCase):
    module = host

    def unit(self, trust: verifier.Trust, base: Path):
        return host.Writer(trust, base / "home", base / "tree.json")


if __name__ == "__main__":
    unittest.main()
