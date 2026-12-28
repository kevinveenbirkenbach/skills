from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from hub_support import files_read
from kvb_orchestrator import register


def planned(item: dict, default: str) -> dict:
    """Args:
        item: a branch of a tree file.
        default: the ref of the default branch of its repository.

    Returns:
        The item `pkgmgr branch cleanup --local --json` plans for it as gc.py
        _local_actions does: a merged-clean local branch without worktree
        merged by ancestry gets exactly local-branch, any other merged-clean
        one the skip pkgmgr gives a tip that is no ancestor of the default
        branch.
    """
    candidate = item["state"] == "merged-clean" and bool(item["local_sha"]) and not item["worktree"]
    ancestry = candidate and item["merged_by"] == "ancestor"
    return {
        "branch": item["branch"], "worktree": item["worktree"], "head": item["head"], "local_sha": item["local_sha"], "remotes": item["remotes"], "upstream": item["upstream"], "state": item["state"],
        "merged_by": item["merged_by"], "merged_into": default if item["state"] == "merged-clean" else None,
        "skip": f"merged by {item['merged_by']}, tip is no ancestor of {default}" if candidate and not ancestry else None,
        "actions": ["local-branch"] if ancestry else [], "result": None,
    }


class HubFiles:
    def write_council(self, files: dict[str, object]) -> None:
        for name, content in files.items():
            path = self.council / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        if register.REGISTER in files:
            files_read(self)

    def write_tree(self) -> Path:
        return self.write_fixture("branch-tree.json")

    def write_fixture(self, fixture: str) -> Path:
        """Args:
            fixture: the tree file under tests/ to write, @ROOT@ replaced.
        """
        root = self.outside / "scan"
        self.tree_file.write_text((Path(__file__).parent / fixture).read_text(encoding="utf-8").replace("@ROOT@", str(root)), encoding="utf-8")
        self.write_local_plan(json.loads(self.tree_file.read_text(encoding="utf-8")), {})
        return root

    def write_local_plan(self, tree: dict, local: dict[str, dict]) -> None:
        """Args:
            tree: a tree file's data; each branch becomes its planned() item.
            local: branch -> fields that replace the modelled ones, for a
                local tip that is an ancestor while the tree's merged_by,
                which covers every tip, is not.
        """
        repos = []
        for entry in tree["repos"]:
            default = f"refs/remotes/origin/{entry.get('default')}"
            items = []
            for item in entry["items"]:
                if not item["branch"]:
                    continue
                items.append({**planned(item, default), **local.get(item["branch"], {})})
            repos.append({"repo": entry["path"], "default": default, "merged_into": [], "warnings": [], "items": items})
        self.tree_file.with_name("local-plan.json").write_text(json.dumps({"repos": repos}), encoding="utf-8")

    def jsonl(self, rows: list[dict]) -> str:
        return "".join(json.dumps(row) + "\n" for row in rows)

    def host_cpu(self, cpu: float | None, age: float) -> None:
        """Args:
            cpu: the host CPU percent of the newest W4 sample, None unknown.
            age: how many seconds before now the sampler wrote it.
        """
        folder = self.kept / "resources"
        folder.mkdir(exist_ok=True)
        now = time.time()
        rows = [{"t": now - age - 60, "cpu": 5.0, "ram": 20.0}, {"t": now - age, "cpu": cpu, "ram": 20.0}]
        written = folder / f".samples-{threading.get_ident()}.jsonl"
        written.write_text(self.jsonl(rows), encoding="utf-8")
        os.replace(written, folder / "samples.jsonl")

    def claim(self, session: str, name: str) -> None:
        self.write_council({f"work/{session}/claim.json": {"office": f"work/{session}", "session": session, "runtime": "claude", "name": name, "since": "2026-11-05T08:00:00+00:00", "beat": time.time(), "work": "x"}})
