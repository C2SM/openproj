"""Markdown to HTML, with this app's PR references, assets and task lists."""

from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Sequence
from functools import lru_cache
from html import escape
from typing import NamedTuple

from latex2mathml.converter import convert as _latex_to_mathml
from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML
from markdown_it.rules_core import StateCore
from markdown_it.token import Token
from markupsafe import Markup
from mdit_py_plugins.attrs import attrs_plugin
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.tasklists import tasklists_plugin
from pygments import highlight
from pygments.filter import Filter
from pygments.lexer import Lexer
from pygments.lexers import get_lexer_by_name
from pygments.token import Name
from pygments.util import ClassNotFound

from ..model import (
    ID_PATTERN,
    Record,
    closed_without_a_pr,
    pr_reference,
    without_comments,
    without_comments_mapped,
)
from .shell import ROUTES, STATIC, Links
from .styles import CODE_FORMATTER
from .tokens import NO_PR_SAID

# Commonmark, plus the two things people were already typing and getting back as
# punctuation. `~~dropped~~` rendered as four literal tildes and `- [ ] a task`
# as the literal text `[ ]`, because commonmark has neither — so a struck-out
# line read as emphasis nobody could see, and a checklist, which is what the
# Progress section of a pitch is made of, read as a bullet with a box drawn in
# ASCII. Both are GitHub's spelling and HackMD's, which is where these documents
# were written before they were migrated here.
#
# The plugin is a dependency and not a hand-rolled rule for the reason
# `AGENTS.md` gives: `mdit-py-plugins` is markdown-it-py's own companion package,
# it costs the browser nothing at all, and a second implementation of the one
# checkbox syntax is a second thing to keep in step with the parser under it.
# The two attributes a figure may carry, and the only shapes their values may
# take. An allowlist twice over: the name has to be in this map and the value has
# to match this pattern, or the attribute is dropped.
#
# Written as a size rather than as free CSS. `{width=60%}` becomes
# `style="width: 60%"`, and because the value is bounded to digits and one of
# three units it cannot carry a `;`, a quote or a second declaration — so this is
# an allowlist and not an escape, which is the rule this repository keeps: there
# is no denylist of CSS spellings that is ever finished.
#
# Three digits, because a figure wider than 999 of anything is not a figure.
_ATTR_SAFE = re.compile(r"\A[0-9]{1,3}(?:%|px|rem)?\Z")
_ATTR_KEEP = ("width", "height")


def _with_unit(value: str) -> str:
    """A bare number means per cent, which is what a figure on a slide wants.

    `{width=60}` is what somebody types, and it is the only spelling that works
    UNQUOTED: the plugin's inline attribute syntax ends a bare value at the first
    character that is not word-ish, so `{width=60%}` parses as no attribute at
    all and prints as literal text. `{width="60%"}` works and is two more
    keystrokes for the thing people will write most often.

    Per cent and not pixels, because a slide is scaled: everything on it is laid
    out in one 1280x720 space and then multiplied to fit a thumbnail, a preview
    pane or a wall, so a width relative to the sheet is the only one that means
    the same thing at all four sizes. `px` and `rem` are still accepted for
    somebody who wants a figure at a fixed size, and they scale with the rest.
    """
    return value + "%" if value.isdigit() else value


# A CapWords name, which has a lower-case letter somewhere, and an ALL_CAPS one,
# which has none: the two patterns tree-sitter's own Python query uses for a type
# and a constant, because the language itself says neither.
_TYPE_NAME = re.compile(r"[A-Z]\w*[a-z]\w*")
_CONSTANT_NAME = re.compile(r"[A-Z][A-Z0-9_]*")


class _PythonShapes(Filter):
    """What a Python name is, where Pygments calls every one of them `Name`.

    jcanton, 2026-09-24, beside the same record in LazyVim: in the preview only
    the keywords and the strings had colour, and `Annotated`, `EdgeKField`,
    `quantity(` and `units=` were all the body ink. Pygments' lexer is a lexer and
    knows no more than the characters; tree-sitter, which LazyVim draws with,
    parses, and then still reaches for a regular expression to tell a type from a
    variable. So the stream is read with one token either side, and a plain
    `Name` becomes:

    * a keyword argument — after `(` or `,` and before a lone `=`;
    * a type — CapWords; and a constant — ALL_CAPS;
    * a call — before `(`.

    Each lands on a branch `_CODE_COLOURS` already colours, so nothing new is
    asked of a scheme. A bare variable stays ink, which is the argument
    `_CODE_COLOURS` makes for leaving `Name` out. The editor draws the same four
    shapes by the same patterns (`markdownMode`, `render/editor.py`), so the two
    panes of the split agree about a word.
    """

    def filter(self, lexer, stream):
        tokens = list(stream)
        solid = [at for at, (_, value) in enumerate(tokens) if value.strip()]
        before = {here: tokens[there][1] for there, here in zip(solid, solid[1:], strict=False)}
        after = {here: tokens[there][1] for here, there in zip(solid, solid[1:], strict=False)}
        for at, (kind, value) in enumerate(tokens):
            if kind is Name:
                kind = _shape_of(value, before.get(at, ""), after.get(at, ""))
            yield kind, value


def _shape_of(name: str, before: str, after: str):
    if after == "=" and before in ("(", ","):
        return Name.Variable
    if _TYPE_NAME.fullmatch(name):
        return Name.Class
    if _CONSTANT_NAME.fullmatch(name):
        return Name.Constant
    if after == "(":
        return Name.Function
    return Name


@lru_cache(maxsize=64)
def _lexer_for(language: str) -> Lexer | None:
    """The lexer for an info string's first word, or None if there is not one.

    **No guessing.** Pygments will happily analyse an unlabelled block and return
    its best guess, and a shell session mis-guessed as Perl is a fence coloured
    confidently and wrongly — worse than the plain one it replaced, because the
    colours read as information. A fence says what it is or it stays ink.

    Cached because the alternative is a lexer built per fence per render, and the
    Help page alone draws a dozen; `get_lexer_by_name` walks Pygments' whole
    registry of aliases on a miss.
    """
    try:
        lexer = get_lexer_by_name(language, stripnl=False)
    except ClassNotFound:
        return None
    if "python" in lexer.aliases:
        lexer.add_filter(_PythonShapes())
    return lexer


def _highlighted(code: str, language: str, attrs: str) -> str:
    """A fence's contents as Pygments spans, or "" to leave it as plain text.

    **Wired as markdown-it's `highlight` option and not as another render rule**,
    which was the first shape and was wrong in a way nothing on the Help page
    would have shown: a rule that builds its own `<pre><code>` drops the token's
    attributes, and `data-startline` is one of them. That attribute is how the
    record page scrolls the preview to the line you are writing (`detail.py`,
    `[data-startline]`), so hand-building the tag would have silently desynced
    the preview at every code block in a shaping document. Returning the inner
    HTML and letting markdown-it write the tag keeps the attributes, the language
    class and the escaping rules all in one place — theirs.

    **Highlighted on the server, and this is the trade the mermaid bundle lost.**
    A highlighter in the browser is another megabyte fetched onto a page held to
    `default-src 'none'`; Pygments runs here and what reaches the reader is spans
    and a stylesheet. Unlike the diagram above it therefore works identically in
    the static export, which has no server to ask.

    **No guessing**, which is why an unlabelled fence returns "". Pygments will
    analyse an unlabelled block and return its best guess, and a shell session
    mis-guessed as Perl is a fence coloured confidently and wrongly — worse than
    the plain one it replaced, because the colours read as information.

    The empty string and not the escaped code: markdown-it falls back to its own
    escaping when `highlight` gives it nothing, so declining here is one branch
    and not a second copy of an escaper.
    """
    lexer = _lexer_for(language) if language else None
    return highlight(code, lexer, CODE_FORMATTER) if lexer is not None else ""


