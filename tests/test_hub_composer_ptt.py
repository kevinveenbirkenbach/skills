"""Exercise requirement 129: PTT sends on a click, records while held and sends one voice message on release."""

from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

COMPOSER = HUB / "templates" / "page-composer.js"
PROBE = r"""
const vm = require("vm");
const code = process.argv[1];
const settle = async () => {
  for (let round = 0; round < 20; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tag, attrs: {...attrs}, dataset: {}, children: [], listeners: {}, title: "", textContent: "", disabled: false, value: "", checked: false, hidden: false});
    if (attrs && Object.hasOwn(attrs, "title")) {
      this.title = attrs.title;
    }
    if (attrs && Object.hasOwn(attrs, "value")) {
      this.value = attrs.value;
    }
  }
  addEventListener(kind, run) { (this.listeners[kind] = this.listeners[kind] || []).push(run); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  replaceChildren(...nodes) { this.children = nodes; }
  append(...nodes) { this.children.push(...nodes); }
  prepend(...nodes) { this.children.unshift(...nodes); }
  before() {}
  remove() {}
  focus() {}
  dispatchEvent() { return true; }
  hasPointerCapture() { return false; }
  get classList() { return {add: () => null, contains: () => false}; }
  querySelector(selector) { return this.found[selector]; }
  fire(kind, event) {
    const shaped = {button: 0, pointerId: 1, key: "", repeat: false, defaultPrevented: false, preventDefault() { shaped.defaultPrevented = true; }, ...event};
    (this.listeners[kind] || []).forEach((run) => run(shaped));
    return shaped;
  }
}
function rig(clockStart) {
  const clock = {now: clockStart};
  const timers = [];
  const log = {media: 0, recorded: [], stored: [], sent: [], toasts: [], escapes: 0};
  const built = [];
  const windowListeners = {};
  const h = (tag, attrs, ...children) => {
    const node = new El(tag, attrs || {});
    node.children = children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false);
    Object.entries((attrs && attrs.on) || {}).forEach(([kind, run]) => node.addEventListener(kind, run));
    built.push(node);
    return node;
  };
  const later = (run, ms, every) => {
    timers.push({run, at: clock.now + ms, every, live: true});
    return timers.length;
  };
  const stop = (id) => {
    if (id && timers[id - 1]) {
      timers[id - 1].live = false;
    }
  };
  class Recorder {
    constructor() { this.state = "inactive"; this.handlers = {}; this.mimeType = "audio/webm"; log.recorded.push(this); }
    addEventListener(kind, run) { this.handlers[kind] = run; }
    start() { this.state = "recording"; this.began = clock.now; }
    stop() {
      this.state = "inactive";
      this.ended = clock.now;
      this.handlers.dataavailable({data: {size: 3}});
      this.handlers.stop();
    }
  }
  const sound = {
    createAnalyser: () => ({fftSize: 0, getFloatTimeDomainData: (samples) => samples.fill(0.1)}),
    createMediaStreamSource: () => ({connect: () => null, disconnect: () => null}),
  };
  const sandbox = {
    TO_ONE: [["post", "Post"], ["call", "Call"]], TO_ALL: [["broadcast", "Broadcast"], ["mayday", "Mayday"]],
    state: {speech: {seconds: 30}, silence: null}, CLASSES: {}, Event: class {}, Blob: class { constructor(chunks) { this.size = chunks.length; } }, MediaRecorder: Recorder, Float32Array,
    Date: {now: () => clock.now}, CSS: {supports: () => true},
    navigator: {mediaDevices: {getUserMedia: async () => {
      log.media += 1;
      return {getTracks: () => [{stop: () => null}]};
    }}},
    window: {
      setTimeout: (run, ms) => later(run, ms, 0), clearTimeout: stop, setInterval: (run, ms) => later(run, ms, ms), clearInterval: stop,
      addEventListener: (kind, run) => { (windowListeners[kind] = windowListeners[kind] || []).push(run); },
      removeEventListener: (kind, run) => { windowListeners[kind] = (windowListeners[kind] || []).filter((one) => one !== run); },
    },
    h, icon: (name) => h("svg", {icon: name}), named: (label, hint) => ({title: hint || label, "aria-label": label}), caret: () => h("svg", {}), iconBtn: () => h("button", {}),
    actionOf: () => ["clear-mayday", "Cancel mayday", "Lift it?", "Cancel mayday: hint"], micGap: () => "", voiceReplay: () => h("audio", {}),
    context: () => sound, wavOf: async () => "wav", wavDigest: async () => "d1", rememberRecording: () => null, mentionWire: (field) => field.value, composerDraft: () => {},
    send: async (path) => {
      log.stored.push(path);
      return {ok: true, data: {id: "n1", sha256: "d1"}};
    },
    toast: (title) => log.toasts.push(title),
    Shortcuts: {shown: () => "Ctrl+R"}, STORE: {sent: "sent"}, stored: (key, fallback) => fallback, keep: () => false,
  };
  sandbox.micFrame = (field, extras) => {
    log.extras = extras.length;
    const foot = h("div", {class: "mic-foot"});
    foot.found = {":scope > .spacer": h("span", {class: "spacer"}), ":scope > button.mic": h("span", {class: "mic"})};
    const frame = h("div", {class: "mic-frame"}, field, foot);
    frame.found = {".mic-foot": foot};
    return frame;
  };
  vm.runInNewContext(code, sandbox);
  sandbox.heardNote = async () => ({status: "done", text: "hello radio"});
  sandbox.radioSend = async (message) => {
    log.sent.push(message);
    return true;
  };
  const made = sandbox.composerForm();
  const submit = built.find((node) => node.attrs.type === "submit");
  const advance = async (ms) => {
    const until = clock.now + ms;
    while (clock.now < until) {
      clock.now += 10;
      for (const timer of timers) {
        if (timer.live && timer.at <= clock.now) {
          if (timer.every) {
            timer.at += timer.every;
          } else {
            timer.live = false;
          }
          timer.run();
        }
      }
      await settle();
    }
  };
  const click = async () => {
    const event = submit.fire("click");
    if (!event.defaultPrevented) {
      made.form.fire("submit");
    }
    await settle();
    return !event.defaultPrevented;
  };
  const escape = () => {
    const event = {key: "Escape", preventDefault: () => null, stopImmediatePropagation: () => { log.escapes += 1; }};
    [...(windowListeners.keydown || [])].forEach((run) => run(event));
  };
  const armed = () => (windowListeners.keydown || []).length;
  const face = () => ({ptt: submit.dataset.ptt, title: submit.title, kids: submit.children.map((node) => node.attrs.icon || node.attrs.class)});
  const result = (clicked, extra) => ({
    clicked, media: log.media, stored: log.stored, sent: log.sent, toasts: log.toasts, escapes: log.escapes, after: face(), status: made.text.value === "typed words" ? "kept" : made.text.value, ...extra,
  });
  made.text.value = "typed words";
  made.channel.value = "broadcast";
  return {sandbox, made, submit, built, advance, click, escape, face, result, log, armed};
}
const pointer = async (rigged, ms, finish) => {
  rigged.submit.fire("pointerdown");
  await rigged.advance(ms);
  const held = rigged.face();
  const level = rigged.built.find((node) => node.attrs.class === "ptt-level").value;
  const clock = rigged.submit.children.find((node) => node.attrs.class === "ptt-clock");
  const timer = clock ? clock.textContent : null;
  await finish(rigged);
  await rigged.advance(50);
  return {held, level, timer};
};
(async () => {
  const out = {};
  const tap = rig(1000);
  const tapped = await pointer(tap, 200, (r) => r.submit.fire("pointerup"));
  out.tap = tap.result(await tap.click(), tapped);

  out.ahead = [];
  const [another, more, grown] = [() => "the next words", (sent) => `${sent}and the next words`, (sent) => `${sent}ing all over`];
  for (const [words, typed] of [["typed words", another], ["typed words ", more], ["typed words?\n", more], ["typed words", grown]]) {
    const ahead = rig(1000);
    ahead.made.text.value = words;
    ahead.sandbox.radioSend = async () => {
      ahead.made.text.value = typed(ahead.made.text.value);
      return true;
    };
    await ahead.click();
    out.ahead.push(ahead.made.text.value);
  }

  const hold = rig(1000);
  const held = await pointer(hold, 1500, (r) => r.submit.fire("pointerup"));
  const recorded = hold.log.recorded[0];
  out.hold = hold.result(await hold.click(), {...held, length: recorded ? recorded.ended - recorded.began : null});

  const direct = rig(1000);
  direct.made.channel.value = "call";
  direct.made.recipient.value = "Docs";
  await pointer(direct, 1500, (r) => r.submit.fire("pointerup"));
  out.direct = direct.result(await direct.click(), {});

  const leave = rig(1000);
  await pointer(leave, 1000, async (r) => {
    r.submit.fire("pointerleave");
    await r.advance(100);
  });
  out.leave = leave.result(null, {stopped: leave.log.recorded.map((one) => one.state)});

  const tapLeave = rig(1000);
  await pointer(tapLeave, 200, (r) => r.submit.fire("pointerleave"));
  await tapLeave.advance(800);
  out.tapLeave = tapLeave.result(await tapLeave.click(), {});

  const esc = rig(1000);
  await pointer(esc, 1000, async (r) => {
    r.escape();
    await r.advance(100);
    r.submit.fire("pointerup");
  });
  out.esc = esc.result(await esc.click(), {});

  const touch = rig(1000);
  await pointer(touch, 100, (r) => {
    r.submit.fire("pointerup");
    r.submit.fire("pointerleave");
  });
  out.touch = touch.result(await touch.click(), {});

  const space = rig(1000);
  space.submit.fire("keydown", {key: " "});
  await space.advance(700);
  space.submit.fire("keydown", {key: " ", repeat: true});
  await space.advance(800);
  space.submit.fire("keyup", {key: " "});
  await space.advance(50);
  out.space = space.result(await space.click(), {});

  const spaceTap = rig(1000);
  spaceTap.submit.fire("keydown", {key: " "});
  await spaceTap.advance(200);
  spaceTap.submit.fire("keyup", {key: " "});
  out.spaceTap = spaceTap.result(await spaceTap.click(), {});

  const enter = rig(1000);
  await pointer(enter, 200, (r) => r.submit.fire("pointerleave"));
  enter.submit.fire("keydown", {key: "Enter"});
  out.enter = enter.result(await enter.click(), {});

  const deaf = rig(1000);
  deaf.sandbox.heardNote = async () => ({status: "done", text: ""});
  await pointer(deaf, 1500, (r) => r.submit.fire("pointerup"));
  out.deaf = deaf.result(await deaf.click(), {attach: deaf.built.find((node) => node.attrs.type === "checkbox").checked});

  const handover = rig(1000);
  handover.submit.fire("pointerdown");
  await handover.advance(1000);
  const other = handover.sandbox.composerForm();
  const otherSubmit = handover.built.filter((node) => node.attrs.type === "submit").at(-1);
  other.text.value = "other words";
  otherSubmit.fire("pointerdown");
  await handover.advance(1000);
  const armedWhileOtherHeld = handover.armed();
  handover.escape();
  await handover.advance(50);
  const escapesForOther = handover.log.escapes;
  handover.submit.fire("pointerup");
  await handover.advance(50);
  out.handover = handover.result(await handover.click(), {armedWhileOtherHeld, escapesForOther, armedAfter: handover.armed(), recorders: handover.log.recorded.length});

  const idle = rig(1000);
  out.foot = {extras: idle.log.extras, face: idle.face(), buttons: idle.built.filter((node) => node.tag === "button").map((node) => [node.attrs.type || "", node.attrs.class || ""])};
  console.log(JSON.stringify(out));
})().catch((error) => {
  console.error(error && error.stack || error);
  process.exit(1);
});
"""
VOICE = {"to": "*", "text": "hello radio", "upload": "", "cls": "broadcast", "voice": "n1"}
TYPED = {"to": "*", "text": "typed words", "upload": "", "cls": "broadcast", "voice": ""}


