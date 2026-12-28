from __future__ import annotations

import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "task-toolbar-shots")))
SCREENS = ("list", "rasci", "gantt", "burn", "board", "operator")
TASKS = SCREENS[:-1]
VIEW_PANE = ("task-filter", "cat:view")
STATUS_PANE = ("task-filter", "cat:status")
FILTER_CATS = ["status", "waits", "from", "agent", "expired", "kind", "repo", "bookmarks", "view"]
ACTIONS = ("task-actions",)
BAR_IN_MAIN = '#main [role="toolbar"][aria-label="Tasks"]'
BAR_IN_DOCK = '#page-tools [role="toolbar"][aria-label="Tasks"]'
CHOICES = ("task-actions", "choice-request")
NARROW_HIDDEN = {"Task count"}


class Control(NamedTuple):
    """Args:
        control: the control's name.
        today: where the two-row toolbar held it.
        place: where the one-row toolbar holds it.
        screens: the Tasks screens that show it.
        path: the menus to open, one click each, before it shows.
        selector: finds it in the page.
        condition: "" when it always shows, "points" when it shows under
            Story points only, "optional" when only some state shows it.
    """

    control: str
    today: str
    place: str
    screens: tuple[str, ...]
    path: tuple[str, ...]
    selector: str
    condition: str = ""


