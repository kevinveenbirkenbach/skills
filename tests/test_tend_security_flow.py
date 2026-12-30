from __future__ import annotations

import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import review_support
from hub_support import REPO_ROOT
from kvb_orchestrator import choosing

SECURITY = REPO_ROOT / "skills" / "kvb-ci-tend-security" / "scripts" / "tend_security.py"
TRACK = REPO_ROOT / "skills" / "kvb-ci-observe" / "scripts" / "track.py"
VALUE = "ghp_fakeTokenValue1234567890abcdefABCD"
LINK = "https://github.com/o/r/security/secret-scanning/5"
FAKE_GH = f"""#!{sys.executable}
import json, sys
argv = sys.argv[1:]
if "--jq" in argv and argv[1].endswith("/secret-scanning/alerts/5"):
    print(json.dumps({{"type": "GitHub Personal Access Token", "url": "{LINK}"}}))
elif argv[:2] == ["issue", "list"]:
    print(json.dumps([{{"number": 9, "title": "alert stand-in"}}]))
else:
    print(json.dumps({{"secret": "{VALUE}"}}))
"""
GH_LOGGED = f"""#!{sys.executable}
import os, sys
with open(os.path.join(os.environ["HOME"], "gh.calls"), "a", encoding="utf-8") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
sys.exit(1)
"""
FAKE_PKGMGR = f"""#!{sys.executable}
import json, os, subprocess, sys
argv = sys.argv[1:]
branch, base, path = argv[2], argv[argv.index("--base") + 1], argv[argv.index("--path") + 1]
if subprocess.run(["git", "rev-parse", "--verify", "--quiet", "refs/heads/" + branch], capture_output=True).returncode == 0:
    origin, add = "existing", ["git", "worktree", "add", "--", path, branch]
else:
    origin, add = "new from " + base, ["git", "worktree", "add", "--no-track", "-b", branch, "--", path, base]
subprocess.run(add, check=True, capture_output=True)
failed = os.environ.get("HOOK_FAILS") == "1"
print(json.dumps({{"path": path, "branch": branch, "origin": origin, "slot": 1, "hook": "worktree-init failed (2)" if failed else "none", "flow": None,
                  "warnings": ["fetch failed: https://x-access-token:{VALUE}@github.com/o/r"]}}))
sys.exit(1 if failed else 0)
"""
EVIDENCE = "-lib@1.2:imported-by:app.py:1"
GIT_ENV = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org", "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org"}
SIDETREE = "fix/security/dependabot-3"


class TestSecurityFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        gh = self.base / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(0o755)
        self.council = self.base / "council"
        self.env = {"PATH": f"{self.base}:/usr/bin:/bin", "HOME": str(self.base), "AGENTS_COUNCIL_ROOT": str(self.council)}

    def script(self, path: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(path), *args], capture_output=True, text=True, env=self.env, check=False)

    def fingerprint(self) -> str:
        target = self.script(TRACK, "add", "issues", "o/r").stdout.strip()
        return self.script(TRACK, "poll", target).stdout.split("\t", 1)[0]

    def test_a_secret_alert_reaches_one_operator_call_without_its_value(self):
        done = self.script(SECURITY, "secret", "o/r", "5", "--fp", self.fingerprint())
        self.assertEqual(done.returncode, 0, done.stderr)
        rows = [json.loads(line) for line in (self.council / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        calls = [row for row in rows if row["class"] == "call" and row["to"] == ["Operator"]]
        self.assertEqual(len(calls), 1)
        self.assertIn("GitHub Personal Access Token", calls[0]["text"])
        self.assertIn(LINK, calls[0]["text"])
        self.assertNotIn(VALUE, json.dumps(rows) + done.stdout + done.stderr)

    def dismiss_card(self, fp: str, number: str, *extra: str) -> tuple[subprocess.CompletedProcess, dict]:
        done = self.script(SECURITY, "dismiss-card", "o/r", "code-scanning", number, "--fp", fp, "--reason", "false positive",
                           "--evidence", "input sanitized at app.py:12", "--dir", str(self.base), "--session", "s-sec",
                           "--title", "Dismiss this alert?", "--keep-label", "Keep open", "--dismiss-label", "Dismiss", "--recommend", "keep", *extra)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done, json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))

    def rows(self, register: dict, number: int) -> list[dict]:
        return [row for task, row in sorted(register.items()) if task.startswith(f"operator/dismiss-code-scanning-o/r-r/{number}-false-positive-")]

    def test_a_false_positive_reaches_its_decision_card_with_keeping_it_recommended(self):
        done, register = self.dismiss_card(self.fingerprint(), "4")
        (row,) = self.rows(register, 4)
        self.assertEqual([option["label"] for option in row["options"]], ["Keep open", "Dismiss"])
        self.assertEqual(row["recommended"], "Keep open")
        self.assertRegex(row["title"], r"\ADismiss this alert\? \(o/r code-scanning 4, false positive, [0-9a-f]{10}\)\Z")
        self.assertEqual(row["description"], "https://github.com/o/r/security/code-scanning/4 input sanitized at app.py:12")
        self.assertIn(row["options"][1]["description"], done.stdout)
        self.assertIn("dismissed_reason=false positive", row["options"][1]["description"])

    def test_two_alerts_asked_in_the_same_words_keep_two_cards(self):
        fp = self.fingerprint()
        self.dismiss_card(fp, "4")
        _, register = self.dismiss_card(fp, "6")
        self.assertEqual([len(self.rows(register, number)) for number in (4, 6)], [1, 1])

    def test_a_relabelled_card_of_another_session_is_a_card_of_its_own(self):
        fp = self.fingerprint()
        self.dismiss_card(fp, "4")
        done, register = self.dismiss_card(fp, "4", "--session", "s-next", "--keep-label", "Dismiss", "--dismiss-label", "Keep open")
        self.assertEqual(sorted(row["recommended"] for row in self.rows(register, 4)), ["Dismiss", "Keep open"], done.stdout)

    def test_only_the_signed_dismiss_answer_of_its_own_card_dismisses_an_alert(self):
        done, register = self.dismiss_card(self.fingerprint(), "4")
        [task] = [task for task in register if task.startswith("operator/dismiss-")]
        call = shlex.split(done.stdout.split("then run: ", 1)[1].splitlines()[0])
        self.env = review_support.session_home(self.base, self.env)
        (self.base / "gh").write_text(GH_LOGGED.replace("sys.exit(1)", "sys.exit(0)"), encoding="utf-8")
        log = self.base / "gh.calls"
        answers = {"m-yes": "Dismiss", "m-keep": "Keep open", "m-unspent": "Dismiss"}
        signed = {message: (choosing.row_answer_signed({"task": task}, "Skills", label)["text"], "Skills") for message, label in answers.items()}
        signed["m-other"] = (signed["m-yes"][0].replace("/4-", "/6-"), "Skills")

        def answered(message: str, asked: str, other: str) -> subprocess.CompletedProcess:
            words = [other if word == asked else word for word in call]
            return subprocess.run([*words[:words.index("--message")], "--message", message, "--agent", "Skills"], capture_output=True, text=True, env=self.env, check=False)

        alone = answered("m-yes", "4", "4")
        self.assertEqual((alone.returncode, "as an operator row" in alone.stderr), (1, True), alone.stderr)
        with review_support.session(self.base, signed) as spend:
            for message in ("m-yes", "m-keep", "m-other"):
                spend(message, signed[message][0])
            refused = [answered("m-keep", "4", "4"), answered("m-other", "4", "4"), answered("m-unspent", "4", "4"), answered("m-none", "4", "4"),
                       answered("m-yes", "4", "6"), answered("m-yes", "--reason=false positive", "--reason=won't fix")]
            self.assertEqual([run.returncode for run in refused], [1] * len(refused), refused)
            self.assertFalse(log.exists())
            run = answered("m-yes", "4", "4")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(log.read_text(encoding="utf-8").splitlines(), ["api -X PATCH repos/o/r/code-scanning/alerts/4 -f state=dismissed -f dismissed_reason=false positive"])

    def git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, env={**self.env, **GIT_ENV}, capture_output=True, text=True, check=True).stdout.strip()

    def clone(self) -> Path:
        clone = self.base / "clone"
        clone.mkdir()
        self.git(clone, "init", "-q", "-b", "main")
        (clone / "app.py").write_text("import lib\n", encoding="utf-8")
        self.git(clone, "add", "app.py")
        self.git(clone, "commit", "-q", "-m", "base")
        return clone

    def tools(self) -> None:
        for name, body in (("gh", GH_LOGGED), ("pkgmgr", FAKE_PKGMGR)):
            (self.base / name).write_text(body, encoding="utf-8")
            (self.base / name).chmod(0o755)

    def fix(self, fp: str, clone: Path, base: str, sidetree: Path) -> subprocess.CompletedProcess:
        return self.script(SECURITY, "fix", "o/r", "dependabot", "3", "--fp", fp, f"--evidence={EVIDENCE}", "--dir", str(clone), "--base", base, "--path", str(sidetree))

    def test_a_real_alert_reaches_its_registered_sidetree_and_its_ack_without_any_github_call(self):
        fp = self.fingerprint()
        self.tools()
        clone, sidetree = self.clone(), self.base / "sidetree"
        done = self.fix(fp, clone, "main", sidetree)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.git(sidetree, "branch", "--show-current"), self.git(sidetree, "rev-parse", "HEAD")), (SIDETREE, self.git(clone, "rev-parse", "main")))
        register = (self.council / "rasci.json").read_text(encoding="utf-8")
        row = json.loads(register)["tend/o/r/dependabot-3"]
        self.assertEqual((row["description"], row["branch"], row["base"], row["workdir"], row["status"]), (EVIDENCE, SIDETREE, "main", str(sidetree), "running"))
        self.assertEqual([result["met"] for result in row["key_results"]], [False])
        acks = (self.council / "track" / "acks.json").read_text(encoding="utf-8")
        self.assertIn(fp, json.loads(acks))
        self.assertFalse((self.base / "gh.calls").exists())
        self.assertNotIn(VALUE, done.stdout + done.stderr + register + acks)

    def test_a_rerun_on_the_existing_branch_keeps_the_base_the_branch_was_made_from(self):
        fp = self.fingerprint()
        self.tools()
        clone, sidetree = self.clone(), self.base / "sidetree"
        self.assertEqual(self.fix(fp, clone, "main", sidetree).returncode, 0)
        made = self.git(sidetree, "rev-parse", "HEAD")
        self.git(clone, "worktree", "remove", str(sidetree))
        self.git(clone, "commit", "-q", "--allow-empty", "-m", "later")
        self.git(clone, "branch", "release")
        done = self.fix(fp, clone, "release", sidetree)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git(sidetree, "rev-parse", "HEAD"), made)
        row = self.stored("rasci.json")["tend/o/r/dependabot-3"]
        self.assertEqual((row["base"], row["workdir"], [result["met"] for result in row["key_results"]]), ("main", str(sidetree), [False]))

    def test_a_failed_init_hook_registers_the_sidetree_blocked_with_an_open_hook_result_and_leaves_the_alert_unacked(self):
        fp = self.fingerprint()
        self.tools()
        clone, sidetree = self.clone(), self.base / "sidetree"
        self.env = {**self.env, "HOOK_FAILS": "1"}
        done = self.fix(fp, clone, "main", sidetree)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(self.git(sidetree, "branch", "--show-current"), SIDETREE)
        row = self.stored("rasci.json")["tend/o/r/dependabot-3"]
        self.assertEqual((row["workdir"], row["status"], [result["met"] for result in row["key_results"]]), (str(sidetree), "blocked", [False, False]))
        self.assertNotIn(fp, self.stored("track/acks.json"))
        self.assertNotIn(VALUE, done.stdout + done.stderr)

    def test_a_rerun_after_the_hook_was_repaired_marks_the_hook_result_met_sets_the_task_running_and_acks(self):
        fp = self.fingerprint()
        self.tools()
        clone, sidetree = self.clone(), self.base / "sidetree"
        repaired = self.env
        self.env = {**repaired, "HOOK_FAILS": "1"}
        self.assertEqual(self.fix(fp, clone, "main", sidetree).returncode, 1)
        self.git(clone, "worktree", "remove", str(sidetree))
        self.env = repaired
        done = self.fix(fp, clone, "main", sidetree)
        self.assertEqual(done.returncode, 0, done.stderr)
        row = self.stored("rasci.json")["tend/o/r/dependabot-3"]
        self.assertEqual((row["status"], [result["met"] for result in row["key_results"]]), ("running", [False, True]))
        self.assertIn(fp, self.stored("track/acks.json"))

    def test_a_refused_sidetree_leaves_the_alert_unacked(self):
        fp = self.fingerprint()
        clone, taken = self.clone(), self.base / "taken"
        taken.mkdir()
        (self.base / "pkgmgr").write_text(f"#!{sys.executable}\nimport sys\nprint('Refusing: ' + sys.argv[-2] + ' already exists', file=sys.stderr)\nsys.exit(2)\n", encoding="utf-8")
        (self.base / "pkgmgr").chmod(0o755)
        done = self.script(SECURITY, "fix", "o/r", "code-scanning", "4", "--fp", fp, "--evidence", "query built from input at app.py:1", "--dir", str(clone), "--base", "main", "--path", str(taken))
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertNotIn(fp, self.stored("track/acks.json"))
        self.assertNotIn("tend/o/r/code-scanning-4", self.stored("rasci.json"))

    def stored(self, name: str) -> dict:
        path = self.council / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


if __name__ == "__main__":
    unittest.main()
