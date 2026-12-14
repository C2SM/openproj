"""One record's page, and the form that creates one."""

from __future__ import annotations

import json
from collections.abc import Sequence
from urllib.parse import urlencode

from markupsafe import Markup, escape

from ..index import _HOLDER_FACETS, Index, cascade_of
from ..model import KINDS as KIND_LADDER
from ..model import (
    NOTE_STATES,
    PARENT_KINDS,
    RUNG,
    WAIVERS,
    Record,
    a_number,
    checklist,
    cycle_name,
    sections,
    size_weeks,
    staffing_of,
    tasks_occupy,
    workers_on,
)
from ..vendor import _ace, _yjs
from .calendar import _CALENDAR_STYLE, _calendar_js
from .comments import (
    COMMENTS_JS,
    COMMENTS_STYLE,
    comments_panel,
    comments_toggle,
    marks_of,
    open_count,
    threads_of,
)
from .controls import _REQUIRED_JS, _combobox_html, _control_html, _offered_templates
from .editor import (
    _ACE_SURFACE,
    _COEDIT,
    _SELECTION_JS,
    _SPLIT_HANDLE,
    _ace_wanted,
    _editing_possible,
)
from .env import PHONE, _compiled, _fragment
from .hill import _HILL_JS, _LADDER_OF, _STATE_HINT, _hill_html
from .markdown import _body_html, _prs_shown
from .pop import _POP_CORE_STYLE, _pop_js
from .shell import ROUTES, STATIC, Links, _page
from .styles import _DETAIL_STYLE, _SUGGEST_STYLE
from .tables import _TABLES
from .tokens import (
    _KIND_MODELS,
    _SIZE_FIELD_NAME,
    EDITABLE,
    FIELD_TEACH,
    KINDS,
    LABELS,
    PREFIX,
    STATUS_TEACH,
    STATUSES,
    _editable_for,
    _human,
    _percent,
    _read_date,
    _status_class,
    priority_bars,
)

# The three views of one document, drawn as one control.
#
# **Page chrome, not editor chrome.** `design/hackmd-observed.md` reads it off the
# pixels of a real note: it sits in the header, immediately after the note's
# identity, as a segmented control of three icons with the active one pressed —
# not as three more buttons in the row that already holds a template picker and a
# status message. Three adjacent segments in one bordered box say "three states of
# one thing"; three buttons in a row of unrelated controls say "three unrelated
# actions", which is the thing this is not.
#
# Icons and not words, for the reason `_ICON_ART` gives and by the same means:
# paths, in the page, in `currentColor`, so they follow the theme, scale, and are
# the same drawing on every machine. Each carries the words in `aria-label`, so
# the control is nameable by everybody — an icon that is only an icon is a
# control a screen reader announces as "button".
#
# One constant, emitted once: the create form and the detail page are the same
# template in two modes, and a second copy of this is a second thing to keep in
# step.
_VIEW_SEGMENTS = (
    '<span id="views" class="views" role="group"'
    ' aria-label="How the document is shown">'
    '<button type="button" id="view-edit" class="seg" aria-pressed="false"'
    ' aria-label="Write" title="Write" data-keys="view-write">'
    '<svg viewBox="0 0 24 24" aria-hidden="true">'
    '<path d="M4 20h4L19.2 8.8a2.55 2.55 0 0 0-3.6-3.6L4.4 16.4 4 20Z"/></svg></button>'
    '<button type="button" id="view-both" class="seg" aria-pressed="false"'
    ' aria-label="Write and preview" title="Write and preview" data-keys="view-both">'
    '<svg viewBox="0 0 24 24" aria-hidden="true">'
    '<rect x="3" y="5" width="18" height="14" rx="1.6"/><path d="M12 5v14"/></svg></button>'
    '<button type="button" id="preview" class="seg" aria-pressed="false"'
    ' aria-label="Preview" title="Preview" data-keys="view-preview">'
    '<svg viewBox="0 0 24 24" aria-hidden="true">'
    '<path d="M2.5 12S6 6.2 12 6.2 21.5 12 21.5 12 18 17.8 12 17.8 2.5 12 2.5 12Z"/>'
    '<circle cx="12" cy="12" r="2.7"/></svg></button>'
    "</span>"
)


# The way to this record's slide, drawn as an icon like the three beside it.
#
# jcanton, 2026-08-25: "the [slide] button should be an icon like the other three
# modes, possibly a play symbol". A play triangle, because what this leads to is
# the thing you stand up and present — the same symbol the Present button on the
# deck would wear, and the one symbol on this row that means "and then show it"
# rather than "and here is how to look at it".
#
# **Outside the `role="group"`, and that is the whole point of the gap.** The
# three segments are one control in one bordered box: three states of one
# document. A slide is not a state of this document, it is a different document
# built out of it, so a fourth segment inside that box would say something false
# about both. It wears the icon so the row reads as a row of icons, and it keeps
# its own rectangle and its own spacing so nobody mistakes it for a fourth state.
#
# `aria-pressed` rather than a link that looks pressed: on the slide page this IS
# the current view, and a control that says which one you are in is what the
# three beside it already do.
def _slidebar(record_id: str, links: Links, here: bool = False) -> Markup:
    # Nothing when the plan does not list the deck: an unlisted view is one no page
    # links to, though its address still answers. Here and not at either caller,
    # so the record page and the slide editor cannot disagree about it — the slide
    # editor is drawn with the deck's own links put back (`render.opened`), so on
    # that page the control is always there to say which view this is.
    if not links.deck:
        return Markup("")
    return Markup(
        '<a class="seg slide-view" href="{}{}?view=slide" aria-pressed="{}"'
        ' aria-label="Slide" title="Slide  the slide this record makes in its'
        ' cycle\u2019s review deck">'
        '<svg viewBox="0 0 24 24" aria-hidden="true">'
        '<path d="M8 5.5v13l11-6.5-11-6.5Z"/></svg></a>'
    ).format(links.record, record_id, "true" if here else "false")


def _viewbar(editing: bool) -> Markup:
    """The bar of controls that says how, and in what, this document is shown.

    The whole bar is withheld from a reader the server would refuse a write
    from. The segments are the only door into an editing session, so for a
    non-writer they would open an editor whose every save is a 403 — and the
    read page is already the whole page they came for. `editing` carries
    that fact: `_editing_possible` is `base_commit and may_write`, and
    every template that renders this bar sits behind `{% if editable %}`, so
    within a rendered page it reduces to `may_write`.

    **There is no editor switch beside the segments any more**, and this
    function's second argument went with it. jcanton, 2026-08-24: "remove the
    toggle, have ace as default for everybody ... don't delete the plain editor
    but make it only accessible by `/?editor=plain`". So the bar is the three
    views and nothing else, and which editor somebody is writing in is a fact
    about the address rather than a control on the page.
    """
    if not editing:
        return Markup("")
    return Markup(_VIEW_SEGMENTS)


# `_FIELDS` and `_fields_html` were the flat list of `<label>field</label>` this
# replaced, and nothing has called them since the create page became the detail
# page with nothing in it. They were the last place a raw field name reached a
# reader, and dead code that still renders is code somebody wires back up.


