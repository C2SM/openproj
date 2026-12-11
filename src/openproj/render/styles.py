"""The CSS more than one page inlines, and the colour tokens under it."""

from __future__ import annotations

from pygments.formatters import HtmlFormatter
from pygments.token import STANDARD_TYPES, Token

from ..themes import FAMILIES, contrast
from .env import PHONE

# Which hue each status wears. The one place taste enters the derivation: the
# format's eight hues are red, orange, yellow, green, cyan, blue, magenta, brown,
# and these six choices are the app's own palette read back into them — cyan for
# thinking, violet for shaping, blue for ready, orange for in progress, green for
# done, and the ground's own grey for shelved, which is not a hue because shelved
# is not a state anything is happening in.
#
# `thinking` is not a state anything is happening in either, and that is the
# argument that was weighed here and lost. Grey is what "nothing is happening"
# already wears, and the ladder's whole job is to tell states apart: the ground
# ramp's free slots are base03's own neighbours, so a second grey status would be
# two steps of one grey in most of these palettes and unreadable against
# `shelved` in several. The two words also do not mean the same thing — `shelved`
# is out of the plan and nothing WILL happen; `thinking` is the first rung of it
# and something is about to. So it takes a hue, and cyan is the one it already
# had: `thinking` has worn `--accent`, which is a teal, on the hill ball and the
# hover chip since before it was a status, and base0C is that hue in this format.
# Red is `--danger`'s and yellow is one step from `in_progress`'s orange, which
# left cyan and brown, and brown is the slot base16 schemes agree on least.
STATUS_SLOTS = (
    ("thinking", "base0C"),
    ("shaping", "base0E"),
    ("ready", "base0D"),
    ("in_progress", "base09"),
    ("done", "base0B"),
    ("shelved", "base03"),
)

# How much contrast a page needs from a palette meant for a terminal. The ink is
# held to AAA against its own background, the secondary ink and the link to AA —
# and the link only to 3.5, because Solarized's blue on Solarized's cream is 4.3
# and refusing Solarized over a tenth of a step is refusing the scheme half the
# people who asked for this feature meant by it.
_INK_FLOOR = 7.0
_MUTED_FLOOR = 4.5
_LINK_FLOOR = 3.5


def _chosen(slots: dict[str, str]) -> dict[str, str]:
    """The three values a palette cannot be trusted to place, chosen by contrast.

    base05 is what the format calls the default foreground, and a scheme written
    for a terminal is free to make it a colour that has never had a paragraph set
    in it — Material Lighter's is a teal at 1.8:1 against its own background,
    which is why that family is not offered at all. So the ink is whichever
    ground slot is furthest from the background rather than whichever one the
    spec names, the secondary ink is the closest slot that still clears AA, and
    the link is the first hue that clears the floor.

    Measured here and asserted in `tests/test_themes.py`, against every palette,
    so a family added later cannot arrive unreadable.
    """
    ground = ("base07", "base06", "base05", "base04")
    ink = max(ground, key=lambda slot: contrast(slots[slot], slots["base00"]))
    darkest = contrast(slots[ink], slots["base00"])

    quieter = [
        slot
        for slot in ("base04", "base03", "base05", "base06")
        if _MUTED_FLOOR <= contrast(slots[slot], slots["base00"]) < darkest
    ]
    # The quietest of the ones that are still legible: a secondary ink that
    # matches the primary is a hierarchy with one level in it.
    muted = min(quieter, key=lambda slot: contrast(slots[slot], slots["base00"]), default="base04")

    link = next(
        (
            slot
            for slot in ("base0D", "base0C", "base0E", "base0B", "base08")
            if contrast(slots[slot], slots["base00"]) >= _LINK_FLOOR
        ),
        "base0D",
    )
    return {"fg": ink, "muted": muted, "accent": link}


# Which base16 hue each syntax role wears. The eight hues were CHOSEN as syntax
# colours — base08 red, base09 orange, base0A yellow, base0B green, base0C cyan,
# base0D blue, base0E magenta — so a scheme picked for the app's chrome is
# already one somebody tuned for exactly this, and the roles map straight onto
# them with no second table to keep.
#
# `comment` and `operator` are NOT here and take `--muted` and `--fg` instead.
# They are the two that appear on nearly every line, and a fence where the
# punctuation is coloured is a fence where nothing is.
_CODE_HUES = {
    "keyword": "base0E",
    "type": "base0A",
    "function": "base0D",
    "name": "base08",
    "number": "base09",
    "string": "base0B",
    "escape": "base0C",
    "error": "base08",
}

# AA, against the ground a fence is actually drawn on — `--surface-2`, which
# under a scheme is base01 and not base00. Code is small text and there is a lot
# of it, so this is the one place that does not get the link's relaxed 3.5.
_CODE_FLOOR = 4.5


def _mixed(one: str, two: str, weight: float) -> str:
    """`one` moved `weight` of the way toward `two`, as `#rrggbb`."""
    channels = (
        round(int(one[at : at + 2], 16) * (1 - weight) + int(two[at : at + 2], 16) * weight)
        for at in (1, 3, 5)
    )
    return "#" + "".join(f"{value:02x}" for value in channels)


def _readable(hue: str, ground: str, ink: str) -> str:
    """The hue, darkened toward the ink until it clears AA on that ground.

    **The nominal mapping alone does not work, and this was measured rather than
    guessed**: base08–base0E straight onto `--surface-2`, over the nine families
    in both polarities, put 95 of 144 combinations below 4.5 — Default light's
    yellow at 1.25, Silk's blue at 1.79, Tomorrow's orange at 1.90. A terminal
    palette's hues are chosen against a terminal's background and most of these
    families have a light polarity with a near-white one.

    So the hue is kept and its lightness is not, which is `_chosen`'s argument
    applied to eight more values: the identity of the colour is what carries the
    meaning — a keyword stays recognisably magenta, a string green — and how dark
    it has to be to be read is the page's business rather than the scheme's.

    Mixing toward the INK and not toward black: on a dark palette the ink is
    nearly white, so the same function lightens a hue that is too dark to read
    there. One rule for both polarities, and the caller passes the ink it already
    measured.

    Twentieths, because a finer step buys a hundredth of a contrast point and a
    coarser one throws away hue nobody needed to lose.

    What it costs, said out loud: two adjacent hues darkened far enough can meet.
    PaperColor light is the one case in eighteen palettes — its orange and its
    yellow both land on `#694b33`, so a number and a type are the same brown
    there. Adjacent hues converging under darkening is what darkening does, and
    the alternative is a per-role nudge that would make each of these eight a
    value somebody tuned rather than a value the scheme decided.
    """
    if contrast(hue, ground) >= _CODE_FLOOR:
        return hue
    for step in range(1, 21):
        blended = _mixed(hue, ink, step / 20)
        if contrast(blended, ground) >= _CODE_FLOOR:
            return blended
    return ink


# Which of those ten each branch of Pygments' token tree takes. A branch and not
# a leaf: `Token.Literal.String` covers the fourteen kinds of string literal
# without any of them being written down here, because `_code_css` walks a token
# up to its nearest named ancestor. That is what keeps this list at fourteen
# entries against the eighty short class names Pygments actually emits, and it is
# why a token type added in a future Pygments release is coloured rather than
# left as unstyled ink.
_CODE_COLOURS = {
    Token.Comment: "comment",
    Token.Keyword: "keyword",
    Token.Keyword.Type: "type",
    Token.Name.Builtin: "function",
    Token.Name.Function: "function",
    Token.Name.Class: "type",
    Token.Name.Decorator: "type",
    # The module in `from x import y`, and the one this list was missing:
    # `test_every_class_the_highlighter_emits_is_either_coloured_or_known_ink`
    # rendered a real import and found `hl-nn` reaching the page as ink.
    Token.Name.Namespace: "type",
    Token.Name.Constant: "number",
    Token.Literal.String: "string",
    Token.Literal.String.Escape: "escape",
    Token.Literal.String.Interpol: "escape",
    Token.Literal.Number: "number",
    Token.Operator: "operator",
    Token.Punctuation: "operator",
    Token.Error: "error",
    # `Token.Name` itself is deliberately absent: a bare identifier is the code's
    # own ink, and a page where every variable is coloured is a page where the
    # colour has stopped meaning anything. These three are the ones that are not
    # identifiers — a YAML key, an HTML tag, a shell variable.
    Token.Name.Tag: "name",
    Token.Name.Attribute: "name",
    Token.Name.Variable: "name",
    # A fence holding a diff, which is a normal thing for a design record to
    # carry. Red and green rather than the ink they would otherwise take.
    Token.Generic.Deleted: "name",
    Token.Generic.Inserted: "string",
    Token.Generic.Heading: "function",
}


def _code_css(prefix: str = "hl-") -> str:
    """The highlighter's stylesheet, generated from Pygments' own token table.

    **Not a hand-written list of `.hl-k`, `.hl-s2`, `.hl-nf`.** Pygments emits
    eighty short class names and adds to them between releases; a list here would
    be a second copy of that table, correct on the day it was typed and quietly
    missing a token type after every upgrade — and a token nobody styled is not a
    visible bug, it is one word in a fence drawn in the body ink, which is what
    an unhighlighted fence looks like anyway.

    So every entry in `STANDARD_TYPES` is walked up to its nearest ancestor in
    `_CODE_COLOURS` and takes that colour. `Token` itself is in neither, which is
    the fall-through: plain text inside a fence is the page's own ink and needs
    no rule at all.

    Selectors are grouped by colour rather than written one to a line, because
    this block is inlined into every page that can draw a body and eighty rules
    of one declaration each is a page heavier for no reader's benefit.
    """
    grouped: dict[str, list[str]] = {}
    for token, short in STANDARD_TYPES.items():
        if not short:
            continue
        node = token
        while node is not None:
            if node in _CODE_COLOURS:
                grouped.setdefault(_CODE_COLOURS[node], []).append(f".{prefix}{short}")
                break
            node = node.parent
    return "\n".join(
        f"{', '.join(sorted(selectors))} "
        f"{{ color: var(--code-{role});{_CODE_STYLE.get(role, '')} }}"
        for role, selectors in grouped.items()
    )


# A comment is the one role told apart by its shape as well as its colour, in the
# preview and in the editor alike (`.ace_comment` in `render/editor.py`): its hue
# is `--muted`, which is the colour of everything on the page that is not the
# point, and italic is what says this grey is a comment rather than a caption.
_CODE_STYLE = {"comment": " font-style: italic;"}


# `nowrap`, so Pygments hands back the spans and nothing else: the `<pre><code>`
# around them stays markdown-it's, which is what keeps the `data-startline` the
# preview's scroll sync reads. `classprefix`, because Pygments' own names are one
# and two letters — `k`, `s2`, `nf`, `o`, `p` — and a stylesheet inlined into
# every page that draws a body has no business claiming `.p` and `.o`.
#
# **A token this file does not colour still gets a span**, and that is Pygments'
# shape rather than a choice: the formatter wraps anything with a short class
# name, so a bash fence carries an `hl-w` around every run of spaces and a Python
# one an `hl-n` around every identifier. Both are inert — `_code_css` emits no
# rule for either. A `Style` whose `styles` names only the tokens above was tried
# to suppress them and does not: `HtmlFormatter` builds its class map from
# `STANDARD_TYPES` and not from the style it was handed. The markup is a few
# hundred bytes on a page with fences on it, and the alternative is reaching into
# a private attribute of the formatter.
CODE_FORMATTER = HtmlFormatter(nowrap=True, classprefix="hl-")


def _slot_css(palette) -> str:
    """One palette as custom properties: the sixteen, and the three picks."""
    slots = palette.slots
    lines = [f"  --{slot}: {value};" for slot, value in slots.items()]
    for token, slot in _chosen(slots).items():
        lines.append(f"  --{token}: var(--{slot});")
    # The code palette, derived here for the reason `_readable` records. Written
    # into each family's own block rather than once against `[data-scheme]`, so a
    # scheme is one block a reader can check and not a value assembled from two
    # places.
    picks = _chosen(slots)
    ink, ground = slots[picks["fg"]], slots["base01"]
    lines.append(f"  --code-comment: var(--{picks['muted']});")
    lines.append(f"  --code-operator: var(--{picks['fg']});")
    lines.extend(
        f"  --code-{role}: {_readable(slots[slot], ground, ink)};"
        for role, slot in _CODE_HUES.items()
    )
    return "\n".join(lines)


def _scheme_css() -> str:
    """Every family, in the three states a theme choice can be in.

    The same three the app's own palette is written in and for the same reason:
    an explicit choice stamps `data-theme`, and the default — no attribute at all
    — follows the system. A scheme has to answer all three or a reader who has
    never touched the switch gets a light palette on a dark desktop.
    """
    blocks = []
    for family in FAMILIES:
        light, dark = _slot_css(family.light), _slot_css(family.dark)
        blocks.append(f':root[data-scheme="{family.key}"] {{\n  color-scheme: light;\n{light}\n}}')
        blocks.append(
            "@media (prefers-color-scheme: dark) {\n"
            f'  :root[data-scheme="{family.key}"]:not([data-theme="light"]) {{\n'
            f"    color-scheme: dark;\n{dark}\n  }}\n}}"
        )
        blocks.append(
            f':root[data-scheme="{family.key}"][data-theme="dark"] {{\n'
            f"  color-scheme: dark;\n{dark}\n}}"
        )
    return "\n".join(blocks)


# The scroll-and-freeze mechanism, shared by the pages that draw one full-width
# record table under the control bar — the plan's table and the records list.
# One copy because it is one invariant: the body scrolls inside `.table-scroll`
# while `thead th` holds against it, and a second spelling of that pair is how
# the two pages would drift the first time either was tuned.
#
# Every selector here is deliberately the lightest that can reach its cells —
# bare elements, (0,0,1) and (0,0,2) — so a page that includes this block can
# correct any of it with a single class or attribute. The table page does
# exactly that (`th.sorted`, `[data-col=…]`, `.scrolled td[…]`); what it must
# never do again is qualify a correction so far that it outranks the OTHER
# corrections — the `.table-scroll [data-col=…]` story told above `[data-col]`
# below.
_SCROLL_STYLE = """
/* The table body scrolls in here rather than in the page. `position: sticky` on
   a header needs a scroll container to hold against, and a container the height
   of its own content gives `top: 0` nothing to do.
   `max-height` and not `height`: three rows are three rows, and a table stretched
   to the window with 400px of nothing under the last one is a table that looks
   like it failed to load the rest. The graph's canvas is the other case — it has
   no size of its own — and it takes the same measurement as a `height`.
   That measurement used to be `100vh - 15rem`, a hand-count of the stack above
   the rows written down as a constant, and it had already been wrong once: the
   page gained a heading and the box ran past the bottom of the window. It is
   measured now, in the shell, and the same number answers the graph and the
   timeline.
   The overflow used to cut off the suggestion popups the cells open, on this
   table and on any table that borrowed the class; `attachSuggest` parks its list
   on the body now, so an ancestor's overflow no longer reaches it. */
.table-scroll { overflow: auto; max-height: var(--room);
                min-height: 9rem; overscroll-behavior: contain; }
table { border-collapse: collapse; width: 100%; font-size: 13px; }
th, td {
  border-bottom: 1px solid var(--line); padding: .3rem .5rem; text-align: left;
  /* Border-box, or a width set from a measured box gains the padding again and
     every column grows by exactly one cell's worth on the first drag. */
  box-sizing: border-box;
  /* A PR reference has no space in it, so at a narrow width it hangs over the
     next column instead of wrapping inside its own. */
  overflow-wrap: anywhere;
}
th { color: var(--muted); font-weight: 400;
     text-transform: uppercase; letter-spacing: .04em; font-size: 11px; }
thead th {
  position: sticky; top: 0; z-index: 3; background: var(--surface);
  /* A collapsed border is not painted on a sticky cell — the first row scrolls
     straight over the top of it — so the rule is drawn inside the box instead. */
  box-shadow: inset 0 -1px 0 var(--line);
}
"""


