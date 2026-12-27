"""Which pull requests an operator row merges; what a script file merges stays unread."""

from __future__ import annotations

import argparse
import itertools
import re
import shlex
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

PINNED = "--match-head-commit"
PR_URL = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)")
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
ENDS = "();<>|&`"
SHELLS = ("bash", "sh", "zsh", "dash", "ksh", "eval", "$SHELL", "su", "flock", "script", "parallel", "watch", "ssh")
TEXTS = (*SHELLS, "env")
WHOLE = ("eval", "ssh", "watch", "parallel")
TEXT_FLAG = re.compile(r"-[a-z]*c|-S|--(?:command|split-string)")
READERS = ("source", ".")
STARTERS = ("sudo", "doas", "env", "exec", "nohup", "command", "time", "timeout", "nice", "ionice", "setsid", "stdbuf", "systemd-run", "busybox")
OPENERS = ("{", "!", "if", "then", "elif", "else", "while", "until", "do")
INNER = ("$(", "`")
PRINTED = re.compile(r"\$|\$\(.*|`.*", re.DOTALL)
QUOTING = str.maketrans("", "", "\"'\\$")
EXPANDED = re.compile(r"[$`{}*?\[]")
MENTION = re.compile(r"(?<![\w.-])(?<!\.config/)gh(?![\w./-])")
REDIRECTED = re.compile(r"(?<=\s)\d(?=[<>])")
API = re.compile(r"/merges?(?=$|[?#])|mergePullRequest|mergeBranch|enqueuePullRequest|enablePullRequestAutoMerge|updateRefs?|createRef|createCommitOnBranch")
WRITTEN = ((re.compile(r"git/refs(?=$|[/?#])"), ("GET", "DELETE")), (re.compile(r"/contents/"), ("GET",)))
FIELD = re.compile(r"-[fF].*|--(?:raw-)?field.*|--input.*", re.DOTALL)
ROW_FLAG = re.compile(r"--co(m|mm|mma|mman|mmand)?")
SOMEWHERE_ELSE = re.compile(r"\$(\w+|\{[^}]*\}|\(.*\))?|`.*`|", re.DOTALL)
ASSIGNED = re.compile(r"\w+=")
LASTING = re.compile(r"[\d.]+[smhd]?")
READS_INPUT = re.compile(r"-[a-z]*s[a-z]*")
VALUED = re.compile(r"[-+]\w*[oO]|--rcfile|--init-file")
SWITCHES = (("--admin",), ("--disable-auto",), ("--delete-branch", "-d"), ("--merge", "-m"), ("--rebase", "-r"), ("--squash", "-s"))
GIT_TEXT = re.compile(r"-[a-zA-Z]*m|--message")
GH_TEXT = re.compile(r"-[tbn]|--(?:subject|body|title|notes)")
VALUES = (("--body", "-b"), ("--body-file", "-F"), ("--subject", "-t"), ("--author-email", "-A"))


class Merge(NamedTuple):
    """One `gh pr merge`; pinned is the commit it is bound to, empty for none."""

    repo: str
    number: int
    pinned: str


class Reader(argparse.ArgumentParser):
    """Reads words as gh does and raises ValueError where argparse would end the program."""

    def error(self, message: str) -> None:
        raise ValueError(f"a merge row must be readable word by word: {message}")


def reader(*names: str) -> Reader:
    found = Reader(add_help=False, allow_abbrev=False)
    for name in names:
        found.add_argument(name)
    return found


def merge_reader() -> Reader:
    found = reader("pull", PINNED)
    for names in SWITCHES:
        found.add_argument(*names, action="store_true")
    for names in VALUES:
        found.add_argument(*names)
    return found


def merge_at(words: list[str], place: str | None) -> Merge:
    """Args:
        words: what follows one `gh pr merge`.
        place: the repository a --repo of the same command names.
    """
    asked = merge_reader().parse_args(words)
    url = PR_URL.fullmatch(asked.pull)
    repo, number = (url[1], url[2]) if url else (place, asked.pull)
    if repo is None or not number.isdigit() or not REPO.fullmatch(repo):
        raise ValueError("a merge row names its pull request as a URL or as <number> --repo <owner/repo>")
    pinned = vars(asked)[PINNED.strip("-").replace("-", "_")]
    return Merge(repo, int(number), pinned if pinned else "")


