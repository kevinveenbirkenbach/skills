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
from hub_support import ASK

LONG = "\n".join(f"echo line {number}" for number in range(1, 201))
TWO_LINES = "echo ok # only a note\nrm -rf ./data"
SPOKEN = "status \u202edlrow\u202c\u200b ok"
COMMAND = "make tag-of-the-day"
AUDITS = 250
OPERATOR = "a word from the one who watches"
ACTOR = "Somebody with a name that runs on and on past every column"
FIRST = "#main .rows-box [data-stop]"
GROWN = """(async () => {@HELPERS@@ROWS@
  await streamShowsAll();
  await rest();
  const rowOf = () => document.querySelector('#main li.entry[data-ref="@LONG@"]');
  const line = await untilPaged(rowOf, 12000);
  if (!line) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const row = await wholeEntry(line);
  const list = row.closest(".rows-list");
  const frame = () => list.getBoundingClientRect();
  const before = {tall: row.hasAttribute("data-tall"), cut: row.getBoundingClientRect().bottom > frame().bottom + 1, rows: all("[data-row]", list).length};
  row.querySelector(".code-box .code-eye").click();
  const grown = await until(() => (rowOf() && rowOf().hasAttribute("data-tall") ? rowOf() : null), 5000);
  await rest();
  if (!grown) {
    const now = rowOf();
    return {error: `the opened box did not page anew: ${now ? `${Math.round(now.getBoundingClientRect().bottom)} > ${Math.round(frame().bottom)}` : "the entry left the page"}`};
  }
  const edge = grown.getBoundingClientRect();
  grown.scrollTop = grown.scrollHeight;
  await rest();
  const actions = all("button", grown.querySelector(".code-foot")).filter((node) => !node.classList.contains("code-eye"));
  const last = actions[actions.length - 1];
  const spot = last.getBoundingClientRect();
  const hit = document.elementFromPoint(spot.left + spot.width / 2, spot.top + spot.height / 2);
  return {before, rows: all("[data-row]", list).length, inside: edge.bottom <= frame().bottom + 1 && edge.top >= frame().top - 1, scrolls: grown.scrollHeight > grown.clientHeight + 1,
    actions: actions.map(name), reach: spot.top >= frame().top - 1 && spot.bottom <= frame().bottom + 1, hit: Boolean(hit) && last.contains(hit),
    page: document.scrollingElement.scrollHeight > innerHeight + 1, main: document.getElementById("main").scrollHeight > document.getElementById("main").clientHeight + 1, gap: boxEdges().gap};
})()"""
LINES = """(async () => {@HELPERS@@ROWS@
  await streamShowsAll();
  const line = await untilPaged(() => document.querySelector('#main li.entry[data-ref="@HIDDEN@"]'), 12000);
  if (!line) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const chip = line.querySelector(":scope > .row-head > .row-text > .cmd-chip");
  const command = {chip: Boolean(chip), shown: chip ? chip.textContent : "", tab: chip ? chip.getAttribute("tabindex") : null, lines: chip ? chip.getClientRects().length : 0};
  const spot = chip.getBoundingClientRect();
  const hit = document.elementFromPoint(spot.left + spot.width / 2, spot.top + spot.height / 2);
  hit.click();
  const whole = await until(() => document.querySelector('#main li.entry[data-ref="@HIDDEN@"] > .row-whole'), 5000);
  const highlight = document.getElementById("cmd-highlight");
  Object.assign(command, {hit: chip.contains(hit), opened: Boolean(whole), whole: whole ? text(whole.querySelector(".cmd-chip.approve")) : null, copy: whole ? all('.code-foot button[aria-label="Copy"]', whole).length : 0, box: Boolean(highlight) && !highlight.hidden});
  document.querySelector('#main li.entry[data-ref="@HIDDEN@"] > .row-head').click();
  const said = await untilPaged(() => all("#main li.entry.k-radio").find((node) => text(node).includes("status")), 12000);
  const strokes = all("#main .row-head .rank-stroke").map((stroke) => [stroke.getBoundingClientRect(), stroke.closest(".row-head").getBoundingClientRect(), stroke.closest(".avatar, .agent-avatar").getBoundingClientRect()]);
  const stroke = {count: strokes.length, inside: strokes.every(([mark, head]) => mark.height > 0 && mark.bottom <= head.bottom - 1), below: strokes.every(([mark, , face]) => mark.top >= face.bottom - 0.5)};
  const own = await untilPaged(() => all("#main li.entry.k-radio").find((node) => text(node).includes("@OPERATOR@")), 12000);
  const who = own ? own.querySelector(":scope > .row-head > .row-who > .agent-link") : null;
  const [face, word] = who ? [who.querySelector(".avatar").getBoundingClientRect(), who.querySelector(".agent-name").getBoundingClientRect()] : [];
  const parts = own ? own.getAttribute("aria-labelledby").split(" ").map((id) => text(document.getElementById(id))) : [];
  const operator = who ? {tag: who.tagName, gap: word.left - face.right, named: parts.filter((part) => part.includes("Operator")).length, rings: all('[role="img"]', who).length} : null;
  return {command, stroke, operator, radio: said ? text(said.querySelector(":scope > .row-head > .row-text")) : null};
})()"""
READING = """(async () => {@HELPERS@
  await rowView("split");
  const pane = () => document.querySelector("#main .row-pane");
  const line = await untilPaged(() => all("#main .rows-list li.entry.k-operator").find((node) => text(node).includes("@COMMAND@")), 12000);
  if (!line) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const key = line.dataset.row;
  line.querySelector(":scope > .row-head").click();
  await until(() => pane() && pane().dataset.row === key, 5000);
  const was = pane();
  was.querySelector('.code-foot button[aria-label="Copy"]').focus();
  window.e2eRead = {key, was, inside: was.contains(document.activeElement)};
  return {key};
})()"""
REDRAWN = """(async () => {@HELPERS@
  const pane = () => document.querySelector("#main .row-pane");
  const {key, was, inside} = window.e2eRead;
  const drawn = await until(() => pane() !== was && pane(), 40000);
  await rest();
  const now = document.activeElement;
  return {key, inside, drawn: Boolean(drawn), pane: pane().dataset.row, focused: now.dataset.row || now.tagName, picked: all('#main .rows-list [aria-selected="true"]').map((node) => node.dataset.row)};
})()"""
TABBED = """(async () => {@HELPERS@
  const now = document.activeElement;
  return {body: Boolean(now) && Boolean(now.closest(".rows-body")), where: now ? `${now.tagName}.${now.className}` : ""};
})()"""
SWITCHED = """(async () => {@HELPERS@
  await until(() => document.querySelector('#main .rows-box[data-view="cards"]'), 5000);
  await rest();
  const now = document.activeElement;
  return {view: document.querySelector("#main .rows-box").dataset.view, focused: now ? now.dataset.view || `${now.tagName}.${now.className}` : ""};
})()"""
OLDER = """(async () => {@HELPERS@
  const span = () => text(document.querySelector("#main .rows-foot .rows-span")) || "";
  const loaded = await until(() => span().endsWith("of 200"), 8000);
  await rest();
  const now = document.activeElement;
  return {loaded: Boolean(loaded), span: span(), focused: Boolean(now) && now.classList.contains("audit-more"), where: now ? `${now.tagName}.${now.className}` : ""};
})()"""
SEARCHED = """(async () => {@HELPERS@@ROWS@
  const at = () => text(document.querySelector("#main .rows-foot .leaf-pager-at")) || "";
  const span = () => text(document.querySelector("#main .rows-foot .rows-span")) || "";
  for (const page of [2, 3]) {
    turnOf(footPager(), "Next page").click();
    await until(() => at().startsWith(`${page}/`), 4000);
  }
  const turned = at();
  const search = document.querySelector('input[aria-label="Search the audit log"]');
  search.value = "item-1";
  search.dispatchEvent(new Event("input", {bubbles: true}));
  const found = await until(() => !span().endsWith("of 200") && span(), 8000);
  await rest();
  return {turned, found: Boolean(found), span: span(), at: at(), first: text(document.querySelector("#main li.audit-row .row-text"))};
})()"""
NAMED = """(async () => {@HELPERS@
  const edge = (node) => node.getBoundingClientRect();
  await rowView("lines");
  const row = await untilPaged(() => all("#main li.audit-row").find((node) => text(node).includes("item-long")), 12000);
  if (!row) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const head = row.querySelector(":scope > .row-head");
  const actor = head.querySelector(".row-who").firstElementChild;
  const line = {cut: actor.scrollWidth > actor.clientWidth, clear: edge(actor).right <= edge(head.querySelector(".row-kind")).left + 0.5, says: text(actor)};
  await rowView("timeline");
  const lane = await untilPaged(() => all("#main .rows-lane").find((node) => node.dataset.lane === "@ACTOR@"), 8000);
  if (!lane) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const who = lane.querySelector(".rows-lane-who").firstElementChild;
  return {line, lane: {cut: who.scrollWidth > who.clientWidth, clear: edge(who).right <= edge(lane.querySelector(".rows-track")).left + 0.5}};
})()"""
PICKED = """(async () => {@HELPERS@
  await streamShowsAll();
  await rest();
  await rowView("split");
  const pane = () => document.querySelector("#main .rows-pane");
  const line = await untilPaged(() => all("#main .rows-list li.entry.k-radio").find((node) => text(node).includes("status")), 12000);
  if (!line || !pane()) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const key = line.dataset.row;
  line.querySelector(":scope > .row-head").click();
  const shown = await until(() => all(".row-pane", pane()).find((node) => node.dataset.row === key), 5000);
  const picked = {shown: Boolean(shown), current: all('#main .rows-list [aria-selected="true"]').map((node) => node.dataset.row), focused: document.activeElement === line};
  window.e2eRead = {key, picked};
  return {key};
})()"""
LEFT = """(async () => {@HELPERS@
  const pane = () => document.querySelector("#main .rows-pane");
  const {key, picked} = window.e2eRead;
  const left = await until(() => !all("#main [data-row]").some((node) => node.dataset.row === key), 70000);
  await rest();
  const gone = {left: Boolean(left), entries: all(".row-pane", pane()).length, actions: all("button", pane()).length, says: text(pane()), current: all('#main .rows-list [aria-selected="true"]').length,
    listed: all("#main .rows-list li.entry").length, waiting: all("#main .rows-list li.entry.waiting").length};
  const next = document.querySelector("#main .rows-list li.entry");
  next.querySelector(":scope > .row-head").click();
  const again = await until(() => pane().querySelector(".row-pane"), 5000);
  return {key, picked, gone, again: again ? again.dataset.row : null, clicked: next.dataset.row};
})()"""


