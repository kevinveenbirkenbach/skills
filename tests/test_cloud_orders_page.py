"""The page between the board, the passkey and the parts that draw orders to cloud agents."""

from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB, runner, signing

TEMPLATES = HUB / "templates"
PROBE = r"""
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const log = {proofs: [], sent: [], toasts: [], reads: 0};
const lane = (topic, number, more) => ({topic, repository: "o/r", state: "working", account: "account-1", status: null, messages: [], questions: [], pull: {number}, ...more});
const make = (tag, attrs, children) => {
  const node = {tag, attrs: attrs || {}, dataset: {}, children: children.flat(Infinity).filter(Boolean)};
  node.replaceChildren = (...next) => { node.children = next; };
  node.value = "";
  node.focus = () => { stubs.document.activeElement = node; };
  return node;
};
const textOf = (node) => (node && typeof node === "object" ? node.children.map(textOf).join("") : String(node));
const world = {lists: [], orders: [], stop: {state: "off", at: null, repositories: []}, sign: () => ({proof: {signed: true}}), post: () => ({ok: true, status: 200, data: {job: "j1", status: "queued"}}), now: 1000};
const stubs = {
  cloudBoard: {data: {lanes: []}}, CLOUD_POLL: 60, SignItems: require(input.signitems), CloudBoard: require(input.cloudboard),
  h: (tag, attrs, ...children) => make(tag, attrs, children), icon: () => null, revealed: String, nowSeconds: () => world.now, hexOf: (bytes) => Buffer.from(bytes).toString("hex"),
  toast: (title, lines, ok) => log.toasts.push([title, lines, ok]), fail: (result) => [`${result.status} ${result.text}`],
  proofFor: async (entries, label, handled, expected) => { log.proofs.push({entries, label, expected}); const found = world.sign(entries[0]); return found && found.refused ? (handled(found.refused), null) : found; },
  sendJson: async (path, body) => { log.sent.push({path, body}); return world.post(body.item); },
  getJson: async () => ({ok: true, status: 200, data: {orders: world.orders.length > 1 ? world.orders.shift() : world.orders[0] || [], standing: null, stop: world.stop}}),
  fetchCloudAgents: async () => { log.reads += 1; if (world.lists.length) stubs.cloudBoard.data = {...stubs.cloudBoard.data, lanes: world.lists.shift()}; },
  setTimeout: (run) => setImmediate(run), clearTimeout: () => {},
  document: {activeElement: null}, sheetDraft: () => {}, HUMAN: "Operator", stampOf: (ts) => ts, absolute: {format: (at) => `[${at}]`}, cloudLink: () => null,
};
const source = fs.readFileSync(input.source, "utf8");
const P = new Function(...Object.keys(stubs), `${source}\nreturn {cloudOrders, cloudOrderBox, paintCloudOrders, cloudOrderText, cloudStopText, cloudSaid, cloudHandoverButton, cloudSend, cloudStop};`)(...Object.values(stubs));
const reset = () => { for (const key of ["proofs", "sent", "toasts"]) log[key] = []; log.reads = 0; world.lists = []; world.orders = []; };
const row = (key, state, reason) => ({key, state, reason});
const shown = (more) => ({job: "j1", id: "", action: "say", keys: ["o/r#7", "o/r#8"], status: "running", created: 880, finished: null, rows: [], words: [], ...more});
(async () => {
  const out = {};
  stubs.cloudBoard.data = {accounts: [{label: "account-2", limit_until: "2026-12-25T02:00:00Z"}], lanes: [lane("walle-tv", 7, {status: {state: "stopped"}, messages: [{id: "m-1"}]}), lane("core-perf", 8, {state: "quiet"}), lane("full", 9, {account: "account-2"}), lane("over", 10, {state: "merged"}), {...lane("early", 0), pull: null}]};
  const box = P.cloudOrderBox();
  const partOf = (name) => box.children.find((part) => part.attrs.class === name);

  reset();
  world.post = (item) => { world.orders = [[shown({id: item.id, rows: [row("o/r#7", "waiting", ""), row("o/r#8", "waiting", "")]})], [shown({id: item.id, status: "failed", rows: [row("o/r#7", "sent", ""), row("o/r#8", "failed", "closed")]})]]; return {ok: true, status: 200, data: {job: "j1"}}; };
  out.answers = await P.cloudSend({keys: ["o/r#8", "o/r#7"], kind: "say", text: "Take 443"});
  out.said = {entries: log.proofs[0].entries, expected: log.proofs[0].expected, label: log.proofs[0].label, sent: log.sent};
  out.line = textOf(partOf("cloud-order-line"));

  reset();
  world.sign = () => null;
  out.labels = {};
  for (const action of ["say", "handover", "stop", "go"]) {
    await (action === "stop" || action === "go" ? P.cloudStop(action === "stop") : P.cloudSend({keys: ["o/r#7", "o/r#8"], kind: action, text: action === "say" ? "Take 443" : ""}));
    out.labels[action] = log.proofs.at(-1).label;
  }

  reset();
  world.sign = () => null;
  out.cancelled = {answers: await P.cloudSend({keys: ["o/r#7"], kind: "say", text: "x"}), sent: log.sent.length};
  world.sign = () => ({refused: {ok: false, status: 409, text: "", data: {status: "changed", gone: ["o/r#7"]}}});
  out.stale = {answers: await P.cloudSend({keys: ["o/r#7"], kind: "say", text: "x"}), sent: log.sent.length, reads: log.reads};
  out.gone = {answers: await P.cloudSend({keys: ["o/r#4711"], kind: "say", text: "x"}), proofs: log.proofs.length};

  reset();
  world.sign = () => null;
  out.lengths = {};
  for (const [name, text] of Object.entries({whole: "\u{1F600}".repeat(19000), long: "x".repeat(19001), escaped: "<!--".repeat(3000)})) {
    await P.cloudSend({keys: ["o/r#7"], kind: "say", text});
    out.lengths[name] = {asked: log.proofs.length, text};
    log.proofs = [];
  }

  reset();
  let first = true;
  world.sign = () => { if (first) { first = false; return {refused: {ok: false, status: 409, text: "", data: {status: "changed"}}}; } return {proof: {signed: true}}; };
  world.post = () => ({ok: true, status: 200, data: {job: "j2"}});
  world.lists = [[lane("walle-tv", 7), lane("core-perf", 8)], [lane("core-perf", 8), lane("new-one", 11)]];
  out.stop = {answer: await P.cloudStop(true), item: log.sent[0].body.item, label: log.proofs[1].label, asked: log.proofs.length};

  reset();
  world.lists = [Array.from({length: 64}, (_, index) => lane(`a${index}`, index + 1))];
  out.many = {answer: await P.cloudStop(false), targets: log.sent[0].body.item.targets.length, action: log.sent[0].body.item.action, toasts: log.toasts.map(([title]) => title)};
  world.post = () => ({ok: false, status: 409, text: "", data: {status: "running"}});
  out.running = await P.cloudStop(false);

  const wait = "GitHub does not answer; it is tried again by itself";
  out.texts = [
    shown({status: "queued"}), shown({rows: [row("o/r#7", "sent", ""), row("o/r#8", "waiting", wait)]}),
    shown({action: "stop", status: "failed", words: ["GitHub stop: exit 1", "GitHub | o/broken: GitHub did not answer"], rows: [row("o/r#7", "sent", ""), row("o/r#8", "sent", "")]}),
    shown({action: "stop", words: ["GitHub stop: done", "GitHub | o/r on"], rows: [row("o/r#7", "sent", ""), row("o/r#8", "sent", "")]}), shown({status: "refused", words: ["refused: a secret in line 1"]}),
  ].map((order) => P.cloudOrderText(order, 1000));

  reset();
  const at = Date.parse("2026-12-23T02:00:00Z") / 1000;
  const status = (state) => ({state});
  const standing = shown({id: "0123456789abcdef", action: "stop", status: "done", created: at});
  const github = (when, ...states) => ({state: "partly", at: when, repositories: states.map((stop, index) => ({name: `o/r${index}`, stop, note: ""}))});
  const lanes = [lane("sure", 1, {state: "needs an answer", status: status("stopped")}), lane("slow", 2, {status: status("working")}), lane("mute", 3, {status: null}), lane("over", 4, {state: "done", status: status("done")}), {...lane("bare", 0, {status: null}), pull: null}, lane("later", 5, {state: "not started", status: null})]
    ;
  const told = (more, t) => { Object.assign(P.cloudOrders, {standing, stop: github("2026-12-23T02:01:00Z", "on", "off"), ...more}); stubs.cloudBoard.data = {lanes, t}; P.paintCloudOrders(); return P.cloudStopText(at + 300); };
  out.told = {
    fresh: told({}, at + 200), old: told({}, at - 10), unlooked: told({stop: github("2026-12-23T01:59:00Z", "on", "off")}, at + 200),
    gone: told({standing: {...standing, action: "go"}, stop: {...github("2026-12-23T02:01:00Z", "off"), state: "off"}}, at + 200),
    foreign: told({standing: null}, at + 200),
  };
  const button = (kind) => box.children.find((part) => part.attrs["data-cloud-switch"] === kind);
  out.buttons = [{}, {standing: {...standing, action: "go"}, stop: {...github(null, "off"), state: "off"}}].map((more) => { told(more, at + 200); return [button("stop").hidden === true, button("go").hidden]; });
  told({}, at + 200);
  button("go").focus();
  told({standing: null, stop: {...github(null, "off"), state: "off"}}, at + 200);
  out.focus = stubs.document.activeElement === button("stop");

  const asked = (one) => { stubs.cloudBoard.data = {lanes: [one]}; return P.cloudHandoverButton(one) !== null; };
  out.asked = Object.fromEntries(["working", "needs an answer", "silent", "at the limit", "stopped", "done", "handed over", "wrong user", "closed", "merged"].map((state) => [state, asked(lane("a", 1, {state}))]));
  out.askedBare = asked({...lane("a", 1), pull: null});

  const heard = (more) => ({id: "m-1", kind: "say", from: "Operator", at: "2026-12-23T02:05:00Z", read: false, answered: false, ...more});
  const order = shown({created: at + 600, keys: ["o/r#1"], status: "done", rows: [row("o/r#1", "sent", "")]});
  const said = (messages, orders) => { stubs.cloudBoard.data = {lanes: [lane("a", 1, {messages})]}; P.cloudOrders.orders = orders; return P.cloudSaid("o/r#1"); };
  out.became = {
    none: said([heard({from: "Skills"}), heard({kind: "stop"})], []), read: said([heard({answered: true}), heard({read: true})], []), newer: said([heard({answered: true})], [order]), arrived: said([heard({at: "2026-12-23T02:10:01Z", read: true})], [order]),
    failed: said([], [{...order, status: "failed", rows: [row("o/r#1", "failed", "closed")]}]), queued: said([], [{...order, status: "queued", rows: []}]), refused: said([], [{...order, status: "refused", rows: [], words: ["refused: a secret"]}]),
  };
  console.log(JSON.stringify(out));
})();
"""


