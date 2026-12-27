from __future__ import annotations

import json
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_review_e2e as matched
from hub_case import HubCase
from hub_support import iso

OUT = base.OUT / "match-card-layout-shots"
CHROMIUM = shutil.which("chromium")
FIREFOX = shutil.which("firefox")
TITLE = "feat(hub): regroup the match card head"
MESSAGE = (
    TITLE
    + "\n\n"
    + "\n".join(
        f"Body line {number}: why the head regroups into a bar of three groups."
        for number in range(1, 31)
    )
)
SCORE = "🎯 92 💥 4 💸 100 🏆 88"
OPTIONS = [
    {
        "label": "Two columns with a header bar",
        "description": "A slim bar on top with who, kind, states, gate, score and age, below it the content and a facts column.",
    },
    {
        "label": "One stretched column",
        "description": "Every field in one long column; long lines and more scrolling on a wide screen.",
    },
    {"label": "Facts only on demand", "description": ""},
]
WIDE = 1100
STACKED = (1000, 800)
SLACK = 1
COMMIT_FIELDS = {
    "name",
    "age",
    "kind",
    "gate",
    "ring",
    "fix",
    "break",
    "branch",
    "repo",
    "worktree",
    "rules",
    "audit",
    "title",
    "message",
    "parent",
}
DECISION_FIELDS = {"name", "age", "kind", "title", "options"}
LAYOUT = """
  const full = () => document.querySelector("#main .match-stack").dataset.full;
  const toggle = () => card() && card().querySelector(".match-size");
  const sized = async (want, id) => {
    for (let click = 0; click < 3 && full() !== want; click += 1) {
      const before = toggle().dataset.mode;
      toggle().click();
      await until(() => card() && card().dataset.card === id && toggle() && toggle().dataset.mode !== before, 4000);
    }
  };
  const box = (node) => node.getBoundingClientRect();
  const shown = (node) => Boolean(node) && node.getClientRects().length > 0 && getComputedStyle(node).visibility !== "hidden";
  const label = (node) => [node.classList[0] || node.tagName, node.dataset.place || node.dataset.metric || ""].filter(Boolean).join(":");
  const hit = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
  const FIELDS = {
    name: ".match-bar .match-name", age: ".match-bar .match-age", kind: ".match-bar .match-kind", gate: ".match-bar .states .pill[data-tone='ok']",
    ring: ".match-score .score-ring", fix: ".match-score .match-metric[data-metric='fix']", break: ".match-score .match-metric[data-metric='break']",
    branch: ".match-where[data-place='branch']", repo: ".match-where[data-place='repo']", worktree: ".match-where[data-place='worktree']",
    rules: ".match-where[data-place='rules']", audit: ".match-audit", title: ".match-title", message: ".commit-message", parent: ".commit-parent",
    reason: ".match-reason", options: ".match-options",
  };
  const measure = () => {
    const front = card();
    const head = front.querySelector(".match-head");
    const bar = head.querySelector(".match-bar");
    const place = front.querySelector(".match-place");
    const facts = front.querySelector(".match-facts");
    const message = front.querySelector(".commit-message");
    const groups = [".match-who", ".states", ".match-score"].map((selector) => bar.querySelector(`:scope > ${selector}`)).filter(Boolean);
    const leaves = [...groups.flatMap((group) => (group.matches(".states") ? [...group.children] : [group])), ...bar.querySelectorAll(":scope > .match-tools > *"), ...bar.querySelectorAll(".score-detail")];
    const parts = (full() === "true" ? [...leaves, facts, body()] : [...leaves, ...(place ? [...place.children] : []), ...[...head.children].filter((node) => !node.matches(".match-bar, .match-place"))]).filter(shown);
    const overlaps = [];
    parts.forEach((one, index) => parts.slice(index + 1).forEach((other) => {
      if (!one.contains(other) && !other.contains(one) && hit(box(one), box(other))) {
        overlaps.push(`${label(one)} x ${label(other)}`);
      }
    }));
    const [who, states, score] = groups.map(box);
    return {
      card: front.dataset.card, full: full(), view: [innerWidth, innerHeight],
      fields: Object.entries(FIELDS).filter(([, selector]) => shown(front.querySelector(selector))).map(([key]) => key),
      groups: groups.map((group) => group.classList[0]), overlaps,
      row: Boolean(score) && [states, score].every((part) => part.top < who.bottom && part.bottom > who.top) && who.right <= states.left && states.right <= score.left,
      placeOrder: place ? [...place.children].map((chip) => chip.dataset.place || chip.classList[1]) : [],
      placeUnder: Boolean(place) && full() !== "true" && box(place).top >= Math.max(...groups.map((group) => box(group).bottom)) - 1,
      tools: [...bar.querySelectorAll(":scope > .match-tools > *")].map((node) => node.classList[node.classList.length - 1]),
      ring: (front.querySelector(".score-ring") || {dataset: {}}).dataset.overall ?? null, dashes: all(".score-ring-value", front).filter((node) => text(node) === "–").length,
      choices: all(".match-options .option:not(.other)", front).map((option) => ({cut: option.scrollWidth > option.clientWidth + 1 || [...option.children].some((part) => part.scrollWidth > part.clientWidth + 1), described: all("span", option).filter(shown).map(text).join(" ")})),
      inner: message ? message.scrollHeight - message.clientHeight : null,
      subject: front.textContent.split("@TITLE@").length - 1,
      side: facts ? (box(facts).left >= box(body()).right - 1 ? "right" : box(facts).bottom <= box(body()).top + 1 ? "above" : "overlap") : null,
      wide: document.documentElement.scrollWidth > innerWidth + 1,
    };
  };
"""
SHOW = """(async () => {@HELPERS@@CARD@@LAYOUT@
  await screenShown(8000);
  if (!(await pick("@ID@"))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  await sized("@FULL@", "@ID@");
  await sleep(700);
  return measure();
})()"""


