from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import socket
import tempfile
import time
from pathlib import Path
from unittest import TestCase, main, mock, skipIf

REPO_ROOT = Path(__file__).resolve().parents[1]
RAMSWAP = REPO_ROOT / "skills" / "kvb-cleanup" / "scripts" / "ramswap.py"
spec = importlib.util.spec_from_file_location("kvb_ramswap", RAMSWAP)
ramswap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ramswap)
GB = 1 << 30
LATER = (ramswap.DAYS + 1) * 86400
SESSION = "01234567-89ab-cdef-0123-456789abcdef"


class Machine(TestCase):
    """A small machine of folders: a RAM disk, a register, processes and control groups."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.here = ramswap.Host(self.root / "tmp", self.root / "mounts", self.root / "proc", self.root / "groups", self.root / "rasci.json", self.root / "sessions")
        for folder in (self.here.tmp, self.here.proc / "self" / "ns", self.here.groups, self.here.sessions):
            folder.mkdir(parents=True)
        self.mounted("rw,relatime")
        self.asleep = self.enterContext(mock.patch.object(ramswap, "asleep", return_value=0.0))
        self.here.register.write_text("{}", encoding="utf-8")
        self.space(ramswap.EVERY_PROCESS)
        self.now = time.time() + LATER

    def mounted(self, options: str) -> None:
        self.here.mounts.write_text(f"tmpfs {self.here.tmp} tmpfs {options} 0 0\n", encoding="utf-8")

    def space(self, name: str) -> None:
        link = self.here.proc / "self" / "ns" / "pid"
        link.unlink(missing_ok=True)
        link.symlink_to(name)

    def scratch(self, name: str) -> Path:
        return self.sized(name, ramswap.LEAST)

    def sized(self, name: str, size: int) -> Path:
        path = self.here.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        return path

    def process(self, number: str) -> Path:
        folder = self.here.proc / number
        (folder / "fd").mkdir(parents=True)
        return folder

    def found(self) -> dict[str, str]:
        return {str(entry.path.relative_to(self.here.tmp)): entry.kept for entry in ramswap.old(self.here, self.now)}

    def expired(self) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = ramswap.expire(self.here, self.now)
        return code, out.getvalue()


class TestOld(Machine):
    def test_large_entries_nobody_used_are_old_and_small_or_used_ones_are_not(self):
        self.scratch("old/deep/file")
        self.sized("small", 10)
        read = self.scratch("read")
        os.utime(read, (self.now - 60, self.now - LATER))
        self.assertEqual(self.found(), {"old": ""})

    def test_every_session_folder_of_a_project_counts_on_its_own(self):
        agents = f"claude-{os.getuid()}"
        self.scratch(f"{agents}/-project/session/file")
        self.scratch(f"{agents}/lane/file")
        self.assertEqual(self.found(), {f"{agents}/-project/session": "", f"{agents}/lane": ""})

    def test_time_the_machine_slept_makes_nothing_old(self):
        self.scratch("old")
        self.asleep.return_value = 86400.0 + 60
        self.assertEqual(self.found(), {})

    def test_without_a_note_of_readings_only_the_folder_of_an_ended_session_may_go(self):
        session = f"claude-{os.getuid()}/-project/{SESSION}"
        self.scratch(f"{session}/file")
        self.scratch("venv/file")
        self.mounted("rw,noatime")
        self.assertEqual(self.found(), {session: "", "venv": "nobody knows whether it is read: noatime"})

    def test_folders_of_the_system_are_never_named(self):
        for name in (".X11-unix/file", "systemd-private-1/file", "ssh-1/file", "tmux-1000/file"):
            self.scratch(name)
        self.assertEqual(self.found(), {})

    def test_nothing_is_old_where_tmp_is_a_disk(self):
        self.scratch("old")
        self.here.mounts.write_text(f"/dev/sda1 {self.here.tmp} ext4 rw 0 0\n", encoding="utf-8")
        self.assertEqual(self.found(), {})

    def test_repositories_and_sockets_stay(self):
        self.scratch("clone/.git/pack")
        self.scratch("bare/objects/pack")
        (self.here.tmp / "bare" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        self.scratch("server/data")
        with socket.socket(socket.AF_UNIX) as server:
            folder = os.open(self.here.tmp / "server", os.O_RDONLY)
            self.addCleanup(os.close, folder)
            server.bind(f"/proc/self/fd/{folder}/s")
            self.assertEqual(self.found(), {"clone": "holds a repository", "bare": "holds a repository", "server": "holds a socket"})

    @skipIf(os.geteuid() == 0, "root writes everywhere")
    def test_an_entry_with_a_write_protected_folder_stays_whole(self):
        inner = self.scratch("cache/inner/file").parent
        inner.chmod(0o555)
        self.addCleanup(inner.chmod, 0o700)
        self.assertEqual(self.found(), {"cache": "holds a folder that is closed to deleting"})

    def test_an_entry_with_a_mount_inside_stays(self):
        self.scratch("mounted/file")
        inner, real = str(self.scratch("mounted/inner/file").parent), os.lstat

        def other_disk(path: str) -> os.stat_result:
            found = real(path)
            return os.stat_result((*found[:2], found.st_dev + 1, *found[3:])) if path == inner else found

        with mock.patch.object(ramswap.os, "lstat", side_effect=other_disk):
            kept = ramswap.looked(self.here.tmp / "mounted", self.now).kept
        self.assertEqual(kept, "holds a mount")

    @skipIf(os.geteuid() == 0, "root reads everything")
    def test_an_entry_with_a_closed_folder_stays(self):
        self.scratch("closed/inner/file")
        self.scratch("closed/file")
        inner = self.here.tmp / "closed" / "inner"
        inner.chmod(0)
        self.addCleanup(inner.chmod, 0o700)
        self.assertEqual(self.found(), {"closed": "cannot be read whole: Permission denied"})


class TestInUse(Machine):
    def test_what_a_process_opened_loaded_or_was_started_with_stays(self):
        paths = {name: self.scratch(f"{name}/file") for name in ("opened", "stands", "loaded", "started", "free")}
        folder = self.process("7")
        (folder / "fd" / "3").symlink_to(paths["opened"])
        (folder / "cwd").symlink_to(paths["stands"].parent)
        (folder / "maps").write_text(f"7f00-7f01 r-xp 0 0:1 9    {paths['loaded']}\n", encoding="utf-8")
        (folder / "cmdline").write_bytes(b"python3\0" + os.fsencode(paths["started"]) + b"\0")
        used = "a running process uses it"
        self.assertEqual(self.found(), {"opened": used, "stands": used, "loaded": used, "started": used, "free": ""})

    def test_the_folder_of_an_open_session_stays(self):
        project = f"claude-{os.getuid()}/-project"
        ids = {name: f"{number}{SESSION[1:]}" for number, name in enumerate(("resumed", "named", "ended"))}
        for one in ids.values():
            self.scratch(f"{project}/{one}/file")
        (self.process("7") / "cmdline").write_bytes(f"claude\0--resume\0{ids['resumed']}\0".encode())
        (self.here.sessions / "8.json").write_text(json.dumps({"sessionId": ids["named"]}), encoding="utf-8")
        used = "a running process uses it"
        self.assertEqual(self.found(), {f"{project}/{ids['resumed']}": used, f"{project}/{ids['named']}": used, f"{project}/{ids['ended']}": ""})

    def test_only_a_task_that_has_not_ended_keeps_its_folder(self):
        for name in ("caf\u00e9", "finished", "caf\u00e9-2"):
            self.scratch(name)
        self.here.register.write_text(json.dumps({"a": {"status": "running", "workdir": str(self.here.tmp / "caf\u00e9")}, "b": {"status": "done", "workdir": str(self.here.tmp / "finished")}}), encoding="utf-8")
        self.assertEqual(self.found(), {"caf\u00e9": "a task that has not ended names it", "finished": "", "caf\u00e9-2": ""})

    def test_without_a_register_nothing_is_judged(self):
        self.scratch("old")
        self.here.register.unlink()
        with self.assertRaises(FileNotFoundError):
            self.found()


class TestExpire(Machine):
    def test_only_what_may_go_is_deleted(self):
        going, single, clone = self.scratch("going/file"), self.scratch("single"), self.scratch("clone/.git/pack")
        code, said = self.expired()
        self.assertEqual((code, going.parent.exists(), single.exists(), clone.exists()), (0, False, False, True))
        self.assertIn("deleted 2 entries", said)
        self.assertEqual({line.split()[-1] for line in said.splitlines() if line.startswith("deleted  ")}, {str(going.parent), str(single)})
        self.assertIn("holds a repository", said)

    def test_a_link_goes_and_its_target_stays(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "keep").write_text("mine", encoding="utf-8")
        self.scratch("going/file")
        (self.here.tmp / "going" / "link").symlink_to(outside)
        self.assertEqual(self.expired()[0], 0)
        self.assertFalse((self.here.tmp / "going").exists())
        self.assertTrue((outside / "keep").exists())

    def test_a_folder_swapped_for_a_link_after_the_look_deletes_nothing_behind_it(self):
        outside = self.root / "outside"
        (outside / "entry").mkdir(parents=True)
        (outside / "entry" / "keep").write_text("mine", encoding="utf-8")
        (self.here.tmp / "folder").symlink_to(outside)
        listed = [ramswap.Entry(self.here.tmp / "folder" / "entry", 1, 0.0, "")]
        with mock.patch.object(ramswap, "old", return_value=listed), mock.patch.object(ramswap, "stays", return_value=""):
            code, said = self.expired()
        self.assertEqual((code, (outside / "entry" / "keep").exists()), (1, True))
        self.assertIn("failed", said)

    def test_an_entry_used_after_the_list_was_made_stays(self):
        path = self.scratch("again/file")
        listed = ramswap.old(self.here, self.now)
        os.utime(path, (self.now, self.now))
        with mock.patch.object(ramswap, "old", return_value=listed):
            code, said = self.expired()
        self.assertEqual((code, path.exists()), (0, True))
        self.assertIn("used a moment ago", said)

    def test_a_sandbox_deletes_nothing(self):
        path = self.scratch("old")
        self.space("pid:[4026533999]")
        code, said = self.expired()
        self.assertEqual((code, path.exists()), (2, True))
        self.assertIn("sandbox", said)


class TestCommand(Machine):
    def test_a_name_that_is_no_text_is_still_printed(self):
        self.scratch(os.fsdecode(b"caf\xe9.zip"))
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with mock.patch.object(ramswap, "host", return_value=self.here), mock.patch.object(ramswap.time, "time", return_value=self.now), mock.patch.object(ramswap.sys, "stdout", out):
            code = ramswap.main(["report"])
        out.seek(0)
        self.assertEqual(code, 0)
        self.assertIn("caf\\udce9.zip", out.read())


class TestHolders(Machine):
    def group(self, name: str, swap: int) -> None:
        folder = self.here.groups / name
        folder.mkdir(parents=True)
        (folder / "memory.swap.current").write_text(f"{swap}\n", encoding="utf-8")

    def test_each_program_counts_once_and_the_largest_comes_first(self):
        self.group("user.slice", 9 * GB)
        self.group("user.slice/app-gnome-code\\x2doss-12.scope", 5 * GB)
        self.group("user.slice/app-gnome-code\\x2doss-13.scope", 1 * GB)
        self.group("user.slice/docker-ab.scope", 2 * GB)
        self.assertEqual(ramswap.holders(self.here.groups), ["code-oss 6.0 GB", "container 2.0 GB", "user 1.0 GB"])

    def test_a_group_that_ends_while_it_is_read_takes_nothing_else_along(self):
        self.group("user.slice/docker-ab.scope", 2 * GB)
        self.group("user.slice/docker-cd.scope", 3 * GB)
        listed = Path.iterdir

        def ending(folder: Path):
            if folder.name == "docker-cd.scope":
                shutil.rmtree(folder)
            return listed(folder)

        with mock.patch.object(Path, "iterdir", ending):
            self.assertIn("container", ramswap.holders(self.here.groups)[0])


if __name__ == "__main__":
    main()
