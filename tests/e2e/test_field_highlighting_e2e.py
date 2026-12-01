"""Requirement 109 in Chromium: the radio composer marks one token per state of decision 2 behind its native textarea."""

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

import hub_e2e_kit as base
from hub_e2e_kit import HELPERS, OUT
from hub_e2e_radio import SPOT_OPEN
from kvb_orchestrator.presence import SNAPSHOT
from kvb_orchestrator.skillindex import SKILLS_INDEX

SNAPSHOT_SKEW = 30
SKILLS = [
    {"name": "kvb-check-gate", "description": "Prove 90/5", "source": "~/.claude/skills"},
    {"name": "kvb-old-gate", "description": "", "source": "~/.claude/skills", "successor": "kvb-check-gate"},
]
TOKENS = [
    ("/kvb-check-gate", "hl-skill-valid"),
    ("/kvb-old-gate", "hl-skill-renamed"),
    ("/no-such-skill", "hl-skill-unknown"),
    ("@s1", "hl-agent-live"),
    ("@s4", "hl-agent-suspended"),
    ("@s5", "hl-agent-offline"),
    ("@nobody", "hl-agent-unknown"),
    ("#work/feature", "hl-task-running"),
    ("#work/waiting", "hl-task-queued"),
    ("#work/docs", "hl-task-blocked"),
    ("#work/old", "hl-task-done"),
    ("#work/dropped", "hl-task-stopped"),
    ("#work/none", "hl-task-unknown"),
]
LINES = {
    "hl-skill-valid": ("none", True), "hl-skill-renamed": ("dashed", False), "hl-skill-unknown": ("wavy", False),
    "hl-agent-live": ("none", True), "hl-agent-suspended": ("dotted", False), "hl-agent-offline": ("dashed", False), "hl-agent-unknown": ("wavy", False),
    "hl-task-running": ("none", True), "hl-task-queued": ("none", False), "hl-task-blocked": ("dotted", False), "hl-task-done": ("line-through", False),
    "hl-task-stopped": ("dashed", False), "hl-task-unknown": ("wavy", False),
}
MARKS = """(async () => {@HELPERS@@SPOT_OPEN@
  const form = spot ? await until(() => spot.querySelector("form.composer"), 15000) : null;
  if (!form) {
    return {error: "no composer"};
  }
  const field = form.querySelector("textarea[data-skills]");
  const words = @WORDS@;
  field.focus();
  document.execCommand("insertText", false, words.join(" "));
  const mirror = () => field.previousElementSibling && field.previousElementSibling.classList.contains("field-marks") ? field.previousElementSibling : null;
  await until(() => mirror() && all(".field-mark", mirror()).length === words.length, 8000);
  const box = mirror();
  if (!box) {
    return {error: "no mirror", value: field.value};
  }
  const look = (node) => {
    const style = getComputedStyle(node);
    const line = style.textDecorationLine.includes("line-through") ? "line-through" : style.textDecorationLine.includes("underline") ? style.textDecorationStyle : "none";
    return [line, style.backgroundColor !== "rgba(0, 0, 0, 0)" && style.backgroundColor !== "transparent"];
  };
  const marks = all(".field-mark", box).map((node) => [node.textContent, [...node.classList].find((name) => name.startsWith("hl-")), look(node), node.title]);
  const fieldBox = field.getBoundingClientRect();
  const mirrorBox = box.getBoundingClientRect();
  const placed = {framed: box.parentElement.classList.contains("mic-frame"), behind: getComputedStyle(box).pointerEvents === "none",
    left: Math.round(mirrorBox.left - fieldBox.left - field.clientLeft), top: Math.round(mirrorBox.top - fieldBox.top - field.clientTop), width: Math.round(mirrorBox.width - field.clientWidth)};
  const renamed = all(".field-mark", box).find((node) => node.classList.contains("hl-skill-renamed"));
  const at = (node) => {
    const rect = node.getBoundingClientRect();
    return {clientX: rect.left + rect.width / 2, clientY: rect.top + rect.height / 2, pointerType: "mouse", bubbles: true};
  };
  field.dispatchEvent(new PointerEvent("pointermove", at(renamed)));
  const tooltip = field.title;
  const popup = document.getElementById("popup");
  const live = all(".field-mark", box).find((node) => node.classList.contains("hl-agent-live"));
  field.dispatchEvent(new PointerEvent("pointermove", at(live)));
  const menu = await until(() => popup.open && popup.getAttribute("aria-label"), 3000);
  const kept = document.activeElement === field;
  const close = popup.querySelector('button[aria-label="Close"]');
  if (close) {
    close.click();
  }
  field.dispatchEvent(new PointerEvent("pointerleave", {bubbles: true}));
  field.focus();
  field.setSelectionRange(field.value.length, field.value.length);
  document.execCommand("insertText", false, "\\n" + "line\\n".repeat(30) + "#work/old");
  await sleep(300);
  field.scrollTop = field.scrollHeight;
  field.dispatchEvent(new Event("scroll"));
  await sleep(200);
  const lastMark = all(".field-mark", box).pop();
  const scrolled = {scroll: field.scrollTop, shift: box.style.getPropertyValue("--mark-sy"), inside: lastMark.getBoundingClientRect().bottom <= field.getBoundingClientRect().bottom + 1};
  field.parentElement.style.setProperty("width", "320px");
  await sleep(400);
  const resized = Math.round(box.getBoundingClientRect().width - field.clientWidth);
  document.execCommand("undo");
  await sleep(300);
  const undone = {value: field.value === words.join(" "), marks: all(".field-mark", box).length};
  const frame = field.parentElement;
  const tools = {mic: Boolean(frame.querySelector(".mic-foot button.mic")), attach: Boolean(frame.querySelector(".mic-foot .mic-attach")), field: frame.contains(field)};
  return {marks, placed, tooltip, menu, agent: live.title.split(":")[0], kept, scrolled, resized, undone, tools};
})()"""
LEGEND = """(async () => {@HELPERS@
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "?", bubbles: true, cancelable: true}));
  const legend = await until(() => document.querySelector("#sheet:not([hidden]) .keys-marks"), 4000);
  return legend ? all(".field-mark", legend).map((node) => [...node.classList].find((name) => name.startsWith("hl-"))) : {error: "no legend"};
})()"""


