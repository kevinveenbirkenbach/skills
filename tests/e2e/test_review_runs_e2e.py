"""Exercise requirement 351 in a browser, wide and narrow, in both themes."""

from __future__ import annotations

import datetime
import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _review_runs_fake as fake
import harbour_kit
import hub_e2e_kit as base
import test_match_review_e2e as matched
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots
from hub_support import files_read

OUT = shots("hub-351-review-runs-shots")
SIZES = ((1280, 900), (390, 844))
THEMES = ("light", "dark")
WIDE = "document.documentElement.scrollWidth > innerWidth + 1"
STRIP = """(async () => {@HELPERS@@CARD@
  if (!(await pick("operator:operator/@ID@"))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const strip = card().querySelector(".review-strip");
  const inside = (node) => node.scrollWidth <= node.clientWidth + 1;
  return {wide: @WIDE@, strip: strip && {state: strip.dataset.runState, fits: inside(strip), text: text(strip), waits: all(".review-wait", strip).map(text),
    lenses: all("[data-lens]", strip).map((row) => [row.dataset.lens, row.dataset.state, text(row.querySelector(".review-state")), text(row.querySelector(".review-minutes")), Boolean(row.querySelector("svg use"))])}};
})()"""
GROUP = """(async () => {@HELPERS@
  const group = await until(() => document.querySelector('#main [data-group="reviews"]'), 8000);
  if (!group) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const jobs = document.querySelector("#main .queue-now");
  const cut = all("td, .pill", group).filter((node) => node.scrollWidth > node.clientWidth + 1).map(text);
  const says = all("#main .queue-kept").filter((node) => node.getClientRects().length);
  return {wide: @WIDE@, cut, kept: says.map((node) => [text(node), node.getBoundingClientRect().bottom <= group.getBoundingClientRect().top + 1]), above: group.getBoundingClientRect().bottom <= jobs.getBoundingClientRect().top + 1,
    rows: all("tbody tr", group).map((row) => Object.fromEntries(all("td", row).map((cell) => [cell.dataset.column, text(cell)])))};
})()"""

YARD = """(async () => {@HELPERS@@KIT@
  const seen = await until(() => spotOf("review:@ID@") && all('#main .harbour-spot[data-entity="agent:s-bob"]').length, 25000);
  if (!seen) {
    return {error: spots().map((node) => node.dataset.entity).join(" ")};
  }
  await quiet();
  zoomTo(Math.min(stage().clientWidth / @SPAN@, stage().clientHeight / 11), ...local(spotOf("@STATION@")));
  await rest();
  const search = document.querySelector('.harbour-tools input[type="search"][aria-label="Find and fly to"]');
  search.value = "@FIND@";
  search.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
  await rest();
  await quiet();
  const boxOf = (id) => {
    const box = spotOf(id).getBoundingClientRect();
    return {left: box.left, right: box.right, bottom: box.bottom};
  };
  return {wide: @WIDE@, station: boxOf("@STATION@"), agent: spotOf("agent:s-bob").getAttribute("aria-label"),
    crates: Object.fromEntries(spots().filter((node) => node.dataset.entity.startsWith("review:")).map((node) => [node.dataset.entity.slice(7), {label: node.getAttribute("aria-label"), inside: within(node), ...boxOf(node.dataset.entity)}]))};
})()"""


def probe(template: str, ident: str = "") -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@CARD@", matched.CARD).replace("@WIDE@", WIDE).replace("@ID@", ident)


def yard(ident: str, find: str, station: str, span: int) -> str:
    """Args:
        ident: the run whose crate must be there.
        find: what the Harbour's search flies to.
        station: the entity the crates are measured against.
        span: how many world units the picture is wide.
    """
    return probe(YARD, ident).replace("@KIT@", harbour_kit.KIT).replace("@FIND@", find).replace("@STATION@", station).replace("@SPAN@", str(span))


