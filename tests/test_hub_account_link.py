from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main, mock
from urllib.error import HTTPError, URLError

from hub_case import HubCase
from hub_support import HUB, hostkey
from kvb_orchestrator import hostpair
from test_hub_account_services import CONFIRM_PROBE

client = importlib.import_module("connections")
jobchecks = importlib.import_module("jobchecks")
linking = importlib.import_module("linking")

TEMPLATES = HUB / "templates"
SERVICES = [service for service, _ in linking.SERVICES]
ADVISED = "JSON.stringify(process.argv.slice(2).map((reason) => require(process.argv[1]).advice(reason)))"
STAND_IN = CONFIRM_PROBE[CONFIRM_PROBE.index("class El"):CONFIRM_PROBE.index("const seen")]
POPUP = STAND_IN + """El.prototype.addEventListener = () => null;
const fs = require("fs");
const vm = require("vm");
const [pageFile, linkFile, connectionsFile, asked] = process.argv.slice(1);
const {view, pin} = JSON.parse(asked);
const seen = {rows: [], redrawn: {}};
const page = {activeElement: null};
let [shown, drawn, field] = [[], 0, null];
const body = {replaceChildren: (...kids) => { shown = kids; drawn += 1; }, querySelector: () => field};
const context = vm.createContext({
  h: build, icon: () => build("svg"), btn: (label) => build("button", {}, label), nowSeconds: () => 1000, agentLoginSection: () => null, toast: () => null,
  Connections: require(connectionsFile), connectRow: (kind) => seen.rows.push(kind), AbortSignal, document: page, localStorage: {getItem: () => pin},
  fetch: async () => ({ok: true, status: 200, text: async () => JSON.stringify(view)}),
});
vm.runInContext(`${fs.readFileSync(pageFile, "utf8")}\\n${fs.readFileSync(linkFile, "utf8")}\\nthis.open =(box) => { accountDom = {body: box, timer: 0, view: null, error: "", sheet: null}; drawAccount(); };\\nthis.refresh = refreshAccount;`, context);
const redrawn = async (value, focused) => {
  const before = drawn;
  field = {value};
  page.activeElement = focused ? field : null;
  await context.refresh();
  return drawn > before;
};
(async () => {
  context.open(body);
  seen.unread = shown.map((kid) => (kid instanceof El ? kid.text() : String(kid)));
  await context.refresh();
  const nodes = shown.flatMap((kid) => (kid instanceof El ? [kid, ...kid.all()] : []));
  seen.next = Object.fromEntries(nodes.filter((node) => node.attrs["data-service"]).map((node) => [node.attrs["data-service"], node.all().filter((kid) => kid.attrs.class === "account-service-next").map((kid) => kid.text()).join()]));
  const link = nodes.find((node) => String(node.attrs.class).includes("account-link"));
  if (link) {
    link.attrs.on.click();
  }
  seen.redrawn.unused = await redrawn("", false);
  seen.redrawn.typed = await redrawn("ABCD-EF", false);
  seen.redrawn.cursor = await redrawn("", true);
  view.host.after += 1;
  seen.redrawn.paired = await redrawn("ABCD-EF", true);
  console.log(JSON.stringify(seen));
})();
"""
STEPS = STAND_IN + """const {readFileSync} = require("fs");
const {createContext, runInContext} = require("vm");
const [pageFile, connectionsFile, asked] = process.argv.slice(1);
const Connections = require(connectionsFile);
const place = {dataset: {}, replaceChildren: (...kids) => { place.shown = kids.map((kid) => (kid instanceof El ? kid.text() : String(kid))); }};
let matrix = null;
const context = createContext({h: build, icon: () => build("svg"), pill: (words) => build("span", {}, words), nowSeconds: () => 1000, Connections, AbortSignal, window: {setTimeout: () => 0, clearTimeout: () => null},
  fetch: async () => ({ok: true, status: 200, text: async () => JSON.stringify({t: 1000, services: {matrix}})})});
runInContext(`${readFileSync(pageFile, "utf8")}\\nthis.refuse = sheetError;\\nthis.test = runTest;\\nthis.start = (body, sheet) => { accountDom = {body, sheet}; };`, context);
(async () => {
  context.start({querySelector: () => place}, {since: 900, authorize: "https://op.example/authorize"});
  const refused = [Connections.UNPAIRED, Connections.UNPINNED, Connections.KEY_CHANGED, "no such reason", ""].map((reason) => {
    context.refuse(reason);
    return [reason, place.shown];
  });
  const tested = [];
  for (matrix of JSON.parse(asked)) {
    await context.test("matrix", place);
    tested.push(place.shown);
  }
  console.log(JSON.stringify({refused, tested}));
})();
"""


