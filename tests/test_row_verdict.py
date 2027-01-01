from __future__ import annotations

import errno
import io
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import time
from contextlib import redirect_stderr
from pathlib import Path
from unittest import main, mock, skipUnless

from _match_support import MatchCase
from hub_support import LOGIN_SHELL_STUB, files_read, own_scratch, runner
from kvb_orchestrator import batches
from stubs import STUBS, stub
from test_hub_match import move_head
from test_shown_files import ShownCase
from test_shown_merge import MergeCase

rowverdict, shown_files, shown_merge, signing = runner.rowverdict, runner.shown_files, runner.shown_merge, runner.signing
SANDBOXED = STUBS / "hub" / "runner" / "sandboxed-answer.sh"
SANDBOX = shutil.which("unshare") is not None and subprocess.run(["unshare", "-rm", "true"], capture_output=True, check=False).returncode == 0
DEMANDED = "KVB_SANDBOX_PROOF"
FORGES = STUBS / "hub" / "runner" / "forges-refusal.py"
PROOF = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "sandbox.sh"
HOLDS = STUBS / "hub" / "runner" / "holds-verdict.py"
QUEUES = "hub/runner/queue-meanwhile.py"
TASK = "operator/ship"


def queued(base: Path) -> object:
    """Returns:
        The runner's host whose queue runs what meanwhile() names while a row
        waits.
    """
    return runner.Host(str(stub(LOGIN_SHELL_STUB, base / "shell")), operator=None, council=None, markers=base / runner.MARKERS, session=dict, queue=stub(QUEUES, base / "queue.py"))


def meanwhile(*argv: object) -> object:
    """Args:
        argv: the program and its arguments that run while a row waits.
    """
    return mock.patch.dict(os.environ, {"STUB_QUEUE_MEANWHILE": json.dumps([str(word) for word in argv])})


def ended(host: object, job: dict) -> tuple[int | None, dict]:
    """Returns:
        What execute() returned for the job and the one final report of it.
    """
    reports: list[dict] = []
    code = runner.execute({**job, "queue_kind": "operator"}, host, reports.append)
    (final,) = [report for report in reports if report["code"] is not None or report["refused"]]
    return code, final


