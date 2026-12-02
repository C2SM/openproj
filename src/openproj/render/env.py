"""The Jinja environment, its filters and globals, and the JSON that reaches a page."""

from __future__ import annotations

import json
from functools import cache

from jinja2 import Environment, Template
from markupsafe import Markup

from ..model import cycle_chip, cycle_name, is_cool, what_json_can_carry
from .tokens import (
    LABELS,
    STATUS_GLYPH,
    _human,
    _read_date,
    _status_class,
    priority_bars,
    rung_chip,
    rung_picker,
)

# The three characters that can end a `<script>` block, spelled as JSON escapes.
# A translation table rather than a chain of `str.replace`: same result, and this
# file no longer substitutes anything into text a person could have typed.
_JSON_ESCAPES = str.maketrans({"<": "\\u003c", ">": "\\u003e", "&": "\\u0026"})


def _json(data: object) -> str:
    """JSON for a `<script>` block, with the characters that can end one escaped.

    Every page ships its data inlined, and `json.dumps` leaves `<` alone — so a
    record titled `</script>...` closed the block it was sitting in and everything
    after it became live markup on the page. `\\u003c` is ordinary JSON: the parser
    reads back the same string, and the character never reaches the HTML tokeniser.

    The double quote is spelled out too. Nothing writes JSON into an attribute
    today, so this is belt and braces — but it costs one pass and it means the
    result carries no character that can end anything it might be put inside.

    U+2028 and U+2029 need no handling here: they are line terminators in
    JavaScript source and legal inside a JSON string, and `json.dumps` escapes
    them already because it escapes everything outside ASCII.

    `allow_nan=False`, which is how a non-finite number gets caught rather than
    written out as `Infinity` — a JavaScript literal that `json.dumps` emits by
    default and `JSON.parse` refuses. Every block on every page is read back
    with `JSON.parse`, so one `effort_weeks: .inf` in one file emptied the table
    and the graph for everybody. Tried first and repaired second because the
    check is inside the C encoder and costs nothing, where the walk is a Python
    pass over the whole payload and no ordinary plan needs it.
    """
    try:
        dumped = json.dumps(data, allow_nan=False)
    except ValueError:
        dumped = json.dumps(what_json_can_carry(data), allow_nan=False)
    # The quote cannot be translated with the other three: the same character
    # both delimits every string in the document and appears inside them as
    # `\\"`, and only the second kind may be respelled. `\\` is the only place a
    # backslash occurs in `json.dumps` output, so walking the escapes tells the
    # two apart exactly — where a blind replace of `\\"` would eat the closing
    # quote of any string ending in a backslash.
    #
    # Guarded, because the walk is a Python loop over the whole payload and most
    # plans contain no quoted title at all: 0.6 ms against 17 for a 400 KB table.
    # If the two characters never occur together there is nothing to respell.
    if '\\"' in dumped:
        out: list[str] = []
        at = 0
        while at < len(dumped):
            if dumped[at] == "\\":
                pair = dumped[at : at + 2]
                out.append("\\u0022" if pair == '\\"' else pair)
                at += 2
                continue
            out.append(dumped[at])
            at += 1
        dumped = "".join(out)
    return dumped.translate(_JSON_ESCAPES)


def _script_json(data: object) -> Markup:
    """`_json`, typed as what it is, for a template to render as a data block.

    Every JSON block on every page is a template variable now. Under autoescaping
    a plain `str` would come out with its structural quotes spelled `&#34;`, and
    a script element is raw text — the entities are not decoded, so `JSON.parse`
    would fail on every page. `Markup` is the honest statement of what `_json`
    guarantees: no `<`, `>`, `&` or bare `"` survives it, so there is nothing
    left for an HTML escaper to do and nothing that can end the block.
    """
    return Markup(_json(data))


_ENV = Environment(autoescape=True)
# Jinja ships a `tojson`, and it is nearly this: `htmlsafe_json_dumps` spells out
# `<`, `>`, `&` and `\'` for the same reason `_json` does. Replaced rather than
# added beside, because two JSON filters on one environment is two guarantees to
# keep in step — and every `{{ x|tojson }}` already written on these pages is a
# data block in a `<script>`, which is exactly what `_json` is for.
_ENV.filters["tojson"] = _script_json

