from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable

from . import lastrun
from .agentlife import Signs, lived, newest
from .agentmode import mode_view
from .asking import ask_row, decision_row
from .assisting import shown_output
from .choosing import decision_status
from .council import (
    MAYDAY_ACTIVE,
    NEWS,
    agent,
    grants,
    night_mode,
    night_parts,
    read_claims,
    sessions,
    silence_of,
)
from .crons import queue_entries
from .denying import recent_reasons
from .engines import pitch_of, sound_of
from .errors import ToolError
from .events import KINDS, VIEWS
from .fields import decode, instant, single
from .frozen import derived
from .github import GITHUB
from .graph import Scene, graph
from .handedits import based
from .harbour_mail import mail_rows
from .hookhealth import hooks_down
from .jobs import open_of, queue_waits
from .listenbeat import deaf_agents
from .messaging import message_row
from .needsyou import needs_rows
from .orbits import TRACK_STEPS, Sampling, track
from .phrasing import phrase_parts
from .presence import Reading, beats, presence, read_snapshot
from .queue_order import grant_order, live_ids
from .queuewaits import with_waits
from .receipts import inline, read_of
from .records import epoch, iso_epoch, write_atomic
from .register import (
    REGISTER,
    current_order,
    current_stored,
    migration,
    operator_rows,
    read_register,
    renamed,
)
from .reviewing import WITHDRAWN_SHOWN, review_row, withdrawn, withdrawn_rows
from .rules import renewal
from .running import runner_down, running_jobs
from .settings import (
    FEEDBACK,
    NOTIFY,
    completed,
    media_origins,
    station_origins,
    valid_settings,
)
from .sharedrows import message_window, read_rows, timed
from .signed import limits, signing, verifier
from .skill_scripts import RASCI
from .tasks import queue_chain, queue_line, task_edges, task_rows
from .wakegap import unreachable