# Three views of one document, on the one page the reader was already on.
#
# Emitted by the detail page and the create form and by nothing else, because it
# reaches for `BODY` and `TITLED` — the two boxes those two pages declare — and
# because the table and the cycle page — the other two that inline `_COMBOBOX` —
# have no document to have a view of. The blocks share one lexical scope, so
# this runs after theirs and the names are simply there.
#
# **Three states, and the landing one is `view`.** `view` is the ordinary page —
# the server-rendered document, the facts column — and it is where every session
# ends. `edit` and `both` are sessions: the same page with the box in the
# document's column. No view is a surface over the page any more — jcanton,
# 2026-08-24: the full-page modes moved controls, dropped the nav and jumped the
# layout, and "page elements should not move or appear/disappear when switching
# views". The fourth, unnamed state this used to carry is gone from every record
# page: exactly one segment is always pressed. The one exception is the create
# form, which has no stored document to land on — see `LANDING` and `GROUND` in
# the script below. Creating is a mode of the record page now, and the exception
# is structural: the creating markup carries no `.doc.read`, so there is nothing
# for a sessionless `view` to show.
_VIEWS = Markup(r"""
<script>
const VIEW_ARTICLE = BODY.closest('article.record');
const VIEW_PANE = document.getElementById('body-preview');
// The segment ids: the third is `preview`, which is the id the in-place Preview
// button had. That button is gone — the preview view is the same thing and more
// of it — and the id stays where the control's job stayed, so that `/new` and
// `/detail` still carry the same shapes and the test that says so still passes
// without being rewritten to agree with the change.
const VIEW_IDS = {edit: 'view-edit', both: 'view-both', view: 'preview'};
const VIEWS = ['edit', 'both', 'view'];
// The server-rendered document, present on every record page and absent on the
// create form — the structural fact the whole machine branches on. A page with
// a landing has a sessionless `view` state to come back to; the create form
// has nothing to read yet, so its way out of the views is the old surface-off
// state (`null`). Structural on purpose: the creating mode of the record page
// keeps `.doc.read` out of its markup so this branch cannot drift.
const LANDING = VIEW_ARTICLE.querySelector('.doc.read');
// Where every exit lands: Escape, the pressed segment, the chord, and the end
// of a session all come here.
const GROUND = LANDING ? 'view' : null;
let VIEW = GROUND;
// **How a phone writes** — jcanton, 2026-10-08. Write opens over the whole
// window: with the keyboard up, the page layout left Ace 8 to 116px under the
// title and the fields, and the full-page box measured 224px with Save still at
// the top. And side by side is not offered: at 390px it was two 163px slivers,
// an editor nobody could read beside a preview nobody could read. `env.PHONE`,
// joined in because this script is inlined rather than rendered.
const WRITE_PHONE = matchMedia(""" + json.dumps(PHONE) + r""");

// --- full page -----------------------------------------------------------------
//
// The writing box and its bars over the whole window, on a button — jcanton,
// 2026-09-25, "similar to that of the excalidraw drawing pane". So it is what that
// toggle is: full PAGE and not the Fullscreen API, which was his call for the
// drawing ("so we don't have the browser going to a different space on mac"); the
// same two bracket drawings from `DRAWING_SIZE_MARKS`, naming the next press
// rather than the state, and for the reason `drawPopup` gives it is not
// `aria-pressed`.
//
// **What stays is the two bars and the box, which is his answer to a question.**
// The switcher's row stays above the formatting bar — Save, Reset and the count of
// what is unsaved are in it, and a page that shows its save model and then hides
// it at the one moment somebody is writing hardest is two save models. The title,
// the fields, the nav and the footer go.
//
// **Not remembered, which is the other answer, and it is where this differs from
// the drawing.** Remembered, every Edit on every record would open over the whole
// window, which is the full-page surface he had taken out on 2026-08-24 ("the nav
// bar disappears when entering edit or side-by-side modes, should not do that").
// It lasts until the button is pressed again, Escape, or the read view.
//
// **A class and not a surface.** Nothing moves out of the article and nothing is
// built: `whole-page` makes the article `position: fixed` over the window and the
// stylesheet leaves only the two bars and the box drawn, so turning it off is
// removing one class. The nav, the skip link and the footer go `inert` with it,
// because they are behind an opaque box and still in the tab order — a focus ring
// nobody can see is the floor broken.
//
// Looked up at each press and not once here: this script is inside `<main>`, and
// the footer comes after it, so at this line it has not been parsed yet — a list
// taken now left the footer's links in the tab order behind the box.
const WHOLE = document.getElementById('editor-size');
function wholePage(on) {
  VIEW_ARTICLE.classList.toggle('whole-page', on);
  for (const outside of document.querySelectorAll('body > .skip, body > nav, body > footer')) {
    outside.inert = on;
  }
  WHOLE.innerHTML = on ? DRAW_SIZE_ART.small : DRAW_SIZE_ART.full;
  const says = on ? 'Smaller' : 'Full page';
  WHOLE.setAttribute('aria-label', says);
  WHOLE.title = says;
}
wholePage(false);
WHOLE.onclick = () => {
  wholePage(!VIEW_ARTICLE.classList.contains('whole-page'));
  reshaped();
  // Back into the writing, the way the drawing's toggle hands the keyboard back to
  // the canvas: the press left focus on this button, and the point of it was to
  // write in the bigger box. Ace's own input is the textarea inside its host.
  const into = SURFACE.el.matches('textarea') ? SURFACE.el : SURFACE.el.querySelector('textarea');
  if (into) into.focus();
};

function showView(mode) {
  // Out of a session and onto the read view, which a save in place left behind.
  if (mode === 'view' && VIEW !== 'view' && freshen()) return;
  if (mode === 'both' && WRITE_PHONE.matches) mode = 'edit';
  const was = VIEW;
  VIEW = mode;
  for (const name of VIEWS) {
    VIEW_ARTICLE.classList.toggle('view-' + name, mode === name);
    document.getElementById(VIEW_IDS[name]).setAttribute('aria-pressed', String(mode === name));
  }
  // Full page is a size for the writing box, and the reading view has none: its
  // `.markbar` is `display: none`, so staying whole there would be a window-sized
  // page with no way back but Escape. Edit and split keep it, since the box is in
  // both and the switcher is on screen to move between them.
  if (mode !== 'edit' && mode !== 'both') wholePage(false);
  // Into Write on a phone, over the whole window — see `WRITE_PHONE`. Only on the
  // way IN, so "Smaller" stays smaller until the reader leaves Write; and never
  // on the create form, whose title box is part of the page full page hides.
  if (mode === 'edit' && was !== 'edit' && LANDING && WRITE_PHONE.matches) wholePage(true);
  // A view is the classes above and nothing else. This function used to build a
  // full-page surface here — `.full` on the article, `body.fullpage`, an
  // `inert` sweep of `body > nav, body > a.skip`, and `#theme` and `#who`
  // physically moved onto the article's back row. All of it is gone with the
  // surface (jcanton, 2026-08-24: "the nav bar disappears when entering edit or
  // side-by-side modes, should not do that ... ideally page elements should not
  // move or appear/disappear when switching views"). The `inert` sweep and the
  // corner move were both corrections for an opaque fixed article painting over
  // the nav; with the article in the page's own flow the nav is never covered,
  // so there is nothing to inert and nothing to move — and deleting the move
  // leaves the two controls in the nav, once, with their listeners.
  //
  // One mechanism for whether the preview pane is on the page, and it is the
  // `hidden` attribute the pane was drawn with. The landing does not use the
  // pane at all: the server already rendered this document into `.doc.read`
  // through the same `_markdown`, and a pane here would be one `/api/preview`
  // round trip to redraw what is on the screen. The create form has no
  // rendered copy, so its `view` still previews the draft.
  VIEW_PANE.hidden = mode === null || mode === 'edit' || (LANDING && mode === 'view');
  // The machine owns the session on the pages that have both: `edit` and
  // `both` ARE sessions, so entering one opens it, and the landing is
  // sessionless, so landing ends it. `VIEW` is already set above, which is
  // what keeps the `openproj:session` listener below out of the loop. The
  // create form never leaves editing, and two locks hold that: it has no
  // landing, so this branch is off, and its `showEditing` returns behind its
  // own `CREATING` guard.
  if (LANDING && typeof showEditing === 'function') {
    const editing = VIEW_ARTICLE.classList.contains('editing');
    if ((mode === 'edit' || mode === 'both') && !editing) showEditing(true);
    if (mode === 'view' && editing) showEditing(false);
  }
  reshaped();
  refreshPreview(true);
}

// What has to be told when the box changes size without the window changing: a
// view change, and full page going on or off. One list, because a second copy for
// full page is the copy that forgets the splitter.
function reshaped() {
  // The room's bands are measured against a box that has a size, and a view
  // change is exactly when the box changes size. The Preview button this
  // replaces took the box away by setting its `hidden` attribute and dispatched
  // nothing, so `drawSeats` never learnt the box had gone and every band stayed
  // where it used to be — a transient wrong that a three-view page would have
  // made the normal case.
  dispatchEvent(new Event('openproj:editing'));
  // The width handle belongs to the measure, and the split view's edge is not
  // the measure — `place` hides it there and parks it on the edge of `.panes`
  // everywhere else, which is the box the measure has been on since 2026-08-24.
  //
  // `place` is a global, declared in the grip's own script block further up the
  // same page, and the guard is what is left of the deleted /note/new and
  // /issue/new, which drew this switcher over a page that had no grip under it.
  // It is inert today: the one template that emits this block emits the grip and
  // `place` outside every `{if editable}`, so the CREATE FORM has both — this
  // comment said it had neither until 2026-08-24, when a reviewer opened
  // /new?kind=task in Chrome and found `typeof place === 'function'` and a
  // `#grip` at x=1044 that drags the form's own panes. Kept rather than dropped
  // because it costs one `typeof` and the failure it stands against is a
  // TypeError that takes the rest of `showView` — the preview, the splitter and
  // the seat bands — with it.
  if (typeof place === 'function') place();
  // And the other handle, whose whole existence is this one view: the classes
  // are on the article by here, so the stylesheet has already decided whether
  // there is a splitter to have and `applySplit` can simply look.
  applySplit();
  sourcePoints = null;
  // The room under the preview is this view's: it exists in the split and
  // nowhere else, and the box it is measured against has just changed size.
  fitPreviewTail();
}

// --- where the join between the two panes is --------------------------------
//
// The stylesheet beside `.bodysplit` carries the argument: the constant total is
// structural, so what lives here is one ratio, one clamp and the four ways a
// person moves it.
//
// **This is not the width grip and the two are never on screen together.**
// `#grip` drags `--measure`, the reading measure of the page, and `place()`
// hides it in the split view; `#splitter` divides two panes and the stylesheet
// draws it in the split view and nowhere else. Two handles that both change
// widths on one screen would be two controls nobody can tell apart, and the
// answer to that is that there is only ever one of them there.
//
// No null check on the handle, which is the contract this block already keeps
// with `BODY`, `VIEW_PANE` and `TITLED`: the one template that emits `_VIEWS`
// emits `_SPLIT_HANDLE` inside the same `{% if editable %}` as the box this whole
// script is built around.
const SPLITTER = VIEW_ARTICLE.querySelector('#splitter');
const SPLIT = VIEW_ARTICLE.querySelector('.bodysplit');
// Neither pane may collapse, in either direction: a pane dragged to nothing is a
// pane you cannot drag back. In px because a pointer is in px, and 240 is the
// 15rem at which a pane still shows the shape of a document.
const SPLIT_FLOOR = 240;
// What one arrow press moves — small enough to place the join exactly, large
// enough to cross a 1400px window in under twenty presses.
const SPLIT_STEP = 32;
// Written on the root beside `--measure`, for the reason the comment there gives:
// it is a property of the screen this is being read on, not of the plan. `root`
// is the detail page's name for the same element and exists on one of the four
// pages that reach here, so it cannot be reused — one global lexical scope, and a
// second `const root` is a SyntaxError for the whole document.
const SPLIT_ROOT = document.documentElement;

// How much width the two panes have between them, and 0 when there is no handle
// to divide it with. `getClientRects()` rather than reading the breakpoint back
// with `matchMedia`: the width at which the handle stops existing is written
// once, in the stylesheet, and an invariant written in two languages is an
// invariant guarded in one. A box with no rects is one nothing is drawing, which
// is the question actually being asked — `place()` arrived at the same test.
function splitSpace() {
  if (!SPLITTER.getClientRects().length) return 0;
  return SPLIT.clientWidth - SPLITTER.offsetWidth;
}

// The most lopsided this split may be on a screen this wide, and there is ONE of
// these because it has to bound what gets STORED as well as what may be read back.
//
// **It did not, and that was a defect with a monitor size attached to it.** The
// pixel floor alone allows `(space - 240) / 240`, which passes `SPLIT_RANGE` as
// soon as the panes have more than 2,160px between them — a 3440px ultrawide, or
// a 4K screen, both of which are what a plan gets written on. Measured in Chrome
// with a real mouse at 3440: dragging the preview down to its floor stored
// `11.57`, the next load put that through the `<= SPLIT_RANGE` guard in `EDITOR`,
// read it as out of range and drew 50/50 — and then wrote `1` back over it the
// moment the split view opened again. The reader's choice was not ignored, it was
// destroyed, in silence, and only on the big screens. A write path that stores
// what the read path refuses is this repository's oldest recurring bug and it now
// has one fence rather than two.
//
// So `SPLIT_RANGE` is the outer bound in both directions, the floor is the inner
// one, and the smaller of the two wins. Below 2,584px of window nothing changes:
// the floor is still what a drag runs into.
function splitBound(space) {
  return Math.min(SPLIT_RANGE, (space - SPLIT_FLOOR) / SPLIT_FLOOR);
}

// The ratio the panes are drawn at: the remembered one, clamped to what fits on
// THIS screen. Clamped and not written back — a division chosen on a monitor is
// still that person's choice when the same browser opens a narrow window.
function applySplit() {
  const space = splitSpace();
  // The branch that decides not to act, said out loud. Any view but the split,
  // or a window under the width the stylesheet keeps the handle for, and there
  // is nothing to divide: `--split` is cleared, so the panes are `1fr` and `1fr`
  // again rather than holding a ratio nobody on this screen can change.
  if (space < SPLIT_FLOOR * 2) {
    SPLIT_ROOT.style.removeProperty('--split');
    SPLIT_ROOT.style.removeProperty('--split-rest');
    return;
  }
  const most = splitBound(space);
  const ratio = Math.min(most, Math.max(1 / most, EDITOR.split));
  // The ratio drawn as two whole-pixel `fr`s that add up to the room there is,
  // rather than `ratio fr` against `1fr`. Chrome truncates each track to a 64th
  // of a pixel, so `2.95fr` beside `1fr` drew the floor at 239.984px and an
  // arrow key moved the join 31.98px: whether a float came out exact depended
  // on the width of the window. Still a ratio, so a resize keeps it.
  const box = Math.round(space * ratio / (1 + ratio));
  SPLIT_ROOT.style.setProperty('--split', box + 'fr');
  SPLIT_ROOT.style.setProperty('--split-rest', (space - box) + 'fr');
  // What the separator says it is at: the share of the two PANES, because the
  // handle's own track is not width either of them could have had. Both ends
  // come off `most` rather than off the floor, so what is announced as reachable
  // is what a key or a drag can actually reach — where the floor is the tighter
  // of the two bounds this is the same arithmetic it was, `100 * FLOOR / space`.
  const share = Math.round(100 * ratio / (1 + ratio));
  SPLITTER.setAttribute('aria-valuenow', String(share));
  SPLITTER.setAttribute('aria-valuemin', String(Math.round(100 / (1 + most))));
  SPLITTER.setAttribute('aria-valuemax', String(Math.round(100 * most / (1 + most))));
  SPLITTER.setAttribute('aria-valuetext', share + '% writing, ' + (100 - share) + '% preview');
}

// Where a pointer or a key has just put the join, in px of writing box, and the
// one way it moves — so the clamp, the property and the announcement cannot come
// apart. It does not write the preference down: a drag is one gesture, not one
// `localStorage` write per `pointermove`, and both `#grip` and the table's column
// grips already store at the end of theirs.
function moveSplit(paneWidth) {
  const space = splitSpace();
  if (space < SPLIT_FLOOR * 2) return;      // nothing to divide; see `applySplit`
  const want = Math.min(space - SPLIT_FLOOR, Math.max(SPLIT_FLOOR, paneWidth));
  // Through the same fence `applySplit` draws the panes with, so that what is
  // stored is always something a later load can read back. See `splitBound`.
  const most = splitBound(space);
  EDITOR.split = Math.min(most, Math.max(1 / most, want / (space - want)));
  applySplit();
  // Every pixel the gutter, the seat bands and the two scroll maps draw is a
  // function of the box's width, and this control's whole job is to change it.
  // The width grip carries the same line and the measurement behind it: without
  // it, six of nine line numbers sat up to six whole rows off the lines they
  // name until a window resize happened to put them back.
  dispatchEvent(new Event('openproj:editing'));
}

SPLITTER.onpointerdown = event => {
  // `setPointerCapture`, and the move listener added on down and removed on up,
  // exactly as `#grip` does it: a drag that loses the pointer outside the window
  // is a handle stuck to the cursor.
  SPLITTER.setPointerCapture(event.pointerId);
  SPLITTER.classList.add('dragging');
  // Or the drag selects the prose in whichever pane it crosses. The focus the
  // default would have given is taken by hand instead, so that letting go and
  // then nudging with the arrow keys is one gesture.
  event.preventDefault();
  SPLITTER.focus();
  // Measured from the left edge of the grid rather than from where the pointer
  // started, so the join lands under the pointer instead of a handle's width
  // away from it wherever along the handle it was taken hold of.
  const from = SPLIT.getBoundingClientRect().left;
  const move = e => moveSplit(e.clientX - from - SPLITTER.offsetWidth / 2);
  const stop = () => {
    SPLITTER.classList.remove('dragging');
    rememberEditor({});
    removeEventListener('pointermove', move);
    removeEventListener('pointerup', stop);
    removeEventListener('pointercancel', stop);
  };
  addEventListener('pointermove', move);
  addEventListener('pointerup', stop);
  // **A drag does not always end in a `pointerup`.** The browser can take the
  // gesture away — a touch it decides is a pan, a pointer the platform revokes —
  // and what it sends then is `pointercancel` and no up at all. Measured in
  // Chrome before this line: after a cancel the handle kept `.dragging`, the move
  // listener stayed on the window, and the next `pointermove` with nothing held
  // down moved the join 248px. That is precisely the handle stuck to the cursor
  // that `setPointerCapture` is up there to prevent, arrived at through the one
  // door capture does not close. `touch-action: none` beside the rule stops the
  // browser wanting the gesture in the first place; this is the branch for when
  // it takes it anyway.
  //
  // `#grip` and the table's column grips have the same gap. They are not touched
  // here: this is one control's commit and a sweep of the other two is its own.
  addEventListener('pointercancel', stop);
};
// Both directions and both extremes, because a separator that answers only a
// mouse is the same defect as the thirteen mouse-only toolbar buttons this branch
// shipped and had to fix. `moveSplit` clamps, so Home and End are written as the
// ends of the space and arrive at the floor.
SPLITTER.onkeydown = event => {
  // **A modifier means the key is not this control's**, and until this line the
  // separator ate four that belong to the browser and the platform. Alt+Left is
  // Back on Windows and Linux; measured in Chrome with focus on the handle, it
  // was `preventDefault`ed and moved the join instead of going back a page, and
  // Ctrl+Home and Cmd+Right went the same way. This is the trap the view chord
  // two hundred lines down already carries a paragraph about — a binding that
  // swallows a keystroke somebody meant for something else — and the guard is the
  // one used there.
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const at = SPLITTER.getBoundingClientRect().left - SPLIT.getBoundingClientRect().left;
  const to = {
    ArrowLeft: at - SPLIT_STEP, ArrowRight: at + SPLIT_STEP,
    Home: 0, End: splitSpace(),
  }[event.key];
  if (to === undefined) return;           // every other key is still the page's
  event.preventDefault();
  moveSplit(to);
  rememberEditor({});
};
// The way back to even, which is the one position a drag cannot be trusted to hit
// and which the table's column grips already use this gesture for.
SPLITTER.ondblclick = () => {
  moveSplit(splitSpace() / 2);
  rememberEditor({});
};

// A remembered ratio is a ratio and the floor is pixels: the 70/30 that leaves
// 400px of preview on a monitor leaves 150px on a laptop. So the clamp is redone
// when the window changes, without touching what is remembered.
addEventListener('resize', applySplit);

// --- the preview, live ------------------------------------------------------
//
// Still the server's markdown, and still the same round trip: two renderers
// disagree eventually and the one people would trust is not the one whose output
// gets committed. What is new is that it keeps up — debounced, skipped when
// nothing changed, aborted when it is overtaken, and with the pane's own scroll
// left where the reader put it. A naive `innerHTML` on every keystroke scrolls
// the pane back to the top on every keystroke, which is worse than no live
// preview at all.
const PREVIEW_MS = 300;
let previewTimer = 0;
let previewFlight = null;
// The exact request body the pane is currently showing, which doubles as the
// skip: one string, compared once, rather than two fields compared separately
// and then rebuilt into the same JSON anyway.
let previewShown = null;

// A thread added, answered or resolved changes the highlights and not the text,
// so the skip in `askPreview` would keep the old ones.
addEventListener('openproj:review', () => { previewShown = null; refreshPreview(true); });

function refreshPreview(now) {
  // The timer is cleared before the guard and not after it. A debounce armed
  // while the pane was on the page outlived the pane being taken off it: type in
  // the split view and press Write inside 300ms, and a round trip went out for a
  // pane nobody is looking at.
  clearTimeout(previewTimer);
  if (VIEW_PANE.hidden) return;
  previewTimer = setTimeout(askPreview, now ? 0 : PREVIEW_MS);
}

async function askPreview() {
  if (VIEW_PANE.hidden) return;
  // The record, so the pane carries its threads' highlights; the create form
  // has no panel and so none.
  const reviewed = document.getElementById('comments');
  const record = reviewed ? reviewed.dataset.record : '';
  const want = JSON.stringify({body: SURFACE.text(), record});
  if (want === previewShown) return;
  if (previewFlight) previewFlight.abort();
  previewFlight = new AbortController();
  let html;
  try {
    const response = await fetch('/api/preview', {
      method: 'POST', headers: {'content-type': 'application/json'},
      body: want, signal: previewFlight.signal,
    });
    // Both halves of the answer are checked, because neither is guaranteed and
    // the failure of the second is silent. A 400 or a 422 from this server
    // answers JSON with a `detail` and no `html`, and so does a proxy's own
    // error page — and `innerHTML = undefined` writes the six letters of the
    // word `undefined` into the pane, which reads as a document that renders to
    // that.
    if (!response.ok) throw new Error('the server answered ' + response.status);
    html = (await response.json()).html;
    if (typeof html !== 'string') throw new Error('the answer carried no document');
  } catch (error) {
    // An abort is this function overtaking itself and is not news, and it is the
    // one case told apart by name rather than by the comment above it claiming
    // it is. Everything else is a branch that decided not to act, which this
    // application has now shipped three of in silence: it says so once, in the
    // live region, and leaves the pane showing the last thing that rendered —
    // except on the first open, where the last thing that rendered is nothing
    // and an empty pane beside a document full of text reads as a document that
    // renders to nothing. `previewShown` is deliberately not moved, so the next
    // keystroke asks again rather than the pane being stuck on this text for
    // ever.
    if (error.name === 'AbortError') return;
    announce('the preview could not be rendered — ' + error.message);
    if (previewShown === null) {
      VIEW_PANE.textContent = 'The preview could not be rendered. The document is unchanged.';
    }
    return;
  }
  previewShown = want;
  // `innerHTML` and nothing around it. The plan this was built from says a naive
  // replace scrolls the pane to the top on every keystroke and that the offset
  // has to be saved and put back; measured in Chrome, that is not true — a
  // scroller keeps its offset across a wholesale replacement of its contents as
  // long as the new contents are still tall enough to hold it, with content of
  // the same height and of a different one. The save and the restore were
  // written, and then deleted rather than left in: three lines that look like a
  // guarantee and change nothing are worse than the absence of them, because the
  // next person reads them as the reason it works.
  //
  // What does move the pane is text getting SHORTER than the offset, and no
  // amount of saving fixes that — there is nowhere to put it back to.
  VIEW_PANE.innerHTML = html;
  // The link a card was opened from may be gone or point somewhere else now, and
  // a redraw is not a pointer leaving it, so nothing else would say so. The
  // table's redraw does the same.
  hideCardNow();
  previewPoints = null;
  // After the content, because the room is padding on the same box and a
  // `scrollHeight` measured before it is the old document's.
  fitPreviewTail();
}

// --- the two panes, scrolled together ---------------------------------------
//
// Both sides of the split are a list of (source line, pixel top), so both
// directions are one interpolation read the other way round. The rendered side
// gets its lines from `data-startline`, which the renderer stamps on every
// block that begins a source line — list items and table rows included — from
// markdown-it's own token map; the source side gets its
// pixels from `lineTops`, which measures rather than assuming that one line is
// one row — in a pane half a window wide most lines wrap, and `scrollTop /
// lineHeight` is only right for a document in which none of them do.
let sourcePoints = null;
let previewPoints = null;

// **How far each side may scroll past its last line**, in pixels, and it is the
// source side's number for both. Ace keeps a screenful less a line below the
// document (`scrollPastEnd: 1`, `editor.py`) so that the last line can reach the
// top of the box; the rendered side has no such notion and stops with its last
// block against its own foot. Left alone, that is a screenful of source scroll
// mapped onto no preview scroll at all — the preview pinned at the bottom while
// the editor goes on moving, which is what jcanton reported on 2026-09-18.
//
// So the pane is given the same room as padding, and both maps are extended
// through it. The empty space on one side maps to the empty space on the other,
// which is the only honest thing it can map to: there is no document down there.
function pastEnd() {
  return SURFACE.pastEnd ? SURFACE.pastEnd() : 0;
}

// The room, made in the pane as an empty block after the document rather than as
// padding on the pane itself.
//
// **Padding was the first answer and it was wrong**: the pane is sized by the
// layout and `padding-bottom` is outside that size, so 433px of room turned a
// 455px box into an 888px one that overflowed the split it is half of — and
// `clientHeight`, which INCLUDES padding, then reported the new number back to
// the function that had just set it, so each measurement grew by its own answer.
// A child adds to `scrollHeight` and to nothing else, which is exactly the one
// thing wanted here.
function fitPreviewTail() {
  const room = VIEW !== 'both' ? 0 : pastEnd();
  let tail = VIEW_PANE.querySelector(':scope > .previewtail');
  if (!room) {
    if (tail) { tail.remove(); previewPoints = null; }
    return;
  }
  if (!tail) {
    tail = document.createElement('div');
    tail.className = 'previewtail';
    // Not a paragraph, not content, and nothing a screen reader should find: it
    // is the same empty viewport Ace makes below its last line, and the gutter
    // there numbers none of it either.
    tail.setAttribute('aria-hidden', 'true');
    VIEW_PANE.append(tail);
  }
  const want = room + 'px';
  if (tail.style.height === want) return;
  tail.style.height = want;
  previewPoints = null;
}

function sourceMap() {
  if (!sourcePoints) {
    const tops = SURFACE.lineCoords();
    sourcePoints = tops.map((top, at) => ({line: at + 1, top}));
    // The foot of the document, then the foot of the empty space under it. Two
    // points and not one: without the first, the last real line and the bottom
    // of a screenful of nothing are the same interval and every line near the
    // end of a document interpolates across it.
    const last = sourcePoints.length;
    const foot = (tops.length ? tops[tops.length - 1] : 0)
      + (SURFACE.lineHeight ? SURFACE.lineHeight() : 0);
    sourcePoints.push({line: last + 1, top: foot});
    if (pastEnd()) sourcePoints.push({line: last + 2, top: foot + pastEnd()});
  }
  return sourcePoints;
}

function previewMap() {
  if (!previewPoints) {
    // A point at the top, because the first block of a document need not start
    // on line 1 and without it every line above it interpolates off the end.
    previewPoints = [{line: 1, top: 0}];
    // Measured against the SCROLLER, and that is the whole of the accuracy on
    // this side. `offsetTop` is a distance from whatever happens to be
    // positioned, and nothing positions the pane — the offset parent is the
    // article, so every block reported its distance from the top of the ARTICLE
    // while the two synthetic points above and below it, and the `scrollTop`
    // this map is read against, were in the pane's own scroll space. Measured
    // in Chrome at 1400x900 in the full-page era: a constant 283.625px out, the
    // pane's own top inside the article, on a pane 458px tall — the rendered
    // side sat a third of a screen past the heading the source side was
    // showing. Adding `position: relative` to the pane would also have worked
    // and would have left the number silently depending on a positioning rule
    // staying put; this arithmetic asks the question that is actually being
    // asked.
    blockPoints(VIEW_PANE, VIEW_PANE, previewPoints);
    // The foot of the rendered document, and then the foot of the room below it
    // — the same two points the source side ends with, so the two empty spaces
    // map onto each other rather than onto the last paragraph.
    //
    // Numbered by the SOURCE's last line and not by the last block's first one.
    // A last block that spans lines, a code block say, otherwise ended the map
    // one line after it began: the block was squeezed into one line and the
    // room below into the next, so one line of editor scroll threw the whole
    // document out of the pane (jcanton, 2026-12-02).
    const room = VIEW === 'both' ? pastEnd() : 0;
    const last = Math.max(sourceMap().length - (pastEnd() ? 2 : 1),
      previewPoints[previewPoints.length - 1].line);
    previewPoints.push({line: last + 1, top: VIEW_PANE.scrollHeight - room});
    if (room) previewPoints.push({line: last + 2, top: VIEW_PANE.scrollHeight});
  }
  return previewPoints;
}

// The rendered blocks of `blocks` as points of the map, in the scroll space of
// `scroller` and appended to `points`. Measured against the scroller, for the
// reason `previewMap` gives: an offset is a distance from whatever happens to be
// positioned. Later in the source AND no higher on the screen, because the points
// are nested now and a nested block need not be drawn where its line suggests:
// one inside something collapsed measures 0, and a map whose tops go back up is
// a map `lineOfPixel` walks off the wrong end of.
function blockPoints(blocks, scroller, points) {
  const zero = scrollZero(scroller);
  for (const block of blocks.querySelectorAll('[data-startline]')) {
    const line = Number(block.dataset.startline);
    const top = block.getBoundingClientRect().top - zero;
    const last = points[points.length - 1];
    if (line > last.line && top >= last.top) points.push({line, top});
  }
  return points;
}

// Where the top of `scroller`'s content is on the screen. The page's own scroller
// moves its box as it scrolls, where a pane's box stays put.
function scrollZero(scroller) {
  return scroller === document.scrollingElement
    ? -scroller.scrollTop : scroller.getBoundingClientRect().top - scroller.scrollTop;
}

// What scrolls the reading view, which is not `VIEW_PANE`: that is the preview
// beside the editor, and it is hidden while reading because the server already
// drew the document into `LANDING`. Side by side with the facts it is `.main`,
// stacked it is `.panes` or `.pagefill` (`styles.py`), so it is asked of the page
// rather than named: the nearest box above the document that really scrolls.
function readingPane() {
  for (let box = LANDING && LANDING.parentElement; box; box = box.parentElement) {
    if (box.scrollHeight > box.clientHeight
        && /auto|scroll/.test(getComputedStyle(box).overflowY)) return box;
  }
  return document.scrollingElement || document.documentElement;
}

// The reading view's map, by the lines the server stamped on it. It starts where
// the document does, under the panels drawn above it, so a reader scrolled
// among those is on line 1 and is put back at the top.
function readingMap() {
  const pane = readingPane();
  const top = LANDING.getBoundingClientRect().top - scrollZero(pane);
  return blockPoints(LANDING, pane, [{line: 1, top}]);
}

function pixelOfLine(points, line) {
  let at = 0;
  while (at + 1 < points.length && points[at + 1].line <= line) at++;
  const here = points[at];
  const next = points[at + 1];
  if (!next) return here.top;
  const span = next.line - here.line;
  return here.top + (next.top - here.top) * (span ? (line - here.line) / span : 0);
}

function lineOfPixel(points, top) {
  let at = 0;
  while (at + 1 < points.length && points[at + 1].top <= top) at++;
  const here = points[at];
  const next = points[at + 1];
  if (!next) return here.line;
  const span = next.top - here.top;
  return here.line + (next.line - here.line) * (span ? (top - here.top) / span : 0);
}

// Whoever is scrolling drives, and the pane being driven does not drive back:
// setting the other pane's `scrollTop` fires its scroll event, and answering
// that would move this one again. So each side remembers where it last PUT the
// other, and a scroll event that finds the pane exactly there is the echo of
// that write and is not answered. Every other one is a person.
//
// It was a flag each way, cleared on a 50ms timer, and a wheel defeated it:
// steps arrive every frame, the timer armed by one step cleared the flag while
// the echo of a later step was still on its way, the echo was taken for the
// reader scrolling the preview, and that set the other flag — so for 50ms the
// editor's own steps were ignored. The last steps of every gesture were dropped
// and the preview stopped a few lines short of the editor, behind in whichever
// direction it was going. jcanton, 2026-11-27, with screenshots: the preview
// 45px and 120px ahead of an editor scrolled up. Measured in Chrome before
// this, scrolling in 37px steps to line 67 left the preview at line 62.8.
//
// A position is a better witness than a clock for a second reason: a frame
// never comes in a tab nobody is looking at, and no timer is needed at all.
let paneSetTo = null;
let sourceSetTo = null;

// Where the two panes were last left level: the source line at the anchor and
// how far down the box the anchor was. A re-wrap keeps the box's offset in
// pixels and moves every line under it, so this is the only record of what the
// reader was looking at once the rows have moved. Forgotten when the box is
// scrolled outside the split, where there is nothing to hold level.
let levelled = null;

// Whether the rows the source map is made of have been measured. Ace signals
// `resize` while it is still laying itself out on load, before it knows its
// line height, and a map taken then is every line at zero: a line read off it
// and "put back" by the next `resize` opened a record 320 lines down with the
// caret on line 1. The same wait `onLaidOut` makes for the reload's return.
function measured() {
  return !SURFACE.lineHeight || SURFACE.lineHeight() > 0;
}

// Where on the screen the two panes are held level: the caret's line, so that
// the preview shows the line being written, and when the caret is scrolled out
// of the editor, the edge it left by. Clamped rather than falling back to the
// top, so the anchor moves continuously as the caret leaves the box and the
// preview never jumps.
//
// Read off the pane that is driving and never off the one about to be moved.
// The preview's side once asked the editor where the caret was and then moved
// the editor, which moved the caret. Where the source is k times taller than
// the rendered side, a run of long links say, each step corrected the last by
// a factor of 1 - k: past k = 1 the editor swung back and forth under a preview
// scrolled smoothly, and past k = 2 every swing was wider than the one before
// (jcanton, 2026-12-10, with a screen recording).
function caretLine() {
  const text = SURFACE.text();
  const from = SURFACE.caret().from;
  let line = 0;
  for (let at = text.indexOf('\n'); at !== -1 && at < from; at = text.indexOf('\n', at + 1)) {
    line++;
  }
  return line;
}

function clamped(y) {
  const height = SURFACE.lineHeight ? SURFACE.lineHeight() : 0;
  const room = Math.max(0, SURFACE.el.clientHeight - height);
  return Math.min(Math.max(y, 0), room);
}

function anchor() {
  const tops = sourceMap();
  const line = caretLine();
  return clamped((tops[line] ? tops[line].top : 0) - SURFACE.scrolled());
}

// The same height, found where the preview draws the caret's line
function previewAnchor() {
  return clamped(pixelOfLine(previewMap(), caretLine() + 1) - VIEW_PANE.scrollTop);
}

// The preview put level with the editor, whoever asked
function follow() {
  fitPreviewTail();
  const at = anchor();
  const line = lineOfPixel(sourceMap(), SURFACE.scrolled() + at);
  VIEW_PANE.scrollTop = pixelOfLine(previewMap(), line) - at;
  paneSetTo = VIEW_PANE.scrollTop;
  levelled = measured() ? {line, at} : null;
}

function syncFromSource() {
  if (VIEW !== 'both') { levelled = null; return; }
  const at = SURFACE.scrolled();
  // Within a pixel, because a scroller rounds what it is given to its own
  // device pixels, and Ace to whole ones
  if (sourceSetTo !== null && Math.abs(at - sourceSetTo) < 1) return;
  sourceSetTo = null;
  // Measured here and not only when the view changes, because the number is the
  // editor's own box height and Ace re-sizes itself on its own schedule —
  // `editor.resize()` fires no `resize` event on the window, and the split view
  // is opened before the editor inside it has been laid out. The write is
  // guarded by equality, so the ordinary scroll touches nothing.
  follow();
}

function syncFromPreview() {
  if (VIEW !== 'both') return;
  const at = VIEW_PANE.scrollTop;
  if (paneSetTo !== null && Math.abs(at - paneSetTo) < 1) return;
  paneSetTo = null;
  fitPreviewTail();
  // Written down BEFORE the write as well as after it: Ace reports
  // `changeScrollTop` from inside `setScrollTop`, so its echo arrives before
  // this function has returned, and a textarea's arrives as an event later on.
  const level = previewAnchor();
  const line = lineOfPixel(previewMap(), at + level);
  const want = pixelOfLine(sourceMap(), line) - level;
  sourceSetTo = want;
  SURFACE.scrollTo(want);
  sourceSetTo = SURFACE.scrolled();
  levelled = measured() ? {line, at: level} : null;
}

// The editor re-wrapped: the comments panel opened or shut, the join or the
// width grip moved, the window changed. Both maps were thrown away on the way
// here, and that was all that happened — so the box kept its offset in pixels
// while its lines moved under it, and the preview kept its own. Opening the
// panel moved the caret's line 1,600px down an editor 1,000px tall, and closing
// it again after a scroll left the preview a screen behind the source
// (jcanton, 2026-12-10, with screenshots).
//
// So the line that was at the anchor is put back where it was on the screen,
// and the preview is levelled with it. That record is forgotten when the box is
// scrolled in Write alone, so a reader who scrolled there and came back is
// followed from where they are. The box's own offset cannot be the witness,
// because a re-wrap moves it too: a wider box is a shorter document, and
// closing the panel clamped the box 294px up before anything here had run.
function relevel() {
  sourcePoints = null;
  previewPoints = null;
  if (VIEW !== 'both') return;
  fitPreviewTail();
  if (levelled && measured()) {
    const want = pixelOfLine(sourceMap(), levelled.line) - levelled.at;
    sourceSetTo = want;
    SURFACE.scrollTo(want);
    sourceSetTo = SURFACE.scrolled();
  }
  follow();
}

// A card's quote pressed in Write and preview: the caret put on the quote in
// the draft and its line at the card's height `y` on screen (centred without
// one), and the preview levelled with it.
// The caret because it is what `follow` holds the two panes level by; a pane
// scrolled on its own would be answered level with a caret somewhere else.
// Looked for from the line the preview found it on, so an earlier copy of the
// same words is not the one shown.
window.showDraftLine = (line, quote, y) => {
  const text = SURFACE.text();
  let from = 0;
  for (let n = 1; n < line; n++) {
    const next = text.indexOf('\n', from);
    if (next === -1) break;
    from = next + 1;
  }
  const at = quote ? text.indexOf(quote, from) : -1;
  if (at !== -1) from = at;
  SURFACE.setCaret(from);
  const point = sourceMap()[text.slice(0, from).split('\n').length - 1];
  const height = y === undefined ? SURFACE.el.clientHeight / 2
    : clamped(y - SURFACE.el.getBoundingClientRect().top);
  if (point) SURFACE.scrollTo(Math.max(0, point.top - height));
  follow();
};

// Through the surface and not through the box: a `<textarea>` scrolls itself and
// fires `scroll`, Ace scrolls an inner element and reports `changeScrollTop` on
// its session, and this listener was the last of the four places that reached
// past the boundary for `el.scrollTop`.
SURFACE.onScroll(syncFromSource);
VIEW_PANE.addEventListener('scroll', syncFromPreview);
SURFACE.onInput(() => { sourcePoints = null; refreshPreview(); });
// A caret that moves with the box standing still, an arrow key or a click,
// still moves the anchor, and the preview with it.
SURFACE.onCaret(() => { if (VIEW === 'both') follow(); });
SURFACE.onReflow(relevel);
// Both maps are in pixels and every pixel here is a function of the width — and
// the room under the preview is a function of the height, so it is measured
// again here too.
addEventListener('resize', () => {
  sourcePoints = null;
  previewPoints = null;
  fitPreviewTail();
});
// And when the shell re-measures the box the editor fills, which is its own
// event and does not go through `resize`.
addEventListener('openproj:room', fitPreviewTail);
// Both maps again, on anything that moves the box or changes the text under it
// without an `input` event — a view change, the gutter's column, the width
// handle, somebody else's keystroke. The same event the seat layer and the
// gutter are woken by, for the same reason: every number in both lists is a
// pixel, and all four of those change pixels.
//
// The rendered side matters as much as the source side and was being thrown away
// only on a window resize: going from the split to preview-only doubles the
// pane's width and rewraps every block in it, so the map the sync reads was
// measured in a pane half that wide.
//
// **And no preview is asked for here**, which is the line that is deliberately
// absent. The rendered document is a function of the text and the title and of
// nothing about the box, so a render on a view change is a round trip for a
// document the server has already been sent — measured, one extra per view
// opened, arriving on top of the one `showView` asks for itself.
addEventListener('openproj:editing', () => {
  sourcePoints = null;
  previewPoints = null;
});

// --- how a view is asked for ------------------------------------------------

// Chosen, as against merely shown. The preference records what a person picked,
// and only `chooseView` writes it: `showView` is also what the load branch, the
// Escape hatch and the session listener call, and a preference written there
// would record arrivals nobody chose.
function chooseView(mode) {
  showView(mode);
  // Only a session mode is a preference. `EDITOR.mode` answers one question —
  // which view a session opens in — and leaving a session is not an answer to
  // it: recording the exit would take the split away from somebody who edits,
  // lands back on the page, and edits again.
  if (mode === 'edit' || mode === 'both') rememberEditor({mode});
  // Any of the three is an answer to where the next record opens, the read view
  // included. Not on the create form, whose way out is `null`.
  if (VIEWS.includes(mode)) rememberEditor({lands: mode});
}

for (const name of VIEWS) {
  // Pressing the pressed segment is how you come back out with a pointer — to
  // the landing where the page has one, to the old surface-off state on the
  // create form, which has no landing to come back to.
  document.getElementById(VIEW_IDS[name]).onclick =
    () => chooseView(VIEW === name ? GROUND : name);
}

addEventListener('keydown', event => {
  // Ctrl+Shift and a digit, and both halves of that are a correction.
  //
  // **Not Cmd**, because the page already claims ⌘S, and ⌘B ⌘I ⌘⇧X ⌘2 ⌘E ⌘⇧E ⌘.
  // ⌘8 ⌘7 ⌘⇧L ⌘K through `attachEditing`. That much was right the first time.
  //
  // **Not Ctrl+Alt either**, which is what it was and what cannot stay. Ctrl+Alt
  // IS AltGr: Chrome on Windows delivers the AltGr key as `ctrlKey` and `altKey`
  // together, and on the Swiss-German layout that half this team types on — the
  // mix `FORMATS` names by hand two hundred lines up — AltGr+E is the euro sign.
  // Verified in Chrome: an AltGr+E keydown opened the split view and
  // `preventDefault`ed the euro, so the chord ate a character people type. A
  // guard on `getModifierState('AltGraph')` would tell the two apart on the
  // engines that set it, and it would leave the binding resting on a modifier
  // state that not every layout, engine and remote-desktop stack reports — for a
  // shortcut, on a key somebody types. Moving off Alt entirely costs nothing and
  // asks nobody to trust that report: this chord carries no Alt, so an AltGr
  // keystroke cannot match it however it is reported. `!event.altKey` is what
  // says so, and it is the whole of the AltGr answer.
  //
  // **Digits, not letters**, because Ctrl+Shift+B is Chrome's bookmarks bar on
  // Windows and Linux and Ctrl+Shift+V is paste-as-plain-text in the box below.
  // Ctrl+Shift+1/2/3 is unclaimed on all three platforms, and one-two-three for
  // write / split / preview is the order the segments are drawn in.
  //
  // Matched on `event.code`, and that is not a preference either: shift-1 on a
  // US layout is `!`, on a Swiss-German layout it is `+`, and a binding read off
  // `key` here is one that could never once fire — the trap the shifted marks
  // fell into when ⌘⇧8 was tried and shift-8 turned out to be `*`.
  if (!event.ctrlKey || !event.shiftKey || event.altKey || event.metaKey) return;
  // The digits are the registry's (`render/keys.py`), read as `event.code`
  const mode = {
    [KEY_BY_ID.get('view-write').keys[0].split('+').pop()]: 'edit',
    [KEY_BY_ID.get('view-both').keys[0].split('+').pop()]: 'both',
    [KEY_BY_ID.get('view-preview').keys[0].split('+').pop()]: 'view',
  }[event.code];
  if (!mode) return;
  event.preventDefault();
  chooseView(VIEW === mode ? GROUND : mode);
});

// Escape, arbitrated: see the block in `attachEditing` that dispatches this.
// Answered here only when there is a session view to leave, so on the landing
// — and on the create form's ordinary page — the hatch that gives Tab back
// opens on the first press. Leaving lands on `GROUND`: on a record page that
// is the sessionless landing, so Escape ends the session — and ends it without
// discarding anything, which every door out of a session now does. Putting a
// record back is `resetEdits`, a button that says so and does nothing else.
//
// **On the surface's element, and it was on `BODY`.** `attachEditing` dispatches
// this on `surface.el`, which is `BODY` only for the plain box. On Ace — what
// nearly everybody writes in — it is the host `div` beside the hidden textarea, an
// event dispatched on one sibling never reaches the other, and so Escape in Ace
// opened the Tab hatch and never left the view. Measured in Chrome on 2026-09-25,
// both surfaces, one press each: the plain box landed on `view`, Ace stayed in
// `edit` saying "Press Tab to leave the document".
//
// Full page is the first thing Escape leaves, ahead of the view it is a size of:
// one press gives the page back, a second ends the session, and neither discards
// anything.
//
// **Not under vim, which owns Escape.** Vim's insert mode takes the key before
// this is ever dispatched, but its normal mode does not, and Escape in normal mode
// is what a vim hand presses without thinking — to cancel a half-typed command, or
// just to be sure. Moving the listener off `BODY` made each of those presses end
// the session: `test_a_vim_yank_reaches_the_system_clipboard` presses Escape to
// reach normal mode and found itself on the read view, yanking nothing. So a
// keymap of its own claims the key outright, and the page leaves full page and the
// session by its buttons. That is exactly what vim on Ace had before, when the
// listener was deaf to it.
SURFACE.el.addEventListener('openproj:escaped', event => {
  if (SURFACE.setKeymap && EDITOR.keymap !== 'default') return;
  if (VIEW_ARTICLE.classList.contains('whole-page')) {
    event.preventDefault();
    wholePage(false);
    reshaped();
    return;
  }
  if (VIEW === GROUND) return;
  event.preventDefault();
  showView(GROUND);
});

// `?edit`, `?both`, `?view`, read once at load. Flags and not values: the
// address bar in the observed note reads `?both=`, so `has` is the question and
// `get` — which answers the empty string — would read as false. Off the search
// and not the hash, which this page's router already owns and uses to say which
// record you are looking at.
const VIEW_ASKED = new URLSearchParams(location.search);
const VIEW_LINKED = VIEWS.find(name => VIEW_ASKED.has(name)) || null;

// --- the view a reload comes back into ---------------------------------------
//
// **Save does not reload any more** — see `STALE` below — and this is what is
// left of the machinery that carried a session across the reload it used to
// end in: the shell's "the plan changed — reload" link still reloads a page
// somebody may be writing in, and it comes back into the view and onto the line
// it left from by the same two keys. jcanton, 2026-08-25, when it was Save's:
// "currently clicking save in the editor exits edit mode and sends you back to
// preview, let's change that and stay in whatever mode the user is in (edit or
// side-by-side)".
//
// **A one-shot handed across the reload, not the stored preference.**
// `EDITOR.lands` is this browser's, shared by every tab. This says something
// narrower and true of exactly one page load: the page before this one was in a
// session, in this tab, and it reloaded itself, so it wins over the preference
// and comes back at the same line.
//
// **In `forThisTab` and not in `remembered`.** The reload is this tab's; a save
// here must not open an editor in the other tab that happens to load a record
// next.
const RESUMED = 'openproj:resumed';

// And where in the document it was, which is the second half of "stay where you
// are". jcanton, 2026-09-18: "for some reason clicking save on editing a record
// resets the scroll to the top line of the editor box (while I'd prefer if it
// didn't)". The reason was that Save reloaded, and a reload is a new document
// with a new editor in it, scrolled where a new editor starts. Save no longer
// does; the reload link beside the plan-changed banner still does.
//
// **A line number and not a pixel.** The page comes back at the same width today
// and need not: a window resized between the press and the paint, a different
// indent preference, a body the merge rewrote — each moves the pixel and none of
// them moves the line somebody was reading.
const RESUMED_AT = 'openproj:resumed-at';

// And where the caret was, and whether the editor had the keyboard. jcanton,
// 2026-12-10: "a page reload while the cursor is in the editor (in edit or
// side-by-side modes) re-scrolls the view and puts the cursor back where it
// was". A UTF-16 index into the text, the unit every surface counts in, and the
// text is the same on both sides of the reload: the draft written on the way
// out, or what is committed when there was nothing unsaved.
const RESUMED_CARET = 'openproj:resumed-caret';

// Which record a session was left from, written only by `pagehide`. Every other
// writer hands the session across a reload it starts itself. `pagehide` fires
// on EVERY way out — a link to another record, a closed tab, Back — and a
// session left that way must not open the next record in an editor at the line
// this one was on. So what `pagehide` wrote counts only on a reload of the same
// path. The shell's reload link is `href=""`, which the browser reports as a
// navigation and not a reload, which is why the check is not made of the other
// writers too.
const RESUMED_FOR = 'openproj:resumed-for';
const LEFT_FROM = forThisTab.get(RESUMED_FOR, '');
forThisTab.forget(RESUMED_FOR);
const RESUMES = (() => {
  const left = LEFT_FROM;
  if (!left) return true;
  let reloaded = true;
  try {
    const [arrival] = performance.getEntriesByType('navigation');
    if (arrival) reloaded = arrival.type === 'reload';
  } catch (error) { /* no timeline: the path is the whole of the check */ }
  return reloaded && left === location.pathname;
})();

// Read once and forgotten, before the branch rather than inside it: a link wins
// the argument below, and a one-shot that survives losing it fires on the next
// page this tab opens instead.
const RESUMING = (() => {
  const held = forThisTab.get(RESUMED);
  forThisTab.forget(RESUMED);
  if (!RESUMES) return null;
  // The two session views, and `view` from `freshen`: a page with a draft in
  // it opens a session on load, and one that was left for the read view goes
  // back to it with the draft still in the box. Anything else is a hand-edited
  // entry.
  return held === 'edit' || held === 'both' || held === 'view' ? held : null;
})();

// Read and forgotten in the same breath, for the reason above it: a one-shot
// that survives losing the argument fires on the next page this tab opens.
const RESUMING_AT = (() => {
  const held = Number(forThisTab.get(RESUMED_AT));
  forThisTab.forget(RESUMED_AT);
  return RESUMES && Number.isFinite(held) && held > 1 ? held : 0;
})();
const RESUMING_CARET = (() => {
  const held = forThisTab.map(RESUMED_CARET);
  forThisTab.forget(RESUMED_CARET);
  return RESUMES && Number.isInteger(held.at) && held.at >= 0 ? held : null;
})();

// Called by the shell's reload link immediately before the reload, and by
// nothing else. Declared here, beside the key and the branch that reads it, so
// the two halves of this cannot drift; the script that calls it runs earlier on
// the page and later in time.
//
// The create form is deliberately not a caller. Its Save navigates to a record
// that did not exist a moment ago rather than reloading the page you were on,
// and landing on it in the read view is how you check what you just made.
//
// **And the reading view, where it used to return.** It scrolls inside a pane
// (`readingPane`), which a browser does not put back across a reload, so the
// banner's reload sent a reader to the top of the document they were halfway
// down (jcanton, 2026-12-11). `into` is the view to come back in, and only
// `freshen` names one: it leaves a session for the reading view.
function keepView(into = VIEW) {
  if (into === 'view' && LANDING) {
    forThisTab.set(RESUMED, 'view');
    forThisTab.set(RESUMED_AT, String(Math.round(topLine())));
    return;
  }
  if (into !== 'edit' && into !== 'both') return;
  forThisTab.set(RESUMED, into);
  forThisTab.set(RESUMED_AT, String(Math.round(topLine())));
  forThisTab.set(RESUMED_CARET, JSON.stringify({
    at: SURFACE.caret().from,
    focused: SURFACE.el.contains(document.activeElement),
  }));
}

// The top line showing in whichever view is on screen. In a session, through the
// same map the split view scrolls by — so a wrapped line counts as the one line it
// is rather than as the three rows it draws; reading, through the blocks the
// server stamped with their lines. Source lines on both sides, so a session left
// for the reading view lands on the line it was on.
function topLine() {
  if (VIEW === 'edit' || VIEW === 'both') return lineOfPixel(sourceMap(), SURFACE.scrolled());
  return lineOfPixel(readingMap(), readingPane().scrollTop);
}

// Any reload, and not only the ones this page starts: Cmd-R in the middle of a
// sentence comes back in the same view, on the same line, with the caret where
// it was. Not over a one-shot something on this page has already written for
// this unload: `freshen` writes "land on the read view" and reloads while `VIEW`
// still names the session it is leaving, and writing the session here would
// reload straight back into the editor.
//
// The reading view too (jcanton, 2026-12-14): it scrolls inside a pane, which a
// browser does not put back, so Cmd-R there landed at the top while the
// banner's reload kept the line. `keepView` writes nothing on the create form.
addEventListener('pagehide', () => {
  if (forThisTab.get(RESUMED, '')) return;
  if (VIEW !== 'edit' && VIEW !== 'both' && VIEW !== 'view') return;
  keepView();
  forThisTab.set(RESUMED_FOR, location.pathname);
});

// --- a save that lands where you are -----------------------------------------
//
// jcanton, 2026-09-24: "`:w` with vim keys works and saves the record, however
// it also removes the cursor from the editor and reloads the page, effectively
// interrupting editing." Both save paths ended in `location.reload()`, and
// `keepView` above carried the view and the top line across it — but not the
// caret, not the focus, not vim's mode and not the undo history, which is a
// reload's to throw away and nobody's to carry. A save is a statement about the
// document and never about whether you are finished writing it.
//
// So a save moves the page's own idea of what is committed — the base, the
// body, the fields — and leaves the editor alone. That is what the room has
// always done for every member who did NOT press the button; the tab that did
// is now one more of them.
//
// **What it costs is the read view, and it is paid when you leave.** The
// document under the box and the facts beside it (Scheduled, Blocks) are the
// server's rendering of the commit this page loaded at, which is the reason the
// reload was there at all (jcanton, 2026-08-20: "it shows the un-edited text
// until I refresh"). They are not on screen while a session is open, so
// `freshen` brings them up to date on the way out rather than on every save.
let STALE = false;

// A save has moved what is committed, from this tab or from the room. The read
// view is not on screen, but it is not only for reading: the comments panel
// compares words selected in the preview with it to tell saved words from
// unsaved ones, and anchors a new thread against the commit it was drawn at.
// Left behind, every word a save had touched was refused as "not saved yet",
// and a new thread would have been anchored against a body without its words,
// until leaving the editor reloaded the page (jcanton, 2026-12-10). The review's
// own request redraws the panel and the read view, and moves its head; the
// facts still wait for `freshen`.
//
// Not `behind`, which it was for one probe: the shell declares a `behind`, every
// page is one global scope, and the later declaration replaced this one
// without a word.
//
// Only when the body moved. A save of fields alone leaves the document the
// review is drawn on exactly as it was, and asking costs a request on every
// press of the status hill.
function readViewBehind(body) {
  STALE = true;
  if (body && window.refreshReview) window.refreshReview();
}

// The read view, brought up to the last save before anybody reads it — by a
// reload, because it is the only thing that redraws all of it: the facts, the
// title, the Progress section, and the diagrams, whose loader runs once at load.
// True when the page is going away.
//
// **What is unsaved decides whether it may.** A changed FIELD cannot cross a
// reload — a draft is the body and nothing else — so with one in the form there
// is no reload, and the page says why the text under the box is older than the
// save. Nor with an unsaved body in a LIVE ROOM: that text is the room's, as
// much somebody else's typing as this tab's, and reloading would bring it back
// as this tab's "restored draft". The room commits it — its quiet window, or the
// last member out, which leaving this session makes this tab — and the next
// load of the page shows it. Out of a room an unsaved body is this tab's, and it goes
// across as a draft written now rather than on the draft timer's next tick, with
// a one-shot landing the reload on the read view: a restored draft otherwise
// opens a session, and a reload would put somebody who asked to read straight
// back into the editor. Where this browser keeps no drafts there is no reload.
function freshen() {
  // The create form has no read view and never reaches the flag.
  if (!LANDING || !STALE) return false;
  let fields = true;
  // A number typed as a word throws in `read`, and that is unsaved too.
  try { fields = Object.keys(changed()).length > 0; } catch (error) { fields = true; }
  if (fields) return stillBehind();
  if (SURFACE.text() !== ORIGINAL_BODY) {
    if (COEDIT.live()) return stillBehind();
    writeDraft();
    if (!draftWritten) return stillBehind();
  }
  // Onto the read view, and onto the line on screen as the reload is asked for.
  // Always the read view, and not only over a draft: the preference a page opens
  // in may be a session, and this reload is somebody asking to read.
  keepView('view');
  STALE = false;
  // And out of the address, the flag that opened this session: `?edit` and
  // `?both` beat any one-shot on load, and a reload keeps the query string, so
  // leaving would reload straight back into the editor.
  try {
    const flags = new URLSearchParams(location.search);
    for (const name of VIEWS) flags.delete(name);
    const query = flags.toString();
    history.replaceState(history.state, '', location.pathname + (query ? '?' + query : '')
                         + (location.hash || ''));
  } catch (error) { /* the reload still happens; it lands in the linked view */ }
  location.reload();
  return true;
}

function stillBehind() {
  announce('The page under the editor is from before the last save. It is redrawn '
           + 'once nothing in the editor is unsaved.');
  return false;
}

// And then the remembered one, which is the second half of the preference this
// stage carries. Two decisions in it, and both are arguments rather than
// defaults:
//
// **A link beats the preference.** Somebody handed `?view` was handed a way of
// looking at this particular document; a stored mode is only what this browser
// last chose for itself.
//
// **The preference is applied when the page loads.** It used not to be, on the
// argument that reading is the ordinary case, and every record then opened in
// preview however you had left the last one. jcanton, 2026-11-28: "going back to
// reading mode is just one click/shortcut away". Not on a phone, where a session
// is Write over the whole window and would cover every record anybody taps.
// Back onto the reading view at the line it was on, once the document has its
// height: after `load`, which waits for the pictures in it, and after the
// typeface, which rewraps every paragraph. Asked of the map at that moment and
// not before, because a map taken over a document still laying itself out puts
// the line wherever the unloaded pictures left it.
// A restored draft beats a reading view `pagehide` handed over: it is the one
// thing git cannot get back, and it opens a session. `freshen`'s does not, since
// that reload leaves the session for this view on purpose.
const DRAFT_FIRST = RESUMING === 'view' && !!LEFT_FROM
  && VIEW_ARTICLE.classList.contains('editing');

function landReading() {
  if (!RESUMING_AT) return;
  const land = () => readingPane().scrollTo(0, pixelOfLine(readingMap(), RESUMING_AT));
  const laid = () => (document.fonts ? document.fonts.ready : Promise.resolve()).then(land);
  if (document.readyState === 'complete') laid();
  else addEventListener('load', laid, {once: true});
}

if (VIEW_LINKED) {
  // `?view` is a sessionless read link: it lands on the page, not in a
  // session. `?edit` and `?both` are views OF a session and `showView` opens
  // the session they are views of — including for the editor switch, which
  // re-adds the flag when it reloads so the session survives the navigation.
  showView(VIEW_LINKED);
  // A reload keeps the query string, so Cmd-R on a `?view` link comes here.
  if (VIEW_LINKED === 'view' && RESUMING === 'view') landReading();
} else if (RESUMING === 'view' && !DRAFT_FIRST) {
  showView('view');
  landReading();
} else if (RESUMING && !DRAFT_FIRST) {
  // This tab reloaded itself out of a session a moment ago. It goes back into
  // the view it was in, which is the whole of what `keepView` above wrote down.
  showView(RESUMING);
  // And back to the line it was on, once the surface has laid itself out.
  // **After `showView`**, because the editor is laid out by it, and not on the
  // next frame: a map taken before Ace has measured its rows is every line at
  // zero, and a scroll made then is clamped back to the top by its next render.
  //
  // It waited for that by counting frames, up to 60, and then scrolled anyway
  // off a column of zeroes. On a busy machine 60 frames passed first and the page
  // came back at line 1 (CI read exactly that on 2026-11-24 and 11-25, and the
  // test then waiting longer could not help, because the page had already given
  // up). `onLaidOut` is the surface saying so, on Ace's own `afterRender`.
  //
  // The map is rebuilt for the landing and dropped again afterwards, because a
  // column of zeroes cached before it is the column every later sync would
  // scroll the preview by.
  //
  // The caret before the scroll, because putting it back scrolls it into view;
  // the line somebody was reading wins, and the caret is wherever that leaves
  // it. Clamped, because the room may hand this tab a shorter text than the one
  // the index was taken in.
  if (RESUMING_AT || RESUMING_CARET) {
    SURFACE.onLaidOut(() => {
      if (RESUMING_CARET) {
        SURFACE.setCaret(Math.min(RESUMING_CARET.at, SURFACE.text().length));
        if (RESUMING_CARET.focused) {
          const into = SURFACE.el.matches('textarea')
            ? SURFACE.el : SURFACE.el.querySelector('textarea');
          if (into) into.focus({preventScroll: true});
        }
      }
      sourcePoints = null;
      if (RESUMING_AT) SURFACE.scrollTo(pixelOfLine(sourceMap(), RESUMING_AT));
      sourcePoints = null;
      syncFromSource();
    });
  }
} else if (VIEW_ARTICLE.classList.contains('editing')) {
  // A session that existed before this script ran: a restored draft — the one
  // place where landing does not mean sessionless — or the create form, which
  // is always editing. It lands in the mode a session opens in.
  showView(EDITOR.mode);
} else {
  // The ordinary page IS a state now, with its segment pressed and the
  // switcher on it: the segments are the door into a session, and a door
  // drawn only inside the room it opens is not a door.
  showView(WRITE_PHONE.matches ? 'view' : EDITOR.lands);
}

// A session beginning or ending through any door this script did not open —
// the restored draft's `showEditing(true)` runs before this script, the view
// switcher and the room's save run after it. One listener on the one event that means "a
// session began or ended", rather than a copy at every call site: an invariant
// written four times is an invariant guarded three. `VIEW` is set before
// `showView` touches the session, which is what keeps this from looping.
addEventListener('openproj:session', event => {
  if (event.detail && VIEW === GROUND) showView(EDITOR.mode);
  if (!event.detail && VIEW !== GROUND) showView(GROUND);
});
</script>
""")


