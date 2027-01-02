from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import cloud_support

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts"
BRIEF_PY = SCRIPTS / "brief.py"
HANDBACK_PY = SCRIPTS / "handback.py"
ROUTE_PY = REPO_ROOT / "skills" / "kvb-org-route" / "scripts" / "route.py"
RASCI_PY = REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"
TASK = "work/brief-lane"
REPO = "kevinveenbirkenbach/skills"
FILES = ("skills/kvb-org-parallel/scripts/brief.py", "tests/test_brief.py")
READS_ENV = 'token = os.environ["TOKEN"]'
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def loaded(path: Path):
    spec = importlib.util.spec_from_file_location(f"kvb_test_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BRIEF = loaded(BRIEF_PY)
HANDBACK = loaded(HANDBACK_PY)
CIRCLES = loaded(REPO_ROOT / "skills" / "kvb-dream" / "scripts" / "circles.py")
MEMORY = Path(".claude/projects/-app/memory")


def real_token() -> str:
    return "gh" + "p_" + "".join("aB3dE5gH7jK9mN1pQ2rS4tU6"[index % 24] for index in range(36))


class BriefCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.host = self.place("host", "/home/operator/sidetree")

    def env(self, place: Path) -> dict:
        return {"PATH": os.environ["PATH"], "HOME": str(place), "AGENTS_COUNCIL_ROOT": str(place / "council")}

    def rasci(self, place: Path, *args: str) -> None:
        done = subprocess.run([sys.executable, str(RASCI_PY), *args], capture_output=True, text=True, env=self.env(place), cwd=place, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)

    def place(self, name: str, workdir: str) -> Path:
        place = self.base / name
        kept = place / MEMORY
        kept.mkdir(parents=True)
        (place / "memory").symlink_to(kept)
        self.rasci(place, "set", TASK, "--objective", "Lanes start from one brief", "--branch", "cloud/brief-lane", "--base", "main", "--workdir", workdir)
        self.rasci(place, "kr", TASK, "add", "brief.py tests green")
        return place

    def remember(self, place: Path, name: str, applies: str | None, *body: str) -> None:
        front = ["---", f"name: {name}", *([f"applies: {applies}"] if applies is not None else []), "---", "", *body]
        (place / "memory" / f"{name}.md").write_text("\n".join(front) + "\n", encoding="utf-8")
        self.release(place, f"{name}.md")

    def release(self, place: Path, name: str) -> None:
        """Args:
            name: a memory file of the place; a cloud lane gets no other one.
        """
        history = CIRCLES.sibling("history").History(place, place / ".local" / "state" / "agents-council")
        history.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        history.keep(CIRCLES.sibling("history").STATUS, history.round({}))
        CIRCLES.Ledger(history).keep_release(history.head(), str(MEMORY / name), "all", "")

    def run_brief(self, place: Path, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(BRIEF_PY), *argv], capture_output=True, text=True, encoding="utf-8", env=self.env(place), cwd=place, check=False)

    def brief(self, place: Path, *claims: str) -> subprocess.CompletedProcess:
        return self.run_brief(place, TASK, "--class", "judgement", "--harness", "claude-code", "--repo", REPO, "--commit", "fd7837f", "--files", *FILES, "--claims", *claims, "--memory", str(place / "memory"))

    def memory_part(self, out: str) -> list[str]:
        lines = out.splitlines()
        return lines[lines.index(BRIEF.MEMORY_HEADER) : lines.index(HANDBACK.HEADER) - 1] if BRIEF.MEMORY_HEADER in lines else []

    def git(self, cwd: Path, *args: str) -> None:
        done = subprocess.run(["git", *args], capture_output=True, text=True, env={"PATH": os.environ["PATH"], "HOME": str(self.base), **GIT_ENV}, cwd=cwd, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)


