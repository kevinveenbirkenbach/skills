from __future__ import annotations

import collections
import datetime
import time

from . import agentkeys
from .choosing import decision_status
from .council import HUMAN, read_claims
from .council import agent as radio_name
from .denying import requester_of
from .errors import ToolError
from .presence import read_snapshot
from .skill_scripts import RADIO
from .takingback import TOOL, asked_by

CALLER_KIND = "caller"
CALLER_SECONDS = 86400
ALONE = "a binding that replaces a bound session key, or whose name another waiting session asks for too, is signed on its own: sign it apart from the others"
REBOUND = ("; it replaces session key {0}, which is never taken again; open cards of {1} to follow up, a review withdrawn only through the hub "
           "since its withdraw token left with that key: {2}")
OWN = f", yours to take back with {TOOL}"


def alike(name: object) -> str:
    return radio_name(name).casefold()


def shown(key: str) -> str:
    """Returns:
        The grouped 128-bit fingerprint of a session key the desk holds, what
        the binding card and every audit row name; never the key itself.
    """
    return agentkeys.fingerprint(agentkeys.raw_key(key) or b"")


def replacing(key: str) -> dict:
    """Args:
        key: the bound session key a rebind retires, "" for a plain binding.

    Returns:
        {"replaces": its fingerprint}, {} for a plain binding, whose item, row
        and answer so stay as they were before rebinds (409).
    """
    return {"replaces": shown(key)} if key else {}


def asked_row(ask: dict) -> dict:
    """Args:
        ask: a pending ask as CallerDesk.listed() lists it.

    Returns:
        What its Bind card shows and the page sends back to sign it: the
        agent name, the key's fingerprint and replacing() the key it replaces.
    """
    return {"agent": ask["asked"], "fingerprint": shown(ask["key"]), **replacing(ask["replaces"])}


def caller_item(key: str, name: str, replaced: str) -> dict:
    """Returns:
        The item the operator's passkey signs to bind one session key to one
        agent name: the name, the key's 128-bit fingerprint and, for a rebind,
        the fingerprint of the bound key it retires, all of which the binding
        card shows, so the page rebuilds the item it signs; a proof over a
        plain binding never confirms a rebind, nor the other way round.
    """
    return {"kind": CALLER_KIND, "agent": name, "fingerprint": shown(key), **replacing(replaced)}


def signed_asks(rows: list, asks: list[dict]) -> list[tuple[str, str, str]] | None:
    """Args:
        rows: the bindings a page sent, each as asked_row() showed it.
        asks: the pending asks, as CallerDesk.listed() lists them.

    Returns:
        (key, name, replaced key) of the ask each row shows exactly; None once
        a row shows no ask as it stands now.
    """
    shown_asks = [(asked_row(ask), ask) for ask in asks]
    found = [next((ask for seen, ask in shown_asks if seen == row), None) for row in rows]
    return None if None in found else [(ask["key"], ask["asked"], ask["replaces"]) for ask in found]


def contested(asks: list[dict]) -> set[str]:
    """Args:
        asks: the pending asks, as CallerDesk.listed() lists them.

    Returns:
        The alike() names two or more plain asks share, so the operator
        picks one of them by key and ask age (409).
    """
    counts = collections.Counter(alike(ask["asked"]) for ask in asks if not ask["replaces"])
    return {name for name, count in counts.items() if count > 1}


def batch_alone(wanted: list[tuple[str, str, str]], asks: list[dict]) -> bool:
    """Returns:
        Whether wanted holds more than one binding and one of them signs
        alone: a rebind, or a plain ask whose name is contested().
    """
    shared = contested(asks)
    return len(wanted) > 1 and any(replaced or alike(name) in shared for _, name, replaced in wanted)


def proven_alone(wanted: list[tuple[str, str, str]], proof: object) -> None:
    """Args:
        wanted: the (key, name, replaced) triples a confirmation binds.
        proof: the passkey proof it carries; its signature is checked apart.

    Returns:
        Nothing; ToolError ALONE when a rebind is among wanted and proof's
        payload lists any other item, so a rebind never rides along a batch
        at confirmation either (409).
    """
    payload = proof.get("payload") if isinstance(proof, dict) else None
    items = payload.get("items") if isinstance(payload, dict) else None
    if any(replaced for _, _, replaced in wanted) and not (isinstance(items, list) and len(items) == 1):
        raise ToolError(ALONE)


