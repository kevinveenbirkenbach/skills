"""Requirement 432: a card answered elsewhere leaves a release, the others are signed at once."""

from __future__ import annotations

import json
import subprocess
import unittest

from test_hub_release_gone import INBOX, definition

FUNCTIONS = ("closeGone", "reloadGone", "namedRefusal", "listedRequests", "unlisted", "settleGone", "settledElsewhere", "batchesOf", "submit", "batchSigned", "sendBatch", "withGrantNotes")
CONSTANTS = ("GONE_NOTICE", "CLOSED_WORDS", "GRANTED_WORDS", "refusedIds", "settledIds", "requestKey", "sending", "reviewLike")
PROBE = r"""
const vm = require("vm");
const log = {};
const LISTED = ["pending", "changed", "queued"];
const rowOf = (id) => ({kind: "ask", id, title: `card ${id}`, to: "Store"});
const sandbox = {
  state: {inbox: []}, ui: {busy: false, offline: false, selected: new Set()}, known: {batches: new Set()}, SIGNED_ELSE: "else", RELEASE_OFFLINE: "no hub",
  keyOf: (entry) => `${entry.kind}:${entry.id}`, short: (text) => text, drawInbox: () => null, render: () => null, drawStream: () => null, undoToast: () => null, rememberSigned: async () => null,
  fail: (result) => [String(result.status)],
  load: async () => {
    log.loads += 1;
    sandbox.ui.offline = sandbox.away;
    if (!sandbox.away) {
      sandbox.state.inbox = Object.keys(sandbox.hub).filter((id) => LISTED.includes(sandbox.hub[id])).map(rowOf);
    }
  },
  inboxSigned: async (entries) => {
    const gone = vm.runInNewContext("unlisted", sandbox)(entries);
    return gone.length ? {gone} : {entries: entries.map((entry) => ({...entry, sha256: "s"})), items: [], diffs: []};
  },
  proofFor: async (entries, label, handled) => {
    const over = entries.find((entry) => sandbox.hub[entry.id] !== "pending");
    if (over) {
      handled(sandbox.hub[over.id] === "missing" ? {ok: false, status: 404, data: null} : {ok: false, status: 409, data: {id: over.id, status: sandbox.hub[over.id]}});
      return null;
    }
    return sandbox.cancelled ? null : {proof: "p"};
  },
  sendJson: async (path, body) => { log.sent.push(body.items.map((entry) => entry.id)); return {ok: true, data: {id: "b"}}; },
  toast: (title, lines, good) => { log.toasts.push([title, lines, good]); },
  lineNotes: () => "please rename x", lineMarksOf: () => [], lineNoteOf: String, LineKinds: {ofKind: () => []}, sendFollowUps: async () => true, setLineMarks: () => { log.forgotten += 1; },
  radioSend: async (message) => { log.radio.push(message.text); return true; },
};
vm.runInNewContext(process.argv[1], sandbox);
async function scenario(hub, verb, {shown = Object.keys(hub), away = false, cancelled = false, noted = ""} = {}) {
  Object.assign(log, {sent: [], toasts: [], radio: [], loads: 0, forgotten: 0});
  Object.assign(sandbox, {hub, away, cancelled});
  sandbox.ui.offline = false;
  sandbox.state.inbox = shown.map(rowOf);
  vm.runInNewContext("refusedIds.clear();", sandbox);
  const answer = vm.runInNewContext("submit", sandbox)(Object.keys(hub).map((id) => ({kind: "ask", id, verb})), "Release", undefined, {});
  const signed = await (noted ? vm.runInNewContext("withGrantNotes", sandbox)(rowOf(noted), answer) : answer);
  return {...log, signed: signed && signed.map((entry) => entry.id), left: sandbox.state.inbox.map((item) => item.id), refused: vm.runInNewContext("[...refusedIds]", sandbox), settled: vm.runInNewContext("[...settledIds]", sandbox)};
}
(async () => {
  console.log(JSON.stringify({
    mixed: await scenario({a: "pending", b: "terminal", c: "approved"}, "approve"),
    all: await scenario({a: "terminal"}, "approve"),
    running: await scenario({a: "queued", b: "pending"}, "reject"),
    denied: await scenario({a: "denied", b: "pending"}, "reject"),
    changed: await scenario({a: "changed", b: "pending"}, "approve"),
    missing: await scenario({a: "missing", b: "pending"}, "approve"),
    alone: await scenario({a: "missing"}, "approve"),
    newer: await scenario({a: "pending", b: "pending"}, "approve", {shown: ["a"]}),
    offline: await scenario({a: "pending", b: "pending"}, "approve", {shown: ["a"], away: true}),
    withdrawn: await scenario({a: "withdrawn"}, "approve", {noted: "a"}),
    granted: await scenario({a: "pending"}, "approve", {noted: "a"}),
    ran: await scenario({a: "queued"}, "approve"),
    reopened: await scenario({a: "pending"}, "approve", {cancelled: true}),
  }));
})().catch((error) => { console.error(error && error.stack || error); process.exit(1); });
"""


