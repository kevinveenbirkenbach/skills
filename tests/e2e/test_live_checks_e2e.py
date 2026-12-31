from __future__ import annotations

import json
import threading

import _probe_files
import hub_e2e_kit as base
from _live_checks_kit import Github
from hub_case import HubCase
from hub_support import runner
from test_undrawn_commit_e2e import needs_chromium

ROW = "operator/ship"
PULL = "octo-org/tools#7"
STEP_SECONDS = 0.3


class Changing(Github):
    """Args:
        openings: per opening of the card the checks GitHub has then, None
            while it does not answer; the last one stays.
    """

    def __init__(self, openings: list[tuple[int, int, int] | None]) -> None:
        super().__init__(0, 0, 0)
        self.openings = openings

    def __call__(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        self.skipped = ("skipped", "neutral")
        if "/pulls/" in argv[1]:
            now = self.openings[0]
            self.openings = self.openings[1:] or self.openings
            self.counts, self.failure = now or self.counts, "" if now else "gh: HTTP 502"
        return super().__call__(argv, stdin)


@needs_chromium
class TestLiveChecks(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.write_council({"rasci.json": {ROW: {"title": "gh pr merge 7 --repo octo-org/tools", "workdir": str(self.council), "description": "The version of today goes out.", "check": "manual", "status": "queued", "roles": {"Skills": "A", "Operator": "R"}}}})
        self.ended = threading.Event()
        self.addCleanup(self.ended.set)

    def run_reader(self, github: Github) -> None:
        one, steps, ended = runner.livechecks.Reader(), runner.runnercall.Steps(), self.ended
        address = runner.hub_api.base_url(self.port)

        def loop() -> None:
            while not ended.wait(STEP_SECONDS):
                steps.run("reading", lambda: one.step(address, github, steps))

        thread = threading.Thread(target=loop, daemon=True)
        self.addCleanup(thread.join)
        self.addCleanup(ended.set)
        thread.start()

    def test_chromium_shows_the_checks_of_each_opening_and_how_old_they_are_without_an_answer(self):
        base.OUT.mkdir(parents=True, exist_ok=True)
        openings = [(3, 1, 0), (3, 0, 1), None]
        self.run_reader(Changing(openings * len(base.WIDTHS)))
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?checks-{width}#tasks/match", "probe": _probe_files.filed("live_checks", ref=f"operator:{ROW}", pull=PULL),
                  "shot": str(base.OUT / f"chromium-{width}-live-checks.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [], json.dumps(data["errors"]))
        for found in data["results"]:
            with self.subTest(found=found):
                self.assertNotIn("error", found)
                self.assertEqual((found["first"]["counts"], found["second"]["counts"], found["kept"]), (["3 passed", "2 skipped", "1 running"], ["3 passed", "2 skipped", "1 failed"], ["3 passed", "2 skipped", "1 failed"]))
                self.assertRegex(found["first"]["time"], r"^read at \d")
                self.assertEqual(found["waiting"], "reading now …")
                self.assertRegex(found["third"], r"^GitHub gave no answer \(gh: HTTP 502\); numbers of \d.*just now$")
                self.assertEqual((found["link"], found["right"], found["wide"]), ("https://github.com/octo-org/tools/pull/7/checks", True, False))
