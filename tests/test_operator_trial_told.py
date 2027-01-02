"""What a row answers on its own line is read, and a word that might ask is not (requirement 455)."""

from __future__ import annotations

import os
import unittest

import test_operator_trial as trial_case
from stubs import stub

EDITOR = "runs git commit, which waits for an answer; answer it with -m"
TAG = "runs git tag, which waits for an answer"
APT = "runs apt-get install, which waits for an answer; answer it with -y"
PACMAN = "runs pacman, which waits for an answer"


class TestTold(trial_case.Tried):
    def setUp(self):
        super().setUp()
        for name in ("apt", "apt-get", "aptitude", "pacman"):
            (self.bin / name).symlink_to(trial_case.SEEN)

    def each_taken(self, *commands: str) -> None:
        for command in commands:
            with self.subTest(taken=command):
                self.taken(command)

    def each_refused(self, words: str, *commands: str) -> None:
        for command in commands:
            with self.subTest(refused=command):
                self.refused(command, words)

    def test_a_message_glued_to_its_option_answers_git(self):
        self.each_taken('git commit -m"my message"', 'git commit -am"my message"', 'git -C . commit -qm"a/b" -s', "git commit -F/tmp/x/message", 'git commit --author "A B <a@b.c>" -m"my message" -- notes.md')

    def test_a_glued_message_beside_an_option_that_opens_an_editor_or_takes_it_as_its_value_stays_refused(self):
        self.each_refused(EDITOR, 'git commit -e -m"my message"', 'git commit -m"my message" --edit', 'git commit -pm"my message"', 'git commit -t -m"my message"', 'git commit --trailer -m"my message"', 'git commit --trail -m"my message"',
                          'git commit -- -m"my message"', 'git commit -t"my message"', 'git commit -xm"my message"', "git commit -F-")

    def test_a_signed_tag_with_a_glued_message_is_taken_and_one_without_or_with_an_editor_is_refused(self):
        self.each_taken('git tag -s v9.9.9 -m"x y"', 'git tag -u KEY -am"x y" v9', 'git tag -sm"x/y" v9')
        self.each_refused(TAG, "git tag -s v9.9.9", 'git tag -s v9.9.9 -e -m"x y"', 'git tag -s -u -m"x y"', 'git tag -s v9.9.9 --cleanup -m"x y"')

    def test_the_second_q_of_apt_get_answers_it_and_one_q_or_another_program_does_not(self):
        self.each_taken("apt-get -qq install jq", "apt-get install -qq --no-install-recommends jq", "apt-get -q -q install jq", "apt-get -q=2 install jq")
        self.each_refused(APT, "apt-get -q install jq", "apt-get -qq -q=1 install jq", "apt-get -t -qq install jq", "apt-get -qq install -o quiet=0 jq")
        self.each_refused("which waits for an answer", "apt -qq install jq", "aptitude -qq install jq")

    def test_pacman_that_only_refreshes_asks_nothing_and_one_that_installs_or_upgrades_does(self):
        self.each_taken("pacman -Sy", "pacman -Syy --noprogressbar", "pacman --sync --refresh")
        self.each_refused(PACMAN, "pacman -Syu", "pacman -Sy jq", "pacman -S jq", "pacman -Sy -", "pacman -Sy --needed", "pacman -S")


class TestAssignment(trial_case.Tried):
    def test_a_path_given_to_a_name_is_no_program(self):
        for command in ("mytool=env; $mytool true", 'mytool="env"; "${mytool}" true', "mytool=/nowhere/env true", "env mytool=/nowhere/timeout true", "mytool=/nowhere/env sudo=/nowhere/sudo true"):
            with self.subTest(command=command):
                self.taken(command)

    @unittest.skipIf(os.access("/usr/bin/env", os.W_OK), "needs a user who cannot write /usr/bin/env")
    def test_a_path_of_the_system_given_to_a_name_is_started(self):
        self.taken("mytool=/usr/bin/env; $mytool true")

    def test_the_row_shows_and_checks_the_program_a_name_stands_for(self):
        self.taken("mytool=env; $mytool true")
        self.assertEqual(self._register()["operator/tried"]["title"], "mytool=env; env true")
        step = stub("exit/0.sh", self.base / "step.sh")
        for command, words in (("t=git; $t commit", "which waits for an answer"), ('t=git; "${t}" commit', "which waits for an answer"), (f"t={step}; $t", f"{step} is a script this sandbox can change")):
            with self.subTest(command=command):
                self.refused(command, words)

    def test_a_name_used_twice_stays_refused(self):
        self.refused("t=/usr/bin/env; $t true; $t false", "names no program on PATH ('$t')")

    def test_the_program_beside_it_and_one_a_wrapper_starts_are_still_looked_for(self):
        none = "names no program on PATH"
        for command, words in (
            ("mytool=/usr/bin/env; nowhere x", f"{none} ('nowhere')"), ("mytool=/usr/bin/env nowhere x", f"{none} ('nowhere')"), ("mytool=/usr/bin/uv nowhere x", f"{none} ('nowhere')"),
            ("true && /nowhere/env true", "names no file: /nowhere/env does not exist"), ("timeout 5 mytool=/nowhere/env true", "names no file:"), ("true && ./mytool=/nowhere/env true", "names no file:"),
        ):
            with self.subTest(command=command):
                self.refused(command, words)

    def test_a_name_that_holds_no_program_here_stays_refused(self):
        for command, program in (
            ("mytool=/nowhere/env; $mytool true", "/nowhere/env"), ("$mytool true", "$mytool"), ("mytool=/usr/bin/env $mytool true", "$mytool"), ("mytool=/usr/bin/env; $other true", "$other"), ("mytool=/usr/bin/env; $mytools true", "$mytools"),
            ("mytool=/usr/bin/env; $mytool/x true", "$mytool/x"), ("mytool='/usr/bin/env -i'; $mytool true", "$mytool"), ("mytool=/usr/bin/env & $mytool true", "&"), ("mytool=/usr/bin/env; '$mytool' true", "$mytool"),
        ):
            with self.subTest(command=command):
                self.refused(command, f"names no program on PATH ({program!r})")


if __name__ == "__main__":
    unittest.main()
