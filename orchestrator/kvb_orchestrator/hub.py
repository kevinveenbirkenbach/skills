from __future__ import annotations

import functools
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import jinja2
from markupsafe import Markup

from .accounts import Accounts
from .admitting import Admissions, Admitting
from .agentsettings import AgentSettings
from .agentstarting import AgentStarting
from .allowing import Allowing
from .approving import Approving
from .artifacts import Touched
from .asking import Asking
from .assisting import Assisting
from .audit import AUDIT_DB, Audit, Auditing
from .batches import Pending
from .belts import BeltBook
from .beltsigning import BeltSigning
from .boardcolumns import BoardColumns
from .boardlimits import BOARD_FILE, BoardSteering, BoardStore
from .bundles import Bundles, built
from .callers import CallerDesk, Callers
from .cardgate import RULES_FILE, CardGate, RulesSince
from .cardpages import CardPages
from .cardwork import CardWork
from .chairman import ORDERS_FILE, Chairman, ChairOrders
from .choosing import Choosing
from .circles import CLIMB, CircleBook, Circles, ClimbDesk
from .cleanup import Cleaning, Spool
from .cloudasking import CloudAsking, CloudDesk
from .cloudordering import CloudOrdering
from .connecting import Connecting
from .connections import Connections, ConnectQueue
from .containers import ContainerBoard, Containers
from .crons import History, queue_live
from .declining import Declining
from .denying import Denying
from .diffimages import Drawing
from .engines import Engines, Speech
from .enrolment import EnrolDesk, Enrolments
from .events import Log, Watch
from .externalagents import AccessDesk, ExternalAgents
from .firewall import Firewall
from .flowing import Flowing
from .flows import FLOWS_DB, FLOWS_SPOOL, Flows
from .flowtime import FlowTiming
from .following import Following
from .galaxy.checkouts import Checkouts
from .gating import Gating
from .githubacting import GithubActing
from .handing import Handing
from .hookhealth import HookSeen
from .hostpair import HostDesk, HostPairing
from .humanpictures import HumanPictures
from .humans import Humans
from .icons import sheet
from .inbox import Inbox
from .jobcancel import JobCancelling, JobCancels
from .joblogs import JobLogs, LogGrants
from .jobs import Jobs, long_ended
from .language import Language, Model
from .leaks import LEAKS_FILE, Leaks
from .ledger import Archived, Ledger, Marks, Reviews, Sealed
from .limiting import Limiting
from .livechecks import LiveChecking, LiveChecks
from .livestate import LiveState
from .machine import Machine
from .mastercleanup import MASTER_DIR, MasterCleaning
from .matchcards import MatchWatch
from .matching import Matching
from .mcp import Mcp
from .messaging import Messaging
from .modelmap import ModelMap
from .nameholds import NAME_HOLDS, NameHolds
from .names import PIN_SCAN, Names
from .needsyou import NeedsYou, PromptAnswers
from .notecover import AccountNotes, NoteCover
from .notes import Notes
from .offices import Offices
from .optionscores import OptionScoring
from .passkeyswitch import PasskeySwitch, SigningState
from .people import PEOPLE_DB, People
from .pictures import Pictures
from .presence import SNAPSHOT
from .previewing import Previewing
from .principalcalls import PrincipalCalls
from .principals import PrincipalDesk, Principals
from .prunes import Prunes
from .queue_order import QUEUE_SCRIPT, QueueOrder
from .queueing import Queueing
from .receipts import (
    NAMES,
    READS,
    SIGHTING,
    ReceiptNames,
    ReceiptReads,
    sight,
    sighting_pass,
)
from .redirects import RETRY_SECONDS, Redirects
from .requesting import Requesting
from .resources import RESOURCES, SAMPLES
from .revealing import Revealing
from .reviewing import Reviewing
from .rowplaces import RowPlaces
from .rules import Offers, Rules
from .running import RUNNER_JOBS, RunnerSeen
from .schedules import Schedules
from .scheduling import Scheduling
from .seen import OpenedHunks, SeenHunks
from .settings import Settings
from .signed import signing
from .skill_scripts import OPERATOR_SCRIPT, Runner
from .sourceediting import SourceDetails, SourceEditing
from .sources import Sources
from .speechgate import CpuGate
from .sso import SsoDesk, SsoLogin
from .takingback import TakingBack
from .tasking import Tasking
from .timeline import Timeline
from .transcripts import Transcripts
from .tree import TREE_HEARTBEAT, Tree
from .triage import Triage
from .view import RADIO_WINDOW, View
from .viewstore import ViewStore
from .voicenotes import VoiceNotes
from .wiplimit import WipLimit