# The connectors that draw a row as a child of the row above it, shared by the
# two tables that draw a plan as a tree: the table page, where the rungs are
# computed in the browser over whatever the filters left, and the cycle page's
# betting table, where a pitch's tasks are drawn under it so their appetites can
# be typed at the meeting that argues about them.
#
# Only the DRAWING is here. Each table hangs it on a different cell — one on a
# frozen `[data-col="title"]`, the other on the betting table's name column — so
# the indent and the positioned ancestor these absolute boxes need stay beside
# the cell that provides them, and each says in its own sheet which rule that is.
# Sharing those too would mean one selector reaching two tables whose cells have
# nothing in common but a purpose, which is how a rule meant for one page ends up
# deciding the geometry of another.
#
# The connectors are borders and not characters. `├─` and `└─` line up only in a
# monospace face and both of these columns are proportional — and a screen reader
# announces "box drawings light up and right" before every child's title, which
# is why the wrapper is `aria-hidden` and holds nothing to read.
_TREE_STYLE = """
.tree { position: absolute; left: .25rem; top: 0; bottom: 0; display: flex; }
.tree .rung { position: relative; width: 14px; }
/* The vertical: full height where the branch carries on past this row, and half
   of it on the last child drawn, which is the whole difference between `├` and
   `└`. `blank` draws neither, and it is a rung rather than a margin so that the
   levels stay in step down the column. */
.tree .line::before, .tree .tee::before, .tree .end::before {
  content: ""; position: absolute; left: 6px; top: 0; width: 1px;
  background: var(--line-strong);
}
.tree .line::before, .tree .tee::before { bottom: 0; }
.tree .end::before { height: 50%; }
/* The stub, stopping short of the title so the word is not touched by a rule. */
.tree .tee::after, .tree .end::after {
  content: ""; position: absolute; left: 6px; top: 50%; width: 6px; height: 1px;
  background: var(--line-strong);
}
"""


# **On a phone a row is a card**, on the two tables a plan is read down: the
# records list and the plan's table. At 390px the records list was a 1299px table
# in a 350px box, so a reader saw a kind chip and the first twenty-odd characters
# of each title, cut mid-word with no ellipsis; the plan's table gave its title
# about fifteen characters and cut its status to `IN PROGR`. A title is the thing
# being read, and a phone has room for one column.
#
# So the title wraps across the whole card and a few cells follow it on one line.
# The SAME rows, restyled — not a second list drawn beside the table. Every filter,
# every live redraw, every row mark and every empty state on these pages is
# written against `<tr>`s, and a second builder for the phone would be each of
# those written twice. Which cells follow the title is each table's own choice,
# and it says so in its own sheet with `order` (title first, at -1) and by putting
# `display: block` back on the cells it keeps; everything here is the mechanism.
#
# Specificity, resolved rather than guessed: `.carded > table > tbody > tr > td`
# is (0,1,4), which beats every rule that sets padding, a border, a ground or a
# position on these cells — the shared `th, td` at (0,0,2), the frozen columns'
# bare `[data-col]` at (0,1,0), the severity grounds' `td.sev-cell-…` at (0,1,1),
# the dimmed row's `tr.context > td` at (0,1,2). The tree's indent, `tr.dN >
# td[data-col="title"]` at (0,2,2), is the one it does not beat, and it
# needs the title's own (0,2,4) below, which says `padding: 0` again for exactly
# that reason — (0,1,4) loses to it on the class. The grounds go because a ground
# on one chip inside a card is a patch, not a state: the card says it instead.
#
# `:not([hidden])` on the row because the browser's own `[hidden]` is (0,1,0) and
# the row rule below is (0,2,3) without it — any `hidden` row on a carded table
# would come back on a phone. The records list pins its own `tr[hidden]` at
# (1,1,2) and would survive; the table pins nothing, and is what this is for.
_CARD_STYLE = (
    """
@media """
    + PHONE
    + """ {
  /* (0,2,1), one class over `table.unfitted`'s phone rule in the shell, which
     sizes the records list to its content: a card list that wide is one line
     of title per card and a box that scrolls sideways again. */
  .table-scroll.carded > table, .carded > table > tbody { display: block; width: auto; }
  /* The headers sort and size columns, and a card has no columns. */
  .carded > table > thead { display: none; }
  .carded > table > tbody > tr:not([hidden]) {
    display: flex; flex-wrap: wrap; align-items: center; gap: .3rem .6rem;
    /* The tree's containing block, now that the title cell is not sticky: the
       connectors are drawn down the whole card rather than down the title. */
    position: relative;
    padding: .5rem .5rem .6rem; border-bottom: 1px solid var(--line);
  }
  .carded > table > tbody > tr > td {
    display: none; padding: 0; border: 0; background: none;
    white-space: nowrap;
  }
  /* The title takes the whole first line and wraps there. Static, not sticky:
     a frozen column is a column, and `position: sticky` here would also keep
     being the box the tree's connectors are measured against. */
  .carded > table > tbody > tr > td[data-col="title"] {
    display: block; order: -1; flex: 1 0 100%; position: static; padding: 0;
    white-space: normal; font-size: 15px; line-height: 1.35;
  }
  /* The link is the card's target: a block with room above and below it, so
     the thing a thumb aims at is the line it reads and not twenty pixels of
     underlined text. */
  .carded > table > tbody > tr > td[data-col="title"] a { display: block; padding: .2rem 0; }
  /* The rows that are not records — nothing matched, or the create control —
     keep their one cell. */
  .carded > table > tbody > tr:not([data-id]) > td { display: block; flex: 1 0 100%; }
}
"""
)


_SUGGEST_STYLE = """
/* Absolute against the page, not against the cell it belongs to: `attachSuggest`
   parks the list on the body and writes its `top` and `left` in page
   coordinates. As a child of its own cell it was clipped by `overflow` on any
   ancestor — the table's rows scroll inside `.table-scroll` — and trapped in the
   stacking context of a sticky frozen column. Nothing on the page carries
   `position: relative` for this any more; there was such a rule, `dd, td.edit`,
   and it was also stealing `position: sticky` from the table's title column. */
.suggest { position: absolute; z-index: 20; margin: 0; padding: 0; list-style: none;
           background: var(--surface); border: 1px solid var(--line-strong);
           border-radius: 3px; min-width: 14rem; max-height: 16rem; overflow-y: auto;
           box-shadow: 0 4px 14px rgba(0,0,0,.12); font-size: 13px; }
.suggest li { padding: .25rem .5rem; cursor: pointer; }
.suggest li.on { background: var(--accent); color: var(--on-accent); }
textarea.dropping { outline: 2px dashed var(--accent); outline-offset: -2px; }
/* **The marks take the row, less what the full-page toggle needs, and wrap
   inside it.** `flex: 1 1 0%`: a basis of nothing and all the growth, so the
   line the bar is laid out on always has room for the toggle beside it, and the
   marks get everything else — one row where that is enough, and wrapped inside
   their own box where it is not.

   It was `flex: none`, and before that the default. The default let the status
   message beside the marks share the shrink, so a 97-character upload message
   wrapped them at every width from 1000 to 1920 with the break inside a group;
   `flex: none` stopped that by refusing to shrink at all, with a `max-width:
   40rem` query to give the shrink back on a phone. But the column the bar is
   drawn in is not the window: beside the fields it is the measure less the
   facts' track and a seam, about 600px in a 1000px window, and the query never
   fired there. The marks ran off the end of the column, which is a scrollport,
   so the full-page toggle — the last thing on the row — sat 53px past its edge
   and could not be pressed. The Template button, 2026-10-09, made that the case
   at the default measure too.

   The message no longer shares the row at all — see `.markbar > .hint` — so
   nothing but the toggle competes with the marks for it, and the toggle is a
   fixed 30px. */
.marks { display: inline-flex; gap: .15rem; align-items: stretch; flex-wrap: wrap;
         flex: 1 1 0%; }
/* The line between one group of marks and the next. `align-self: stretch` so it
   is the height of the buttons rather than of the text inside them. */
.marks .sep { width: 1px; background: var(--line); margin: 0 .3rem; align-self: stretch; }
/* What is left after the shell's rule, and every line of it is DENSITY rather
   than style. The corner is gone from here: 3px was this bar's own, jcanton
   preferred it to the app's 2px, and the app moved — so keeping a copy of it
   here would be an exception about a number that is no longer exceptional.
   `min-width`, the padding and the 12px are what fit sixteen buttons on one row
   above a document; `var(--line)` and `var(--muted)` in place of the default's
   `--line-strong` and `--fg` are the same argument in ink — sixteen controls at
   full contrast would shout over the writing they sit on. */
/* 1.8rem and not 1.9: eighteen buttons, the toggle and four rules in the 664px
   the default measure gives the column, on one row. At 1.9 they needed 680. */
button.mark {
  font-size: 12px; line-height: 1; min-width: 1.8rem; padding: .3rem .35rem;
  border-color: var(--line); color: var(--muted);
}
button.mark:hover { border-color: var(--accent); color: var(--accent); }
/* The history group. A drawing has no baseline to sit on, so the box centres it
   the way `.draft-do` centres the check and the cross rather than padding it
   like a word. */
.marks .hist { display: inline-flex; align-items: center; justify-content: center;
               line-height: 0; }
/* An SVG nothing sizes lays out at 0x0, and this application has shipped that
   twice. 13px against the 12px letters beside it, because a stroked outline
   reads a shade smaller than a glyph in the same box. */
.marks .hist svg { display: block; width: 13px; height: 13px; }
/* **Empty says so**, which is the failure mode this group was held back for.
   `:hover` is named explicitly because `button.mark:hover` is (0,2,1) and would
   otherwise beat a bare `button.mark:disabled` at (0,2,1) on order alone and
   light up a control that will not act; `button.mark:disabled:hover` is (0,3,1)
   and wins outright — resolved with `tests/cascade.py`, not guessed at. */
button.mark:disabled, button.mark:disabled:hover {
  cursor: default; background: var(--surface-2);
  border-color: var(--line); color: var(--muted); opacity: .45;
}
.doc img { max-width: 100%; height: auto; }
/* Two figures in ONE paragraph stand side by side and share the width — no
   blank line between them, which is how markdown already says "these belong
   together". jcanton, 2026-08-25, asking for side-by-side figures without a
   number to type for the common case.

   The paragraph is the container, so this costs no new syntax and no new
   element: `p:has(img + img)` is a paragraph holding more than one, and the
   `flex` on it is what divides the room. `{width=…}` still overrides, because
   `flex: 1 1 0` yields to an explicit width — which is exactly the layering
   somebody wants when two of three figures are equal and the third is wider.

   `:has()` because the alternative is a class the author has to remember, and a
   layout that only happens when somebody remembers is a layout that mostly does
   not happen. Baseline in every engine since 2023; where it is not supported
   the figures stack, which is what they did before this rule. */
.doc p:has(img + img) {
  display: flex; flex-wrap: wrap; gap: .6rem; align-items: flex-start;
}
.doc p:has(img + img) img { flex: 1 1 0; min-width: 0; }
/* A table in a shaping document. Tables have parsed since the day `_MD` was
   given the rule, and drew as four words in a row with no lines anywhere —
   which nobody had to look at until the toolbar gained a button that writes one.
   Here and not beside `_DETAIL_STYLE`'s other `.doc` rules because this
   stylesheet is loaded by the table, the cycle page and the record page in both
   modes (grep `_SUGGEST_STYLE` in the `_page` calls) — which is what kept this
   at one copy while the record pages still carried a `.doc` sheet of their own,
   and is still the reason a second copy would be a place for two pages to
   disagree about what a table is.
   A rule under the headings and a hairline between rows: a full grid is a
   spreadsheet, and what a reader needs is to see where a row stops.
   Resolved with `tests/cascade.py` rather than guessed at, because this
   stylesheet is also loaded by the plan's table, whose own sheet carries a bare
   `th`: `.doc th` is (0,1,1) against that (0,0,1) and wins every property
   declared here, and the table page has no `.doc` on it for the rest of that
   bare rule to reach. */
.doc table { border-collapse: collapse; margin: 0 0 1rem; font-size: 13px; }
.doc th, .doc td { text-align: left; vertical-align: top; padding: .25rem .9rem .25rem 0; }
.doc th { border-bottom: 1px solid var(--line-strong); font-weight: 600; }
.doc tbody tr + tr td { border-top: 1px solid var(--line); }
/* And the rule the toolbar's other new button writes. Chrome's default `hr` is
   a 1px INSET border, which the dark theme renders as a bright bar heavier than
   every other separator on the page — a divider that shouts is a divider that
   reads as a heading. */
.doc hr { border: 0; border-top: 1px solid var(--line-strong); margin: 1.4rem 0; }
.suggest .dim { opacity: .6; }
.suggest li.on .dim { opacity: .85; }
"""


