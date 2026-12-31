from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import unittest.mock

from hub_support import REPO_ROOT
from kvb_orchestrator import circles as hub_circles
from kvb_orchestrator.signed import notes, signing
from test_hub_data_keys import DECLARED, misfits
from test_hub_data_view import probe
from test_hub_notes import NOTE, NotesCase
from test_hub_tab_flyout import DOM_STUB
from test_memory_circles import QUOTED, SECRET, SLUG, head

SKILLS = REPO_ROOT / "skills"
DREAM = SKILLS / "kvb-dream" / "scripts"
FOLDER = NOTE.rpartition("/")[0]
CORE = ["circle", "core", "--name", "Core", "--agent", "Ada"]
STORE = ["circle", "store", "--name", "Store", "--agent", "Bo"]
SHOWN_CIRCLE = {"id": "core", "name": "Core", "agents": ["Ada"], "members": {"name": "Core", "agents": ["Ada"], "people": ["p1"], "circles": []}, "waits": True,
                "tasks": [{"task": "work/t1", "agent": "Ada", "what": "Locks", "status": "running"}], "lessons": [], "scripts": [{"note": NOTE, "script": "tools/a.py", "purpose": "Counts", "owner": "Ada"}]}
SHOWN_PROPOSAL = {"note": NOTE, "commit": "c" * 40, "why": "used by Ada (Core) and Bo (Store)", "name": "one", "author": "Ada", "at": 7, "evidence": "run 12", "applies": "repo:ada/app area:src", "level": "circle", "text": "Wait", "withheld": "", "held": [], "hidden": "", "released": False}
ZWSP, RLO, STOPWATCH = chr(0x200B), chr(0x202E), chr(0x23F1) + chr(0xFE0F)


class CirclesCase(NotesCase):
    def write_note(self, name: str, text: str) -> str:
        """Returns:
            The path of the note below the home, once the history holds it.
        """
        note = f"{FOLDER}/{name}"
        (self.home / note).write_text(text, encoding="utf-8")
        self.script("history.py", "run")
        return note

    def script(self, name: str, *args: str) -> str:
        done = self.script_ended(name, *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def script_ended(self, name: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(DREAM / name), *args], env={"HOME": str(self.home), "PATH": os.environ["PATH"]}, cwd=self.home, capture_output=True, text=True, check=False, timeout=60)

    def signed_and_run(self, *changes: list[str]) -> list[dict]:
        done = []
        for argv in changes:
            self.change(argv)
            done.append(self.run_notes_runner(*self.flags()))
        return done

    def view(self) -> dict:
        return self.read("/api/circles")

    def refused(self, argv: list[str], reason: str) -> None:
        items = [{"kind": "notes", "argv": argv}]
        for path, body in (("/api/sign", {"items": items}), ("/api/notes", {"items": items, "proof": {}})):
            status, _, answer = self.post_json(path, body, self.guard(self.host))
            self.assertEqual(status, 400, answer)
            self.assertIn(reason, answer.decode() if isinstance(answer, bytes) else str(answer))

    def commit_of(self, note: str) -> str:
        return self.script("history.py", "log", str(self.home / note)).split("  ")[0]


