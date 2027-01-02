"""The one HTML file of a deck, both languages in it."""

from __future__ import annotations

import base64
import hashlib
import html
import re
from pathlib import Path

from comic import measured, pictures
from comic.content import LANGUAGES, LETTERS, Stop
from comic.diff import Diff, marked
from comic.text import Words, anchor, excerpt, plain

ASSETS = Path(__file__).resolve().parents[2] / "assets"
TAG = re.compile(r"<[^>]*>")
INSIDE = re.compile(r"</?(?:a|b|i|em|strong|code|span|button)\b[^>]*>")
UNSEEN = re.compile(r"<(style|script)\b.*?</\1>", re.DOTALL)
SECTION = re.compile(r'<section class="[^"]*" id="([^"]+)">(.*?)</section>', re.DOTALL)
NAMED = re.compile(r'href="(#[^"]+)"')


def texts(part: object) -> list[str]:
    """Returns:
        Every text in a part of the content, as written.
    """
    if isinstance(part, dict):
        return [text for entry in part.values() for text in texts(entry)]
    if isinstance(part, list):
        return [text for entry in part for text in texts(entry)]
    return [str(part)]


def heard(page: str) -> dict[str, str]:
    """Returns:
        Per slide, and once for the rest of the deck, what a reader sees in
        one line: no tag, no sign written as a code, no line end between two
        words that stand side by side, and no gap where a tag INSIDE a word
        makes none.
    """
    seen = UNSEEN.sub("", page)
    parts = {**{f"slide {name}": part for name, part in SECTION.findall(seen)}, "the deck": SECTION.sub("", seen)}
    return {place: " ".join(html.unescape(TAG.sub(" ", INSIDE.sub("", part))).split()) for place, part in parts.items()}


def policy(css: str, js: str) -> str:
    """Returns:
        What the page may do: show its own pictures, and use the one style and
        the one script this program wrote, each named by its sum, so nothing
        else a text may bring along ever runs.
    """
    style, script = (base64.b64encode(hashlib.sha256(part.encode()).digest()).decode() for part in (css, js))
    return f"default-src 'none'; img-src data:; style-src 'sha256-{style}'; script-src 'sha256-{script}'; base-uri 'none'; form-action 'none'"


def side(tag: str, language: str, inner: str, kind: str = "") -> str:
    """Returns:
        What only readers of the language see.
    """
    return f'<{tag} class="{" ".join(["in", *kind.split()])}" lang="{language}">{inner}</{tag}>'