_DETAIL = """
{#- The index view is one of the views this page routes between, and it had no
    heading of its own — so with no hash in the URL the page was a list of links
    under nothing. Each `<article>` below carries its own `<h1>`, because each of
    them is a document and exactly one of them is ever displayed. -#}
{% if not single %}<div class="toc">
  <h1>Every record in this plan</h1>
  {% for group in groups %}
  <h2 class="tocgroup">{{ group.status|human }}
    <span class="tally">{{ group.records|length }}</span></h2>
  <ul>
    {% for e in group.records %}
    {#- The kind first, because it is the thing every row in this list has and
        the thing a reader is scanning for; a chip trailing the title arrived
        after the answer and moved with the title's length. The owner is gone
        from here: this index exists to get you to a record, and the owner is on
        the record, one click away, next to the four other fields you actually
        came for. -#}
    <li><span class="chip kind-{{ e.kind }}">{{ e.kind|human }}</span
      ><a href="{{ links.record }}{{ e.id }}">{{ e.title }}</a></li>
    {% endfor %}
  </ul>
  {% endfor %}
</div>{% endif %}
{% for e in records %}
<article {% if not creating %}id="{{ e.id }}" {% endif -%}
  class="record{% if creating %} editing{% endif %}">
  {#- Back to where you came from, and to the records list when nothing knows.
      It pointed at the table once — a list a note or an issue never appears on,
      so for two of the six kinds "back" led somewhere the record just read
      does not exist. Then it pointed at Records always, which is right for a
      reader who arrived from Records and wrong for the table, the graph, the
      timeline and a cycle: four views with a filter, a sort and a scroll
      position, and one link that threw all of it away.

      What is rendered is the destination for a page opened cold — a bookmark, a
      link in chat, a fresh tab — and the shell's script rewrites it when the tab
      it is in remembers a view. `class="origin"` is that script's hook.

      It leads the row of controls for anybody who has that row. jcanton,
      2026-12-10, asked for the vertical space above the editor back: six rows
      stood between the nav and the document, and this link was one of them on
      its own. A reader the server would refuse has no row of controls to join,
      so for them it keeps its line. -#}
  {%- set back_link %}<a class="origin" href="{{ links.records }}">← all records</a>{% endset %}
  {%- set in_toolrow = editable and may_write %}
  {% if not in_toolrow %}<p class="back">{{ back_link }}</p>{% endif %}
  {#- An edit kept in this browser while the network was away, sent later and
      refused because somebody changed the same places first: what clashed, and
      a side for each (design/offline.md). First on the page because it is the
      one thing on it waiting for the reader. Filled by `resolveKept`. -#}
  {% if editable and not creating %}<section id="resolve" class="resolve"
    aria-labelledby="resolve-head" hidden></section>{% endif %}
  {% if editable %}
  {#- The switcher is the way in: pressing Write or Write-and-preview opens
      the session it is a view of, so there is no Edit button beside it — two
      adjacent doors into one session are two controls nobody can tell apart.
      Delete is the other thing a writer may do to a record and it leaves the
      moment a session begins. The whole line is a writer's: a reader the
      server would refuse gets no door at all, which makes the read page the
      whole page for them instead of an editor whose every save is a 403.

      **The switcher comes FIRST and Delete after it**, which is the other half
      of jcanton's 2026-08-24 sentence: "I'd make the ←Table,
      edit/side-by-side/preview buttons and 'nothing saved yet' banner full
      width, so they stay left aligned like the nav and don't move anymore at
      all". Giving the header the page's width put the ROW at the nav's left
      edge, and the three segments he named by name were still 71px in from it
      and still moved — Delete left the bar the moment a session began and took
      the switcher's origin with it. Measured in Chrome at 1400x900 with Delete
      first: `#view-edit` at x=91 while reading and x=21 in both session views.
      Leaving from the END moves nothing after it, because there is nothing
      after it, so the segments sit at the nav's left edge in all three views.
      Delete goes second on its own merits as well: it is the destructive one,
      and the leading edge of a row is where a pointer arrives. It still stands
      beside the switcher on one line, which is what
      `test_delete_stands_beside_edit_and_wears_what_edit_wears` is about.

      The alternative was reserving Delete's slot with `visibility: hidden`, the
      way `article.record .editbar + .commitbar[hidden]` reserves the commit
      bar's band. It holds the switcher still but leaves it indented behind 71px
      of nothing, which answers half his sentence and contradicts the other
      half — he asked for those buttons level with the nav, not merely still. -#}
  {% if may_write %}
  {#- The slide, between the switcher and Delete and spaced away from both —
      jcanton, 2026-08-25: "edit/side-by-side/preview little space [slide] little
      space [delete]".

      **Deliberately NOT a fourth segment inside the switcher.** That control is
      a `role="group"` labelled "How the document is shown", and three adjacent
      segments in one bordered box say "three states of one thing". A slide is
      not a state of this document — it is a different document, built out of
      this one — so putting it in there would say something false about both.
      It is a link and not a button for the same reason Delete is a button and
      not a link: this one goes somewhere and that one does something.

      Absent while creating, because a record that does not exist yet is bet
      into no cycle and appears on no deck. -#}
  {#- Slide FIRST, then the three views, then Delete — jcanton, 2026-08-25: "move
      the slide play button/icon to the left of the trio with edit/side-by-side/
      preview? keep the small space between the play button and the trio."

      It reads better this way round and the reason is worth keeping: the row now
      goes from the thing furthest from the document (the slide it makes) to the
      document itself, and then to the one control that destroys it. Delete stays
      last on its own merits, which the comment below still gives. -#}
  {#- Drawings is NOT here. It was, between Slide and the switcher, on the
      argument that a menu listing what a body embeds is page chrome rather
      than a formatting mark — the same argument Slide is built on two comments
      up. jcanton, 2026-08-26: "the excalidraw button should not be up there
      where you put it: it should live next to the figure button just on top of
      the editor and not be visible in preview mode, just in the editing
      modes". So it is a `FORMATS` entry in `controls.py` now, drawn into
      `#marks` beside the image button, and this bar is back to Slide, the
      three views and Delete. -#}
  {#- One row, and the commit bar is the other half of it — jcanton, 2026-09-16:
      "move that bar above, in-line with the slide/edit/side-by-side/etc buttons,
      right of [delete], so we gain more vertical space".

      What it replaces is a band of blank page. The bar's box was reserved below
      this row with `visibility: hidden` so that starting a session did not move
      the heading (`article.record .editbar + .commitbar[hidden]`, his own
      2026-08-24 rule: "page elements should not move or appear/disappear when
      switching views"). That rule is kept and the band is not: a row that
      already exists costs nothing to reserve space in, and the reservation is
      now horizontal — to the right of Delete, where there was nothing.

      The wrapper is only drawn for somebody who may write, because the bar is
      the only other thing in it and a reader's is `display: none` throughout. -#}
  <div class="toolrow">
  <p class="editbar">{{ back_link }}{% if not creating %}{{ slidebar }}{% endif %}{{ viewbar }}{%
    if not creating %}
    <button type="button" class="delete">Delete</button>{% endif %}</p>
  {% endif %}
  {#- Save, Reset and the count of what is unsaved, directly under the button
      that started the editing rather than at the far end of the document —
      jcanton, 2026-08-20. The old argument for the foot was that a commit bar
      belongs where the thing being committed ends. What that actually decided
      was whether the control which begins an edit and the ones which commit or
      undo it were in one place, and they were not: Edit was here and the other
      two were a shaping document away.

      Still sticky, so it is still reachable from the bottom of a long record —
      but stuck to the TOP now, which is where it is. Hidden in the markup and
      revealed by `dirty()`, so it does not flash on every load before the script
      decides it had nothing to say.

      Except when creating, where the bar is visible from birth with a static
      sentence: the page IS the session, and a form whose only way to commit it
      appears later is a form with no way to commit it. Creating has no Delete
      and no Reset — the article never leaves edit mode and there is nothing
      stored to go back to or delete. -#}
  <div class="commitbar" id="commitbar"{% if not creating %} hidden{% endif %}>
    {% if creating %}
    <span id="unsaved">Nothing is written until you press Create</span>
    <button type="button" id="save" data-keys="save">Create</button>
    <span id="state" role="status"></span>
    {% else %}
    <span id="unsaved">Nothing to save</span>
    {#- Ask 7's receipt, beside the count of what is unsaved because that is the
        sentence it qualifies: a draft is what is holding the writing that has
        not been committed, and "3 unsaved changes" with nothing beside it reads
        as work that is nowhere. Empty until something has actually been
        written — an autosave that says "saved" before it has saved anything is
        the worst thing in this row. -#}
    <span id="draftsaved" class="hint"></span>
    <button type="button" id="save" data-keys="save" hidden>Save</button>
    {#- **Reset, and it was Cancel until 2026-08-25.** jcanton: "the 'Cancel'
        button exits editing and goes to preview, even if there's no edit to
        cancel. maybe we should change its function: call it 'reset' and it
        undoes unsaved changes but doesn't change view to preview?"

        Cancel named an ending and did two things: it put the fields back AND it
        left the session, so the only control that undoes an edit was also the
        only control that closed the box — and pressing it on a record you had
        opened, looked at and changed nothing in threw you out of edit mode as
        payment for asking. The two are separated now. Reset undoes; the view
        switcher and Escape leave, which they already did.

        `disabled` while there is nothing to undo, which is the other half of his
        sentence: a control that answers a press by doing nothing is
        indistinguishable from one that is broken. `dirty()` owns that.

        Beside Save because they are what you do with what you have written —
        commit it or throw it away — and putting the second one somewhere else is
        how somebody closes a tab believing they had reverted. -#}
    <button type="button" id="reset" hidden disabled>Reset</button>
    <span id="state" role="status"></span>
    {% endif %}
  </div>
  {#- Comments at the far end of the same row, for the same reason the way
      back is at the near end: it was a row of its own for one button. -#}
  {% if may_write and e.comments %}<p class="cm-togglerow">{{ e.comments_toggle }}</p>{% endif %}
  {% if may_write %}</div>{% endif %}
  {% if may_write and not creating %}
  {#- The question, under the button that asks it. Hidden until then: a page that
      is always showing a way to delete the thing you are reading is a page that
      is always slightly threatening you. A record that does not exist yet cannot
      be deleted, and `cascade_of` was never asked about it. -#}
  <div class="confirming" data-also="{{ e.also|join(" ") }}" hidden>
    <p class="asking">Delete <strong>{{ e.title }}</strong>
      (<code>{{ e.id }}</code>)?<br>
      <span class="hint">Commit deletion? Can only be undone with
        <code>git revert</code>.</span></p>
    {#- The reach of it, before the press and not after. A record filed under this
        one has nowhere to be once it is gone, so it goes too; a record that merely
        depends on this one is somebody else's work waiting for it, and deleting
        that would be this gesture reaching across the plan. Two sentences because
        they are two different things happening to two different sets of files. -#}
    {#- By title, and the ids ride `data-also` above. Somebody about to delete
        three records is checking WHICH three, and `task-0f1002` answers a
        question nobody asked: the title is the only form of that answer they
        can recognise without opening each one. The list that has to be an id
        list still is — `data-also` is the compare-and-swap the route refuses
        the delete against, and it is not read by anybody.

        `names`, and one element per title rather than one `join(", ")` inside a
        `.ids`. Both halves of that were wrong once the ids became titles: `.ids`
        is 12px `var(--font-mono)`, a face chosen so `task-0f1002` can be read a
        character at a time and the wrong one for prose somebody wrote; and a
        title is held to ONE rule, that it is not blank, so it may contain a
        comma and three comma-joined titles read as four. There is no character a
        title cannot contain, so the boundary is markup and the separator is
        drawn by the stylesheet — with one literal space between the chips, so
        that the paragraph's own text still reads as a list. Measured in Chrome
        without it, `innerText` ran three titles together into one word, which is
        what a person copies and what continuous reading says aloud. -#}
    {#- The words themselves are `_cascade_facts`', not this template's, and that
        is cut 5's one change to this panel: `GET /api/cascade/{id}` answers the
        right-click menu's `Delete…` with the same sentences, and two panels
        deriving the same consequences independently is two panels that can
        disagree about the commit one of them is authorising.

        What stays here is the MARKUP, and both halves of it are load-bearing —
        see `_cascade_facts` for why the count and the names are handed over
        beside the words rather than folded into them. -#}
    {% for reach in e.reach %}
    <p class="reach{% if reach.kind == "frees" %} mild{% endif %}">{{ reach.lead }}
      {% if reach.count %}<strong>{{ reach.count }}</strong> {% endif %}{{ reach.mid }}
      <span class="names">{% for name in reach.names %}{% if not loop.first %} {% endif %}<span
        class="name">{{ name }}</span>{% endfor %}</span>{% if reach.tail
        %} {{ reach.tail }}{% endif %}</p>
    {% endfor %}
    <p class="why" role="alert" hidden></p>
    <span class="acts">
      <button type="button" class="really">Delete it</button>
      <button type="button" class="keep">Keep it</button>
    </span>
  </div>
  {% endif %}
  {#- The form opens ABOVE the heading so the title box can live inside it and
      still be one of `FORM`'s own controls — `CONTROLS` is a `querySelectorAll`
      over the form's subtree, and a title outside it is a title no save sends. -#}
  {#- `autocomplete="off"`, because Firefox restores every control in a form on
      reload, hidden ones included and before this page's script runs, and the
      page's own draft is its only record of unsaved work. A
      restored base is how icon4py-plan's `2f6b2ff` reverted a push, see
      `BASELINE`. `data-base` is the commit as rendered, which nothing restores. -#}
  <form id="edit" data-id="{{ e.id }}" data-waived="{{ e.waived|join(' ') }}"
        data-base="{{ base_commit }}" autocomplete="off" onsubmit="return false">
    <input type="hidden" name="base_commit" value="{{ base_commit }}">
  {% endif %}
  {#- The header, BELOW the two bars of controls — jcanton, 2026-08-24: the
      title "should always be below" the view buttons, in every view. It used to
      sit above them as a heading while the box the form held sat below them, so
      starting an edit moved the record's name down the page; the two are one
      slot now and the slot does not travel.

      The kind leads the meta line under the name since 2026-12-10, and it was
      a line of its own above it: one chip on a row the height of a button. It
      is still the first thing on the line that says what this record is. -#}
  {%- if creating %}
  {#- The kind sits where the stored record's kind chip sits: the two are the
      same document in two modes, and this is the control that decides which
      kind the reader will be looking at afterwards. Options come off `KINDS`,
      never written out — a rung added to the ladder is on this menu the day it
      lands. -#}
  {%- set kind_slot %}<span class="kindslot"><label class="kindpick">kind
      <select id="kind">
        {% for k in kinds %}<option value="{{ k }}"
          {% if k == creating %}selected{% endif %}>{{ k|human }}</option>{% endfor %}
      </select>
    </label></span>{% endset %}
  {%- else %}
  {#- **The chip IS the control** — jcanton, 2026-08-26: "instead of a hyperlink
      it would be better to make the kind chip clickable when in edit or
      side-by-side mode, and that opens the selector that then pops up the
      confirmation if changed".

      It replaced a "Change kind" link beside the chip, which was a second thing
      on the line saying what the first thing was about. A control is identified
      by what it is: the chip already says the kind, so the chip is where the
      kind is changed — the same argument the status made when it stopped being
      a chip beside a hill and became the hill.

      **Only while the record is being edited.** Reading a record is reading, and
      a chip that looks pressable on a page nobody is editing is an invitation to
      a write. `.record.editing` is the class the view switcher sets for both the
      edit view and the side-by-side one, which is exactly the pair asked for.

      Rendered as a `<button>` whenever there is a server, and dressed back down
      to a chip by the stylesheet until the record is being edited: a control that
      APPEARS when you start editing would move the heading under the pointer. -#}
  {%- set kind_slot %}<span class="kindslot">{% if editable %}<button type="button"
    class="chip kind-{{ e.kind }} kindchip">{{ e.kind|human }}</button><label
    class="becomeswrap" hidden><span class="sr-only">Change this record's kind</span
    ><select class="becomes">
      {#- A blank first, selected, so that CHOOSING is what fires `change` —
          without it the first kind in the list is already chosen the moment the
          picker opens, and picking it is a no-op the page cannot tell from
          having not picked at all. Every other kind but the one it is: filtered
          from the ladder rather than from a list written beside it, so a rung
          added to `KINDS` is offered without a second edit. Which of them THIS
          record can become is the server's question — it depends on what it is
          filed under and what is filed under it, and a page that answered it
          would be a second copy of `Rung.under` in a template. -#}
      <option value="" selected>Change kind…</option>{% for k in kinds %}{%
        if k != e.kind %}<option value="{{ k }}">{{ k|human }}</option>{%
        endif %}{% endfor %}</select></label>{%
    else %}{#- The start tag stays on ONE line, and it matters: a rendered
        file's chip is asserted verbatim by
        `test_the_detail_page_wears_the_same_chips_every_other_view_wears`, and
        a newline inside a start tag is a newline in the bytes. The whitespace
        control on this comment's own closing tag eats the gap between it and
        the span below, so the two are adjacent in the output without the tag
        having to share a line with anything.

        And that closing tag is not written out in this prose, which is what the
        sentence above used to do. Jinja ends a comment at the first `#` `}` it
        meets and does not care that this one was inside a code span — so the
        comment stopped four lines early and the remainder of it was TEXT,
        printed into `<p class="eyebrow">` above the kind chip of every record
        nobody can edit: the whole static export, and every reader without a
        commit bit. -#}<span class="chip kind-{{ e.kind }}">{{ e.kind|human }}</span>{%
    endif %}</span>{% endset %}
  {%- if editable %}
  {#- Asked before it is done, and it says the expensive part out loud: the id
      carries the kind, so this mints a new record and retires this one. Every
      other write on this page edits the file in front of you.

      The chosen kind is written in here by the script rather than picked in
      here, which is the fix for the version that shipped: the picker was inside
      an `.sr-only` label, so the panel drew "Make Chaff optics ?" with nothing
      to choose from — visually gone, and found perfectly well by every test that
      asked the DOM for it. The question a confirmation asks has to be a sentence
      somebody can read.

      Classes and not ids, for the reason the delete control's own comment gives:
      this page can hold every record in the plan at once, and a control resolved
      by `getElementById` acts on whichever record happens to be first. -#}
  <div class="rekinding" data-parent="{{ e.parent or '' }}" hidden>
    <p class="asking">Make <strong>{{ e.title }}</strong>
      <span class="into"></span>?</p>
    <p class="reach">The id carries the kind, so this makes a NEW record and
      retires <code>{{ e.id }}</code>. Everything filed under it or waiting on it
      is repointed in the same commit; the old id stops resolving.</p>
    {#- Where it goes, when where it is cannot hold the new kind. A project
        under a product cannot become a pitch there, and could not be moved
        under a project first either — a project is not filed under a project
        — so the only way through was to take the parent off, Save, and come
        back: two commits for one decision. The script fills and shows this
        only for a kind the current parent cannot hold, and the choice lands
        in the same commit as the change. -#}
    <p class="refile" hidden><label><span class="refilewhy"></span>
      <select class="refileto" autocomplete="off"></select></label></p>
    <p class="why" role="alert" hidden></p>
    <span class="acts">
      <button type="button" class="really">Change it</button>
      <button type="button" class="keep">Keep it</button>
    </span>
  </div>
  {%- endif %}
  {%- endif %}
  {#- One slot for the record's name in both modes: the read span and the title
      box swap inside the heading, so pressing Write changes what the name is
      drawn in and never where it is. The create page is the exception its own
      comment has always argued: a heading whose only content is an empty input
      is a page with no name and a box with no name either, so it keeps the
      words "New record" and takes the box on the line below. -#}
  <h1>{% if creating %}New record{% else %}<span class="read">{{ e.title }}</span>{%
    if editable %}<input name="title" data-type="text" value="{{ e.title }}"
           aria-label="Title" class="field title-field">{% endif %}{% endif %}</h1>
  {#- No status chip. It was here as well as in the facts column forty pixels
      below — the same word, in the same colour, twice, and in edit mode the
      lower one is the select that changes it. A field that can be changed is
      stated where it can be changed: STATUS is the first row of the facts
      column, level with the title, so nothing is further away than it was. -#}
  {% if creating %}
  <input name="title" data-type="text" value="" aria-label="Title"
         class="field title-field" placeholder="Title">
  <p class="meta">{{ kind_slot }}<span>· the id and the file are the server's to choose</span></p>
  {% else %}
  <p class="meta">{{ kind_slot }}<code>{{ e.id }}</code>
     {% if e.parent %}· in {{ e.parent_link }}{% endif %}
     {#- One span, because `.meta` is a flex row with a gap: as loose items the
         commas between the titles were items too, each a gap away from the
         title it follows. -#}
     {% if e.contains %}<span>· contains {{ e.contains }}</span>{% endif %}</p>
  {% endif %}
  {% if e.comments and not in_toolrow %}<p class="cm-togglerow">{{ e.comments_toggle
    }}</p>{% endif %}
  <div class="panes">
    <aside class="facts">
      {#- The id only where there is one of these on the page. This template is
          rendered once per record, and the static export puts every record in
          one document — so the export carried seventeen elements with the same
          id, which is invalid, and which makes `getElementById('facts')` answer
          with the first record's list whatever the hash says. Nothing calls it
          today: the styling is `.panes > .facts dl` and the class beside it, so
          the id is a hook rather than a rule. A hook that answers the wrong
          element is worse than no hook, and `{% if single %}` is what an id
          means. -#}
      {#- **Folded on a phone, and open everywhere else.** The fields came first
          and the document — what a pitch page is opened to read — started two
          screens down under seventeen of them. Shut, the handle says the status,
          the priority and the owner in words, how many fields are behind it, and
          anything among them that is wrong; open, it is the list it always was.

          Ships `open`, and the script shuts it, for the reason the filter bar's
          fold gives: a reader whose script did not run has no other way to these
          fields. Off a phone the handle is not drawn at all — `_RECORD_ON_A_PHONE`
          in `styles.py` — so a laptop sees exactly the column it saw before. -#}
      <details class="factsfold" open>
      <summary><span class="factssaid">{{ e.fold.said }}</span>
        {%- for warn in e.fold.warn %} <span class="factswarn"><span
          class="sev-mark sev-mark-warn" aria-hidden="true">▲</span> {{ warn }}</span>
        {%- endfor %}
        {%- if editable %} <span class="factswarn factsneed" hidden><span
          class="sev-mark sev-mark-warn" aria-hidden="true">▲</span> <span
          class="factsneedsaid"></span></span>{% endif %}
        <span class="factscount">{{ e.fold.count }} field
        {{- '' if e.fold.count == 1 else 's' }}</span></summary>
      <dl{% if single %} id="facts"{% endif %}>
        {#- The label only where the control it names is on the page. In read
            mode there is no control and a `<label for>` would point at nothing;
            in edit mode it is the only thing giving the box a name, because a
            `<dt>`/`<dd>` pair reads as a caption to a person and as two
            unrelated blocks of text to everything else. -#}
        {% for row in e.rows %}
        {% if creating %}
        {#- The `_NEW` row shape, absorbed: every kind's fields are on the page
            and `data-kinds` says whose each one is — this hide/show IS the kind
            switch. No `for` on the row whose control is a radio group: a label
            can name one element, and naming one stop of a hill would tell a
            screen reader that "Status" is the word for `shaping`. -#}
        <dt data-kinds="{{ row.kinds }}">{% if row.for %}<label for="{{ row.for
          }}">{{ row.label }}</label>{% else %}{{ row.label }}{% endif %}{% if row.gates %}
          <span class="req" hidden>required</span>{% endif %}</dt>
        <dd data-kinds="{{ row.kinds }}">{{ row.control }}</dd>
        {% else %}
        <dt class="{% if row.derived %}derived{% endif %}
                   {% if row.editing_only %}editing-only{% endif %}">{% if
          editable and row.control and row.for %}<label for="{{ row.for
          }}">{{ row.label }}</label>{%
          else %}{{ row.label }}{% endif %}{% if
          editable and row.gates %} <span class="req" hidden>required</span>{% endif %}</dt>
        <dd class="{% if row.derived %}derived{% endif %}
                   {% if row.editing_only %}editing-only{% endif %}">
          <span class="read">{{ row.display }}</span>
          {% if editable and row.control %}{{ row.control }}{% endif %}
          {#- Why this value is what it is, when it is derived from a link: "from
              the work it was pitched into", "from what it became". Outside both
              the `.read` span and the control, so it reads in both modes — the
              two pages this copy comes from showed it in both. The id is what
              the locked control's `aria-describedby` points at, so the sentence
              reaches a screen reader as the control's own description and not
              only as nearby text. -#}
          {% if row.hint %}<span class="hint" id="{{ row.hint_id }}">{{ row.hint }}</span>
          {% endif %}
          {#- And what the FIELD means, which is a different question from the one
              above and reaches a different reader. `.editing-only` because a read
              is roughly nine views in ten since preview became the landing view,
              and teaching copy on all of them is how the sentence above stops
              being read. Emitted only where there is something to say — except on
              status, which emits an empty one on purpose because `attachHill`
              fills it as the ball moves.

              `{{- -}}` on both sides, and it is load-bearing: the span has to be
              genuinely empty for `.record.editing .teach:empty` to hide it, and a
              newline between the tags is a text node. -#}
          {% if editable and row.teach_id %}
          <span class="hint teach editing-only" id="{{ row.teach_id }}"
                {% if row.teach_data %}data-teach="{{ row.teach_data }}"{% endif
                %}>{{- row.teach -}}</span>
          {% endif %}
        </dd>
        {% endif %}
        {% endfor %}
      </dl>
      </details>
    </aside>
    <div class="main">
      {#- What the form or the server refused a create with: empty markup filled
          by script, news arriving on a page that is already open. The stored
          page's problems are the index's own, rendered by the server. -#}
      {% if creating %}
      <ul id="problems" class="problems" role="status" aria-live="polite" hidden></ul>
      {% elif e.problems %}<ul class="problems">
        {% for p in e.problems %}<li>{{ p }}</li>{% endfor %}</ul>{% endif %}
      {% if e.hints %}<ul class="hints">
        {% for h in e.hints %}<li>{{ h }}</li>{% endfor %}</ul>{% endif %}
      {#- The tasks this is made of, above the document rather than inside it: a
          pitch is read to find out where it has got to, and that was a checklist
          somebody had to scroll a shaping document to find. Every tick is the
          task's own status, so there is nothing here to keep in step by hand. -#}
      {% if e.progress %}
      <section class="progress read">
        <h2>Progress <span class="tally">{{ e.progress.text }}</span>
          <span class="meter" role="img"
                aria-label="{{ e.progress.percent }} per cent of this bet is done"
            ><span style="width: {{ e.progress.percent }}%"></span></span></h2>
        <ul>
          {% for item in e.progress.tasks %}
          <li class="{{ 'ticked' if item.done else '' }}">
            <span class="box" aria-hidden="true">{{ '☑' if item.done else '☐' }}</span>
            <a href="{{ links.record }}{{ item.id }}">{{ item.title }}</a>
            <span class="chip {{ item.status_class }}">{{ item.status|human }}</span>
            {#- Both halves are optional and the separator belongs to neither:
                a container carries no appetite of its own, and a task nobody has
                assigned carries no names. -#}
            <span class="tally">{% if item.size %}{{ item.size }} wk{% endif -%}
              {%- if item.size and item.people %} · {% endif %}{{ item.people }}</span>
          </li>
          {% endfor %}
        </ul>
      </section>
      {% endif %}
      {#- The landing document. Absent when creating, and structurally so: the
          view machine's `LANDING` looks for exactly this element, and the
          create form having nothing to land on is what keeps its `view` a
          draft preview instead of a sessionless page. -#}
      {% if not creating %}<div class="doc read syntax">{{ e.body }}</div>{% endif %}
      {% if editable %}
      {#- Who else is in this document, by name. A name is the channel that
          survives every reader; a colour is not, and a caret drawn one line off
          a `<textarea>` through a mirror element is worse than no caret at all.
          Empty when nobody else is here, which is most of the time — and this
          row carries no margin of its own for exactly that reason, so an empty
          room costs no space above the toolbar and somebody arriving pushes it
          down by the one line they are announced on. -#}
      {%- if not creating %}
      <p id="seatbar" class="field bodybar">
        <span id="together" class="together" role="status" aria-live="polite"></span>
      </p>
      {%- endif %}
      {#- The hint that was here — "paste or drop an image to put it in the
          plan" — is gone, and it is the Image button that replaced it: a
          sentence describing a gesture is what a toolbar puts in a control. It
          was also 214px of a flex line the toolbar had to share, which is what
          wrapped the toolbar onto two rows. -#}
      <p class="field bodybar markbar">
        <span id="marks" class="marks"></span>
        <span class="hint" id="upload" role="status" aria-live="polite"></span>
        {#- Where the gutter says it has switched itself off, and why. A count of
            lines is a fact about the document, so it belongs beside the box and
            not in a banner: a gutter that simply vanishes on a long document is
            the one somebody reports as broken. -#}
        <span class="hint" id="gutter-note" role="status" aria-live="polite"></span>
        {#- Full page, the drawing popup's toggle brought to the writing box —
            jcanton, 2026-09-25: "can we add a full screen button similar to that
            of the excalidraw drawing pane? next to the other editor buttons on
            the bar with bold etc. the buttons bar stays visible in full screen".
            In this row and not in `#marks`, whose buttons are all things done TO
            the document; this changes how much room there is to do them in. Its
            drawing, its name and what it does are `wholePage` in `_VIEWS`. Here
            and not in the slide editor's markup, which is the "only on the
            /details page" of the same message. -#}
        <button type="button" id="editor-size" class="mark grow"></button>
      </p>
      {#- The two panes of the split view, in one box so the view can hand them a
          column each and so each scrolls on its own. The box, and a layer over it
          for where everybody else is: the layer is a sibling rather than a
          background, because a `<textarea>` cannot hold anything but text — the
          bands are drawn on top, translucent, and take no pointer events, so the
          thing under them is the thing being typed in. -#}
      <div class="bodysplit">
        <div class="bodywrap">
          {% if not creating %}<div id="seats" class="seats" aria-hidden="true"></div>{% endif %}
          <textarea name="body" class="field body-field"
                    {% if creating %}rows="14" placeholder="The shaping document."
                    {% endif %}aria-label="Shaping document">{{ e.raw_body }}</textarea>
        </div>
        {{ splitter }}
        <div id="body-preview" class="field doc syntax" hidden></div>
      </div>
      {#- The strip along the foot of the box. Filled by `attachStatus`, which
          wraps whatever the page put in it — here the draft's interval, because
          this is the one page with a draft and because an interval is a setting
          and this is where the settings are. -#}
      <p class="field bodybar statusbar" id="statusbar">
        {% if not creating %}<button type="button" id="draftevery"></button>{% endif %}
        {#- On the create form too: its Save aligns the tables it creates with. -#}
        <button type="button" id="tablefmt" class="tablefmt"></button>
      </p>
      {#- No draft and no 409-with-a-report on a create; a refused create lands
          in `#problems` above. -#}
      {% if not creating %}
      <div id="conflict" role="status" aria-live="polite" hidden></div>
      {% endif %}
      {% endif %}
    </div>
    {#- The review, as a third column beside the document — or under it, stacked.
        Only on one served record's own page: the static export presents the
        plan, and review is a working state (design/review-comments.md). -#}
    {{ e.comments }}
  </div>
  {% if editable %}
  </form>
  {% endif %}
  {{ e.promote }}
</article>
{% endfor %}
<script>
// **The fields fold away on a phone** — `.factsfold` above. Shut here and
// nowhere else, both ways, whenever the window crosses the query: a phone turned
// on its side with the box shut would otherwise keep a fold the stylesheet has
// stopped drawing a handle for, which is seventeen fields with no way in. The
// query is `env.PHONE`, the one the filter bar's fold asks.
//
// `FACTS_PHONE` and not `PHONE`, which `_FILTER_JS` declares: every script on a
// page shares one global scope, and this page not loading that one is a fact
// about today.
const FACTS_PHONE = matchMedia({{ phone|tojson }});
function foldFacts(phone) {
  for (const box of document.querySelectorAll('.factsfold')) box.open = !phone;
}
foldFacts(FACTS_PHONE.matches);
FACTS_PHONE.addEventListener('change', event => foldFacts(event.matches));
{%- if editable %}

// While there is a form, the handle says what the form says. The server wrote
// the stored record's words, and they stay until somebody changes a control —
// after that the box is about the record as it will be saved, which is the one
// a person editing with the fields folded away needs to see.
//
// The status word from the hill's checked stop, and only from there. A locked
// status has no stops and draws a state derived from a link (`_STATE_HINT`), so
// its hidden input holds a word the picture deliberately does not show; the
// server's word is the right one for it and is kept.
//
// Read after the event rather than inside it: `markRequired` sets
// `aria-required` from its own `change` listener, and the count of required
// fields left empty is a question about what it decided.
let factsTouched = false;
function sayFacts() {
  const form = document.getElementById('edit');
  const box = form && form.querySelector('.factsfold');
  if (!box) return;
  const live = control => control && !control.closest('[data-kinds]')?.hidden;
  const word = typeof cardWord === 'function' ? cardWord : value => value;
  const said = box.querySelector('.factssaid');
  if (factsTouched) {
    const words = [];
    const stop = box.querySelector('input[type=radio]:checked');
    words.push(stop ? word(stop.value) : said.textContent.split(' · ')[0]);
    const priority = form.querySelector('[data-type][name=priority]');
    if (live(priority)) words.push(word(priority.value));
    const owner = form.querySelector('[data-type][name=owner]');
    if (live(owner)) words.push(owner.value.trim() || 'no owner');
    said.textContent = words.join(' · ');
  }
  // `display` rather than `getClientRects`: inside a shut fold nothing has a
  // box, and what is being counted is the rows the open list would draw — the
  // editing-only ones while editing, and only this kind's on the create form.
  const rows = [...box.querySelectorAll('dl > dt')]
    .filter(dt => !dt.hidden && getComputedStyle(dt).display !== 'none');
  box.querySelector('.factscount').textContent =
    `${rows.length} field${rows.length === 1 ? '' : 's'}`;
  // `#kind` is the create form's picker and nothing else's; `CREATING` is the
  // same answer, declared by a script further down the page than this one.
  const writing = document.getElementById('kind')
    || document.querySelector('article.record.editing');
  const empty = writing ? [...form.querySelectorAll('[aria-required="true"]')]
    .filter(control => live(control) && !String(control.value).trim()).length : 0;
  // The span is the server's, drawn hidden beside the other warnings and in
  // their shape, so this sets words and nothing else.
  const need = box.querySelector('.factsneed');
  need.hidden = !empty;
  need.querySelector('.factsneedsaid').textContent =
    `${empty} required field${empty === 1 ? '' : 's'} empty`;
}
// Only from the fields and the kind picker: the document box is in the same
// form, and a recount per keystroke of the body is work for a line nobody moved.
for (const kind of ['input', 'change']) {
  document.addEventListener(kind, event => {
    if (!event.target.closest?.('.factsfold, #kind')) return;
    factsTouched = true;
    setTimeout(sayFacts);
  });
}
// Entering and leaving Write changes which rows exist without any control
// changing. `openproj:session` is the page's own word for exactly that — a
// session began or ended — so it is heard rather than the class it flips.
addEventListener('openproj:session', () => setTimeout(sayFacts));
setTimeout(sayFacts);
{%- endif %}
</script>
<div id="grip" title="drag to set the width"></div>
<script>
{%- if creating %}
// A form for a record that does not exist yet: there is nothing on the plan for news to be
// about, so no frame is ever a banner here. The record page registers for itself.
if (typeof live === 'function') live({judge: () => 'none'});
{%- else %}
// --- plan news (design/plan-news.md) -------------------------------------------
//
// The records whose documents this page draws: one on /detail/<id>, every one on
// /detail and in the static export, which holds them all in one file. The shell
// used to fall back to the last segment of the URL, which is "detail" on both of
// those, and a write to any record on them read as a write to nothing.
const RECORDS_HERE = {{ showing|tojson }};
const RECORD_HREF = {{ links.record|tojson }};

// Those, and every record a chip, a link or a panel beside them names: a renamed
// parent or a blocker that finished is drawn here by title and state, and is
// redrawn with the rest. Read off the page each time, so a redraw that brings in
// a new neighbour is listening for it from then on. Not the documents' own
// links, which are body, and a body is never redrawn quietly.
function recordsShown() {
  const ids = new Set(RECORDS_HERE);
  for (const link of document.querySelectorAll('article.record a[href]')) {
    if (link.closest('.doc')) continue;
    const href = link.getAttribute('href') || '';
    if (!RECORD_HREF || !href.startsWith(RECORD_HREF)) continue;
    try {
      ids.add(decodeURIComponent(href.slice(RECORD_HREF.length).split(/[?#]/)[0]));
    } catch { /* not an id this page could have drawn */ }
  }
  ids.delete('');
  return [...ids];
}

const writingIn = () => document.querySelector('article.record.editing');

// **Writing, the banner is this record's file changing outside the room**, and
// nothing else is news: jcanton ruled out a tick in a child moving the progress
// panel, and dates and chips around the editor. Unknown news may be this file, so
// it is the banner too. What reading would have redrawn is still taken quietly,
// and `recordRefresh` holds it until the session ends.
//
// **Reading, the banner is the body of a record whose document is on the page**,
// the one thing here that is not redrawn quietly: text somebody is halfway
// through should not move under them. Anything else naming a record the page
// shows is redrawn quietly, and `came` and `went` are too, because a child
// filed under this record changes its contents and progress without touching
// its file. Unknown news may be a body, so it is the banner. A comment alone is
// nothing: `openproj:comments` redraws the panel already.
function recordNews(news) {
  if (news.about === 'drawing') return showsDrawing(news.drawing) ? 'quiet' : 'none';
  if (news.about) return 'none';
  if (news.unknown || !news.moved) return 'loud';
  const changed = news.changed || [];
  const writing = writingIn();
  if (writing && changed.includes(writing.id)) return 'loud';
  if (!writing && RECORDS_HERE.some(id => (news.moved[id] || []).includes('body'))) {
    return 'loud';
  }
  const touched = recordsShown().some(id => changed.includes(id)
    || (news.moved[id] || []).some(key => key !== 'comments'));
  return touched || (news.came || []).length || (news.went || []).length ? 'quiet' : 'none';
}

// What a refresh had to leave for later: news heard while writing, redrawn when
// the session ends, and the news that moved a record whose form is on the page.
let READ_HELD = null;
let FORM_BEHIND = null;

function childOf(parent, selector) {
  return parent ? [...parent.children].find(child => child.matches(selector)) || null : null;
}
const whyOf = dd => [...dd.children]
  .find(child => child.matches('span.hint') && !child.classList.contains('teach')) || null;

// One record's article brought up to date from the same article in a fresh copy
// of the page, by swapping what is READ and leaving every control, its listeners
// and the document alone. False when the two are not the same shape, which is
// the banner rather than a guess about which field went where.
function redrawRecord(here, there) {
  const titled = [childOf(here.querySelector('h1'), 'span.read'),
                  childOf(there.querySelector('h1'), 'span.read')];
  if (titled[0] && titled[1]) titled[0].textContent = titled[1].textContent;
  // The kind chip is the one control in this line, and a kind cannot change under
  // an id, so the wired one is carried into the fresh line.
  const meta = here.querySelector('p.meta');
  const freshMeta = there.querySelector('p.meta');
  if (meta && freshMeta) {
    const slot = meta.querySelector('.kindslot');
    const freshSlot = freshMeta.querySelector('.kindslot');
    if (slot && freshSlot) freshSlot.replaceWith(slot);
    meta.replaceWith(freshMeta);
  }
  const facts = here.querySelector('aside.facts');
  const freshFacts = there.querySelector('aside.facts');
  if (!facts || !freshFacts) return false;
  const fold = facts.querySelector('.factsfold');
  const freshFold = freshFacts.querySelector('.factsfold');
  if (fold && freshFold) freshFold.open = fold.open;
  if (!facts.querySelector('[data-type]')) {
    // Nothing in it is a control: the read-only /detail and the static export.
    facts.replaceWith(freshFacts);
  } else {
    const dl = facts.querySelector('dl');
    const freshDl = freshFacts.querySelector('dl');
    if (!dl || !freshDl) return false;
    // A row is its `<dt>` and its `<dd>`, one each and in order. Derived rows carry
    // no control and come and go with the plan — a status moved back to shaping
    // brings a "Why then" — so they are swapped whole. The rest hold controls
    // and must be the same rows in the same order, which one template and one
    // kind make them; a fresh page that disagrees is the banner.
    const rowsOf = box => {
      const dds = [...box.querySelectorAll('dd')];
      return [...box.querySelectorAll('dt')].map((dt, at) => ({dt, dd: dds[at],
        derived: dt.classList.contains('derived'), label: dt.textContent.trim()}));
    };
    const rows = rowsOf(dl);
    const freshRows = rowsOf(freshDl);
    const held = rows.filter(row => !row.derived);
    const freshHeld = freshRows.filter(row => !row.derived);
    const labels = list => JSON.stringify(list.map(row => row.label));
    if (rows.some(row => !row.dd) || freshRows.some(row => !row.dd)
        || labels(held) !== labels(freshHeld)) return false;
    held.forEach((row, at) => {
      const read = childOf(row.dd, 'span.read');
      const freshRead = childOf(freshHeld[at].dd, 'span.read');
      if (read && freshRead) read.replaceWith(freshRead);
      // Why a derived value is what it is: present or not, outside the read span
      // so it reads in both modes, and ahead of the teaching line.
      const why = whyOf(row.dd);
      const freshWhy = whyOf(freshHeld[at].dd);
      if (why && freshWhy) why.replaceWith(freshWhy);
      else if (why) why.remove();
      else if (freshWhy) row.dd.insertBefore(freshWhy, childOf(row.dd, 'span.teach'));
    });
    for (const row of rows.filter(one => one.derived)) {
      row.dt.remove();
      row.dd.remove();
    }
    // From the last row up, each fresh derived row going in ahead of whatever
    // follows it in the fresh list: a held row is followed by its own `<dt>`.
    let next = null;
    let left = held.length;
    for (const row of freshRows.slice().reverse()) {
      if (row.derived) {
        dl.insertBefore(row.dd, next);
        dl.insertBefore(row.dt, row.dd);
        next = row.dt;
      } else {
        next = held[--left].dt;
      }
    }
    const said = facts.querySelector('summary');
    const freshSaid = freshFacts.querySelector('summary');
    if (said && freshSaid) said.replaceWith(freshSaid);
    if (typeof sayFacts === 'function') sayFacts();
  }
  // The panels the server derives and draws above the document, each there or
  // not: walked from the last, so each one lands ahead of the one after it.
  const main = here.querySelector('.main');
  const freshMain = there.querySelector('.main');
  const doc = childOf(main, '.doc');
  if (!main || !freshMain || !doc) return false;
  let before = doc;
  for (const selector of ['section.progress', 'ul.hints', 'ul.problems']) {
    const was = childOf(main, selector);
    const now = childOf(freshMain, selector);
    if (now && was) was.replaceWith(now);
    else if (now) main.insertBefore(now, before);
    else if (was) was.remove();
    if (now) before = now;
  }
  return true;
}

// Reading: the page fetched again and its records redrawn from it, the document
// and the comments left alone. Writing: held, and redrawn when the session ends,
// where it is looked at. A drawing is its picture asked for again, wherever it is.
async function recordRefresh(news) {
  if (news.about === 'drawing') {
    refreshDrawing(news.drawing);
    return true;
  }
  const hold = () => {
    READ_HELD = READ_HELD ? newsTogether(READ_HELD, news) : news;
    return true;
  };
  if (writingIn()) return hold();
  let text = null;
  try {
    const answer = await fetch(location.pathname + location.search,
                               {headers: {'accept': 'text/html'}});
    if (answer.ok) text = await answer.text();
  } catch { /* asked below, after whether anybody is writing now */ }
  // A session opened while this was in the air, and the session's own rule is what
  // decides: the news waits like the rest, and a failed fetch is no banner over
  // somebody writing in a record it was not about.
  if (writingIn()) return hold();
  if (text === null) return false;
  const fresh = new DOMParser().parseFromString(text, 'text/html');
  const articles = [...document.querySelectorAll('article.record[id]')];
  // A sign-in page, or a page that no longer draws one of these records: nothing
  // here is the same shape as what is on screen. And a page that draws one MORE —
  // a record created anywhere, on `/detail` — has a document this one cannot take
  // in quietly; passing it over would leave the new record off the page in silence.
  const pairs = articles.map(article => [article, fresh.getElementById(article.id)]);
  if (!pairs.length || pairs.some(([, there]) => !there)) return false;
  const drawn = new Set(articles.map(article => article.id));
  if ([...fresh.querySelectorAll('article.record[id]')].some(one => !drawn.has(one.id))) {
    return false;
  }
  for (const [here, there] of pairs) if (!redrawRecord(here, there)) return false;
  const changed = news.unknown ? RECORDS_HERE : news.changed || [];
  if (document.getElementById('edit') && RECORDS_HERE.some(id => changed.includes(id))) {
    FORM_BEHIND = news;
  }
  return true;
}

if (typeof live === 'function') {
  live({ids: recordsShown, judge: recordNews, refresh: recordRefresh});
  addEventListener('openproj:session', event => {
    // Into a session on a form older than the page above it: the controls hold
    // the record as it was loaded, and the session's rule is that this record
    // changing is the banner.
    // Said once: the banner stays up until the reload it offers, and the next
    // session would only say it again.
    if (event.detail && FORM_BEHIND) {
      showMoved(FORM_BEHIND);
      FORM_BEHIND = null;
    }
    if (event.detail || !READ_HELD) return;
    const held = READ_HELD;
    READ_HELD = null;
    hear(held, true);
  });
}
{%- endif %}

// The reader decides how wide prose should be. Remembered per browser rather than
// per record: it is a property of the screen it is being read on, not of the plan.
const grip = document.getElementById('grip');
const root = document.documentElement;
const saved = remembered.get('openproj:measure');
if (saved) root.style.setProperty('--measure', saved);

function shown() {
  // The visible one. On the index view every article is hidden, and measuring a
  // hidden element gives zero — which parked the handle against the left edge of
  // the page, a rule down the side of a list it has nothing to do with.
  //
  // `getClientRects()` and not `offsetParent`: a box with no rects is one
  // nothing is drawing, which is the question actually being asked — and it
  // stays the test after surviving the full-page era, when a `position: fixed`
  // article had no offset parent and an `offsetParent` check would have parked
  // the handle at the left edge through a second door.
  return [...document.querySelectorAll('article.record')]
    .find(candidate => candidate.getClientRects().length > 0);
}

// The box the measure is on, and since 2026-08-24 that is `.panes` and not the
// article: the article is the width of the page in every view — which is what
// stops the header moving when the split opens — so a handle on ITS edge would
// park against the window. Written once because `place` and the drag below have
// to agree about which edge is being dragged; two spellings of that is a handle
// that sits on one box and resizes another.
function column(article) { return article.querySelector('.panes'); }

// `--measure` in PIXELS, whatever it is written in.
//
// `getComputedStyle(root).getPropertyValue('--measure')` answers the token — a
// custom property's computed value is not resolved against the font size, so an
// unset one reads `64rem` and `parseFloat` of that is 64. The drag took that as
// a width and every pull collapsed the column to its 320px floor. Measured on
// the first run of this code: a drag asking for 620px of column landed at 320.
//
// A probe resolves it, because a real element's width does get resolved. One
// element, made once, never painted: `visibility: hidden` rather than
// `display: none`, which would give it no layout to measure at all.
let probe = null;
function measureNow() {
  if (!probe) {
    probe = document.createElement('div');
    probe.style.cssText =
      'position:absolute;visibility:hidden;height:0;pointer-events:none;width:var(--measure)';
    document.body.append(probe);
  }
  return probe.getBoundingClientRect().width;
}

// What the column WOULD be at the current measure, with nothing capping it.
//
// The rendered column cannot answer that: `.panes` carries `max-width: 100%`,
// so at a window narrower than the measure it sits at the article's width and
// stops being a function of `--measure` at all. Dragging then moved the measure
// and changed nothing on screen.
//
// A second probe answers it: it is a real `.panes` inside the article, so the
// same rules match it, with only the cap taken off. The stylesheet stays the one
// place the geometry is written.
let widthProbe = null;
function columnNow(article) {
  if (!widthProbe) {
    widthProbe = document.createElement('div');
    widthProbe.className = 'panes';
    widthProbe.style.cssText =
      'position:absolute;visibility:hidden;height:0;pointer-events:none;max-width:none';
    article.append(widthProbe);
  } else if (widthProbe.parentElement !== article) {
    article.append(widthProbe);
  }
  return widthProbe.getBoundingClientRect().width;
}

function place() {
  const article = shown();
  // **On the page in every view, the split included.** It was hidden there, on
  // the argument that the grip sets `--measure` as the column's own width while
  // the split's column is one measure plus one body wide, "so a grip on that
  // edge would move it twice the drag and land the measure somewhere nobody
  // chose".
  //
  // The arithmetic was the whole objection and it is answered below: the drag
  // converts the pointer's movement through the same factor the stylesheet
  // widens the column by, so a hundred pixels of pointer is a hundred pixels of
  // column in every view. jcanton, 2026-08-25: "I can only resize the edit pane
  // wrt the preview pane but not all together, can we have it back?"
  //
  // The two handles do different things and are not the confusion the old note
  // feared: `#splitter` moves the boundary BETWEEN the two panes and this one
  // moves the outside edge of both. That is the pair every editor with a split
  // has.
  //
  // **And off the page again in the split, which is the third answer this
  // question has had.** The argument above is still the arithmetic — the drag
  // converts and lands where it is aimed — but the arithmetic was never what was
  // wrong with it. Since the page fills the window the split's column is the
  // window, so this handle sits hard against the right edge with nothing on the
  // far side of it: a second vertical bar, a hand's width from the first, whose
  // whole range is inwards. jcanton, 2026-09-16, looking at it there: "in
  // side-by-side there is still a horizontal dragging to the very right of the
  // typed fields, can you remove it from there and only leave it for edit and
  // preview views?" The width control in this view is `#splitter`, which is
  // between the two panes where there is something on both sides of it.
  // Off in full page too, where the box is the window's width and the measure it
  // would drag decides nothing.
  grip.hidden = !article || article.classList.contains('view-both')
    || article.classList.contains('whole-page');
  if (!grip.hidden) grip.style.left = column(article).getBoundingClientRect().right + 'px';
}
place();
addEventListener('resize', place);

grip.onpointerdown = event => {
  grip.setPointerCapture(event.pointerId);
  grip.classList.add('dragging');
  const move = e => {
    // The column is PINNED LEFT, so the width is simply how far the pointer is
    // from its left edge. One pixel of pointer is one pixel of width.
    //
    // This doubled the distance from the article's CENTRE until 2026-08-25, and
    // that was right for exactly as long as `.panes` was a centred box. It
    // stopped being centred in v0.27.0 — `margin-inline: 0`, from jcanton's
    // "let's left align everything in the editor" — and the drag never followed,
    // so the two halves of one fact disagreed in two files. Measured on the
    // deployed page at a 1280px window: `.panes` runs 20 to 1044, and merely
    // GRABBING the grip without moving it computed 808px against a real width of
    // 1024, so the box jumped 216px narrower on pointerdown. Anywhere left of
    // the article's centre the doubling goes negative and clamps to the 320
    // floor, which is the whole page collapsing into a column — jcanton,
    // 2026-08-25: "if I touch the bar everything is squished to the left side".
    //
    // The lesson is the one this file keeps paying for: an invariant written in
    // a stylesheet and in a script is an invariant guarded in one of them.
    const article = shown();
    if (!article) return;
    const box = article.getBoundingClientRect();
    // What the reader is dragging is the column's right edge, and the drag moves
    // `--measure` by the pointer's delta. The split view fills the page and has
    // no grip, so the column is one measure wherever this runs.
    const now = measureNow();
    const wanted = Math.max(320, e.clientX - box.left);
    const width = Math.max(320, now + (wanted - columnNow(article)));
    root.style.setProperty('--measure', width + 'px');
    place();
    // The one control whose entire job is to change the width of the box has to
    // tell the two layers drawn over it, because every pixel either of them draws
    // is a function of that width. Measured before this: dragging to 30rem left
    // six of nine line numbers between 20.8 and 122.1px off their lines — up to
    // six whole rows — and the seat bands with them, until a window resize
    // happened to put them back. A `ResizeObserver` also catches this and is
    // installed for the box's own resize handle, but it is delivered on the
    // rendering step, which the headless clock every pixel question here is asked
    // through runs exactly once; a redraw only an observer can cause is a redraw
    // no test in this repository can see.
    dispatchEvent(new Event('openproj:editing'));
  };
  const stop = () => {
    grip.classList.remove('dragging');
    remembered.set('openproj:measure', root.style.getPropertyValue('--measure'));
    removeEventListener('pointermove', move);
    removeEventListener('pointerup', stop);
  };
  addEventListener('pointermove', move);
  addEventListener('pointerup', stop);
};

// Double-click to put the measure back. jcanton, 2026-08-25: "the setting for
// the pane width is also stored somewhere permanently but not in the address
// bar, how can one reset it?" — and the honest answer was `localStorage` and
// devtools, which is not an answer a reader has. A stored preference with no way
// back is a trap, and the trap was reachable in one gesture while the drag
// maths above were wrong.
//
// The property is REMOVED rather than set to the default: `--measure`'s default
// lives in `styles.py` as the fallback in `var(--measure, 64rem)`, and writing
// `64rem` here would be that number in a second place — the drift this
// repository has paid for more than once. Removing it hands the question back to
// the stylesheet, which is the one place that answers it.
grip.ondblclick = () => {
  root.style.removeProperty('--measure');
  remembered.forget('openproj:measure');
  place();
  dispatchEvent(new Event('openproj:editing'));
  announce('Column width reset');
};
</script>
{#- The second editor, and 594 KB of it. It is what a writer gets unless the
    address said `?editor=plain` — jcanton, 2026-08-20, "make ace the default, I
    think it's worth it" — and `_ace_wanted` is where that decision is recorded
    as his rather than as a measurement's. Since 2026-08-24 the address is the
    ONLY thing that says so: there is no switch on the bar and no preference
    behind it, so the plain box is `?editor=plain` on the page you are on and
    nothing else. What did NOT move is who pays: `editable` is gated on
    `base_commit` alone, so a signed-out reader already receives the box and the
    toolbar, and putting Ace at that gate would have shipped this to every public
    reader at 4.19x their page for a keymap whose every save is a 403. -#}
{% if ace %}<script>{{ ace }}</script>
{{ acesurface }}{% endif %}
{#- The table formatter, beside the toolbar that reaches it: see `tables.py`. -#}
{% if editable %}{{ tables }}{{ combobox }}{% endif %}
{% if editable %}<script>{{ required }}</script><script>{{ hill }}</script>{% endif %}
{#- Empty unless this page drew a date box — the gate is at `calendar=` below,
    where the reason is, the way `{{ pop }}` on the table is gated at `pop=`. -#}
{{ calendar }}
{#- The right-click menu and the one thing it offers here, a record made from
    the editor's selection — empty unless a writer is on one stored record's own
    page; the gate is at `selecting=` below. -#}
{{ selecting }}
{#- The comments panel's script — empty unless this is one served record's own
    page, which is the only page that draws the panel; the gate is at `review=`. -#}
{{ review }}
{% if editable %}<script>
// Only what changed travels. Serialising the whole form would send back every
// field as this tab last saw it, overwriting whatever somebody else changed while
// it sat open — which is exactly what scoped compare-and-swap exists to prevent.
const FORM = document.getElementById('edit');
// Creating or editing: one template, one script, two write paths. `null` on a
// stored record's page; the kind being made on `/new`. This is the same flag
// the issue and note pages grew for their create modes — theirs died with
// those templates, and this copy is the only one.
const CREATING = {{ creating|tojson }};
// Create-page furniture: null on a stored record, dereferenced only behind
// `CREATING`.
const KIND = document.getElementById('kind');
const PROBLEMS = document.getElementById('problems');
const ORIGINAL = {};
const CONTROLS = [...FORM.querySelectorAll('[data-type]')];
const BODY = FORM.querySelector('[name=body]');
// The box holding the title. Found by class: it once had to be, when the
// create page kept this box outside `<form>`, and the class find is the one
// that keeps working wherever the box sits.
const TITLED = document.querySelector('.title-field');
// The one place any of this reads or writes the document. Seven operations,
// every index in UTF-16 code units, one implementation — see the banner in the
// shared block. Nothing below this line touches `.value` or a selection.
const SURFACE = bodySurface(BODY);
attachUploads(SURFACE, document.getElementById('upload'));
// Review suggestions accepted into this draft and not saved yet. Sent with the
// next PATCH; in a room the room holds them instead (`COEDIT.accept`). Either
// way the server resolves a thread only if the text it commits still carries
// the suggestion, so an accept undone before the save leaves it open.
const ACCEPTED = new Set();
window.acceptIntoDraft = card => {
  const quote = card.dataset.quote, suggestion = card.dataset.suggestion;
  const thread = card.dataset.thread;
  const text = SURFACE.text();
  const at = quote ? text.indexOf(quote) : -1;
  const note = card.querySelector('.cm-pending') || document.createElement('p');
  note.className = 'cm-pending';
  if (at === -1 || text.indexOf(quote, at + 1) !== -1 || suggestion === undefined) {
    note.textContent = 'The quoted text has changed in your draft, so this cannot go in by itself.';
    card.append(note);
    announce(note.textContent);
    return;
  }
  // A person's edit, not the page's: one undo step, and in a room it goes up
  // the socket like a keystroke, which `apply` would stop.
  SURFACE.splice(at, at + quote.length, suggestion);
  if (COEDIT.live()) COEDIT.accept(thread);
  else ACCEPTED.add(thread);
  note.textContent = 'Accepted — lands with your next save.';
  card.append(note);
  const accept = card.querySelector('.cm-accept');
  if (accept) accept.disabled = true;
  announce('Suggestion put into the draft; it lands with your next save');
};
addEventListener('openproj:accept-refused', event => {
  const card = document.getElementById('thread-' + (event.detail || {}).thread);
  ACCEPTED.delete((event.detail || {}).thread);
  if (card) {
    const note = card.querySelector('.cm-pending');
    if (note) note.textContent = `Not accepted: ${event.detail.why}`;
  }
  announce(`Not accepted: ${(event.detail || {}).why}`);
});
// The lines each open thread is on, as of the last save, marked in Ace's gutter
// band. Redrawn whenever the panel is drawn again, which is after every save.
let reviewMarkers = [];
function markReviewLines() {
  const editor = SURFACE.editor;
  if (!editor || typeof ace === 'undefined') return;
  const session = editor.session;
  const Range = ace.require('ace/range').Range;
  for (const id of reviewMarkers) session.removeMarker(id);
  reviewMarkers = [];
  for (const card of document.querySelectorAll('#comments .cm-thread[data-lines]')) {
    const [first, last] = card.dataset.lines.split(' ').map(Number);
    reviewMarkers.push(session.addMarker(new Range(first, 0, last, 1), 'cm-line', 'fullLine'));
  }
}
markReviewLines();
addEventListener('openproj:review', markReviewLines);
// The bodies the toolbar's Template button offers — `_offered_templates`, one
// per kind this plan has switched on. Top level and not inside the create
// form's block below, because the record page offers them too.
const TEMPLATES = {{ templates|tojson }};
attachEditing(SURFACE, document.getElementById('marks'), TEMPLATES);
// **`#state`, not `#upload`.** jcanton, 2026-08-26, with a screenshot of the
// edit-only view: "it's the 'saved' message, which in side-by-side prints on one
// line perfectly well but in the normal edit view doesn't. should we move this
// message higher up in the [save] [reset] saved bar?"
//
// `#upload` is a `.markbar` cell sharing a flex line with seventeen toolbar
// buttons, so it gets whatever width they leave — plenty beside a half-page
// editor in the split view, four wrapped lines beside the same toolbar in the
// full-width one, pushing the toolbar row to four times its height. The commit
// bar has the whole page and one short sentence in it.
//
// It was already going there and this only stops it going to two places at
// once: `announce` writes to `#state` when the page has one (`shell.py`), and
// every sentence `openDrawing` produces is announced as well as shown. The
// screenshot has the message twice for exactly that reason — once wrapped in
// the toolbar, once on one line in the commit bar. Passing `#state` here makes
// the two the same cell, which is what `announce`'s own repeat path is written
// to handle.
//
// `attachUploads` above keeps `#upload`. Its sentences are shorter, nobody has
// reported them wrapping, and moving a control's status because a NEIGHBOUR's
// wrapped is a change made without a measurement behind it.
//
// AFTER `attachEditing`, and that order is load-bearing now: the drawings
// button is a `FORMATS` entry, so it does not exist until the line above has
// drawn the bar. `attachDrawing` returns on a missing `#drawing` rather than
// throwing — which is the right answer for the table and the cycle page, and
// would be a silently dead button here.
attachDrawing(SURFACE, document.getElementById('state'));
// A `[` in the document offers the records it could point at, and a word with a
// slash or a hash in it offers the pull requests. No element of its own: the
// popup hangs off the body and the caret it sits under is the surface's to
// report, so this one takes the surface and nothing else. It returns without
// drawing anything on the plain box, which has no caret to report — see
// `attachBodyCompletion`.
attachBodyCompletion(SURFACE);
{% if selection %}attachSelectionMenu(SURFACE, {{ selection|tojson }}, {
  editing: () => document.querySelector('article.record').classList.contains('editing'),
  base: () => BASE.value,
});{% endif %}
attachGutter(SURFACE, document.getElementById('gutter-note'));
attachStatus(SURFACE, document.getElementById('statusbar'));
// The commit this page was rendered at, and what every save is compared against.
// Read through this one box rather than looked up at each write, because a
// restored draft moves it back to the commit that draft was written on top of.
const BASE = FORM.querySelector('[name=base_commit]');
// The draft's key, version 2: a draft is now `{base, text}` rather than text.
// Bumped rather than parsed loosely, so a body that happens to be valid JSON
// cannot be mistaken for the new shape.
const DRAFT = `openproj:draft:2:${FORM.dataset.id}`;
function read(control) {
  const type = control.dataset.type;
  // `!!`, so a bool is always a bool rather than whatever the DOM happens to
  // answer. A browser answers `checked` with `false` on a box carrying no
  // attribute and this was never wrong in one; the JS harness answers `undefined`,
  // and `JSON.stringify(undefined)` is the VALUE undefined rather than the string
  // "undefined" — so `ORIGINAL.review_waived` was not a JSON document there at
  // all. Harmless while `changed()` only ever compared it, and a thrown
  // `JSON.parse` the moment `resetEdits` started reading `ORIGINAL` back. The
  // contract is now the same in both.
  if (type === 'bool') return !!control.checked;
  const raw = control.value.trim();
  // Deduplicated: picking a name already in the list is a slip, not an intent to
  // have it twice, and a duplicate reviewer reads as two people.
  if (type === 'list')
    return raw ? [...new Set(raw.split(',').map(s => s.trim()).filter(Boolean))] : [];
  if (type === 'number') {
    if (raw === '') return null;
    const n = Number(raw);
    // A form returns strings, and `priority: soon` is valid YAML that breaks the
    // scheduler on the next read. Refuse it here rather than commit it.
    if (Number.isNaN(n)) throw new Error(`${control.name} must be a number, not "${raw}"`);
    return n;
  }
  return raw === '' ? null : raw;
}

for (const control of CONTROLS) ORIGINAL[control.name] = JSON.stringify(read(control));
// `let`, because a room can commit this body without this tab pressing anything:
// after that commit the saved text IS the baseline, and a `const` here left the
// bar claiming one unsaved change forever over text that is already in git.
let ORIGINAL_BODY = SURFACE.text();
// And the commit that text belongs to, which is what Reset puts back.
//
// **Not `BASE.defaultValue`**, although the attribute the server wrote is right
// there and never moves. It is right there and it is the wrong answer: the
// room's `saved` handler moves BOTH `ORIGINAL_BODY` and `BASE.value` forward for
// every member who did not press the button, so on their page "what the server
// rendered" has been redefined and the attribute is a commit that is no longer
// HEAD. Restoring to it would move that member's base BACKWARDS and turn their
// next save into a conflict. This pairs with `ORIGINAL_BODY` and is written
// wherever that is.
//
// **Read off `data-base`, not off the box.** Firefox restores a script-set
// hidden input on reload, attribute and all, before this line runs, so a tab the
// room had moved came back holding the old commit in both. `draftedElsewhere`
// then compared that old commit with itself, the tab's old draft joined the room
// as fresh typing, and the room committed it over a push made in between
// (icon4py-plan, `2f6b2ff`, 2026-12-08). The form's `autocomplete="off"` stops
// the restore in Firefox; this holds whether or not a browser honours it.
let BASELINE = FORM.dataset.base;
BASE.value = BASELINE;

function changed() {
  const fields = {};
  for (const control of CONTROLS) {
    const now = read(control);
    if (JSON.stringify(now) !== ORIGINAL[control.name]) fields[control.name] = now;
  }
  return fields;
}

// What has been typed and not committed, said out loud in the bar that commits
// it. An editor whose only signal is a button that always looks the same is an
// editor you close with work in it.
const BAR = document.getElementById('commitbar');
const UNSAVED = document.getElementById('unsaved');
// Absent on the create form, which has nothing stored to go back to — hence the
// `?.` at the one place this is written. Found once rather than per keystroke:
// `dirty()` runs on every character typed into the document.
const RESET = document.getElementById('reset');

// How many fields and bodies differ from what was loaded, for the bar and for
// the shell's `g` keys, which must not leave unsaved work by a keystroke
function pending() {
  let fields = {};
  // A number typed as a word throws in `read`; that is Save's message to deliver
  try { fields = changed(); } catch (error) { fields = {}; }
  return Object.keys(fields).length + (SURFACE.text() === ORIGINAL_BODY ? 0 : 1);
}
// The create form compares nothing against a base, so typing is what counts
window.unsaved = () => CREATING
  ? SURFACE.text() !== ORIGINAL_BODY || !!FORM.elements.title.value.trim()
  : pending() > 0;

function dirty() {
  // The create bar's sentence is static — "Nothing is written until you press
  // Create". A counter here would count fields against defaults nobody typed.
  if (CREATING) return;
  const count = pending();
  const editing = document.querySelector('article.record').classList.contains('editing');
  // Gone entirely when there is nothing for it to say. It is a sticky bar, so it
  // was on screen the whole time somebody was READING a record, reporting
  // "Nothing to save" about a form they had not opened — a permanent answer to a
  // question nobody had asked, taking up the foot of every page.
  //
  // Not simply `!editing`: a draft restored from a previous visit is unsaved work
  // sitting in the page before edit mode is entered, and that is exactly when the
  // count needs saying.
  BAR.hidden = !editing && count === 0;
  BAR.classList.toggle('dirty', count > 0);
  // Reset can only undo what there is. A control that answers a press by doing
  // nothing is indistinguishable from one that is broken, and that is half of
  // what jcanton reported about the button this replaced: it acted — by throwing
  // you out of edit mode — on a record nothing had been typed into.
  if (RESET) RESET.disabled = count === 0;
  UNSAVED.textContent = count
    ? `${count} unsaved change${count === 1 ? '' : 's'}`
    : (editing ? 'Nothing changed yet' : 'Nothing to save');
}
FORM.addEventListener('input', dirty);
FORM.addEventListener('change', dirty);
// Once at load, because nothing else asks until somebody types. Its job here is
// mostly to reveal the bar for a restored draft — unsaved work sitting in the
// page before edit mode has been entered.
dirty();
// The status select decides which fields the server will refuse this without,
// and the checkbox beside it lets one of those rules off.
watchRequired(FORM);
// The same form, and the same status: the hill is the control that sets it.
attachHill(FORM);

// The create mode's two pickers. Everything here exists only on `/new`; a
// stored record has a kind already and a body somebody wrote. Declarations,
// not consts, and indented inside the block on purpose: the pinned suite
// reads them by their `function` spelling, and the collision test only counts
// names declared at column 0.
if (CREATING) {
  // Every kind's fields are on the page and the ones this kind does not have
  // are hidden, rather than each kind being its own round trip — switching
  // kind after typing a title used to mean typing it again. This hide/show is
  // the kind switch the merged page runs on.
  function showKind() {
    for (const element of FORM.querySelectorAll('[data-kinds]'))
      element.hidden = !element.dataset.kinds.split(' ').includes(KIND.value);
  }
  showKind();

  // The body a new record starts from: its kind's template, or nothing for a
  // kind that has none. Switching kind switches it, but only while the box is
  // still one of ours — `untouchedBody`, the question the Template button asks
  // too. Once somebody has typed, the box is theirs and the template never
  // changes underneath a sentence; the Template button is how to add one then.
  //
  // A whole-document replacement, made under `apply` because it is the page
  // swapping something it put there itself, and the event tells the layers
  // drawn beside the box, because `apply` deliberately fires no `input` —
  // without it, a switch to a kind with no template left twenty-one line
  // numbers down the side of an empty box.
  function startFrom(kind) {
    if (!untouchedBody(SURFACE.text(), TEMPLATES)) return;
    const template = TEMPLATES.find(one => one.kind === kind);
    SURFACE.apply(() => SURFACE.splice(0, SURFACE.text().length, template ? template.text : ''));
    dispatchEvent(new Event('openproj:editing'));
  }
  KIND.onchange = () => {
    showKind();
    startFrom(KIND.value);
  };
  startFrom(KIND.value);
}

// `showEditing` and not `show`: the detail page's hash router declares a `show`
// of its own in another `<script>`, and two top-level functions of one name in
// one page are one function. The two blocks are never emitted together today —
// the index is read-only and the single view has no router — so this was a trap
// rather than a defect, and one condition changing anywhere above makes it one.
// (Written without naming the tag: this block is a Jinja template, and a comment
// that mentions one is a comment the template engine reads.)
function showEditing(editing) {
  // Unreachable when creating — `showView` touches the session only where a
  // landing exists and the create page has none, and Delete is not on the page
  // to reach it through `flipEditing` — and guarded anyway, because the failure
  // if that ordering ever changed is a null deref that takes the whole script.
  if (CREATING) return;
  // One class on the article. Each fact is a single row whose value swaps for its
  // control, so nothing is shown twice and the page does not jump when you start.
  document.querySelector('article.record').classList.toggle('editing', editing);
  document.getElementById('save').hidden = !editing;
  // Save and Reset are what you do with what you have written, and they arrive
  // together at the top of the record. The way IN is the view switcher on the
  // editbar and the way OUT is the same switcher or Escape; neither is a button
  // in this bar, and Reset stopped being one on 2026-08-25 (see the markup).
  document.getElementById('reset').hidden = !editing;
  // **Delete stays.** It used to leave while an edit was open, on the argument
  // that two destructive-ish answers to "I am done with this record" on one line
  // is one too many. jcanton, 2026-08-25: "the [delete] button only shows up in
  // the preview mode, not in edit and side-by-side. it should be there too."
  //
  // The argument it replaces was already weaker than it read. Delete asks before
  // it acts — `.asking` and a second press on "Delete it" — so it was never one
  // slip of the hand from anything; what the hiding actually bought was a
  // control that moved, which is the thing this page spent 2026-08-24 removing
  // everywhere else. And the reason it was tolerable then is gone: the row now
  // carries Slide between the switcher and Delete, so nothing shifts when a
  // session opens either way.
  //
  // Kept as a line rather than deleted, because "Delete is always on the bar" is
  // a decision and the next reader should find it stated where the toggle was.
  dirty();
  // The room's bands are measured against a box that has a size. The socket
  // opens on load and the roster arrives while the page is still in read mode,
  // where the textarea is `display: none` and every measurement is zero — so the
  // first thing anybody saw on entering edit mode was no bands at all, on a
  // document somebody else was demonstrably in.
  dispatchEvent(new Event('openproj:editing'));
  // And a second event, which is a different fact and not a louder version of
  // the first. `openproj:editing` means "the box moved" and is dispatched by the
  // width grip, the gutter's column and every view change; this means "a session
  // began or ended", which happens twice a page. The view preference hangs off
  // this one, and hanging it off the other would restore the remembered mode
  // every time anybody dragged the width handle.
  dispatchEvent(new CustomEvent('openproj:session', {detail: editing}));
}

// The one programmatic door into and out of a session: called on a page in read
// mode it opens one, called inside a session it ends one (the segments do the
// same through `showView`), which is what the tests and the room's plumbing
// drive it by. A second copy of what ending a session means is how two doors
// come to disagree.
//
// **It restores nothing, and it used to.** This was Cancel's handler, so ending
// a session by pressing that button put every field back while ending one by
// Escape or by the view switcher left them alone — the same gesture with two
// meanings depending on which of three doors you used. Undoing is `resetEdits`
// below and it is a button of its own now; leaving is this, and leaving keeps
// what is in the box.
function flipEditing() {
  // Nothing binds this when creating — the create form never leaves edit mode —
  // but called anyway it would end a session that owns the whole page, so the
  // door is barred here too.
  if (CREATING) return;
  const editing = !document.querySelector('article.record').classList.contains('editing');
  // Ending the session leaves the surface the session was in — and the line that
  // does it is not here any more. It was here, and in the issue page's toggle,
  // and in the note page's, and the fourth door out of a session had no copy:
  // a Save made in a room ends it with a bare `showEditing(false)`. It is one
  // listener on `openproj:session` in `_VIEWS` now, which this dispatches, so
  // every door is the same door. See the comment there.
  showEditing(editing);
}

// Reset: put the record back to what the server rendered, and stay where you
// are. jcanton, 2026-08-25 — see the button's own comment for the sentence.
//
// **Three things go back, and the third is the one that is easy to miss.**
//
// * The FIELDS. It used to be the only thing that went back, and before that
//   nothing did: the page returned to a read view showing the old value while
//   the commit bar went on reporting "1 unsaved change" about a change nothing
//   on screen was holding — and the count cleared only on a reload, which is
//   also the moment that value was silently lost. jcanton, 2026-08-22.
// * The DOCUMENT, which Cancel deliberately did not touch. That was right for a
//   control named Cancel — the text staying in the box is what kept a page
//   holding work written against an older commit from losing it — and it is
//   wrong for one named Reset, which would then be a button that leaves the
//   longest thing on the page exactly as it was. It goes back through
//   `SURFACE.splice` and therefore as a PERSON's edit: one undo step in either
//   surface, and in a room an ordinary edit everybody sees rather than a
//   document swapped out from under them.
// * The BASE. A restored draft moves `BASE.value` back to the commit that draft
//   was written on top of, and the box's text is what justified it. Put the
//   server's text back and leave the older base, and the page is holding today's
//   document against yesterday's commit — the exact mismatch the compare-and-swap
//   exists to catch, arranged by the button that was supposed to tidy up.
//   `BASELINE` is the commit `ORIGINAL_BODY` belongs to and is written wherever
//   that is; see its own comment for why the attribute the server wrote is the
//   wrong thing to restore from.
//
// And the draft goes, because after this there is nothing unsaved for it to
// hold. Nothing here ends the session: the switcher and Escape do that, and both
// already keep what is in the box.
function resetEdits() {
  if (CREATING) return;
  let undone = 0;
  try { undone = Object.keys(changed()).length; } catch (error) { undone = 0; }
  for (const control of CONTROLS) {
    const was = JSON.parse(ORIGINAL[control.name]);
    if (control.dataset.type === 'bool') control.checked = !!was;
    else control.value = Array.isArray(was) ? was.join(', ') : (was ?? '');
  }
  const written = SURFACE.text();
  if (written !== ORIGINAL_BODY) {
    undone += 1;
    SURFACE.splice(0, written.length, ORIGINAL_BODY);
  }
  BASE.value = BASELINE;
  forgetDraft();
  // A value assigned by script fires nothing. Two announcements, because two
  // different things are listening for two different facts: `input` on the form
  // is what the ordinary field machinery hears (`dirty`, the gate marks, the
  // preview), and `openproj:reverted` is "the fields were put back", which is
  // what the hill needs — it draws a picture of the status and cannot hear a
  // `<select>` being assigned to. Until 2026-08-25 the hill hung off the session
  // ENDING for this, because putting the fields back and ending the session were
  // one button; they are two now.
  FORM.dispatchEvent(new Event('input', {bubbles: true}));
  dispatchEvent(new Event('openproj:reverted'));
  dirty();
  // Said out loud. Discarding is still discarding, even when what is discarded
  // is a menu choice, and a page that quietly puts a value back is a page you
  // have to re-check to trust.
  announce(undone
    ? `Reset, ${undone} unsaved change${undone === 1 ? '' : 's'} discarded`
    : 'Nothing to reset');
}
if (!CREATING) {
  document.getElementById('reset').onclick = resetEdits;
}

// Changing a record's KIND, which is the one edit on this page that does not
// edit the record: the id carries the kind, so the server mints a new record,
// repoints everything that named the old one and retires it — all in one commit.
//
// Two presses, like deleting, and for the same reason: this is not reversible
// from the page. And a THIRD where something would be lost — a rung that does
// not read a field this record has written down. The server refuses the first
// attempt with the list, the panel says it in the words the server chose, and
// the second press sends that list back. A confirmation whose text the page
// wrote itself is a confirmation that can drift from what the server will do.
for (const article of document.querySelectorAll('article.record')) {
  const chip = article.querySelector('button.kindchip');
  if (!chip) continue;
  const wrap = article.querySelector('.becomeswrap');
  const picker = article.querySelector('select.becomes');
  const ask = article.querySelector('.rekinding');
  const into = ask.querySelector('.into');
  const why = ask.querySelector('.why');
  const acts = ask.querySelector('.acts');
  const going = ask.querySelector('button.really');
  const refile = ask.querySelector('.refile');
  const refileWhy = ask.querySelector('.refilewhy');
  const refileTo = ask.querySelector('select.refileto');
  // `model.PARENT_KINDS` and every record that can hold another, shipped rather
  // than retyped: which parent fits which kind is the ladder's question, and a
  // second spelling of it here would be the one nobody updates.
  const ladder = {{ refile|tojson }};
  const holders = new Map(ladder.holders.map(one => [one.id, one]));
  // This record and everything below it, which a refile may not name: filed
  // under its own child is a loop, and the server would refuse it as one.
  const below = new Set([article.id]);
  for (let grew = true; grew;) {
    grew = false;
    for (const one of ladder.holders) {
      if (one.parent && below.has(one.parent) && !below.has(one.id)) {
        below.add(one.id);
        grew = true;
      }
    }
  }
  // Whether the change carries a new parent: only while the picker is shown.
  const refiling = () => !refile.hidden;
  // What the server said would be lost, once it has said it. Cleared whenever
  // the question changes, so a confirmation collected for one kind can never be
  // spent on another.
  let losing = null;

  // Back to the chip. Everything that could be open closes, because there is no
  // arrangement of the two where both being up says anything.
  const resting = () => {
    ask.hidden = true;
    wrap.hidden = true;
    chip.hidden = false;
    why.hidden = true;
    acts.hidden = false;
    losing = null;
    going.textContent = 'Change it';
    going.disabled = false;
    refile.hidden = true;
    refileTo.replaceChildren();
    picker.value = '';
  };
  resting();

  // Offers a new parent when the one this record has cannot hold `kind`, and
  // says nothing otherwise. Options are built with `new Option`, which sets
  // text and never markup, so a title is drawn as the words it is.
  const offerParents = (kind, word) => {
    const now = ask.dataset.parent;
    const above = holders.get(now);
    const fits = ladder.under[kind] || [];
    refileTo.replaceChildren();
    refile.hidden = !now || Boolean(above && fits.includes(above.kind));
    going.disabled = !refile.hidden;
    if (refile.hidden) return;
    refileWhy.textContent = above
      ? `${word} cannot be filed under ${/^[aeiou]/i.test(above.kind) ? 'an' : 'a'} `
        + `${above.kind}, so it leaves ${above.title}. File it under`
      : `Its parent ${now} cannot hold it. File it under`;
    refileTo.append(new Option('Choose…', ''), new Option('Nothing — no parent', 'none'));
    const near = [];
    const far = [];
    for (const one of ladder.holders) {
      if (!fits.includes(one.kind) || below.has(one.id)) continue;
      // Beside it first: a project under ICON4Py turning into a pitch is nearly
      // always going into one of ICON4Py's other projects.
      (above && one.parent === above.id ? near : far)
        .push(new Option(`${one.title} (${one.kind})`, one.id));
    }
    for (const [label, options] of [
      [above ? `In ${above.title}` : '', near],
      [near.length ? 'Elsewhere' : '', far],
    ]) {
      if (!options.length) continue;
      if (!label) { refileTo.append(...options); continue; }
      const group = document.createElement('optgroup');
      group.label = label;
      group.append(...options);
      refileTo.append(group);
    }
  };
  // Nothing chosen, nothing sent: a default would file the record somewhere the
  // reader never looked, so Change it waits for a choice.
  refileTo.onchange = () => { going.disabled = !refileTo.value; };

  // The chip is the control, and only while the record is being edited — which
  // is `.editing`, the class the view switcher sets for the edit view AND the
  // side-by-side one. Reading a record is reading; a chip that answers a press
  // on a page nobody is editing is an invitation to a write.
  chip.onclick = () => {
    if (!article.classList.contains('editing')) return;
    chip.hidden = true;
    wrap.hidden = false;
    picker.focus();
  };
  // Leaving edit mode puts it away. Otherwise the picker outlives the mode that
  // justified it, and the next reader finds a control the page no longer offers.
  addEventListener('openproj:editing', () => {
    if (!article.classList.contains('editing')) resting();
  });

  picker.onchange = () => {
    if (!picker.value) { resting(); return; }
    losing = null;
    why.hidden = true;
    acts.hidden = false;
    going.textContent = 'Change it';
    // The sentence, written from the choice — and from the OPTION rather than
    // from the value, so the panel says the word the page already drew ("In
    // progress", not `in_progress`). `human` is the table's and the timeline's;
    // this page has never had one, and adding a second copy of a map to write
    // one sentence is how two pages come to disagree about a word.
    //
    // The article is computed rather than carried: `_an` is Python's, the five
    // kinds are the whole vocabulary, and a vowel is a vowel. It exists at all
    // because "a issue" was on screen for a week the day issues joined the
    // ladder.
    const word = picker.selectedOptions[0].textContent.trim();
    into.textContent = `${/^[aeiou]/i.test(word) ? 'an' : 'a'} ${word.toLowerCase()}`;
    ask.hidden = false;
    offerParents(picker.value, into.textContent.replace(/^a/, 'A'));
    (refiling() ? refileTo : ask.querySelector('button.keep')).focus();
  };
  // Leaving the picker without choosing puts the chip back: a press anywhere
  // else, Escape, or Tab. It used to stay a picker until the page left edit
  // mode (jcanton, 2026-12-11). Only while nothing is chosen, because choosing
  // moves focus to Keep it, which is a blur too, and the question is open then.
  const unpicked = () => !picker.value && ask.hidden && !wrap.hidden;
  picker.onblur = () => { if (unpicked()) resting(); };
  picker.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || !unpicked()) return;
    // Here and not further: Escape on this page also ends the editing session,
    // and putting a menu away must not do that.
    event.stopPropagation();
    resting();
    chip.focus();
  });
  document.addEventListener('pointerdown', event => {
    if (unpicked() && !wrap.contains(event.target)) resting();
  });
  ask.querySelector('button.keep').onclick = () => resting();
  ask.onkeydown = event => { if (event.key === 'Escape') resting(); };

  going.onclick = async () => {
    const offline = OUTBOX.needs('Changing the kind');
    if (offline) {
      why.hidden = false;
      why.textContent = offline;
      return;
    }
    going.disabled = true;
    dispatchEvent(new Event('openproj:writing'));
    let committed = null;
    try {
      const body = {base_commit: BASE.value, id: article.id, kind: picker.value};
      if (refiling()) body.parent = refileTo.value === 'none' ? '' : refileTo.value;
      // Only on the second press, and only the list the server itself sent.
      if (losing) body.drops = losing;
      const response = await fetch('/api/rekind', {
        method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify(body),
      });
      const answer = await response.json().catch(() => ({}));
      if (response.status === 409 && Array.isArray(answer.drops)) {
        // Not a refusal so much as the question this gesture could not ask until
        // the server had worked out the answer.
        losing = answer.drops;
        why.hidden = false;
        // `refusal` and not `answer.detail`, which is the shape of the bug
        // `test_no_write_path_reads_a_key_a_conflict_does_not_carry` exists for:
        // a 409 from the STORE answers with a report and no `detail`, and this
        // 409 is not that one — but a call site that knows the difference is a
        // call site that will be wrong the day it stops being true.
        why.textContent = refusal(answer, response.status);
        going.textContent = 'Change it anyway';
        going.disabled = false;
        return;
      }
      if (!response.ok) {
        why.hidden = false;
        why.textContent = refusal(answer, response.status);
        going.disabled = false;
        return;
      }
      committed = answer.commit;
      // The record you were reading has a new id, so this is the one write on
      // this page that has somewhere else to be afterwards.
      location.href = {{ links.record|tojson }} + answer.id;
    } catch (error) {
      why.hidden = false;
      // It does not say "Nothing was changed", which is what stood here and
      // which this code cannot know: a fetch rejects when the ANSWER is lost as
      // readily as when the request never left. A rekind that committed and
      // whose 200 never arrived reached exactly this line — and this write mints
      // a NEW id and retires the old one, so the record this page is about may
      // no longer exist under the address in the bar.
      why.textContent = `Not changed — ${error.message}. Reload this page before `
        + 'pressing Change it again: a rekind that landed has already given this '
        + 'record a new id.';
      going.disabled = false;
    } finally {
      dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
    }
  };
}

// Deleting a record. Two presses and a named record between them, and every
// element found through the article it belongs to rather than by id — this page
// can hold more than one record, and a destructive control resolved by
// `getElementById` is one that acts on whichever record happens to be first.
for (const article of document.querySelectorAll('article.record')) {
  const open = article.querySelector('.editbar button.delete');
  if (!open) continue;
  const ask = article.querySelector('.confirming');
  const why = ask.querySelector('.why');

  // Shown and hidden rather than a `confirm()`. A native dialog cannot say which
  // record it is about in the words this page uses, cannot show the server's
  // reason when the delete is refused, and is the one thing on a page that stops
  // every other script until somebody clicks it.
  const asking = state => {
    ask.hidden = !state;
    open.hidden = state;
    why.hidden = true;
    if (state) ask.querySelector('button.keep').focus();
  };
  open.onclick = () => asking(true);
  ask.querySelector('button.keep').onclick = () => asking(false);
  // Escape backs out of the question, the way it backs out of everything else
  // here. Bound on the panel and not on the document, so it cannot swallow the
  // key from the editor when nothing is being confirmed.
  ask.onkeydown = event => { if (event.key === 'Escape') asking(false); };

  ask.querySelector('button.really').onclick = async () => {
    const acts = ask.querySelector('.acts');
    const offline = OUTBOX.needs('Deleting a record');
    if (offline) {
      why.hidden = false;
      why.textContent = offline;
      return;
    }
    acts.hidden = true;
    // The base commit the page was rendered against, the same one every other
    // write here sends: a delete is a compare-and-swap like the rest, and the
    // server refuses it if somebody has edited the record since this page drew
    // it. Read off the form so there is one answer on the page and not two.
    const base = article.querySelector('input[name=base_commit]').value;
    const also = (ask.dataset.also || '').split(' ').filter(Boolean);
    let answer;
    try {
      answer = await fetch('/api/record/' + encodeURIComponent(article.id), {
        method: 'DELETE',
        headers: {'content-type': 'application/json'},
        // The ids the panel showed, sent back so the question that was answered
        // is the question the server acts on. Somebody filing a task under this
        // pitch while the panel sat open is the whole reason: without this the
        // cascade takes a record it never named.
        body: JSON.stringify({base_commit: base, also: also}),
      });
    } catch (error) {
      acts.hidden = false;
      why.hidden = false;
      // It does not say "Nothing was deleted", which is what stood here and
      // which this code cannot know: a fetch rejects when the ANSWER is lost as
      // readily as when the request never left, so a delete that committed and
      // whose 200 never arrived reached exactly this line. On a protected branch
      // that is the worst possible sentence to be wrong about — it invites a
      // second press at a record that may already be gone, and the cascade takes
      // whatever is filed under it.
      //
      // So: what failed, and where to look. `also` is still in the panel, so the
      // question is unanswered rather than half-answered.
      why.textContent = `Not deleted — ${error.message}. Reload this page before `
        + 'pressing Delete it again: if the first press landed, this record is '
        + 'already gone.';
      return;
    }
    if (answer.ok) {
      // Away, because the page you are on is about a record that no longer
      // exists: staying here would show a 404 on the next reload, and reloading
      // it is what the shell does when it hears the commit.
      //
      // **Where the back link would have taken you** — jcanton, 2026-08-26: "the
      // back path after edit/delete sometimes simply goes back to the main page,
      // would be nice if it sent always to the previous page". This was the
      // place it did not. It went to the landing deliberately, on the argument
      // that a deleted issue's reader sent to the table lands on a plan view
      // that never showed it; but the remembered origin is not the table, it is
      // the view they were actually standing on, and it is never this record's
      // own page because a record page does not stamp one.
      //
      // The landing stays as the fallback, for the tab that has no origin —
      // a record opened in a new tab, or reached by typing the address.
      // `cameFrom` is the shell's, and it is the same read the back link makes.
      const back = typeof cameFrom === 'function' ? cameFrom() : null;
      location.href = back ? back.href : {{ links.records|tojson }};
      return;
    }
    // Refused, and the reason is the useful part: "pitch-b20000 cannot be
    // deleted while task-c00001, task-c00002 and task-c00003 are filed under it"
    // is the difference between a button that does not work and a plan that says
    // what to do next.
    //
    // Through the shell's `refusal`, and not the hand-written
    // `said.detail || said.conflict` this used to be. The reason is NOT that it
    // got an answer wrong today: `DELETE /api/record/{id}` answers 409 with
    // either a rule's `detail` or the store's `conflict` and never both, and it
    // never sends a `problems` list — the only two routes that do are
    // `/api/promote` and `POST /api/record`. What that reading got wrong was
    // only the empty-body fallback, "The server refused: 409" where `refusal`
    // says what a 409 means.
    //
    // The reason is that it was a call site deciding for itself what a refusal
    // holds, which is the whole defect this branch exists to end — `refusal` had
    // just learned that a 409 has two shapes, and this line would not have
    // learned it. It also stood outside the sweep in `tests/test_writes.py` that
    // exists to catch exactly that: the sweep matched the literal `answer.detail`
    // and this one is called `said`, so it sat under a green suite. The sweep now
    // matches the KEY off any receiver, and the mutation test beside it holds
    // this very line out as one of the two it must go on seeing.
    acts.hidden = false;
    why.hidden = false;
    const said = await answer.json().catch(() => ({}));
    why.textContent = refusal(said, answer.status);
  };
}

// What the status now on this form demands and the form has not got — the same
// question the table's panel asks of a row, asked of this page, so that there is
// ONE rule and not one per surface. `data-required-at` is `required_at()`, which
// the model derives by running its own status gates over a blank record rather
// than restating them, so all three surfaces are reading the gate itself.
//
// **A date is filled in rather than complained about**, which is what makes this
// an ask and not a refusal. Marking a record done demands the day it ended, that
// day is almost always today, and the control is already on screen — so the
// answer is offered in the box it belongs in, the counter in the bar goes up by
// one, and a second press commits it. Somebody who finished on Friday changes
// four characters instead of being told what they have not done.
//
// Anything else is named and nothing else happens. There is no value a form may
// invent for an owner, an appetite or a reviewer, and a prefill there would
// commit a guess. The words are the page's own labels, via `labelOf`, because
// `person_weeks` in a sentence sends somebody looking for a field that is
// labelled Appetite.
//
// **Asked only of a press that MOVES the status**, which is the same trigger the
// table has — `saveCell` asks when the cell being written is the status cell —
// and it is not a nicety. A record can already be standing at a status whose
// gate it fails: a plan in git is a fact, and `in_progress` with nobody assigned
// is one of the shapes the fixture corpus carries on purpose. Asked of the
// STATE, this would stand in front of every save on such a record — a retitle, a
// tag, a paragraph of the shaping document — naming a field nobody was editing,
// which is the state-versus-delta failure the past-date refusal in `web.py`
// learned the expensive way. What a record that merely stands there earns is the
// blocker `validate_all` already reports beside it.
//
// Returns whether the save must stop here. It stops on the press that filled a
// box as well as on the press that could not: a value the page wrote is a value
// nobody has read yet, and committing it unseen is the prefill deciding rather
// than offering.
//
// **And the done-without-a-PR question is put first**, through the doors' one
// seam (`answerHere`), before any date is offered: a waiver it answers yes to
// goes into `fields`, and Cancel stops the save. A promise only while that
// question is up; otherwise the answer, in the same turn as the press.
function stillNeeded(fields) {
  if (!('status' in fields)) return false;
  const status = FORM.querySelector('[name=status]')?.value || OPENS;
  const gated = [];
  for (const control of FORM.querySelectorAll('[data-required-at]')) {
    // A field this kind does not have is not empty, it is absent — the same
    // skip `createRecord` makes, for the same reason.
    if (control.closest('[data-kinds]')?.hidden) continue;
    if (!control.dataset.requiredAt.split(' ').includes(status)) continue;
    // A waived field is the escape hatch from its rule, honoured here exactly as
    // `markRequired` honours it: otherwise this is a nag.
    if (waivedOn(FORM, control.name)) continue;
    const value = read(control);
    if (!(value === null || (Array.isArray(value) && !value.length))) continue;
    gated.push(control);
  }
  const gate = answerHere(gated.map(control => control.name), status);
  return gate instanceof Promise
    ? gate.then(answer => offerTheRest(fields, gated, answer, status))
    : offerTheRest(fields, gated, gate, status);
}

// What `stillNeeded` does once the question, if there was one, is answered:
// offer today in a gated date box, name what no box can be prefilled with, and
// say whether the save stops here.
function offerTheRest(fields, gated, gate, status) {
  if (!gate) {
    announce('not saved');
    return true;
  }
  if (gate.waived) fields[WAIVERS[NO_PR_FIELD]] = true;
  const filled = [];
  const missing = [];
  let first = null;
  for (const control of gated) {
    if (!gate.rest.includes(control.name)) continue;
    if (control.dataset.type === 'date') {
      control.value = today();
      filled.push(labelOf(control));
      first = first || control;
    } else {
      missing.push(labelOf(control));
    }
  }
  if (!filled.length && !missing.length) return false;
  if (filled.length) {
    // The counter in the commit bar counts what has been typed and not saved,
    // and this page just typed something. Without this the bar says one change
    // while the form holds two, and Reset would put back a date nobody could
    // see had been added.
    dirty();
    // The box this press actually wrote in, not the first date control on the
    // form: the keyboard has to land where the value somebody is being asked to
    // check is, and a query would answer with whichever gated date came first in
    // the page.
    first.focus();
  }
  // The words on the page, not the words in the file. `data-word` is kept
  // current by the hill for exactly this — see `choose` in `hill.py` — so this
  // says "In progress" where the frontmatter says `in_progress`.
  const said = FORM.querySelector('[name=status]')?.dataset.word || status;
  announce([
    filled.length ? `${filled.join(', ')} set to today — check it and press Save again` : '',
    missing.length ? `still needed at ${said}: ${missing.join(', ')}` : '',
  ].filter(Boolean).join('. '));
  return true;
}

// A yes to the done-without-a-PR question this page has not written yet, as the
// status it was given for. Kept across the press that stops to offer the end
// date, so the press after it does not ask again; dropped by Reset and by the end
// of the session, and spent when a save lands (`savedHere`).
let WAIVING = null;
addEventListener('openproj:reverted', () => { WAIVING = null; });
addEventListener('openproj:session', event => { if (!event.detail) WAIVING = null; });

// The doors' one seam (`gateAnswered`, the shell), for this page's two: Save and
// Create. A yes already given for this status answers without asking.
function answerHere(names, status) {
  const ask = () => WAIVING === status
    ? Promise.resolve(true)
    : askNoPr(document.getElementById('save'));
  const kept = gate => {
    WAIVING = gate && gate.waived ? status : null;
    return gate;
  };
  const gate = gateAnswered(names, ask);
  return gate instanceof Promise ? gate.then(kept) : kept(gate);
}

// What both save paths do with the fields a commit took, and the flag that says
// the read view is now behind: see `STALE` in `_VIEWS`. The fields the request
// SENT and not what the form holds now, for the reason the body is: a field
// changed while the save was in the air is still unsaved.
function savedHere(fields, body) {
  for (const [name, value] of Object.entries(fields || {})) {
    ORIGINAL[name] = JSON.stringify(value);
  }
  // A waiver no box carries is now what the record holds, so the next press
  // that moves the status back is not asked again — `missingFor` (`table.py`)
  // reads the same switch off the row. The marks follow only when one moved.
  const held = (FORM.dataset.waived || '').split(' ').filter(Boolean);
  const landed = Object.values(WAIVERS)
    .filter(name => fields && fields[name] === true && !held.includes(name)
                    && !FORM.querySelector(`[name="${name}"]`));
  if (landed.length) {
    FORM.dataset.waived = [...held, ...landed].join(' ');
    WAIVING = null;
    markRequired(FORM);
  }
  readViewBehind(body);
  dirty();
  // The session was left while this was in the air, so the read view is on the
  // screen already and `freshen` ran before there was anything to freshen.
  if (VIEW === 'view') freshen();
}

// What a save that landed does to this page, whether it was answered at once
// or sent later from the shell's `OUTBOX`. One copy, because the two must agree
// about the base, the baseline and the draft, or the save after a kept one
// collides with it.
function settle(answer, fields, body) {
  const committed = answer.commit;
  const box = document.getElementById('conflict');
  // A save that landed from this page answers a kept edit the shell could not
  // send: the list under the pill says so, and this is where it comes true.
  const held = OUTBOX.all()[FORM.dataset.id];
  if (held && held.state !== 'waiting') OUTBOX.forget(FORM.dataset.id);
  // **In place only when this page already holds what was committed**, and
  // there are two ways it may not. A MERGE wrote somebody else's paragraph
  // into the file beside ours, and it is not in the box: taking what was sent
  // as the baseline would make the next save, against this very commit,
  // write the box verbatim and take their paragraph out without a conflict.
  // And a page that has been in a ROOM keeps a document of its own under the
  // box, which this commit went round; on the next reconnect the room adds
  // HEAD to a document that already holds the same lines, and commits both
  // copies. Both are what the reload was quietly curing, so both still reload
  // — into the view and onto the line, which is what `keepView` is for.
  if (answer.outcome === 'merged' || COEDIT.joined()) {
    // A keystroke made while this was in the air goes across as a draft on
    // the base it was typed on, so saving it merges it with what landed
    // instead of writing over the paragraph that did.
    if (SURFACE.text() === (body === null ? ORIGINAL_BODY : body)) forgetDraft();
    else writeDraft();
    keepView();
    location.reload();
    return;
  }
  // Where you are, and no reload: see `STALE` in `_VIEWS`. The base and the
  // body move together, as `BASELINE`'s comment requires, and the body is the
  // one this request SENT — a keystroke made while it was in the air is not
  // committed, and the counter has to go on saying so.
  BASE.value = committed;
  BASELINE = committed;
  if (body !== null) ORIGINAL_BODY = body;
  // And a draft of that keystroke is rewritten on the new base, or restoring
  // it later would say somebody else had changed the record — this person did.
  if (SURFACE.text() === ORIGINAL_BODY) forgetDraft();
  else writeDraft();
  box.hidden = true;
  savedHere(fields, body !== null);
  announce('saved');
}

// --- a kept edit that clashed ----------------------------------------------
//
// The shell sent an edit this browser kept while the network was away, and the
// store refused it because somebody changed the same places first. The pill's
// list sends the reader here, and this panel shows each clash the store found —
// a field's two values, or a stretch of the shaping document as each side left
// it — with a side to keep for each. The clashes come from the server
// (`/api/clashes`), off the merge a save makes, so nothing here decides what
// collides. The resolution is an ordinary save against the commit the panel
// was drawn at: if that moves again first, the panel is drawn again.
const RESOLVE = document.getElementById('resolve');

function keptWord(value) {
  if (value === null || value === undefined || value === '') return '—';
  if (Array.isArray(value)) return value.map(keptWord).join(', ');
  return typeof value === 'string' ? cardWord(value) : String(value);
}

function fieldLabel(key) {
  const control = FORM.querySelector(`[name="${key}"]`);
  const label = control && control.labels && control.labels[0];
  return (label && label.textContent.trim()) || key;
}

function sideChoice(group, index, stored, yours, block) {
  const set = document.createElement('fieldset');
  const legend = document.createElement('legend');
  legend.textContent = group;
  set.append(legend);
  for (const [side, said, text] of [['stored', 'Keep what is stored', stored],
                                    ['yours', 'Keep yours', yours]]) {
    const label = document.createElement('label');
    const radio = document.createElement('input');
    radio.setAttribute('type', 'radio');
    radio.setAttribute('name', `resolve-${index}`);
    radio.setAttribute('value', side);
    radio.required = true;
    // A drawing is shown, not quoted: `block` 'image' makes `text` its address.
    const shown = document.createElement(block === 'image' ? 'img' : block ? 'pre' : 'span');
    if (block === 'image') {
      shown.setAttribute('src', text);
      shown.setAttribute('alt', side === 'stored' ? 'The stored drawing' : 'Your drawing');
    } else {
      shown.textContent = text;
    }
    label.append(radio, ` ${said}: `, shown);
    set.append(label);
  }
  return set;
}

async function askClashes(entry, keep) {
  // A parked commit is named and the server reads it; a kept edit is sent.
  const asking = entry.parked
    ? {parked: entry.parked, keep: keep || {}}
    : {base_commit: entry.base, fields: entry.fields, body: entry.body, keep: keep || {}};
  try {
    const response = await fetch(`/api/clashes/${encodeURIComponent(FORM.dataset.id)}`, {
      method: 'POST', headers: {'content-type': 'application/json'},
      body: JSON.stringify(asking),
    });
    const answer = await answerOf(response);
    if (!response.ok) return {refused: refusal(answer, response.status)};
    return answer;
  } catch (error) {
    return {refused: `the clashes could not be read — ${error.message}`};
  }
}

// A commit this laptop's server parked on a stranded branch because it clashed
// on the way to the remote: the other thing this panel settles. Asked of the
// server, which knows what it parked; on the team's openproj the list is empty.
// Only a laptop's server parks anything a person here can settle, so it is
// asked only once `/api/me` has said this is one.
let ON_A_LAPTOP = false;

async function parkedHere(id) {
  if (!ON_A_LAPTOP) return null;
  try {
    const response = await fetch('/api/parked');
    if (!response.ok) return null;
    const all = await response.json();
    const found = (Array.isArray(all) ? all : []).find(one => (one.records || []).includes(id));
    return found ? {parked: found.sha, branch: found.branch, state: 'parked',
                    drawings: found.drawings || []} : null;
  } catch (error) {
    return null;
  }
}

async function resolveKept() {
  if (!RESOLVE || CREATING) return;
  const id = FORM.dataset.id;
  let entry = OUTBOX.all()[id];
  if (!entry || entry.state === 'waiting') entry = await parkedHere(id);
  if (!entry) {
    RESOLVE.hidden = true;
    return;
  }
  // A redraw is committed alone, so a parked one has no record fields to ask about
  if (entry.parked && entry.drawings && entry.drawings.length) {
    resolveDrawings(entry);
    return;
  }
  const found = await askClashes(entry);
  // What "yours" is: a kept edit's own fields and body, or what the server
  // read out of the parked commit.
  if (entry.parked) {
    entry = {...entry, fields: found.yours_fields || {}, body: found.yours_body ?? null};
  }
  const head = document.createElement('h2');
  head.id = 'resolve-head';
  head.textContent = entry.parked
    ? `A change made on this laptop was parked on ${entry.branch}`
    : 'Your kept edit was not sent';
  const said = document.createElement('p');
  const form = document.createElement('form');
  const go = document.createElement('button');
  go.type = 'submit';
  const drop = document.createElement('button');
  drop.type = 'button';
  drop.textContent = 'Discard my edit';
  // Two presses, as in the pill's list: for a parked commit this deletes the
  // only copy of it the remote holds.
  drop.onblur = () => { drop.dataset.armed = ''; drop.textContent = 'Discard my edit'; };
  drop.onclick = async () => {
    if (drop.dataset.armed !== 'yes') {
      drop.dataset.armed = 'yes';
      drop.textContent = 'Press again to discard';
      return;
    }
    if (entry.parked) {
      await settleParked(entry.parked);
    } else {
      OUTBOX.forget(id);
    }
    RESOLVE.hidden = true;
    announce('Your kept edit to this record was discarded.');
  };
  RESOLVE.replaceChildren(head, said);
  RESOLVE.hidden = false;
  if (found.refused) {
    said.textContent = `${entry.reason || ''} ${found.refused}`.trim();
    RESOLVE.append(drop);
    return;
  }
  if (found.gone) {
    said.textContent = 'This record was deleted after your edit was kept, so there '
      + 'is nothing to apply it to. Restore it in git if it should not have gone.';
    RESOLVE.append(drop);
    return;
  }
  const clashed = found.fields.length + found.lines.length;
  if (!clashed) {
    said.textContent = 'What clashed has changed since, and your edit now goes in '
      + 'without a clash.';
    go.textContent = 'Send it';
    go.type = 'button';
    go.onclick = () => {
      OUTBOX.keep(id, entry.name, entry.base, {}, null);
      RESOLVE.hidden = true;
      sendKept();
    };
    RESOLVE.append(go, ' ', drop);
    return;
  }
  said.textContent = `Somebody changed ${clashed === 1 ? 'the same place' : 'the same places'} `
    + 'first. Choose a side for each; everything else you kept goes in as it is.';
  found.fields.forEach((clash, index) => {
    form.append(sideChoice(fieldLabel(clash.key), `f${index}`,
                           keptWord(clash.stored), keptWord(clash.yours), false));
  });
  found.lines.forEach((clash, index) => {
    form.append(sideChoice(`Shaping document, ${clash.where}`, `b${index}`,
                           clash.stored, clash.yours, true));
  });
  go.textContent = 'Save my choices';
  form.append(go, ' ', drop);
  form.onsubmit = async event => {
    event.preventDefault();
    const pick = name => {
      const chosen = [...form.querySelectorAll(`input[name="resolve-${name}"]`)]
        .find(radio => radio.checked);
      return chosen ? chosen.value : null;
    };
    const keep = {};
    found.lines.forEach((clash, index) => { keep[index] = pick(`b${index}`); });
    const fields = {...entry.fields};
    found.fields.forEach((clash, index) => {
      if (pick(`f${index}`) === 'stored') delete fields[clash.key];
    });
    const settled = entry.body === null ? {body: null, head: found.head}
                                        : await askClashes(entry, keep);
    if (settled.refused || (entry.body !== null && typeof settled.body !== 'string')) {
      said.textContent = settled.refused || 'Choose a side for every clash first.';
      return;
    }
    go.disabled = true;
    dispatchEvent(new Event('openproj:writing'));
    let committed = null;
    try {
      const response = await fetch(`/api/record/${encodeURIComponent(id)}`, {
        method: 'PATCH', headers: {'content-type': 'application/json'},
        body: JSON.stringify({base_commit: settled.head, fields, body: settled.body}),
      });
      const answer = await answerOf(response);
      if (!response.ok) {
        // Moved again while the panel was open: drawn again from the new tip.
        announce(refusal(answer, response.status));
        go.disabled = false;
        if (response.status === 409) resolveKept();
        return;
      }
      committed = answer.commit;
      if (entry.parked) await settleParked(entry.parked);
      else OUTBOX.forget(id);
      keepView();
      location.reload();
    } catch (error) {
      said.textContent = `Not saved — ${error.message}. Your choices are still here; `
        + 'press Save my choices again.';
      go.disabled = false;
    } finally {
      dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
    }
  };
  RESOLVE.append(form);
}
// A redraw this laptop parked because the drawing changed on the remote first.
// Two PNGs have no lines to merge, so it is one or the other, and "yours" goes
// in through the drawing's own save, naming the stored blob it replaces.
function resolveDrawings(entry) {
  const head = document.createElement('h2');
  head.id = 'resolve-head';
  head.textContent = `A drawing changed on this laptop was parked on ${entry.branch}`;
  const said = document.createElement('p');
  const form = document.createElement('form');
  const go = document.createElement('button');
  go.type = 'submit';
  go.textContent = 'Save my choices';
  RESOLVE.replaceChildren(head, said);
  RESOLVE.hidden = false;
  const kept = entry.drawings.filter(one => one.stored);
  if (!kept.length) {
    said.textContent = 'This drawing was deleted after you changed it, so there is '
      + 'nothing to put your version on. Restore it in git if it should not have gone.';
    go.type = 'button';
    go.textContent = 'Discard my drawing';
    go.onclick = async () => {
      await settleParked(entry.parked);
      RESOLVE.hidden = true;
      announce('Your parked drawing was discarded.');
    };
    RESOLVE.append(go);
    return;
  }
  said.textContent = 'Somebody changed the same drawing first. Keep one of the two; '
    + 'the other is gone once you save.';
  const yours = one => `/api/parked/${encodeURIComponent(entry.parked)}/drawings/`
    + `${encodeURIComponent(one.id)}.png`;
  kept.forEach((one, index) => {
    form.append(sideChoice(`Drawing ${one.id}`, `d${index}`,
                           `/drawings/${encodeURIComponent(one.id)}.png`, yours(one), 'image'));
  });
  form.append(go);
  form.onsubmit = async event => {
    event.preventDefault();
    const picks = kept.map((one, index) => [...form.querySelectorAll(
      `input[name="resolve-d${index}"]`)].find(radio => radio.checked));
    if (picks.some(pick => !pick)) {
      said.textContent = 'Choose a side for every drawing first.';
      return;
    }
    go.disabled = true;
    dispatchEvent(new Event('openproj:writing'));
    let committed = null;
    try {
      for (const [index, one] of kept.entries()) {
        if (picks[index].value !== 'yours') continue;
        const mine = await fetch(yours(one));
        if (!mine.ok) throw new Error('your drawing could not be read back');
        const response = await fetch(`/api/drawing/${encodeURIComponent(one.id)}`, {
          method: 'PUT',
          headers: {'content-type': 'image/png', 'if-match': `"${one.stored}"`},
          body: await mine.blob(),
        });
        const answer = await answerOf(response);
        if (!response.ok) {
          // Redrawn again while the panel was open: offered again from the new one
          announce(refusal(answer, response.status));
          go.disabled = false;
          if (response.status === 409) resolveKept();
          return;
        }
        committed = answer.commit;
      }
      await settleParked(entry.parked);
      keepView();
      location.reload();
    } catch (error) {
      said.textContent = `Not saved — ${error.message}. Your choices are still here; `
        + 'press Save my choices again.';
      go.disabled = false;
    } finally {
      dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
    }
  };
  RESOLVE.append(form);
}

// The parked commit is settled: its branch goes from the remote on the pusher's
// next pass, which on GitHub closes its pull request too. Announced like a
// write, because it is one on the remote's side.
async function settleParked(sha) {
  dispatchEvent(new Event('openproj:writing'));
  try {
    await fetch(`/api/parked/${encodeURIComponent(sha)}/settled`, {
      method: 'POST', headers: {'content-type': 'application/json'}, body: '{}',
    });
  } catch (error) {
    // The branch stays parked and the panel will offer it again; nothing lost.
  } finally {
    dispatchEvent(new CustomEvent('openproj:wrote', {detail: null}));
  }
}

addEventListener('openproj:outbox', resolveKept);
addEventListener('openproj:me', event => {
  if (!event.detail || event.detail.auth !== 'local') return;
  ON_A_LAPTOP = true;
  resolveKept();
});
resolveKept();

// What this page kept in the shell's `OUTBOX`, so that the send can tell an
// edit this page holds from one kept by another tab or before a reload. Only the
// first may settle in place: `savedHere` makes what was sent the baseline, and
// over a form that never showed those values the next Save would send the old
// ones back as a change.
const KEPT_HERE = {fields: new Set(), body: false};

// By the title the plan holds, not the one being typed: the list under the pill
// names records the way every other page does.
function recordName() {
  try {
    return JSON.parse(ORIGINAL.title) || FORM.dataset.id;
  } catch (error) {
    return FORM.dataset.id;
  }
}

addEventListener('openproj:sent', event => {
  const {id, answer, entry} = event.detail;
  if (CREATING || id !== FORM.dataset.id) return;
  const ours = BASE.value === entry.base
    && Object.keys(entry.fields).every(name => KEPT_HERE.fields.has(name))
    && (entry.body === null || KEPT_HERE.body);
  KEPT_HERE.fields.clear();
  KEPT_HERE.body = false;
  if (ours) {
    settle(answer, entry.fields, entry.body);
    return;
  }
  // Not this page's to settle, and never a reload over unsaved work. A page
  // opened again while the edit waited holds it as a restored draft, which is
  // the sent body exactly and is not unsaved work any more.
  let onlyTheSent = false;
  try {
    onlyTheSent = !Object.keys(changed()).length && SURFACE.text() === entry.body;
  } catch (error) { /* a field that does not read is unsaved work */ }
  if (!window.unsaved() || onlyTheSent) {
    forgetDraft();
    keepView();
    location.reload();
    return;
  }
  announce('An edit to this record kept in this browser was just sent. '
           + 'Save or discard what is here, then reload to see it.');
});

async function save() {
  // One button, two verbs: a record that exists is PATCHed with what changed;
  // a record that does not exist yet is POSTed whole. The branch is the entire
  // difference between the two modes' write paths — everything around it,
  // Cmd+S included, is shared.
  if (CREATING) { await createRecord(); return; }
  let fields;
  try {
    fields = changed();
  } catch (error) {
    announce(error.message);
    return;
  }
  // Before either write path, and therefore before the room's as well. `save()`
  // hands the form to `COEDIT.save(fields)` whenever the socket is up, which is
  // the ordinary case — so a check written after that branch would be a check on
  // the surface nobody uses, which is exactly how a start date typed into the
  // past came to be refused by one door and committed by the other.
  const stops = stillNeeded(fields);
  if (stops instanceof Promise ? await stops : stops) return;
  // The tables, aligned as an edit this person made, before either write path
  // reads the body: in a room the splices go up the socket ahead of the save
  // frame, and without one the PATCH sends what the box now holds. After the
  // check above and not before it, so a save that stops there has not edited
  // the document either.
  //
  // **And only in an edit session.** Ctrl-S reaches `save()` from the reading
  // view as well, where the box is hidden and nothing has been typed; aligning
  // there turned "nothing changed" into a commit of a reformat the reader never
  // saw, of a file they never opened.
  if (FORM.closest('article.record').classList.contains('editing')) alignForSave(SURFACE);
  // While a room is live the body is not this tab's to send: it is the room's,
  // and Save is one commit made over the socket against the room's base, with
  // the fields from this form. Sending both down this path would be two commits
  // for one press, and the second would be racing the first.
  if (COEDIT.live()) { COEDIT.save(fields); return; }
  const body = SURFACE.text() === ORIGINAL_BODY ? null : SURFACE.text();
  if (!Object.keys(fields).length && body === null) {
    announce('nothing changed');
    return;
  }

  announce('saving…');
  // The shell's banner has to know a write is in the air before it starts: the
  // server announces a commit to the event stream before it answers the request
  // that made it, so the news of your own save can arrive before you know its
  // sha. Without this, saving this page told you this page had just been changed
  // by somebody else.
  dispatchEvent(new Event('openproj:writing'));
  let committed = null;
  try {
    const response = await fetch(`/api/record/${encodeURIComponent(FORM.dataset.id)}`, {
      method: 'PATCH', headers: {'content-type': 'application/json'},
      body: JSON.stringify({
        base_commit: BASE.value, fields, body,
        ...(ACCEPTED.size && body !== null ? {accepts: [...ACCEPTED]} : {}),
      }),
    });
    const answer = await answerOf(response);
    const box = document.getElementById('conflict');
    if (response.status === 409) {
      // Into its own box, never into the textarea: text pasted into the editing
      // surface is text somebody saves back.
      box.hidden = false;
      box.textContent = refusal(answer, 409);
      announce('not saved');
      return;
    }
    if (!response.ok) { announce(refusal(answer, response.status)); return; }
    committed = answer.commit;
    // The panel redraws itself on the comments news the save broadcasts when an
    // accept went with it; nothing to ask for here.
    ACCEPTED.clear();
    settle(answer, fields, body);
  } catch (error) {
    // The same missing `catch` as the uploader's, and worse, because this is the
    // path everybody walks. `announce('saving…')` above puts a word in the live
    // region that only the answer takes back out; with the rejection escaping,
    // the page went on saying "saving…" for ever, with Save still enabled and
    // nothing anywhere to say whether the work had landed.
    //
    // And it does not claim to know. A fetch rejects when the answer is lost as
    // readily as when the request never left, so "nothing was sent" would be a
    // guess. Pressing Save again is the whole of the recovery either way: the
    // draft is still in this browser, `BASE.value` still holds the commit this
    // page was rendered at, and the second press sends the same fields and the
    // same body against it — `_merge_frontmatter` skips every key whose stored
    // value already equals the one being sent, and `_merge_body` does the same
    // with the prose, so a save that did land merges with itself and answers 200.
    // It is NOT refused, and this sentence used to promise that it would be.
    //
    // **Unless the network is what went.** Then the same edit is kept in this
    // browser and sent for you when it is back (`OUTBOX`, the shell), which is
    // the press-again above done by the page instead of by a person in a tunnel.
    // The draft goes on holding the body, so the box survives a reload either way.
    if (committed === null && OUTBOX.lost(error)
        && OUTBOX.keep(FORM.dataset.id, recordName(), BASE.value, fields, body)) {
      for (const name of Object.keys(fields)) KEPT_HERE.fields.add(name);
      if (body !== null) KEPT_HERE.body = true;
      writeDraft();
      announce(`not saved yet — ${OUTBOX.said}.`);
      return;
    }
    announce(`not saved — ${error.message}. Press Save again: it sends the same `
             + 'edit against the same base, so a save that did land is not '
             + 'written twice.');
  } finally {
    // Announced even when refused, or one 409 leaves every event after it held
    // back and the banner never appears again.
    dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
  }
}



// The create half of Save, from the page this one absorbed: collect every
// visible field, check the gates the labels are marked from, POST once, land
// on the record that now exists. One drift from the absorbed copy: the title
// box sits inside `<form>` here, so the field loop collects `title` too — the
// explicit `TITLED` line below then overwrites it with the same trimmed value.
async function createRecord() {
  const fields = {kind: KIND.value};
  // `OPENS` and not a word typed here: it is declared once beside `markRequired`
  // in `_REQUIRED_JS`, which this script already depends on for `labelOf`, and
  // it is the model's own opening status. Two hand-written copies of one default
  // is how the form comes to check the gates of a status the server will not
  // give the record it is about to create.
  const status = FORM.querySelector('[name=status]')?.value || OPENS;
  const gated = [];
  for (const control of FORM.querySelectorAll('[data-type]')) {
    // A field this kind does not have is not empty, it is absent — sending it
    // would ask the server to set an attribute the model does not define.
    if (control.closest('[data-kinds]')?.hidden) continue;
    let value;
    try { value = read(control); } catch (error) { announce(error.message); return; }
    const empty = value === null || (Array.isArray(value) && !value.length);
    // The same gates the labels are marked from, so what the form refuses and
    // what it warned you about cannot be two different lists.
    const gates = control.dataset.requiredAt;
    if (gates && empty && !waivedOn(FORM, control.name) && gates.split(' ').includes(status))
      gated.push(control);
    if (!empty) fields[control.name] = value;
  }
  // The question first, as at Save: a record can be created done with nothing
  // merged, if somebody says so, and the rest is refused by name after it.
  let gate = answerHere(gated.map(control => control.name), status);
  if (gate instanceof Promise) gate = await gate;
  if (!gate) {
    announce('not created');
    return;
  }
  if (gate.waived) fields[WAIVERS[NO_PR_FIELD]] = true;
  const missing = gated.filter(control => gate.rest.includes(control.name)).map(labelOf);
  if (TITLED.value.trim()) fields.title = TITLED.value.trim(); else missing.push('Title');
  if (missing.length) {
    // The words on the page, not the words in the file: `person_weeks` is what
    // git holds, and a refusal that names it sends somebody looking for a
    // field with that label.
    const chosen = FORM.querySelector('[name=status]');
    PROBLEMS.hidden = false;
    // `replaceChildren` with one line of text, not `innerHTML`: every word in
    // this sentence comes off the page, and the page's fields hold whatever
    // the plan holds. There is no markup wanted here at all, so none is built.
    const line = document.createElement('li');
    line.textContent = 'still needed at status '
      + `${chosen?.selectedOptions[0]?.textContent.trim() || status}: `
      + missing.join(', ');
    PROBLEMS.replaceChildren(line);
    return;
  }
  // The create form's Save is an explicit save as well, so it aligns too — here,
  // after every refusal above, for the rule `save()` keeps: a save that was
  // refused has not edited the document.
  // Before the tables are aligned, so a create that does not go leaves the
  // document exactly as typed.
  const offline = OUTBOX.needs('Creating a record');
  if (offline) {
    PROBLEMS.hidden = false;
    const line = document.createElement('li');
    line.textContent = offline;
    PROBLEMS.replaceChildren(line);
    return;
  }
  alignForSave(SURFACE);
  // The shell's banner is told before the request goes and the sha after,
  // because the server announces a commit to the event stream before it
  // answers the request that made it.
  dispatchEvent(new Event('openproj:writing'));
  let committed = null;
  try {
    const response = await fetch('/api/record', {
      method: 'POST', headers: {'content-type': 'application/json'},
      body: JSON.stringify({
        base_commit: BASE.value, fields,
        body: SURFACE.text() || '',
      }),
    });
    const answer = await answerOf(response);
    if (!response.ok) {
      // The client check is a courtesy; this is the truth, and swallowing it
      // leaves somebody staring at a form that looks fine. Built as text
      // nodes, because `answer.detail` quotes back whatever key was posted.
      PROBLEMS.hidden = false;
      PROBLEMS.replaceChildren(...refusals(answer, response.status).map(text => {
        const item = document.createElement('li');
        item.textContent = text;
        return item;
      }));
      return;
    }
    committed = answer.commit;
    location.href = {{ links.record|tojson }} + answer.id;
  } catch (error) {
    // The connection went while the request was in the air. This was `try` and
    // `finally` with no `catch`, so a rejection here escaped unhandled and the
    // form simply sat there — no navigation, nothing in the problem list, and a
    // shaping document somebody had just written with nowhere to say whether it
    // had been kept.
    //
    // Into `PROBLEMS`, where every other refusal on this form is drawn, and as a
    // text node, because `error.message` is the browser's string and this list
    // is built with `textContent` for exactly that reason.
    //
    // No claim about what reached the server. A fetch rejects when the answer is
    // lost as readily as when the request never left, and unlike a save this
    // press MINTS a record — so the honest advice is to look before pressing
    // again rather than to press again.
    //
    // **The Records list and not the table**, which is what this said and which
    // is wrong for two of the kinds this one form creates. `/new?kind=issue` and
    // `/new?kind=note` come through here, and an unplanned record is never on
    // `/table` —
    // `test_an_unplanned_record_is_on_its_own_page_and_the_landing_and_nowhere_else`
    // asserts exactly that, and names the landing as the page that does show it.
    // `/` is every record of every kind, so it is the one page this sentence can
    // name without asking which kind was being made.
    PROBLEMS.hidden = false;
    const line = document.createElement('li');
    line.textContent = `Not created — ${error.message}. Nothing here has been lost: `
      + 'check the Records list before pressing Create again, because a second '
      + 'press that both landed would make two records.';
    PROBLEMS.replaceChildren(line);
  } finally {
    // Announced even when refused, or one rejected form leaves every later
    // event held back and the banner never appears again.
    dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
  }
}

document.getElementById('save').onclick = save;
addEventListener('keydown', event => {
  // Folded, or Caps Lock turns the key off
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
    event.preventDefault();
    save();
  }
});

// One Save is one commit, so an unsaved draft is the only thing git cannot get
// back. It survives a closed tab and is dropped the moment it is committed.
//
// Stored with the commit it was written on top of, and not as bare text. A
// draft restored into a page rendered an hour later paired hour-old text with
// today's `base_commit`, so `store.write` compared the two things that agreed,
// found nothing to refuse, and committed a body that reverted whoever had saved
// in between — no 409, no conflict report, their paragraph simply gone. The
// base travels with the text, which is what makes the save that follows a
// restore a compare-and-swap against the right commit: a merge where the edits
// do not overlap, and the same 409 and the same report as every other write
// path where they do.
// Ask 7, and the whole of it: a throttle with a ceiling, and a receipt.
//
// It used to be written on every keystroke — a whole document serialised and
// pushed into `localStorage`, synchronously, on the main thread, per character.
// The interval is settable because that is what was asked for; it has a ceiling
// because a settable one otherwise lets somebody set their own floor coarser
// than the thing that backstops it (`DRAFT_SECONDS`, where the offers are, says
// which thing and why).
//
// **Nothing here reaches git on a timer**, and that is the part of ask 7 that
// was answered with a no. A draft lives in this browser. The only writers to the
// repository are Save and — while somebody else is in the document — the room's
// own commit once everybody has been quiet, which is what `#draftevery`'s title
// says out loud rather than leaving somebody to assume one or the other.
//
// Leading edge and trailing edge both, which is what makes it a throttle rather
// than a debounce. The first keystroke of a burst is written at once, so a tab
// closed a second after somebody starts typing still holds their sentence; the
// last one is written when the interval is up. A debounce is the version that
// writes nothing at all while somebody types steadily for a minute, which is
// exactly the person this feature exists for.
const RECEIPT = document.getElementById('draftsaved');
let draftMs = EDITOR.autosave * 1000;
// Two clocks, and they mean different things. `draftWritten` is when a draft
// last LANDED, which is the only thing `sayDraft` may count from — a receipt
// reading "draft saved 4s ago" over a store that refused the write is this
// application claiming somebody's writing is somewhere it is not, so a refusal
// has to put it back to zero. `draftTried` is when the last ATTEMPT was made,
// which is what the throttle is throttling.
//
// One variable for both is the bug: with the store refusing, `draftWritten` was
// zeroed on every refusal and then read as "when the last write happened", so
// `wait` came out at about minus fifty-seven years and every keystroke re-entered
// `remembered.set` — a synchronous `setItem`, a throw and a catch, per character,
// on the main thread, in exactly the browser the throttle was worth adding for.
// The `if (!draftRefused)` guard suppressed the announcement, never the work.
let draftWritten = 0;
let draftTried = 0;
let draftTimer = 0;
let draftTicker = 0;
let draftRefused = false;

function sayDraft() {
  // `#draftsaved` is not in the creating commitbar: no draft, no receipt.
  if (!RECEIPT) return;
  if (!draftWritten) { RECEIPT.textContent = ''; return; }
  const seconds = Math.round((Date.now() - draftWritten) / 1000);
  // "just now" rather than "0s ago", and minutes past ninety seconds: a counter
  // ticking 1s 2s 3s in the corner of the bar is a thing that draws the eye
  // every second and says nothing new.
  RECEIPT.textContent = seconds < 5 ? 'draft saved just now'
    : seconds < 90 ? `draft saved ${seconds}s ago`
    : `draft saved ${Math.round(seconds / 60)}m ago`;
}

function writeDraft() {
  clearTimeout(draftTimer);
  draftTimer = 0;
  // Before the attempt, not after it, and on both branches: a store that refuses
  // still costs a `setItem` and a throw, which is the cost the interval is here
  // to bound.
  draftTried = Date.now();
  if (remembered.set(DRAFT, JSON.stringify({base: BASE.value, text: SURFACE.text()}))) {
    draftRefused = false;
    draftWritten = Date.now();
    sayDraft();
    // The receipt is a relative time, so it goes stale on its own even when
    // nothing happens. One ticker for the page, started when there is something
    // to count from and stopped when there is not.
    if (!draftTicker) draftTicker = setInterval(sayDraft, 1000);
    return;
  }
  // And the branch that decides not to act, saying so — which is the whole
  // reason `remembered.set` now answers. A private window, a blocked cookie, an
  // enterprise policy or a full store all end here, and every one of them is a
  // tab whose unsaved writing is in one box and nowhere else. Said once, because
  // it will keep being true on every keystroke; the label beside Save stays,
  // because that is the one a person looks at before closing the tab.
  draftWritten = 0;
  clearInterval(draftTicker);
  draftTicker = 0;
  RECEIPT.textContent = 'this browser is not keeping drafts';
  if (!draftRefused) {
    announce('This browser will not keep an unsaved draft — a private window, a blocked '
             + 'cookie or a full store. Press Save before closing this tab.');
  }
  draftRefused = true;
}

// The draft is gone — committed, or cancelled — so the receipt is gone with it.
// One function for the three places that forget it, because a receipt left
// saying "draft saved 4s ago" over a draft that no longer exists is the counter
// claiming work is safe somewhere it is not.
function forgetDraft() {
  clearTimeout(draftTimer);
  clearInterval(draftTicker);
  draftTimer = 0;
  draftTicker = 0;
  draftWritten = 0;
  // The attempt clock goes too: the draft this page was holding is gone, so the
  // next keystroke starts a burst of its own and the leading edge of a burst is
  // written at once. Leaving it set would throttle the first character typed
  // after a save against a write that no longer has anything to do with it.
  draftTried = 0;
  remembered.forget(DRAFT);
  sayDraft();
}

// No draft on the create page: nothing stored means nothing to restore over a
// room, and no key with no id to hang one on.
if (!CREATING) SURFACE.onInput(() => {
  if (draftTimer) return;
  const wait = draftTried + draftMs - Date.now();
  if (wait <= 0) writeDraft();
  else draftTimer = setTimeout(writeDraft, wait);
});

// A throttle with nothing to flush it is a throttle that loses the last thing
// somebody typed, which is the one thing this feature exists to keep. `pagehide`
// covers a closed tab, a navigation and a back/forward-cache eviction;
// `visibilitychange` covers the phone and the tab that is frozen and then killed
// without `pagehide` ever firing. Both, because `writeDraft` writing twice costs
// one `setItem` and missing once costs a paragraph.
addEventListener('pagehide', () => { if (draftTimer) writeDraft(); });
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden' && draftTimer) writeDraft();
});

// The interval is a draft setting, and the button it fills is not on the
// creating page.
if (!CREATING) {
  statusPick(document.getElementById('draftevery'), 'Draft', DRAFT_SECONDS, EDITOR.autosave,
             seconds => {
               draftMs = seconds * 1000;
               rememberEditor({autosave: seconds});
               announce(`An unsaved draft is kept in this browser every ${seconds} seconds. `
                        + 'Nothing is committed on a timer.');
             });
}

// Beside the draft interval, on both pages.
statusPick(document.getElementById('tablefmt'), 'Format tables on save', TABLE_FORMATS,
           EDITOR.tables, chosen => {
             rememberEditor({tables: chosen});
             announce(chosen === 'on'
               ? 'Save aligns the tables in this document first.'
               : 'Save leaves the tables in this document as they are typed.');
           });

// No restore on the create page: with no stored record there is no id, and a
// draft key built from an empty id would be every create page's at once. The
// restore-forces-a-session rule for stored records is untouched by this gate.
if (!CREATING) {
  const draft = remembered.map(DRAFT);
  // A draft from before this — bare text under the old key — records no commit,
  // and there is nothing honest to do with one: pairing it with today's base is
  // the defect above, and inventing a base is worse. Dropped, and said out loud
  // unless a newer draft supersedes it, because work that goes quietly is the
  // other half of this section.
  const older = `openproj:${FORM.dataset.id}`;
  if (remembered.get(older) !== null) {
    remembered.forget(older);
    if (typeof draft.text !== 'string') {
      announce('a draft saved by an older version of this page was discarded');
    }
  }
  if (typeof draft.text === 'string' && draft.text !== SURFACE.text()) {
    // The page is at HEAD and this text is not. Saving it is compared against the
    // commit it was drafted against, so the server can tell a merge from an
    // overwrite — and whoever restores it is told the ground moved rather than
    // finding out from a refusal one keystroke later.
    const moved = draft.base && draft.base !== BASE.value;
    if (draft.base) BASE.value = draft.base;
    announce(moved
      ? 'unsaved draft restored — somebody else has changed this since it was written'
      : 'unsaved draft restored');
    // The whole document, replaced once and said so. `apply` because this is the
    // page restoring, not a person typing: at load there is no history to protect
    // and nothing may be told that somebody just wrote 400 lines.
    SURFACE.apply(() => SURFACE.splice(0, SURFACE.text().length, draft.text));
    showEditing(true);
  }
}

// GitHub disagrees with this record's status — see `askPullRequestStates`. The
// line goes under Status, where the answer would be written, and it says what
// GitHub said and asks; the button only fills the form, so the change is one
// more unsaved edit on the bar like any other and Save is still the person's.
// Done fills End date with the day the last one landed, because a done record
// needs one and that is the day it was true — and only if End date is empty,
// because a date somebody wrote is theirs.
function offerStatusFromGitHub(states) {
  const form = document.getElementById('edit');
  const state = form && states[form.dataset.id];
  const word = state && (state.verdict === 'landed' ? 'done' : 'shelved');
  const stop = word && form.querySelector(`input[type="radio"][value="${word}"]`);
  if (!stop) return;
  const line = document.createElement('p');
  line.className = 'hint prstate';
  line.innerHTML = prStateMark(state);
  line.append(' ' + prStateSentence(state) + ' ');
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = word === 'done' ? 'Mark done' : 'Mark shelved';
  button.addEventListener('click', () => {
    if (!document.querySelector('article.record').classList.contains('editing')) flipEditing();
    stop.click();
    const end = form.querySelector('[name="end_date"]');
    if (word === 'done' && end && !end.value && state.at) {
      end.value = state.at;
      end.dispatchEvent(new Event('input', {bubbles: true}));
      end.dispatchEvent(new Event('change', {bubbles: true}));
    }
    line.remove();
    announce(`Status is ${word === 'done' ? 'done' : 'shelved'} — not saved yet.`);
  });
  line.append(button);
  stop.closest('dd').append(line);
}
askPullRequestStates(offerStatusFromGitHub);
</script>{% endif %}
{% if editable %}{{ views }}{% endif %}
{% if editable %}<script>{{ yjs }}</script>
<script>{{ coedit }}</script>{% endif %}
{% if not single %}<script>
// One page, hash-routed: a stable shareable link per record without a file each.
// With no hash you get an index; with a hash you get exactly one document. Never
// every document at once — that is a wall of text, not a detail view.
// The tab names the record on screen, as a served record page's does. The plan's
// half is what the shell wrote after the list's own word, `Records`.
const LIST_TITLE = document.title;
const PLAN_SUFFIX = LIST_TITLE.slice(LIST_TITLE.indexOf(' · '));
function show() {
  const wanted = location.hash.slice(1);
  let found = null;
  for (const article of document.querySelectorAll('article.record')) {
    const match = article.id === wanted;
    article.style.display = match ? '' : 'none';
    if (match) found = article;
  }
  document.querySelector('.toc').style.display = found ? 'none' : '';
  const heading = found && found.querySelector('h1 .read');
  document.title = found
    ? ((heading && heading.textContent.trim()) || found.id) + PLAN_SUFFIX
    : LIST_TITLE;
  // The top of the BOX, which is what scrolls. It was `scrollTo(0, 0)` — right
  // while the document scrolled, and since the shell began giving this page the
  // box that keeps the nav and the footer in view (`_page(fills=True)`) it reset
  // an offset already zero and left the one a reader has actually moved. Without
  // a reset of some kind a record opened from the foot of the index opens at
  // whatever line of itself was that far down.
  //
  // **This line was deleted once, for a measurement that was true and did not
  // generalise.** The two lines above leave the wanted article as the only thing
  // in the box with a layout, so the fragment navigation that brought us here
  // scrolls it to the top unaided — measured four ways on one machine, parked at
  // 300px and opened cold from a `#id` URL, in Chrome and in Firefox, all zero
  // with the line and all zero without it. It is not zero everywhere: CI's
  // headless Chrome opened the record 300px down, on the run after the one where
  // the same test on the same code passed. So the behaviour is a build's, the
  // test that rests on it was flaky rather than green, and the fix is to stop
  // asking a browser for something this page can simply do.
  const fills = document.querySelector('[data-fills]');
  if (found && fills) fills.scrollTop = 0;
  // The width handle belongs to whichever document is on screen, and to no
  // document when the page is the index.
  place();
}
addEventListener('hashchange', show);
show();
</script>{% endif %}
{#- A link in a body to a record opens that record's card, after the delay a row
    of the table waits. Only where there is a server to ask for the card, so the
    static export carries none of it. In the reading view and the preview pane,
    which is the create form's pane too, and not in a card's own body: a card in
    a card is a box over the box being read. -#}
{% if links.body %}<script>
// `data-record` is `_link`'s (`markdown.py`), on every link whose target is an id
function bodyLinkAt(target) {
  const link = target && target.closest ? target.closest('a[data-record]') : null;
  return link && link.closest('.doc.read, #body-preview') ? link : null;
}
// On the document and not on the two boxes, because the preview pane's links are
// replaced on every keystroke that reaches the server.
document.addEventListener('pointerover', event => {
  const link = bodyLinkAt(event.target);
  if (link) queueCardFor(link.dataset.record, event.clientX, event.clientY);
});
document.addEventListener('pointerout', event => {
  const link = bodyLinkAt(event.target);
  if (!link) return;
  // Into something inside the same link, a `code` span say, is not leaving it
  const into = event.relatedTarget;
  if (into && into.closest && into.closest('a[data-record]') === link) return;
  hideCard();
});
// The browser's own menu, which this page is never told has closed. The card goes
// now, and one still waiting on its delay goes with it.
document.addEventListener('contextmenu', event => {
  if (bodyLinkAt(event.target)) hideCardNow();
});
</script>{% endif %}
"""


