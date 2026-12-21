from __future__ import annotations

import contextlib
import datetime
import errno
import fcntl
import json
import os
import secrets
import shutil
import stat
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

import shell_segments
from passkey import verify_assertion
from rule_match import RULES_LIMIT, rules_problem
from signing import (
    LIFETIME,
    PRUNE_LIFETIME,
    REVIEW_LIFETIME,
    Refused,
    checked_approval,
    checked_rule,
    item_hash,
    lifetime,
    load_pinned,
)

FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
READ_LIMIT = 1 << 20
MAX_LIFETIME = max(LIFETIME, REVIEW_LIFETIME, PRUNE_LIFETIME)
REPLAY_MARGIN = 86400
CLOCK_SLACK = 300
RULES_KEY = "rules"
PROOF_KEYS = {"payload", "assertion"}


class Trust(NamedTuple):
    approvers: Path
    replay: Path
    origin: str


class Replayed(Refused):
    pass


def pinned(path: Path) -> list[dict]:
    entries = load_pinned(path)
    if not entries:
        raise Refused("no key is pinned")
    return entries


def write_at(folder: int, name: str, data: dict) -> None:
    """Args:
        folder: the open directory the file goes into.
        name: the file's name there; a link of that name is replaced, never
            followed.
        data: written as JSON with mode 0600, by rename.
    """
    temp = f".{name}-{secrets.token_hex(8)}"
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=folder)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=1, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, name, src_dir_fd=folder, dst_dir_fd=folder)
    except OSError:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp, dir_fd=folder)
        raise


