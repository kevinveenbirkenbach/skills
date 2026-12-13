from __future__ import annotations

import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

from kvb_org_queue.support import QUEUE, Commands
from review_support import (
    MEDIUM,
    SKILL,
    ReviewCase,
    change,
    git,
    queue_job_variable,
    review,
    script,
    starts,
)


class TestTarget(ReviewCase):
    def test_staged_changes_come_first(self):
        (self.repo / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
        git(self.repo, "add", "src/app.py")
        self.assertEqual(self.ok("target", "--repo", str(self.repo)).strip(), "staged")

    def test_an_open_pull_request_comes_before_the_branch(self):
        self.env["GH_PR"] = json.dumps({"number": 7, "state": "OPEN", "baseRefName": "master", "headRefOid": "x"})
        self.assertEqual(self.ok("target", "--repo", str(self.repo)).strip(), "pr 7")

    def test_commits_ahead_of_the_default_branch_name_the_branch(self):
        git(self.repo, "switch", "-c", "feature")
        change(self.repo, {"src/new.py": "X = 1\n"}, "feature work")
        self.assertEqual(self.ok("target", "--repo", str(self.repo)).strip(), "branch master")

    def test_unpushed_commits_on_the_default_branch_name_the_push_range(self):
        self.assertEqual(self.ok("target", "--repo", str(self.repo)).strip(), f"range {self.base}..HEAD")

    def test_nothing_detected_leaves_the_range_to_the_operator(self):
        git(self.repo, "push")
        self.assertEqual(self.ok("target", "--repo", str(self.repo)).strip(), "range")


def review_scope():
    return script("review_scope")


QUALITY_FINDING = {"rule": "clean.file-lines", "severity": "medium", "summary": "412 lines, the limit is 400", "path": "src/app.py", "line": 1}


class TestQualityMessages(unittest.TestCase):

    def test_a_quality_finding_shows_its_summary_as_the_message(self):
        found, problem = script("review_lenses").quality_findings({"findings": [QUALITY_FINDING]})
        self.assertEqual((problem, found[0]["message"], found[0]["rule"]), (None, "412 lines, the limit is 400", "clean.file-lines"))

    def test_a_message_field_still_wins_over_the_summary(self):
        found, _ = script("review_lenses").quality_findings({"findings": [{**QUALITY_FINDING, "message": "explicit"}]})
        self.assertEqual(found[0]["message"], "explicit")

    def test_negative_control_reading_only_message_leaves_the_summary_out(self):
        self.assertEqual(str(QUALITY_FINDING.get("message") or ""), "")


class TestPushBase(ReviewCase):
    def test_a_branch_pushed_by_refspec_starts_at_its_remote_branch_not_the_stale_local_default(self):
        git(self.repo, "switch", "-c", "feature")
        change(self.repo, {"src/one.py": "ONE = 1\n"}, "pushed work")
        git(self.repo, "push", "origin", "feature:feature")
        pushed = git(self.repo, "rev-parse", "HEAD").strip()
        change(self.repo, {"src/two.py": "TWO = 2\n"}, "unpushed work")
        self.assertEqual(review_scope().push_base(self.repo), pushed)

    def test_an_unpushed_branch_starts_at_the_remote_default_not_the_local_one(self):
        git(self.repo, "switch", "-c", "fresh")
        change(self.repo, {"src/three.py": "THREE = 3\n"}, "fresh work")
        self.assertEqual(review_scope().push_base(self.repo), self.base)

    def test_negative_control_the_local_default_alone_gives_the_stale_base(self):
        git(self.repo, "switch", "-c", "feature")
        change(self.repo, {"src/one.py": "ONE = 1\n"}, "pushed work")
        git(self.repo, "push", "origin", "feature:feature")
        pushed = git(self.repo, "rev-parse", "HEAD").strip()
        stale = git(self.repo, "merge-base", "master", "HEAD").strip()
        self.assertNotEqual(stale, pushed)
        self.assertNotEqual(stale, self.base)

    def moved_upstream(self) -> tuple[str, str]:
        git(self.repo, "switch", "-c", "feature")
        change(self.repo, {"src/one.py": "ONE = 1\n"}, "pushed work")
        git(self.repo, "push", "-u", "origin", "feature")
        pushed = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "switch", "-c", "peer")
        change(self.repo, {"src/peer.py": "PEER = 1\n"}, "a peer's push")
        git(self.repo, "push", "origin", "peer:feature")
        git(self.repo, "switch", "feature")
        git(self.repo, "fetch", "origin")
        change(self.repo, {"src/two.py": "TWO = 2\n"}, "unpushed work")
        return pushed, git(self.repo, "rev-parse", "origin/feature").strip()

    def test_an_upstream_others_pushed_to_meanwhile_starts_at_the_merge_base(self):
        pushed, moved = self.moved_upstream()
        self.assertNotEqual(moved, pushed)
        self.assertEqual(review_scope().push_base(self.repo), pushed)

    def test_a_first_push_without_remote_refs_reviews_the_whole_history_from_one_fixed_root(self):
        git(self.repo, "remote", "remove", "origin")
        scope = review_scope().resolve(self.repo, "range root..HEAD")
        self.assertEqual(scope.base, review_scope().push_base(self.repo))
        self.assertEqual(git(self.repo, "rev-parse", f"{scope.base}^{{tree}}").strip(), git(self.repo, "hash-object", "-t", "tree", os.devnull).strip())
        self.assertEqual(sorted(git(self.repo, "diff", "--name-only", scope.base, scope.head).split()), sorted(git(self.repo, "ls-files").split()))
        self.assertEqual(self.ok("target", "--repo", str(self.repo)).strip(), "range root..HEAD")

    def test_negative_control_without_root_the_local_default_reviews_nothing(self):
        git(self.repo, "remote", "remove", "origin")
        head = git(self.repo, "rev-parse", "HEAD").strip()
        self.assertEqual(git(self.repo, "merge-base", "master", "HEAD").strip(), head)

    def test_the_quality_lens_checks_a_root_range_whole_and_a_pushed_range_from_its_base(self):
        lenses = script("review_lenses")
        root = review_scope().resolve(self.repo, "range root..HEAD")
        self.assertEqual(lenses.quality_mode(self.repo, root), ["--all"])
        ranged = review_scope().resolve(self.repo, f"range {self.base}..HEAD")
        self.assertEqual(lenses.quality_mode(self.repo, ranged), ["--base", self.base])

    def test_negative_control_the_empty_root_shares_no_merge_base_with_head(self):
        root = review_scope().root_base(self.repo)
        done = subprocess.run(["git", "merge-base", root, "HEAD"], cwd=self.repo, capture_output=True, check=False)
        self.assertNotEqual(done.returncode, 0)

    def test_a_named_range_from_a_moved_upstream_reviews_only_the_branch_own_commits(self):
        pushed, moved = self.moved_upstream()
        scope = review_scope().named(self.repo, "range", f"{moved}..HEAD", f"range {moved}..HEAD")
        self.assertEqual(scope.base, pushed)
        changed = git(self.repo, "diff", "--name-only", scope.base, scope.head).split()
        self.assertEqual(changed, ["src/two.py"])


