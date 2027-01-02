"""Loads trivy's vulnerability database from all its official servers at once."""

from __future__ import annotations

import collections
import hashlib
import json
import re
import shutil
import subprocess
import tarfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

SERVERS = {
    "public.ecr.aws/v2/aquasecurity/trivy-db": "https://public.ecr.aws/token/?service=public.ecr.aws&scope=aws",
    "mirror.gcr.io/v2/aquasec/trivy-db": None,
    "ghcr.io/v2/aquasecurity/trivy-db": "https://ghcr.io/token?service=ghcr.io&scope=repository:aquasecurity/trivy-db:pull",
}
HOSTS = "public.ecr.aws, *.cloudfront.net, mirror.gcr.io, storage.googleapis.com, ghcr.io, pkg-containers.githubusercontent.com"
SCHEMA = "2"
MANIFEST = "application/vnd.oci.image.manifest.v1+json"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
AGREEING = 2
TRIES = 3
PIECE_BYTES = 4 * 1024 * 1024
LARGEST_BYTES = 2 * 1024 * 1024 * 1024
ASK_SECONDS = 20
WAIT_SECONDS = 0.05
PAUSE_SECONDS = 2
TOGETHER = 3
LATE_SECONDS = 10
QUIET = ("-q", "--silent", "--fail", "--location", "--proto", "=https", "--connect-timeout", "20")
STEADY = ("--speed-limit", "10240", "--speed-time", "20", "--max-time", "400")
FILES = {"trivy.db", "metadata.json"}
REFUSED = (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError)


class Broken(OSError):
    pass


class Offer(NamedTuple):
    layer: str
    size: int
    servers: tuple[str, ...]


class Job(NamedTuple):
    number: int
    curl: subprocess.Popen[bytes] | None
    since: float


class Client:
    """Args:
        env: what curl runs with; FileNotFoundError when its PATH holds none.
        killed: the preexec_fn that ends curl together with this process.
    """

    def __init__(self, env: dict[str, str], killed: Callable[[], object] | None):
        curl = shutil.which("curl", path=env["PATH"])
        if curl is None:
            raise FileNotFoundError("no curl on PATH: install it, trivy's database is loaded with it")
        self.command, self.env, self.killed = [curl, *QUIET], env, killed
        self.tokens: dict[str, list[str]] = {}

    def asked(self, *words: str) -> bytes:
        return subprocess.run(
            [*self.command, "--max-time", str(ASK_SECONDS), *words], env=self.env, stdin=subprocess.DEVNULL,
            preexec_fn=self.killed, capture_output=True, check=True, timeout=2 * ASK_SECONDS,
        ).stdout

    def allowed(self, server: str) -> list[str]:
        """Returns:
            The words that let curl read from server, with the token it hands
            to everybody, asked for once until it is dropped from tokens.
        """
        if server not in self.tokens:
            place = SERVERS[server]
            self.tokens[server] = ["--header", f"Authorization: Bearer {json.loads(self.asked(place))['token']}"] if place else []
        return self.tokens[server]

    def named(self, server: str) -> tuple[str, int] | None:
        """Returns:
            The digest and the size of the database server offers, None when
            it names none.
        """
        try:
            said = self.asked(*self.allowed(server), "--header", f"Accept: {MANIFEST}", f"https://{server}/manifests/{SCHEMA}")
            (layer,) = json.loads(said)["layers"]
            digest, size = layer["digest"], int(layer["size"])
            return (digest, size) if DIGEST.fullmatch(digest) and 0 < size <= LARGEST_BYTES else None
        except REFUSED:
            return None

    def offered(self) -> Offer | None:
        """Returns:
            The database AGREEING servers name alike, with all that do; None
            when no two agree, so no server alone decides what is loaded.
        """
        said = {server: self.named(server) for server in SERVERS}
        votes = collections.Counter(named for named in said.values() if named)
        for (layer, size), count in votes.most_common(1):
            if count >= AGREEING:
                return Offer(layer, size, tuple(server for server, named in said.items() if named == (layer, size)))
        return None

    def started(self, server: str, *words: str) -> subprocess.Popen[bytes] | None:
        """Returns:
            curl at work on words, None when server gives no token now.
        """
        try:
            return subprocess.Popen(
                [*self.command, *STEADY, *self.allowed(server), *words], env=self.env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=self.killed,  # noqa: PLW1509 # nocheck: clean.tool-pragma -- the scan starts no thread of its own, and curl has to end with it
            )
        except REFUSED:
            return None


