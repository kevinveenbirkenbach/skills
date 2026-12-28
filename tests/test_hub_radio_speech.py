from __future__ import annotations

import json
import subprocess
import unittest

from _radioset_support import PAGE_SPEECH, RADIOSET, WORD
from hub_support import HUB

VOICE_JS = HUB / "templates" / "voice.js"
MODES_PROBE = """
const fs = require("fs");
const vm = require("vm");
const RadioSet = require(process.argv[1]);
const Voice = require(process.argv[2]);
const code = fs.readFileSync(process.argv[3], "utf8");
const stub = () => undefined;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const until = async (check) => {
  for (let round = 0; round < 500 && !check(); round += 1) {
    await wait(1);
  }
};
const WORD = "MAYDAY MAYDAY MAYDAY";
const rest = (id) => `this is ${id}, over`;
function radio({running = true, hold = "", long = "", fail = 0, scale = 1000, bubbles = false} = {}) {
  const run = {log: [], releases: [], gesture: running, sources: [], beeps: 0, reads: 0};
  class Source {
    constructor() {
      Object.assign(this, {buffer: null, ended: null, stopped: false, audible: false});
    }
    connect(node) {
      return node;
    }
    addEventListener(type, ended) {
      this.ended = ended;
    }
    label() {
      return this.buffer && this.buffer.text ? this.buffer.text : "burst";
    }
    start() {
      run.sources.push(this);
      if (audio.state === "running") {
        audio.play(this);
      }
    }
    stop(when) {
      if (when === undefined && !this.stopped) {
        this.stopped = true;
        run.log.push(["stop", this.label()]);
        setImmediate(() => this.ended && this.ended());
      }
    }
  }
  const audio = {
    state: running ? "running" : "suspended", currentTime: 0, sampleRate: 8000, destination: {},
    play(source) {
      if (!source.audible && !source.stopped) {
        source.audible = true;
        run.log.push(["audible", source.label(), sandbox.radioSet.mode]);
        if (source.label() !== long) {
          setImmediate(() => source.ended && source.ended());
        }
      }
    },
    resume() {
      if (run.gesture) {
        audio.state = "running";
        run.sources.forEach((source) => audio.play(source));
      }
      return Promise.resolve();
    },
    createBufferSource: () => new Source(),
    createGain: () => ({gain: {value: 0, setValueAtTime: stub, exponentialRampToValueAtTime: stub}, connect: (node) => node}),
    createBiquadFilter: () => ({type: "", frequency: {value: 0}, Q: {value: 0}, connect: (node) => node}),
    createBuffer: (channels, frames) => ({getChannelData: () => new Float32Array(frames)}),
    decodeAudioData: async (data) => ({duration: data.text === long ? 60 : 1, text: data.text}),
  };
  const sandbox = {
    RadioSet, Voice, radioSet: RadioSet.valid({fallback: "burst"}), state: {now: 1000, messages: [], speech: {tts: true, gate: {open: true}}},
    speech: {pending: [], busy: false, warned: 0, current: null, source: null, loading: null, timer: 0, item: null},
    settings: {bubbles, music: {on: false, volume: 0.4}, forget: 600}, SPEECH_QUEUE: 20, SPEECH_QUIET: 60000, SOUND_SLACK: 2, HUMAN: "Operator", Bubbles: {reading: () => 0.001},
    keep: stub, drawRadioSet: stub, drawBubbles: stub, drawSpeaker: stub, duck: stub, clearBubbles: stub, wordsRead: () => 0, saidOf: (item) => item.words, toast: (title) => run.log.push(["toast", title]),
    silenceBeeps: () => {
      run.beeps += 1;
    },
    performance: {now: () => 0}, window: {setTimeout: (next, ms) => setTimeout(next, ms / scale), clearTimeout: (id) => clearTimeout(id)},
    context: () => {
      if (audio.state === "suspended") {
        audio.resume();
      }
      return audio;
    },
    fetch: async (url, options) => {
      const text = JSON.parse(options.body).text;
      run.log.push(["tts", text]);
      if (text === hold) {
        await new Promise((resolve) => run.releases.push(resolve));
      }
      if (fail && text !== WORD) {
        return {ok: false, status: fail, headers: {get: () => (fail === 503 ? "application/json" : "text/plain")}, text: async () => (fail === 503 ? "{\\"reason\\": \\"busy\\"}" : "piper failed")};
      }
      return {ok: true, status: 200, headers: {get: () => "audio/wav"}, arrayBuffer: async () => ({text}), text: async () => ""};
    },
  };
  vm.runInNewContext(code, sandbox);
  const read = sandbox.readSilently;
  sandbox.readSilently = (item, next) => {
    run.reads += 1;
    read(item, next);
  };
  run.state = sandbox.state;
  run.finish = () => run.sources.filter((source) => source.audible && !source.stopped).forEach((source) => source.ended && source.ended());
  run.say = (id) => sandbox.say({row: {class: "mayday", word: WORD, rest: rest(id), voice: "v", source: id, from: id, to: [], text: "help", ts: 1000}, voice: "v", tone: "mayday", cls: "mayday", who: id, line: "help", words: [], silent: false});
  run.press = (mode) => {
    sandbox.keepRadio({mode});
    sandbox.context();
  };
  run.keep = (change) => sandbox.keepRadio(change);
  run.heard = () => run.log.filter(([event]) => event === "audible").map(([, text, mode]) => [text, mode]);
  run.stops = () => run.log.filter(([event]) => event === "stop").map(([, text]) => text);
  run.idle = () => !sandbox.speech.busy && !sandbox.speech.pending.length;
  return run;
}
async function pressedWhilePlaying(long, count, mode) {
  const run = radio({long});
  run.say("A");
  await until(() => run.heard().length === count);
  run.press(mode);
  await wait(20);
  return {heard: run.heard(), stops: run.stops()};
}
async function failedWhileRendering(fail, mode) {
  const run = radio({hold: rest("A"), fail});
  run.say("A");
  await until(() => run.releases.length);
  run.press(mode);
  run.releases.forEach((release) => release());
  await until(run.idle);
  await wait(10);
  return run.heard();
}
(async () => {
  const inflight = radio({hold: rest("A")});
  inflight.say("A");
  await until(() => inflight.releases.length);
  inflight.press("silence");
  inflight.releases.forEach((release) => release());
  await until(inflight.idle);
  const playing = await pressedWhilePlaying(rest("A"), 2, "silence");
  const word = await pressedWhilePlaying(WORD, 1, "silence");
  const quiet = await pressedWhilePlaying(rest("A"), 2, "quiet");
  const failed = {
    silence503: await failedWhileRendering(503, "silence"), silence500: await failedWhileRendering(500, "silence"), quiet503: await failedWhileRendering(503, "quiet"),
  };
  const kept = radio({fail: 500, long: "burst", scale: 10});
  kept.say("A");
  await until(() => kept.heard().length === 2);
  kept.keep({squelch: 0.5});
  kept.keep({log: {tab: "all", chips: {}, q: "gate"}});
  await wait(20);
  const fallback = {heard: kept.heard(), stops: kept.stops()};
  const beeper = radio({});
  beeper.press("quiet");
  const quietBeeps = beeper.beeps;
  beeper.press("silence");
  const silenceBeeps = beeper.beeps;
  beeper.keep({squelch: 0.5});
  beeper.press("silence");
  const beeps = [quietBeeps, silenceBeeps, beeper.beeps];
  const natural = {};
  for (const flag of ["open", "tts"]) {
    const run = radio({long: rest("A"), bubbles: true});
    run.say("A");
    await until(() => run.heard().length === 2);
    if (flag === "open") {
      run.state.speech.gate = {open: false};
    } else {
      run.state.speech.tts = false;
    }
    run.finish();
    await until(run.idle);
    await wait(10);
    natural[flag] = {heard: run.heard(), reads: run.reads};
  }
  const renderedRun = radio({hold: rest("A")});
  renderedRun.say("A");
  await until(() => renderedRun.releases.length);
  renderedRun.state.speech.gate = {open: false};
  renderedRun.releases.forEach((release) => release());
  await until(renderedRun.idle);
  await wait(10);
  const renderedLine = renderedRun.heard();
  const suspended = radio({running: false});
  suspended.say("B");
  suspended.say("C");
  await until(suspended.idle);
  const started = suspended.sources.length;
  suspended.gesture = true;
  suspended.press("silence");
  await wait(20);
  console.log(JSON.stringify({
    inflight: {tts: inflight.log.filter(([event]) => event === "tts").map(([, text]) => text), heard: inflight.heard()},
    playing, word, quiet, failed, fallback, beeps, natural, renderedLine, suspended: {started, heard: suspended.heard(), stopped: suspended.sources.filter((source) => source.stopped).length},
  }));
})();
"""
PAGE_ALERTS = HUB / "templates" / "page-alerts.js"
BEEPS_PROBE = """
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(process.argv[1], "utf8");
const stub = () => undefined;
const stops = [];
let made = 0;
const audio = {
  currentTime: 0, destination: {},
  createOscillator: () => {
    made += 1;
    return {type: "", frequency: {value: 0}, connect: (node) => node, addEventListener: stub, start: stub, stop: (when) => stops.push(when === undefined ? "now" : "scheduled")};
  },
  createGain: () => ({gain: {setValueAtTime: stub, exponentialRampToValueAtTime: stub}, connect: (node) => node}),
};
const sandbox = {TONES: {mayday: [[880, 0, 0.2], [660, 0.25, 0.2]], radio: [[440, 0, 0.1]]}, duck: stub, context: () => audio};
vm.runInNewContext(code, sandbox);
sandbox.play("mayday", 0.8);
sandbox.play("radio", 0.5);
const now = () => stops.filter((kind) => kind === "now").length;
const queued = [made, now()];
sandbox.silenceBeeps();
const silenced = now();
sandbox.silenceBeeps();
console.log(JSON.stringify({queued, silenced, again: now()}));
"""


