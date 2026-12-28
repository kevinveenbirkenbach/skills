#!/usr/bin/env python3
"""Write every test failure of a pytest run the moment it happens.
KVB_LIVEFAIL=FILE PYTHONPATH=<folder of this file> python3 -B -m pytest -p livefail ...
livefail.py show FILE

Environment:
    KVB_LIVEFAIL: the file every failure or error in setup, call or teardown
        is appended to, one JSON line each: {"at": UTC time, "done": tests
        reported so far by all workers, "all": tests of the run, "test": its
        id, a subtest's with its parameters, "phase": as pytest names it, so
        `???` for a test whose pytest-xdist worker died, "error"}. Made with
        mode 0600 at the start of the run. A file that cannot be written
        gives one warning in pytest's output, never another exit code.
        Without the variable nothing is written. Only a key or a password
        that kvb-check-leaks has a pattern for is replaced, and every word of
        8 or more characters where pytest or unittest cut a text: a password
        of plain words that stands without its name stays, so does other
        personal data, and whoever sets the variable deletes the file. Looked
        for are in a test's name only keys of a fixed form, for a password's
        name 20000 characters at both ends, for a private key its whole header.
    XDG_STATE_HOME, HOME: environment() makes its folder below them.

Args:
    show FILE: one line per failure: percent of the run, test, first line of
        the error.

Exit codes:
    0 shown, 2 usage error or a file it cannot read.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import secrets
import stat
import sys
import time
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

dumps, gmtime, strftime = json.dumps, time.gmtime, time.strftime
open_fd, close, fchmod, fstat, geteuid, write = os.open, os.close, os.fchmod, os.fstat, os.geteuid, os.write

NAME = "livefail"
VARIABLE = "KVB_LIVEFAIL"
VERSION = "1+kvb.local"
SKILLS = Path(__file__).resolve().parents[2]
LEAKS = SKILLS / "kvb-check-leaks" / "scripts" / "leaks.py"
COUNCILROOT = SKILLS / "kvb-org-organize" / "scripts" / "councilroot.py"
MASK = "[masked]"
LINES, CHARS = 20, 2000
SEARCHED = 10 * CHARS
CUT_WORD = 8
CUT = r"\.\.\.|\[\d+ chars\]"
LETTER = r"(?:(?!\\n)[^\s'\"])"
VALUE = r"(?:['\"]? *[:=]? *['\"][^\s'\"]+)?"
LINE = rf"[-+ ]*(?![-+ ]){LETTER}{{{CUT_WORD},}}(?=\\+n|['\"\n])"
CUT_OFF = (
    re.compile(rf"(?<![^\s'\"])((?:{LETTER}*['\"]?(?:{CUT}))+{LETTER}*{VALUE})"),
    re.compile(rf"(?:{CUT})(?:(?!\\n)[^\n])*((?:\n|(?<!\\)\\+n){LINE}(?:(?:\n|\\+n){LINE})*)"),
    re.compile(rf"(?:{CUT})n?[-+ ]+(?![-+ ])({LETTER}{{{CUT_WORD},}})(?=\\+n|\n)"),
)
DIFF = r"((?:\n(?:E |[-+?|\0 ])[^\n]*)*)"
SKIPPED = {
    re.compile(rf"(?:is contained here:|Skipping \d+ identical leading)[^\n]*{DIFF}"): re.compile(rf"(?m)^(?!.*Skipping \d)[E|\0 ]*[-+]?[\0 ]*([^\s'\"]*{VALUE})"),
    re.compile(rf"Skipping \d+ identical trailing[^\n]*{DIFF}"): re.compile(r"(?m)([^\s'\"]+)['\"]?$"),
}
COLOUR = re.compile(r"(?:\x1b\[[0-?]*[ -/]*[@-~])+")
NO_COLOUR = re.compile("\0")
BACKSLASHES = re.compile(r"(?<!\\)\\+(?=[^\w\\\n])")
DOUBLED = re.compile(r"(?<=['\"])['\"]+")
LINE_END = re.compile(r"(?<!\\)\\+n")
ESCAPE = re.compile(r"(?<!\\)\\+(?:(?:x1b|u001b)\[[0-?]*[ -/]*[@-~]|[abfrtv0]|x[0-9a-f]{2}|u[0-9a-f]{4}|U[0-9a-f]{8})")
MARGIN = re.compile(r"(?m)^ *(?:E(?: *\|)?|\|)(?= |$)")
WRAPPED = re.compile(r"['\"]\n +['\"]")
WRAPPED_IN_DIFF = re.compile(r"['\"]\n(?: *\n)* *[-+]? *b?['\"]")
SIDES = (re.compile(r"(?m)^ *[+?] .*\n?"), re.compile(r"(?m)^ *[-?] .*\n?"))
SIGN = re.compile(r"(?m)^ *[-+] ")
PART = "[A-Za-z0-9+=_]"
PARAMETER = tuple(re.compile(rf"(?=(?<!{PART})({PART}+(?:-{PART}+){{{dashes}}})(?!{PART}))") for dashes in range(4))
OF_SUBTESTS = re.compile(r"contains \d+ failed subtests?")
LOADED = re.compile(rf"(?:^|\s)-p\s*{NAME}(?=\s|$)")


def neighbour(script: Path, last: str) -> ModuleType:
    """Args:
        script: loaded without a __pycache__ in a skill an install may remove.
        last: its last function.

    Raises:
        ImportError: last is missing, as in a script an install still writes.
    """
    spec = importlib.util.spec_from_file_location(f"kvb_livefail_{script.stem}", script)
    spec.loader.set_data = lambda *_, **__: None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    if not hasattr(loaded, last):
        raise ImportError(f"{script} is only half there")
    return loaded


def without(view: tuple[str, list[int]], pattern: re.Pattern, new: str) -> tuple[str, list[int]]:
    """Args:
        view: a text, and for each of its characters the place it has in
            the text all views are made of.

    Returns:
        view with new in place of every match of pattern.
    """
    text, places = view
    parts, kept, at = [], [], 0
    for found in pattern.finditer(text):
        parts += [text[at:found.start()], new]
        kept += places[at:found.start()] + [places[found.start()]] * len(new)
        at = found.end()
    return "".join([*parts, text[at:]]), kept + places[at:]


def views(text: str) -> dict[str, list[int]]:
    """Args:
        text: a piece of what uncoloured() returns.

    Returns:
        text as it is, and as it was before pytest, unittest and pprint
        printed it, because they hide a secret from the patterns: they put
        `\\t`, `\\n` or a colour before a key, a backslash before a quote and
        a quote behind another, wrap a literal over several lines and put
        the lines of the other side of a diff between them. Each comes with
        the places of its characters in text.
    """
    def opened(view: tuple[str, list[int]]) -> tuple[str, list[int]]:
        return without(without(without(view, LINE_END, "\n"), ESCAPE, " "), MARGIN, "")

    given = text, list(range(len(text)))
    quoted = without(without(given, NO_COLOUR, ""), BACKSLASHES, "")
    plain, joined = opened(quoted), opened(without(quoted, WRAPPED, ""))
    sides = [without(without(without(joined, side, ""), WRAPPED_IN_DIFF, ""), SIGN, "") for side in SIDES]
    return dict([without(given, NO_COLOUR, " "), plain, without(plain, DOUBLED, ""), *sides])


class Secrets:
    """What must not be shown of one report.

    Args:
        patterns: the loaded leaks.py of kvb-check-leaks.
        texts: every text of the report, as uncoloured() returns it. An
            ASSIGNED value or the password of a url-login match in one of
            them is hidden in all of them, because another line may show it
            without the name that tells it.
    """

    def __init__(self, patterns: ModuleType, texts: list[str]) -> None:
        self.patterns = patterns
        found = set()
        for text in texts:
            for start in range(0, len(text), CHARS):
                for view in views(text[start:start + 2 * CHARS]):
                    found.update(patterns.ASSIGNED.findall(view))
                    found.update(login[0].split(":", 2)[2][:-1] for login in patterns.SHAPES["url-login"].finditer(view))
        self.values = [value for value in found if len(value) >= CUT_WORD]

    def random_spans(self, text: str) -> Iterator[tuple[int, int]]:
        """Returns:
            Start and end of every random_word() in text, also between the
            `-` pytest joins the parameters of a test with.
        """
        whole = self.patterns.WORD
        for pattern in (whole, *PARAMETER):
            words = ((found.span(pattern.groups), found[pattern.groups]) for found in pattern.finditer(text))
            yield from (span for span, word in words if whole.fullmatch(word) and self.patterns.random_word(word))

    def spans(self, text: str) -> Iterator[tuple[int, int]]:
        """Returns:
            Start and end of every SHAPES match, ASSIGNED value and one of
            self.values in text, its random_spans(), and every word of
            CUT_WORD or more characters that pytest or unittest cut
            (CUT_OFF), because the cut may hide what tells a secret: with
            the value behind it, and with the lines below it that are one
            word, as in a private key. From a private key's header on it is
            all of text: the pattern names the header alone.
        """
        for name, shape in self.patterns.SHAPES.items():
            yield from ((found.start(), len(text) if name == "private-key" else found.end()) for found in shape.finditer(text))
        for value in self.values:
            yield from (found.span() for found in re.finditer(re.escape(value), text))
        for pattern in (self.patterns.ASSIGNED, *CUT_OFF):
            yield from (found.span(1) for found in pattern.finditer(text) if len(re.sub(CUT, "", found[1])) >= CUT_WORD)
        yield from self.random_spans(text)

    def far_spans(self, text: str, low: int, high: int) -> Iterator[tuple[int, int]]:
        """Returns:
            Start and end of what must be hidden between low and high because
            of a line anywhere in text: the first or last word of the lines
            of a diff pytest skipped the start or the end of (SKIPPED), which
            counts as cut, and all below a private key's header.
        """
        for skipped, word in SKIPPED.items():
            for diff in skipped.finditer(text):
                yield from (found.span(1) for found in word.finditer(text, max(low, diff.start(1)), min(high, diff.end(1))) if len(found[1]) >= CUT_WORD)
        header = self.patterns.SHAPES["private-key"].search(text)
        if header and header.start() < high:
            yield max(low, header.start()), high

    def masked(self, text: str, start: int, end: int) -> str:
        """Returns:
            text[start:end] with MASK in place of every secret. CHARS more
            characters on both sides are looked at, because half a key
            matches no pattern.
        """
        low, high = max(0, start - CHARS), min(len(text), end + CHARS)
        hidden = bytearray(high - low)
        for view, places in views(text[low:high]).items():
            for first, last in self.spans(view):
                for place in places[first:last]:
                    hidden[place] = True
        for first, last in self.far_spans(text, low, high):
            hidden[first - low:last - low] = b"\1" * (last - first)
        runs = re.finditer(rb"\x00+|\x01+", hidden[start - low:end - low])
        return "".join(MASK if run[0][0] else text[start + run.start():start + run.end()] for run in runs).replace("\0", "")


def uncoloured(text: str) -> str:
    """Returns:
        text with a NUL for each colour, so that the words on both sides stay
        apart, and with `\\x00` for a NUL of its own.
    """
    return COLOUR.sub("\0", text.replace("\0", r"\x00"))


def reason(report: object) -> tuple[str, int, int]:
    """Args:
        report: a failed pytest report.

    Returns:
        The message pytest's own summary names (reprcrash), else the whole
        text of the report, uncoloured(), with the start and the end of its
        first line, without a message of the first one pytest marks with E.
    """
    crash = getattr(report.longrepr, "reprcrash", None)
    text = uncoloured(crash.message if crash else str(report.longrepr))
    found = not crash and re.search(r"(?m)^E +(\S[^\r\n]*)", text) or re.search(r"(\S[^\r\n]*)", text)
    start, end = found.span(1) if found else (0, 0)
    return text, start, end


def short(report: object, secret: Secrets) -> str:
    """Returns:
        The first line reason() names and the last lines pytest prints for
        the failure, masked() and without colours, together at most LINES
        lines and CHARS characters.
    """
    text, start, end = reason(report)
    first = secret.masked(text, start, min(end, start + CHARS // 2))[:CHARS // 2]
    text = uncoloured(report.longreprtext)
    lines = "".join(text[-CHARS:].splitlines(keepends=True)[1 - LINES:])
    last = secret.masked(text, len(text) - len(lines), len(text)).splitlines()
    rest = "\n".join(line for line in last if line != first)
    return f"{first}\n{rest[len(first) + 1 - CHARS:]}".rstrip()


class Recorder:
    """The pytest hooks that write; registered in the process that reports, never in a pytest-xdist worker.

    Args:
        taken: what withdraw() took out of the environment, VARIABLE among
            it; it goes back at the end of a run that was configured.
    """

    def __init__(self, taken: dict[str, str]) -> None:
        self.ends = KeyboardInterrupt, SystemExit, importlib.import_module("pytest").exit.Exception
        self.taken = taken
        self.path = os.path.abspath(taken[VARIABLE])
        self.patterns = None
        self.warned = False
        self.cut = False
        self.done: set[str] = set()

    def append(self, line: bytes) -> None:
        """Args:
            line: what to add to the file, which is opened for each line, as
                a test may close every descriptor. It gets a line of its own
                also behind one the file took only a part of.

        Raises:
            OSError: the file cannot be opened or takes only a part of line.
            PermissionError: it is no plain file of this user with one name.
        """
        file = open_fd(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NONBLOCK | os.O_NOFOLLOW, 0o600)
        try:
            found = fstat(file)
            if not stat.S_ISREG(found.st_mode) or found.st_uid != geteuid() or found.st_nlink > 1:
                raise PermissionError("it is no file of this user alone")
            fchmod(file, 0o600)
            line = b"\n" * self.cut + line
            self.cut = write(file, line) < len(line)
        finally:
            close(file)
        if self.cut:
            raise OSError("only a part of the line was written")

    def warn(self, error: BaseException) -> None:
        """Tells error once in a run, in the words of traceback: str() of a test's own may raise."""
        reporter = self.session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None and not self.warned:
            reporter.ensure_newline()
            told = next(line for line in traceback.format_exception_only(type(error), error) if line[0] != " ")
            reporter.write_line(f"{NAME}: cannot write to {self.path}: {told.strip()}; failures show at the end of the run only")
        self.warned = True

    def attempt(self, step: Callable[[], None]) -> None:
        """Raises:
            BaseException: only what is meant to end the run (self.ends). All
                else goes to warn(): a hook that raises ends the whole run,
                whatever a test has patched to raise.
        """
        try:
            step()
        except BaseException as error:
            if isinstance(error, self.ends):
                raise
            self.warn(error)

    def begin(self) -> None:
        patterns = neighbour(LEAKS, "main")
        self.append(b"")
        self.patterns = patterns

    def pytest_sessionstart(self, session: object) -> None:
        self.session = session
        self.attempt(self.begin)

    def pytest_runtest_logreport(self, report: object) -> None:
        """Writes with functions bound on import, as what a test patched is undone after its report."""
        if report.when != "setup" or not report.passed:
            self.done.add(report.nodeid)
        if not report.failed or self.patterns is None or isinstance(report.longrepr, str) and OF_SUBTESTS.fullmatch(report.longrepr):
            return
        self.attempt(lambda: self.append(dumps(self.row(report)).encode() + b"\n"))

    def row(self, report: object) -> dict:
        name, bracket, parameters = report.nodeid.partition("[")
        parameters = uncoloured(bracket + parameters + report.head_line.removeprefix(report.location[2]))
        message, start, _ = reason(report)
        text = uncoloured(report.longreprtext)
        secret = Secrets(self.patterns, [parameters[:SEARCHED], parameters[-SEARCHED:], message[start:start + SEARCHED], text[-SEARCHED:]])
        for shape in self.patterns.SHAPES.values():
            name = shape.sub(MASK, name)
        return {
            "at": strftime("%Y-%m-%dT%H:%M:%S+00:00", gmtime()),
            "done": len(self.done),
            "all": self.session.testscollected,
            "test": name + secret.masked(parameters, 0, CHARS),
            "phase": report.when,
            "error": short(report, secret),
        }

    def pytest_unconfigure(self) -> None:
        os.environ.update(self.taken)