# --- maths -------------------------------------------------------------------
#
# `$\Delta t$` and `$$ … $$`, drawn as MathML by the server. jcanton asked for it
# on 2026-09-18: "do we have latex math support in the md preview? if not we
# should introduce it so we can type equations in $\Delta t$ form" — the plan is
# a physicist's, and a pitch about a solver that cannot write a timestep is a
# pitch written somewhere else.
#
# **MathML and not a JavaScript typesetter**, chosen with him: KaTeX is ~270KB of
# script and ~1.1MB of woff2, vendored into `static/` on every page that can show
# a document, and `AGENTS.md` says what this repository thinks of carrying that.
# MathML is drawn by the browser — Chrome 109, Firefox and Safari all do — so the
# static export and the printed deck get the equations with nothing to fetch, and
# the whole of the renderer is the one function below. The trade is the glyphs:
# they are the browser's rather than TeX's, which is legible and is not
# Computer Modern. Swapping in KaTeX later is this function and nothing else.
#
# **Every element and attribute of the output is checked before it reaches a
# page, and that is not belt-and-braces.** `latex2mathml` passes the contents of
# `\text{…}` through untouched: `$\text{<script>alert(1)</script>}$` comes back
# as a live script tag, and a plan is a repository anybody with write access can
# push to. So the converter's output is read as XML and rebuilt from an
# allowlist — the same posture as `_ATTR_SAFE` above, and for the same reason.
_MATHML_TAGS = frozenset(
    """math mrow mi mn mo ms mtext mspace mfrac msqrt mroot mstyle merror
    mpadded mphantom mfenced menclose msub msup msubsup munder mover munderover
    mmultiscripts mprescripts none mtable mtr mtd mlabeledtr maction
    msline semantics annotation""".split()
)

# What a MathML element may carry. `display` and `displaystyle` are the two that
# change anything here — inline against its own line — and the rest are the
# presentation attributes `latex2mathml` emits. No `href`, no `style`, and
# nothing beginning `on`.
_MATHML_ATTRS = frozenset(
    """display displaystyle mathvariant mathsize mathcolor mathbackground
    stretchy fence separator largeop movablelimits accent accentunder
    lspace rspace width height depth linethickness numalign denomalign
    open close separators notation columnalign rowalign columnspacing
    rowspacing columnlines rowlines frame framespacing align rowspan columnspan
    scriptlevel scriptsizemultiplier symmetric form xmlns""".split()
)


def _mathml_safe(node: ET.Element) -> ET.Element:
    """One element, rebuilt from the allowlist, and its children after it.

    Rebuilt rather than pruned in place, because "delete what is not allowed" is
    the shape that misses the thing nobody thought of — which is the whole of how
    `\text{<script>…}` got through in the first place.
    """
    tag = node.tag.rsplit("}", 1)[-1]
    kept = ET.Element(tag if tag in _MATHML_TAGS else "mtext")
    for name, value in node.attrib.items():
        bare = name.rsplit("}", 1)[-1]
        if bare in _MATHML_ATTRS:
            kept.set(bare, value)
    kept.text = node.text
    kept.tail = node.tail
    for child in node:
        kept.append(_mathml_safe(child))
    return kept


def _mathml(latex: str, block: bool) -> str:
    """The equation, or the source it was written as.

    **A formula that will not parse costs that formula and nothing else**, which
    is `readable`'s rule (`model.py`) said about one line of a document instead of
    one file of a plan. `latex2mathml` raises on `\frac{1}{` — half an equation
    is a thing people type — and a preview that answered 500 to a keystroke would
    be the editor going blank while somebody was still writing.
    """
    try:
        drawn = _latex_to_mathml(latex, display="block" if block else "inline")
        safe = _mathml_safe(ET.fromstring(drawn))
        safe.set("xmlns", "http://www.w3.org/1998/Math/MathML")
        return ET.tostring(safe, encoding="unicode")
    except Exception:  # noqa: BLE001 - the input is prose and every failure is the same one
        # The source, escaped, in the class the stylesheet dims. It says both
        # things a reader needs: that this was meant to be an equation, and what
        # was written.
        kind = "mathfail mathblock" if block else "mathfail"
        return f'<span class="{kind}">{escape(latex)}</span>'


def _math_inline(
    self: RendererHTML, tokens: Sequence[Token], idx: int, options: object, env: dict
) -> str:
    return _mathml(tokens[idx].content, False)


def _math_block(
    self: RendererHTML, tokens: Sequence[Token], idx: int, options: object, env: dict
) -> str:
    return f'<div class="mathblock">{_mathml(tokens[idx].content, True)}</div>'


def _math_double(
    self: RendererHTML, tokens: Sequence[Token], idx: int, options: object, env: dict
) -> str:
    """`$$…$$` written inside a sentence, which is display maths in an inline slot.

    A `<span>` and not the `<div>` the block rule draws: this token is a child of
    a paragraph's inline run, and a `<div>` inside a `<p>` is markup a browser
    closes the paragraph around — the equation lands outside the sentence it was
    written in and the words after it become a paragraph of their own.
    """
    return f'<span class="mathblock">{_mathml(tokens[idx].content, True)}</span>'


_MD = (
    MarkdownIt("commonmark", {"html": False, "highlight": _highlighted, "linkify": True})
    # `linkify`, so a URL pasted bare into a body is a link and not a line of
    # text somebody has to copy into the address bar — which is how pitches
    # migrated from HackMD were written, and how GitHub draws them.
    .enable(["table", "strikethrough", "linkify"])
    .use(tasklists_plugin)
    # `![The driver](assets/0123….png){width=60%}` — jcanton, 2026-08-25, asking
    # for figures that can be sized and stood side by side, on a slide and in a
    # record body alike. The pandoc/kramdown spelling rather than one invented
    # here, because it is what somebody who writes markdown elsewhere already
    # types and what GitHub's own renderer is closest to.
    #
    # **This plugin sets ARBITRARY attributes**, which on a page in a repository
    # anybody can push to is `{onload=…}`, `{style=…}` and `{class=…}` written
    # into the plan by hand. `html: False` above stops raw tags and says nothing
    # about this. So the allowlist is in `_image`, on the token, before the tag
    # exists — the same place and the same reasoning as the `assets/` check that
    # is already there. Nothing else in this file consumes an attribute, and
    # `_ATTR_SAFE` is what makes that a rule rather than an accident.
    # Narrowed on BOTH of the plugin's own axes as well: `after=("image",)` so a
    # `{…}` following a link or a code span is text rather than markup — those
    # are the plugin's other three sites and this file overrides the renderer for
    # none of them — and `allowed` so the plugin itself drops a name before the
    # token exists. `_image`'s check below is the third fence and stays: two of
    # these three are the library's, and the one that is ours is the one that
    # cannot be changed by a version bump.
    .use(attrs_plugin, after=("image",), allowed=_ATTR_KEEP)
    # `$…$` and `$$…$$`, which is the spelling jcanton asked for and the one
    # HackMD and GitHub both take. `double_inline` so that `$$E = mc^2$$` written
    # in the middle of a sentence is an equation rather than four literal dollars
    # — the same argument `strikethrough` and the task lists were enabled on:
    # people were already typing it.
    #
    # **`allow_space=False` and `allow_digits=False`, and they are the difference
    # between maths and a currency bug.** Both default to True in the plugin, and
    # with them on, "it cost $5 and $7" renders as the equation `5 and`: measured
    # here on 2026-09-18, before either was turned off. `$` before a digit is
    # money far more often than it is an equation, and `$ x $` with the spaces is
    # not how anybody writes one.
    #
    # `allow_labels` off for a smaller reason: `$$…$$ (label)` is a MyST
    # extension for cross-referencing equations, nothing here resolves such a
    # reference, and a label silently swallowed is worse than a line of text.
    .use(
        dollarmath_plugin,
        double_inline=True,
        allow_space=False,
        allow_digits=False,
        allow_labels=False,
    )
)


