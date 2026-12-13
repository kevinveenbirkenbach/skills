from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ToolError
from .fields import decode, expect
from .records import read_json, write_atomic

SIGNING_ROUTE = "/api/signing"
SIGNING_SIGN = "/api/signing/sign"
SWITCH_ACTIONS = {SIGNING_SIGN: "sign_signing", SIGNING_ROUTE: "change_signing"}
SIGNING_FILE = "signing.json"
SIGNING_KIND = "passkey-signing"
ON, OFF = "on", "off"
SWITCHABLE_KINDS = ("speech-threshold", "popups", "gravatar")
ON_KIND = "passkey.on"
UNSIGNED = {"unsigned": "passkey signing is off"}
OFF_WARNING = "Passkey signing is off: speech threshold, popups and the Gravatar e-mail change without the passkey. Credentials, grants, sessions and every grant an executor checks still need it."
HELD_WARNING = "Passkey signing is off, but takes no effect until SSO binds browsers to a mapped principal: until then every change still needs the passkey."


def switch_item(after: int) -> dict:
    """Args:
        after: the audit seq of the newest ON_KIND row, 0 for none: an off
            proof holds only until the next switch on, so an old proof
            written back to the file never turns signing off again.

    Returns:
        The item the operator's passkey signs to switch passkey signing off;
        switching it on signs nothing.
    """
    return {"kind": SIGNING_KIND, "passkey": OFF, "after": after}


@dataclass
class SigningState:
    """Args:
        lock: guards current.
        current: the switch as loaded once: {"passkey", "since"}, None
            before the first read.
    """

    lock: threading.Lock = field(default_factory=threading.Lock)
    current: dict | None = None


class PasskeySwitch:
    def signing_file(self) -> Path:
        return self.humans.file.with_name(SIGNING_FILE)

    def signing_after(self) -> int:
        return self.audit.last_seq(ON_KIND)

    def signing_state(self) -> dict:
        """Returns:
            {"passkey": "on" | "off", "since"}: off only while the stored
            file carries a proof a pinned key signed over switch_item() of
            the newest switch on; a file edited by hand, one whose proof no
            longer verifies and one signed before the last switch on read as
            on, so the switch fails closed.
        """
        with self.switch.lock:
            if self.switch.current is None:
                raw = read_json(self.signing_file())
                stored = raw if isinstance(raw, dict) else {}
                self.switch.current = {"passkey": ON, "since": None}
                if stored.get("passkey") == OFF and isinstance(stored.get("proof"), dict):
                    try:
                        self.still_signed(stored["proof"], switch_item(self.signing_after()))
                        self.switch.current = {"passkey": OFF, "since": stored.get("since")}
                    except (ToolError, KeyError, TypeError, ValueError, AttributeError):
                        pass
            return dict(self.switch.current)

    def signing_effective(self) -> str:
        """Returns:
            OFF only while the switch is off and SSO binds browsers
            (sso_enforced()), since without a session any local process
            would act unsigned; ON otherwise.
        """
        return OFF if self.signing_state()["passkey"] == OFF and self.sso_enforced() else ON

    def passkey_required(self, item: dict) -> bool:
        """Returns:
            False only while passkey signing is effectively off
            (signing_effective()) and item is of a SWITCHABLE_KINDS kind;
            every other item, the switch itself, each credential, grant and
            session binding included, needs the passkey whatever the switch
            says.
        """
        return item.get("kind") not in SWITCHABLE_KINDS or self.signing_effective() == ON

    def signing_view(self) -> dict:
        state = self.signing_state()
        effective = self.signing_effective()
        warning = "" if state["passkey"] == ON else OFF_WARNING if effective == OFF else HELD_WARNING
        return {**state, "effective": effective, "switchable": list(SWITCHABLE_KINDS), "warning": warning, "after": self.signing_after()}

    def sign_signing(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("passkey",))
        if payload["passkey"] != OFF or self.signing_state()["passkey"] == OFF:
            raise ToolError("only switching passkey signing off while it is on is signed")
        item = switch_item(self.signing_after())
        return {**self.challenge_for([item]), "item": item}

    def change_signing(self, body: bytes) -> dict:
        """Args:
            body: {"passkey": "off", "proof"} with the proof over
                switch_item() of the newest switch on, or {"passkey": "on"},
                which needs none and ends every earlier off proof.

        Returns:
            signing_view() after the change; both directions land in the
            stream and the audit log.
        """
        payload = decode(body)
        wanted = payload.get("passkey")
        if wanted not in (ON, OFF):
            raise ToolError("passkey must be on or off")
        expect(payload, ("passkey", "proof") if wanted == OFF else ("passkey",))
        now = time.time()
        if wanted == OFF:
            proof = self.operator_proven(payload["proof"], switch_item(self.signing_after()))
            stored = {"passkey": OFF, "proof": proof, "since": now}
            title = "Passkey signing switched off"
        else:
            self.audit.append(ON_KIND, "operator", "signing:on", {"passkey": ON})
            stored = {"passkey": ON, "since": now}
            title = "Passkey signing switched on"
        with self.switch.lock:
            write_atomic(self.signing_file(), json.dumps(stored).encode("utf-8"))
            self.switch.current = {"passkey": wanted, "since": now}
        self.log.add({"kind": "approval", "title": title, "text": OFF_WARNING if wanted == OFF else "", "ref": {"signing": wanted}})
        return self.signing_view()
