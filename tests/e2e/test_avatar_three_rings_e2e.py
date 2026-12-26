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
import test_home_dashboard_e2e as dash
from hub_case import HubCase
from kvb_orchestrator.presence import BUSY

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-310-rings-shots")))
SEED = """(async () => {
  await ViewStore.update("home.pins", () => @PINS@.map(([kind, id]) => ({kind, id, w: 4, h: 3})));
  return true;
})()"""
RINGS = """(async () => {@HELPERS@@HOME@
  await go("home");
  const keys = @PINS@.map(([kind, id]) => `${kind}:${id}`);
  await until(() => keys.every((key) => tile(key) && tile(key).querySelector(".avatar-rings")), 8000);
  await sleep(600);
  const look = (rings) => {
    const face = rings.querySelector(".avatar");
    const svg = face.querySelector("svg");
    const style = getComputedStyle(rings);
    const own = face.getBoundingClientRect();
    const outer = getComputedStyle(rings, "::before");
    const view = svg.getAttribute("viewBox").split(" ").map(Number);
    const back = svg.firstElementChild.getBoundingClientRect();
    return {
      priority: rings.dataset.priority, isolation: rings.dataset.isolation, tip: rings.dataset.tip || "",
      colours: ["--ring-priority", "--ring-isolation", "--ring-belt"].map((name) => style.getPropertyValue(name).trim()),
      ratio: parseFloat(outer.width) / own.width, square: view[2] === view[3], fills: Math.abs(svg.getBoundingClientRect().width - own.width) < 0.5,
      covers: back.left <= own.left + 0.5 && back.top <= own.top + 0.5 && back.right >= own.right - 0.5 && back.bottom >= own.bottom - 0.5, border: getComputedStyle(face).borderTopWidth,
    };
  };
  const opaque = (node) => {
    const pen = document.createElement("canvas").getContext("2d", {willReadFrequently: true});
    for (let at = node; at; at = at.parentElement) {
      pen.clearRect(0, 0, 1, 1);
      pen.fillStyle = getComputedStyle(at).backgroundColor;
      pen.fillRect(0, 0, 1, 1);
      const [red, green, blue, alpha] = pen.getImageData(0, 0, 1, 1).data;
      if (alpha === 255) {
        return [red, green, blue];
      }
    }
    return [255, 255, 255];
  };
  const surfaced = async (rings, size, shrink) => {
    const svg = rings.querySelector(".avatar svg").cloneNode(true);
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    const disc = svg.firstElementChild;
    while (shrink && disc.nextElementSibling) {
      disc.nextElementSibling.remove();
    }
    for (const name of ["r", "rx", "ry"].filter((one) => shrink && disc.hasAttribute(one))) {
      disc.setAttribute(name, "12");
    }
    const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)], {type: "image/svg+xml"}));
    const picture = new Image();
    picture.src = url;
    await picture.decode();
    URL.revokeObjectURL(url);
    const surface = opaque(rings.querySelector(".avatar"));
    const pen = Object.assign(document.createElement("canvas"), {width: size, height: size}).getContext("2d", {willReadFrequently: true});
    pen.fillStyle = `rgb(${surface.join(" ")})`;
    pen.fillRect(0, 0, size, size);
    pen.beginPath();
    pen.arc(size / 2, size / 2, size / 2, 0, 2 * Math.PI);
    pen.clip();
    pen.drawImage(picture, 0, 0, size, size);
    const pixels = pen.getImageData(0, 0, size, size).data;
    const reach = size / 2 - 1.5;
    return Array.from({length: 64}, (_, step) => {
      const angle = (step / 64) * 2 * Math.PI;
      const at = 4 * (Math.floor(size / 2 + reach * Math.sin(angle)) * size + Math.floor(size / 2 + reach * Math.cos(angle)));
      return surface.every((tone, channel) => pixels[at + channel] === tone);
    }).filter(Boolean).length;
  };
  const rim = async (rings) => {
    if (rings.querySelector(".avatar svg image")) {
      return null;
    }
    const counted = async (shrink) => Object.fromEntries(await Promise.all([26, 40, 52, 72].map(async (size) => [size, await surfaced(rings, size, shrink)])));
    return {kept: await counted(false), shrunk: await counted(true)};
  };
  const ringed = [...keys.map((key) => [key, tile(key).querySelector(".avatar-rings")]), ["operator", document.querySelector("#operator-avatar .avatar-rings")]];
  return {
    tiles: Object.fromEntries(keys.map((key) => [key, look(tile(key).querySelector(".avatar-rings"))])),
    operator: look(document.querySelector("#operator-avatar .avatar-rings")),
    rims: Object.fromEntries(await Promise.all(ringed.map(async ([name, rings]) => [name, await rim(rings)]))),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAvatarThreeRings(HubCase):
    seed = base.OrchestratorE2ECase.seed
    subagents = base.OrchestratorE2ECase.subagents
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.seed()
        now = time.time()
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": {"s1": {"name": "Skills session", "status": BUSY, "statusUpdatedAt": int(now * 1000), "running": True}}}), encoding="utf-8")
        status, _, body = self.post_json("/api/asks/ran", {"event": "Stop", "session": "s1", "mode": {"mode": "free", "probe": "writable", "isolation": "vm"}}, self.local())
        self.assertEqual(status, 200, body)
        humans = self.httpd.hub.humans
        self.inside = humans.add({"name": "Alma Inside", "github": "", "openproject": "", "matrix": "", "proof": None, "created_ts": now})["id"]
        self.outside = humans.add({"name": "Olaf Outside", "github": "", "openproject": "", "matrix": "", "proof": None, "created_ts": now})["id"]
        self.assertTrue(humans.keep_principal(self.inside, "internal", []))
        self.assertTrue(humans.keep_principal(self.outside, "external", []))
        self.pins = [["agent", "s1"], ["person", self.inside], ["person", self.outside]]

    def probe(self, template: str) -> str:
        return template.replace("@HELPERS@", base.HELPERS).replace("@HOME@", dash.HOME).replace("@PINS@", json.dumps(self.pins))

    def test_chromium_every_principal_wears_three_flush_rings_around_a_filled_face_at_two_widths(self):
        steps = [{"width": 1440, "height": 900, "url": f"{self.base}?seed#stream", "wait": 900, "probe": self.probe(SEED), "shot": None}]
        steps += [{"width": width, "height": 900, "url": f"{self.base}?{width}-rings#home", "wait": 1500, "probe": self.probe(RINGS), "shot": str(OUT / f"chromium-{width}-rings.png")} for width in (900, 1440)]
        data = self.drive(steps, None)
        (OUT / "chromium-rings.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for width, found in zip((900, 1440), data["results"][1:], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertFalse(found["wide"], found)
                looks = {**found["tiles"], "operator": found["operator"]}
                for name, look in looks.items():
                    with self.subTest(principal=name):
                        self.assertAlmostEqual(look["ratio"], 1.6, delta=0.02, msg=look)
                        self.assertEqual((look["square"], look["fills"], look["covers"], look["border"]), (True, True, True, "0px"), look)
                        self.assertTrue(all(look["colours"]), look)
                agent, inside, outside = (found["tiles"][f"{kind}:{key}"] for kind, key in self.pins)
                for look in (agent, inside, outside):
                    self.assertRegex(look["tip"], r"^Priority: \w+ · Isolation: .+ · Belt: ", look)
                self.assertEqual((agent["isolation"], agent["colours"][1]), ("vm", "#e6c229"), agent)
                self.assertEqual((inside["priority"], inside["isolation"], inside["colours"][0]), ("normal", "unknown", "#fff"), inside)
                self.assertEqual(outside["isolation"], "external", outside)
                self.assertNotEqual(outside["colours"][1], inside["colours"][1], outside)
                self.assertEqual((found["operator"]["priority"], found["operator"]["colours"][0]), ("absolute", "#d4a017"), found["operator"])
                rims = {name: rim for name, rim in found["rims"].items() if rim}
                self.assertIn("agent:s1", rims, found["rims"])
                for name, rim in rims.items():
                    with self.subTest(principal=name, rim="drawn"):
                        self.assertEqual(rim["kept"], {"26": 0, "40": 0, "52": 0, "72": 0}, rim)
                    with self.subTest(principal=name, rim="negative control: backing disc shrunk"):
                        self.assertTrue(all(count > 0 for count in rim["shrunk"].values()), rim)


if __name__ == "__main__":
    unittest.main()
