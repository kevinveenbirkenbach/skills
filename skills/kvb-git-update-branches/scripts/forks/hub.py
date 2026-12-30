"""Ask GitHub; the only call that writes can name nothing but a pinned fork."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request

from pins import Fork, Settings

SECONDS = 30
PAGE = 100
HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "kvb-forks"}


class Unread(Exception):
    pass


class Missing(Unread):
    pass


class Hub:
    def __init__(self, settings: Settings, token: str) -> None:
        self.api = settings.api
        self.token = token

    def _call(self, method: str, path: str, body: dict | None):
        url = f"{self.api}/{path}"
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(url, data=data, headers=HEADERS, method=method)
        request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(request, timeout=SECONDS) as answer:
                if answer.geturl() != url:
                    raise Unread(f"{method} {path}: moved to another address")
                return json.load(answer)
        except urllib.error.HTTPError as error:
            error.close()
            raise (Missing if error.code == http.HTTPStatus.NOT_FOUND else Unread)(f"{method} {path}: HTTP {error.code}") from error
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise Unread(f"{method} {path}: {type(error).__name__}") from error

    def read(self, path: str):
        return self._call("GET", path, None)

    def write(self, method: str, fork: Fork, path: str, body: dict):
        return self._call(method, f"repos/{fork.full}/{path}", body)

    def pages(self, path: str, key: str = "") -> list[dict]:
        """Args:
            path: a list address that already has a query.
            key: the field that holds the rows, "" when the answer is the list.
        """
        rows, page = [], 1
        while True:
            answer = self.read(f"{path}&per_page={PAGE}&page={page}")
            more = answer[key] if key else answer
            rows += more
            if len(more) < PAGE:
                return rows
            page += 1

    def head(self, repo: str, branch: str) -> str:
        return self.read(f"repos/{repo}/git/ref/heads/{branch}")["object"]["sha"]
