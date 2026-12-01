from __future__ import annotations

import ast
import json
import re
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from github_support import ALL_ON, Recorded, sampler, write_settings
from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import github, settings
from kvb_orchestrator.errors import ToolError

NOW = 1_800_000_000
PAST = 1_700_000_000
MIG = "https://mig.example"
TOKEN = re.compile(r"\b(?:GH_TOKEN|GITHUB_TOKEN|GH_ENTERPRISE_TOKEN|GITHUB_ENTERPRISE_TOKEN)\b")
NETWORK = {"socket", "ssl", "urllib", "http", "subprocess", "requests", "httpx"}
INFINITO = {
    "https://github.com/infinito-nexus/core/pull/101", "https://github.com/kevinveenbirkenbach/infinito-nexus-core/pull/7", "https://github.com/infinito-nexus/core/issues/200",
}


def sampled_file(kept: Path) -> dict:
    """Returns:
        The github.json the sampler writes into kept/github over the recorded
        answers with every source on.
    """
    folder = kept / github.GITHUB
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "settings.json"
        write_settings(config, ALL_ON)
        return sampler.sample(folder, config, Recorded(0, ""), NOW)


def token_findings(compose: str, dockerfile: str, env: str) -> list[str]:
    """Returns:
        What hands the hub container a GitHub token or the gh CLI: a token
        variable in the compose file, the Dockerfile or the .env template,
        gh among the final image's apt packages, a mount of gh's config, or
        the sampler copied into the image.
    """
    found = [f"token in {name}" for name, text in (("compose", compose), ("Dockerfile", dockerfile), (".env", env)) if TOKEN.search(text)]
    final = dockerfile[dockerfile.rindex("\nFROM ") :]
    installs = [line for line in final.splitlines() if "apt-get install" in line]
    found += ["gh in the image" for line in installs if re.search(r"(?<![\w.-])(?:gh|github-cli)(?![\w.-])", line)]
    found += ["gh config mounted" for _ in re.finditer(r"\.config/gh\b|/gh/hosts\.yml", compose)]
    found += ["sampler in the image" for line in final.splitlines() if line.startswith("COPY ") and re.search(r"client/github\.py\b", line)]
    return found


class TestHubGithubApi(HubCase):
    def test_the_hub_serves_the_sampled_file_through_its_api_with_no_network(self):
        written = sampled_file(self.kept)
        hosts = []
        real = socket.getaddrinfo

        def lookup(host, *args, **kwargs):
            hosts.append(host)
            return real(host, *args, **kwargs)

        with mock.patch.object(socket, "getaddrinfo", lookup), mock.patch("subprocess.run", side_effect=AssertionError("the hub ran a command")), mock.patch("subprocess.Popen", side_effect=AssertionError("the hub ran a command")):
            status, _, body = self.get("/api/github")
        self.assertEqual(status, 200, body)
        self.assertEqual(set(hosts), {"127.0.0.1"})
        view = json.loads(body)
        self.assertEqual([row["url"] for row in view["prs"]], [row["url"] for row in written["prs"]])
        self.assertEqual([row["url"] for row in view["issues"]], [row["url"] for row in written["issues"]])
        self.assertEqual((view["t"], view["checked"], view["viewer"], view["waiting"], view["error"], view["skipped"]), (NOW, NOW, "kevinveenbirkenbach", 4, "", ""))
        self.assertEqual((view["rate"]["budget"], view["rate"]["spent"], view["rate"]["reset_at"]), (500, 9, "2099-01-01T00:00:00Z"))
        self.assertFalse(any("mig" in row for row in view["prs"] + view["issues"]))

    def test_core_and_fork_items_carry_the_mig_base_once_the_setting_holds_one(self):
        sampled_file(self.kept)
        hub = self.httpd.hub
        saved = hub.settings.get()
        hub.settings.put({**saved, "github": {**saved["github"], "mig": MIG}}, saved)
        view = json.loads(self.get("/api/github")[2])
        rows = view["prs"] + view["issues"]
        self.assertEqual({row["url"] for row in rows if row.get("mig") == MIG}, INFINITO)
        self.assertTrue(all("mig" not in row for row in rows if row["url"] not in INFINITO))

    def test_a_missing_foreign_or_doctored_file_serves_an_empty_or_cleaned_inbox(self):
        empty = {"t": None, "checked": None, "viewer": "", "error": "", "skipped": "", "rate": {}, "prs": [], "issues": [], "waiting": 0, "host": {"owners": [], "scope": "all", "sources": [], "command": ""}, "actions": {}}
        self.assertEqual(json.loads(self.get("/api/github")[2]), empty)
        folder = self.kept / github.GITHUB
        folder.mkdir()
        (folder / github.GITHUB_FILE).write_text(json.dumps({"version": 2, "prs": [{"url": "https://github.com/a/b/pull/1", "repo": "a/b", "number": 1}]}), encoding="utf-8")
        self.assertEqual(json.loads(self.get("/api/github")[2]), empty)
        rows = [
            {"url": "javascript:alert(1)", "repo": "a/b", "number": 1},
            {"url": "https://evil.example/a/b/pull/2", "repo": "a/b", "number": 2},
            {"url": "https://github.com/a/b/pull/3", "repo": "a/b", "number": "3"},
            {"url": "https://github.com/a/b/pull/4", "repo": "a/b", "number": 4, "waits": ["review_requested", "<script>"], "sources": ["waits", "evil"], "closes": [{"repo": "a/b", "number": 5, "url": "javascript:x"}], "draft": "yes"},
        ]
        (folder / github.GITHUB_FILE).write_text(json.dumps({"version": 1, "prs": rows, "issues": "nope"}), encoding="utf-8")
        view = json.loads(self.get("/api/github")[2])
        self.assertEqual([row["number"] for row in view["prs"]], [4])
        self.assertEqual((view["prs"][0]["waits"], view["prs"][0]["sources"], view["prs"][0]["closes"], "draft" in view["prs"][0], view["issues"], view["waiting"]), (["review_requested"], ["waits"], [], False, [], 1))
        self.assertIn(self.call("POST", "/api/github", b"{}", {"Host": self.host})[0], (403, 404, 405))


