from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-context-menu-shots")))
GAP = 8
ORDER = ["recent", "object", "navigate", "view", "share", "danger"]
TITLES = {"recent": "Recent", "object": "Actions", "navigate": "Go to", "view": "View and filter", "share": "Share and copy", "danger": "Dangerous"}
TASK_LIST = ["Open task", "Pin to Home › Task work/feature", "Pin to Home › Tasks: list", "Copy task id"]
TASK_BOARD = ["Open task", "Pin to Home › Task work/feature", "Pin to Home › Tasks: kanban", "Copy task id"]
MENU = base.UNLABELLED + """
  const shownMenu = () => document.querySelector(".ctx-menu:not([hidden])");
  const labelOf = (node) => (node ? text(node.querySelector(".ctx-label")) : null);
  const key = (word, extra) => (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true, ...extra}));
  const bad = () => {
    const probe = document.createElement("span");
    probe.style.color = "var(--bad)";
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  };
  const menuState = () => {
    const menu = shownMenu();
    if (!menu) {
      return {open: false};
    }
    const box = menu.getBoundingClientRect();
    const rows = all(".ctx-item", menu);
    const danger = menu.querySelector('.ctx-group[data-group="danger"] .ctx-item');
    const help = rows.find((node) => labelOf(node) === "Keyboard shortcuts");
    return {
      open: true, role: menu.getAttribute("role"),
      groups: all(".ctx-group", menu).map((group) => [group.dataset.group, group.getAttribute("aria-label"), group.classList.contains("ctx-danger"), all(".ctx-item", group).map(labelOf)]),
      element: all('.ctx-item[data-scope="element"]', menu).map(labelOf), show: all('.ctx-item[data-scope="match-show"]', menu).map((node) => node.closest(".ctx-group").dataset.group),
      bare: rows.filter((node) => !node.querySelector(".ctx-icon, .ctx-check, [data-face], .face")).map(labelOf),
      red: danger ? getComputedStyle(danger).color === bad() : null, help: help && help.lastElementChild.matches("kbd.ctx-key") ? text(help.lastElementChild) : null,
      box: [box.left, box.top, box.right, box.bottom].map(Math.round), focused: labelOf(document.activeElement && document.activeElement.closest(".ctx-item")),
      wide: document.documentElement.scrollWidth > innerWidth + 1, unlabelled: unlabelled(menu),
    };
  };
  const rightClick = (node) => {
    const box = node.getBoundingClientRect();
    const at = {clientX: Math.round(box.left + box.width / 2), clientY: Math.round(box.top + box.height / 2)};
    const prevented = !node.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, ...at}));
    return {prevented, at: [at.clientX, at.clientY]};
  };
  const rowOf = () => document.querySelector('#main li.task-row[data-task="work/feature"]');
  const cardOf = () => document.querySelector('#main .kanban-card[data-task="work/feature"]');
"""
MOUSE = """(async () => {@HELPERS@@MENU@
  await screenShown(8000);
  const row = await until(rowOf, 10000);
  if (!row) {
    return {error: text(document.getElementById("main"))};
  }
  row.scrollIntoView({block: "center"});
  await sleep(300);
  const clicked = rightClick(row.querySelector("code.task-id"));
  await sleep(200);
  return {...clicked, ...menuState()};
})()"""
FILTER = """(async () => {@HELPERS@@MENU@
  const before = menuState().groups.length;
  for (const word of ["c", "o", "p"]) {
    key(word);
  }
  await sleep(100);
  const menu = shownMenu();
  const filtered = {rows: all(".ctx-item", menu).map(labelOf), line: text(menu.querySelector(".ctx-filter")), focused: labelOf(document.activeElement.closest(".ctx-item"))};
  for (const word of ["Backspace", "Backspace", "Backspace"]) {
    key(word);
  }
  await sleep(100);
  const restored = menuState().groups.length === before && !shownMenu().querySelector(".ctx-filter");
  key("Escape");
  await sleep(100);
  return {filtered, restored, closed: !shownMenu()};
})()"""
KEYED = """(async () => {@HELPERS@@MENU@
  await screenShown(8000);
  const card = await untilPaged(cardOf, 10000);
  if (!card) {
    return {error: text(document.getElementById("main"))};
  }
  card.scrollIntoView({block: "center"});
  await sleep(300);
  card.focus();
  const anchor = card.getBoundingClientRect();
  const prevented = !key("ContextMenu");
  await sleep(200);
  const opened = menuState();
  key("Enter");
  const sheet = await until(() => all('#sheet:not([hidden]) [role="dialog"]').find((node) => node.getAttribute("aria-label") === "work/feature"), 4000);
  await sleep(200);
  return {prevented, at: [Math.round(anchor.left), Math.round(anchor.bottom)], ...opened, ran: {closed: !shownMenu(), sheet: Boolean(sheet)}};
})()"""
RECENT = """(async () => {@HELPERS@@MENU@
  document.querySelector('#sheet:not([hidden]) .sheet-head button[aria-label="Close"]').click();
  await sleep(150);
  cardOf().focus();
  const prevented = !key("F10", {shiftKey: true});
  await sleep(150);
  const opened = menuState();
  key("Escape");
  await sleep(100);
  return {prevented, groups: opened.groups, focused: opened.focused, back: document.activeElement === cardOf()};
})()"""
MATCH = """(async () => {@HELPERS@@MENU@
  await screenShown(8000);
  const card = await until(() => document.querySelector("#main .match-stack [data-card] .match-title"), 10000);
  if (!card) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const clicked = rightClick(card);
  await sleep(200);
  const opened = menuState();
  key("Escape");
  return {...clicked, ...opened};
})()"""
AGENT = """(async () => {@HELPERS@@MENU@
  await screenShown(8000);
  const face = await until(() => document.querySelector('#main [data-face="s2"]'), 10000);
  if (!face) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const clicked = rightClick(face);
  await sleep(200);
  const opened = menuState();
  key("Escape");
  return {...clicked, ...opened};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@MENU@", MENU)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHubContextMenu(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def steps(self, browser: str) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        steps = []
        for width, height in base.WIDTHS:
            shot = str(OUT / f"{browser}-{width}-context")
            steps += [
                {"width": width, "height": height, "url": f"{local}?{width}-mouse#tasks/list", "wait": 1500, "probe": probe(MOUSE), "shot": f"{shot}-mouse.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(FILTER), "shot": None},
                {"width": width, "height": height, "url": f"{local}?{width}-keyed#tasks/board", "wait": 1500, "probe": probe(KEYED), "shot": f"{shot}-task-sheet.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(RECENT), "shot": None},
                {"width": width, "height": height, "url": f"{local}?{width}-match#tasks/match", "wait": 1500, "probe": probe(MATCH), "shot": f"{shot}-match.png"},
                {"width": width, "height": height, "url": f"{local}?{width}-agent#agents", "wait": 1500, "probe": probe(AGENT), "shot": f"{shot}-agent.png"},
            ]
        return steps

    def placed(self, menu: dict, at: list[int], size: tuple[int, int]) -> None:
        """Args:
            menu: the menuState of an open menu.
            at: the viewport point the menu was opened at.
            size: the viewport width and height.
        """
        left, top, right, bottom = menu["box"]
        width, height = size
        self.assertTrue(0 <= left and right <= width and 0 <= top and bottom <= height, menu["box"])
        if at[0] + right - left <= width - GAP:
            self.assertLessEqual(abs(left - at[0]), 1, (menu["box"], at))
        else:
            self.assertGreaterEqual(right, width - GAP - 1, (menu["box"], at))
        if at[1] + bottom - top <= height - GAP:
            self.assertLessEqual(abs(top - at[1]), 1, (menu["box"], at))
        else:
            self.assertTrue(bottom <= at[1] + 1 or top <= GAP + 1, (menu["box"], at))

    def grouped(self, menu: dict) -> None:
        """Args:
            menu: the menuState of an open menu, which must show the fixed groups in order, the dangerous one last and
                red, an icon on every plain row and no unlabelled control.
        """
        self.assertEqual((menu["open"], menu["role"], menu["unlabelled"], menu["wide"], menu["bare"]), (True, "menu", [], False, []), menu)
        ids = [group[0] for group in menu["groups"]]
        self.assertEqual(ids, [group for group in ORDER if group in ids], menu["groups"])
        self.assertEqual([group[1] for group in menu["groups"]], [TITLES[group] for group in ids], menu["groups"])
        self.assertEqual([group[2] for group in menu["groups"]], [group == "danger" for group in ids], menu["groups"])
        if "danger" in ids:
            self.assertEqual((ids[-1], menu["red"]), ("danger", True), menu)

    def check(self, data: dict) -> None:
        per = 6
        for index, (width, height) in enumerate(base.WIDTHS):
            mouse, filtered, keyed, recent, match, agent = data["results"][per * index : per * (index + 1)]
            with self.subTest(width=width):
                for result in (mouse, filtered, keyed, recent, match, agent):
                    self.assertNotIn("error", result, result)
                self.assertTrue(mouse["prevented"], mouse)
                self.grouped(mouse)
                self.assertEqual((mouse["element"], mouse["focused"], mouse["help"]), (TASK_LIST, "Open task", "?"), mouse)
                self.placed(mouse, mouse["at"], (width, height))
                self.assertEqual(filtered["filtered"], {"rows": ["Copy task id"], "line": "cop", "focused": "Copy task id"}, filtered)
                self.assertEqual((filtered["restored"], filtered["closed"]), (True, True), filtered)
                self.assertTrue(keyed["prevented"], keyed)
                self.grouped(keyed)
                self.assertEqual((keyed["element"], keyed["focused"]), (TASK_BOARD, "Open task"), keyed)
                self.placed(keyed, keyed["at"], (width, height))
                self.assertEqual(keyed["ran"], {"closed": True, "sheet": True})
                self.assertTrue(recent["prevented"], recent)
                self.assertEqual(recent["groups"][0], ["recent", "Recent", False, ["Open task"]], recent)
                self.assertEqual((recent["focused"], recent["back"]), ("Open task", True), recent)
                for opened in (match, agent):
                    self.assertTrue(opened["prevented"], opened)
                    self.grouped(opened)
                self.assertTrue(match["show"], match)
                self.assertEqual(set(match["show"]), {"view"}, match)
                self.assertLessEqual({"Copy name", "Priority"}, set(agent["element"]), agent)

    def run_browser(self, browser: str, driver: str, binary: str) -> None:
        data = self.drive(self.steps(browser), None, driver, binary)
        (OUT / f"{browser}-context-menu.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data)

    def test_chromium_right_click_on_a_task_a_match_card_and_an_agent_shows_the_grouped_menu_that_filters_and_remembers(self):
        self.run_browser("chromium", "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))

    def test_firefox_right_click_on_a_task_a_match_card_and_an_agent_shows_the_grouped_menu_that_filters_and_remembers(self):
        self.run_browser("firefox", "bidi.mjs", os.environ.get("FIREFOX", "firefox"))


if __name__ == "__main__":
    unittest.main()
