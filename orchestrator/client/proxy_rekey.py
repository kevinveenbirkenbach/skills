from __future__ import annotations

NAME_HELD = -32005


class Rekeying:
    def again(self, stale: object, body: bytes, answer: bytes) -> bytes:
        """Args:
            stale: the key the hub refused as unknown.
            body: the tools/call it signed.
            answer: the hub's refusal.

        Returns:
            The hub's answer to body signed once more by the new key rekey()
            made, which the hub holds until the operator signs the binding the
            proxy asked for again (requirement 385: the call waits for it);
            answer itself when the session never asked for a name, since an
            unbound key is refused at once.
        """
        self.rekey(stale)
        return self.post(body)[3] if self.asked else answer

    def name_held(self, key: object, line: bytes, answer: bytes, bind: bool) -> bytes:
        """Args:
            key: the key the hub refused with NAME_HELD: the name it held or
                asked for went to, or stayed with, another session the
                operator signed (409).
            line: the message it signed.
            answer: the hub's refusal, which tells the session so.
            bind: whether line is the session's own BIND_TOOL call.

        Returns:
            answer, once the proxy forgot the name, so it never asks for one
            by itself and two live sessions never take a name in turns; the
            session's own BIND_TOOL call alone starts over with a new key and
            is sent once more, a binding the operator signs on its own.
        """
        self.asked = ""
        if not bind:
            return answer
        self.rekey(key)
        return self.post(line)[3]
