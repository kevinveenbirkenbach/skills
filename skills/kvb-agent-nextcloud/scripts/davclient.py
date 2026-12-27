from __future__ import annotations

import hashlib
import http.client
import json
import ssl
from base64 import b64encode
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO
from urllib.parse import quote, unquote, urlencode, urlsplit
from xml.parsers import expat

from pathrules import Changed, Refused

TIMEOUT = 60
BLOCK = 1 << 20
ANSWER_LIMIT = 64 << 20
FILES = "/remote.php/dav/files/"
SHARING = "/ocs/v2.php/apps/files_sharing/api/v1/"
ASK = (
    b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns" xmlns:nc="http://nextcloud.org/ns"><d:prop>'
    b"<d:resourcetype/><d:getetag/><oc:fileid/><oc:size/><oc:permissions/><nc:mount-type/></d:prop></d:propfind>"
)
WANTED = {
    "DAV: href": "href",
    "DAV: getetag": "etag",
    "http://owncloud.org/ns fileid": "fileid",
    "http://owncloud.org/ns size": "size",
    "http://owncloud.org/ns permissions": "permissions",
    "http://nextcloud.org/ns mount-type": "mount",
}


@dataclass(frozen=True)
class Entry:
    parts: tuple[str, ...]
    folder: bool
    fileid: str
    etag: str
    size: int
    foreign: bool

    @property
    def path(self) -> str:
        return "/".join(self.parts)


def rows(text: bytes) -> list[dict[str, str]]:
    """Returns:
        One dict per response of a DAV multistatus, with the keys of WANTED
        that have a value, and "collection" for a folder.
    """
    found: list[dict[str, str]] = []
    letters: list[str] = []

    def start(name: str, _attributes: dict) -> None:
        letters.clear()
        if name == "DAV: response":
            found.append({})
        elif name == "DAV: collection" and found:
            found[-1]["collection"] = "yes"

    def end(name: str) -> None:
        value = "".join(letters).strip()
        letters.clear()
        if value and found and name in WANTED:
            found[-1][WANTED[name]] = value

    def doctype(*_declaration: object) -> None:
        raise Refused("the folder listing declares a document type")

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = letters.append
    parser.StartDoctypeDeclHandler = doctype
    try:
        parser.Parse(text, True)
    except expat.ExpatError:
        raise Refused("the folder listing is no valid XML") from None
    return found


class Cloud:
    def __init__(self, server: str, user: str, secret: str) -> None:
        address = urlsplit(server)
        try:
            self.port = address.port
        except ValueError:
            raise Refused("--server has no valid port") from None
        if address.scheme != "https" or not address.hostname or address.username is not None or address.query or address.fragment:
            raise Refused("--server must be a plain https address")
        self.host = address.hostname
        self.prefix = address.path.rstrip("/")
        self.server = f"https://{address.netloc}{self.prefix}"
        self.user = user
        login = b64encode(f"{user}:{secret}".encode()).decode()
        self._headers = {"Authorization": f"Basic {login}", "Cache-Control": "no-cache", "User-Agent": "kvb-agent-nextcloud"}

    @contextmanager
    def answer(self, method: str, target: str, headers: dict[str, str], body: bytes | BinaryIO | None) -> Iterator[http.client.HTTPResponse]:
        """Yields:
            The answer of the server itself: a redirect is not followed, so the
            login never reaches another address.
        """
        link = http.client.HTTPSConnection(self.host, self.port, timeout=TIMEOUT, context=ssl.create_default_context())
        try:
            link.request(method, self.prefix + target, body=body, headers={**self._headers, **headers})
            yield link.getresponse()
        except (OSError, http.client.HTTPException) as error:
            raise Refused(f"{method} broke off ({type(error).__name__}), its outcome is unknown; the same command can run again") from None
        finally:
            link.close()

    def address(self, path: str) -> str:
        return FILES + quote(self.user, safe="") + "/" + "/".join(quote(name, safe="") for name in path.split("/"))

    def entry(self, row: dict[str, str]) -> Entry:
        home = [unquote(name) for name in (self.prefix + self.address("")).rstrip("/").split("/")]
        try:
            names = [unquote(name, errors="strict") for name in urlsplit(row["href"]).path.rstrip("/").split("/")]
            size, fileid, etag = int(row["size"]), row["fileid"], row["etag"]
        except (KeyError, ValueError):
            raise Refused("the folder listing lacks a file id, an ETag or a size") from None
        if names[: len(home)] != home:
            raise Refused("the folder listing names a place outside the account")
        foreign = bool(row.get("mount")) or not {"S", "M"}.isdisjoint(row.get("permissions") or "")
        return Entry(tuple(names[len(home):]), "collection" in row, fileid, etag, size, foreign)

    def listing(self, path: str, depth: str) -> list[Entry]:
        """Args:
            depth: "0" for the place itself, "1" with what lies directly in it.

        Returns:
            The entries, none when the place does not exist.
        """
        with self.answer("PROPFIND", self.address(path), {"Depth": depth, "Content-Type": "application/xml"}, ASK) as reply:
            if reply.status == http.client.NOT_FOUND:
                return []
            if reply.status != http.client.MULTI_STATUS:
                raise Refused(f"PROPFIND answered {reply.status}")
            text = reply.read(ANSWER_LIMIT)
        return [self.entry(row) for row in rows(text)]

    def one(self, path: str) -> Entry | None:
        found = self.listing(path, "0")
        return found[0] if found else None

    def fetch(self, entry: Entry, sink: Callable[[bytes], object]) -> str:
        """Returns:
            The SHA-256 of exactly the version the entry names.
        """
        digest, left = hashlib.sha256(), entry.size
        with self.answer("GET", self.address(entry.path), {"If-Match": entry.etag}, None) as reply:
            if reply.status in (http.client.PRECONDITION_FAILED, http.client.NOT_FOUND):
                raise Changed("the file changed on the server meanwhile")
            if reply.status != http.client.OK:
                raise Refused(f"GET answered {reply.status}")
            while left >= 0 and (block := reply.read(BLOCK)):
                left -= len(block)
                if left >= 0:
                    digest.update(block)
                    sink(block)
        if left:
            raise Changed("the file has another size than listed")
        return digest.hexdigest()

    def put(self, path: str, source: BinaryIO, headers: dict[str, str]) -> None:
        with self.answer("PUT", self.address(path), {"Content-Type": "application/octet-stream", **headers}, source) as reply:
            if reply.status == http.client.PRECONDITION_FAILED:
                raise Changed("the place on the server changed meanwhile, nothing was replaced")
            if reply.status not in (http.client.CREATED, http.client.NO_CONTENT):
                raise Refused(f"PUT answered {reply.status}")

    def ocs(self, method: str, call: str, values: dict[str, str]) -> object:
        fields = urlencode(values)
        target, body = f"{SHARING}{call}?format=json", None
        headers = {"OCS-APIRequest": "true", "Accept": "application/json"}
        if method == "POST":
            body = fields.encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            target = f"{target}&{fields}"
        with self.answer(method, target, headers, body) as reply:
            if reply.status != http.client.OK:
                raise Refused(f"{method} {call} answered {reply.status}")
            text = reply.read(ANSWER_LIMIT)
        try:
            return json.loads(text)["ocs"]["data"]
        except (ValueError, KeyError, TypeError):
            raise Refused(f"{method} {call} gave no readable answer") from None