class TestLenses(ReviewCase):
    def test_the_standards_lens_names_every_standards_file_and_the_touched_role(self):
        self.reviewed([])
        out = self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout
        self.assertIn("standards: AGENTS.md, CONTRIBUTING.md, docs/contributing/style.md, roles/web-app-x/AGENTS.md", out)

    def test_every_script_lens_runs_or_is_listed_skipped_with_its_reason(self):
        report = json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target))
        self.assertEqual(report["quality"]["status"], "skipped")
        self.assertIn("quality is not installed", report["quality"]["reason"])
        self.assertEqual(report["performance"]["status"], "skipped")
        self.assertEqual({report[name]["status"] for name in ("security", "principles")}, {"ran"})
        out = self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout
        self.assertIn("skipped: quality: quality is not installed", out)
        self.assertIn("skipped: performance: no runnable code to measure", out)

    def test_each_of_the_seven_check_skills_runs_is_skipped_or_feeds_the_score_block(self):
        self.reviewed([])
        out = self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout
        for shown in ("security (kvb-check-security) ran", "principles (kvb-check-principles) ran", "performance (kvb-check-efficiency) skipped", "legal (kvb-check-legal) ran", "quality skipped", "standards ran"):
            self.assertIn(shown, out)
        self.assertIn("score block (step 5): kvb-check-break-risk, kvb-check-confidence, kvb-check-score", out)

    def test_without_harness_skills_the_verdict_says_harness_none_and_the_own_lenses_still_count(self):
        self.reviewed([])
        out = self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout
        self.assertIn("harness: none", out)
        self.assertIn("verdict: clean", out)

    def test_listed_harness_skills_are_lenses_the_verdict_waits_for(self):
        self.reviewed([])
        harness = ["--harness", "code-review", "--harness", "security-review"]
        pending = self.call("verdict", "--repo", str(self.repo), "--target", self.target, *harness)
        self.assertEqual(pending.returncode, 1)
        self.assertIn("unreviewed: harness:code-review", pending.stdout)
        for name in ("code-review", "security-review"):
            path = self.root / f"{name}.json"
            path.write_text("[]", encoding="utf-8")
            self.ok("record", "--repo", str(self.repo), "--target", self.target, "--lens", f"harness:{name}", "--findings", str(path), *harness)
        self.assertIn("harness: code-review, security-review", self.ok("verdict", "--repo", str(self.repo), "--target", self.target, *harness))


