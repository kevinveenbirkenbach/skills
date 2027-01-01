"""Exercise requirement 145: the OpenProject host client over a stubbed API v3, its host file and keyring token, and the hub serving the file it writes."""

from __future__ import annotations

import http.client
import json
import socket
import subprocess
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from kvb_orchestrator import openproject, settings
from kvb_orchestrator.errors import ToolError
from openproject_support import (
    BASE,
    SCHEMA,
    TOKEN,
    Stub,
    client,
    halclient,
    keyring,
    write_config,
)

NOW = 1_800_000_000
LATER = NOW + 300
sources = client.openproject_sources


def sampled(folder: Path, stub: Stub, projects: list[int], boards: list[int], now: int = NOW) -> dict:
    config = write_config(folder / "host.json", projects, boards)
    return client.sample(folder, config, keyring, stub, now)


class TestHostFile(unittest.TestCase):
    def test_a_plain_https_base_with_ticked_ids_passes(self):
        self.assertEqual(sources.host_problem({"url": BASE, "projects": [1, 2], "boards": [4]}), "")
        self.assertEqual(sources.host_problem({"url": "", "projects": [], "boards": []}), "")

    def test_user_info_a_query_a_trailing_slash_or_plain_http_is_refused(self):
        for url in ("https://ada:secret@op.example.org", "https://op.example.org/?key=1", "https://op.example.org/", "http://op.example.org"):
            with self.subTest(url=url):
                self.assertIn("url must be", sources.host_problem({"url": url, "projects": [], "boards": []}))

    def test_ids_must_be_distinct_whole_numbers(self):
        self.assertIn("distinct", sources.host_problem({"url": BASE, "projects": [1, 1], "boards": []}))
        self.assertIn("distinct", sources.host_problem({"url": BASE, "projects": [], "boards": [True]}))

    def test_the_operator_row_keeps_the_tilde_unquoted_and_names_every_tick(self):
        row = sources.command({"url": BASE, "projects": [1, 2], "boards": [4]})
        self.assertEqual(row, f"python3 ~/.local/share/kvb-orchestrator/client/openproject.py pick --file ~/.config/kvb-orchestrator/openproject.json --url {BASE} --projects 1 2 --boards 4")
        self.assertEqual(sources.command({"url": "", "projects": [1], "boards": []}), "")

    def test_pick_writes_the_host_file_and_refuses_a_bad_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "conf" / "openproject.json"
            with mock.patch("sys.stdout"):
                self.assertEqual(client.pick(path, BASE, [1], [4]), 0)
            self.assertEqual(json.loads(path.read_text()), {"url": BASE, "projects": [1], "boards": [4]})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with mock.patch("sys.stderr"):
                self.assertEqual(client.pick(path, "https://u:p@x.example", [], []), 2)


class TestKeyring(unittest.TestCase):
    def test_the_token_comes_from_secret_tool_lookup_with_the_documented_attributes(self):
        done = subprocess.CompletedProcess([], 0, stdout=TOKEN, stderr="")
        with mock.patch.object(client.shutil, "which", return_value="/usr/bin/secret-tool"), mock.patch.object(client.subprocess, "run", return_value=done) as run:
            self.assertEqual(client.keyring_token(BASE), (TOKEN, ""))
        self.assertEqual(run.call_args.args[0], ["secret-tool", "lookup", "service", "kvb-orchestrator-openproject", "url", BASE])

    def test_a_failed_lookup_names_the_store_row_and_never_echoes_secret_tool_output(self):
        done = subprocess.CompletedProcess([], 1, stdout="leaked-output", stderr="leaked-error")
        with mock.patch.object(client.shutil, "which", return_value="/usr/bin/secret-tool"), mock.patch.object(client.subprocess, "run", return_value=done):
            token, error = client.keyring_token(BASE)
        self.assertEqual(token, "")
        self.assertIn("secret-tool store", error)
        self.assertNotIn("leaked", error)

    def test_without_secret_tool_nothing_runs(self):
        with mock.patch.object(client.shutil, "which", return_value=None), mock.patch.object(client.subprocess, "run", side_effect=AssertionError("ran")):
            self.assertEqual(client.keyring_token(BASE)[0], "")

    def oauth_lookup(self, stored: str) -> tuple[str, str]:
        oauth = ["secret-tool", "lookup", *sources.oauth_attributes(BASE)]

        def run(argv, **_kwargs):
            return subprocess.CompletedProcess(argv, 0, stdout=stored if argv == oauth else "", stderr="")

        with mock.patch.object(client.shutil, "which", return_value="/usr/bin/secret-tool"), mock.patch.object(client.subprocess, "run", side_effect=run):
            return client.keyring_token(BASE)

    def test_without_an_api_token_the_oauth_access_token_samples_as_bearer(self):
        found = self.oauth_lookup(json.dumps({"access_token": "oauth-access-1", "refresh_token": "oauth-refresh-1", "client_id": "hub", "expires": NOW + 3600}))
        self.assertEqual(found, ("Bearer oauth-access-1", ""))
        stub = Stub()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            client.sample(folder, write_config(folder / "host.json", [1], []), lambda _url: found, stub, NOW)
        self.assertTrue(stub.calls)
        self.assertEqual({headers["Authorization"] for _, _, _, headers in stub.calls}, {"Bearer oauth-access-1"})

    def test_a_malformed_oauth_object_gives_no_token(self):
        for stored in ("not json", json.dumps({"access_token": "two words", "refresh_token": "r", "client_id": "hub", "expires": NOW}), json.dumps({"access_token": "a", "client_id": "hub", "expires": NOW})):
            with self.subTest(stored=stored):
                self.assertEqual(self.oauth_lookup(stored)[0], "")


