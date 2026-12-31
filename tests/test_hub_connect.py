from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shlex
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT

CONNECT_SPEC = importlib.util.spec_from_file_location("kvb_orchestrator_connect", HUB / "client" / "connect.py")
connect = importlib.util.module_from_spec(CONNECT_SPEC)
CONNECT_SPEC.loader.exec_module(connect)
matrix = connect.matrix
OPERATOR_SPEC = importlib.util.spec_from_file_location("kvb_operator_for_connect", REPO_ROOT / "skills" / "kvb-org-operator" / "scripts" / "operator.py")
operator_script = importlib.util.module_from_spec(OPERATOR_SPEC)
OPERATOR_SPEC.loader.exec_module(operator_script)
linking = importlib.import_module("linking")
SCRIPT = "~/.local/share/kvb-orchestrator/client/connect.py"


class TestConnectRoute(HubCase):
    def added(self) -> list[str]:
        self.assertEqual(len(self.scripts.calls), 1)
        script, args = self.scripts.calls.pop()
        self.assertEqual(script, "kvb-org-operator/scripts/operator.py")
        return args

    def test_each_kind_adds_one_cli_row_whose_command_runs_connect_in_the_terminal(self):
        for kind, url, row, tail in (
            ("openproject", "https://op.example.org", "connect-openproject", ["--url", "https://op.example.org"]),
            ("matrix", "https://matrix.example.org", "connect-matrix", ["--homeserver", "https://matrix.example.org"]),
            ("hooks", "", "restore-agent-hooks", []),
            ("accounts", "", "connect-accounts", []),
        ):
            with self.subTest(kind=kind):
                status, _, body = self.post_json("/api/operator/connect", {"kind": kind, "url": url}, self.guard(self.host))
                self.assertEqual((status, json.loads(body)), (201, {"task": f"operator/{row}", "status": "queued"}))
                args = self.added()
                self.assertEqual(args[:4], ["add", row, "--dir", "/"])
                self.assertEqual(args[-1], "--cli")
                self.assertEqual(args[args.index("--check") + 1], "manual")
                command = args[args.index("--command") + 1]
                self.assertEqual(shlex.split(command), ["python3", SCRIPT, kind, *tail, "</dev/tty"])
                self.assertIsNone(operator_script.unrunnable(command, "/"))

    def test_a_url_that_could_reach_the_shell_an_unknown_kind_or_a_bad_request_adds_nothing(self):
        for name, payload in (
            ("shell", {"kind": "openproject", "url": "https://x.org;rm -rf ~"}),
            ("space", {"kind": "matrix", "url": "https://x.org $(id)"}),
            ("http", {"kind": "matrix", "url": "http://x.org"}),
            ("query", {"kind": "openproject", "url": "https://x.org/?a=1"}),
            ("not a string", {"kind": "openproject", "url": 5}),
            ("unknown kind", {"kind": "github", "url": ""}),
            ("kind list", {"kind": ["hooks"], "url": ""}),
            ("extra key", {"kind": "hooks", "url": "", "x": 1}),
            ("missing url", {"kind": "hooks"}),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.post_json("/api/operator/connect", payload, self.guard(self.host))[0], 400)
        self.assertEqual(self.scripts.calls, [])
        self.assertEqual(self.post_json("/api/operator/connect", {"kind": "hooks", "url": ""}, {"Host": self.host})[0], 403)
        self.assertEqual(self.get("/api/operator/connect")[0], 405)

    def test_the_banner_and_the_restore_button_ship_in_the_page(self):
        page = self.loaded()
        self.assertIn('id="hooks-down"', page)
        self.assertIn('connectRow("hooks")', page)
        self.assertIn('connectForm("openproject", "OpenProject URL"', page)
        self.assertIn('"matrix:server": () => serverStep("matrix")', page)


