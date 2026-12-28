from __future__ import annotations

import json
import subprocess
import unittest

from _radioset_support import PAGE_SPEECH, RADIOSET
from hub_support import HUB

PAGE_RADIOVIEW = HUB / "templates" / "page-radioview.js"
TRANSMIT_PROBE = """
const fs = require("fs");
const vm = require("vm");
const RadioSet = require(process.argv[1]);
const speechCode = fs.readFileSync(process.argv[2], "utf8");
const viewCode = fs.readFileSync(process.argv[3], "utf8");
const stub = () => undefined;
const settle = async () => {
  for (let round = 0; round < 40; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
const row = {class: "security", source: "s1", voice: "v1", word: "W", rest: "R", text: "t"};
async function queued(flip) {
  const heard = [];
  const sandbox = {
    RadioSet, radioSet: RadioSet.valid({mode: "auto", fallback: "burst"}), state: {speech: {tts: true, gate: {open: true}}},
    speech: {pending: [], busy: false, current: null, source: null, item: null, timer: 0}, settings: {bubbles: false}, SPEECH_QUEUE: 9,
    Voice: {fresh: (pending) => pending, enqueue: (pending, next) => [...pending, next]}, drawBubbles: stub, drawSpeaker: stub,
  };
  vm.runInNewContext(speechCode, sandbox);
  sandbox.context = () => ({});
  sandbox.spoken = async (audio, item, step) => {
    heard.push(step.text);
    if (heard.length === 1 && flip) {
      sandbox.radioSet = RadioSet.valid({mode: flip, fallback: "burst"});
    }
    return "";
  };
  sandbox.burst = async () => {
    heard.push("burst");
  };
  sandbox.say({row});
  sandbox.say({row});
  await settle();
  return heard;
}
async function stalled() {
  const waits = [];
  const sandbox = {
    speech: {current: null, source: null}, SOUND_SLACK: 2, performance: {now: () => 0}, duck: stub, drawSpeaker: stub,
    window: {setTimeout: (run, ms) => waits.push({run, ms}), clearTimeout: stub},
  };
  vm.runInNewContext(speechCode, sandbox);
  let done = false;
  let stops = 0;
  const source = {addEventListener: stub, stop: () => {
    stops += 1;
  }};
  sandbox.sounded({}, source, 0.5).then(() => {
    done = true;
  });
  await settle();
  const before = [done, sandbox.speech.source === source];
  waits.forEach((wait) => wait.run());
  await settle();
  return {before, after: [done, sandbox.speech.source], waits: waits.map((wait) => wait.ms), stops};
}
function element(tag, attrs, ...children) {
  return {
    tag, attrs: attrs || {}, children: children.flat().filter((child) => child !== null), dataset: {mode: (attrs || {})["data-mode"]}, hidden: Boolean((attrs || {}).hidden),
    setAttribute(key, value) {
      this.attrs[key] = value;
    },
    replaceChildren(...nodes) {
      this.children = nodes;
    },
    querySelectorAll() {
      return this.children.filter((child) => child.dataset && child.dataset.mode);
    },
  };
}
function faced(mode) {
  const calls = [];
  const sandbox = {RadioSet, radioSet: RadioSet.valid({mode, fallback: "morse"}), settings: {morse: {wpm: 18}, bubbles: false}, toggleBubbles: () => null, h: element, icon: (name) => name, named: (label, hint) => ({"aria-label": label, title: hint})};
  vm.runInNewContext(viewCode, sandbox);
  sandbox.knobs = () => ({rows: [], music: {row: null}});
  sandbox.morseSpeed = () => element("label", {class: "morse-speed"});
  sandbox.context = () => calls.push("context");
  sandbox.keepRadio = (change) => calls.push(change);
  const part = {};
  const face = sandbox.faceplate(part);
  const modes = face.children.flatMap((child) => [child, ...(child.children || [])]).find((child) => child.attrs && child.attrs["aria-label"] === "Mode");
  const button = (id) => modes.children.find((child) => child.dataset.mode === id);
  return {calls, part, modes, button, carets: modes.children.filter((child) => child.children.some((node) => node.attrs && node.attrs.class === "mode-caret")).map((child) => child.dataset.mode)};
}
function pressed() {
  const {calls, modes} = faced("silence");
  modes.children.forEach((button) => button.attrs.on.click());
  return calls;
}
function menus() {
  const out = {};
  for (const mode of ["auto", "quiet", "morse"]) {
    const {calls, part, button, carets} = faced(mode);
    button(mode).attrs.on.click();
    const opened = {calls: calls.splice(0), menuFor: part.menuFor, hidden: part.face.menu.hidden, shown: part.face.menu.children.map((node) => node.attrs.class), expanded: button(mode).attrs["aria-expanded"]};
    button(mode).attrs.on.click();
    const closed = {menuFor: part.menuFor, hidden: part.face.menu.hidden};
    out[mode] = {carets, opened, closed};
  }
  const {calls, part, button} = faced("auto");
  button("auto").attrs.on.click();
  const picks = part.face.menu.children[0].children.filter((node) => node.tag === "button").map((node) => [node.attrs["aria-label"], node.attrs["aria-pressed"]]);
  part.face.menu.children[0].children.find((node) => node.attrs["aria-label"] === "Hiss").attrs.on.click();
  button("morse").attrs.on.click();
  out.picks = {picks, calls, menuFor: part.menuFor};
  return out;
}
function captioned() {
  const part = {root: {isConnected: true}};
  const avatar = {dataset: {face: "s2"}, speaking: null, classList: {toggle: (name, on) => {
    avatar.speaking = on;
  }}};
  let now = null;
  const sandbox = {
    RadioSet, radioSet: RadioSet.valid({}), settings: {morse: {wpm: 18}, bubbles: false}, ui: {screen: "radio", views: {}}, speaker: () => now,
    h: element, icon: (name) => name, named: (label, hint) => ({"aria-label": label, title: hint}), toggleBubbles: stub, agentFace: (who) => element("span", {}, who),
    nameOf: (who) => who, iconBtn: () => element("button", {}), cancelSpeech: stub, stage: stub, drawBubbles: stub,
    document: {querySelectorAll: () => (part.root.isConnected ? [avatar] : [])},
  };
  vm.runInNewContext(viewCode, sandbox);
  Object.assign(sandbox, {knobs: () => ({rows: [], music: {row: null}}), drawDisplay: stub, drawRadioSet: stub, drawStations: stub, drawNotify: stub, drawSpeak: stub, kept: part});
  sandbox.faceplate(part);
  vm.runInContext("radioParts.devices.push(kept)", sandbox);
  const look = () => [part.face.caption.hidden, part.face.caption.children.length, avatar.speaking];
  now = {who: "s2", line: "Disk almost full"};
  sandbox.drawSpeaker();
  const speaking = look();
  part.root.isConnected = false;
  now = null;
  sandbox.drawSpeaker();
  part.root.isConnected = true;
  sandbox.drawRadio();
  return {speaking, back: look()};
}
(async () => {
  console.log(JSON.stringify({
    auto: await queued(""), silence: await queued("silence"), quiet: await queued("quiet"), stalled: await stalled(), pressed: pressed(), menus: menus(), captioned: captioned(),
  }));
})();
"""


