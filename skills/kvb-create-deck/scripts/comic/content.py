"""The content file of a deck: two languages with the same slides, or no deck."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

LANGUAGES = ("de", "en")
ROLES = ("cover", "question", "quiz", "end")
THEMES = ("raccoon", "beaver")
QUESTIONS = 3
ID = re.compile(r"[a-z][a-z0-9-]*")
LETTERS = "ABCDEFGH"
DECK_KEYS = {"brand", "home", "theme", "checked", "slides", *LANGUAGES}
PAIR = 2
TEXT, MAYBE, FLAG = "text", "maybe", "flag"
PAIRS = [{"title": TEXT, "text": TEXT}]
DECK_WORDS = {"title": TEXT, "about": TEXT, "glossary": [{"word": TEXT, "meaning": TEXT}]}
SAID = {"chapter": TEXT, "title": TEXT, "lead": TEXT, "say": TEXT, "note": TEXT, "points": [TEXT], "cards": PAIRS, "steps": PAIRS, "table": {"head": [MAYBE], "rows": [[MAYBE]]},
        "quiz": {"answers": [TEXT], "why": TEXT}, "bars": [{"name": TEXT, "text": TEXT}]}
AROUND = {"brand": TEXT, "home": TEXT, "theme": TEXT}
SHOWN = {"kind": TEXT, "picture": TEXT, "numbered": FLAG, "marks": FLAG, "runs": FLAG, "code": {"path": TEXT, "parts": [[TEXT]], "mark": [TEXT]}, "bars": [{"start": [TEXT]}]}
SLIDE_KEYS = {"id", "right", *SHOWN, *LANGUAGES}
OPTIONAL = {"mark"}
VALUES = {f"tag:yaml.org,2002:{tag}": kind for tag, kind in (("timestamp", "date"), ("int", "number"), ("float", "number"), ("bool", "true or false"))}


class Stop(Exception):
    """Args:
        message: one line that says why no deck is built, and where.
    """


class NoValue(yaml.MarkedYAMLError):
    """A value looks like one of VALUES and is none."""


class Values(yaml.SafeLoader):
    """Says of a value that is none in which line it stands."""


def valued(loader: Values, node: yaml.Node) -> object:
    try:
        return yaml.SafeLoader.yaml_constructors[node.tag](loader, node)
    except (ValueError, LookupError, AttributeError) as error:
        raise NoValue(problem=VALUES[node.tag], problem_mark=node.start_mark) from error


for tag in VALUES:
    Values.add_constructor(tag, valued)


def parsed(text: str, name: str) -> object:
    """Args:
        text: of the file, which may hold sign-in data, so a Stop names the
            line that is wrong and quotes nothing.
        name: of the file.
    """
    try:
        return yaml.load(text, Loader=Values)
    except NoValue as error:
        raise Stop(f"{name}, line {error.problem_mark.line + 1}: there is no such {error.problem}; correct it, or put quotes around a text") from error
    except yaml.reader.ReaderError as error:
        raise Stop(f"{name}, line {text.count(chr(10), 0, error.position) + 1}: YAML allows no such control character; delete it") from error
    except yaml.YAMLError as error:
        line = f", line {error.problem_mark.line + 1}" if isinstance(error, yaml.MarkedYAMLError) and error.problem_mark else ""
        raise Stop(f"{name}{line}: this is no YAML; check the brackets, the indentation and the quotes, which a text that starts with *, & or ! needs") from error


def read(path: Path) -> dict:
    """Returns:
        The mapping a YAML file holds.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise Stop(f"{path.name} is not readable: {error.strerror}") from error
    except UnicodeDecodeError as error:
        raise Stop(f"{path.name}, line {error.object.count(bytes([10]), 0, error.start) + 1}: this is not written in UTF-8; save the file as UTF-8") from error
    found = parsed(text, path.name)
    if not isinstance(found, dict):
        raise Stop(f"{path.name} must hold a mapping")
    return found


def texts(part: object) -> list[str]:
    """Returns:
        Every key and every text in a part of the content, as written.
    """
    if isinstance(part, dict):
        return [text for key, entry in part.items() for text in (str(key), *texts(entry))]
    if isinstance(part, list):
        return [text for entry in part for text in texts(entry)]
    return [str(part)]