class Deck:
    """Args:
        content: content.load() of the content file.
        frame: per language the words every deck has.
        drawn: pictures.styles() of the roles the deck uses.
        record: record.read() of the pull request, None for a deck
            without one.
    """

    def __init__(self, content: dict, frame: dict, drawn: dict[str, str], record: tuple[dict, Diff] | None):
        self.content, self.frame, self.drawn = content, frame, drawn
        self.facts, self.diff = (None, None) if record is None else record
        self.words = {language: self.words_in(language) for language in LANGUAGES}

    def words_in(self, language: str) -> Words:
        values = measured.values(self.facts, self.diff, self.frame[language]) if self.facts else {}
        return Words(language, self.content[language]["glossary"], values, self.target)

    def needed(self) -> tuple[dict, Diff]:
        if self.facts is None:
            raise Stop("code:, code, bars, marks and runs need a pull request")
        return self.facts, self.diff

    def target(self, url: str) -> str:
        """Returns:
            The address itself; for `code:PATH` or `code:PATH#TEXT` the one of
            the file, or of its first line with that text, at the head of the
            pull request.
        """
        if not url.startswith("code:"):
            return url
        facts, diff = self.needed()
        path, _, text = url.removeprefix("code:").partition("#")
        diff.lines(path)
        return f"https://github.com/{facts['repository']}/blob/{facts['head']}/{path}{f'#L{diff.place(path, text)}' if text else ''}"

    def code(self, snippet: dict, language: str) -> str:
        _, diff = self.needed()
        parts, path = diff.excerpt(snippet), snippet["path"]
        place = f"{self.target(f'code:{path}')}#L{parts[0][0].number}-L{parts[-1][-1].number}"
        name = html.escape(path.rsplit("/", 1)[-1])
        return f'<figure class="code"><figcaption><b>{name}</b>{anchor(place, html.escape(self.frame[language]["real"]))}</figcaption><pre tabindex="0">{excerpt(parts, marked(snippet))}</pre></figure>'

    def shown(self, slide: dict, language: str) -> list[str]:
        """Returns:
            What the slide takes from the change itself.
        """
        words, frame, out = self.words[language], self.frame[language], []
        if "code" in slide:
            out.append(self.code(slide["code"], language))
        if "bars" in slide:
            out.append(measured.bars(frame, measured.groups(slide["bars"], self.needed()[1]), slide[language]["bars"], words))
        if slide.get("marks"):
            out.append(measured.marks_table(frame, self.needed()[0], words))
        if slide.get("runs"):
            out.append(measured.runs_table(frame, self.needed()[0]))
        return out

    def quiz(self, slide: dict, language: str) -> str:
        words, frame, quiz = self.words[language], self.frame[language], slide[language]["quiz"]
        answers = "".join(
            f'<button class="answer{" right" if number == slide["right"] else ""}" data-answer="{number}"><b>{LETTERS[number - 1]}</b><span>{words.text(answer)}</span></button>'
            for number, answer in enumerate(quiz["answers"], 1)
        )
        why = words.text(quiz["why"])
        verdicts = "".join(f'<template class="{kind}"><strong>{html.escape(frame[kind])}</strong> {why}</template>' for kind in ("yes", "no"))
        return f'<div class="quiz">{answers}{verdicts}<p class="why" role="status"></p></div>'

    def body(self, slide: dict, language: str) -> str:
        words, said = self.words[language], slide[language]
        out = [f'<p class="lead">{words.text(said["lead"])}</p>'] if "lead" in said else []
        out += self.shown(slide, language)
        out += [words.pairs(said[kind], kind) for kind in ("cards", "steps") if kind in said]
        if "quiz" in said:
            out.append(self.quiz(slide, language))
        if "table" in said:
            out.append(words.table(said["table"]["head"], said["table"]["rows"]))
        if "points" in said:
            out.append(words.items(said["points"], "ol" if slide.get("numbered") else "ul"))
        if "note" in said:
            out.append(f'<p class="note">{words.text(said["note"])}</p>')
        return f'<div class="body">{"".join(out)}</div>'

    def figure(self, slide: dict) -> str:
        """Returns:
            The picture of the slide's role with what it shows and the mark
            that an AI made it, a plain area without one.
        """
        if "picture" not in slide:
            return ""
        role = slide["picture"]
        say = "".join(side("p", language, self.words[language].text(slide[language]["say"]), "say") for language in LANGUAGES if "say" in slide[language])
        if role not in self.drawn:
            return f'<aside class="figure">{say}<div class="panel plain"></div></aside>'
        told = "".join(side("span", language, html.escape(self.frame[language]["pictures"][self.content["theme"]][role]), "unseen") for language in LANGUAGES)
        mark = "".join(side("span", language, html.escape(self.frame[language]["made"])) for language in LANGUAGES)
        return f'<aside class="figure">{say}<div class="panel picture-{role}" data-digital-source-type="{pictures.MADE_BY_AI}">{told}<small class="made">{mark}</small></div></aside>'

    def origin(self, language: str) -> str:
        """Returns:
            That an AI made the text and the pictures, whatever the author
            wrote, and behind it who read and checked them, when somebody did.
        """
        frame = self.frame[language]
        by = f"{frame['generated']}, {frame['checked']} {self.content['checked'].strip()}" if "checked" in self.content else frame["generated"]
        return html.escape(by)

    def slide(self, number: int, slide: dict) -> str:
        figure, level = self.figure(slide), "h1" if number == 1 else "h2"
        sides = []
        for language in LANGUAGES:
            said, words = slide[language], self.words[language]
            chapter = f'<p class="chapter">{words.text(said["chapter"])}</p>' if "chapter" in said else ""
            origin = f'<p class="generated">{self.origin(language)}</p>' if number == 1 else ""
            sides.append(side("div", language, f'<header>{chapter}<{level}>{words.text(said["title"])}</{level}>{origin}</header>{self.body(slide, language)}', "side"))
        kinds = " ".join(kind for kind in ("slide", "cover" if number == 1 else "", slide.get("kind", ""), "with-figure" if figure else "") if kind)
        return f'<section class="{html.escape(kinds)}" id="{slide["id"]}"><div class="stage">{"".join(sides)}{figure}</div></section>'

    def slides(self) -> str:
        """Returns:
            Every slide; a Stop inside one names it.
        """
        out = []
        for number, slide in enumerate(self.content["slides"], 1):
            try:
                out.append(self.slide(number, slide))
            except Stop as stop:
                raise Stop(f"slide {slide['id']}: {stop}") from stop
            except KeyError as lost:
                raise Stop(f"slide {slide['id']}: {lost.args[0]} is missing") from lost
        return "".join(out)

    def cards(self, language: str) -> str:
        words = self.words[language]
        return "".join(
            f'<div class="word-card" id="word-{language}-{number}" popover><h3>{html.escape(str(entry["word"]))}</h3><p>{words.text(entry["meaning"])}</p></div>'
            for number, entry in enumerate(words.glossary)
        )

    def index(self, language: str) -> str:
        rows = "".join(f'<li><a href="#{slide["id"]}">{plain(self.words[language].text(slide[language]["title"]))}</a></li>' for slide in self.content["slides"])
        return side("div", language, f'<h2>{html.escape(self.frame[language]["contents"])}</h2><ol>{rows}</ol>')

    def label(self, key: str, kind: str = "") -> str:
        return "".join(side("span", language, html.escape(self.frame[language][key]), kind) for language in LANGUAGES)

    def said(self) -> dict[str, list[str]]:
        """Returns:
            Per slide, once for the deck and once for the record, each text
            as somebody wrote it.
        """
        around = {key: part for key, part in self.content.items() if key != "slides"}
        found = {"the deck": texts(around)}
        for slide in self.content["slides"]:
            found[f"slide {slide['id']}"] = texts(slide)
        if self.facts is not None:
            found["the record"] = texts([self.facts["commits"], self.facts["runs"]])
        return found

    def page(self) -> str:
        """Returns:
            The whole file; Stop for a link to a slide that does not exist.
        """
        first, slides = self.content[LANGUAGES[0]], self.slides()
        cards = "".join(self.cards(language) for language in LANGUAGES)
        names = {f"#{slide['id']}" for slide in self.content["slides"]}
        wrong = sorted(set(NAMED.findall(slides + cards)) - names)
        if wrong:
            raise Stop(f"{wrong[0]}: no slide has this id")
        note = "".join(side("span", language, self.origin(language)) for language in LANGUAGES)
        css, js = (ASSETS / "deck.css").read_text(encoding="utf-8") + "\n".join(self.drawn.values()), (ASSETS / "deck.js").read_text(encoding="utf-8")
        return (ASSETS / "deck.html").read_text(encoding="utf-8").format(
            language=LANGUAGES[0], theme=self.content["theme"], title=html.escape(first["title"]), about=html.escape(first["about"]),
            titles="".join(f' data-title-{language}="{html.escape(self.content[language]["title"])}"' for language in LANGUAGES),
            policy=policy(css, js), css=css, js=js, slides=slides, cards=cards, index="".join(self.index(language) for language in LANGUAGES), count=len(names),
            home=anchor(self.content["home"], html.escape(self.content["brand"])), note=note,
            contents=self.label("contents"), other=self.label("other"), back=self.label("previous", "unseen"), following=self.label("following", "unseen"), slide=self.label("slide", "unseen"),
            source=pictures.MADE_BY_AI,
        )
