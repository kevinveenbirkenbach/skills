from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import key
from kvb_orchestrator import joblogs

SECRET = "token=plain-secret-words"
RUNNING = "test-1-1700000000000000001"
FINISHED = "test-2-1700000000000000002"


class TestHubJobLog(HubCase):
    def setUp(self):
        super().setUp()
        now = time.time()
        self.logs = self.council / "logs"
        self.logs.mkdir(parents=True)
        self.running = self.logs / f"{RUNNING}.log"
        self.running.write_text(f"\x1b[32mstarted\x1b[0m\n{SECRET}\n", encoding="utf-8")
        (self.logs / f"{FINISHED}.log").write_text("".join(f"line {n}\n" for n in range(600)), encoding="utf-8")
        (self.council / "outside.log").write_text(f"{SECRET}\n", encoding="utf-8")
        entry = {"id": "test-1", "kind": "test", "task": "work/a", "status": "active", "enqueued": now - 30, "granted": now - 20,
                 "cmd": "make test", "session": "s1", "log": RUNNING}
        (self.council / "queue.json").write_text(json.dumps({"seq": 2, "entries": [entry]}), encoding="utf-8")
        rows = [
            {"id": "test-2-1", "kind": "test", "signature": "make lint", "task": "work/a", "log": FINISHED, "start": now - 300, "end": now - 200, "exit": 3},
            {"id": "test-3-1", "kind": "test", "signature": "x", "task": "work/a", "log": "../outside", "start": now - 300, "end": now - 100, "exit": 0},
            {"id": "test-4-1", "kind": "test", "signature": "y", "task": "work/b", "log": "test-4-1", "start": now - 300, "end": now - 100, "exit": 0},
        ]
        (self.council / "queue-history.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def post(self, route: str, payload: object) -> tuple[int, bytes]:
        status, _, body = self.post_json(f"/api/queue/{route}", payload, self.guard(self.host))
        return status, body

    def assert_no_log(self, body: bytes) -> None:
        for word in (b"plain-secret", b"started", b"line 5"):
            self.assertNotIn(word, body)

    def proof_for(self, job: str, signer) -> dict:
        status, body = self.post("log/sign", {"job": job})
        self.assertEqual(status, 200, body)
        return signer.proof(json.loads(body)["payload"], self.origin)

    def opened(self, job: str, signer) -> str:
        status, body = self.post("log/open", {"job": job, "proof": self.proof_for(job, signer)})
        self.assertEqual(status, 200, body)
        self.assert_no_log(body)
        return json.loads(body)["token"]

    def test_the_page_renders_with_the_terminal_and_without_a_log_byte(self):
        page = self.index()
        self.assertIn("function jobLogSection(row)", page)
        self.assertIn("const Ansi = (() => {", page)
        self.assertNotIn("plain-secret", page)

    def test_the_task_lists_its_running_then_finished_jobs_without_a_log_byte_or_size(self):
        status, body = self.post("logs", {"task": "work/a"})
        self.assertEqual(status, 200, body)
        jobs = json.loads(body)["jobs"]
        self.assertEqual([(job["job"], job["status"], job["exit"]) for job in jobs], [(RUNNING, "running", None), (FINISHED, "finished", 3)])
        self.assert_no_log(body)
        self.assertNotIn(b"size", body)
        self.assertEqual(json.loads(self.post("logs", {"task": "work/c"})[1])["jobs"], [])

    def test_without_a_passkey_proof_the_stream_answers_no_log_byte(self):
        signer = self.pin()
        stranger = key(-7, "stranger")
        other = self.proof_for(FINISHED, signer)
        cases = {
            "no proof": {"job": RUNNING, "proof": None},
            "unpinned key": {"job": RUNNING, "proof": stranger.proof(json.loads(self.post("log/sign", {"job": RUNNING})[1])["payload"], self.origin)},
            "proof of another job": {"job": RUNNING, "proof": other},
        }
        for case, payload in cases.items():
            with self.subTest(case=case):
                status, body = self.post("log/open", payload)
                self.assertEqual(status, 400, body)
                self.assert_no_log(body)
        for payload in ({"token": "0" * 32, "offset": -1}, {"token": None, "offset": -1}, {"token": "", "offset": 0}):
            with self.subTest(read=payload):
                status, body = self.post("log/read", payload)
                self.assertEqual(status, 403, body)
                self.assert_no_log(body)
        self.assertEqual(self.post("log/read", {"offset": -1})[0], 400)
        self.assertEqual(self.get("/api/queue/log/read")[0], 405)

    def test_a_proof_unblurs_one_job_streams_new_lines_and_ends_with_close_or_expiry(self):
        signer = self.pin()
        token = self.opened(RUNNING, signer)
        status, body = self.post("log/read", {"token": token, "offset": -1})
        self.assertEqual(status, 200, body)
        first = json.loads(body)
        self.assertEqual((first["job"], first["text"], first["done"], first["reset"]), (RUNNING, f"\x1b[32mstarted\x1b[0m\n{SECRET}\n", False, False))
        with self.running.open("a", encoding="utf-8") as handle:
            handle.write("next line\npartial")
        later = json.loads(self.post("log/read", {"token": token, "offset": first["offset"]})[1])
        self.assertEqual(later["text"], "next line\n")
        self.running.write_text("kept tail\n", encoding="utf-8")
        shrunk = json.loads(self.post("log/read", {"token": token, "offset": later["offset"]})[1])
        self.assertEqual((shrunk["text"], shrunk["reset"]), ("kept tail\n", True))
        self.assertEqual(json.loads(self.post("log/close", {"token": token})[1]), {"closed": True})
        status, body = self.post("log/read", {"token": token, "offset": 0})
        self.assertEqual(status, 403, body)
        self.assert_no_log(body)
        idle = self.opened(RUNNING, signer)
        late = time.time() + joblogs.GRANT_IDLE + 5
        with mock.patch.object(joblogs, "time", mock.Mock(time=lambda: late)):
            status, body = self.post("log/read", {"token": idle, "offset": -1})
        self.assertEqual(status, 403, body)
        self.assert_no_log(body)
        rows = [row for row in self.events("kinds=approval")["events"] if row["title"].startswith("Unblur job log")]
        self.assertEqual([row["text"] for row in rows], [RUNNING, RUNNING])

    def test_a_proof_is_used_once_and_a_finished_job_shows_its_last_500_lines_and_its_result(self):
        signer = self.pin()
        proof = self.proof_for(FINISHED, signer)
        status, body = self.post("log/open", {"job": FINISHED, "proof": proof})
        self.assertEqual(status, 200, body)
        token = json.loads(body)["token"]
        self.assertEqual(self.post("log/open", {"job": FINISHED, "proof": proof})[0], 400)
        found = json.loads(self.post("log/read", {"token": token, "offset": -1})[1])
        lines = found["text"].splitlines()
        self.assertEqual((len(lines), lines[0], lines[-1], found["done"], found["exit"]), (500, "line 100", "line 599", True, 3))

    def test_a_job_id_that_is_a_path_or_names_no_listed_job_is_refused(self):
        signer = self.pin()
        for job in ("../outside", "..", "logs/../queue", f"{RUNNING}/../../outside", "/etc/passwd", "test-4-1x", "", 7, None):
            with self.subTest(job=job):
                status, body = self.post("log/sign", {"job": job})
                self.assertEqual(status, 400, body)
                status, body = self.post("log/open", {"job": job, "proof": None})
                self.assertEqual(status, 400, body)
                self.assert_no_log(body)
        self.assertNotIn(b"outside", self.post("logs", {"task": "work/a"})[1])
        self.running.unlink()
        self.running.symlink_to(self.council / "outside.log")
        token = self.opened(RUNNING, signer)
        status, body = self.post("log/read", {"token": token, "offset": -1})
        self.assertEqual(status, 400, body)
        self.assert_no_log(body)

    def test_a_log_renewed_between_two_reads_answers_its_tail_marked_truncated_and_one_appended_to_does_not(self):
        signer = self.pin()
        token = self.opened(RUNNING, signer)
        first = json.loads(self.post("log/read", {"token": token, "offset": -1})[1])
        self.assertFalse(first["truncated"])
        with self.running.open("a", encoding="utf-8") as handle:
            handle.write("appended\n")
        later = json.loads(self.post("log/read", {"token": token, "offset": first["offset"]})[1])
        self.assertEqual((later["text"], later["truncated"], later["reset"]), ("appended\n", False, False))
        renewed = self.logs / ".renewed"
        renewed.write_text("".join(f"kept {n}\n" for n in range(40)), encoding="utf-8")
        os.replace(renewed, self.running)
        self.assertGreater(self.running.stat().st_size, later["offset"])
        cut = json.loads(self.post("log/read", {"token": token, "offset": later["offset"]})[1])
        self.assertEqual((cut["truncated"], cut["reset"], cut["text"].splitlines()[-1]), (True, True, "kept 39"))
        steady = json.loads(self.post("log/read", {"token": token, "offset": cut["offset"]})[1])
        self.assertEqual((steady["text"], steady["truncated"]), ("", False))

    def test_a_new_generation_on_a_reused_inode_still_marks_the_read_truncated(self):
        try:
            os.setxattr(self.running, joblogs.LOG_GENERATION, b"1")
        except OSError:
            self.skipTest("no user xattrs on this filesystem")
        signer = self.pin()
        token = self.opened(RUNNING, signer)
        first = json.loads(self.post("log/read", {"token": token, "offset": -1})[1])
        inode = self.running.stat().st_ino
        with self.running.open("a", encoding="utf-8") as handle:
            handle.write("same file\n")
        same = json.loads(self.post("log/read", {"token": token, "offset": first["offset"]})[1])
        self.assertEqual((same["text"], same["truncated"]), ("same file\n", False))
        os.setxattr(self.running, joblogs.LOG_GENERATION, b"2")
        with self.running.open("a", encoding="utf-8") as handle:
            handle.write("after renewal\n")
        self.assertEqual(self.running.stat().st_ino, inode)
        cut = json.loads(self.post("log/read", {"token": token, "offset": same["offset"]})[1])
        self.assertEqual((cut["truncated"], cut["text"].splitlines()[-1]), (True, "after renewal"))

    def test_the_terminal_marks_a_truncated_read(self):
        source = (TEMPLATES / "page-joblog.js").read_text(encoding="utf-8")
        self.assertIn("data.truncated ?", source)
        self.assertIn("joblog-truncated", source)

    def test_a_log_hard_linked_to_a_file_outside_the_logs_is_refused_and_its_single_link_twin_is_read(self):
        signer = self.pin()
        self.running.unlink()
        self.running.write_text("own line\n", encoding="utf-8")
        token = self.opened(RUNNING, signer)
        status, body = self.post("log/read", {"token": token, "offset": -1})
        self.assertEqual((status, json.loads(body)["text"]), (200, "own line\n"))
        self.running.unlink()
        os.link(self.council / "outside.log", self.running)
        status, body = self.post("log/read", {"token": token, "offset": -1})
        self.assertEqual(status, 400, body)
        self.assert_no_log(body)
        with self.assertRaises(OSError):
            os.close(joblogs.open_log(self.council, RUNNING))


TEMPLATES = Path(__file__).resolve().parents[1] / "orchestrator" / "templates"
TERMINAL = r"""
const fs = require("fs");
const Ansi = require(process.argv[2]);
const source = fs.readFileSync(process.argv[1], "utf8");
class El {
  constructor(tag, attrs, children) {
    this.tag = tag;
    this.attrs = {...(attrs || {})};
    this.on = this.attrs.on || {};
    this.children = [];
    this.isConnected = true;
    this.scrollTop = 0;
    this.dataset = Object.fromEntries(Object.entries(this.attrs).filter(([key]) => key.startsWith("data-")).map(([key, value]) => [key.slice(5), value]));
    const names = new Set(String(this.attrs.class || "").split(" ").filter(Boolean));
    this.classList = {add: (name) => names.add(name), remove: (name) => names.delete(name), contains: (name) => names.has(name)};
    this.append(...children);
  }
  get scrollHeight() { return this.children.length * 10; }
  append(...nodes) { this.children.push(...nodes.flat().filter((node) => node !== null && node !== undefined && node !== false)); }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  setAttribute(key, value) { this.attrs[key] = value; }
  getAttribute(key) { return this.attrs[key]; }
  text() { return this.children.map((child) => (child instanceof El ? child.text() : String(child))).join(""); }
  all(test) { return this.children.filter((child) => child instanceof El).flatMap((child) => [...(test(child) ? [child] : []), ...child.all(test)]); }
  querySelectorAll(selector) { return this.all((node) => node.classList.contains(selector.slice(1))); }
}
const calls = [];
const answers = {};
let consent = null;
const timers = [];
const h = (tag, attrs, ...children) => new El(tag, attrs, children);
const api = {
  h, Ansi, named: (label, hint) => ({title: hint || label, "aria-label": label}), pill: (text) => h("span", {class: "pill"}, text),
  revealed: (text) => String(text), icon: () => h("svg", {}), fail: (result) => [String(result.status)], toast: () => {},
  sendJson: async (path, payload) => { calls.push([path, payload]); return answers[path] || {ok: false, status: 404, data: null}; },
  signedProof: async () => consent,
  window: {setTimeout: (run) => { timers.push(run); return timers.length; }, clearTimeout: () => {}},
};
const names = Object.keys(api);
const page = new Function(...names, `${source}\nreturn {jobLogSection, endJobLog, jobLog};`)(...names.map((name) => api[name]));
const tick = () => new Promise((resolve) => setImmediate(resolve));
(async () => {
  const out = {};
  answers["/api/queue/logs"] = {ok: true, data: {jobs: [{job: "test-1-1", kind: "test", cmd: "make test", status: "running", exit: null}]}};
  const section = page.jobLogSection({task: "work/a", queue: null});
  await tick();
  const [chip] = section.querySelectorAll(".joblog-pick");
  chip.on.click();
  const term = () => section.querySelectorAll(".joblog-term")[0];
  const unblur = () => section.querySelectorAll(".joblog-unblur")[0];
  const lines = () => section.querySelectorAll(".joblog-lines")[0];
  out.blurred = term().classList.contains("blurred");
  out.ghost = lines().text().includes("SECRET");
  await unblur().on.click();
  await tick();
  out.canceled = {blurred: term().classList.contains("blurred"), paths: calls.map(([path]) => path)};
  consent = {proof: {payload: {}, assertion: {}}};
  answers["/api/queue/log/open"] = {ok: true, data: {token: "t1"}};
  answers["/api/queue/log/read"] = {ok: true, data: {text: "\x1b[31mred SECRET\x1b[0m plain\n", offset: 30, reset: false, done: false, exit: null}};
  await unblur().on.click();
  for (let n = 0; n < 5; n += 1) await tick();
  out.opened = {blurred: term().classList.contains("blurred"), red: lines().all((node) => node.classList.contains("ansi-fg-red")).map((node) => node.text()), scroll: lines().scrollTop, timers: timers.length};
  section.querySelectorAll(".joblog-pause")[0].on.click();
  answers["/api/queue/log/read"] = {ok: true, data: {text: "next\n", offset: 35, reset: false, done: false, exit: null}};
  await timers.shift()();
  out.paused = {lines: lines().children.length, scroll: lines().scrollTop, offset: calls.filter(([path]) => path === "/api/queue/log/read").map(([, body]) => body.offset)};
  section.querySelectorAll(".joblog-jump")[0].on.click();
  out.jumped = lines().scrollTop;
  term().isConnected = false;
  answers["/api/queue/log/close"] = {ok: true, data: {closed: true}};
  await timers.shift()();
  out.closed = {token: page.jobLog.token, last: calls[calls.length - 1]};
  process.stdout.write(JSON.stringify(out));
})();
"""
ANSI_PROBE = r"""
const Ansi = require(process.argv[1]);
const found = Ansi.parse("plain \x1b[1;32mgreen\x1b[0m\x1b[K end\r\nnext \x1b[94;41mblue\nstill\x1b[39;49m\x07 done\n", null);
process.stdout.write(JSON.stringify(found.lines));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestJobLogTerminal(unittest.TestCase):
    def node(self, script: str, *args: Path) -> object:
        done = subprocess.run(["node", "-e", script, *map(str, args)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_ansi_colours_turn_into_classes_and_other_escapes_and_controls_vanish(self):
        self.assertEqual(self.node(ANSI_PROBE, TEMPLATES / "ansi.js"), [
            [{"text": "plain ", "cls": ""}, {"text": "green", "cls": "ansi-fg-green ansi-bold"}, {"text": " end", "cls": ""}],
            [{"text": "next ", "cls": ""}, {"text": "blue", "cls": "ansi-fg-bright-blue ansi-bg-red"}],
            [{"text": "still", "cls": "ansi-fg-bright-blue ansi-bg-red"}, {"text": " done", "cls": ""}],
        ])

    def test_the_terminal_stays_blurred_until_a_passkey_then_streams_colours_pauses_jumps_and_ends_on_close(self):
        out = self.node(TERMINAL, TEMPLATES / "page-joblog.js", TEMPLATES / "ansi.js")
        self.assertEqual((out["blurred"], out["ghost"]), (True, False))
        self.assertEqual(out["canceled"], {"blurred": True, "paths": ["/api/queue/logs"]})
        self.assertEqual(out["opened"], {"blurred": False, "red": ["red SECRET"], "scroll": 10, "timers": 1})
        self.assertEqual(out["paused"], {"lines": 2, "scroll": 10, "offset": [-1, 30]})
        self.assertEqual(out["jumped"], 20)
        self.assertEqual(out["closed"], {"token": None, "last": ["/api/queue/log/close", {"token": "t1"}]})

    def test_the_page_ships_the_ansi_module_and_the_sheet_ends_the_approval_on_every_close(self):
        page = (TEMPLATES / "index.html.j2").read_text(encoding="utf-8")
        self.assertLess(page.index('{% include "ansi.js" %}'), page.index('{% include "page-joblog.js" %}'))
        dom = (TEMPLATES / "page-dom.js").read_text(encoding="utf-8")
        for head in ("  function openSheet(title, body, wide) {\n    endJobLog();", "  function closeSheet() {\n    endJobLog();"):
            self.assertIn(head, dom)
        self.assertIn("      jobLogSection(row),\n", (TEMPLATES / "page-tasks-prio.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
