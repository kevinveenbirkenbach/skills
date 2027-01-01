from __future__ import annotations

import json
import re
import unittest
from collections.abc import Iterator
from pathlib import Path

PIN = Path(__file__).resolve().parents[1] / "skills" / "kvb-release-cut" / "pin.json"
SEGMENT = r"(?!\.\.?(?![a-z0-9_.-]))[a-z0-9_.-]{1,64}"
RELATIVE = rf"{SEGMENT}(?:/{SEGMENT})+"
PLACE = rf"(?:~/\.local/share|/usr|/opt)(?:/{SEGMENT})+"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
COMMIT = r"[0-9a-f]{40}"
SHA256 = r"[0-9a-f]{64}"
DIGESTS = (rf"{RELATIVE}\.(?:py|json)", SHA256)
PROGRAM = {"path": PLACE, "sha256": SHA256}
SHAPE = {
    "quality": {"repository": r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+", "tag": f"v{VERSION}", "commit": COMMIT},
    "upstream": COMMIT,
    "medusa": PLACE,
    "interpreter": PROGRAM,
    "node": PROGRAM,
    "package": {"root": PLACE, "files": DIGESTS},
    "audit": rf"{RELATIVE}\.py",
    "lock": rf"{RELATIVE}\.json",
    "upstream_dir": RELATIVE,
    "files": DIGESTS,
    "pkgmgr": {"fix": r"[a-z]+/[a-z0-9-]+", "minimum": VERSION, "two_steps": VERSION},
}
PLANTED = "Planted Value 1!"
HOST_DIGESTS = (("interpreter", "sha256"), ("node", "sha256"))
UNPINNED = tuple("/".join(("pin", *path)) for path in HOST_DIGESTS)


def once(pairs: list[tuple[str, object]]) -> dict:
    names = [name for name, _ in pairs]
    if len(set(names)) != len(names):
        raise ValueError(f"a field stands twice among {names}")
    return dict(pairs)


def faults(found: object, shape: object, where: str) -> list[str]:
    """Args:
        found: a value of the pin.
        shape: the form it must have: a pattern for a text, a (name pattern,
            value pattern) pair for a table of files, a dict for the fields.
        where: the place of found, named in a fault.

    Returns:
        The places whose name or value has another form.
    """
    if isinstance(shape, str):
        return [] if fits(found, shape, where) else [where]
    if not isinstance(found, dict):
        return [where]
    if isinstance(shape, tuple):
        return table_faults(found, shape, where)
    if found.keys() != shape.keys():
        return [f"{where}: {sorted(found.keys() ^ shape.keys())}"]
    return [fault for name, inner in shape.items() for fault in faults(found[name], inner, f"{where}/{name}")]


def fits(found: object, pattern: str, where: str) -> bool:
    if found is None:
        return where in UNPINNED
    return isinstance(found, str) and bool(re.fullmatch(pattern, found))


def table_faults(found: dict, shape: tuple, where: str) -> list[str]:
    return [f"{where}/{name}" for name, value in found.items() if not re.fullmatch(shape[0], name) or faults(value, shape[1], where)]


def places(found: object, path: tuple[str, ...]) -> Iterator[tuple[str, ...]]:
    yield path
    if isinstance(found, dict):
        for name, value in found.items():
            yield from places(value, (*path, name))


def at(document: dict, path: tuple[str, ...]) -> object:
    for name in path:
        document = document[name]
    return document


def read(text: str) -> dict:
    return json.loads(text, object_pairs_hook=once)


class TestPin(unittest.TestCase):
    def setUp(self):
        self.text = PIN.read_text(encoding="utf-8")

    def pin(self) -> dict:
        return read(self.text)

    def test_the_pin_holds_only_known_fields_each_of_its_form(self):
        self.assertEqual(faults(self.pin(), SHAPE, "pin"), [])

    def test_a_value_of_another_form_is_found_in_every_place(self):
        others = (PLANTED, "hunter2secretpassword", "/home/jane.doe/.secrets/sk_live_4ec39", "~/.local/share/../../.ssh/id_rsa",
                  "../../../etc/shadow", "https://user:word@github.com/o/r", "", 7, None, [PLANTED], {"a": PLANTED})
        for path in [path for path in places(self.pin(), ()) if path]:
            for other in [other for other in others if other is not None or path not in HOST_DIGESTS]:
                document = self.pin()
                at(document, path[:-1])[path[-1]] = other
                self.assertNotEqual(faults(document, SHAPE, "pin"), [], (path, other))

    def test_a_host_digest_may_be_null_until_it_is_pinned(self):
        for path in HOST_DIGESTS:
            with self.subTest(path=path):
                document = self.pin()
                at(document, path[:-1])[path[-1]] = None
                self.assertEqual(faults(document, SHAPE, "pin"), [])

    def test_a_field_nobody_knows_and_a_renamed_one_are_found_in_every_object(self):
        for path in [path for path in places(self.pin(), ()) if isinstance(at(self.pin(), path), dict)]:
            added, renamed = self.pin(), self.pin()
            at(added, path)[PLANTED] = "0" * 64
            table = at(renamed, path)
            table[PLANTED] = table.pop(next(iter(table)))
            for document in (added, renamed):
                self.assertNotEqual(faults(document, SHAPE, "pin"), [], path)

    def test_a_field_written_twice_cannot_hide_a_value(self):
        openings = [found.end() for found in re.finditer(r"\{", self.text)]
        self.assertTrue(openings)
        for opening in openings:
            field = re.match(r'\s*"([^"]+)"', self.text[opening:])
            with self.subTest(field=field[1]), self.assertRaises(ValueError):
                read(f'{self.text[:opening]}"{field[1]}": "{PLANTED}",{self.text[opening:]}')


if __name__ == "__main__":
    unittest.main()
