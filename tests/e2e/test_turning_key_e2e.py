from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import test_match_release_card_e2e as deck
import test_release_card_states_e2e as states
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-222-turning-key-shots")))
CALM = [{"name": "prefers-reduced-motion", "value": "reduce"}]
LABEL = "Waiting for your passkey"
PROBE = """(async () => {@HELPERS@@CARD@@STEPS@
  if (!(await until(() => card(), 10000)) || !(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "D", shiftKey: true, bubbles: true, cancelable: true}));
  await rest();
  const button = () => document.querySelector("#main .match-release");
  button().click();
  const spin = (node) => node ? node.getAnimations().filter((one) => one.playState === "running").map((one) => one.animationName) : [];
  const looks = (node) => ({shown: node.innerText.trim(), aria: node.getAttribute("aria-label"), tip: node.dataset.tip || node.title, animations: spin(node.querySelector(".turning-key"))});
  return need("the turning key on the button and on every row", () => {
    const [front, chips] = [looks(button()), all("#main .match-release-card .match-release-state").map(looks)];
    return button().dataset.state === "key" && chips.length && [front, ...chips].every((one) => one.animations.length) && {state: button().dataset.state, button: front, chips};
  });
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTurningKey(deck.ReleaseDeck):
    def run_step(self, name: str, media: list[dict]) -> dict:
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"{self.base}?{name}#tasks/match", "probe": deck.probe(PROBE), "shot": str(OUT / f"chromium-{name}.png"), "media": media}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=states.DELAYED)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["state"], "key", found)
        return found

    def assert_key_only(self, found: dict, animation: str):
        for looks in [found["button"], *found["chips"]]:
            self.assertEqual(looks["shown"], "", found)
            self.assertEqual(looks["aria"], LABEL, found)
            self.assertTrue(looks["tip"].startswith(LABEL), found)
            self.assertEqual(looks["animations"], [animation], found)
        self.assertTrue(found["chips"], found)

    def test_chromium_turns_the_key_without_text_on_the_button_and_every_row(self):
        self.assert_key_only(self.run_step("turning-key", []), "turning-key")

    def test_chromium_pulses_the_key_under_reduced_motion(self):
        self.assert_key_only(self.run_step("turning-key-calm", CALM), "turning-key-pulse")


if __name__ == "__main__":
    unittest.main()
