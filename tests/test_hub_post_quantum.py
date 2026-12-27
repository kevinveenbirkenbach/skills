from __future__ import annotations

import base64
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from hostkem_support import (
    KEM_PYTHON,
    NODE,
    VENDOR,
    host,
    page,
    page_public,
    sealed_by_page,
)
from hub_support import HUB, hostkey

hostkem = hostkey.hostkem
CLIENT_REQUIREMENTS = HUB / "client" / "requirements.txt"
PYPROJECT = HUB.parent / "pyproject.toml"
TOKEN = "ghp_post_quantum_token_1234567890"
PURPOSE = "secret:post-quantum"
SEEDS = (bytes(range(64)).hex(), "ff" * 64, hashlib.sha512(b"requirement 290").hexdigest())
MESSAGE = "a5" * 32
KEM_KEYGEN = "const {publicKey, secretKey} = L.ml_kem768.keygen(unhex(args[0]));\nreturn {public: hex(publicKey), secret: hex(secretKey)};"
KEM_ENCAPSULATE = "const {cipherText, sharedSecret} = L.ml_kem768.encapsulate(unhex(args[0]), unhex(args[1]));\nreturn {ciphertext: hex(cipherText), shared: hex(sharedSecret)};"
KEM_DECAPSULATE = "return {shared: hex(L.ml_kem768.decapsulate(unhex(args[0]), unhex(args[1])))};"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def flipped(text: str, at: int) -> str:
    """Returns:
        text, base64url, with bit 0 of its byte at flipped.
    """
    data = bytearray(unb64(text))
    data[at] ^= 0x01
    return b64(bytes(data))


def pin_breaks(folder: Path) -> list[str]:
    """Args:
        folder: a vendor/noble-post-quantum folder holding PIN.json and the file it names.

    Returns:
        What breaks the pin: an empty list when the file's sha256 matches PIN.json.
    """
    pin = json.loads((folder / "PIN.json").read_text(encoding="utf-8"))
    return [] if hashlib.sha256((folder / pin["file"]).read_bytes()).hexdigest() == pin["sha256"] else ["sha256"]


def pinned(requirements: str) -> dict[str, str]:
    """Returns:
        name: version of each name==version line of a pip requirements text.
    """
    return dict(re.findall(r"^([A-Za-z0-9_.-]+)==([^\s\\;]+)", requirements, re.MULTILINE))


def ci_pin_problem(requirements: str, pyproject: str) -> str | None:
    """Args:
        requirements: the host client's pip requirements, name==version lines.
        pyproject: a pyproject.toml text with a test dependency group.

    Returns:
        Why CI would not test the cryptography the host client installs,
        None when the test group pins the same version.
    """
    client = pinned(requirements).get("cryptography")
    grouped = dict(item.split("==", 1) for item in tomllib.loads(pyproject)["dependency-groups"]["test"] if "==" in item).get("cryptography")
    if client is None:
        return "the host client pins no cryptography"
    return None if grouped == client else f"the test group pins cryptography {grouped}, the host client {client}"


def envelope(**changes: object) -> dict:
    """Returns:
        A v2 envelope of the right lengths and random bytes, with changes.
    """
    parts = {"v": 2, "epk": b64(os.urandom(32)), "kct": b64(os.urandom(1088)), "iv": b64(os.urandom(12)), "ct": b64(os.urandom(40))}
    return {name: value for name, value in {**parts, **changes}.items() if value is not None}


def with_coefficient(public: bytes, value: int) -> bytes:
    """Returns:
        public with the first 12-bit coefficient of its ML-KEM-768 key set to value.
    """
    data = bytearray(public)
    data[0], data[1] = value & 0xFF, (data[1] & 0xF0) | (value >> 8)
    return bytes(data)


