from __future__ import annotations

import json
import subprocess
import unittest

from _radioset_support import RADIOSET, WORD
from hub_support import HUB
from kvb_orchestrator import council

PROBE = """
const R = require(process.argv[1]);
const input = JSON.parse(process.argv[2]);
const out = {};
for (const [name, args] of Object.entries(input)) {
  out[name] = args.map((call) => R[call[0]](...call.slice(1)));
}
out.constants = {key: R.KEY, modes: R.MODES, tones: R.TONES, classes: R.CLASSES, tabs: R.TABS, chips: R.CHIPS, defaults: R.DEFAULTS};
console.log(JSON.stringify(out));
"""
PAGE_LOAD = HUB / "templates" / "page-load.js"
STALE_PROBE = """
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(process.argv[1], "utf8");
const stub = () => undefined;
const settle = async () => {
  for (let round = 0; round < 8; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
function page() {
  const pending = [];
  const announced = [];
  const timers = [];
  const fetch = (url, options) => new Promise((resolve, reject) => {
    pending.push({resolve, reject});
    if (options && options.signal) {
      options.signal.addEventListener("abort", () => reject(new Error("aborted")));
    }
  });
  const context = {
    fetch, AbortController, STATE_TIMEOUT: 15000, windowQuery: () => "", FADE: 0, MOVE: 0,
    state: {now: 0, radio: []}, ui: {offline: false}, settingsSig: "", motion: {current: new Map([[1, 1]]), asOf: null},
    window: {getSelection: () => "", setTimeout: (run, ms) => timers.push({run, ms}), clearTimeout: stub}, document: {hidden: false},
    adoptSettings: stub, tuneMusic: stub, drawSky: stub, render: stub, drawTime: stub, drawAgent: stub, drawQueueJobs: stub, drawStream: stub, relayout: stub, pulses: stub, tick: stub,
    forgetRevealed: stub, matchRevealKeys: () => [], fieldMarksAll: stub, withHumans: (next) => next, drawPerson: stub,
  };
  context.announce = () => announced.push(context.state.now);
  vm.runInNewContext(code, context);
  return {context, pending, announced, timers};
}
const answer = (now) => ({ok: true, json: async () => ({now, radio: []})});
(async () => {
  const slow = page();
  slow.context.load();
  for (let ticket = 1; ticket <= 6; ticket += 1) {
    slow.context.load();
    slow.pending[ticket - 1].resolve(answer(ticket));
    await settle();
  }
  slow.pending[6].resolve(answer(7));
  await settle();
  const stale = page();
  stale.context.load();
  stale.context.load();
  stale.pending[1].resolve(answer(3));
  await settle();
  stale.pending[0].resolve(answer(2));
  await settle();
  const failing = page();
  failing.context.load();
  failing.context.load();
  failing.pending[1].resolve(answer(5));
  await settle();
  failing.pending[0].reject(new Error("503"));
  await settle();
  const lateError = failing.context.ui.offline;
  failing.context.load();
  failing.pending[2].reject(new Error("503"));
  await settle();
  const polling = page();
  polling.context.load();
  polling.context.poll();
  const busy = polling.pending.length;
  polling.pending[0].resolve(answer(1));
  await settle();
  polling.context.poll();
  const hung = page();
  for (let tick = 0; tick < 60; tick += 1) {
    hung.context.poll();
    await settle();
  }
  const stuck = [hung.pending.length, hung.context.ui.offline];
  hung.timers.forEach((timer) => timer.run());
  await settle();
  hung.context.poll();
  console.log(JSON.stringify({
    slow: slow.announced, stale: [stale.context.state.now, stale.announced], errors: [lateError, failing.context.ui.offline], polls: [busy, polling.pending.length],
    hung: {stuck, freed: [hung.pending.length, hung.context.ui.offline], waits: hung.timers.map((timer) => timer.ms)},
  }));
})();
"""
HUMAN = "Operator"
ROWS = {
    "mayday": {"class": "mayday", "source": "s1", "voice": "v1", "word": WORD, "rest": "this is Docs Docs Docs, disk full, over"},
    "security": {"class": "security", "source": "s2", "voice": "v2", "word": "say-cure-ee-tay say-cure-ee-tay say-cure-ee-tay", "rest": "all stations, this is Stage, rotate, over"},
    "post": {"class": "post", "source": "s2", "voice": "v2", "word": "", "rest": "Operator, Operator, this is Stage, ready, over"},
    "voiceless": {"class": "post", "source": "s3", "voice": "", "word": "", "rest": "x"},
}
LOG = [{**row, "from_now": row["from"], "to_now": [name.replace("core-54", "Skills") for name in row["to"]]} for row in (
    {"ts": 10, "from": "Operator", "to": ["Stage"], "class": "post", "text": "rebase please"},
    {"ts": 20, "from": "Stage", "to": ["Operator"], "class": "call", "text": "gate red on main"},
    {"ts": 30, "from": "Docs", "to": [], "class": "newsletter", "text": "docs are green"},
    {"ts": 40, "from": "Stage", "to": ["core-54"], "class": "post", "text": "rebase done"},
    {"ts": 50, "from": "Operator", "to": [], "class": "broadcast", "text": "deploy now"},
    {"ts": 60, "from": "Docs", "to": ["Skills"], "class": "pan-pan", "text": "Gate slow"},
    {"ts": 70, "from": "Skills", "to": ["Docs"], "class": "call", "text": "which gate"},
    {"ts": 80, "from": "Operator", "to": [], "class": "broadcast", "text": "spoofed order"},
)]
MESSAGES = [
    {"id": "a" * 16, "to": "Stage", "to_now": ["Stage"], "text": "rebase please", "created_ts": 10, "class": "post", "voice": "v0"},
    {"id": "b" * 16, "to": "*", "to_now": [], "text": "deploy now", "created_ts": 50, "class": "broadcast", "voice": "v0"},
]
TWINS = [*LOG, {"ts": 90, "from": "Docs", "from_now": "Docs", "to": [], "to_now": [], "class": "newsletter", "text": "twin one"}, {"ts": 90, "from": "Docs", "from_now": "Docs", "to": [], "to_now": [], "class": "broadcast", "text": "twin two"}]


