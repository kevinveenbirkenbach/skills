"""A small Nextcloud: a login, one folder and links whose rights it keeps."""

from __future__ import annotations

import base64
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

USER, PASSWORD = "post", "only-for-this-program"
LOGIN = f"Basic {base64.b64encode(f'{USER}:{PASSWORD}'.encode()).decode()}"
READS, CHANGES, ADDS, DELETES = 1, 2, 4, 8
NEEDED = {"GET": READS, "PROPFIND": READS, "DELETE": DELETES, "PUT": ADDS, "MKCOL": 0}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_words):
        return

    def reply(self, status, data):
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        length = self.headers["Content-Length"]
        return self.rfile.read(int(length)) if length else b""

    def handle_method(self):
        state, path, body = self.server, urllib.parse.urlsplit(self.path).path, self.body()
        if path.startswith("/index.php/"):
            return self.sign_in(path)
        if path.startswith("/public.php/dav/files/"):
            token, _, name = path.removeprefix("/public.php/dav/files/").partition("/")
            return self.store(name, body, state.links[token])
        if self.headers["Authorization"] != LOGIN:
            return self.reply(401, b"")
        if self.command == "DELETE" and path == "/ocs/v2.php/core/apppassword":
            state.signed_out = True
            return self.reply(200, b"{}")
        if path.startswith("/ocs/"):
            return self.share(path, dict(urllib.parse.parse_qsl(body.decode())))
        name = path.removeprefix(f"/remote.php/dav/files/{USER}/").partition("/")[2]
        if self.command == "DELETE" and not name:
            return self.clear()
        return self.store(name, body, READS | CHANGES | ADDS | DELETES)

    do_GET = do_PUT = do_POST = do_DELETE = do_PROPFIND = do_MKCOL = handle_method

    def sign_in(self, path):
        if path.endswith("/v2"):
            poll = {"token": "t", "endpoint": f"{self.server.named}/index.php/login/v2/poll"}
            return self.reply(200, json.dumps({"login": f"{self.server.named}/index.php/login/v2/flow", "poll": poll}).encode())
        self.server.asked += 1
        if self.server.asked < 2:
            return self.reply(404, b"")
        return self.reply(200, json.dumps({"loginName": USER, "appPassword": PASSWORD}).encode())

    def share(self, path, fields):
        name = path.rpartition("/")[2]
        token = f"token{len(self.server.links)}" if name == "shares" else f"token{name}"
        rights = int(fields["permissions"])
        self.server.links[token] = rights if name != "shares" or self.server.listens else READS
        self.server.links[token] |= self.server.extra
        data = {"id": token.removeprefix("token"), "token": token, "permissions": self.server.links[token] & ~self.server.extra}
        return self.reply(200, json.dumps({"ocs": {"data": data}}).encode())

    def store(self, name, body, rights):
        needed, name = NEEDED[self.command], urllib.parse.unquote(name)
        if rights & needed != needed:
            return self.reply(403, b"")
        if self.command == "PUT":
            return self.put(name, body, rights)
        if self.command in ("GET", "DELETE") and name not in self.server.files:
            return self.reply(404, b"")
        return getattr(self, f"on_{self.command.lower()}")(name)

    def put(self, name, body, rights):
        files = self.server.files
        files[f"{name} (2)" if name in files and not rights & CHANGES else name] = body
        return self.reply(201, b"")

    def on_mkcol(self, _name):
        self.server.folders += 1
        return self.reply(201 if self.server.folders == 1 else 405, b"")

    def on_propfind(self, _name):
        rows = "".join(f"<d:href>/x/{urllib.parse.quote(one)}</d:href>" for one in ("", *self.server.files))
        return self.reply(207, rows.encode())

    def clear(self):
        self.server.links, self.server.files, self.server.folders = {}, {}, 0
        return self.reply(204, b"")

    def on_get(self, name):
        return self.reply(200, self.server.files[name])

    def on_delete(self, name):
        del self.server.files[name]
        return self.reply(204, b"")


def started() -> ThreadingHTTPServer:
    """Returns:
        A running server; links holds the rights of each token, extra rights
        it gives secretly, listens whether it heeds the rights of a new link,
        signed_out whether the login was given back.
    """
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.named = f"http://127.0.0.1:{server.server_port}"
    server.links, server.files, server.folders, server.asked, server.extra, server.listens, server.signed_out = {}, {}, 0, 0, 0, True, False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
