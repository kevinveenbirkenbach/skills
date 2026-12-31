from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

from avatars import HTTP_SECONDS
from kvb_orchestrator import belts as rules
from kvb_orchestrator.records import epoch, iso_epoch, read_json, write_atomic

ROOT = "https://api.github.com"
API = f"{ROOT}/search/issues"
COMMITS = f"{ROOT}/search/commits"
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "agent-orchestrator-belts"}
PACE = 6.0
PER_PAGE = 100
PAGES = 10
REVIEW_PAGES = 3
SEARCH_BUDGET = 150
CORE_BUDGET = 50
LIMIT = 8 << 20
RETRIES = 2
RETRY_CAP = 120
LIMITED = (403, 429)
UNKNOWN_LOGIN = 422
COUNTED_REVIEWS = ("APPROVED", "CHANGES_REQUESTED")
REVIEWED = "reviewed-by:{login} type:pr"
AUTHORED = "author:{login} type:pr"
COMMITTED = "author:{login}"
REPOSITORY = re.compile(r"https://api\.github\.com/repos/([A-Za-z0-9-]+)/[^/]+")
PULL = re.compile(r"https://api\.github\.com/repos/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)/pulls/([0-9]{1,9})")
REVIEWS = re.compile(rf"{PULL.pattern}/reviews")
FIGURES = "belts-figures.json"
FIGURE_KEYS = ("t", "unknown", "merged", "reviewed", "authored", "committed")

Get = Callable[[str], object]


class Spent(Exception):
    pass


class SourceFailed(Exception):
    pass


class Partial(SourceFailed):
    pass


class Budget:
    """Args:
        get: fetch() or a stand-in.
        search: the requests to GitHub's search API this run may send.
        core: the requests to GitHub's core API (60 an hour without a token) this run may send.

    Returns:
        Called as get is; Spent, before anything is sent, once the request's API has no budget left.
    """

    def __init__(self, get: Get, search: int, core: int) -> None:
        self.get = get
        self.left = {"search": search, "core": core}

    def __call__(self, url: str) -> object:
        kind = "search" if url.startswith(f"{ROOT}/search/") else "core"
        if self.left[kind] <= 0:
            raise Spent(kind)
        self.left[kind] -= 1
        return self.get(url)


class WithinApi(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, *answer):
        return super().redirect_request(req, *answer) if answer[-1].startswith(f"{ROOT}/") else None


def github_opener() -> urllib.request.OpenerDirector:
    """Returns:
        The opener fetch() sends through: HTTPS alone, without the file, ftp,
        data or plain http handler of urllib's default opener, following a
        redirect only to another URL under ROOT; any other scheme raises
        URLError.
    """
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.HTTPSHandler(), urllib.request.UnknownHandler(), urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor(), WithinApi()):
        opener.add_handler(handler)
    return opener


def retry_after(error: urllib.error.HTTPError, now: float) -> float | None:
    """Returns:
        The seconds GitHub asks a rate-limited request to wait (Retry-After,
        else the reset of a spent limit), None for any other error or a wait
        beyond RETRY_CAP, which fails the run instead.
    """
    if error.code not in LIMITED or error.headers is None:
        return None
    named = error.headers.get("Retry-After")
    if named is not None and named.strip().isdigit():
        wait = float(named.strip())
    elif error.headers.get("X-RateLimit-Remaining") == "0" and str(error.headers.get("X-RateLimit-Reset", "")).isdigit():
        wait = float(error.headers["X-RateLimit-Reset"]) - now + 1
    else:
        return None
    return max(wait, 0.0) if wait <= RETRY_CAP else None


