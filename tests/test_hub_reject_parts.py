from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

REJECT = HUB / "templates" / "page-reject.js"
PROBE = r"""
const vm = require("vm");
const log = {asked: [], signed: [], sent: [], toasts: []};
const sandbox = {
  CLASSES: {call: "Call"}, RejectSheet: {EVERYONE: "*"}, partsFail: false,
  sendJson: async (url, body) => {
    if (url === "/api/messages/parts") {
      log.asked.push(body.to);
      if (sandbox.partsFail) {
        return {ok: false, data: null, status: 400};
      }
      return {ok: true, data: {texts: body.text.length > 20 ? [`(1/2) ${body.text.slice(0, 20)}`, `(2/2) ${body.text.slice(20)}`] : [body.text]}};
    }
    log.sent.push([url, body.to, body.text, body.proof]);
    return {ok: true, data: {ok: true}};
  },
  signedProof: async (url, body) => { log.signed.push(body.messages.map((message) => [message.to, message.text])); return {proof: "p"}; },
  messageItems: async (messages) => messages,
  toast: (title) => log.toasts.push(title), fail: () => ["refused"], load: () => null,
};
vm.runInNewContext(process.argv[1], sandbox);
(async () => {
  const long = "x".repeat(30);
  const ok = await sandbox.rejectSigned([{to: "Store", text: long, upload: "", class: "call", voice: ""}, {to: "Stage 2.0", text: "short", upload: "", class: "call", voice: ""}]);
  const first = JSON.parse(JSON.stringify(log));
  Object.assign(log, {asked: [], signed: [], sent: [], toasts: []});
  sandbox.partsFail = true;
  const refused = await sandbox.rejectSigned([{to: "Store", text: long, upload: "", class: "call", voice: ""}]);
  console.log(JSON.stringify({ok, first, refused, second: log}));
})();
"""


def probed(source: str) -> dict:
    """Args:
        source: the text of page-reject.js, real or mutated.

    Returns:
        What PROBE found running its rejectSigned().
    """
    function = re.search(r"^  async function rejectSigned\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0)
    done = subprocess.run(["node", "-e", PROBE, function], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestRejectParts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = REJECT.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_a_message_over_the_limit_goes_out_in_its_parts_all_under_one_passkey(self):
        first = self.data["first"]
        self.assertTrue(self.data["ok"])
        self.assertEqual(first["asked"], ["Store", "Stage 2.0"])
        self.assertEqual(first["signed"], [[["Store", "(1/2) " + "x" * 20], ["Store", "(2/2) " + "x" * 10], ["Stage 2.0", "short"]]])
        self.assertEqual(first["sent"], [["/api/messages", "Store", "(1/2) " + "x" * 20, "p"], ["/api/messages", "Store", "(2/2) " + "x" * 10, "p"], ["/api/messages", "Stage 2.0", "short", "p"]])

    def test_a_refused_split_signs_and_sends_nothing(self):
        second = self.data["second"]
        self.assertFalse(self.data["refused"])
        self.assertEqual((second["signed"], second["sent"]), ([], []))
        self.assertEqual(second["toasts"], ["Call to Store: not sent"])


if __name__ == "__main__":
    unittest.main()