def probed(source: str) -> dict:
    """Args:
        source: the text of page-inbox.js, real or mutated.

    Returns:
        What PROBE found per scenario, against a hub that stops listing a card once it is finished.
    """
    parts = [definition(source, name, True) for name in CONSTANTS] + [definition(source, name, False) for name in FUNCTIONS]
    done = subprocess.run(["node", "-e", PROBE, "\n".join(parts)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def lines(found: dict, good: bool) -> list:
    """Args:
        found: one scenario of probed().
        good: whether the friendly toasts are wanted, else the errors.

    Returns:
        The lines of each of those toasts.
    """
    return [shown for _, shown, tone in found["toasts"] if tone is good]


class TestReleaseSettled(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = INBOX.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def mutated(self, old: str, new: str) -> dict:
        """Args:
            old: a piece of page-inbox.js.
            new: what stands there instead.

        Returns:
            probed() of the page with that one change.
        """
        changed = self.source.replace(old, new, 1)
        self.assertNotEqual(changed, self.source)
        return probed(changed)

    def test_finished_cards_leave_with_a_friendly_line_and_the_open_one_is_signed(self):
        found = self.data["mixed"]
        self.assertEqual((found["signed"], found["sent"], found["left"], found["refused"], found["settled"]), (["a"], [["a"]], ["a"], [], ["b", "c"]), found)
        self.assertEqual((lines(found, True), lines(found, False)), ([["card b: answered in the terminal"], ["card c"]], []), found)

    def test_a_release_of_finished_cards_only_signs_nothing_and_reports_no_error(self):
        for name in ("all", "alone"):
            with self.subTest(name=name):
                found = self.data[name]
                self.assertEqual((found["signed"], found["sent"], found["left"], len(lines(found, True)), lines(found, False)), ([], [], [], 1, []), found)

    def test_a_card_the_hub_no_longer_knows_leaves_and_the_other_is_signed(self):
        found = self.data["missing"]
        self.assertEqual((found["signed"], found["sent"], lines(found, True), lines(found, False)), (["b"], [["b"]], [["card a"]], []), found)

    def test_a_card_newer_than_the_last_poll_is_signed_and_not_taken_for_finished(self):
        found = self.data["newer"]
        self.assertEqual((found["signed"], found["sent"], found["toasts"]), (["a", "b"], [["a", "b"]], []), found)

    def test_without_an_answer_of_the_hub_nothing_is_signed_and_no_card_leaves(self):
        found = self.data["offline"]
        self.assertEqual((found["signed"], found["sent"], found["left"], found["settled"], lines(found, False)), (False, [], ["a"], [], [["no hub"]]), found)

    def test_only_a_signed_card_sends_the_comments_on_it(self):
        self.assertEqual((self.data["withdrawn"]["signed"], self.data["withdrawn"]["radio"], self.data["withdrawn"]["forgotten"]), ([], [], 0), self.data["withdrawn"])
        self.assertEqual((self.data["granted"]["radio"], self.data["granted"]["forgotten"]), (["Granted: card a. Notes:\nplease rename x"], 1), self.data["granted"])

    def test_a_row_that_was_finished_once_and_is_open_again_is_not_taken_for_finished(self):
        self.assertEqual(self.data["ran"]["settled"], ["a"], self.data["ran"])
        found = self.data["reopened"]
        self.assertEqual((found["signed"], found["sent"], found["left"], found["settled"]), (False, [], ["a"], []), found)

    def test_rejecting_what_runs_already_stays_a_plain_refusal(self):
        found = self.data["running"]
        self.assertEqual((found["signed"], found["sent"], found["refused"], [good for _, _, good in found["toasts"]]), (False, [], [["a", "queued"]], [False]), found)

    def test_rejecting_what_was_denied_already_is_no_error(self):
        found = self.data["denied"]
        self.assertEqual((found["signed"], found["sent"], [good for _, _, good in found["toasts"]]), (["b"], [["b"]], [True]), found)

    def test_a_changed_card_stays_a_refusal(self):
        found = self.data["changed"]
        self.assertEqual((found["signed"], found["sent"], found["refused"]), (False, [], [["a", "changed"]]), found)

    def test_negative_control_without_the_check_one_finished_card_stops_the_whole_release(self):
        found = self.mutated("settledElsewhere(result, entries, label, titles) || ", "")["mixed"]
        self.assertEqual((found["signed"], found["sent"], [good for _, _, good in found["toasts"]]), (False, [], [False]), found)

    def test_negative_control_a_card_missing_after_the_reload_would_stop_the_others(self):
        found = self.mutated("    if (computed.gone) {\n      settleGone(", "    if (computed.gone) {\n      return false;\n      settleGone(")["mixed"]
        self.assertEqual((found["signed"], found["sent"]), (False, []), found)

    def test_negative_control_ids_kept_from_an_earlier_click_settle_an_open_row(self):
        self.assertEqual(self.mutated("    settledIds.clear();\n", "")["reopened"]["signed"], [])


if __name__ == "__main__":
    unittest.main()