class TestHubGithubHistory(HubCase):
    def write_history(self, points: object) -> None:
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        (folder / github.GITHUB_FILE).write_text(json.dumps({"version": 1, "prs": [], "issues": [], "history": points}), encoding="utf-8")

    def test_the_history_route_serves_the_points_of_the_chosen_window(self):
        self.write_history([[PAST - 7200, 1, 2, 1, PAST - 86400], [PAST - 3600, 2, 2, 1, PAST - 86400], [PAST, 3, 1, 0, 0]])
        status, _, body = self.get(f"/api/github/history?from={PAST - 5000}&to={PAST}")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body), {"since": PAST - 5000, "until": PAST, "points": [[PAST - 3600, 2, 2, 1, PAST - 86400], [PAST, 3, 1, 0, 0]]})

    def test_doctored_points_and_a_missing_file_serve_no_points(self):
        window = f"/api/github/history?from={PAST - 10}&to={PAST}"
        self.assertEqual(json.loads(self.get(window)[2])["points"], [])
        self.write_history([[PAST, "3", 1, 0, 0], [PAST, 1, 1], "junk", [PAST, 1, 1, 1, 1]])
        self.assertEqual(json.loads(self.get(window)[2])["points"], [[PAST, 1, 1, 1, 1]])
        self.write_history("junk")
        self.assertEqual(json.loads(self.get(window)[2])["points"], [])

    def test_the_sampler_and_the_hub_agree_on_the_point_shape_and_limit(self):
        self.assertEqual((github.POINT, github.HISTORY_LIMIT), (sampler.POINT, sampler.HISTORY_LIMIT))


class TestGithubSettings(unittest.TestCase):
    def test_the_github_section_holds_only_mig_and_defaults_to_none(self):
        self.assertEqual(settings.SETTINGS["github"], {"mig": ""})
        with tempfile.TemporaryDirectory() as tmp:
            stored = Path(tmp) / "settings.json"
            stored.write_text(json.dumps({"theme": "dark"}), encoding="utf-8")
            self.assertEqual(settings.Settings(stored).get()["github"], settings.SETTINGS["github"])

    def test_a_page_without_the_github_section_keeps_the_saved_one(self):
        saved = settings.valid_settings({**settings.SETTINGS, "github": {"mig": MIG}})
        sent = {key: value for key, value in saved.items() if key != "github"}
        self.assertEqual(settings.valid_settings(settings.completed(sent, saved))["github"]["mig"], MIG)

    def test_the_hub_cannot_store_owners_or_sources_and_refuses_bad_mig_bases(self):
        base = settings.SETTINGS["github"]
        older = {"owners": ["evil"], "waits": True, "admin_issues": True, "open_prs": True, "created": True, "mig": ""}
        self.assertEqual(settings.valid_settings({**settings.SETTINGS, "github": older})["github"], {"mig": ""})
        for broken in (
            {**base, "mig": "http://mig.example"}, {**base, "mig": "https://mig.example/"}, {**base, "mig": "https://user@mig.example"},
            {**base, "mig": "javascript:alert(1)"}, {}, {**base, "extra": True},
        ):
            with self.subTest(broken=broken), self.assertRaises(ToolError):
                settings.valid_settings({**settings.SETTINGS, "github": broken})
        self.assertEqual(settings.valid_settings({**settings.SETTINGS, "github": {**base, "mig": "https://mig.example:8443/infinito"}})["github"]["mig"], "https://mig.example:8443/infinito")


class TestNoTokenInTheHub(unittest.TestCase):
    def texts(self) -> tuple[str, str, str]:
        return tuple((HUB / name).read_text(encoding="utf-8") for name in ("compose.yml", "Dockerfile", ".env"))

    def test_the_hub_container_holds_no_github_token_and_no_gh(self):
        self.assertEqual(token_findings(*self.texts()), [])

    def test_the_check_finds_a_token_gh_or_the_sampler_when_one_is_added(self):
        compose, dockerfile, env = self.texts()
        doctored = (
            (compose.replace("TMPDIR: /scratch", "TMPDIR: /scratch\n      GH_TOKEN: x"), dockerfile, env),
            (compose, dockerfile, env + "GITHUB_TOKEN=\n"),
            (compose, dockerfile.replace("install --yes --no-install-recommends git openssl", "install --yes --no-install-recommends git gh openssl"), env),
            (compose.replace("    tmpfs:", "      - ~/.config/gh:/home/gh:ro\n    tmpfs:"), dockerfile, env),
            (compose, dockerfile.replace("client/github_sources.py", "client/github_sources.py client/github.py"), env),
        )
        for texts in doctored:
            with self.subTest(changed=[index for index, text in enumerate(texts) if text != self.texts()[index]]):
                self.assertNotEqual(token_findings(*texts), [])

    def test_the_hub_side_reader_imports_nothing_that_reaches_the_network(self):
        tree = ast.parse((HUB / "kvb_orchestrator" / "github.py").read_text(encoding="utf-8"))
        imported = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        imported |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module and node.level == 0}
        self.assertEqual(imported & NETWORK, set())
        shared = ast.parse((HUB / "client" / "github_sources.py").read_text(encoding="utf-8"))
        self.assertEqual({alias.name for node in ast.walk(shared) if isinstance(node, ast.Import) for alias in node.names}, {"re"})


if __name__ == "__main__":
    unittest.main()
