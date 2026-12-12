from __future__ import annotations

import threading
from collections.abc import Callable
from http import HTTPStatus

from . import principalcalls
from .exchange import Exchange, HubServer
from .handler import BODY_LIMIT
from .hub import Hub


class PrincipalDoor(Exchange):
    def do_POST(self) -> None:
        if principalcalls.ROUTE.fullmatch(self.requestline.split()[1]) is None:
            self.refuse()
            return
        length = self.body_length(BODY_LIMIT)
        if length is None:
            return
        receive = principalcalls.receiver(self)
        if receive is not None:
            self.mutating = True
            try:
                receive(self.rfile.read(length))
            finally:
                self.server.hub.live_state.invalidate()

    def refuse(self) -> None:
        self.send_text(HTTPStatus.NOT_FOUND, "not found")

    def __getattr__(self, name: str) -> Callable[[], None]:
        """Returns:
            The 404 answer for every request method but POST.
        """
        if name.startswith("do_"):
            return self.refuse
        raise AttributeError(name)


def opened(bind: str, port: int, hub: Hub) -> HubServer:
    """Args:
        bind: the address the door listens on.
        port: the port it listens on; 0 takes a free one.
        hub: the hub whose principal routes it answers.

    Returns:
        The door, serving in a daemon thread: POST to a raw target under
        /principal/ that the principal routes name reaches their shared
        receiver, every other method and target gets 404.
    """
    door = HubServer((bind, port), PrincipalDoor)
    door.hub = hub
    threading.Thread(target=door.serve_forever, daemon=True).start()
    return door
