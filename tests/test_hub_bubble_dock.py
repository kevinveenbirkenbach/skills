"""Exercise requirement 098: a speech bubble shows its speaker's face and a close button that skips the message."""

from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB
from test_hub_bubble_front import rules
from test_hub_bubbles import PAGE_HEAD

BUBBLES = HUB / "templates" / "bubbles.js"
SPEECH = HUB / "templates" / "page-speech.js"
LAYER = HUB / "templates" / "page-bubbles.js"
NOTICE_STYLE = HUB / "templates" / "style-notice.css"
PROBE = PAGE_HEAD + """
const settle = async () => {
  for (let round = 0; round < 8; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
const part = () => ({gain: {value: 0, setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {}}, frequency: {}, Q: {}, connect: (next) => next});
function page() {
  const layer = orbitLayer();
  const out = {stops: 0, cleared: [], vanished: [], made: []};
  const timers = new Map();
  const audio = {
    sampleRate: 8000, currentTime: 0, destination: {},
    createBuffer: (channels, frames) => ({getChannelData: () => new Float32Array(frames)}), createBiquadFilter: part, createGain: part,
    createBufferSource: () => {
      const source = {...part(), ended: null, start: () => {}};
      source.addEventListener = (name, run) => {
        source.ended = run;
      };
      source.stop = (when) => {
        if (when === undefined) {
          out.stops += 1;
          setImmediate(() => source.ended && source.ended());
        }
      };
      return source;
    },
  };
  const context = {
    Bubbles, out, settings: {bubbles: true}, radioSet: {}, SPEECH_QUEUE: 9, SPEECH_QUIET: 0, SOUND_SLACK: 2, Date,
    speech: {pending: [], busy: false, current: null, loading: null, item: null, source: null, timer: 0, warned: 0},
    document: {getElementById: () => layer, querySelectorAll: () => [], fonts: {add: () => null}},
    window: {
      innerWidth: 1366, innerHeight: 768, requestAnimationFrame: () => 1, cancelAnimationFrame: () => null,
      setTimeout: (run) => {
        timers.set(timers.size + 1, run);
        return timers.size;
      },
      clearTimeout: (id) => out.cleared.push(id),
    },
    performance: {now: () => 1000}, calm: {matches: false},
    showText: (node, text) => { node.textContent = text; },
    h: (tag, attrs, ...children) => {
      const node = new Node(attrs);
      node.append(...children);
      if (node.classes.has("speech-bubble")) {
        out.made.push(node);
      }
      return node;
    },
    face: (who) => new Node({class: "avatar", "data-face": who}),
    ringedFace: (who) => new Node({class: "avatar", "data-face": who}),
    notice: (spec) => noticeStub(context)(spec),
    vanish: (node) => {
      if (node) {
        out.vanished.push(node.dataset.who);
        node.remove();
      }
    },
    nameOf: (key) => `Agent ${key}`, fixed: (value) => value.toFixed(1), FontFace: class {}, toast: () => null, context: () => audio, duck: () => null, drawSpeaker: () => null,
    Voice: {fresh: (pending) => pending, enqueue: (pending, next) => [...pending, next], loudness: () => 1}, state: {now: 0},
    RadioSet: {KEYED: ["morse", "gibberlink"], FALLBACKS: ["gibberlink", "morse", "burst"], burst: (gain) => ({gain, seconds: 0.6, frequency: 1800, q: 0.9})},
  };
  vm.createContext(context);
  vm.runInContext(code, context);
  const run = (script) => vm.runInContext(script, context);
  const shown = (who) => out.made.filter((node) => node.dataset.who === who && node.parentElement);
  const skip = (who) => shown(who)[0].querySelector(".notice-close").run();
  const pick = (who) => layer.querySelectorAll(".orbit-face").find((node) => node.dataset.who === who).attrs.on.click();
  const state = () => ({
    current: context.speech.current ? context.speech.current.who : null, pending: context.speech.pending.map((item) => item.who), busy: context.speech.busy,
    quiet: run("bubbles.quiet.map((item) => item.who)"), shown: run("[...bubbles.shown.keys()].map((item) => item.who)"), stops: out.stops, vanished: [...out.vanished],
  });
  return {context, out, run, shown, skip, pick, state};
}
const sounded = (who) => ({who, line: `${who} disk almost full`, words: [who, "disk", "almost", "full"], steps: [{kind: "burst"}], tone: "direct"});
const silent = (who) => ({who, line: `${who} gate green`, words: [who, "gate", "green"], silent: true});
(async () => {
  const found = {};
  {
    const at = page();
    at.context.say(sounded("A"), sounded("B"));
    await settle();
    const node = at.shown("A")[0];
    const [head] = node.children;
    const button = node.querySelector(".notice-close");
    found.node = {
      classes: [...node.classes], head: head.children.map((child) => [...child.classes].join(" ")), face: head.children[0].dataset.face, label: button.attrs["aria-label"], hint: button.attrs.title, wordsHidden: node.children[1].attrs["aria-hidden"],
    };
    found.before = at.state();
    at.skip("A");
    await settle();
    at.run("drawBubbles()");
    found.current = {...at.state(), madeA: at.out.made.filter((made) => made.dataset.who === "A").length};
  }
  {
    const at = page();
    at.context.say(sounded("A"), sounded("B"), sounded("C"));
    await settle();
    at.pick("B");
    at.skip("B");
    await settle();
    found.queued = at.state();
  }
  {
    const at = page();
    at.context.say(silent("A"), silent("B"));
    await settle();
    const timer = at.context.speech.timer;
    at.skip("A");
    await settle();
    found.silent = {...at.state(), clearedOwnTimer: at.out.cleared.includes(timer), timer: at.context.speech.timer !== timer && at.context.speech.timer > 0};
  }
  {
    const at = page();
    at.run('quietBubbles([{who: "Q", line: "Q docs green", words: ["Q", "docs", "green"], quiet: true}]); drawBubbles();');
    const timer = at.run("bubbles.quiet[0].timer");
    const before = at.state();
    at.skip("Q");
    at.run("quietBubbles([]); drawBubbles(); drawBubbles();");
    found.quiet = {before, after: at.state(), clearedOwnTimer: at.out.cleared.includes(timer), madeQ: at.out.made.filter((made) => made.dataset.who === "Q").length};
  }
  console.log(JSON.stringify(found));
})();
"""


