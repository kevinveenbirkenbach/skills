from __future__ import annotations

import errno
import json
import re
import subprocess
import time
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import AMBIENCE, FACES, NAV, PLAN, POPUP, SPACE, VOICE
from kvb_orchestrator import exchange


class TestHubPage(HubCase):
    def test_review_page_is_sandboxed_and_the_index_allows_only_its_own_inline_code(self):
        review_id = self.request("feat: csp", "")
        status, headers, _ = self.get(f"/reviews/{review_id}/page")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-security-policy"], "sandbox allow-scripts; frame-ancestors 'none'")
        self.assertEqual(headers["x-content-type-options"], "nosniff")
        status, headers, body = self.get("/")
        csp = headers["content-security-policy"]
        nonce = re.search(r"script-src 'nonce-([^']+)'", csp).group(1)
        self.assertIn(f"style-src 'nonce-{nonce}'", csp)
        self.assertNotIn("unsafe", csp)
        self.assertIn("default-src 'none'", csp)
        html = body.decode("utf-8")
        tags = re.findall(r"<(script|style|link)\b([^>]*)>", html)
        self.assertEqual(sorted({tag for tag, _ in tags}), ["link", "script"])
        self.assertGreaterEqual(len(tags), 3)
        for tag, attributes in tags:
            with self.subTest(tag=tag, attributes=attributes):
                self.assertIn(f'nonce="{nonce}"', attributes)
        self.assertNotIn(nonce, self.get("/")[1]["content-security-policy"])
        status, headers, _ = self.get(f"/reviews/{review_id}/files")
        self.assertEqual((status, headers["content-type"]), (200, "application/json"))
        self.assertEqual(headers["content-security-policy"], exchange.PLAIN_CSP)

    def test_a_stored_file_that_cannot_be_read_answers_500(self):
        review_id = self.request("feat: io", "")
        for name in ("page", "files"):
            with self.subTest(name=name), mock.patch.object(Path, "read_bytes", side_effect=OSError(errno.EIO, "Input/output error")):
                status, _, body = self.get(f"/reviews/{review_id}/{name}")
                self.assertEqual((status, body), (500, b"storage failed: Input/output error\n"))

    def test_markup_from_agents_is_escaped(self):
        self.request("<script>alert(1)</script>", "</pre><script>alert(2)</script>")
        register = {"work/x": {"title": "<script>alert(3)</script>", "status": "running", "roles": {"<b>One</b>": "RA"}}}
        news = {"ts": time.time(), "from": "<img src=x>", "to": [], "text": "<script>alert(4)</script>"}
        self.write_council({"rasci.json": register, "news.jsonl": self.jsonl([news])})
        html = self.index()
        for n in range(1, 5):
            with self.subTest(n=n):
                self.assertNotIn(f"<script>alert({n})", html)
        self.assertNotIn("<img src=x>", html)
        self.assertNotIn("<b>One</b>", html)
        embedded = re.search(r'<script nonce="[^"]+" id="state" type="application/json">(.*?)</script>', html, re.DOTALL).group(1)
        state = json.loads(embedded)
        self.assertEqual((state["reviews"][0]["title"], state["reviews"][0]["notes"]), ("<script>alert(1)</script>", "</pre><script>alert(2)</script>"))
        self.assertEqual((state["tasks"][0]["title"], state["radio"][0]["from"]), ("<script>alert(3)</script>", "<img src=x>"))

    def test_the_index_scripts_parse_and_embed_the_ambience_voice_nav_popup_faces_plan_and_space_modules(self):
        html = self.index()
        script = self.bundles(html)["js"]
        for module in (AMBIENCE, VOICE, NAV, POPUP, FACES, PLAN, SPACE):
            with self.subTest(module=module.name):
                self.assertIn(module.read_text(encoding="utf-8").strip(), script)
        self.assertEqual(re.findall(r'<script nonce="[^"]+">', html), [])
        page = self.state / "page.js"
        page.write_text(script, encoding="utf-8")
        done = subprocess.run(["node", "--check", str(page)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        for module in (AMBIENCE, VOICE, NAV, POPUP, FACES, PLAN, SPACE):
            with self.subTest(module=module.name):
                done = subprocess.run(["node", "--check", str(module)], capture_output=True, text=True, timeout=60, check=False)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_no_two_page_modules_declare_the_same_function(self):
        script = self.bundles(self.index())["js"]
        page = script[script.index('(async () => {\n  "use strict";') :]
        names = Counter(re.findall(r"^  (?:async )?function (\w+)\(", page, re.MULTILINE))
        self.assertGreater(len(names), 100)
        self.assertEqual([name for name, count in names.items() if count > 1], [])


if __name__ == "__main__":
    unittest.main()