class TestQualityLens(ReviewCase):
    with_quality = True

    def db(self) -> str:
        return str(self.root / "home" / ".cache" / "quality" / "db")

    def test_quality_check_runs_with_the_base_of_a_range_and_staged_for_staged_changes(self):
        db = self.db()
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        quality = [entry for entry in starts(self.root) if entry[0] == "quality"]
        self.assertEqual(quality[-1][2], ["check", "--base", self.base, "--db", db, "--json"])
        (self.repo / "src" / "app.py").write_text("VALUE = 4\n", encoding="utf-8")
        git(self.repo, "add", "src/app.py")
        self.ok("run", "--repo", str(self.repo), "--target", "staged")
        quality = [entry for entry in starts(self.root) if entry[0] == "quality"]
        self.assertEqual(quality[-1][2], ["check", "--staged", "--db", db, "--json"])

    def test_a_scratch_xdg_cache_home_keeps_the_vulnerability_database_in_home(self):
        self.env = {**self.env, "XDG_CACHE_HOME": str(self.root / "scratch-cache")}
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        quality = [entry for entry in starts(self.root) if entry[0] == "quality"]
        self.assertEqual(quality[-1][2][3:5], ["--db", self.db()])


def holds(entries: list[list]) -> list[list[str]]:
    return [argv for name, _, argv in entries if name == "queue"]


def held_command(hold: list[str]) -> list[str]:
    return hold[hold.index("--") + 1:]


class TestDryRun(ReviewCase):
    with_quality = True

    def test_a_dry_run_prints_the_one_hold_and_every_lens_inline_and_starts_none(self):
        out = json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target, "--measure", "python3 -V", "--dry-run"))
        self.assertEqual(out["skipped"], {})
        self.assertEqual(set(out["jobs"]), {"quality", "security", "principles", "performance", "waivers"})
        lenses = script("review_lenses")
        queue = str((self.root / "skills" / "kvb-org-queue" / "scripts" / "queue.py").resolve())
        self.assertEqual(out["hold"][2:13], [queue, "hold", "--kind", "test/review", "--task", "work/review", "--max-gb", str(lenses.HOLD_MEMORY_GB),
                                             "--seed-gb", str(lenses.SEED_GB), "--"])
        self.assertNotIn("--need-gb", out["hold"])
        self.assertEqual([Path(word).name for word in held_command(out["hold"])[2:4]], ["review.py", "held-base"])
        for name, argv in out["jobs"].items():
            with self.subTest(lens=name):
                self.assertNotIn(queue, argv)
        self.assertEqual([entry for entry in starts(self.root) if entry[2] != ["--version"]], [])


