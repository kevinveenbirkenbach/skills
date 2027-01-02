from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import ASK, HOST_STATE, HUB, PAGE, server, signing
from kvb_orchestrator import diffs, rendering
from kvb_orchestrator.errors import ToolError
from test_hub_operator_tasks import (
    MASK,
    MASK_TEXT,
    MASKED,
    SECRET,
    WITHHELD,
    git,
    rules_dir,
    scratch_repo,
)

staged_diff = importlib.import_module("staged_diff")
wholefiles = importlib.import_module("wholefiles")
diffmask = importlib.import_module("diffmask")
sandbox_paths = importlib.import_module("sandbox_paths")
hub_limits = importlib.import_module("hub_limits")
TEMPLATES = HUB / "templates"
FILEMODE = TEMPLATES / "filemode.js"
PYTHON = 'def run():\n    return "done"  # note\ncount = 42'
MARKDOWN = "# Title\n\n<script>alert(1)</script> and **bold**\n\n```mermaid\ngraph TD\n  A-->B\n```\n\n- one\n- two\n\n[bad](javascript:alert(1)) [good](https://example.org)"
HTML = '<html><head><style>p { color: red; }</style><script>document.title = "ran";</script></head><body><p>hi</p><img src="https://example.org/x.png"></body></html>'
VALID_DIFF = (
    {"path": "a.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": "@@ -1 +1 @@\n-x\n+y", "note": ""},
    {"path": "n.md", "status": "A", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -0,0 +1 @@\n+z", "note": MASKED},
    {"path": "w.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "", "note": WITHHELD},
    {"path": "b.png", "status": "B", "mode": "100644", "additions": 0, "deletions": 0, "patch": "", "note": ""},
)
FILEMODE_PROBE = """
const F = require(process.argv[1]);
const views = new Map();
const modified = {path: "a.py", status: "M", note: ""};
const added = {path: "n.py", status: "A", note: ""};
const start = F.viewOf(views, "k", modified);
const filed = F.changed(views, "k", modified, {mode: "file"});
const old = F.changed(views, "k", modified, {side: "old"});
F.changed(views, "n", added, {mode: "file", side: "old"});
console.log(JSON.stringify({
  fileable: [modified, {status: "B", note: ""}, {status: "M", note: F.WITHHELD}, {status: "M", note: "masked"}].map(F.fileable),
  sides: ["M", "A", "D"].map((status) => F.sidesOf({status})),
  start, filed, old, added: F.viewOf(views, "n", added),
  withheld: F.viewOf(new Map([["w", {mode: "file", side: "new"}]]), "w", {status: "M", note: F.WITHHELD}),
  sources: [{kind: "commit", ref: "0123456789abcdef", id: "review:0123456789abcdef"}, {kind: "ask", ref: "1123456789abcdef"}, {kind: "review", id: "2123456789abcdef"}, {kind: "operator", ref: "x"}, {kind: "ask", ref: "../x"}].map(F.sourceOf),
  route: F.route({kind: "review", id: "0123456789abcdef"}, "docs/a b.md", "old", false),
  frame: F.route({kind: "ask", id: "0123456789abcdef"}, "p.html", "new", true),
  attrs: F.frameAttrs("/f", "p.html"),
  mermaid: [{render: "markdown", mermaid: true}, {render: "markdown", mermaid: false}, {render: "code"}, null].map(F.needsMermaid),
}));
"""


SPLIT_RULES = [(("*",), [re.compile(r"token:\s+\S+", re.IGNORECASE | re.MULTILINE)])]
VALUE_RULES = [re.compile(r'password\s*=\s*"[^"]+"', re.IGNORECASE | re.MULTILINE)]
VALUE_OLD = 'password = "S3cretValue123"\n' + "x\n" * 20 + 'login("S3cretValue123")\n'
VALUE_NEW = 'password = "S3cretValue456"\n' + "x\n" * 20 + 'login("S3cretValue123")\n'
QUOTED_RULES = [re.compile(pattern, re.IGNORECASE | re.MULTILINE) for pattern in (r"""token\s*=\s*['"][^'"]{8,}['"]""", r"""password\s*=\s*['"][^'"]{3,}['"]""")]
PADDED = "QUJDREVGR0hJSg"
ARMOR_BEGIN = b"-----BEGIN %s KEY-----\n" % b"PRIVATE"
ARMOR_END = b"-----END %s KEY-----\n" % b"PRIVATE"
ARMOR_BODY = b"MIIEvKEYBODY"
QUOTED_CASES = {
    "base64 padding": (f'token = "{PADDED}=="\n', f'auth = "{PADDED}=="\n', PADDED),
    "a colon inside the value": ('password = "abcdefgh:ijklmnop"\nx = "abcdefgh:ijklmnop"\n', None, "abcdefgh"),
}
SPLIT_CASES = {
    "a key renamed on one side": (b"a: 1\ntoken:\n  s3cr3tvalue\nb: 2\n", b"a: 1\ntok:\n  s3cr3tvalue\nb: 2\n", "s3cr3tvalue"),
    "an armour block losing its BEGIN line": (ARMOR_BEGIN + ARMOR_BODY + b"\n" + ARMOR_END, ARMOR_BODY + b"\n" + ARMOR_END, ARMOR_BODY.decode()),
}


def classes(lines: list) -> list[set[str]]:
    return [{kind for kind, _ in line} for line in lines]


def per_side(texts: list[str | None], patterns: list) -> list[str | None]:
    return [None if text is None else "\n".join(staged_diff.masked(line, spans) if spans else line for line, spans in zip(staged_diff.text_lines(text), staged_diff.hit_spans(text, patterns), strict=True)) for text in texts]


def after_last_separator(line: str, spans: list[tuple[int, int]]) -> set[str]:
    pieces = [line[begin:end] for begin, end in diffmask.merged(spans)]
    found = {candidate for piece in pieces for candidate in (piece.strip(), diffmask.VALUE_SEPARATOR.split(piece)[-1].strip().strip(diffmask.VALUE_QUOTES))}
    return {value for value in found if len(value) >= diffmask.VALUE_FLOOR}


def quoted_leaks() -> dict[str, bool]:
    return {case: secret in "".join(text or "" for text in staged_diff.masked_texts([old, new], QUOTED_RULES)) for case, (old, new, secret) in QUOTED_CASES.items()}


def line_level(texts: list[str | None], patterns: list) -> list[str | None]:
    sides = [None if text is None else list(zip(staged_diff.text_lines(text), staged_diff.hit_spans(text, patterns), strict=True)) for text in texts]
    seen: dict[str, set] = {}
    for line, spans in (pair for side in sides if side is not None for pair in side):
        seen.setdefault(line, set()).add(tuple(staged_diff.merged(spans)))
    covered = {line: kinds for line, kinds in seen.items() if any(kinds)}

    def shown(line: str) -> str:
        kinds = covered.get(line)
        if kinds is None:
            return line
        return staged_diff.masked(line, list(next(iter(kinds)))) if len(kinds) == 1 else MASK

    return [None if side is None else "\n".join(shown(line) for line, _ in side) for side in sides]


def leaks(old: bytes, new: bytes) -> list[str]:
    """Returns:
        Every line in clear in a shipped whole file of old and new that the
        patch masks or that a secret span covers on either side.
    """
    found, shown, clear = staged_diff.entry({"path": "x.yaml", "status": "M", "mode": "100644"}, old, new, SPLIT_RULES, staged_diff.OVER_BLOB)
    texts = staged_diff.whole(found, (("100644", "o"), ("100644", "n")), {"o": old, "n": new}, SPLIT_RULES)
    hidden = {plain[1:] for line, plain in zip(shown, clear or shown, strict=True) if line != plain}
    patterns = staged_diff.rule_patterns("x.yaml", SPLIT_RULES)
    for text in (old.decode("utf-8"), new.decode("utf-8")):
        hidden |= {line for line, spans in zip(staged_diff.text_lines(text), staged_diff.hit_spans(text, patterns), strict=True) if spans}
    return sorted(line for side in texts.values() for line in side.split("\n") if line in hidden)


class TestRendering(unittest.TestCase):
    def test_a_python_file_is_split_into_class_tokens_and_carries_no_style(self):
        found = rendering.rendered("src/app.py", PYTHON)
        self.assertEqual((found["render"], found["language"]), ("code", "python"))
        self.assertIn(["k", "def"], found["lines"][0])
        self.assertIn(["s", '"done"'], found["lines"][1])
        self.assertIn(["c", "# note"], found["lines"][1])
        self.assertIn(["m", "42"], found["lines"][2])
        self.assertEqual("".join(text for _, text in found["lines"][1]), '    return "done"  # note')
        self.assertTrue(all(kind in ("", *rendering.TOKENS) for line in classes(found["lines"]) for kind in line))
        self.assertNotIn("style", json.dumps(found))

    def test_a_block_comment_carries_over_to_the_next_line_and_a_plain_file_stays_plain(self):
        self.assertEqual(rendering.rendered("a.css", "/* a\nb */ x {}")["lines"][1][0], ["c", "b */"])
        self.assertEqual(rendering.rendered("notes.txt", "don't 42")["lines"], [[["", "don't 42"]]])

    def test_markdown_renders_headings_lists_and_mermaid_while_raw_html_and_unsafe_links_stay_text(self):
        found = rendering.rendered("docs/read.md", MARKDOWN)
        blocks = found["blocks"]
        self.assertEqual((found["render"], found["mermaid"]), ("markdown", True))
        self.assertEqual(blocks[0], {"type": "heading", "level": 1, "inline": [{"t": "text", "v": "Title"}]})
        self.assertEqual(blocks[1]["inline"], [{"t": "text", "v": "<script>alert(1)</script> and "}, {"t": "strong", "v": "bold"}])
        self.assertEqual(blocks[2], {"type": "mermaid", "text": "graph TD\n  A-->B"})
        self.assertEqual(blocks[3], {"type": "list", "ordered": False, "items": [[{"t": "text", "v": "one"}], [{"t": "text", "v": "two"}]]})
        self.assertEqual(blocks[4]["inline"], [{"t": "text", "v": "bad"}, {"t": "text", "v": ") "}, {"t": "link", "v": "good", "href": "https://example.org"}])
        self.assertFalse(rendering.rendered("plain.md", "# x\n```py\nx = 1\n```")["mermaid"])

    def test_only_a_pure_html_file_renders_in_the_frame(self):
        self.assertEqual(rendering.rendered("site/index.html", HTML), {"render": "html"})
        self.assertEqual([rendering.kind_of(path) for path in ("a.html", "A.HTML", "a.htm", "a.html.j2", "a.md", "a.py")], ["html", "html", "code", "code", "markdown", "code"])

    def test_negative_control_the_frame_runs_no_script_and_loads_nothing_while_its_style_applies(self):
        policy = rendering.FRAME_CSP.format("N0nce")
        directives = dict((part.strip().split(" ", 1) + [""])[:2] for part in policy.split(";"))
        self.assertEqual(directives["sandbox"], "")
        self.assertNotIn("allow-scripts", policy)
        self.assertNotIn("unsafe-", policy)
        self.assertEqual((directives["script-src"], directives["default-src"], directives["connect-src"], directives["style-src"]), ("'none'", "'none'", "'none'", "'nonce-N0nce'"))
        body = rendering.framed(HTML, "N0nce").decode("utf-8")
        self.assertIn('<style nonce="N0nce">p { color: red; }</style>', body)
        self.assertIn('<script>document.title = "ran";</script>', body)
        self.assertEqual(body.count("N0nce"), 1)


class TestValidFiles(unittest.TestCase):
    def test_whole_files_of_changed_and_added_files_pass(self):
        files = {"a.py": {"old": "x", "new": "y"}, "n.md": {"old": None, "new": "z"}}
        self.assertEqual(diffs.valid_files(files, VALID_DIFF), files)

    def test_negative_control_a_withheld_binary_unknown_or_misshaped_file_is_refused(self):
        for files in ({"w.py": {"old": "x", "new": "y"}}, {"b.png": {"old": "x", "new": "y"}}, {"x.py": {"old": "x", "new": "y"}}, {"n.md": {"old": "", "new": "z"}},
                      {"a.py": {"old": None, "new": "y"}}, {"a.py": {"new": "y"}}, {"a.py": {"old": 1, "new": "y"}}, ["a.py"], {"a.py": {"old": "x" * hub_limits.FILES_LIMIT, "new": "y"}}):
            with self.subTest(files=str(files)[:60]), self.assertRaises(ToolError):
                diffs.valid_files(files, VALID_DIFF)
        with self.assertRaises(ToolError):
            diffs.valid_files({"a.py": {"old": "x", "new": "y"}}, None)


class TestSplitSecret(unittest.TestCase):
    def test_a_secret_matched_on_one_side_stays_masked_in_both_whole_files(self):
        for case, (old, new, secret) in SPLIT_CASES.items():
            with self.subTest(case=case):
                found = staged_diff.entry({"path": "x.yaml", "status": "M", "mode": "100644"}, old, new, SPLIT_RULES, staged_diff.OVER_BLOB)[0]
                texts = staged_diff.whole(found, (("100644", "o"), ("100644", "n")), {"o": old, "n": new}, SPLIT_RULES)
                self.assertEqual(found["note"], MASKED)
                self.assertEqual(leaks(old, new), [])
                self.assertNotIn(secret, json.dumps(texts))

    def test_a_line_whose_spans_agree_on_both_sides_keeps_its_partial_mask(self):
        old, new = b"a token: abc\nx = 1\n", b"a token: abc\nx = 2\n"
        texts = staged_diff.whole(staged_diff.entry({"path": "x.yaml", "status": "M", "mode": "100644"}, old, new, SPLIT_RULES, staged_diff.OVER_BLOB)[0], (("100644", "o"), ("100644", "n")), {"o": old, "n": new}, SPLIT_RULES)
        self.assertEqual(texts, {"old": f"a {MASK_TEXT}\nx = 1", "new": f"a {MASK_TEXT}\nx = 2"})

    def test_a_secret_value_is_masked_wherever_it_recurs_in_both_whole_files(self):
        old, new = staged_diff.masked_texts([VALUE_OLD, VALUE_NEW], VALUE_RULES)
        self.assertEqual((old.split("\n")[-1], new.split("\n")[-1]), (f'login("{MASK}")', f'login("{MASK}")'))
        self.assertNotIn("S3cretValue", old + new)

    def test_a_value_below_the_floor_masks_only_its_own_span(self):
        old, _ = staged_diff.masked_texts(['password = "abc"\nabc = 1', None], VALUE_RULES)
        self.assertEqual(old, f"{MASK_TEXT}\nabc = 1")

    def test_a_quoted_value_with_padding_or_a_colon_is_masked_wherever_it_recurs(self):
        self.assertEqual(quoted_leaks(), dict.fromkeys(QUOTED_CASES, False))
        self.assertEqual(staged_diff.masked_texts([QUOTED_CASES["base64 padding"][0], QUOTED_CASES["base64 padding"][1]], QUOTED_RULES), [MASK_TEXT, f'auth = "{MASK}"'])

    def test_negative_control_the_text_after_the_last_separator_ships_both_values_in_clear(self):
        with mock.patch.object(wholefiles, "secret_values", after_last_separator):
            self.assertEqual(quoted_leaks(), dict.fromkeys(QUOTED_CASES, True))

    def test_ten_times_the_distinct_values_sharing_a_prefix_take_no_more_than_thirty_times_as_long_to_mask(self):
        spent = []
        for count in (500, 5000):
            text = "".join(f'token = "{index:016d}abcdefgh"\n' for index in range(count))
            start = time.process_time()
            old, new = staged_diff.masked_texts([text, text.replace("token", "tokem")], QUOTED_RULES)
            spent.append(time.process_time() - start)
        self.assertLess(spent[1], 30 * spent[0], spent)
        self.assertEqual((old.split("\n")[7], new.split("\n")[7]), (MASK_TEXT, f'tokem = "{MASK}"'))
        self.assertNotIn("abcdefgh", old + new)

    def test_negative_control_the_line_level_masking_ships_a_recurring_value_in_clear(self):
        old, new = line_level([VALUE_OLD, VALUE_NEW], VALUE_RULES)
        self.assertIn("S3cretValue123", old.split("\n")[-1] + new.split("\n")[-1])

    def test_negative_control_the_per_side_masking_ships_the_other_side_in_clear(self):
        with mock.patch.object(wholefiles, "masked_texts", per_side):
            for case, (old, new, secret) in SPLIT_CASES.items():
                with self.subTest(case=case):
                    self.assertIn(secret, "\n".join(leaks(old, new)))


class TestStagedFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.repo = scratch_repo(self.root)
        self.rules = rules_dir(self.root)
        for patch in (
            mock.patch.object(staged_diff, "CACHE", self.root / "cache" / "secret-rules.json"),
            mock.patch.object(sandbox_paths, "MANAGED", self.root / "managed"),
            mock.patch.dict(os.environ, {"HOME": str(self.root), "CLAUDE_CONFIG_DIR": str(self.root / ".claude"), "CLAUDE_PROJECT_DIR": str(self.root / "project")}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_staged_tree_ships_the_old_and_new_whole_file_masked_and_none_of_a_binary(self):
        diff, sealed, files = staged_diff.tree_review(self.repo, git(self.repo, "write-tree").strip(), self.rules)
        self.assertEqual(sorted(files), ["added.txt", "app.py", "gone.txt"])
        self.assertEqual(files["added.txt"], {"old": None, "new": "fresh"})
        self.assertEqual(files["gone.txt"], {"old": "bye", "new": None})
        self.assertEqual(files["app.py"], {"old": "keep = 1\nold = 2", "new": f"keep = 1\nnew = 3\n{MASK_TEXT}\nprint(1)"})
        self.assertNotIn("plain-example", json.dumps(files))
        self.assertEqual(diffs.valid_files(files, diffs.valid_diff(diff, diffs.limits.NEVER_DIFF)), files)
        self.assertEqual(sealed["app.py"].count(SECRET), 1)

    def test_negative_control_a_secret_outside_the_hunk_stays_masked_in_the_whole_file(self):
        lines = [SECRET, *[f"line{index} = {index}" for index in range(20)]]
        (self.repo / "far.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
        git(self.repo, "add", "far.py")
        git(self.repo, "commit", "-q", "-m", "far")
        (self.repo / "far.py").write_text("\n".join([*lines, "tail = 1"]) + "\n", encoding="utf-8")
        git(self.repo, "add", "far.py")
        diff, _, files = staged_diff.bound_review(self.repo, staged_diff.binding(self.repo), self.rules)
        far = next(entry for entry in diff if entry["path"] == "far.py")
        self.assertEqual(far["note"], "")
        self.assertEqual((files["far.py"]["old"].split("\n")[0], files["far.py"]["new"].split("\n")[0]), (MASK_TEXT, MASK_TEXT))
        self.assertNotIn("plain-example", json.dumps(files))

    def test_negative_control_without_secret_rules_every_file_is_withheld_and_ships_no_whole_file(self):
        diff, _, files = staged_diff.tree_review(self.repo, git(self.repo, "write-tree").strip(), None)
        self.assertEqual(files, {})
        self.assertEqual({entry["note"] for entry in diff if entry["status"] != "B"}, {WITHHELD})

    def test_a_committed_tree_ships_its_files_against_its_parent(self):
        git(self.repo, "commit", "-q", "-m", "next")
        head, parent = git(self.repo, "rev-parse", "HEAD").strip(), git(self.repo, "rev-parse", "HEAD~1").strip()
        tree = git(self.repo, "rev-parse", f"{head}^{{tree}}").strip()
        _, _, files = staged_diff.commit_tree_review(self.repo, tree, [parent], self.rules)
        self.assertEqual(files["app.py"]["old"], "keep = 1\nold = 2")
        self.assertEqual(files["added.txt"], {"old": None, "new": "fresh"})


class TestHubFiles(HubCase):
    def review(self, diff: list[dict], files: dict) -> str:
        arguments = {**self.arguments("feat: files", "", self.page("files.html", PAGE)), "agent": "Skills", "diff": diff, "files": files}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def test_the_file_route_serves_the_old_and_new_side_rendered_and_the_frame_sandboxed(self):
        diff = [
            {"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": "@@ -1 +1 @@\n-x = 1\n+x = 2", "note": ""},
            {"path": "doc.md", "status": "A", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -0,0 +1 @@\n+# Hi", "note": ""},
            {"path": "page.html", "status": "A", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -0,0 +1 @@\n+x", "note": ""},
        ]
        review_id = self.review(diff, {"app.py": {"old": "x = 1", "new": "x = 2"}, "doc.md": {"old": None, "new": "# Hi\n<b>raw</b>"}, "page.html": {"old": None, "new": HTML}})
        for side, text in (("new", "2"), ("old", "1")):
            with self.subTest(side=side):
                status, _, body = self.get(f"/api/files/review/{review_id}?path=app.py&side={side}")
                self.assertEqual(status, 200, body)
                self.assertIn(["m", text], json.loads(body)["lines"][0])
        status, _, body = self.get(f"/api/files/review/{review_id}?path=doc.md&side=new")
        self.assertEqual(json.loads(body)["blocks"][1]["inline"], [{"t": "text", "v": "<b>raw</b>"}])
        status, headers, body = self.get(f"/api/files/review/{review_id}/frame?path=page.html&side=new")
        self.assertEqual(status, 200, body)
        policy = headers["content-security-policy"]
        self.assertTrue(policy.startswith("sandbox;"), policy)
        self.assertNotIn("allow-scripts", policy)
        nonce = policy.split("'nonce-", 1)[1].split("'", 1)[0]
        self.assertIn(f'<style nonce="{nonce}">'.encode(), body)
        for path in (f"/api/files/review/{review_id}?path=doc.md&side=old", f"/api/files/review/{review_id}?path=nope.py&side=new", "/api/files/review/0123456789abcdef?path=app.py&side=new",
                     f"/api/files/ask/{review_id}?path=app.py&side=new", f"/api/files/review/{review_id}/frame?path=app.py&side=new", f"/api/files/review/{review_id}?path=app.py&side=both"):
            with self.subTest(path=path):
                self.assertIn(self.get(path)[0], (400, 404))

    def test_the_whole_files_are_deleted_with_the_sealed_patches_once_the_item_is_decided_or_expired(self):
        diff = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": f"@@ -1 +1 @@\n-x = 1\n+{MASK}", "note": MASKED}]
        files = {"app.py": {"old": "x = 1", "new": MASK}}
        pages = self.state / "pages"
        review_id = self.review(diff, files)
        denied, waited = (self.create_ask({**ASK, "command": "git commit -m x", "timeout": timeout, "diff": diff, "files": files}) for timeout in (60, 0))
        for kind, item_id in (("review", review_id), ("ask", denied), ("ask", waited)):
            self.assertTrue((pages / f"{item_id}.{kind}-files.json").exists())
        self.assertEqual(self.call("POST", f"/reviews/{review_id}/reject", b"", self.guard(self.host))[0], 200)
        self.assertEqual(self.call("POST", f"/api/asks/{denied}/deny", b"", self.guard(self.host))[0], 200)
        self.assertEqual(self.ask_status(waited, "0"), "expired")
        for kind, item_id in (("review", review_id), ("ask", denied), ("ask", waited)):
            with self.subTest(kind=kind, item=item_id):
                self.assertFalse((pages / f"{item_id}.{kind}-files.json").exists())
                self.assertEqual(self.get(f"/api/files/{kind}/{item_id}?path=app.py&side=old")[0], 404)

    def test_a_decision_serves_its_documents_rendered_until_it_is_decided(self):
        documents = [{"path": "docs/requirements/206-x.md", "text": "# 206\n\n```mermaid\nflowchart TD\n    A --> B\n```\n"}]
        arguments = {"question": "Write 206?", "options": [{"label": "Write it", "description": "d"}], "agent": "Skills", "recommended": "Write it", "documents": documents}
        result = self.tool("decision_request", arguments)
        self.assertFalse(result["isError"], result)
        decision = result["structuredContent"]["id"]
        route = f"/api/files/decision/{decision}?path=docs%2Frequirements%2F206-x.md&side=new"
        status, _, body = self.get(route)
        self.assertEqual(status, 200, body)
        self.assertEqual((json.loads(body)["render"], json.loads(body)["mermaid"]), ("markdown", True))
        self.assertEqual(self.get(route.replace("side=new", "side=old"))[0], 404)
        for bad in ([{"path": "/etc/x.md", "text": ""}], [{"path": "../x.md", "text": ""}], [{"path": "x.py", "text": ""}], [{"path": "a.md", "text": 1}], [{"path": "a.md"}]):
            with self.subTest(bad=bad):
                self.assertTrue(self.tool("decision_request", {**arguments, "documents": bad})["isError"])
        self.assertFalse(self.tool("decision_request", {key: value for key, value in arguments.items() if key != "documents"})["isError"])
        self.httpd.hub.decisions.change(decision, {"status": "decided"})
        self.assertEqual(self.get(route)[0], 404)
        self.assertFalse((self.state / "pages" / f"{decision}.decision-files.json").exists())

    def expired_ask(self) -> str:
        diff = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": f"@@ -1 +1 @@\n-x = 1\n+{MASK}", "note": MASKED}]
        ask_id = self.create_ask({**ASK, "command": "git commit -m x", "timeout": 0, "diff": diff, "files": {"app.py": {"old": "x = 1", "new": MASK}}})
        self.assertTrue((self.state / "pages" / f"{ask_id}.ask-files.json").exists())
        return ask_id

    def test_an_expired_ask_serves_no_whole_file_and_its_files_are_deleted_on_the_read(self):
        ask_id = self.expired_ask()
        for path in (f"/api/files/ask/{ask_id}?path=app.py&side=old", f"/api/files/ask/{ask_id}/frame?path=app.py&side=old"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)
        self.assertFalse((self.state / "pages" / f"{ask_id}.ask-files.json").exists())

    def test_a_hub_start_sweeps_the_files_of_an_item_no_longer_pending(self):
        ask_id = self.expired_ask()
        server.open_hub(
            council=self.council, pages=self.pages, public_port=self.port, state=self.state, host_state=HOST_STATE, transcripts=self.projects, scripts=self.scripts, templates=HUB / "templates",
            places=server.Places(tree_file=self.tree_file, timers=self.timers, vendor=HUB / "vendor", cleanup=self.cleanup, offices=self.offices, kept=self.kept),
            model=server.Model(url="", model="", key=""), engines=self.engines, approvers=self.approvers, redirects=self.redirects(), live_ttl=self.live_ttl(),
        )
        self.assertFalse((self.state / "pages" / f"{ask_id}.ask-files.json").exists())

    def test_negative_control_a_pending_ask_still_serves_its_whole_file(self):
        diff = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": "@@ -1 +1 @@\n-x = 1\n+x = 2", "note": ""}]
        ask_id = self.create_ask({**ASK, "command": "git commit -m x", "timeout": 60, "diff": diff, "files": {"app.py": {"old": "x = 1", "new": "x = 2"}}})
        self.assertEqual(self.get(f"/api/files/ask/{ask_id}?path=app.py&side=old")[0], 200)

    def test_a_review_naming_part_digests_its_shipped_parts_do_not_have_is_refused(self):
        diff = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": "@@ -1 +1 @@\n-x = 1\n+x = 2", "note": ""}]
        files = {"app.py": {"old": "x = 1", "new": "x = 2"}}
        salt = "ab" * 32
        base = {**self.arguments("feat: parts", "", self.page("parts.html", PAGE)), "agent": "Skills", "salt": salt}
        refused = (
            {"diff": diff, "files": files, "files_sha256": signing.part_digest({"app.py": {"old": "x = 1", "new": "x = 3"}}, salt)},
            {"files_sha256": signing.part_digest(files, salt)},
            {"diff": diff, "salt": "AB" * 32},
            {"diff": diff, "rules_sha256": "AB" * 32},
            {"diff": diff, "parent": "HEAD"},
        )
        for extra in refused:
            with self.subTest(extra=sorted(extra)):
                self.assertTrue(self.tool("review_request", {**base, **extra})["isError"])
        parent = "12" * 20
        honest = self.tool("review_request", {**base, "diff": diff, "files": files, "files_sha256": signing.part_digest(files, salt), "rules_sha256": "cd" * 32, "message": "feat: parts", "parent": parent})
        self.assertFalse(honest["isError"], honest)
        record = self.httpd.hub.reviews.get(honest["structuredContent"]["id"])
        self.assertEqual(record["diff_sha256"], signing.review_digest(diff, {}, files, salt, "cd" * 32, "feat: parts", parent, "", ""))
        self.assertNotEqual(record["diff_sha256"], signing.review_digest(diff, {}, files, salt, "", "feat: parts", parent, "", ""))
        self.assertNotEqual(record["diff_sha256"], signing.review_digest(diff, {}, files, salt, "cd" * 32, "feat: other", parent, "", ""))
        self.assertNotEqual(record["diff_sha256"], signing.review_digest(diff, {}, files, salt, "cd" * 32, "feat: parts", "", "", ""))

    def test_a_resolution_view_binds_into_the_review_digest_and_takes_only_a_shipped_merge_of_two_parents(self):
        diff = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 5, "patch": "@@ -1,5 +1 @@\n-<<<<<<< a\n-x = 1\n-=======\n-x = 2\n->>>>>>> b\n+x = 3", "note": ""}]
        salt, merge = "ab" * 32, f"{'12' * 20} {'34' * 20}"
        base = {**self.arguments("Merge b", "", self.page("merge.html", PAGE)), "agent": "Skills", "salt": salt, "rules_sha256": "cd" * 32, "message": "Merge b"}
        for extra in ({"diff": diff, "parent": "12" * 20, "view": signing.RESOLUTION}, {"parent": merge, "view": signing.RESOLUTION}, {"diff": diff, "parent": merge, "view": "full"}):
            with self.subTest(extra=sorted(extra)):
                self.assertTrue(self.tool("review_request", {**base, **extra})["isError"])
        shown = self.tool("review_request", {**base, "diff": diff, "parent": merge, "view": signing.RESOLUTION})
        self.assertFalse(shown["isError"], shown)
        record = self.httpd.hub.reviews.get(shown["structuredContent"]["id"])
        self.assertEqual((record["view"], record["diff_sha256"]), (signing.RESOLUTION, signing.review_digest(diff, {}, {}, salt, "cd" * 32, "Merge b", merge, signing.RESOLUTION, "")))
        self.assertNotEqual(record["diff_sha256"], signing.review_digest(diff, {}, {}, salt, "cd" * 32, "Merge b", merge, "", ""))
        self.assertTrue(diffs.bound(diff, record))
        self.assertFalse(diffs.bound(diff, {**record, "view": ""}))
        self.assertEqual(json.loads(self.get(f"/api/reviews/{record['id']}")[2])["view"], signing.RESOLUTION)
        self.assertNotIn("upstream", record)
        upstream = f"https://github.com/example-owner/example-repo {'56' * 20}"
        resolution = {"diff": diff, "parent": merge, "view": signing.RESOLUTION}
        for extra in ({"diff": diff, "parent": merge, "upstream": upstream}, {**resolution, "upstream": f"https://example.com/owner/repo {'56' * 20}"}, {**resolution, "upstream": "https://github.com/owner/repo"}, {**resolution, "upstream": ["https://github.com/owner/repo", "56" * 20]}):
            with self.subTest(upstream=extra["upstream"]):
                self.assertTrue(self.tool("review_request", {**base, **extra})["isError"])
        counted = self.tool("review_request", {**base, **resolution, "upstream": upstream})
        self.assertFalse(counted["isError"], counted)
        record = self.httpd.hub.reviews.get(counted["structuredContent"]["id"])
        self.assertEqual((record["upstream"], record["diff_sha256"]), (upstream, signing.review_digest(diff, {}, {}, salt, "cd" * 32, "Merge b", merge, signing.RESOLUTION, upstream)))
        self.assertTrue(diffs.bound(diff, record))
        self.assertFalse(diffs.bound(diff, {**record, "upstream": ""}))
        self.assertEqual(json.loads(self.get(f"/api/reviews/{record['id']}")[2])["upstream"], upstream)

    def test_negative_control_a_review_shipping_a_withheld_file_whole_is_refused(self):
        withheld = [{"path": "conf.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "", "note": WITHHELD}]
        arguments = {**self.arguments("feat: hide", "", self.page("hide.html", PAGE)), "agent": "Skills", "diff": withheld, "files": {"conf.py": {"old": "a", "new": "secret"}}}
        self.assertTrue(self.tool("review_request", arguments)["isError"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestFileModeModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", FILEMODE_PROBE, str(FILEMODE)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_diff_is_active_first_file_switches_and_old_swaps_the_side(self):
        self.assertEqual((self.data["start"], self.data["filed"], self.data["old"]), ({"mode": "diff", "side": "new"}, {"mode": "file", "side": "new"}, {"mode": "file", "side": "old"}))
        self.assertEqual(self.data["sides"], [["new", "old"], ["new"], ["old"]])
        self.assertEqual(self.data["added"], {"mode": "file", "side": "new"})

    def test_negative_control_a_withheld_or_binary_file_never_leaves_diff(self):
        self.assertEqual(self.data["fileable"], [True, False, False, True])
        self.assertEqual(self.data["withheld"], {"mode": "diff", "side": "new"})

    def test_the_sources_routes_and_frame_attributes(self):
        self.assertEqual(self.data["sources"], [{"kind": "review", "id": "0123456789abcdef"}, {"kind": "ask", "id": "1123456789abcdef"}, {"kind": "review", "id": "2123456789abcdef"}, None, None])
        self.assertEqual(self.data["route"], "/api/files/review/0123456789abcdef?path=docs%2Fa%20b.md&side=old")
        self.assertEqual(self.data["frame"], "/api/files/ask/0123456789abcdef/frame?path=p.html&side=new")
        self.assertEqual(self.data["attrs"]["sandbox"], "")
        self.assertNotIn("allow", json.dumps(self.data["attrs"]))
        self.assertEqual(self.data["mermaid"], [True, False, False, False])


if __name__ == "__main__":
    unittest.main()
