"""The page every page is inside: links, policy, nav, and the shared `<head>`."""

from __future__ import annotations

from collections.abc import Sequence
from urllib.parse import parse_qsl, urlencode

from markupsafe import Markup
from pydantic import BaseModel

from .. import __version__
from ..index import Face, Index
from ..model import (
    PR_GITHUB_PAGE,
    PR_PAGE_REF,
    RUNG,
    SWITCHES_FILE,
    VIEW_NEEDS,
    VIEWS,
    WAIVERS,
    Unreadable,
    Unusable,
    repository_name,
)
from ..themes import FAMILIES
from ..vendor import _font_uri
from .controls import _PLAN_FACETS
from .env import _compiled
from .hill import hill_geometry
from .icons import MARK_COLOUR, _icon_uri, mark_svg
from .keys import keys_for
from .styles import STATUS_SLOTS, _code_css, _scheme_css
from .tokens import (
    _NAV,
    _NAV_KEYS,
    HUMAN,
    KINDS,
    NO_PR_ASKED,
    NO_PR_NO,
    NO_PR_SAID,
    NO_PR_YES,
    PRIORITY_LEVEL,
    RUNG_CHEVRON,
    RUNG_LIST_ID,
    RUNG_VOCAB,
    RUNG_WIDTH,
    STATUS_GLYPH,
    STATUSES,
    card_facts,
    priority_bars,
)


class Links(BaseModel):
    """Where the pages point at each other.

    Static output links to sibling files; the server links to routes. Everything
    else about the pages is identical, so this is the only thing that knows which
    mode it is in.
    """

    # The landing list — every record, last edited first. It takes the root
    # name in both modes because it is the page the tool opens on.
    records: str = "index.html"
    # The same list held to one kind each: quick access to what would otherwise
    # be a click on a filter.
    issues: str = "issues.html"
    notes: str = "notes.html"
    table: str = "table.html"
    detail: str = "detail.html"
    graph: str = "graph.html"
    timeline: str = "timeline.html"
    people: str = "people.html"
    # One record's page: prefix, then the id. One `s` from `records` above,
    # which is the list of every record — read the trailing letter before
    # trusting a grep hit on either.
    record: str = "detail.html#"
    new: str = ""  # only the server can create; a rendered file has nowhere to post
    cycles: str = "cycles.html"
    cycle: str = "cycles.html#"  # prefix, then the cycle number
    # Every document this tool ships, on one page. A real file in the export and
    # not an empty string like `new` and `deck` below: the documentation is about
    # the tool rather than about a plan, so it is the same page in both modes and
    # an exported plan that has outlived the service carries its own instructions
    # with it. It is also the reason every page's footer can link to it — a link
    # into a file nobody wrote is a dead link on every other page of the export.
    help: str = "help.html"
    # Prefix in front of a repository-relative embed path. Empty in the static
    # export, where a rendered file sits beside the `assets/` and `drawings/`
    # directories it names; `/` when a server is answering for them. It was
    # `asset = "assets/"` while there was one directory to name; `_EMBED_SRC`
    # spells the directory itself now, so this is only the prefix.
    repo: str = ""
    # Prefix, then the record id: where the hover card asks for a shaping
    # document. Empty in the static export, where there is no server to ask — the
    # card draws what the row already carries and the title stays what it always
    # was, a link into `detail.html#id` where the whole document is. Same shape as
    # co-editing falling back to a plain textarea.
    body: str = ""
    # Prefix, then the cycle number. Empty for the same reason `new` is empty:
    # a deck is of ONE cycle, and the static export writes one file per view of
    # the whole plan with nowhere to put the number. Where it is empty the cycle
    # page draws no link to it, rather than a link to a file nobody wrote.
    deck: str = ""
    # The plan repository's page, which the footer's `plan` and the plan's sha link
    # into: `OPENPROJ_PLAN_URL`, or the github.com page the remote names. Empty for
    # a plan served from a bare repository with no page, and in the static export,
    # which does not know where its files came from.
    plan: str = ""
    # Each repository the plan names, as `(url, forge)`, where the forge is what
    # its host answered: `github`, `forgejo`, `unsupported` or `unreachable`.
    # Asked by whoever can reach the network (the server, `openproj render`) and
    # never by a renderer, so a page is drawn from what it is handed.
    repositories: tuple[tuple[str, str], ...] = ()
    # Every login the plan knows (`people_of`), so that an `@login` in a document
    # is drawn as a mention only for somebody who is on the plan. A Python team
    # writes `@dataclass` in prose, and a chip on that would name a person who
    # does not exist. Not `people`, which is the People page's address.
    logins: tuple[str, ...] = ()
    # Whether a server is behind the page — the event stream, the health poll, per-cycle pages,
    # diagrams fetched on demand. A fact about the mode, said once. Three places used to infer
    # it from whether `table` or `cycle` began with a slash, so blanking a view's link would
    # have switched live updates and diagrams off on every page, and nothing would have said so.
    served: bool = False
    # The commit the page was drawn from, where the shell's plan news starts. Its
    # first health read was the start before, and a commit landing between the
    # render and that read was taken as already heard: its frame, arriving later,
    # was dropped, and the page went on drawing the plan from before it. Set per
    # request by the server; empty in the static export, which hears no news.
    drawn_from: str = ""
    # The nav's items, in order, by the field each one points at: Records, then every view
    # this plan has that has a slot. `links_for` writes it beside the fields it blanks, so
    # what the nav draws and where the pages link cannot disagree about which views exist —
    # and the back link reads the same tuple to decide whether a stamped page still does.
    nav: tuple[str, ...] = tuple(key for key, _ in _NAV)

    def pr_bases(self) -> dict[str, str]:
        """What `owner/repo#N` is linked to, by lowercase `owner/repo`: the URL the
        number goes on the end of, or "" for a repository with no link to draw.

        The rule's one table. The pages' script reads this map rather than
        knowing a forge's spelling, so the two languages share the data and keep
        only the lookup each.
        """
        spelled = {"github": "/pull/", "forgejo": "/pulls/"}
        return {
            repository_name(url).lower(): url + spelled[forge] if forge in spelled else ""
            for url, forge in self.repositories
        }

    def repository_urls(self) -> list[str]:
        """Every listed repository's page, whatever its forge answered: what a URL is
        read back into a reference against (`pr_reference`) is its shape."""
        return [url for url, _ in self.repositories]

    def pr_rule(self) -> dict:
        """`pr_reference` as data, for the page's `prReference`: each listed
        repository's page by its name, and the two pattern sources, so the page's
        copy of the rule is built from the same text rather than retyped."""
        return {
            "pages": {repository_name(url): url for url in self.repository_urls()},
            "page": PR_PAGE_REF,
            "github": PR_GITHUB_PAGE,
        }

    def unread_repositories(self) -> list[tuple[str, str]]:
        """Each repository whose pull requests openproj cannot link or read, and why."""
        said = {
            "unsupported": "not GitHub or Forgejo, which are the forges openproj reads",
            "unreachable": "the server could not reach its host to ask which forge it is",
        }
        return [(url, said[forge]) for url, forge in self.repositories if forge in said]


# What a page may do, said once. The server sends it as a header and every page
# carries it in a `<meta>`, because half of them are files with no server to speak
# for them — and two spellings of one policy is two policies.
#
# Passed through `Markup` at the one place it is rendered, so the attribute holds
# the policy and not an escaped copy of it. Autoescape turned every `'` into
# `&#39;`, which a browser does unescape before parsing — so it worked, and the
# page and the header then said textually different things, which is the drift
# this constant exists to prevent. The assertion below is what makes that safe:
# a policy is keywords, schemes and punctuation, and the day one needs escaping
# is the day this stops being true rather than the day it silently breaks.
CSP = (
    # `blob:` on `img-src`, and on that directive only. It is what lets a raster
    # image be dropped into a drawing: Excalidraw resizes an inserted image
    # through `image-blob-reduce`, whose first step is
    # `URL.createObjectURL(blob)` assigned to an `Image()` — refused without
    # this, after which Excalidraw falls back to the original bytes and rejects
    # anything over its own 4 MB ceiling, which is every photograph. See
    # `render/controls.py`'s `UIOptions` comment for what was measured.
    #
    # It is the cheapest grant on this list rather than a hole. A `blob:` URL
    # names no origin and cannot be minted by anyone but this document's own
    # script — which `script-src 'unsafe-inline'` already runs — so unlike
    # adding a host here it opens no channel to anywhere. `worker-src` is
    # deliberately still absent: zero Workers are constructed on this path, and
    # the refusal that used to be written down here named that directive by
    # mistake.
    #
    # `'wasm-unsafe-eval'` is deliberately absent too, and costs two
    # `script-src <- wasm-eval` lines in the console on every image insert:
    # pica probes for a wasm resizer, is refused, and finishes the job in JS.
    # A standing grant to compile WebAssembly on every page of this app is not
    # worth buying two console lines off a path that already works.
    "default-src 'none'; img-src 'self' data: blob:; font-src data:; "
    "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    # Every save is a `fetch` and the live update is an `EventSource`, and both
    # are `connect-src` — which was never listed, so both fell back to
    # `default-src 'none'`. The whole app was readable and could write nothing:
    # a save reported "Failed to fetch", the stream closed on open, and the
    # console said so in a line about a directive nobody had typed. `'self'` and
    # not a host, so it is right on localhost and behind the service URL both.
    "connect-src 'self'; "
    "base-uri 'none'; form-action 'self'"
)
assert not set(CSP) & set('<>&"'), "a policy needing escaping cannot be written verbatim"


STATIC = Links()
ROUTES = Links(
    records="/",
    issues="/issues",
    notes="/notes",
    table="/table",
    detail="/detail",
    graph="/graph",
    timeline="/timeline",
    record="/detail/",
    new="/new",
    people="/people",
    cycles="/cycles",
    cycle="/cycle/",
    help="/help",
    repo="/",
    deck="/deck/",
    body="/api/body/",
    served=True,
)


# The `Links` fields each view owns, which is the field of its own name — plus `cycle`
# for Cycles, because the per-cycle pages are Cycles and a cycle number that stayed a
# link would lead to one. Derived rather than written out, so a ninth view blanks its
# own field on the commit that adds it, and the assertion below is what refuses a view
# that has no field to blank.
_FIELDS_OF: dict[str, tuple[str, ...]] = {
    **{view: (view,) for view in VIEWS},
    "cycles": ("cycles", "cycle"),
}
assert set(_FIELDS_OF) == set(VIEWS), "every view blanks something, and nothing else does"
assert all(field in Links.model_fields for fields in _FIELDS_OF.values() for field in fields), (
    "a view whose field is not on Links cannot be switched off"
)
assert _NAV_KEYS - {"records"} <= set(VIEWS), "a nav item that is not a view cannot go"


def links_for(views: Sequence[str], base: Links) -> Links:
    """`base` — `ROUTES` or `STATIC` — for a plan that lists exactly these views.

    The field of every view that is not listed is blanked, which is the
    convention `new` and `deck` already had in the export: a template asks the
    field before it draws the link, so an unlisted page is one nothing links to.
    Unlisted is not off — the page still answers at its address
    (`model.reachable`), and `opened` below is how it is drawn there. `nav` is
    Records and then the views that have a slot, in the order the plan gave them.

    Once per index build, not per request: `views` is a fact about one commit.
    """
    off = {field: "" for view in VIEWS if view not in views for field in _FIELDS_OF[view]}
    nav = ("records", *(view for view in views if view in VIEWS and view in _NAV_KEYS))
    return base.model_copy(update={**off, "nav": nav})


def opened(links: Links, base: Links, view: str) -> Links:
    """`links` as drawn ON `view`'s own page: its own fields put back from `base`.

    An unlisted view reached at its address has to work once it is there —
    `/cycles` linking to each `/cycle/<n>`, the Timeline's controls submitting to
    `/timeline` — and every one of those is the view's own field, which
    `links_for` blanked so that the OTHER pages would not link to it. Only the
    view's own: a deck reached by address whose Cycles are unlisted still draws no
    way back to the cycle page, and the nav is untouched, so it shows what the plan
    lists and nothing more (jcanton, 2026-10-20: "nothing extra").

    A no-op for a listed view, whose fields were never blanked.
    """
    return links.model_copy(update={field: getattr(base, field) for field in _FIELDS_OF[view]})


_SHELL = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{#- The policy travels with the page, because half the pages this renders are
    files. A header is the server's to send and `openproj render` has no server:
    the static export is opened over `file://`, mailed as an attachment, kept on a
    memory stick, and it carries the whole plan and every vendored library inside
    it. A `<meta>` is the only way to say anything at all in that copy.

    This is the second lock on a door already shut once. A remote image was
    rewritten into a link at render time so a shaping document could not become a
    tracking pixel aimed at everyone who opens it — one function, one spelling of
    one rule. `img-src` closes that door for every spelling, including the ones
    nobody has thought of, and `default-src 'none'` closes the doors nobody has
    named: no fetch, no websocket, no worker, no object, no frame.

    `'unsafe-inline'` for script and style, and it is worth being honest about
    what that costs: it is most of what CSP is famous for. Every library is
    inlined here by design — no npm, no CDN, no build step — so the alternatives
    are a nonce, which a `file://` copy cannot have because there is no response
    to put it in, or hashes for every block on every page, which is a build step
    by another name. What is left is still the part this application needs: the
    network, which is the one thing every page here is asserted never to touch.

    `frame-ancestors` is deliberately absent: it is ignored in a `<meta>`, and a
    directive that silently does nothing is worse than a missing one, because it
    reads as covered. It is sent as a header instead, where it works. -#}
<meta http-equiv="Content-Security-Policy" content="{{ csp }}">
<title>{{ title }}</title>
<link rel="icon" href="{{ icon }}">
<script>
// The only way in and out of a browser store, for every script on every page.
//
// `localStorage` denied does not answer null — it THROWS, and it throws on the
// property itself before any method is called: a private window, blocked
// cookies, a third-party frame, some enterprise policies. Three of the twelve
// reads and writes in this file were wrapped in a try and nine were bare, and
// the bare one at the top of the table's script took the whole table with it —
// the script died before the first row was drawn, so the page in front of
// everybody was a heading and "17 of 17 shown" over nothing at all.
//
// A remembered width, a remembered measure and a remembered theme are all
// conveniences; the rows are the page. So a read answers with its default and a
// write is allowed to do nothing, and no caller has to remember that. Declared
// in the head, before the first paint, because the theme below is the first
// thing that needs it and a function in a later <script> is not hoisted into an
// earlier one.
//
// One door, opened twice, because the same policy denies both stores. The cycle
// page's receipt is the only thing that had ever reached for the second one, and
// it carried a `try` of its own around the read — the same rule written twice,
// which is the shape of every guard this file has watched go missing from one
// copy. The store arrives as a thunk and not as a value: the throw is on the
// PROPERTY, so `door(sessionStorage)` would raise here, in the head, on every
// page, for the exact reader this exists to protect.
const door = reach => ({
  get(key, fallback = null) {
    try {
      const held = reach().getItem(key);
      return held === null ? fallback : held;
    } catch (e) { return fallback; }
  },
  // The one structured thing this app stores is the table's widths, and
  // `JSON.parse` throws on a half-written or hand-edited entry exactly where the
  // bare read did — so the parse belongs behind the same door as the read. A
  // stored value that is not an object is not a map of widths either.
  map(key) {
    try {
      const held = JSON.parse(reach().getItem(key));
      return held && typeof held === 'object' ? held : {};
    } catch (e) { return {}; }
  },
  // Writing throws too, and for a second reason: Safari's private mode reports a
  // quota of zero, so the first setItem raises QuotaExceededError. A width
  // nobody can save is still a width.
  //
  // It answers whether the value stuck, and that is not for the callers that
  // ignore it — a remembered width, measure or theme is a convenience and a
  // caller that had to check would be a caller that has to have an opinion about
  // a refusal it does not care about. It is for the one caller that does: the
  // unsaved draft is the only thing here that git cannot get back, and a receipt
  // reading "draft saved just now" over a store that threw is this application
  // claiming somebody's writing is somewhere it is not.
  set(key, value) {
    try { reach().setItem(key, value); return true; } catch (e) { return false; }
  },
  forget(key) {
    try { reach().removeItem(key); } catch (e) { /* nothing to forget */ }
  },
});

// What this browser keeps: the theme, the palette, the table's widths, a draft.
const remembered = door(() => localStorage);
// What this TAB keeps, and forgets when it closes: the cycle page's receipt, and
// the view a record page was opened from. Per tab on purpose — a record opened
// in a new tab has no origin rather than the one belonging to the tab beside it.
const forThisTab = door(() => sessionStorage);

// Before the first paint, or the page renders light and then turns dark in front
// of whoever chose dark — which is worse than not having the choice.
// A name nothing else on any page uses: this is the global lexical scope every
// classic script shares, and a second `const` of the same name anywhere on the
// page is a SyntaxError rather than a shadowing — the whole page, not one line.
const storedTheme = remembered.get('openproj:theme');
if (storedTheme) document.documentElement.dataset.theme = storedTheme;
// The palette, chosen the same way and applied in the same breath. Stored empty
// means the app's own colours, which is the absence of the attribute rather than
// a scheme named "default" — the whole stylesheet above is written for a page
// with no `data-scheme` on it, and every rule that answers a scheme is one
// specificity step above it.
const storedScheme = remembered.get('openproj:scheme');
if (storedScheme) document.documentElement.dataset.scheme = storedScheme;
</script>
<style>
/* Inlined, not linked: a linked face is one more thing a CDN, a proxy or a train
   tunnel can take away, tests/test_render.py asserts no page reaches the network,
   and the static export has to work from file:// where a relative font URL
   resolves against whatever directory somebody dropped the page in. One variable
   file covers 100..900, so this is 48 KB for every weight the app uses.

   Inter, Copyright 2016 The Inter Project Authors, https://github.com/rsms/inter
   SIL Open Font License 1.1 — full text in static/inter-LICENSE.txt, and the file
   this is the base64 of is static/inter-latin-wght-normal.woff2, checksummed in
   static/SHA256SUMS. The licence obliges the notice to travel with the font, and
   every one of these pages IS a copy of the font: the bytes are in the data: URI
   below, so a page handed to somebody on a memory stick has redistributed it. The
   notice therefore has to be in the page and not only in the repository. */
@font-face {
  font-family: "Inter var";
  font-style: normal;
  font-weight: 100 900;
  font-display: swap;
  src: url("{{ font }}") format("woff2-variations");
}
/* Three states, not two: an explicit choice stamps data-theme, and the default
   is no stamp at all, where only the media query separates one from the other.
   Every colour is a token so that nothing has its only definition inside a
   block that half the readers never match. */
:root {
  /* Named, not `light dark`: that means "follow the system", so a page stamped
     dark against a light system kept rendering its buttons, scrollbars and date
     pickers light — the parts of the page the stylesheet does not draw. */
  color-scheme: light;
  --font-sans: "Inter var", ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  --font-mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
  --bg: #ffffff; --fg: #14211f; --surface: #ffffff; --surface-2: #f5f8f8;
  /* --line-strong is the only boundary of every drawn input, button and popup,
     so it is a UI boundary and owes 3:1. It was #b4c3c7 — 1.81:1 — which drew a
     text field as a rumour. Measured against --surface-2 and not the page: a
     bordered control sits on the panel tint as often as on white, and #879398
     was 3.15 on the page but 2.95 there — passing the measurement nobody makes
     against the ground the control is actually on. */
  --line: #dce4e5; --line-strong: #859195; --muted: #5a6b70;
  --accent: #0f5c6b; --on-accent: #ffffff;
  --danger: #9a3327; --warn: #8a5308; --ok: #2f7248;
  /* The code palette, for the app's own colours. A scheme derives these from its
     base16 hues (`_CODE_HUES`, `_readable`); this palette has no sixteen to
     derive from, so the eight are written, and they are written rather than
     borrowed from --danger/--warn/--ok because those are three and this needs
     eight distinct enough to tell a keyword from a string at a glance. Measured
     against --surface-2, which is the ground a fence is drawn on: the lowest
     here is the cyan at 4.75 and every one clears AA. */
  --code-comment: var(--muted); --code-operator: var(--fg);
  --code-keyword: #8a3fa0; --code-type: #8a5308; --code-function: #14607f;
  --code-name: #9a3327; --code-number: #a0522d; --code-string: #2f7248;
  --code-escape: #0f7b7b; --code-error: #9a3327;
  /* The em dash that means "no value" is *text*, so it owes 4.5:1 and not the
     3.45 it was first given. Whether a field is empty is a fact, not a hint. */
  --empty: #5f7176; --focus: #0f5c6b;
  /* Five tokens per status, not one. Fill, ink and line draw *shapes* — a graph
     node, a timeline bar. Soft and text draw *chips* — the pill in a table cell,
     which needs a ground light enough to sit inside a row of running text.
     The six fills are a *luminance ladder*, not six hues at one lightness:
     hue is the channel a dichromat loses, and on the graph and the timeline the
     fill used to be the only channel there was. Work gets more solid as it
     advances — done is furthest from the page, parked is nearest — so the order
     survives every kind of colour vision.
     THE LADDER WAS RE-CUT FOR A SIXTH RUNG, and that is the part of this change
     nobody asked for and everybody will see. `thinking` could not be INSERTED
     into it: the four gaps that shipped were 1.280, 1.296, 1.313 and 1.416, and
     splitting even the widest of them leaves two of 1.190 — nearer the 1.11 that
     collapsed the old flat palette into one colour than the 1.27 that worked.
     Nor could a rung be APPENDED: the band is pinned at both ends, by `shelved`
     sitting 1.27 from the page above it and by `done` owing its own ink 4.5:1
     below it, and it spans 3.085 where six rungs at the old 1.27 floor need
     3.304. So the two END colours are exactly as they shipped and the three
     between them were re-spaced — same hue, same chroma, lightness only, scaled
     in linear light so the hue is arithmetically unchanged. Six rungs, five gaps:
     1.2527 is the most this band holds and 1.2520 is what the hexes measure after
     rounding to eight bits. `tests/test_render.py` carries that measurement and
     the floor it sets; see its docstring for why 1.25 is the honest number.
     This theme used to run the ladder the other way, with white ink on every
     fill. White ink is what forced it: an ink that light drags every fill down
     the luminance scale to carry it, and a low-luminance amber is brown while a
     low-luminance green is nearly black. So the light theme now inverts exactly
     as the dark one already did — a tint, dark ink on it, and the value that
     used to BE the fill demoted to its border. --st-X-line is that border, and
     it is not decoration: the faintest fill is 1.27:1 against a white page, so
     the border is the only thing making a pale bar a shape, and it is the token
     that owes the 3:1 a drawn boundary owes. Each one is version 2's fill,
     already measured against this page.
     --st-X-ink is one value on all six here, because a ladder of tints has one
     ink that reads on every rung. Five tokens are kept rather than collapsed to
     one: a status added later may sit somewhere that needs its own.
     `thinking` is a teal because it is the teal it already wore — the hill ball
     and the hill's hover chip painted it `var(--accent)` for as long as it was a
     note's word and not a status, and two hand-written rules further down this
     file said so. This is that colour given a rung of its own, which is what
     lets those two rules go: a word drawn in the interface accent on one page
     and in a status hue on the next is one word with two colours. It is a
     DIFFERENT value from --accent (#0f5c6b) on purpose, near it in hue and far
     from it in lightness, so that a chip is never the same paint as a link. */
  --st-thinking: #a1d6e3; --st-thinking-ink: #101416; --st-thinking-line: #1c8da3;
  --st-thinking-soft: #e9f2f4; --st-thinking-text: #135d66;
  --st-shaping: #bfb2d8; --st-shaping-ink: #101416; --st-shaping-line: #7e61c2;
  --st-shaping-soft: #efedf5; --st-shaping-text: #5e3eaa;
  --st-ready: #7ba8d9; --st-ready-ink: #101416; --st-ready-line: #275e92;
  --st-ready-soft: #ecf1f6; --st-ready-text: #22578a;
  --st-in_progress: #d67c07; --st-in_progress-ink: #101416; --st-in_progress-line: #603a04;
  --st-in_progress-soft: #f7f2eb; --st-in_progress-text: #734f1b;
  --st-done: #2b925e; --st-done-ink: #101416; --st-done-line: #0d311f;
  --st-done-soft: #ecf6f1; --st-done-text: #18633d;
  /* #8a979f, the faintest rung's old fill, is 2.9966 against the page. Nudged
     one step rather than rounded up to the 3.00 it was written down as: the
     border of the palest shape on the page is the last place to spend a
     rounding error. */
  --st-shelved: #e1e5e9; --st-shelved-ink: #101416; --st-shelved-line: #88959d;
  --st-shelved-soft: #eff2f3; --st-shelved-text: #495760;
  /* Kind is drawn in ink, never in hue: two colour languages on one row and
     neither one is read. The hairline is the same boundary every input has —
     written as a reference rather than a second copy of the value, because the
     copy is how a boundary token gets fixed in one place and not the other. */
  --kind-ink: var(--muted); --kind-line: var(--line-strong);
  --sev-blocker: #9a3327; --sev-blocker-soft: #f9e9e6;
  --sev-warn: #8a5308; --sev-warn-soft: #f8eedc;
  /* This laptop's own openproj, in the corner of every page it serves: a hue
     no status, severity or kind uses, because what it says is which server you
     are writing to and not anything about a record. */
  --local: #1d5a85; --local-soft: #e2eef7;
  /* Where a dragged row would land. Its own token and not `--st-done-soft`,
     which is the same kind of pale green: a status ground borrowed to mean
     something that is not a status is a colour that means two things, and the
     ladder is the one palette on this page that is load-bearing. Green because
     the edge drawn on it is `--ok`, which is the only thing on the page that
     already means "this will work" — and because the two other grounds a row
     can take during a move are the panel tint and the severity fills, neither of
     which may be mistaken for it. */
  --drop: #e2f2e8;
  /* The ground a cycle runs over on the timeline. It was --surface-2, which is
     1.07:1 against the page — a band nobody could see, keyed in the legend by a
     different token again. One token, 1.50:1 against the page in both themes,
     and still light enough to carry an accent-coloured cycle number at 5:1. */
  /* Priority, as five rungs of one ladder — jcanton, 2026-08-20: "lows in green,
     med in yellow, highs in red, darker lighter shades for very low/very high".
     Drawn as signal bars beside the border thickness the graph already uses, so
     the same fact is said twice: colour AND count, which is the bargain status
     already makes with its fill and its glyph. Two channels because one of them
     fails for somebody — thickness is hard to judge without a neighbour to
     compare against, and colour is hard for eight percent of men.
     Related to --ok/--warn/--danger and not equal to them: those three say
     good, careful and broken, and a very-low-priority task is none of those. */
  --pri-very-low: #2f7248; --pri-low: #5d9a4e; --pri-medium: #b07d10;
  --pri-high: #c0532f; --pri-very-high: #9a3327;
  /* The ground under a cell that is waiting on something. Its own token and not
     `--sev-blocker-soft`, which is what a validation blocker wears: those two
     are different facts and a reader who learns one tint for both has learned
     that the plan is broken every time somebody is waiting for a colleague.
     Amber rather than red for the same reason — being blocked is normal. */
  --waiting: #fdf0dd;
  --band: #c3d6de;
  /* The second tint, worn by the cycle beside this one on the timeline and in
     the calendar's grid. Two tints of ONE ink and not two hues: hue is the
     channel a dichromat loses, which is why the status fills are a luminance
     ladder rather than five colours, and fifteen cycles in fifteen colours is
     that same mistake at fifteen times the size. The only question a reader
     asks of two bands running up against each other is whether they are one
     thing or two, and a second tint answers exactly that and nothing more.

     **Further off the page's ground than `--band`, and it used to be nearer.**
     The cool-down is `--line` at 50% over the band it sits in, and `--line` is
     between the page and `--band` in every theme here — so an alternate tint on
     the ground side walks towards the cool-down and takes it with it. Measured:
     at #d3e2e8 the cool-down over an odd cycle was dE 2.12 and dL* 0.56, which
     is below the just-noticeable difference, so half the cycles on the chart had
     no cool-down at all. There is no room on that side either way: `--band` is
     already 1.50 against a white page and the floor for "there is a band here"
     is 1.45, so a lighter tint is not a band. This value is dE 3.53 from
     `--band` and gives the cool-down dE 5.74 over it — more than it gets over
     `--band` itself. What bounds it the other way is the cycle number, which is
     10px `--accent` text on this tint: 4.64:1, and 4.5 is the floor.

     **Three separations are wanted and only two are available, so say which two
     were bought.** The band, its cool-down, the alternate band and ITS cool-down
     are four tones strung along one lightness axis, and a search over every tint
     of this ink that keeps the cycle number at 4.5:1 tops out at dL* 1.72 in the
     light theme and 0.91 in the dark for the worst of the four gaps — under the
     JND whichever tint is chosen. So the two that are bought are the ones the
     tint exists for: a cycle against its neighbour, and a cool-down against the
     band it is inside. The one left over is one cycle's cool-down against the
     NEXT cycle's band, and that junction is the one place on the chart that
     already has a mark on it — the dashed `.cycle-rule`, held at 3:1 against the
     page, with the cycle number starting just after it. */
  --band-alt: #b7ced8;
  /* The edge on the day a cycle opens and the day it closes. A band one tint
     away from its neighbour is not a boundary on a monochrome screen, and the
     two dates that are facts rather than tints deserve a channel that survives
     one. */
  --band-edge: #7ea3b0;
  /* Where the pointer is, on a table wide enough to lose your place in.
     **Translucent, and that is the whole design.** Every other tint here is an
     opaque colour because it is the cell's ground and stands for something — a
     blocker, a waiting dependency, a row that can take the one in your hand.
     This one stands for nothing about the record at all; it says only "your
     pointer is here", and it has to be able to say that over any of the others
     without taking their meaning away. So it is a wash rather than a ground, it
     is the ONE token defined once instead of four times, and the reason it can
     be is exactly that: a wash over the theme's own ground is right in every
     theme by construction, where an opaque value would need one per block.
     Derived from `--accent`, so a base16 scheme that redefines the accent moves
     this with it — custom properties substitute at use, not here.
     9%: enough to follow at a glance across fourteen columns, light enough that
     the chips and the severity grounds under it read unchanged. */
  --row-hover: color-mix(in srgb, var(--accent) 9%, transparent);
  /* The words a review comment is on: the same kind of wash, a little stronger,
     so a highlight reads over a hovered row and in every theme. */
  --comment-mark: color-mix(in srgb, var(--accent) 22%, transparent);
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --bg: #11181b; --fg: #dde6e7; --surface: #171f22; --surface-2: #1c262a;
    --line: #263336; --line-strong: #61767c; --muted: #93a6aa;
    --accent: #5cb9ca; --on-accent: #0b1214;
    --danger: #e0796a; --warn: #d9a557; --ok: #6fc095;
  --code-comment: var(--muted); --code-operator: var(--fg);
  --code-keyword: #c99ae0; --code-type: #d9a557; --code-function: #6fb7d8;
  --code-name: #e0796a; --code-number: #e0a878; --code-string: #6fc095;
  --code-escape: #63c7c7; --code-error: #e0796a;
    --empty: #84969c; --focus: #5cb9ca;
    /* The same ladder, climbed the other way: parked is the darkest rung here
       and done the lightest, so a shape is always the *more* solid the further
       the work has got. This theme was already tints under dark ink, which is
       what the light one has now been rebuilt to be.
       Re-cut for the sixth rung like the light one, and for a different reason.
       This band spans 4.748 and six rungs fit in it comfortably, but they do not
       fit BY INSERTION either: the widest gap that shipped was 1.541, which
       splits into two of 1.241. The floor is the whole point of the ladder, so
       the three interior rungs moved rather than the floor — same hues, lightness
       only — and the five gaps are now 1.365, 1.372, 1.361, 1.293 and 1.442.
       Neither end moved: `shelved` is pinned by owing this page 3:1 and `done` is
       the lightest a fill gets. `thinking` sits one rung in from `shelved` and is
       lifted a little off the even cut, because on the even cut #101416 reads
       4.57 on it and 4.5 is a floor to clear rather than to graze. It costs the
       gap above it, 1.361 down to 1.293, and pays the gap below, 1.361 up to
       1.442 — both still clear of 1.25, and the ink now reads 4.81.
       --st-X-line here is not the fill's own value. It could have been — every
       fill already clears 3.23:1 against this ground, so nothing needs the
       border for separation. But the graph draws PRIORITY as border *width*,
       and a border the colour of the box it surrounds is a width nobody can
       read: high and low priority would differ only by the size of the node.
       So each border is the contrast midpoint between its own fill and the
       page — the same ratio either side, which is the most an edge can be worth
       when it has to read against both. `shelved` gets 1.79 and 1.81 because
       its fill is only 3.23 from the ground and there is no more room there, and
       `thinking` gets 2.15 and 2.17 for the same reason one rung up.
       --st-shelved-ink stays white. The brief that inverted the light theme
       said this one clears 6.03:1 on #101416 and could join the others; it is
       3.34:1, and this ink is the node's label and the bar's glyph, which is
       text and owes 4.5. Lifting the fill instead would put it 1.07 from its
       neighbour and collapse the bottom of the ladder — and that neighbour is
       `thinking` now, not `shaping`, which is the one thing the sixth rung
       changed about this paragraph. */
    --st-thinking: #448c99; --st-thinking-ink: #101416; --st-thinking-line: #26555d;
    --st-thinking-soft: #182e33; --st-thinking-text: #60becd;
    --st-shaping: #a286e3; --st-shaping-ink: #101416; --st-shaping-line: #5e4d86;
    --st-shaping-soft: #262034; --st-shaping-text: #b09fd8;
    --st-ready: #80b4e7; --st-ready-ink: #101416; --st-ready-line: #456381;
    --st-ready-soft: #1d2a38; --st-ready-text: #87b3dd;
    --st-in_progress: #fbc376; --st-in_progress-ink: #101416; --st-in_progress-line: #84653b;
    --st-in_progress-soft: #3b2d19; --st-in_progress-text: #daaf74;
    --st-done: #d7f4e6; --st-done-ink: #101416; --st-done-line: #6a7972;
    --st-done-soft: #1d372b; --st-done-text: #5cce97;
    --st-shelved: #5e6a73; --st-shelved-ink: #ffffff; --st-shelved-line: #3c4449;
    --st-shelved-soft: #242b30; --st-shelved-text: #a6b1ba;
    --sev-blocker: #e0796a; --sev-blocker-soft: #2b1b17;
    --sev-warn: #d9a557; --sev-warn-soft: #332409;
    --local: #7db4dc; --local-soft: #13263a;
    --drop: #1e3a2b;
    --pri-very-low: #6fc095; --pri-low: #8fc772; --pri-medium: #d9a557;
    --pri-high: #e08a5a; --pri-very-high: #e0796a;
    --waiting: #34291a;
    --band: #2a3941;
    /* Lighter than `--band` here and darker than it in the light theme: in both,
       the alternate tint is the one standing FURTHER off the page's own ground,
       for the reason written beside the light theme's copy — `--line` lies
       between the page and `--band`, so the ground side is where the cool-down
       goes. #223037 put it there: dE 2.26 and dL* 0.80, which is no cool-down.
       dE 3.99 from `--band` here, dE 4.02 for the cool-down over it, and the
       cycle number is 4.61:1 on it. */
    --band-alt: #30424b;
    --band-edge: #5d7a85;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg: #11181b; --fg: #dde6e7; --surface: #171f22; --surface-2: #1c262a;
  --line: #263336; --line-strong: #61767c; --muted: #93a6aa;
  --accent: #5cb9ca; --on-accent: #0b1214;
  --danger: #e0796a; --warn: #d9a557; --ok: #6fc095;
  --code-comment: var(--muted); --code-operator: var(--fg);
  --code-keyword: #c99ae0; --code-type: #d9a557; --code-function: #6fb7d8;
  --code-name: #e0796a; --code-number: #e0a878; --code-string: #6fc095;
  --code-escape: #63c7c7; --code-error: #e0796a;
  --empty: #84969c; --focus: #5cb9ca;
  --st-thinking: #448c99; --st-thinking-ink: #101416; --st-thinking-line: #26555d;
  --st-thinking-soft: #182e33; --st-thinking-text: #60becd;
  --st-shaping: #a286e3; --st-shaping-ink: #101416; --st-shaping-line: #5e4d86;
  --st-shaping-soft: #262034; --st-shaping-text: #b09fd8;
  --st-ready: #80b4e7; --st-ready-ink: #101416; --st-ready-line: #456381;
  --st-ready-soft: #1d2a38; --st-ready-text: #87b3dd;
  --st-in_progress: #fbc376; --st-in_progress-ink: #101416; --st-in_progress-line: #84653b;
  --st-in_progress-soft: #3b2d19; --st-in_progress-text: #daaf74;
  --st-done: #d7f4e6; --st-done-ink: #101416; --st-done-line: #6a7972;
  --st-done-soft: #1d372b; --st-done-text: #5cce97;
  --st-shelved: #5e6a73; --st-shelved-ink: #ffffff; --st-shelved-line: #3c4449;
  --st-shelved-soft: #242b30; --st-shelved-text: #a6b1ba;
  --sev-blocker: #e0796a; --sev-blocker-soft: #2b1b17;
  --sev-warn: #d9a557; --sev-warn-soft: #332409;
  --local: #7db4dc; --local-soft: #13263a;
  --drop: #1e3a2b;
  --band: #2a3941;
  /* The same two values as the media query above, and they have to be: a reader
     who never touches the toggle matches only that block, and a reader who has
     chosen dark matches only this one. */
  --band-alt: #30424b;
  --band-edge: #5d7a85;
  --pri-very-low: #6fc095; --pri-low: #8fc772; --pri-medium: #d9a557;
  --pri-high: #e08a5a; --pri-very-high: #e0796a;
  --waiting: #34291a;
}
{{ schemes }}
/* WHAT SIXTEEN COLOURS BECOME.
   ------------------------------------------------------------------------
   One derivation for every scheme, which is the whole point: a base16 palette
   is sixteen values and this app draws with fifty-five, so the other thirty-nine
   are made here, once, out of those sixteen. Twenty palettes and one mapping,
   not twenty palettes and twenty mappings — and a scheme added later is sixteen
   numbers in `themes.py` and nothing else.

   `color-mix` is what makes that possible. A chip needs a soft ground under
   coloured text, a node needs a fill pale enough to read a title on, and none of
   those exist in a palette meant for a terminal — but all of them are the hue
   and the background in some proportion. Mixed in oklab and not in sRGB, where
   a yellow mixed toward a dark background goes through a muddy green.

   Specificity: this is (0,2,0), the same as `:root[data-theme="dark"]` above it,
   so it wins by coming after. That is deliberate and it is why this block is
   here rather than beside the other palettes.

   The three values a palette cannot be trusted to place — the ink, the secondary
   ink and the link colour — are chosen per palette by contrast and written into
   the block above (see `_chosen`). Everything below is the same arithmetic for
   all of them. */
:root[data-scheme] {
  --bg: var(--base00);
  --surface: var(--base00);
  --surface-2: var(--base01);
  --line: var(--base02);
  --line-strong: var(--base03);
  --on-accent: var(--base00);
  --danger: var(--base08);
  /* base09, the orange, and not base0A: a warning is read as text on the page,
     and a yellow on a light ground is the one hue in the format that reliably
     is not. */
  --warn: var(--base09);
  --ok: var(--base0B);
  --empty: var(--muted);
  --focus: var(--accent);
  --sev-blocker: var(--base08);
  --sev-blocker-soft: color-mix(in oklab, var(--base08) 14%, var(--bg));
  --sev-warn: var(--base09);
  --sev-warn-soft: color-mix(in oklab, var(--base09) 14%, var(--bg));
  --local: var(--base0D);
  --local-soft: color-mix(in oklab, var(--base0D) 14%, var(--bg));
  --drop: color-mix(in oklab, var(--base0B) 18%, var(--bg));
  --band: color-mix(in oklab, var(--base0C) 30%, var(--bg));
  /* One ink, three strengths. Derived from the same base0C the band is, so a
     scheme that moves the band moves its neighbour and its edge with it — three
     hand-picked values here would be three that can disagree with each other in
     twenty palettes at once.

     42% and not the 18% it was, for the reason the two literal themes give: the
     cool-down is `--line` at 50% over the band, and 18% is on the page's side of
     30% — the side `--line` is on — so an odd cycle's cool-down collapsed into
     its band in every scheme at once. Above `--band` and well under the edge's
     65%, so the three strengths stay in the order they are named in. */
  --band-alt: color-mix(in oklab, var(--base0C) 42%, var(--bg));
  --band-edge: color-mix(in oklab, var(--base0C) 65%, var(--bg));
  --waiting: color-mix(in oklab, var(--base09) 18%, var(--bg));
  /* The ladder the meter counts: green, green-yellow, yellow, orange, red. `low`
     is a mix because the format has no slot between green and yellow, and five
     rungs drawn in four hues is a rung nobody can name. */
  --pri-very-low: var(--base0B);
  --pri-low: color-mix(in oklab, var(--base0B) 55%, var(--base0A));
  --pri-medium: var(--base0A);
  --pri-high: var(--base09);
  --pri-very-high: var(--base08);
}
/* A status is a hue, and each one arrives four times: the fill a node or a bar
   is drawn with, the border round it, the soft ground a chip sits on, and the
   ink the chip's word is written in.

   The fill is a TINT and not the hue itself. A saturated red bar wants white
   text and a saturated yellow one wants black, so a single ink token cannot
   serve both — mixed halfway into the background, every fill keeps the ground's
   polarity and the page's own foreground reads on all five. */
{% for status, slot in status_slots %}
:root[data-scheme] {
  --st-{{ status }}: color-mix(in oklab, var(--{{ slot }}) 32%, var(--bg));
  --st-{{ status }}-ink: var(--fg);
  --st-{{ status }}-line: var(--{{ slot }});
  --st-{{ status }}-soft: color-mix(in oklab, var(--{{ slot }}) 16%, var(--bg));
  --st-{{ status }}-text: color-mix(in oklab, var(--{{ slot }}) 38%, var(--fg));
}
{%- endfor %}

/* cv05 gives the l a tail, so l/1/I are three shapes in a login; ss03 fixes the
   spacing of the curly quotes and slashes that PR refs and paths are full of. */
/* A column, so the footer sits at the bottom of the WINDOW on a page too short
   to reach it and at the bottom of the CONTENT on a page that is not. jcanton,
   2026-08-25: the People page has no footer at the foot of the window at all and
   "the timeline page which is shorter vertically, moves it upwards instead of
   having it fixed at the bottom".

   `min-height` and never `height`: a fixed height would make every long page
   overflow its own body, which is the scrollbar this whole line of work has been
   about. `100dvh` because a phone's toolbars come and go and `100vh` is the tall
   reading, which puts the footer under them.

   The fill is `#main`'s `flex: 1 0 auto` below, not a margin on the footer: a
   `margin-top: auto` would push the footer down and leave `<main>` measuring
   whatever its content happens to be, and `--room` is computed from the space
   below the box it fills. Growing MAIN keeps that arithmetic about the same box
   the reader sees. */
body { font-family: var(--font-sans); font-size: 14px; line-height: 1.5;
       font-feature-settings: "cv05" 1, "ss03" 1;
       margin: 0; padding: 1rem 1.25rem 3rem;
       min-height: 100dvh; box-sizing: border-box;
       display: flex; flex-direction: column;
       background: var(--bg); color: var(--fg); }
/* `min-height: 0` beside the grow, because a flex item's automatic minimum is
   its content: without it a page whose main is taller than the window refuses to
   shrink and the two rules fight, which is a scrollbar of its own. */
#main { flex: 1 0 auto; min-height: 0; }
/* Wraps, because the corner grew a third control and a nav that cannot wrap is a
   nav that pushes the whole page sideways instead: at 500px the row came out
   587px wide and every page under it scrolled horizontally. */
nav { display: flex; flex-wrap: wrap; gap: .35rem 1rem; margin-bottom: 1rem;
      font-size: 13px; align-items: center; }
/* The nav and the footer are two bars of one surface, edge to edge, so the page
   reads as a frame with the plan inside it and the mark reads as part of the
   app rather than as one more word in the row (jcanton, 2026-11-24, choosing
   between three drawings of it: "A but thinner"). Full width by giving back the
   body's own padding as negative margin and taking it again inside, so the first
   glyph of each bar still sits on the content's left edge. No top margin and no
   stripe: the background is what separates it, and height is what this row is
   short of. */
body > nav { margin: -1rem -1.25rem 1rem; padding: .3rem 1.25rem;
             background: var(--surface-2); border-bottom: 1px solid var(--line); }
nav a.planmark, nav a.planmark:visited { font-size: 14px; }
/* The plan's mark and name, in the ink of the page rather than a link's: the
   accent means "here" in this row, and this is the plan, not a view of it.
   `nav a.planmark` to outrank `nav a, nav a:visited` below, (0,1,2) and (0,2,2)
   against (0,0,2) and (0,1,2). The name folds away on a phone (see the 40rem
   block) and the mark stays, which is the half that tells two plans apart. */
nav a.planmark, nav a.planmark:visited {
  display: inline-flex; align-items: center; gap: .4rem;
  font-weight: 600; color: var(--fg); text-decoration: none;
}
nav a.planmark:hover .planname { text-decoration: underline; }
.planmark-icon { width: 16px; height: 16px; flex: none; }
.navsep { align-self: stretch; width: 1px; background: var(--line-strong); }
/* Every link, not only the nav. The browser's default blue and its visited
   purple are both close to unreadable on a dark ground, and a link is the most
   clicked thing on every one of these pages. */
a, a:visited { color: var(--accent); }
/* The nav is the one row on the app where every word is already a link, so the
   accent buys nothing there — six accent words said "six links" and left the one
   you are standing on no colour to be. Underlined and in --muted they still read
   as links (5.57:1 on the light page, 7.07:1 on the dark one: text contrast, not
   a hint), and the accent is freed to mean "here".

   `nav a:visited` and not `nav a` alone. The rule above is `a, a:visited`, and
   `a:visited` weighs (0,1,1) against a bare `nav a`'s (0,0,2) — so every nav link
   a reader had already clicked would have stayed in the accent while the rest
   went muted, which is a highlight that means "visited". */
nav a, nav a:visited { color: var(--muted); }
/* The letter a link answers to while `g` is armed, centred above it */
nav a, #buildhelp a { position: relative; }
.gohint { position: absolute; left: 50%; top: -.55rem; transform: translateX(-50%);
  font: 700 .72rem/1 var(--font-mono); padding: .18rem .32rem; border-radius: 4px;
  background: var(--accent); color: var(--on-accent); pointer-events: none; z-index: 50; }
#build .gohint { top: auto; bottom: 1.3rem; }
/* A button that reads as one more word on the footer's row, like the links beside
   it. `#keysbutton` is (1,0,0) and outranks the shared `button` and `button:hover`
   at (0,0,1) and (0,1,1), which would otherwise give it a border and a ground. */
#keysbutton { background: none; border: 0; padding: 0; font: inherit; line-height: inherit;
  color: inherit; cursor: pointer; }
#keysbutton:hover { color: var(--accent); text-decoration: underline; }
/* No keyboard, no shortcuts: the span and not the button, so its dot goes too */
@media (pointer: coarse) { #buildkeys { display: none; } }
#keysheet { max-width: min(36rem, calc(100vw - 2rem)); max-height: calc(100vh - 4rem);
  padding: 1rem 1.25rem; color: var(--fg); background: var(--surface);
  border: 1px solid var(--line-strong); border-radius: 8px; }
#keysheet::backdrop { background: rgb(0 0 0 / .35); }
#keysheet .keyhead { display: flex; align-items: center; justify-content: space-between;
  gap: 1rem; margin: 0 0 .5rem; }
#keysheet h2 { margin: 0; font-size: 1.1rem; }
#keysheet h3 { margin: .9rem 0 .3rem; font-size: .8rem; color: var(--muted);
  text-transform: uppercase; letter-spacing: .04em; }
#keysheet dl { display: grid; grid-template-columns: max-content 1fr; gap: .3rem 1rem;
  margin: 0; }
/* The record page's bare `dt` (styles.py) is uppercase field-label type; at
   (1,0,1) this outranks it, so the four properties it sets are set back here */
#keysheet dt { white-space: nowrap; color: var(--muted); text-transform: none;
  letter-spacing: normal; font-size: inherit; padding-top: 0; }
#keysheet dd { margin: 0; }
#keysheet kbd { font: .8rem/1 var(--font-mono); padding: .15rem .35rem; color: var(--fg);
  border: 1px solid var(--line-strong); border-bottom-width: 2px; border-radius: 4px; }
#keysheet .keyswitch { margin-top: 1.25rem; }
/* Where you are: weight, colour and a box, all three. Colour alone is not a
   signal this app accepts anywhere else — the status ladder is a luminance ramp
   and a glyph for the same reason — and the nav is the one component every page
   carries.
   Quiet on purpose. --surface-2 is 1.07:1 against the light page and 1.16:1
   against the dark one, so the ground is a whisper and the accent hairline is
   what makes it a box; a filled --accent chip across the top of every page would
   be the loudest thing on a screen full of data. 13px of chrome, not a tab bar.
   Drawn from the attribute a screen reader reads, so the two cannot disagree:
   there is no `.current` class to fall out of step with it.
   The `:visited` twin is not decoration either — it is (0,2,2) against
   `nav a:visited`'s (0,1,2), which settles the fight by weight instead of by
   which rule happens to be written last.
   The padding does not make the row taller. Measured in Chrome, not reasoned
   about: with no vertical padding the box is 21.5px against a sibling's 19.5,
   and the theme toggle is a 22px circle and the tallest thing in the row. At
   .1rem the box was 24.7 and would have set the row's height itself. Giving a
   row of space back at the heading and taking it again here
   would be the change undoing itself, so a test measures this too.
   The footer's Help link wears the same mark on the Help page, which left the
   nav for the footer and took its you-are-here with it. One rule and not a copy
   of it, because two copies of a mark are two marks that drift. In the footer it
   is fighting `#build a, #build a:visited`, (1,0,1) and (1,1,1), and
   `#build a:hover`, (1,1,1), which underlines. It is written above all three, so
   every tie goes to them on order, and it wins each on weight instead: (1,1,1)
   and the `:visited` twin at (1,2,1) against the first two, and the `:hover`
   twin at (1,2,1) against the third. The `:hover` twin is not redundant beside
   the `:visited` one, however surely a link to the page you are on is visited.
   A browser takes only colours from a rule matched through `:visited`, so that
   a reader's history cannot be read back out of the layout, and it decides every
   other property as though the link were unvisited. So the `:visited` twin
   carries the accent and nothing else, and without the `:hover` twin the Help
   page's own Help link was underlined under the pointer, visited or not —
   measured in Chrome with a trusted hover, while `tests/cascade.py`, which then
   let `:visited` reach every property, said it was not. The nav has no twin of
   this kind because it has no hover rule to fight: nothing styles a hovered nav
   link. The link sits inside a `<span>` in the footer — see the template — so
   it is an inline box there and not a flex item, and the padding widens the
   mark without making the row taller: measured in Chrome, the footer is 26.3px
   on the Help page and on the Table alike, where as a flex item it was 31.5. */
nav a[aria-current="page"], nav a[aria-current="page"]:visited,
#build a[aria-current="page"], #build a[aria-current="page"]:visited,
#build a[aria-current="page"]:hover {
  color: var(--accent); font-weight: 600; text-decoration: none;
  background: var(--surface-2); border: 1px solid var(--accent);
  border-radius: 3px; padding: 0 .45rem; }
/* The page's own name. Four of the six pages had no heading at all, which leaves
   a screen reader with nothing to say the page IS and a skip link with nowhere
   to land. Sized down from the browser's 2em: these are dense pages and the
   heading is a signpost, not a banner. */
h1 { font-size: 1.35rem; margin: .2rem 0 .6rem; }
/* The first stop in the tab order, drawn only once it is reached. Between the
   nav and the content of the table page sit fourteen sort buttons and ten
   dropdowns, and walking them on every visit is what a skip link exists to
   spare. `<main>` carries no tabindex: following a fragment moves the sequential
   focus starting point to the target on its own, and a tabindex there would put
   `main` in the focus-ring rule below — a 2px outline round the whole page. */
.skip { position: absolute; left: .5rem; top: -3rem; z-index: 50;
        background: var(--surface); color: var(--fg); font-size: 13px;
        border: 1px solid var(--line-strong); border-radius: 3px;
        padding: .35rem .6rem; text-decoration: none; }
.skip:focus { top: .5rem; }
/* Announced, not drawn. `display: none` and `visibility: hidden` both take an
   element out of the accessibility tree, so a live region that must stay
   readable to a screen reader and invisible to everybody else is clipped.

   Every nav view's heading wears this — each was the single word already
   sitting in the nav two rows above it. The nav now says which page
   you are on in the item it lights, so on screen that heading was a row of space
   spent saying nothing new. It stays in the document because a page with no
   top-level heading cannot be announced by name, cannot be found in a heading
   list, and leaves the skip link nowhere to land — the fix round six made, which
   this must not undo.

   A heading that names what you are looking at rather than which route you are on
   is not clipped and is not here: a record's own title, a cycle's number, the
   listing of the whole plan, and the create form, whose nav item does not exist
   and whose heading is therefore the only thing on it that says what it makes.

   Nothing in this comment quotes a heading or a control by its exact words. The
   stylesheet is inlined into every page, so a phrase written here is a phrase in
   the served bytes of all eight of them, and two tests that search a page for the
   copy of a control it must not offer found it in this block instead. */
/* The scheme picker, sized to the corner it stands in rather than to the control
   bars: it is the only select on the page that is not a filter, and at the
   filters' size it read as one more thing to answer. */
#who select { font-size: 12px; padding: .1rem 1.4rem .1rem .4rem;
              background-position: right .3rem center; }
/* The scheme picker's face is a `.rungpick`, which has no box of its own because
   on a status it is a chip. (0,2,0) here puts back the select's box it replaced,
   over `.rungpick` and `.rungpick:hover` (both at most (0,2,0), earlier). */
.schemepick .rungpick { font-size: 12px; line-height: 1.4; padding: .1rem .4rem;
                        border: 1px solid var(--line-strong); border-radius: 3px;
                        background: var(--surface); white-space: nowrap; }
.schemepick .rungpick:hover { border-color: var(--accent); color: var(--accent);
                              background: var(--surface); }
.rungpop[data-vocab="scheme"] { font-size: 12px; }
/* Every label stacked unseen in one cell under the chosen one, so the face is
   the longest label's width whichever is chosen, and so is the list
   (`rungPlace` sizes it from the button). jcanton, 2026-12-09: "the width of
   the menu changes depending on the selected scheme, let's fix it to the
   widest". */
.schemeface { display: inline-grid; }
.schemeface > * { grid-area: 1 / 1; }
.schemeface > [aria-hidden] { visibility: hidden; }
.sr-only { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0;
           overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0; }
/* The right end of the nav, as one group rather than two things each pushing
   themselves over. The toggle asked for `margin-left: auto` on its own and was
   the only thing out there; with the identity beside it, two auto margins split
   the free space and put the pair in the middle of the row. */
/* And the corner itself wraps and gives: three controls at their natural widths
   are wider than a phone, and the picker is the one with room to lose — a
   `<select>` is as wide as its longest option, which here is a scheme nobody has
   chosen. */
.corner { margin-left: auto; display: flex; flex-wrap: wrap; align-items: center;
          gap: .4rem .6rem; min-width: 0; }
/* The build row, and its separators. A flex row so the phone rule below — which
   moves the corner in here — is the same layout with a different gap rather than
   a second one, and so the whitespace between the items is a whitespace-only
   text node in a flex container, which is not a flex item and draws nothing.

   The dot is `::before` on every item but the first, which is what makes it
   disappear along with whatever it was separating: `#planhead` is filled by the
   health poll and is empty until it answers, `:empty` takes it out of the flow,
   and a rule that matched siblings by position would then draw a dot with
   nothing on either side of it. `.corner` is excluded because it is a group of
   controls the phone rule parks here and not a fact about the build. */
/* A mermaid block, in the two states it has. Before the bundle arrives — and for
   ever if it never does — the element is showing the diagram's source, and it is
   drawn as the code block it would otherwise have been, so a reader gets the same
   thing the static export gives them rather than a bare wall of text that looks
   like a rendering fault. Mermaid stamps `data-processed` on the element it has
   drawn into, which is what switches the box off.

   In the shell and not in a page's own sheet, because a fence can be in any
   document this app draws: a record's body, the preview beside it, a deck slide,
   and the Help page. Written once, where every one of them already is. */
pre.mermaid { background: var(--surface-2); padding: .6rem .7rem; border-radius: 3px;
              overflow-x: auto; margin: 0 0 1rem; }
pre.mermaid[data-processed] { background: none; padding: 0; overflow-x: auto;
                              text-align: center; }
/* No `max-width` rule here, and that is a measurement rather than an oversight.
   The obvious one — `svg { max-width: 100% !important }`, to outrank mermaid's
   own inline style — was written, and then removed when taking it away changed
   nothing: mermaid's `useMaxWidth` default writes `max-width: <computed>px` and
   `width: 100%` onto the `<svg>`, so a drawing laid out at 716px comes out 460 in
   a 460px column on its own. A rule that does nothing is a rule the next person
   has to work out the purpose of.

   `overflow-x` above is what is left, and it is for the case mermaid does not
   cover: a diagram type that turns `useMaxWidth` off draws at its own size, and
   then the box scrolls rather than the page. */
pre.mermaid[data-processed] svg { height: auto; }
/* What a failed load leaves behind, so raw mermaid source is not mistaken for the
   page working. Drawn by the loader, which is the only thing that knows. */
.mermaidwhy { color: var(--muted); font-size: 12px; margin: -.7rem 0 1rem; }
/* What is running, at the foot of every page. Muted and small because it is
   reference rather than news: nobody reads it until something behaves oddly, and
   then it is the first thing they ask for.

   Here and not in `_DETAIL_STYLE`, where everything below the first line used to
   live. That sheet is loaded by the record, create, cycle, cycles, help and deck
   pages and by no others — so the footer was 11px muted mono under a hairline on
   half the app and 14px sans with accent-coloured links, hard against the
   content, on the other half. It went unnoticed for as long as the long pages
   scrolled their footer out of sight; giving every page a footer that stays put
   put the two versions on screen side by side.

   **One line tall, and the padding is what decides that.** It was
   `1.4rem 1rem 1rem` — 56px, a third of it blank — which reads as a band rather
   than as a line of reference at the foot. jcanton, 2026-09-16: "possibly all
   pages you edited now have a 3-lines-high footer, while the other pages have it
   1-line-high […] remove them and make it consistent across the entire app".

   No horizontal padding at all, so the first glyph sits on the same x as the
   first nav link. The `1rem` it carried was indenting the footer past every
   other row on the page, which is only invisible while nothing is level with it.

   **Padding and not margin, and that is the whole of a defect.** `--room` is
   measured from what is below the filling box, and a border box does not include
   margins — a bottom margin on the last element in the body collapses through it
   and is measured by nothing at all. So the page was taller than anything knew,
   which is a page scrollbar that exists purely to reach the footer, beside
   whatever scrollbar the content already had. jcanton, 2026-08-25, seeing both
   at once. As padding it is inside the border box, so every measurement of this
   element and of the body includes it. The rule that mattered was never "how far
   from the content" — it was "be measurable". */
#build {
  display: flex; flex-wrap: nowrap; align-items: center; gap: .3rem .5rem;
  margin: 0 -1.25rem; padding: .3rem 1.25rem;
  background: var(--surface-2); border-top: 1px solid var(--line);
  font-size: 11px; color: var(--muted); font-family: var(--font-mono);
}
/* **One line, at every width.** It wrapped, and on a phone, with the corner
   parked here, it came out three lines tall. jcanton, 2026-09-25: "only one line
   with a meatball/hamburger/arrow menu where the items that do not fit get
   hidden". `foldBuild` in the shell's script does the hiding, and all it asks is
   whether the row is wider than the footer.

   That question only has an honest answer if nothing on the row can give. The
   corner and its picker are `min-width: 0` so that they shrink in the nav, and
   left to do that here they would squeeze the picker to a sliver before the row
   ever reported that it did not fit. So nothing shrinks, and the row either fits
   or overflows. */
#build > *, #build .corner > * { flex-shrink: 0; }
#build .corner { flex-wrap: nowrap; }
#build > #buildmore::before { content: none; }
#buildmore { position: relative; }
#buildmore > summary {
  list-style: none; cursor: pointer; padding: 0 .4rem; border-radius: 3px;
  font-size: 16px; line-height: 1;
}
#buildmore > summary::-webkit-details-marker { display: none; }
#buildmore > summary:hover, #buildmore[open] > summary { color: var(--accent); }
/* Upwards, because the footer is the last row of the window and there is nothing
   below it to open into. Absolutely placed, so opening it adds nothing to the
   footer's height and `measureRoom`, which skips positioned elements, never
   sees it. The right edge is the button's, and the button is the last thing on
   the row. */
.buildshelf {
  position: absolute; right: 0; bottom: calc(100% + .45rem); z-index: 40;
  display: flex; flex-direction: column; align-items: flex-end; gap: .55rem;
  padding: .6rem .75rem; white-space: nowrap;
  background: var(--surface); border: 1px solid var(--line-strong); border-radius: 4px;
}
#build a, #build a:visited { color: inherit; text-decoration: none; }
#build a:hover { color: var(--accent); text-decoration: underline; }
/* The character itself, and never the CSS escape `\\00B7`. This stylesheet is a
   Python triple-quoted string, so a backslash in it is a PYTHON escape first:
   `\\0` is octal, and the rule shipped a NUL byte followed by the text `B7`.
   Chrome read that as the escape for U+0000 — which CSS replaces with U+FFFD —
   and drew a replacement glyph and two literal characters between the version
   and the plan's sha, on every page of the app. Found by looking at the footer,
   not by reading the rule. */
/* `inline-block` and its own colour because the dot is inside the box of the
   element that owns it, so when that element is a link the dot is part of the
   link. Hovering Report issue underlined the dot in front of it and turned it
   accent. Text decoration is not propagated into an atomic inline, and the
   colour is set here rather than inherited from a link that is being hovered.
   Help is in a `<span>` for a different reason, given at the template. */
#build > * + *::before { content: "·"; margin-right: .5rem;
                         display: inline-block; color: var(--muted); }
#build > .corner::before { content: none; }
#planhead:empty { display: none; }
#forgewarn { color: var(--warn); }
.schemepick { min-width: 0; }
.schemepick .rungpick { max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
#who { display: flex; align-items: center; gap: .5rem; color: var(--muted); }
#who form { margin: 0; }
/* A sign-out that looks like the link it behaves as. It is a POST because a
   GET that ends a session is a session ended by anything that prefetches. */
#who button {
  background: none; border: 0; padding: 0; font: inherit;
  color: var(--muted); text-decoration: underline; cursor: pointer;
}
#who button:hover, #who a:hover { color: var(--accent); }
#who .warn { color: var(--warn); }
/* Edits kept in this browser. The `#pile` banner's pair of tokens, because it is
   the same kind of news one step closer to the reader: saves that are not in the
   plan yet. No token of its own, so nothing to keep right in three blocks. The
   list hangs under the pill rather than pushing the nav open. */
#outbox { position: relative; }
#outboxgo {
  border: 0; border-left: 3px solid var(--sev-warn); background: var(--sev-warn-soft);
  color: var(--fg); font: inherit; font-size: 13px; font-weight: 600;
  padding: .2rem .6rem; border-radius: 0 4px 4px 0; cursor: pointer;
}
#outboxgo:disabled { cursor: default; }
#outbox[data-state="stuck"] #outboxgo { border-left-color: var(--sev-blocker); }
#outboxlist {
  position: absolute; right: 0; top: calc(100% + .3rem); z-index: 30;
  width: min(28rem, 90vw); padding: .4rem .8rem; font-size: 13px;
  background: var(--surface); border: 1px solid var(--line-strong); border-radius: 4px;
  box-shadow: 0 4px 14px rgba(0,0,0,.12);
}
#outboxlist p { margin: .4rem 0; overflow-wrap: anywhere; }
#outboxlist ul { margin: .3rem 0 .5rem; padding-left: 1.1rem; }
/* The two ends of the switch. On the team's openproj a quiet link; on a
   laptop's a mark that is always on screen, in a colour of its own. */
#switch { font-size: 13px; color: var(--local); }
#laptop {
  border-left: 3px solid var(--local); background: var(--local-soft); color: var(--fg);
  font-size: 13px; font-weight: 600; padding: .2rem .6rem; border-radius: 0 4px 4px 0;
}
#laptop a { color: var(--local); }
#outboxlist button { font: inherit; }
#theme {
  width: 22px; height: 22px; border-radius: 50%;
  border: 1px solid var(--line-strong); background: var(--surface); color: var(--fg);
  cursor: pointer; padding: 0;
  display: flex; align-items: center; justify-content: center;
}
/* The drawing is the state, written by `labelTheme` as `data-mode`. No pointer
   events, so a press anywhere in the circle lands on the button itself. */
#theme svg { display: none; width: 14px; height: 14px; pointer-events: none; }
#theme[data-mode="follow"] svg.follow, #theme[data-mode="light"] svg.light,
#theme[data-mode="dark"] svg.dark { display: block; }
#theme:hover { border-color: var(--accent); color: var(--accent); }
.derived { color: var(--muted); font-variant-numeric: tabular-nums; font-style: italic; }
/* How much window is left for the one box on a page that is meant to fill it —
   the graph's canvas, the table's rows, the timeline's plot. The number itself is
   measured in JS, because it is a fact about the rows above the box and the bar
   below it and a stylesheet can see neither: `#cy` asked for `78vh`, a fraction
   of the window that knows about neither, and at an 806px window 140px of the
   canvas ran under the sticky commit bar with two nodes loading hidden. The
   declaration here is only what stands until the measurement lands — the same
   guess `.table-scroll` used to carry, with the same floor under it that
   `measureRoom` applies, so the page before the measurement looks like the page
   after it. */
:root { --room: max(9rem, calc(100vh - 15rem)); }
/* 3rem of quiet under the last line of a document. A page whose one box is
   measured to the window has no last line — the box ends where the window does —
   so that 48px is not breathing room, it is drawing that never happens.

   And then not 1rem either. The footer is the last row of the window, so quiet
   below it is quiet at the bottom edge of the screen, which reads as the app
   ending an inch before the window does — jcanton, 2026-09-16: "it has one line
   of text and below it one empty line or some space, can you swap so the text is
   at the very bottom?" Swapped: the gap that was under the line is now above it,
   between the content and the footer's rule, where it separates two things
   instead of trailing off one. It was 2px, the descender room the glyphs need,
   until the footer became a bar with padding of its own: now that 2px is a strip
   of page under the bar, and the bar's padding is the descender room. */
body:has([data-fills]) { padding-bottom: 0; }
/* The measurement is of the room the box gets, so the box has to be that size
   including its own frame. On content-box a 1px border makes it 2px taller than
   the room it was handed, which is exactly enough to put the page into the
   scrollbar it was sized to avoid — and the graph's canvas and the timeline's
   plot are both bordered. */
[data-fills] { box-sizing: border-box; }
/* The whole of a page's content as its filling box — `_page(fills=True)` above.
   The same three declarations `.table-scroll` carries and for the same reasons:
   the room is a maximum rather than a height, because a cycle with two bets in it
   stretched to the window is a page that looks like it failed to load the rest;
   the floor is `measureRoom`'s own, so a window too short to give the box
   anything scrolls the document rather than drawing a sliver; and the containment
   stops a flick at the end of the documents turning into the browser's
   pull-to-refresh.
   `overflow: auto` and not `overflow-y`, because a block too wide for the column
   — a code fence on the help page, the betting table on a cycle — has to scroll
   inside this box rather than take the whole page sideways with it.

   `position: relative`, and it is not decoration. An absolutely positioned
   element is clipped by an ancestor's overflow only when that ancestor is its
   containing block, and a box that is not positioned is not one — so the
   `.sr-only` label inside the cycle page's bet search, which is `position:
   absolute` and names no ancestor that is positioned, resolved against the
   initial containing block and hung 931px below the bottom of a box 144px tall.
   The document scrolled by exactly that, `settleRoom` read the overflow as slack
   and took it off the next answer, and four passes later the box had been driven
   down to its 9rem floor with the page still scrolling. A screen-reader label one
   pixel high defeating the whole measurement is the kind of thing only a browser
   says; `measureRoom`'s own arithmetic was right every time it ran. */
.pagefill { overflow: auto; max-height: var(--room); position: relative;
            min-height: 9rem; overscroll-behavior: contain; }
#controls { margin: .75rem 0; }
/* The search box, and at the far end of the same line whatever the page has to
   say ABOUT the view rather than to it. The graph put its pan/zoom sentence on a
   row of its own and its count on another: six rows of furniture left 268px of an
   806px window for the graph. A sentence beside the search box costs no rows. */
#controls .searching { display: flex; flex-wrap: wrap; align-items: baseline;
                       gap: .35rem 1.5rem; }
#controls .aside { text-align: left; }
/* The slot holds a `<p>`, which arrives with the browser's own margin and would
   make the search row a line taller than the box in it. */
#controls .aside > * { margin: 0; }
#controls .facets { display: flex; flex-wrap: wrap; gap: .5rem 1rem; align-items: baseline;
                    margin-top: .5rem; }
/* The fold's handle, and off a phone there is nothing to fold: the `<details>`
   ships `open` and stays open, so a summary here would be a control that says
   "Filters" over filters that are already on the screen. `display: none` on a
   summary does not close its details or hide the content — only the marker and
   the word go. The phone block near the foot of this sheet is where it comes
   back, and it is the only thing that ever closes the box. */
#controls .facetbox > summary { display: none; }
.facet { position: relative; font-size: 11px; color: var(--muted);
         text-transform: uppercase; letter-spacing: .04em; }
/* The closed control. It used to be a `<select>` and it still has to read as one
   — this bar has ten of them and a row of buttons that look like buttons reads as
   ten things to press rather than as the state of a filter. */
.facetopen {
  display: flex; align-items: baseline; gap: .35rem;
  font: inherit; color: inherit; letter-spacing: inherit;
  background: none; border: 0; padding: 0; cursor: pointer; text-align: left;
}
.facetopen .facetsaid {
  /* A dropdown and not a text box. The border alone reads as somewhere to type —
     which is what the bar looked like once the `<select>`s became buttons — so
     the caret the browser draws on a real `<select>` is drawn here instead, in
     the same place and pointing the same way. Two borders and no background,
     because a triangle drawn from borders is one element and needs no image, no
     glyph and nothing fetched. */
  display: inline-flex; align-items: center; gap: .35rem;
  font-size: 13px; text-transform: none; letter-spacing: 0; color: var(--fg);
  border: 1px solid var(--line-strong); border-radius: 3px; padding: .1rem .35rem;
  background: var(--surface);
  /* Wide enough for `all` plus the room a value will need, and no wider: ten of
     these on one line is the bar's whole budget, and at 5rem the tenth field
     wrapped to a second row — which costs the drawing below it more than the
     control gains. */
  min-width: 3.5rem;
}
/* What is set, in the ink the rest of the page uses for a choice somebody made.
   Without it a bar with three fields filtered looks exactly like a bar with
   none, which is how a reader comes to believe a plan has four rows in it. */
/* The caret. `margin-left: auto` so it sits at the right edge of a control that
   is wider than its word, which is where a `<select>` puts it. */
.facetopen .facetsaid::after {
  content: ""; margin-left: auto; width: 0; height: 0;
  border: 4px solid transparent; border-top: 5px solid currentColor;
  /* The triangle's own box is 9px tall and its ink is the bottom 5, so it sits
     low without this. */
  transform: translateY(2px);
}
/* Open: the caret turns over, which is the one thing that says a press did
   something on a control whose menu may be off the bottom of a short window. */
.facetopen[aria-expanded="true"] .facetsaid::after {
  border-top-color: transparent; border-bottom: 5px solid currentColor;
  transform: translateY(-2px);
}
.facetopen[aria-expanded="true"] .facetsaid,
.facet.chosen .facetsaid { border-color: var(--accent); color: var(--accent); }
/* The open list. Absolutely positioned so opening one does not push the drawing
   below it down the page — on the graph and the timeline that is a relayout of
   the whole view — and capped in height because `tags` on a real plan is forty
   values and a menu the length of the page is a menu you scroll the document
   for.

   z-index 12 clears everything a menu can open over. Its own page's furniture is
   the small half — the table's header is 3, the frozen pair 4, the drop label 5,
   the graph's key 5 — and the one that actually covered it is the COMMIT BAR,
   which is sticky at 10 on every page that can be edited. On the graph that is
   the row holding "Edit dependencies", and a filter menu opened over it lost its
   middle rows to a button: the labels above and below were the menu's, the ones
   behind the bar were the bar's. jcanton, 2026-08-21.

   Below the hover card at 20 and the drag ghost at 40, both of which follow the
   pointer and should pass over an open menu rather than under it. */
/* `:not([hidden])` on the display, and it is not decoration: the browser's own
   `[hidden] { display: none }` is (0,1,0) in the UA sheet, and ANY author rule
   setting `display` beats it. Without this every menu on the bar is open the
   moment the page loads — which is what shipped for ten minutes, over the plan
   it is meant to filter. `#unparent` two hundred lines down settles the same
   question the same way and says so; this is the second time. */
.facetmenu:not([hidden]) {
  position: absolute; z-index: 12; top: 100%; left: 0; margin-top: .2rem;
  max-height: 15rem; overflow-y: auto; min-width: 100%;
  display: flex; flex-direction: column; gap: .1rem;
  padding: .3rem; background: var(--surface); border: 1px solid var(--line-strong);
  /* The same shadow the combobox and the icon picker float on. A literal
     rather than a token because there is no shadow token: the three popups
     on this site are the only things that lift off the page. */
  border-radius: 3px; box-shadow: 0 4px 14px rgba(0,0,0,.12);
}
.facetmenu label {
  display: flex; align-items: baseline; gap: .35rem; white-space: nowrap;
  font-size: 13px; text-transform: none; letter-spacing: 0; color: var(--fg);
  padding: .1rem .2rem; cursor: pointer;
}
.facetmenu label:hover { background: var(--surface-2); }
/* `.facet` is also the label a plain `<select>` wears elsewhere — the timeline's
   window, the cycle page's three settings.
   Those are one-of-several questions with one answer, so they stay selects, and
   this is the rule that dresses them. */
.facet select { display: block; font: inherit; font-size: 13px; text-transform: none;
                letter-spacing: 0; color: inherit; }
#q { font: inherit; font-size: 13px; padding: .15rem .3rem; min-width: 16rem; }
/* The hover card, on every page, because it is one component drawn by three
   views. Follows the pointer and takes no pointer events of its own, so it never
   becomes the thing under the cursor — which on the graph would mean a card that
   fights the node it describes.
   `position: fixed` so a card on the graph survives the canvas being panned and
   zoomed under it: the anchor moves, the card is placed again from the pointer,
   and neither is inside the transformed layer. */
{% if live %}
/* The done-without-a-PR question (`askNoPr`), which the table and the record
   page open — the right-click box asks in its own face. Placed by `placeFloat`
   beside what was pressed, like the card, so the UA's centring of a modal
   dialog is undone here: `inset: auto` and `margin: 0`. The backdrop is clear
   because the question is about one row on a page the reader still needs to
   see. */
#noprask { position: fixed; inset: auto; margin: 0; max-width: 22rem;
           padding: .5rem .6rem; background: var(--surface); color: var(--fg);
           font-size: 13px; border: 1px solid var(--line-strong); border-radius: 3px; }
#noprask::backdrop { background: transparent; }
#noprask p { margin: 0 0 .45rem; }
#noprask .acts { display: flex; gap: .4rem; }
#noprask button.primary { border-color: var(--accent); color: var(--accent); font-weight: 600; }
{% endif %}
/* No `pointer-events: none`. The card holds a shaping document that is capped
   and scrollable, and a box the pointer passes straight through is a scrollbar
   nobody can grab — which is exactly what shipped. It does not follow the
   pointer either: it is placed once, where the pointer was when it opened, and
   the gap to it is crossable because leaving the row only starts a timer. */
#card { position: fixed; z-index: 20; max-width: 34rem;
        background: var(--surface); color: var(--fg); font-size: 12px;
        border: 1px solid var(--line-strong); border-radius: 3px;
        padding: .4rem .55rem; box-shadow: 0 4px 14px rgba(0,0,0,.12); }
#card[hidden] { display: none; }
/* **These rules are the hover card's and the right-click box's at once**, and
   `:is(#card, .popcard)` is how one rule says so. The box a right-click opens to
   edit a record is drawn by `cardHtml` — the same function, the same markup —
   and a second copy of this block under `#pop` would be the thing that drifts.
   `:is()` takes the highest specificity of its arguments, so each of these is
   (1,1,0) exactly as `#card …` was: nothing in the cascade moves. */
:is(#card, .popcard) .card-title { margin: 0; font-size: 13px; font-weight: 600; }
:is(#card, .popcard) .card-chips { margin: .25rem 0 .35rem; }
/* **Two pairs across and not one**, which is jcanton's, 2026-09-18: "we make the
   card slightly wider and taller: two columns instead of one with fields below
   kind/priority/status (with eclipse for too long ones)". The card lists every
   editable field now rather than the five it used to compress into — twelve of
   them on a task — and twelve rows down one column is a box taller than the
   table it is drawn over. Six rows of two is not.

   `minmax(0, 1fr)` on the value tracks and not `1fr`: a track's automatic
   minimum is its content's min-content size, so a value that cannot wrap —
   which is every one of them, see the `dd` rule below — would set the track's
   width and push the card past its own `max-width` instead of being cut. This
   is the rule that makes the ellipsis possible at all. */
:is(#card, .popcard) .card-facts {
  display: grid; grid-template-columns: auto minmax(0, 1fr) auto minmax(0, 1fr);
  gap: .1rem .6rem; margin: 0; align-items: baseline;
}
/* The `<div>` grouping a `<dt>` with its `<dd>`, which is a child a `<dl>` is
   allowed. It is there so the pair can carry the field's name for the box that
   edits it, and `display: contents` is what keeps the four tracks above being
   four tracks rather than a row of two boxes. */
:is(#card, .popcard) .card-fact { display: contents; }
:is(#card, .popcard) dt { color: var(--muted); font-size: 11px; text-transform: uppercase;
           letter-spacing: .04em; white-space: nowrap; }
/* Cut rather than wrapped. A card is a glance: a tag list that wraps to three
   lines pushes the five facts under it off the bottom of a box that is already
   as tall as it may be, and the record's own page is one click away for the
   whole of it. */
:is(#card, .popcard) dd { margin: 0; overflow: hidden;
                          text-overflow: ellipsis; white-space: nowrap; }
/* Nothing, drawn. A row with an empty right-hand side reads as a card that
   failed to load; a dash reads as a field nobody has filled in — and since the
   same rows are what the right-click box edits, it is also the row you click to
   fill it. */
:is(#card, .popcard) .empty { color: var(--muted); }
/* A ladder this record has not answered yet. The kind chip's hairline, so the
   line still reads as three chips and the one with nothing in it is plainly the
   one with nothing in it. */
.chip.empty-chip { color: var(--muted); border: 1px solid var(--line); }
:is(#card, .popcard) .num { font-variant-numeric: tabular-nums; }
/* `#card .guess` was here, and it dressed the one word this card can no longer
   say: "(assumed)", beside an appetite the tool had invented. There is no
   invented appetite any more, so there is no rule for one. */
:is(#card, .popcard) .card-why { margin: .35rem 0 0; color: var(--muted); font-style: italic; }
/* The shaping document. Capped and scrollable rather than as long as it is: a
   900-word pitch drawn in full covers the table it was opened from, and the card
   is a look rather than a read — the title is still a link to where the document
   is read properly. Scrollable and not clipped, because a card that ends
   mid-sentence with no way to see the rest reads as a broken card.
   The cap is in `em` so it is a number of LINES rather than a number of pixels. */
/* 8em, and it has been 12 and then 11: the card gained a Progress row when the
   table's column gave up its count, and then a hill on its chip line. The whole
   box has to stay under half the window — a card that covers the table it was
   opened from has to be dismissed before the plan can be read again, which is
   what `test_a_nine_hundred_word_document_does_not_cover_the_table` measures.
   One line of facts is paid for with one line of document, and the hill is drawn
   beside the status chip rather than under it so that it costs two rather than
   the five a row of its own would have. 9em cleared the cap by six pixels, which
   is not a margin — it is the same number twice with a rounding between them. */
/* `--card-height` is the reader's own answer to that cap, set on `#card` by the
   drag below and unset the moment it is dragged back to the default — so the
   8em here stays the one place the default is written, in the unit that follows
   the font rather than a pixel count copied into a script. */
#card .card-body { margin: .4rem 0 0; padding-top: .35rem;
                   max-height: var(--card-height, 8em);
                   overflow-y: auto; border-top: 1px solid var(--line); }
#card .card-body > :first-child { margin-top: 0; }
#card .card-body > :last-child { margin-bottom: 0; }
#card .card-body :is(h1, h2, h3, h4) { font-size: 12px; margin: .5rem 0 .2rem; }
#card .card-body p, #card .card-body ul, #card .card-body ol { margin: .2rem 0; }
#card .card-body pre { overflow-x: auto; }
#card .card-body img { max-width: 100%; }
/* The highlighter's colours, here rather than in `_DETAIL_STYLE` where they were.
   jcanton, 2026-09-18: "the little hover card body doesn't colour code blocks
   syntax (while the /detail page in preview and side-by-side does), can this be
   added?".

   The spans were never missing. `/api/card/<id>` renders the body through the
   same function the record page uses, Pygments and all, so the card has been
   drawing `<span class="hl-k">` since it drew documents at all — it was the
   RULES that were somewhere else. `_DETAIL_STYLE` carries them and the table,
   the graph and the timeline do not load it, on the argument that those pages
   have no fence on them. The card is the thing that made that argument false:
   any row on any of the three opens a shaping document, and a shaping document
   about code has fences in it.

   So the sheet moves here, where every page can reach it, and `_DETAIL_STYLE`
   no longer carries it — one copy rather than two, and the pages that draw a
   body in the page itself get it from the same place the card does. The
   `--code-*` tokens it reads are already in this file's three colour blocks,
   which is why this is a move and not a port.

   `_code_css` generates it from Pygments' own token table — see `styles.py`. */
{{ highlighting }}
/* The bottom border, made draggable, because 8em is one reader's answer and not
   everybody's: a shaping document read on a big screen is worth more lines than
   the cap the table has to stay usable under. Absolutely positioned rather than
   drawn as the card's last child, because the document is APPENDED to the card
   when its fetch lands — a grip in the flow would end up above the box it
   resizes half of the time.
   Hanging four pixels below the edge so the cursor turns on the border itself
   and not only inside it, and `touch-action: none` so a drag on a touchscreen
   resizes the card instead of scrolling the page under it. */
#card .card-grip { position: absolute; left: 0; right: 0; bottom: -4px; height: 9px;
                   cursor: ns-resize; touch-action: none; }
/* The line that says the edge can be dragged, and only while the pointer is in
   the card: a bar under every card that is merely being glanced at is furniture
   on a box that is already mostly furniture.
   It appears rather than fades in. A `transition` here would be a third moving
   thing in an app that moves in two, and `test_the_app_moves_in_two_places`
   exists to make that a decision rather than an accident — a handle that arrives
   when the pointer does is not the kind of motion the inventory is for. */
#card .card-grip::before {
  content: ''; position: absolute; left: 50%; bottom: 3px; margin-left: -1rem;
  width: 2rem; height: 2px; border-radius: 1px; background: var(--line-strong);
  opacity: 0;
}
#card:hover .card-grip::before, #card .card-grip.dragging::before { opacity: .85; }
/* Nothing is selected by a drag that is resizing a box. The obvious way to say
   that — `preventDefault()` on the `pointerdown` — is the wrong one: cancelling
   a pointerdown suppresses the COMPATIBILITY MOUSE EVENTS the browser builds on
   top of it, and the double-click that puts the height back is one of them. It
   was gone until a real mouse was driven at this on 2026-09-03; a synthetic
   `dblclick` in a test cannot notice, because it is dispatched rather than
   generated. So the selection is refused in the stylesheet and the pointer
   events are left alone. */
html.resizing, html.resizing * { user-select: none; }
/* A checklist, and the one markdown-body rule in this stylesheet that is not
   scoped to a view. Every other copy of "how a rendered document looks" is
   written three times on purpose — the card here, `.doc` in `_SUGGEST_STYLE`,
   `.slide .doc` in the deck — because each is a different size of the same
   prose. This is not that: without it a task list carries a bullet AND the box
   the renderer drew, on every page that shows a body, and the correction is the
   same two declarations whichever page it is. So it is written once, unscoped,
   against the classes the renderer itself emits. `list-style: none` and a negative
   indent rather than `padding-left: 0`, so the boxes line up with the bullets of
   an ordinary list beside them instead of hanging a character to their left. */
li.task-list-item { list-style: none; margin-left: -1.1em; }
li.task-list-item input { margin-right: .35em; }
.hint { color: var(--muted); font-size: 12px; }
.empty { color: var(--empty); }
.num { font-variant-numeric: tabular-nums; }
/* The hill. One drawing, two sizes, and no token of its own: the curve wears the
   rules' colours and the ball wears the status ladder's, so the picture obeys the
   luminance ladder every other view already uses rather than inventing a hue that
   would be right in one theme block and wrong in the two nobody looks at.
   In the shell and not beside the detail page's stylesheet, because the card
   draws one too and the card is drawn from here on the table, the graph and
   the timeline. */
/* A `<span>` rather than a `<div>`: the read view puts this inside the
   `<span class="read">` every fact row wears, and a block element in there is
   content a parser is entitled to do anything with. */
.hill { --ball: 17px; --ghost: 9px; display: block;
        position: relative; width: 100%; max-width: 15rem; aspect-ratio: 120 / 48; }
/* The control hill follows `.field`'s rule without wearing `.field`: the class
   brings every `.field` rule with it, not only the display toggle — on the
   record pages it also brought a `#facts .field { max-width: 28rem }`, twice
   the width this drawing wants — so the toggle is mirrored in two lines here
   instead of one word in the class list.
   `.hill-control` and not `[role=radiogroup]`, which is what this was: a promoted
   note's hill is still the control in its row, and it has no stops to press
   because `promoted` is derived — so it was the one hill in the app that never
   hid, and that note drew two hills at once, one under the other. What an element
   is FOR is not the same question as whether anything on it can be pressed. */
.hill-control { display: none; }
.record.editing .hill-control { display: block; }
/* A finger's drag along the hill is the control's, and a finger's swipe down the
   page is still the page's. Without this a touch that began on the hill was the
   browser's to pan with, which it took — `pointercancel` — and the ball never
   moved. `pan-y` and not `none`: the hill is a hundred pixels tall on a phone,
   and a page that will not scroll under a thumb that lands on it is worse. */
.hill-control { touch-action: pan-y; }
/* A drawing has no text in it and so no baseline of its own, and the record
   pages' facts list aligns its rows on one (`#facts { align-items: baseline }`).
   The label for a hill was therefore hung off the BOTTOM of the picture, a
   hundred pixels below the row it names. The row that holds a hill aligns at the
   top instead — `:has` rather than a class on the `<dt>`, because the two facts
   lists that draw one are built by two different templates and a class would
   have to be remembered in both. */
dt:has(+ dd .hill) { align-self: start; }
/* `overflow: visible`, so a round cap at the foot of the hill is drawn rather
   than sliced off flat by the viewBox it sits exactly on. */
.hill svg { display: block; width: 100%; height: 100%; overflow: visible; }
/* `non-scaling-stroke` so the line is the same weight in a facts column and in a
   card, and — the reason it is load-bearing rather than taste — so that the lift
   below can be exact. The ball is lifted by its own radius plus half the line's
   width; a stroke that scales with the viewBox has a different painted half-width
   at every size, so the ball would rest on the line at one width and be buried in
   it at another. Non-scaling makes `stroke-width: 2` mean two painted pixels
   everywhere, and half of it a constant this stylesheet can add. */
.hill-line, .hill-ground { fill: none; stroke-linecap: round;
                           vector-effect: non-scaling-stroke; }
/* Round and unhurried is the whole of the cartoon: no filter, no gradient,
   nothing that needs a second definition per theme. 2 and not the 2.5 it was —
   jcanton, 2026-08-22, and the thinner line also leaves the ball as the heaviest
   thing in the drawing, which is what a reader should be looking at. */
.hill-line { stroke: var(--line-strong); stroke-width: 2; }
.hill-ground { stroke: var(--line); stroke-width: 1.25; }
/* Lifted along the outward normal, so the ball RESTS on the line instead of
   being run through by it — a stop is a point ON the curve, and a ball centred
   on that point is half buried in the hill.
   The lift is in painted pixels and the direction is a unit vector, which is the
   only combination that is right at every size: the ball is an HTML element sized
   in px so that it can carry a real radio, and the drawing is a viewBox that
   scales with the column it is in. A lift written in viewBox units would be
   correct at exactly one width. `--ny` defaults to straight up, which is the
   answer on level ground and the right answer for anything that forgets to say. */
.hill-ghost, .hill-ball, .hill-stop {
  position: absolute; border-radius: 50%;
  transform: translate(-50%, -50%)
             translate(calc(var(--nx, 0) * var(--lift)), calc(var(--ny, -1) * var(--lift)));
}
/* Hidden until the hill is being used. jcanton, 2026-08-22: the stops should show
   "only when dragging the ball or when hovering over one, not always" — a row of
   grey dots on every record on every page is furniture, and the thing worth
   looking at is where the ball is.
   Revealed by a hover anywhere on the drawing rather than by a hover on one stop:
   a stop that appears only once the pointer is already on it is a target you find
   by accident. Focus reveals them for the same reason, for somebody arriving by
   keyboard who never hovers anything at all.

   **And only on a hill whose ball can actually be moved** — jcanton, 2026-08-25:
   "the hill graph shows all nodes as grey circles on hover even when the editor
   is in preview mode, they should only appear on hover if in the edit or
   side-by-side view". A ghost is where this record COULD stand, which is an
   offer; on a hill with no stops under it there is nothing to accept, so it is a
   row of grey dots that answers a hover and then does nothing. The read-only
   hills are every one on the table's hover card, the people page and the cycle
   roster as well as the record page in preview, and all of them were making it.

   `.hill-live` and not `:has(.hill-stop)`, which says the same thing: the class
   is emitted by the same `{if live}` that emits the stops, so the two cannot
   drift, and a plain descendant selector is one `tests/cascade.py` can actually
   resolve — its `:has()` is weighed for specificity and matched against
   ancestors, which is the wrong question and would have answered "hidden" for
   both hills. The other two reveals need no guard: `dragging` is put on by the
   drag and `input:focus-visible` needs an input, and neither exists on a hill
   with no stops. */
.hill-ghost { width: var(--ghost); height: var(--ghost);
              background: var(--line-strong); opacity: 0; }
.hill-live:hover .hill-ghost, .hill.dragging .hill-ghost,
.hill:has(input:focus-visible) .hill-ghost { opacity: .5; }
/* Half the line, and not a pixel guessed at: `.hill-line` is 2px painted, so the
   surface a ball rests on is 1px above the path's own coordinates. */
.hill-ghost { --lift: calc(var(--ghost) / 2 + 1px); }
.hill-ball, .hill-stop { --lift: calc(var(--ball) / 2 + 1px); }
/* Firmer while the hill is a control: reading a record the other stops are
   context, and editing one they are the places the ball may go. */
.hill[role=radiogroup]:hover .hill-ghost,
.hill[role=radiogroup].dragging .hill-ghost { opacity: .65; }
/* `left`/`top` and not `transform`, so one ball rolls between stops when the
   status changes instead of a second ball lighting up somewhere else. The shell's
   blanket reduced-motion block is inlined before every page's own stylesheet and
   marked `!important`, so this needs no rule of its own to be switched off.
   The roll is a token so that a ball being dragged can stop rolling — under the
   pointer it should be under the pointer — without a second `transition:` in the
   stylesheet. `transition: none` is the absence of motion written in the grammar
   of motion, and `test_the_app_moves_in_exactly_one_place` counts declarations. */
.hill { --roll: .22s; }
.hill.dragging { --roll: 0s; }
.hill-ball { width: var(--ball); height: var(--ball); border: 2px solid;
             box-sizing: border-box;
             transition: left var(--roll) ease, top var(--roll) ease,
                         transform var(--roll) ease; }
{#- Scoped to the ball, and that is not tidiness: a stop wears `hill-<word>` too,
    so that the chip it shows on hover is that status's own chip — and an unscoped
    fill would paint every hit target on the hill as a solid disc. -#}
{% for s in statuses %}
.hill-ball.hill-{{ s }} { background: var(--st-{{ s }}); border-color: var(--st-{{ s }}-line); }
{%- endfor %}
/* `dropped` is the one word left with no tokens of its own, and it borrows
   shelved's — it is the same sentence in the other vocabulary.
   `thinking` used to be written here too, wearing `var(--accent)`, because it
   was a note's word and not a status. It is a status now, the loop above emits
   `.hill-ball.hill-thinking` from its own tokens, and this rule would have gone
   on beating it: same specificity, (0,2,0) against (0,2,0), and later in the
   sheet. That is one word painted the interface accent on a hill and its own
   teal on the chip beside it, which is exactly the "colour that means two
   things" the drop-target token two blocks up is written to avoid. Deleted, and
   the note's ball changes colour with it — from the accent to `--st-thinking`,
   which is the same hue and now the same paint as everywhere else that word is
   drawn. */
.hill-ball.hill-dropped { background: var(--st-shelved); border-color: var(--st-shelved-line); }
/* Hollow, and the one ball that is: a promoted note is not standing there, the
   record it became is. Filled, it would claim the note is a quarter of the way up
   a hill it never climbed. */
.hill-ball.hill-promoted { background: none; border-color: var(--accent); }
/* Off the path: the hill goes quiet and the ball keeps its colour, because the
   one thing still worth finding on a shelved record is where the ball is. */
.hill-off :is(.hill-line, .hill-ground) { opacity: .4; }
.hill-off .hill-ghost { opacity: .18; }
/* The hit target, present only in edit mode. The input paints its own focus ring
   and nothing else: an `opacity: 0` element takes its outline with it, and the
   ring has to be on the thing a reader is looking at. */
.hill-stop { width: 26px; height: 26px; display: grid; place-items: center; }
.hill-stop input { appearance: none; -webkit-appearance: none; margin: 0; border: 0;
                   width: 24px; height: 24px; border-radius: 50%; background: none;
                   cursor: pointer; }
.hill-stop input:focus-visible { outline: 2px solid var(--focus); outline-offset: 1px; }
/* Where this one would land, said before it is let go. Dashed, so it reads as a
   target rather than as a second ball already there. */
.hill-stop::before { content: ""; position: absolute; inset: 3px; border-radius: 50%;
                     border: 2px dashed transparent; }
.hill-stop:hover::before, .hill-stop:has(input:focus-visible)::before {
  border-color: var(--line-strong); }
/* And the word, because a position is only obvious to somebody who already knows
   what the positions mean — jcanton, 2026-08-22: "people are forced to know". It
   is not printed permanently: the whole argument for replacing the chip was that
   the drawing says something the word cannot, and a word standing beside it all
   the time is the chip back with extra steps. So it is asked for — hover or
   focus a stop and that stop says its name, drag the ball and the ball says the
   name it is about to take.
   No transition on it: the appearing is the answer to a question somebody just
   asked, and `test_the_app_moves_in_two_places` is an inventory worth keeping
   short. */
.hill-stop::after, .hill-ball::after {
  content: attr(data-word); position: absolute; bottom: calc(100% + 4px); left: 50%;
  transform: translateX(-50%); z-index: 2;
  font-family: var(--font-mono); font-size: 11px; line-height: 1.45;
  text-transform: uppercase; letter-spacing: .04em;
  padding: .1rem .4rem; border-radius: 2px; white-space: nowrap;
  background: var(--surface); border: 1px solid var(--line-strong); color: var(--fg);
  visibility: hidden; pointer-events: none;
}
{#- The same chip the table wears, and not a tooltip that merely says the same
    word: `.chip.st-X` above is generated from these tokens too, so the thing that
    appears over a stop is recognisably the thing the rest of the app calls a
    status. Written by the same loop for the same reason — five statuses times
    three tokens is a set that drifts by hand. -#}
{% for s in statuses %}
.hill-stop.hill-{{ s }}::after, .hill-ball.hill-{{ s }}::after {
  background: var(--st-{{ s }}-soft); color: var(--st-{{ s }}-text);
  border-color: var(--st-{{ s }}-line); }
{%- endfor %}
/* `dropped` is not on the status ladder and has no tokens of its own; it borrows
   shelved's, which is the same sentence in the other vocabulary.
   `thinking`'s copy of this rule is gone for the reason the ball's is, and it was
   the worse of the two: it set only `color` and `border-color`, so the chip took
   its ground from the loop above and its ink from the accent — half a chip from
   each of two rules. */
.hill-stop.hill-dropped::after, .hill-ball.hill-dropped::after {
  background: var(--st-shelved-soft); color: var(--st-shelved-text);
  border-color: var(--st-shelved-line); }
.hill-stop:hover::after, .hill-stop:has(input:focus-visible)::after,
.hill-ball:hover::after, .hill.dragging .hill-ball::after { visibility: visible; }
/* The ball is under the stops in the stacking order, so on a live hill a hover
   reaches the stop and not the ball. Reading a record there are no stops, and the
   ball is the only thing to point at. */
.hill-ball { pointer-events: auto; }
/* On the chip line and not under it. A card is a glance and it is drawn over the
   table it was opened from, so every row it grows is a row of the plan it hides —
   `test_a_nine_hundred_word_document_does_not_cover_the_table` holds it under half
   the window. Beside the word, the hill costs the difference between a line of
   chips and a small drawing rather than a whole row of its own. */
:is(#card, .popcard) .hill { --ball: 11px; --ghost: 6px; max-width: 6.5rem; }
:is(#card, .popcard) .card-hill { display: inline-block; vertical-align: middle;
                   margin-left: .35rem; }
:is(#card, .popcard) .card-chips { display: flex; align-items: center;
                                   flex-wrap: wrap; gap: .25rem; }
/* The two lines every view writes about itself: the count under the controls of
   what is on screen, and the place a refusal or a receipt is written into. Four
   pages drew `#summary` and three drew `#state`, and the copies had already come
   apart — the table's summary was the one that never got the margin or the size
   the other three share, so this is theirs. `#shown` was three copies of `.num`
   under a different name; it wears `.num` now. */
#summary { color: var(--muted); font-size: 13px; margin: .5rem 0 .25rem; }
/* Except in the control bar, where it is the far end of the search box's line
   rather than a line of its own — the three plan views put it there on
   2026-08-25. `margin-left: auto` is what makes it the far end; the zeros are
   what stop it making the row taller than the box in it, the same reason
   `.keyrow`'s children lose theirs. */
#controls .searching #summary { margin: 0 0 0 auto; text-align: right; }
/* The table page's column heads on a table that is not the table page — the
   betting table and the record lists, through `gripColumns` and `sortHeads`
   below: a grip on each head's right edge, the sorted head in bold, and its
   direction as a small triangle in the accent. jcanton, 2026-10-13: "same as
   the table in table/ style: with draggable column separators and the same bold
   for the sorted column and the little triangles for sorting". The same
   numbers as `_TABLE_STYLE`'s rules, under `.gripped` so neither page's rules
   can reach the other's: (0,2,1) here against the table page's (0,1,1), on
   tables the table page never draws. `th` keeps the `position: sticky` that
   `thead th` gives it, which is what the grip is absolute against. */
/* Border-box, because a drag freezes each head at the width it is DRAWN at, which
   includes its padding: in content-box that width went back in as the content,
   and the first touch of a grip grew every column by its padding — the betting
   table jumped from 1360px to 1504px before the pointer had moved. */
.gripped th { box-sizing: border-box; }
.gripped th .grip { position: absolute; top: 0; right: 0; width: 7px; height: 100%;
                    cursor: col-resize; }
.gripped th .grip::before { content: ""; position: absolute; top: 20%; bottom: 20%;
                            right: 3px; width: 1px; background: var(--line-strong); }
.gripped th .grip:hover::before,
.gripped th .grip.dragging::before { background: var(--accent); width: 2px; }
.gripped th.sorted { color: inherit; font-weight: 700; }
/* Sized by hand, a row is one line high and a cell that does not fit ends in an
   ellipsis — jcanton, 2026-10-13: "eclipsing instead of new lines when reducing
   the widths of columns". Only once a grip has been used: a table laid out by
   the browser still wraps a long title, which is what it has always done. */
.gripped.sized th, .gripped.sized td { white-space: nowrap; overflow: hidden;
                                       text-overflow: ellipsis; }
.gripped th .dir { display: inline-block; width: .8em; color: var(--accent); }
.gripped th button.sorter { font: inherit; color: inherit; background: none; border: 0;
                            padding: 0; cursor: pointer; text-transform: inherit;
                            letter-spacing: inherit; text-align: inherit; }
/* The whole phrase, not the digit: "1 blocking problems" in danger red with the
   count black beside it read as two separate facts. And the colour has to mean
   something — at zero it is muted, because danger nobody can act on is danger
   nobody reads.
   In the shell since 2026-08-25, because the sentence is on three views now and
   it was in the table's own stylesheet: the graph and the timeline drew it as an
   ordinary blue underlined link, which is the drift a shared fragment styled by
   one page's sheet always ends in. */
#blockers { color: var(--sev-blocker); text-decoration: none; }
#blockers:hover { text-decoration: underline; }
#blockers.none { color: var(--muted); }
#state { color: var(--muted); font-size: 12px; }
/* One meter for the whole app: weeks bet against weeks available. It was a rule
   on the cycle page until the cycles index and then the people page needed the
   same picture, and a second copy of a meter is two meters that disagree about
   what full looks like.
   `span.bar` and not `.bar`, because this stylesheet is on every page and every
   timeline bar is a rect wearing the same class. In SVG2 `width` and `height`
   are CSS geometry properties on a rect, and any author rule beats a
   presentation attribute — so a bare `.bar` here drew all seventeen Gantt bars
   at 140x8 and the chart stopped being about dates. Every meter site is a span;
   the element name is the whole of what keeps the two apart. */
span.bar { display: inline-block; width: 140px; height: 8px; background: var(--line);
           border-radius: 4px; overflow: hidden; vertical-align: middle; }
span.bar > span { display: block; height: 100%; background: var(--accent); }
.over span.bar > span { background: var(--danger); }
/* One chip everywhere a status or a kind is named, defined here rather than per
   page because the table, the detail page, the people page and the cycle bet
   table were four different ways of saying the same word. The word is always
   inside the chip, so the colour is redundant encoding and a reader who cannot
   separate the hues loses nothing. */
.chip { display: inline-block; font-family: var(--font-mono); font-size: 11px;
        line-height: 1.45; text-transform: uppercase; letter-spacing: .04em;
        padding: .1rem .4rem; border-radius: 2px; white-space: nowrap; }
/* How many review threads are open on a record, beside its title wherever a list
   draws one. Outside the title's link, so it is not part of the link's name, and
   named for a screen reader by its own `aria-label`. */
.cm-count { display: inline-block; margin-left: .35rem; padding: 0 .35rem;
            border-radius: 8px; font-size: 11px; line-height: 1.5;
            font-variant-numeric: tabular-nums; color: var(--fg);
            background: var(--comment-mark); vertical-align: 1px; }
/* The record references a box holds, by title, above the box that adds one
   (`refChips`). Not `.chip`, which is the uppercase mono label a kind or a status
   wears: these are titles somebody reads, at the page's own size. One line each,
   a long title cut with an ellipsis and given back whole on hover — jcanton,
   2026-10-20, having seen them wrap in the card: "I'd make the titles eclipse,
   not wrap, and display in full when hovering over them", and the × on the left
   so it stays put while the titles end in different places. `[hidden]` written
   out, because the `display` above it would otherwise keep an empty row laid out. */
.refs { display: flex; flex-wrap: wrap; gap: .25rem; margin: 0 0 .25rem; }
.refs[hidden] { display: none; }
.ref { display: inline-flex; align-items: center; max-width: 100%; box-sizing: border-box;
       border: 1px solid var(--line-strong); border-radius: 3px; background: var(--surface);
       padding: .05rem .45rem .05rem 0; font-size: 13px; line-height: 1.45; }
/* `white-space` said outright rather than inherited: the card draws each fact
   on one line already, and the record page does not. */
.ref > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ref > button { flex: none; border: 0; background: none; margin: 0; padding: 0 .35rem;
                font: inherit; line-height: 1; color: var(--muted); cursor: pointer; }
.ref > button:hover { color: var(--danger); }
.ref.on { outline: 2px solid var(--focus); outline-offset: 1px; }
{#- Written by the loop rather than by hand: five statuses times four tokens is
    twenty values to keep in step, and the pair that drifts is the pair nobody
    reads until a chip turns white on white.

    A border of its own status colour, like the kind chip's hairline and the
    priority chip's: jcanton, 2026-08-21, having seen all three side by side in a
    hover card — "why type and priority chips look different from the status
    ones, the border!". Three chips on one line that are three shapes read as
    three kinds of thing. -#}
{% for s in statuses %}
.chip.st-{{ s }} { background: var(--st-{{ s }}-soft); color: var(--st-{{ s }}-text);
                   border: 1px solid var(--st-{{ s }}-line); }
{%- endfor %}
/* Kind never competes with status for attention: no hue, only a hairline. One
   rule for all three, because three kinds drawn three ways read as two of them
   being special rather than as three answers to one question — a project used to
   carry the accent and extra weight, a pitch a plain hairline, and a task no
   border at all, which is the first thing anybody noticed about the id column.
   The word inside the chip is what says which kind it is. */
{#- Written by the loop rather than by hand, like the status rules above it: a
    kind added to the ladder arrives with its chip already drawn instead of as the
    one chip on the page with no rule and no border. -#}
{% for k in kinds %}
.chip.kind-{{ k }} { color: var(--kind-ink); border: 1px solid var(--kind-line); }
{%- endfor %}
/* The checklist meter, on the table and on the detail page. Always beside the
   two numbers it draws: a bar alone says "some", and the question a checklist
   answers is "how many left". */
.meter { display: inline-block; width: 4rem; height: .45rem; margin-left: .4rem;
         background: var(--line); border-radius: 3px; overflow: hidden;
         vertical-align: middle; }
.meter > span { display: block; height: 100%; background: var(--accent); }
/* A problem reads the same on every page: a bar down the left of the row, a soft
   ground on the cell that caused it, a glyph carrying the message. Three classes
   rather than one, so a row can be marked without tinting every cell in it. */
.sev-row-blocker { border-left: 3px solid var(--sev-blocker); }
.sev-row-warn { border-left: 3px solid var(--sev-warn); }
.sev-cell-blocker { background: var(--sev-blocker-soft); }
.sev-cell-warn { background: var(--sev-warn-soft); }
.sev-mark { font-family: var(--font-mono); font-size: 11px; cursor: help; }
.sev-mark-blocker { color: var(--sev-blocker); }
.sev-mark-warn { color: var(--sev-warn); }
/* GitHub's mark where the pull requests a record lists disagree with its status:
   `--ok` for all landed, `--danger` for all closed unmerged, and struck through
   as well for the second, so the two differ in shape and not only in hue. One
   em, so it sits on the line of the chip or the sentence beside it. */
.ghmark { display: inline-block; width: 1em; height: 1em; margin-left: 4px;
          vertical-align: -0.15em; cursor: help; }
.ghmark svg { display: block; width: 100%; height: 100%; overflow: visible; }
.ghmark path { fill: currentColor; }
.ghmark .ghgap { fill: none; stroke: var(--bg); stroke-width: 4.5; stroke-linecap: round; }
.ghmark .ghstrike { fill: none; stroke: currentColor; stroke-width: 1.6; stroke-linecap: round; }
.gh-landed { color: var(--ok); }
.gh-dropped { color: var(--danger); }
/* Every interactive thing, and :focus-visible rather than :focus so a mouse
   click does not leave a ring behind it. :where() keeps the specificity at zero,
   so a page stylesheet loaded after this one still wins on colour. */
:where(a, button, input, select, textarea, summary, [tabindex]):focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 2px;
  border-radius: 3px;
}
/* A drawing with no size of its own. `_ICON_SVG` carries a `viewBox` and no
   `width` or `height`, so an SVG that nothing sizes lays out at 0x0. Every use
   of one was inside a box that decided — `.avatar svg` and `.picker .art svg`
   are both `width: 100%` — and the first control to put a mark somewhere else
   shipped two buttons with nothing in them. A default here is the size an icon
   is wherever it is put; a box that wants to decide still does, because those
   two rules are (0,1,1) against this (0,1,0).
   `flex: none` because the places that put one beside text are flex rows, and a
   drawing that shrinks to make room for a word is the word winning an argument
   it should not be in. */
.icon { width: 1em; height: 1em; flex: none; }
/* The key to the one thing on a page that is not a word. Shared, because the
   graph and the timeline draw the same statuses in the same tokens, and every
   swatch is the token the shape is actually filled with — a legend naming a
   different colour from the one on screen is worse than no legend, because it
   is believed. The swatch carries the glyph too: colour is no longer the only
   channel on a bar or a node, so a key to the colour alone keys half the
   drawing. */
/* PRIORITY, AS A METER. Five bars rising, all of them always drawn: the lit ones
   in the rung's colour (`currentColor`, which the chip and the legend key set
   per rung) and the rest a faint track. `priority_bars` in `tokens.py` carries
   the argument, and why it is not a block character any more.

   One SVG, so it is one inline box on the word's line and not five elements to
   align inside a chip inside a cell. Pixel-sized, because the bars are two whole
   pixels wide with one between them, and an em-sized meter at 12px lands each
   bar across two device pixels and greys it out. */
.pribars { width: 14px; height: 11px; flex: none; vertical-align: -1px; }
/* Half way from `--line` to `--line-strong`. `--line` alone is the rule between
   rows and on the dark ground it was nearly the ground, so a very-low meter read
   as one bar and nothing. Mixed, it is still lighter than every rung on the light
   page and darker than every rung on the dark one. */
:root { --pri-track: color-mix(in oklab, var(--line) 50%, var(--line-strong)); }
.pribars .track { fill: var(--pri-track); }
.pribars .lit { fill: currentColor; }
/* The rung's colour is on the drawing and not on whatever holds it, so a chip, an
   `<option>`, a filter's checkbox and a menu item all light it the same way. */
.pribars[data-rung="very_low"]  { color: var(--pri-very-low); }
.pribars[data-rung="low"]       { color: var(--pri-low); }
.pribars[data-rung="medium"]    { color: var(--pri-medium); }
.pribars[data-rung="high"]      { color: var(--pri-high); }
.pribars[data-rung="very_high"] { color: var(--pri-very-high); }
/* A PRIORITY OR A STATUS, PICKED. A button whose face is the chip it replaces plus
   a chevron, and the page's own list of the field's rungs hanging off the body,
   each row the same chip (`rung_picker` and `rung_chip` in `tokens.py`, and the
   controller in the shell's script). It replaced a `<select>`, whose open list a
   browser draws where the mark cannot go: Firefox in its parent process without
   the page's fonts, Safari as a native menu.

   **One object in three states.** jcanton, 2026-11-24, with screenshots of a
   small uppercase chip, a taller sans button and a third shape for the list, and
   a table row that grew when its cell went into edit. So the button has no box
   of its own: no border, no padding, no font, no line height, every one of them
   inherited, so what is drawn is the chip, at the chip's size, and entering edit
   adds the chevron inside its border and a focus ring and nothing else. The
   shell's `button` rule sets all five, and `.rungpick` (0,1,0) outweighs it;
   `button:hover` is (0,1,1) and outweighs that, hence the hover rule here. */
.rungpick { appearance: none; background: none; border: 0; padding: 0; margin: 0;
            font: inherit; color: inherit; line-height: inherit; text-align: left;
            cursor: pointer; border-radius: 2px; vertical-align: baseline; }
.rungpick:hover { color: inherit; background: none; }
.rungpick .chip { cursor: inherit; }
.rungpick-chev {
  display: inline-block; width: .3em; height: .3em; margin: 0 .1em .2em .5em;
  border: solid currentColor; border-width: 0 1.5px 1.5px 0; transform: rotate(45deg);
}
/* Where the chevron is. Seen in a picker, and on the edit card's chip, which
   opens one on a single press and says so before it is pressed. Reserved and
   unseen in an editable table cell's chip, so that chip is already the picker's
   width and entering edit moves nothing. Absent from every other chip (a
   read-only cell, the hover card), which has no picker to make room for. Direct
   children throughout, so a picker inside an editable cell is still a picker:
   the cell's own chip is `td.edit > .chip`, the picker's is
   `td.edit > .rungpick > .chip`. */
.chip > .rungpick-chev { display: none; }
.rungpick > .chip > .rungpick-chev, .chip.popopens > .rungpick-chev { display: inline-block; }
td.edit > .chip > .rungpick-chev,
.rungpop .chip > .rungpick-chev, .popchip > .chip > .rungpick-chev {
  display: inline-block; visibility: hidden;
}
/* ONE WIDTH PER VOCABULARY. Chips stacked in a column read as a ragged edge when
   each is as wide as its own word, so where they stack, every chip of a field is
   as wide as that field's longest word (`RUNG_WIDTH`, derived from the labels):
   the table's two columns, the picker's face and every row of its list, the
   edit card. The text is uppercase monospace, so a word of n characters is
   exactly n `ch` plus the chip's letter spacing after each. Left-aligned, so the
   marks line up. Inline chips in running text (the hover card's header, the
   record page's) keep their own width: they do not stack. */
:root { --rungword-priority: {{ rung_width.priority }};
        --rungword-status: {{ rung_width.status }}; }
td[data-col="priority"] > .chip .chipword, .rungpick[data-vocab="priority"] .chipword,
.rungpop[data-vocab="priority"] .chipword, #pop .card-chips .chip[data-field="priority"] .chipword,
.popchip[data-vocab="priority"] .chipword {
  display: inline-block; min-width: calc(var(--rungword-priority) * (1ch + .04em));
}
td[data-col="status"] > .chip .chipword, .rungpick[data-vocab="status"] .chipword,
.rungpop[data-vocab="status"] .chipword, #pop .card-chips .chip[data-field="status"] .chipword,
.popchip[data-vocab="status"] .chipword {
  display: inline-block; min-width: calc(var(--rungword-status) * (1ch + .04em));
}
/* The record page makes its fields blocks; this one is a chip, as wide as itself,
   in the place the read view's chip stands. */
.rungpick.field { width: fit-content; }
/* The list. Fixed and hanging off the body, so the table's scroll box and the
   edit card cannot clip it, and placed by the controller under its button and
   inside the viewport, which is how the right-click menu (`#pop`, z-index 25)
   is placed. Above that menu and the hover card (`#card`, 20), which can both be
   open where it opens. At least as wide as the button (set by the controller). */
.rungpop {
  position: fixed; z-index: 1200; margin: 0; padding: .2rem; list-style: none;
  width: max-content; max-width: calc(100vw - 16px); overflow-y: auto; box-sizing: border-box;
  border: 1px solid var(--line-strong); border-radius: 4px;
  background: var(--surface); color: var(--fg); box-shadow: 0 6px 18px rgb(0 0 0 / .18);
}
.rungpop [role="option"] { display: block; padding: .15rem .3rem; border-radius: 3px;
                           cursor: pointer; white-space: nowrap; }
.rungpop [role="option"][hidden] { display: none; }
/* Where Enter would land, which the pointer moves as well as the keys: one
   highlight for both, so mouse and keyboard never disagree. A tint of the accent
   and not the menu's full accent fill, which would fight the chip's own colours. */
.rungpop [role="option"].on { background: color-mix(in oklab, var(--accent) 16%, transparent); }
/* Which rung is held: a bar at the row's edge, since the chip's own weight and
   size are the thing the three states have to share. */
.rungpop [role="option"][aria-selected="true"] { box-shadow: inset 2px 0 0 var(--accent); }
/* The colour is on the mark and not on the chip: a chip with a coloured ground
   in the column next to Status would be two ladders competing at one weight, and
   the ground is what Status uses. */
/* In a table cell the mark leads and the word follows: the mark is what the eye
   picks out of a column of fifteen rows and the word is what settles which rung
   it is — inside the same chip status wears, so two columns saying one kind of
   thing say it the same way.

   No hue on the ground, for the reason above: the mark carries the colour. */
.chip.pri { color: var(--kind-ink); border: 1px solid var(--kind-line);
            padding: .1rem .4rem; }
.chip.pri .chipmark { opacity: 1; }
/* The status mark inside the chip it has always had. Slightly dimmed, because
   the word is the thing being read and the mark is what finds it — a glyph at
   full weight beside a short word reads as two words. */
.chip .chipmark { font-weight: 700; opacity: .75; margin-right: .3rem; }
/* Too narrow for the word: the mark stays and the word goes. The chip loses its
   right padding and its mark loses its margin with it, or a chip holding one
   glyph is mostly air. */
table.tight-status td[data-col="status"] .chipword { display: none; }
table.tight-status td[data-col="status"] .chipmark { margin-right: 0; }
table.tight-status td[data-col="status"] .chip { padding: .1rem .3rem; }
table.tight-priority td[data-col="priority"] .chipword { display: none; }
table.tight-priority td[data-col="priority"] .chipmark { margin-right: 0; }
table.tight-priority td[data-col="priority"] .chip.pri { padding: .1rem .3rem; }
/* And the chevron the cell's chip reserves goes with the word. It is reserved so
   that opening the picker moves nothing, which is a promise about a column wide
   enough for the word; a column down to its mark has nowhere to keep it, and the
   reserve alone hung the priority chip 4px out of the cell. (0,4,2), over the
   reserve's `td.edit > .chip > .rungpick-chev` at (0,3,1). */
table.tight-status td[data-col="status"] > .chip > .rungpick-chev,
table.tight-priority td[data-col="priority"] > .chip > .rungpick-chev { display: none; }

/* One grid for both rows: the row's name, then one column per rung. Each list is
   `display: contents`, so its keys are the grid's own items and a key in one row
   sits over the key under it in the other. Each column is as wide as the wider of
   its two words and no wider — an earlier attempt padded every key to the widest
   word in EITHER row, which put a hand's width of nothing between Done and
   Shelved.
   The column count is the STATUS ladder's, because it is the longer of the two
   lists. It was the literal `5` until status grew a sixth rung, and both ways of
   leaving it wrong were measured in Chrome at 1400px: at `repeat(5)` the sixth
   status key wrapped to a THIRD row and sat under the word STATUS, and at
   `repeat(6)` — the obvious fix — the grid became seven columns, priority's name
   and its five keys exactly filled row 1, and auto-placement put the word STATUS
   in row 1 column 7 with the whole status row shifted one cell left.
   `grid-column: 1` on the name is what actually holds the shape: it forces each
   list to start a new row, so the two rows stay two rows whatever their lengths
   are. That is the part that was missing, and it is the part that made this a
   grid that only READ as a table while the two lists happened to be the same
   length — three reported rounds of "the legend is not aligned"
   (`design/QUEUE.md` §7.5), each of which this arrangement would have survived.
   Measured, not eyed, in `test_the_legend_is_two_rows_and_the_keys_line_up`. */
.legends { display: inline-grid;
           grid-template-columns: auto repeat({{ statuses|length }}, max-content);
           gap: .2rem .9rem; align-items: center; justify-items: start;
           margin: .75rem 0 0 auto; }
.legends .legendname { grid-column: 1; }
/* On its own — the timeline's markings key — a legend is still one flex row.
   Only inside the grid does a list hand its keys over, and only the graph's two
   rows are in one. */
.legend { display: flex; flex-wrap: wrap; gap: .25rem 1rem; align-items: center;
          list-style: none; margin: .75rem 0 0; padding: 0;
          font-size: 12px; color: var(--muted); }
.legends .legend { display: contents; }
.legend li { display: flex; align-items: center; gap: .35rem; font-size: 12px;
             color: var(--muted); }
/* border-box so a key that carries a border is the same 20x12 as one that does
   not: every status swatch grew a border with the shapes it keys, and on
   content-box the row of keys came out at three different heights.

   12 and not 11, which is the thickest border's doing: a 6px border top and
   bottom is 12px of border, and border-box cannot shrink a box below what its
   own borders need — so the very-high key stood one pixel taller than the other
   nine and the two rows sat off each other by that pixel. */
.legend .swatch { width: 20px; height: 12px; border-radius: 2px; flex: none;
                  box-sizing: border-box; }
/* inline-flex on the span only. Two of these swatches are <svg>, where a flex
   display on the root would be laying out a replaced element as a box. */
.legend span.swatch { display: inline-flex; align-items: center; justify-content: center;
                      font-family: var(--font-sans); font-weight: 700;
                      font-size: 9px; line-height: 1; }
/* What the graph draws priority with, at the size the graph draws it. The five
   numbers are the SAME five in the node style, and they have to stay that way:
   a key that keys nothing is worse than no key, because it is believed. Only
   the ground is neutral — this says thickness and the row beside it says
   colour, and a priority key wearing a status ink would key both at once. */
/* The bars sit ON the box, the way a status glyph sits in its swatch — so the
   key is a small node rather than two things beside each other, and it carries
   both channels at once: the border is the thickness the node is drawn with and
   the meter is the same rung counted.

   ON and not IN. Inside, a 20x11 swatch with a 6px border has nothing left in
   the middle, and the first version of this bought the room by making the
   priority swatch 34x17 — a key row visibly larger than the status row beside
   it, and the two rows no longer level. jcanton, 2026-08-20: "the legend is again
   not vertically aligned and the boxes for priority are larger than those for
   status", and "the very_high has the bars not so visible".

   Absolutely positioned over the border, both rows are the same 20x11 and every
   rung shows its whole meter, thickest border included. */
.legend .swatch.pri { background: var(--surface); border-style: solid;
                      border-color: var(--fg); }
/* The mark inside the key is the mark on the drawing, at the size the key is.
   It sits ON the border rather than inside it, because a 6px border on a 12px
   swatch leaves nothing in the middle — the thickest rung was a box with its own
   meter squeezed out of it. */
.legend .swatch.pri .primark { display: flex; line-height: 1; }
.legend .swatch.pri-very_high { border-width: 6px; }
.legend .swatch.pri-high      { border-width: 4px; }
.legend .swatch.pri-medium    { border-width: 2px; }
.legend .swatch.pri-low       { border-width: 1.5px; }
.legend .swatch.pri-very_low  { border-width: 1px; }
/* Which of the two rows this is. Not a heading element: the rows are one
   sentence each about the same drawing, and a heading would put them in the
   document outline as sections of the page. */
.legend .legendname { font-weight: 600; letter-spacing: .04em;
                      text-transform: uppercase; font-size: 10px; }
{#- Fill, ink AND border: the shapes these key are bordered now, and a key drawn
    without the border is a key to a different shape — which on the light theme
    is the difference between a pale swatch floating on the page and the bar the
    reader is looking at. -#}
{% for s in statuses %}
.legend .swatch.st-{{ s }} { background: var(--st-{{ s }}); color: var(--st-{{ s }}-ink);
                             border: 1px solid var(--st-{{ s }}-line); }
{%- endfor %}
/* The key to a drawing and the count of what is in it, on one row. Both describe
   the picture below rather than control it, and the count is the short one, so it
   goes to the far end of the key's row instead of taking a row of its own — which
   on the graph and the timeline is the last row before the drawing starts.
   It wraps, because the timeline's markings key is six items wide: a count
   squeezed into the last 40px of a row is a count nobody reads. */
.keyrow { display: flex; flex-wrap: wrap; align-items: baseline; gap: .25rem 1.5rem;
          margin: .75rem 0 .25rem; }
/* Both children carry their own vertical margin for the rows they used to be.
   Inside a flex row those do not collapse, so the row would be as tall as the
   two of them stacked. */
.keyrow > .legend { margin: 0; }
/* The SECOND key hangs off the right end — jcanton, 2026-08-25, of the
   timeline's two: "left-aligned for status and right aligned the others". Written
   as an adjacent sibling and not as `:last-child`, which is also the FIRST child
   on a row that has only one key and would push a lone legend to the right edge
   for no reason anybody asked for. */
.keyrow > .legend + .legend { margin-left: auto; }
/* Nothing to fold off a phone, and nothing to say so. Same shape as the filter
   bar's summary and for the same reason — see `#controls .facetbox > summary`.
   `.keyrow` keeps its own top margin, so the folded box adds none of its own. */
.keyfold > summary, .windowfold > summary { display: none; }
/* The row a page's own controls stand in — grep `class="editbar`: the table's
   create link, the record page's Delete-and-views row in both modes, the cycle
   page's "add somebody" and its goal bar, the one row of the cycles index's
   create form. The rule was in _DETAIL_STYLE — which the cycle pages load and
   the table does not, so on the table it was a `<p>` with the browser's default
   margin and the create action sat in it as a bare inline link. */
/* `flex-wrap`, because the row now ends in the control that acts on it rather
   than in the last field: unwrapped, a narrow window squeezed three date boxes
   to make room for a button instead of putting the button underneath them. */
.editbar { display: flex; flex-wrap: wrap; gap: .4rem; align-items: center;
           margin: .4rem 0 1rem; }
/* A link that is a control. The only rule was `.tl-controls .button`, scoped to
   the timeline's filter bar, so the table's create link — which was, at the time,
   the one way to bring a record into existence from the UI — rendered as
   underlined blue text. That link is gone (the `+` row at the foot of the table
   replaced it); the rule is not, because the empty states still link to `/new`
   with it and so does the records list.
   `:visited` as well as the base state, because the shell colours every visited
   link with `a:visited`, which is (0,1,1) and would beat a bare `.button`: the
   button turned back into a link the moment somebody had used it once. Written
   in link-visited-hover order, so the states later in the list win the ties they
   are supposed to. */
/* ONE LOOK FOR EVERY CONTROL, and this is the only place it is written.
   jcanton, 2026-08-20: "buttons do not have consistent aesthetic: clear filters,
   the timeline zoom dropdown, the issues state dropdown, notes state, edit record
   are all grey and different from the newer buttons".

   They were grey because they were native — a `<button>` and a `<select>` with no
   rule get the operating system's own chrome, which matches nothing else here and
   changes between two machines looking at the same plan.

   The `<select>`s keep the caret the browser draws them, which is the one thing
   this rule cannot supply — the facet buttons on the table draw their own from
   two borders, and they can only do that because they are buttons rather than
   selects. Same ground, same border, same radius, native caret; that was the
   choice, made deliberately over converting four more controls into popups.

   THE RULE IS THE DEFAULT AND NOT A LIST. It was a list of ids and classes for
   half a day, and in that time it missed twenty of the twenty-eight controls on
   this site — the body preview, the dependency editor, the clear-filters button,
   the promote control, the icon picker, the table's own new-row button. jcanton
   found the first within the hour and asked the right question: "I thought we had
   managed to impose the style of buttons and dropdowns to be coherent across the
   entire app? why did that work?"

   (Named in prose rather than by id, and that is not fussiness: a static export
   is checked for the id of a control it must not carry, and a comment mentioning
   that id put it on the page and turned the check red.)

   It did not work, and a list is why. Every control added from now on would have
   had to be remembered into a selector three thousand lines from where it was
   written, and the failure is silent — the button simply looks like the operating
   system and nobody notices until they are looking at two of them side by side.

   So: every `button` and every `select` gets this, and a control that wants
   something else says so in its own rule. That inverts the burden onto the
   exception, which is the only place it can be paid attention to. A bare rule
   already beats this one on specificity — `.facetopen`, `#who button` and the
   half-dozen icon buttons all set `background: none; border: 0` and all of them
   are a class or an id, which outranks an element selector — so they keep the
   nothing they were drawn with, on purpose and by construction.

   `.field` outranks it too, which is what keeps a `<select>` that is a form field
   looking like a field: a text box is somewhere to TYPE and a control is
   something to PRESS. */
/* 3px and not the 2px this was written with. jcanton looked at the editor's
   toolbar, which had been drawing its own corner, and preferred it — so the
   toolbar stops being the exception and the app moves to its corner. One number,
   here, is what makes that a decision rather than a drift. */
button, select, .button, .button:visited {
  font: inherit; font-size: 13px; line-height: 1.4;
  padding: .2rem .7rem; border-radius: 3px; cursor: pointer;
  border: 1px solid var(--line-strong); background: var(--surface);
  color: var(--fg); text-decoration: none;
}
button:hover, select:hover, .button:hover { border-color: var(--accent);
                                            color: var(--accent); }
/* Every box somebody types into, in the page's own colours rather than the
   browser's. `background` and `color` only: the padding, border and radius of a
   text box are set where each of them is drawn — a search box, a cell editor and
   a form field are three different shapes — and what they had in common was the
   one thing nobody had set, so they were drawn in the UA's Field colour. That is
   white on every light `color-scheme`, which is why a colour scheme left every
   search box on the page a white rectangle. jcanton, 2026-08-20.

   Checkboxes and radios are excluded because their background IS the control:
   painting it is how a checkbox loses its tick. `accent-color` is what tints
   those, and the browser derives it from `color-scheme`, which every scheme
   sets. */
input:not([type="checkbox"]):not([type="radio"]), textarea {
  background: var(--surface); color: var(--fg);
}
::placeholder { color: var(--muted); opacity: 1; }
/* Apply and Reset on the timeline were a button and a bare link, which reads as
   one control and one afterthought. They are the same pair of scissors pointed
   two ways, so they are the same size and shape; only the fill says which one is
   the verb. */
.button.primary { background: var(--accent); border-color: var(--accent);
                  color: var(--on-accent); }
.button.primary:hover { color: var(--on-accent); opacity: .9; }
/* The way out of a filter, on every page that has one. Three pages were drawing
   this button themselves, which is three chances for the way out of a filter to
   look like something else. */
/* What is wrong with the query, beside the box it is in. `--sev-warn` and not
   `--sev-blocker`: nothing is broken, a sentence is half-typed — and the rows
   come back the moment the bracket is closed. */
#query-error { font-size: 12px; color: var(--sev-warn); align-self: center; }
/* Nothing of its own. It carried a full copy of the rectangle above — the same
   border, the same background, the same hover — and the copy is how it came to
   be the one control still drawn with the old corner after the line above moved
   to 3px. A control that wants the default says nothing. */
/* The save, on every page that draws a commit bar, and it is at the TOP of
   what it writes — jcanton, 2026-08-20, "move the create bar up top too,
   consistency!".

   The stickiness is what delivers reachability and the edge it sticks to never
   did: a bar that is on screen wherever you have scrolled to is as reachable
   from the head of a form as from its foot. So the edge is free to be the one
   that puts the controls where the eye already is — under the button that opened
   the edit, beside the record's identity, which is where the detail page put
   Save and Cancel when Edit moved up there.

   `bottom: auto` is as load-bearing as `top`: with both set the browser keeps
   the first and the bar stays at the foot.

   Defined here rather than per page because four pages draw one — the record
   page, the create form, the cycle page and the served graph, the set
   `test_every_commit_bar_sticks_to_the_same_edge_and_one_rule_decides_it`
   resolves by rendering each of them — and four copies of a commit bar is four
   answers to "have I saved this yet". It was per page for half of it, and that
   is exactly how the create form and the cycle page came to have a bar stuck
   to neither edge: `#commitbar { top: 0; bottom: auto }` was written for the
   detail page and put in `_DETAIL_STYLE`, which more pages load than draw a
   bar — so two pages whose bar was still last in the markup lost `bottom: 0`
   to it and became a plain block at the foot, off screen from the top of a
   form that scrolls. Measured in Chrome at 1400x900 before the move: 1178px
   down the create page and 1113px down the cycle page, with nothing on screen
   at all. */
.commitbar {
  /* Under the suggestion popup (20) and under the shell's banner (40): a bar
     that is always on screen is always in front of something. */
  position: sticky; top: 0; bottom: auto; z-index: 10;
  /* `display: flex` beats `[hidden]`'s `display: none` — the attribute is a UA
     rule and this is an author one. Every menu on the table page opened on load
     the day that was forgotten, so it is spelled out here. */
  display: flex; gap: .6rem; align-items: baseline; flex-wrap: wrap;
  margin: 1.5rem 0 0; padding: .5rem .75rem;
  background: var(--surface); border: 1px solid var(--line); border-radius: 3px;
}
.commitbar[hidden] { display: none; }
/* Unsaved work is a warning, not decoration: this is the state in which closing
   the tab loses something. */
.commitbar.dirty { border-color: var(--warn); }
#unsaved { font-size: 12px; color: var(--muted); }
.commitbar.dirty #unsaved { color: var(--warn); font-weight: 600; }
/* The shape is the shared rule above. What is left here is what only Save has:
   the two states that say whether pressing it would do anything. */
#save:disabled { color: var(--muted); border-color: var(--line-strong); cursor: default; }
#save:not(:disabled) { border-color: var(--accent); color: var(--accent); }
/* What the status chosen in this form will make the server refuse it without.
   A warning colour because it is a refusal waiting to happen, and a word rather
   than an asterisk because an asterisk means "required" only to people who have
   already been told. */
.req { font-size: 11px; letter-spacing: .04em; text-transform: uppercase;
       color: var(--sev-warn); font-weight: 600; }
/* Inside the body, not above it or beside it: an empty table with the message
   somewhere else is still a header row over a void. Two tables draw one now —
   the plan's rows and the people's — so the shape of "there is nothing here"
   lives with the button that gets you out of it. */
tr.nothing td { padding: 2.5rem .5rem; text-align: center; }
tr.nothing .headline { margin: 0 0 .25rem; color: var(--fg); font-size: 15px; }
tr.nothing .hint { margin: 0 0 .75rem; }
/* What a 409 comes back with: the file, and every field that disagreed, one per
   line. `pre-wrap` because it is a report rather than a sentence, and the rule
   down the side because it is the one answer that means the save did not land.
   It was in _DETAIL_STYLE, which the table does not load — so the table's copy
   of the same box collapsed into one run of unstyled text. */
#conflict, #row-conflict { border-left: 3px solid var(--danger); padding: .5rem .8rem;
                           margin-top: 1rem; white-space: pre-wrap; font-size: 13px; }
/* Anything long in that box is folded — jcanton, 2026-08-24: the draft-versus-room
   report "pushes the editor window up and reduces its height". `white-space:
   pre-wrap` above is what makes the box as tall as its contents, which is right
   for a sentence and wrong for a document, and the one message that carries a
   whole draft was costing the editor nine hundred words of room.

   The fold is a `<details>`, so shut it is one line and there is nothing here to
   size. OPEN it is capped and scrolls INSIDE itself, which is the half that
   matters: without the cap, opening the fold puts the page back exactly where it
   was. 14rem is about ten lines — enough to recognise your own writing, short
   enough that the editor keeps the screen.

   `white-space: pre` and not `pre-wrap` on the payload: a draft is somebody's
   markdown and its line breaks are theirs, so it scrolls sideways rather than
   being re-wrapped into a shape they did not write. The box's own `pre-wrap`
   would otherwise inherit down into it. */
#conflict details { margin-top: .5rem; }
#conflict summary { cursor: pointer; font-weight: 600; }
#conflict details pre { margin: .4rem 0 0; max-height: 14rem; overflow: auto;
                        white-space: pre; font-family: var(--font-mono);
                        font-size: 12px; background: var(--surface-2);
                        padding: .4rem .5rem; border-radius: 3px; }
/* Above everything a page can stick to its own edges — the cycle page's commit
   bar sits in exactly this corner — because news that the plan moved under you
   is the one thing on screen that must not be behind something else. */
#moved { position: fixed; right: 1rem; bottom: 1rem; z-index: 40;
         background: var(--accent); color: var(--on-accent);
         padding: .5rem .8rem; font-size: 13px; border-radius: 3px; }
#moved a { color: var(--on-accent); }
#moved .sha { font-family: var(--font-mono); opacity: .7; }
/* The plan is incomplete, and the page must not be able to look complete. Drawn
   with the blocker severity's own tokens rather than a fourth colour of its own:
   a file that is not a record is the most blocking thing this repository can
   hold, and it should read as the same kind of thing as the mark on a row that
   is missing a required field — the same vocabulary, one level up, about the
   plan instead of about a record. */
.unreadable { border-left: 3px solid var(--sev-blocker); background: var(--sev-blocker-soft);
              padding: .6rem .8rem; margin: 0 0 1rem; font-size: 13px; }
.unreadable .headline { margin: 0 0 .35rem; font-weight: 600; color: var(--fg); }
.unreadable ul { margin: 0; padding-left: 1.1rem; }
.unreadable li { margin: .15rem 0; }
/* A path is a thing you type back into a terminal, so it is set in the face the
   rest of the app sets identifiers in. `overflow-wrap` because the reason beside
   it is a sentence of unbounded length and the box is as narrow as the window: a
   phone at 360px would otherwise scroll the whole page sideways. */
.unreadable code { font-family: var(--font-mono); }
.unreadable li, .unreadable .headline { overflow-wrap: anywhere; }
.unreadable .hint { margin: .35rem 0 0; color: var(--muted); }
/* The pile banner: `.unreadable`'s strip — same position, same shape — one
   severity down, in the warn pair, because while it shows the store is still
   taking writes; the blocker moment is the 503, which arrives with its own
   sentence on the save itself. Loud is the strip's job here, wallpaper the
   risk, and what guards against wallpaper is `showPile`'s threshold, not a
   quieter colour. Cascade: no rule in this sheet or any page's matches a bare
   div child of #main — the id at (1,0,0) is the only source for every property
   except `[hidden]`'s UA `display: none`, which wins while the attribute is
   present exactly as it should (checked with tests/cascade.py, not assumed). */
/* **The row under the pointer, on every table in the app.** Here rather than in
   any one page's sheet because there are five of them — the records list, the
   table, the people page's roles, the cycle's roster and its betting table — and
   only this stylesheet is on all five. A rule per table is five chances to draw
   the same idea four different ways.

   **On the cells and not on the `<tr>`**, which is the same lesson `tr.can-hold`
   already paid for: the table's two frozen columns paint an opaque background of
   their own so the rest of the table can pass underneath them, so a colour on
   the row is drawn *under* the id and the title and those two cells are the ones
   that do not answer.

   **`background-image` and not `background`, and this is the part worth reading.**
   A colour would have to WIN against every ground these cells already carry —
   the frozen `--surface`, `td.sev-cell-blocker`, `td.inherited`, `td.waiting`,
   `tr.context` — and winning means erasing them: hover a blocked row and the
   thing the row is telling you goes away exactly while you are pointing at it. A
   translucent image is a different property, so the cascade never puts the two in
   competition. Each cell keeps its own `background-color` and takes the wash on
   top, and because the wash is over an opaque colour the frozen columns stay
   opaque and nothing shows through them.

   The `#main` is deliberate and it is doing one job: `background:` is a shorthand
   that also sets `background-image: none`, so every one of those rules is a
   competing declaration for this property at its own weight —
   `td[data-col="blocked_by"].waiting` is (0,2,1) and would beat a bare
   `tbody tr:hover > td` at (0,1,3). With the id this is (1,1,4) and the wash
   paints on every cell of the row or on none, which is the only version of this
   that is not a puzzle. Every table in the app is inside the page's one main element.

   `@media (hover: hover)` because a touch device has no pointer to follow and
   keeps the last-tapped `:hover` until something else is tapped — a phone would
   otherwise be left with one row lit for no reason, which is a highlight that
   means the opposite of what this one means. */
@media (hover: hover) {
  #main tbody tr:hover > td,
  #main tbody tr:hover > th {
    background-image: linear-gradient(var(--row-hover), var(--row-hover));
  }
}
#pile { border-left: 3px solid var(--sev-warn); background: var(--sev-warn-soft);
        padding: .6rem .8rem; margin: 0 0 1rem; font-size: 13px; font-weight: 600;
        overflow-wrap: anywhere; }
/* **Sixteen pixels, because below sixteen Safari zooms.** Focus a control whose
   text is smaller than 16px on iOS and the browser scales the whole page up to
   make it legible — and it does not scale back when the control blurs. The
   reader is left on a page 1.2x too wide, scrolling sideways through a layout
   that fitted a moment ago, and nothing on screen says what happened or how to
   undo it. Measured on this app at a 390px viewport: the search box is 13px, the
   scheme picker 12px, the timeline's two date boxes and its zoom 13px, and the
   cycle page's rate and bet boxes 13-14px. Every read surface has at least one.

   `input, select, textarea` and deliberately not `button`: the zoom is a
   text-entry behaviour, and the editor's sixteen 12px marks are a toolbar that
   16px would break onto three rows to fix a problem it does not have.

   A `maximum-scale=1` viewport would also stop it, and it is the wrong fix — it
   takes pinch-zoom away from everybody to spare a reader one surprise, which is
   the accessibility floor traded for a layout.

   `!important` for the same reason the block below it is important, and the
   comment there is the one to read: each page's stylesheet is inlined immediately
   after this block, so `.tl-controls input` (0,1,1) beats a bare `input` (0,0,1)
   on specificity AND takes every tie on order. Importance is what is left.
   Resolved against the real sheets, not assumed.

   40rem is the app's one narrow breakpoint — the width `.marks` already wraps
   at — and a second number meaning "narrow" is two numbers to keep in step. */
/* **A table with no fit of its own would rather scroll than wrap.** jcanton,
   2026-08-26: "the /table table renders well, without newlines and scrollable
   content, but all other tables do not: they introduce newlines and do not
   scroll horizontally. can you make them all like the /table table?"

   `/table` is the only one with a measured column fit — `fitWidths` sizes every
   column from its content and sheds what will not go, which is a few hundred
   lines of arithmetic this table's own file explains. The other four have
   `width: 100%` and let the browser wrap: at 390px that turns a login into three
   lines and a title into six, and every row on the screen grows to match, so a
   roster of five people is a page and a half of stacked syllables.

   These four take the other half of what `/table` does and none of the fit:
   size to the CONTENT and scroll inside the box they are already in. All four
   were already in a scroller — `.table-scroll` for the records list and the
   roles table, `.sideways` for the cycle's two — and none of them ever scrolled,
   because a table told to be 100% wide always fits.

   `min-width: 100%` beside `max-content`, or a table narrower than the phone
   stops short of the right edge and reads as a column of something.

   A class and not `.table-scroll table`, because `#rows` is in a `.table-scroll`
   too and it is the one table this must not touch: its widths are set inline by
   the fit, and `white-space: nowrap` on its cells would undo the clamped columns
   it draws instead of wrapping. Named for what these tables ARE rather than for
   what the rule does to them. */
@media (max-width: 40rem) {
  table.unfitted { width: max-content; min-width: 100%; }
  table.unfitted th, table.unfitted td { white-space: nowrap; }
}
/* `phone` is `env.PHONE`: below 40rem, or a touch screen under 32rem tall — a
   phone on its side, which is wider than 40rem and has least room of all. */
@media {{ phone }} {
  input, select, textarea { font-size: 16px !important; }
  /* The scheme picker was a select and grew with the rule above, which kept it
     a target a thumb can hit. It is a button now and does not match it. 13px
     and not the 16 it was: 23.4px tall beside the 22px toggle, where 16 made it
     27.6 and the tallest thing in the footer. */
  .schemepick .rungpick { font-size: 13px; }
  /* The search box is `min-width: 16rem`, which was 256px of 13px text and is
     256px of 16px text — the same box holding a fifth fewer characters, so
     "Search titles, tags, PRs, people" came back from this change clipped at
     "peopl". A minimum is the wrong shape for it here anyway: on a page 350px
     wide there is nothing else on the row and no reason for the box not to be
     the row. `min-width: 0` first, or the 16rem floors the 100%. */
  #q { width: 100%; min-width: 0; box-sizing: border-box; }
  /* The handle for the filter fold, and the only width at which the box is ever
     closed. It reads as a control rather than as a heading — the marker is the
     browser's own triangle, and the whole row is the hit target, which is the
     one control on a phone that has to be easy to hit with a thumb. */
  /* `list-item` and NOT `flex`, and it is the difference between a control and
     a caption. A `<summary>` draws the browser's own disclosure triangle because
     its default display is `list-item`; setting `display: flex` — which is what
     this was, to put the count beside the word — takes the marker with it, and
     what is left is the word FILTERS in muted small caps over nothing, which
     reads as a heading for a section that is not there. There is no other mark
     on the page saying the row can be opened.

     The triangle is the browser's rather than a glyph or a drawing of one, for
     the reason `.rowgrip` gives about `⠿`: a character outside the vendored
     latin subset is a tofu box wherever the webfont did not land, and a marker
     that is sometimes a box is worse than none. This one is also the shape every
     other `<details>` the reader has ever opened uses, and it turns on its own.

     The count beside the word is an inline span, which needs no flex to sit
     there — `gap` was the only thing flex was buying and a space is enough. */
  #controls .facetbox > summary {
    display: list-item; list-style-position: inside;
    padding: .45rem .1rem; margin-top: .35rem; cursor: pointer;
    font-size: 11px; color: var(--muted);
    text-transform: uppercase; letter-spacing: .04em;
  }
  #controls .facetbox > summary .facetboxname { margin-left: .2rem; }
  /* What is set, said in the closed state. `--accent` and not the muted ink
     beside it, for the same reason `.facet.chosen` is accented: a count that
     reads at the weight of the word next to it is a count nobody notices, and
     the whole risk of folding this away is a filter somebody forgot. */
  #controls .facetbox > summary .facetboxsaid { color: var(--accent); margin-left: .35rem; }
  #controls .facetbox > summary .facetboxsaid:empty { display: none; }
  /* The footer holds the corner on a phone — see `stowCorner`. Still one line:
     what does not fit is folded into `#buildmore` rather than wrapped onto a
     second one. `margin-left: auto` is the corner's own rule and still right
     here. The corner comes after everything but the fold, so it pushes the
     controls away from the version, the plan's sha, Help, Shortcuts and Report
     issue. */
  #build { gap: .5rem .75rem; }
  /* The fold's `⋯` is a target and was 22x16, two pixels from the theme
     toggle: the one control on the row a thumb is sent to when the row runs out
     of room. As big as the toggle's 22px circle, and centred like it. Under
     WCAG 2.5.8's 24px, and a target by its spacing instead: the row's .75rem
     gap keeps a 24px circle on either clear of the other. Both were 28px, and
     with the picker they made the footer 38.6px where the words need 27. */
  #buildmore > summary {
    display: flex; align-items: center; justify-content: center;
    min-width: 22px; min-height: 22px; padding: 0;
  }
  /* The nav loses the element that was forcing it wide, so what is left is
     links. Nothing else changes: they were already wrapping. */
  #build .corner { font-size: 13px; }
  /* The mark alone: the nav already wraps here, and the name is in the tab. */
  .planname { display: none; }
  /* The key's handle and the window controls', drawn as the filter bar's is. One
     phone, one way of folding something away, so the second and third cost no
     learning. */
  .keyfold > summary, .windowfold > summary {
    display: list-item; list-style-position: inside;
    padding: .45rem .1rem; cursor: pointer;
    font-size: 11px; color: var(--muted);
    text-transform: uppercase; letter-spacing: .04em;
  }
  /* Window and Key share a row while both are shut. They were a 31px row each,
     and on a phone on its side that second row was most of what pushed the
     timeline's footer off the screen. An open one is a block again, so what it
     holds still drops in underneath its own handle rather than beside the
     other's. */
  .windowfold:not([open]), .windowfold:not([open]) + .keyfold:not([open]) {
    display: inline-block; margin-right: 1.5rem;
  }
}
/* The furniture a phone on its side cannot spare. 390px is the whole window
   there, and a sentence about how to drag is the one line above the plan that
   says nothing about the plan — the reader turning the phone has already read
   it upright. */
@media {{ short_phone }} {
  #controls .aside > .hint { display: none; }
}
/* A reader who has told their operating system they want less motion gets none.
   It is a system setting and not a preference this app keeps, so there is no
   toggle for it and nothing in `remembered` — the browser answers, every page.

   One blanket block rather than a `transition: none` beside each animated rule the
   app owns, because the next person to write a transition will not come back here
   to add it. There are two: `#grip::before`, the width handle's fade on the
   record page and the create form, and `.hill-ball`, which rolls between its
   stops when a status changes and
   is in this shell and therefore on every page. `test_the_app_moves_in_two_places`
   is the inventory, and it is a tripwire rather than a ban — what a new one has to
   pass is that it is inside this block's reach and not on a canvas.

   `!important` is load-bearing rather than shouting. Each page's own stylesheet is
   inlined immediately below this block, so a page rule is *later* in the sheet and
   takes every tie on order — which is precisely what the grip's rule does at equal
   specificity. Importance is the only thing that outranks it, and the browser test
   for this asks about that exact rule so the ordering is proved rather than
   assumed.

   `.01ms` and not `0s`: a zero-duration transition never fires `transitionend`, so
   a listener waiting on one would wait for good. Nothing waits today; the block
   should not be the reason the first one hangs.

   CSS does not reach a canvas. The graph is cytoscape, whose layout runs with
   `animate: false` — its default, and `LAYOUT` does not turn it on. Turning it on
   means reading the media query in JavaScript, because this block cannot. */
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    transition-duration: .01ms !important;
    animation-duration: .01ms !important;
    animation-iteration-count: 1 !important;
    scroll-behavior: auto !important;
  }
}
{{ style }}
</style></head><body>
<a class="skip" href="#main">Skip to the content</a>
{#- One `<a>` per row of `_NAV`, and the row already carries whether it is the
    page you are on. Six hand-written links were six places to forget the mark;
    the mark is `aria-current="page"` and the stylesheet draws from that attribute
    and from nothing else, so what a screen reader announces and what a reader
    sees cannot come apart. Whitespace between the links is a whitespace-only text
    node in a flex container, which is not a flex item and draws nothing. -#}
{#- The plan's mark and name, first in the nav, and a link home. jcanton,
    2026-11-24: the tab was the only place the plan was named and a full-screen
    window shows no tab; then, on seeing it, "instinctively I'd like to click it
    to go to a home page". Home is Records, the page the tool opens on. No
    `data-keys`: Records already answers to its letter, and one letter is one
    place. `--plan` is the plan's colour for the bar's own rules, already held
    to `#rrggbb` by `model.plan_colour`. -#}
<nav style="--plan: {{ plan_colour }}"><a class="planmark" href="{{ links.records }}">
  {{- mark }}<span class="planname">{{ plan }}</span></a>
<span class="navsep" aria-hidden="true"></span>
{%- for item in nav %}<a href="{{ item.href }}" data-keys="go-{{ item.key }}"
  {%- if item.current %} aria-current="page"{% endif %}>{{ item.label }}</a>
{% endfor %}<span class="corner">
{#- Edits kept in this browser while the network is away (design/offline.md).
    First in the corner, because it is the one thing in it that is news, and in
    the nav rather than the footer because the footer is off-screen on most
    pages and the point is that you cannot miss it. Drawn hidden and filled by
    `drawOutbox`; live pages only, since a rendered file never keeps a save. -#}
{% if live %}<div id="outbox" hidden><button type="button" id="outboxgo"
  aria-expanded="false" aria-controls="outboxlist"></button>
<div id="outboxlist" role="region" aria-label="Edits kept in this browser" hidden></div></div>
{#- The switch between the team's openproj and this laptop's (design/offline.md).
    On the team's, a link that appears only in a browser that has a laptop copy;
    on a laptop's, a mark that is always there, so nobody forgets which one they
    are writing to. Both filled by the sender's script below, and the link is
    made there too rather than drawn hidden: the nav's links are its views, and
    every test that reads them would count an empty one. -#}
<span id="laptop" role="status" aria-live="polite" hidden></span>
{% endif -%}
{#- Who you are, and the only way in from the page. Reads are public here by
    design, so nothing forces a sign-in and nothing ever offered one: `/login`
    existed and was reachable only by typing it into the address bar, and a write
    answered "sign in to make changes" with no way to do that.

    Drawn empty and filled by the script below, because the shell is rendered by
    eight entry points and threading a viewer through all eight is eight chances
    to forget — and the static export, which has no server and no session, must
    end up with nothing here at all. It does: the fetch fails over file:// and
    this stays hidden. -#}
<span id="who" hidden></span>
{#- Between the two, because that is the order they are reached for: who you are,
    then which palette, then how bright.

    A button and a list (the status picker's `rungpick`), not a native select.
    On macOS every browser opens a select's menu with the chosen option over the
    control, so with the last scheme chosen the menu opened nine rows up, above
    the top of the window. The list is placed by `rungPlace`, under the button. -#}
{#- `aria-label` and not a wrapping label with hidden text: this app's rule is
    that every control is named where a reader can find the name, and the check
    that holds it (`test_every_control_on_the_cycle_page_has_a_name`) reads the
    served markup. A label whose only text is invisible is a name for one of the
    two readers. -#}
<span class="schemepick">
  <button type="button" id="scheme" class="rungpick" value="" title="Colour scheme"
          aria-label="Colour scheme" aria-haspopup="listbox" aria-expanded="false"
          aria-controls="schemes"><span class="schemeface"><span
          class="chipword">openproj</span><span aria-hidden="true">openproj</span>
          {%- for family in families %}<span aria-hidden="true">{{ family.label }}</span>
          {%- endfor %}</span><span class="rungpick-chev" aria-hidden="true"></span></button></span>
<button type="button" id="theme" data-mode="follow">
  {#- Drawn, not typed. The three were the characters U+25D0, U+2600 and U+263E,
      and none of them is in Inter, so each came from whichever fallback font the
      system had, with its ink wherever that font put it in the em box: off
      centre in the circle, and by a different amount for each (jcanton,
      2026-12-11). Each drawing's ink is centred on 8,8 of its own grid. -#}
  <svg class="follow" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.25"
    fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 1.75a6.25 6.25 0 0 0 0 12.5z"
    fill="currentColor"/></svg>
  <svg class="light" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="3"
    fill="currentColor"/><path d="M8 1v2M8 13v2M1 8h2M13 8h2M3.05 3.05l1.41 1.41
    M11.54 11.54l1.41 1.41M3.05 12.95l1.41-1.41M11.54 4.46l1.41-1.41"
    stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>
  {#- The crescent's ink runs 0.3 units further left than right of its outer
      circle's centre, so that centre is at 8.3 and not 8. -#}
  <svg class="dark" viewBox="0 0 16 16" aria-hidden="true"><path
    d="M8.78 2.02A6 6 0 1 0 13.69 10.63A5 5 0 0 1 8.78 2.02z" fill="currentColor"/></svg>
</button></span></nav>
{#- The home for a message on the pages that have nowhere to put one. Every page
    that announces anything had a `#state` of its own and every one of those was
    inside `{% if editable %}`, so a page you can only read carried no live
    region at all — and a save, a refusal or an explanation that is only drawn is
    one nobody is told about. -#}
{#- One card, three views. The timeline had it and it was good; a graph node
    carries a title and a status glyph and nothing else, and the table's title is
    the one cell whose field — the shaping document — is not on the row at all.
    Drawn from the shell because it is one component: `appetite_weeks` reading as
    three different numbers on three pages is what this codebase has already paid
    for once.

    Outside `live`, which is the block below: a rendered file has no server to
    stream from and every page here draws a card. The first version of this was
    inside it, so the static export — the copy somebody reads on a train, and the
    one that most needs a way to see what a row is about without opening
    seventeen documents — had nowhere to draw one. -#}
<div id="card" role="tooltip" hidden></div>
{#- Before the script that finds it, and not at the end of the body where a
    fixed-position overlay would naturally live: `const CARD = getElementById`
    runs while the parser is here, and an element further down the document does
    not exist yet. It was further down, so `CARD` was null on every page and
    every view drew nothing — in a browser. The shim parses the whole file before
    running anything and answered that the card was fine. -#}
<p id="announce" class="sr-only" role="status" aria-live="polite"></p>
{#- The vocabulary every page draws words from. A `<script type=application/json>`
    and not a template variable inside the script, because that is how every other
    payload on this site travels and it is the one shape `test_no_page_is_assembled_by_substitution`
    already understands. -#}
<script id="words" type="application/json">{{ words|tojson }}</script>
{#- The two ladders' marks, beside the words and for the same reason: the card is
    drawn on the table, the graph and the timeline, and the graph has no `DATA`
    of its own — its payload is cytoscape elements — so a mark read from a
    page's payload is a mark the card carries on two of the three.

    `chipmarks` and not `marks`. The editor's toolbar owns `id="marks"` on the
    record page and the create form — it is the span the mark buttons are drawn
    into — and a second element of that id in the shell made
    `getElementById('marks')` answer with this block
    instead: the toolbar drew its buttons into a script tag, and the editor's own
    tests caught it as an SVG laid out at 0x0. -#}
<script id="chipmarks" type="application/json">{{ cardmarks|tojson }}</script>
{#- Where `owner/repo#N` is linked, per repository: `Links.pr_bases`, so the
    table's script looks a reference up and never spells a forge's URL itself. -#}
<script id="prbases" type="application/json">{{ links.pr_bases()|tojson }}</script>
{#- And what a URL is read back into a reference against: `Links.pr_rule`, for
    `prReference` below and the prs box. -#}
<script id="prrule" type="application/json">{{ links.pr_rule()|tojson }}</script>
{#- One list per field every picker on the page opens (`rung_picker`), and the
    picker itself in a template per field, for the editors a script builds: the
    table's cell and the edit card clone it rather than writing a second copy of
    the markup. Hanging off the body and fixed, so no scroll box or card clips it.
    Every row is the field's chip (`rung_chip`). -#}
<ul id="schemes" class="rungpop" role="listbox" data-vocab="scheme"
    aria-label="Colour scheme" hidden>
  <li id="schemes-0" role="option" data-value="" aria-selected="false">openproj</li>
  {%- for family in families %}
  <li id="schemes-{{ loop.index }}" role="option" data-value="{{ family.key }}"
      aria-selected="false">{{ family.label }}</li>
  {%- endfor %}
</ul>
{%- for field, list_id in rung_lists.items() %}
<ul id="{{ list_id }}" class="rungpop" role="listbox" data-vocab="{{ field }}"
    aria-label="{{ field|capitalize }}" hidden>
  {%- for word in rung_vocab[field] %}
  <li id="{{ list_id }}-{{ word }}" role="option" data-value="{{ word }}"
      aria-selected="false">{{ rungchip(field, word, rungchev) }}</li>
  {%- endfor %}
</ul>
<template id="rungpick-{{ field }}">{{ rungpick(field) }}</template>
{%- endfor %}
{#- The hill's geometry, beside them and for the same reason again. The detail
    page's hill is drawn in Jinja and the card's is drawn in JavaScript, and this
    is the one set of numbers both read: a second implementation of the curve is
    two pages disagreeing about where `ready` is, which is the mistake this
    codebase has already paid for once under the name `appetite_weeks`.

    `id="hill"` here and the `hill` variable the two forms render are different
    things: that one is the script that moves the ball, and this is the payload
    every page that can draw a card carries. -#}
<script id="hill" type="application/json">{{ hillgeom|tojson }}</script>
{#- Which named facts a card of each kind lists, and what to call each one. Beside
    the three above and for the third time the same reason: the card is drawn by
    three pages and only one of them has a payload that could answer this.

    It is `_editable_for`'s own answer, so the card lists exactly the fields the
    right-click box edits — see `card_facts` (`tokens.py`) for why that identity
    is the point and not a coincidence. -#}
<script id="cardfacts" type="application/json">{{ cardfacts|tojson }}</script>
{#- What the records on this plan are called, for the one row of a card that
    holds another record's id. Empty on every page whose own payload already
    names them — the table's `DATA.rows` is `index.plan` and the graph's nodes
    are its members — and filled by the timeline, which draws the work that has
    dates and therefore cannot name the project a task is filed under.

    Without it the same card said `Testing rank reproducibility` on two views and
    `pitch-0a0001` on the third, which is `in_progress` drawn three ways all over
    again. -#}
<script id="cardtitles" type="application/json">{{ cardtitles|tojson }}</script>
<script>
// Declared before the content, because the pages' own scripts are inside it and
// some of them announce while loading — the cycle page's receipt, the detail
// page's restored draft. A function in a later <script> is not hoisted into an
// earlier one, so defining this alongside the theme toggle below would have made
// those two messages a ReferenceError instead.
const ANNOUNCE = document.getElementById('announce');

// Stored text into markup, for every script on every page. Page scripts
// build markup by string concatenation out of a file in the plan repository,
// and a title, a login, a tag and an id are all sentences somebody typed: `<`
// opens a tag on everybody else's screen and `"` ends the attribute it is
// sitting in. This lived in the table's script and again in the timeline's,
// which is why the tooltip escaped the text of a chip and not the class beside
// it, and why the combobox — in a third script that had no copy at all —
// escaped nothing. One definition, declared before the content for the same
// reason `announce` is: two classic scripts share one global scope, so a second
// `const esc` anywhere on the page is a SyntaxError rather than a duplicate.
//
// Four characters and not five: `'` is never used to quote an attribute in this
// file, and `&` has to be in the list or `&amp;` in a title comes back out as
// `&` and the escaping is not idempotent.
const esc = value => String(value ?? '').replace(/[&<>"]/g,
  c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

// Every picture on this page of the drawing `id`, and the one question of it the
// pages ask: the record page and the slide view to judge a saved drawing,
// `refreshDrawing` to re-stamp it, the deck to know whether to swap. Three copies
// of it disagreed: one looked only inside a record's article, one matched the
// directory and one only the file name.
//
// By the resolved path and not the attribute: `_image` writes `links.repo + path`,
// so the page says `/drawings/…` where the news says the id, and a `?v=` from an
// earlier save hangs off the end. An inlined picture (the deck, the slide
// preview) has a `data:` address that names nothing, so its path is read off the
// `data-src` `_image` leaves beside it.
function drawingImages(id) {
  const tail = '/drawings/' + id + '.png';
  return [...document.querySelectorAll('img')].filter(img => {
    const named = img.getAttribute('data-src') || img.getAttribute('src') || '';
    try {
      return new URL(named, location.href).pathname.endsWith(tail);
    } catch {
      return false;
    }
  });
}
const showsDrawing = id => drawingImages(id).length > 0;

// Every picture on the page of the drawing `id`, asked for again.
//
// A re-save writes the same file and deliberately does not touch the body —
// the path is stable, which is the whole point of it (`design/drawings.md`,
// "Where the bytes live"). So nothing on the page has any reason to re-render:
// the preview beside the writing re-renders when the TEXT changes, the text did
// not change, and the `<img>` it drew earlier is still the same element holding
// the bitmap it decoded the first time. `/drawings/` answers `cache-control:
// no-cache` with an ETag and would serve the new bytes to anybody who asked.
// The bug was never the bytes or the headers. Nobody asked.
//
// **The `?v=` is what makes this an ask rather than a hope.** Assigning an
// identical `src` is a no-op, and even a freshly built element with the same
// URL may be answered from the memory cache without a revalidation — which is
// a thing browsers are allowed to differ on, and this had to work rather than
// work here (`design/probes/` has the house rule; a measured zero beats a
// reasoned one). A query string the server never reads cannot be answered from
// anywhere but the network. It lives only until the pane next re-renders and
// builds a clean `<img>`, by which time the fetch has already happened.
//
// Here and not beside the drawing editor, which it was: every page that can
// show a drawing can be told one was saved, and a page without this was a page
// that could only put the banner up for it. An inlined picture has no address to
// ask again and is left to the page that inlined it, which draws it again.
function refreshDrawing(id) {
  const stamp = Date.now();
  for (const img of drawingImages(id)) {
    let at;
    try {
      at = new URL(img.getAttribute('src') || '', location.href);
    } catch {
      continue;
    }
    if (at.protocol === 'data:') continue;
    at.search = 'v=' + stamp;
    img.src = at.href;
  }
}

// Every shortcut this page can have, from `render/keys.py`, which is the only
// place a key or its words are written. See `design/keyboard-shortcuts.md`.
const KEYS = {{ keys|tojson }};
const KEY_BY_ID = new Map(KEYS.map(entry => [entry.id, entry]));
// `macOS` from `userAgentData`, `MacIntel` from `platform`
const APPLE = /mac|iphone|ipad/i.test(
  (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '');
const ARROWS = {ArrowUp: '↑', ArrowDown: '↓', ArrowLeft: '←', ArrowRight: '→'};
const MAC_MODS = {Mod: '⌘', Ctrl: '⌃', Shift: '⇧', Alt: '⌥'};
const PC_MODS = {Mod: 'Ctrl', Ctrl: 'Ctrl', Shift: 'Shift', Alt: 'Alt'};

function keyName(token, chord) {
  if (token.startsWith('Digit')) return token.slice(5);
  if (ARROWS[token]) return ARROWS[token];
  return chord && token.length === 1 ? token.toUpperCase() : token;
}

// One alternative, as the reader's platform writes it: ⌘⇧E on a Mac,
// Ctrl+Shift+E elsewhere, and a sequence stays as typed, `g t`
function oneLabel(keys) {
  if (keys.includes(' ') || !keys.includes('+')) return keys;
  const tokens = keys.split('+');
  const last = keyName(tokens.pop(), true);
  const mods = tokens.map(mod => (APPLE ? MAC_MODS : PC_MODS)[mod]);
  return APPLE ? mods.join('') + last : [...mods, last].join('+');
}

// Which keymap the page's editor is in, set by the editor. One fact for the
// page and not an argument, because the tooltips, a later relabel and the sheet
// all have to agree on it.
let keySurface = 'default';
function setKeySurface(surface) {
  keySurface = surface;
  labelKeys();
}

// Under vim on Windows and Linux the registry's `vim` keys are vim's, and a
// tooltip naming one would name a key that scrolls
function keyLabel(id) {
  const entry = KEY_BY_ID.get(id);
  if (!entry) return '';
  if (entry.vim && keySurface === 'vim' && !APPLE) return '';
  return entry.keys.map(oneLabel).join(' or ');
}

// ARIA has a spelling for a chord and none for a sequence
function ariaKeys(id) {
  const entry = KEY_BY_ID.get(id);
  if (!entry) return '';
  const chords = entry.keys.filter(keys => keys.includes('+') && !keys.includes(' '));
  return chords.map(keys => keys.split('+').map(token =>
    token === 'Mod' ? (APPLE ? 'Meta' : 'Control')
      : token === 'Ctrl' ? 'Control'
      : token.startsWith('Digit') ? token.slice(5)
      : token.length === 1 ? token.toUpperCase() : token).join('+')).join(' ');
}

// The words a control already has, without a key suffix an earlier pass put on
const KEY_SUFFIX = /  \S.*$/;
function ownWords(element, entry) {
  const title = (element.getAttribute('title') || '').replace(KEY_SUFFIX, '');
  return title || element.getAttribute('aria-label')
    || [...element.childNodes].filter(node => node.nodeType === 3)
      .map(node => node.data).join('').trim()
    || entry.words;
}

// A container such as the table's body carries `data-keys` only to make its
// entries live on this page, so only a control is given a tooltip.
function labelKeys(root = document) {
  for (const element of root.querySelectorAll('[data-keys]')) {
    if (!element.matches('a, button, input')) continue;
    const id = element.dataset.keys.split(' ')[0];
    const entry = KEY_BY_ID.get(id);
    if (!entry) continue;
    const label = keyLabel(id);
    // Words alone when the key is not this page's, so a relabel can take one away
    element.title = label ? `${ownWords(element, entry)}  ${label}` : ownWords(element, entry);
    if (!label) { element.removeAttribute('aria-keyshortcuts'); continue; }
    const aria = ariaKeys(id);
    if (aria) element.setAttribute('aria-keyshortcuts', aria);
  }
}

function liveKeys() {
  return KEYS.filter(entry => entry.anywhere
    || document.querySelector(`[data-keys~="${CSS.escape(entry.id)}"]`));
}

// After every page script has built what it builds
addEventListener('DOMContentLoaded', () => labelKeys());

// --- The bare keys: `g` and a letter, `/`, `n`, `?` ---------------------------
//
// A key with no modifier is a character somebody may be typing, so it is a
// shortcut only when nothing that takes text has the keyboard and nothing on
// top of the page owns it. Matched on `event.key` and case-folded, the opposite
// of the editor's view chord: here the reader means the letter on the key, and
// `?` is Shift+' on Swiss-German and Shift+/ on US, which both deliver `?`.
const SINGLE_KEYS = 'openproj:single-keys';
let singleKeysOff = remembered.get(SINGLE_KEYS, 'on') === 'off';
function shortcutsOff() { return singleKeysOff; }

// The input types that take text, as an allowlist: a facet checkbox somebody
// just clicked keeps focus and must not swallow `g`
const TEXT_INPUTS = new Set(['text', 'search', 'email', 'url', 'tel', 'password', 'number',
  'date', 'datetime-local', 'month', 'week', 'time']);
function isTyping(target) {
  if (!target || !target.closest) return false;
  if (target.matches('input')) return TEXT_INPUTS.has(target.type);
  return !!target.closest('textarea, select, [contenteditable], .ace_editor');
}

// Something on top of the page that has the keyboard: a drawing, the record
// popup or right-click menu, a pinned card, a dialog other than the sheet, or
// the deck while it is presenting
function covered() {
  return cardPinned
    || document.documentElement.classList.contains('presenting')
    || !!document.querySelector('#pop:not([hidden]), .drawpopup, dialog[open]');
}

function quiet(event) {
  return event.ctrlKey || event.metaKey || event.altKey || event.isComposing || event.repeat
    || isTyping(event.target) || isTyping(document.activeElement) || covered();
}

const visible = element => !!(element && element.getClientRects().length && !element.hidden);
const firstVisible = selector => [...document.querySelectorAll(selector)].find(visible);
const goTargets = () => [...document.querySelectorAll('[data-keys^="go-"]')]
  .map(element => [KEY_BY_ID.get(element.dataset.keys), element])
  .filter(([entry]) => entry);

let goArmed = 0;
function goDisarm() {
  clearTimeout(goArmed);
  goArmed = 0;
  document.querySelectorAll('.gohint').forEach(badge => badge.remove());
}
function goArm() {
  const targets = goTargets();
  for (const [entry, element] of targets) {
    const badge = document.createElement('span');
    badge.className = 'gohint';
    badge.setAttribute('aria-hidden', 'true');
    badge.textContent = entry.keys[0].split(' ')[1];
    element.append(badge);
  }
  const back = KEY_BY_ID.get('go-back');
  announce('Go to: ' + [...targets.map(([entry]) => entry), ...(back ? [back] : [])]
    .map(entry => `${entry.keys[0].split(' ')[1]} ${entry.words}`).join(', '));
  goArmed = setTimeout(goDisarm, 1500);
}

// Pressed on their own before the letter they modify, so never the second key
const MODIFIER_KEYS = new Set(['Shift', 'CapsLock', 'Control', 'Alt', 'Meta', 'AltGraph']);

addEventListener('keydown', event => {
  if (MODIFIER_KEYS.has(event.key)) return;
  if (quiet(event)) { if (goArmed) goDisarm(); return; }
  const key = event.key.toLowerCase();
  if (goArmed) {
    goDisarm();
    // `g b` is the one sequence with no link behind it, so no badge either
    const back = KEY_BY_ID.get('go-back')?.keys[0] === `g ${key}`;
    const hit = goTargets().find(([entry]) => entry.keys[0] === `g ${key}`);
    if (!hit && !back) return;
    event.preventDefault();
    if (typeof window.unsaved === 'function' && window.unsaved()) {
      announce('Save or reset first');
      return;
    }
    if (hit) location.href = hit[1].href;
    else history.back();
    return;
  }
  // Before the switch, because the sheet is where the switch is
  if (event.key === '?') {
    event.preventDefault();
    openSheet();
    return;
  }
  if (singleKeysOff) return;
  if (key === 'g') {
    event.preventDefault();
    goArm();
  } else if (key === '/') {
    const box = firstVisible('[data-keys~="search"]');
    if (!box) return;
    // Prevented, which is also what keeps Firefox's quick find off it
    event.preventDefault();
    box.focus();
    box.select();
  } else if (key === 'n') {
    const control = firstVisible('[data-keys~="new"]');
    if (!control) return;
    event.preventDefault();
    control.click();
  }
});

// ⌘S on a page whose Save button is its own: pressed only when it is drawn and
// on, so there is never a second path to a save
function bindSaveKey(button) {
  addEventListener('keydown', event => {
    if (!(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey) return;
    if (event.key.toLowerCase() !== 's') return;
    event.preventDefault();
    if (visible(button) && !button.disabled) button.click();
  });
}

// --- The sheet ------------------------------------------------------------
// The dialog and its button are drawn after this script, at the foot of the page
const sheet = () => document.getElementById('keysheet');
const SHEET_SECTIONS = [['go', 'Go to'], ['page', 'On this page'], ['editor', 'Editor'],
  ['presenting', 'Presenting']];
let sheetReturn = null;

function openSheet() {
  const live = liveKeys().filter(entry => keyLabel(entry.id));
  const list = sheet().querySelector('.keylist');
  list.replaceChildren();
  for (const [section, heading] of SHEET_SECTIONS) {
    const entries = live.filter(entry => entry.section === section);
    if (!entries.length) continue;
    const block = document.createElement('section');
    const title = document.createElement('h3');
    title.textContent = heading;
    const rows = document.createElement('dl');
    for (const entry of entries) {
      const keys = document.createElement('dt');
      entry.keys.forEach((one, at) => {
        if (at) keys.append(' or ');
        const cap = document.createElement('kbd');
        cap.textContent = oneLabel(one);
        keys.append(cap);
      });
      const words = document.createElement('dd');
      words.textContent = entry.words;
      rows.append(keys, words);
    }
    block.append(title, rows);
    list.append(block);
  }
  document.getElementById('singlekeys').checked = !singleKeysOff;
  sheetReturn = document.activeElement;
  sheet().showModal();
}
addEventListener('DOMContentLoaded', () => {
  sheet().addEventListener('close', () => {
    if (sheetReturn && sheetReturn.focus) sheetReturn.focus();
    sheetReturn = null;
  });
  document.getElementById('keysheet-close').addEventListener('click', () => sheet().close());
  document.getElementById('keysbutton').addEventListener('click', openSheet);
  document.getElementById('singlekeys').addEventListener('change', event => {
    singleKeysOff = !event.target.checked;
    const kept = remembered.set(SINGLE_KEYS, singleKeysOff ? 'off' : 'on');
    document.getElementById('singlekeys-said').textContent = kept
      ? '' : 'This browser will not keep the choice; it applies to this page.';
  });
});

// How every search box on every page decides whether a needle is in a haystack.
//
// Declared here for the reason `esc` above is, and it is the same reason twice
// over: six search boxes and every completion popup on the site want this, and
// they are spread across FIVE scripts — `_FILTER_JS`'s `matches()` (table,
// timeline, graph, landing), the people page's own `apply()` and the betting
// table's `betSearch()` (both in `cycles.py`; the people box shares the control
// bar's markup but not its `matches()`, which is what made this list read four
// for a while), `attachSuggest`, and the editor's link picker. `_FILTER_JS` is
// included by five renderers and not by the record page or the create form, so
// putting these there would have forced a private second copy into the two
// pages that carry a combobox and no filter bar — which is exactly the
// divergence this pair was written to end: `smcl` finding a record in the table
// and nothing in the Parent picker on that record's own page.
//
// Spelled again in Python — `plain`, `sought`, `found` and `bare` in `query.py`
// — character for character the same walk, because the static export filters
// without a server and the server answers a link without a browser, so there
// have to be two. `test_the_two_matchers_agree_letter_for_letter` compares them
// by their answers.
//
// **Four ordinary names in the scope every page script shares, and five locals
// already shadow two of them**: `found` in `deck.py`'s `refresh`, `table.py`'s
// `draw`, `detail.py`'s `show` and `controls.py`'s `drawingsIn`, and `bare` in
// `controls.py`'s `foldInPullRequests`. Every one is inside a function body, so
// none of them is the SyntaxError a second top-level `const` would be and
// nothing is broken today. What they are is a trap for the next edit: inside
// those five scopes the name is a slide index, an array of rows, a boolean, an
// array of drawings and a `{value, label}` object, so `found(needle, hay)`
// written there is a TypeError at the keystroke rather than a failure at load.
// Left as they are because none of those five bodies has any reason to search —
// `draw` already filters through `matches()` — so renaming would be churn in
// four files to buy nothing. Anything added to them that DOES want this pair
// renames the local first.
//
// `[^a-z0-9]` and not a Unicode property class, and the reason is in `plain`'s
// docstring over there rather than repeated here: this string is walked by index
// below, and an index in this language counts UTF-16 code units while an index
// in that one counts code points. Deleting everything outside ASCII is what
// keeps the two walks from disagreeing about how far one emoji is. Spelling the
// class out also keeps this file compiling without a SyntaxWarning: `_SHELL` is
// a plain triple-quoted string and not a raw one, so a backslash here that
// Python does not know an escape for is an invalid escape sequence — silent to
// ruff, which selects E, F, I, UP and B while W605 lives in `W`, and fatal
// under `python -W error::SyntaxWarning`. Any regex written into this script
// wants its backslashes doubled, or wants writing without one.
const plain = text => String(text ?? '').toLowerCase().replace(/[^a-z0-9]+/g, '');

// `plain`, on the needle side, where a truncation has to become nothing.
//
// `plain` is a DELETION, and deleting from something short enough leaves a stub
// that is still a legal needle. Measured over the demo plan on 2026-08-28,
// before this existed: `C++` plained to `c` and kept 27 of 28 rows, `c#` the
// same, `Δt` plained to `t` and kept all 28, `I/O` plained to `io` and kept 10.
// Negated they were no better and no steadier: `not C++` and `not c#` left one
// row each, `not Δt` left NOTHING at all, and `not I/O` left 18 — three
// different wrong answers to one shape of typo. None of them said anything
// beside the box, because all four parse perfectly.
//
// So nothing survives a truncation that leaves fewer than three characters, and
// both halves are load-bearing: FEWER THAN THREE because what punctuation leaves
// behind answers far more than it was asked to — `c` out of `C++` kept 27 of 28
// rows and `io` out of `I/O` kept 10 — and AND SOMETHING WAS DROPPED so a
// short word typed with no punctuation in it is untouched — `ci` still finds the
// tag `ci`, while `c#` is two characters only because `plain` ate one.
// `some.cool` and `2-gpu` keep far more than three and are what they were.
//
// `kept !== lowered` and never a length comparison: `plain` only deletes, so the
// two ask the same question, and counting characters is the one thing this pair
// must not do across two languages — code points here, UTF-16 units there.
const sought = text => {
  const lowered = String(text ?? '').toLowerCase();
  const kept = plain(lowered);
  return kept.length < 3 && kept !== lowered ? '' : kept;
};

// 0 for no match, 1 for a substring, 2 for a subsequence. Truthy wherever a
// yes-or-no is wanted; a rank because the two capped completion lists show eight
// of what they find, so a weak match there can evict a strong one.
//
// Both arguments arrive `plain`ed. For the four filtering views the haystack was
// plained once on the server, in `searchable` (`index.py`), which is why nothing
// here ever normalises a row: the warning over that function — the same answer
// computed fifteen thousand times — is about exactly this loop.
function found(needle, hay) {
  // A term with nothing searchable left in it matches nothing, for the same
  // reason an unknown field does: a query that widens by accident is worse
  // than one that visibly empties. A stray `#` must not answer the plan.
  if (!needle) return 0;
  // The needle carries no space, so a substring can never cross a value.
  if (hay.includes(needle)) return 1;
  // Under four characters there is no subsequence tier at all. Four is `smcl`,
  // the shortest example jcanton gave, so it is the highest floor his ask
  // survives; re-measured against the narrowed haystack on 2026-08-28, after
  // the tiers were split. A floor of 3, over every three-letter needle the two
  // corpora offer, adds at worst 16 of `seed/`'s 28 rows (`a00`) and 11 of the
  // fixture's 26 (`ete`), with 2.2% and 3.3% of needles adding more than the
  // fifth of the plan the noise guard allows; a floor of 2 is worse again. It
  // would also buy nothing: `s_c_t` is refused by the GAP rule below, not by
  // this floor — `sct` skips `o`, `m`, `e` between the `s` and the `c` of
  // `somecooltitle`, three in a row, at every floor. The argument in full is
  // over `found` in `query.py`.
  if (needle.length < 4) return 0;
  // An all-digit needle never takes the subsequence tier. A number is copied off
  // a screen rather than remembered, so it is typed right or not at all, and read
  // loosely it is catastrophic: `1364` is a subsequence of `kilnlabkiln4py1234564`,
  // so `?q=1364` kept a record whose only pull request is #1234564. The widening
  // was asked for so `1364`, `#1364` and `kilnlab/kiln4py#1364` would all find the
  // same record; the substring tier above already does that.
  if (/^[0-9]+$/.test(needle)) return 0;
  for (let start = 0; start < hay.length; start++) {
    if (hay[start] !== needle[0]) continue;
    let at = 1, skipped = 0;
    for (let i = start + 1; i < hay.length; i++) {
      if (hay[i] === ' ') break;        // a value ended; a match may not cross into the next
      if (hay[i] === needle[at]) {
        at++; skipped = 0;
        if (at === needle.length) return 2;
      } else if (++skipped > 2) break;  // never skip more than two letters in a row
    }
  }
  return 0;
}

// How a bare word meets one record. The two tiers read different haystacks: a
// substring is looked for in `wide`, the whole blob a record is known by, and a
// subsequence only in `narrow`, its id and title alone.
//
// **The split is the point.** The ask was about a title, and a subsequence let
// loose on the rest of the blob stops answering it: over the demo plan, typing
// `operator` gave 27, 19, 5, 19, 5, 5, 5, 5 rows as the eight characters went
// in — the list QUADRUPLED on the fourth character and collapsed on the fifth.
// All 14 rows it gained on `oper` were subsequences, and 13 of them matched
// nothing but the reviewer login `hoopoegrove` — o, p, e, r with a letter
// skipped between each. It is 27, 19, 5, 5, 5, 5, 5, 5 now — but only over the
// demo plan. Over `tests/fixtures/corpus` it is 26, 5, 4, 5, 4, 4, 4, 4: one
// title long enough to hide `oper` in still adds a row on the fourth character
// and loses it on the fifth, so the claim is "monotone on the demo plan" and
// never "monotone". The argument in full is over `bare` in `query.py`.
//
// A login, a tag and a pull request are copied off a screen, so the substring
// tier already serves them and the loose tier only costs them. `nameable` in
// `index.py` builds `narrow`.
// Which column a table is sorted by, drawn the way the table page draws it: the
// head in bold, ▴ or ▾ in its `.dir`, and `aria-sort` for a reader who cannot see
// either. `th` is the sorted head, or null for none.
function sortHeads(table, th, descending) {
  for (const head of table.querySelectorAll('th[data-sort]')) {
    const here = head === th;
    head.classList.toggle('sorted', here);
    head.setAttribute('aria-sort', here ? (descending ? 'descending' : 'ascending') : 'none');
    const dir = head.querySelector('.dir');
    if (dir) dir.textContent = here ? (descending ? '▾' : '▴') : '';
  }
}

// A grip on the right edge of every head of `table`: drag it and the line between
// that column and the next one moves, remembered per browser under `key`;
// double-click any grip and the table lays itself out again. The table page's own
// grips are not this — they live inside its fit model, which clamps, sheds and
// re-proportions fourteen columns to the window — and the two tables this serves
// have no fit to keep in step with, so this is only the gesture.
//
// **The table stays as wide as the page** — jcanton, 2026-10-13. So a drag moves
// a line between two columns and never the table's right edge: what one column
// gains the next one gives up, and the last column has no grip at all, because
// its right edge is the page's. The widths are kept as SHARES of the table, not
// pixels, so a layout made in one window is the same layout in another one.
//
// Every column is frozen at the width it is DRAWN at when a drag starts, the
// table page's rule and for its reason: sizing one column of an automatic layout
// reflows all the others under the pointer. Sized by hand, a cell holds one line
// and ends what does not fit in an ellipsis (`.sized` in the stylesheet) rather
// than growing a second line. And nothing on a phone, where the record lists
// stop being columns at all.
function gripColumns(table, key) {
  // A table with no head row has no columns to grip — and the JS tests' DOM
  // shim, which builds no `tHead`, is the page this would otherwise throw on.
  if (!table || !table.tHead) return;
  const heads = [...table.tHead.rows[0].cells];
  const name = th => th.dataset.col || String(heads.indexOf(th));
  let shares = {};
  try { shares = JSON.parse(remembered.get(key) || '{}') || {}; } catch (e) { shares = {}; }
  const apply = () => {
    for (const th of heads) th.style.width = shares[name(th)] + '%';
    table.style.tableLayout = 'fixed';
    table.classList.add('sized');
  };
  const reset = () => {
    shares = {};
    remembered.forget(key);
    for (const th of heads) th.style.width = '';
    table.style.tableLayout = '';
    table.classList.remove('sized');
  };
  table.classList.add('gripped');
  heads.slice(0, -1).forEach((th, at) => {
    const grip = document.createElement('span');
    grip.className = 'grip';
    grip.setAttribute('aria-hidden', 'true');
    th.append(grip);
    grip.onclick = event => event.stopPropagation();
    grip.ondblclick = event => { event.stopPropagation(); reset(); };
    grip.onpointerdown = event => {
      event.stopPropagation();
      event.preventDefault();
      grip.classList.add('dragging');
      const drawn = heads.map(head => head.getBoundingClientRect().width);
      const whole = drawn.reduce((sum, width) => sum + width, 0);
      const next = at + 1;
      const share = widths => {
        heads.forEach((head, k) => {
          shares[name(head)] = Math.round(widths[k] / whole * 10000) / 100;
        });
        apply();
      };
      share(drawn);
      const from = event.clientX;
      const move = e => {
        // Neither column narrower than 40px, which is the table page's floor.
        const delta = Math.max(40 - drawn[at], Math.min(drawn[next] - 40, e.clientX - from));
        const widths = drawn.slice();
        widths[at] += delta;
        widths[next] -= delta;
        share(widths);
      };
      const stop = () => {
        grip.classList.remove('dragging');
        remembered.set(key, JSON.stringify(shares));
        removeEventListener('pointermove', move);
        removeEventListener('pointerup', stop);
      };
      addEventListener('pointermove', move);
      addEventListener('pointerup', stop);
    };
  });
  // Read back only when it still describes these columns: a list that has
  // gained or lost one since is laid out afresh rather than half by hand.
  // And only when it is shares at all: a hundred, give or take the rounding.
  const wide = getComputedStyle(table.tHead).display !== 'none';
  const total = heads.reduce((sum, th) => sum + (shares[name(th)] || 0), 0);
  if (wide && heads.every(th => shares[name(th)] > 0)
      && Object.keys(shares).length === heads.length && Math.abs(total - 100) < 1) apply();
}

function bare(needle, wide, narrow) {
  if (!needle) return 0;
  if (wide.includes(needle)) return 1;
  // `narrow` is `wide`'s id and title chunks and nothing more, so a substring of
  // it was already answered above and only the subsequence rank can be new here.
  return found(needle, narrow) === 2 ? 2 : 0;
}

// Today, in the reader's OWN timezone, as the `2026-08-28` a date box and the
// record files both hold. `toISOString` alone is UTC, so on a laptop east of
// Greenwich in the evening it answers tomorrow — a date somebody accepts without
// reading, because it arrived prefilled and it is nearly right.
//
// Here rather than in the table's script, which is where it was written and its
// only caller. Two surfaces prefill a date now — the table's missing-fields
// panel and the record page's own Save — and this is exactly the shape that gets
// one copy of an offset right and the other wrong, in a value nobody checks
// because it is almost always correct. Declared in the shell for the reason
// `esc` above is: every page has it, and a second `function today` in a second
// classic script on the same page is a SyntaxError rather than a copy.
function today() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000)
    .toISOString().slice(0, 10);
}

// The ladder the stylesheet actually has rules for, and `_status_class` in
// Python written once more in the language that draws the other half of these
// chips. Escaping an unknown status would be enough to make it harmless and
// would still put `class="chip st-&quot; onmouseover"` in the page: a class
// attribute names a rule, so a status nobody has heard of gets the rung the
// server would have given it rather than its own text.
const STATUS_RUNGS = {{ statuses|tojson }};
const stClass = status => STATUS_RUNGS.includes(status) ? `st-${status}` : 'st-ready';

// A floating box put at the pointer: 14px off the point, flipped to the other
// side of it when the box would otherwise cross the far gutter, and floored at
// 8px. Viewport coordinates, because the boxes this places are `position: fixed`
// on the body — a box placed in page coordinates sits where the pointer was
// before the page was scrolled.
//
// The hover card's own arithmetic until 2026-09-18, when the right-click menu
// (`design/context-menus.md`) turned out to need exactly it for a second
// body-mounted box beside the card. Extracted rather than copied into `pop.py`:
// an invariant written twice is guarded once, and what is guarded here is the
// floor — a box placed past the near edge has its own contents off the window,
// on the one element there is no way to scroll back into view.
function placeFloat(box, x, y) {
  const size = box.getBoundingClientRect();
  const left = x + 14 + size.width > innerWidth - 8 ? x - 14 - size.width : x + 14;
  const top = y + 14 + size.height > innerHeight - 8 ? y - 14 - size.height : y + 14;
  box.style.left = Math.max(8, left) + 'px';
  box.style.top = Math.max(8, top) + 'px';
}

// --- done without a pull request -------------------------------------------
//
// **One question, put by every door that sets a status before it writes `done`
// on a record with no PR**: the table's status cell and its selection, `Status ▸`
// and `Edit…` in the right-click box, and Save on the record page and the create
// form. The door then sends `status: done` and `prs_waived: true` in the same
// write as anything else the status needs, so the plan never holds a done record
// waiting for its waiver in a second commit.
//
// The words are `NO_PR_*` in `tokens.py`, handed here once: what the question
// says, what its two buttons say, and what a record closed that way reads where
// its PRs would be drawn.
const NO_PR = {{ no_pr|tojson }};
// The field the question answers instead of a box. A missing PR is the one gate a
// form cannot type an answer to for work that finished with nothing merged.
const NO_PR_FIELD = 'prs';
// Which stored switch turns off which gate — `WAIVERS` in `model.py`, the map the
// validator reads. Every filter that skips a field its record has waived reads
// this, rather than spelling out the reviewer and the PR clauses one more time.
const WAIVERS = {{ waivers|tojson }};

// Whether a row's PRs are drawn as `NO_PR.said`: done, waived and empty, all
// three. `closed_without_a_pr` (`model.py`) is the server's copy, for the record
// page and the slide; this one is asked of a row the page may have just written
// itself, where a reload is the thing that has not happened.
function closedWithoutPr(row) {
  return !!row && row.status === 'done' && !!row[WAIVERS[NO_PR_FIELD]]
    && !(row[NO_PR_FIELD] || []).length;
}

// **The doors' one call.** `missing` is what the status about to be written needs
// and the record has not got; `ask` puts the question in the door's own box and
// answers whether to go on. `then` gets `{rest, waived}` — the fields still to be
// answered, and whether the PR was waived — or `null` when the question was
// cancelled.
//
// The question comes FIRST and the rest after it, at every door: whether this is
// done at all with nothing merged is what decides whether there is a day it
// ended, and a date panel in front of the question would be asking when somebody
// finished work they may yet decide not to close.
//
// A callback and not a promise, so a door with nothing to ask carries on in the
// same turn: the table's panel and the right-click form open under the press
// that asked for them, as they did before there was a question.
function answerTheGate(missing, ask, then) {
  if (!missing.includes(NO_PR_FIELD)) { then({rest: missing, waived: false}); return; }
  ask().then(yes => then(yes
    ? {rest: missing.filter(name => name !== NO_PR_FIELD), waived: true}
    : null));
}

// The same, for a door that awaits: the answer itself when nothing needs asking,
// and a promise of it only while the question is up. An `await` on the plain
// answer would still give up the turn, and the doors that await — `popSave`, the
// record page's Save — disable their button and send their request in that same
// turn, which is what stops a second press in the gap from writing twice.
function gateAnswered(missing, ask) {
  let now = null;
  let later = null;
  answerTheGate(missing, ask, answer => { if (later) later(answer); else now = {answer}; });
  return now ? now.answer : new Promise(done => { later = done; });
}

// --- the hover card ---------------------------------------------------------
//
// One card, three views: the timeline's bars, the graph's nodes and the table's
// titles. It was the timeline's alone, and the other two are the views that need
// it most — a node carries a title and a status glyph, and the title cell is the
// one cell whose real field, the shaping document, is not on the row at all.
//
// One function and not three. This codebase has already paid for one fact
// formatted three ways: `appetite_weeks` read as three different numbers on
// three pages, and the fix was one function every page calls. A card is a
// stronger version of the same risk, because most of what it says is a fact
// somebody else's column also draws.
//
// In the shell rather than in a per-view block, so a page that draws a card and a
// page that does not both have exactly this one.

const CARD = document.getElementById('card');
// The whole prefix, given by the server and empty in a rendered file. A card in
// a static export therefore draws what the row carries and stops; the title
// beside it is still a link into `detail.html#id`, where the document is — the
// same shape as co-editing falling back to a plain textarea.
//
// A template variable rather than a data attribute on `<html>`: the shell knows
// its links at render time, and reading it back out of the DOM is one more thing
// that can be true of the page and false of the document a test drives.
const CARD_BODY_URL = {{ links.body|tojson }};
const CARD_DASH = '<span class="empty">—</span>';
// The same nothing, as a chip's word rather than as a cell's value.
const CARD_NOTHING = '—';

// The word a value is drawn as. From the shell's own map and not from a page's
// payload: the graph has no `DATA` — its payload is cytoscape elements — so a
// card drawn there said `in_progress` where the other two said `In progress`,
// which is the exact failure `HUMAN` exists to prevent, in the one component
// whose whole job is to say the same thing on three pages.
const CARD_WORDS = (() => {
  try { return JSON.parse(document.getElementById('words').textContent); }
  catch (error) { return {}; }
})();
function cardWord(value) { return CARD_WORDS[value] || value; }

// `pr_href` in `render/markdown.py`, over the same map: a URL as written, a
// reference to a listed repository through its forge, an unlisted one to GitHub,
// and "" for one with no link
const PR_BASES = (() => {
  try { return JSON.parse(document.getElementById('prbases').textContent); }
  catch (error) { return {}; }
})();
function prHref(ref) {
  const said = String(ref).trim();
  if (/^https?:\\/\\/[^\\s<>"']+$/i.test(said)) return said;
  const found = /^([\\w.-]+\\/[\\w.-]+)#([0-9]+)$/.exec(said);
  if (!found) return '';
  const base = PR_BASES[found[1].toLowerCase()];
  if (base === undefined) return `https://github.com/${found[1]}/pull/${found[2]}`;
  return base ? base + found[2] : '';
}

// `pr_reference` in `model.py`, over `Links.pr_rule`: the `owner/repo#N` a pull
// request or issue URL names, or '' for anything else. The patterns are the
// server's own source text, so the reasons they are shaped the way they are live
// beside them there and once.
const PR_RULE = (() => {
  try { return JSON.parse(document.getElementById('prrule').textContent); }
  catch (error) { return {pages: {}, page: '(?!)', github: '(?!)'}; }
})();
const PR_PAGE_REF = new RegExp(`^(?:${PR_RULE.page})$`, 'i');
const PR_GITHUB_PAGE = new RegExp(`^(?:${PR_RULE.github})`, 'i');
function prReference(ref) {
  const said = String(ref).trim();
  const pages = Object.entries(PR_RULE.pages);
  const github = PR_GITHUB_PAGE.exec(said);
  if (github) pages.push([github[1], github[0]]);
  for (const [name, page] of pages) {
    if (!said.toLowerCase().startsWith(page.toLowerCase() + '/')) continue;
    const found = PR_PAGE_REF.exec(said.slice(page.length));
    if (found) return `${name}#${found[1]}`;
  }
  return '';
}

// `2026-07-14` as `14.07.2026`. The card's dates keep the century — it is the one
// place a date is read rather than scanned, and there is room for four digits —
// and they are day-first like every other date the app draws.
function longDate(iso) {
  const [year, month, day] = String(iso).split('-');
  return day ? `${esc(day)}.${esc(month)}.${esc(year)}` : esc(iso);
}

// `{status: {...}, priority: {...}}` — the same two maps the table's chips and
// the graph's nodes draw from, off the shell rather than off a page's payload.
const CARD_MARKS = (() => {
  try { return JSON.parse(document.getElementById('chipmarks').textContent); }
  catch (error) { return {status: {}, priority: {}}; }
})();
function cardMark(ladder, value) {
  return (CARD_MARKS[ladder] || {})[value] || '';
}
// The priority meter, as markup: the server's own drawing, picked by key, so it
// is written into a page unescaped and is still never anything a person typed.
// A word that is not a rung picks nothing.
function priBars(priority) {
  const bars = CARD_MARKS.bars || {};
  return Object.hasOwn(bars, priority) ? bars[priority] : '';
}

// **A PRIORITY OR A STATUS, PICKED** (`rung_picker` in `tokens.py`). One controller
// for every picker on every page, parameterised by the field its button names
// (`data-vocab`) and delegated from the document, so the editors the table and
// the edit card build later need nothing wired of their own.
//
// Focus stays on the button while the list is open, and the row the keyboard is
// on is named by `aria-activedescendant` on it: the select-only combobox. That is
// the whole of why the table's blur-to-commit keeps working, since nothing blurs
// while somebody picks, and why a press on a row is `preventDefault`ed on the way
// down. The keys are taken in the capture phase while the list is open, so no
// page's own Enter, Escape or arrows see a key the list answered.
//
// Built on the People page's icon picker (a button and a `role="listbox"`), with
// the list hung off the body instead of beside the button, as the right-click
// menu is, so neither the table's scroll box nor the edit card clips it.
let RUNG_FOR = null;   // the button a list is open for
let RUNG_AT = 0;       // the row the keyboard and the pointer are on
const rungList = button => document.getElementById(button.getAttribute('aria-controls'));
// The rows this button may pick: its field's list, narrowed to what its record's
// kind accepts (`data-offers`), as the select's options were.
function rungRows(button) {
  const list = rungList(button);
  if (!list) return [];
  const offers = (button.dataset.offers || '').split(' ').filter(Boolean);
  const rows = [...list.querySelectorAll('[role="option"]')];
  for (const row of rows) row.hidden = !!offers.length && !offers.includes(row.dataset.value);
  return rows.filter(row => !row.hidden);
}

// What the button shows: the row's own chip, cloned from the list the server
// drew, with the chevron put back inside it, so the face is the same markup as
// the row it was picked from. A value no row holds (whatever a hand-edited file
// holds) keeps the chip the server drew, its word rewritten.
function rungFace(button) {
  const chip = button.querySelector('.chip');
  const chevron = button.querySelector('.rungpick-chev');
  const list = rungList(button);
  const row = list && [...list.querySelectorAll('[role="option"]')]
    .find(one => one.dataset.value === button.value);
  if (row && !row.querySelector('.chip')) {
    // A list of words (the colour scheme), so the face is the row's word.
    const word = button.querySelector('.chipword');
    if (word) word.textContent = row.textContent.trim();
  } else if (row) {
    // The row reserves the chevron unseen, so it is the button's width; the face
    // wears the button's own, seen.
    const face = row.querySelector('.chip').cloneNode(true);
    const reserved = face.querySelector('.rungpick-chev');
    if (reserved) reserved.remove();
    if (chevron) face.append(chevron);
    // The chip is the button's only child; the chevron is inside it.
    button.replaceChildren(face);
  } else if (chip) {
    const word = chip.querySelector('.chipword');
    if (word) word.textContent = button.value || button.dataset.nothing || '—';
  }
}

// The chip a field's value is drawn as, cloned from that field's list, which the
// server drew: the right-click menu's status and priority items wear it. Found by
// comparing values rather than by a selector built from one. Null for a value no
// row holds.
function rungChip(field, value) {
  const list = document.querySelector(`.rungpop[data-vocab="${field}"]`);
  const row = list && [...list.querySelectorAll('[role="option"]')]
    .find(one => one.dataset.value === value);
  return row ? row.querySelector('.chip').cloneNode(true) : null;
}

// A picker for an editor a script builds, cloned from the shell's template for
// that field. `content` is where a browser keeps a template's children; the node
// harness keeps them as ordinary children, and the picker is the same either way.
function rungPicker(field, value, label, offers) {
  const template = document.getElementById('rungpick-' + field);
  const button = (template.content || template).firstElementChild.cloneNode(true);
  button.value = value || '';
  if (label) button.setAttribute('aria-label', label);
  if (offers && offers.length) button.dataset.offers = offers.join(' ');
  rungFace(button);
  return button;
}

function rungMark(index) {
  const rows = rungRows(RUNG_FOR);
  if (!rows.length) return;
  RUNG_AT = (index + rows.length) % rows.length;
  rows.forEach((row, i) => row.classList.toggle('on', i === RUNG_AT));
  RUNG_FOR.setAttribute('aria-activedescendant', rows[RUNG_AT].id);
  rows[RUNG_AT].scrollIntoView({block: 'nearest'});
}

// Under the button, or over it when there is more room above, at least as wide
// as the button, and inside the viewport on both axes with 8px to spare, which
// is what a phone needs.
function rungPlace() {
  if (!RUNG_FOR) return;
  const list = rungList(RUNG_FOR);
  const at = RUNG_FOR.getBoundingClientRect();
  const room = 8;
  list.style.minWidth = `${Math.ceil(at.width)}px`;
  list.style.maxHeight = '';
  const tall = list.offsetHeight, wide = list.offsetWidth;
  const below = innerHeight - at.bottom - room, above = at.top - room;
  const down = below >= tall || below >= above;
  list.style.maxHeight = `${Math.max(80, down ? below : above) - 2}px`;
  const height = Math.min(tall, list.offsetHeight);
  list.style.top = `${down ? at.bottom + 2 : at.top - 2 - height}px`;
  // Shifted left by how far the rows' chips sit inside the list, so they stand
  // exactly under the button's chip: one width, one left edge.
  const first = list.querySelector('[role="option"]:not([hidden]) .chip');
  const inset = first ? first.getBoundingClientRect().left - list.getBoundingClientRect().left : 0;
  list.style.left = `${Math.max(room, Math.min(at.left - inset, innerWidth - wide - room))}px`;
}

function rungOpen(button) {
  const list = rungList(button);
  if (!list || button.disabled) return;
  if (RUNG_FOR && RUNG_FOR !== button) rungClose();
  // The hover card shares the space the list opens into, and a card drawn over
  // the list is a card over the thing being picked from. It goes, and stays
  // gone while a list is open (`showCard` asks). Now and not after the grace a
  // pointer leaving a row gets, and with any card already queued cancelled.
  if (typeof hideCardNow === 'function') hideCardNow();
  RUNG_FOR = button;
  const rows = rungRows(button);
  for (const row of rows)
    row.setAttribute('aria-selected', String(row.dataset.value === button.value));
  list.setAttribute('aria-label', button.getAttribute('aria-label') || list.dataset.vocab);
  list.hidden = false;
  button.setAttribute('aria-expanded', 'true');
  rungPlace();
  rungMark(Math.max(0, rows.findIndex(row => row.dataset.value === button.value)));
}

function rungClose() {
  if (!RUNG_FOR) return;
  const list = rungList(RUNG_FOR);
  RUNG_FOR.setAttribute('aria-expanded', 'false');
  RUNG_FOR.removeAttribute('aria-activedescendant');
  if (list) list.hidden = true;
  RUNG_FOR = null;
}

// Written the way a select writes: the value, then `input` and `change` from the
// control, bubbling, so the record page's dirty state, the cycle page's staging
// and the edit card's chip all answer exactly as they did to the select.
function rungPick(row) {
  const button = RUNG_FOR;
  rungClose();
  if (!button || !row || button.value === row.dataset.value) return;
  button.value = row.dataset.value;
  button.dispatchEvent(new Event('input', {bubbles: true}));
  button.dispatchEvent(new Event('change', {bubbles: true}));
}

// The next row whose word starts with the letter, from the one after the
// keyboard's, as a select's type-ahead goes.
function rungTypeAhead(letter) {
  const rows = rungRows(RUNG_FOR);
  for (let step = 1; step <= rows.length; step++) {
    const i = (RUNG_AT + step) % rows.length;
    if (rows[i].textContent.trim().toLowerCase().startsWith(letter)) return rungMark(i);
  }
}

if (document.querySelector('.rungpop')) {
  // Any write to `value` redraws the face, whoever made it: a pick, the record
  // page's Reset, a refresh that redraws a row. Watched rather than routed
  // through one setter, because pages assign `.value` to every control alike.
  // Guarded, because a constructor that is missing throws, and a throw here would
  // stop everything after it in the shell's script on every page. The node
  // harness has none; a picker there still works and only skips the redraw.
  if (typeof MutationObserver === 'function')
    new MutationObserver(changes => {
      for (const change of changes)
        if (change.target.matches && change.target.matches('.rungpick')) rungFace(change.target);
    }).observe(document, {subtree: true, attributes: true, attributeFilter: ['value']});

  document.addEventListener('click', event => {
    const button = event.target.closest && event.target.closest('.rungpick');
    if (!button || !button.isConnected) return;
    // A click the keyboard made (`detail` 0) on a button that no longer has the
    // focus is the tail of a key a page already answered: Enter in the table's
    // cell commits and blurs, and the button's own activation follows it.
    // Opening the list then would hang it off a button about to be redrawn.
    if (!event.detail && document.activeElement !== button) return;
    if (RUNG_FOR === button) rungClose(); else rungOpen(button);
  });
  for (const list of document.querySelectorAll('.rungpop')) {
    list.addEventListener('mousedown', event => event.preventDefault());
    list.addEventListener('click', event => {
      const row = event.target.closest('[role="option"]');
      if (row) rungPick(row);
    });
    // The pointer moves the row Enter would pick, as a native list's does, so
    // the highlight under the mouse and the one the arrows move are one.
    list.addEventListener('mousemove', event => {
      const row = event.target.closest('[role="option"]');
      if (!row || !RUNG_FOR) return;
      const at = rungRows(RUNG_FOR).indexOf(row);
      if (at >= 0 && at !== RUNG_AT) rungMark(at);
    });
  }
  document.addEventListener('pointerdown', event => {
    if (!RUNG_FOR || RUNG_FOR.contains(event.target)) return;
    if (event.target.closest && event.target.closest('.rungpop')) return;
    rungClose();
  }, true);
  document.addEventListener('focusout', event => {
    if (RUNG_FOR && event.target === RUNG_FOR) rungClose();
  }, true);
  addEventListener('resize', rungPlace);
  document.addEventListener('scroll', event => {
    if (RUNG_FOR && !(event.target.closest && event.target.closest('.rungpop'))) rungPlace();
  }, true);

  document.addEventListener('keydown', event => {
    const button = event.target.closest && event.target.closest('.rungpick');
    if (!button) return;
    const key = event.key;
    const letter = key.length === 1 && /\S/.test(key) && !event.ctrlKey && !event.metaKey
      && !event.altKey;
    if (RUNG_FOR !== button) {
      // Closed: the arrows and a letter open it, as on a select. Enter and Space
      // are left to the button, whose click opens it, and to the page, whose
      // Enter on a closed control commits it in the table and takes the field in
      // the edit card, as it did on the select.
      if (key === 'ArrowDown' || key === 'ArrowUp' || letter) {
        event.preventDefault();
        event.stopPropagation();
        rungOpen(button);
        if (letter) rungTypeAhead(key.toLowerCase());
      }
      return;
    }
    // Open: Tab closes without picking and goes where it was going.
    if (key === 'Tab') { rungClose(); return; }
    const rows = rungRows(button);
    if (key === 'ArrowDown') rungMark(RUNG_AT + 1);
    else if (key === 'ArrowUp') rungMark(RUNG_AT - 1);
    else if (key === 'Home') rungMark(0);
    else if (key === 'End') rungMark(rows.length - 1);
    else if (key === 'Enter' || key === ' ') rungPick(rows[RUNG_AT]);
    else if (key === 'Escape') rungClose();
    else if (letter) rungTypeAhead(key.toLowerCase());
    else return;
    event.preventDefault();
    event.stopPropagation();
  }, true);
}

// Bodies already fetched, by id. A pointer crossing a column of rows asks for the
// same document several times a second otherwise — and the answer cannot change
// under a page that has not been reloaded, because a save reloads the rows.
const CARD_BODIES = new Map();

// The curve, the stops and the sentence each stop means, drawn by the server and
// read here rather than worked out again. Absent on a page with no card, which is
// why every use of it is guarded.
const HILL = JSON.parse(document.getElementById('hill')?.textContent || 'null');

// The card's hill: the same picture as the detail page's, at two thirds the size
// and with no stops on it. A card is a look and not a control — every gesture it
// could offer would commit a status change from a box that disappears when the
// pointer moves.
function hillHtml(status, kind) {
  if (!HILL) return '';
  // The kind's own ladder, by `_LADDER_OF` (`hill.py`) as `_hill_html` reads it:
  // an issue and a note stand on theirs and every planned kind on the record's.
  // Looked up here rather than carried on the row, which would be one more key on
  // every row of three pages for a word that is `record` on all of them.
  const ladder = HILL.ladders[
    Object.hasOwn(HILL.ladder_of, kind) ? HILL.ladder_of[kind] : 'record'];
  const place = word => `left: ${100 * HILL.stops[word][0] / HILL.box[0]}%; `
    + `top: ${100 * HILL.stops[word][1] / HILL.box[1]}%; `
    + `--nx: ${HILL.normals[word][0]}; --ny: ${HILL.normals[word][1]}`;
  const ghosts = ladder
    .map(word => `<span class="hill-ghost" style="${place(word)}"></span>`)
    .join('');
  // A word this ladder does not have gets no ball, exactly as the server does it:
  // `status` holds whatever a hand-edited file holds, and the alternative — the
  // chip's `st-ready` fallback — would put an unrecognised status on the summit.
  // It is also what makes `hill-${status}` safe to write into a class at all: the
  // word is either a stop of this ladder or a key of the server's `handed` map.
  // `promoted` is the one of those: derived, no stop of its own, and standing
  // where the record it was handed to starts.
  const known = ladder.includes(status);
  const at = known ? status : Object.hasOwn(HILL.handed, status) ? HILL.handed[status] : null;
  const ball = at
    ? `<span class="hill-ball hill-${status}" data-word="${esc(cardWord(status))}"`
      + ` style="${place(at)}"></span>`
    : '';
  const said = `${cardWord(status)} — `
    + (at && Object.hasOwn(HILL.where, status) ? HILL.where[status] : 'not on the hill');
  const dim = !at || HILL.off.includes(status);
  return `<span class="card-hill"><span class="hill${dim ? ' hill-off' : ''}"`
    + ` role="img" aria-label="${esc(said)}">`
    + `<svg viewBox="0 0 ${HILL.box[0]} ${HILL.box[1]}" aria-hidden="true" focusable="false">`
    + `<path class="hill-ground" d="M${HILL.apron[0]} ${HILL.ground}`
    + `L${HILL.apron[1]} ${HILL.ground}"/>`
    + `<path class="hill-line" d="${HILL.path}"/></svg>`
    + ghosts + ball + '</span></span>';
}

// Which facts a card of each kind lists, and what each is called. Absent on a
// page with no card, which is why every use of it is guarded.
const CARD_FACTS = JSON.parse(document.getElementById('cardfacts')?.textContent || 'null');

// And what the plan's records are called, where this page's own payload cannot
// say. `{}` on the two views whose payload is the plan; the timeline's own, for
// the parent of a task it does not draw.
const CARD_TITLES = JSON.parse(document.getElementById('cardtitles')?.textContent || 'null');

// A record's title, where this card or this page can name one. The preview's own
// `titles` first: a link in a body is drawn on a page whose payload names no
// record at all (`card_preview`, `preview.py`). `popTitleOf` asks the host's own
// `rows(id)`, which is the one question all three views answer; guarded because a
// page could carry a card and no menu, and an id is a worse answer than a title
// but is not a wrong one. `Object.hasOwn`, because a hand-written id of
// `constructor` would otherwise find Object's own and draw a function's source.
function cardTitleOf(id, row) {
  if (row && row.titles && Object.hasOwn(row.titles, id)) return row.titles[id];
  if (CARD_TITLES && Object.hasOwn(CARD_TITLES, id)) return CARD_TITLES[id];
  return typeof popTitleOf === 'function' ? popTitleOf(id) : id;
}

// One named fact, as the card shows it: already escaped, and `null` where this
// row cannot answer at all.
//
// **The names are fields and not the card's own vocabulary**, which is the whole
// of what changed here on 2026-09-18. The card used to list `With` — the
// developers minus the owner, deduped, because "ann, ann" is a box nobody trusts
// the rest of — and `Scheduled`, one row holding two dates. Both read well and
// neither is a field: the right-click box edits `developers` and `start_date`,
// and a card that shows one thing while the box beside it edits another is two
// boxes however alike they look. jcanton, asking for exactly this: "it should
// display the editable fields as the edit view, so owner, assignees, reviewer,
// etc etc".
function cardFact(row, name) {
  const value = row[name];
  if (name === 'person_weeks') {
    // `row.weeks` is the timeline's rounded copy and `row.size` the table's, and
    // the two used to be able to disagree: the timeline's was the invented
    // default for an unsized record and the table's was null for the same one,
    // so the same card said "0.5 weeks" over one page and nothing over the
    // other. Both are the stated appetite now, so the coalesce is only about
    // which page built the row.
    const size = row.weeks ?? row.size;
    return size == null ? null
      : esc(String(size)) + (Number(size) === 1 ? ' week' : ' weeks');
  }
  // **The date the row draws, editing the date the file states**, which is the
  // table's own bargain in its Start and End columns: `_row` (`rows.py`) falls
  // back to the stated date where the scheduler gave this record no span, and a
  // cell that edits a field must show what the field holds. The card has room
  // for the century — it is the one place a date is read rather than scanned.
  if (name === 'start_date' || name === 'end_date') {
    const shown = name === 'start_date' ? (row.start ?? row.start_date)
                                        : (row.end ?? row.end_date);
    return shown ? `<span class="num">${longDate(shown)}</span>` : null;
  }
  // The one field no plan view carries. `_row` ships `blocked_by`, a COUNT of
  // unfinished blockers, and no `depends_on` at all — so the card says the count
  // it has, under the name the field goes by, and the box that edits it says the
  // same thing and will not let you type into it (`popLockedWhy`, `pop.py`).
  if (name === 'depends_on')
    return row.blocked_by == null ? null
      : `<span class="num">${esc(String(row.blocked_by))}</span>`;
  // A record, by its title. An id is what the field holds and is not what
  // anybody reads: nobody remembers `pitch-b4102f`.
  if (name === 'parent') {
    if (row.off_plan_parent) return esc('filed off this plan');
    return value ? esc(cardTitleOf(value, row)) : null;
  }
  // And the records an issue was pitched into or a note became, the same way.
  if (name === 'pitched_into' || name === 'became')
    return Array.isArray(value) && value.length
      ? esc(value.map(id => cardTitleOf(id, row)).join(', ')) : null;
  if (name === 'review_waived') return value ? 'Yes' : null;
  if (name === NO_PR_FIELD && closedWithoutPr(row)) return esc(NO_PR.said);
  if (Array.isArray(value)) return value.length ? esc(value.join(', ')) : null;
  if (value == null || value === '') return null;
  return esc(String(value));
}

function cardHtml(row, extra) {
  // The kind's own lists, and nothing at all when a page carries no card payload
  // — which is the same guard `HILL` gets three lines above it.
  const asks = (CARD_FACTS && CARD_FACTS[row.kind]) || {chips: [], facts: []};
  const facts = asks.facts.map(fact => {
    const said = cardFact(row, fact.name);
    // **Drawn either way, with the dash where there is nothing.** The card used
    // to leave an empty row out, which is right for a box that is only read and
    // wrong for one you edit in: a field with no value is exactly the field
    // somebody opens this box to fill, and a row that is not there is a field
    // that cannot be clicked.
    return [fact.label, said == null ? CARD_DASH : said, fact.name];
  });
  // The count the table's column gave up, with the bar it draws there — the card
  // is where a number that is read rather than scanned belongs, and it is beside
  // what the number was counted from. Last, and it is the one row here that is
  // counted rather than stored, which is why it is not in `CARD_FACTS`.
  if (row.progress != null)
    facts.push(['Progress',
      `<span class="num">${esc(row.progress_text)}</span>`
      + `<span class="meter"><span style="width: `
      + `${Math.round(row.progress * 100)}%"></span></span>`, '']);
  for (const one of extra) facts.push([one[0], one[1], '']);
  // The class attributes are escaped too, and not only the words beside them.
  // They were not: a status reading `ready" onmouseover=alert(1) x="` came back
  // out of this line as a real event handler that fired on hover, on the one
  // element of the box a pointer is guaranteed to cross.
  // Kind, then priority, then status — the order jcanton asked for on
  // 2026-08-21, and the two ladders drawn exactly as the table draws them: mark
  // and word inside the same chip, so a card and a row say one fact one way. The
  // maps are the control bar's (`_FILTER_JS`), read through `typeof` because a
  // page can carry a card without carrying a filter bar.
  //
  // `data-field` on the two chips that ARE fields, and on the title line above
  // them. It says nothing on a card, which is only read; it is what the box that
  // edits a record finds the thing you clicked by, and the card and that box are
  // the same markup drawn by this one function.
  // `mark` is markup, already safe: a status glyph through `esc`, a priority
  // meter out of `priBars`.
  // A status or a priority chip reserves the picker's chevron, unseen, so the edit
  // card's chip is already the width its picker will be (`.rungpick-chev`).
  const chip = (klass, mark, word, field) =>
    `<span class="chip ${klass}"${field ? ` data-field="${field}"` : ''}>` +
    (mark ? `<span class="chipmark" aria-hidden="true">${mark}</span>` : '') +
    `<span class="chipword">${esc(word)}</span>` +
    (field === 'status' || field === 'priority'
      ? '<span class="rungpick-chev" aria-hidden="true"></span>' : '') + '</span>';
  //
  // **A chip per ladder this kind READS, filled or not.** It used to be a chip
  // per value the record happened to hold, which is right for a box that is only
  // looked at and wrong for one you edit in: a task with no priority yet drew no
  // priority chip, so there was nothing to click to give it one. A kind that
  // does not read the ladder at all — a product is not `in_progress` — still
  // gets no chip, which is `card_facts`' own answer and not a test here.
  //
  // The status chip stays and the hill goes under it. On the detail page the
  // hill replaces the chip because a `<dt>` beside it says STATUS; a card has no
  // labels on its chip line, so the hill alone would be a picture with no word —
  // and the two are not the same fact twice here, because the word says which
  // status and the shape says which side of the hill that is.
  const ladder = name => {
    const value = row[name];
    if (!value) return chip('empty-chip', '', CARD_NOTHING, name);
    return name === 'status'
      ? chip(stClass(value), esc(cardMark('status', value)), cardWord(value), 'status')
      : chip(`pri pri-${esc(value)}`, priBars(value), cardWord(value), 'priority');
  };
  const marks = [
    chip(`kind-${esc(row.kind)}`, '', cardWord(row.kind)),
    ...asks.chips.map(ladder),
  ];
  return `<p class="card-title" data-field="title">${esc(row.title)}</p>` +
    `<p class="card-chips">${marks.join(' ')}` +
    (row.status ? hillHtml(row.status, row.kind) : '') + '</p>' +
    '<dl class="card-facts">' + facts.map(([name, value, field]) =>
      `<div class="card-fact"${field ? ` data-field="${esc(field)}"` : ''}>` +
      `<dt>${esc(name)}</dt><dd>${value}</dd></div>`).join('') +
    '</dl>' + (row.tip ? `<p class="card-why">${esc(row.tip)}</p>` : '');
}

// What is on the row, immediately; the document underneath it when it arrives.
// Two steps rather than one await, because a card that appears only once a fetch
// has answered is a card that flickers in behind the pointer — and on a plan
// served over a slow link, one that arrives after the pointer has moved on.
let cardShowing = null;

// Returns the promise the document arrives on, which nothing in the pages waits
// for and every test does: a fire-and-forget fetch is a thing a test can only
// wait for by guessing, and a guess that is too short reports a card that works
// as a card that draws nothing.
function showCard(row, x, y, extra) {
  if (!CARD || !row) return Promise.resolve();
  // Not over an open picker's list (`rungOpen`): the card and the list open into
  // the same space beside the row, and a card on top is a card over the choice.
  if (RUNG_FOR) return Promise.resolve();
  clearTimeout(cardTimer);
  clearTimeout(cardLeaving);
  cardPinned = false;
  cardShowing = row.id;
  CARD.innerHTML = cardHtml(row, extra || []);
  CARD.hidden = false;
  placeCard(x, y);
  // The body, in the same paint as the fields where it can be. `queueCard`
  // starts the fetch when the pointer arrives and this runs 400ms later, so by
  // now the answer is usually sitting in `CARD_BODIES` — and drawing it in a
  // second pass made the card visibly grow and re-place itself a moment after
  // appearing, which is what jcanton reported on 2026-08-20. Only the fields
  // were ever certain, so a slow answer still falls back to the two passes
  // rather than holding the card back and showing nothing at all.
  if (CARD_BODY_URL && CARD_BODIES.has(row.id)) {
    fillCardBody(row.id);
    return Promise.resolve();
  }
  return CARD_BODY_URL ? fillCardBody(row.id) : Promise.resolve();
}

// A pointer crossing a table on its way somewhere else is not a question, and a
// card that answers it anyway flashes a box over every row on the way past. So
// hovering ASKS for a card and waits; the wait is cancelled by leaving.
//
// 600ms, raised from 400 — jcanton, 2026-08-24: the card came up too eagerly
// while reading the table. This is the only hover-intent delay in the app, so
// the number is this app's own judgement, not a convention: long enough that
// pausing over a row while reading it does not open a box over the next one,
// short enough that pointing and waiting does not feel broken. The keyboard
// path on the timeline does not go through here — focus is deliberate, and a
// delay after a deliberate act is a page that ignored you.
const CARD_DELAY = 600;
// And the grace on the way out, which is the whole reason the card can be
// scrolled: the pointer has to cross the gap between the row and the box, and a
// card that goes the instant the row is left cannot be reached.
const CARD_GRACE = 220;
let cardTimer = 0;
let cardLeaving = 0;
// Whether the card was opened by a click rather than by a hover. See `pinCard`.
let cardPinned = false;
// Whether a right-click menu is up. `design/context-menus.md`: **opening the menu
// kills the card, and the card does not come back while the menu is up** — and the
// third of that rule's three parts is this flag, because the pointer is sitting over
// the row the menu covers and every `pointermove` re-arms the card underneath it.
//
// Declared here beside the timers rather than beside `cardYields` below, so there is
// no question about a `let` that `queueCard`'s body reads being declared after it.
let cardStandsDown = false;

// The record a card was asked for, until something hides the card: a preview
// that lands after the pointer has left is then a preview nobody wants.
let cardWanted = null;

// The hover-intent rules, once, for both ways a card is asked for. `draw` runs
// after the delay and is handed the fetch, which may not have answered yet.
function queueWith(id, draw) {
  if (!CARD || cardStandsDown) return;
  clearTimeout(cardTimer);
  clearTimeout(cardLeaving);
  // Ask for the document NOW, and draw it in 600ms. The wait before a card
  // appears is hover-intent, not politeness, and spending it on the round trip
  // is free: by the time the card is drawn the answer is normally already here,
  // so the fields and the body arrive in one paint. Nothing is drawn from this —
  // `warmCardBody` only fills the cache — so a pointer crossing a table still
  // opens no card, it just leaves a few bodies behind it.
  const asked = CARD_BODY_URL ? warmCardBody(id) : Promise.resolve();
  // Already showing this one: the pointer moved inside the same row, which is
  // not a new question. Notably it does NOT move the card — a box that follows
  // the pointer is a box you cannot put the pointer into.
  if (!CARD.hidden && cardShowing === id) return;
  cardWanted = id;
  cardTimer = setTimeout(() => draw(asked), CARD_DELAY);
}

function queueCard(row, x, y, extra) {
  if (row) queueWith(row.id, () => showCard(row, x, y, extra));
}

// A card for a record this page holds no row of: a link in a body. The card's
// fields come with the document (`/api/body` answers `card_preview` beside it),
// so the card is drawn when both the wait and the answer are done, and only if
// the pointer is still on the link. A record the server has not got answers 404,
// which leaves no preview and opens nothing.
const CARD_PREVIEWS = new Map();
function queueCardFor(id, x, y) {
  if (!CARD_BODY_URL) return;
  queueWith(id, asked => asked.then(() => {
    const preview = CARD_PREVIEWS.get(id);
    if (preview && cardWanted === id && !cardStandsDown) showCard(preview, x, y);
  }));
}

// The fetch on its own, with nothing drawn from it. Two callers: the hover, which
// wants the answer before it needs it, and `fillCardBody`, which needs it now.
// One in-flight request per id, because a pointer that leaves a row and comes
// back within the delay would otherwise ask twice for the same document.
const CARD_ASKED = new Map();
function warmCardBody(id) {
  if (CARD_BODIES.has(id)) return Promise.resolve();
  if (CARD_ASKED.has(id)) return CARD_ASKED.get(id);
  const asking = fetch(CARD_BODY_URL + encodeURIComponent(id))
    // A refusal is not a document. `ok` and not a `catch` alone: a 404 is a
    // resolved promise with an error page in it, and `.json()` on that throws
    // somewhere far away from the request that caused it. A 404 is an answer,
    // though: no such record, and asking again will not change that.
    .then(response => response.ok ? response.json()
                      : response.status === 404 ? {html: ''} : null)
    // Offline, or a policy that refuses the request. The card keeps what it
    // already drew; the row's own fields are the part that was never in doubt.
    .catch(() => null)
    .then(said => {
      CARD_ASKED.delete(id);
      // Nothing kept for a failure or a 5xx, so the next hover asks again rather
      // than a link that once met a dropped connection never opening a card
      if (!said) return;
      CARD_BODIES.set(id, typeof said.html === 'string' ? said.html : '');
      if (said.card && typeof said.card === 'object') CARD_PREVIEWS.set(id, said.card);
    });
  CARD_ASKED.set(id, asking);
  return asking;
}

async function fillCardBody(id) {
  if (!CARD_BODIES.has(id)) await warmCardBody(id);
  // The pointer may have moved on while the answer was in flight, and the card
  // may already be describing something else — or nothing.
  if (cardShowing !== id || CARD.hidden) return;
  const html = CARD_BODIES.get(id);
  if (!html) return;
  // Replaced and never appended. Two answers can be in flight for one card — the
  // pointer leaves and comes back, or a cached body lands in the same tick as a
  // fetched one — and appending drew the shaping document twice inside one box,
  // which is what jcanton saw and could not reproduce.
  const already = CARD.querySelector('.card-body');
  const body = already || document.createElement('div');
  body.className = 'card-body';
  // The server rendered this markdown, with HTML disabled in the parser, through
  // the same function the detail page uses. It is the one string on this page
  // that is markup on purpose.
  body.innerHTML = html;
  if (!already) CARD.appendChild(body);
  // At the top, said rather than left to the DOM to imply, and said HERE rather
  // than a line earlier — which is where it was, and where Firefox undid it.
  //
  // jcanton, 2026-09-03: a card scrolled to the end of one pitch opened the next
  // record at its end too. It reproduces in Firefox and not in Chrome, and the
  // difference is what each does when the card is hidden between two records —
  // which is what `hidden` does on the way out, and `display: none` destroys the
  // scroll frame. Chrome drops the offset. FIREFOX SAVES IT, keyed by where the
  // box sits in the card rather than by the element, and puts it back on the
  // frame it builds for the next record's document: a brand new element, an
  // offset belonging to a document nobody has opened. A unique `id` on the box
  // does not change that key — measured, not assumed.
  //
  // So the reset has to come after the layout that restores it. Reading
  // `scrollHeight` is that layout — the frame is built and Firefox's offset is
  // applied inside this line — and the assignment behind it is the last word.
  void body.scrollHeight;
  body.scrollTop = 0;
  fitCardGrip();
  placeCard(cardAt.x, cardAt.y);
}

// Where the pointer was, kept so a card that grows a body when the fetch lands
// can be placed again without one.
let cardAt = {x: 0, y: 0};

function placeCard(x, y) {
  cardAt = {x, y};
  placeFloat(CARD, x, y);
}

// How tall the reader has dragged the document to be, in pixels — or 0, which is
// the stylesheet's own 8em. Remembered across cards and across reloads: the drag
// is a statement about how much of a document this reader wants at once, and a
// height that had to be dragged again on every hover would not be worth dragging
// the first time. Through `remembered`, so a browser that refuses to store opens
// every card at the default and nothing else about the card changes.
const CARD_HEIGHT_KEY = 'openproj:card-height';
let cardHeight = Math.round(parseFloat(remembered.get(CARD_HEIGHT_KEY))) || 0;
// Stored on one window and read on another. A height dragged on a tall screen
// opens a card off the foot of a short one — where its own handle is below the
// window, so there is no way to drag it back and no way to double-click it back
// either. A remembered height is a preference and not a promise: half the window
// is as much as one may mean, which is also the share of the window the default
// card is measured against.
if (cardHeight > innerHeight / 2) cardHeight = Math.round(innerHeight / 2);

// The height, written onto the card and not onto the document inside it:
// `showCard` replaces the card's contents on every hover, so a height set on the
// body it drew would last exactly one card. `#card`'s own inline style survives that, the same way
// the left and top `placeCard` writes do.
function sizeCard() {
  if (CARD) CARD.style.setProperty('--card-height', cardHeight ? cardHeight + 'px' : '');
}
sizeCard();

// The handle, made once and moved from card to card. A pointer affordance and
// only that: the card opens on hover and there is no way to tab into it, so
// there is no keyboard reader being stranded here — the `title` is what says
// what it does to the one reader who can reach it.
const CARD_GRIP = CARD ? document.createElement('div') : null;
if (CARD_GRIP) {
  CARD_GRIP.className = 'card-grip';
  CARD_GRIP.title = 'Drag to show more of the document, double-click to put it back';
}

// Drawn where there is something to drag: a document longer than the box, or a
// box this reader has already made taller and may want back. A handle on a card
// that is already showing everything it has is a handle that moves nothing.
function fitCardGrip() {
  if (!CARD_GRIP) return;
  const body = CARD.querySelector('.card-body');
  if (body && (body.scrollHeight > body.clientHeight + 1 || cardHeight)) {
    CARD.appendChild(CARD_GRIP);
  } else {
    CARD_GRIP.remove();
  }
}

// Whether a drag of the bottom edge is in progress. The card hides when the
// pointer leaves it, and a drag downwards is exactly a pointer leaving it — so
// both hide paths ask this first, and a card cannot be dismissed by the gesture
// that is resizing it.
let cardResizing = false;

if (CARD_GRIP) CARD_GRIP.onpointerdown = event => {
  const body = CARD.querySelector('.card-body');
  if (!body) return;
  // Or the drag selects the card's text on the way down, and the reader lets go
  // of a box with half its document highlighted. A class and not a
  // `preventDefault()` on this event — see `html.resizing` in the stylesheet.
  document.documentElement.classList.add('resizing');
  // Captured for the cursor, listened for on the window: the same pair the
  // deck's rail and the editor's column are dragged by. The pointer leaves the
  // nine pixels it started in immediately, in the one direction this handle
  // exists to be dragged.
  CARD_GRIP.setPointerCapture(event.pointerId);
  CARD_GRIP.classList.add('dragging');
  const top = body.getBoundingClientRect().top;
  // The stylesheet's cap, read back rather than written down a second time: 8em
  // of the card's own font is both the default and the floor, and two copies of
  // one number are two numbers the moment either is edited.
  const floor = 8 * parseFloat(getComputedStyle(body).fontSize);
  // Everything between the top of the document and the bottom of the card that
  // is not the document itself: the body's own padding and border, and the
  // card's padding below it. Measured once against `height`, which is the
  // CONTENT height and so the thing `max-height` actually caps — a clamp written
  // against the body's border box overshot by exactly that padding, and the card
  // ended below the window with this handle off the bottom of it, which is a
  // height nobody can drag back or double-click away.
  const chrome = CARD.getBoundingClientRect().bottom - top
                 - parseFloat(getComputedStyle(body).height);
  const move = moved => {
    // Down to the foot of the window and no further, with the eight pixels that
    // keep the handle — which hangs four past the card's edge — inside it. A
    // card taller than the window has its bottom edge somewhere nobody can reach
    // to drag it back.
    const room = innerHeight - 8 - top - chrome;
    const wanted = Math.max(floor, Math.min(room, moved.clientY - top));
    // Dragged back to the default IS the default rather than a stored copy of
    // it: a remembered 96px would pin every later card to the font size this one
    // happened to be measured at.
    cardHeight = wanted > floor + 1 ? Math.round(wanted) : 0;
    sizeCard();
  };
  const stop = () => {
    removeEventListener('pointermove', move);
    removeEventListener('pointerup', stop);
    // And the cancel, which the rail's grip has no need of and this one does: a
    // drag the browser takes away — a touch turned into a scroll, a window that
    // loses the pointer — would otherwise leave `cardResizing` true, and a card
    // that thinks it is being resized is a card that never hides again.
    removeEventListener('pointercancel', stop);
    CARD_GRIP.classList.remove('dragging');
    document.documentElement.classList.remove('resizing');
    cardResizing = false;
    if (cardHeight) remembered.set(CARD_HEIGHT_KEY, String(cardHeight));
    else remembered.forget(CARD_HEIGHT_KEY);
    // A card dragged back down to the default has nothing left to drag unless
    // its document is longer than the box again. The card is NOT placed again:
    // it grew downwards into room the drag was clamped to, and re-placing it
    // would flip a tall card above the pointer at the moment the reader let go.
    fitCardGrip();
  };
  cardResizing = true;
  addEventListener('pointermove', move);
  addEventListener('pointerup', stop);
  addEventListener('pointercancel', stop);
};
// Back to the stylesheet's own 8em, the way the deck's rail goes back to its
// 13rem: the default is removed rather than written, so it stays in the one
// place that states it.
if (CARD_GRIP) CARD_GRIP.ondblclick = () => {
  cardHeight = 0;
  sizeCard();
  remembered.forget(CARD_HEIGHT_KEY);
  fitCardGrip();
};

// A card opened by a click, which a pointer leaving does not close. The graph
// opens its card this way — jcanton, 2026-10-12: "let's not make the pop-up card
// show up on hover, only when clicking a record/node". A clicked card that went
// the moment the pointer wandered off it would be a hover card with an extra
// step, so it stays until something says it should go: a press anywhere outside
// it, Escape, or `hideCardNow` from the page (a pan, a zoom, a drag).
function pinCard(row, x, y, extra) {
  const shown = showCard(row, x, y, extra);
  cardPinned = Boolean(CARD && row && !cardStandsDown);
  return shown;
}

// Asked for by a pointer leaving, and answered a moment later: the gap between
// the row and the card is a place the pointer has to be allowed to cross.
function hideCard() {
  if (!CARD || cardResizing || cardPinned) return;
  cardWanted = null;
  clearTimeout(cardTimer);
  clearTimeout(cardLeaving);
  cardLeaving = setTimeout(hideCardNow, CARD_GRACE);
}

// No grace. For the things that are not a pointer leaving a row: a node dragged
// out from under the card, a canvas panned, a filter redrawing the rows.
function hideCardNow() {
  if (!CARD || cardResizing) return;
  cardWanted = null;
  clearTimeout(cardTimer);
  clearTimeout(cardLeaving);
  cardPinned = false;
  cardShowing = null;
  CARD.hidden = true;
}

// The two ways out of a pinned card that are not the page's own. Capture phase,
// so a press on something that stops its own event still closes the card — and
// so it runs BEFORE the click it belongs to, which is what lets a click on a
// second node close the first card and then open the second, in that order.
// A press inside the card is somebody reading it: scrolling, selecting, dragging
// its grip.
addEventListener('pointerdown', event => {
  if (cardPinned && !CARD.contains(event.target)) hideCardNow();
}, true);
addEventListener('keydown', event => {
  if (cardPinned && event.key === 'Escape') hideCardNow();
});

// The card, out of the way while the right-click menu owns the pointer, and back
// afterwards. One function for `pop.py` to call rather than three globals for it to
// reach into, because what it enforces is one rule and not three lines that each
// happen to be needed.
//
// `hideCardNow`'s `cardResizing` early return is deliberately NOT consulted, and that
// is the half of the rule a test has to go out of its way to reach: a right-click
// during a grip drag must still get its menu, and a card that believes it is being
// resized would otherwise sit over that menu for the whole of the drag. The pending
// `cardTimer` goes with it, because a card queued 400ms ago and not yet drawn would
// appear on top of the menu a moment after it opened.
//
// `cardResizing` itself is left alone. The drag's own `pointerup`/`pointercancel`
// ends it, and clearing it here would be this function guessing about the end of a
// gesture it cannot see.
function cardYields(yielding) {
  cardStandsDown = yielding;
  if (!yielding) return;
  cardWanted = null;
  clearTimeout(cardTimer);
  clearTimeout(cardLeaving);
  cardPinned = false;
  cardShowing = null;
  if (CARD) CARD.hidden = true;
}

// The card is a thing you can put the pointer in, which is what makes a long
// document readable: it takes pointer events, it does not follow the pointer
// once it is up, and it stays while the pointer is inside it.
if (CARD) {
  CARD.addEventListener('pointerenter', () => clearTimeout(cardLeaving));
  CARD.addEventListener('pointerleave', hideCard);
}

// The re-set a repeated message is waiting on. One variable and not one per
// region, because `announce` picks the same region every time on a given page:
// `#state` if the page has one, the hidden region otherwise.
let repeating = 0;

// `announce` and not `say`: two classic scripts on one page share one global
// scope, and the graph and the cycle page each already own a `say`.
function announce(message) {
  // The page's own place for a message where it has one, which is visible and is
  // already a live region — announcing into both would say everything twice.
  const where = document.getElementById('state') || ANNOUNCE;
  // Whatever the last repeat was waiting to put back is no longer the message.
  // Without this, the cycle page's `say('')` on every staged edit left one timer
  // per edit, each of them holding an empty string, and they fired *after* the
  // save that followed — so "Saved 2 changes" appeared and was then blanked by
  // an edit made before it.
  clearTimeout(repeating);
  if (where.textContent === message) {
    // Nothing was said and nothing is being said: no region to change, and no
    // timer to leave behind for a later message to trip over.
    if (message === '') return;
    // A live region speaks when its contents CHANGE, so refusing the same cell
    // twice would have been announced once. Cleared and re-set on a timer rather
    // than a frame, because a frame never comes in a tab nobody is looking at —
    // and the two-minute autosave says its receipt into exactly that tab.
    where.textContent = '';
    repeating = setTimeout(() => { where.textContent = message; }, 0);
    return;
  }
  where.textContent = message;
}

// --- record references, by their titles ------------------------------------
//
// jcanton, 2026-10-20: "when editing dependencies of a record (in the blocked-by
// field) it shows record ids but not titles … when going in editing view I see
// [task-c4d934, pitch-4a7250, pitch-bdb8d1] and it's not immediately obvious
// which one that is." And of the right-click card's Edit: "same problem for the
// same field". Adding one was already fine — the completion offers titles — so
// the defect was the list you remove from.
//
// So every box that holds record ids draws them as titles: one chip per
// reference, with × to take it away, above the box that still adds one. Here in
// the shell and not beside either completion, because there are two and they
// cannot share anything else: `attachSuggest` (`controls.py`) on the record
// page, the create form and the table's cells, and `popComplete` (`pop.py`) on
// the right-click card, which completes through a `<datalist>` because two of
// its three host pages carry no `SUGGEST` at all. `known` is `{value, label}`
// rows, the shape both already hold.
//
// **The box stays the box.** Every host reads and writes `input.value` — the
// detail page's Reset, the table's commit on blur, the card's save — and the
// table commits the moment its input loses focus. So the input keeps focus, keeps
// every key and keeps its listeners, and `.value` is redefined ON THIS INPUT to
// answer the whole list (chips, then whatever is still being typed) while the
// text drawn inside it is only what is being typed. Writing `.value` from
// anywhere redraws the chips, which is what keeps a Reset or a redraw honest
// without every host having to know the chips exist. The × buttons are kept out
// of the focus order and take no focus when pressed, because a button that took
// it would blur the table's cell and commit a half-made edit.
//
// The keyboard path is Backspace: in an empty box it marks the last chip and a
// second press removes it, so holding the key down to clear what you typed does
// not run on into the references. ←/→ move the mark, Delete removes the marked
// one, Escape lets go of it. Each is said through `announce`. × leaves the
// keyboard where it was: jcanton, on the first version, "clicking x on one moves
// to the add field … not ideal" — it focused the box, which opened its list.
//
// **`folds`** is the record page's and the create form's, where every field of a
// record is on screen at once: "I prefer the way the popup card works: renders as
// plain text until you click on the field for editing it. the /detail page shows
// all the chips all the time and that's not great". Folded, the field is one line
// of titles — a button, so the keyboard reaches it — and pressing it opens the
// chips and the box; leaving the box folds it again, saying what it now holds.
// The card and the table's cell open a field only when it is pressed already,
// so they never fold.
function refChips(input, known, multi, folds) {
  const titles = new Map(known.map(one => [one.value, one.label]));
  // Where the text drawn in the box lives: the browser's own `value` accessor,
  // found on the prototype chain before it is shadowed below — or, under the node
  // driver, whose elements carry `value` as a plain property, a variable.
  const drawn = (() => {
    for (let at = input; at; at = Object.getPrototypeOf(at)) {
      const own = Object.getOwnPropertyDescriptor(at, 'value');
      if (own && own.get) return {get: () => own.get.call(input), set: v => own.set.call(input, v)};
      if (own) { let held = own.value || ''; return {get: () => held, set: v => { held = v; }}; }
    }
    let held = '';
    return {get: () => held, set: v => { held = v; }};
  })();
  const split = text => String(text || '').split(',').map(one => one.trim()).filter(Boolean);
  const said = id => titles.get(id) || id;
  // What a reference says on hover, where its line cuts it: the whole title, and
  // the id, which is what a commit message or a teammate in chat will quote.
  const whole = id => (titles.has(id) ? `${titles.get(id)} — ${id}` : id);
  let ids = [];
  // The chip the keyboard has marked, or -1.
  let on = -1;
  const row = document.createElement('span');
  row.className = 'refs';
  row.setAttribute('role', 'list');
  row.hidden = true;
  if (input.parentNode) input.parentNode.insertBefore(row, input);
  let opened = !folds;
  const say = folds ? document.createElement('button') : null;
  if (say) {
    say.type = 'button';
    say.className = 'refsays';
    if (input.parentNode) input.parentNode.insertBefore(say, row);
    say.addEventListener('click', unfold);
    // The field's own label names a box that is not drawn while folded, and a
    // press on it would focus nothing. It opens the field instead.
    for (const label of input.labels || []) {
      label.addEventListener('click', event => {
        if (opened) return;
        event.preventDefault();
        unfold();
      });
    }
    // Folded on the way out, after the browser has said where focus went: a press
    // on a suggestion or a × keeps it in the box and must not fold anything.
    input.addEventListener('blur', () => setTimeout(() => {
      if (document.activeElement !== input) fold();
    }, 0));
  }
  // What the folded line says it is, for a reader who cannot see the line: the
  // field's own name first, then what is in it.
  const named = () => {
    const label = (input.labels || [])[0];
    return label ? label.textContent.trim() : input.getAttribute('aria-label') || '';
  };
  // What the box under the chips is for, since it is empty most of the time it
  // is on screen. A hint and not a name: the name is the field's label, which
  // this leaves alone, and a box somebody already gave a hint keeps its own.
  if (!input.getAttribute('placeholder'))
    input.setAttribute('placeholder', multi ? 'Type to add…' : 'Type to change…');

  function drawChips() {
    row.innerHTML = '';
    ids.forEach((id, i) => {
      const chip = document.createElement('span');
      chip.className = i === on ? 'ref on' : 'ref';
      chip.setAttribute('role', 'listitem');
      chip.title = whole(id);
      const word = document.createElement('span');
      word.textContent = said(id);
      // First, on the left: a cut title ends at a different place on every chip,
      // and a × after it moved with it.
      const drop = document.createElement('button');
      drop.type = 'button';
      drop.textContent = '×';
      drop.setAttribute('tabindex', '-1');
      drop.setAttribute('aria-label', `Remove ${said(id)}`);
      drop.addEventListener('mousedown', event => event.preventDefault());
      drop.addEventListener('click', () => remove(i));
      chip.append(drop, word);
      row.append(chip);
    });
    row.hidden = !opened || !ids.length;
    input.classList.toggle('folded', !opened);
    if (say) {
      // One title to a line, as the record being read draws the same field
      // (`_link_lines` in `detail.py`), each cut to its line and whole on hover.
      const typed = drawn.get().trim();
      const lines = [...ids.map(id => [said(id), whole(id)]), ...(typed ? [[typed, typed]] : [])];
      say.hidden = opened;
      say.innerHTML = '';
      for (const [text, whole] of lines) {
        const line = document.createElement('span');
        line.className = 'refline';
        line.textContent = text;
        line.title = whole;
        say.append(line);
      }
      if (!lines.length) say.textContent = '—';
      say.setAttribute('aria-label',
        `${named()}: ${lines.map(([text]) => text).join(', ') || 'none'}, edit`);
    }
  }
  function unfold() {
    opened = true;
    drawChips();
    input.focus();
  }
  function fold() {
    if (!opened) return;
    opened = false;
    on = -1;
    drawChips();
  }
  // Every host listens for `input` to know the value moved. Marked, so the
  // completion beside this does not open its list over a removal.
  function changed() {
    const event = new Event('input', {bubbles: true});
    event.fromRefs = true;
    input.dispatchEvent(event);
  }
  function hold(id) {
    if (!multi) ids = [id];
    else if (!ids.includes(id)) ids.push(id);
  }
  function remove(i) {
    const gone = ids[i];
    ids.splice(i, 1);
    on = -1;
    drawChips();
    changed();
    announce(`${said(gone)} removed`);
  }
  function mark(i) {
    on = i;
    drawChips();
    if (on >= 0) announce(`${said(ids[on])} — Backspace removes it`);
  }

  Object.defineProperty(input, 'value', {
    configurable: true,
    get() {
      const typed = drawn.get().trim();
      if (!multi) return typed || ids[0] || '';
      return [...ids, ...split(typed).filter(one => !ids.includes(one))].join(', ');
    },
    set(text) {
      ids = multi ? [...new Set(split(text))] : split(text).slice(0, 1);
      drawn.set('');
      on = -1;
      drawChips();
    },
  });
  input.value = drawn.get();

  // A comma ends a reference, and a whole id is one already — typed, pasted, or
  // picked from the card's `<datalist>`, which writes the id into the box.
  input.addEventListener('input', event => {
    if (event.fromRefs) return;
    const marked = on >= 0;
    on = -1;
    const parts = drawn.get().split(',');
    const last = parts.pop().trim();
    const done = multi ? parts.map(one => one.trim()).filter(Boolean) : [];
    const whole = titles.has(last);
    if (!done.length && !whole) { if (marked) drawChips(); return; }
    done.forEach(hold);
    if (whole) hold(last);
    drawn.set(whole ? '' : last);
    drawChips();
  });
  input.addEventListener('blur', () => { if (on >= 0) { on = -1; drawChips(); } });
  input.addEventListener('keydown', event => {
    if (!ids.length || drawn.get() !== '') return;
    if (event.key === 'Backspace') {
      event.preventDefault();
      if (on >= 0) remove(on);
      else mark(ids.length - 1);
    } else if (event.key === 'Delete' && on >= 0) {
      event.preventDefault();
      remove(on);
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      mark(on < 0 ? ids.length - 1 : Math.max(0, on - 1));
    } else if (event.key === 'ArrowRight' && on >= 0) {
      event.preventDefault();
      mark(on + 1 < ids.length ? on + 1 : -1);
    } else if (event.key === 'Escape' && on >= 0) {
      // Consumed, so the table's cell and the card's field, which both answer
      // Escape by giving the whole edit up, leave it alone.
      event.preventDefault();
      mark(-1);
    }
  });

  return {
    ids: () => ids.slice(),
    typed: () => drawn.get(),
    add(id) {
      hold(id);
      drawn.set('');
      on = -1;
      drawChips();
      changed();
    },
  };
}

// One reading of a write's answer, for every page that writes.
//
// A 500 answers in `text/plain`, and `response.json()` on one rejects — which
// left `flush()` unresolved with Save disabled and the bar still claiming N
// unsaved changes, and nothing said about any of it. An answer nobody can parse
// is an answer with no keys in it, which every caller below already handles.
async function answerOf(response) {
  try {
    return await response.json();
  } catch (error) {
    return {};
  }
}

// What to say about a write the server would not do.
//
// **A 409 from this server has two shapes, and each key belongs to one of them.**
// Read them in this order:
//
//   `conflict` — the STORE's compare-and-swap report. `_result` in `web.py`
//     answers `{outcome, commit, conflict, head, pushed}` and never a `detail`,
//     and that is the only 409 that really means somebody else moved the plan.
//     Three of the five write paths used to read `answer.detail` there, so the
//     one answer with a report in it printed as "refused".
//   `detail` — a RULE's own sentence, raised as `HTTPException(409, …)` before
//     anything is written, or written into a `JSONResponse` beside the list the
//     rekind panel has to send back. Thirteen of them in `web.py`: two files
//     claiming one id, a dependency loop, a cascade whose shape moved, and the
//     whole of the rekind ladder. None is a concurrent write.
//   the fallback — an empty body, which is what a proxy or a torn answer leaves.
//
// Reading `conflict` alone is the defect this line was written for: changing a
// pitch that is filed under a project into a project is refused BEFORE any write
// with "a project cannot be filed under a project and pitch-… is under proj-…",
// and the page printed "somebody else changed this first" over it — sending
// somebody to reload against a plan nobody had touched, about a sentence that
// told them exactly what to do.
//
// **The rule refusals stayed 409 rather than moving to 422**, which is the
// cleaner shape and the riskier change. Six browser sites branch on
// `status === 409` BEFORE `!response.ok` — the record page's save and its
// rekind panel, the table's cell, bulk and reparent writes, and the drawing
// popup — and each draws that arm somewhere of its own: a conflict box beside
// the thing that was refused, or the panel's own reason line. At 422 those
// refusals would fall to the `!ok` arm and be *announced* instead of drawn: on
// the table the row banner would simply stop appearing for a refused cell.
// `test_a_forked_plan_is_not_spelled_as_the_code_the_pages_read_as_a_conflict`
// in `tests/test_web.py` also reads every `status === NNN` out of the shipped
// render source and constrains what a forked plan may answer, so the set of
// numbers these pages special-case is load-bearing in both directions.
//
// 409 is still the only status this reads by number, and adding a second one is
// a bigger decision than it looks. A plan whose history has forked answers 503
// with a `detail` — `_refusal` in `web.py` argues the code — and it falls
// through to the line below on purpose: the sentence it carries names the two
// commits and says what has to happen to the repository, which is more than any
// wording this file could invent for it. Special-casing it here would replace
// that with a guess.
function refusal(answer, status) {
  if (status === 409)
    return answer.conflict || answer.detail || 'somebody else changed this first';
  return answer.detail
    || (answer.problems || []).map(problem => problem.drawn).join('; ')
    || 'refused';
}

// --- saves kept while the network is away ------------------------------------
//
// A save to one record that got no answer is kept in this browser with the
// commit it was made against, and sent again when the network is back
// (design/offline.md, track one). Sending it again is safe for the reason every
// write path's `catch` already gives: the same fields against the same base
// merge with themselves, so a save whose answer was lost after it landed
// answers 200 a second time rather than committing twice.
//
// Here and not in the live block below, because a page's `catch` calls `keep`
// and every page's script is on the page whether or not a server is behind it.
// Only the sending is live-only: a rendered file has nothing to send to.
//
// **One entry per record, the newest value per field.** Sending each keystroke's
// save in turn would write every intermediate value into the plan's history.
// The base stays the OLDEST one kept: the later edits were typed on a page that
// had not moved either, and a newer base than the page ever showed would make
// the merge take this browser's value over a change nobody here has seen.
//
// `turn` counts keeps, so a send that comes back while a newer edit was kept
// in the meantime removes only what it sent and leaves the newer edit waiting.
const OUTBOX_KEY = 'openproj:outbox';
// A cycle's kept write is filed under this prefix and its number, and goes out
// as `PUT /api/cycle/<n>`; everything else is a record id.
const OUTBOX_CYCLE = 'cycle:';
const OUTBOX = {
  // A rejected fetch, which no status ever is. Not every error, because the
  // `catch` this is asked from also receives a page's own failure AFTER a
  // commit landed, and a commit that landed is not a save to keep. By name and
  // not `instanceof`, which is false for an error made in another realm.
  lost(error) { return Boolean(error) && error.name === 'TypeError'; },
  all() { return remembered.map(OUTBOX_KEY); },
  store(all) {
    if (Object.keys(all).length) return remembered.set(OUTBOX_KEY, JSON.stringify(all));
    remembered.forget(OUTBOX_KEY);
    return true;
  },
  // Whether the edit is now held. False is a browser that refused the write
  // (a private window, a full quota), and then the caller says "not saved" as
  // it always did: claiming an edit is kept in a store that threw is the one
  // lie this must not tell.
  keep(id, name, base, fields, body) {
    const all = OUTBOX.all();
    let held = all[id] && typeof all[id] === 'object' ? all[id] : null;
    // An edit made on a page that has moved past a clash replaces the clashed
    // entry rather than joining it. That page shows what is stored now, so its
    // base is the one the person decided against; joining it to the old base
    // would clash again for ever, and carrying the old fields onto the new base
    // would quietly write values back over the ones on screen.
    if (held && held.state !== 'waiting' && held.base !== base) held = null;
    const entry = held || {base, fields: {}, body: null, since: Date.now(), turn: 0};
    entry.fields = {...entry.fields, ...fields};
    if (body !== null && body !== undefined) entry.body = body;
    entry.name = name || entry.name || id;
    entry.turn = (entry.turn || 0) + 1;
    // On the same base a clashed edit goes back to waiting as it was, and if the
    // clash still stands it is refused and shown again.
    entry.state = 'waiting';
    delete entry.reason;
    all[id] = entry;
    if (!OUTBOX.store(all)) return false;
    dispatchEvent(new Event('openproj:outbox'));
    return true;
  },
  forget(id) {
    const all = OUTBOX.all();
    delete all[id];
    OUTBOX.store(all);
    dispatchEvent(new Event('openproj:outbox'));
  },
  // What a page says when it has just kept an edit.
  said: 'kept in this browser, and sent when the network is back',
  // For a write that cannot be kept — a create, a delete, a new kind, an
  // upload — asked BEFORE it is sent. When this browser says it is offline the
  // write is not sent at all, so "nothing was sent" is true by construction.
  // Asked after a failure instead, it could be wrong exactly when it matters: a
  // create whose answer was lost may have made the record, and a second press
  // makes two. Null when the browser thinks it is online, and then the write
  // goes and its `catch` says what it always said.
  needs(what) {
    return navigator.onLine === false
      ? `${what} needs the network, and this browser is offline. Nothing was sent; `
        + 'do it again once the network is back.'
      : null;
  },
};

// How much window is left for the one box on a page that is meant to fill it,
// answered the same way by the three views that have one: the graph's canvas, the
// table's rows, the timeline's plot. The box says which it is with `data-fills`.
//
// Both previous answers were guesses at the same measurement. `#cy` asked for
// `78vh`, a fraction of the window that knows nothing about the rows above the
// canvas or the sticky commit bar below it — at an 806px window the canvas ran
// from 268 to 899 while the bar sat across 759–806, so 140px of it was underneath
// the bar and two nodes loaded hidden there. `.table-scroll` asked for
// `100vh - 15rem`, which is the same guess with the stack counted by hand, and it
// had already been wrong once: the page gained a heading and the box ran off the
// bottom of the window.
//
// So nothing below enumerates what is above the box or below it. `above` is where
// the box begins and `below` is everything after it as far as the end of the
// body — commit bar, its margin, the page's own bottom padding — which means a
// row added, moved or dropped is measured rather than re-counted. Being
// re-counted by hand is how both of those guesses went wrong.
const ROOT = document.documentElement;
// Under this the window has nothing left to give and the page scrolls instead —
// which is the honest answer at a window that short, and better than a canvas
// sized to a sliver. It is a floor on the number REPORTED, not a height the box
// is padded to: the table and the timeline take it as a cap, so a plan of two
// bars is still two bars tall and only the graph, which has no size of its own,
// is actually this tall.
// 9rem, resolved against the root's own font size rather than assumed to be
// 144px: a reader who has asked for larger text has taller rows to fit as well.
const ROOM_FLOOR = 9 * parseFloat(getComputedStyle(document.documentElement).fontSize);
let roomIs = '';
// What the subtraction above cannot see, learned by looking at the result.
//
// `--room` is `innerHeight - above - below`, and `below` is measured as
// `document.body`'s bottom less the box's. That is every element after the box
// AS THE BODY REPORTS IT, which is not always every pixel the page turns out to
// be: a margin that collapses through the body, a sub-pixel that rounds the
// wrong way, a root-level padding the body's own border box excludes, or simply
// a browser that computes one of those differently — jcanton, 2026-08-25, still
// seeing a page scrollbar on `/table` in Firefox at a window where Chrome has
// none, on a build where the arithmetic says there should be nothing left over.
//
// So the formula is the estimate and the PAGE is the authority. After the box is
// given its height, whatever the document still overflows by is added here and
// taken off the next answer. It is remembered rather than recomputed from
// nothing each time, because the thing it is correcting for does not go away
// when the window moves.
//
// This is `chromeOverhead`'s bargain in `table.py`, one level up: "Once round to
// find out what the border costs, and once more to pay for it." A measurement
// that can be checked against reality should be.
let roomSlack = 0;
function measureRoom() {
  const box = document.querySelector('[data-fills]');
  // The timeline hides its plot when there are no bars, and a box with no layout
  // reports zeros — which would hand every page with an empty view a room of one
  // window minus nothing.
  if (!box || !box.getClientRects().length) return false;
  const rect = box.getBoundingClientRect();
  // From the top of the document, so a page that happens to be scrolled when this
  // runs measures the same as one that is not.
  const above = rect.top + scrollY;
  // **What is actually after the box, element by element, and not the distance
  // to the body's bottom.**
  //
  // It was `document.body.getBoundingClientRect().bottom - rect.bottom`, and
  // that stopped being the same question the moment the body became a column
  // with a pinned footer: `#main` grows to fill the window, so the space it
  // grew into sits between this box and the body's bottom and was counted as
  // something to leave room for. The box could then never grow into it — the
  // formula returned the height it already had, a fixed point, and the deck sat
  // with a band of empty page between its last slide and the footer.
  //
  // Walking the elements says what a reader means by "below": the things that
  // have to stay visible. Flex slack is not an element, so it is not counted,
  // and the box grows until there is none left. `offsetHeight` plus margins,
  // because a margin is room the layout takes and a border box does not report —
  // the same omission that let the footer's own margins go unmeasured.
  let below = 0;
  for (let el = box; el && el !== document.body; el = el.parentElement) {
    for (let after = el.nextElementSibling; after; after = after.nextElementSibling) {
      const style = getComputedStyle(after);
      if (style.display === 'none' || style.position === 'fixed' ||
          style.position === 'absolute') continue;
      below += after.getBoundingClientRect().height
        + parseFloat(style.marginTop) + parseFloat(style.marginBottom);
    }
    const own = getComputedStyle(el.parentElement || document.body);
    below += parseFloat(own.paddingBottom) || 0;
  }
  // Floor, not round. These are sub-pixel measurements and the whole point of the
  // number is that the page does not scroll: half a pixel rounded up is a
  // scrollbar, and half a pixel rounded down is invisible.
  // **One pixel given away, on purpose.** `above` and `below` are sub-pixel
  // measurements and the height applied from them is an integer, so the two can
  // disagree by a fraction — and a fraction of a pixel of overflow is a real
  // scrollbar in Firefox while `scrollHeight` and `clientHeight`, which are
  // rounded integers, report no overflow at all. That is why the slack above
  // could not see it: the correction asks the document a question the document
  // answers in whole pixels.
  //
  // jcanton, 2026-08-25, after the slack shipped: still a scrollbar on `/table`
  // in Firefox, "only at 100% page zoom" — the one zoom where CSS pixels and
  // device pixels line up and nothing else rounds the fraction away — "and it
  // must be just 1-2px because there is nothing to scroll".
  //
  // A pixel of a box that is hundreds tall is invisible. A scrollbar is not.
  const value = Math.max(
    ROOM_FLOOR, Math.floor(innerHeight - above - below - roomSlack) - 1) + 'px';
  if (value === roomIs) return false;
  roomIs = value;
  ROOT.style.setProperty('--room', value);
  // For anything that has to be told in its own language rather than in CSS:
  // cytoscape measures its container when it is built and never looks again.
  dispatchEvent(new Event('openproj:room'));
  return true;
}

// Measured again until the answer stops moving, and at most a few times.
//
// Giving the box its height can take the page's own scrollbar away, and on a
// platform whose scrollbar has width that widens the page and rewraps the filter
// bar above the box — so the first answer was measured against a layout that the
// answer itself replaced. Where scrollbars are overlays it settles on the first
// pass and the second is one subtraction; the bound is what says a layout that
// has not settled in four frames is not going to.
//
// `fitRoom` takes no arguments on purpose: it is handed straight to
// `addEventListener`, and a counter as a default parameter would have been
// re-seeded with an Event on every resize.
//
// **A correction is kept only if the page took it.** The slack assumes that
// whatever the document overflows by is height the box can give back, and that
// is not always so: something outside the box can overflow the document on its
// own. On a phone the likely one is the browser's toolbar: once it slides away
// `100dvh` is taller than the root's `clientHeight`, which stays the height of
// the window with the toolbar showing. Taking height off the box changes
// neither number, so the same overflow came back on every pass and was added
// again each time: three passes, three times the overflow, all of it drawn as
// empty page between the box and the footer. jcanton, 2026-09-25, with phone
// screenshots of the graph and of a record: "very visible on mobile but also on
// PC, especially in the record edit view". Measured in Chrome, a stray 41px
// overflow on the edit view left a 123px band.
//
// So each pass says what it took off and what it was paying for, and the next
// pass checks whether the overflow actually shrank. If it did not, the
// overflow was never the box's to fix: the correction is handed back and the
// settle stops.
//
// `turn` is which settle this is. Every `resize` starts one, a phone's toolbar
// fires a burst of them while it slides, and a settle already waiting on a frame
// used to go on adding to the one `roomSlack` the newer settle had just reset.
// Five resizes in one burst left the band at 205px, which is why the gap was
// "sometimes enlarged": its size depended on how many events the gesture fired.
// A newer settle ends every older one.
let roomTurn = 0;
function settleRoom(passes, turn, owed) {
  if (turn !== roomTurn) return;
  const moved = measureRoom();
  // What the page still overflows by, asked AFTER the box has been given its
  // height. Anything here is height the subtraction did not know about, so it
  // goes into the slack and comes off next pass. Bounded by the same pass count
  // as the loop it lives in: a layout that has not settled in four frames is not
  // going to, and a correction that keeps growing is better stopped than
  // trusted.
  const over = ROOT.scrollHeight - ROOT.clientHeight;
  if (owed && over >= owed.over) {
    roomSlack -= owed.took;
    measureRoom();
    return;
  }
  if (over > 0 && passes > 1) {
    roomSlack += over;
    requestAnimationFrame(() => settleRoom(passes - 1, turn, {over, took: over}));
    return;
  }
  if (moved && passes > 1) requestAnimationFrame(() => settleRoom(passes - 1, turn));
}
// The slack is forgotten before each fresh settle and learned again. It corrects
// for whatever the current layout hides, and a window that has just grown may
// hide less — so carrying the old number forward would leave the box short of
// the room it now has, for ever, with nothing on screen to say why.
function fitRoom() { roomSlack = 0; settleRoom(4, ++roomTurn); }
</script>
<main id="main">
{#- What the plan holds that is not a record, on every page because the shell
    draws it and no page can forget. Inside `<main>` and first, so "Skip to the
    content" lands on it: everything in these files is missing from every count,
    every row, every bar and every node on the page, and there is nothing else
    that says so.

    The quiet failure is the one this is here for. Before it, a file that would
    not parse answered 500 on all eight routes — loud, permanent, and at least
    unmistakable. Skipping the file and saying nothing would trade that for a
    table that draws fifteen of sixteen tasks and looks completely normal, which
    is worse: you cannot act on what you cannot see is missing. -#}
{% if unreadable %}<section id="unreadable" class="unreadable">
<p class="headline">{{ headline }}</p>
<ul>{% for one in unreadable %}
  <li><code>{{ one.path }}</code> — {{ one.why }}</li>{% endfor %}
</ul>
<p class="hint">Fix them in git and reload. Everything else in the plan is here.</p>
</section>
{% endif -%}
{#- Its sibling, and a second <section> rather than more <li>s in the one above:
    the two say opposite things about the same kind of file. That banner says the
    file is not in the plan; this one says it is, that everything else in it is in
    force, and that one setting in it could not be used as written — a number that
    is not one, so the page is drawing a date or a bar off a bound nobody chose, or
    a `views` or `kinds` that names something it cannot switch, so the nav is what
    the tool made of it rather than what was written. Folded into one list the
    headline would have to be true of both, and the only sentence true of both is
    "something is wrong with some files", which is not a sentence anybody can act
    on.

    `.unreadable` for the paint, because the two ARE the same weight and a second
    colour would be a channel carrying nothing. The `id` differs so a test and a
    reader can tell them apart, which is the only thing that has to. -#}
{% if unusable %}<section id="unusable" class="unreadable">
<p class="headline">{{ unusable_headline }}</p>
<ul>{% for one in unusable %}
  <li><code>{{ one.path }}</code> — {{ one.why }}</li>{% endfor %}
</ul>
<p class="hint">Fix them in git and reload. Everything else in the plan is here,
  and so is the rest of each of these files.</p>
</section>
{% endif -%}
{#- The pile banner: the loud middle of the deferred push's escalation, between
    the table's quiet per-row mark and the 503 the store answers past the pile
    ceiling (design/deferred-push.md, "Saying it on the page"). In the shell
    because the graph, the timeline, the cycles and the record page have no
    mark of their own and rely on it; in flow at the top of <main>, in the
    `.unreadable` strip's own position and shape, because "saves that have not
    reached GitHub" is the same KIND of news as "files that are not on this
    page" — about the plan, not about a control. Live pages only: a rendered
    file has no server whose pile this could be. Filled by `showPile` below,
    numbers only, through textContent. -#}
{% if live %}<div id="pile" role="status" aria-live="polite" hidden></div>
<script>
// What this page can redraw of the plan's news by itself, and what it cannot
// (design/plan-news.md, "The browser half"): `{ids, quiet, loud, refresh,
// judge, pollMs}`, read by `planNews` and `hear` further down. Declared here,
// ahead of the page's own scripts, because a page registers at its top level and
// a function declared in a later `<script>` does not exist yet when an earlier
// one runs. The last call wins: a page that registers again replaces its spec.
let LIVE = null;
function live(spec) {
  LIVE = spec || null;
  // The poll is armed further down; a page registering before it exists is
  // read when it is.
  if (typeof pollEvery === 'function') pollEvery();
}
</script>
{% endif -%}
{#- `fills`: this page has no one box of its own to give the window's remaining
    height to, so the whole of its content becomes that box and scrolls inside
    it. What it buys is what every other page already has — the nav above and the
    footer below stay where they are instead of scrolling away with the content.

    jcanton, 2026-09-16: "all pages except for the /detail page have fixed header
    and footer" — and the help page, and on a look the cycles pages and the create
    form as well. Nothing in this app is `position: fixed`: a page keeps its nav
    and its footer in view by not scrolling the document at all, and the six pages
    that had no `[data-fills]` box were the six that scrolled it.

    Here and not in each page's own template, because the alternative is the same
    wrapper written six times and forgotten on the seventh. A page with a box
    worth pinning something above — the Records list and the Table keep their
    search and filter bars out of the scroller — still marks its own and passes
    nothing here.

    Outside the wrapper on purpose: `#unreadable` and `#pile` above, which are
    news about the plan rather than the plan, and belong where they cannot be
    scrolled past. -#}
{% if fills %}<div class="pagefill" data-fills>
{{ content }}
</div>
{% else %}{{ content }}
{% endif -%}
</main>
{#- What is running, and what it is running ON. jcanton, 2026-08-25: "can we have
    the app version show up in the web interface?"

    Two facts and not one, because they answer different questions and reading
    one for the other has already cost this project an afternoon — `AGENTS.md`
    says so in as many words: the version moves only on a deploy and names this
    CODE; the plan's sha moves whenever anybody saves a record and names the
    DATA. Somebody who reads a moving sha as the version concludes a deploy
    landed because a colleague edited a pitch.

    The version is rendered; the sha is filled in by the health poll that is
    already running for the pile banner — no second request for it, and on a
    rendered file there is no server to ask, so that half simply stays empty.

    In the footer because it is reference and not news. It is on every page, out
    of the reading column, and it is the first thing anybody asks for when a
    page behaves unexpectedly. -#}
{#- A row of facts and links, and the separators between them are the
    stylesheet's rather than the template's. Written as literal ` · ` text this
    row said `openproj 0.37.0 · · Report issue` for the whole of the second or two
    before the health poll answered, and permanently on any page where it never
    did — a dangling separator beside an empty box, which reads as a page that
    failed to draw something rather than as a fact that has not arrived.
    `#planhead:empty` takes the span out and `* + *::before` takes its dot with
    it. -#}
<footer id="build">
  {#- Every item on the row says what it is when hovered, and in one register: the
      code and the data, worded so that neither can be read for the other. Two of
      four did, and the two that did not were the two a reader most needed told
      apart. -#}
  <a id="version" href="https://github.com/C2SM/openproj/releases/tag/v{{ version }}"
    title="the code behind the app">openproj {{ version }}</a>
  {%- if live %}<span id="planhead" title="the database for the plan"
    {%- if links.plan %} data-plan="{{ links.plan }}"{% endif %}></span>{% endif %}
  {#- jcanton, 2026-08-27, asking for it here and not in the nav: it is the thing
      you reach for at the moment the page in front of you is wrong, which is the
      moment you are already reading this row for the version to quote. `issues/new`
      on the TOOL's repository and never the plan's — a bug in the app is not a
      record in somebody's plan, and the two repositories stay two.

      Help just before it, for the same reason: the documentation is what
      you open when a page is not doing what you expected. It left the nav for
      this row (see `_OFF_NAV`), so this is also where the Help page marks itself.

      **In a `<span>`, and the span is the whole of a defect.** The row's dots are
      each child's own `::before`, and a `::before` is drawn inside the box of the
      element it belongs to — so with the link a child of the row, the Help page
      drew its separator inside the you-are-here box, in the accent and at 600, as
      `[· Help]`. Seen on a screenshot, not in a test: every rule resolved the way
      it was meant to. The span takes the dot and the link inside it takes the
      box, and as an inline box inside a flex item the link's padding widens the
      mark without making the row any taller on the one page that draws it. -#}
  {#- `title` as well as `data-keys`: `labelKeys` adds the key to it in the browser,
      and a page whose script never ran still says what the link is. -#}
  <span id="buildhelp"><a href="{{ links.help }}" data-keys="go-help" title="Help"
    {%- if help_here %} aria-current="page"{% endif %}>Help</a></span>
  {#- Its own item on the row and a word, where it was a `?` button hung off Help:
      Help and the sheet are two different things, and a button in the shared
      button's chrome was the one item on the row that did not read like the rest.
      In a `<span>` for the reason Help is — the row's dot is drawn inside the box
      that owns it, and inside the button it would be part of what you click. The
      name says "Keyboard" because "Shortcuts" alone is the row's shorthand and a
      screen reader hears the name without the row around it. -#}
  <span id="buildkeys"><button type="button" id="keysbutton" data-keys="sheet"
    title="Keyboard shortcuts" aria-label="Keyboard shortcuts">Shortcuts</button></span>
  <a id="report" href="https://github.com/C2SM/openproj/issues/new"
    title="Report issue">Report issue</a>
  {#- A repository in `repositories:` whose pull requests are drawn as plain text
      and never looked up: a forge openproj does not read, or a host the server
      could not ask. jcanton, 2026-11-25, asking for it here. On every page,
      because a reference that silently stopped being a link is the empty that
      looks like broken (F1), and in the footer because it is about the plan's
      setup and not about the page in front of anybody. -#}
  {%- set unread = links.unread_repositories() %}
  {%- if unread %}
  <span id="forgewarn" title="{% for url, why in unread %}{{ url }}: {{ why }}
    {%- if not loop.last %}&#10;{% endif %}{% endfor %}"><span aria-hidden="true">⚠</span>
    {{ unread|length }} {{ "repository" if unread|length == 1 else "repositories" }} not
    read<span class="sr-only">: {% for url, why in unread %}{{ url }}, {{ why }}
    {%- if not loop.last %}; {% endif %}{% endfor %}</span></span>
  {%- endif %}
  {#- What does not fit on the row, folded away. jcanton, 2026-09-25: the footer
      "on mobile takes up too much space: I'd rather it be only one line with a
      meatball/hamburger/arrow menu where the items that do not fit get hidden".
      Hidden until `foldBuild` below finds something that does not fit, so a
      window wide enough for the whole row draws no button at all. A
      `<details>` because it is how every other thing on a phone folds away
      here: the filter bar, the key and the window controls. -#}
  <details id="buildmore" hidden>
    <summary title="More" aria-label="More">⋯</summary>
    <div class="buildshelf"></div>
  </details>
</footer>
{#- Filled by `openSheet` from the shortcuts live on this page, so it lists
    nothing a page does not do. -#}
{#- Close first, because a modal focuses its first control: with the switch
    first, a long sheet opened scrolled to its foot. -#}
<dialog id="keysheet" aria-labelledby="keysheet-h">
  <div class="keyhead"><h2 id="keysheet-h">Keyboard shortcuts</h2>
    <button type="button" id="keysheet-close">Close</button></div>
  <div class="keylist"></div>
  <p class="keyswitch"><input type="checkbox" id="singlekeys" autocomplete="off">
    <label for="singlekeys">Single-key shortcuts</label> <span id="singlekeys-said"></span></p>
</dialog>
<script>
// **Sign-in, the plan picker and the theme toggle move to the footer on a
// phone.** jcanton, 2026-08-26: "I'd move the sign-in and theme and light/dark
// pickers to the footer, or an overflow hamburger menu in the nav: currently
// they occupy one extra row".
//
// The footer and not a hamburger, and the reason is what each of these three
// controls is. A hamburger is for things you go looking for; these are things
// you set once — which plan, which theme — and then never touch, plus a sign-in
// that reads are deliberately public without. A row of its own above the plan is
// the most expensive place on a phone to keep three controls nobody presses
// twice, and the footer already exists on every page with a line of room in it.
//
// **A relocation and not a second copy.** CSS cannot move a node between
// parents, and rendering the corner twice would be two sign-in buttons in one
// document — two ids, two `#who` fills, and a script that writes to whichever it
// finds first. So the one element is appended to whichever parent the width
// calls for, both ways, whenever the query changes: a phone turned to landscape
// mid-session must not leave the theme toggle in a footer the nav has room for.
//
// `NARROW` and not `PHONE`, which `_FILTER_JS` already declares on the three
// filtering views — these two scripts share one global scope and a page carrying
// both would redeclare it. Same number, and it is the app's one narrow
// breakpoint; the CSS above says it in `@media (max-width: 40rem)`.
const NARROW = matchMedia('(max-width: 40rem)');
const CORNER = document.querySelector('nav .corner');
const NAVBAR = document.querySelector('nav');
const BUILD = document.getElementById('build');

const BUILD_MORE = document.getElementById('buildmore');
const BUILD_SHELF = BUILD_MORE && BUILD_MORE.querySelector('.buildshelf');

function stowCorner(narrow) {
  if (!CORNER || !BUILD || !NAVBAR) return;
  const home = narrow ? BUILD : NAVBAR;
  // Appending a node that is already the last child of `home` is a no-op that
  // still moves focus off it in some browsers, so the question is asked first.
  // In the footer it goes before the fold, which stays the last thing on the row.
  if (CORNER.parentElement !== home) home.insertBefore(CORNER, home === BUILD ? BUILD_MORE : null);
}

// **The footer is one line, and what does not fit goes into `#buildmore`.**
// The row cannot wrap (see `#build`), so "does not fit" is simply the row being
// wider than the footer, and the fold takes items off it one at a time until it
// is not.
//
// This is the order they go in, first to last, and it is the whole of the
// design. The build facts go first because they are reference and not news:
// nobody reads the version until something behaves oddly. Then the three things you
// reach for when a page is wrong, then the palette, then who you are. The theme
// toggle goes last, because it is one small button and the one control here
// somebody presses on a phone in the dark.
//
// A relocation and not a copy, for the reason `stowCorner` gives: one element,
// one id, one listener. `BUILD_ITEMS` is where each one lives, in the order it
// is drawn: the footer's own six, then the corner's three. An item goes back
// in front of the next of its neighbours that is still at home, or else to the
// end of its home. In the footer the end is just before the corner, or before
// the fold button when the corner is in the nav. Only items whose home is in the
// footer can fold: the corner in the nav is not this row's to fold.
//
// Remembered as homes and an order, and not as comment nodes left behind as
// place markers, which was the first version of this. `tests/js/drive.js`
// builds these pages without comment nodes, and every page it drove stopped
// on `document.createComment` before its interesting half had run.
const BUILD_ITEMS = ['#version', '#planhead', '#buildhelp', '#buildkeys', '#report',
                     '#forgewarn', '#who', '.corner .schemepick', '#theme']
  .map(selector => document.querySelector(selector))
  .filter(Boolean)
  .map(el => ({el, home: el.parentElement}));
const BUILD_FOLDS = ['#planhead', '#version', '#report', '#buildkeys', '#buildhelp',
                     '#forgewarn', '.corner .schemepick',
                     '#who', '#theme']
  .map(selector => document.querySelector(selector))
  .map(el => BUILD_ITEMS.find(one => one.el === el))
  .filter(Boolean);

function unshelve(one) {
  const later = BUILD_ITEMS.slice(BUILD_ITEMS.indexOf(one) + 1)
    .find(other => other.home === one.home && other.el.parentElement === one.home);
  const end = one.home !== BUILD ? null
    : CORNER && CORNER.parentElement === BUILD ? CORNER : BUILD_MORE;
  one.home.insertBefore(one.el, later ? later.el : end);
}

function foldBuild() {
  // A row nothing is drawing has nothing to fold. This is the test `measureRoom`
  // makes of its box, and for the same reason.
  if (!BUILD_MORE || !BUILD_SHELF || !BUILD || !BUILD.getClientRects().length) return;
  for (const one of BUILD_ITEMS) if (one.el.parentElement === BUILD_SHELF) unshelve(one);
  BUILD_MORE.hidden = true;
  const fits = () => BUILD.scrollWidth <= BUILD.clientWidth;
  if (fits()) { BUILD_MORE.open = false; return; }
  BUILD_MORE.hidden = false;
  for (const one of BUILD_FOLDS) {
    if (one.home !== BUILD && one.home.parentElement !== BUILD) continue;
    BUILD_SHELF.append(one.el);
    if (fits()) break;
  }
  // In the menu they read in the order the row had them, not in the order they
  // were taken off it.
  BUILD_SHELF.append(...BUILD_ITEMS
    .filter(one => one.el.parentElement === BUILD_SHELF).map(one => one.el));
}

// For the two things that change the row's width after load without the window
// changing: the plan's sha arriving and the sign-in being filled in. The room
// is measured again after, because the row's height is its tallest item and the
// fold can take the tallest one, the theme toggle, off it.
function refoldBuild() {
  foldBuild();
  if (typeof fitRoom === 'function') fitRoom();
}

stowCorner(NARROW.matches);
foldBuild();
NARROW.addEventListener('change', event => { stowCorner(event.matches); refoldBuild(); });
// Before the shell's own `resize` listener, which is registered further down, so
// the room is measured against a footer that has already folded.
addEventListener('resize', foldBuild);
if (document.fonts) document.fonts.ready.then(foldBuild);
// A menu closes the way the others on these pages do: a press anywhere else, or
// Escape, which hands focus back to the button that opened it. The Escape stops
// here, because on the record page Escape also ends an editing session, and
// closing a menu must not do that.
if (BUILD_MORE) {
  document.addEventListener('pointerdown', event => {
    if (BUILD_MORE.open && !BUILD_MORE.contains(event.target)) BUILD_MORE.open = false;
  });
  BUILD_MORE.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || !BUILD_MORE.open) return;
    event.stopPropagation();
    BUILD_MORE.open = false;
    BUILD_MORE.querySelector('summary').focus();
  });
}

// Three states, and the button walks them: following the browser, light, dark.
// There were two, with nothing stored meaning "follow" and the first click
// storing the opposite of what was on screen, and that was a door with no way
// back: once clicked, the page was pinned for good, and following the browser
// again meant clearing localStorage by hand. jcanton, 2026-12-04, chose the
// cycle over clearing the choice whenever it matched the browser.
const THEME = document.getElementById('theme');
const THEMES = ['', 'light', 'dark'];

function chosenTheme() {
  const chosen = document.documentElement.dataset.theme || '';
  return THEMES.includes(chosen) ? chosen : '';
}

// The glyph is the STATE, not the destination: a sun while the page is pinned
// light, a moon while it is pinned dark, and a half circle while it follows the
// browser. It was the other way round once — a moon on a light page, meaning
// "click for dark" — and jcanton read it as a label rather than as a button and
// found it inverted (2026-09-16: "swap light/dark icons: currently the moon is
// shown in light mode and vice-versa"). The title and the aria-label stay the
// destination, because those are read as an action by anybody who reaches them:
// "Dark mode" on the sun is what the click does.

const THEME_NAME = {'': 'Follow the browser', light: 'Light mode', dark: 'Dark mode'};

function nextTheme() {
  return THEMES[(THEMES.indexOf(chosenTheme()) + 1) % THEMES.length];
}

function labelTheme() {
  THEME.dataset.mode = chosenTheme() || 'follow';
  THEME.title = THEME_NAME[nextTheme()];
  THEME.setAttribute('aria-label', THEME.title);
}

THEME.onclick = () => {
  const next = nextTheme();
  if (next) {
    document.documentElement.dataset.theme = next;
    remembered.set('openproj:theme', next);   // and a browser that refuses still switches
  } else {
    // No attribute at all, which is what the guarded media query answers.
    delete document.documentElement.dataset.theme;
    remembered.forget('openproj:theme');
  }
  labelTheme();
  // Anything painted by script rather than by the stylesheet — the graph — has
  // to be told, because its colours were read once when it was built.
  dispatchEvent(new Event('themechange'));
};

// A page that follows the browser follows it as it changes, the graph included:
// only the label was told before, and a canvas drawn at noon stayed light on a
// page that had turned dark around it.
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
  labelTheme();
  if (!chosenTheme()) dispatchEvent(new Event('themechange'));
});
labelTheme();

// The palette. A scheme is sixteen colours on the root element and nothing else,
// so switching one is one attribute — and the graph, which read its colours once
// when it was built, is told the same way the light/dark switch tells it.
const SCHEME = document.getElementById('scheme');
if (SCHEME) {
  SCHEME.value = document.documentElement.dataset.scheme || '';
  rungFace(SCHEME);
  SCHEME.onchange = () => {
    const chosen = SCHEME.value;
    if (chosen) document.documentElement.dataset.scheme = chosen;
    else delete document.documentElement.dataset.scheme;
    remembered.set('openproj:scheme', chosen);
    dispatchEvent(new Event('themechange'));
  };
}

// Who is signed in, asked rather than rendered.
//
// The session is an HttpOnly cookie, so a script cannot read it and the server
// is the only one who knows. `/api/me` answers `{}` for a stranger rather than
// 401: a page nobody has to sign in to read would otherwise log an error on
// every load for the ordinary case, and an error that means "everything is fine"
// is an error nobody reads twice.
//
// The whole thing is behind a catch because the static export runs this same
// script from file://, where there is no server to ask. The corner stays hidden,
// which is what a file with no session should show.
(async () => {
  const WHO = document.getElementById('who');
  let me = {};
  try {
    const response = await fetch('/api/me', {headers: {'Accept': 'application/json'}});
    if (!response.ok) return;
    me = await response.json();
  } catch (error) { return; }
  // The one reading of who this is, handed on: the switch between the team's
  // openproj and a laptop's reads it rather than asking a second time.
  dispatchEvent(new CustomEvent('openproj:me', {detail: me}));

  // Built as elements rather than as a string of markup, for two reasons that
  // point the same way. A login is somebody's typed text, and `textContent`
  // cannot be talked into being a tag. And the export's dead-link check reads
  // every href attribute in the file as a page that must exist — the check reads
  // the source, not the DOM, so a link that only ever exists where a server
  // answered would have had to be written in as an exception, and an exception
  // is a hole somebody has to keep true. (The check is literal enough that this
  // very comment failed it once, spelling the attribute out.)
  const element = (tag, text, klass) => {
    const made = document.createElement(tag);
    if (text !== undefined) made.textContent = text;
    if (klass) made.className = klass;
    return made;
  };

  WHO.replaceChildren();
  if (me.auth === 'tailscale') {
    // The tailnet said who this is, so there is nothing to sign in to and
    // nothing to sign out of: a Sign in here would lead to a GitHub sign-in no
    // tailnet server has configured, and Sign out would answer with the same
    // person on the next request. Somebody it did not name reads, and the
    // reason is the tailnet's own sentence — visible as a word, whole on hover
    // and to a screen reader, because it is long and names an address.
    if (me.login && me.choices) {
      // A shared device: the tailnet names it by one person, and anybody on
      // the list may pick who it writes as (`acting_as`, `web.py`). A native
      // select, because it is the one control a tablet, a phone and a screen
      // reader all already know how to drive.
      const pick = document.createElement('select');
      pick.setAttribute('aria-label', 'Writing as');
      pick.title = 'Writing as — the name this device saves under';
      for (const login of me.choices) {
        const option = element('option', login === me.device ? `${login} (this device)` : login);
        option.value = login;
        option.selected = login === me.login;
        pick.append(option);
      }
      pick.onchange = async () => {
        pick.disabled = true;
        try {
          const response = await fetch('/api/as', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'Accept': 'application/json'},
            body: JSON.stringify({login: pick.value}),
          });
          // Reloaded rather than patched: who may edit what — the icon picker,
          // the editor's socket, a stamped `reported_by` — is decided when the
          // page is served, so the page has to be served again to be right.
          if (response.ok) { location.reload(); return; }
        } catch (error) { /* said below */ }
        pick.value = me.login;
        pick.disabled = false;
        announce('Could not switch who this device writes as');
      };
      WHO.append(pick);
    } else if (me.login) {
      WHO.append(element('span', me.login));
    } else {
      const reading = element('span', 'read-only', 'warn');
      reading.title = me.refusal || '';
      WHO.append(reading);
    }
  } else if (me.auth === 'local') {
    // A laptop's own server knows one person and has no session to end, so
    // the name alone: a Sign out here would sign nobody out.
    WHO.append(element('span', me.login));
  } else if (!me.login) {
    // A link and not a form: `/login` starts an OAuth redirect, which is a
    // navigation, and the state cookie it sets is what makes the callback safe.
    // Carrying where it was pressed, so the sign-in comes back to this page
    // rather than to the front one; the server keeps only a path of its own.
    const link = element('a', 'Sign in');
    link.href = '/login?' + new URLSearchParams({next: location.pathname + location.search});
    WHO.append(link);
  } else {
    WHO.append(element('span', me.login));
    // Signed in and not a member is signed in and still cannot write, and that
    // is the state worth saying out loud: the alternative is a refusal at the
    // moment of saving, which reads like the tool is broken.
    if (!me.member) WHO.append(element('span', `(not in ${me.org})`, 'warn'));
    const form = document.createElement('form');
    form.method = 'post';
    form.action = '/logout';
    form.append(element('button', 'Sign out'));
    WHO.append(form);
  }
  WHO.hidden = false;
  refoldBuild();
})();

// `2026-09-01` as `01.09.2026` — `_read_date`'s twin, and the second copy of a
// format written in two languages.
//
// It has to be in both: the server prints the dates a page is rendered with, and
// this one has to change as somebody picks a date, which is a thing only the
// browser sees. `test_both_halves_of_the_app_write_a_date_the_same_way` drives
// the two against the same strings rather than trusting them to agree.
//
// Anything that is not three dash-separated parts comes back untouched, which
// covers the empty box and the em dash below.
function readDate(iso) {
  const parts = String(iso || '').split('-');
  return parts.length === 3 ? `${parts[2]}.${parts[1]}.${parts[0]}` : String(iso || '');
}

// **There is no echo beside a date box any more**, and the trade is worth
// stating because it is one.
//
// Every `<input type=date>` was followed by a `.iso` span repeating the value in
// dd.mm.YYYY, because the box itself is drawn by the browser in the READER's
// locale — the same stored 2026-09-01 reads as 01/09/2026 at one desk and
// 09/01/2026 at the next, and neither reader can tell which. The echo said which
// day it was in the app's own format.
//
// jcanton, 2026-08-25, having used it: "the date pickers in the cycle are still
// mm/dd/yyyy and on their right is the date reprinted as dd.mm.yyy ... delete the
// echo: it's confusing to have both formats." Two formats on one line is a
// question rather than an answer, and he is the reader.
//
// What comes back is the original ambiguity, for anybody whose browser draws a
// month first. Chrome and Safari honour the document's `lang` and already draw
// 25.08.2026; Firefox follows the operating system and will not. That is the
// cost, it is known, and it was chosen — this note is here so the next person to
// meet a misread date finds the decision rather than the bug.
//
// `readDate` stays. It is the browser's half of one format written in two
// languages, `test_both_halves_of_the_app_write_a_date_the_same_way` drives it
// against `_read_date`, and it is what any future date this page draws goes
// through.

// The box is measured once the page around it exists, and again on each of the
// two things that move the answer.
//
// A `ResizeObserver` on the body was the first version of this and it is not
// here, because it could not be tested: an observer is delivered on a rendering
// frame, and a headless run under a virtual clock produces two frames in three
// seconds while a background tab produces none — so a run that reported "it
// works" and a run of an observer that had been deleted were the same run. A
// mechanism whose absence no test can see is the shape of every defect the six
// audits before this one turned up. These two are events, and an event fires
// whether or not anybody is looking at the page.
//
// What that costs is the case neither event covers: a row that appears below the
// box after load without the window changing. There is one — the graph's commit
// bar, which grows a line of buttons on entering edit mode — and it calls
// `fitRoom` itself.
fitRoom();
addEventListener('resize', fitRoom);
// The inlined face swaps in after the first layout, and every row above the box
// changes height with it. Same hook the graph repaints its own tokens on, and for
// the same reason: a measurement taken before the face lands is a measurement of
// the fallback's metrics.
if (document.fonts) document.fonts.ready.then(() => fitRoom());

// --- where "back" goes ------------------------------------------------------
//
// The record page's back link read "← all records" and went to the records list
// from wherever you had arrived: open a record off the table, the graph or a
// cycle, press back, and you landed on a third page with the filter, the sort
// and the scroll you had left behind all gone. The page that knows where you
// came from is the page you came FROM, so it says so on the way out.
//
// A stamp in the tab's own store and not `document.referrer`, which is empty
// over `file://` and would therefore have been dead in the static export — the
// copy that is hardest to get back to a view in — in every browser there is.
// A store is dead there in some of them and not others: Chrome 151 on macOS
// gives a `file://` document the origin `file://` and a working store, and the
// Linux headless build the tests run on gives it an opaque `null` origin and
// refuses. So the export is best-effort by construction, which is what the
// rendered link being the answer already means: where the store is refused the
// back link is the records list, exactly as it was before any of this.
//
// The switch is `ORIGIN`, which the shell fills in for a view and leaves empty
// for the pages that are not one: the record page, the create form and Help,
// which `_OFF_NAV` explains. Nothing here decides between them twice: a page
// with a name stamps, a page without one reads.
const ORIGIN_KEY = 'openproj:origin';
const ORIGIN = {{ origin|tojson }};
// Again every time a page rewrites its own address, and not only on load. A
// filter typed after the page loaded is written into the address by
// `replaceState`, and a stamp taken at load still named the address before it:
// the back link from a record opened off `/table?q=solver` went to `/table`.
// Called from `settled` (the filter bar) and from the betting table's search,
// which are the two places that write a query into the address.
function stampOrigin() {
  if (!ORIGIN) return;
  // `pathname` and `search`, not `href`. It is what makes the stamp a same-page
  // return rather than a same-view one — `/table?owner=ann` and `/cycle/37` are
  // both somewhere you were standing — and it is the allowlist the read below
  // leans on: every address this app serves begins with a slash, and so does
  // every file it exports, whose `pathname` is an absolute path on disk.
  forThisTab.set(ORIGIN_KEY, JSON.stringify({
    href: location.pathname + location.search, label: ORIGIN,
  }));
}
stampOrigin();

// An address off a store is an address somebody's devtools can write, and an
// `href` is the one field here a scheme can be smuggled into. `ORIGIN_PATH` is
// the allowlist, and it is a template variable rather than a literal for a
// reason worth knowing: this block is inside a Python string that is not raw, so
// a backslash written here is eaten before the browser ever sees it. Writing the
// pattern here first made it an unterminated character class — a SyntaxError
// that costs the whole script and not one line.
const ORIGIN_PATH = new RegExp({{ origin_path|tojson }});

// The stamp names a page that may have been switched off since it was written: a
// tab that sat on the Table while somebody committed `views` without it would
// otherwise send its reader, from every record it opens, to a page that answers
// 404. Honoured only while the page it names is one this plan still has — a nav
// href exactly, or in the export a file of that name at the end of an absolute
// path on disk; or, on a server, a per-cycle or deck page under a prefix that is
// still on. `BACK_TO` is the shell's answer to which those are, as data.
//
// A path that ends in a slash is judged as the index file under it, because an
// export put on a web server is reached at `https://host/plan/` as well as at
// `…/plan/index.html`. Judged as it came, that landing was no file of the
// export, and a filter it had been opened with was lost from every back link.
// Only for the export's file names: a server's routes are matched exactly.
const BACK_TO = {{ back_to|tojson }};
function stillHere(href) {
  const path = href.split('?')[0];
  const file = path.endsWith('/') ? path + 'index.html' : path;
  return BACK_TO.exact.some(p => path === p || (!p.startsWith('/') && file.endsWith('/' + p)))
    || BACK_TO.under.some(p => path.startsWith(p));
}

// **Where you came from, or nothing.** A function rather than the inline read it
// was, because a second caller turned up: deleting a record navigates away, and
// the page it should navigate to is the page the back link would have taken you
// to. Two reads of one store, with one allowlist between them and one place to
// change if the shape ever moves.
//
// Guarded, so a caller may ask on a page that stamped rather than read — the
// question "where did I come from" is answerable anywhere, and the answer on a
// view is simply the view before it, which is nothing anybody wants.
function cameFrom() {
  const from = forThisTab.map(ORIGIN_KEY);
  if (typeof from.href !== 'string' || !ORIGIN_PATH.test(from.href)
      || !stillHere(from.href) || !from.label) return null;
  return {href: from.href, label: from.label};
}

if (!ORIGIN) {
  const from = cameFrom() || {};
  if (from.href) {
    // Every article, because the static export writes the whole corpus into one
    // `detail.html` and each record in it carries its own back link. `a.origin`
    // and not `.back a`: the sign-in control the shell fills in later is also
    // an `<a>`, and in the full-page era (gone 2026-08-24) the record page
    // moved it and the theme toggle into this very row — the selector names
    // the one link it means, and stays right if anything joins it again.
    for (const back of document.querySelectorAll('a.origin')) {
      // `setAttribute` and not `back.href =`, which are the same thing in a
      // browser and not in `tests/js/drive.js`: the shim has no reflection, so
      // the property would be set, the attribute would still hold the rendered
      // address, and a test reading either one would be reading a different
      // page from the one a reader gets. Say the thing that is meant.
      back.setAttribute('href', from.href);
      back.textContent = `← ${from.label}`;
    }
  }
}
</script>
{% if live %}
{#- The done-without-a-PR question, for the doors with no box of their own to put
    it in: the table and the record page. The right-click box asks it in its own
    confirmation face. Only on a page that is served, because nothing else can
    write a status. -#}
<dialog id="noprask" aria-labelledby="noprask-q">
  <p id="noprask-q">{{ no_pr.asked }}</p>
  <span class="acts"><button type="button" id="noprask-yes" class="primary">{{ no_pr.yes }}</button>
    <button type="button" id="noprask-no">{{ no_pr.no }}</button></span>
</dialog>
<script>
// Modal, so the page behind it is inert and Tab stays on the two buttons, and
// `covered()` counts an open dialog, so the single-key shortcuts stand down while
// it is up. The door says what happened afterwards; this says nothing itself.
const NO_PR_BOX = document.getElementById('noprask');
let NO_PR_ANSWER = null;
let NO_PR_TURN = 0;
// **Whether a key has gone down inside the question since it opened.** A key
// pressed somewhere else can finish inside it: Enter committing a table cell runs
// the save, and so this, inside its own keydown, and Chrome delivers the rest of
// that press to whatever has the focus by then — the yes button, which it
// activates. The question was answered before anybody saw it, and the waiver
// committed. So a click a key made (`detail === 0`) counts only if that key went
// down in here, and a pointer's click always counts.
let NO_PR_KEYED = false;
NO_PR_BOX.addEventListener('keydown', event => {
  NO_PR_KEYED = true;
  if (event.key !== 'Escape') return;
  // Stopped here, because the table's selection listens for Escape on the
  // document and an Escape that cancelled this question must not also drop the
  // rows it was asked about.
  event.preventDefault();
  event.stopPropagation();
  if (NO_PR_ANSWER) NO_PR_ANSWER(false);
});
// The browser's own Escape on a modal dialog, which would close it unanswered.
NO_PR_BOX.addEventListener('cancel', event => {
  event.preventDefault();
  if (NO_PR_ANSWER) NO_PR_ANSWER(false);
});
const noPrPressed = yes => event => {
  if (!NO_PR_ANSWER) return;
  if (event && event.detail === 0 && !NO_PR_KEYED) return;
  NO_PR_ANSWER(yes);
};
document.getElementById('noprask-yes').onclick = noPrPressed(true);
document.getElementById('noprask-no').onclick = noPrPressed(false);

// Put the question beside `near` and answer whether to go on.
function askNoPr(near) {
  // A second question replaces the first, and the first is answered no: two
  // writes waiting on one box is two doors each believing it was asked.
  if (NO_PR_ANSWER) NO_PR_ANSWER(false);
  const back = document.activeElement;
  const turn = ++NO_PR_TURN;
  return new Promise(resolve => {
    NO_PR_ANSWER = yes => {
      NO_PR_ANSWER = null;
      if (NO_PR_BOX.open) NO_PR_BOX.close();
      if (back && back.isConnected && back !== document.body) back.focus();
      resolve(yes);
    };
    // Opened after the event that asked has finished, which is the other half of
    // `NO_PR_KEYED`: the press that asked is over before the yes button exists
    // under the keyboard at all.
    setTimeout(() => {
      if (turn !== NO_PR_TURN || !NO_PR_ANSWER) return;
      NO_PR_KEYED = false;
      NO_PR_BOX.showModal();
      // Beside what the status was chosen on, so the question reads as being
      // about that record and not about the page.
      const at = near && near.getBoundingClientRect ? near.getBoundingClientRect() : null;
      placeFloat(NO_PR_BOX, at ? at.left : innerWidth / 3, at ? at.bottom : innerHeight / 3);
      document.getElementById('noprask-yes').focus();
    }, 0);
  });
}
</script>
{% endif %}
{% if live %}
{#- role="status" and not a bare div: news that somebody else moved the plan
    under you is the one thing on screen that must reach a reader who is not
    looking at that corner. Polite, because it is not an emergency — the banner
    deliberately does nothing until you press reload. -#}
<div id="moved" role="status" aria-live="polite" hidden
     {%- if links.drawn_from %} data-drawn="{{ links.drawn_from }}"{% endif %}></div>
<script>
// Somebody else committed. A page that can redraw what moved does so quietly,
// through the `refresh` it registered with `live`; otherwise say so and get out
// of the way: reloading over an open editor would throw away work that is not in
// git yet, and the whole point of one Save being one commit is that nothing
// moves under you until you ask. design/plan-news.md, "The rule".
const moved = document.getElementById('moved');
// Commits this tab produced. Every commit comes back down this stream including
// your own, and being told "the plan changed" one keystroke after changing it is
// how a banner becomes wallpaper.
const movedOurs = new Set();
// A write is announced to the stream before the request that made it is
// answered, so the news of your own save can arrive before you know its sha.
// Anything that lands mid-write waits until it does.
let movedWriting = 0;
const movedHeld = [];
addEventListener('openproj:writing', () => { movedWriting++; });
addEventListener('openproj:wrote', event => {
  movedWriting = Math.max(0, movedWriting - 1);
  if (event.detail) movedOurs.add(event.detail);
  if (!movedWriting) while (movedHeld.length) hear(...movedHeld.shift());
});

// A commit somebody else in your co-editing room made is not somebody changing
// the file under you: the text it holds is already in the box in front of you,
// letter by letter, which is what the room is. The banner appeared anyway —
// "this was just changed by somebody else" over a document that had just been
// synced, which is jcanton's report from the deployed service.
//
// Its own event rather than `openproj:wrote`, which also decrements the
// in-flight counter: only the tab that pressed Save owes that one, and every tab
// in the room hears this.
addEventListener('openproj:ours', event => {
  if (!event.detail) return;
  movedOurs.add(event.detail);
  // And if the stream beat the socket to it, the banner is already up about a
  // commit we now know was the room's. Racing is the normal case, not the
  // unlucky one: both arrive from the same write.
  if (movedShowing === event.detail) {
    moved.hidden = true;
    movedShowing = null;
  }
});

// Which commit the banner is currently about, so a late "that one was ours" can
// take it down again.
let movedShowing = null;

// The records this page shows: what it registered, and on a page that registered
// none, the id in its URL. Every page that shows records says which in `ids`:
// the table has nothing in its URL, and `/detail` and the static export say
// "detail" there, so a write to any record on them read as a write to nothing.
function liveIds(spec) {
  if (spec && spec.ids) return spec.ids() || [];
  const here = location.pathname.split('/').pop();
  return here ? [here] : [];
}

// What one piece of news is to a page: 'loud', 'quiet' or 'none'. Pure, so a
// page's rule can be asked about without a stream.
//
// Every default fails noisy. A page that registered nothing hears everything as
// loud, which is the banner every page had before this; news without `moved` —
// the server could not diff, or could not resolve the commit a tab last heard —
// is every key on every record. A page left silently showing yesterday's plan is
// worse than the noise this removes.
function planNews(news, spec) {
  // An image stored for a body that has not been saved yet; nothing on any page
  // draws it until that save, which is news of its own.
  if (news.about === 'asset') return 'none';
  // A person's icon (`PUT /api/icon`), drawn on the People page and nowhere else,
  // and a drawing, drawn only where a body embeds it: neither touches a record,
  // so only a page that judges them can be asked to redraw, and no page is ever
  // stale for the want of one.
  if (news.about === 'icon' || news.about === 'drawing') {
    return spec && spec.judge ? spec.judge(news) : 'none';
  }
  if (!spec) return 'loud';
  if (spec.judge) return spec.judge(news);
  const every = Boolean(news.unknown) || !news.moved;
  const shown = liveIds(spec);
  const keys = new Set();
  if (every) {
    keys.add('came');
    keys.add('went');
  } else {
    for (const id of shown) for (const key of news.moved[id] || []) keys.add(key);
    if ((news.came || []).length) keys.add('came');
    if ((news.went || []).length) keys.add('went');
  }
  // "Every key" is every key of a record the page shows, so a page showing none
  // is asked only about `came` and `went`.
  const allKeys = every && shown.length > 0;
  const hits = list => list === '*'
    ? allKeys || keys.size > 0
    : Array.isArray(list)
      && list.some(key => keys.has(key) || (allKeys && key !== 'came' && key !== 'went'));
  if (hits(spec.loud)) return 'loud';
  if (hits(spec.quiet)) return 'quiet';
  return 'none';
}

// Every piece of plan news reaches the page through here: a frame off the
// stream, a comment, what the health poll or a gap found missed. `missed` is
// news the server worked out for a span of commits, which this tab's own save
// may be at the top of; it is not dropped as ours, because the span holds
// somebody else's commits too — that is why it was asked for. That errs noisy in
// two cases, and both are the banner over a page that was only stale by its own
// save: the poll moved the head past an own frame still in flight, and an own
// frame lost while the stream reconnected left the next one looking like a gap.
function hear(news, missed = false) {
  if (movedWriting) { movedHeld.push([news, missed]); return; }
  if (!missed && movedOurs.has(news.commit)) return;
  // `ids` and `judge` are the page's, and a throw out of either would escape
  // into the stream's handler and take this news with it, in silence. A page
  // that cannot say what it shows is a page that shows the banner.
  let said = 'loud';
  try { said = planNews(news, LIVE); } catch {}
  // Two answers are named and everything else is the banner: a judge that fell off
  // its end (`undefined`) or answered 'Quiet' is a page that has not said it can
  // take this, and silence there is a page gone stale without a word.
  if (said === 'quiet') quietly(news);
  else if (said !== 'none') showMoved(news);
}

// One refresh at a time. A page's refresh fetches and swaps, and three frames in
// a second would otherwise be three overlapping swaps finishing in whatever order
// the network does — so what arrives meanwhile is folded into one more call.
// Except news `about` something that is not a record: a drawing's id is what its
// page redraws by, and a fold has no record to keep it on, so each waits as
// itself.
let liveRefreshing = false;
const liveWaiting = [];
async function quietly(news) {
  if (liveRefreshing) {
    const plan = liveWaiting.findIndex(waiting => !waiting.about);
    if (news.about || plan < 0) liveWaiting.push(news);
    else liveWaiting[plan] = newsTogether(liveWaiting[plan], news);
    return;
  }
  liveRefreshing = true;
  let redrawn = false;
  try {
    // Anything but `true` is a page that could not redraw, and the banner says
    // what it did not: a refresh that forgot to answer is a page gone stale in
    // silence, which is the one outcome worse than the banner.
    redrawn = Boolean(LIVE && LIVE.refresh) && (await LIVE.refresh(news)) === true;
  } catch {}
  liveRefreshing = false;
  if (!redrawn) showMoved(news);
  if (liveWaiting.length) quietly(liveWaiting.shift());
}

// A page's own refresh, run again now that whatever held it has let go: the cell
// closed, the Save landed, the pointer left. The page answered `true` when it kept
// that news, so it has nobody left to ask, and a failure here is the banner the
// shell would have put up. Through `quietly`, so it waits behind a refresh already
// running instead of overlapping it; the three pages that hold news each wrote
// this step out for themselves, outside that one-at-a-time lock.
function liveAgain() {
  quietly({commit: heardHead || '', changed: [], moved: {}, came: [], went: []});
}

// Two pieces of plan news as one: the union of what each moved, the later
// commit. Either one without `moved` makes the whole of it "everything". Never
// given news `about` something else (see `quietly`), whose keys it would drop.
function newsTogether(one, two) {
  const union = key => [...new Set([...(one[key] || []), ...(two[key] || [])])].sort();
  const together = {commit: two.commit, changed: union('changed'), came: union('came'),
                    went: union('went')};
  if (one.unknown || two.unknown || !one.moved || !two.moved) {
    together.unknown = true;
    return together;
  }
  const keys = {};
  for (const news of [one, two]) {
    for (const [id, named] of Object.entries(news.moved)) {
      keys[id] = [...new Set([...(keys[id] || []), ...named])].sort();
    }
  }
  together.moved = keys;
  return together;
}

function showMoved(news) {
  const {commit} = news;
  movedShowing = commit;
  // Shown before anything the page supplies is asked: this is also where a
  // refresh that failed, or a page whose `ids` threw, ends up, and a banner that
  // threw on the way up is the silence it exists to prevent.
  moved.hidden = false;
  let seen = false;
  try { seen = (news.changed || []).some(id => liveIds(LIVE).includes(id)); } catch {}
  // The sha comes off a stream, so it is escaped like anything else that
  // arrives from outside this script — a value nothing on this page validates.
  moved.innerHTML = (seen ? 'This was just changed by somebody else. ' : 'The plan changed. ')
    + `<a href="" id="movedgo">reload</a> `
    + `<span class="sha">${esc(String(commit).slice(0, 7))}</span>`;
  // **And it lands you back in the view you were in.** `href=""` is the current
  // address without its fragment, which keeps `?edit` and `?both` for somebody
  // who arrived by link — and a session opened by pressing Write is in no
  // address at all, so reloading from here dropped a person out of the editor
  // and into the reading view with their draft folded away. Reported by jcanton
  // beside the banner itself.
  //
  // `keepView` is the record page's: the mode goes into `sessionStorage` and
  // `RESUMING` puts it back. Save made the same call before its own reload
  // until it stopped reloading at all. Guarded on the function rather than on a
  // page name, because the shell is on every page and only one of them has a
  // view to keep — the same shape `aceSurface` uses for the preferences block it
  // cannot assume.
  document.getElementById('movedgo').onclick = () => {
    if (typeof keepView === 'function') keepView();
  };
}

// **Closed while the page is in the back/forward cache, and opened again when it
// comes out.** Chrome keeps a page it has navigated away from alive for the Back
// button, and this stream lives on with it. Six of them is Chrome's whole
// allowance of connections to one HTTP/1.1 host, so the seventh page a tab
// opened on `openproj serve` or `demo` asked for a socket that never came, and
// sat on a blank screen for as long as anybody waited — measured, 2026-10-08,
// and gone the moment the cache was switched off. Cloud Run speaks HTTP/2 to the
// browser and multiplexes every stream over one connection, which is why the
// deployed service never showed it.
//
// What a stream misses while closed is not replayed — no stream here ever is,
// see `PILE_POLL_MS` — so the health read on the way back (`readPile`, on
// `pageshow`) asks the server what moved since the last head this page heard.
let source = null;
function listen() {
  source = new EventSource('/api/events');
  source.onmessage = onPlanNews;
  source.onerror = () => { if (document.hidden) unlisten(); };
}
addEventListener('pagehide', () => { if (source) source.close(); source = null; });
addEventListener('pageshow', event => { if (event.persisted && !source) listen(); });

// Cloud Run bills the instance while any request is open, and this stream is
// one, so a tab left in the background can keep the service billed all night
// (936k vCPU-seconds in October 2026, against 180k free). A hidden tab does not
// reconnect when Cloud Run closes the stream at five minutes, and listens again
// once it is looked at.
function unlisten() {
  source.close();
  source = null;
}
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && !source) listen();
});

// The last commit this page has heard the news of: the one it was drawn from,
// then each frame (its own too) and each catch-up. A frame on top of it is the
// next commit; one that is not follows commits nobody announced.
//
// Never a comment's commit. A comments frame is sent the moment the comment is
// written, and the untyped frame for that commit (an accepted suggestion, a room
// commit carrying threads) or for an earlier one comes after it, once the
// server's diff is done. A comment's head would have made the first look already
// heard and the second look like a gap, and both lost a change to a record.
const drawnFrom = moved.dataset.drawn || null;
let heardHead = drawnFrom;
// A page that does not know what it was drawn from starts from its first health
// read. That head is a guess: a commit that landed after the render is already
// in it, and its frame is still to come, so no frame is dropped or judged a gap
// against a guessed head.
let headGuessed = false;
// The commits whose news this page has heard whole: the one it was drawn from,
// and each a catch-up reached. A frame is dropped as already heard for one of
// these and for nothing else. Only the latest few are kept: a frame arrives a
// second or so after its commit, so an older entry is one nothing will ask about.
const heardWhole = new Set(drawnFrom ? [drawnFrom] : []);
function heardAll(commit) {
  heardWhole.add(commit);
  for (const old of heardWhole) {
    if (heardWhole.size <= 50) break;
    heardWhole.delete(old);
  }
}
// Each comment commit heard, by its parent. A comment-only commit has no untyped
// frame, so the next frame is made on top of a commit the head never moved to;
// it is not a gap if its parent leads back to the head through comments alone.
// Only a comment-only commit's frame carries a parent (`broadcast_comments`): a
// commit that also changed a record has its own untyped frame, and if that frame
// is lost the next one must still be a gap.
// Without this, commenting and then saving put the banner up over your own
// save: the save's frame looked like a gap, and the catch-up it asked for, which
// is never dropped as ours, held your own change. Comments still stay out of
// `heardWhole`, so the untyped frame for a comment's own commit is still heard.
const commentParents = new Map();
function onTopOf(parent, last) {
  let at = parent;
  for (let steps = 0; at !== last && commentParents.has(at) && steps < 50; steps++) {
    at = commentParents.get(at);
  }
  return at === last;
}

// What the server says moved since `since`, heard in place of whatever noticed
// the gap. `head` names the news if the server could not.
async function catchUp(since, head) {
  heardAll(head);
  let news = {unknown: true};
  try {
    const response = await fetch('/api/news?since=' + encodeURIComponent(since));
    if (response.ok) news = await response.json();
  } catch {}
  if (!news || typeof news !== 'object') news = {unknown: true};
  if (!news.commit) news = {...news, commit: head};
  heardAll(news.commit);
  // The answer can reach past the head that asked, and is heard up to where it
  // reaches — unless a frame has moved the head on meanwhile.
  if (heardHead === head) heardHead = news.commit;
  hear(news, true);
  // What the span did that is not a record, as the frames it stands in for would
  // have said it: one drawing at a time, since a page redraws a drawing by its id,
  // and the icons once, since only the People page draws them and it redraws all.
  // Without these a drawing saved while the tab was away was heard as part of the
  // span and then never re-stamped, and nothing said so.
  const about = {commit: news.commit, changed: [], came: [], went: []};
  for (const drawing of Array.isArray(news.drawings) ? news.drawings : []) {
    hear({...about, about: 'drawing', drawing: String(drawing)}, true);
  }
  if (Array.isArray(news.icons) && news.icons.length) hear({...about, about: 'icon'}, true);
}

// The health poll's head. Different from the last one heard means news this page
// never had: the stream was closed while the tab was hidden, Cloud Run recycled
// it, or the pusher absorbed the remote's commits without a frame. Not while a
// write is in flight, nor about a head this tab made: that frame is on its way,
// and it carries its parent, so if anything came before it the gap is noticed
// there.
function heardOf(head) {
  if (!heardHead) {
    heardHead = head;
    headGuessed = true;
    return;
  }
  if (head === heardHead || movedWriting || movedOurs.has(head)) return;
  // A head that only comments lead to from the last one heard: nothing in the plan
  // moved, and the comments were heard as they landed. Adopted rather than asked
  // about, because a comment-only commit has no untyped frame to move the head, so
  // every poll after a comment, in every open tab, asked `/api/news` — and the
  // server builds a whole index at `since` to answer it, about half a second each.
  if (!headGuessed && onTopOf(head, heardHead)) {
    heardHead = head;
    return;
  }
  const since = heardHead;
  heardHead = head;
  headGuessed = false;
  catchUp(since, head);
}

function heardFrame(frame) {
  if (heardWhole.has(frame.commit)) return;
  const last = headGuessed ? null : heardHead;
  // Moved before it is judged, and for this tab's own commits too: the next
  // frame's parent is this one, and a head left behind on an own save would make
  // every later frame look like a gap.
  heardHead = frame.commit;
  headGuessed = false;
  if (last && typeof frame.parent === 'string' && !onTopOf(frame.parent, last)) {
    catchUp(last, frame.commit);
    return;
  }
  hear(frame);
}

function onPlanNews(event) {
  const message = JSON.parse(event.data);
  // The pusher's landed frame — {t: 'landed', landed, remapped, parked},
  // defined at web.py's `broadcast` — re-broadcast as a DOM event because its
  // consumers (the table's row marks, the editor's save state) live in other
  // scripts and this EventSource is the page's only one. Immediately, not held
  // behind an in-flight write like a plan change: a frame cannot name a sha
  // whose request has not answered yet, so there is nothing to race.
  if (message.t === 'landed') {
    dispatchEvent(new CustomEvent('openproj:landed', {detail: message}));
  }
  // A review comment landed — {t: 'comments', record, commit}. The record page's
  // panel refreshes itself through the event. It is also news about that record,
  // for a page that draws review counts. Its commit is not heard as a head (see
  // `heardHead`); it is remembered by its parent, so the next frame, made on top
  // of it, is not a gap (see `commentParents`). A comments frame that never
  // arrives leaves that frame a gap, which asks the server and errs noisy.
  if (message.t === 'comments') {
    dispatchEvent(new CustomEvent('openproj:comments', {detail: message}));
    if (typeof message.parent === 'string') {
      commentParents.set(message.commit, message.parent);
      if (commentParents.size > 50) commentParents.delete(commentParents.keys().next().value);
    }
    hear({commit: message.commit, changed: [], moved: {[message.record]: ['comments']},
          came: [], went: []});
  }
  // Only the stream's untyped frame is a plan change; a typed frame (`t`
  // present, see web.py's `broadcast`) is other news riding the same stream.
  // Assuming every frame was a change would pop "The plan changed." over pages
  // the pusher had just confirmed, not moved.
  if (message.t === undefined) heardFrame(message);
}
listen();
</script>
<script>
// The pile banner (design/deferred-push.md, "Saying it on the page"): loud when
// the saves already made here are not landing on GitHub, quiet otherwise. It
// reads the numbers /api/health reports — the reading the store's write gate
// also refuses on, so this banner and the 503 cannot disagree about the pile.
const pile = document.getElementById('pile');

// When "not on GitHub yet" stops being ordinary. A push lands in about two
// seconds, so a save still here after a minute means the pusher is failing or
// GitHub is away — said now, well before store.py's ten-minute refusal,
// because a warning that arrives with the refusal has warned nobody. Not
// lower: every save is briefly unpushed by design, and a banner that spoke on
// that window would speak on every save and be wallpaper by the day it
// matters — the same alarm-fatigue argument that keeps /api/health green
// below the ceiling.
const PILE_LOUD_AGE_S = 60;
// The poll is the backbone, not a comfort: Cloud Run recycles the event
// stream every 300s with no replay, so a landed frame proves a landing and
// its absence proves nothing — only asking again can notice a pusher that has
// gone quiet. Slow, because a page that is just sitting open owes the server
// almost nothing; the landed listener below re-asks the moment there is news.
const PILE_POLL_MS = 60000;

// The plan's own commit, in the footer, off the poll that is already happening.
// A second request for seven characters would be a second request.
//
// `plan` links to the repository and the sha to the commit when the server
// pushes to GitHub (`data-plan`). The sha is linked only once nothing is waiting
// to be pushed: until then the head is on this server's disk and not on GitHub,
// and the link would open a 404.
function showHead(health) {
  const at = document.getElementById('planhead');
  if (!at || !health.head) return;
  const head = String(health.head);
  const repository = at.dataset.plan || '';
  const pushed = !health.unpushed;
  const said = [head, repository, pushed].join(' ');
  // Redrawn and refolded only when something changes: this runs on every poll,
  // and a refold that moves nothing still re-measures the room.
  if (at.dataset.said === said) return;
  at.dataset.said = said;
  const link = (text, href) => {
    const a = document.createElement('a');
    a.href = href;
    a.textContent = text;
    return a;
  };
  const sha = head.slice(0, 7);
  at.replaceChildren(
    repository ? link('plan', repository) : 'plan',
    ' ',
    repository && pushed ? link(sha, repository + '/commit/' + encodeURIComponent(head)) : sha,
  );
  refoldBuild();
}

function showPile(health) {
  const stranded = health.unpushed || 0;
  const age = health.oldest_unpushed_age || 0;
  const parked = health.parked || 0;
  if (!parked && !(stranded && age >= PILE_LOUD_AGE_S)) {
    pile.hidden = true;
    return;
  }
  const minutes = Math.max(1, Math.floor(age / 60));
  const said = [];
  // "Saves", not commits: named by what a person did, and it is their save
  // the mark on the table row is quietly saying the same thing about.
  if (stranded) said.push(
    `${stranded} save${stranded === 1 ? ' is' : 's are'} on this server and `
    + `not on GitHub yet — the oldest has waited ${minutes} `
    + `minute${minutes === 1 ? '' : 's'}.`);
  // `parked` counts the local refs/openproj/stranded-* refs, and store.py's
  // `_settle` deletes each one THE MOMENT its branch push is confirmed on the
  // remote — so a nonzero count is precisely the saves GitHub does not hold
  // in any form yet, the ones a recycled container takes with it. The branch
  // and its pull request describe the state AFTER that push lands, which is
  // when this count is zero and the sentence is gone: this line once promised
  // them here, calling the work safe at the one moment it was not.
  if (parked) said.push(
    `${parked} save${parked === 1 ? '' : 's'} could not land on GitHub's main `
    + `and ${parked === 1 ? 'is' : 'are'} still only on this server — headed `
    + 'for openproj/stranded-* branches, but not on GitHub in any form until '
    + 'that push is confirmed.');
  const sentence = said.join(' ');
  // Numbers and fixed words only, but through textContent all the same: one
  // escaping boundary, no exceptions to reason about. Re-set only on change —
  // a polite live region speaks when its contents move, and the same report
  // re-said every poll is the wallpaper this banner exists to not be.
  if (pile.textContent !== sentence) pile.textContent = sentence;
  pile.hidden = false;
}

async function readPile() {
  // The body is read whatever the status: past the ceiling the route answers
  // 503 and still carries the numbers, and that answer is exactly the one
  // this banner exists for. A network failure or a non-JSON body from
  // something in front of the service is caught and the banner keeps its last
  // word — the next poll asks again.
  try {
    const health = await (await fetch('/api/health')).json();
    showPile(health);
    showHead(health);
    dispatchEvent(new CustomEvent('openproj:health', {detail: health}));
    if (health.head) heardOf(health.head);
  } catch {}
}

readPile();
// The same poll is how a page learns of commits no frame announced (`heardOf`),
// so a page that shows something it can redraw quietly may ask for it sooner
// (`pollMs`, through `live`). Never slower than the pile needs.
function livePollMs() {
  const asked = LIVE && Number(LIVE.pollMs) > 0 ? Number(LIVE.pollMs) : PILE_POLL_MS;
  return Math.min(PILE_POLL_MS, asked);
}
let pilePoll = null;
function pollEvery() {
  if (pilePoll !== null) clearInterval(pilePoll);
  // Not while hidden: a poll can be the request that cold-starts the instance,
  // and a cold start clones the plan
  pilePoll = setInterval(() => { if (!document.hidden) readPile(); }, livePollMs());
}
pollEvery();
document.addEventListener('visibilitychange', () => { if (!document.hidden) readPile(); });
// A landing is the moment the news changes, so re-ask at once rather than in
// up to a minute — but only while the banner is up: on the quiet day this
// frame follows every save, and a health read per save per open tab is a poll
// pretending to be an event.
addEventListener('openproj:landed', () => { if (!pile.hidden) readPile(); });
// Back from the back/forward cache, the numbers are as old as the visit away
// was long — and the interval was frozen with the page, so ask now.
addEventListener('pageshow', event => { if (event.persisted) readPile(); });
</script>
<script id="outbox-send">
// Sending what `OUTBOX` kept, and saying so in the corner.
//
// On every live page, a reader's included. A session that lapsed during a long
// drop is rendered as a reader's page, and that page is exactly where the kept
// edits have to say "sign in to send them": a sender only on pages that can
// write would go quiet in the one case it exists for. It draws no control a
// reader could use to write; it sends what this browser already holds.
//
// Asked again on a timer as well as on `online`, because `online` is the
// browser's guess from the network interface and says nothing about a captive
// portal or a train between two masts. The event is the quick path and the
// timer is the floor under it.
const OUTBOX_RETRY_MS = 15000;
const OUTBOX_PILL = document.getElementById('outbox');
const OUTBOX_GO = document.getElementById('outboxgo');
const OUTBOX_LIST = document.getElementById('outboxlist');
let outboxSending = null;
// A 401 on a resend: the session lapsed while the network was away. The queue
// stays exactly as it is and the corner asks for a sign-in, because a refusal
// for being signed out is not a refusal of the edit.
let outboxSignedOut = false;

function sendKept() {
  if (!outboxSending) outboxSending = (async () => {
    try {
      // One sender across every tab of this browser. Without the lock two tabs
      // hearing the same `online` send the same entry twice, which merges with
      // itself and is harmless, but is two commits' worth of noise in the log
      // where one was meant.
      if (navigator.locks && navigator.locks.request) {
        await navigator.locks.request(OUTBOX_KEY, sendEach);
      } else {
        await sendEach();
      }
    } catch (error) {
      // `sendOne` catches its own; this is the lock refusing, and the timer
      // asks again.
    } finally {
      outboxSending = null;
      drawOutbox();
    }
  })();
  return outboxSending;
}

async function sendEach() {
  // Commits this round made, so that `#base` follows a chain of them.
  const made = new Set();
  let sent = 0;
  for (const id of Object.keys(OUTBOX.all())) {
    // Read again per entry: another tab may have sent or discarded it, or kept
    // a newer edit to it, while the one before was in the air.
    const entry = OUTBOX.all()[id];
    if (!entry || entry.state !== 'waiting') continue;
    const went = await sendOne(id, entry, made);
    if (went === 'stop') break;
    if (went === 'sent') sent++;
  }
  if (sent) announce(`${sent} kept edit${sent === 1 ? '' : 's'} sent`);
}

// 'sent', 'next' (refused, try the others) or 'stop' (the network or the
// server is still away, or the session is gone, and the rest would only fail
// the same way).
// What one answer does to the store and the page, for either door. Returns the
// same three words as the doors, and the commit a landed write made.
async function heardBack(id, entry, response, made) {
  const answer = await answerOf(response);
  if (response.status === 401) {
    outboxSignedOut = true;
    return {went: 'stop', committed: null};
  }
  outboxSignedOut = false;
  // The server's trouble and not the edit's: a 503 is a plan whose pushes are
  // stuck, and the same edit will be taken once they are not.
  if (response.status >= 500) return {went: 'stop', committed: null};
  const all = OUTBOX.all();
  const now = all[id];
  const same = now && now.turn === entry.turn;
  if (!response.ok) {
    // Kept, and not asked again: the same edit against the same base gets the
    // same answer. It waits for a person, in the list under the pill.
    if (same) {
      now.state = response.status === 409 ? 'clashed' : 'refused';
      now.reason = refusal(answer, response.status);
      OUTBOX.store(all);
      dispatchEvent(new Event('openproj:outbox'));
    }
    return {went: 'next', committed: null};
  }
  const committed = answer.commit || null;
  if (same) {
    delete all[id];
    OUTBOX.store(all);
    // Before `openproj:sent`, so a page redrawing on that hears the entry gone.
    dispatchEvent(new Event('openproj:outbox'));
  }
  // A page that reads one base for the whole plan moves forward with what was
  // just committed from it, or its next save collides with this one. Only when
  // it is still on the base the edit was kept against, or on a commit this
  // round made: a page rendered since then never showed the edit, and moving
  // it past one would let its next save overwrite the edit without a merge.
  const base = document.getElementById('base');
  if (base && committed && (base.value === entry.base || made.has(base.value))) {
    base.value = committed;
  }
  if (committed) made.add(committed);
  dispatchEvent(new CustomEvent('openproj:sent', {detail: {id, answer, entry}}));
  return {went: 'sent', committed};
}

// One door per route, each announcing its own write: the shell's census pairs
// every `fetch` with the `openproj:writing` in front of it.
async function sendOne(id, entry, made) {
  if (id.startsWith(OUTBOX_CYCLE)) return sendCycle(id, entry, made);
  dispatchEvent(new Event('openproj:writing'));
  let committed = null;
  try {
    const response = await fetch(`/api/record/${encodeURIComponent(id)}`, {
      method: 'PATCH', headers: {'content-type': 'application/json'},
      body: JSON.stringify({base_commit: entry.base, fields: entry.fields, body: entry.body}),
    });
    const heard = await heardBack(id, entry, response, made);
    committed = heard.committed;
    return heard.went;
  } catch (error) {
    return 'stop';
  } finally {
    dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
  }
}

async function sendCycle(id, entry, made) {
  dispatchEvent(new Event('openproj:writing'));
  let committed = null;
  try {
    const number = id.slice(OUTBOX_CYCLE.length);
    const response = await fetch(`/api/cycle/${encodeURIComponent(number)}`, {
      method: 'PUT', headers: {'content-type': 'application/json'},
      body: JSON.stringify({base_commit: entry.base, fields: entry.fields, body: entry.body}),
    });
    const heard = await heardBack(id, entry, response, made);
    committed = heard.committed;
    return heard.went;
  } catch (error) {
    return 'stop';
  } finally {
    dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
  }
}

function outboxSentence(entries, waiting, stuck, handed = 0) {
  const plural = n => (n === 1 ? '' : 's');
  if (stuck) return `${stuck} of ${entries} kept edit${plural(entries)} not sent`;
  if (handed && !waiting) {
    return `${handed} kept edit${plural(handed)} handed to this laptop\u2019s openproj`;
  }
  if (outboxSignedOut) return `Signed out — sign in to send ${waiting} kept edit${plural(waiting)}`;
  if (!entries) return 'Offline — saves are kept in this browser';
  return `${navigator.onLine === false ? 'Offline' : 'Not sent yet'} — `
    + `${waiting} edit${plural(waiting)} waiting in this browser`;
}

function entrySentence(entry) {
  if (entry.state === 'handed') {
    return 'handed to this laptop\u2019s openproj; send it from here only if it did '
      + 'not arrive there.';
  }
  if (entry.state === 'clashed') {
    return `not sent: somebody changed the same places first. Open the record to `
      + 'choose a side for each.';
  }
  if (entry.state === 'refused') return `not sent: ${entry.reason}`;
  return `waiting, kept ${new Date(entry.since).toLocaleString()}`;
}

function drawOutbox() {
  const all = Object.entries(OUTBOX.all());
  const waiting = all.filter(([, entry]) => entry.state === 'waiting').length;
  const handed = all.filter(([, entry]) => entry.state === 'handed').length;
  const stuck = all.length - waiting - handed;
  if (!all.length && navigator.onLine !== false) {
    OUTBOX_PILL.hidden = true;
    OUTBOX_LIST.hidden = true;
    OUTBOX_GO.setAttribute('aria-expanded', 'false');
    return;
  }
  OUTBOX_PILL.hidden = false;
  OUTBOX_PILL.dataset.state = stuck ? 'stuck' : 'waiting';
  OUTBOX_GO.textContent = outboxSentence(all.length, waiting, stuck, handed);
  OUTBOX_GO.disabled = !all.length;
  // Built as elements: a record's name is plan text, and plan text reaches the
  // page through `textContent` or `esc` and no other way.
  OUTBOX_LIST.replaceChildren();
  if (outboxSignedOut) {
    const line = document.createElement('p');
    const link = document.createElement('a');
    link.href = '/login?' + new URLSearchParams({next: location.pathname + location.search});
    link.textContent = 'Sign in';
    line.append(link, ' and the kept edits are sent at once.');
    OUTBOX_LIST.append(line);
  }
  for (const [id, entry] of all) {
    const line = document.createElement('p');
    const link = document.createElement('a');
    link.href = id.startsWith(OUTBOX_CYCLE)
      ? {{ (links.cycle or '')|tojson }} + encodeURIComponent(id.slice(OUTBOX_CYCLE.length))
      : {{ links.record|tojson }} + encodeURIComponent(id);
    link.textContent = entry.name || id;
    // Two presses, and no `confirm()`: discarding is the one thing here that
    // loses writing for good, and a modal dialog stops the page's scripts.
    const drop = document.createElement('button');
    drop.type = 'button';
    drop.textContent = 'Discard';
    drop.onclick = () => {
      if (drop.dataset.armed !== 'yes') {
        drop.dataset.armed = 'yes';
        drop.textContent = 'Press again to discard';
        return;
      }
      OUTBOX.forget(id);
      announce(`${entry.name || id}: kept edit discarded`);
    };
    drop.onblur = () => {
      drop.dataset.armed = '';
      drop.textContent = 'Discard';
    };
    line.append(link, ' ', entrySentence(entry), ' ', drop);
    // An edit handed to the laptop is sent from there. This is for the one
    // that never arrived: the laptop's page was closed before Apply.
    if (entry.state === 'handed') {
      const resend = document.createElement('button');
      resend.type = 'button';
      resend.textContent = 'Send from here';
      resend.onclick = () => {
        const held = OUTBOX.all();
        if (held[id]) held[id].state = 'waiting';
        OUTBOX.store(held);
        dispatchEvent(new Event('openproj:outbox'));
        sendKept();
      };
      line.append(' ', resend);
    }
    OUTBOX_LIST.append(line);
  }
}

OUTBOX_GO.addEventListener('click', () => {
  const open = OUTBOX_LIST.hidden;
  OUTBOX_LIST.hidden = !open;
  OUTBOX_GO.setAttribute('aria-expanded', String(open));
});
OUTBOX_LIST.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  OUTBOX_LIST.hidden = true;
  OUTBOX_GO.setAttribute('aria-expanded', 'false');
  OUTBOX_GO.focus();
});
const outboxWaits = () => Object.values(OUTBOX.all()).some(entry => entry.state === 'waiting');
addEventListener('openproj:outbox', drawOutbox);
addEventListener('offline', drawOutbox);
addEventListener('online', () => { drawOutbox(); sendKept(); });
// Another tab kept, sent or discarded something.
addEventListener('storage', event => { if (event.key === OUTBOX_KEY) drawOutbox(); });
setInterval(() => { if (!document.hidden && outboxWaits()) sendKept(); }, OUTBOX_RETRY_MS);
drawOutbox();
if (outboxWaits()) sendKept();

// --- the team's openproj and a laptop's --------------------------------------
//
// A page here cannot ask whether this laptop runs an openproj: it may reach its
// own server and nothing else (`connect-src 'self'`), and it should not probe
// anybody's machine anyway. It may LINK to one. So the laptop says so once, by
// opening this page with `?local=<port>` (`openproj offline setup --hosted`),
// and this browser remembers the port; from then on the corner offers "Work
// offline", which opens the same page on the laptop.
//
// Edits this tab kept for want of a network go with it, in the part of the
// address after `#`, which a browser never sends to any server. The laptop's
// page asks before it applies them (`offerImport`): a link anybody can write is
// a link that must not write anything by being followed.
const LOCAL_PORT = 'openproj:local-port';
const SWITCH = document.createElement('a');
SWITCH.id = 'switch';
const LAPTOP = document.getElementById('laptop');
const KEPT_HASH = '#kept=';
// The newest health reading, held from load: the first can arrive before
// `/api/me` has said this is a laptop, and the mark drawn then would say
// "all sent" over a backlog for the minute until the next one.
let lastHealth = null;
addEventListener('openproj:health', event => { lastHealth = event.detail; });

(() => {
  const asked = new URLSearchParams(location.search).get('local');
  if (asked === null) return;
  const port = Number(asked);
  if (Number.isInteger(port) && port > 0 && port < 65536) {
    remembered.set(LOCAL_PORT, String(port));
  }
  const clean = new URL(location.href);
  clean.searchParams.delete('local');
  history.replaceState(history.state, '', clean);
})();

// This page's address on the other server: the same path and query, without
// the `local` that taught this browser the port.
function hereElsewhere(origin) {
  const query = new URLSearchParams(location.search);
  query.delete('local');
  const said = query.toString();
  return `${origin}${location.pathname}${said ? `?${said}` : ''}`;
}

function packKept(entries) {
  const bytes = new TextEncoder().encode(JSON.stringify(entries));
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  let packed = btoa(binary).replaceAll('+', '-').replaceAll('/', '_');
  while (packed.endsWith('=')) packed = packed.slice(0, -1);
  return packed;
}

// Read the edits a link carries, keeping only what has the shape of one: a
// record id or a cycle, a commit, fields and a body. Anything else is dropped
// rather than shown, since the link may have been written by anybody.
function unpackKept(packed) {
  try {
    const binary = atob(packed.replaceAll('-', '+').replaceAll('_', '/'));
    const bytes = Uint8Array.from(binary, character => character.charCodeAt(0));
    const read = JSON.parse(new TextDecoder().decode(bytes));
    if (!read || typeof read !== 'object' || Array.isArray(read)) return {};
    const kept = {};
    for (const [id, entry] of Object.entries(read)) {
      if (!entry || typeof entry !== 'object') continue;
      if (!/^[a-z]+-[0-9a-f]{6}$|^cycle:[0-9]+$/.test(id)) continue;
      if (!/^[0-9a-f]{40}$/.test(String(entry.base))) continue;
      const fields = entry.fields;
      if (!fields || typeof fields !== 'object' || Array.isArray(fields)) continue;
      if (entry.body !== null && typeof entry.body !== 'string') continue;
      kept[id] = {base: entry.base, fields: entry.fields, body: entry.body,
                  name: typeof entry.name === 'string' ? entry.name : id};
    }
    return kept;
  } catch (error) {
    return {};
  }
}

function handOff(port) {
  const all = OUTBOX.all();
  const waiting = Object.fromEntries(
    Object.entries(all).filter(([, entry]) => entry.state === 'waiting'));
  let target = hereElsewhere(`http://127.0.0.1:${port}`);
  if (Object.keys(waiting).length) {
    target += KEPT_HASH + packKept(waiting);
    // Handed rather than forgotten: this tab cannot see whether the laptop took
    // them, so they stay here, out of the sender's way, until somebody says.
    for (const id of Object.keys(waiting)) all[id].state = 'handed';
    OUTBOX.store(all);
    dispatchEvent(new Event('openproj:outbox'));
  }
  location.href = target;
}

function offerImport() {
  if (!location.hash.startsWith(KEPT_HASH)) return;
  const kept = unpackKept(location.hash.slice(KEPT_HASH.length));
  const clean = new URL(location.href);
  clean.hash = '';
  history.replaceState(history.state, '', clean);
  const ids = Object.keys(kept);
  if (!ids.length) return;
  const ask = document.createElement('p');
  ask.textContent = `Apply ${ids.length} edit${ids.length === 1 ? '' : 's'} the team's `
    + "openproj kept while the network was away? They are sent from this laptop.";
  const list = document.createElement('ul');
  for (const id of ids) {
    const line = document.createElement('li');
    const fields = Object.keys(kept[id].fields);
    if (kept[id].body !== null) fields.push('shaping document');
    line.textContent = `${kept[id].name}: ${fields.join(', ')}`;
    list.append(line);
  }
  const apply = document.createElement('button');
  apply.type = 'button';
  apply.textContent = 'Apply them';
  const not = document.createElement('button');
  not.type = 'button';
  not.textContent = 'Not now';
  const close = () => {
    OUTBOX_LIST.hidden = true;
    OUTBOX_GO.setAttribute('aria-expanded', 'false');
    drawOutbox();
  };
  apply.onclick = () => {
    for (const id of ids) {
      OUTBOX.keep(id, kept[id].name, kept[id].base, kept[id].fields, kept[id].body);
    }
    announce(`${ids.length} edit${ids.length === 1 ? '' : 's'} from the team's openproj kept here`);
    close();
    sendKept();
  };
  not.onclick = close;
  OUTBOX_PILL.hidden = false;
  OUTBOX_GO.textContent = 'Edits from the team’s openproj';
  OUTBOX_LIST.replaceChildren(ask, list, apply, ' ', not);
  OUTBOX_LIST.hidden = false;
  OUTBOX_GO.setAttribute('aria-expanded', 'true');
  apply.focus();
}

// Whether release `mine` is older than release `theirs`, number by number. Only
// then is "upgrade" the advice: a laptop upgraded before the team's server is
// not behind anything.
function behind(mine, theirs) {
  const parts = text => String(text).split('.').map(part => parseInt(part, 10) || 0);
  const [a, b] = [parts(mine), parts(theirs)];
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) < (b[i] || 0);
  }
  return false;
}

// The laptop's own mark: always on screen, so writing here is never mistaken
// for writing to the team's openproj. The numbers are the health poll's.
function onTheLaptop(me) {
  LAPTOP.hidden = false;
  // Parked commits a person still has to settle, from `/api/parked`: health's
  // `parked` counts only those whose branch has not reached the remote yet,
  // and falls to nothing the moment it has, while the commit still needs one.
  let waiting = [];
  const ask = async () => {
    try {
      const response = await fetch('/api/parked');
      const all = response.ok ? await response.json() : [];
      waiting = Array.isArray(all) ? all : [];
    } catch (error) { /* offline from itself never happens; keep the last list */ }
  };
  const draw = health => {
    const unsent = (health && health.unpushed) || 0;
    const parked = Math.max((health && health.parked) || 0, waiting.length);
    const words = ['On this laptop'];
    if (parked) words.push(`${parked} to resolve`);
    words.push(unsent ? `${unsent} not sent` : 'all sent');
    const mine = health && health.version;
    if (mine && me.team_version && behind(mine, me.team_version)) {
      words.push(`this laptop runs ${mine}, the team runs ${me.team_version} — `
                 + 'uv tool upgrade openproj');
    }
    LAPTOP.textContent = words.join(' · ');
    const first = waiting.find(one => (one.records || []).length);
    if (first) {
      const open = document.createElement('a');
      open.href = {{ links.record|tojson }} + encodeURIComponent(first.records[0]);
      open.textContent = 'resolve';
      LAPTOP.append(' · ', open);
    }
    if (me.hosted && !unsent && !parked) {
      const back = document.createElement('a');
      back.href = hereElsewhere(me.hosted);
      back.textContent = 'switch to the team’s openproj';
      LAPTOP.append(' · ', back);
    }
  };
  draw(lastHealth);
  ask().then(() => draw(lastHealth));
  addEventListener('openproj:health', async event => {
    await ask();
    draw(event.detail);
  });
}

addEventListener('openproj:me', event => {
  const me = event.detail || {};
  if (me.auth === 'local') {
    onTheLaptop(me);
    offerImport();
    return;
  }
  const port = remembered.get(LOCAL_PORT);
  if (!port) return;
  LAPTOP.parentNode.insertBefore(SWITCH, LAPTOP);
  SWITCH.textContent = 'Work offline';
  SWITCH.title = 'Open this page in the openproj on this laptop';
  SWITCH.href = hereElsewhere(`http://127.0.0.1:${port}`);
  SWITCH.onclick = event => {
    event.preventDefault();
    handOff(port);
  };
});
</script>
{% endif %}
{% if mermaid %}
<script>
// **The diagrams, and 3.5 MB that only a page with one on it ever pays for.**
//
// Fetch-and-inject, and every word of `excalidraw()`'s reasoning in `controls.py`
// applies here unchanged: the policy's `script-src 'unsafe-inline'` allows a
// script whose BODY is written in and grants no `'self'` a `src` could be allowed
// by, while `connect-src 'self'` grants the fetch — so fetch-and-inject is the one
// door that opens. `response.ok` is checked, because `.text()` on a 404 resolves
// with the error page's body and this would otherwise inject it.
//
// It is not inlined for two reasons and the second is the one that decides it.
// Bytes: 3,572,661 of them, against a Help page that is 400 KB in total, and most
// readers of most pages never meet a diagram. And the bundle contains eighty
// `url(` tokens — SVG filter and marker references built out of template
// literals — so a page carrying it fails `test_no_page_asks_the_network_for_a_font`,
// which reads every `url(` on the page and demands `data:` or `#`. That rule is
// right and the bundle is harmless; the way to have both is for the bundle never
// to be on a page.
//
// This block is emitted only where `_page` found a `pre.mermaid` element, so
// nothing here runs on a page with no diagram, and the static export never has
// one — see `_fence` in `markdown.py`. Written as a selector and not as the tag
// it looks for: the literal in a comment is a literal in the served bytes, and it
// would make "does this page have a diagram on it" answer yes for every page
// carrying this loader — a marker that matches its own detector.
(() => {
  const BLOCKS = () => document.querySelectorAll('pre.mermaid');

  // The source, stashed before mermaid replaces it with an `<svg>`. A theme
  // change re-renders, and mermaid re-renders from the element's text — which by
  // then is the previous drawing's markup. Read once, kept, written back each
  // time.
  for (const block of BLOCKS()) block.dataset.src = block.textContent;

  function why(block, said) {
    // Beside the block rather than inside it: the source stays legible, which is
    // exactly what the static export shows, and the line says which of the two
    // this is.
    //
    // Built here rather than through the shell's `element` helper, which reads
    // like the obvious reuse and is not available: that one is a `const` inside
    // another block, so it is not on the global scope these separate `<script>`
    // elements actually share. Written the other way it threw a ReferenceError
    // inside the render loop — which took the diagrams AFTER the failed one down
    // with it, silently, because the loop is inside an async function nobody
    // awaits. Measured: one bad fence cost the other two.
    if (block.nextElementSibling && block.nextElementSibling.className === 'mermaidwhy') return;
    const note = document.createElement('p');
    note.className = 'mermaidwhy';
    note.textContent = said;
    block.after(note);
  }

  // Mermaid's `base` theme takes its colours from variables rather than from a
  // palette of its own, which is the only shape that can follow nine schemes and
  // two polarities. Read off the root element at render time, so a scheme change
  // is a re-read rather than a table written down here — the same arrangement
  // `paint()` on the graph has, and for the same reason: a colour resolved once
  // at build time is a colour that stops matching the page.
  function palette() {
    const style = getComputedStyle(document.documentElement);
    const token = name => style.getPropertyValue(name).trim();
    return {
      background: token('--surface'),
      primaryColor: token('--surface-2'),
      primaryTextColor: token('--fg'),
      primaryBorderColor: token('--line-strong'),
      secondaryColor: token('--surface-2'),
      tertiaryColor: token('--surface'),
      lineColor: token('--line-strong'),
      textColor: token('--fg'),
      // A subgraph's box. The app draws a container as a quiet ground with a
      // drawn edge — the graph page's compounds do the same — so the two views of
      // one plan do not disagree about what "inside" looks like.
      clusterBkg: token('--surface'),
      clusterBorder: token('--line'),
      titleColor: token('--muted'),
      edgeLabelBackground: token('--surface'),
      fontFamily: token('--font-sans'),
      fontSize: '13px',
    };
  }

  let LIBRARY = null;
  async function mermaidLibrary() {
    if (LIBRARY) return LIBRARY;
    const response = await fetch('/static/mermaid.min.js');
    if (!response.ok) throw new Error(`the bundle answered ${response.status}`);
    const source = await response.text();
    const tag = document.createElement('script');
    tag.textContent = source;
    // The same marker `excalidraw()` writes, so the editor's script probe reads a
    // second injected bundle as a known one rather than as a surprise.
    tag.dataset.injectedBundle = 'mermaid';
    document.head.appendChild(tag);
    LIBRARY = window.mermaid;
    if (!LIBRARY) throw new Error('the bundle ran and defined no mermaid');
    return LIBRARY;
  }

  async function draw() {
    const blocks = [...BLOCKS()];
    if (!blocks.length) return;
    let mermaid;
    try {
      mermaid = await mermaidLibrary();
    } catch (error) {
      // One line per block and then nothing further: a failed fetch is a failed
      // fetch on every diagram on the page, and the source is still readable
      // under each of them.
      for (const block of blocks) why(block, 'The diagram could not be drawn: ' + error.message);
      return;
    }
    // **`securityLevel: 'strict'` and `htmlLabels: false`, said rather than
    // inherited.** A shaping document is written by anybody who can push to the
    // plan, and mermaid at `loose` puts that text into the DOM as markup and
    // honours `click` directives. Strict is mermaid's own default today; a
    // default is a thing that changes in a minor release, and this one is load
    // bearing enough to be written down.
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: 'strict',
      theme: 'base',
      themeVariables: palette(),
      // **`htmlLabels: false` in both places, which is not belt and braces.** Set
      // on `flowchart` alone it drew five `<foreignObject>` elements anyway,
      // measured on this page — the top-level key is the one a flowchart's labels
      // actually read in mermaid 11, and the nested one is what the other diagram
      // types read. An HTML label is a `<foreignObject>`: it holds real markup
      // rather than SVG text, it is the surface `securityLevel` is doing the most
      // work on, and it is the part of an SVG that does not survive the drawing
      // being copied out of the page or printed onto a deck slide.
      htmlLabels: false,
      flowchart: { htmlLabels: false },
      // **A diagram that will not parse leaves the source, not a picture of a
      // bomb.** Left at the default, mermaid draws its own error graphic into the
      // element — a "Syntax error in text" card with an illustration — which is a
      // second design language on the page, says nothing about which line is
      // wrong, and replaces the one thing the writer needs to see. With this on,
      // `run` throws instead, the loop below puts the source back, and the line
      // beside it says what happened. Measured: without it, a fence reading
      // `flowchart TD` and `a[["` drew a picture and reported success.
      suppressErrorRendering: true,
    });
    // **One `run` per block, not one for the batch.** A diagram that will not
    // parse is somebody's typo in a document, and `run` over a list stops being
    // able to say which one failed — worse, a throw part way through leaves the
    // diagrams after it undrawn. A file that is not a record costs that file and
    // nothing else; a fence that is not a diagram costs that fence.
    for (const block of blocks) {
      try {
        block.removeAttribute('data-processed');
        block.textContent = block.dataset.src;
        try {
          await mermaid.run({ nodes: [block] });
        } catch {}
        // **Asked of the element, not of the promise.** `suppressErrorRendering`
        // makes `run` reject, but mermaid has already stamped `data-processed`
        // and emptied the block by then — measured: a fence reading `a[["` left
        // an empty box with the attribute set and no error anywhere on the page,
        // which is the "empty must not look like broken" failure exactly. The
        // only honest question is whether there is a drawing in there.
        if (!block.querySelector('svg')) {
          block.removeAttribute('data-processed');
          block.textContent = block.dataset.src;
          why(block, 'This diagram could not be drawn. Its text is below.');
        }
      } catch {
        // The outer net, and it is not theoretical: the first version of `why`
        // called a helper that is not on this scope, threw a ReferenceError here,
        // and took every diagram after the failed one down with it — silently,
        // because this loop is inside an async function nobody awaits.
      }
    }
  }

  draw();
  // A palette or a polarity change is a re-render, because every colour above was
  // read off the root element when the drawing was built.
  addEventListener('themechange', draw);
  // The comments panel swaps the reading view for one with new highlights in
  // it, and what it swaps in is diagram source again.
  addEventListener('openproj:review', () => {
    for (const block of BLOCKS()) if (!block.dataset.src) block.dataset.src = block.textContent;
    draw();
  });
})();
</script>
{% endif %}
</body></html>
"""


def _titles(index: Index) -> dict[str, str]:
    """What each record is called, for the menus whose values are ids.

    Only the Project facet has any today. It is the whole plan rather than the
    projects alone because a value in a menu is a value in a menu — the day
    something else is filtered by id, this already knows its name.
    """
    return {record_id: record.title for record_id, record in index.plan.items()}


# What a record page's back link calls the view it was opened from. The nav's own
# word for all but one of them: the link has read "all records" since it could
# only ever go there, and that is still what it says when there is no origin to
# go back to — so taking the nav's "Records" here would have been one link
# wearing two names for one destination, depending on how you arrived.
_BACK_LABEL = {"records": "all records"}
# What a stamped address is allowed to be: one slash, then either the end of it
# or a character that is not another slash.
#
# An allowlist, because there is no list of URL spellings that is ever finished —
# and the second half of it is not decoration. A leading slash alone was the first
# spelling of this check and `//host/x` walks straight through it: a
# protocol-relative URL to somebody else's host, which is the exact spelling that
# already got past this repository's image check once. The backslash is in the
# class beside it because the URL parser folds `/\host` into the same thing.
#
# Here rather than in the template, where it would be a regex inside a Python
# string that is not raw: `\\` there reaches the browser as `\`, and written
# there first this was an unterminated character class — a SyntaxError costing
# the whole page script, which is what a probe caught before it was a commit.
_ORIGIN_PATH = r"^/($|[^/\\])"
# Pages that exist and are not in the nav, and may still say which item to light.
#
# `detail` was the seventh nav item and was the table with fewer features: the
# same records, grouped by status, with no filter, no search, no sort and no
# inline editing. It is still the page every title links to, and in the static
# export `detail.html` is the whole corpus in one file — so the page stays and
# only the nav slot goes.
#
# `help` was the last nav item and is in the footer now, immediately before Report
# issue, on jcanton's word, 2026-09-24: "we move help to the footer, before
# `report issue` and it stays always on there". It is the thing you reach for when
# the page in front of you is not what you expected — the same argument that put
# Report issue there — and it was the one item in the nav that was not a view of
# the plan. Its you-are-here mark moved with it: `help_here` puts
# `aria-current="page"` on the footer's link. Off the nav it has no word in `_NAV`
# either, so it stamps no back-link origin, and a record page reached after it
# goes back to the view the tab stood on before Help; Help itself has no
# `a.origin` for a stamp to rewrite.
#
# The distinction is worth encoding rather than deleting the guard: `/deck/<n>`
# is in the same position already, and the next page will be too. A `current`
# that is neither a nav item nor a page is still a typo and still raises.
_OFF_NAV = frozenset({"detail", "help"})
_PAGE_KEYS = _NAV_KEYS | _OFF_NAV


# A plan that names nothing: `Table · openproj` and the teal mark.
_UNNAMED = Face()


def _page(
    title: str,
    content: str,
    style: str = "",
    links: Links = STATIC,
    current: str = "",
    unreadable: Sequence[Unreadable] = (),
    unusable: Sequence[Unusable] = (),
    origin: str | None = None,
    fills: bool = False,
    cardtitles: dict[str, str] | None = None,
    face: Face = _UNNAMED,
) -> str:
    """Autoescaping protects record titles inside the inner templates; the already
    rendered body and stylesheet are marked safe here so the shell does not escape
    them a second time.

    `current` is which nav item this page is, by `Links` field — and it is not
    derived from the href, because two of the routes that must mark one are not
    the href of the link that leads to them: `/detail/<id>` marks Detail and
    `/cycle/<n>` marks Cycles, and a static export has no server to ask which page
    it is serving. The caller knows; nothing else does.

    Empty means no item is marked, which `/new` uses deliberately: it is not one
    of the nav's views, and pressing Table from it leaves the form.
    `aria-current="page"` claims a page *within* the set, and a form that is not in
    the set gets a visible `<h1>` instead — the one page that names itself on
    screen. Said as "the set" and not as a number: the count has been written into
    three docstrings twice now, and has been wrong in all of them each time a page
    was added or taken away.

    A `current` that is not a nav key raises rather than quietly marking nothing,
    because marking nothing is the exact defect this round is here to fix.

    `fills` wraps the content in the box `--room` is measured into, for a page
    whose markup names none of its own. It is the shell's job because the reason
    for it is the shell's: the nav at the top and the footer at the foot stay in
    view because the document does not scroll, and a page that scrolls it loses
    both. See the `{% if fills %}` block in `_SHELL`.

    `unreadable` is the plan files that are not records. It is drawn here rather
    than by each page for the same reason the nav mark is decided here: eight
    entry points is eight places to forget, and the one page that forgot would be
    a page that silently draws a plan short.

    `unusable` is its sibling and rides in the same banner: the config and cycle
    files that READ, and hold a setting that could not be used as written — a
    number nothing can compute with, or a `views` or `kinds` naming something it
    cannot switch. A separate parameter and a separate sentence, because every
    word of the one above is false about it — those files are in the plan, their
    other settings are in force, and this page is drawn off what the tool made of
    the value rather than leaving it out. Said as every entry point and not as a
    count, which was twelve here until the switched-off page made it wrong;
    `test_every_page_says_so_when_a_config_file_holds_a_number_that_is_not_one`
    is the tripwire that the next one cannot forget it.

    `title` is the page's own part, the most specific thing first, and `face` is
    the plan's: the tab reads `Table · icon4py`. Page first because a tab strip
    truncates from the right, so ten squeezed tabs of one plan still say which is
    which (jcanton, 2026-11-24). A plan with no name is `Table · openproj`.
    """
    if current and current not in _PAGE_KEYS:
        raise ValueError(f"{current!r} is not a page: {sorted(_PAGE_KEYS)}")
    labels = dict(_NAV)
    settings = len({(one.path, one.field) for one in unusable})
    plan = face.name or "openproj"
    return _compiled(_SHELL).render(
        title=f"{title} · {plan}",
        plan=plan,
        plan_colour=face.colour or MARK_COLOUR,
        mark=mark_svg(face.colour),
        content=Markup(content),
        style=Markup(style),
        csp=Markup(CSP),
        keys=keys_for(links),
        font=_font_uri(),
        icon=_icon_uri(face.colour),
        links=links,
        # The word map, on every page rather than in the three payloads that
        # happened to carry it. The hover card is drawn by the table, the graph
        # and the timeline, and the graph's payload is cytoscape elements — no
        # `DATA` at all — so the card
        # read `in_progress` off a node and drew it as itself. `HUMAN` exists
        # because five pages inventing their own capitalisation is how one status
        # came to be spelled three ways on one screen; a card is the fourth page.
        words=HUMAN,
        # What a done record closed without a PR reads in the two places the
        # browser draws its PRs — the card and the table's cell — off the same
        # string the record page and the slide draw on the server.
        no_pr={"said": NO_PR_SAID, "asked": NO_PR_ASKED, "yes": NO_PR_YES, "no": NO_PR_NO},
        waivers=WAIVERS,
        # The marks that go with those words, for the hover card: one map per
        # ladder, so a card says the rung the same way on all three views.
        # The priority meter as the server draws it, so a row the table draws
        # in the browser is the markup a chip Jinja draws: `priBars` looks it up
        # by key and builds nothing of its own.
        cardmarks={
            "status": STATUS_GLYPH,
            "bars": {rung: str(priority_bars(rung)) for rung in PRIORITY_LEVEL},
        },
        # And which facts a card lists under them, per kind. The same list the
        # right-click box draws its controls from, because they are one box:
        # `card_facts` asks `_editable_for` over a blank record of each kind.
        cardfacts=card_facts(),
        cardtitles=dict(cardtitles or {}),
        hillgeom=hill_geometry(),
        fills=fills,
        unreadable=list(unreadable),
        unusable=list(unusable),
        # The sentence is built here rather than in the template, because English
        # is not something Jinja should be doing arithmetic about and "1 files
        # are not records" is the kind of copy that tells a reader nobody looked.
        headline=(
            "One file in the plan is not a record, so nothing in it is on this page."
            if len(unreadable) == 1
            else f"{len(unreadable)} files in the plan are not records, "
            "so nothing in them is on this page."
        ),
        # Built here for the same reason, and worded from the reader's side of
        # it: what is wrong is not that a file is broken but that this page was
        # drawn from something other than what the plan says. "Not a number" was
        # the whole of it until `views` and `kinds` could be written wrong too —
        # a typo, a duplicate, a name that is always on — and the list below each
        # headline says which, in the setting's own words.
        # Counted by setting and not by line: `views: [records, help, detail]` is
        # one setting with three things wrong in it, and "3 settings" named a
        # count the reader could not find anywhere in the file.
        unusable_headline=(
            "One setting in the plan could not be used as written, so this page was "
            "drawn without it."
            if settings == 1
            else f"{settings} settings in the plan could not be used as written, "
            "so this page was drawn without them."
        ),
        # The plan's nav and not every view there is: `links.nav` is what
        # `links_for` left on, in the plan's order, and `_NAV` only says what each
        # one is called.
        nav=[
            {
                "key": key,
                "href": getattr(links, key),
                "label": labels[key],
                "current": key == current,
            }
            for key in links.nav
        ],
        # The Help page's own mark, on the one link to it, which is in the footer
        # and not in the nav above: `nav` cannot carry it.
        help_here=current == "help",
        # What a record page reached from this one should call it, and empty on
        # the pages that are not a view: the record page itself, the create form
        # and Help. That is the whole switch the script below turns on — a page with
        # a name leaves it behind, a page without one picks it up. `current` and
        # not the route, because `/cycle/37` and `/deck/37` are both Cycles and
        # neither of them is the href of the link that leads there.
        # What this page calls itself when a record page later asks where it was
        # opened from. Normally the nav's own word for whichever item is marked;
        # `origin` overrides it for a page that IS somewhere to come back from
        # but shares its nav item with another — the deck marks Cycles, and a
        # back link reading "← Cycles" while pointing at `/deck/37` names the
        # wrong place. A page that is only ever reached FROM somewhere passes
        # neither and reads the stamp instead.
        origin=(
            origin
            if origin is not None
            else next((_BACK_LABEL.get(key, label) for key, label in _NAV if key == current), "")
        ),
        origin_path=_ORIGIN_PATH,
        # Where a stamp may still lead, for `stillHere` in the script: the nav's
        # own hrefs exactly, and the per-cycle and deck pages under their prefixes
        # while those are on — neither `/cycle/37` nor `/deck/37` is a nav href,
        # and both are views a record is opened from. Data rather than a pattern
        # written into the template, for the reason `origin_path` is. A blank field
        # is left out rather than carried: an empty prefix is a prefix of
        # everything.
        back_to={
            "exact": [href for key in links.nav if (href := getattr(links, key))],
            "under": [prefix for prefix in (links.cycle, links.deck) if links.served and prefix],
        },
        # The shell writes the chip and legend rules for every status, so a
        # status added to the model cannot arrive with three of its four tokens
        # wired up and the fourth still spelled out on a line nobody edited. The
        # kinds are here for the same reason and were not: their chip rule named
        # three of them, so `product` was the one chip on the page with no border.
        statuses=STATUSES,
        kinds=KINDS,
        # The colour schemes: the families the picker offers, the block of slots
        # they put on the root element, and which hue each status takes. One
        # source, so a family added to `themes.py` reaches the menu and the
        # stylesheet on the same commit.
        families=FAMILIES,
        schemes=Markup(_scheme_css()),
        # The `.hl-*` rules, on every page because the hover card draws a
        # document on every page — see the block this fills in the sheet above.
        highlighting=Markup(_code_css()),
        status_slots=STATUS_SLOTS,
        # Only the server has an event stream to listen to. A static page opening a
        # connection to nothing would retry forever in the console. Asked of
        # `served` and not of any one link, which a plan may blank.
        live=links.served,
        # Whether this page has a diagram on it, and therefore whether it should
        # carry the loader that fetches 3.5 MB of mermaid.
        #
        # Decided here for the reason the nav mark and the unreadable banner are:
        # a fence can be in a record's body, in the preview beside it, on a deck
        # slide or on the Help page, and eight entry points is eight places for
        # the ninth to forget. The page that forgot would draw mermaid source
        # under a heading and look like a rendering fault.
        #
        # **Searching the finished markup for a string, which this file otherwise
        # refuses to do — so here is why it is safe.** `_ENV` autoescapes, so a
        # title, a body or a login containing these characters reaches the page as
        # `&lt;pre class=&#34;mermaid&#34;&gt;`: the literal below cannot be
        # produced by anything a person typed, only by `_fence` in `markdown.py`.
        # That is the difference between this and the substitution defect this
        # repository keeps meeting — nothing is written INTO the page here, and the
        # question asked is one only the renderer can have answered.
        mermaid='<pre class="mermaid">' in content,
        # This code's own version, in the footer. Imported from the package
        # rather than passed in by each caller: it is a fact about the build and
        # not about the page, and `pyproject.toml` and `__init__.py` have already
        # disagreed with each other and with the newest tag once.
        version=__version__,
        rung_lists=RUNG_LIST_ID,
        rung_vocab=RUNG_VOCAB,
        rung_width=RUNG_WIDTH,
        rungchev=RUNG_CHEVRON,
    )


# The views whose address can answer "turned off": the lists of an optional kind,
# which exist exactly when their kind does (`model.reachable`). Every other view
# answers at its address in every plan, listed or not. Each has a nav word, which
# is the page's heading, since that is what the reader was looking for.
_CAN_BE_OFF = tuple(view for view in VIEWS if VIEW_NEEDS.get(view) in RUNG)
assert all(view in _NAV_KEYS for view in _CAN_BE_OFF), "a list that can be off has a nav word"
_OFF_STYLE = ".switched-off code { font-family: var(--font-mono); }\n"
# Every key of an address that Records filters on: the bar's fields, which are
# `FILTERS` in `_FILTER_JS` plus `predicate`, and the search box. What a
# switched-off address hands on to Records, and nothing else.
_RECORDS_READS = frozenset({*_PLAN_FACETS, "q"})


def render_not_found(index: Index, links: Links = STATIC, said: str = "", path: str = "") -> str:
    """What a page address answers when there is nothing at it.

    It was FastAPI's own answer: `{"detail":"no record 'nope'"}` as the whole
    document, with no viewport tag, so on a phone it was a 980px-wide line of
    JSON in tiny type and no way back into the plan but the browser's Back. A
    stale link in a chat message is the most ordinary way to arrive here.

    The same shell and the same shape as `render_switched_off` — one heading,
    one sentence, one way out — and still a 404. `said` is the route's own
    reason when it gave one; `path` is what is said when it did not, because a
    mistyped address has no reason but the address.
    """
    sentence = (
        Markup("{}.").format(said[:1].upper() + said[1:].rstrip("."))
        if said
        else Markup("There is no page at <code>{}</code>.").format(path or "this address")
    )
    body = Markup(
        '<section class="switched-off">\n<h1>Not in this plan</h1>\n<p>{}</p>\n'
        "<p>A link to something renamed or deleted in git lands here too.</p>\n"
        '<p><a href="{}">Go to Records</a></p>\n</section>'
    )
    return _page(
        "Not found",
        body.format(sentence, links.records),
        _OFF_STYLE,
        links,
        "",
        index.unreadable,
        index.unusable,
        fills=True,
        face=index.face,
    )


def render_switched_off(
    index: Index,
    links: Links = STATIC,
    view: str = "issues",
    off_kind: str = "",
    query: str = "",
) -> str:
    """What an address answers when the plan has switched its page off.

    The ordinary shell, so the nav and the footer are where they always are and
    the nav is already this plan's; one heading; one sentence naming the setting
    and the file it is in; and one way out. A 404 and not a redirect: a bookmark
    that silently landed on Records would be a page that changed under its reader
    with nothing saying why — empty looking like broken, which is finding F1.

    `view` is the list that is off — only the Issues and Notes lists can be,
    because every other view answers at its address whether `views` lists it or
    not (`model.reachable`); `off_kind`, when given, is a kind that is off
    instead, at the create form. Either way **the setting named is `kinds`**,
    because that is the one that did it: a sentence sending the reader of
    `/issues` to `views` sent them to a key whose every fix — `views: [issues]`
    — turned the other views out of the nav and left Issues off. `_scope` on the
    Help page asks the same question the same way.

    The way out is Records with the filters the address carried, and Records
    bare when it carried none. **Only the filters**, which are the keys Records reads —
    `_RECORDS_READS` — and not the query as it came: `/timeline?zoom=week` has no
    filter in it, and a link promising "the same filters" that landed on every
    record with Clear hidden said something that was not going to happen. And an
    inbox's kind with them, because `/issues?owner=ann` is issues owned by ann,
    and its kind is in its route rather than its query.

    `current` is empty on purpose: a page that marked Table would stamp itself as
    the tab's origin and send the next record's back link here again. And every
    parameter but `index` has a default, because the namespace censuses draw
    every `render_*` from an index alone.
    """
    kinds_from = index.switches_from.get("kinds", SWITCHES_FILE)
    if off_kind:
        heading, need = f"New {off_kind}", ""
        said = Markup(
            "{} are turned off for this plan. <code>kinds</code> in <code>{}</code> "
            "decides which kinds of record it has."
        ).format(RUNG[off_kind].directory.capitalize(), kinds_from)
    else:
        heading, need = dict(_NAV)[view], VIEW_NEEDS[view]
        said = Markup(
            "The {} list is turned off for this plan, because {} are. <code>kinds</code> "
            "in <code>{}</code> decides which kinds of record it has."
        ).format(heading, RUNG[need].directory, kinds_from)
    kept = [(key, value) for key, value in parse_qsl(query) if key in _RECORDS_READS]
    if kept and need:
        kept = [("kind", need), *((key, value) for key, value in kept if key != "kind")]
    if kept:
        out = Markup('<a href="{}?{}">Show the same filters on Records</a>').format(
            links.records, urlencode(kept)
        )
    else:
        out = Markup('<a href="{}">Go to Records</a>').format(links.records)
    body = Markup('<section class="switched-off">\n<h1>{}</h1>\n<p>{}</p>\n<p>{}</p>\n</section>')
    return _page(
        f"{heading}, turned off",
        body.format(heading, said, out),
        _OFF_STYLE,
        links,
        "",
        index.unreadable,
        index.unusable,
        fills=True,
        face=index.face,
    )
