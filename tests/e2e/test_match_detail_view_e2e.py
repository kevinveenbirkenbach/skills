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
import test_match_card_layout_e2e as layout
import test_match_review_e2e as matched
from hub_case import HubCase

OUT = base.OUT / "match-detail-view-shots"
CHROMIUM = shutil.which("chromium")
QUESTION = (
    "Which of the three head bar layouts should every Match card use from now on, "
    "given that the avatar sits inside the bar, the size button cycles three modes, "
    "the eye and Audit share one tool group, and narrow cards wrap the centre under the bar?"
)
OPTIONS = [
    {
        "label": "Three columns on one line with the tool group on the right, calm and symmetric on every card size",
        "description": "Who left, kind and states centred, the size button, the eye and Audit right.",
    },
    {"label": "Two lines, left aligned", "description": "Who and kind on the first line, the tools under them."},
    {"label": "One menu", "description": "Every tool behind one button."},
]
DECIDED = 12
COMING = 12
SLACK = 2
DETAIL = """
  const stack = () => document.querySelector("#main .match-stack");
  const full = () => stack().dataset.full;
  const size = () => card() && card().querySelector(".match-size");
  const box = (node) => node.getBoundingClientRect();
  const shown = (node) => Boolean(node) && node.getClientRects().length > 0 && getComputedStyle(node).visibility !== "hidden";
  const hit = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
  const sized = async (want) => {
    for (let click = 0; click < 3 && full() !== want; click += 1) {
      const before = size().dataset.mode;
      size().click();
      await until(() => size() && size().dataset.mode !== before, 4000);
    }
    await sleep(600);
    return full() === want;
  };
  const tool = (node) => ["size", "veil", "audit"].find((name) => node.classList.contains(`match-${name}`)) || node.className;
  const look = () => {
    const front = card();
    const title = front.querySelector(".match-title");
    const style = getComputedStyle(title);
    const bar = front.querySelector(".match-bar");
    const tools = bar.querySelector(".match-tools");
    const buttons = [...tools.children];
    const states = bar.querySelector(".states");
    const who = bar.querySelector(".match-who");
    const list = front.querySelector(".match-options");
    const rows = all(".option:not(.other)", list);
    rows[1].setAttribute("aria-pressed", "true");
    const pressed = getComputedStyle(rows[1]);
    const picked = {border: pressed.borderTopWidth, colour: pressed.borderTopColor, ok: getComputedStyle(front).getPropertyValue("--ok").trim(), check: getComputedStyle(rows[1], "::after").content};
    rows[1].setAttribute("aria-pressed", "false");
    const avatar = bar.querySelector(".avatar");
    const [own, edge, line] = [box(front), box(avatar), box(bar)];
    return {
      full: full(), view: [innerWidth, innerHeight],
      title: {text: text(title), wide: title.scrollWidth > title.clientWidth + 1, ellipsis: style.textOverflow, wrap: style.whiteSpace, lines: Math.round(box(title).height / parseFloat(style.lineHeight))},
      tools: buttons.map(tool), sizes: buttons.map((one) => [Math.round(box(one).width), Math.round(box(one).height)]),
      centres: buttons.map((one) => Math.round(box(one).top + box(one).height / 2)), barCentre: Math.round(line.top + line.height / 2), rowCentre: Math.round(box(who).top + box(who).height / 2),
      toolsRight: Math.round(box(tools).right), barRight: Math.round(line.right - parseFloat(getComputedStyle(bar).paddingRight)),
      avatar: {inside: edge.top >= own.top - 0.5 && edge.left >= own.left - 0.5, size: Math.round(edge.width)},
      overlap: hit(box(tools), box(states)) || hit(box(tools), box(who)),
      rows: rows.map((row) => {
        const label = row.querySelector(":scope > strong");
        return {width: Math.round(box(row).width), wrap: getComputedStyle(row).whiteSpace, cut: getComputedStyle(label).textOverflow === "ellipsis" || label.scrollWidth > label.clientWidth + 1,
          lines: Math.round(box(label).height / parseFloat(getComputedStyle(label).lineHeight)), described: shown(row.querySelector(":scope > span")),
          number: text(row.querySelector(".option-mark kbd")), marks: [".mark-off", ".mark-on"].map((mark) => shown(row.querySelector(mark))), star: getComputedStyle(label, "::after").content};
      }),
      listWidth: Math.round(box(list).width), picked, sticky: getComputedStyle(list).position,
      wide: document.documentElement.scrollWidth > innerWidth + 1,
    };
  };
  const stripLook = () => {
    const strip = document.querySelector("#main .match-deck-strip");
    const area = document.querySelector("#main .graph.tasks.match");
    const pad = getComputedStyle(area);
    const edge = box(strip);
    const room = box(area);
    const tokens = all(".match-deck-token", strip).map((token) => {
      const side = token.closest(".match-deck-side");
      const [own, wall] = [box(token), side ? box(side) : edge];
      const seen = own.right > wall.left && own.left < wall.right && own.bottom > wall.top && own.top < wall.bottom;
      const whole = [own.left >= wall.left - 0.5, own.right <= wall.right + 0.5, own.top >= wall.top - 0.5, own.bottom <= wall.bottom + 0.5, own.left >= edge.left - 0.5, own.right <= edge.right + 0.5].every(Boolean);
      return {card: token.dataset.card, side: side ? side.dataset.side : "now", x: own.left + own.width / 2, seen, whole};
    });
    return {edge: [edge.left, edge.right], area: [room.left + parseFloat(pad.paddingLeft), room.right - parseFloat(pad.paddingRight)], centre: edge.left + edge.width / 2, tokens, wide: document.documentElement.scrollWidth > innerWidth + 1};
  };
"""
SHOW = """(async () => {@HELPERS@@CARD@@DETAIL@
  await screenShown(8000);
  if (!(await pick("@ID@"))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  if (!(await sized("@FULL@"))) {
    return {error: `size stuck at ${full()}`};
  }
  return look();
})()"""
WALK = """(async () => {@HELPERS@@CARD@@DETAIL@
  await screenShown(8000);
  if (!(await until(() => card() && document.querySelector("#main .match-deck-strip"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const decided = [];
  for (let step = 0; step < @DECIDED@; step += 1) {
    const id = card().dataset.card;
    await pressKey("d");
    if (!(await until(() => card() && card().dataset.card !== id && !card().dataset.fly, 4000))) {
      return {error: `${id} stayed in front`, decided};
    }
    decided.push(id);
    await sleep(250);
  }
  await sleep(1500);
  return {decided, strip: stripLook()};
})()"""
MEASURE = """(async () => {@HELPERS@@CARD@@DETAIL@
  await sleep(1200);
  return {strip: stripLook()};
})()"""