def steps(*matrix: dict | None) -> dict:
    """Args:
        matrix: what the host client reported of Matrix when each Test step reads it, None for nothing yet.

    Returns:
        {refused, tested}: [reason, the texts the open step shows for it] for the three reasons why this browser seals
        nothing, for one without advice and for none; and the texts of each Test step.
    """
    files = [str(TEMPLATES / name) for name in ("page-connections.js", "connections.js")]
    done = subprocess.run(["node", "-e", STEPS, *files, json.dumps(matrix)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def popup(view: dict, pin: dict | None = None) -> dict:
    """Args:
        view: what /api/connections answers.
        pin: the host key this browser paired, None for none.

    Returns:
        {unread, next, rows, redrawn}: the popup's texts before the first
        read, each service's next step, the terminal rows its link button
        asked for, and whether a further read redraws it while the code field
        stands unused, holds half a code, holds the cursor and, both at once,
        after the pairing slot moved.
    """
    files = [str(TEMPLATES / name) for name in ("page-connections.js", "hostlink.js", "connections.js")]
    done = subprocess.run(["node", "-e", POPUP, *files, json.dumps({"view": view, "pin": json.dumps(pin)})], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestPopupNextStep(TestCase):
    def setUp(self):
        lost = {"connected": False, "reason": "no GitHub token in the Secret Service: set it up in the account popup"}
        self.view = {"services": dict.fromkeys(SERVICES, lost), "gravatar": "", "t": 1000, "host": {"paired": False, "fingerprint": "", "seal": "", "after": 0}, "pending": None}
        self.pin = {"fingerprint": "0000", "seal": "s"}

    def assert_every_service_waits_for_the_link(self, found: dict) -> None:
        steps = {found["next"][service] for service in SERVICES}
        self.assertEqual(len(steps), 1, found)
        self.assertIn("Link this computer", steps.pop())

    def test_before_the_first_read_the_popup_shows_no_null(self):
        found = popup(self.view)["unread"]
        self.assertTrue(found)
        self.assertNotIn("null", found)

    def test_an_unlinked_computer_sends_every_service_to_the_link_button_which_asks_for_the_guided_step(self):
        found = popup(self.view)
        self.assertEqual(found["rows"], ["accounts"])
        self.assert_every_service_waits_for_the_link(found)

    def test_a_browser_that_did_not_pair_the_linked_computer_itself_sends_every_service_to_the_link_button_too(self):
        self.view["host"] = {"paired": True, **self.pin, "after": 1}
        for name, pin in (("none", None), ("another key", {**self.pin, "seal": "other"})):
            with self.subTest(pin=name):
                self.assert_every_service_waits_for_the_link(popup(self.view, pin))

    def test_a_linked_computer_names_what_each_missing_service_needs_and_nothing_for_a_connected_one(self):
        self.view["host"] = {"paired": True, **self.pin, "after": 1}
        self.view["services"] = {**self.view["services"], "matrix": {"connected": True, "account": "@me:hs.test"}, "openproject": {"connected": False, "reason": "OpenProject answered HTTP 599"}}
        found = popup(self.view, self.pin)["next"]
        self.assertEqual(found["matrix"], "")
        self.assertIn("599", found["openproject"])
        self.assertNotIn("Link this computer", found["github"])
        self.assertTrue(found["github"])

    def test_each_kind_of_trouble_the_host_client_reports_has_its_own_next_step(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = Path(tmp.name) / "openproject.json"
        nothing, anything = [Path(shutil.which(name)) for name in ("false", "echo")]
        self.view["host"] = {"paired": True, **self.pin, "after": 1}
        connected = {service: {"connected": True} for service in SERVICES}

        def steps(**states: dict) -> set[str]:
            self.view["services"] = {**connected, **states}
            self.assertEqual([state["connected"] for state in states.values()], [False] * len(states), states)
            told = popup(self.view, self.pin)["next"]
            return {told[service] for service in states}

        def refusal(status: int) -> set[str]:
            def send(*_: object) -> tuple[int, bytes]:
                return status, b"{}"

            return steps(github=client.github_state(anything, send), openproject=client.guarded(lambda: client.openproject_state(config, anything, send, 0)))

        never = steps(matrix=client.matrix_state(config, nothing), openproject=client.openproject_state(config, nothing, None, 0), github=client.github_state(nothing, None))
        config.write_text(json.dumps({"url": "https://op.example", "projects": [], "boards": []}), encoding="utf-8")
        refused = refusal(401)
        old = {"access_token": "a", "refresh_token": "r", "client_id": "c", "expires": 0}
        ended = client.guarded(lambda: client.refreshed("https://op.example", old, nothing, lambda *_: (400, b"{}"), 1000))
        signin = steps(openproject=ended)
        self.assertEqual(refusal(403), refused)
        self.assertEqual([len(found) for found in (never, refused, signin)], [1, 1, 1], (never, refused, signin))
        self.assertEqual(len(never | refused | signin), 3)
        self.assertNotIn(ended["reason"], signin)

    def test_a_change_the_host_client_refuses_is_not_blamed_on_the_passkey_that_signed(self):
        item = {"kind": "connect", "service": "github", "method": "token", "url": jobchecks.GITHUB_URL, "credential": "signed", "nonce": "n" * 43}
        refused = client.refusal({"service": "github", "method": "token", "secret": "s" * 40, "digest": "another", "item": item}, None, 0)
        self.assertIn("passkey", refused)
        reasons = [refused, client.REFUSED, "not signed: no passkey answered"]
        done = subprocess.run(["node", "-p", ADVISED, str(TEMPLATES / "connections.js"), *reasons], capture_output=True, text=True, timeout=60, check=True)
        changed, known, unsigned = json.loads(done.stdout)
        self.assertEqual(changed, known)
        self.assertNotEqual(changed, unsigned)

    def test_a_read_keeps_the_code_field_while_it_is_used_until_a_new_pairing_makes_the_code_old(self):
        self.assertEqual(popup(self.view)["redrawn"], {"unused": True, "typed": False, "cursor": False, "paired": True})


class TestStep(TestCase):
    def test_a_browser_that_may_not_seal_reads_what_to_do_first_and_the_reason_below_it(self):
        *unlinked, plain, none = steps()["refused"]
        for reason, shown in unlinked:
            with self.subTest(reason=reason):
                self.assertEqual((len(shown), shown[1:]), (2, [reason]))
                self.assertNotEqual(shown[0], reason)
        self.assertEqual((plain[1], none[1]), ([plain[0]], []))

    def test_a_tested_service_shows_its_verdict_and_never_the_word_null(self):
        connected = {"connected": True, "account": "@me:hs.test", "method": "token"}
        found = steps(connected, {"connected": False, "reason": "no such reason"}, None)["tested"]
        self.assertEqual([len(shown) for shown in found], [3, 3, 4], found)
        self.assertIn("@me:hs.test", found[0][2])
        self.assertNotIn("null", [text for shown in found for text in shown])


class TestConnectionsRead(HubCase):
    def test_the_popup_reads_its_connections_without_joining_every_repository(self):
        with mock.patch.object(type(self.httpd.hub), "repositories", side_effect=AssertionError("joined every repository")):
            status, _, body = self.get("/api/connections")
        self.assertEqual(status, 200, body)
        self.assertLessEqual(set(SERVICES), set(json.loads(body)["services"]))


class TestLinking(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.key = self.newer = hostkey.generated()
        self.opened: list[str] = []
        self.script: list[str | Callable[[], None]] = []
        self.out = io.StringIO()
        self.errors = io.StringIO()
        for target, name, stub in (
            (linking.hostkey, "loaded", lambda tool: self.key),
            (linking.hostkey, "renewed", lambda tool: self.newer),
            (linking.webbrowser, "open", self.opened.append),
            (linking, "typed", self.typed),
        ):
            patch = mock.patch.object(target, name, stub)
            patch.start()
            self.addCleanup(patch.stop)

    def typed(self, seconds: float) -> str | None:
        step = self.script.pop(0)
        if step == linking.QUIT:
            raise linking.Stopped
        return step if isinstance(step, str) else step()

    def codes(self) -> list[str]:
        return re.findall(r"Code:\s+(\S+)", self.out.getvalue())

    def challenge(self, code: str) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/host/pair/sign", {"code": code}, self.guard(self.host))
        return status, body

    def pair(self, code: str = "") -> None:
        """Args:
            code: what the operator types and signs, "" for the newest code the step printed.
        """
        code = code or self.codes()[-1]
        asked = json.loads(self.challenge(code)[1])
        status, _, body = self.post_json("/api/host/pair", {"code": code, "proof": self.signer.proof(asked["payload"], self.origin)}, self.guard(self.host))
        self.assertEqual(status, 200, body)

    def linked(self) -> None:
        self.key = self.newer = self.pair_host(self.signer)

    def report(self, *connected: str) -> None:
        services = {name: {"connected": name in connected, "account": "me", "expiry": None, "reason": "", "method": "token"} for name in SERVICES}
        status, _, body = self.host_call(self.key, "POST", "/api/connect/status", {"services": services})
        self.assertEqual(status, 200, body)

    def main(self, *script: str | Callable[[], None]) -> int:
        self.script = list(script)
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.errors):
            code = linking.main(["--port", str(self.port), "--secret-tool", "/usr/bin/secret-tool"])
        self.assertEqual(self.script, [])
        return code

    def places(self) -> list[str]:
        return [page.rsplit(":", 1)[1] for page in self.opened]

    def hub_host(self) -> dict:
        return json.loads(self.get("/api/host")[2])

    def away(self) -> None:
        self.httpd.process_request = lambda request, _: self.httpd.shutdown_request(request)

    def back(self) -> None:
        """Returns:
            Once the hub answers again as after a restart: it forgot every
            offer and forbids signed requests until grown().
        """
        del self.httpd.process_request
        vars(self.httpd.hub.host_desk).update(vars(hostpair.HostDesk()))

    def grown(self) -> None:
        self.httpd.hub.host_desk.started -= hostkey.WINDOW + 1

    def test_the_printed_code_links_this_computer_and_then_every_service_opens_in_turn(self):
        self.assertEqual(self.main(self.pair, "", lambda: self.report("openproject"), ""), 0)
        self.assertEqual(self.places(), [linking.EVERY_SERVICE, *SERVICES])
        self.assertTrue(self.hub_host()["paired"])
        said = self.out.getvalue()
        public = hostkey.public_of(self.key)
        self.assertIn(hostkey.fingerprint(public["sign"], public["seal"]), said)
        self.assertRegex(said, r"OpenProject is connected")
        self.assertRegex(said, r"GitHub skipped")
        private = [line for pem in json.loads(hostkey.exported(self.key)).values() for line in pem.splitlines()]
        self.assertGreater(len(private), 4)
        self.assertEqual([line for line in private if line in said + self.errors.getvalue()], [])

    def test_enter_shows_a_new_code_without_a_second_page_and_q_links_nothing(self):
        self.assertEqual(self.main("", linking.QUIT), linking.INTERRUPTED)
        self.assertEqual(len(set(self.codes())), 2, self.codes())
        self.assertFalse(self.hub_host()["paired"])
        self.assertEqual(self.places(), [linking.EVERY_SERVICE])

    def test_stopped_halfway_the_next_run_goes_on_where_it_left(self):
        self.assertEqual(self.main(self.pair, linking.QUIT), linking.INTERRUPTED)
        self.assertTrue(self.hub_host()["paired"])
        self.report("matrix")
        self.opened.clear()
        self.assertEqual(self.main("", "", ""), 0)
        self.assertEqual(self.places(), ["openproject", "github"])
        self.assertEqual(len(self.codes()), 1, self.codes())

    def test_a_linked_computer_goes_straight_to_the_services_still_missing(self):
        self.linked()
        self.report("matrix", "github")
        self.assertEqual(self.main("", ""), 0)
        self.assertEqual(self.places(), ["openproject"])
        self.assertEqual(self.codes(), [])

    def test_linking_again_waits_for_a_new_pairing_since_a_new_browser_trusts_only_its_own(self):
        self.linked()
        self.report(*SERVICES)
        before = self.hub_host()["after"]
        self.assertEqual(self.main(linking.AGAIN, lambda: None, self.pair), 0)
        self.assertGreater(self.hub_host()["after"], before)
        self.assertNotIn(linking.NEWER_KEY, self.out.getvalue())

    def test_linking_again_broken_off_keeps_the_old_pairing(self):
        self.linked()
        before = self.hub_host()
        self.assertEqual(self.main(linking.AGAIN, linking.QUIT), linking.INTERRUPTED)
        self.assertEqual(self.hub_host(), before)
        self.assertTrue(linking.is_linked(linking.hub_api.base_url(self.port), self.key, None))

    def test_a_key_made_newer_by_linking_again_says_that_the_old_link_ends(self):
        self.linked()
        self.newer = hostkey.generated()
        self.assertEqual(self.main(linking.AGAIN, linking.QUIT), linking.INTERRUPTED)
        self.assertIn(linking.NEWER_KEY, self.out.getvalue())

    def test_run_in_two_terminals_only_the_newest_code_pairs_and_both_go_on(self):
        def beside() -> None:
            newest = linking.fresh_code(linking.hub_api.base_url(self.port), self.key)
            status, body = self.challenge(self.codes()[-1])
            self.assertEqual((status, body.decode().strip()), (400, hostpair.NO_OFFER))
            self.pair(newest)

        self.assertEqual(self.main(beside, linking.QUIT), linking.INTERRUPTED)
        self.assertEqual(self.places(), [linking.EVERY_SERVICE, SERVICES[0]])

    def test_a_hub_that_has_just_started_takes_the_code_a_moment_later(self):
        desk = self.httpd.hub.host_desk
        settled, desk.started = desk.started, int(time.time())
        self.assertEqual(self.main(lambda: None, lambda: setattr(desk, "started", settled), self.pair, linking.QUIT), linking.INTERRUPTED)
        self.assertEqual(self.out.getvalue().count(linking.STARTING), 1)
        self.assertTrue(self.hub_host()["paired"])

    def test_a_refused_code_ends_with_the_hubs_own_words_and_1(self):
        with mock.patch.object(self.httpd.hub.host_desk, "offer", side_effect=hostpair.ToolError(hostpair.FULL)):
            self.assertEqual(self.main(), 1)
        self.assertIn(hostpair.FULL, self.errors.getvalue())
        self.assertEqual(self.places(), [])

    def test_a_hub_with_a_sign_in_leaves_the_services_to_the_browser(self):
        self.linked()
        with mock.patch.object(type(self.httpd.hub), "sso_enforced", lambda hub: True):
            self.assertEqual(self.main(""), 0)
        self.assertIn(linking.SIGN_IN, self.out.getvalue())

    def test_a_hub_that_stays_away_is_told_once_and_q_keeps_the_card_open(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            with mock.patch.object(self, "port", taken.getsockname()[1]):
                self.assertEqual(self.main(lambda: None, linking.QUIT), linking.INTERRUPTED)
        self.assertEqual((self.out.getvalue().splitlines(), self.errors.getvalue()), ([linking.AWAY, linking.STOPPED], ""))

    def test_a_hub_that_is_away_when_the_step_starts_is_waited_for(self):
        self.away()
        self.assertEqual(self.main(lambda: None, self.back, self.grown, self.pair, linking.QUIT), linking.INTERRUPTED)
        self.assertEqual(self.out.getvalue().count(linking.AWAY), 1)
        self.assertTrue(self.hub_host()["paired"])

    def test_a_hub_that_goes_away_before_linking_again_is_waited_for(self):
        self.linked()
        self.assertEqual(self.main(lambda: self.away() or linking.AGAIN, self.back, self.grown, linking.QUIT), linking.INTERRUPTED)
        self.assertEqual(len(self.codes()), 1, self.codes())

    def test_a_code_shown_before_a_long_outage_is_void_and_the_next_one_links(self):
        slept = SimpleNamespace(seconds=0)
        clock = SimpleNamespace(time=time.time, monotonic=lambda: time.monotonic() + slept.seconds)
        with mock.patch.object(linking, "time", clock):
            ended = self.main(lambda: self.away() or "", lambda: setattr(slept, "seconds", 10 * hostkey.WINDOW), self.back, self.grown, self.pair, linking.QUIT)
        self.assertEqual(ended, linking.INTERRUPTED, self.errors.getvalue())
        self.assertEqual([len(self.codes()), self.challenge(self.codes()[0])[0], self.hub_host()["paired"]], [2, 400, True])

    def test_a_hub_that_goes_away_while_a_service_is_skipped_does_not_end_the_step(self):
        self.linked()
        self.assertEqual(self.main("", lambda: self.away() or "", lambda: None, self.back, "", ""), 0, self.errors.getvalue())
        self.assertEqual((self.places(), self.out.getvalue().count(linking.AWAY)), (SERVICES, 1))


class TestWaiting(TestCase):
    def test_a_hub_that_restarts_meanwhile_counts_as_not_yet(self):
        goal = mock.Mock(side_effect=[ConnectionRefusedError("down"), IncompleteRead(b""), False, True])
        with mock.patch.object(linking, "typed", return_value=None):
            self.assertTrue(linking.reached(goal, 60))

    def test_every_kind_of_silence_is_waited_out_and_a_refusal_is_not(self):
        silent = [ConnectionRefusedError("down"), URLError("no route"), TimeoutError("slow"), RemoteDisconnected("cut off"), IncompleteRead(b"")]
        out = io.StringIO()
        with mock.patch.object(linking, "typed", return_value=None) as waited, contextlib.redirect_stdout(out):
            self.assertEqual(linking.answered(mock.Mock(side_effect=[*silent, "here"]), 0), "here")
            self.assertEqual((waited.call_count, out.getvalue().splitlines()), (len(silent), [linking.AWAY]))
            for status in (400, 403, 500):
                with self.subTest(status=status), HTTPError("http://hub", status, "refused", None, io.BytesIO()) as refusal, self.assertRaises(HTTPError):
                    linking.answered(mock.Mock(side_effect=refusal), 0)
        self.assertEqual(waited.call_count, len(silent))


class TestTyped(TestCase):
    def read(self, text: str, close: bool) -> str | None:
        read_end, write_end = os.pipe()
        os.write(write_end, text.encode())
        if close:
            os.close(write_end)
        else:
            self.addCleanup(os.close, write_end)
        with os.fdopen(read_end) as stdin, mock.patch.object(sys, "stdin", stdin):
            return linking.typed(0.05)

    def test_a_line_counts_in_lower_case_nothing_typed_is_none_and_q_or_the_end_of_input_stop(self):
        self.assertEqual(self.read(" L \n", True), linking.AGAIN)
        self.assertEqual(self.read("\n", True), "")
        self.assertIsNone(self.read("", False))
        for text in ("q\n", "Q\n", ""):
            with self.subTest(text=text), self.assertRaises(linking.Stopped):
                self.read(text, True)


if __name__ == "__main__":
    main()
