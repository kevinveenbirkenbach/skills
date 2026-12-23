"""Write every test failure of a pytest run the moment it happens.

Usage:
    KVB_LIVEFAIL=FILE PYTHONPATH=<folder of this file> pytest -p livefail ...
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
import sys
import time
from pathlib import Path
from types import ModuleType

NAME = "livefail"
VARIABLE = "KVB_LIVEFAIL"
LEAKS = Path(__file__).resolve().parents[2] / "kvb-check-leaks" / "scripts" / "leaks.py"
MASK = "[masked]"
LINES = 20
CHARS = 2000
WINDOW = 2 * CHARS
CUT = r"\.\.\.|\[\d+ chars\]"
SHORTENED = re.compile(rf"[^\s'\"]+(?:{CUT})[^\s'\"]+")
LOADED = re.compile(rf"(?:^|\s)-p\s*{NAME}(?=\s|$)")


def leaks() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_livefail_leaks", LEAKS)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def clipped(text: str, end: bool) -> str:
    """Args:
        end: whether the end of text is kept, else its start.

    Returns:
        At most WINDOW characters of text, without the word the cut went
        through: half a key matches no pattern any more.
    """
    if len(text) <= WINDOW:
        return text
    whole = re.search(r"(?s)\s.*", text[-WINDOW:]) if end else re.search(r"(?s).*\s", text[:WINDOW])
    return whole[0].strip() if whole else ""


def masked(text: str, patterns: ModuleType, end: bool) -> str:
    """Args:
        patterns: the loaded leaks.py of kvb-check-leaks.
        end: whether clipped() keeps the end of text.

    Returns:
        clipped() text with every SHAPES match, ASSIGNED value and
        random_word() run replaced by MASK, also a word pytest or unittest
        shortened in its middle (SHORTENED) whose two ends together are
        secret_shaped(); from a private key's header on nothing stays,
        because the pattern names the header alone.
    """
    header = patterns.SHAPES["private-key"].search(text)
    # Trip-wire: the url-login pattern takes quadratic time on a long run of letters, so text is clipped first.
    text = clipped(text[:header.start()] + MASK if header else text, end)
    text = SHORTENED.sub(lambda word: MASK if patterns.secret_shaped(re.sub(CUT, "", word[0])) else word[0], text)
    for shape in patterns.SHAPES.values():
        text = shape.sub(MASK, text)
    text = patterns.ASSIGNED.sub(lambda found: found[0].replace(found[1], MASK), text)
    return patterns.WORD.sub(lambda word: MASK if patterns.random_word(word[0]) else word[0], text)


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
        path: the file named in VARIABLE.
    """

    def __init__(self, path: str) -> None:
        self.path = os.path.abspath(path)
        self.file = None
        self.warned = False
        self.done: set[str] = set()
        self.parents: set[str] = set()

    def warn(self, error: Exception) -> None:
        reporter = self.session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None and not self.warned:
            reporter.ensure_newline()
            reporter.write_line(f"{NAME}: cannot write to {self.path}: {error}; failures show at the end of the run only")
        self.warned = True

    def pytest_sessionstart(self, session: object) -> None:
        self.session = session
        try:
            self.patterns = leaks()
            self.file = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a raising hook would end the whole test run
            self.warn(error)

    def pytest_runtest_logreport(self, report: object) -> None:
        if report.when != "setup" or not report.passed:
            self.done.add(report.nodeid)
        if not report.failed or self.file is None:
            return
        try:
            self.write(report)
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a raising hook would end the whole test run
            self.warn(error)

    def write(self, report: object) -> None:
        """Args:
            report: a failed report. The one pytest gives a test only because
                subtests of it failed is left out: each of them has its line.
        """
        subtest = report.head_line.removeprefix(report.location[2])
        if subtest:
            self.parents.add(report.nodeid)
        elif report.nodeid in self.parents and report.when == "call" and isinstance(report.longrepr, str):
            return
        os.write(self.file, json.dumps({
            "at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
            "done": len(self.done),
            "all": self.session.testscollected,
            "test": masked(report.nodeid + subtest, self.patterns, end=False),
            "phase": report.when,
            "error": short(report, self.patterns),
        }).encode() + b"\n")

    def pytest_unconfigure(self) -> None:
        if self.file is not None:
            os.close(self.file)


def own(entry: str) -> bool:
    return os.path.abspath(entry) == os.path.dirname(os.path.abspath(__file__))


def withdraw() -> str | None:
    """Returns:
        The value of VARIABLE, taken out of the environment with the rest
        that loaded this plugin, so a program a test starts finds none of it.
    """
    # Trip-wire: this folder holds a queue.py, which on PYTHONPATH takes the place of the standard library's queue.
    # The plugin must stay importable for a pytest-xdist worker, so on sys.path the folder goes last.
    sys.path.sort(key=own)
    given = {
        "PYTHONPATH": os.pathsep.join(entry for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep) if not own(entry)),
        "PYTEST_ADDOPTS": LOADED.sub("", os.environ.get("PYTEST_ADDOPTS", "")).strip(),
    }
    for name, value in given.items():
        os.environ.pop(name, None)
        if value:
            os.environ[name] = value
    return os.environ.pop(VARIABLE, None)


def pytest_addoption(pluginmanager: object) -> None:
    path = withdraw()
    if path:
        pluginmanager.register(Recorder(path), f"{NAME}-recorder")


def environment(env: dict[str, str], path: Path) -> dict[str, str]:
    """Args:
        env: the environment of a job that may start pytest.
        path: the file its failures go to, in a folder that exists.

    Returns:
        env with all that loads this plugin in every pytest of the job; env
        itself, after a warning on stderr, when the folder refuses the link.
    """
    folder = path.parent / NAME
    link = folder / f"{NAME}.py"
    try:
        folder.mkdir(mode=0o700, exist_ok=True)
        if not link.exists():
            # Trip-wire: on PYTHONPATH this file's own folder would give every Python of the job queue.py for the standard library's queue.
            new = folder / f"{os.getpid()}.new"
            new.symlink_to(Path(__file__).resolve())
            new.replace(link)
    except OSError as error:
        print(f"{NAME}: failures of this job show at its end only: {error}", file=sys.stderr)
        return env
    return {
        **env,
        VARIABLE: str(path),
        "PYTHONPATH": os.pathsep.join(filter(None, (env.get("PYTHONPATH"), str(folder)))),
        "PYTEST_ADDOPTS": f"{env.get('PYTEST_ADDOPTS', '')} -p {NAME}".strip(),
    }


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
    for number, line in enumerate(lines, start=1):
        try:
            print(shown(json.loads(line)))
        except (ValueError, KeyError, TypeError):
            print(f"{NAME}: line {number} of {file} is no whole failure", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
