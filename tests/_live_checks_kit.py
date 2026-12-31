from __future__ import annotations

import json
import re
import urllib.parse

SHA = "a" * 40
PULL = re.compile(r"repos/([^/]+/[^/]+)/pulls/([0-9]+)")


class Github:
    """A stand-in for the gh of the operator.

    Args:
        green, running, red: the checks its pull requests have now, beside
            those of skipped, the conclusions of what did not run. A call
            (argv, stdin) gives (code, stdout, stderr) as gh_runner() of
            github_actions.py does.
    """

    def __init__(self, green: int, running: int, red: int) -> None:
        self.counts = (green, running, red)
        self.skipped: tuple[str, ...] = ()
        self.failure = ""
        self.asked: list[str] = []

    def __call__(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        if argv[:1] != ["api"] or len(argv) != 2 or stdin is not None:
            return 2, "", f"no read: {argv}"
        path = urllib.parse.urlsplit(argv[1]).path
        if self.failure:
            return 1, "", self.failure
        if (named := PULL.fullmatch(path)) is not None:
            self.asked.append(f"{named[1]}#{named[2]}")
            return 0, json.dumps({"head": {"sha": SHA}}), ""
        green, running, red = self.counts
        runs = [{"status": "completed", "conclusion": "success"}] * green + [{"status": "in_progress", "conclusion": None}] * running + [{"status": "completed", "conclusion": "failure"}] * red
        runs += [{"status": "completed", "conclusion": word} for word in self.skipped]
        rows = {"check_runs": runs, "total_count": len(runs)} if path.endswith("/check-runs") else {"statuses": [], "total_count": 0}
        return 0, json.dumps(rows), ""
