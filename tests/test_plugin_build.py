from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD = REPO_ROOT / "cloud" / "plugin" / "build.py"
CONFIG = json.loads((REPO_ROOT / "cloud" / "plugin" / "portable.json").read_text(encoding="utf-8"))
THINK = "Think."
HEAD = "---\nname: {name}\ndescription: Say it.\n{extra}---\n\n{body}\n"


class PluginCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        self.config = {**CONFIG, "skills": ["think-*", "clean"], "third_party": ["third"], "people": ["Ada"], "allow": {}}
        for name in ("think-a", "think-b", "clean", "hosted"):
            self.skill(name, THINK, "skills")
        (self.root / "cloud" / "plugin").mkdir(parents=True)
        self.configure()

    def configure(self, **changes: object) -> None:
        self.config.update(changes)
        (self.root / "cloud" / "plugin" / "portable.json").write_text(json.dumps(self.config), encoding="utf-8")

    def skill(self, name: str, body: str, folder: str, extra: str = "") -> Path:
        """Returns:
            The folder of a skill written into the scratch repository.
        """
        path = self.root / folder / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "SKILL.md").write_text(HEAD.format(name=name, extra=extra, body=body), encoding="utf-8")
        return path

    def build(self, *args: str, root: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(BUILD), "--root", str(root or self.root), *args], capture_output=True, text=True, timeout=60, check=False)

    def manifest(self, name: str) -> dict:
        return json.loads((self.root / ".claude-plugin" / name).read_text(encoding="utf-8"))


