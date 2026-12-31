from __future__ import annotations

import copy
import re
from pathlib import Path

from .batches import UNDO
from .diffmodes import DEFAULTS as DIFF_DEFAULTS
from .diffmodes import diffs_setting
from .errors import ToolError
from .fields import FIELDS, LINE, NAME_LIMIT
from .github import (
    BLOCKING,
    SKIPS,
    blocking_setting,
    github_setting,
    skips_setting,
    sources,
)
from .handedits import SettingsFile
from .modelmap import DEFAULTS as MODEL_DEFAULTS
from .modelmap import defaults_dropped, model_setting
from .notices import (
    AGENTS_LIMIT,
    CHANNELS,
    FEEDBACK_DEFAULTS,
    POPUP_SOURCES,
    POPUP_UNTIL,
    agents_setting,
    channels_setting,
    feedback_setting,
    popups_setting,
)
from .oidc import DEFAULTS as SSO_DEFAULTS
from .oidc import sso_setting
from .openproject import DEFAULTS as OPENPROJECT_DEFAULTS
from .openproject import openproject_setting
from .pagedays import DEFAULTS as PAGES_DEFAULTS
from .pagedays import pages_setting
from .rates import METRICS, PERIOD_NAMES
from .readonly import DEFAULTS as READONLY_DEFAULTS
from .readonly import readonly_setting
from .records import read_json
from .reviewmodels import DEFAULTS as REVIEW_DEFAULTS
from .reviewmodels import review_setting
from .routing import DEFAULTS as ROUTING_DEFAULTS
from .routing import purposes_dropped, routing_setting
from .sections import color, flag, number_in, section
from .speechgate import ALWAYS
from .stations import (
    CLOCK,
    VIA_LIMIT,
    media_origins,
    station_origins,
    stream_entry,
    stream_origin,
    via_origin,
)
from .taskboards import DEFAULTS as TASK_BOARDS_DEFAULTS
from .taskboards import task_boards_setting
from .wiplimit import DEFAULTS as WIP_DEFAULTS
from .wiplimit import wip_setting

__all__ = [
    "AGENTS_LIMIT", "BOARD_COLUMNS", "BOARD_LANES", "BOOKMARKS_LIMIT", "CLOCK", "FEEDBACK", "LATE", "NOTIFY", "POPUP_SOURCES", "POPUP_UNTIL", "QUERY_LIMIT",
    "SETTINGS", "SPACE_AXES", "SPACE_LIMITS", "VIA_LIMIT", "Settings", "agents_setting", "board_setting", "completed", "flag", "media_origins", "number_in", "section",
    "station_origins", "stream_origin", "valid_settings", "via_origin",
]

