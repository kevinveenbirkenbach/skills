"""Exercise requirement 111 in a browser: inline cells, the Active icons, the grey inactive row and the order after reactivating it."""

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

OUT = acc.OUT
EMAIL = acc.EMAIL
INLINE = """(async () => {@HELPERS@@READ@@KIT@
  const order = () => all("#main .res-accounts tbody tr[data-state]").map((row) => row.dataset.account);
  const state = (id) => {
    const row = box().querySelector(`tr[data-account="${id}"]`);
    const cell = row.querySelector(".acc-state");
    return {state: cell.dataset.state, icon: text(cell), title: cell.title, grey: row.classList.contains("acc-inactive")};
  };
  if (!(await until(() => box() && order().length === 3, 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  const initial = {order: order(), states: ["@ONE@", "@TWO@", "@THREE@"].map(state), head: text(box().querySelector('[data-sort="active"]')), pencils: all("button", box()).filter((node) => name(node).startsWith("Edit ")).length};
  const note = () => cellIn('tr[data-account="@ONE@"]', "note");
  note().click();
  const input = await until(() => note().querySelector("input"), 4000);
  input.value = "kept on escape";
  input.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  const escaped = text(note());
  const saved = await typeIn('tr[data-account="@ONE@"]', "note", ["edited inline"]);
  const fresh = (await (await fetch("/api/accounts", {cache: "no-store"})).json()).accounts.find((item) => item.id === "@ONE@");
  const limit = () => cellIn('tr[data-account="@ONE@"]', "limit");
  limit().click();
  (await until(() => limit().querySelector("input"), 4000)).value = "1.5";
  enter(limit().querySelector("input"));
  const invalid = await until(() => limit().querySelector("[data-cell-error]"), 4000);
  const error = invalid ? text(invalid) : null;
  limit().querySelector("input").dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  const sorts = [];
  for (let round = 0; round < 3; round += 1) {
    box().querySelector('[data-sort="email"]').click();
    sorts.push([order(), box().querySelector("th[aria-sort]") ? box().querySelector("th[aria-sort]").getAttribute("aria-sort") : null]);
  }
  await typeIn('tr[data-account="@THREE@"]', "resubscribe", ["@FUTURE@"]);
  await until(() => state("@THREE@").state === "active", 5000);
  const reactivated = {order: order(), three: state("@THREE@")};
  box().querySelector('[data-account="@THREE@"]').scrollIntoView({block: "center"});
  return {initial, escaped, saved, stored: {note: fresh.note, provider: fresh.provider, limit: fresh.limit, autorenew: fresh.autorenew}, cellError: error, sorts, reactivated, page: wide(), violations: window.e2eViolations || null};
})()"""


def probe(ids: dict[str, str], future: str) -> str:
    names = {"@HELPERS@": base.HELPERS, "@READ@": res.READ, "@KIT@": acc.KIT, "@FUTURE@": future, **ids}
    template = INLINE
    for key, value in names.items():
        template = template.replace(key, value)
    return template


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAccountsInline(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        HubCase.setUp(self)
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.start = now - now % 60 - w4.ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(index) for index in range(w4.ROWS)]), encoding="utf-8")
        tokens = [
            {"t": now - 60, "agent": "Skills", "model": "claude-opus-5-5", "input": 40, "output": 2, "cache_read": 0, "cache_write": 0, "account": EMAIL},
            {"t": now - 60, "agent": "Stage", "model": "claude-opus-5-5", "input": 995, "output": 0, "cache_read": 0, "cache_write": 0, "account": "two@example.org"},
        ]
        (folder / "tokens.jsonl").write_text(self.jsonl(tokens), encoding="utf-8")
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / accounts.SESSION_ACCOUNTS).write_text(json.dumps({"session": "s1", "email": EMAIL}) + "\n", encoding="utf-8")
        today = datetime.date.today()
        reset = {"day": (datetime.datetime.now().isoweekday() % 7 + 3) % 7, "time": "12:00"}
        stored = {"provider": "Anthropic", "reset": reset, "autorenew": True, "limit": 1000, "note": "seat"}
        ledger = self.httpd.hub.accounts.ledger
        rows = (("ONE", EMAIL, ""), ("TWO", "two@example.org", ""), ("THREE", "three@example.org", (today - datetime.timedelta(days=2)).isoformat()))
        self.ids = {f"@{name}@": ledger.add(accounts.valid_account({**stored, "email": email, "resubscribe": date, "autorenew": date == ""}))["id"] for name, email, date in rows}
        self.future = (today + datetime.timedelta(days=30)).isoformat()
        self.base = f"http://{self.host}/"

    def steps(self, browser: str) -> list[dict]:
        width, height = base.WIDTHS[0]
        return [{"width": width, "height": height, "url": f"{self.base}?{width}#resources", "wait": 1200, "probe": probe(self.ids, self.future), "shot": f"{OUT / f'{browser}-{width}'}-accounts-inline.png"}]

    def check(self, data: dict) -> None:
        (found,) = data["results"]
        one, two, three = self.ids["@ONE@"], self.ids["@TWO@"], self.ids["@THREE@"]
        self.assertNotIn("error", found, found)
        initial = found["initial"]
        self.assertEqual(initial["order"], [one, two, three])
        self.assertEqual([(entry["state"], entry["icon"], entry["grey"]) for entry in initial["states"]], [("active", "✓", False), ("exhausted", "⏳", False), ("inactive", "✗", True)])
        self.assertTrue(initial["states"][1]["title"].startswith("Exhausted: "), initial["states"][1])
        self.assertTrue(initial["states"][2]["title"].startswith("Inactive: the resubscribe date"), initial["states"][2])
        self.assertEqual((initial["head"], initial["pencils"]), ("Active", 0))
        self.assertEqual(found["escaped"], "seat")
        self.assertTrue(found["saved"])
        self.assertEqual(found["stored"], {"note": "edited inline", "provider": "Anthropic", "limit": 1000, "autorenew": True})
        self.assertEqual(found["cellError"], "limit must be empty or a whole number of tokens")
        (asc, asc_sort), (desc, desc_sort), (default, default_sort) = found["sorts"]
        self.assertEqual((asc, desc, default), ([one, three, two], [two, three, one], [one, two, three]))
        self.assertEqual((asc_sort, desc_sort, default_sort), ("ascending", "descending", None))
        self.assertEqual(found["reactivated"]["order"], [one, three, two])
        self.assertEqual((found["reactivated"]["three"]["icon"], found["reactivated"]["three"]["grey"]), ("✓", False))
        self.assertEqual(found["page"], {"wide": False})
        self.assertEqual(w4.quiet(found["violations"]), [])
        stored = {account["email"]: account for account in self.httpd.hub.accounts.ledger.listed()}
        self.assertEqual((stored[EMAIL]["note"], stored["three@example.org"]["resubscribe"]), ("edited inline", self.future))

    def test_chromium_edits_cells_inline_shows_the_active_icons_and_moves_a_reactivated_account_up(self):
        data = self.drive(self.steps("chromium"), None, init=w4.GUARD)
        (OUT / "chromium-accounts-inline.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data)


if __name__ == "__main__":
    unittest.main()
