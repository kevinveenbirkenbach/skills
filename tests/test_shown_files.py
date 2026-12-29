from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase, main, mock, skipIf

from hub_support import LOGIN_SHELL_STUB, bare_proof, runner
from kvb_orchestrator import payloads
from kvb_orchestrator.errors import ToolError
from stubs import stub

shown_files, signing, filemarks = runner.shown_files, runner.signing, runner.filemarks
commandpaths = shown_files.commandpaths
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

    def unlisted(self, command: str) -> dict:
        return {**self.job(command), "shown": None, "proof": bare_proof("operator/ship")}

    def changed(self, path: Path) -> str:
        return runner.filemarks.CHANGED.format(repr(str(path)))


class TestNamedPaths(ShownCase):
    def test_a_file_inside_quotes_backticks_or_an_option_is_named(self):
        for command in ("bash -c 'bash -c \"./row.sh\"; true'", "echo `./row.sh`", "true;./row.sh", "make -f./row.sh", "make -frow.sh", "tool --file=row.sh", "tool --pin row.sh@abc", "cat <row.sh"):
            with self.subTest(command=command):
                self.assertIn(str(self.script), commandpaths.named_paths(command, str(self.base)))

    def test_a_file_behind_quotes_an_expansion_or_joined_options_is_named(self):
        script = str(self.script)
        for command in (f"bash -c '{script};true'", f'echo "$({script})"', f'bash "{script}" # don\'t', f"bash $'{script}'", f"make -sf{script}", f"curl -s file://{script}"):
            with self.subTest(command=command):
                self.assertIn(script, commandpaths.named_paths(command, str(self.base)))

    def test_a_path_is_named_in_every_way_quotes_may_keep_its_dollars(self):
        with mock.patch.dict(os.environ, {"ROW": "alpha", "NEXT": "beta"}):
            named = commandpaths.named_paths(f"cat '{self.base}/$ROW/'\"${{NEXT}}\"", str(self.base))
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
        self.assertNotIn(str(self.script), commandpaths.named_paths(f"bash {self.script}\r", str(self.base)))

    def test_a_command_that_does_not_tell_its_files_says_so_on_its_card(self):
        (self.base / "folder.py").mkdir()
        (self.base / "row.py").write_text("import json\n", encoding="utf-8")
        for command in (
            "python3 row.py", "/usr/bin/python3.14 -B row.py -I", "./row.py",
            "make test && bash row.sh", "sudo bash row.sh", "bash $PWD/row.sh", "bash ro?.sh", "bash row.sh # don't", "env -C /elsewhere bash row.sh", "make --directory=/elsewhere", "true\nbash row.sh",
            "bash ~+/row.sh", "bash ~-/row.sh", "bash ro\\w.sh", "python3 -m run", "node ./run", "make deploy", "bash run", "bash -c 'env -C /elsewhere bash row.sh'", "bash -ec ./row.sh", "make -sC/elsewhere",
            "env --chd=/elsewhere bash row.sh", "/usr/bin/sudo bash row.sh", "pkexec bash row.sh", "flock lock bash row.sh", "/usr/bin/perl5.38 row.sh", "BASH_ENV=/x/row.sh bash row.sh", "gh pr create -dFrun",
            "bash row.sh /dev/stdin", "bash row.sh /dev//fd/3", "bash absent.sh", "python3 folder.py", "bash ~/row.sh", "bash x://row.sh", "x://row.sh", f"bash file://{self.script}", "bash row.sh /tmp/../dev/stdin", "bash row.sh //dev/stdin", "gh pr comment 39 -F b=~/x", "gh pr comment 39 -F x://../../dev/stdin", f"bash row.sh {'x' * commandpaths.STEP_LIMIT}",
        ):
            with self.subTest(command=command):
                files = shown_files.listed(command, str(self.base), [])
                self.assertEqual((files[0]["path"], files[0]["reason"]), (str(self.base), shown_files.NOTE))
                self.assertEqual(payloads.valid_listing(files), files)

    def test_a_command_in_a_folder_of_the_process_itself_says_so_on_its_card(self):
        self.assertEqual(shown_files.listed("gh pr comment 39 -F notes", f"/proc/self/root{self.base}", [])[0]["why"], shown_files.STEPS)

    def test_a_script_started_directly_carries_the_note_of_the_program_its_first_line_names(self):
        script = self.base / "row.tool"
        noted = ("/usr/bin/python3", " /usr/bin/python3.14 -B", "/usr/bin/env python3", "/usr/bin/env -S python3 -B", "/usr/bin/env node", "/usr/bin/perl -w", f"{self.base}/python3 -I", f"{self.base}/other.sh", f"/usr/bin/env {self.base}/bash", "/usr/bin/env -i bash", "/usr/bin/env",
                 "python3 -I", "sh", '/usr/bin/python3 "-I"', "/usr/bin/env -S python3 '-I'", "/usr/bin/env -S ${HOME}/python3 -I", "/usr/bin/python3\u00a0-I", "/bin/sh\r", f"/usr/bin/python3{' ' * 235}-BI")
        plain = ("/bin/sh", "/usr/bin/env bash", "/usr/bin/python3 -I", "/usr/bin/env -S python3 -I")
        for line, reasons in (*((line, [shown_files.NOTE]) for line in noted), *((line, []) for line in plain)):
            script.write_text(f"#!{line}\nimport json\n", encoding="utf-8")  # nocheck: clean.embedded-code -- the first line of the script is what this test is about
            for command in ("./row.tool", f"{script} run --all"):
                with self.subTest(line=line, command=command):
                    self.assertEqual([entry["reason"] for entry in shown_files.listed(command, str(self.base), []) if entry["why"] == shown_files.STEPS], reasons)

    def test_a_script_whose_first_line_stays_closed_carries_the_note_too(self):
        script = self.base / "row.tool"
        script.write_text("#!/bin/sh\n", encoding="utf-8")  # nocheck: clean.embedded-code -- the first line of the script is what this test is about
        self.assertEqual(shown_files.listed("./row.tool", str(self.base), [str(self.base)])[0]["reason"], shown_files.NOTE)
        with mock.patch.object(shown_files, "head_of", side_effect=PermissionError):
            self.assertEqual(shown_files.listed("./row.tool", str(self.base), [])[0]["reason"], shown_files.NOTE)

    def test_the_first_line_counts_as_the_card_binds_it_and_not_as_it_is_a_moment_later(self):
        script, isolated = self.base / "row.tool", "#!/usr/bin/python3 -I\n"
        for first, second in ((isolated, "#!/usr/bin/python3\n"), ("#!/usr/bin/python3\n", isolated)):
            with self.subTest(second=second):
                script.write_text(first, encoding="utf-8")
                entries = shown_files.listed(f"bash {script}", str(self.base), [])
                script.write_text(second, encoding="utf-8")
                self.assertEqual(shown_files.note_of("./row.tool", str(self.base), entries), shown_files.NOTE)

    def test_a_program_that_lies_among_the_files_of_agents_carries_the_note(self):
        (self.base / "row.tool").write_bytes(b"\x7fELF\x02\x01\x01" + bytes(300))
        (self.base / "bash").write_text("#!/bin/sh\n", encoding="utf-8")  # nocheck: clean.embedded-code -- a program that only has to lie there
        for command in ("./row.tool", f"./bash {self.script}", f"{self.base}/bash {self.script}"):
            with self.subTest(command=command):
                self.assertEqual(shown_files.listed(command, str(self.base), [])[0]["reason"], shown_files.NOTE)

    def test_a_script_without_a_first_line_of_its_own_is_run_by_the_shell(self):
        (self.base / "row.tool").write_text("echo signed\n", encoding="utf-8")
        self.assertNotIn(shown_files.STEPS, [entry["why"] for entry in shown_files.listed("./row.tool", str(self.base), [])])

    def test_a_plain_command_carries_no_such_note(self):
        (self.base / "row.py").write_text("print()\n", encoding="utf-8")
        for command in (f"bash {self.script}", str(self.script), "sh -eu row.sh", "/usr/bin/python3.14 -I row.py", "python3 -I row.py --pin row.sh=abc -- bash row.sh", "gh pr comment 39 --body 'two words'"):
            with self.subTest(command=command):
                self.assertNotIn(shown_files.STEPS, [entry["why"] for entry in shown_files.listed(command, str(self.base), [])])

    def test_a_name_no_file_can_have_or_a_very_long_word_ends_no_listing(self):
        for command in ("bash ~a\0b/row.sh", "bash ~\udcff/row.sh", "bash " + "x" * (4 * commandpaths.WORDS_LIMIT)):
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

    def test_a_file_shows_its_content_on_a_system_without_proc(self):
        with mock.patch.object(shown_files.os, "readlink", side_effect=FileNotFoundError):
            (entry,) = shown_files.listed(f"bash {self.script}", str(self.base), [])
        self.assertEqual((entry["state"], entry["content"]), (shown_files.READ, "echo signed\n"))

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
        named = payloads.commandpaths.named_paths("gh issue create --body-file /srv/x/body.md --list=list.txt scripts/run.sh 'quoted file.md' https://example.org/a.md", "/repo")
        self.assertEqual(named, ["/srv/x/body.md", "/repo/list.txt", "/repo/scripts/run.sh", "/repo/quoted file.md", "/repo/file.md"])


