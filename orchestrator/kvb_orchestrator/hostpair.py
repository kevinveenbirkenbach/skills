from __future__ import annotations

import hmac
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ToolError, Unsigned
from .fields import decode, expect
from .records import read_json, write_atomic
from .signed import client_module, passkey, signing

hostkem = client_module("hostkem", {"signing": signing, "passkey": passkey})
hostkey = client_module("hostkey", {"signing": signing, "passkey": passkey, "hostkem": hostkem})

HOST_ROUTE = "/api/host"
HOST_OFFER = "/api/host/offer"
PAIR_SIGN = "/api/host/pair/sign"
PAIR_ROUTE = "/api/host/pair"
PAIR_ACTIONS = {PAIR_SIGN: "sign_pairing", PAIR_ROUTE: "confirm_pairing"}
HOST_FILE = "host-client.json"
OFFERS_LIMIT = 256
OFFER_SECONDS = hostkey.OFFER_SECONDS
SEEN_LIMIT = 4096
OFFER_SEEN_LIMIT = 4096
SENT = "the request was sent before: each signed request is taken once"
CROWDED = "too many signed host key offers within two minutes: the host client offers again within a minute"
BEFORE_START = f"the hub restarted: it takes requests stamped more than {hostkey.WINDOW} seconds after its start only; sign this one again with a new time and nonce once that passed"
NO_OFFER = "host key: no computer offered this code within ten minutes; type the code your terminal shows, Enter there makes a new one"
FULL = "host key: too many offers wait for a code; offer again in a few minutes"
UNPAIRED = "no host client is paired: click your picture in the hub and press Link this computer; until then the hub takes no secret"
PAIR_AUDIT = "host.pair"


def first_time(seen: dict[str, float], nonce: str, now: float, limit: int, window: int) -> str | None:
    """Args:
        seen: one cache of request nonces by arrival.
        limit: the most nonces it holds; a full cache refuses the request
            instead of forgetting a nonce younger than 2 * window seconds,
            so no flood makes a taken request new again.
        window: the seconds a signed request's time may lie from the hub's
            clock, as the signature check that hands out nonce accepts it.

    Returns:
        Why nonce is not taken, or None once it is recorded.
    """
    for nonce_seen in [key for key, at in seen.items() if now - at > 2 * window]:
        del seen[nonce_seen]
    if nonce in seen:
        return SENT
    if len(seen) >= limit:
        return CROWDED
    seen[nonce] = now
    return None


def before_start(stamp: int, started: int) -> bool:
    """Args:
        stamp: the time a signed request carries.
        started: the whole second the hub started in.

    Returns:
        Whether the hub refuses the request with BEFORE_START: stamped at or
        before started + hostkey.WINDOW.
    """
    return stamp <= started + hostkey.WINDOW


@dataclass
class HostDesk:
    """Args:
        offers: the key pairs host clients offered, by signing key, each
            for OFFER_SECONDS, with the commitment to its pairing code and
            the offer's salt; at most OFFERS_LIMIT live ones: a new key
            waits while it is full and never displaces one, a repeat, which
            only the key itself can sign, replaces its own commitment; in
            memory only.
        seen: the nonces of the paired host client's signed requests of the
            last 2 * WINDOW seconds, so each one is taken once; nothing else
            enters it, so no offer crowds the paired host client out.
        offer_seen: the same for the requests of every offered key.
        current: the paired item as loaded once: None before the first
            read, {} for none.
        started: the whole second the hub started in, as before_start()
            reads it.
    """

    lock: threading.Lock = field(default_factory=threading.Lock)
    offers: dict[str, dict] = field(default_factory=dict)
    seen: dict[str, float] = field(default_factory=dict)
    offer_seen: dict[str, float] = field(default_factory=dict)
    current: dict | None = None
    started: int = field(default_factory=lambda: int(time.time()))

    def offer(self, item: dict, commit: str, salt: str, now: float) -> None:
        with self.lock:
            self.offers = {key: offer for key, offer in self.offers.items() if now - offer["created"] < OFFER_SECONDS}
            if item["sign"] not in self.offers and len(self.offers) >= OFFERS_LIMIT:
                raise ToolError(FULL)
            self.offers[item["sign"]] = {"item": item, "created": now, "commit": commit, "salt": salt}

    def offered(self, code: object, now: float) -> dict | None:
        """Returns:
            The one live offer whose commitment the typed code opens,
            compared in constant time with every offer; None for none, and
            for two.
        """
        typed = hostkey.typed_code(code)
        if typed is None:
            return None
        with self.lock:
            live = [offer for offer in self.offers.values() if now - offer["created"] < OFFER_SECONDS]
        found = [offer["item"] for offer in live if hmac.compare_digest(hostkey.code_commitment(typed, offer["item"]["sign"], offer["salt"]), offer["commit"])]
        return dict(found[0]) if len(found) == 1 else None

    def fresh(self, nonce: str, now: float, offered: bool) -> str | None:
        """Args:
            offered: True for the request of an offer, False for one of the
                paired host client.

        Returns:
            Why the nonce is not taken, or None.
        """
        with self.lock:
            return first_time(self.offer_seen, nonce, now, OFFER_SEEN_LIMIT, hostkey.WINDOW) if offered else first_time(self.seen, nonce, now, SEEN_LIMIT, hostkey.WINDOW)


