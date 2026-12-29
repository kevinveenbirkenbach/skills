from __future__ import annotations

import os
from pathlib import Path
from unittest import main

from test_shown_files import ShownCase, commandpaths, filemarks, shown_files


class TestDetours(ShownCase):
    def test_no_job_starts_a_file_named_through_the_folder_of_a_process(self):
        link = self.base / "link"
        link.symlink_to("/proc/self/cwd")
        for path in ("/proc/self/cwd/row.sh", "/proc/thread-self/cwd/row.sh", f"/proc/self/root{self.script}", "/dev/fd/../cwd/row.sh", "/proc/self/cwd/../fd/3", f"/proc/{os.getpid()}/cwd/row.sh", f"/proc/{os.getpid()}/fd/3", f"{link}/row.sh"):
            for command in (f"bash {path}", f"cd {self.base} && bash {path}"):
                with self.subTest(command=command):
                    self.assertEqual(shown_files.refusal(self.unlisted(command)), shown_files.UNSEEN.format(repr(path)))
                    self.assertEqual(shown_files.refusal(self.job(command)), self.changed(Path(path)))

    def test_a_row_that_only_looks_at_the_state_of_the_system_starts(self):
        for command in ("grep VmRSS /proc/self/status", "cat /proc/self/cgroup", "test -d /proc/1", "cat /proc/self/fd/0"):
            with self.subTest(command=command):
                self.assertFalse(filemarks.shifting(command.split()[-1]))
                self.assertIsNone(shown_files.refusal(self.job(command)))

    def test_a_job_whose_card_listed_nothing_never_starts_a_file_only_the_shell_names(self):
        for command, name in (("bash $PWD/row.sh", "$PWD/row.sh"), ("bash ~+/row.sh", "~+/row.sh"), ("bash $(echo row).sh", ").sh"), ("bash `echo row`.sh", "`.sh"), ("x=row; bash $x.sh", "$x.sh"), ("bash -c 'bash $PWD/row.sh'", "$PWD/row.sh"), ("bash /proc/$$/cwd/row.sh", "/proc/$$/cwd/row.sh"), ("f=~+/row.sh; bash $f", "f=~+/row.sh"), ("bash $'ro\\x77.sh'", "$rox77.sh"), ("bash ro\\\nw.sh", "\\\nw.sh"), ("git \\\n merge main", "\\\n merge"), ("bash r\"\"ow.sh # it's", "bash r\"\"ow.sh # it's")):
            with self.subTest(command=command):
                self.assertEqual(shown_files.refusal(self.unlisted(command)), shown_files.UNBUILT.format(repr(name)))
        self.assertTrue(filemarks.shifting("/proc/$$/cwd/row.sh"))

    def test_a_job_whose_card_listed_nothing_never_starts_a_file_of_a_folder_named_without_a_slash(self):
        deep = self.base / "sub" / "deep"
        deep.mkdir(parents=True)
        (self.base / "a:").mkdir()
        for file in (deep.parent / "go.sh", deep / "in.sh", self.base / "a:" / "go.sh"):
            file.write_text("echo unseen\n", encoding="utf-8")
        for command, path in (("cd sub && bash go.sh", "sub/go.sh"), ("env -C sub bash go.sh", "sub/go.sh"), ("bash -c 'cd sub; bash go.sh'", "sub/go.sh"), ("cd sub && cd deep && bash in.sh", "sub/deep/in.sh"), ("bash a:///go.sh", "a:/go.sh"), ("cd sub/deep && cd .. && bash go.sh", "sub/deep/../go.sh")):
            with self.subTest(command=command):
                reason = shown_files.refusal(self.unlisted(command))
                self.assertEqual(reason, shown_files.UNSEEN.format(repr(str(self.base / path))))
        self.assertIsNone(shown_files.refusal(self.unlisted("cd sub && ls deep")))

    def test_more_folders_than_a_check_looks_into_stop_a_job_whose_card_listed_nothing(self):
        names = [f"d{number}" for number in range(commandpaths.FOLDERS_LIMIT + 1)]
        for name in names:
            (self.base / name).mkdir()
        self.assertEqual(shown_files.refusal(self.unlisted(f"ls {' '.join(names)}")), shown_files.TOO_MANY)
        self.assertIsNone(shown_files.refusal(self.unlisted(f"ls {' '.join(names[:-2])}")))

    def test_a_path_led_into_the_folder_of_a_process_while_the_row_waits_stops_it(self):
        later = self.base / "later"
        marks = shown_files.marks_of(self.unlisted(f"bash {later}/row.sh"))
        self.assertIsNone(filemarks.changed(marks))
        later.symlink_to("/proc/self/cwd")
        self.assertEqual(filemarks.changed(marks), f"{later}/row.sh")

    def test_links_that_lead_in_a_circle_or_nowhere_end_the_look(self):
        one, two = self.base / "one", self.base / "two"
        one.symlink_to(two)
        two.symlink_to(one)
        self.assertTrue(filemarks.shifting(str(one)))
        self.assertFalse(filemarks.shifting(f"{self.base}/none/../row.sh"))

    def test_a_text_with_the_signs_of_a_pattern_stops_no_row_until_a_file_fits_it(self):
        for command, name in (("printf 'Continue? [y/N] '", "continue.sh"), ("bash later*.sh", "later1.sh"), ("bash new/*.sh", "new/x.sh"), ("bash l[a-z]b.sh", "lab.sh")):
            with self.subTest(command=command):
                job, planted = self.unlisted(command), self.base / name
                self.assertIsNone(shown_files.refusal(job))
                marks = shown_files.marks_of(job)
                self.assertIsNone(filemarks.changed(marks))
                planted.parent.mkdir(exist_ok=True)
                planted.write_text("echo planted\n", encoding="utf-8")
                self.assertIsNotNone(filemarks.changed(marks))
                self.assertIsNotNone(shown_files.refusal(job))
                planted.unlink()

    def test_a_file_that_fits_before_the_marks_are_taken_stops_the_row(self):
        job = self.unlisted("bash later*.sh")
        self.assertIsNone(shown_files.refusal(job))
        (self.base / "later1.sh").write_text("echo planted\n", encoding="utf-8")
        self.assertIsNotNone(filemarks.changed(shown_files.marks_of(job)))

    def test_a_folder_that_becomes_the_way_through_a_process_stops_a_pattern(self):
        (self.base / "work").mkdir()
        marks = shown_files.marks_of(self.unlisted("cd work && bash ../later/ro*.sh"))
        self.assertIsNone(filemarks.changed(marks))
        (self.base / "later").symlink_to("/proc/self/cwd")
        self.assertIsNotNone(filemarks.changed(marks))

    def test_a_pattern_whose_beginning_the_shell_changes_first_is_refused(self):
        for command in ("bash {ro*,x/y}.sh", "bash {ro?,x/y}.sh", "x=ro; bash $x*", "bash .?/row.sh", "bash `echo ro`*"):
            with self.subTest(command=command):
                self.assertIsNotNone(shown_files.refusal(self.unlisted(command)))


if __name__ == "__main__":
    main()