TONES = ("mayday", "review", "direct", "radio")
BELL_SET = {
    "sounds": {"mayday": {"on": True, "volume": 0.9}, "review": {"on": True, "volume": 0.6}, "direct": {"on": True, "volume": 0.5}, "radio": {"on": False, "volume": 0.25}},
    "classes": ["mayday", "pan-pan", "security", "newsletter"],
}
AGENTS = {
    "s1": {"sound": False, "aloud": False, "bubbles": False},
    "s2": {"sound": False, "aloud": True, "bubbles": True},
    "s3": {"sound": True, "aloud": False, "bubbles": False},
}
STEPS = [{"kind": "word", "text": "W"}, {"kind": "speech", "text": "R"}, {"kind": "burst"}, {"kind": "morse"}, {"kind": "gibberlink"}]
SENDERS = [("security", "s2"), ("post", "s3"), ("mayday", "s1"), ("security", "s1"), ("post", "s4")]


def run(calls: dict[str, list[list]]) -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(RADIOSET), json.dumps(calls)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestRadioSetModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        defaults = {"mode": "auto", "fallback": "burst", "classes": ["mayday", "pan-pan", "security"],"sounds": {}, "squelch": 1, "log": {}}
        modes = ("auto", "quiet", "silence")
        lives = ({"tts": True, "open": True}, {"tts": True, "open": False}, {"tts": False, "open": True})
        plans = [["plan", ROWS[name], {**defaults, "mode": mode}, live] for mode in modes for live in lives for name in ROWS]
        plans += [["plan", ROWS["post"], {**defaults, "classes": ["mayday", "post"]}, lives[0]], ["plan", ROWS["post"], {**defaults, "classes": ["mayday", "post"], "mode": "quiet"}, lives[0]]]
        stored = [
            None, "broken", [], {"mode": "loud", "squelch": 2, "classes": ["post"], "muted": ["s2", "s2", "", 7, "s1"], "sounds": {"radio": {"on": "yes", "volume": 0.4}, "review": {"on": False, "volume": -1}}},
            {"mode": "quiet", "squelch": 0, "classes": ["security", "shout", "post", "call", "newsletter", "broadcast", "pan-pan"], "log": {"tab": "sent", "chips": {"class": "post", "from": 7, "to": "x" * 201}, "q": "gate"}},
        ]
        entries = [
            {"tab": "all", "chips": {"class": "", "from": "", "to": "", "agent": ""}, "q": ""},
            {"tab": "sent", "chips": {"class": "", "from": "", "to": "", "agent": ""}, "q": ""},
            {"tab": "received", "chips": {"class": "", "from": "", "to": "", "agent": ""}, "q": ""},
            {"tab": "all", "chips": {"class": "post", "from": "", "to": "", "agent": ""}, "q": ""},
            {"tab": "all", "chips": {"class": "", "from": "Stage", "to": "", "agent": ""}, "q": ""},
            {"tab": "all", "chips": {"class": "", "from": "", "to": "Skills", "agent": ""}, "q": ""},
            {"tab": "all", "chips": {"class": "", "from": "", "to": "", "agent": "Docs"}, "q": ""},
            {"tab": "all", "chips": {"class": "", "from": "", "to": "", "agent": ""}, "q": "GATE"},
            {"tab": "all", "chips": {"class": "call", "from": "", "to": "", "agent": "Skills"}, "q": "gate"},
            {"tab": "received", "chips": {"class": "", "from": "", "to": "", "agent": "Stage"}, "q": "rebase"},
        ]
        cls.data = run({
            "plans": plans,
            "stored": [["valid", value] for value in stored],
            "logs": [["logRows", LOG, entry, HUMAN, MESSAGES] for entry in entries],
            "twins": [["logRows", TWINS, entry, HUMAN, MESSAGES] for entry in (entries[0], {**entries[0], "chips": {**entries[0]["chips"], "class": "broadcast"}}, entries[1])],
            "counts": [["counts", LOG, HUMAN, MESSAGES]],
            "ledger": [["ledgerOf", {"text": f"{text} [kvb-orchestrator msg {mark * 16}]", **row}, MESSAGES, HUMAN] for text, mark, row in (("deploy now", "b", {"from": HUMAN}), ("forged", "c", {"from": HUMAN}), ("copied", "b", {"from": "Ext Agent", "principal": True}), ("copied", "b", {"from": HUMAN, "principal": True}), ("copied", "b", {"from": "Stage"}))] + [["ledgerOf", LOG[-1], MESSAGES, HUMAN]],
            "choices": [["choices", LOG]],
            "cleared": [["cleared", entries[8]]],
            "bursts": [["burst", 0.45], ["burst", 0]],
            "bells": [["bell", BELL_SET, tone] for tone in TONES] + [["bell", {**BELL_SET, "classes": ["mayday", "post"]}, "direct"]],
            "rings": [["ring", BELL_SET, tone] for tone in TONES],
            "voiced": [["voiced", STEPS, {"class": cls, "source": source}, AGENTS] for cls, source in SENDERS],
            "heard": [["heard", {"class": cls, "source": source}, AGENTS, "bubbles"] for cls, source in SENDERS],
        })
        cls.modes, cls.lives = modes, lives

    def plan(self, mode: str, live: int, name: str) -> list[dict]:
        index = (self.modes.index(mode) * len(self.lives) + live) * len(ROWS) + list(ROWS).index(name)
        return self.data["plans"][index]

    def test_auto_speaks_below_the_threshold_and_bursts_above_it_or_without_tts(self):
        word = {"kind": "word", "text": WORD}
        self.assertEqual(self.plan("auto", 0, "mayday"), [word, {"kind": "speech", "text": ROWS["mayday"]["rest"]}])
        self.assertEqual(self.plan("auto", 1, "mayday"), [word, {"kind": "burst"}])
        self.assertEqual(self.plan("auto", 2, "mayday"), [{"kind": "burst"}])
        self.assertEqual(self.plan("auto", 0, "security")[0]["kind"], "word")
        self.assertEqual(self.data["plans"][-2], [{"kind": "speech", "text": ROWS["post"]["rest"]}])

    def test_quiet_never_asks_for_speech_except_the_procedure_word(self):
        for live in range(len(self.lives)):
            for name in ("mayday", "security"):
                with self.subTest(live=live, name=name):
                    plan = self.plan("quiet", live, name)
                    self.assertEqual(plan[-1], {"kind": "burst"})
                    self.assertEqual([step["kind"] for step in plan[:-1]], ["word"] if self.lives[live]["tts"] else [])
        self.assertEqual(self.data["plans"][-1], [{"kind": "burst"}])

    def test_silence_plays_only_the_procedure_word(self):
        for live in range(len(self.lives)):
            with self.subTest(live=live):
                self.assertEqual(self.plan("silence", live, "mayday"), [{"kind": "word", "text": WORD}] if self.lives[live]["tts"] else [])
                self.assertEqual(self.plan("silence", live, "post"), [])

    def test_the_read_aloud_filters_skip_classes_but_never_a_mayday(self):
        for mode in self.modes:
            for live in range(len(self.lives)):
                with self.subTest(mode=mode, live=live):
                    self.assertEqual(self.plan(mode, live, "post"), [])
                    self.assertEqual(self.plan(mode, live, "voiceless"), [])
        self.assertNotEqual(self.plan("auto", 0, "security"), [])

    def test_each_row_bell_reads_off_tone_or_speak_from_its_tone_and_classes(self):
        self.assertEqual(self.data["bells"], ["speak", "tone", "tone", "off", "tone"])

    def test_a_bell_press_moves_off_to_tone_to_speak_and_a_row_without_classes_skips_speak(self):
        mayday, review, direct, radio = self.data["rings"]
        sounds = BELL_SET["sounds"]
        self.assertEqual((mayday["sounds"]["mayday"], mayday["classes"]), ({**sounds["mayday"], "on": False}, ["newsletter"]))
        self.assertEqual((review["sounds"]["review"]["on"], review["classes"]), (False, BELL_SET["classes"]))
        self.assertEqual((direct["sounds"]["direct"]["on"], direct["classes"]), (True, [*BELL_SET["classes"], "post", "call"]))
        self.assertEqual((radio["sounds"]["radio"], radio["classes"]), ({**sounds["radio"], "on": True}, ["mayday", "pan-pan", "security"]))
        self.assertEqual(mayday["sounds"]["review"], sounds["review"])

    def test_an_agents_own_switches_drop_its_spoken_steps_sounds_or_bubble_but_never_a_mayday(self):
        word, speech, burst, morse, gibberlink = STEPS
        self.assertEqual(self.data["voiced"], [[word, speech], [burst, morse, gibberlink], STEPS, [], STEPS])
        self.assertEqual(self.data["heard"], [True, False, True, False, True])

    def test_the_burst_is_band_passed_noise_of_about_0_6_seconds_at_the_given_loudness(self):
        loud, silent = self.data["bursts"]
        self.assertTrue(0.4 <= loud["seconds"] <= 0.8, loud)
        self.assertEqual((loud["gain"], silent["gain"]), (0.45, 0))
        self.assertTrue(300 <= loud["frequency"] <= 3400 and loud["q"] > 0, loud)

    def test_the_stored_radio_set_is_normalised_and_mayday_stays_read_aloud(self):
        defaults = self.data["constants"]["defaults"]
        empty, broken, listed, wrong, chosen = self.data["stored"]
        self.assertEqual((empty, broken, listed), (defaults, defaults, defaults))
        self.assertEqual(defaults["mode"], "auto")
        self.assertEqual(self.data["constants"]["key"], "kvb-orchestrator.radio")
        self.assertEqual((wrong["mode"], wrong["squelch"], wrong["classes"], "muted" in wrong), ("auto", 1, ["post", "mayday"], False))
        self.assertEqual(wrong["sounds"]["radio"], {"on": False, "volume": 0.4})
        self.assertEqual(wrong["sounds"]["review"], {"on": False, "volume": 0.6})
        self.assertEqual((chosen["mode"], chosen["squelch"], chosen["classes"]), ("quiet", 0, list(council.CLASSES)))
        self.assertEqual(chosen["log"], {"tab": "sent", "chips": {"class": "post", "from": "", "to": "", "agent": ""}, "q": "gate"})
        self.assertEqual(self.data["constants"]["classes"], list(council.CLASSES))
        self.assertEqual(self.data["constants"]["tones"], ["mayday", "review", "direct", "radio"])

    def test_the_log_tabs_chips_and_search_combine_with_and_newest_first(self):
        texts = [[row["text"] for row in rows] for rows in self.data["logs"]]
        self.assertEqual(texts[0], [row["text"] for row in reversed(LOG)])
        self.assertEqual(texts[1], ["deploy now", "rebase please"])
        self.assertEqual(texts[2], ["spoofed order", "Gate slow", "deploy now", "docs are green", "gate red on main"])
        self.assertEqual(texts[3], ["rebase done", "rebase please"])
        self.assertEqual(texts[4], ["rebase done", "gate red on main"])
        self.assertEqual(texts[5], ["Gate slow", "rebase done"])
        self.assertEqual(texts[6], ["which gate", "Gate slow", "docs are green"])
        self.assertEqual(texts[7], ["which gate", "Gate slow", "gate red on main"])
        self.assertEqual(texts[8], ["which gate"])
        self.assertEqual(texts[9], [])
        self.assertEqual(self.data["counts"], [{"sent": 2, "received": 5, "all": 8}])
        self.assertEqual(self.data["choices"][0]["class"], ["post", "call", "newsletter", "broadcast", "pan-pan"])
        self.assertEqual(self.data["choices"][0]["agent"], ["Docs", "Operator", "Skills", "Stage"])
        self.assertEqual(self.data["cleared"], [{"tab": "all", "chips": {"class": "", "from": "", "to": "", "agent": ""}, "q": ""}])

    def test_every_log_row_has_a_unique_key_that_a_filter_keeps_and_twins_of_one_time_and_sender_differ(self):
        everything, broadcasts, sent = ({row["text"]: row["key"] for row in rows} for rows in self.data["twins"])
        self.assertEqual(len(set(everything.values())), len(TWINS), everything)
        self.assertEqual((everything["twin one"], everything["twin two"]), ("90 Docs 0", "90 Docs 1"), everything)
        self.assertEqual(broadcasts, {text: everything[text] for text in broadcasts}, broadcasts)
        self.assertIn("twin two", broadcasts)
        self.assertEqual(sent, {"deploy now": f"sent {'b' * 16} 0", "rebase please": f"sent {'a' * 16} 0"}, sent)

    def test_sent_comes_from_the_hub_ledger_and_a_row_only_named_operator_is_not_sent(self):
        sent = self.data["logs"][1]
        self.assertEqual([(row["to"], row["class"], row["sent"]) for row in sent], [([], "broadcast", True), (["Stage"], "post", True)])
        self.assertNotIn("spoofed order", [row["text"] for row in sent])
        self.assertEqual(self.data["ledger"], [MESSAGES[1], None, None, None, None, None])


class TestStaleState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", STALE_PROBE, str(PAGE_LOAD)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_every_answer_newer_than_the_applied_one_applies_even_while_slower_requests_overlap(self):
        self.assertEqual(self.data["slow"], [1, 2, 3, 4, 5, 6, 7])

    def test_an_answer_older_than_the_applied_one_is_dropped_so_no_radio_row_is_announced_twice(self):
        self.assertEqual(self.data["stale"], [3, [3]])

    def test_only_a_failure_newer_than_the_applied_answer_marks_the_page_offline(self):
        self.assertEqual(self.data["errors"], [False, True])

    def test_the_poller_skips_its_tick_while_a_request_is_in_flight(self):
        self.assertEqual(self.data["polls"], [1, 2])

    def test_a_hung_state_request_is_aborted_after_its_timeout_marks_the_page_offline_and_frees_the_poller(self):
        self.assertEqual(self.data["hung"], {"stuck": [1, False], "freed": [2, True], "waits": [15000, 15000]})


if __name__ == "__main__":
    unittest.main()
