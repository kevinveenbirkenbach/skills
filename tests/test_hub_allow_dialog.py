from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB, signing

rule_scopes = importlib.import_module("rule_scopes")

TEMPLATES = HUB / "templates"
PAGE_FILES = ["page-constants.js", "page-reveal.js", "page-dom.js", "page-allow-scope.js", "page-allow.js"]
ASK = "gh api -X GET search/code -f page 12"
PULLS = "gh api -X GET repos/x/y/pulls"
POST = "gh api -X POST repos/x/y/issues -f title=t"
FORM = {"id": "gh-api-get", "title": "Every read-only GitHub API call: the method fixed to GET", "sentence": "gh api -X GET ‹any API path› ‹read options›", "refuses": ["another method", "a request body"]}
WORDS = [{"text": text, "classes": classes, "directory": ""} for text, classes in (("gh", ["literal"]), ("api", ["literal", "word"]), ("-X", ["literal"]), ("GET", ["literal", "word"]),
                                                                                      ("search/code", ["literal", "word", "path"]), ("-f", ["literal"]), ("page", ["literal", "word"]), ("12", ["literal", "number", "word"]))]
BASE = ["literal"] * 7 + ["number"]
REPO = "/home/op/skills"
CWD = f"{REPO}/.state/one"
ELSEWHERE = "/home/op/elsewhere"
ROOTS = rule_scopes.roots(CWD, REPO)
DRAFTED = next(entry["scope"] for entry in ROOTS if entry["kind"] == rule_scopes.DEFAULT)
EDITED = rule_scopes.typed(rule_scopes.EXACT, ELSEWHERE)
WHERE = {scope: rule_scopes.described(scope) for scope in (*(entry["scope"] for entry in ROOTS), EDITED)}
REFUSAL = "the rule does not allow its own ask: `>` at position 8 is a redirection"
VERDICTS = [{"ok": True, "status": 200, "text": "{}", "data": {}}, {"ok": False, "status": 400, "text": REFUSAL, "data": None}]
PAGE = r"""const fs = require("fs");
const given = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
class FakeNode {
  constructor(tag) { Object.assign(this, {tag, attrs: {}, nodes: [], parent: null, listeners: {}, hidden: false, style: {setProperty() {}}, dataset: {}, disabled: false}); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return key in this.attrs ? this.attrs[key] : null; }
  hasAttribute(key) { return key in this.attrs; }
  removeAttribute(key) { delete this.attrs[key]; }
  append(...kids) { for (const kid of kids) { if (kid instanceof FakeNode) { kid.parent = this; } this.nodes.push(kid); } }
  replaceChildren(...kids) { this.nodes = []; this.append(...kids); }
  remove() { if (this.parent) { this.parent.nodes = this.parent.nodes.filter((kid) => kid !== this); this.parent = null; } }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
  focus() {}
  get value() { if ("value" in this.attrs) { return this.attrs.value; } const option = this.children.find((kid) => kid.tag === "option"); return option ? option.attrs.value : ""; }
  set value(text) { this.attrs.value = String(text); }
  get children() { return this.nodes.filter((kid) => kid instanceof FakeNode); }
  get textContent() { return this.nodes.map((kid) => (kid instanceof FakeNode ? kid.textContent : String(kid))).join(""); }
  set textContent(text) { this.nodes = [String(text)]; }
  get className() { return this.attrs.class || ""; }
  get classList() { return {add: () => null, remove: () => null, toggle: () => null, contains: (name) => this.className.split(" ").includes(name)}; }
}
const record = {suggest: [], scopes: [], match: [], created: [], assist: [], rules: 0};
const timers = [];
const reply = {current: given.replies[0], verdict: given.verdicts[0]};
const answerFor = (picks, scope) => {
  const form = typeof picks === "string";
  const shown = form ? null : picks || given.base;
  const fresh = form ? [given.ask, given.pulls] : shown[7] === "number" ? [given.ask, `${given.ask}3`] : [given.ask];
  const drafted = scope || given.scope;
  return {tool: "Bash", scope: drafted, scopes: given.scopes, where: given.where[drafted] || "", never: given.never, command: given.ask, words: given.words, picks: picks || given.base, pattern: `^${JSON.stringify(picks)}$`, problem: "", readonly: [given.form], form: form ? given.form : null,
    matched: fresh.length, of: 9, fresh: fresh.length, new: fresh.map((command) => ({command, cwd: "/repo"})), refused: [given.post]};
};
const stub = new Proxy(function () {}, {get: (target, key) => (key === Symbol.toPrimitive ? () => "" : key === Symbol.iterator ? [][Symbol.iterator].bind([]) : stub), apply: () => stub});
const target = new FakeNode("select");
target.selectedOptions = [{textContent: "every agent"}];
const sheet = new FakeNode("div");
const provided = {
  document: {createElement: (tag) => new FakeNode(tag), createElementNS: (ns, tag) => new FakeNode(tag), getElementById: (id) => (id === "emoji-bases" ? {textContent: JSON.stringify(given.bases)} : sheet), querySelectorAll: () => [], addEventListener() {}},
  Node: FakeNode, window: {setTimeout: (run) => timers.push(run), clearTimeout() {}, matchMedia: () => ({matches: false, addEventListener() {}}), addEventListener() {}},
  DRAFT_DELAY: 1, localInput: () => "2026-12-12T00:00", targetSelect: () => target, ruleAgents: () => ["*"], createRule: async (fields) => { record.rules += 1; record.created.push(fields); return true; }, load: async () => null, fail: () => ["400 refused"],
  sendJson: async (path, body) => {
    if (path === "/api/rules/assist") { record.assist.push(body); return {ok: true, data: {job: "0123456789abcdef"}}; }
    if (path === "/api/rules/match") { record.match.push(body); return reply.verdict; }
    record.suggest.push(body.picks);
    record.scopes.push(body.scope);
    return {ok: true, data: answerFor(body.picks, body.scope)};
  },
  getJson: async (path) => (path === "/api/rules/assist" ? {ok: true, data: {harnesses: [{name: "claude-code", models: ["haiku"], installed: true}]}} : {ok: true, data: reply.current}),
};
const scope = new Proxy({}, {has: (target, key) => typeof key === "string" && (key in provided || !(key in globalThis)), get: (target, key) => (key === Symbol.unscopables ? undefined : key in provided ? provided[key] : stub)});
const page = new Function("scope", `with (scope) {\n${given.source}\nreturn {allowTabs, allowWizard, allowTokens};\n}`)(scope);
const walk = (node, skip) => (node instanceof FakeNode && !(skip && skip(node)) ? [node, ...node.nodes.flatMap((kid) => walk(kid, skip))] : []);
const classed = (name) => (node) => node.className.split(" ").includes(name);
const find = (root, test) => walk(root).find(test);
const fire = (node, type, extra) => (node.listeners[type] || []).forEach((run) => run({type, target: node, currentTarget: node, preventDefault() {}, stopPropagation() {}, ...extra}));
const settle = async () => {
  for (let round = 0; round < 6; round += 1) {
    await new Promise((done) => setImmediate(done));
    timers.splice(0).forEach((run) => run());
  }
};
const folded = (node) => classed("allow-adjust")(node) || classed("allow-experts")(node);
(async () => {
  const out = {};
  const first = answerFor(null, null);
  const tabs = await page.allowTabs("a1", first, given.scope);
  out.tabScopes = [...new Set(record.scopes.splice(0))];
  const [form] = page.allowWizard("a1", first, tabs);
  await settle();
  const tabNodes = walk(form).filter(classed("allow-tab"));
  const describe = find(form, classed("allow-describe-text"));
  const selected = () => tabNodes.filter((node) => node.getAttribute("aria-selected") === "true").map((node) => node.textContent);
  out.order = form.children.map((node) => node.className || node.tag);
  out.tabs = tabNodes.map((node) => [node.textContent, node.getAttribute("role")]);
  out.open = {selected: selected(), describe: describe.value, adjustOpen: find(form, classed("allow-adjust")).hasAttribute("open"), cards: walk(form).filter(classed("allow-preset")).length};
  out.loose = find(form, classed("allow-sentence")).nodes.filter((kid) => !(kid instanceof FakeNode)).map(String);
  const outside = walk(form, folded);
  out.once = {tokens: outside.filter(classed("allow-tokens")).length, chips: outside.filter((node) => node.getAttribute("data-full") === given.ask).length, tabTokens: tabNodes.filter((node) => find(node, classed("allow-tokens"))).length,
    chipLine: walk(find(form, classed("allow-adjust"))).filter(classed("allow-chip")).length};
  out.examples = ["allow-allowed", "allow-refused"].map((name) => walk(find(form, classed(name)) || new FakeNode("ul")).filter(classed("cmd-chip")).map((node) => node.getAttribute("data-full")));
  fire(tabNodes.find((node) => node.getAttribute("data-tab") === "readonly"), "click");
  await settle();
  out.readonly = {selected: selected(), describe: describe.value, line: find(form, classed("allow-sentence-line")).textContent, refuses: find(form, classed("allow-refuses")).textContent};
  fire(tabNodes.find((node) => node.textContent === "Recommended"), "click");
  await settle();
  describe.value = "allow every read-only API call";
  fire(describe, "input");
  fire(find(form, classed("allow-spark")), "click");
  await settle();
  const suggestion = find(form, classed("allow-suggestion"));
  out.answer = {text: suggestion.textContent, title: suggestion.title, rule: find(suggestion, classed("allow-suggestion-rule")).textContent,
    changes: walk(suggestion).filter(classed("allow-line")).map((node) => [node.children[0].textContent, node.children[1].getAttribute("data-full")]), sent: record.assist.map((body) => [body.message, body.picks])};
  record.suggest.splice(0);
  fire(find(suggestion, classed("allow-use")), "click");
  await settle();
  out.used = {selected: selected(), describe: describe.value, recount: record.suggest.splice(0), rules: record.rules, cleared: suggestion.nodes.length};
  reply.current = given.replies[1];
  fire(find(form, classed("allow-spark")), "click");
  await settle();
  out.refused = {text: suggestion.textContent, use: Boolean(find(suggestion, classed("allow-use"))), rules: record.rules};
  const line = () => find(form, classed("allow-sentence-line")).textContent;
  const chips = () => walk(form).filter(classed("allow-scope"));
  const chip = (kind) => chips().find((node) => node.getAttribute("data-scope") === kind);
  const field = find(form, (node) => node.getAttribute("aria-label") === "Scope");
  const sign = find(form, (node) => node.hasAttribute("data-sign"));
  const reason = find(form, (node) => node.hasAttribute("data-sign-reason"));
  const kinds = (test) => chips().filter(test).map((node) => node.getAttribute("data-scope"));
  const scoped = () => ({pressed: kinds((node) => node.getAttribute("aria-pressed") === "true"), checked: kinds((node) => walk(node).some((kid) => kid.tag === "svg")), field: field.value, line: line(),
    sent: [...new Set(record.scopes.splice(0))], judged: [...new Set(record.match.splice(0).map((body) => body.scope))]});
  record.scopes.splice(0);
  record.match.splice(0);
  out.scope = {start: scoped(), picked: {}};
  for (const node of chips()) {
    fire(node, "click");
    await settle();
    out.scope.picked[node.getAttribute("data-scope")] = scoped();
  }
  fire(chip("repo"), "click");
  await settle();
  record.scopes.splice(0);
  record.match.splice(0);
  field.value = given.edited;
  fire(field, "input");
  fire(find(form, classed("allow-experts")), "input");
  await settle();
  out.scope.edited = scoped();
  const verdict = async (answer) => {
    reply.verdict = answer;
    fire(chip("repo"), "click");
    await settle();
    const before = record.created.length;
    record.match.splice(0);
    fire(form, "submit");
    await settle();
    return {disabled: sign.disabled, reason: reason.textContent, created: record.created.slice(before).map((fields) => [fields.scope, fields.ask, fields.expires])};
  };
  out.refusedSign = await verdict(given.verdicts[1]);
  out.allowedSign = await verdict(given.verdicts[0]);
  const created = record.created.length;
  fire(find(form, classed("allow-experts")), "input");
  out.debounce = {during: sign.disabled};
  fire(form, "submit");
  await settle();
  Object.assign(out.debounce, {created: record.created.length - created, after: sign.disabled});
  const bound = find(form, (node) => node.getAttribute("role") === "switch");
  const dated = find(form, classed("allow-expiry-row"));
  const days = () => walk(form).filter(classed("allow-expiry"));
  const timed = () => ({hidden: dated.hidden, pressed: days().filter((node) => node.getAttribute("aria-pressed") === "true").map((node) => node.textContent), line: line(), expires: [...new Set(record.match.splice(0).map((body) => body.expires))]});
  record.match.splice(0);
  out.time = {off: {...timed(), chips: days().map((node) => node.textContent), label: bound.getAttribute("aria-label")}};
  bound.checked = true;
  fire(bound, "change");
  await settle();
  out.time.on = timed();
  bound.checked = false;
  fire(bound, "change");
  await settle();
  out.time.again = timed();
  const chained = [["git", ["literal"], true], ["log", ["literal", "word"], false], ["head", ["literal"], true], ["-n", ["literal"], false], ["5", ["literal", "number", "word"], false]]
    .map(([text, classes, starts]) => ({text, classes, directory: "", starts}));
  const chainBase = ["literal", "literal", "literal", "literal", "number"];
  const describes = (found) => Object.fromEntries(found.map((tab) => [tab.key, tab.describe]));
  out.describes = {plain: describes(tabs), chain: describes(await page.allowTabs("a1", {...first, words: chained, picks: chainBase}, given.scope))};
  out.tokens = walk(page.allowTokens(chained, chainBase, null)).slice(1).map((node) => [node.className, node.textContent]);
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error.stack); process.exit(1); });
"""
REPLIES = [
    {"status": "done", "picks": "readonly:gh-api-get", "reason": "Allows every read-only API call.", "tokens": 310, "problem": ""},
    {"status": "done", "picks": None, "reason": "x", "tokens": None, "problem": "the assistant wrote a pattern of its own; it may only pick the safe classes"},
]


