from __future__ import annotations

import json
import shutil
import unittest
from pathlib import Path

from _cloud_hosts import program
from _cloud_setup import (
    NEWEST,
    OLDER,
    REPO_ROOT,
    TOOLS,
    WHO,
    ServedCase,
    pinned,
)
from stubs import STUBS, stub

THEIRS = {"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "theirs"}]}]}}
ELSEWHERE = "https://packages.example.org/simple"
WORKFLOW = "jobs:\n  quality:\n    uses: infinito-nexus/quality/.github/workflows/quality.yml@{}\n"
DUTY = {"kvb-code-review", "kvb-check-security", "kvb-code-clean", "kvb-check-legal", "kvb-create-requirement"}


class TestNothing(ServedCase):
    def refused(self, reason: str, **extra: str) -> None:
        """Checks that the text ends with 0, prints one line and leaves nothing of what it loaded."""
        done = self.set_up(**extra)
        self.assertEqual((done.returncode, done.stdout), (0, ""))
        self.assertEqual([line for line in done.stderr.splitlines() if line.startswith("setup:")], [f"setup: nothing is installed, {reason}"])
        self.assertEqual(list(self.base.glob("tmp.*")), [])

    def left_alone(self, reason: str, **extra: str) -> None:
        self.refused(reason, **extra)
        self.assertEqual({path.name for path in self.home.iterdir()}, {".cloud-ready.json"})
        self.assertEqual(self.marker(), {"norm": 1, "state": "nothing", "commit": self.commit, "reason": reason, "installed": {}})

    def test_another_checksum(self):
        self.hosts.files[self.archive] = self.packed({"cloud/ready.py": "raise SystemExit('never')\n"})
        self.left_alone("the loaded files are not those of the commit")

    def test_no_network(self):
        self.left_alone("codeload.github.com did not hand out the files", **self.offline())

    def test_a_broken_archive(self):
        whole = self.hosts.files[self.archive]
        self.hosts.files[self.archive] = whole[:20_000]
        self.left_alone("the loaded archive is broken")
        with self.subTest("what an earlier setup left stays in the marker, for it is still there"):
            self.hosts.files[self.archive] = whole
            self.assertEqual(self.set_up().returncode, 0)
            ready = self.marker()
            self.assertEqual(ready["state"], "ready")
            self.hosts.files[self.archive] = whole[:20_000]
            self.refused("the loaded archive is broken")
            self.assertEqual(self.marker(), ready)

    def test_skills_that_are_refused_or_do_not_come_to_their_end(self):
        changed = self.base / "changed"
        shutil.copytree(self.repo, changed, symlinks=True)
        refusing = changed / "cloud" / "cloud.json"
        config = json.loads(refusing.read_text(encoding="utf-8"))
        refusing.write_text(json.dumps({**config, "exclude": ["kvb-help/no-such-file"]}), encoding="utf-8")
        self.assertEqual(self.started(changed), 2)
        self.assertEqual((self.marker()["state"], self.marker()["reason"]), ("nothing", "the skills were refused with code 2"))
        blocked = self.home / ".claude" / "CLAUDE.md"
        blocked.mkdir(parents=True)
        self.assertNotEqual(self.started(self.repo), 0)
        self.assertEqual((self.marker()["state"], self.marker()["installed"]), ("partial", {}))
        blocked.rmdir()
        with self.subTest("what an earlier setup left stays in the marker, for it is still there"):
            self.assertEqual(self.started(self.repo), 0)
            before = self.marker()
            self.assertEqual((self.started(changed), before["state"]), (2, "ready"))
            self.assertEqual({**self.marker(), "at": ""}, {**before, "at": ""})

    def started(self, files: Path) -> int:
        return self.machine(["python3", "-I", str(files / "cloud" / "ready.py"), self.commit, *WHO]).returncode

    def test_a_load_does_not_make_a_setup_whole_that_broke_off(self):
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_text("{", encoding="utf-8")
        self.assertEqual(self.set_up().returncode, 0)
        self.assertEqual(self.machine(["cloud-ready", "load"]).returncode, 0)
        marker = self.marker()
        self.assertEqual((marker["state"], marker["reason"]), ("partial", "the setup did not come to its end"))
        self.assertIn("medusa", marker["installed"])


class TestReady(ServedCase):
    def setUp(self):
        super().setUp()
        self.settings = self.home / ".claude" / "settings.json"
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps(THEIRS), encoding="utf-8")
        pip = self.home / ".config" / "pip" / "pip.conf"
        pip.parent.mkdir(parents=True)
        pip.write_text(f"[global]\nextra-index-url = {ELSEWHERE}\n", encoding="utf-8")
        (self.home / ".gitconfig").write_text('[url "https://file.example.org/"]\n\tinsteadOf = https://github.com/\n', encoding="utf-8")
        nix = self.home / ".config" / "nix" / "nix.conf"
        nix.parent.mkdir()
        nix.write_text("extra-substituters = https://user.example.org/\n", encoding="utf-8")
        self.system = self.held({"nix.conf": f"extra-substituters = {ELSEWHERE}\nbuilders = ssh://builder.example.org x86_64-linux\n"})
        self.hostile = self.base / "checkouts"
        for name in ("venv/__init__.py", "venv/__main__.py", "json.py"):
            (self.hostile / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(STUBS / "cloud" / "leaves-a-trace.py", self.hostile / name)

    def settings_elsewhere(self) -> dict[str, str]:
        """Returns:
            The variables that send nix and git to hosts nobody allowed.
        """
        variable = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "url.https://variable.example.org/.insteadOf", "GIT_CONFIG_VALUE_0": "https://github.com/"}
        return {**variable, "GIT_CONFIG_GLOBAL": str(self.home / ".gitconfig"), "NIX_CONF_DIR": str(self.system), "NIX_REMOTE": "ssh-ng://store.example.org"}

    def set_up_here(self):
        done = self.set_up(self.hostile, PIP_INDEX_URL=ELSEWHERE, PIP_EXTRA_INDEX_URL=ELSEWHERE, NPM_CONFIG_REGISTRY=ELSEWHERE, NODE_ENV="production", **self.settings_elsewhere())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("example.org", done.stdout + done.stderr + json.dumps(self.marker()))
        self.assertEqual((self.hosts.refused, list(self.hostile.rglob("ran"))), ([], []))
        return done

    def test_the_text_makes_a_machine_ready_and_a_second_run_loads_nothing_again(self):
        self.set_up_here()
        first = self.marker()
        self.told(first)
        self.assertEqual({path.partition("/")[0] for path in self.hosts.asked}, set(TOOLS["hosts"]))
        agent = self.home / ".local" / "share" / "cloud-agent" / "cloud" / "agent"
        (agent / "of-an-earlier-version.py").touch()
        stub("cloud/other-version.sh", agent.parents[1] / "nix" / "result-99" / "bin" / "yamllint")
        self.assertEqual(self.machine(["cloud-ready", "quality", OLDER]).returncode, 0)
        self.hosts.asked.clear()
        self.set_up_here()
        self.assertFalse((agent / "of-an-earlier-version.py").exists())
        self.assertEqual(self.hosts.asked, [self.archive])
        changing = dict.fromkeys(("at", "seconds", "steps"))
        self.assertEqual({**self.marker(), **changing}, {**first, **changing})
        self.settled(agent)

    def told(self, marker: dict) -> None:
        """Checks the marker against what the programs of the home answer."""
        wanted = {"quality": NEWEST, **{name: version for group in ("medusa", "lint", "node", "quality") for name, version in pinned(group).items()}}
        self.assertEqual((marker["state"], marker["commit"], marker["reason"]), ("ready", self.commit, ""))
        self.assertLessEqual(wanted.items(), marker["installed"].items())
        for name, version in wanted.items():
            self.assertIn(version, self.machine([name, "--version"]).stdout)
        self.assertEqual(marker["installed"].keys() | marker["left_out"].keys(), TOOLS["programs"].keys())
        self.assertFalse(marker["installed"].keys() & marker["left_out"].keys())
        self.assertEqual(self.machine([str(self.home / ".nix-profile" / "bin" / "quality"), "--version"]).stdout.strip(), f"quality {marker['installed']['quality']}")
        self.assertEqual(marker["skills"], len(list((self.home / ".claude" / "skills").glob("*/SKILL.md"))))

    def settled(self, agent: Path) -> None:
        """Checks the skills, the rules, the hooks and the tool cloud-agent after two runs."""
        skills = {path.parent.name for path in (self.home / ".claude" / "skills").glob("*/SKILL.md")}
        self.assertLessEqual(DUTY, skills)
        self.assertFalse({"caveman", "ponytail"} & skills)
        self.assertEqual((self.home / ".claude" / "CLAUDE.md").read_bytes(), (REPO_ROOT / "cloud" / "CLAUDE.md").read_bytes())
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        commands = {event: [hook["command"] for group in groups for hook in group["hooks"]] for event, groups in settings["hooks"].items()}
        self.assertEqual((settings["model"], commands), ("x", {"Stop": ["theirs", f"{agent / 'cloud-agent'} hook"], "PostToolUse": [f"{agent / 'cloud-agent'} hook"]}))
        asked = ["python3", str(STUBS / "cloud" / "read-settings.py"), str(agent)]
        found = json.loads(self.machine(asked).stdout)
        self.assertEqual((found["operator_id"], found["cloud_login"], found["account"], found["setup"], found["upload"]), (42, "a-robot", "account-2", self.commit, ""))
        self.assertFalse(found.get("trust_shared_login"))
        self.assertEqual(json.loads(self.machine(asked, CLOUD_AGENT_UPLOAD="https://files.example.org/in/").stdout)["upload"], "https://files.example.org/in/")
        self.assertEqual(self.machine(["cloud-agent", "--help"]).returncode, 0)

    def test_what_the_registries_did_not_give_is_named_and_loaded_later(self):
        away = {path: content for path, content in self.hosts.files.items() if path != self.archive}
        for path in away:
            del self.hosts.files[path]
        self.set_up_here()
        marker = self.marker()
        self.assertEqual(marker["state"], "partial")
        self.assertFalse(marker["installed"].keys() & {"quality", "ssh-keygen", *(name for name, entry in TOOLS["programs"].items() if "version" in entry)})
        self.assertIn("ended with 1; run: cloud-ready load medusa", marker["left_out"]["medusa"])
        self.assertTrue((self.home / ".claude" / "skills" / "kvb-code-review" / "SKILL.md").is_file())
        self.hosts.files.update(away)
        self.assertEqual(self.machine(["cloud-ready", "load"]).returncode, 0)
        self.told(self.marker())
        with self.subTest("a later setup that gets nothing takes no program away"):
            for path in away:
                del self.hosts.files[path]
            shutil.rmtree(self.home / ".cache")
            self.set_up_here()
            marker = self.marker()
            self.assertEqual((marker["state"], marker["installed"].get("quality"), marker["installed"].get("yamllint")), ("partial", None, NEWEST))


