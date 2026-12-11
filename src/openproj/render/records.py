"""The landing list, and the two inbox views held to one kind each."""

from __future__ import annotations

from markupsafe import Markup

from ..index import Index, holder_fields, predicates_of, review_fields
from ..model import OPTIONAL_KINDS, RUNG, unread_fields
from .controls import _FILTER_JS, _PLAN_FACETS, _facets_html
from .env import PHONE, _compiled
from .shell import _NAV, STATIC, Links, _page, _titles
from .styles import _CARD_STYLE, _SCROLL_STYLE
from .tokens import LABELS, _ago, _human

_RECORDS = """
{#- Announced, not drawn: the lit nav item already says which view this is. -#}
<h1 class="sr-only">{{ heading }}</h1>
{#- The sentence this view writes about itself rides INSIDE the control bar now,
    at the far end of the search box's line — `_facets_html`'s `aside` slot, which
    the table, the graph and the timeline have used since 2026-08-25. It was a row
    of its own here, which is what made this page's header a different shape from
    theirs. jcanton, 2026-09-16: "/table, /graph, /timeline are consistent with
    their headers […] Records (main), /people, /issues and /notes aren't. can you
    make the latter(s) consistent with the formers?"

    And the create link moves BELOW the bar, into the row the three plan views
    fill with their filter menus — "the [create] buttons for /records, /issues,
    /notes should be just below the search box, in place of the filters that these
    pages don't have". These three filter on the box alone (`fields=()`), so that
    row was empty on them and the button was above the bar instead, which put one
    more thing between the nav and the search box than the other four pages
    have. -#}
{{ facets }}
{%- if creatable %}
<p class="editbar"><a class="button" href="{{ create.href }}" data-keys="new">{{ create.label }}</a>
</p>
{%- endif %}
<div class="table-scroll carded" data-fills><table id="records" class="unfitted"><thead><tr>
  {%- for column in columns %}
  <th data-col="{{ column }}">{{ label(column) }}</th>
  {%- endfor %}
</tr></thead><tbody>
{%- for r in rows %}
  <tr data-id="{{ r.id }}">
    <td data-col="kind"><span class="chip kind-{{ r.kind }}">{{ r.kind }}</span></td>
    <td data-col="title"><a href="{{ links.record }}{{ r.id }}">{{ r.title or r.id }}</a>
      {%- if r.comments %}<span class="cm-count"
        aria-label="{{ r.comments }} open comment{{ '' if r.comments == 1 else 's' }}">
        {{- r.comments }}</span>{% endif %}</td>
    <td data-col="who">{{ r.who or '—' }}</td>
    <td data-col="tags">{{ r.tags|join(', ') or '—' }}</td>
    {%- if timed %}<td data-col="edited">{{ r.ago }}</td>{% endif %}
  </tr>
{%- endfor %}
{#- The no-records state is server-rendered so it is right before any script
    runs and in an export where none may — and inside the table body, with the
    control that gets you out of it, the shape every empty record table here
    takes. The script below redraws the same row for the states only the
    browser can reach; it rewrites the two sentences and never the create
    link, which only the empty-view state can be showing. -#}
  <tr class="nothing" id="records-empty"{% if rows %} hidden{% endif %}><td
      colspan="{{ columns|length }}">
    <p class="headline">{% if not rows %}{{ said.empty_headline }}{% endif %}</p>
    <p class="hint">{% if not rows %}{{ said.empty_hint }}{% endif %}</p>
    {%- if not rows and creatable %}
    <a class="button primary" href="{{ create.href }}" data-keys="new">{{ create.label }}</a>
    {%- endif %}
  </td></tr>
</tbody></table></div>
<script id="landing" type="application/json">{{ payload|tojson }}</script>
{{ filters }}
<script>
// The bar above is `_facets_html`, which renders #q, #query-error and #unfilter
// unconditionally — exactly what `_FILTER_JS` requires, because its listeners
// are unguarded. The rows are server-rendered; this script only hides them, so
// a payload that did not survive the trip degrades to an unfiltered list
// rather than an empty page.
let RECORDS = null;
try {
  RECORDS = JSON.parse(document.getElementById('landing').textContent);
} catch (error) { RECORDS = null; }
let RECORDS_LOADED = RECORDS !== null;
if (!RECORDS_LOADED) RECORDS = {rows: {}};

let recordItems = [...document.querySelectorAll('#records tbody tr[data-id]')];
let recordsEmpty = document.getElementById('records-empty');

// The sentences the server also draws, handed over rather than retyped: the
// empty-view pair was already rendered into the row above when the view was
// empty, and a second spelling here is what would let the two drift.
const SAID = {{ said|tojson }};

// The filters the address set, each as "Owner: ann" in the words the table's
// menus use — this page draws no menu for any of them, so without this the rows
// narrowed and nothing but a Clear button said a filter was on, let alone which.
// Said where the page describes itself, in place of that sentence while any is
// set, and the description comes back when they are cleared.
const RECORDS_ABOUT = document.getElementById('records-about');
const RECORDS_ITSELF = RECORDS_ABOUT ? RECORDS_ABOUT.textContent : '';
function filteredBy() {
  return Object.entries(SAID.fields)
    .map(([field, name]) => [name, params.getAll(field).filter(Boolean)])
    .filter(([, values]) => values.length)
    .map(([name, values]) =>
      `${name}: ${values.map(value => SAID.words[value] || value).join(' or ')}`);
}

// Four states, four sentences, and they must not look like each other: a view
// with no records at all, a payload that did not load, a query that cannot be
// read (whose parse error `sayQueryError` already puts beside the box — the
// row only points at it), and a search that matched nothing. The empty view is
// asked FIRST: with nothing to filter, a sentence about the search box would
// be true and useless. And a search that matched nothing names what did the
// hiding, because a filter from the address is not in the box: "hidden by
// what is in the box" over an empty box points at the one control that is not
// the cause.
let recordsSpoken = '';
function recordsApply(redraw = false) {
  let shown = 0;
  for (const item of recordItems) {
    const row = RECORDS.rows[item.dataset.id];
    const kept = !RECORDS_LOADED || (!!row && matches(row));
    item.hidden = !kept;
    shown += kept ? 1 : 0;
  }
  const by = filteredBy();
  const typed = !!(params.get('q') || '').trim();
  if (RECORDS_ABOUT)
    RECORDS_ABOUT.textContent = by.length ? `Filtered by ${by.join(' and ')}.` : RECORDS_ITSELF;
  let headline = '', hint = '', spoken = '';
  if (!recordItems.length) {
    headline = SAID.empty_headline;
    hint = SAID.empty_hint;
  } else if (!RECORDS_LOADED) {
    headline = 'This search cannot run.';
    hint = 'The page arrived without its search data, so the list is shown unfiltered.';
    spoken = headline;
  } else if (queryError()) {
    headline = 'That search cannot be read.';
    hint = 'What is wrong with it is beside the search box.';
  } else if (!shown) {
    headline = by.length && !typed ? SAID.none_filtered_headline : SAID.none_headline;
    hint = !by.length ? SAID.none_hint : typed ? SAID.none_both_hint : SAID.none_filtered_hint;
    spoken = headline;
  }
  recordsEmpty.querySelector('.headline').textContent = headline;
  recordsEmpty.querySelector('.hint').textContent = hint;
  recordsEmpty.hidden = !headline;
  // The row is not a live region, and must not be: role="status" on the tr or
  // its cell would overwrite the table's row and cell semantics. So the two
  // states only this script can reach a reader through go out over the shell's
  // `announce` into the sr-only #announce region (this page has no #state).
  // NOT the query-error state — #query-error is role="status" and speaks the
  // parse error itself, so a second sentence here would double-speak — and not
  // the empty view, which is server-rendered and never changes under a reader.
  // '' when rows are showing again, so the region does not hold a stale "no
  // match" and a later identical state is a change the region announces.
  // A colleague's save redraws this list without anybody having touched the search,
  // and with a search that matches nothing every redraw would say "no match" again.
  // Typing is different: the same sentence after a new keystroke is news.
  if (!(redraw && spoken === recordsSpoken)) announce(spoken);
  recordsSpoken = spoken;
}
addEventListener('openproj:filter', () => recordsApply());
recordsApply();

// Sorting, and the table page's column heads to do it with — jcanton,
// 2026-10-13: these lists "same as the table in table/ style: with draggable
// column separators and the same bold for the sorted column and the little
// triangles for sorting". The button and its triangle are built here rather
// than rendered, because without this script there is nothing for them to do.
// By the text a reader can see, numbers as numbers, and "edited" by the stamp
// under its "3 days ago" — sorted as words, a week ago would come before
// yesterday.
const RECORD_TABLE = document.getElementById('records');
function recordsSort(th, descending) {
  const at = [...th.parentNode.cells].indexOf(th);
  const edited = th.dataset.col === 'edited' ? (RECORDS.edited || {}) : null;
  const said = tr => {
    if (edited) return String(edited[tr.dataset.id] || 0);
    const td = tr.cells[at];
    return td ? td.textContent.trim() : '';
  };
  const rows = [...RECORD_TABLE.tBodies[0].querySelectorAll('tr[data-id]')];
  rows.sort((a, b) => {
    const one = said(a), two = said(b);
    const x = parseFloat(one), y = parseFloat(two);
    const by = Number.isFinite(x) && Number.isFinite(y)
      ? x - y : one.localeCompare(two, undefined, {numeric: true});
    return descending ? -by : by;
  });
  // Before the empty row, which stays last: it is the table's own sentence.
  for (const tr of rows) RECORD_TABLE.tBodies[0].insertBefore(tr, recordsEmpty);
  sortHeads(RECORD_TABLE, th, descending);
}
for (const th of RECORD_TABLE && RECORD_TABLE.tHead ? RECORD_TABLE.tHead.rows[0].cells : []) {
  const label = th.textContent.trim();
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'sorter';
  button.append(...th.childNodes);
  const dir = document.createElement('span');
  dir.className = 'dir';
  dir.setAttribute('aria-hidden', 'true');
  button.append(dir);
  th.append(button);
  th.dataset.sort = th.dataset.col;
  th.setAttribute('aria-sort', 'none');
  button.onclick = () => {
    const descending = th.getAttribute('aria-sort') === 'ascending';
    recordsSort(th, descending);
    announce(`Sorted by ${label}, ${descending ? 'descending' : 'ascending'}`);
  };
}
// One remembered layout per list: /issues and /notes draw other columns.
gripColumns(RECORD_TABLE, 'openproj:shares' + location.pathname);

// Somebody else's save redraws the rows in place, and this list is the page where
// watching it arrive is the point — sorted by "edited", the record that just moved
// comes to the top — which is why it is not a banner. The reader's sort and search
// are what the redraw keeps; only the rows, the payload the search reads and the
// stamps the sort reads are the server's.
//
// And it never moves a row under the pointer or the caret: a click that lands on a
// link a redraw has just replaced goes to the wrong record. The hold is the whole
// table, not a row, because a row that arrives or goes shifts every row below it.
let recordsPointer = false;
let recordsFocus = false;
let recordsWaiting = false;
let recordsSwapping = false;
const recordsHeld = () => recordsPointer || recordsFocus;
RECORD_TABLE.addEventListener('pointerenter', () => { recordsPointer = true; });
RECORD_TABLE.addEventListener('pointerleave', () => { recordsPointer = false; recordsLeft(); });
// Focus counts only in the rows. A sort button keeps focus after it is clicked, and
// sorting by "edited" to watch saves arrive is the whole use of this list: counting
// the head would hold the redraw for as long as the button kept focus, with no banner.
const inRows = node => !!(node && node.closest && node.closest('tbody'));
RECORD_TABLE.addEventListener('focusin', event => { recordsFocus = inRows(event.target); });
RECORD_TABLE.addEventListener('focusout', event => {
  // Focus moving from one link to the next inside the rows is not leaving them.
  recordsFocus = inRows(event.relatedTarget);
  recordsLeft();
});

// The shell was told `true` when the news was kept, so a failure here has nobody
// left to ask and the page would stay stale in silence: it is the banner instead.
function recordsLeft() {
  if (!recordsWaiting || recordsHeld()) return;
  const late = () => showMoved({commit: heardHead || ''});
  recordsRefresh().then(ok => { if (!ok) late(); }, late);
}

// True when the rows were brought up to date or will be as soon as what is in the
// way is done, false when they could not be, which is the shell's banner.
async function recordsRefresh() {
  if (recordsHeld() || recordsSwapping) { recordsWaiting = true; return true; }
  recordsSwapping = true;
  recordsWaiting = false;
  try {
    const answer = await fetch(location.pathname + location.search,
                              {headers: {'accept': 'text/html'}});
    if (!answer.ok) return false;
    const fresh = new DOMParser().parseFromString(await answer.text(), 'text/html');
    const rows = fresh.querySelector('#records tbody');
    const landing = fresh.getElementById('landing');
    if (!rows || !landing) return false;
    const payload = JSON.parse(landing.textContent);
    // The pointer or the caret may have arrived while the page was in flight.
    if (recordsHeld()) { recordsWaiting = true; return true; }
    RECORDS = payload;
    RECORDS_LOADED = true;
    const body = RECORD_TABLE.tBodies[0];
    body.replaceChildren(...rows.children);
    recordItems = [...body.querySelectorAll('tr[data-id]')];
    recordsEmpty = body.querySelector('#records-empty');
    const sorted = RECORD_TABLE.querySelector(
      'th[aria-sort="ascending"], th[aria-sort="descending"]');
    if (sorted) recordsSort(sorted, sorted.getAttribute('aria-sort') === 'descending');
    recordsApply(true);
    return true;
  } catch {
    return false;
  } finally {
    recordsSwapping = false;
    if (recordsWaiting) recordsLeft();
  }
}

// Quiet for any news that names anything, not only for the ids on screen: a record
// that newly enters this list without being created or deleted — an issue rekinded
// to a note is in neither `came` nor `went` — would otherwise never reach it, and the
// list would stay stale in silence. The list is cheap to redraw. An avatar or a
// drawing is not about a row. News that says nothing is not asked about.
// The export has no `live`, and none of this is reachable in it.
if (typeof live === 'function') live({
  judge: news => {
    if (news.about) return 'none';
    if (news.unknown || !news.moved) return 'quiet';
    const named = Object.keys(news.moved).length || (news.changed || []).length
      || (news.came || []).length || (news.went || []).length;
    return named ? 'quiet' : 'none';
  },
  refresh: recordsRefresh,
});
</script>
"""