THEMES = ("sky", "light", "dark", "custom")
ESTIMATIONS = ("none", "points")
TRENDS = ("off", "regression", "velocity")
TREND_DAYS = (1, 365)
THRESHOLDS = tuple(range(0, ALWAYS + 1, 10))
WPM = (5, 40)
LATE = ("rates", "morse", "undo", "popups", "agents", "forecast", "accounts", "usage", "match", "hook", "bookmarks", "github", "skips", "blocking_labels", "board", "openproject", "review", "forget", "feedback", "models", "diffs", "sso", "readonly", "routing", "wip", "pages", "task_boards")
BOARD_COLUMNS = ("open", "draft", "review", "changes", "queued", "running", "ready", "done")
BOARD_LANES = ("priority", "repo", "account", "type", "none")
BOOKMARKS_LIMIT = 40
QUERY_LIMIT = 500
QUERY = re.compile(LINE.format(QUERY_LIMIT))
ACCOUNT_SHOWS = ("used", "remaining")
ACCOUNT_VIEWS = ("table", "calendar")
ACCOUNT_SPANS = ("month", "quarter", "year")
ACCOUNT_LATE = ("view", "span")
USAGE_CHARTS = ("table", "bars", "pie", "timeline")
USAGE_UNITS = ("tokens", "dollars")
UNDO_RANGE = (0, 60)
MATCH_REFRESH = (1, 60)
FORGET = 600
FORGET_RANGE = (60, 3600)
HOOK_WAIT = (1, 60)
NOTIFY = "notify.json"
FEEDBACK = "feedback.json"
RADIO_MOVED = ("sounds", "squelch")
SPEECH_MOVED = ("on", "classes", "muted")
STREAMS_LIMIT = 20
SETTINGS = {
    "latitude": 0.0,
    "longitude": 0.0,
    "theme": "sky",
    "colors": {"top": "#0b1020", "bottom": "#2b3a67", "accent": "#8fadff"},
    "music": {"on": False, "volume": 0.4},
    "channels": CHANNELS,
    "streams": [],
    "speech": {"threshold": 50},
    "morse": {"wpm": 20},
    "space": {
        "graph": {"axis": "none", "yaw": 30.0, "pitch": 20.0, "zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
        "sky": {"azimuth": 180.0, "altitude": 0.0, "fov": 180.0},
    },
    "estimation": "none",
    "trend": {"mode": "off", "days": 7},
    "bubbles": False,
    "rates": {"period": "hour", "metrics": ["tasks", "tokens", "cpu"]},
    "undo": UNDO,
    "forget": FORGET,
    "popups": {source: {"on": True, "until": 0} for source in POPUP_SOURCES},
    "agents": {},
    "forecast": False,
    "accounts": {"show": "used", "chip": False, "view": "table", "span": "month"},
    "usage": {"chart": "table", "unit": "tokens"},
    "match": {"refresh": 2},
    "hook": {"wait": 60},
    "bookmarks": [],
    "github": sources.DEFAULTS,
    "skips": SKIPS,
    "blocking_labels": BLOCKING,
    "board": {"lanes": "priority"},
    "openproject": OPENPROJECT_DEFAULTS,
    "review": REVIEW_DEFAULTS,
    "feedback": FEEDBACK_DEFAULTS,
    "models": MODEL_DEFAULTS,
    "diffs": DIFF_DEFAULTS,
    "sso": SSO_DEFAULTS,
    "readonly": READONLY_DEFAULTS,
    "routing": ROUTING_DEFAULTS,
    "wip": WIP_DEFAULTS,
    "pages": PAGES_DEFAULTS,
    "task_boards": TASK_BOARDS_DEFAULTS,
}
RATE_CHIP = (2, 9)
SPACE_AXES = ("none", "time", "spawn")
SPACE_LIMITS = {
    "graph": {"yaw": (-180.0, 180.0), "pitch": (-90.0, 90.0), "zoom": (0.25, 4.0), "pan_x": (-2000.0, 2000.0), "pan_y": (-2000.0, 2000.0)},
    "sky": {"azimuth": (0.0, 360.0), "altitude": (-30.0, 85.0), "fov": (20.0, 240.0)},
}


def distinct_of(value: object, allowed: tuple[str, ...]) -> bool:
    """Returns:
        Whether value is a list of names of allowed, each at most once.
    """
    return isinstance(value, list) and all(isinstance(name, str) and name in allowed for name in value) and len(set(value)) == len(value)


def speech_setting(raw: object) -> dict:
    entry = section(raw, "speech", tuple(SETTINGS["speech"]))
    threshold = entry["threshold"]
    if isinstance(threshold, bool) or not isinstance(threshold, int) or threshold not in THRESHOLDS:
        raise ToolError(f"speech.threshold must be one of {', '.join(map(str, THRESHOLDS))} percent")
    return {"threshold": threshold}


def morse_setting(raw: object) -> dict:
    entry = section(raw, "morse", tuple(SETTINGS["morse"]))
    low, high = WPM
    wpm = entry["wpm"]
    if isinstance(wpm, bool) or not isinstance(wpm, int) or not low <= wpm <= high:
        raise ToolError(f"morse.wpm must be a whole number from {low} to {high} words per minute")
    return {"wpm": wpm}


def space_setting(raw: object) -> dict:
    entry = section(raw, "space", tuple(SETTINGS["space"]))
    graph = section(entry["graph"], "space.graph", tuple(SETTINGS["space"]["graph"]))
    sky = section(entry["sky"], "space.sky", tuple(SETTINGS["space"]["sky"]))
    if not isinstance(graph["axis"], str) or graph["axis"] not in SPACE_AXES:
        raise ToolError(f"space.graph.axis must be one of {', '.join(SPACE_AXES)}")
    views = {"graph": graph, "sky": sky}
    numbers = {view: {key: number_in(views[view][key], f"space.{view}.{key}", low, high) for key, (low, high) in limits.items()} for view, limits in SPACE_LIMITS.items()}
    return {"graph": {"axis": graph["axis"], **numbers["graph"]}, "sky": numbers["sky"]}


def trend_setting(raw: object) -> dict:
    entry = section(raw, "trend", tuple(SETTINGS["trend"]))
    low, high = TREND_DAYS
    if not isinstance(entry["mode"], str) or entry["mode"] not in TRENDS:
        raise ToolError(f"trend.mode must be one of {', '.join(TRENDS)}")
    if isinstance(entry["days"], bool) or not isinstance(entry["days"], int) or not low <= entry["days"] <= high:
        raise ToolError(f"trend.days must be a whole number from {low} to {high}")
    return {"mode": entry["mode"], "days": entry["days"]}


def undo_setting(raw: object) -> int:
    low, high = UNDO_RANGE
    if isinstance(raw, bool) or not isinstance(raw, int) or not low <= raw <= high:
        raise ToolError(f"undo must be whole seconds from {low} to {high}")
    return raw


def forget_setting(raw: object) -> int:
    low, high = FORGET_RANGE
    if isinstance(raw, bool) or not isinstance(raw, int) or not low <= raw <= high:
        raise ToolError(f"forget must be whole seconds from {low} to {high}")
    return raw


def match_setting(raw: object) -> dict:
    entry = section(raw, "match", tuple(SETTINGS["match"]))
    low, high = MATCH_REFRESH
    refresh = entry["refresh"]
    if isinstance(refresh, bool) or not isinstance(refresh, int) or not low <= refresh <= high:
        raise ToolError(f"match.refresh must be whole seconds from {low} to {high}")
    return {"refresh": refresh}


def hook_setting(raw: object) -> dict:
    """Args:
        raw: {"wait"}: whole minutes the PermissionRequest hook waits for the
            hub while Claude shows its own dialog; scripts/orchestrator.sh
            hook writes it into the hook's --timeout and its settings.json
            timeout, so it applies from the next make orchestrator-hook.
    """
    entry = section(raw, "hook", tuple(SETTINGS["hook"]))
    low, high = HOOK_WAIT
    wait = entry["wait"]
    if isinstance(wait, bool) or not isinstance(wait, int) or not low <= wait <= high:
        raise ToolError(f"hook.wait must be whole minutes from {low} to {high}")
    return {"wait": wait}


def bookmarks_setting(raw: object) -> list[dict]:
    """Args:
        raw: the Tasks filter bookmarks (requirement 128), each {"name",
            "q"}: name one line of 1 to NAME_LIMIT characters, distinct, q
            the filter query, one line of 1 to QUERY_LIMIT characters; at
            most BOOKMARKS_LIMIT, kept in their saved order.
    """
    if not isinstance(raw, list) or len(raw) > BOOKMARKS_LIMIT:
        raise ToolError(f"bookmarks must be a list of at most {BOOKMARKS_LIMIT} entries")
    kept = []
    for index, value in enumerate(raw):
        entry = section(value, f"bookmarks[{index}]", ("name", "q"))
        if not isinstance(entry["name"], str) or not FIELDS["label"][0].fullmatch(entry["name"]):
            raise ToolError(f"bookmarks[{index}].name must be one line of 1 to {NAME_LIMIT} characters")
        if not isinstance(entry["q"], str) or not QUERY.fullmatch(entry["q"]):
            raise ToolError(f"bookmarks[{index}].q must be one line of 1 to {QUERY_LIMIT} characters")
        kept.append({"name": entry["name"], "q": entry["q"]})
    if len({entry["name"] for entry in kept}) != len(kept):
        raise ToolError("bookmarks must have distinct names")
    return kept


def board_setting(raw: object) -> dict:
    """Args:
        raw: {"lanes"} of the Tasks board (requirement 127), one of
            BOARD_LANES.
    """
    entry = section(raw, "board", tuple(SETTINGS["board"]))
    if not isinstance(entry["lanes"], str) or entry["lanes"] not in BOARD_LANES:
        raise ToolError(f"board.lanes must be one of {', '.join(BOARD_LANES)}")
    return {"lanes": entry["lanes"]}


def accounts_setting(raw: object) -> dict:
    """Args:
        raw: {"show", "chip", "view", "span"}: show "used" or "remaining"
            for the Accounts bars (requirement 110), chip whether the header
            shows the active account's chip, view "table" or "calendar" and
            span "month", "quarter" or "year" of the calendar (requirement
            118); a view or span the page or the stored file omits takes its
            default, as one written before requirement 118 omits both.
    """
    if isinstance(raw, dict):
        raw = {**{key: SETTINGS["accounts"][key] for key in ACCOUNT_LATE if key not in raw}, **raw}
    entry = section(raw, "accounts", tuple(SETTINGS["accounts"]))
    picks = {"show": ACCOUNT_SHOWS, "view": ACCOUNT_VIEWS, "span": ACCOUNT_SPANS}
    for key, allowed in picks.items():
        if not isinstance(entry[key], str) or entry[key] not in allowed:
            raise ToolError(f"accounts.{key} must be one of {', '.join(allowed)}")
    return {"show": entry["show"], "chip": flag(entry["chip"], "accounts.chip"), "view": entry["view"], "span": entry["span"]}


def usage_setting(raw: object) -> dict:
    """Args:
        raw: {"chart", "unit"}: chart "table", "bars", "pie" or "timeline"
            above the Usage table and unit "tokens" or "dollars" of its
            values (requirement 120).
    """
    entry = section(raw, "usage", tuple(SETTINGS["usage"]))
    picks = {"chart": USAGE_CHARTS, "unit": USAGE_UNITS}
    for key, allowed in picks.items():
        if not isinstance(entry[key], str) or entry[key] not in allowed:
            raise ToolError(f"usage.{key} must be one of {', '.join(allowed)}")
    return {"chart": entry["chart"], "unit": entry["unit"]}


def rates_setting(raw: object) -> dict:
    entry = section(raw, "rates", tuple(SETTINGS["rates"]))
    low, high = RATE_CHIP
    metrics = entry["metrics"]
    if not isinstance(entry["period"], str) or entry["period"] not in PERIOD_NAMES:
        raise ToolError(f"rates.period must be one of {', '.join(PERIOD_NAMES)}")
    if not distinct_of(metrics, METRICS) or not low <= len(metrics) <= high:
        raise ToolError(f"rates.metrics must list {low} to {high} distinct of {', '.join(METRICS)}")
    return {"period": entry["period"], "metrics": list(metrics)}


def one_word(value: object, name: str, words: tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in words:
        raise ToolError(f"{name} must be one of {', '.join(words)}")
    return value


def valid_settings(raw: object) -> dict:
    data = section(raw, "settings", tuple(SETTINGS))
    colors = section(data["colors"], "colors", tuple(SETTINGS["colors"]))
    music = section(data["music"], "music", ("on", "volume"))
    if not isinstance(data["streams"], list) or len(data["streams"]) > STREAMS_LIMIT:
        raise ToolError(f"streams must be a list of at most {STREAMS_LIMIT} entries")
    return {
        "latitude": number_in(data["latitude"], "latitude", -90.0, 90.0),
        "longitude": number_in(data["longitude"], "longitude", -180.0, 180.0),
        "theme": one_word(data["theme"], "theme", THEMES),
        "colors": {key: color(colors[key], f"colors.{key}") for key in SETTINGS["colors"]},
        "music": {"on": flag(music["on"], "music.on"), "volume": number_in(music["volume"], "music.volume", 0.0, 1.0)},
        "channels": channels_setting(data["channels"]),
        "streams": [stream_entry(entry, index) for index, entry in enumerate(data["streams"])],
        "speech": speech_setting(data["speech"]),
        "morse": morse_setting(data["morse"]),
        "space": space_setting(data["space"]),
        "estimation": one_word(data["estimation"], "estimation", ESTIMATIONS),
        "trend": trend_setting(data["trend"]),
        "bubbles": flag(data["bubbles"], "bubbles"),
        "rates": rates_setting(data["rates"]),
        "undo": undo_setting(data["undo"]),
        "forget": forget_setting(data["forget"]),
        "popups": popups_setting(data["popups"]),
        "agents": agents_setting(data["agents"]),
        "forecast": flag(data["forecast"], "forecast"),
        "accounts": accounts_setting(data["accounts"]),
        "usage": usage_setting(data["usage"]),
        "match": match_setting(data["match"]),
        "hook": hook_setting(data["hook"]),
        "bookmarks": bookmarks_setting(data["bookmarks"]),
        "github": github_setting(data["github"]),
        "skips": skips_setting(data["skips"]),
        "blocking_labels": blocking_setting(data["blocking_labels"]),
        "board": board_setting(data["board"]),
        "openproject": openproject_setting(data["openproject"], BOARD_COLUMNS),
        "review": review_setting(data["review"]),
        "feedback": feedback_setting(data["feedback"]),
        "models": model_setting(data["models"]),
        "diffs": diffs_setting(data["diffs"]),
        "sso": sso_setting(data["sso"]),
        "readonly": readonly_setting(data["readonly"]),
        "routing": routing_setting(data["routing"]),
        "wip": wip_setting(data["wip"]),
        "pages": pages_setting(data["pages"]),
        "task_boards": task_boards_setting(data["task_boards"]),
    }


def completed(raw: object, saved: dict) -> object:
    """Returns:
        raw with the saved value of each LATE section it names none of, as a
        page loaded before the rates chip or the Morse speed existed sends
        it, and columns_dropped(); anything else unchanged.
    """
    return {**{key: saved[key] for key in LATE if key not in raw}, **columns_dropped(raw)} if isinstance(raw, dict) else raw


def radio_moved(stored: object) -> object:
    """Returns:
        The stored settings without the tones, the squelch and the read-aloud
        filters, which each browser keeps for itself since requirement 004;
        a speech section left empty is dropped so the default threshold
        fills it.
    """
    if not isinstance(stored, dict):
        return stored
    kept = {key: value for key, value in stored.items() if key not in RADIO_MOVED}
    speech = stored.get("speech")
    if not isinstance(speech, dict):
        return kept
    rest = {key: value for key, value in speech.items() if key not in SPEECH_MOVED}
    others = {key: value for key, value in kept.items() if key != "speech"}
    return {**others, "speech": rest} if rest else others


def notify_moved(stored: object) -> object:
    """Returns:
        The stored settings with the old notify flag as the browser channel
        and every other channel on; stored channels win over the flag.
    """
    if not isinstance(stored, dict) or "notify" not in stored:
        return stored
    kept = {key: value for key, value in stored.items() if key != "notify"}
    return {"channels": {**CHANNELS, "browser": stored["notify"]}, **kept}


def columns_dropped(stored: object) -> object:
    """Returns:
        The stored settings without board.columns: the cards decide which
        columns stand since requirement 480.
    """
    board = stored.get("board") if isinstance(stored, dict) else None
    if not isinstance(board, dict) or "columns" not in board:
        return stored
    return {**stored, "board": {key: value for key, value in board.items() if key != "columns"}}


def migrated(stored: object) -> object:
    """Returns:
        The stored settings in the current shape: the radio set moved to the browser, the models purposes and the
        board columns dropped (purposes_dropped(), columns_dropped()), the models the hub had filled in itself unset
        (defaults_dropped()), a stream saved before redirect resolution with via []: it may have been
        saved without the passkey, so the hub never dials it unsigned; re-adding it with the passkey resolves its
        redirects.
    """
    stored = columns_dropped(defaults_dropped(purposes_dropped(notify_moved(radio_moved(stored)))))
    streams = stored.get("streams") if isinstance(stored, dict) else None
    if not isinstance(streams, list):
        return stored
    return {**stored, "streams": [{**stream, "via": []} if isinstance(stream, dict) and "via" not in stream else stream for stream in streams]}


class Settings(SettingsFile):
    def __init__(self, file: Path) -> None:
        super().__init__(file)
        stored = migrated(read_json(file))
        try:
            self.current = valid_settings({**SETTINGS, **stored} if isinstance(stored, dict) else stored)
        except ToolError:
            self.current = valid_settings(SETTINGS)

    def get(self) -> dict:
        with self.lock:
            return copy.deepcopy(self.reread())

    def undo(self) -> float:
        with self.lock:
            return float(self.current["undo"])

    def put(self, raw: object, expected: dict) -> dict:
        """Args:
            raw: the settings to save.
            expected: the settings the save was judged against, as
                unchanged() takes them.
        """
        settings = valid_settings(raw)
        with self.lock:
            self.unchanged(expected)
            self.write(settings)
            self.current = settings
            return copy.deepcopy(settings)
