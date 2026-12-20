from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import diffmodes
from kvb_orchestrator.errors import ToolError

staged_diff = importlib.import_module("staged_diff")
hub_limits = importlib.import_module("hub_limits")
signing = importlib.import_module("signing")
MODULE = HUB / "templates" / "diffmodes.js"
PROBE = """
const M = require(process.argv[1]);
const file = (path, status, lines) => ({path, status, additions: lines, deletions: 0});
const risk = {commit: "risk", "commit-tree": "risk", review: "risk", ask: "risk", command: "risk", threshold: 400};
console.log(JSON.stringify({
  risk: [file(".github/workflows/ci.yml", "M", 3), file("docs/a.md", "M", 3), file("old.py", "D", 3), file(".claude/settings.json", "M", 1),
    file("scripts/hooks/pre.sh", "A", 1), file("config/settings.yaml", "M", 1), file(".env.local", "A", 1), file("roles/x/secrets.yml", "M", 1), file("src/app.py", "M", 1)]
    .map((one) => M.mode(risk, "commit", one)),
  files: M.mode({...risk, ask: "files"}, "ask", file(".github/workflows/ci.yml", "M", 3)),
  over: [M.mode({...risk, review: "open"}, "review", file("a.py", "M", 401)), M.mode({...risk, review: "open"}, "review", file("a.py", "M", 400)), M.mode({...risk, threshold: 10}, "commit", file(".github/workflows/x.yml", "M", 11))],
  unset: M.mode(undefined, "commit", file("a.py", "M", 1)),
  fresh: ["new", "risk", "open", "folded", "files"].map((own) => [file("a.py", "M", 1), file(".github/workflows/ci.yml", "M", 1), file("a.py", "M", 401)]
    .flatMap((one) => [false, true].map((seen) => M.fold({...risk, commit: own}, "commit", one, seen)))),
  kinds: [{kind: "commit"}, {kind: "commit", merge: {kind: "commit-tree"}}, {kind: "ask"}, {kind: "command"}, {kind: "review"}, {kind: "decision"}].map(M.kindOf),
  binary: JSON.parse(process.argv[2]).map((note) => M.risky({path: "logo.png", status: "B", note})),
  moved: [".github/workflows/ci.yml", "docs/a.md"].map((from) => M.risky({path: "docs/b.yml", from, status: "R", note: ""})),
}));
"""
BINARY_NOTES = json.dumps([staged_diff.binary_note(10, "a" * 64, status) for status in ("A", "D", "M")])


PAGE_DIFF = HUB / "templates" / "page-diff.js"
UNSHOWN = HUB / "templates" / "unshown.js"
SCROLL = r"""
const source = require("fs").readFileSync(process.argv[1], "utf8");
const stub = new Proxy(function () {}, {get: (target, key) => (key === Symbol.toPrimitive ? () => "" : key === Symbol.iterator ? [][Symbol.iterator].bind([]) : stub), apply: () => stub, construct: () => stub});
const scope = new Proxy({}, {has: (target, key) => typeof key === "string" && !(key in globalThis), get: (target, key) => (key === Symbol.unscopables ? undefined : stub)});
const {openOnScroll} = new Function("scope", `with (scope) {\n${source}\nreturn {openOnScroll};\n}`)(scope);
const file = (open, folded, bottom) => ({open, attrs: folded ? {"data-fold": "mode"} : {}, hasAttribute(key) { return key in this.attrs; }, getBoundingClientRect: () => ({bottom})});
const run = (files) => {
  openOnScroll({querySelectorAll: () => files, getBoundingClientRect: () => ({bottom: 900})}, ".match-file");
  return files.map((one) => one.open);
};
console.log(JSON.stringify({
  folded: run([file(true, false, 100), file(false, true, 200), file(false, false, 300)]),
  plain: run([file(true, false, 100), file(false, false, 200)]),
  below: run([file(true, false, 1200), file(false, false, 1300)]),
}));
"""


def probed(source: str) -> dict:
    module = Path(tempfile.mkdtemp()) / "diffmodes.js"
    module.write_text(source, encoding="utf-8")
    return json.loads(subprocess.run(["node", "-e", PROBE, str(module), BINARY_NOTES], capture_output=True, text=True, check=True).stdout)


