"""A row that works is never refused for what this machine cannot know (requirement 455)."""

from __future__ import annotations

from unittest import main, mock

import test_operator as base
from test_operator_trial import SEEN, Tried

MAYBE = base.operator_script.TRIAL.MAYBE


class TestElsewhere(Tried):
    def test_what_a_container_or_another_host_runs_is_not_judged_here(self):
        for name in ("docker", "kubectl", "ssh", "chroot"):
            (self.bin / name).symlink_to(SEEN)
        for command in (
            "docker exec app psql -U x", "docker compose exec app sh -c 'nowhere'", "docker run --rm alpine sh -c 'apk add x'", "ssh host bash /nowhere/x.sh", "ssh host 'nowhere && bash /nowhere/x.sh'",
            "kubectl exec app -- bash /nowhere/x.sh", "chroot /mnt bash /nowhere/x.sh", "timeout 5 docker exec app bash /nowhere/x.sh",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.taken(command), "r")
        for command in ("nowhere exec app psql", "timeout 5 nowhere", "bash -c 'true && nowhere x'"):
            with self.subTest(command=command):
                self.refused(command, "names no program on PATH ('nowhere')")


class TestMaybe(Tried):
    def noted(self, command: str, words: str) -> None:
        """Asserts that add takes the row and its reason names what is missing now."""
        done = self.add("tried", command)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"[not tried: {words}", self._register()["operator/tried"]["description"])

    def test_what_an_earlier_step_may_still_make_is_a_note_and_no_refusal(self):
        for command, words in (
            ("git clone https://example.org/x/foo.git && cd foo && make", f"names no folder: {self.base}/foo does not exist{MAYBE}"), ("make build && ./out/tool", f"names no file: {self.base}/out/tool does not exist{MAYBE}"),
            ("tar xzf r.tar.gz && cd r-1.0 && make", f"names no folder: {self.base}/r-1.0 does not exist{MAYBE}"), ("make install && nowhere x", f"names no program on PATH ('nowhere'){MAYBE}"), ("make x && wc -l < out", f"names no file: {self.base}/out does not exist{MAYBE}"),
            ("git pull --ff-only && bash scripts/new.sh", f"names no file: {self.base}/scripts/new.sh does not exist{MAYBE}"), ("bash -c 'make x && bash new.sh'", f"names no file: {self.base}/new.sh does not exist{MAYBE}"),
        ):
            with self.subTest(command=command):
                self.noted(command, words)

    def test_a_row_that_may_go_another_way_is_no_refusal(self):
        for command in ("true || nowhere x", "true && nowhere x || true", "if true; then true; else nowhere; fi", "if ! true; then bash gone.sh; fi"):
            with self.subTest(command=command):
                self.noted(command, "names no ")

    def test_steps_that_make_nothing_leave_the_refusal_as_certain_as_it_was(self):
        for command in ("echo go && cat /etc/hostname && bash gone.sh", "chmod +x /tmp && bash gone.sh", "X=1; bash gone.sh", "export X=1 && true > /dev/null && bash gone.sh"):
            with self.subTest(command=command):
                self.refused(command, f"names no file: {self.base}/gone.sh does not exist")

    def test_what_an_earlier_step_makes_under_another_spelling_is_a_note(self):
        (self.base / "sub").mkdir()
        for command, words in (
            ("mkdir -p build/out && cd build && true", f"names no folder: {self.base}/build does not exist"), ("mkdir ./x && cd x", f"names no folder: {self.base}/x does not exist"), ("mkdir -p x/ && cd x", f"names no folder: {self.base}/x does not exist"),
            ("echo true > ./b.sh; bash b.sh", f"names no file: {self.base}/b.sh does not exist"), ("echo true > sub/b.sh; cd sub; bash b.sh", f"names no file: {self.base}/sub/b.sh does not exist"), ("touch k; cat < ./k", f"names no file: {self.base}/k does not exist"),
        ):
            with self.subTest(command=command):
                self.noted(command, words + MAYBE)

    def test_a_step_behind_a_guard_is_a_note(self):
        for command in ("test -f .env && . ./.env; true", "[ -f gone.env ] && . ./gone.env; true", "[ -d old ] && cd old/sub; true", "[ -e gone.lock ] && bash gone/fix.sh; true"):
            with self.subTest(command=command):
                self.noted(command, "names no ")
        self.assertEqual(self.taken("command -v nowhere && nowhere x; true"), "r")


