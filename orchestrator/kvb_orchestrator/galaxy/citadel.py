from __future__ import annotations

import time
from datetime import datetime

from .. import machine, timing
from ..containers import CONTAINER_LIMIT, REPORTED
from ..github import GITHUB
from ..resources import RESOURCES, SAMPLES, rows_between
from . import facts

ROUTE = "/api/galaxy/citadel"
CITADEL = "citadel"
PERCENT = 100.0
FLAME = (0.1, 1.0)
RAM_EDGES = ("lower", "upper")
WARM_SPAN = 10.0
NEUTRAL = "neutral"
UNKNOWN = "unknown"
NO_SWAP = "no swap"
NO_GPU = "no GPU reading"
ASLEEP = "GPU asleep"
RUNNING = "running"
OPEN = "open"
INBOX = (("issues", "issues"), ("requests", "prs"))


def share(value: object) -> float | None:
    """Returns:
        A percent as a share of 0 to 1, clamped; None for no number.
    """
    found = machine.number(value)
    return None if found is None else min(1.0, max(0.0, found / PERCENT))


def part(used: object, total: object) -> float | None:
    """Returns:
        used over total, clamped to 0 to 1; None unless both are numbers
        and total lies above 0.
    """
    have, whole = machine.number(used), machine.number(total)
    return None if have is None or whole is None or whole <= 0 else min(1.0, max(0.0, have / whole))


def flame(load: float | None) -> float | None:
    """Returns:
        The flame of a core's load share: FLAME[0] at 0 % rising linearly to
        FLAME[1] at 100 %; None without a reading.
    """
    return None if load is None else FLAME[0] + (FLAME[1] - FLAME[0]) * load


def furnaces(cores: object) -> list[dict]:
    """Args:
        cores: {core, load} of every online core of the newest sample
            (cpuclock.loads()), core its real number and load its busy
            percent; None without a per-core reading.

    Returns:
        One furnace {core, load, flame} per core of the sample, under the
        core's own number, so an offline core leaves a gap instead of
        renumbering the rest.
    """
    listed = [item for item in cores if isinstance(item, dict) and isinstance(item.get("core"), int)] if isinstance(cores, list) else []
    return [{"core": item["core"], "load": machine.number(item.get("load")), "flame": flame(share(item.get("load")))} for item in listed]


def tank(sample: dict, view: dict) -> dict:
    """Returns:
        The water tank {level, marks}: level the used RAM share of the
        sample, None while unread; marks one per band edge of the limits'
        RAM band (its lower and upper edge and the stop level the hub
        resolved to a percent) as shares in rising order, none while no
        limits apply.
    """
    band = (view.get("bands") or {}).get("ram")
    stops = view.get("stops") or {}
    edges = [band.get(edge) for edge in RAM_EDGES] if isinstance(band, dict) else []
    stop = stops.get("ram") if isinstance(band, dict) else None
    marks = sorted(value for value in map(share, [*edges, stop]) if value is not None)
    return {"level": share(sample.get("ram")), "marks": marks}


def gauge(sample: dict) -> dict:
    """Returns:
        The pressure gauge on the tank {value, label}: the used swap share;
        0 and NO_SWAP while the sample reads no swap device (swap_total 0);
        None and UNKNOWN while swap is unread, and for a row from before
        swap_total that reads 0, which a swapless host writes too.
    """
    if sample.get("swap_total") == 0:
        return {"value": 0.0, "label": NO_SWAP}
    value = share(sample.get("swap"))
    if value is None or (not value and machine.number(sample.get("swap_total")) is None):
        return {"value": None, "label": UNKNOWN}
    return {"value": value, "label": f"swap {round(value * PERCENT)} %"}


def dynamo(gpus: object) -> dict:
    """Returns:
        The dynamo {speed, glow, label} of the first GPU of the sample with
        a load: speed its load share, glow its share of video memory in use;
        speed 0 and ASLEEP while a GPU sleeps; standing (speed None) and
        NO_GPU without a GPU reading, never a guessed speed.
    """
    listed = [gpu for gpu in gpus if isinstance(gpu, dict)] if isinstance(gpus, list) else []
    awake = next((gpu for gpu in listed if share(gpu.get("util")) is not None), None)
    if awake is not None:
        speed = share(awake["util"])
        return {"speed": speed, "glow": part(awake.get("vram_used"), awake.get("vram_total")), "label": f"GPU {round(speed * PERCENT)} %"}
    if any(gpu.get("asleep") is True for gpu in listed):
        return {"speed": 0.0, "glow": None, "label": ASLEEP}
    return {"speed": None, "glow": None, "label": NO_GPU}