class TestNormalizers(unittest.TestCase):
    def test_the_schema_yields_every_field_custom_fields_flagged_with_their_allowed_values(self):
        fields = client.schema_fields(SCHEMA)
        self.assertEqual(sorted(fields), ["assignee", "customField3", "customField5", "priority", "status", "subject"])
        self.assertEqual(fields["customField3"], {"name": "Risk level", "type": "CustomOption", "custom": True, "values": ["High", "Low"]})
        self.assertEqual(fields["status"]["values"], ["Closed", "In progress", "New"])
        self.assertFalse(fields["subject"]["custom"])

    def test_negative_control_a_dropped_custom_field_leaves_no_field(self):
        fields = client.schema_fields({key: value for key, value in SCHEMA.items() if key != "customField3"})
        self.assertNotIn("customField3", fields)

    def test_a_work_package_keeps_links_dates_custom_values_and_its_lock_version(self):
        from openproject_support import OPEN_WPS

        found = client.work_package(OPEN_WPS[0], BASE, list(client.schema_fields(SCHEMA)))
        self.assertEqual((found["id"], found["status"], found["assignee"], found["lock_version"]), (123, {"id": 7, "name": "In progress"}, {"id": 7, "name": "Ada Lovelace"}, 3))
        self.assertEqual((found["start"], found["due"], found["url"]), ("2026-11-20", "2026-12-05", f"{BASE}/work_packages/123"))
        self.assertEqual((found["fields"]["customField3"], found["fields"]["customField5"]), (["High"], ["Q4"]))
        milestone = client.work_package({"id": 9, "subject": "Go live", "date": "2026-12-24", "_links": {}}, BASE, [])
        self.assertEqual((milestone["start"], milestone["due"]), ("2026-12-24", "2026-12-24"))

    def test_users_carry_no_email_and_groups_stay_out(self):
        self.assertEqual(client.user({"_type": "User", "id": 7, "name": "Ada", "login": "ada", "email": "ada@example.org"}), {"id": 7, "name": "Ada", "login": "ada"})
        self.assertIsNone(client.user({"_type": "Group", "id": 9, "name": "Team"}))

    def test_an_api_error_names_path_and_status_never_the_token(self):
        api = client.Client(BASE, TOKEN, lambda *_: (401, b'{"message": "Unauthenticated"}'))
        with self.assertRaises(client.ApiError) as raised:
            api.get("/statuses")
        self.assertEqual(str(raised.exception), "GET /statuses: HTTP 401: Unauthenticated")
        self.assertNotIn(TOKEN, repr(api))

    def test_a_token_no_header_can_carry_stays_out_of_the_error(self):
        with self.assertRaises(halclient.ApiError) as raised:
            halclient.send_http("GET", "http://127.0.0.1:9/", {"Authorization": f"Bearer {TOKEN}\nrest"}, None)
        self.assertNotIn(TOKEN, str(raised.exception))
        self.assertIn("a header cannot be sent", str(raised.exception))

    def test_an_answer_that_breaks_off_is_an_api_error(self):
        for error in (http.client.IncompleteRead(b"{", 9), http.client.BadStatusLine("")):
            with self.subTest(error=type(error).__name__), mock.patch.object(halclient.OPENER, "open", side_effect=error), self.assertRaises(halclient.ApiError):
                halclient.send_http("GET", f"{BASE}/api/v3/statuses", {}, None)

    def test_an_error_answer_that_breaks_off_keeps_its_status(self):
        broken = mock.Mock(read=mock.Mock(side_effect=http.client.IncompleteRead(b"{", 9)))
        error = urllib.error.HTTPError(BASE, 502, "Bad Gateway", {}, broken)
        with mock.patch.object(halclient.OPENER, "open", side_effect=error):
            self.assertEqual(halclient.send_http("GET", f"{BASE}/api/v3/statuses", {}, None), (502, b""))

    def test_a_redirect_is_refused_so_the_token_never_follows_it(self):
        handler = halclient.NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example/"))