class TestBubbleSkip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(BUBBLES), str(SPEECH), str(LAYER)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_a_bubble_is_a_notice_with_the_speakers_face_left_of_the_name_and_its_close_button(self):
        node = self.data["node"]
        self.assertEqual(node["classes"], ["notice", "speech-bubble"])
        self.assertEqual(node["head"], ["avatar", "notice-title", "notice-close"])
        self.assertEqual(node["face"], "A")
        self.assertEqual(node["label"], "Close")
        self.assertIn("skip this message from Agent A", node["hint"])
        self.assertEqual(node["wordsHidden"], "true")

    def test_closing_the_message_read_aloud_stops_its_audio_and_the_next_one_starts(self):
        self.assertEqual((self.data["before"]["current"], self.data["before"]["pending"]), ("A", ["B"]))
        current = self.data["current"]
        self.assertEqual((current["stops"], current["current"], current["pending"], current["busy"]), (1, "B", [], True), current)
        self.assertEqual((current["vanished"], current["shown"], current["madeA"]), (["A"], ["B"], 1), current)

    def test_closing_a_queued_message_picked_in_the_ring_takes_it_off_the_queue_and_leaves_the_voice_playing(self):
        queued = self.data["queued"]
        self.assertEqual((queued["stops"], queued["current"], queued["pending"], queued["vanished"]), (0, "A", ["C"], ["B"]), queued)
        self.assertNotIn("B", queued["shown"])

    def test_closing_a_silent_reading_ends_it_and_the_next_one_reads(self):
        silent = self.data["silent"]
        self.assertEqual((silent["current"], silent["pending"], silent["vanished"], silent["stops"]), ("B", [], ["A"], 0), silent)
        self.assertEqual((silent["clearedOwnTimer"], silent["timer"]), (True, True), silent)

    def test_closing_a_quiet_bubble_drops_it_and_the_next_poll_does_not_bring_it_back(self):
        quiet = self.data["quiet"]
        self.assertEqual((quiet["before"]["quiet"], quiet["before"]["shown"]), (["Q"], ["Q"]), quiet)
        self.assertEqual((quiet["after"]["quiet"], quiet["after"]["shown"], quiet["after"]["vanished"]), ([], [], ["Q"]), quiet)
        self.assertEqual((quiet["clearedOwnTimer"], quiet["madeQ"]), (True, 1), quiet)


class TestBubbleStyle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = rules()
        cls.notice = rules(NOTICE_STYLE)

    def test_the_bubble_keeps_only_its_close_since_its_face_stands_in_the_ring_above_it(self):
        self.assertEqual(self.rules[".bubbles > .speech-bubble .notice-head"]["display"], "block")
        self.assertEqual(self.rules[".bubbles > .speech-bubble .notice-head > :not(.notice-close)"]["display"], "none")
        self.assertEqual(self.notice[".notice-head"]["display"], "flex")
        self.assertFalse([selector for selector in self.rules if "skip" in selector or "bubble-head" in selector or "bubble-who" in selector])

    def test_the_close_button_takes_clicks_through_the_layer_that_ignores_the_pointer(self):
        self.assertEqual(self.rules[".bubbles"]["pointer-events"], "none")
        self.assertEqual(self.notice[".notice-close"]["pointer-events"], "auto")
        self.assertEqual(self.notice[".notice.leaving .notice-close"]["pointer-events"], "none")
        self.assertEqual(self.notice[".notice[data-vanishing] .notice-close"]["pointer-events"], "none")

    def test_the_close_button_is_a_borderless_round_32px_glyph_with_a_halo_and_a_focus_ring(self):
        rest = self.notice[".notice-close"]
        self.assertEqual((rest["border"], rest["border-radius"], rest["background"], rest["padding"]), ("0", "50%", "transparent", "0"))
        self.assertEqual((rest["width"], rest["height"], rest["min-width"], rest["box-sizing"]), ("32px", "32px", "32px", "border-box"))
        for state in (":hover", ":active"):
            with self.subTest(state=state):
                self.assertNotIn(self.notice[f".notice-close{state}"]["background"], ("", "transparent", "none"))
        self.assertEqual(self.notice[".notice-close:focus-visible"]["outline"], "2px solid var(--accent)")


if __name__ == "__main__":
    unittest.main()