_PR = re.compile(r"\b([\w.-]+/[\w.-]+)#(\d+)\b")
# A reference written out in full rather than as `owner/repo#N`: linked as written,
# the way prose links a URL with its scheme spelt out
_PR_URL = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def pr_href(ref: str, links: Links) -> str:
    """Where one entry of `prs:` (or a reference in prose) links, or "" for nowhere.

    `owner/repo#N` goes to the forge of the repository the plan lists under that
    name. A name the plan does not list goes to GitHub, because the notation is
    GitHub's and every reference written before repositories had hosts meant it.
    A listed repository on a forge openproj cannot read gets no link, because
    GitLab spells a merge request `!N` and any guess would be a wrong page.
    """
    ref = ref.strip()
    if _PR_URL.fullmatch(ref):
        return ref
    found = _PR.fullmatch(ref)
    if not found:
        return ""
    name, number = found.groups()
    base = links.pr_bases().get(name.lower())
    if base is None:
        return f"https://github.com/{name}/pull/{number}"
    return base + number if base else ""


def _pr_link(ref: str, links: Links) -> Markup:
    """A dead PR reference teaches people the field is decorative.

    `Markup(...).format` and not an f-string. Called from `_after_markdown` the
    reference has already been through the markdown escaper and is harmless;
    called from the facts list it is `record.prs`, which is free text a member
    types and nothing validates, and an f-string put it straight into an `href`
    and a link text. That is the whole of the difference between a decorative
    field and a script that runs for everybody who opens the page.
    """
    href = pr_href(ref, links)
    if not href:
        return Markup("{}").format(ref)
    short = pr_reference(ref, links.repository_urls())
    return Markup('<a href="{}">{}</a>').format(href, short or ref)


def _prs_shown(record: Record, links: Links) -> list[Markup]:
    """What a record's PRs read as wherever the server draws them: the record
    page's facts and the slide. A link per reference, or the waiver's words for a
    done record closed with nothing merged — not nothing, which says a PR is
    missing from a record that is not short of one."""
    if closed_without_a_pr(record):
        return [Markup("{}").format(NO_PR_SAID)]
    return [_pr_link(ref, links) for ref in record.prs]


# What an asset is, and what a `data:` URI has to call it. One enumeration, with
# the pattern built from it: written twice, a fifth format added to the regex and
# forgotten in the map is an image that draws on the site and silently stops
# travelling inside a deck. `web.py`'s `IMAGE_TYPES` answers a different question
# — what may be uploaded — and is deliberately not this.
_ASSET_MEDIA = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
# Written as a repository-relative path so the markdown reads the same in git, on
# GitHub and in the tool; only the prefix in front of it changes.
#
# Group 1 carries the DIRECTORY as well as the name, which it did not when there
# was one directory and every reader could re-add `assets/` by hand. With two
# there is no prefix to re-add, and a caller that guessed would guess wrong for
# half the embeds. The drawings arm is pinned to `.png` rather than sharing
# `_ASSET_MEDIA`'s alternation, so that map stays the single source for the
# *asset* format list — which is what the comment above it asks for.
_EMBED_SRC = re.compile(
    r"((?:assets/[0-9a-f]{16}(?:"
    + "|".join(re.escape(s) for s in _ASSET_MEDIA)
    + r")|drawings/draw-[0-9a-f]{6}\.png))"
)


def _source_lines(state: StateCore) -> None:
    """Every top-level block, stamped with the lines of source it came from.

    The box and the rendered document are two views of one text, and nothing in
    the browser can line them up unless the rendered half says where each piece
    was written. `token.map` is markdown-it's own answer to that and is already
    computed by the time this runs — nothing here re-parses, and no line is
    counted a second time in JavaScript, which is how the two would come to
    disagree.

    A core rule and not a `RendererHTML` override per tag: this belongs on a
    heading exactly as much as on a paragraph, a list, a table, a fence and a
    rule, and a method per tag is a method per tag plus one more the day a plugin
    adds a block. Written as an attribute on the token rather than into a string,
    so it leaves through the same escaper as every other attribute.

    **Every block that begins a source line of its own, at any depth.** This was
    `token.level == 0` — top-level blocks only, on the argument that nothing wants
    a finer resolution than that — and a shaping document is exactly what wants
    it. A nine-point `## Problems` list is ONE top-level block, so the scroll
    sync interpolated across all nine points by line number, while the points
    themselves wrap to different heights on the two sides: a point that is four
    rows in the source can be two in the preview. Measured on jcanton's real
    record at 1675x1400, with the source scrolled into that list, the heading
    under it sat up to 163px lower in the preview than in the source.

    A block whose first line is its parent's first line is left alone — the
    paragraph inside a list item, the first item of a list, the first row of a
    table body — because the parent already carries that line, starts at the same
    pixel, and a second stamp would be bytes on the page for no point the sync
    could use. Everything else is a point: each further item, a nested list, a
    second paragraph, a fence inside an item, each table row.

    `map` is [start, end) and zero-based; both numbers here are one-based and
    inclusive, because that is what the editing surface counts in and a second
    convention is a second place to be off by one.
    """
    # The first line of each block open around the current token, innermost last.
    # A block with no map of its own (a table cell) stands on its parent's.
    opened: list[int] = []
    for token in state.tokens:
        if token.nesting < 0:
            opened.pop()
            continue
        begins = token.map[0] if token.map else (opened[-1] if opened else 0)
        if token.map and token.type != "inline" and (not opened or begins != opened[-1]):
            token.attrSet("data-startline", str(token.map[0] + 1))
            token.attrSet("data-endline", str(token.map[1]))
        if token.nesting > 0:
            opened.append(begins)


