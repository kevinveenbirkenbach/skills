"""Returns:
    LIMITS_SCRIPT: the installed limits.py the hub reads, checks and writes
        <council>/limits.json with (requirement 084), so it refuses exactly
        what queue.py and watch.py refuse.
    TARGET_SCRIPT: the installed aimd.py naming the live target file.
    PROFILE_TABLE: the profiles of decision 3, per metric (lower, upper,
        stop, mayday); cpu and ram hold the profile's band (Calm 50 to 70,
        Balanced 70 to 90, Max 80 to 95), and every value grows from Calm
        over Balanced to Max, so a calmer profile is never looser. Balanced
        keeps the limits.py example but for the ram band.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from types import ModuleType

from .errors import Conflict, ToolError
from .fields import decode, expect
from .records import read_json
from .signed import signing, verifier
from .skill_scripts import script_module

LIMITS_SCRIPT = "kvb-org-organize/scripts/limits.py"
TARGET_SCRIPT = "kvb-org-queue/scripts/aimd.py"
PROFILE_TABLE = {
    "calm": {"cpu": (50, 70, 85, 95), "ram": (50, 70, 85, 95), "swap": (10, 40, 75, 90), "disk": (60, 75, 90, 95), "psi": (1, 5, 20, 40)},
    "balanced": {"cpu": (70, 90, 95, 99), "ram": (70, 90, 94, 97), "swap": (20, 60, 90, 97), "disk": (70, 85, 95, 98), "psi": (1, 10, 30, 60)},
    "max": {"cpu": (80, 95, 98, 99), "ram": (80, 95, 97, 99), "swap": (30, 70, 93, 98), "disk": (75, 90, 96, 99), "psi": (2, 15, 40, 70)},
}
FILE_MODE = 0o600
SAVING = threading.Lock()
STALE = "limits.json changed since this view loaded it: the view now shows the limits in force; set the change again"


def limits_module(skills: Path) -> ModuleType:
    """Returns:
        The installed limits.py; ToolError while it is missing or lacks the
        reader and the check, so the hub never writes a file it cannot check.
    """
    module = script_module(skills / LIMITS_SCRIPT)
    if module is None or not all(callable(getattr(module, name, None)) for name in ("problem", "read", "viewed", "parsed", "facts", "facts_age", "totals", "looser")):
        raise ToolError(f"{LIMITS_SCRIPT} is not installed: the hub checks the limits with it")
    return module


def file_base(module: ModuleType, council: Path) -> str | None:
    """Returns:
        The sha256 hex digest of the parsed limits.json as canonical JSON,
        the base a page sends back with a save: it follows the file alone,
        never the totals limits.py viewed() resolves it over, and stays
        exact for numbers a browser cannot hold; None while the file is
        missing or unreadable.
    """
    path = council / module.NAME
    try:
        data = module.parsed(council, path) if os.path.lexists(path) else None
        return None if data is None else hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    except module.UNREADABLE:
        return None


def profiles(module: ModuleType) -> dict[str, dict[str, dict[str, float]]]:
    return {name: {metric: dict(zip(module.LEVELS, row[metric], strict=True)) for metric in module.METRICS} for name, row in PROFILE_TABLE.items()}


def checked(module: ModuleType, value: object, totals: dict | None) -> dict:
    """Returns:
        value, once limits.py problem() over totals finds no fault in it;
        ToolError naming the fault otherwise.
    """
    why = module.problem(value, totals)
    if why is not None:
        raise ToolError(why)
    return value


def loosened(module: ModuleType, value: dict, held: dict | None) -> list[str]:
    """Args:
        value: checked limits.
        held: the limits in force (limits.py read()), None while the config
            applies, which the hub cannot compare against.

    Returns:
        `<metric>.<level>` of every value looser than the one in force by
        limits.py looser() over no totals: a higher lower or upper admits
        more load, a higher stop or mayday raises an alarm threshold, both
        compared in the unit both levels share, and every change of unit
        counts as looser; every value while none is in force.
    """
    pairs = [(metric, level) for metric in module.METRICS for level in module.LEVELS]
    return [f"{metric}.{level}" for metric, level in pairs
            if held is None or module.looser(metric, value[metric][level], held[metric][level], None)]


def live_target(skills: Path, council: Path) -> dict[str, float] | None:
    """Returns:
        {cpu, ram}: the AIMD target queue.py last stored, each a finite
        number or None; None while aimd.py is missing or no target is stored.
    """
    aimd = script_module(skills / TARGET_SCRIPT)
    if aimd is None or not isinstance(getattr(aimd, "NAME", None), str) or not callable(getattr(aimd, "number", None)):
        return None
    stored = read_json(council / aimd.NAME)
    if not isinstance(stored, dict):
        return None
    return {resource: stored[resource] if aimd.number(stored.get(resource)) else None for resource in aimd.RESOURCES}


class Limiting:
    def limit_totals(self, module: ModuleType) -> dict:
        """Returns:
            The totals the watch measures and checks limits.json against, as
            it last published them (limits.py facts()), for the order check
            and the unit display only, never for loosened(); without them
            this container's cores and memory with the watch disk unknown,
            which leaves every absolute disk level refused or unverified.
        """
        return module.facts(self.council) or module.totals(None)

    def limits_view(self) -> dict:
        """Returns:
            {limits, base, why, unverified, target, profiles, metrics,
            levels, units, totals, totals_age}: the limits in force (None
            while the config applies), the file_base() a save built on them
            sends back, why limits.json was refused (None when it was not),
            the metrics whose levels the hub cannot check without a total
            (limits.py viewed(): limits then holds limits.json, whose verdict
            only the watch knows), the live target (live_target()), the
            profiles of PROFILE_TABLE, the metric and level names, the units
            of each metric, the current totals the page converts a unit
            switch at and their age in seconds (limits.py facts_age(), None
            without published totals).
        """
        module = limits_module(self.scripts.skills)
        totals = self.limit_totals(module)
        held, why, unverified = module.viewed(self.council, totals)
        return {"limits": held, "base": file_base(module, self.council), "why": why, "unverified": unverified, "target": live_target(self.scripts.skills, self.council),
                "profiles": profiles(module), "metrics": list(module.METRICS), "levels": list(module.LEVELS),
                "units": {metric: list(units) for metric, units in module.UNITS.items()}, "totals": totals,
                "totals_age": module.facts_age(self.council, time.time())}

    def storage_bands(self) -> dict | None:
        """Returns:
            The limits in force as limits_view() shows them, every level as
            its percent of the current total (limits.py resolved(), None
            where an absolute level's total is unknown); None while no
            limits.json applies or limits.py is not installed (requirement
            274: the recycle button then stays neutral).
        """
        try:
            module = limits_module(self.scripts.skills)
        except ToolError:
            return None
        totals = self.limit_totals(module)
        held, _, _ = module.viewed(self.council, totals)
        return module.resolved(held, totals) if isinstance(held, dict) else None

    def limits_items(self, module: ModuleType, value: dict, totals: dict, proof: object) -> list[dict]:
        """Args:
            module: limits_module().
            value: checked limits.
            totals: limit_totals().
            proof: the proof a save carries, None for a signing request.

        Returns:
            [signing.limits_item(value)] when a value loosens against the
            limits in force, which then needs the passkey, or when proof
            lists that item even though nothing loosens any more; []
            otherwise.
        """
        held, _ = module.read(self.council, totals, False)
        item = signing.limits_item(value)
        return [item] if loosened(module, value, held) or verifier.listed(proof, item) else []

    def held_since(self, module: ModuleType, base: object) -> None:
        """Args:
            module: limits_module().
            base: the file_base() limits_view() or machine_view() showed
                when the page built its save.

        Raises:
            Conflict: limits.json no longer is the file base names: another
                save, from the Limits leaf or Controls › Machine, replaced it
                since.
        """
        if base != file_base(module, self.council):
            raise Conflict({"reason": STALE})

    def sign_limits(self, body: bytes) -> dict:
        """Args:
            body: {limits, base}: the whole limits object the page wants to
                save and the file_base() it built it on (held_since()).

        Returns:
            challenge_for() over the limits item when a value loosens, with
            payload None when every value stays or tightens.
        """
        payload = decode(body)
        expect(payload, ("limits", "base"))
        module = limits_module(self.scripts.skills)
        totals = self.limit_totals(module)
        value = checked(module, payload["limits"], totals)
        self.held_since(module, payload["base"])
        return self.challenge_for(self.limits_items(module, value, totals, None))

    def save_limits(self, body: bytes) -> dict:
        """Args:
            body: {limits, base, proof}: the whole limits object, which
                carries a batch of staged changes at once (requirement 091),
                the file_base() it was built on and, when any value of it
                loosens against the limits in force at this save, one passkey
                proof over signing.limits_item() of exactly it, which covers
                every looser value of the batch.

        Returns:
            limits_view() after the write; ToolError (400) for limits
            limits.py refuses or a looser save without a valid proof and
            Conflict (409) for a base another save has replaced, each of
            which writes nothing. Under SAVING, a proof is spent on every
            item it lists (limits_items()) before the base is checked.
        """
        payload = decode(body)
        expect(payload, ("limits", "base", "proof"))
        module = limits_module(self.scripts.skills)
        totals = self.limit_totals(module)
        value = checked(module, payload["limits"], totals)
        with SAVING:
            for item in self.limits_items(module, value, totals, payload["proof"]):
                self.operator_proven(payload["proof"], item)
            self.held_since(module, payload["base"])
            self.write_limits(module, value)
        return self.limits_view()

    def write_limits(self, module: ModuleType, value: dict) -> None:
        """Args:
            module: limits_module().
            value: limits checked() passed and, where a value loosens, a
                proof covered; the caller holds SAVING.
        """
        self.council.mkdir(parents=True, exist_ok=True)
        module.nofollow.replace(self.council, self.council / module.NAME, json.dumps(value, indent=1, sort_keys=True) + "\n", FILE_MODE)
