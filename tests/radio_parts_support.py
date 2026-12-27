from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-radio" / "scripts"
NUMBERED = re.compile(r"\((\d+)/(\d+)\) ")


def radio_module(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"radio_parts_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


untrusted = radio_module("untrusted")
acl = radio_module("acl")


def news(root: Path) -> list[dict]:
    """Returns:
        The rows the radio stored under root, oldest first.
    """
    path = root / "news.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def words(count: int, stem: str) -> str:
    """Returns:
        count distinct words, stem and a running number each, one space
        apart.
    """
    return " ".join(f"{stem}{number:04d}" for number in range(count))


def reassembled(texts: list[str]) -> list[str]:
    """Args:
        texts: the texts of the rows one message became, in stored order.

    Returns:
        Their words without the `(<k>/<n>) ` that opens each.

    Raises:
        AssertionError: fewer than two texts, a text not opened by its own
            k of n, or one the radio refuses.
    """
    if len(texts) < 2:
        raise AssertionError(f"one message in {len(texts)} rows, not in numbered parts: {texts!r}")
    found = []
    for number, text in enumerate(texts, 1):
        opened = NUMBERED.match(text)
        if opened is None or (int(opened[1]), int(opened[2])) != (number, len(texts)):
            raise AssertionError(f"row {number} of {len(texts)} does not open with ({number}/{len(texts)}): {text[:60]!r}")
        refused = untrusted.refused("part", text)
        if refused is not None:
            raise AssertionError(f"row {number}: {refused}")
        found += text[opened.end():].split()
    return found


def refusing(root: Path, name: str) -> str:
    """Args:
        root: the council root the radio stores in.
        name: the sender name the radio resolves for the sender under test.

    Returns:
        The stderr line of the radio's refusal of every row name now sends,
        since an external principal holds that name: the refusal and the
        principal's name.
    """
    root.mkdir(parents=True, exist_ok=True)
    (root / acl.FILE).write_text(json.dumps(acl.document({"held": {"name": name, "read": [], "post": []}})), encoding="utf-8")
    return f"radio: {acl.PRINCIPAL_NAME}: {name}"