def writes_branch(words: list[str]) -> bool:
    """Args:
        words: what follows `gh`, from api on.

    Returns:
        Whether the call moves a branch or commits to one through the API.
    """
    asked = [*behind(words, ("-X", "--method").__contains__), *(word[2:] for word in words if word.startswith("-X") and word != "-X")]
    method = asked[-1].upper() if asked else "POST" if any(map(FIELD.fullmatch, words)) else "GET"
    return any(method not in harmless and any(map(address.search, words)) for address, harmless in WRITTEN)


def refuse_detour(words: list[str]) -> None:
    """Raises:
        ValueError: gh merges here in a way no gate reads.
    """
    if words[:1] == ["api"] and any(map(API.search, words)):
        raise ValueError("nobody can gate a merge through gh api; use gh pr merge")
    if words[:1] == ["api"] and writes_branch(words):
        raise ValueError("gh api moves a branch here that no gate reads; push it or merge its pull request")
    if [word for word in words if not word.startswith("-")][:2] in (["alias", "set"], ["alias", "import"]):
        raise ValueError("a new name for a gh call hides what it runs; write the call out")


def merge_of(words: list[str]) -> Merge | None:
    """Args:
        words: what follows one `gh`.
    """
    refuse_detour(words)
    if words[:1] != ["pr"]:
        return None
    outer = reader()
    outer.add_argument("--repo", "-R")
    place, rest = outer.parse_known_args(words[1:])
    if rest and (EXPANDED.search(rest[0]) or (rest[0].startswith("-") and len(rest) > 1)):
        raise ValueError(f"nobody can tell what gh pr {rest[0]} does; write the call out")
    return merge_at(rest[1:], place.repo) if rest[:1] == ["merge"] else None


def bare(command: str) -> str:
    """Returns:
        The text without the marks that split a name in two; a written line
        end separates words.
    """
    return re.sub(r"\\[nrt]", " ", command).translate(QUOTING)


def mentions(command: str) -> int:
    """Returns:
        How often the text of a command that says merge names gh, in any
        program, order or quoting; 0 when it says no merge.
    """
    text = bare(command)
    return len(MENTION.findall(text)) if "merge" in text else 0


def written_out(words: Iterable[str]) -> list[str]:
    """Returns:
        The words with each `...` as $(...), so both read alike, also behind
        the = of a variable or a flag.
    """
    found, opened = [""], False
    for word in words:
        if "`" not in word or not ending(word):
            found.append(word)
            continue
        for mark in word:
            if mark != "`":
                found.append(mark)
                continue
            glued = found.pop() if not opened and found[-1].endswith("=") else ""
            found += [")"] if opened else [f"{glued}$", "("]
            opened = not opened
    return found[1:]


def words_of(command: str) -> list[str]:
    """Returns:
        The words of the command, a run of ENDS as a word of its own and
        written_out(); none when no shell can read it and it merges nothing.
    """
    lexer = shlex.shlex(REDIRECTED.sub("", command.replace("\\\n", " ")), posix=True, punctuation_chars=ENDS)
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        return written_out(lexer)
    except ValueError as error:
        if mentions(command):
            raise ValueError(f"a command that merges cannot be read: {error}") from error
        return []


def ending(word: str) -> bool:
    return bool(word) and set(word) <= set(ENDS)


def in_front(before: str, word: str) -> bool:
    """Returns:
        Whether the word behind one of STARTERS still belongs to it: a flag,
        what a flag is given, a variable, a time or the next starter.
    """
    return before.startswith("-") or word.startswith("-") or Path(word).name in STARTERS or bool(ASSIGNED.match(word) or LASTING.fullmatch(word))


def program(part: list[str]) -> list[str]:
    """Returns:
        The command from its program on, a shell also where it may be what a
        flag in front is given.
    """
    words = list(itertools.dropwhile(lambda word: word in OPENERS or ASSIGNED.match(word), part))
    if not words or Path(words[0]).name not in STARTERS:
        return words
    starts = (at for at, (before, word) in enumerate(itertools.pairwise(words), 1) if Path(word).name in SHELLS or not in_front(before, word))
    return words[next(starts, len(words)):]


