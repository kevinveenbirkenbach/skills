from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import types
import unittest
from pathlib import Path

from hub_support import HUB
from kvb_orchestrator.inbox import Inbox
from kvb_orchestrator.names import Directory, Names
from kvb_orchestrator.sources import Sources
from kvb_orchestrator.transcripts import Transcripts
from test_hub_match_pr_links import extracted

SESSION = "0f1b6a09-1775-4d4e-be05-4e2bb0659776"
PROBE = r"""
const vm = require("vm");
const drawn = (label, text) => {
  const node = {label, text, append: (more) => { node.text += more.text; }, hasAttribute: (name) => name === "aria-label", getAttribute: () => node.label, setAttribute: (name, value) => { node.label = value; }};
  return node;
};
const context = vm.createContext({state: {renamed: JSON.parse(process.argv[2])}, revealed: String, h: (tag, attrs, text) => drawn(null, text)});
vm.runInContext(process.argv[1], context);
const link = (name) => drawn(`Open ${name}`, name);
console.log(JSON.stringify(JSON.parse(process.argv[3]).map((card) => {
  const {text, label} = context.cardAgent(card, link);
  return [text, label, context.calledNow(card.agent)];
})));
"""


class TestWindowNames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.transcript = self.root / "projects" / "work" / f"{SESSION}.jsonl"
        self.transcript.parent.mkdir(parents=True)
        self.hub = types.SimpleNamespace(names=Names(self.root / "names.json"), transcripts=Transcripts(self.root / "projects"), watch_names=lambda: None, ends=lambda sessions, claims, now: {})

    def _says(self, *rows: dict) -> None:
        with self.transcript.open("a", encoding="utf-8") as lines:
            lines.writelines(json.dumps(row) + "\n" for row in rows)

    def _name(self, now: float) -> str:
        return self._directory(now).now(SESSION)

    def _directory(self, now: float) -> Directory:
        claim = {"session": SESSION, "agent": "infinito-nexus-core-3e", "since": "2026-12-26T01:24:00+00:00"}
        self.hub.transcripts.scanned = float("-inf")
        self.hub.transcripts.refresh()
        return Sources.directory(self.hub, [claim], [], now)

    def test_the_title_a_transcript_says_last_is_the_name_of_its_session(self):
        now = time.time()
        self._says({"type": "user", "timestamp": "2026-12-30T20:00:00Z", "message": {"content": "hi"}})
        self.assertEqual(self._name(now), "infinito-nexus-core-3e")
        self._says({"type": "custom-title", "customTitle": "Design", "sessionId": SESSION}, {"type": "custom-title", "customTitle": "Designer", "sessionId": SESSION})
        self.assertEqual(self._name(now + 60), "Designer")
        self._says({"type": "custom-title", "customTitle": None, "sessionId": SESSION}, {"type": "custom-title", "customTitle": "Core", "sessionId": "copied"})
        self.assertEqual(self._name(now + 120), "Designer")

    def test_an_ask_names_its_session_by_what_it_claimed_and_never_by_a_title_from_the_transcript(self):
        now = time.time()
        self._says({"type": "custom-title", "customTitle": "President", "sessionId": SESSION})
        directory = self._directory(now)
        self.assertEqual((directory.now(SESSION), directory.told(SESSION)), ("President", "infinito-nexus-core-3e"))
        self.assertEqual(directory.renamed(), {"infinito-nexus-core-3e": "President"})
        hub = types.SimpleNamespace(directory=directory, diff_gap=lambda *_: "")
        ask = {"command": "make ship", "session": SESSION, "tool": "Bash", "id": "a1", "created_ts": now, "cwd": "/repo"}
        self.assertEqual(Inbox.inbox_ask(hub, ask, [], directory, {})["agent"], "infinito-nexus-core-3e")
        self.assertEqual(Directory([]).told(SESSION), "")

    def test_a_claim_under_the_name_its_window_already_carries_counts_and_outlives_later_titles(self):
        store = Names(self.root / "names.json")
        told = []
        for at, (name, source) in enumerate((("Beta", "window"), ("Beta", "claim"), ("Gamma", "window"), ("Beta", "window"), ("Delta", "window"))):
            store.observe([(SESSION, name, float(at), source)], float(at))
            told.append((store.directory().told(SESSION), store.directory().now(SESSION)))
        self.assertEqual(told, [("", "Beta"), ("Beta", "Beta"), ("Beta", "Gamma"), ("Beta", "Beta"), ("Beta", "Delta")])
        self.assertEqual(Names(self.root / "names.json").directory().told(SESSION), "Beta")

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_a_card_shows_the_window_name_with_the_bound_one_behind_it_and_a_bind_card_what_it_binds(self):
        held = (("s1", "Main 2.0"), ("s1", "Shared"), ("s1", "Core"), ("name:Main 2.0", "Main 2.0"), ("s2", "Shared"), ("s2", "Tests"), ("s3", "Helper"), ("s3", "Tests"), ("s4", "Guest"), ("s4", "Operator"), ("s5", "Visitor"), ("s5", "OPERATOR"))
        odd = ("s1", "All", "President (EOC) (x", "name:Core", f"Core{chr(0x202E)}", "C" * 25, "infinito.nexus/core")
        held += tuple((f"odd{at}", name) for at, title in enumerate(odd) for name in (f"Bound {at}", title))
        directory = Directory([{"session": session, "name": name, "first_seen": float(at), "source": "t"} for at, (session, name) in enumerate(held)])
        self.assertEqual(directory.renamed(), {"Main 2.0": "Core"})
        both = "Core (Main 2.0)"
        shown = {("command", "Main 2.0"): (both, both), ("bind", "Main 2.0"): ("Main 2.0", both), ("ask", ""): ("-", "")}
        shown |= {("command", name): (name, name) for name in ("Core", "Shared", "Helper", "Visitor", "Stranger")}
        source = "\n".join(extracted((HUB / "templates" / page).read_text(encoding="utf-8"), (name,)) for page, name in (("page-face.js", "calledNow"), ("page-face.js", "agentNow"), ("matchbind.js", "cardAgent")))
        run = subprocess.run(["node", "-e", PROBE, source, json.dumps(directory.renamed()), json.dumps([{"kind": kind, "agent": agent} for kind, agent in shown])], capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-600:])
        self.assertEqual(json.loads(run.stdout), [[head, f"Open {head}", words] for head, words in shown.values()])


if __name__ == "__main__":
    unittest.main()
