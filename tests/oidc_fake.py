from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

REALM = "/realms/test"
CLIENT_ID = "kvb-orchestrator"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def number_b64(value: int) -> str:
    return b64(value.to_bytes((value.bit_length() + 7) // 8, "big"))


class Signer:
    """Args:
        kid: the key id the JWKS and the token header name.
    """

    def __init__(self, kid: str) -> None:
        self.kid = kid
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def jwk(self) -> dict:
        numbers = self.key.public_key().public_numbers()
        return {"kty": "RSA", "use": "sig", "alg": "RS256", "kid": self.kid, "n": number_b64(numbers.n), "e": number_b64(numbers.e)}

    def token(self, header: dict, claims: dict) -> str:
        signed = f"{b64(json.dumps(header).encode())}.{b64(json.dumps(claims).encode())}"
        return f"{signed}.{b64(self.key.sign(signed.encode('ascii'), padding.PKCS1v15(), hashes.SHA256()))}"


class FakeIssuer:
    """
    Args:
        claims: claims that replace the issued ones in the next tokens
            (nonce, exp, iss, aud ...), for the negative controls.
        forger: a Signer whose key signs the next tokens under the
            published kid, so the signature does not verify.
        header: header fields that replace the issued ones.
    """

    def __init__(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeHandler)
        self.server.fake = self
        self.issuer = f"http://127.0.0.1:{self.server.server_address[1]}{REALM}"
        self.signers = [Signer("k1")]
        self.subject = "0f3c1d2e-operator"
        self.codes: dict[str, dict] = {}
        self.claims: dict = {}
        self.header: dict = {}
        self.forger: Signer | None = None
        self.pkce_refused = 0
        self.jwks_fetches = 0
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)

    def start(self) -> FakeIssuer:
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(10)

    def rotate(self, kid: str) -> None:
        self.signers.insert(0, Signer(kid))

    def discovery(self) -> dict:
        return {"issuer": self.issuer, "authorization_endpoint": f"{self.issuer}/auth", "token_endpoint": f"{self.issuer}/token", "jwks_uri": f"{self.issuer}/certs",
                "code_challenge_methods_supported": ["S256"], "id_token_signing_alg_values_supported": ["RS256"]}

    def authorize(self, query: dict[str, str]) -> str:
        code = secrets.token_urlsafe(24)
        with self.lock:
            self.codes[code] = {"challenge": query["code_challenge"], "method": query["code_challenge_method"], "nonce": query["nonce"], "redirect": query["redirect_uri"], "client": query["client_id"]}
        return f"{query['redirect_uri']}?{urllib.parse.urlencode({'code': code, 'state': query['state']})}"

    def exchange(self, form: dict[str, str]) -> dict | None:
        with self.lock:
            grant = self.codes.pop(form.get("code", ""), None)
        if grant is None or form.get("grant_type") != "authorization_code" or form.get("client_id") != grant["client"] or form.get("redirect_uri") != grant["redirect"]:
            return None
        verifier = form.get("code_verifier", "")
        if grant["method"] != "S256" or b64(hashlib.sha256(verifier.encode("ascii")).digest()) != grant["challenge"]:
            self.pkce_refused += 1
            return None
        now = int(time.time())
        claims = {"iss": self.issuer, "sub": self.subject, "aud": CLIENT_ID, "azp": CLIENT_ID, "exp": now + 300, "iat": now, "nonce": grant["nonce"], **self.claims}
        signer = self.signers[0]
        header = {"alg": "RS256", "typ": "JWT", "kid": signer.kid, **self.header}
        token = (self.forger or signer).token(header, claims)
        return {"id_token": token, "access_token": "unused", "token_type": "Bearer", "expires_in": 300}


class FakeHandler(BaseHTTPRequestHandler):
    server: ThreadingHTTPServer

    def log_message(self, *args: object) -> None:
        return

    def answer(self, status: HTTPStatus, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        fake: FakeIssuer = self.server.fake
        parts = urllib.parse.urlsplit(self.path)
        if parts.path == f"{REALM}/.well-known/openid-configuration":
            self.answer(HTTPStatus.OK, fake.discovery())
        elif parts.path == f"{REALM}/certs":
            fake.jwks_fetches += 1
            self.answer(HTTPStatus.OK, {"keys": [signer.jwk() for signer in fake.signers]})
        elif parts.path == f"{REALM}/auth":
            location = fake.authorize(dict(urllib.parse.parse_qsl(parts.query)))
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.answer(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:
        fake: FakeIssuer = self.server.fake
        length = int(self.headers.get("Content-Length") or 0)
        form = dict(urllib.parse.parse_qsl(self.rfile.read(length).decode("ascii")))
        if urllib.parse.urlsplit(self.path).path != f"{REALM}/token":
            self.answer(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        tokens = fake.exchange(form)
        if tokens is None:
            self.answer(HTTPStatus.BAD_REQUEST, {"error": "invalid_grant"})
        else:
            self.answer(HTTPStatus.OK, tokens)