def probe(change: tuple[str, str] | None = None) -> dict:
    """Args:
        change: (old, new) replaced once in the first of PAGE_FILES holding old, for a negative control.

    Returns:
        What PAGE found opening the dialog, choosing tabs, asking the assistant and using its answer.
    """
    texts = [(TEMPLATES / name).read_text(encoding="utf-8") for name in PAGE_FILES]
    if change:
        held = next((index for index, text in enumerate(texts) if change[0] in text), None)
        if held is None:
            raise AssertionError(f"no page file holds {change[0]!r}")
        texts[held] = texts[held].replace(*change, 1)
    with tempfile.TemporaryDirectory() as scratch:
        harness, given = Path(scratch) / "harness.js", Path(scratch) / "given.json"
        harness.write_text(PAGE, encoding="utf-8")
        given.write_text(json.dumps({"source": "\n".join(texts), "bases": sorted(signing.EMOJI_BASES), "ask": ASK, "pulls": PULLS, "post": POST, "form": FORM, "words": WORDS, "base": BASE, "replies": REPLIES,
                                     "scope": DRAFTED, "scopes": ROOTS, "where": WHERE, "never": signing.NEVER, "edited": EDITED, "verdicts": VERDICTS}), encoding="utf-8")
        done = subprocess.run(["node", str(harness), str(given)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[-3000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAllowDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe()

    def test_one_column_the_sentence_field_first_then_the_rule_the_tabs_the_folds_and_sign_last(self):
        order = self.data["order"]
        self.assertEqual(order[:2], ["allow-describe", "allow-sentence"])
        self.assertLess(order.index("allow-sentence"), order.index("allow-tabs"))
        self.assertEqual(order[order.index("allow-tabs"):order.index("allow-tabs") + 3], ["allow-tabs", "allow-adjust", "allow-experts"])
        self.assertEqual(order[-1], "allow-sign")

    def test_the_tabs_show_read_only_first_then_narrow_recommended_wide_and_recommended_is_chosen(self):
        self.assertEqual(self.data["tabs"], [["👁 Read-only", "tab"], ["Narrow", "tab"], ["Recommended", "tab"], ["Wide", "tab"]])
        self.assertEqual(self.data["open"], {"selected": ["Recommended"], "describe": "This command with any number or sha in it", "adjustOpen": False, "cards": 0})

    def test_the_command_shows_once_outside_the_folds_and_the_chip_line_sits_behind_adjust_words(self):
        self.assertEqual(self.data["once"], {"tokens": 1, "chips": 0, "tabTokens": 0, "chipLine": len(WORDS)})
        self.assertEqual(self.data["examples"], [[f"{ASK}3"], [POST]])

    def test_the_read_only_tab_reads_its_form_and_refusals_and_fills_the_sentence_field(self):
        found = self.data["readonly"]
        self.assertEqual((found["selected"], found["describe"]), (["👁 Read-only"], FORM["title"]))
        self.assertTrue(found["line"].endswith(FORM["sentence"]))
        self.assertEqual(found["refuses"], "Never: another method, a request body.")

    def test_the_assistant_answers_in_plain_words_with_the_rule_the_changes_and_the_tokens_only_in_the_tooltip(self):
        answer = self.data["answer"]
        self.assertEqual(answer["sent"], [["allow every read-only API call", BASE]])
        self.assertEqual((answer["rule"], answer["title"]), (f"Rule: {FORM['sentence']}", "310 tokens"))
        self.assertEqual(answer["changes"], [["✅", PULLS], ["❌", f"{ASK}3"]])
        for hidden in ("310", "literal", "readonly:", "number"):
            self.assertNotIn(hidden, answer["text"])

    def test_use_this_sets_the_rule_and_recounts_it_and_signing_stays_the_operators(self):
        self.assertEqual(self.data["used"], {"selected": ["👁 Read-only"], "describe": "Allows every read-only API call.", "recount": ["readonly:gh-api-get"], "rules": 0, "cleared": 0})

    def test_a_reply_outside_the_safe_classes_is_refused_with_its_message_and_no_use_button(self):
        self.assertEqual(self.data["refused"], {"text": "Not used: the assistant wrote a pattern of its own; it may only pick the safe classes", "use": False, "rules": 0})

    def test_negative_control_without_the_read_only_tab_first_the_order_breaks(self):
        data = probe(("const tabs = form ? [{key: \"readonly\", label: \"👁 Read-only\", describe: form.title, picks: `${ALLOW_FORM}${form.id}`}, ...drafts] : drafts;",
                      "const tabs = form ? [...drafts, {key: \"readonly\", label: \"👁 Read-only\", describe: form.title, picks: `${ALLOW_FORM}${form.id}`}] : drafts;"))
        self.assertEqual(data["tabs"][0][0], "Narrow")

    def test_negative_control_an_example_list_with_the_asks_own_command_shows_it_twice(self):
        data = probe((".filter((command) => command !== data.command));", ");"))
        self.assertEqual(data["once"]["chips"], 1)

    def test_the_scope_chips_follow_the_folds_and_the_drafted_scope_is_pressed_and_worded_by_the_hub(self):
        order = self.data["order"]
        self.assertEqual(order[order.index("allow-experts") + 1], "row allow-scopes")
        start = self.data["scope"]["start"]
        self.assertEqual((start["pressed"], start["checked"], start["field"]), ([rule_scopes.kind_of(DRAFTED)], [rule_scopes.kind_of(DRAFTED)], DRAFTED))
        self.assertIn(WHERE[DRAFTED], start["line"])
        self.assertEqual(self.data["tabScopes"], [DRAFTED])

    def test_each_chip_yields_its_scope_kind_in_the_drafted_rule_and_the_hubs_words_for_it(self):
        picked = self.data["scope"]["picked"]
        self.assertEqual(sorted(picked), sorted(entry["kind"] for entry in ROOTS))
        for entry in ROOTS:
            with self.subTest(kind=entry["kind"]):
                found = picked[entry["kind"]]
                self.assertEqual((found["field"], found["sent"], found["judged"]), (entry["scope"], [entry["scope"]], [entry["scope"]]))
                self.assertEqual([rule_scopes.kind_of(scope) for scope in found["sent"]], [entry["kind"]])
                self.assertEqual((found["pressed"], found["checked"]), ([entry["kind"]], [entry["kind"]]))
                self.assertIn(WHERE[entry["scope"]], found["line"])

    def test_negative_control_a_chip_that_fills_another_scope_drafts_another_kind(self):
        picked = probe(("      field.value = entry.scope;", "      field.value = scopes[0].scope;"))["scope"]["picked"]
        self.assertNotEqual(picked[rule_scopes.DEFAULT]["sent"], [DRAFTED])

    def test_the_scope_stays_editable_and_the_edit_is_what_counts(self):
        edited = self.data["scope"]["edited"]
        self.assertEqual((edited["field"], edited["sent"], edited["judged"], edited["pressed"]), (EDITED, [EDITED], [EDITED], []))
        self.assertIn(WHERE[EDITED], edited["line"])

    def test_a_repo_scope_drafted_in_a_state_clone_reaches_a_worktrees_checkout_and_no_other_repository(self):
        self.assertTrue(rule_scopes.allows(DRAFTED, f"{REPO}/.worktrees/two"))
        self.assertTrue(rule_scopes.allows(DRAFTED, REPO))
        self.assertFalse(rule_scopes.allows(DRAFTED, f"{REPO}-other/.state/one"))
        self.assertFalse(rule_scopes.allows(DRAFTED, ELSEWHERE))

    def test_sign_stays_off_with_the_hubs_reason_while_the_draft_does_not_allow_its_own_ask(self):
        refused = self.data["refusedSign"]
        self.assertEqual((refused["disabled"], refused["created"]), (True, []))
        self.assertEqual(refused["reason"], f"Sign stays off: {REFUSAL}")

    def test_negative_control_sign_turns_on_once_the_hub_accepts_and_signs_a_never_expiring_repo_rule_for_the_ask(self):
        allowed = self.data["allowedSign"]
        self.assertEqual((allowed["disabled"], allowed["reason"]), (False, ""))
        self.assertEqual(allowed["created"], [[f"repo:{REPO}", "a1", signing.NEVER]])

    def test_time_bound_on_shows_the_date_with_seven_days_pressed_and_off_at_first_and_again_never_expires(self):
        off, on, again = self.data["time"]["off"], self.data["time"]["on"], self.data["time"]["again"]
        self.assertEqual((off["hidden"], off["pressed"]), (True, []))
        self.assertIn(" forever: ", off["line"])
        self.assertEqual((on["hidden"], on["pressed"]), (False, ["7 days"]))
        self.assertIn(" until 2026-12-12: ", on["line"])
        self.assertEqual(len(on["expires"]), 1)
        self.assertNotEqual(on["expires"][0], signing.NEVER)
        self.assertEqual((again["hidden"], again["expires"]), (True, [signing.NEVER]))
        self.assertIn(" forever: ", again["line"])

    def test_negative_control_without_the_judge_sign_stays_on_for_a_draft_the_hub_refuses(self):
        data = probe(("      const result = await sendJson(\"/api/rules/match\", fields());", "      const result = {ok: true, text: \"\"};"))
        self.assertEqual(data["refusedSign"]["disabled"], False)

    def test_the_sentence_holds_no_loose_null_text(self):
        self.assertEqual(self.data["loose"], [])

    def test_negative_control_without_the_filter_the_missing_parts_print_null(self):
        data = probe(("    ].filter(Boolean);\n  }", "    ];\n  }"))
        self.assertIn("null", data["loose"])

    def test_sign_turns_off_at_once_while_a_change_waits_for_the_hub_and_a_submit_meanwhile_signs_nothing(self):
        self.assertEqual(self.data["debounce"], {"during": True, "created": 0, "after": False})

    def test_negative_control_without_the_reset_in_recount_sign_stays_on_and_signs_the_old_draft(self):
        data = probe(("      [current.own, create.disabled] = [false, true];\n", ""))
        self.assertEqual(data["debounce"], {"during": False, "created": 1, "after": False})

    def test_a_chain_draft_shows_or_between_its_commands_and_narrow_says_each_passes_alone_or_chained(self):
        self.assertEqual(self.data["tokens"], [["allow-token", "git"], ["allow-token", "log"], ["allow-or", "or"], ["allow-token", "head"], ["allow-token", "-n"], ["allow-token variable", "‹number›"]])
        tabs = {"readonly": FORM["title"], "recommended": "This command with any number or sha in it", "wide": "This command with any file below its folders and any other arguments"}
        self.assertEqual(self.data["describes"], {"plain": {**tabs, "narrow": "Exactly this command, word for word"},
                                                  "chain": {**tabs, "narrow": "Each of these commands, word for word, alone or chained in any order"}})

    def test_negative_control_without_the_segment_start_check_no_or_separates_the_commands(self):
        data = probe(("[index && word.starts ? h(", "[false ? h("))
        self.assertEqual([kind for kind, _ in data["tokens"]], ["allow-token", "allow-token", "allow-token", "allow-token", "allow-token variable"])


if __name__ == "__main__":
    unittest.main()
