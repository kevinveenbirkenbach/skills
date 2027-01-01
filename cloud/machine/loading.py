"""What a cloud machine gets and how it is loaded; tools.json lists it."""

from __future__ import annotations

import contextlib
import fcntl
import functools
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLOUD = HERE.parent
NODE = CLOUD.parent / "tools"
LIMIT = 180
FULL = 3
SIGNALS = 128
SOURCES = {"PIP_INDEX_URL": "https://pypi.org/simple", "PIP_CONFIG_FILE": os.devnull, "npm_config_registry": "https://registry.npmjs.org/", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
NIX = "extra-experimental-features = nix-command flakes\nflake-registry =\nsubstituters = https://cache.nixos.org/\nbuilders =\nstore = auto\n"
NIX_PROGRAMS = "/nix/var/nix/profiles/default/bin"
QUIET = {"PIP_DISABLE_PIP_VERSION_CHECK": "1", "SEMGREP_ENABLE_VERSION_CHECK": "0", "npm_config_update_notifier": "false"}
KEPT = re.compile(
    r"HOME|USER|LOGNAME|LANG|LC_\w+|TZ|TMPDIR|DOCKER_(HOST|TLS_VERIFY|CERT_PATH)|(HTTPS?|ALL|NO)_PROXY|(NIX_)?SSL_CERT_(FILE|DIR)|(CURL|REQUESTS)_CA_BUNDLE|NODE_EXTRA_CA_CERTS|GIT_(PROXY_)?SSL_CA(INFO|PATH)"
    r"|PIP_(CERT|PROXY|RETRIES|DEFAULT_TIMEOUT)|NPM_CONFIG_(PROXY|HTTPS_PROXY|NOPROXY|CAFILE|FETCH_RETRIES)",
    re.IGNORECASE,
)


class Refused(Exception):
    pass


@functools.cache
def listed() -> dict:
    return json.loads((CLOUD / "tools.json").read_text(encoding="utf-8"))


def share() -> Path:
    """Returns:
        The folder of this setup, made when it is missing. Every program
        starts here: started in a repository, Python and markdownlint-cli2
        would run files of that repository.
    """
    place = Path.home() / ".local" / "share" / "cloud-agent"
    place.mkdir(parents=True, exist_ok=True)
    return place


def programs() -> Path:
    return Path.home() / ".local" / "bin"


def surroundings() -> dict[str, str]:
    """Returns:
        The environment every program here runs with: the way out of the
        machine and nothing else of the session. Packages come from the public sources, whatever a
        variable or a file of pip, npm, git or nix names.
    """
    kept = {name: value for name, value in os.environ.items() if KEPT.fullmatch(name)}
    return {**kept, **SOURCES, **QUIET, "NIX_CONFIG": NIX, "PATH": os.pathsep.join((str(programs()), os.environ["PATH"], NIX_PROGRAMS))}


def members(group: str) -> list[str]:
    return [name for name, entry in listed()["programs"].items() if entry["group"] == group]


def loadable() -> list[str]:
    return [name for name, group in listed()["groups"].items() if "why" not in group]


def core_part(group: str) -> str | None:
    """Returns:
        The part of core this group loads, None for every other group.
    """
    return listed()["groups"].get(group, {}).get("core")


def begun(group: str) -> Path:
    """Returns:
        The file that lies there while this group is loaded. One that is left
        tells of a load that was cut off or failed: what is there may answer
        and still not be whole, so the group counts again once it came anew.
    """
    return share() / f"begun-{group}"


def linked_release() -> str:
    """Returns:
        The release of Quality nix loaded last, the newest of the list while
        there is none.
    """
    known, name = listed()["quality"], (share() / "nix" / "result").resolve().name.rpartition("-")[2]
    return name if name in known["releases"] else known["newest"]


def own_quality() -> bool:
    """Returns:
        Whether the link `quality` leads to what nix loaded last, not to
        something else in the profile.
    """
    return (programs() / "quality").resolve() == (share() / "nix" / "result" / "bin" / "quality").resolve()


def flake(version: str) -> str:
    """Returns:
        The address of this release of Quality, which its commit fixes; the
        flake.lock in it fixes every scanner.

    Raises:
        Refused: tools.json does not know the release.
    """
    known = listed()["quality"]
    if version not in known["releases"]:
        raise Refused(f"quality {version} is not in tools.json, so nothing was changed; name one of {', '.join(known['releases'])}")
    return known["flake"].format(version=version, commit=known["releases"][version])


def quality(version: str) -> str:
    """Returns:
        The command that loads this release with nix and puts it where the
        skill kvb-code-clean looks for it; the link of the same name leads
        there, so what the marker asks is what that skill runs. The scanners
        beside it are those of the newest release and stay the same when it
        changes. Nothing old goes before all the new is there.
    """
    wanted, newest = flake(version), flake(listed()["quality"]["newest"])
    packages = shlex.join([wanted, f"{newest}#tools", *(f"nixpkgs#{name}" for name in listed()["groups"]["quality"]["packages"])])
    build = f"nix build --inputs-from {shlex.quote(newest)} {packages}"
    results = shlex.quote(str(share() / "nix"))
    links = " ".join(f"{results}/*/bin/{shlex.quote(name)}" for name in members("quality") if name != "quality")
    return (
        f"{build} --no-link && rm -rf {results} && mkdir -p {results} ~/.local/bin && {build} --out-link {results}/result"
        f" && ln -sf ~/.nix-profile/bin/quality {links} ~/.local/bin/ && nix profile remove quality && nix profile add {shlex.quote(wanted)}"
    )


def command(group: str, version: str) -> str:
    """Args:
        version: the release of Quality, for the group of that name.

    Returns:
        The command that loads the group, all of it anew when its last load
        did not come through. For the medusa and the lint group it is the one the skill
        that needs them prints.
    """
    if group == "quality":
        return quality(version)
    part, broken = core_part(group), begun(group).exists()
    if part:
        return shlex.join([sys.executable, "-I", str(HERE / "core.py"), "anew" if broken else "load", part])
    if group == "node":
        links = " ".join(shlex.quote(str(NODE / "node_modules" / ".bin" / name)) for name in members(group))
        return f"npm ci --include=dev --ignore-scripts --no-audit --no-fund --prefix {shlex.quote(str(NODE))} && mkdir -p ~/.local/bin && ln -sf {links} ~/.local/bin/"
    skills = Path.home() / ".claude" / "skills"
    sys.path[:0] = [str(skills / "kvb-code-clean" / "scripts"), str(skills / "kvb-check-security" / "scripts" / "cloud")]
    import clean_cloud
    import scan
    line = scan.INSTALL if group == "medusa" else clean_cloud.HASHED
    return f"export PIP_IGNORE_INSTALLED=1 && {line}" if broken else line


def ended(words: list[str], seconds: float, **more: object) -> tuple[int | None, bytes]:
    """Returns:
        (exit code, what it printed into the pipes) of the program. The code
        is None when its time was over; then everything it started is ended
        too.
    """
    with subprocess.Popen(words, cwd=share(), stdin=subprocess.DEVNULL, env=surroundings(), start_new_session=True, **more) as process:
        try:
            printed = process.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            return None, b""
    return process.returncode, b"".join(filter(None, printed))


def ran(line: str, seconds: float, *held: int) -> int | None:
    """Args:
        held: the numbers of open files the command keeps open.

    Returns:
        Its exit code, None when its time was over.
    """
    return ended(["bash", "-c", line], seconds, stdout=sys.stderr, pass_fds=held)[0]


@contextlib.contextmanager
def alone() -> Iterator[int]:
    """Yields:
        The number of an open file that is locked. What a load starts keeps
        it open, so the lock holds as long as any of it runs, also when the
        load itself was killed.

    Raises:
        Refused: another load holds it.
    """
    with (share() / "load.lock").open("w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Refused("another load runs on this machine, so nothing was changed; wait for its end and call this again") from error
        yield lock.fileno()


def why(code: int | None, seconds: float) -> str:
    """Args:
        code: what ran() gave.

    Returns:
        The reason a group did not come.
    """
    if code is None:
        return f"it was ended after {seconds} seconds"
    return "too little of the disk would stay free" if code == FULL else f"its installation ended with {code}"


def part_of_the_rest(waiting: list[str]) -> float:
    """Returns:
        How much of the time that is left the first of these groups may take:
        an equal part among those that are not of core, which leave nothing
        for it; among its own parts as much as each of them needs.
    """
    needs = listed()["core"]["seconds"]
    wanted = [needs[part] if part else 0 for part in map(core_part, waiting)]
    return wanted[0] / sum(wanted) if wanted[0] else 1 / wanted.count(0)


def whole_again(group: str, code: int | None, broken: bool) -> bool:
    """Args:
        code: what ran() gave.
        broken: whether the load before this one did not come through.

    Returns:
        Whether nothing of the group can be half there: the load came
        through, the disk was too full to begin, or nix refused, which puts
        nothing in its place before all of it is there. The others write step
        by step, so one that fails or is killed can leave half of it.
    """
    refused = group == "quality" and code is not None and 0 < code <= SIGNALS
    return code == 0 or (code == FULL or refused) and not broken


def load(groups: list[str], version: str) -> tuple[dict[str, str], dict[str, float]]:
    """Args:
        version: the release of Quality.

    Returns:
        Per group that did not come the reason, and per group its seconds.
        Each one may take an equal part of the time that is left, so one that
        hangs leaves the others theirs. The parts of core come last and get
        what the others leave.

    Raises:
        Refused: another load runs.
    """
    until, failed, steps = time.monotonic() + LIMIT, {}, {}
    with alone() as lock:
        for place, group in enumerate(groups):
            started = time.monotonic()
            line, broken = command(group, version), begun(group).exists()
            begun(group).touch()
            code = ran(line, (until - started) * part_of_the_rest(groups[place:]), lock)
            if whole_again(group, code, broken):
                begun(group).unlink()
            steps[group] = round(time.monotonic() - started, 1)
            if code != 0:
                failed[group] = why(code, steps[group])
    return failed, steps
