from __future__ import annotations

import datetime
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator import harbour_steer, skill_scripts
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.register import REGISTER, read_register
from kvb_orchestrator.skill_scripts import OPERATOR_SCRIPT
from test_hub_sso import SUBJECT, SsoCase

FRESH = "github.com/me/fresh-pier"
TASK = "operator/harbour-pier-" + hashlib.sha256(b"github.com/me/fresh-pier").hexdigest()[:12]
DIGEST = hashlib.sha256(b"env pkgmgr create github.com/me/fresh-pier").hexdigest()
DEMO = "github.com/me/demo"
SHIFT = {"kind": "piers", "name": DEMO, "dx": 1, "expect": None}


def scanned(case: HubCase, age: float | None = 0.0) -> None:
    """Args:
        case: a hub test whose tree file holds the sample tree.
        age: how many seconds before now the tree says it was scanned, None
            for a tree without a scan time.
    """
    data = json.loads(case.tree_file.read_text(encoding="utf-8"))
    data["generated_at"] = None if age is None else datetime.datetime.fromtimestamp(time.time() - age, datetime.UTC).isoformat(timespec="seconds")
    case.tree_file.write_text(json.dumps(data), encoding="utf-8")


def real_adds(case: HubCase) -> list[list[str]]:
    """Args:
        case: a hub test whose operator.py add runs for real in its council.

    Returns:
        The argument lists of every add, in order, as the case's hub sends them.
    """
    real = skill_scripts.Scripts(skills=REPO_ROOT / "skills", council=case.council, home=case.state.parent)
    fake, adds = case.scripts.run, []

    def run(script: str, args: list[str]) -> dict:
        if (script, args[:1]) != (OPERATOR_SCRIPT, ["add"]):
            return fake(script, args)
        adds.append(args)
        return real.run(script, args)

    case.scripts.run = run
    return adds


def adders(council: Path, repo: str) -> dict[str, list[str]]:
    rows = read_register(council / REGISTER).items()
    return {task: [name for name, letters in row["roles"].items() if "A" in letters] for task, row in rows if row.get("title") == harbour_steer.command_of(repo) and row.get("status") not in ("done", "stopped")}


