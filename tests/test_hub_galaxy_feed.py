from __future__ import annotations

import errno
import hashlib
import json
import socket
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

import hub_support
import planets
from hub_case import HubCase
from kvb_orchestrator.galaxy import orbits, sites, world
from kvb_orchestrator.github import GITHUB
from kvb_orchestrator.register import REGISTER
from kvb_orchestrator.resources import RESOURCES, SAMPLES
from test_hub_galaxy_model import (
    bare,
    checkout,
    commit,
    entry,
    pull,
    run_git,
    write_sample,
)

ONE = "github.com/alpha/one"
TWO = "github.com/alpha/two"
THREE = "git.example.org/beta/three"
FEED_KEYS = {"galaxy", "galaxies", "suns", "planets", "moons", "stations", "ships", "heroes", "hud", "orbits", "read_at"}
SURFACE_KEYS = {"readme", "ci", "release", "requirements", "issues", "tags", "workshop", "folders", "sites", "checkout"}
WALLS = "# 101 - Walls\n\n## Acceptance Criteria\n\n- [ ] one\n- [x] two\n- [ ] three\n"
DOORS = "# 102 - Doors\n\n## Acceptance Criteria\n\n- [ ] one\n- [ ] two\n"
ROOF = "# 103 - Roof\n\n## Acceptance Criteria\n\n- [x] one\n"
TAGS = 5
SURFACE_SECONDS = 0.5
LOOPBACK = "127.0.0.1"


def orbits_of(answer: dict) -> list:
    return [(one["id"], one["orbit"]) for kind in ("suns", "planets", "moons") for one in answer[kind]]


class GalaxyHubCase(HubCase):
    def posted(self) -> list[str]:
        """Returns:
            The planets one run of the host client (client/planets.py)
            posted the facts of, signed by a freshly paired host key.
        """
        return planets.cycle(f"http://{LOOPBACK}:{self.port}", self.pair_host(self.pin()), self.tree_file)

    def read(self, path: str) -> dict:
        status, _, body = self.get(path)
        self.assertEqual(status, 200, body[:300])
        return json.loads(body)