def fetch(url: str, opener: urllib.request.OpenerDirector) -> object:
    """Args:
        url: a URL under ROOT; any other is refused before anything is sent.
        opener: github_opener() or a stand-in.

    Raises:
        OSError for an unreachable host or an HTTP error, after waiting out
        at most RETRIES rate limits GitHub names a wait for; ValueError for
        a URL outside ROOT and an answer that is no JSON of at most LIMIT
        bytes. Sends no token, only the generic client name.
    """
    if not url.startswith(f"{ROOT}/"):
        raise ValueError(f"a {urllib.parse.urlsplit(url).scheme or 'relative'} URL outside {ROOT}, not asked")
    for attempt in range(RETRIES + 1):
        time.sleep(PACE)
        request = urllib.request.Request(url, headers=HEADERS)
        try:
            with opener.open(request, timeout=HTTP_SECONDS) as response:
                data = response.read(LIMIT + 1)
        except urllib.error.HTTPError as error:
            wait = retry_after(error, time.time())
            if wait is None or attempt == RETRIES:
                raise
            time.sleep(wait)
            continue
        if len(data) > LIMIT:
            raise ValueError("search answer above the limit")
        return json.loads(data)
    raise OSError("no answer")


def month_of(ts: float) -> str:
    return time.strftime("%Y-%m", time.gmtime(ts))


def merged_at(item: dict) -> object:
    pull = item.get("pull_request")
    return (pull.get("merged_at") if isinstance(pull, dict) else None) or item.get("closed_at")


def items_of(answer: object) -> list[dict]:
    items = answer.get("items") if isinstance(answer, dict) else None
    if not isinstance(items, list):
        raise TypeError("search answer without items")
    if answer.get("incomplete_results"):
        raise Partial("GitHub's search ran out of time and gave a part of its results only; the next run asks again")
    return [item for item in items if isinstance(item, dict)]


def window(query: str, get: Get) -> tuple[list[dict], bool]:
    """Returns:
        The oldest PAGES pages of PER_PAGE items of an issue search, all that
        GitHub shows of one search, and whether they are all of its items.
    """
    found = []
    for page in range(1, PAGES + 1):
        answer = get(f"{API}?{urllib.parse.urlencode({'q': query, 'sort': 'created', 'order': 'asc', 'per_page': PER_PAGE, 'page': page})}")
        found += items_of(answer)
        if len(answer["items"]) < PER_PAGE:
            return found, True
    return found, False


def searched(query: str, get: Get) -> list[dict]:
    """Returns:
        Every item of an issue search, each once: past what GitHub shows of
        one search, the next one starts at the time the last item was created.
        SourceFailed when that brings nothing new, so no figure is cut short
        silently.
    """
    found, since = {}, ""
    while True:
        items, whole = window(f"{query}{since}", get)
        known = len(found)
        for item in items:
            found.setdefault(item.get("url"), item)
        if whole:
            return list(found.values())
        last = items[-1].get("created_at") if len(found) > known else None
        if iso_epoch(last) is None:
            raise SourceFailed(f"GitHub search {query!r}: results beyond {len(found)} left out")
        since = f" created:>={last}"


def merged_prs(login: str, get: Get) -> list[dict]:
    """Returns:
        {"owner", "month", "ts"} of each pull request the login merged in
        any repository; one without a repository or a time is skipped.
    """
    found = []
    for item in searched(rules.search_query(login), get):
        url = item.get("repository_url")
        owner = REPOSITORY.fullmatch(url) if isinstance(url, str) else None
        ts = iso_epoch(merged_at(item)) if owner else None
        if ts is not None:
            found.append({"owner": owner[1], "month": month_of(ts), "ts": ts})
    return found


def author_of(item: object) -> str | None:
    user = item.get("user") if isinstance(item, dict) else None
    author = user.get("login") if isinstance(user, dict) else None
    return author if isinstance(author, str) else None


def foreign(item: dict, login: str) -> bool:
    author = author_of(item)
    return author is not None and author.casefold() != login.casefold()