_RECORDS_STYLE = (
    _SCROLL_STYLE
    + _CARD_STYLE
    + """
/* One row per record: chip, title, who, tags, time. The chips come from the
   shell (`.chip.kind-…`), so a kind added to the ladder arrives here already
   drawn; the scroll box and the frozen header row are `_SCROLL_STYLE`, the
   same mechanism the plan's table stands on. Every rule below is resolved
   against that block by name: each is (1,1,1) against its bare (0,0,2)
   elements, wins exactly its own properties, and none of them positions a
   cell — the move that once stole `position: sticky` from the plan table's
   title column. */
/* Against the browser's own `[hidden]` at (0,1,0) — which already hides an
   unmatched row today, since no author rule gives these rows a display.
   Pinned anyway: a future `#records tr { display: … }` is (1,0,1), quietly
   beats the UA rule, and puts every filtered-out row back on screen — the
   `.commitbar[hidden]` failure, which this page shipped once already as
   `#records li { display: flex }` over the UA rule. */
#records tbody tr[hidden] { display: none; }
/* The column that is a sentence, and the row's link. The nothing row's cell
   has no data-col, so it needs no exception the way `:nth-child(2)` once did. */
#records td[data-col="title"] { font-weight: 600; }
/* A time and a login are tokens, not sentences: wrapped, "17 hours ago" reads
   as two facts and "msimberg" as two names (seen at 700px). `nowrap` makes
   the shared block's `overflow-wrap: anywhere` moot in these two columns,
   which is the point — when the window is too narrow the row scrolls
   sideways inside `.table-scroll`, the shared box's job. Titles and tags
   keep wrapping. */
#records td[data-col="who"] { white-space: nowrap; }
/* The header too: "Last modified" broke over two lines at 1200px while every
   cell under it held one — a two-line label over one-line values reads as a
   different column. Beats only the UA's `white-space: normal`; nothing else
   sets the property on a th. */
#records th[data-col="edited"] { white-space: nowrap; }
#records td[data-col="edited"] { color: var(--muted); font-size: 12px;
                                 white-space: nowrap;
                                 font-variant-numeric: tabular-nums; }
"""
    # The card under the title, jcanton's choice: what kind of thing it is, who is
    # behind it and how long ago it moved. Tags stay on the laptop's table — a
    # comma list is the one cell that would wrap a card onto a third line, and
    # the search box already finds a record by its tags. (1,1,3) beats the card
    # mechanism's (0,1,4) on the id, so these three come back and nothing else.
    + "@media "
    + PHONE
    + """ {
  #records > tbody > tr > td[data-col="kind"],
  #records > tbody > tr > td[data-col="who"],
  #records > tbody > tr > td[data-col="edited"] { display: block; }
  #records > tbody > tr > td[data-col="who"] { color: var(--muted); }
}
"""
)


