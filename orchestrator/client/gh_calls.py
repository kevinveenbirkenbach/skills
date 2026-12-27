"""Returns:
    GH: the base name of the program these checks read.
    LOGIN_FOLDER: the variable that names the folder of a gh login.
    LOGIN_TOKENS: the variables whose token gh prefers to that folder.
    problem: why no rule allows a gh call, the one place the read-only
        catalogue (237), every signed rule (261) and the permission hook ask
        (rule_match.refusal()).
    expanding: why not, when bash may pass gh other words than it shows.
    unlisted: the first word of a jq program that is not on the list.
    JQ_WORDS: the jq words that compute from the answer alone. Everything
        else is refused: env and $ENV, input, debug, halt_error, include,
        import, def and whatever a later gh adds.
    BY_OPTION: the gh groups that take a repository behind REPOS alone; in
        any other a bare word may name one, with its host.
    API_OPTIONS, SHOWN_OPTIONS: the options a reading call may hold, of
        gh api and of the SHOWN lists and views.
    VALUED: the options of gh api whose value is the next word.
"""

from __future__ import annotations

import itertools
import posixpath
import re
import string
from collections.abc import Iterable
from urllib.parse import unquote

GH = "gh"
LOGIN_FOLDER = "GH_CONFIG_DIR"
LOGIN_TOKENS = ("GH_TOKEN", "GITHUB_TOKEN")
API = "api"
GET = "GET"
JQ = ("--jq", "-q")
METHODS = ("--method", "-X")
FIELDS = ("--field", "--raw-field", "-F", "-f")
HEADERS = ("--header", "-H")
REPOS = ("--repo", "-R")
HOSTNAMES = ("--hostname", "-h")
INPUT = "--input"
GRAPHQL = "graphql"
QUERY = "query"
UNSEEN = "sends a GraphQL query from a file"
VALUED = frozenset({*JQ, *METHODS, *FIELDS, *HEADERS, INPUT, "--cache", "--preview", "--template", "-p", "-t"})
BY_OPTION = frozenset({API, "issue", "pr", "release", "run", "workflow"})
SHOWN = frozenset(itertools.product(("issue", "pr", "run"), ("list", "view")))
API_OPTIONS = frozenset({*JQ, *METHODS, *FIELDS, *HEADERS, "--cache", "--include", "--paginate", "--silent", "--slurp", "-i"})
SHOWN_OPTIONS = frozenset({
    *JQ, *REPOS, "--all", "--app", "--assignee", "--attempt", "--author", "--base", "--branch", "--comments", "--commit", "--created", "--draft", "--event",
    "--exit-status", "--head", "--job", "--json", "--label", "--limit", "--log", "--log-failed", "--mention", "--milestone", "--search", "--state", "--status",
    "--type", "--user", "--verbose", "--workflow", "-A", "-B", "-H", "-L", "-S", "-a", "-b", "-c", "-d", "-e", "-j", "-l", "-m", "-s", "-u", "-v",
})
ACCEPT = re.compile(r"accept:\s*application/vnd\.github[\w.+-]*", re.ASCII | re.IGNORECASE)
OWNED = re.compile(r"[\w.-]+/[\w.-]+", re.ASCII)
HOSTED = re.compile(r"[^/@]+@[^/:]+:.+|[^/]+/[^/]+/[^/]+", re.DOTALL)
ADDRESS = re.compile(r"//|[a-z][a-z0-9+.-]*://", re.IGNORECASE)
GITHUB = "https://github.com/"
FROM_FILE = re.compile(r"[^=]*=@")
GLUED = re.compile(r"-[A-Za-z].", re.DOTALL)
GLUED_GET = "-XGET"
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|\\.", re.DOTALL)
GLOB = re.compile(r"[*?]|\[.[^\]]*\]", re.DOTALL)
SETTLED = re.compile(r"(?!-)(?!(?:.*/)?\.{1,2}(?![\w.-]))/?[\w.-]+/", re.ASCII | re.DOTALL)
GRAPHQL_PATH = re.compile(r"/(?:graphql|[^/]*(?::(?:owner|repo|branch)\b|\{[a-z]+\}))", re.IGNORECASE)
MUTATION = re.compile(r"\bmutation\b", re.ASCII)
RESOLVED = re.compile(r"\s*mutation(?:\s+\w+)?\s*(?:\([^(){}]*\)\s*)?\{\s*(?:\w+\s*:\s*)?resolveReviewThread\s*\(\s*input\s*:\s*\{[^{}]*\}\s*\)\s*(?P<shown>\{[\w\s,{}]*\})\s*\}\s*", re.ASCII)
QUOTE = '"'
OPENS = frozenset({"(", "[", "{", QUOTE, "if"})
CLOSES = {")": "(", "]": "[", "}": "{", "end": "if"}
JQ_TEXT = re.compile(r'(?:[^"\\]|\\[^(])*(?:"|(?P<inner>\\\())')
JQ_CODE = re.compile(r'\s*(?:(?P<word>@?[A-Za-z_]\w*)|\.\.|\.[A-Za-z_]\w*|\$(?!ENV\b|__)[A-Za-z_]\w*|\d+|[()\[\]{}".,:;|?=<>!+*/%-]|\Z|(?P<other>\$\w*|.))', re.ASCII | re.DOTALL)
JQ_WORDS = frozenset({
    "@base32", "@base32d", "@base64", "@base64d", "@csv", "@html", "@json", "@sh", "@text", "@tsv", "@uri", "IN", "INDEX", "abs", "add", "all", "and", "any", "as",
    "ascii_downcase", "ascii_upcase", "capture", "catch", "ceil", "contains", "date", "dateadd", "del", "elif", "else", "empty", "end", "endswith", "error", "explode",
    "false", "first", "flatten", "floor", "foreach", "from_entries", "fromdate", "fromdateiso8601", "fromjson", "getpath", "group_by", "gsub", "has", "if", "implode",
    "in", "index", "indices", "inside", "isempty", "join", "keys", "keys_unsorted", "last", "length", "limit", "ltrimstr", "map", "map_values", "match", "max", "max_by",
    "min", "min_by", "mktime", "not", "now", "nth", "null", "or", "path", "paths", "range", "recurse", "reduce", "reverse", "rindex", "round", "rtrimstr", "scan",
    "select", "sort", "sort_by", "split", "splits", "startswith", "strftime", "strptime", "sub", "test", "then", "to_entries", "toarray", "todate", "todateiso8601",
    "tojson", "tonumber", "tostring", "transpose", "trim", "true", "try", "type", "unique", "unique_by", "until", "walk", "while", "with_entries",
})


