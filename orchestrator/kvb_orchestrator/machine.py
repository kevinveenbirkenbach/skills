"""Returns:
    The Machine panel of requirement 308: the host sampler's temperature,
    throttle share, load, clock and throughput (requirement 314) and energy
    preference, the queue's core temperatures, thermal steps and polls
    (requirement 410) and held-job niceness, the CPU and RAM band, the
    inotify watches and instances against their limits with the inotify
    watch limit (requirement 418), and one signed save of all of them,
    which Controls › Machine makes (requirement 313).
"""

from __future__ import annotations

import time

from .errors import ToolError
from .fields import decode, expect
from .jobs import QUEUE_JOB
from .limiting import SAVING, checked, limits_module
from .queueing import QUEUE_TASK, shown_command
from .register import installed_scripts
from .resources import RESOURCES, SAMPLES, rows_between
from .signed import signing
from .skill_scripts import OPERATOR_SCRIPT

WINDOW = 15 * 60
INTERVAL = 60
HEAT_KEYS = ("load_limits.held_nice", *(f"load_limits.{name}" for name in signing.QUEUE_SETTINGS["load_limits"] if name.startswith("thermal.")))
CORES = ("min", "median", "second", "max")
GATE = ("steps", "polls", "bounds", "legacy", "fallback", "step", "reason")
BANDED = ("cpu", "ram")
EPP_SCRIPT = "set_epp"
EPP_ROW = "machine-epp"
EPP_REASON = "Machine panel: set the CPU energy performance preference"
EPP_ADDER = "Machine panel"
INOTIFY_SCRIPT = "set_inotify"
INOTIFY_PARAM = "watches"
INOTIFY_ROW = "machine-inotify"
INOTIFY_REASON = "Machine panel: set the inotify watch limit"
INOTIFY_FIELDS = ("inotify_watches", "inotify_watches_max", "inotify_instances", "inotify_instances_max")
SAVE_KEYS = ("limits", "base", "config", "epp", "inotify", "proof")
SIGN_KEYS = ("limits", "base", "config", "epp", "inotify")


def number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def inotify_script() -> tuple[bool, list[int]]:
    """Returns:
        (whether the installed operator scripts hold set_inotify, the watch
        limits its schema allows), (False, []) while it is not installed.
    """
    script = installed_scripts().get(INOTIFY_SCRIPT)
    allowed = script.params.get(INOTIFY_PARAM, {}).get("enum", []) if script is not None else []
    return script is not None, [value for value in allowed if whole(value) is not None]


def busiest_view(row: dict) -> list[dict]:
    """Returns:
        [{name, cpu}] of the row: the programs outside the queue with the
        most processor time, cpu in percent of every core together.
    """
    found = row.get("busiest") if isinstance(row.get("busiest"), list) else []
    return [{"name": one["name"], "cpu": one["cpu"]} for one in found if isinstance(one, dict) and isinstance(one.get("name"), str) and number(one.get("cpu")) is not None]


def inotify_view(row: dict) -> dict:
    """Args:
        row: the newest samples.jsonl row.

    Returns:
        {inotify_watches, inotify_watches_max, inotify_instances,
        inotify_instances_max, inotify_holders, inotify_ready,
        inotify_choices}: the row's INOTIFY_FIELDS (None each that is no
        integer), its [{name, watches}] holders (resources.py, requirement
        418) and inotify_script().
    """
    holders = row.get("inotify_holders") if isinstance(row.get("inotify_holders"), list) else []
    ready, allowed = inotify_script()
    return {**{key: whole(row.get(key)) for key in INOTIFY_FIELDS},
            "inotify_holders": [{"name": one["name"], "watches": one["watches"]} for one in holders if isinstance(one, dict) and isinstance(one.get("name"), str) and whole(one.get("watches")) is not None],
            "inotify_ready": ready, "inotify_choices": allowed}


def throttle_mean(rows: list[dict], now: float) -> float | None:
    """Args:
        rows: samples.jsonl rows.
        now: epoch seconds.

    Returns:
        The mean throttle_pct of the rows of the last WINDOW seconds, each
        weighted by the seconds it sampled (its span, INTERVAL for a raw
        row), one decimal; None without a reading.
    """
    pairs = [(number(row.get("span")) or INTERVAL, number(row.get("throttle_pct"))) for row in rows
             if (t := number(row.get("t"))) is not None and now - WINDOW <= t <= now]
    found = [(weight, value) for weight, value in pairs if value is not None]
    total = sum(weight for weight, _ in found)
    return round(sum(weight * value for weight, value in found) / total, 1) if total else None


def latest(rows: list[dict]) -> dict:
    """Returns:
        The row of rows with the newest t, of rows sharing it the last
        written; {} without a timed row.
    """
    timed = [row for row in rows if number(row.get("t")) is not None]
    return max(reversed(timed), key=lambda row: row["t"]) if timed else {}