@needs_chromium
class TestReviewRuns(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        root = fake.install(self, time.time())
        rows = {f"operator/{name}": self.row("git push origin HEAD", root / fake.PLACES[name]) for name in fake.RUNS}
        self.write_council({"rasci.json": {**rows, "operator/plain": self.row("make test", root / fake.PLACES["running"])}, **{f"work/s-{name.lower()}/claim.json": self.claim(name) for name in ("Ann", "Bob")}})
        files_read(self)
        self.base = f"http://{self.host}/"

    def claim(self, name: str) -> dict:
        now = time.time()
        since = datetime.datetime.fromtimestamp(now - 600, datetime.UTC).isoformat(timespec="seconds")
        return {"office": f"work/s-{name.lower()}", "session": f"s-{name.lower()}", "runtime": "claude", "name": name, "since": since, "beat": now, "work": "review"}

    def row(self, command: str, folder: Path) -> dict:
        return {"title": command, "workdir": str(folder), "description": "send the change", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}

    def shown(self, name: str, page: str, script: str) -> list[dict]:
        """Args:
            name: names the pictures.
            page: the hash of the page.
            script: the probe.

        Returns:
            What the probe found per size and theme, after no error and no
            horizontal scrolling on any of them.
        """
        hub, results = self.httpd.hub, []
        for theme in THEMES:
            hub.settings.put({**hub.settings.get(), "theme": theme}, hub.settings.get())
            steps = [{"width": width, "height": height, "url": f"{self.base}?{name}-{width}-{theme}{page}", "probe": script, "shot": str(OUT / f"{name}-{width}-{theme}.png")} for width, height in SIZES]
            data = self.drive(steps, None)
            (OUT / f"{name}-{theme}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
            self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
            results += data["results"]
        for found in results:
            self.assertNotIn("error", found, found)
            self.assertFalse(found["wide"], found)
        return results

    def test_a_push_card_shows_the_run_that_reads_its_commits(self):
        for found in self.shown("card-running", "#tasks/match", probe(STRIP, "running")):
            self.assertEqual((found["strip"]["state"], found["strip"]["fits"], found["strip"]["waits"]), ("running", True, []), found)
            self.assertEqual([row[:2] for row in found["strip"]["lenses"]], [list(row[:2]) for row in fake.STATES["running"]], found)
            for _, state, word, minutes, drawn in found["strip"]["lenses"]:
                self.assertEqual((word, drawn), (state, True), found)
                self.assertEqual(minutes == "–", state == "waiting", found)
        for found in self.shown("card-waiting", "#tasks/match", probe(STRIP, "waiting")):
            self.assertEqual((found["strip"]["state"], found["strip"]["waits"]), ("waiting", [f"#2 in the queue · {fake.REASON}"]), found)
        for found in self.shown("card-stamped", "#tasks/match", probe(STRIP, "stamped")):
            self.assertEqual((found["strip"]["state"], found["strip"]["lenses"]), ("stamped", []), found)
            self.assertIn("clean", found["strip"]["text"], found)
        for found in self.shown("card-plain", "#tasks/match", probe(STRIP, "plain")):
            self.assertIsNone(found["strip"], found)

    def test_the_queue_tab_lists_the_reviews_above_the_other_jobs(self):
        for found in self.shown("queue", "#tasks/queue", probe(GROUP)):
            self.assertEqual((found["above"], found["cut"]), (True, []), found)
            self.assertEqual([(row["place"], row["agent"], row["files"], row["tier"], row["state"]) for row in found["rows"]], [("–", "Ann", "12", "medium", "running"), ("#2", "Bob", "12", "medium", "waiting")], found)
            self.assertEqual(found["rows"][1]["reason"], fake.REASON, found)

    def test_a_queue_that_gives_no_list_keeps_the_reviews_below_the_age_of_the_last_one(self):
        self.snapshot()
        self.httpd.hub.queue_order.script.with_name("rows.json").write_text("queue.py waits for its lock\n", encoding="utf-8")
        self.httpd.hub.queue_order.stale()
        for found in self.shown("queue-kept", "#tasks/queue", probe(GROUP)):
            ((says, over),) = found["kept"]
            self.assertRegex(says, r"^This list is of .*, 1 min ago: the queue gives no newer one\.")
            self.assertEqual((over, found["above"], found["cut"], [row["agent"] for row in found["rows"]]), (True, True, [], ["Ann", "Bob"]), found)

    def test_the_harbour_shows_the_crates_at_the_shed_and_the_sealed_one_at_its_pier(self):
        running, waiting, stamped = (fake.RUNS[name] for name in ("running", "waiting", "stamped"))
        for found in self.shown("harbour-shed", "#harbour", yard(waiting, "Inspection", "station:inspection-shed", 13)):
            shed, front, inside = found["station"], found["crates"][waiting], found["crates"][running]
            self.assertEqual(front["label"], f"Review #2 · Bob · {fake.REASON}", found)
            self.assertIn("quality running", inside["label"], found)
            for crate in (front, inside):
                self.assertTrue(crate["inside"] and shed["left"] < crate["left"] and crate["right"] < shed["right"], found)
            self.assertTrue(inside["bottom"] < shed["bottom"] < front["bottom"], found)
            self.assertEqual(found["agent"], "Bob · waits on review #2", found)
        for found in self.shown("harbour-pier", "#harbour", yard(stamped, "elsewhere", "repo:scan/outside/elsewhere", 21)):
            pier, sealed = found["station"], found["crates"][stamped]
            self.assertIn("sealed: clean", sealed["label"], found)
            self.assertTrue(pier["left"] < sealed["left"] and sealed["right"] < pier["right"], found)


if __name__ == "__main__":
    unittest.main()
