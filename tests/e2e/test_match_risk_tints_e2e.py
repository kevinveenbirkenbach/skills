from __future__ import annotations

import hashlib
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_never_missing_e2e as missing
from hub_case import HubCase
from kvb_orchestrator import callers

CHROMIUM = shutil.which("chromium")
SHOTS = base.OUT / "match-risk-tints-shots"
SIZES = ((1920, 1080), (390, 844))
SUDO, SUDO_PIN, PLAIN = "operator:operator/sudo", "operator:operator/sudopin", "operator:operator/plain"
CONTRAST = 4.5
HOLD_MS = 1000
PAINT = """
  const clearBinds = async () => {
    for (let round = 0; round < 6 && card() && card().dataset.card.startsWith("bind:"); round += 1) {
      const was = card().dataset.card;
      document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "a", bubbles: true, cancelable: true}));
      await until(() => !card() || card().dataset.card !== was, 5000);
      await rest();
    }
  };
  const go = async (id) => {
    await clearBinds();
    const token = await until(() => document.querySelector(`#main .match-deck-token[data-card="${id}"]`), 15000);
    if (token) {
      token.click();
    }
    return until(() => card() && card().dataset.card === id && card(), 8000);
  };
  const rgba = (value) => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const context = canvas.getContext("2d", {willReadFrequently: true});
    context.fillStyle = value;
    context.fillRect(0, 0, 1, 1);
    return [...context.getImageData(0, 0, 1, 1).data];
  };
  const lum = ([r, g, b]) => [r, g, b].map((v) => v / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  const contrast = (a, b) => {
    const [hi, lo] = [lum(rgba(a)), lum(rgba(b))].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };
  const paint = (id) => {
    const front = card();
    const style = getComputedStyle(front);
    const label = front.querySelector(".match-risk-label");
    const mark = front.querySelector(".match-sudo-word");
    const token = document.querySelector(`#main .match-deck-token[data-card="${id}"]`);
    return {
      id, front: front.dataset.card, risk: front.dataset.risk || null, bg: style.backgroundColor, color: style.color, bgAlpha: rgba(style.backgroundColor)[3],
      border: {left: style.borderLeftWidth, bottom: style.borderBottomWidth, colorLeft: style.borderLeftColor, colorBottom: style.borderBottomColor},
      shadow: style.boxShadow, label: label ? text(label) : null, labelBorder: label ? getComputedStyle(label).borderColor : null,
      body: contrast(style.color, style.backgroundColor), labelContrast: label ? contrast(getComputedStyle(label).color, getComputedStyle(label).backgroundColor) : null,
      marks: all(".match-sudo-word", front).map(text), markContrast: mark ? contrast(getComputedStyle(mark).color, getComputedStyle(mark).backgroundColor) : null,
      words: (text(front.querySelector(".match-command-box")) || "").split("sudo").length - 1,
      rail: token ? getComputedStyle(token).boxShadow : null, wide: document.documentElement.scrollWidth > innerWidth + 1,
    };
  };
"""
TINTS = """(async () => {@HELPERS@@CARD@@PAINT@
  await screenShown(8000);
  const out = {};
  if (!(await until(() => card() && card().dataset.card.startsWith("bind:") && card(), 10000))) {
    return {error: "no bind card in front", front: card() && card().dataset.card};
  }
  await rest();
  out.bind = paint(card().dataset.card);
  for (const [name, id] of [["sudo", "@SUDO@"], ["pin", "@PIN@"], ["plain", "@PLAIN@"]]) {
    if (!(await go(id))) {
      return {error: `${name} never came to the front`, front: card() && card().dataset.card};
    }
    await rest();
    out[name] = paint(id);
  }
  return out;
})()"""
SHOW = """(async () => {@HELPERS@@CARD@@PAINT@
  await screenShown(8000);
  if ("@ID@" === "bind") {
    await until(() => card() && card().dataset.card.startsWith("bind:") && card(), 10000);
    await rest();
    return paint(card().dataset.card);
  }
  await go("@ID@");
  await rest();
  return paint("@ID@");
})()"""
SHORT = """(async () => {@HELPERS@@CARD@@PAINT@
  await screenShown(8000);
  const out = {id: "@ID@"};
  await go("@ID@");
  await rest();
  const accept = () => card().closest(".match-stack").querySelector(".match-accept");
  const done = () => all(`#main .match-deck-token[data-card="@ID@"][data-ring="accepted"]`).length;
  const face = () => getComputedStyle(accept().querySelector(".match-act-face"), "::after").animationName;
  out.idle = face();
  accept().dispatchEvent(new PointerEvent("pointerdown", {button: 0, bubbles: true}));
  await dwell(300, "a press far shorter than the hold of 1 s");
  out.pressing = [accept().dataset.holding || null, face()];
  accept().dispatchEvent(new PointerEvent("pointerup", {button: 0, bubbles: true}));
  accept().click();
  await dwell(1400, "a press still held would have run the accept after 1 s");
  out.afterClick = [card() && card().dataset.card, done()];
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "d", bubbles: true, cancelable: true}));
  await dwell(300, "a press far shorter than the hold of 1 s");
  out.keying = [accept().dataset.holding || null, face()];
  document.body.dispatchEvent(new KeyboardEvent("keyup", {key: "d", bubbles: true}));
  await dwell(1400, "a press still held would have run the accept after 1 s");
  out.afterKey = [card() && card().dataset.card, done()];
  out.released = accept().dataset.holding || null;
  return out;
})()"""
HOLD = """(async () => {@HELPERS@@CARD@@PAINT@
  await screenShown(8000);
  const out = {id: "@ID@"};
  await go("@ID@");
  await rest();
  const accept = () => card().closest(".match-stack").querySelector(".match-accept");
  const done = () => all(`#main .match-deck-token[data-card="@ID@"][data-ring="accepted"]`).length;
  if ("@HOW@" === "pointer") {
    accept().dispatchEvent(new PointerEvent("pointerdown", {button: 0, bubbles: true}));
  } else {
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "d", bubbles: true, cancelable: true}));
  }
  await dwell(@HOLD@, "the accept runs once the press was held for 1 s");
  out.accepted = await until(() => done() > 0, 3000) !== null;
  await rest();
  out.count = done();
  out.front = card() && card().dataset.card;
  document.body.dispatchEvent(new KeyboardEvent("keyup", {key: "d", bubbles: true}));
  return out;
})()"""
CALM = """(async () => {@HELPERS@@CARD@@PAINT@
  await screenShown(8000);
  await go("@ID@");
  await rest();
  const before = card().dataset.card;
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "d", bubbles: true, cancelable: true}));
  await painted(2);
  document.body.dispatchEvent(new KeyboardEvent("keyup", {key: "d", bubbles: true}));
  await until(() => card() && card().dataset.card !== before, 2500);
  return {before, after: card() && card().dataset.card, accepted: all(`#main .match-deck-token[data-card="@ID@"][data-ring="accepted"]`).length};
})()"""


