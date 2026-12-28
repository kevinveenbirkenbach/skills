"""Seeds and probes of the browser tests over the boxes of rows: Stream and Audit."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

AGENTS = ("Skills", "Stage", "Docs", "Maintainer", "Harbour", "Galaxy", "Keys", "Mail", "Review", "Audit", "Queue", "Voice", "Tiles", "Graph")
CLASSES = ("post", "call", "newsletter", "post", "post", "security", "post", "pan-pan")
TEXTS = ("rebase please", "gate red on the release line, see the log of the last run and tell me which test failed first", "main is green", "ok")
AUDIT_KINDS = ("score.set", "rule.add", "view.patch")
PAGES = {"stream": ("#stream", "li.entry"), "audit": ("#stream/audit", "li.audit-row")}
AUDIT_STEP = 0.5
SIZES = ((1920, 1080), (1366, 768), (390, 844))
VIEWS = ("lines", "split", "cards", "grouped", "columns", "timeline")


def radio_rows(count: int, now: float, step: float) -> list[dict]:
    """Args:
        count: how many radio messages.
        now: the time of the newest one, in seconds.
        step: the seconds between two of them.

    Returns:
        The messages, the oldest first: every agent of AGENTS sends in turn, to one agent or to all.
    """
    rows = []
    for at in range(count):
        klass = CLASSES[at % len(CLASSES)]
        to = [] if klass in ("newsletter", "security", "pan-pan") else [AGENTS[(at * 3 + 1) % len(AGENTS)]]
        rows.append({"ts": now - 20 - at * step, "from": AGENTS[(at * 5) % len(AGENTS)], "to": to, "text": f"{TEXTS[at % len(TEXTS)]} #{at}", "class": klass, "v": 2})
    return rows[::-1]


def seed_rows(case, entries: int, audits: int) -> None:
    """Args:
        case: a hub test case after its own seed.
        entries: how many radio messages the Stream gets on top of that seed, spread over three hours.
        audits: how many audit rows the hub gets on top of the ones the seed wrote, AUDIT_STEP seconds apart.
    """
    case.write_council({"news.jsonl": case.jsonl(radio_rows(entries, time.time(), 10800 / max(entries, 1)))})
    audit, start = case.httpd.hub.audit, time.time()
    for at in range(audits):
        with mock.patch("kvb_orchestrator.audit.time", SimpleNamespace(time=mock.Mock(return_value=start + at * AUDIT_STEP))):
            audit.append(AUDIT_KINDS[at % len(AUDIT_KINDS)], AGENTS[at % len(AGENTS)], f"item-{at}", {"n": at})


def after_step(case, shot: str, change: Callable[[], None]) -> None:
    """Args:
        case: a hub test case.
        shot: the path of the picture of a step, which the driver takes once the probe of that step has ended.
        change: runs once as soon as that picture is there, while the browser goes on with the next step.
    """
    taken = Path(shot)
    taken.unlink(missing_ok=True)
    left = [change]
    case.beside(lambda: left and taken.exists() and left.pop()())


ROWS_JS = """
  const rowsBox = () => document.querySelector("#main .rows-box");
  const turnOf = (pager, label) => (pager ? pager.querySelector(`.leaf-pager-turn[aria-label="${label}"]:not(:disabled)`) : null);
  const rewound = async (pagerOf) => {
    for (let left = 600; left > 0 && turnOf(pagerOf(), "Previous page"); left -= 1) {
      turnOf(pagerOf(), "Previous page").click();
      await painted(1);
    }
  };
  const walked = async (pagerOf, read) => {
    await rewound(pagerOf);
    const found = new Set(read());
    for (let left = 600; left > 0 && turnOf(pagerOf(), "Next page"); left -= 1) {
      turnOf(pagerOf(), "Next page").click();
      await painted(1);
      read().forEach((key) => found.add(key));
    }
    return found;
  };
  const footPager = () => document.querySelector("#main .rows-foot .leaf-pager");
  const rowsPicked = {by: () => true};
  const shownKeys = (root) => all("[data-row]", root || rowsBox()).filter(rowsPicked.by).map((node) => node.dataset.row);
  const waitsShown = (node) => Boolean(node.querySelector(":scope > .row-head .row-wait, :scope > .row-corner .row-wait"));
  const waitingKeys = async () => {
    const answer = await (await fetch(`/api/events?from=${Math.floor(Date.now() / 1000) - 86400}&waiting=1&after=0`)).json();
    return answer.events.filter((entry) => !entry.ref.answered).map((entry) => `${entry.ts}/${entry.id}`).sort();
  };
  const markedKeys = async (view, waiting) => {
    if (view === "timeline") {
      const wrong = [];
      await walked(footPager, () => all("#main .rows-mark").flatMap((node) => {
        const keys = node.dataset.mark.split("\\u0001");
        if (node.classList.contains("waiting") !== keys.some((key) => waiting.includes(key))) {
          wrong.push(...keys);
        }
        return keys;
      }));
      return wrong.length ? wrong : waiting;
    }
    rowsPicked.by = waitsShown;
    const found = [...await viewKeys(view)].sort();
    rowsPicked.by = () => true;
    return found;
  };
  const groupKeys = async () => {
    const names = [...await walked(footPager, () => all("#main [data-group]").map((node) => node.dataset.group))];
    const found = new Set();
    for (const name of names) {
      const head = () => all("#main [data-group]").find((node) => node.dataset.group === name);
      await rewound(footPager);
      for (let left = 600; left > 0 && !head(); left -= 1) {
        turnOf(footPager(), "Next page").click();
        await painted(1);
      }
      if (head().getAttribute("aria-expanded") !== "true") {
        head().click();
        await painted(1);
      }
      (await walked(footPager, () => shownKeys())).forEach((key) => found.add(key));
    }
    return found;
  };
  const columnKeys = async () => {
    const found = new Set();
    const columns = () => all("#main .rows-column");
    const take = async () => {
      for (const who of columns().map((node) => node.dataset.who)) {
        const column = () => columns().find((node) => node.dataset.who === who);
        (await walked(() => column().querySelector(".leaf-pager"), () => shownKeys(column()))).forEach((key) => found.add(key));
      }
    };
    await rewound(footPager);
    await take();
    for (let left = 600; left > 0 && turnOf(footPager(), "Next page"); left -= 1) {
      turnOf(footPager(), "Next page").click();
      await painted(1);
      await take();
    }
    return found;
  };
  const viewKeys = async (view) => {
    if (view === "grouped") {
      return groupKeys();
    }
    if (view === "columns") {
      return columnKeys();
    }
    if (view === "timeline") {
      return walked(footPager, () => all("#main .rows-mark").flatMap((node) => node.dataset.mark.split("\\u0001")));
    }
    return walked(footPager, () => shownKeys());
  };
  const inCode = (node) => Boolean(node.closest("pre, code, .code-box, [class*='diff']"));
  const scrollers = () => [document.scrollingElement, ...all("#main, #main *")].filter((node) => node.scrollHeight > node.clientHeight + 1
    && (node === document.scrollingElement || (["auto", "scroll"].includes(getComputedStyle(node).overflowY) && !inCode(node)))).map((node) => node.id || String(node.className));
  const boxEdges = () => {
    const [dock, box] = [document.getElementById("dock").getBoundingClientRect(), rowsBox().getBoundingClientRect()];
    return {gap: dock.top - box.bottom, top: box.top - document.querySelector(".head").getBoundingClientRect().bottom, scrolls: scrollers(), wide: document.documentElement.scrollWidth > innerWidth + 1,
      inside: all("#main [data-stop]").every((node) => {
        const [mine, list] = [node.getBoundingClientRect(), (node.closest(".rows-list") || rowsBox()).getBoundingClientRect()];
        return node.hasAttribute("data-tall") || (mine.bottom <= list.bottom + 1 && mine.top >= list.top - 1);
      })};
  };
"""