def probe(template: str, **values: str) -> str:
    """Args:
        template: SHOW, WALK or MEASURE.
        values: what its @NAME@ marks stand for.

    Returns:
        The probe with the shared helpers and the values filled in.
    """
    found = template.replace("@HELPERS@", base.HELPERS).replace("@CARD@", matched.CARD).replace("@DETAIL@", DETAIL)
    for key, value in values.items():
        found = found.replace(f"@{key}@", value)
    return found


def cut_tokens(strip: dict) -> list[dict]:
    """Args:
        strip: what stripLook() measured.

    Returns:
        The tokens that show but not whole.
    """
    return [token for token in strip["tokens"] if token["seen"] and not token["whole"]]


def seen_sides(strip: dict) -> dict[str, list[dict]]:
    """Args:
        strip: what stripLook() measured.

    Returns:
        The tokens that show, by side: done, now and coming.
    """
    seen = [token for token in strip["tokens"] if token["seen"]]
    return {side: [token for token in seen if token["side"] == side] for side in ("done", "now", "coming")}


def nearest_done(seen: dict[str, list[dict]]) -> str:
    """Args:
        seen: seen_sides().

    Returns:
        The card of the shown done token nearest the centre.
    """
    return max(seen["done"], key=lambda token: token["x"])["card"]