def _pr_refs(state: StateCore) -> None:
    """`org/repo#12`, in prose, becomes a link to the pull request.

    A core rule over the token stream, because the substitution this replaces ran
    over markdown-it's *finished* HTML and had no idea what it was inside. A
    reference already inside a link — `[a pr link](https://github.com/org/repo#12)`
    — came back as an anchor nested in an `href`, which a tokeniser turns into one
    anchor wearing junk valueless attributes; a reference inside backticks became
    a link, which is the opposite of what backticks are for.

    Over tokens both contexts are skipped by construction rather than by a lookahead
    that has to be got right: a code span is a `code_inline` token and never a
    `text` one, a fenced block never reaches an inline token at all, and a link's
    contents are exactly what sits between `link_open` and `link_close`.

    Pushed last, after `text_join`, so the text tokens it walks are the final ones
    and a reference cannot be split across two of them.
    """
    for token in state.tokens:
        if token.type != "inline" or "#" not in token.content:
            continue
        depth = 0
        children: list[Token] = []
        for child in token.children or []:
            if child.type == "link_open":
                depth += 1
            elif child.type == "link_close":
                depth -= 1
            if child.type == "text" and depth == 0 and _PR.search(child.content):
                children.extend(_pr_tokens(child, state.env.get("links", STATIC)))
            else:
                children.append(child)
        token.children = children


def _pr_autolinks(state: StateCore) -> None:
    """A pull request's URL, pasted bare, reads as the reference it names.

    Still linking to the URL as written (`pr_reference`). Only a link markdown-it
    made by itself — `info == "auto"`, which linkify and `<…>` both stamp — because
    those are the ones whose text IS the URL. A link somebody wrote words for keeps
    the words.
    """
    repositories = state.env.get("links", STATIC).repository_urls()
    for token in state.tokens:
        if token.type != "inline" or "://" not in token.content:
            continue
        named = ""
        for child in token.children or []:
            if child.type == "link_open" and child.info == "auto":
                named = pr_reference(str(child.attrGet("href") or ""), repositories)
            elif child.type == "text" and named:
                child.content, named = named, ""


def _pr_tokens(token: Token, links: Links) -> list[Token]:
    """One text token, split into the text around its PR references and the links.

    `html_inline` is how a rule adds markup of its own: the renderer writes its
    content out verbatim, and `html: false` is a statement about what the *parser*
    accepts from a member, not about what this file may emit.
    """
    pieces: list[Token] = []
    at = 0
    for match in _PR.finditer(token.content):
        if match.start() > at:
            pieces.append(_inline_token("text", token.content[at : match.start()], token.level))
        link = _pr_link(match.group(0), links)
        pieces.append(_inline_token("html_inline", str(link), token.level))
        at = match.end()
    if at < len(token.content):
        pieces.append(_inline_token("text", token.content[at:], token.level))
    return pieces


# `@login` in prose: a GitHub login is letters, digits and single hyphens, and
# what comes before the `@` is not part of a word, so `ann@example.org` is an
# address and not a mention of `example`.
_MENTION = re.compile(r"(?<![\w@.+-])@([A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38})(?![\w-])")


def _mentions(state: StateCore) -> None:
    """`@login`, in prose, is drawn as a chip when the plan knows that login.

    jcanton, 2026-11-27, asking for `@jcanton` to complete in the editor, and for
    it to be drawn as a chip and not a link. Only for a login in `Links.logins`:
    this team writes `@dataclass` in sentences. Skipped inside code and links
    for the reasons `_pr_refs` gives, and nobody is told anything, because there
    is nowhere here to tell them.
    """
    links = state.env.get("links", STATIC)
    known = {login.lower() for login in links.logins}
    if not known:
        return
    for token in state.tokens:
        if token.type != "inline" or "@" not in token.content:
            continue
        depth = 0
        children: list[Token] = []
        for child in token.children or []:
            if child.type == "link_open":
                depth += 1
            elif child.type == "link_close":
                depth -= 1
            if child.type == "text" and depth == 0 and "@" in child.content:
                children.extend(_mention_tokens(child, known))
            else:
                children.append(child)
        token.children = children


def _mention_tokens(token: Token, known: set[str]) -> list[Token]:
    pieces: list[Token] = []
    at = 0
    for match in _MENTION.finditer(token.content):
        if match.group(1).lower() not in known:
            continue
        if match.start() > at:
            pieces.append(_inline_token("text", token.content[at : match.start()], token.level))
        chip = Markup('<span class="mention">{}</span>').format(match.group(0))
        pieces.append(_inline_token("html_inline", str(chip), token.level))
        at = match.end()
    if at < len(token.content):
        pieces.append(_inline_token("text", token.content[at:], token.level))
    return pieces


def _inline_token(kind: str, content: str, level: int) -> Token:
    token = Token(kind, "", 0)
    token.content = content
    token.level = level
    return token


def _image(
    self: RendererHTML, tokens: Sequence[Token], idx: int, options: object, env: dict
) -> str:
    """Where an image points, decided on the token rather than on the finished tag.

    A remote image would make the page fetch from the network, which is exactly
    what inlining every library was for. Remote images become links instead: the
    reference survives, the dependency does not.

    **An allowlist, and it has to be.** This asked whether the source began with
    `http://` or `https://`, which is a list of the two ways somebody would write it
    on purpose and none of the ways they would not. `//host/a.png` inherits the
    page's scheme and `HTTP://host/a.png` is the same URL to a browser and a
    different string to `startswith`; both drew a live `<img>`, and a real Chrome
    fetched both, referer included. In a plan anybody can write to, that is one line
    of markdown turning a shaping document into a tracking pixel aimed at everyone
    who opens it — and it survived into the static export, where there is no origin
    to appeal to. There is no denylist of URL spellings that is finished, so the
    question is asked the other way round: an image is drawn only if it is an asset
    this tool stored, and everything else is a link.

    An image stored in the plan is a different thing — it is in the repository, it
    travels with the clone, and it is served from the same origin as the page.
    Those are drawn, with the one prefix that differs between a served page and a
    rendered file put in front of the path the markdown states.

    `env` carries the links because a renderer is shared and a prefix is not: the
    preview, the detail page and the export all render the same document and only
    this differs between them. `_markdown` always sets it; the default is the one
    every other function in this file takes when nobody says.

    `env["assets"]` is the third answer, and only the deck asks for it: the bytes
    themselves, as a `data:` URI. Every other page names a path because it sits
    beside the directory the path resolves against — a served page has `/assets/`
    and an exported one has the copied folder. A deck is a file somebody mails to
    the people who were not in the room, and a screenshot that only resolves next
    to its repository is a screenshot that does not arrive.
    """
    token = tokens[idx]
    source = token.attrGet("src") or ""
    links = env.get("links", STATIC)
    # **The attribute allowlist, applied before anything renders.** `attrs_plugin`
    # puts whatever was inside `{…}` on this token, and a plan is a repository
    # anybody can push to — so `{onerror=alert(1)}` and `{style=position:fixed;…}`
    # are one line of markdown away from every page that draws this record. Both
    # halves are allowlists: the NAME must be one of two, and the VALUE must be
    # digits and one of three units.
    #
    # Read off and rebuilt rather than deleted in place: `token.attrs` is the
    # dict the renderer will use, and removing keys while walking it is the kind
    # of thing that half-works. Everything not named here is simply not carried
    # forward, which is the same shape as the `assets/` question below — asked as
    # "is this one of the things we allow" and never as "is this one of the
    # things we know to be bad".
    size = "; ".join(
        f"{name}: {_with_unit(str(value))}"
        for name in _ATTR_KEEP
        if (value := token.attrGet(name)) and _ATTR_SAFE.match(str(value))
    )
    token.attrs = {"src": source, "alt": token.attrGet("alt") or ""}
    if size:
        # A `style` and not the HTML `width` attribute, because that one is
        # defined in pixels and a percentage there is non-conforming — browsers
        # honour it, which is worse than refusing it: it works until one does
        # not. The value reaching here has already been through `_ATTR_SAFE`, so
        # it cannot carry a semicolon, a quote or a second declaration.
        token.attrSet("style", size)
    embed = _EMBED_SRC.fullmatch(source)
    if not embed:
        alt = self.renderInlineAsText(token.children, options, env) if token.children else ""
        return str(Markup('<a href="{}">{} (external image)</a>').format(source, alt or "image"))
    # `or` and not an `if`: an embed the reader could not fetch falls back to the
    # path, which is what every other page draws. Missing bytes must cost the
    # picture and not the page.
    inlined = env.get("assets", {}).get(embed.group(1))
    token.attrSet("src", inlined or links.repo + embed.group(1))
    if inlined:
        # The path an inlined picture came from, which its `data:` address no
        # longer says: a page asked whether it draws a drawing somebody just
        # saved (`showsDrawing`, the shell) would otherwise answer no on the deck
        # and the slide preview, the two pages that inline, and stay stale. The
        # plan's own path and not a link: nothing fetches it, and a deck mailed on
        # names no directory beside it that will not be there.
        token.attrSet("data-src", embed.group(1))
    return RendererHTML.image(self, tokens, idx, options, env)


