"""Args:
    lock --repo DIR --base REV --certificate PEM --out FILE: on a runner of
        GitHub, scan what HEAD of DIR changed since it left REV and write the
        findings per file, locked for the owner of the certificate.
    take --repo DIR --base REV --head SHA --answer FILE --certificate PEM
        --key PEM: on the laptop, open the answer for that commit and keep the
        findings of the files HEAD of DIR changed since it left REV, so that
        security.py over the same range starts no scanner for them.

Output:
    lock prints nothing of what it found. take prints `taken: <n> files` or
    `refused: <why>`. Who may be trusted to have written an answer is not
    decided here: anybody can lock one for a certificate that is public.

Exit codes:
    0 locked or taken, 1 the scan did not run to its end or the answer is
    refused, 2 usage error.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterable, Iterator
from pathlib import Path

import security

NORM = 1
WHOLE = 1 << 20
DEADLINE = 5 * 3600
FIELDS = {"norm": int, "head": str, "scanner": str, "scans": dict}
PROBES = {
    "semgrep": (("scan", "--config", "p/security-audit", "--json", "--quiet"), "run.py", "exec(input())\n", '"check_id"'),
    "trivy": (("fs", "--format", "json", "--quiet", "--scanners", "vuln"), "requirements.txt", "django==1.2\n", '"VulnerabilityID"'),
}
PROBE_SECONDS = 900


class Refused(Exception):
    pass


class Caught:
    """Stands in for the review store and keeps what a complete scan writes into it."""

    def __init__(self) -> None:
        self.scans: dict[str, list[dict]] = {}

    @contextlib.contextmanager
    def opened(self) -> Iterator[None]:
        yield None

    def fetched(self, _connection: None, _section: str, _keys: Iterable[str]) -> dict:
        return {}

    def dropped(self, _connection: None, _section: str, _before: float) -> None:
        return None

    def written(self, _connection: None, _section: str, rows: Iterable[tuple[str, list[dict], None]]) -> None:
        self.scans.update({key: found for key, found, _ in rows})


class Given(Caught):
    """Stands in for the review store and holds an answer, so a scan over it starts no scanner."""

    def __init__(self, scans: dict[str, list[dict]]) -> None:
        super().__init__()
        self.given = scans

    def fetched(self, _connection: None, _section: str, keys: Iterable[str]) -> dict:
        wanted = list(keys)
        if not self.given.keys() >= set(wanted):
            raise Refused("the answer lacks a file of this change, or another change was scanned")
        self.scans.update({key: self.given[key] for key in wanted})
        return {key: {"value": self.given[key], "at": time.time()} for key in wanted}


def probe() -> None:
    """Raises:
        Refused: one of PROBES is here and does not find its planted fault.
    """
    for name, (words, file, text, proof) in PROBES.items():
        if shutil.which(name) is None:
            continue
        with tempfile.TemporaryDirectory(prefix="kvb-probe-") as work, tempfile.TemporaryDirectory(prefix="kvb-probe-") as tree:
            (Path(tree) / file).write_text(text, encoding="utf-8")
            done = subprocess.run([name, *words, tree], env=security.handed(Path(work), Path(work), security.TIMEOUT), capture_output=True, text=True, check=False, timeout=PROBE_SECONDS)
        if proof not in done.stdout:
            raise Refused(f"{name} finds nothing in a planted fault")


def scanner() -> str:
    """Returns:
        What setting() of shelf.py makes of the scanner of this machine;
        Refused without one.
    """
    medusa = shutil.which("medusa")
    if medusa is None:
        raise Refused("this machine has no scanner")
    with tempfile.TemporaryDirectory(prefix="kvb-answer-") as folder:
        env = security.handed(Path(folder), Path(folder), security.TIMEOUT)
        package = security.imported("kvb_answer_launch", security.LAUNCH).package(medusa, Path(folder), env)
        if package is None:
            raise Refused("the scanner of this machine cannot be read")
        return security.imported("kvb_answer_shelf", security.SHELF).setting(package, env).hex()


def left_at(repo: Path, base: str) -> tuple[Path, str]:
    """Returns:
        The root of repo and the commit at which its HEAD left base.
    """
    root = Path(security.git(repo, "rev-parse", "--show-toplevel").strip())
    return root, security.git(root, "merge-base", base, "HEAD").strip()


def scanned(root: Path, base: str, caught: Caught) -> dict[str, list[dict]]:
    """Args:
        caught: where the scan looks for findings and keeps the new ones.

    Returns:
        The findings of every changed file by its key, scanned in the parts()
        a review makes; none for a part without a file the scanner reads;
        Refused, with the reason of every such part, when a scan broke off or
        not every file it reads was kept. All parts share DEADLINE.
    """
    medusa = shutil.which("medusa")
    there = [path for path in security.changed(root, base, []) if os.path.lexists(root / path)]
    broken, end = [], time.monotonic() + DEADLINE
    for part in security.imported("kvb_answer_shelf", security.SHELF).parts(sorted(there)):
        before = len(caught.scans)
        try:
            files = security.scan(medusa, root, part, caught, security.TIMEOUT, max(1, int(end - time.monotonic())))[0]
        except security.Unscanned:
            continue
        except (security.Incomplete, security.Unreadable, security.Uncovered, OSError, subprocess.TimeoutExpired) as error:
            broken.append(str(error))
            continue
        if len(caught.scans) - before < files:
            broken.append(f"{len(caught.scans) - before} of {files} files have an answer")
    if broken:
        raise Refused("\n".join(broken))
    return caught.scans


def openssl(*words: str, given: bytes) -> bytes:
    """Args:
        given: what it reads.

    Returns:
        What it writes; Refused when it fails.
    """
    done = subprocess.run(["openssl", "cms", *words], input=given, capture_output=True, check=False)
    if done.returncode:
        raise Refused("openssl cannot lock or open the answer with this certificate and key")
    return done.stdout


def cmd_lock(args: argparse.Namespace) -> None:
    probe()
    root, base = left_at(args.repo, args.base)
    head = security.git(root, "rev-parse", "HEAD").strip()
    text = json.dumps({"norm": NORM, "head": head, "scanner": scanner(), "scans": scanned(root, base, Caught())}).encode()
    probe()
    filled = text.ljust(-(-len(text) // WHOLE) * WHOLE)
    args.out.write_bytes(openssl("-encrypt", "-binary", "-aes-256-gcm", "-outform", "DER", "-recip", str(args.certificate), "-keyopt", "rsa_padding_mode:oaep", given=filled))


def shaped(opened: bytes) -> dict:
    """Returns:
        The answer cmd_lock() wrote; Refused when opened is anything else.
    """
    try:
        answer = json.loads(opened)
    except ValueError as error:
        raise Refused("the answer is no JSON") from error
    if not isinstance(answer, dict) or answer.keys() != FIELDS.keys() or not all(isinstance(answer[name], kind) for name, kind in FIELDS.items()) or answer["norm"] != NORM:
        raise Refused("the answer has another shape")
    return answer


def cmd_take(args: argparse.Namespace) -> None:
    answer = shaped(openssl("-decrypt", "-binary", "-inform", "DER", "-recip", str(args.certificate), "-inkey", str(args.key), given=args.answer.read_bytes()))
    if answer["head"] != args.head:
        raise Refused("the answer is for another commit")
    if answer["scanner"] != scanner():
        raise Refused("another scanner or another version of it gave the answer")
    memory = security.imported("kvb_answer_shelf", security.SHELF)
    store = memory.store()
    if store is None or not all(map(memory.sound, answer["scans"].values())):
        raise Refused("the findings cannot be kept")
    scans = scanned(*left_at(args.repo, args.base), Given(answer["scans"]))
    memory.remember(store, scans)
    if len(memory.recalled(store, scans)) != len(scans):
        raise Refused("the findings were not kept")
    print(f"taken: {len(scans)} files")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    words = parser.add_subparsers(dest="word", required=True)
    for word, run, paths in (("lock", cmd_lock, ("repo", "certificate", "out")), ("take", cmd_take, ("repo", "answer", "certificate", "key"))):
        one = words.add_parser(word)
        for name in paths:
            one.add_argument(f"--{name}", type=Path, required=True)
        one.add_argument("--base", required=True)
        one.set_defaults(run=run)
    words.choices["take"].add_argument("--head", required=True)
    args = parser.parse_args(argv)
    try:
        args.run(args)
    except (Refused, OSError, subprocess.TimeoutExpired) as error:
        print(f"refused: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