def bands_of(limits: object) -> dict | None:
    """Returns:
        {cpu: {lower, upper}, ram: {lower, upper}} of the limits in force,
        None while the config applies or a band is no number.
    """
    if not isinstance(limits, dict):
        return None
    found = {metric: {level: number((limits.get(metric) or {}).get(level)) for level in ("lower", "upper")} for metric in BANDED}
    return found if all(value is not None for band in found.values() for value in band.values()) else None


def heat_argv(key: object, value: object) -> list[str]:
    if key not in HEAT_KEYS or not isinstance(value, str):
        raise ToolError(f"{key} is no Machine panel setting; load_limits.held_nice or a load_limits.thermal value")
    return signing.queue_argv(["config", "set", key, value])


def heat_items(config: dict) -> list[dict]:
    """Returns:
        The queue items of config {HEAT_KEYS key: plain number text}: one
        `config set` of every load_limits.thermal value together, which
        queue.py checks as one change (requirement 410), then one per
        other key.
    """
    single = [heat_argv(key, value) for key, value in config.items()]
    thermal = [part for argv in single if argv[2].startswith("load_limits.thermal.") for part in argv[2:]]
    together = [signing.queue_item(signing.queue_argv(["config", "set", *thermal]))] if thermal else []
    return together + [signing.queue_item(argv) for argv in single if not argv[2].startswith("load_limits.thermal.")]


def thermal_view(learned: dict) -> dict:
    """Args:
        learned: what `queue.py learned --json` printed, {} without it.

    Returns:
        {temp_min_c, temp_median_c, temp_second_c, temp_max_c, thermal}: the
        core readings of its thermal_gate (None each without one) and its steps, polls,
        thermal.json bounds, legacy and fallback flags, step and reason (None without a
        thermal_gate), which the panel's inputs start from and stay within
        (requirement 410 decision 7).
    """
    gate = learned.get("thermal_gate")
    gate = gate if isinstance(gate, dict) else {}
    reading = gate.get("reading") if isinstance(gate.get("reading"), dict) else {}
    cores = {f"temp_{name}_c": number(reading.get(name)) for name in CORES}
    return {**cores, "thermal": {key: gate.get(key) for key in GATE} if isinstance(gate.get("steps"), dict) else None}


def epp_script(row: dict) -> tuple[bool, list[str]]:
    """Args:
        row: the newest samples.jsonl row.

    Returns:
        (whether the root install of the operator scripts holds set_epp,
        the epp values its manifest schema allows) as the host sampler read
        them (resources.py epp_script()); (False, []) without that reading,
        which the page shows as "not installed yet".
    """
    found = row.get("epp_script")
    if not isinstance(found, dict) or found.get("installed") is not True:
        return False, []
    return True, [choice for choice in found.get("choices") or [] if isinstance(choice, str)]


def check_watches(watches: object) -> None:
    """Args:
        watches: the inotify watch limit a save asks for; ToolError while
            set_inotify is not installed or its schema does not allow it.
    """
    ready, allowed = inotify_script()
    if not ready:
        raise ToolError(f"{INOTIFY_SCRIPT} is not installed yet (requirement 418)")
    if whole(watches) is None or watches not in allowed:
        raise ToolError(f"{watches!r} is no watch limit the {INOTIFY_SCRIPT} schema allows: {', '.join(map(str, allowed))}")