def reviewed_prs(login: str, get: Get) -> list[dict]:
    """Returns:
        {"owner", "pr", "reviews", "updated"} of each pull request of
        another author the login reviewed: its owner, owner/repo#number, the
        API url of its reviews and its last update, which tells whether kept
        review times are current; a pull request of the login itself or of
        no known author counts no review.
    """
    found = []
    for item in searched(REVIEWED.format(login=login), get):
        pull = item.get("pull_request")
        url = pull.get("url") if isinstance(pull, dict) else None
        named = PULL.fullmatch(url) if isinstance(url, str) else None
        if named and isinstance(item.get("updated_at"), str) and foreign(item, login):
            found.append({"owner": named[1], "pr": f"{named[1]}/{named[2]}#{named[3]}", "reviews": f"{url}/reviews", "updated": item["updated_at"]})
    return found


def commit_date(item: dict) -> object:
    commit = item.get("commit")
    author = commit.get("author") if isinstance(commit, dict) else None
    return author.get("date") if isinstance(author, dict) else None


def newest(url: str, when: Callable[[dict], object], get: Get) -> float | None:
    items = items_of(get(url))
    return iso_epoch(when(items[0])) if items else None


def searched_figures(login: str, now: float, get: Get) -> dict:
    """Returns:
        The login's figures as of now: merged_prs(), reviewed_prs(), the time
        of its newest pull request (authored) and of its newest commit
        (committed); for a login GitHub refuses with HTTP 422 (renamed or
        gone) unknown and no figure, named on stderr.
    """
    newest_of = {"sort": "created", "order": "desc", "per_page": 1}
    try:
        return {
            "t": now, "unknown": False, "merged": merged_prs(login, get), "reviewed": reviewed_prs(login, get),
            "authored": newest(f"{API}?{urllib.parse.urlencode({'q': AUTHORED.format(login=login), **newest_of})}", lambda item: item.get("created_at"), get),
            "committed": newest(f"{COMMITS}?{urllib.parse.urlencode({'q': COMMITTED.format(login=login), **newest_of, 'sort': 'author-date'})}", commit_date, get),
        }
    except urllib.error.HTTPError as error:
        if error.code != UNKNOWN_LOGIN:
            raise
    print(f"belts: {login}: GitHub knows no such login (HTTP {UNKNOWN_LOGIN}), skipped", file=sys.stderr)
    return {"t": now, "unknown": True, "merged": [], "reviewed": [], "authored": None, "committed": None}


def counted_at(review: object, login: str) -> float | None:
    """Returns:
        When the login submitted the review; None for a review of another
        author, of no COUNTED_REVIEWS state or without a time.
    """
    author = author_of(review)
    counted = author is not None and author.casefold() == login.casefold() and review.get("state") in COUNTED_REVIEWS
    return iso_epoch(review.get("submitted_at")) if counted else None


def review_times(login: str, url: str, get: Get) -> list[float]:
    """Returns:
        The times, oldest first, at which the login submitted a review of
        one of COUNTED_REVIEWS states to the pull request whose reviews url
        names; SourceFailed when more than REVIEW_PAGES pages of them exist,
        so none is left out silently.
    """
    times = []
    for page in range(1, REVIEW_PAGES + 1):
        answer = get(f"{url}?{urllib.parse.urlencode({'per_page': PER_PAGE, 'page': page})}")
        if not isinstance(answer, list):
            raise TypeError("reviews answer is no list")
        times += [ts for review in answer if (ts := counted_at(review, login)) is not None]
        if len(answer) < PER_PAGE:
            return sorted(times)
    raise SourceFailed(f"{url}: more than {REVIEW_PAGES * PER_PAGE} reviews, the rest left out")


def merged_shaped(pr: object) -> bool:
    return isinstance(pr, dict) and isinstance(pr.get("owner"), str) and isinstance(pr.get("month"), str) and epoch(pr.get("ts")) is not None


def reviewed_shaped(pr: object) -> bool:
    return isinstance(pr, dict) and all(isinstance(pr.get(key), str) for key in ("owner", "pr", "reviews", "updated")) and REVIEWS.fullmatch(pr["reviews"]) is not None