def own(entry: str) -> bool:
    """Returns:
        Whether entry is the folder pytest found this plugin in: that of the
        loader in a job of environment(), else the folder of this file.
    """
    return os.path.abspath(entry) == os.path.dirname(os.path.abspath(sys.modules[NAME].__file__))


def withdraw() -> dict[str, str]:
    """Returns:
        The variables that loaded this plugin, with the values they had:
        VARIABLE is gone from the environment now, the others are left
        without this plugin, so a program a test starts finds none of it.
    """
    taken = {name: os.environ.pop(name) for name in (VARIABLE, "PYTHONPATH", "PYTEST_ADDOPTS") if name in os.environ}
    left = {
        "PYTHONPATH": os.pathsep.join(entry for entry in taken.get("PYTHONPATH", "").split(os.pathsep) if not own(entry)),
        "PYTEST_ADDOPTS": LOADED.sub("", taken.get("PYTEST_ADDOPTS", "")),
    }
    os.environ.update({name: value for name, value in left.items() if value})
    return taken


def pytest_addoption(pluginmanager: object) -> None:
    """Adds none: this is the first hook of all, so no program a conftest.py starts finds the variables."""
    taken = withdraw()
    if taken.get(VARIABLE):
        pluginmanager.register(Recorder(taken), f"{NAME}-recorder")