def bound_line(row: dict) -> str:
    """Returns:
        A signed binding as the hub's log names it: the agent name, the key's
        fingerprint and, for a rebind, the fingerprint of the key it retired.
    """
    return f"{row['agent']} {row['fingerprint']}" + (f" replaces {row['replaces']}" if "replaces" in row else "")


class Rebinding:
    def caller_conflict(self, name: str, holder: str, asker: str) -> None:
        if self.caller_desk.alarm(name, holder, asker):
            self.log.add({"kind": "approval", "title": f"Security: a second session asked for the name {name}",
                          "text": f"{name} is bound to session key {holder}; session key {asker} asked for the same name, and its Bind card replaces {holder} once you sign it. "
                                  f"If you started no second {name}, unbind both in the hub.",
                          "ref": {"agent": name, "holder": holder, "asker": asker}})

    def callers_view(self) -> dict:
        """Returns:
            {pending, bound}: per session key its agent name, fingerprint and
            times, per pending rebind replaces, the fingerprint of the key
            its signature retires (asked_row()), and per plain ask whose name
            another plain ask shares contested, the epoch it asked, so the
            operator picks one and the others sign without them; never a key.
        """
        now = time.time()
        asks = self.caller_desk.listed(now, False)
        shared = contested(asks)
        pending = [{**asked_row(row), "asked": row["asked_at"], "issued": row["issued"], **({"contested": row["asked_at"]} if not row["replaces"] and alike(row["asked"]) in shared else {})}
                   for row in asks]
        bound = [{"agent": row["agent"], "fingerprint": shown(row["key"]), "since": row["since"], "until": row["issued"] + CALLER_SECONDS} for row in self.caller_desk.listed(now, True)]
        return {"pending": pending, "bound": bound}

    def bound_sessions(self, now: float) -> dict[str, str]:
        """Returns:
            Per session id the agent name the operator bound: of each running
            session whose live name, as the host reports it, is alike() a
            bound one and that no second running session goes by. A claim
            keeps the name its session had when it claimed, while
            operator_message answers under the bound name alone.
        """
        bound = {alike(row["agent"]): radio_name(row["agent"]) for row in self.caller_desk.listed(now, True)}
        live = [(session, alike(record.get("name"))) for session, record in read_snapshot(self.agent_sessions, now).items() if record.get("running") is True]
        held = collections.Counter(name for _, name in live)
        return {session: bound[name] for session, name in live if name in bound and held[name] == 1}

    def rebound(self, row: dict) -> str:
        """Args:
            row: a binding the operator signed: agent, fingerprint, and
                replaces for a rebind.

        Returns:
            What its bound: call adds: "" for a plain binding, whose call so
            stays as it was; for a rebind the key it replaced and the id and
            title of every open review and decision card recorded under a
            name alike() its own, so the new session follows them up (409),
            with OWN after each decision it may take back itself.
        """
        if "replaces" not in row:
            return ""
        name, now = alike(row["agent"]), time.time()
        cards = [f"review {review['id']} ({review['title']})" for review in self.reviews.pending() if alike(review.get("agent", "")) == name]
        cards += [f"decision {decision['id']} ({decision['question']}){OWN if asked_by(decision, row['agent']) else ''}" for decision in self.decisions.waiting(now) if alike(decision["agent"]) == name and decision_status(decision, now) == "pending"]
        listed = ", ".join(" ".join(card.split()) for card in cards)
        return REBOUND.format(row["replaces"], row["agent"], listed if cards else "none")

    def tell_bound(self, bound: list[dict]) -> list[str]:
        """Args:
            bound: {agent, fingerprint} per session key the operator signed,
                and replaces per rebind.

        Returns:
            The radio addresses that got one call per binding saying the key
            acts under its agent name until its expiry, a rebind's also what
            rebound() adds: the claims' address of that agent, else the bound
            name itself; a failed call is left out.
        """
        claims = read_claims(self.council)
        issued = {shown(row["key"]): row["issued"] for row in self.caller_desk.listed(time.time(), True)}
        told = []
        for row in bound:
            if row["fingerprint"] not in issued:
                continue
            address = requester_of(claims, row["agent"])[1] or row["agent"]
            until = datetime.datetime.fromtimestamp(issued[row["fingerprint"]] + CALLER_SECONDS, datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")
            text = f"bound: session key {row['fingerprint']} acts as {row['agent']} until {until}; hub tools answer now{self.rebound(row)}"
            if self.scripts.run(RADIO, ["send", "call", "--to", address, "--session", HUMAN, text])["code"] == 0:
                told.append(address)
        return told
