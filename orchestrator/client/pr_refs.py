"""Args:
    The pull request references of a Match card (requirement 133), parsed
    exactly as PrLinks of templates/prlinks.js parses them in the page, and
    the pinned head of a `gh pr merge ... --match-head-commit <sha>` call
    (requirement 135). The hub imports this module to list the wanted diffs
    and to cap them per card, client/github_diffs.py on the host to check
    every wanted ref before a gh call and to cap what it stores, so it reads
    no file and reaches no network.

Returns:
    refs(), pinned(), wanted_ref(), pr_key(), diff_key(), check_key(),
    lines() and cap().
"""

from __future__ import annotations

import re

PART = r"[A-Za-z0-9_.-]{1,100}"
NUMBER = r"[1-9][0-9]{0,6}"
LIMIT = 3
SLUG = re.compile(rf"({PART})/({PART})")
WHOLE_NUMBER = re.compile(NUMBER)
URL_REF = re.compile(rf"(?<![A-Za-z0-9_.-])https?://(?:www\.)?github\.com/({PART})/({PART})/pull/({NUMBER})(?![A-Za-z0-9_])")
SHORT_REF = re.compile(rf"(?<![A-Za-z0-9_./:-])({PART})/({PART})#({NUMBER})(?![A-Za-z0-9_])")
HOME = re.compile(rf"(?:^|/)github\.com/({PART})/({PART})(?:/|\Z)")
SEPARATOR = re.compile(r"\|\||&&|[;|&\n]")
QUOTED = re.compile(r"""(["'])(.*)\1""")
DOTS = re.compile(r"\.+")
REPO_FLAGS = ("--repo", "-R")
PIN_FLAG = "--match-head-commit"
SHA = re.compile(r"[0-9a-f]{7,40}")
FULL_SHA = re.compile(r"[0-9a-f]{40}")
BASE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,254}")
FILE_LINES = 400
CARD_LINES = 3000
RETRY_SECONDS = 600
WANTED_LIMIT = 60


def ref_of(owner: str, repo: str, number: str) -> dict:
    """Returns:
        {owner, repo, number, slug: "owner/repo#number", url: the
        github.com pull request URL}, as refOf() of prlinks.js.
    """
    return {"owner": owner, "repo": repo, "number": number, "slug": f"{owner}/{repo}#{number}", "url": f"https://github.com/{owner}/{repo}/pull/{number}"}


def unquoted(word: str) -> str:
    found = QUOTED.fullmatch(word)
    return found[2] if found else word


def home_of(directory: object) -> tuple[str, str] | None:
    found = HOME.search(directory if isinstance(directory, str) else "")
    return (found[1], found[2]) if found else None


def gh_call(segment: str, home: tuple[str, str] | None) -> tuple[dict, str] | None:
    """Args:
        segment: one shell command between separators.
        home: home_of() of the card's directory.

    Returns:
        (ref_of(), pin) of its gh pr <verb> <number> call, the repo from
        --repo/-R, else from home, as ghRef() of prlinks.js; pin the
        lowercased --match-head-commit value of a gh pr merge call when it
        is a hex sha, else "". None when it names no pull request.
    """
    words = segment.split()
    at = next((index for index, word in enumerate(words) if word == "gh" and index + 1 < len(words) and words[index + 1] == "pr"), -1)
    if at < 0 or at + 2 >= len(words) or words[at + 2].startswith("-"):
        return None
    rest = words[at + 3 :]
    repo = None
    number = None
    pin = ""
    index = 0
    while index < len(rest):
        word = rest[index]
        flag = next((name for name in REPO_FLAGS if word == name or word.startswith(f"{name}=")), None)
        if flag:
            repo = unquoted((rest[index + 1] if index + 1 < len(rest) else "") if word == flag else word[len(flag) + 1 :])
            index += 1 if word == flag else 0
        elif number is None and WHOLE_NUMBER.fullmatch(word):
            number = word
        if word == PIN_FLAG or word.startswith(f"{PIN_FLAG}="):
            value = unquoted((rest[index + 1] if index + 1 < len(rest) else "") if word == PIN_FLAG else word[len(PIN_FLAG) + 1 :]).lower()
            pin = pin or (value if SHA.fullmatch(value) else "")
        index += 1
    if number is None:
        return None
    pin = pin if words[at + 2] == "merge" else ""
    if repo is None:
        return (ref_of(home[0], home[1], number), pin) if home else None
    slug = SLUG.fullmatch(repo)
    return (ref_of(slug[1], slug[2], number), pin) if slug else None


