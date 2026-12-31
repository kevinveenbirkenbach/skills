from __future__ import annotations

import base64
import datetime
import hashlib
import io
import json
import os
import shutil
import socket
import ssl
import subprocess
import tarfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from stubs import STUBS

PROGRAMS = STUBS / "cloud"
CORE = STUBS / "cloud-core"
CORE_PLACE = "github.com/infinito-nexus/core"


def program(kind: str, answer: str) -> str:
    """Args:
        kind: py or js.
        answer: what the program prints, whatever it is asked.
    """
    return (PROGRAMS / f"tells-version.{kind}").read_text(encoding="utf-8").replace("ANSWER", answer)


def certified(folder: Path, hosts: list[str]) -> tuple[Path, Path]:
    """Returns:
        The certificate for the hosts, which signs itself, and its key.
    """
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "cloud hosts of a test")])
    now = datetime.datetime.now(datetime.UTC)
    made = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host) for host in hosts]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    certificate, secret = folder / "hosts.pem", folder / "hosts.key"
    certificate.write_bytes(made.public_bytes(serialization.Encoding.PEM))
    secret.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return certificate, secret


class Hosts:
    """Args:
        folder: where the certificate is kept.
        hosts: the names it answers for as their proxy; any other one is
            refused and stands in refused, each request in asked. So is one
            of them that stands in closed.
        repositories: per address the bare repository git serves there.
    """

    def __init__(self, folder: Path, hosts: list[str]) -> None:
        self.files: dict[str, bytes] = {}
        self.asked: list[str] = []
        self.refused: list[str] = []
        self.closed: set[str] = set()
        self.repositories: dict[str, Path] = {}
        self.certificate, secret = certified(folder, hosts)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.certificate, secret)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler(self, hosts, context))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def environment(self) -> dict[str, str]:
        address = f"http://127.0.0.1:{self.server.server_port}"
        proxies = dict.fromkeys(("https_proxy", "HTTPS_PROXY", "http_proxy", "npm_config_https_proxy", "npm_config_proxy"), address)
        trusted = dict.fromkeys(("CURL_CA_BUNDLE", "SSL_CERT_FILE", "PIP_CERT", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS", "npm_config_cafile", "GIT_SSL_CAINFO"), str(self.certificate))
        return {**proxies, **trusted, **dict.fromkeys(("no_proxy", "NO_PROXY", "npm_config_noproxy"), "")}


def handler(hosts: Hosts, names: list[str], context: ssl.SSLContext) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        host = ""

        def log_message(self, *_words: object) -> None:
            return

        def finish(self) -> None:
            super().finish()
            self.connection.close()

        def do_CONNECT(self) -> None:
            host = self.path.partition(":")[0]
            if host not in names or host in hosts.closed:
                hosts.refused.append(host)
                self.send_error(403)
                return
            self.send_response(200)
            self.end_headers()
            try:
                self.connection = context.wrap_socket(self.connection, server_side=True)
            except (OSError, ssl.SSLError):
                self.close_connection = True
                return
            self.host = host
            self.rfile = self.connection.makefile("rb", self.rbufsize)
            self.wfile = self.connection.makefile("wb", 0)
            self.close_connection = False

        def do_GET(self) -> None:
            asked = f"{self.host or self.path}{self.path if self.host else ''}".partition("?")[0]
            (hosts.asked if self.host else hosts.refused).append(asked)
            held = [place for place in hosts.repositories if asked.startswith(f"{place}/")]
            if held:
                self.git(hosts.repositories[held[0]], asked.removeprefix(held[0]))
            else:
                self.file(asked, hosts.files.get(asked))

        def file(self, asked: str, body: bytes | None) -> None:
            """Answers with the file, None is one that is not there."""
            self.send_response(404 if body is None else 200)
            self.send_header("Content-Type", "text/html" if "/simple/" in asked else "application/octet-stream")
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        do_POST = do_GET

        def git(self, repository: Path, place: str) -> None:
            """Hands the request to the server git itself brings, git http-backend."""
            sent = {f"HTTP_{name.upper().replace('-', '_')}": value for name, value in self.headers.items()}
            body = self.rfile.read(int(sent["HTTP_CONTENT_LENGTH"])) if "HTTP_CONTENT_LENGTH" in sent else b""
            asked = {**sent, "PATH_INFO": place, "QUERY_STRING": self.path.partition("?")[2], "REQUEST_METHOD": self.command, "CONTENT_LENGTH": str(len(body))}
            asked |= {name: sent[f"HTTP_{name}"] for name in ("CONTENT_TYPE", "GIT_PROTOCOL") if f"HTTP_{name}" in sent}
            done = subprocess.run(["git", "http-backend"], input=body, env={**os.environ, **asked, "GIT_PROJECT_ROOT": str(repository), "GIT_HTTP_EXPORT_ALL": "1"}, capture_output=True, check=True)
            head, _, content = done.stdout.partition(b"\r\n\r\n")
            self.send_response(200)
            for line in head.decode().split("\r\n"):
                self.send_header(*line.split(": ", 1))
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    Handler.protocol_version = "HTTP/1.1"
    return Handler


def dead_address() -> str:
    """Returns:
        The address of a proxy nobody listens at.
    """
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{taken.getsockname()[1]}"


def wheel(package: str, version: str, programs: dict[str, str]) -> tuple[str, bytes]:
    """Args:
        programs: per program its text.

    Returns:
        The name of the wheel and its content.
    """
    base = f"{package.replace('-', '_')}-{version}"
    files = {f"{base}.data/scripts/{name}": text for name, text in programs.items()}
    files[f"{base}.dist-info/METADATA"] = f"Metadata-Version: 2.1\nName: {package}\nVersion: {version}\n"
    files[f"{base}.dist-info/WHEEL"] = "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    files[f"{base}.dist-info/RECORD"] = "".join(f"{name},,\n" for name in [*files, f"{base}.dist-info/RECORD"])
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        for name, text in files.items():
            member = zipfile.ZipInfo(name)
            member.external_attr = 0o100755 << 16
            archive.writestr(member, text)
    return f"{base}-py3-none-any.whl", packed.getvalue()


def served(hosts: Hosts, package: str, version: str, programs: dict[str, str]) -> str:
    """Returns:
        The line of a requirement file for a package PyPI now offers.
    """
    name, content = wheel(package, version, programs)
    digest = hashlib.sha256(content).hexdigest()
    page = f'<a href="https://files.pythonhosted.org/packages/{name}#sha256={digest}">{name}</a>'
    hosts.files[f"pypi.org/simple/{package.replace('_', '-')}/"] = page.encode()
    hosts.files[f"files.pythonhosted.org/packages/{name}"] = content
    return f"{package}=={version} --hash=sha256:{digest}\n"


def node_tools(hosts: Hosts, versions: dict[str, str]) -> dict[str, str]:
    """Args:
        versions: per npm package, which is also its program, its version.

    Returns:
        package.json and package-lock.json for packages npm now offers.
    """
    locked = {"": {"devDependencies": versions}}
    for name, version in versions.items():
        packed = io.BytesIO()
        files = {"package.json": json.dumps({"name": name, "version": version, "bin": {name: "run.js"}}), "run.js": program("js", f"{name} {version}")}
        with tarfile.open(fileobj=packed, mode="w:gz") as archive:
            for path, text in files.items():
                member = tarfile.TarInfo(f"package/{path}")
                member.size, member.mode = len(text), 0o755
                archive.addfile(member, io.BytesIO(text.encode()))
        place = f"registry.npmjs.org/{name}/-/{name}-{version}.tgz"
        hosts.files[place] = packed.getvalue()
        integrity = "sha512-" + base64.b64encode(hashlib.sha512(packed.getvalue()).digest()).decode()
        locked[f"node_modules/{name}"] = {"version": version, "resolved": f"https://{place}", "integrity": integrity, "dev": True, "bin": {name: "run.js"}}
    return {"package.json": json.dumps({"name": "t", "devDependencies": versions}), "package-lock.json": json.dumps({"name": "t", "lockfileVersion": 3, "requires": True, "packages": locked})}


def nix_tools(hosts: Hosts, tools: dict, versions: dict[str, str]) -> None:
    """Args:
        tools: the list of tools whose releases of Quality GitHub now offers.
        versions: per scanner its version; the newest release brings them.
    """
    source = tools["quality"]["flake"].partition("?")[0].removeprefix("git+https://")
    scanners = {name: program("py", f"{name} {version}") for name, version in versions.items()}
    for version, commit in tools["quality"]["releases"].items():
        offered = {"name": f"kvb-quality-{version}", "programs": {"quality": program("py", f"quality {version}")}}
        hosts.files[f"{source}/{commit}"] = json.dumps(offered).encode()
    hosts.files[f"{source}/{tools['quality']['releases'][tools['quality']['newest']]}/tools"] = json.dumps({"name": "tools", "programs": scanners}).encode()
    for name in tools["groups"]["quality"]["packages"]:
        hosts.files[f"cache.nixos.org/{name}"] = json.dumps({"name": name, "programs": {}}).encode()


def core_tools(hosts: Hosts, folder: Path, listed: dict) -> dict:
    """Args:
        folder: where the repository of the small core and its environment
            for Python lie.
        listed: what the list of tools says about core.

    Returns:
        The same with the commit of the small core; its packages, its
        collections and its images are now offered.
    """
    repository = folder / "core"
    shutil.copytree(CORE / "checkout", repository)
    for template in repository.rglob("*.in"):
        text = template.read_text(encoding="utf-8")
        template.with_suffix("").write_text(text.replace("@VENV@", str(folder / "venv")).replace("@VERSION@", "99.0.2"), encoding="utf-8")
        template.unlink()
    author = ["-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false"]
    for words in (["init", "--quiet"], ["config", "uploadpack.allowFilter", "true"], ["config", "uploadpack.allowAnySHA1InWant", "true"], ["add", "--all"], [*author, "commit", "--quiet", "--message", "x"]):
        subprocess.run(["git", *words], cwd=repository, check=True, capture_output=True)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repository, check=True, capture_output=True, text=True).stdout.strip()
    hosts.repositories[CORE_PLACE] = repository / ".git"
    for name, version in (("pip", "1.0"), ("setuptools", "1.0"), ("wheel", "1.0"), ("needed-by-core", "99.0.2"), ("needed-to-test", "99.0.2")):
        served(hosts, name, version, {})
    served(hosts, "ansible", "99.0.2", {"ansible-galaxy": (CORE / "ansible-galaxy.py").read_text(encoding="utf-8")})
    name, content = wheel("by-address", "99.0.2", {})
    hosts.files[f"github.com/infinito-nexus/by-address/{name}"] = content
    hosts.files["github.com/ansible-collections/one.first/99.0.2"] = b"99.0.2"
    hosts.files[f"github.com/two/second/{'1' * 40}"] = b"99.0.3"
    for place in ("ghcr.io/somebody/base-plain:latest", "pkg-containers.githubusercontent.com/somebody/base-plain:latest", *(f"{host}/coredns/coredns:9.9.9" for host in ("registry-1.docker.io", "auth.docker.io", "production.cloudfront.docker.com"))):
        hosts.files[place] = b""
    return {**listed, "commit": commit}
