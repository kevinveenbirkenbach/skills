"""Write every test failure of a pytest run the moment it happens.

Usage:
    KVB_LIVEFAIL=FILE PYTHONPATH=<folder of this file> pytest -p livefail ...
        (before any other -p: until it is loaded, queue.py of that folder
        takes the place of the standard library's queue)
    livefail.py show FILE

Environment:
    KVB_LIVEFAIL: the file every failure or error in setup, call or teardown
        is appended to, one JSON line each: {"at": UTC time, "done": tests
        reported so far by all workers, "all": tests of the run, "test": its
        id, a subtest's with its parameters, "phase": as pytest names it, so
        `???` for a test whose pytest-xdist worker died, "error"}. Made with
        mode 0600 at the start of the run. A file that cannot be written
        gives one warning in pytest's output, never another exit code.
        Without the variable nothing is written.

Args:
    show FILE: one line per failure: percent of the run, test, first line of
        the error.

Exit codes:
    0 shown, 2 usage error or a file it cannot read.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import secrets
import stat
import sys
from collections.abc import Callable

# Trip-wire: a failing test's report comes before its monkeypatch is undone, so what writes it is bound here.
from json import dumps
from os import close, write
from os import open as open_fd
from pathlib import Path
from time import gmtime, strftime
from types import ModuleType

NAME = "livefail"
VARIABLE = "KVB_LIVEFAIL"
LEAKS = Path(__file__).resolve().parents[2] / "kvb-check-leaks" / "scripts" / "leaks.py"
MASK = "[masked]"
LINES = 20
CHARS = 2000
WINDOW = 2 * CHARS
CUT = r"\.\.\.|\[\d+ chars\]"
CUT_WORD = 8
COLOUR = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
QUOTED = re.compile(r"\\++(?=['\"])")
PRINTED = re.compile(r"(?:(?<=\s)|(?<=\\[nt]))['\"]\n +['\"]|['\"]\n +b['\"]")
NEWLINE = "\0\n"
MARKED = r"\0?\nE? *+"
DIFFED = r"(?:\0?\n(?:E |  |[-+?] )[^\n]*|\0?\n(?=\0?\n[-+?] ))"
HEADLESS = re.compile(rf"(Skipping \d+ identical [^\n]*){DIFFED}*")
SPLIT = r"(?:(?:(?<=\s)|(?<=\\t))['\"]{0} *['\"]|['\"]{0} *b['\"])"
WRAPPED = re.compile(r"(?m)^(E? *+([-+]?).*)" + SPLIT.format(MARKED + r"\2"))
OTHERS = rf"(?:{MARKED}(?:[-+?] .*|(?=\0?\n))){{0,{LINES}}}?{MARKED}[-+]?"
TORN = re.compile(rf"(?m)^.*(?={SPLIT.format(OTHERS)}).*{DIFFED}+")
ESCAPE = re.compile(r"\\x1b\[[0-9;]*m|\\[abfrtv0]|\\x[0-9a-f]{2}|\\u[0-9a-f]{4}")
SHORTENED = re.compile(rf"(?<![^\s'\"])(?:[^\s'\"]*['\"]?(?:{CUT}))+[^\s'\"]*(?:['\"]?\s*[:=]?\s*['\"][^\s'\"]+)?")
OF_SUBTESTS = re.compile(r"contains \d+ failed subtests?")
LOADED = re.compile(rf"(?:^|\s)-p\s*{NAME}(?=\s|$)")


def leaks() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_livefail_leaks", LEAKS)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def unprinted(text: str) -> str:
    """Returns:
        text without what pytest, unittest and pprint add when they print
        it and a pattern does not see through: colours, repr's backslash
        before a quote, `\\n` for a line end (it becomes NEWLINE), a literal
        wrapped over several lines (PRINTED, in a diff WRAPPED). What cannot
        be put together again is left out, because the part that tells a
        secret may be missing: a diff below `Skipping N identical`
        (HEADLESS), and one from a literal on that other lines interrupt
        (TORN).
    """
    text = PRINTED.sub("", QUOTED.sub("", COLOUR.sub("", text))).replace("\\n", NEWLINE)
    while (joined := WRAPPED.sub(r"\1", text)) != text:
        text = joined
    return TORN.sub(MASK, HEADLESS.sub(r"\1", text))


def clipped(text: str, end: bool) -> str:
    """Args:
        end: whether the end of text is kept, else its start.

    Returns:
        At most WINDOW characters of text, without the line at its start or
        the word at its end the cut went through: half a key, or a password
        without its name, matches no pattern any more.
    """
    if len(text) <= WINDOW:
        return text
    whole = re.search(r"(?s)\n.*", text[-WINDOW:]) if end else re.search(r"(?s).*\s", text[:WINDOW])
    return whole[0].strip() if whole else ""


def masked(text: str, patterns: ModuleType, end: bool) -> str:
    """Args:
        patterns: the loaded leaks.py of kvb-check-leaks.
        end: whether clipped() keeps the end of text.

    Returns:
        clipped() and unprinted() text with every SHAPES match, ASSIGNED
        value and random_word() run replaced by MASK; so is a word of
        CUT_WORD or more characters that pytest or unittest cut (SHORTENED),
        with the value behind it, because the cut may hide what tells a
        password. From a private key's header on nothing stays: the pattern
        names the header alone.
    """
    text = unprinted(text)
    header = patterns.SHAPES["private-key"].search(text)
    # Trip-wire: the url-login pattern takes quadratic time on a long run of letters, so text is clipped first.
    text = clipped(text[:header.start()] + MASK if header else text, end)
    # Trip-wire: in `\tAKIA` the t of the escape hides the key's start from the patterns, so a NUL parts them.
    text = ESCAPE.sub("\\g<0>\0", text)
    text = patterns.ASSIGNED.sub(lambda found: found[0].replace(found[1], MASK), text)
    text = SHORTENED.sub(lambda word: MASK if len(re.sub(CUT, "", word[0])) >= CUT_WORD else word[0], text)
    for shape in patterns.SHAPES.values():
        text = shape.sub(MASK, text)
    return patterns.WORD.sub(lambda word: MASK if patterns.random_word(word[0]) else word[0], text).replace(NEWLINE, "\\n").replace("\0", "")


def reason(report: object) -> str:
    """Args:
        report: a failed pytest report.

    Returns:
        The first line of the message pytest's own summary names
        (reprcrash), else of the first line pytest marks with E, else of the
        whole text.
    """
    crash = getattr(report.longrepr, "reprcrash", None)
    text = crash.message if crash else str(report.longrepr)
    lines = [line for line in text.splitlines() if line.strip()] or [""]
    marked = [] if crash else [line[1:].strip() for line in lines if line.startswith("E ")]
    return (marked or lines)[0]


def short(report: object, patterns: ModuleType) -> str:
    """Returns:
        reason() and the last lines pytest prints for the failure, masked(),
        together at most LINES lines and CHARS characters.
    """
    first = masked(reason(report), patterns, end=False)[:CHARS // 2]
    last = masked(report.longreprtext, patterns, end=True).splitlines()[1 - LINES:]
    rest = "\n".join(line for line in last if line != first)
    return f"{first}\n{rest[len(first) + 1 - CHARS:]}".rstrip()


class Recorder:
    """The pytest hooks that write; registered in the process that reports, never in a pytest-xdist worker.

    Args:
        taken: what withdraw() took out of the environment, VARIABLE among
            it; it goes back at the end of the run.
    """

    def __init__(self, taken: dict[str, str]) -> None:
        self.taken = taken
        self.path = os.path.abspath(taken[VARIABLE])
        self.patterns = None
        self.warned = False
        self.done: set[str] = set()

    def append(self, line: bytes) -> None:
        # Trip-wire: opened for each line, because a test may close every descriptor and open files of its own;
        # O_NONBLOCK, because a named pipe nobody reads would hold up the run.
        file = open_fd(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NONBLOCK | os.O_NOFOLLOW, 0o600)
        try:
            write(file, line)
        finally:
            close(file)

    def warn(self, error: Exception) -> None:
        reporter = self.session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None and not self.warned:
            reporter.ensure_newline()
            reporter.write_line(f"{NAME}: cannot write to {self.path}: {error}; failures show at the end of the run only")
        self.warned = True

    def pytest_sessionstart(self, session: object) -> None:
        self.session = session
        try:
            self.append(b"")
            if os.path.isfile(self.path):
                os.chmod(self.path, 0o600)
            self.patterns = leaks()
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a raising hook would end the whole test run
            self.warn(error)

    def pytest_runtest_logreport(self, report: object) -> None:
        if report.when != "setup" or not report.passed:
            self.done.add(report.nodeid)
        if not report.failed or self.patterns is None or isinstance(report.longrepr, str) and OF_SUBTESTS.fullmatch(report.longrepr):
            return
        try:
            self.append(dumps(self.row(report)).encode() + b"\n")
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a raising hook would end the whole test run
            self.warn(error)

    def row(self, report: object) -> dict:
        name, bracket, parameters = report.nodeid.partition("[")
        subtest = report.head_line.removeprefix(report.location[2])
        # Trip-wire: pytest joins parameters with `-`, and a random one beside plain words looks less random.
        parts = masked(bracket + parameters + subtest, self.patterns, end=False).split("-")
        return {
            "at": strftime("%Y-%m-%dT%H:%M:%S+00:00", gmtime()),
            "done": len(self.done),
            "all": self.session.testscollected,
            "test": name + "-".join(masked(part, self.patterns, end=False) for part in parts),
            "phase": report.when,
            "error": short(report, self.patterns),
        }

    def pytest_unconfigure(self) -> None:
        os.environ.update(self.taken)


def own(entry: str) -> bool:
    return os.path.abspath(entry) == os.path.dirname(os.path.abspath(__file__))


def withdraw() -> dict[str, str]:
    """Returns:
        The variables that loaded this plugin, with the values they had:
        VARIABLE is gone from the environment now, the others are left
        without this plugin, so a program a test starts finds none of it.
    """
    # Trip-wire: this folder holds a queue.py, which on PYTHONPATH takes the place of the standard library's queue.
    # The plugin must stay importable for a pytest-xdist worker, so on sys.path the folder goes last.
    sys.path.sort(key=own)
    taken = {name: os.environ.pop(name) for name in (VARIABLE, "PYTHONPATH", "PYTEST_ADDOPTS") if name in os.environ}
    left = {
        "PYTHONPATH": os.pathsep.join(entry for entry in taken.get("PYTHONPATH", "").split(os.pathsep) if not own(entry)),
        "PYTEST_ADDOPTS": LOADED.sub("", taken.get("PYTEST_ADDOPTS", "")),
    }
    os.environ.update({name: value for name, value in left.items() if value})
    return taken


def pytest_addoption(pluginmanager: object) -> None:
    taken = withdraw()
    if taken.get(VARIABLE):
        pluginmanager.register(Recorder(taken), f"{NAME}-recorder")


def placed(target: Path, make: Callable[[Path], object]) -> None:
    new = target.with_name(f".{target.name}.{secrets.token_hex(8)}")
    make(new)
    new.replace(target)


def environment(env: dict[str, str], path: Path) -> dict[str, str]:
    """Args:
        env: the environment of a job that may start pytest.
        path: the file its failures go to, in a folder that exists.

    Returns:
        env with all that loads this plugin in every pytest of the job: a
        folder beside path goes on PYTHONPATH that holds a link to this file
        and names it as an installed pytest plugin. env itself, after a
        warning on stderr, when that folder cannot be made.
    """
    # Trip-wire: this file's own folder would give every Python of the job queue.py for the standard library's queue,
    # and `-p livefail` in PYTEST_ADDOPTS would end every pytest of a job that sets a PYTHONPATH of its own.
    source, path = Path(__file__).resolve(), path.absolute()
    folder = path.parent / NAME
    link, info = folder / f"{NAME}.py", folder / f"{NAME}-1.dist-info"
    try:
        for made in (folder, info):
            made.mkdir(mode=0o700, exist_ok=True)
            found = made.lstat()
            if not stat.S_ISDIR(found.st_mode) or found.st_uid != os.geteuid() or found.st_mode & 0o022:
                raise PermissionError(f"others can write to {made}")
        if link.resolve() != source or not (info / "entry_points.txt").exists():
            placed(link, lambda new: new.symlink_to(source))
            placed(info / "METADATA", lambda new: new.write_text(f"Name: {NAME}\nVersion: 1\n", encoding="utf-8"))
            placed(info / "entry_points.txt", lambda new: new.write_text(f"[pytest11]\n{NAME} = {NAME}\n", encoding="utf-8"))
    except OSError as error:
        print(f"{NAME}: failures of this job show at its end only: {error}", file=sys.stderr)
        return env
    return {**env, VARIABLE: str(path), "PYTHONPATH": os.pathsep.join(filter(None, (env.get("PYTHONPATH"), str(folder))))}


def shown(row: dict) -> str:
    """Returns:
        Percent of the run, test and first line of the error of one failure,
        a character a terminal would act on replaced by `?`.
    """
    first = row["error"].partition("\n")[0]
    text = f"{100 * row['done'] // max(1, row['all']):3d} %  {row['test']}  {first}"
    return "".join(char if char.isprintable() else "?" for char in text)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Show the failures a pytest run wrote so far.")
    parser.add_argument("command", choices=["show"])
    parser.add_argument("file", type=Path)
    file = parser.parse_args(argv).file
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as error:
        print(f"{NAME}: cannot read {file}: {error}", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(errors="replace")
    for number, line in enumerate(lines, start=1):
        try:
            text = shown(json.loads(line))
        except (ValueError, KeyError, TypeError, AttributeError):
            print(f"{NAME}: line {number} of {file} is no whole failure", file=sys.stderr)
        else:
            print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
