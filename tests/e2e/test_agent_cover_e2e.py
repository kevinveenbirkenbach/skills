from __future__ import annotations

import json
import os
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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "agent-cover-shots")))
ROWS = (".agent-name-row", ".agent-sub", ".agent-rank-row", ".agent-flow", ".agent-offices", ".agent-tabs")
COVER = """(async () => {@HELPERS@
  const signs = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      signs.push(JSON.parse(init.body).items);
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
  const cover = await until(() => document.getElementById("popup").open && document.querySelector("#popup .agent-cover"), 6000);
  if (!cover) {
    return {error: "no agent cover"};
  }
  const band = cover.querySelector(".agent-band");
  await until(() => band.dataset.belt, 6000);
  await rest();
  const box = cover.closest(".popup-box");
  const [frame, edge] = [box.getBoundingClientRect(), band.getBoundingClientRect()];
  const face = cover.querySelector(".agent-cover-face .avatar[data-face]");
  const rings = face.closest(".avatar-rings");
  const disc = face.getBoundingClientRect();
  const reach = parseFloat(getComputedStyle(rings, "::before").height) / 2;
  const centre = {x: disc.left + disc.width / 2, y: disc.top + disc.height / 2};
  const swatch = document.body.appendChild(document.createElement("span"));
  swatch.style.color = getComputedStyle(rings).getPropertyValue("--ring-belt").trim();
  const expected = getComputedStyle(swatch).color;
  swatch.remove();
  const actions = [...band.querySelectorAll("button")].map((node) => node.getBoundingClientRect());
  const tops = @ROWS@.map((selector) => box.querySelector(selector).getBoundingClientRect().top);
  const rank = () => text(cover.querySelector("[data-agent-rank]"));
  const before = rank();
  const step = before.startsWith("#1 ") ? "Down one rank" : "Up one rank";
  cover.querySelector(`.agent-rank-step[aria-label="${step}"]`).click();
  const after = await until(() => rank() !== before && !rank().includes("not signed") && rank(), 10000);
  const menu = cover.querySelector(".agent-profile");
  menu.querySelector("summary").click();
  const modes = () => [...menu.querySelectorAll(".menu-box button[data-mode]")];
  await until(() => modes().length, 4000);
  const listed = modes().map((node) => node.dataset.mode);
  const pick = modes().find((node) => node.getAttribute("aria-current") !== "true");
  const picked = pick ? pick.dataset.mode : null;
  if (pick) {
    pick.click();
  }
  const ring = () => cover.querySelector(".agent-cover-face .avatar-rings");
  const ringed = Boolean(picked && (await until(() => ring() && ring().dataset.priority === picked, 10000)));
  return {
    listed, picked, ringed, signed: signs.length ? signs[signs.length - 1] : null,
    belt: band.dataset.belt, ringBelt: rings.dataset.belt || null, colour: getComputedStyle(band).backgroundColor, expected,
    onEdge: Math.abs(centre.y - edge.bottom) <= 1 && Math.abs(centre.x - (edge.left + edge.width / 2)) <= 1,
    inside: centre.y - reach >= frame.top - 1 && centre.x - reach >= frame.left - 1 && centre.x + reach <= frame.right + 1,
    actions: actions.length, inBand: actions.every((one) => one.top >= edge.top - 1 && one.bottom <= edge.bottom + 1 && one.left >= edge.left + edge.width / 2 && one.right <= edge.right + 1),
    rightEnd: Math.round(edge.right - Math.max(...actions.map((one) => one.right))),
    ordered: tops.every((top, at) => at === 0 || top > tops[at - 1]),
    step, before, after: after || rank(),
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentCoverE2E(HubCase):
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
        members = [rules.Member(rules.agent_key("Alpha"), rules.AGENTS, 5, now), rules.Member(rules.agent_key("Beta"), rules.AGENTS, 1, now)]
        rules.BeltBook(self.state / "belts.json").write(rules.belts(members, {}, now), now, "")
        base.land_orders(self)
        self.base = f"http://localhost:{self.port}/"

    def test_chromium_the_agent_dialog_opens_on_a_belt_band_with_the_avatar_on_its_edge_the_actions_in_it_and_the_steps_move_the_rank(self):
        sizes = ((1366, 900), (390, 844))
        probe = COVER.replace("@HELPERS@", base.HELPERS).replace("@ROWS@", json.dumps(ROWS))
        steps = [{"width": width, "height": height, "url": f"{self.base}?cover-{width}#agents/hierarchy", "probe": probe, "shot": str(OUT / f"chromium-{width}-cover.png")}
                 for width, height in sizes]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-cover.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.assertEqual([found.get("step") for found in data["results"]], ["Up one rank", "Down one rank"], data["results"])
        for (width, _), found in zip(sizes, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertTrue(found["belt"] and found["belt"] == found["ringBelt"], found)
                self.assertEqual(found["colour"], found["expected"], found)
                self.assertTrue(found["onEdge"] and found["inside"], found)
                self.assertEqual((found["actions"], found["inBand"]), (4, True), found)
                self.assertLessEqual(found["rightEnd"], 12, found)
                self.assertTrue(found["ordered"], found)
                before, after = (found[key].split(" of ") for key in ("before", "after"))
                moved = {"Up one rank": ("#2", "#1"), "Down one rank": ("#1", "#2")}[found["step"]]
                self.assertEqual((before[0], after[0], before[1] == after[1]), (*moved, True), found)
                self.assertIn("normal", found["listed"], found)
                self.assertGreaterEqual(len(found["listed"]), 3, found)
                self.assertEqual(found["signed"], [{"kind": "queue", "argv": ["priority", "set", "--agent", "Alpha", "--mode", found["picked"]]}], found)
                self.assertTrue(found["ringed"], found)


if __name__ == "__main__":
    unittest.main()
