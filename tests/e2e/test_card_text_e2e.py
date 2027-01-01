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

OUT = shots("hub-499-card-text-shots")
ADDRESSES = ["https://store.lab.example/", "https://slides.lab.example/de/sme/", "https://slides.lab.example/de/small-business/", "https://security.lab.example/de/"]
QUESTION = f"""The lab is up to date. You can look at everything on your laptop now.

NEW IN THE LAB (28 December, about 13:30 UTC)
1. Shop: a new design with sky and weather, four steps and a search in your own words. {ADDRESSES[0]}
2. Slides for companies: the beaver of stars and the wall of tiles. {ADDRESSES[1]}
3. Slides for small businesses: in the same style. {ADDRESSES[2]}
4. Security page: a new start page with a sample result. {ADDRESSES[3]}

GOOD TO KNOW
1. The shop is behind the login. Only administrators of the lab get in.
2. The button for experts still shows the old list of programs.
   - it stays until the next version
   - nothing of the old list is lost

3. The horizon is a flat strip still.
4. There is no business plan yet, see /home/k/repositories/lab/notes/what-comes-after-the-release.md.

FROM NOW ON
Every visible change that is ready comes as an update in the background.

What do you want to tell me?"""
OPTIONS = [{"label": "I cannot open the shop", "description": "Then you get the steps, see /srv/lab/login.md."}, {"label": "Seen, go on", "description": "Nothing is published by that, see [the pictures](https://pictures.lab.example/a/b)."}]
PROBE = """(async () => {@HELPERS@
  const root = await until(() => document.querySelector(@ROOT@), 10000);
  if (!root) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  window.addEventListener("click", (event) => event.target.closest("a") && event.preventDefault(), true);
  const inOption = root.querySelector("button.option a.path-link");
  inOption.click();
  const named = root.querySelector("button.option .card-link");
  named.querySelector("a").click();
  await rest();
  const box = root.getBoundingClientRect();
  const weight = (selector) => Number(getComputedStyle(root.querySelector(selector)).fontWeight);
  const marker = root.querySelector(".card-text li").getBoundingClientRect();
  return {
    heads: all(".card-text > h3", root).map(text), points: all(".card-text > ol", root).map((list) => list.children.length),
    links: all("a.url-link", root).map((link) => link.getAttribute("href")), files: all("a.path-link", root).map((link) => link.getAttribute("href")),
    pressed: all("button.option", root).map((node) => node.getAttribute("aria-pressed")),
    named: text(named), marks: root.textContent.includes("U+"), weights: [weight(".match-title"), weight(".card-text > p")],
    deeper: all(".card-text li > ul > li", root).map((node) => node.getBoundingClientRect().left > marker.left + 8),
    indented: marker.left > root.querySelector(".card-text > h3").getBoundingClientRect().left,
    inside: all(".card-text, .card-text *", root).every((node) => node.getBoundingClientRect().right <= box.right + 1),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""

REASON = """Merge the release, step 2 of 2.

Ten tests are red, you decided to go on.

NOT PROVEN
- the browser tests of n8n, part 2
- Nextcloud, parts 3 and 6

