from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OPERATOR = REPO_ROOT / "skills" / "kvb-org-operator" / "scripts" / "operator.py"
OPERATOR_SPEC = importlib.util.spec_from_file_location("kvb_operator_for_needs_you", OPERATOR)
operator_script = importlib.util.module_from_spec(OPERATOR_SPEC)
OPERATOR_SPEC.loader.exec_module(operator_script)
BEFORE_277 = re.compile(r"(?<![\w.-])(?:sudo|gpg2?)(?![\w./-])|(?<![\w-])(?:--ask-become-pass|-[A-Za-z]*K[A-Za-z]*)(?![\w-])")
PROMPTING = (
    "gh auth login", "gh auth refresh --hostname github.com", "ssh-keygen -t ed25519", "passwd", "/usr/bin/passwd kevin", "git credential fill",
    "ansible-playbook site.yml -K", "ansible-playbook site.yml --ask-become-pass", "sudo make install", "gpg --sign notes.txt",
    "ssh -t root@192.0.2.1 cryptroot-unlock", "ssh -o BatchMode=no -tt host", "cryptroot-unlock",
)
LOOK_ALIKES = ("gh auth status", "grep root /etc/passwd", "git config credential.helper store", "ssh host uptime", "ssh-add -l")
RUNS_IT = (
    "#!/bin/bash\nif ! sudo -n true; then\n  exit 1\nfi\n",
    'secret="$(sudo cat /etc/shadow)"\n',
    "keys=`gpg --list-secret-keys`\n",
    "bash -c 'cd /x && sudo make install'\n",
    'as_root() { sudo "$@"; }\n',
    "env -C /x nice sudo make\n",
    "find /x -exec sudo rm {} +\n",
    "flock /x.lock sudo make\n",
    "flock /x.lock bash -c 'sudo make'\n",
    "sudo python3 -I /x/pins.py run --pin /x/y.sh 0 -- bash /x/y.sh\n",
    "python3 -I /x/pins.py run --pin /x/y.sh 0 -- env sudo bash /x/y.sh\n",
    'ls | while read -r line; do /usr/bin/sudo rm "$line"; done\n',
    "bash <<'EOF'\nsudo make install\nEOF\n",
    "sudo -v\n",
    "true && ansible-playbook site.yml -vK\n",
    "echo 'an open quote\nsudo make install\n",
)
HANDS_IT_ON = (
    'eval "sudo make install"\n',
    "eval gpg --sign x\n",
    "trap 'sudo umount /x' EXIT\n",
    'trap -- "sudo umount /x" EXIT INT\n',
    "su -c 'sudo make' kevin\n",
    "su - kevin --command='sudo make'\n",
    "runuser -u kevin -c'gpg --sign x'\n",
    "script -qc 'sudo make' /dev/null\n",
    'script -q --command "gpg --sign x" /dev/null\n',
    "flock /x.lock -c 'sudo make'\n",
    "trap \"eval 'su -c \\\"sudo make\\\"'\" EXIT\n",
)
HOLDS_IT = (
    "SUDO=sudo\n$SUDO make install\n",
    '[ "$(id -u)" -eq 0 ] || SUDO="sudo -n"\nnice "$SUDO" make\n',
    "export SIGN='gpg --sign'\n${SIGN} x\n",
    "SUDO=$(command -v sudo || true)\n$SUDO make\n",
    "SUDO=`which sudo`\n$SUDO make\n",
    'if ! "$(command -v sudo)" make; then\n  exit 1\nfi\n',
    "${SUDO:-sudo} make\n",
    'SUDO="${SUDO-sudo}"\n"$SUDO" make\n',
    'AS_ROOT=sudo\nRUN="$AS_ROOT make"\nbash -c "$RUN"\n',
    "RUN='sudo make'\neval \"$RUN\"\n",
    'as_root() { $SUDO "$@"; }\nSUDO=sudo\nas_root make\n',
)
NAMES_IT = (
    "# sudo asks here\necho done\n",
    'echo "then run sudo make install"\n',
    "echo sudo gpg\n",
    "gh auth status || { echo 'log in first: gh auth login'; exit 1; }\n",
    "if ! command -v gpg >/dev/null; then\n  exit 1\nfi\n",
    "command -v sudo\n",
    "declare -A how=([gpg]=sign [sudo]=root)\n",
    "cat > notes.md <<'EOF'\nsudo make install\nEOF\n",
    "gh pr create --title 'fix: keep gpg keys' --body \"sudo stays narrow, -K too\"\n",
    "ssh -oStrictHostKeyChecking=yes host 'grep ^sudo: /etc/group'\n",
    'note="then run sudo make install"\necho "$note"\n',
    'SUDO=sudo\nmake SUDO="$SUDO"\n"$python" x.py\n',
    'keys=/x/gpg\n"$keys/run.sh"\n',
    'if [ -x "$(command -v sudo)" ]; then\n  echo found\nfi\n',
    "eval \"echo 'sudo asks here'\"\n",
    "trap 'echo \"sudo rows wait\"' EXIT\n",
    "su -c 'echo \"no sudo here\"' kevin\n",
    "script -qc 'cat sudo' /dev/null\n",
)


