from __future__ import annotations

import copy
import re
from pathlib import Path
from urllib.parse import urlsplit

from .batches import UNDO
from .diffmodes import DEFAULTS as DIFF_DEFAULTS
from .diffmodes import diffs_setting
from .errors import ToolError
from .fields import FIELDS, LINE, NAME_LIMIT, expect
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
from .modelmap import model_setting
from .oidc import DEFAULTS as SSO_DEFAULTS
from .oidc import sso_setting
from .openproject import DEFAULTS as OPENPROJECT_DEFAULTS
from .openproject import openproject_setting
from .rates import METRICS, PERIOD_NAMES
from .readonly import DEFAULTS as READONLY_DEFAULTS
from .readonly import readonly_setting
from .records import read_json
from .reviewmodels import DEFAULTS as REVIEW_DEFAULTS
from .reviewmodels import review_setting
from .routing import DEFAULTS as ROUTING_DEFAULTS
from .routing import purposes_dropped, routing_setting
from .speechgate import ALWAYS
from .wiplimit import DEFAULTS as WIP_DEFAULTS
from .wiplimit import wip_setting

THEMES = ("sky", "light", "dark", "custom")
ESTIMATIONS = ("none", "points")
TRENDS = ("off", "regression", "velocity")
TREND_DAYS = (1, 365)
THRESHOLDS = tuple(range(0, ALWAYS + 1, 10))
WPM = (5, 40)
LATE = ("rates", "morse", "undo", "popups", "agents", "forecast", "accounts", "usage", "match", "hook", "bookmarks", "github", "skips", "blocking_labels", "board", "openproject", "review", "forget", "feedback", "models", "diffs", "sso", "readonly", "routing", "wip")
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
AGENT_SWITCHES = ("sound", "aloud", "bubbles")
AGENTS_LIMIT = 200
UNDO_RANGE = (0, 60)
MATCH_REFRESH = (1, 60)
FORGET = 600
FORGET_RANGE = (60, 3600)
HOOK_WAIT = (1, 60)
POPUP_SOURCES = ("resources", "mayday", "dream")
POPUP_UNTIL = 4102444800
NOTIFY = "notify.json"
FEEDBACK = "feedback.json"
FEEDBACK_CHANNELS = ("call", "post", "off")
FEEDBACK_CONTENTS = ("code", "note", "full")
FEEDBACK_DEFAULTS = {"success": {"channel": "post", "content": "code"}, "failure": {"channel": "call", "content": "code"}, "cancel": {"channel": "call", "content": "code"}}
RADIO_MOVED = ("sounds", "squelch")
SPEECH_MOVED = ("on", "classes", "muted")
COLOR = re.compile(r"#[0-9a-f]{6}")
CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
MIDNIGHT = "24:00"
STREAMS_LIMIT = 20
STREAM_URL = re.compile(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&()*+,;=%-]{1,2040}")
HOSTNAME = re.compile(r"(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*")
VIA = re.compile(r"https://(?P<wild>\*\.)?(?P<host>[a-z0-9.-]{1,253})(?::(?P<port>[1-9][0-9]{0,4}))?")
VIA_LIMIT = 8
DEFAULT_PORTS = {"http": 80, "https": 443}
SETTINGS = {
    "latitude": 0.0,
    "longitude": 0.0,
    "theme": "sky",
    "colors": {"top": "#0b1020", "bottom": "#2b3a67", "accent": "#8fadff"},
    "music": {"on": False, "volume": 0.4},
    "channels": {"browser": True, "sounds": True, "aloud": True, "title": True},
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
    "board": {"columns": list(BOARD_COLUMNS), "lanes": "priority"},
    "openproject": OPENPROJECT_DEFAULTS,
    "review": REVIEW_DEFAULTS,
    "feedback": FEEDBACK_DEFAULTS,
    "models": MODEL_DEFAULTS,
    "diffs": DIFF_DEFAULTS,
    "sso": SSO_DEFAULTS,
    "readonly": READONLY_DEFAULTS,
    "routing": ROUTING_DEFAULTS,
    "wip": WIP_DEFAULTS,
}
RATE_CHIP = (2, 9)
SPACE_AXES = ("none", "time", "spawn")
SPACE_LIMITS = {
    "graph": {"yaw": (-180.0, 180.0), "pitch": (-90.0, 90.0), "zoom": (0.25, 4.0), "pan_x": (-2000.0, 2000.0), "pan_y": (-2000.0, 2000.0)},
    "sky": {"azimuth": (0.0, 360.0), "altitude": (-30.0, 85.0), "fov": (20.0, 240.0)},
}


