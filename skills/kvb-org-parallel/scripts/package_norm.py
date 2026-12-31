"""Args:
    check FOLDER --after N: name everything in a package that breaks the
        norm of requirement 464, and every change in it that acts by itself.
        N is the version of the last package of the topic, 0 for the first.
        --order FILE: the order it answers, JSON with topic, owner,
            repository, branch, base, skills and number, the secret of this one order;
            without it the package is judged by itself and counts as unproven.
        Whether base lies on the right branch only the line can tell, in the
        clone it joins the patch in.
    seal FOLDER --order FILE: write the fingerprints into package.json and
        package.mac beside it, as the last step before the package goes out.
    order TASK --topic T --owner LINE --repository OWNER/NAME --branch B --base COMMIT --skills COMMIT --orders DIR --rules FILE:
        make the number of one new order and write DIR/T.json, the order, and
        DIR/T.txt, the text of the file TASK with how to hand in below it;
        TASK lies elsewhere, holds the lines Requirement, Static, E2E and
        Minutes, and neither of the two exists before. Both hold the number,
        so only their paths are printed. --base is the commit of the start,
        --skills the one of the skills that counts, --rules its cloud/CLAUDE.md.

Output:
    One line per finding: `broken: <what>`, `acts: <path>` for a change that
    acts by itself, gives orders to agents or cannot be read, `claims: <what>`
    for a decision without its number or a rewritten criterion, `unproven: <why>`.

Exit codes:
    0 the package fits the norm or the order is written, 1 the package is
    broken, 2 usage error, or an order of that topic exists.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import unicodedata
from collections.abc import Callable, Iterator
from pathlib import Path

import package_claims
import package_duty
from cloudnames import BRIEF_BYTES, OWN_BRANCH, OWN_TOPIC
from cloudtalk import UNSEEN
from reuse import reuseblock

PROFILE, SEAL, NOTES, PATCH = "package.json", "package.mac", "notes", "commits.patch"
QUESTIONS, PRIVATE = "QUESTIONS.md", "PRIVATE.md"
FINISHED = ("ready", "proposal", "abandoned")
STATES = ("working", *FINISHED)
MUST = {
    "working": ("HANDOVER.md",),
    "ready": ("HANDOVER.md", PATCH, "EVIDENCE.md", "PULL_REQUEST.md", "LESSONS.md"),
    "proposal": ("HANDOVER.md", "EVIDENCE.md", "PULL_REQUEST.md", "LESSONS.md"),
    "abandoned": ("HANDOVER.md", "EVIDENCE.md", "LESSONS.md"),
}
NAMES = {name for names in MUST.values() for name in names} | {QUESTIONS, PRIVATE}
FROM_ORDER = ("topic", "owner", "repository", "branch", "base", "skills")
FILES, BYTES = 500, 100 * 1024 * 1024
START = """
How you hand in (norm 464): commit in this session and push nothing. Your result is one folder `package` outside the repository. \
Load the skills once, exactly this commit: https://codeload.github.com/kevinveenbirkenbach/skills/tar.gz/{skills} \
There `skills/kvb-org-parallel/procedure.md` holds the five steps you keep, and `package.md` beside it says what stands in each file. \
Save the last line of this text as `order.json` beside that folder, run `scripts/package_norm.py seal package --order order.json` of that skill and hand in \
only what fits the norm: your plan in `HANDOVER.md` within 20 minutes, or your start counts as refused, then after every finished part the whole package, one version higher. \
Where your task names no place for it, hand it in as a private artifact and give its link in your answer. \
The number belongs to this one order: it never goes into a commit, a file of the package or an answer.
"""
TESTS = ("passed", "failed", "failed_before", "skipped")
SHA256 = re.compile(r"[0-9a-f]{64}")
COMMIT = r"[0-9a-f]{40}"
PLAIN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_. -]{0,99}")
HEADING = re.compile(r"^## \S", re.MULTILINE)
TRAILER = re.compile(rb"^(?:Subject: )?Package[ \t]*:", re.MULTILINE | re.IGNORECASE)
MAILED = re.compile(rb"From [0-9a-f]{40} ")
SECTION = re.compile(rb"^(?=diff --git )", re.MULTILINE)
MODE = rb"(100644|100755|120000|160000)"
HEADER = re.compile(
    rb"diff --git [^\n]+\n(?:old mode " + MODE + rb"\nnew mode " + MODE + rb"\n|(?:new|deleted) file mode " + MODE + rb"\n)?"
    rb"(?:(?:dis)?similarity index \d+%\n)?(?:(?:rename|copy) from [^\n]+\n(?:rename|copy) to [^\n]+\n)?"
    rb"(?:index [0-9a-f]+\.\.[0-9a-f]+(?: " + MODE + rb")?\n)?"
)
CONTENT, SIGNED = (b"--- ", b"GIT binary patch\n"), re.compile(rb"\s*(?:-- \n[^\n]*\n\s*)?")
MOVED = re.compile(rb"^(?:rename|copy) from ", re.MULTILINE)
LINKS = {b"120000", b"160000"}
ACTS = re.compile(
    r"(?:^|/)(?:\.github|\.gitea|\.forgejo|\.claude|\.agents|\.codex|\.vscode|\.devcontainer|\.githooks|\.husky|\.cursor)/"
    r"|(?:^|/)(?:(?:AGENTS|CLAUDE|GEMINI|SKILL)(?:\.\w+)?\.md|\.mcp\.json|\.cursorrules|\.npmrc|(?:GNU)?Makefile|[\w.-]+\.mk|\.?justfile|conftest\.py|build\.rs|\.envrc"
    r"|\.gitattributes|\.gitmodules|\.gitlab-ci\.yml|action\.ya?ml|(?:tox|pytest)\.ini|noxfile\.py|\.pre-commit-config\.yaml|(?:package|composer|npm-shrinkwrap|package-lock)\.json"
    r"|pyproject\.toml|setup\.(?:py|cfg)|[\w.-]*requirements[\w.-]*\.(?:txt|in)|requirements/[^/]+\.(?:txt|in)|Pipfile|Gemfile|Cargo\.toml|go\.(?:mod|sum)"
    r"|flake\.nix|build\.gradle(?:\.kts)?|pom\.xml|pnpm-lock\.yaml|[\w.-]+\.(?:lock|lockb|lockfile))$",
    re.IGNORECASE,
)
NAMED = 5
COMMITS = 500


def number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def matching(pattern: str) -> Callable[[object], bool]:
    return lambda value: isinstance(value, str) and re.fullmatch(pattern, value) is not None


FIELDS: dict[str, Callable[[object], bool]] = {
    "norm": lambda value: number(value) and value == 2,
    "topic": matching(OWN_TOPIC),
    "owner": matching(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}"),
    "repository": matching(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}"),
    "branch": matching(OWN_BRANCH),
    "base": matching(COMMIT),
    "skills": matching(COMMIT),
    "version": lambda value: number(value) and value > 0,
    "state": lambda value: value in STATES,
    "tests": lambda value: isinstance(value, dict) and set(value) == set(TESTS) and all(map(number, value.values())),
    "checks": package_duty.checked,
    "e2e": lambda value: value in package_duty.ENDS,
    "questions": number,
    "private": lambda value: isinstance(value, bool),
    "files": lambda value: isinstance(value, dict) and all(matching(SHA256.pattern)(found) for found in value.values()),
}


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def mac(profile: bytes, secret: str) -> str:
    """Args:
        secret: the number of the order.
    """
    return hmac.new(secret.encode(), profile, hashlib.sha256).hexdigest()


def held(folder: Path) -> dict[str, Path]:
    """Returns:
        Everything in the folder but its subfolders, by path below it.
    """
    return {path.relative_to(folder).as_posix(): path for path in sorted(folder.rglob("*")) if path.is_symlink() or not path.is_dir()}


def placed(name: str) -> bool:
    folder, *below = name.split("/")
    return folder == NOTES and all(map(PLAIN.fullmatch, below)) and PRIVATE.lower() not in map(str.lower, below) and not ACTS.search(name) if below else folder in (*NAMES, PROFILE, SEAL)


def misplaced(files: dict[str, Path]) -> Iterator[str]:
    """Returns:
        What may lie in no package: a link, a device, a name or a place the
        norm does not know, a file that gives orders to the agent who reads
        the package, more or larger files than a page can hold.
    """
    for name, path in files.items():
        if not stat.S_ISREG(path.lstat().st_mode):
            yield f"{name!r} is no plain file"
        elif not placed(name):
            yield f"{name!r} has no place in a package"
    if len(files) > FILES or sum(path.lstat().st_size for path in files.values()) > BYTES:
        yield f"more than {FILES} files or {BYTES} bytes"


def fields(profile: object) -> Iterator[str]:
    """Returns:
        Each field of package.json that is missing, unknown or wrong.
    """
    if not isinstance(profile, dict):
        yield f"{PROFILE} holds no object"
        return
    yield from (f"{PROFILE} knows no field {name!r}" for name in profile if name not in FIELDS)
    yield from (f"{PROFILE} has no valid {name}" for name, fits in FIELDS.items() if name not in profile or not fits(profile[name]))


def listed(files: dict[str, Path], profile: dict) -> Iterator[str]:
    """Returns:
        Each difference between the files that lie there and the ones the
        profile names with their fingerprint.
    """
    there = {name for name in files if name not in (PROFILE, SEAL)}
    yield from (f"{name} is missing" for name in sorted({*MUST[profile["state"]], SEAL} - {*files}))
    yield from (f"{name!r} stands in files but does not lie there" for name in sorted(set(profile["files"]) - there))
    yield from (f"{name!r} does not stand in files" for name in sorted(there - set(profile["files"])))
    yield from (f"{name!r} has another fingerprint" for name in sorted(there & set(profile["files"])) if sha256(files[name]) != profile["files"][name])


def said(files: dict[str, Path], profile: dict) -> Iterator[str]:
    """Returns:
        Where the profile says something else than the files it counts.
    """
    asked = len(HEADING.findall(files[QUESTIONS].read_text(encoding="utf-8", errors="replace"))) if QUESTIONS in files else 0
    if asked != profile["questions"]:
        yield f"{QUESTIONS} holds {asked} headings of a question, {PROFILE} says {profile['questions']}"
    if PRIVATE in files and not profile["private"]:
        yield f"{PRIVATE} lies there, {PROFILE} says there is none"
    texts = {name: path.read_text(encoding="utf-8", errors="replace") for name, path in files.items()}
    yield from package_duty.unmet(profile, texts.get(package_duty.EVIDENCE, ""))
    yield from package_duty.spread(texts)
    if PATCH in files:
        yield from unfit(files[PATCH])


def told(change: Path, *how: str) -> bytes:
    """Args:
        change: a file git am would apply.
        how: what git apply is asked about it; it only reads.

    Returns:
        The answer, nothing when git cannot read the file. Asked in / because
        inside a repository git leaves out what lies elsewhere.
    """
    done = subprocess.run(["git", "apply", *how, "--", str(change)], cwd="/", capture_output=True, check=False)
    return b"" if done.returncode else done.stdout


@contextlib.contextmanager
def unpacked(patch: Path) -> Iterator[list[Path]]:
    """Returns:
        Per mail of the patch a folder with the files message, change and
        head, its title and author: what git am would write and apply, by
        the programs it uses itself, as the headers of a mail change how its
        text is read.
    """
    with tempfile.TemporaryDirectory(prefix="kvb-package-") as scratch:
        work = Path(scratch).resolve()
        subprocess.run(["git", "mailsplit", f"-o{work}", "--", str(patch.resolve())], cwd=work, capture_output=True, check=False)
        found = []
        for mail in sorted(work.iterdir()):
            folder = work / f"{mail.name}.d"
            folder.mkdir()
            with mail.open("rb") as text:
                done = subprocess.run(["git", "mailinfo", "message", "change"], cwd=folder, stdin=text, capture_output=True, check=False)
            (folder / "head").write_bytes(done.stdout)
            found.append(folder)
        yield found


def touched(change: Path, *how: str) -> list[list[bytes]]:
    """Args:
        how: --reverse for the old paths of what moved.

    Returns:
        [added, deleted, path] per file the change touches; both numbers are
        - for one that is no text.
    """
    return [entry.split(b"\t", 2) for entry in told(change, *how, "--numstat", "-z").split(b"\0") if entry]


def sections(change: Path) -> list[bytes]:
    """Returns:
        The change cut before each header of a file.
    """
    return SECTION.split(change.read_bytes())[1:] if change.is_file() else []


def kinds(section: bytes) -> set[bytes] | None:
    """Returns:
        The modes the header of the section names, none for a file that merely
        moves; None for a header git format-patch does not write or that
        says nothing, as git skips or guesses what it cannot read there.
    """
    header = HEADER.match(section)
    if header is None:
        return None
    modes, rest = {mode for mode in header.groups() if mode}, section[header.end():]
    moves = MOVED.search(header[0]) is not None
    known = bool(modes) if rest.startswith(CONTENT) else (moves or bool(modes)) and SIGNED.fullmatch(rest) is not None
    return modes if known else None


def whole(change: Path) -> bool:
    """Returns:
        Whether git reads the change, finds one file below each header, and
        every header says what kind of file it is.
    """
    parts = sections(change)
    return bool(parts) and len(touched(change)) == len(parts) and None not in map(kinds, parts)


def disguised(raw: bytes, mails: list[Path]) -> Iterator[str]:
    """Args:
        raw: the patch as it lies there.
        mails: what it unpacked() to.

    Returns:
        What git would write or apply although the raw patch does not show it,
        and a line only the owning line may write.
    """
    messages = [(mail / "message").read_bytes() for mail in mails]
    if any(part.strip() not in raw for part in [*messages, *((mail / "change").read_bytes() for mail in mails)]):
        yield f"{PATCH} is packed or recoded, so what git applies does not stand in it"
    if any(map(TRAILER.search, [*messages, *((mail / "head").read_bytes() for mail in mails)])):
        yield f"{PATCH} brings a line Package: itself, which only the owning line writes"


def unfit(patch: Path) -> Iterator[str]:
    """Returns:
        Why the patch is not the plain output of git format-patch.
    """
    raw = patch.read_bytes().replace(b"\r\n", b"\n")
    if raw.count(b"\nFrom ") >= COMMITS:
        yield f"{PATCH} holds more than {COMMITS} commits"
        return
    with unpacked(patch) as mails:
        if MAILED.match(raw) and mails and all(whole(mail / "change") for mail in mails):
            yield from disguised(raw, mails)
        else:
            yield f"{PATCH} is no output of git format-patch"


def foreign(files: dict[str, Path], profile: dict, order: dict) -> Iterator[str]:
    """Args:
        order: the order of the topic, with its number.

    Returns:
        Why the package is not the one of this order.
    """
    sealed = files[SEAL].read_text(encoding="ascii", errors="replace").strip() if SEAL in files else ""
    if SEAL in files and not hmac.compare_digest(sealed.encode(), mac(files[PROFILE].read_bytes(), order["number"]).encode()):
        yield f"{SEAL} does not prove that it comes from the agent of this order"
    yield from (f"{name} is {profile[name]!r}, the order says {order[name]!r}" for name in FROM_ORDER if profile[name] != order[name])


def broken(folder: Path, order: dict | None, after: int) -> list[str]:
    """Args:
        order: the order of the topic, None to judge the package alone.
        after: the version of the last package of the topic.

    Returns:
        Everything that breaks the norm; the files are only read once their
        names and kinds are known to be harmless.
    """
    files = held(folder)
    found = list(misplaced(files))
    if PROFILE not in files:
        found.append(f"{PROFILE} is missing")
    if found:
        return found
    try:
        profile = json.loads(files[PROFILE].read_bytes())
    except (ValueError, RecursionError) as error:
        return [f"{PROFILE} is no JSON: {error}"]
    found = list(fields(profile))
    if found:
        return found
    if profile["version"] <= after:
        found.append(f"version {profile['version']} is not above {after}")
    return [*found, *listed(files, profile), *said(files, profile), *(foreign(files, profile, order) if order else [])]


def readable(mails: list[Path]) -> dict[str, bool]:
    """Returns:
        Per path the mails touch, the old one of a moved file too, whether
        every one of them brings it as text.
    """
    entries = [entry for mail in mails for how in ((), ("--reverse",)) for entry in touched(mail / "change", *how)]
    packed = {path for added, _, path in entries if added == b"-"}
    return {path.decode("utf-8", "replace"): path not in packed for _, _, path in entries}


def acting(patch: Path) -> Iterator[str]:
    """Returns:
        Each path of the patch, the old one of a moved file too, that acts by
        itself, gives orders to agents or is no text, one line for links and
        submodules, and what nobody sees in a title or an author.
    """
    with unpacked(patch) as mails:
        texts, heads = readable(mails), b"".join((mail / "head").read_bytes() for mail in mails)
        links = any(LINKS & modes for mail in mails for modes in map(kinds, sections(mail / "change")) if modes)
    yield from (repr(path) for path in texts if ACTS.search(path))
    yield from (f"{path!r} is no text, so nobody can read it here" for path, text in texts.items() if not text)
    if links:
        yield "a link or a submodule"
    yield from unseen("a title or an author", heads)


def claiming(patch: Path) -> list[str]:
    """Returns what package_claims.claimed() says of every section of the patch."""
    with unpacked(patch) as mails:
        texts = [section.decode("utf-8", "replace") for mail in mails for section in sections(mail / "change")]
    return [line for text in texts for line in package_claims.claimed(text)]


def unseen(name: str, data: bytes) -> Iterator[str]:
    """Returns:
        One line when the data holds characters nobody sees or that turn or
        wipe text, by their code points, the first NAMED of them.
    """
    text = data.decode("utf-8", "replace").replace("\r\n", "\n")
    found = sorted({char for char in set(text) - {"\n", "\t"} if unicodedata.category(char)[0] == "C" or UNSEEN.match(char)})
    if found:
        yield f"{name} holds characters nobody sees: {', '.join(f'U+{ord(char):04X}' for char in found[:NAMED])}"


def ordered(path: Path) -> dict:
    """Returns:
        The order in the file; ValueError when a part of it is missing.
    """
    order = json.loads(path.read_bytes())
    if not isinstance(order, dict) or not all(isinstance(order.get(name), str) and order[name] for name in (*FROM_ORDER, "number")):
        raise ValueError(f"{path} is no order: it needs {', '.join(FROM_ORDER)} and number")
    return order


def remarked(folder: Path) -> Iterator[str]:
    """Returns what to know before anybody reads a package that fits the norm."""
    patch, files = folder / PATCH, held(folder)
    if PATCH in files:
        yield from (f"acts: {what}" for what in acting(patch))
    yield from (f"acts: {what}" for name, path in files.items() for what in unseen(repr(name), path.read_bytes()))
    if PATCH in files:
        yield from (f"claims: {what}" for what in claiming(patch))
    if json.loads(files[PROFILE].read_bytes())["private"] and PRIVATE not in files:
        yield f"unproven: {PRIVATE} is not here, so nobody looked for the places of its findings in the other files"


def judged(folder: Path, order: dict | None, after: int) -> int:
    """Args:
        order: the order of the topic, None to judge the package alone.
        after: the version of the last package of the topic.

    Returns:
        The exit code, once every finding is printed.
    """
    found = broken(folder, order, after)
    lines = [f"broken: {what}" for what in found] if found else [*remarked(folder)]
    if order is None:
        lines.append("unproven: nobody named the order it answers")
    print("\n".join(lines if lines else ["the package fits the norm"]))
    return 1 if found else 0


def cmd_check(args: argparse.Namespace) -> int:
    return judged(args.folder, ordered(args.order) if args.order else None, args.after)


def cmd_seal(args: argparse.Namespace) -> int:
    order, path = ordered(args.order), args.folder / PROFILE
    profile = json.loads(path.read_bytes())
    if isinstance(profile, dict):
        profile["files"] = {name: sha256(file) for name, file in held(args.folder).items() if name not in (PROFILE, SEAL) and not file.is_symlink()}
        path.write_text(json.dumps(profile, indent=1) + "\n", encoding="utf-8")
        (args.folder / SEAL).write_text(mac(path.read_bytes(), order["number"]) + "\n", encoding="ascii")
    return judged(args.folder, order, 0)


def private(path: Path, text: str) -> None:
    with open(path, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as file:
        file.write(text)


def cmd_order(args: argparse.Namespace) -> int:
    order = {name: getattr(args, name) for name in FROM_ORDER}
    wrong = [name for name in FROM_ORDER if not FIELDS[name](order[name])]
    if wrong:
        raise ValueError(f"no valid {', '.join(wrong)}")
    task, line = args.task.read_text(encoding="utf-8").rstrip(), json.dumps({**order, "number": secrets.token_hex(16)})
    text = f"{reuseblock.with_block(task, reuseblock.points_of(args.rules))}\n{START.format(skills=order['skills'])}{package_duty.ordered_tests(task)}{line}\n"
    if len(text.encode()) > BRIEF_BYTES:
        raise ValueError(f"the task with its start text holds {len(text.encode())} bytes, over {BRIEF_BYTES}")
    written = {args.orders / f"{args.topic}.json": f"{line}\n", args.orders / f"{args.topic}.txt": text}
    there = [str(path) for path in written if path.exists()]
    if there:
        raise ValueError(f"an order is written once, and there is {', '.join(there)}")
    for path, content in written.items():
        private(path, content)
        print(path)
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    words = parser.add_subparsers(dest="word", required=True)
    for word, run in (("check", cmd_check), ("seal", cmd_seal)):
        one = words.add_parser(word)
        one.add_argument("folder", type=Path)
        one.add_argument("--order", type=Path, required=word == "seal")
        one.set_defaults(run=run)
    words.choices["check"].add_argument("--after", type=int, required=True)
    new = words.add_parser("order")
    new.add_argument("task", type=Path)
    for name in (*FROM_ORDER, "orders", "rules"):
        new.add_argument(f"--{name}", type=str if name in FROM_ORDER else Path, required=True)
    new.set_defaults(run=cmd_order)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
