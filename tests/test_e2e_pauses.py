from __future__ import annotations

import unittest
from pathlib import Path

import _pause_rules

E2E = Path(__file__).resolve().parent / "e2e"
OLD_PAUSES = 65
ADVICE = """
Wait for the thing the next line looks at: need("what it is", () => ...) in a probe, "until": ["what it is", "expression"] in a step, rest() when the
page only has to be done, a deadline and a sentence in Python. dwell(ms, "why") and painted(frames, "why") are for a time that is itself what the test is about."""


def found(source: str) -> list[tuple[int, str]]:
    return [(pause.line, pause.words.split("(")[0].split(" with")[0]) for pause in _pause_rules.pauses(source)]


def probe(script: str) -> str:
    return f'PROBE = """(async () => {{@HELPERS@\n{script}\n}})()"""\n'


class TestPauseRules(unittest.TestCase):
    def test_a_pause_in_a_probe_is_found_at_its_line(self):
        self.assertEqual(found(probe("  button.click();\n  await sleep(300);\n  return text(row);")), [(3, "sleep")])

    def test_a_promise_over_a_timer_is_the_same_pause(self):
        self.assertEqual(found(probe("  await new Promise((done) => setTimeout(done, 300));")), [(2, "a Promise over setTimeout")])

    def test_a_loop_that_looks_for_something_may_pause_between_two_looks(self):
        for loop in ("while (!row()) {\n await sleep(50);\n}", "for (let left = 9; left > 0; left -= 1) {\n if (row()) {\n break;\n }\n await sleep(50);\n}",
                     "for (let left = 9; left > 0 && !row(); left -= 1) {\n await sleep(50);\n}", "while (Date.now() < end) {\n const one = row();\n if (one) {\n return one;\n }\n await sleep(50);\n}"):
            with self.subTest(loop=loop):
                self.assertEqual(found(probe(loop)), [])

    def test_a_loop_that_only_repeats_may_not(self):
        for loop in ("for (const button of buttons) {\n button.click();\n await sleep(50);\n}", "for (let left = 9; left > 0; left -= 1) {\n press();\n await sleep(50);\n}",
                     "while (Date.now() < end) {\n rows.map((one) => {\n return one.id;\n });\n await sleep(50);\n}"):
            with self.subTest(loop=loop):
                self.assertEqual([words for _, words in found(probe(loop))], ["sleep"])

    def test_dwell_wants_its_reason(self):
        self.assertEqual(found(probe('  await dwell(3000, "the undo window has to pass");\n  await dwell(3000, `the ${name} has to pass`);\n  await dwell(3000);\n  await dwell(3000, "");')), [(4, "dwell"), (5, "dwell")])

    def test_a_time_counted_in_frames_wants_its_reason_too(self):
        self.assertEqual(found(probe('  await painted(1);\n  await painted(6);\n  await painted(90, "the map stands still for a second");\n  await painted(90);')), [(5, "painted")])

    def test_words_and_patterns_of_the_page_are_no_pause(self):
        self.assertEqual(found(probe('  const line = "await sleep(300)";\n  // await sleep(300);\n  const match = /sleep(300)/.test(`sleep(3) ${line}`);')), [])
        self.assertEqual(found('def drive():\n    """It once was an await sleep(300)."""\n'), [])

    def test_a_pause_inside_a_template_literal_of_the_page_is_found(self):
        self.assertEqual(found(probe("  const shown = `${await sleep(300)}`;")), [(2, "sleep")])

    def test_a_step_that_waits_a_number_is_found(self):
        self.assertEqual(found('STEP = {"url": URL,\n        "wait": 1500, "probe": PROBE}\n'), [(2, "a step")])
        self.assertEqual(found('STEP = {"url": URL, "wait": 1500 if url else 0}\n'), [(1, "a step")])
        self.assertEqual(found('STEP = {"url": URL, "wait": SETTLE}\nOTHER = dict(url=URL, wait=1500)\nOTHER["wait"] = 700\n'), [(1, "a step"), (2, "a step"), (3, "a step")])
        self.assertEqual(found('STEP = {"url": URL, "wait": 0, "until": ["the deck", "deck()"]}\n'), [])

    def test_a_sleep_in_python_is_found_unless_a_loop_looks_between_two_of_them(self):
        self.assertEqual(found("import time\n\ndef check():\n    time.sleep(1.1)\n"), [(4, "time.sleep")])
        self.assertEqual(found("import time\n\ndef check():\n    while not ready():\n        time.sleep(0.05)\n"), [])
        self.assertEqual(found("import time\n\ndef check():\n    for _ in range(9):\n        if ready():\n            return\n        time.sleep(0.05)\n"), [])
        self.assertEqual(found("import time\n\ndef check():\n    for one in rows:\n        time.sleep(0.05)\n"), [(5, "time.sleep")])

    def test_the_pace_of_a_loop_of_the_code_under_test_is_no_pause(self):
        self.assertEqual(found("import time\n\nagent = Agent(tell=tell, sleep=lambda _seconds: time.sleep(0.2))\n"), [])
        self.assertEqual(found("import time\n\nagent = Agent(tell=lambda: time.sleep(0.2))\n"), [(3, "time.sleep")])


class TestBrowserTestsWaitForThings(unittest.TestCase):
    def test_no_browser_test_brings_a_fixed_pause(self):
        pauses = [f"{path.relative_to(E2E.parents[1])}:{pause.line}: {pause.words}: {pause.code[:120]}" for path in sorted(E2E.rglob("*.py")) for pause in _pause_rules.pauses(path.read_text(encoding="utf-8"))]
        self.assertLessEqual(len(pauses), OLD_PAUSES, "\n".join([f"{len(pauses)} fixed pauses, {OLD_PAUSES} are known:", *pauses, ADVICE]))


if __name__ == "__main__":
    unittest.main()
