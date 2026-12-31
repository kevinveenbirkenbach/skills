"""The words of `cloud-agent`: what each one checks, changes and says."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import door
import holder
import lane
import leak
import memory
import parcel
import talk

DONE, SILENT, REFUSED = holder.DONE, holder.SILENT, 2
TOPIC = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")
BRANCH = re.compile(r"(?!chore/(?:lifecycle-wave-|i18n-autotranslate))(?:feature|fix|chore|documentation|agent)(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*(?<!\.lock))+")
DUTY = ("kvb-code-review", "kvb-check-security", "kvb-code-clean", "kvb-check-legal", "kvb-create-requirement")
ASKS = ("money", "access", "delete", "public-name", "risk")
RESULTS = ("clean", "open", "not-needed")
SKILL = re.compile(r"(?=.{1,60}$)[a-z0-9]+(?:-[a-z0-9]+){0,11}")
SKILLS = 30
OPEN_QUESTIONS = 8
LOOK_PAUSE = 30
HOOK_PAUSE = 60
HOOK_SECONDS = 10
TEXT = 500
PUBLIC = 60_000
MUST_ARRIVE = ("handover", "finish")
NOT_OPEN = "nothing is open here: start with cloud-agent open"


def line(text: str, limit: int) -> str:
    plain = " ".join(text.split())
    if not plain or len(plain) > limit:
        raise door.Refused(f"the text must hold 1 to {limit} characters, it holds {len(plain)}")
    return plain


def branch_of(branch: str, base: str) -> str:
    """Returns:
        The work branch, checked out with at least one commit of its own and
        pushed; every part that stands already stays as it is.
    """
    door.git("fetch", "origin", base)
    start = door.git("rev-parse", "FETCH_HEAD")
    if door.git("branch", "--show-current") != branch:
        there = door.git("ls-remote", "origin", f"refs/heads/{branch}")
        if door.known(f"refs/heads/{branch}"):
            door.git("switch", branch)
        elif there:
            door.git("fetch", "origin", f"refs/heads/{branch}")
            door.git("switch", "--create", branch, "FETCH_HEAD")
        else:
            door.git("switch", "--create", branch, start)
    if door.git("rev-list", "--count", f"{start}..HEAD") == "0":
        door.git("commit", "--allow-empty", "--message", f"chore: open {branch}")
    door.push(branch)
    return branch


def standing(repo: str, branch: str) -> dict | None:
    found, _ = door.api("GET", f"repos/{repo}/pulls?state=open&head={door.repository().split('/')[0]}:{branch}", None, "")
    return found[0] if found else None


def drafted(repo: str, args: argparse.Namespace) -> dict:
    head = f"{door.repository().split('/')[0]}:{args.branch}"
    made, _ = door.api("POST", f"repos/{repo}/pulls", {"title": line(args.title, 200), "head": head, "base": args.base, "draft": True, "body": f"Work of a cloud agent on `{args.topic}`. We talk in the comments below."}, "")
    return made


def begun(agent: lane.Lane, args: argparse.Namespace, repo: str, pull: dict) -> None:
    if not agent.ready() or (agent.notes["repo"], agent.notes["number"]) != (repo, pull["number"]):
        agent.started(args.topic, repo, pull)
    agent.notes["branch"] = args.branch
    agent.heard()


def owned(agent: lane.Lane, pull: dict) -> bool:
    return pull["user"]["login"].lower() == agent.settings["cloud_login"].lower()


def stays(agent: lane.Lane, branch: str, repo: str, pull: dict | None) -> bool:
    """Returns:
        Whether a stop keeps this agent from leaving for another pull
        request, also for a new one on the same topic, or a take-over from
        opening a new one on the same branch. It looks there once
        more and leaves only when what waits for its status was written.
    """
    if not agent.ready() or (pull and (agent.notes["repo"], agent.notes["number"]) == (repo, pull["number"])):
        return False
    agent.heard()
    stopped = agent.notes["stopped"] or (holder.taken(agent.notes) is not None and branch == agent.notes["branch"])
    if agent.notes["waits"]:
        (partial(told, agent) if stopped else agent.write)(lane.AT_ONCE)
    return stopped


def spelled(args: argparse.Namespace) -> None:
    """Raises:
        Refused: the topic or the branch is not written as the rules say.
    """
    if not TOPIC.fullmatch(args.topic):
        raise door.Refused("a topic holds small letters, digits and dashes")
    if not BRANCH.fullmatch(args.branch):
        raise door.Refused("a branch begins with feature/, fix/, chore/, documentation/ or agent/, goes on in small letters and is no name of a robot")


def opened(agent: lane.Lane, args: argparse.Namespace) -> int:
    """Returns:
        DONE, or the code of holder.ended() when a stop or a take-over
        stands there already or on the pull request this agent comes from:
        then nothing was pushed. A pull request of somebody else is left
        alone; only a draft this very call made under the wrong user is
        closed.
    """
    spelled(args)
    repo = args.into or door.repository()
    pull = standing(repo, args.branch)
    if stays(agent, args.branch, repo, pull):
        return holder.ended(agent.notes)
    leak.checked(args.title)
    if pull is not None:
        if not owned(agent, pull):
            raise door.Refused(f"{pull['html_url']} on {args.branch} belongs to {pull['user']['login']}, not to {agent.settings['cloud_login']}: take another branch")
        begun(agent, args, repo, pull)
    holder.hung()
    if pull is None or holder.code(agent.notes) == DONE:
        branch_of(args.branch, args.base)
    if pull is None:
        pull = drafted(repo, args)
        begun(agent, args, repo, pull)
    if not owned(agent, pull):
        turned_away(agent, repo, pull)
    agent.write(lane.AT_ONCE)
    print(f"open: {pull['html_url']}")
    return holder.ended(agent.notes)


def turned_away(agent: lane.Lane, repo: str, pull: dict) -> None:
    """Raises:
        door.Refused: always; the draft this call made stands under the
            wrong user, so its status says so and it is closed. Every later
            call of this agent finds itself stopped.
    """
    agent.status["state"] = "wrong-user"
    agent.notes["stopped"] = True
    agent.write(lane.AT_ONCE)
    door.api("PATCH", f"repos/{repo}/pulls/{pull['number']}", {"state": "closed"}, "")
    raise door.Refused(f"you write as {pull['user']['login']}, not as {agent.settings['cloud_login']}: account {agent.settings['account']} is connected to the wrong GitHub user; the draft is closed, stop here")


def step(agent: lane.Lane, args: argparse.Namespace) -> str:
    if not 0 <= args.done <= args.all or args.all < 1:
        raise door.Refused("done goes from 0 to all")
    agent.status.update({"state": "working", "step": {"done": args.done, "all": args.all, "text": line(args.text, 200)}})
    return lane.SOON


def answer(agent: lane.Lane, args: argparse.Namespace) -> str:
    if args.ident not in agent.status["read"]:
        raise door.Refused(f"no message {args.ident} was read here")
    body = talk.headed("answer", {"v": 1, "to": args.ident}, f"Answer to {args.ident}:\n\n{args.text.strip()}")
    if not args.text.strip() or len(body) > talk.LIMIT:
        raise door.Refused(f"an answer holds 1 to {talk.LIMIT} characters with its head")
    door.api("POST", f"repos/{agent.notes['repo']}/issues/{agent.notes['number']}/comments", {"body": body}, "")
    agent.closed([args.ident])
    return lane.AT_ONCE


def ask(agent: lane.Lane, args: argparse.Namespace) -> str:
    if len([question for question in agent.status["questions"] if not question["answered"]]) >= OPEN_QUESTIONS:
        raise door.Refused(f"{OPEN_QUESTIONS} questions stand open already: take the way that can be undone and go on")
    used = [int(question["id"][1:]) for question in agent.status["questions"]]
    ident = f"q{max(used, default=0) + 1}"
    agent.status["questions"].append({"id": ident, "to": "operator" if args.operator else "laptop", "kind": args.operator, "text": line(args.text, TEXT), "way": line(args.way, TEXT), "asked": talk.clock(time.time()), "answered": None})
    print(f"asked as {ident}; go on with the way you named")
    return lane.AT_ONCE


def skill(agent: lane.Lane, args: argparse.Namespace) -> str:
    if args.result != "clean" and not args.note.strip():
        raise door.Refused(f"{args.result} needs a note that says why")
    if not SKILL.fullmatch(args.name):
        raise door.Refused("the name of a skill holds small letters, digits and single dashes, as in kvb-code-review")
    entry = {"name": args.name, "commit": door.git("rev-parse", "HEAD"), "result": args.result, "note": " ".join(args.note.split())[:TEXT]}
    agent.status["skills"] = [*(row for row in agent.status["skills"] if row["name"] != entry["name"]), entry][-SKILLS:]
    return lane.AT_ONCE


def handover(agent: lane.Lane, args: argparse.Namespace) -> str:
    topic, commit = agent.status["topic"], door.git("rev-parse", "HEAD")
    away = holder.taken(agent.notes) is not None
    if urlsplit(agent.settings["upload"]).scheme != "https":
        raise door.Refused(f"this environment has no {memory.UPLOAD} with an https address, so nothing can be handed over; {f'push nothing, your last commit is {commit}' if away else 'push your branch'} and name in your last answer what is missing")
    parcel.contents(args.folder)
    if not away:
        door.push(agent.notes["branch"])
    package = parcel.packed(args.folder, topic, time.time())
    door.upload(package, agent.settings["upload"])
    agent.closed(agent.notes["handovers"])
    agent.status.update({"state": "handed-over", "handover": parcel.described(package, commit, talk.clock(time.time()))})
    print(f"handed over: {package.name}")
    return lane.AT_ONCE


def publish(agent: lane.Lane, args: argparse.Namespace) -> str:
    """Returns:
        When to write the status. The text of the file went where the flag
        says, without one into the description of the own pull request.

    Raises:
        door.Refused: the file cannot be read, is empty or too long, or holds
            a head only this tool writes, a key or personal data.
    """
    try:
        text = args.file.read_bytes().decode("utf-8")
    except (OSError, ValueError) as error:
        raise door.Refused(f"{args.file} cannot be read: {error}") from error
    if args.title is not None and not args.title.strip():
        raise door.Refused("the new title is empty")
    if not text.strip() or len(text) > PUBLIC:
        raise door.Refused(f"a public text holds 1 to {PUBLIC} characters, {args.file} holds {len(text)}")
    if talk.MARK in text:
        raise door.Refused(f"{args.file} holds {talk.MARK}, which only this tool writes")
    leak.checked(text)
    made = standing_already(agent, args, text) or door.api(*addressed(agent, args, text), "")[0]
    if args.comment:
        agent.notes["known"].append(made["id"])
    print(f"published: {made['html_url']}")
    return lane.SOON


def standing_already(agent: lane.Lane, args: argparse.Namespace, text: str) -> dict | None:
    """Returns:
        The comment that says the same at the same place: GitHub can take a
        text and lose its answer, and the agent then calls again. In a thread
        only the last reply counts, for the same words can answer a new one.
    """
    repo, number = agent.notes["repo"], agent.notes["number"]
    if args.comment:
        found, _ = door.comments(repo, number, agent.notes["since"], "")
    elif args.thread is not None:
        found, _ = door.api("GET", f"repos/{repo}/pulls/{number}/comments?per_page={door.PAGE}&sort=created&direction=desc", None, "")
        found = [row for row in found if row.get("in_reply_to_id") == args.thread][:1]
    else:
        return None
    return next((row for row in found if (row.get("user") or {}).get("id") == agent.notes["author"] and (row["body"] or "").split() == text.split()), None)


def addressed(agent: lane.Lane, args: argparse.Namespace, text: str) -> tuple[str, str, dict]:
    """Returns:
        Method, path and data of the call that publishes the text.
    """
    repo, number = agent.notes["repo"], agent.notes["number"]
    if args.thread is not None:
        return "POST", f"repos/{repo}/pulls/{number}/comments/{args.thread}/replies", {"body": text}
    if args.comment:
        return "POST", f"repos/{repo}/issues/{number}/comments", {"body": text}
    return "PATCH", f"repos/{repo}/pulls/{number}", {"body": text, **({"title": line(args.title, 200)} if args.title is not None else {})}


def finish(agent: lane.Lane, _: argparse.Namespace) -> str:
    """Returns:
        When to write the status. The messages of this very call count as
        unread: they were printed a moment ago and nothing was done about
        them yet.
    """
    head = door.git("rev-parse", "HEAD")
    pushed = door.git("ls-remote", "origin", f"refs/heads/{agent.notes['branch']}").split("\t")[0]
    ran = {row["name"] for row in agent.status["skills"] if row["commit"] == head}
    problems = [
        *(["the tree holds changes no commit has"] if door.git("status", "--porcelain") else []),
        *([f"commit {head[:10]} is not pushed"] if pushed != head else []),
        *(["a new message came: read it above first"] if agent.notes.pop("news", False) else []),
        *(f"{name} has no entry for commit {head[:10]}" for name in DUTY if name not in ran),
    ]
    if problems:
        raise door.Refused("; ".join(problems))
    agent.status["state"] = "done"
    return lane.AT_ONCE


def status(agent: lane.Lane, _: argparse.Namespace) -> str:
    print(json.dumps(agent.status, ensure_ascii=False, indent=1))
    return lane.BEAT


def look_only(_: lane.Lane, __: argparse.Namespace) -> str:
    return lane.BEAT


WORDS = {"step": step, "read": look_only, "answer": answer, "ask": ask, "skill": skill, "handover": handover, "publish": publish, "finish": finish, "status": status}


def spoken(args: argparse.Namespace) -> int:
    """Every word reads first, so no message waits for the next one."""
    here = door.top()
    with memory.opened(True) as notes:
        agent = lane.Lane(memory.settings(), notes)
        if args.word == "open":
            if here and here != door.top():
                raise door.Refused(f"you work in {door.top()}: call open there; another repository needs an agent of its own")
            return opened(agent, args)
        if not agent.ready():
            raise door.Refused(NOT_OPEN)
        news = notes["news"] = agent.heard()
        if holder.shut(notes, args.word):
            told(agent, lane.AT_ONCE if news else lane.BEAT)
        else:
            acted(agent, args, news)
        return holder.ended(notes)


def acted(agent: lane.Lane, args: argparse.Namespace, news: bool) -> None:
    """Args:
        news: whether this call printed a message, which is written back at
            once so that the laptop shows it as read.
    """
    for name, value in vars(args).items():
        if name != "word" and isinstance(value, str):
            leak.checked(value)
    if args.word not in holder.WHILE_STOPPED and agent.status["state"] == "waiting" and holder.code(agent.notes) == DONE:
        agent.status["state"] = "working"
    when = WORDS[args.word](agent, args)
    (agent.write if args.word in MUST_ARRIVE else partial(told, agent))(lane.AT_ONCE if news else when)


def told(agent: lane.Lane, when: str) -> None:
    """Args:
        when: as in lane.Lane.write(). When GitHub does not take it the next
            call writes it: what the agent just heard or asked stays done.
    """
    try:
        agent.write(when)
    except (door.Silent, door.Refused) as error:
        print(f"your status waits for the next call: {error}", file=sys.stderr)


def wait(args: argparse.Namespace) -> int:
    """Returns:
        DONE at a message or after the minutes, STOPPED while a stop stands;
        holder.TAKEN at once, for nobody lets that agent go on.
        It looks every LOOK_PAUSE seconds and holds the notes only while it
        looks, so other calls of the same session go on meanwhile.
    """
    settings, until = memory.settings(), time.monotonic() + 60 * args.minutes
    news, code = False, holder.code(memory.read(memory.FOLDER / "notes.json"))
    while True:
        over = time.monotonic() >= until
        try:
            news, code = turned(settings)
        except door.Silent as error:
            print(f"no answer, looking again: {error}", file=sys.stderr)
        if over and not news:
            print(f"no message within {args.minutes} minutes")
        if over or news or code == holder.TAKEN:
            return code
        time.sleep(LOOK_PAUSE)


def turned(settings: dict) -> tuple[bool, int]:
    """Returns:
        Whether this look of a waiting agent found a message, and the exit
        code of an agent that ends now. Its status stays at waiting until a
        message or its next word, so one wait after the other changes nothing
        and writes no more than a sign of life.
    """
    with memory.opened(True) as notes:
        agent = lane.Lane(settings, notes)
        if not agent.ready():
            raise door.Refused(NOT_OPEN)
        before, news = agent.status["state"], agent.heard()
        code = holder.code(notes)
        if code == DONE:
            agent.status["state"] = "working" if news else "waiting"
        told(agent, lane.AT_ONCE if news or agent.status["state"] != before else lane.BEAT)
        return news, holder.ended(notes) if code == holder.TAKEN else code


def hook(given: dict) -> int:
    """Args:
        given: what Claude Code hands a hook on stdin.

    Returns:
        DONE always: a silent GitHub or a missing setup must not disturb the
        session. After a tool at most one look a minute hands new messages to
        the agent; at its end one new message keeps it from ending.
    """
    event = given.get("hook_event_name")
    if event not in ("PostToolUse", "Stop") or given.get("stop_hook_active"):
        return DONE
    with memory.opened(False) as notes:
        agent = lane.Lane(memory.settings(), notes)
        if not agent.ready() or (event == "PostToolUse" and time.time() - notes["looked"] < HOOK_PAUSE):
            return DONE
        fresh, _ = agent.look()
        handed(event, fresh)
        agent.write(lane.AT_ONCE if fresh else lane.BEAT)
    return DONE


def handed(event: str, fresh: list[dict]) -> None:
    """Returns:
        Nothing; prints the messages in the form of the hook. It comes before
        the status is written: a message that counts as read was shown.
    """
    text = "\n".join(map(talk.spoken, fresh))
    if fresh and event == "Stop":
        print(json.dumps({"decision": "block", "reason": f"New messages came on your pull request. Act on them and answer with cloud-agent answer.\n{text}"}))
    elif fresh:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": f"New messages on your pull request; act on them and answer with cloud-agent answer.\n{text}"}}), flush=True)


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="cloud-agent", description="Talk with the laptop below your draft pull request.")
    words = top.add_subparsers(dest="word", required=True)
    made = words.add_parser("open", help="branch BRANCH, draft pull request and status comment; twice changes nothing")
    for flag in ("--topic", "--branch", "--title", "--base"):
        made.add_argument(flag, required=True)
    made.add_argument("--into", help="OWNER/NAME of the pull request when it is not the repository of origin")
    made = words.add_parser("step", help="how far you are: DONE of ALL, and what you do now")
    made.add_argument("done", type=int)
    made.add_argument("all", type=int)
    made.add_argument("text")
    made = words.add_parser("answer", help="answer a message by its id")
    made.add_argument("ident")
    made.add_argument("text")
    made = words.add_parser("ask", help="a question, with the way you take until somebody answers")
    made.add_argument("--way", required=True)
    made.add_argument("--operator", choices=ASKS)
    made.add_argument("text")
    made = words.add_parser("wait", help="wait for the next message, at most 9 minutes: a call of the shell ends after ten")
    made.add_argument("--minutes", type=int, choices=range(10), required=True)
    made = words.add_parser("skill", help="a skill that ran for the current commit")
    made.add_argument("name")
    made.add_argument("result", choices=RESULTS)
    made.add_argument("note", nargs="?", default="")
    made = words.add_parser("handover", help="pack and send HANDOVER.md, PRIVATE.md, changes.patch and notes/")
    made.add_argument("folder", type=lambda text: Path(text).resolve())
    made = words.add_parser("publish", help="put the text of FILE, checked for keys and personal data, into the description of your pull request")
    made.add_argument("file", type=lambda text: Path(text).resolve())
    where = made.add_mutually_exclusive_group()
    where.add_argument("--title", help="the new title beside it")
    where.add_argument("--comment", action="store_true", help="as a comment on your pull request instead")
    where.add_argument("--thread", type=int, help="as the reply to this review comment on it instead")
    for word, text in (("read", "print new messages"), ("finish", "say that the work is done"), ("status", "print your own status"), ("hook", "for the hooks of Claude Code")):
        words.add_parser(word, help=text)
    return top


def quiet_hook() -> int:
    door.SECONDS = HOOK_SECONDS
    try:
        return hook(json.load(sys.stdin))
    except (door.Silent, door.Refused, ValueError, OSError):
        return DONE


def main(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    if args.word == "hook":
        return quiet_hook()
    try:
        return wait(args) if args.word == "wait" else spoken(args)
    except door.Silent as error:
        print(f"no answer, try again: {error}", file=sys.stderr)
        return SILENT
    except door.Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return REFUSED
