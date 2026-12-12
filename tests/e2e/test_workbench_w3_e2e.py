from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import REPO_ROOT, iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "workbench-w3-shots")))
GATES_SPEC = importlib.util.spec_from_file_location("kvb_gates_for_e2e", REPO_ROOT / "skills" / "kvb-check-gate" / "scripts" / "gates.py")
gates = importlib.util.module_from_spec(GATES_SPEC)
GATES_SPEC.loader.exec_module(gates)
KEPT_TIP = "0c9d8e7f6a5b4c3d2e1f0a9b8c7d6e5f4a3b2c1d"
DONE_CHIPS = ["commit: test (inherited from main)", "merge: none (no rule)", "push: none (no rule)", "pr: e2e (own rule)"]
DONE_MARKS = [[action, level, inherited, words, inherited, True] for (action, level, inherited), words in zip([("commit", "test", True), ("merge", "none", True), ("push", "none", True), ("pr", "e2e", False)], DONE_CHIPS, strict=True)]
EXPLAINED = ["Gate actions", "Gate levels", "Where a level comes from", "Branch marks"]
CHIP_STATE = """
  const chipState = (button) => [button.dataset.action, button.dataset.level, button.classList.contains("inherited"), button.getAttribute("aria-label"), getComputedStyle(button).borderTopStyle === "dashed", text(button) === button.getAttribute("aria-label") && button.title.split("\\n")[0] === text(button)];
"""
CLEAN_ALL = """(async () => {@HELPERS@@UNLABELLED@
  const every = await until(() => document.querySelector('#page-tools button[aria-label="Delete all merged"]'), 8000);
  await until(() => document.querySelector("#main .branch-row"), 8000);
  const token =all("#page-tools .delete-all span.state").map(name);
  const store = document.querySelector('#page-tools button[aria-label="Store token"]');
  const before = every ? [every.disabled, every.title] : null;
  every.click();
  const sheet = await until(() => document.querySelector("#sheet:not([hidden]) tr.dry-run") && document.getElementById("sheet"), 8000);
  if (!sheet) {
    return {error: "no dry run", before, sheet: text(document.getElementById("sheet")).slice(0, 300)};
  }
  const rows = all("tr.dry-run", sheet).map((row) => [text(row.querySelector(".dry-branch code")), row.dataset.token || (row.dataset.held ? "held" : null), row.dataset.tone]);
  const note = all("p.muted", sheet).find((node) => text(node).startsWith("Dry run of pkgmgr branch cleanup")) || null;
  const labels = {sheet: unlabelled(sheet), note: note ? [note.tagName.toLowerCase(), note.className, text(note).startsWith("Dry run of pkgmgr branch cleanup")] : null};
  const confirm = all("#sheet button").find((button) => name(button) === "Delete");
  confirm.click();
  const outcome = await until(() => sheet.querySelector("[data-cleanup]") || all("#sheet p.muted").find((node) => text(node).startsWith("Not signed")), 15000);
  const tokenClick = store ? (store.click(), await until(() => all("#toasts .toast").map(text).find((line) => line.startsWith("Token")), 8000)) : null;
  return {before, token, store: store ? [store.title, store.getAttribute("aria-label")] : null, rows, outcome: outcome ? (outcome.dataset.cleanup ? "queued" : "unsigned") : null, tokenClick, labels,
    wide: document.documentElement.scrollWidth > document.documentElement.clientWidth};
})()"""
OPEN_REPO = """
  const repo = await until(() => all("#main details.repo").find((details) => details.querySelector(".branch-row")), 8000);
  if (repo && !repo.open) {
    repo.querySelector("summary").click();
    await until(() => all("#main details.repo").some((details) => details.open && details.querySelector(".branch-row")), 4000);
  }
"""
TREE = """(async () => {@HELPERS@@UNLABELLED@@CHIPS@@OPEN_REPO@
  if (!repo) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const marks = (branch) => {
    const row = all("#main .branch-row").find((entry) => text(entry.querySelector(".branch-name strong")) === branch);
    return row ? all(".gate-mark", row).map(chipState) : null;
  };
  const inside = all("#main .gate-mark").every((chip) => chip.getBoundingClientRect().right <= document.documentElement.clientWidth + 1);
  return {graph: Boolean(document.querySelector("#main svg.ancestry")), done: marks("feature/done"), main: marks("main"), inside, unlabelled: unlabelled(document.getElementById("main")), wide: document.documentElement.scrollWidth > document.documentElement.clientWidth};
})()"""
STAGE = """(async () => {@HELPERS@@OPEN_REPO@
  const row = all("#main .branch-row").find((entry) => text(entry.querySelector(".branch-name strong")) === "feature");
  const commit = () => row.isConnected ? row.querySelector('.gate-mark[data-action="commit"]') : all("#main .branch-row").find((entry) => text(entry.querySelector(".branch-name strong")) === "feature").querySelector('.gate-mark[data-action="commit"]');
  commit().click();
  await sleep(100);
  commit().click();
  const staged = await until(() => document.querySelector('#main .gate-mark.pending[data-action="commit"][data-level="quick"]'), 4000);
  const apply = await until(() => document.querySelector('#page-tools button[aria-label="Apply"]'), 4000);
  const count = apply ? text(apply.parentElement.querySelector(".count")) : null;
  apply.click();
  const toast = await until(() => all("#toasts .toast").map(text).find((line) => line.startsWith("Gates") || line.startsWith("Not signed") || line.includes("passkey")), 15000);
  return {staged: Boolean(staged), title: staged ? staged.title : null, count, apply: apply ? [apply.title, apply.getAttribute("aria-label")] : null, toast,
    left: all("#main .gate-mark.pending").length};
})()"""
TOKENLESS = """(async () => {@HELPERS@
  const every = await until(() => document.querySelector('#page-tools button[aria-label="Delete all merged"]'), 8000);
  await until(() => document.querySelector("#main .branch-row"), 8000);
  const store = document.querySelector('#page-tools button[aria-label="Store token"]');
  const rows = all("#main .branch-row").map((row) => [text(row.querySelector(".branch-name strong")), Boolean(row.querySelector('span.state[aria-label="token needed"]')), Boolean(row.querySelector('button[aria-label="Delete"]'))]);
  return {every: [every.disabled, every.title], token: all("#page-tools .delete-all span.state").map(name), store: store ? store.getAttribute("aria-label") : null, rows};
})()"""
AGENTS = """(async () => {@HELPERS@@UNLABELLED@
  const svg = await until(() => document.querySelector('#main svg.ancestry[aria-label="Ancestry: operator, chair, sessions, subagents"]'), 8000);
  if (!svg) {
    return {error: "no agent ancestry"};
  }
  await until(() => svg.querySelector('g.ancestry-node[data-kind="twig"]') || document.querySelector('#main svg.ancestry g[data-kind="twig"]'), 8000);
  const fresh = document.querySelector("#main svg.ancestry");
  const nodes = all("g.ancestry-node", fresh).map((node) => [node.dataset.kind, Number(node.dataset.generation), node.getBoundingClientRect().top]);
  return {nodes, edges: all("path.ancestry-edge", fresh).length, list: all("#main .spawn-tree li").length, unlabelled: unlabelled(document.getElementById("main")), wide: document.documentElement.scrollWidth > document.documentElement.clientWidth};
})()"""
POPUP_GATES = """(async () => {@HELPERS@@UNLABELLED@@CHIPS@
  const id = `branch:${@REPO@}\\u0000feature/done`;
  const dialog = document.getElementById("popup");
  const marks = (group) => all(".gate-mark", group).map(chipState);
  const shut = async () => {
    (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
    await until(() => !dialog.open, 4000);
  };
  const read = async (view) => {
    const group = await until(() => dialog.open && dialog.querySelector(".popup-box .gates"), 6000);
    const found = group ? {view, title: text(dialog.querySelector(".popup-box .panel-title")), group: group.getAttribute("aria-label"), marks: marks(group), unlabelled: unlabelled(group)} : {view, error: "no gate marks in the popup", open: dialog.open};
    await shut();
    return found;
  };
  const shown = [];
  for (const view of ["orbit", "chord", "swimlane"]) {
    location.hash = `#artifacts/${view}`;
    await screenShown(8000);
    const picker = await until(() => document.querySelector('#main select[aria-label="Repository"]'), 8000);
    if (picker && picker.value !== @REPO@) {
      picker.value = @REPO@;
      picker.dispatchEvent(new Event("change", {bubbles: true}));
    }
    const target = await until(() => all("#main svg [data-pick]").find((node) => node.dataset.pick === id), 8000);
    if (!target) {
      shown.push({view, error: text(document.getElementById("main"))});
      continue;
    }
    target.dispatchEvent(new MouseEvent("click", {bubbles: true, cancelable: true}));
    shown.push(await read(view));
  }
  if (@THREE@) {
    location.hash = "#artifacts/3d";
    await screenShown(8000);
    const field = await until(() => document.querySelector(':is(#main, #page-tools) input[aria-label="Find a node"]'), 8000);
    await until(() => document.querySelector("#main .graph3d canvas") && !text(document.querySelector("#main .space-note")).startsWith("Loading"), 8000);
    if (field) {
      field.value = "feature/done";
      field.dispatchEvent(new Event("input", {bubbles: true}));
    }
    const chip = await until(() => all(":is(#main, #page-tools) .hits .chip").find((node) => node.dataset.hit === id), 4000);
    if (chip) {
      chip.click();
      shown.push(await read("3d"));
    } else {
      shown.push({view: "3d", error: "no hit chip", field: Boolean(field), hits: all(".hits .chip").map((node) => node.dataset.hit)});
    }
  }
  return {shown, wide: document.documentElement.scrollWidth > document.documentElement.clientWidth};
})()"""
POPUP_EXPLAIN = """(async () => {@HELPERS@
  const id = `branch:${@REPO@}\\u0000feature/done`;
  const dialog = document.getElementById("popup");
  await screenShown(8000);
  const picker = await until(() => document.querySelector('#main select[aria-label="Repository"]'), 8000);
  if (picker && picker.value !== @REPO@) {
    picker.value = @REPO@;
    picker.dispatchEvent(new Event("change", {bubbles: true}));
  }
  const target = await until(() => all("#main svg [data-pick]").find((node) => node.dataset.pick === id), 8000);
  if (!target) {
    return {error: text(document.getElementById("main"))};
  }
  target.dispatchEvent(new MouseEvent("click", {bubbles: true, cancelable: true}));
  const group = await until(() => dialog.open && dialog.querySelector(".popup-box .gates"), 6000);
  const explain = group ? dialog.querySelector(".popup-box details.gate-explain") : null;
  if (!explain) {
    return {error: "no gate chips or Explain in the popup", open: dialog.open};
  }
  explain.querySelector("summary").click();
  await until(() => explain.open, 2000);
  const box = dialog.querySelector(".popup-box");
  const frame = box.getBoundingClientRect();
  const inside = (node) => {
    const rect = node.getBoundingClientRect();
    return rect.left >= frame.left - 1 && rect.right <= frame.right + 1 && rect.right <= document.documentElement.clientWidth + 1;
  };
  const chips = all(".gate-mark", group);
  const commit = group.querySelector('.gate-mark[data-action="commit"]');
  commit.focus();
  return {
    chips: chips.map((chip) => [text(chip), chip.getAttribute("aria-label"), chip.title.split("\\n")[0], chip.tabIndex]),
    inside: [...chips, explain].map(inside),
    scrolls: [box, dialog.querySelector(".popup-body")].some((node) => node.scrollWidth > node.clientWidth + 1),
    summary: [text(explain.querySelector("summary")), explain.open],
    headings: all("h4", explain).map(text), terms: all("dt", explain).length,
    focused: document.activeElement === commit,
    wide: document.documentElement.scrollWidth > document.documentElement.clientWidth,
  };
})()"""
KEYBOARD = """(async () => {@HELPERS@
  const dialog = document.getElementById("popup");
  const staged = await until(() => dialog.querySelector('.popup-box .gate-mark.pending[data-action="commit"]'), 4000);
  const apply = document.querySelector('#page-tools button[aria-label="Apply"]');
  return {open: dialog.open, staged: staged ? [text(staged), staged.getAttribute("aria-label"), staged.dataset.level] : null, focused: Boolean(staged) && document.activeElement === staged, apply: apply ? apply.title : null};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@UNLABELLED@", base.UNLABELLED).replace("@CHIPS@", CHIP_STATE).replace("@OPEN_REPO@", OPEN_REPO)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestWorkbenchArtifacts(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    subagents = base.OrchestratorE2ECase.subagents

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        root = self.write_tree()
        data = json.loads(self.tree_file.read_text(encoding="utf-8"))
        next(item for item in data["repos"][0]["items"] if item["branch"] == "feature/kept")["skip"] = None
        self.tree_file.write_text(json.dumps(data), encoding="utf-8")
        self.repo = f"{root}/repos/github.com/me/demo"
        db = gates.opened(self.kept / "gates.db", True, self.kept)
        db.executemany("INSERT INTO rules VALUES (?, ?, ?, ?, ?)", [(self.repo, "main", "commit", "test", 0.0), (self.repo, "feature/done", "pr", "e2e", 0.0)])
        db.executemany("INSERT INTO parents VALUES (?, ?, ?, ?)", [(self.repo, "feature", "main", "recorded"), (self.repo, "feature/done", "feature", "derived"), (self.repo, "feature/done", "feature/kept", "operator"), (self.repo, "feature/kept", "main", "derived")])
        db.commit()
        db.close()
        self.claim("s1", "Skills session")
        self.write_council({
            "work/s2/claim.json": {"office": "work/s2", "session": "s2", "runtime": "claude", "name": "Stage", "since": iso(now - 7200), "beat": now - 60, "work": "x"},
            "chair/claim.json": {"office": "chair", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 7200), "beat": now, "work": "allocate"},
        })
        self.subagents(now)
        self.base = f"http://localhost:{self.port}/"

    def steps(self, browser: str) -> list[dict]:
        steps = []
        for width, height in base.WIDTHS:
            shot = str(OUT / f"{browser}-{width}")
            steps += [
                {"width": width, "height": height, "url": f"{self.base}?{width}#artifacts/tree", "wait": 1200, "probe": probe(TREE), "shot": f"{shot}-tree.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(STAGE), "shot": f"{shot}-staged.png"},
                {"width": width, "height": height, "url": f"{self.base}?{width}-clean#artifacts/tree", "wait": 1200, "probe": probe(CLEAN_ALL), "shot": f"{shot}-clean-all.png"},
                {"width": width, "height": height, "url": f"{self.base}?{width}#agents/tree", "wait": 1200, "probe": probe(AGENTS), "shot": f"{shot}-agents-ancestry.png"},
                {"width": width, "height": height, "url": f"{self.base}?{width}-popups#artifacts/orbit", "wait": 1200, "probe": probe(POPUP_GATES).replace("@REPO@", json.dumps(self.repo)).replace("@THREE@", "true" if width == 1366 else "false"), "shot": f"{shot}-popup-gates.png"},
                {"width": width, "height": height, "url": f"{self.base}?{width}-explain#artifacts/orbit", "wait": 1200, "probe": probe(POPUP_EXPLAIN).replace("@REPO@", json.dumps(self.repo)), "shot": f"{shot}-popup-explain.png"},
            ]
            if browser == "chromium":
                steps.append({"width": width, "height": height, "url": None, "wait": 0, "keys": ["Enter"], "probe": probe(KEYBOARD), "shot": f"{shot}-popup-keyboard.png"})
        return steps

    def check_chips(self, explained: dict, typed: dict | None, browser: str, width: int) -> None:
        with self.subTest(browser=browser, width=width, part="popup chips and Explain"):
            self.assertNotIn("error", explained, explained)
            self.assertEqual(explained["chips"], [[words, words, words, 0] for words in DONE_CHIPS])
            self.assertEqual(explained["inside"], [True] * 5, "a gate chip or the Explain list overflows the popup")
            self.assertEqual((explained["scrolls"], explained["wide"]), (False, False))
            self.assertEqual(explained["summary"], ["Explain", True])
            self.assertEqual((explained["headings"], explained["terms"]), (EXPLAINED, 25))
            self.assertTrue(explained["focused"])
        if typed is not None:
            with self.subTest(browser=browser, width=width, part="keyboard cycles a chip"):
                self.assertEqual(typed["staged"], ["commit: none (staged)", "commit: none (staged)", "none"], typed)
                self.assertEqual((typed["open"], typed["focused"], typed["apply"]), (True, True, "Apply 1 gate changes with one passkey signature"), typed)

    def check(self, data: dict, browser: str, signs: bool) -> None:
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            listed, staged, clean, agents, popups, explained = next(results), next(results), next(results), next(results), next(results), next(results)
            self.check_chips(explained, next(results) if browser == "chromium" else None, browser, width)
            with self.subTest(browser=browser, width=width, part="popup gate marks"):
                self.assertNotIn("error", popups, popups)
                views = ["orbit", "chord", "swimlane", *(["3d"] if width == 1366 else [])]
                self.assertEqual([found["view"] for found in popups["shown"]], views)
                for found in popups["shown"]:
                    self.assertNotIn("error", found, found)
                    self.assertEqual((found["title"], found["group"], found["unlabelled"]), ("feature/done", "Gates of feature/done", []), found)
                    self.assertEqual(found["marks"], DONE_MARKS, found)
                    self.assertEqual(found["marks"], listed["done"], "a popup shows other gate levels than the Tree row")
                self.assertFalse(popups["wide"])
            with self.subTest(browser=browser, width=width, part="unlabelled controls"):
                self.assertEqual((listed["unlabelled"], agents["unlabelled"]), ([], []))
                self.assertEqual(clean["labels"], {"sheet": [], "note": ["p", "muted", True]})
            with self.subTest(browser=browser, width=width):
                for found in (listed, agents):
                    self.assertNotIn("error", found, found)
                self.assertFalse(listed["graph"], "the Tree still draws the branch mini graph requirement 196 removed")
                self.assertEqual(listed["done"], DONE_MARKS)
                self.assertEqual(listed["main"][0], ["commit", "test", False, "commit: test (own rule)", False, True])
                self.assertTrue(listed["inside"], "a gate chip of the Tree overflows the viewport")
                self.assertEqual((staged["staged"], staged["count"]), (True, "1"), staged)
                self.assertEqual(staged["apply"], ["Apply 1 gate changes with one passkey signature", "Apply"])
                self.assertEqual(staged["left"], 0 if signs else 1, staged)
                self.assertEqual(clean["before"], [False, "Delete all merged: 1 branches after dry run and signature"])
                self.assertEqual(clean["token"], ["1 held by a worktree: use branch gc"])
                self.assertEqual(clean["store"], ["Store token: add the operator row that stores the GitHub token in the Secret Service", "Store token"])
                self.assertNotIn("error", clean, clean)
                self.assertEqual(sorted(row[:2] for row in clean["rows"]), [["feature/done", "held"], ["feature/kept", None]], clean)
                self.assertEqual(clean["outcome"], "queued" if signs else "unsigned")
                self.assertTrue(clean["tokenClick"].startswith("Token: operator row added"), clean)
                kinds = {}
                for kind, generation, _ in agents["nodes"]:
                    kinds.setdefault(kind, set()).add(generation)
                self.assertEqual((kinds["operator"], kinds["chair"]), ({0}, {1}))
                self.assertTrue(all(generation >= 2 for generation in kinds.get("session", set()) | kinds.get("subagent", set()) | kinds.get("twig", set())), agents)
                self.assertIn("twig", kinds)
                tops = {kind: min(top for k, _, top in agents["nodes"] if k == kind) for kind in kinds}
                self.assertLess(tops["operator"], tops["chair"])
                self.assertGreater(agents["list"], 0)
                self.assertFalse(any(found["wide"] for found in (listed, clean, agents)), (listed["wide"], clean["wide"], agents["wide"]))
        jobs = self.runner_jobs()
        gate_jobs = [job["argv"] for job in jobs if job.get("kind") == "gate"]
        expected = [["rule", "set", "--repo", self.repo, "--branch", "feature", "--action", "commit", "--level", "quick"]]
        self.assertEqual(sorted(gate_jobs), sorted(expected * len(base.WIDTHS)) if signs else [])
        spooled = [json.loads(path.read_text(encoding="utf-8")) for path in sorted((self.cleanup / "jobs").glob("*.json"))]
        self.assertEqual([[item["branch"] for item in job["items"]] for job in spooled], [["feature/kept"]] * len(base.WIDTHS) if signs else [])
        self.assertTrue(all(job["items"][0]["tip"] == KEPT_TIP for job in spooled))
        tokens = [args for script, args in self.scripts.calls if script.endswith("operator.py") and args[:2] == ["add", "pkgmgr-github-token"]]
        self.assertEqual(len(tokens), len(base.WIDTHS))

    def test_chromium_shows_gate_rows_and_agent_ancestry_stages_a_gate_and_signs_clean_all_merged_at_three_widths(self):
        data = self.drive(self.steps("chromium"), self.authenticator())
        (OUT / "chromium-artifacts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "chromium", True)

    def test_chromium_marks_every_forge_unavailable_branch_token_needed_and_offers_store_token_on_the_real_tokenless_tree(self):
        self.write_fixture("branch-tree-tokenless.json")
        data = json.loads(self.tree_file.read_text(encoding="utf-8"))
        data["repos"] = [repo for repo in data["repos"] if repo["forge"] != "none"]
        self.tree_file.write_text(json.dumps(data), encoding="utf-8")
        width, height = base.WIDTHS[0]
        found = self.drive([{"width": width, "height": height, "url": f"{self.base}?tokenless#artifacts/tree", "wait": 1200, "probe": probe(TOKENLESS), "shot": str(OUT / "chromium-tokenless.png")}], self.authenticator())
        self.assertEqual([error for error in found["errors"] if "/favicon.ico" not in error], [])
        shown = found["results"][0]
        self.assertEqual(shown["every"], [True, "Delete all merged blocked: no GitHub token in the Secret Service"])
        self.assertEqual((shown["token"], shown["store"]), (["2 token needed"], "Store token"))
        self.assertEqual(sorted(shown["rows"]), [["chore/ancestor-local", True, False], ["feature/open", False, False], ["fix/remote-merged", True, False], ["main", False, False]])

    def test_firefox_shows_ancestry_in_both_tabs_and_hands_nothing_over_unsigned_at_three_widths(self):
        data = self.drive(self.steps("firefox"), None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"))
        (OUT / "firefox-artifacts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "firefox", False)


if __name__ == "__main__":
    unittest.main()