class TestRunInsideHold(ReviewCase):
    def run_with(self, job: str | None):
        if job is not None:
            self.env[queue_job_variable()] = job
        return self.call("run", "--repo", str(self.repo), "--target", self.target)

    def test_a_run_inside_a_queue_hold_is_refused_before_any_lens_starts(self):
        done = self.run_with("test-42")
        self.assertEqual(done.returncode, 2)
        self.assertIn("refused inside queue job test-42", done.stderr)
        self.assertEqual(starts(self.root), [])

    def test_negative_control_outside_a_hold_the_run_starts_its_lenses(self):
        done = self.run_with(None)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotEqual(starts(self.root), [])

    def test_a_held_run_without_review_s_own_hold_is_refused_whatever_its_marker(self):
        lenses = script("review_lenses")
        self.env[queue_job_variable()] = "test-43"
        for marker in (None, "1", str(os.getpid()), "x"):
            with self.subTest(marker=marker):
                env = {**self.env, **({lenses.REVIEW_HOLD: marker} if marker is not None else {})}
                done = review(self.root, env, "held-base", "--repo", str(self.repo), "--target", self.target, "--task", "work/review")
                self.assertEqual(done.returncode, 2)
                self.assertIn("runs only inside the queue hold review.py run takes", done.stderr)
        self.assertEqual(starts(self.root), [])


class TestOneHold(ReviewCase):
    with_quality = True

    def test_a_run_takes_exactly_one_hold_and_runs_every_lens_inline_inside_it_quality_included(self):
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        entries = starts(self.root)
        [hold] = holds(entries)
        self.assertEqual(hold[hold.index("--kind") + 1], "test/review")
        self.assertEqual(Path(held_command(hold)[2]).name, "review.py")
        ran = [name for name, _, argv in entries if name != "queue" and argv != ["--version"]]
        self.assertEqual(set(ran), {"quality", "security", "principles"})
        self.assertLess(min(at for name, at, _ in entries if name == "queue"), min(at for name, at, argv in entries if name in ran and argv != ["--version"]))
        self.assertEqual({item["lens"]: item["status"] for item in self.plan()["lenses"] if item["script"] and item["lens"] != "performance"},
                         dict.fromkeys(("quality", "security", "principles", "waivers"), "cached"))

    def test_a_staged_and_a_ranged_run_hold_under_different_signatures(self):
        (self.repo / "src" / "app.py").write_text("VALUE = 4\n", encoding="utf-8")
        git(self.repo, "add", "src/app.py")
        staged = json.loads(self.ok("run", "--repo", str(self.repo), "--target", "staged", "--dry-run"))["hold"]
        ranged = json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target, "--dry-run"))["hold"]
        self.assertEqual([held_command(staged)[3], held_command(ranged)[3]], ["held-staged", "held-base"])

    def test_negative_control_an_unchanged_tree_takes_no_hold(self):
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        (self.root / "lens.log").unlink()
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(holds(starts(self.root)), [])


