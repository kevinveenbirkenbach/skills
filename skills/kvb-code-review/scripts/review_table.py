#!/usr/bin/env python3
"""Name the review models somebody edited by hand before requirement 479."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import review_tiers


def rows(table: object) -> list[tuple[str, object]]:
    return list(table.items()) if isinstance(table, dict) else []


def edits(section: object) -> list[tuple[str, str, str, str]]:
    """Args:
        section: the review section of the Orchestrator's settings.json,
            whose "harnesses" table held the models before requirement 479.

    Returns:
        Per model the table names (harness, tier, part, model); [] for a
        section without a table.
    """
    return [
        (harness, tier, part, model)
        for harness, entry in rows(dict(rows(section)).get("harnesses"))
        for tier, lenses in rows(dict(rows(entry)).get("lenses"))
        for part, model in rows(lenses)
        if isinstance(model, str) and model
    ]


def notices(section: object) -> list[str]:
    """Args:
        section: as for edits().

    Returns:
        A sentence per model that differs from the one the routing matrix
        names for the same part, with the row of the matrix it belongs to; a
        single one for a harness the router knows no model of yet, as after
        an update until the new hub has started once.
    """
    found, lines = {}, []
    for harness, tier, part, model in edits(section):
        if harness not in found:
            try:
                found[harness] = review_tiers.models(harness)
            except ValueError as error:
                found[harness] = None
                lines.append(f"{harness}: not compared, {error}")
        table = found[harness]
        if table is None:
            continue
        row = table["parts"].get(part)
        named = review_tiers.model(table, part) if row else None
        if row is None:
            lines.append(f"{harness} {tier} {part}: {model}, a part the routing matrix has no row for")
        elif named != model:
            lines.append(f"{harness} {tier} {part}: {model}, row {row['class']} of the routing matrix names {'no model' if named is None else named}")
    return lines


def main() -> int:
    """Args:
        --settings FILE: the Orchestrator's settings.json; a missing one
            holds no edited model.

    Returns:
        0 with the notices on stdout, nothing without one; 2 when the
        settings or the matrix cannot be read.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, required=True)
    args = parser.parse_args()
    if not args.settings.exists():
        return 0
    try:
        saved = json.loads(args.settings.read_text(encoding="utf-8"))
        lines = notices(saved.get(review_tiers.SECTION) if isinstance(saved, dict) else None)
    except (OSError, ValueError) as error:
        print(f"review_table: {args.settings}: {error}; repair that file or the routing matrix, then run the install again", file=sys.stderr)
        return 2
    if lines:
        print("review models edited by hand no longer count, the routing matrix names them now (requirement 479); set the rows you want on the hub, Controls > Rules > Routing; nothing was changed:")
        print("\n".join(f"  {line}" for line in lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
