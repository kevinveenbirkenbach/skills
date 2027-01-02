"""Returns:
    DIFF_LIMIT: bytes of JSON-encoded patch text one review diff carries, in
        the client that builds it and the hub that takes it.
    DIFF_BODY_LIMIT: bytes of request body the hub reads for an ask or a
        review request; the client sends a larger one without its diff.
    FILE_CAP: files one review diff lists; the client builds no diff of more.
    PATH_LIMIT: characters of a path the hub takes, a diff path included;
        the client builds no diff with a longer one.
    NOTES_LIMIT: characters of review notes the hub takes; the client refuses
        longer notes instead of cutting them.
    COMMIT_MESSAGE_LIMIT: bytes of UTF-8 text of the commit message a commit
        ask's -F file holds (staged_diff.message_text()), the most the hook
        reads and the hub takes as the ask's message.
    NO_DIFF_LIMIT: characters of the reason a commit ask carries instead of
        its diff; the hook cuts a longer one, the hub refuses it.
    WITHHELD: the note of a diff entry that ships without its patch because
        no secret rule loads to mask it.
    MASKED: the note of a diff entry whose patch reads MASK for every secret
        rule match and every armour block line.
    MASK: what stands for a masked span in a patch whose clear text is
        token-shaped (TOKEN, which takes no ":", "/" or "@", so a URL never
        is); MASK_TEXT for any other masked span, which
        the page never lets stay masked at Grant (239 decision 6).
    UNSHOWN: the notes of a text file that ships without its patch: past
        DIFF_LIMIT, a text side over the blob limit, a path the sandbox
        denies, or EXTERNAL: a Git LFS pointer, a .lfsconfig, or a
        .gitattributes change adding a filter= or working-tree-encoding
        line, whose committed bytes are not what checkout writes; the card
        names every such file and why before Accept, and the reviewed tree
        binds its bytes.
    GITLINK_NOTE: the note of a submodule entry whose new side is a commit
        id: its patch names that commit, whose code the review never shows.
    BINARY_CHANGES: per git status of an opaque file the word its note
        shows for it.
    BINARY: the note of an opaque file (status B), naming its change of
        BINARY_CHANGES, its size in bytes and its whole sha256
        (seen.bare_hash()); the tree binds it.
    OPAQUE: per file extension a diff may ship as opaque (status B, no
        patch), the magic bytes that make a side one: alternatives, each a
        tuple of (offset, bytes) that must all match. Only a side of mode
        100644 without a "#!" prefix and with a NUL or a byte that is no
        UTF-8 in its probe counts; every other file is text. Archives and
        databases are not listed: their members would sign unseen. A kind
        of OPAQUE ships opaque only while the never-diff list in force
        lists it too.
    extension: the lowercased extension of a path's file name, "" without
        one, the key OPAQUE is looked up by.
    NEVER_DIFF: the default never-diff list, the globs of the files that
        ship opaque (status B, size and sha256, never a patch; of them only
        a picture travels beside the diff, imageparts.py) under the same
        mode, "#!" and probe checks as OPAQUE, a kind of OPAQUE only with
        its magic bytes: one glob per kind of OPAQUE
        (images, 3D models, fonts, audio, video, pdf), so every default
        kind is magic-checked; never an archive, a lockfile or any text, so
        a supply-chain change always shows. The operator edits the list in
        Controls › Diffs (settings diffs.never); the hub mirrors it into
        NEVER_FILE of the council for the diff builders. A glob the
        operator adds for a kind without magic bytes rests on the probe
        check alone.
    NEVER_FILE: the council file holding the never-diff list in force.
    NEVER_CAP: the most globs the never-diff list holds.
    NEVER_GLOB: the regex every glob of it matches: 1 to 200 characters
        without a control character.
    never_problem: why a value is no never-diff list, None for one.
    never_listed: whether a glob of a never-diff list matches the whole
        path, case-insensitively, * standing for any run of characters,
        / included, and ? for one; page-diff.js neverListed() matches alike.
    SEALED_LIMIT: bytes of JSON-encoded clear patch text of the masked and
        withheld files one request carries apart from its diff, for a
        signed reveal.
    FILES_LIMIT: bytes of JSON-encoded whole file text, old and new side,
        one request carries for the File mode of requirement 116; masked as
        its patch, never of a withheld or binary file.
    GIT_GRANTS: git-grants.json, the one allow-list of shell lines that
        reach git which the hook (git_lines.git_grant()) and the page
        (page-inbox.js gitGrant(), served as the git-grants element) read,
        a git line off it staying with Claude Code's dialog, never a raw
        card (git_lines.raw_card()), and the one list of programs the rule
        matcher (rule_match) reads:
        commit, the reviewed commit verb; globals, the git options allowed
        before a verb; hardened, the options the hook puts right after the
        git word of a granted read-only call (git_lines.hardened_line(),
        page-inbox.js hardenedLine()); verbs, each read-only built-in by name with {} for
        any word but refused_long and refused_short, {"options", "operands"}
        for a closed option set whose operands pass when operands is true or
        one of its words is given, or {"forms": {first word: spec}}, ""
        for none; an entry or form may name hardened, the options the hook
        puts right after the verb or the form's word
        (git_lines.verb_hardened(), page-inbox.js verbHardened());
        refused_long, long option names refused with every
        abbreviation git expands to them; refused_short, letters a short
        option word may not hold; prefixes, the builtins that run a builtin
        by its name; launchers, the other words that run what follows as a
        program, each of whose words is then a command word too; root, the
        programs that run a command as root; interpreters, the other
        programs that run text or input as code, never granted in a command
        word; evaluators, the builtins that run text as code; setters, the
        builtins that set variables, traps or builtins; stateful, the other
        builtins that change the shell the later commands run in; builtins,
        the other builtins never granted as the command bash runs; runners,
        programs whose operands or input are code; filters, the programs a
        rule may cover after a |; warnings, per label the regex of a command
        no rule allows (signing.WARNINGS); version, the suffix named() drops
        from a program's name.
    LAUNCHING: the GIT_GRANTS lists of words after which a program follows.
    SHELLS: the GIT_GRANTS lists of programs never granted in a command word.
    BUILTINS: the GIT_GRANTS lists of builtins never granted as the command.
    CODE: the GIT_GRANTS lists of programs whose operands are code.
    named: whether a program word names an entry of GIT_GRANTS lists.
    WORD: the regex of the word class (‹word›) of a regex rule: one or more
        characters without a blank, quote, backslash, *, ?, [ or ~, the
        first no -.
    WIDE_WORD: the regex text of the wider word class a rule may hold,
        which tightened() reads as WORD.
    tightened: the pattern a regex rule is matched with.
    EPOCH_LIMIT: the first epoch second no time the hub or a host reader
        takes may reach: records.epoch() refuses it and every later one,
        and the host readers drop a commit, tag or CI time from it on.
"""