class TestHarbourRoutes(HubCase):
    def setUp(self):
        super().setUp()
        self.write_tree()
        scanned(self)
        self.write_council({REGISTER: {}})
        self.adds = real_adds(self)

    def view(self) -> dict:
        status, _, answer = self.get("/api/harbour")
        self.assertEqual(status, 200, answer)
        return json.loads(answer)

    def add(self, repo: object) -> tuple[int, object]:
        status, _, answer = self.post_json(harbour_steer.PIER_ROUTE, {"repo": repo}, self.guard(self.host))
        return status, json.loads(answer) if answer.startswith(b"{") else answer.decode()

    def test_the_harbour_view_is_read_only_names_the_steering_routes_and_shows_the_offset_sent(self):
        first, second = self.view(), self.view()
        self.assertEqual(first["piers"], second["piers"])
        self.assertFalse((self.council / harbour_steer.PIERS_FILE).exists())
        routes = {"pier": "/api/harbour/pier", "move": "/api/harbour/move", "quay": "/api/harbour/quay"}
        self.assertEqual((first["routes"], first["building"], first["piers"]["moved"]), (routes, [], {"piers": {}, "halls": {}}))
        self.assertEqual(self.post_json(harbour_steer.QUAY_ROUTE, {}, self.guard(self.host))[0], 200)
        self.assertEqual(self.post_json(harbour_steer.MOVE_ROUTE, SHIFT, self.guard(self.host))[0], 200)
        self.assertEqual(self.view()["piers"]["moved"], {"piers": {DEMO: 1}, "halls": {}})

    def test_every_steering_route_needs_the_guard_and_its_own_origin_and_answers_a_get_as_post_only(self):
        payloads = {harbour_steer.PIER_ROUTE: {"repo": FRESH}, harbour_steer.MOVE_ROUTE: SHIFT, harbour_steer.QUAY_ROUTE: {}}
        foreign = {**self.guard(self.host), "Origin": "http://evil.example"}
        for route, payload in payloads.items():
            with self.subTest(route=route):
                self.assertEqual(self.post_json(route, payload, {"Host": self.host})[0], 403)
                self.assertEqual(self.post_json(route, payload, foreign)[0], 403)
                self.assertEqual(self.get(route)[0], 405)
        self.assertFalse((self.council / harbour_steer.PIERS_FILE).exists())
        self.assertEqual(self.post_json(harbour_steer.QUAY_ROUTE, {}, self.guard(self.host))[0], 200)
        self.assertEqual(harbour_steer.stored(self.council)["order"], [DEMO, "scan/outside/elsewhere"])
        status, _, answer = self.call("POST", harbour_steer.MOVE_ROUTE, b'{"kind": "piers", "name": "' + DEMO.encode() + b'", "dx": 1' + b"0" * 400 + b', "expect": null}', {**self.guard(self.host), "Content-Type": "application/json"})
        self.assertEqual(status, 400, answer)
        self.assertEqual(self.adds, [])

    def test_a_new_pier_answers_its_own_row_and_the_commands_digest_and_a_second_add_answers_its_task(self):
        status, answer = self.add(FRESH)
        self.assertEqual(status, 201, answer)
        self.assertEqual(answer, {"task": TASK, "repo": FRESH, "status": "queued", "sha256": DIGEST, "directory": "/"})
        self.assertEqual(adders(self.council, FRESH), {TASK: ["Harbour page"]})
        self.assertEqual(self.view()["building"], [FRESH])
        self.assertEqual(self.add(FRESH), (409, {"repo": FRESH, "status": "building", "task": TASK}))
        self.assertEqual(len(self.adds), 1)

    def test_a_row_already_at_the_piers_slot_never_reaches_the_answer(self):
        other = {"title": "id", "workdir": tempfile.gettempdir(), "description": "x", "check": "manual", "status": "queued"}
        for roles in ({"Harbour page": "A"}, {"Ann": "A"}):
            with self.subTest(roles=roles):
                self.write_council({REGISTER: {TASK: {**other, "roles": roles}}})
                status, answer = self.add(FRESH)
                self.assertEqual((status, answer["task"], answer["sha256"], answer["directory"]), (201, TASK, DIGEST, "/"))
                self.assertEqual(adders(self.council, FRESH), {TASK: ["Harbour page"]})
        self.write_council({REGISTER: {TASK: {**other, "title": "env pkgmgr create github.com/me/fresh-pier", "roles": {"Ann": "A"}}}})
        self.assertEqual(self.add(FRESH), (409, {"repo": FRESH, "status": "building", "task": TASK}))

    def test_the_own_row_check_finds_a_principal_name_the_register_shortens_and_refuses_another_adder(self):
        tree, real = self.httpd.hub.tree.get(), self.scripts.run

        def stolen(script: str, args: list[str]) -> dict:
            done = real(script, args)
            rows = read_register(self.council / REGISTER)
            self.write_council({REGISTER: {task: {**row, "roles": {"Ann": "A"}} for task, row in rows.items()}})
            return done

        self.scripts.run = stolen
        with self.assertRaises(ToolError):
            harbour_steer.add_pier(self.scripts, self.council, tree, "Harbour page for kevin", json.dumps({"repo": "github.com/me/stolen"}).encode())
        self.scripts.run = real
        for at, origin in enumerate(("Harbour page for x (y)", "Harbour page for Kevin session", "Harbour page for kevin")):
            with self.subTest(origin=origin):
                answer = harbour_steer.add_pier(self.scripts, self.council, tree, origin, json.dumps({"repo": f"github.com/me/named-{at}"}).encode())
                self.assertEqual((answer["status"], answer["directory"]), ("queued", "/"))

    def test_an_add_that_leaves_no_row_of_its_own_is_refused_and_approves_nothing(self):
        real = self.scripts.run
        self.scripts.run = lambda script, args: {"code": 0, "stdout": "joined operator/agent-made", "stderr": ""} if args[:1] == ["add"] else real(script, args)
        self.assertEqual(self.add(FRESH)[0], 400)
        self.assertEqual(adders(self.council, FRESH), {})
        self.scripts.run = real
        self.assertEqual(self.add(FRESH)[0], 201)

    def test_a_row_another_session_added_for_the_same_command_is_the_one_answered(self):
        self.write_council({REGISTER: {"operator/agent-made": {"title": harbour_steer.command_of(FRESH), "workdir": "/", "description": "x", "check": "manual", "status": "queued"}}})
        self.assertEqual(self.add(FRESH), (409, {"repo": FRESH, "status": "building", "task": "operator/agent-made"}))
        self.assertEqual(self.adds, [])

    def test_three_harbour_rows_wait_at_most_whatever_agents_add_and_an_ended_one_frees_a_place(self):
        agents = {f"operator/agent-{at}": {"title": harbour_steer.command_of(f"github.com/me/agent-{at}"), "workdir": "/", "status": "queued", "roles": {"Ann": "A"}} for at in range(3)}
        self.write_council({REGISTER: agents})
        names = [f"github.com/me/pier-{at}" for at in range(4)]
        for name in names[:3]:
            self.assertEqual(self.add(name)[0], 201)
        self.assertEqual(self.add(names[3]), (409, {"repo": names[3], "status": "full", "waiting": 3}))
        self.assertEqual(len(self.adds), 3)
        rows = read_register(self.council / REGISTER)
        (task,) = adders(self.council, names[0])
        self.write_council({REGISTER: {**rows, task: {**rows[task], "status": "done"}}})
        self.assertEqual(self.add(names[3])[0], 201)

    def test_an_add_waits_for_a_readable_tree_scanned_within_the_last_five_minutes_and_not_dated_ahead(self):
        for age in (6 * 60, -3600, None):
            with self.subTest(age=age):
                scanned(self, age)
                self.assertEqual(self.add(FRESH)[0], 503)
        self.tree_file.unlink()
        self.assertEqual(self.add(FRESH)[0], 503)
        self.assertEqual(self.adds, [])
        self.write_tree()
        scanned(self, 60)
        self.assertEqual(self.add(FRESH)[0], 201)

    def test_a_name_in_another_case_with_a_port_too_long_or_with_shell_or_path_parts_never_reaches_a_command(self):
        self.assertEqual(self.add("github.com/ME/demo"), (409, {"repo": "github.com/ME/demo", "status": "exists"}))
        self.assertEqual(self.add("github.com:2222/me/demo")[0], 400)
        host = ".".join(["a" * 60] * 4) + ".com"
        over = f"{host}/{'o' * 39}/{'n' * 13}"
        self.assertEqual(len(over), 301)
        for bad in (over, f"{'a' * 250}.com/me/x", f"github.com/{'o' * 40}/x", f"github.com/me/{'n' * 101}", "github.com/me/Upper", "github.com/me/dotted.name", "github.com/me/x.git",
                    "x;rm -rf ~", "github.com/me/a b", "github.com/me/$(id)", "github.com/me/`id`", "github.com/../x", "../etc/passwd", "github.com/me/..", "/github.com/me/x",
                    "github.com/me/x/y", "github.com/me/x\n", "github.com/-me/x", "", 5, None):
            with self.subTest(name=str(bad)[:40]):
                self.assertEqual(self.add(bad)[0], 400)
        self.assertEqual(self.post_json(harbour_steer.PIER_ROUTE, {"repo": FRESH, "command": "id"}, self.guard(self.host))[0], 400)
        self.assertEqual(self.adds, [])