class Load:
    """Args:
        folder: where the pieces of the database go. Each server loads one
            piece at a time and takes the next when it is done. When all are
            dealt out, a free server loads one another has had at work for
            LATE_SECONDS, and the first whole copy counts. A server that fails rests, longer
            each time, and is left out after TRIES failures in a row.
    """

    def __init__(self, client: Client, offer: Offer, folder: Path):
        self.client, self.offer, self.folder = client, offer, folder
        self.spans = [(start, min(start + PIECE_BYTES, offer.size) - 1) for start in range(0, offer.size, PIECE_BYTES)]
        self.pieces = [folder / f"piece-{number}" for number in range(len(self.spans))]
        self.missing = list(range(len(self.spans)))
        self.failures = dict.fromkeys(offer.servers, 0)
        self.rested = dict.fromkeys(offer.servers, 0.0)
        self.running: dict[str, Job] = {}

    def began(self) -> bool:
        return len(self.missing) < len(self.spans)

    def part(self, server: str, number: int) -> Path:
        return self.folder / f"part-{number}-{self.offer.servers.index(server)}"

    def due(self) -> int | None:
        """Returns:
            The number of the next piece to load, None when every missing one
            is at work and none of them is late or all late ones are at work
            at TOGETHER servers.
        """
        at_work = collections.Counter(job.number for job in self.running.values())
        late = {job.number for job in self.running.values() if time.monotonic() - job.since > LATE_SECONDS}
        open_ones = [number for number in self.missing if number not in at_work or (number in late and at_work[number] < TOGETHER)]
        return min(open_ones, key=at_work.__getitem__, default=None)

    def deal(self) -> None:
        free = [server for server, failed in self.failures.items()
                if server not in self.running and failed < TRIES and self.rested[server] <= time.monotonic()]
        for server in sorted(free, key=self.failures.__getitem__):
            number = self.due()
            if number is None:
                return
            first, last = self.spans[number]
            curl = self.client.started(
                server, "--range", f"{first}-{last}", "--output", str(self.part(server, number)), f"https://{server}/blobs/{self.offer.layer}",
            )
            self.running[server] = Job(number, curl, time.monotonic())

    def whole(self, piece: Path, number: int) -> bool:
        first, last = self.spans[number]
        return piece.is_file() and piece.stat().st_size == last - first + 1

    def settle(self) -> None:
        for server, job in list(self.running.items()):
            number, curl, _since = job
            if self.running.get(server) is not job or (curl and curl.poll() is None):
                continue
            del self.running[server]
            part = self.part(server, number)
            if curl and curl.returncode == 0 and self.whole(part, number):
                self.failures[server] = 0
                part.replace(self.pieces[number])
                self.missing.remove(number)
                self.stop([other for other, same in self.running.items() if same.number == number])
            else:
                self.failures[server] += 1
                self.rested[server] = time.monotonic() + PAUSE_SECONDS * self.failures[server]
                self.client.tokens.pop(server, None)

    def stop(self, servers: list[str]) -> None:
        for server in servers:
            number, curl, _since = self.running.pop(server)
            if curl:
                curl.kill()
                curl.wait()
            self.part(server, number).unlink(missing_ok=True)

    def gathered(self, until: float) -> bool:
        """Returns:
            Whether every piece came before the moment until of monotonic().
        """
        try:
            while self.missing:
                if time.monotonic() > until or min(self.failures.values()) >= TRIES:
                    return False
                self.deal()
                time.sleep(WAIT_SECONDS)
                self.settle()
        finally:
            self.stop(list(self.running))
        return True


def summed(path: Path) -> str:
    with path.open("rb") as handle:
        return f"sha256:{hashlib.file_digest(handle, 'sha256').hexdigest()}"


def joined(pieces: list[Path], target: Path) -> None:
    with target.open("wb") as whole:
        for piece in pieces:
            with piece.open("rb") as part:
                shutil.copyfileobj(part, whole)
            piece.unlink()


def unpacked(packed: Path, folder: Path) -> None:
    """Args:
        packed: the layer, which is gone then; ValueError when it holds
            anything but the files of a database.
        folder: where they go.
    """
    with tarfile.open(packed, "r:gz") as archive:
        members = archive.getmembers()
        if sorted(member.name for member in members if member.isreg()) != sorted(FILES) or len(members) != len(FILES):
            raise ValueError("the layer holds other files than a database")
        archive.extractall(folder, filter="data")
    packed.unlink()


def loaded(client: Client, offer: Offer, staging: Path, seconds: float) -> bool:
    """Returns:
        Whether staging/db now holds the database of offer: all of it has the
        digest AGREEING servers named, whichever servers the pieces came from.
        When the pieces of all do not fit together, each server is asked for
        the whole. Broken when pieces came but no database, False when none
        came, as from a sandbox that may not reach the servers.
    """
    until, packed, began = time.monotonic() + seconds, staging / "layer", False
    for servers in (offer.servers, *((server,) for server in offer.servers)):
        load = Load(client, offer._replace(servers=servers), staging)
        came = load.gathered(until)
        began = began or load.began()
        if came:
            joined(load.pieces, packed)
            if summed(packed) == offer.layer:
                (staging / "db").mkdir()
                unpacked(packed, staging / "db")
                return True
        elif servers == offer.servers:
            break
    if began:
        raise Broken("the download of trivy's database broke off or did not have the digest its servers name")
    return False
