"""Exercise requirement 121: a comment draft survives every redraw, saved comments take edit and delete, the sent text is what is left."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PICKS = {
    "page-match.js": ("cardKey", "marksOf", "lineWhere", "markLine", "feedbackOf", "draftSlot", "draftKey", "openDraft", "saveDraftMark", "deleteMark"),
    "page-dialog.js": ("holdDraft", "draftWords", "keepDrafts", "keepTyping"),
    "page-diff.js": ("lineMarksOf", "lineSpanOf", "lineDraftKey", "savedLineMarks"),
}
PROBE = r"""
const vm = require("vm");
class El {
  constructor(tag, attrs) {
    this.tagName = tag.toUpperCase();
    this.dataset = {};
    this.children = [];
    this.listeners = {};
    this.value = "";
    this.selectionStart = 0;
    this.selectionEnd = 0;
    for (const [name, value] of Object.entries(attrs || {})) {
      if (name.startsWith("data-")) {
        this.dataset[name.slice(5)] = value;
      }
    }
  }
  addEventListener(name, run) {
    (this.listeners[name] = this.listeners[name] || []).push(run);
  }
  fire(name) {
    (this.listeners[name] || []).forEach((run) => run({target: this}));
  }
  focus() {
    sandbox.document.activeElement = this;
    this.fire("focus");
  }
  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }
  all() {
    return this.children.flatMap((child) => [child, ...child.all()]);
  }
  querySelectorAll(selector) {
    if (selector !== "textarea[data-draft]" && selector !== "input") {
      throw new Error(`unexpected selector ${selector}`);
    }
    return this.all().filter((node) => (selector === "input" ? node.tagName === "INPUT" : node.tagName === "TEXTAREA" && node.dataset.draft));
  }
  contains(node) {
    return node === this || this.all().includes(node);
  }
  getAttribute() {
    return null;
  }
  replaceChildren(...nodes) {
    this.children = nodes;
  }
}
const sandbox = {
  document: {activeElement: null, body: null},
  h: (tag, attrs) => new El(tag, attrs),
  mentionKeep: (field, shown, wire) => {
    field.picks = [...(field.picks || []), {shown, wire}];
  },
  mentionPicksOf: (field) => field.picks || [],
  matchView: {marks: new Map(), markSeq: 0, drafts: new Map(), typing: null},
  diffView: {markSeq: 0, marks: new Map(), drafts: new Map(), typing: null},
  LineKinds: require(process.argv[2]),
  out: {},
  draws: 0,
};
sandbox.drawMatch = () => {
  sandbox.draws += 1;
};
sandbox.document.body = new El("body", {});
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const card = {id: "review:c1", hash: "h1"};
  const fieldOf = (draft) => draftWords(draft, {class: "field"});
  const rootWith = (...nodes) => {
    const root = h("div", {});
    root.replaceChildren(...nodes);
    return root;
  };

  openDraft(card, "a.py", 3, null);
  const three = matchView.drafts.get("review:c1@h1|line:a.py:3");
  out.opened = [Boolean(three), matchView.typing, draws];
  const first = fieldOf(three);
  const root = rootWith(first);
  keepDrafts(root, () => root.replaceChildren(fieldOf(three)), matchView);
  out.openFocus = [document.activeElement !== first && document.activeElement === root.children[0], matchView.typing];
  const typing = root.children[0];
  typing.value = "rename this";
  typing.fire("input");
  typing.setSelectionRange(6, 6);
  typing.fire("keyup");
  keepDrafts(root, () => root.replaceChildren(h("tr", {}), fieldOf(three)), matchView);
  const again = root.children[1];
  out.redraw = [again !== typing, again.value, again.selectionStart, again.selectionEnd, document.activeElement === again];

  document.activeElement = document.body;
  keepDrafts(root, () => root.replaceChildren(fieldOf(three)), matchView);
  out.unfocused = document.activeElement === document.body;

  const plain = h("textarea", {"aria-label": "Comment"});
  plain.value = "lost";
  const legacy = rootWith(plain);
  plain.focus();
  keepTyping(legacy, () => legacy.replaceChildren(h("textarea", {"aria-label": "Comment"})));
  out.legacy = [document.activeElement === legacy.children[0], legacy.children[0].value];

  openDraft(card, "a.py", 5, null);
  const five = matchView.drafts.get("review:c1@h1|line:a.py:5");
  five.text = "drop it";
  saveDraftMark(marksOf(card), five, "drop it");
  matchView.drafts.delete(five.key);
  out.otherLine = [matchView.drafts.has(three.key), matchView.drafts.get(three.key).text, marksOf(card).length];

  saveDraftMark(marksOf(card), three, "rename this");
  matchView.drafts.delete(three.key);
  const saved = marksOf(card).find((mark) => mark.line === 5);
  openDraft(card, "a.py", 5, saved);
  const edit = matchView.drafts.get(draftKey(card, draftSlot("a.py", 5, saved)));
  out.edit = [edit.text, edit.start, edit.mark === saved.id, edit.key !== five.key];
  saveDraftMark(marksOf(card), edit, "drop it, it is dead");
  matchView.drafts.delete(edit.key);
  out.edited = [marksOf(card).length, feedbackOf(card)];

  const renamed = marksOf(card).find((mark) => mark.line === 3);
  openDraft(card, "a.py", 3, renamed);
  deleteMark(card, renamed);
  out.deleted = [marksOf(card).length, matchView.drafts.has(draftKey(card, draftSlot("a.py", 3, renamed))), feedbackOf(card)];
  deleteMark(card, renamed);
  out.deletedTwice = [marksOf(card).length, feedbackOf(card)];

  saveDraftMark(marksOf(card), {path: "a.py", line: 7, mark: 99}, "gone mark");
  out.goneEdit = feedbackOf(card).split("\\n");

  const span = {ref: "review:r1", path: "b.py", from: 2, until: 4};
  const marks = savedLineMarks([], {...span, mark: null}, "first");
  const more = savedLineMarks(marks, {...span, from: 6, until: 6, mark: null}, "second");
  const changed = savedLineMarks(more, {...span, mark: more[0].id}, "first, better");
  out.lines = [changed.map((mark) => [mark.id, lineSpanOf(mark), mark.comment]), more[0].comment, lineDraftKey(span, null), lineDraftKey(span, more[0])];
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def source() -> str:
    """Returns:
    The named functions and one-line constants of PICKS, each as it stands in
    its template, constants declared with var so they land in the sandbox.
    """
    parts = []
    for name, picks in PICKS.items():
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        for pick in picks:
            found = re.search(rf"^  function {pick}\(.*?^  }}$", text, re.MULTILINE | re.DOTALL) or re.search(rf"^  const {pick} = .*;$", text, re.MULTILINE)
            if found is None:
                raise AssertionError(f"{pick} not found in {name}")
            parts.append(found.group(0).replace(f"const {pick} = ", f"var {pick} = ", 1))
    return "\n".join(parts)