def _fence(
    self: RendererHTML, tokens: Sequence[Token], idx: int, options: object, env: dict
) -> str:
    """A ```mermaid fence is a diagram where there is a server, and source where
    there is not.

    jcanton, 2026-08-27: "please vendor mermaid and let's include it and render
    the block nicely". `docs/data-model.md` has carried a promotion flowchart
    since it was written and the Help page drew it as five lines of ASCII-ish
    source.

    **Whether a server is behind the page decides — `Links.served`, and not any
    one link's prefix.** This read `links.table` once, by analogy with `_image` and
    `_link`, which take a prefix from `links.repo` and `links.record`. For them a
    prefix only says where a path points; as a mode it was wrong, because a plan
    that switches its Table off blanks `links.table`, and that would have turned
    every diagram on a served page back into source. The bundle is 3.5 MB and is
    fetched from `/static/mermaid.min.js` rather than inlined (see
    `static/VENDOR.md`), so a diagram needs a server to ask. The static export
    has none — its pages are opened over `file://` — and a `<pre>` that sits
    there empty for ever, or a console full of failed fetches, is worse than the
    source it replaced. So an exported page keeps the ordinary code block it has
    always had, and `openproj render` writes the same bytes it did before this
    rule existed.

    **The content is escaped by `Markup(...).format`, exactly as it would be in a
    code block.** A mermaid fence in a shaping document is text a member typed,
    and what reaches the page is text: mermaid parses it in the browser at
    `securityLevel: 'strict'`, which is the shell's business (see `_MERMAID_JS`)
    and not this function's. Nothing here builds markup out of it.
    """
    token = tokens[idx]
    # The first word of the info string, which is where a language goes:
    # ` ```mermaid ` and ` ```mermaid something ` are both mermaid, and
    # ` ```mermaidish ` is not.
    language = token.info.strip().split(maxsplit=1)[:1]
    served = env.get("links", STATIC).served
    if language == ["mermaid"] and served:
        # `<pre>` and not `<div>`: until mermaid has run — and for ever if the
        # bundle never arrives — this element is showing source, and source in a
        # `<div>` loses its line breaks. Mermaid replaces the content with an
        # `<svg>` and stamps `data-processed`, which is what the stylesheet reads
        # to stop drawing it as a code block.
        return str(Markup('<pre class="mermaid">{}</pre>\n').format(token.content))
    # Everything else, highlighted or not, is markdown-it's own fence renderer —
    # which is what calls `_highlighted` below through the `highlight` option, and
    # what keeps the `data-startline` on the tag.
    return RendererHTML.fence(self, tokens, idx, options, env)


def _link(self: RendererHTML, tokens: Sequence[Token], idx: int, options: object, env: dict) -> str:
    """A link whose target is a record id points at that record's page.

    jcanton, 2026-08-25: "I'd like to have links to other records in the body of
    a record". `[Port the transport](pitch-000001)` is what a person types, and
    it is what the same characters mean in git and on GitHub — a relative link to
    nothing there, and a link to the record here. Written that way round on
    purpose: the alternative spellings all put this tool's URL shape inside the
    plan's own files, and the plan outlives the tool.

    **The prefix comes from `env`, exactly as `_image`'s does.** A served page
    links to `/detail/<id>` and a rendered file to `detail.html#<id>`; one
    renderer draws both, and the prefix is the only thing that differs.

    **An allowlist, and the same one the validator uses.** `ID_PATTERN` is
    public and is the single copy — it is what an id must match to be written and
    what closes `<directory>/<id>.md` as a path — so this widens the day a rung
    is added and never otherwise. Anything else is left exactly as it was
    written: `https://…`, a mailto, `#anchor`, `./notes.md`, and a record id with
    a fragment glued on are all somebody meaning something other than this.

    **Whether the record EXISTS is deliberately not asked.** This renderer is
    handed a body and a link prefix and never an index — the preview route has
    one and `_markdown_line` on a deck slide does not — so the question could
    only be answered on some of the pages that draw the same document. A link to
    a record that has been deleted answers 404, which is the same thing
    `_pr_link` does with a pull request nobody opened, and it is a broken link
    rather than a page that renders differently depending on which view you are
    in.

    **And the id goes on the anchor as `data-record`**, which is what the record
    page's card opens from. Read back out of the `href` it would mean knowing
    each page's link prefix in the browser and spelling `ID_PATTERN` a second time
    there.
    """
    token = tokens[idx]
    href = token.attrGet("href") or ""
    if ID_PATTERN.match(href):
        token.attrSet("href", env.get("links", STATIC).record + href)
        token.attrSet("data-record", href)
    return self.renderToken(tokens, idx, options, env)


def _slug(text: str) -> str:
    """A heading, folded to what a fragment may hold.

    An allowlist rather than a list of characters to strip. A doc heading is
    prose — `## Two populations: `Index.records` and `Index.plan`` is a real
    one — and the punctuation that has to leave a fragment is not a set anybody
    finishes enumerating. So the rule is the other way round: ASCII letters and
    digits survive, every run of anything else becomes one hyphen.

    Written as a loop and not as `re.sub`, which is what it obviously wants to
    be. `test_no_page_is_assembled_by_substitution` parses this package as syntax
    and refuses `.replace`, `.sub` and `.subn` anywhere in it — because a page was
    once assembled by substituting into finished markup, and a rule with an
    exception is a rule somebody argues their way past. This call is safe and the
    check is blunt on purpose; the loop costs six lines and keeps the check blunt.
    """
    folded: list[str] = []
    for character in text.lower():
        if character.isascii() and character.isalnum():
            folded.append(character)
        elif folded and folded[-1] != "-":
            folded.append("-")
    return "".join(folded).strip("-")


def _heading_text(inline: Token) -> str:
    """A heading's words, with its markup taken off.

    `token.content` is the raw markdown — backticks, emphasis and all — and a
    table of contents entry reading `` `Index.plan` `` with the backticks in it
    is a fragment somebody has to mentally strip. The children are already
    tokenised by the time a core rule runs, so the text is there to be read
    rather than re-parsed: `text` for prose and `code_inline` for a span, which
    between them are every leaf a heading in these documents has.
    """
    return "".join(
        child.content for child in (inline.children or []) if child.type in ("text", "code_inline")
    ).strip()


