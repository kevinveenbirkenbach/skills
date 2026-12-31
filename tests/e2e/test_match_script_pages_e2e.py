from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_review_e2e as matched
from hub_case import HubCase
from hub_e2e_browser import firefox, needs_chromium, shots
from hub_support import files_read, runner

OUT = shots("hub-377-script-pages-shots")
SIZES = ((1280, 900), (390, 844))
HOLDS = "operator:operator/holds"
DIFFERS = "operator:operator/differs"
OPEN = """(async () => {@HELPERS@@CARD@
  const key = (word) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true}));
  if (!(await pick("@ID@"))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const accept = () => document.querySelector("#main .match-actions .match-accept");
  const coloured = (node, side) => getComputedStyle(node)[side];
  const probe = document.createElement("i");
  probe.style.color = "var(--bad)";
  document.body.append(probe);
  const bad = getComputedStyle(probe).color;
  await rest();
  const whole = {disabled: accept().disabled, tip: accept().dataset.tip || "", rejects: !document.querySelector("#main .match-actions .match-reject").disabled};
  document.activeElement.blur();
  key("Enter");
  await until(() => card() && card().dataset.focus === "true", 4000);
  await rest();
  const pages = () => all(".match-focus-stream > .match-file", card()).map((file) => ({
    name: file.dataset.path.split("/").pop(), state: file.dataset.state || "", pin: file.dataset.pin || "", red: coloured(file, "borderTopColor") === bad,
    note: text(file.querySelector(".diff-head .note")), hashes: Object.fromEntries(all(".match-file-hashes code", file).map((code) => [code.dataset.hash, text(code)])), lines: all("tr[data-line] td.code", file).map(text),
  }));
  const dots = () => all(".match-dot", card()).filter((dot) => dot.dataset.verdict !== "summary").map((dot) => ({verdict: dot.dataset.verdict, pin: dot.dataset.pin || "", red: coloured(dot, "backgroundColor") === bad, words: name(dot)}));
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
"""
READ = OPEN + """  return {whole, pages: pages(), dots: dots(), wide: wide()};
})()"""
JUDGE = OPEN + """  const left = all(".match-focus-stream > .match-file", card()).length - 1;
  for (let step = 0; step < left; step += 1) {
    key("d");
    await rest();
  }
  key("a");
  await rest();
  document.activeElement.blur();
  await rest();
  return {whole, pages: pages(), dots: dots(), wide: wide()};
})()"""


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def probe(template: str, ident: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@CARD@", matched.CARD).replace("@ID@", ident)


@needs_chromium
class TestMatchScriptPages(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        rules = unittest.mock.patch.object(runner.sandbox_paths, "denied_roots", lambda _directory: [])
        rules.start()
        self.addCleanup(rules.stop)
        self.texts = {name: f"echo {name}\n" for name in ("first.sh", "second.sh", "changed.sh")}
        scripts = {}
        for name, text in self.texts.items():
            scripts[name] = Path(work.name).resolve() / name
            scripts[name].write_text(text, encoding="utf-8")
        self.pins = {"first.sh": sha(self.texts["first.sh"]), "second.sh": sha(self.texts["second.sh"]), "changed.sh": sha("echo before\n")}
        rows = {"operator/holds": ("first.sh", "second.sh"), "operator/differs": ("changed.sh",)}
        self.write_council({"rasci.json": {task: self.row(work.name, [(scripts[name], self.pins[name]) for name in names]) for task, names in rows.items()}})
        files_read(self)
        self.base = f"http://{self.host}/"

    def row(self, folder: str, pins: list[tuple[Path, str]]) -> dict:
        command = f"python3 -I /opt/skills/pins.py run {' '.join(f'--pin {path} {digest}' for path, digest in pins)} -- bash {' '.join(str(path) for path, _ in pins)}"
        return {"title": command, "workdir": folder, "description": "run the script", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}

    def shown(self, browser: str, driver: dict, name: str, script: str) -> dict:
        steps = [{"width": width, "height": height, "url": f"{self.base}?{browser}-{width}-{name}#tasks/match", "probe": script, "shot": str(OUT / f"{browser}-{width}-{name}.png")} for width, height in SIZES]
        data = self.drive(steps, None, **driver)
        (OUT / f"{browser}-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
            self.assertFalse(found["wide"], found)
        return data["results"]

    def check(self, browser: str, driver: dict) -> None:
        for found in self.shown(browser, driver, "differs", probe(READ, DIFFERS)):
            page, dot = found["pages"][-1], found["dots"][-1]
            self.assertEqual([one["red"] for one in found["pages"]].count(True), 1, found)
            self.assertEqual((page["state"], page["pin"], page["red"], page["note"], page["lines"]), ("mismatch", "mismatch", True, "script differs from its pin", ["echo changed.sh"]), found)
            self.assertEqual(page["hashes"], {"sha256": sha(self.texts["changed.sh"]), "pinned": self.pins["changed.sh"]}, found)
            self.assertEqual((dot["pin"], dot["red"]), ("mismatch", True), found)
            self.assertIn("script differs from its pin", dot["words"], found)
            self.assertEqual((found["whole"]["disabled"], found["whole"]["rejects"]), (True, True), found)
            self.assertIn("script differs from its pin", found["whole"]["tip"], found)
        judged = self.shown(browser, driver, "judged", probe(JUDGE, HOLDS))[0]
        self.assertEqual([(page["name"], page["state"], page["pin"], page["red"], page["note"]) for page in judged["pages"][1:]], [(name, "read", "", False, None) for name in ("first.sh", "second.sh")], judged)
        for page in judged["pages"][1:]:
            self.assertEqual((page["hashes"], page["lines"]), ({"sha256": self.pins[page["name"]], "pinned": self.pins[page["name"]]}, [f"echo {page['name']}"]), judged)
        self.assertFalse(judged["whole"]["disabled"], judged)
        self.assertEqual([dot["verdict"] for dot in judged["dots"]], ["fine", "fine", "flag"], judged)
        again = self.shown(browser, driver, "again", probe(READ, HOLDS))[0]
        self.assertEqual([dot["verdict"] for dot in again["dots"]], ["open", "open", "flag"], again)

    def test_chromium_a_script_page_names_both_hashes_keeps_its_flag_and_a_changed_script_is_red_and_refuses_accept(self):
        self.check("chromium", {})

    @unittest.skipUnless(shutil.which(firefox()), "no Firefox")
    def test_firefox_a_script_page_names_both_hashes_keeps_its_flag_and_a_changed_script_is_red_and_refuses_accept(self):
        self.check("firefox", {"driver": "bidi.mjs", "binary": firefox()})


if __name__ == "__main__":
    unittest.main()