def written(found: dict) -> dict[str, str]:
    """Args:
        found: read() of a content file nobody checked yet.

    Returns:
        Per slide and once for the rest its texts().
    """
    slides = found["slides"] if isinstance(found.get("slides"), list) else []
    told = {"the deck": texts({key: part for key, part in found.items() if key != "slides" or not slides})}
    for number, slide in enumerate(slides, 1):
        name = slide["id"] if isinstance(slide, dict) and ID.fullmatch(str(slide.get("id"))) else f"number {number}"
        told.setdefault(f"slide {name}", []).extend(texts(slide))
    return {place: "\n".join(said) for place, said in told.items()}


def same(one: object, other: object, place: str) -> None:
    """Args:
        one: a part of the first language.
        other: the same part of the second one.
        place: where both stand, for the message of a Stop.
    """
    if isinstance(one, dict) and isinstance(other, dict):
        for mine, yours, missing in ((one, other, LANGUAGES[1]), (other, one, LANGUAGES[0])):
            gone = sorted(set(mine) - set(yours), key=str)
            if gone:
                raise Stop(f"{place}: {gone[0]} is missing in {missing}")
        for key in one:
            same(one[key], other[key], f"{place}, {key}")
    elif isinstance(one, list) and isinstance(other, list):
        if len(one) != len(other):
            raise Stop(f"{place}: {len(one)} entries in {LANGUAGES[0]} and {len(other)} in {LANGUAGES[1]}")
        for number, pair in enumerate(zip(one, other, strict=True), 1):
            same(*pair, f"{place} {number}")
    else:
        worded(one, other, place)


def worded(one: object, other: object, place: str) -> None:
    """Raises:
        Stop: one language has no text here; a cell both leave empty is meant.
    """
    if one == other == "":
        return
    for text, language in zip((one, other), LANGUAGES, strict=True):
        if text is None or isinstance(text, (dict, list)) or not str(text).strip():
            raise Stop(f"{place}: no text in {language}")


def both(part: dict, place: str) -> None:
    for language in LANGUAGES:
        if not isinstance(part.get(language), dict):
            raise Stop(f"{place}: no translation for {language}")
    same(part[LANGUAGES[0]], part[LANGUAGES[1]], place)


def known(part: dict, keys: set[str], place: str) -> None:
    extra = sorted(set(part) - keys, key=str)
    if extra:
        raise Stop(f"{place}: unknown key {extra[0]}; known: {', '.join(sorted(keys))}")


def shaped(value: object, shape: object, place: str) -> None:
    """Args:
        shape: TEXT, MAYBE for one that may be empty, FLAG, a list with the
            shape of each entry, or a mapping with the shape behind each key;
            only the OPTIONAL ones may be missing.

    Raises:
        Stop: the value is built another way, so a part of it would be lost
            or shown letter by letter.
    """
    if shape in (TEXT, MAYBE):
        if not isinstance(value, str):
            raise Stop(f"{place}: must be a text; a number, a date, yes or no needs quotes")
        if shape == TEXT and not value.strip():
            raise Stop(f"{place}: must not be empty")
    elif shape == FLAG:
        if not isinstance(value, bool):
            raise Stop(f"{place}: must be true or false")
    elif isinstance(shape, list):
        if not isinstance(value, list):
            raise Stop(f"{place}: must be a list")
        for number, entry in enumerate(value, 1):
            shaped(entry, shape[0], f"{place} {number}")
    else:
        mapped(value, shape, place)


def mapped(value: object, shape: dict, place: str) -> None:
    if not isinstance(value, dict):
        raise Stop(f"{place}: must be a mapping")
    known(value, set(shape), place)
    lacking = sorted(set(shape) - set(value) - OPTIONAL)
    if lacking:
        raise Stop(f"{place}: {lacking[0]} is missing")
    for key, entry in value.items():
        shaped(entry, shape[key], f"{place}, {key}")


def parts(part: dict, shapes: dict, place: str) -> None:
    """Checks each key of the part that shapes names; the others stay unread."""
    for key, value in part.items():
        if key in shapes:
            shaped(value, shapes[key], f"{place}, {key}")


