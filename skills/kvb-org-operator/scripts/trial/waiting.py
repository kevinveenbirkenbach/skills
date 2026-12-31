"""Returns:
    waits(): why a command of an operator row waits for an answer nobody
    gives in the hub; operator.py add refuses such a row (requirement 455)
    unless it runs in a terminal.
"""

from __future__ import annotations

import os
import re
from types import ModuleType
from typing import NamedTuple

EDITS = re.compile(r"\w*EDITOR=.*", re.DOTALL)
CLUSTER = re.compile(r"-[A-Za-z]{2,}")
READERS = frozenset({"read", "select"})
FEEDS = frozenset("|<")
FED = re.compile(r"(?:^|[\s;&|(])(?:yes|echo|printf)\b[^|;&]*\|(?!\|)")


class Rule(NamedTuple):
    """Args:
        steps: the first words after the program that ask, empty for any.
        asking: the flags that make it ask, empty when it asks by itself.
        answered: the flags that answer it, the usual one first.
    """

    steps: frozenset[str]
    asking: frozenset[str]
    answered: tuple[str, ...]


ANY: frozenset[str] = frozenset()
CHANGES = frozenset({"install", "remove", "purge", "erase", "autoremove", "autopurge", "upgrade", "full-upgrade", "dist-upgrade", "update", "downgrade", "in", "rm", "up", "dup", "patch"})
APT = (Rule(CHANGES - {"update"}, ANY, ("-y", "--yes", "--assume-yes", "--assume-no", "-s", "--simulate", "--dry-run", "--just-print")),)
DNF = (Rule(CHANGES, ANY, ("-y", "--assumeyes", "--assumeno")),)
PACMAN = (Rule(ANY, frozenset({"-S", "--sync"}), ("--noconfirm", "-s", "-i", "-l", "-g", "-p")), Rule(ANY, frozenset({"-R", "-U", "--remove", "--upgrade"}), ("--noconfirm", "-p")))
TEXT = ("-m", "--message", "-F", "--file")
EDITOR = (Rule(ANY, ANY, ("--version", "--help", "-es", "-Es", "--batch", "-batch")),)
CAREFUL = (Rule(ANY, frozenset({"-i", "-I", "--interactive"}), ("-f", "--force")),)
RULES = {
    **dict.fromkeys(("apt", "apt-get", "aptitude"), APT),
    **dict.fromkeys(("dnf", "yum"), DNF),
    **dict.fromkeys(("pacman", "yay", "paru"), PACMAN),
    **dict.fromkeys(("vi", "vim", "nvim", "nano", "emacs"), EDITOR),
    **dict.fromkeys(("rm", "cp", "mv", "ln"), CAREFUL),
    "zypper": (Rule(CHANGES, ANY, ("-n", "--non-interactive", "-y", "--no-confirm")),),
    "git": (
        Rule(frozenset({"commit"}), ANY, (*TEXT, "-C", "--reuse-message", "--no-edit", "--fixup", "--dry-run")),
        Rule(frozenset({"tag"}), frozenset({"-a", "-s", "-u", "--annotate", "--sign", "--local-user"}), (*TEXT, "-d", "-v", "-l")),
        Rule(frozenset({"rebase", "add", "clean"}), frozenset({"-i", "--interactive"}), ()),
        Rule(frozenset({"add", "reset", "restore", "checkout"}), frozenset({"-p", "--patch"}), ()),
    ),
    "visudo": (Rule(ANY, ANY, ("-c", "--check")),),
    "crontab": (Rule(ANY, frozenset({"-e"}), ()),),
    "systemctl": (Rule(frozenset({"edit"}), ANY, ("--stdin",)),),
    "npm": (Rule(frozenset({"init", "login", "adduser"}), ANY, ("-y", "--yes")),),
    "docker": (Rule(frozenset({"login"}), ANY, ("--password-stdin", "-p", "--password")),),
}


def flags_of(args: list[str]) -> set[str]:
    """Returns:
        The options among args without their =value, a cluster such as -yq
        also as each of its letters.
    """
    named = {word.partition("=")[0] for word in args if word.startswith("-")}
    return named | {f"-{letter}" for word in named if CLUSTER.fullmatch(word) for letter in word[1:]}


def asks(rule: Rule, step: str, flags: set[str]) -> bool:
    return (not rule.steps or step in rule.steps) and (not rule.asking or not flags.isdisjoint(rule.asking)) and flags.isdisjoint(rule.answered)


def waits(row_command: str, words: list[str], watch: ModuleType) -> str | None:
    """Args:
        row_command: the whole command of the row, in which a pipe or a
            redirection may answer.
        words: one simple command of it, a git call without the options in
            front of its git command.
        watch: the kvb-org-organize watch module.

    Returns:
        Why it waits for an answer; None for a program without a RULES
        entry, with a flag that answers, with an editor of its own or in a
        row that pipes an answer in.
    """
    run = watch.program(words)
    if not run or FED.search(row_command) or any(EDITS.fullmatch(word) for word in words):
        return None
    name, args = os.path.basename(run[0]), run[1:]
    if name in READERS:
        return None if FEEDS & set(row_command) else f"runs {name}, which waits for a line nobody types"
    step = "".join(watch.operands(args, ANY)[:1])
    return next((said(rule, name, step) for rule in RULES.get(name, ()) if asks(rule, step, flags_of(args))), None)


def said(rule: Rule, name: str, step: str) -> str:
    way = f"answer it with {rule.answered[0]}" if rule.answered and (rule.steps or rule.asking) else "write a step that asks nothing"
    return f"runs {f'{name} {step}' if rule.steps else name}, which waits for an answer; {way}, or add the row with --cli for a terminal"
