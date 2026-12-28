from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import hub_e2e_rows as rows
from hub_e2e_browser import needs_chromium

OWNERS = """(async () => {@HELPERS@@ROWS@
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const named = (node) => text(node.querySelector(".agent-name") || node.querySelector(".row-who"));
  const waits = await waitingKeys();
  await rowView("grouped");
  const grouped = {};
  for (const who of await walked(footPager, () => all("#main [data-group]").map((node) => node.dataset.group))) {
    await rewound(footPager);
    const head = () => all("#main [data-group]").find((node) => node.dataset.group === who);
    for (let left = 60; left > 0 && !head(); left -= 1) {
      turnOf(footPager(), "Next page").click();
      await painted(1);
    }
    const [name, wait, own] = [named(head()), head().querySelector(":scope > .row-head > .row-wait"), []];
    head().click();
    await rest();
    (await walked(footPager, () => shownKeys())).forEach((key) => own.push(key));
    grouped[who] = {name, waits: wait ? Number(text(wait)) : 0, own: own.sort(), asks: own.filter((key) => waits.includes(key)).length};
  }
  await rowView("columns");
  const columns = {};
  const take = () => all("#main .rows-column").forEach((node) => {
    columns[node.dataset.who] = {name: named(node.querySelector(".rows-column-head")), count: Number(text(node.querySelector(".rows-column-head > .count")))};
  });
  await walked(footPager, () => take() || []);
  await rowView("timeline");
  const lanes = {};
  await walked(footPager, () => all("#main .rows-lane").map((node) => {
    lanes[node.dataset.who] = {name: named(node), count: all(".rows-mark", node).reduce((sum, mark) => sum + Number(mark.dataset.count), 0)};
    return node.dataset.who;
  }));
  return {grouped, columns, lanes, waits};
})()"""

NEWS = """(async () => {@HELPERS@
  await rowView("grouped");
  const head = await until(() => all("#main [data-group]").find((node) => node.dataset.group === "s8"), 12000);
  if (!head) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const counts = () => Object.fromEntries(all("#main [data-group]").map((node) => [node.dataset.group, Number(text(node.querySelector(":scope > .row-head > .count")))]));
  const of = (who) => all("#main [data-group]").find((node) => node.dataset.group === who);
  const first = counts();
  if (@OPEN@) {
    of("s8").click();
    await rest();
    of("s8").click();
    await rest();
    return {first, now: counts()};
  }
  await needWithin(40000, "the two news of the group s8", () => counts().s8 === 2);
  return {first, now: counts(), says: of("s8").querySelector(":scope > .row-head > .count").getAttribute("aria-label")};
})()"""


def kinds(group: dict, waits: list[str]) -> set[str]:
    """Returns the kinds of the group's own rows that wait for the operator."""
    return {key.split("/")[1].split(":")[0] for key in group["own"] if key in waits}


def radio(group: dict) -> list[str]:
    return [key for key in group["own"] if "/radio:" in key]


@needs_chromium
class TestRowsAgents(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        now = time.time()
        tasks = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        push = {"title": "make push", "workdir": "/repo", "status": "queued", "check": "manual", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {**tasks, "operator/tag": {**push, "title": "make tag", "roles": {"Docs": "A", "Operator": "R"}}, "operator/land": push}})
        result = self.tool("review_request", {**self.arguments("feat: whose", "", self.page("bundle.html", base.PAGE)), "agent": "Skills"})
        self.assertFalse(result["isError"], result)
        self.httpd.hub.names.observe([("s7", "Test", now - 900, "title"), ("s7", "Test Refactor", now - 500, "claim")], now)
        self.httpd.hub.names.observe([("s8", "Test", now - 400, "title")], now)
        told = [(-800, "Test", "one"), (-450, "Test Refactor", "two"), (-300, "Test", "three")]
        self.told = [{"ts": now + at, "from": name, "to": [], "text": words, "class": "newsletter", "v": 2} for at, name, words in told]
        self.write_council({"news.jsonl": self.jsonl(self.told)})

    def test_chromium_every_view_per_agent_groups_by_the_agent_and_shows_what_waits_under_the_one_that_asks(self):
        probe = OWNERS.replace("@HELPERS@", base.HELPERS).replace("@ROWS@", rows.ROWS_JS)
        data = self.drive([{"width": 1920, "height": 1080, "url": f"http://localhost:{self.port}/?agents#stream", "probe": probe, "shot": self.shot("1920-rows-agents")}], None)
        (base.OUT / "chromium-rows-agents.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [], data)
        (found,) = data["results"]
        self.assertNotIn("error", found, found)
        groups = found["grouped"]
        self.assertEqual((len(radio(groups["s7"])), len(radio(groups["s8"]))), (2, 1), found)
        self.assertEqual((groups["s7"]["name"], groups["s8"]["name"]), ("Test Refactor", "Test"), found)
        self.assertLessEqual({"review", "operator"}, kinds(groups["s1"], found["waits"]), found)
        docs = next(group for group in groups.values() if group["name"] == "Docs")
        self.assertIn("operator", kinds(docs, found["waits"]), found)
        self.assertEqual({who: group["waits"] for who, group in groups.items()}, {who: group["asks"] for who, group in groups.items()}, found)
        held = {who: {"name": group["name"], "count": len(group["own"])} for who, group in groups.items()}
        self.assertEqual((found["columns"], found["lanes"]), (held, held), found)

    def test_chromium_grouped_counts_what_came_since_a_group_was_opened_last_and_a_reload_keeps_it(self):
        def arrive() -> None:
            news = [{**self.told[-1], "ts": time.time(), "text": f"news {at}"} for at in range(2)]
            self.write_council({"news.jsonl": self.jsonl([*self.told, *news])})

        picture = self.shot("1920-rows-opened")
        rows.after_step(self, picture, arrive)
        step = {"width": 1920, "height": 1080}
        probe = NEWS.replace("@HELPERS@", base.HELPERS)
        data = self.drive([{**step, "url": f"http://localhost:{self.port}/?opened#stream", "probe": probe.replace("@OPEN@", "true"), "shot": picture},
                           {**step, "url": f"http://localhost:{self.port}/?again#stream", "probe": probe.replace("@OPEN@", "false"), "shot": self.shot("1920-rows-news")}], None)
        self.assertEqual(data["errors"], [], data)
        opened, again = data["results"]
        self.assertEqual((opened["first"]["s8"], opened["now"]["s8"]), (1, 0), data)
        self.assertEqual({who: count for who, count in opened["now"].items() if who != "s8"}, {who: count for who, count in opened["first"].items() if who != "s8"}, data)
        self.assertEqual((again["now"]["s8"], again["says"], again["now"]["s7"]), (2, "2 new of 3 entries", opened["first"]["s7"]), data)


if __name__ == "__main__":
    unittest.main()