@dataclass(frozen=True)
class Places:
    tree_file: Path
    timers: Path
    vendor: Path
    cleanup: Path
    offices: Path
    kept: Path


class Compiled(jinja2.BytecodeCache):
    def __init__(self) -> None:
        self.store: dict[str, bytes] = {}
        self.lock = threading.Lock()

    def load_bytecode(self, bucket: jinja2.bccache.Bucket) -> None:
        with self.lock:
            code = self.store.get(bucket.key)
        if code is not None:
            bucket.bytecode_from_string(code)

    def dump_bytecode(self, bucket: jinja2.bccache.Bucket) -> None:
        code = bucket.bytecode_to_string()
        with self.lock:
            self.store[bucket.key] = code


COMPILED = Compiled()


def environment(templates: Path) -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(templates),
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        bytecode_cache=COMPILED,
    )
    env.policies["json.dumps_kwargs"] = {"sort_keys": False}
    return env


@dataclass(frozen=True)
class Hub(Mcp, Callers, Reviewing, Revealing, CardGate, Asking, Messaging, Choosing, Approving, Handing, Denying, Declining, Following, Requesting, Cleaning, MasterCleaning, Connecting, Connections, Offices, Tasking, Gating, GithubActing, SourceEditing, LiveChecking, Humans, HumanPictures, BeltSigning, Principals, ExternalAgents, PrincipalCalls, PasskeySwitch, SsoLogin, Enrolments, HostPairing, Flowing, FlowTiming, WipLimit, BoardSteering, BoardColumns, Chairman, Queueing, JobLogs, Scheduling, Notes, AccountNotes, Circles, Limiting, Machine, Prunes, Firewall, Triage, Inbox, Matching, CardWork, CardPages, Pictures, Drawing, Previewing, Rules, Allowing, Assisting, Auditing, OptionScoring, ModelMap, Jobs, RowPlaces, AgentSettings, AgentStarting, CloudAsking, CloudOrdering, TakingBack, Admitting, NeedsYou, JobCancelling, Containers, Leaks, Sources, Timeline, View, Language):
    council: Path
    pages: Path
    public_port: int
    reviews: Reviews
    asks: Ledger
    decisions: Ledger
    answers: Ledger
    messages: Ledger
    rule_requests: Ledger
    uploads: Path
    host_state: Path
    transcripts: Transcripts
    scripts: Runner
    templates: jinja2.Environment
    rules: Ledger
    offers: Offers
    jobs: Archived
    marks: Marks
    seen_hunks: SeenHunks
    opened_hunks: OpenedHunks
    belt_book: BeltBook
    log: Log
    batches: Pending
    names: Names
    receipt_names: ReceiptNames
    receipt_reads: ReceiptReads
    watch: Watch
    tree: Tree
    agent_sessions: Path
    runner_markers: Path
    runner_seen: RunnerSeen
    hook_seen: HookSeen
    model: Model
    timers: Path
    kept: Path
    own_state: Path
    settings: Settings
    redirects: Redirects
    speech: Speech
    speech_gate: CpuGate
    approvers: Path
    vendor: Path
    icons: Markup
    bundles: Bundles
    spool: Spool
    office_spool: Spool
    firewall_spool: Spool
    master_spool: Spool
    groups: Ledger
    rule_sets: Ledger
    touched: Touched
    voice_notes: VoiceNotes
    replay: Path
    history: History
    queue_order: QueueOrder
    view_store: ViewStore
    match_snapshots: Ledger
    merge_previews: Ledger
    live_state: LiveState
    accounts: Accounts
    schedule_settings: Schedules
    dismissals: Ledger
    humans: People
    circle_book: CircleBook
    climb_desk: ClimbDesk
    matrix: Ledger
    audit: Audit
    flows: Flows
    flow_spool: Spool
    leaks: Ledger
    board_store: BoardStore
    chair_orders: ChairOrders
    rules_since: RulesSince
    checks_now: LiveChecks = field(default_factory=LiveChecks)
    log_grants: LogGrants = field(default_factory=LogGrants)
    source_details: SourceDetails = field(default_factory=SourceDetails)
    galaxy_checkouts: Checkouts = field(default_factory=Checkouts)
    connects: ConnectQueue = field(default_factory=ConnectQueue)
    principal_desk: PrincipalDesk = field(default_factory=PrincipalDesk)
    switch: SigningState = field(default_factory=SigningState)
    host_desk: HostDesk = field(default_factory=HostDesk)
    access_desk: AccessDesk = field(default_factory=AccessDesk)
    caller_desk: CallerDesk = field(default_factory=CallerDesk)
    cloud_desk: CloudDesk = field(default_factory=CloudDesk)
    match_watch: MatchWatch = field(default_factory=MatchWatch)
    sso_desk: SsoDesk = field(default_factory=SsoDesk)
    enrol_desk: EnrolDesk = field(default_factory=EnrolDesk)
    prompt_answers: PromptAnswers = field(default_factory=PromptAnswers)
    job_cancels: JobCancels = field(default_factory=JobCancels)
    docker_admissions: Admissions = field(default_factory=Admissions)
    container_board: ContainerBoard = field(default_factory=ContainerBoard)
    rule_answers: dict[tuple[str, str], bool] = field(default_factory=dict)
    sso_loopback: bool = False

    def hosts(self) -> tuple[str, str]:
        return f"127.0.0.1:{self.public_port}", f"localhost:{self.public_port}"

    def url(self) -> str:
        return f"{signing.origin_of(self.public_port)}/"