def refs_in(text: object, home: tuple[str, str] | None) -> list[dict]:
    source = text if isinstance(text, str) else ""
    calls = [found[0] for found in (gh_call(segment, home) for segment in SEPARATOR.split(source)) if found]
    urls = [ref_of(*found.groups()) for found in URL_REF.finditer(source)]
    shorts = [ref_of(*found.groups()) for found in SHORT_REF.finditer(source)]
    return [*calls, *urls, *shorts]


def refs(texts: list[object], directory: object) -> list[dict]:
    """Args:
        texts: the card's command and reason, in that order; a missing one
            is skipped.
        directory: the card's directory, the repo of a gh pr call without
            --repo.

    Returns:
        The ref_of() of every pull request they name, case-insensitive
        duplicates collapsed, at most LIMIT: refs() of prlinks.js.
    """
    home = home_of(directory)
    seen: set[str] = set()
    found = []
    for ref in (ref for text in texts for ref in refs_in(text, home)):
        key = ref["slug"].lower()
        if key not in seen and len(found) < LIMIT:
            seen.add(key)
            found.append(ref)
    return found


def pinned(command: object, directory: object) -> dict[str, str]:
    """Returns:
        {pr_key(): sha} of every gh pr merge call of command that pins the
        head with --match-head-commit, the first pin of a pull request kept.
    """
    home = home_of(directory)
    found: dict[str, str] = {}
    for call in (gh_call(segment, home) for segment in SEPARATOR.split(command if isinstance(command, str) else "")):
        if call and call[1]:
            found.setdefault(pr_key(call[0]["owner"], call[0]["repo"], call[0]["number"]), call[1])
    return found


def fetchable(owner: str, repo: str) -> bool:
    """Returns:
        Whether owner and repo, already of PART, may go into a gh api path:
        a part of dots only would climb out of repos/ on GitHub's side.
    """
    return not DOTS.fullmatch(owner) and not DOTS.fullmatch(repo)


def wanted_ref(raw: object) -> dict | None:
    """Args:
        raw: one wanted ref the hub lists: {repo: "owner/repo", number,
            sha: a pinned head or ""}.

    Returns:
        {owner, repo, number, sha} when every part matches the strict parts
        of requirement 133 and the sha is "" or a hex sha; None for
        anything else, which is never fetched.
    """
    if not isinstance(raw, dict) or set(raw) != {"repo", "number", "sha"}:
        return None
    slug = SLUG.fullmatch(raw["repo"]) if isinstance(raw["repo"], str) else None
    number = raw["number"]
    sha = raw["sha"]
    if slug is None or not fetchable(slug[1], slug[2]) or isinstance(number, bool) or not isinstance(number, int) or not WHOLE_NUMBER.fullmatch(str(number)):
        return None
    if not isinstance(sha, str) or (sha and not SHA.fullmatch(sha)):
        return None
    return {"owner": slug[1], "repo": slug[2], "number": number, "sha": sha}


def pr_key(owner: str, repo: str, number: object) -> str:
    return f"{owner}/{repo}#{number}".lower()


def diff_key(owner: str, repo: str, base: str, sha: str) -> str:
    """Returns:
        The cache key of a pull request diff: owner/repo@base...sha, owner
        and repo lowercased as GitHub ignores their case.
    """
    return f"{owner.lower()}/{repo.lower()}@{base}...{sha}"


def check_key(slug: str, ref: str) -> str:
    """Returns:
        The key of a head's check runs (387): owner/repo@ref, the slug
        lowercased as GitHub ignores its case, ref a head sha or
        heads/<branch>.
    """
    return f"{slug.lower()}@{ref}"


def lines(patch: str) -> int:
    return patch.count("\n") + 1 if patch else 0


def cap(files: list[dict], budget: int) -> tuple[list[dict], int]:
    """Args:
        files: diff files with a patch, in their order.
        budget: the patch lines still free, CARD_LINES for a whole card.

    Returns:
        (files, used): each file whose patch passes FILE_LINES or the lines
        left in budget keeps its counts with an empty patch and capped
        true; used the lines of the patches kept.
    """
    kept = []
    used = 0
    for file in files:
        count = lines(file["patch"])
        over = file.get("capped") is True or count > FILE_LINES or used + count > budget
        used += 0 if over else count
        kept.append({**file, "patch": "" if over else file["patch"], "capped": over})
    return kept, used
