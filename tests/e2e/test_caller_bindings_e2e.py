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
import test_match_bind_cards_e2e as cards
from hub_case import mcp_proxy
from kvb_orchestrator import callers

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-325-shots")))
WIDTHS = ((1366, 768), (390, 844))
BIND = """(async () => {@HELPERS@
  const avatar = await until(() => document.getElementById("operator-avatar"), 8000);
  if (!avatar) {
    return {error: "no operator avatar"};
  }
  avatar.click();
  const sheet = await until(() => document.querySelector("#popup .caller-sheet"), 8000);
  if (!sheet) {
    return {error: "no agent sessions sheet"};
  }
  sheet.open = true;
  sheet.dispatchEvent(new Event("toggle"));
  const pending = await until(() => all("#popup .caller-pending [data-caller]").length === 2 && all("#popup .caller-pending [data-caller]"), 8000);
  const found = {pending: pending ? pending.map((node) => text(node)) : []};
  const button = [...sheet.querySelectorAll("button")].find((node) => text(node).startsWith("Bind 2"));
  found.button = button ? text(button) : "";
  if (button) {
    button.click();
    const bound = await until(() => all("#popup .caller-bound [data-caller]").length === 2 && all("#popup .caller-bound [data-caller]"), 15000);
    found.bound = bound ? bound.map((node) => text(node)) : [];
    found.left = text(document.querySelector("#popup .caller-pending"));
    found.shown = text(sheet);
    found.toasts = all("#toasts .toast").map(text);
  }
  return found;
})()"""
REBIND = """(async () => {@HELPERS@
  const avatar = await until(() => document.getElementById("operator-avatar"), 8000);
  if (!avatar) {
    return {error: "no operator avatar"};
  }
  avatar.click();
  const sheet = await until(() => document.querySelector("#popup .caller-sheet"), 8000);
  if (!sheet) {
    return {error: "no agent sessions sheet"};
  }
  sheet.open = true;
  sheet.dispatchEvent(new Event("toggle"));
  const rows = (where) => all(`#popup .caller-${where} [data-caller]`).map(text);
  const buttons = () => [...sheet.querySelectorAll("button")].filter((node) => text(node).endsWith("with passkey"));
  const press = (label) => {
    const button = buttons().find((node) => text(node) === label);
    if (button) {
      button.click();
    }
    return Boolean(button);
  };
  await until(() => rows("pending").length === 2, 8000);
  const found = {buttons: buttons().map(text), batch: press("Bind 1 with passkey")};
  await until(() => rows("bound").length === 2, 15000);
  await sleep(300);
  Object.assign(found, {left: rows("pending"), after: buttons().map(text), rebind: press("Rebind with passkey")});
  await until(() => !rows("pending").length, 15000);
  await sleep(300);
  return {...found, toasts: all("#toasts .toast").map(text), asserts: window.e2eAsserts,
    signed: window.e2eSent.filter(([url]) => url === "/api/callers/bind").map(([, body]) => JSON.parse(body).bindings)};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestCallerBindings(base.OrchestratorE2ECase):
    def asked(self, name: str) -> object:
        signer = mcp_proxy.generated()
        for message in ({"method": "initialize", "params": {}}, {"method": "tools/call", "params": {"name": callers.BIND_TOOL, "arguments": {"agent": name}}}):
            body = json.dumps({"jsonrpc": "2.0", "id": 1, **message}).encode()
            status, _, answer = self.call("POST", "/mcp", body, {"Host": self.host, "Content-Type": "application/json", **mcp_proxy.signed_headers(signer, "POST", "/mcp", body, time.time())})
            self.assertEqual(status, 200, answer)
        return signer

    def test_chromium_lists_the_pending_bindings_and_one_passkey_binds_them_all_at_both_widths(self):
        OUT.mkdir(parents=True, exist_ok=True)
        for turn, (width, height) in enumerate(WIDTHS):
            with self.subTest(width=width):
                desk = self.httpd.hub.caller_desk
                for key in list(desk.keys):
                    desk.retire(key)
                signers = {name: self.asked(name) for name in ("Main 2.0", "Stage 2.0")}
                prints = {name: callers.shown(mcp_proxy.public_text(signer)) for name, signer in signers.items()}
                steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": BIND.replace("@HELPERS@", base.HELPERS),
                          "shot": str(OUT / f"chromium-{width}-caller-bindings.png")}]
                data = self.drive(steps, {**self.authenticator(), "signCount": turn * 100})
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                [found] = data["results"]
                self.assertNotIn("error", found, found)
                self.assertEqual(found["button"], "Bind 2 with passkey")
                for name, shown in prints.items():
                    self.assertTrue(any(name in row and shown in row for row in found["pending"]), found)
                    self.assertTrue(any(name in row and shown in row for row in found["bound"]), found)
                self.assertIn("No session waits", found["left"])
                self.assertNotIn("null", found["shown"])
                calls = [row for row in self.httpd.hub.audit.rows() if row["kind"] == callers.CALL_AUDIT]
                self.assertTrue(calls)

    def test_chromium_signs_the_plain_bindings_together_and_a_rebind_on_its_own_naming_the_key_it_replaces(self):
        OUT.mkdir(parents=True, exist_ok=True)
        old = mcp_proxy.public_text(self.asked("Main 2.0"))
        self.assertEqual(self.httpd.hub.caller_desk.bind([(old, "Main 2.0", "")], time.time()), "")
        prints = {name: callers.shown(mcp_proxy.public_text(self.asked(name))) for name in ("Stage 2.0", "Main 2.0")}
        replaced = callers.shown(old)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": REBIND.replace("@HELPERS@", base.HELPERS),
                "shot": str(OUT / "chromium-1366-caller-rebind.png")}
        data = self.drive([step], self.authenticator(), init=cards.WATCH)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        [found] = data["results"]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["buttons"], found["batch"], found["after"], found["rebind"]), (["Rebind with passkey", "Bind 1 with passkey"], True, ["Rebind with passkey"], True), found)
        stage, main = {"agent": "Stage 2.0", "fingerprint": prints["Stage 2.0"]}, {"agent": "Main 2.0", "fingerprint": prints["Main 2.0"], "replaces": replaced}
        self.assertEqual((found["signed"], found["asserts"]), ([[stage], [main]], 2), found)
        [left] = found["left"]
        self.assertTrue(all(part in left for part in ("Main 2.0", prints["Main 2.0"], f"replaces {replaced}")), found)
        self.assertTrue(any(f"Bind Main 2.0 ({prints['Main 2.0']}, replaces {replaced}): done" in toast for toast in found["toasts"]), found)
        self.assertEqual({row["agent"]: row["fingerprint"] for row in self.httpd.hub.callers_view()["bound"] if row["agent"] in prints}, prints)


if __name__ == "__main__":
    unittest.main()
