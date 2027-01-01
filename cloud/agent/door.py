"""Every way out of the cloud machine: git, GitHub through `gh api`, and the upload of a package."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

STATUS = re.compile(r"HTTP/\S+ (\d{3})")
SAID = re.compile(r"HTTP (\d{3})")
ETAG = re.compile(r"(?im)^etag: *(\S+)")
REPOSITORY = re.compile(r"([^/:]+)/([^/]+?)(?:\.git)?/?$")
ASKED = "cloud-agent.asked"
SECONDS = 60
UPLOAD_SECONDS = 600
PAGE = 100


class Silent(Exception):
    """GitHub or the network gave no answer; the same call may work later."""


class Refused(Exception):
    """The call is wrong or not allowed; its text is the reason."""


class Missing(Refused):
    """GitHub holds nothing of that number any more."""


def run(argv: list[str], stdin: str | None, seconds: int) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=seconds, check=False)
    except subprocess.TimeoutExpired as error:
        raise Silent(f"{argv[0]} gave no answer within {seconds} seconds") from error
    except OSError as error:
        raise Refused(f"{argv[0]} cannot start: {error}") from error


def git(*args: str) -> str:
    done = run(["git", *args], None, UPLOAD_SECONDS)
    if done.returncode != 0:
        raise Refused(f"git {' '.join(args)}: {done.stderr.strip()[-500:]}")
    return done.stdout.strip()


def push(branch: str) -> None:
    """Args:
        branch: takes HEAD. The caller has just read whose the draft is, so
            the hook of holder.py is told not to ask once more.
    """
    git("-c", f"{ASKED}=true", "push", "origin", f"HEAD:refs/heads/{branch}")


def known(ref: str) -> bool:
    return run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], None, SECONDS).returncode == 0


def top() -> str:
    """Returns:
        The folder of the repository the call stands in, empty outside of one.
    """
    return run(["git", "rev-parse", "--show-toplevel"], None, SECONDS).stdout.strip()


def repository() -> str:
    found = REPOSITORY.search(git("remote", "get-url", "origin"))
    if found is None:
        raise Refused("the address of the remote origin names no owner and repository")
    return f"{found[1]}/{found[2]}"


def problem(code: int, done: subprocess.CompletedProcess, body: str) -> Exception:
    """Returns:
        Silent for an answer a later call may turn around, else Refused, with
        what GitHub or gh said.
    """
    said = " ".join(f"{done.stderr} {body}".split())[:300]
    if code == 404:
        return Missing(f"GitHub answers 404: {said}")
    slow = code == 403 and "rate limit" in f"{done.stdout}{done.stderr}".lower()
    return (Silent if code >= 500 or code == 429 or slow else Refused)(f"GitHub answers {code}: {said}")


def api(method: str, path: str, data: dict | None, etag: str) -> tuple[object, str]:
    """Args:
        etag: of the last answer to this path, "" for none.

    Returns:
        The answer and its ETag; (None, etag) when GitHub says that nothing
        changed, which costs nothing.
    """
    argv = ["gh", "api", "--include", "--method", method, path, *(["--header", f"If-None-Match: {etag}"] if etag else []), *(["--input", "-"] if data is not None else [])]
    done = run(argv, None if data is None else json.dumps(data), SECONDS)
    status = STATUS.search(done.stdout) or SAID.search(done.stderr)
    if status is None:
        raise Silent(f"gh gave no answer {' '.join(done.stderr.split())}"[:300])
    code, (top, _, body) = int(status[1]), done.stdout.replace("\r\n", "\n").partition("\n\n")
    if code == 304:
        return None, etag
    if code >= 400:
        raise problem(code, done, body)
    found = ETAG.search(top)
    return json.loads(body), found[1] if found else ""


def comments(repo: str, number: int, since: str, etag: str) -> tuple[list[dict] | None, str]:
    """Returns:
        Every comment written or edited from since on and the ETag of the
        answer, (None, etag) when nothing changed. A full first page has
        none: it stays the same while the next one grows.
    """
    path = f"repos/{repo}/issues/{number}/comments?per_page={PAGE}&since={since}"
    found, fresh = api("GET", path, None, etag)
    if found is None:
        return None, etag
    chunk, page = found, 1
    while len(chunk) == PAGE:
        page += 1
        chunk, _ = api("GET", f"{path}&page={page}", None, "")
        found += chunk
    return found, fresh if page == 1 else ""


def upload(package: Path, address: str) -> None:
    """The proxy of the environment adds the login, so none is named here."""
    done = run(["curl", "--fail", "--silent", "--show-error", "--upload-file", str(package), address.rstrip("/") + "/" + package.name], None, UPLOAD_SECONDS)
    if done.returncode != 0:
        raise Silent(f"the package did not arrive: {done.stderr.strip()[:300]}")
