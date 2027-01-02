"""The text and the file of one new order of the norm for cloud packages.

Args:
    args: what `package_norm.py order` was called with: task, topic, orders,
        rules, goes_on and at.
    order: the checked fields of the order.
    fields: per field of a package.json whether a value fits it.

Returns:
    written: the paths it wrote, <topic>.json with the order and its number
        and <topic>.txt with the text of the task, the reuse block of rules,
        how to hand in and the order below it.

Raises:
    ValueError: --goes-on stands without --at, rules hold no reuse block,
        the text is too long or one of the two files exists.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
from pathlib import Path

import package_duty
import savedstate
from cloudnames import BRIEF_BYTES
from reuse import reuseblock


def private(path: Path, text: str) -> None:
    with open(path, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as file:
        file.write(text)


def begun(args: argparse.Namespace, order: dict[str, str], fields: savedstate.Fields) -> tuple[dict[str, object], str]:
    """Args:
        fields: per field of a package.json whether a value fits it.

    Returns:
        What the order says beside its fields, and the lines of its text
        about the saved state it goes on from; nothing without --goes-on.
    """
    if (args.goes_on is None) != (args.at is None):
        raise ValueError("--goes-on and --at belong together")
    if args.goes_on is None:
        return {}, ""
    state = savedstate.goes_on(args.goes_on, order, fields)
    return state, savedstate.told(state, args.at)


def written(args: argparse.Namespace, order: dict[str, str], fields: savedstate.Fields) -> list[Path]:
    state, before = begun(args, order, fields)
    task, line = args.task.read_text(encoding="utf-8").rstrip(), json.dumps({**order, **state, "number": secrets.token_hex(16)})
    text = f"{reuseblock.with_block(task, reuseblock.points_of(args.rules))}\n{before}{package_duty.START.format(skills=order['skills'])}{package_duty.ordered_tests(task)}{line}\n"
    if len(text.encode()) > BRIEF_BYTES:
        raise ValueError(f"the task with its start text holds {len(text.encode())} bytes, over {BRIEF_BYTES}")
    files = {args.orders / f"{args.topic}.json": f"{line}\n", args.orders / f"{args.topic}.txt": text}
    there = [str(path) for path in files if path.exists()]
    if there:
        raise ValueError(f"an order is written once, and there is {', '.join(there)}")
    for path, content in files.items():
        private(path, content)
    return list(files)
