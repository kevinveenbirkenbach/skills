"""Exercise requirement 108: @ picks an agent and # a task in every hub text field, sent as @<session id> and #<task id>."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

import hub_support
from hub_case import HubCase
from kvb_orchestrator import skill_scripts
from kvb_orchestrator.mentions import named

TEMPLATES = hub_support.HUB / "templates"
MODULE = TEMPLATES / "mentions.js"
SEND_SITES = {
    "page-composer.js": "await transmit(to, cls, mentionWire(text),",
    "page-agent.js": 'message(name, mentionWire(text), "", picked(classes))',
    "page-reject.js": "text: mentionWire(words).trim(), title: card.title",
    "page-dialog.js": "how.pick(mentionWire(input).trim(), true)",
    "page-deny.js": "denyNow(item, channel, mentionWire(reason), recipient.value)",
    "page-inbox.js": "denialOf(item, mentionWire(reason))",
    "page-diff.js": "const comment = mentionWire(words).trim();",
}
PEOPLE = {
    "s-main": {"name": "Main 2.0", "now": "Main 2.0", "names": ["Main 2.0"]},
    "s-old": {"name": "Main 1.0", "now": "Main 1.0", "names": ["Main 1.0"]},
    "s-stage": {"name": "Stage 2.0", "now": "Stage 2.0", "names": ["Stage 2.0"]},
    "s-aaron": {"name": "Aaron", "now": "Aaron", "names": ["Aaron"]},
    "s-twin1": {"name": "Twin", "now": "Twin", "names": ["Twin"]},
    "s-twin2": {"name": "Twin", "now": "Twin", "names": ["Twin"]},
    "s-evil": {"name": "Evil; push --force", "now": "Evil; push --force", "names": ["Evil; push --force"]},
    "Operator": {"name": "Operator", "now": "Operator", "names": ["Operator"]},
    "name:Ghost": {"name": "Ghost", "now": "Ghost", "names": ["Ghost"]},
}
PRESENCE = {"s-main": "working", "s-old": "dead", "s-stage": "alive", "s-aaron": "dead", "s-twin1": "alive", "s-twin2": "sleeping"}
TASKS = [
    {"task": "iam-rbac", "title": "IAM roles", "kind": "task", "ended": False},
    {"task": "store-i18n", "title": "Store login via IAM", "kind": "task", "ended": False},
    {"task": "old-iam", "title": "x", "kind": "task", "ended": True},
    {"task": "work/feature", "title": "Show the flow", "kind": "task", "ended": False},
    {"task": "operator/iam-cmd", "title": "iam", "kind": "command", "ended": False},
]
UNIT = r"""
const M = require(process.argv[1]);
const [people, presence, tasks] = JSON.parse(process.argv[2]);
const roster = M.roster(people, presence, "Operator");
const names = (rows) => rows.map((row) => row.name);
const nameOf = (key) => (people[key] ? people[key].now : "");
const twin = [{shown: "@Twin", wire: "@s-twin2"}];
const round = (text, picks) => {
  const wire = M.encode(text, picks);
  return [wire, M.named(wire, nameOf)];
};
console.log(JSON.stringify({
  keys: roster.map((row) => row.key).sort(),
  ma: names(M.rankAgents(roster, "Ma")),
  all: names(M.rankAgents(roster, "")),
  byId: M.rankAgents(roster, "s-st").map((row) => row.key),
  none: M.rankAgents(roster, "zzz"),
  iam: M.rankTasks(tasks.filter((row) => row.kind === "task"), "iam").map((row) => row.task),
  slashed: M.rankTasks(tasks, "work/").map((row) => row.task),
  typed: [M.typed("ask @Ma", 7), M.typed("#iam", 4), M.typed("a@b", 3), M.typed("x # y", 4), M.typed("issue#1", 7), M.typed("ask @Ma now", 11)],
  round: [round("ask @Main 2.0, then @Main 2.0s", [{shown: "@Main 2.0", wire: "@s-main"}]), round("hi @Twin", twin), round("see #iam-rbac.", [])],
  tokens: M.tokens("mail a@s-main.com, ping @s-main and #old-iam. or @nobody (#work/feature)", []).map((token) => [token.kind, token.id]),
  picked: M.tokens("[msg 1] ask @Main 2.0 now", M.picksOf("ask @s-main now", nameOf)).map((token) => [token.kind, token.id, token.start, token.end]),
  unsafe: M.named("ask @s-evil", nameOf),
}));
"""
PICKER = r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const [people, presence, tasks] = JSON.parse(process.argv[2]);
class Fake {
  constructor(tag, attrs, kids) {
    Object.assign(this, {tag, attrs: attrs || {}, kids, style: {}, listeners: {}, isConnected: true, dataset: {}});
    for (const [key, value] of Object.entries(this.attrs)) {
      if (key.startsWith("data-")) {
        this.dataset[key.slice(5)] = value;
      }
    }
  }
  replaceChildren(...kids) { this.kids = kids; }
  remove() { this.gone = true; }
  addEventListener(name, run) { this.listeners[name] = run; }
  setAttribute(key, value) { this.attrs[key] = value; }
}
const text = (node) => (typeof node === "string" ? node : node.kids.map(text).join(""));
const h = (tag, attrs, ...kids) => new Fake(tag, attrs, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const field = {value: "", selectionStart: 0, selectionEnd: 0, dataset: {skills: ""}, attrs: {}, listeners: {},
  setAttribute(key, value) { this.attrs[key] = value; }, addEventListener(name, run) { this.listeners[name] = run; },
  getBoundingClientRect: () => ({left: 10, bottom: 20}), focus() {}, dispatchEvent() {},
  setSelectionRange(at) { this.selectionStart = at; this.selectionEnd = at; }};
const opened = [];
const context = {
  Mentions: require(`${dir}/mentions.js`), h, Event: class {}, document: {body: {append: () => {}}},
  window: {innerWidth: 1200, setTimeout: (run) => { run(); return 1; }, clearTimeout: () => {}}, fetch: () => new Promise(() => {}),
  HUMAN: "Operator", PRESENCE: {working: ["Working"], alive: ["Alive"], dead: ["Dead"], sleeping: ["Sleeping"]}, revealed: String, titleOf: (row) => row.title,
  state: {people, presence, tasks}, ui: {agent: null},
  openAgent: (key, anchor, closed, quiet) => opened.push(["agent", key, typeof anchor, quiet]), taskSelect: (id, anchor) => opened.push(["task", id, typeof anchor]),
};
context.people = () => context.state.people;
context.nameOf = (key) => context.state.people[key].now;
const source = ["page-slash.js", "page-mention.js"].map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n");
vm.runInNewContext(`${source}\nglobalThis.probe = {slashShow, slashKeys, slash, mentionWire, mentionNodes, mentionKeep};`, context);
const {slashShow, slashKeys, slash, mentionWire, mentionNodes, mentionKeep} = context.probe;
const type = (words) => {
  field.value = words;
  field.setSelectionRange(words.length);
  slashShow(field);
};
const list = () => (slash.box ? {label: slash.box.attrs["aria-label"], options: slash.box.kids.map((option) => [text(option.kids[0]), option.attrs["aria-selected"]])} : null);
const press = (key) => {
  let stopped = false;
  slashKeys({key, preventDefault: () => {}, stopPropagation: () => { stopped = true; }}, field);
  return stopped;
};
const out = {};
type("ask @Ma");
out.ma = list();
out.down = [press("ArrowDown"), list()];
out.up = [press("ArrowUp"), press("ArrowUp"), list()];
out.esc = [press("Escape"), list(), field.value];
out.idle = press("ArrowDown");
type("ask @Ma");
out.enter = [press("Enter"), field.value, list()];
out.wire = mentionWire(field);
type(`${field.value}and #iam`);
out.iam = list();
out.tab = [press("Tab"), field.value, mentionWire(field)];
type("mail a@b");
out.mail = list();
const other = {...field, value: "hi @Main 2.0"};
out.otherField = mentionWire(other);
const nodes = mentionNodes("ask @s-main about #iam-rbac. and @nobody", "");
out.nodes = nodes.map((node) => (typeof node === "string" ? node : [node.attrs["data-mention"], node.attrs["data-id"], text(node), node.attrs.title]));
const relayed = mentionNodes("[kvb-orchestrator msg 1] ask @Main 2.0 now", "ask @s-main now");
out.relayed = relayed.map((node) => (typeof node === "string" ? node : [node.attrs["data-id"], text(node)]));
out.plain = mentionNodes("no tokens here", "");
const agentNode = nodes[1];
agentNode.attrs.on.pointerenter({currentTarget: agentNode, pointerType: "mouse"});
nodes[3].attrs.on.pointerenter({currentTarget: nodes[3], pointerType: "mouse"});
nodes[3].attrs.on.pointerenter({currentTarget: nodes[3], pointerType: "touch"});
out.opened = opened;
console.log(JSON.stringify(out));
"""