def waiting(part: list[str]) -> bool:
    """Returns:
        Whether the program of the command is a shell without a command of
        its own, or one of READERS without a file, so it runs what its input
        says.
    """
    words = program(part)
    if not words or (words[0] not in READERS and Path(words[0]).name not in SHELLS):
        return False
    ends = (at for at, (before, word) in enumerate(itertools.pairwise(words), 1) if not word.startswith(("-", "+")) and not VALUED.fullmatch(before))
    end = next(ends, len(words))
    return end == len(words) or any(map(READS_INPUT.fullmatch, words[1:end]))


def unfolded(words: list[str]) -> Iterator[list[str]]:
    """Returns:
        Every simple command, a $(...) in it as the word $ and the commands
        inside that one in front of it.
    """
    levels: list[list[str]] = [[]]
    for word in words:
        if not ending(word):
            levels[-1].append(word)
            continue
        for mark in word:
            if mark == "(":
                levels.append([])
            elif mark == ")" and len(levels) > 1:
                yield levels.pop()
            elif mark in ";|&":
                yield levels[-1]
                levels[-1] = []
    yield from levels


def inner(part: list[str]) -> list[str]:
    """Returns:
        The words that are commands themselves.
    """
    marks = (*INNER, " ") if any(Path(word).name in TEXTS for word in part) else INNER
    return [word for word in part if any(mark in word for mark in marks)]


def runs_text(part: list[str], word: str) -> bool:
    """Returns:
        Whether a program in front of the word takes it as a command: one of
        WHOLE always, another of TEXTS behind a flag that says so; what
        follows gh is no program.
    """
    before = list(itertools.takewhile(lambda one: not is_gh(one), part[:part.index(word)]))
    names = {Path(one).name for one in before}
    return not names.isdisjoint(WHOLE) or (not names.isdisjoint(TEXTS) and any(map(TEXT_FLAG.fullmatch, before)))


def runs_printed(command: str) -> bool:
    """Returns:
        Whether what $(...) prints stands where a program does and no pr
        follows it, also in a text given to one of TEXTS.
    """
    for part in unfolded(words_of(command)):
        words = program(part)
        if words and PRINTED.fullmatch(words[0]) and words[1:2] != ["pr"]:
            return True
        if any(runs_printed(word if runs_text(part, word) else f": {word}") for word in inner(part)):
            return True
    return False


def commands(command: str, cut: Callable[[list[str]], list[str]]) -> Iterator[list[str]]:
    """Args:
        cut: what stays of the words of one simple command.

    Returns:
        The words of every simple command, also of the ones inside a text
        given to one of TEXTS or that a substitution holds.
    """
    for group in [list(group) for ended, group in itertools.groupby(words_of(command), key=ending) if not ended]:
        part = cut(group)
        yield part
        for word in inner(part):
            yield from commands(word, cut)


def without_rows(part: list[str]) -> list[str]:
    """Returns:
        The words of the command without the ones an `add` hands on as the
        command of a row.
    """
    start = part.index("add") if "add" in part else len(part)
    return [*part[:start], *(word for before, word in itertools.pairwise(["", *part[start:]]) if not ROW_FLAG.fullmatch(before) and not ROW_FLAG.fullmatch(word.partition("=")[0]))]


def behind(words: list[str], wanted: Callable[[str], object]) -> Iterator[str]:
    """Args:
        words: the words of one simple command.
        wanted: tells whether a flag is meant.

    Returns:
        What each such flag is given, joined by = or as the next word.
    """
    rest = iter(words)
    for word in rest:
        flag, joined, value = word.partition("=")
        if wanted(flag):
            yield value if joined else next(rest, "")


def is_gh(word: str) -> bool:
    return MENTION.search(word) is not None and Path(word.rpartition("=")[2]).name == "gh"


def named_last(part: list[str]) -> list[str]:
    """Returns:
        The command with a --repo right behind its first gh moved to the end,
        where gh reads it alike, so what gh does stands behind gh.
    """
    start = next((index for index, word in enumerate(part) if is_gh(word)), len(part)) + 1
    flag, joined, _ = "".join(part[start:start + 1]).partition("=")
    end = start if flag not in ("-R", "--repo") else start + 1 if joined else start + 2
    return [*part[:start], *part[end:], *part[start:end]]