def _links(ids: list[str], index: Index, links: Links = STATIC) -> Markup:
    """Ids as titles, linked. Every one of the three values in here is free text.

    A title arrives through `PATCH /api/record`, which does not police it, and an
    id that fails its pattern is a reported problem and not a refusal — so both
    reach this line as whatever somebody typed. Built with an f-string, a title
    holding a `<script>` ran on the parent link of every child of that record,
    on the page that then offers the reader a Save button. `Markup(...).format`
    escapes each value as it goes in, which is the only version of this that
    stays correct when a fourth value is added to it.
    """
    return Markup(", ").join(
        Markup('<a href="{}{}">{}</a>').format(
            links.record, i, index.plan[i].title if i in index.plan else i
        )
        for i in ids
    )


def _link_lines(ids: list[str], index: Index, links: Links = STATIC) -> Markup:
    """Ids as titles, linked, one to a line — the lists of records a fact holds.

    jcanton, 2026-10-20: "how about having one line per blocker (with eclipsing)
    both in read as well as in edit mode … instead of comma-separated". A list of
    titles run together with commas is a paragraph, and the question a reader
    asks of Blocked by is which ones, one at a time. Each line is cut by an
    ellipsis rather than wrapped, so a long title costs width and not a second
    line, and its own `title` gives it back whole with the id. Escaped the way
    `_links` is, through `Markup.format`, for the reason written there.
    """
    lines = []
    for i in ids:
        title = index.plan[i].title if i in index.plan else i
        lines.append(
            Markup('<span class="refline"><a href="{}{}" title="{}">{}</a></span>').format(
                links.record, i, f"{title} — {i}" if title != i else i, title
            )
        )
    return Markup("").join(lines)


