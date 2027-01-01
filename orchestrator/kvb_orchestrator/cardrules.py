"""Args:
    What makes a question card hard to read (requirement 457), by the numbers
    and words of card-rules.json.

Returns:
    faults() (what is wrong with a card, a sentence each), grace() (until when
    a card with faults still goes through) and RULES (the same in one text for
    the agent that writes the card).
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

SETTINGS = json.loads(Path(__file__).with_name("card-rules.json").read_text(encoding="utf-8"))
DAY = 86400
POINT = re.compile(r"\s{0,3}(?:[-*+•]|\d{1,3}[.)])\s+\S")
LINK = re.compile(r"!?\[([^\]\n]*)\]\([^)\s]+\)")
SKIMMED = re.compile(r"https?://\S+|(?<!\S)(?:~|/[\w.@-]+)?/\S+|\b[0-9a-f]{12,64}\b")
SHORT = "…" * 12
STEMS = rf"(?:{'|'.join(SETTINGS['removing'])})"
DONE = rf"\b(?!\w*(?:{'|'.join(SETTINGS['past'])})\b)"
REMOVING = re.compile("|".join([DONE + STEMS, *(form.replace("{0}", rf"\b{STEMS}\w*") for form in SETTINGS["to_come"])]), re.IGNORECASE)
HARMLESS = re.compile(rf"\b(?:{'|'.join(SETTINGS['harmless'])})\b", re.IGNORECASE)
MARKS = re.compile(r"^\s*(?:(?:#{1,6}|>|[-*+•]|\d{1,3}[.)])\s+)*|[*_`]")
COMMANDS = re.compile(rf"(?<![\w./-])(?:{'|'.join(SETTINGS['removing_commands'])})(?![\w./-])")
TAKEN = tuple(words.casefold() for words in SETTINGS["taken"])
RULES = (f"Its first line says what is the case in at most {SETTINGS['first_line']} characters; it holds at most {SETTINGS['points']} points; every option says in its description what follows from it; "
         f"a card for a deletion, a merge or an install names in its first {SETTINGS['top_lines']} lines what is gone afterwards, as \"{SETTINGS['taken'][0]} …\", also when that is nothing")


def plain(text: str) -> str:
    """Returns:
        text without the marks above and below its letters, as the words of
        card-rules.json stand there.
    """
    return "".join(char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char))


def lines_of(question: str) -> list[str]:
    return [line for line in question.splitlines() if line.strip()]


def read_length(line: str) -> int:
    """Returns:
        How many characters of a line a person reads: a link counts as its
        text, and an address, a path or an object id as SHORT.
    """
    return len(SKIMMED.sub(SHORT, LINK.sub(r"\1", line)).strip())


def removes(question: str, options: list[dict]) -> bool:
    """Returns:
        Whether a pick deletes, merges or installs, as far as the first line,
        the labels and the commands of the options tell. What is done already
        counts for nothing, what will be done counts.
    """
    commands = [option["row"]["command"] for option in options if isinstance(option.get("row"), dict) and isinstance(option["row"].get("command"), str)]
    said = [*lines_of(question)[:1], *(option["label"] for option in options)]
    return any(REMOVING.search(HARMLESS.sub("", plain(words))) for words in said) or any(map(COMMANDS.search, commands))


def names_what_goes(question: str) -> bool:
    return any(MARKS.sub("", line).casefold().startswith(TAKEN) for line in lines_of(question)[: SETTINGS["top_lines"]])


def faults(question: str, options: list[dict]) -> list[str]:
    """Args:
        question: the text of a card.
        options: its options, each with a label, a description and, where its
            pick runs a command, a row.

    Returns:
        One sentence for each rule the card breaks, [] for a readable one.
    """
    lines = lines_of(question)
    points, first = sum(map(bool, map(POINT.match, lines))), read_length(lines[0]) if lines else 0
    silent = [option["label"] for option in options if not option["description"].strip()]
    found = [
        (points > SETTINGS["points"], f"it holds {points} points, at most {SETTINGS['points']} are read: keep what the pick depends on and put the rest into documents"),
        (first > SETTINGS["first_line"], f"its first line has {first} characters, at most {SETTINGS['first_line']}: say there what is the case, and the rest below"),
        (bool(silent), f"these options do not say what follows from them: {', '.join(silent)}: write it into their description"),
        (removes(question, options) and not names_what_goes(question),
         f"it is about a deletion, a merge or an install and its first {SETTINGS['top_lines']} lines do not say what is gone afterwards: add a line \"{SETTINGS['taken'][0]} …\", also when that is nothing"),
    ]
    return [words for broken, words in found if broken]


def grace(since: float) -> float:
    return since + SETTINGS["grace_days"] * DAY