class TestConnectScript(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        for name in connect.AGENT_MARKERS:
            os.environ.pop(name, None)
        config = self.home / ".config" / "kvb-orchestrator"
        for name, value in (("CONFIG", config), ("MATRIX_FILE", config / "matrix.json"), ("SOURCE", self.home / "source.json")):
            patch = mock.patch.object(connect, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.ran: list[list[str]] = []
        run = mock.patch.object(connect, "run", lambda argv: self.ran.append(argv) or 0)
        run.start()
        self.addCleanup(run.stop)

    def main(self, *argv: str) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = connect.main(list(argv))
        return code, err.getvalue()

    def test_inside_an_agent_or_its_sandbox_it_refuses_before_touching_anything(self):
        for name in ("CLAUDECODE", "SANDBOX_RUNTIME"):
            with self.subTest(marker=name), mock.patch.dict(os.environ, {name: "1"}):
                self.assertEqual(self.main("matrix", "--homeserver", "https://m.example.org"), (2, f"connect: {connect.OUTSIDE}\n"))
        self.assertFalse(connect.MATRIX_FILE.exists())
        self.assertEqual(self.ran, [])

    def test_no_row_writes_or_runs_anything_inside_an_agent_or_its_sandbox(self):
        rows = [("accounts",), ("openproject", "--url", "https://p.example.org"), ("matrix", "--homeserver", "https://m.example.org"), ("hooks",), *((kind,) for kind in connect.MODES)]
        for name in ("CLAUDECODE", "SANDBOX_RUNTIME"):
            for row in rows:
                with self.subTest(marker=name, row=row[0]), mock.patch.dict(os.environ, {name: "1"}):
                    self.assertEqual(self.main(*row), (2, f"connect: {connect.OUTSIDE}\n"))
        self.assertEqual((self.ran, list(self.home.iterdir())), ([], []))

    def test_matrix_writes_a_private_file_matrix_reads_back_then_asks_for_the_token(self):
        self.assertEqual(self.main("matrix", "--homeserver", "https://m.example.org")[0], 0)
        self.assertEqual(stat.S_IMODE(connect.MATRIX_FILE.stat().st_mode), 0o600)
        self.assertEqual(matrix.homeserver_of(connect.MATRIX_FILE), "https://m.example.org")
        self.assertEqual(self.ran, [connect.MATRIX_STORE])
        self.assertEqual(connect.MATRIX_STORE[-4:], list(matrix.KEYRING))

    def test_a_refused_homeserver_keeps_the_old_file_and_leaves_no_temporary(self):
        self.assertEqual(self.main("matrix", "--homeserver", "https://m.example.org")[0], 0)
        before = connect.MATRIX_FILE.read_bytes()
        code, err = self.main("matrix", "--homeserver", "https://user@m.example.org")
        self.assertEqual(code, 2)
        self.assertIn("no https homeserver", err)
        self.assertEqual(connect.MATRIX_FILE.read_bytes(), before)
        self.assertEqual(sorted(path.name for path in connect.CONFIG.iterdir()), ["matrix.json"])
        self.assertEqual(len(self.ran), 1)

    def test_openproject_keeps_the_ticks_of_the_same_url_drops_them_for_a_new_one_and_stores_the_token(self):
        host = Path(os.path.expanduser(connect.openproject_sources.HOST_PATH))
        host.parent.mkdir(parents=True)
        host.write_text(json.dumps({"url": "https://op.example.org", "projects": [3], "boards": [7]}), encoding="utf-8")
        for url, picks in (("https://op.example.org", ["--projects", "3", "--boards", "7"]), ("https://other.example.org", [])):
            with self.subTest(url=url):
                self.ran.clear()
                self.assertEqual(self.main("openproject", "--url", url)[0], 0)
                pick, store = self.ran
                self.assertEqual(pick[1:], [str(HUB / "client" / "openproject.py"), "pick", "--file", str(host), "--url", url, *picks])
                self.assertEqual(store, shlex.split(connect.openproject_sources.store_command(url)))
        self.assertEqual(self.main("openproject", "--url", "https://op.example.org/")[0], 2)

    def test_hooks_runs_install_then_the_hook_in_the_recorded_checkout_and_stops_at_the_first_failure(self):
        self.assertIn("names no skills checkout", self.main("hooks")[1])
        (self.home / "repo").mkdir()
        (self.home / "repo" / "Makefile").write_text("all:\n", encoding="utf-8")
        connect.SOURCE.write_text(json.dumps({"repo": str(self.home / "repo")}), encoding="utf-8")
        self.assertEqual(self.main("hooks")[0], 0)
        self.assertEqual(self.ran, [["make", "-C", str(self.home / "repo"), "install"], ["make", "-C", str(self.home / "repo"), "orchestrator-hook"]])
        with mock.patch.object(connect, "run", lambda argv: self.ran.append(argv) or 2):
            self.ran.clear()
            self.assertEqual(self.main("hooks")[0], 2)
        self.assertEqual(len(self.ran), 1)

    def test_accounts_runs_the_guided_step_on_this_installs_port_and_refuses_without_one(self):
        with mock.patch.object(connect, "HUB", self.home):
            code, said = self.main("accounts")
            self.assertEqual((code, self.ran), (2, []))
            self.assertIn("names no port", said)
            (self.home / ".env").write_text("OTHER=1\nKVB_ORCHESTRATOR_PORT=4711\n", encoding="utf-8")
            python = self.home / "client-venv" / "bin" / "python"
            code, said = self.main("accounts")
            self.assertEqual((code, self.ran), (2, []))
            self.assertIn(f"{python} is missing", said)
            python.parent.mkdir(parents=True)
            python.touch()
            self.assertEqual(self.main("accounts")[0], 0)
        self.assertEqual(self.ran, [[str(python), str(self.home / "client" / "linking.py"), "--port", "4711", "--secret-tool", connect.STORE_PROGRAM]])

    def test_ctrl_c_and_q_give_the_code_that_keeps_the_row_open(self):
        with mock.patch.object(connect, "run", side_effect=KeyboardInterrupt):
            self.assertEqual(self.main("matrix", "--homeserver", "https://m.example.org")[0], operator_script.INTERRUPTED)
        self.assertEqual(linking.INTERRUPTED, operator_script.INTERRUPTED)


if __name__ == "__main__":
    unittest.main()
