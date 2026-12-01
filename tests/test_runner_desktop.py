"""Exercise requirement 138: hub operator rows ask for passwords on the operator's desktop."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_support import LOGIN_SHELL, runner

desktop = runner.desktop
SECRET = "fixed-stub-secret-138"
SUDO_STUB = f"""#!/bin/sh
[ "$1" = -A ] || exit 90
shift
answer=$("$SUDO_ASKPASS" "[sudo] password:") || exit 1
[ "$answer" = "{SECRET}" ] || {{ echo "sudo: wrong password" >&2; exit 1; }}
exec "$@"
"""
ANSIBLE_STUB = f"""#!/bin/sh
for arg in "$@"; do
  case "$arg" in
  --ask-become-pass) echo "ansible: no terminal for --ask-become-pass" >&2; exit 2 ;;
  --become-password-file=*) answer=$("${{arg#--become-password-file=}}") || exit 3 ;;
  esac
done
[ "$answer" = "{SECRET}" ] || {{ echo "ansible: become failed" >&2; exit 4; }}
echo "ansible: became root"
"""
GPG_STUB = '#!/bin/sh\necho "GPG_TTY=${GPG_TTY-unset} WAYLAND_DISPLAY=${WAYLAND_DISPLAY-unset}"\n'


def executable(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o700)
    return path


class DesktopCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.runtime = self.base / "runtime"
        self.runtime.mkdir()
        (self.runtime / "wayland-test").touch()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.good = executable(self.base / "askpass-good", f"#!/bin/sh\nprintf '%s\\n' '{SECRET}'\n")
        self.cancel = executable(self.base / "askpass-cancel", "#!/bin/sh\nexit 1\n")
        self.wrong = executable(self.base / "askpass-wrong", "#!/bin/sh\necho not-the-secret\n")
        self.session = {"XDG_RUNTIME_DIR": str(self.runtime), "WAYLAND_DISPLAY": "wayland-test"}
        no_candidates = mock.patch.object(desktop, "CANDIDATES", ())
        no_candidates.start()
        self.addCleanup(no_candidates.stop)


class TestEnvironment(DesktopCase):
    def test_parse_keeps_only_plain_desktop_keys(self):
        listing = "HOME=/home/op\nDISPLAY=:0\nWAYLAND_DISPLAY=wayland-0\nXAUTHORITY=$'/tmp/odd\\nname'\nTOKEN=abc\nSUDO_ASKPASS=/usr/bin/ksshaskpass\n"
        self.assertEqual(desktop.parse(listing), {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "SUDO_ASKPASS": "/usr/bin/ksshaskpass"})

    def test_merged_drops_gpg_tty_and_lets_the_live_session_win(self):
        own = {"PATH": "/usr/bin", "GPG_TTY": "/dev/pts/3", "DISPLAY": ":7"}
        found = {**self.session, "DISPLAY": ":0", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1/bus", "HOME": "/elsewhere"}
        env = desktop.merged(own, found)
        self.assertNotIn("GPG_TTY", env)
        self.assertEqual(env["DISPLAY"], ":0")
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-test")
        self.assertEqual(env["XDG_RUNTIME_DIR"], str(self.runtime))
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/run/user/1/bus")
        self.assertNotIn("HOME", env)

    def test_merged_derives_the_bus_from_the_runtime_dir(self):
        (self.runtime / "bus").touch()
        self.assertEqual(desktop.merged({}, self.session)["DBUS_SESSION_BUS_ADDRESS"], f"unix:path={self.runtime / 'bus'}")

    def test_askpass_takes_sudo_askpass_then_the_candidates_never_the_wrapper(self):
        self.assertEqual(desktop.askpass({"SUDO_ASKPASS": str(self.good)}), str(self.good))
        self.assertIsNone(desktop.askpass({"SUDO_ASKPASS": str(desktop.WRAPPER)}))
        self.assertIsNone(desktop.askpass({"SUDO_ASKPASS": "relative-askpass"}))
        self.assertIsNone(desktop.askpass({"SUDO_ASKPASS": str(self.base / "missing")}))
        with mock.patch.object(desktop, "CANDIDATES", (str(self.base / "missing"), str(self.cancel))):
            self.assertEqual(desktop.askpass({}), str(self.cancel))

    def test_live_needs_a_wayland_socket_or_a_local_x11_socket(self):
        self.assertTrue(desktop.live(self.session))
        self.assertFalse(desktop.live({**self.session, "WAYLAND_DISPLAY": "wayland-gone"}))
        self.assertFalse(desktop.live({"WAYLAND_DISPLAY": "wayland-test"}))
        x11 = self.base / "x11"
        x11.mkdir()
        (x11 / "X0").touch()
        with mock.patch.object(desktop, "X11", x11):
            self.assertTrue(desktop.live({"DISPLAY": ":0.0"}))
            self.assertFalse(desktop.live({"DISPLAY": ":1"}))
            self.assertFalse(desktop.live({"DISPLAY": "remote:0"}))


class TestPrepare(DesktopCase):
    def test_ask_become_pass_maps_to_the_askpass_wrapper(self):
        command = "infinito administration deploy dedicated pcs.yml --limit msi --ask-become-pass 2>&1 | tee /tmp/deploy.log"
        prepared = desktop.prepare(command, {"SUDO_ASKPASS": str(self.good)}, self.session)
        self.assertEqual(prepared.command, f"infinito administration deploy dedicated pcs.yml --limit msi --become-password-file={desktop.WRAPPER} 2>&1 | tee /tmp/deploy.log")
        self.assertEqual(prepared.env["SUDO_ASKPASS"], str(desktop.WRAPPER))
        self.assertEqual(prepared.env[desktop.ASKPASS_KEY], str(self.good))
        lookalike = "tool --ask-become-password x"
        self.assertEqual(desktop.prepare(lookalike, {"SUDO_ASKPASS": str(self.good)}, self.session).command, lookalike)

    def test_short_k_maps_alone_and_split_out_of_a_flag_cluster(self):
        flag = f"--become-password-file={desktop.WRAPPER}"
        cases = {
            "ansible-playbook site.yml -K": f"ansible-playbook site.yml {flag}",
            "ansible-playbook -vK site.yml": f"ansible-playbook -v {flag} site.yml",
            "ansible-playbook -Kv site.yml": f"ansible-playbook -v {flag} site.yml",
            "ansible-playbook -vKC site.yml -K": f"ansible-playbook -vC {flag} site.yml {flag}",
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(desktop.prepare(command, {"SUDO_ASKPASS": str(self.good)}, self.session).command, expected)

    def test_tokens_that_only_resemble_k_stay_untouched(self):
        for command in ("ansible-playbook site.yml --key-file id -k", "ansible-playbook --Key x", "make -k all", "ls -K2", "echo foo-K"):
            with self.subTest(command=command):
                self.assertEqual(desktop.become(command), command)
                self.assertEqual(desktop.prepare(command, {"SUDO_ASKPASS": str(self.good)}, {}).command, command)

    def test_a_prompting_row_without_a_desktop_or_askpass_is_refused(self):
        for command in ("sudo -A true", "/usr/bin/sudo -A true", "gpg --decrypt secrets.gpg", "ansible-playbook site.yml --ask-become-pass", "ansible-playbook -vK site.yml"):
            with self.subTest(command=command):
                headless = desktop.prepare(command, {"SUDO_ASKPASS": str(self.good)}, {})
                self.assertTrue(headless.startswith(desktop.UNAVAILABLE), headless)
                self.assertIn("no desktop session", headless)
                unprompted = desktop.prepare(command, {}, self.session)
                self.assertTrue(unprompted.startswith(desktop.UNAVAILABLE), unprompted)
                self.assertIn("no askpass", unprompted)

    def test_rows_that_never_prompt_run_without_a_desktop(self):
        for command in ("git push origin main", "cat /etc/sudoers.d/x", "systemctl --user restart gpg-agent", "cat ~/.gnupg/gpg.conf"):
            with self.subTest(command=command):
                prepared = desktop.prepare(command, {"PATH": "/usr/bin", "GPG_TTY": "/dev/pts/1"}, {})
                self.assertEqual(prepared.command, command)
                self.assertNotIn("GPG_TTY", prepared.env)
                self.assertNotIn("SUDO_ASKPASS", prepared.env)


class TestRunnerIntegration(DesktopCase):
    def setUp(self):
        super().setUp()
        self.shell = executable(self.base / "login-shell", LOGIN_SHELL)
        executable(self.bin / "sudo", SUDO_STUB)
        executable(self.bin / "ansible-playbook", ANSIBLE_STUB)
        executable(self.bin / "gpg", GPG_STUB)

    def run_row(self, command: str, askpass: Path | None, session: dict[str, str]) -> tuple[int, list[dict]]:
        own = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.base), "GPG_TTY": "/dev/pts/9"}
        if askpass is not None:
            own["SUDO_ASKPASS"] = str(askpass)
        host = runner.Host(shell=str(self.shell), operator=None, council=None, marker=self.base / runner.MARKER, session=lambda: dict(session))
        reports: list[dict] = []
        with mock.patch.dict(os.environ, own, clear=True):
            code = runner.execute({"command": command, "directory": str(self.base)}, host, reports.append)
        for report in reports:
            self.assertNotIn(SECRET, report["output"])
        return code, reports

    def test_sudo_dash_a_gets_the_secret_from_the_desktop_askpass(self):
        code, reports = self.run_row("sudo -A echo ran-as-root", self.good, self.session)
        self.assertEqual((code, reports[-1]["output"]), (0, "ran-as-root\n"))

    def test_a_cancelled_askpass_fails_the_row_with_askpass_cancelled(self):
        code, reports = self.run_row("sudo -A true", self.cancel, self.session)
        self.assertNotEqual(code, 0)
        self.assertIn("askpass cancelled", reports[-1]["output"])

    def test_a_wrong_password_fails_the_row(self):
        code, reports = self.run_row("sudo -A true", self.wrong, self.session)
        self.assertNotEqual(code, 0)
        self.assertIn("sudo: wrong password", reports[-1]["output"])

    def test_ask_become_pass_runs_through_the_askpass_wrapper(self):
        code, reports = self.run_row("ansible-playbook site.yml --ask-become-pass", self.good, self.session)
        self.assertEqual((code, reports[-1]["output"]), (0, "ansible: became root\n"))
        code, reports = self.run_row("ansible-playbook site.yml -K", self.good, self.session)
        self.assertEqual((code, reports[-1]["output"]), (0, "ansible: became root\n"))

    def test_gpg_rows_lose_gpg_tty_and_see_the_desktop(self):
        code, reports = self.run_row("gpg --decrypt secrets.gpg", self.good, self.session)
        self.assertEqual((code, reports[-1]["output"]), (0, "GPG_TTY=unset WAYLAND_DISPLAY=wayland-test\n"))

    def test_without_a_desktop_the_row_ends_at_once_naming_the_cause(self):
        started = time.monotonic()
        code, reports = self.run_row("sudo -A true", self.good, {})
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(code, 1)
        self.assertEqual(len(reports), 1)
        self.assertTrue(reports[0]["output"].startswith(desktop.UNAVAILABLE), reports[0]["output"])
        self.assertEqual((reports[0]["code"], reports[0]["refused"]), (1, False))


class TestAskpassWrapper(DesktopCase):
    def test_the_wrapper_is_executable_and_ships_next_to_the_runner(self):
        self.assertEqual(desktop.WRAPPER.parent, Path(runner.__file__).resolve().parent)
        self.assertTrue(os.access(desktop.WRAPPER, os.X_OK))


if __name__ == "__main__":
    unittest.main()