def placed(target: Path, text: str) -> None:
    """Args:
        target: written only when it holds something else than text, so that
            a job in a sandbox may use a folder it cannot write.
    """
    if target.is_file() and not target.is_symlink() and target.read_bytes() == text.encode():
        return
    new = target.with_name(f".{target.name}.{secrets.token_hex(8)}")
    try:
        new.touch(0o600, exist_ok=False)
        new.write_text(text, encoding="utf-8")
        new.replace(target)
    finally:
        new.unlink(missing_ok=True)


def installed() -> Path:
    """Returns:
        A folder with a copy of loader.py as an installed plugin, of a version
        no package index serves to who installs what pip freezes, one for each
        install of the skill, in the host-only root of councilroot.py.

    Raises:
        ImportError: an install has written only a part of a script.
        OSError: the folder cannot be written and is not there yet.
        ValueError: others can change it, or it cannot stand in PYTHONPATH.
    """
    source = Path(__file__).resolve()
    loader = source.with_name("loader.py").read_text(encoding="utf-8")
    if not loader.endswith("give_up(error)\n"):
        raise ImportError("loader.py is only half there")
    council, place = neighbour(COUNCILROOT, "main"), neighbour(source.with_name("safeplace.py"), "closed")
    root = council.state_home().resolve() / council.NAME
    if os.pathsep in str(root):
        raise ValueError(f"{root} cannot stand in PYTHONPATH")
    info = council.directory(root, NAME, hashlib.sha256(os.fsencode(source)).hexdigest()[:16], f"{NAME}-{VERSION}.dist-info")
    if not place.closed(root):
        raise ValueError(f"others can put their own folder in the place of {root}")
    if info.parent.stat().st_mode & 0o077:
        info.parent.chmod(0o700)
    placed(info.with_name("source.json"), dumps(str(source)))
    placed(info.with_name(f"{NAME}.py"), loader)
    placed(info / "METADATA", f"Name: {NAME}\nVersion: {VERSION}\n")
    placed(info / "entry_points.txt", f"[pytest11]\n{NAME} = {NAME}\n")
    return info.parent


def environment(env: dict[str, str], path: Path) -> dict[str, str]:
    """Args:
        env: the environment of a job that may start pytest.
        path: the file its failures go to, in a folder that exists.

    Returns:
        env with the installed() folder on PYTHONPATH; env itself, after a
        line on stderr, when there is none, as while an install writes one of
        the skills, or in a sandbox before a job outside it has made it.
    """
    try:
        folder = installed()
    except BaseException as error:
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        with contextlib.suppress(OSError, ValueError):
            print(f"{NAME}: failures of this job show at its end only: {error}", file=sys.stderr)
        return env
    live = path.absolute().parent.resolve() / path.name
    return {**env, VARIABLE: str(live), "PYTHONPATH": os.pathsep.join(filter(None, (env.get("PYTHONPATH"), str(folder))))}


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
        except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError, RecursionError):
            print(f"{NAME}: line {number} of {file} is no whole failure; read it in the file", file=sys.stderr)
        else:
            print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