def _heading_ids(state: StateCore) -> None:
    """Ids and one level of demotion, for a document drawn inside another page.

    Off unless `env["anchor"]` says which document this is, so a record body — the
    other million calls through `_MD` — is parsed by exactly the chain it was
    before. It is one rule and not a second parser for the reason `_markdown_line`
    gives: a doc has to render the way every other document here renders, with
    the same PR rule, the same image allowlist and the same `html: false`.

    **The id is prefixed by the document.** Six documents on one page share one
    fragment space, and `## The pages` is a heading in two of them; unprefixed,
    the second one draws an id nothing can reach and the table of contents sends
    both entries to the first. The counter below covers the rest — a document
    that repeats a heading within itself, which `EDITOR.md` does.

    **Demoted by one.** The page draws each document under an `<h2>` carrying its
    name, so the document's own `##` sections belong at `<h3>`; left alone they
    would be siblings of the heading they sit under, and a heading list — which
    is how the reader this app's floor is written for navigates — would show six
    flat documents instead of six with contents. The document's leading `# ` is
    already gone (`_without_title` in `help.py`), so nothing here is demoted out of `h6`
    in practice; the `min` is there because a `######` in a file somebody writes
    tomorrow must not produce an `<h7>`, which is not an element.
    """
    anchor = state.env.get("anchor")
    if not anchor:
        return
    found = state.env.setdefault("headings", [])
    seen: dict[str, int] = {}
    tokens = state.tokens
    for at, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        text = _heading_text(tokens[at + 1])
        level = min(int(token.tag[1:]) + 1, 6)
        token.tag = tokens[at + 2].tag = f"h{level}"
        # `or anchor` and not a bare fallback id: a heading of nothing but
        # punctuation slugs to the empty string, and `anchor + "-"` is a
        # fragment that reads as a bug in the page rather than as a link.
        base = f"{anchor}-{_slug(text)}" if _slug(text) else anchor
        seen[base] = repeats = seen.get(base, 0) + 1
        identifier = base if repeats == 1 else f"{base}-{repeats}"
        token.attrSet("id", identifier)
        found.append({"level": level, "id": identifier, "text": text})


# --- review comments: between rendered text and source --------------------------
#
# A comment anchors to the body's source; a reviewer selects rendered text, and
# the page highlights rendered text. Both crossings are made here from one walk
# over markdown-it's tokens, in Python, so the browser never counts an offset —
# it counts UTF-16 units, the CRDT counts bytes, and `AGENTS.md` records what
# mixing those spaces cost twice.

# What the selection gives back when it cannot be matched exactly. Refused rather
# than anchored somewhere near: a comment on the wrong words is worse than none.
UNMATCHED = (
    "That selection can't be matched to the text — select within one paragraph or "
    "list item, or select a little more so it appears only once."
)

# Markers that open or close emphasis, strikethrough and code at the edge of an
# inline run, taken into a selection that starts or ends at that edge.
_EDGE_MARKS = "*_~`"


class Piece(NamedTuple):
    """A run of rendered text and the source span it came from (in `state.src`).

    `inline` is the index of the inline token it belongs to, so that markup
    between two pieces is only ever taken from inside one run of prose.
    """

    text: str
    start: int
    end: int
    inline: int


def _line_starts(src: str) -> list[int]:
    return [0, *(match.end() for match in re.finditer("\n", src)), len(src)]


def _pieces(
    tokens: Sequence[Token],
    src: str,
    lines: tuple[int, int] | None = None,
    broke: list[int] | None = None,
) -> list[Piece]:
    """Every rendered text run in these tokens, located in the source.

    Each text and code child of an inline token is found by a forward search
    from where the last one ended, bounded by the lines its block came from;
    markdown-it gives lines, not characters, and the children are what the page
    actually draws. A child that cannot be found ends that run — its words get
    no highlight and cannot be selected, which is the honest failure. Breaks
    count as one space; images and maths draw no text a selection can hold.
    `lines` is 1-based and inclusive, as the page's `data-startline` is, and
    each inline token whose run ended early is added to `broke`.
    """
    starts = _line_starts(src)

    def offset(line: int) -> int:
        return starts[min(line, len(starts) - 1)]

    found: list[Piece] = []
    cursor = 0
    block: list[int] | None = None
    for at, token in enumerate(tokens):
        if token.map and token.type != "inline":
            block = token.map
        span = token.map or block
        if span is None:
            continue
        if lines is not None and (span[1] < lines[0] or span[0] + 1 > lines[1]):
            continue
        if token.type in ("fence", "code_block") and token.content:
            where = src.find(token.content, offset(span[0]), offset(span[1]))
            if where != -1:
                found.append(Piece(token.content, where, where + len(token.content), at))
                cursor = where + len(token.content)
            continue
        if token.type != "inline":
            continue
        cursor, end = max(cursor, offset(span[0])), offset(span[1])
        for child in token.children or []:
            if child.type in ("text", "code_inline") and child.content:
                where, upto = _found_in(src, child.content, cursor, end)
                if where == -1:
                    if broke is not None:
                        broke.append(at)
                    break
                found.append(Piece(child.content, where, upto, at))
                cursor = upto
            elif child.type in ("softbreak", "hardbreak"):
                found.append(Piece(" ", cursor, cursor, at))
    return found


def _found_in(src: str, content: str, start: int, end: int) -> tuple[int, int]:
    """Where a child's text is in the source, as (start, end), or (-1, -1).

    Exactly, nearly always. A code span that wraps a line is the exception:
    markdown-it hands over its content with the line break turned into a space,
    so `atol=1e-13,` / `rtol=1e-14` is not in the source as written, and before
    this nothing after it in the paragraph could be highlighted or selected.
    The fallback lets any run of spaces stand for any run of whitespace.
    """
    where = src.find(content, start, end)
    if where != -1:
        return where, where + len(content)
    pattern = r"\s+".join(re.escape(word) for word in content.split(" ") if word)
    match = re.compile(pattern).search(src, start, end) if pattern else None
    return (match.start(), match.end()) if match else (-1, -1)


def _widened(src: str, pieces: list[Piece], first: int, last: int, start: int, end: int):
    """Take the markup around a selection that begins or ends on a run's edge.

    Selecting the word **bar** should quote `**bar**`, not `bar**` or `**bar`,
    and selecting a link's text should quote the whole link: a suggestion that
    replaces half a delimiter breaks the markdown it is applied to. Only markup
    BETWEEN two pieces of one inline run is taken, plus emphasis and code
    markers at the run's very edge — and only around a piece the selection
    covers whole: `bar` selected out of `**bar baz**` is the word, not `**bar`.
    """
    whole = last > first or (start == pieces[first].start and end == pieces[last].end)
    if not whole:
        return start, end
    if start == pieces[first].start:
        before = pieces[first - 1] if first > 0 else None
        if before is not None and before.inline == pieces[first].inline:
            start = before.end
        else:
            while start > 0 and src[start - 1] in _EDGE_MARKS:
                start -= 1
    if end == pieces[last].end:
        after = pieces[last + 1] if last + 1 < len(pieces) else None
        if after is not None and after.inline == pieces[last].inline:
            end = after.start
        else:
            while end < len(src) and src[end] in _EDGE_MARKS:
                end += 1
    return start, end