class TestCircles(CirclesCase):
    def test_the_operator_makes_a_circle_puts_agents_in_and_takes_them_out_each_change_signed(self):
        self.assertEqual([row["id"] for row in self.view()["first"]], [key for key, _ in hub_circles.FIRST])
        jobs = self.signed_and_run(CORE, [*STORE, "--agent", "Ada"])
        self.assertEqual([job["status"] for job in jobs], ["done", "done"], jobs)
        view = self.view()
        self.assertEqual({row["id"]: (row["agents"], row["waits"]) for row in view["circles"]}, {"core": (["Ada"], False), "store": (["Ada", "Bo"], False)})
        self.assertEqual(view["first"], [])
        self.change(STORE)
        self.assertEqual([(row["id"], row["waits"]) for row in self.view()["circles"]], [("core", False), ("store", True)])
        self.run_notes_runner(*self.flags())
        self.assertEqual([row["agents"] for row in self.view()["circles"]], [["Ada"], ["Bo"]])
        self.assertEqual(json.loads((self.kept / "memory-circles.json").read_text(encoding="utf-8"))["store"], {"name": "Store", "agents": ["Bo"], "people": [], "circles": []})
        self.signed_and_run(["drop", "store"])
        self.assertEqual([row["id"] for row in self.view()["circles"]], ["core"])

    def test_a_change_without_the_passkey_stores_nothing(self):
        items = [{"kind": "notes", "argv": CORE}]
        for proof in ({}, self.signed([{"kind": "notes", "argv": STORE}], self.pin())):
            status, _, _ = self.post_json("/api/notes", {"items": items, "proof": proof}, self.guard(self.host))
            self.assertEqual(status, 400)
        self.assertEqual((self.view()["circles"], self.httpd.hub.jobs.listed()), ([], []))
        note = self.write_note("one.md", head("one", "Wait for the lock", circle="core"))
        released = [{"kind": "notes", "argv": ["release", self.commit_of(note), note, "all"]}]
        self.assertEqual(self.post_json("/api/notes", {"items": released, "proof": {}}, self.guard(self.host))[0], 400)
        self.assertEqual((self.view()["released"], self.httpd.hub.jobs.listed()), ([], []))

    def test_a_circle_holds_agents_people_and_circles_and_never_itself(self):
        self.change(CORE)
        self.change(["circle", "all-of-us", "--name", "All of us", "--agent", "Cy", "--person", "p1", "--circle", "core"])
        (whole, core) = self.view()["circles"]
        self.assertEqual((whole["agents"], whole["members"]), (["Ada", "Cy"], {"name": "All of us", "agents": ["Cy"], "people": ["p1"], "circles": ["core"]}))
        self.assertEqual(core["agents"], ["Ada"])
        self.refused([*CORE, "--circle", "all-of-us"], "would hold itself")
        self.refused([*CORE, "--circle", "core"], "would hold itself")
        self.refused([*CORE, "--circle", "nowhere"], "there is no circle nowhere")
        self.refused(["drop", "core"], "circle core is part of circle all-of-us")

    def test_a_signature_another_one_overtook_after_its_check_writes_none_of_its_circles(self):
        self.change(CORE)
        self.change([*STORE, "--circle", "core"])
        jobs = len(self.httpd.hub.jobs.listed())
        items = [{"kind": "notes", "argv": argv} for argv in (["circle", "third", "--name", "Third"], [*CORE, "--circle", "store"])]
        with unittest.mock.patch.object(type(self.httpd.hub), "circle_changes"):
            status, _, answer = self.post_json("/api/notes", {"items": items, "proof": self.signed(items, self.pin())}, self.guard(self.host))
        self.assertEqual(status, 400, answer)
        self.assertIn("would hold itself", str(answer))
        self.assertEqual({row["id"]: row["members"]["circles"] for row in self.view()["circles"]}, {"core": [], "store": ["core"]})
        self.assertEqual(len(self.httpd.hub.jobs.listed()), jobs)

    def test_a_history_git_cannot_read_and_a_ledger_of_another_shape_leave_the_circles_on_the_page(self):
        self.signed_and_run(CORE)
        self.write_note("one.md", "x\n")
        shutil.rmtree(self.kept / "memory-history.git" / "objects")
        for problem in ("ChildProcessError", "LookupError"):
            with self.subTest(problem=problem):
                view = self.view()
                self.assertEqual([row["id"] for row in view["circles"]], ["core"])
                self.assertIn(f"cannot be read, {problem}", view["problem"])
            (self.kept / "memory-circles.json").write_text("[1]", encoding="utf-8")

    def test_the_ninth_level_of_circles_is_refused(self):
        self.change(["circle", "c1", "--name", "C1"])
        for level in range(2, hub_circles.DEEPEST + 1):
            self.change(["circle", f"c{level}", "--name", f"C{level}", "--circle", f"c{level - 1}"])
        self.refused(["circle", "c9", "--name", "C9", "--circle", "c8"], "nest at most 8 deep")

    def test_circles_that_hold_all_circles_below_them_are_checked_once_each(self):
        class Asked(dict):
            count = 0

            def __getitem__(self, name: str) -> dict:
                self.count += 1
                return super().__getitem__(name)

        circles = Asked({f"c{level}-{at}": {"circles": [f"c{level - 1}-{inner}" for inner in range(5)] if level else []} for level in range(hub_circles.DEEPEST) for at in range(5)})
        hub_circles.check_nesting(circles)
        self.assertEqual(circles.count, len(circles))

    def test_a_circle_that_is_removed_is_told_until_the_laptop_took_the_change(self):
        self.signed_and_run(CORE)
        self.change(["drop", "core"])
        self.assertEqual((self.view()["circles"], self.view()["leaving"]), ([], ["Core"]))
        self.run_notes_runner(*self.flags())
        self.assertEqual(self.view()["leaving"], [])

    def test_only_a_circle_a_release_and_a_switch_of_their_shape_pass(self):
        commit = "a" * 40
        good = (CORE, ["circle", "x", "--name", "X"], ["drop", "core"], ["release", commit, NOTE, "all"], ["release", commit, NOTE, "repository", SLUG], ["recall", NOTE], ["handing", "on"])
        for argv in good:
            with self.subTest(argv=argv):
                self.assertEqual(notes.notes_argv(argv), argv)
        bad = (
            ["circle"], ["circle", "Core", "--name", "Core"], ["circle", "core"], ["circle", "core", "--name", ""], ["circle", "core", "--name", "--agent"], [*CORE, "--agent"], [*CORE, "--agent", "Ada"], [*CORE, "--agent", "-x"],
            [*CORE, "--agent", "a\nb"], [*CORE, "--circle", "b", "--agent", "Bo"], [*CORE, "--rights", "all"], ["drop", "../x"], ["release", commit, NOTE], ["release", "HEAD", NOTE, "all"], ["release", commit, ".bashrc", "all"],
            ["release", commit, NOTE, "all", SLUG], ["release", commit, NOTE, "repository"], ["release", commit, NOTE, "repository", "../../x"], ["release", commit, NOTE, "repository", "--x/y"], ["recall"], ["recall", ".bashrc"], ["handing", "maybe"], ["handing"],
        )
        for argv in bad:
            with self.subTest(argv=argv):
                self.assertRaises(signing.Refused, notes.notes_argv, argv)

    def test_the_page_names_every_open_task_of_the_members_and_every_script_with_purpose_and_owner(self):
        self.signed_and_run(CORE, ["circle", "wide", "--name", "Wide", "--circle", "core"])
        rows = {f"work/t{number}": {"title": f"Task {number}", "worker": "Ada session", "status": "running", "roles": {}} for number in range(14)}
        rows |= {"work/accountable": {"title": "Hers", "worker": "Bo", "status": "queued", "roles": {"Ada": "A"}}, "work/ended": {"title": "Gone", "worker": "Ada", "status": "done", "roles": {}}, "work/other": {"title": "His", "worker": "Bo", "status": "running", "roles": {"Ada": "I"}}}
        self.write_council({"rasci.json": rows, "work/claimed/claim.json": {"office": "work/claimed", "session": "s1", "runtime": "claude", "name": "Ada", "since": "2026-12-29T08:00:00+00:00", "beat": time.time(), "work": "locks"}})
        for number in range(3):
            self.write_note(f"tool-{number}.md", head(f"tool-{number}", f"Counts {number}", circle="core", script=f"tools/{number}.py", by="Ada"))
        self.write_note("lesson.md", head("lesson", "Wait for the lock", circle="core"))
        core, wide = self.view()["circles"]
        self.assertEqual({row["task"] for row in core["tasks"]}, {f"work/t{number}" for number in range(14)} | {"work/accountable", "work/claimed"})
        self.assertEqual([(row["script"], row["purpose"], row["owner"]) for row in core["scripts"]], [(f"tools/{number}.py", f"Counts {number}", "Ada") for number in range(3)])
        self.assertEqual([row["name"] for row in core["lessons"]], ["lesson"])
        self.assertEqual((len(wide["tasks"]), wide["scripts"]), (len(core["tasks"]), []))

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_data_page_names_the_columns_it_shows_of_every_table_with_people_in_it(self):
        declared = probe({}, "", DECLARED)
        tables = {f"people/{table}": page["columns"] for table, page in self.read("/api/data?db=people")["tables"].items()}
        shown = {table: names for table, names in declared["tables"].items() if table.startswith("people/")}
        self.assertEqual(misfits(shown, tables, declared["keys"]), {})