# The editing surface, in one place, because it was once drawn twice. Before the
# record pages folded into `_DETAIL`, `_ISSUE` and `_NOTE` put the mode class on
# `<body>` and kept their own copies of `.bodybar` and `.body-field` — so the
# toolbar, the box and the two bars either side of it were two declarations of
# one thing, and only one of them ever got a fix: the note page had the hill and
# the issue page a bare `<select>`, in the same commit, by the same author. That
# is what a second surface does, and it is why there is no second surface.
#
# **Which way the unification went was decided by a structural fact, not a
# preference.** The detail template is rendered once per record and the static
# export puts every record in ONE document, so "is this being edited" is a
# property of an article and cannot be a class on `<body>`. This block is
# written against `.record.editing` once.
#
# Concatenated at the END of the stylesheet, and that is load-bearing rather
# than tidy. `textarea.body-field` and `textarea.field` are both (0,1,1), and
# `input.field, select.field, textarea.field { font: inherit }` in `_DETAIL_STYLE`
# sets the same two properties the declaration below does — so at the front of
# the sheet the box would resolve to the page's sans face while the column of
# line numbers beside it stayed monospace, which is ask 4 broken by a stylesheet
# reordering. Resolved with `tests/cascade.py` rather than guessed at.
_EDITING_STYLE = """
.bodybar { display: none; gap: .6rem; align-items: baseline; margin: 1rem 0 .3rem; }
/* The second row sits under the first rather than a paragraph's worth away: they
   are two halves of one bar, and the box they belong to is below both. */
.bodybar.markbar { margin-top: .25rem; flex-wrap: wrap; }
/* **What the bar says goes under it, never beside it.** An upload's progress
   and the gutter's note are sentences, the longest 97 characters, and beside
   the marks they either squeezed them onto two rows or were squeezed to nothing
   themselves. A line of their own, after the toggle in `order`, and none at all
   while they are empty — which is nearly always, and an empty flex item still
   costs a gap either side. `overflow-wrap: anywhere` because the longest of
   them is one word: `assets/` and sixty-four hex digits, 550px on a 460px
   column. */
.markbar > .hint { order: 2; flex: 1 1 100%; min-width: 0; overflow-wrap: anywhere; }
.markbar > .hint:empty { display: none; }
.record.editing .bodybar { display: flex; }
.record.editing .field[hidden] { display: none; }
/* One declaration for the box and for the numbers beside it. Written twice, the
   gutter walks out of step with the lines it names by a pixel a line, which is
   invisible at the top of a document and half a row down at the bottom of one —
   and an invariant written twice is an invariant guarded once. */
/* The seat layer is in the list because `--gutter` is written in `ch`, and `ch`
   is resolved by whoever USES the value: the column and the box's padding both
   resolve it in this face, and `.bodywrap.numbered .seat { left: var(--gutter) }`
   was resolving the same token in the page's sans face and starting the bands a
   pixel to the right of the text they sit behind. */
textarea.body-field, .gutter, .seats { font-family: var(--font-mono);
                                       font-size: 13px; line-height: 1.55; }
/* And `width: 100%` means the box, not the box plus its padding and its border.
   The detail page got this by accident, off `input.field, select.field,
   textarea.field`; the record pages had no such rule, so their `width: 100%`
   textarea was content-box and hung 29px past the container it was in — visible
   the moment that container became a pane of a split rather than a column with
   room to spare. */
textarea.body-field { box-sizing: border-box; }
/* Ask 4. The column is the box's own left padding, so the numbers sit in space
   the text has already been kept out of rather than over the top of it — which
   also means the mirror that measures the lines is measuring the same content
   box the reader is looking at, because it copies the padding.
   `--gutter` is set from the page, in `ch` of this face, so the column is as
   wide as the widest number and no wider. */
.gutter { position: absolute; left: 0; top: 0; bottom: 0; width: var(--gutter, 0);
          overflow: hidden; pointer-events: none; color: var(--muted);
          text-align: right; }
.gutterrows { position: absolute; left: 0; right: 0; top: 0; }
.lineno { position: absolute; right: .45rem; }
.bodywrap.numbered textarea.body-field { padding-left: var(--gutter); }
/* And the bands start where the text does. A band that runs under the numbers
   tints them with somebody else's colour, which reads as the gutter belonging to
   whoever is in the room. */
.bodywrap.numbered .seat { left: var(--gutter); }
/* Asks 5 and 7, and the two facts either side of them: the strip along the FOOT
   of the box, which is where the note this is modelled on puts them. Under the
   box and not above it, and that is the whole reason there are two bars rather
   than one — the toolbar is what you reach for while writing a line and belongs
   above the line; where the caret is and how long the document is are things you
   look down at, and a row of numbers between the toolbar and the text is a row
   between a control and the thing it controls.
   Smaller than the toolbar and in the muted ink: everything in it is a fact
   about the document rather than an instruction, except the two pickers, which
   earn their weight by being the only things in the row that respond to a
   press. */
.statusbar { margin: .25rem 0 0; font-size: 11px; color: var(--muted);
             flex-wrap: wrap; }
.stat { white-space: nowrap; }

/* The footer's own rules are the SHELL's — see `#build` there. They were here,
   in a sheet six of the app's pages load and the other five do not, so the
   footer was 11px muted mono under a hairline on a record and 14px sans with
   accent-coloured links on the table. Nobody saw it while the footer scrolled
   off the bottom of the long pages; the moment every page kept its footer in
   view, one app had two of them. */
/* Not in a handout, and not on a projector. `@media print` in the deck's own
   sheet drops the app's chrome; this one is on every page, so it says so here. */
@media print { #build { display: none; } }
/* A picker that looks like the words beside it until you point at it. `Spaces:
   2` is a value that states itself and is its own click target; drawing it as a
   button with a border would make it the loudest thing in a row of quiet facts,
   which is backwards — it is a setting somebody changes twice a year. So this is
   the shell's default declined on purpose, and declining it is what `background:
   none; border: 0` under a class means: the class outranks the element selector,
   which is why the exception can be made here rather than by editing the rule. */
button.stat.pick { font: inherit; color: inherit; background: none; border: 0;
                   border-radius: 3px; padding: 0 .15rem; cursor: pointer; }
button.stat.pick:hover { color: var(--accent); }
/* Over the ceiling. The one thing in this row that is not a fact but a refusal
   waiting to happen, so it is the one thing drawn in the colour of a refusal —
   and the word is in the element too, because a colour on its own is a channel a
   dichromat does not have. */
.stat.over { color: var(--danger); font-weight: 600; }
/* What a phone's editor can spare. A keymap is a set of keys a phone has no
   keyboard for, and its picker was the item that wrapped the strip onto a second
   line under the box. The marks' separators are a gap between groups, and the
   gaps were what pushed sixteen 30px buttons onto a third row at 350px — a row
   holding one `—`, 27px of the height Ace has least of with the keyboard up.
   "Format tables on save" goes for the same reason: it is a setting somebody
   changes once, and on a phone it is the item that wraps the strip. */
@media """ + PHONE + """ {
  .statusbar .keymap, .statusbar .tablefmt { display: none; }
  .marks .sep { display: none; }
}
.bodywrap { position: relative; }
/* Three states of one thing, drawn as one control: adjacent segments inside a
   single bordered box, the pressed one filled. Visible outside a session as
   well as in one, because the segments ARE the door in: `edit` and `both`
   open the session they are views of, and a door drawn only inside the room
   it opens is not a door. A reader the server would refuse a write from gets
   no bar at all — `_viewbar` decides that — so there is no rule here for a
   page that should not have one. */
/* No `overflow: hidden`, and that is a correction rather than a simplification.
   The shell's focus ring is `outline: 2px solid var(--focus)` at `outline-offset:
   2px`, drawn entirely OUTSIDE the segment's border box, and the segments fill
   this container's padding box exactly — so clipping the container clipped the
   ring away on every side. Pixel-diffed against the unfocused shot: 6 differing
   pixels on the first segment, against 404 for Save on the same page. The
   corners the clip existed for are given to the end segments instead. */
.views {
  display: inline-flex; vertical-align: middle;
  border: 1px solid var(--line-strong); border-radius: 3px;
}
/* The one place in the app where a control does NOT wear the shell's rectangle,
   and it says so here because that rule is the default and an exception has to be
   argued where it is made. A segment is not a button that happens to be next to
   two others: the three are one control, the group above draws the one rectangle
   they share, and giving each segment its own would put a doubled border down
   every join. So `border: 0` here, and the corners below are the group's inner
   radius — 3px outside minus the 1px border it is inside of.

   `border-radius: 0` on the segment itself and not merely on the middle one: the
   shell's rule reaches every button, so a segment that declared nothing took the
   app's corner, and the middle of three came out with three rounded pixels at
   each end. Nothing was visible until a segment was pressed, at which point the
   accent fill pulled away from its neighbours and left the group's ground showing
   through four notches. */
.views .seg { font: inherit; line-height: 0; padding: .3rem .55rem; border: 0;
              border-radius: 0; cursor: pointer;
              background: var(--surface); color: var(--muted); }
.views .seg:first-child { border-radius: 2px 0 0 2px; }
.views .seg:last-child { border-radius: 0 2px 2px 0; }
/* And above its neighbours while it has the ring: the segments are adjacent, and
   a later sibling's background paints over the two pixels of ring that reach it. */
.views .seg:focus-visible { position: relative; z-index: 1; }
.views .seg + .seg { border-left: 1px solid var(--line); }
.views .seg:hover { color: var(--accent); }
.views .seg[aria-pressed="true"] { background: var(--accent); color: var(--on-accent); }
/* An SVG that nothing sizes lays out at 0x0, and this application has already
   shipped two empty boxes where a check and a cross should have been. Sized
   here, drawn in `currentColor`, so a pressed segment's icon is the ink the
   segment sets and not a colour of its own. */
.views .seg svg { display: block; width: 15px; height: 15px; fill: none;
                  stroke: currentColor; stroke-width: 1.6;
                  stroke-linecap: round; stroke-linejoin: round; }
/* Editing is the same page you were reading. jcanton, 2026-08-24: the preview
   view "looks perfect", the other two become the same style of page — the nav
   alive, the article at `--measure`, centred — and "page elements should not
   move or appear/disappear when switching views".

   The full-page surface this block used to build is gone whole: `position:
   fixed; inset: 0` over the page, `body.fullpage { overflow: hidden }`, an
   `inert` sweep of the nav, the corner controls moved onto the surface, and a
   `min-height: 0` chain that made the panes scroll instead of the page. Every
   one of those rules managed a surface that painted over the page, and with no
   surface there is nothing left to manage. The two defects the deleted rules
   were written for cannot come back by this route: the corner controls
   "disappeared" because an opaque fixed article covered the nav, and the
   writing box measured 50px because a `height: 100%` box sat in an `auto` grid
   row — there is no covering article and no `height: 100%` box any more. */
/* Side by side, the panes take the whole width of the page. They used to be
   one measure plus one body, `2 * --measure - 21rem`, so that the preview kept
   the reading width and the growth was all editor; on a wide window that left
   half the screen empty, with `#grip` hidden in this view and nothing to widen
   it by (jcanton, 2026-12-02). The splitter is this view's width control.
   `max-width: 100%` on the base `.panes` already says the same for a narrow
   window. Which way the cascade resolves: `article.record.view-both .panes` is
   (0,3,0) against the base `.panes` at (0,1,0), so the split wins on weight. */
article.record.view-both .panes { width: 100%; }
/* Both panes at one height, and it is the height the box already has:
   `resize: none`, because a box dragged taller than the pane beside it un-pairs
   the two, and the rendered pane takes the same number with a scrollbar of its
   own. The pane scrolls INSIDE the page on purpose: the scroll sync maps both
   sides in pane pixels, and a pane that grows with its content has no
   `scrollTop` for the sync to drive.

   `--writing` is gone from both of them and the height is the room the column
   has: the pair was pinned to a remembered number, and a number is exactly what
   a window resize makes stale. `100%` of a `.bodysplit` that is itself the
   growing row of `.main` says the same thing without one.

   And the box needs no rule of its own in this view any more. It had one because
   the base rule said `min-height: var(--writing)` and a minimum would stretch a
   pane the split means to keep level with its neighbour; with the token gone the
   base rule sets no height at all, `article.record.editing textarea.body-field`
   gives every view the same `height: 100%`, and a second declaration saying the
   same thing at the same weight is only a thing to keep in step. The preview
   pane below still needs its own: it exists in this view and in no other. */
/* The rendered pane also loses `.doc`'s top rule and the space above it: those
   separate a document from the facts stacked over it, and in this view the
   pane's neighbour is the box beside it, which carries neither.

   **No scroll anchoring on either pane**, because in this view only a person may
   scroll them. When a pane re-flows (the join dragged, the comments panel
   opened, the window resized), Chrome moves its `scrollTop` to hold something in
   place and fires `scroll`, and the sync cannot tell that from a reader. On the
   preview it drove the editor from maps measured at the old width: six presses
   on the join moved the editor 113px before Ace had even re-wrapped. The plain
   box is anchored too, because Chrome lays a textarea's text out in a tree of
   its own, and it jumped 1,531px with nobody touching it. Holding the panes
   level across a re-flow is `relevel`'s job. */
article.record.view-both #body-preview { height: 100%; overflow-y: auto;
                                         border-top: 0; padding-top: 0; }
article.record.view-both #body-preview,
article.record.view-both textarea.body-field { overflow-anchor: none; }
/* Two columns in the middle view, and the reader says where the join is —
   jcanton, 2026-08-20: "in the side-by-side edit-preview view, can you make it
   possible to horizontally resize the editor vs the preview boxes? keeping their
   total width constant (so they don't move the fields which are displayed on
   their right)".

   **The constant total is structural, not arithmetic**, and that is why this is
   one property and a track rather than a layout engine: `.panes` gives `.facts` a
   fixed `20rem` track beside this whole grid, so a ratio inside `.bodysplit`
   cannot move that column however far the handle is dragged. There is no sum to
   keep balanced and so nothing that can drift out of balance.

   **One ratio, and `fr` shares out the rest.** The script writes it as two
   whole-pixel `fr`s (`--split` and `--split-rest`, see `applySplit`) so that no
   pane lands a 64th of a pixel short, and both come from one stored number, so
   they cannot disagree. `fr` shares out what is left after the handle's own
   track, so the pair IS the two panes' share of each other at every window
   width, and a window resize cannot make it stale.

   `minmax(0, …)` on both prose tracks and not a bare fraction, which is older
   than this change and must not be lost: a grid track's default minimum is its
   content, and one unbroken line of prose is wider than half a window — which
   pushed the other pane off the side instead of wrapping.

   The middle track is two seams, the room either side of every other join in
   `.panes`, so the handle's line lands where the facts' and the comments' do. `display: grid` is
   declared here and not on a bare `.bodysplit`, because outside this view the
   split holds one visible pane and a block is the honest layout for it. */
article.record.view-both .bodysplit {
  display: grid;
  grid-template-columns:
    minmax(0, var(--split, 1fr)) calc(2 * var(--seam)) minmax(0, var(--split-rest, 1fr));
}
/* Not a control in either of the other two views, on the pages that inline this
   sheet with no document to split — the cycle page, the cycles index and the
   deck, the `_DETAIL_STYLE` loaders with no `.bodysplit` in their markup — or
   outside the surface. Absent rather than disabled: a separator in the tab
   order that divides nothing is a control that lies about what the page can
   do. */
#splitter { display: none; }
/* `touch-action: none` because the alternative is the browser deciding this drag
   was a pan: it then revokes the pointer with a `pointercancel` and no `pointerup`
   at all, which is the one way a captured pointer can still leave a handle stuck
   to the cursor. The script carries the branch for when it happens anyway; this
   is what stops it being asked for. */
article.record.view-both #splitter {
  display: block; position: relative; cursor: col-resize; touch-action: none;
}
/* The line down the middle, which was `#body-preview`'s `border-left` and its
   centring padding and negative margin. The same pixel in the same place, drawn
   by the handle now, because the affordance has to land on the line that is
   already there and two lines down the middle is worse than none. The rule this
   replaces is in the `width <` block below, where there is no handle to draw it. */
article.record.view-both #splitter::before {
  content: ""; position: absolute; top: 0; bottom: 0; left: 50%;
  width: 1px; background: var(--line);
}
/* And the grip, which is `#grip::before` in every dimension the two can share.
   What it does not copy is the fade, deliberately: the width grip floats in the
   page's margin with nothing else to say it is there, this one is an ink change
   on a rule the reader can already see, and a second animated rule in an app
   whose motion is one rule, one comment and one inventory test would cost all
   three to buy nothing.

   **Nothing at rest**, so that this join looks like every other one in `.panes`
   until the pointer is on it: the cursor and the grip under it say it can be
   dragged. 20px wide and centred, the width it had in the 1.5rem track. */
article.record.view-both #splitter::after {
  content: ""; position: absolute; left: calc(50% - 10px); width: 20px; top: 50%;
  height: 48px; transform: translateY(-50%); border-radius: 2px;
  background: var(--line-strong); opacity: 0;
}
article.record.view-both #splitter:hover::after,
article.record.view-both #splitter.dragging::after {
  opacity: 1; background: var(--accent);
}
/* Below the width where the facts stop being a column on the right there is
   nothing to hold still, which is the whole of what this handle is for — so it
   goes, and what is left is exactly the layout of the two panes before it
   existed.

   `@container` now, where this was `@media (width < 58.5rem)`: that number was
   viewport arithmetic for a surface that WAS the window — 56rem of container
   plus the fixed surface's `1.25rem` of padding a side — and the surface is
   gone. `.panes` hands the facts their track at a container width of 56rem and
   `.panes` IS the container (it was `article.record` until 2026-08-24), so
   asking the same container the same number is what keeps the handle and the
   facts column flipping at the same pixel by construction rather than by two
   spellings staying in step. Both blocks measure the panes and neither measures
   the window, which is what that move had to preserve.

   Same selectors as above, so this takes the ties on order and not on weight.
   `cascade.py` skips at-rules by construction, so this half is asked of Chrome. */
@container (width < 56rem) {
  article.record.view-both .bodysplit {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); column-gap: calc(2 * var(--seam));
  }
  article.record.view-both #splitter { display: none; }
  article.record.view-both #body-preview {
    border-left: 1px solid var(--line); padding-left: var(--seam);
    margin-left: calc(-1 * var(--seam));
  }
}
/* Preview only: the box goes, and the two bars of CONTROLS go with it. A toolbar
   over no box is sixteen buttons that write into nothing, and a status bar over
   no box is a caret position for a caret nobody can see.

   **`#seatbar` is the third `.bodybar` here and it stays, deliberately.** The
   list used to be described as "the two bars" over three class names, on a
   surface that has four — which is how the next one added gets forgotten the
   same way. So the rule is what a bar IS, not how many there are: the two named
   below are controls for a box, and the seat bar is not a control at all. It is
   a fact about the document — who else is in it — and the document is still on
   the screen. It is also the ONLY live signal left in this view: the room goes
   on applying somebody else's keystrokes to the text under the rendered pane,
   and a reader watching a preview change under them with nothing on the page to
   say why is the worse of the two silences. It costs no space when nobody else
   is here, which is most of the time, because `#seatbar` carries no margin.

   Only the create form ever shows this view's pane: a stored record's `view`
   is the landing, where the article is not `.editing` and the two-mode rules
   already keep every one of these off the page. The (0,3,1)s below outrank
   `.record.editing .bodybar` at (0,3,0), which is the rule that would
   otherwise put the bars up — resolved in `tests/cascade.py`, not guessed. */
article.record.view-view .bodywrap,
article.record.view-view .statusbar,
article.record.view-view .markbar { display: none; }
/* **The document's column is a frame, and only the writing inside it moves.**
   jcanton, 2026-09-16: "the text box itself should not scroll (currently it can
   scroll and hides the buttons for text formatting right on top of it)".

   The complaint is precise and it is about the wrong box scrolling. `.main` was
   ordinary flow — the formatting bar, then the box, then the status strip — so
   the column's scrollport carried all three and the bar went up and out of the
   window the moment you were a page into a long document. The bar belongs to the
   box; a box you cannot reach the controls for is worse than one you cannot see
   the end of.

   So `.main` stops being a scrollport and becomes a column: `#marks` and the
   status strip keep their rows, `.bodysplit` takes what is left, and the writing
   scrolls where writing should — inside the box, which is what a textarea and
   what Ace both already do without being asked.

   Editing only. In the read view `.main` is one document with nothing pinned
   above it, and it keeps the scrollport the query above gives it. */
article.record.editing .panes > .main {
  display: flex; flex-direction: column; overflow: hidden;
}
/* The writing box takes what the column has, and never less than this. The floor
   is for the stacked layout, where `.main` is a grid item in a content-sized row:
   a box asking for 100% of a parent whose height is decided by its content is a
   box asking for 100% of itself, and Chrome answers 0. Measured at a 900px
   window — `test_the_writing_views_are_usable_at_a_window_that_is_not_wide`
   reported a write view giving the document no lines at all.
   16rem and not the 60vh the dropped `--writing` carried: a floor is not a
   height, it is the point below which the box stops being a place to write, and
   `>= 12` lines is what that test has always called usable. Where the column has
   room the floor never binds; where it does not, `.panes` scrolls rather than the
   box collapsing. */
article.record.editing .bodysplit { flex: 1; min-height: 16rem; }
/* The box is the room it is in. `--writing` used to size it — a remembered
   height, with a drag handle on the corner to set it — and jcanton dropped both
   on 2026-09-16 rather than keep a control whose whole range above the window
   puts the page back to scrolling. `#grip` and `#splitter` stay; they are
   widths, which is what he asked to keep when the full-page surface went.

   `height: 100%` and not `flex: 1` on the textarea: it is inside `.bodywrap`,
   which is the positioned ancestor the seat bands and the line-number gutter
   both resolve against, so the box that has to be told the height is the wrap
   and the field simply fills it. */
/* `height: 100%` on the wrap and not `flex: 1`, which is what this was written
   as and which works in exactly one of the two views. `.bodysplit` is a grid
   only side by side; in the edit view it is an ordinary block, so a flex
   declaration on its child sets nothing and the wrap collapsed to its content —
   which for Ace is nothing at all, because Ace draws an absolutely positioned
   renderer inside whatever box it is handed. A 0px box, no lines, and
   `tests/test_seats.py` reporting that no seat band was drawn for any of four
   samples. A height resolves against a definite parent in both layouts, and
   `.bodysplit` is definite in both: it is the growing row of `.main`. */
article.record.editing .bodywrap { height: 100%; min-height: 0; }
article.record.editing textarea.body-field { height: 100%; min-height: 0; resize: none; }
/* **Full page: the article over the whole window, and only the writing left in
   it.** jcanton, 2026-09-25, the drawing popup's toggle for the record editor
   (`wholePage` in `_VIEWS` has the argument). `position: fixed`, and it is an
   overlay the way `.drawpopup` is, not a layout: the page under it is left
   exactly as it was, still filling the window, so taking the class off is the
   whole of the way back.

   z-index 15: over the nav's menus at 12, which it covers; under everything
   parked on the body that has to open OVER the writing — the `[` completion
   (20), the card (20), the right-click menu (25) and the drawing popup (40). A
   menu that opens behind the box it was opened from is a menu that does not
   open. The commit bar's sticky 10 is not in that list because it is inside
   this box, in the stacking context the box makes.

   `.editing` in every selector, so a `whole-page` left on an article that has
   stopped editing draws nothing. */
article.record.editing.whole-page {
  position: fixed; inset: 0; z-index: 15;
  margin: 0; padding: .75rem 1.25rem; box-sizing: border-box;
  background: var(--bg);
}
/* What is left is named, and everything else goes: the switcher's row with Save
   in it, the delete question that row can open, and inside the form the panes'
   writing column. Named rather than listing what to hide, so the next thing
   somebody adds to the header is off the full page until somebody decides it
   belongs there, rather than on it because nobody did. Inside the writing
   column the list is the other way round, and short: `.hints` and `.progress`
   sit above the bars and are reading, not writing, and everything else in that
   column is the writing or news about saving it. */
article.record.editing.whole-page > :not(.toolrow, .confirming, form),
article.record.editing.whole-page > form > :not(.panes),
article.record.editing.whole-page .panes > :not(.main),
article.record.editing.whole-page .panes > .main > :is(.hints, .progress) { display: none; }
/* The window's width, and one row. Which way the cascade resolves: these are
   (0,4,1) and (0,5,1), against the split's `article.record.view-both .panes`
   width and the editing `grid-template-rows`, both (0,3,1), and the two-column
   query's `grid-row: 1 / -1` at (0,4,1) — so full page wins in all three views
   without relying on order. One row because the facts are gone: the editing template's
   `fit-content(30%)` first row would otherwise be where the writing column lands
   when stacked, and the box would be 30% of the window. */
article.record.editing.whole-page .panes { width: auto; grid-template-rows: minmax(0, 1fr); }
article.record.editing.whole-page .panes > .main { grid-row: 1; grid-column: 1; }
/* No floor here. `.bodysplit`'s 16rem is for a row whose height is its content;
   this row is the window's, so the floor can only ever push the box past it —
   which it did on a phone with the keyboard up, 390x420, where the window has
   about 220px for the box and the floor took 256 and pushed the status strip
   off the bottom. (0,4,1) over (0,3,1). */
article.record.editing.whole-page .bodysplit { min-height: 0; }
/* The toggle, at the right-hand end of the formatting row: the bar is packed
   left, so `margin-left: auto` on its last child is the edge of the box it sizes.
   Centred and sized the way `.marks .hist` is, so it comes out the height of the
   undo button, which is what sets the height of the toolbar's row.

   `flex-start` and not `stretch`, and that is measured. The row is
   `baseline`-aligned and a drawing has no baseline to sit on, so it needs an
   alignment of its own; `stretch` matched `#marks` exactly on one row and, on a
   phone where `#marks` wraps to three, drew a bordered box three rows tall. */
.markbar .grow {
  order: 1; margin-left: auto; align-self: flex-start; flex: none;
  display: inline-flex; align-items: center; justify-content: center; line-height: 0;
}
.markbar .grow svg { display: block; width: 13px; height: 13px; }
"""


