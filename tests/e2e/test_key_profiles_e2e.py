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

import _probe_files as probe_files
import hub_e2e_kit as base
import test_match_release_card_e2e as deck
import test_match_review_e2e as matched
from hub_case import HubCase
from hub_e2e_browser import needs_chromium

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-344-profiles-shots")))
SIZE = {"width": 1366, "height": 768}
PROBE = """(async () => {@HELPERS@
  const row = (id) => document.querySelector(`#main .keymap-action[data-action="${id}"]`);
  const chips = async (id) => {
    const found = await untilPaged(() => row(id), 15000);
    return found ? all(".keymap-chip", found).map((chip) => chip.dataset.key) : null;
  };
  const press = (key, mods = {}) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true, ...mods}));
  const sheetKeys = async () => {
    press("?", {shiftKey: true});
    const dd = await until(() => all("#sheet dd").find((node) => text(node).startsWith("Accept the front card")), 3000);
    const keys = dd ? text(dd.previousElementSibling) : null;
    press("Escape");
    await rest();
    return keys;
  };
  const profile = (id) => document.querySelector(`#sheet [role="tabpanel"][data-tab="controls"] .keyprofile[data-profile="${id}"] .keyprofile-on`);
  const steer = async () => {
    document.querySelector("#main .keymap-profiles").click();
    return until(() => profile("right"), 3000);
  };
  const flip = async (id) => {
    await steer();
    profile(id).click();
    await rest();
    const clashes = Boolean(document.querySelector("#sheet .keyprofile-clashes"));
    press("Escape");
    await rest();
    return clashes;
  };
  if (!(await untilPaged(() => row("match-accept"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const accept = () => row("match-accept");
  const profileChip = {removable: Boolean(accept().querySelector('.keymap-chip[data-key="k"] .keymap-remove')), marked: accept().querySelector('.keymap-chip[data-key="k"]').dataset.profile, own: Boolean(accept().querySelector('.keymap-chip[data-key="d"] .keymap-remove'))};
  const before = {chips: await chips("match-accept"), sheet: await sheetKeys(), github: await chips("match-github")};
  await steer();
  const switches = ["standard", "left", "right", "xbox360"].map((id) => profile(id).checked);
  const tab = document.querySelector('#sheet .settings-tab[aria-selected="true"]').textContent;
  press("Escape");
  await rest();
  await flip("right");
  const off = {chips: await chips("match-accept"), sheet: await sheetKeys(), github: await chips("match-github"), kept: JSON.parse(localStorage.getItem("kvb-orchestrator.key-profiles")).active};
  (await untilPaged(() => row("match-accept"), 15000)).querySelector(".keymap-add").click();
  press("j");
  await rest();
  const rebound = {chips: await chips("match-accept"), sheet: await sheetKeys()};
  (await untilPaged(() => row("match-reject"), 15000)).querySelector(".keymap-add").click();
  press("j");
  await rest();
  const clash = {note: text(document.querySelector("#main .keymap-note")), reject: await chips("match-reject"), accept: await chips("match-accept")};
  const clashes = await flip("right");
  const on = {chips: await chips("match-accept"), sheet: await sheetKeys(), clashes};
  return {switches, tab, profileChip, before, off, rebound, clash, on};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestKeyProfilesE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_chromium_switches_the_right_mirror_and_shows_a_rebound_accept_in_the_help_sheet(self):
        OUT.mkdir(parents=True, exist_ok=True)
        step = {**SIZE, "url": f"http://localhost:{self.port}/#rules/keys", "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-profiles.png")}
        data = self.drive([step], self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-1366-profiles.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        result = data["results"][0]
        self.assertNotIn("error", result, result)
        self.assertEqual((result["switches"], result["tab"]), ([True, True, True, False], "Controls"))
        self.assertEqual(result["profileChip"], {"removable": False, "marked": "true", "own": True})
        self.assertEqual((result["before"]["chips"], result["before"]["sheet"], result["before"]["github"]), (["d", "k"], "D or K", ["Shift+o"]))
        self.assertEqual((result["off"]["chips"], result["off"]["sheet"], result["off"]["github"]), (["d"], "D", ["o"]))
        self.assertEqual(result["off"]["kept"], ["standard", "left"])
        self.assertEqual((result["rebound"]["chips"], result["rebound"]["sheet"]), (["d", "j"], "D or J"))
        self.assertIn("Accept the front card", result["clash"]["note"])
        self.assertEqual((result["clash"]["reject"], result["clash"]["accept"]), (["a"], ["d", "j"]))
        self.assertEqual((result["on"]["chips"], result["on"]["sheet"], result["on"]["clashes"]), (["d", "j", "k"], "D or J or K", False))


@needs_chromium
class TestReboundAcceptE2E(deck.ReleaseDeck):
    def test_chromium_a_key_bound_to_accept_in_the_controls_tab_accepts_the_front_card_and_did_nothing_before(self):
        source = probe_files.source("rebound_accept")
        probe = f"(async () => {{{base.HELPERS}{matched.CARD}{deck.STEPS}return ({source})({json.dumps({'pressed': 'j'})}, {{card, key, screenShown, text, until, untilPaged, walkCard}});}})()"
        step = {**SIZE, "url": f"{self.base}?rebound#tasks/match", "probe": probe, "shot": str(OUT / "chromium-1366-rebound.png")}
        OUT.mkdir(parents=True, exist_ok=True)
        found = self.drive([step], self.authenticator(), init=deck.INIT)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["before"]["front"], found["before"]["ring"]), (found["before"]["id"], None), found)
        self.assertTrue(found["bound"], found)
        self.assertEqual((found["after"]["id"], found["after"]["ring"]), (found["before"]["id"], "accepted"), found)
        self.assertNotEqual(found["after"]["front"], found["after"]["id"], found)


if __name__ == "__main__":
    unittest.main()