def section(value: object, name: str, keys: tuple[str, ...]) -> dict:
    if not isinstance(value, dict):
        raise ToolError(f"{name} must be an object")
    try:
        expect(value, keys)
    except ToolError as error:
        raise ToolError(f"{name}: {error}") from None
    return value


def number_in(value: object, name: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
        raise ToolError(f"{name} must be a number from {low} to {high}")
    return float(value)


def flag(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise ToolError(f"{name} must be true or false")
    return value


def color(value: object, name: str) -> str:
    if not isinstance(value, str) or not COLOR.fullmatch(value):
        raise ToolError(f"{name} must be a colour like #1a2b3c")
    return value


def stream_origin(url: object) -> str:
    if not isinstance(url, str) or not STREAM_URL.fullmatch(url):
        raise ToolError("a stream url must be an http or https URL without spaces or quotes")
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        raise ToolError("a stream url needs a valid port") from None
    host = parts.hostname or ""
    if parts.username is not None or parts.password is not None or not HOSTNAME.fullmatch(host):
        raise ToolError("a stream url needs a plain host name and no user info")
    return f"{parts.scheme}://{host}" if port in (None, DEFAULT_PORTS[parts.scheme]) else f"{parts.scheme}://{host}:{port}"


def via_origin(value: object, name: str) -> str:
    found = VIA.fullmatch(value) if isinstance(value, str) else None
    host = found is not None and HOSTNAME.fullmatch(found["host"]) is not None and (found["wild"] is None or "." in found["host"])
    port = found is not None and (found["port"] is None or (found["port"] != "443" and int(found["port"]) <= 65535))
    if not (host and port):
        raise ToolError(f"{name} must hold https origins like https://cdn.example or https://*.cdn.example, without the default port")
    return value


def via_list(value: object, name: str) -> list[str]:
    if not isinstance(value, list) or len(value) > VIA_LIMIT or len(set(map(str, value))) != len(value):
        raise ToolError(f"{name} must list at most {VIA_LIMIT} distinct origins")
    return [via_origin(origin, name) for origin in value]


def clock_minutes(value: object, name: str, end: bool) -> int:
    if end and value == MIDNIGHT:
        return 24 * 60
    if not isinstance(value, str) or not CLOCK.fullmatch(value):
        raise ToolError(f"{name} must be a time like 07:30")
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def stream_fields(raw: object, name: str) -> dict:
    """Returns:
        The stream's fields with their names checked and its via valid; a
        missing via and None both mean not resolved yet.
    """
    entry = section({"via": None, **raw} if isinstance(raw, dict) else raw, name, ("name", "url", "from", "to", "days", "on", "via"))
    return {**entry, "via": None if entry["via"] is None else via_list(entry["via"], f"{name}.via")}


def stream_entry(raw: object, index: int) -> dict:
    name = f"streams[{index}]"
    entry = stream_fields(raw, name)
    label, days = entry["name"], entry["days"]
    if not isinstance(label, str) or not FIELDS["label"][0].fullmatch(label):
        raise ToolError(f"{name}.name must be one line of 1 to {NAME_LIMIT} characters")
    stream_origin(entry["url"])
    if clock_minutes(entry["from"], f"{name}.from", False) == clock_minutes(entry["to"], f"{name}.to", True):
        raise ToolError(f"{name} must end at another time than it starts")
    if not isinstance(days, list) or not days or len(set(map(str, days))) != len(days) or any(isinstance(day, bool) or not isinstance(day, int) or not 0 <= day <= 6 for day in days):
        raise ToolError(f"{name}.days must list distinct weekdays from 0 (Monday) to 6 (Sunday)")
    return {
        "name": label, "url": entry["url"], "from": entry["from"], "to": entry["to"], "days": sorted(days), "on": flag(entry["on"], f"{name}.on"),
        "via": entry["via"],
    }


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
        raw: {"columns", "lanes"} of the Tasks board (requirement 127):
            columns 1 to all of BOARD_COLUMNS, distinct, kept in that
            order; lanes one of BOARD_LANES.
    """
    entry = section(raw, "board", tuple(SETTINGS["board"]))
    columns = entry["columns"]
    if not isinstance(columns, list) or not columns or len(set(map(str, columns))) != len(columns) or not all(isinstance(column, str) and column in BOARD_COLUMNS for column in columns):
        raise ToolError(f"board.columns must list 1 to {len(BOARD_COLUMNS)} distinct of {', '.join(BOARD_COLUMNS)}")
    if not isinstance(entry["lanes"], str) or entry["lanes"] not in BOARD_LANES:
        raise ToolError(f"board.lanes must be one of {', '.join(BOARD_LANES)}")
    return {"columns": [column for column in BOARD_COLUMNS if column in columns], "lanes": entry["lanes"]}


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


def feedback_setting(raw: object) -> dict:
    """Returns:
        Per outcome of FEEDBACK_DEFAULTS its channel and content (205).
    """
    data = section(raw, "feedback", tuple(FEEDBACK_DEFAULTS))
    chosen = {}
    for outcome in FEEDBACK_DEFAULTS:
        entry = section(data[outcome], f"feedback.{outcome}", ("channel", "content"))
        if entry["channel"] not in FEEDBACK_CHANNELS or entry["content"] not in FEEDBACK_CONTENTS:
            raise ToolError(f"feedback.{outcome} takes a channel of {', '.join(FEEDBACK_CHANNELS)} and a content of {', '.join(FEEDBACK_CONTENTS)}")
        chosen[outcome] = {"channel": entry["channel"], "content": entry["content"]}
    return chosen


def popups_setting(raw: object) -> dict:
    data = section(raw, "popups", POPUP_SOURCES)
    popups = {}
    for source in POPUP_SOURCES:
        entry = section(data[source], f"popups.{source}", ("on", "until"))
        until = entry["until"]
        if isinstance(until, bool) or not isinstance(until, int) or not 0 <= until <= POPUP_UNTIL:
            raise ToolError(f"popups.{source}.until must be whole epoch seconds from 0 to {POPUP_UNTIL}")
        popups[source] = {"on": flag(entry["on"], f"popups.{source}.on"), "until": until}
    return popups


def agents_setting(raw: object) -> dict:
    """Returns:
        Each agent key with its sound, aloud and bubbles switches; an entry
        with all three on is dropped, since on is what an absent agent gets.
    """
    if not isinstance(raw, dict) or len(raw) > AGENTS_LIMIT:
        raise ToolError(f"agents must be an object of at most {AGENTS_LIMIT} agents")
    agents = {}
    for key, entry in raw.items():
        if not 0 < len(key) <= NAME_LIMIT:
            raise ToolError(f"agents keys must be 1 to {NAME_LIMIT} characters")
        switches = section(entry, f"agents.{key}", AGENT_SWITCHES)
        kept = {name: flag(switches[name], f"agents.{key}.{name}") for name in AGENT_SWITCHES}
        if not all(kept.values()):
            agents[key] = kept
    return agents


def rates_setting(raw: object) -> dict:
    entry = section(raw, "rates", tuple(SETTINGS["rates"]))
    low, high = RATE_CHIP
    metrics = entry["metrics"]
    if not isinstance(entry["period"], str) or entry["period"] not in PERIOD_NAMES:
        raise ToolError(f"rates.period must be one of {', '.join(PERIOD_NAMES)}")
    if not isinstance(metrics, list) or not low <= len(metrics) <= high or not all(isinstance(metric, str) and metric in METRICS for metric in metrics) or len(set(metrics)) != len(metrics):
        raise ToolError(f"rates.metrics must list {low} to {high} distinct of {', '.join(METRICS)}")
    return {"period": entry["period"], "metrics": list(metrics)}


def valid_settings(raw: object) -> dict:
    data = section(raw, "settings", tuple(SETTINGS))
    colors = section(data["colors"], "colors", tuple(SETTINGS["colors"]))
    music = section(data["music"], "music", ("on", "volume"))
    if not isinstance(data["theme"], str) or data["theme"] not in THEMES:
        raise ToolError(f"theme must be one of {', '.join(THEMES)}")
    if not isinstance(data["streams"], list) or len(data["streams"]) > STREAMS_LIMIT:
        raise ToolError(f"streams must be a list of at most {STREAMS_LIMIT} entries")
    if not isinstance(data["estimation"], str) or data["estimation"] not in ESTIMATIONS:
        raise ToolError(f"estimation must be one of {', '.join(ESTIMATIONS)}")
    return {
        "latitude": number_in(data["latitude"], "latitude", -90.0, 90.0),
        "longitude": number_in(data["longitude"], "longitude", -180.0, 180.0),
        "theme": data["theme"],
        "colors": {key: color(colors[key], f"colors.{key}") for key in SETTINGS["colors"]},
        "music": {"on": flag(music["on"], "music.on"), "volume": number_in(music["volume"], "music.volume", 0.0, 1.0)},
        "channels": channels_setting(data["channels"]),
        "streams": [stream_entry(entry, index) for index, entry in enumerate(data["streams"])],
        "speech": speech_setting(data["speech"]),
        "morse": morse_setting(data["morse"]),
        "space": space_setting(data["space"]),
        "estimation": data["estimation"],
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
    }


def completed(raw: object, saved: dict) -> object:
    """Returns:
        raw with the saved value of each LATE section it names none of, as a
        page loaded before the rates chip or the Morse speed existed sends
        it; anything else unchanged.
    """
    return {**{key: saved[key] for key in LATE if key not in raw}, **raw} if isinstance(raw, dict) else raw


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


def channels_setting(raw: object) -> dict:
    entry = section(raw, "channels", tuple(SETTINGS["channels"]))
    return {name: flag(entry[name], f"channels.{name}") for name in SETTINGS["channels"]}


def notify_moved(stored: object) -> object:
    """Returns:
        The stored settings with the old notify flag as the browser channel
        and every other channel on; stored channels win over the flag.
    """
    if not isinstance(stored, dict) or "notify" not in stored:
        return stored
    kept = {key: value for key, value in stored.items() if key != "notify"}
    return {"channels": {**SETTINGS["channels"], "browser": stored["notify"]}, **kept}


def migrated(stored: object) -> object:
    """Returns:
        The stored settings in the current shape: the radio set moved to the browser, the models purposes
        dropped (purposes_dropped()), a stream saved before redirect resolution with via []: it may have been
        saved without the passkey, so the hub never dials it unsigned; re-adding it with the passkey resolves its
        redirects.
    """
    stored = purposes_dropped(notify_moved(radio_moved(stored)))
    streams = stored.get("streams") if isinstance(stored, dict) else None
    if not isinstance(streams, list):
        return stored
    return {**stored, "streams": [{**stream, "via": []} if isinstance(stream, dict) and "via" not in stream else stream for stream in streams]}


def station_origins(settings: dict) -> list[str]:
    return sorted({stream_origin(stream["url"]) for stream in settings["streams"]})


def media_origins(settings: dict) -> list[str]:
    return sorted({*station_origins(settings), *(origin for stream in settings["streams"] for origin in stream["via"] or ())})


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