class TestMemory(ReviewCase):
    def test_lenses_run_one_at_a_time_inside_the_run_s_one_hold(self):
        self.env["REVIEW_FAKE"] = json.dumps({name: {"sleep": 1} for name in ("security", "principles")})
        self.ok("run", "--repo", str(self.repo), "--target", self.target, "--task", "work/review")
        started = {name: at for name, at, _ in starts(self.root) if name in ("security", "principles")}
        self.assertGreaterEqual(abs(started["security"] - started["principles"]), 1.0)
        self.assertEqual(len(holds(starts(self.root))), 1)

    def test_a_lens_that_ended_stays_recorded_when_the_run_dies_in_a_later_lens(self):
        self.env["REVIEW_FAKE"] = json.dumps({"security": {"sleep": 0}, "principles": {"sleep": 60}})
        script = self.root / "skills" / "kvb-code-review" / "scripts" / "review.py"
        argv = ["/usr/bin/python3", "-I", str(script), "run", "--repo", str(self.repo), "--target", self.target, "--tier", self.tier, "--task", "work/review"]
        with subprocess.Popen(argv, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True) as running:
            deadline = time.monotonic() + 60
            while "principles" not in [name for name, _, _ in starts(self.root)] and time.monotonic() < deadline:
                time.sleep(0.1)
            os.killpg(running.pid, signal.SIGKILL)
        self.assertNotEqual(self.lens("security")["status"], "run")
        self.assertEqual(self.lens("principles")["status"], "run")

    def test_a_due_lens_without_a_task_is_refused_before_any_lens_starts(self):
        done = review(self.root, self.env, "run", "--repo", str(self.repo), "--target", self.target, "--tier", self.tier)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("security, principles, waivers only run through queue.py hold: pass --task", done.stderr)
        self.assertEqual(starts(self.root), [])

    def test_an_unchanged_tree_starts_no_lens_and_answers_from_memory_within_five_seconds(self):
        self.reviewed([MEDIUM])
        self.judge([{"key": self.plan()["skeptics"][0]["key"], "role": "lens", "verdict": "confirmed", "evidence": "read"}])
        (self.root / "lens.log").unlink()
        began = time.monotonic()
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        out = self.ok("verdict", "--repo", str(self.repo), "--target", self.target)
        self.assertLess(time.monotonic() - began, 5.0)
        self.assertEqual(starts(self.root), [])
        self.assertEqual(self.plan()["skeptics"], [])
        self.assertIn("comment rule broken", out)

    def test_one_changed_file_reruns_the_file_lens_on_it_alone_and_every_diff_lens(self):
        self.reviewed([])
        change(self.repo, {"src/app.py": "VALUE = 5\nNAME = 'app'\n"}, "again")
        self.assertEqual(self.lens("standards")["missing"], ["src/app.py"])
        self.assertEqual(self.lens("security")["status"], "run")

    def test_a_changed_standards_file_reruns_the_standards_lens_on_every_file(self):
        self.reviewed([])
        change(self.repo, {"CONTRIBUTING.md": "# Contributing\n\nRead the docs twice.\n"}, "rules")
        self.assertEqual(sorted(self.lens("standards")["missing"]), ["CONTRIBUTING.md", "roles/web-app-x/tasks.yml", "src/app.py"])
        self.assertEqual(self.lens("legal")["missing"], ["CONTRIBUTING.md"])

    def test_a_skeptic_verdict_holds_for_the_same_finding_and_never_for_a_changed_flagged_line(self):
        self.reviewed([MEDIUM])
        self.judge([{"key": self.plan()["skeptics"][0]["key"], "role": "lens", "verdict": "confirmed", "evidence": "read"}])
        change(self.repo, {"docs/contributing/style.md": "# Style\n\n## Names\n\nNames say what a thing is, always.\n"}, "rules")
        self.record("standards", [MEDIUM])
        self.assertEqual(self.plan()["skeptics"], [])
        change(self.repo, {"src/app.py": "VALUE = 9\nNAME = 'app'\n"}, "line")
        self.record("standards", [MEDIUM])
        self.assertEqual([item["roles"] for item in self.plan()["skeptics"]], [["lens"]])

    def test_a_brief_holds_the_hunks_and_the_section_index_never_a_whole_standards_file(self):
        text = self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards")
        self.assertIn("+VALUE = 2", text)
        self.assertIn("AGENTS.md:1 # Agents", text)
        self.assertNotIn("The whole agents body sentence", text)
        self.assertNotIn("Read the docs.", text)


class LensModuleCase(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("review_lenses_timeout", SKILL / "scripts" / "review_lenses.py")
        self.mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(SKILL / "scripts"))
        self.addCleanup(sys.path.remove, str(SKILL / "scripts"))
        sys.modules[spec.name] = self.mod
        self.addCleanup(sys.modules.pop, spec.name)
        spec.loader.exec_module(self.mod)


class TestLensTimeout(LensModuleCase):
    def setUp(self):
        super().setUp()
        self.mod.LENS_SECONDS = 1
        self.mod.MEMORY_POLL_SECONDS = 0.1

    def run_lens(self, seconds: float) -> dict:
        lens = self.mod.Lens("security", "diff", True, False)
        return self.mod.run_one(Path.cwd(), (lens, [sys.executable, "-c", f"import time; time.sleep({seconds})"]))[1]

    def test_an_inline_lens_past_its_seconds_times_out(self):
        self.assertIn("timed out", self.run_lens(3).get("problem", ""))

    def test_negative_control_an_inline_lens_within_its_seconds_ends(self):
        self.assertEqual(self.run_lens(0).get("code"), 0)


