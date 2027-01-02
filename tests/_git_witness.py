"""A repository whose own settings name a program for everything git can start one for."""

from __future__ import annotations

import subprocess
from pathlib import Path

from stubs import stub

ATTRIBUTES = "* diff=probe\n"


def program(folder: Path) -> Path:
    """Returns:
        A program that notes its start in folder / "started".
    """
    return stub("git/probe.sh", folder / "probe.sh")


def witness(repo: Path, folder: Path) -> Path:
    """Returns:
        The file a program named by the repository's settings leaves behind
        once git starts it.
    """
    seen, probe = folder / "started", program(folder)
    settings = {
        "core.fsmonitor": probe, "gpg.program": probe, "log.showSignature": "true",
        "diff.external": probe, "diff.probe.textconv": probe, "diff.probe.command": probe,
    }
    for name, value in settings.items():
        subprocess.run(["git", "config", "--local", name, str(value)], cwd=repo, capture_output=True, check=True)
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "attributes").write_text(ATTRIBUTES, encoding="utf-8")
    return seen


def nested(tree: Path, folder: Path) -> Path:
    """Returns:
        The file a program leaves behind once git looks into the repository
        this makes in tree / "inner".
    """
    seen, probe, inner = folder / "started", program(folder), tree / "inner"
    inner.mkdir()
    (inner / "a.txt").write_text("a\n", encoding="utf-8")
    steps = (
        (inner, "init", "--quiet"), (inner, "add", "a.txt"), (inner, "commit", "--quiet", "-m", "inner"),
        (inner, "config", "filter.probe.clean", str(probe)),
    )
    for place, *step in steps:
        subprocess.run(["git", *step], cwd=place, capture_output=True, check=True)
    (inner / ".git" / "info").mkdir(exist_ok=True)
    (inner / ".git" / "info" / "attributes").write_text("* filter=probe\n", encoding="utf-8")
    (inner / "a.txt").write_text("b\n", encoding="utf-8")
    return seen


def signed(repo: Path, env: dict[str, str]) -> None:
    """Args:
        env: names the author, the committer and PATH.
    """
    head = subprocess.run(["git", "cat-file", "commit", "HEAD"], cwd=repo, env=env, capture_output=True, text=True, check=True).stdout
    fields, text = head.split("\n\n", 1)
    raw = f"{fields}\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n probe\n -----END PGP SIGNATURE-----\n\n{text}"
    made = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--stdin"], cwd=repo, env=env, input=raw, capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["git", "update-ref", "HEAD", made], cwd=repo, env=env, capture_output=True, check=True)
