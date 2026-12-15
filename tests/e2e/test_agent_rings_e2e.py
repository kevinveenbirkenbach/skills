from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import belts as rules
from kvb_orchestrator.presence import BUSY

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "agent-rings-shots")))
SIZES = ((1366, 900), (390, 844))
RINGS = ("priority", "isolation", "belt")
MEASURED = "Measured: orange, sandbox (bubblewrap), probe blocked"
RAISE = "Raise: yellow needs an own VM or container"
ISOLATION = "Isolation orange: sandbox (bubblewrap), probe blocked; yellow needs an own VM or container"
BELT = "Belt Blue, 5 of 9 · top 60 % of 5 agents · 5 points, Brown above 7"
OVERRIDE = "Belt Purple (override), 4 of 9 · top 60 % of 5 agents · 5 points, Brown above 7"
PRIORITY = re.compile(r"Priority (?P<label>.+), profile (?P<at>\d+) of (?P<of>\d+) · rank (?P<rank>[12]) of 3")
RING_ONLY = {"Rank up", "Rank down", "Score", MEASURED, RAISE}
KIT = r"""
  const RINGS = ["priority", "isolation", "belt"];
  const REACH = {face: 0, priority: 0.55, isolation: 0.65, belt: 0.75, outside: 0.85};
  const cover = () => (document.getElementById("popup").open ? document.querySelector("#popup .agent-cover") : null);
  const ringsOf = () => document.querySelector("#popup .agent-cover-face .avatar-rings");
  const hitOf = (ring) => document.querySelector(`#popup .agent-cover-face .ring-hit[data-avatar-ring="${ring}"]`);
  const tipOf = (ring) => (hitOf(ring) ? hitOf(ring).getAttribute("data-tip") : null);
  const pointOf = (place) => {
    const box = ringsOf().getBoundingClientRect();
    const off = box.width * REACH[place] * Math.SQRT1_2;
    return {x: Math.round(box.left + box.width / 2 - off), y: Math.round(box.top + box.height / 2 - off)};
  };
  const ringAt = (place) => {
    const at = pointOf(place);
    const node = document.elementFromPoint(at.x, at.y);
    if (!node) {
      return null;
    }
    return node.getAttribute("data-avatar-ring") || (node.closest("#popup .agent-cover-face .avatar[data-face]") ? "face" : `${node.tagName.toLowerCase()}.${node.getAttribute("class")}`);
  };
  const shownTip = () => {
    const tip = document.getElementById("fulltext");
    return tip && !tip.hidden ? text(tip.querySelector(".fulltext-body")) : null;
  };
  const hover = async (ring) => {
    const at = pointOf(ring);
    const node = document.elementFromPoint(at.x, at.y);
    document.dispatchEvent(new PointerEvent("pointermove", {bubbles: true, pointerType: "mouse", clientX: at.x + 6, clientY: at.y + 6}));
    await sleep(25);
    node.dispatchEvent(new PointerEvent("pointerover", {bubbles: true, pointerType: "mouse", clientX: at.x, clientY: at.y}));
    const shown = await until(() => shownTip() && document.querySelector('[aria-describedby="fulltext"]') === node, 3000);
    return shown ? shownTip() : null;
  };
  const unhover = async (ring) => {
    const node = hitOf(ring);
    if (node) {
      node.dispatchEvent(new PointerEvent("pointerout", {bubbles: true, pointerType: "mouse", relatedTarget: document.body}));
    }
    await until(() => !shownTip(), 2000);
    await sleep(250);
  };
  const shownMenu = () => document.querySelector(".ctx-menu:not([hidden])");
  const labelOf = (node) => (node ? text(node.querySelector(".ctx-label")) : null);
  const ticked = (node) => Boolean(node.querySelector('use[href="#bi-check-lg"]'));
  const rows = () => (shownMenu() ? all(".ctx-item:not([data-recent])", shownMenu()) : []);
  const menuOf = () => (shownMenu() ? all(".ctx-group", shownMenu()).filter((group) => group.dataset.group !== "recent").map((group) => [group.dataset.group, all(".ctx-item", group).map((row) => [labelOf(row), ticked(row)])]) : null);
  const press = (word) => (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true}));
  const openOn = async (node, at) => {
    node.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, clientX: at.x, clientY: at.y}));
    return Boolean(await until(() => rows().length, 3000));
  };
  const openRing = (ring) => openOn(hitOf(ring), pointOf(ring));
  const closeMenu = async () => {
    press("Escape");
    await until(() => !shownMenu(), 2000);
  };
  const pick = (label) => {
    const row = rows().find((node) => labelOf(node) === label);
    if (row) {
      row.click();
    }
    return Boolean(row);
  };
  const rank = () => text(cover().querySelector("[data-agent-rank]"));
"""
TIPS = """(async () => {@HELPERS@@KIT@
  window.ringSigns = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      window.ringSigns.push(JSON.parse(init.body).items);
    }
    return send(path, init);
  };
  await screenShown(8000);
  location.hash = "#agents/hierarchy";
  const link = await until(() => document.querySelector('#agent-order .order-list li[data-name="Alpha"] button.order-name'), 10000);
  if (!link) {
    return {error: "no Alpha row"};
  }
  link.click();
  const ready = await until(() => cover() && cover().querySelector(".agent-band").dataset.belt && ringsOf() && ringsOf().querySelectorAll(".ring-hit").length === 3, 8000);
  if (!ready) {
    return {error: "no ringed agent cover"};
  }
  await sleep(600);
  const hits = Object.fromEntries(Object.keys(REACH).map((place) => [place, ringAt(place)]));
  const tips = {};
  for (const ring of RINGS) {
    tips[ring] = await hover(ring);
    if (ring !== "belt") {
      await unhover(ring);
    }
  }
  return {hits, tips, own: Object.fromEntries(RINGS.map((ring) => [ring, tipOf(ring)])), elsewhere: all(".ring-hit").filter((node) => !node.closest("#popup")).length};
})()"""
MENUS = """(async () => {@HELPERS@@KIT@
  await unhover("belt");
  if (!(await openRing("isolation"))) {
    return {error: "no ring 2 menu"};
  }
  const isolation = menuOf();
  await closeMenu();
  if (!(await openRing("priority"))) {
    return {error: "no ring 1 menu", isolation};
  }
  return {isolation, priority: menuOf()};
})()"""
PICKS = """(async () => {@HELPERS@@KIT@
  const out = {};
  const profile = rows().find((row) => row.dataset.group === "object" && !ticked(row) && !labelOf(row).startsWith("Rank "));
  if (!profile) {
    return {error: "no other profile", menu: menuOf()};
  }
  out.profile = labelOf(profile);
  const sent = window.ringSigns.length;
  profile.click();
  const signed = await until(() => window.ringSigns.length > sent && window.ringSigns[window.ringSigns.length - 1], 10000);
  out.signed = signed || null;
  const argv = signed && signed[0] && signed[0].argv ? signed[0].argv : [];
  out.ringed = Boolean(argv.length && (await until(() => ringsOf() && ringsOf().dataset.priority === argv[argv.length - 1], 10000)));
  out.profileTip = tipOf("priority");
  out.word = / rank 1 of /.test(out.profileTip || "") ? "Rank down" : "Rank up";
  out.before = rank();
  if (!(await openRing("priority")) || !pick(out.word)) {
    return {...out, error: `no ${out.word} in ring 1`, menu: menuOf()};
  }
  out.after = await until(() => rank() !== out.before && rank(), 10000);
  out.rankTip = await until(() => !(tipOf("priority") || "").endsWith(out.profileTip.slice(out.profileTip.indexOf(" · "))) && tipOf("priority"), 6000);
  out.shown = tipOf("belt");
  if (!(await openRing("belt"))) {
    return {...out, error: "no ring 3 menu"};
  }
  out.beltMenu = menuOf();
  pick("Purple");
  out.overridden = await until(() => (tipOf("belt") || "").includes("(override)") && tipOf("belt"), 10000);
  out.ringBelt = ringsOf().dataset.belt;
  out.bandBelt = cover().querySelector(".agent-band").dataset.belt;
  out.overrideTip = await hover("belt");
  await unhover("belt");
  if (!(await openRing("belt"))) {
    return {...out, error: "no ring 3 menu after the override"};
  }
  out.overrideMenu = menuOf();
  pick("Score");
  out.cleared = await until(() => tipOf("belt") === out.shown && tipOf("belt"), 10000);
  const face = all("#main [data-face]").find((node) => !node.closest("#popup"));
  if (!face) {
    return {...out, error: "no avatar outside the dialog"};
  }
  const box = face.getBoundingClientRect();
  out.outsideFace = face.getAttribute("data-face");
  out.outside =(await openOn(face, {x: Math.round(box.left + box.width / 2), y: Math.round(box.top + box.height / 2)})) ? menuOf() : null;
  await closeMenu();
  out.elsewhere = all(".ring-hit").filter((node) => !node.closest("#popup")).length;
  return out;
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@KIT@", KIT)


def labels(menu: list) -> list[str]:
    """Returns:
        The labels of a menuOf() reading, group after group.
    """
    return [label for _, rows in menu for label, _ in rows]


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentRingsE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()

        def held(office: str, session: str, name: str) -> dict:
            return {"office": office, "session": session, "runtime": "claude", "name": name, "since": iso(now - 7200), "beat": now - 30, "work": "line"}

        queue_kit.install(self, now)
        self.write_council({
            "chair/claim.json": held("chair", "s1", "Chair"),
            "identity/ldap/claim.json": held("identity/ldap", "s2", "Alpha"),
            "identity/oidc/claim.json": held("identity/oidc", "s3", "Beta"),
            "rasci.json": {"work/a1": {"title": "A one", "status": "running", "worker": "Alpha", "prio": 1}, "work/b1": {"title": "B one", "status": "queued", "worker": "Beta", "prio": 9}},
            "agent-order.json": {"agents": ["Beta", "Alpha"], "set": "2026-12-15T00:00:00+00:00"},
        })
        members = [rules.Member(rules.agent_key(name), rules.AGENTS, score, now) for name, score in (("Alpha", 5), ("Beta", 1), ("Gamma", 7), ("Delta", 9), ("Eps", 3))]
        rules.BeltBook(self.state / "belts.json").write(rules.belts(members, {}, now), now, "")
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": {"s2": {"name": "Alpha", "status": BUSY, "statusUpdatedAt": int(now * 1000), "running": True}}}), encoding="utf-8")
        status, _, body = self.post_json("/api/asks/ran", {"event": "Stop", "session": "s2", "mode": {"mode": "guarded", "probe": "blocked", "isolation": "sandbox"}}, self.local())
        self.assertEqual(status, 200, body)
        base.land_orders(self)
        self.base = f"http://localhost:{self.port}/"

    def test_chromium_each_ring_of_the_agent_dialog_shows_its_tooltip_and_opens_its_own_menu(self):
        steps = []
        for width, height in SIZES:
            steps += [
                {"width": width, "height": height, "url": f"{self.base}?rings-{width}#agents/hierarchy", "wait": 1200, "probe": probe(TIPS), "shot": str(OUT / f"chromium-{width}-tooltip.png")},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(MENUS), "shot": str(OUT / f"chromium-{width}-ring-menu.png")},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(PICKS), "shot": None},
            ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-rings.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for at, (width, _) in enumerate(SIZES):
            tips, menus, picks = data["results"][3 * at : 3 * at + 3]
            with self.subTest(width=width):
                for found in (tips, menus, picks):
                    self.assertNotIn("error", found, found)
                self.assertEqual(tips["hits"], {"face": "face", "priority": "priority", "isolation": "isolation", "belt": "belt", "outside": tips["hits"]["outside"]}, tips)
                self.assertNotIn(tips["hits"]["outside"], RINGS, tips)
                self.assertEqual(tips["tips"], tips["own"], tips)
                shown = PRIORITY.fullmatch(tips["tips"]["priority"] or "")
                self.assertIsNotNone(shown, tips)
                self.assertEqual((tips["tips"]["isolation"], tips["tips"]["belt"], tips["elsewhere"]), (ISOLATION, BELT, 0), tips)
                self.assertEqual(menus["isolation"], [["share", [[MEASURED, False], [RAISE, False]]]], menus)
                [(group, rows)] = menus["priority"]
                profiles = [label for label, _ in rows[:-2]]
                self.assertEqual((group, labels(menus["priority"])[-2:]), ("object", ["Rank up", "Rank down"]), menus)
                self.assertIn("Normal", profiles, menus)
                self.assertEqual(len(profiles), int(shown["of"]), menus)
                self.assertEqual([label for label, tick in rows if tick], [profiles[int(shown["at"]) - 1]], menus)
                self.assertEqual(picks["signed"], [{"kind": "queue", "argv": ["priority", "set", "--agent", "Alpha", "--mode", picks["signed"][0]["argv"][-1]]}], picks)
                self.assertTrue(picks["ringed"] and picks["profileTip"].startswith(f"Priority {picks['profile']}, profile "), picks)
                moved = {"Rank up": ("#2", "#1", "rank 1 of 3"), "Rank down": ("#1", "#2", "rank 2 of 3")}[picks["word"]]
                self.assertEqual((picks["before"].split(" ")[0], (picks["after"] or "").split(" ")[0]), moved[:2], picks)
                self.assertTrue((picks["rankTip"] or "").endswith(moved[2]), picks)
                self.assertEqual(picks["shown"], BELT, picks)
                self.assertEqual(picks["beltMenu"], [["object", [*([belt, False] for belt in rules.BELTS), ["Score", True]]]], picks)
                self.assertEqual((picks["overridden"], picks["overrideTip"], picks["ringBelt"], picks["bandBelt"]), (OVERRIDE, OVERRIDE, "purple", "purple"), picks)
                self.assertIn(["Purple", True], picks["overrideMenu"][0][1], picks)
                self.assertIn(["Score", False], picks["overrideMenu"][0][1], picks)
                self.assertEqual(picks["cleared"], BELT, picks)
                self.assertTrue({"Copy name", "Priority"} <= set(labels(picks["outside"])), picks)
                self.assertFalse(RING_ONLY & set(labels(picks["outside"])), picks)
                self.assertEqual(picks["elsewhere"], 0, picks)
        self.assertEqual(self.snapshot()["agent_belts"]["Alpha"]["signed"], "")


if __name__ == "__main__":
    unittest.main()