def silos(disks: object) -> list[dict]:
    """Returns:
        One silo {mount, fill} per disk of the sample, fill its used share,
        None while its total is unknown; an unnamed mount reads UNKNOWN.
    """
    listed = [disk for disk in disks if isinstance(disk, dict)] if isinstance(disks, list) else []
    return [{"mount": named(disk.get("mount")), "fill": part(disk.get("used"), disk.get("total"))} for disk in listed]


def named(value: object) -> str:
    """Returns:
        value as a name, UNKNOWN for no text.
    """
    return value if isinstance(value, str) and value else UNKNOWN


def thermometer(temp: object, cap: object) -> dict:
    """Args:
        temp: the package temperature in °C the Machine panel shows, which
            msi-thermal reads; None unread.
        cap: the queue's temperature cap in °C, None unread.

    Returns:
        {temp, label, tint}: the reading and the room's tint, hot at or
        above the cap, warm within WARM_SPAN below it, cool below that;
        UNKNOWN and NEUTRAL without a reading, NEUTRAL while the cap is
        unread.
    """
    reading, top = machine.number(temp), machine.number(cap)
    if reading is None:
        return {"temp": None, "label": UNKNOWN, "tint": NEUTRAL}
    tint = NEUTRAL if top is None else "hot" if reading >= top else "warm" if reading >= top - WARM_SPAN else "cool"
    return {"temp": reading, "label": f"{reading:g} °C", "tint": tint}


def machines(board: dict) -> dict:
    """Args:
        board: the /api/containers answer {at, containers, reported}: the
            kept containers and how many the daemon listed.

    Returns:
        {machines, hidden, sign}: one machine {id, name, turning} per kept
        container up to CONTAINER_LIMIT, turning while it runs and standing
        otherwise; hidden how many more the daemon listed, sign the text
        naming them, None for none.
    """
    listed = [entry for entry in board.get("containers") or [] if isinstance(entry, dict)]
    shown = [{"id": named(entry.get("id")), "name": named(entry.get("name")), "turning": entry.get("state") == RUNNING} for entry in listed[:CONTAINER_LIMIT]]
    reported = machine.number(board.get(REPORTED))
    hidden = max(0, int(reported if reported is not None else len(listed)) - len(shown))
    return {"machines": shown, "hidden": hidden, "sign": f"{hidden} not shown" if hidden else None}


def engine_room(view: dict, sample: dict, board: dict) -> dict:
    """Args:
        view: the /api/machine answer (machine.Machine.machine_view()).
        sample: the newest host sampler row as /api/resources serves it, {}
            without one.
        board: the /api/containers answer
            (containers.Containers.containers_view()).

    Returns:
        The engine room of 396 decision 3: furnaces(), tank(), gauge(),
        dynamo(), silos(), thermometer(), machines() and smoke, the CPU load
        share the forge's smoke rises by.
    """
    return {
        "furnaces": furnaces(sample.get("cores")), "tank": tank(sample, view), "gauge": gauge(sample), "dynamo": dynamo(sample.get("gpus")), "silos": silos(sample.get("disks")),
        "thermometer": thermometer(view.get("temp_c"), view.get("temp_cap_c")), **machines(board), "smoke": share(view.get("cpu")),
    }


def archive(audit: object, now: float) -> int:
    """Args:
        audit: the hub's audit store (audit.Audit).
        now: the moment in epoch seconds.

    Returns:
        How many audit rows were written from the local midnight before now
        up to now, counted by the store without reading a row: the shelves
        of the day.
    """
    start = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return audit.count_between(start, now)


def inbox(forge: dict) -> dict:
    """Returns:
        The goods at the entrance {issues, requests}: the open issues and
        open pull requests of the hub's kept GitHub sample
        (facts.forge_view()).
    """
    return {key: sum(1 for item in forge[name] if str(item.get("state", "")).lower() == OPEN) for key, name in INBOX}


def citadel(hub: object, now: float) -> dict:
    """Args:
        hub: the running hub: its kept folder, audit, Machine and container
            views.
        now: the moment in epoch seconds.

    Returns:
        The surface read of the citadel (394 decision 5): the engine room of
        the Machine panel's view, the newest host sampler row of the last
        machine.WINDOW seconds and the containers the runner reported, the
        audit rows of the day and the GitHub inbox; it starts no sampler and
        only reads what the hub keeps.
    """
    with timing.phase("sample"):
        sample = machine.latest(rows_between(hub.kept / RESOURCES / SAMPLES, now - machine.WINDOW, now, 0))
    with timing.phase("engine"):
        engine = engine_room(hub.machine_view(), sample, hub.containers_view())
    with timing.phase("archive"):
        rows = archive(hub.audit, now)
    with timing.phase("inbox"):
        mail = inbox(facts.forge_view(hub.kept / GITHUB))
    return {"citadel": CITADEL, "engine": engine, "archive": rows, "inbox": mail, "read_at": int(now)}


def read(handler: object) -> dict:
    return citadel(handler.server.hub, time.time())