RELEASE_SECONDS = 60


def sighting(hub: Hub, stop: threading.Event) -> threading.Thread:
    """Args:
        hub: the hub whose receipt stores record the host snapshot's names
            and the first sighting of each read row.
        stop: ends the thread once set.

    Returns:
        The started daemon thread that runs sighting_pass() every SIGHTING
        seconds, whether or not a page builds the state.
    """
    step = functools.partial(sighting_pass, hub.scripts.skills, hub.council, hub.receipt_names, hub.receipt_reads, hub.agent_sessions, RADIO_WINDOW)
    thread = threading.Thread(target=sight, args=(step, hub.receipt_reads, stop, SIGHTING), name="receipt names", daemon=True)
    thread.start()
    return thread


def stations(hub: Hub, stop: threading.Event) -> threading.Thread:
    """Args:
        hub: the hub whose unresolved stations are retried.
        stop: ends the thread once set.

    Returns:
        The started daemon thread that runs retry_stations() at the start and
        every RETRY_SECONDS, printing why a station still does not resolve.
    """

    def run() -> None:
        while True:
            for problem in hub.retry_stations():
                print(f"station redirect: {problem}", file=sys.stderr, flush=True)
            if stop.wait(RETRY_SECONDS):
                return

    thread = threading.Thread(target=run, name="station redirects", daemon=True)
    thread.start()
    return thread


