"""Exercise requirement 144 in the page: hidden owners and repositories leave every GitHub view and the Stream, the
funnel's owner list, and the owner: filter key."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from github_fake import MEMBERS, OWNERS, FakeGitHub, world
from github_support import sampler
from hub_support import HUB
from kvb_orchestrator import github

TEMPLATES = HUB / "templates"
NOW = 1_800_000_000
SHOWN = "!GitHubInbox.shownRepo(ref.repo)"
PROBE = r"""
const vm = require("vm");
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const context = {console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, encodeURIComponent, URLSearchParams, require: (name) => require(require("path").join(input.dir, name))};
vm.createContext(context);
vm.runInContext(input.sources.join("\n") + "\n" + input.hides + "\nglobalThis.mods = {GitHubInbox, TaskQuery, streamHides};", context);
const {GitHubInbox: G, TaskQuery: Q, streamHides} = context.mods;
const view = input.view;
const ctx = {me: "Operator", viewer: "kevinveenbirkenbach", now: input.now, stale: () => false, running: () => false};
const tasks = () => G.rowsOf(view).map((row) => row.task).sort();
const pick = (text) => G.rowsOf(view).filter((row) => Q.matches(Q.parse(text), row, ctx)).map((row) => row.task).sort();
const event = (repo) => ({kind: "github", id: `github:${repo}`, ref: {repo}});
const hidesEvent = (repo) => streamHides(event(repo), new Set(), new Set());
const out = {all: tasks(), owners: G.ownersOf(view), stats: G.stats(view, input.now).prs + G.stats(view, input.now).issues};
out.byOwner = pick("owner:acme");
out.notOwner = pick("-owner:acme");
out.glob = pick("owner:infinito-*");
out.ownerOnAgents = Q.matches(Q.parse("owner:acme"), {task: "work/a", kind: "task", worker: "Main", repo: "acme/widget", status: "running", ended: false, open_work: [], roles: {}}, ctx);
out.shownEvent = hidesEvent("acme/widget");
G.hide({owners: ["ACME"]});
out.hiddenOwner = {tasks: tasks(), stats: G.stats(view, input.now), owners: G.ownersOf(view), now: G.hiddenNow(), event: hidesEvent("acme/widget"), other: hidesEvent("guild/shared")};
G.hide({repos: ["guild/shared"]});
out.hiddenRepo = {tasks: tasks(), event: hidesEvent("guild/shared"), acme: hidesEvent("acme/widget")};
G.hide({});
out.shownAgain = tasks();
console.log(JSON.stringify(out));
"""


def served_view() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / github.GITHUB
        folder.mkdir()
        sources = Path(tmp) / "github-sources.json"
        sources.write_text(json.dumps({**sampler.github_sources.HOST_DEFAULTS, "owners": OWNERS, "open_prs": True}), encoding="utf-8")
        sampler.sample(folder, sources, FakeGitHub(world(), MEMBERS), NOW)
        return github.served(folder, "")


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: file name to (old, new), one replacement each, for the negative controls.

    Returns:
        What PROBE found over kanban.js, github.js, taskquery.js and streamHides() of page-stream.js.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    stream = read("page-stream.js")
    start = stream.index("  function streamHides(")
    hides = stream[start : stream.index("\n  }\n", start) + 4]
    payload = {"sources": [read(name) for name in ("kanban.js", "github.js", "taskquery.js")], "hides": hides, "view": served_view(), "now": NOW, "dir": str(TEMPLATES)}
    done = subprocess.run(["node", "-e", PROBE], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


ALL = ["acme/widget#5", "guild/shared#9", "infinito-nexus/core#200", "kevinveenbirkenbach/skills#55"]


class TestHiddenOwners(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_the_funnel_gets_every_owner_with_its_repositories_and_counts(self):
        self.assertEqual(self.data["all"], ALL)
        self.assertEqual([(row["owner"], row["count"], row["hidden"]) for row in self.data["owners"]], [("acme", 1, False), ("guild", 1, False), ("infinito-nexus", 1, False), ("kevinveenbirkenbach", 1, False)])
        self.assertEqual(self.data["owners"][0]["repos"], [{"repo": "acme/widget", "count": 1, "hidden": False}])

    def test_hiding_an_owner_removes_its_items_from_the_rows_the_counts_and_the_stream(self):
        hidden = self.data["hiddenOwner"]
        self.assertEqual(hidden["tasks"], ALL[1:])
        self.assertEqual(hidden["stats"]["prs"] + hidden["stats"]["issues"], self.data["stats"] - 1)
        self.assertEqual(hidden["now"], {"owners": ["acme"], "repos": []})
        self.assertEqual(hidden["owners"][0], {"owner": "acme", "count": 1, "hidden": True, "repos": [{"repo": "acme/widget", "count": 1, "hidden": True}]})
        self.assertEqual((self.data["shownEvent"], hidden["event"], hidden["other"]), (False, True, False))

    def test_hiding_a_repository_and_showing_all_again(self):
        self.assertEqual(self.data["hiddenRepo"], {"tasks": [ALL[0], *ALL[2:]], "event": True, "acme": False})
        self.assertEqual(self.data["shownAgain"], ALL)

    def test_owner_is_a_filter_key_of_github_rows(self):
        self.assertEqual(self.data["byOwner"], ["acme/widget#5"])
        self.assertEqual(self.data["notOwner"], ALL[1:])
        self.assertEqual(self.data["glob"], ["infinito-nexus/core#200"])
        self.assertFalse(self.data["ownerOnAgents"])

    def test_negative_control_rows_that_ignore_the_hidden_owners_keep_them(self):
        found = probed({"github.js": ('typeof item.url === "string" && shownRepo(item.repo)', 'typeof item.url === "string"')})
        self.assertEqual(found["hiddenOwner"]["tasks"], ALL)
        found = probed({"page-stream.js": (f' || (entry.kind === "github" && {SHOWN})', "")})
        self.assertFalse(found["hiddenOwner"]["event"])


if __name__ == "__main__":
    unittest.main()
