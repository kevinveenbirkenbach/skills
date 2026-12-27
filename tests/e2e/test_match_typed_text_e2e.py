"""Requirement 430 in a browser: unsent text and picks that still fit survive a reload."""

from __future__ import annotations

import json
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_review_e2e as matched
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots
from hub_support import iso
from kvb_orchestrator import batches, ledger

OUT = shots("hub-430-shots")
APP, VIEW, RENAMED = "src/app.py", "src/view.js", "src/renamed.py"
OPTIONS = [{"label": "Merge now", "description": "lands today"}, {"label": "Wait", "description": "lands later"}]
INIT = """() => {
  const real = window.fetch.bind(window);
  window.e2ePosts = [];
  const newer = (card) => ({...card, hash: `${card.hash}0`, files: (card.files || []).map((file) => (file.path === "@APP@" ? {...file, path: "@RENAMED@"} : file))});
  window.fetch = async (input, options) => {
    const url = String(input && input.url ? input.url : input);
    if (options && options.method === "POST") {
      window.e2ePosts.push([url, String(options.body)]);
    }
    if (!location.search.includes("version") || !/^[/]api[/]match(?:$|[/]diff)/.test(url)) {
      return real(input, options);
    }
    const body = await (await real(input, options)).json();
    return new Response(JSON.stringify(body.cards ? {...body, cards: body.cards.map(newer)} : newer(body)), {headers: {"Content-Type": "application/json"}});
  };
}""".replace("@APP@", APP).replace("@RENAMED@", RENAMED)
KIT = """
  const key = (name) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  const type = (field, words) => {
    field.focus();
    field.value = words;
    field.dispatchEvent(new Event("input", {bubbles: true}));
  };
  const tally = () => text(document.querySelector("#page-tools .match-tally"));
  const composer = () => document.querySelector("#main .radio-page .radio-speak form.composer textarea");
  const otherOf = () => card() && card().querySelector(".match-options .option.other textarea");
  const comments = () => all(".match-mark .match-mark-text", card()).map(text);
  const openComment = () => card().querySelector(".match-comment textarea");
  const rejectField = async () => {
    key("a");
    return until(() => document.querySelector(".sheet-box .match-feedback"), 4000);
  };
  const leaveSheet = async () => {
    document.querySelector(".sheet-box .sheet-head button").click();
    await sleep(300);
  };
  const kept = () => JSON.parse(localStorage.getItem("kvb-orchestrator.drafts") || "[]").map((row) => row.key);
  const told = () => window.e2ePosts.filter(([url, body]) => [url, body].some((part) => ["rename this", "half a", "split it", "third way", "over the radio"].some((words) => part.includes(words)))).map(([url]) => url);
"""
TYPE = """(async () => {@HELPERS@@CARD@@KIT@
  type(await until(composer, 15000), "said over the radio");
  location.hash = "#tasks/match";
  await screenShown(8000);
  await pick("@SECOND@");
  await walkCard("d");
  await until(() => tally() === "1", 8000);
  await pick("@CHOICE@");
  card().querySelector(".match-options button.option").click();
  await until(() => tally() === "2", 8000);
  await pick("@OPEN@");
  type(otherOf(), "a third way");
  await pick("@COMMIT@");
  const rightClick = async (path, line) => {
    const row = await until(() => card().querySelector(`.match-file[data-path="${path}"] tr[data-line="${line}"]`), 6000);
    row.scrollIntoView({block: "center"});
    const spot = row.getBoundingClientRect();
    row.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: spot.left + 40, clientY: spot.top + 4, button: 2}));
    return until(openComment, 4000);
  };
  type(await rightClick("@APP@", 3), "rename this helper");
  card().querySelector(".match-comment .match-save").click();
  await until(() => comments().length === 1 && !openComment(), 4000);
  type(await rightClick("@VIEW@", 2), "half a thought");
  const field = await rejectField();
  type(field, `${field.value}\\nsplit it`);
  return {tally: tally(), reject: field.value};
})()"""
READ = """
  const found = {tally: await until(() => tally() === "@TALLY@" && tally(), 8000) || tally()};
  await pick("@OPEN@");
  found.other = {text: otherOf().value, picked: otherOf().closest(".other").getAttribute("aria-pressed"), accept: !document.querySelector("#main .match-accept").disabled};
  await pick("@COMMIT@");
  await until(() => comments().length && openComment(), 8000);
  found.comments = comments();
  found.open = openComment() ? openComment().value : null;
  found.stray = all(".match-stray tbody tr", card()).map((row) => text(row.querySelector("code")));
  found.reject = (await rejectField()).value;
  await leaveSheet();
  found.told = told();
"""
RESTORED = """(async () => {@HELPERS@@CARD@@KIT@
  const radio = (await until(composer, 15000)).value;
  location.hash = "#tasks/match";
  await screenShown(8000);
  await until(card, 8000);""" + READ + """
  card().querySelector(".match-comment").scrollIntoView({block: "center"});
  return {...found, radio};
})()"""
VERSION = """(async () => {@HELPERS@@CARD@@KIT@
  await screenShown(8000);
  await until(card, 8000);""" + READ + """
  card().querySelector(".match-stray").scrollIntoView({block: "start"});
  return found;
})()"""
SENT = """(async () => {@HELPERS@@CARD@@KIT@
  await screenShown(8000);
  await pick("@CHOICE@");
  card().querySelector(".match-options button.option").click();
  await until(() => tally() === "1", 8000);
  await pick("@COMMIT@");
  await rejectField();
  document.querySelector(".sheet-box .match-feedback-reject").click();
  await until(() => tally() === "2", 8000);
  const before = await until(() => kept().filter((row) => row === "card:@CHOICE@" || row === "card:@COMMIT@").length === 2 && kept(), 4000);
  const open = document.querySelector("#page-tools .match-open-overview");
  if (open && !open.hidden) {
    open.click();
  }
  (await until(() => document.querySelector("#main .match-release"), 8000)).click();
  await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Release")), 15000);
  const own = () => kept().filter((row) => row.includes("@CHOICE@") || row.includes("@COMMIT@"));
  await until(() => !own().length, 15000);
  return {before, own: own(), others: kept()};
})()"""