class TestLensMemoryCap(LensModuleCase):
    SLEEP = "import time; time.sleep(30)"

    def setUp(self):
        super().setUp()
        self.mod.LENS_MEMORY_GB = 1
        self.mod.MEMORY_POLL_SECONDS = 0.2
        self.lens = self.mod.Lens("quality", "diff", True, False)

    def inflate(self) -> None:
        real, began = self.mod.processes, time.monotonic()
        self.mod.processes = lambda: {pid: (parent, 2 * self.mod.GB if time.monotonic() - began > 1 else used) for pid, (parent, used) in real().items()}

    def test_a_lens_tree_past_its_memory_cap_is_stopped_and_reported_capped(self):
        self.inflate()
        began = time.monotonic()
        result = self.mod.run_one(Path.cwd(), (self.lens, [sys.executable, "-c", self.SLEEP]))[1]
        self.assertLess(time.monotonic() - began, 10)
        self.assertIn("lens stopped at its memory cap of 1 GB", result.get("capped", ""))
        self.assertNotIn("code", result)

    def test_negative_control_a_lens_below_its_cap_runs_to_its_end(self):
        result = self.mod.run_one(Path.cwd(), (self.lens, [sys.executable, "-c", "import time; time.sleep(0.5)"]))[1]
        self.assertEqual(result.get("code"), 0)
        self.assertNotIn("capped", result)

    def test_the_hold_caps_the_tree_above_the_lens_cap(self):
        hold = self.mod.hold(["true"], "work/review")
        self.assertGreater(float(hold[hold.index("--max-gb") + 1]), self.mod.LENS_MEMORY_GB)

    def test_a_capped_lens_lets_the_next_lens_run_to_its_end(self):
        real = self.mod.processes

        def cmdline(pid: int) -> bytes:
            try:
                return (self.mod.PROC / str(pid) / "cmdline").read_bytes()
            except OSError:
                return b""

        self.mod.processes = lambda: {pid: (parent, 2 * self.mod.GB if b"sleep(30)" in cmdline(pid) else used) for pid, (parent, used) in real().items()}
        later = self.mod.Lens("security", "diff", True, False)
        jobs = [(self.lens, [sys.executable, "-c", self.SLEEP]), (later, [sys.executable, "-c", "import time; time.sleep(0.5)"])]
        results = dict(self.mod.run_all(Path.cwd(), jobs))
        self.assertIn("capped", results["quality"])
        self.assertEqual(results["security"].get("code"), 0)

    def test_the_tree_holds_the_root_and_its_descendants_only(self):
        table = {1: (0, 1), 10: (1, 1), 11: (10, 1), 12: (11, 1), 20: (1, 1), 30: (5, 1)}
        self.assertEqual(self.mod.tree(table, 10), [10, 11, 12])
        self.assertEqual(self.mod.tree(table, 99), [])


class TestHoldInterrupt(LensModuleCase):
    def test_an_interrupt_terminates_the_hold_and_waits_for_it_never_kills_it(self):
        calls = []

        class Hold:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def wait(self):
                calls.append("wait")
                if calls == ["wait"]:
                    raise KeyboardInterrupt
                return -signal.SIGTERM

            def terminate(self):
                calls.append("terminate")

            def kill(self):
                calls.append("kill")

        self.mod.subprocess = types.SimpleNamespace(Popen=Hold)
        with self.assertRaises(KeyboardInterrupt):
            self.mod.taken(["true"])
        self.assertEqual(calls, ["wait", "terminate", "wait"])


class TestHoldUnderTheQueue(Commands, LensModuleCase):
    def setUp(self):
        Commands.setUp(self)
        LensModuleCase.setUp(self)

    def test_the_queue_grants_the_one_hold_a_review_takes_and_runs_its_command(self):
        argv = self.mod.hold(["true"], "work/a")
        self.assertEqual(Path(argv[2]).resolve(), QUEUE.resolve())
        done = self.run_queue(argv[3], "--session", "s1", *argv[4:])
        self.assertEqual(done.returncode, 0, done.stderr)


