#!/usr/bin/python3 -IB
"""Args:
    digest --repo <skills repo>: print the tree digest of what an install
        would copy (opscripts.tree_digest()), as any user.
    --bootstrap --digest <digest> --repo <skills repo> --user <runner user>
        --approvers <approvers.json> --origin <hub origin>: the first
        install, as root in the operator's terminal, by the row that make
        operator-scripts-install prints: writes nothing unless the tree has
        the digest, then copies the pinned passkeys and writes the settings
        under /etc/kvb-operator-scripts and installs as below.
    <digest>: every later install, run as the needs_root manifest script
        `install` from a signed hub card: reads the skills repo and the
        runner user the bootstrap recorded and installs only when the tree
        hashes to exactly the digest the operator signed.

Returns:
    Copies the manifest, the wrapper, this installer, every manifest script
    and the client modules the wrapper imports, each read once and checked
    against its manifest sha256, root-owned and read-only to
    /usr/local/lib/kvb-operator-scripts (opscripts.stage(): any failure
    leaves the old folder in place), then writes
    /etc/sudoers.d/kvb-operator-scripts, mode 0440, only after visudo -cf
    passes it. The approvers are copied by the bootstrap only, never by a
    card. Exit 0 done, 1 refused, 2 usage.
"""

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib" if (HERE / "lib").is_dir() else HERE.parent / "orchestrator" / "client"))

import opscripts


def signed_tree(repo: Path, expected: str) -> dict:
    files = opscripts.tree(repo)
    found = opscripts.tree_digest(files)
    if found != expected:
        raise opscripts.Refused(f"the tree of {repo} hashes to {found}, not the signed {expected}; nothing changed")
    return files


def install(repo: Path, user: str, expected: str) -> str:
    files = signed_tree(repo, expected)
    text = opscripts.sudoers(user, opscripts.INSTALLED)
    opscripts.stage(files, opscripts.INSTALLED, 0)
    opscripts.write_sudoers(text, opscripts.SUDOERS, 0, opscripts.visudo)
    return expected


def bootstrap(args: argparse.Namespace) -> str:
    signed_tree(args.repo.resolve(), args.digest)
    pinned = opscripts.read_regular(args.approvers)
    credentials = json.loads(pinned).get("credentials")
    if not isinstance(credentials, list) or not credentials:
        raise opscripts.Refused(f"{args.approvers} pins no passkey; pin one with make orchestrator-pin first")
    opscripts.CONFIG.mkdir(mode=opscripts.EXECUTABLE, exist_ok=True)
    os.chmod(opscripts.CONFIG, opscripts.EXECUTABLE)
    opscripts.owned(opscripts.CONFIG, 0)
    opscripts.write_root_file(opscripts.CONFIG / opscripts.APPROVERS, pinned, opscripts.READABLE, 0)
    settings = {"origin": args.origin, "source": str(args.repo.resolve()), "user": args.user}
    opscripts.write_root_file(opscripts.CONFIG / opscripts.SETTINGS, json.dumps(settings, indent=1).encode("utf-8"), opscripts.READABLE, 0)
    return install(args.repo.resolve(), args.user, args.digest)


def update(expected: str) -> str:
    opscripts.owned(opscripts.CONFIG / opscripts.SETTINGS, 0)
    settings = json.loads(opscripts.read_regular(opscripts.CONFIG / opscripts.SETTINGS))
    return install(Path(settings["source"]), settings["user"], expected)


def main() -> int:
    if sys.argv[1:2] != ["digest"] and os.geteuid() != 0:
        print("install.py: run the row make operator-scripts-install prints, later installs from a hub card", file=sys.stderr)
        return 2
    try:
        if sys.argv[1:2] == ["digest"]:
            parser = argparse.ArgumentParser(prog="install.py digest")
            parser.add_argument("--repo", type=Path, required=True)
            print(opscripts.tree_digest(opscripts.tree(parser.parse_args(sys.argv[2:]).repo)))
            return 0
        if sys.argv[1:2] == ["--bootstrap"]:
            parser = argparse.ArgumentParser(prog="install.py --bootstrap")
            for flag in ("--repo", "--approvers"):
                parser.add_argument(flag, type=Path, required=True)
            for flag in ("--digest", "--user", "--origin"):
                parser.add_argument(flag, required=True)
            found = bootstrap(parser.parse_args(sys.argv[2:]))
        elif len(sys.argv) == 2 and opscripts.SHA.fullmatch(sys.argv[1]):
            found = update(sys.argv[1])
        else:
            print("usage: install.py digest --repo R | --bootstrap ... | <digest>", file=sys.stderr)
            return 2
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
        print(f"install.py: refused: {error}", file=sys.stderr)
        return 1
    print(f"install.py: installed {opscripts.INSTALLED} (tree {found}) and {opscripts.SUDOERS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
