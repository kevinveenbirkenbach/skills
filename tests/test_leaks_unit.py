from __future__ import annotations

import json
import random
import shutil
import string
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB, FakeScripts
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.leaks import (
    LEAKS_SCRIPT,
    NO_DETECTOR,
    NOT_NEEDED_LABEL,
    decision_refusal,
    detector,
    job_refusal,
    refused_field,
    report_fields,
)

LEAKS_JS = HUB / "templates" / "leaks.js"
secret_shaped = detector(FakeScripts.skills)
LEAK = {"id": "a1" * 8, "script": "rotate-gh.sh", "status": "open"}
PASSED = {"id": "b2" * 8, "task": "operator/rotate-gh", "command": "bash /opt/rotate-gh.sh --verify", "status": "done", "code": 0, "checked": True}
CARD = {"id": "c3" * 8, "question": f"Close leak {'a1' * 8} as not needed? It was a public example.", "status": "decided", "choice": NOT_NEEDED_LABEL, "message": "d4" * 8}
REPORT = {"name": "GitHub OAuth token of the gh CLI", "class": "general", "owner": "PKGMGR", "where": "transcript of session 44f0eff7-6082-4372-ad41-299df89b2c37", "when": "2026-12-07T08:35"}


def random_token(length: int) -> str:
    chosen = random.Random(276)
    return "".join(chosen.choice(string.ascii_letters + string.digits) for _ in range(length))


def shapes() -> dict[str, str]:
    """Returns:
        Per case a value shape the refusal must catch, each built at run time
        so no scanner reads a credential in this file.
    """
    body = "Z9" * 12
    return {
        "gho_ token": "gh" + "o_" + body,
        "ghp_ token": "gh" + "p_" + body,
        "github_pat_ token": "github" + "_pat_" + body,
        "sk- key": "s" + "k-" + body,
        "AWS key id": "AK" + "IA" + "Z" * 16,
        "private key header": "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
        "RSA key header": "-----BEGIN " + "RSA PRIVATE KEY-----",
        "JWT": "ey" + "J" + "x" * 10 + "." + "ey" + "J" + "y" * 10 + ".sig",
        "JWT glued to a name": "id_" + "ey" + "J" + "x" * 10 + "." + "ey" + "J" + "y" * 10 + ".sig",
        "URL login": "https://" + "bot:" + "pw" + "@example.org/repo",
        "high-entropy word": random_token(28),
    }


class TestSecretShapes(unittest.TestCase):
    def test_every_value_shape_is_refused_in_any_field_and_named_without_its_text(self):
        for case, value in shapes().items():
            for name in ("name", "where", "when", "owner", "script"):
                with self.subTest(case=case, field=name):
                    fields = {**REPORT, name: f"seen in {value} today"}
                    self.assertEqual(refused_field(fields, secret_shaped), name)
                    with self.assertRaises(ToolError) as caught:
                        report_fields(fields, secret_shaped)
                    self.assertTrue(str(caught.exception).startswith(f"{name} looks like a credential value"))
                    self.assertFalse(any(part in str(caught.exception) for part in (value, value[:8], value[-8:])))

    def test_a_gho_prefix_with_twenty_word_characters_is_refused(self):
        self.assertTrue(secret_shaped("gh" + "o_" + "a" * 20))
        self.assertFalse(secret_shaped("gh" + "o_ tokens of the gh CLI"))

    def test_negative_control_plain_names_paths_times_and_ids_pass(self):
        for text in (
            "/home/user/.local/state/agents-shared/credential-rotation-register-20261207.md",
            "GitHub OAuth token (gho_) of the gh CLI",
            "Credential-Rotation-Register-2026 in docs/requirements/276-leaked-credentials-tab.md",
            "KVB_ORCHESTRATOR_PORT_8080_Value",
            "web-app-WordPress-2026-12-07T08:35",
            "transcript of session 44f0eff7-6082-4372-ad41-299df89b2c37",
            "digest " + "ab12" * 16,
            "2026-11-04, 2026-11-19",
            "risk-assessment-framework-for-the-stage",
        ):
            with self.subTest(text=text):
                self.assertFalse(secret_shaped(text))
        self.assertEqual(report_fields({**REPORT, "script": "skills/kvb-check-leaks/rotate.sh"}, secret_shaped)["class"], "general")

    def test_a_class_outside_general_and_project_and_an_empty_field_are_refused(self):
        for fields, word in (({**REPORT, "class": "secret"}, "class must be one of general, project"), ({**REPORT, "where": "  "}, "where must be one non-empty line")):
            with self.subTest(word=word), self.assertRaises(ToolError) as caught:
                report_fields(fields, secret_shaped)
            self.assertTrue(str(caught.exception).startswith(word))

    def test_the_hub_checks_with_the_installed_skills_detector_and_refuses_every_report_without_one(self):
        self.assertTrue(secret_shaped.__module__.startswith("kvb_orchestrator_leaks_"))
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(ToolError) as caught:
                detector(Path(empty))
            self.assertEqual(str(caught.exception), NO_DETECTOR)
            stale = Path(empty) / LEAKS_SCRIPT
            stale.parent.mkdir(parents=True)
            stale.write_text("SHAPES = {}\n", encoding="utf-8")
            with self.assertRaises(ToolError):
                detector(Path(empty))