def write_private(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        write_at(folder, path.name, data)
    finally:
        os.close(folder)


def read_regular(name: str | Path, dir_fd: int | None) -> bytes:
    """Args:
        name: the file, relative to dir_fd or a path; a link, FIFO or other
            non-regular file raises OSError, so does one over READ_LIMIT bytes.
        dir_fd: the open directory name is relative to, or None.

    Returns:
        The file's bytes.
    """
    fd = os.open(name, FILE, dir_fd=dir_fd)
    with open(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(name))
        data = handle.read(READ_LIMIT + 1)
    if len(data) > READ_LIMIT:
        raise OSError(errno.EFBIG, f"larger than {READ_LIMIT} bytes", str(name))
    return data


def descend(folder: int, part: str, create: bool, follow: bool) -> int:
    """Args:
        folder: an open directory, closed once part is open.
        part: one name in it.
        create: make a missing part with mode 0700.
        follow: follow part when it is a link.

    Returns:
        The open directory part.
    """
    try:
        child = os.open(part, FOLDER, dir_fd=folder)
    except FileNotFoundError:
        if not create:
            raise
        with contextlib.suppress(FileExistsError):
            os.mkdir(part, 0o700, dir_fd=folder)
        child = os.open(part, FOLDER, dir_fd=folder)
    except OSError as error:
        if error.errno not in (errno.ELOOP, errno.ENOTDIR) or not follow:
            raise
        child = os.open(part, FOLDER & ~os.O_NOFOLLOW, dir_fd=folder)
    os.close(folder)
    return child


@contextlib.contextmanager
def private_dir(path: Path, create: bool) -> Iterator[int]:
    """Args:
        path: the directory, opened from / one name at a time by descend();
            a link is followed only by a process other than root, and only
            while every directory entered so far is root's and no one else
            can write it.
        create: make missing directories with mode 0700.

    Returns:
        The open directory, closed on exit.

    Raises:
        Refused unless it is a directory of this effective uid that no one
        else can write, reached without a link descend() did not follow.
    """
    folder = os.open("/", FOLDER)
    rooted = os.geteuid() != 0
    try:
        for part in path.absolute().parts[1:]:
            held = os.fstat(folder)
            rooted = rooted and held.st_uid == 0 and not held.st_mode & 0o022
            folder = descend(folder, part, create, rooted)
        found = os.fstat(folder)
    except OSError as error:
        os.close(folder)
        raise Refused(f"{path}: {error.filename}: {error.strerror or error}") from error
    if found.st_uid != os.geteuid() or found.st_mode & 0o022:
        os.close(folder)
        raise Refused(f"{path} is no directory of uid {os.geteuid()}, or others can write it")
    try:
        yield folder
    finally:
        os.close(folder)


def remove_at(folder: int, name: str) -> None:
    """Args:
        folder: the open directory.
        name: the entry to remove: a real directory with all below it through
            shutil.rmtree, which refuses a link swapped in; anything else as
            the name itself, never what a link names.
    """
    try:
        if stat.S_ISDIR(os.lstat(name, dir_fd=folder).st_mode):
            shutil.rmtree(name, dir_fd=folder)
        else:
            os.unlink(name, dir_fd=folder)
    except FileNotFoundError:
        return


def unreported(folder: int, out: int, name: str, result: dict, error: OSError) -> None:
    """Args:
        folder: the open jobs directory.
        out: the open results directory.
        name: the job whose result could not be written; it moves to
            .<id>.unreported in out, or is removed where that move fails, so
            it never runs again.
        result: its result, printed on stderr as one line.
        error: why the result could not be written.
    """
    kept = f".{Path(name).stem}.unreported"
    print(f"no result for {name}: {error}; the job is kept as {kept} beside the results: {json.dumps(result, sort_keys=True)}", file=sys.stderr)
    try:
        os.rename(name, kept, src_dir_fd=folder, dst_dir_fd=out)
    except OSError:
        try:
            remove_at(folder, name)
        except OSError as stuck:
            print(f"kept {name}: {stuck}", file=sys.stderr)


def drain(jobs: Path, results: Path, run: Callable[[int, str], dict | None]) -> int:
    """Args:
        jobs: the directory the hub writes jobs into.
        results: the directory each result goes to under its job's name;
            made when missing.
        run: called with the open jobs directory and each entry's name, in
            sorted order; returns the entry's result, or None for no job.

    Returns:
        The number of results written. Every entry is removed after its
        result, each write and removal relative to the open directories; a
        result that cannot be written goes to unreported(), a removal that
        fails prints one line on stderr, and the cycle goes on; a refused
        directory changes nothing and prints one line.
    """
    with contextlib.ExitStack() as stack:
        try:
            folder = stack.enter_context(private_dir(jobs, False))
            out = stack.enter_context(private_dir(results, True))
        except Refused as error:
            print(f"refused, nothing done: {error}", file=sys.stderr)
            return 0
        with os.scandir(folder) as entries:
            names = sorted(entry.name for entry in entries)
        handled = 0
        for name in names:
            result = run(folder, name)
            if result is not None:
                try:
                    write_at(out, name, result)
                    handled += 1
                except OSError as error:
                    unreported(folder, out, name, result, error)
                    continue
            try:
                remove_at(folder, name)
            except OSError as error:
                print(f"kept {name}: {error}", file=sys.stderr)
        return handled


def pin(path: Path, entry: dict, now: float) -> list[dict]:
    stamp = datetime.datetime.fromtimestamp(now, datetime.UTC).isoformat(timespec="seconds")
    entries = [old for old in load_pinned(path) if old["id"] != entry["id"]] + [{**entry, "pinned": stamp}]
    write_private(path, {"credentials": entries})
    return entries


def read_store(store: Path) -> dict:
    try:
        data = json.loads(store.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"used": {}, "counts": {}}
    except (OSError, ValueError, RecursionError) as error:
        raise Refused(f"the replay store {store} is unreadable") from error
    counts = data.get("counts") if isinstance(data, dict) else None
    shaped = isinstance(counts, dict) and all(isinstance(last, dict) and isinstance(last.get("count"), int) and isinstance(last.get("nonce"), str) for last in counts.values())
    if not shaped or not isinstance(data.get("used"), dict):
        raise Refused(f"the replay store {store} is malformed")
    return data


def consume(store: Path, key: str, expires: int, credential: str, count: int, nonce: str, now: float) -> None:
    """Args:
        store: the executor's own replay store, outside the hub's reach.
        key: the one-time id, nonce and item hash.
        expires: until when the id must stay known.
        credential: the id of the key that signed.
        count: its signature counter; 0 when the authenticator keeps none.
        nonce: the payload nonce; one bulk signature carries one counter.
        now: the current time in epoch seconds.

    An assertion the store accepted once (its nonce, credential and count
    under "seen" until expires) passes the counter check for its other
    items later too: a prune's apply job uses its approval at the deadline,
    after other signatures moved the counter on. A used id stays known
    until REPLAY_MARGIN after its expiry, an expiry more than MAX_LIFETIME
    ahead is refused, and so is every use while now lies more than
    CLOCK_SLACK before "newest", the latest use the store saw, so a clock
    set back cannot revive a used signature.
    """
    if expires > now + MAX_LIFETIME:
        raise Refused("the expiry lies further ahead than any approval may live")
    store.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(store.with_name(f"{store.name}.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        state = read_store(store)
        newest = state.get("newest") if isinstance(state.get("newest"), int | float) and not isinstance(state.get("newest"), bool) else 0
        if now + CLOCK_SLACK < newest:
            raise Refused(f"the host clock lies {int(newest - now)} s behind the replay store's newest use; set the clock right before signing again")
        used = {name: until for name, until in state["used"].items() if isinstance(until, int | float) and until + REPLAY_MARGIN > now}
        if key in used:
            raise Replayed("this signature was already used for this item")
        seen, mark = live_seen(state.get("seen"), now), {"credential": credential, "count": count, "until": expires}
        last = state["counts"].get(credential)
        fresh = last is None or count > last["count"] or (count == last["count"] and (count == 0 or nonce == last["nonce"]))
        if not fresh and seen.get(nonce) != mark:
            raise Refused("the signature counter did not grow: a cloned authenticator or a replay")
        counts = {**state["counts"], credential: {"count": count, "nonce": nonce}} if fresh else state["counts"]
        write_private(store, {"used": {**used, key: expires}, "counts": counts, "seen": {**seen, nonce: mark}, "newest": max(newest, now)})
    finally:
        os.close(descriptor)


def live_seen(raw: object, now: float) -> dict[str, dict]:
    """Returns:
        The "seen" entries of the replay store whose until lies after now;
        none for a store written before them.
    """
    if not isinstance(raw, dict):
        return {}
    return {nonce: entry for nonce, entry in raw.items() if isinstance(entry, dict) and isinstance(entry.get("until"), int | float) and entry["until"] > now}


def rule_proof(proof: object) -> bool:
    payload = proof.get("payload") if isinstance(proof, dict) else None
    return isinstance(proof, dict) and (set(proof) == {RULES_KEY} or (isinstance(payload, dict) and payload.get("kind") == "rule"))


def listed(proof: object, item: dict) -> bool:
    """Args:
        proof: a proof as a request carries it, None for none.
        item: the item to look for.

    Returns:
        Whether proof's payload names item among its items; the signature is
        not checked.
    """
    payload = proof.get("payload") if isinstance(proof, dict) else None
    items = payload.get("items") if isinstance(payload, dict) else None
    return isinstance(items, list) and item_hash(item) in items


def checked_rules(proof: dict, trust: Trust, now: float) -> list[dict]:
    """Args:
        proof: {"payload", "assertion"} of one signed rule, or {RULES_KEY:
            [...]} of up to RULES_LIMIT of them, the rules a grant of a chain
            rests on.

    Returns:
        The rule payloads, once each is a well-formed unexpired rule a
        pinned key signed.
    """
    proofs = proof[RULES_KEY] if set(proof) == {RULES_KEY} else [proof]
    if not isinstance(proofs, list) or not 1 <= len(proofs) <= RULES_LIMIT or not all(isinstance(each, dict) and set(each) == PROOF_KEYS for each in proofs):
        raise Refused("no signature")
    keys = pinned(trust.approvers)
    for each in proofs:
        checked_rule(each["payload"], now)
        verify_assertion(each["assertion"], each["payload"], keys, trust.origin)
    return [each["payload"] for each in proofs]


def check(proof: object, item: dict, gate: str, trust: Trust, now: float) -> None:
    """Args:
        proof: {"payload", "assertion"} the Orchestrator relayed for the item,
            or checked_rules()' list of signed rules.
        item: the executor's own item, built from what it is about to do.
        gate: pass or fail as the executor itself saw it; a rule approves a
            review on pass only.
        trust: the pinned keys, the executor's replay store and the origin.
        now: the current time in epoch seconds.

    Raises:
        Refused with the reason, unless a pinned key signed an unexpired
        approval that lists the item and is used here for the first time, or
        unexpired rules that together allow the item (rule_match).
    """
    if rule_proof(proof):
        problem = rules_problem(checked_rules(proof, trust, now), item, gate, now)
        if problem:
            raise Refused(f"the signed rule does not match this item: {problem}")
        return
    if not isinstance(proof, dict) or set(proof) != PROOF_KEYS:
        raise Refused("no signature")
    payload = proof["payload"]
    checked_approval(payload, now, lifetime([item]))
    count = verify_assertion(proof["assertion"], payload, pinned(trust.approvers), trust.origin)
    if not listed(proof, item):
        raise Refused("the signature does not list this item")
    consume(trust.replay, f"{payload['nonce']}:{item_hash(item)}", payload["expires"], proof["assertion"]["id"], count, payload["nonce"], now)


def located(word: str, cwd: str) -> str:
    """Args:
        word: a word that names a path, as bash passes it on.
        cwd: the absolute directory it is read from.

    Returns:
        Where the word leads on disk (os.path.realpath()), written below the
        deepest of cwd and its parents whose real path holds it, relative
        again for a relative word; the word as written when that is where
        it leads.
    """
    lexical = os.path.normpath(os.path.join(cwd, word))
    real = Path(os.path.realpath(lexical))
    above = next(folder for folder in (Path(cwd), *Path(cwd).parents) if real.is_relative_to(os.path.realpath(folder)))
    found = os.path.normpath(above / real.relative_to(os.path.realpath(above)))
    if found == lexical:
        return word
    return found if word.startswith("/") else os.path.relpath(found, cwd)


def on_disk(command: str, cwd: str) -> str:
    """Returns:
        The command with each word that holds a / and no quote or escape as
        located() reads it from cwd; the command as is when
        shell_segments.parsed() refuses it.
    """
    parts, refused = shell_segments.parsed(command)
    if refused:
        return command
    pieces, start = [], 0
    for part in parts:
        for written, value in zip(part.words, part.values, strict=True):
            at = command.index(written, start)
            pieces += [command[start:at], located(value, cwd) if written == value and "/" in value else written]
            start = at + len(written)
    return "".join(pieces) + command[start:]


def check_here(proof: object, item: dict, gate: str, trust: Trust, now: float) -> None:
    """Args:
        As check() takes them, on the host the item runs on.

    Raises:
        As check(), and for a signed rule of an ask also unless the rules
        allow its command as on_disk() reads it from the ask's absolute
        directory.
    """
    check(proof, item, gate, trust, now)
    if rule_proof(proof) and item["kind"] == "ask":
        if not item["cwd"].startswith("/"):
            raise Refused("the ask names no absolute directory")
        check(proof, {**item, "command": on_disk(item["command"], item["cwd"])}, gate, trust, now)


def check_approved(proof: object, item: dict, gate: str, trust: Trust, now: float) -> None:
    """Args:
        As check() takes them, for an item whose approval decides a commit:
        a commit ask, its tree-commit, or a review approval.py commit or
        verify consumes.

    Raises:
        Refused for a signed rule, which never decides a commit, and
        otherwise as check(), which consumes the approval in the replay
        store before the caller writes anything; OSError when that store
        cannot be written, so the caller writes nothing either.
    """
    payload = proof.get("payload") if isinstance(proof, dict) else None
    if rule_proof(proof) or (isinstance(payload, dict) and payload.get("kind") != "approve"):
        raise Refused("a commit runs only under an approval the operator signed for it, never under a rule")
    check(proof, item, gate, trust, now)


def check_alone(proof: object, item: dict, gate: str, trust: Trust, now: float) -> None:
    """Args:
        As check() takes them, for a raw ask (signing.raw_ask()).

    Raises:
        Refused unless the approval lists that item and no other, before
        anything is consumed; otherwise as check_approved().
    """
    payload = proof.get("payload") if isinstance(proof, dict) else None
    if not isinstance(payload, dict) or payload.get("items") != [item_hash(item)]:
        raise Refused("a raw ask runs only under an approval the operator signed for it alone")
    check_approved(proof, item, gate, trust, now)
