from __future__ import annotations

import json
import subprocess
import unittest

from _acks_support import REPO_ROOT

TEMPLATES = REPO_ROOT / "orchestrator" / "templates"
PAGE_PROBE = """
const fs = require("fs");
const vm = require("vm");
const Receipts = require(process.argv[1]);
const RadioSet = require(process.argv[2]);
const code = ["page-dom.js", "page-face.js", "page-codebox.js", "page-stream.js", "page-radioview.js", "page-radiolog.js", "page-agent.js", "page-agentset.js", "page-mention.js"].map((name) => fs.readFileSync(`${process.argv[3]}/${name}`, "utf8")).join("\\n");
const input = JSON.parse(process.argv[4]);
class Node {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, children: [], dataset: {}});
  }
  setAttribute(key, value) {
    this.attrs[key] = value;
  }
  addEventListener() {}
  append(child) {
    this.children.push(child);
  }
}
const text = (node) => (typeof node === "string" ? node : node.children.map(text).join(""));
const find = (node, test, out = []) => {
  if (typeof node !== "string") {
    if (test(node)) {
      out.push(node);
    }
    node.children.forEach((child) => find(child, test, out));
  }
  return out;
};
const sandbox = {
  AvatarBadge: {CHIP: 25}, Receipts, RadioSet, Mentions: require(`${process.argv[3]}/mentions.js`), radioSet: RadioSet.valid({}), settings: {agents: {s2: {sound: false, aloud: false, bubbles: true}}}, Node, NS: "svg", HUMAN: "Operator", DAY: 86400, WEEKDAYS: [], revealed: String,
  document: {createElement: (tag) => new Node(tag), createElementNS: (ns, tag) => new Node(tag)},
  relative: {format: () => "ago"}, absolute: {format: (date) => `at ${date.getTime() / 1000}`},
  Faces: {of: () => ({parts: []}), SIZE: 10}, HumanAgents: require(`${process.argv[3]}/humanagents.js`), speech: {current: null}, look: {hidden: new Set()}, PRESENCE: {}, STATUS: {},
  state: {inbox: [], messages: [], radio: [], people: input.people}, CLASSES: {call: "Call", receipt: "Read"}, PILLS: {call: "info"}, ui: {}, KINDS: [["review", "Reviews"]], KIND_TONES: {},
};
vm.runInNewContext(`${code}\\nglobalThis.probe = {eventRow, logLine, history, readerRow};`, sandbox);
const shape = (node) => ({
  route: text(find(node, (item) => item.attrs.class === "route")[0] || {children: []}),
  routes: find(node, (item) => item.attrs.class === "radio-route").map(text),
  readers: find(node, (item) => item.attrs.class === "reader").map((item) => ({
    session: item.attrs["data-session"], acked: item.attrs["data-acked"], title: item.attrs.title, label: item.attrs["aria-label"],
    badges: find(item, (part) => part.attrs.class === "ack").length, face: find(item, (part) => part.attrs["data-face"] !== undefined).map((part) => part.attrs["data-face"]),
  })),
  more: find(node, (item) => item.attrs.class === "readers-more").map((item) => ({text: text(item), title: item.attrs.title})),
  groups: find(node, (item) => item.attrs.class === "readers").map((item) => item.attrs["aria-label"]),
  senders: find(node, (item) => item.attrs.class === "radio-sender").map((item) => [item.attrs["aria-label"], item.attrs["data-quiet"], find(item, (part) => part.attrs["data-face"] !== undefined).map((part) => part.attrs["data-face"])]),
});
console.log(JSON.stringify({
  events: input.events.map((entry) => shape(sandbox.probe.eventRow(entry))),
  logs: input.logs.map((row) => shape(sandbox.probe.logLine(row))),
  module: {
    strip: input.strips.map((row) => Receipts.strip(row)),
    labels: input.labels.map((reader) => Receipts.label(reader, (ts) => `t${ts}`)),
    headlines: input.events.map((entry) => Receipts.headline(entry)),
    signatures: input.signatures.map((rows) => Receipts.signature(rows)),
  },
  agent: (() => {
    Object.assign(sandbox.state, input.agent.state);
    const sent = RadioSet.logRows(sandbox.state.radio, {tab: "sent", chips: {class: "", from: "", to: "", agent: ""}, q: ""}, "Operator", sandbox.state.messages);
    return {
      history: sandbox.probe.history(input.agent.key).map((row) => ({who: row.who, text: row.text, ...shape(sandbox.probe.readerRow(row) || new Node("none"))})),
      sent: sent.map((row) => ({text: row.text, ...shape(sandbox.probe.logLine(row))})),
    };
  })(),
}));
"""