class TestPrompted(unittest.TestCase):
    def test_a_script_needs_the_terminal_for_what_it_runs(self):
        for script in (*RUNS_IT, *HANDS_IT_ON, *HOLDS_IT):
            with self.subTest(script=script):
                self.assertTrue(operator_script.needs_terminal("bash x.sh", script))

    def test_a_variable_the_command_sets_counts_in_the_script_it_starts(self):
        self.assertEqual([operator_script.needs_terminal(f"env SUDO={value} bash x.sh", "$SUDO make\n") for value in ("sudo", "nice")], [True, False])

    def test_negative_control_without_the_handed_code_or_the_variables_those_forms_stay_unseen(self):
        for scripts, name, blind in ((HANDS_IT_ON, "handed", lambda run: []), (HOLDS_IT, "holds_asking", lambda text, asking: False)):
            with unittest.mock.patch.object(operator_script, name, blind):
                for script in scripts:
                    with self.subTest(script=script, without=name):
                        self.assertFalse(operator_script.needs_terminal("bash x.sh", script))

    def test_negative_control_a_word_a_script_only_names_needs_no_terminal_though_the_bare_pattern_finds_it(self):
        for script in NAMES_IT:
            with self.subTest(script=script):
                self.assertFalse(operator_script.needs_terminal("bash x.sh", script))
                self.assertIsNotNone(operator_script.PROMPTED.search(script))

    def test_every_listed_command_needs_the_terminal_and_no_look_alike_does(self):
        for command in PROMPTING:
            with self.subTest(command=command):
                self.assertTrue(operator_script.needs_terminal(command))
        for command in (*LOOK_ALIKES, "gh pr view 1"):
            with self.subTest(command=command):
                self.assertFalse(operator_script.needs_terminal(command))

    def test_negative_control_the_pattern_before_277_misses_gh_auth_refresh(self):
        self.assertIsNone(BEFORE_277.search("gh auth refresh --hostname github.com"))
        self.assertIsNotNone(operator_script.PROMPTED.search("gh auth refresh --hostname github.com"))