def probed(source: str) -> dict:
    """Args:
        source: the text of page-composer.js, real or mutated.

    Returns:
        What PROBE found pressing PTT with a stubbed recorder, a fake clock and a stubbed radioSend.
    """
    done = subprocess.run(["node", "-e", PROBE, source], capture_output=True, text=True, timeout=120, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestPushToTalk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = COMPOSER.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_a_200_ms_press_sends_the_typed_text_and_records_nothing(self):
        tap = self.data["tap"]
        self.assertEqual((tap["clicked"], tap["media"], tap["stored"], tap["sent"]), (True, 0, [], [TYPED]), tap)
        self.assertEqual(tap["held"]["ptt"], "idle")

    def test_what_is_typed_while_a_message_is_on_its_way_stays_in_the_field(self):
        self.assertEqual((self.data["tap"]["status"], self.data["ahead"]), ("", ["the next words", "and the next words", "and the next words", "typed wordsing all over"]))

    def test_a_1500_ms_press_records_the_held_time_and_sends_one_voice_message_with_its_transcript(self):
        hold = self.data["hold"]
        self.assertEqual((hold["media"], hold["stored"], hold["sent"]), (1, ["/api/voice"], [VOICE]), hold)
        self.assertEqual(hold["length"], 1000)
        self.assertFalse(hold["clicked"], "the click after the release must not also send the typed text")
        self.assertEqual(hold["status"], "kept")
        self.assertEqual(hold["after"]["ptt"], "idle")

    def test_while_held_the_button_is_red_with_a_running_timer_and_a_level_meter(self):
        held = self.data["hold"]["held"]
        self.assertEqual(held["ptt"], "held")
        self.assertEqual(held["kids"], ["bi-record-circle", "ptt-clock", "ptt-level"])
        self.assertEqual(self.data["hold"]["timer"], "0:01")
        self.assertAlmostEqual(self.data["hold"]["level"], 0.4, places=3)
        self.assertTrue(held["title"].startswith("Recording: release to send"), held)

    def test_the_voice_message_goes_out_in_the_picked_channel_and_class(self):
        self.assertEqual(self.data["direct"]["sent"], [{**VOICE, "to": "Docs", "cls": "call"}])

    def test_sliding_off_or_esc_drops_the_recording_and_sends_nothing(self):
        for case in ("leave", "esc"):
            with self.subTest(case=case):
                found = self.data[case]
                self.assertEqual((found["media"], found["stored"], found["sent"]), (1, [], []), found)
                self.assertEqual(found["after"]["ptt"], "idle")
        self.assertEqual(self.data["leave"]["stopped"], ["inactive"])
        self.assertFalse(self.data["esc"]["clicked"])
        self.assertEqual(self.data["esc"]["escapes"], 1)

    def test_sliding_off_a_short_press_sends_nothing_either(self):
        found = self.data["tapLeave"]
        self.assertEqual((found["clicked"], found["media"], found["sent"]), (False, 0, []), found)

    def test_a_touch_tap_whose_pointerleave_follows_its_pointerup_still_sends_the_text(self):
        self.assertEqual((self.data["touch"]["clicked"], self.data["touch"]["sent"]), (True, [TYPED]))

    def test_space_held_on_ptt_records_like_a_held_pointer_and_a_short_space_or_enter_is_a_click(self):
        space = self.data["space"]
        self.assertEqual((space["clicked"], space["media"], space["sent"]), (False, 1, [VOICE]), space)
        self.assertEqual((self.data["spaceTap"]["clicked"], self.data["spaceTap"]["media"], self.data["spaceTap"]["sent"]), (True, 0, [TYPED]))
        self.assertEqual((self.data["enter"]["clicked"], self.data["enter"]["sent"]), (True, [TYPED]))

    def test_a_hold_without_a_transcript_keeps_the_recording_attached_and_sends_nothing(self):
        deaf = self.data["deaf"]
        self.assertEqual((deaf["stored"], deaf["sent"], deaf["attach"], deaf["clicked"]), (["/api/voice"], [], True, False), deaf)

    def test_a_second_composer_taking_the_microphone_ends_the_first_press_and_its_escape_listener(self):
        handover = self.data["handover"]
        self.assertEqual((handover["armedWhileOtherHeld"], handover["escapesForOther"], handover["armedAfter"]), (1, 1, 0), handover)
        self.assertEqual((handover["clicked"], handover["sent"], handover["recorders"]), (False, [], 2), handover)

    def test_negative_control_without_ending_the_press_the_first_escape_listener_stays_armed(self):
        unarm = '      window.removeEventListener("keydown", live.escape, true);\n'
        self.assertIn(unarm, self.source)
        found = probed(self.source.replace(unarm, "", 1))
        self.assertEqual((found["handover"]["armedWhileOtherHeld"], found["handover"]["escapesForOther"]), (2, 2))

    def test_the_composer_foot_has_no_record_button_only_ptt(self):
        foot = self.data["foot"]
        self.assertEqual(foot["extras"], 0)
        self.assertEqual(foot["face"]["kids"], ["bi-broadcast-pin", "cell-label"])
        self.assertEqual([button for button in foot["buttons"] if button[0] != "submit" and "mayday" not in button[1]], [["button", "composer-recall"], ["button", "menu-item"]])
        self.assertNotIn('"Record"', self.source)
        self.assertNotIn("recordLabel", self.source)

    def test_negative_control_a_threshold_below_200_ms_records_the_200_ms_click(self):
        found = probed(self.source.replace("const PTT_HOLD_MS = 500;", "const PTT_HOLD_MS = 150;", 1))
        self.assertEqual(found["tap"]["media"], 1)
        self.assertNotEqual(found["tap"]["sent"], [TYPED])

    def test_negative_control_without_the_swallowed_click_a_hold_also_sends_the_typed_text(self):
        swallow = 'if (press && press.stage !== "clicked") {'
        self.assertIn(swallow, self.source)
        found = probed(self.source.replace(swallow, "if (false) {", 1))
        self.assertEqual(found["hold"]["sent"], [VOICE, TYPED])

    def test_negative_control_without_the_leave_cancel_sliding_off_sends_the_voice_message(self):
        leave = 'submit.addEventListener("pointerleave", () => pttCancel(parts));'
        self.assertIn(leave, self.source)
        found = probed(self.source.replace(leave, 'submit.addEventListener("pointerleave", () => pttUp(parts));', 1))
        self.assertEqual(found["leave"]["sent"], [VOICE])

    def test_negative_control_a_release_that_never_marks_released_drops_the_hold(self):
        mark = 'press.stage = "released";\n    parts.ptt = "released";'
        self.assertIn(mark, self.source)
        found = probed(self.source.replace(mark, 'press.stage = "released";\n    parts.ptt = "cancelled";', 1))
        self.assertEqual(found["hold"]["sent"], [])


if __name__ == "__main__":
    unittest.main()
