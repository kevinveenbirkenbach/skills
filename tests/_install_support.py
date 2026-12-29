from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from hub_support import runner

drain = runner.drain


def code_graph(home: Path, stubs: Path, binary: bool, config: bool) -> None:
    if binary:
        (home / ".local" / "bin").mkdir(parents=True)
        shutil.copy(stubs / "codebase-memory-mcp", home / ".local" / "bin" / "codebase-memory-mcp")
    if config:
        (home / ".config" / "kvb-code-graph").mkdir(parents=True)
        (home / ".config" / "kvb-code-graph" / "config.json").write_text(
            '{"queue_file_threshold": 2000, "queue_task": "work/code-graph-index"}\n', encoding="utf-8"
        )


def living_rows(hub_state: Path, approvals: Path, rows: dict[str, dict | None]) -> None:
    for job_id, stamp in rows.items():
        (hub_state / drain.MARKERS).mkdir(parents=True, exist_ok=True)
        (hub_state / drain.MARKERS / f"{job_id}.json").write_text(json.dumps({"pid": os.getpid(), "job": job_id, "task": "operator/push", "started": 0}), encoding="utf-8")
        if stamp is not None:
            approvals.mkdir(parents=True, mode=0o700, exist_ok=True)
            drain.stamp_of(approvals, job_id).parent.mkdir(mode=0o700, exist_ok=True)
            drain.stamp_of(approvals, job_id).write_text(json.dumps(stamp), encoding="utf-8")
