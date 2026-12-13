from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

from .issuer import LIMIT, OPENER, SLOW_DOWN, Ended, Issuer, Refused, Send
from .keys import sealed

SKEW = 30
HUB_SECONDS = 15.0
ROUTE = "/api/agent-login"
GUARD = {"X-Kvb-Orchestrator": "1"}
Tell = Callable[[str, dict, str], dict]


def hub_teller(base: str) -> Tell:
    """Args:
        base: the hub's URL, https or a loopback http URL, since the bearer
            the enrolled report carries must stay off the open network.

    Returns:
        A tell for AgentCredential: POSTs the payload to ROUTE/<verb> as a
        host client does (GUARD, no Origin), with "Authorization: Bearer"
        when a bearer is given, and returns the hub's JSON object.
    """
    if not sealed(base):
        raise Refused("the hub URL must be https or name 127.0.0.1, localhost or ::1")

    def tell(verb: str, payload: dict, bearer: str) -> dict:
        headers = {"Content-Type": "application/json", **GUARD, **({"Authorization": f"Bearer {bearer}"} if bearer else {})}
        request = urllib.request.Request(f"{base}{ROUTE}/{verb}", data=json.dumps(payload).encode(), headers=headers, method="POST")
        try:
            with OPENER.open(request, timeout=HUB_SECONDS) as response:
                data = json.loads(response.read(LIMIT))
        except urllib.error.HTTPError as error:
            with error:
                reason = error.read(300).decode("utf-8", "replace").strip()
            raise Refused(f"the hub refused {verb}: HTTP {error.code} {reason}") from None
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise Refused(f"the hub could not be asked to {verb}: {type(error).__name__}") from None
        if not isinstance(data, dict):
            raise Refused(f"the hub's {verb} answer is no object")
        return data

    return tell


def started(answer: dict) -> tuple[str, str, str, dict[str, str]]:
    """Returns:
        (issuer, client_id, scope, audiences) of the hub's start answer.
    """
    scope, audiences = answer.get("scope"), answer.get("audiences")
    if not isinstance(scope, str) or not scope or not isinstance(audiences, dict) or not all(isinstance(key, str) and isinstance(value, str) and value for key, value in audiences.items()):
        raise Refused("the hub's start answer names no scope or audiences")
    return answer.get("issuer"), answer.get("client_id"), scope, dict(audiences)


@dataclass
class AgentCredential:
    """Args:
        name: the agent's name; the issuer's service user is agent-<name>.
        tell: (verb, payload, bearer) to the hub's answer; hub_teller()
            outside tests.
        send: the issuer HTTP exchange; issuer.http_send outside tests.
        clock: the time in epoch seconds.
        sleep: waits the given seconds.
        issuer: the Issuer of the hub's start answer, set by enrol().
        audiences: service name to audience, from the hub's start answer.
        held: access, refresh and expires, in this process's memory only,
            never written and never in repr().
        cache: exchanged tokens by audience, as held.
        ended: why the session ended, "" while it lives.
    """

    name: str
    tell: Tell
    send: Send
    clock: Callable[[], float]
    sleep: Callable[[float], None]
    issuer: Issuer | None = field(default=None, repr=False)
    audiences: dict[str, str] = field(default_factory=dict)
    held: dict = field(default_factory=dict, repr=False)
    cache: dict = field(default_factory=dict, repr=False)
    ended: str = ""
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def enrol(self) -> dict:
        """Returns:
            The hub's answer to the enrolled report once the operator
            approved the user code in the account popup and at the issuer:
            asks the hub for the issuer, starts the device authorization,
            announces the user code, polls, keeps the tokens in memory and
            reports with a token for the hub's audience.
        """
        url, client_id, scope, audiences = started(self.tell("start", {"name": self.name}, ""))
        issuer = Issuer(url=url, client_id=client_id, send=self.send, clock=self.clock)
        device = issuer.device_start(scope)
        announced = self.tell("announce", {"name": self.name, "user_code": device["user_code"], "verification_uri": device["verification_uri"],
                                           "verification_uri_complete": device["verification_uri_complete"], "expires_in": device["expires_in"]}, "")
        tokens = self.polled(issuer, device)
        with self.lock:
            self.issuer, self.audiences, self.ended = issuer, audiences, ""
            self.keep(tokens)
        return self.tell("enrolled", {"id": announced.get("id")}, self.bearer("hub"))

    def polled(self, issuer: Issuer, device: dict) -> dict:
        """Returns:
            The tokens once approved: waits the issuer's interval between
            polls, five seconds more after each slow_down; Ended for an
            expired or denied device code.
        """
        interval = device["interval"]
        deadline = self.clock() + device["expires_in"]
        while True:
            self.sleep(interval)
            if self.clock() >= deadline:
                raise Ended("the device code expired before it was approved: enrol again")
            state, tokens = issuer.device_poll(device["device_code"])
            if state == "tokens":
                return tokens
            if state == "slow_down":
                interval += SLOW_DOWN
            elif state == "expired":
                raise Ended("the issuer says the device code expired before it was approved: enrol again")
            elif state == "denied":
                raise Ended("the device code was denied: nothing was issued")

    def keep(self, tokens: dict) -> None:
        self.held = {"access": tokens["access"], "refresh": tokens["refresh"], "expires": tokens["expires"]}
        self.cache = {}

    def forget(self, reason: str) -> None:
        self.held, self.cache = {}, {}
        self.ended = f"the session ended: {reason}; enrol again by device code"

    def alive(self) -> None:
        if self.ended:
            raise Ended(self.ended)
        if not self.held:
            raise Refused("not enrolled: enrol() first")

    def access(self) -> str:
        """Returns:
            The agent's access token, refreshed SKEW seconds before it
            expires; a refresh the issuer refuses or answers without a new
            refresh token forgets every token and raises Ended saying so.
        """
        with self.lock:
            self.alive()
            if self.held["expires"] - SKEW <= self.clock():
                try:
                    tokens = self.issuer.refresh(self.held["refresh"])
                except Ended as ended:
                    self.forget(str(ended))
                    raise Ended(self.ended) from None
                self.keep(tokens)
            return self.held["access"]

    def bearer(self, service: str) -> str:
        """Args:
            service: hub, broker, mcp, litellm or another service the hub's
                agent-login.json names.

        Returns:
            A token whose aud names that service's audience, exchanged
            (RFC 8693) for the current access token and kept until SKEW
            seconds before it expires.
        """
        audience = self.audiences.get(service)
        if not audience:
            raise Refused(f"the hub names no audience for {service}: add audiences.{service} to its agent-login.json")
        with self.lock:
            access = self.access()
            cached = self.cache.get(audience)
            if cached is not None and cached["expires"] - SKEW > self.clock():
                return cached["token"]
            exchanged = self.issuer.exchanged(access, audience)
            self.cache[audience] = exchanged
            return exchanged["token"]

    def gateway_headers(self) -> dict[str, str]:
        """Returns:
            The Authorization header for the model gateway: a token for the
            litellm audience in place of a static virtual key.
        """
        return {"Authorization": f"Bearer {self.bearer('litellm')}"}

    def end(self) -> None:
        """
        Raises:
            Refused: the issuer did not take the revocation (RFC 7009); every
                token here is forgotten all the same.
        """
        with self.lock:
            self.alive()
            refresh, issuer = self.held["refresh"], self.issuer
            self.forget("ended by the agent")
        issuer.revoke(refresh)