class TestSample(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def test_two_ticked_projects_and_a_board_land_in_one_run(self):
        stub = Stub()
        found = sampled(self.folder, stub, [1, 2], [4])
        self.assertEqual([item["id"] for item in found["work_packages"]], [123, 124, 125, 201, 300])
        self.assertEqual({item["id"]: item["sources"] for item in found["work_packages"]}[124], ["board:4", "project:1"])
        self.assertEqual({item["id"]: item["boards"] for item in found["work_packages"]}[300], [4])
        self.assertEqual([(entry["id"], entry["error"], entry["count"]) for entry in found["sources"]], [("project:1", "", 3), ("project:2", "", 1), ("board:4", "", 2)])
        self.assertEqual(found["schema"]["customField3"]["values"], ["Critical", "High", "Low"])
        self.assertEqual(found["work_packages"][0]["github"], [{"repo": "infinito-nexus/core", "number": 101, "url": "https://github.com/infinito-nexus/core/pull/101"}])
        self.assertEqual(found["users"], [{"id": 7, "name": "Ada Lovelace", "login": "ada"}])
        self.assertEqual(found["versions"][0]["name"], "Sprint 48")
        self.assertEqual(stub.tokens(), {f"apikey:{TOKEN}"})

    def test_no_token_reaches_the_written_file(self):
        sampled(self.folder, Stub(), [1, 2], [4])
        text = (self.folder / client.OUTPUT).read_text()
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("apikey", text)

    def test_an_unreachable_instance_stores_an_error_per_source_keeps_the_items_and_the_next_run_retries(self):
        sampled(self.folder, Stub(), [1, 2], [])
        down = sampled(self.folder, Stub(down=True), [1, 2], [], LATER)
        self.assertIn("Connection refused", down["error"])
        self.assertEqual([(entry["id"], "Connection refused" in entry["error"]) for entry in down["sources"]], [("project:1", True), ("project:2", True)])
        self.assertEqual([item["id"] for item in down["work_packages"]], [123, 124, 125, 201])
        self.assertEqual(down["t"], NOW)
        again = sampled(self.folder, Stub(), [1, 2], [], LATER + 300)
        self.assertEqual((again["error"], [entry["error"] for entry in again["sources"]], again["t"]), ("", ["", ""], LATER + 300))

    def test_one_failing_source_keeps_its_items_and_the_others_refresh(self):
        sampled(self.folder, Stub(), [1, 2], [])
        found = sampled(self.folder, Stub(failing=("/projects/2/work_packages",)), [1, 2], [], LATER)
        self.assertEqual([(entry["id"], entry["error"]) for entry in found["sources"]], [("project:1", ""), ("project:2", "GET /projects/2/work_packages: HTTP 500: Internal error")])
        self.assertIn(201, [item["id"] for item in found["work_packages"]])

    def test_the_sources_are_read_side_by_side(self):
        both, stub = threading.Barrier(2, timeout=20), Stub()

        def send(method, url, headers, body):
            if url.split("?")[0].endswith("/versions"):
                both.wait()
            return stub(method, url, headers, body)

        found = client.sample(self.folder, write_config(self.folder / "host.json", [1, 2], []), keyring, send, NOW)
        self.assertEqual([entry["error"] for entry in found["sources"]], ["", ""])

    def test_the_boards_are_discovered_side_by_side(self):
        both, stub = threading.Barrier(2, timeout=20), Stub()

        def send(method, url, headers, body):
            if url.split("?")[0].endswith("/grids"):
                both.wait()
            return stub(method, url, headers, body)

        found = client.sample(self.folder, write_config(self.folder / "host.json", [1], []), keyring, send, NOW)
        self.assertEqual((found["error"], [entry["id"] for entry in found["discovered"]["boards"]]), ("", [4]))

    def test_a_reading_that_runs_out_of_time_still_writes_what_it_has(self):
        sampled(self.folder, Stub(), [1, 2], [])
        clock, stub = [0.0], Stub()

        def send(method, url, headers, body):
            if url.endswith("/principals") or "/principals?" in url:
                clock[0] += client.READING_SECONDS
            return stub(method, url, headers, body)

        with mock.patch.object(halclient.time, "monotonic", lambda: clock[0]):
            found = client.sample(self.folder, self.folder / "host.json", keyring, send, LATER)
        self.assertEqual((found["error"], found["t"], [item["id"] for item in found["work_packages"]]), ("", LATER, [123, 124, 125, 201]))
        self.assertNotIn("/work_packages/123/github_pull_requests", [path for _, path, _, _ in stub.calls])
        self.assertEqual([link["number"] for link in found["work_packages"][0]["github"]], [101])

    def test_a_schema_the_run_did_not_get_keeps_its_fields(self):
        sampled(self.folder, Stub(), [1, 2], [])
        first = Stub()
        first.routes["/work_packages/schemas/2-1"] = {"_type": "Schema", "customField9": {"type": "String", "name": "Region"}}
        self.assertIn("customField9", sampled(self.folder, first, [1, 2], [])["schema"])
        found = sampled(self.folder, Stub(failing=("/work_packages/schemas/2-1",)), [1, 2], [], LATER)
        self.assertEqual(found["schema"]["customField9"]["name"], "Region")

    def test_a_shared_field_keeps_the_values_only_the_failed_schema_lists(self):
        sampled(self.folder, Stub(), [1, 2], [])
        found = sampled(self.folder, Stub(failing=("/work_packages/schemas/2-1",)), [1, 2], [], LATER)
        self.assertEqual(found["schema"]["customField3"]["values"], ["Critical", "High", "Low"])

    def test_nothing_of_another_instance_is_kept(self):
        sampled(self.folder, Stub(), [1, 2], [])
        broken = Stub(failing=("/work_packages/123/github_pull_requests", "/work_packages/schemas/1-1", "/principals"))
        config = write_config(self.folder / "host.json", [1], [], url="https://other.example.org")
        locked = client.sample(self.folder, config, lambda _: ("", "no token"), Stub(), LATER)
        self.assertEqual((locked["error"], locked["work_packages"], locked["sources"]), ("no token", [], []))
        found = client.sample(self.folder, config, lambda _: (TOKEN, ""), broken, LATER)
        self.assertEqual((found["work_packages"][0]["id"], found["work_packages"][0]["github"], found["schema"], found["users"]), (123, [], {}, []))

    def test_a_field_the_instance_no_longer_has_leaves_with_a_whole_reading(self):
        first = Stub()
        first.routes["/work_packages/schemas/2-1"] = {"_type": "Schema", "customField9": {"type": "String", "name": "Region"}}
        self.assertIn("customField9", sampled(self.folder, first, [1, 2], [])["schema"])
        self.assertIn("customField9", sampled(self.folder, Stub(failing=("/projects/2/work_packages", "/work_packages/schemas/2-1")), [1, 2], [], LATER)["schema"])
        self.assertNotIn("customField9", sampled(self.folder, Stub(), [1, 2], [], LATER)["schema"])

    def test_a_field_that_is_gone_leaves_although_another_source_keeps_failing(self):
        first, gone = Stub(), Stub(failing=("/projects/2/work_packages",))
        first.routes["/work_packages/schemas/1-1"] = {**SCHEMA, "customField9": {"type": "String", "name": "Region"}}
        self.assertIn("customField9", sampled(self.folder, first, [1, 2], [])["schema"])
        found = sampled(self.folder, gone, [1, 2], [], LATER)["schema"]
        self.assertNotIn("customField9", found)
        self.assertEqual(found["customField3"]["values"], ["Critical", "High", "Low"])

    def test_items_survive_a_run_with_a_refused_host_file_and_the_good_run_after_it(self):
        sampled(self.folder, Stub(), [1, 2], [])
        config = self.folder / "host.json"
        for name, content in (("refused", "{"), ("missing", None)):
            with self.subTest(host_file=name):
                config.write_text(content, encoding="utf-8") if content else config.unlink()
                bad = client.sample(self.folder, config, keyring, Stub(), LATER)
                self.assertEqual((bad["url"], [item["id"] for item in bad["work_packages"]]), ("", [123, 124, 125, 201]))
                self.assertTrue(bad["error"])
                good = sampled(self.folder, Stub(failing=("/projects/2/work_packages",)), [1, 2], [], LATER + 300)
                self.assertIn(201, [item["id"] for item in good["work_packages"]])
        config.write_text("{", encoding="utf-8")
        client.sample(self.folder, config, keyring, Stub(), LATER)
        other = client.sample(self.folder, write_config(config, [1], [], url="https://other.example.org"), lambda _: ("", "no token"), Stub(), LATER)
        self.assertEqual(other["work_packages"], [])

    def test_without_a_url_or_a_token_nothing_is_asked(self):
        stub = Stub()
        config = write_config(self.folder / "host.json", [1], [], url="")
        self.assertIn("no OpenProject url", client.sample(self.folder, config, keyring, stub, NOW)["error"])
        config = write_config(self.folder / "host.json", [1], [], url="https://other.example.org")
        self.assertEqual(client.sample(self.folder, config, keyring, stub, NOW)["error"], "no token")
        self.assertEqual(stub.calls, [])


class TestServed(unittest.TestCase):
    def test_the_hub_rebuilds_every_part_and_drops_what_it_does_not_know(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            sampled(folder, Stub(), [1, 2], [4])
            raw = json.loads((folder / client.OUTPUT).read_text())
            raw["token"] = TOKEN
            raw["work_packages"][0]["secret"] = TOKEN
            raw["url"] = "https://ada:pw@op.example.org"
            (folder / client.OUTPUT).write_text(json.dumps(raw))
            served = openproject.served(folder)
        text = json.dumps(served)
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("ada:pw", text)
        self.assertEqual(served["url"], "")
        self.assertEqual(served["work_packages"], [])

    def test_the_status_mapping_setting_takes_known_columns_only(self):
        self.assertEqual(openproject.openproject_setting({"statuses": {"9": "queued", "7": "review"}}, settings.BOARD_COLUMNS), {"statuses": {"7": "review", "9": "queued"}})
        for wrong in ({"statuses": {"9": "nowhere"}}, {"statuses": {"x": "done"}}, {"statuses": {}, "token": "x"}):
            with self.subTest(wrong=wrong), self.assertRaises(ToolError):
                openproject.openproject_setting(wrong, settings.BOARD_COLUMNS)
        self.assertEqual(settings.SETTINGS["openproject"], {"statuses": {}})


class TestHubOpenProjectApi(HubCase):
    def test_a_stubbed_api_through_the_host_client_into_the_hub_with_no_network_and_no_token(self):
        folder = self.kept / openproject.OPENPROJECT
        folder.mkdir(parents=True, exist_ok=True)
        sampled(folder, Stub(), [1, 2], [4])
        hosts = []
        real = socket.getaddrinfo

        def lookup(host, *args, **kwargs):
            hosts.append(host)
            return real(host, *args, **kwargs)

        with mock.patch.object(socket, "getaddrinfo", lookup), mock.patch("subprocess.run", side_effect=AssertionError("the hub ran a command")):
            status, _, body = self.get("/api/openproject")
            page_status, _, page = self.get("/")
        self.assertEqual((status, page_status), (200, 200), body)
        self.assertEqual(set(hosts), {"127.0.0.1"})
        view = json.loads(body)
        self.assertEqual([item["id"] for item in view["work_packages"]], [123, 124, 125, 201, 300])
        self.assertEqual((view["url"], view["t"], view["host"]["projects"], view["host"]["boards"]), (BASE, NOW, [1, 2], [4]))
        self.assertIn("pick --file", view["host"]["command"])
        self.assertIn("secret-tool store", view["host"]["store"])
        self.assertEqual(view["work_packages"][0]["fields"]["customField3"], ["High"])
        for text in (body, page):
            self.assertNotIn(TOKEN.encode(), text)


if __name__ == "__main__":
    unittest.main()