class TestHarbourRoutesUnderSso(SsoCase):
    def setUp(self):
        super().setUp()
        self.configure()
        self.person = self.principal("Kevin", "internal", ["operator"], SUBJECT)
        self.write_tree()
        scanned(self)
        self.write_council({REGISTER: {}})
        self.adds = real_adds(self)
        self.tab = self.login()

    def send(self, route: str, payload: dict) -> int:
        return self.browse("POST", route, self.tab, self.guarded(), json.dumps(payload).encode())[0]

    def test_a_session_that_ends_after_the_admit_answers_401_on_every_steering_route_and_changes_nothing(self):
        requests = {harbour_steer.QUAY_ROUTE: {}, harbour_steer.MOVE_ROUTE: SHIFT, harbour_steer.PIER_ROUTE: {"repo": FRESH}}
        real, calls = type(self.hub).sso_session, []

        def lapsing(hub: object, token: str, cookie: str, now: float) -> dict | None:
            calls.append(now)
            return real(hub, token, cookie, now) if len(calls) == 1 else None

        for route, payload in requests.items():
            calls.clear()
            with self.subTest(route=route), mock.patch.object(type(self.hub), "sso_session", lapsing):
                self.assertEqual(self.send(route, payload), 401)
        self.assertEqual((self.adds, (self.council / harbour_steer.PIERS_FILE).exists()), ([], False))
        self.assertEqual([self.send(route, payload) for route, payload in requests.items()], [200, 200, 201])
        self.assertEqual(harbour_steer.stored(self.council)["moved"], {self.person: {"piers": {DEMO: 1}, "halls": {}}})

    def test_a_new_pier_row_names_the_harbour_page_and_the_signed_in_principal(self):
        self.assertEqual(self.send(harbour_steer.PIER_ROUTE, {"repo": FRESH}), 201)
        self.assertEqual(list(adders(self.council, FRESH).values()), [[f"Harbour page for {self.person}"]])


if __name__ == "__main__":
    unittest.main()
