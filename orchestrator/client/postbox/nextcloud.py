"""Makes the folder of the postbox and its two links on a Nextcloud, and proves what each link may do."""

from __future__ import annotations

import base64
import contextlib
import http.client
import json
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import NamedTuple

ADDS, READS = 4, 1
RIGHTS = 15
SECONDS = 60
GRANT_SECONDS = 1200
PAUSE = 3
MOST = 1 << 20
LOGIN = "/ocs/v2.php/core/apppassword"
SHARES = "/ocs/v2.php/apps/files_sharing/api/v1/shares"
HREF = re.compile(r"<(?:\w+:)?href>([^<]+)<")
OPEN = "anonymous:"
PLAIN = re.compile(r"[!-~]{1,500}")
TOKEN = re.compile(r"[A-Za-z0-9]{1,64}")


class Refused(Exception):
    pass


class Straight(urllib.request.HTTPRedirectHandler):
    """Follows no redirect: the login would go along."""

    def redirect_request(self, *_words: object) -> None:
        return None


class Call(NamedTuple):
    """Args:
        login: user:password.
    """

    method: str
    address: str
    login: str
    body: bytes


def asked(call: Call) -> tuple[int, str]:
    """Raises:
        Refused: the server gave no answer.
    """
    headers = {"User-Agent": "Sealed postbox", "OCS-APIRequest": "true", "X-Requested-With": "XMLHttpRequest", "Depth": "1"}
    if call.login:
        headers["Authorization"] = "Basic " + base64.b64encode(call.login.encode()).decode()
    request = urllib.request.Request(call.address, data=call.body if call.body or call.method == "POST" else None, headers=headers, method=call.method)
    try:
        with urllib.request.build_opener(Straight).open(request, timeout=SECONDS) as answer:
            return answer.status, answer.read(MOST).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, ""
    except (OSError, http.client.HTTPException) as error:
        raise Refused(f"{urllib.parse.urlsplit(call.address).netloc} gave no answer: {error}") from None


def form(**fields: str) -> bytes:
    return urllib.parse.urlencode(fields).encode()


def wanted(good: tuple[int, ...], call: Call, what: str) -> str:
    try:
        status, body = asked(call)
    except Refused as error:
        raise Refused(f"{error}, after {what}") from None
    if status not in good:
        raise Refused(f"the server answered {status} to {what}")
    return body


def granted(server: str, show: Callable[[str], None]) -> tuple[str, str]:
    """Args:
        show: gets the address where the owner of the account signs in.

    Returns:
        (user, password of this one program), once the owner agreed.
    """
    begun = json.loads(wanted((200,), Call("POST", f"{server}/index.php/login/v2", "", b""), "the wish to sign in"))
    poll = begun["poll"]
    if not poll["endpoint"].startswith(f"{server}/") or not begun["login"].startswith(f"{server}/"):
        raise Refused(f"the server names another address than {server}")
    if not PLAIN.fullmatch(begun["login"]):
        raise Refused("the server names an address with signs that belong in none")
    show(begun["login"])
    end = time.monotonic() + GRANT_SECONDS
    while time.monotonic() < end:
        status, body = asked(Call("POST", poll["endpoint"], "", form(token=poll["token"])))
        if status == 200:
            found = json.loads(body)
            return found["loginName"], found["appPassword"]
        time.sleep(PAUSE)
    raise Refused("nobody signed in within 20 minutes; run this again")


def linked(server: str, login: str, name: str, rights: int) -> str:
    """Returns:
        The address of a new public link to the folder name that has these
        rights and no other one.
    """
    fields = form(path=f"/{name}", shareType="3", permissions=str(rights))
    made = json.loads(wanted((200,), Call("POST", f"{server}{SHARES}?format=json", login, fields), "the wish for a link"))["ocs"]["data"]
    if made["permissions"] & RIGHTS != rights:
        change = Call("PUT", f"{server}{SHARES}/{int(made['id'])}?format=json", login, form(permissions=str(rights)))
        made = json.loads(wanted((200,), change, "the change of a link"))["ocs"]["data"]
    if made["permissions"] & RIGHTS != rights:
        raise Refused("the server gives the link other rights than it was asked for")
    if not TOKEN.fullmatch(made["token"]):
        raise Refused("the server names a link that is none")
    return f"{server}/public.php/dav/files/{made['token']}"


def allowed(method: str, address: str, body: bytes) -> bool:
    return asked(Call(method, address, OPEN, body))[0] // 100 == 2


def proven(adds: str, reads: str) -> None:
    """Raises:
        Refused: a link can do more or less than it should.
    """
    name, body = f"probe-{secrets.token_hex(8)}.txt", b"first"
    added, seen = f"{adds}/{name}", f"{reads}/{name}"
    if not allowed("PUT", added, body):
        raise Refused("the link that adds files adds none")
    allowed("PUT", added, b"second")
    if asked(Call("GET", seen, OPEN, b"")) != (200, body.decode()):
        raise Refused("the link that reads does not show the first file that was added")
    doors = {"reads": ("GET", added), "lists": ("PROPFIND", f"{adds}/"), "deletes": ("DELETE", added)}
    wrong = [word for word, (method, address) in doors.items() if allowed(method, address, b"")]
    wrong += [word for word, (method, address) in {"adds": ("PUT", f"{seen}.new"), "changes": ("PUT", seen), "removes": ("DELETE", seen)}.items() if allowed(method, address, body)]
    if wrong:
        raise Refused(f"a link does what it must not: {', '.join(wrong)}")


def emptied(folder: str, login: str) -> None:
    """Removes the files of proven(), so that the folder is empty again."""
    rows = wanted((207,), Call("PROPFIND", f"{folder}/", login, b""), "the wish for a list")
    names = [href.rpartition("/")[2] for href in HREF.findall(rows)]
    for name in filter(None, names):
        if not name.startswith("probe-"):
            raise Refused("the folder holds a file that is not of this set-up")
        wanted((204,), Call("DELETE", f"{folder}/{name}", login, b""), "the wish to delete a probe")


def undone(call: Call, what: str) -> None:
    """Takes back what a set-up that failed made, or names what stays."""
    try:
        wanted((200, 204, 404), call, "")
    except Refused:
        print(f"postbox: {what} is still on the server; check it there and remove it", file=sys.stderr)


def removed(folder: str, login: str) -> None:
    undone(Call("DELETE", folder, login, b""), f"the new folder {folder.rpartition('/')[2]} with its links")


def signed_out(server: str, login: str) -> None:
    undone(Call("DELETE", f"{server}{LOGIN}", login, b""), "the password of this program, Sealed postbox,")


def made(server: str, login: str, name: str) -> dict[str, str]:
    """Returns:
        {address, adds, reads} of the new folder name, which goes again when
        a link fails.

    Raises:
        Refused: the folder is there already, or a link fails its proof.
    """
    folder = f"{server}/remote.php/dav/files/{urllib.parse.quote(login.partition(':')[0])}/{name}"
    wanted((201,), Call("MKCOL", folder, login, b""), f"the wish for a new folder {name}; is it there already? Then give another name with --name")
    with contextlib.ExitStack() as undo:
        undo.callback(removed, folder, login)
        adds, reads = linked(server, login, name, ADDS), linked(server, login, name, READS)
        proven(adds, reads)
        emptied(folder, login)
        undo.pop_all()
    return {"address": folder, "adds": adds, "reads": reads}
