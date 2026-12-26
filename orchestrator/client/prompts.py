from __future__ import annotations

import codecs
import collections
import io
import re

DEVICE = "device"
CONFIRM = "confirm"
ENTER = "enter"
SECRET = "secret"
TERMINAL = "terminal"
KINDS = (DEVICE, CONFIRM, ENTER, SECRET, TERMINAL)
BLOCK = 6
WAITS = "KVB-WAITS "
PROMPT_LIMIT = 200
URL_LIMIT = 300
SECRET_LINE = re.compile(r"^\s*.{0,40}?\b(?:password|passphrase|passcode|pin|unlock\s+disk)\b.{0,160}:\s*$", re.IGNORECASE)
CONFIRM_LINE = re.compile(r"(?:\[(?:y/n|yes/no)\]|\((?:y/n|yes/no)\))\s*[:?]?\s*$", re.IGNORECASE)
ENTER_LINE = re.compile(r"\bpress\s+(?:enter|return)\b", re.IGNORECASE)
CODE = re.compile(r"(?i:\bcode\b)\W{0,20}?\b([A-Z0-9]{4}-[A-Z0-9]{4}|[A-Z0-9]{8,9})\b")
URL = re.compile(r"https?://[^\s'\"<>`]+")
URL_WORDS = re.compile(r"\b(?:open|visit|browser|log ?in|authori[sz]e)\b", re.IGNORECASE)
URL_END = ".,;:)]}"
NO_TTY = re.compile(r"\bpseudo-terminal will not be allocated\b|\bstdin is not a terminal\b|\bnot a tty\b", re.IGNORECASE)


def url_of(line: str) -> str | None:
    found = URL.search(line)
    url = found.group(0).rstrip(URL_END) if found else ""
    return url if url and len(url) <= URL_LIMIT and url.isprintable() else None


def secret_line(line: str) -> bool:
    return SECRET_LINE.match(line) is not None


def prompt_line(line: str) -> bool:
    """Returns:
        Whether the line belongs to a prompt block: a password or
        passphrase prompt, a yes/no question, a Press Enter, a device code,
        a URL the job asks to open, or a warning that it lacks a terminal.
    """
    url = url_of(line)
    bare = url is not None and line.strip().rstrip(URL_END) == url
    return secret_line(line) or tty_line(line) or CONFIRM_LINE.search(line) is not None or ENTER_LINE.search(line) is not None or CODE.search(line) is not None or (url is not None and (bare or URL_WORDS.search(line) is not None))


def cut(line: str) -> str:
    shown = "".join(char if char.isprintable() else " " for char in line).strip()
    return shown[:PROMPT_LIMIT]


def tty_line(line: str) -> bool:
    return NO_TTY.search(line) is not None


def trailing(lines: list[str]) -> list[str]:
    """Returns:
        The trailing prompt block of lines: up to BLOCK lines at the end
        that are each a prompt_line(), empty lines skipped.
    """
    block: list[str] = []
    for line in reversed([line.rstrip("\n") for line in lines if line.strip()]):
        if len(block) == BLOCK or not prompt_line(line):
            break
        block.insert(0, line)
    return block


def cli_only(block: list[str]) -> dict | None:
    """Returns:
        {kind: SECRET, prompt} for a password or passphrase line of block,
        else {kind: TERMINAL, prompt} for a missing-terminal warning, else
        None: the kinds only the CLI can answer.
    """
    for kind, test in ((SECRET, secret_line), (TERMINAL, tty_line)):
        found = next((line for line in block if test(line)), None)
        if found is not None:
            return {"kind": kind, "prompt": cut(found)}
    return None


def classify(lines: list[str]) -> dict | None:
    """Args:
        lines: the job's latest output lines, the last one maybe without
            its line end yet.

    Returns:
        What the trailing prompt block (up to BLOCK lines at the end that
        are each a prompt_line(), empty lines skipped) asks of the
        operator, None when the output does not end in one:
        {kind: SECRET, prompt} for a password or passphrase;
        {kind: TERMINAL, prompt} for a warning that the job has no terminal;
        {kind: DEVICE, prompt, code, url, enter} for a device code or a URL
        the block names with open, visit, browser, log in or authorize (any
        URL beside a code or a Press Enter), code and url None when the
        block lacks them and enter whether it also asks for Enter;
        {kind: CONFIRM, prompt} for a yes/no question; {kind: ENTER, prompt}
        for a Press Enter; None for a block of bare URLs alone. prompt is
        the deciding line, cut().
    """
    block = trailing(lines)
    if not block:
        return None
    handed = cli_only(block)
    if handed is not None:
        return handed
    coded = next(((line, found.group(1)) for line in block if (found := CODE.search(line))), None)
    entered = any(ENTER_LINE.search(line) for line in block)
    linked = next(((line, url) for line in block if (url := url_of(line)) and (coded or entered or URL_WORDS.search(line))), None)
    if coded or linked:
        return {"kind": DEVICE, "prompt": cut((coded or linked)[0]), "code": coded[1] if coded else None, "url": linked[1] if linked else None, "enter": entered}
    confirm = next((line for line in reversed(block) if CONFIRM_LINE.search(line)), None)
    if confirm is not None:
        return {"kind": CONFIRM, "prompt": cut(confirm)}
    enter = next((line for line in reversed(block) if ENTER_LINE.search(line)), None)
    return None if enter is None else {"kind": ENTER, "prompt": cut(enter)}


class Tail:
    """
    Args:
        limit: how many complete lines it keeps.
    """

    def __init__(self, limit: int) -> None:
        self.lines: collections.deque[str] = collections.deque(maxlen=limit)
        self.partial = ""
        self.sealed = False
        self.decoder = io.IncrementalNewlineDecoder(codecs.getincrementaldecoder("utf-8")(errors="replace"), translate=True)

    def feed(self, data: bytes, final: bool = False) -> None:
        """Exception: a password or passphrase prompt (secret_line()), whole
        or still being written, is the last line kept; sealed drops every
        byte after it, so an echoed secret never reaches the hub.

        Args:
            data: the next bytes the job wrote.
            final: whether the job's output ended.
        """
        if self.sealed:
            return
        parts = (self.partial + self.decoder.decode(data, final)).split("\n")
        self.partial = parts.pop()
        for line in parts:
            self.lines.append(f"{line}\n")
            if secret_line(line):
                self.seal()
                return
        if self.partial and (final or secret_line(self.partial)):
            self.lines.append(self.partial)
            self.partial = ""
            self.sealed = secret_line(self.lines[-1])

    def seal(self) -> None:
        self.sealed = True
        self.partial = ""

    def note(self, line: str) -> None:
        if not self.sealed:
            self.lines.append(line)

    def text(self) -> str:
        return "".join(self.lines) + self.partial

    def waits(self) -> bool:
        """Returns:
            Whether the newest line that is no empty one names something
            outside the job waits for, WAITS and what that is, and asks the
            operator for no password and no yes.
        """
        last = next((line for line in (self.partial, *reversed(self.lines)) if line.strip()), "")
        return last.startswith(WAITS) and not self.sealed and CONFIRM_LINE.search(last) is None

    def prompt(self) -> dict | None:
        return None if self.waits() else classify([*self.lines, self.partial])