class TestPluginBuild(PluginCase):
    def test_both_manifests_list_exactly_the_portable_set_at_the_release(self):
        done = self.build("write", "--tag", "v1.2.3")
        self.assertEqual(done.returncode, 0, done.stderr)
        plugin, market = self.manifest("plugin.json"), self.manifest("marketplace.json")
        wanted = ["./skills/clean", "./skills/think-a", "./skills/think-b"]
        self.assertEqual((plugin["skills"], market["plugins"][0]["skills"]), (wanted, wanted))
        self.assertEqual({plugin["version"], market["metadata"]["version"], market["plugins"][0]["version"]}, {"1.2.3"})
        self.assertEqual(market["plugins"][0]["homepage"], f"{CONFIG['repository']}/tree/v1.2.3")

    def test_a_branch_or_anything_else_than_a_release_tag_is_refused_and_writes_nothing(self):
        for tag in ("master", "v1.2", "1.2.3", "v1.2.3-rc1", "v1.2.3\n"):
            with self.subTest(tag=tag):
                done = self.build("write", "--tag", tag)
                self.assertEqual(done.returncode, 2)
                self.assertIn("is no release tag", done.stderr)
        self.assertFalse((self.root / ".claude-plugin").exists())

    def test_each_gate_refuses_its_finding_by_skill_and_file_and_writes_nothing(self):
        cases = {
            "radio.py": {"body": "Run radio.py now."}, "queue.py": {"body": "Run queue.py now."}, "approval.py": {"body": "Run approval.py."},
            "hub MCP server": {"body": "Ask kvb-orchestrator."}, "host path": {"body": "Read agents-shared."}, "frontmatter key hooks": {"body": THINK, "extra": "hooks: x\n"},
            "! line": {"body": "!`date`"}, "MCP server": {"body": '{"mcpServers": {}}'}, "the name of a person": {"body": "Ask Ada."},
            "a private network address": {"body": "See http://192.168.1.4/x"}, "a mail address": {"body": "Write to someone@example.org"},
        }
        for finding, words in cases.items():
            with self.subTest(finding=finding):
                self.skill("think-a", folder="skills", **words)
                done = self.build("write", "--tag", "v1.2.3")
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertRegex(done.stderr, rf"plugin: refused think-a: .*{re.escape(finding)}.* in SKILL\.md")
        self.skill("think-a", THINK, "skills")
        for relative, content, finding in (("hooks/hooks.json", "{}", "hook"), (".mcp.json", "{}", "MCP server"), ("scripts/load.py", "import urllib.request\n", "network"), ("notes.md", "/home/ada/x", "host path")):
            with self.subTest(file=relative):
                path = self.root / "skills" / "think-a" / relative
                path.parent.mkdir(exist_ok=True)
                path.write_text(content, encoding="utf-8")
                done = self.build("write", "--tag", "v1.2.3")
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(f"plugin: refused think-a: {finding} in {relative}", done.stderr)
                path.unlink()
        self.assertFalse((self.root / ".claude-plugin").exists())
        self.assertEqual(self.build("write", "--tag", "v1.2.3").returncode, 0)

    def test_the_commit_an_address_pins_is_no_key_and_a_token_in_its_place_is(self):
        for value, code in (("26cb09ca30099e466359aeee56c67ba55d540611", 0), ("26cb09Xa30K99e4b6359aQee56c6Zba55d5W0611", 1)):
            with self.subTest(value=value):
                self.skill("think-a", f"Run nix profile install 'git+https://example.org/quality?ref=main&rev={value}&shallow=1'", "skills")
                self.assertEqual(self.build("write", "--tag", "v1.2.3").returncode, code)

    def test_a_host_bound_skill_outside_the_set_is_no_finding_and_a_pattern_without_a_skill_is(self):
        self.skill("hosted", "Run radio.py now.", "skills")
        self.assertEqual(self.build("write", "--tag", "v1.2.3").returncode, 0)
        self.configure(skills=["think-*", "gone"])
        done = self.build("write", "--tag", "v1.2.3")
        self.assertEqual((done.returncode, "portable.json names gone" in done.stderr), (2, True), done.stderr)

    def test_an_allowance_no_file_needs_is_refused(self):
        self.configure(allow={"clean/SKILL.md": ["radio.py"]})
        self.assertEqual(self.build("write", "--tag", "v1.2.3").returncode, 2)

    def test_check_tells_a_set_that_moved_since_the_manifests_were_written(self):
        self.assertEqual(self.build("check").returncode, 2)
        self.build("write", "--tag", "v1.2.3")
        self.assertEqual(self.build("check").returncode, 0)
        self.skill("think-c", THINK, "skills")
        done = self.build("check")
        self.assertEqual((done.returncode, "plugin.json, marketplace.json differ" in done.stderr), (1, True), done.stderr)

    def test_the_manifests_of_this_repository_are_those_of_its_portable_set(self):
        done = self.build("check", root=REPO_ROOT)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_install_puts_the_set_and_the_third_party_skills_into_agents_skills_and_nothing_else(self):
        self.skill("third", THINK, "restored")
        self.skill("unasked", THINK, "restored")
        target = self.root / "home"
        stale = target / ".agents" / "skills" / "think-a" / "old.md"
        stale.parent.mkdir(parents=True)
        stale.write_text("old", encoding="utf-8")
        done = self.build("install", "--third", str(self.root / "restored"), "--target", str(target))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file()), [f".agents/skills/{name}/SKILL.md" for name in ("clean", "think-a", "think-b", "third")])

    def test_install_without_a_third_party_skill_it_names_stops_before_copying(self):
        target = self.root / "home"
        done = self.build("install", "--third", str(self.root / "restored"), "--target", str(target))
        self.assertEqual((done.returncode, target.exists()), (2, False), done.stderr)