RADIO_WINDOW = 86400
JOBS_SHOWN = 20
ACTIVE = 900
INDEX_CSP = (
    "default-src 'none'; script-src 'nonce-{0}'; style-src 'nonce-{0}'; connect-src 'self'; media-src {1}; img-src blob:; frame-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
ENCODER_CSP = (
    "sandbox allow-scripts; default-src 'none'; script-src 'nonce-{0}' 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'none'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
)


def named_claims(claims: list[dict], snapshot: dict[str, dict]) -> list[dict]:
    """Returns:
        claims, each with "now": the current name of its session from the
        host's session snapshot, else its claim name; a claim keeps the
        name its session had when it claimed, which a rename leaves behind.
    """
    return [{**claim, "now": agent((snapshot.get(claim["session"]) or {}).get("name")) or claim["agent"]} for claim in claims]


def in_claude(lapsed: list[dict], waits: Callable[[dict], bool]) -> int:
    """Args:
        waits: whether Match shows a card for an item (Matching.waits()).

    Returns:
        How many of the lapsed cards on Match only their dialog in Claude
        answers.
    """
    return sum(1 for item in lapsed if item.get("claude") and waits(item))


def first_ts(rows: list[dict]) -> float | None:
    return min((ts for ts, _ in timed(rows)), default=None)


def within(inlined: dict[float, dict], window: tuple[float, float]) -> dict[float, dict]:
    return {ts: entry for ts, entry in inlined.items() if window[0] <= ts <= window[1]}


def badges(cards: int, claims: list[dict], jobs: list[dict], now: float) -> dict[str, int]:
    return {
        "tasks": cards,
        "agents": len({claim["agent"] for claim in claims if claim["beat"] is not None and claim["beat"] >= now - ACTIVE}),
        "artifacts": len(open_of(jobs)),
    }


class View:
    def row_waits(self, jobs: list[dict], now: float) -> dict[str, dict]:
        """Args:
            jobs: one read of the hub jobs.

        Returns:
            queue_waits() of the live queue entries in queue.py's order, read
            through queue_order (cached, ORDER_SECONDS), which the row view
            shows as the queue position of a running hub row (requirement
            279); none while no hub job runs, so no queue is read then.
        """
        if not any(job["status"] == "running" for job in open_of(jobs)):
            return {}
        return queue_waits(self.queue_order.get(live_ids(queue_entries(self.council, self.history.rows)), now))

    def span(self, query: dict[str, list[str]], now: float) -> tuple[float, float]:
        end = instant(query, "to")
        end = now if end is None else min(end, now)
        begin = instant(query, "from")
        begin = end - RADIO_WINDOW if begin is None else begin
        if begin > end:
            raise ToolError("from must not lie after to")
        return begin, end

    def window(self, query: dict[str, list[str]]) -> bytes:
        """Returns:
            The encoded state of the window; a live window, one without
            `to`, is shared with every poll whose `from` falls into the same
            live_state slot.
        """
        sampled = single(query, "track")
        if sampled not in (None, "1"):
            raise ToolError("track must be 1 or left out")
        self.tree.beat()
        if "to" in query:
            return json.dumps(self.built(query, sampled)).encode()
        begin, _ = self.span(query, time.time())
        key = (sampled, None if "from" not in query else self.live_state.slot(begin))
        return self.live_state.encoded(key, lambda: self.built(query, sampled))

    def built(self, query: dict[str, list[str]], sampled: str | None) -> dict:
        now = time.time()
        begin, end = self.span(query, now)
        self.sweep_sealed()
        return self.state(begin, end, now, TRACK_STEPS if sampled else 0)

    def inlined(self, news: list[dict], window: tuple[float, float], now: float) -> dict[float, dict]:
        """Returns:
            inline() of the rows; empty when it fails, so the state builds
            without readers.
        """
        return self.readers(news, window, now) or {}

    def readers(self, news: list[dict], window: tuple[float, float], now: float) -> dict[float, dict] | None:
        """Returns:
            inline() of the rows, None when it fails.
        """
        try:
            return inline(self.scripts.skills, self.council, self.receipt_names, self.receipt_reads, self.agent_sessions, news, window, now)
        except Exception:  # noqa: BLE001
            return None

    def inlined_twice(self, news: list[dict], window: tuple[float, float], now: float) -> tuple[dict[float, dict], dict[float, dict]]:
        """Returns:
            inlined() of window and of the last RADIO_WINDOW before now, from
            one pass over both while they meet, as they do on every page but
            one that looks further back. When that pass fails each window
            gets its own, so a row only one of them holds fails that one.
        """
        day = (now - RADIO_WINDOW, now)
        both = self.readers(news, (min(window[0], day[0]), max(window[1], now)), now) if window[1] >= day[0] else None
        if both is None:
            return self.inlined(news, window, now), self.inlined(news, day, now)
        return within(both, window), within(both, day)

    def first(self, news: list[dict], history: list[dict], claims: list[dict], now: float) -> float:
        moments = [derived(news, first_ts)] + [epoch(row.get("start")) for row in history]
        moments += [iso_epoch(claim["since"]) for claim in claims] + [self.transcripts.first()]
        moments += [ledger.earliest() for ledger in (self.reviews, self.asks, self.decisions, self.messages)]
        return min([now, *(moment for moment in moments if moment is not None)])

    def pin_names(self, now: float) -> None:
        """Writes the session id beside every name-only worker, party and
        stored agent that resolves (migration(), `rasci.py agents pin`), and
        prints the names that resolve to no session whenever they change;
        those stay unchanged. hub.pinning() runs it, never the state build,
        so a read of the state writes no store.
        """
        claims = read_claims(self.council)
        directory = self.directory(claims, read_rows(self.council / NEWS), now)
        pins, unresolved = migration(read_register(self.council / REGISTER), self.council, directory, now)
        if pins:
            run = self.scripts.run(RASCI, ["agents", "pin", json.dumps(pins, sort_keys=True)])
            if run["code"] != 0:
                print(f"agents pin failed: {run['stderr']}", file=sys.stderr, flush=True)
        if unresolved != self.names.unresolved:
            self.names.unresolved = unresolved
            print(f"names without a session, left unchanged: {', '.join(unresolved) or '-'}", file=sys.stderr, flush=True)

    def state(self, begin: float, end: float, now: float, steps: int) -> dict:
        register = read_register(self.council / REGISTER)
        news = read_rows(self.council / NEWS)
        history = self.history.rows()
        claims = read_claims(self.council)
        names = sessions(claims)
        directory = self.directory(claims, news, now)
        tasks = renamed(register, directory, now)
        radio = []
        inlined, daily = self.inlined_twice(news, (begin, end), now)
        for row in message_window(news, begin, end):
            source = directory.key(row["from"], row["ts"])
            targets = [directory.key(name, row["ts"]) for name in row["to"]]
            called = [directory.at(key, row["ts"]) or name for key, name in zip(targets, row["to"], strict=True)]
            speaker = directory.at(source, row["ts"]) or row["from"]
            word, rest = phrase_parts(row["class"], speaker, called, row["text"])
            spoken = {"word": word, "rest": rest, "voice": self.speech.voice_of(source), "pitch": pitch_of(source), **sound_of(source), "speaker": speaker, "called": called}
            read = read_of(inlined, row["ts"])
            radio.append({**row, **directory.reached(row), "source": source, "targets": targets, "now": directory.now(source), **spoken, **read})
        grant_rows = [{**grant, "target": directory.key(grant["to"], grant["ts"])} for grant in grants(history, (begin, end), claims, tasks)]
        self.watch.see(register, now)
        drawn = graph(Scene(radio=radio, grant_rows=grant_rows, tasks=tasks, claims=claims, span=(begin, end), directory=directory))
        first = self.first(news, history, claims, now)
        drawn["track"] = track(Sampling(nodes=drawn["nodes"], radio=radio, tasks=tasks, claims=claims, span=(min(max(begin, first), end), end), directory=directory, steps=steps))
        people = {node["id"]: {"name": node["label"], "now": directory.now(node["id"]) or node["label"], "names": node["names"]} for node in drawn["nodes"] if node["kind"] != "subagent"}
        settings = self.settings.get()
        self.ask_lanes()
        queue = queue_entries(self.council, self.history.rows)
        queue_jobs = self.queue_order.get(live_ids(queue), now)
        order = current_stored(self.council, directory, now)
        ordered = current_order(tasks, claims, self.council, directory, now)
        rows = task_rows(tasks, queue, self.tree.get())
        chain = grant_order(queue_chain(queue, tasks, order), queue_jobs)
        stored = self.messages.rows()
        snapshot = read_snapshot(self.agent_sessions, now)
        signs = Signs(beats(snapshot, claims), news, self.asks.rows(), self.decisions.rows(), self.reviews.rows(), queue, self.watch.listed())
        drawn["nodes"] = lived(drawn["nodes"], newest(signs, directory), directory, end)
        jobs = self.jobs.rows()
        inbox = self.inbox_of(jobs, now, register, directory)
        decide, cli = self.match_open(inbox)
        lapsed = self.lapsed_items(now, directory)
        claude = in_claude(lapsed, self.waits)
        return {
            "page": self.bundles.js.name,
            "settings": settings,
            "stopped": lastrun.read(self.settings.file.parent / lastrun.NOTICE),
            "schedules": self.schedule_settings.view(),
            "media": media_origins(settings),
            "speech": {**self.speech.describe(), "gate": self.speech_gate.state()},
            "people": people,
            "renamed": directory.renamed(),
            "humans": self.human_view(),
            "inbox": inbox,
            "lapsed": lapsed,
            "badges": badges(decide + cli + claude, claims, jobs, now),
            "tasks_cli": cli,
            "tasks_claude": claude,
            "pending": self.batches.listed(),
            "rules": self.rule_rows(now),
            "approvers": self.keys(),
            "jobs": [{**{key: value for key, value in job.items() if key != "proof"}, "output": shown_output(job["output"])} for job in jobs[-JOBS_SHOWN:]],
            "views": VIEWS,
            "kinds": dict(KINDS),
            "llm": self.model.enabled(),
            "now": now,
            "since": begin,
            "until": end,
            "first": first,
            "alarm_since": end - MAYDAY_ACTIVE,
            "reviews": [row for row in map(review_row, self.reviews.pending()) if row["created_ts"] <= end],
            "withdrawn": withdrawn_rows([*derived(self.reviews.rows(), withdrawn), *self.taken_back()], end - WITHDRAWN_SHOWN, end),
            "asks": [ask_row(ask, names) for ask in self.asks.waiting(now) if ask["expires"] > now and ask["created_ts"] <= end],
            "decisions": [decision_row(decision) for decision in self.decisions.waiting(now) if decision_status(decision, now) == "pending" and decision["created_ts"] <= end],
            "messages": [{**message_row(message), "to_now": directory.addressed(message), **read_of(inlined, epoch(message.get("relay_ts")))} for message in stored if begin <= message["created_ts"] <= end],
            "reasons": derived(stored, recent_reasons),
            "operator": operator_rows(tasks),
            "tasks": rows,
            "task_edges": task_edges(rows, chain),
            "queue_line": queue_line(chain, queue),
            "queue_jobs": with_waits(queue_jobs, self.council, self.kept / GITHUB),
            "flow_today": self.flow_today(now),
            "agent_order": ordered,
            "radio": radio,
            "claims": named_claims(claims, snapshot),
            "grants": grant_rows,
            "mail": mail_rows(message_window(news, now - RADIO_WINDOW, now), daily, directory),
            "night": night_mode(self.council),
            "night_parts": night_parts(self.council),
            "presence": presence(Reading(sessions=snapshot, parts=night_parts(self.council), mode=night_mode(self.council), claims=claims, news=news, now=now)),
            "beats": beats(snapshot, claims),
            "runner": running_jobs(self.runner_markers, jobs),
            "runner_down": runner_down(open_of(jobs), self.runner_seen.at, now),
            "needs_you": needs_rows(open_of(jobs)),
            "leaks": self.leak_view(),
            "cloud": self.cloud_view(),
            "hooks_down": hooks_down(snapshot, self.hook_seen, now),
            "agent_modes": mode_view(snapshot, self.hook_seen, now),
            "belts": self.belts_shown(entry["now"] for entry in people.values()),
            "agent_belts": self.agent_belt_views([*(entry["now"] for entry in people.values()), *ordered]),
            "deaf": deaf_agents(self.scripts.skills, self.council, snapshot, now),
            "unreachable": unreachable(self.council, now),
            "signing": self.signing_view(),
            "silence": silence_of(self.council, now),
            "graph": drawn,
        }

    def rule_rows(self, now: float) -> list[dict]:
        """Returns:
            The stored rules without their proof, each with signed, targeted
            (whether its signed payload names agents, which a rule signed
            before targeting does not), the matched and of of rule_counts()
            and renewal: for an ask rule of the glob scope form that
            rule_scopes.renewed() can type, the scope and expiry of the rule
            that means the same and never expires (261); None otherwise.
        """
        stored = self.rules.listed()
        counts = self.rule_counts(stored, now)
        return [{**{key: value for key, value in rule.items() if key != "proof"}, "signed": rule.get("proof") is not None, "targeted": signing.TARGET in (rule.get("proof") or {}).get("payload", {}), **counts[rule["id"]], "renewal": renewal(rule)} for rule in stored]

    def signed_changes(self, settings: dict, saved: dict) -> list[dict]:
        """Args:
            settings: valid settings the page wants to save.
            saved: the settings saved now.

        Returns:
            The items the operator's passkey signs for this save: the station
            origins and the new urls when the settings name a stream url the
            saved ones do not, and the speech threshold when it differs from
            the saved one, since the hub's speech gate enforces it, and the
            desktop popups when they differ, since muting one silences an
            alarm outside the page, and the SSO issuer, client and scopes
            when they differ, since they decide who signs in (228); the
            passkey signs that item whatever the signing switch says, and its
            proof is kept beside the settings (sso_config()); and the
            routing setting when it differs, since it picks the model, effort
            and mode of every spawn (332), and the subagent WIP limit when it
            differs, since it caps every session's spawns (329), and the
            never-diff list (diffs.never) when it differs, since the files
            it lists show no patch on any card, and the days a card page
            stays when they are fewer than before, since pages leave for it
            (477); the other diffs keys and more days go unsigned. The hub dials no url before it is signed, and resolves
            its redirect targets only after the signature.
        """
        urls = sorted({stream["url"] for stream in settings["streams"]} - {stream["url"] for stream in saved["streams"]})
        threshold = settings["speech"]["threshold"]
        streams = [signing.stream_item(station_origins(settings), urls)] if urls else []
        speech = [signing.threshold_item(threshold)] if threshold != saved["speech"]["threshold"] else []
        whole = (("popups", signing.popups_item), ("sso", signing.sso_item), ("routing", signing.routing_item), ("wip", signing.wip_item))
        changed = [item_of(settings[name]) for name, item_of in whole if settings[name] != saved[name]]
        never = [signing.never_item(settings["diffs"]["never"])] if settings["diffs"]["never"] != saved["diffs"]["never"] else []
        pages = [signing.pages_item(settings["pages"])] if settings["pages"]["days"] < saved["pages"]["days"] else []
        return streams + speech + changed + never + pages

    def resolved(self, settings: dict, saved: dict) -> tuple[dict, list[str]]:
        """Args:
            settings: valid settings whose new stream urls the operator
                signed in this request.
            saved: the settings saved now.

        Returns:
            The settings with the via of each new url taken from its redirect
            chain, and of each saved url whose via is still None (unresolved)
            once Redirects.due allows a retry; every other stream keeps its
            saved via without a dial, and the page's via is never used. Also
            one line per stream whose chain did not resolve; its via stays
            None.
        """
        known = {stream["url"]: stream["via"] for stream in saved["streams"]}
        urls = {stream["url"] for stream in settings["streams"]}
        outcomes = self.redirects.resolve(sorted(url for url in urls if url not in known or (known[url] is None and self.redirects.due(url))))
        streams, problems = [], []
        for stream in settings["streams"]:
            via, problem = outcomes.get(stream["url"], (known.get(stream["url"]), ""))
            if problem:
                problems.append(f"{stream['name']}: {problem}")
            streams.append({**stream, "via": via})
        return {**settings, "streams": streams}, problems

    def retry_stations(self) -> list[str]:
        """Returns:
            Why a station's redirect chain still does not resolve. A station
            whose via is None is resolved again once Redirects.due allows,
            without waiting for a save; a save that lands meanwhile wins.
        """
        saved = self.settings.get()
        if not any(stream["via"] is None and self.redirects.due(stream["url"]) for stream in saved["streams"]):
            return []
        resolved, problems = self.resolved(saved, saved)
        if resolved != saved:
            try:
                self.settings.put(resolved, saved)
            except ToolError as error:
                problems.append(str(error))
        return problems

    def sign_settings(self, body: bytes) -> dict:
        payload = decode(body)
        saved = self.settings.held_since(payload.pop("base", None))
        return self.challenge_for(self.signed_changes(valid_settings(completed(payload, saved)), saved))

    def save_settings(self, body: bytes) -> dict:
        """Returns:
            {"settings", "problems"}: the saved settings, their via resolved
            once the proof holds, and why a chain did not resolve.

        Raises:
            ToolError (400) without a valid base; then every item the save
            changes against the saved settings or against base that the
            proof lists is spent once; Conflict (409) when the held settings
            no longer equal base (held_since()); ToolError (400) for a
            changed item the proof does not list and, under the settings
            lock, when the held settings moved from the saved ones
            (unchanged()). A refused save writes nothing.
        """
        payload = decode(body)
        proof, base = payload.pop("proof", None), payload.pop("base", None)
        saved = self.settings.get()
        settings = valid_settings(completed(payload, saved))
        needed = self.signed_changes(settings, saved)
        changed = [*needed, *(item for item in self.signed_changes(settings, valid_settings(completed(based(base), saved))) if item not in needed)]
        for item in changed:
            if verifier.listed(proof, item):
                self.operator_proven(proof, item)
        self.settings.held_since(base)
        for item in needed:
            if not verifier.listed(proof, item):
                self.operator_proven(proof, item)
        resolved, problems = self.resolved(settings, saved)
        with self.settings.lock:
            held = self.settings.held_since(base)
            self.settings.unchanged(saved)
            if settings["sso"] != saved["sso"]:
                self.keep_sso_proof(settings["sso"], proof, held["sso"])
            stored = self.settings.put(resolved, saved)
        self.council.mkdir(parents=True, exist_ok=True)
        write_atomic(self.council / NOTIFY, json.dumps(stored["popups"], sort_keys=True).encode())
        write_atomic(self.council / FEEDBACK, json.dumps(stored["feedback"], sort_keys=True).encode())
        self.mirror_never()
        self.mirror_models()
        return {"settings": stored, "problems": problems}

    def mirror_never(self) -> None:
        self.council.mkdir(parents=True, exist_ok=True)
        write_atomic(self.council / limits.NEVER_FILE, json.dumps(self.settings.get()["diffs"]["never"]).encode())

    def render(self, nonce: str) -> tuple[str, str]:
        """Args:
            nonce: the response's script and style nonce.

        Returns:
            The hub page and its CSP. Once SSO binds browsers its state, view
            and cloud agents islands hold null, since the cookie alone loads
            the page: the page fetches them through the API with its tab's
            token.
        """
        now = time.time()
        embedded = not self.sso_enforced()
        state = self.state(now - RADIO_WINDOW, now, now, 0) if embedded else None
        view = self.view_store.get() if embedded else None
        cloud_agents = self.cloud_agents() if embedded else None
        page = self.templates.get_template("index.html.j2").render(nonce=nonce, state=state, view=view, cloud_agents=cloud_agents, icons=self.icons, emoji_bases=sorted(signing.EMOJI_BASES), git_grants=limits.GIT_GRANTS)
        return page, INDEX_CSP.format(nonce, " ".join(["'self'", *media_origins(self.settings.get())]))

    def encoder(self, nonce: str) -> tuple[str, str]:
        """Args:
            nonce: the response's script nonce.

        Returns:
            The Gibberlink encoder page and its own CSP: the vendored ggwave
            needs eval and WebAssembly, which the hub page never allows, so
            the server sandboxes it into an opaque origin however it loads,
            with no connection at all.
        """
        return self.templates.get_template("gibberlink.html.j2").render(nonce=nonce), ENCODER_CSP.format(nonce)
