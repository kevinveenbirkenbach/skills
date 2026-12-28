#!/usr/bin/env python3
"""Stands in for the command dosentelefon: the folder post/ below the working directory is its postbox."""

import hashlib
import json
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

POST, INVITED = Path("post"), Path("host/invited")
DONE, REFUSED, NOTHING_NEW, DOWN = 0, 3, 4, 5


def after(word):
    return sys.argv[sys.argv.index(word) + 1]


def roles():
    return [path.name for path in sorted((POST / "roles").iterdir())]


def admit():
    asking = list((POST / "asking").iterdir())
    for path in asking:
        path.rename(POST / "roles" / path.name)
        (INVITED / path.name).unlink(missing_ok=True)
    for path in (POST / "twice").glob("r*"):
        path.unlink()
        (INVITED / path.name).unlink()
        print(f"dosentelefon: several answered for {path.name}, so nobody joins; run invite again", file=sys.stderr)
    return DONE if asking else NOTHING_NEW


def keys():
    Path(sys.argv[3]).write_text("private", encoding="utf-8")
    print(secrets.token_hex(32))
    return DONE


def listing():
    if sys.argv[2] == "sign":
        shutil.copyfile(sys.argv[3], after("--out"))
    else:
        print("number = 1", *(f"[roles.{name}]" for name in roles()), sep="\n")
    return DONE


def setup():
    Path("host").mkdir()
    return DONE


def send():
    role = sys.argv[4]
    if role not in roles():
        print(f"{role} is on no list; run admit first", file=sys.stderr)
        return REFUSED
    parcel = hashlib.sha256(Path(after("--parcel")).read_bytes()).hexdigest() if "--parcel" in sys.argv else ""
    with (POST / "sent.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps({"role": role, "kind": after("--kind"), "text": sys.stdin.read(), "parcel": parcel}) + "\n")
    return DONE


def deliver():
    if (POST / "stalls").exists():
        time.sleep(60)
    if (POST / "down").exists():
        print("the server answered 503; check it", file=sys.stderr)
        return DOWN
    return DONE


def handle():
    code = NOTHING_NEW
    for path in sorted((POST / "incoming").glob("*.json")):
        done = subprocess.run([sys.argv[-1]], input=path.read_bytes(), check=False)
        if done.returncode or (json.loads(path.read_bytes())["kind"] == "parcel" and not (POST / f"{path.stem}.taken").exists()):
            return REFUSED
        path.unlink()
        print(f"dosentelefon: read of message {path.stem} is done", file=sys.stderr)
        code = DONE
    return code


def take():
    shutil.copyfile(POST / "incoming" / f"{sys.argv[5]}.zip", sys.argv[6])
    return confirm()


def confirm():
    (POST / f"{sys.argv[5]}.taken").touch()
    return DONE


def clean():
    (POST / "cleaned").touch()
    return DONE


def invite():
    role = f"r{secrets.token_hex(8)}"
    INVITED.mkdir(parents=True, exist_ok=True)
    (INVITED / role).touch()
    print(json.dumps({"role": role, "word": "once", "adds": after("--adds")}))
    return DONE


def main():
    return globals()["listing" if sys.argv[1] == "list" else sys.argv[1]]()


if __name__ == "__main__":
    sys.exit(main())