def node(script: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", script, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


FIXTURE = json.dumps([PEOPLE, PRESENCE, TASKS])


class TestMentionsModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(UNIT, str(MODULE), FIXTURE)

    def test_the_roster_holds_agents_with_a_session_id_only(self):
        self.assertEqual(self.data["keys"], ["s-aaron", "s-evil", "s-main", "s-old", "s-stage", "s-twin1", "s-twin2"])

    def test_typing_filters_live_agents_first_then_names_that_start_with_the_prefix(self):
        self.assertEqual(self.data["ma"], ["Main 2.0", "Main 1.0"])
        self.assertEqual(self.data["all"], ["Main 2.0", "Stage 2.0", "Twin", "Aaron", "Evil; push --force", "Main 1.0", "Twin"])
        self.assertEqual(self.data["byId"], ["s-stage"])
        self.assertEqual(self.data["none"], [])

    def test_hash_lists_the_tasks_whose_id_or_title_holds_the_prefix(self):
        self.assertEqual(self.data["iam"], ["iam-rbac", "store-i18n", "old-iam"])
        self.assertEqual(self.data["slashed"], ["work/feature"])

    def test_only_an_at_or_hash_word_at_the_caret_opens_a_list(self):
        self.assertEqual(self.data["typed"], [{"kind": "agent", "start": 4, "prefix": "Ma"}, {"kind": "task", "start": 0, "prefix": "iam"}, None, None, None, None])

    def test_names_round_trip_through_session_ids(self):
        main, twin, task = self.data["round"]
        self.assertEqual(main, ["ask @s-main, then @Main 2.0s", "ask @Main 2.0, then @Main 2.0s"])
        self.assertEqual(twin, ["hi @s-twin2", "hi @Twin"])
        self.assertEqual(task, ["see #iam-rbac.", "see #iam-rbac."])

    def test_the_tokenizer_skips_mail_addresses_and_sentence_dots(self):
        self.assertEqual(self.data["tokens"], [["agent", "s-main"], ["task", "old-iam"], ["agent", "nobody"], ["task", "work/feature"]])
        self.assertEqual(self.data["picked"], [["agent", "s-main", 12, 21]])

    def test_a_name_with_more_than_words_never_enters_the_text(self):
        self.assertEqual(self.data["unsafe"], "ask @s-evil")


class TestPicker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(PICKER, str(TEMPLATES), FIXTURE)

    def test_at_ma_lists_main_and_the_arrows_enter_and_esc_work(self):
        self.assertEqual(self.data["ma"], {"label": "Agents", "options": [["@Main 2.0", "true"], ["@Main 1.0", "false"]]})
        self.assertEqual(self.data["down"], [True, {"label": "Agents", "options": [["@Main 2.0", "false"], ["@Main 1.0", "true"]]}])
        self.assertEqual(self.data["up"], [True, True, {"label": "Agents", "options": [["@Main 2.0", "false"], ["@Main 1.0", "true"]]}])
        self.assertEqual(self.data["esc"], [True, None, "ask @Ma"])
        self.assertFalse(self.data["idle"])
        self.assertEqual(self.data["enter"], [True, "ask @Main 2.0 ", None])

    def test_the_field_shows_the_name_and_sends_the_session_id(self):
        self.assertEqual(self.data["wire"], "ask @s-main ")
        self.assertEqual(self.data["otherField"], "hi @Main 2.0")

    def test_hash_iam_lists_tasks_and_tab_inserts_the_task_id(self):
        self.assertEqual(self.data["iam"], {"label": "Tasks", "options": [["#iam-rbac", "true"], ["#store-i18n", "false"], ["#old-iam", "false"]]})
        self.assertEqual(self.data["tab"], [True, "ask @Main 2.0 and #iam-rbac ", "ask @s-main and #iam-rbac "])
        self.assertIsNone(self.data["mail"])

    def test_the_stream_shows_names_and_known_tasks_as_mentions(self):
        self.assertEqual(self.data["nodes"], ["ask ", ["agent", "s-main", "@Main 2.0", "Open Main 2.0"], " about ", ["task", "iam-rbac", "#iam-rbac", "IAM roles"], ". and @nobody"])
        self.assertEqual(self.data["relayed"], ["[kvb-orchestrator msg 1] ask ", ["s-main", "@Main 2.0"], " now"])
        self.assertEqual(self.data["plain"], ["no tokens here"])

    def test_hovering_a_mention_opens_the_agent_menu_quietly_or_the_task_card(self):
        self.assertEqual(self.data["opened"], [["agent", "s-main", "function", True], ["task", "iam-rbac", "function"]])

    def test_every_field_the_slash_picker_serves_sends_its_wire_text(self):
        for name, call in SEND_SITES.items():
            with self.subTest(file=name):
                self.assertIn(call, (TEMPLATES / name).read_text(encoding="utf-8"))
        page = (TEMPLATES / "index.html.j2").read_text(encoding="utf-8")
        self.assertLess(page.index('{% include "mentions.js" %}'), page.index('{% include "page-constants.js" %}'))
        self.assertEqual(re.findall(r'\{% include "page-(?:slash|mention)\.js" %\}', page), ['{% include "page-slash.js" %}', '{% include "page-mention.js" %}'])


class TestNamed(unittest.TestCase):
    def test_known_safe_names_replace_session_ids_and_others_stay(self):
        names = {"s1": "Main 2.0", "s2": "Evil; rm -rf", "s3": "one two three four", "s4": ""}
        self.assertEqual(named("@s1, @s2 @s3 @s4 @s5 a@s1 @s1x", lambda sid: names.get(sid, "")), "@Main 2.0, @s2 @s3 @s4 @s5 a@s1 @s1x")


class TestRelay(HubCase):
    def test_a_message_with_a_session_mention_reaches_that_session_as_signed_and_the_page_reads_it_back_with_its_name(self):
        self.claim("s-main", "Main 2.0 session")
        self.claim("s-evil", "Evil; push --force")
        signer = self.pin()
        wire = "ask @s-main, not @s-evil or @nobody, about #iam-rbac"
        status, _, body = self.say({"to": "Main 2.0", "text": wire, "class": "call"}, signer)
        self.assertEqual(status, 201, body)
        sent = json.loads(body)["id"]
        self.assertEqual(self.scripts.calls, [(skill_scripts.RADIO, ["send", "call", "--to", "Main 2.0 session", "--session", "Operator", f"[kvb-orchestrator msg {sent}] {wire}"])])
        self.assertEqual(next(row for row in self.snapshot()["messages"] if row["id"] == sent)["text"], wire)
        self.assertNotIn("named", self.httpd.hub.messages.get(sent))
        found = self.tool("operator_message", {"id": sent, "text": wire, "to": "Main 2.0"})
        self.assertFalse(found["isError"], found)
        self.assertEqual((found["structuredContent"]["match"], found["structuredContent"]["text"]), (True, wire))

    def test_negative_control_a_name_the_hub_or_an_agent_substitutes_for_a_session_id_is_no_signed_text(self):
        self.claim("s-main", "Main 2.0 session")
        status, _, body = self.say({"to": "Main 2.0", "text": "ask @s-main now", "class": "call"}, self.pin())
        self.assertEqual(status, 201, body)
        sent = json.loads(body)["id"]
        for text in ("ask @Main 2.0 now", "ask @Main 2.0 session now", "ask @Renamed now"):
            with self.subTest(text=text):
                self.assertNotIn(text, self.scripts.calls[-1][1][-1])
                self.assertTrue(self.tool("operator_message", {"id": sent, "text": text, "to": "Main 2.0"})["isError"])

    def test_a_message_without_a_known_mention_keeps_its_record_as_before(self):
        self.claim("s1", "Skills session")
        status, _, body = self.say({"to": "Skills", "text": "mail me at a@s1 or @nobody", "class": "post"}, self.pin())
        self.assertEqual(status, 201, body)
        self.assertNotIn("named", self.httpd.hub.messages.get(json.loads(body)["id"]))
        self.assertTrue(self.scripts.calls[-1][1][-1].endswith("] mail me at a@s1 or @nobody"))


if __name__ == "__main__":
    unittest.main()