def _fact_rows(index: Index, record: Record, links: Links, signed_in: str = "") -> list[dict]:
    """The rows of the facts list, each carrying both how it reads and how it edits.

    One row per fact, not two lists: the edit view is the read view with the values
    swapped for controls, so nothing is ever shown twice and the layout does not
    move when you press Edit.

    Every `display` is a `Markup`, including the ones that are only ever a word.
    The template renders it without `|safe`, so the type is what decides whether
    a value is markup or text: a bare `str` that turned up here would be escaped
    rather than injected. That is the wrong way round from how this started —
    one `|safe` in the template covered eighteen values, of which five were
    somebody's free text and one of those was `status`, which arrived straight
    out of a file and into a class attribute.
    """
    span = index.spans.get(record.id)
    why = index.explanations.get(record.id)
    rows = []
    # One mark for "there is nothing here", everywhere. Spelled-out words —
    # `nothing`, `none`, `no` — sit at the same weight as a real value and have
    # to be read before you know the row is empty; a dash is empty at a glance.
    empty = Markup('<span class="empty">—</span>')
    for field in _editable_for(record, record.id, signed_in):
        name = field["name"]
        if name == "title":
            continue
        control = None
        hint = ""
        hint_id = ""
        # The other tenant of the same slot, and the two are different in kind:
        # `hint` is a fact about THIS record and reads in both modes, `teach` is
        # what the field means and reads only while there is a control to set.
        #
        # Separate variables and separate spans, because one row can carry both.
        # The two SHIPPED dicts happen not to overlap — `_STATE_HINT` holds the
        # two inbox kinds and those are the two ladders `STATUS_TEACH` is not read
        # on — but that is a coincidence of today's data and not a property of
        # this code. A planned kind whose `state()` disagrees with its `status`
        # locks the control AND stands on the `record` ladder, so it wants the
        # lock sentence and the word's meaning at the same time; `Handed` in
        # `test_hill.py` is that record, and it exists because the lock was built
        # against it before any kind derived anything.
        #
        # Which is also why the `describedby` below is joined rather than picked
        # between. It is a token list, and an earlier version of this comment
        # claimed the overlap could not happen — the test that had been sitting
        # there since the lock was written disagreed, correctly.
        teach = FIELD_TEACH.get(name, "")
        teach_id = f"teach-{field['id']}" if teach else ""
        teach_data = ""
        if name == "depends_on":
            display = _link_lines(index.blocked_by[record.id], index, links) or empty
        elif name == "parent":
            # By title and linked, the way blockers already read. An id is what
            # the field stores; it is not what anybody is looking for when they
            # ask what this belongs to.
            display = _links([record.parent], index, links) if record.parent else empty
        elif name in ("pitched_into", "became"):
            # Links, not the bare ids the two old pages' edit boxes held: the
            # question a reader asks of this row is "what did it become", and an
            # id is not an answer anybody can press.
            display = _link_lines(getattr(record, name), index, links) or empty
        elif name == "prs":
            display = Markup(", ").join(_prs_shown(record, links)) or empty
        elif name == "review_waived":
            display = Markup("waived") if record.review_waived else empty
        elif name == "status":
            # The ball on the hill, and not the chip the table wears. The chip says
            # the word; the hill says the shape the word means — `shaping` and
            # `in_progress` are one rung apart on a ladder and opposite sides of a
            # hill, which is the distinction the whole method turns on and the one
            # a list cannot draw. Read-only here and live in `control`, the same
            # row and the same picture, so pressing Edit moves nothing.
            #
            # The word is `state()`, never `status`: an issue whose pitch has
            # shipped would otherwise read "ready" on its own page. Over `records`
            # because a derived state may follow a link to any kind. For every
            # planned kind `Record.state` answers `status`, so only the two
            # inbox kinds ever read differently here.
            ladder = _LADDER_OF.get(record.kind, "record")
            said = record.state(index.records)
            display = _hill_html(said, ladder)
            # The lock, expressed once. A derived state cannot also be set by
            # hand — two ways to say one thing disagree the moment one is used —
            # so the control keeps the derived picture, loses its stops, and the
            # hint says where the word comes from. `state() != status` and not
            # the old pages' `bool(pitched_into)`: a link whose targets are all
            # dangling derives nothing and should stay fixable, and a stored
            # word that equals the derived one is harmless to retype.
            if said != record.status:
                hint = _STATE_HINT.get(record.kind, "")
                hint_id = f"hint-{field['id']}" if hint else ""
            # The one row whose teaching sentence is not fixed at render time:
            # its control is six places to stand, and the sentence belongs to the
            # stop rather than to the field. The span is therefore emitted EMPTY
            # for the three words with nothing to teach — `attachHill` fills the
            # same one as the ball moves, and it needs the element to exist
            # before the first drag. `.record.editing .teach:empty` in
            # `_DETAIL_STYLE` is what keeps an empty one from taking a line.
            #
            # Only on the `record` ladder. An issue never stands at `thinking`
            # and a note's `thinking` means something else, so the map is wrong
            # for both and the two inbox kinds keep this slot for their lock.
            if ladder == "record":
                teach = STATUS_TEACH.get(said, "")
                teach_id = f"teach-{field['id']}"
                teach_data = json.dumps(STATUS_TEACH)
            control = _control_html(
                field,
                ladder=ladder,
                live=said == record.status,
                shown=said,
                # Both, space-separated, which is what `aria-describedby` takes.
                # A hidden target is not announced, so in read mode this resolves
                # to the lock alone without either end knowing about the other.
                describedby=" ".join(one for one in (hint_id, teach_id) if one),
            )
        elif name == "priority":
            # The same chip the table wears, mark and all: this row and that cell
            # are the same fact, and the menu below this row already leads with
            # the mark.
            display = Markup(
                '<span class="chip pri pri-{}">'
                '<span class="chipmark" aria-hidden="true">{}</span>'
                '<span class="chipword">{}</span></span>'
            ).format(
                record.priority,
                priority_bars(record.priority),
                _human(record.priority),
            )
        elif name == _SIZE_FIELD_NAME:
            # The appetite, and — where there is work filed under this record —
            # the box that bet bought beside what its tasks propose to put inside
            # it. One question rather than two numbers: an appetite read on its
            # own says nothing about whether the work still fits, and the answer
            # was only ever visible by adding the tasks up by hand.
            #
            # **The line carries its own units, because the label no longer
            # does.** `LABELS["person_weeks"]` said "Appetite (person-weeks)" over
            # `2.0 the bet buys · 5.6 in tasks`, and both of those are CALENDAR
            # weeks — the box is the stated bet divided by the people on the
            # record — so the `<dt>` named the unit of neither number under it,
            # on a file that says `person_weeks: 4.0`. The label is plain
            # "Appetite" now and every reading below says in words what it is in.
            #
            # **The stated bet is named, in the table's words and not a third set
            # of them.** It used to appear nowhere in the reading view at all: a
            # reader saw 2.0 and 5.6 and could not recover the 4 that was actually
            # written down, nor the two people the scheduler divided it by to get
            # the 2.0 — the very defect `_rollup` (`rows.py`) was rewritten to fix
            # when its cell printed `bet 4.0 weeks` on a record whose file says 8.
            # This is the same fact on a second page, so it is the same sentence:
            # "Bet 4 over 2 people, which buys 2.0 weeks", `:g` on the bet and one
            # decimal on the box exactly as that cell's own title has them. Two
            # phrasings of one fact is how this codebase has been bitten before,
            # and a reader moving between the table and this page should recognise
            # the sentence rather than have to re-read it.
            #
            # `staffing_of` and not a headcount written out here, for the reason
            # both other readers give: the box came from dividing the appetite by
            # the summed AVAILABILITY of the people on it, and "over 2 people"
            # named a number the arithmetic did not use wherever those two people
            # are not both full-time. The function is `model.py`'s so that one
            # wording reaches all three surfaces.
            #
            # Warned about only against a bet somebody actually made. A pitch with
            # no appetite yet is not over it, and `_rollup_problems` says nothing
            # about that case either — a page that shouts where the validator is
            # silent teaches people that one of the two is lying. That record used
            # to draw the page's empty dash where the box goes, which is a mark
            # for "this field is blank" standing in for "no bet has been made
            # here"; it says so in the cell's own words instead.
            total = _tasks_add_up_to(index, record)
            if total is None:
                # Nothing under this record has a length — a leaf, or a pitch
                # none of whose tasks is sized — so there is no box and no
                # contents, and what is left is the field itself. Which is in
                # person-weeks, and now has to say so on its own: this is the row
                # that lost the unit off its label, and "1.0" under a bare
                # "Appetite" is a number a reader cannot act on.
                #
                # `a_number` and not `not in ("", None)`, which is the test this
                # had and which a `person_weeks: .nan` walks straight through: the
                # row drew "nan person-weeks", the one readout in the whole app
                # that still spelled a hand-edited non-number out loud after the
                # sizes and the rates were guarded at their sources. A dash and
                # the problem beside it in `<ul class="problems">`, which is where
                # this record's is already drawn, say the two halves of it — where
                # "nan person-weeks" says neither. Zero is a size and passes, the
                # same as it did.
                display = (
                    Markup("{} person-weeks").format(field["text"])
                    if a_number(field["text"])
                    else empty
                )
            else:
                span = index.spans.get(record.id)
                # The box `_rollup_problems` holds the tasks against, so the
                # verdict this line is coloured by is made from the two numbers
                # printed on it. `.get`, because a pitch every one of whose tasks
                # is unsized is scheduled nowhere at all — that record has no
                # span, hence no box, and `total` is None above it anyway.
                budget = span.budget_weeks if span is not None else None
                stated = size_weeks(record)
                staffing = staffing_of(record, span.staffed_at if span is not None else None)
                bet = (
                    f"Bet {stated:g} over {staffing}"
                    if stated is not None
                    else "No bet on this yet"
                )
                over = budget is not None and total > budget
                display = Markup('{} · <span class="{}">{} in tasks</span>').format(
                    f"{bet}, which buys {budget:.1f} weeks" if budget is not None else bet,
                    "overrun" if over else "quiet",
                    f"{total:.1f}",
                )
        elif field["type"] == "date":
            # Drawn day-first like every other date on the page; the control
            # under it is an `<input type="date">` and keeps the ISO string,
            # which is what the browser's own picker and the API both read.
            display = escape(_read_date(field["text"])) if field["text"] else empty
        elif field["type"] == "list":
            display = escape(field["text"]) if field["text"] else empty
        else:
            display = escape(field["text"]) if field["text"] not in ("", None) else empty
        rows.append(
            {
                # Which field, for `_folded`: the label is the reader's word for
                # it and is free to change.
                "name": name,
                "label": LABELS.get(name, name),
                # What the `<dt>`'s label points at. The derived rows below have
                # no control, so they get no label — a `for` naming nothing is a
                # label the reader is told about and cannot reach.
                #
                # Status points at nothing on purpose. Its control is a group of
                # radios, and a `<label for>` can only name one element: naming one
                # stop of five would tell a screen reader that "Status" is the word
                # for `shaping`. The group carries its own `aria-label` instead, and
                # the `<dt>` falls back to plain text.
                "for": "" if name == "status" else field["id"],
                "display": display,
                "control": (
                    control if control is not None else _control_html(field, describedby=teach_id)
                ),
                "gates": field["gates"],
                "derived": False,
                # Only a locked status row carries these; the other appends in
                # this function omit them, and Jinja reads a missing key as
                # falsy, which is the correct answer for "no hint".
                "hint": hint,
                "hint_id": hint_id,
                # And the teaching sentence beside it. `teach_id` is what decides
                # whether a span is emitted at all, so a field with nothing to
                # say grows no element; status is the exception and says why
                # above. `teach_data` is only ever on the status row.
                "teach": teach,
                "teach_id": teach_id,
                "teach_data": teach_data,
                # "Review waived: no" is a line that says nothing. The row still
                # exists while editing, because turning the waiver on is the whole
                # point of having it; it just does not clutter the read view.
                "editing_only": name == "review_waived" and not record.review_waived,
            }
        )
    # The server's two creation stamps, shown and never offered. `opened_on` and
    # `written_on` are set by `POST /api/record` when the record is made; a box
    # for one would invite a hand-typed lie about the file's own history. Guarded
    # on the model rather than the rung, so only the kinds that carry them ever
    # grow the row.
    for stamped in ("opened_on", "written_on"):
        if stamped in type(record).model_fields:
            written = getattr(record, stamped)
            rows.append(
                {
                    "label": LABELS[stamped],
                    "for": "",
                    "display": escape(_read_date(written.isoformat())) if written else empty,
                    "control": "",
                    "gates": (),
                    "derived": True,
                    "editing_only": False,
                }
            )
    # The one derived line on the page that is a decision and not a fact. It wore
    # the same muted italic as every other computed value, so the sentence that
    # says this bet does not fit read exactly like the sentence saying when it
    # starts. It keeps the italic — it is still computed, and pretending otherwise
    # would invite somebody to edit it — and gains the warning colour on top.
    #
    # `span.overruns_cycle` and not `record.cycle`, which is what this formatted
    # and which was a different question. The number beside it came from
    # `_overrun` → `cycle_of`, and `cycle_of` walks UP to the pitch holding the
    # bet — a task carries no cycle of its own, so four seed task pages read
    # "▲ overruns cycle None by 4.7 weeks": the one sentence that says a bet did
    # not fit its box, with the box unnamed. The two travel together on the span
    # now, so the sentence and the arithmetic cannot pick different cycles.
    overrun = (
        Markup(
            ' · <span class="overrun"><span class="sev-mark sev-mark-warn"'
            ' aria-hidden="true">▲</span> overruns {} by {} weeks</span>'
        ).format(cycle_name(span.overruns_cycle), f"{span.overruns_cycle_weeks:.1f}")
        if span and span.overruns_cycle_weeks
        else Markup("")
    )
    # Only for kinds the scheduler dates. On an issue or a product the em-dash
    # would mean "cannot exist" while everywhere else on this page it means
    # "not set yet" — empty must not look like broken, and this dash was both.
    if RUNG[record.kind].schedules:
        rows.append(
            {
                "label": "Scheduled",
                "for": "",
                "display": (
                    Markup("{} → {}{}").format(span.start, span.end, overrun) if span else empty
                ),
                "control": "",
                "gates": (),
                "derived": True,
                "editing_only": False,
                # The same overrun, as words the folded fields can say on a phone
                # — see `_folded`. A fold that hid this row's warning would be a
                # closed box over the one sentence on the page saying a bet does
                # not fit.
                "warn": (
                    f"overruns {cycle_name(span.overruns_cycle)}"
                    if span and span.overruns_cycle_weeks
                    else ""
                ),
            }
        )
    if why:
        rows.append(
            {
                "label": "Why then",
                "for": "",
                # An explanation names the person who is busy and the record that
                # finishes first — a login and a title, both free text, both
                # concatenated into the sentence by the scheduler. The one row on
                # this page that reads as prose is still two stored values.
                #
                # `drawn` and not `text`: this row sits among the dates the rest
                # of the page draws day-first, and the scheduler holds the dates
                # in its sentences as dates precisely so this one reader can ask
                # for them that way without the CLI's ISO output changing too.
                "display": escape(why.drawn),
                "control": "",
                "gates": (),
                "derived": True,
                "editing_only": False,
            }
        )
    # For kinds that may wait on things — and for any record something actually
    # waits on. The disjunct is load-bearing: a hand-written `depends_on` can
    # name an issue, and on that issue's page a populated Blocks row is true
    # and useful (the delete cascade even edits it). What goes for the kinds
    # that cannot depend is only the permanent em-dash.
    if RUNG[record.kind].depends or index.blocks[record.id]:
        rows.append(
            {
                "label": "Blocks",
                "for": "",
                "display": _link_lines(index.blocks[record.id], index, links) or empty,
                "control": "",
                "gates": (),
                "derived": True,
                "editing_only": False,
            }
        )
    # Derived, never written: from the tasks under it where there are any, and
    # from the body's own checklist where there are none. The full list is a panel
    # of its own beside the document (`_progress_view`); this line is the number,
    # in the column of facts where every other number about this record is.
    counted = index.progress.get(record.id)
    if counted is not None:
        rows.append(
            {
                "label": "Progress",
                "for": "",
                "display": Markup(
                    '{} <span class="meter" role="img" aria-label="{} of {} {} done">'
                    '<span style="width: {}%"></span></span>'
                ).format(
                    counted.text,
                    f"{counted.done:g}",
                    f"{counted.total:g}",
                    counted.unit,
                    # `_percent` and not `round(100 * fraction)`, which is what
                    # this said, so that one function in this app turns a ratio
                    # into a width — the rule an invariant written twice is
                    # guarded once.
                    #
                    # **It changes no number, and the reason is worth writing
                    # down because the first version of this comment got it
                    # wrong.** It claimed a pitch whose tasks outrun its bet
                    # announced "120 per cent" over a bar `overflow: hidden` had
                    # already clamped. `fraction` cannot exceed 1: `_weighed`
                    # (`index.py`) sums the SAME per-child quantity for both
                    # halves and the done half sums over a subset of the
                    # children, so `done <= total` is structural. Constructed
                    # deliberately — a bet of 1 holding two done tasks worth 3
                    # and 2 — and it reads 5/5, not 5/1. The bet against its
                    # contents is `_rollup_problems`, which is a different
                    # sentence on a different line.
                    _percent(counted.done, counted.total),
                ),
                "control": "",
                "gates": (),
                "derived": True,
                "editing_only": False,
            }
        )
    later = sections(record.body).get(_FOR_LATER_HEADING, "")
    if later:
        # Deferred scope is the only record the plan keeps of a bet being trimmed
        # to fit its appetite, and it was invisible on every page. Named here and
        # left where it was written — repeating the text beside the body it is
        # already in would be two copies of one list.
        items = sum(1 for line in later.splitlines() if line.strip().startswith(("-", "*", "+")))
        rows.append(
            {
                "label": "For later",
                "for": "",
                "display": escape(f"{items} item{'s' if items != 1 else ''} kept for later")
                if items
                else escape("noted at the end of the body"),
                "control": "",
                "gates": (),
                "derived": True,
                "editing_only": False,
            }
        )
    return rows