class TestTags(BriefCase):
    def test_only_rules_whose_every_tagged_kind_matches_are_taken_most_specific_first(self):
        self.remember(self.host, "a-repo", "repo:kevinveenbirkenbach/*", "Repo rule.")
        self.remember(self.host, "b-area", "[area:tests]", "Area rule.")
        self.remember(self.host, "c-path", "path:skills/*/scripts/*.py, repo:kevinveenbirkenbach/skills", "Path rule.", "", "Second path line.")
        self.remember(self.host, "d-other-repo", "repo:infinito-nexus/core", "Other repo rule.")
        self.remember(self.host, "e-other-path", "path:roles/**", "Other path rule.")
        self.remember(self.host, "f-other-repo-same-area", "repo:infinito-nexus/core area:tests", "Mixed rule.")
        done = self.brief(self.host, READS_ENV)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.memory_part(done.stdout), [BRIEF.MEMORY_HEADER, "- Path rule.", "  Second path line.", "- Area rule.", "- Repo rule."])

    def test_an_untagged_or_unknown_tagged_memory_file_is_never_taken_and_the_report_lists_it(self):
        self.remember(self.host, "g-untagged", None, "Untagged rule.")
        self.remember(self.host, "h-unknown-kind", "topic:ci", "Unknown kind rule.")
        self.remember(self.host, "i-tagged", "repo:*", "Tagged rule.")
        (self.host / "memory" / "MEMORY.md").write_text("- [index](g-untagged.md)\n", encoding="utf-8")
        done = self.brief(self.host, READS_ENV)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.memory_part(done.stdout), [BRIEF.MEMORY_HEADER, "- Tagged rule."])
        report = self.run_brief(self.host, "--report", "--memory", str(self.host / "memory"))
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertEqual(report.stdout.splitlines(), [str(self.host / "memory" / name) for name in ("g-untagged.md", "h-unknown-kind.md")])


    def test_a_cloud_lane_gets_no_note_the_operator_did_not_release_and_a_local_one_does(self):
        self.remember(self.host, "a-released", "repo:*", "Released rule.")
        (self.host / "memory" / "b-by-hand.md").write_text("---\nname: b\nlevel: all\napplies: repo:*\n---\nBy hand.\n", encoding="utf-8")
        (self.host / "memory" / "a-released.md").write_text("---\nname: a\napplies: repo:*\n---\nChanged since.\n", encoding="utf-8")
        cloud = self.brief(self.host, READS_ENV)
        self.assertEqual(self.memory_part(cloud.stdout), [BRIEF.MEMORY_HEADER, "- Released rule."], cloud.stderr)
        local = self.run_brief(self.host, TASK, "--class", "judgement", "--harness", "claude-code", "--repo", REPO, "--commit", "fd7837f", "--files", *FILES, "--claims", "c", "--memory", str(self.host / "memory"), "--scratch", "/scratch", "--logs", "/logs")
        self.assertEqual(self.memory_part(local.stdout), [BRIEF.MEMORY_HEADER, "- Changed since."], local.stderr)

    def test_releases_that_cannot_be_read_are_said_and_no_leak(self):
        self.remember(self.host, "a-released", "repo:*", "Released rule.")
        (self.host / ".local" / "state" / "agents-council" / "memory-releases.json").write_text("{", encoding="utf-8")
        done = self.brief(self.host, READS_ENV)
        self.assertEqual((done.returncode, "Traceback" in done.stderr), (2, False), done.stderr)
        self.assertIn("released notes cannot be read", done.stderr)


