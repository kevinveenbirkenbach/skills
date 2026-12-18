from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import PAGE
from kvb_orchestrator import diffs, foldreasons, payloads
from kvb_orchestrator.signed import limits
from test_hub_grant_mode import MODULES, PROBE, TEMPLATES

LIST_FILE = TEMPLATES / "fold-reasons.json"
PATCH = "@@ -1 +1 @@\n-old\n+new"
BINARY_NOTE = f"binary changed, 10 bytes, sha256 {'0123456789abcdef' * 4}"


def entry(path: str, **changed: object) -> dict:
    return {"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": PATCH, "note": "", **changed}


def server_entries() -> dict[str, dict]:
    """Returns:
        One diff entry per note the hub takes (diffs.NOTES), an opaque file,
        a submodule, a file without a patch and a mode change, each checked
        by diffs.diff_entry() as the hub checks a request.
    """
    found = {note: entry("a.py", patch="" if note in (limits.WITHHELD, *limits.UNSHOWN) else PATCH, note=note) for note in diffs.NOTES}
    found.update({
        "opaque": entry("logo.png", status="B", patch="", additions=0, deletions=0, note=BINARY_NOTE),
        "empty": entry("empty.txt", status="A", patch="", additions=0, deletions=0),
        "executable": entry("run.sh", mode="100644 => 100755", patch="", additions=0, deletions=0),
    })
    return {name: diffs.diff_entry(value, diffs.limits.NEVER_DIFF) for name, value in found.items()}


def payload_entries() -> dict[str, dict]:
    """Returns:
        One payload file per way payloads.read_payload() refuses one, and
        one it reads.
    """
    base = tempfile.gettempdir()
    tmp = Path(tempfile.mkdtemp(dir=base if base.startswith(f"{payloads.PAYLOAD_ROOT}/") else payloads.PAYLOAD_ROOT))
    (tmp / "plain.txt").write_text("ok\n", encoding="utf-8")
    (tmp / "big.txt").write_text("x" * (payloads.PAYLOAD_LIMIT + 1), encoding="utf-8")
    (tmp / "blob.bin").write_bytes(b"\0\1\2")
    (tmp / "link.txt").symlink_to(tmp / "plain.txt")
    (tmp / "denied.txt").write_text("secret\n", encoding="utf-8")
    cases = {
        "read": (tmp / "plain.txt", []), "size": (tmp / "big.txt", []), "binary": (tmp / "blob.bin", []), "symlink": (tmp / "link.txt", []),
        "denied": (tmp / "denied.txt", [str(tmp / "denied.txt")]), "no view": (tmp / "plain.txt", None), "outside": (LIST_FILE, []),
    }
    try:
        return {name: payloads.read_payload(str(path), roots) for name, (path, roots) in cases.items()}
    finally:
        shutil.rmtree(tmp)


NODE_REASONS = r"""
const [dir, emitted] = [process.argv[1], JSON.parse(process.argv[2])];
const FoldReasons = require(`${dir}/foldreasons.js`);
const DiffModes = require(`${dir}/diffmodes.js`);
const page = [];
for (const own of DiffModes.MODES.map(([id]) => id)) {
  for (const lines of [1, 900]) {
    for (const seen of [false, true]) {
      page.push(DiffModes.fold({review: own, threshold: 400}, "review", {path: "a.py", status: "M", additions: lines, deletions: 0}, seen).reason);
    }
  }
}
const named = (reason) => {
  try {
    const found = FoldReasons.of(reason);
    return found && [found.reason, found.mark, found.audited, found.text];
  } catch (error) {
    return ["missing", String(error.message)];
  }
};
console.log(JSON.stringify({page: [...new Set(page)], marks: Object.fromEntries([...new Set([...page, ...emitted, "signed", "nowhere"])].map((reason) => [reason, named(reason)]))}));
"""


