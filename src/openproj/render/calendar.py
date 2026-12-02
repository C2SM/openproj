"""The calendar a date field opens, and the cycles drawn inside it.

**The native popup is browser chrome.** An `<input type="date">` opens a calendar
no stylesheet in this repository can reach — not a day cell, not a weekend, not
anything. So a cycle band inside one is a widget or it is nothing.

**The input stays; only the popup is replaced.** The table's whole date path is
built on native semantics: a half-typed date reads `value === ''`, which `coerce`
maps to null, so a blur with `validity.badInput` is refused rather than silently
clearing somebody's field. A text box has none of that, and re-deriving it by
hand is how a date gets wiped without a word. So the element is untouched,
`::-webkit-calendar-picker-indicator` is hidden, and `input.value` stays the only
channel between this widget and the rest of the app.

**A coarse pointer keeps the native picker.** The OS wheel beats a hand-rolled
grid under a thumb, and this is the first `pointer: coarse` rule here — the phone
claim is asked through `measured_on_a_phone`, which overrides the viewport rather
than the window, because Chrome will not open a window below 500px and 500px is
above this app's one narrow breakpoint.

**Here and not in `shell.py`.** That file is four thousand lines and ships on all
twelve pages, two of which — `/help` and `/people` — have no date field anywhere
on them. `pop.py` made the same argument for the same reason.

The library is `vanillajs-datepicker`, vendored; `design/cycle-calendar.md` has
the audit, the probe and the three costs it was taken with. The short version of
the costs, because each has a test whose reason is not obvious otherwise: the
bundle carries no ARIA at all, a value set from outside does not reach it, and
content injected into a day lands in that day's accessible name.
"""

from __future__ import annotations

from markupsafe import Markup

from ..index import Index
from ..model import cycle_chip, cycle_name
from ..vendor import _library, _notice
from .env import _fragment

