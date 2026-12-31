from __future__ import annotations

import json
import unittest

import _probe_files as probe_files
import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots

BUILDINGS = {
    "match-office": "Match office", "kanban-hall": "Kanban hall", "queue-shipyard": "Queue shipyard", "radio-tower": "Radio tower", "archive": "Archive", "vault": "Vault",
    "ci-lighthouse": "CI lighthouse", "guest-pier": "Guest pier", "engine-room": "Engine room entrance", "break-room": "Break room", "bunkhouse": "Bunkhouse",
    "design-office": "Design office", "goods-entrance": "Goods entrance",
}
OPENS = {
    "match-office": "#tasks/match", "kanban-hall": "#tasks/board", "queue-shipyard": "#tasks/queue", "radio-tower": "#radio", "archive": "#stream/audit", "vault": "#leaks",
    "guest-pier": "#agents/orbit", "engine-room": "engine-room", "break-room": "#agents/orbit", "bunkhouse": "#agents/orbit",
}
READS = {"match-office": "2 open Match cards", "kanban-hall": "Waiting 2 · Running 2 · Done 1", "vault": "release key · 0 open credential leaks"}
ROOM = "archive"
CHIP = "ANGLE (AMD, Radeon Pro W5500)"
KEPT = ["kvb-orchestrator.galaxy-quality"]


@needs_chromium
class TestHarbourGalaxyCitadel(base.OrchestratorE2ECase):
    def test_the_first_visit_shows_the_citadel_whose_buildings_open_their_pages_and_one_is_entered_and_left_at_its_door(self):
        out = shots("hub-396-citadel-shots")
        out.mkdir(parents=True, exist_ok=True)
        probe = f"(async () => {{{base.HELPERS}return ({probe_files.source('galaxy_citadel')})({json.dumps({'room': ROOM, 'kept': KEPT})}, {{all, screenShown, until, rest}});}})()"
        data = self.drive([{"width": 1366, "height": 768, "url": f"{self.base}?396-citadel#harbour/galaxy", "probe": probe, "shot": str(out / "chromium-citadel.png")}], None,
                          init=f"() => ({probe_files.source('named_chip')})({json.dumps(CHIP)})")
        (out / "chromium-citadel.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["first"]["stored"], found["first"]["level"]), ([], "z0"), found["first"])
        self.assertLess(max(abs(way) for way in found["first"]["middle"]), 2, found["first"])
        self.assertEqual(sorted(name for name, _, _ in found["buildings"]), sorted(BUILDINGS), found["buildings"])
        for name, label, reachable in found["buildings"]:
            with self.subTest(building=name):
                self.assertTrue(reachable)
                self.assertRegex(label, f"^{BUILDINGS[name]} · .+")
        labels = {name: label for name, label, _ in found["buildings"]}
        self.assertEqual({name: labels[name].removeprefix(f"{BUILDINGS[name]} · ") for name in READS}, READS)
        self.assertEqual({name: found["opened"][name] for name in OPENS}, OPENS)
        self.assertEqual((found["inside"]["level"], found["inside"]["building"], set(found["inside"]["objects"])), ("z3", ROOM, {"object"}), found["inside"])
        self.assertEqual((found["outside"]["level"], found["outside"]["building"]), ("z2", ""), found["outside"])
        self.assertLess(abs(found["outside"]["aside"]), 2, found["outside"])


if __name__ == "__main__":
    unittest.main()