def unclear(part: list[str], words: list[str]) -> bool:
    """Args:
        part: one simple command.
        words: what follows a gh in it.

    Returns:
        Whether xargs, the shell or, before a merge or a variable, a flag in
        front hides what gh does.
    """
    if "xargs" in part and not all("".join(words[at:at + 1])[:1].isalpha() for at in range(2 if words[:1] == ["pr"] else 1)):
        return True
    return bool(words) and (EXPANDED.search(words[0]) is not None or (words[0].startswith("-") and any("merge" in word or EXPANDED.search(word) for word in words)))


def told(parts: list[list[str]]) -> int:
    """Returns:
        How often a title, a message or a body given to git or gh talks of
        gh; one that is only its name or read as a command already counts as
        a call.
    """
    texts = [text for part in parts for text in behind(part, (GIT_TEXT if "git" in part else GH_TEXT).fullmatch) if text not in inner(part) and ("git" in part or any(map(is_gh, part)))]
    return sum(len(MENTION.findall(text)) for text in texts if not is_gh(text))


def known_late(parts: list[list[str]], calls: list[tuple[list[str], list[str]]]) -> bool:
    """Args:
        calls: per gh its simple command and what follows it.

    Returns:
        Whether a call is unclear(), or gh api takes its address from a
        variable while one is set that says merge.
    """
    kept = any(ASSIGNED.match(word) and "merge" in word for part in parts for word in part)
    return any(itertools.starmap(unclear, calls)) or (kept and any(words[:1] == ["api"] and "$" in "".join(words) for _, words in calls))


def by_address(part: list[str]) -> bool:
    """Returns:
        Whether the command asks GitHub's API by its address for what may be
        a merge.
    """
    return any("api.github.com" in word for word in part) and any(map(API.search, part))


def refuse_unread(command: str, parts: list[list[str]]) -> None:
    """Args:
        parts: commands() of the command, each named_last().

    Raises:
        ValueError: the command may merge where no gate reads it, as it
            names gh more often than its words call it.
    """
    if any(map(by_address, parts)):
        raise ValueError("nobody can gate a merge through the address of GitHub's API; use gh pr merge")
    if mentions(command) and (any(map(waiting, parts)) or runs_printed(command)):
        raise ValueError("a shell runs what its input or another command prints here; write the merge as a command of its own")
    calls = [(part, part[index + 1:]) for part in parts for index, word in enumerate(part) if is_gh(word)]
    if known_late(parts, calls):
        raise ValueError("what follows gh is known only once the row runs; write the call out")
    if mentions(command) > len(calls) + told(parts):
        raise ValueError("the merge gate cannot read every gh call of this row; write each as a command of its own, and a long text into a file")


def calls_of_gh(part: list[str]) -> list[list[str]]:
    """Returns:
        What follows each gh of one simple command; whatever stands before
        pr, in a variable or in a substitution counts as gh.
    """
    after = [part[index + 1:] for index, word in enumerate(part) if is_gh(word) or part[index + 1:index + 2] == ["pr"] or (word and SOMEWHERE_ELSE.fullmatch(word))]
    return [part, *after] if part[:1] == ["pr"] else after


def targets(command: str) -> list[Merge]:
    """Returns:
        Every merge of a pull request in command; raises ValueError when one
        cannot be read or does not name its repository.
    """
    parts = [named_last(part) for part in commands(command, list)]
    refuse_unread(command, parts)
    found = [merge_of(words) for part in parts for words in calls_of_gh(part)]
    return [merge for merge in found if merge is not None]


def suspicious(command: str) -> bool:
    """Returns:
        Whether the command adds an operator row that may merge.
    """
    text = bare(command)
    return "operator.py" in text and ("merge" in text or MENTION.search(text) is not None)


def kept_aside(command: str) -> bool:
    """Returns:
        Whether a variable set beside the rows, not inside one, keeps a call
        of gh.
    """
    return any(ASSIGNED.match(word) and MENTION.search(word) for part in commands(command, without_rows) for word in part)


def merge_rows(command: str) -> list[str]:
    """Returns:
        The command of every row an `add` in command brings, whatever stands
        for operator.py; raises ValueError when it stands somewhere else, or
        when it holds a variable while one is kept_aside().
    """
    rows = [row for part in commands(command, list) if "add" in part for row in behind(part[part.index("add"):], ROW_FLAG.fullmatch)]
    aside = kept_aside(command)
    if any(SOMEWHERE_ELSE.fullmatch(row) or (aside and "$" in row) for row in rows):
        raise ValueError("the command of the row stands in a variable or another file; write it out, so the merge gate can read it")
    return rows
