"""Exercise nextcloud.py of kvb-agent-nextcloud against a cloud held in memory, without network or credential."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, quote, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "kvb-agent-nextcloud" / "scripts"))
import localcopy
import nextcloud

SECRET = "made-up-app-word"
HOME = "/remote.php/dav/files/agent/"
FOLDER = "7"
READER = {"share_type": 0, "share_with": "reader", "permissions": 1}
OPEN = (
    {**READER, "share_with": "other"},
    {**READER, "permissions": 3},
    {**READER, "share_type": 1},
    {**READER, "share_type": 3, "share_with": None},
)


class FakeCloud:
    def __init__(self) -> None:
        self.files: dict[str, tuple[str, str, bytes]] = {}
        self.folders = {"": "1", "Work": FOLDER, "Work/sub": "8"}
        self.marks: dict[str, str] = {}
        self.shares: list[dict] = []
        self.methods: list[str] = []
        self.count = 100
        self.widened = self.moved = False
        self.changing: str | None = None

    def store(self, path: str, data: bytes) -> tuple[str, str, bytes]:
        self.count += 1
        fileid = self.files[path][0] if path in self.files else str(self.count)
        self.files[path] = (fileid, f'"e{self.count}"', data)
        return self.files[path]

    def request(self, method: str, target: str, body, headers: dict[str, str]) -> None:
        self.methods.append(method)
        self.reply = (302, b"") if self.moved else self.handle(method, target, body, headers)

    def handle(self, method: str, target: str, body, headers: dict[str, str]) -> tuple[int, bytes]:
        address = urlsplit(target)
        if not address.path.startswith(HOME):
            values = parse_qs(address.query if method == "GET" else body.decode())
            return 200, json.dumps({"ocs": {"data": self.sharing(method, address.path, values)}}).encode()
        path = unquote(address.path.removeprefix(HOME)).rstrip("/")
        return {"PROPFIND": self.listing, "GET": self.get, "PUT": self.put}[method](path, body, headers)

    def listing(self, path: str, _body, headers: dict[str, str]) -> tuple[int, bytes]:
        places = {**{folder: (number, '"f"', None) for folder, number in self.folders.items()}, **self.files}
        if path not in places:
            return 404, b""
        below = [place for place in places if place and place.rpartition("/")[0] == path] if headers["Depth"] == "1" else []
        found = "".join(self.row(place, *places[place]) for place in [path, *below])
        return 207, f'<d:multistatus xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">{found}</d:multistatus>'.encode()

    def row(self, path: str, fileid: str, etag: str, data: bytes | None) -> str:
        kind, size = ("<d:collection/>", 0) if data is None else ("", len(data))
        marks = self.marks[path] if path in self.marks else "RGDNVW"
        return (
            f"<d:response><d:href>{HOME}{quote(path)}</d:href><d:propstat><d:prop><d:resourcetype>{kind}</d:resourcetype>"
            f"<d:getetag>{etag}</d:getetag><oc:fileid>{fileid}</oc:fileid><oc:size>{size}</oc:size>"
            f"<oc:permissions>{marks}</oc:permissions></d:prop></d:propstat></d:response>"
        )

    def get(self, path: str, _body, headers: dict[str, str]) -> tuple[int, bytes]:
        if path == self.changing:
            self.store(path, b"changed meanwhile")
        _, etag, data = self.files[path]
        return (200, data) if headers["If-Match"] == etag else (412, b"")

    def put(self, path: str, body, headers: dict[str, str]) -> tuple[int, bytes]:
        present = path in self.files
        if headers.get("If-None-Match") == "*" and present or "If-Match" in headers and headers["If-Match"] != self.files[path][1]:
            return 412, b""
        self.store(path, body.read())
        return 204 if present else 201, b""

    def sharing(self, method: str, call: str, values: dict[str, list[str]]) -> object:
        if call.endswith("/sharees"):
            return {"exact": {"users": [{"value": {"shareWith": "reader"}}]}, "users": []}
        path = values["path"][0].strip("/")
        if method == "POST":
            rights = 31 if self.widened else int(values["permissions"][0])
            self.shares.append({
                "id": len(self.shares) + 1, "path": path, "share_type": int(values["shareType"][0]), "share_with": values["shareWith"][0],
                "permissions": rights, "file_source": int(self.files[path][0]), "expiration": None,
            })
        return [share for share in self.shares if share["path"] == path]

    def getresponse(self) -> SimpleNamespace:
        status, data = self.reply
        return SimpleNamespace(status=status, read=io.BytesIO(data).read)

    def close(self) -> None:
        return None


class CloudCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "mirror"
        self.root.mkdir(mode=0o700)
        self.index = self.root / f"index-{FOLDER}.json"
        self.cloud, self.secret = FakeCloud(), SECRET
        self.limits = {"--max-entries": 50, "--max-file-mib": 100, "--max-total-gib": 1000, "--keep-free-gib": 1}
        for patcher in (
            mock.patch("http.client.HTTPSConnection", lambda *_place, **_options: self.cloud),
            mock.patch.multiple(nextcloud, MIB=1, GIB=1),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def call(self, code: int, *argv: str) -> dict:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(self.secret)), redirect_stdout(out), redirect_stderr(err):
            found = nextcloud.main(list(argv))
        self.said = out.getvalue() + err.getvalue()
        self.assertEqual(found, code, self.said)
        self.assertNotIn(SECRET, self.said)
        return json.loads(out.getvalue()) if out.getvalue() else {}

    def online(self, code: int, command: str, *argv: str) -> dict:
        return self.call(code, command, "--server", "https://cloud.example", "--user", "agent", *argv)

    def sync(self, code: int) -> dict:
        limits = [str(part) for pair in self.limits.items() for part in pair]
        return self.online(code, "sync", "--remote", "Work", "--folder-id", FOLDER, "--root", str(self.root), *limits)

    def verify(self, code: int) -> dict:
        return self.call(code, "verify", "--remote", "Work", "--folder-id", FOLDER, "--root", str(self.root))


class TestMirror(CloudCase):
    def test_new_files_are_fetched_once_and_the_server_is_only_read(self):
        self.verify(1)
        fileid, etag, data = self.cloud.store("Work/sub/a b.txt", b"one")
        self.assertEqual(self.sync(0)["fetched"], 1)
        self.assertEqual((self.root / "Work/sub/a b.txt").read_bytes(), data)
        self.assertEqual(json.loads(self.index.read_text()), {"sub/a b.txt": [fileid, etag, sha256(data).hexdigest(), "3"]})
        self.assertEqual(self.sync(0)["kept"], 1)
        self.assertEqual(self.cloud.methods.count("GET"), 1)
        self.assertLessEqual(set(self.cloud.methods), {"GET", "PROPFIND"})
        self.assertEqual(self.verify(0)["checked"], 1)

    def test_an_index_that_is_already_there_is_taken_over(self):
        fileid, etag, data = self.cloud.store("Work/a.txt", b"one")
        (self.root / "Work").mkdir()
        (self.root / "Work/a.txt").write_bytes(data)
        self.index.write_text(json.dumps({"a.txt": [int(fileid), etag.strip('"'), sha256(data).hexdigest(), "3"]}))
        self.assertEqual(self.sync(0)["kept"], 1)
        self.assertNotIn("GET", self.cloud.methods)

    def test_a_new_version_replaces_the_old_one_and_a_vanished_file_stays(self):
        self.cloud.store("Work/a.txt", b"one")
        self.cloud.store("Work/b.txt", b"two")
        self.sync(0)
        self.cloud.store("Work/a.txt", b"newer")
        del self.cloud.files["Work/b.txt"]
        report = self.sync(0)
        self.assertEqual((report["fetched"], report["not_listed_any_more"]), (1, 1))
        self.assertEqual((self.root / "Work/a.txt").read_bytes(), b"newer")
        self.assertEqual((self.root / "Work/b.txt").read_bytes(), b"two")

    def test_a_file_changed_locally_is_never_overwritten(self):
        for local in (b"own", b"longer own text"):
            with self.subTest(local=local):
                fileid, _, _ = self.cloud.store("Work/a.txt", b"one")
                (self.root / "Work/a.txt").unlink(missing_ok=True)
                self.sync(0)
                (self.root / "Work/a.txt").write_bytes(local)
                self.assertEqual(self.verify(1)["file_ids"], {"differs": [fileid]})
                self.cloud.store("Work/a.txt", b"two")
                self.assertEqual(self.sync(1)["left_out_file_ids"], {"conflict": [fileid]})
                self.assertEqual((self.root / "Work/a.txt").read_bytes(), local)

    def test_credentials_and_unsafe_names_are_left_out_without_naming_them(self):
        self.cloud.folders["Work/.ssh"] = "9"
        self.cloud.store("Work/.ssh/config", b"x")
        self.cloud.store("Work/Vault.KDBX", b"x")
        self.assertEqual(self.sync(0)["fetched"], 0)
        self.assertNotIn("KDBX", self.said)
        fileid, _, _ = self.cloud.store("Work/line\nbreak", b"x")
        self.assertEqual(self.sync(1)["left_out_file_ids"]["unsafe"], [fileid])
        self.assertFalse((self.root / "Work").exists())

    def test_every_limit_stops_the_download(self):
        self.cloud.store("Work/a.txt", b"12345")
        usage = SimpleNamespace(free=100)
        with mock.patch.object(localcopy.shutil, "disk_usage", return_value=usage):
            for limit, value, reason in (("--max-file-mib", 4, "too_large"), ("--max-total-gib", 4, "over_total"), ("--keep-free-gib", 96, "no_space")):
                with self.subTest(limit=limit), mock.patch.dict(self.limits, {limit: value}):
                    self.assertIn(reason, self.sync(1)["left_out_file_ids"])
            self.assertNotIn("GET", self.cloud.methods)
            with mock.patch.dict(self.limits, {"--keep-free-gib": 95}):
                self.sync(0)

    def test_a_file_that_changes_during_the_download_is_not_kept(self):
        self.cloud.store("Work/a.txt", b"one")
        self.cloud.changing = "Work/a.txt"
        self.assertIn("changed", self.sync(1)["left_out_file_ids"])
        self.assertEqual([path.name for path in self.root.iterdir()], [".lock"])

    def test_a_link_inside_the_mirror_is_not_followed(self):
        outside = self.base / "outside"
        outside.mkdir()
        (self.root / "Work").mkdir()
        self.index.write_text("{}")
        (self.root / "Work/sub").symlink_to(outside)
        self.cloud.store("Work/sub/a.txt", b"one")
        self.assertIn("conflict", self.sync(1)["left_out_file_ids"])
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_wrong_place_is_refused_before_anything_is_written(self):
        self.cloud.store("Work/a.txt", b"one")
        self.cloud.folders["Work"] = "5"
        self.sync(1)
        self.cloud.folders["Work"] = FOLDER
        self.root.chmod(0o755)
        self.sync(1)
        self.root.chmod(0o700)
        (self.root / "Work").mkdir()
        (self.root / "Work/unknown.txt").touch()
        self.sync(1)
        self.assertFalse(self.index.exists())

    def test_a_second_run_on_the_same_root_is_refused(self):
        with localcopy.opened(self.root, "Work", FOLDER):
            self.sync(1)

    def test_a_redirect_or_a_missing_credential_ends_the_run(self):
        self.cloud.moved = True
        self.sync(1)
        self.assertEqual(self.cloud.methods, ["PROPFIND"])
        self.secret = ""
        self.sync(1)
        self.assertEqual(self.cloud.methods, ["PROPFIND"])


class TestDelivery(CloudCase):
    def setUp(self):
        super().setUp()
        self.source = self.base / "result.txt"
        self.source.write_bytes(b"result")

    def upload(self, code: int, *argv: str) -> dict:
        return self.online(code, "upload", "--file", str(self.source), "--to", "Work/result.txt", *argv)

    def share(self, code: int, file: dict, receiver: str) -> dict:
        return self.online(code, "share", "--path", "Work/result.txt", "--file-id", file["file_id"], "--sha256", file["sha256"], "--receiver", receiver)

    def test_an_upload_creates_once_and_replaces_only_the_named_version(self):
        first = self.upload(0)
        self.assertEqual(self.cloud.files["Work/result.txt"][2], b"result")
        self.assertEqual(self.upload(0)["outcome"], "already there")
        self.source.write_bytes(b"second")
        self.upload(1)
        self.upload(1, "--replace-etag", "stale")
        self.assertEqual(self.cloud.methods.count("PUT"), 1)
        second = self.upload(0, "--replace-etag", first["etag"])
        self.assertEqual((second["outcome"], second["file_id"]), ("uploaded", first["file_id"]))

    def test_a_share_is_made_once_for_the_receiver_alone(self):
        file = self.upload(0)
        made = self.share(0, file, "reader")
        self.assertEqual(made["link"], f"https://cloud.example/index.php/f/{file['file_id']}")
        self.assertEqual(self.share(0, file, "reader")["outcome"], "already shared")
        self.assertEqual(len(self.cloud.shares), 1)
        self.assertLessEqual(READER.items(), self.cloud.shares[0].items())

    def test_another_file_or_an_unknown_receiver_is_refused(self):
        file = self.upload(0)
        self.share(1, {**file, "sha256": "0"}, "reader")
        self.share(1, {**file, "file_id": "3"}, "reader")
        self.share(1, file, "read")
        self.share(1, file, "agent")
        self.assertEqual(self.cloud.shares, [])

    def test_a_folder_open_to_others_stops_upload_and_share(self):
        file = self.upload(0)
        self.source.write_bytes(b"second")
        for share in OPEN:
            with self.subTest(share=share):
                self.cloud.shares = [{**share, "path": "Work"}]
                self.upload(1, "--receiver", "reader", "--replace-etag", file["etag"])
                self.share(1, file, "reader")
        self.assertEqual((self.cloud.methods.count("PUT"), self.cloud.methods.count("POST")), (1, 0))

    def test_a_place_of_somebody_else_is_refused(self):
        self.cloud.marks["Work"] = "SRGDNVCK"
        self.upload(1)
        self.assertNotIn("PUT", self.cloud.methods)

    def test_a_share_wider_than_asked_is_reported_as_refused(self):
        file = self.upload(0)
        self.cloud.widened = True
        self.share(1, file, "reader")

    def test_a_source_that_looks_like_a_credential_is_refused(self):
        self.source = self.base / "vault.kdbx"
        self.source.touch()
        self.upload(1)
        self.assertEqual(self.cloud.methods, [])


if __name__ == "__main__":
    unittest.main()
