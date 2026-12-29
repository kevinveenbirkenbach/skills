from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
CLIENT = REPO_ROOT / "orchestrator" / "client"
RENDER = REPO_ROOT / "scripts" / "managed-hooks.sh"
PATCHER = REPO_ROOT / "scripts" / "enable-plugins.js"
ORCHESTRATOR = REPO_ROOT / "scripts" / "orchestrator.sh"
HUB_EVENTS = ("PermissionRequest", "PostToolUse", "PostToolUseFailure", "Stop", "UserPromptSubmit", "SubagentStop", "SessionEnd")
MUST = {
    *((event, "permission_hook.py", "--bound") for event in HUB_EVENTS),
    ("UserPromptSubmit", "radio.py", "hook"),
    ("PostToolBatch", "radio.py", "tool"),
    ("SessionStart", "radio.py", "listen"),
    ("Stop", "radio.py", "listen"),
    ("Stop", "radio.py", "mailbox"),
    ("PreToolUse", "radio.py", "block"),
    ("PreToolUse", "hooks.py", "pre-bash"),
    ("PostToolUse", "hooks.py", "post-bash"),
    ("PreToolUse", "hooks.py", "pre-agent"),
    ("SessionStart", "hooks.py", "session-start"),
    ("PreToolUse", "council.py", "gate"),
    ("Stop", "operator.py", "remind"),
}
OPTIONAL = {("UserPromptSubmit", "watch.py", "watch"), ("PreToolUse", "log.py", "spawn"), ("PreToolUse", "graph.py", "hook"), ("SessionStart", "account.py", "hook")}
STAGE_1 = {"sandbox": {"enabled": True}}
STAGE_1B = {"sandbox": {"enabled": True, "failIfUnavailable": True, "filesystem": {"denyRead": ["~/.ssh/id_rsa", "~/.gnupg"]}}, "permissions": {"deny": ["Bash(curl:*)"]}}
SCRIPT = re.compile(r'/([\w.-]+\.(?:py|sh))"')


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def shape(path: Path) -> set[tuple[str, str, str]]:
    """Returns:
        (event, script file name, last command word) per hook of the
        settings file at path; none while it is missing.
    """
    if not path.is_file():
        return set()
    found = set()
    for event, entries in json.loads(path.read_text(encoding="utf-8")).get("hooks", {}).items():
        for hook in (hook for entry in entries for hook in entry.get("hooks", [])):
            script = SCRIPT.search(hook["command"])
            found.add((event, script[1] if script else "", hook["command"].rsplit(" ", 1)[-1]))
    return found


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestManagedHooks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        hub = self.home / ".local" / "share" / "kvb-orchestrator"
        shutil.copytree(CLIENT, hub / "client", ignore=shutil.ignore_patterns("__pycache__"))
        (hub / ".env").write_text("KVB_ORCHESTRATOR_PORT=1\n", encoding="utf-8")
        (self.home / ".claude").mkdir(parents=True)
        self.stage = self.root / "stage.json"
        self.stage.write_text(json.dumps(STAGE_1), encoding="utf-8")
        self.managed = self.root / "etc" / "claude-code" / "managed-settings.json"
        self.managed.parent.mkdir(parents=True)
        self.managed.write_text(json.dumps(STAGE_1B, indent=2) + "\n", encoding="utf-8")
        self.out = self.root / "rendered"
        self.local = self.home / ".claude" / "settings.local.json"
        self.settings = self.home / ".claude" / "settings.json"
        self.env = {**os.environ, "HOME": str(self.home), "KVB_MANAGED_SETTINGS": str(self.managed)}

    def run_command(self, code: int, argv: list[str], **more: str) -> subprocess.CompletedProcess:
        done = subprocess.run(argv, env={**self.env, **more}, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, code, done.stderr)
        return done

    def render(self, *stage: str, code: int = 0) -> subprocess.CompletedProcess:
        return self.run_command(code, ["/usr/bin/bash", str(RENDER), str(self.out), *stage])

    def user_files(self) -> None:
        self.run_command(0, ["node", str(PATCHER), str(self.local)])
        self.run_command(0, ["/usr/bin/bash", str(ORCHESTRATOR), "hook"])

    def user_hooks(self) -> set[tuple[str, str, str]]:
        return shape(self.local) | shape(self.settings)

    def install(self, code: int) -> tuple[subprocess.CompletedProcess, Path]:
        stubs, log = self.root / "bin", self.root / "sudo.log"
        stub("install/managed-sudo.sh", stubs / "sudo")
        more = {"PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}", "SUDO_LOG": str(log)}
        return self.run_command(code, ["/usr/bin/bash", str(self.out / "install-managed-settings.sh")], **more), log

    def test_the_render_keeps_the_installed_settings_and_holds_exactly_the_must_have_hooks(self):
        done = self.render()
        rendered = self.out / "managed-settings.json"
        data = json.loads(rendered.read_text(encoding="utf-8"))
        self.assertEqual({key: value for key, value in data.items() if key != "hooks"}, STAGE_1B)
        self.assertEqual(shape(rendered), MUST)
        self.assertEqual(data["hooks"], json.loads((self.out / "must-have-hooks.json").read_text(encoding="utf-8"))["hooks"])
        script = (self.out / "install-managed-settings.sh").read_text(encoding="utf-8")
        pins = dict(re.findall(r"^(HOOKS_SHA|EXPECTED|OLD)=(\w*)$", script, re.MULTILINE))
        self.assertEqual(pins, {"HOOKS_SHA": sha(self.out / "must-have-hooks.json"), "EXPECTED": sha(rendered), "OLD": sha(self.managed)})
        self.assertIn(f"{sha(self.out / 'install-managed-settings.sh')}  {self.out / 'install-managed-settings.sh'}", done.stdout)

    def test_a_second_render_adds_no_hook_twice(self):
        self.render()
        first = (self.out / "managed-settings.json").read_bytes()
        self.managed.write_bytes(first)
        self.render()
        self.assertEqual((self.out / "managed-settings.json").read_bytes(), first)

    def test_a_new_stage_counts_only_with_the_sha256_its_card_showed(self):
        for wrong in ([], [sha(self.managed)]):
            with self.subTest(digest=wrong):
                self.render(str(self.stage), *wrong, code=1)
                self.assertFalse(self.out.exists())
        self.render(str(self.stage), sha(self.stage))
        data = json.loads((self.out / "managed-settings.json").read_text(encoding="utf-8"))
        self.assertEqual({key: value for key, value in data.items() if key != "hooks"}, STAGE_1)

    def test_the_user_files_hold_the_must_have_set_until_the_managed_file_does_and_then_none_of_it(self):
        self.user_files()
        self.assertLessEqual(MUST, self.user_hooks())
        self.render()
        shutil.copy(self.out / "managed-settings.json", self.managed)
        self.user_files()
        self.assertEqual(self.user_hooks() & MUST, set())
        self.assertLessEqual(OPTIONAL, shape(self.local))

    def test_a_project_without_the_skills_gets_the_hooks_of_the_home_and_one_with_them_its_own(self):
        for name, own in (("bare", False), ("others", False), ("full", True)):
            with self.subTest(project=name):
                claude = self.root / name / ".claude"
                gate = claude / "skills" / "kvb-org-organize" / "scripts" / "council.py"
                {"bare": claude, "others": claude / "skills" / "deploy", "full": gate.parent}[name].mkdir(parents=True)
                if own:
                    gate.touch()
                self.run_command(0, ["node", str(PATCHER), str(claude / "settings.local.json")])
                hooks = json.loads((claude / "settings.local.json").read_text(encoding="utf-8"))["hooks"]
                commands = [hook["command"] for entries in hooks.values() for entry in entries for hook in entry["hooks"]]
                expected = claude if own else self.home / ".claude"
                self.assertEqual([command for command in commands if f"{expected}/skills/" not in command], [])

    def test_a_managed_file_older_than_a_must_have_hook_leaves_that_hook_in_the_user_file(self):
        self.render()
        older = json.loads((self.out / "managed-settings.json").read_text(encoding="utf-8"))
        older["hooks"]["SessionStart"] = [entry for entry in older["hooks"]["SessionStart"] if "radio.py" not in entry["hooks"][0]["command"]]
        self.managed.write_text(json.dumps(older), encoding="utf-8")
        self.user_files()
        self.user_files()
        self.assertEqual(self.user_hooks() & MUST, {("SessionStart", "radio.py", "listen")})

    def test_the_listener_starts_on_a_resume_exactly_as_after_a_turn(self):
        self.user_files()
        hooks = json.loads(self.local.read_text(encoding="utf-8"))["hooks"]
        (resumed,), (stopped,) = ([entry for entry in hooks[event] if entry["hooks"][0]["command"].endswith('radio.py" listen')] for event in ("SessionStart", "Stop"))
        self.assertEqual(resumed, {"matcher": "resume", **stopped})
        self.assertIs(stopped["hooks"][0]["asyncRewake"], True)

    def test_the_install_row_installs_the_render_and_leaves_no_user_file_with_a_must_have_hook(self):
        self.user_files()
        self.render()
        done, log = self.install(0)
        self.assertEqual(self.managed.read_bytes(), (self.out / "managed-settings.json").read_bytes())
        self.assertEqual(log.read_text(encoding="utf-8").splitlines(), [f"install -D -o root -g root -m 0644 {self.out / 'managed-settings.json'} {self.managed}"])
        self.assertIn(f"installed {self.managed}", done.stdout)
        self.assertEqual(self.user_hooks() & MUST, set())
        self.assertLessEqual(OPTIONAL, shape(self.local))

    def test_the_install_row_refuses_once_any_pinned_input_changed(self):
        before = self.managed.read_bytes()
        for name, path in (("hooks", self.out / "must-have-hooks.json"), ("render", self.out / "managed-settings.json"), ("installed", self.managed)):
            with self.subTest(changed=name):
                self.managed.write_bytes(before)
                self.render()
                path.write_bytes(path.read_bytes() + b" ")
                done, log = self.install(1)
                self.assertIn("refusing:", done.stderr)
                self.assertFalse(log.exists())
                self.assertEqual(self.managed.read_bytes(), before + (b" " if name == "installed" else b""))

    def test_a_render_without_installed_settings_and_without_a_stage_says_why(self):
        self.managed.unlink()
        done = self.render(code=1)
        self.assertIn("is not installed", done.stderr)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
