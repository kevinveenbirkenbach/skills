from __future__ import annotations

import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import test_estimate
import test_flow
import test_org_update
from radio_parts_support import news, reassembled, refusing, untrusted

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "orchestrator"))
from kvb_orchestrator import skill_scripts, tasking

EDGE = {"id": 1, "repo": "/r", "from": "iam", "to": "further"}
REQUESTED = untrusted.LIMIT // 16
UPDATED = untrusted.LIMIT // 15
CHANGED = untrusted.LIMIT // 20
LONG_FILES = [f"src/area{number:02d}/{'nested/' * (untrusted.LIMIT // 100)}module{number:02d}.py" for number in range(20)]


class TestEstimateParts(unittest.TestCase):
    setUp = test_estimate.TestEstimateRequest.setUp
    write = test_estimate.TestEstimateRequest.write
    run_script = test_estimate.TestEstimateRequest.run_script
    newsletters = test_estimate.TestEstimateRequest.newsletters

    def request(self, count: int) -> tuple[str, object]:
        tasks = [f"work/t{number:03d}" for number in range(count)]
        self.write({task: {"status": "queued", "roles": {"Docs": "R"}} for task in tasks})
        return f"{test_estimate.estimate.LEAD} {'; '.join(f'{task} (Docs R)' for task in tasks)}", self.run_script("request")

    def test_a_request_over_the_radio_limit_goes_out_as_numbered_newsletter_parts_holding_every_task_once_in_order(self):
        text, done = self.request(REQUESTED)
        self.assertEqual(done.returncode, 0, done.stderr)
        rows = self.newsletters()
        self.assertEqual({(cls, tuple(to)) for cls, to, _ in rows}, {("newsletter", ())})
        self.assertEqual(reassembled([sent for _, _, sent in rows]), text.split())

    def test_negative_control_a_short_request_goes_out_as_one_unnumbered_newsletter(self):
        text, done = self.request(1)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.newsletters(), [("newsletter", [], text)])

    def test_a_refused_part_ends_the_request_with_exit_2_and_the_radio_reason(self):
        refusal = refusing(self.root, "s9")
        _, done = self.request(REQUESTED)
        self.assertEqual((done.returncode, self.newsletters()), (2, []))
        self.assertIn(refusal, done.stderr)


class TestUpdateParts(unittest.TestCase):
    setUp = test_org_update.TestOrgUpdate.setUp
    _git = test_org_update.TestOrgUpdate._git
    _commit = test_org_update.TestOrgUpdate._commit
    _update = test_org_update.TestOrgUpdate._update
    _rows = test_org_update.TestOrgUpdate._rows
    _announced = test_org_update.TestOrgUpdate._announced

    def changed(self, count: int) -> str:
        self._update()
        names = [f"kvb-s{number:04d}" for number in range(count)]
        for name in names:
            target = self.repo / "skills" / name / "SKILL.md"
            target.parent.mkdir(parents=True)
            target.write_text(name, encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "feat: bulk")
        base, head = (self._git("rev-parse", rev).strip()[:7] for rev in ("HEAD~1", "HEAD"))
        listed = ", ".join(f"{name} (feat: bulk)" for name in names)
        return f"Skills updated {base}..{head}: {listed}. Re-read each changed SKILL.md before its next use."

    def test_a_newsletter_over_the_radio_limit_goes_out_in_numbered_parts_naming_every_skill_once_in_order(self):
        text = self.changed(UPDATED)
        sent = self._update()
        self.assertEqual(sent.returncode, 0, sent.stderr)
        rows = self._rows()
        self.assertEqual({(row["class"], row["from"], tuple(row["to"])) for row in rows}, {("newsletter", "One", ())})
        self.assertEqual(reassembled([row["text"] for row in rows]), text.split())
        self.assertEqual(self._announced(), self._git("rev-parse", "HEAD").strip())

    def test_negative_control_a_short_newsletter_goes_out_as_one_unnumbered_row(self):
        text = self.changed(1)
        sent = self._update()
        self.assertEqual(sent.returncode, 0, sent.stderr)
        self.assertEqual([row["text"] for row in self._rows()], [text])

    def test_a_refused_part_returns_1_with_the_radio_reason_and_leaves_head_unannounced(self):
        self.changed(UPDATED)
        before = self._announced()
        refusal = refusing(self.root, "One")
        sent = self._update()
        self.assertEqual((sent.returncode, self._rows(), self._announced()), (1, [], before))
        self.assertIn(refusal, sent.stderr)