def _tasks_under(index: Index, record_id: str) -> list[str]:
    """The children whose work rolls up into this record's own span.

    Shelved ones are not among them, and that is the same list `_progress_of`
    (`index.py`) rolls up and the same one `validate_all` builds its child map
    from — parked work is not work anybody is waiting on, and a pitch that has
    ever shelved a task would otherwise be permanently short of an answer about
    the tasks it still holds. A child the plan cannot resolve is dropped for the
    reason every other reader drops one: an id naming nothing is not a task.

    Written once and read by both surfaces that draw this number — the record
    page through `_tasks_add_up_to` below, the table cell through `_rollup`
    (`rows.py`) — because a second copy of "which children count" is the second
    implementation `tasks_occupy` (`model.py`) exists to prevent.
    """
    return [
        child
        for child in index.children.get(record_id, ())
        if child in index.plan and index.plan[child].status != "shelved"
    ]


# How many children the line under the title names before it says "and N more".
# A project holds twenty, and a meta line that lists them all is a paragraph
# between the title and the page. Four are still named whole, because "and 1 more"
# takes as long to read as the title it stands for.
_CONTAINS_NAMED = 3


def _contains(index: Index, record: Record, links: Links) -> Markup:
    """The children under the title, opposite the parent: "contains A, B and 9 more".

    The parent was the one half of the tree a record page said out loud; what it
    holds was only countable, in Progress, and never named (jcanton, 2026-12-04).
    The same children Progress counts, from `_tasks_under`, so a shelved pitch is
    absent from both and "contains" never disagrees with the number beside it.

    "and N more" opens the record list filtered to this holder. That list is the
    whole subtree and not the direct children, because `project:` walks up the
    chain, and that is what anybody following the link is after. A kind that is no
    holder facet has nothing to filter by, and says the number unlinked.
    """
    kids = _tasks_under(index, record.id)
    if not kids:
        return Markup("")
    named = kids if len(kids) <= _CONTAINS_NAMED + 1 else kids[:_CONTAINS_NAMED]
    shown = _links(named, index, links)
    rest = len(kids) - len(named)
    if not rest:
        return shown
    more = f"{rest} more"
    if record.kind in _HOLDER_FACETS:
        search = urlencode({"q": f"{record.kind}:{record.id}"})
        return Markup('{} and <a href="{}?{}" title="Everything in {}">{}</a>').format(
            shown, links.records, search, record.title, more
        )
    return Markup("{} and {}").format(shown, more)


