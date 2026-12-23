#!/usr/bin/env python3
"""Report the principle-lens hits of ruff, lizard and jscpd on the lines a change touches.

Args:
    those of kvb-code-clean's changed_lines.scan_parser(), which --help prints;
        with --staged the tools read a snapshot of the index.
    --ccn: a function above this cyclomatic complexity is a hit (ruff C901,
        lizard).
    --nloc: a function above this many lines of code, blank and comment
        lines excluded, is a hit (lizard).
    --params: a function above this many parameters is a hit (ruff PLR0913,
        lizard).
    --min-tokens: a clone of at least this many tokens is a hit (jscpd).

Output:
    One line per hit: file:line, lens, tool, message. ruff C901 and PLR0913
    and lizard map to SRP; ruff BLE001, S110, B006 and B008 to fail fast;
    ruff ARG to KISS/YAGNI; jscpd to DRY. A ruff hit counts when its range
    touches a changed line, a lizard function when its span does, a jscpd
    clone when either side does. ruff reads Python files, lizard the
    languages it has a reader for, jscpd the whole tree for clone partners.
    An added line with a mark that can switch lizard or jscpd off is a hit
    too, a mark of lizard only in a file lizard reads.

Exit codes:
    0 no hits, 1 hits, 2 usage error, git failure, no merge base (the message
    names the command that fetches it), a tool the change needs missing from
    PATH, a failed tool or unreadable tool output, or a missing
    kvb-code-clean/scripts/changed_lines.py, which parses the diff.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from itertools import islice
from pathlib import Path
from types import ModuleType

CHANGED_LINES = Path(__file__).resolve().parents[2] / "kvb-code-clean" / "scripts" / "changed_lines.py"
RUFF_LENSES = {
    "C901": "SRP",
    "PLR0913": "SRP",
    "BLE001": "fail fast",
    "S110": "fail fast",
    "B006": "fail fast",
    "B008": "fail fast",
    "ARG": "KISS/YAGNI",
}
PYTHON = frozenset({".py", ".pyi"})
LIZARD = frozenset(
    {
        ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".cs", ".java", ".js", ".cjs", ".mjs", ".jsx", ".ts",
        ".tsx", ".vue", ".py", ".rb", ".php", ".go", ".rs", ".swift", ".kt", ".kts", ".scala", ".lua",
        ".m", ".mm", ".pl", ".pm", ".r", ".erl", ".hrl", ".es", ".escript", ".sol", ".sql", ".pks",
        ".pkb", ".pls", ".plb", ".pck", ".gd", ".zig", ".st", ".sdl", ".ttcn", ".ttcnpp", ".f", ".f70",
        ".f90", ".f95", ".f03", ".f08", ".for", ".ftn", ".fpp",
    }
)
MEDIA = frozenset(
    {
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".psd", ".pdf", ".mp3", ".mp4", ".mov", ".webm",
        ".wav", ".ogg", ".woff", ".woff2", ".ttf", ".otf", ".eot", ".zip", ".gz", ".tgz", ".xz", ".bz2", ".zst", ".7z",
        ".jar", ".class", ".pyc", ".o", ".a", ".so", ".dll", ".exe", ".bin", ".img", ".iso", ".db", ".sqlite",
    }
)
LIZARD_WARNING = re.compile(
    r"^(?P<path>.+?):(?P<line>\d+): warning: "
    r"(?P<message>.+? has \d+ NLOC, \d+ CCN, \d+ token, \d+ PARAM, (?P<length>\d+) length\b.*)$"
)
JSCPD_MARK = re.compile(r"jscpd\s*:\s*ignore")
LIZARD_MARK = re.compile(rf"lizard\s+forgive|GENERATED\s+CODE|{JSCPD_MARK.pattern}")
REPORT = "jscpd-report.json"
CORE_SHARE = 0.85
TOOL_NICE = 10
BLOBS = frozenset({b"100644", b"100755"})


def load(path: Path) -> ModuleType:
    if not path.is_file():
        print(f"principles: {path} is missing; it parses the diff", file=sys.stderr)
        sys.exit(2)
    spec = importlib.util.spec_from_file_location("kvb_code_clean_changed_lines", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


changed_lines = load(CHANGED_LINES)
ScanError = changed_lines.ScanError


@dataclass(frozen=True, order=True)
class Hit:
    file: str
    line: int
    lens: str
    tool: str
    message: str


@dataclass(frozen=True)
class Target:
    path: Path
    lines: frozenset[int] | None

    def overlaps(self, start: int, end: int) -> bool:
        return self.lines is None or not self.lines.isdisjoint(range(start, end + 1))

    def last(self) -> int | None:
        return None if self.lines is None else max(self.lines)


@dataclass(frozen=True)
class Scan:
    """Args:
        scratch: a folder outside the scanned repository. lizard and jscpd run
            there, because they obey the settings files of the folder they
            start in.
    """

    base: Path
    scratch: Path
    targets: dict[str, Target]
    shown: dict[str, str]
    limits: argparse.Namespace

    def name(self, raw: str) -> str:
        path = (self.base / raw).resolve()
        if str(path) in self.shown:
            return self.shown[str(path)]
        return path.relative_to(self.base).as_posix() if path.is_relative_to(self.base) else str(path)

    def touched(self, raw: str, start: int, end: int) -> str | None:
        name = self.name(raw)
        target = self.targets.get(name)
        return name if target is not None and target.overlaps(start, end) else None

    def files(self, suffixes: frozenset[str]) -> list[str]:
        return [str(target.path) for target in self.targets.values() if target.path.suffix.lower() in suffixes]


def require(tool: str) -> None:
    if shutil.which(tool) is None:
        raise ScanError(f"{tool} is missing from PATH; a missing tool is no pass")


def calmed() -> None:
    allowed = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, allowed[: max(1, int(len(allowed) * CORE_SHARE))])
    os.nice(TOOL_NICE)


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
            preexec_fn=calmed,
        )
    except OSError as error:
        raise ScanError(f"{command[0]}: {error.strerror}") from error


def failed(result: subprocess.CompletedProcess) -> ScanError:
    return ScanError(f"{result.args[0]} exited {result.returncode}: {result.stderr.strip()}")


def marked(target: Target) -> list[tuple[int, str]]:
    """Returns:
        The added lines holding a mark of a tool that reads this file, each
        with that mark.
    """
    mark = LIZARD_MARK if target.path.suffix.lower() in LIZARD else JSCPD_MARK
    if target.path.is_symlink():
        return []
    try:
        with target.path.open("rb") as file:
            # Exception: lizard drops bytes that are no UTF-8, so a mark counts with such a byte inside it too.
            lines = ((number, raw.decode("utf-8", "ignore")) for number, raw in enumerate(islice(file, target.last()), 1))
            return [(number, found[0]) for number, line in lines if target.overlaps(number, number) and (found := mark.search(line))]
    except OSError as error:
        raise ScanError(f"{target.path}: {error.strerror}") from error


def marks(scan: Scan) -> list[Hit]:
    return [
        Hit(name, number, "waiver", "principles.py", f"{mark!r} can switch a tool off")
        for name, target in scan.targets.items()
        for number, mark in marked(target)
    ]


def ruff_lens(code: str | None) -> str | None:
    if code is None:
        return None
    return next((lens for prefix, lens in RUFF_LENSES.items() if code.startswith(prefix)), None)


def ruff(scan: Scan) -> list[Hit]:
    paths = scan.files(PYTHON)
    if not paths:
        return []
    require("ruff")
    result = run(
        [
            "ruff", "check", "--isolated", "--no-cache", "--exit-zero", "--output-format", "json",
            "--select", ",".join(RUFF_LENSES),
            "--config", f"lint.mccabe.max-complexity = {scan.limits.ccn}",
            "--config", f"lint.pylint.max-args = {scan.limits.params}",
            *paths,
        ],
        scan.base,
    )
    if result.returncode != 0:
        raise failed(result)
    hits = []
    for row in json.loads(result.stdout):
        lens = ruff_lens(row["code"])
        start = row["location"]["row"]
        name = scan.touched(row["filename"], start, row["end_location"]["row"])
        if lens and name:
            hits.append(Hit(name, start, lens, "ruff", f"{row['code']} {row['message']}"))
    return hits


def parse_lizard(text: str) -> list[tuple[str, int, int, str]]:
    found = []
    for row in text.splitlines():
        match = LIZARD_WARNING.match(row)
        if match:
            line = int(match["line"])
            found.append((match["path"], line, line + int(match["length"]) - 1, match["message"]))
    return found


def lizard(scan: Scan) -> list[Hit]:
    paths = scan.files(LIZARD)
    if not paths:
        return []
    require("lizard")
    limits = scan.limits
    result = run(
        [
            "lizard", "--warnings_only", "--CCN", str(limits.ccn), "--arguments", str(limits.params),
            "--Threshold", f"nloc={limits.nloc}", *paths,
        ],
        scan.scratch,
    )
    if result.returncode not in (0, 1):
        raise failed(result)
    return [
        Hit(name, start, "SRP", "lizard", message)
        for path, start, end, message in parse_lizard(result.stdout)
        if (name := scan.touched(path, start, end))
    ]


def side(part: dict) -> tuple[str, int, int]:
    return part["name"], part["start"], part["end"]


def parse_jscpd(report: dict) -> list[tuple[tuple[str, int, int], tuple[str, int, int], int]]:
    return [(side(clone["firstFile"]), side(clone["secondFile"]), clone["tokens"]) for clone in report["duplicates"]]


def jscpd(scan: Scan) -> list[Hit]:
    if not scan.targets:
        return []
    require("jscpd")
    extra = [str(target.path) for target in scan.targets.values() if not target.path.is_relative_to(scan.base)]
    output = scan.scratch / "jscpd"
    output.mkdir()
    result = run(
        [
            "jscpd", "--min-tokens", str(scan.limits.min_tokens), "--reporters", "json", "--output", str(output),
            "--absolute", "--silent", str(scan.base), *extra,
        ],
        scan.scratch,
    )
    report = output / REPORT
    if not report.is_file():
        raise failed(result)
    hits = []
    for first, second, tokens in parse_jscpd(json.loads(report.read_text(encoding="utf-8"))):
        for (path, start, end), (other, other_start, other_end) in ((first, second), (second, first)):
            name = scan.touched(path, start, end)
            if name:
                clone = f"clone of {scan.name(other)}:{other_start}-{other_end}, {tokens} tokens"
                hits.append(Hit(name, start, "DRY", "jscpd", clone))
                break
    return hits


def git_bytes(root: Path, *args: str, stdin: bytes) -> bytes:
    result = subprocess.run(["git", *args], cwd=root, input=stdin, capture_output=True, check=False)
    if result.returncode != 0:
        raise ScanError(f"git {args[0]}: {result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout


def snapshot(root: Path, target: Path) -> None:
    entries = []
    for record in git_bytes(root, "ls-files", "--stage", "-z", stdin=b"").split(b"\0"):
        meta, _, path = record.partition(b"\t")
        fields = meta.split()
        if len(fields) == 3 and fields[0] in BLOBS and fields[2] == b"0":
            entries.append((fields[1], os.fsdecode(path)))
    data = git_bytes(root, "cat-file", "--batch", stdin=b"".join(oid + b"\n" for oid, _ in entries))
    offset = 0
    for _, path in entries:
        newline = data.index(b"\n", offset)
        size = int(data[offset:newline].split()[2])
        file = target / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data[newline + 1 : newline + 1 + size])
        offset = newline + 2 + size


def named_target(args: argparse.Namespace, root: Path, base: Path, name: str) -> tuple[str, Target]:
    """Args:
        base: root, or the snapshot of the index, which then gets a copy of the file.

    Returns:
        The path of a --file argument as a hit shows it, and its target.
    """
    shown, source = changed_lines.named_file(args.repo, root, name)
    if not source.is_relative_to(root):
        return shown, Target(source, None)
    if base != root:
        (base / shown).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, base / shown)
    return shown, Target(base / shown, None)


def known(path: str) -> bool:
    return Path(path).suffix.lower() not in MEDIA


def readable(targets: dict[str, Target]) -> dict[str, Target]:
    """Returns:
        The targets without each known file that holds a NUL byte, which is
        named on stderr.
    """
    data = changed_lines.nul_files({name: target.path for name, target in targets.items() if known(name)})
    return {name: target for name, target in targets.items() if name not in data}


def collect(args: argparse.Namespace) -> list[Hit]:
    root = changed_lines.toplevel(args.repo)
    changed = changed_lines.added_lines(root, args, known)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp).resolve()
        base = root
        if args.staged:
            base = scratch / "index"
            base.mkdir()
            snapshot(root, base)
        added = {path: Target(base / path, frozenset(lines)) for path, lines in changed.items() if (base / path).is_file()}
        targets = readable({**added, **dict(named_target(args, root, base, name) for name in args.file)})
        shown = {str(target.path.resolve()): name for name, target in targets.items()}
        scan = Scan(base, scratch, targets, shown, args)
        if args.base is not None:
            for path in scan.files(LIZARD | PYTHON):
                changed_lines.branch_text(Path(path))
        return sorted(hit for probe in (marks, ruff, lizard, jscpd) for hit in probe(scan))


def main() -> int:
    parser = changed_lines.scan_parser(__doc__.splitlines()[0])
    parser.add_argument("--ccn", type=int, required=True)
    parser.add_argument("--nloc", type=int, required=True)
    parser.add_argument("--params", type=int, required=True)
    parser.add_argument("--min-tokens", type=int, required=True)
    args = parser.parse_args()
    try:
        hits = collect(args)
    except ScanError as error:
        print(f"principles: {error}", file=sys.stderr)
        return 2
    except (KeyError, ValueError) as error:
        print(f"principles: unreadable tool output: {error!r}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([asdict(hit) for hit in hits], indent=1))
        return 1 if hits else 0
    for hit in hits:
        print("\t".join([f"{hit.file}:{hit.line}", hit.lens, hit.tool, hit.message]))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
