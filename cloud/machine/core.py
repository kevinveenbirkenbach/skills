"""Load or ask one part of what a checkout of infinito-nexus/core needs.

Args:
    word: load, anew or ask. Load asks first and loads nothing that is there;
        anew asks nothing, for a load that did not come through can leave a
        part that looks whole; ask loads nothing at all.
    part: python, collections or images.

    Every version is read from core's own files at the commit tools.json
    names; none of them stands here.

Exit codes:
    0 the part is there, 1 it is not, 3 it was not loaded because too little
    of the disk would stay free.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from loading import FULL, HERE, listed, share

EXTRAS = ("deploy", "dev")
STARTS = 20
GIGABYTE = 10**9
AGAIN = "then run cloud-ready load core-{}"


class Missing(Exception):
    pass


def run(words: list[str | Path], **more: object) -> None:
    subprocess.run(words, stdin=subprocess.DEVNULL, stdout=sys.stderr, check=True, **more)


def right(words: list[str | Path]) -> bool:
    return subprocess.run(words, stdin=subprocess.DEVNULL, capture_output=True, check=False).returncode == 0


def files() -> Path:
    """Returns:
        The folder that holds the listed files of core at the named commit.

    Raises:
        Missing: they are not there.
    """
    place = share() / "core"
    if (place / ".git").is_dir():
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=place, capture_output=True, text=True, check=False).stdout.strip()
        if head == listed()["core"]["commit"]:
            return place
    raise Missing("the files of core are not there")


def fetched() -> Path:
    """Returns:
        The same folder, filled from GitHub when it holds another commit.
        Only the listed files come, not the whole of core.
    """
    with contextlib.suppress(Missing):
        return files()
    place, core = share() / "core", listed()["core"]
    shutil.rmtree(place, ignore_errors=True)
    place.mkdir()
    for words in (
        ["init", "--quiet"],
        ["remote", "add", "origin", core["repository"]],
        ["sparse-checkout", "set", "--no-cone", *core["files"]],
        ["fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", core["commit"]],
        ["checkout", "--quiet", "FETCH_HEAD"],
    ):
        run(["git", *words], cwd=place)
    return files()


def read(name: str) -> str:
    return (files() / name).read_text(encoding="utf-8")


def named(name: str, pattern: str) -> str:
    """Returns:
        What the pattern finds in this file of core.

    Raises:
        Missing: core does not name it there any more.
    """
    found = re.search(pattern, read(name), re.MULTILINE)
    if found is None:
        raise Missing(f"{name} of core holds no line like {pattern}")
    return found.group(1)


def setting(name: str) -> str:
    return named("default.env", rf"^{name}=(\S+)$")


def venv() -> Path:
    return Path(setting("INFINITO_VENV_DIR"))


def packages() -> list[str]:
    """Returns:
        What `make install-python-dev` of core installs beside core itself.
    """
    project = tomllib.loads(read("pyproject.toml"))["project"]
    return [*project["dependencies"], *(name for extra in EXTRAS for name in project["optional-dependencies"][extra])]


def owned() -> bool:
    """Returns:
        Whether `make install` of a checkout filled the environment: only
        that installs core itself there. Its versions are those of the
        checkout, so nothing here changes or deletes them.
    """
    python, name = venv() / "bin" / "python", tomllib.loads(read("pyproject.toml"))["project"]["name"]
    return python.is_file() and right([python, "-I", "-m", "pip", "show", "--quiet", name])


def has_python() -> bool:
    """Returns:
        Whether each package is there in a version core accepts. One that is
        named by its address counts only when it came from there.
    """
    pip = [venv() / "bin" / "python", "-I", "-m", "pip"]
    if not pip[0].is_file():
        return False
    if owned():
        return True
    frozen = subprocess.run([*pip, "freeze"], capture_output=True, text=True, check=False).stdout.splitlines()
    addressed = [name for name in packages() if " @ " in name]
    if any(not any(line.startswith(name) for line in frozen) for name in addressed):
        return False
    return right([*pip, "install", "--no-index", "--dry-run", *(name for name in packages() if name not in addressed)])


def load_python() -> None:
    run(["bash", files() / "scripts" / "install" / "venv.sh"], env={**os.environ, "VENV": str(venv())})
    pip = [venv() / "bin" / "python", "-I", "-m", "pip", "install"]
    run([*pip, "--upgrade", "pip", "setuptools", "wheel"])
    run([*pip, *packages()])


def collections() -> Path:
    return Path.home() / ".ansible" / "collections"


def every_collection() -> bool:
    """Returns:
        Whether each collection core names lies there, in whatever version.
    """
    names = re.findall(r"^\s*-\s+name:\s*(\w+)\.(\w+)", read("requirements/requirements.galaxy.yml"), re.MULTILINE)
    return bool(names) and all((collections() / "ansible_collections" / space / name / "MANIFEST.json").is_file() for space, name in names)


def has_collections() -> bool:
    core = files()
    if owned() and every_collection():
        return True
    return right([sys.executable, "-I", core / "utils" / "install" / "collections.py", core / "requirements" / "requirements.galaxy.yml", collections()])


def load_collections() -> None:
    """Returns:
        Nothing; the collections come from the Git addresses core names.
        ansible.cfg points Galaxy to a closed port of this machine, so nothing
        can come from there; loading.py hands no other setting on.
    """
    wanted = files() / "requirements" / "requirements.git.yml"
    run([venv() / "bin" / "ansible-galaxy", "collection", "install", "--force", "--no-deps", "-r", wanted, "-p", collections()], env={**os.environ, "ANSIBLE_CONFIG": str(HERE / "ansible.cfg")})


def images() -> list[str]:
    """Returns:
        The image the containers of the tests are built on and those of the
        services tools.json names out of core's compose file.
    """
    sys.path.insert(0, str(files()))
    from utils.yaml_bootstrap import load_block
    known = load_block(read("meta/distros.yml"))
    slug = known["distros"][setting("INFINITO_DISTRO")]["slug"]
    base = known["images"]["base"].format(slug=slug, owner=setting("INFINITO_PARENT_IMAGE_OWNER"), tag=setting("INFINITO_PARENT_IMAGE_TAG"))
    return [base, *(named("compose.yml", rf"^  {service}:\n    image: (\S+)$") for service in listed()["core"]["services"])]


@contextlib.contextmanager
def served() -> Iterator[None]:
    """Yields:
        Nothing, while a Docker service answers: the running one, else one
        for the time of the call.
    """
    asked = ["docker", "info"]
    if right(asked):
        yield
        return
    until = time.monotonic() + STARTS
    with (share() / "dockerd.log").open("w", encoding="utf-8") as log, subprocess.Popen(["dockerd"], stdin=subprocess.DEVNULL, stdout=log, stderr=log) as service:
        try:
            while not right(asked):
                if service.poll() is not None or time.monotonic() > until:
                    raise Missing("no Docker service answers")
                time.sleep(0.2)
            yield
        finally:
            service.terminate()


def has_images() -> bool:
    with served():
        return right(["docker", "image", "inspect", *images()])


def load_images() -> None:
    with served():
        for image in images():
            run(["docker", "pull", "--quiet", image])


PARTS = {"python": (has_python, load_python), "collections": (has_collections, load_collections), "images": (has_images, load_images)}


def loaded(part: str, anew: bool) -> int:
    has, load = PARTS[part]
    fetched()
    if (not anew or part == "python" and owned()) and has():
        return 0
    left = shutil.disk_usage(Path.home()).free / GIGABYTE - listed()["core"]["gigabytes"][part]
    if left < listed()["core"]["stay_free"]:
        print(f"core: {part} would leave {left:.0f} GB of the disk free, delete what nobody needs, {AGAIN.format(part)}", file=sys.stderr)
        return FULL
    if anew and part == "python":
        shutil.rmtree(venv(), ignore_errors=True)
    load()
    return 0 if has() else 1


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("word", choices=("load", "anew", "ask"))
    parser.add_argument("part", choices=PARTS)
    args = parser.parse_args(argv)
    try:
        return int(not PARTS[args.part][0]()) if args.word == "ask" else loaded(args.part, args.word == "anew")
    except (Missing, OSError) as error:
        print(f"core: {error}; check the entry core of cloud/tools.json, {AGAIN.format(args.part)}", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        print(f"core: {Path(error.cmd[0]).name} ended with {error.returncode}, see its lines above; repair that, {AGAIN.format(args.part)}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
