#!/usr/bin/env python3
"""
Args:
    --runs N: how often COMMAND runs, one after the other.
    --log FILE: outside the repository; receives the output of every run.
    COMMAND: stands after `--`; what needs a shell is `bash -c '<command>'`.

Returns:
    `fastest <s> median <s> slowest <s>`, in seconds of wall clock.

Exit codes:
    1 a run failed or could not start: there is no number, the reason stands
        in FILE or on stderr.
"""

from __future__ import annotations

import argparse
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import BinaryIO


def seconds(command: list[str], out: BinaryIO) -> float:
    start = time.perf_counter()
    subprocess.run(command, stdout=out, stderr=subprocess.STDOUT, check=True)
    return time.perf_counter() - start


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure a command several times and show its spread.")
    parser.add_argument("--runs", type=int, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("command", nargs="+", metavar="COMMAND")
    args = parser.parse_args()
    try:
        with args.log.open("wb") as out:
            found = [seconds(args.command, out) for _ in range(args.runs)]
    except subprocess.CalledProcessError as failed:
        print(f"no number: a run ended with {failed.returncode}, read {args.log}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"no number: {error}", file=sys.stderr)
        return 1
    print(f"fastest {min(found):.3f} median {statistics.median(found):.3f} slowest {max(found):.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