CARD = """
  const card = () => document.querySelector("#main .match-deck > .match-card.front");
"""


def probe(template: str, **values: str) -> str:
    """Args:
        template: one of the probes above.
        values: what its @NAME@ marks stand for.

    Returns:
        The probe with the shared helpers and the values filled in.
    """
    found = template.replace("@HELPERS@", base.HELPERS).replace("@CARD@", CARD).replace("@PAINT@", PAINT)
    for key, value in values.items():
        found = found.replace(f"@{key}@", value)
    return found


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestMatchRiskTints(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    proxy = missing.TestMatchNeverMissing.proxy
    relayed = missing.TestMatchNeverMissing.relayed
    asking = missing.TestMatchNeverMissing.asking

    def setUp(self):
        super().setUp()
        SHOTS.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills session")
        self.keys = [callers.shown(self.asking(name).public()) for name in ("Skills 2.0", "Stage 2.0")]
        script = self.outside / "root.sh"
        text = "#!/bin/bash\nsudo systemctl restart nginx\necho pseudo\n"
        script.write_text(text, encoding="utf-8")
        pinned = f"/usr/bin/python3.14 -I /opt/skills/pins.py run --pin {script} {hashlib.sha256(text.encode()).hexdigest()} -- bash {script}"
        row = {"workdir": str(self.outside), "description": "why", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        commands = {"operator/sudo": "sudo systemctl restart nginx", "operator/sudopin": pinned, "operator/plain": "echo pseudo"}
        self.write_council({"rasci.json": {task: {**row, "title": command} for task, command in commands.items()}})

    def cards_of(self) -> dict[str, str]:
        return {"SUDO": SUDO, "PIN": SUDO_PIN, "PLAIN": PLAIN}

    def at(self, size: tuple[int, int], query: str, probed: str, shot: str | None = None) -> dict:
        width, height = size
        url = f"http://localhost:{self.port}/?{query}#tasks/match" if query else None
        return {"width": width, "height": height, "url": url, "probe": probed, "shot": shot}

    def check_card(self, found: dict, risk: str | None, label: str | None, size: tuple[int, int]) -> None:
        """Args:
            found: paint() of one card.
            risk: bind, sudo or None for a plain card.
            label: the head label it must show, None for none.
            size: the viewport, for the failure message.
        """
        self.assertEqual((found["risk"], found["label"], found["wide"]), (risk, label, False), (size, found))
        if risk is None:
            self.assertEqual((found["rail"], found["marks"]), ("none", []), (size, found))
            self.assertNotEqual(found["border"]["left"], "2px", (size, found))
            self.assertNotIn("inset", found["shadow"], (size, found))
            return
        self.assertEqual((found["border"]["left"], found["border"]["bottom"]), ("2px", "2px"), (size, found))
        self.assertEqual(found["border"]["colorLeft"], found["border"]["colorBottom"], (size, found))
        self.assertEqual(found["labelBorder"], found["border"]["colorLeft"], (size, found))
        self.assertIn("inset", found["shadow"], (size, found))
        self.assertIn("0px 0px 12px 2px", found["shadow"], (size, found))
        self.assertTrue(found["rail"].startswith(found["border"]["colorLeft"]) and "3px" in found["rail"], (size, found))
        self.assertGreaterEqual(found["body"], CONTRAST, (size, found))
        self.assertGreaterEqual(found["labelContrast"], CONTRAST, (size, found))

    def test_chromium_cards_show_tint_edge_glow_label_marks_and_rail_ring_on_a_desktop(self):
        self.tints(SIZES[:1])

    def test_chromium_cards_show_tint_edge_glow_label_marks_and_rail_ring_on_a_phone(self):
        self.tints(SIZES[1:])

    def tints(self, sizes: tuple[tuple[int, int], ...]) -> None:
        steps = [self.at(size, f"392-tints-{size[0]}", probe(TINTS, **self.cards_of()), None) for size in sizes]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for size, found in zip(sizes, data["results"], strict=True):
            self.assertNotIn("error", found, found)
            bind, sudo, pin, plain = (found[name] for name in ("bind", "sudo", "pin", "plain"))
            self.check_card(bind, "bind", "🔐 Signing", size)
            self.check_card(sudo, "sudo", "⚠ sudo: runs as root", size)
            self.check_card(pin, "sudo", "⚠ sudo: runs as root", size)
            self.check_card(plain, None, None, size)
            self.assertNotEqual(bind["bg"], sudo["bg"], (size, found))
            self.assertNotEqual(bind["bg"], plain["bg"], (size, found))
            self.assertNotEqual(sudo["bg"], plain["bg"], (size, found))
            self.assertNotEqual(bind["border"]["colorLeft"], sudo["border"]["colorLeft"], (size, found))
            self.assertEqual((sudo["marks"], sudo["words"]), (["sudo"], 1), (size, sudo))
            self.assertGreaterEqual(sudo["markContrast"], CONTRAST, (size, sudo))
            self.assertEqual(set(pin["marks"]) - {"sudo"}, set(), (size, pin))

    def test_chromium_the_screenshots_of_a_bind_and_a_sudo_card(self):
        size = SIZES[0]
        steps = [
            self.at(size, "392-shots", probe(SHOW, ID="bind"), str(SHOTS / "req392-bind.png")),
            self.at(size, "", probe(SHOW, ID=SUDO), str(SHOTS / "req392-sudo.png")),
        ]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.assertEqual([found["risk"] for found in data["results"]], ["bind", "sudo"], data["results"])

    def test_chromium_a_short_press_or_key_runs_a_sudo_card_nothing_and_a_one_second_hold_runs_it_once(self):
        size = SIZES[0]
        short = self.at(size, "392-short", probe(SHORT, ID=SUDO))
        pointer = self.at(size, "", probe(HOLD, ID=SUDO, HOW="pointer", HOLD=str(HOLD_MS + 400)))
        keyed = self.at(size, "392-key", probe(HOLD, ID=SUDO_PIN, HOW="key", HOLD=str(HOLD_MS + 400)))
        calm = self.at(size, "392-plain", probe(CALM, ID=PLAIN))
        data = self.drive([short, pointer, keyed, calm], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        shortened, pressed, keyed, plain = data["results"]
        self.assertEqual(shortened["idle"], "none", shortened)
        self.assertEqual((shortened["pressing"][0], shortened["pressing"][1]), ("true", "match-hold-fill"), shortened)
        self.assertEqual((shortened["afterClick"], shortened["keying"][0], shortened["keying"][1]), ([SUDO, 0], "true", "match-hold-fill"), shortened)
        self.assertEqual((shortened["afterKey"], shortened["released"]), ([SUDO, 0], None), shortened)
        self.assertEqual((pressed["accepted"], pressed["count"]), (True, 1), pressed)
        self.assertNotEqual(pressed["front"], SUDO, pressed)
        self.assertEqual((keyed["accepted"], keyed["count"]), (True, 1), keyed)
        self.assertNotEqual(keyed["front"], SUDO_PIN, keyed)
        self.assertEqual((plain["accepted"], plain["after"] != plain["before"]), (1, True), plain)


if __name__ == "__main__":
    unittest.main()
