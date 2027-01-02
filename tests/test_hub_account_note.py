"""No answer of the hub holds a key of a note, and one signed call shows it (551)."""

from __future__ import annotations

import base64
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path

from _account_support import ACCOUNT
from hub_case import HubCase
from hub_support import REPO_ROOT, key
from kvb_orchestrator import accounts
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.notecover import (
    HALF_COVERED,
    NOTE_AUDIT,
    NOTE_ROUTE,
    NOTE_SIGN_ROUTE,
    NoteCover,
    note_item,
)
from test_hub_page_faults import NODE, probe

COVERED = "••••"
GITHUB = "gh" + "o_" + "Q7" * 12
OTHER = "sk" + "-" + "x9Kp" * 6
SLASHED = "aB3/" * 10
HEXED = "0a1b2c3d" * 5
BLOCK = "-----BEGIN " + "PRIVATE KEY----- MIIE vQIB ADAN"
WORDS = "key for the laptop:"
NOTE = f"{WORDS} {GITHUB} until May"
SHOWN = f"{WORDS} {COVERED} until May"
TABLE = ("csv", "tsv")


def account(**fields: object) -> dict:
    return {**ACCOUNT, "note": NOTE, **fields}


def encoded(data: bytes) -> dict:
    return {"file": base64.b64encode(data).decode(), "separator": "", "mapping": None, "choices": {}}