def off_list(found: re.Match, opened: list[str], before: str) -> bool:
    """Args:
        found: a match of JQ_CODE.
        opened: the brackets open so far; one more or less after a bracket.
        before: the word or character before it.

    Returns:
        Whether the list of unlisted() does not hold it, or whether it
        closes a bracket that is not open.
    """
    token = found.group().strip(string.whitespace)
    if found["other"]:
        return True
    if found["word"] and opened[-1:] == ["{"] and before in ("{", ","):
        return False
    if found["word"] and token not in JQ_WORDS:
        return True
    if token in OPENS:
        opened.append(token)
        return False
    return token in CLOSES and (not opened or opened.pop() != CLOSES[token])


def unlisted(program: str) -> str:
    """Args:
        program: a jq program as gh gets it.

    Returns:
        The first word or character of it that is not on the list, "" for a
        program that reads only what gh answered. On the list are JQ_WORDS,
        fields (.env), variables but $ENV and $__…, numbers, the marks jq
        reads and, right after the { or a comma of an object, any word as
        its key; an if opens like a bracket up to its end, as a comma in it
        separates values, not keys. The text of a string is free, the
        program in each of its \\( ) is read like the rest. A comment is
        refused, so are a quote and a bracket without their pair.
    """
    opened, before, at = [], "", 0
    while at < len(program):
        inside = opened[-1:] == [QUOTE]
        found = (JQ_TEXT if inside else JQ_CODE).match(program, at)
        if found is None:
            return QUOTE
        at, token = found.end(), found.group().strip(string.whitespace)
        if inside:
            opened[-1:] = [QUOTE, "("] if found["inner"] else []
            token = QUOTE
        elif off_list(found, opened, before):
            return token
        before = token
    return opened[-1] if opened else ""