@needs_chromium
class TestMatchTypedText(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills", "since": iso(now - 86400), "beat": now, "work": "match"}})
        self.ids = {
            "COMMIT": self.review("feat: typed stage", "feature/one", [(APP, 20), (VIEW, 8)], now - 120),
            "SECOND": self.review("feat: second stage", "feature/two", [("src/two.py", 6)], now - 60),
            "CHOICE": self.choice("Merge the hub now?"), "OPEN": self.choice("Name the release?"),
        }

    def review(self, title: str, branch: str, files: list[tuple[str, int]], created: float) -> str:
        """Args:
            title: the stage's title.
            branch: its branch.
            files: (path, context lines) of each file of its diff.
            created: when the review was requested.

        Returns:
            The review's card id.
        """
        diff = [{"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": matched.patch(lines), "note": ""} for path, lines in files]
        page = self.page(f"{branch.replace('/', '-')}.html", "<!doctype html><title>p</title>")
        arguments = {**self.arguments(title, "", page), "worktree": f"/repo/.worktrees/{branch}", "branch": branch, "agent": "Skills", "diff": diff}
        with unittest.mock.patch.object(ledger, "stamp", return_value=iso(created)):
            result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        return f"review:{result['structuredContent']['id']}"

    def choice(self, question: str) -> str:
        result = self.tool("decision_request", {"question": question, "options": OPTIONS, "agent": "Skills", "recommended": ""})
        self.assertFalse(result["isError"], result)
        return f"decision:{result['structuredContent']['id']}"

    def step(self, name: str, template: str, tally: str, view: str) -> dict:
        probe = template.replace("@HELPERS@", base.HELPERS).replace("@CARD@", matched.CARD).replace("@KIT@", KIT).replace("@TALLY@", tally).replace("@APP@", APP).replace("@VIEW@", VIEW)
        for word, card in self.ids.items():
            probe = probe.replace(f"@{word}@", card)
        return {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/?keep-typed-{name}#{view}", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-typed-{name}.png")}

    def test_chromium_gives_unsent_text_and_picks_back_after_a_reload_and_forgets_what_was_sent(self):
        steps = [self.step("typed", TYPE, "", "radio"), self.step("restored", RESTORED, "2", "radio"), self.step("version", VERSION, "0", "tasks/match"), self.step("sent", SENT, "", "tasks/match")]
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive(steps, self.authenticator(), init=INIT)
        (OUT / "chromium-typed.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        typed, restored, version, sent = data["results"]
        self.assertEqual(typed["tally"], "2", typed)
        with self.subTest(step="reload"):
            self.assertEqual((restored["tally"], restored["radio"], restored["reject"]), ("2", "said over the radio", typed["reject"]), restored)
            self.assertEqual((restored["comments"], restored["open"], restored["stray"]), (["rename this helper"], "half a thought", []), restored)
            self.assertEqual(restored["other"], {"text": "a third way", "picked": "true", "accept": True}, restored)
            self.assertEqual(restored["told"], [], restored)
        with self.subTest(step="new version"):
            self.assertEqual((version["tally"], version["reject"]), ("0", typed["reject"]), version)
            self.assertEqual((version["comments"], version["open"], version["stray"]), (["rename this helper"], "half a thought", [f"{APP}:3"]), version)
            self.assertEqual(version["other"], {"text": "a third way", "picked": "false", "accept": False}, version)
            self.assertEqual(version["told"], [], version)
        with self.subTest(step="sent"):
            self.assertTrue(sent["before"], sent)
            self.assertEqual(sent["own"], [], sent)
            self.assertEqual(sum(key.startswith("composer:") for key in sent["others"]), 1, sent)


if __name__ == "__main__":
    unittest.main()