class TestInside(Tried):
    noted = TestMaybe.noted

    def test_what_another_program_starts_is_not_judged_here(self):
        for name in ("flock", "taskset", "systemd-run", "ssh"):
            (self.bin / name).unlink(missing_ok=True)
            (self.bin / name).symlink_to(SEEN)
        for command in ("flock /tmp/l ssh host bash /srv/x.sh", "taskset -c 0 ssh host git push", "systemd-run -H host bash /srv/x.sh", "flock /tmp/l true install -y python3 jq", "flock /tmp/git git status"):
            with self.subTest(command=command):
                self.assertEqual(self.taken(command), "r")

    def test_what_a_command_substitution_lacks_is_a_note_and_arithmetic_is_none(self):
        for command in ("echo $(nowhere)", "export V=$(nowhere --version) && true", "true && kill $(python3 gone.py)"):
            with self.subTest(command=command):
                self.noted(command, "names no ")
        self.assertEqual(self.taken("echo $((1 + 2))"), "r")

    def test_a_substitution_may_make_what_a_later_step_needs(self):
        for command in ("export D=$(mkdir -p dd && echo x) && cd dd", 'echo "$(git clone https://example.org/x/foo.git)" && cd foo', "echo $(git pull) && bash new.sh"):
            with self.subTest(command=command):
                self.noted(command, "names no ")

    def test_the_code_of_eval_and_trap_is_judged_like_the_row_itself(self):
        for command in ("eval nowhere", "trap 'nowhere' EXIT; true"):
            with self.subTest(command=command):
                self.refused(command, "names no program on PATH ('nowhere')")
        for command in ("trap - INT; true", "trap 'true' EXIT; true", "eval true", 'eval "$(true)"'):
            with self.subTest(command=command):
                self.assertEqual(self.taken(command), "r")


class TestRedirections(Tried):
    def test_a_redirection_in_quotes_hides_no_step(self):
        gone = f"names no file: {self.base}/gone.sh does not exist"
        for command, words in (("bash -c 'bash gone.sh >/dev/null'", gone), ("bash gone.sh; bash -c 'true >/dev/null'", gone), ("sh -c 'nowhere x 2>/dev/null'", "names no program on PATH ('nowhere')"), ("bash gone.sh > '/dev/null'", gone)):
            with self.subTest(command=command):
                self.refused(command, words)

    def test_a_file_written_with_both_streams_or_under_a_quoted_name_is_made(self):
        for command in ("echo x >& f1.txt && cat < f1.txt", "echo x &> f1.txt && cat < f1.txt", "echo true > 'b.sh'; bash b.sh", "echo x 2>&1 > f1.txt && cat < f1.txt"):
            with self.subTest(command=command):
                self.assertEqual(self.taken(command), "r")

    def test_a_row_whose_steps_nobody_can_tell_apart_says_so(self):
        trial = base.operator_script.TRIAL
        with mock.patch.object(trial.LINES, "steps_of", side_effect=ValueError):
            found = base.operator_script.tried("true", str(self.base), False)
        self.assertEqual(found, trial.Found(None, [trial.UNSPLIT]))


class TestFolders(Tried):
    def test_a_folder_changed_in_a_part_of_the_row_counts_for_that_part_alone(self):
        for name in ("web", "api", "web/in"):
            (self.base / name).mkdir()
        (self.base / "api" / "run.sh").write_text("true\n", encoding="utf-8")
        for command in (
            "(cd web && true) && cd api && true", "(cd web && true); cd api && true", "bash -c 'cd web && true' && cd api && true", "cd web && cd in && true", "pushd web && popd && cd api && true",
            f"env -C {self.base}/api bash run.sh", f"env --chdir={self.base}/api bash run.sh",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.taken(command), "r")
        self.refused("cd web && bash run.sh", f"names no file: {self.base}/web/run.sh does not exist")
        self.refused("bash -c 'cd web && bash run.sh'", f"names no file: {self.base}/web/run.sh does not exist")

    def test_only_a_real_input_is_looked_for(self):
        for command in ("[ a \\< b ] && true", "true # a < b", "[[ a < b ]]", "echo 'a < b'"):
            with self.subTest(command=command):
                self.assertEqual(self.taken(command), "r")


class TestShellNames(Tried):
    def test_an_alias_of_the_shell_that_runs_the_row_is_a_program(self):
        (self.base / "names").write_text("alias ownword=true\n", encoding="utf-8")
        self.refused("cd . && ownword", "names no program on PATH ('ownword')")
        self.env = {**self.env, "SHELL": "/bin/sh", "ENV": str(self.base / "names")}
        self.assertEqual(self.taken("cd . && ownword"), "r")
        self.refused("cd . && nowhere", "names no program on PATH ('nowhere')")

    def test_a_shell_that_gives_no_answer_refuses_nothing(self):
        self.env = {**self.env, "SHELL": str(self.base / "gone")}
        done = self.add("tried", "true && nowhere")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("the shell gave no answer whether it knows it", done.stderr)

    def test_a_file_the_shell_reads_first_may_bring_the_name(self):
        (self.base / "nvm.sh").write_text("nvm() { true; }\n", encoding="utf-8")
        for command in ("bash -c 'source ./nvm.sh && nvm use 20'", "if [ -f notes ]; then cat notes; fi", "command -v nvm || true"):
            with self.subTest(command=command):
                self.taken(command)


if __name__ == "__main__":
    main()