def apart(words: Iterable[str]) -> list[str]:
    """Returns:
        The words with the value of --name=value, and that of GLUED_GET, as
        a word of its own.
    """
    found = []
    for word in words:
        name, mark, value = word.partition("=")
        if word == GLUED_GET:
            found += [word[:2], word[2:]]
        else:
            found += [name, value] if mark and word.startswith("--") else [word]
    return found


def shared_problem(before: str, word: str, group: str) -> str:
    """Args:
        before: the word right before word, "" for the first.
        word: a word of apart() that is no jq program.
        group: the first word of the call, such as api or pr.

    Returns:
        What no gh call of any rule may hold: a word that sends it to
        another host than GitHub, by address, --hostname, a repository that
        is more than owner/name or, outside BY_OPTION, a bare word that may
        be one, or a short option with more behind its letter, which may
        hide a jq program or such a repository; "" for none.
    """
    address = ADDRESS.match(word) is not None and (group == API or not word.startswith(GITHUB))
    repo = (before in REPOS and OWNED.fullmatch(word) is None) or (group not in BY_OPTION and HOSTED.fullmatch(word) is not None)
    if address or repo or word in HOSTNAMES:
        return "asks another host than GitHub"
    return f"glues `{word[:20]}`, which may hide a jq program or a host" if GLUED.match(word) else ""


def reading_problem(before: str, word: str, api: bool, listed: frozenset[str]) -> str:
    """Args:
        before, word: as shared_problem() takes them.
        api: whether the call is gh api.
        listed: API_OPTIONS or SHOWN_OPTIONS, the options of the call.

    Returns:
        What a call that only reads may not hold: an option that is not
        listed, and for gh api another method than GET, a header that is no
        Accept of a GitHub media type, or a field whose value starts with @,
        which gh reads from a file into the address; "" for none.
    """
    if word.startswith("-") and word not in listed:
        return f"holds `{word[:40]}`, which is not on the list of read options"
    if before in METHODS and word != GET:
        return "names another method than GET"
    return field_problem(before, word) if api else ""


def field_problem(before: str, word: str) -> str:
    """Returns the part of reading_problem() that only gh api has: its headers and its fields."""
    if before in HEADERS and ACCEPT.fullmatch(word) is None:
        return "sends a request header of its own"
    return "takes a field value from a file" if before in FIELDS and FROM_FILE.match(word) else ""


def listed_options(split: list[str]) -> frozenset[str]:
    """Args:
        split: the words of a call, apart().

    Returns:
        The options it may hold when it only reads, gh api with GET as a
        method or one of SHOWN; none for any other call.
    """
    if split[:1] == [API] and any(before in METHODS and word == GET for before, word in itertools.pairwise(split)):
        return API_OPTIONS
    return SHOWN_OPTIONS if tuple(split[:2]) in SHOWN else frozenset()


def word_problem(before: str, word: str, group: str, listed: frozenset[str]) -> str:
    """Args:
        before, group: as shared_problem() takes them.
        word: a word of apart(), also a jq program.
        listed: listed_options() of the call.

    Returns:
        What stops this word: unlisted() of a jq program, of any other word
        shared_problem() and, when the call only reads, reading_problem();
        "" for none.
    """
    if before in JQ:
        read = unlisted(word)
        return f"reads `{read}` in its jq program, which is not on the list of words that read only the answer" if read else ""
    return shared_problem(before, word, group) or (reading_problem(before, word, group == API, listed) if listed else "")