class HostPairing:
    def host_file(self) -> Path:
        return self.humans.file.with_name(HOST_FILE)

    def pair_after(self) -> int:
        return self.audit.last_seq(PAIR_AUDIT)

    def anchored(self, item: dict, after: int) -> dict:
        """Returns:
            item with after, the audit seq of the newest PAIR_AUDIT row
            before this pairing: the passkey signs it, so the proof of a
            pairing fits that one slot only.
        """
        return {**item, "after": after}

    def paired_host(self) -> dict | None:
        """Returns:
            The pair_item() a pinned key signed, as stored; None for none,
            for a file whose item is malformed or whose proof no longer
            verifies, and for one signed before the newest pairing: its
            after must name the PAIR_AUDIT row before the newest one, so an
            older pairing file written back pairs nothing.
        """
        desk = self.host_desk
        with desk.lock:
            current = desk.current
        if current is None:
            raw = read_json(self.host_file())
            item = raw.get("item") if isinstance(raw, dict) else None
            base = {key: value for key, value in item.items() if key != "after"} if isinstance(item, dict) else None
            current = {}
            newest = self.pair_after()
            anchored = isinstance(item, dict) and type(item.get("after")) is int and newest > 0 and item["after"] == self.audit.last_seq(PAIR_AUDIT, newest)
            if anchored and not hostkey.pair_problem(base) and isinstance(raw.get("proof"), dict):
                try:
                    self.still_signed(raw["proof"], item)
                    current = base
                except (ToolError, KeyError, TypeError, ValueError, AttributeError):
                    current = {}
            with desk.lock:
                desk.current = current
        return dict(current) or None

    def host_view(self) -> dict:
        """Returns:
            {paired, fingerprint, seal, after}: the paired host client's
            fingerprint and public sealing key, which the page seals each
            secret to; no offer is named, the operator types the code the
            host client prints. after is the pairing slot (pair_after())
            the page shows and the next pairing signs.
        """
        item = self.paired_host()
        return {"paired": item is not None, "fingerprint": item["fingerprint"] if item else "", "seal": item["seal"] if item else "", "after": self.pair_after()}

    def sealed_secret(self, sealed: object, digest: str | None = None) -> dict:
        """Args:
            digest: the hostkey.sealed_digest() the passkey signs for this
                secret; None when no item names one.

        Returns:
            sealed, once a host client is paired and sealed has the shape of
            a secret the page sealed to it, in the envelope version its
            paired sealing key takes (hostkey.seal_version()), and matches
            digest; the hub cannot open it.
        """
        item = self.paired_host()
        if item is None:
            raise ToolError(UNPAIRED)
        problem = hostkey.sealed_problem(sealed)
        if problem:
            raise ToolError(f"sealed: {problem}")
        if sealed["v"] != hostkey.seal_version(item["seal"]):
            raise ToolError(f"sealed: the paired host client takes v{hostkey.seal_version(item['seal'])} seals only")
        if digest is not None and digest != hostkey.sealed_digest(sealed):
            raise ToolError("sealed: the digest is not the one of the sealed secret")
        return hostkey.sealed_fields(sealed)

    def host_refusal(self, method: str, path: str, headers: dict, body: bytes, sign: str | None = None) -> str | None:
        """Args:
            headers: hostkey.HEADERS by name, each the list of values the
                request carried.
            sign: the key to check against, the paired one when None.

        Returns:
            Why the request is not one the host client signed within WINDOW
            seconds, not before_start(), and sends for the first time, or
            None.
        """
        item = {"sign": sign} if sign else self.paired_host()
        if item is None:
            return UNPAIRED
        now = time.time()
        problem, nonce = hostkey.request_problem(headers, method, path, body, item["sign"], now)
        if problem:
            return problem
        if before_start(int(headers[hostkey.TIME_HEADER][0]), self.host_desk.started):
            return BEFORE_START
        return self.host_desk.fresh(nonce, now, bool(sign))

    def offer_host(self, method: str, path: str, headers: dict, body: bytes) -> dict:
        """Args:
            body: {"sign", "seal", "salt", "commit"}, the request signed by
                sign itself; commit is hostkey.code_commitment() of the
                code the host client printed, never the code.

        Returns:
            {paired, fingerprint}, paired whether the hub holds this very
            pairing already: the key pair waits OFFER_SECONDS for the
            operator to type its code and sign with the passkey, a paired
            one too, since each browser pins the key it paired itself; an
            offer changes nothing that is paired. A v1 offer of the signing
            key paired with a post-quantum one is refused (V1_AFTER_V2).
        """
        payload = decode(body)
        expect(payload, ("sign", "seal", "salt", "commit"))
        if not isinstance(payload["sign"], str) or not isinstance(payload["seal"], str):
            raise ToolError("sign and seal must be base64url SPKI DER")
        if not isinstance(payload["salt"], str) or not hostkey.REQUEST_NONCE.fullmatch(payload["salt"]) or not isinstance(payload["commit"], str) or not hostkey.COMMIT.fullmatch(payload["commit"]):
            raise ToolError("salt must be 22 base64url characters and commit the sha256 of the pairing code in hex")
        item = hostkey.pair_item(payload["sign"], payload["seal"])
        problem = hostkey.pair_problem(item)
        if problem:
            raise ToolError(f"host key: {problem}")
        refusal = self.host_refusal(method, path, headers, body, item["sign"])
        if refusal:
            raise Unsigned(f"forbidden: {refusal}")
        paired = self.paired_host()
        if paired and paired["sign"] == item["sign"] and hostkey.seal_version(item["seal"]) < hostkey.seal_version(paired["seal"]):
            raise ToolError(f"host key: {hostkey.V1_AFTER_V2}")
        self.host_desk.offer(item, payload["commit"], payload["salt"], time.time())
        return {"paired": paired == item, "fingerprint": item["fingerprint"]}

    def offered_item(self, payload: dict) -> dict:
        item = self.host_desk.offered(payload["code"], time.time())
        if item is None:
            raise ToolError(NO_OFFER)
        return item

    def sign_pairing(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("code",))
        signed = self.anchored(self.offered_item(payload), self.pair_after())
        return {**self.challenge_for([signed]), "item": signed}

    def confirm_pairing(self, body: bytes) -> dict:
        """Args:
            body: {"code", "proof"}: code is the pairing code the host
                client prints, typed by the operator; the proof covers
                anchored() pair_item() of the offer with exactly that code.

        Returns:
            host_view() of the new pairing; it replaces any older one and
            lands in the stream and the audit log, whose PAIR_AUDIT row
            retires every earlier pairing proof.
        """
        payload = decode(body)
        expect(payload, ("code", "proof"))
        item = self.offered_item(payload)
        with self.host_desk.lock:
            signed = self.anchored(item, self.pair_after())
            proof = self.operator_proven(payload["proof"], signed)
            write_atomic(self.host_file(), json.dumps({"item": signed, "proof": proof}).encode("utf-8"))
            self.audit.append(PAIR_AUDIT, "operator", f"host:{item['fingerprint']}", {"fingerprint": item["fingerprint"], "after": signed["after"]})
            self.host_desk.current = dict(item)
            self.host_desk.offers.pop(item["sign"], None)
        self.log.add({"kind": "approval", "title": "Host client paired", "text": f"fingerprint {item['fingerprint']}", "ref": {"host": item["fingerprint"]}})
        return self.host_view()
