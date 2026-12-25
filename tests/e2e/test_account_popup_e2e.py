from __future__ import annotations

import importlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base

hostkey = importlib.import_module("hostkey")

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-191-shots")))
WIDTHS = ((1366, 768), (390, 844))
FLOW = """(async () => {@HELPERS@
  const avatar = await until(() => document.getElementById("operator-avatar"), 8000);
  if (!avatar) {
    return {error: "no operator avatar"};
  }
  avatar.click();
  const ready = await until(() => document.querySelector('#popup .account-connections [data-service="github"][data-connected="true"], #popup .account-connections [data-service="github"][data-connected="false"]'), 8000);
  if (!ready) {
    return {error: "no account popup"};
  }
  const services = Object.fromEntries(all("#popup .account-connections [data-service]").map((node) => [node.dataset.service, [node.dataset.connected || "", text(node.querySelector(".connection-state") || node)]]));
  const forms = all("#popup .account-connections form[data-connect]").map((node) => node.dataset.connect);
  const secrets = all("#popup input").filter((node) => node.type === "password").map((node) => node.value);
  return {services, forms, secrets, open: document.getElementById("popup").open};
})()"""
HEAD = """(async () => {@HELPERS@
  document.getElementById("operator-avatar").click();
  const slot = await until(() => document.querySelector("#popup .agent-avatar > .rank-badge-slot > svg") && document.querySelector("#popup .agent-avatar > .rank-badge-slot"), 8000);
  const rings = document.querySelector("#popup .agent-avatar > .avatar-rings");
  if (!slot || !rings) {
    return {error: "no ranked operator face in the account popup"};
  }
  const style = getComputedStyle(rings);
  return {priority: rings.dataset.priority, colours: ["--ring-priority", "--ring-isolation", "--ring-belt"].map((name) => Boolean(style.getPropertyValue(name).trim())),
    place: slot.parentElement.dataset.rankPlace, tip: slot.getAttribute("data-tip"), label: ((slot.getAttribute("data-tip") || "").match(/displayed as (\\S+) in base/) || ["", ""])[1]};
})()"""
FAILING = """(async () => {@HELPERS@
  const real = window.fetch;
  window.fetch = (url, ...rest) => (String(url).startsWith("/api/connections") ? Promise.reject(new TypeError("Failed to fetch")) : real(url, ...rest));
  const opened = Date.now();
  document.getElementById("operator-avatar").click();
  const rows = await until(() => all("#popup .account-services > [data-service]").length === 4 && all("#popup .account-services > [data-service]"), 1000);
  const drawnIn = Date.now() - opened;
  const failed = await until(() => document.querySelector("#popup .account-error"), 8000);
  const retry = failed ? [...failed.querySelectorAll("button")].find((node) => text(node) === "Retry") : null;
  const loading = text(document.querySelector("#popup .account-connections")).includes("Loading");
  window.fetch = real;
  if (retry) {
    retry.click();
  }
  const filled = await until(() => !document.querySelector("#popup .account-error") && all("#popup .account-services > [data-service]").every((node) => node.dataset.connected !== "") && all("#popup .account-services > [data-service]"), 8000);
  const state = filled ? Object.fromEntries(filled.map((node) => [node.dataset.service, [node.dataset.connected, text(node.querySelector(".connection-state")), text(node.querySelector("button"))]])) : null;
  const unlabelled = all("#popup button").filter((node) => !text(node) && !node.getAttribute("aria-label") && !node.getAttribute("title")).length;
  return {rows: rows ? rows.length : 0, drawnIn, failed: text(failed), retry: Boolean(retry), loading, state, unlabelled};
})()"""
GUIDED = """(async () => {@HELPERS@
  const sheet = await until(() => document.querySelector('#popup .acct-sheet[data-sheet="openproject"][data-step="server"]'), 8000);
  if (!sheet) {
    return {error: "the link opened no OpenProject set up"};
  }
  const warned = Boolean(sheet.querySelector(".acct-unlinked"));
  document.querySelector("#popup .acct-back").click();
  const link = await until(() => document.querySelector("#popup .account-host .account-link"), 2000);
  const body = document.querySelector("#popup .account-connections");
  const next = all("[data-service]", body).filter((node) => node.querySelector(".account-service-next")).map((node) => node.dataset.service);
  const face = document.querySelector("#popup .popup-head > .agent-avatar");
  const covered = () => {
    const rings = face.querySelector(".avatar-rings");
    const reach = -parseFloat(getComputedStyle(rings, "::before").left);
    const {left, top, right, bottom} = rings.getBoundingClientRect();
    const areas = [{left: left - reach, top: top - reach, right: right + reach, bottom: bottom + reach}, face.querySelector(".rank-badge-slot").getBoundingClientRect()];
    const under = (box) => areas.some((area) => area.left < box.right && box.left < area.right && area.top < box.bottom && box.top < area.bottom);
    return all("#popup h2, #popup h3, #popup p, #popup .muted, #popup button").filter((node) => under(node.getBoundingClientRect())).map((node) => text(node));
  };
  const roomy = covered();
  face.style.margin = "0";
  const tight = covered();
  face.style.margin = "";
  const found = {warned, next, field: Boolean(body.querySelector('.account-pair input[name="code"]')), overflows: body.scrollWidth > body.clientWidth, nulls: text(body).split(/\\s+/u).includes("null"), covered: roomy, seen: tight.length > 0};
  link.click();
  await sleep(500);
  return found;
})()"""
CURSOR = """(async () => {@HELPERS@
  const code = await until(() => document.querySelector('#popup .account-pair input[name="code"]:focus'), 8000);
  const fold = code && code.closest("details");
  const body = document.querySelector("#popup .account-connections");
  const frame = code ? code.closest(".mic-frame") : body;
  const style = getComputedStyle(frame);
  const reach = parseFloat(style.outlineWidth) + parseFloat(style.outlineOffset);
  const [clip, box] = [body, frame].map((node) => node.getBoundingClientRect());
  return {cursor: Boolean(code), unfolded: fold ? fold.open : null, overflows: body.scrollWidth > body.clientWidth, ringed: reach > 0 && box.left - reach >= clip.left && box.right + reach <= clip.right};
})()"""
TYPED = """(async () => {@HELPERS@
  return {typed: document.querySelector('#popup .account-pair input[name="code"]').value};
})()"""
LINKED = """(async () => {@HELPERS@
  const shown = await until(() => document.querySelector('#popup .account-host[data-paired="true"] p code'), 15000);
  return {linked: text(shown), asks: Boolean(document.querySelector("#popup .account-host h3"))};
})()"""
MATRIX_OPEN = """(async () => {@HELPERS@
  document.querySelector('#popup [data-open="matrix"]').click();
  const field = await until(() => document.querySelector('#popup .acct-sheet[data-sheet="matrix"][data-step="server"] input[name="url"]'), 4000);
  if (!field) {
    return {error: "no Matrix sheet"};
  }
  const prefilled = field.value;
  field.focus();
  field.select();
  return {prefilled, focused: document.activeElement === field, readOnly: field.readOnly, disabled: field.disabled, list: Boolean(document.querySelector("#popup .account-services"))};
})()"""
MATRIX_TYPED = """(async () => {@HELPERS@
  const field = document.querySelector('#popup .acct-sheet[data-sheet="matrix"] input[name="url"]');
  const typed = field.value;
  field.form.requestSubmit();
  const way = await until(() => document.querySelector('#popup .acct-sheet[data-step="way"]'), 4000);
  const ways = way ? all("button[data-way]", way).map((node) => [node.dataset.way, text(node)]) : [];
  way.querySelector('[data-way="token"]').click();
  const token = await until(() => document.querySelector('#popup .acct-sheet[data-step="token"]'), 4000);
  const link = token.querySelector("a");
  const linkOut = link ? [link.href, link.target, link.rel] : null;
  const secret = token.querySelector('input[type="password"]');
  const tokenField = secret ? [secret.dataset.noHistory || "", secret.value] : null;
  const back = () => document.querySelector("#popup .acct-back").click();
  back();
  await until(() => document.querySelector('#popup .acct-sheet[data-step="way"]'), 2000);
  document.querySelector('#popup [data-way="login"]').click();
  const login = await until(() => document.querySelector('#popup .acct-sheet[data-step="login"]'), 2000);
  const loginFields = login ? all("input", login).map((node) => [node.name, node.type]) : [];
  back();
  back();
  const kept = document.querySelector('#popup .acct-sheet[data-step="server"] input[name="url"]').value;
  back();
  const list = await until(() => document.querySelector("#popup .account-services"), 2000);
  return {typed, ways, linkOut, tokenField, loginFields, kept, list: Boolean(list)};
})()"""
OTHERS = """(async () => {@HELPERS@
  const back = () => document.querySelector("#popup .acct-back").click();
  document.querySelector('#popup [data-open="openproject"]').click();
  const url = await until(() => document.querySelector('#popup .acct-sheet[data-sheet="openproject"] input[name="url"]'), 4000);
  url.value = "op.example";
  url.form.requestSubmit();
  const signin = await until(() => document.querySelector('#popup .acct-sheet[data-step="signin"]'), 4000);
  const order = all("button", signin).map((node) => text(node)).filter((words) => words && words !== "‹ Back");
  const client = signin.querySelector('details input[name="client_id"]');
  signin.querySelector(".acct-other").click();
  const token = await until(() => document.querySelector('#popup .acct-sheet[data-sheet="openproject"][data-step="token"]'), 4000);
  const opLink = token.querySelector("a");
  const opOut = opLink ? [opLink.href, opLink.target, opLink.rel] : null;
  const opSubmit = text(token.querySelector('button[type="submit"]'));
  back();
  back();
  back();
  await until(() => document.querySelector("#popup .account-services"), 2000);
  document.querySelector('#popup [data-open="github"]').click();
  const create = await until(() => document.querySelector('#popup .acct-sheet[data-sheet="github"][data-step="create"]'), 4000);
  const ghLink = create.querySelector("a");
  const ghOut = ghLink ? [ghLink.href, ghLink.target, ghLink.rel] : null;
  const permissions = all("[data-permission]", create).map((node) => text(node));
  const pasteBefore = Boolean(create.querySelector('input[type="password"]'));
  [...create.querySelectorAll("button")].find((node) => text(node).startsWith("I copied it")).click();
  const paste = await until(() => document.querySelector('#popup .acct-sheet[data-sheet="github"][data-step="paste"] input[type="password"]'), 4000);
  return {order, client: client ? client.value : null, opOut, opSubmit, ghOut, permissions, pasteBefore, paste: Boolean(paste)};
})()"""
CONFIRM = """(async () => {@HELPERS@
  const avatar = await until(() => document.getElementById("operator-avatar"), 8000);
  if (!avatar) {
    return {error: "no operator avatar"};
  }
  avatar.click();
  const box = await until(() => document.querySelector("#popup .account-confirm"), 8000);
  if (!box) {
    return {error: "no account confirmation"};
  }
  const said = text(box.querySelector("p"));
  await sleep(@PAUSE@);
  box.querySelector('button[data-confirm="@ACTION@"]').click();
  const gone = await until(() => !document.querySelector("#popup .account-confirm"), @WAIT@);
  return {said, gone: Boolean(gone)};
})()"""
POLL_OPEN = """(async () => {@HELPERS@
  const probe = {polls: [], reads: 0, swapped: false};
  window.pollProbe = probe;
  const realInterval = window.setInterval;
  window.setInterval = (callback, delay, ...rest) => {
    if (delay === Connections.POLL) {
      probe.polls.push(callback);
    }
    return realInterval(callback, delay, ...rest);
  };
  const realFetch = window.fetch;
  window.fetch = async (url, ...rest) => {
    const answer = await realFetch(url, ...rest);
    if (!String(url).startsWith("/api/connections")) {
      return answer;
    }
    probe.reads += 1;
    if (!probe.swapped) {
      return answer;
    }
    const data = await answer.json();
    data.services.matrix.account = "@polled:hs.test";
    return new Response(JSON.stringify(data), {status: 200, headers: {"Content-Type": "application/json"}});
  };
  document.getElementById("operator-avatar").click();
  const row = await until(() => document.querySelector('#popup .account-connections [data-service="matrix"][data-connected="true"]'), 8000);
  if (!row || !probe.polls.length) {
    return {error: row ? "no poll every Connections.POLL" : "no account popup"};
  }
  probe.swapped = true;
  const before = probe.reads;
  probe.polls[probe.polls.length - 1]();
  const polled = await until(() => text(document.querySelector('#popup [data-service="matrix"] .connection-state')).includes("@polled:hs.test"), 8000);
  document.querySelector('#popup [data-open="openproject"]').click();
  const field = await until(() => document.querySelector('#popup .acct-sheet[data-sheet="openproject"] input[name="url"]'), 4000);
  if (!field) {
    return {error: "no OpenProject sheet"};
  }
  field.focus();
  field.select();
  return {polled: Boolean(polled), read: probe.reads > before};
})()"""
POLL_KEEPS = """(async () => {@HELPERS@
  const probe = window.pollProbe;
  const field = document.querySelector('#popup .acct-sheet[data-sheet="openproject"] input[name="url"]');
  const typed = field ? field.value : null;
  const before = probe.reads;
  await probe.polls[probe.polls.length - 1]();
  const read = probe.reads > before;
  const after = document.querySelector('#popup .acct-sheet[data-sheet="openproject"] input[name="url"]');
  return {typed, read: Boolean(read), same: Boolean(field) && after === field, value: after ? after.value : null, focused: Boolean(after) && document.activeElement === after};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAccountPopup(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        services = {"matrix": {"connected": True, "account": "@me:hs.test", "expiry": None, "reason": "", "method": "token"},
                    "openproject": {"connected": False, "account": "", "expiry": None, "reason": "no OpenProject credential in the Secret Service", "method": ""}}
        status, _, body = self.host_call(self.pair_host(self.pin()), "POST", "/api/connect/status", {"services": services})
        self.assertEqual(status, 200, body)

    def test_chromium_opens_the_account_popup_from_the_avatar_with_every_service(self):
        probe = FLOW.replace("@HELPERS@", base.HELPERS)
        data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": probe, "shot": str(OUT / "chromium-account-popup.png")}], None)
        (OUT / "chromium-account-popup.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["open"], found)
        self.assertEqual(set(found["services"]), {"matrix", "openproject", "github", "gravatar"}, found)
        self.assertEqual(found["services"]["matrix"][0], "true", found)
        self.assertIn("@me:hs.test", found["services"]["matrix"][1], found)
        self.assertEqual(found["services"]["openproject"], ["false", "Not connected"], found)
        self.assertEqual(found["forms"], [], found)
        self.assertEqual(found["secrets"], [], found)

    def test_chromium_the_account_popup_shows_the_operator_in_three_rings_with_the_badge_0_general(self):
        data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": HEAD.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-account-head.png")}], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["priority"], found["colours"], found["place"], found["label"]), ("absolute", [True, True, True], "plate", "0"), found)
        self.assertRegex(found["tip"], r"^Level 1, General, priority 0, displayed as 0 in base 36", found)

    def test_chromium_the_60_second_poll_refreshes_the_rows_and_keeps_what_an_open_sheet_holds(self):
        steps = [
            {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": POLL_OPEN.replace("@HELPERS@", base.HELPERS)},
            {"width": 1366, "height": 768, "wait": 100, "type": "op.typed.example", "probe": POLL_KEEPS.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-account-poll.png")},
        ]
        data = self.drive(steps, None)
        (OUT / "chromium-account-poll.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        opened, kept = data["results"]
        self.assertEqual(opened, {"polled": True, "read": True}, opened)
        self.assertEqual(kept, {"typed": "op.typed.example", "read": True, "same": True, "value": "op.typed.example", "focused": True}, kept)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAccountServices(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def run_width(self, width: int, height: int) -> dict:
        steps = [
            {"width": width, "height": height, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": FAILING.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-account-services-{width}.png")},
            {"width": width, "height": height, "wait": 200, "probe": MATRIX_OPEN.replace("@HELPERS@", base.HELPERS)},
            {"width": width, "height": height, "wait": 100, "type": "https://matrix.example", "probe": MATRIX_TYPED.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-account-matrix-{width}.png")},
            {"width": width, "height": height, "wait": 100, "probe": OTHERS.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-account-github-{width}.png")},
        ]
        data = self.drive(steps, None)
        (OUT / f"chromium-account-services-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        return data

    def test_chromium_the_guided_steps_link_opens_a_service_and_the_button_adds_the_terminal_row(self):
        for width, height in WIDTHS:
            with self.subTest(width=width):
                self.scripts.calls.clear()
                step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?guided-{width}#home?open=account:openproject", "wait": 1500, "probe": GUIDED.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-account-guided-{width}.png")}
                data = self.drive([step], None)
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                [found] = data["results"]
                self.assertEqual(found, {"warned": True, "next": ["matrix", "openproject", "github"], "field": True, "overflows": False, "nulls": False, "covered": [], "seen": True}, found)
                self.assertEqual([args[:2] for _, args in self.scripts.calls if args[:1] == ["add"]], [["add", "connect-accounts"]])

    def test_chromium_the_terminals_link_puts_the_cursor_into_the_code_field_and_code_and_enter_link_the_computer(self):
        key = hostkey.generated()
        public = hostkey.public_of(key)
        code, offer = hostkey.pair_offer(key)
        status, _, body = self.host_call(key, "POST", "/api/host/offer", offer)
        self.assertEqual(status, 200, body)
        narrow, wide = [{"width": width, "height": height} for width, height in sorted(WIDTHS)]

        def opened(name: str, size: dict) -> dict:
            return {**size, "url": f"http://localhost:{self.port}/?{name}-{size['width']}#home?open=account:services", "wait": 1500, "probe": CURSOR, "shot": str(OUT / f"chromium-account-{name}-{size['width']}.png")}

        steps = [
            opened("code", narrow), opened("code", wide),
            {**wide, "wait": 100, "type": hostkey.shown_code(code), "probe": TYPED},
            {**wide, "wait": 100, "keys": ["Enter"], "probe": LINKED},
            opened("linked", wide), opened("linked", narrow),
        ]
        data = self.drive([{**step, "probe": step["probe"].replace("@HELPERS@", base.HELPERS)} for step in steps], self.authenticator())
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        unlinked = {"cursor": True, "unfolded": None, "overflows": False, "ringed": True}
        again = {**unlinked, "unfolded": True}
        self.assertEqual(data["results"], [unlinked, unlinked, {"typed": hostkey.shown_code(code)}, {"linked": hostkey.fingerprint(public["sign"], public["seal"]), "asks": False}, again, again])

    def test_chromium_lists_four_not_connected_rows_opens_each_sheet_and_retries_a_failed_read(self):
        for width, height in WIDTHS:
            with self.subTest(width=width):
                failing, opened, typed, others = self.run_width(width, height)["results"]
                self.assertEqual((failing["rows"], failing["retry"], failing["loading"], failing["unlabelled"]), (4, True, False, 0), failing)
                self.assertLess(failing["drawnIn"], 1000, failing)
                self.assertIn("could not be read", failing["failed"], failing)
                self.assertEqual({name: row[0] for name, row in failing["state"].items()}, dict.fromkeys(("matrix", "openproject", "github", "gravatar"), "false"), failing)
                self.assertEqual([row[2] for row in failing["state"].values()], ["Set up ›"] * 4, failing)
                self.assertEqual(opened, {"prefilled": "https://matrix.infinito.nexus", "focused": True, "readOnly": False, "disabled": False, "list": False}, opened)
                self.assertEqual(typed["typed"], "https://matrix.example", typed)
                self.assertEqual([way for way, _ in typed["ways"]], ["token", "login"], typed)
                self.assertEqual(typed["linkOut"][1:], ["_blank", "noopener noreferrer"], typed)
                self.assertEqual(typed["linkOut"][0].rstrip("/"), "https://element.example", typed)
                self.assertEqual(typed["tokenField"], ["password", ""], typed)
                self.assertEqual(typed["loginFields"], [["user", "text"], ["password", "password"]], typed)
                self.assertEqual((typed["kept"], typed["list"]), ("https://matrix.example", True), typed)
                self.assertEqual(others["order"][:2], ["Sign in with OpenProject", "Use an API token instead"], others)
                self.assertEqual(others["client"], "infinito-hub", others)
                self.assertEqual(others["opOut"], ["https://op.example/my/access_token", "_blank", "noopener noreferrer"], others)
                self.assertEqual(others["opSubmit"], "Connect with token", others)
                self.assertEqual(others["ghOut"], ["https://github.com/settings/personal-access-tokens/new", "_blank", "noopener noreferrer"], others)
                self.assertEqual(others["permissions"], ["Issues: Read-only", "Pull requests: Read and write", "Contents: Read-only"], others)
                self.assertEqual((others["pasteBefore"], others["paste"]), (False, True), others)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAccountConfirm(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.signer = self.pin()
        self.nonce = "c" * 43
        pending = {"nonce": self.nonce, "url": "https://op.example", "client_id": "infinito-hub", "account": "kevin", "expires": int(time.time()) + 600}
        status, _, body = self.host_call(self.pair_host(self.signer), "POST", "/api/connect/status", {"services": {}, "pending": pending})
        self.assertEqual(status, 200, body)

    def answer(self, action: str, pause: int = 0) -> dict:
        probe = CONFIRM.replace("@HELPERS@", base.HELPERS).replace("@ACTION@", action).replace("@PAUSE@", str(pause)).replace("@WAIT@", "5000" if pause else "15000")
        data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-account-{action}-{pause}.png")}], self.authenticator())
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        [found] = data["results"]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["said"], "Logged in as kevin. Is this your account?", found)
        return found

    def test_chromium_asks_whether_the_signed_in_account_is_yours_and_confirm_signs_that_account(self):
        self.assertTrue(self.answer("confirm")["gone"])
        self.assertIsNone(json.loads(self.get("/api/connections")[2])["pending"])
        [job] = self.httpd.hub.connects.jobs.values()
        self.assertEqual((job["method"], job["item"]["kind"], job["item"]["account"], job["item"]["nonce"]), ("confirm", "connect-account", "kevin", self.nonce))
        self.assertIsNotNone(job["proof"])

    def test_negative_control_a_sign_in_swapped_after_the_card_was_drawn_is_never_signed(self):
        hub = self.httpd.hub
        served = []
        view = hub.connections_view

        def counted() -> dict:
            served.append(True)
            return view()

        def swap() -> None:
            if served and "mallory" not in hub.connections_file().read_text(encoding="utf-8"):
                stored = json.loads(hub.connections_file().read_text(encoding="utf-8"))
                stored["pending"]["account"] = "mallory"
                hub.connections_file().write_text(json.dumps(stored), encoding="utf-8")

        with mock.patch.object(type(hub), "connections_view", lambda _hub: counted()):
            self.beside(swap)
            found = self.answer("confirm", 2000)
        self.assertFalse(found["gone"], found)
        self.assertEqual(hub.connects.jobs, {})
        self.assertEqual(json.loads(self.get("/api/connections")[2])["pending"]["account"], "mallory")

    def test_negative_control_cancel_signs_nothing_and_queues_the_discard(self):
        self.assertTrue(self.answer("cancel")["gone"])
        [job] = self.httpd.hub.connects.jobs.values()
        self.assertEqual((job["method"], job["item"]), ("cancel", {"nonce": self.nonce}))
        self.assertNotIn("proof", job)


if __name__ == "__main__":
    unittest.main()