def _record_row(index: Index, record_id: str) -> dict:
    """One landing row: what the page draws, and what the search box may ask.

    The queryable values mirror `query_fields` (`index.py`) — the same
    `unread_fields` gate, the same holder walk, and both resolved against the
    TOTAL map — because the box's `matches()` and the server's `apply_filters`
    must find the same records: the row used to carry only id, kind, title and
    tags, so `status:done` typed into the box, or an `/?owner=…` URL pasted
    from the table, resolved to `[]` and hid every row under "no match" while
    the server answered them all. `predicates` is real for the same reason.

    Values are RAW where the server lowers its own, because `matches()`'s
    dropdown loop compares a row against URL params without lowering and the
    params carry the table's raw facet values; the query language lowers both
    sides itself. Resolved against `index.records`, unlike the table's `_row`:
    this page lists records the plan does not hold, and `query_fields` — the
    contract this map is held to — walks the total map too.
    """
    record = index.records[record_id]
    unread = unread_fields(record.kind)

    def read(name):
        return None if name in unread else getattr(record, name)

    return {
        "id": record.id,
        "kind": record.kind,
        "title": record.title,
        "tags": record.tags,
        "status": read("status"),
        "owner": read("owner"),
        "developers": read("developers"),
        "reviewers": read("reviewers"),
        "priority": read("priority"),
        "cycle": read("cycle"),
        "prs": read("prs"),
        # See `_row` in `rows.py`: the three ancestors the bar filters by, and
        # what each is called, so that `project:warm_bubble` means the same
        # thing here as it does there.
        **holder_fields(record, index.records),
        "predicates": predicates_of(index, record_id),
        # The open review threads, as a count for the badge and as `has` for
        # the box, which reads it the way `query_fields` does.
        **review_fields(index, record_id),
        "search": index.search_blob[record_id],
        # See `_row` in `rows.py`: the narrow haystack `bare` reads for a
        # subsequence, which is the id and the title and nothing else.
        "name": index.name_blob[record_id],
    }


