"""Exercise requirement 126 in the page: Match card gestures, focus mode and keys turn into passkey-signed GitHub actions."""

from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
PROBE = r"""
const vm = require("vm");
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const make = (tag, attrs, children) => {
  const node = {tag, attrs: attrs || {}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false), listeners: {...((attrs && attrs.on) || {})}, value: "", checked: Boolean(attrs && attrs.checked)};
  node.focus = () => {};
  node.setAttribute = (key, value) => { node.attrs[key] = String(value); };
  node.addEventListener = (type, run) => { node.listeners[type] = run; };
  if (attrs && "value" in attrs) node.value = attrs.value;
  return node;
};
const walk = (node) => (node && typeof node === "object" ? [node, ...node.children.flatMap(walk)] : []);
const textOf = (node) => (node && typeof node === "object" ? node.children.map(textOf).join("") : String(node));
const log = {proofs: [], sent: [], toasts: [], sheets: [], later: [], read: [], opened: []};
let proofAnswer = {proof: {payload: {kind: "approve"}, assertion: {id: "k"}}};
const marks = new Map();
const judged = new Map();
const context = {
  console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, Promise, encodeURIComponent, URLSearchParams,
  h: (tag, attrs, ...children) => make(tag, attrs, children), icon: (name) => make("svg", {"data-icon": name}, []), named: (label, hint) => ({title: hint, "aria-label": label}),
  pill: (text, tone) => make("span", {class: "pill", "data-tone": tone}, [text]), revealed: String, nowSeconds: () => 1800000000, ui: {offline: false},
  btn: (label, cls, run) => make("button", {class: cls, on: {click: run}}, [label]),
  matchAct: (cls, iconName, word, hint, disabled, run, key) => make("button", {class: `match-act ${cls}`, disabled, title: hint, "data-key": key, on: {click: run}}, [word]),
  Shortcuts: {hint: (id, text) => `${text} · ${id}`},
  toast: (title, lines, ok) => log.toasts.push([title, lines, ok]),
  proofFor: async (items, label) => { log.proofs.push({items, label}); return proofAnswer; },
  sendJson: async (path, body) => { log.sent.push({path, body}); return {ok: true, data: {jobs: ["j"]}}; },
  fail: () => ["failed"], fetch: async () => ({ok: false}), drawTasks: () => {}, drawGithubPanel: () => {}, drawMatch: () => {}, drawSkips: () => {},
  openSheet: (title, body) => log.sheets.push({title, body}), closeSheet: () => {}, sheetDraft: () => () => {}, strayNotes: () => {}, mentionWire: (field) => field.value,
  marksOf: (card) => marks.get(card.id) || [], judgedOf: (card) => judged.get(card.id) || new Map(), markLine: (mark) => `${mark.line ? `${mark.path}:${mark.line}` : mark.path}: ${mark.comment}`,
  FOCUS_VERDICTS: {fine: ["Fine", "ok"], flag: ["Flagged", "bad"], "": ["Not judged", "neutral"]},
  laterCard: (card) => log.later.push(card.id), flyOff: (verdict, then) => then(), keep: () => {}, stored: (key, fallback) => fallback, STORE: {githubRead: "r"}, settings: {skips: []},
  matchFocusQuit: () => true, window: {open: (url) => log.opened.push(url)}, GitHubMatch: {readAdded: (list, key) => [key], readValid: () => []},
  answerCloud: () => null, answerHintLine: () => null, answerKeep: () => {}, answerBeyond: (prefill, sent) => sent, state: {claims: []}, HumanAgents: {recipients: () => [], isPerson: () => false}, humanPeople: () => [], HUMAN: "Operator", CLASSES: {post: "Post", call: "Call", broadcast: "Broadcast"},
};
vm.createContext(context);
vm.runInContext(input.sources.join("\n") + "\nglobalThis.probe = {GitHubActions, githubView, githubAccept, githubReject, githubMerge, githubLabels, githubKey, githubActs, githubStatus, githubFocusSummary};", context);
const P = context.probe;
const A = P.GitHubActions;
const flush = async () => { for (let turn = 0; turn < 5; turn += 1) await new Promise((done) => setTimeout(done, 0)); };
const files = [{path: "roles/a/vars/main.yml", status: "M", additions: 1, deletions: 1}, {path: "roles/a/README.md", status: "A", additions: 2, deletions: 0}];
const pr = {id: "gh:o/r#7", task: "o/r#7", kind: "pr", repo: "o/r", number: 7, title: "Pin", sha: input.head, base: "main", checks: "SUCCESS", draft: false, labels: ["dependencies", "bug"], files, changed: 2};
const issue = {id: "gh:o/r#9", task: "o/r#9", kind: "issue", repo: "o/r", number: 9, title: "Drift", sha: "", checks: "", draft: false, labels: [], files: []};
const reset = () => { for (const key of Object.keys(log)) log[key] = []; proofAnswer = {proof: {payload: {kind: "approve"}, assertion: {id: "k"}}}; P.githubView.data = {actions: {}}; };
const sheetSend = async (body) => {
  const sheet = log.sheets[log.sheets.length - 1];
  const field = walk(make("div", {}, [sheet.body])).find((node) => node.tag === "textarea");
  const prefill = field.value;
  field.value = body;
  walk(make("div", {}, [sheet.body])).find((node) => /gh-body-send/.test(node.attrs.class || "")).listeners.click();
  await flush();
  return prefill;
};
(async () => {
  const out = {};
  reset();
  P.githubView.data = {actions: {}};
  marks.set(pr.id, [{id: 1, path: "roles/a/vars/main.yml", line: 0, comment: "pin the digest"}, {id: 2, path: "elsewhere.txt", line: 3, comment: "not a file of the card"}]);
  P.githubAccept(pr);
  await flush();
  out.approve = {proofs: log.proofs.map((call) => call.items), label: log.proofs.map((call) => call.label), sent: log.sent};
  reset();
  proofAnswer = null;
  P.githubAccept(pr);
  await flush();
  out.canceled = {proofs: log.proofs.length, sent: log.sent.length};
  reset();
  P.githubView.data = {actions: {"o/r#7": [{action: "approve", status: "running", output: ""}]}};
  P.githubAccept(pr);
  await flush();
  out.busy = {proofs: log.proofs.length, toast: log.toasts.map(([title]) => title)};
  reset();
  judged.set(pr.id, new Map([["roles/a/README.md", "flag"], ["roles/a/vars/main.yml", "flag"]]));
  P.githubReject(pr);
  out.rejectPrefill = await sheetSend("please split\nthis");
  out.reject = log.proofs.map((call) => call.items);
  reset();
  P.githubReject(pr);
  await sheetSend("   ");
  out.rejectEmpty = {proofs: log.proofs.length, toast: log.toasts.map(([title, lines]) => [title, lines[0]])};
  reset();
  P.githubAccept(issue);
  await sheetSend("reply @alice");
  out.comment = log.proofs.map((call) => call.items);
  reset();
  P.githubReject(issue);
  await sheetSend("closing, see #8");
  out.close = log.proofs.map((call) => call.items.map((one) => [one.action, one.body]));
  reset();
  P.githubReject(issue);
  await sheetSend("");
  out.closeBare = log.proofs.map((call) => call.items.map((one) => one.action));
  reset();
  P.githubMerge({...pr, checks: "FAILURE"});
  await flush();
  out.mergeRed = {proofs: log.proofs.length, toast: log.toasts.map(([title, lines]) => [title, lines[0]])};
  reset();
  P.githubMerge(pr);
  await flush();
  out.merge = log.proofs.map((call) => call.items);
  reset();
  P.githubLabels(pr);
  const form = walk(make("div", {}, [log.sheets[0].body])).find((node) => node.tag === "form");
  const boxes = walk(form).filter((node) => node.attrs.type === "checkbox");
  boxes[0].checked = false;
  walk(form).find((node) => node.attrs["aria-label"] === "Add labels").value = "needs review, bug, x,";
  form.listeners.submit({preventDefault: () => {}});
  await flush();
  out.labels = log.proofs.map((call) => call.items.map((one) => [one.action, one.labels]));
  reset();
  out.keys = Object.fromEntries(["accept", "reject", "later", "github", "merge", "read", "labels", "undo", "acceptAll"].map((move) => [move, P.githubKey(move, {...issue, url: "https://github.com/o/r/issues/9"})]));
  out.keyLog = {later: log.later, opened: log.opened, sheets: log.sheets.map((sheet) => sheet.title)};
  reset();
  const flaggedPr = judged.get(pr.id);
  judged.delete(pr.id);
  const acts = P.githubActs(pr, make("button", {class: "match-act match-later"}, ["Later"]));
  out.acts = walk(acts).filter((node) => node.tag === "button").map((node) => [textOf(node), Boolean(node.attrs.disabled)]);
  out.issueActs = walk(P.githubActs(issue, make("button", {}, ["Later"]))).filter((node) => node.tag === "button").map((node) => textOf(node));
  out.redActs = walk(P.githubActs({...pr, checks: "ERROR"}, make("button", {}, ["Later"]))).filter((node) => node.tag === "button" && textOf(node) === "Merge").map((node) => [Boolean(node.attrs.disabled), node.attrs.title]);
  P.githubView.data = {actions: {"o/r#7": [{action: "approve", status: "done", output: "approved o/r#7"}, {action: "merge", status: "refused", output: "refused: merge waits while checks are red: lint; nothing was sent"}]}};
  const status = P.githubStatus(pr);
  out.status = [status.attrs["data-status"], status.attrs["data-action"], textOf(status)];
  out.noStatus = P.githubStatus(issue);
  out.anyBusy = [A.anyBusy({actions: {"o/r#7": [{status: "queued"}]}}), A.anyBusy({actions: {"o/r#7": [{status: "failed"}]}}), A.anyBusy(null)];
  out.noSha = A.verdictProblem({...pr, sha: ""}, "accept", "");
  judged.set(pr.id, flaggedPr);
  const summary = P.githubFocusSummary(pr, files);
  out.summary = walk(summary).filter((node) => /match-focus-decide/.test(node.attrs.class || "")).map((node) => [node.attrs["data-verdict"], textOf(node)]);
  const fine = new Map(files.map((file) => [file.path, "fine"]));
  const prMarks = marks.get(pr.id);
  const shape = (found) => ({actions: found.items.map((one) => one.action), problem: found.problem});
  out.acceptItems = {
    walked: shape(A.acceptItems(pr, true, prMarks)), unwalked: shape(A.acceptItems(pr, false, prMarks)),
    draft: shape(A.acceptItems({...pr, draft: true}, true, prMarks)), red: shape(A.acceptItems({...pr, checks: "FAILURE"}, true, prMarks)),
    comments: A.acceptItems(pr, true, prMarks).items.map((one) => one.comments.length),
    flagged: shape(A.acceptItems(pr, true, prMarks, 2)), flaggedWord: A.acceptWord(pr, true, 1),
  };
  out.walkedOf = [A.walkedOf(pr, fine), A.walkedOf(pr, new Map([[files[0].path, "flag"], [files[1].path, "fine"]])), A.walkedOf(pr, new Map([[files[0].path, "fine"]])),
    A.walkedOf({...pr, files: []}, new Map()), A.walkedOf(issue, fine), A.walkedOf({...pr, changed: 51}, fine)];
  out.acceptWord = [A.acceptWord(pr, true), A.acceptWord(pr, false), A.acceptWord({...pr, draft: true}, true), A.acceptWord(issue, true)];
  judged.set(pr.id, fine);
  reset();
  P.githubAccept(pr);
  await flush();
  out.walkedAccept = {proofs: log.proofs.map((call) => call.items.map((one) => one.action)), label: log.proofs.map((call) => call.label), sent: log.sent.map((call) => [call.path, call.body.items.map((one) => one.action)]), toasts: log.toasts.map(([title]) => title)};
  reset();
  P.githubAccept({...pr, draft: true});
  await flush();
  out.walkedDraft = {proofs: log.proofs.map((call) => call.items.map((one) => one.action)), toasts: log.toasts.map(([title, lines]) => [title, lines[0]])};
  out.walkedActs = walk(P.githubActs(pr, make("button", {}, ["Later"]))).filter((node) => /match-accept/.test(node.attrs.class || "")).map((node) => [textOf(node), node.attrs.title]);
  out.walkedSummary = walk(P.githubFocusSummary(pr, files)).filter((node) => /match-focus-decide/.test(node.attrs.class || "")).map((node) => [node.attrs["data-verdict"], textOf(node)]);
  judged.set(pr.id, new Map([[files[0].path, "flag"], [files[1].path, "fine"]]));
  reset();
  P.githubAccept(pr);
  await flush();
  out.walkedFlagged = {proofs: log.proofs.map((call) => call.items.map((one) => one.action)), toasts: log.toasts.map(([title, lines]) => [title, lines[0]])};
  judged.set(pr.id, fine);
  judged.set(pr.id, new Map([[files[0].path, "fine"]]));
  reset();
  P.githubAccept(pr);
  await flush();
  out.halfAccept = log.proofs.map((call) => call.items.map((one) => one.action));
  console.log(JSON.stringify(out));
})();
"""


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: file name -> (old, new) text replaced once before the probe runs, a negative control by mutation.

    Returns:
        What PROBE found.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    payload = {"sources": [read("signitems.js"), read("github.js"), read("githubactions.js"), read("rejectsheet.js"), read("page-reject.js"), read("page-github.js")], "head": HEAD}
    done = subprocess.run(["node", "-e", PROBE], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def action(name: str, number: int, target: str, head: str, body: str, comments: list, labels: list) -> dict:
    return {"kind": "github", "action": name, "repo": "o/r", "number": number, "target": target, "head": head, "base": "main" if head else "", "body": body, "comments": comments, "labels": labels}


class TestGithubActionsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_accept_on_a_pr_card_asks_one_passkey_for_exactly_one_approve_with_the_cards_comments(self):
        approve = action("approve", 7, "pr", HEAD, "", [{"path": "roles/a/vars/main.yml", "line": 0, "body": "pin the digest"}], [])
        self.assertEqual(self.data["approve"]["proofs"], [[approve]])
        self.assertEqual(self.data["approve"]["label"], ["Approve o/r#7 @1a2b3c4d5e6f into main with 1 file comment"])
        self.assertEqual(self.data["approve"]["sent"], [{"path": "/api/github/actions", "body": {"items": [approve], "proof": {"payload": {"kind": "approve"}, "assertion": {"id": "k"}}}}])

    def test_a_canceled_passkey_or_a_running_action_sends_nothing(self):
        self.assertEqual(self.data["canceled"], {"proofs": 1, "sent": 0})
        self.assertEqual(self.data["busy"]["proofs"], 0)
        self.assertTrue(self.data["busy"]["toast"][0].endswith("still running"))

    def test_reject_on_a_pr_requests_changes_with_the_text_and_the_comments(self):
        self.assertEqual(self.data["rejectPrefill"], "roles/a/README.md: flagged")
        self.assertEqual(self.data["reject"], [[action("request_changes", 7, "pr", HEAD, "please split\nthis", [{"path": "roles/a/vars/main.yml", "line": 0, "body": "pin the digest"}], [])]])
        self.assertEqual(self.data["rejectEmpty"], {"proofs": 0, "toast": [["Request changes: not sent", "A request for changes needs a comment."]]})

    def test_an_issue_card_comments_on_accept_and_closes_on_reject(self):
        self.assertEqual(self.data["comment"], [[action("comment", 9, "issue", "", "reply @alice", [], [])]])
        self.assertEqual(self.data["close"], [[["comment", "closing, see #8"], ["close", ""]]])
        self.assertEqual(self.data["closeBare"], [["close"]])

    def test_merge_is_its_own_passkey_and_refused_with_a_reason_while_a_check_is_red(self):
        self.assertEqual(self.data["mergeRed"], {"proofs": 0, "toast": [["Merge: refused", "Its checks are red: Merge waits until they pass."]]})
        self.assertEqual(self.data["merge"], [[action("merge", 7, "pr", HEAD, "", [], [])]])
        self.assertEqual(self.data["redActs"], [[True, "Its checks are red: Merge waits until they pass. · match-merge"]])

    def test_the_label_sheet_signs_the_added_and_the_unticked_labels_at_once(self):
        self.assertEqual(self.data["labels"], [[["label_add", ["needs review", "x"]], ["label_remove", ["dependencies"]]]])

    def test_keys_and_buttons_reach_every_action_and_the_card_shows_the_last_result(self):
        self.assertEqual(self.data["keys"], {"accept": True, "reject": True, "later": True, "github": True, "merge": True, "read": True, "labels": True, "undo": False, "acceptAll": False})
        self.assertEqual(self.data["keyLog"]["later"], ["gh:o/r#9"])
        self.assertEqual(self.data["keyLog"]["opened"], ["https://github.com/o/r/issues/9"])
        self.assertEqual(self.data["keyLog"]["sheets"], ["Comment: Drift", "Close: Drift", "Labels: Drift"])
        self.assertEqual(self.data["acts"], [["Request changes", False], ["Later", False], ["Approve", False], ["Merge", False], ["Open", False], ["Read", False], ["Labels", False]])
        self.assertEqual(self.data["issueActs"], ["Close", "Later", "Comment", "Open", "Read", "Labels"])
        self.assertEqual(self.data["status"][:2], ["refused", "merge"])
        self.assertIn("checks are red", self.data["status"][2])
        self.assertIsNone(self.data["noStatus"])
        self.assertEqual(self.data["anyBusy"], [True, False, False])
        self.assertIn("no head commit", self.data["noSha"])
        self.assertEqual(self.data["summary"], [["reject", "Request changes with 1 file comment"]])

    def test_accept_items_approve_and_merge_a_walked_pr_and_approve_alone_otherwise(self):
        self.assertEqual(self.data["acceptItems"]["walked"], {"actions": ["approve", "merge"], "problem": ""})
        self.assertEqual(self.data["acceptItems"]["unwalked"], {"actions": ["approve"], "problem": ""})
        self.assertEqual(self.data["acceptItems"]["draft"], {"actions": ["approve"], "problem": "A draft PR does not merge."})
        self.assertEqual(self.data["acceptItems"]["red"], {"actions": ["approve"], "problem": "Its checks are red: Merge waits until they pass."})
        self.assertEqual(self.data["acceptItems"]["comments"], [1, 0])
        self.assertEqual(self.data["acceptItems"]["flagged"], {"actions": ["approve"], "problem": "2 flagged files: the merge waits until no file is flagged."})
        self.assertEqual(self.data["acceptItems"]["flaggedWord"], "Approve")
        self.assertEqual(self.data["walkedOf"], [True, True, False, False, False, False])
        self.assertEqual(self.data["acceptWord"], ["Approve + merge", "Approve", "Approve", "Comment"])

    def test_green_on_a_walked_pr_signs_one_passkey_over_approve_then_merge(self):
        self.assertEqual(self.data["walkedAccept"]["proofs"], [["approve", "merge"]])
        self.assertEqual(self.data["walkedAccept"]["label"], ["Approve o/r#7 @1a2b3c4d5e6f into main with 1 file comment · Merge o/r#7 @1a2b3c4d5e6f into main"])
        self.assertEqual(self.data["walkedAccept"]["sent"], [["/api/github/actions", ["approve", "merge"]]])
        self.assertEqual(self.data["walkedAccept"]["toasts"], ["Signed: Approve o/r#7 @1a2b3c4d5e6f into main with 1 file comment · Merge o/r#7 @1a2b3c4d5e6f into main"])
        self.assertEqual(self.data["walkedActs"], [["Approve + merge", "Approve + merge with one passkey (swipe right)"]])
        self.assertEqual(self.data["walkedSummary"], [["accept", "Approve + merge with 1 file comment"]])

    def test_a_walked_draft_sends_the_approve_alone_with_a_toast_and_a_half_walk_never_merges(self):
        self.assertEqual(self.data["walkedDraft"]["proofs"], [["approve"]])
        self.assertEqual(self.data["walkedDraft"]["toasts"][0], ["Merge waits: approve only", "A draft PR does not merge."])
        self.assertEqual(self.data["walkedFlagged"]["proofs"], [["approve"]])
        self.assertEqual(self.data["walkedFlagged"]["toasts"][0], ["Merge waits: approve only", "1 flagged file: the merge waits until no file is flagged."])
        self.assertEqual(self.data["halfAccept"], [["approve"]])

    def test_negative_control_without_the_walk_check_an_unwalked_pr_merges(self):
        found = probed({"githubactions.js": ("card.files.every((file) => Boolean(verdicts.get(file.path)))", "true")})
        self.assertEqual(found["halfAccept"], [["approve", "merge"]])

    def test_negative_control_without_the_merge_problem_a_walked_draft_merges(self):
        found = probed({"githubactions.js": ("const problem = mergeWaits(card, walked, flagged);", "const problem = \"\";")})
        self.assertEqual(found["walkedDraft"]["proofs"], [["approve", "merge"]])

    def test_negative_control_without_the_flag_check_a_walked_pr_with_a_flag_merges(self):
        found = probed({"githubactions.js": ("(!walked ? \"\" : flagged ?", "(!walked ? \"\" : false ?")})
        self.assertEqual(found["walkedFlagged"]["proofs"], [["approve", "merge"]])

    def test_negative_control_without_the_head_binding_the_approve_signs_no_head(self):
        found = probed({"githubactions.js": ('head: HEADED.includes(action) ? card.sha || "" : ""', 'head: ""')})
        self.assertEqual(found["approve"]["proofs"][0][0]["head"], "")

    def test_negative_control_without_the_busy_guard_a_second_click_signs_again(self):
        found = probed({"page-github.js": ("if (last && last.busy) {", "if (false) {")})
        self.assertEqual(found["busy"]["proofs"], 1)

    def test_negative_control_without_the_red_check_guard_a_red_pr_asks_for_the_merge_passkey(self):
        found = probed({"githubactions.js": ("if (RED.includes(card.checks)) {", "if (false) {")})
        self.assertEqual(found["mergeRed"]["proofs"], 1)

    def test_the_template_holds_no_jinja_delimiters_and_no_inline_style(self):
        for name in ("githubactions.js", "page-github.js"):
            text = (TEMPLATES / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                for token in ("{{", "{%", "{#", "style=", ".style.", chr(0x2014)):
                    self.assertNotIn(token, text)


if __name__ == "__main__":
    unittest.main()
