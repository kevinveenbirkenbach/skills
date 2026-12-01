"""Returns:
    prepare(): the command and environment of an operator row whose
        password prompts show on the operator's desktop: sudo and Ansible
        become through askpass.sh, gpg through gpg-agent's graphical
        pinentry. The secret goes from the dialog to the program that asked;
        the runner never reads, logs or stores it.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

DESKTOP_KEYS = ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "XAUTHORITY", "SUDO_ASKPASS")
ASKPASS_KEY = "KVB_ASKPASS"
WRAPPER = Path(__file__).resolve().with_name("askpass.sh")
CANDIDATES = (
    "/usr/bin/ksshaskpass",
    "/usr/bin/lxqt-openssh-askpass",
    "/usr/lib/ssh/x11-ssh-askpass",
    "/usr/lib/ssh/ssh-askpass",
    "/usr/libexec/openssh/gnome-ssh-askpass",
    "/usr/lib/openssh/gnome-ssh-askpass",
    "/usr/lib/seahorse/ssh-askpass",
    "/usr/bin/ssh-askpass",
    "/usr/bin/kdialog",
    "/usr/bin/zenity",
)
X11 = Path("/tmp/.X11-unix")
SESSION_LIMIT = 2.0
UNAVAILABLE = "no desktop prompt available"
BECOME = re.compile(r"(?<![\w-])(?:--ask-become-pass|-([A-Za-z]*)K([A-Za-z]*))(?![\w-])")
PROMPTED = re.compile(rf"(?<![\w.-])(?:sudo|gpg2?)(?![\w./-])|{BECOME.pattern}")
SCREEN = re.compile(r":(\d+)(?:\.\d+)?")


class Prepared(NamedTuple):
    command: str
    env: dict[str, str]


def session() -> dict[str, str]:
    """Returns:
        The DESKTOP_KEYS of the systemd user manager's environment, which a
        desktop login updates after the runner started; {} when
        `systemctl --user show-environment` fails or takes over
        SESSION_LIMIT seconds. Every other variable is dropped unread.
    """
    try:
        done = subprocess.run(["systemctl", "--user", "show-environment"], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="replace", timeout=SESSION_LIMIT, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return parse(done.stdout) if done.returncode == 0 else {}


def parse(listing: str) -> dict[str, str]:
    """Args:
        listing: `systemctl --user show-environment` output, KEY=value lines.

    Returns:
        The DESKTOP_KEYS among them with a plain value; a $'...' escaped
        value is skipped.
    """
    found = {}
    for line in listing.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in DESKTOP_KEYS and value and not value.startswith("$'"):
            found[key] = value
    return found


def merged(own: Mapping[str, str], found: Mapping[str, str]) -> dict[str, str]:
    """Args:
        own: the runner's environment.
        found: session(), the desktop's current values, which win.

    Returns:
        own without GPG_TTY, so gpg-agent takes its graphical pinentry,
        with found's DESKTOP_KEYS, XDG_RUNTIME_DIR defaulted to
        /run/user/<uid> and DBUS_SESSION_BUS_ADDRESS to its bus socket when
        they exist.
    """
    env = {key: value for key, value in own.items() if key != "GPG_TTY"}
    env.update({key: value for key, value in found.items() if key in DESKTOP_KEYS and value})
    runtime = Path(f"/run/user/{os.geteuid()}")
    if "XDG_RUNTIME_DIR" not in env and runtime.is_dir():
        env["XDG_RUNTIME_DIR"] = str(runtime)
    bus = Path(env.get("XDG_RUNTIME_DIR", "/nonexistent"), "bus")
    if "DBUS_SESSION_BUS_ADDRESS" not in env and bus.exists():
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return env


def askpass(env: Mapping[str, str]) -> str | None:
    """Returns:
        The graphical askpass to show: env's SUDO_ASKPASS, else the first
        of CANDIDATES; an absolute path to an executable file other than
        WRAPPER, or None.
    """
    for candidate in (env.get("SUDO_ASKPASS"), *CANDIDATES):
        if candidate and os.path.isabs(candidate) and Path(candidate).resolve() != WRAPPER and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def live(env: Mapping[str, str]) -> bool:
    """Returns:
        Whether env names a running desktop: WAYLAND_DISPLAY whose socket
        lies in an absolute XDG_RUNTIME_DIR, or a local DISPLAY :N whose
        X11 socket exists.
    """
    runtime, wayland = env.get("XDG_RUNTIME_DIR", ""), env.get("WAYLAND_DISPLAY", "")
    if wayland and os.path.isabs(runtime) and Path(runtime, wayland).exists():
        return True
    screen = SCREEN.fullmatch(env.get("DISPLAY", ""))
    return screen is not None and (X11 / f"X{screen[1]}").exists()


def become(command: str) -> str:
    """Args:
        command: the signed operator command.

    Returns:
        command with each --ask-become-pass and each -K, alone or in a short
        flag cluster such as -vK, replaced by
        --become-password-file=<WRAPPER>; the cluster's other flags stay as
        their own cluster.
    """
    flag = f"--become-password-file={shlex.quote(str(WRAPPER))}"

    def mapped(found: re.Match) -> str:
        rest = (found[1] or "") + (found[2] or "")
        return f"-{rest} {flag}" if rest else flag

    return BECOME.sub(mapped, command)


def prepare(command: str, own: Mapping[str, str], found: Mapping[str, str]) -> Prepared | str:
    """Args:
        command: the signed operator command.
        own: the runner's environment.
        found: session().

    Returns:
        The command to run and its environment: merged() with SUDO_ASKPASS
        set to WRAPPER and ASKPASS_KEY to askpass(), the command mapped by
        become(), whose password file Ansible runs for the become password.
        For a command that prompts (sudo, gpg, --ask-become-pass, -K)
        without a live() desktop or
        an askpass, UNAVAILABLE with the cause instead, so the row fails at
        once rather than waiting on a prompt nobody sees.
    """
    env = merged(own, found)
    program = askpass(env)
    if PROMPTED.search(command):
        if not live(env):
            return f"{UNAVAILABLE}: no desktop session (DISPLAY or WAYLAND_DISPLAY with a live socket) reaches the runner"
        if program is None:
            return f"{UNAVAILABLE}: no askpass program; set SUDO_ASKPASS in the systemd user environment or install ksshaskpass, ssh-askpass, kdialog or zenity"
    if program is None:
        return Prepared(command, env)
    env.update({"SUDO_ASKPASS": str(WRAPPER), ASKPASS_KEY: program})
    return Prepared(become(command), env)