def scrolled(source: str) -> dict:
    module = Path(tempfile.mkdtemp()) / "page-diff.js"
    module.write_text(UNSHOWN.read_text(encoding="utf-8") + source, encoding="utf-8")
    return json.loads(subprocess.run(["node", "-e", SCROLL, str(module)], capture_output=True, text=True, check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestModeResolution(unittest.TestCase):
    def test_risk_first_opens_workflows_hooks_settings_secrets_and_deletions_and_folds_the_rest(self):
        self.assertEqual(probed(MODULE.read_text(encoding="utf-8"))["risk"], ["open", "folded", "open", "open", "open", "open", "open", "open", "folded"])

    def test_negative_control_without_the_workflow_rule_a_workflow_folds(self):
        mutated = MODULE.read_text(encoding="utf-8").replace("/^\\.github\\/workflows\\//,", "")
        self.assertEqual(probed(mutated)["risk"][0], "folded")

    def test_files_wins_over_risk_and_the_threshold_folds_whatever_the_mode(self):
        found = probed(MODULE.read_text(encoding="utf-8"))
        self.assertEqual((found["files"], found["over"], found["unset"]), ("files", ["folded", "open", "folded"], "open"))

    def test_new_opens_unseen_files_folds_seen_ones_keeps_risky_ones_open_and_names_each_fold_reason(self):
        opened, seen, size, mode, files = {"mode": "open", "reason": ""}, {"mode": "folded", "reason": "seen"}, {"mode": "folded", "reason": "size"}, {"mode": "folded", "reason": "mode"}, {"mode": "files", "reason": "files"}
        self.assertEqual(probed(MODULE.read_text(encoding="utf-8"))["fresh"], [
            [opened, seen, opened, opened, size, size],
            [mode, seen, opened, opened, size, size],
            [opened, opened, opened, opened, size, size],
            [mode, seen, mode, mode, size, size],
            [files, files, files, files, files, files],
        ])

    def test_negative_control_without_the_risky_check_a_seen_workflow_folds(self):
        mutated = MODULE.read_text(encoding="utf-8").replace("    if (risky(file)) {", "    if (false) {")
        self.assertEqual(probed(mutated)["fresh"][0][3], {"mode": "folded", "reason": "seen"})

    def test_a_binary_deletion_is_risky_and_a_binary_addition_or_change_is_not(self):
        self.assertEqual(probed(MODULE.read_text(encoding="utf-8"))["binary"], [False, True, False])

    def test_negative_control_without_the_binary_deletion_check_a_deleted_binary_is_not_risky(self):
        source = MODULE.read_text(encoding="utf-8")
        mutated = source.replace(' || (file.status === "B" && BINARY_DELETION.test(String(file.note || "")))', "", 1)
        self.assertNotEqual(mutated, source)
        self.assertEqual(probed(mutated)["binary"], [False, False, False])

    def test_a_file_moved_away_from_a_risky_path_is_risky(self):
        source = MODULE.read_text(encoding="utf-8")
        mutated = source.replace("[file.path, file.from]", "[file.path]", 1)
        self.assertNotEqual(mutated, source)
        self.assertEqual((probed(source)["moved"], probed(mutated)["moved"]), ([True, False], [False, False]))

    def test_each_card_maps_to_its_kind_and_an_unknown_one_to_review(self):
        self.assertEqual(probed(MODULE.read_text(encoding="utf-8"))["kinds"], ["commit", "commit-tree", "ask", "command", "review", "review"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestScrollKeepsTheFold(unittest.TestCase):
    def test_a_file_its_mode_folds_stays_closed_and_ends_the_run_a_plain_one_opens_once_the_one_before_ends_in_view(self):
        found = scrolled(PAGE_DIFF.read_text(encoding="utf-8"))
        self.assertEqual((found["folded"], found["plain"], found["below"]), ([True, False, False], [True, True], [True, False]))

    def test_negative_control_without_the_fold_check_scrolling_opens_the_folded_file(self):
        source = PAGE_DIFF.read_text(encoding="utf-8")
        mutated = source.replace('!next.hasAttribute("data-fold") && ', "")
        self.assertNotEqual(mutated, source)
        self.assertEqual(scrolled(mutated)["folded"], [True, True, False])


class TestSetting(unittest.TestCase):
    def test_the_defaults_are_new_for_every_kind_and_400_lines_and_a_saved_override_still_holds(self):
        self.assertEqual(diffmodes.DEFAULTS, {"commit": "new", "commit-tree": "new", "review": "new", "ask": "new", "command": "new", "threshold": 400, "never": list(hub_limits.NEVER_DIFF)})
        self.assertEqual(diffmodes.diffs_setting(dict(diffmodes.DEFAULTS)), diffmodes.DEFAULTS)
        saved = {**dict.fromkeys(diffmodes.KINDS, "risk"), "commit": "files", "threshold": 120, "never": ["*.glb"]}
        self.assertEqual(diffmodes.diffs_setting(saved), saved)

    def test_a_setting_saved_before_the_never_diff_list_takes_the_default_list(self):
        saved = {**dict.fromkeys(diffmodes.KINDS, "risk"), "threshold": 120}
        self.assertEqual(diffmodes.diffs_setting(saved), {**saved, "never": list(hub_limits.NEVER_DIFF)})

    def test_the_default_never_diff_list_holds_binary_kinds_only(self):
        kinds = {glob.removeprefix("*.") for glob in hub_limits.NEVER_DIFF}
        self.assertTrue({*hub_limits.OPAQUE, "glb"} <= kinds)
        self.assertFalse(kinds & {"lock", "json", "toml", "yml", "yaml", "py", "js", "sh", "txt", "md", "zip", "tar", "gz", "jar", "whl", "wasm", "gltf", "svg"})
        self.assertTrue(all(glob.startswith("*.") and glob.count("*") == 1 for glob in hub_limits.NEVER_DIFF))

    def test_an_unknown_kind_mode_threshold_or_never_list_is_refused(self):
        for raw in ({**diffmodes.DEFAULTS, "merge": "open"}, {**diffmodes.DEFAULTS, "ask": "hidden"}, {**diffmodes.DEFAULTS, "threshold": 0},
                    {**diffmodes.DEFAULTS, "threshold": True}, {**diffmodes.DEFAULTS, "threshold": 4.5}, [], {"commit": "open"},
                    {**diffmodes.DEFAULTS, "never": "*.glb"}, {**diffmodes.DEFAULTS, "never": ["*.glb", "*.glb"]}, {**diffmodes.DEFAULTS, "never": [""]},
                    {**diffmodes.DEFAULTS, "never": ["a\nb"]}, {**diffmodes.DEFAULTS, "never": [3]}, {**diffmodes.DEFAULTS, "never": [f"*.{n}" for n in range(201)]}):
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                diffmodes.diffs_setting(raw)


class TestHubDiffs(HubCase):
    def save(self, diffs: object) -> int:
        current = self.snapshot()["settings"]
        return self.post_json("/api/settings", {**current, "diffs": diffs, "proof": None}, self.guard(self.host))[0]

    def test_a_saved_mode_holds_in_the_next_snapshot_and_an_unknown_mode_is_a_400(self):
        self.assertEqual(self.snapshot()["settings"]["diffs"], diffmodes.DEFAULTS)
        self.assertEqual(self.save({**diffmodes.DEFAULTS, "commit": "files", "threshold": 120}), 200)
        self.assertEqual(self.snapshot()["settings"]["diffs"], {**diffmodes.DEFAULTS, "commit": "files", "threshold": 120})
        self.assertEqual(self.save({**diffmodes.DEFAULTS, "commit": "hidden"}), 400)
        self.assertEqual(self.snapshot()["settings"]["diffs"]["commit"], "files")

    def never_proof(self, never: list[str]) -> dict:
        """Args:
            never: the never-diff list the passkey signs a save of.

        Returns:
            The pinned passkey's proof over the items /api/settings/sign
            asks for that save, exactly signing.never_item(never).
        """
        payload = {**self.snapshot()["settings"], "diffs": {**diffmodes.DEFAULTS, "never": never}}
        status, _, body = self.post_json("/api/settings/sign", payload, self.guard(self.host))
        self.assertEqual(status, 200, body)
        request = json.loads(body)["payload"]
        self.assertEqual(request["items"], [signing.item_hash(signing.never_item(never))])
        return self.signer.proof(request, self.origin)

    def save_signed(self, never: list[str], proof: dict | None) -> tuple[int, bytes]:
        current = self.snapshot()["settings"]
        status, _, body = self.post_json("/api/settings", {**current, "diffs": {**diffmodes.DEFAULTS, "never": never}, "proof": proof}, self.guard(self.host))
        return status, body

    def test_the_never_diff_list_starts_at_its_defaults_and_a_change_needs_the_passkey_over_exactly_the_new_list(self):
        mirrored = self.council / hub_limits.NEVER_FILE
        defaults = list(hub_limits.NEVER_DIFF)
        self.assertEqual((self.snapshot()["settings"]["diffs"]["never"], json.loads(mirrored.read_text(encoding="utf-8"))), (defaults, defaults))
        edited = ["*.glb", "assets/models/*"]
        self.assertEqual(self.save_signed(edited, None), (400, b"not signed: no signature\n"))
        self.signer = self.pin()
        status, _ = self.save_signed(edited, self.never_proof(["*.glb"]))
        self.assertEqual(status, 400)
        self.assertEqual((self.snapshot()["settings"]["diffs"]["never"], json.loads(mirrored.read_text(encoding="utf-8"))), (defaults, defaults))
        status, body = self.save_signed(edited, self.never_proof(edited))
        self.assertEqual(status, 200, body)
        self.assertEqual((self.snapshot()["settings"]["diffs"]["never"], json.loads(mirrored.read_text(encoding="utf-8"))), (edited, edited))
        with mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.council)}):
            self.assertEqual(staged_diff.never_globs(), tuple(edited))
        self.assertEqual(self.save({**diffmodes.DEFAULTS, "never": edited, "commit": "files"}), 200)
        self.assertEqual(self.save({**diffmodes.DEFAULTS, "never": ["*.glb", "*.glb"]}), 400)
        self.assertEqual(json.loads(mirrored.read_text(encoding="utf-8")), edited)


if __name__ == "__main__":
    unittest.main()
