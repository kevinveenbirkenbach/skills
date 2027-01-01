from __future__ import annotations

import json
import secrets
import time
from unittest import main, mock
from urllib.parse import quote

from hub_case import HubCase
from hub_support import REPO_ROOT, iso, signing
from kvb_orchestrator.galaxy import orders, sites, world
from kvb_orchestrator.jobs import AGENT_JOB
from kvb_orchestrator.register import REGISTER, read_register, status_of
from kvb_orchestrator.skill_scripts import RASCI, Scripts
from test_hub_galaxy_model import bare, checkout, run_git

ONE = "github.com/alpha/one"
TWO = "github.com/alpha/two"
TITLE = "Dock for the cargo ships"
INTENT = "Ships need a dock.\nOne more line."
FIELDS = {"planet": ONE, "title": TITLE, "intent": INTENT}
SURROGATES = (chr(0xD800), chr(0xDC80))


class TestGalaxyOrders(HubCase):
    def setUp(self):
        super().setUp()
        root = self.outside / "scan"
        repos = [bare(root / ONE, ["main"]), bare(root / TWO, ["main"])]
        self.tree_file.write_text(json.dumps({"generated_at": iso(time.time()), "delete_ready": False, "delete_reason": "", "repos": repos}), encoding="utf-8")
        real = Scripts(skills=REPO_ROOT / "skills", council=self.council, home=self.outside)
        patch = mock.patch.object(self.scripts, "run", side_effect=real.run)
        self.runs = patch.start()
        self.addCleanup(patch.stop)
        self.signer = self.pin()

    def proof_for(self, fields: dict) -> dict:
        status, _, body = self.post_json(orders.SIGN_ROUTE, fields, self.guard(self.host))
        self.assertEqual(status, 200, body)
        return self.signer.proof(json.loads(body)["payload"], self.origin)

    def order(self, fields: dict, proof: object) -> tuple[int, bytes]:
        status, _, body = self.post_json(orders.ORDER_ROUTE, {**fields, "proof": proof}, self.guard(self.host))
        return status, body

    def read(self, path: str) -> dict:
        status, _, body = self.get(path)
        self.assertEqual(status, 200, body[:300])
        return json.loads(body)

    def test_a_signed_order_adds_one_requirement_task_and_the_surface_shows_its_staked_plot(self):
        status, body = self.order(FIELDS, self.proof_for(FIELDS))
        self.assertEqual(status, 200, body)
        task = json.loads(body)["task"]
        row = read_register(self.council / REGISTER)[task]
        self.assertEqual((row["title"], row["description"], row["kind"], row["repo"], status_of(row), row.get("worker")), (TITLE, INTENT, "requirement", ONE, "queued", None))
        self.assertEqual([(call.args[0], call.args[1][:2]) for call in self.runs.call_args_list], [(RASCI, ["set", task])])
        found = self.read(f"{world.SURFACE_ROUTE}?planet={quote(ONE)}")["sites"]
        self.assertEqual([(site["task"], site["stage"], site["title"]) for site in found], [(task, sites.STAGES[0], TITLE)])
        counts = {planet["id"]: planet["sites"] for planet in self.read(world.VIEW_ROUTE)["planets"]}
        self.assertEqual(counts, {ONE: 1, TWO: 0})

    def test_the_signature_alone_starts_no_agent_and_leaves_the_checkout_as_it_was(self):
        path = self.outside / "scan" / ONE
        head = checkout(path, {"docs/requirements/101-dock.md": "# 101 - Dock\n"}, int(time.time()))
        self.claim("s1", "Skills session")
        before = [claim["agent"] for claim in self.read("/api/state")["claims"]]
        status, body = self.order(FIELDS, self.proof_for(FIELDS))
        self.assertEqual(status, 200, body)
        self.assertEqual([job for job in self.httpd.hub.jobs.listed() if job.get("kind") == AGENT_JOB], [])
        self.assertEqual(([claim["agent"] for claim in self.read("/api/state")["claims"]], before), (["Skills"], ["Skills"]))
        self.assertEqual((run_git(path, ["status", "--porcelain"], 0), run_git(path, ["rev-parse", "HEAD"], 0)), ("", head))

    def test_a_replayed_proof_answers_409_and_adds_no_second_task(self):
        proof = self.proof_for(FIELDS)
        first, again = self.order(FIELDS, proof), self.order(FIELDS, proof)
        self.assertEqual((first[0], again[0], json.loads(again[1])), (200, 409, orders.REPLAYED))
        self.assertEqual(len(read_register(self.council / REGISTER)), 1)

    def test_no_proof_or_one_for_another_order_answers_403_and_writes_no_task(self):
        other = self.proof_for({**FIELDS, "title": f"{TITLE} two"})
        answers = [self.order(FIELDS, proof)[0] for proof in (None, other, {"payload": {}, "assertion": {}})]
        answers.append(self.post_json(orders.ORDER_ROUTE, FIELDS, self.guard(self.host))[0])
        self.assertEqual(answers, [403, 403, 403, 403])
        self.assertEqual((read_register(self.council / REGISTER), self.runs.call_args_list), ({}, []))

    def test_bad_input_answers_400_and_a_planet_the_feed_does_not_know_404_on_both_routes(self):
        cases = [
            ({**FIELDS, "title": "two\nlines"}, 400),
            ({**FIELDS, "title": "x" * 121}, 400),
            ({**FIELDS, "intent": ""}, 400),
            ({**FIELDS, "intent": "x" * 2001}, 400),
            ({**FIELDS, "intent": f"zero{chr(0x200B)}width"}, 400),
            ({**FIELDS, "extra": 1}, 400),
            ({"planet": ONE, "title": TITLE}, 400),
            ({**FIELDS, "planet": "github.com/alpha"}, 400),
            ({**FIELDS, "planet": "github.com/alpha/nine"}, 404),
        ]
        signs = [self.post_json(orders.SIGN_ROUTE, fields, self.guard(self.host))[0] for fields, _ in cases]
        placed = [self.order(fields, None)[0] for fields, _ in cases]
        expected = [status for _, status in cases]
        self.assertEqual((signs, placed), (expected, expected))
        self.assertEqual(self.runs.call_args_list, [])

    def test_a_lone_surrogate_answers_400_before_its_own_signed_proof_is_used_and_rasci_never_runs(self):
        for surrogate in SURROGATES:
            for field in ("title", "intent"):
                changed = {**FIELDS, field: f"Dock {surrogate}"}
                item = orders.item(changed["planet"], changed["title"], changed["intent"])
                payload = signing.approval_payload([signing.item_hash(item)], secrets.token_hex(16), int(time.time()) + signing.lifetime([item]))
                proof = self.signer.proof(payload, self.origin)
                with self.subTest(field=field, surrogate=hex(ord(surrogate))):
                    self.assertEqual(self.post_json(orders.SIGN_ROUTE, changed, self.guard(self.host))[0], 400)
                    self.assertEqual([self.order(changed, proof)[0] for _ in range(2)], [400, 400])
        self.assertEqual(self.runs.call_args_list, [])

    def test_a_post_without_the_same_origin_guard_answers_403(self):
        answers = [self.post_json(route, FIELDS, self.local())[0] for route in (orders.SIGN_ROUTE, orders.ORDER_ROUTE)]
        self.assertEqual(answers, [403, 403])


if __name__ == "__main__":
    main()
