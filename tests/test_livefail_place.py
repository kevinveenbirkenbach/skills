from __future__ import annotations

import contextlib
import io
import stat
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

from _livefail_support import LIVEFAIL, SAFEPLACE, LivefailCase, load

USER, OTHER, STAFF, NOBODY = 1000, 1001, 50, 65534
STATE, HOME = "/home/user/state", "/home/user"
FOLDER = Path(STATE, "agents-council")
SAFE = {"/": (0o755, 0, 0), "/home": (0o755, 0, 0), HOME: (0o755, USER, USER), STATE: (0o755, USER, USER)}
HOST = {
    "uid": USER,
    "users": (("user", USER, USER), ("eve", OTHER, OTHER)),
    "groups": ((USER, []), (OTHER, []), (STAFF, ["eve"])),
    "mapped": False,
    "listed": (),
}
OPEN_TO_GROUP = {STATE: (0o775, USER, USER)}


class TestPlace(LivefailCase):
    def closed(self, changed: dict[str, tuple[int, int, int]], script: Path, system: dict) -> bool:
        """Args:
            changed: folders of SAFE with another mode, owner and group.
            script: safeplace.py, or a part of it.
            system: what differs from HOST.
        """
        module = load(script)
        folders, given = {**SAFE, **changed}, {**HOST, **system}
        users = [SimpleNamespace(pw_name=name, pw_uid=uid, pw_gid=gid) for name, uid, gid in given["users"]]
        groups = [SimpleNamespace(gr_gid=gid, gr_mem=members) for gid, members in given["groups"]]
        with contextlib.ExitStack() as patches:
            for target, name, fake in (
                (Path, "lstat", lambda path: SimpleNamespace(**dict(zip(("st_mode", "st_uid", "st_gid"), folders[str(path)], strict=True)))),
                (module.os, "getuid", lambda: given["uid"]),
                (module.grp, "getgrall", lambda: groups),
                (module.pwd, "getpwall", lambda: users),
                (module, "mapped", lambda: given["mapped"]),
                (module, "listed", lambda path: str(path) in given["listed"]),
            ):
                patches.enter_context(unittest.mock.patch.object(target, name, fake))
            return module.closed(FOLDER)

    def test_the_folder_stays_only_where_nobody_else_can_replace_one_on_its_way(self):
        root = {place: (mode, NOBODY, NOBODY) for place, (mode, uid, _) in SAFE.items() if uid == 0}
        for name, changed, system, expected in (
            ("nobody can write", {}, {}, True),
            ("everybody can write", {STATE: (0o777, USER, USER)}, {}, False),
            ("everybody can write further up", {HOME: (0o777, USER, USER)}, {}, False),
            ("everybody can write, only the owner replaces", {STATE: (0o777 | stat.S_ISVTX, USER, USER)}, {}, True),
            ("others may write and not enter", {STATE: (0o722, USER, STAFF)}, {}, True),
            ("a group of many can write", {STATE: (0o775, USER, STAFF)}, {}, False),
            ("only a group of many can enter and write", {STATE: (0o770, USER, STAFF)}, {}, False),
            ("the folder is another user's", {STATE: (0o755, OTHER, OTHER)}, {}, False),
            ("a closed folder in another user's", {"/home": (0o755, OTHER, OTHER), HOME: (0o700, USER, USER)}, {}, False),
            ("open below a folder nobody else enters", {HOME: (0o700, USER, USER), STATE: (0o777, USER, USER)}, {}, False),
            ("open below a folder the group enters", {HOME: (0o750, USER, STAFF), STATE: (0o777, USER, USER)}, {}, False),
            ("open below a folder of the user's own group", {HOME: (0o750, USER, USER), STATE: (0o777, USER, USER)}, {}, False),
            ("a link of another user", {STATE: (stat.S_IFLNK | 0o777, OTHER, OTHER)}, {}, False),
            ("a folder of nobody on a host", root, {}, False),
            ("root in a user namespace", root, {"mapped": True}, True),
            ("the user alone is in the group", OPEN_TO_GROUP, {}, True),
            ("the group lists the user", OPEN_TO_GROUP, {"groups": ((USER, ["user"]),)}, True),
            ("the group has another number than the user", {STATE: (0o775, USER, 1002)}, {"users": (("user", USER, 1002),), "groups": ((1002, []),)}, True),
            ("the group has no name", OPEN_TO_GROUP, {"groups": ()}, False),
            ("the group lists another user", OPEN_TO_GROUP, {"groups": ((USER, ["eve"]),)}, False),
            ("a second name of the group lists another user", OPEN_TO_GROUP, {"groups": ((USER, []), (USER, ["eve"]))}, False),
            ("the group is the main one of another user too", OPEN_TO_GROUP, {"users": (("user", USER, USER), ("eve", OTHER, USER))}, False),
            ("the root of a user namespace", {HOME: (0o755, 0, 0), STATE: (0o775, 0, 0)}, {"uid": 0, "mapped": True, "users": (("root", 0, 0),), "groups": ((0, []),)}, False),
            ("root on a host", {HOME: (0o755, 0, 0), STATE: (0o775, 0, 0)}, {"uid": 0, "users": (("root", 0, 0),), "groups": ((0, []),)}, True),
            ("an access list lets others write", OPEN_TO_GROUP, {"listed": [STATE]}, False),
            ("an access list lets others read", {}, {"listed": [HOME, STATE]}, True),
        ):
            with self.subTest(name=name):
                self.assertIs(self.closed(changed, SAFEPLACE, system), expected)

    def test_what_the_system_says_of_a_folder(self):
        module = load(SAFEPLACE)
        for answer, expected in ((["user.x", "system.posix_acl_access"], True), (["user.x"], False), (OSError, False), (AttributeError, False)):
            asked = {"side_effect": answer} if isinstance(answer, type) else {"return_value": answer}
            with self.subTest(answer=answer), unittest.mock.patch.object(module.os, "listxattr", create=True, **asked):
                self.assertIs(module.listed(FOLDER), expected)
        for text, expected in (("         0          0 4294967295\n", False), ("      1000       1000          1\n", True), (OSError, False)):
            read = {"side_effect": text} if text is OSError else {"return_value": text}
            with self.subTest(text=text), unittest.mock.patch.object(Path, "read_text", **read):
                self.assertIs(module.mapped(), expected)

    def test_a_file_an_install_still_writes_never_calls_an_open_place_closed(self):
        lines = SAFEPLACE.read_text(encoding="utf-8").splitlines(keepends=True)
        written = self.folder / "safeplace.py"
        for kept in range(len(lines)):
            written.write_text("".join(lines[:kept]), encoding="utf-8")
            for changed in ({HOME: (0o777, USER, USER)}, {"/home": (0o777, 0, 0), HOME: (0o700, USER, USER)}, {"/home": (0o700, OTHER, OTHER)}):
                with self.subTest(kept=kept, changed=changed), contextlib.suppress(SyntaxError, AttributeError):
                    self.assertIsNot(self.closed(changed, written, {}), True)

    def test_a_job_gets_no_plugin_from_a_place_others_can_take(self):
        self.folder.parent.chmod(0o755)
        for mode, given in ((0o777, False), (0o755, True), (0o777, False), (0o700, True)):
            self.state.chmod(mode)
            told = io.StringIO()
            with self.subTest(mode=oct(mode)), contextlib.redirect_stderr(told):
                self.assertEqual(load(LIVEFAIL).environment(self.plain, self.live) != self.plain, given)
                self.assertEqual(len(told.getvalue().splitlines()), 0 if given else 1)

    def test_a_link_to_the_state_folder_is_no_part_of_the_path_of_a_job(self):
        link = self.folder / "link"
        link.symlink_to(self.state)
        with unittest.mock.patch.dict("os.environ", {"XDG_STATE_HOME": str(link)}):
            path = load(LIVEFAIL).environment(self.plain, self.live)["PYTHONPATH"]
        self.assertIn(str(self.state), path)
        self.assertNotIn(str(link), path)


if __name__ == "__main__":
    unittest.main()