class TestCover(unittest.TestCase):
    def setUp(self) -> None:
        self.cover = NoteCover(REPO_ROOT / "skills")

    def test_only_the_key_is_covered_and_the_words_around_it_stay(self) -> None:
        cases = {
            "": "", "team seat": "team seat", "resets Monday 18:30, ask one@example.org": "resets Monday 18:30, ask one@example.org",
            NOTE: SHOWN, f"old {GITHUB} new {OTHER} both": f"old {COVERED} new {COVERED} both", GITHUB: COVERED, f"{GITHUB} first": f"{COVERED} first", f"last {GITHUB}": f"last {COVERED}",
            f"({OTHER}) in brackets": f"{COVERED} in brackets", f"cloud {SLASHED} key": f"cloud {COVERED} key", f"server {HEXED} x": f"server {COVERED} x", "password: one two three": f"password: {COVERED}",
            f"ssh {BLOCK}": f"ssh {COVERED}",
        }
        for note, shown in cases.items():
            with self.subTest(shown=shown):
                self.assertEqual(self.cover.covered(note), shown)

    def test_a_short_key_behind_a_word_that_names_it_is_covered(self) -> None:
        for name in ("Passwort:", "Kennwort =", "Hauptpasswort:", "Schl\u00fcssel:", "DB_PASSWORD=", "client_secret=", "GITHUB_TOKEN=", "apiKey:", "secret key:", "pwd:", "pw=", "PIN:", "key2:", "password for the router:", "password:\n", "password for https://vault.example.org/login:", "key for the router:", "PIN of card 2:", "pw router:", "key (laptop):", "TOKEN_LAPTOP=", "password: https://vault.example.org/login"):
            for value in ("tulip7", "'tulip7'", '"tulip7 rose9"'):
                with self.subTest(name=name, value=value):
                    self.assertNotIn("tulip7", self.cover.covered(f"{name} {value}"))
                    self.assertNotIn("rose9", self.cover.covered(f"{name} {value}"))

    def test_a_long_word_is_covered_and_an_address_or_plain_words_are_not(self) -> None:
        for value in ("xK9#mP2$vL7@qR4!nB8&wZ", "JBSWY3DP" * 4, "qzvbnmlkjhgfdsapoiuytrew"):
            with self.subTest(value=value[:4]):
                self.assertEqual(self.cover.covered(f"router {value} old"), f"router {COVERED} old")
        for note in ("see https://vault.example.org/teams/one/start", "ask somebody.important@example.org, or wait", "tokens per week: 40 million", "token limit: 40 million", "secretary: Anna Smith", "key account: Anna Smith", "no password needed, reset Mon 18:30", "password good until Mon 18:30", "shopping: bread", "password is in the store"):
            with self.subTest(note=note):
                self.assertEqual(self.cover.covered(note), note)

    def test_a_long_text_of_many_keys_is_covered_in_time(self) -> None:
        began = time.process_time()
        self.assertEqual(self.cover.covered("token=a'" * 32768), COVERED)
        self.assertLess(time.process_time() - began, 20)

    def test_no_rest_of_a_key_stays_beside_its_cover(self) -> None:
        for note in (f"key={GITHUB}!rest", f"https://one:{GITHUB}@git.example.org/r", f"'{GITHUB}'"):
            with self.subTest(note=note[:4]):
                self.assertNotIn("Q7", self.cover.covered(note))
                self.assertNotIn("rest", self.cover.covered(note))

    def test_without_a_detector_that_names_the_places_the_whole_note_is_covered(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            bare = NoteCover(Path(folder))
            self.assertEqual([bare.covered(note) for note in ("team seat", "")], [COVERED, ""])

    def test_a_cover_brings_back_only_the_note_it_was_made_from(self) -> None:
        self.assertEqual([self.cover.kept(SHOWN, NOTE), self.cover.kept("new words", NOTE), self.cover.kept(OTHER, None)], [NOTE, "new words", OTHER])
        self.assertEqual(self.cover.kept("• seat", "team seat"), "• seat")
        for note, stored in ((f"{SHOWN} or June", NOTE), (SHOWN, None), (SHOWN, "team seat"), (f"{WORDS} •••", NOTE), (f"{WORDS} ••x••", NOTE)):
            with self.subTest(stored=stored), self.assertRaises(ToolError) as refused:
                self.cover.kept(note, stored)
            self.assertEqual(str(refused.exception), HALF_COVERED)


class NoteCase(HubCase):
    def setUp(self) -> None:
        super().setUp()
        self.signer = self.pin()
        self.answers: list[bytes] = []
        self.id = self.save("", account())["id"]

    def call(self, *args: object) -> tuple[int, dict, bytes]:
        found = super().call(*args)
        self.answers.append(found[2])
        return found

    def save(self, account_id: str, fields: dict) -> dict:
        status, found = self.route("/api/accounts", {"id": account_id, "account": fields})
        self.assertEqual(status, 200, found)
        return found

    def stored(self) -> dict[str, str]:
        """Returns:
            The plain note of each stored account by its e-mail, from the file.
        """
        return {row["email"]: row["note"] for row in json.loads((self.state / accounts.ACCOUNTS).read_text(encoding="utf-8")).values()}

    def listed(self) -> dict[str, dict]:
        status, _, body = self.get("/api/accounts")
        self.assertEqual(status, 200, body)
        return {row["email"]: {name: row[name] for name in accounts.KEYS} for row in json.loads(body)["accounts"]}

    def sealed(self) -> None:
        """Checks that no answer and no file beside the accounts holds a part of the key."""
        self.assertGreater(len(self.answers), 1)
        self.assertEqual([body[:80] for body in self.answers if b"Q7Q7" in body], [])
        files = [path for path in self.state.rglob("*") if path.is_file() and path.name != accounts.ACCOUNTS]
        self.assertEqual([path.name for path in files if b"Q7Q7" in path.read_bytes()], [])


class TestAnswers(NoteCase):
    def test_no_answer_that_carries_an_account_holds_the_key(self) -> None:
        self.assertEqual(self.listed()["one@example.org"], account(note=SHOWN))
        self.assertEqual(self.save(self.id, account(provider="Other"))["note"], SHOWN)
        status, challenge = self.route("/api/accounts/pin/sign", {"id": self.id})
        self.assertEqual(status, 200, challenge)
        status, pinned = self.route("/api/accounts/pin", {"id": self.id, "proof": self.signer.proof(challenge["payload"], self.origin)})
        self.assertEqual((status, [row["note"] for row in pinned["accounts"]]), (200, [SHOWN]))
        for path in ("/api/state", "/api/audit", "/api/events?since=0", *(f"/api/accounts/export?format={kind}" for kind in TABLE)):
            self.get(path)
        for name in ("review_list", "credential_leak_list"):
            self.tool(name, {})
        self.sealed()

    def test_a_preview_covers_the_key_in_a_row_in_a_column_name_and_in_an_error(self) -> None:
        good = f"provider,email,reset,note\nAnthropic,two@example.org,Mon 09:00,{GITHUB}\n"
        bare = f"Anthropic,two@example.org,Mon 09:00,{GITHUB}\n"
        wrong = f"provider,email,reset,limit {GITHUB}\nAnthropic,two@example.org,Mon 09:00,x\n"
        status, found = self.route("/api/accounts/import/preview", encoded(good.encode()))
        self.assertEqual((status, found["rows"][0]["account"]["note"]), (200, COVERED))
        status, found = self.route("/api/accounts/import/preview", encoded(bare.encode()))
        self.assertEqual((status, found["columns"][-1]), (200, COVERED))
        mapping = {**found["mapping"], "provider": 0, "email": 1, "reset": 2, "limit": 3}
        status, found = self.route("/api/accounts/import/preview", {**encoded(wrong.encode()), "mapping": mapping})
        self.assertEqual((status, found["rows"][0]["error"]), (200, f"column limit {COVERED}: no whole number of tokens"))
        self.sealed()

    def test_a_preview_covers_a_key_that_a_wrong_mapping_takes_as_the_provider(self) -> None:
        bare = f"{GITHUB},two@example.org,Mon 09:00\nx,y,z\n"
        mapping = {**self.route("/api/accounts/import/preview", encoded(bare.encode()))[1]["mapping"], "provider": 0, "email": 1, "reset": 2}
        status, found = self.route("/api/accounts/import/preview", {**encoded(f"a,b,c\n{bare}".encode()), "mapping": mapping})
        self.assertEqual((status, found["rows"][0]["account"]["provider"]), (200, COVERED))
        self.sealed()

    def test_the_digest_of_a_preview_is_no_way_to_try_out_a_key(self) -> None:
        digests = []
        for _ in range(2):
            digests.append(self.route("/api/accounts/import/preview", encoded(b"provider,email,reset\n"))[1]["digest"])
        plain = json.dumps([{**account(), "id": self.id}], sort_keys=True).encode()
        self.assertEqual(digests[0], digests[1])
        self.assertNotIn(digests[0], hashlib.sha256(plain).hexdigest())


class TestSaving(NoteCase):
    def test_a_save_of_another_field_keeps_the_plain_note(self) -> None:
        shown = self.listed()["one@example.org"]
        self.assertEqual(self.save(self.id, {**shown, "provider": "Other"})["provider"], "Other")
        self.assertEqual(self.stored(), {"one@example.org": NOTE})
        self.assertEqual(self.save(self.id, {**shown, "note": "team seat"})["note"], "team seat")
        self.assertEqual(self.stored(), {"one@example.org": "team seat"})
        self.sealed()

    def test_a_note_whose_cover_is_longer_than_the_limit_is_kept_as_well(self) -> None:
        note = f"{'x ' * 94}password: a7"
        self.save(self.id, account(note=note))
        shown = self.listed()["one@example.org"]
        self.assertGreater(len(shown["note"]), accounts.NOTE_LIMIT)
        self.save(self.id, {**shown, "limit": 5})
        self.assertEqual(self.stored(), {"one@example.org": note})

    def test_words_changed_around_a_cover_are_refused_with_the_next_step_and_nothing_is_lost(self) -> None:
        status, found = self.route("/api/accounts", {"id": self.id, "account": account(note=f"{SHOWN} or June")})
        self.assertEqual((status, HALF_COVERED in json.dumps(found, ensure_ascii=False)), (400, True), found)
        status, found = self.route("/api/accounts", {"id": "", "account": account(email="two@example.org", note=SHOWN)})
        self.assertEqual((status, self.stored()), (400, {"one@example.org": NOTE}), found)
        self.assertEqual(self.save(self.id, account(note=f"{WORDS} {OTHER}"))["note"], f"{WORDS} {COVERED}")
        self.assertEqual(self.stored(), {"one@example.org": f"{WORDS} {OTHER}"})

    def test_an_export_covers_the_key_and_its_import_leaves_every_stored_note(self) -> None:
        for kind in TABLE:
            with self.subTest(kind=kind):
                self.save(self.id, account())
                status, _, data = self.get(f"/api/accounts/export?format={kind}")
                self.assertEqual((status, SHOWN in data.decode("utf-8")), (200, True))
                found = self.route("/api/accounts/import/preview", encoded(data))[1]
                self.assertEqual([row["status"] for row in found["rows"]], ["unchanged"])
                changed = data.replace(b"Anthropic", b"Other" + kind.encode())
                status, counts = self.route("/api/accounts/import/apply", {**encoded(changed), "digest": found["digest"]})
                self.assertEqual((status, counts["updated"], self.stored()), (200, 1, {"one@example.org": NOTE}))
        self.sealed()

    def test_an_import_of_a_covered_note_without_a_stored_one_is_an_error_row(self) -> None:
        data = self.get("/api/accounts/export?format=csv")[2]
        self.assertEqual(self.route(f"/api/accounts/{self.id}/delete", {})[0], 200)
        found = self.route("/api/accounts/import/preview", encoded(data))[1]
        self.assertEqual([(row["status"], row["error"]) for row in found["rows"]], [("error", HALF_COVERED)])

    def test_a_preview_answers_the_same_to_a_right_and_a_wrong_guess_of_a_covered_note(self) -> None:
        self.save(self.id, account(note="PIN: 4711"))
        seen = []
        for guess in ("PIN: 4711", "PIN: 4712"):
            found = self.route("/api/accounts/import/preview", encoded(f"provider,email,reset,note\nAnthropic,one@example.org,Mon 09:00,{guess}\n".encode()))[1]
            seen.append({**found, "rows": [{name: value for name, value in one.items() if name != "account"} for one in found["rows"]]})
        self.assertEqual(seen[0], seen[1])
        self.assertIn("note", seen[0]["rows"][0]["changed"])

    def test_an_import_without_a_column_for_notes_leaves_the_stored_note(self) -> None:
        data = b"provider,email,reset\nOther,one@example.org,Mon 09:00\n"
        found = self.route("/api/accounts/import/preview", encoded(data))[1]
        self.assertNotIn("note", found["rows"][0]["changed"])
        status, counts = self.route("/api/accounts/import/apply", {**encoded(data), "digest": found["digest"]})
        self.assertEqual((status, counts["updated"], self.stored()), (200, 1, {"one@example.org": NOTE}))


class TestShow(NoteCase):
    def proof(self, account_id: str, signer: object) -> dict:
        status, challenge = self.route(NOTE_SIGN_ROUTE, {"id": account_id})
        self.assertEqual(status, 200, challenge)
        return signer.proof(challenge["payload"], self.origin)

    def shown(self, account_id: str, proof: object) -> tuple[int, dict]:
        return self.route(NOTE_ROUTE, {"id": account_id, "proof": proof})

    def rows(self) -> list[dict]:
        return self.httpd.hub.audit.item_rows(f"account:{self.id}")

    def test_one_signature_shows_one_note_once_and_the_log_names_account_and_time(self) -> None:
        proof = self.proof(self.id, self.signer)
        self.sealed()
        self.assertEqual(self.shown(self.id, proof), (200, {"id": self.id, "note": NOTE}))
        self.assertEqual(self.shown(self.id, proof)[0], 403)
        (row,) = self.rows()
        self.assertEqual((row["kind"], row["actor"], json.loads(row["payload"])), (NOTE_AUDIT, "operator", {"account": "one@example.org"}))
        self.assertLess(abs(time.time() - row["ts"]), 60)
        self.assertNotIn("Q7Q7", json.dumps(row))
        self.assertEqual(self.listed()["one@example.org"]["note"], SHOWN)

    def test_without_the_signature_of_the_operator_for_this_account_the_hub_refuses(self) -> None:
        other = self.save("", account(email="two@example.org", note="team seat"))["id"]
        for case, proof in (("none", None), ("another key", self.proof(self.id, key(-7, "stranger"))), ("another account", self.proof(other, self.signer)), ("no proof at all", {"payload": {}, "assertion": {}})):
            with self.subTest(case):
                self.assertEqual(self.shown(self.id, proof)[0], 403)
        body = json.dumps({"id": self.id, "proof": None}).encode()
        for headers in ({"Host": self.host, "Content-Type": "application/json"}, {**self.client(), "Content-Type": "application/json"}):
            self.assertIn(self.call("POST", NOTE_ROUTE, body, headers)[0], (401, 403))
        self.assertEqual(self.get(NOTE_ROUTE)[0], 405)
        self.assertEqual(self.rows(), [])
        self.sealed()

    def test_an_agent_has_no_tool_that_shows_a_note(self) -> None:
        named = [tool["name"] for tool in self.rpc("tools/list", {})["result"]["tools"]]
        self.assertEqual([name for name in named if "note" in name or "account" in name], [])
        self.sealed()

    def test_an_unknown_account_is_named_as_such_and_the_item_holds_its_id_alone(self) -> None:
        self.assertEqual([self.route(NOTE_SIGN_ROUTE, {"id": wanted})[0] for wanted in ("0" * 16, "../x")], [404, 400])
        self.assertEqual(note_item(self.id), {"kind": "account-note", "id": self.id})


@unittest.skipUnless(NODE, "node runs the page scripts")
class TestPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.seen = probe("note", GITHUB)

    def test_the_button_shows_one_note_after_the_passkey_and_covers_it_on_a_second_click(self) -> None:
        self.assertEqual(self.seen["start"], {"text": f"laptop: {COVERED}team seat", "html": False, "buttons": 1})
        self.assertEqual(self.seen["pressed"], {"shown": True, "name": "Cover the note of one@example.org", "focus": True, "editing": 0})
        self.assertEqual(self.seen["again"], {"shown": False, "name": "Show the note of one@example.org", "focus": True, "editing": 0})
        self.assertEqual(self.seen["posts"], [[NOTE_SIGN_ROUTE, {"id": "a" * 16}, [note_item("a" * 16)]], [NOTE_ROUTE, {"id": "a" * 16, "proof": "signed"}]])
        self.assertFalse(self.seen["unsigned"]["shown"])

    def test_the_note_is_covered_after_30_seconds_and_at_once_when_the_page_is_left_or_the_cell_edited(self) -> None:
        for name, after in (("early", True), ("timer", False), ("pagehide", False), ("hash", False), ("hidden", False), ("edited", False)):
            with self.subTest(name):
                self.assertEqual(self.seen[name], [True, after])
        self.assertEqual(self.seen["field"], f"laptop: {COVERED}")

    def test_a_note_that_looks_like_a_key_is_saved_with_one_hint_and_its_field_keeps_no_history(self) -> None:
        self.assertTrue(self.seen["saved"])
        self.assertEqual(len(self.seen["hint"]), 1)
        self.assertIn("password store", self.seen["hint"][0][1])
        self.assertEqual((self.seen["quiet"], self.seen["input"]), ([], [False, True]))


if __name__ == "__main__":
    unittest.main()
