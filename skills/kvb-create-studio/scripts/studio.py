#!/usr/bin/env python3
"""Plan the station time of a podcast episode and keep its rendered segments; no network, no model, no renderer.

Args:
    check --manifest <file>: check shots, cues, overlays, chapters and
        interactions.
    plan --manifest <file> --rates <file> --ledger <file> --cache <dir>:
        print the decision, the segments to render and the time left as JSON.
    keep --manifest <file> --cache <dir> --segment <key> --file <file>
        --frames <n> [--seam <x>]: keep a finished segment.
    record --manifest <file> --ledger <file> --segment <key> --seconds <s>
        --result ok|failed|sample: add one attempt on the station.

Returns:
    0 done, or plan: render. 1 plan: stop. 2 refused. 3 plan: flatten, swap
    the named shots. 4 plan: unmeasured, order only the named samples.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import forecast
import shots
import store
import talk
from fields import Refused

CODES = {forecast.RENDER: 0, forecast.STOP: 1, forecast.FLATTEN: 3, forecast.UNMEASURED: 4}
REFUSED = 2


def show(answer: dict) -> None:
    print(json.dumps(answer, indent=2, sort_keys=True, ensure_ascii=False))


def segment(manifest: shots.Manifest, key: str) -> shots.Segment:
    for shot in manifest.shots.values():
        for part in shot.segments:
            if part.key == key:
                return part
    raise Refused(f"no segment {key} in this manifest; its content may have changed")


def check(manifest: shots.Manifest, source: dict, _args: argparse.Namespace) -> int:
    interactions = talk.check(source, manifest.minutes * 60)
    keys = {part.key for name in manifest.shown for part in manifest.shots[name].segments}
    show({"shown_shots": len(manifest.shown), "unique_segments": len(keys), "interactions": interactions})
    return 0


def plan(manifest: shots.Manifest, source: dict, args: argparse.Namespace) -> int:
    talk.check(source, manifest.minutes * 60)
    states = {part.key: store.state(args.cache, part) for shot in manifest.shots.values() for part in shot.segments}
    planner = forecast.Planner(manifest, forecast.rates(args.rates, manifest), forecast.ledger(args.ledger), states)
    answer = planner.decide()
    show(answer)
    return CODES[answer["decision"]]


def keep(manifest: shots.Manifest, _source: dict, args: argparse.Namespace) -> int:
    part = segment(manifest, args.segment)
    store.accept(manifest.shots[part.shot], part, store.Evidence(args.frames, args.seam))
    show({"segment": part.key, "state": store.keep(args.cache, part, args.file)})
    return 0


def record(manifest: shots.Manifest, _source: dict, args: argparse.Namespace) -> int:
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        raise Refused("--seconds must be a finite number above zero")
    part = segment(manifest, args.segment)
    entry = {
        "episode": manifest.episode,
        "kind": forecast.kind(manifest, part, forecast.ledger(args.ledger)),
        "shot": part.shot,
        "segment": part.index + 1,
        "key": part.key,
        "seconds": args.seconds,
        "result": args.result,
    }
    with args.ledger.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    show(entry)
    return 0


def parsed() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(required=True)
    files = {"check": (), "plan": ("rates", "ledger", "cache"), "keep": ("cache", "file"), "record": ("ledger",)}
    made = {}
    for run in (check, plan, keep, record):
        made[run] = commands.add_parser(run.__name__)
        made[run].set_defaults(run=run)
        for name in ("manifest", *files[run.__name__]):
            made[run].add_argument(f"--{name}", type=Path, required=True)
    for run in (keep, record):
        made[run].add_argument("--segment", required=True)
    made[keep].add_argument("--frames", type=int, required=True)
    made[keep].add_argument("--seam", type=float)
    made[record].add_argument("--seconds", type=float, required=True)
    made[record].add_argument("--result", choices=(forecast.OK, forecast.FAILED, forecast.SAMPLE), required=True)
    return parser.parse_args()


def main() -> int:
    args = parsed()
    try:
        manifest, source = shots.read(args.manifest)
        return args.run(manifest, source, args)
    except Refused as error:
        print(f"studio: {error}", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    sys.exit(main())