def node_reasons(folder: Path) -> dict:
    done = subprocess.run(["node", "-e", NODE_REASONS, str(folder), json.dumps(list(foldreasons.EMITTED))], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def copied_templates(listed: dict) -> Path:
    """Returns:
        A folder with foldreasons.js, diffmodes.js and fold-reasons.json
        holding listed instead of the shipped list.
    """
    folder = Path(tempfile.mkdtemp())
    for name in ("foldreasons.js", "diffmodes.js"):
        shutil.copy(TEMPLATES / name, folder / name)
    (folder / "fold-reasons.json").write_text(json.dumps(listed, ensure_ascii=False), encoding="utf-8")
    return folder


class TestReasonList(unittest.TestCase):
    def test_every_reason_the_server_emits_for_a_diff_entry_has_a_text(self):
        found = {name: foldreasons.diff_reason(value) for name, value in server_entries().items()}
        for name, reason in found.items():
            with self.subTest(name=name, reason=reason):
                self.assertTrue(reason == "" or foldreasons.text_of(reason))
        self.assertEqual({found[limits.OVER_DIFF], found[limits.OVER_BLOB], found[limits.DENIED], found[limits.WITHHELD], found[limits.EXTERNAL], found[limits.GITLINK_NOTE], found["opaque"], found["empty"]},
                         {"size", "rule", "external", "submodule", "binary", "unshown"})
        self.assertEqual((found[""], found[limits.MASKED], found["executable"]), ("", "", ""))

    def test_every_reason_the_server_emits_for_a_payload_file_has_a_text(self):
        found = {name: foldreasons.payload_reason(value) for name, value in payload_entries().items()}
        self.assertEqual(found, {"read": "", "size": "size", "binary": "binary", "symlink": "checkout", "denied": "rule", "no view": "rule", "outside": "checkout"})
        self.assertTrue(all(reason == "" or foldreasons.text_of(reason) for reason in found.values()))
        self.assertEqual(foldreasons.payload_reason({"state": "refused", "reason": "kept from before 241"}), "unshown")

    def test_emitted_lists_every_reason_and_each_has_a_text(self):
        self.assertEqual(set(foldreasons.EMITTED), {"size", "rule", "external", "submodule", "binary", "unshown", "checkout"})
        self.assertTrue(set(foldreasons.EMITTED) <= set(foldreasons.REASONS))

    def test_negative_control_a_reason_missing_from_the_list_fails(self):
        dropped = {key: value for key, value in foldreasons.REASONS.items() if key != "binary"}
        with mock.patch.object(foldreasons, "REASONS", dropped), self.assertRaises(KeyError):
            foldreasons.text_of(foldreasons.diff_reason(server_entries()["opaque"]))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPageReadsTheSameList(unittest.TestCase):
    def test_every_server_and_page_reason_resolves_to_one_marker_and_its_fixed_text(self):
        found = node_reasons(TEMPLATES)
        self.assertEqual(set(found["page"]), {"", "seen", "size", "files", "mode"})
        listed = json.loads(LIST_FILE.read_text(encoding="utf-8"))
        for reason, named in found["marks"].items():
            with self.subTest(reason=reason):
                if reason == "":
                    self.assertIsNone(named)
                elif reason == "nowhere":
                    self.assertEqual(named[0], "missing")
                else:
                    key = listed["aliases"].get(reason, reason)
                    self.assertEqual(named, [key, "🧾" if key in ("seen", "signed") else "ℹ️", key in ("seen", "signed"), listed["reasons"][key]])

    def test_negative_control_a_reason_dropped_from_the_list_fails_on_the_page(self):
        listed = json.loads(LIST_FILE.read_text(encoding="utf-8"))
        del listed["reasons"]["binary"]
        folder = copied_templates(listed)
        try:
            self.assertEqual(node_reasons(folder)["marks"]["binary"][0], "missing")
        finally:
            shutil.rmtree(folder)

    def test_the_page_bundle_carries_the_list_file_verbatim(self):
        bundle = (TEMPLATES / "app.js.j2").read_text(encoding="utf-8")
        self.assertIn('const FOLD_REASONS = {% include "fold-reasons.json" %};\n{% include "foldreasons.js" %}', bundle)


MARKERS = r"""
(async () => {
  const patch = "@@ -1 +1 @@\n-old\n+new";
  const file = (path, extra = {}) => ({path, status: "M", mode: "100644", additions: 1, deletions: 1, patch, note: "", ...extra});
  const diff = [file("logo.png", {status: "B", patch: "", additions: 0, deletions: 0, note: "binary, 10 bytes, sha256 0123456789ab"}), file("done.py"), file("fresh.py"), file("vendor/lib", {mode: "160000"})];
  const item = {...base, kind: "review", id: "r-why", title: "feat: why", gate: "pass", green: true, diff: diff.length, diff_sha256: "d1"};
  const key = diffKey(item);
  const digest = (letter) => letter.repeat(64);
  diffView.cache.set(key, diff);
  diffView.whole.set(key, new Set(["done.py"]));
  diffView.seen.set(key, {"done.py": [0]});
  diffView.folds.set(key, {"logo.png": {reason: "binary", digest: digest("b")}, "done.py": {reason: "", digest: digest("d")}, "fresh.py": {reason: "", digest: digest("f")}, "vendor/lib": {reason: "submodule", digest: digest("e")}});
  settings.diffs = {review: "new", threshold: 400};
  const fetched = [];
  const sheets = [];
  getJson = async (url) => {
    fetched.push(url);
    return {ok: true, status: 200, text: "", data: {digest: digest("d"), rows: [{actor: "operator", ts: 1_796_000_100, action: "seen", digest: digest("d"), path: "done.py", card: "review:b", title: "fix(store) b"}, {actor: "operator", ts: 1_796_000_000, action: "rejected", digest: digest("d"), path: "done.py", card: "review:a", title: "feat: a"}]}};
  };
  openSheet = (title, body) => sheets.push({title, body});
  const sections = all(h("div", {}, diffBlocks(item))).filter((node) => node.tag === "section");
  const heads = Object.fromEntries(sections.map((section) => {
    const details = all(section).find((node) => node.tag === "details");
    const head = all(section).find((node) => (node.getAttribute("class") || "").split(" ").includes("diff-head"));
    const marks = all(head).filter((node) => (node.getAttribute("class") || "").split(" ").includes("fold-mark"));
    return [section.getAttribute("data-path"), {open: details ? details.getAttribute("open") !== null : null, fold: details ? details.getAttribute("data-fold") : null, marks: marks.map((node) => [node.tag, node.getAttribute("data-mark"), text(node), node.getAttribute("title")])}];
  }));
  const receipt = all(h("div", {}, sections)).find((node) => node.tag === "button" && node.getAttribute("data-mark") === "signed");
  receipt.click();
  for (let round = 0; round < 50; round += 1) {
    await null;
  }
  const list = sheets[0].body;
  const rows = all(list).filter((node) => node.tag === "li").map((node) => ({action: node.getAttribute("data-action"), text: text(node)}));
  console.log(JSON.stringify({heads, fetched, title: sheets[0].title, rows, when: [absolute.format(stampOf(1_796_000_100)), absolute.format(stampOf(1_796_000_000))]}));
})().catch((error) => { console.error(error && error.stack || error); process.exit(1); });
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMarkersOnTheDiff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probe = PROBE.replace("const probe = `", f"const probe = {json.dumps(MARKERS)};\nconst unused = `", 1)
        done = subprocess.run(["node", "-e", probe, str(TEMPLATES), json.dumps(MODULES)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout.splitlines()[0])
        cls.texts = json.loads(LIST_FILE.read_text(encoding="utf-8"))["reasons"]

    def test_every_closed_file_carries_exactly_one_marker_and_an_open_one_none(self):
        heads = self.data["heads"]
        self.assertEqual({path: [mark[1:3] for mark in found["marks"]] for path, found in heads.items()},
                         {"logo.png": [["binary", "ℹ️"]], "done.py": [["signed", "🧾"]], "fresh.py": [], "vendor/lib": [["submodule", "ℹ️"]]})
        self.assertEqual((heads["fresh.py"]["open"], heads["done.py"]["fold"], heads["vendor/lib"]["fold"]), (True, "signed", "submodule"))

    def test_the_info_tooltip_is_the_fixed_text_of_the_list(self):
        self.assertEqual(self.data["heads"]["logo.png"]["marks"][0][3], self.texts["binary"])
        self.assertEqual(self.data["heads"]["vendor/lib"]["marks"][0][3], self.texts["submodule"])

    def test_the_receipt_is_a_button_whose_click_lists_the_files_audit_rows_newest_first(self):
        tag, _, _, title = self.data["heads"]["done.py"]["marks"][0]
        self.assertEqual(tag, "button")
        self.assertIn(self.texts["signed"], title)
        self.assertEqual(self.data["fetched"], [f"/api/audit/file?digest={'d' * 64}"])
        self.assertEqual(self.data["title"], "Audit: done.py")
        self.assertEqual([row["action"] for row in self.data["rows"]], ["seen", "rejected"])
        for row, when, actor in zip(self.data["rows"], self.data["when"], ("operator", "operator"), strict=True):
            self.assertIn(when, row["text"])
            self.assertIn(actor, row["text"])
            self.assertIn("d" * 12, row["text"])


class TestAuditRowsPerFile(HubCase):
    def review(self, branch: str, diff: list[dict]) -> str:
        result = self.tool("review_request", {**self.arguments(f"feat: {branch}", "", self.page(f"{branch}.html", PAGE)), **self.branched(f"feature/{branch}"), "agent": "Skills", "diff": diff})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def folds(self, review_id: str) -> dict:
        status, _, body = self.get(f"/api/diffs/review/{review_id}")
        self.assertEqual(status, 200, body)
        return json.loads(body)["folds"]

    def card_folds(self, review_id: str) -> dict:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return next(card for card in json.loads(body)["cards"] if card["id"] == f"review:{review_id}")["folds"]

    def audit(self, digest: str) -> list[dict]:
        status, _, body = self.get(f"/api/audit/file?digest={digest}")
        self.assertEqual(status, 200, body)
        return json.loads(body)["rows"]

    def test_a_seen_file_returns_its_audit_rows_and_an_unseen_one_none(self):
        signer = self.pin()
        seen = self.review("a", [entry("app.py")])
        unseen = self.review("b", [entry("lib.py", patch="@@ -1 +1 @@\n-x\n+y"), entry("logo.png", status="B", patch="", additions=0, deletions=0, note=BINARY_NOTE)])
        folds = self.folds(seen)
        self.assertEqual(self.audit(folds["app.py"]["digest"]), [])
        proven = self.proven([self.entry("review", seen, "", "")], signer)
        self.assertEqual(self.call("POST", f"/reviews/{seen}/approve", proven, self.guard(self.host))[0], 200)
        [row] = self.audit(folds["app.py"]["digest"])
        self.assertEqual({key: row[key] for key in ("actor", "action", "digest", "path", "card", "title")},
                         {"actor": "operator", "action": "seen", "digest": folds["app.py"]["digest"], "path": "app.py", "card": f"review:{seen}", "title": "feat: a"})
        self.assertIsInstance(row["ts"], float)
        later = self.folds(unseen)
        self.assertEqual((self.audit(later["lib.py"]["digest"]), self.audit(later["logo.png"]["digest"])), ([], []))
        self.assertEqual((later["lib.py"]["reason"], later["logo.png"]["reason"]), ("", "binary"))

    def test_the_rows_of_one_file_come_newest_first_across_cards(self):
        signer = self.pin()
        first = self.review("d", [entry("app.py")])
        again = self.review("e", [entry("app.py")])
        proven = self.proven([self.entry("review", first, "", "")], signer)
        self.assertEqual(self.call("POST", f"/reviews/{first}/approve", proven, self.guard(self.host))[0], 200)
        self.assertEqual(self.call("POST", f"/reviews/{again}/reject", b"", self.guard(self.host))[0], 200)
        digest = self.folds(again)["app.py"]["digest"]
        self.assertEqual(digest, self.folds(first)["app.py"]["digest"])
        rows = self.audit(digest)
        self.assertEqual([(row["action"], row["card"]) for row in rows], [("rejected", f"review:{again}"), ("seen", f"review:{first}")])
        self.assertGreater(rows[0]["ts"], rows[1]["ts"])

    def test_the_diff_and_the_match_card_name_the_same_reason_and_digest_per_file(self):
        review_id = self.review("c", [entry("app.py"), entry("logo.png", status="B", patch="", additions=0, deletions=0, note=BINARY_NOTE), entry("big.py", patch="", note=limits.OVER_DIFF)])
        self.assertEqual(self.folds(review_id), self.card_folds(review_id))
        self.assertEqual({path: found["reason"] for path, found in self.folds(review_id).items()}, {"app.py": "", "logo.png": "binary", "big.py": "size"})

    def test_negative_control_a_digest_that_is_no_sha256_is_refused(self):
        for digest in ("", "x" * 64, "a" * 63):
            with self.subTest(digest=digest):
                self.assertEqual(self.get(f"/api/audit/file?digest={digest}")[0], 400)


if __name__ == "__main__":
    unittest.main()