class TestVendoredLibrary(unittest.TestCase):
    def test_the_vendored_file_matches_its_pin(self):
        self.assertEqual(pin_breaks(VENDOR), [])

    def test_negative_control_a_changed_byte_fails_the_pin(self):
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder)
            shutil.copy(VENDOR / "PIN.json", copy / "PIN.json")
            data = bytearray((VENDOR / "noble-post-quantum.js").read_bytes())
            data[len(data) // 2] ^= 0x01
            (copy / "noble-post-quantum.js").write_bytes(bytes(data))
            self.assertEqual(pin_breaks(copy), ["sha256"])


class TestClientRequirements(unittest.TestCase):
    def test_ci_tests_the_cryptography_the_host_client_installs(self):
        self.assertIsNone(ci_pin_problem(CLIENT_REQUIREMENTS.read_text(encoding="utf-8"), PYPROJECT.read_text(encoding="utf-8")))

    def test_negative_control_a_test_group_without_the_clients_cryptography_pin_is_named(self):
        requirements = CLIENT_REQUIREMENTS.read_text(encoding="utf-8")
        drifted = 'test = ["cryptography==46.0.4", "pytest==9.0.3"]'
        self.assertIn("46.0.4", ci_pin_problem(requirements, f"[dependency-groups]\n{drifted}\n"))
        self.assertIn("None", ci_pin_problem(requirements, '[dependency-groups]\ntest = ["pytest==9.0.3"]\n'))
        self.assertEqual(ci_pin_problem("pytest==9.0.3\n", PYPROJECT.read_text(encoding="utf-8")), "the host client pins no cryptography")

    @unittest.skipUnless(pinned(CLIENT_REQUIREMENTS.read_text(encoding="utf-8")).get("cryptography") == importlib.metadata.version("cryptography"), "this interpreter holds another cryptography than the host client pins")
    def test_the_pinned_cryptography_makes_ml_kem_768_keys(self):
        self.assertTrue(hostkem.offered())


class TestShapes(unittest.TestCase):
    def test_a_post_quantum_sealing_key_passes_the_modulus_check_and_a_coefficient_of_q_fails_it(self):
        public = bytes(1184 + 32)
        self.assertIsNone(hostkem.public_problem(b64(with_coefficient(public, 3328))))
        self.assertIn("modulus", hostkem.public_problem(b64(with_coefficient(public, 3329))))
        self.assertIn("modulus", hostkem.public_problem(b64(with_coefficient(public, 4095))))
        self.assertIn("base64url characters", hostkem.public_problem(b64(public)[:-1]))
        self.assertIn("canonical", hostkem.public_problem(b64(public)[:-1] + "B"))

    def test_a_pairing_takes_a_post_quantum_or_a_p256_sealing_key_under_its_fingerprint(self):
        sign = hostkey.public_of(hostkey.generated())["sign"]
        for seal, version in ((b64(bytes(1216)), 2), (hostkey.public_of(hostkey.generated())["seal"], 1)):
            with self.subTest(version=version):
                self.assertIsNone(hostkey.pair_problem(hostkey.pair_item(sign, seal)))
                self.assertEqual(hostkey.seal_version(seal), version)
                self.assertIn("fingerprint", hostkey.pair_problem({**hostkey.pair_item(sign, seal), "fingerprint": hostkey.fingerprint(sign, sign)}))
        self.assertIn("sign must be a P-256", hostkey.pair_problem(hostkey.pair_item(b64(bytes(1216)), sign)))
        self.assertIn("modulus", hostkey.pair_problem(hostkey.pair_item(sign, b64(with_coefficient(bytes(1216), 3329)))))

    def test_a_v2_envelope_holds_exactly_its_five_fields_at_their_lengths(self):
        self.assertIsNone(hostkey.sealed_problem(envelope()))
        broken = {
            "no kct": envelope(kct=None), "an extra field": envelope(extra="x"), "a short kct": envelope(kct=b64(os.urandom(1087))),
            "a long epk": envelope(epk=b64(os.urandom(33))), "a short iv": envelope(iv=b64(os.urandom(11))), "no tag": envelope(ct=b64(os.urandom(16))),
            "v true": envelope(v=True), "v text": envelope(v="2"), "v list": envelope(v=[2]), "v 3": envelope(v=3), "labelled v1": envelope(v=1),
        }
        for name, sealed in broken.items():
            with self.subTest(name=name):
                self.assertIsNotNone(hostkey.sealed_problem(sealed))

    def test_the_hub_keeps_only_the_fields_of_the_seals_version(self):
        sealed = envelope()
        self.assertEqual(hostkey.sealed_fields({**sealed, "extra": "x"}), sealed)


@unittest.skipUnless(NODE, "no node")
class TestPageSeal(unittest.TestCase):
    def test_the_page_seals_v2_to_a_post_quantum_key_and_v1_to_a_p256_key(self):
        done = sealed_by_page(page_public(), TOKEN, PURPOSE)
        self.assertEqual((set(done["sealed"]), done["sealed"]["v"]), ({"v", "epk", "kct", "iv", "ct"}, 2))
        self.assertIsNone(hostkey.sealed_problem(done["sealed"]))
        self.assertEqual(done["digest"], hostkey.sealed_digest(done["sealed"]))
        classic = sealed_by_page(hostkey.public_of(hostkey.generated())["seal"], TOKEN, PURPOSE)
        self.assertEqual((set(classic["sealed"]), classic["sealed"]["v"]), ({"v", "epk", "iv", "ct"}, 1))
        self.assertEqual(classic["digest"], hostkey.sealed_digest(classic["sealed"]))

    def test_negative_control_without_the_vendored_library_nothing_is_sealed_to_a_post_quantum_key(self):
        done = page("return await C.seal(args[0], args[1], args[2]);", page_public(), TOKEN, PURPOSE, library=False)
        self.assertEqual(set(done), {"error"})

    def test_a_key_failing_the_modulus_check_or_a_zero_x25519_key_seals_nothing(self):
        public = unb64(page_public())
        for name, broken in (("modulus", with_coefficient(public, 3329)), ("zero x25519", public[:1184] + bytes(32))):
            with self.subTest(name=name):
                self.assertEqual(set(sealed_by_page(b64(broken), TOKEN, PURPOSE)), {"error"})

    def test_the_vendored_library_itself_refuses_an_ml_kem_key_failing_the_fips_203_modulus_check(self):
        public = bytes.fromhex(page(KEM_KEYGEN, SEEDS[0])["public"])
        for value in (3329, 4095):
            with self.subTest(value=value):
                self.assertIn("modulus", page(KEM_ENCAPSULATE, with_coefficient(public, value).hex(), MESSAGE)["error"])

    def test_negative_control_a_coefficient_of_q_minus_one_encapsulates(self):
        public = bytes.fromhex(page(KEM_KEYGEN, SEEDS[0])["public"])
        self.assertEqual(set(page(KEM_ENCAPSULATE, with_coefficient(public, 3328).hex(), MESSAGE)), {"ciphertext", "shared"})


@unittest.skipUnless(NODE and KEM_PYTHON, "needs node and a python-cryptography with ML-KEM-768")
class TestHostOpens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.made = host("keygen")
        cls.sealed = sealed_by_page(cls.made["public"]["seal"], TOKEN, PURPOSE)["sealed"]

    def opened(self, sealed: dict, purpose: str = PURPOSE, key: str | None = None) -> dict:
        return host("open", key=key or self.made["key"], sealed=sealed, purpose=purpose)

    def test_a_page_seal_opens_on_the_host_client_with_both_halves(self):
        self.assertEqual(self.opened(self.sealed), {"secret": TOKEN})

    def test_negative_control_one_flipped_byte_of_either_kem_ciphertext_or_the_ciphertext_does_not_open(self):
        for name, at in (("kct", 0), ("kct", 1087), ("epk", 5), ("ct", 0), ("iv", 3)):
            with self.subTest(name=name, at=at):
                self.assertIn("refused", self.opened({**self.sealed, name: flipped(self.sealed[name], at)}))

    def test_a_relabelled_seal_another_purpose_or_another_host_key_does_not_open(self):
        self.assertIn("refused", self.opened({**self.sealed, "v": 1}))
        self.assertIn("refused", self.opened(self.sealed, "secret:other"))
        self.assertIn("refused", self.opened(self.sealed, key=host("keygen")["key"]))

    def test_a_host_client_without_a_kem_key_refuses_a_v2_seal(self):
        self.assertEqual(self.opened(self.sealed, key=hostkey.exported(hostkey.generated())), {"refused": hostkem.NO_KEY})

    def test_a_host_client_holding_a_kem_key_refuses_a_v1_seal_by_name(self):
        classic = sealed_by_page(self.made["classic"], TOKEN, PURPOSE)["sealed"]
        self.assertEqual(classic["v"], 1)
        self.assertEqual(self.opened(classic), {"refused": hostkey.V1_AFTER_V2})

    def test_negative_control_the_same_v1_seal_opens_on_its_p256_keys_without_the_kem_key(self):
        classic = sealed_by_page(self.made["classic"], TOKEN, PURPOSE)["sealed"]
        p256_only = json.dumps({name: value for name, value in json.loads(self.made["key"]).items() if name in ("sign", "seal")})
        self.assertEqual(self.opened(classic, key=p256_only), {"secret": TOKEN})

    def test_a_host_client_holding_a_kem_key_answers_only_to_its_v2_pairing_and_names_why_not_to_its_v1_one(self):
        sign = self.made["public"]["sign"]
        cases = {
            hostkey.fingerprint(sign, self.made["public"]["seal"]): None,
            hostkey.fingerprint(sign, self.made["classic"]): hostkey.V1_AFTER_V2,
            "0000 1111 2222 3333 4444 5555 6666 7777": hostkey.UNPAIRED,
        }
        for named, problem in cases.items():
            with self.subTest(named=named):
                self.assertEqual(host("pairing", key=self.made["key"], host={"paired": True, "fingerprint": named}), {"problem": problem})
        self.assertEqual(host("pairing", key=self.made["key"], host={"paired": False, "fingerprint": ""}), {"problem": hostkey.UNPAIRED})


@unittest.skipUnless(NODE and KEM_PYTHON, "needs node and a python-cryptography with ML-KEM-768")
class TestMlKemAgainstOpenSSL(unittest.TestCase):
    def test_keys_from_one_seed_are_the_same_in_the_vendored_library_and_openssl(self):
        for seed in SEEDS:
            with self.subTest(seed=seed[:8]):
                self.assertEqual(page(KEM_KEYGEN, seed)["public"], host("mlkem_public", seed=seed)["public"])

    def test_a_page_encapsulation_decapsulates_in_openssl_and_an_openssl_one_in_the_page(self):
        for seed in SEEDS:
            with self.subTest(seed=seed[:8]):
                made = page(KEM_KEYGEN, seed)
                sent = page(KEM_ENCAPSULATE, made["public"], MESSAGE)
                self.assertEqual(host("mlkem_decapsulated", seed=seed, ciphertext=sent["ciphertext"])["shared"], sent["shared"])
                back = host("mlkem_encapsulated", public=made["public"])
                self.assertEqual(page(KEM_DECAPSULATE, back["ciphertext"], made["secret"])["shared"], back["shared"])

    def test_negative_control_a_flipped_ciphertext_byte_gives_another_shared_secret_on_both_sides(self):
        made = page(KEM_KEYGEN, SEEDS[0])
        sent = page(KEM_ENCAPSULATE, made["public"], MESSAGE)
        broken = bytearray.fromhex(sent["ciphertext"])
        broken[0] ^= 0x01
        opened = host("mlkem_decapsulated", seed=SEEDS[0], ciphertext=broken.hex())["shared"]
        self.assertNotEqual(opened, sent["shared"])
        self.assertEqual(page(KEM_DECAPSULATE, broken.hex(), made["secret"])["shared"], opened)


class TestKemKeyWithoutMlKem(unittest.TestCase):
    def loaded_without_ml_kem(self, stored: str, load: object = hostkey.loaded) -> tuple[object, list[str]]:
        """Args:
            stored: what a stand-in Secret Service holds, "" for nothing.
            load: hostkey.loaded or hostkey.renewed.

        Returns:
            (what load returned or the OSError it raised, the secret-tool
            commands it ran) while python-cryptography makes no ML-KEM-768 key.
        """
        calls: list[str] = []

        def secret_tool(argv: list[str], **options) -> subprocess.CompletedProcess:
            calls.append(argv[1])
            return subprocess.CompletedProcess(argv, 0 if stored else 1, stored, "")

        with mock.patch.object(hostkem, "offered", return_value=False), mock.patch.object(hostkey.subprocess, "run", side_effect=secret_tool):
            try:
                return load("secret-tool"), calls
            except OSError as error:
                return error, calls

    def test_a_stored_kem_key_this_library_cannot_load_is_never_replaced(self):
        stored = json.dumps({**json.loads(hostkey.exported(hostkey.generated())), "mlkem": b64(bytes(64)), "x25519": b64(bytes(32))})
        found, calls = self.loaded_without_ml_kem(stored)
        self.assertEqual((str(found), calls), (hostkem.NO_LIBRARY, ["lookup"]))

    def test_nothing_fresh_is_made_without_ml_kem(self):
        found, calls = self.loaded_without_ml_kem("")
        self.assertEqual((str(found), calls), (hostkem.NO_LIBRARY, ["lookup"]))

    def test_negative_control_a_stored_v1_key_keeps_working_without_ml_kem(self):
        v1 = hostkey.generated()
        for load in (hostkey.loaded, hostkey.renewed):
            with self.subTest(load=load.__name__):
                found, calls = self.loaded_without_ml_kem(hostkey.exported(v1), load)
                self.assertEqual((hostkey.public_of(found), found.kem, calls), (hostkey.public_of(v1), None, ["lookup"]))

    def test_a_v1_host_client_answers_to_its_v1_pairing_and_to_no_other(self):
        v1 = hostkey.generated()
        public = hostkey.public_of(v1)
        self.assertIsNone(hostkey.pairing_problem(v1, {"paired": True, "fingerprint": hostkey.fingerprint(public["sign"], public["seal"])}))
        self.assertEqual(hostkey.pairing_problem(v1, {"paired": True, "fingerprint": hostkey.fingerprint(public["sign"], public["sign"])}), hostkey.UNPAIRED)
        self.assertEqual(hostkey.pairing_problem(v1, {"paired": False, "fingerprint": hostkey.fingerprint(public["sign"], public["seal"])}), hostkey.UNPAIRED)


@unittest.skipUnless(KEM_PYTHON, "needs a python-cryptography with ML-KEM-768")
class TestKemKeyUpgrade(unittest.TestCase):
    def test_a_stored_v1_key_loads_unchanged_so_its_v1_pairing_keeps_working(self):
        v1 = hostkey.generated()
        done = host("loaded", stored=hostkey.exported(v1))
        self.assertEqual((done["stores"], done["stored"], done["public"]), (0, hostkey.exported(v1), hostkey.public_of(v1)))

    def test_a_new_pairing_gives_a_stored_v1_key_a_kem_key_beside_its_p256_keys(self):
        v1 = hostkey.generated()
        done = host("loaded", stored=hostkey.exported(v1), renew=True)
        after = json.loads(done["stored"])
        self.assertEqual((done["stores"], set(after)), (1, {"sign", "seal", "mlkem", "x25519"}))
        public = hostkey.public_of(v1)
        self.assertEqual(hostkey.public_of(hostkey.imported(json.dumps({"sign": after["sign"], "seal": after["seal"]}))), public)
        self.assertEqual(done["public"]["sign"], public["sign"])
        self.assertEqual(hostkey.seal_version(done["public"]["seal"]), 2)

    def test_a_stored_v2_key_loads_as_stored_and_a_fresh_one_is_made_with_a_kem_key(self):
        made = host("keygen")
        for renew in (False, True):
            with self.subTest(renew=renew):
                again = host("loaded", stored=made["key"], renew=renew)
                self.assertEqual((again["stores"], again["stored"], again["public"]), (0, made["key"], made["public"]))
        fresh = host("loaded", stored=None)
        self.assertEqual((fresh["stores"], set(json.loads(fresh["stored"]))), (1, {"sign", "seal", "mlkem", "x25519"}))
        self.assertEqual(hostkey.seal_version(fresh["public"]["seal"]), 2)


if __name__ == "__main__":
    unittest.main()