class TestOperatorRows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "council"
        self.root.mkdir()
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        gh.chmod(0o755)
        sessions = self.base / "home" / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "s1.json").write_text(json.dumps({"sessionId": "s1", "name": "One"}), encoding="utf-8")
        self.env = {"PATH": f"{bin_dir}{os.pathsep}/usr/bin:/bin", "HOME": str(self.base / "home"), "AGENTS_COUNCIL_ROOT": str(self.root), "CLAUDE_CODE_SESSION_ID": "s1"}

    def operator(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OPERATOR), *args], capture_output=True, text=True, env=self.env, check=False)

    def row(self, slug: str) -> dict:
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))[f"operator/{slug}"]

    def add(self, slug: str, command: str) -> None:
        done = self.operator("add", slug, "--dir", str(self.base), "--command", command, "--reason", "r", "--check", "manual", "--kind", "operator")
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_gh_auth_refresh_is_stored_as_a_terminal_row_and_gh_pr_view_is_not(self):
        self.add("token", "gh auth refresh --hostname github.com")
        self.add("view", "gh pr view 1")
        self.assertIs(self.row("token").get("terminal"), True)
        self.assertNotIn("terminal", self.row("view"))

    def pinned(self, name: str, body: str) -> bool | None:
        script = self.base / name
        script.write_text(body, encoding="utf-8")
        digest = hashlib.sha256(script.read_bytes()).hexdigest()
        done = self.operator("add", "pinned", "--dir", str(self.base), "--command", f"bash {script}", "--pin", f"{script}={digest}", "--reason", "r", "--check", "manual", "--kind", "operator")
        self.assertEqual(done.returncode, 0, done.stderr)
        return self.row("pinned").get("terminal")

    def test_a_pinned_script_that_prompts_makes_a_terminal_row_and_a_quiet_one_does_not(self):
        self.assertIs(self.pinned("unlock.sh", "#!/bin/bash\nssh -t root@192.0.2.1 cryptroot-unlock\n"), True)
        self.assertIsNone(self.pinned("quiet.sh", "#!/bin/bash\necho done\n"))

    def test_a_pinned_shell_file_is_read_under_any_name_a_shell_script_has_and_no_other_program_is(self):
        for name, body in (("run", "sudo true\n"), ("step.zsh", "sudo true\n"), ("step.ksh", "sudo true\n"), ("korn", "#!/bin/ksh\nsudo true\n"), ("v1.2", "#!/usr/bin/env -S dash -e\nsudo true\n")):
            with self.subTest(name=name):
                self.assertIs(self.pinned(name, body), True)
        for name, body in (("run", "make install\n"), ("tool", "#!/usr/bin/env python3\nsudo true\n"), ("binary", "\x7fELF\0\nsudo true\n"), ("notes.md", "sudo true\n")):
            with self.subTest(name=name, body=body):
                self.assertIsNone(self.pinned(name, body))

    def test_a_word_in_the_message_or_in_a_pinned_data_or_python_file_makes_no_terminal_row_until_the_script_runs_it(self):
        files = {"row.sh": "#!/bin/bash\ncat \"$@\"\n", "cut.py": "TAILS = {\"gpg\": 1}\n", "body.md": "Run `sudo make install`.\n"}
        for script, terminal in ((files["row.sh"], None), (files["row.sh"] + "sudo true\n", True)):
            with self.subTest(terminal=terminal):
                pins = []
                for name, text in {**files, "row.sh": script}.items():
                    (self.base / name).write_text(text, encoding="utf-8")
                    pins += ["--pin", f"{self.base / name}={hashlib.sha256(text.encode()).hexdigest()}"]
                command = shlex.join(["bash", *(str(self.base / name) for name in files), "Fixed: sudo rows ask, gpg stays"])
                done = self.operator("add", "ship", "--dir", str(self.base), "--command", command, *pins, "--reason", "r", "--check", "manual", "--kind", "operator")
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIs(self.row("ship").get("terminal"), terminal)

    def test_cli_hands_the_open_row_to_the_terminal_with_why_and_a_new_add_clears_it(self):
        self.add("push", "gh pr view 1")
        other = self.operator("cli", "push", "--why", "x", "--command", "gh pr view 2", "--dir", str(self.base))
        self.assertEqual(other.returncode, 0, other.stderr)
        self.assertIn("nothing handed to the CLI", other.stdout)
        self.assertNotIn("terminal", self.row("push"))
        handed = self.operator("cli", "push", "--why", "it waited 15 min in the hub for your input", "--command", "gh pr view 1", "--dir", str(self.base))
        self.assertEqual(handed.returncode, 0, handed.stderr)
        row = self.row("push")
        self.assertEqual((row["terminal"], row["cli_why"], row["status"]), (True, "it waited 15 min in the hub for your input", "queued"))
        self.add("push", "gh pr view 1")
        self.assertNotIn("cli_why", self.row("push"))


if __name__ == "__main__":
    unittest.main()