def _spaced(text: str) -> str:
    return " ".join(text.split()) + (" " if text[-1:].isspace() else "")


def span_for(
    body: str, first_line: int, last_line: int, selected: str, before: str = ""
) -> tuple[int, int] | str:
    """Where in the body a selection made on the rendered page came from.

    `selected` is the selection's text and `before` what the block showed in
    front of it; whitespace is compared collapsed, since the page and the source
    break lines differently. Answers a span of the body as the FILE holds it —
    below any `<!-- … -->` guidance — or `UNMATCHED`.
    """
    src, to_body = without_comments_mapped(body)
    tokens = _MD.parse(src, {"links": STATIC, "assets": {}})
    broke: list[int] = []
    pieces = _pieces(tokens, src, (first_line, last_line), broke)
    # The rendered text, whitespace collapsed, and for each character the piece
    # and the source offset it came from.
    text: list[str] = []
    origin: list[tuple[int, int]] = []
    last_inline = None
    for number, piece in enumerate(pieces):
        if last_inline is not None and piece.inline != last_inline:
            text.append(" ")
            origin.append((number, piece.start))
        last_inline = piece.inline
        for offset, char in enumerate(piece.text):
            text.append(char)
            # Clamped: a piece found by `_found_in`'s fallback can be shorter in
            # the source than its text, and an offset past its end is nowhere.
            here = min(piece.start + offset, max(piece.end - 1, piece.start))
            origin.append((number, here))
    joined, kept = "", []
    for char, came in zip(text, origin, strict=True):
        if char.isspace():
            if joined.endswith(" ") or not joined:
                continue
            char = " "
        joined += char
        kept.append(came)
    wanted = _spaced(selected).strip()
    context = _spaced(before).lstrip()[-40:]
    if not wanted:
        return UNMATCHED
    hits = [m.start() for m in re.finditer(re.escape(context + wanted), joined)]
    # Without the context only when every word of the block was found: with a
    # run cut short, the one copy left of a repeated word may not be the one
    # selected, and the anchor would be on different words.
    if not hits and context and not broke:
        hits = [m.start() for m in re.finditer(re.escape(wanted), joined)]
    if len(hits) != 1:
        return UNMATCHED
    head = hits[0] + (len(context) if joined.startswith(context + wanted, hits[0]) else 0)
    tail = head + len(wanted) - 1
    (first, start), (last, final) = kept[head], kept[tail]
    start, end = _widened(src, pieces, first, last, start, final + 1)
    return to_body(start), to_body(end - 1) + 1


def _comment_marks(state: StateCore) -> None:
    """Wrap the words each open comment thread is anchored to in `<mark>`.

    `env["marks"]` holds (start, end, thread id) in the BODY's offsets and
    `env["to_body"]` maps the parsed text back to it. Every text piece a mark
    covers is wrapped on its own, so a mark across `**bold**` is several marks
    and the markup stays nested; a code span is wrapped whole. Made as tokens,
    never by editing finished markup. A mark that cannot be placed is skipped —
    the thread is still in the panel, and the page still draws.
    """
    marks = state.env.get("marks") or ()
    if not marks:
        return
    to_body = state.env.get("to_body") or (lambda at: at)
    placed: dict[int, list[Piece]] = {}
    for piece in _pieces(state.tokens, state.src):
        placed.setdefault(piece.inline, []).append(piece)
    for at, pieces in placed.items():
        token = state.tokens[at]
        if token.type != "inline":
            continue
        queue = [piece for piece in pieces if piece.end > piece.start]
        children: list[Token] = []
        for child in token.children or []:
            ours = child.type in ("text", "code_inline") and queue
            if not ours or child.content != queue[0].text:
                children.append(child)
                continue
            piece = queue.pop(0)
            children.extend(_marked(child, to_body(piece.start), marks))
        token.children = _bridged(children)


def _bridged(children: list[Token]) -> list[Token]:
    """Join the marks either side of a line break in the source.

    Only text is marked, and a wrapped line's newline is a `softbreak` token of
    its own, so a quote running across one was two marks with the space the
    newline renders as left bare between them: a gap in the highlight at every
    place the body happens to wrap.
    """
    out: list[Token] = []
    opened: list[str] = []  # the opening tags of the last marked piece, outermost first
    at = 0
    while at < len(children):
        child = children[at]
        k = len(opened)
        if (
            child.type in ("softbreak", "hardbreak")
            and k
            and all(token.content == "</mark>" for token in out[-k:])
            and [token.content for token in children[at + 1 : at + 1 + k]] == opened
        ):
            del out[-k:]
            out.append(child)
            at += 1 + k
            continue
        if child.type == "html_inline" and child.content.startswith("<mark "):
            follows = out and out[-1].content.startswith("<mark ")
            opened = [*opened, child.content] if follows else [child.content]
        out.append(child)
        at += 1
    return out


def _mark(thread: str, closing: bool, level: int) -> Token:
    opening = Markup('<mark class="cm" data-thread="{}">').format(thread)
    tag = Markup("</mark>") if closing else opening
    return _inline_token("html_inline", str(tag), level)


def _marked(child: Token, start: int, marks: Sequence[tuple[int, int, str]]) -> list[Token]:
    """One text or code child, split where marks begin and end, marked pieces wrapped."""
    end = start + len(child.content)
    covering = [
        (max(s, start), min(e, end), thread) for s, e, thread in marks if s < end and e > start
    ]
    if not covering:
        return [child]
    # Every thread on a piece wraps it, the earliest-starting outermost, so where
    # two quotes overlap both are drawn and a press lands on the later one.
    covering.sort(key=lambda mark: (mark[0], -mark[1]))
    if child.type == "code_inline":
        return _wrapped(child, [thread for _, _, thread in covering])
    cuts = sorted({start, end, *(s for s, _, _ in covering), *(e for _, e, _ in covering)})
    out: list[Token] = []
    for left, right in zip(cuts, cuts[1:], strict=False):
        text = child.content[left - start : right - start]
        if text:
            threads = [t for s, e, t in covering if s <= left and right <= e]
            out.extend(_wrapped(_inline_token("text", text, child.level), threads))
    return out


def _wrapped(child: Token, threads: list[str]) -> list[Token]:
    opening = [_mark(thread, False, child.level) for thread in threads]
    return [*opening, child, *(_mark(thread, True, child.level) for thread in threads)]


# Only a URL that spells its scheme. linkify-it's default also guesses at bare
# domains, and in a plan about Python code `model.py` is a domain in Paraguay: it
# was drawn as a link to `http://model.py`. `www.…` is the casualty, and is one
# `https://` away from working. Email is off for the same reason — a guess about
# what a person meant is a link nobody asked for.
_MD.linkify.set({"fuzzy_link": False, "fuzzy_email": False})
_MD.core.ruler.push("openproj_source_lines", _source_lines)
# Before the PR and mention rules, which split text tokens of their own: a mark
# is placed on the text as parsed, and they then work inside it.
_MD.core.ruler.push("openproj_comment_marks", _comment_marks)
_MD.core.ruler.push("openproj_pr_refs", _pr_refs)
_MD.core.ruler.push("openproj_pr_autolinks", _pr_autolinks)
_MD.core.ruler.push("openproj_mentions", _mentions)
_MD.core.ruler.push("openproj_heading_ids", _heading_ids)
_MD.add_render_rule("image", _image)
_MD.add_render_rule("link_open", _link)
_MD.add_render_rule("fence", _fence)
# The two the maths plugin adds. Registered here with the other three rather than
# passed to `dollarmath_plugin` as its `renderer=`, because that hook takes the
# LaTeX and not the token — and `math_block` needs to know it is a block.
_MD.add_render_rule("math_inline", _math_inline)
_MD.add_render_rule("math_inline_double", _math_double)
_MD.add_render_rule("math_block", _math_block)


