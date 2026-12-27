from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "orchestrator" / "templates"
PROBE = """
const R = require(process.argv[1]);
const L = require(process.argv[2]);
const repos = [
  {path: "/core", remote: "git@github.com:Infinito-Nexus/core.git"},
  {path: "/fork", remotes: {origin: "https://github.com/me/core", upstream: "ssh://git@github.com:22/infinito-nexus/core.git"}},
  {path: "/fork2", remotes: {origin: "https://github.com/other/core", upstream: "https://github.com/infinito-nexus/core/"}},
  {path: "/lone", remotes: {origin: "https://github.com/me/lone", upstream: "https://github.com/them/lone"}},
  {path: "/mirror", remotes: {origin: "https://github.com/me/same", upstream: "https://github.com/me/same.git"}},
  {path: "/bare"},
  {path: "/a", remotes: {origin: "https://x/a", upstream: "https://x/b"}},
  {path: "/b", remotes: {origin: "https://x/b", upstream: "https://x/a"}},
];
const merged = {state: "merged-clean", merged_by: "ancestor", upstream: "origin/x", ahead: 0, gone: false, worktrees: []};
console.log(JSON.stringify({
  rows: R.ordered(repos).map((row) => [row.repo.path, row.depth, row.fork && row.fork.parent]),
  combined: L.combined([merged, {...merged, ahead: 2}, {...merged, ahead: 1}]).map((light) => [light.key, light.tone, light.label]),
  empty: L.combined([]).map((light) => light.tone),
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestRepoLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "repolinks.js"), str(TEMPLATES / "branchlights.js")], capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_a_fork_follows_its_listed_upstream_one_level_deeper_whatever_the_url_form(self):
        self.assertEqual(self.found["rows"][:3], [["/core", 0, None], ["/fork", 1, "/core"], ["/fork2", 1, "/core"]])

    def test_an_unlisted_upstream_a_mirror_and_a_repo_without_remotes_stay_top_level(self):
        self.assertEqual(self.found["rows"][3:6], [["/lone", 0, ""], ["/mirror", 0, None], ["/bare", 0, None]])

    def test_a_fork_cycle_lists_each_repository_once(self):
        self.assertEqual(sorted(path for path, _, _ in self.found["rows"][6:]), ["/a", "/b"])

    def test_a_repo_light_is_the_worst_of_its_branches_and_counts_them(self):
        self.assertEqual(self.found["combined"][2], ["remote", "warn", "2 of 3 branches: 2 commits not pushed to origin/x"])
        self.assertEqual(self.found["empty"], ["neutral"] * 4)


if __name__ == "__main__":
    unittest.main()