class TestSpeechModes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", MODES_PROBE, str(RADIOSET), str(VOICE_JS), str(PAGE_SPEECH)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_silence_pressed_while_the_rest_line_renders_starts_no_sound_once_it_arrives(self):
        self.assertEqual(self.data["inflight"], {"tts": [WORD, "this is A, over"], "heard": [[WORD, "auto"]]})

    def test_silence_pressed_while_the_rest_line_plays_stops_it_and_keeps_a_playing_procedure_word(self):
        self.assertEqual(self.data["playing"], {"heard": [[WORD, "auto"], ["this is A, over", "auto"]], "stops": ["this is A, over"]})
        self.assertEqual(self.data["word"], {"heard": [[WORD, "auto"]], "stops": []})

    def test_sounds_started_on_a_suspended_context_are_stopped_so_a_later_resume_plays_none_of_them(self):
        self.assertEqual(self.data["suspended"], {"started": 4, "heard": [], "stopped": 4})

    def test_a_rest_line_the_hub_holds_or_fails_after_silence_was_pressed_plays_no_fallback_burst(self):
        word = [WORD, "auto"]
        self.assertEqual(self.data["failed"], {"silence503": [word], "silence500": [word], "quiet503": [word, ["burst", "quiet"]]})

    def test_quiet_pressed_while_the_rest_line_plays_stops_it_and_plays_the_burst_instead(self):
        self.assertEqual(self.data["quiet"], {"heard": [[WORD, "auto"], ["this is A, over", "auto"], ["burst", "quiet"]], "stops": ["this is A, over"]})

    def test_a_volume_or_log_change_keeps_the_fallback_burst_of_a_failed_rest_line_playing(self):
        self.assertEqual(self.data["fallback"], {"heard": [[WORD, "auto"], ["burst", "auto"]], "stops": []})

    def test_only_the_switch_to_silence_stops_the_queued_alert_beeps_and_a_later_knob_drag_does_not(self):
        self.assertEqual(self.data["beeps"], [0, 1, 1])

    def test_a_gate_or_tts_change_after_a_line_ends_by_itself_voices_the_row_once_with_no_burst_and_no_bubble(self):
        voiced = {"heard": [[WORD, "auto"], ["this is A, over", "auto"]], "reads": 0}
        self.assertEqual(self.data["natural"], {"open": voiced, "tts": voiced})

    def test_a_gate_that_closes_while_the_rest_line_renders_still_plays_the_rendered_line(self):
        self.assertEqual(self.data["renderedLine"], [[WORD, "auto"], ["this is A, over", "auto"]])


class TestAlertBeeps(unittest.TestCase):
    def test_silencing_stops_every_beep_play_scheduled_and_forgets_it(self):
        done = subprocess.run(["node", "-e", BEEPS_PROBE, str(PAGE_ALERTS)], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), {"queued": [3, 0], "silenced": 3, "again": 3})


if __name__ == "__main__":
    unittest.main()