class TestRotatedRule(unittest.TestCase):
    def test_a_passed_job_that_ran_the_rotation_script_closes_the_row(self):
        self.assertEqual(job_refusal(PASSED, LEAK), "")

    def test_negative_control_a_failed_unchecked_foreign_or_missing_job_is_refused(self):
        for case, job, leak in (
            ("missing job", None, LEAK),
            ("exit 1", {**PASSED, "status": "failed", "code": 1}, LEAK),
            ("still running", {**PASSED, "status": "running", "code": None}, LEAK),
            ("verify check failed", {**PASSED, "checked": False}, LEAK),
            ("verify check unknown", {key: value for key, value in PASSED.items() if key != "checked"}, LEAK),
            ("another script", {**PASSED, "command": "bash /opt/rotate-gh.sh.bak"}, LEAK),
            ("a task change, no command", {**PASSED, "kind": "task"}, LEAK),
            ("no rotation script on the row", PASSED, {**LEAK, "script": ""}),
        ):
            with self.subTest(case):
                self.assertNotEqual(job_refusal(job, leak), "")

    def test_only_a_passkey_answered_not_needed_card_naming_the_row_closes_it(self):
        self.assertEqual(decision_refusal(CARD, LEAK), "")
        for case, card in (
            ("missing card", None),
            ("pending", {**CARD, "status": "pending"}),
            ("decided without a signed answer", {key: value for key, value in CARD.items() if key != "message"}),
            ("another answer", {**CARD, "choice": "Rotate it"}),
            ("another row", {**CARD, "question": "Close leak ffffffffffffffff as not needed?"}),
        ):
            with self.subTest(case):
                self.assertNotEqual(decision_refusal(card, LEAK), "")


ALARM_PROBE = """
const Leaks = require(process.argv[1]);
const row = (id, status, extra) => ({id, name: `n${id}`, class: "general", owner: "PKGMGR", where: "w", when: "t", script: "", status, job: null, decision: null, closed: null, ...extra});
const mixed = {leaks: {rows: [row("1", "rotated", {job: "j1"}), row("2", "open", {}), row("3", "not-needed", {decision: "d1"})]}};
const closed = {leaks: {rows: [row("1", "rotated", {job: "j1"})]}};
console.log(JSON.stringify({
  one: Leaks.alert(mixed), none: Leaks.alert(closed), empty: Leaks.alert({}),
  proofs: mixed.leaks.rows.map(Leaks.proof), order: Leaks.ordered(mixed.leaks.rows).map((found) => found.id),
  cells: Leaks.cells(mixed.leaks.rows[2]),
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestTabAlarm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", ALARM_PROBE, str(LEAKS_JS)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_one_open_leak_pulses_with_badge_one_and_none_open_is_neutral_without_a_badge(self):
        self.assertEqual(self.data["one"], {"pulse": True, "badge": "1"})
        self.assertEqual(self.data["none"], {"pulse": False, "badge": ""})
        self.assertEqual(self.data["empty"], {"pulse": False, "badge": ""})

    def test_a_closed_row_links_its_job_or_card_and_an_open_one_links_nothing(self):
        self.assertEqual(self.data["proofs"], [{"kind": "job", "id": "j1", "label": "job j1"}, None, {"kind": "decision", "id": "d1", "label": "card d1"}])
        self.assertEqual(self.data["order"], ["2", "1", "3"])
        self.assertEqual(self.data["cells"], ["n3", "general", "PKGMGR", "w", "t", "Not needed"])


if __name__ == "__main__":
    unittest.main()