def times_shaped(pr: object) -> bool:
    return isinstance(pr, dict) and isinstance(pr.get("updated"), str) and isinstance(pr.get("times"), list) and all(epoch(ts) is not None for ts in pr["times"])


def listed(value: object, shaped: Callable[[object], bool]) -> bool:
    return isinstance(value, list) and all(map(shaped, value))


def figures_shaped(entry: object) -> bool:
    """Returns:
        Whether a login's stored figures have the shape searched_figures()
        writes, every reviews url one of a pull request under ROOT (REVIEWS),
        so a planted file, foreign host or FIFO URL is never asked.
    """
    if not isinstance(entry, dict) or tuple(sorted(entry)) != tuple(sorted(FIGURE_KEYS)) or epoch(entry["t"]) is None or not isinstance(entry["unknown"], bool):
        return False
    dated = all(entry[key] is None or epoch(entry[key]) is not None for key in ("authored", "committed"))
    return dated and listed(entry["merged"], merged_shaped) and listed(entry["reviewed"], reviewed_shaped)


def table(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def held_figures(path: Path) -> dict:
    """Returns:
        {"round", "logins", "reviews"} of FIGURES: when the current round of
        lookups began (None before the first), per login its
        searched_figures(), per login and pull request {"updated", "times"}
        of its reviews; a missing, corrupt or misshaped part counts as never
        read.
    """
    raw = table(read_json(path))
    logins = {login: entry for login, entry in table(raw.get("logins")).items() if figures_shaped(entry)}
    reviews = {login: {key: pr for key, pr in prs.items() if times_shaped(pr)} for login, prs in table(raw.get("reviews")).items() if isinstance(prs, dict)}
    return {"round": epoch(raw.get("round")), "logins": logins, "reviews": reviews}


def save_figures(path: Path, figures: dict) -> None:
    write_atomic(path, json.dumps(figures, sort_keys=True).encode("utf-8"))


def reviews_due(login: str, held: dict, times: dict, get: Get, save: Callable[[], None]) -> int:
    """Returns:
        How many review lookups of the login wait for a later run, once every
        other one is kept in times: a pull request whose last update changed
        is asked again, one the login no longer reviewed is dropped.
    """
    wanted = {pr["pr"]: pr for pr in held["reviewed"]}
    for gone in sorted(set(times) - set(wanted)):
        del times[gone]
    pending = 0
    for key, pr in sorted(wanted.items()):
        if key in times and times[key]["updated"] == pr["updated"]:
            continue
        try:
            times[key] = {"updated": pr["updated"], "times": review_times(login, pr["reviews"], get)}
        except Spent:
            pending += 1
            continue
        save()
    return pending


def gather(figures: dict, known: list[tuple[str, bool]], now: float, get: Get, save: Callable[[], None]) -> int:
    """Args:
        figures: held_figures() with its round set, filled in place.
        known: the logins to rank with their operator flag.
        now: epoch seconds of the run.
        get: fetch() with its opener, or a stand-in.
        save: keeps figures on disk, called after each login and lookup.

    Returns:
        How many logins and review lookups wait for a later run because this
        run spent its Budget or GitHub answered a search in part; a login
        searched in this round is not searched again, so figures never
        expire before the run that completes them.
    """
    budget = Budget(get, SEARCH_BUDGET, CORE_BUDGET)
    pending = 0

    def current(login: str) -> bool:
        return login in figures["logins"] and figures["logins"][login]["t"] >= figures["round"]

    for login, _operator in known:
        if current(login):
            continue
        try:
            figures["logins"][login] = searched_figures(login, now, budget)
        except Partial as error:
            print(f"belts: {login}: {error}; the next run searches this login again; for one now start kvb-orchestrator-belts.service", file=sys.stderr)
            pending += 1
            continue
        except Spent:
            pending += 1
            continue
        save()
    for login, _operator in known:
        if current(login):
            pending += reviews_due(login, figures["logins"][login], figures["reviews"].setdefault(login, {}), budget, save)
    return pending
