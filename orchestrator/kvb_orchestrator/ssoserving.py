from __future__ import annotations

import json
import secrets
import time
from http import HTTPStatus

from . import oidc, sso
from .errors import ToolError
from .exchange import PLAIN_CSP


class SsoServing:
    def see_other(self, location: str, cookie: str) -> None:
        self.send_response(HTTPStatus.FOUND)
        for name, value in {"Location": location, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Length": "0", **({"Set-Cookie": cookie} if cookie else {})}.items():
            self.send_header(name, value)
        self.end_headers()

    def sso_login(self, host: str) -> None:
        """Args:
            host: the Host the browser named; the login starts on
                localhost:<port> only, where the callback lands, so the
                flow cookie goes along.
        """
        local = f"localhost:{self.server.hub.public_port}"
        if host != local:
            self.see_other(f"http://{local}{sso.LOGIN_ROUTE}", "")
            return
        try:
            authorize, binding = self.server.hub.sso_start(self.cookie(sso.SESSION_COOKIE), time.time())
        except oidc.Refused as refusal:
            self.sso_page(HTTPStatus.SERVICE_UNAVAILABLE, "Sign-in not possible", str(refusal), "", "")
            return
        self.see_other(authorize, sso.flow_cookie(binding))

    def sso_callback(self) -> None:
        hub = self.server.hub
        try:
            token, cookie, record = hub.sso_finish(self.query(), self.cookie(sso.FLOW_COOKIE), time.time())
        except (oidc.Refused, ToolError) as refusal:
            self.sso_page(HTTPStatus.FORBIDDEN, "Not signed in", str(refusal), sso.LOGIN_ROUTE, "")
            return
        nonce = secrets.token_urlsafe(18)
        headers = {"Content-Security-Policy": sso.SIGNED_IN_CSP.format(nonce), "X-Frame-Options": "DENY", **({"Set-Cookie": sso.session_cookie(cookie, sso.ABSOLUTE_SECONDS)} if cookie else {})}
        self.send(HTTPStatus.OK, "text/html; charset=utf-8", sso.signed_in_page(record["name"], token, nonce), headers)

    def sso_logout(self, _body: bytes) -> None:
        hub = self.server.hub
        payload = hub.sso_logout(hub.sso_session(self.token(), self.cookie(sso.SESSION_COOKIE), time.time()))
        self.send(HTTPStatus.OK, "application/json", json.dumps(payload).encode(), {"Content-Security-Policy": PLAIN_CSP, "Set-Cookie": sso.session_cookie("", 0)})

    def sso_status(self) -> None:
        hub = self.server.hub
        self.answer(lambda: hub.sso_view(hub.sso_session(self.token(), self.cookie(sso.SESSION_COOKIE), time.time())), HTTPStatus.OK)
