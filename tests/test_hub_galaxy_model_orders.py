from __future__ import annotations

import argparse
import json
import secrets
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from hub_support import REPO_ROOT, iso, key, signing
from kvb_orchestrator import tasks
from kvb_orchestrator.errors import Conflict, ToolError, Unsigned
from kvb_orchestrator.galaxy import orders, sites
from kvb_orchestrator.register import REGISTER, read_register, status_of
from kvb_orchestrator.skill_scripts import RASCI, Scripts, script_module, task_pattern
from test_hub_page_signatures import PARITY, TEMPLATES

PLANET = "github.com/alpha/one"
TITLE = "Dock 42: a pier for the naïve café & more"
INTENT = "Build a dock.\n\tWith a second line."
TASK = "order/abcdefgh-dock"
PORT = 8765
NEW_SET_OPTIONS = ("--kind", "--for-repo")


def argv(task: str, **changed: str) -> list[str]:
    fields = {"planet": PLANET, "title": TITLE, "intent": INTENT, **changed}
    return orders.args_of(task, orders.item(fields["planet"], fields["title"], fields["intent"]))


def set_parser() -> argparse.ArgumentParser:
    rasci = script_module(REPO_ROOT / "skills" / RASCI)
    return rasci.setoptions.set_parser(argparse.ArgumentParser(prog="set"), rasci.TEXT_FIELDS, (*rasci.LIST_FIELDS.values(), "artifact"), rasci.STATUSES)


def shortest_prefix(option: str, options: list[str]) -> str:
    """Returns:
        The shortest prefix of option no other of options starts with.
    """
    return next(option[:end] for end in range(3, len(option) + 1) if not any(other != option and other.startswith(option[:end]) for other in options))


def given(action: argparse.Action, name: str) -> list[str]:
    """Returns:
        The arguments that set action through the option name: the name
        alone for a flag, else name=value with a value the action takes.
    """
    if action.nargs == 0:
        return [name]
    return [f"{name}={action.choices[0] if action.choices else '1'}"]


class TestOrderArgv(unittest.TestCase):
    def test_the_hub_argv_of_a_build_order_passes_the_validator_unchanged(self):
        for title, intent in ((TITLE, INTENT), ("--status=done", "-x"), ("x" * 120, "y\n" * 1000)):
            task = orders.task_of(title, orders.token())
            built = argv(task, title=title, intent=intent)
            with self.subTest(title=title[:20]):
                self.assertEqual(orders.checked(task, built), built)

    def test_the_validator_refuses_every_other_task_and_argv(self):
        good = argv(TASK)
        cases = {
            "slug outside order/": ("work/abcdefgh-dock", argv("work/abcdefgh-dock")),
            "seven letters": ("order/abcdefg-dock", argv("order/abcdefg-dock")),
            "upper case": ("order/ABCDEFGH-dock", argv("order/ABCDEFGH-dock")),
            "trailing dash": ("order/abcdefgh-dock-", argv("order/abcdefgh-dock-")),
            "double dash": ("order/abcdefgh--dock", argv("order/abcdefgh--dock")),
            "words too long": (f"order/abcdefgh-{'a' * 49}", argv(f"order/abcdefgh-{'a' * 49}")),
            "other verb": (TASK, ["get", *good[1:]]),
            "other task": (TASK, ["set", "order/zzzzzzzz-dock", *good[2:]]),
            "flags swapped": (TASK, [*good[:2], good[3], good[2], *good[4:]]),
            "extra flag": (TASK, [*good, "--status=done"]),
            "missing flag": (TASK, good[:-1]),
            "other kind": (TASK, [*good[:4], "--kind=implementation", good[5]]),
            "repo flag of the old name": (TASK, [*good[:5], good[5].replace("--for-repo=", "--repo=")]),
            "title of two lines": (TASK, argv(TASK, title="two\nlines")),
            "title with a line separator": (TASK, argv(TASK, title=f"two{chr(0x2028)}lines")),
            "title of 121": (TASK, argv(TASK, title="x" * 121)),
            "blank title": (TASK, argv(TASK, title="   ")),
            "empty intent": (TASK, argv(TASK, intent="")),
            "intent of 2001": (TASK, argv(TASK, intent="x" * 2001)),
            "intent with NUL": (TASK, argv(TASK, intent="a\x00b")),
            "planet of two parts": (TASK, argv(TASK, planet="github.com/alpha")),
            "planet with ..": (TASK, argv(TASK, planet="github.com/../one")),
            "planet of four parts": (TASK, argv(TASK, planet=f"{PLANET}/extra")),
            "argv no list": (TASK, " ".join(good)),
            "argv part no text": (TASK, [*good[:-1], 5]),
        }
        for name, (task, built) in cases.items():
            with self.subTest(name), self.assertRaises(orders.signing.Refused):
                orders.checked(task, built)

    def test_a_lone_surrogate_is_refused_before_any_proof_is_looked_at(self):
        for surrogate in (chr(0xD800), chr(0xDC80)):
            for field in ("title", "intent"):
                payload = {"planet": PLANET, "title": TITLE, "intent": INTENT, field: f"Dock {surrogate}"}
                with self.subTest(field=field, surrogate=hex(ord(surrogate))), self.assertRaises(ToolError):
                    orders.asked(payload, orders.FIELDS)
        self.assertEqual(orders.asked({"planet": PLANET, "title": TITLE, "intent": INTENT}, orders.FIELDS), orders.item(PLANET, TITLE, INTENT))


