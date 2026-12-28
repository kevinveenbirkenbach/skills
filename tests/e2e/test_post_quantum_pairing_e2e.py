from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_support import hostkey
from test_host_pairing_seal_e2e import OPEN, PAIR, SEND, WATCH

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-290-post-quantum-shots")))
TOKEN = "ghp_e2e_post_quantum_token_123456"
LIBRARY = "/vendor/noble-post-quantum.js"
SEAL = """(async () => {@HELPERS@@WATCH@@SEND@
  const library = performance.getEntriesByType("resource").some((entry) => entry.name.endsWith("@LIBRARY@"));
  return {sent, refusal, tokenPosts: tokenPosts(), library};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
@unittest.skipUnless(hostkey.hostkem.offered(), "needs a python-cryptography with ML-KEM-768")
class TestPostQuantumPairing(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.signer = self.pin()
        self.stub = hostkey.with_kem(hostkey.generated())
        code, offer = hostkey.pair_offer(self.stub)
        status, _, body = self.host_call(self.stub, "POST", "/api/host/offer", offer)
        self.assertEqual(status, 200, body)
        self.code = hostkey.shown_code(code)
        public = hostkey.public_of(self.stub)
        self.expected_pin = {"seal": public["seal"], "fingerprint": hostkey.fingerprint(public["sign"], public["seal"])}
        self.state = {"plain": None, "shapes": [], "digests": [], "taken": False, "errors": []}

    def probe(self, script: str) -> str:
        return script.replace("@HELPERS@", base.HELPERS).replace("@WATCH@", WATCH).replace("@OPEN@", OPEN).replace("@SEND@", SEND).replace("@TOKEN@", TOKEN).replace("@CODE@", self.code).replace("@LIBRARY@", LIBRARY)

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
                self.state["shapes"].append(sorted(job["sealed"]))
                opened = hostkey.opened(self.stub, job["sealed"], f"secret:{job['item']['nonce']}")
                self.state["digests"].append(hashlib.sha256(opened.encode()).hexdigest())
        except (KeyError, TypeError, ValueError, OSError, hostkey.signing.Refused) as error:
            self.state["errors"].append(f"{type(error).__name__}: {str(error)[:300]}")

    def test_chromium_pairs_the_post_quantum_key_and_seals_v2_to_it(self):
        self.beside(self.stub_host)
        local = f"http://localhost:{self.port}/"
        size = {"width": 1366, "height": 768}
        steps = [
            {**size, "url": f"{local}?pair#home", "probe": self.probe(PAIR), "shot": str(OUT / "chromium-1366-paired-v2.png")},
            {**size, "wait": 0, "probe": self.probe(SEAL), "shot": str(OUT / "chromium-1366-sealed-v2.png")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-post-quantum-pairing.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        paired, sealed = data["results"]
        for found in (paired, sealed):
            self.assertNotIn("error", found, found)

        self.assertIn(f"Pair the host with code {self.code}, key fingerprint {self.expected_pin['fingerprint']}", "\n".join(paired["prompts"]))
        self.assertEqual(paired["pin"], self.expected_pin)
        self.assertEqual(hostkey.seal_version(paired["pin"]["seal"]), 2)
        self.assertEqual(paired["shown"], self.expected_pin["fingerprint"])

        self.assertTrue(sealed["sent"], sealed)
        self.assertTrue(sealed["library"], sealed)
        self.assertEqual(sealed["tokenPosts"], ["/api/connect/token/sign", "/api/connect/token"])
        self.settle(lambda: self.state["digests"] or self.state["errors"])
        self.assertEqual(self.state["errors"], [])
        self.assertIs(self.state["plain"], False)
        self.assertEqual(self.state["shapes"], [["ct", "epk", "iv", "kct", "v"]])
        self.assertEqual(self.state["digests"], [hashlib.sha256(TOKEN.encode()).hexdigest()])


if __name__ == "__main__":
    unittest.main()