def probed(code: str) -> dict:
    """Args:
        code: the template source PROBE runs against.

    Returns:
        What PROBE found.
    """
    done = subprocess.run(["node", "-e", PROBE, code, str(TEMPLATES / "linekinds.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestCommentDrafts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed(source())

    def test_negative_control_a_redraw_without_the_draft_keeper_loses_focus_and_caret(self):
        head = "function keepDrafts(root, swap, view) {"
        code = source()
        self.assertIn(head, code)
        found = probed(code.replace(head, f"{head}\n    return swap();", 1))
        self.assertEqual(found["redraw"][1], "rename this")
        self.assertEqual((found["redraw"][2], found["redraw"][4]), (0, False))

    def test_opening_a_line_keeps_a_draft_and_asks_for_the_focus(self):
        self.assertEqual(self.data["opened"], [True, "review:c1@h1|line:a.py:3", 1])
        self.assertEqual(self.data["openFocus"], [True, None])

    def test_a_redraw_builds_the_field_again_with_its_text_caret_and_focus(self):
        self.assertEqual(self.data["redraw"], [True, "rename this", 6, 6, True])

    def test_a_redraw_steals_no_focus_from_elsewhere(self):
        self.assertTrue(self.data["unfocused"])

    def test_negative_control_the_old_keeper_drops_a_textarea(self):
        self.assertEqual(self.data["legacy"], [False, ""])

    def test_saving_a_comment_on_another_line_keeps_the_open_draft(self):
        self.assertEqual(self.data["otherLine"], [True, "rename this", 1])

    def test_edit_reopens_the_text_and_saving_replaces_the_mark(self):
        self.assertEqual(self.data["edit"], ["drop it", 7, True, True])
        self.assertEqual(self.data["edited"], [2, "a.py:5: drop it, it is dead\na.py:3: rename this"])

    def test_delete_drops_the_mark_and_its_open_edit_and_the_sent_text_is_what_is_left(self):
        self.assertEqual(self.data["deleted"], [1, False, "a.py:5: drop it, it is dead"])

    def test_negative_control_deleting_a_gone_mark_drops_no_other(self):
        self.assertEqual(self.data["deletedTwice"], [1, "a.py:5: drop it, it is dead"])

    def test_an_edit_whose_mark_is_gone_saves_as_a_new_comment(self):
        self.assertEqual(self.data["goneEdit"], ["a.py:5: drop it, it is dead", "a.py:7: gone mark"])

    def test_review_modal_edits_replace_in_place_and_new_comments_come_last(self):
        self.assertEqual(self.data["lines"], [
            [[1, "b.py:2-4", "first, better"], [2, "b.py:6", "second"]],
            "first",
            "review:r1|line:b.py:2-4",
            "review:r1|mark:1",
        ])


if __name__ == "__main__":
    unittest.main()
