from __future__ import annotations

import importlib
import json
import os
import secrets
import shutil
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import hostkey

host_client = importlib.import_module("connections")
OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-238-page-bundles-shots")))
CODE = "code-1234567890"
BUNDLE = r"^/static/{}\.[0-9a-f]{{12}}\.js$"
INIT = """() => {
  window.e2eViolations = [];
  document.addEventListener("securitypolicyviolation", (event) => window.e2eViolations.push(`${event.violatedDirective} ${event.blockedURI}`));
}"""
SCRIPTS = """
  const scripts = all("script").map((node) => [node.src ? new URL(node.src, location.href).pathname : null, Boolean(node.nonce), node.textContent.trim().length]);
"""
TOP = """(async () => {@HELPERS@
  const started = await until(() => typeof Gibberlink === "object" && typeof ggwave_factory === "function", 8000);
  const answers = [];
  window.addEventListener("message", (event) => {
    if (event.data && (event.data.samples || event.data.error)) {
      answers.push({id: event.data.id, error: event.data.error || null, parts: Array.isArray(event.data.samples) ? event.data.samples.length : 0});
      event.stopImmediatePropagation();
    }
  }, true);
  window.postMessage({id: 801, protocol: "AUDIBLE_FAST", frames: ["hello"]}, "*");
  const answered = await until(() => answers[0], 30000);@SCRIPTS@
  return {started: Boolean(started), answered, scripts, violations: window.e2eViolations};
})()"""
FRAMED = """(async () => {@HELPERS@
  const frame = document.createElement("iframe");
  frame.src = "/gibberlink";
  frame.sandbox = "allow-scripts";
  frame.hidden = true;
  const loaded = new Promise((resolve) => frame.addEventListener("load", resolve, {once: true}));
  const answers = [];
  window.addEventListener("message", (event) => {
    if (event.source === frame.contentWindow && event.data && event.data.id >= 901) {
      const parts = Array.isArray(event.data.samples) ? event.data.samples : [];
      answers.push({id: event.data.id, error: event.data.error || null, rate: event.data.rate || 0, parts: parts.length, filled: parts.every((part) => part instanceof Float32Array && part.length > 0)});
    }
  });
  document.body.append(frame);
  await loaded;
  frame.contentWindow.postMessage({id: 901, protocol: "AUDIBLE_FAST", frames: ["hello"]}, "*");
  frame.contentWindow.postMessage({id: 902, protocol: "NOPE", frames: ["x"]}, "*");
  await until(() => answers.length >= 2, 30000);
  return {answers: answers.sort((a, b) => a.id - b.id), violations: window.e2eViolations};
})()"""
CALLBACK = """(async () => {@HELPERS@
  const said = await until(() => {
    const shown = text(document.getElementById("callback-message"));
    return shown && !shown.startsWith("Sealing") ? shown : null;
  }, 10000);@SCRIPTS@
  const seen = {said, scripts, search: location.search, violations: window.e2eViolations};
  localStorage.setItem("kvb-host-pin", @PIN@);
  return seen;
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@SCRIPTS@", SCRIPTS)


def quiet(errors: list[str]) -> list[str]:
    return [error for error in errors if "/favicon.ico" not in error]


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestPageBundles(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.local = f"http://localhost:{self.port}"

    def flow(self) -> str:
        """Returns:
            The state of a fresh OpenProject flow the hub started, as its
            account popup does.
        """
        state = secrets.token_urlsafe(32)
        self.httpd.hub.connects.flow(state, {"item": {"url": "https://op.example"}, "proof": None, "verifier": None, "redirect": ""}, time.time())
        return state

    def callback_url(self, state: str) -> str:
        return f"{self.local}/api/connect/openproject/callback?{urllib.parse.urlencode({'state': state, 'code': CODE})}"

    def test_chromium_runs_the_encoder_from_its_bundle_alone_and_the_framed_encoder_answers_its_parent(self):
        steps = [
            {"width": 1366, "height": 768, "url": f"{self.local}/gibberlink", "wait": 1500, "probe": probe(TOP), "shot": None},
            {"width": 1366, "height": 768, "url": f"{self.local}/?encoder#home", "wait": 1500, "probe": probe(FRAMED), "shot": str(OUT / "chromium-1366-framed-encoder.png")},
        ]
        data = self.drive(steps, None, init=INIT)
        (OUT / "chromium-encoder.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(quiet(data["errors"]), [])
        top, framed = data["results"]
        self.assertNotIn("error", top, top)
        self.assertTrue(top["started"], top)
        self.assertEqual(top["answered"], {"id": 801, "error": None, "parts": 1}, "the top-level encoder loaded ggwave under its own CSP and encoded")
        self.assertEqual([(script[0] == "/vendor/ggwave.js", script[1], script[2]) for script in top["scripts"]], [(True, True, 0), (False, True, 0)], top)
        self.assertRegex(top["scripts"][1][0], BUNDLE.format("gibberlink"))
        self.assertEqual(quiet(top["violations"]), [])
        self.assertNotIn("error", framed, framed)
        self.assertEqual([answer["id"] for answer in framed["answers"]], [901, 902], framed)
        made, refused = framed["answers"]
        self.assertEqual((made["error"], made["parts"], made["filled"]), (None, 1, True), made)
        self.assertGreater(made["rate"], 0)
        self.assertIn("refused", refused["error"])
        self.assertEqual(quiet(framed["violations"]), [])

    def test_chromium_runs_the_callback_from_its_bundle_and_seals_only_once_this_browser_pinned_the_host(self):
        pair = self.pair_host(self.pin())
        public = hostkey.public_of(pair)
        pin = {"seal": public["seal"], "fingerprint": hostkey.fingerprint(public["sign"], public["seal"])}
        unpinned, pinned = self.flow(), self.flow()
        script = probe(CALLBACK).replace("@PIN@", json.dumps(json.dumps(pin)))
        steps = [
            {"width": 1366, "height": 768, "url": self.callback_url(unpinned), "wait": 1000, "probe": script, "shot": str(OUT / "chromium-1366-callback-unpinned.png")},
            {"width": 1366, "height": 768, "url": self.callback_url(pinned), "wait": 1000, "probe": script, "shot": str(OUT / "chromium-1366-callback-sealed.png")},
        ]
        data = self.drive(steps, None, init=INIT)
        (OUT / "chromium-callback.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(quiet(data["errors"]), [])
        refused, sealed = data["results"]
        for found in (refused, sealed):
            with self.subTest(said=found.get("said")):
                self.assertNotIn("error", found, found)
                self.assertEqual(len(found["scripts"]), 1, found)
                self.assertRegex(found["scripts"][0][0], BUNDLE.format("callback"))
                self.assertEqual(found["scripts"][0][1:], [True, 0], found)
                self.assertEqual(found["search"], "", "the page strips the code from its address before it does anything else")
                self.assertEqual(quiet(found["violations"]), [])
        self.assertTrue(refused["said"].startswith("OpenProject not connected: "), refused)
        self.assertTrue(self.httpd.hub.connects.started(unpinned, time.time()))
        self.assertTrue(sealed["said"].startswith("OpenProject authorized"), sealed)
        self.assertFalse(self.httpd.hub.connects.started(pinned, time.time()))
        with self.httpd.hub.connects.lock:
            jobs = list(self.httpd.hub.connects.jobs.values())
        self.assertEqual(len(jobs), 1, jobs)
        self.assertEqual(hostkey.opened(pair, jobs[0]["sealed"], host_client.CODE_PURPOSE.format(pinned)), CODE)


if __name__ == "__main__":
    unittest.main()
