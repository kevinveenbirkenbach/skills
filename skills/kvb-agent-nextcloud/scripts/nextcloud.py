#!/usr/bin/env python3
"""
Args:
    sync --server URL --user NAME --remote FOLDER --folder-id ID --root DIR
        --max-entries N --max-file-mib N --max-total-gib N --keep-free-gib N:
        fetch new and changed files into DIR/<last name of FOLDER>, and note
        them in DIR/index-ID.json as path: [file id, ETag, SHA-256, size].
        Nothing is written to the server and no mirrored file is deleted.
    verify --remote FOLDER --folder-id ID --root DIR: hash the local copy
        against its index, without network and credential.
    upload --server URL --user NAME --file FILE --to PATH [--receiver NAME]
        [--replace-etag ETAG]: create PATH, or replace exactly that version,
        and compare the stored bytes. Refused where anybody but the receiver
        can read.
    share --server URL --user NAME --path PATH --file-id ID --sha256 HASH
        --receiver NAME: give one account read access to that one file.

    sync, upload and share read the app password from the first line of
    standard input, never from an argument, a variable or a file.

Exit codes:
    0 done, 1 refused or incomplete, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import delivery
import localcopy
from davclient import Cloud
from pathrules import Refused, ordinary

MIB = 1 << 20
GIB = 1 << 30


def count(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise argparse.ArgumentTypeError("a whole number above 0 is needed")
    return int(text)


def number(text: str) -> str:
    return str(count(text))


def connect(args: argparse.Namespace) -> Cloud:
    if sys.stdin.isatty():
        raise Refused("the app password comes from the credential provider through a pipe, not from a keyboard")
    secret = sys.stdin.readline().rstrip("\r\n")
    if not secret:
        raise Refused("the credential provider handed over no app password")
    return Cloud(args.server, args.user, secret)


def sync(args: argparse.Namespace) -> dict:
    names = ordinary(args.remote)
    limits = localcopy.Limits(args.max_entries, args.max_file_mib * MIB, args.max_total_gib * GIB, args.keep_free_gib * GIB)
    cloud = connect(args)
    with localcopy.opened(args.root, names[-1], args.folder_id) as copy:
        top = cloud.one(args.remote)
        if top is None or not top.folder or top.fileid != args.folder_id:
            raise Refused("--remote is not the folder of --folder-id")
        return localcopy.sync(cloud, copy, top, limits)


def verify(args: argparse.Namespace) -> dict:
    with localcopy.opened(args.root, ordinary(args.remote)[-1], args.folder_id) as copy:
        return localcopy.verify(copy)


def upload(args: argparse.Namespace) -> dict:
    return delivery.upload(connect(args), args.file, ordinary(args.to), args.receiver, args.replace_etag)


def share(args: argparse.Namespace) -> dict:
    return delivery.share(connect(args), ordinary(args.path), delivery.Wanted(args.file_id, args.sha256), args.receiver)


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = top.add_subparsers(required=True)
    made = {run: commands.add_parser(run.__name__) for run in (sync, verify, upload, share)}
    for run, command in made.items():
        command.set_defaults(run=run)
    for run in (sync, upload, share):
        made[run].add_argument("--server", required=True)
        made[run].add_argument("--user", required=True)
    for run in (sync, verify):
        made[run].add_argument("--remote", required=True)
        made[run].add_argument("--folder-id", type=number, required=True)
        made[run].add_argument("--root", type=Path, required=True)
    for limit in ("--max-entries", "--max-file-mib", "--max-total-gib", "--keep-free-gib"):
        made[sync].add_argument(limit, type=count, required=True)
    made[upload].add_argument("--file", type=Path, required=True)
    made[upload].add_argument("--to", required=True)
    made[upload].add_argument("--receiver")
    made[upload].add_argument("--replace-etag")
    for name in ("--path", "--sha256", "--receiver"):
        made[share].add_argument(name, required=True)
    made[share].add_argument("--file-id", type=number, required=True)
    return top


def main(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    try:
        report = args.run(args)
    except Refused as error:
        print(f"nextcloud: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"nextcloud: {type(error).__name__}: {error.strerror}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=1))
    return 1 if report.get("complete") is False else 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