class TestCappedLensStaysUnreviewed(unittest.TestCase):
    def found(self) -> dict:
        lenses = script("review_lenses")
        return {"lenses": [{"lens": lenses.Lens("quality", "diff", True, False), "key": "quality-key"}]}

    def test_a_capped_lens_gets_no_record_and_reports_capped(self):
        rows, report = script("review").recorded(self.found(), {}, {"quality": {"started": 1.0, "capped": "lens stopped at its memory cap of 16 GB with 17.0 GB resident"}})
        self.assertEqual(rows, [])
        self.assertEqual(report["quality"]["status"], "capped")
        self.assertIn("verdict stays pending", report["quality"]["reason"])

    def test_negative_control_a_lens_that_ended_is_recorded(self):
        rows, report = script("review").recorded(self.found(), {}, {"quality": {"started": 1.0, "code": 0, "stdout": '{"findings": []}', "stderr": ""}})
        self.assertEqual(rows, [("quality-key", {"findings": []}, None)])
        self.assertEqual(report["quality"]["status"], "ran")


class TestLensInputs(ReviewCase):
    def test_binary_and_oversized_files_are_left_out_of_the_file_lenses_and_listed(self):
        limit = script("review_scope").MAX_BYTES
        (self.repo / "model").mkdir()
        (self.repo / "model" / "beaver.blend").write_bytes(b"BLENDER\x00\x01\x02" * 8)
        (self.repo / "data").mkdir()
        (self.repo / "data" / "big.txt").write_text("a\n" * (limit // 2 + 1), encoding="utf-8")
        change(self.repo, {"src/two.py": "TWO = 2\n"}, "inputs")
        plan = self.plan()
        self.assertEqual(plan["left_out"]["model/beaver.blend"], "binary")
        self.assertIn(f"over {limit}", plan["left_out"]["data/big.txt"])
        standards = next(item for item in plan["lenses"] if item["lens"] == "standards")
        self.assertNotIn("model/beaver.blend", standards["missing"])
        self.assertNotIn("data/big.txt", standards["missing"])
        self.assertIn("src/two.py", standards["missing"])
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        principles = [argv for name, _, argv in starts(self.root) if name == "principles"][-1]
        self.assertIn("src/two.py", principles)
        self.assertNotIn("model/beaver.blend", principles)
        verdict = self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout
        self.assertIn("left out: model/beaver.blend: binary", verdict)

    def test_negative_control_without_such_files_nothing_is_left_out(self):
        self.assertEqual(self.plan()["left_out"], {})


class TestRunSize(ReviewCase):
    def test_a_target_over_the_file_limit_is_refused_before_any_lens_starts(self):
        limit = script("review_lenses").MAX_FILES
        change(self.repo, {f"src/many/m{index}.py": f"VALUE = {index}\n" for index in range(limit)}, "many")
        done = self.call("run", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(done.returncode, 2)
        self.assertIn(f"over {limit}", done.stderr)
        self.assertEqual(starts(self.root), [])
        self.assertEqual(self.plan()["files"], limit + 2)

    def test_negative_control_a_target_within_the_limit_runs(self):
        done = self.call("run", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotEqual(starts(self.root), [])


class TestSerialLenses(unittest.TestCase):
    MARK = "import sys, time; log = open(sys.argv[1], 'a'); log.write(f'start {sys.argv[2]}\\n'); log.flush(); time.sleep(0.3); log.write(f'end {sys.argv[2]}\\n')"

    def test_the_lenses_of_one_review_run_one_after_another_and_the_next_starts_only_after_the_first_is_read(self):
        lenses = script("review_lenses")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        log = Path(tmp.name) / "lens.log"
        jobs = [(lenses.Lens(name, "diff", True, False), [sys.executable, "-c", self.MARK, str(log), name]) for name in ("security", "quality", "principles")]
        runs = lenses.run_all(Path(tmp.name), jobs)
        first = next(runs)
        self.assertEqual((first[0], first[1]["code"]), ("security", 0))
        self.assertEqual(log.read_text(encoding="utf-8").split("\n")[:-1], ["start security", "end security"])
        self.assertEqual([name for name, _ in runs], ["quality", "principles"])
        self.assertEqual(log.read_text(encoding="utf-8").split("\n")[:-1], [f"{edge} {name}" for name in ("security", "quality", "principles") for edge in ("start", "end")])


if __name__ == "__main__":
    unittest.main()
