from __future__ import annotations

import hashlib
from dataclasses import dataclass

import jinja2

SOURCES = {"css": "app.css.j2", "js": "app.js.j2", "gibberlink": "gibberlink.js.j2", "callback": "callback.js.j2"}
TYPES = {"css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8"}
DIGITS = 12
CACHE = "public, max-age=31536000, immutable"


@dataclass(frozen=True)
class Bundle:
    """Args:
        name: the file name it is served under, <stem>.<sha>.<kind> of its
            source template <stem>.<kind>.j2, <sha> being the first DIGITS
            hex digits of the body's sha256.
        body: the parts of its source template, concatenated in include order.
        content_type: the Content-Type it is served with.
    """

    name: str
    body: bytes
    content_type: str


@dataclass(frozen=True)
class Bundles:
    """Args:
        css: the hub page's stylesheet.
        js: the hub page's script.
        gibberlink: the script of the Gibberlink encoder page.
        callback: the script of the OpenProject callback page.
    """

    css: Bundle
    js: Bundle
    gibberlink: Bundle
    callback: Bundle

    def named(self, name: str) -> Bundle | None:
        return next((bundle for bundle in vars(self).values() if bundle.name == name), None)


def bundle(templates: jinja2.Environment, source: str) -> Bundle:
    stem, kind, _ = source.split(".")
    body = templates.get_template(source).render().encode("utf-8")
    return Bundle(f"{stem}.{hashlib.sha256(body).hexdigest()[:DIGITS]}.{kind}", body, TYPES[kind])


def built(templates: jinja2.Environment) -> Bundles:
    """Args:
        templates: the hub's template environment; each source of SOURCES
            names its page's style or script parts in their include order.
            Its global bundles becomes the result, so every page template
            names the bundles it loads from the one place the hub serves.

    Returns:
        The pages' stylesheet and scripts, built once at start by the hub and
        by every probe that runs a page's code.
    """
    made = Bundles(**{field: bundle(templates, source) for field, source in SOURCES.items()})
    templates.globals["bundles"] = made
    return made
