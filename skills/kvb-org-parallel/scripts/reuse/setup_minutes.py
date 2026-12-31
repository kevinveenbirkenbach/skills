#!/usr/bin/env python3
"""
Args:
    PACKAGES: the folder of packages, private/packages below the council root:
        one folder per week, in it one zip or folder <topic>-<time> per
        package.

Output:
    One line per week: how many agents handed in, the minutes their set-ups
    took together, and what they installed by hand. One agent counts once,
    with its newest package. Below it each package that says nothing of its
    set-up, or that nobody can read.

Exit codes:
    0 printed, 2 usage error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reuse import handedin

NOTHING = {"nothing", "none", "no", "-"}


def week_line(week: str, told: list[dict]) -> str:
    """Args:
        told: the packages of the week that name their minutes.
    """
    by_hand = "; ".join(f"{package['topic']}: {package['by_hand']}" for package in told if package["by_hand"].lower() not in NOTHING)
    return f"{week}: {len(told)} agents, {sum(package['minutes'] for package in told):g} minutes of set-up; by hand: {by_hand if by_hand else 'nothing'}"


def lines_of(held: list[dict], unread: dict[str, str]) -> list[str]:
    """Args:
        held, unread: what handedin.packages_in() gives.
    """
    told = [package for package in held if None not in (package["minutes"], package["by_hand"])]
    weeks = [week_line(week, [package for package in told if package["week"] == week]) for week in sorted({package["week"] for package in told})]
    unsaid = [f"unsaid: {package['name']} names no set-up minutes or not what was installed by hand" for package in held if package not in told]
    return [*weeks, *unsaid, *(f"unread: {name}: {reason}" for name, reason in unread.items())]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="setup_minutes.py", description="What the set-ups of the cloud agents cost, week by week (requirement 532).")
    parser.add_argument("packages", type=Path)
    args = parser.parse_args(argv)
    try:
        held, unread = handedin.packages_in(args.packages)
    except OSError as error:
        parser.error(f"{args.packages} is no folder of packages: {error}; give private/packages below the council root")
    lines = lines_of(held, unread)
    print("\n".join(lines) if lines else "no package lies there")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