def _markdown(
    text: str,
    links: Links,
    assets: dict[str, str] | None = None,
    marks: Sequence[tuple[int, int, str]] = (),
    to_body: Callable[[int], int] | None = None,
) -> Markup:
    """A shaping document, rendered, exactly as every view of it renders.

    One entry point because the preview has to show what the page will show.
    Written twice, the preview drew an uploaded image against the current URL — so
    a figure that renders fine on `/detail/task-x` was a broken image in the
    preview of that same document, which is the one place somebody checks it.

    `Markup` because `_MD` runs with `html: false`: everything a member typed
    reached the tokeniser as text and left it escaped, and the only markup in the
    result is markup this file put there. That is what lets `{{ e.body }}` render
    without a `|safe` beside it.

    `assets` is asset name to `data:` URI, for the one view that has to carry its
    pictures inside it. See `_image` and `_inlined_assets`.

    `marks` are review-comment highlights, in the offsets of the body `to_body`
    maps back to; see `_comment_marks`.
    """
    env = {"links": links, "assets": assets or {}, "marks": marks, "to_body": to_body}
    return Markup(_MD.render(text, env))


def document_html(text: str, links: Links, anchor: str) -> tuple[Markup, tuple[dict, ...]]:
    """A whole document, and the headings it turned out to have.

    The Help page's entry point, and `_markdown`'s sibling rather than its
    replacement: same parser, same rules, same `html: false`, with `anchor`
    switching on the one core rule a document inside another page needs. Two
    functions and not a flag on `_markdown` because the return types differ — a
    caller that wants a table of contents wants the headings, and every other
    caller in this package would then be unpacking a tuple to throw half of it
    away.

    The headings come back as the rule found them, in document order, each with
    the level it was DEMOTED to — so the caller nests the list without knowing
    that a `##` in the file is an `<h3>` on the page. Written that way after the
    first version returned the source level and the page built a table of
    contents one rung out of step with the document it was for.
    """
    env: dict = {"links": links, "assets": {}, "anchor": anchor}
    html = Markup(_MD.render(text, env))
    return html, tuple(env.get("headings", ()))


def _markdown_line(text: str, links: Links, assets: dict[str, str] | None = None) -> Markup:
    """One line of a document, rendered as itself rather than as a paragraph.

    A checklist point is a line of markdown that a slide lifts out of its list,
    and it is written like one: the corpus has `` `jsbach_setup` `` and
    `kilnlab/kiln4py#1403` inside points, and the real deck links exactly those
    references from exactly those bullets. Taken as plain text they came out as
    literal backticks and a dead reference — the field looking decorative, which
    is the whole reason `_pr_link` exists.

    `_MD` and not a second parser, so a point renders the way the document it was
    written in renders: the same PR rule, the same image rule, the same
    `html: false`. `renderInline` skips the block chain, so the line arrives
    without a `<p>` wrapped round it and stays on the row with its own tick.
    """
    return Markup(_MD.renderInline(text, {"links": links, "assets": assets or {}}))


# A leading `# Title` line, with the optional closing hashes ATX headings allow.
_LEADING_HEADING = re.compile(r"\A\s*#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*(?:\r?\n|\Z)")


def _drop_repeated_title(body: str, title: str) -> str:
    """The shaping document's own first heading, when the slide already is it.

    The record page and its preview keep the heading since 2026-12-02 (jcanton),
    and only the deck still drops it.

    Nearly every doc in the corpus opens by restating its title, because in git
    that heading is the only thing naming the file. On the page it lands directly
    under an `<h1>` saying the same words at the same weight, which reads as a
    rendering fault rather than as a convention. The file keeps its heading — that
    is what git holds and what the editor shows — and only the reading view drops
    it. Whitespace is normalised before comparing so a wrapped or double-spaced
    heading still counts; anything else is somebody's real first section.

    Blanked and not cut: every block is stamped with the source line it starts
    on, and the split view's scroll sync matches those against the editor's lines.
    Cutting the heading numbered every block below it one or two lines early.
    """
    match = _LEADING_HEADING.match(body)
    if not match:
        return body
    same = " ".join(match.group(1).split()).casefold() == " ".join(title.split()).casefold()
    if not same:
        return body
    rest = body[match.end() :].lstrip("\n")
    return "\n" * body[: len(body) - len(rest)].count("\n") + rest


def _body_html(
    record: Record, links: Links = STATIC, marks: Sequence[tuple[int, int, str]] = ()
) -> Markup:
    if not marks:
        return _markdown(without_comments(record.body), links)
    src, to_body = without_comments_mapped(record.body)
    return _markdown(src, links, marks=marks, to_body=to_body)


def _inlined_assets(bodies: Iterable[str], read: Callable[[str], bytes | None]) -> dict[str, str]:
    """Every asset these documents name, as a `data:` URI, read once each.

    Scanned off the markdown source rather than off the rendered page, because
    the rendered page is where the decision has already been taken: `_image` asks
    this map for a source before it falls back to a path. That does mean a name
    written inside a code fence is fetched and never drawn — a few kilobytes for
    a case that has not happened, against a second parse of every body to find
    out.

    Bytes that will not come back cost the picture and nothing else: the name
    stays out of the map and `_image` draws the path, which is what the other
    pages draw and what a reader beside the repository can still resolve.
    """
    found: dict[str, str] = {}
    for body in bodies:
        # A path now, not a bare name — group(1) carries the directory, and a
        # reader who forgot that would build `assets/assets/…` and read nothing.
        for path in _EMBED_SRC.findall(body):
            if path in found:
                continue
            data = read(path)
            if data is None:
                continue
            media = _ASSET_MEDIA["." + path.rsplit(".", 1)[1]]
            found[path] = f"data:{media};base64,{base64.b64encode(data).decode('ascii')}"
    return found


def preview_html(
    body: str, links: Links = ROUTES, marks: Sequence[tuple[int, int, str]] = ()
) -> str:
    """Markdown rendered for the preview pane, exactly as the page will render it.

    `_MD` and not a second MarkdownIt: the one built here had tables switched off,
    so a shaping doc's table previewed as a wall of pipes and then rendered as a
    table once saved — the preview disagreeing with the page about the one thing
    somebody opens a preview to check. HTML stays disabled in both, because the
    body is written by signed-in members and rendered back to every reader, and
    markdown-it-py leaves raw HTML alone by default.

    Routes by default: the only thing that asks for a preview is the server.
    `marks` are the record's threads found in this text, not in the saved one,
    so a quote the draft has moved is drawn where it now is.
    """
    if not marks:
        return _markdown(without_comments(body), links)
    src, to_body = without_comments_mapped(body)
    return _markdown(src, links, marks=marks, to_body=to_body)