class TestPortableInstall(PluginCase):
    def install(self, *args: str, target: str = "") -> subprocess.CompletedProcess:
        """Args:
            target: TARGET as it is typed beside the repository, "" for the
                whole path.

        Returns:
            The finished install.sh of a scratch repository that holds only
            what its portable install needs, with a fake skills program.
        """
        for name in ("scripts/install.sh", "cloud/plugin/build.py", "cloud/install.py"):
            (self.root / name).parent.mkdir(exist_ok=True)
            shutil.copy(REPO_ROOT / name, self.root / name)
        shutil.copytree(REPO_ROOT / "skills" / "kvb-check-leaks", self.root / "skills" / "kvb-check-leaks", ignore=shutil.ignore_patterns("__pycache__"))
        self.target = self.root.parent / "home"
        self.target.mkdir(exist_ok=True)
        (self.root / "tools").mkdir(exist_ok=True)
        stub("install/npx.sh", self.root / "tools" / "skills-cli.sh")
        env = {"PATH": os.environ["PATH"], "HOME": str(self.target), "TARGET": target or str(self.target)}
        return subprocess.run(["bash", str(self.root / "scripts" / "install.sh"), *args], cwd=self.root.parent, env=env, capture_output=True, text=True, timeout=60, check=False)

    def test_install_sh_portable_leaves_exactly_the_portable_set_and_no_setting_in_the_target(self):
        self.configure(third_party=["caveman"])
        self.skill("caveman", THINK, ".agents/skills")
        done = self.install("--portable")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(path.relative_to(self.target).as_posix() for path in self.target.rglob("*") if path.is_file()), [f".agents/skills/{name}/SKILL.md" for name in ("caveman", "clean", "think-a", "think-b")])

    def test_install_sh_portable_takes_a_relative_target_from_where_it_was_called(self):
        self.configure(third_party=["caveman"])
        self.skill("caveman", THINK, ".agents/skills")
        done = self.install("--portable", target="home")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((self.target / ".agents" / "skills" / "clean" / "SKILL.md").is_file())
        self.assertFalse((self.root / "home").exists())

    def test_the_repository_itself_is_no_target_and_keeps_its_restored_skills(self):
        self.configure(third_party=["caveman"])
        held = self.skill("caveman", THINK, ".agents/skills")
        done = self.build("install", "--third", str(self.root / ".agents" / "skills"), "--target", str(self.root))
        self.assertEqual((done.returncode, (self.root / ".agents" / "skills" / "caveman" / "SKILL.md").is_file()), (2, True), f"{held} {done.stderr}")
        self.assertIn("name another target", done.stderr)

    def test_a_target_linked_to_the_skills_of_the_repository_keeps_them(self):
        self.configure(third_party=[])
        (self.root / ".agents" / "skills").mkdir(parents=True)
        target = self.root.parent / "linked"
        (target / ".agents").mkdir(parents=True)
        (target / ".agents" / "skills").symlink_to(self.root / "skills")
        done = self.build("install", "--third", str(self.root / ".agents" / "skills"), "--target", str(target))
        self.assertEqual((done.returncode, (self.root / "skills" / "think-a" / "SKILL.md").is_file()), (2, True), done.stderr)
        self.assertIn("name another target", done.stderr)

    def test_install_sh_portable_copies_nothing_when_a_gate_refuses(self):
        self.configure(third_party=["caveman"])
        self.skill("caveman", THINK, ".agents/skills")
        self.skill("think-a", "Run radio.py now.", "skills")
        done = self.install("--portable")
        self.assertEqual((done.returncode, list(self.target.iterdir())), (1, []), done.stderr)

    def test_install_sh_refuses_an_unknown_word(self):
        done = self.install("--portabel")
        self.assertEqual((done.returncode, done.stderr), (2, "usage: [TARGET=DIR] install.sh [--portable]\n"))


@unittest.skipUnless(shutil.which("claude"), "no claude")
class TestPluginInstall(unittest.TestCase):
    def test_claude_installs_the_plugin_from_this_checkout_and_lists_exactly_the_portable_skills(self):
        with tempfile.TemporaryDirectory() as home:
            env = {**{key: value for key, value in os.environ.items() if not key.startswith("CLAUDE")}, "HOME": home}
            name = f"{CONFIG['plugin']}@{CONFIG['marketplace']}"
            for args in (("marketplace", "add", str(REPO_ROOT)), ("install", name), ("details", name)):
                done = subprocess.run(["claude", "plugin", *args], cwd=home, env=env, capture_output=True, text=True, timeout=120, check=False)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        listed = re.search(r"Skills \((\d+)\)  (.+)", done.stdout)
        wanted = [path.removeprefix("./skills/") for path in json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["skills"]]
        self.assertEqual((int(listed[1]), sorted(listed[2].split(", "))), (len(wanted), wanted))
        for kind in ("Agents", "Hooks", "MCP servers"):
            self.assertIn(f"{kind} (0)", done.stdout)


if __name__ == "__main__":
    unittest.main()