import json
import re
from pathlib import Path

DIFF_LIMIT = 2 << 20
FILES_LIMIT = 1 << 20
DIFF_BODY_LIMIT = 4 << 20
SEALED_LIMIT = 1 << 20
FILE_CAP = 5000
PATH_LIMIT = 4096
EPOCH_LIMIT = 10**11
NOTES_LIMIT = 100_000
COMMIT_MESSAGE_LIMIT = 20_000
NO_DIFF_LIMIT = 1000
WITHHELD = "content withheld"
MASKED = "masked"
MASK = "••••"
MASK_TEXT = "▒▒▒▒"
TOKEN = re.compile(r"[A-Za-z0-9+=_.~-]+")
OVER_DIFF = "patch not shown: over the diff limit"
OVER_BLOB = "patch not shown: file over the blob limit"
DENIED = "patch not shown: denied path"
EXTERNAL = "patch not shown: external content via LFS or a filter, not reviewed"
UNSHOWN = (OVER_DIFF, OVER_BLOB, DENIED, EXTERNAL)
GITLINK_NOTE = "external code, not reviewed"
GIT_GRANTS = json.loads(Path(__file__).with_name("git-grants.json").read_text(encoding="utf-8"))
VERSION = re.compile(GIT_GRANTS["version"])
LAUNCHING = ("prefixes", "launchers")
SHELLS = ("root", "interpreters")
BUILTINS = ("evaluators", "setters", "builtins")
CODE = (*SHELLS, "runners")
WORD = r"""[^-\s'"\\*?\[~][^\s'"\\*?\[~]*"""
WIDE_WORD = r"""[^\s'"\\]+"""
CLASS_START = re.compile(r"\[\^?\]?")
BINARY_CHANGES = {"A": "added", "D": "deleted", "M": "changed"}
BINARY = re.compile(rf"binary (?:{'|'.join(BINARY_CHANGES.values())}), [0-9]+ bytes, sha256 [0-9a-f]{{64}}")
OPAQUE_MODE = "100644"
JPEG = (((0, b"\xff\xd8\xff"),),)
TIFF = (((0, b"II*\x00"),), ((0, b"MM\x00*"),))
OPAQUE = {
    "png": (((0, b"\x89PNG\r\n\x1a\n"),),),
    "jpg": JPEG,
    "jpeg": JPEG,
    "gif": (((0, b"GIF87a"),), ((0, b"GIF89a"),)),
    "webp": (((0, b"RIFF"), (8, b"WEBP")),),
    "ico": (((0, b"\x00\x00\x01\x00"),),),
    "bmp": (((0, b"BM"),),),
    "pdf": (((0, b"%PDF-"),),),
    "woff": (((0, b"wOFF"),),),
    "woff2": (((0, b"wOF2"),),),
    "ttf": (((0, b"\x00\x01\x00\x00"),), ((0, b"true"),)),
    "otf": (((0, b"OTTO"),),),
    "mp3": (((0, b"ID3"),), ((0, b"\xff\xfb"),), ((0, b"\xff\xf3"),), ((0, b"\xff\xf2"),)),
    "mp4": (((4, b"ftyp"),),),
    "ogg": (((0, b"OggS"),),),
    "wav": (((0, b"RIFF"), (8, b"WAVE")),),
    "webm": (((0, b"\x1a\x45\xdf\xa3"),),),
    "glb": (((0, b"glTF"),),),
    "fbx": (((0, b"Kaydara FBX Binary"),),),
    "blend": (((0, b"BLENDER"),),),
    "usdc": (((0, b"PXR-USDC"),),),
    "ktx2": (((0, b"\xabKTX 20\xbb"),),),
    "exr": (((0, b"\x76\x2f\x31\x01"),),),
    "tif": TIFF,
    "tiff": TIFF,
    "psd": (((0, b"8BPS"),),),
    "avif": (((4, b"ftypavi"),),),
    "heic": (((4, b"ftypheic"),), ((4, b"ftypmif1"),)),
    "flac": (((0, b"fLaC"),),),
    "m4a": (((4, b"ftyp"),),),
    "opus": (((0, b"OggS"),),),
    "mov": (((4, b"ftyp"),), ((4, b"moov"),)),
    "m4v": (((4, b"ftyp"),),),
    "mkv": (((0, b"\x1a\x45\xdf\xa3"),),),
    "avi": (((0, b"RIFF"), (8, b"AVI ")),),
}
NEVER_DIFF = tuple(f"*.{kind}" for kind in OPAQUE)
NEVER_FILE = "never-diff.json"
NEVER_CAP = 200
NEVER_GLOB = re.compile(r"[^\x00-\x1f\x7f]{1,200}")