# **What every phone rule asks, written once.** Width alone was the question
# until 2026-10-08, and a phone on its side is 844px wide — above 40rem — so it
# got the desktop layout in a window 390px tall: twelve filters, the window
# controls and the key all unfolded, the table, the timeline and the graph sat
# on their 144px floor, and the footer was pushed off the screen. The second
# clause is that phone. `pointer: coarse` is what keeps it one: a desktop window
# dragged short is the same height with a mouse in it, and folding its filters
# away would be the same bug pointing the other way.
#
# Only the rules that are about *a phone* read this. The ones that are about a
# measured width — the editor's toolbar wrapping, a `dl` going one column, a
# table that would rather scroll than wrap — keep `max-width: 40rem`, because an
# 844px row has the room those numbers were measured against.
SHORT_PHONE = "(max-height: 32rem) and (pointer: coarse)"
PHONE = f"(max-width: 40rem), {SHORT_PHONE}"
_ENV.globals["phone"] = PHONE
_ENV.globals["short_phone"] = SHORT_PHONE


@cache
def _compiled(source: str) -> Template:
    """This template, lexed, parsed and compiled to Python exactly once.

    `Environment.from_string` compiles every time it is called — Jinja's own
    cache hangs off a loader and `get_template`, and there is no loader here
    because the templates are string constants in this module. So the fourteen
    of them were being recompiled per call, and the calls are per record: the
    hill is a fragment, the promote menu is a fragment, and a plan with 479
    records rendered its pages through 6,739 separate `compile()` calls.
    Measured on that corpus, one export took 43.6 seconds and 21 of them were
    inside `jinja2.visitor`; with this cache it takes 0.74. The frozen golden
    corpus went 0.66s to 0.026s, and one served `/detail` 60ms to 5ms.

    Keyed on the source rather than on a name because that is what the call
    sites have, and it costs nothing: the keys are the module constants
    themselves, already resident, and there are fourteen distinct ones. Nothing
    here builds a template string at run time, so the cache cannot grow.

    A compiled `Template` is stateless and re-renderable by design, and filters
    are resolved against the environment at render time rather than baked in at
    compile time — so `_ENV.filters["tojson"]` above still applies. Checked
    rather than assumed: every page of both corpora, static and served, is
    byte-identical with the cache and without it.
    """
    return _ENV.from_string(source)


def _fragment(template: str, **values: object) -> Markup:
    """One rendered piece of a page, typed as the markup it is.

    Autoescaping is only half a boundary while the pieces come back as `str`:
    every page then had to write `{{ facets|safe }}`, and `|safe` on a variable
    is a claim about whatever that variable holds *today*. `{{ row.display }}`
    beside `{{ e.body }}` beside `{{ e.parent_link }}` all read alike and one of
    them was a title somebody typed. With the fragments typed instead, a value
    that is markup renders and a value that is not gets escaped — which is the
    same rule for every page, enforced by the type rather than by remembering.
    """
    return Markup(_compiled(template).render(**values))


# Available to every template as both `human(x)` and `x|human`, so no page has to
# be handed the map, and as `label(field)` for a field name.
_ENV.globals["human"] = _human
_ENV.filters["human"] = _human
# The mark that says the same thing the colour says, for every legend and every
# shape that draws one. Unknown values get nothing rather than a box glyph.
_ENV.globals["glyph"] = lambda status: STATUS_GLYPH.get(str(status), "")
# The bars, of which the rung's level are lit. `priority_bars` is also what the
# browser is handed, so the markup the browser writes and the markup Jinja writes
# are the same markup.
_ENV.globals["pri"] = priority_bars
# "cycle 40" or "cool01", so no page spells a cycle's name for itself.
_ENV.globals["cycle_name"] = cycle_name
_ENV.globals["cycle_chip"] = cycle_chip
_ENV.globals["is_cool"] = is_cool
# A priority or a status, picked: the button whose list the page draws
# (`rung_picker`).
_ENV.globals["rungpick"] = rung_picker
# The chip a priority or a status is drawn as, the list rows' and the picker's face.
_ENV.globals["rungchip"] = rung_chip


_ENV.globals["on"] = _read_date
_ENV.globals["label"] = lambda field: LABELS.get(field, field)
# Every chip on every page names its rung through this, so the templates that
# call it (grep `{{ status_class(`: the cycle page's betting table, the people
# page) cannot disagree with the Python callers (grep `_status_class(`: the
# timeline's bars, `_progress_view`, the deck's `_slide`). They did:
# the detail page's meta line escaped the status into its class and the facts
# list two elements away did not, which is one page holding both answers.
_ENV.globals["status_class"] = _status_class