def probe(template: str) -> str:
    words = json.dumps([word for word, _ in TOKENS])
    return template.replace("@HELPERS@", HELPERS).replace("@SPOT_OPEN@", SPOT_OPEN).replace("@WORDS@", words)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFieldHighlighting(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        self.claim("s4", "Night")
        self.claim("s5", "Dead")
        rasci = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        rasci["work/waiting"] = {"title": "Waits for a worker", "roles": {"Docs": "R"}}
        rasci["work/dropped"] = {"title": "Dropped line", "status": "stopped", "roles": {"Docs": "R"}}
        self.write_council({"rasci.json": rasci, "night.json": {"parts": {"s4": "drain"}}})
        self.tree_file.with_name(SKILLS_INDEX).write_text(json.dumps({"written": 1, "skills": SKILLS}), encoding="utf-8")
        self.present()
        self.beside(self.present)

    def present(self) -> None:
        sessions = {"s1": {"name": "Skills session", "running": True}, "s4": {"name": "Night", "running": True}, "s5": {"name": "Dead", "running": False}}
        written = self.state / f".{SNAPSHOT}.e2e"
        # Trip-wire: the hub drops a snapshot dated after the `now` its state build started with, and this rewrite runs every 0.2 s while a build takes longer, so a fresh stamp leaves every agent on its claim beat (alive).
        written.write_text(json.dumps({"written": time.time() - SNAPSHOT_SKEW, "sessions": sessions}), encoding="utf-8")
        os.replace(written, self.state / SNAPSHOT)

    def test_chromium_marks_one_token_per_state_and_keeps_the_native_field(self):
        local = f"http://localhost:{self.port}/"
        steps = [
            {"width": 1366, "height": 768, "url": f"{local}#stream/radio", "wait": 1500, "probe": probe(MARKS), "shot": self.shot("1366-field-marks")},
            {"width": 1366, "height": 768, "url": f"{local}#home", "wait": 1200, "probe": probe(LEGEND), "shot": self.shot("1366-field-marks-legend")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-field-marks.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        marked, legend = data["results"]
        self.assertNotIn("error", marked, marked)
        self.assertEqual([(word, cls) for word, cls, _, _ in marked["marks"]], TOKENS, marked)
        for word, cls, look, _ in marked["marks"]:
            with self.subTest(token=word):
                self.assertEqual(tuple(look), LINES[cls], marked)
        self.assertIn("use /kvb-check-gate", marked["tooltip"], marked)
        self.assertEqual(marked["placed"], {"framed": True, "behind": True, "left": 0, "top": 0, "width": 0}, marked)
        self.assertTrue(marked["agent"], marked)
        self.assertEqual((marked["menu"], marked["kept"]), (marked["agent"], True), marked)
        self.assertTrue(marked["scrolled"]["scroll"] > 0 and marked["scrolled"]["shift"] == f"{marked['scrolled']['scroll']}px" and marked["scrolled"]["inside"], marked)
        self.assertEqual(marked["resized"], 0, marked)
        self.assertEqual(marked["undone"], {"value": True, "marks": len(TOKENS)}, marked)
        self.assertEqual(marked["tools"], {"mic": True, "attach": True, "field": True}, marked)
        self.assertEqual(legend, [cls for _, cls in TOKENS], legend)


if __name__ == "__main__":
    unittest.main()
