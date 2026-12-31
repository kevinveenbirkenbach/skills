"""Exercise requirements 140 and 236: one quiet reject sheet comments, messages the agents or both, for Match and GitHub cards alike."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_case import HubCase
from hub_support import HUB
from test_hub_github_actions import HEAD, TITLE, item, sample

TEMPLATES = HUB / "templates"
MODULE = TEMPLATES / "rejectsheet.js"
MAPPING = r"""
const sheet = require(process.argv[1]);
const agent = {id: "ask:1", kind: "ask", title: "make deploy", agent: "Skills session", to: "Skills"};
const github = {id: "gh:o/r#7", kind: "pr", github: true, title: "Pin", agent: "alice"};
const pick = (extra) => ({mode: "comment", channel: "call", recipients: ["Skills"], text: "split it", title: "make deploy", ...extra});
const out = {
  preselected: [sheet.preselected(agent, "Operator"), sheet.preselected({agent: "Stage"}, "Operator"), sheet.preselected(github, "Operator"), sheet.preselected({to: "Operator"}, "Operator")],
  roster: [sheet.roster(agent, [() => ["Zed", "Skills", "Operator", "", null, "Zed"], () => ["Alma"]], "Operator"), sheet.roster(github, [() => ["Skills"]], "Operator"),
    sheet.roster(github, [() => ["Bert", ["person:alma", "Alma (Matrix)"], ["person:alma", "again"]]], "Operator")],
  comment: sheet.request(pick({})),
  message: sheet.request(pick({mode: "message", recipients: ["Skills", "Stage"]})),
  both: sheet.request(pick({mode: "both", channel: "post"})),
  broadcast: sheet.request(pick({mode: "message", channel: "broadcast", recipients: ["Skills", "Stage"]})),
  problems: [sheet.problem(pick({})), sheet.problem(pick({text: ""})), sheet.problem(pick({mode: "message", text: ""})), sheet.problem(pick({mode: "both", recipients: []})),
    sheet.problem(pick({mode: "message", channel: "broadcast", recipients: []})), sheet.problem(pick({mode: "message"}))],
  modes: sheet.MODES.map(([id]) => id), channels: sheet.CHANNELS.map(([id]) => id),
  offered: [sheet.modes(agent).map(([id]) => id), sheet.modes(github).map(([id]) => id)],
  reply: sheet.request(pick({mode: "reply"})), replyProblem: sheet.problem(pick({mode: "reply", recipients: []})),
  command: [sheet.modes({kind: "command"}, {cancel: {content: "code"}}), sheet.modes({kind: "command"}, {cancel: {content: "note"}}), sheet.modes({kind: "command"}, undefined)].map((offered) => offered.map(([id]) => id)),
  noted: [sheet.request(pick({mode: "note"})), sheet.request(pick({mode: "send"}))],
  commandTabs: Object.fromEntries(sheet.COMMAND.map(([id, label, hint]) => [id, [label, hint]])),
  subjects: [sheet.subject("Command", "x".repeat(60)), sheet.subject("Command", "y".repeat(61))],
  words: ["send", "note", "reply", "comment"].map((mode) => sheet.confirmWord("Reject", mode)),
};
console.log(JSON.stringify(out));
"""
PAGE = r"""
const vm = require("vm");
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const focus = {on: null};
const make = (tag, attrs, children) => {
  const node = {tag, attrs: attrs || {}, children: [], listeners: {}, value: attrs && "value" in attrs ? attrs.value : "", hidden: false, disabled: false, textContent: "", checked: false};
  node.addEventListener = (type, run) => { (node.listeners[type] = node.listeners[type] || []).push(run); };
  node.fire = (type) => (node.listeners[type] || []).forEach((run) => run({type, target: node}));
  node.focus = () => { focus.on = node; };
  node.setAttribute = (key, value) => { node.attrs[key] = String(value); };
  Object.entries((attrs && attrs.on) || {}).forEach(([type, run]) => node.addEventListener(type, run));
  node.children = children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false);
  return node;
};
const walk = (node) => (node && typeof node === "object" ? [node, ...node.children.flatMap(walk)] : []);
const textOf = (node) => (node && typeof node === "object" ? node.children.map(textOf).join("") : String(node));
const log = {sheets: [], decided: [], signed: [], sent: [], proofs: [], kept: [], toasts: [], radio: []};
const people = [{id: "person:alma", label: "Alma", names: ["Alma"], person: {id: "alma", matrix: "@alma:example.org", github: "alma"}}, {id: "person:bob", label: "Bob", names: ["Bob"], person: {id: "bob", matrix: "", github: "bob"}}];
const context = {
  console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, Promise, encodeURIComponent, URLSearchParams,
  h: (tag, attrs, ...children) => make(tag, attrs, children), icon: (name) => make("svg", {"data-icon": name}, []), named: (label, hint) => ({title: hint, "aria-label": label}),
  pill: (text) => make("span", {}, [text]), revealed: String, calledNow: (name) => name, btn: (label, cls, run) => make("button", {class: cls, on: {click: run}}, [label]),
  HUMAN: "Operator", CLASSES: {post: "Post", call: "Call", broadcast: "Broadcast"}, FEEDBACK_LIMIT: 2000, OTHER_LIMIT: 1000,
  state: {claims: [{agent: "Skills"}, {agent: "Stage"}, {agent: "Operator"}], reasons: []},
  openSheet: (title, body) => log.sheets.push({title, body}), closeSheet: () => {}, sheetDraft: () => () => {}, mentionWire: (field) => field.value,
  answerCloud: () => make("div", {class: "chips answer-cloud"}, []), answerHintLine: () => make("p", {class: "muted answer-hints"}, []),
  answerKeep: (kind, text) => log.kept.push([kind, text]), answerBeyond: (prefill, sent) => sent, MATCH_KINDS: {command: ["Command"], ask: ["Ask"]},
  toast: (title, lines, ok) => log.toasts.push([title, ok]), fail: () => ["failed"], load: () => {},
  signedProof: async (path, fields, label) => { log.signed.push({path, fields, label}); return input.cancel ? null : {proof: {payload: "p"}}; },
  messageItems: async (messages) => messages,
  sendJson: async (path, body) => {
    if (path === "/api/messages/parts") {
      return {ok: true, data: {texts: [body.text]}};
    }
    log.sent.push({path, body});
    return {ok: true, data: {jobs: ["j"], id: "m", ok: true}};
  },
  proofFor: async (items) => { log.proofs.push(items.map((one) => [one.action, one.body])); return {proof: {payload: "g"}}; },
  refusedHere: () => false, droppable: () => false, pickOnly: () => false, lapsedCard: () => false, decisionOf: () => undefined, feedbackOf: () => "",
  Answers: {pair: () => null, declined: (no, text) => text}, decide: (card, verdict, feedback, label, noted) => log.decided.push(noted ? [card.id, verdict, feedback, "noted"] : [card.id, verdict, feedback]),
  marksOf: () => [], judgedOf: () => new Map(), stored: (name, fallback) => fallback, keep: () => {}, STORE: {githubRead: "r"}, settings: {skips: []}, ui: {offline: false},
  nowSeconds: () => 1800000000, fetch: async () => ({ok: false}), drawTasks: () => {}, drawGithubPanel: () => {}, drawMatch: () => {}, drawSkips: () => {},
  GitHubMatch: {readAdded: () => [], readValid: () => []}, Shortcuts: {hint: (id, text) => text},
  humanPeople: () => people, radioSend: async (message) => { log.radio.push([message.to, message.text]); return true; },
};
vm.createContext(context);
vm.runInContext(input.sources.join("\n") + "\nglobalThis.probe = {rejectCard, githubReject, rejectSources};", context);
const P = context.probe;
const flush = async () => { for (let turn = 0; turn < 8; turn += 1) await new Promise((done) => setTimeout(done, 0)); };
const body = () => walk(make("div", {}, [log.sheets[log.sheets.length - 1].body]));
const radio = (group, value) => body().find((node) => node.tag === "input" && node.attrs.type === "radio" && node.attrs.name.startsWith(group) && node.attrs.value === value);
const tabs = () => body().filter((node) => node.attrs.role === "tab");
const choose = (group, value) => {
  if (group === "reject-mode") {
    tabs().filter((tab) => tab.attrs["data-mode"] === value).forEach((tab) => tab.fire("click"));
    return;
  }
  body().filter((node) => node.tag === "input" && node.attrs.type === "radio" && node.attrs.name.startsWith(group)).forEach((node) => { node.checked = false; });
  radio(group, value).checked = true;
  radio(group, value).fire("change");
};
const box = (name) => body().find((node) => node.tag === "input" && node.attrs.type === "checkbox" && node.attrs.value === name);
const tick = (name, on) => {
  const found = box(name);
  if (found) {
    found.checked = on;
    found.fire("change");
  }
};
const field = () => body().find((node) => node.tag === "textarea");
const type = (words) => {
  field().value = words;
  field().fire("input");
};
const confirm = () => body().find((node) => node.tag === "button" && /match-feedback-reject/.test(node.attrs.class || ""));
const look = () => ({
  message: body().find((node) => /reject-message/.test(node.attrs.class || "")).hidden,
  recipients: body().find((node) => /reject-recipients/.test(node.attrs.class || "")).hidden,
  ticked: body().filter((node) => node.attrs.type === "checkbox" && node.checked).map((node) => node.attrs.value),
  listed: body().filter((node) => node.attrs.type === "checkbox").map((node) => node.attrs.value),
  why: body().find((node) => /reject-why/.test(node.attrs.class || "")).textContent, disabled: confirm().disabled,
  mode: tabs().filter((tab) => tab.attrs["aria-selected"] === "true").map((tab) => tab.attrs["data-mode"]),
  toggle: body().some((node) => /reject-tabs/.test(node.attrs.class || "")),
});
const classed = (name) => body().find((node) => (node.attrs.class || "").split(" ").includes(name));
const quiet = () => ({
  title: log.sheets[log.sheets.length - 1].title, subject: classed("reject-subject") ? [textOf(classed("reject-subject")), classed("reject-subject").attrs.title] : null,
  tabs: tabs().map((tab) => [textOf(tab), tab.attrs.title, tab.attrs["aria-selected"]]), note: classed("reject-note").textContent, button: classed("reject-word").textContent,
  order: body().map((node) => node.tag === "textarea" ? "field" : (node.attrs.class || "").split(" ").find((name) => ["reject-subject", "reject-tabs", "answer-hints", "reject-note"].includes(name))).filter(Boolean),
  cloud: Boolean(classed("answer-cloud")), radioModes: body().filter((node) => node.attrs.type === "radio" && String(node.attrs.name).startsWith("reject-mode")).length,
  focused: focus.on === field(),
  shown: [textOf(make("div", {}, [log.sheets[log.sheets.length - 1].body])), ...body().map((node) => node.textContent).filter(Boolean)].join("\n"),
});
const reset = () => Object.keys(log).forEach((name) => { log[name] = []; });
const agent = {id: "ask:1", kind: "ask", title: "make deploy", agent: "Skills session", to: "Skills", repo: "skills"};
const pr = {id: "gh:o/r#7", task: "o/r#7", kind: "pr", repo: "o/r", number: 7, title: "Pin", sha: input.head, checks: "SUCCESS", draft: false, labels: [], files: [], github: true, agent: "alice"};
(async () => {
  const out = {};
  P.rejectCard(agent);
  out.agentOpen = {title: log.sheets[0].title, ...look(), field: /gh-body/.test(field().attrs.class), kind: field().attrs["data-history"], rows: field().attrs.rows};
  type("split it");
  confirm().fire("click");
  out.comment = {decided: log.decided, signed: log.signed.length, kept: log.kept};
  await flush();
  out.commentLater = log.signed.length;

  reset();
  P.githubReject(pr);
  choose("reject-mode", "message");
  tick("Skills", true);
  out.messageLook = look();
  type("split it");
  confirm().fire("click");
  await flush();
  out.message = {proofs: log.proofs.length, signed: log.signed, sent: log.sent};

  reset();
  P.githubReject(pr);
  choose("reject-mode", "both");
  choose("reject-channel", "post");
  tick("Skills", true);
  tick("Stage", true);
  type("split it");
  confirm().fire("click");
  await flush();
  out.both = {proofs: log.proofs, signed: log.signed.map((call) => call.fields.messages.map((one) => [one.to, one.class, one.text])), sent: log.sent.map((call) => [call.path, call.body.to, call.body.proof])};

  reset();
  P.githubReject(pr);
  choose("reject-mode", "message");
  choose("reject-channel", "broadcast");
  out.broadcastLook = look();
  type("disk full");
  confirm().fire("click");
  await flush();
  out.broadcast = log.sent.map((call) => [call.path, call.body]);

  reset();
  P.githubReject(pr);
  choose("reject-mode", "message");
  tick("Skills", true);
  type("");
  out.emptyLook = look();
  confirm().fire("click");
  await flush();
  out.empty = {proofs: log.proofs.length, signed: log.signed.length, sheets: log.sheets.length};

  reset();
  P.githubReject(pr);
  out.githubOpen = {title: log.sheets[0].title, ...look(), field: /gh-body/.test(field().attrs.class), send: /gh-body-send/.test(confirm().attrs.class)};
  choose("reject-mode", "both");
  type("please split");
  out.githubNobody = look();
  confirm().fire("click");
  await flush();
  out.githubRefused = {proofs: log.proofs.length, signed: log.signed.length};
  tick("Skills", true);
  out.githubPicked = look();
  confirm().fire("click");
  await flush();
  out.githubBoth = {proofs: log.proofs, sent: log.sent.map((call) => call.path), messages: log.signed.map((call) => call.fields.messages)};

  reset();
  P.githubReject(pr);
  choose("reject-mode", "message");
  tick("Stage", true);
  type("please split");
  confirm().fire("click");
  await flush();
  out.githubMessage = {proofs: log.proofs.length, messages: log.signed.map((call) => call.fields.messages.map((one) => one.to))};

  reset();
  P.githubReject(pr);
  out.humanLabels = body().filter((node) => node.attrs.type === "checkbox").map((node) => textOf(body().find((label) => label.tag === "label" && label.children.includes(node))));
  choose("reject-mode", "message");
  tick("Skills", true);
  tick("person:alma", true);
  type("split it");
  confirm().fire("click");
  await flush();
  out.human = {signed: log.signed.map((call) => call.fields.messages.map((one) => one.to)), radio: log.radio};

  const command = {id: "operator:9", kind: "command", title: `make deploy ${"x".repeat(70)}`, agent: "Skills session", to: "Skills", repo: "skills"};
  reset();
  P.rejectCard(command);
  out.commandOpen = quiet();
  choose("reject-mode", "note");
  out.commandNote = quiet();
  type("flaky gate");
  confirm().fire("click");
  out.commandNoted = log.decided;
  reset();
  P.rejectCard(command);
  type("flaky gate");
  confirm().fire("click");
  out.commandSent = log.decided;
  reset();
  context.settings.feedback = {cancel: {content: "code"}};
  P.rejectCard(command);
  out.commandPreset = quiet().tabs.map(([label, , selected]) => [label, selected]);
  context.settings.feedback = undefined;

  reset();
  P.rejectSources.push(() => [["person:zoe", "Zoe (Matrix)"]]);
  P.rejectCard(agent);
  out.extended = look().listed;
  console.log(JSON.stringify(out));
})().catch((error) => {
  console.error(error && error.stack || error);
  process.exit(1);
});
"""


def picked(text: str, name: str) -> str:
    found = re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", text, re.MULTILINE | re.DOTALL)
    if found is None:
        raise AssertionError(f"{name} not found")
    return found.group(0)


def read(name: str, changes: dict[str, tuple[str, str]]) -> str:
    text = (TEMPLATES / name).read_text(encoding="utf-8")
    if name in changes:
        old, new = changes[name]
        if old not in text:
            raise AssertionError(f"{name} lost {old!r}")
        text = text.replace(old, new, 1)
    return text


def mapped(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: file name to (old, new), one replacement each, for the negative controls.

    Returns:
        What MAPPING found in RejectSheet: preselection, roster, request mapping and problems.
    """
    source = read("rejectsheet.js", changes)
    done = subprocess.run(["node", "-e", f"const Module = require('module'); const m = new Module('rejectsheet'); m._compile({json.dumps(source)}, 'rejectsheet.js'); require.cache['rejectsheet'] = m; " + MAPPING.replace("require(process.argv[1])", "m.exports")],
                          capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def paged(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: as for mapped().

    Returns:
        What PAGE found driving the sheet of an agent card and of a GitHub card.
    """
    sources = [read("signitems.js", changes), read("githubactions.js", changes), read("humanagents.js", changes), read("rejectsheet.js", changes), read("page-reject.js", changes), picked(read("page-match.js", changes), "rejectCard"), read("page-github.js", changes)]
    done = subprocess.run(["node", "-e", PAGE], input=json.dumps({"sources": sources, "head": HEAD, "cancel": False}), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def message(to: str, cls: str, text: str) -> dict:
    return {"to": to, "text": text, "upload": "", "class": cls, "voice": ""}


class TestMapping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = mapped({})

    def test_the_cards_agent_is_ticked_first_and_a_github_card_ticks_nobody(self):
        self.assertEqual(self.data["preselected"], [["Skills"], ["Stage"], [], []])
        self.assertEqual(self.data["roster"], [[["Skills", "Skills"], ["Alma", "Alma"], ["Zed", "Zed"]], [["Skills", "Skills"]], [["person:alma", "Alma (Matrix)"], ["Bert", "Bert"]]])

    def test_comment_keeps_todays_reject_and_sends_no_message(self):
        self.assertEqual(self.data["comment"], {"comment": "split it", "messages": []})

    def test_message_sends_one_message_per_recipient_prefixed_with_the_card_title_and_no_comment(self):
        self.assertEqual(self.data["message"], {"comment": None, "messages": [message("Skills", "call", "make deploy: split it"), message("Stage", "call", "make deploy: split it")]})

    def test_both_comments_and_messages_and_a_broadcast_goes_to_all_once(self):
        self.assertEqual(self.data["both"], {"comment": "split it", "messages": [message("Skills", "post", "make deploy: split it")]})
        self.assertEqual(self.data["broadcast"], {"comment": None, "messages": [message("*", "broadcast", "make deploy: split it")]})

    def test_a_message_needs_a_text_and_a_post_or_call_a_recipient(self):
        self.assertEqual(self.data["problems"], ["", "", "Write the text the message carries.", "Pick at least one recipient for a post or a call.", "", ""])
        self.assertEqual((self.data["modes"], self.data["channels"]), (["comment", "message", "both"], ["post", "call", "broadcast"]))

    def test_only_a_github_card_offers_comment_message_and_both_every_other_card_replies_to_its_agent(self):
        self.assertEqual(self.data["offered"], [["reply"], ["comment", "message", "both"]])
        self.assertEqual((self.data["reply"], self.data["replyProblem"]), ({"comment": "split it", "messages": []}, ""))

    def test_a_command_card_offers_send_and_note_only_with_the_cancel_setting_picking_the_preset(self):
        self.assertEqual(self.data["command"], [["note", "send"], ["send", "note"], ["send", "note"]])
        self.assertEqual(self.data["noted"], [{"comment": "split it", "messages": []}, {"comment": "split it", "messages": []}])

    def test_negative_control_a_sheet_offering_every_mode_to_every_card_gives_a_command_a_comment(self):
        found = mapped({"rejectsheet.js": ("if (card.github) {", "if (true) {")})
        self.assertEqual(found["offered"][0], ["comment", "message", "both"])

    def test_negative_control_without_the_message_branch_nothing_is_messaged(self):
        found = mapped({"rejectsheet.js": ("if (!messaging(pick.mode)) {\n      return {comment, messages: []};", "if (true) {\n      return {comment, messages: []};")})
        self.assertEqual(found["message"]["messages"], [])
        self.assertEqual(found["both"]["messages"], [])


class TestSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = paged({})

    def test_a_command_card_only_replies_to_its_agent_without_a_toggle_or_a_message_part(self):
        opened = self.data["agentOpen"]
        self.assertEqual((opened["title"], opened["mode"], opened["toggle"], opened["message"]), ("Reject", [], False, True))
        self.assertEqual((opened["field"], opened["kind"], opened["rows"], opened["why"], opened["disabled"]), (False, "comment", 6, "", False))

    def test_the_reply_rejects_with_the_text_for_the_agent_and_signs_nothing(self):
        self.assertEqual(self.data["comment"], {"decided": [["ask:1", "reject", "split it"]], "signed": 0, "kept": [["comment", "split it"]]})
        self.assertEqual(self.data["commentLater"], 0)

    def test_message_on_a_github_card_signs_one_message_and_requests_no_changes(self):
        self.assertEqual((self.data["messageLook"]["message"], self.data["messageLook"]["recipients"], self.data["messageLook"]["toggle"]), (False, False, True))
        self.assertEqual(self.data["message"]["proofs"], 0)
        self.assertEqual([call["fields"] for call in self.data["message"]["signed"]], [{"messages": [message("Skills", "call", "Pin: split it")]}])
        self.assertEqual(self.data["message"]["signed"][0]["path"], "/api/messages/sign")
        self.assertEqual(self.data["message"]["sent"], [{"path": "/api/messages", "body": {**message("Skills", "call", "Pin: split it"), "proof": {"payload": "p"}}}])

    def test_both_with_two_recipients_requests_changes_and_one_passkey_signs_both_posts(self):
        self.assertEqual(self.data["both"]["proofs"], [[["request_changes", "split it"]]])
        self.assertEqual(self.data["both"]["signed"], [[["Skills", "post", "Pin: split it"], ["Stage", "post", "Pin: split it"]]])
        self.assertEqual(self.data["both"]["sent"][1:], [["/api/messages", "Skills", {"payload": "p"}], ["/api/messages", "Stage", {"payload": "p"}]])

    def test_a_broadcast_hides_the_recipients_and_goes_through_the_board(self):
        self.assertEqual(self.data["broadcastLook"]["recipients"], True)
        self.assertEqual(self.data["broadcast"], [["/api/board/broadcast", {"text": "Pin: disk full", "class": "broadcast", "voice": "", "proof": {"payload": "p"}}]])

    def test_a_message_without_text_keeps_send_off_and_names_why(self):
        self.assertEqual((self.data["emptyLook"]["why"], self.data["emptyLook"]["disabled"]), ("Write the text the message carries.", True))
        self.assertEqual(self.data["empty"], {"proofs": 0, "signed": 0, "sheets": 1})

    def test_github_request_changes_opens_the_same_sheet_with_nobody_ticked(self):
        opened = self.data["githubOpen"]
        self.assertEqual((opened["title"], opened["mode"], opened["ticked"], opened["listed"], opened["field"], opened["send"]), ("Request changes: Pin", ["comment"], [], ["person:alma", "Skills", "Stage"], True, True))
        self.assertEqual((self.data["githubNobody"]["why"], self.data["githubNobody"]["disabled"]), ("Pick at least one recipient for a post or a call.", True))
        self.assertEqual(self.data["githubRefused"], {"proofs": 0, "signed": 0})

    def test_both_on_a_github_card_requests_changes_then_signs_the_message(self):
        self.assertEqual(self.data["githubPicked"]["disabled"], False)
        self.assertEqual(self.data["githubBoth"]["proofs"], [[["request_changes", "please split"]]])
        self.assertEqual(self.data["githubBoth"]["sent"], ["/api/github/actions", "/api/messages"])
        self.assertEqual(self.data["githubBoth"]["messages"], [[message("Skills", "call", "Pin: please split")]])

    def test_message_on_a_github_card_leaves_github_alone(self):
        self.assertEqual(self.data["githubMessage"], {"proofs": 0, "messages": [["Stage"]]})

    def test_the_recipient_list_is_a_data_source_another_lane_extends(self):
        self.assertEqual(self.data["extended"], ["Skills", "person:alma", "Stage", "person:zoe"])

    def test_a_person_with_a_matrix_id_is_offered_and_messaged_through_radio_send_and_one_without_is_not(self):
        self.assertEqual(self.data["humanLabels"], ["Alma (Matrix)", "Skills", "Stage"])
        self.assertEqual(self.data["human"], {"signed": [["Skills"]], "radio": [["person:alma", "Pin: split it"]]})

    def test_negative_control_a_sheet_offering_every_mode_shows_a_command_the_toggle(self):
        found = paged({"rejectsheet.js": ("if (card.github) {", "if (true) {")})
        self.assertEqual((found["agentOpen"]["mode"], found["agentOpen"]["toggle"]), (["comment"], True))

    def test_negative_control_a_sheet_that_ignores_the_toggle_never_messages(self):
        found = paged({"page-reject.js": ("(!plan.messages.length || rejectMessages(plan.messages))", "true")})
        self.assertEqual(found["message"]["signed"], [])
        self.assertEqual(found["githubBoth"]["messages"], [])

    def test_negative_control_without_the_person_split_the_person_lands_in_the_agents_batch(self):
        found = paged({"page-reject.js": ("const agents = messages.filter((message) => !HumanAgents.isPerson(message.to));", "const agents = messages;")})
        self.assertEqual(found["human"]["signed"], [["person:alma", "Skills"]])

    def test_negative_control_without_the_human_source_no_person_is_offered(self):
        found = paged({"page-reject.js": (", () => HumanAgents.recipients(humanPeople())]", "]")})
        self.assertNotIn("person:alma", found["agentOpen"]["listed"])


class TestQuietDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = paged({})
        cls.tabs = mapped({})["commandTabs"]

    def test_the_title_is_reject_and_one_grey_line_holds_the_kind_and_at_most_60_characters(self):
        opened = self.data["commandOpen"]
        whole = f"make deploy {'x' * 70}"
        self.assertEqual(opened["title"], "Reject")
        self.assertEqual(opened["subject"], [f"Command · {whole[:60]}…", f"Command · {whole}"])
        subjects = mapped({})["subjects"]
        self.assertEqual([entry["line"] for entry in subjects], [f"Command · {'x' * 60}", f"Command · {'y' * 60}…"])

    def test_note_and_send_tabs_stand_above_the_field_and_the_grey_line_and_button_follow_the_active_one(self):
        opened, noted = self.data["commandOpen"], self.data["commandNote"]
        note, send = self.tabs["note"], self.tabs["send"]
        self.assertEqual(opened["tabs"], [[note[0], note[1], "false"], [send[0], send[1], "true"]])
        self.assertEqual((opened["note"], opened["button"]), (send[1], "Reject and send"))
        self.assertEqual(noted["tabs"], [[note[0], note[1], "true"], [send[0], send[1], "false"]])
        self.assertEqual((noted["note"], noted["button"]), (note[1], "Reject"))
        self.assertEqual(opened["order"], ["reject-subject", "reject-tabs", "field", "answer-hints", "reject-note"])
        self.assertEqual(mapped({})["words"], ["Reject and send", "Reject", "Reject", "Reject"])

    def test_the_cancel_setting_still_presets_the_note_tab(self):
        self.assertEqual(self.data["commandPreset"], [[self.tabs["note"][0], "true"], [self.tabs["send"][0], "false"]])

    def test_no_chip_cloud_no_radio_cards_the_field_focused_and_each_hint_once(self):
        for case in ("commandOpen", "commandNote"):
            with self.subTest(case=case):
                found = self.data[case]
                self.assertEqual((found["cloud"], found["radioModes"], found["focused"]), (False, 0, True))
        self.assertEqual(self.data["commandOpen"]["shown"].count(self.tabs["send"][1]), 1)
        self.assertEqual(self.data["commandNote"]["shown"].count(self.tabs["note"][1]), 1)
        self.assertNotIn(self.tabs["send"][1], self.data["commandNote"]["shown"])

    def test_the_note_or_send_choice_reaches_the_row_as_the_radio_did(self):
        self.assertEqual(self.data["commandNoted"], [["operator:9", "reject", "flaky gate", "noted"]])
        self.assertEqual(self.data["commandSent"], [["operator:9", "reject", "flaky gate"]])

    def test_negative_control_the_old_chip_cloud_is_found(self):
        found = paged({"page-reject.js": ("const hints = answerHintLine(words, how.server);", "const hints = answerCloud(words, how.server);")})
        self.assertTrue(found["commandOpen"]["cloud"])

    def test_negative_control_a_button_blind_to_the_tab_keeps_reject_under_send(self):
        found = paged({"rejectsheet.js": ('(mode === "send" ? `${word} and send` : word)', "word")})
        self.assertEqual(found["commandOpen"]["button"], "Reject")


class TestBothOnGithub(HubCase):
    def setUp(self):
        super().setUp()
        folder = self.kept / "github"
        folder.mkdir(exist_ok=True)
        (folder / "github.json").write_text(json.dumps(sample(HEAD, "SUCCESS")), encoding="utf-8")
        self.claim("s1", "Skills session")
        self.claim("s2", "Stage session")

    def sign_messages(self, messages: list[dict], signer) -> dict:
        status, _, body = self.post_json("/api/messages/sign", {"messages": messages}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        return signer.proof(json.loads(body)["payload"], self.origin)

    def test_both_on_a_seeded_github_card_queues_the_review_job_and_stores_one_signed_message(self):
        signer = self.pin()
        request = item("request_changes", body="please split")
        status, _, body = self.post_json("/api/github/actions", {"items": [request], "proof": self.signed([request], signer)}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        sent = message("Skills", "call", f"{TITLE}: please split")
        status, _, body = self.post_json("/api/messages", {**sent, "proof": self.sign_messages([sent], signer)}, self.guard(self.host))
        self.assertEqual(status, 201, body)
        jobs = self.runner_jobs()
        self.assertEqual([(job["kind"], job["items"]) for job in jobs], [("github", [request])])
        stored = self.httpd.hub.messages.listed()
        self.assertEqual([(row["to"], row["class"], row["text"], row["proof"] is not None) for row in stored], [("Skills", "call", f"{TITLE}: please split", True)])
        verified = self.tool("operator_message", {"id": stored[0]["id"], "text": f"{TITLE}: please split", "to": "Skills"})["structuredContent"]
        self.assertEqual((verified["match"], verified["class"]), (True, "call"))
        self.assertEqual(self.scripts.calls[-1][1][:4], ["send", "call", "--to", "Skills session"])

    def test_one_passkey_signs_a_message_per_recipient_and_each_is_used_once(self):
        signer = self.pin()
        batch = [message("Skills", "post", "Pin: split it"), message("Stage", "post", "Pin: split it")]
        proof = self.sign_messages(batch, signer)
        for sent in batch:
            status, _, body = self.post_json("/api/messages", {**sent, "proof": proof}, self.guard(self.host))
            self.assertEqual(status, 201, body)
        self.assertEqual(sorted(row["to"] for row in self.httpd.hub.messages.listed()), ["Skills", "Stage"])
        self.assertEqual(self.post_json("/api/messages", {**batch[0], "proof": proof}, self.guard(self.host))[0], 400)
        self.assertEqual(self.post_json("/api/messages", {**batch[0], "text": "Pin: merge it", "proof": proof}, self.guard(self.host))[0], 400)
        self.assertEqual(len(self.httpd.hub.messages.listed()), 2)

    def test_a_batch_is_one_to_twenty_distinct_well_formed_messages(self):
        sent = message("Skills", "post", "x")
        for payload in ({"messages": []}, {"messages": [sent, sent]}, {"messages": [sent] * 21}, {"messages": "x"}, {"messages": [{"to": "Skills"}]}, {"messages": [sent], "to": "Skills"}):
            with self.subTest(payload=str(payload)[:60]):
                self.assertEqual(self.post_json("/api/messages/sign", payload, self.guard(self.host))[0], 400)

    def test_negative_control_a_proof_over_the_github_batch_alone_stores_no_message(self):
        signer = self.pin()
        request = item("request_changes", body="please split")
        proof = self.signed([request], signer)
        self.assertEqual(self.post_json("/api/github/actions", {"items": [request], "proof": proof}, self.guard(self.host))[0], 202)
        status, _, body = self.post_json("/api/messages", {**message("Skills", "call", f"{TITLE}: please split"), "proof": proof}, self.guard(self.host))
        self.assertEqual((status, body), (400, b"not signed: the signature does not list this item\n"))
        self.assertEqual(self.httpd.hub.messages.listed(), [])


if __name__ == "__main__":
    unittest.main()
