from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from hub_support import HUB

VENDOR = HUB / "vendor" / "noble-post-quantum"
LIBRARY = VENDOR / "noble-post-quantum.js"
CONNECTIONS = HUB / "templates" / "connections.js"
DRIVER = Path(__file__).with_name("hostkem_driver.py")
UNIT = HUB / "systemd" / "kvb-orchestrator-connections.service"
NODE = shutil.which("node")
PROBE = "from cryptography.hazmat.primitives.asymmetric import mlkem; mlkem.MLKEM768PrivateKey.generate()"
PAGE = """
const fs = require("fs");
const vm = require("vm");
const [library, connections, ...args] = process.argv.slice(1);
if (library) {
  vm.runInThisContext(fs.readFileSync(library, "utf8"));
}
const C = require(connections);
const L = globalThis.noblePostQuantum;
const hex = (bytes) => Buffer.from(bytes).toString("hex");
const unhex = (text) => Uint8Array.from(Buffer.from(text, "hex"));
(async () => {
@BODY@
})().then((out) => console.log(JSON.stringify(out)), (error) => console.log(JSON.stringify({error: String((error && error.message) || error)})));
"""


def unit_python() -> str | None:
    """Returns:
        The python3 the host client's units start: the first one on the PATH
        UNIT sets; None when it names none.
    """
    paths = [line.removeprefix("Environment=PATH=") for line in UNIT.read_text(encoding="utf-8").splitlines() if line.startswith("Environment=PATH=")]
    return shutil.which("python3", path=paths[0]) if paths else None


def kem_python() -> str | None:
    """Returns:
        The first of this interpreter and unit_python() whose
        python-cryptography makes ML-KEM-768 keys; None for neither.
    """
    for candidate in (sys.executable, unit_python()):
        if candidate and subprocess.run([candidate, "-I", "-c", PROBE], capture_output=True, timeout=60, check=False).returncode == 0:
            return candidate
    return None


KEM_PYTHON = kem_python()


def host(op: str, **fields: object) -> dict:
    """Args:
        op: a name of hostkem_driver.OPS.
        fields: its request fields.

    Returns:
        The driver's answer, run by KEM_PYTHON.
    """
    done = subprocess.run([KEM_PYTHON, "-I", str(DRIVER)], input=json.dumps({"op": op, **fields}), capture_output=True, text=True, timeout=120, check=True)
    return json.loads(done.stdout)


def page(body: str, *args: str, library: bool = True) -> object:
    """Args:
        body: the statements of an async function that sees C (templates/
            connections.js), L (the vendored library), args, hex and unhex,
            and returns a JSON value.
        args: its string arguments.
        library: False runs it without the vendored library loaded.

    Returns:
        What body returned, or {"error": the message} when it threw.
    """
    done = subprocess.run(["node", "-e", PAGE.replace("@BODY@", body), str(LIBRARY) if library else "", str(CONNECTIONS), *args], capture_output=True, text=True, timeout=120, check=True)
    return json.loads(done.stdout)


SEAL = "const sealed = await C.seal(args[0], args[1], args[2]);\nreturn {sealed, digest: await C.sealedDigest(sealed)};"
KEYGEN = """
const {publicKey} = L.ml_kem768.keygen();
const pair = await crypto.subtle.generateKey({name: "X25519"}, true, ["deriveBits"]);
const x25519 = new Uint8Array(await crypto.subtle.exportKey("raw", pair.publicKey));
return Buffer.concat([publicKey, x25519]).toString("base64url");
"""


def sealed_by_page(seal: str, text: str, purpose: str) -> dict:
    """Returns:
        {"sealed", "digest"}: text sealed to seal for purpose by
        Connections.seal() of the page, and Connections.sealedDigest() of it.
    """
    return page(SEAL, seal, text, purpose)


def page_public() -> str:
    """Returns:
        The public form of a fresh post-quantum sealing key made in node with
        the vendored library and WebCrypto X25519; its private halves are
        dropped.
    """
    return page(KEYGEN)