VIEWS = ["List", "Board", "RASCI", "Gantt", "Burndown and burnup", "Dependency graph", "Repo × status", "3D"]
FLYOUT = ("flyout:tasks",)
CHANNELS = {"post": "Post", "call": "Call", "newsletter": "Newsletter", "broadcast": "Broadcast", "pan-pan": "Pan-Pan", "security": "Sécurité", "mayday": "Mayday"}
STATUS_TABS = {"open": "Open", "work": "Open work", "waits": "Waits on you", "ended": "Ended", "running": "Running", "waiting": "Waiting", "held": "Held", "failed": "Failed"}
INVENTORY = (
    *(Control(f"View switcher: {view}", "row 1", "Tasks tab flyout", SCREENS, FLYOUT, f'#flyout-tasks button[data-sub-view][aria-label="{view}"]') for view in VIEWS),
    Control("Filter search", "row 1", "toolbar row", TASKS, (), '#page-tools .task-bar input[aria-label="Filter tasks"]'),
    Control("Search mic", "row 1", "toolbar row, inside the search frame", TASKS, (), "#page-tools .task-bar .mic-line > button.mic"),
    Control("Task count", "row 1", "toolbar row, last", SCREENS, (), "#page-tools .task-bar > .task-count"),
    Control("Estimation: No estimate (info button)", "row 1", "Filter > This view", TASKS, VIEW_PANE, '#task-filter [aria-label="Estimation"] button[data-estimation="none"]'),
    Control("Estimation: Story points (diamond button)", "row 1", "Filter > This view", TASKS, VIEW_PANE, '#task-filter [aria-label="Estimation"] button[data-estimation="points"]'),
    Control("Request estimates", "row 1, under Story points", "Actions > Plan", TASKS, ACTIONS, "#request-estimates", "points"),
    Control("Sort", "row 1, list", "Filter > This view", ("list",), VIEW_PANE, '#task-filter select[aria-label="Sort"]'),
    Control("Sort direction", "row 1, list", "Filter > This view", ("list",), VIEW_PANE, "#task-filter button[data-direction]"),
    Control("Business value of the selection", "row 1, list", "Actions > Plan", ("list",), ACTIONS, '#task-actions select[aria-label="Business value of the selection"]'),
    Control("Set business value", "row 1, list", "Actions > Plan", ("list",), ACTIONS, "#bulk-value"),
    Control("Forecast", "row 1, gantt", "Filter > This view", ("gantt",), VIEW_PANE, '#task-filter select[aria-label="Forecast"]'),
    Control("Scope", "row 1, burn", "Filter > This view", ("burn",), VIEW_PANE, '#task-filter select[aria-label="Scope"]'),
    Control("Trend", "row 1, burn", "Filter > This view", ("burn",), VIEW_PANE, '#task-filter select[aria-label="Trend"]'),
    Control("Request choices", "row 1", "Actions > Request choices", SCREENS, ACTIONS, "#choice-request > summary"),
    Control("Request choices: agents", "row 1, Request choices", "Actions > Request choices", SCREENS, CHOICES, "#choice-request .choice-agents"),
    *(Control(f"Request choices: {label}", "row 1, Request choices", "Actions > Request choices", SCREENS, CHOICES, f'#choice-request button[data-channel="{channel}"]') for channel, label in CHANNELS.items()),
    Control("Apply staged moves (green done counter)", "row 2, board", "Actions > Board", ("board",), ACTIONS, "#kanban-apply"),
    Control("Discard staged moves (cancel)", "row 2, board", "Actions > Board", ("board",), ACTIONS, "#kanban-discard"),
    Control("Older Done (hidden counter)", "row 2, board", "Filter > This view", ("board",), VIEW_PANE, "#kanban-old"),
    Control("Running", "row 2, board", "Filter > This view", ("board",), VIEW_PANE, "#kanban-running"),
    Control("Stale filter", "new", "Filter > This view", ("board",), VIEW_PANE, "#kanban-stale-only"),
    Control("Stale count (hourglass counter)", "row 2, board", "toolbar row, compact chip while a card is stale", ("board",), (), "#page-tools .task-bar #kanban-stale"),
    Control("Prune stale", "row 2, board", "Actions > Board", ("board",), ACTIONS, "#kanban-prune-open"),
    Control("Prune countdown", "row 2, board, while a signed prune waits", "toolbar row chip, and the readout inside Prune stale", ("board",), (), "#page-tools .task-bar #kanban-prune", "optional"),
    Control("Queue line", "row 2, board", "Filter > This view", ("board",), VIEW_PANE, '#task-filter .legend-chip[data-path="kanban.hidden"][data-chip="line"]'),
    Control("Queue jobs", "row 2, board", "Filter > This view", ("board",), VIEW_PANE, '#task-filter .legend-chip[data-path="kanban.hidden"][data-chip="jobs"]'),
    Control("Queue order only", "row 2, board, while queue.py lists no JSON", "Filter > This view", ("board",), VIEW_PANE, "#kanban-queue-order", "optional"),
    *(Control(f"Status: {label}", "status tabs", "Filter > Status, Tasks and Queue jobs checkboxes with counts", SCREENS, STATUS_PANE, f'#task-filter [aria-label="Task filters"] [data-filter="{tab}"] input[type="checkbox"]') for tab, label in STATUS_TABS.items()),
    Control("Filter chip reset", "new", "toolbar row, next to Filter", ("operator",), (), "#page-tools .task-bar #task-filter-chip button.x"),
    Control("Undo", "undo toast", "Actions > Undo, one entry per running undo window", SCREENS, ACTIONS, "#task-actions .task-undo"),
)
CLOSE = """
  const closeAll = async () => {
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
    all(".tab-group[data-flyout]").forEach((group) => group.dispatchEvent(new PointerEvent("pointerleave", {pointerType: "mouse"})));
    all("#page-tools details[open], #dock-filter details[open]").forEach((menu) => {
      menu.open = false;
    });
    await rest();
  };
"""
REACH = """(async () => {@HELPERS@@CLOSE@
  const entries = @ENTRIES@;
  const ready = () => document.getElementById("task-actions") && document.querySelector("#main .tasks-body > *, #main .inbox-list");
  if (!(await screenShown(8000)) || !(await until(ready, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await ViewStore.set("filter.query", "");
  await rest();
  const estimate = async (mode) => {
    await openTaskMenu("task-filter", "view");
    await rest();
    const button = () => document.querySelector(`#task-filter [aria-label="Estimation"] button[data-estimation="${mode}"]`);
    if (button().getAttribute("aria-pressed") !== "true") {
      button().click();
      await until(() => button().getAttribute("aria-pressed") === "true", 8000);
    }
    await closeAll();
  };
  const reach = async ([control, , , , path, selector, condition]) => {
    await closeAll();
    let clicks = 0;
    for (const id of path) {
      if (id.startsWith("flyout:")) {
        const group = document.querySelector(`.tab-group[data-flyout="${id.slice(7)}"]`);
        if (!group) {
          return [control, [clicks, `no flyout ${id}`]];
        }
        group.dispatchEvent(new PointerEvent("pointerenter", {pointerType: "mouse"}));
        clicks += 1;
        await until(() => !group.querySelector(".tab-flyout").hidden, 2000);
        continue;
      }
      if (id.startsWith("cat:")) {
        const tab = document.querySelector(`#task-filter .funnel-cat[data-cat="${id.slice(4)}"]`);
        if (!tab) {
          return [control, [clicks, `no category ${id}`]];
        }
        tab.click();
        clicks += 1;
        await rest();
        continue;
      }
      const menu = document.getElementById(id);
      if (!menu) {
        return [control, [clicks, `no menu ${id}`]];
      }
      menu.querySelector(":scope > summary").click();
      clicks += 1;
      await rest();
    }
    const node = document.querySelector(selector);
    if (!node) {
      return [control, [clicks, condition === "optional" ? "absent" : "missing"]];
    }
    node.scrollIntoView({block: "nearest", inline: "nearest"});
    const box = node.getBoundingClientRect();
    const seen = node.checkVisibility() && box.width > 0 && box.height > 0 && box.left >= -1 && box.right <= innerWidth + 1;
    return [control, [clicks, seen ? "reachable" : "hidden"]];
  };
  await closeAll();
  const rows = toolbarRows();
  const wide = document.documentElement.scrollWidth > innerWidth + 1;
  const reached = [];
  for (const entry of entries.filter((item) => item[6] !== "points")) {
    reached.push(await reach(entry));
  }
  const points = entries.filter((item) => item[6] === "points");
  if (points.length) {
    await estimate("points");
    for (const entry of points) {
      reached.push(await reach(entry));
    }
    await estimate("none");
  }
  await closeAll();
  return {rows, wide, layout: taskLayout(), reached: Object.fromEntries(reached)};
})()"""
SECTIONS = """
  const sections = (menu) => all(":scope > .menu-box > .task-menu-section", menu).filter((node) => node.checkVisibility()).map((node) => text(node.querySelector("h3")));
  const inside = (menu) => {
    const box = menu.querySelector(":scope > .menu-box").getBoundingClientRect();
    return box.left >= -1 && box.right <= innerWidth + 1;
  };
"""
FILTER_OPEN = """(async () => {@HELPERS@@SECTIONS@
  if (!(await screenShown(8000)) || !(await until(() => document.getElementById("kanban-running"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await ViewStore.set("filter.query", "");
  await rest();
  const menu = await openTaskMenu("task-filter", "status");
  await rest();
  return {
    open: menu.open, sections: all(".funnel-cat", menu).map((tab) => tab.dataset.cat), inside: inside(menu), rows: toolbarRows(),
    radios: all('[aria-label="Task filters"] input[type="checkbox"]', menu).map((input) => [input.value, input.checked, text(input.closest("label").querySelector(".count"))]),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""
ACTIONS_OPEN = """(async () => {@HELPERS@@SECTIONS@
  const menu = await openTaskMenu("task-actions");
  await rest();
  const choices = document.getElementById("choice-request");
  choices.querySelector(":scope > summary").click();
  await rest();
  return {
    open: [menu.open, choices.open, document.getElementById("task-filter").open], sections: sections(menu), inside: inside(menu),
    channels: all("button[data-channel]", choices).filter((button) => button.checkVisibility()).map((button) => button.dataset.channel),
    undo: text(menu.querySelector(".task-undo")), wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""
CHIP = """(async () => {@HELPERS@@CLOSE@
  const chip = () => document.getElementById("task-filter-chip");
  const radio = (id) => document.querySelector(`#task-filter [aria-label="Task filters"] [data-filter="${id}"] input`);
  const none = () => !all('#task-filter [aria-label="Task filters"] input').some((input) => input.checked);
  const cards = () => all("#main .kanban-card").length;
  const tokens = () => all("#page-tools .task-bar > .task-query .query-chip").map((node) => text(node.querySelector(".query-chip-word")));
  await closeAll();
  await ViewStore.set("filter.query", "");
  await rest();
  await openTaskMenu("task-filter", "status");
  await rest();
  const before = {chip: Boolean(chip()), all: none(), cards: cards()};
  radio("open").click();
  if (!(await until(() => chip() && text(chip()).includes("Open"), 4000))) {
    return {error: "no chip after Open", before};
  }
  const kept = document.getElementById("task-filter").open;
  await openTaskMenu("task-filter", "view");
  await rest();
  document.getElementById("kanban-running").click();
  if (!(await until(() => chip() && text(chip()).includes("Running"), 4000))) {
    return {error: "no Running in the chip", before};
  }
  await closeAll();
  await rest();
  const host = chip().parentElement;
  const shown = {
    words: text(chip().querySelector(".task-chip-word")), label: chip().getAttribute("aria-label"), reset: name(chip().querySelector("button.x")),
    beside: host.previousElementSibling ? host.previousElementSibling.id : null, rows: toolbarRows(), tokens: tokens(), kept, wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
  chip().querySelector("button.x").click();
  await until(() => !chip(), 4000);
  await rest();
  await openTaskMenu("task-filter", "view");
  await rest();
  const running = document.getElementById("kanban-running").getAttribute("aria-pressed");
  await openTaskMenu("task-filter", "status");
  await rest();
  const after = {chip: Boolean(chip()), all: none(), running, cards: cards(), tokens: tokens()};
  radio("open").click();
  await until(() => chip(), 4000);
  await closeAll();
  await rest();
  const again = [text(chip().querySelector(".task-chip-word")), toolbarRows(), tokens()];
  await ViewStore.set("filter.query", "");
  return {before, shown, after, again};
})()"""
KEYS = """(async () => {@HELPERS@
  const menu = await openTaskMenu("task-actions");
  await rest();
  const opened = menu.open;
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await rest();
  const closed = !document.getElementById("task-actions").open;
  await pressKey(String(Nav.TABS.findIndex(([id]) => id === "stream") + 1));
  const moved = Boolean(await until(() => location.hash.startsWith("#stream"), 4000));
  return {opened, closed, moved};
})()"""
UNDO = """(async () => {@HELPERS@@LABELS@
  if (!(await screenShown(8000))) {
    return {error: "no screen"};
  }
  const row = await until(() => askOf("make deploy"), 8000);
  if (!row) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  press(row, "Grant");
  const waiting = await until(() => all('#toasts .notice[data-tone="wait"]').find((box) => box.textContent.includes("Grant")), 15000);
  await openTaskMenu("task-actions");
  const item = await until(() => document.querySelector('#task-actions .task-undo button[data-key^="undo:"]'), 4000);
  if (!waiting || !item) {
    return {error: "no undo entry", toast: Boolean(waiting), undo: text(document.querySelector("#task-actions .task-undo"))};
  }
  const first = text(item.querySelector(".undo-left"));
  await need("the next second of the undo entry", () => !item.isConnected || text(item.querySelector(".undo-left")) !== first);
  const second = item.isConnected ? text(item.querySelector(".undo-left")) : null;
  return {visible: item.checkVisibility(), label: name(item), first, second, open: document.getElementById("task-actions").open};
})()"""


def stamp(days: float) -> str:
    """Args:
        days: how long ago.

    Returns:
        That moment as an ISO 8601 UTC stamp.
    """
    return (datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=days)).isoformat(timespec="seconds")


def probe(template: str, **fills: str) -> str:
    """Args:
        template: a probe with @NAME@ placeholders.
        fills: extra placeholders by lower-case name.

    Returns:
        The probe with the kit's helpers and every fill put in.
    """
    for key, value in {"@HELPERS@": base.HELPERS.replace(BAR_IN_MAIN, BAR_IN_DOCK), "@LABELS@": base.LABELS, "@CLOSE@": CLOSE, "@SECTIONS@": SECTIONS, **{f"@{key.upper()}@": value for key, value in fills.items()}}.items():
        template = template.replace(key, value)
    return template


def shown_on(screen: str) -> list[Control]:
    """Args:
        screen: one of SCREENS.

    Returns:
        The inventory the screen shows.
    """
    return [entry for entry in INVENTORY if screen in entry.screens]


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTaskToolbar(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        path = self.council / "rasci.json"
        tasks = json.loads(path.read_text(encoding="utf-8"))
        tasks.update({
            "work/stale-a": {"title": "Stale A", "status": "queued", "worker": "Docs", "roles": {"Docs": "RA"}, "updated": stamp(12)},
            "work/stale-b": {"title": "Stale B", "status": "blocked", "worker": "Docs", "roles": {"Docs": "RA"}, "updated": stamp(6)},
        })
        path.write_text(json.dumps(tasks), encoding="utf-8")
        payload = {**self.snapshot()["settings"], "undo": 20, "proof": None}
        self.assertEqual(self.post_json("/api/settings", payload, self.guard(self.host))[0], 200)
        self.local = f"http://localhost:{self.port}/"

    def steps(self) -> list[dict]:
        steps = []
        for width, height in base.WIDTHS:
            at = {"width": width, "height": height}
            entries = {screen: json.dumps([list(entry) for entry in shown_on(screen)], ensure_ascii=False) for screen in SCREENS}
            steps += [{**at, "url": f"{self.local}?{width}-{screen}#tasks/{screen}", "probe": probe(REACH, entries=entries[screen]), "shot": str(OUT / f"chromium-{width}-{screen}.png")} for screen in SCREENS]
            steps += [
                {**at, "url": f"{self.local}?{width}-menus#tasks/board", "probe": probe(FILTER_OPEN), "shot": str(OUT / f"chromium-{width}-board-filter-menu.png")},
                {**at, "url": None, "wait": 0, "probe": probe(ACTIONS_OPEN), "shot": str(OUT / f"chromium-{width}-board-actions-menu.png")},
                {**at, "url": None, "wait": 0, "probe": probe(CHIP), "shot": str(OUT / f"chromium-{width}-board-filter-chip.png")},
                {**at, "url": None, "wait": 0, "probe": probe(KEYS), "shot": None},
            ]
        steps.append({"width": 1366, "height": 768, "url": f"{self.local}?undo#tasks/operator", "probe": probe(UNDO), "shot": str(OUT / "chromium-1366-operator-undo.png")})
        return steps

    def check_rows(self, rows: int, width: int, found: dict) -> None:
        self.assertIn(rows, (1, 2) if width == 390 else (1,), found)

    def check_reach(self, found: dict, screen: str, width: int) -> None:
        self.assertNotIn("error", found, found)
        self.assertEqual((found["wide"], found["layout"]), (False, ["body"]), found)
        self.check_rows(found["rows"], width, found)
        entries = shown_on(screen)
        self.assertEqual(sorted(found["reached"]), sorted(entry.control for entry in entries), found)
        for entry in entries:
            with self.subTest(control=entry.control):
                clicks, state = found["reached"][entry.control]
                self.assertLessEqual(clicks, 2)
                self.assertEqual(clicks, len(entry.path), (entry, found["reached"][entry.control]))
                if width == 390 and entry.control in NARROW_HIDDEN:
                    self.assertEqual(state, "hidden", (entry, state))
                else:
                    self.assertIn(state, ("reachable", "absent") if entry.condition == "optional" else ("reachable",), (entry, state))

    def check_menus(self, filtered: dict, actions: dict, width: int) -> None:
        self.assertNotIn("error", filtered, filtered)
        self.assertEqual((filtered["open"], filtered["sections"], filtered["inside"], filtered["wide"]), (True, FILTER_CATS, True, False), filtered)
        self.assertEqual([[value, checked] for value, checked, _ in filtered["radios"]], [[tab, False] for tab in STATUS_TABS])
        self.assertTrue(all(count.isdigit() for _, _, count in filtered["radios"]), filtered)
        self.check_rows(filtered["rows"], width, filtered)
        self.assertEqual((actions["open"], actions["sections"], actions["inside"], actions["wide"]), ([True, True, False], ["Board", "Undo"], True, False), actions)
        self.assertEqual((actions["channels"], actions["undo"]), (list(CHANNELS), "Nothing to undo"), actions)

    def check_chip(self, chip: dict, keys: dict, width: int) -> None:
        self.assertNotIn("error", chip, chip)
        self.assertEqual(chip["before"]["chip"], False, chip)
        self.assertTrue(chip["before"]["all"], chip)
        shown = chip["shown"]
        self.assertEqual((shown["words"], shown["label"], shown["reset"], shown["beside"], shown["kept"], shown["wide"]), ("Open · Running", "Filter: Open · Running", "Reset filter", "task-bookmark", True, False), shown)
        self.assertEqual(shown["tokens"], ["status:open"], shown)
        self.check_rows(shown["rows"] - (0 if width == 390 else 1), width, shown)
        self.assertEqual(chip["after"], {"chip": False, "all": True, "running": "false", "cards": chip["before"]["cards"], "tokens": []}, chip)
        self.assertEqual(chip["again"][0::2], ["Open", ["status:open"]], chip)
        self.check_rows(chip["again"][1] - (0 if width == 390 else 1), width, chip)
        self.assertEqual(keys, {"opened": True, "closed": True, "moved": True}, keys)

    def test_chromium_reaches_every_control_of_the_old_two_rows_from_one_row_at_three_widths(self):
        data = self.drive(self.steps(), self.authenticator())
        (OUT / "chromium-task-toolbar.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error and "(style-src-elem)" not in error], [])
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            reached = {screen: next(results) for screen in SCREENS}
            filtered, actions, chip, keys = next(results), next(results), next(results), next(results)
            for screen, found in reached.items():
                with self.subTest(width=width, screen=screen):
                    self.check_reach(found, screen, width)
            with self.subTest(width=width, step="menus"):
                self.check_menus(filtered, actions, width)
            with self.subTest(width=width, step="chip"):
                self.check_chip(chip, keys, width)
        undo = next(results)
        self.assertNotIn("error", undo, undo)
        self.assertEqual((undo["visible"], undo["open"]), (True, True), undo)
        self.assertTrue(undo["label"].startswith("Undo: Grant"), undo)
        self.assertRegex(undo["first"], r"^\d+ s$")
        self.assertRegex(undo["second"], r"^\d+ s$")
        self.assertLess(int(undo["second"].split()[0]), int(undo["first"].split()[0]), undo)


if __name__ == "__main__":
    unittest.main()