def in_order(seen: dict[str, list[dict]]) -> bool:
    """Args:
        seen: seen_sides().

    Returns:
        Whether every done token sits left of the current one and every coming token right of it.
    """
    now = seen["now"][0]["x"]
    return all(token["x"] < now for token in seen["done"]) and all(token["x"] > now for token in seen["coming"])


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestMatchDetailView(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.write_council(layout.claim_of(time.time() - 3600))
        self.base = f"http://{self.host}/"

    def decision(self, question: str, options: list[dict]) -> str:
        """Args:
            question: the decision's question.
            options: its options; the first one is recommended.

        Returns:
            The Match card id of the decision.
        """
        decided = self.tool("decision_request", {"question": question, "options": options, "agent": "Skills", "recommended": options[0]["label"]})
        self.assertFalse(decided["isError"], decided)
        return f"decision:{decided['structuredContent']['id']}"

    def check_view(self, found: dict) -> None:
        """Args:
            found: what look() measured on the long decision card in one size mode at one viewport.
        """
        self.assertNotIn("error", found, found)
        title = found["title"]
        self.assertEqual(title["text"], QUESTION, found)
        self.assertEqual((title["wide"], title["ellipsis"]), (False, "clip"), found)
        self.assertNotIn(title["wrap"], ("nowrap", "pre"), found)
        if found["full"] == "false":
            self.assertGreaterEqual(title["lines"], 2, found)
        self.assertEqual(found["tools"], ["size", "veil", "audit"], found)
        self.assertEqual(set(map(tuple, found["sizes"])), {(32, 32)}, found)
        self.assertLessEqual(max(found["centres"]) - min(found["centres"]), 1, found)
        self.assertLessEqual(abs(found["toolsRight"] - found["barRight"]), 1, found)
        self.assertEqual((found["avatar"]["inside"], found["avatar"]["size"]), (True, 32), found)
        self.assertFalse(found["overlap"], found)
        self.assertFalse(found["wide"], found)
        self.assertEqual(len(found["rows"]), len(OPTIONS), found)
        for row in found["rows"]:
            self.assertLessEqual(abs(row["width"] - found["listWidth"]), 1, found)
            self.assertEqual((row["wrap"], row["cut"], row["described"], row["marks"]), ("normal", False, True, [True, False]), found)
        self.assertEqual([row["number"] for row in found["rows"]], ["1", "2", "3"], found)
        self.assertEqual([row["star"] for row in found["rows"]], ['" ★"', "none", "none"], found)
        self.assertEqual((found["picked"]["border"], found["picked"]["check"]), ("2px", '"✓"'), found)
        self.assertNotEqual(found["sticky"], "sticky", found)

    def test_chromium_the_question_shows_whole_the_answers_stack_and_the_head_bar_groups_its_tools(self):
        long = self.decision(QUESTION, OPTIONS)
        self.decision("Short follow-up?", OPTIONS[1:])
        steps = []
        for width, height in ((1920, 1080), (1366, 768)):
            for full in ("false", "true"):
                steps.append({"width": width, "height": height, "url": f"{self.base}?detail-{width}-{full}#tasks/match", "wait": 1500,
                              "probe": probe(SHOW, ID=long, FULL=full), "shot": str(OUT / f"chromium-{width}-{'full' if full == 'true' else 'normal'}-detail.png")})
        steps.append({"width": 390, "height": 844, "url": f"{self.base}?detail-390#tasks/match", "wait": 1500, "probe": probe(SHOW, ID=long, FULL="false"), "shot": str(OUT / "chromium-390-normal-detail.png")})
        data = self.drive(steps, None)
        (OUT / "chromium-match-detail-view.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for step, found in zip(steps, data["results"], strict=True):
            with self.subTest(url=step["url"]):
                self.check_view(found)
                if found["view"][0] > 560:
                    self.assertLessEqual(abs(max(found["centres"]) - found["rowCentre"]), 2, found)
        self.assertEqual([found["full"] for found in data["results"]], ["false", "true", "false", "true", "false"])

    def check_strip(self, found: dict, decided: list[str], width: int) -> None:
        """Args:
            found: what stripLook() measured.
            decided: the cards decided in order, the newest last.
            width: the viewport width, for the message.
        """
        strip = found["strip"]
        self.assertFalse(strip["wide"], (width, strip))
        self.assertLessEqual(abs(strip["edge"][0] - strip["area"][0]), SLACK, (width, strip))
        self.assertLessEqual(abs(strip["edge"][1] - strip["area"][1]), SLACK, (width, strip))
        self.assertEqual(cut_tokens(strip), [], (width, strip))
        seen = seen_sides(strip)
        self.assertEqual(len(seen["now"]), 1, (width, strip))
        self.assertLessEqual(abs(seen["now"][0]["x"] - strip["centre"]), SLACK, (width, strip))
        self.assertTrue(seen["done"] and seen["coming"], (width, strip))
        self.assertEqual(nearest_done(seen), decided[-1], (width, strip))
        self.assertTrue(in_order(seen), (width, strip))

    def test_chromium_the_deck_strip_spans_the_match_area_and_never_shows_a_cut_token(self):
        for number in range(DECIDED + COMING + 1):
            self.decision(f"Strip card {number:02d}?", OPTIONS[1:])
        steps = [
            {"width": 1920, "height": 1080, "url": f"{self.base}?strip#tasks/match", "wait": 1500, "probe": probe(WALK, DECIDED=str(DECIDED)), "shot": str(OUT / "chromium-1920-strip.png")},
            {"width": 1366, "height": 768, "url": None, "wait": 0, "probe": probe(MEASURE), "shot": str(OUT / "chromium-1366-strip.png")},
            {"width": 390, "height": 844, "url": None, "wait": 0, "probe": probe(MEASURE), "shot": str(OUT / "chromium-390-strip.png")},
        ]
        data = self.drive(steps, None)
        (OUT / "chromium-match-detail-strip.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        walked, *rest = data["results"]
        self.assertNotIn("error", walked, walked)
        self.assertEqual(len(walked["decided"]), DECIDED, walked)
        for (width, _), found in zip(((1920, 1080), (1366, 768), (390, 844)), [walked, *rest], strict=True):
            with self.subTest(width=width):
                self.check_strip(found, walked["decided"], width)
        tokens = walked["strip"]["tokens"]
        self.assertEqual(sum(1 for token in tokens if token["side"] == "done" and token["seen"]), DECIDED, walked)
        phone = rest[-1]["strip"]["tokens"]
        self.assertTrue(any(not token["seen"] for token in phone if token["side"] == "done"), rest[-1])


if __name__ == "__main__":
    unittest.main()