def pinning(hub: Hub, stop: threading.Event) -> threading.Thread:
    """Args:
        hub: the hub whose name-only store entries get their session id.
        stop: ends the thread once set.

    Returns:
        The started daemon thread that runs pin_names() at the start and
        every PIN_SCAN seconds (379); a failed pass is printed and the next
        one runs as usual.
    """

    def run() -> None:
        while True:
            try:
                hub.pin_names(time.time())
            except Exception as error:  # noqa: BLE001
                print(f"name pins: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
            if stop.wait(PIN_SCAN):
                return

    thread = threading.Thread(target=run, name="name pins", daemon=True)
    thread.start()
    return thread


def releases(hub: Hub, stop: threading.Event) -> threading.Thread:
    """Args:
        hub: the hub whose operator rows are released.
        stop: ends the thread once set.

    Returns:
        The started daemon thread that runs `operator.py release` at the start
        and every RELEASE_SECONDS, so a gated row opens without anyone
        listing it (170), printing a failed pass.
    """

    def run() -> None:
        while True:
            done = hub.scripts.run(OPERATOR_SCRIPT, ["release"])
            if done["code"] != 0:
                print(f"operator release: {done['stderr'].strip()}", file=sys.stderr, flush=True)
            if stop.wait(RELEASE_SECONDS):
                return

    thread = threading.Thread(target=run, name="operator releases", daemon=True)
    thread.start()
    return thread


def ledgers(state: Path) -> dict:
    return {
        "groups": Ledger(state / "groups.json"),
        "rule_sets": Ledger(state / "rule-sets.json"),
        "view_store": ViewStore(state / "view.json"),
        "match_snapshots": Ledger(state / "match.json"),
        "merge_previews": Ledger(state / "previews.json"),
        "rules": Ledger(state / "rules.json"),
        "jobs": Archived(state / "jobs.json", long_ended),
        "marks": Marks(state / "marks.json"),
        "seen_hunks": SeenHunks(state / "seen-hunks.json"),
        "opened_hunks": OpenedHunks(state / "opened-hunks.json"),
        "belt_book": BeltBook(state / "belts.json"),
        "names": Names(state / "names.json"),
        "receipt_names": ReceiptNames(state / NAMES),
        "receipt_reads": ReceiptReads(state / READS),
        "decisions": Ledger(state / "decisions.json"),
        "answers": Ledger(state / "answers.json"),
        "rule_requests": Ledger(state / "rule-requests.json"),
        "dismissals": Ledger(state / "dismissals.json"),
        "humans": People(state / PEOPLE_DB, state / "humans.json"),
        "circle_book": CircleBook(state / PEOPLE_DB),
        "climb_desk": ClimbDesk(state / CLIMB),
        "matrix": Ledger(state / "matrix.json"),
        "leaks": Ledger(state / LEAKS_FILE),
        "board_store": BoardStore(state / BOARD_FILE),
        "chair_orders": ChairOrders(state / ORDERS_FILE),
        "rules_since": RulesSince(state / RULES_FILE),
        "replay": state / "replay" / "messages.json",
    }


def spools(state: Path, places: Places) -> dict:
    return {
        "spool": Spool(places.cleanup).ready(),
        "office_spool": Spool(places.offices).ready(),
        "firewall_spool": Spool(state / "firewall").ready(),
        "flow_spool": Spool(state / FLOWS_SPOOL).ready(),
        "flows": Flows(state / FLOWS_DB),
        "master_spool": Spool(state / MASTER_DIR).ready(),
    }


def trackers(state: Path, places: Places, live_ttl: float) -> dict:
    return {
        "live_state": LiveState(live_ttl),
        "offers": Offers(),
        "watch": Watch(),
        "tree": Tree(file=places.tree_file, heartbeat=state / TREE_HEARTBEAT, lock=threading.Lock(), cached=None, stamp=None),
        "agent_sessions": state / SNAPSHOT,
        "runner_markers": state / RUNNER_JOBS,
        "runner_seen": RunnerSeen(),
        "hook_seen": HookSeen(since=time.time(), at={}),
        "caller_desk": CallerDesk(holds=NameHolds(state / NAME_HOLDS)),
    }


def tell_refused(hub: Hub) -> None:
    """Returns:
        Nothing; the owner of every untold() job is told. One that cannot be
        told is printed and keeps its mark, so the next start tries it again
        and no single record keeps the hub from starting.
    """
    for job in hub.untold():
        try:
            hub.ended(job, False)
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; one broken record must not keep the hub from starting
            print(f"refused job {job['id']}: its owner is not told: {type(error).__name__}: {error}; check that job in jobs.json of the hub state, the next start of the hub tries it again", file=sys.stderr, flush=True)


def settled(hub: Hub) -> Hub:
    hub.sweep_sealed()
    hub.mirror_never()
    hub.mirror_models()
    hub.access_records()
    tell_refused(hub)
    hub.refuse_unshown()
    return hub


def open_hub(council: Path, pages: Path, public_port: int, state: Path, host_state: Path, transcripts: Path, scripts: Runner, templates: Path, places: Places, model: Model, engines: Engines, approvers: Path, redirects: Redirects, live_ttl: float) -> Hub:
    uploads = state / "uploads"
    uploads.mkdir(exist_ok=True)
    reviews = Reviews(state)
    speech = Speech(engines, state / "tts")
    messages = Ledger(state / "messages.json")
    settings = Settings(state / "settings.json")
    audit = Audit(state / AUDIT_DB)
    pages_env = environment(templates)
    tracked = trackers(state, places, live_ttl)
    samples = places.kept / RESOURCES / SAMPLES
    return settled(Hub(
        **ledgers(state),
        **spools(state, places),
        **tracked,
        speech_gate=CpuGate(samples=samples, threshold=lambda: settings.get()["speech"]["threshold"], clock=time.time, late=tracked["live_state"].busy),
        vendor=places.vendor,
        icons=sheet(places.vendor, templates),
        bundles=built(pages_env),
        touched=Touched(reviews.stored),
        approvers=approvers,
        speech=speech,
        voice_notes=VoiceNotes(state / "voice", host_state / "voice", speech, lambda: {message["voice"] for message in messages.listed() if message.get("voice")}),
        accounts=Accounts(state, places.kept, council, NoteCover(scripts.skills)),
        schedule_settings=Schedules(council),
        log=Log(state / "log.jsonl", audit),
        audit=audit,
        batches=Pending(lambda: settings.undo(), tracked["live_state"].invalidate),
        settings=settings,
        redirects=redirects,
        model=model,
        timers=places.timers,
        kept=places.kept,
        own_state=state,
        council=council,
        history=History(council / queue_live.HISTORY),
        queue_order=QueueOrder(script=scripts.skills / QUEUE_SCRIPT, council=council, home=state),
        pages=pages,
        public_port=public_port,
        reviews=reviews,
        asks=Sealed(state / "asks.json", reviews.pages, "ask"),
        messages=messages,
        uploads=uploads,
        host_state=host_state,
        transcripts=Transcripts(transcripts),
        scripts=scripts,
        templates=pages_env,
    ))