class TestTransmit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", TRANSMIT_PROBE, str(RADIOSET), str(PAGE_SPEECH), str(PAGE_RADIOVIEW)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_a_mode_change_replans_the_playing_and_the_queued_rows_at_play_time(self):
        self.assertEqual(self.data["auto"], ["W", "R", "W", "R"])
        self.assertEqual(self.data["silence"], ["W", "W"])
        self.assertEqual(self.data["quiet"], ["W", "burst", "W", "burst"])

    def test_a_sound_that_never_ends_frees_the_speaker_after_its_duration_plus_two_seconds(self):
        self.assertEqual(self.data["stalled"], {"before": [False, True], "after": [True, None], "waits": [2500], "stops": 1})

    def test_every_mode_button_keeps_the_mode_before_it_resumes_the_audio_context(self):
        self.assertEqual(self.data["pressed"], [{"mode": "auto"}, "context", {"mode": "quiet"}, "context", {"mode": "silence"}, "context", {"mode": "morse"}, "context", {"mode": "gibberlink"}, "context"])

    def test_a_second_press_on_auto_quiet_or_morse_opens_its_setting_instead_of_switching(self):
        shown = {"auto": ["chips radio-fallback"], "quiet": ["chips radio-fallback"], "morse": ["morse-speed"]}
        for mode, menu in self.data["menus"].items():
            if mode == "picks":
                continue
            with self.subTest(mode=mode):
                self.assertEqual(menu["carets"], ["auto", "quiet", "morse"])
                self.assertEqual(menu["opened"], {"calls": [], "menuFor": mode, "hidden": False, "shown": shown[mode], "expanded": "true"})
                self.assertEqual(menu["closed"], {"menuFor": "", "hidden": True})

    def test_the_fallback_menu_picks_the_fallback_and_another_mode_closes_it(self):
        picks = self.data["menus"]["picks"]
        self.assertEqual(picks["picks"], [["Gibberlink", "false"], ["Morse", "true"], ["Hiss", "false"]])
        self.assertEqual(picks["calls"], [{"fallback": "burst"}, {"mode": "morse"}, "context"])
        self.assertEqual(picks["menuFor"], "")

    def test_a_device_kept_detached_while_the_speech_ended_drops_its_caption_and_speaking_face_once_drawn_again(self):
        self.assertEqual(self.data["captioned"], {"speaking": [False, 4, True], "back": [True, 0, False]})


if __name__ == "__main__":
    unittest.main()
