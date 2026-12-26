from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
from collections.abc import Callable

from signing import scratch_root

KIND = "assistant"
LIMIT = 60.0
PROMPT_LIMIT = 16384
OUTPUT_LIMIT = 16384
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,79}")
ARGV: dict[str, tuple[str, Callable[[str], list[str]]]] = {
    "claude-code": ("claude", lambda model: ["claude", "-p", "--model", model, "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "project", "--output-format", "json"]),
}


def installed(path: str | None = None) -> list[str]:
    """Args:
        path: the PATH to search, None for the runner's own.

    Returns:
        The harness names of ARGV whose program is on that PATH, sorted.
    """
    return sorted(name for name, (program, _) in ARGV.items() if shutil.which(program, path=path))


def refusal(job: dict) -> str | None:
    """Returns:
        Why the job must not run: a harness outside ARGV or not installed, a
        model name that is no plain name, a prompt that is no text or over
        PROMPT_LIMIT; None when it may.
    """
    harness, model, prompt = job.get("harness"), job.get("model"), job.get("prompt")
    if harness not in ARGV:
        return f"refused: the assistant runs only {', '.join(ARGV)}"
    if harness not in installed():
        return f"refused: {ARGV[harness][0]} is not installed on the runner host"
    if not isinstance(model, str) or not MODEL.fullmatch(model):
        return "refused: the model must be a plain model name"
    if not isinstance(prompt, str) or not prompt or len(prompt) > PROMPT_LIMIT:
        return f"refused: the prompt must be text of at most {PROMPT_LIMIT} characters"
    return None


def run(job: dict, report: Callable[[dict], None], limit: float = LIMIT) -> int:
    """Args:
        job: a job refusal() let pass, with harness, model and prompt.
        report: called once with {"output", "code", "refused"}.
        limit: seconds until the harness's process group is killed.

    Returns:
        The exit code, -9 after the kill, 127 when it did not start.
    """
    argv = ARGV[job["harness"]][1](job["model"])
    with contextlib.ExitStack() as cleanup:
        try:
            empty = cleanup.enter_context(tempfile.TemporaryDirectory(prefix="kvb-assistant-", dir=scratch_root()))
            process = subprocess.Popen(argv, cwd=empty, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace", start_new_session=True)
        except OSError as error:
            report({"output": f"could not start: {error}", "code": 127, "refused": False})
            return 127
        try:
            output, _ = process.communicate(job["prompt"], timeout=limit)
            code = process.returncode
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            output, code = f"timed out: killed after {limit:g} s", -9
    report({"output": output[-OUTPUT_LIMIT:], "code": code, "refused": False})
    return code
