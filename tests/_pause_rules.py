from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from dataclasses import dataclass, field

JS_TOKEN = re.compile(
    r"""(?P<space>\s+|//[^\n]*|/\*.*?\*/)
      |(?P<text>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')
      |(?P<number>\d[\w.]*)
      |(?P<word>[\w$@]+)
      |(?P<mark>=>|&&|\|\||[^\w\s])""",
    re.VERBOSE | re.DOTALL,
)
REGEX = re.compile(r"/(?![*/])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
CLOSES = {"(": ")", "[": "]", "{": "}", "`": "`"}
BEFORE_REGEX = {"return", "typeof", "=>", "&&", "||", *"(,=:[!?{};+"}
CLOCKS = {"now"}
LOOPS = {"for", "while"}
REASONED = {"dwell", "painted"}
FEW_FRAMES = 6
PY_CLOCKS = ("monotonic", "time", "perf_counter")


@dataclass
class Group:
    """A bracket of the JavaScript with all between it; a template literal is one with the mark `."""

    mark: str
    at: int
    children: list[Group | tuple[str, int]] = field(default_factory=list)


@dataclass(frozen=True)
class Pause:
    line: int
    code: str
    words: str


def template_token(text: str, at: int) -> tuple[str, str]:
    """Returns the same as js_token() for a place between two backticks."""
    if text[at] == "`":
        return "close", "`"
    if text.startswith("${", at):
        return "open", "${"
    return "skip", text[at : at + 2] if text[at] == "\\" else text[at]


def regex_at(text: str, at: int, before: Group | tuple[str, int] | None) -> re.Match | None:
    """Args:
        text: JavaScript.
        at: where a token starts.
        before: the token or the bracket ahead of it.

    Returns:
        The regular expression that starts there; after a value the slash divides.
    """
    starts = before is None or (isinstance(before, tuple) and before[0] in BEFORE_REGEX)
    return REGEX.match(text, at) if starts else None


def js_token(text: str, at: int, top: Group) -> tuple[str, str]:
    """Args:
        text: JavaScript.
        at: where the token starts.
        top: the innermost bracket open there.

    Returns:
        What the token is (open, close, code or skip) and its text.
    """
    if top.mark == "`":
        return template_token(text, at)
    regex = regex_at(text, at, top.children[-1] if top.children else None)
    if regex:
        return "code", regex.group()
    found = JS_TOKEN.match(text, at)
    if not found:
        return "skip", text[at]
    token = found.group()
    if found.lastgroup == "space":
        return "skip", token
    if token in CLOSES:
        return "open", token
    return "close" if token in CLOSES.values() else "code", token


def js_tree(text: str) -> Group:
    """Args:
        text: JavaScript, also a fragment whose brackets do not all close.

    Returns:
        The tokens of text, everything between two brackets as one Group.
    """
    root = Group("", 0)
    stack = [root]
    at = 0
    while at < len(text):
        top = stack[-1]
        kind, token = js_token(text, at, top)
        if kind == "open":
            stack.append(Group(token[-1], at))
            top.children.append(stack[-1])
        elif kind == "close" and CLOSES.get(top.mark) == token:
            stack.pop()
        elif kind == "code":
            top.children.append((token, at))
        at += len(token)
    return root


def calls(group: Group) -> Iterator[str]:
    """Returns the names of all calls in group."""
    for index, child in enumerate(group.children):
        if isinstance(child, Group):
            before = group.children[index - 1] if index else None
            if child.mark == "(" and isinstance(before, tuple) and re.match(r"[\w$]", before[0]):
                yield before[0]
            yield from calls(child)


def leaves(body: Group) -> bool:
    """Returns:
        Whether the braces of a loop end it from inside; what a function within them returns does not.
    """
    for index, child in enumerate(body.children):
        if isinstance(child, tuple) and child[0] in {"return", "break"}:
            return True
        before = body.children[index - 1] if index else None
        if isinstance(child, Group) and child.mark == "{" and not (isinstance(before, tuple) and before[0] == "=>") and leaves(child):
            return True
    return False


def looks(head: Group, body: Group) -> bool:
    """Args:
        head: the parentheses of a loop.
        body: its braces.

    Returns:
        Whether the loop looks for something and ends once it is there: its head asks the page, or its body leaves it. One
        that walks through a list does not.
    """
    marks = [child[0] for child in head.children if isinstance(child, tuple)]
    return not {"of", "in"} & set(marks) and (bool(set(calls(head)) - CLOCKS - {"sleep"}) or leaves(body))


def arguments(group: Group) -> list[list[Group | tuple[str, int]]]:
    """Returns the arguments of a call, each as its tokens."""
    found: list[list[Group | tuple[str, int]]] = [[]]
    for child in group.children:
        if isinstance(child, tuple) and child[0] == ",":
            found.append([])
        else:
            found[-1].append(child)
    return [one for one in found if one]


def reasoned(group: Group) -> bool:
    """Returns whether the call of dwell or painted in group says why the time has to pass."""
    given = arguments(group)
    why = given[1][0] if len(given) > 1 else None
    return bool(why) and (isinstance(why, Group) and why.mark == "`" or isinstance(why, tuple) and why[0][0] in "\"'" and len(why[0].strip("\"' ")) > 0)


def many(group: Group) -> bool:
    """Returns whether the call of painted in group names more than FEW_FRAMES frames."""
    given = arguments(group)
    count = given[0][0] if given else None
    return isinstance(count, tuple) and count[0].isdigit() and int(count[0]) > FEW_FRAMES


def wrong(name: str, call: Group, promised: bool, polls: bool) -> str | None:
    """Args:
        name: what is called.
        call: the parentheses of the call.
        promised: True inside the brackets of a new Promise.
        polls: True inside a loop that looks(), which may pause between two looks.

    Returns:
        What makes the call a fixed pause, None when it is none.
    """
    if name in REASONED:
        timed = name == "dwell" or many(call)
        return f"{name}() does not say why this time has to pass" if timed and not reasoned(call) else None
    if polls:
        return None
    if name == "sleep":
        return "sleep() waits for a time"
    return "a Promise over setTimeout() waits for a time" if name == "setTimeout" and promised else None


def word(child: Group | tuple[str, int]) -> str:
    return child[0] if isinstance(child, tuple) else ""


def called(group: Group, words: list[str]) -> str:
    """Returns the name that group is the parentheses of a call of, words being the two tokens ahead of it."""
    return words[-1] if words and group.mark == "(" else ""


def polling(body: Group, earlier: list[Group | tuple[str, int]]) -> bool:
    """Returns whether body is the braces of a loop that looks(), earlier being the two parts ahead of it."""
    head = earlier[-1] if len(earlier) == 2 and word(earlier[0]) in LOOPS else None
    return body.mark == "{" and isinstance(head, Group) and looks(head, body)


def js_pauses(group: Group, polls: bool, promised: bool) -> Iterator[tuple[int, str]]:
    """Args:
        group: a part of js_tree().
        polls: True inside a loop that looks().
        promised: True inside the brackets of a new Promise.

    Returns:
        Per fixed pause its offset and what is wrong with it.
    """
    for index, child in enumerate(group.children):
        if isinstance(child, tuple):
            continue
        earlier = group.children[max(0, index - 2) : index]
        words = [word(one) for one in earlier]
        why = wrong(called(child, words), child, promised, polls)
        if why:
            yield child.at, why
        yield from js_pauses(child, polls or polling(child, earlier), promised or words == ["new", "Promise"])


def entries(node: ast.AST) -> list[tuple[ast.AST | None, ast.AST]]:
    """Returns each name with its value that node gives a step: a key, an argument or an item."""
    if isinstance(node, ast.Dict):
        return list(zip(node.keys, node.values, strict=True))
    if isinstance(node, ast.Call):
        return [(ast.Constant(one.arg), one.value) for one in node.keywords]
    if isinstance(node, ast.Assign):
        return [(one.slice, node.value) for one in node.targets if isinstance(one, ast.Subscript)]
    return []


def passes(value: ast.AST) -> bool:
    """Returns:
        Whether a step with that wait lets a time pass: 0 leaves the wait to the probe, a name stands for a number.
    """
    return not isinstance(value, ast.Constant) or (type(value.value) in {int, float} and value.value > 0)


def waited(node: ast.AST) -> list[ast.AST]:
    """Returns the value of every "wait" by which node lets a time pass."""
    return [value for name, value in entries(node) if isinstance(name, ast.Constant) and name.value == "wait" and passes(value)]


def searches(loop: ast.While | ast.For) -> bool:
    """Returns:
        Whether a loop looks for something and ends once it is there: its condition asks more than the clock, or its body
        leaves it.
    """
    asks = isinstance(loop, ast.While) and any(isinstance(one, ast.Call) and not ast.unparse(one.func).endswith(PY_CLOCKS) for one in ast.walk(loop.test))
    return asks or any(isinstance(one, ast.Return | ast.Break) for part in loop.body for one in ast.walk(part))


def slept(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and ast.unparse(node.func) in {"time.sleep", "sleep"}


def py_pauses(tree: ast.Module) -> Iterator[tuple[int, str]]:
    """Returns:
        Per time.sleep() outside a loop that looks for something, and per step that waits a time, its line and what is wrong.
        A pace handed to a loop of the code under test (sleep=...) is none.
    """

    def visit(node: ast.AST, polls: bool) -> Iterator[tuple[int, str]]:
        if isinstance(node, ast.FunctionDef | ast.Lambda):
            polls = False
        elif isinstance(node, ast.While | ast.For):
            polls = polls or searches(node)
        elif slept(node) and not polls:
            yield node.lineno, "time.sleep() waits for a time"
        yield from ((value.lineno, 'a step with a "wait" waits for a time') for value in waited(node))
        for child in ast.iter_child_nodes(node):
            if not (isinstance(child, ast.keyword) and child.arg == "sleep"):
                yield from visit(child, polls)

    return visit(tree, False)


def told(tree: ast.Module) -> set[int]:
    """Returns the ids of the docstrings, which are no code."""
    return {id(node.body[0].value) for node in ast.walk(tree) if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef) and node.body and isinstance(node.body[0], ast.Expr)}


def pauses(source: str) -> list[Pause]:
    """Args:
        source: the text of a Python module that drives a browser.

    Returns:
        Its fixed pauses, one beside a reason (dwell) and one between two looks of a poll not among them.
    """
    tree = ast.parse(source)
    lines = source.splitlines()
    skipped = told(tree)
    found = [Pause(line, lines[line - 1].strip(), why) for line, why in py_pauses(tree)]
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skipped and re.search(r"\b(?:sleep|setTimeout|dwell|painted)\(", node.value):
            for at, why in js_pauses(js_tree(node.value), polls=False, promised=False):
                shown = node.value[: at + 1].count("\n")
                found.append(Pause(node.lineno + shown, node.value.split("\n")[shown].strip(), why))
    return sorted(found, key=lambda one: one.line)