class TestCaps(BriefCase):
    def test_the_memory_part_stays_within_its_line_cap_and_names_each_rule_left_out(self):
        for index in range(12):
            self.remember(self.host, f"rule-{index:02d}", "repo:*", *(f"Rule {index:02d} line {line}." for line in range(4)))
        self.remember(self.host, "zz-path", "path:tests/*.py", "Specific rule.")
        done = self.brief(self.host, READS_ENV)
        self.assertEqual(done.returncode, 0, done.stderr)
        part = self.memory_part(done.stdout)
        fit = (BRIEF.MEMORY_LINES - 2) // 4
        self.assertLessEqual(len(part), BRIEF.MEMORY_LINES)
        self.assertEqual(part[1], "- Specific rule.")
        self.assertEqual([line.split()[2] for line in part if line.startswith("- Rule ")], [f"{index:02d}" for index in range(fit)])
        self.assertEqual(re.findall(r"left out \S+/rule-(\d+)\.md", done.stderr), [f"{index:02d}" for index in range(fit, 12)])

    def test_rules_that_would_push_the_brief_over_its_byte_cap_are_left_out_and_the_brief_goes_out(self):
        for index in range(3):
            self.remember(self.host, f"long-{index}", "repo:*", f"Long rule {index} " + "word " * 500)
        done = self.brief(self.host, READS_ENV)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertLessEqual(len(done.stdout.encode("utf-8")), BRIEF.BRIEF_BYTES)
        self.assertEqual([line[:13] for line in done.stdout.splitlines() if line.startswith("- Long rule")], ["- Long rule 0"])
        self.assertEqual(re.findall(r"left out \S+/long-(\d)\.md", done.stderr), ["1", "2"])

    def test_a_brief_over_its_byte_cap_is_refused_with_its_size_and_one_at_the_cap_goes_out(self):
        small = self.brief(self.host, "c")
        self.assertEqual(small.returncode, 0, small.stderr)
        room = BRIEF.BRIEF_BYTES - len(small.stdout.encode("utf-8"))
        exact = self.brief(self.host, "c" * (1 + room))
        self.assertEqual(exact.returncode, 0, exact.stderr)
        self.assertEqual(len(exact.stdout.encode("utf-8")), BRIEF.BRIEF_BYTES)
        over = self.brief(self.host, "c" * (2 + room))
        self.assertEqual((over.returncode, over.stdout), (1, ""))
        self.assertIn(f"the brief holds {BRIEF.BRIEF_BYTES + 1} bytes, over the cap of {BRIEF.BRIEF_BYTES}", over.stderr)


class TestLeaks(BriefCase):
    def test_a_secret_in_a_claim_or_a_memory_rule_refuses_the_brief_by_kind_and_part_never_by_value(self):
        clean = self.brief(self.host, READS_ENV)
        self.assertEqual(clean.returncode, 0, clean.stderr)
        token = real_token()
        claim = self.brief(self.host, f"the request header carries {token}")
        self.assertEqual((claim.returncode, claim.stdout), (1, ""))
        self.assertIn("leaks.py finds token-prefix in the claims", claim.stderr)
        self.assertNotIn(token, claim.stderr)
        self.remember(self.host, "leaky", "area:tests", "The deploy key reads -----BEGIN OPENSSH " + "PRIVATE KEY-----")
        rule = self.brief(self.host, READS_ENV)
        self.assertEqual((rule.returncode, rule.stdout), (1, ""))
        self.assertIn("leaks.py finds private-key in memory leaky.md", rule.stderr)


class TestPlaces(BriefCase):
    def test_a_local_and_a_cloud_lane_get_the_same_brief_without_host_paths(self):
        cloud = self.place("cloud", "/srv/lanes/clone")
        for place in (self.host, cloud):
            self.remember(place, "c-path", "path:skills/**", "Path rule.")
        local, remote = self.brief(self.host, READS_ENV), self.brief(cloud, READS_ENV)
        self.assertEqual((local.returncode, remote.returncode), (0, 0), local.stderr + remote.stderr)
        self.assertEqual(local.stdout, remote.stdout)
        self.assertFalse([path for path in ("/home/operator/sidetree", "/srv/lanes/clone", str(self.base)) if path in local.stdout])
        lines = local.stdout.splitlines()
        self.assertEqual(lines[0], "task-class: judgement")
        self.assertEqual(lines[-len(HANDBACK.template()) :], HANDBACK.template())


