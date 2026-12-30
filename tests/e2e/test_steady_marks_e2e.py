from __future__ import annotations

import json
import sys
import time
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium

PROBES = HERE / "probes"
TRIGGER = "e2e-one-more"
NODE = "work/feature"
WITHIN_MS = 1000


def flow(name: str, given: dict[str, str]) -> str:
    """Args:
        name: a script of tests/e2e/probes.
        given: what it takes beside the kit's helpers.

    Returns:
        The expression that runs it in the page.
    """
    source = (PROBES / f"{name}.js").read_text(encoding="utf-8")
    return f"(async () => {{{base.HELPERS}return ({source})({{all, text}}, {json.dumps(given)});}})()"


@needs_chromium
class TestSteadyMarks(base.OrchestratorE2ECase):
    def job(self, task: str) -> str:
        now = time.time()
        fields = {"task": task, "command": "true", "directory": "/", "sha256": "", "status": "done", "proof": None, "head": "", "code": 0, "output": "", "created_ts": now, "started": now, "finished": now, "dismissed": True}
        return self.httpd.hub.jobs.add(fields)["id"]

    def seen(self, view: str, name: str, given: dict[str, str]) -> dict:
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{name}#{view}", "probe": flow(name, given), "shot": self.shot(name)}
        return self.drive([step], None)["results"][0]

    def test_a_row_opened_by_the_link_of_a_job_keeps_its_outline_past_the_mark_and_a_redraw(self):
        hub = self.httpd.hub
        job = self.job("work/one")
        hub.audit.append("e2e.job", "operator", json.dumps({"job": job}), {})
        original = hub.data_view

        def watched(query: dict[str, list[str]]) -> dict:
            if query.get("q") == [TRIGGER]:
                self.job("work/two")
            return original(query)

        with unittest.mock.patch.object(type(hub), "data_view", lambda _hub, query: watched(query)):
            found = self.seen("data", "job_link_outline", {"job": job, "trigger": TRIGGER})
        self.assertEqual({"past": True, "redrawn": True, "grew": 1, "outlines": 1}, found)

    def test_the_line_to_a_node_comes_within_a_second_once_the_graph_shows_again(self):
        found = self.seen("tasks/3d", "covered_node", {"node": NODE})
        self.assertFalse(found["covered"], found)
        self.assertLess(found["ms"], WITHIN_MS, found)


if __name__ == "__main__":
    unittest.main()