def quiz(slide: dict, place: str) -> None:
    answers = slide[LANGUAGES[0]]["quiz"]["answers"]
    right = slide.get("right")
    if len(answers) > len(LETTERS):
        raise Stop(f"{place}: {len(answers)} answers are too many for a quiz, {len(LETTERS)} have a letter")
    if type(right) is not int or not 1 <= right <= len(answers):
        raise Stop(f"{place}: right must be the number of one of the answers")


def excerpted(snippet: dict, place: str) -> None:
    if not snippet["parts"]:
        raise Stop(f"{place}: the excerpt of {snippet['path']} has no parts; name the first and the last text of at least one")
    if any(len(part) != PAIR for part in snippet["parts"]):
        raise Stop(f"{place}: each part of {snippet['path']} needs its first and its last text")


def homeless(slide: dict, place: str) -> None:
    """Raises:
        Stop: a part stands there without the one that shows it, so nobody
            would ever see it.
    """
    words = slide[LANGUAGES[0]]
    for lost, needed, there in (("say", "a picture", "picture" in slide), ("bars", "the bars of the slide itself", "bars" in slide)):
        if lost in words and not there:
            raise Stop(f"{place}: {lost} needs {needed}, or its words are lost")
    if "right" in slide and "quiz" not in words:
        raise Stop(f"{place}: right needs a quiz")


def titled(words: dict, place: str) -> None:
    if "title" not in words:
        raise Stop(f"{place}: no title")


def checked(slide: object, number: int, file: str) -> dict:
    place = f"{file}, slide {slide['id']}" if isinstance(slide, dict) and "id" in slide else f"{file}, slide number {number}"
    if not isinstance(slide, dict) or not ID.fullmatch(str(slide.get("id"))):
        raise Stop(f"{place}: needs an id of small letters, digits and dashes")
    known(slide, SLIDE_KEYS, place)
    both(slide, place)
    parts(slide, SHOWN, place)
    for language in LANGUAGES:
        known(slide[language], set(SAID), f"{place}, {language}")
        parts(slide[language], SAID, f"{place}, {language}")
        titled(slide[language], place)
    if "picture" in slide and slide["picture"] not in ROLES:
        raise Stop(f"{place}: picture must be one of {', '.join(ROLES)}")
    homeless(slide, place)
    if "quiz" in slide[LANGUAGES[0]]:
        quiz(slide, place)
    if "code" in slide:
        excerpted(slide["code"], place)
    return slide


def framed(found: dict, path: Path) -> None:
    """Raises:
        Stop: a word around the slides, the theme or the glossary is wrong.
    """
    known(found, DECK_KEYS, path.name)
    both(found, path.name)
    lacking = sorted({"brand", "home", "theme", "slides"} - set(found))
    if lacking:
        raise Stop(f"{path.name}: {lacking[0]} is missing")
    parts(found, AROUND, path.name)
    for language in LANGUAGES:
        mapped(found[language], DECK_WORDS, f"{path.name}, {language}")
    if not found["home"].startswith("https://"):
        raise Stop(f"{path.name}, home: must be an https:// address")
    if found["theme"] not in THEMES:
        raise Stop(f"{path.name}: theme must be one of {', '.join(THEMES)}")
    if "checked" in found and not (isinstance(found["checked"], str) and found["checked"].strip()):
        raise Stop(f"{path.name}: checked must be the name of the person who read and checked the deck; leave the key out when nobody did")


def asked(slides: list[dict], path: Path) -> None:
    """Raises:
        Stop: two slides share an id, or the quiz has not QUESTIONS of them.
    """
    names = [slide["id"] for slide in slides]
    twice = next((name for name in names if names.count(name) > 1), None)
    if twice:
        raise Stop(f"slide {twice}: two slides share this id")
    questions = sum("quiz" in slide[LANGUAGES[0]] for slide in slides)
    if questions != QUESTIONS:
        raise Stop(f"{path.name}: the quiz needs {QUESTIONS} questions, not {questions}")


def load(found: dict, path: Path) -> dict:
    """Args:
        found: read() of the path.

    Returns:
        The content of one deck; both languages have the same slides with the
        same parts.
    """
    framed(found, path)
    if not isinstance(found["slides"], list):
        raise Stop(f"{path.name}: no slides")
    asked([checked(slide, number, path.name) for number, slide in enumerate(found["slides"], 1)], path)
    return found