class TestReportLines(BriefCase):
    def test_the_hub_reads_a_cloud_brief_and_the_lines_it_asks_for_and_a_local_lane_is_not_asked(self):
        self.rasci(self.host, "role", TASK, "Skills", "RA")
        cloud = self.brief(self.host, READS_ENV)
        self.assertEqual(cloud.returncode, 0, cloud.stderr)
        asked = [line for line in cloud.stdout.splitlines() if line.startswith(("Progress:", "Subagent:", "Needs-owner:"))]
        filled = "\n".join(asked)
        for hint, said in (("<done>/<all> <what", "2/5 <what"), ("<running|done|failed> <what", "running <what"), ("<no, or", "<which port, or")):
            self.assertIn(hint, filled)
            filled = filled.replace(hint, said)
        started = cloud_support.Round(self.base / "hub", "cloud-1")
        (started.folder / "brief-lane.txt").write_text(cloud.stdout, encoding="utf-8")
        answers = {"brief-lane": cloud_support.answer([cloud_support.commit(5, f"feat: part one\n\n{filled}\n")], {}, [])}
        started.repositories()
        done = subprocess.run([sys.executable, str(started.script), "--json", str(started.folder)], capture_output=True, text=True, env=started.env(answers, 0), check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        (lane,) = json.loads(done.stdout)["lanes"]
        self.assertEqual((lane["owner"], lane["repository"], lane["goal"], lane["state"]), ("Skills", REPO, "Lanes start from one brief", "needs you"))
        self.assertEqual((lane["step"]["done"], lane["step"]["total"], [one["state"] for one in lane["subagents"]]), (2, 5, ["running"]))
        self.assertTrue(lane["questions"][0]["text"].startswith("which port"), lane["questions"])
        local = self.brief(self.host, READS_ENV, "--scratch", str(self.base), "--logs", str(self.base))
        self.assertEqual(local.returncode, 0, local.stderr)
        self.assertNotIn("Progress:", local.stdout)


class TestUsage(BriefCase):
    def test_an_unknown_or_incomplete_task_a_branch_as_commit_and_a_path_outside_the_repository_are_usage_errors(self):
        self.rasci(self.host, "set", "work/bare", "--objective", "No key result yet", "--branch", "cloud/bare", "--base", "main")
        memory = str(self.host / "memory")
        cases = {
            "not in the kvb-org-rasci register": ("work/unknown", "fd7837f", FILES[0]),
            "lacks a key result": ("work/bare", "fd7837f", FILES[0]),
            "--commit takes the exact base commit": (TASK, "main", FILES[0]),
            "--files takes paths relative to the repository root": (TASK, "fd7837f", "/etc/hosts"),
        }
        for reason, (task, commit, path) in cases.items():
            with self.subTest(reason=reason):
                done = self.run_brief(self.host, task, "--class", "judgement", "--harness", "claude-code", "--repo", REPO, "--commit", commit, "--files", path, "--claims", "c", "--memory", memory)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn(reason, done.stderr)


class TestRoundRules(BriefCase):
    def test_a_cloud_brief_says_what_it_is_and_who_checked_it_in_the_words_the_round_reads(self):
        with unittest.mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            rules = loaded(SCRIPTS / "lanerules.py")
        asked = (TASK, "--class", "judgement", "--harness", "claude-code", "--repo", REPO, "--commit", "fd7837f", "--files", *FILES, "--claims", "c", "--memory", str(self.host / "memory"))
        for more, fits in ((("--work", "change", "--checked-by", "lea on opus"), True), ((), False)):
            with self.subTest(more=more):
                done = self.run_brief(self.host, *asked, *more)
                self.assertEqual(done.returncode, 0, done.stderr)
                faults = (rules.unfit(done.stdout, "claude-sonnet"), rules.misplaced(done.stdout, REPO, lambda _: False))
                self.assertEqual([not fault for fault in faults], [fits, fits], faults)


class TestRoundTrip(BriefCase):
    def test_a_brief_drives_a_stub_lane_whose_last_commit_hand_back_handback_py_reads(self):
        done = self.brief(self.host, READS_ENV)
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = done.stdout.splitlines()
        branch = re.search(r"^Branch (\S+) from", done.stdout, re.MULTILINE).group(1)
        answer = [re.sub(r"<[^>]*>$", "filled by the stub lane", line) for line in lines[lines.index(HANDBACK.HEADER) :]]
        lane = self.base / "lane"
        self.git(self.base, "init", "-q", "-b", "main", str(lane))
        self.git(lane, "commit", "-q", "--allow-empty", "-m", "base")
        self.git(lane, "switch", "-q", "-c", branch)
        self.git(lane, "commit", "-q", "--allow-empty", "-m", "\n".join(["feat: stub lane", "", *answer, "", "Co-Authored-By: Stub <stub@example.invalid>"]))
        read = subprocess.run([sys.executable, "-I", str(HANDBACK_PY), branch], capture_output=True, text=True, encoding="utf-8",
                              env={"PATH": os.environ["PATH"], **GIT_ENV}, cwd=lane, check=False)
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(read.stdout.splitlines(), answer)


if __name__ == "__main__":
    unittest.main()