def extension(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name.lstrip(".") else ""


def never_problem(value: object) -> str | None:
    if not isinstance(value, list) or len(value) > NEVER_CAP:
        return f"the never-diff list must be a list of at most {NEVER_CAP} globs"
    if not all(isinstance(glob, str) and NEVER_GLOB.fullmatch(glob) for glob in value) or len(set(value)) != len(value):
        return "every never-diff glob must be distinct, 1 to 200 characters without a control character"
    return None


def never_listed(path: str, globs: list[str] | tuple[str, ...]) -> bool:
    return any(re.fullmatch("".join(".*" if char == "*" else "." if char == "?" else re.escape(char) for char in glob), path, re.IGNORECASE | re.DOTALL) for glob in globs)


def named(word: str, *keys: str) -> bool:
    """Args:
        word: a word as bash passes it on.
        keys: the GIT_GRANTS lists to look it up in.

    Returns:
        Whether its base name, or that name without a VERSION suffix
        (zsh-5.9.2, python3.12, ksh93), is an entry of one of them.
    """
    name = word.rpartition("/")[2]
    return any(found in GIT_GRANTS[key] for key in keys for found in (name, VERSION.sub("", name)))


def tightened(pattern: str) -> str:
    """Args:
        pattern: the pattern of a regex rule as signed.

    Returns:
        The pattern with each WIDE_WORD that stands outside a character
        class written as WORD.
    """
    parts, index, inside = [], 0, False
    while index < len(pattern):
        if not inside and pattern.startswith(WIDE_WORD, index):
            parts.append(WORD)
            index += len(WIDE_WORD)
            continue
        char = pattern[index]
        size = 2 if char == "\\" else len(CLASS_START.match(pattern, index).group()) if char == "[" and not inside else 1
        inside = char != "]" if inside else char == "["
        parts.append(pattern[index : index + size])
        index += size
    return "".join(parts)
