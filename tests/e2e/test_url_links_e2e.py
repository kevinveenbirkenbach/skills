from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-427-url-links-shots")
QUESTION = "Two things to check\n\nSign in at https://claude.ai/code with the same account.\nThen look at https://github.com/settings/installations, please."
OPTIONS = [{"label": "Checked, start", "description": "Starts them.\nThe list: https://claude.ai/code/sessions", "preview": "docs: https://code.claude.com/docs/en/web"},
           {"label": "Not there", "description": "Then it is missing."}]
ADDRESSES = ["https://claude.ai/code", "https://github.com/settings/installations", "https://claude.ai/code/sessions", "https://code.claude.com/docs/en/web"]
PROBE = """(async () => {@HELPERS@
  const root = await until(() => document.querySelector(@ROOT@), 10000);
  if (!root) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  const option = root.querySelector("button.option");
  option.focus();
  await sleep(300);
  const opened = [];
  window.addEventListener("click", (event) => {
    const link = event.target.closest("a.url-link");
    if (link) {
      opened.push([link.getAttribute("href"), event.defaultPrevented]);
      event.preventDefault();
    }
  }, true);
  const links = all("a.url-link", root);
  const pressed = () => all("button.option", root).map((node) => node.getAttribute("aria-pressed"));
  const before = pressed();
  links.forEach((link) => link.click());
  await sleep(300);
  const box = root.getBoundingClientRect();
  return {
    links: links.map((link) => link.getAttribute("href")),
    ways: [...new Set(links.map((link) => `${link.getAttribute("target")} ${link.getAttribute("rel")}`))],
    opened, before, after: pressed(), hash: location.hash,
    broken: root.textContent.includes("U+000A"),
    rows: all(@TITLE@, root).map((node) => Math.round(node.getBoundingClientRect().height / parseFloat(getComputedStyle(node).lineHeight))),
    inside: links.every((link) => link.getBoundingClientRect().right <= box.right + 1),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@needs_chromium
class TestUrlLinks(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        result = self.tool("decision_request", {"question": QUESTION, "options": OPTIONS, "agent": "EOC", "recommended": OPTIONS[0]["label"]})
        self.assertFalse(result["isError"], result)
        self.decision = result["structuredContent"]["id"]

    def step(self, size: tuple[int, int]) -> dict:
        card = f'#main .match-card.front[data-card="decision:{self.decision}"]'
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@ROOT@", json.dumps(card)).replace("@TITLE@", json.dumps(".match-title"))
        return {"width": size[0], "height": size[1], "url": f"http://localhost:{self.port}/?match-{size[0]}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-match-{size[0]}.png")}

    def test_chromium_opens_every_address_of_a_decision_in_a_new_tab_and_leaves_the_card_as_it_was(self):
        steps = [self.step(size) for size in base.WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-url-links.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(len(data["results"]), len(steps), data)
        for found in data["results"]:
            with self.subTest(found=found):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["links"], ADDRESSES)
                self.assertEqual(found["ways"], ["_blank noopener noreferrer"])
                self.assertEqual(found["opened"], [[address, False] for address in ADDRESSES])
                self.assertEqual((found["before"], found["after"]), (["false", "false"],) * 2)
                self.assertEqual(found["hash"], "#tasks/match")
                self.assertFalse(found["broken"])
                self.assertGreaterEqual(found["rows"][0], 4)
                self.assertTrue(found["inside"])
                self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