class Machine:
    def epp_state(self) -> tuple[bool, list[str]]:
        now = time.time()
        return epp_script(latest(rows_between(self.kept / RESOURCES / SAMPLES, now - WINDOW, now, 0)))

    def check_epp(self, epp: object) -> None:
        """Args:
            epp: the energy preference a save asks for; ToolError while
                set_epp is not installed or its schema does not allow it.
        """
        ready, choices = self.epp_state()
        if not ready:
            raise ToolError(f"{EPP_SCRIPT} is not installed yet (requirement 307)")
        if epp not in choices:
            raise ToolError(f"{epp!r} is no energy preference the set_epp schema allows: {', '.join(choices)}")

    def machine_view(self) -> dict:
        """Returns:
            {t, temp_c, throttle_pct, cpu, load, clock_mhz, clock_max_mhz,
            throughput_pct, epp, epp_choices, temp_min_c, temp_median_c,
            temp_second_c, temp_max_c, thermal, held_nice, bands, stops, limits, base,
            epp_ready}: the newest samples.jsonl row's readings, clock_mhz,
            clock_max_mhz (the clock gauge's full scale) and throughput_pct
            those of requirement 314, throttle_pct as throttle_mean() over
            the last 15 minutes, thermal_view() and the effective held_nice
            `queue.py learned --json` prints (None without it), the CPU and
            RAM band of the limits in force (bands_of()), the stop level of
            each as a percent of its current total (storage_bands(), None
            where a GB or cores level's total is unknown), the whole limits
            object a band save starts from and the file_base() it sends
            back; epp_ready and epp_choices are epp_script() of the newest
            row, the inotify_* keys inotify_view() and busiest
            busiest_view() of it.
        """
        now = time.time()
        rows = rows_between(self.kept / RESOURCES / SAMPLES, now - WINDOW, now, 0)
        row = latest(rows)
        ready, choices = epp_script(row)
        learned = self.queue_view().get("learned") or {}
        heat = learned.get("load_limits") if isinstance(learned.get("load_limits"), dict) else {}
        try:
            view = self.limits_view()
        except ToolError:
            view = {"limits": None, "base": None}
        held = view["limits"]
        resolved = self.storage_bands() if isinstance(held, dict) else None
        return {
            "t": row.get("t"), "temp_c": number(row.get("temp_c")), "throttle_pct": throttle_mean(rows, now), "cpu": number(row.get("cpu")), "load": number(row.get("load")),
            "clock_mhz": number(row.get("clock_mhz")), "clock_max_mhz": number(row.get("clock_max_mhz")), "throughput_pct": number(row.get("throughput_pct")),
            "epp": row.get("epp") if isinstance(row.get("epp"), str) else None, "epp_choices": choices,
            **thermal_view(learned), "held_nice": number(heat.get("held_nice")),
            "bands": bands_of(held), "stops": {metric: number(resolved[metric]["stop"]) if resolved else None for metric in BANDED}, "limits": held, "base": view["base"], "epp_ready": ready,
            **inotify_view(row), "busiest": busiest_view(row),
        }

    def machine_items(self, payload: dict, proof: object) -> tuple[dict | None, list[dict], list[dict]]:
        """Args:
            payload: {limits, base, config, epp, inotify}: the whole limits
                object with the new bands or None, the file_base() it was
                built on, which the callers check (held_since()), {HEAT_KEYS
                key: plain number text}, the new energy preference or None
                and the new inotify watch limit or None.
            proof: the proof a save carries, None for a signing request.

        Returns:
            (the checked limits or None, the limits items a looser band
            signs or proof lists (limits_items()), the queue items of the
            config changes).
        """
        config = payload["config"]
        if not isinstance(config, dict):
            raise ToolError("config is no {key: value} object")
        queue = heat_items(config)
        if payload["epp"] is not None:
            self.check_epp(payload["epp"])
        if payload["inotify"] is not None:
            check_watches(payload["inotify"])
        if payload["limits"] is None:
            return None, [], queue
        module = limits_module(self.scripts.skills)
        totals = self.limit_totals(module)
        value = checked(module, payload["limits"], totals)
        return value, self.limits_items(module, value, totals, proof), queue

    def sign_machine(self, body: bytes) -> dict:
        """Returns:
            challenge_for() over every item one Machine save signs: the
            looser bands and each config change, one passkey for the batch;
            Conflict (409) for bands built on limits another save has
            replaced (held_since()).
        """
        payload = decode(body)
        expect(payload, SIGN_KEYS)
        value, limits, queue = self.machine_items(payload, None)
        if value is not None:
            self.held_since(limits_module(self.scripts.skills), payload["base"])
        return self.challenge_for([*limits, *queue])

    def save_machine(self, body: bytes) -> dict:
        """Args:
            body: {limits, base, config, epp, inotify, proof}: as
                sign_machine() took them and the one proof over its items.

        Returns:
            machine_view() after the bands went to limits.json, each config
            change to the runner as a signed `queue.py config set` job, a
            changed energy preference to an operator row that runs the
            set_epp script of requirement 307 once granted on its card and
            a changed watch limit to one that runs set_inotify (418);
            ToolError for nothing to save or an invalid proof and Conflict
            (409) for bands built on limits another save has replaced
            (held_since()), each of which writes nothing. Under SAVING, the
            items are judged, the proof is spent on every item it lists, the
            base is checked and the bands are written.
        """
        payload = decode(body)
        expect(payload, SAVE_KEYS)
        with SAVING:
            value, limits, queue = self.machine_items(payload, payload["proof"])
            if value is None and not queue and payload["epp"] is None and payload["inotify"] is None:
                raise ToolError("nothing to save")
            proof = self.proven(payload["proof"], [*limits, *queue])
            if value is not None:
                module = limits_module(self.scripts.skills)
                self.held_since(module, payload["base"])
                self.write_limits(module, value)
        if queue:
            self.queued_changes(queue, proof, QUEUE_JOB, QUEUE_TASK, shown_command)
        if payload["epp"] is not None:
            self.script_row(EPP_ROW, EPP_SCRIPT, f"epp={payload['epp']}", EPP_REASON)
        if payload["inotify"] is not None:
            self.script_row(INOTIFY_ROW, INOTIFY_SCRIPT, f"{INOTIFY_PARAM}={payload['inotify']}", INOTIFY_REASON)
        return self.machine_view()

    def script_row(self, slug: str, script: str, param: str, reason: str) -> None:
        """Args:
            slug: the operator row's slug.
            script: an operator script of requirement 307.
            param: its one `key=value`, a value of its schema;
                `operator.py add --script` checks it again and adds the card,
                which runs only once the operator grants it with the passkey.
            reason: the row's reason.
        """
        done = self.scripts.run(OPERATOR_SCRIPT, ["add", slug, "--script", script, "--param", param, "--reason", reason, "--session", EPP_ADDER])
        if done["code"] != 0:
            raise ToolError(f"operator.py add failed ({done['code']}): {done['stderr'].strip()[-500:]}")
