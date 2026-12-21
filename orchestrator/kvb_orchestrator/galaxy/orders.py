from __future__ import annotations

import re
import secrets
import string
import time
from http import HTTPStatus

from ..errors import Conflict, Missing, ToolError, Unavailable, Unsigned
from ..fields import decode, expect, visible
from ..signed import signing, verifier
from ..skill_scripts import RASCI
from . import world

SIGN_ROUTE = "/api/galaxy/order/sign"
ORDER_ROUTE = "/api/galaxy/order"
KIND = "build-order"
TASK = re.compile(r"order/[a-z]{8}(?:-(?=[a-z0-9-]{1,48}\Z)[a-z0-9]+(?:-[a-z0-9]+)*)?")
TITLE = re.compile(r"(?=[^\x00-\x1f\x7f-\x9f]*\S)[^\x00-\x1f\x7f-\x9f]{1,120}")
INTENT = re.compile(r"(?=[^\x00]*\S)[^\x00]{1,2000}")
PLANET = re.compile(r"[^\x00-\x20\x7f-\x9f/]{1,100}(?:/[^\x00-\x20\x7f-\x9f/]{1,100}){2}")
FLAGS = ("--title=", "--description=", "--kind=", "--for-repo=")
REQUIREMENT = "requirement"
FIELDS = ("planet", "title", "intent")
PROOF = "proof"
TOKEN_LETTERS = 8
WORDS_LIMIT = 48
NOT_WORD = re.compile(r"[^a-z0-9]+")
REPLAYED = {"reason": "replayed: this signature was already used for this build order"}
OUTPUT_SHOWN = 300


def item(planet: str, title: str, intent: str) -> dict:
    return {"kind": KIND, "planet": planet, "title": title, "intent": intent}


def problem(planet: object, title: object, intent: object) -> str | None:
    """Returns:
        Why a build order (401 decision 2) is malformed, or None: title one
        line (str.splitlines()) of 1 to 120 characters without a control
        character, intent 1 to 2000 characters without NUL, each with a
        visible character, and planet a host/owner/repository id without a
        . or .. part.
    """
    if not isinstance(title, str) or not TITLE.fullmatch(title) or title.splitlines() != [title]:
        return "title must be one line of 1 to 120 characters without control characters"
    if not isinstance(intent, str) or not INTENT.fullmatch(intent):
        return "intent must be 1 to 2000 characters"
    if not isinstance(planet, str) or not PLANET.fullmatch(planet) or {".", ".."} & set(planet.split("/")):
        return "planet must be a host/owner/repository id"
    return None


def asked(payload: dict, names: tuple[str, ...]) -> dict:
    """Returns:
        The build order item of a request holding exactly names.

    Raises:
        ToolError for another field set, a value problem() refuses, a text
        holding a lone surrogate (signing.encoding_problem()), which no
        argv encodes, or a text no prompt shows as signed; each before a
        proof is checked or used.
    """
    expect(payload, names)
    found = item(payload["planet"], payload["title"], payload["intent"])
    why = problem(found["planet"], found["title"], found["intent"]) or signing.encoding_problem(found, "build order")
    if why is not None:
        raise ToolError(why)
    visible(found)
    return found


def known(hub: object, planet: str) -> None:
    if planet not in world.repos_of(hub.tree.get()):
        raise Missing(planet)


def proven(hub: object, proof: object, order: dict) -> None:
    """Raises:
        Conflict {reason} for an approval already used for the order,
        Unsigned for any other proof no pinned key signed listing it.
    """
    trust = verifier.Trust(approvers=hub.approvers, replay=hub.replay, origin=signing.origin_of(hub.public_port))
    try:
        verifier.check(proof, order, "", trust, time.time())
    except verifier.Replayed:
        raise Conflict(dict(REPLAYED)) from None
    except signing.Refused as error:
        raise Unsigned(f"unsigned: {error}") from None


def task_of(title: str, token: str) -> str:
    """Returns:
        The register slug of a build order: order/, the token and the
        title's words, lower-case, joined by - and cut at WORDS_LIMIT.
    """
    words = NOT_WORD.sub("-", title.lower()).strip("-")[:WORDS_LIMIT].strip("-")
    return f"order/{token}-{words}" if words else f"order/{token}"


def token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(TOKEN_LETTERS))


def args_of(task: str, order: dict) -> list[str]:
    """Returns:
        The rasci.py arguments that add the build order as task, each value
        in the = form of FLAGS.
    """
    return ["set", task, *(flag + value for flag, value in zip(FLAGS, (order["title"], order["intent"], REQUIREMENT, order["planet"]), strict=True))]


def values_of(task: str, argv: object) -> list[str] | None:
    shaped = isinstance(argv, list) and len(argv) == 2 + len(FLAGS) and all(isinstance(part, str) for part in argv)
    if not shaped or argv[:2] != ["set", task] or not all(part.startswith(flag) for part, flag in zip(argv[2:], FLAGS, strict=True)):
        return None
    return [part.removeprefix(flag) for part, flag in zip(argv[2:], FLAGS, strict=True)]


def checked(task: object, argv: object) -> list[str]:
    """Args:
        task: the register task a build order adds, a TASK slug.
        argv: the rasci.py arguments, exactly `set <task> --title=<title>
            --description=<intent> --kind=requirement --for-repo=<planet>`,
            the values as problem() takes them; the = form keeps a value
            that starts with a dash a value.

    Returns:
        argv, as the hub hands it to rasci.py.

    Raises:
        signing.Refused for every other task or argv.
    """
    if not isinstance(task, str) or not TASK.fullmatch(task):
        raise signing.Refused("the task is no build order slug order/<8 letters>-<words>")
    values = values_of(task, argv)
    if values is None:
        raise signing.Refused("the argv is no rasci.py set of this build order")
    title, intent, kind, planet = values
    why = problem(planet, title, intent) if kind == REQUIREMENT else "a build order adds a task of kind requirement"
    if why is not None:
        raise signing.Refused(why)
    return argv


def sign(hub: object, body: bytes) -> dict:
    """Returns:
        hub.challenge_for() of the build order.

    Raises:
        ToolError for a malformed order, Missing for a planet the galaxy
        does not hold.
    """
    order = asked(decode(body), FIELDS)
    known(hub, order["planet"])
    return hub.challenge_for([order])


def placed(hub: object, body: bytes) -> dict:
    """Returns:
        {task}: the one register task of kind requirement rasci.py set
        adds for the signed build order (401 decision 2), with title,
        description and repo; it starts no agent.

    Raises:
        ToolError, Missing, Unsigned or Conflict before anything is
        written, in that order; Unavailable when rasci.py fails.
    """
    payload = decode(body)
    order = asked(payload, (*FIELDS, PROOF) if PROOF in payload else FIELDS)
    known(hub, order["planet"])
    proven(hub, payload.get(PROOF), order)
    task = task_of(order["title"], token())
    run = hub.scripts.run(RASCI, checked(task, args_of(task, order)))
    if run["code"] != 0:
        raise Unavailable(f"rasci.py refused the build order ({run['code']}): {run['stderr'].strip()[-OUTPUT_SHOWN:]}")
    return {"task": task}


ROUTES = {SIGN_ROUTE: sign, ORDER_ROUTE: placed}


def answer(handler: object, path: str, body: bytes) -> None:
    """Args:
        handler: the request's Handler, past the same-origin guard.
        path: one of ROUTES.
        body: the request's body.
    """
    handler.answer(lambda: ROUTES[path](handler.server.hub, body), HTTPStatus.OK)