class TestGalaxyFeed(GalaxyHubCase):
    def world(self) -> tuple[Path, Path]:
        """Returns:
            (checkout, worktree) of ONE in a tree of two suns, three planets
            and five branches: ONE holds a README, three requirements, five
            tags and two worktrees, and the task of requirement 103 has a
            merged pull request.
        """
        now = int(time.time())
        root = self.outside / "scan"
        one = root / ONE
        checkout(one, {"README.md": "# One\n", "docs/requirements/101-walls.md": WALLS, "docs/requirements/102-doors.md": DOORS, "docs/requirements/103-roof.md": ROOF, "src/app.py": "print()\n"}, now - 7200)
        for at in range(TAGS):
            run_git(one, ["tag", "-a", "-m", f"v0.{at}.0", f"v0.{at}.0"], now - 7200 + at * 60)
        worktree = self.outside / "worktrees" / "one-feature-x"
        run_git(one, ["worktree", "add", "-q", "-b", "feature/x", str(worktree)], now - 3600)
        tip = commit(worktree, {"src/x.py": "x = 1\n"}, now - 3600)
        main = run_git(one, ["rev-parse", "main"], now)
        repos = [
            entry(one, [hub_support.scan_item("main", str(one), "unmerged", main), hub_support.scan_item("feature/x", str(worktree), "unmerged", tip)]),
            bare(root / TWO, ["main", "dev"]),
            bare(root / THREE, ["main"]),
        ]
        self.tree_file.write_text(json.dumps({"generated_at": hub_support.iso(now), "delete_ready": False, "delete_reason": "", "repos": repos}), encoding="utf-8")
        self.write_council({REGISTER: {"req-103-roof": {"title": "103 roof", "status": "done", "workdir": str(one), "branch": "feature/103", "updated": hub_support.iso(now - 600)}}})
        ci = {"alpha/one": {"state": "green", "ts": now - 60, "tags": [], "merged": []}}
        write_sample(self.kept / GITHUB, {"t": now, "viewer": "alpha", "prs": [pull("alpha/one", "feature/103", "MERGED", "SUCCESS")], "issues": [], "ci": ci})
        return one, worktree

    def refuse_sockets(self) -> None:
        real_connect, real_connect_ex, real_lookup = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo
        hub = (LOOPBACK, self.port)

        def connect(sock: socket.socket, address: object) -> None:
            if address != hub:
                raise ConnectionRefusedError(f"outbound socket refused in the test: {address!r}")
            real_connect(sock, address)

        def connect_ex(sock: socket.socket, address: object) -> int:
            return real_connect_ex(sock, address) if address == hub else errno.ECONNREFUSED

        def lookup(host: object, *rest: object, **named: object) -> list:
            if host != LOOPBACK:
                raise socket.gaierror(f"name lookup refused in the test: {host!r}")
            return real_lookup(host, *rest, **named)

        for patch in (mock.patch.object(socket.socket, "connect", connect), mock.patch.object(socket.socket, "connect_ex", connect_ex), mock.patch.object(socket, "getaddrinfo", lookup)):
            patch.start()
            self.addCleanup(patch.stop)

    def digest(self) -> str:
        hashed = hashlib.sha256()
        files = sorted(path for root in (self.council, self.state, self.kept, self.tree_file.parent) for path in root.rglob("*") if path.is_file())
        for path in files:
            hashed.update(f"{path}\0".encode() + path.read_bytes())
        return hashed.hexdigest()

    def test_the_feed_holds_two_suns_three_planets_and_five_moons_with_every_socket_refused(self):
        self.world()
        self.assertEqual(sorted(self.posted()), sorted([ONE, TWO, THREE]))
        self.refuse_sockets()
        found = self.read(world.VIEW_ROUTE)
        self.assertTrue(FEED_KEYS <= set(found), sorted(found))
        self.assertEqual((len(found["suns"]), len(found["planets"]), len(found["moons"]), found["orbits"]), (2, 3, 5, "ok"))
        planets_by_id = {one["id"]: one for one in found["planets"]}
        self.assertEqual((planets_by_id[ONE]["ci"], planets_by_id[ONE]["sites"], planets_by_id[TWO]["size"]), ("green", 2, None))
        self.assertGreater(planets_by_id[ONE]["size"], 0)
        moons = {one["id"]: one["distance"] for one in found["moons"]}
        self.assertEqual((moons[f"{ONE}@main"], moons[f"{ONE}@feature/x"], moons[f"{TWO}@dev"]), (0, 1, None))

    def test_without_a_post_of_the_host_client_the_feed_and_the_surface_read_no_checkout(self):
        self.world()
        found = self.read(world.VIEW_ROUTE)
        planets_by_id = {one["id"]: one for one in found["planets"]}
        moons = {one["id"]: one["distance"] for one in found["moons"]}
        self.assertEqual((planets_by_id[ONE]["size"], moons[f"{ONE}@feature/x"]), (None, None))
        town = self.read(f"{world.SURFACE_ROUTE}?planet={quote(ONE)}")
        self.assertEqual((town["checkout"], town["readme"], town["requirements"], town["folders"]), (False, None, None, None))

    def test_a_post_to_a_galaxy_read_route_answers_405_from_the_page_and_403_without_its_guard_and_changes_no_file(self):
        self.world()
        self.read(world.VIEW_ROUTE)
        before = self.digest()
        answers = [self.post_json(route, {}, self.guard(self.host)) for route in world.ROUTES]
        self.assertEqual([(status, headers["allow"]) for status, headers, _ in answers], [(405, "GET")] * len(world.ROUTES))
        self.assertEqual([self.post_json(route, {}, self.local())[0] for route in world.ROUTES], [403] * len(world.ROUTES))
        self.assertEqual(self.digest(), before)

    def test_the_hud_heat_reads_the_newest_sample_and_the_queues_load_limits_and_is_null_without_a_sample(self):
        self.world()
        self.assertIsNone(self.read(world.VIEW_ROUTE)["hud"]["heat"])
        now = time.time()
        (self.kept / RESOURCES).mkdir(exist_ok=True)
        (self.kept / RESOURCES / SAMPLES).write_text(self.jsonl([{"t": now - 120, "temp_c": 70.0}, {"t": now - 30, "temp_c": 91.0}]), encoding="utf-8")
        learned = {"learned": {"load_limits": {"temp_cap_c": 95, "light_span_c": 10}}}
        with mock.patch.object(self.httpd.hub.queue_order, "learned", return_value=learned):
            heat = self.read(world.VIEW_ROUTE)["hud"]["heat"]
        self.assertEqual(heat, {"temp": 91.0, "light": 85.0, "cap": 95.0, "held": True})

    def test_the_orbit_file_survives_a_hub_restart_with_identical_slots(self):
        self.world()
        first = self.read(world.VIEW_ROUTE)
        stored = (self.council / orbits.ORBITS_FILE).read_bytes()
        with mock.patch.object(orbits, "opened", set()):
            again = self.read(world.VIEW_ROUTE)
        self.assertEqual(orbits_of(again), orbits_of(first))
        self.assertEqual((self.council / orbits.ORBITS_FILE).read_bytes(), stored)

    def test_the_surface_of_a_fixture_checkout_holds_every_key_and_both_unfinished_sites(self):
        one, worktree = self.world()
        self.posted()
        found = self.read(f"{world.SURFACE_ROUTE}?planet={quote(ONE)}")
        self.assertTrue(SURFACE_KEYS <= set(found), sorted(found))
        self.assertEqual((found["readme"]["text"], found["ci"], found["checkout"]), ("# One\n", "green", True))
        self.assertEqual([(book["number"], book["open"], book["total"]) for book in found["requirements"]], [(101, 2, 3), (102, 2, 2), (103, 0, 1)])
        self.assertEqual([tag["name"] for tag in found["tags"]], [f"v0.{at}.0" for at in reversed(range(TAGS))])
        self.assertEqual([bridge["worktrees"] for bridge in found["workshop"]], [[str(one)], [str(worktree)]])
        self.assertEqual([site["number"] for site in found["sites"] if site["stage"] in sites.UNFINISHED], [101, 102])

    def test_an_unknown_planet_answers_404_and_an_id_with_extra_separators_400(self):
        self.world()
        cases = {f"planet={quote('github.com/alpha/nine')}": 404, f"planet={quote(ONE + '/extra')}": 400, f"moon={quote(ONE + '@gone')}": 404, f"moon={quote(ONE)}": 400, "": 400}
        self.assertEqual({query: self.get(f"{world.SURFACE_ROUTE}?{query}")[0] for query in cases}, cases)

    def test_the_surface_of_the_real_skills_checkout_answers_within_half_a_second_once_its_facts_are_posted(self):
        head = run_git(hub_support.REPO_ROOT, ["rev-parse", "HEAD"], int(time.time()))
        name = "/".join(hub_support.REPO_ROOT.parts[-3:])
        repos = [entry(hub_support.REPO_ROOT, [hub_support.scan_item("main", str(hub_support.REPO_ROOT), "unmerged", head)])]
        self.tree_file.write_text(json.dumps({"generated_at": hub_support.iso(time.time()), "delete_ready": False, "delete_reason": "", "repos": repos}), encoding="utf-8")
        started = time.perf_counter()
        self.assertEqual(self.posted(), [name])
        client = time.perf_counter() - started
        timings = []
        for _ in range(2):
            started = time.perf_counter()
            status, _, body = self.get(f"{world.SURFACE_ROUTE}?planet={quote(name)}")
            timings.append(time.perf_counter() - started)
        found = json.loads(body)
        print(f"galaxy facts of {name}: client {client * 1000:.0f} ms; surface cold {timings[0] * 1000:.0f} ms, warm {timings[1] * 1000:.0f} ms, {len(body)} bytes, {len(found['requirements'])} requirements, {len(found['sites'])} sites")
        self.assertEqual(status, 200, body[:300])
        self.assertTrue(found["checkout"])
        self.assertLess(timings[1], SURFACE_SECONDS, timings)


if __name__ == "__main__":
    unittest.main()
