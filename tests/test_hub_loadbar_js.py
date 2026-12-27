from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PROBE = r"""
const vm = require("vm");
const fs = require("fs");
const dir = process.argv[1];
const read = (name) => fs.readFileSync(`${dir}/${name}`, "utf8");
const load = () => vm.runInNewContext(`${read("loadbar/bar.js")}\nLoadBar`, {});
const out = {};

const bar = load();
const heard = [];
bar.subscribe(() => heard.push(bar.count()));
out.held = ["/mcp", "/api/asks/0123", "/api/decisions/0123", "/api/events", "/api/asks", "/api/galaxy"].map(bar.held);
out.heldBegin = bar.begin("/mcp", 0);
out.heldCount = [bar.count(), heard.length];

const first = bar.begin("/api/galaxy", 1000);
const second = bar.begin("/api/state", 4000);
const third = bar.begin("/api/galaxy/surface", 2500);
out.order = bar.rows(5000).map((row) => [row.path, row.seconds, row.open]);
bar.finish(second, "", 4500);
out.afterFailure = [bar.count(), bar.rows(5000).map((row) => row.path)];
bar.finish(first, "total;dur=1234.5, planets;dur=900, orbits;dur=200.1, junk;dur=abc, ships", 6000);
out.lingering = bar.rows(6500).filter((row) => !row.open).map((row) => [row.path, row.seconds, row.server]);
out.lingerGone = bar.rows(6000 + 4001).filter((row) => !row.open).length;
bar.finish(third, "", 7000);
bar.finish(third, "", 7000);
out.idle = [bar.count(), bar.rows(7000).filter((row) => row.open).length];
out.parsed = bar.parseServer("total;dur=12.3, repos;dur=4, ships;dur=40");

const tracked = load();
let settle = null;
const pending = new Promise((resolve, reject) => { settle = {resolve, reject}; });
const same = tracked.track("/mcp", pending) === pending;
const call = tracked.track("/api/galaxy", pending);
out.track = {heldIsUntouched: same, during: tracked.count()};
settle.resolve({headers: {get: () => "total;dur=1500, planets;dur=900"}});
call.then(() => {
  out.track.after = [tracked.count(), tracked.rows(Date.now()).map((row) => row.server)];
  const failing = tracked.track("/api/state", Promise.reject(new Error("offline")));
  return failing.then(() => { out.track.rethrown = false; }, () => { out.track.rethrown = true; });
}).then(() => {
  out.track.afterReject = tracked.count();
  const counted = load();
  const sent = [];
  const sandbox = {
    LoadBar: counted, URL, Headers, Request,
    window: {location: {href: "http://hub.local/", origin: "http://hub.local"}, sessionStorage: {getItem: () => "tok"}, fetch: (input, init) => { sent.push(new Headers(init.headers).get("X-Kvb-Session")); return Promise.resolve({headers: {get: () => null}}); }},
  };
  vm.runInNewContext(read("session.js"), sandbox);
  const local = sandbox.window.fetch("/api/galaxy?x=1");
  const during = [counted.count()];
  const foreign = sandbox.window.fetch("http://other.example/api/x", {});
  during.push(counted.count());
  return Promise.all([local, foreign]).then(() => {
    out.session = {sent, during, open: counted.count()};
  });
}).then(() => console.log(JSON.stringify(out)));
"""


def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestLoadBarBookkeeping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_only_the_named_waiting_routes_are_ignored(self):
        self.assertEqual(self.data["held"], [True, True, True, False, False, False])

    def test_an_ignored_route_is_never_counted_and_wakes_no_listener(self):
        self.assertEqual((self.data["heldBegin"], self.data["heldCount"]), (None, [0, 0]))

    def test_open_requests_list_slowest_first_with_their_seconds(self):
        self.assertEqual(self.data["order"], [["/api/galaxy", 4.0, True], ["/api/galaxy/surface", 2.5, True], ["/api/state", 1.0, True]])

    def test_a_failed_request_leaves_the_list_at_once(self):
        self.assertEqual(self.data["afterFailure"], [2, ["/api/galaxy", "/api/galaxy/surface"]])

    def test_an_answer_lingers_with_its_server_total_and_phases_slowest_first_then_goes(self):
        self.assertEqual(self.data["lingering"], [["/api/galaxy", 5.0, "server 1.2 s: planets 0.9 s, orbits 0.2 s"]])
        self.assertEqual(self.data["lingerGone"], 0)

    def test_nothing_is_open_once_every_request_ended_even_if_one_ends_twice(self):
        self.assertEqual(self.data["idle"], [0, 0])

    def test_the_server_timing_header_parses_to_a_total_and_phases(self):
        self.assertEqual(self.data["parsed"], {"total": 12.3, "phases": [{"name": "ships", "ms": 40}, {"name": "repos", "ms": 4}]})


class TestTrackedFetch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_tracked_call_counts_while_pending_and_keeps_its_server_phases(self):
        track = self.data["track"]
        self.assertEqual((track["heldIsUntouched"], track["during"]), (True, 1))
        self.assertEqual(track["after"], [0, ["server 1.5 s: planets 0.9 s"]])

    def test_a_rejected_call_is_rethrown_and_no_longer_counted(self):
        self.assertEqual((self.data["track"]["rethrown"], self.data["track"]["afterReject"]), (True, 0))

    def test_the_one_session_wrapper_feeds_the_bar_for_same_origin_calls_only(self):
        session = self.data["session"]
        self.assertEqual(session["sent"], ["tok", None])
        self.assertEqual((session["during"], session["open"]), ([1, 1], 0))