# The record page on a phone: its fields folded — `.factsfold` in `_DETAIL`, shut
# by the script beside it — and its controls the size of a thumb. Joined to
# `env.PHONE` rather than spelling the query, because this sheet is inlined and
# not rendered, and a second spelling of "a phone" is two answers to it.
_RECORD_ON_A_PHONE = (
    """
/* Off a phone the box ships open and stays open, and its handle is not drawn: a
   summary there would be a control saying "17 fields" over seventeen fields that
   are already on the screen. `display: none` on a summary does not close its
   details or hide what is in it — only the handle goes — so a laptop sees the
   column it always saw. */
.factsfold > summary { display: none; }
/* The warnings the handle carries, in the colour the overrun row is drawn in. */
.factswarn { color: var(--sev-warn); font-weight: 600; margin-left: .4rem; }
/* Written out, because `[hidden]` is a UA rule and loses to the author `display`
   any later rule might give a span — the trap `.focusbar[hidden]` documents. */
.factsneed[hidden] { display: none; }
@media """
    + PHONE
    + """ {
  /* `list-item`, so the browser's own disclosure triangle is the mark that says
     the row opens — the shape the filter bar's handle takes, and for its
     reasons. Padded to a thumb's height: it is the one way to the fields. */
  .factsfold > summary {
    display: list-item; list-style-position: inside; cursor: pointer;
    padding: .7rem .1rem; border-bottom: 1px solid var(--line);
    font-size: 14px; line-height: 1.45;
  }
  .factsfold[open] > summary { margin-bottom: .75rem; }
  .factsfold > summary .factscount {
    float: right; margin-left: .5rem; color: var(--muted); font-size: 12px;
  }
  /* Stacked and editing, the fields hold a 6rem floor so two of them stay in
     sight above the document box (see `.panes`). Shut, there is one row to keep
     in sight and it is 44px: the floor would be 52px of nothing between the
     handle and the editor, on the screen with least room for either. (0,6,1)
     with the `:has`, over the floor's (0,4,1) — it wins on weight, not order. */
  article.record.editing .panes > .facts:has(> .factsfold:not([open])) { min-height: 0; }
  /* And its own height, not 30% of the box: the share is a cap meant for a list
     of fields, and on a short box it cut the one-line handle in half — 36px of
     a 44px row on a phone on its side, 22px with the keyboard up. A handle cut
     in half is a sentence about the fields nobody can read.

     `:not(.whole-page)`, because full page is the one layout with no fields in
     it, and this rule was outranking its grid: (0,7,1) here against
     `.whole-page .panes`'s (0,4,1), so the box over the whole window was laid
     out `auto 1fr` and the editor stopped at its own 256px floor with half the
     phone empty under it — on the layout a phone now writes in by default. */
  article.record.editing:not(.whole-page) .panes:has(> .facts > .factsfold:not([open])) {
    grid-template-rows: auto 1fr;
  }
  /* **The row of controls above the record, at a thumb's size.** The three
     view segments and Slide were 33x25 with Delete six pixels to their right:
     a row a finger meant for Write could land on as Delete. 2.5rem tall, as wide
     as tall, and Delete a clear gap away from the rest — the confirmation it
     opens is the second guard, and this is the first. Save, Reset and Create
     beside them are the same height so the row is one line of one size.

     `.views .seg` is (0,2,0) and `.editbar .slide-view` (0,2,0) in the sheet
     above; these are (0,3,1)-(0,3,2) with the `article.record` prefix, so they
     win on weight and not on being inlined later. */
  article.record .views .seg, article.record .editbar .slide-view {
    min-width: 2.75rem; min-height: 2.5rem; box-sizing: border-box;
    display: inline-flex; align-items: center; justify-content: center;
  }
  article.record .editbar button.delete { min-height: 2.5rem; margin-left: 1.25rem; }
  article.record .commitbar button { min-height: 2.5rem; }
  /* The way back is a line of text on its own, and on a phone a line of 13px
     text is a 15px target. Padded rather than enlarged: the box grows and the
     words stay the size of the breadcrumb they are. */
  .back a.origin, article.record .editbar a.origin {
    display: inline-block; padding: .4rem 0;
  }
  /* No comments column opens on a phone, so no switch for one (jcanton,
     2026-12-10). */
  .cm-togglerow { display: none; }
  /* The commit bar's reserved box is a whole second row on a phone: it wraps
     under the controls and holds a band of blank page there for a session
     that, on a phone, opens full page and draws its own bar. (0,4,1) with the
     `.toolrow`, over the reservation's (0,3,1): this block is inlined BEFORE
     that rule, so it has to win on weight. */
  article.record .toolrow > .editbar + .commitbar[hidden] { display: none; }
  /* What a phone does not offer, by jcanton's call on 2026-10-08: the slide
     editor is three panes that want a desk, and side by side is two slivers
     (`WRITE_PHONE` turns it into Write if it is asked for anyway). */
  article.record .editbar .slide-view, article.record #view-both { display: none; }
}
"""
)

