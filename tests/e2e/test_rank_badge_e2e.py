from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import tempfile

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "rank-badge-shots")))
WATCH = """() => {
  performance.setResourceTimingBufferSize(10000);
  window.e2eViolations = [];
  document.addEventListener("securitypolicyviolation", (event) => window.e2eViolations.push(`${event.violatedDirective} ${event.blockedURI}`));
}"""
BADGE = """(async () => {@HELPERS@
  await screenShown(8000);
  const lib = await Rank.library();
  const claims = [{office: "identity/oidc", kind: "line", dimension: "identity", line: "oidc", agent: "Stage", session: "s2", work: "-", beat: null}];
  const rank = Rank.of(lib, {claims, order: ["Stage"], agent: "Stage", parent: ""}, 1);
  const host = document.createElement("span");
  host.className = "e2e-rank";
  const art = document.adoptNode(new DOMParser().parseFromString(Rank.badge(lib, rank, "", 1), "image/svg+xml").documentElement);
  art.querySelectorAll("[style]").forEach((node) => {
    const css = node.getAttribute("style");
    node.removeAttribute("style");
    node.style.cssText = css;
  });
  host.append(art);
  document.body.prepend(host);
  await sleep(100);
  const svg = host.querySelector("svg[data-rank-badge]");
  const box = svg.getBoundingClientRect();
  const requests = performance.getEntriesByType("resource").map((entry) => entry.name);
  return {
    rank,
    label: svg.getAttribute("aria-label"),
    title: text(svg.querySelector("title")),
    theme: svg.getAttribute("data-theme"),
    drawn: box.width > 0 && box.height > 0,
    vendored: requests.filter((url) => new URL(url).pathname === "/vendor/agent-rank-insignia.mjs").length,
    foreign: requests.filter((url) => new URL(url).origin !== location.origin),
    violations: window.e2eViolations,
  };
})()""".replace("@HELPERS@", base.HELPERS)
TITLE = "Level 5, Colonel, priority 1, displayed as 1 in base 36"
VIEWS = ("#agents/hierarchy", "#tasks/list", "#tasks/match", "#stream/all")
QUIET_VIEWS = (("#tasks/match", ".match-deck-token"), ("#radio", ".radio-sender"))
COLUMNS = [2, "1", "2"]
WIDTHS = ((900, 900), (1440, 900))
DRAWN = """
  const drawn = () => all(".rank-badge-slot").every((slot) => slot.querySelector("svg"));
  const px = (name) => parseFloat(getComputedStyle(document.documentElement).getPropertyValue(name));
  const RANKED = /^Level \\d+, .+, priority \\d+, displayed as \\w+ in base 36/;
  const tipOf = (face) => {
    const holder = face.closest("[data-tip], [title]");
    return holder ? holder.getAttribute("data-tip") || holder.getAttribute("title") || "" : "";
  };
  const slotOf = (face) => {
    const box = face ? face.closest(".agent-avatar") : null;
    const slot = box ? box.querySelector(":scope > .rank-badge-slot") : null;
    return slot && slot.querySelector(":scope > svg") ? slot : null;
  };
  const middle = (box) => ({x: (box.left + box.right) / 2, y: (box.top + box.bottom) / 2});
  const within = (face, slot) => {
    const [top, low] = [face.getBoundingClientRect(), slot.getBoundingClientRect()];
    const mid = middle(top);
    return low.width > 0 && low.left >= mid.x - 1 && low.top >= mid.y - 1 && low.right <= top.right + 1 && low.bottom <= top.bottom + 1;
  };
  const overlaps = (face, slot) => {
    const [top, low] = [face.getBoundingClientRect(), slot.getBoundingClientRect()];
    const mid = middle(top);
    return low.width > 0 && low.right > mid.x && low.bottom > mid.y && low.left < top.right && low.top < top.bottom;
  };
  const shapeOf = (slot) => (slot.querySelector(".rank-badge__body > rect") ? "rounded" : slot.querySelector(".rank-badge__body > path") ? "shield" : "");
"""
AVATARS = """(async () => {@HELPERS@@DRAWN@
  const shown = await screenShown(8000);
  await until(() => all("#main .avatar[data-face]").length && drawn(), 8000);
  await sleep(400);
  const small = px("--avatar-small");
  const quiet = @QUIET@.join(", ");
  const counted = () => all("#main .avatar[data-face]").filter((face) => face.dataset.face !== "-" && !face.closest('[data-rank-place="column"]') && !face.closest(quiet) && face.getClientRects().length && face.checkVisibility({visibilityProperty: true}));
  const agentCard = all("#main .match-deck-token.match-deck-dot:not([aria-current])").find((token) => all(".avatar[data-face]", token).some((face) => face.dataset.face !== "-"));
  if (!counted().length && agentCard) {
    agentCard.click();
    await until(() => counted().length && drawn(), 4000);
    await sleep(400);
  }
  const unplaced = () => counted().filter((face) => face.getBoundingClientRect().width > small + 0.5 && !(slotOf(face) && overlaps(face, slotOf(face)))).length;
  await until(() => !unplaced(), 4000);
  const faces = counted();
  const found = faces.map((face) => {
    const box = face.closest(".agent-avatar");
    const slot = slotOf(face);
    const size = face.getBoundingClientRect().width;
    return {key: face.dataset.face, size, small: size <= small + 0.5, slotted: Boolean(box && box.querySelector(":scope > .rank-badge-slot")), over: slot ? overlaps(face, slot) : false,
      rank: slot ? slot.getAttribute("data-tip") : tipOf(face).split(" · ")[0]};
  });
  return {
    shown,
    small,
    count: found.length,
    badged: found.filter((one) => one.small && one.slotted).map((one) => [one.key, one.size]),
    untipped: found.filter((one) => one.small && !RANKED.test(one.rank)).map((one) => [one.key, one.rank]),
    off: found.filter((one) => !one.small && !one.over).map((one) => [one.key, one.size]),
    split: [...new Set(found.map((one) => one.key))].filter((key) => new Set(found.filter((one) => one.key === key).map((one) => one.rank)).size > 1),
    violations: window.e2eViolations,
  };
})()"""
QUIET = """(async () => {@HELPERS@@DRAWN@
  await screenShown(8000);
  const faces = () => all("#main @SCOPE@ .avatar[data-face]").filter((face) => face.dataset.face !== "-" && face.getClientRects().length);
  await until(() => faces().length && drawn(), 8000);
  await sleep(400);
  return {count: faces().length, slots: all("#main @SCOPE@ .rank-badge-slot").length, untipped: faces().filter((face) => !RANKED.test(tipOf(face))).map((face) => [face.dataset.face, tipOf(face)])};
})()"""
DETAIL = """(async () => {@HELPERS@@DRAWN@
  await screenShown(8000);
  const holder = await until(() => document.querySelector("#main .org-holder"), 8000);
  if (!holder) {
    return {error: "no organigram holder"};
  }
  holder.click();
  const face = await until(() => document.querySelector("#popup .popup-head .avatar[data-face]"), 8000);
  await until(drawn, 8000);
  const box = face ? face.closest(".agent-avatar") : null;
  if (!box) {
    return {error: "no badged detail face"};
  }
  if (@CONTROL@) {
    box.removeAttribute("data-rank-place");
  }
  await sleep(400);
  const slot = slotOf(face);
  return slot ? {shape: shapeOf(slot), inside: within(face, slot), tip: slot.getAttribute("data-tip")} : {error: "no drawn slot"};
})()"""
COLUMN = """(async () => {@HELPERS@@DRAWN@
  await screenShown(8000);
  const rows = () => all("#agent-order .order-list li").filter((row) => row.querySelector(".priority-face .agent-avatar"));
  await until(() => rows().length && drawn(), 15000);
  if (@CONTROL@) {
    all('#agent-order [data-rank-place="column"]').forEach((node) => node.removeAttribute("data-rank-place"));
  }
  await sleep(400);
  return {rows: rows().map((row) => {
    const box = row.querySelector(".priority-face .agent-avatar");
    const [rings, slot, name] = [box.querySelector(":scope > .avatar-rings"), box.querySelector(":scope > .rank-badge-slot"), row.querySelector(".order-name .agent-name")];
    const [a, b, c] = [rings, slot, name].map((node) => node.getBoundingClientRect());
    const line = parseFloat(getComputedStyle(name).lineHeight) || c.height;
    return {
      name: row.dataset.name,
      grid: [getComputedStyle(box).gridTemplateColumns.split(" ").filter((track) => track && track !== "none").length, getComputedStyle(rings).gridColumnStart, getComputedStyle(slot).gridColumnStart],
      beside: b.width > 0 && b.left >= a.right - 0.5 && b.top < a.bottom && b.bottom > a.top,
      after: c.left >= b.right - 0.5 && Math.abs(middle(c).y - middle(a).y) <= a.height / 2,
      line: name.getClientRects().length === 1 && c.height <= line * 1.5,
    };
  })};
})()"""
STAMP = """(async () => {@HELPERS@@DRAWN@
  await screenShown(8000);
  await queuePage();
  const cards = () => all("#main .queue-tab .queue-cards > .queue-card:not(.is-leaving)");
  if (!(await until(() => cards().length && drawn(), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  if (@CONTROL@) {
    all("#main .queue-tab .avatar-stamp").forEach((node) => node.classList.remove("avatar-stamp"));
  }
  await sleep(400);
  const reach = px("--avatar-ring-reach");
  const clips = (node) => {
    const found = [];
    for (let up = node.parentElement; up; up = up.parentElement) {
      if (getComputedStyle(up).overflowY !== "visible") {
        found.push(up.getBoundingClientRect());
      }
    }
    return found;
  };
  return {stamp: px("--avatar-stamp"), cards: cards().map((card) => {
    const face = card.querySelector('[data-mini="face"] .avatar[data-face]');
    const slot = slotOf(face);
    if (!slot) {
      return {job: card.dataset.job, error: "no badged face"};
    }
    const [frame, top, title] = [card, face, card.querySelector(".queue-headline")].map((node) => node.getBoundingClientRect());
    const ring = top.height * reach;
    return {
      job: card.dataset.job,
      size: top.width,
      above: top.top < frame.top - 1,
      centred: Math.abs(middle(top).y - frame.top) <= 2,
      inside: top.left >= frame.left - 0.5 && top.right <= frame.right + 0.5,
      badge: overlaps(face, slot),
      covers: !(title.right <= top.left || title.left >= top.right || title.bottom <= top.top || title.top >= top.bottom),
      clipped: clips(face).some((clip) => top.top - ring < clip.top - 0.5 || top.left - ring < clip.left - 0.5),
    };
  })};
})()"""
REORDER = """(async () => {@HELPERS@@DRAWN@
  await screenShown(8000);
  const rows = () => all("#agent-order .order-list li").filter((row) => row.querySelector(".priority-face"));
  await until(() => rows().length > 1 && drawn(), 15000);
  const labels = () => Object.fromEntries(rows().map((row) => {
    const slot = slotOf(row.querySelector(".priority-face .avatar[data-face]"));
    return [row.dataset.name, slot ? slot.getAttribute("data-tip") : null];
  }));
  const before = labels();
  const moved = rows()[1];
  const [agent, above] = [moved.dataset.name, moved.previousElementSibling.dataset.name];
  moved.querySelector('[data-focus^="name:"]').focus();
  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowUp", altKey: true, bubbles: true, cancelable: true}));
  const save = await until(() => document.querySelector('#agent-order [data-focus="order:save"]'), 4000);
  if (!save) {
    return {error: "no save after the move", agent, above, before};
  }
  save.click();
  const after = await until(() => {
    const now = labels();
    return now[agent] && now[agent] !== before[agent] ? now : null;
  }, 20000);
  await sleep(400);
  return {agent, above, before, after};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRankBadgeE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"chair/claim.json": {"office": "chair", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 7200), "beat": now - 30, "work": "allocate"}})
        self.base = f"http://{self.host}/"

    def test_chromium_loads_the_vendored_library_from_the_hub_and_draws_one_legible_badge_without_a_foreign_request(self):
        width, height = base.WIDTHS[1]
        steps = [{"width": width, "height": height, "url": f"{self.base}#agents/hierarchy", "wait": 1200, "probe": BADGE, "shot": str(OUT / "chromium-rank-badge.png")}]
        data = self.drive(steps, None, init=WATCH)
        (OUT / "chromium-rank-badge.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["rank"]["level"], found["rank"]["label"], found["label"], found["title"], found["theme"]), (5, "1", TITLE, TITLE, "legible"))
        self.assertTrue(found["drawn"], found)
        self.assertEqual(found["vendored"], 1)
        self.assertEqual((found["foreign"], found["violations"]), ([], []))


def probe(source: str, **marks: str) -> str:
    """Args:
        source: a probe holding @HELPERS@, @DRAWN@ and the marks.
        marks: per @MARK@ its JavaScript.

    Returns:
        source with every mark replaced.
    """
    source = source.replace("@HELPERS@", base.HELPERS).replace("@DRAWN@", DRAWN)
    for mark, value in marks.items():
        source = source.replace(f"@{mark}@", value)
    return source


def slug(route: str) -> str:
    return route.lstrip("#").replace("/", "-")


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRankBadgeViews(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def step(self, width: int, height: int, name: str, route: str, source: str) -> dict:
        return {"width": width, "height": height, "url": f"{self.base}?{width}-{name}{route}", "wait": 1500, "probe": source, "shot": str(OUT / f"chromium-312-{width}-{name}.png")}

    def test_a_small_avatar_on_agents_tasks_match_and_stream_has_no_badge_and_names_its_rank_while_a_bigger_one_wears_it_bottom_right_at_900_and_1440(self):
        steps = [self.step(width, height, slug(route), route, probe(AVATARS, QUIET=json.dumps([scope for _, scope in QUIET_VIEWS]))) for width, height in WIDTHS for route in VIEWS]
        data = self.drive(steps, None, init=WATCH)
        (OUT / "chromium-312-views.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        for step, found in zip(steps, data["results"], strict=True):
            with self.subTest(view=step["url"]):
                self.assertNotIn("error", found or {"error": "no result"}, found)
                self.assertTrue(found["shown"], found)
                self.assertGreater(found["small"], 0, found)
                self.assertGreater(found["count"], 0, found)
                self.assertEqual((found["badged"], found["untipped"], found["off"], found["split"], found["violations"]), ([], [], [], [], []))

    def test_deck_tokens_and_radio_senders_wear_no_badge_and_name_their_rank_in_the_tooltip(self):
        steps = [self.step(width, height, f"quiet-{slug(route)}", route, probe(QUIET, SCOPE=scope)) for width, height in WIDTHS for route, scope in QUIET_VIEWS]
        data = self.drive(steps, None)
        self.assertEqual(data["errors"], [])
        for step, found in zip(steps, data["results"], strict=True):
            with self.subTest(view=step["url"]):
                self.assertGreater(found["count"], 0, found)
                self.assertEqual((found["slots"], found["untipped"]), (0, []), found)

    def test_the_agent_detail_wears_the_shield_inside_the_bottom_right_quadrant_and_a_reorder_moves_the_label_after_the_signature(self):
        steps = [self.step(width, height, "detail", "#agents/hierarchy", probe(DETAIL, CONTROL="false")) for width, height in WIDTHS]
        steps.append(self.step(*WIDTHS[0], "detail-control", "#agents/hierarchy", probe(DETAIL, CONTROL="true")))
        steps.append(self.step(*WIDTHS[0], "reorder", "#agents/hierarchy", probe(REORDER)))
        base.land_orders(self)
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-312-detail.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        *details, control, reorder = data["results"]
        for found in details:
            self.assertNotIn("error", found, found)
            self.assertEqual((found["shape"], found["inside"]), ("shield", True), found)
            self.assertRegex(found["tip"], r"^Level \d+, .+, priority \d+, displayed as \w+ in base 36$")
        self.assertNotIn("error", control, control)
        self.assertFalse(control["inside"], control)
        self.assertNotIn("error", reorder, reorder)
        self.assertIsNotNone(reorder["after"], reorder)
        self.assertNotEqual(reorder["after"][reorder["agent"]], reorder["before"][reorder["agent"]])
        if reorder["above"] in reorder["before"]:
            self.assertEqual(reorder["after"][reorder["agent"]].split(", ")[2:], reorder["before"][reorder["above"]].split(", ")[2:])

    def test_the_priority_list_puts_the_badge_in_its_own_column_between_the_avatar_and_the_name_on_one_line(self):
        steps = [self.step(width, height, "column", "#agents/hierarchy", probe(COLUMN, CONTROL="false")) for width, height in WIDTHS]
        steps.append(self.step(*WIDTHS[0], "column-control", "#agents/hierarchy", probe(COLUMN, CONTROL="true")))
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-312-column.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        *shown, control = data["results"]
        for found in shown:
            self.assertTrue(found["rows"], found)
            for row in found["rows"]:
                with self.subTest(agent=row["name"]):
                    self.assertEqual((row["grid"], row["beside"], row["after"], row["line"]), (COLUMNS, True, True, True), row)
        self.assertTrue(control["rows"], control)
        self.assertTrue(all(row["grid"] != COLUMNS for row in control["rows"]), control)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueStamp(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        queue_kit.install(self, time.time())
        self.base = f"http://{self.host}/"

    def test_a_queue_card_wears_its_stamp_half_above_its_top_edge_with_the_badge_bottom_right_and_its_title_clear(self):
        runs = [(width, height, control) for width, height in WIDTHS for control in (False, True)]
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}-stamp-{control}#tasks/queue", "wait": 1500, "probe": probe(STAMP, CONTROL=json.dumps(control)),
                  "shot": str(OUT / f"chromium-312-{width}-stamp-{control}.png")} for width, height, control in runs]
        data = self.drive(steps, None)
        (OUT / "chromium-312-stamp.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        for (width, _, control), found in zip(runs, data["results"], strict=True):
            with self.subTest(width=width, control=control):
                self.assertNotIn("error", found, found)
                self.assertTrue(found["cards"], found)
                for card in found["cards"]:
                    self.assertNotIn("error", card, card)
                    if control:
                        self.assertFalse(card["above"], card)
                    else:
                        self.assertAlmostEqual(card["size"], found["stamp"], delta=0.5)
                        self.assertEqual((card["above"], card["centred"], card["inside"], card["badge"], card["covers"], card["clipped"]), (True, True, True, True, False, False), card)


if __name__ == "__main__":
    unittest.main()