def addresses(split: list[str]) -> list[str]:
    """Args:
        split: the words of a gh api call, apart().

    Returns:
        Those past api that are neither an option nor the value of one: the
        address the call asks.
    """
    found, takes = [], False
    for word in split[1:]:
        if not takes and not word.startswith("-"):
            found.append(word)
        takes = not takes and word in VALUED
    return found


def meets_graphql(address: str) -> bool:
    """Returns:
        Whether an address of gh api may be that of GraphQL once its escapes
        and dot segments are resolved and gh has filled in a placeholder of
        its first segment, such as {owner} or :branch.
    """
    path = unquote(re.split(r"[?#]", address, maxsplit=1)[0])
    return GRAPHQL_PATH.match(posixpath.normpath("/" + path.lstrip("/"))) is not None


def resolves_one(query: str) -> bool:
    """Returns:
        Whether a GraphQL document is one resolveReviewThread call and
        nothing else: RESOLVED, and the braces of what it shows close with
        the last of them only.
    """
    found = RESOLVED.fullmatch(query)
    return found is not None and 0 not in list(itertools.accumulate((char == "{") - (char == "}") for char in found["shown"]))[:-1]


def query_problem(query: str) -> str:
    """Args:
        query: the GraphQL document a call sends, or @ and its file.

    Returns:
        Why no rule allows it: UNSEEN for a file, or it holds the word
        mutation and is not resolves_one(); "" for none.
    """
    if query.startswith("@"):
        return UNSEEN
    return "runs a GraphQL mutation that is not one resolveReviewThread call" if MUTATION.search(query) and not resolves_one(query) else ""


def graphql_problem(split: list[str]) -> str:
    """Args:
        split: the words of a gh api call, apart().

    Returns:
        Why no rule allows a call that meets_graphql(): it spells the address
        in another way than GRAPHQL, takes its body from a file, or sends a
        query with a query_problem(); "" for none and for a REST call.
    """
    asked = [address for address in addresses(split) if meets_graphql(address)]
    if not asked:
        return ""
    if asked != [GRAPHQL]:
        return "names the GraphQL address in a form of its own"
    if INPUT in split:
        return UNSEEN
    queries = (word.partition("=")[2] for before, word in itertools.pairwise(split) if before in FIELDS and re.split(r"[\[=]", word, maxsplit=1)[0] == QUERY)
    return next(filter(None, map(query_problem, queries)), "")


def expanding(words: tuple[str, ...], written: tuple[str, ...]) -> str:
    """Args:
        words: as problem() takes them.
        written: the same words as the command spells them.

    Returns:
        Why no rule allows the call when bash may put the name of a file in
        the place of a word with a glob outside quotes: a jq program, a
        field, or any word whose first folder is not spelled out or that
        holds . or .. as a folder, so that a planted file could make it an
        option or another address; "" for none.
    """
    pairs = zip(itertools.pairwise(("", *words)), written, strict=True)
    open_ended = (word for (before, word), spelled in pairs if GLOB.search(QUOTED.sub("q", spelled)) and (before in (*JQ, *FIELDS) or SETTLED.match(word) is None))
    return next((f"holds `{word[:40]}`, which bash may replace by the name of a file" for word in open_ended), "")


def problem(words: tuple[str, ...]) -> str:
    """Args:
        words: the words of a gh call past the word gh, as bash passes them.

    Returns:
        Why no rule allows the call, worded to follow "the gh call", ""
        when one may: it starts with an option, which hides its command, or
        the first word_problem() of its words, else graphql_problem() of a
        gh api call. The checks of a call that reads list what is allowed,
        so an option a later gh adds waits for the operator.
    """
    if words and words[0].startswith("-"):
        return "starts with an option, so its command is not its first word"
    split = apart(words)
    group, listed = "".join(split[:1]), listed_options(split)
    found = (word_problem(before, word, group, listed) for before, word in itertools.pairwise(["", *split]))
    return next(filter(None, found), "") or (graphql_problem(split) if group == API else "")