# The stylesheet, re-tokened. Upstream's is 60 rules carrying 26 hardcoded colour
# literals, which is 26 values that would be right in one theme and wrong in the
# other three. Only the rules this app actually shows are kept — the package
# styles four framework variants and a range picker, none of which is drawn here.
#
# A plain `str` and not `Markup`, because a page concatenates its sheets —
# `_DETAIL_STYLE + _SUGGEST_STYLE + _CALENDAR_STYLE` — and `str + Markup` takes
# markupsafe's reflected `__radd__`, which would escape every `>` and `&` in the
# sheets in front of it. Every other style constant here is a `str` for the same
# reason, whether or not its author knew it.
_CALENDAR_STYLE = """
.datepicker { width: min-content; }
.datepicker:not(.active) { display: none; }
.datepicker-dropdown { padding-top: 4px; position: absolute; z-index: 40; }
/* Opened above its box the gap goes under the card, or the card's last 4px sit
   over the top of the box. Upstream's sheet carried this pair and the pruning
   kept only the first half, which was unseen while a popup hardly ever opened
   upward. `keepInTheWindow` opens one upward whenever the window is short. */
.datepicker-dropdown.datepicker-orient-top { padding-top: 0; padding-bottom: 4px; }
.datepicker-picker {
  background: var(--surface); border: 1px solid var(--line); border-radius: 6px;
  box-shadow: 0 6px 18px rgb(0 0 0 / .18); display: flex; flex-direction: column;
  color: var(--fg); font: inherit;
}
.datepicker-header .datepicker-controls, .datepicker-footer .datepicker-controls { padding: 4px; }
/* Clear spans the card, the way the native popup's did: one button under a
   seven-column grid reads as belonging to whichever column it happens to sit
   under. */
.datepicker-footer .datepicker-controls .button { flex: auto; }
.datepicker-controls { display: flex; }
.datepicker-controls .button {
  background: var(--surface-2); border: 1px solid var(--line); border-radius: 4px;
  color: var(--fg); cursor: pointer; font: inherit; padding: 2px 8px;
}
.datepicker-controls .button:focus-visible { outline: 2px solid var(--focus); }
/* The seven columns, stated once for the two rows that have to agree.

   `.days-of-week` had no rule here at all and the header read `MoTuWeThFrSaSu`
   — seven inline spans in an unstyled block, over a grid that was laid out
   correctly underneath them. The pruning note above says only the rules this
   app shows are kept, and this is a row it shows; it went out with the four
   framework variants that it sits next to in upstream's sheet.

   One custom property rather than `14.2857%` written twice, because two copies
   of one number is the defect this repository keeps paying for: the header and
   the grid are the same seven columns or the picker is unreadable, and nothing
   about a stylesheet makes that obvious to whoever edits one of them. */
.datepicker-picker { --day-column: 14.2857%; }
.days-of-week, .datepicker-grid { display: flex; flex-wrap: wrap; width: 15.5rem; }
.days-of-week .dow {
  align-items: center; color: var(--muted); display: flex; font-size: 11px;
  height: 1.5rem; justify-content: center; width: var(--day-column);
}
.datepicker-cell {
  align-items: center; border-radius: 3px; cursor: pointer; display: flex;
  height: 2rem; justify-content: center; position: relative; width: var(--day-column);
}

/* The ink on a cell is a ladder of three rungs, every one of them (0,2,0) and
   resolved by source order alone: a day spilled over from the neighbouring
   month is muted, a day outside the allowed range is fainter still, and the
   selected day — last block in this sheet — takes the accent's ink to sit on
   the accent's fill.

   The muting used to be `.next:not(.disabled)`, which is (0,3,0), and that is
   the bug this ladder replaces. `:not()` forwards its argument's weight, so
   those two selectors outranked every rule in the `.selected` block below;
   the library's `renderCell` adds `selected` to a spill-over cell as readily
   as to an in-month one, so the day the popup was opened to show rendered
   `var(--muted)` on `var(--accent)` — 1.36:1 in the light theme, 1.12:1 in
   dark, against 7.6:1 for the `--on-accent` it was meant to have. The number
   was there and effectively not drawn. Reachable by opening the picker on any
   record dated mid-month and pressing Next.

   Order now does what the `:not()` did — `.disabled` follows and beats it for
   a spill-over day that is also out of range — and the weakening is the point
   rather than a side effect: a rule that wins only on order can lose ground
   to a rule below it and can never take ground from one, so what this now
   beats is a subset of what it beat before, and the `.selected` block is
   below it. */
.datepicker-cell.next, .datepicker-cell.prev { color: var(--muted); }
.datepicker-cell.disabled { color: var(--empty); }
.datepicker-cell:not(.day) { width: 25%; }

/* A cycle, drawn the way the timeline draws one: the band under the days it runs
   for, the dimmer fill under its cool-down, and an edge on the two days that are
   facts rather than tints. Adjacent cycles alternate two tints of one ink — hue
   is the channel a dichromat loses.

   All four fills are (0,2,0) or (0,3,0) and they are written in the order they
   must resolve in, so say how: `.cyc-alt` follows `.cyc` and beats it on order
   for a cycle wearing the second tint; `.cyc-cool` follows both and beats them
   for a cool-down day; and `.cyc-alt.cyc-cool` is (0,3,0) and beats all three,
   which is what keeps that cycle's cool-down on that cycle's tint instead of
   collapsing every cool-down in the month to one colour. */
.datepicker-cell.cyc { background: var(--band); }
.datepicker-cell.cyc-alt { background: var(--band-alt); }
/* The timeline paints its cool-down as `--line` at 50% OVER the band, so the
   colour a reader has learnt is the mix and not `--line`. A cell has one
   background and nothing to layer over, so the mix is computed rather than
   stacked — the same colour by the other route. */
.datepicker-cell.cyc-cool { background: color-mix(in oklab, var(--line) 50%, var(--band)); }
.datepicker-cell.cyc-alt.cyc-cool {
  background: color-mix(in oklab, var(--line) 50%, var(--band-alt));
}
/* Inset, and on a flex div rather than a cell of a `border-collapse: collapse`
   table — which is where this repository's unpainted `box-shadow` was, resolving
   to exactly the asserted value and drawn as nothing at all. */
.datepicker-cell.cyc-opens { box-shadow: inset 2px 0 0 var(--band-edge); }
.datepicker-cell.cyc-closes { box-shadow: inset -2px 0 0 var(--band-edge); }

/* The library's roving cursor. An outline and not a background, because a
   background here is (0,3,0) and would silently beat all four band rules: the
   band would vanish from whichever day the keyboard is on, which is the one day
   the reader is asking about. */
.datepicker-cell.focused:not(.selected) { outline: 2px solid var(--focus); outline-offset: -2px; }

/* Last, and it has to be: the selected day is the answer to the question the
   popup was opened to ask, so it takes the ground from whatever is under it.

   Three of the four band fills are (0,2,0), and order alone would beat those —
   a bare `.datepicker-cell.selected` here wins them because it is written
   after. The fourth is `.cyc-alt.cyc-cool` at (0,3,0), which order cannot
   reach, so the combinations are spelled out to meet it at (0,3,0) and take
   the tie on order. Without them the one day that broke was an odd cycle's
   cool-down day: it kept the band as its ground and took `--on-accent` as its
   ink — white on pale blue in the light theme.

   The list is the ground and not the ink. A cell's colour is settled by the
   three-rung ladder at the top of this sheet, which is why `.next` and `.prev`
   are absent here and need no entry: they lost their `:not()` weight so that
   `.datepicker-cell.selected` outranks them on order, the way it outranks
   `.cyc`. Anything the library adds to a cell in future is the same case — it
   earns a line here only if it sets a background at (0,3,0). */
.datepicker-cell.selected,
.datepicker-cell.selected.cyc,
.datepicker-cell.selected.cyc-alt,
.datepicker-cell.selected.cyc-cool {
  background: var(--accent); color: var(--on-accent);
}

/* The cycle's number, on its first build day only. Small, and after the day
   number: a badge injected in front of it read "3 3" to a screen reader, so it
   is `aria-hidden` and the day comes first. */
.datepicker-cell .cyc-n {
  color: var(--muted); font-size: 9px; font-weight: 600; line-height: 1;
  position: absolute; right: 2px; top: 2px;
}
/* On the accent ground the muted ink is the one thing on the cell that does not
   follow the fill, so it goes with it. */
.datepicker-cell.selected .cyc-n { color: var(--on-accent); }

/* The fastest path to the date somebody actually wants. A row of real controls
   with real names, not hints. */
.cyc-chips { border-top: 1px solid var(--line); display: flex; flex-wrap: wrap;
  gap: 4px; max-width: 15.5rem; padding: 6px; }
.cyc-chips button {
  background: var(--surface-2); border: 1px solid var(--line); border-radius: 999px;
  color: var(--fg); cursor: pointer; font: inherit; font-size: 11px; padding: 1px 8px;
}
.cyc-chips button:focus-visible { outline: 2px solid var(--focus); }

/* The native indicator is hidden only where our popup actually opens. Under a
   coarse pointer it stays, and so does the OS wheel behind it.

   `not (pointer: coarse)` and not `(pointer: fine)`, which is what this said
   first and which named the wrong case. `pointer` reports the PRIMARY pointing
   device, and a machine with none at all — a keyboard-only desktop, a kiosk, a
   headless browser — reports `pointer: none`, which is neither. Asking for
   `fine` therefore withheld the widget from every reader who has no mouse,
   which is exactly the reader the bands are least replaceable for: there is no
   hovering a band to find out what it is. Only a thumb is meant to be excluded,
   so a thumb is what the query names. CI found this the honest way — the Ubuntu
   runner's headless Chrome reports no pointer, so three tests that open the
   popup by focusing a box failed there and passed on a laptop, which reports a
   trackpad. */
@media not (pointer: coarse) {
  input[type="date"]::-webkit-calendar-picker-indicator { display: none; }
}

/* Firefox, where the rule above is not wrong but inert: there is no
   `::-webkit-calendar-picker-indicator` to hide, Firefox draws a calendar button
   of its own, and it exposes no pseudo-element for it (Mozilla bug 1812397, open).
   `appearance: none` does not remove it and `preventDefault` on `mousedown` does
   not stop the click that opens it (bug 1647711), so the button cannot be
   suppressed — only clipped away.

   **What was actually reported: two pickers.** Since Firefox 109 the native one
   opens ONLY from that button and no longer from a click in the field (bug
   1804879), so ours opened on the field and Firefox's opened on the icon beside
   it — one date box, two calendars, and only one of them knows what a cycle is.

   `clip-path` and not `overflow` on a parent, because clipping is the only thing
   that removes the button from HIT-TESTING as well as from view: measured in
   Firefox, `elementFromPoint` over the clipped strip answers the paragraph
   behind the field instead of the input.

   The clip takes the input's own right border with it, which is why `.datewrap`
   exists and why the border lives there. Measured at the real field width first:
   clipping the input alone leaves a box that is visibly short and open on the
   right, between two full-width fields that are not — so the wrapper is not
   belt-and-braces, it is the difference between this being shippable and not.

   `@supports not selector(...)` asks the stylesheet's half of the question in
   the same words the installer asks its half — `CSS.supports('selector(...)')`
   in `_GLUE` — for the reason the media query above is spelled the way it is:
   two halves of one gate that can drift are one half guarded. Chrome answers
   true to it and Firefox false, measured in both. */
@supports not selector(::-webkit-calendar-picker-indicator) {
  @media not (pointer: coarse) {
    .datewrap { display: block; }
    .datewrap > input[type="date"] {
      background: none; border: 0; border-radius: 0; padding: 0; width: 100%;
      /* Wide enough for the button at the font sizes this app uses, and the
         field's own right padding sits inside the wrapper now, so nothing the
         reader can see is inside the clipped strip. */
      clip-path: inset(0 1.6rem 0 0);
    }
    /* The focus ring moves to the wrapper with the border. The shell's floor
       puts it on the input, and an outline on a clipped element is clipped too —
       measured — so it would draw three sides of a ring and no fourth. */
    .datewrap > input[type="date"]:focus-visible { outline: none; }
    .datewrap:focus-within { outline: 2px solid var(--focus); outline-offset: 2px; }
  }
}
"""