# What each optional kind is, in the landing's empty-plan invitation — the clause
# a plan without that kind leaves out. Held to `OPTIONAL_KINDS`, so a third inbox
# rung cannot arrive switchable with nothing to say here.
_STARTS_AS = {
    "issue": "an issue somebody noticed",
    "note": "half a thought in a note",
}
assert tuple(_STARTS_AS) == OPTIONAL_KINDS, "every optional kind has its clause, in ladder order"


def render_records(
    index: Index,
    links: Links = STATIC,
    base_commit: str | None = None,
    edited: dict[str, int] | None = None,
    now: int = 0,
    only: str | None = None,
    may_write: bool = False,
) -> str:
    """The landing list — and, held to one kind each, the two inbox views.

    One renderer because they are one page: `/` is every record, `/issues` and
    `/notes` are the same rows with `kind` decided by the route — quick access
    to what would otherwise be a click on a filter. What varies is the
    population and the words; the columns, the search box and the scroll
    mechanism do not. There is deliberately no state dropdown, which the old
    inbox pages carried: the query box already says `status:shelved`, and a
    second control saying the same thing in different vocabulary is the drift
    the shared bar exists to end.

    One row is a kind chip, a title linking to the record's page, who is
    behind it (`Rung.who` — the holder for plan kinds, the reporter or writer
    for the inbox ones), its tags, and one relative time. Sorted last-edited
    descending.

    `edited` is record id -> epoch seconds (`Store.last_edited` joined through
    `edited_by_id`), or None where there is no history to ask — `openproj
    render` over a plain directory. None OMITS the time column rather than
    leaving it blank, because blank looks broken; the list then sorts by id,
    the one order that exists without a clock. File mtimes are never consulted:
    they lie after a fresh clone.

    `base_commit` is what says a server is behind the page: with it the create
    button is drawn, kind pre-filled per view. Without it — the static
    export — there is nowhere to post and no button.
    """
    timed = edited is not None
    editable = base_commit is not None
    # `editable` is "there is a server behind this page"; `creatable` is "this
    # person may write". They were the same question until somebody opened the
    # tool signed out: every control on the create form is behind `may_write`,
    # so the button led to a heading, a kind picker and nothing to type into.
    # jcanton, 2026-08-24: "this opens a crippled editor page".
    #
    # A door that opens onto a refusal is worse than no door, and the static
    # export needs neither — it has no server to post to, which is why
    # `editable` exists at all and why the two names both stay.
    #
    # And a kind the plan has, for the same reason: the button opens
    # `/new?kind=…`, which answers the switched-off page for a kind that is off.
    # `/issues` cannot be on without issues (`VIEW_NEEDS`), so this is the
    # button standing on its own feet rather than on the router's.
    creatable = editable and may_write and (only is None or only in index.kinds)
    # The Links field, the nav slot and the export filename in one word,
    # off the ladder rather than a second map: `RUNG["issue"].directory`
    # is "issues".
    key = RUNG[only].directory if only else "records"
    word = only or "record"
    asks: dict[str, dict] = {}
    rows = []
    for record_id, record in index.records.items():
        if only and record.kind != only:
            continue
        asks[record_id] = _record_row(index, record_id)
        epoch = (edited or {}).get(record_id, 0)
        rung = RUNG[record.kind]
        rows.append(
            asks[record_id]
            | {
                "epoch": epoch,
                # Empty when the id has no stamp (a path collision the pages
                # already report as a blocker): nothing, not 1970.
                "ago": _ago(epoch, now) if timed and epoch else "",
                # Through the same gate `_record_row` reads by, so a product —
                # whose `owner` is a field it does not read — answers Who with
                # nothing rather than with a stray value from its file.
                "who": None
                if rung.who in unread_fields(record.kind)
                else getattr(record, rung.who),
            }
        )
    if timed:
        rows.sort(key=lambda row: (-row["epoch"], row["id"]))
    else:
        rows.sort(key=lambda row: row["id"])
    create = {
        "label": f"Create {word}",
        # On `/` the kind picker opens on its default; the inbox views
        # pre-fill theirs.
        "href": links.new if only is None else f"{links.new}?kind={only}",
    }
    # The landing's invitation names the kinds a first record can be, and only
    # the ones this plan has: "an issue somebody noticed" on a plan without
    # issues is a promise the create form's picker then breaks.
    starts_as = ", ".join(
        ("work to plan", *(said for kind, said in _STARTS_AS.items() if kind in index.kinds))
    )
    empty_headline, empty_hint = {
        "records": (
            "This plan has no records yet.",
            f"Everything here starts as a record: {starts_as}.",
        ),
        "issues": (
            "No issues are open.",
            "An issue is something somebody noticed and nobody has fixed. "
            "There is nothing here, which is good news.",
        ),
        "notes": (
            "Nothing has been written down yet.",
            "A note is where an idea goes before anybody knows what it is — "
            "no owner, no size, no cycle.",
        ),
    }[key]
    # What the address can filter this page by, in the words the table's menus
    # would use. This page draws no menu for any of them (`fields=()` below) and
    # `matches` reads them all, so `/?owner=ann` — where People sends a name in a
    # plan with no Table, and where a switched-off `/table?owner=ann` sends its
    # reader — narrowed the rows with nothing saying by what, and a filter that
    # matched nothing said the rows were hidden "by what is in the box" over an
    # empty box. Only the values whose word is not themselves: a login is its
    # own word, a project's id is not.
    titles = _titles(index)
    spelled = {
        value: titles.get(value) or _human(value)
        for field in _PLAN_FACETS
        for value in index.facets.get(field, [])
    }
    words = {value: spelling for value, spelling in spelled.items() if spelling != value}
    said = {
        "empty_headline": empty_headline,
        "empty_hint": empty_hint,
        "none_headline": f"No {word} matches this search.",
        "none_hint": f"Every {word} is hidden by what is in the box.",
        "none_filtered_headline": f"No {word} matches these filters.",
        "none_filtered_hint": (
            f"Every {word} is hidden by the filters named above. Clear filters shows them all."
        ),
        "none_both_hint": (
            f"Every {word} is hidden by what is in the box and the filters named above."
        ),
        "fields": {field: LABELS.get(field, field) for field in _PLAN_FACETS},
        "words": words,
    }
    # Shortened on 2026-09-16, jcanton's own wording. They sit on the search
    # box's line now rather than on a row of their own, and a line shared with a
    # control is a line that has to be read at a glance.
    describe = {
        "records": "Everything written down in this plan.",
        "issues": "Something somebody noticed. At the betting table write a "
        "pitch for issues that matter.",
        "notes": "Something somebody is thinking about, before anybody knows "
        "what it is. When it becomes concrete, promote it to a project, "
        "a pitch or a task.",
    }[key]
    body = _compiled(_RECORDS).render(
        rows=rows,
        timed=timed,
        editable=editable,
        creatable=creatable,
        links=links,
        heading=dict(_NAV)[key],
        create=create,
        said=said,
        columns=("kind", "title", "who", "tags") + (("edited",) if timed else ()),
        # `edited` beside the rows the box asks, for the sort: "3 days ago" sorted
        # as words puts a week ago before yesterday. In the payload and not on
        # the cell, whose markup the export tests read as written.
        payload={"rows": asks, "edited": {row["id"]: row["epoch"] for row in rows}},
        # No dropdowns: facets are plan vocabulary and this page is the whole
        # record population. The bar still renders #q, #query-error and
        # #unfilter, which is all `_FILTER_JS`'s unguarded listeners need.
        facets=_facets_html(
            index.facets,
            fields=(),
            aside=Markup('<p class="hint" id="records-about">{}</p>').format(describe),
        ),
        filters=_FILTER_JS,
    )
    return _page(
        key.capitalize(), body, _RECORDS_STYLE, links, key,
        index.unreadable, index.unusable,
        face=index.face,
    )
