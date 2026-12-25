#!/usr/bin/env python3
"""
Args:
    resolve PURPOSE --harness HARNESS [--red] [--json]: prints model,
        effort and tier tab-separated, what route.py resolve spawns; --red
        the one escalation of a checked class whose check came back red.
        Model inherit means the harness adapter maps the tier to inherit, a
        spawn without model flag (330).
    render codex|litellm: prints the Codex profiles (TOML) or the LiteLLM
        model_list (JSON, valid YAML).
    --file FILE: the models file, default models.json in the council
        directory, which the hub writes at its start and on every save: one
        purpose per work class of Rules › Routing, review-lens as
        review-small and review-full, its model from the tier table of
        Controls -> Models, which it carries as tiers for route.py
        (requirements 213, 330, 350).

Exit codes:
    2 no file, unknown purpose or harness, no model set for the purpose's
        tier, or a cloud session (CLAUDE_CODE_REMOTE=true) without --file: it
        has no hub, route.py of kvb-org-route names its models.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

MODELS = "models.json"
COUNCILROOT = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "councilroot.py"
REFUSED = 2


def council_models() -> Path:
    spec = importlib.util.spec_from_file_location("kvb_models_councilroot", COUNCILROOT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return Path(module.root()) / MODELS


def hub_models() -> Path:
    """Returns:
        council_models(), the file the hub writes.

    Raises:
        LookupError: a cloud session, which has no hub.
    """
    if os.environ.get("CLAUDE_CODE_REMOTE") == "true":
        raise LookupError("a cloud session has no hub; ask kvb-org-route: route.py resolve <class> --harness claude-code")
    return council_models()


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LookupError(f"{path}: {error}; the hub writes it at its start") from error


def resolve(table: dict, purpose: str, harness: str, red: bool) -> dict:
    """Args:
        table: the resolved table of models.json.
        purpose: the purpose.
        harness: the harness.
        red: take the one escalation a checked class makes once its check
            comes back red, its entry's red; the entry itself without one.

    Returns:
        {tier, model, effort} of purpose on harness.

    Raises:
        LookupError: unknown purpose or harness, or an empty model.
    """
    if purpose not in table:
        raise LookupError(f"unknown purpose {purpose!r}; known: {', '.join(table)}")
    harnesses = table[purpose]
    if harness not in harnesses:
        raise LookupError(f"unknown harness {harness!r}; known: {', '.join(harnesses)}")
    entry = harnesses[harness]["red"] if red and "red" in harnesses[harness] else harnesses[harness]
    if not entry["model"]:
        raise LookupError(f"no {harness} model set for tier {entry['tier']} ({purpose}); set it under Controls -> Models")
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="models.py", description="models.py resolve PURPOSE --harness HARNESS [--red] [--json] [--file FILE]")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--file", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    resolving = commands.add_parser("resolve", parents=[common])
    resolving.add_argument("purpose")
    resolving.add_argument("--harness", required=True)
    resolving.add_argument("--red", action="store_true")
    resolving.add_argument("--json", action="store_true")
    rendering = commands.add_parser("render", parents=[common])
    rendering.add_argument("target", choices=("codex", "litellm"))
    args = parser.parse_args(argv)
    try:
        data = load(args.file or hub_models())
        if args.command == "render":
            print(data["codex"] if args.target == "codex" else json.dumps({"model_list": data["litellm"]}, indent=1))
            return 0
        entry = resolve(data["resolved"], args.purpose, args.harness, args.red)
    except LookupError as error:
        print(f"models: {error}", file=sys.stderr)
        return REFUSED
    print(json.dumps(entry, sort_keys=True) if args.json else f"{entry['model']}\t{entry['effort']}\t{entry['tier']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