class TestFiles(ShownCase):
    def setUp(self):
        super().setUp()
        own_scratch(self)
        self.host = queued(self.base)
        self.ran = self.base / "ran"
        self.other = self.base / "other.txt"
        self.other.write_text(f"touch {self.ran}\n", encoding="utf-8")
        self.enterContext(meanwhile("true"))

    def test_a_file_changed_during_the_wait_is_reported_as_a_refusal_with_its_reason(self):
        job = self.job(f"bash {self.script}")
        with meanwhile("cp", self.other, self.script):
            code, final = ended(self.host, job)
        self.assertEqual((code, final), (None, {"output": self.changed(self.script), "code": None, "refused": True}))
        self.assertFalse(self.ran.exists())

    def test_a_refusal_that_no_longer_fits_on_the_disk_is_one_all_the_same(self):
        job = self.job(f"bash {self.script}")
        with meanwhile("cp", self.other, self.script), mock.patch.dict(os.environ, {"STUB_QUEUE_FULL_DISK": "1"}):
            code, final = ended(self.host, job)
        self.assertEqual((code, final), (None, {"output": rowverdict.UNWRITTEN, "code": None, "refused": True}))
        self.assertFalse(self.ran.exists())

    def test_a_command_that_ran_stays_failed_although_somebody_keeps_the_file_of_the_wrapper(self):
        with rowverdict.Verdict() as verdict:
            answer = Path(verdict.env[rowverdict.ROW_VERDICT])
            os.link(answer, answer.with_name("kept"))
            answer.write_text("refused: too late\n", encoding="utf-8")
            answer.unlink()
            self.assertIsNone(verdict.refusal())
            answer.write_text("refused: too late\n", encoding="utf-8")
            self.assertIsNone(verdict.refusal())

    def test_a_command_that_ends_with_the_same_code_stays_failed(self):
        self.script.write_text(f"touch {self.ran}\necho '{self.changed(self.script)}' >&2\nexit 1\n", encoding="utf-8")
        code, final = ended(self.host, self.job(f"bash {self.script}"))
        self.assertEqual((code, final["code"], final["refused"]), (1, 1, False))
        self.assertTrue(self.ran.exists())

    def test_a_command_that_writes_a_refusal_itself_stays_failed(self):
        code, final = ended(self.host, self.job(shlex.join([sys.executable, "-I", str(FORGES)])))
        self.assertRegex(final["output"], r"answers [1-9]")
        self.assertEqual((code, final["code"], final["refused"]), (1, 1, False))

    @skipUnless(SANDBOX or os.environ.get(DEMANDED), "no user namespace here to mount a folder read-only in")
    def test_an_agent_whose_sandbox_keeps_the_folder_read_only_refuses_no_row_that_waits(self):
        seen = self.base / "seen"
        self.script.write_text(f"touch {self.ran}\nexit 1\n", encoding="utf-8")
        with meanwhile("unshare", "-rm", "bash", SANDBOXED, seen):
            code, final = ended(self.host, self.job(f"bash {self.script}"))
        self.assertEqual((seen.read_text(encoding="utf-8"), self.ran.exists()), ("closed\n", True))
        self.assertEqual((code, final["code"], final["refused"]), (1, 1, False))

    def test_the_job_that_demands_the_proof_ends_red_where_no_sandbox_can_be_made(self):
        for name in ("unshare", "sudo"):
            stub("exit/1.sh" if name == "unshare" else "ci/sudo.sh", self.base / "bin" / name)
        stub("exit/0.sh", self.base / "bin" / "sysctl")
        env = {**os.environ, "PATH": f"{self.base / 'bin'}{os.pathsep}{os.environ['PATH']}"}
        done = subprocess.run(["bash", str(PROOF)], cwd=PROOF.parents[2], env=env, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 1, done.stdout[-2000:])
        self.assertRegex(done.stdout, r"sandbox_keeps_the_folder_read_only\S* FAILED")

    def test_the_answer_lies_in_the_folder_no_sandbox_writes_and_is_no_pipe(self):
        with rowverdict.Verdict() as verdict:
            answer = Path(verdict.env[rowverdict.ROW_VERDICT])
            self.assertTrue(answer.is_file())
            self.assertEqual((answer.parent.parent, stat.S_IMODE(answer.stat().st_mode)), (Path(signing.scratch_root()), 0o600))
        self.assertFalse(answer.parent.exists())

    def test_a_command_that_runs_sees_no_answer_and_leaves_none_behind(self):
        with mock.patch.object(signing, "scratch_root", lambda: str(self.base)):
            code, final = ended(self.host, self.job(f"bash {self.script}; printf '%s' \"${{KVB_ROW_VERDICT-unset}}\""))
        self.assertEqual((code, final["output"]), (0, "signed\nunset"))
        self.assertEqual([path.name for path in self.base.iterdir() if path.name.startswith(rowverdict.FOLDER)], [])

    def test_a_runner_that_starts_clears_the_folder_of_a_killed_one_and_keeps_that_of_a_waiting_row(self):
        scratch, options = Path(signing.scratch_root()), ["--port", "1", "--interval", "0", "--approvers", str(self.base / "approvers.json"), "--replay", str(self.base / "replay" / "runner.json"), "--state", str(self.base / "state"), "--once"]
        killed = subprocess.Popen([sys.executable, "-I", str(HOLDS), str(Path(rowverdict.__file__).parent), str(scratch)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(killed.stdout.close)
        left = Path(killed.stdout.readline().strip())
        with mock.patch.multiple(runner, restart=mock.DEFAULT, hub_reset=mock.DEFAULT, post_previews=mock.DEFAULT), rowverdict.Verdict() as waiting:
            kept = Path(waiting.env[rowverdict.ROW_VERDICT])
            for lives in (True, False):
                with self.subTest(lives=lives):
                    self.assertEqual(runner.serve(runner.arguments(options), None), 0)
                    self.assertEqual((left.is_dir(), kept.is_file()), (lives, True))
                killed.kill()
                killed.wait(10)

    def test_a_runner_that_starts_before_a_new_folder_is_locked_leaves_it(self):
        lock = rowverdict.held

        def late(folder: Path) -> object:
            with mock.patch.object(rowverdict, "held", lock):
                rowverdict.clear_ended()
            return lock(folder)

        with mock.patch.object(rowverdict, "held", side_effect=late), rowverdict.Verdict() as verdict:
            self.assertTrue(Path(verdict.env[rowverdict.ROW_VERDICT]).is_file())
        self.assertEqual(list(Path(signing.scratch_root()).glob("kvb-*-row-*")), [])

    def test_a_runner_that_starts_removes_only_the_empty_folders_no_runner_locked_for_a_day(self):
        root, day = Path(signing.scratch_root()), rowverdict.STALE_SECONDS
        for name, age in (("fresh", day - 60), ("old", day + 60), ("used", day + 60)):
            folder = root / f"{rowverdict.UNLOCKED}{name}"
            folder.mkdir()
            if name == "used":
                (folder / "verdict").touch()
            os.utime(folder, (time.time() - age,) * 2)
        rowverdict.clear_ended()
        self.assertEqual(sorted(path.name for path in root.glob(f"{rowverdict.UNLOCKED}*")), [f"{rowverdict.UNLOCKED}{name}" for name in ("fresh", "used")])

    def test_the_folder_of_a_row_an_older_runner_still_waits_for_stays_although_nothing_locks_it(self):
        older = Path(signing.scratch_root(), "kvb-row-older")
        older.mkdir()
        rowverdict.clear_ended()
        self.assertTrue(older.is_dir())

    def test_a_runner_without_room_for_its_folder_starts_and_says_what_stays(self):
        with mock.patch.object(signing, "scratch_root", side_effect=OSError(errno.ENOSPC, "No space left on device", "/full")), redirect_stderr(io.StringIO()) as said:
            rowverdict.clear_ended()
        self.assertIn("No space left on device: '/full'", said.getvalue())

    def test_a_check_that_breaks_starts_nothing_and_is_a_refusal_too(self):
        job = self.job(f"bash {self.script}")
        with mock.patch.object(runner.json, "dumps", lambda _marks: "no list"):
            code, final = ended(self.host, job)
        self.assertEqual((code, final["code"], final["refused"]), (None, None, True))
        self.assertRegex(final["output"], r"\Arefused: \S")

    def test_a_row_is_refused_when_only_a_folder_agents_write_could_take_the_answer(self):
        with mock.patch.object(signing, "scratch_root", lambda: None):
            code, final = ended(self.host, self.job(f"touch {self.ran}"))
        self.assertEqual((code, final["refused"], self.ran.exists()), (None, True, False))
        self.assertIn(rowverdict.OPEN_TO_AGENTS, final["output"])


class TestMerges(MergeCase):
    def setUp(self):
        super().setUp()
        own_scratch(self)

    def test_a_merge_whose_repository_moved_during_the_wait_is_reported_as_a_refusal(self):
        job, branch = self.job(self.command), self.repo / ".git" / "refs" / "heads" / "main"
        before, moved, late = job["shown"]["head"], move_head(self.repo), self.base / "late"
        late.write_text(f"{moved}\n", encoding="utf-8")
        branch.write_text(f"{before}\n", encoding="utf-8")
        with meanwhile("cp", late, branch):
            code, final = ended(queued(self.base), job)
        self.assertEqual((code, final), (None, {"output": shown_merge.MOVED.format(before[:12], moved[:12]), "code": None, "refused": True}))
        self.assertEqual(branch.read_text(encoding="utf-8").strip(), moved)


class TestRowStaysOpen(MatchCase):
    def setUp(self):
        super().setUp()
        own_scratch(self)
        self.enterContext(meanwhile("true"))
        self.script = self.work.resolve() / "row.sh"
        self.script.write_text("echo signed\n", encoding="utf-8")
        for patch in (mock.patch.object(shown_files, "SHOWN_ROOTS", (str(self.script.parent),)), mock.patch.object(runner.sandbox_paths, "denied_roots", lambda _directory: [])):
            patch.start()
            self.addCleanup(patch.stop)

    def row(self) -> None:
        self.write_council({"rasci.json": {TASK: {"title": f"bash {self.script}", "workdir": str(self.script.parent), "description": "ship it", "check": "manual", "queue_kind": "operator", "roles": {"Skills": "A", "Operator": "R"}}}})

    def told_failed(self) -> int:
        return sum(arguments[0] == "failed" for _, arguments in self.scripts.calls)

    def contents(self) -> list[str]:
        files_read(self)
        return [entry["content"] for entry in self.card(f"operator:{TASK}")["files"] if entry["path"] == str(self.script)]

    def release(self) -> None:
        card, signer = self.card(f"operator:{TASK}"), self.pin()
        entry = {"kind": "operator", "id": TASK, "verb": "approve", "label": "", "sha256": card["sha256"], "payload": card["hash"]}
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], signer))[0], 202)
            self.settle(lambda: self.httpd.hub.jobs.listed() != [])

    def run_waiting(self) -> dict:
        trust = runner.verifier.Trust(approvers=self.approvers, replay=self.replay / "runner.json", origin=self.origin)
        forged = runner.Forge(sample=None, gh=None, audit=self.work / runner.AUDIT, sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
        scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None, notes=None)
        runner.cycle(runner.hub_api.base_url(self.port), trust, scripts, queued(self.work), forged)
        return self.httpd.hub.jobs.listed()[0]

    def test_the_row_of_a_file_changed_during_the_wait_stays_open_and_its_card_taken_anew_shows_the_file_as_it_is_now(self):
        self.row()
        self.assertEqual(self.contents(), ["echo signed\n"])
        self.release()
        late = self.work / "late"
        late.write_text("echo late\n", encoding="utf-8")
        with meanwhile("cp", late, self.script):
            job = self.run_waiting()
        self.assertEqual((job["status"], job["code"], job["output"]), ("refused", None, runner.filemarks.CHANGED.format(repr(str(self.script)))))
        self.assertEqual(self.told_failed(), 0)
        self.assertEqual(self.contents(), ["echo signed\n"])
        self.assertTrue(self.card(f"operator:{TASK}")["stale"])
        status, _, renewed = self.post_json("/api/match/snapshot", {"task": TASK}, self.local())
        self.assertEqual((status, json.loads(renewed)["stale"]), (200, False))
        self.assertEqual(self.contents(), ["echo late\n"])

    def test_the_row_of_a_command_that_ends_with_the_same_code_is_failed(self):
        self.script.write_text("exit 1\n", encoding="utf-8")
        self.row()
        self.contents()
        self.release()
        job = self.run_waiting()
        self.assertEqual((job["status"], job["code"]), ("failed", 1))
        self.assertEqual(self.told_failed(), 1)


if __name__ == "__main__":
    main()
