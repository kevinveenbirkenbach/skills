from __future__ import annotations

import json
import secrets
import time
from pathlib import Path

from .errors import Missing, ToolError
from .fields import decode, expect
from .records import read_json, stamp
from .resources import RESOURCES, SAMPLES
from .signed import signing
from .storagelevel import latest_readings, storage_level

MASTER_DIR = "master"
PLAN = "plan.json"
REQUEST = "plan-request"
FRESH = 60
ITEM_LIMIT = 200
JOB_VERSION = 1
PICK_KEYS = ("id", "fingerprint")


def master_request(raw: object) -> bool:
    return isinstance(raw, list) and bool(raw) and all(isinstance(entry, dict) and entry.get("kind") == "master" for entry in raw)


def modified(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


class MasterCleaning:
    def master_signables(self, raw: list[dict]) -> list[dict]:
        """Args:
            raw: the page's {"kind": "master", "id", "fingerprint"} entries.

        Returns:
            The master items the signature covers: those picks the plan
            marks signed.
        """
        for entry in raw:
            expect(entry, ("kind", *PICK_KEYS))
        chosen = self.master_picked([{key: entry[key] for key in PICK_KEYS} for entry in raw])
        signed = [signing.master_item(entry["id"], entry["fingerprint"]) for entry in chosen if entry["signed"]]
        if not signed:
            raise ToolError("none of these items needs a signature")
        return signed

    def master_view(self) -> dict:
        """Returns:
            The master cleanup plan the host wrote (requirement 198): items,
            warnings, generated_at; missing true while
            the host has written none. requested is the time of the sheet's
            latest plan request or None; planning is true while that request
            waits for a plan written after it or the host's plan is partial,
            pending names the sources a partial plan still waits for
            (requirement 224). storage is the recycle button's look
            (requirement 274): storagelevel.storage_level() of the host
            sampler's newest disk, RAM and swap reading against the
            limits in force, with or without a plan. Beats the tree
            heartbeat, which keeps the host's plan timer running while a
            page polls.
        """
        self.tree.beat()
        path = self.master_spool.root / PLAN
        plan = read_json(path)
        requested = modified(self.master_spool.root / REQUEST)
        storage = storage_level(latest_readings(self.kept / RESOURCES / SAMPLES, time.time()), self.storage_bands())
        if not isinstance(plan, dict) or not isinstance(plan.get("items"), list):
            return {"items": [], "warnings": [], "generated_at": None, "missing": True, "requested": requested, "planning": requested is not None, "pending": [], "storage": storage}
        written = modified(path) or 0.0
        pending = [str(name) for name in plan.get("pending", [])] if isinstance(plan.get("pending"), list) else []
        planning = bool(plan.get("partial")) or (requested is not None and written < requested)
        return {**plan, "missing": False, "requested": requested, "planning": planning, "pending": pending, "written": written, "storage": storage}

    def master_plan(self) -> dict:
        """
        Returns:
            The master view after the request.
        """
        view = self.master_view()
        if not view["planning"] and (view["missing"] or time.time() - view["written"] > FRESH):
            (self.master_spool.root / REQUEST).write_text(json.dumps({"requested": time.time()}), encoding="utf-8")
            view = self.master_view()
        return view

    def master_picked(self, raw: object) -> list[dict]:
        """Args:
            raw: the picks of the page, each {"id", "fingerprint"} of an item
                of the current plan.

        Returns:
            The plan items the picks name, each at its planned fingerprint.
        """
        if not isinstance(raw, list) or not 1 <= len(raw) <= ITEM_LIMIT:
            raise ToolError(f"items must be a list of 1 to {ITEM_LIMIT} picks")
        known = {entry["id"]: entry for entry in self.master_view()["items"]}
        chosen = []
        for pick in raw:
            if not isinstance(pick, dict):
                raise ToolError("every pick must be an object with id and fingerprint")
            expect(pick, PICK_KEYS)
            entry = known.get(pick["id"])
            if entry is None or entry["fingerprint"] != pick["fingerprint"]:
                raise ToolError(f"{str(pick['id'])[:40]} is not in the current plan at that fingerprint: reload the sheet")
            if entry in chosen:
                raise ToolError("picks must be distinct")
            chosen.append(entry)
        return chosen

    def master_apply(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("items", "proof"))
        chosen = self.master_picked(payload["items"])
        proof = self.covered(payload["proof"], [signing.master_item(entry["id"], entry["fingerprint"]) for entry in chosen if entry["signed"]], time.time())
        job_id = secrets.token_hex(8)
        job = {"v": JOB_VERSION, "id": job_id, "created": stamp(), "items": [{key: entry[key] for key in PICK_KEYS} for entry in chosen], "proof": proof}
        self.master_spool.put(job_id, job)
        self.log.add({"kind": "run", "title": f"Master cleanup signed: {len(chosen)} items", "text": "\n".join(f"{entry['risk']} {entry['area']} {entry['name']}" for entry in chosen)[:2000], "ref": {"master": job_id, "status": "queued"}})
        return {"id": job_id, "status": "queued", "items": job["items"]}

    def master_state(self, job_id: str) -> dict:
        result = read_json(self.master_spool.results / f"{job_id}.json")
        if isinstance(result, dict) and isinstance(result.get("items"), list):
            return {**result, "id": job_id, "status": "done"}
        if (self.master_spool.jobs / f"{job_id}.json").is_file():
            return {"id": job_id, "status": "queued", "items": []}
        raise Missing(job_id)
