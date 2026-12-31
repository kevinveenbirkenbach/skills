from __future__ import annotations

import argparse
import json
from types import ModuleType


def feedback_of(chosen: dict, sid: str) -> str:
    return "call" if chosen.get(sid) == "call" else "post"


def cmd_set(radio: ModuleType, args: argparse.Namespace) -> int:
    sid, _ = radio.council().caller(args.session)
    radio.ROOT.mkdir(parents=True, exist_ok=True)
    with radio.organize("nofollow").locked(radio.ROOT, radio.LOCK, 0o600, None):
        chosen = radio.read_json(radio.FEEDBACK)
        chosen[sid] = args.channel
        radio.write_atomic(radio.FEEDBACK, json.dumps(chosen, sort_keys=True))
    print(f"feedback: {args.channel}")
    return 0


def cmd_show(radio: ModuleType, args: argparse.Namespace) -> int:
    sid, _ = radio.council().caller(args.session)
    print(feedback_of(radio.read_json(radio.FEEDBACK), sid))
    return 0


def cmd_send(radio: ModuleType, args: argparse.Namespace) -> int:
    if args.sid and len(args.to) != 1:
        radio.fail("--sid takes a single --to")
    chosen = radio.read_json(radio.FEEDBACK)
    for name in args.to:
        radio.transmit(radio.Message(feedback_of(chosen, args.sid or name), [name], args.text, [args.sid] if args.sid else []), args.session, False, None)
    return 0


COMMANDS = {"feedback set": cmd_set, "feedback show": cmd_show, "feedback send": cmd_send}