class TestFlowParts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base / "council"
        self.root.mkdir()
        (base / "home").mkdir()
        env = mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.root), "HOME": str(base / "home")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        self.flow = test_flow.load_flow()
        self.host = self.flow.Host(jobs=list, workers=lambda _: ["Store Agent"], run=self.run_radio, pkgmgr="pkgmgr")

    def run_radio(self, argv: list[str]) -> tuple[int, str]:
        return self.flow.run_script(argv) if argv[1] == str(self.flow.RADIO) else (0, "")

    def conflict(self, files: list[str]) -> tuple[str, list[str]]:
        text = f"kvb-git-flow: merging iam -> further in /r conflicts in {', '.join(files)}; the merge was aborted, please merge iam and resolve."
        return text, self.flow.conflict_notices(EDGE, {"files": files}, Path("/w"), self.host)

    def test_a_conflict_call_over_the_radio_limit_goes_out_in_numbered_parts_naming_every_file_once_in_order(self):
        text, notices = self.conflict(LONG_FILES)
        self.assertEqual(notices, [])
        rows = news(self.root)
        self.assertEqual({(row["class"], row["from"], tuple(row["to"])) for row in rows}, {("call", self.flow.SENDER, ("Store Agent",))})
        self.assertEqual(reassembled([row["text"] for row in rows]), text.split())

    def test_negative_control_a_short_conflict_call_goes_out_as_one_unnumbered_row(self):
        text, notices = self.conflict(["shared.txt"])
        self.assertEqual(notices, [])
        self.assertEqual([row["text"] for row in news(self.root)], [text])

    def test_a_refused_part_ends_the_call_and_lands_in_the_notices_with_the_radio_reason(self):
        refusal = refusing(self.root, self.flow.SENDER)
        _, notices = self.conflict(LONG_FILES)
        self.assertEqual((notices, news(self.root)), ([f"call Store Agent: {refusal}"], []))


class Told(tasking.Tasking):
    def __init__(self, council: Path, home: Path) -> None:
        self.council = council
        self.scripts = skill_scripts.Scripts(skills=REPO_ROOT / "skills", council=council, home=home)
        self.logged: list[dict] = []
        self.log = types.SimpleNamespace(add=self.logged.append)


class TestTaskingParts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.council = base / "council"
        self.council.mkdir()
        (base / "home").mkdir()
        (self.council / "rasci.json").write_text(json.dumps({"work/a": {"status": "queued", "worker": "Stage"}}), encoding="utf-8")
        self.hub = Told(self.council, base / "home")

    def told(self, count: int) -> tuple[str, list[str]]:
        items = [{"id": "work/a", "argv": ["set", "work/a", "--prio", str(number)]} for number in range(count)]
        text = f"{tasking.TOLD}: {'; '.join(f'rasci.py set work/a --prio {number}' for number in range(count))}"
        return text, self.hub.tell_workers(items)

    def test_a_change_list_over_the_radio_limit_goes_out_in_numbered_parts_holding_every_change_once_in_order(self):
        text, told = self.told(CHANGED)
        self.assertEqual((told, self.hub.logged), (["Stage"], []))
        rows = news(self.council)
        self.assertEqual({(row["class"], row["from"], tuple(row["to"])) for row in rows}, {("post", "Operator", ("Stage",))})
        self.assertEqual(reassembled([row["text"] for row in rows]), text.split())

    def test_negative_control_a_short_change_list_goes_out_as_one_unnumbered_post(self):
        text, told = self.told(1)
        self.assertEqual(told, ["Stage"])
        self.assertEqual([row["text"] for row in news(self.council)], [text])

    def test_a_refused_part_tells_nobody_and_logs_the_radio_reason(self):
        refusal = refusing(self.council, "Operator")
        _, told = self.told(CHANGED)
        self.assertEqual((told, news(self.council)), ([], []))
        self.assertEqual([(row["kind"], row["ref"]["radio"]) for row in self.hub.logged], [("run", "Stage")])
        self.assertIn(refusal, self.hub.logged[0]["text"])


if __name__ == "__main__":
    unittest.main()
