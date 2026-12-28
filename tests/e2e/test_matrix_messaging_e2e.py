from __future__ import annotations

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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "matrix-messaging-shots")))
ALICE = "@alice:hs.test"
SEND = """(async () => {@HELPERS@
  if (!(await screenShown(8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const card = await until(() => document.querySelector(".radio-speak form.composer"), 8000);
  if (!card) {
    return {error: "no composer"};
  }
  const recipient = await need("the recipient Alice in the composer", () => all("select", card).find((select) => [...select.options].some((option) => option.value.startsWith("person:"))));
  const channel = card.querySelector(".composer-channel select");
  channel.value = "post";
  channel.dispatchEvent(new Event("change", {bubbles: true}));
  const option = [...recipient.options].find((entry) => entry.value.startsWith("person:"));
  recipient.value = option.value;
  recipient.dispatchEvent(new Event("change", {bubbles: true}));
  const field = card.querySelector("textarea");
  field.value = "Please review PR 301";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  card.requestSubmit();
  const queued = Boolean(await until(() => all(".toast").some((node) => text(node).includes("Matrix to Alice: queued")), 15000));
  location.hash = "#stream";
  await streamShowsAll();
  const reply = Boolean(await until(() => all("#main *").some((node) => node.children.length === 0 && text(node).includes("Done, merged")), 20000));
  return {label: option.textContent, queued, reply, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
UNSET = """(async () => {@HELPERS@
  if (!(await screenShown(8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const card = await until(() => document.querySelector(".radio-speak form.composer"), 8000);
  const recipient = await need("the recipient Alice in the composer", () => all("select", card).find((select) => [...select.options].some((option) => option.value.startsWith("person:"))));
  recipient.value = [...recipient.options].find((entry) => entry.value.startsWith("person:")).value;
  recipient.dispatchEvent(new Event("change", {bubbles: true}));
  return {status: text(card.querySelector(".composer-status"))};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatrixMessaging(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        hub = self.httpd.hub
        self.person = hub.humans.add({"name": "Alice", "github": "alice", "openproject": "", "matrix": ALICE, "proof": None, "created_ts": time.time()})["id"]
        self.pair = self.pair_host(self.pin())

    def ready(self, ready: bool) -> None:
        status, _, body = self.host_call(self.pair, "POST", "/api/matrix/status", {"ready": ready, "reason": "" if ready else "Matrix is not set up: no access token in the keyring"})
        self.assertEqual(status, 200, body)

    def answer_jobs(self) -> None:
        status, _, body = self.call("GET", "/api/matrix/jobs", None, self.client())
        for job in json.loads(body)["jobs"] if status == 200 else []:
            self.host_call(self.pair, "POST", f"/api/matrix/{job['id']}/claim", {})
            self.host_call(self.pair, "POST", f"/api/matrix/{job['id']}/report", {"status": "sent", "output": "sent as $e1"})
            self.host_call(self.pair, "POST", "/api/matrix/replies", {"replies": [{"user": ALICE, "room": "!dm:hs.test", "event": "$r1", "text": "Done, merged", "ts": time.time()}]})

    def test_chromium_sends_to_a_human_through_the_composer_and_shows_the_seeded_reply(self):
        self.ready(True)
        self.beside(self.answer_jobs)
        local = f"http://localhost:{self.port}/"
        steps = [{"width": width, "height": height, "url": f"{local}?{width}#radio", "probe": SEND.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-matrix.png")} for width, height in ((1920, 1080), (390, 844))]
        data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-matrix.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        for row in data["results"]:
            with self.subTest(row=row):
                self.assertNotIn("error", row, row)
                self.assertEqual(row["label"], "Alice (Matrix)")
                self.assertTrue(row["queued"], row)
                self.assertTrue(row["reply"], row)
                self.assertFalse(row["wide"], row)

        def sent() -> set[tuple[str, str]]:
            return {(record["text"], record["status"]) for record in self.httpd.hub.matrix.listed() if record["direction"] == "out"}

        self.settle(lambda: all(status == "sent" for _, status in sent()))
        self.assertEqual(sent(), {("Please review PR 301", "sent")})

    def test_chromium_says_matrix_is_not_set_up_without_a_token(self):
        self.ready(False)
        data = self.drive([{"width": 1920, "height": 1080, "url": f"http://localhost:{self.port}/#radio", "probe": UNSET.replace("@HELPERS@", base.HELPERS), "shot": None}], None)
        self.assertEqual(data["errors"], [])
        self.assertIn("Matrix is not set up", data["results"][0]["status"])


if __name__ == "__main__":
    unittest.main()
