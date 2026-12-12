#!/usr/bin/env python3
"""
Args:
    resolve PURPOSE --harness HARNESS [--json]: prints model, effort and
        tier tab-separated.
    render codex|litellm: prints the Codex profiles (TOML) or the LiteLLM
        model_list (JSON, valid YAML).
    --file FILE: the models file, default models.json in the council
        directory, which the hub writes from Controls -> Models at its start
        and on every save (requirement 213).

Exit codes:
    2 no file, unknown purpose or harness, or no model set for the
        purpose's tier.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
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


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LookupError(f"{path}: {error}; the hub writes it at its start") from error


def resolve(table: dict, purpose: str, harness: str) -> dict:
    """Returns:
        {tier, model, effort} of purpose on harness.

    Raises:
        LookupError: unknown purpose or harness, or an empty model.
    """
    if purpose not in table:
        raise LookupError(f"unknown purpose {purpose!r}; known: {', '.join(table)}")
    harnesses = table[purpose]
    if harness not in harnesses:
        raise LookupError(f"unknown harness {harness!r}; known: {', '.join(harnesses)}")
    entry = harnesses[harness]
    if not entry["model"]:
        raise LookupError(f"no {harness} model set for tier {entry['tier']} ({purpose}); set it under Controls -> Models")
    return entry


def tier_models(table: dict, harness: str) -> dict[str, str]:
    """Args:
        table: the resolved table of models.json.
        harness: the harness whose models count.

    Returns:
        Hub tier to the model harness runs it on, for every tier a purpose
        sets a model for.
    """
    return {entry[harness]["tier"]: entry[harness]["model"] for entry in table.values() if entry.get(harness, {}).get("model")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="models.py", description="models.py resolve PURPOSE --harness HARNESS [--json] [--file FILE]")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--file", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    resolving = commands.add_parser("resolve", parents=[common])
    resolving.add_argument("purpose")
    resolving.add_argument("--harness", required=True)
    resolving.add_argument("--json", action="store_true")
    rendering = commands.add_parser("render", parents=[common])
    rendering.add_argument("target", choices=("codex", "litellm"))
    args = parser.parse_args(argv)
    try:
        data = load(args.file or council_models())
        if args.command == "render":
            print(data["codex"] if args.target == "codex" else json.dumps({"model_list": data["litellm"]}, indent=1))
            return 0
        entry = resolve(data["resolved"], args.purpose, args.harness)
    except LookupError as error:
        print(f"models: {error}", file=sys.stderr)
        return REFUSED
    print(json.dumps(entry, sort_keys=True) if args.json else f"{entry['model']}\t{entry['effort']}\t{entry['tier']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
