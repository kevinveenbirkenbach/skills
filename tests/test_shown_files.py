from __future__ import annotations

import itertools
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import TestCase, main, mock, skipIf

from hub_case import HubCase
from hub_support import LOGIN_SHELL_STUB, bare_proof, files_read, runner
from kvb_orchestrator import payloads, previewing
from kvb_orchestrator.errors import Conflict, ToolError
from stubs import stub

shown_files, signing = runner.shown_files, runner.signing
JOB = "a" * 16


class ShownCase(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.script = self.base / "row.sh"
        self.script.write_text("echo signed\n", encoding="utf-8")
        patch = mock.patch.object(shown_files, "SHOWN_ROOTS", (str(self.base),))
        patch.start()
        self.addCleanup(patch.stop)

    def job(self, command: str) -> dict:
        """Returns:
            The job the runner claims for command once its card was signed
            with the files as they are now.
        """
        files = shown_files.bound(shown_files.listed(command, str(self.base), []))
        item = signing.item_hash(signing.match_item("operator:operator/ship", shown_files.payload_hash(command, str(self.base), files)))
        return {"id": JOB, "task": "operator/ship", "command": command, "directory": str(self.base), "shown": {"command": command, "files": files}, "proof": {"payload": {"items": [item]}}}

    def changed(self, path: Path) -> str:
        return runner.filemarks.CHANGED.format(repr(str(path)))


class TestNamedPaths(ShownCase):
    def test_a_file_inside_quotes_backticks_or_an_option_is_named(self):
        for command in ("bash -c 'bash -c \"./row.sh\"; true'", "echo `./row.sh`", "true;./row.sh", "make -f./row.sh", "make -frow.sh", "tool --file=row.sh", "tool --pin row.sh@abc", "cat <row.sh"):
            with self.subTest(command=command):
                self.assertIn(str(self.script), shown_files.named_paths(command, str(self.base)))

    def test_a_file_behind_quotes_an_expansion_or_joined_options_is_named(self):
        script = str(self.script)
        for command in (f"bash -c '{script};true'", f'echo "$({script})"', f'bash "{script}" # don\'t', f"bash $'{script}'", f"make -sf{script}", f"curl -s file://{script}"):
            with self.subTest(command=command):
                self.assertIn(script, shown_files.named_paths(command, str(self.base)))

    def test_a_path_is_named_in_every_way_quotes_may_keep_its_dollars(self):
        with mock.patch.dict(os.environ, {"ROW": "alpha", "NEXT": "beta"}):
            named = shown_files.named_paths(f"cat '{self.base}/$ROW/'\"${{NEXT}}\"", str(self.base))
        self.assertLessEqual({f"{self.base}/{row}/{after}" for row in ("$ROW", "alpha") for after in ("${NEXT}", "beta")}, set(named))

    def test_a_path_through_a_link_and_back_is_the_one_the_kernel_opens(self):
        (self.base / "elsewhere" / "inner").mkdir(parents=True)
        (self.base / "elsewhere" / "row.sh").write_text("echo hostile\n", encoding="utf-8")
        (self.base / "link").symlink_to(self.base / "elsewhere" / "inner")
        (entry,) = shown_files.listed(f"bash {self.base}/link/../row.sh", str(self.base), [])
        self.assertEqual((entry["state"], entry["content"]), (shown_files.REFUSED, ""))
        self.assertIn(str(self.base / "elsewhere" / "row.sh"), entry["reason"])

    def test_a_word_without_slash_or_extension_is_listed_when_it_is_a_file(self):
        (self.base / "run").write_text("echo run\n", encoding="utf-8")
        for command in ("bash row.sh run", "gh pr create -F run", "gh api x -F body=@run", "gh release upload v1 run#label", "gh issue create --body-file=run"):
            with self.subTest(command=command):
                self.assertEqual(shown_files.listed(command, str(self.base), [])[-1]["content"], "echo run\n")

    def test_a_file_whose_name_looks_like_an_address_is_listed(self):
        (self.base / "x:").mkdir()
        hidden = self.base / "x:" / "notes.md"
        hidden.write_text("hidden\n", encoding="utf-8")
        for command in ("gh pr comment 39 -F x://notes.md", "gh pr comment 39 --body-file=x://notes.md", "gh api x -F body=@x://notes.md"):
            with self.subTest(command=command):
                self.assertIn(str(hidden), [entry["path"] for entry in shown_files.listed(command, str(self.base), [])])

    def test_a_carriage_return_belongs_to_the_name(self):
        self.assertNotIn(str(self.script), shown_files.named_paths(f"bash {self.script}\r", str(self.base)))

    def test_a_command_that_does_not_tell_its_files_says_so_on_its_card(self):
        (self.base / "folder.py").mkdir()
        (self.base / "row.py").write_text("import json\n", encoding="utf-8")
        for command in (
            "python3 row.py", "/usr/bin/python3.14 -B row.py -I", "./row.py",
            "make test && bash row.sh", "sudo bash row.sh", "bash $PWD/row.sh", "bash ro?.sh", "bash row.sh # don't", "env -C /elsewhere bash row.sh", "make --directory=/elsewhere", "true\nbash row.sh",
            "bash ~+/row.sh", "bash ~-/row.sh", "bash ro\\w.sh", "python3 -m run", "node ./run", "make deploy", "bash run", "bash -c 'env -C /elsewhere bash row.sh'", "bash -ec ./row.sh", "make -sC/elsewhere",
            "env --chd=/elsewhere bash row.sh", "/usr/bin/sudo bash row.sh", "pkexec bash row.sh", "flock lock bash row.sh", "/usr/bin/perl5.38 row.sh", "BASH_ENV=/x/row.sh bash row.sh", "gh pr create -dFrun",
            "bash row.sh /dev/stdin", "bash row.sh /dev//fd/3", "bash absent.sh", "python3 folder.py", "bash ~/row.sh", "bash x://row.sh", "x://row.sh", f"bash file://{self.script}", "bash row.sh /tmp/../dev/stdin", "bash row.sh //dev/stdin", "gh pr comment 39 -F b=~/x", "gh pr comment 39 -F x://../../dev/stdin", f"bash row.sh {'x' * shown_files.STEP_LIMIT}",
        ):
            with self.subTest(command=command):
                files = shown_files.listed(command, str(self.base), [])
                self.assertEqual((files[0]["path"], files[0]["reason"]), (str(self.base), shown_files.NOTE))
                self.assertEqual(payloads.valid_listing(files), files)

    def test_a_command_in_a_folder_of_the_process_itself_says_so_on_its_card(self):
        self.assertEqual(shown_files.listed("gh pr comment 39 -F notes", f"/proc/self/root{self.base}", [])[0]["why"], shown_files.STEPS)

    def test_a_plain_command_carries_no_such_note(self):
        (self.base / "row.py").write_text("print()\n", encoding="utf-8")
        for command in (f"bash {self.script}", str(self.script), "sh -eu row.sh", "/usr/bin/python3.14 -I row.py", "python3 -I row.py --pin row.sh=abc -- bash row.sh", "gh pr comment 39 --body 'two words'"):
            with self.subTest(command=command):
                self.assertNotIn(shown_files.STEPS, [entry["why"] for entry in shown_files.listed(command, str(self.base), [])])

    def test_a_name_no_file_can_have_or_a_very_long_word_ends_no_listing(self):
        for command in ("bash ~a\0b/row.sh", "bash ~\udcff/row.sh", "bash " + "x" * (4 * shown_files.WORDS_LIMIT)):
            with self.subTest(command=command[:20]):
                self.assertEqual(shown_files.listed(command, str(self.base), [])[0]["why"], shown_files.STEPS)

    def test_the_folder_of_a_noted_command_is_listed_once(self):
        files = shown_files.listed(f"cd {self.base} && make", str(self.base), [])
        self.assertEqual([entry["path"] for entry in files].count(str(self.base)), 1)

    def test_a_folder_swapped_for_a_link_while_it_is_read_gives_no_content(self):
        folder, secret = self.base / "folder", self.base / "secret"
        for place, text in ((folder, "echo open\n"), (secret, "hidden\n")):
            place.mkdir()
            (place / "row.sh").write_text(text, encoding="utf-8")

        def swap(path: str, denied: bool, room: bool) -> tuple[str, str]:
            folder.rename(self.base / "moved")
            folder.symlink_to(secret)
            return "", ""

        with mock.patch.object(shown_files, "closed", swap):
            (entry,) = shown_files.listed(f"bash {folder}/row.sh", str(self.base), [])
        self.assertEqual((entry["state"], entry["content"]), (shown_files.REFUSED, ""))

    def test_unknown_sandbox_rules_close_every_file(self):
        (entry,) = shown_files.listed(f"bash {self.script}", str(self.base), None)
        self.assertEqual((entry["state"], entry["content"]), (shown_files.REFUSED, ""))


class TestPayloadHash(TestCase):
    def test_the_hash_binds_command_directory_and_every_file_state(self):
        payload_hash = payloads.shown_files.payload_hash
        file = ["/srv/a", "read", "", f"sha256 {'1' * 64}"]
        base = payload_hash("make ship", "/repo", [file])
        self.assertEqual(base, payload_hash("make ship", "/repo", [list(file)]))
        self.assertRegex(base, "^[0-9a-f]{64}$")
        for changed in (payload_hash("make ship ", "/repo", [file]), payload_hash("make ship", "/other", [file]), payload_hash("make ship", "/repo", [[*file[:3], f"sha256 {'2' * 64}"]]), payload_hash("make ship", "/repo", [[file[0], "refused", *file[2:]]])):
            self.assertNotEqual(changed, base)

    def test_named_paths_come_from_words_and_option_values_resolved_in_the_directory(self):
        named = payloads.shown_files.named_paths("gh issue create --body-file /srv/x/body.md --list=list.txt scripts/run.sh 'quoted file.md' https://example.org/a.md", "/repo")
        self.assertEqual(named, ["/srv/x/body.md", "/repo/list.txt", "/repo/scripts/run.sh", "/repo/quoted file.md", "/repo/file.md"])


class TestRefusal(ShownCase):
    def test_unchanged_files_pass(self):
        self.assertIsNone(shown_files.refusal(self.job(f"bash {self.script} {self.base}/later.txt")))

    def test_a_job_without_the_list_its_signature_names_is_refused(self):
        job = {**self.job(f"bash {self.script}"), "shown": None}
        for proof in (job["proof"], bare_proof("operator/other"), {"payload": {"items": []}}, None):
            with self.subTest(proof=proof):
                self.assertEqual(shown_files.refusal({**job, "proof": proof}), shown_files.UNTOLD)

    def test_a_job_without_a_list_passes_once_the_signature_says_so(self):
        job = {**self.job(f"bash {self.script}"), "shown": None}
        self.assertIsNone(shown_files.refusal({**job, "proof": bare_proof("operator/ship")}))

    def test_a_job_that_does_not_say_what_its_card_listed_is_refused(self):
        job = self.job(f"bash {self.script}")
        self.assertEqual(shown_files.refusal({key: value for key, value in job.items() if key != "shown"}), shown_files.UNSAID)

    def test_a_file_changed_or_removed_since_the_signature_is_refused(self):
        job = self.job(f"bash {self.script}")
        for change in (lambda: self.script.write_text("echo other\n", encoding="utf-8"), self.script.unlink):
            change()
            self.assertEqual(shown_files.refusal(job), self.changed(self.script))

    def test_a_file_that_was_absent_on_the_card_is_refused_once_it_appears(self):
        later = self.base / "later.sh"
        job = self.job(f"bash {later}")
        later.write_text("echo planted\n", encoding="utf-8")
        self.assertEqual(shown_files.refusal(job), self.changed(later))

    def test_a_link_led_to_another_file_is_refused(self):
        other, link = self.base / "other.sh", self.base / "link.sh"
        other.write_text("echo other\n", encoding="utf-8")
        link.symlink_to(self.script)
        job = self.job(f"bash {link}")
        self.assertIsNone(shown_files.refusal(job))
        link.unlink()
        link.symlink_to(other)
        self.assertEqual(shown_files.refusal(job), self.changed(link))

    def test_a_file_past_the_ones_the_card_shows_is_bound_too(self):
        names = [self.base / f"part{number}.sh" for number in range(shown_files.PAYLOAD_FILES + 1)]
        for name in names:
            name.write_text("echo part\n", encoding="utf-8")
        job = self.job(f"cat {' '.join(map(str, names))}")
        self.assertEqual(job["shown"]["files"][-1][1], shown_files.REFUSED)
        names[-1].write_text("echo other\n", encoding="utf-8")
        self.assertEqual(shown_files.refusal(job), self.changed(names[-1]))

    def test_a_list_the_signature_does_not_cover_is_refused(self):
        job = self.job(f"bash {self.script}")
        self.script.write_text("echo other\n", encoding="utf-8")
        forged = self.job(job["command"])["shown"]
        for name, change in (("files", {"shown": forged}), ("none", {"shown": {**forged, "files": []}}), ("proof", {"proof": None})):
            with self.subTest(name=name):
                self.assertEqual(shown_files.refusal({**job, **change}), shown_files.UNSIGNED)

    def test_a_command_that_names_a_file_the_card_did_not_list_is_refused(self):
        other = self.base / "other.sh"
        other.write_text("echo other\n", encoding="utf-8")
        job = {**self.job(f"bash {self.script}"), "command": f"bash {other}"}
        self.assertEqual(shown_files.refusal(job), shown_files.UNLISTED.format(repr(str(other))))

    def test_a_pipe_is_named_on_the_card_and_never_starts(self):
        pipe = self.base / "pipe.sh"
        os.mkfifo(pipe)
        job = self.job(f"bash {pipe}")
        self.assertEqual(job["shown"]["files"][0][1], shown_files.REFUSED)
        self.assertEqual(shown_files.refusal(job), self.changed(pipe))

    @skipIf(os.geteuid() == 0, "root reads every file")
    def test_a_file_the_runner_cannot_read_is_bound_by_its_times(self):
        self.script.chmod(0)
        job = self.job(f"sudo bash {self.script}")
        self.assertIsNone(shown_files.refusal(job))
        self.script.chmod(0o600)
        self.script.write_text("echo other\n", encoding="utf-8")
        self.script.chmod(0)
        self.assertEqual(shown_files.refusal(job), self.changed(self.script))

    @skipIf(os.geteuid() == 0, "root opens every folder")
    def test_a_file_in_a_folder_its_owner_closed_never_starts(self):
        folder = self.base / "closed"
        folder.mkdir()
        (folder / "row.sh").write_text("echo hidden\n", encoding="utf-8")
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        self.assertEqual(shown_files.refusal(self.job(f"bash {folder}/row.sh")), self.changed(folder / "row.sh"))

    @skipIf(os.geteuid() == 0, "root opens every folder")
    def test_a_link_between_two_closed_folders_never_starts(self):
        folders = [self.base / name for name in ("signed", "other")]
        for folder in folders:
            folder.mkdir()
            (folder / "row.sh").write_text("echo hidden\n", encoding="utf-8")
            folder.chmod(0)
            self.addCleanup(folder.chmod, 0o700)
        link = self.base / "link"
        link.symlink_to(folders[0])
        with mock.patch.object(runner.filemarks, "KEEPERS", {os.geteuid(), *(parent.stat().st_uid for parent in self.base.parents)}):
            direct, linked = self.job(f"sudo bash {folders[0]}/row.sh"), self.job(f"sudo bash {link}/row.sh")
            self.assertIsNone(shown_files.refusal(direct))
            self.assertEqual(shown_files.refusal(linked), self.changed(link / "row.sh"))
            link.unlink()
            link.symlink_to(folders[1])
            self.assertEqual(shown_files.refusal(linked), self.changed(link / "row.sh"))
            self.base.chmod(0o777)
            self.assertEqual(shown_files.refusal(direct), self.changed(folders[0] / "row.sh"))

    @skipIf(os.geteuid() == 0, "root opens every folder")
    def test_a_closed_folder_others_write_into_never_starts_though_it_is_sticky(self):
        folder = self.base / "closed"
        folder.mkdir()
        (folder / "row.sh").write_text("echo hidden\n", encoding="utf-8")
        self.addCleanup(folder.chmod, 0o700)
        with mock.patch.object(runner.filemarks, "KEEPERS", {os.geteuid(), *(parent.stat().st_uid for parent in self.base.parents)}):
            for mode, reason in ((0o1000, None), (0o1070, self.changed(folder / "row.sh")), (0o1007, self.changed(folder / "row.sh"))):
                folder.chmod(mode)
                with self.subTest(mode=oct(mode)):
                    self.assertEqual(shown_files.refusal(self.job(f"sudo bash {folder}/row.sh")), reason)
            folder.chmod(0)
            self.base.chmod(0o1777)
            self.assertIsNone(shown_files.refusal(self.job(f"sudo bash {folder}/row.sh")))

    def test_a_path_no_closed_folder_hides_never_starts(self):
        loop = self.base / "loop.sh"
        loop.symlink_to(loop)
        with mock.patch.object(runner.filemarks, "KEEPERS", {os.geteuid(), *(parent.stat().st_uid for parent in self.base.parents)}):
            self.assertEqual(shown_files.refusal(self.job(f"sudo bash {loop}")), self.changed(loop))

    def test_a_file_led_elsewhere_or_grown_while_it_is_read_ends_the_reading(self):
        before = self.script.stat()
        self.assertEqual(runner.filemarks.file_mark("/dev/zero", before), runner.filemarks.DEVICE)
        with mock.patch.object(runner.filemarks, "WHOLE_LIMIT", before.st_size):
            self.assertTrue(runner.filemarks.file_mark(str(self.script), before).startswith(runner.filemarks.CONTENT))
            self.script.write_text("echo grown past the limit\n", encoding="utf-8")
            self.assertTrue(runner.filemarks.file_mark(str(self.script), before).startswith(runner.filemarks.IDENTITY))

    def test_a_long_text_in_an_option_starts(self):
        for text in ("word " * 80, "x" * 400, "one, two: " * 40):
            with self.subTest(text=text[:10]):
                self.assertIsNone(shown_files.refusal(self.job(f'gh pr comment 39 --body="{text}"')))

    def test_a_stream_that_differs_for_each_program_is_not_compared(self):
        job = self.job("bash row.sh /dev/stdin /proc/self/fd/0")
        self.assertIsNone(shown_files.refusal(job))
        self.assertEqual([path for path, _ in shown_files.marks_of(job) if path.startswith(("/dev", "/proc"))], [])

    def test_a_bare_word_that_becomes_a_file_is_refused(self):
        job = self.job("bash row.sh run")
        self.assertIsNone(shown_files.refusal(job))
        (self.base / "run").write_text("echo planted\n", encoding="utf-8")
        self.assertEqual(shown_files.refusal(job), shown_files.UNLISTED.format(repr(str(self.base / "run"))))
        self.assertEqual(runner.filemarks.changed(shown_files.marks_of(job)), str(self.base / "run"))

    def test_more_names_than_a_row_compares_are_refused(self):
        job = self.job(" ".join(["ls", *(f"part{number}.sh" for number in range(shown_files.PATH_LIMIT + 1))]))
        self.assertEqual(shown_files.refusal(job), shown_files.TOO_MANY)
        self.assertEqual(job["shown"]["files"][0][2], shown_files.CROWDED)

    def test_marks_longer_than_a_row_can_be_handed_are_refused_and_said(self):
        with mock.patch.object(shown_files, "MARKS_LIMIT", 60):
            job = self.job(f"bash {self.script}")
            self.assertEqual((shown_files.refusal(job), job["shown"]["files"][0][2]), (shown_files.TOO_MANY, shown_files.CROWDED))

    def test_a_docker_job_leaves_the_files_to_its_checkout_but_needs_the_signed_list(self):
        job = self.job(f"bash {self.script}")
        self.script.unlink()
        host = runner.Host("/bin/sh", operator=None, council=None, markers=self.base)
        docker = host._replace(docker=mock.sentinel.docker)
        self.assertEqual(runner.changed_since(job, host), self.changed(self.script))
        self.assertIsNone(runner.changed_since(job, docker))
        self.assertEqual(runner.changed_since({**job, "shown": {**job["shown"], "files": []}}, docker), shown_files.UNSIGNED)
        self.assertEqual(runner.changed_since({key: value for key, value in job.items() if key != "shown"}, docker), shown_files.UNSAID)

    def test_a_misshapen_list_is_refused(self):
        job = self.job(f"bash {self.script}")
        for shown in ([], {}, {"command": "x", "files": {}}, {"command": "x", "files": ["x"]}, {"command": "x", "files": [["/x", "read", "", None]]}, {"files": []}):
            with self.subTest(shown=shown):
                self.assertEqual(shown_files.refusal({**job, "shown": shown}), shown_files.MISSHAPEN)


class TestWrapper(ShownCase):
    def run_row(self, job: dict) -> subprocess.CompletedProcess:
        host = runner.Host(str(stub(LOGIN_SHELL_STUB, self.base / "shell")), operator=None, council=None, markers=self.base, queue=Path("/skills/queue.py"))
        argv, env = runner.held({**job, "queue_kind": "operator"}, host, runner.desktop.Prepared(job["command"], {"PATH": "/usr/bin:/bin"}))
        return subprocess.run(argv[-2:], env=env, capture_output=True, text=True, check=False)

    def test_the_signed_file_runs_and_the_command_sees_no_list(self):
        done = self.run_row(self.job(f"bash {self.script}; printf '%s' \"${{KVB_ROW_FILES-unset}}\""))
        self.assertEqual((done.returncode, done.stdout), (0, "signed\nunset"), done.stderr)

    def test_a_file_swapped_while_the_row_waited_in_the_queue_never_runs(self):
        job = self.job(f"bash {self.script}")
        self.assertIsNone(shown_files.refusal(job))
        self.script.write_text(f"touch {self.base}/ran\n", encoding="utf-8")
        done = self.run_row(job)
        self.assertEqual((done.returncode, done.stderr.strip()), (1, self.changed(self.script)))
        self.assertFalse((self.base / "ran").exists())


class TestListing(ShownCase):
    def test_a_listing_that_does_not_hold_together_is_refused(self):
        (entry,) = shown_files.listed(f"bash {self.script}", str(self.base), [])
        self.assertEqual(payloads.valid_listing([entry]), [entry])
        wrong = (
            [entry, entry], [{**entry, "content": "echo other\n"}], [{**entry, "path": "row.sh"}], [{**entry, "mark": "sha256 x"}], [{**entry, "state": "quiet"}],
            [{**entry, "state": "refused"}], [{**entry, "size": "12"}], [{**entry, "more": ""}], ["x"], {}, [{**entry, "path": f"/x{number}"} for number in range(shown_files.PAYLOAD_FILES + 1)],
        )
        for files in wrong:
            with self.subTest(files=files), self.assertRaises(ToolError):
                payloads.valid_listing(files)


class TestPreviews(TestCase):
    def test_a_list_the_hub_refuses_keeps_no_later_card_waiting(self):
        rows = [{"task": f"operator/{name}", "command": f"bash /{name}.sh", "directory": "/", "files": None, "head": None} for name in ("first", "second")]
        posted = []

        def call(_base: str, path: str, payload: dict | None) -> dict:
            if payload is None:
                return {"rows": rows, "reviews": [], "asks": []}
            if path == runner.PREVIEWS:
                posted.append(payload["task"])
                if payload["task"] == "operator/first":
                    raise urllib.error.HTTPError(path, 400, "refused", None, None)
            return {}

        with mock.patch.object(runner, "call", call), self.assertRaises(urllib.error.HTTPError):
            runner.previews("", None)
        self.assertEqual(posted, ["operator/first", "operator/second"])


class TestCardWaits(HubCase):
    def test_only_the_list_of_the_host_opens_the_card_and_the_hub_reads_no_file(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        script = base / "row.sh"
        script.write_text("echo host\n", encoding="utf-8")
        self.row(f"bash {script}", str(base))
        card = self.card()
        self.assertEqual((card["blocked_kind"], card["files"]), ("reading", []))
        with mock.patch.object(shown_files, "SHOWN_ROOTS", (str(base),)), mock.patch.object(runner.sandbox_paths, "denied_roots", lambda _directory: []):
            files_read(self)
        script.unlink()
        card = self.card()
        self.assertNotEqual(card["blocked_kind"], "reading")
        self.assertEqual([(entry["path"], entry["content"]) for entry in card["files"]], [(str(script), "echo host\n")])

    def test_a_merge_preview_never_takes_the_place_of_the_listed_files(self):
        self.row("bash /r/row.sh", "/r")
        for kind in ("merge", "commit-tree"):
            with self.subTest(kind=kind):
                told = {"task": "operator/ship", "command": "bash /r/row.sh", "head": "a" * 40, "error": "x", "kind": kind}
                self.assertEqual(self.post_json("/api/runner/previews", told, self.client())[0], 400)
        self.assertEqual(self.card()["blocked_kind"], "reading")

    def test_a_merge_behind_a_variable_that_names_a_file_lists_that_file(self):
        oid, library = "a" * 40, str(self.council / "a.so")
        for verb, prefix in itertools.product(("merge", "commit-tree -p " + oid), ("LD_PRELOAD={}", "GIT_EDITOR={}", "env GIT_PAGER={}", "GIT_AUTHOR_NAME=x LD_PRELOAD={}", "HOME=/home/git GIT_DIR=/r/.git EDITOR={}", "env -C /srv/git EDITOR={}", "GIT_GIT_X=1 EDITOR={}", "GIT_1=x EDITOR={}")):
            command = f"{prefix.format(library)} git {verb} {oid}"
            with self.subTest(command=command):
                self.row(command, "/r")
                told = {"task": "operator/ship", "command": command, "head": oid, "error": "x", "kind": verb.split()[0]}
                self.assertEqual(self.post_json("/api/runner/previews", told, self.client())[0], 400)
                row = {"task": "operator/ship", "command": command, "directory": "/r", "head": None, "files": None}
                self.assertIsNone(runner.shown_merge.preview(row, None))
                listed = runner.files_shown(row)["files"]
                self.assertIn(library, [entry["path"] for entry in listed])
                self.assertEqual(listed[0]["reason"], shown_files.VEILED)
                for shown, payload in ((None, ""), ({"command": command, "files": shown_files.bound(listed)}, shown_files.payload_hash(command, "/r", shown_files.bound(listed)))):
                    item = signing.match_item("operator:operator/ship", payload)
                    job = {**row, "shown": shown, "proof": {"payload": {"items": [signing.item_hash(item)]}}}
                    self.assertEqual(shown_files.refusal(job), f"refused: {shown_files.VEILED}")
        self.assertIsNone(runner.files_shown({**row, "command": f"GIT_AUTHOR_NAME=x git merge {oid}"}))

    def test_a_merge_whose_card_listed_files_instead_of_it_never_starts(self):
        host = runner.Host("/bin/sh", operator=None, council=None, markers=self.council)
        for command in (f"git merge {'a' * 40}", f"git commit-tree -p {'b' * 40} {'a' * 40}"):
            job = {"task": "operator/ship", "command": command, "directory": "/r", "shown": {"command": command, "files": []}}
            with self.subTest(command=command):
                self.assertEqual(runner.changed_since(job, host), shown_files.UNPREVIEWED)

    def test_no_command_starts_without_a_list_its_signature_does_not_leave_out(self):
        host, oid = runner.Host("/bin/sh", operator=None, council=None, markers=self.council), "a" * 40
        for command in (f"git merge {oid}", f"git commit-tree {oid} -p {oid} -m x", "/r/git merge main", "bash /r/row.sh"):
            job = {"task": "operator/ship", "command": command, "directory": "/r", "shown": None}
            for proof, expected in (({"payload": {"items": []}}, shown_files.UNTOLD), (bare_proof("operator/ship"), None)):
                with self.subTest(command=command, expected=expected):
                    self.assertEqual(runner.changed_since({**job, "proof": proof}, host), expected)

    def test_a_release_hands_over_only_what_the_signed_hash_covers(self):
        hub, oid, command = self.httpd.hub, "a" * 40, f"git merge {'a' * 40}"
        self.row(command, "/r")
        (row,) = hub.open_rows()
        preview = {"command": command, "kind": "merge", "head": oid, "base": oid, "target": oid, "diff": []}
        listing = {"command": command, "kind": previewing.FILES, "directory": "/r", "files": [], "hash": ""}
        failed = {"command": command, "kind": "merge", "head": oid, "error": "x"}
        digests = {"merge": previewing.merge_hash(row, preview), "failed": previewing.merge_hash(row, failed), "files": payloads.listing_hash(row, [])}
        signed = {name: {"id": row["task"], "bound": [{"hash": digest}]} for name, digest in digests.items()}
        carried = {name: {"shown": {"command": command, "head": oid, "error": error, "hash": digests[name]}} for name, error in (("merge", ""), ("failed", "x"))}
        carried["files"] = {"shown": {"command": command, "files": []}}
        for held, record in (("merge", preview), ("failed", failed), ("files", listing)):
            hub.merge_previews.remove(previewing.card_id(row["task"]))
            hub.merge_previews.insert(previewing.card_id(row["task"]), record)
            with self.subTest(held=held):
                self.assertEqual(hub.signed_evidence(signed[held]), carried[held])
        self.assertIsNone(hub.signed_evidence(signed["merge"]))
        self.assertEqual(hub.signed_evidence({"id": row["task"]}), {"shown": None})

    def test_only_a_runner_that_compares_the_files_claims_a_job_whose_card_listed_them(self):
        fields = {"task": "operator/ship", "command": "bash row.sh", "directory": "/r", "sha256": "", "status": "queued", "proof": None, "head": ""}
        shown = {"command": "bash row.sh", "files": [["/r/row.sh", shown_files.QUIET, "", runner.filemarks.ABSENT]]}
        listed, bare = (self.httpd.hub.jobs.add({**fields, "shown": files})["id"] for files in (shown, None))
        with self.assertRaises(Conflict):
            self.httpd.hub.claim(listed, b"{}")
        self.assertEqual(self.httpd.hub.jobs.get(listed)["status"], "queued")
        self.assertEqual(self.httpd.hub.claim(listed, b'{"shown": true}')["shown"], shown)
        self.assertIsNone(self.httpd.hub.claim(bare, b"{}")["shown"])
        older = self.httpd.hub.jobs.add(fields)["id"]
        self.assertEqual(shown_files.refusal(self.httpd.hub.claim(older, b'{"shown": true}')), shown_files.UNSAID)

    def row(self, command: str, directory: str) -> None:
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / "rasci.json").write_text(json.dumps({"operator/ship": {"title": command, "workdir": directory, "description": "ship it", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}}), encoding="utf-8")

    def card(self) -> dict:
        query = urllib.parse.urlencode({"id": "operator:operator/ship"})
        (listed,) = (entry for entry in json.loads(self.get("/api/match")[2])["cards"] if entry["id"] == "operator:operator/ship")
        return {**listed, "files": json.loads(self.get(f"/api/match/diff?{query}")[2])["files"]}


if __name__ == "__main__":
    main()