def _tasks_add_up_to(index: Index, record: Record) -> float | None:
    """How long the tasks under this one actually take, or None if it has none.

    The number `_rollup_problems` compares against the bet, read off the same
    span and through the same gate — `tasks_occupy` (`model.py`), which both call
    and neither restates.

    **That claim was made here twice before it was true, and the second time is
    why the gate moved into `model.py`.** This first read
    `index.progress[id].total`, which sums what was bet on each child and charged
    the old default for every unsized one, so the reading view's number was
    silently larger than the one `check` warned on. The number moved to
    `Span.elapsed_weeks` and the GATE did not: `index.progress` counts a child
    only if somebody stated a size for it, `_rollup_problems` asked the span
    whether anything underneath had a length, and §4 of `design/time-model.md`
    pulled those two populations apart on the ordinary case of a `done` task
    with dates and no appetite. Three surfaces then said three different things
    about one bet. See `tasks_occupy` for which question survived and why.

    The number is the calendar one and not the person-week one: two four-week
    tasks on two people are four weeks here and eight on one person, which is the
    difference somebody looking at a pitch wants to see. Occupied and not
    enclosed — a task waiting until November contributes its own two weeks and
    not the three months before them; see `_occupied_weeks` (`schedule.py`) for
    the warning that argument came out of.

    None where nothing it holds has a length — an unsized child, which gets no
    span at all, and a finished one written before an end date was asked for,
    whose start and end are the same day. That day used to be read back out as a
    fifth of a week, so every done pitch on the site printed "8.0 · 0.2 in
    tasks": a number that is not a measurement of anything, under every box there
    is, beside the one kind of record whose contents are finally a fact rather
    than a forecast. None too where the plan holds no span for this record at
    all, which is where a pitch whose tasks are every one of them unsized lands.
    """
    return tasks_occupy(_tasks_under(index, record.id), index.spans.get(record.id))


def _progress_view(index: Index, record: Record) -> dict | None:
    """The tasks a pitch is made of, and how much of it they have finished.

    Only where there are tasks. A leaf's checklist is already in its body, drawn
    where its author put it, and lifting it into a panel above would print the
    same list on the page twice — the fact row carries its count instead.

    Every line is derived from the task it names: the tick is that task's
    `status`, so closing one from the table moves this the next time the index is
    built, and there is no checkbox here for the two to disagree about.
    """
    counted = index.progress.get(record.id)
    if counted is None or not counted.of:
        return None
    items = []
    for child_id in counted.of:
        child = index.plan[child_id]
        size = size_weeks(child)
        items.append(
            {
                "id": child_id,
                "title": child.title,
                "done": child.status == "done",
                "status": child.status,
                "status_class": _status_class(child.status),
                # Every line here is a child `_weighed` (`index.py`) actually
                # counted — `counted.of` names them — so an unsized task is not
                # in this list at all. A container is: it was weighed by what is
                # under it and carries no size of its own, and it used to print
                # the default with an asterisk on it, half a week nobody had
                # written standing where a five-week project's weight belonged.
                # Blank, and the template drops the whole clause: the panel is
                # about how far along the tasks are, and a project's weight is
                # the sum of what is under it rather than anything to print
                # here.
                "size": "" if size is None else f"{size:g}",
                "people": ", ".join(workers_on(child)),
            }
        )
    return {
        "text": counted.text,
        # `_percent` for the reason the Progress row above gives: one place
        # rounds a ratio here, and this panel and that row are the same two
        # numbers drawn twice.
        "percent": _percent(counted.done, counted.total),
        # `tasks` and not `items`: a Jinja lookup finds `dict.items` first, so
        # `progress.items` was the built-in method and the template raised
        # `'builtin_function_or_method' object is not iterable` on every page
        # that draws a record.
        "tasks": items,
    }


