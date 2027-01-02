from __future__ import annotations

import hashlib
import json
import re
import select
import socket
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import NAME, slowlog, timing
from .errors import (
    Conflict,
    EngineError,
    Held,
    Missing,
    Oversized,
    ToolError,
    Unavailable,
    Unsigned,
)
from .fields import single
from .hub import Hub

GUARD = "X-Kvb-Orchestrator"
MATCH_ROUTE = "/api/match"
MATCH_DIFF_ROUTE = "/api/match/diff"
MATCH_VISIBLE_ROUTE = "/api/match/visible"
MATCH_READS = (MATCH_ROUTE, MATCH_DIFF_ROUTE, MATCH_VISIBLE_ROUTE)
WATCHED_HEADER = "X-Kvb-Watched"
PLAIN_CSP = "default-src 'none'; frame-ancestors 'none'"
LENGTH = re.compile(r"[0-9]{1,9}")
QUERY_FIELDS = 32
TAG_LENGTH = 32
REFUSED_AS = {Oversized: HTTPStatus.REQUEST_ENTITY_TOO_LARGE, Unsigned: HTTPStatus.FORBIDDEN}


class HubServer(ThreadingHTTPServer):
    daemon_threads = True
    hub: Hub


class Exchange(BaseHTTPRequestHandler):
    server: HubServer
    server_version = NAME
    sys_version = ""
    timeout = 60
    mutating = False
    phases: timing.Phases | None = None

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        """Exception: logs the method and the path only, so a query such as
        the OAuth callback's code never reaches a log line.

        Args:
            code: the status the hub answered.
            size: the body size.
        """
        method, _, target = self.requestline.partition(" ")
        path = urlsplit(target.split(" ")[0]).path
        self.log_message('"%s %s" %s %s', method, path, int(code) if isinstance(code, HTTPStatus) else code, size)
        if self.phases is not None:
            slowlog.record(self.server.hub.own_state, method, path, int(code), self.phases)

    def parse_request(self) -> bool:
        self.phases = timing.begin()
        return super().parse_request()

    def end_headers(self) -> None:
        if self.phases is not None:
            self.send_header(timing.HEADER, self.phases.header())
        super().end_headers()

    def dropped(self) -> None:
        if self.mutating:
            self.mutating = False
            self.server.hub.live_state.invalidate()

    def send(self, status: HTTPStatus, content_type: str, body: bytes, headers: dict[str, str]) -> None:
        self.dropped()
        self.send_response(status)
        common = {
            "Content-Type": content_type,
            "Content-Length": str(len(body)),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        }
        for name, value in {**common, **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def send_text(self, status: HTTPStatus, message: str) -> None:
        self.send(status, "text/plain; charset=utf-8", f"{message}\n".encode(), {"Content-Security-Policy": PLAIN_CSP})

    def send_json(self, status: HTTPStatus, payload: dict) -> None:
        self.send_body(status, json.dumps(payload).encode())

    def send_body(self, status: HTTPStatus, body: bytes) -> None:
        self.send(status, "application/json", body, {"Content-Security-Policy": PLAIN_CSP})

    def send_tagged(self, payload: dict) -> None:
        """Args:
            payload: the answer; its digest is the ETag, and a request whose
                If-None-Match names it gets 304 without a body.
        """
        body = json.dumps(payload).encode()
        tag = f'"{hashlib.sha256(body).hexdigest()[:TAG_LENGTH]}"'
        if self.headers.get_all("If-None-Match") == [tag]:
            self.send_response(HTTPStatus.NOT_MODIFIED)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        self.send(HTTPStatus.OK, "application/json", body, {"Content-Security-Policy": PLAIN_CSP, "ETag": tag})

    def not_allowed(self) -> None:
        self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
        self.send_header("Allow", "POST")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def answer(self, produce: Callable[[], dict], status: HTTPStatus) -> None:
        self.attempt(produce, lambda payload: self.send_json(status, payload))

    def attempt(self, produce: Callable[[], object], deliver: Callable[[object], None]) -> None:
        try:
            result = produce()
        except ToolError as error:
            self.send_text(HTTPStatus.BAD_REQUEST, str(error))
        except Missing:
            self.send_text(HTTPStatus.NOT_FOUND, "not found")
        except (Oversized, Unsigned) as error:
            self.send_text(REFUSED_AS[type(error)], str(error))
        except Conflict as error:
            self.send_json(HTTPStatus.CONFLICT, error.payload)
        except Unavailable as error:
            self.send_text(HTTPStatus.SERVICE_UNAVAILABLE, str(error))
        except Held as error:
            self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"reason": error.reason})
        except EngineError as error:
            self.send_text(HTTPStatus.BAD_GATEWAY, str(error))
        except OSError as error:
            self.send_text(HTTPStatus.INTERNAL_SERVER_ERROR, f"storage failed: {error.strerror}")
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; an unforeseen handler error answers a typed 500 instead of a dropped connection
            self.log_error("%s failed: %s", urlsplit(self.path).path, type(error).__name__)
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal", "type": type(error).__name__})
        else:
            deliver(result)

    def query(self) -> dict[str, list[str]]:
        try:
            return parse_qs(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=QUERY_FIELDS)
        except ValueError as error:
            raise ToolError(str(error)) from error

    def host(self) -> str | None:
        hosts = self.headers.get_all("Host")
        if hosts is None or len(hosts) != 1 or hosts[0] not in self.server.hub.hosts():
            return None
        return hosts[0]

    def guarded(self, host: str) -> bool:
        return self.headers.get_all(GUARD) == ["1"] and self.headers.get_all("Origin") == [f"http://{host}"]

    def local(self, host: str) -> bool:
        origins = self.headers.get_all("Origin")
        return self.headers.get_all(GUARD) == ["1"] and (origins is None or origins == [f"http://{host}"])

    def client(self) -> bool:
        return self.headers.get_all(GUARD) == ["1"] and self.headers.get_all("Origin") is None

    def match_read(self, path: str) -> None:
        """Args:
            path: one of MATCH_READS: the deck, a card's diff text, or whether
                the operator can see a card.
        """
        hub = self.server.hub
        if path == MATCH_ROUTE:
            self.attempt(lambda: hub.match_served(not self.client() and self.headers.get(WATCHED_HEADER) == "1"), self.send_tagged)
        elif path == MATCH_DIFF_ROUTE:
            self.answer(lambda: hub.match_diff(single(self.query(), "id") or ""), HTTPStatus.OK)
        else:
            self.answer(lambda: hub.match_visible({"id": single(self.query(), "id") or ""}), HTTPStatus.OK)

    def connected(self) -> bool:
        """Returns:
            Whether the client still holds this request's connection: once its
            body is read, a socket that turns readable with nothing to read
            was closed by the client.
        """
        try:
            readable, _, _ = select.select([self.connection], [], [], 0)
            return not readable or self.connection.recv(1, socket.MSG_PEEK) != b""
        except OSError:
            return False

    def body_length(self, limit: int) -> int | None:
        length = self.headers.get("Content-Length")
        if length is None or not LENGTH.fullmatch(length):
            self.send_text(HTTPStatus.LENGTH_REQUIRED, "Content-Length required")
            return None
        if int(length) > limit:
            self.send_text(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "body too large")
            return None
        return int(length)