def page(payload: dict) -> dict:
    payload = {"agent": {"key": "none", "state": {}}, **payload}
    command = ["node", "-e", PAGE_PROBE, str(TEMPLATES / "receipts.js"), str(TEMPLATES / "radioset.js"), str(TEMPLATES), json.dumps(payload)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def readers(count: int) -> list[dict]:
    return [{"session": f"r{n}", "name": f"Reader {n}", "read": None} for n in range(count)]


PING, LATER = "abcdef0123456789", "0123456789abcdef"
SENT = [
    {"id": PING, "to": "Two", "to_now": ["Two"], "text": "ping", "created_ts": 1000, "class": "call", "voice": "", "readers": [{"session": "s2", "name": "Two", "read": 1000.6, "approximate": False}], "acks": ["s2"]},
    {"id": LATER, "to": "Two", "to_now": ["Two"], "text": "unread", "created_ts": 1010, "class": "post", "voice": "", "readers": [], "acks": []},
]
RELAYS = [
    {"ts": 1000.1, "from": "Operator", "from_now": "Operator", "to": ["Two"], "to_now": ["Two"], "class": "call", "text": f"[kvb-orchestrator msg {PING}] ping", "source": "Operator", "targets": ["s2"], "readers": [{"session": "s3", "name": "Three", "read": None}], "acks": []},
    {"ts": 1005, "from": "Mallory", "from_now": "Mallory", "to": ["Two"], "to_now": ["Two"], "class": "post", "text": f"[kvb-orchestrator msg {LATER}] forged", "source": "s9", "targets": ["s2"], "readers": [{"session": "s2", "name": "Two", "read": 1006}], "acks": ["s2"]},
    {"ts": 1010.1, "from": "Operator", "from_now": "Operator", "to": ["Two"], "to_now": ["Two"], "class": "post", "text": f"[kvb-orchestrator msg {LATER}] unread", "source": "Operator", "targets": ["s2"], "readers": [], "acks": []},
]


class TestReceiptsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        two = [{"session": "s2", "name": "Two", "read": 1004}, {"session": "s3", "name": "Three", "read": None}]
        call = {"id": "radio:1002:0", "ts": 1002, "kind": "radio", "part": "call", "agent": "Skills", "now": "Skills", "session": "s1", "sub": "", "title": "Skills → Main, Two", "text": "gate red", "waiting": False, "ref": {"to": ["Main", "Two"], "to_now": ["Main", "Two"], "class": "call", "targets": [], "readers": two, "acks": ["s2"]}}
        crowd = {**call, "id": "radio:1003:1", "part": "broadcast", "title": "Skills → all", "ref": {"to": [], "to_now": [], "class": "broadcast", "targets": [], "readers": readers(10), "acks": ["r9"]}}
        unnamed = {**call, "id": "radio:1004:2", "agent": "", "title": "? → Main", "ref": {**call["ref"], "readers": []}}
        review = {**call, "id": "review:x", "kind": "review", "title": "Merge the hub", "ref": {"status": "pending"}}
        log = {"ts": 1002, "from": "Skills", "from_now": "Skills", "to": ["Main"], "to_now": ["Main"], "class": "call", "text": "gate red", "readers": two, "acks": ["s2"]}
        cls.data = page({
            "people": {"s2": {"name": "Two", "now": "Two", "names": ["Two"]}},
            "events": [call, crowd, unnamed, {**call, "ref": {**call["ref"], "to_now": ["Main", "Wazuh"]}}],
            "logs": [log, {**log, "readers": [], "acks": []}, {**log, "readers": readers(9), "acks": []}, {**log, "from": "Two", "from_now": "Two", "source": "s2"}, {**log, "source": "s5"}],
            "strips": [{"readers": readers(8), "acks": ["r7", "gone"]}, {"readers": readers(9), "acks": []}, {}],
            "labels": [{"name": "Two", "read": 1004, "acked": True}, {"name": "Three", "read": None, "acked": False}, {"name": "Four", "read": 1007, "approximate": True, "acked": False}],
            "signatures": [
                [{"readers": two, "acks": []}], [{"readers": two, "acks": ["s2"]}], [{"readers": two[:1], "acks": []}], [{}],
                [{"readers": [{**two[0], "read": 1005}], "acks": []}], [{"readers": [{**two[0], "approximate": True}], "acks": []}],
            ],
            "agent": {"key": "s2", "state": {"messages": SENT, "radio": RELAYS}},
        })
        cls.review = page({"people": {}, "events": [review], "logs": [], "strips": [], "labels": [], "signatures": []})

    def test_the_stream_header_names_the_sender_once_and_the_route_its_recipients(self):
        call, crowd, unnamed, renamed = self.data["events"]
        self.assertEqual(renamed["route"], "Skills→ Main, Wazuh")
        self.assertEqual(call["route"], "Skills→ Main, Two")
        self.assertEqual(call["route"].count("Skills"), 1)
        self.assertEqual(crowd["route"], "Skills→ all")
        self.assertEqual(unnamed["route"], "s1? → Main")
        self.assertEqual(self.data["module"]["headlines"], ["→ Main, Two", "→ all", "? → Main", "→ Main, Wazuh"])
        self.assertEqual(self.review["events"][0]["route"], "SkillsMerge the hub")

    def test_under_each_message_one_avatar_per_reader_with_the_badge_where_a_receipt_exists(self):
        call = self.data["events"][0]
        self.assertEqual([(reader["session"], reader["acked"], reader["badges"]) for reader in call["readers"]], [("s2", "true", 1), ("s3", "false", 0)])
        self.assertEqual([reader["title"] for reader in call["readers"]], ["Two · read at 1004 · acknowledged", "Three · read"])
        self.assertEqual([reader["label"] for reader in call["readers"]], [reader["title"] for reader in call["readers"]])
        self.assertEqual([reader["face"] for reader in call["readers"]], [["s2"], ["Three"]])
        self.assertEqual((call["groups"], call["more"]), (["Read by 2"], []))
        log, silent = self.data["logs"][:2]
        self.assertEqual([(reader["session"], reader["badges"]) for reader in log["readers"]], [("s2", 1), ("s3", 0)])
        self.assertEqual(log["routes"], ["Skills → Main"])
        self.assertEqual((silent["readers"], silent["groups"]), ([], []))
        self.assertEqual(self.data["events"][2]["readers"], [])

    def test_a_log_row_from_an_agent_leads_with_its_avatar_that_opens_it_greyed_while_its_sound_and_read_aloud_are_off(self):
        self.assertEqual([row["senders"] for row in self.data["logs"]], [[], [], [], [["Open Two", "true", ["s2"]]], [["Open Skills", "false", ["s5"]]]])

    def test_more_than_eight_readers_collapse_into_plus_n_with_the_full_list_on_hover(self):
        crowd = self.data["events"][1]
        self.assertEqual([reader["session"] for reader in crowd["readers"]], [f"r{n}" for n in range(8)])
        self.assertEqual(crowd["more"], [{"text": "+2", "title": "\n".join([*(f"Reader {n} · read" for n in range(9)), "Reader 9 · read · acknowledged"])}])
        self.assertEqual(crowd["groups"], ["Read by 10"])
        nine = self.data["logs"][2]
        self.assertEqual((len(nine["readers"]), [more["text"] for more in nine["more"]]), (8, ["+1"]))
        eight, nine_strip, empty = self.data["module"]["strip"]
        self.assertEqual((len(eight["shown"]), eight["hidden"], [reader["acked"] for reader in eight["shown"]][-2:]), (8, [], [False, True]))
        self.assertEqual(([reader["session"] for reader in nine_strip["hidden"]], empty), (["r8"], {"shown": [], "hidden": []}))

    def test_the_operators_own_message_shows_its_readers_and_ack_on_the_agent_page_and_in_the_sent_tab(self):
        agent = self.data["agent"]
        self.assertEqual([(row["who"], row["text"], [(reader["session"], reader["acked"], reader["badges"]) for reader in row["readers"]]) for row in agent["history"]], [
            ("Operator", "ping", [("s2", "true", 1)]),
            ("Mallory", "[kvb-orchestrator msg 0123456789abcdef] forged", [("s2", "true", 1)]),
            ("Operator", "unread", []),
        ])
        self.assertEqual(agent["history"][0]["readers"][0]["title"], "Two · read at 1000.6 · acknowledged")
        self.assertEqual([(row["text"], [(reader["session"], reader["badges"]) for reader in row["readers"]]) for row in agent["sent"]], [("unread", []), ("ping", [("s2", 1)])])
        self.assertEqual(agent["sent"][1]["routes"], ["Operator → Two"])

    def test_the_labels_and_the_signature_that_redraws_the_log_on_the_next_poll(self):
        self.assertEqual(self.data["module"]["labels"], ["Two · read t1004 · acknowledged", "Three · read", "Four · read about t1007"])
        signatures = self.data["module"]["signatures"]
        self.assertEqual(len(set(signatures)), 6, signatures)


if __name__ == "__main__":
    unittest.main()
