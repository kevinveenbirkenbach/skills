"""Args:
    stdin: one JSON request {"op": a name of OPS, ...its fields}.

Returns:
    On stdout the JSON answer of the host client's side of requirement 290,
    run by an interpreter whose python-cryptography makes ML-KEM-768 keys
    (hostkem_support.KEM_PYTHON); never a key that reaches a real keyring.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "orchestrator" / "client")]

import hostkey
import signing
from cryptography.hazmat.primitives.asymmetric import mlkem


def keygen(request: dict) -> dict:
    """Returns:
        A fresh host key with a KemKey: its exported() text, public_of() and
        the base64url SPKI DER of its P-256 sealing key.
    """
    key = hostkey.with_kem(hostkey.generated())
    return {"key": hostkey.exported(key), "public": hostkey.public_of(key), "classic": hostkey.spki_of(key.seal)}


def opened(request: dict) -> dict:
    """Args:
        request: {"key": an exported() text, "sealed", "purpose"}.

    Returns:
        {"secret"} when sealed opens with the key for purpose, else
        {"refused": why}.
    """
    try:
        return {"secret": hostkey.opened(hostkey.imported(request["key"]), request["sealed"], request["purpose"])}
    except signing.Refused as error:
        return {"refused": str(error)}


def pairing(request: dict) -> dict:
    """Args:
        request: {"key": an exported() text, "host": the hub's /api/host view}.

    Returns:
        {"problem": hostkey.pairing_problem() of them}.
    """
    return {"problem": hostkey.pairing_problem(hostkey.imported(request["key"]), request["host"])}


def loaded(request: dict) -> dict:
    """Args:
        request: {"stored": the text a stand-in Secret Service holds, null
            for none; "renew": true to call hostkey.renewed()}.

    Returns:
        hostkey.loaded() or renewed() against that stand-in: {"stored": the
        text it holds afterwards, "stores": how many times it was written,
        "public"} of the key returned.
    """
    held = {"text": request["stored"], "stores": 0}

    def secret_tool(argv: list[str], **options) -> subprocess.CompletedProcess:
        if argv[1] == "store":
            held.update(text=options["input"], stores=held["stores"] + 1)
            return subprocess.CompletedProcess(argv, 0, "", "")
        return subprocess.CompletedProcess(argv, 0 if held["text"] else 1, held["text"] or "", "")

    with mock.patch.object(hostkey.subprocess, "run", side_effect=secret_tool):
        key = (hostkey.renewed if request.get("renew") else hostkey.loaded)("secret-tool")
    return {"stored": held["text"], "stores": held["stores"], "public": hostkey.public_of(key)}


def mlkem_public(request: dict) -> dict:
    """Args:
        request: {"seed": a 64-byte ML-KEM-768 seed as hex}.
    """
    return {"public": mlkem.MLKEM768PrivateKey.from_seed_bytes(bytes.fromhex(request["seed"])).public_key().public_bytes_raw().hex()}


def mlkem_decapsulated(request: dict) -> dict:
    """Args:
        request: {"seed", "ciphertext"}, both hex.
    """
    return {"shared": mlkem.MLKEM768PrivateKey.from_seed_bytes(bytes.fromhex(request["seed"])).decapsulate(bytes.fromhex(request["ciphertext"])).hex()}


def mlkem_encapsulated(request: dict) -> dict:
    """Args:
        request: {"public": an ML-KEM-768 encapsulation key as hex}.
    """
    shared, ciphertext = mlkem.MLKEM768PublicKey.from_public_bytes(bytes.fromhex(request["public"])).encapsulate()
    return {"shared": shared.hex(), "ciphertext": ciphertext.hex()}


OPS = {"keygen": keygen, "open": opened, "pairing": pairing, "loaded": loaded,"mlkem_public": mlkem_public, "mlkem_decapsulated": mlkem_decapsulated, "mlkem_encapsulated": mlkem_encapsulated}


if __name__ == "__main__":
    asked = json.load(sys.stdin)
    print(json.dumps(OPS[asked["op"]](asked)))