LONG_LENGTH = 600
LONG_VIEWS = ((1366, 768), (1920, 1080))
LONG_TEXTS = {
    "unbroken": "x" * LONG_LENGTH,
    "spaced": " ".join(["wrapping"] * (LONG_LENGTH // 9 + 1))[:LONG_LENGTH],
}
SPILL = """(async () => {@HELPERS@@CARD@@LAYOUT@
  await screenShown(8000);
  if (!(await pick("@ID@"))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  await sized("@FULL@", "@ID@");
  await sleep(700);
  const front = card();
  const edge = box(front).right;
  const scroller = front.querySelector(".match-body");
  return {
    card: front.dataset.card, full: full(), view: [innerWidth, innerHeight],
    spilled: [...front.querySelectorAll("*")].filter(shown).filter((node) => box(node).right > edge + 1).map(label),
    sideways: front.scrollWidth > front.clientWidth + 1 || scroller.scrollWidth > scroller.clientWidth + 1 || document.documentElement.scrollWidth > innerWidth + 1,
    shown: front.textContent.includes("@TEXT@"),
  };
})()"""


def claim_of(since: float) -> dict:
    """Args:
        since: when the Skills agent's claim began, in epoch seconds.

    Returns:
        The council files of one live agent working on match.
    """
    return {
        "work/s1/claim.json": {
            "office": "work/s1",
            "session": "s1",
            "runtime": "claude",
            "name": "Skills",
            "since": iso(since),
            "beat": time.time(),
            "work": "match",
        }
    }


def diff_of() -> list[dict]:
    """Returns:
        The one-file diff every card of this module carries.
    """
    return [
        {
            "path": "src/app.py",
            "status": "M",
            "mode": "100644",
            "additions": 1,
            "deletions": 0,
            "patch": matched.patch(40),
            "note": "",
        }
    ]


def probe(template: str, **values: str) -> str:
    """Args:
        template: SHOW.
        values: what its @NAME@ marks stand for.

    Returns:
        The probe with the shared helpers and the values filled in.
    """
    found = (
        template.replace("@HELPERS@", base.HELPERS)
        .replace("@CARD@", matched.CARD)
        .replace("@LAYOUT@", LAYOUT)
        .replace("@TITLE@", TITLE)
    )
    for key, value in values.items():
        found = found.replace(f"@{key}@", value)
    return found


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestMatchCardLayout(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.write_council(claim_of(time.time() - 3 * 86400 - 60))
        arguments = {
            **self.arguments(
                TITLE, "", self.page("layout.html", "<!doctype html><title>l</title>")
            ),
            "message": MESSAGE,
            "score": SCORE,
            "agent": "Skills",
            "diff": diff_of(),
        }
        reviewed = self.tool("review_request", arguments)
        self.assertFalse(reviewed["isError"], reviewed)
        decided = self.tool(
            "decision_request",
            {
                "question": "Which layout fits the full-size card?",
                "options": OPTIONS,
                "agent": "Skills",
                "recommended": OPTIONS[0]["label"],
            },
        )
        self.assertFalse(decided["isError"], decided)
        self.ids = {
            "commit": f"review:{reviewed['structuredContent']['id']}",
            "decision": f"decision:{decided['structuredContent']['id']}",
        }
        self.base = f"http://{self.host}/"

    def steps(self, browser: str) -> list[dict]:
        OUT.mkdir(parents=True, exist_ok=True)
        steps = []
        for width, height in (*base.WIDTHS, STACKED):
            at = {"width": width, "height": height}
            sizes = ("true",) if (width, height) == STACKED else ("false", "true")
            first = True
            for size in sizes:
                for kind in ("commit", "decision"):
                    shot = (
                        OUT
                        / f"{browser}-{width}-{kind}-{'full' if size == 'true' else 'normal'}.png"
                    )
                    steps.append(
                        {
                            **at,
                            "url": f"{self.base}?{browser}-{width}#tasks/match"
                            if first
                            else None,
                            "wait": 1500 if first else 0,
                            "probe": probe(SHOW, ID=self.ids[kind], FULL=size),
                            "shot": str(shot),
                        }
                    )
                    first = False
            steps.append(
                {
                    **at,
                    "url": None,
                    "wait": 0,
                    "probe": probe(SHOW, ID=self.ids["commit"], FULL="false"),
                    "shot": None,
                }
            )
        return steps

    def check(self, data: dict) -> None:
        self.assertEqual(
            [error for error in data["errors"] if "/favicon.ico" not in error], []
        )
        found = list(data["results"])
        for result in found:
            self.assertNotIn("error", result, result)
        normal = {
            (tuple(result["view"]), result["card"]): result
            for result in found
            if result["full"] == "false"
        }
        for result in found:
            width = result["view"][0]
            kind = "commit" if result["card"] == self.ids["commit"] else "decision"
            with self.subTest(width=width, kind=kind, full=result["full"]):
                self.check_shared(result)
                if kind == "commit":
                    self.check_commit(result)
                else:
                    self.check_decision(result)
                if result["full"] == "true":
                    self.check_full(result, kind, width, normal)
                else:
                    self.check_normal(result, kind, width)

    def check_shared(self, result: dict) -> None:
        self.assertEqual(
            (result["overlaps"], result["wide"], result["dashes"]),
            ([], False, 0),
            result,
        )
        self.assertTrue(all(not choice["cut"] for choice in result["choices"]), result)

    def check_commit(self, result: dict) -> None:
        self.assertEqual(
            result["groups"], ["match-who", "states", "match-score"], result
        )
        self.assertEqual(result["ring"], "88", result)
        self.assertEqual(result["subject"], 1, result)
        self.assertTrue(COMMIT_FIELDS <= set(result["fields"]), result)

    def check_decision(self, result: dict) -> None:
        self.assertEqual(
            (result["groups"], result["ring"]),
            (["match-who", "states"], None),
            result,
        )
        self.assertEqual(
            [choice["described"] for choice in result["choices"]],
            [option["description"] for option in OPTIONS],
            result,
        )
        self.assertTrue(DECISION_FIELDS <= set(result["fields"]), result)
        self.assertNotIn("ring", result["fields"], result)

    def check_full(self, result: dict, kind: str, width: int, normal: dict) -> None:
        self.assertEqual(result["side"], "right" if width > WIDE else "above", result)
        if kind == "commit":
            self.assertLessEqual(result["inner"], SLACK, result)
        twin = normal.get((tuple(result["view"]), result["card"]))
        if twin:
            self.assertEqual(
                set(twin["fields"]) - set(result["fields"]), set(), (twin, result)
            )

    def check_normal(self, result: dict, kind: str, width: int) -> None:
        self.assertEqual(result["placeUnder"], kind == "commit", result)
        if kind == "commit":
            self.assertEqual(
                result["placeOrder"], ["branch", "repo", "worktree", "rules"], result
            )
            self.assertEqual(
                result["tools"], ["match-size", "match-veil", "match-audit"], result
            )
            if width > WIDE:
                self.assertTrue(result["row"], result)

    def test_chromium_the_card_head_groups_its_fields_and_full_size_shows_every_one_beside_the_content(
        self,
    ):
        data = self.drive(self.steps("chromium"), None)
        (OUT / "chromium-match-card-layout.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8"
        )
        self.check(data)

    @unittest.skipUnless(FIREFOX, "no Firefox")
    def test_firefox_the_card_head_groups_its_fields_and_full_size_shows_every_one_beside_the_content(
        self,
    ):
        data = self.drive(
            self.steps("firefox"),
            None,
            "bidi.mjs",
            FIREFOX,
        )
        (OUT / "firefox-match-card-layout.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8"
        )
        self.check(data)


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestMatchCardLongMessage(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.write_council(claim_of(time.time() - 60))
        self.cards = {}
        for kind, text in LONG_TEXTS.items():
            reviewed = self.tool(
                "review_request",
                {
                    **self.arguments(
                        text[:200],
                        "",
                        self.page(f"{kind}.html", "<!doctype html><title>l</title>"),
                    ),
                    **self.branched(f"feature/{text[:120].replace(' ', '-')}"),
                    "message": f"{text}\n\n{text}",
                    "score": SCORE,
                    "agent": "Skills",
                    "diff": diff_of(),
                },
            )
            self.assertFalse(reviewed["isError"], reviewed)
            self.cards[kind] = f"review:{reviewed['structuredContent']['id']}"
        self.base = f"http://{self.host}/"

    def test_chromium_a_long_message_stays_inside_the_card_at_every_size(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = []
        for width, height in LONG_VIEWS:
            first = True
            for size in ("false", "true"):
                for kind, text in LONG_TEXTS.items():
                    steps.append(
                        {
                            "width": width,
                            "height": height,
                            "url": f"{self.base}?long-{width}#tasks/match"
                            if first
                            else None,
                            "wait": 1500 if first else 0,
                            "probe": probe(
                                SPILL,
                                ID=self.cards[kind],
                                FULL=size,
                                TEXT=text,
                            ),
                            "shot": str(
                                OUT
                                / f"chromium-{width}-long-{kind}-{'full' if size == 'true' else 'normal'}.png"
                            ),
                        }
                    )
                    first = False
        data = self.drive(steps, None)
        (OUT / "chromium-match-long-message.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8"
        )
        self.assertEqual(
            [error for error in data["errors"] if "/favicon.ico" not in error], []
        )
        self.assertEqual(len(data["results"]), len(steps))
        for result in data["results"]:
            self.assertNotIn("error", result, result)
            with self.subTest(view=result["view"], full=result["full"]):
                self.assertEqual(result["spilled"], [], result)
                self.assertFalse(result["sideways"], result)
                self.assertTrue(result["shown"], result)


if __name__ == "__main__":
    unittest.main()