class TestClimb(CirclesCase):
    def setUp(self):
        super().setUp()
        self.signed_and_run(CORE, STORE)

    def used(self, note: str, *agents: str) -> None:
        for agent in agents:
            self.script("hand.py", "used", str(self.home / note), "--agent", agent)

    def asked(self) -> list[str]:
        return [row["note"].rpartition("/")[2] for row in self.view()["climb"]]

    def test_the_card_shows_text_origin_evidence_and_the_leak_check_of_a_note_two_circles_used(self):
        note = self.write_note("one.md", head("one", "Wait for the lock", circle="core", evidence="run 12"))
        self.used(note, "Ada", "Cy")
        self.assertEqual(self.asked(), [])
        self.used(note, "Bo")
        (row,) = self.view()["climb"]
        self.assertEqual({key: row[key] for key in ("why", "author", "evidence", "held", "withheld", "level", "released", "commit")},
                         {"why": "used by Ada (Core) and Bo (Store)", "author": "unknown", "evidence": "run 12", "held": [], "withheld": "", "level": "circle", "released": False, "commit": self.commit_of(note)})
        self.assertIn("Wait for the lock.", row["text"])

    def test_two_agents_who_wrote_down_the_same_are_a_reason_and_one_agent_is_none(self):
        said = "The runner waits for the lock of the queue before it starts the next job of the same kind"
        self.write_note("ada.md", head("ada", said, by="Ada"))
        self.write_note("ada-again.md", head("ada-again", said, by="Ada"))
        self.write_note("bread.md", head("bread", "Bread rises for two hours in a warm kitchen before it goes into the oven", by="Bo"))
        self.assertEqual(self.asked(), [])
        self.write_note("bo.md", head("bo", f"{said}, always", by="Bo"))
        (row,) = self.view()["climb"]
        self.assertIn("ada and bo wrote down the same", row["why"])

    def test_a_day_has_one_card_and_a_text_without_a_tick_is_not_asked_for_again(self):
        first, second = (self.write_note(f"{name}.md", head(name, f"About {name}", circle="core")) for name in ("one", "two"))
        self.used(first, "Ada", "Bo")
        self.assertEqual(self.asked(), ["one.md"])
        self.used(second, "Ada", "Bo")
        self.assertEqual(self.asked(), ["one.md"])
        with unittest.mock.patch.object(hub_circles.time, "strftime", return_value="2099-01-01"):
            self.assertEqual(self.asked(), ["two.md"])
        self.write_note("one.md", head("one", "About one, and more", circle="core"))
        self.used(first, "Ada", "Bo")
        with unittest.mock.patch.object(hub_circles.time, "strftime", return_value="2099-01-02"):
            self.assertEqual(self.asked(), ["one.md"])

    def test_a_note_with_a_finding_shows_it_without_its_text_and_cannot_be_released(self):
        note = self.write_note("one.md", head("one", "Wait for the lock", circle="core") + f"token {SECRET}\n")
        self.used(note, "Ada", "Bo")
        view = self.view()
        self.assertEqual(view["climb"][0]["held"], [{"line": 8, "name": "token-prefix"}])
        self.assertNotIn(SECRET, json.dumps(view))
        self.refused(["release", self.commit_of(note), note, "all"], "the leak check finds token-prefix in line 8")
        self.assertEqual(self.view()["released"], [])

    def test_a_text_with_a_sign_that_hides_or_reorders_it_is_released_neither_by_the_hub_nor_on_the_laptop(self):
        for name, sign in (("zero", ZWSP), ("bidi", RLO)):
            with self.subTest(name=name):
                note = self.write_note(f"{name}.md", head(name, f"Wait{sign} for the lock", circle="core"))
                self.used(note, "Ada", "Bo")
                release = ["release", self.commit_of(note), note, "all"]
                self.refused(release, f"U+{ord(sign):04X}")
                done = self.script_ended("circles.py", *release)
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn(f"holds U+{ord(sign):04X}", done.stderr)
        view = self.view()
        self.assertEqual((len(view["climb"]), [row for row in view["climb"] if "U+20" not in row["hidden"]], view["released"]), (2, [], []))

    def test_windows_line_ends_and_a_no_break_space_are_refused_with_their_line(self):
        for name, text, sign, line in (("ends", "Wait\r\nfor the lock\r\n", "\r", 8), ("space", f"Wait\nfor{chr(0xA0)}the lock\n", chr(0xA0), 9)):
            with self.subTest(name=name):
                note = self.write_note(f"{name}.md", head(name, "Locks", circle="core") + text)
                self.used(note, "Ada", "Bo")
                self.assertEqual((self.home / note).read_bytes().decode().split("\n")[line - 1].count(sign), 1)
                release = ["release", self.commit_of(note), note, "all"]
                self.refused(release, f"U+{ord(sign):04X}")
                self.refused(release, f"(line {line})")
                self.assertIn(f"holds U+{ord(sign):04X} in line {line},", self.script_ended("circles.py", *release).stderr)

    def test_an_emoji_a_prompt_draws_as_itself_keeps_no_text_from_its_release(self):
        note = self.write_note("one.md", head("one", f"{STOPWATCH} Wait\tfor the lock", circle="core"))
        (job,) = self.signed_and_run(["release", self.commit_of(note), note, "all"])
        self.assertEqual(job["status"], "done", job)
        self.assertEqual([row["note"] for row in self.view()["released"]], [note])

    def test_a_secret_in_a_field_of_a_note_is_shown_nowhere(self):
        fields = {"evidence": f'password = "{QUOTED}"', "applies": SECRET, "by": SECRET}
        for name, more in (("climbs", {}), ("lesson", {}), ("script", {"script": SECRET})):
            note = self.write_note(f"{name}.md", head(name, SECRET, circle="core", **fields, **more))
            self.used(note, "Ada", "Bo")
        view = self.view()
        self.assertEqual([secret for secret in (SECRET, QUOTED) if secret in json.dumps(view)], [])
        self.assertEqual((len(view["climb"]), len(view["circles"][0]["lessons"]), len(view["circles"][0]["scripts"])), (3, 2, 1))
        self.assertEqual(view["climb"][0]["held"][0]["name"], "token-prefix")

    def test_a_card_whose_text_is_lost_with_the_history_leaves_the_page_whole(self):
        note = self.write_note("one.md", head("one", "Wait for the lock", circle="core"))
        self.used(note, "Ada", "Bo")
        self.assertEqual(self.asked(), ["one.md"])
        shutil.rmtree(self.kept / "memory-history.git")
        self.write_note("other.md", "x\n")
        self.assertEqual((self.asked(), self.view()["problem"]), ([], ""))

    def test_two_notes_with_the_same_head_and_another_text_are_no_reason(self):
        same = {"circle": "core", "applies": "path:src/app/radio/listener.py area:src/app/radio repo:ada/app", "evidence": "the run of the nightly suite on the second machine was green three times"}
        for agent, said in (("Ada", "Close the socket"), ("Bo", "Never retry twice")):
            self.write_note(f"{agent.lower()}.md", head("rule", said, by=agent, **same))
        self.assertEqual(self.asked(), [])

    def test_a_signed_release_counts_on_the_laptop_and_a_recall_takes_it_back(self):
        note = self.write_note("one.md", head("one", "Wait for the lock", circle="core"))
        self.used(note, "Ada", "Bo")
        self.asked()
        self.signed_and_run(["release", self.commit_of(note), note, "repository", SLUG])
        view = self.view()
        self.assertEqual(([{key: row[key] for key in ("note", "level", "repository", "changed")} for row in view["released"]], view["climb"][0]["released"]), ([{"note": note, "level": "repository", "repository": SLUG, "changed": False}], True))
        self.write_note("one.md", head("one", "Wait no longer", circle="core"))
        self.assertTrue(self.view()["released"][0]["changed"])
        self.signed_and_run(["recall", note])
        self.assertEqual(self.view()["released"], [])