class TestRefusal(ShownCase):
    def test_unchanged_files_pass(self):
        self.assertIsNone(shown_files.refusal(self.job(f"bash {self.script} {self.base}/later.txt")))

    def test_a_job_without_the_list_its_signature_names_is_refused(self):
        job = {**self.job(f"bash {self.script}"), "shown": None}
        for proof in (job["proof"], bare_proof("operator/other"), {"payload": {"items": []}}, None):
            with self.subTest(proof=proof):
                self.assertEqual(shown_files.refusal({**job, "proof": proof}), shown_files.UNTOLD)

    def test_a_job_whose_card_listed_nothing_never_starts_a_file_an_agent_can_write(self):
        link = self.base / "link.sh"
        link.symlink_to(self.script)
        for path in (self.script, link):
            with self.subTest(path=path):
                self.assertEqual(shown_files.refusal(self.unlisted(f"bash {path}")), shown_files.UNSEEN.format(repr(str(path))))

    def test_a_job_whose_card_listed_nothing_starts_what_no_agent_can_write(self):
        self.assertIsNone(shown_files.refusal(self.unlisted(f"ls {self.base} {self.base}/later.txt")))
        with mock.patch.object(shown_files, "INSTALLED", (str(self.base),)):
            self.assertIsNone(shown_files.refusal(self.unlisted(f"bash {self.script}")))
        with mock.patch.object(shown_files, "ROOT_USER", os.getuid()):
            self.assertEqual(shown_files.refusal(self.unlisted(f"bash {self.script}")), shown_files.UNSEEN.format(repr(str(self.script))))
            with mock.patch.object(filemarks, "kept", return_value=True):
                self.assertIsNone(shown_files.refusal(self.unlisted(f"bash {self.script}")))

    def test_a_file_no_agent_can_write_may_be_installed_again_while_an_unlisted_job_waits(self):
        link = self.base / "link.sh"
        link.symlink_to(self.script)
        with mock.patch.object(shown_files, "INSTALLED", (str(self.base),)):
            direct, linked = (shown_files.marks_of(self.unlisted(f"bash {path}")) for path in (self.script, link))
        self.script.write_text("echo installed again\n", encoding="utf-8")
        self.assertIsNone(filemarks.changed(direct))
        self.assertEqual(filemarks.changed(linked), str(link))

    def test_a_job_whose_card_listed_nothing_never_starts_a_file_of_a_folder_it_names(self):
        inner = self.base / "inner"
        inner.mkdir()
        for name in ("go.sh", "go", "Makefile"):
            (inner / name).write_text("echo unseen\n", encoding="utf-8")
        for command, path in ((f"cd {inner} && bash go.sh", "go.sh"), (f"bash -c 'cd {inner}; bash go'", "go"), (f"make -C {inner} ship", "Makefile"), (f"bash {inner}/*.sh", "*.sh"), (f"bash {inner}/g[o].sh", "g[o].sh")):
            with self.subTest(command=command):
                self.assertEqual(shown_files.refusal(self.unlisted(command)), shown_files.UNSEEN.format(repr(str(inner / path))))
        self.assertIsNone(shown_files.refusal(self.unlisted(f"ls {inner}")))

    def test_a_job_whose_card_listed_nothing_starts_a_file_its_command_pins(self):
        digest = hashlib.sha256(self.script.read_bytes()).hexdigest()
        job = self.unlisted(f"bash {self.script} {digest}")
        self.assertIsNone(shown_files.refusal(job))
        self.assertIsNone(filemarks.changed(shown_files.marks_of(job)))
        self.assertEqual(shown_files.refusal(self.unlisted(f"bash {self.script} {digest}0")), shown_files.UNSEEN.format(repr(str(self.script))))
        self.script.write_text("echo other\n", encoding="utf-8")
        self.assertEqual(shown_files.refusal(job), shown_files.UNSEEN.format(repr(str(self.script))))

    def test_a_file_that_appears_or_changes_while_an_unlisted_job_waits_stops_it(self):
        digest = hashlib.sha256(self.script.read_bytes()).hexdigest()
        later = self.base / "later.sh"
        for path, command in ((later, f"bash {later}"), (self.script, f"bash {self.script} {digest}")):
            with self.subTest(path=path):
                marks = shown_files.marks_of(self.unlisted(command))
                self.assertIsNone(filemarks.changed(marks))
                path.write_text("echo planted\n", encoding="utf-8")
                self.assertEqual(filemarks.changed(marks), str(path))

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

    def test_more_bare_files_than_a_row_compares_are_said_on_its_card_and_refused(self):
        names = [f"part{number}" for number in range(shown_files.PATH_LIMIT + 1)]
        for name in names:
            (self.base / name).write_text("part\n", encoding="utf-8")
        fits, over = self.job(f"cat.sh {' '.join(names[1:])}"), self.job(f"bash row.sh {' '.join(names)}")
        self.assertNotIn(shown_files.CROWDED, [entry[2] for entry in fits["shown"]["files"]])
        self.assertEqual([entry[:3] for entry in over["shown"]["files"]], [[str(self.base), shown_files.REFUSED, shown_files.CROWDED]])
        self.assertEqual(shown_files.refusal(over), shown_files.TOO_MANY)
        for name in names:
            (self.base / name).unlink()
        self.assertEqual(shown_files.refusal(over), shown_files.TOO_MANY)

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


if __name__ == "__main__":
    main()