The row waits up to 24 hours for step 1."""
LONG = "Merge the release.\n\n" + "\n\n".join(f"Paragraph {number} of a long text." for number in range(40))
LONG_PROBE = """(async () => {@HELPERS@
  const card = await until(() => document.querySelector('#main .match-card[data-card^="operator:operator/ship"]'), 10000);
  await rest();
  const reason = card.querySelector(".match-reasons");
  const [box, words] = [card.querySelector(".match-command-head"), reason].map((node) => node.getBoundingClientRect());
  return {near: box.top > words.top && box.top - words.top < innerHeight / 3, scrolls: reason.scrollHeight > reason.clientHeight};
})()"""
REASON_PROBE = """(async () => {@HELPERS@
  const root = await until(() => document.querySelector(@ROOT@), 10000);
  if (!root) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const body = root.querySelector(".card-text");
  return {
    heads: all("h3", body).map(text), points: all("ul > li", body).map(text), paragraphs: all("p", body).map(text), marks: root.textContent.includes("U+"),
    inside: all("*", body).every((node) => node.getBoundingClientRect().right <= root.getBoundingClientRect().right + 1), wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@needs_chromium
class TestCardText(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def test_chromium_draws_a_long_question_as_headings_and_points_whose_addresses_and_files_open(self):
        result = self.tool("decision_request", {"question": QUESTION, "options": OPTIONS, "agent": "EOC", "recommended": ""})
        self.assertFalse(result["isError"], result)
        root = json.dumps(f'#main .match-card.front[data-card="decision:{result["structuredContent"]["id"]}"]')
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@ROOT@", root)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?text-{width}#tasks/match", "probe": probe, "shot": str(OUT / f"chromium-card-text-{width}.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        self.assertEqual(len(data["results"]), len(steps), data)
        for found in data["results"]:
            with self.subTest(found=found):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["heads"], found["points"]), (["NEW IN THE LAB (28 December, about 13:30 UTC)", "GOOD TO KNOW", "FROM NOW ON"], [4, 4]))
                self.assertEqual(found["links"], [*ADDRESSES, "https://pictures.lab.example/a/b"])
                self.assertEqual(found["named"], "the pictures (pictures.lab.example)")
                self.assertEqual(found["files"], ["vscode://file/home/k/repositories/lab/notes/what-comes-after-the-release.md", "vscode://file/srv/lab/login.md"])
                self.assertEqual(found["pressed"], ["false", "false"])
                self.assertFalse(found["marks"])
                self.assertGreater(*found["weights"])
                self.assertEqual((found["indented"], found["deeper"]), (True, [True, True]))
                self.assertTrue(found["inside"])
                self.assertFalse(found["wide"])

    def test_chromium_draws_the_reason_of_a_command_with_its_paragraphs_and_points(self):
        row = {"title": "make ship", "workdir": "/repo", "description": REASON, "check": "manual", "status": "queued", "roles": {"EOC": "A"}}
        self.write_council({"rasci.json": {"operator/ship": row}})
        places = {"tasks/match": '#main .match-card[data-card^="operator:operator/ship"]', "tasks/operator": "#main .inbox-list > li:has(.reason)"}
        steps = [
            {"width": width, "height": height, "url": f"http://localhost:{self.port}/?reason-{width}#{place}", "probe": REASON_PROBE.replace("@HELPERS@", base.HELPERS).replace("@ROOT@", json.dumps(root)),
             "shot": str(OUT / f"chromium-reason-{place.replace('/', '-')}-{width}.png")}
            for width, height in base.WIDTHS for place, root in places.items()
        ]
        data = self.drive(steps, None)
        self.assertEqual(len(data["results"]), len(steps), data)
        for step, found in zip(steps, data["results"], strict=True):
            with self.subTest(url=step["url"], found=found):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["heads"], found["points"]), (["NOT PROVEN"], ["the browser tests of n8n, part 2", "Nextcloud, parts 3 and 6"]))
                self.assertEqual(found["paragraphs"][-1], "The row waits up to 24 hours for step 1.")
                self.assertEqual((found["marks"], found["inside"], found["wide"]), (False, True, False))

    def test_chromium_scrolls_a_long_reason_in_a_box_so_the_command_follows_close_behind(self):
        row = {"title": "make ship", "workdir": "/repo", "description": LONG, "check": "manual", "status": "queued", "roles": {"EOC": "A"}}
        self.write_council({"rasci.json": {"operator/ship": row}})
        probe = LONG_PROBE.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?long-{width}#tasks/match", "probe": probe, "shot": str(OUT / f"chromium-reason-long-{width}.png")} for width, height in base.WIDTHS]
        self.assertEqual(self.drive(steps, None)["results"], [{"near": True, "scrolls": True}] * len(steps))


if __name__ == "__main__":
    unittest.main()