_DETAIL_STYLE = (
    """
/* No `#commitbar` here. The bar sticks to the top on this page because the SHELL
   says every commit bar does — one rule for every page that draws one — and an
   id override in this sheet was the wrong shape for it twice over: it beat the
   shell only on the pages that load this sheet, and the create form and the
   cycle page, bars still last in their markup, ended up stuck to neither edge.
   See `.commitbar` in the shell. */

.tocgroup { font-size: 12px; text-transform: uppercase; letter-spacing: .05em;
            color: var(--muted); font-weight: 600; margin: 1.4rem 0 .3rem; }
.tocgroup .tally { font-weight: 400; letter-spacing: 0; }
.toc ul { margin: 0; }
/* The kind chip leads each row, so the titles have to start at one x — a chip
   is as wide as the word inside it and "Project", "Pitch" and "Task" are three
   widths, which ragged the whole column. A fixed inline-block wide enough for
   the longest of the three, with the gap inside it rather than as a margin, so
   a row that wraps wraps its title and not its marker.

   One rule and no loop over the ladder, which is what this was and which never
   drew anything. `_DETAIL_STYLE` is a plain string handed to `_page` as `style`
   and inlined by the shell through an ordinary expression — Jinja does not
   re-render what a variable HOLDS, so a for-tag written in this sheet reached
   the browser as literal text inside a `<style>` block, and the rule under it
   named the loop variable in its selector: not a selector at all, never matched,
   and the ragged column of titles this was written to fix has been ragged ever
   since. The status and kind loops in the shell work because they are in the
   shell's own TEMPLATE, which is rendered rather than inserted.
   A loop was never needed. Every chip in one of these rows is a kind chip — the
   template puts exactly one there — so the rung is not what the rule is about,
   and naming it was what made the rule need a ladder to write itself from. */
.toc li .chip {
  display: inline-block; min-width: 5.4rem; text-align: center;
  margin-right: .5rem; vertical-align: baseline;
}
/* The header's box, and it is the page's own width — jcanton, 2026-08-24: "all
   above the red lines should be full width, same as in the side-by-side view,
   and only the body and fields below it keep the current horizontal sizing".
   The line he drew sits under the meta line, so everything above it — the back
   link, the switcher, the commit bar, the kind chip, the title and the meta —
   is a direct child of this box, and this box now starts at the body's own left
   padding, level with the nav, and ends where the nav ends.

   That header MOVED because the measure used to be declared right here: it was
   `width: var(--measure); margin: 0 auto`, so the header was inside a centred
   column, and `article.record.view-both` — a body wider — slid the whole header
   left and stretched it every time the split was opened. The measure is on
   `.panes` below now, which is the half he asked to leave alone.

   Two declarations stay, and both are load-bearing where they are:
   - `position: relative` is the page's own flow, which is what
     `test_the_writing_views_are_usable_at_a_window_that_is_not_wide` reads to
     say the full-page surface has not come back. Nothing is positioned against
     it: the seat bands and the gutter resolve against `.bodywrap` and the
     split's line against `#splitter`, each of which carries its own
     `position: relative`, and `.suggest` is parked on the body in page
     coordinates on purpose (see its comment).
   - `--writing` is read by the plain box, by Ace's box and by the split's
     rendered pane. All three are inside this element, so it reaches them by
     inheritance wherever the width lives.
   `max-width: 100%` went with the width rather than staying behind: a block box
   at automatic width already fills its container and cannot exceed it, and an
   inert declaration is the next reader's wasted hour — the same trap the
   `min-width: 0` note above is written about. */
/* The reading measure, declared rather than left to a `var()` fallback.
   Every `var(--measure, 64rem)` in this file was the default written again, and
   the width grip could not read the effective value at all — an unset custom
   property answers the empty string, so a drag that began before anything had
   set it had no number to work from. Declared here it is one default, and
   `getComputedStyle(root)` always returns it. */
:root { --measure: 64rem; }

article.record {
  margin: 0 0 3rem; position: relative;
  /* No `--writing`. It was `60vh` — one token so that the box, Ace's box and the
     split's rendered pane could not drift to three spellings of the same number
     — and jcanton dropped the height itself on 2026-09-16: the column the box
     sits in is the window's now, so the box is what is left of it and there is no
     number for anything to disagree about. A fraction of the viewport was never
     going to be right anyway; it is the same mistake `#cy { height: 78vh }` made,
     and `--room` is the same answer. */
}
/* The measure, and the container the columns below are decided by. Both moved
   here from `article.record` on 2026-08-24 with the header, and they had to
   move together: the query below asks about "the width the reader set with the
   grip", and on a full-width article that question would have been answered by
   the WINDOW — the facts would then take their 20rem column beside a document
   dragged down to 10rem, instead of stacking as they do at that measure today.

   **Pinned left, which is the trade the comment above this one predicted being
   taken.** The measure itself is untouched — `--measure` in the reading and
   writing views, one measure plus one body in the split, exactly as it has
   been — and only where the box starts has changed. It was centred for a day on
   jcanton's own call ("no, body centered / 'indented' should be good"), asked
   before either of us had looked at the result; he looked, 2026-08-25: "you
   were right that left aligning the edit header and centering the body and
   fields looks awkward. let's left align everything in the editor."

   The cost the old note wrote down was "a document indented from its own
   title", and that is the half of it that turned out to be backwards: the
   header moved to the page's left padding on 2026-08-24, so left here is where
   the title already is and the indent is what a centred box was paying. What it
   buys is the other half of the complaint that started all of this — a centred
   box whose width changes between views has a left edge that changes with it,
   so opening the split used to slide the document's first character half a body
   width left. At `margin-inline: 0` the first glyph of the document sits under
   the first glyph of the title in all three views, and nothing on this page
   moves sideways when the split opens.

   `0` and not the declaration simply deleted: `margin-inline` is not a property
   `.panes` would otherwise inherit anything for, but `article.record.view-both
   .panes` sets a width and not a margin, and a reader who finds one rule saying
   where this box starts learns more than one who finds none and has to work out
   that `auto` was ever the alternative.

   The facts beside the document rather than stacked on top of it: the reader
   comes for the shaping doc and glances at the facts, and a screen-and-a-half of
   metadata before the first sentence is the wrong way round. A container query
   and not a media query, because the width that decides this is the column's,
   which the reader sets with the grip — not the window's. */
/* **The record page is the height of the window, and nothing in it scrolls the
   page.** jcanton, 2026-09-16: "the text box should be as high as the page
   (minus now-extended header and footer) and resize with it if the page is
   resized. same goes for the preview and side-by-side views."

   The shell already measures the room and gives it to `.pagefill` (see
   `_page(fills=True)`); on every other page that box is the scrollport. Here it
   is a column instead, and the scrolling moves one level in — to the document
   and the facts, each on its own. So a resize changes `--room`, `--room` changes
   the box, and the box changes the two columns, with no second measurement and
   no JavaScript in the chain at all: the only thing that knows a pixel is
   `measureRoom`, which already ran.

   `:has(> article.record)` and not a class on the box, because the box is the
   shell's and the shell does not know what a record is. It matches the served
   record page, the create form, and the static export — where one `.pagefill`
   holds the index and every article, exactly one of which is displayed.

   The index is the other thing in that box and it needs the scrollport this
   takes away, so it is given one of its own. Without the rule the export's list
   of every record is a column clipped at the foot of the window with no way to
   reach the rest of it.

   `min-height: 0` twice down the chain, for the flex equivalent of the reason
   the grid items below carry it: a flex item's automatic minimum is its content,
   so a document taller than the window refuses to shrink and hands the overflow
   back to the page.

   `overflow: hidden` on the frame, and it is load-bearing rather than tidy.
   Written as `auto` — the safer-looking word, and the one every other
   `.pagefill` carries — the article measured 1492px inside a 709px box: a flex
   container that is a scroll container lets its items overflow it instead of
   compressing them, `flex: 1 1 0%` and `min-height: 0` notwithstanding. Measured
   in Chrome both ways on the same page. `hidden` is what makes the article the
   height of the box, which is the whole point of the frame; what scrolls is
   named below, one level in, and the frame clips nothing that is not already
   reachable there.

   **`height`, and not only the shell's `max-height`.** A ceiling is all every
   other page's box needs, because there the box is a scrollport and a short page
   is meant to end where its content ends. Here the box is a column whose last
   child grows, and a column with a ceiling and no height is as tall as what is
   in it: `main` is a block, so nothing above stretches this box to the room the
   shell measured. With seventeen fields beside the document the facts were
   taller than the window and hit the ceiling, so the writing box reached the
   footer and nobody saw the difference. A task has eleven, a note five — and
   jcanton, 2026-10-09, with a screenshot of the create form for a task at
   1360px: "the editor text box in /new doesn't go all the way to the bottom of
   the page". The box stopped where the facts did, 150px above the footer, and
   a stored note's edit view stopped 750px above it.

   While EDITING, and not while reading. Reading has no box to fill — what grows
   there is a rendered document, which ends where it ends — and a short note's
   Promote panel, which follows the form, went from under its last paragraph to
   the foot of the window 700px below it. `.editing` is the class the view
   machine sets for both session views and the create form wears from birth. */
.pagefill:has(> article.record) { display: flex; flex-direction: column; overflow: hidden; }
.pagefill:has(> article.record.editing) { height: var(--room); }
.pagefill > .toc { flex: 1; min-height: 0; overflow: auto; }
article.record { display: flex; flex-direction: column; flex: 1; min-height: 0; }
/* And no 3rem under it. That margin is `article.record`'s own — quiet between
   the last line of a document and the footer, from when this page scrolled — and
   inside a box measured to the window it is 48px the article is not allowed to
   grow into: the column ended 48px above the frame it fills, in all three views,
   with the footer's rule below the gap. jcanton, 2026-09-16, with a screenshot:
   "the three views have a lot of white space before the footer, why is that, can
   you remove it?" Scoped to the filling box, because the same article is drawn
   inside the deck's pages, where the margin still separates something. */
.pagefill > article.record,
article.record:has(> [data-fills]) { margin-bottom: 0; }
/* And the form, which is in the middle of that column whenever the reader may
   write: `#edit` opens above the heading so the title box is one of the form's
   own controls, and it closes after the panes — so the growing box is its child
   and not the article's, and a column that stops at the form hands `.panes` no
   height at all. It measured 1321px inside a 661px article with every other rule
   already right, which is what a chain with one link missing looks like from the
   outside: nothing is wrong anywhere, and the answer is twice what it should be.
   `> form` and not `#edit`, because the create page's form is the same shape and
   the selector should not have to know which page it is on. */
article.record > form { display: flex; flex-direction: column; flex: 1; min-height: 0; }
.panes {
  width: var(--measure); max-width: 100%; margin-inline: 0;
  /* The growing part of that column, and the only one: everything above it —
     the back link, the switcher's row, the kind, the title, the meta line — is
     header, and a header that scrolls away is the thing this whole change is
     about.

     `min-height: 0` HERE and not in the `@container` block below, for the reason
     that block's own first comment gives about a different pair of properties: a
     container cannot answer its own query, so `.panes { min-height: 0 }` written
     in there matches nothing at all. Written in there it looked right and did
     nothing — the flex item kept its automatic minimum, which is its content, so
     this box came out 1321px tall inside a 661px article and `.pagefill` clipped
     660px of the document with no way to reach it. Measured in Chrome; the
     stylesheet said what was intended and the browser said what happened. */
  flex: 1; min-height: 0;
  /* **The stacked layout's scrollport.** Side by side the two columns below each
     scroll and nothing reaches this. Stacked — a narrow window, or a measure
     dragged in — they are two rows in one column with no scrollport of their own,
     because two of them one above the other means reaching the second by
     scrolling the first to its end; so the pair is taller than the frame and this
     is what makes the rest of it reachable. At `visible` that was 2219px of
     record clipped at the foot of a 500px window.
     Here rather than in a query, because this is the one box a query cannot
     reach: it is the container the query asks about, and a rule for it written
     inside the block matches nothing at all — the same trap `min-height` fell
     into two comments up. Which is also why the frame above cannot be made
     conditional on the stacking: nothing outside `.panes` knows how wide
     `.panes` is. It does not have to. This scrolls in both layouts and is idle
     in one of them. */
  overflow: auto;
  container-type: inline-size;
  /* **Every join between two columns is one seam**: a 1px rule with this much
     room on either side of it, whether it is the facts' edge, the comments
     panel's or the splitter between the editor and the preview. jcanton,
     2026-12-09: "the exact same style separator between the four columns". It
     was 2.5rem then a rule then 1.5rem beside the facts, and .75rem a side at the
     splitter. A token because the splitter's track, the preview's narrow-window
     rule and the comments column all have to agree with the gap here.
     `--side` is the facts' track, for the comments column to be as wide.
     `--pairs` is the facts as the hover card lays them out, two pairs across,
     for wherever they are a band over the document rather than a column
     beside it: there are two such layouts, one per query, and one track list,
     which a third query widens to three pairs where the band has the room. */
  --seam: 1.25rem; --side: 20rem;
  --pairs: repeat(2, auto minmax(0, 1fr));
  display: grid; gap: 0 var(--seam);
  /* Both of these used to be inside the query below and neither may stay there,
     because a container cannot answer its own query: `container-type` makes
     this element the container, `@container` reaches its DESCENDANTS, and a
     `.panes` rule inside the block would now match nothing at all — the facts
     would stack at every width, silently.

     So the second column is IMPLICIT. The query places the facts in column 2,
     which brings that track into existence, and `grid-auto-columns` is the
     20rem it is sized at — the same number the explicit track carried, and
     `1fr` still resolves against what is left after it and the gap. One column
     is the honest default when nothing places anything: it is the stacked
     layout, which is what a narrow measure gets anyway. */
  grid-template-columns: minmax(0, 1fr);
  /* 20rem and not less: these are the controls the record is edited through, and
     a reviewers box too narrow to show three logins is a sidebar that looks
     tidier than the page it replaced and is worse to use. */
  grid-auto-columns: var(--side);
  /* `stretch`, and it was `start` until 2026-09-16. Still inert while the panes
     are stacked, for the reason that line always gave — one item per row, so a
     row is its item's height and the two keywords draw the same box. Side by
     side it is what makes each column a box of the row's height rather than of
     its own content, which is what the two scrollports below are: at `start` the
     facts ended where the facts ended, the document ran on past the window, and
     neither could scroll because neither had a height to overflow. It also gives
     the facts' `border-left` the full height of the pair, which is the line a
     reader already reads as the join between the two columns. */
  align-items: stretch;
}
@container (min-width: 56rem) {
  .panes > .main { grid-column: 1; grid-row: 1; }
  .panes > .facts { grid-column: 2; grid-row: 1; border-left: 1px solid var(--line);
                    padding-left: var(--seam); }
  /* Half a sidebar is not two columns. Stacked, each fact is a caption over its
     value and reads down the edge of the page. */
  .panes > .facts dl { grid-template-columns: minmax(0, 1fr); gap: 0; }
  .panes > .facts dt { padding-top: .7rem; }
  .panes > .facts dt:first-child { padding-top: 0; }
  /* **Each column its own scrollport, and the page none at all** — jcanton,
     2026-09-16: "content scrolling in this page should be limited to the
     contents of the text box and to the typed fields form to its right".

     Inside the two-column query and nowhere else, which is the whole reason
     these four lines are here rather than beside the block below. Stacked, the
     facts sit UNDER the document in one column, and two independent scrollports
     one above the other is a page where reaching the second means scrolling the
     first to its end first — on the narrow window where that is most expensive.
     Stacked, `.panes` keeps no height of its own and `.pagefill` scrolls it as
     one, which is what every other page does.

     `min-height: 0` beside each overflow, because these are grid items and a
     grid item's automatic minimum is its content: without it the track refuses
     to shrink below the document's full height, the box never becomes a
     scrollport, and the overflow is handed back to the page. */
  article.record .panes > .main,
  article.record .panes > .facts { overflow: auto; min-height: 0; }
  /* Both columns span both of the editing rows below, so side by side each is
     the full height of the pair, as it was when there was one implicit row.
     Spanning a `1fr` row keeps these items out of the auto row's sizing, so
     that row comes out 0 and the flexible one takes all of it. */
  article.record.editing .panes > .main,
  article.record.editing .panes > .facts { grid-row: 1 / -1; }
}
/* **Stacked and editing, the fields get a share of the height and the writing
   gets the rest.** jcanton, 2026-09-25: "if the edit view page gets narrow, the
   fields go on top of the text body editor, but with the previous instructions
   of making the editor fill height, this can become too short". It was worse
   than short. Stacked, the facts were a row as tall as all of their fields, 765px
   at a 900px window, and the editor was pushed below the window onto its 16rem
   floor. You reached it by scrolling `.panes` past every field.

   30% and not the 40% first proposed, on his word. `fit-content`, so a record
   with few fields takes only what it needs and hands the rest to the editor. Its
   own scrollport is what makes the other fields reachable. The `1fr` is
   everything else, and its floor is `.main`'s own minimum: the bars plus
   `.bodysplit`'s 16rem, written once, in the rule that already holds it. Below
   that floor `.panes` scrolls as it always did.

   `1fr` and not `minmax(min-content, 1fr)`, which was the first version. Side by
   side both items span this row, and a `min-content` floor takes the min-content
   of EVERY item crossing it. The facts are 1116px of content, so both columns
   came out 1116px tall and neither scrolled. `1fr` floors at `auto`, and that is
   each item's own `min-height`: 0 side by side, and min-content on `.main` only
   when stacked (the query below).

   On `.panes` and outside any query, because a container cannot answer its own
   query (see `.panes` above). Side by side both items span both rows, in the
   block just above, so the template is inert there. */
article.record.editing .panes { grid-template-rows: fit-content(30%) 1fr; }
/* Inside the stacked query because side by side the facts are already their own
   scrollport, in the two-column block above. The 6rem is a floor on the share:
   on a window short enough that 30% is a sliver, two fields are still in sight,
   and past that `.panes` scrolls rather than the list shrinking to nothing. */
@container (width < 56rem) {
  article.record.editing .panes > .facts { overflow: auto; min-height: 6rem; }
  article.record.editing .panes > .main { min-height: min-content; }
}
/* **Stacked, the facts are a band two pairs across**, as the hover card draws
   them. jcanton, 2026-12-11: one pair a line down the whole width of the page
   was a list that had to be scrolled inside its 30% of the height, with half
   the width empty beside it. From 40rem, where the window's own one-column
   rule for a phone stops. The comments panel's narrow layout asks the same of
   a wider band, in its own query (`comments.py`). */
@container (40rem <= width < 56rem) {
  .panes > .facts dl { grid-template-columns: var(--pairs); }
}
/* Three across once a pair can have 20rem, the facts column's own width. Set on
   `.facts` because a query reaches only the container's descendants; inert
   wherever the facts are a column, which reads no `--pairs`. */
@container (min-width: 60rem) {
  .panes > .facts { --pairs: repeat(3, auto minmax(0, 1fr)); }
}
/* A handle, not a border. It was a full-height 2px rule in --line, which is
   exactly how a page draws the edge of a pane; this is a short grip that says
   what it is when you reach for it. */
#grip {
  position: fixed; top: 0; bottom: 0; width: 10px; cursor: col-resize; z-index: 30;
}
#grip::before {
  content: ""; position: absolute; left: 3px; right: 3px; top: 50%; height: 48px;
  transform: translateY(-50%); border-radius: 2px; background: var(--line-strong);
  opacity: .35; transition: opacity .15s, background .15s;
}
#grip:hover::before, #grip.dragging::before { opacity: 1; background: var(--accent); }
article.record h1 { font-size: 1.5rem; margin: .2rem 0; }
.meta { color: var(--muted); margin-top: 0; display: flex; flex-wrap: wrap;
        gap: .4rem; align-items: baseline; }
.meta code { font-family: var(--font-mono); font-size: 12px; }
/* The kind (the chip, or on the create form the picker that decides it)
   leads the meta line. It was a line of its own above the title until
   2026-12-10. A flex box centred on the line, and not text on the baseline
   the rest of it shares: the chip and its picker are one height but put
   their text at different heights inside it, and on a baseline, beside the
   14px strut of the line they sat in, the meta line was 23.5px under the chip
   and 23.1 under the picker. As flex items neither has a strut to sit on. */
.kindslot { color: var(--muted); align-self: center; display: flex; align-items: center; }
.kindslot > .becomeswrap:not([hidden]) { display: flex; }
.back { margin: 0 0 .5rem; font-size: 12px; }
/* The way back leads the row of controls for anybody who has one, at the size
   it had on its own line, and a clear gap before the first control so the two
   do not read as one group. */
article.record .editbar a.origin { font-size: 12px; margin-right: .6rem; }
/* Comments at the row's far end, wherever the commit bar beside it ends. */
.toolrow > .cm-togglerow { margin: 0 0 0 auto; }
/* The empty band between the switcher's row and the commit bar — jcanton,
   2026-08-24: "there is also an empty vertical space between the editor
   switching views buttons and the ... save/cancel bar, please remove that".
   Measured in Chrome at 1400x900: 24px, which is `.commitbar`'s own
   `margin: 1.5rem 0 0` — the shell's, sized for a bar that opens a form on the
   pages whose bar stands alone — collapsing over `.editbar`'s 1rem; it was
   40px on the full-page surface, whose flex column kept the two margins from
   collapsing at all. On this page the two rows are one header, so the bar
   keeps only the .4rem the switcher keeps above itself. Both (0,1,2) against
   the shell's (0,1,0), and scoped to the article on purpose: the cycle page
   loads this sheet with a commit bar that is not inside an `article.record`,
   and it keeps the shell's spacing. */
article.record .editbar { margin-block: 0; }
/* The top half of that margin went on 2026-09-17, and it is the last of the same
   sentence. `.toolrow` is `align-items: center`, which centres MARGIN boxes: the
   editbar's `.4rem` top margin made its 33.4px box the tallest thing on the line
   and then sat its buttons 6px below the centre the commit bar beside them was
   centred on. So the bar was level with nothing, and the row was 33px of which 6
   were a band above the controls. jcanton, having had the bar's own box removed:
   "bar is better but not in line with the text of the [Delete] button [...]
   please make all in line". Both are `margin-block` now, the row is the height of
   the controls in it, and the two children sit on one line. */
/* And since 2026-09-16 there is no band left to remove, because there is no
   second row: `.toolrow` holds the switcher, Delete and the commit bar on one
   line. jcanton, asked for the same vertical space a third time and from the
   other end — "move that bar above, in-line with the slide/edit/side-by-side/etc
   buttons, right of [delete], so we gain more vertical space".

   `align-items: center` and not `baseline`: the row is buttons and a segmented
   control, not prose, and the bar's own `baseline` — which is right inside it,
   where a sentence sits beside two buttons — would hang it off the switcher's
   text baseline and leave its box a few pixels low. */
.toolrow { display: flex; flex-wrap: wrap; align-items: center;
           gap: .4rem .75rem; margin-bottom: .4rem; }
/* Flattened into the row, and since 2026-09-17 the box goes with it. The
   padding and the border were what made this bar taller than every other
   control on the line — jcanton: "the [...] bar in the editor is higher than
   the view and delete buttons to its right [...] should we then just remove the
   outline? just keep the text and the two buttons". The two it holds are the
   same `button` as Delete beside it, so with nothing around them the row is one
   height.

   **Where the amber went.** This box used to stay precisely because
   `.commitbar.dirty` turns its border `--warn`, and that border was called the
   one signal saying "closing this tab loses something". It was never the only
   one: `#unsaved` goes `--warn` at `font-weight: 600` in the same state, and it
   is the sentence that says what is unsaved rather than a line around it. The
   rule above still applies on the cycle page, whose bar stands alone outside
   `article.record`. */
article.record .toolrow .commitbar {
  position: static; margin: 0; padding: 0;
  border: 0; border-radius: 0; background: none;
}
/* The way to this record's slide, between the view switcher and Delete and
   spaced away from both — jcanton, 2026-08-25: "little space [slide] little
   space [delete]". The gap is what says these are three separate things rather
   than one control with five parts, which is the distinction the switcher's own
   `border: 0` comment is about from the other side.

   It wears the app's rectangle rather than the switcher's segment look, and
   deliberately: `.views .seg` drops the border precisely BECAUSE the group draws
   one rectangle around three segments, and a lone control outside that group
   with no border of its own would be a word floating between two things that do
   have one. `.seg` was on this element for one commit and was the wrong
   borrowing.

   An anchor styled as a control, so it keeps the one behaviour a button cannot
   have: middle-click, Cmd-click and "open in new tab" all work, which is what
   somebody comparing a record against its slide will reach for. */
/* An icon, like the three beside it, and a rectangle of its own so it is not
   mistaken for a fourth state of the switcher. The margin is the gap jcanton
   asked for in as many words — "little space [slide] little space [delete]" —
   and it is what says these are three separate things and not one control with
   five parts.

   `.seg` is on it so the SVG below is sized by the same rule the three segments
   use; everything the group's box supplies — the shared border, the zeroed
   corners — is re-declared here, because `.views .seg` cannot reach an element
   outside `.views`. An earlier version borrowed the class and nothing else, and
   drew a word floating between two bordered things. */
.editbar .slide-view {
  display: inline-flex; align-items: center; vertical-align: middle;
  /* The gap is on the RIGHT only, because the control sits left of the trio
     now and Delete has its own margin on the other side. `0 .75rem 0 0` and not
     a symmetric margin: a left margin here would indent the whole row from the
     page's edge, where the switcher used to start and where the title below it
     still does. */
  margin: 0 .75rem 0 0; padding: .3rem .55rem;
  border: 1px solid var(--line-strong); border-radius: 3px;
  background: var(--surface); color: var(--muted);
  line-height: 0; text-decoration: none;
}
.editbar .slide-view:hover { color: var(--accent); }
/* On the slide page this IS the view you are in, and it says so the way the
   three segments say it. Same declaration as `.views .seg[aria-pressed="true"]`
   and deliberately not a second colour: one pressed look for one row of
   controls. */
.editbar .slide-view[aria-pressed="true"] {
  background: var(--accent); color: var(--on-accent); border-color: var(--accent);
}
/* An SVG that nothing sizes lays out at 0x0, and this application has shipped
   two empty boxes where a check and a cross should have been. The three
   segments are sized by `.views .seg svg`, which does not reach here. */
.editbar .slide-view svg {
  display: block; width: 15px; height: 15px; fill: none;
  stroke: currentColor; stroke-width: 1.6;
  stroke-linecap: round; stroke-linejoin: round;
}
/* Drawings, wearing the same box Slide does — a bordered pill around one
   glyph and no words, `color: var(--muted)` until it is pressed or hovered,
   the same pattern `.slide-view` sets two rules up. Not that class itself:
   this is a `<button>`, not the `<a>` a segment is, and "slide-view" would be
   a lie about which control this is. */
.editbar #drawing {
  display: inline-flex; align-items: center; justify-content: center;
  margin: 0 .75rem 0 0; padding: .3rem .5rem;
  border: 1px solid var(--line-strong); border-radius: 3px;
  background: var(--surface); color: var(--muted); line-height: 0;
}
.editbar #drawing:hover, .editbar #drawing[aria-expanded="true"] {
  color: var(--accent); border-color: var(--accent);
}
/* The drawings button, which is a `.mark` among `.mark`s now and takes the
   whole of their box, border and hover from the rules above — jcanton,
   2026-08-26: "the button should also have the same style as the other buttons
   above the editor, not the current style of the view switching buttons". So
   the only thing left to say here is the size of the glyph inside it, which is
   the same thing `.marks .hist svg` has to say two rules up and for the same
   reason: an SVG nothing sizes lays out at 0x0.

   13px, matching `.hist` exactly rather than the 14px it wore in `.editbar`.
   The old number was a shade under the 15px of the segments it sat between;
   its neighbours are the history marks now, and matching them is what keeps
   one bar reading as one bar. The glyph is FILLED — Excalidraw's own
   `fill="currentColor"`, carried over from the bundle rather than reworked
   into a stroke — which is why it can take the same box as a stroked icon
   without looking heavier than one. */
/* The template button's page is the same box for the same reason, and so the
   same rule rather than a second copy of it that could disagree by a pixel. */
.marks .draw svg, .marks .tpl svg { display: block; width: 13px; height: 13px; }
.marks .draw, .marks .tpl { display: inline-flex; align-items: center;
                            justify-content: center; line-height: 0; }
/* The menu `attachDrawing` opens under the button, parked on the body the way
   every list here is. Not `.suggest`: that class lives in `_SUGGEST_STYLE`,
   which `render_slide_editor` — the other page this button draws on — never
   loads, and the button is wired on both. Self-contained here, in the one
   sheet both pages DO load, rather than a second stylesheet added to one of
   them for four rules.

   `.tplmenu` is the template button's and `.tablemenu` the Table button's, built
   by the same `menuUnder`, which gives every menu it builds `.barmenu` as well:
   that is the class drawn here, so a fourth menu needs no new selector. Each
   keeps a name of its own because "the drawings menu" is a thing a test or a
   reader finds by asking for that class. */
.barmenu {
  position: absolute; z-index: 20; min-width: 10rem; max-height: 16rem;
  overflow-y: auto; display: flex; flex-direction: column; padding: .25rem 0;
  background: var(--surface); border: 1px solid var(--line-strong);
  border-radius: 3px; box-shadow: 0 4px 14px rgba(0,0,0,.12); font-size: 13px;
}
.barmenu button {
  display: block; width: 100%; text-align: left; font: inherit; color: inherit;
  background: none; border: none; padding: .35rem .75rem; cursor: pointer;
}
.barmenu button:hover, .barmenu button:focus-visible {
  background: var(--accent); color: var(--on-accent); outline: none;
}
/* `[hidden]` written out explicitly, exactly as `.drawhead .drawask[hidden]`
   below has to be — and missed here, which jcanton reported on 2026-08-26 as
   "the dropdown menu doesn't completely disappear sometimes".

   The UA stylesheet's `[hidden] { display: none }` loses to ANY author rule
   that sets `display`, on cascade origin alone and regardless of specificity.
   `.drawmenu` sets `display: flex`, so `close()` setting `menu.hidden = true`
   changed nothing about whether the box was laid out. What made it look like it
   mostly worked is the `replaceChildren()` on the same line: an emptied menu
   collapses to its own padding and border and no more. Measured in Chrome at
   1200px — open 162x71, closed 162x10 — which is the thin bordered bar under
   the button in jcanton's screenshot, not a rendering artefact. */
.barmenu[hidden] { display: none; }
/* The popup `openDrawing` mounts Excalidraw into. `position: fixed; inset: 0`
   over the whole page rather than parked beside the button the way
   `.drawmenu` is: a menu is a few words under where you pressed, and an
   editor somebody is going to spend minutes drawing in is not something to
   leave half-covered by whatever the page happened to be scrolled to. */
.drawpopup {
  position: fixed; inset: 0; z-index: 40;
  display: flex; align-items: center; justify-content: center;
  background: rgba(0, 0, 0, .45);
}
.drawbox {
  display: flex; flex-direction: column;
  width: min(96vw, 1100px); height: min(92vh, 800px);
  background: var(--surface); border: 1px solid var(--line-strong);
  border-radius: 4px; box-shadow: 0 12px 40px rgba(0, 0, 0, .3);
  overflow: hidden;
}
/* The full-page size, which is the whole of what the toggle does — jcanton,
   2026-08-26: "maybe full page size instead of full screen, so we don't have the
   browser going to a different space on mac". `.drawpopup` is already
   `position: fixed; inset: 0`, so this only has to stop capping the box inside
   it.

   `100%` of that overlay and not `100vw`/`100vh`: `100vw` counts the classic
   scrollbar's gutter, so on a page with one the box would be a few pixels wider
   than the window and put a scrollbar on the overlay itself. The overlay's own
   box is exactly the viewport and already measured, which is the number wanted.

   `box-sizing: border-box` with it, and that is measured rather than tidy. This
   stylesheet has NO global border-box reset — it is set per element, on `th, td`
   and four others — so `.drawbox` is content-box and `height: 100%` came out as
   913px of content plus its 1px borders: a 915px box in a 913px overlay, two
   pixels of overflow. The width hid it, because a flex item in a row container
   still has `flex-shrink: 1` and the line simply took the two pixels back; the
   cross axis has nothing that does that, so only the height was wrong. Measured
   at 1400x1000: box 1385x915 against an overlay of 1385x913.

   The radius goes with it. A rounded corner says "there is a page behind this";
   at full page there is not one to see. */
.drawbox.full {
  width: 100%; height: 100%; box-sizing: border-box; border-radius: 0;
}
.drawhead {
  display: flex; align-items: center; justify-content: flex-end; gap: .5rem;
  padding: .5rem .75rem; border-bottom: 1px solid var(--line);
  /* Never scrolls out of reach: the canvas below can grow taller than the
     window on its own terms, and Save has to stay pressable regardless. */
  flex: none;
}
/* `min-height: 0` and not the flex item's default `auto`: a flex child sized
   by its content refuses to shrink below that content's height, and
   Excalidraw's own canvas reports a real intrinsic size — the same reason
   `textarea.body-field` needs the same rule in the split view, above. Without
   it the stage pushes `.drawbox` taller than the `min(92vh, 800px)` it was
   given rather than filling it. */
.drawstage { flex: 1; min-height: 0; position: relative; }
/* The unsaved-strokes question, in place of Save and Close rather than
   beside them (`openDrawing`'s `asking` hides the two buttons while this is
   shown). `flex` to sit in the same row `.drawhead` already lays out left of
   nothing — the sentence, then the two answers, right-aligned like the
   buttons it replaced. `[hidden]` written out explicitly, the same reason
   `.confirming[hidden]` below needs it: the two classes in `.drawhead
   .drawask` already outrank the UA stylesheet's bare `[hidden]` rule on
   specificity alone, so without an override of its own the row would stay
   laid out — visible — even while the `hidden` attribute is set on it. */
/* The size toggle, against the left edge of a bar that is otherwise packed
   right. `margin-right: auto` on the first child and not `justify-content:
   space-between` on the bar: the question row (`.drawask`) replaces Save and
   Close in this same flex line, and `space-between` would have spread THAT out
   too — the sentence at one edge and its two answers at the other.

   Sized like the toolbar's other icon-only buttons, and centred the way `.hist`
   is: a drawing has no baseline to sit on. */
.drawhead .grow {
  margin-right: auto; display: inline-flex; align-items: center;
  justify-content: center; line-height: 0;
}
.drawhead .grow svg { display: block; width: 15px; height: 15px; }
/* What the last Save came to, between the size toggle and Save — the toggle's
   `margin-right: auto` puts it against Save rather than against the left edge.
   `min-width: 0` so a long refusal wraps inside the bar instead of pushing Save
   and Close off it. No `display` here, so the UA's `[hidden]` still wins while
   the unsaved-strokes question has the bar. */
.drawhead .said { min-width: 0; font-size: 13px; color: var(--muted); }
.drawhead .drawask { display: flex; align-items: center; gap: .5rem; }
.drawhead .drawask[hidden] { display: none; }
.drawhead .drawask .asking { margin: 0; font-size: 13px; color: var(--danger); }
.drawhead .drawask button.discard { border-color: var(--danger); color: var(--danger); }
article.record .commitbar { margin-top: 0; }
/* The bar's BOX is on the page before the session that fills it — jcanton,
   2026-08-24: "page elements should not move or appear/disappear when
   switching views". `dirty()` still writes the `[hidden]` attribute; what
   changes here is what `[hidden]` means on THIS page: invisible, not gone.
   Measured in Chrome at 1400x900 before the rule: pressing Write unhid the
   bar and moved the heading and everything under it 44px down the page.
   Adjacent to `.editbar` on purpose — that row is only in the markup for
   somebody the server would let write, so a signed-out reader's page (bar in
   the markup, no editbar above it) keeps the shell's `display: none` and pays
   no blank band for a session it cannot open. Which way the cascade resolves:
   (0,3,1) over the shell's `.commitbar[hidden]` at (0,2,0), so the
   reservation wins on weight, and the cycle page's bar sits outside
   `article.record` and never matches.

   Still true and now cheap. The reservation used to hold a band of blank page
   the width of the article; inside `.toolrow` it holds a gap at the right-hand
   end of a row that was going to be there anyway, so the space it costs when
   there is nothing to save is space nothing else wanted. */
article.record .editbar + .commitbar[hidden] { display: flex; visibility: hidden; }
/* Save and Cancel are what give the live bar its height and they arrive with
   the session (`showEditing` unhides them) — a reserved bar laid out without
   them is 6px shorter than the bar that replaces it, which is the same jump
   at a smaller size. The whole bar is invisible here, so laying them out
   draws nothing. */
article.record .editbar + .commitbar[hidden] button { display: inline-block; }
/* `.editbar` is the shell's. It was written here, and the table — which wears the
   class on the row that used to hold its create action and now holds only the
   count — does not load this stylesheet. */

dl { display: grid; grid-template-columns: 11rem minmax(0, 1fr); gap: .45rem 1rem; margin: 1rem 0; }
dt { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .04em;
     padding-top: .35rem; }
dd { margin: 0; }
/* **11rem of a 390px page is a caption wider than the fact it captions.** The
   two-column grid leaves 158px for the value, and the cycle page's date boxes do
   not fit in it: measured at a 390px viewport they ran from 212 to 404, 14px
   past the edge of the page, and took the document's `scrollWidth` with them —
   a whole page scrolling sideways so that two `<input type="date">` could keep
   their intrinsic width.

   Both halves are the fix, and neither is enough alone. One column puts the
   caption above the value, which is what a phone has room for; `max-width: 100%`
   is what stops a date box exceeding the track it is now given, because a date
   input's intrinsic width is a UA number that a `minmax(0, 1fr)` cell does not
   bound on its own.

   This is the shape `.panes > .facts dl` already takes at a narrow container
   (`grid-template-columns: minmax(0, 1fr)`, `dt` padded to carry the gap) —
   asked here of the window, for the `dl`s that are not in `.panes`. `gap: 0`
   with `padding-top` on the `dt` and not a row gap, for the same reason it is
   written that way there: a gap applies between the caption and its own value as
   well as between one pair and the next, and the pair reads as one thing. */
@media (max-width: 40rem) {
  dl { grid-template-columns: minmax(0, 1fr); gap: 0; }
  dt { padding-top: .7rem; }
  dt:first-child { padding-top: 0; }
  dd input, dd select, dd textarea { max-width: 100%; box-sizing: border-box; }
}
dt.derived, dd.derived { font-style: italic; }
/* Still italic, because it is still computed and typing over it would change
   nothing. Coloured, because it is the one computed line that is a problem. */
.overrun { color: var(--sev-warn); font-weight: 600; }
/* The same sentence when the tasks still fit: said, but not shouted. A number
   that only appears when something is wrong is a number people learn to fear
   rather than to read. */
.quiet { color: var(--muted); }
/* The marks belong to the form, so they are not on the page when there is no
   form on it — in read mode a row saying REQUIRED beside a filled-in value is
   an instruction with nothing to do. */
article.record:not(.editing) .req { display: none; }
.problems { color: var(--warn); padding-left: 1.1rem; }
/* An edit kept in this browser that clashed: the pill's warning pair, because
   it is the same news the corner carries, here on the record it is about. */
.resolve { border-left: 3px solid var(--sev-warn); background: var(--sev-warn-soft);
           padding: .6rem .9rem; margin: 0 0 1rem; font-size: 13px; }
.resolve h2 { font-size: 14px; margin: 0 0 .3rem; }
.resolve fieldset { border: 0; padding: 0; margin: .6rem 0; }
.resolve legend { font-weight: 600; padding: 0; }
.resolve label { display: block; margin: .25rem 0; }
.resolve pre { white-space: pre-wrap; margin: .2rem 0 0 1.4rem; max-height: 14rem;
               overflow: auto; background: var(--surface); padding: .3rem .5rem; }
/* The two sides of a parked drawing, on the page's own ground as the editor draws it */
.resolve img { display: block; max-width: min(100%, 28rem); margin: .2rem 0 0 1.4rem;
               background: var(--surface); }
/* Not a problem, and it must not read as one: a note about the shaping document
   sits at the weight of the muted text around it, below anything the validator
   actually refused. */
.hints { color: var(--muted); padding-left: 1.1rem; font-size: 13px; }
/* The tasks a pitch is made of. Its own block above the document, because
   "where has this got to" is the question a pitch page is opened for and the
   answer was a checklist somewhere in the middle of the prose. */
.progress { border-top: 1px solid var(--line); padding-top: .6rem; margin-bottom: 1rem; }
.progress h2 { font-size: 1rem; margin: 0 0 .4rem; display: flex; align-items: center;
               gap: .5rem; }
.progress .tally { color: var(--muted); font-weight: 400; font-size: 12px; }
.progress ul { list-style: none; margin: 0; padding: 0; }
.progress li { display: flex; align-items: baseline; gap: .4rem; padding: .15rem 0;
               font-size: 13px; }
.progress li.ticked a { color: var(--muted); text-decoration: line-through; }
.progress .box { color: var(--muted); }

/* The two modes of the same rows. Controls are hidden until the article is
   editing, and the values they replace are hidden once it is. */
.field { display: none; }
.record.editing .field { display: block; }
/* And the frame a date field wears on Firefox goes with it. `.datewrap`
   (`_CALENDAR_STYLE`, `calendar.py`) is a block carrying the field's border and
   padding, and the line above hides only the input inside it — so every date on
   a record being read sat over an empty 10px box with a border round it:
   jcanton, 2026-10-13, "date boxes not in edit mode show a bar/empty field
   beneath them". (0,3,0) over the wrapper's (0,1,0), so it wins on weight and
   not on which sheet is inlined second. Inert on Chrome and Safari, where no
   wrapper is ever made. Keyed to the same mode as the rule above, and NOT to
   `.slideedit`, whose fields show outside an editing session — it has no date
   box, and one added there must answer this rule as well as that one. */
.record:not(.editing) .datewrap { display: none; }
/* Where the other people in the room are. One band per person on the line their
   caret is in, translucent so the text keeps its own contrast, with the login on
   the right — a colour on its own is a colour a reader has to be told the
   meaning of, and the two channels together need no legend.
   `pointer-events: none` throughout: the thing under this is the box being typed
   in, and a layer that takes a click is a click that does not reach it. */
.seats { position: absolute; inset: 0; overflow: hidden; pointer-events: none;
         border-radius: 3px; }
.seat { position: absolute; left: 0; right: 0; }
.seatname { position: absolute; right: .25rem; top: 0;
            font-size: 10px; line-height: 1.4; padding: 0 .3rem; border-radius: 3px;
            color: var(--bg); font-family: var(--font-sans); }
/* Who else is typing in this document, first in the bar because it is the one
   thing here that changes what you are about to do. `:empty` and not a `hidden`
   attribute somebody has to remember to set: the list is written with
   `textContent`, an empty string is the honest spelling of "nobody else", and a
   flex gap around an empty span is .6rem of nothing between two controls. */
.together { color: var(--accent); font-weight: 600; }
.together:empty { display: none; }
.editing-only { display: none; }
.record.editing .editing-only { display: block; }
/* Teaching copy under a control carries `.editing-only` and needs no rule of its
   own to appear — `.hint` gives it the ink, the line above gives it the mode.
   What it needs is a way to say nothing: the status row emits its span EMPTY for
   the three words with nothing to teach, because `attachHill` fills that same
   element as the ball moves and cannot fill one that was never rendered.

   Which way this resolves, since qualifying a selector to win one fight in this
   file has twice lost three: `.record.editing .editing-only` is (0,3,0) and
   would give an empty span a block box, so the rule that hides it repeats both
   ancestors and lands at (0,4,0). It wins on specificity and not on order, which
   is what keeps it correct if either rule moves. Deliberately not `.hint:empty`,
   which is lower AND would reach four spans on this page that are empty until a
   script has news for them — the draft stamp, the template note, the upload line
   and the gutter note. */
.record.editing .teach:empty { display: none; }
.record.editing .read { display: none; }
/* A field of record references, folded (`refChips` in the shell): one line of
   titles until it is pressed, then the chips and the box. jcanton, 2026-10-20: "I
   prefer the way the popup card works: renders as plain text until you click on
   the field for editing it." Its box is the one every field wears — it is in that
   rule's selector list below, not a copy of it — so the line reads as a field
   holding a value, and wraps onto as many lines as its titles need.

   Which way the cascade resolves, since this file has lost that fight twice: the
   box is hidden by `.record.editing .field.folded` at (0,4,0) over the (0,3,0)
   that shows every `.field` while editing; the line's `[hidden]` is (0,4,0) over
   its own (0,3,0); and outside editing the line is off at (0,1,0) and the chips
   at (0,3,0) over the shell's (0,1,0) — in a record being read, `.read` holds the
   same titles as links, and chips with a × beside them were the second copy
   jcanton saw ("in preview mode they show up as text as well as chips"). */
.refsays { display: none; }
/* One record to a line, in a fact that lists them (`_link_lines`, and the folded
   line's own lines in `refChips`), each cut by an ellipsis and whole on hover —
   jcanton, 2026-10-20, "one line per blocker (with eclipsing) … instead of
   comma-separated". `min-width: 0` on the cell is what lets the ellipsis happen
   at all: a grid item's automatic minimum is its content, so a long title
   would otherwise widen the column instead of being cut. */
.refline { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
dd:has(> .read > .refline), dd:has(> .refsays) { min-width: 0; }
.record.editing .refsays { display: block; margin: 0; text-align: left; cursor: text; }
.record.editing .refsays:hover { border-color: var(--fg); }
.record.editing .refsays[hidden] { display: none; }
.record.editing .field.folded { display: none; }
.record:not(.editing) .refs { display: none; }
.record.editing dd .field[type=checkbox] { display: inline-block; }
label { display: block; }
/* Except in a fact list, where the label is one word in a line that also carries
   the REQUIRED mark. Block, the mark dropped onto a line of its own beside every
   gated field — an instruction shouting from its own row. */
dt > label { display: inline; }
/* The kind picker sits in the meta line, so it is a word in a sentence rather
   than a block that pushes the rest of the sentence onto its own row. */
.kindpick { display: inline; }
.kindpick select { font: inherit; }
/* In the bodybar beside the preview button, at the weight of the hints around
   it: a template is an offer, not a step. */
.tplpick { display: inline; color: var(--muted); font-size: 12px; }
.tplpick select { font: inherit; }
/* `.datewrap` is in this list and NOT a second copy of these six declarations.
   It is the box a date field wears on a browser whose native picker button
   cannot be hidden — Firefox, where there is no
   `::-webkit-calendar-picker-indicator` to set `display: none` on and no
   pseudo-element of its own (Mozilla bug 1812397). The input inside it is
   clipped, which takes the button away along with the input's own right border,
   so the border has to be on something that is not clipped.

   `display: contents` below means it draws nothing at all anywhere else: an
   element with that display generates no box, so every declaration here is
   inert on Chrome and Safari, where the date field is still the input itself
   and this wrapper is a span that costs a tag. The `@supports` block in
   `_CALENDAR_STYLE` (`calendar.py`) is the only place it becomes a box, and it
   asks the question in the same words the installer asks it in JavaScript.

   `.refsays` is in it for the same reason: the folded line of a field of record
   references (`refChips`) is a button, and it wears the box every other field
   wears so it reads as one of them. jcanton, 2026-10-20, of the first folded
   version, which was bare text: "without the field box they seem like they are
   not editable until you hover the mouse over them". */
input.field, select.field, textarea.field, .datewrap, .refsays {
  width: 100%; box-sizing: border-box; font: inherit; padding: .25rem .4rem;
  border: 1px solid var(--line-strong); border-radius: 3px;
  background: var(--surface); color: inherit;
}
.datewrap { display: contents; }
/* A checkbox is the size of a checkbox. `width: 100%` above is for boxes that
   hold text, and on "review waived" it drew a 13px box in a 350px slot whose
   padding and border ran it past the column: the fields box on a phone scrolled
   sideways by 7px with nothing in the gap to scroll to. */
input.field[type=checkbox] { width: auto; }
input.title-field { font-size: 1.4rem; font-weight: 600; margin-bottom: .6rem; }
/* In the heading's slot the box takes the READ title's metrics, so pressing
   Write changes what the name is drawn in and never where a line of it sits.
   Measured before this rule, the `<h1>` grew 36px to 44px and pushed the meta
   line, the facts column and the document down with it. Font inherited from
   the `<h1>`, the same glyphs the `.read` span sets. `flow-root` is
   load-bearing beside it: without it the negative top margin collapses
   through the `<h1>` and lifts the heading, the move this rule exists to
   remove. The create form keeps the plain rule above: its box sits under the
   words "New record" on a line of its own, with no read title to hold still.
   (0,2,3) over both (0,1,1) field rules, so the slot wins on weight. */
.record.editing h1 { display: flow-root; }
/* An underline and not a box. The box wore its padding and border outside the
   line, so the glyphs stayed put, and that put it .4rem+1px left of the column,
   where `.pagefill` clipped its left edge, and .25rem+1px below the line, into
   the kind chip once the chip moved up to the meta line (jcanton, 2026-12-11:
   "a slight overlap between the kind chip and the title box lines", "the title
   box left margin is outside the page"). No side padding and no side border
   means nothing to hang outside the column, and the top padding is cancelled by
   the top margin, so the underline is the only thing past the line box, by its
   own 1px. The full width is also what the width rule wanted: the old box grew
   past the right edge too, which was the horizontal scrollbar of 2026-09-16. */
article.record h1 input.title-field {
  font-size: inherit; font-weight: inherit;
  width: 100%; margin: -.25rem 0 -1px; padding: .25rem 0 0;
  border-width: 0 0 1px; border-radius: 0; background: transparent;
}
/* No height and no grip. The box is sized by the column it is in — see
   `article.record.editing .bodywrap` — and `resize: vertical` was a handle whose
   whole range above the window put the page back to scrolling, which is what
   this stopped doing. */
textarea.body-field { resize: none; }
.doc { border-top: 1px solid var(--line); padding-top: 1rem; }
.doc h2 { font-size: 1rem; margin: 1.2rem 0 .3rem; }
/* `overflow-wrap: anywhere` because an identifier has no space to break at. One
   unbreakable span in backticks — a test name, a CI line of `KEY=value;`s — ran
   past the column on a 390px phone, and the whole reading pane scrolled sideways
   under the thumb (217px of it on task-0a1001), on a plan whose pitches are made
   of identifiers. A fence is untouched: `pre` does not wrap at all, so the
   property has nothing to do there and `.doc pre`'s own scroll is what a long
   line in a fence gets. */
.doc code { background: var(--surface-2); padding: 0 .25em; overflow-wrap: anywhere; }
/* `@login`, for somebody on the plan: a chip and not a link (jcanton,
   2026-11-27), so the weight and the ground say it and the colour stays the
   text's, which keeps it from reading as something to click. In the prose
   face, which is what keeps it from reading as code beside `.doc code`. */
.doc .mention { background: var(--surface-2); font-weight: 600; padding: 0 .3em;
  border-radius: 3px; white-space: nowrap; }
/* **A fence is one box, and the rule above was drawing it a line at a time.**
   `.doc code` is the inline rule — a tint and a quarter-em either side, so an
   identifier in running prose reads as code. A `<code>` inside a `<pre>` is the
   same element and inline as well, so it took the same tint and painted one box
   per line box, each as wide as its own text: a code block came out as a ragged
   stack of grey bars with the indentation showing through as white, and a blank
   line inside the block showing as a gap in the middle of it. jcanton,
   2026-09-22: "code blocks have line background coloured line by line, and only
   where there's chars".

   So the ground moves up to the block, and the inline rule is switched off
   inside it — the pair the Help page has had all along (`.helpdoc pre`), now
   where every document this app draws can reach it. `.doc pre code` is (0,1,2)
   against `.doc code` at (0,1,1) and wins on weight, in either order.

   `overflow-x` is the same bargain `.doc pre` was already described as taking
   two rules below and did not: a fence wider than the column scrolls inside its
   own box rather than the page scrolling sideways. The values are `pre.mermaid`'s
   (`shell.py`), because an undrawn diagram is meant to look like exactly this;
   the two rules are both (0,1,1), so they agree by having the same values
   rather than by winning, and `pre.mermaid[data-processed]` at (0,2,1) still
   outranks both to switch the box off once mermaid has drawn. */
.doc pre { background: var(--surface-2); padding: .6rem .7rem; border-radius: 3px;
           overflow-x: auto; margin: 0 0 1rem; }
.doc pre code { background: none; padding: 0; }
/* Where a promoted record says where it came from. It is the first thing in the
   document and it is not part of the problem statement, so it is set apart
   rather than left as an indented paragraph that reads like one. One copy now:
   the record pages kept a second, identical declaration for as long as they had
   a stylesheet of their own, and it went with the stylesheet. */
.doc blockquote { margin: 0 0 1rem; padding-left: .8rem; color: var(--muted);
                  border-left: 2px solid var(--line-strong); }
/* **A body reads in the colours it was written in.** jcanton, 2026-09-25, with
   the same record in the editor and in its preview: "the editor colours syntax
   nicely, and the preview does but only in the code blocks. can the preview use
   the same colours as the editor?"

   So each element wears the role its source wears in the editor (`.ace_heading`,
   `.ace_list`, `.ace_md-*` in `render/editor.py`). There are no new colours
   here. A scheme that recolours one recolours the other, and the roles are AA
   against `--surface-2`, which is the harder ground of the two a body sits on.

   `.syntax` and not all of `.doc`: it goes where a record or cycle body is read
   back, which is the read view, the preview pane and the slide editor's record
   pane. The deck's slides are `.doc` on white paper, and Help is the user guide
   rather than something written in the editor.

   The list marker and not the item, because the editor colours the `-` and the
   `1.` and leaves the words ink. A link gets its hover back. `.doc.syntax a` is
   (0,2,1) and would otherwise beat the shell's `a:hover`. */
.doc.syntax :is(h1, h2, h3, h4, h5, h6) { color: var(--code-function); }
.doc.syntax li::marker { color: var(--code-name); }
.doc.syntax a, .doc.syntax a:visited { color: var(--code-name); }
.doc.syntax a:hover { color: var(--accent); }
.doc.syntax strong { color: var(--code-type); }
.doc.syntax em { color: var(--code-keyword); }
.doc.syntax :is(del, s) { color: var(--muted); }
.doc.syntax :not(pre) > code { color: var(--code-string); }
.doc.syntax :is(blockquote, math) { color: var(--code-escape); }
/* --- maths -----------------------------------------------------------------

   Drawn by the browser: `$…$` and `$$…$$` become MathML on the server, so there
   is no typesetter to load and nothing here sizes glyphs. What these rules do is
   give display maths its own line and say what a formula that would not parse
   looks like. */
/* `$$…$$`, centred on a line of its own. The `<span>` is what `$$…$$` written
   mid-sentence produces — a `<div>` inside a `<p>` is markup a browser closes
   the paragraph around — so it is told to behave like the block it is. */
.doc .mathblock { display: block; margin: 0 0 1rem; text-align: center;
                  overflow-x: auto; }
/* A long equation scrolls rather than pushing the column wider. The same bargain
   `.doc pre` takes, and for the same reason: one box that is too wide is better
   than a page that is. */
.doc .mathblock math { display: inline-block; min-width: 0; }
/* Half an equation, which is a thing somebody typing one has on the screen most
   of the time. The source, in the code face, dimmed — it says both things a
   reader needs: that this was meant to be maths, and what was written. Not red:
   a preview redrawn on every keystroke would spend most of its life shouting at
   somebody who is halfway through a formula. */
.doc .mathfail { font-family: var(--font-mono); font-size: .95em; color: var(--muted); }
.doc .mathfail.mathblock { display: block; text-align: center; }

/* No margin of its own: this row holds one live region that is empty whenever
   nobody else is in the document, which is most of the time, and a margin around
   nothing is a gap above the toolbar that nothing explains. */
#seatbar { margin: 0; }

/* `#conflict` is the shell's. It was written here, and the table draws the same
   box — `#row-conflict` — without loading this stylesheet, so the same report
   was a bordered block on one page and unstyled text on the other. */
/* Delete sits beside Edit and wears what Edit wears — no font, no padding, no
   border of its own, so the two cannot drift apart as one of them is restyled.
   Only the colour it turns on hover is its own, and only on hover: a red button
   sitting under every record is a page that looks like it is warning you about
   something when nothing is wrong. */
/* Delete is the shared shape and its own ink — declared after the shared hover
   above, because that rule is what it has to beat. It was left with NO rule at
   all when this was written, on the argument that carrying nothing meant
   matching Edit by construction; Edit was in the shared rule and Delete was not,
   so what it actually matched was the operating system. */
.editbar button.delete:hover, .confirming button.really:hover {
  border-color: var(--danger); color: var(--danger); }
.confirming button.really { border-color: var(--danger); color: var(--danger); }

/* The question, under the button that asks it. */
.confirming { display: flex; flex-direction: column; align-items: flex-start;
        gap: .5rem; max-width: 46ch; margin: 0 0 1rem;
        padding: .6rem .75rem; border: 1px solid var(--danger);
        border-radius: 3px; background: var(--surface); }
.confirming[hidden] { display: none; }
.confirming .asking { margin: 0; font-size: 13px; }
.confirming .acts { display: flex; gap: .4rem; }

/* What else this takes with it. The loud one is the deletion of other records —
   that is the sentence somebody has to read before pressing, so it is the danger
   colour and it is bold. The dependency line is quieter on purpose: nothing is
   destroyed there, a field is edited, and drawing the two the same way would
   teach people to skim both. */
.confirming .reach { margin: 0; font-size: 13px; font-weight: 600;
                     color: var(--danger); }
.confirming .reach.mild { font-weight: 400; color: var(--fg); }
/* The records those two sentences name, one element each. This rule was `.ids`,
   at 12px in `var(--font-mono)` — a face picked so `task-0f1002` reads a
   character at a time — and it is now prose: the panel says what those records
   are CALLED, so it is set in the body face at the sentence's own size.

   The separator is drawn, not written. A title is held to one rule, that it is
   not blank, so there is no character a title cannot contain — comma-joining
   three titles, one of which has a comma in it, offers a reader four items and
   asks them to press Delete on that. A tint and a hairline per name cannot be
   forged from inside one. `font-weight: 400` for the loud line's sake: `.reach`
   is 600, and a name is the data in that sentence rather than more of its
   emphasis. */
.confirming .reach .names { display: inline; }
.confirming .reach .name { display: inline-block; margin: 0 .1rem;
                           padding: 0 .3rem; border: 1px solid var(--line);
                           border-radius: 3px; background: var(--surface-2);
                           font-weight: 400; }
/* The server's reason, where the question was asked. A refusal that names three
   tasks is the useful half of this feature and it must not go to the console. */
.confirming .why { margin: 0; font-size: 12px; color: var(--danger); }
.confirming .why[hidden] { display: none; }

/* Changing the kind asks the same shape of question as deleting, so it is drawn
   the same way — a second panel that looked slightly different would read as a
   different kind of decision, and it is not: each writes something to the plan
   that the page cannot take back.

   The wording above is deliberate and worth leaving alone. Every page inlines
   this whole stylesheet, and one test reads the create form for the phrase the
   three retired "create" links used to start with, to prove they are gone —
   `test_the_kind_is_a_dropdown_and_switching_keeps_what_was_typed`. A comment is
   not markup and a substring cannot tell the difference, so ordinary prose here
   failed a test about links this file has nothing to do with. Repeating the
   phrase to explain it would have failed it again, which is why this paragraph
   does not.

   It is NOT the danger colour, and that is the one difference worth having.
   Deleting destroys a record; this one carries it across, keeps its title and
   its document, and repoints everything that named it. What it costs is the id,
   which the `.reach` line says in words. A red box over a rename teaches people
   to read red boxes as "probably fine". */
.rekinding { display: flex; flex-direction: column; align-items: flex-start;
             gap: .5rem; max-width: 46ch; margin: 0 0 1rem;
             padding: .6rem .75rem; border: 1px solid var(--line-strong);
             border-radius: 3px; background: var(--surface); }
.rekinding[hidden] { display: none; }
.rekinding .asking { margin: 0; font-size: 13px; }
.rekinding .acts { display: flex; gap: .4rem; }
.rekinding .reach { margin: 0; font-size: 13px; color: var(--muted); }
.rekinding .why { margin: 0; font-size: 12px; color: var(--danger); }
.rekinding .why[hidden] { display: none; }
/* The kind the panel is asking about, written in by the script. Bold like the
   title beside it, because the sentence is about the two of them. */
.rekinding .into { font-weight: 600; }
/* **The chip is the control, and it looks like a chip until it is one.**
   Rendered as a `<button>` wherever there is a server — a control that APPEARED
   when you started editing would move the heading under the pointer — so
   everything the browser gives a button is taken back off it here, and the chip
   rules above dress it exactly as the `<span>` a rendered file draws.

   No font here at all. This rule said `font: inherit`, meaning to take back the
   button's 13px and leave the size to `.chip`, but at (0,1,1) it outranked
   `.chip`'s (0,1,0) and the chip took the meta line's 14px sans instead: 26px
   tall where every other chip is 21, and taller than the picker that replaces
   it, so the line jumped when it was pressed (jcanton, 2026-12-11). `.chip`
   already outranks the shell's `button` rule, so saying nothing is what lets
   it win. */
button.kindchip {
  cursor: default; -webkit-appearance: none; appearance: none;
  /* **3px, which is the app's corner and not the chip's 2px.** Every control on
     every page shares one rectangle — `test_every_control_on_every_page_is_drawn
     _the_same` measures it in a browser precisely because a rule that named the
     controls somebody thought of reached none of the ones they did not. This is
     a control, so it owes the app its corner.

     The pixel it costs is invisible and the alternative was not: excusing it by
     name is the shape that census exists to refuse, and giving every chip 3px to
     match would move a shape on six pages to settle an argument about one. */
  border-radius: 3px;
}
/* What it is while the record is being edited, and only then. The pointer and
   the underline are the whole affordance: the chip is already accented and
   already bordered, so anything louder would be a new kind of thing on a line
   that has one thing on it. */
.record.editing button.kindchip { cursor: pointer; text-decoration: underline;
                                  text-decoration-style: dotted;
                                  text-underline-offset: 2px; }
.record.editing button.kindchip:hover { border-color: var(--accent); }
button.kindchip[hidden] { display: none; }
/* The picker that replaces it, in the chip's type and at the chip's height, so
   opening it moves nothing on the line. The shell's `button, select` rule gives
   it .2rem of padding and a 1.4 line, 24px against the chip's 21, and the
   chip's typeface as well as its size, because the meta line aligns on
   baselines and Inter's sits lower than the mono one: at the same height the
   line still grew by a pixel. The height is written out because a select
   sizes its line from the font and not from `line-height`, which left it a
   pixel short: `.chip`'s 1.45 line, .1rem of padding each side and the
   border. */
.becomeswrap[hidden] { display: none; }
.becomeswrap select.becomes {
  font-family: var(--font-mono); font-size: 11px; line-height: 1.45;
  text-transform: uppercase; letter-spacing: .04em;
  padding-top: .1rem; padding-bottom: .1rem;
  box-sizing: border-box; height: calc(11px * 1.45 + .2rem + 2px);
}

/* The promotion bar. Hidden while the record is being edited: promoting carries
   the STORED body across, so offering it over a textarea somebody is halfway
   through is offering to promote a document they cannot see.

   **And it is BELOW the line, so it keeps the reader's measure.** This is the
   second box under `.panes` and the only other direct child of the article down
   there, and it had no width of its own — it took the article's, which WAS the
   measure until 2026-08-24 and is the whole page now. Measured in Chrome at
   1400x900 on a note's page before this line: the bar was 1360px against
   `.panes`'s 1024, so its `border-top` ran 336px past the right edge of the
   facts column and ended in empty space, and the 12px sentence inside it set at
   1360px instead of at the measure. jcanton, 2026-08-24, drew the line under
   the meta row: above it is the page's width, below it "keeps the current
   horizontal sizing", and this is below it.

   Which way the cascade resolves: `#promote` is (1,0,0) and nothing else in any
   sheet gives this element a width, so the declaration is uncontested — it is
   the ONLY rule reaching `width` here, not merely the winning one. The split
   needs no variant of its own the way `.panes` does: `.record.editing #promote`
   below takes the bar off the page for the whole of a session, and `view-both`
   is always a session (`showView` turns `editing` on for `edit` and `both`), so
   the reading measure is the only width this box is ever drawn at.
   `max-width: 100%` for the same reason `.panes` carries it — a narrow window
   caps the measure rather than growing a horizontal scrollbar. And
   `margin-inline` for the same reason too, which is the whole of what "keeps the
   column" means: this bar is drawn under the document and has to start where the
   document starts, so it is written with the same value `.panes` carries and it
   moved with it when that value changed. Centred while the column was pinned
   left it would sit 168px to its right — the same measurement
   `test_the_promotion_bar_keeps_the_column_it_sits_under` makes, which is of the
   two left edges against each other and not of either one against the page, so
   it holds whichever way the pair is aligned. */
#promote { width: var(--measure); max-width: 100%; margin-inline: 0;
           display: flex; gap: .5rem; align-items: baseline; flex-wrap: wrap;
           border-top: 1px solid var(--line); margin-top: 1.5rem; padding-top: 1rem; }
.record.editing #promote { display: none; }
#promote select { font: inherit; font-size: 13px; }
#promote .hint { margin: 0; }
"""
    + _EDITING_STYLE
    + _RECORD_ON_A_PHONE
)
