"""Browser probes kept in files of their own, one function each."""

from __future__ import annotations

import json
from pathlib import Path

import hub_e2e_kit as base
import test_match_release_card_e2e as deck
import test_match_review_e2e as matched

PROBES = Path(__file__).resolve().parent / "probes"
TEMPLATES = PROBES.parents[2] / "orchestrator" / "templates"
KIT = ("all", "card", "inboxShown", "key", "pick", "releasing", "screenShown", "sleep", "text", "until")


def source(name: str) -> str:
    """Args:
        name: the probe file's name below probes/, without its suffix.

    Returns:
        Its function as an expression.
    """
    return (PROBES / f"{name}.js").read_text(encoding="utf-8").strip().removesuffix(";")


def with_page_files(name: str, files: tuple[str, ...], *functions: str) -> str:
    """Args:
        name: as source() takes it.
        files: page files below the templates, in their order.
        functions: what the probe takes of them.

    Returns:
        The page expression that runs the probe with these functions, which
        the page itself keeps to itself.
    """
    parts = "\n".join((TEMPLATES / file).read_text(encoding="utf-8") for file in files)
    return f"(async () => {{{parts}\n  return ({source(name)})({{{', '.join(functions)}}});\n}})()"


def filed(name: str, **args: object) -> str:
    """Args:
        name: as source() takes it.
        args: what the probe reads from its first argument.

    Returns:
        The page expression that runs it with the KIT helpers of
        hub_e2e_kit, the review spec and the release card spec.
    """
    return f"(async () => {{{base.HELPERS}{matched.CARD}{deck.STEPS}\n  return ({source(name)})({json.dumps(args)}, {{{', '.join(KIT)}}});\n}})()"
