from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MODULES = ["signitems.js", "scriptpick.js", "page-constants.js", "answers.js", "page-reveal.js", "page-dom.js", "page-face.js", "page-dialog.js", "unshown.js", "page-diff.js", "page-opened.js", "page-codebox.js", "filemode.js", "page-filemode.js", "imagediff.js", "page-images.js", "page-expiry.js", "page-inbox.js", "page-grant.js"]
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [dir, names] = [process.argv[1], JSON.parse(process.argv[2])];
class El {
  constructor(tag) { Object.assign(this, {tag, children: [], attrs: {}, dataset: {}, style: {}, handlers: {}, hidden: false, ownText: null}); }
  get textContent() { return this.ownText === null ? text(this) : this.ownText; }
  set textContent(value) { this.ownText = String(value); }
  querySelectorAll(selector) { return all(this).filter((el) => selector === "[data-field]" && Object.hasOwn(el.attrs, "data-field")); }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
    if (key.startsWith("data-")) {
      this.dataset[key.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase())] = String(value);
    }
  }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener(name, handler) { this.handlers[name] = handler; }
  click() { return this.handlers.click({stopPropagation() {}, preventDefault() {}}); }
  focus() {}
  remove() {}
}
const all = (node) => [node, ...(node.children || []).filter((child) => child instanceof El).flatMap(all)];
const text = (node) => (typeof node === "string" ? node : Array.isArray(node) ? node.map(text).join("") : (node.children || []).map(text).join(""));
const buttons = (node) => all(node).filter((el) => el.tag === "button");
const document = {
  currentScript: null, body: new El("body"), hidden: false, activeElement: null,
  getElementById: (id) => Object.assign(new El("div"), {textContent: id === "emoji-bases" ? "[]" : id === "git-grants" ? fs.readFileSync(`${dir}/../client/git-grants.json`, "utf8") : ""}),
  createElement: (tag) => new El(tag), createElementNS: (ns, tag) => new El(tag), querySelectorAll: () => [],
};
const now = 1_800_000_000;
const base = {agent: "Store", to: "Store", detail: "", green: false, gate: "", score: "", warnings: [], options: [], recommended: "", command: "", directory: "/repo", sha256: "s", runnable: false, deniable: false, job: null, rule: null, dry_run: null, diff: null, pinned: false, until: 0, held: false, ts: now, reviews: []};
const items = {
  green: {...base, kind: "review", id: "r-green", title: "feat: green", gate: "pass", green: true},
  red: {...base, kind: "review", id: "r-red", title: "feat: red", gate: "fail"},
  ask: {...base, kind: "ask", id: "a-1", title: "git push: ask", command: "git push"},
  run: {...base, kind: "operator", id: "operator/run", title: "make install", command: "make install", runnable: true, deniable: true},
  pick: {...base, kind: "decision", id: "d-1", title: "Which?", recommended: "A", options: [{label: "A", description: ""}, {label: "B", description: ""}]},
  rule: {...base, kind: "rule", id: "1123456789abcdef", title: "Rule ask Bash make deploy"},
  open: {...base, kind: "decision", id: "d-2", title: "Open?", options: [{label: "A", description: ""}, {label: "B", description: ""}]},
  row: {...base, kind: "operator", id: "operator/ask", title: "Ship it?", command: "Ship it?", check: "decision", deniable: true, options: [{label: "Yes", description: ""}]},
};
const mode = {value: "select"};
const sets = [];
const listeners = [];
const context = {
  console, document, JSON, Math, Date, Intl, Promise, Set, Map, Number, String, Array, Object, RegExp, Boolean, Error, setTimeout,
  Node: El, Element: El, HTMLElement: El, ResizeObserver: class { observe() {} unobserve() {} },
  window: {location: {hash: "", hostname: "localhost", port: "8737", pathname: "/"}, setTimeout: () => 0, clearTimeout: () => {}, setInterval: () => 0, clearInterval: () => {}, getSelection: () => "", matchMedia: () => ({matches: false})},
  state: {inbox: [], radio: [], messages: [], settings: {}, now}, inboxDom: null, settings: {undo: 3, diffs: {review: "open", threshold: 400}},
  Diffs: require(`${dir}/diffs.js`), DiffModes: require(`${dir}/diffmodes.js`), FoldReasons: require(`${dir}/foldreasons.js`), LineKinds: require(`${dir}/linekinds.js`), Expiry: require(`${dir}/expiry.js`),
  ui: {screen: "inbox", busy: false, selected: new Set(), cursor: 0, snoozed: false, asOf: null},
  known: {batches: new Set()},
  ViewStore: {get: (path) => (path === "approval.mode" ? mode.value : null), set: (path, value) => { sets.push([path, value]); mode.value = value; }, on: (path, callback) => listeners.push([path, callback])},
  denySplit: () => new El("deny"), jobOpen: () => false, load: async () => {}, openItem: () => {},
  itemHash: async (item) => JSON.stringify(item), textDigest: async (value) => value, canonical: JSON.stringify, SIGNED_ELSE: "The hub asked to sign something else.",
  base, items, mode, sets, listeners, all, text, buttons, kept: new Map(),
  stored: (key, fallback) => (context.kept.has(key) ? context.kept.get(key) : fallback), keep: (key, value) => { context.kept.set(key, value); return true; },
};
const source = names.map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n");
const probe = `
const proofs = [];
const sent = [];
const accepts = [];
const sheets = [];
let renders = 0;
let streams = 0;
let signing = false;
proofFor = async (entries) => { proofs.push(entries.map((entry) => entry.kind + ":" + entry.id)); sent.push(entries.map((entry) => entry.label)); return signing ? {proof: "p"} : null; };
sendJson = async () => ({ok: true, data: {id: \`b\${proofs.length}\`, due: 0}});
undoToast = () => {};
acceptRule = async (item) => { accepts.push(item.id); return true; };
openSheet = (title, body) => { sheets.push(body); };
closeSheet = () => {};
render = () => { renders += 1; };
drawStream = () => { streams += 1; };
toast = () => ({remove() {}});
const results = {};
const taken = async () => {
  for (let round = 0; round < 50; round += 1) {
    await null;
  }
  return take();
};
const take = () => ({selected: [...ui.selected].sort(), proofs: proofs.splice(0), labels: sent.splice(0), accepts: accepts.splice(0), renders, streams});
const dialogOf = (item) => { const made = choiceOf(item, () => {}); return Array.isArray(made) ? made[1] : made; };
const option = (item, label) => buttons(dialogOf(item)).find((button) => (button.getAttribute("title") || "").startsWith(\`\${label}: \`));
const pressedOptions = (item) => buttons(dialogOf(item)).filter((button) => button.getAttribute("aria-pressed") === "true").map((button) => button.getAttribute("title").split(": ")[0]);
const press = (item) => {
  const first = actionsFor(item)[0];
  return {pressed: first.getAttribute("aria-pressed"), title: first.getAttribute("title"), disabled: Boolean(first.disabled), picked: (first.getAttribute("class") || "").split(" ").includes("picked")};
};
const labels = (node) => buttons(node).map((button) => button.getAttribute("aria-label"));
const byName = (node, label) => buttons(node).find((button) => button.getAttribute("aria-label") === label);
(async () => {
  const drawn = [{path: "a.png", status: "B", mode: "100644", additions: 0, deletions: 0, patch: "", note: ""}];
  for (const key of ["green", "red"]) {
    Object.assign(items[key], {diff: 1, sealed_sha256: "", files_sha256: "", diff_sha256: JSON.stringify(SignItems.boundReview(drawn, "", "", "", "", ""))});
    diffView.cache.set(diffKey(items[key]), drawn);
  }
  state.inbox = Object.values(items).map((item) => ({...item}));
  const of = (key) => state.inbox.find((item) => item.id === items[key].id);
  results.unpressed = press(of("green"));
  await approveOne(of("green"));
  results.added = (await taken());
  results.pressed = press(of("green"));
  await approveOne(of("green"));
  results.removed = (await taken());
  for (const key of ["green", "ask", "run", "pick"]) {
    await approveOne(of(key));
  }
  results.collected = (await taken());
  results.solo_titles = [press(of("red")).title, press(of("rule")).title];
  await approveOne(of("red"));
  results.red = {...(await taken()), press: press(of("red"))};
  await approveOne(of("rule"));
  results.rule = {...(await taken()), press: press(of("rule"))};
  await approveOne(of("red"));
  await approveOne(of("rule"));
  results.solo_out = (await taken());
  grantBoot();
  const bar = grantView.tray;
  const summary = () => all(bar).find((node) => node.tag === "summary").getAttribute("aria-label");
  results.tray = {summary: summary(), labels: labels(bar), main: buttons(bar)[0].getAttribute("aria-label"), listen: listeners.map(([path]) => path)};
  byName(bar, "Remove make install").click();
  results.unpicked = (await taken());
  byName(bar, "Clear").click();
  results.cleared = (await taken());
  byName(bar, "Direct").click();
  results.switched = sets.splice(0);
  drawGrant();
  results.direct_tray = {summary: summary(), labels: labels(bar), main: buttons(bar)[0].getAttribute("id")};
  results.direct_press = press(of("green"));
  await approveOne(of("green"));
  results.direct = (await taken());
  ui.selected.add(keyOf(of("run")));
  results.direct_picked = press(of("run"));
  drawGrant();
  results.direct_selection = {main: buttons(bar)[0].getAttribute("aria-label"), labels: labels(bar)};
  ui.selected.clear();
  results.direct_pick = {before: (await taken())};
  await option(of("open"), "B").click();
  results.direct_pick.after = (await taken());
  mode.value = "select";
  await option(of("open"), "B").click();
  results.option_added = {...(await taken()), pressed: pressedOptions(of("open"))};
  await option(of("open"), "B").click();
  results.option_removed = {...(await taken()), pressed: pressedOptions(of("open"))};
  await option(of("open"), "B").click();
  await option(of("pick"), "B").click();
  await option(of("row"), "Yes").click();
  results.option_row = {pressed: pressedOptions(of("row")), batchable: batchable(of("row"))};
  await approveOne(of("green"));
  await approveOne(of("red"));
  await approveOne(of("rule"));
  results.all = (await taken());
  const actions = selectionActions(state.inbox);
  results.all_grant = actions.grant.getAttribute("aria-label");
  await actions.grant.click();
  const sheet = sheets.splice(0)[0];
  results.all_note = text(sheet[0]);
  signing = true;
  await buttons(sheet[2]).find((button) => text(button).startsWith("Grant ")).click();
  results.all_granted = (await taken());
  const commit = {...base, kind: "operator", id: "operator/commit", title: "git commit", command: "git commit", runnable: true, deniable: true, reviews: [{id: "r-green", status: "pending", gate: "pass"}, {id: "r-red", status: "pending", gate: "fail"}, {id: "r-old", status: "approved", gate: "pass"}]};
  state.inbox = [...Object.values(items).map((item) => ({...item})), commit];
  const runOf = (row) => actionsFor(row)[0];
  results.run_label = runOf(commit).getAttribute("aria-label");
  await runOf(commit).click();
  results.run_collected = {...(await taken()), sheets: sheets.splice(0).length};
  ui.selected.clear();
  mode.value = "direct";
  await runOf(commit).click();
  const runSheet = sheets.splice(0)[0];
  results.run_note = text(runSheet[0]);
  await buttons(runSheet[2]).find((button) => text(button).startsWith("Grant ")).click();
  results.run_granted = (await taken());
  results.run_stuck = runOf({...commit, reviews: [{id: "r-gone", status: "rejected", gate: "pass"}]}).getAttribute("disabled");
  results.run_plain = runOf({...commit, reviews: [{id: "r-old", status: "approved", gate: "pass"}]}).getAttribute("aria-label");
  const waiver = {...base, kind: "decision", id: "d-w", title: "Waive the review for the push of tree t in /repo?", waiver: true, recommended: "Keep blocked", options: [{label: "Keep blocked", description: ""}, {label: "Waive", description: ""}]};
  state.inbox = [...Object.values(items).map((item) => ({...item})), waiver];
  ui.selected.clear();
  mode.value = "select";
  (await taken());
  await approveOne(waiver);
  await option(waiver, "Waive").click();
  results.waiver = {...(await taken()), batchable: batchable(waiver), collectable: collectable(waiver)};
  markCursor = () => {};
  drawInbox = () => {};
  state.inbox = Object.values(items).map((item) => ({...item}));
  ui.selected.clear();
  const zero = selectionActions(state.inbox);
  const zeroTray = grantSplit("select", zero);
  results.zero = {text: text(zero.grant), aria: zero.grant.getAttribute("aria-label"), disabled: zero.grant.getAttribute("disabled") !== null, tray: buttons(zeroTray).map(text)};
  await zero.grant.click();
  results.zero_click = [...ui.selected];
  results.after_pick = text(selectionActions(state.inbox).grant);
  ui.selected.clear();
  state.inbox = [];
  const bare = selectionActions(state.inbox);
  results.bare = {text: text(bare.grant), disabled: bare.grant.getAttribute("disabled") !== null};
  console.log(JSON.stringify(results));
})().catch((error) => { console.error(error && error.stack || error); process.exit(1); });
`;
vm.runInNewContext(`${source}\n${probe}`, {...context, IntersectionObserver: class { observe() {} }, process});
"""


class TestGrantMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps(MODULES)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_a_grant_in_select_toggles_the_selection_without_a_signature(self):
        self.assertEqual(self.data["added"]["selected"], ["review:r-green"])
        self.assertEqual(self.data["added"]["proofs"], [])
        self.assertEqual((self.data["added"]["renders"], self.data["added"]["streams"]), (1, 1))
        self.assertEqual(self.data["removed"]["selected"], [])
        self.assertEqual(self.data["removed"]["proofs"], [])

    def test_every_selectable_kind_collects_in_select(self):
        self.assertEqual(self.data["collected"]["selected"], ["ask:a-1", "decision:d-1", "operator:operator/run", "review:r-green"])
        self.assertEqual(self.data["collected"]["proofs"], [])

    def test_a_picked_item_shows_a_pressed_pale_green_grant_button_that_a_second_press_takes_out(self):
        self.assertEqual(self.data["unpressed"]["pressed"], "false")
        self.assertTrue(self.data["unpressed"]["title"].startswith("Select: "), self.data["unpressed"])
        self.assertEqual((self.data["unpressed"]["disabled"], self.data["unpressed"]["picked"]), (False, False))
        pressed = self.data["pressed"]
        self.assertEqual((pressed["pressed"], pressed["disabled"], pressed["picked"]), ("true", False, True))
        self.assertEqual(pressed["title"], "Selected: press again to take it out of the selection")

    def test_a_pick_in_direct_also_turns_the_button_pale_and_opens_the_grant_split(self):
        picked = self.data["direct_picked"]
        self.assertEqual((picked["pressed"], picked["disabled"], picked["picked"]), (None, True, True))
        self.assertEqual(self.data["direct_selection"]["main"], "Grant selection (1)")
        self.assertEqual(self.data["direct_selection"]["labels"][-1], "Select")

    def test_a_red_gate_and_a_rule_collect_in_select_and_say_they_sign_alone(self):
        self.assertEqual(self.data["solo_titles"], ["Select: press to add it to the selection; Grant asks its own passkey signature for it"] * 2)
        self.assertIn("review:r-red", self.data["red"]["selected"])
        self.assertEqual((self.data["red"]["proofs"], self.data["red"]["press"]["pressed"]), ([], "true"))
        self.assertIn("rule:1123456789abcdef", self.data["rule"]["selected"])
        self.assertEqual((self.data["rule"]["proofs"], self.data["rule"]["accepts"], self.data["rule"]["press"]["pressed"]), ([], [], "true"))
        self.assertEqual(self.data["solo_out"]["selected"], ["ask:a-1", "decision:d-1", "operator:operator/run", "review:r-green"])

    def test_an_option_pick_posts_at_once_in_direct(self):
        self.assertEqual((self.data["direct_pick"]["after"]["proofs"], self.data["direct_pick"]["after"]["labels"]), ([["decision:d-2"]], [["B"]]))
        self.assertEqual(self.data["direct_pick"]["after"]["selected"], [])

    def test_an_option_pick_collects_with_its_label_in_select_and_the_same_pick_takes_it_out(self):
        self.assertEqual(self.data["option_added"]["selected"], ["decision:d-2"])
        self.assertEqual((self.data["option_added"]["proofs"], self.data["option_added"]["pressed"]), ([], ["B"]))
        self.assertEqual((self.data["option_removed"]["selected"], self.data["option_removed"]["pressed"]), ([], []))
        self.assertEqual(self.data["option_row"], {"pressed": ["Yes"], "batchable": True})

    def test_grant_n_signs_each_rule_and_red_gate_alone_first_then_the_batch_once(self):
        self.assertEqual(self.data["all"]["selected"], ["decision:d-1", "decision:d-2", "operator:operator/ask", "review:r-green", "review:r-red", "rule:1123456789abcdef"])
        self.assertEqual((self.data["all"]["proofs"], self.data["all"]["accepts"]), ([], []))
        self.assertEqual(self.data["all_grant"], "Grant selection (6)")
        self.assertIn("Each rule and each red-gate review first asks its own signature, one after the other (2). Then the passkey signs the rest", self.data["all_note"])
        granted = self.data["all_granted"]
        self.assertEqual(granted["proofs"], [["review:r-red"], ["review:r-green"], ["decision:d-1", "decision:d-2", "operator:operator/ask"]])
        self.assertEqual(granted["labels"], [[""], [""], ["B", "B", "Yes"]])
        self.assertEqual((granted["accepts"], granted["selected"]), (["1123456789abcdef"], []))

    def test_a_commit_row_approves_the_reviews_it_verifies_before_it_runs(self):
        self.assertEqual(self.data["run_label"], "Approve 2 and run")
        self.assertEqual(self.data["run_collected"]["selected"], ["operator:operator/commit"])
        self.assertEqual((self.data["run_collected"]["proofs"], self.data["run_collected"]["sheets"]), ([], 0))
        self.assertIn("first asks its own signature, one after the other (1). Then the passkey signs the rest", self.data["run_note"])
        self.assertEqual(self.data["run_granted"]["proofs"], [["review:r-red"], ["review:r-green", "operator:operator/commit"]])
        self.assertEqual((self.data["run_stuck"], self.data["run_plain"]), ("", "Run"))

    def test_one_split_grants_the_selection_and_its_menu_holds_the_rest(self):
        tray = self.data["tray"]
        self.assertEqual(tray["main"], "Grant selection (4)")
        self.assertEqual(tray["summary"], "4 selected")
        self.assertEqual(tray["labels"], [
            "Grant selection (4)", "Deny selection (2)", "Grant all green (1)",
            "Remove feat: green", "Remove git push: ask", "Remove make install", "Remove Which?",
            "Clear", "Direct",
        ])
        self.assertEqual(tray["listen"], ["approval"])

    def test_a_picked_item_leaves_the_selection_through_its_menu_entry(self):
        self.assertEqual(self.data["unpicked"]["selected"], ["ask:a-1", "decision:d-1", "review:r-green"])
        self.assertEqual(self.data["unpicked"]["proofs"], [])

    def test_clear_empties_the_selection(self):
        self.assertEqual(self.data["cleared"]["selected"], [])

    def test_the_switch_stores_the_mode_in_the_view_store(self):
        self.assertEqual(self.data["switched"], [["approval.mode", "direct"]])

    def test_direct_without_a_pick_shows_select_and_grants_at_once(self):
        self.assertEqual(self.data["direct_tray"], {"summary": "0 selected", "labels": ["Select", "Deny selection (0)", "Grant all green (1)", "Clear"], "main": "grant-select"})
        self.assertEqual(self.data["direct_press"]["pressed"], None)
        self.assertEqual(self.data["direct_press"]["title"], "Grant")
        self.assertEqual(self.data["direct"]["proofs"], [["review:r-green"]])
        self.assertEqual(self.data["direct"]["selected"], [])

    def test_with_no_row_selected_the_grant_button_reads_select_and_picks_the_first_row_never_grant_0(self):
        zero = self.data["zero"]
        self.assertEqual((zero["text"], zero["aria"], zero["disabled"]), ("Select", "Select", False))
        self.assertNotIn("Grant 0", " ".join(zero["tray"]))
        self.assertNotIn("Grant selection (0)", zero["aria"])
        self.assertEqual(len(self.data["zero_click"]), 1)
        self.assertEqual(self.data["after_pick"], "Grant 1")

    def test_with_no_row_to_select_the_button_is_disabled_and_never_reads_grant_0(self):
        self.assertEqual(self.data["bare"], {"text": "Select", "disabled": True})

    def test_a_review_waiver_never_joins_a_selection_and_each_answer_signs_alone_in_select(self):
        waiver = self.data["waiver"]
        self.assertEqual(waiver["proofs"], [["decision:d-w"], ["decision:d-w"]])
        self.assertEqual(waiver["labels"], [["Keep blocked"], ["Waive"]])
        self.assertEqual(waiver["selected"], [])
        self.assertEqual((waiver["batchable"], waiver["collectable"]), (False, False))


if __name__ == "__main__":
    unittest.main()
