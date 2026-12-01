"""Exercise requirement 143 in a browser: row tints by remaining budget and the bold border of the active row, with a signed pin and unpin, at 1920 and 390."""

from __future__ import annotations

import datetime
import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_resources_accounts_e2e as acc
import test_resources_view_e2e as res
import test_workbench_w4_e2e as w4
from hub_case import HubCase
from kvb_orchestrator import accounts

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-143-shots"))
USED = {"green@example.org": 100, "amber@example.org": 700, "none@example.org": 950}
HOOKED = "amber@example.org"
PROBE = """(async () => {@HELPERS@@READ@@KIT@
  const row = (id) => box().querySelector(`tr[data-account="${id}"]`);
  const border = (id) => getComputedStyle(row(id).querySelector("td")).boxShadow;
  const look = () => Object.fromEntries(["@GREEN@", "@AMBER@", "@NONE@"].map((id) => [id, {
    tint: row(id).dataset.tint || null, active: row(id).classList.contains("acc-active"), pinned: row(id).hasAttribute("data-pinned"),
    background: getComputedStyle(row(id).querySelector("td")).backgroundColor, border: border(id),
  }]));
  const pin = (id) => row(id).querySelector("[data-pin]");
  if (!(await until(() => box() && row("@GREEN@") && row("@AMBER@") && row("@NONE@"), 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  const before = look();
  pin("@GREEN@").click();
  await until(() => row("@GREEN@") && row("@GREEN@").hasAttribute("data-pinned"), 15000);
  const pinned = {look: look(), pressed: pin("@GREEN@").getAttribute("aria-pressed")};
  pin("@GREEN@").click();
  await until(() => row("@AMBER@") && row("@AMBER@").classList.contains("acc-active"), 15000);
  const unpinned = look();
  row("@GREEN@").scrollIntoView({block: "center"});
  return {before, pinned, unpinned, page: wide(), violations: window.e2eViolations || null};
})()"""


def probe(ids: dict[str, str]) -> str:
    template = PROBE
    for name, value in {"@HELPERS@": base.HELPERS, "@READ@": res.READ, "@KIT@": acc.KIT, **ids}.items():
        template = template.replace(name, value)
    return template


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAccountsHighlight(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        HubCase.setUp(self)
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.start = now - now % 60 - w4.ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(index) for index in range(w4.ROWS)]), encoding="utf-8")
        tokens = [{"t": now - 60, "agent": "Skills", "model": "claude-opus-5-5", "input": used, "output": 0, "cache_read": 0, "cache_write": 0, "account": email} for email, used in USED.items()]
        (folder / "tokens.jsonl").write_text(self.jsonl(tokens), encoding="utf-8")
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / accounts.SESSION_ACCOUNTS).write_text(json.dumps({"session": "s1", "email": HOOKED}) + "\n", encoding="utf-8")
        reset = {"day": (datetime.datetime.now().isoweekday() % 7 + 3) % 7, "time": "12:00"}
        ledger = self.httpd.hub.accounts.ledger
        stored = {"provider": "Anthropic", "reset": reset, "resubscribe": "", "autorenew": True, "limit": 1000, "note": ""}
        self.ids = {f"@{email.split('@')[0].upper()}@": ledger.add(accounts.valid_account({**stored, "email": email}))["id"] for email in USED}

    def steps(self) -> list[dict]:
        return [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}#resources", "wait": 1200, "probe": probe(self.ids), "shot": str(OUT / f"chromium-{width}-accounts-highlight.png")}
                for width, height in (base.WIDTHS[0], base.WIDTHS[2])]

    def test_chromium_tints_rows_by_remaining_and_moves_the_bold_border_with_a_signed_pin_and_unpin(self):
        data = self.drive(self.steps(), self.authenticator(), init=w4.GUARD)
        (OUT / "chromium-accounts-highlight.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        green, amber, none = self.ids["@GREEN@"], self.ids["@AMBER@"], self.ids["@NONE@"]
        for found in data["results"]:
            self.assertNotIn("error", found, found)
            before, pinned, unpinned = found["before"], found["pinned"]["look"], found["unpinned"]
            self.assertEqual([before[key]["tint"] for key in (green, amber, none)], ["green", "amber", None])
            self.assertEqual(len({before[key]["background"] for key in (green, amber, none)}), 3)
            self.assertEqual([before[key]["active"] for key in (green, amber, none)], [False, True, False])
            self.assertNotEqual(before[amber]["border"], "none")
            self.assertEqual(before[green]["border"], "none")
            self.assertEqual(([pinned[key]["active"] for key in (green, amber)], pinned[green]["pinned"], found["pinned"]["pressed"]), ([True, False], True, "true"))
            self.assertNotEqual(pinned[green]["border"], "none")
            self.assertEqual(([unpinned[key]["active"] for key in (green, amber)], unpinned[green]["pinned"]), ([False, True], False))
            self.assertEqual(found["page"], {"wide": False})
            self.assertEqual(w4.quiet(found["violations"]), [])


if __name__ == "__main__":
    unittest.main()
