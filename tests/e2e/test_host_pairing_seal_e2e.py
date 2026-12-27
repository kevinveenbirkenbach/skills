from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_support import PRESENT, hostkey

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-227-pairing-shots")))
TOKEN = "ghp_e2e_pairing_token_123456"
KEY_CHANGED = "The host key changed since you paired. Pair again."
UNPINNED = "This browser has not paired the host client"
OPEN = """
  const avatar = await until(() => document.getElementById("operator-avatar"), 8000);
  if (!avatar) {
    return {error: "no operator avatar"};
  }
  avatar.click();
  if (!(await until(() => document.querySelector("#popup .account-host"), 8000))) {
    return {error: "no host row"};
  }
  const warning = text(document.querySelector("#popup .account-pin-warning"));
"""
WATCH = """
  const posts = [];
  const real = window.fetch;
  window.fetch = (url, ...rest) => {
    posts.push(String(url));
    return real(url, ...rest);
  };
  const tokenPosts = () => posts.filter((path) => path.startsWith("/api/connect/token"));
"""
SEND = """
  const opener = await until(() => document.querySelector('#popup [data-open="github"]'), 8000);
  if (!opener) {
    return {error: "no GitHub row"};
  }
  opener.click();
  const create = await until(() => document.querySelector('#popup .acct-sheet[data-sheet="github"][data-step="create"]'), 4000);
  [...create.querySelectorAll("button")].find((node) => text(node).startsWith("I copied it")).click();
  const paste = await until(() => document.querySelector('#popup .acct-sheet[data-sheet="github"][data-step="paste"] input[type="password"]'), 4000);
  paste.value = "@TOKEN@";
  paste.form.requestSubmit();
  const tested = () => document.querySelector('#popup .acct-sheet[data-sheet="github"][data-step="test"]');
  await until(() => tested() || text(document.querySelector("#popup .acct-error")) || null, 15000);
  const sent = Boolean(tested());
  const refusal = text(document.querySelector("#popup .acct-error"));
"""
REFUSED = """(async () => {@HELPERS@@WATCH@@OPEN@@SEND@
  return {warning, sent, refusal, tokenPosts: tokenPosts(), pin: localStorage.getItem("kvb-host-pin")};
})()"""
PAIR = """(async () => {@HELPERS@@OPEN@
  const prompts = [];
  new MutationObserver(() => {
    const shown = text(document.getElementById("passkey-prompt"));
    if (shown && !prompts.includes(shown)) {
      prompts.push(shown);
    }
  }).observe(document.body, {childList: true, subtree: true, characterData: true});
  const field = await until(() => document.querySelector('#popup .account-pair input[name="code"]'), 4000);
  field.value = "@CODE@";
  field.form.requestSubmit();
  const stored = await until(() => localStorage.getItem("kvb-host-pin"), 15000);
  const settled = await until(() => !document.querySelector("#popup .account-pin-warning") && document.querySelector('#popup .account-host[data-paired="true"] code'), 8000);
  return {before: warning, prompts, pin: stored ? JSON.parse(stored) : null, shown: text(settled)};
})()"""
SEAL = """(async () => {@HELPERS@@WATCH@@SEND@
  const pin = JSON.parse(localStorage.getItem("kvb-host-pin") || "null");
  let swapped = false;
  for (let tries = 0; tries < 100 && !swapped; tries += 1) {
    const view = await (await real("/api/connections", {cache: "no-store"})).json();
    swapped = Boolean(pin && view.host && view.host.paired && view.host.fingerprint !== pin.fingerprint);
    if (!swapped) {
      await sleep(250);
    }
  }
  return {sent, refusal, tokenPosts: tokenPosts(), swapped};
})()"""
CALLBACK = """(async () => {@HELPERS@
  const said = await until(() => {
    const shown = text(document.getElementById("callback-message"));
    return shown && !shown.startsWith("Sealing") ? shown : null;
  }, 8000);
  return {said, pinned: Boolean(localStorage.getItem("kvb-host-pin"))};
})()"""
OAUTH_CODE = "code-1234567890"
AHEAD = 1 << 20


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHostPairingSeal(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.signer = self.pin()
        self.pair_host(self.signer)
        self.stub = hostkey.generated()
        code, offer = hostkey.pair_offer(self.stub)
        status, _, body = self.host_call(self.stub, "POST", "/api/host/offer", offer)
        self.assertEqual(status, 200, body)
        self.code = hostkey.shown_code(code)
        public = hostkey.public_of(self.stub)
        self.expected_pin = {"seal": public["seal"], "fingerprint": hostkey.fingerprint(public["sign"], public["seal"])}
        self.state = {"plain": None, "digests": [], "taken": False, "errors": []}
        self.flow = secrets.token_urlsafe(32)
        self.httpd.hub.connects.flow(self.flow, {"item": {}, "proof": None, "verifier": None, "redirect": ""}, time.time())

    def probe(self, script: str) -> str:
        return script.replace("@HELPERS@", base.HELPERS).replace("@WATCH@", WATCH).replace("@OPEN@", OPEN).replace("@SEND@", SEND).replace("@TOKEN@", TOKEN).replace("@CODE@", self.code)

    def stub_host(self) -> None:
        if self.state["taken"]:
            return
        queue = self.httpd.hub.connects
        with queue.lock:
            held = json.dumps(list(queue.jobs.values()))
        if held == "[]":
            return
        self.state["taken"] = True
        try:
            self.state["plain"] = TOKEN in held
            status, _, body = self.host_call(self.stub, "GET", "/api/connect/jobs")
            if status != 200:
                self.state["errors"].append(f"jobs HTTP {status}")
                return
            for job in json.loads(body)["jobs"]:
                opened = hostkey.opened(self.stub, job["sealed"], f"secret:{job['item']['nonce']}")
                self.state["digests"].append(hashlib.sha256(opened.encode()).hexdigest())
            with mock.patch.object(type(self.signer), "proof", lambda key, payload, origin: {"payload": payload, "assertion": key.assertion(payload, origin, "localhost", PRESENT, AHEAD)}):
                self.pair_host(self.signer)
        except (AssertionError, KeyError, TypeError, ValueError, OSError, hostkey.signing.Refused) as error:
            self.state["errors"].append(f"{type(error).__name__}: {str(error)[:300]}")

    def test_chromium_seals_only_to_the_host_key_this_browser_paired(self):
        self.beside(self.stub_host)
        local = f"http://localhost:{self.port}/"
        size = {"width": 1366, "height": 768}
        steps = [
            {**size, "url": f"{local}?unpinned#home", "wait": 1500, "probe": self.probe(REFUSED), "shot": str(OUT / "chromium-1366-unpinned.png")},
            {**size, "url": f"{local}?pair#home", "wait": 1500, "probe": self.probe(PAIR), "shot": str(OUT / "chromium-1366-paired.png")},
            {**size, "wait": 0, "probe": self.probe(SEAL), "shot": str(OUT / "chromium-1366-sealed.png")},
            {**size, "url": f"{local}?changed#home", "wait": 1500, "probe": self.probe(REFUSED), "shot": str(OUT / "chromium-1366-key-changed.png")},
            {**size, "url": f"{local}api/connect/openproject/callback?state={self.flow}&code={OAUTH_CODE}", "wait": 1000, "probe": self.probe(CALLBACK), "shot": str(OUT / "chromium-1366-callback-key-changed.png")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-host-pairing-seal.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        unpinned, paired, sealed, changed, callback = data["results"]
        for found in (unpinned, paired, sealed, changed, callback):
            self.assertNotIn("error", found, found)

        for found in (unpinned, changed):
            self.assertNotIn("null", found["refusal"])
        self.assertIn(UNPINNED, unpinned["warning"])
        self.assertIn(UNPINNED, unpinned["refusal"])
        self.assertFalse(unpinned["sent"], unpinned)
        self.assertEqual((unpinned["tokenPosts"], unpinned["pin"]), ([], None))

        self.assertIn(UNPINNED, paired["before"])
        self.assertIn(f"Pair the host with code {self.code}, key fingerprint {self.expected_pin['fingerprint']}", "\n".join(paired["prompts"]))
        self.assertEqual(paired["pin"], self.expected_pin)
        self.assertEqual(paired["shown"], self.expected_pin["fingerprint"])

        self.assertTrue(sealed["sent"], sealed)
        self.assertEqual(sealed["tokenPosts"], ["/api/connect/token/sign", "/api/connect/token"])
        self.assertEqual(self.state["errors"], [])
        self.assertIs(self.state["plain"], False)
        self.assertEqual(self.state["digests"], [hashlib.sha256(TOKEN.encode()).hexdigest()])
        self.assertTrue(sealed["swapped"], sealed)

        self.assertEqual(changed["warning"], KEY_CHANGED)
        self.assertIn(KEY_CHANGED, changed["refusal"])
        self.assertFalse(changed["sent"], changed)
        self.assertEqual(changed["tokenPosts"], [])

        self.assertTrue(callback["pinned"], callback)
        self.assertEqual(callback["said"], f"OpenProject not connected: {KEY_CHANGED}")
        self.assertTrue(self.httpd.hub.connects.started(self.flow, time.time()))
        with self.httpd.hub.connects.lock:
            self.assertEqual(self.httpd.hub.connects.jobs, {})


if __name__ == "__main__":
    unittest.main()