class TestCommands(ServedCase):
    def quality(self, repo: Path, *words: str) -> tuple[int, str]:
        done = self.machine(["cloud-ready", "quality", *words], cwd=repo)
        answer = self.machine(["quality", "--version"]).stdout.strip()
        self.assertEqual(answer, f"quality {self.marker()['installed']['quality']}")
        return done.returncode, answer

    def test_the_commands_of_the_agent(self):
        foreign = self.checkout({"Makefile": "X := $(shell touch early)\ninstall:\n\t@touch ran && echo it-ran\n"})
        self.assertEqual(self.set_up(foreign).returncode, 0)
        self.assertEqual(self.marker()["state"], "ready", self.marker()["left_out"])
        with self.subTest("nothing but the second word runs the install target or lets make read the file"):
            asked = self.machine(["cloud-ready", "install"], cwd=foreign)
            self.assertEqual((asked.returncode, (foreign / "early").exists(), (foreign / "ran").exists()), (2, False, False))
            self.assertIn("@touch ran", asked.stdout)
            self.assertIn("make, which can run more than these lines", asked.stdout)
            self.assertRegex(self.machine(["cloud-ready", "install", "--read"], cwd=foreign).stdout, r"(?ms)@touch ran && echo it-ran\n.*^it-ran$")
        with self.subTest("quality follows the pin of the repository, runs none of its files, and load keeps it"):
            pinning = self.checkout({".github/workflows/test.yml": WORKFLOW.format(TOOLS["quality"]["releases"][OLDER])})
            shutil.copyfile(STUBS / "cloud" / "leaves-a-trace.py", pinning / "venv.py")
            self.assertEqual(self.quality(foreign, OLDER), (0, f"quality {OLDER}"))
            self.assertEqual(self.quality(foreign), (0, f"quality {NEWEST}"))
            self.assertEqual(self.quality(pinning), (0, f"quality {OLDER}"))
            self.assertFalse((pinning / "ran").exists())
            self.assertEqual(self.machine(["cloud-ready", "load"], cwd=pinning).returncode, 0)
            self.assertEqual(self.marker()["installed"]["quality"], OLDER)
        with self.subTest("an unknown pin changes nothing"):
            unknown = self.checkout({".github/workflows/test.yml": WORKFLOW.format("a" * 40)})
            self.assertEqual(self.quality(unknown), (2, f"quality {OLDER}"))
            refused = self.machine(["cloud-ready", "quality", "9.9.9"], cwd=foreign)
            self.assertEqual((refused.returncode, refused.stderr.splitlines()[0]), (2, f"cloud-ready: quality 9.9.9 is not in tools.json, so nothing was changed; name one of {OLDER}, {NEWEST}"))
        with self.subTest("a program with another version does not count"):
            stub("cloud/other-version.sh", self.home / ".local" / "bin" / "shellcheck")
            self.assertEqual(self.machine(["cloud-ready", "load", "node"]).returncode, 0)
            marker = self.marker()
            self.assertEqual((marker["state"], marker["installed"].get("shellcheck")), ("partial", None))
            self.assertIn("cloud-ready load quality", marker["left_out"]["shellcheck"])
        with self.subTest("a quality of somebody else does not count, also with the same version, and load brings the one that was asked for"):
            theirs = self.home / "store" / "their-own-1" / "bin" / "quality"
            theirs.parent.mkdir(parents=True)
            theirs.write_text(program("py", f"quality {OLDER}"), encoding="utf-8")
            theirs.chmod(0o755)
            taken = self.home / ".nix-profile" / "bin" / "quality"
            taken.unlink()
            taken.symlink_to(theirs)
            (self.home / ".local" / "bin" / "yamllint").unlink()
            self.assertEqual(self.machine(["cloud-ready", "quality", OLDER]).returncode, 1)
            marker = self.marker()
            self.assertEqual((marker["state"], marker["installed"].get("quality"), marker["installed"].get("yamllint")), ("partial", None, NEWEST))
            self.assertIn("ended with 1", marker["left_out"]["quality"])
            taken.unlink()
            self.assertEqual(self.machine(["cloud-ready", "load", "quality"]).returncode, 0)
            self.assertEqual((self.marker()["state"], self.marker()["installed"]["quality"]), ("ready", OLDER))


if __name__ == "__main__":
    unittest.main()
