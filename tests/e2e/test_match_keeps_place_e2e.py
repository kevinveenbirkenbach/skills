from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import match_deck_kit as deck_kit
from _probe_files import source
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import ledger
from kvb_orchestrator.seen import OPERATOR, SEEN

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-keeps-place-shots")))
FILES = 46
FLIPS = 20
DRAWS_PER_FLIP = 2
SPY = """() => {
  const realAdd = EventTarget.prototype.addEventListener;
  const realRemove = EventTarget.prototype.removeEventListener;
  const capturing = (options) => options === true || Boolean(options && options.capture);
  window.__scrollLive = new Set();
  window.__realAdd = realAdd;
  EventTarget.prototype.addEventListener = function (type, listener, options) {
    if (type === "scroll" && this instanceof Element) {
      const entry = {target: this, listener, capture: capturing(options)};
      window.__scrollLive.add(entry);
      if (options && options.signal) {
        realAdd.call(options.signal, "abort", () => window.__scrollLive.delete(entry));
      }
    }
    return realAdd.call(this, type, listener, options);
  };
  EventTarget.prototype.removeEventListener = function (type, listener, options) {
    [...window.__scrollLive].filter((entry) => type === "scroll" && entry.target === this && entry.listener === listener && entry.capture === capturing(options)).forEach((entry) => window.__scrollLive.delete(entry));
    return realRemove.call(this, type, listener, options);
  };
  const realFetch = window.fetch;
  window.__posts = [];
  window.fetch = function (input, init) {
    if (init && init.method === "POST") {
      window.__posts.push(String(input));
    }
    return realFetch.apply(this, arguments);
  };
}"""
HEAD = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-deck .match-card.front");
  const stack = () => document.querySelector("#main .match-stack");
@WALK@
  const body = () => card().querySelector(".match-focus-body");
  const frame = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));
  const dots = () => all(".match-dot-row .match-dot", card()).slice(0, -1).map((dot) => [dot.dataset.verdict, dot.dataset.seen || ""]);
  const dotted = () => need("the seen marks on the dots", () => dots().every(([, seen]) => seen) && dots());
  const rows = () => all(".match-focus-row", card()).map((row) => row.dataset.verdict);
  if (!(await until(() => card() && card().dataset.card === "@CARD@", 8000))) {
    return {error: `front ${card() ? card().dataset.card : "none"}: ${text(document.getElementById("main")).slice(0, 300)}`};
  }
  const found = {};