# The glue: what turns a date box into this widget, and what the widget says to a
# reader who is not looking at it.
#
# `Markup` and not a plain `str`, because it is rendered into `_CALENDAR_JS`
# through `{{ glue }}`: an autoescaped template hands a `str` back with every `<`
# and `&` spelled out, and a script whose `&&` has become `&amp;&amp;` is a
# script that throws on its first line.
_GLUE = Markup("""
// Every picker this page has made, keyed by the box it belongs to. A `Map` and
// not the `WeakMap` it was, because the popups now live on the body and not
// beside their boxes (see `container` in `calendarFor`): a box the table throws
// away no longer takes its popup with it, so `dropOrphans` has to walk this to
// find the ones left behind, and a weak map cannot be walked.
const CALENDARS = new Map();

// **The popup is the body's child, so it has to be told when its box goes.**
// The table replaces its whole tbody on every `draw()`, and a live update can do
// that while a cell's calendar is open: the box is gone, and its popup would stay
// on screen, anchored to nothing and still listening on `document`. An observer
// rather than a hook in `draw()`, for the reason the `focusin` listener below is
// delegated: three hosts build their boxes at runtime and a hook per host is
// three places for one to be forgotten.
//
// Only removals are looked at, and the walk is over this page's pickers — one
// per date box anybody has opened — and not over the nodes that were removed.
function dropOrphans(records) {
  if (!records.some((record) => record.removedNodes.length)) return;
  for (const [box, picker] of CALENDARS) {
    if (box.isConnected) continue;
    picker.destroy();
    CALENDARS.delete(box);
  }
}
new MutationObserver(dropOrphans).observe(document.documentElement,
  { childList: true, subtree: true });

// And when anything moves the box, the popup follows it. Beside the box it moved
// with the box for free; on the body it stays where it was put while the box
// scrolls away under it — inside `.pagefill`, inside the record page's fields
// pane, inside the table's own scroller. Capture, because a scroll on an element
// does not bubble to the window. The `.suggest` list beside a combobox is parked
// the same way and follows the same two events (`attachSuggest`).
function placeOpenCalendars() {
  for (const picker of CALENDARS.values()) if (picker.active) picker.picker.place();
}
addEventListener('scroll', placeOpenCalendars, true);
addEventListener('resize', placeOpenCalendars);

// The picker hands `beforeShowDay` a LOCAL-midnight Date. `toISOString()` on one
// of those prints the day BEFORE anywhere east of Greenwich, so every cell is
// judged as its own predecessor and every edge lands a day late: measured at
// UTC+2, a cycle opening on the 17th drew its edge and its number on the 18th.
// One cell out for every reader in Europe, exactly right for every reader in
// London, and no reader can tell which of the two they are. So the date is read
// in local parts — the same three numbers the picker used to build the cell.
function isoOf(day) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
}

// A day, spelled out for a reader who is not looking at it. The one place an ISO
// string becomes a sentence here, because the cells and the chips are naming the
// same fact and two formatters is two shapes for it.
//
// `${iso}T00:00` and not `new Date(iso)`: a bare ISO date is parsed as UTC, so
// west of Greenwich it spells the day before. That is `isoOf`'s defect arriving
// by the other door — one cell out for a whole hemisphere, exactly right for
// London, and no reader can tell which of the two they are.
//
// `undefined` as the locale, which is the reader's own: a date is one of the few
// things every locale writes differently and the app has no better answer than
// the machine's. The library's own furniture — the header, Today, Clear — is its
// `en` table and stays English; that difference is the library's and not ours.
function spelled(iso) {
  return new Date(`${iso}T00:00`).toLocaleDateString(undefined,
    { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
}

// Which of the two jobs this box has, asked of the box itself.
//
// `tl-from` and `tl-to` on the timeline pick a WINDOW TO LOOK AT and not a date
// work happens on, so a band behind the days of cycle 3 answers a question
// nobody is putting to them. The chips stay there — "show me cycle 3" is the
// common ask on exactly those two fields, and it is the whole reason a reader
// touches them.
//
// An attribute the renderer sets, and not two ids written in here: a calendar
// that knows the timeline exists is a calendar that has to be edited when a
// seventh page grows a date field, by somebody who has no reason to open this
// file. Opt OUT rather than in, so a box that says nothing gets the bands — the
// five hosts that had them before this existed say nothing, and a default that
// needed an attribute would have taken the bands off all of them at once.
function drawsCycleBands(box) {
  return box.dataset.cycles !== 'chips';
}

// What `beforeShowDay` gives back per day: the band classes, the edges, and the
// cycle's number on the day it opens.
//
// **Nodes and not a string.** `content` may be a fragment, a string of HTML or
// anything with `forEach` — the library appends the last as it stands. A string
// would make this the one place in the widget where markup is built from data,
// which is a third escaping boundary in a language that has two here (`esc` and
// `textContent`); six injection sites existed at once because six places each
// decided for themselves. Nothing here is typed by a person today, and that is
// an argument for the cheap boundary rather than against it.
//
// **Day number first, badge second, badge `aria-hidden`.** `content` replaces the
// cell's WHOLE contents — `textContent` was set to the day number a line earlier
// and is thrown away — so the day has to be back in it or the calendar draws a
// month of cycle numbers. With the badge in front, day 3 of cycle 3 read "3 3".
function dayInCycle(day) {
  const iso = isoOf(day);
  const found = cycleOf(iso);
  if (!found) return null;
  const classes = ['cyc'];
  // The server's answer, not this cell's arithmetic: which of the two tints a
  // cycle wears is a fact about the cycle NEXT to it, and a `% 2` here read the
  // spelling of the number instead. `CycleWindow` (`index.py`) has the case it
  // got wrong, and the timeline's band carried the same line.
  if (found.window.alt) classes.push('cyc-alt');
  if (found.phase === 'cool') classes.push('cyc-cool');
  if (iso === found.window.opens) classes.push('cyc-opens');
  if (iso === found.window.closes) classes.push('cyc-closes');
  if (iso !== found.window.opens) return { classes: classes.join(' ') };
  const badge = document.createElement('span');
  badge.className = 'cyc-n';
  badge.setAttribute('aria-hidden', 'true');
  badge.textContent = String(found.number);
  return {
    classes: classes.join(' '),
    content: [document.createTextNode(String(day.getDate())), badge],
  };
}

// The semantics the library does not have. Counted rather than assumed: zero
// `aria-*` attributes and zero `role`s in the whole 35 KB. The grid is a div, the
// selected day announces nothing, and a month change is silent.
//
// **Re-applied on every redraw, and the reason is not the one it looks like.**
// The library reuses its forty-two cells — `renderCell` rewrites `className`,
// `textContent` and `dataset.date` on the same `<span>` — so an attribute set
// here SURVIVES a month change. That is worse than losing it: `role` and
// `aria-selected` and the name are then last month's, on this month's day, and a
// reader is told the 14th of August while looking at the 14th of September. A
// test that asked only whether `role` was still there after Next would pass
// against a widget that had never re-run this at all.
//
// **The box is passed in because the name is the band's other half.** A day's
// accessible name is where the band is said to a reader who is not looking at
// the screen, so a window field that draws no bands must not announce any
// either — otherwise the two readers are told different things about the same
// control, which is the failure the band was taken off it to avoid.
function describeGrid(picker, box) {
  const banded = drawsCycleBands(box);
  const root = picker.picker.element;
  const grid = root.querySelector('.datepicker-grid');
  if (!grid) return;
  grid.setAttribute('role', 'grid');
  for (const cell of grid.querySelectorAll('.datepicker-cell')) {
    cell.setAttribute('role', 'gridcell');
    // `dataset.date` is the cell's own timestamp and the library sets it on the
    // day view alone; the month and year views have none, and a name read off
    // their text is the right name there.
    const iso = cell.dataset.date ? isoOf(new Date(Number(cell.dataset.date))) : null;
    const found = iso && banded ? cycleOf(iso) : null;
    // Written rather than left to the cell's contents: the contents are a day
    // number and a badge, and the badge is hidden precisely so it is not read —
    // which leaves "14" as the whole of what the cell would otherwise announce.
    const said = iso ? spelled(iso) : cell.textContent;
    cell.setAttribute('aria-label', found
      ? `${said}, cycle ${found.number}${found.phase === 'cool' ? ' cool-down' : ''}`
      : said);
    cell.setAttribute('aria-selected', cell.classList.contains('selected') ? 'true' : 'false');
  }
  // The popup's own region, and not the page's `announce()`. That one writes into
  // `#state` where a page has one, which is the save bar — so a month change
  // would blank "Saved" on the record page, in the one place a reader looks to
  // find out whether their edit landed.
  let live = root.querySelector('[aria-live="polite"]');
  if (!live) {
    live = document.createElement('p');
    live.setAttribute('aria-live', 'polite');
    // `sr-only` is the shell's own name for this and its rule is already on every
    // page that will carry this widget. A second name for it would be a class
    // nothing defines, which is not an invisible region — it is the month drawn
    // twice, once in the header and once underneath it.
    live.className = 'sr-only';
    root.appendChild(live);
  }
  const title = root.querySelector('.datepicker-controls .view-switch');
  if (title) live.textContent = title.textContent;
}

// The fastest path to the date somebody actually wants. The day a cycle opens is
// what most of these fields are being set to, and the gesture this replaces is
// pressing Next eleven times to reach it.
//
// **`type="button"`.** The popup is on the body now and in no form, so a bare
// `<button>` here would submit nothing today. It is kept because the popup was
// inside the record form until `container` moved it, a bare button there
// submitted the form, and a library option is one line from coming back. The
// library's own prev, next, Today and Clear carry the same attribute.
//
// **Nodes and `textContent`**, like `dayInCycle` and for the same reason: this
// widget has no place where markup is built from data, and a row built out of a
// template string would be the first.
function chipsFor(picker) {
  const row = document.createElement('div');
  row.className = 'cyc-chips';
  // `cycle` and not `window`, which is the global this file already reads
  // `matchMedia` off: a loop variable that shadows it is a trap left for whoever
  // next writes a line inside this function.
  for (const cycle of CYCLE_WINDOWS) {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.textContent = cycle.chip;
    // `C37` is three glyphs, which is what fits in a row as wide as the grid and
    // is not a name. The name says what pressing it will do, spelled with the
    // same formatter the day cells use — a reader who meets both hears one
    // sentence about the date and not two shapes of it.
    chip.setAttribute('aria-label',
      `Set the date to ${spelled(cycle.opens)}, the day ${cycle.name} opens`);
    // The value is written and `changeDate` is dispatched, which is what tells
    // the page — see `calendarFor`. The two options are the whole of the
    // difference between a chip and the day cell it stands for, and both were
    // measured rather than chosen.
    //
    // **It does not close, on the pages where there is still a page.**
    // `autohide` is on, so `setDate` would hide the popup — and a chip, unlike a
    // day cell, is a focusable control INSIDE that popup: measured,
    // `document.activeElement` was still the chip after the popup went to
    // `display: none`, which is a reader's focus left on nothing. The grid
    // jumping to that cycle's opening month with the day selected under its band
    // is also the only confirmation the press has happened, and hiding it is
    // hiding the answer.
    //
    // That is the record page and the create form. It is NOT the timeline, and
    // saying so here is the point of the qualifier: `timeline.py` hangs
    // `control.onchange = () => form.requestSubmit()` on every control in its
    // window bar, so the `change` dispatched below applies the window and the
    // browser navigates to `?from=…`. The popup does not close there; it goes
    // with the document.
    //
    // **And that is wanted rather than tolerated.** The control this widget
    // replaces is a native date picker, which fires `change` on a pick too, and
    // every other control in that bar already applies itself on one. A chip that
    // set the box and then waited for a Go button would be the only thing on the
    // page that did — and the `?from=` in the address bar is what makes the
    // window shareable, which is the timeline's own argument for submitting at
    // all. `test_the_timelines_window_fields_get_the_chips_and_not_the_bands`
    // counts that submit.
    //
    // **`forceRefresh`, because the same date is not the same view.** The
    // library skips the re-render when the new date equals the selection, so
    // pressing the chip for the cycle you are already on after paging three
    // months away moved nothing whatever: a control that does nothing on some
    // presses and not others is one nobody can learn. This re-renders from the
    // selection, which is the month the chip names.
    chip.addEventListener('click', () =>
      picker.setDate(cycle.opens, { autohide: false, forceRefresh: true }));
    row.appendChild(chip);
  }
  return row;
}

// Measured at `display: block` and put back, the way the library's own `place()`
// does it: `show()` places the popup BEFORE it adds `.active`, so at this moment
// the card is `display: none` and has no height to measure.
function keepInTheWindow(picker) {
  const element = picker.picker.element;
  const was = element.style.display;
  element.style.display = 'block';
  const card = element.getBoundingClientRect();
  element.style.display = was;
  const box = picker.inputField.getBoundingClientRect();
  const below = box.bottom + card.height <= innerHeight;
  const above = box.top - card.height >= 0;
  const top = below || !above ? box.bottom : box.top - card.height;
  element.style.top = `${top + scrollY}px`;
  element.classList.toggle('datepicker-orient-top', !(below || !above));
  element.classList.toggle('datepicker-orient-bottom', below || !above);
}

function calendarFor(box) {
  let picker = CALENDARS.get(box);
  if (picker) return picker;
  picker = new Datepicker(box, {
    // The native value format, because `input.value` stays the only channel
    // between this widget and the rest of the app: a picker writing `25/12/2026`
    // into a date box writes nothing at all, since the element refuses it.
    format: 'yyyy-mm-dd',
    weekStart: 1,
    autohide: true,
    // The native popup this replaced had a Clear button, and hiding its
    // indicator took that away with it: the library draws its own and draws it
    // at `display: none` unless asked. Without one, emptying a date that has been
    // set meant Backspacing each of its three segments in turn, which nobody
    // finds — jcanton, 2026-10-12, "remove dates for start end from a record
    // even after they've been assigned". It clears through `changeDate`, so the
    // page hears it the way it hears a picked day. Ctrl/Cmd+Backspace is the
    // library's keyboard path to the same thing.
    clearButton: true,
    // `null` is upstream's own default for this option and is what it checks
    // for — `typeof … == 'function' ? … : undefined` — so a window field gets
    // the library's plain grid rather than a hook that returns nothing.
    beforeShowDay: drawsCycleBands(box) ? dayInCycle : null,
    // **On the body, and not beside the box.** Without a container the library
    // does `inputField.after()`, which put the popup inside every box this page
    // wraps a date field in — and three of those are scroll containers. The
    // cycles index's `.pagefill` is `overflow: auto` and only as tall as the form
    // at its foot, so the popup was cut 16px under the field it opened from:
    // jcanton, 2026-12-01, with a screenshot of a calendar reduced to the top of
    // its header. The record page's fields pane and the table's scroller do the
    // same to a box near their lower edge. No `overflow` on an ancestor can clip
    // what is not inside it, which is the argument `.suggest` was moved by.
    container: document.body,
  });
  CALENDARS.set(box, picker);
  // **Above or below is asked of the window, not of the box's scroll container.**
  // The library flips the popup above its box only when the box's nearest
  // scrolling ancestor has no room below — the right frame while that ancestor
  // was clipping the popup, and the wrong one now nothing does. Measured in a
  // 560px window: the create form's date box opened its card downward to 754px,
  // under the footer and off the screen, because the fields pane it sits in had
  // no room above it either. So the library places, and then the window decides:
  // below if the card fits there, above if it fits there instead, and below
  // otherwise, where scrolling the page reaches the rest of it.
  const placeByTheLibrary = picker.picker.place.bind(picker.picker);
  picker.picker.place = () => {
    placeByTheLibrary();
    keepInTheWindow(picker);
  };
  // The six events this library has, counted out of the bundle rather than taken
  // from a list: `show`, `hide`, `changeView`, `changeYear`, `changeMonth`,
  // `changeDate`. There is no `refresh` — a listener for one would be a line that
  // never runs, which is worse than no line because it reads as cover. `hide` is
  // left out on its own merits: nothing needs describing on the way down.
  //
  // They are dispatched on the INPUT and not on the picker, and — measured, by
  // reading the grid from inside the handler — AFTER the render they describe,
  // so this sees the days it is naming. A layer applied once at construction is
  // a layer that is gone the first time anybody presses Next.
  for (const when of ['show', 'changeView', 'changeYear', 'changeMonth', 'changeDate']) {
    box.addEventListener(when, () => describeGrid(picker, box));
  }
  // **The widget writes the box and the page hears nothing.** Measured, by
  // counting what a `<form>` saw when a day was clicked: the box went to
  // 2026-08-21 and the form heard nothing at all. `refreshUI` ASSIGNS
  // `inputField.value`, and a value assigned by script fires no event — the same
  // fact `resetEdits` in `detail.py` is written around — while the only thing
  // the library does dispatch is its own `changeDate`, which nothing outside
  // this file listens for. The record page marks itself dirty from `input` and
  // `change` on the form and the table commits a cell from `change`, so a day
  // picked in this popup was an edit the save bar did not know about and a cell
  // that never committed: the value on screen, and nothing holding it.
  //
  // Both events and in that order, because that is what a native date field
  // fires when a person picks a date, and every page here was written against a
  // native date field. This is not a loop: `syncCalendar` answers the `change`
  // with `update()`, which compares before it renders and re-dispatches
  // `changeDate` only when the dates actually differ — measured at a recursion
  // depth of one.
  box.addEventListener('changeDate', () => {
    box.dispatchEvent(new Event('input', { bubbles: true }));
    box.dispatchEvent(new Event('change', { bubbles: true }));
  });
  // No row at all when the plan has dated no cycle: a chip row with no chips is
  // a border and a gap saying nothing, under a calendar that is otherwise
  // exactly a calendar. Empty must not look like broken, and this is the shape
  // that rule takes here.
  //
  // Inside `.datepicker-picker` and not on `.datepicker`, which is only the
  // dropdown's positioning box: the card — the surface, the border, the shadow —
  // is the inner element, so a row appended to the outer one is a row of
  // controls floating beside the calendar with `.cyc-chips`'s own `border-top`
  // as the only thing drawn near it.
  if (CYCLE_WINDOWS.length) {
    picker.picker.element.querySelector('.datepicker-picker').appendChild(chipsFor(picker));
  }
  return picker;
}

function openCalendar(box) {
  const picker = calendarFor(box);
  picker.show();
  // `show` fires only when the picker was hidden, and this is also the path a
  // second open takes on a picker that is already up. Cheap and idempotent.
  describeGrid(picker, box);
  return picker;
}

// **A value set from outside does not reach the widget.** Measured:
// `box.value = '2026-12-25'` and a dispatched `change` left `getDate()` on the
// old date and the grid on the old month — a calendar disagreeing with the box
// it belongs to, silently.
//
// `update()` and not `setDate(box.value)`, because it is the library's own "read
// the input field again": an empty box — which is what a cleared field and a
// half-typed date both read as — clears the selection instead of being parsed as
// a date, and a value that already agrees costs a comparison and no render.
// `autohide` is forced off because it defaults to `config.autohide`, which is
// true here, and a popup that shut itself on a Reset would be the widget
// answering a question nobody asked.
//
// **An empty box clears the selection and must not move the month.** A native
// date box reports `value === ''` the instant ANY segment is cleared, so this
// runs on a keystroke and not only on a Reset — and `update()` forces
// `viewDate: undefined`, which makes the library fall back to `defaultViewDate`,
// which is today. Measured through CDP with real key events: a popup open on
// 2026-08-17, typing 2-0-2-7 into the year, and the grid correctly follows to
// February 2027; one Backspace and the header said "September 2026" — neither
// the record's date nor the month that was on screen a keystroke earlier. Before
// this widget nothing synced and the grid stayed where it was put, so throwing
// the reader out of the month they are reading is ours.
//
// The view is read before and put back after rather than the render being
// skipped, because the two halves of `update()` are wanted separately: the
// selection has to go — a cleared box that keeps a day drawn as chosen is the
// widget disagreeing with the box again — and the view has to stay.
// `getFocusedDate`/`setFocusedDate` are the library's own names for it.
function syncCalendar(box) {
  const picker = CALENDARS.get(box);
  if (!picker) return;
  const held = box.value ? null : picker.getFocusedDate();
  picker.update({ autohide: false });
  if (held === null) return;
  picker.setFocusedDate(held);
  // `setFocusedDate` renders, and the library reuses its forty-two cells — so
  // the names `update()`'s own `changeDate` just wrote are last month's on this
  // month's days. The same reason `describeGrid` runs on every redraw.
  describeGrid(picker, box);
}

// **The event arrives on the FORM and not on the box, and that is measured too.**
// The record page's Reset assigns every control and then dispatches ONE `input`
// on the form — `resetEdits` in `detail.py`, whose own comment says why: a value
// assigned by script fires nothing. So a listener that asked whether
// `event.target` was a date box would never run in the one flow this exists for,
// the flow whose entire job is undoing a mistake. The target is therefore asked
// for the date boxes UNDER it as well as for itself, which costs an empty
// `querySelectorAll` on a keystroke in a text field and finds every box a Reset
// just rewrote.
function syncCalendarsIn(target) {
  if (!target || !target.matches) return;
  if (target.matches('input[type="date"]')) syncCalendar(target);
  else for (const box of target.querySelectorAll('input[type="date"]')) syncCalendar(box);
}

// Both events, because the two writers use two. Reset dispatches `input`; a
// `change` is what the boxes themselves announce, including the one this file
// dispatches when the picker writes the value.
for (const when of ['change', 'input']) {
  document.addEventListener(when, (event) => syncCalendarsIn(event.target));
}

// The stylesheet's own question, asked in the same words so the two halves
// cannot drift: the indicator is hidden exactly where this opens. A phone keeps
// the OS wheel, which beats any grid this size under a thumb.
//
// The excluded case is named, rather than the included one required. `pointer`
// reports the primary pointing device and a machine with none reports `none`,
// so `(pointer: fine)` — which is what this asked first — withheld the popup
// from a keyboard-only desktop as well as from a phone.
const COARSE = window.matchMedia('(pointer: coarse)');

// Whether this browser can be told to hide the native picker button. Chrome and
// Safari answer true and the `@media` rule above does the whole job there;
// Firefox answers false, draws a button of its own and offers no way to hide it
// (Mozilla bug 1812397), so the box has to be wrapped and clipped instead.
//
// The capability and not the browser. A user-agent test would be a list of names
// that goes stale the day one of them ships the pseudo-element, and this asks
// the one thing the answer actually depends on: is there something to hide it
// with. `CSS.supports('selector(...)')` is itself young enough to be absent, and
// a browser that cannot answer the question is one we must not wrap — it is
// far likelier to be an old WebKit, where the rule above works, than a Firefox.
const CAN_HIDE_THE_NATIVE_BUTTON =
  !window.CSS || !CSS.supports || CSS.supports('selector(::-webkit-calendar-picker-indicator)');

// The box, inside the wrapper that carries its border on Firefox. Idempotent,
// because it is called from two places and a box that is already wrapped must
// not collect a second one.
//
// Done here in script rather than in the six templates that write a date box —
// and one of those six is the table, which BUILDS its box at the moment a cell
// is opened, so a wrapper in markup would have to be written in Python five
// times and in JavaScript once. This is the file that already decides whether a
// date box becomes this widget at all, and the wrapper is the same decision.
function wrapForClipping(box) {
  if (CAN_HIDE_THE_NATIVE_BUTTON || COARSE.matches) return;
  // **Only a box that wears `.field`, because that class is exactly what the
  // rule carrying the wrapper's border names.** The wrapper takes the box over
  // and the input inside it is stripped of its own, so wrapping a box whose
  // border this app never drew leaves a field with no border at all — which is
  // worse than the second calendar this is here to remove.
  //
  // The table is the case, and it is not hypothetical: its date box is built by
  // `openEditor` with no class on it, wearing the browser's own border, and two
  // rules reach it as a DIRECT child — `td.edit:has(> input[type="date"])` and
  // `td.edit > input[type="date"]`. A span between them and the cell breaks both
  // structurally, on Firefox only, on the one page that makes date boxes for a
  // living. So a date cell in the table keeps Firefox's button and its two ways
  // in; that is what it had before this, and it is not made worse here.
  if (!box.classList.contains('field')) return;
  const parent = box.parentNode;
  if (!parent || (parent.classList && parent.classList.contains('datewrap'))) return;
  const wrap = document.createElement('span');
  wrap.className = 'datewrap';
  parent.insertBefore(wrap, box);
  wrap.appendChild(box);
}

// Every box that is on the page when this runs. The delegated listeners below
// catch a box that arrives later, but they fire on focus — and the button is
// clickable before anything is focused, which is exactly the click that was
// reported.
function wrapEveryBox() {
  for (const box of document.querySelectorAll('input[type="date"]')) wrapForClipping(box);
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', wrapEveryBox);
} else {
  wrapEveryBox();
}

// One delegated listener and not a hook per host. Three of the places a date box
// appears are built at runtime — the table's cells, its draft row and the `#pop`
// form's third face — and none of them exists when this script first runs, so a
// per-host hook is three places for one to be forgotten and a fourth host to
// arrive with none.
document.addEventListener('focusin', (event) => {
  const box = event.target;
  if (box.matches && box.matches('input[type="date"]') && !COARSE.matches) {
    // A box built after the sweep above — the table's cells, its draft row and
    // the `#pop` form all make theirs when they are opened — is wrapped the
    // first time it takes focus, which is before it has been on screen long
    // enough for anybody to reach for the button beside it.
    wrapForClipping(box);
    openCalendar(box);
  }
});

// Alt+↓ is on the `?` sheet wherever a date field is, and only where a pointer
// is fine enough for this calendar to be the one that opens
if (!COARSE.matches) {
  addEventListener('DOMContentLoaded', () => {
    for (const box of document.querySelectorAll('input[type="date"]')) {
      box.dataset.keys = 'calendar';
    }
    labelKeys();
  });
}

// The keyboard's own way in, which is what a combobox uses and what this needs
// for the reader who tabs to the field rather than clicking it: focus alone
// opens the popup, and Alt+Down opens it again after an Escape closed it.
document.addEventListener('keydown', (event) => {
  const box = event.target;
  if (event.altKey && event.key === 'ArrowDown' && box.matches
      && box.matches('input[type="date"]') && !COARSE.matches) {
    event.preventDefault();
    openCalendar(box);
  }
});
""")