class TestWholeWay(CirclesCase):
    TASK = "work/lane"

    def pack(self, *more: str) -> str:
        """Returns:
            What brief.py prints for a lane, a cloud one without more.
        """
        env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "AGENTS_COUNCIL_ROOT": str(self.council)}
        done = subprocess.run([sys.executable, "-I", str(SKILLS / "kvb-org-parallel" / "scripts" / "brief.py"), self.TASK, "--class", "judgement", "--harness", "claude-code", "--repo", SLUG, "--commit", "fd7837f", "--files", "src/radio.py",
                               "--claims", "c", "--memory", str(self.home / FOLDER), *more], env=env, cwd=self.home, capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def lane_of(self, worker: str) -> None:
        self.write_council({"rasci.json": {self.TASK: {"objective": "o", "branch": "b", "base": "main", "key_results": [{"text": "k"}], "roles": {"Ada": "A"}, "status": "running", "worker": worker}}})

    def test_a_note_used_in_two_circles_and_released_reaches_a_third_agent_and_a_cloud_pack(self):
        self.lane_of("Ada")
        self.signed_and_run(CORE, STORE, ["handing", "on"])
        app = self.home / "app"
        (app / "src").mkdir(parents=True)
        (app / "src" / "radio.py").write_text("one\n", encoding="utf-8")
        subprocess.run(["git", "init", "--quiet"], cwd=app, check=True)
        subprocess.run(["git", "remote", "add", "origin", f"https://git.example/{SLUG}"], cwd=app, check=True)
        note = self.write_note("one.md", head("one", "Close the socket", applies="path:src/radio.py", level="circle", circle="core", by="Ada"))

        def handed(agent: str) -> str:
            return self.script("hand.py", "file", str(app / "src" / "radio.py"), "--agent", agent)

        self.assertIn("Close the socket", handed("Ada"))
        self.assertEqual((handed("Bo"), handed("Cy")), ("", ""))
        self.script("hand.py", "used", str(self.home / note), "--agent", "Ada")
        self.script("hand.py", "used", str(self.home / note), "--agent", "Bo")
        (row,) = self.view()["climb"]
        self.assertNotIn("Close the socket", self.pack())
        local = ("--scratch", "/scratch", "--logs", "/logs")
        self.assertIn("Close the socket", self.pack(*local))
        self.lane_of("Ada; wave 2")
        self.assertIn("Close the socket", self.pack(*local))
        self.lane_of("Bo")
        self.assertNotIn("Close the socket", self.pack(*local))
        self.signed_and_run(["release", row["commit"], row["note"], "repository", SLUG])
        self.assertIn("[repository · Ada · ", handed("Cy"))
        self.write_note("one.md", head("one", "Not checked by anybody", applies="path:src/radio.py", level="all", circle="core", by="Ada"))
        for more in ((), local):
            self.assertIn("Close the socket", self.pack(*more))
            self.assertNotIn("Not checked by anybody", self.pack(*more))
        self.lane_of("Ada")
        self.assertIn("Not checked by anybody", self.pack(*local))
        self.signed_and_run(["recall", note])
        self.assertNotIn("Close the socket", self.pack())
        self.assertEqual(handed("Cy"), "")


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPage(unittest.TestCase):
    def page(self, press: list[tuple[str, str]], typed: str = "", more: dict | None = None, **view: object) -> dict:
        """Args:
            press: the (attribute, value) of each thing pressed, in order;
                "next" draws the page again with "then" of more.
            typed: what stands in the fields of a pressed form.
            more: "then" with what differs in the answer of a later day,
                "refused" when the hub takes no signed change.
            view: what differs in the answer of /api/circles.
        """
        answer = {"circles": [SHOWN_CIRCLE], "leaving": [], "first": [], "handing": False, "agents": ["Ada", "Bo"], "people": [{"id": "p1", "name": "Kim"}], "climb": [SHOWN_PROPOSAL], "released": [], "problem": "", **view}
        probe = DOM_STUB + (REPO_ROOT / "tests" / "fixtures" / "circles" / "page.js").read_text(encoding="utf-8")
        done = subprocess.run(["node", "-e", probe, str(REPO_ROOT / "orchestrator" / "templates"), json.dumps({"view": answer, "press": press, "type": typed, "then": {}, "refused": False, **(more or {})})], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        found = json.loads(done.stdout)
        self.assertTrue(all(entry["same"] for entry in found["signed"]))
        for entry in found["signed"]:
            self.assertEqual([notes.notes_argv(argv) for argv in entry["argvs"]], entry["argvs"])
        return found

    def test_each_move_of_a_member_signs_exactly_the_circle_it_leaves_behind(self):
        circle = ["circle", "core", "--name", "Core"]
        seen = self.page([("data-out", "Ada"), ("data-out", "p1"), ("data-join", "core"), ("data-drop", "core")], "Bo")
        self.assertEqual([entry["argvs"] for entry in seen["signed"]], [[[*circle, "--person", "p1"]], [[*circle, "--agent", "Ada"]], [[*circle, "--agent", "Ada", "--agent", "Bo", "--person", "p1"]], [["drop", "core"]]])
        self.assertEqual([entry["label"] for entry in seen["signed"]], ["Take Ada out of Core", "Take Kim out of Core", "Put Bo into Core", "Remove the circle Core"])
        self.assertIn("waits for the laptop", seen["data-circle"][0])
        self.assertEqual((seen["data-task"], seen["data-script"]), (["Ada: work/t1 Locks"], ["tools/a.py Counts of Ada"]))

    def test_the_first_circles_are_made_under_one_signature_and_a_new_one_gets_its_id_from_its_name(self):
        first = [{"id": key, "name": name} for key, name in hub_circles.FIRST]
        seen = self.page([("data-first", "6"), ("data-new", "")], "Crème & more", circles=[], first=first)
        self.assertEqual([len(entry["argvs"]) for entry in seen["signed"]], [6, 1])
        self.assertEqual(seen["signed"][1]["argvs"], [["circle", "creme-more", "--name", "Crème & more"]])

    def test_a_tick_releases_exactly_that_text_and_a_finding_cannot_be_ticked(self):
        held = {**SHOWN_PROPOSAL, "note": NOTE.replace("trip", "leaky"), "held": [{"line": 8, "name": "token-prefix"}], "released": False}
        seen = self.page([("data-release", ""), ("data-tick", NOTE), ("data-release", "")], climb=[SHOWN_PROPOSAL, held])
        self.assertEqual([entry["argvs"] for entry in seen["signed"]], [[["release", "c" * 40, NOTE, "repository", "ada/app"]]])
        self.assertEqual((seen["locked"], seen["data-leaks"]), ([False, True], ["The leak check finds nothing.", "The leak check finds token-prefix in line 8. It cannot be released."]))
        self.assertIn("used by Ada (Core) and Bo (Store). Written by Ada, t7. Evidence: run 12.", seen["data-climb"][0])

    def test_a_character_that_hides_or_reorders_text_is_marked_and_its_note_cannot_be_ticked(self):
        why = "text must hold no invisible character such as U+200B"
        row = {**SHOWN_PROPOSAL, "name": f"one{RLO}", "why": f"used{ZWSP}", "author": f"Ada{RLO}", "evidence": f"run{ZWSP}", "text": f"Wait{RLO}\nlonger{ZWSP}", "hidden": why}
        seen = self.page([], climb=[row])
        self.assertEqual((seen["locked"], seen["data-leaks"]), ([True], [f"The leak check finds nothing. The {why}. It cannot be released."]))
        for shown in ("one⟨U+202E⟩", "used⟨U+200B⟩. Written by Ada⟨U+202E⟩", "Evidence: run⟨U+200B⟩.", "Wait⟨U+202E⟩\nlonger⟨U+200B⟩"):
            self.assertIn(shown, seen["data-climb"][0])
        self.assertFalse({ZWSP, RLO} & set(seen["data-climb"][0]))

    def test_a_tick_counts_for_the_text_it_was_set_for_and_ends_with_the_signature(self):
        later = {**SHOWN_PROPOSAL, "commit": "d" * 40, "text": "Wait no longer"}
        seen = self.page([("data-tick", NOTE), ("next", ""), ("data-release", ""), ("data-tick", NOTE), ("data-release", ""), ("data-release", "")], more={"then": {"climb": [later]}})
        self.assertEqual([entry["argvs"] for entry in seen["signed"]], [[["release", "d" * 40, NOTE, "repository", "ada/app"]]])

    def test_a_release_the_hub_refuses_keeps_the_ticks(self):
        seen = self.page([("data-tick", NOTE), ("data-release", ""), ("data-release", "")], more={"refused": True})
        self.assertEqual(len(seen["signed"]), 2)

    def test_a_circle_the_laptop_still_has_is_named(self):
        self.assertIn("Core", self.page([], circles=[], leaving=["Core"])["data-leaving"][0])
        self.assertEqual(self.page([])["data-leaving"], [])

    def test_a_release_is_taken_back_and_the_switch_says_what_it_does(self):
        released = [{"note": NOTE, "level": "all", "repository": "", "at": 7, "changed": True}]
        seen = self.page([("data-recall", NOTE), ("data-turn", "on")], climb=[], released=released)
        self.assertEqual([entry["argvs"] for entry in seen["signed"]], [[["recall", NOTE]], [["handing", "on"]]])
        self.assertIn("the note changed since", seen["data-released"][0])
        self.assertEqual(len(seen["data-no-climb"]), 1)
        self.assertIn("No agent is handed notes by itself", seen["data-handing"][0])


if __name__ == "__main__":
    unittest.main()