class TestTaskSlug(unittest.TestCase):
    def test_every_slug_fits_the_hub_and_rasci_task_rules_and_carries_no_number_of_its_own(self):
        rasci = task_pattern(REPO_ROOT / "skills")
        for title in (TITLE, "!!!", "x" * 200, "Café crème"):
            task = orders.task_of(title, orders.token())
            with self.subTest(title=title[:20]):
                self.assertTrue(orders.TASK.fullmatch(task) and signing.TASK.fullmatch(task) and rasci.fullmatch(task), task)
        tokens = {orders.token() for _ in range(50)}
        self.assertEqual(len(tokens), 50)
        self.assertTrue(all(token.isascii() and token.isalpha() and token.islower() for token in tokens), tokens)
        self.assertEqual(orders.task_of("!!!", "abcdefgh"), "order/abcdefgh")
        self.assertIsNone(sites.number_of(orders.task_of("Dock", orders.token()), {"title": "Dock"}))


class TestProof(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.hub = SimpleNamespace(approvers=base / "config" / "approvers.json", replay=base / "replay" / "messages.json", public_port=PORT)
        self.origin = signing.origin_of(PORT)
        self.signer = key(-7, "main")
        self.signer.pin(self.hub.approvers, self.origin)
        self.item = orders.item(PLANET, TITLE, INTENT)

    def proof(self, item: dict) -> dict:
        payload = signing.approval_payload([signing.item_hash(item)], secrets.token_hex(16), int(time.time()) + signing.lifetime([item]))
        return self.signer.proof(payload, self.origin)

    def test_a_proof_passes_once_and_its_replay_is_a_conflict(self):
        proof = self.proof(self.item)
        orders.proven(self.hub, proof, self.item)
        with self.assertRaises(Conflict) as caught:
            orders.proven(self.hub, proof, self.item)
        self.assertEqual(caught.exception.payload, orders.REPLAYED)

    def test_no_proof_or_one_for_another_order_is_unsigned(self):
        other = orders.item(PLANET, f"{TITLE}!", INTENT)
        for proof in (None, self.proof(other), {"payload": {}, "assertion": {}}):
            with self.subTest(proof=str(proof)[:40]), self.assertRaises(Unsigned):
                orders.proven(self.hub, proof, self.item)


class TestOrderParity(unittest.TestCase):
    def test_the_page_builds_the_build_order_item_the_hub_builds(self):
        args = [PLANET, "Dock é \U0001F600", "Line 1\n\tLine 2"]
        done = subprocess.run(["node", "-e", PARITY, str(TEMPLATES / "signitems.js"), json.dumps([["order", args]])], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(signing.item_hash(json.loads(done.stdout)[0]), signing.item_hash(orders.item(*args)))


class TestRegisterFields(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.scripts = Scripts(skills=REPO_ROOT / "skills", council=base / "council", home=base)

    def test_set_stores_kind_and_repo_as_plain_values_and_get_shows_both(self):
        done = self.scripts.run(RASCI, argv(TASK, title="--status=done"))
        self.assertEqual(done["code"], 0, done["stderr"])
        row = read_register(self.scripts.council / REGISTER)[TASK]
        self.assertEqual((row["title"], row["description"], row["kind"], row["repo"], status_of(row), row.get("worker")), ("--status=done", INTENT, "requirement", PLANET, "queued", None))
        shown = self.scripts.run(RASCI, ["get", TASK])["stdout"].splitlines()
        self.assertTrue({"kind: requirement", f"repo: {PLANET}"} <= set(shown), shown)

    def test_set_refuses_an_unknown_kind_and_a_repo_that_is_no_planet_id(self):
        for flag in ("--kind=feature", "--for-repo=github.com/alpha", "--for-repo=github.com/../one", "--for-repo=a b/c/d"):
            done = self.scripts.run(RASCI, ["set", "work/x", flag])
            with self.subTest(flag=flag):
                self.assertEqual(done["code"], 2, done["stderr"])
        self.assertEqual(read_register(self.scripts.council / REGISTER), {})

    def test_every_older_set_option_still_parses_by_its_shortest_unique_prefix(self):
        parser = set_parser()
        actions = {option: action for action in parser._actions for option in action.option_strings if option.startswith("--") and action.dest != "help"}
        older = [option for option in actions if option not in NEW_SET_OPTIONS]
        self.assertEqual(sorted(set(actions) - set(older)), sorted(NEW_SET_OPTIONS))
        for option in older:
            prefix = shortest_prefix(option, older)
            with self.subTest(option=option, prefix=prefix):
                self.assertEqual(parser.parse_args(["work/x", *given(actions[option], prefix)]), parser.parse_args(["work/x", *given(actions[option], option)]))


class TestPlacement(unittest.TestCase):
    def test_a_task_row_shows_its_kind_and_its_repo_unless_a_worktree_places_it(self):
        row = {"title": "Dock", "kind": "requirement", "repo": PLANET}
        tree = {"path": "/w/two", "branch": "main", "repo": "github.com/alpha/two", "flow": None, "open_work": []}
        loose = tasks.task_row(TASK, row, [tree])
        placed = tasks.task_row(TASK, {**row, "workdir": "/w/two/src"}, [tree])
        self.assertEqual((loose["task_kind"], loose["repo"], placed["repo"]), ("requirement", PLANET, "github.com/alpha/two"))

    def test_a_build_order_without_a_worktree_is_a_staked_plot_of_its_planet(self):
        row = {"title": "Dock", "kind": "requirement", "repo": PLANET, "updated": iso(time.time())}
        found = sites.grouped({TASK: row, "work/nowhere": {"title": "x"}}, [])
        self.assertEqual(found, {PLANET: [(TASK, row, None)]})
        built = sites.sites(PLANET, [], {}, found[PLANET], ([], []))
        self.assertEqual([(site["task"], site["stage"], site["title"]) for site in built], [(TASK, sites.STAGES[0], "Dock")])


if __name__ == "__main__":
    unittest.main()