_FOR_LATER_HEADING = "for later"
# The two sections the team's own pitch template asks for and the corpus most
# often leaves empty. Both spellings of each, because both are in use.
_WANTED_SECTIONS = {
    "Rabbit holes": ("rabbit holes", "rabbit hole"),
    "No-gos": ("no-gos", "no-go", "no gos", "no go"),
}


def _shaping_hints(record: Record, has_tasks: bool = False) -> list[str]:
    """Sections the pitch template asks for that this body does not have.

    A printed note on one page, deliberately not a `Problem`: it never reaches
    `openproj check`, never fails CI and never blocks a save. The body is prose,
    and a validator with an opinion about prose is a validator people route
    around. This is here to be read by the person already editing the pitch.
    """
    # Only while it is a live bet. An idea nobody has bet on owes nothing yet, and
    # nagging finished work about a section it will never gain is how a note stops
    # being read at all.
    if record.kind != "pitch" or record.status not in ("ready", "in_progress"):
        return []
    written = sections(record.body)
    notes = [
        f"No {label} section. The pitch template asks for one — it is what keeps "
        f"the appetite honest."
        for label, spellings in _WANTED_SECTIONS.items()
        if not any(written.get(spelling) for spelling in spellings)
    ]
    # Said rather than silently resolved. A pitch with tasks is measured by them,
    # so a checklist in its body counts for nothing — and a list somebody is
    # ticking that moves no number on the page is worse than no list at all.
    if has_tasks and checklist(record.body)[1]:
        notes.append(
            "This pitch keeps a checklist in its body and has tasks under it. The "
            "tasks are what its progress is counted from; the checklist is not."
        )
    return notes


def _folded(state: str, priority: str, owner: str | None, rows: list[dict]) -> dict:
    """What a record's fields say while a phone has them folded away.

    The fields came first on a phone, so the document — the thing a pitch page is
    opened to read — started 1172px into the reading box at 390x844, under
    seventeen rows; and the hill, which says the status by where its ball sits,
    said it in no word at all on a screen with no pointer to hover it with. So the
    fold's handle carries the three things a reader scans a record for, in words,
    and how many fields are behind it.

    Only the ones the page draws a row for, asked of `rows` and not of the model:
    every record type carries a priority and an owner, and a product's page shows
    neither, so "Medium · no owner" on one would be a sentence about two rows that
    are not there. And the warnings by name, because a closed box must not look
    like a fine one — the overrun is the one computed row that is a problem (F1).
    """
    drawn = {row.get("name") for row in rows}
    said = [_human(state)]
    if "priority" in drawn:
        said.append(_human(priority))
    if "owner" in drawn:
        said.append(owner or "no owner")
    return {
        "said": " · ".join(said),
        "count": sum(1 for row in rows if not row.get("editing_only")),
        "warn": [row["warn"] for row in rows if row.get("warn")],
    }


def _detail_rows(index: Index, links: Links = STATIC, only: str | None = None) -> list[dict]:
    """One entry per record: what the page's own furniture needs, and nothing else.

    Every fact this page prints comes from `_fact_rows`, which builds each line
    with its value AND its control so the read view and the edit view cannot show
    different things. This carried a second, read-only copy of thirteen of those
    facts — a size, a span, an overrun, a why, blockers, blocks, PRs, tags — that
    reached no template and no test after `_fact_rows` superseded them. A field
    formatted in two places is a field that will be formatted two ways.
    """
    # Over `records`, not `plan`: the record page is the one page every
    # kind gets (spec §2). Until an unplanned rung exists the two maps are
    # equal, so nothing changes at this commit — the line is here so the flip
    # commit ships pages, not KeyErrors.
    #
    # `only` is applied HERE and not by the caller, and the difference is the
    # cost of the page. Each row carries `_body_html`, which is a full
    # `markdown_it` render; building every record's and keeping one made
    # `/detail/<id>` cost 55 ms plus 0.32 ms per record IN THE PLAN rather than
    # per record on the page. Measured under twenty readers on a 561-record
    # corpus, 369 of those renders were 92.6 of the server's 113.4 CPU-seconds —
    # about 63% of the machine spent on markdown nobody would ever see.
    #
    # `None` still builds all of them, and that is not an oversight: the static
    # export puts every record into one file, which is what makes a plan
    # readable with no server. The two callers want different things and each
    # now asks for what it wants.
    #
    # A missing `only` yields an empty list, exactly as the caller's filter did.
    # The route 404s before it gets here, so only a non-route caller sees it.
    chosen = (
        sorted(index.records.items())
        if only is None
        else [(only, index.records[only])]
        if only in index.records
        else []
    )
    return [
        {
            "id": record_id,
            "title": record.title,
            "kind": record.kind,
            # `state()`, never the stored word: this key's one reader is
            # `_by_status`, whose ladder (`_TOC_LADDER`) is built from
            # `NOTE_STATES` precisely so `promoted` gets a heading — and fed
            # the stored status it filed every promoted note under "Thinking"
            # and left that rung unreachable. Statuses are what may be
            # written; what a page draws and sorts by is the state, the same
            # rule the hill in `_fact_rows` already follows.
            "status": record.state(index.records),
            # `parent` decides whether the meta line says "in" at all; the link is
            # what it says. Both, because an id that is not in this plan still
            # names a parent and `_links` renders it as itself.
            "parent": record.parent,
            "parent_link": _links([record.parent], index, links) if record.parent else "",
            "contains": _contains(index, record, links),
            # `drawn` and not `message`: these are drawn as prose on the page,
            # which is the page that reads a date out day-first everywhere else —
            # in the fact rows, in the date boxes and in the "Why then" sentence
            # the scheduler writes about the very date three of these are about.
            # "the start date 2026-08-10 has passed" sat a few rows above "the
            # 10.08.2026 you set has passed", the same day said two ways. The ISO
            # form is `message`, and it is what the terminal and the API take.
            "problems": [p.drawn for p in index.problems if p.record_id == record_id],
            # Not problems: notes about the shaping document, printed here and
            # nowhere else. See `_shaping_hints`.
            "hints": _shaping_hints(record, bool(index.children.get(record_id))),
            # The tasks this pitch is made of, ticked from their own statuses.
            "progress": _progress_view(index, record),
            "body": _body_html(record, links),
        }
        for record_id, record in chosen
    ]


def _new_rows() -> list[dict]:
    """One row per field any kind has, each saying which kinds have it.

    The union rather than one kind's worth, because the page carries every
    kind's fields and hides what does not apply. Rendering only the chosen kind
    meant switching kind
    was a fresh page, and a title typed before switching was gone.

    Emitted in `EDITABLE` order, not in the order the union discovered them.
    Building kind by kind put each field where the FIRST kind to own it landed
    it — the first rung is `product`, which reads only `tags`, so the create
    form opened with Tags above Status while the record page opened with
    Status: two orders for one form.
    """
    rows: dict[str, dict] = {}
    for kind in KINDS:
        blank = _KIND_MODELS[kind](
            id=f"{PREFIX[kind]}-000000",
            kind=kind,
            title="",
            # **Empty, and not today.** It was today, on the argument that a date
            # field which starts empty is a date field somebody leaves empty —
            # jcanton, 2026-08-26, reversing it: "assigned date default to empty
            # would be better than default=today".
            #
            # The argument was answering the wrong risk. `start_date` is the one
            # date the whole schedule is derived FROM, and a record created today
            # is very often work that starts next cycle or work somebody is
            # writing down so as not to lose it. Prefilling today does not stop
            # anybody leaving it wrong, it makes wrong the DEFAULT and silent:
            # the record schedules itself from a date nobody chose, and the only
            # sign is a bar in the right place on the timeline for the wrong
            # reason.
            #
            # Empty is not silent. `validate_all` already asks for this field at
            # `in_progress` and nowhere else — "work in progress needs the date it
            # started" — so a record that never gets one is fine until it starts,
            # and then says so beside itself.
            start_date=None,
        )
        # One form on the page, so one prefix. The detail page's is the record's
        # id, because that page can hold sixteen of them at once.
        for field in _editable_for(blank, "new"):
            if field["name"] == "title":
                continue  # the title is the heading, not a row
            if field["name"] == "status" and not RUNG[kind].planned:
                # The one status control on this form is the plan ladder, and
                # `shaping` on an issue is a word the server refuses — the form
                # and the validator disagreeing in the most annoying possible
                # order. `thinking` now sits on that ladder too and is refused on
                # an issue for its own reason (see `ISSUE_STATUS`), so this stays
                # a per-rung question and not a per-word one. A fresh inbox
                # record's opening status is the writer's stamp (`model.opens_at`,
                # which is the model's own default), and the record page's own
                # per-kind hill is one save away.
                continue
            row = rows.setdefault(
                field["name"],
                {
                    "name": field["name"],
                    "label": LABELS.get(field["name"], field["name"]),
                    # Empty for status, for the reason the `<dt>` above gives: its
                    # control is a group, and a label names one element.
                    "for": "" if field["name"] == "status" else field["id"],
                    "control": _control_html(field),
                    "gates": field["gates"],
                    "kinds": [],
                },
            )
            row["kinds"].append(kind)
    # `EDITABLE` decides the order, so this form and the facts column cannot
    # disagree; the loops above only decide which rows exist.
    return [
        {**rows[name], "kinds": " ".join(rows[name]["kinds"])} for name in EDITABLE if name in rows
    ]


# What a promotion offers, per inbox, and the word for each.
#
# A note gets all three because a note is genuinely unshaped: nobody knows yet
# whether the thing being thought about is a milestone, a bet or half a day's
# work, and asking the person who is still confused to decide is the whole
# service this button provides.
#
# An issue gets two. It got one, and the argument for that was that promoting
# straight to a task would "mint a chore nobody pitched" — which is true of a
# task under a pitch, because that task is a piece of somebody else's bet. A
# parentless task is not that: `is_bettable` says one is bet in its own right,
# `PARENT_KINDS` lets one hang straight off a project, and the betting table
# draws it beside the pitches. So the rule was refusing the one shape that
# already exists for exactly this case.
#
# What the old rule cost was paid on the way out rather than here: a broken
# symlink and a one-line fix had to go through Shaping, Appetite, Rabbit holes
# and No-gos to leave this tool, or it left round the side of it. An inbox whose
# only exit is bigger than most of what is in it is an inbox nobody empties,
# which is the defect `/api/promote` exists to fix in the first place.
#
# A project is still not on offer here, and that absence is the load-bearing one:
# a project is a container for bets, and "we found something broken" is not a
# milestone. A note gets it because a note can be an idea about the shape of the
# year; an issue never is.
PROMOTABLE = {"note": ("pitch", "task", "project"), "issue": ("pitch", "task")}
_ARTICLE = {"pitch": "a pitch", "task": "a task", "project": "a project"}

# The sentence above the Promote button, per inbox. Two entries because the two
# records make two different promises about what happens to the source: an
# issue stays OPEN until the work lands (its state derives from the link), a
# note simply stays and points. Same first sentence on purpose — the control
# keeps the same words through the flow.
_PROMOTE_HINTS = {
    "issue": "The new record starts in Shaping, carrying this issue’s title, its "
    "tags and its text, and saying in its own document that it came from "
    "here. Nothing else is carried: an issue has no owner and no size to "
    "give it. The issue stays open until what it became is done.",
    "note": "The new record starts in Shaping, carrying this note’s title, its "
    "tags and its text, and saying in its own document that it came from "
    "here. Nothing else is carried: a note has no owner and no size to "
    "give it. This note stays, and points at what it became.",
}


def _promote_html(
    source_id: str,
    kinds: Sequence[str],
    hint: str,
    base_commit: str,
    links: Links = ROUTES,
) -> Markup:
    """The promotion control, for either inbox.

    One fragment because the two differ in exactly one thing — the sentence above
    the button — and in nothing else. Written twice, the second copy is where the
    base commit stops being sent.

    The word on the button was a parameter as well, and the issue's read "Shape it
    into a pitch". That was the better copy while there was one destination: a
    control that names what will happen beats a control naming the mechanism. It
    stops being available with two, because "Shape it into a pitch or a task" is a
    button arguing with the picker next to it, and picking the destination is now
    the picker's job for either kind. So both say Promote — the word the label above
    the picker already uses, kept the same through the flow, because five pages
    inventing their own word for one act is how `in_progress` came to be spelled
    three ways on one screen.

    `only` survives a `kinds` of length one, which no inbox has today. It is kept
    because the alternative it guards against is drawn rather than argued: a
    `<select>` holding a single option is a control that cannot be used and looks
    exactly like one that can.
    """
    return _fragment(
        _PROMOTE,
        source=source_id,
        kinds=[(kind, _ARTICLE[kind]) for kind in kinds],
        only=kinds[0],
        hint=hint,
        base_commit=base_commit,
        record=links.record,
    )


# Every word a record's `state()` can answer, in ladder order, kind by kind.
# Derived from the rungs rather than written out: a seventh kind's vocabulary
# joins this list on the commit that adds the rung, instead of tumbling into
# the alphabetical tail below. The note rung contributes `NOTE_STATES` and not
# `rung.statuses`, because `promoted` is derived from `became` and never stored
# — `model.py` says so beside `NOTE_STATES` itself: statuses are what may be
# written, states are what a page may draw and sort by. The issue rung adds no
# new words; `ISSUE_STATUS` is a subset of the plan ladder, and the dedup keeps
# the plan's order for it.
_TOC_LADDER = tuple(
    dict.fromkeys(
        word
        for rung in KIND_LADDER
        for word in (NOTE_STATES if rung.name == "note" else rung.statuses)
    )
)


def _by_status(rows: list[dict]) -> list[dict]:
    """The index, in the order work moves through: shaping first, dropped last.

    A status nobody uses is left out rather than shown empty, and a status the
    validator does not know still gets a heading — the index is a way in, and a
    record missing from it because its status is misspelt is invisible.
    """
    known = list(_TOC_LADDER)
    seen = sorted({row["status"] for row in rows}, key=lambda s: (s not in known, s))
    order = [s for s in known if s in seen] + [s for s in seen if s not in known]
    return [
        {"status": status, "records": [r for r in rows if r["status"] == status]}
        for status in order
    ]


def _titles_for(index: Index, ids: list[str]) -> list[str]:
    """What those records are called, for a sentence somebody reads.

    Titles alone and not `model.named`'s `Title (id)`: the cascade lines are a
    consequence a reader agrees to, not an instruction to go and edit one of
    these files — the ids that matter go back to the server in `data-also`, and
    that list is a compare-and-swap on the shape of the deletion rather than
    anything drawn.

    The id is the fallback, exactly as it is in the table's `titleOf`: a record
    with no title is one nobody can find again, which every create path already
    refuses, and a plan hand-written in git can still hold one.
    """
    return [
        (index.records[one].title.strip() or one) if one in index.records else one for one in ids
    ]


def _cascade_facts(index: Index, record_id: str) -> dict:
    """What deleting this record takes with it, and the words that say so.

    **Two panels ask this now, and that is the whole reason it exists.** The
    record page's `.confirming` has drawn these two sentences since the delete
    button did; the right-click menu's `Delete…` reaches the same answer through
    `GET /api/cascade/{id}` (`web.py`). `cascade_of` (`index.py`) was already the
    one derivation of the CONSEQUENCES — a second panel deriving them
    independently is a panel that can be wrong about the commit it is
    authorising — but the SENTENCES were a template, and the sentences are the
    half a reader actually decides on.

    **`also` is ids and `said` is titles, and they are not two spellings of one
    list.** `also` is the compare-and-swap the DELETE route refuses the deletion
    against, in the order that route compares it in (`sorted(doomed + edited)`),
    and nobody reads it. The titles are what somebody about to delete three
    records is checking, because `task-0f1002` answers a question nobody asked.

    **The count and the names are handed over beside the words rather than folded
    into them.** The panel draws the number in `<strong>` and each title in its
    own `.name` chip, and the second of those is not decoration: a title is held
    to one rule, that it is not blank, so there is no character a title cannot
    contain — comma-joining three titles, one of which has a comma in it, offers
    a reader four items and asks them to press Delete on that. A sentence handed
    over as one finished string can keep neither, and the menu's own panel draws
    the same chips from the same parts.
    """
    doomed, edited = cascade_of(index, record_id)
    said = []
    if doomed:
        said.append(
            {
                "kind": "deletes",
                "lead": "This also deletes",
                "count": len(doomed),
                "mid": f"record{'' if len(doomed) == 1 else 's'} filed under it:",
                "names": _titles_for(index, doomed),
                "tail": "",
            }
        )
    if edited:
        said.append(
            {
                "kind": "frees",
                "lead": "It also stops",
                # No count. The loud line's number is the thing being agreed to;
                # this line is a field being edited on records that keep their
                # files, and drawing the two the same way teaches people to skim
                # both — which is the argument `.reach.mild` is already written
                # from in `styles.py`.
                "count": None,
                "mid": "",
                "names": _titles_for(index, edited),
                "tail": (
                    "depending on it. That record keeps its file."
                    if len(edited) == 1
                    else "depending on it. Those records keep their file."
                ),
            }
        )
    return {
        "also": [*doomed, *edited],
        "deletes": doomed,
        "frees": edited,
        "said": said,
    }


def render_detail(
    index: Index,
    links: Links = STATIC,
    only: str | None = None,
    base_commit: str | None = None,
    may_write: bool = False,
    editor: str = "",
    creating: str | None = None,
    signed_in: str = "",
) -> str:
    """Every record, exactly one — or one that does not exist yet.

    The server serves one per route; the static build serves them all in a page
    that hides everything but the hash. Same markup, so the two cannot drift.

    `creating` is the kind being made. The create page was a forked template
    once (`_NEW`), and a fork is what the issue and note pages proved a fork
    does; it is now this template with a blank record, the union of every
    kind's fields, and `data-kinds` deciding what shows.
    """
    if creating is not None:
        # A blank record through the same row machinery. No id (the server
        # mints it), no cascade (nothing to delete), no problems (nothing has
        # been refused yet).
        fields = _KIND_MODELS[creating].model_fields
        blank_rows = _new_rows()
        rows: list[dict] = [
            {
                "id": "",
                "title": "",
                "kind": creating,
                "parent": None,
                "parent_link": "",
                "contains": "",
                "problems": [],
                "hints": [],
                "progress": None,
                "body": Markup(""),
                "rows": blank_rows,
                # The blank the kind would be. The script restates it from the
                # controls as soon as there are any, and on every change after.
                "fold": _folded(
                    fields["status"].default,
                    fields["priority"].default,
                    None,
                    [row for row in blank_rows if creating in row["kinds"].split()],
                ),
                "raw_body": "",
                "waived": [],
                "also": [],
                "reach": [],
                # Explicit rather than riding Jinja's default Undefined
                # stringifying to "": the "never on the creating article" rule
                # below must survive a move to StrictUndefined, not hold by
                # accident.
                "promote": Markup(""),
            }
        ]
    else:
        rows = _detail_rows(index, links, only)
        # Every record gets its facts, not only the one being served on its own
        # route: the static export renders them all, and it is the same page.
        # `records`, not `plan`: this page is every record's page — spec §2
        # puts it on the total side of the inversion, and the day an unplanned
        # rung lands its records get their pages through this line unchanged.
        for row in rows:
            record = index.records[row["id"]]
            row["rows"] = _fact_rows(index, record, links, signed_in)
            row["fold"] = _folded(
                record.state(index.records), record.priority, record.owner, row["rows"]
            )
            row["raw_body"] = record.body
            row["comments"] = row["comments_toggle"] = Markup("")
            if base_commit is not None and only == row["id"] and creating is None:
                threads = threads_of(record, index.comments.get(row["id"]))
                marks = marks_of(threads)
                if marks:
                    row["body"] = _body_html(record, links, marks=marks)
                row["comments"] = comments_panel(row["id"], threads, links, may_write)
                row["comments_toggle"] = comments_toggle(
                    open_count(index.comments.get(row["id"]))
                )
            # Which gates the record has switched off, for `waivedOn` — read by
            # Save and by the marks on the labels. A switch with a box of its own
            # (`review_waived`) is read off the box instead; `prs_waived` has none,
            # because it is set by answering the question.
            row["waived"] = [name for name in WAIVERS.values() if getattr(record, name, False)]
            # What deleting it would take with it, drawn into the confirmation
            # before anybody presses anything — the ids that go back to the
            # server as `data-also`, and the sentences that name the same
            # records by title. Both out of `_cascade_facts`, which is also what
            # `GET /api/cascade/{id}` answers the menu's own panel with: a panel
            # that listed the consequences from a second derivation of them
            # would be a panel that can be wrong about the commit it is
            # authorising.
            facts = _cascade_facts(index, row["id"])
            row["also"], row["reach"] = facts["also"], facts["said"]
            # The promote panel, where the record is. It lived on the two
            # deleted inbox pages; a kind that is not promotable gets an empty
            # Markup, and the static export gets one for everything because
            # there is no server to post to. Never on the creating article:
            # there is nothing to promote yet, and a control whose only answer
            # is a refusal is a dead end a person can only find by pressing it.
            # And never for a reader the server would refuse — `may_write`,
            # the question the Delete control and the view switcher already
            # ask (see the render kwargs below): reads here are public, and a
            # Promote whose one answer for this person is a 401 is a dead end
            # of the same shape.
            row["promote"] = (
                _promote_html(
                    row["id"],
                    PROMOTABLE[record.kind],
                    _PROMOTE_HINTS[record.kind],
                    base_commit or "",
                    links,
                )
                if base_commit is not None and may_write and record.kind in PROMOTABLE
                else Markup("")
            )
    # A session the server would take a write from, on a record that exists:
    # what the room's bytes are gated on, and the right-click menu as well.
    in_a_room = base_commit is not None and may_write and creating is None
    # The menu, and only where it has something to be about: one stored record's
    # own page. Not the static export (no `base_commit`), not a reader, not the
    # create form, which has no record to link a selection to yet, and not the
    # index of every record.
    selecting = in_a_room and only in index.records
    # The create form's picker, the kind chip's menu and the selection menu's
    # kinds: only the kinds this plan has, because each one leads to a write the
    # server refuses for a kind that is off. `index.kinds` is `Config.allows`'s
    # set, carried.
    kinds = tuple(kind for kind in KINDS if kind in index.kinds)
    body = _compiled(_DETAIL).render(
        records=rows,
        groups=[] if creating else _by_status(rows),
        # Every record this page holds, not the one in the URL: the static export
        # is all of them in one file, and the shell's banner has no other way to
        # tell "somebody changed what you are reading" from "somebody changed
        # something".
        showing=[] if creating else [row["id"] for row in rows],
        single=creating is not None or only is not None,
        creating=creating,
        kinds=kinds,
        # Wherever the form is, which is wherever the Template button is: the
        # record page offers the same bodies the create form starts from.
        templates=_offered_templates(index) if base_commit is not None else [],
        links=links,
        editable=base_commit is not None,
        # The Delete control asks for both, and `editable` alone is not enough.
        # `editable` means "there is a server to talk to"; this asks "would that
        # server take a write from you", which is the question `may_write`
        # answers — see the note on `yjs` below, and `may_write` in `web.py`.
        # A reader offered a Delete button is offered a 401 dressed as a control.
        may_write=may_write,
        base_commit=base_commit or "",
        statuses=STATUSES,
        # `linkable=True`: this is a page with a document being written in it, so
        # the blob carries the list `attachBodyCompletion` completes records from.
        combobox=_combobox_html(index, linkable=True, live=base_commit is not None),
        # Gated in the template, with the toolbar it serves.
        tables=_TABLES,
        required=_REQUIRED_JS,
        hill=_HILL_JS,
        # The popup every date box here opens, and only where there is a box to
        # open it. `_control_html` draws a date as text for a reader, so this
        # page in read mode — which is what the static export writes to
        # `detail.html` — has no `input[type="date"]` anywhere on it, and the
        # block is 60 KB — 53 of script and 7 of stylesheet. The same gate the
        # table already makes at `pop=`, and the same one `/help` and `/people`
        # are kept out by: the criterion is "has a date field", and a page in
        # read mode has not got one.
        calendar=_calendar_js(index) if base_commit is not None else Markup(""),
        viewbar=_viewbar(_editing_possible(base_commit, may_write)),
        # Empty while creating, where there is no record yet to have a slide of
        # — the template already guards it, and passing the control anyway would
        # mean a link to `/detail/?view=slide`.
        slidebar=_slidebar(only, links) if only else Markup(""),
        # The machine drives the segments; a non-writer has neither, or the
        # script would throw on `getElementById` of a control `_viewbar`
        # deliberately withheld.
        views=_VIEWS if may_write else Markup(""),
        splitter=_SPLIT_HANDLE,
        # The same gate the two lines below carry, and one more: the address had
        # to ask. See `_ace`.
        ace=_ace() if _ace_wanted(editor, base_commit, may_write) else Markup(""),
        acesurface=_ACE_SURFACE if _ace_wanted(editor, base_commit, may_write) else Markup(""),
        # Only where there is a server to talk to, and only for somebody it would
        # take a frame from. The static export renders the same template with
        # `editable` false, so it carries neither the library nor the script — a
        # page opened from a memory stick has no socket to open and nothing in it
        # that would try.
        #
        # `may_write` is the second half and it is newer: reads here are public,
        # so most page loads are readers, and a reader was given the socket code
        # anyway. It knocked five times, was correctly refused five times, and put
        # five red lines in the console of a page that was working exactly as
        # designed — which is how a real error comes to be ignored. It also
        # carried the Yjs bundle to do it.
        #
        # The answer comes from `writer` on the server (see `may_write` in
        # `web.py`) and not from `/api/me`, which the shell already fetches: that
        # route answers `viewer`, and under `--auth dev` there is no session while
        # the write is permitted. A gate on the corner would silence the editor in
        # exactly the mode this tool is tried in.
        #
        # And never when creating: a record with no id has no room to join,
        # exactly as the old create page never carried these bytes.
        yjs=_yjs() if in_a_room else Markup(""),
        coedit=_COEDIT if in_a_room else Markup(""),
        # The menu's script with its write half — this host's one item creates a
        # record, and `_pop_js` without the index draws "Editing is unavailable"
        # — less everything only a row's menu runs, and the block that hosts it.
        selecting=(_pop_js(links, index, rows=False) + _SELECTION_JS) if selecting else Markup(""),
        selection=_selection_about(index.records[only], kinds, index) if selecting else None,
        refile=_refile_ladder(index) if base_commit is not None else None,
        review=COMMENTS_JS if any(row.get("comments") for row in rows) else Markup(""),
    )
    # Beside the widget and under the same gate, and LAST in the concatenation:
    # the calendar's own rules are written to win their ties on source order —
    # see the ladder comment in `calendar.py` — and a sheet appended after them
    # takes those ties instead. A plain `str` on both sides, deliberately:
    # `str + Markup` would take markupsafe's `__radd__` and escape every `>` in
    # the two sheets in front of it.
    style = _DETAIL_STYLE + _SUGGEST_STYLE
    if any(row.get("comments") for row in rows):
        style += COMMENTS_STYLE
    if selecting:
        style += _POP_CORE_STYLE
    if base_commit is not None:
        style += _CALENDAR_STYLE
    if creating is not None:
        # No nav item marked, deliberately: `aria-current="page"` claims a page
        # within the set, and pressing Table from this form abandons it rather
        # than staying put. With nothing lit, the <h1> is what names the page.
        return _page(
            f"New {creating}",
            body,
            style,
            links,
            unreadable=index.unreadable,
            unusable=index.unusable,
            fills=True,
            face=index.face,
        )
    # A served record page is of one record, and its tab is that record's title.
    # The export's single page of every record is retitled by `show` as the hash
    # moves, and opens on the list.
    shown = index.records.get(only) if only else None
    heading = (shown.title or shown.id) if shown else "Records"
    return _page(
        heading,
        body,
        style,
        links,
        "detail",
        index.unreadable,
        index.unusable,
        # The index of every record, and every record, and the create form all
        # come out of this one function — so all three scroll inside the shell's
        # box and all three keep the nav and the footer. This page has nothing to
        # pin above the box: the record's own header travels with it and the
        # commit bar's `position: sticky` holds against the box instead of
        # against the window, which is the same result by the same rule.
        fills=True,
        face=index.face,
    )


# Every kind a record can be filed under, read off the ladder: a picker offers
# these and nothing else, so nothing else is baked into the page.
_HOLDING = frozenset(kind for kinds in PARENT_KINDS.values() for kind in kinds)


def _refile_ladder(index: Index) -> dict:
    """What the kind panel offers as a new parent: the ladder and its holders.

    The panel asks it only when a record's parent cannot hold the kind it is
    becoming, and the answer is the same rule `rekind_plan` applies on the
    server — `PARENT_KINDS`, shipped — so the picker cannot offer a parent the
    route would refuse for its kind. Each holder carries its own parent, which
    is how the panel groups the ones beside this record first and leaves out
    the ones below it.
    """
    return {
        "under": {kind: list(kinds) for kind, kinds in PARENT_KINDS.items()},
        "holders": [
            {"id": record_id, "kind": held.kind, "title": held.title, "parent": held.parent}
            for record_id, held in sorted(index.plan.items())
            if held.kind in _HOLDING
        ],
    }


def _selection_about(record: Record, kinds: tuple[str, ...], index: Index) -> dict:
    """What `attachSelectionMenu` (`editor.py`) is told about this page.

    The edited record, which a new one defaults to being filed under; the kinds
    this plan has, which is `Config.allows` and the only kinds the create route
    takes; and every planned record that can hold another, which is what the
    form's parent picker offers. Only the holders and not the plan: a task holds
    nothing, and on a plan of four hundred records most of them are tasks.
    """
    return {
        "id": record.id,
        "kind": record.kind,
        "title": record.title,
        "kinds": list(kinds),
        "holders": [
            {"id": record_id, "kind": held.kind, "title": held.title}
            for record_id, held in sorted(index.plan.items())
            if held.kind in _HOLDING
        ],
    }


_PROMOTE = """
<div id="promote">
  {% if kinds|length > 1 %}
  <label for="into">Promote this into</label>
  <select id="into" autocomplete="off">
    {% for value, label in kinds %}<option value="{{ value }}">{{ label }}</option>
    {% endfor %}
  </select>
  {% endif %}
  <button type="button" id="promote-go" class="button primary">Promote</button>
  <span id="promoted" role="status" aria-live="polite"></span>
  <p class="hint">{{ hint }}</p>
</div>
<script>
{#- An IIFE, because this fragment lands on a page that has already declared
    FORM, SAVE and BASE at top level and a second `const` of any of them is a
    SyntaxError that takes the whole script block with it — including the save
    button, which is the control this bar sits beneath. -#}
(() => {
  const GO = document.getElementById('promote-go');
  const INTO = document.getElementById('into');
  const SAID = document.getElementById('promoted');
  GO.onclick = async () => {
    // Disabled first and never re-enabled on success. Promotion mints a record,
    // so a second press is a second pitch — and the page navigates away rather
    // than staying on a note that now has to be reloaded to look right.
    const offline = OUTBOX.needs('Promoting');
    if (offline) {
      SAID.textContent = offline;
      return;
    }
    GO.disabled = true;
    SAID.textContent = '';
    try {
      const response = await fetch('/api/promote', {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify({
          source: {{ source|tojson }},
          kind: INTO ? INTO.value : {{ only|tojson }},
          // The newest commit this page knows the note's body at: a save no
          // longer reloads, so the commit the page was rendered at can be one
          // that is missing what was just saved.
          base_commit: typeof BASELINE !== 'undefined' ? BASELINE : {{ base_commit|tojson }},
        }),
      });
      // `answerOf` and not a bare `response.json()`: a 500 answers in
      // `text/plain` and the parse rejects on it, which took the whole of this
      // handler with it — Promote left disabled, `#promoted` empty, and nothing
      // to say whether a record had been minted.
      const answer = await answerOf(response);
      if (!response.ok) {
        GO.disabled = false;
        SAID.textContent = refusal(answer, response.status);
        return;
      }
      location.href = {{ record|tojson }} + answer.id;
    } catch (error) {
      // The connection went while the request was in the air. There was no
      // `catch` at all, and the button is disabled on the first press and never
      // re-enabled on success — so a rejection left a dead control with no
      // sentence beside it, which is the one state this bar cannot be got out of
      // without a reload.
      //
      // Re-enabled, and no claim about what reached the server: a fetch rejects
      // when the answer is lost as readily as when the request never left.
      // Promotion MINTS a record, so a repeat that both landed is two of them —
      // the advice is to look first, not to press again.
      GO.disabled = false;
      SAID.textContent = `Not promoted — ${error.message}. Reload this page before `
        + 'pressing Promote again: if the first press landed, a second would make '
        + 'a second record.';
    }
  };
})();
</script>
"""