_CALENDAR_JS = """
<script>{{ library }}</script>
<script>
const CYCLE_WINDOWS = {{ windows|tojson }};

// Which cycle a day belongs to, and which half of it. Linear over a list that is
// one entry per cycle a plan has ever had — the corpus this was written against
// holds forty-odd, and a binary search over forty is a thing to get wrong rather
// than a thing to gain.
function cycleOf(iso) {
  for (const w of CYCLE_WINDOWS) {
    if (iso >= w.opens && iso <= w.closes) {
      return { number: w.n, phase: iso > w.builds ? 'cool' : 'build', window: w };
    }
  }
  return null;
}
{{ glue }}
</script>
"""


def _calendar_js(index: Index) -> Markup:
    """The library, the plan's cycles and the glue, for a page's template slot.

    The cycles are a template *variable*. A page assembled by substituting into
    finished markup is how a record titled `BARS_JSON` re-inlined a data block
    and how an owner of `x onmouseover=alert(1) y` put a live handler on every
    bar link on the timeline — using no character any escaper touches.

    Always the whole block, including for a plan that has dated no cycle: the
    array is then `[]` and the reader gets a plain calendar. Empty must not look
    like broken, and a field whose popup is missing on some plans and present on
    others is a field nobody can learn.
    """
    windows = [
        {
            "n": window.number,
            "name": cycle_name(window.number),
            "chip": cycle_chip(window.number),
            "opens": window.opens.isoformat(),
            "builds": window.builds_until.isoformat(),
            "closes": window.closes.isoformat(),
            # Carried rather than worked out in the browser. This was
            # `found.number % 2` in `dayInCycle`, which is the alternation keyed
            # on the spelling of the number instead of on which cycle comes next
            # — see `CycleWindow` (`index.py`). The timeline had the same line,
            # so the rule was written twice in two languages and wrong in both;
            # it is now decided once, where the sort that defines "next" is.
            "alt": window.alt,
        }
        for window in index.cycle_windows()
    ]
    return _fragment(
        _CALENDAR_JS,
        # MIT asks for the notice in every copy, the minified bundle carries zero
        # occurrences of `Copyright` and zero of `MIT` — upstream's minifier
        # strips the block — and this file is inlined into every page that has a
        # date field. Same reading, same shape and the same helper as Ace's
        # stripped BSD notice and Inter's OFL one: every rendered page is a copy,
        # a static export mailed to somebody is a redistribution, and a notice
        # that lives only in the repository does not travel with either.
        library=Markup(_notice("datepicker-LICENSE.txt", "vanillajs-datepicker 1.3.4, MIT."))
        + _library("datepicker.min.js"),
        # `|tojson` is `_script_json`, which is this app's one JSON boundary: it
        # spells out `<`, `>` and `&`, so nothing here can end the block it sits
        # in. No cycle window holds one of those characters today, which is
        # exactly the argument against writing a second, narrower boundary for
        # this one payload.
        windows=windows,
        glue=_GLUE,
    )