class TestGlue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = {"source": str(TEMPLATES / "page-cloudorders.js"), "signitems": str(TEMPLATES / "signitems.js"), "cloudboard": str(TEMPLATES / "cloudboard.js")}
        done = subprocess.run(["node", "-e", PROBE], input=json.dumps(paths), capture_output=True, text=True, timeout=60, check=False)
        if done.returncode:
            raise AssertionError(done.stderr)
        cls.out = json.loads(done.stdout)

    def test_a_stop_that_stands_tells_since_when_by_which_order_and_who_has_confirmed_it(self):
        told = self.out["told"]
        since, agents, rules = told["fresh"]
        for word in ("[1797991200]", "for 5 min", "0123456789abcdef"):
            self.assertIn(word, since)
        self.assertEqual(agents, "1 of 4 agents confirmed it: sure. Not yet: slow, mute, bare")
        self.assertIn("in 1 of 2 repositories, not in o/r1", rules)
        self.assertEqual((told["gone"], len(told["foreign"])), ([], 1))
        self.assertIn("though no stop of this hub stands", told["foreign"][0])

    def test_what_was_looked_at_before_the_stop_confirms_nothing(self):
        self.assertTrue(self.out["told"]["old"][1].startswith("0 of 4 agents confirmed it. Not yet: sure, slow, mute, bare. The list is older than the stop"))
        self.assertNotIn("repositories", self.out["told"]["unlooked"][2])

    def test_go_on_is_offered_only_while_a_stop_stands_and_the_focus_is_not_lost_with_it(self):
        self.assertEqual((self.out["buttons"], self.out["focus"]), ([[False, False], [False, True]], True))

    def test_only_an_agent_a_message_can_reach_and_that_still_works_is_asked_to_hand_over(self):
        self.assertEqual([state for state, asked in self.out["asked"].items() if not asked], ["done", "handed over", "wrong user", "closed", "merged"])
        self.assertFalse(self.out["askedBare"])

    def test_the_form_tells_what_became_of_the_newest_message_of_the_operator(self):
        ends = {name: words.partition(": ")[2] for name, words in self.out["became"].items()}
        self.assertEqual(ends, {"none": "", "read": "read", "newer": "sent, not read yet", "arrived": "read", "failed": "not sent: closed", "queued": "waits for the runner of this host", "refused": "not sent: refused: a secret"})

    def test_the_passkey_signs_the_very_item_the_hub_gets_and_the_prompt_names_whom_and_what(self):
        said = self.out["said"]
        item = said["entries"][0]
        self.assertIsNone(signing.cloud_problem(item))
        self.assertEqual((said["entries"], said["sent"]), (said["expected"], [{"path": "/api/cloud/orders", "body": {"item": item, "proof": {"signed": True}}}]))
        self.assertEqual((item["action"], item["text"], [target["topic"] for target in item["targets"]]), ("say", "Take 443", ["walle-tv", "core-perf"]))
        for word in ("Message", "2 cloud agents", "walle-tv", "core-perf", "Take 443"):
            self.assertIn(word, said["label"])

    def test_the_prompt_names_every_pull_request_and_the_very_words_that_go_out(self):
        for action, words in {**runner.cloudorders.WORDS, "say": "Take 443"}.items():
            with self.subTest(action):
                for shown in ("walle-tv (o/r#7)", "core-perf (o/r#8)", words):
                    self.assertIn(shown, self.out["labels"][action])

    def test_each_agent_gets_its_own_result_once_the_order_ended(self):
        self.assertEqual(self.out["answers"], [{"key": "o/r#8", "ok": False, "reason": "closed"}, {"key": "o/r#7", "ok": True, "reason": ""}])
        self.assertIn("1 of 2 sent, 1 failed: closed", self.out["line"])

    def test_nothing_goes_out_without_the_passkey_or_with_an_old_list(self):
        self.assertEqual((self.out["cancelled"]["answers"][0]["ok"], self.out["cancelled"]["sent"]), (False, 0))
        self.assertEqual((self.out["stale"]["answers"][0]["ok"], self.out["stale"]["sent"], self.out["stale"]["reads"]), (False, 0, 1))
        self.assertIn("the list of cloud agents changed", self.out["stale"]["answers"][0]["reason"])
        self.assertEqual((self.out["gone"]["answers"][0]["ok"], self.out["gone"]["proofs"]), (False, 2))

    def test_the_passkey_is_asked_for_exactly_the_texts_the_hub_takes(self):
        target = [{"repo": "o/r", "number": 7, "topic": "walle-tv"}]
        for name, found in self.out["lengths"].items():
            with self.subTest(name):
                self.assertEqual(found["asked"] == 1, signing.cloud_problem(signing.cloud_item("say", target, found["text"], "0" * 16)) is None)
        self.assertEqual([found["asked"] for found in self.out["lengths"].values()], [1, 0, 0])

    def test_a_stop_takes_the_newest_list_and_asks_once_more_when_it_changed_meanwhile(self):
        stop = self.out["stop"]
        self.assertEqual((stop["answer"], stop["asked"]), ({"ok": True, "reason": ""}, 2))
        self.assertEqual((stop["item"]["action"], stop["item"]["text"], [target["topic"] for target in stop["item"]["targets"]]), ("stop", "", ["core-perf", "new-one"]))
        self.assertIsNone(signing.cloud_problem(stop["item"]))
        self.assertIn("Stop, 2 cloud agents", stop["label"])

    def test_more_agents_than_one_signature_reaches_are_said_so(self):
        many = self.out["many"]
        self.assertEqual((many["answer"]["ok"], many["targets"], many["action"], many["toasts"]), (True, 60, "go", ["4 cloud agents get no message"]))
        self.assertEqual((self.out["running"]["ok"], self.out["running"]["reason"]), (False, "the last one of this kind still runs"))

    def test_the_line_tells_a_silent_github_since_when_and_which_repository_failed(self):
        queued, silent, broken, closed, refused = self.out["texts"]
        self.assertIn("waits for the runner of this host", queued)
        self.assertIn("1 of 2 sent, 1 wait: GitHub does not answer", silent)
        self.assertIn("for 2 min", silent)
        self.assertIn("o/broken: GitHub did not answer", broken)
        self.assertNotIn("o/r on", closed)
        self.assertEqual(refused, "Message: refused: a secret in line 1")


if __name__ == "__main__":
    unittest.main()
