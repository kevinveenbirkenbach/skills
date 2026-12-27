from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import hub_e2e_rows as rows
from hub_e2e_browser import needs_chromium

ADDRESS = "https://example.org/runs/7"
LINKED = """(async () => {@HELPERS@@ROWS@
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const opened = [];
  window.addEventListener("click", (event) => {
    const link = event.target.closest("a.url-link");
    if (link) {
      opened.push([link.getAttribute("href"), link.target, link.rel]);
    }
  }, true);
  const prevented = [];
  const real = Event.prototype.preventDefault;
  Event.prototype.preventDefault = function () {
    if (this.type === "click" && this.target.closest("a.url-link")) {
      prevented.push(this.target.textContent);
    }
    real.call(this);
  };
  const state = () => all("#main [aria-expanded], #main [aria-selected], #main [aria-pressed]").map((node) => [node.getAttribute("aria-expanded"), node.getAttribute("aria-selected"), node.getAttribute("aria-pressed")].join()).join("|");
  const links = (root) => (root ? all("a.url-link", root).filter((node) => node.getAttribute("href") === "@ADDRESS@") : []);
  const pressed = async (link) => {
    const [before, had] = [state(), opened.length];
    link.click();
    await sleep(150);
    return {way: opened.slice(had), prevented: prevented.splice(0).length, same: before === state()};
  };
  const mine = (selector) => all(selector).find((node) => links(node).length);
  const found = {};
  for (const view of @VIEWS@) {
    await rowView(view);
    await sleep(400);
    if (view === "timeline") {
      const mark = await until(() => all("#main .rows-mark").find((node) => node.dataset.mark.split("\\u0001").some((key) => key.split("/")[0] === "@KEY@")), 12000);
      mark.click();
      await sleep(300);
    }
    const closed = await until(() => mine("#main [data-stop]"), 5000);
    if (!closed) {
      return {error: `${view}: no link in a closed entry`};
    }
    found[view] = {closed: await pressed(links(closed)[0])};
    if (view === "grouped") {
      closed.querySelector(":scope > .row-head > .count").click();
      await sleep(300);
    }
    const row = () => mine("#main [data-stop][data-row]");
    const turned = async () => {
      if (view !== "cards") {
        row().querySelector("time").click();
        await sleep(300);
      }
    };
    await turned();
    const whole = await until(() => mine("#main .row-whole, #main .row-pane, #main .row-card"), 5000);
    found[view].opened = whole ? await pressed(links(whole)[0]) : null;
    await turned();
  }
  return found;
})()"""


@needs_chromium
class TestRowsLinks(base.OrchestratorE2ECase):
    def checked(self, name: str, key: str) -> None:
        route, _ = rows.PAGES[name]
        probe = LINKED.replace("@HELPERS@", base.HELPERS).replace("@ROWS@", rows.ROWS_JS).replace("@VIEWS@", json.dumps(rows.VIEWS)).replace("@ADDRESS@", ADDRESS).replace("@KEY@", key)
        data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?links{route}", "wait": 1500, "probe": probe, "shot": self.shot(f"1366-rows-links-{name}")}], None)
        self.assertEqual(data["errors"], [], data)
        (found,) = data["results"]
        self.assertNotIn("error", found, found)
        for view in rows.VIEWS:
            for part in ("closed", "opened"):
                with self.subTest(page=name, view=view, part=part):
                    self.assertEqual(found[view][part], {"way": [[ADDRESS, "_blank", "noopener noreferrer"]], "prevented": 0, "same": True}, found[view])

    def test_chromium_an_address_in_an_entry_is_a_link_in_all_six_views_and_leaves_the_entry_as_it_is(self):
        ts = int(time.time()) - 0.75
        self.write_council({"news.jsonl": self.jsonl([{"ts": ts, "from": "Mail", "to": [], "text": f"red again, see {ADDRESS}.", "class": "newsletter", "v": 2}])})
        self.checked("stream", str(ts))
        audit = self.httpd.hub.audit
        audit.append("rule.add", "Mail", f"see {ADDRESS}", {"why": ADDRESS})
        self.checked("audit", str(audit.rows()[-1]["seq"]))


if __name__ == "__main__":
    unittest.main()