@needs_chromium
class TestRowsEntry(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        self.now = time.time()
        said = {"ts": self.now - 5, "from": "Stage", "to": [], "text": SPOKEN, "class": "newsletter", "v": 2}
        asked = {"ts": self.now - 4, "from": "Operator", "to": [], "text": OPERATOR, "class": "newsletter", "v": 2}
        self.write_council({"news.jsonl": self.jsonl([*rows.radio_rows(60, self.now, 30), said, asked])})
        self.long = f"ask:{self.create_ask({**ASK, 'command': LONG, 'timeout': 3600})}"
        self.hidden = f"ask:{self.create_ask({**ASK, 'command': TWO_LINES, 'timeout': 3600})}"

    def driven(self, label: str, steps: list[dict]) -> list[dict]:
        fill = {"@HELPERS@": base.HELPERS, "@ROWS@": rows.ROWS_JS, "@LONG@": self.long, "@HIDDEN@": self.hidden, "@OPERATOR@": OPERATOR}
        for at, step in enumerate(steps):
            for mark, value in fill.items():
                step["probe"] = step["probe"].replace(mark, value)
            step["shot"] = self.shot(f"{step['width']}-rows-{label}-{at}")
        data = self.drive(steps, None)
        (base.OUT / f"chromium-rows-{label}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [], data)
        for found in data["results"]:
            self.assertNotIn("error", found, found)
        return data["results"]

    def opened(self, name: str, label: str, width: int, height: int) -> dict:
        return {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{label}{rows.PAGES[name][0]}"}

    def test_chromium_an_entry_that_grows_is_paged_anew_and_scrolls_inside_itself_with_its_actions_in_reach(self):
        (found,) = self.driven("grown", [{**self.opened("stream", "grown", 1920, 1080), "probe": GROWN}])
        self.assertEqual((found["before"]["tall"], found["before"]["cut"]), (False, False), found)
        self.assertEqual((found["inside"], found["scrolls"], found["reach"], found["hit"]), (True, True, True, True), found)
        self.assertGreaterEqual(len(found["actions"]), 2, found)
        self.assertEqual((found["page"], found["main"]), (False, False), found)
        self.assertLessEqual(abs(found["gap"]), 16, found)
        self.assertLess(found["rows"], found["before"]["rows"], found)

    def test_chromium_the_line_of_a_command_is_one_chip_and_no_line_hides_a_character(self):
        (found,) = self.driven("lines", [{**self.opened("stream", "lines", 1366, 768), "probe": LINES}])
        command = found["command"]
        self.assertEqual((command["chip"], command["tab"], command["lines"]), (True, None, 1), found)
        self.assertEqual((command["hit"], command["opened"], command["whole"], command["copy"], command["box"]), (True, True, TWO_LINES, 1, False), found)
        self.assertIn("⏎", command["shown"], found)
        self.assertIn("rm -rf ./data", command["shown"], found)
        self.assertFalse(set(found["radio"]) & {"\u202e", "\u202c", "\u200b"}, found)
        self.assertIn("status", found["radio"], found)
        self.assertGreater(found["stroke"]["count"], 0, found)
        self.assertEqual((found["stroke"]["inside"], found["stroke"]["below"]), (True, True), found)

    def test_chromium_the_operator_keeps_the_room_between_face_and_name_and_is_named_once(self):
        (found,) = self.driven("operator", [{**self.opened("stream", "operator", 1366, 768), "probe": LINES}])
        operator = found["operator"]
        self.assertEqual((operator["tag"], operator["named"]), ("SPAN", 1), found)
        self.assertGreaterEqual(operator["gap"], 5, found)

    def test_chromium_a_list_is_one_tab_stop_and_the_switch_and_the_foot_keep_the_focus(self):
        cards = '#page-tools .row-switch [data-view="cards"]'
        tabbed, switched = self.driven("tabs", [
            {**self.opened("stream", "tabs", 1366, 768), "tabTo": FIRST, "keys": ["Tab"], "probe": TABBED},
            {"width": 1366, "height": 768, "url": None, "tabTo": cards, "keys": ["Enter"], "probe": SWITCHED}])
        self.assertFalse(tabbed["body"], tabbed)
        self.assertEqual((switched["view"], switched["focused"]), ("cards", "cards"), switched)
        audit = self.httpd.hub.audit
        for at in range(AUDITS):
            audit.append(rows.AUDIT_KINDS[at % 3], rows.AGENTS[at % len(rows.AGENTS)], f"item-{at}", {"n": at})
        older, searched = self.driven("foot", [
            {**self.opened("audit", "foot", 1366, 768), "tabTo": "#main .audit-more", "keys": ["Enter"], "probe": OLDER},
            {"width": 1366, "height": 768, "url": None, "probe": SEARCHED}])
        self.assertEqual((older["loaded"], older["focused"]), (True, True), older)
        self.assertTrue(searched["turned"].startswith("3/"), searched)
        self.assertTrue(searched["found"], searched)
        self.assertTrue(searched["at"].startswith("1/"), searched)
        self.assertIn("item-1", searched["first"], searched)

    def test_chromium_the_focus_in_the_content_comes_back_to_the_entry_when_it_is_drawn_anew(self):
        tasks = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        row = {"title": COMMAND, "workdir": "/repo", "status": "queued", "check": "manual", "description": "first words", "roles": {"Docs": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {**tasks, "operator/tag": row}})
        rows.after_step(self, self.shot("1366-rows-redrawn-0"), lambda: self.write_council({"rasci.json": {**tasks, "operator/tag": {**row, "description": "other words"}}}))
        _, found = self.driven("redrawn", [{**self.opened("stream", "redrawn", 1366, 768), "probe": READING.replace("@COMMAND@", COMMAND)}, {"width": 1366, "height": 768, "url": None, "probe": REDRAWN}])
        self.assertEqual((found["inside"], found["drawn"]), (True, True), found)
        self.assertEqual((found["pane"], found["focused"], found["picked"]), (found["key"], found["key"], [found["key"]]), found)

    def test_chromium_a_long_name_that_is_no_agent_is_cut_and_never_runs_over_what_stands_beside_it(self):
        self.httpd.hub.audit.append("rule.add", ACTOR, "item-long", {"n": 1})
        for width, height in ((1366, 768), (390, 844)):
            with self.subTest(width=width):
                (found,) = self.driven(f"named-{width}", [{**self.opened("audit", f"named-{width}", width, height), "probe": NAMED.replace("@ACTOR@", ACTOR)}])
                self.assertEqual((found["line"]["cut"], found["line"]["clear"]), (True, True), found)
                self.assertEqual((found["lane"]["cut"], found["lane"]["clear"]), (True, True), found)
                self.assertTrue(ACTOR.startswith(found["line"]["says"][:12]), found)

    def test_chromium_a_picked_entry_that_leaves_empties_the_content_and_no_other_takes_its_place(self):
        without = self.jsonl(rows.radio_rows(60, self.now, 30))
        rows.after_step(self, self.shot("1366-rows-left-0"), lambda: self.write_council({"news.jsonl": without}))
        _, found = self.driven("left", [{**self.opened("stream", "left", 1366, 768), "probe": PICKED}, {"width": 1366, "height": 768, "url": None, "probe": LEFT}])
        picked, gone = found["picked"], found["gone"]
        self.assertEqual((picked["shown"], picked["current"], picked["focused"]), (True, [found["key"]], True), found)
        self.assertGreater(gone["waiting"], 0, found)
        self.assertEqual((gone["left"], gone["entries"], gone["actions"], gone["current"]), (True, 0, 0, 0), found)
        self.assertIn("no longer listed", gone["says"], found)
        self.assertEqual(found["again"], found["clicked"], found)


if __name__ == "__main__":
    unittest.main()