"""
SCROLL = HEAD + """  const marker = () => {
    const shown = body();
    const line = shown.getBoundingClientRect().top + shown.querySelector(".match-dots").offsetHeight + 8;
    const heads = all(".match-focus-stream > [data-page]", shown).filter((node) => node.getBoundingClientRect().top <= line);
    const dot = all(".match-dot-row .match-dot", shown).findIndex((node) => node.getAttribute("aria-current") === "page");
    return {expected: heads.length ? Number(heads.at(-1).dataset.page) : 0, page: Number(card().dataset.page), dot, words: text(shown.querySelector(".match-page-words"))};
  };
  if (!(await turnTo("e", 0))) {
    return {error: "no file mode"};
  }
  await rest();
  window.__swaps = 0;
  new MutationObserver((changes) => changes.forEach((change) => change.addedNodes.forEach((node) => {
    if (node.nodeType === 1 && (node.matches(".match-card.front") || node.querySelector(".match-card.front"))) {
      window.__swaps += 1;
    }
  }))).observe(stack(), {childList: true, subtree: true});
  const article = card();
  const shown = body();
  const tops = [];
  window.__realAdd.call(shown, "scroll", () => tops.push(shown.scrollTop), {passive: true});
  let still = 0;
  let steps = 0;
  while (still < 5 && steps < 600) {
    const was = shown.scrollTop;
    shown.dispatchEvent(new WheelEvent("wheel", {deltaY: 240, bubbles: true, cancelable: true}));
    shown.scrollTop += 240;
    await painted(2);
    steps += 1;
    still = shown.scrollTop > was ? 0 : still + 1;
    if (steps === 40) {
      await frame();
      found.mid = marker();
    }
  }
  await frame();
  return {...found, steps, events: tops.length, decreases: tops.filter((top, index) => index > 0 && top < tops[index - 1]).length, swaps: window.__swaps, same: card() === article && body() === shown,
    end: marker(), bottom: shown.scrollTop >= shown.scrollHeight - shown.clientHeight - 2};
})()"""
REDRAWS = HEAD + """  const place = () => ({page: card().dataset.page, top: Math.round(body().scrollTop)});
  const live = () => [...window.__scrollLive].filter((entry) => entry.target.matches(".match-stack, .match-focus-body")).length;
  await rest();
  found.before = place();
  const swaps = window.__swaps;
  for (let flip = 0; flip < @FLIPS@; flip += 1) {
    await Funnel.flip("tasks/match", "show", "cli", flip % 2 === 0);
    await need("both draws of the flip", () => window.__swaps >= swaps + @DRAWS@ * (flip + 1));
    await painted(2);
  }
  await rest();
  return {...found, after: place(), redraws: window.__swaps - swaps, listeners: live()};
})()"""
JUMPS = HEAD + """  const head = (page) => {
    const shown = body();
    return Math.round(shown.querySelector(`.match-focus-stream > [data-page="${page}"]`).getBoundingClientRect().top - shown.getBoundingClientRect().top - shown.querySelector(".match-dots").offsetHeight);
  };
  const settle = async (page) => {
    await until(() => card() && Number(card().dataset.page) === page, 3000);
    await rest();
    return [Number(card().dataset.page), head(page)];
  };
  all(".match-dot-row .match-dot", card())[10].click();
  found.dot = await settle(10);
  deckKey("s");
  found.s = await settle(11);
  deckKey("d");
  found.d = await settle(12);
  deckKey("ArrowLeft");
  found.arrow = await settle(11);
  await (@REMARK@)({card, deckKey, sleep, until});
  found.a = await settle(12);
  deckKey("PageDown");
  found.skip = await settle(13);
  return found;
})()"""
WRITE = HEAD + """  if (!(await turnTo("e", 0))) {
    return {error: "no file mode"};
  }
  deckKey("d");
  if (!(await until(() => filePage() === 1 && pageSeen(1), 3000))) {
    return {error: "d did not turn"};
  }
  await pageDrawn();
  if (!(await turnTo("s", 2))) {
    return {error: "s did not turn"};
  }
  deckKey("c");
  await until(() => filePage() === 4, 3000);
  await pageDrawn();
  deckKey("Tab");
  await until(() => rows()[2] === "fine", 3000);
  found.tabbed = rows();
  deckKey("c");
  await until(() => filePage() === 2, 3000);
  if (!(await turnTo("w", 1))) {
    return {error: "w did not turn"};
  }
  deckKey("a");
  await until(() => document.activeElement && document.activeElement.matches("textarea"), 2000);
  document.activeElement.blur();
  deckKey("c");
  await until(() => filePage() === 4, 3000);
  await pageDrawn();
  found.back = rows();
  found.dots = await dotted();
  deckKey("e");
  await until(() => card() && card().dataset.focus !== "true", 3000);
  deckKey("s");
  await until(() => card() && card().dataset.card !== "@CARD@", 3000);
  found.other = card().dataset.card;
  deckKey("s");
  await until(() => card() && card().dataset.card === "@CARD@", 3000);
  await turnTo("e", 0);
  found.returned = await dotted();
  await rest();
  return found;
})()"""
READ = HEAD + """  await until(() => fileMarks(card()).length === 4 && fileMarks(card())[1].dataset.seen === "before", 5000);
  found.files = fileMarks(card()).map((mark) => mark.dataset.seen);
  if (!(await turnTo("e", 0))) {
    return {error: "no file mode"};
  }
  await until(() => dots()[0][1] === "seen" && dots()[1][0] === "flag" && dots()[2][1] === "before", 5000);
  await pageDrawn();
  found.dots = await dotted();
  deckKey("c");
  await until(() => filePage() === 4, 3000);
  await pageDrawn();
  found.rows = rows();
  return found;
})()"""
AGAIN = HEAD + """  if (!(await turnTo("e", 0))) {
    return {error: "no file mode"};
  }
  deckKey("d");
  await until(() => filePage() === 1, 3000);
  await pageDrawn();
  deckKey("d");
  await until(() => filePage() === 2, 3000);
  await until(() => rows().length === 2 && rows().every((verdict) => verdict === "fine"), 3000);
  found.marked = rows();
  found.replaced = Boolean(await until(() => card() && card().dataset.card !== "@CARD@", 20000));
  await until(() => rows().length === 2, 3000);
  await rest();
  found.after = {rows: rows(), dots: dots().map(([verdict]) => verdict), page: filePage()};
  return found;
})()"""
PARK = HEAD + """  deckKey("s");
  if (!(await until(() => card() && card().dataset.card === "@CLI@", 3000))) {
    return {error: "the cli card never came to the front"};
  }
  if (!(await turnTo("e", 0))) {
    return {error: "no file mode on the cli card"};
  }
  const posted = window.__posts.length;
  deckKey("d");
  found.moved = Boolean(await until(() => card() && card().dataset.card === "@CARD@" && card().dataset.focus === "true", 5000));
  found.layers = all("#main .match-deck .match-layer").map((layer) => layer.dataset.card);
  deckKey("e");
  await until(() => card() && card().dataset.focus !== "true", 3000);
  await rest();
  found.coming = all("#main .match-deck-side[data-side='coming'] .match-deck-token").map((token) => [token.dataset.card, token.hasAttribute("data-blocked"), token.getAttribute("aria-label").includes("in your terminal")]);
  found.tally = text(document.querySelector(".match-tally"));
  found.posts = [...new Set(window.__posts.slice(posted))];
  const cards = (await (await fetch("/api/match", {headers: {"X-Kvb-Orchestrator": "1"}})).json()).cards;
  const cli = cards.find((one) => one.id === "@CLI@");
  found.cli = cli ? cli.blocked_kind : null;
  const asked = Object.values(cli ? cli.hunks : {}).flat();
  const marks = await (await fetch("/api/match/marks", {method: "POST", headers: {"Content-Type": "application/json", "X-Kvb-Orchestrator": "1"}, body: JSON.stringify({card: "@CLI@", record: [], verdict: "seen", ask: asked})})).json();
  found.marks = [asked.length, marks.seen.length, [...new Set(Object.values(marks.verdicts))]];
  return found;
})()"""


def patch(lines: int, salt: str) -> str:
    """Args:
        lines: the context lines of the file.
        salt: what the added line says, so each file's hunk differs.

    Returns:
        A one-hunk patch of the lines with one added line after line 3.
    """
    rows = [f"@@ -1,{lines} +1,{lines + 1} @@"] + [f" line {number}" for number in range(1, lines + 1)]
    rows.insert(4, f"+{salt}")
    return "\n".join(rows)


def two(salt: str, second: str) -> str:
    """Args:
        salt: what the first hunk adds.
        second: what the second hunk adds.

    Returns:
        A two-hunk patch.
    """
    return f"@@ -1,3 +1,4 @@\n a\n+{salt}\n b\n c\n@@ -20,3 +21,4 @@\n x\n+{second}\n y\n z"


def plain(path: str, text: str) -> dict:
    return {"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": text, "note": ""}


def flow(probe: str, card: str, cli: str = "") -> str:
    return probe.replace("@HELPERS@", base.HELPERS).replace("@WALK@", deck_kit.WALK).replace("@CARD@", card).replace("@CLI@", cli).replace("@FLIPS@", str(FLIPS)).replace("@DRAWS@", str(DRAWS_PER_FLIP)).replace("@REMARK@", source("remark_on_a_file"))


FIREFOX = ("bidi.mjs", os.environ.get("FIREFOX", "firefox"))
CHROMIUM = ("cdp.mjs", os.environ.get("CHROMIUM", "chromium"))


@unittest.skipUnless(shutil.which(CHROMIUM[1]), "no Chromium")
class TestMatchKeepsPlace(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(self.now - 86400), "beat": self.now, "work": "match"}})
        self.html = self.page("keeps.html", "<!doctype html><title>p</title>")

    def review(self, title: str, branch: str, diff: list[dict], born: float) -> str:
        """Args:
            title: the review's title.
            branch: its branch, one per card so no review supersedes another.
            diff: its files.
            born: when it was requested, which orders the deck.

        Returns:
            Its Match card id.
        """
        with mock.patch.object(ledger, "stamp", return_value=iso(born)):
            result = self.tool("review_request", {**self.arguments(title, "", self.html), **self.branched(branch), "agent": "Skills", "diff": diff})
        self.assertFalse(result["isError"], result)
        return f"review:{result['structuredContent']['id']}"

    def step(self, browser: str, name: str, probe: str, url: bool) -> dict:
        found = {"width": 1366, "height": 768, "probe": probe, "shot": str(OUT / f"{browser}-{name}.png")}
        return {**found, "url": f"http://localhost:{self.port}/?{name}#tasks/match"} if url else found

    def driven(self, browser: str, driver: tuple[str, str], steps: list[dict], name: str) -> list[dict]:
        data = self.drive(steps, None, *driver, init=SPY)
        (OUT / f"{browser}-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error and "(style-src-elem)" not in error], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
        return data["results"]

    def scroll(self, browser: str, driver: tuple[str, str]) -> None:
        card = self.review("feat: forty-six", "feature/keeps-46", [plain(f"src/f{number:02}.py", patch(40, f"forty-six {number}")) for number in range(1, FILES + 1)], self.now - 300)
        steps = [self.step(browser, "before", flow(SCROLL, card), True), self.step(browser, "after", flow(REDRAWS, card), False), self.step(browser, "jumps", flow(JUMPS, card), False)]
        scrolled, redrawn, jumped = self.driven(browser, driver, steps, "scroll")
        self.assertGreater(scrolled["events"], 40, scrolled)
        self.assertTrue(scrolled["bottom"], scrolled)
        self.assertEqual((scrolled["decreases"], scrolled["swaps"], scrolled["same"]), (0, 0, True), scrolled)
        for spot in ("mid", "end"):
            marker = scrolled[spot]
            self.assertEqual((marker["page"], marker["dot"]), (marker["expected"], marker["expected"]), scrolled)
            shown = "Summary" if marker["expected"] == FILES else f"{marker['expected'] + 1}/{FILES} src/f{marker['expected'] + 1:02}.py"
            self.assertTrue(marker["words"].startswith(shown), scrolled)
        self.assertGreater(scrolled["mid"]["expected"], 0, scrolled)
        self.assertEqual(redrawn["redraws"], DRAWS_PER_FLIP * FLIPS, redrawn)
        self.assertEqual(redrawn["listeners"], 1, redrawn)
        self.assertEqual(redrawn["after"]["page"], redrawn["before"]["page"], redrawn)
        self.assertLessEqual(abs(redrawn["after"]["top"] - redrawn["before"]["top"]), 2, redrawn)
        for move, page in (("dot", 10), ("s", 11), ("d", 12), ("arrow", 11), ("a", 12), ("skip", 13)):
            self.assertEqual(jumped[move][0], page, jumped)
            self.assertLessEqual(abs(jumped[move][1]), 2, jumped)

    def marks(self, browser: str, driver: tuple[str, str]) -> None:
        files = [plain(f"m{number}.py", two(f"one {number}", f"two {number}")) for number in range(1, 5)]
        card = self.review("feat: marked", "feature/keeps-marks", files, self.now - 300)
        other = self.review("feat: other", "feature/keeps-other", [plain("o.py", patch(5, "other"))], self.now - 200)
        written, reloaded = self.driven(browser, driver, [self.step(browser, "marks", flow(WRITE, card), True), self.step(browser, "reload", flow(READ, card), True)], "marks")
        marked = [["fine", "seen"], ["flag", "seen"], ["fine", "seen"], ["open", "unseen"]]
        confirmed = ["fine", "flag", "fine", "open"]
        self.assertEqual((written["tabbed"], written["back"], written["dots"], written["other"], written["returned"]), (["fine", "fine", "fine", "open"], confirmed, marked, other, marked), written)
        went = ["before", "before", "before", "unseen"]
        hinted = [["open", "seen"], ["flag", "before"], ["open", "before"], ["open", "unseen"]]
        flagged = ["open", "flag", "open", "open"]
        self.assertEqual((reloaded["files"], reloaded["dots"], reloaded["rows"]), (went, hinted, flagged), reloaded)
        hunks = self.hunks(card)
        kept = self.httpd.hub.seen_hunks.marks.mark(OPERATOR, card, [], SEEN, [digest for path in sorted(hunks) for digest in hunks[path]])
        self.assertEqual(sorted(kept["seen"]), sorted(hunks["m1.py"] + hunks["m2.py"] + hunks["m3.py"]))
        self.assertEqual(kept["verdicts"], {**dict.fromkeys(hunks["m1.py"], "fine"), **dict.fromkeys(hunks["m2.py"], "flag"), **dict.fromkeys(hunks["m3.py"], "fine")})
        (second,) = self.driven("chromium", CHROMIUM, [self.step("chromium", f"second-after-{browser}", flow(READ, card), True)], f"second-after-{browser}")
        self.assertEqual((second["files"], second["dots"], second["rows"]), (went, hinted, flagged), second)
        changed = [plain("m1.py", two("one 1", "changed")), *files[1:]]
        hub = type(self.httpd.hub)
        preview = hub.review_preview
        with mock.patch.object(hub, "review_preview", lambda own, review_id: {"head": "h", "diff": changed} if f"review:{review_id}" == card else preview(own, review_id)):
            (reissued,) = self.driven("chromium", CHROMIUM, [self.step("chromium", f"reissued-after-{browser}", flow(READ, card), True)], f"reissued-after-{browser}")
        self.assertEqual(reissued["files"], ["partial", *went[1:]], reissued)
        self.assertEqual((reissued["dots"], reissued["rows"]), (hinted, flagged), reissued)

    def again(self, browser: str, driver: tuple[str, str]) -> None:
        files = [plain(f"a{number}.py", patch(5, f"again {number}")) for number in (1, 2)]
        card = self.review("feat: again", "feature/keeps-again", files, self.now - 300)
        self.review("feat: older", "feature/keeps-older", [plain("o.py", patch(5, "older"))], self.now - 200)
        marks = self.httpd.hub.seen_hunks.marks
        hunks = [digest for found in self.hunks(card).values() for digest in found]

        def send_again() -> None:
            while len(marks.mark(OPERATOR, card, [], SEEN, hunks)["verdicts"]) < len(hunks):
                time.sleep(0.1)
            self.review("feat: again", "feature/keeps-again", files, self.now - 100)

        thread = threading.Thread(target=send_again, daemon=True)
        thread.start()
        (found,) = self.driven(browser, driver, [self.step(browser, "again", flow(AGAIN, card), True)], "again")
        thread.join(timeout=30)
        self.assertEqual((found["marked"], found["replaced"]), (["fine", "fine"], True), found)
        self.assertEqual(found["after"], {"rows": ["fine", "fine"], "dots": ["fine", "fine"], "page": 2}, found)

    def hunks(self, card: str) -> dict[str, list[str]]:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return next(one for one in json.loads(body)["cards"] if one["id"] == card)["hunks"]

    def park(self, browser: str, driver: tuple[str, str]) -> None:
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        (Path(work.name) / "run.sh").write_text("echo swap\n", encoding="utf-8")
        self.write_council({"rasci.json": {"operator/swap": {"title": "bash ./run.sh", "workdir": work.name, "description": "free swap", "check": "manual", "roles": {"Skills": "A", "Operator": "R"}, "terminal": True, "cli_why": "its reason says CLI ONLY"}}})
        card = self.review("feat: after the cli card", "feature/keeps-park", [plain("p.py", patch(5, "park"))], self.now - 300)
        jobs = self.httpd.hub.jobs.listed()
        (found,) = self.driven(browser, driver, [self.step(browser, "park", flow(PARK, card, "operator:operator/swap"), True)], "park")
        self.assertTrue(found["moved"], found)
        self.assertEqual(found["layers"], ["operator:operator/swap"], found)
        self.assertEqual(found["coming"][-1], ["operator:operator/swap", True, True], found)
        self.assertEqual((found["tally"], found["cli"]), ("0", "terminal"), found)
        self.assertEqual(found["marks"][2], ["fine"], found)
        self.assertEqual(found["marks"][0], found["marks"][1], found)
        self.assertGreater(found["marks"][0], 0, found)
        self.assertFalse([post for post in found["posts"] if any(word in post for word in ("approve", "release", "sign", "decide", "accept", "runner", "queue"))], found)
        self.assertEqual(self.httpd.hub.jobs.listed(), jobs)

    def test_chromium_a_hand_scroll_moves_only_the_marker_and_twenty_redraws_keep_the_place_and_one_listener(self):
        self.scroll("chromium", CHROMIUM)

    def test_firefox_a_hand_scroll_moves_only_the_marker_and_twenty_redraws_keep_the_place_and_one_listener(self):
        self.scroll("firefox", FIREFOX)

    def test_chromium_marks_stay_in_the_window_and_come_back_as_a_hint_after_a_reload_and_in_another_browser(self):
        self.marks("chromium", CHROMIUM)

    def test_firefox_marks_stay_in_the_window_and_come_back_as_a_hint_after_a_reload_and_in_another_browser(self):
        self.marks("firefox", FIREFOX)

    def test_chromium_a_card_sent_again_while_its_summary_is_open_keeps_every_mark_and_the_page(self):
        self.again("chromium", CHROMIUM)

    def test_firefox_a_card_sent_again_while_its_summary_is_open_keeps_every_mark_and_the_page(self):
        self.again("firefox", FIREFOX)

    def test_chromium_d_on_a_cli_only_card_judges_its_went_over_files_fine_and_parks_it_last_without_an_accept(self):
        self.park("chromium", CHROMIUM)

    def test_firefox_d_on_a_cli_only_card_judges_its_went_over_files_fine_and_parks_it_last_without_an_accept(self):
        self.park("firefox", FIREFOX)


if __name__ == "__main__":
    unittest.main()
