"""The filter bar, the combobox and the field controls every editable page draws."""

from __future__ import annotations

import json
from datetime import date

from markupsafe import Markup

from ..index import Index
from ..model import MAX_BODY_BYTES, Record, repository_name
from .env import PHONE, _fragment
from .hill import _hill_html
from .tokens import (
    DRAWING_ART,
    DRAWING_SIZE_MARKS,
    HISTORY_MARKS,
    KINDS,
    PEOPLE_FIELDS,
    TEMPLATE_ART,
    TEMPLATES,
    _human,
    _read_date,
)

# The control bar, for every view that filters something. The field list is a
# parameter because the people page filters by role, kind and status while the
# plan's three views filter by nine fields and a flag — and that page used to
# draw the whole bar again by hand, which is how a search box comes to be labelled
# on one page and not on the next.
_FACETS = """
<div id="controls">
  <div class="searching">
  {#- A placeholder is not a name: it is gone the moment anything is typed, and
      it never reaches the accessibility tree as one. Every dropdown beside this
      box is wrapped in its `<label>`; the search box was the one control in the
      bar that had nothing to say what it searches. -#}
  <input id="q" type="search" aria-label="{{ search }}" placeholder="{{ search }}"
    data-keys="search" autocomplete="off">
  {#- What is wrong with what is in the box. Here rather than in each view,
      because the box is in the bar and the bar is shared: the table can say it
      again over its own empty rows, and does, but the graph and the timeline
      draw pictures and have nowhere to put a sentence at all.
      `role="status"` and polite: a query is typed a character at a time, and a
      reader who is told about every half-finished bracket as an alert is a
      reader who turns the page off. -#}
  <span id="query-error" role="status" aria-live="polite" hidden></span>
  {#- The way out, beside the box that gets you in. Drawn only when something is
      actually set: a Clear that is always there is a control that does nothing
      most of the time, and the reader has to read it to find that out. It is not
      `#clear-filters` — the table draws one of those inside its own empty state,
      where a reader who has filtered everything away is looking, and two elements
      cannot share an id. -#}
  <button type="button" id="unfilter" hidden>Clear filters</button>
  {#- The far end of the search box's line, for what a page has to say about the
      view it draws. A slot rather than a sentence, because the three views say
      different things there — how to pan the graph, which window the timeline is
      showing — and not one of them is worth a row of its own on a page whose
      whole point is the drawing underneath. -#}
  {% if aside %}<div class="aside">{{ aside }}</div>{% endif %}
  {#- And the far end of it, which is the same three facts on all three plan
      views — jcanton, 2026-08-25: "these three should actually share the
      nav+login+theme, search box+description (to each its own)+problems+N/M
      shown, and filter rows". It rode a row of its own on the table, a corner of
      the drawing on the graph and the key's row on the timeline, which is three
      answers to one question and three places to look for it. See
      `_summary_html`. -#}
  {{ summary }}
  </div>
  {#- **The bar folds on a phone, and it is a `<details>` so that the browser
      does the folding.** Eleven fields wrap to six rows at a 390px viewport: 188
      pixels, on all three plan views, above a box that had 371, 314 and 150 left
      respectively. The filters are the second thing a reader wants and the plan
      is the first, and on a laptop that ordering costs nothing because both fit.

      `open` in the markup and closed by the script, rather than the other way
      round. A reader with no JavaScript gets the bar it has always had — the
      facets are JS-driven controls, so a page that could not run the script has
      nothing to fold anyway, and a `<details>` that ships closed would hide them
      from the one reader who cannot open it back up.

      The summary carries the COUNT, because a fold that hides a filter somebody
      set is worse than the six rows: `Filters` closed over a filtered table is a
      page lying about what it shows. `syncFilters` writes it from the query
      string, beside the Clear button it already decides, so the two cannot
      disagree. -#}
  {% if fields %}
  <details class="facetbox" open>
    <summary><span class="facetboxname">Filters</span><span class="facetboxsaid"></span></summary>
  {% endif %}
  <div class="facets">
  {#- A field is a button and a list of checkboxes, and not a `<select>`, because
      the filter underneath has always been able to answer more than a select can
      ask: `apply_filters` ORs within a field and ANDs across them, and the URL
      has always carried a field twice. The menu was the only thing insisting on
      one value, and a control that can express less than the thing it controls
      is a control that hides half the tool.

      Checkboxes and not a `<select multiple>`: the native one costs four rows of
      height per field on a bar of ten of them, and de-selecting is ctrl-click,
      which is folklore. Real `<input type="checkbox">` inside real `<label>`s
      rather than a listbox with `aria-selected`, because a checkbox already
      means "several of these, independently" to every reader and every screen
      reader, and the roles this would otherwise need are the part people get
      wrong. -#}
  {% for field in fields %}
  <div class="facet" data-field="{{ field }}">
    <button type="button" class="facetopen" id="facet-{{ field }}" aria-expanded="false">
      <span class="facetname">{{ label(field) }}</span>
      {#- What is chosen, in the control rather than only in the popup: a filter
          you cannot see is a filter you forget you set, and this bar spends most
          of its life closed. -#}
      <span class="facetsaid">all</span>
    </button>
    <div class="facetmenu" role="group" aria-labelledby="facet-{{ field }}" hidden>
      {% for value in facets.get(field, []) %}
      {#- The value is what the filter matches and what the URL carries; the word
          beside it is what a person reads. They are the same string for a status
          and a login and are not for a project, whose values are ids — `Project:
          proj-370001` is a menu that asks you to know the plan by heart. -#}
      {#- A priority wears its meter here too, so a filter reads as the column it
          narrows: jcanton, 2026-11-24, "same meter everywhere". `pri` draws
          nothing for a word that is not a rung. -#}
      <label><input type="checkbox" value="{{ value }}" autocomplete="off">{{
        pri(value) if field == "priority" else "" }}{{
        titles.get(value) or value|human }}</label>{% endfor %}
    </div>
  </div>
  {% endfor %}
  </div>
  {% if fields %}</details>{% endif %}
</div>
"""

# The plan's own filters, in the order the bar draws them. `predicate` is last and
# is a field like any other here: its values are `index.facets["predicate"]`, so
# the select it needs is the select every other field gets.
_PLAN_FACETS = (
    "kind",
    "priority",
    "status",
    "owner",
    "developers",
    "reviewers",
    "cycle",
    "product",
    "project",
    "tags",
    "predicate",
)

# The query language, in the browser: the parser and `answers`, and nothing that
# reads a page. Its own block because the cycle page's betting-table box speaks the
# language without having the control bar the rest of `_FILTER_JS` drives —
# jcanton, 2026-10-13: "the search box doesn't know the query language (e.g.
# `cycle:39` doesn't work) while all other ones do". A second copy for that box
# would be a third parser, and two is already one more than anybody wants.
_QUERY_JS = r"""
// The menu option that means "this field is empty". Spelled here as a literal
// and in `index.NO_VALUE` in Python, because this block is a constant rather
// than a template — `test_empty_is_spelled_the_same_on_both_sides_of_the_wire`
// is what stops the two drifting, and a drift would filter differently in the
// browser than on the server with neither one erroring.
const NO_VALUE = '(none)';

// --- the query language ----------------------------------------------------
//
// The second implementation of `query.py`, and it has to be a second one: the
// static export has no server to ask and this table filters without one. The
// two are pinned together by results rather than by source — a corpus of
// queries run through both in `tests/test_search.py` — because that is the only
// claim worth making about two parsers.
//
// Every rule here is argued in `query.py`. The short version: adjacency is AND,
// `not` binds tightest then `and` then `or`, an unknown field matches nothing
// rather than everything, and a query that cannot be read matches nothing and
// says why.

// The fields a query may name, and the alias each is asked by. Written out
// rather than derived from the row, because a row also carries `progress`,
// `derived` and eleven other things nobody would type — and because the same
// list exists in `index.py`, where `test_the_two_field_lists_are_the_same` holds
// the two together.
const QUERY_FIELDS = ['kind','status','owner','priority','cycle','developers',
                      'reviewers','tags','product','project','pitch','id','title','prs',
                      'predicate','has'];
// The fields whose value is a record id rather than a word: an ancestor, found
// by the walk `_holder_of` does in `index.py`. Each answers to that record's
// title as well, which rides on the row in its own key. `_HOLDER_FACETS` is the
// other copy of this list and `test_the_holder_fields_are_the_same` pins them.
const HOLDER_FIELDS = ['product','project','pitch'];
const ALIASES = {tag: 'tags', developer: 'developers', reviewer: 'reviewers',
                 pr: 'prs', person: 'owner',
                 assignee: 'developers', assignees: 'developers'};
// Free text, matched by substring; everything else is a vocabulary and is
// matched whole, so `cycle:3` does not answer for cycle 30. The holder fields
// are free text because a pitch is titled with a sentence and nobody types a
// whole one — see `FREE_TEXT` in `query.py`, which carries the argument.
const FREE_TEXT = ['title', 'prs', 'product', 'project', 'pitch'];

// One record's values per field, lowered — the same map `query_fields` builds in
// `index.py`, so both parsers are asked about identical data and a disagreement
// between them is the language rather than the plan.
function queryFields(row) {
  const fields = {};
  for (const name of QUERY_FIELDS) {
    // `predicates` on the row, `predicate` in the language: the menu is named
    // for the question and the row for its answers.
    const held = name === 'predicate' ? row.predicates : row[name];
    // A holder answers to its title as well as to its id, and the title rides in
    // a key of its own rather than inside `row[name]`: the facet branch of
    // `matches` below reads `row[field]` straight against what a menu submitted,
    // and a title in there would be a value the box accepts and the server does
    // not. `query_fields` in `index.py` joins the same two on the same field.
    const called = HOLDER_FIELDS.includes(name) ? row[name + '_title'] : null;
    fields[name] = [].concat(held ?? [], called ?? []).map(String).map(v => v.toLowerCase())
      .filter(v => v !== '');
  }
  return fields;
}

// Every character that separates one term from the next, written out rather than
// left to `/\s/` here and `str.isspace()` in `_terms` (`query.py`). Those two
// disagree in BOTH directions and always have: `/\s/` matches U+FEFF and not
// U+0085 or U+001C-U+001F, and `str.isspace()` is the exact reverse on all four.
// It was harmless while a bare word was a substring — nobody found `\ufeffsmcl`
// on either side — and stopped being harmless when `found` started matching
// where `includes` did not: paste a query out of a spreadsheet cell carrying a
// byte-order mark and `\ufefftitle:smcl` is a field query here and a bare word
// there, so the link and the box answer differently for a character nobody can
// see. The union of the two, so nothing that used to split stops splitting;
// splitting more can only narrow, because adjacency is AND.
//
// Spelled in escapes and never as the characters themselves: most of these are
// invisible, so written out they are a line no reviewer can check and no editor
// can be trusted not to trim. `query.py`'s `_SPACE` is the same list.
const SPACE = '\t\n\v\f\r \u001c\u001d\u001e\u001f\u0085\u00a0\u1680' +
  '\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a' +
  '\u2028\u2029\u202f\u205f\u3000\ufeff';

// `[text, wasQuoted]` per token, with the brackets as their own. Quoting is
// tracked and not forgotten: `"and"` is a word rather than the operator, and the
// colon inside `title:"a: b"` belongs to the value. The NUL marks the one colon
// that splits the term, found here rather than searched for again later.
function queryTerms(text) {
  const tokens = [];
  let i = 0;
  while (i < text.length) {
    if (SPACE.includes(text[i])) { i++; continue; }
    if (text[i] === '(' || text[i] === ')') { tokens.push([text[i], false]); i++; continue; }
    let buffer = '', quoted = false, colon = -1;
    while (i < text.length && !SPACE.includes(text[i])
        && text[i] !== '(' && text[i] !== ')') {
      if (text[i] === '"') {
        const closes = text.indexOf('"', i + 1);
        if (closes < 0) throw new QueryError('a quote is opened and never closed');
        buffer += text.slice(i + 1, closes);
        quoted = true;
        i = closes + 1;
        continue;
      }
      if (text[i] === ':' && colon < 0) colon = buffer.length;
      buffer += text[i];
      i++;
    }
    tokens.push([colon < 0 ? buffer
      : buffer.slice(0, colon) + '\u0000' + buffer.slice(colon + 1), quoted]);
  }
  return tokens;
}

class QueryError extends Error {}

function queryTerm(raw, quoted) {
  const colon = raw.indexOf('\u0000');
  if (colon >= 0) {
    const name = raw.slice(0, colon).toLowerCase(), value = raw.slice(colon + 1);
    if (!name || !value)
      throw new QueryError('a field and a value both have to be there, as `field:value`');
    // Lowered and never `plain`ed. `plain('(none)')` is `'none'` — a status
    // somebody could have typed — so plaining here would hand `answers` a value
    // that no longer equals NO_VALUE, and `cycle:"(none)"` would quietly become a
    // search for cycles containing "none". Only FREE_TEXT values are plained, and
    // there, below the sentinel test.
    return {field: ALIASES[name] || name, value: value.toLowerCase()};
  }
  if (!raw) throw new QueryError('there is nothing between the quotes');
  // Normalised once per term, here, and not once per row: `ASKED` below memoises
  // the whole parse per query string, so a keystroke that does not change the
  // text normalises nothing.
  //
  // `sought` and not `plain`, because stripping the separators out of a needle
  // can TRUNCATE it as well as empty it: `plain('C++')` is `'c'`, a legal needle
  // that answered 27 of the demo plan's 28 rows. A word left with nothing, or
  // with a stub, becomes the empty word, which `bare` answers nothing for — not
  // a parse error, because somebody typing punctuation is mid-sentence rather
  // than asking something unreadable.
  return {word: sought(raw)};
}

function queryTree(text) {
  const tokens = queryTerms(text);
  let at = 0;
  const peek = () => at < tokens.length ? tokens[at] : null;
  const keyword = word => {
    const token = peek();
    return !!token && !token[1] && token[0].toLowerCase() === word;
  };
  const done = () => { const token = peek(); return !token || (token[0] === ')' && !token[1]); };

  function either() {
    let node = both();
    while (keyword('or')) {
      at++;
      if (done()) throw new QueryError('`or` needs something on both sides of it');
      node = {either: [node, both()]};
    }
    return node;
  }
  function both() {
    let node = unary();
    for (;;) {
      if (keyword('and')) {
        at++;
        if (done()) throw new QueryError('`and` needs something on both sides of it');
      } else if (done() || keyword('or')) {
        return node;
      }
      node = {both: [node, unary()]};
    }
  }
  function unary() {
    if (keyword('not')) {
      at++;
      if (done()) throw new QueryError('`not` needs something to take away');
      return {not: unary()};
    }
    const token = peek();
    if (!token) throw new QueryError('the query stops in the middle');
    if (token[0] === '(' && !token[1]) {
      at++;
      // Asked here and not left to the parse inside: `kind:task and (` is a
      // bracket somebody just opened, and being told the query stops in the
      // middle is true and useless.
      if (!peek()) throw new QueryError('a bracket is opened and never closed');
      if (peek()[0] === ')') throw new QueryError('there is nothing inside the brackets');
      const node = either();
      const closing = peek();
      if (!closing || closing[0] !== ')')
        throw new QueryError('a bracket is opened and never closed');
      at++;
      return node;
    }
    if (token[0] === ')' && !token[1])
      throw new QueryError('a bracket is closed that was never opened');
    const word = token[1] ? '' : token[0].toLowerCase();
    if (word === 'and' || word === 'or')
      throw new QueryError('`' + word + '` needs something on both sides of it');
    at++;
    return queryTerm(token[0], token[1]);
  }

  if (!tokens.length) return null;
  const node = either();
  if (peek() !== null) throw new QueryError('a bracket is closed that was never opened');
  return node;
}

// `text` is the whole blob a record is known by and `names` is its id and title
// alone — two haystacks, because only the substring tier may read the first.
// `bare` in the shell's script carries the argument.
function answers(node, fields, text, names) {
  if (node === null) return true;
  if ('word' in node) return !!bare(node.word, text, names);
  if ('not' in node) return !answers(node.not, fields, text, names);
  if ('both' in node)
    return answers(node.both[0], fields, text, names)
      && answers(node.both[1], fields, text, names);
  if ('either' in node)
    return answers(node.either[0], fields, text, names)
      || answers(node.either[1], fields, text, names);
  // A field this plan has not got: nothing, and not everything. Filter state is
  // hand-editable, and a typo that widens a result set is worse than one that
  // visibly empties it.
  if (!(node.field in fields)) return false;
  const held = fields[node.field];
  if (node.value === NO_VALUE) return !held.length;
  // Normalised here, below the sentinel test rather than at parse time, for the
  // reason written over `queryTerm`'s field branch — and hoisted out of the
  // loop, because it is one answer for the whole query while `held` is walked
  // once per row per keystroke. `text` is not consulted: a `title:` or `pr:`
  // term has already said which field it means, so nothing can wander.
  if (FREE_TEXT.includes(node.field)) {
    const needle = sought(node.value);
    return held.some(value => found(needle, plain(value)));
  }
  // A vocabulary, matched WHOLE — but plained on both sides first, because the
  // separators stopped counting for a bare word and half a language cannot be
  // separator-blind. Equality, so it stays whole: `plain('3')` and `plain('30')`
  // are still two strings, and `cycle:3` still never answers cycle 30. `plain`
  // and not `sought`, because `sought`'s floor exists to stop a stub WIDENING a
  // loose search and equality never widens; the guard equality does need is the
  // empty one, so `tag:#` cannot ask for a tag that plains to nothing.
  const want = plain(node.value);
  return !!want && held.some(value => plain(value) === want);
}

"""

# The filter model itself, shared by every view that offers the bar above. The
# README has always said three views filter the same plan the same way; while
# `matches` lived inside the table's script, that was true of one of them, and a
# second copy of it is how a facet comes to mean something different per page.
_FILTER_JS = Markup(
    r"""
<script>
const params = new URLSearchParams(location.search);

// Every field the control bar offers. A field in one list and not the other is a
// dropdown that changes the URL and filters nothing.
const FILTERS = ['kind','status','owner','developers','reviewers','priority',
                 'cycle','product','project','tags'];

function wanted(field) { return params.getAll(field).filter(Boolean); }

"""
    + _QUERY_JS
    + r"""
// Parsed once per query and not once per row: the table redraws on every
// keystroke over as many rows as the plan has, and parsing `kind:task` two
// hundred times to answer one question is two hundred parses.
let ASKED = {text: null, tree: null, error: ''};
function asked() {
  const text = params.get('q') || '';
  if (text === ASKED.text) return ASKED;
  try {
    ASKED = {text, tree: queryTree(text), error: ''};
  } catch (error) {
    if (!(error instanceof QueryError)) throw error;
    ASKED = {text, tree: null, error: error.message};
  }
  return ASKED;
}

// What is wrong with what is in the box, or '' if nothing is. The views draw
// this beside the rows: a query somebody is halfway through typing must not look
// like a plan with nothing in it.
function queryError() { return asked().error; }

// AND between fields, OR inside one: two owners means either of them, an owner
// and a status means both. Anything shaped like a table row can be asked — the
// graph hands it a node's data, which is that same row.
function matches(row) {
  // The query language, over `row.search` for a bare word — what is searchable is
  // decided once, by `SEARCH_FIELDS` in `index.py`, and shipped on the row. This
  // line used to read `row.title + ' ' + row.tags`, which is neither what
  // `apply_filters` searched nor what the placeholder promised: a table that
  // quietly searches less than the link you were sent is a table that lies twice.
  //
  // `row.search` arrives `plain`ed as well as lowered — separators already gone,
  // one space-delimited chunk per field value — and `row.name` beside it is the
  // same for the id and title alone, which is all the subsequence tier reads.
  // Both are built once on the server, so a BARE word costs a keystroke nothing
  // but the two walks. Every `field:value` term is the other case: its haystack
  // is `held`, the row's own unnormalised values, which `answers` plains per row
  // — see `searchable`'s docstring in `index.py` for why there is no blob to
  // carry those in.
  const query = asked();
  if (query.error) return false;
  if (!answers(query.tree, queryFields(row), row.search || '', row.name || '')) return false;
  for (const field of FILTERS) {
    const values = wanted(field);
    if (!values.length) continue;
    // `held` is empty for a field nobody has filled in, which no value in the
    // menu can ever match — so emptiness gets its own option, and it asks about
    // the list rather than looking inside it. Server-side `apply_filters` in
    // index.py answers the same question the same way; the sentinel is spelled
    // once, in `NO_VALUE` there, and reaches here through the template.
    const held = [].concat(row[field] ?? []).map(String).filter(v => v !== '');
    const empty = values.includes(NO_VALUE) && !held.length;
    if (!empty && !values.some(v => held.includes(v))) return false;
  }
  const preds = wanted('predicate');
  if (preds.length && !preds.some(p => row.predicates.includes(p))) return false;
  return true;
}

// The controls take their state from the query string rather than from
// themselves, so a filtered view somebody pasted to you opens with its dropdowns
// already set.
function syncFilters() {
  // Every control takes its state from the query string rather than from itself,
  // so a filtered view somebody pasted to you opens with its boxes already
  // ticked — and so a Clear is one `params.delete` rather than a sweep of the
  // DOM that has to find every control it drew.
  for (const facet of document.querySelectorAll('.facet[data-field]')) {
    const chosen = params.getAll(facet.dataset.field).filter(Boolean);
    for (const box of facet.querySelectorAll('input[type=checkbox]'))
      box.checked = chosen.includes(box.value);
    facet.querySelector('.facetsaid').textContent = facetSummary(facet, chosen);
    // The class the accent hangs off. On the wrapper and not the button, so a
    // field that is set reads as set whether its menu is open or closed.
    facet.classList.toggle('chosen', chosen.length > 0);
    // The button says what is set, and the button is also what a reader who
    // cannot see it hears — so the count goes in the accessible name too, and
    // not only in the ink.
    facet.querySelector('.facetopen').setAttribute(
      'aria-label', `${facetLabel(facet)}: ${facetSummary(facet, chosen)}`);
  }
  document.getElementById('q').value = params.get('q') || '';
  sayQueryError();
  showTheWayOut();
}

// Whether anything is set at all, asked of the query string rather than of the
// controls: the query string is the state, and the people page's `role` is a
// field the record list below has never heard of.
//
// Every field `matches` reads, as well as every menu drawn. Records draws no
// menus and filters by all of `FILTERS`, so `/?owner=ann` — where People sends a
// name in a plan without a Table, and where a switched-off `/table?owner=ann`
// sends its reader — narrowed the rows with this button hidden and the fold
// saying nothing. The table, the graph and the timeline draw a menu for every
// field in `FILTERS` already, so on those the set is what it was. A Set, so a
// field that is both counts once in "3 set".
function showTheWayOut() {
  const out = document.getElementById('unfilter');
  const fields = [...document.querySelectorAll('.facet[data-field]')]
    .map(facet => facet.dataset.field);
  const chosen = [...new Set([...fields, ...FILTERS, 'q', 'predicate'])]
    .filter(field => params.getAll(field).filter(Boolean).length);
  if (out) out.hidden = !chosen.length;
  sayWhatIsFolded(chosen.length);
}

// How many fields are set, on the handle of the filter fold — see `_FACETS`. The
// fold is only ever closed on a phone, and a closed bar that does not say a
// filter is on is a page quietly showing a third of the plan.
//
// The FIELD count and not the value count: "3 set" means three questions have an
// answer, which is what you have to open the box to see. Counting ticked boxes
// would say "7 set" for one field with seven statuses chosen, and the reader
// would open it looking for seven things.
function sayWhatIsFolded(howMany) {
  const said = document.querySelector('.facetbox > summary .facetboxsaid');
  if (said) said.textContent = howMany ? `· ${howMany} set` : '';
}

// The boxes a phone folds away: the filter bar on every view that has one, and
// the timeline's window controls and its key. All of them ship `open` and are
// closed from here — see `_FACETS` for why that direction and not the other.
//
// One list and one script, because they are one behaviour. The alternative was a
// fold each page switched on for itself, which is three copies of a media query,
// three `toggle` listeners and three chances for the next one to forget the
// re-fit below.
const FOLDS = '.facetbox, .windowfold, .keyfold';

// Folded on a phone and never on anything wider.
//
// **The listener is not a nicety.** Closed at 390 and then turned to landscape,
// or opened on a desktop window that was narrow, the summary goes — the
// stylesheet only draws it on a phone — while the box is still closed. That is
// eleven filters with nothing on the page that can reach them. So the same query
// that draws the handle decides the state, both ways, whenever it changes.
//
// It does not fight the reader: `change` fires when the window crosses the
// query, not when a summary is clicked, so a fold opened by hand on a phone stays
// open. The query is `env.PHONE`, joined in rather than written out, so the
// stylesheet's handle and this state cannot disagree about what a phone is.
const PHONE = matchMedia(""" + json.dumps(PHONE) + r""");
function foldOnAPhone(narrow) {
  for (const box of document.querySelectorAll(FOLDS)) box.open = !narrow;
  refitAroundTheFold();
}
foldOnAPhone(PHONE.matches);
PHONE.addEventListener('change', event => foldOnAPhone(event.matches));
// Opening or closing either box changes how much page is above the view's box,
// and `--room` is that arithmetic. The shell measures on load, on resize and
// when the typeface lands, and none of those is a reader pressing Key.
for (const box of document.querySelectorAll(FOLDS))
  box.addEventListener('toggle', refitAroundTheFold);

// `fitRoom` is the shell's and is global, like everything else these blocks
// share. Guarded because the pages that fold a filter bar are not only the three
// that size a box to the window: the records list and the people page have no
// `[data-fills]` at all, and on those there is nothing to re-fit.
function refitAroundTheFold() {
  if (typeof fitRoom === 'function') fitRoom();
}

function facetLabel(facet) {
  return facet.querySelector('.facetname').textContent.trim();
}

// `all`, the value itself, or how many.
//
// `facetSummary` and not `summarise`: the table already has a `summarise` that
// writes "17 of 17 shown", and these two scripts are two `<script>` blocks in one
// global scope. The first version of this function was named that, and the table's
// won — so every field's button said `undefined` while nothing threw. Everything
// this block declares is named for the bar for that reason; see
// `test_no_two_scripts_on_a_page_declare_the_same_name`. One value is named because naming it is
// the whole point of a closed control saying anything; three are counted because
// three tag names do not fit in a button on a bar of ten of them.
//
// The word comes off the checkbox the server drew rather than from a map: this
// script is shared by every page with a filter bar — records, the table, the
// graph, the timeline, the people page — and `HUMAN` is the table's payload, so a `human`
// of its own here would be the same vocabulary written twice — and `in_progress`
// would read as itself on the one page that had not been given the map.
function facetSummary(facet, chosen) {
  if (!chosen.length) return 'all';
  if (chosen.length > 1) return `${chosen.length} chosen`;
  const box = facet.querySelector(`input[type=checkbox][value="${CSS.escape(chosen[0])}"]`);
  return box ? box.parentNode.textContent.trim() : chosen[0];
}

// The half of "a malformed query says so and matches nothing" that says so. The
// other half is `matches`, which keeps every row out — and on its own that is a
// plan that looks empty, which is the failure this repository keeps finding in
// new places.
function sayQueryError() {
  const where = document.getElementById('query-error');
  if (!where) return;
  const said = queryError();
  where.textContent = said;
  where.hidden = !said;
}

// replaceState rather than pushState: a filter is not a page you want to walk
// back out of one dropdown at a time. The view redraws on the event instead of
// being called from here, because each one draws something different out of the
// same answer.
function settled() {
  history.replaceState(null, '', '?' + params.toString());
  stampOrigin();
  syncFilters();
  dispatchEvent(new Event('openproj:filter'));
}

function update(field, value) {
  if (value) params.set(field, value); else params.delete(field);
  settled();
}

// One value of one field, on or off, leaving the field's other values alone.
// `delete` then `append` per value rather than a `set`, because `set` is the one
// value a select could hold and this control's whole point is that a field can
// be asked about twice.
function chooseValue(field, value, wanted) {
  const chosen = params.getAll(field).filter(Boolean).filter(v => v !== value);
  if (wanted) chosen.push(value);
  params.delete(field);
  for (const one of chosen) params.append(field, one);
  settled();
}

function clearFilters() {
  // Every control the page actually draws, and not only the record fields above:
  // the people page filters by role, which is not a field of a record, and a
  // Clear that left it set is a Clear that did not clear.
  const onPage = [...document.querySelectorAll('.facet[data-field]')]
    .map(facet => facet.dataset.field);
  // Not the sort order: clearing the filters and losing the column somebody
  // sorted by is a second surprise on top of the one they were undoing.
  for (const field of [...FILTERS, ...onPage, 'predicate', 'q']) params.delete(field);
  settled();
}

document.getElementById('q').addEventListener('input', e => update('q', e.target.value));
const UNFILTER = document.getElementById('unfilter');
if (UNFILTER) UNFILTER.onclick = clearFilters;

// --- opening and closing a field -------------------------------------------
//
// One listener on the bar rather than one per control: the bar is drawn once by
// the server and never rebuilt, but a listener per checkbox on a plan with two
// hundred tags is two hundred listeners for a thing that can be asked once.

const FACET_BAR = document.getElementById('controls');

function openFacet(facet, open) {
  facet.querySelector('.facetmenu').hidden = !open;
  facet.querySelector('.facetopen').setAttribute('aria-expanded', String(open));
}

function closeFacets(except) {
  for (const facet of document.querySelectorAll('.facet[data-field]'))
    if (facet !== except) openFacet(facet, false);
}

if (FACET_BAR) {
  FACET_BAR.addEventListener('click', event => {
    const opener = event.target.closest('.facetopen');
    if (opener) {
      const facet = opener.closest('.facet');
      const open = opener.getAttribute('aria-expanded') !== 'true';
      closeFacets(facet);
      openFacet(facet, open);
      return;
    }
    // A click anywhere else inside the bar that is not in a menu closes the
    // menus: the labels and the search box are in here too.
    if (!event.target.closest('.facetmenu')) closeFacets(null);
  });

  FACET_BAR.addEventListener('change', event => {
    const box = event.target.closest('.facetmenu input[type=checkbox]');
    if (box) chooseValue(box.closest('.facet').dataset.field, box.value, box.checked);
  });

  // Escape closes the menu and hands the keyboard back to the button that opened
  // it. Without the second half, Escape drops focus on `<body>` and the next Tab
  // starts from the top of the page — which is the same defect the draft row's
  // Escape had, in a different control.
  FACET_BAR.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    const facet = event.target.closest('.facet');
    if (!facet || facet.querySelector('.facetmenu').hidden) return;
    event.stopPropagation();
    openFacet(facet, false);
    facet.querySelector('.facetopen').focus();
  });
}

// Outside the bar entirely. `pointerdown` and not `click`, so a menu that is over
// the thing somebody is reaching for is gone before the press lands on it.
addEventListener('pointerdown', event => {
  if (!event.target.closest('.facet')) closeFacets(null);
});

syncFilters();
</script>
"""
)


# Raw, because the JS in here contains regex escapes. `\\.` is not a Python escape,
# so it survived as a literal backslash and the widget worked — while emitting a
# SyntaxWarning on every fresh compile, and Python 3.14 turns that into an error.
_COMBOBOX = r"""
<script id="suggest" type="application/json">{{ suggest|tojson }}</script>
<script>
// --- the textarea, as a surface --------------------------------------------
//
// Everything between this banner and the one that closes it is the only code on
// any page `_COMBOBOX` ships on that knows the document is being written in a
// `<textarea>`. Nothing outside it reads `.value`, `selectionStart`,
// `selectionEnd` or calls `setSelectionRange`, and
// `test_the_body_is_read_through_one_place_and_nothing_else` holds it there.
//
// **Seven operations, and the shape of them is measured rather than guessed.**
// `design/EDITOR.md`'s "What the skeptics broke" is the evidence, in full, against
// a real editor and this repository's own `Room`; three findings decide what is
// here and what deliberately is not:
//
// * A textarea's programmatic `.value =` fires ZERO input events, and that —
//   nothing else — is why this application has never needed a re-entrancy guard.
//   Every other surface fires its change event for its own edits and the page's
//   alike, indistinguishably. So `applying` is here NOW, with a test.
// * **There is no "set the text", and that absence is the design.** Every
//   measured one is remove-all-then-insert-all: two change events with an EMPTY
//   DOCUMENT between them, which no prefix/suffix walk can recover a splice
//   from. One remote four-character keystroke reflected that way made a PASSIVE
//   tab push a whole 97,890-character body up the socket and take the authorship
//   credit for it — 6,700x, `MAX_OUTBOX_BYTES` full in three frames. The one
//   write is `splice`, and a whole-document replacement has to say so in words.
// * **Every index here is a UTF-16 CODE UNIT** — what `selectionStart` counts,
//   what a `Y.Text` is counted in inside a browser, and what `Room.sits` relays.
//   `units()` in `_COEDIT` is the one conversion at the one boundary and
//   `coedit.byte_offset` is its server twin.
//
// The seven: `text`, `caret`, `setCaret`, `splice`, `onInput`, `onCaret`,
// `seats`. Three more are on the object and are NOT of that set, each for a
// reason given where it is defined: `apply`, `lineCoords` and `el`.
//
// The seventh used to be `coordsAt` — where the carets at these indexes are
// drawn — and it existed for exactly one caller, the seat bands, back when the
// page measured them itself and each surface only answered where a row was.
// Ace's answer to "where is this index drawn" is a screen row inside a layer it
// owns, which is not a number the page can put a `<div>` at; so the surfaces
// stopped answering where and started answering DRAW THEM, and the caller went
// with the answer. Nothing else ever asked, which is why it is gone rather than
// kept for a second consumer that has not turned up in the life of this file the
// question has existed.

// Every programmatic edit to a textarea goes through here.
//
// `textarea.value = ...` wipes the browser's native undo stack: paste a diagram
// into a four-hundred-line pitch, press ctrl-Z, and the last ten minutes are
// gone with no way back. `execCommand('insertText')` is deprecated and is also
// the only API in any shipping browser that edits a textarea as though a person
// had typed — one undo step, selection handled, `input` fired for free. The
// fallback keeps the feature working if it is ever removed; it loses undo, which
// is the least bad of the things that can be lost.
//
// Called from one place now — `splice` below — rather than from fifteen, which
// is what lets the guard test say "one place" and mean it.
function replaceRange(area, text) {
  area.focus();
  if (document.execCommand && document.execCommand('insertText', false, text)) return;
  const {selectionStart: from, selectionEnd: to} = area;
  area.value = area.value.slice(0, from) + text + area.value.slice(to);
  area.selectionStart = area.selectionEnd = from + text.length;
  area.dispatchEvent(new Event('input', {bubbles: true}));
}

function textareaSurface(area) {
  // The re-entrancy flag: belt and braces on a textarea, and the whole of the
  // difference on anything else between reflecting somebody's keystroke and
  // pushing the document back up the socket under your own name. A flag
  // introduced with the boundary has a written reason; one introduced with the
  // second surface is one added under pressure.
  let applying = false;
  const heard = {input: [], caret: []};
  const fire = kind => { for (const listener of heard[kind]) listener(); };

  // Two element listeners for the whole page, and the order between them is
  // fixed rather than left to whoever attached first: on an `input` event every
  // `onInput` subscriber runs, then every `onCaret` one.
  area.addEventListener('input', () => { if (!applying) fire('input'); });
  // What moves a caret, and none of it is an `input` — except typing, which is
  // why `input` is in the list too. Every subscriber here is idempotent on the
  // position: `sit()` compares against what it last sent, `refresh()` recomputes.
  //
  // NOT gated on `applying`: a position that really did move is one the caret
  // readout and the seat layer both want, and it moving because somebody else
  // typed is the case the seat layer exists for.
  for (const kind of ['input', 'keyup', 'click', 'select', 'focus']) {
    area.addEventListener(kind, () => fire('caret'));
  }


  return {
    // The box, for the questions that are about a box rather than a document:
    // scroll offsets, class names, `closest`, and the events the seven do not
    // cover — keydown, paste, drop, scroll. Never for its text.
    el: area,

    // 1. The whole document, in UTF-16 code units.
    text: () => area.value,

    // 2. Where the caret is, as a range, because it is one: an empty selection
    // is `from === to`. Both in UTF-16 code units.
    caret: () => ({from: area.selectionStart, to: area.selectionEnd}),

    // 3. And where to put it. One argument means an empty selection there.
    setCaret(from, to) { area.setSelectionRange(from, to === undefined ? from : to); },

    // 4. The only write. `[from, to)` in UTF-16 code units, replaced by `put`.
    //
    // Two ways, and `applying` is which. A person's edit — a toolbar button, an
    // indent, an upload's placeholder — goes through `execCommand`: one undo
    // step, `input` fired, and the room hears it as typing, which is what it is.
    // The page's own write goes through the `.value` setter with the caret
    // carried across, which fires nothing and steals no focus.
    //
    // That setter wiping the native undo stack is a live defect and it is this
    // stage's job NOT to fix it: `reflect()` has done exactly this on every
    // remote keystroke since rooms shipped, S4 answers it with `Y.UndoManager`,
    // and a commit that changes the co-editing path and a behaviour at once is
    // one whose regression cannot be attributed to it.
    splice(from, to, put) {
      if (!applying) {
        area.setSelectionRange(from, to);
        replaceRange(area, put);
        return;
      }
      const was = area.value;
      const start = area.selectionStart, end = area.selectionEnd;
      const shift = put.length - (to - from);
      // Anything before the splice stays put; anything after it moves by the
      // difference, and nothing may end up before where the splice began.
      const moved = at => at <= from ? at : Math.max(from, at + shift);
      area.value = was.slice(0, from) + put + was.slice(to);
      // Only when this box has the caret: `setSelectionRange` on an unfocused
      // textarea also scrolls it, and a page scrolling itself because somebody
      // else typed is the thing nobody asked for.
      if (document.activeElement === area) area.setSelectionRange(moved(start), moved(end));
    },

    // 5 and 6. The two subscriptions. `onInput` is "the text changed and a
    // person did it"; `onCaret` is "the caret is somewhere else".
    onInput(listener) { heard.input.push(listener); },
    onCaret(listener) { heard.caret.push(listener); },

    // 7. Where everybody ELSE in the room is: a translucent band on the row each
    // of their carets is in, with the login on the right.
    //
    // **A member, and it used to be a `provides.seats` boolean.** The flag was
    // false on Ace, and a boolean whose false arm has no other implementation to
    // pick is not a capability — it is an absence, and it showed: the false arm
    // grew an `announce` in the middle of `drawSeats`'s drawing loop, where
    // `attachGutter`'s clean early return needs none. Now that both surfaces can
    // draw, a flag beside this member would be a second spelling of what the
    // member already says, and two spellings drift. `history` is the precedent —
    // there the boolean picks between two real implementations of one contract —
    // and a surface that genuinely cannot draw seats is handled the way
    // `onSplice` is, by not being here.
    //
    // The mirror stays on this side of the boundary with `rowTops` and the rest
    // of the measuring, and `#seats` is a layer only this surface writes to. The
    // hue arrives already computed, so one rule colours both surfaces and the
    // same person is the same colour in every window in the room.
    seats: {
      draw(others) {
        const layer = document.getElementById('seats');
        if (!layer) return;
        // A box nothing is drawing has no rows to sit on. The roster arrives
        // while the page is still in read mode, where this box is `display: none`
        // and every measurement is zero — and a mirror given a width of zero
        // wraps the whole document one character per row before answering with a
        // number that means nothing. `openproj:editing` brings everyone back.
        if (!area.getClientRects().length) { layer.replaceChildren(); return; }
        const style = getComputedStyle(area);
        const height = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.4;
        const tops = rowTops(area, area.value, others.map(seat => seat.at));
        // The layer fills `.bodywrap`, whose top is the box's border box, while
        // `rowTops` answers from its padding box. One border-width, on every band.
        const origin = textTop(area, layer);
        layer.replaceChildren(...others.map((seat, which) => {
          const band = document.createElement('div');
          band.className = 'seat';
          band.style.top = (origin + tops[which] - area.scrollTop) + 'px';
          band.style.height = height + 'px';
          band.style.background = `hsl(${seat.hue} 70% 60% / .22)`;
          const who = document.createElement('span');
          who.className = 'seatname';
          who.style.background = `hsl(${seat.hue} 70% 60% / .85)`;
          // `textContent`, because this is a login off a socket.
          who.textContent = seat.login;
          band.appendChild(who);
          return band;
        }));
      },
      clear() {
        const layer = document.getElementById('seats');
        if (layer) layer.replaceChildren();
      },
    },

    // 8. Undo and redo, which on a `<textarea>` belong to the browser.
    // `execCommand` for the same reason `replaceRange` uses it: it is the one
    // API in any shipping browser that reaches the stack Ctrl+Z reaches.
    //
    // **Truthful only while nothing has assigned `.value`.** Measured in Chrome:
    // type, then `area.value = 'x'`, and `queryCommandEnabled('undo')` goes on
    // answering TRUE while `execCommand('undo')` returns true and moves nothing.
    // A wiped native stack does not come up empty, it LIES — which is why
    // `provides.history` is false and why a room takes this question off the box.
    history: {
      // Asked rather than trusted: `queryCommandEnabled` is not a standard and a
      // throw inside a listener that runs on every keyup is a toolbar that stops
      // redrawing itself.
      can(what) {
        try { return document.queryCommandEnabled(what); } catch (error) { return true; }
      },
      // Focused first, for the reason `replaceRange` focuses the box: a toolbar
      // press is a continuation of typing. And a refusal says so out loud.
      step(what) {
        area.focus();
        if (document.execCommand && document.execCommand(what)) return;
        announce(`This browser would not ${what} from a button. `
                 + `${what === 'undo' ? 'Ctrl+Z' : 'Ctrl+Shift+Z'} still works — `
                 + 'that one is the browser’s own.');
      },
      // Whether the page has to take the keystroke. It does not: the browser's
      // binding reaches this stack and restores the SELECTION the edit was made
      // with, which `execCommand` alone does not.
      keyed: false,
    },

    // What this surface does for itself, so the page does not do it twice or
    // ask for something that is not there. A capability and not a type name:
    // `if (surface.kind === 'ace')` puts the second surface's name in six
    // functions that have no other business knowing it, and the third surface
    // then has to be added to all six. Two entries, because two things differ.
    //
    // `gutter` — a textarea has no line numbers, so `attachGutter` draws them
    // through a mirror. Ace draws its own, and two gutters is one too many.
    // `seats` was the third entry here and is now a member above, because both
    // surfaces answer it: Ace draws the band in its own marker layer, from its
    // own screen rows, on the frame it draws the selection on. The note that
    // stood here said an untested band is a band one line off, which was right;
    // what changed is that it is measured now, at eighty widths, scrolled and
    // folded, in `tests/test_seats.py`.
    // `history` — whether this surface's undo stack SURVIVES somebody else
    // typing. False, and that is a fact about textareas: a remote change reaches
    // the box as an assignment to `.value` (`splice` under `apply`, the one
    // place allowed to), which wipes the native stack. `historyOf` reads this to
    // decide whether the room's `Y.UndoManager` answers the buttons instead.
    provides: {gutter: false, history: false},
    // The scroll offset, and the three ways the page asks about it. These used
    // to be `el.scrollTop` and `el.addEventListener('scroll')` at four call
    // sites, which the adapter's own report named as the hole left open: `el`
    // let anything reach the box, and a surface that is not a box has no
    // `scrollTop` and fires no `scroll`. Ace's scroller is an inner element and
    // its offset arrives as `changeScrollTop` on the session, so the two sides
    // agree on the number and on nothing else.
    scrolled: () => area.scrollTop,
    // A `<textarea>` stops at its last line and this surface does not change
    // that — `design/EDITOR.md` says why the plain box was left alone. The split
    // view asks every surface the same question and gets the honest answer.
    pastEnd: () => 0,
    lineHeight: () => lineTops(area, 'x\nx')[1] || 0,
    scrollTo(top) { area.scrollTop = top; },
    onScroll(listener) { area.addEventListener('scroll', listener); },
    // A box lays itself out when it is measured, so it is laid out now
    onLaidOut(callback) { callback(); },
    // A box re-wraps as soon as it changes width, so its own size changing is
    // the moment its rows have moved.
    onReflow(listener) {
      if (typeof ResizeObserver === 'function') new ResizeObserver(() => listener()).observe(area);
    },

    // The page writing rather than a person. The previous value is restored
    // rather than `false` assumed, so nesting is safe; the `finally` is what
    // stops one throw inside a reflect leaving this page deaf to every keystroke
    // after it.
    apply(run) {
      const before = applying;
      applying = true;
      try { return run(); } finally { applying = before; }
    },
    applying: () => applying,

    // NOT one of the seven, and here rather than as a bare `lineTops(el)` at two
    // call sites so the mirror stays on this side of the boundary. Where every
    // logical LINE starts — the gutter's question on every keystroke, the scroll
    // sync's on every resize. Separate from `rowTops`, which `seats` above uses,
    // because it is ONE layout of the document where that is one forced reflow
    // per index: asking it per line start would turn the gutter's measured 6.5ms
    // at 1,000 lines into a thousand reflows.
    lineCoords() { return lineTops(area, area.value); },
  };
}

// --- end of the textarea surface -------------------------------------------

// A comment box: a plain textarea that completes `@login`, `[title` and
// `org/repo#` the way the editor does. jcanton, 2026-12-10: "tagging users in
// comments `@us` doesn't autocomplete ... and linking records or similar too,
// can we have autocomplete in comments same as in the editor?"
//
// `attachBodyCompletion` asks a surface for the two things only Ace had: where
// the caret is drawn, and first refusal on a key. They are added here and not to
// `textareaSurface`, because the body's plain box is Ace-only for completion by
// jcanton's choice ("only ace editor"), and every plain box would otherwise
// grow a popup too.
function completingSurface(field) {
  const surface = textareaSurface(field);
  // In the window's coordinates, as Ace answers, off the same mirror the gutter
  // measures with: a zero-width marker after the text before the caret, on the
  // caret's own logical line.
  surface.caretBox = () => {
    const index = surface.caret().from;
    const at = measuredLines(field, surface.text(), (rows, lines, topOf) => {
      let line = 0;
      let opens = 0;
      while (line < lines.length - 1 && index > opens + lines[line].length) {
        opens += lines[line].length + 1;
        line++;
      }
      const mark = document.createElement('span');
      mark.textContent = '​';
      rows[line].textContent = lines[line].slice(0, Math.max(0, index - opens));
      rows[line].append(mark);
      const drawn = mark.getBoundingClientRect();
      return {
        top: topOf(mark),
        left: drawn.left - rows[line].parentElement.getBoundingClientRect().left,
        height: drawn.height,
      };
    });
    const box = field.getBoundingClientRect();
    const top = box.top + (parseFloat(getComputedStyle(field).borderTopWidth) || 0)
      + at.top - field.scrollTop;
    return {left: box.left + at.left - field.scrollLeft, top, bottom: top + at.height};
  };
  // The four keys the list answers, and only while it is open: `claim` says
  // whether it took the key. Taken keys stop here, because the comment form's
  // own Escape removes the whole form, and a reader closing the list would lose
  // what they had written.
  const named = {Escape: 'esc', Enter: 'return', ArrowUp: 'up', ArrowDown: 'down'};
  surface.keys = claim => {
    field.addEventListener('keydown', event => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.isComposing) return;
      const key = named[event.key];
      if (key && claim(key)) {
        event.preventDefault();
        event.stopPropagation();
      }
    });
  };
  return surface;
}


// Which of the two the page got. The decision is the SERVER's, because the
// server is what decides whether 594 KB is in the page at all. `remembered` is
// `localStorage` and the server cannot read it, which is why the address carries
// the choice and the preference only carries it back on the next visit.
//
// **The default is Ace, and the parameter is the way out of it** — jcanton,
// 2026-08-20, on Ace becoming what a writer gets: "I think it's worth it". Only
// the default arm moved; the machinery is the same machinery. The reload the
// sticky preference costs moved with it, onto the people who want the plain
// box — and that is the better side to pay it on, because the alternative was an
// Ace writer paying a redirect on every record and paying it by downloading
// 594 KB twice.
//
// `editable` is gated on `base_commit` alone, so a signed-out reader already
// receives the textarea and `attachEditing` — an Ace block at that gate would
// have shipped 594 KB to every public reader, 4.19x their page. `_ace_wanted`'s
// `may_write` is what keeps that at zero, and it did not move.
//
// The branch where the second editor was ASKED for and the bytes are not here
// says so. A static export has no server to ask, so `detail.html?editor=ace`
// opened from a memory stick is exactly that case, and a page that silently
// gives you the other editor is a page you report as broken.
function bodySurface(area) {
  // Built either way, because it is the one place that reads the box — the Ace
  // surface is SEEDED from it rather than reading the textarea itself, so "the
  // document is read in exactly one place" stays literally true with two
  // surfaces in the tree. An unsubscribed surface is two listeners on an element
  // nothing else touches.
  const box = textareaSurface(area);
  // The address asked for the box. It is what mounts, and nothing navigates: the
  // address is what the server already answered, so either the library is not
  // here or this is a saved copy that carries it and is not going to use it.
  if (EDITOR.editor !== 'ace') return box;
  if (typeof ace !== 'undefined') return aceSurface(area, box.text());
  // Ace, and it is not here. Two situations, and only one of them is news.
  //
  // **The default is not news**, and this line is what the flip made necessary.
  // Every signed-out reader now resolves to `ace` without having said anything,
  // and `may_write` correctly sends them no library — so without this guard the
  // sentence below would be read out on every record to every reader, about a
  // thing they never asked for. `chosen` is the difference between a decision
  // that cannot be honoured and a default that was never going to be.
  if (!EDITOR.chosen) return box;
  // Said in what is true rather than in a guess at why: there are two ways to be
  // here — a page saved to a file, which has no server to ask, and a reader the
  // server would refuse a save from, who gets the box and the toolbar and would
  // get no use out of a keymap. The sentence covers both.
  announce('This page does not carry the second editor. It is inlined only where the '
           + 'server would take a save from you, and this copy of the page has none of '
           + 'it. Still editing in the ordinary box.');
  return box;
}


// The toolbar in the screenshot, in the order and the groups it is drawn in:
// `design/hackmd-observed.md`, read off the pixels of a real note.
//
// **This overrules a measurement, and the measurement was not wrong.** `d6997e3`
// counted the seed and the migrated HackMD corpora — 485 lines carry an inline
// code span, 161 a bullet, 124 a heading, 83 bold, against 8 markdown links —
// and cut the link button on that count, correctly, because you do not add a
// button before somebody asks for it. Somebody has now asked for it by name:
// "the buttons along the top of the editor", as ask 2 of seven, pointing at that
// screenshot. So link, image and a numbered list are here, and the count is not
// refuted — it is overruled, and the difference is written down so that whoever
// reads this in a year does not mistake one for the other.
//
// Three deliberate departures from the shot, each with a reason:
//
// * **Two code buttons, not one.** The team types on a mix of US and
//   Swiss-German layouts, and on CH a backtick is a dead key — so a fence is
//   three of them in a row, and the two fenced blocks in the whole corpus
//   measure how awkward that is rather than how little code people would paste.
// * **No comment button.** It is a HackMD collaboration feature, not markdown,
//   and there is nothing behind it here. The review channel this team uses is
//   the PR, which every pitch already names in `prs:`.
// * **No comment button** (above), and — until this stage — no undo and redo
//   either. They are the first two buttons in the shot and they were held back
//   with the defect that makes them necessary: a remote keystroke reaches the
//   box as an assignment to `.value`, which wipes the browser's native undo
//   stack, and a history button that does nothing after somebody else types is
//   worse than no button. `Y.UndoManager` in `_COEDIT` is what answers that, so
//   they are here now, leftmost, as the shot has them.
//
// The check list and the strikethrough are still guesses on the shape of the
// documents rather than on a count — a checklist is what a pitch's Progress
// section is made of, a strikethrough is how a dropped line is marked — because
// the migrated corpus is not in this repository and the seed one is synthetic
// and answers zero for both. That grep is still owed.
//
// `group: true` opens a new group; `attachEditing` draws a rule before it.
const FORMATS = [
  // The history group: the two entries here that write no markdown at all.
  // `history` rather than a shape, so `applyMark` never sees one — both the
  // pointer binding and the keyboard branch ask for it first. Drawn rather than
  // typed, because no arrow is in the vendored subset (see `HISTORY_MARKS`), so
  // `label` is the ACCESSIBLE name and not a visible one. ⌘Z and ⌘⇧Z are taken
  // off the browser only where the browser's own has been destroyed —
  // `historyOf`.
  {id: 'undo', label: 'Undo', title: 'Undo', history: 'undo'},
  {id: 'redo', label: 'Redo', title: 'Redo', history: 'redo'},

  // The template menu, a group of one between the history and the marks —
  // jcanton, 2026-10-09: "we can move the template selector as a button on top
  // of the editor, between undo/redo and the Bold button, and have it present
  // also in the /detail/editing page". It was a `<select>` above the toolbar on
  // the create form only, so a record that already existed could never be given
  // a template, and the create form's bar was a row taller than the record
  // page's for a control that is a toolbar's job. `label` is the accessible
  // name, as on the history pair: the button wears `TEMPLATE_ART`.
  {group: true, label: 'Template', title: 'Template', template: true},

  {id: 'bold', group: true, label: 'B', title: 'Bold', wrap: '**'},
  {id: 'italic', label: 'I', title: 'Italic', wrap: '*', style: 'font-style: italic'},
  // ⌘⇧X and not ⌘⇧S: the shortcut is matched on `event.key`, and every shifted
  // binding here is a letter, because shift-8 on a US layout is `*` rather than
  // `8` and a shortcut on a digit is one that could never once fire.
  {id: 'strike', label: 'S', title: 'Strikethrough', wrap: '~~',
   style: 'text-decoration: line-through'},
  {id: 'heading', label: 'H', title: 'Heading', prefix: '## '},

  {id: 'code', group: true, label: '<>', title: 'Code', wrap: '`'},
  {id: 'fence', label: '{ }', title: 'Code block', fence: true},
  {id: 'quote', label: '❝', title: 'Quote', prefix: '> '},
  {id: 'bullets', label: '•', title: 'Bullet list', prefix: '- '},
  // ⌘7 beside ⌘8, on the precedent ⌘8 already set: both are browser tab
  // shortcuts and both are taken back by `preventDefault`, and a numbered list
  // one key from the bulleted one is the pairing anybody would guess.
  {id: 'numbers', label: '1.', title: 'Numbered list', prefix: '1. ', ordered: true},
  {id: 'checklist', label: '[x]', title: 'Check list', prefix: '- [ ] ', box: true},

  {id: 'link', group: true, label: '[]()', title: 'Link', link: true},
  // The one button that does not write markdown. An `![alt](https://…)` typed
  // into this tool draws no picture: `_image` refuses anything that is not an
  // asset this repository stored, on the allowlist rule, and renders it as a
  // link instead. So the image button does what paste and drop already do —
  // uploads the bytes and writes the path they landed at.
  // The title is where a keyboard reader and a hoverer both meet this control,
  // so the size syntax is on it as well as in the line the upload writes
  // afterwards. Two places for one fact, deliberately: one is read before you
  // have a picture and the other after, and the day somebody wants it is
  // whichever of the two they are looking at.
  {label: '![]', title: 'Image  —  size it with {width=60}, a bare number is per cent',
   upload: true},
  // The drawings button, beside the image button because that is where jcanton
  // put it — 2026-08-26: "it should live next to the figure button just on top
  // of the editor and not be visible in preview mode, just in the editing
  // modes". It was a control of its own in `.editbar` up there with Slide and
  // the view switcher, on the argument (still true, and still not the point)
  // that a menu listing what a body embeds is page chrome rather than a mark
  // that writes at a selection. Placement was the ask, so placement moved: the
  // conceptual split survives in the branch this takes in `attachEditing`,
  // which wires nothing and writes nothing — `attachDrawing` owns the press,
  // exactly as it did when the button was rendered on the server.
  //
  // Two things come free with the move and both were part of the ask. The bar
  // is `.markbar`, which `article.record.view-view .markbar { display: none }`
  // already withholds from the reading view — so the button is in the editing
  // modes and out of the preview. And a `.mark` among `.mark`s is styled by the
  // rules the other sixteen are, rather than by `.editbar`'s segments.
  {label: '', title: 'Drawings', draw: true},
  // No shortcut on the last three: every letter this page could spare is spoken
  // for, and none of them is something anybody inserts twice a minute.
  // `chooses` is an offset and a length into the inserted text, so the word you
  // are about to replace is already selected.
  //
  // `table`: two buttons in one since 2026-11-28 — outside a table it inserts
  // this, inside one it opens a menu that edits the table (`tablePress` in
  // `tables.py`). Still an `insert` mark, so `applyMark` is what writes the
  // starter table and a mark sweep that presses it outside a table sees it write.
  {label: '▤', title: 'Table', table: true,
   insert: '| Heading | Heading |\n| --- | --- |\n| Cell | Cell |', chooses: [2, 7]},
  {label: '—', title: 'Horizontal rule', insert: '---'},
];
// The keys and their modifiers are the registry's (`render/keys.py`), so the
// tooltip, the sheet and the match below cannot disagree
for (const mark of FORMATS) {
  if (!mark.id) continue;
  const chord = KEY_BY_ID.get(mark.id).keys[0].split('+');
  mark.key = chord.pop().toLowerCase();
  mark.shift = chord.includes('Shift');
}

// The two drawings the history buttons wear, rendered on the server: a template
// variable and not a `.replace` into finished markup, the same crossing the
// table's draft row makes with `MARK`. `innerHTML` at the one use site because
// it IS markup and nothing of anybody's reaches it — the value is the constant
// `HISTORY_MARKS` in `render.py`.
const HISTORY_ART = {{ history_art|tojson }};

// And the drawings button's own, arriving the same way and for the same reason.
// `tokens.py`'s `DRAWING_ART`, which is where the glyph moved to when the button
// became a `FORMATS` entry.
const DRAW_ART = {{ draw_art|tojson }};

// The size toggle's pair, arriving the same way — one shown at a time.
const DRAW_SIZE_ART = {{ size_art|tojson }};

// And the template button's, the same way again.
const TEMPLATE_ART = {{ template_art|tojson }};

// The room's undo history, once there is a room wired to this box. Declared here
// and assigned in `_COEDIT`, which is a separate `<script>` inlined AFTER this
// one and after `attachEditing` has run — so the toolbar cannot capture it at
// setup, and `typeof COEDIT` is not an option either: a `const` that has not
// been reached yet is in its temporal dead zone and `typeof` on one THROWS.
let COEDIT_HISTORY = null;

// Which undo history a press reaches. Three states, each served by the only
// thing that can serve it:
//
// 1. **No room.** The browser's own, through the surface: nothing has assigned
//    `.value`, so it is complete, and the keyboard reaches it unaided.
// 2. **A room, on the textarea.** `Y.UndoManager` over the `'typed'` origin
//    alone — the state this whole stage exists for, because there every
//    keystroke of somebody else's arrives as an assignment to `.value`.
// 3. **Ace, room or not.** Ace's own manager, taught to ignore deltas this tab
//    did not make, and the one Ace's command table binds Ctrl+Z to. The surface
//    is asked FIRST for that reason: button and key must reach one stack.
//
// Asked at the press, because a room binds seconds after the toolbar is built
// and can be lost again at any moment.
function historyOf(surface) {
  if (surface.provides.history) return surface.history;
  return COEDIT_HISTORY || surface.history;
}

// A numbered list, on any of the ways somebody has already written one —
// including an indented one. Written `^\d+\.` at first, which made this the one
// prefix in the toolbar that was blind to indentation while `LIST_ITEM` four
// lines below is not: ⌘7 over `  1. one` wrote `1.   1. one` instead of taking
// the numbers off, and a nested list is what this repository's own documents are
// made of.
const ORDERED = /^(\s*)\d+\.\s+/;

function lineRange(surface) {
  const {from, to} = surface.caret();
  return linesOf(surface.text(), from, to);
}

// The whole lines `[start, end)` touches, as `[from, to)` — the same question
// asked of a text and a range rather than of the caret, for a caller that has a
// range of its own (`selectionRefusal`).
function linesOf(text, start, end) {
  const from = text.lastIndexOf('\n', start - 1) + 1;
  const to = text.indexOf('\n', end);
  return [from, to === -1 ? text.length : to];
}

// How much blank line is missing on each side of a block about to be written in.
//
// A block only is one if it stands apart: `---` written directly under a line of
// text is a setext heading rather than a rule — so the rule would otherwise go in
// and render as an underline. A table is the other case: `_MD` lets one interrupt
// a paragraph (markdown-it-py's `table` rule lists `paragraph` among the rules it
// may end), but CommonMark-only readers of the same file do not, and a table
// standing apart is a table in every one of them. One function because that is one
// rule about markdown, and the two callers would have been the same four
// conditionals twice.
function blockPadding(before, after) {
  return [
    !before ? '' : before.endsWith('\n\n') ? '' : before.endsWith('\n') ? '\n' : '\n\n',
    !after ? '' : after.startsWith('\n\n') ? '' : after.startsWith('\n') ? '\n' : '\n\n',
  ];
}

function applyMark(surface, mark) {
  const text = surface.text();
  if (mark.fence) {
    // Whole lines, and on their own lines: a fence only opens a block if nothing
    // shares its line, so wrapping a selection in place would produce three
    // paragraphs of literal backticks.
    const [from, to] = lineRange(surface);
    const chosen = text.slice(from, to);
    const fenced = /^```/.test(chosen) && /```$/.test(chosen);
    if (fenced) {
      const inner = chosen.replace(/^```[^\n]*\n?/, '').replace(/\n?```$/, '');
      surface.splice(from, to, inner);
      surface.setCaret(from, from + inner.length);
      return;
    }
    surface.splice(from, to, '```\n' + chosen + '\n```');
    // The caret lands on the language, which is the one word you type before the
    // code and cannot paste from anywhere.
    surface.setCaret(from + 3);
    return;
  }
  if (mark.prefix) {
    // Whole lines, and a toggle: pressing bullet twice is how somebody undoes a
    // bullet, and it costs one `startsWith`.
    const [from, to] = lineRange(surface);
    const lines = text.slice(from, to).split('\n');
    // Three ways a line prefix can already be on, because two of these marks are
    // not a fixed string. A check list is a bullet with a box on it, so on lines
    // that are already bullets the box goes onto the bullet that is there —
    // stacking the whole prefix wrote `- [ ] - a`, which renders as one checked
    // item whose text is a dash, and the toggle could never find its way back
    // because the line no longer started with what it was given.
    const boxed = mark.box && lines.every(line => LIST_ITEM.test(line));
    const on = mark.ordered
      ? lines.every(line => ORDERED.test(line))
      : boxed
        ? lines.every(line => LIST_ITEM.exec(line)[4])
        : lines.every(line => line.startsWith(mark.prefix));
    const next = lines
      .map((line, at) => {
        // Numbered, and not `1.` on every line. Commonmark renumbers, so both
        // render the same — but the file is the record here and people read and
        // edit it in git, where a list of five `1.`s reads as a mistake.
        //
        // The line's own indent is kept on both sides of the toggle: numbering a
        // nested list must not un-nest it, and un-numbering it must not either.
        if (mark.ordered) {
          const lead = /^\s*/.exec(line)[0];
          return on
            ? line.replace(ORDERED, '$1')
            : `${lead}${at + 1}. ${line.slice(lead.length)}`;
        }
        if (!boxed) return on ? line.slice(mark.prefix.length) : mark.prefix + line;
        const [, indent, bullet, gap, , rest] = LIST_ITEM.exec(line);
        return `${indent}${bullet}${gap}${on ? '' : '[ ] '}${rest}`;
      })
      .join('\n');
    surface.splice(from, to, next);
    surface.setCaret(from, from + next.length);
    return;
  }
  if (mark.link) {
    // `[text](url)`: two halves that differ, so it is neither a wrap nor an
    // insert. What ends up selected is what you are about to replace — the URL
    // when there are already words to link, and the words when there are not.
    const {from, to} = surface.caret();
    const chosen = text.slice(from, to);
    // A bracket inside the label ends the label. `[a]b]` selected and linked
    // wrote `[a]b](url)`, which the committed renderer draws as literal text
    // with no link in it and no sign that anything failed. Escaped rather than
    // dropped, for the same reason `pastedAs` escapes a cell's own pipe — and
    // the caret arithmetic below counts the escaped label, not the raw one.
    //
    // The backslash is escaped with them, because an escaper that escapes the
    // metacharacter and not the escape character reproduces the bug it closes
    // one character over: `a\]b` became `[a\\]b](url)`, in which the `\\` is a
    // literal backslash and the `]` is the one that ends the label again.
    const label = (chosen || 'text').replace(/([\\[\]])/g, '\\$1');
    surface.splice(from, to, `[${label}](url)`);
    const at = from + 1;
    if (chosen) surface.setCaret(at + label.length + 2, at + label.length + 5);
    else surface.setCaret(at, at + label.length);
    return;
  }
  if (mark.insert) {
    // A fourth shape, because a table and a rule are neither a wrap nor a prefix
    // nor a fence: they are blocks that replace nothing, and they land after the
    // line the caret is on rather than inside it.
    const [, to] = lineRange(surface);
    const [lead, tail] = blockPadding(text.slice(0, to), text.slice(to));
    surface.splice(to, to, lead + mark.insert + tail);
    const at = to + lead.length;
    const [start, width] = mark.chooses || [mark.insert.length, 0];
    surface.setCaret(at + start, at + start + width);
    return;
  }
  // The tail is the WRAP shape, and it is reached only by a mark that is one.
  //
  // It used to be the fall-through — "anything I do not recognise is a wrap" —
  // and `FORMATS` now holds a fifth shape that is not: the image button writes no
  // markdown at all, it opens a file picker, and reaching here with it read
  // `undefined.length` and threw inside a click handler, which is a button that
  // does nothing and a console nobody has open. A guard naming that one entry was
  // written first and is the wrong shape of fix: it closes the case that exists
  // and leaves the trap set for the sixth. So the last branch asks whether it is
  // the one it can do, and a mark it cannot do is refused out loud — which is the
  // rule this application has broken three times by returning in silence.
  if (typeof mark.wrap !== 'string') {
    announce(`${mark.title} writes nothing into the document`);
    return;
  }
  const {from, to} = surface.caret();
  const chosen = text.slice(from, to);
  const width = mark.wrap.length;
  const wrapped =
    text.slice(from - width, from) === mark.wrap &&
    text.slice(to, to + width) === mark.wrap;
  if (wrapped) {
    // Already marked: unwrap, taking the marks with it rather than leaving a
    // stray pair behind for somebody to delete by hand.
    surface.splice(from - width, to + width, chosen);
    surface.setCaret(from - width, to + width - 2 * width);
    return;
  }
  surface.splice(from, to, mark.wrap + chosen + mark.wrap);
  // An empty selection leaves the caret between the marks, ready to type. A
  // selection stays selected, so a second press undoes it.
  if (chosen) surface.setCaret(from + width, to + width);
  else surface.setCaret(from + width);
}

const LIST_ITEM = /^(\s*)([-*+]|\d+\.)(\s+)(\[[ xX]\]\s+)?(.*)$/;

// --- what this browser remembers about the editor ---------------------------
//
// One key, one JSON object, and the version in the key: `{mode, indent,
// autosave}`, on the precedent of `openproj:widths:4`. One object rather than
// three keys because a preference that grows a fourth field grows a fourth key
// otherwise, and nothing then forgets the third when the shape changes.
//
// **There is no earlier spelling to forget**, and that is worth stating rather
// than leaving as an absence: this key is new in this commit, so the `forget`
// that every other bumped key here carries would be forgetting something that
// was never written. The version is in the name so the NEXT shape is
// `openproj:editor:2` and forgets this one out loud, the way the draft key's
// bump already does.
//
// Through `remembered` and never a bare `localStorage`, which throws on the
// property itself in a private window, behind a blocked cookie or under an
// enterprise policy — `remembered.map` answers `{}` there and the defaults below
// are the answer. That is the right way round for a preference about controls
// that have to exist before it can be read.
//
// And every value is checked against what the control actually offers rather
// than trusted. `{"indent": "four"}` is one hand-edit away, and it would reach
// `' '.repeat("four")` in the one script every `_COMBOBOX` page shares.
const EDITOR_KEY = 'openproj:editor:1';
// What the indent picker offers. Two first, because that is what the plan is
// already written at: 48 of the 56 nested bullets in it are indented by two.
const INDENT_WIDTHS = [2, 4, 8];
// How often a draft may be written, in seconds — and the coarsest offer is not a
// taste. The room commits a document everybody has stopped typing in after
// `QUIET_SECONDS` (20, in `coedit.py`), and that window is what backstops a
// draft this browser is holding. An interval coarser than it would let somebody
// set their own floor below the thing that catches them.
const DRAFT_SECONDS = [1, 2, 5, 10, 20];
// Whether an explicit save aligns the body's tables first (`alignForSave` in
// `tables.py`). Words and not a boolean, because the status strip draws the
// value as it is and `Format tables on save: true` is not a sentence.
const TABLE_FORMATS = ['on', 'off'];
// How lopsided the split view may be remembered as being: the writing box over
// the preview, which is what `--split` is in `fr`. Every other value here is one
// of a list and `one()` checks it; this is a ratio, so it gets its own guard and
// the guard has to be its own kind of strict. `{"split": "wide"}` is one
// hand-edit away and it would reach `minmax(0, wide)`, which is not a track size
// — the whole `grid-template-columns` declaration is then invalid at computed
// value time and the three tracks lay out as three auto columns, which is the
// split view with its panes in the wrong places rather than a value quietly
// ignored. And a bound as well as a number, because a ratio dragged out on a
// wide monitor and restored on a laptop is a pane at a few pixels: `applySplit`
// clamps to what fits on the screen it is actually on, and this is the outer
// fence around what may be stored at all.
//
// **The same fence bounds the writing**, in `splitBound` beside the clamp, and it
// did not at first: a drag on a 3440px screen stored 11.57 and this line then
// threw it away on the very next load. A number a control can produce and its own
// guard refuses is a preference that vanishes for exactly the people with the
// biggest monitors.
const SPLIT_RANGE = 8;
// The two surfaces, spelled the way the query string spells them, because these
// are the same two strings the server reads — one vocabulary and not two.
// `ace` first now, because it is the one a page carries when nobody said
// anything — jcanton, 2026-08-20, on that becoming the default: "I think it's
// worth it".
const EDITORS = ['ace', 'plain'];
// And the keymaps the second one offers. A textarea has one and it is the
// browser's, which is why this list is read only where Ace is.
const KEYMAPS = ['default', 'vim'];
const EDITOR = (() => {
  const held = remembered.map(EDITOR_KEY);
  const one = (value, offered, fallback) => offered.includes(value) ? value : fallback;
  // **The URL is the only thing that says which editor this is, and there is no
  // longer a preference beside it.** This is the one setting on the page that
  // decides which BYTES the server rendered and the server cannot read
  // `localStorage`, so the address was always what actually put a surface in the
  // page; the store only meant somebody did not have to type it again.
  //
  // jcanton, 2026-08-24: "remove the toggle, have ace as default for everybody
  // ... don't delete the plain editor but make it only accessible by
  // `/?editor=plain`". A stored choice outlived the control that set it and the
  // control that could unset it, which is the trap this file already named — and
  // it cost a redirect on every record to carry it back into the address. Both
  // went together.
  //
  // A value stored before that is simply not read. It is not migrated either: it
  // is dropped from the map the first time anything else is remembered, because
  // `EDITOR_KEPT` below is the whole of what gets written.
  const chose = one(new URLSearchParams(location.search).get('editor'), EDITORS, null);
  return {
    // `edit` and not null. null means "editing, but not in one of the three
    // views", which is the state a page opened for the first time was left in:
    // the surface came up in a shape none of the three segments was pressed for,
    // and clicking one of them made it jump. jcanton, 2026-08-21: "entering edit
    // mode the first time opened the editor without having selected one of the
    // three... can you select edit as default mode?"
    //
    // It is still a remembered preference — the segments write it — so this is
    // only what somebody who has never pressed one of them gets.
    //
    // Only the two session modes. `view` stopped being a session shape when
    // the landing state took its name: the same stored word meant "open
    // sessions in preview-only" yesterday and "the sessionless read page"
    // today, and a preference that changes meaning under a stored value is a
    // trap. A legacy `view` reads as `edit` — the nearest session — and is
    // rewritten the first time anything remembers.
    mode: one(held.mode === 'view' ? 'edit' : held.mode, ['edit', 'both'], 'edit'),
    // Which of the three a record page opens in: the last segment pressed,
    // preview included. jcanton, 2026-11-28, on every record resetting to
    // preview: "going back to reading mode is just one click/shortcut away".
    // `view` for somebody who has never pressed one, so the read page is still
    // what a first visit gets.
    lands: one(held.lands, ['edit', 'both', 'view'], 'view'),
    indent: one(held.indent, INDENT_WIDTHS, 2),
    autosave: one(held.autosave, DRAFT_SECONDS, 2),
    // On unless switched off — the spec's default, and a stored map from before
    // this has no `tables` and gets it, as it does `split`.
    tables: one(held.tables, TABLE_FORMATS, 'on'),
    // Added to this key rather than bumping it to `openproj:editor:2`. A bump
    // says "the SHAPE changed and the old value cannot be read"; every field
    // here is read one at a time against its own fallback, so a stored map from
    // before this commit simply has no `split` and gets the default. Bumping
    // would throw away four settings people have chosen to introduce a fifth
    // that costs nothing to be absent.
    //
    // `Number.isFinite` and not a `>` chain: it rejects `null`, `"2"` and `NaN`
    // by itself, and a string is exactly what a hand-edited entry is.
    split: Number.isFinite(held.split) && held.split >= 1 / SPLIT_RANGE
           && held.split <= SPLIT_RANGE ? held.split : 1,
    editor: chose ?? 'ace',
    // Whether the ADDRESS said so, as against this being the default — and it is
    // a separate fact because the default must not announce its own absence.
    // `bodySurface` says "this page does not carry the second editor" when a
    // request cannot be honoured, and with `ace` as the fallback every signed-out
    // reader on every detail page would otherwise be told that about a library
    // they never asked for.
    chosen: chose !== null,
    keymap: one(held.keymap, KEYMAPS, 'default'),
  };
})();

// What is written down, named rather than "whatever is on the object": the
// object also carries things that are true of this load and not of this browser,
// and a preference store that quietly grows a field is one nothing forgets.
const EDITOR_KEPT = ['mode', 'lands', 'indent', 'autosave', 'keymap', 'split', 'tables'];

function rememberEditor(change) {
  Object.assign(EDITOR, change);
  const kept = Object.fromEntries(EDITOR_KEPT.map(k => [k, EDITOR[k]]));
  // **The surface is not among them, and its absence is load-bearing.** Writing
  // it down is what made the parameter sticky, and the parameter is now the whole
  // mechanism: it applies to the page it is on and to no other. This line is also
  // what clears a value stored before that — the map is rebuilt from
  // `EDITOR_KEPT` rather than merged into, so the old `editor` key goes the first
  // time anybody changes an indent width.
  remembered.set(EDITOR_KEY, JSON.stringify(kept));
}

// Spaces, because a tab character is two columns here, four in git's diff view
// and eight in a terminal, and the place these documents are read that this tool
// does not draw is GitHub.
//
// It is a TYPING setting and never a "convert this document" command. A global
// re-indent reaches the room as one delete-everything-insert-everything, which
// `tests/test_coedit.py` already measures as larger than a body is allowed to
// be — so the whole document is never re-indented here, and the picker that
// makes the width settable changes what the next Tab types and not one character
// of what is already written.
//
// `let`, because the picker moves it. `OUTDENT` is derived from the same number
// in the same call rather than written down a second time: one tab, or up to as
// many spaces as an indent puts in, and two constants that are the same number
// are the same defect.
let INDENT;
let OUTDENT;

function setIndentWidth(width) {
  INDENT = ' '.repeat(width);
  OUTDENT = new RegExp('^(?:\\t| {1,' + width + '})');
}
setIndentWidth(EDITOR.indent);

// Tab indents what the selection touches, and Shift-Tab takes it back.
//
// Every write goes through `replaceRange`, so the whole gesture is one undo step
// and the native history survives it — including the outdent, which deletes
// through `execCommand('insertText', false, '')` exactly as the empty-list-item
// branch below already does.
function indentLines(surface, out) {
  const text = surface.text();
  const {from: start, to: end} = surface.caret();
  const [from, to] = lineRange(surface);
  const chosen = text.slice(from, to);
  const item = LIST_ITEM.exec(chosen);
  const head = text.slice(from, start);
  // Whole lines when there is a selection, when the caret is in the indent, and
  // when it is anywhere inside a bullet's marker — which is the gesture that
  // nests a list item under the one above it, and the reason `LIST_ITEM` is
  // consulted here rather than a plain `^\s*`. A caret in the middle of a
  // sentence means the other thing: type spaces to the next stop, the way a tab
  // key does on a line of prose.
  const lead = item ? item[1].length + item[2].length + item[3].length : 0;
  const whole = out || start !== end || /^\s*$/.test(head) || (item && head.length <= lead);
  if (!whole) {
    surface.splice(start, end, ' '.repeat(INDENT.length - ((start - from) % INDENT.length)));
    return;
  }
  const lines = chosen.split('\n');
  const moves = [];
  const next = lines
    .map(line => {
      if (!out) { moves.push(INDENT.length); return INDENT + line; }
      const cut = OUTDENT.exec(line);
      moves.push(cut ? -cut[0].length : 0);
      return cut ? line.slice(cut[0].length) : line;
    })
    .join('\n');
  // Nothing to take away. Without this, Shift-Tab on a line with no indent still
  // wrote the line back over itself and cost somebody an undo press to find out
  // that nothing had happened.
  if (next === chosen) return;
  surface.splice(from, to, next);
  // The caret ends where the text it was on ended up, not at the end of what was
  // rewritten: an indent moves the line under you and leaves you on the word you
  // were typing. Clamped to the start of its own line, for a caret that was
  // sitting inside indentation an outdent has just removed.
  const carried = at => {
    let opens = from;
    let before = 0;
    for (let i = 0; i < lines.length; i++) {
      const ends = opens + lines[i].length;
      if (at <= ends) return Math.max(opens + before, at + before + moves[i]);
      opens = ends + 1;
      before += moves[i];
    }
    return at + before;
  };
  surface.setCaret(carried(start), carried(end));
}

// The mirror. One of them, and every pixel question about a textarea is asked of
// it: where each logical line starts, and where a caret at a given index is
// drawn. There were two — this one and `_COEDIT`'s `ghost`, built the same way
// for the seat bands and carrying the width bug below — and two mirrors is two
// places for the same answer to be wrong in.
//
// A textarea has no DOM inside it, so there is no range to measure and no other
// way to ask any of this: the answer comes from a mirror that is given the box's
// own metrics and one block per logical line, and `offsetTop` then reads a
// position straight off. Measured rather than assumed — `scrollTop / lineHeight`
// is only right for a document in which nothing wraps, and in a pane half a
// window wide most lines wrap.
//
// **The width is the fractional content box, and that is the whole of the
// accuracy.** The seat mirror this replaces set `ghost.style.width =
// BODY.clientWidth + 'px'` on a `border-box` element it had also handed the
// textarea's padding and border to — so it took the padding box for a border box
// and came out a whole border narrower than the real content box, on top of
// `clientWidth` being an integer where the content box is fractional. At a width
// sitting on a wrap boundary that flips one break, and every line below it lands
// a whole line height out, up to three: 1.7% to 10.4% of widths across six
// corpora and 481 widths each, against 0 of 481 with this. `VENDOR.md` holds
// this feature to "a caret one line off is worse than no caret".
//
// `ask` is handed the mirror rather than the mirror handed back, so the thing
// cannot outlive the question: an off-screen copy of the document left in the
// page is one that goes stale and one a later `querySelector` finds.
//
// **Every top this answers is in the box's own SCROLL space** — zero is the top
// of the padding box, which is what `scrollTop` counts from, so a consumer that
// has already subtracted `scrollTop` is done. Anything drawn OVER the box is
// positioned from its BORDER box instead and has one more term to add; that is
// `textTop` below, and it is a whole border-width, which is why every line
// number was a pixel above the line it numbered before it existed.
//
// `ask` is handed a `topOf` rather than being left to read `offsetTop`, and that
// is the second half of the accuracy. `offsetTop` is an integer while a row here
// is 20.15625px tall, so it rounds — and the rounding accumulates down the
// document, up to half a row by the foot of a long one. A rect is fractional.
function measuredLines(area, text, ask) {
  const style = getComputedStyle(area);
  const mirror = document.createElement('div');
  mirror.setAttribute('aria-hidden', 'true');
  for (const name of ['fontFamily', 'fontSize', 'fontWeight', 'lineHeight',
                      'letterSpacing', 'padding', 'border', 'whiteSpace',
                      'wordBreak', 'overflowWrap', 'tabSize']) {
    mirror.style[name] = style[name];
  }
  mirror.style.position = 'absolute';
  mirror.style.visibility = 'hidden';
  mirror.style.top = mirror.style.left = '-9999px';
  mirror.style.boxSizing = 'border-box';
  // The scrollbar is the browser's own furniture and is an integer; everything
  // else in this sum is fractional and is kept so.
  const bars = area.offsetWidth - area.clientWidth
    - parseFloat(style.borderLeftWidth) - parseFloat(style.borderRightWidth);
  mirror.style.width = (area.getBoundingClientRect().width - bars) + 'px';
  // One block per logical line, so a line that wraps is one box however many
  // rows it draws on — which is what "line 17" means in the gutter of the editor
  // this is modelled on, and what `data-startline` counts on the other side.
  // A zero-width space on an empty line, or the box has no height at all.
  //
  // The text is handed in rather than read off the box, and that is the boundary
  // above showing through: the mirror is about GEOMETRY — a font, a width, a
  // wrap — and the document it lays out belongs to the surface. Reading
  // the box's own value here would be a second place that knows this is a
  // textarea.
  const lines = text.split('\n');
  mirror.append(...lines.map(line => {
    const row = document.createElement('div');
    row.textContent = line || '\u200b';
    return row;
  }));
  document.body.append(mirror);
  // The mirror's own border box, plus its border, is the origin the box's
  // `scrollTop` counts from — so a row's distance from it is the number a
  // consumer can subtract `scrollTop` from directly.
  const zero = mirror.getBoundingClientRect().top + parseFloat(style.borderTopWidth);
  const topOf = element => element.getBoundingClientRect().top - zero;
  try {
    return ask([...mirror.children], lines, topOf);
  } finally {
    mirror.remove();
  }
}

// Where every logical line of a textarea starts, in the box's own scroll space.
function lineTops(area, text) {
  return measuredLines(area, text, (rows, lines, topOf) => rows.map(topOf));
}

// And where the top of the box's first row of text is drawn, in the coordinates
// of a layer that fills `host` — the gutter's column and the seat layer are both
// absolutely positioned inside `.bodywrap`, whose top is the box's BORDER box,
// while `lineTops` and `rowTops` answer from its padding box.
//
// One border-width apart, which sounds like nothing and is not: measured in
// Chrome against an independent overlay, every line number came out exactly
// 1.000px above the line it numbered, on every line, in a column of numbers
// whose whole job is to line up with something.
function textTop(area, host) {
  return area.getBoundingClientRect().top - host.getBoundingClientRect().top
    + (parseFloat(getComputedStyle(area).borderTopWidth) || 0);
}

// And where the carets at these indexes are drawn — the top of the visual ROW
// each one sits on, which is not the top of its logical line the moment that line
// wraps. A band on the first row of a paragraph somebody is typing the fourth row
// of is a band pointing at the wrong sentence.
//
// Every index in one pass over one mirror, because the loop this replaces built a
// mirror, filled it with a prefix of the whole document and laid it out once PER
// PERSON in the room — the only item in this plan that makes something already
// shipped cheaper.
function rowTops(area, text, indexes) {
  return measuredLines(area, text, (rows, lines, topOf) => {
    const mark = document.createElement('span');
    // A zero-width space, so the marker has a box on an empty line and so the
    // line it is on does not come out one character wider than the real one.
    mark.textContent = '\u200b';
    return indexes.map(index => {
      let line = 0;
      let opens = 0;
      // The line the index is IN, so an index at the very end of a line stays on
      // that line rather than jumping to the top of the next one.
      while (line < lines.length - 1 && index > opens + lines[line].length) {
        opens += lines[line].length + 1;
        line++;
      }
      const row = rows[line];
      row.textContent = lines[line].slice(0, Math.max(0, index - opens));
      row.append(mark);
      const top = topOf(mark);
      // Put the line back, or the second index measured is measured against a
      // document the first one truncated.
      row.textContent = lines[line] || '\u200b';
      return top;
    });
  });
}

// Ask 4: the numbers down the side of the box.
//
// LOGICAL lines, one number each, aligned to the first visual row of the line it
// numbers — which is what the note this is modelled on does, and what makes the
// number mean the same thing as the line number in a diff, a stack trace or a
// review comment. A count of visual rows would be a number that changes when you
// drag the width handle.
//
// The ceiling exists because the rebuild is a layout of the whole document and
// it happens on every keystroke. Measured in Chrome, mirror and numbers
// together: 0.8ms at 100 lines, 2.6 at 400, 6.5 at 1,000, 8 at 1,200, 15.6 at
// 2,000 and 25.3 at 4,000. A 60Hz frame is 16.7ms, so 2,000 already spends one
// on a fast machine and the ceiling is set at half of one instead — the longest
// document in this repository's own corpus is 124 lines, so a thousand is eight
// times anything anybody has written here and still leaves room for a machine
// three times slower than this one.
//
// Above it the gutter goes off and SAYS SO, in the bar above the box, with the
// count it went off for. This application has shipped three branches that
// decided not to act and said nothing about it, and a gutter that silently
// vanishes on a long document is the one somebody reports as "the line numbers
// are broken".
const GUTTER_MAX = 1000;

function attachGutter(surface, note) {
  // A surface that draws its own numbers is left to draw them. Not silence: the
  // numbers are there, drawn by the thing that owns the rows, and a second
  // column of them measured through a mirror of a box that is not on screen
  // would be the wrong numbers beside the right ones.
  if (surface.provides.gutter) return null;
  // The box, for the questions that are about a box: does it have a layout, how
  // far is it scrolled, which wrapper is it in. The DOCUMENT comes off the
  // surface, and so do the two measurements, which is why the mirror is not
  // reached for by name here any more.
  const area = surface.el;
  const wrap = area.closest('.bodywrap');
  if (!wrap) return;
  const gutter = document.createElement('div');
  gutter.className = 'gutter';
  // Furniture, and out of the accessibility tree: a screen reader reading four
  // hundred numbers before the document is worse than no gutter at all.
  gutter.setAttribute('aria-hidden', 'true');
  const rows = document.createElement('div');
  rows.className = 'gutterrows';
  gutter.append(rows);
  // After the box and not before it, which decides which one is painted on top:
  // both are positioned, so document order is the tie-break, and a gutter drawn
  // under the textarea is a gutter behind an opaque background.
  wrap.append(gutter);

  // The numbers move with the box, and that is a transform on one element rather
  // than a rebuild: scrolling changes where the lines are drawn and not where
  // they are. `textTop` is the border the column is anchored outside of and the
  // measurements are taken inside of; without it every number is one pixel high.
  const slide = () => {
    rows.style.transform =
      'translateY(' + (textTop(area, wrap) - area.scrollTop) + 'px)';
  };

  // Named for what it draws, and not `draw`. This block ships wherever
  // `_COMBOBOX` does — the table and the cycle page have no body editor at
  // all — and the table declares a top-level `draw` of its own — so a generic
  // name here is a name that reads as the
  // table's to anything looking at the page as text. It is nested and therefore
  // lexically safe, and the suite went red anyway: the test that greps out the
  // table's sort routine by name matched this one first, because it comes
  // earlier in the document. The same collision, arriving through the one door
  // that was open.
  let off = false;
  // The column that is currently applied, or `null` for none. Kept because
  // changing it changes where every line WRAPS — see the dispatch at the foot of
  // this function — and a change has to be told from a redraw at the same width.
  let column = null;
  function drawGutter() {
    // The same question `place` asks, and for the same reason: a box nothing is
    // drawing measures zero, and a mirror given a width of zero wraps the
    // document one character per row. Read mode is exactly that, and
    // `openproj:editing` is what brings the gutter back.
    if (!area.getClientRects().length) return;
    const count = surface.text().split('\n').length;
    if (count > GUTTER_MAX) {
      wrap.classList.remove('numbered');
      rows.replaceChildren();
      const said = 'Line numbers are off above ' + GUTTER_MAX.toLocaleString()
        + ' lines — this document has ' + count.toLocaleString() + '.';
      if (note) note.textContent = said;
      // Both channels, and each is doing a different job. The label beside the
      // box is the one that persists, and it is the one being relied on — but it
      // lives in `.bodybar`, which is `display: none` until the article is
      // editing, and a live region that is not displayed when its text is set is
      // one a screen reader may never read out. `announce` is the page's single
      // place for "something was refused and here is why" and it is always on the
      // page. Said once per crossing, not once per keystroke: a live region that
      // repeats itself on every input is one people turn off.
      if (!off) announce(said);
      off = true;
      moved(null);
      return;
    }
    if (note) note.textContent = '';
    off = false;
    // The column's width first, then the measurement: the width is the box's
    // left padding, the padding decides the content box, and the content box
    // decides where every line wraps. Measured before it is applied, the mirror
    // answers about a box one gutter wider than the one on the screen.
    const want = 'calc(' + String(count).length + 'ch + 1.1rem)';
    wrap.style.setProperty('--gutter', want);
    wrap.classList.add('numbered');
    rows.replaceChildren(...surface.lineCoords().map((top, at) => {
      const number = document.createElement('span');
      number.className = 'lineno';
      number.style.top = top + 'px';
      number.textContent = String(at + 1);
      return number;
    }));
    slide();
    moved(want);
  }

  // This column is the box's own `padding-left`, so switching it on — or growing
  // it from two digits to three, or taking it away again at the ceiling — narrows
  // or widens the content box and rewraps every line in the document. Anything
  // else drawn over the box is then on the wrong line, which is the exact defect
  // this stage exists to remove, arriving through the stage's own new feature:
  // measured in Chrome, turning the gutter on left the band for a caret below a
  // wrapping paragraph one whole 20.15px row above where it belonged.
  //
  // So the gutter says so, through the event every layer over this box already
  // listens to. Only on a real change, which is what stops it being a loop: this
  // function is one of the listeners, and the redraw a dispatch causes writes the
  // same column and dispatches nothing.
  function moved(now) {
    if (now === column) return;
    column = now;
    dispatchEvent(new Event('openproj:editing'));
  }

  // Coalesced, because one resize is a burst of events and each of these is a
  // layout of the whole document. A frame AND a timer, whichever arrives first:
  // `requestAnimationFrame` is the right clock for something about to be
  // painted, and it is also a clock that does not tick in a tab nobody is
  // looking at — the finding `announce` records — nor under the headless virtual
  // clock every pixel question in this repository is asked through, which would
  // make the gutter the one drawing here that no test can see.
  let frame = 0;
  let backstop = 0;
  function now() {
    cancelAnimationFrame(frame);
    clearTimeout(backstop);
    backstop = 0;
    drawGutter();
  }
  function later() {
    if (backstop) return;
    frame = requestAnimationFrame(now);
    backstop = setTimeout(now, 32);
  }

  area.addEventListener('scroll', slide);
  surface.onInput(later);
  addEventListener('resize', later);
  // Every view change, and the one that turns editing on: the box arrives, or
  // changes width by half a window, and the numbers are a function of its width.
  addEventListener('openproj:editing', later);
  // And the box changing shape without any of those, which is three things at
  // once: the width grip writes `--measure` and calls `place()` and dispatches
  // nothing; this column IS the box's left padding, so turning it on narrows the
  // content box and rewraps every line under it; and the box carries a
  // `resize: vertical` handle of its own. All three are the CONTENT box
  // changing, which is what a `ResizeObserver` observes by default, so one
  // observer answers all three rather than three events being remembered
  // separately. Measured before this: dragging the grip to 30rem left six of
  // nine numbers between 20.8 and 122.1px off their lines until the window was
  // resized. The redraw this observer causes can itself change the column's
  // width, which fires the observer once more and then settles, because the
  // second pass writes the same `--gutter` and changes no size.
  if (typeof ResizeObserver === 'function') new ResizeObserver(later).observe(area);
  // A mirror in a fallback face measures the fallback's line height, and every
  // number then lands on the wrong row on the one machine whose webfont has not
  // arrived yet.
  if (document.fonts) document.fonts.ready.then(later);
  drawGutter();
}

// Ask 5's control, and the two facts either side of it.
//
// The shape is read off the note in `design/hackmd-observed.md` rather than
// invented: a strip along the FOOT of the box, holding `Line 1, Columns 1 — 100
// Lines`, `Spaces: 4` and `Length: 1369`. The thing worth copying is what
// `Spaces: 4` IS — two words that state the current value and are themselves the
// click target. No dialog, no settings screen, no "preferences" anywhere: the
// value is legible without opening anything and one press changes it.
//
// What is deliberately not built from that strip, so it is not rediscovered as
// an omission: `Breaks` is a SERVER setting here — `_MD` is `MarkdownIt(
// "commonmark", ...)` and CommonMark makes a single newline a space — and
// flipping it would reflow every document already in the plan repository without
// changing a character of any of them. It is a stated unknown in the plan
// pending a grep of the migrated corpus, not a switch. Spellcheck and an editor
// theme are the other two, and both are refused rather than postponed: the
// browser's own spellcheck already works in this box, and a pane that themes
// itself independently of the page is a colour with its only definition inside a
// block half the readers never match.
//
// The bar is built rather than written into the template, for the same reason
// the toolbar is: one block builds the strip wherever the markup mounts it, so
// the row of spans has one author and no hand-written copy to fall behind. A page that wants
// something of its own in the middle of the strip — the draft interval, on the
// one page that has a draft — puts it in the markup and this wraps it, which is
// why the two ends are `prepend` and `append` rather than `replaceChildren`.
const MAX_BODY = {{ max_body_bytes|tojson }};

// A status-bar picker. `label: value`, cycling on click, announced when it
// moves — because the only thing on screen that changed is two characters in an
// 11px strip, which is not a change a person who pressed a button can see.
function statusPick(button, label, offered, chosen, chose) {
  const draw = () => {
    button.textContent = `${label}: ${chosen}`;
    // What pressing it will do, in the words of what it will become. A picker
    // that says only what it IS leaves a person to press it to find out.
    const next = offered[(offered.indexOf(chosen) + 1) % offered.length];
    button.title = `${label}: ${chosen} — press for ${next}`;
  };
  button.type = 'button';
  button.classList.add('stat', 'pick');
  button.onclick = () => {
    chosen = offered[(offered.indexOf(chosen) + 1) % offered.length];
    draw();
    chose(chosen);
  };
  draw();
  return button;
}

function attachStatus(surface, bar) {
  if (!bar) return null;
  const where = document.createElement('span');
  where.className = 'stat';
  const spaces = statusPick(
    document.createElement('button'), 'Spaces', INDENT_WIDTHS, EDITOR.indent,
    width => {
      setIndentWidth(width);
      // And the surface, if it keeps its own copy. `setIndentWidth` moves the
      // page's `INDENT`, which is what `indentLines` types into a textarea; the
      // second editor answers Tab itself and was told its width once, when it
      // was built. Without this line the announcement below is false until a
      // reload on the surface most people are on.
      if (surface.setIndent) surface.setIndent(width);
      rememberEditor({indent: width});
      // **Nothing is announced, and that is jcanton's call rather than an
      // omission.** This used to say "Tab now types N spaces. Nothing already
      // written was changed." — the second sentence because a person pressing
      // something called "Spaces" on a document full of tabs is entitled to
      // think the document changed, and it does not. Asked for its removal on
      // 2026-09-17, "it's not necessary", on the same day the picker started
      // taking effect without a reload: the control's own label says the width,
      // the next Tab now demonstrates it immediately, and a banner across the
      // top of the page for two characters in a status strip is the wallpaper
      // this repository keeps taking down.
    });
  const size = document.createElement('span');
  size.className = 'stat';
  bar.prepend(where, spaces);
  bar.append(size);

  // Ask 6, where the note this is modelled on puts it: a keymap glyph in the
  // strip along the foot of the box, beside the indent width and the length.
  //
  // Only on a surface that HAS keymaps, and that is an absence rather than a
  // silence: a `<textarea>`'s keymap is the browser's, there is no second one to
  // offer, and a picker offering a choice it cannot make is worse than no
  // picker. What that used to cost was that the second editor was reachable only
  // by typing a parameter nothing on the page mentioned; it is the switch beside
  // the three view segments now, so the way to a keymap is on the page as well.
  if (surface.setKeymap) {
    const keymap = document.createElement('button');
    // Named so a phone can take it away — see `.statusbar .keymap`.
    keymap.classList.add('keymap');
    bar.append(statusPick(
      keymap, 'Keymap', surface.keymaps, EDITOR.keymap,
      // Nothing announced. The sentence that was here explained what vim mode
      // takes — Escape, Tab, every printable key in NORMAL mode — to somebody who
      // had just switched to vim mode on purpose. jcanton, 2026-08-21: "we don't
      // need [it], can be completely removed". The control itself says which
      // keymap is on.
      name => {
        surface.setKeymap(name);
        setKeySurface(name);
        rememberEditor({keymap: name});
      }));
  }

  const bytes = new TextEncoder();
  // Said once per crossing rather than once per keystroke, the way the gutter's
  // ceiling is: a live region that repeats itself on every character is one
  // people turn off.
  let wasOver = false;

  function refresh() {
    const text = surface.text();
    const {from: at, to: ends} = surface.caret();
    // Counted rather than split: `text.slice(0, at).split('\n')` allocates every
    // line above the caret, and this runs on every keystroke of a document that
    // may be four hundred lines long.
    let line = 1;
    for (let i = text.indexOf('\n'); i !== -1 && i < at; i = text.indexOf('\n', i + 1)) line++;
    const opens = text.lastIndexOf('\n', at - 1) + 1;
    // Code points and not code units, and only over the current line so the cost
    // is the line rather than the document: a caret after an emoji is in column
    // 2, and reporting 3 is the same class of wrongness as a splice that cuts a
    // surrogate pair in half.
    const column = [...text.slice(opens, at)].length + 1;
    const lines = text.split('\n').length;
    const chosen = ends - at;
    // Singular at one, which is a departure from the shot and a deliberate one.
    // HackMD's own strip reads `Line 1, Columns 1 — 100 Lines` — plural on the
    // column whatever the number — and this bar already spells `Column` singular
    // because copying a typo is not what "build the toolbar in the screenshot"
    // asked for. Having done that once, `1 Lines` is the same mistake left in:
    // an empty document is the FIRST thing anybody sees on /new, and it opened
    // reading `Line 1, Column 1 — 1 Lines`.
    where.textContent = `Line ${line}, Column ${column}`
      + (chosen ? ` — ${chosen.toLocaleString()} selected` : '')
      + ` — ${lines.toLocaleString()} Line${lines === 1 ? '' : 's'}`;

    // The count is UTF-16 code units, which is what the editor this is modelled
    // on counts too, and it is NOT what the ceiling is in. The ceiling is UTF-8
    // bytes, so the two are said separately rather than one being passed off as
    // the other — and the byte figure appears only when the document is close
    // enough to the ceiling for it to be news.
    //
    // Encoded only when it could possibly be over: UTF-8 is at most three bytes
    // per UTF-16 code unit, so a shorter document cannot be, and this is a scan
    // of the whole body on every keystroke.
    const near = text.length * 3 >= MAX_BODY * 0.9 ? bytes.encode(text).length : 0;
    const over = near > MAX_BODY;
    size.textContent = `Length: ${text.length.toLocaleString()}`
      + (near >= MAX_BODY * 0.9
         ? ` — ${near.toLocaleString()} of ${MAX_BODY.toLocaleString()} bytes`
         : '')
      + (over ? ', too long to save' : '');
    size.classList.toggle('over', over);
    // Before Save is pressed and not after it. The server answers a body over
    // this with a refusal, which is correct and is also the worst moment to find
    // out: the writing is done, the tab is about to be closed, and the only copy
    // is in a box.
    if (over && !wasOver) {
      announce(`This document is ${near.toLocaleString()} bytes and cannot be saved above `
               + `${MAX_BODY.toLocaleString()}.`);
    }
    wasOver = over;
  }

  // The same events the seat layer's `sit` uses, for the same reason: a caret
  // moves on a keystroke, on a click and on a selection, and none of those is an
  // `input`. `openproj:editing` is the box arriving, changing width, or being
  // written into by somebody else in the room — all three change what this says
  // and none of them fires anything else here.
  // Exactly the five events this used to name one at a time: the surface's
  // `onCaret` IS that list, and it is one list now rather than two copies of it
  // in two functions that both wanted "the caret may have moved".
  surface.onCaret(refresh);
  addEventListener('openproj:editing', refresh);
  refresh();
  return {refresh};
}

function attachEditing(surface, bar, templates) {
  const area = surface.el;
  // The two history buttons, so their disabled state can be kept honest. Empty
  // on a bar that was never drawn, which is what makes `syncHistory` a no-op on
  // the table and the cycle page, which inline this block and have no editor. Named rather than
  // called `history`, which is a global this page has no business shadowing.
  const historyButtons = [];
  if (bar) {
    for (const mark of FORMATS) {
      // Before the rule and not after it: the template button is a group of one,
      // and a page with nothing to offer that skipped it below the rule would
      // draw two rules side by side with no button between them.
      if (mark.template && !templates?.length) continue;
      if (mark.group) {
        // A rule and not a gap. Three groups of adjacent buttons say "these do
        // the same kind of thing" only if the boundary is visible; spacing
        // alone reads as a toolbar that wrapped.
        const rule = document.createElement('span');
        rule.className = 'sep';
        rule.setAttribute('aria-hidden', 'true');
        bar.append(rule);
      }
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'mark';
      button.textContent = mark.label;
      button.title = mark.title;
      if (mark.id) button.dataset.keys = mark.id;
      if (mark.style) button.setAttribute('style', mark.style);
      // mousedown, not click: click runs after the textarea has lost focus and
      // with it the selection the mark is supposed to apply to.
      //
      // The image button is the exception and has to be a click: a file picker
      // opens only on a real user gesture, and `preventDefault` on mousedown
      // takes the activation away from the `.click()` that opens it. It has no
      // selection to protect, so nothing is lost by waiting.
      //
      // Three shapes, then: history, which moves a stack; the upload, which
      // opens a dialog; and a mark, which writes markdown.
      if (mark.history) {
        // A drawing and no letters, so the name is said twice: `aria-label` for
        // a reader who cannot see it, `title` for one who can and cannot tell
        // what it is. The draft row's check and cross do the same.
        button.classList.add('hist');
        button.innerHTML = HISTORY_ART[mark.history];
        button.setAttribute('aria-label', mark.label);
        historyButtons.push([button, mark.history]);
        // mousedown so the box keeps the focus and the caret, and a keyboard
        // click beside it: Enter and Space produce no mousedown at all, and
        // thirteen of fourteen buttons on this bar were once mouse-only.
        button.onmousedown = event => { event.preventDefault(); step(mark.history); };
        button.onclick = event => { if (event.detail === 0) step(mark.history); };
      } else if (mark.template) {
        // A menu of the plan's templates. Named by class for the reason the
        // drawings button below gives: it writes nothing when PRESSED, only
        // when something in its menu is chosen, and the sweep that asserts
        // every `.mark` writes markdown has to be able to tell it apart.
        //
        // `templates` is a PARAMETER for the reason the old `creating` flag in
        // this slot was one: the list is each page's own constant, declared in
        // a different `<script>` from this one, and the table and cycle pages
        // inline this block with no such name at all.
        button.classList.add('tpl');
        button.id = 'template';
        button.innerHTML = TEMPLATE_ART;
        button.setAttribute('aria-label', mark.label);
        attachTemplates(surface, button, templates);
      } else if (mark.draw) {
        // The one button in this bar that neither writes markdown nor moves a
        // stack: it opens the drawings menu, and `attachDrawing` — which runs
        // AFTER this function, on both pages that call the pair — is what wires
        // the press. Nothing is bound here.
        //
        // Named by CLASS, like `upload` beside it and for the reason written
        // there: `test_the_toolbar_and_the_keymap_do_not_cancel_each_other`
        // drives every `.mark` in this bar and asserts each one writes
        // markdown, so a button that writes none has to be tellable from the
        // ones that do by something other than the words on it.
        //
        // **On the create form too**, since 2026-10-09 — jcanton: the create
        // page "is missing the drawings button". It was withheld there on the
        // grounds that nothing was stored yet for a drawing to belong to, and
        // that was never what a drawing needs: `POST /api/drawing` mints the
        // drawing its own id and commits `drawings/<id>.png` without asking
        // which record will cite it, exactly as the Image button beside it
        // commits `assets/…` from the same form and always has. A form abandoned
        // after drawing leaves a PNG nothing cites, which is what an abandoned
        // upload has always left.
        button.classList.add('draw');
        button.id = 'drawing';
        button.innerHTML = DRAW_ART;
        button.setAttribute('aria-label', mark.title);
      } else if (mark.upload) {
        // Named as what it IS, beside `hist`, and not left to be told apart by
        // its copy. `test_the_toolbar_and_the_keymap_do_not_cancel_each_other`
        // drives every button in this bar and asserts each writes markdown; it
        // skipped this one — which opens a file dialog and writes nothing — by
        // matching `button.title === 'Image'`, so the day the title grew the
        // size hint the test drove a file picker and reported the button inert.
        // A control identified by its human-facing words is a control that
        // changes identity when somebody improves the words.
        button.classList.add('upload');
        button.onclick = () => area.dispatchEvent(new Event('openproj:pick-image'));
      } else {
        // What a press does: the mark, or for the Table button the question of
        // whether the caret is in a table first (`tablePress` in `tables.py`).
        const press = mark.table
          ? tablePress(surface, button, mark) : () => applyMark(surface, mark);
        button.onmousedown = event => { event.preventDefault(); press(); };
        // And the keyboard, which `onmousedown` alone left out: Enter and Space
        // on a focused button produce a click and no mousedown at all, so every
        // mark in this bar was a focus stop that did nothing. `detail === 0` is
        // how a click synthesised from a key is told from one a pointer made, so
        // a mouse press still applies the mark exactly once.
        button.onclick = event => { if (event.detail === 0) press(); };
      }
      bar.append(button);
    }
    // Vim exists only on a surface that can change keymap; a textarea's is the browser's
    setKeySurface(surface.setKeymap ? EDITOR.keymap : 'default');
  }

  // One press of undo or redo, sent to whichever history owns the document now.
  function step(what) {
    historyOf(surface).step(what);
    // The step may fire nothing this page hears: `execCommand('undo')` does fire
    // an `input`, but `Y.UndoManager.undo()` reaches the box through `reflect()`
    // inside `apply`, which deliberately fires none.
    syncHistory();
  }

  // **Disabled-ness has to be honest.** A control that looks pressable and does
  // nothing is worse than no control, and this bar has the conditions to produce
  // one: the native stack answers `queryCommandEnabled` truthfully only until
  // something assigns `.value`, and which history owns the document changes
  // under the toolbar when a room binds or drops. `disabled` and not a class —
  // it is the one state a screen reader, a pointer and the stylesheet all agree
  // about already.
  function syncHistory() {
    if (!historyButtons.length) return;
    const owner = historyOf(surface);
    for (const [button, what] of historyButtons) button.disabled = !owner.can(what);
  }
  // Every moment the answer can change and no more. `onCaret` is the five events
  // a person's hands produce, and each is a moment when the box is the browser's
  // editing host — the only moment `queryCommandEnabled` is answering about THIS
  // box rather than about whatever was focused last. `openproj:editing` is the
  // box arriving or somebody else writing into it; `openproj:history` is the
  // room binding, dropping, or its stack moving.
  surface.onCaret(syncHistory);
  addEventListener('openproj:editing', syncHistory);
  addEventListener('openproj:history', syncHistory);
  syncHistory();

  // Armed by Escape, spent by the next Tab, and cleared by typing — which is
  // what `input` is for rather than a second keydown branch: the Shift in
  // Shift-Tab is itself a keydown, so disarming on any key would have taken the
  // hatch away from the gesture for leaving backwards.
  let leaving = false;
  surface.onInput(() => { leaving = false; });
  // Capture, because on Ace the bubbling listener below never sees Tab: Ace's
  // own indent command stops it on the hidden textarea first, so the hatch said
  // "Press Tab to leave" and Tab indented. Stopped here before Ace sees it, and
  // not prevented, so the browser moves focus.
  area.addEventListener('keydown', event => {
    if (!leaving || event.key !== 'Tab' || event.metaKey || event.ctrlKey || event.altKey) return;
    leaving = false;
    event.stopPropagation();
  }, true);

  area.addEventListener('keydown', event => {
    // **A `defaultPrevented` guard was written here and then measured away.**
    // The plan promised one, in those words, as how a keymap would claim a key
    // ahead of the three claimants below. It is not needed and it would encode
    // nothing: Ace's `stopEvent` does `stopPropagation` as well as
    // `preventDefault`, so a key its command table handled never reaches this
    // listener at all. Measured in Chrome on the second surface, with a listener
    // beside this one: Tab arrives at Ace's input and does NOT reach here — one
    // indent, Ace's, at its own tab width — while Escape and Cmd+S both do,
    // unprevented, so leaving the full-page view and saving still work. A guard
    // whose condition is never true is a guard nobody can test, and the last
    // thing this handler needs is a line that looks like arbitration and is not.
    if (event.key === 'Escape') {
      // Escape has three claimants, and this is where they are arbitrated. In
      // order of who gets it and why:
      //
      // 1. **The page, while there is something to come back out of.** On the
      //    pages with a full-page view, Escape leaves it — and on a record page
      //    the place it leaves TO is the sessionless read page, so the session
      //    ends with it. It goes first because it is what a person pressing
      //    Escape in a screen-filling editor means, because the change is
      //    visible the instant it happens, and because one click puts it back.
      //    Announced by nothing, because the whole screen answering is the
      //    answer.
      // 2. **The Tab hatch.** Tab indents here, which takes away the only way
      //    out of the box for somebody with no pointer. Escape gives it back for
      //    one press, and says so: an escape hatch nobody is told about is not
      //    one, and swallowing Tab in silence is the version of this feature
      //    that traps people.
      // 3. **Discarding writing: never.** The session Escape ends keeps the
      //    text in the surface and the draft in its store; putting fields back
      //    is Reset, a button with a name, because a key that discards writing
      //    is a key somebody presses by mistake once.
      //
      // The seam is an event on the element, the way the image button's is: this
      // block is shared by every `_COMBOBOX` page and only the record page
      // and the create form have a view to leave.
      // Where nothing listens, nothing is cancelled and the hatch opens straight
      // away. Vim, if it is ever bought, claims Escape ahead of all three while
      // it is in insert mode, and the same `cancelable` answer is how it says so.
      if (!area.dispatchEvent(new Event('openproj:escaped', {cancelable: true}))) return;
      leaving = true;
      announce('Press Tab to leave the document, or carry on typing to stay in it');
      return;
    }
    if (event.key === 'Tab' && !event.metaKey && !event.ctrlKey && !event.altKey) {
      // Spent, and the browser moves focus the way it does everywhere else.
      if (leaving) { leaving = false; return; }
      event.preventDefault();
      indentLines(surface, event.shiftKey);
      return;
    }
    if (event.metaKey || event.ctrlKey) {
      const mark = FORMATS.find(
        m => m.key === event.key.toLowerCase() && !!m.shift === event.shiftKey
      );
      if (mark && !event.altKey) {
        // ⌘Z and ⌘⇧Z are the browser's before they are this page's, and the
        // page takes them only where the browser's own has been destroyed —
        // `keyed` says which. False on a textarea with no room, and that is not
        // laziness: the native binding restores the SELECTION the edit was made
        // with and `execCommand('undo')` does not. False on Ace, whose command
        // table took the key before this listener saw it. True in a live room.
        if (mark.history) {
          const owner = historyOf(surface);
          if (!owner.keyed) return;
          event.preventDefault();
          step(mark.history);
          return;
        }
        event.preventDefault();
        applyMark(surface, mark);
      }
      return;
    }
    if (event.key !== 'Enter' || event.shiftKey) return;
    // Enter continues a list, which is the one thing everybody misses from
    // HackMD within a minute. An empty item ends the list instead of making
    // another empty one, which is how every editor that does this behaves.
    const [from] = lineRange(surface);
    const caret = surface.caret();
    const line = surface.text().slice(from, caret.from);
    const parts = LIST_ITEM.exec(line);
    if (!parts) return;
    event.preventDefault();
    const [, indent, bullet, gap, box, text] = parts;
    if (!text.trim()) {
      surface.splice(from, caret.to, '');
      return;
    }
    const next = /^\d+\./.test(bullet)
      ? `${parseInt(bullet, 10) + 1}.`
      : bullet;
    surface.splice(caret.from, caret.to, `\n${indent}${next}${gap}${box ? '[ ] ' : ''}`);
  });
}

// Two things a paste is nearly always the beginning of retyping by hand: a URL
// dropped over the words it should link, and a block of cells copied out of a
// spreadsheet. Both come back as markdown here, and both go in through
// `replaceRange`, so one ctrl-Z gives back exactly what was on the clipboard —
// which is the whole of the argument for doing this at all rather than leaving
// it to a person.
//
// An allowlist, and a narrow one, for the same reason `_image` is one: `http`
// and `https`, no whitespace, and only over a selection. A URL pasted with
// nothing selected is somebody pasting a URL, and `[](url)` there would be the
// editor guessing at what they meant.
const URL_ONLY = /^https?:\/\/\S+$/;

function pastedAs(surface, text) {
  if (!text) return null;
  const {from: start, to: end} = surface.caret();
  const chosen = surface.text().slice(start, end);
  const one = text.trim();
  if (chosen && URL_ONLY.test(one)) return `[${chosen}](${one})`;
  const rows = text.replace(/\n$/, '').split('\n').map(row => row.split('\t'));
  // Two rows and two columns, every row the same width. Anything less is a line
  // that happens to contain a tab, and a line is what it has to paste as: a
  // paste that quietly becomes something else is worse than no help at all.
  if (rows.length < 2 || rows[0].length < 2) return null;
  if (!rows.every(row => row.length === rows[0].length)) return null;
  // A cell's own pipe would end the cell. Escaped rather than dropped, because
  // the numbers people paste here are measurements and one of them is a range.
  const line = cells =>
    '| ' + cells.map(cell => cell.trim().replace(/\|/g, '\\|')).join(' | ') + ' |';
  const table = [line(rows[0]), line(rows[0].map(() => '---')), ...rows.slice(1).map(line)]
    .join('\n');
  const [lead, tail] = blockPadding(surface.text().slice(0, start), surface.text().slice(end));
  return lead + table + tail;
}

// Paste or drop an image and it goes into the plan repository, content-addressed,
// and the markdown that names it is inserted where the cursor is. The path is
// written repository-relative so the same text reads correctly in git, on GitHub
// and here — only the prefix in front of it differs.
function attachUploads(surface, status) {
  const area = surface.el;
  // At the caret, which the splice has to be told rather than left to infer —
  // that explicitness is the whole point of the boundary. See `textareaSurface`.
  const insert = markdown => {
    const {from, to} = surface.caret();
    surface.splice(from, to, markdown);
  };

  async function send(file) {
    if (!file) return;
    // The branch that decides not to act, saying so. `accept="image/*"` filters
    // the dialog and does not bind it — macOS Chrome's format popup still offers
    // All Files — so somebody who presses Image, picks a PDF and comes back used
    // to get no status text, no announcement and no change. "Nothing happened"
    // is a plausible outcome of a paste; it is not a plausible outcome of
    // pressing a button called Image.
    if (!file.type.startsWith('image/')) {
      status.textContent = `${file.name || 'that file'} is not an image`;
      announce(status.textContent);
      return;
    }
    const offline = OUTBOX.needs(`Uploading ${file.name || 'an image'}`);
    if (offline) {
      status.textContent = offline;
      announce(offline);
      return;
    }
    status.textContent = `uploading ${file.name || 'image'}…`;
    // A placeholder first, so a slow upload does not look like nothing happened
    // and the text cannot be typed over the spot it is going to land in.
    const token = `![uploading ${file.name || 'image'}…]()`;
    insert(token);
    // An upload is a commit like any other, so the shell's banner is told before
    // it starts and told its sha afterwards. Without this the server announced
    // the paste to every tab including this one, and "The plan changed." landed
    // over your own image with nothing left to take it away again.
    dispatchEvent(new Event('openproj:writing'));
    let committed = null;
    try {
      const response = await fetch('/api/asset', {
        method: 'POST', headers: {'content-type': file.type}, body: file,
      });
      const answer = await answerOf(response);
      // Only a fresh upload made a commit. Claiming the sha of one that was
      // already in the plan would swallow a banner about somebody else's write.
      if (response.ok && answer.fresh) committed = answer.commit;
      const alt = (file.name || 'image').replace(/\.[^.]+$/, '').replace(/[\[\]]/g, '');
      const at = surface.text().indexOf(token);
      // The placeholder is not there any more. It was undone, or typed over, or
      // the whole document was replaced by a restored draft while the upload was
      // in the air — all of which take longer than they sound over a phone
      // connection. This used to be `if (at >= 0) { … }` with nothing else: the
      // blob was committed, nothing was inserted, and the bar said "uploaded"
      // over a document with no image in it. The commit is the server's and
      // cannot be taken back from here, so the honest answer is to say the file
      // is in the plan and hand over the line that reaches it.
      if (at < 0) {
        status.textContent = response.ok
          ? `${answer.path} is in the plan, but the line that pointed at it is gone — `
            + `type ![${alt}](${answer.path}) where you want it`
          : (answer.detail || 'that upload was refused');
        announce(status.textContent);
        return;
      }
      surface.splice(at, at + token.length, response.ok ? `![${alt}](${answer.path})` : '');
      // **And how to size it, said at the moment somebody has one to size.**
      // jcanton, 2026-08-25: "what was the syntax to change figure width? can we
      // teach it with the image button?" — he wrote the feature's brief and
      // could not remember its spelling a day later, which is the whole case
      // against a syntax that lives only in a hint under a box nobody reads
      // twice.
      //
      // Said rather than INSERTED. Writing `{width=60}` into the document would
      // put a size on every figure whether or not anybody wanted one, and a
      // default nobody chose is the thing they then have to find and delete. The
      // line is where the reader is already looking: it is the same status
      // element that just told them the upload landed.
      status.textContent = response.ok
        ? (answer.fresh ? `${answer.path} uploaded` : `${answer.path} — already in the plan`)
          + ' · size it with {width=60} — a bare number is per cent'
        : (answer.detail || 'that upload was refused');
    } catch (error) {
      // The connection went while the request was in the air: wifi dropped, the
      // laptop slept, the tab was offline before the press. This was `try` and
      // `finally` with no `catch`, so the rejection escaped as an unhandled one
      // and what a person was left looking at was the placeholder sitting in
      // their document for ever with `uploading diagram.png…` under it — a
      // sentence that says the thing is still happening, about a thing that
      // stopped.
      //
      // The token goes back out through the surface and not by assignment, so
      // one Ctrl+Z is still one step; and the sentence names the file, because
      // a paste of three images that half fails is otherwise unreadable.
      const at = surface.text().indexOf(token);
      if (at >= 0) surface.splice(at, at + token.length, '');
      status.textContent =
        `${file.name || 'that image'} was not uploaded — ${error.message}`;
      announce(status.textContent);
    } finally {
      dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
    }
  }

  // The toolbar's image button, wired without either function reaching into the
  // other. `attachEditing` builds the bar and `attachUploads` owns the upload,
  // and every page attaches them in two lines that know nothing of each other;
  // an event on the element they both already hold is the seam. A page with a
  // toolbar and no uploader would draw a button that does nothing, and there is
  // no such page — all four call both.
  area.addEventListener('openproj:pick-image', () => {
    const picker = document.createElement('input');
    picker.type = 'file';
    picker.accept = 'image/*';
    picker.multiple = true;
    picker.onchange = () => [...picker.files].forEach(send);
    picker.click();
  });

  area.addEventListener('paste', event => {
    const files = [...(event.clipboardData?.files || [])];
    if (files.length) {
      event.preventDefault();
      files.forEach(send);
      return;
    }
    const made = pastedAs(surface, event.clipboardData?.getData('text/plain') || '');
    // `null` and not `''`: everything this does not recognise is left to the
    // browser, which pastes it as the text it is.
    if (made === null) return;
    event.preventDefault();
    const {from, to} = surface.caret();
    surface.splice(from, to, made);
  });
  area.addEventListener('dragover', event => {
    event.preventDefault();
    area.classList.add('dropping');
  });
  area.addEventListener('dragleave', () => area.classList.remove('dropping'));
  area.addEventListener('drop', event => {
    event.preventDefault();
    area.classList.remove('dropping');
    [...(event.dataTransfer?.files || [])].forEach(send);
  });
}

// The drawings this body embeds, in the order it embeds them, each with the
// span of source that names it. A span, taken from the match itself, and not
// a search for the id performed afterward: two embeds of one id are ONE row —
// deduped keeping the first occurrence — but the row's span still has to be
// THAT occurrence's, not whichever one a later `indexOf(id)` happened to
// find, because this file's ids, unlike a placeholder token, can legitimately
// repeat. That is the mistake `attachUploads`'s own `indexOf`, above, does
// not make, because it only ever has one placeholder to find.
const DRAWING_SRC =
  /!\[([^\]]*)\]\((drawings\/(draw-[0-9a-f]{6})\.png)\)/g;

function drawingsIn(text) {
  const found = [], seen = new Set();
  for (const m of text.matchAll(DRAWING_SRC)) {
    if (seen.has(m[3])) continue;
    seen.add(m[3]);
    found.push({id: m[3], path: m[2], alt: m[1], from: m.index, to: m.index + m[0].length});
  }
  return found;
}

// Fetched on the first press of the drawing button and cached for the rest of
// the tab's life — never carried on the page the way Ace is, because 594 KB is
// a keymap and 5.5 MB is a whole second application that most readers who open
// a record will never press the button for. A second press costs nothing: the
// bundle cannot change while this tab has been open.
let EXCALIDRAW = null;

async function excalidraw(status) {
  if (EXCALIDRAW) return EXCALIDRAW;
  // Said here and not left silent: 5.5 MB over even a fast connection is
  // seconds, and a button that stalls with nothing on screen reads as broken
  // rather than as working.
  status.textContent = 'loading the drawing editor…';
  // `fetch` rejects outright on a dropped connection or an aborted request,
  // and neither of those is caught here — the caller wraps this call and
  // tears the popup down with a sentence, the same treatment the other three
  // fetches in `openDrawing` give a failure. A non-2xx response, though, does
  // NOT reject: `.text()` on a 404 or 500 resolves with whatever body the
  // server sent, which this function would otherwise inject as a script — so
  // `response.ok` is checked here, explicitly, rather than left to surface as
  // whatever `eval`ing an error page happens to do.
  const response = await fetch('/static/excalidraw.js');
  if (!response.ok) throw new Error(`the bundle answered ${response.status}`);
  const source = await response.text();
  // An inline script, and not `<script src>`: the policy's `script-src
  // 'unsafe-inline'` allows a script whose BODY is written in rather than
  // fetched, and grants no `'self'` that a `src` pointing at the same file
  // could be refused or allowed by — a `src` attribute here is refused
  // outright. The fetch that read the bundle's text a line up is
  // `connect-src 'self'`, which the policy does grant, so fetch-and-inject is
  // the one door that opens.
  const tag = document.createElement('script');
  tag.textContent = source;
  // The marker `tests/test_editor.py`'s widened script probe looks for: the
  // one inline script this page ever injects at runtime, named so a future
  // one the probe was not written for reads as new rather than as this one.
  tag.dataset.injectedBundle = 'excalidraw';
  document.head.appendChild(tag);
  EXCALIDRAW = window.ExcalidrawLib;
  return EXCALIDRAW;
}

// Mirrors `MAX_ASSET_BYTES` at web.py:612, and cannot import it: `web.py`
// imports `render`, so the reverse import would be a cycle. A second literal
// held together by a test rather than a shared source, the same trade
// `NO_VALUE` above makes against `index.NO_VALUE` in Python. Checked before
// the POST, so a drawing over the ceiling is answered with a sentence and the
// strokes still in the popup, rather than by a 413 that arrives after the
// bytes — and the work — are already on their way to the server.
const MAX_DRAWING_BYTES = 2 * 1024 * 1024;

// The popup's chrome: a header carrying Save and Close, and the stage
// Excalidraw mounts into. Built once per open rather than templated on the
// page, because it exists for a few minutes of one person's session and
// every other page that never touches a drawing should not carry its markup.
function drawPopup(label) {
  const overlay = document.createElement('div');
  overlay.className = 'drawpopup';
  overlay.setAttribute('role', 'dialog');
  overlay.setAttribute('aria-modal', 'true');
  overlay.setAttribute('aria-label', label);
  const box = document.createElement('div');
  box.className = 'drawbox';
  const head = document.createElement('div');
  head.className = 'drawhead';
  // **Full page, and not the Fullscreen API.** jcanton, 2026-08-26: "can we
  // have a fullscreen toggle button to make the draw window full screen? or
  // maybe full page size instead of full screen, so we don't have the browser
  // going to a different space on mac. whatever is easier". Full page is both
  // the one he preferred and the easier one — `.drawpopup` is already
  // `position: fixed; inset: 0`, so the whole viewport is covered and the only
  // thing between the drawing and the edges is `.drawbox`'s own
  // `min(96vw, 1100px)` cap. The toggle takes the cap off. Nothing here calls
  // `requestFullscreen`, so nothing moves the window to another macOS Space and
  // there is no `fullscreenchange` state to keep this button honest against.
  //
  // Two icons and no words, on the left of the bar: "maybe in the [save][close]
  // bar on top of the draw area but on the left side and with two
  // expand/contract icons instead of text". `sized` below swaps the drawing and
  // the name together.
  //
  // **Not `aria-pressed`.** A toggle button in the ARIA sense keeps ONE label
  // and reports its state separately, which is right when the label is a noun
  // the state qualifies. Here the icon is the whole control and it names the
  // ACTION — brackets pointing out mean "take the whole page", pointing in mean
  // "give it back" — so the accessible name has to say the same thing the
  // drawing does, and a `aria-pressed` beside a name that already changed would
  // be the state announced twice and disagreeing with itself. Two alternating
  // actions, said once each.
  const bigger = document.createElement('button');
  bigger.type = 'button';
  bigger.id = 'draw-size';
  bigger.className = 'grow';
  // What the last press of Save came to, said inside the popup. `#state` is
  // where every sentence of `openDrawing`'s goes and where a screen reader
  // hears it, and it is in the commit bar UNDER the overlay — invisible at full
  // page and dimmed behind the backdrop at the smaller size. That cost nothing
  // while a successful save closed the popup and uncovered it; with Save
  // leaving the drawing open, the confirmation has to be where the person is
  // looking. No `role` of its own: `#state` already announces the same
  // sentence, and two live regions would say it twice.
  const said = document.createElement('span');
  said.id = 'draw-said';
  said.className = 'said';
  const save = document.createElement('button');
  save.type = 'button';
  save.id = 'draw-save';
  save.textContent = 'Save';
  // Disabled until Excalidraw actually mounts: `save.onclick` reaches into
  // `api`, which is `null` for as long as the bundle is still loading, and a
  // press in that window would throw rather than do nothing.
  save.disabled = true;
  const close = document.createElement('button');
  close.type = 'button';
  close.id = 'draw-close';
  close.textContent = 'Close';
  // First in the bar, and `.drawhead .grow`'s `margin-right: auto` is what puts
  // it against the left edge while Save and Close stay against the right — the
  // bar is `justify-content: flex-end`, so a plain `order` would have moved all
  // three. Apart from the two that END the session, because this one only
  // changes how much room they have.
  head.append(bigger, said, save, close);
  // The question a close attempt over unsaved strokes raises, in place of
  // Save and Close rather than beside them — built once, here, so it exists
  // before there is ever anything to ask about. See `openDrawing`'s own
  // comment for why this is an in-page question and not `confirm()`; the
  // shape — a sentence, then the two answers — matches `detail.py`'s delete
  // flow (`detail.py:1941-1962`) on purpose.
  const ask = document.createElement('div');
  ask.className = 'drawask';
  ask.hidden = true;
  const why = document.createElement('span');
  why.className = 'asking';
  why.textContent = 'This drawing has unsaved strokes. Closing throws them away.';
  const keep = document.createElement('button');
  keep.type = 'button';
  keep.className = 'keep';
  keep.textContent = 'Keep drawing';
  const discard = document.createElement('button');
  discard.type = 'button';
  discard.className = 'discard';
  discard.textContent = 'Discard';
  ask.append(why, keep, discard);
  head.append(ask);
  const stage = document.createElement('div');
  stage.className = 'drawstage';
  box.append(head, stage);
  overlay.append(box);
  return {overlay, box, stage, head, bigger, said, save, close, ask, keep, discard};
}

// One popup at a time. Nothing stops a second `openproj:draw` firing while the
// first is still on screen — the menu is still reachable behind it — and two
// Excalidraw roots stacked on one page is not a state worth reaching just to
// find out what it does.
let DRAWING_OPEN = false;

// Mounts the popup for `entry` — a row from `drawingsIn`, or `null` for
// "+ drawing" — and owns its whole lifecycle: load, fetch, mount, save, close.
// **Said once.** Every sentence below used to be written to `status` and then
// passed to `announce` as well, which is what `attachUploads` above still does
// and is right for it: its strip is `#upload`, and `announce` writes to
// `#state`, so the two are different cells and the second is the one a screen
// reader is listening to.
//
// This function's `status` IS `#state` now (see `detail.py`'s `attachDrawing`
// call for why it moved), and it carries `role="status"`, so assigning its
// `textContent` is already the announcement. Announcing on top of it hit
// `announce`'s repeat path — same text, so it blanks the cell and restores it on
// a `setTimeout(0)` to make a live region speak twice — and left the message
// empty for a tick. `test_a_second_drawing_cannot_be_opened_over_the_first`
// reads it synchronously after the press and caught exactly that.
async function openDrawing(surface, status, entry) {
  // Said rather than left silent: a control that visibly does nothing is
  // worse than no control at all, the same rule the size ceiling and every
  // refused save already follow. The menu is still reachable behind an open
  // popup, so this is not a hypothetical press.
  if (DRAWING_OPEN) {
    status.textContent = 'a drawing is already open — close it first';
    return;
  }
  DRAWING_OPEN = true;
  const button = document.getElementById('drawing');
  const {overlay, box, stage, head, bigger, said, save, close, ask, keep, discard} = drawPopup(
    entry ? `Editing ${entry.id}` : 'A new drawing'
  );
  document.body.appendChild(overlay);
  // Every sentence below, in the two places it has to be: `#state` for the
  // page and the screen reader, and the popup's own bar for the eyes.
  const say = text => {
    status.textContent = text;
    said.textContent = text;
  };
  // The keyboard back into the drawing, after a press on the popup's own
  // chrome. The container and not `api.focusContainer()`, which is what this
  // called until 2026-10-20 and which does not exist: `focusContainer` is a
  // method of Excalidraw's internal `App`, and the object `excalidrawAPI` hands
  // over carries no such key. Every call threw a TypeError that nothing saw,
  // because the tests pressed these buttons with `.click()`, which never moves
  // focus off the drawing in the first place. `.excalidraw-container` is the
  // element `App.focusContainer` focuses — `tabIndex: 0`, Excalidraw's own.
  const focusDrawing = () => stage.querySelector('.excalidraw-container')?.focus();

  // Which size the popup opens at, remembered the way the theme, the palette and
  // the table's widths are: somebody who wants the drawing editor big wants it
  // big every time, and re-pressing this on every open is the kind of small toll
  // that makes a control feel like an apology. `localStorage` and not
  // `sessionStorage`, on the same argument — this is a preference, not where a
  // tab happened to come from.
  //
  // Read through `remembered`, so a browser that refuses to store simply always
  // opens at the smaller size rather than throwing on the way to the canvas.
  const SIZE = 'openproj:drawing:full';
  function sized(full) {
    box.classList.toggle('full', full);
    // The drawing and the name together, always: the icon shows what the next
    // press DOES, so at full page it is the contract pair and the words are the
    // words for going back.
    bigger.innerHTML = full ? DRAW_SIZE_ART.small : DRAW_SIZE_ART.full;
    const says = full ? 'Smaller' : 'Full page';
    bigger.setAttribute('aria-label', says);
    bigger.title = says;
  }
  sized(remembered.get(SIZE) === 'yes');
  bigger.onclick = () => {
    const full = !box.classList.contains('full');
    sized(full);
    remembered.set(SIZE, full ? 'yes' : 'no');
    // Excalidraw sizes its canvas from its container and watches it, so the
    // resize needs no telling — but the keyboard does: the press left focus on
    // this button, and the point of the press was to draw in the bigger box.
    focusDrawing();
  };

  let root = null, api = null, etag = null, closed = false, mounted = null;
  // Whether the popup's bar is showing "saved" — the one sentence that a
  // later stroke makes untrue. See `onChange` below.
  let savedShown = false;

  // The raw close: unmounts and removes the overlay, no question asked. Every
  // caller below that already told the person what happened — a fetch that
  // failed, a drawing that would not read back — calls THIS directly, because
  // there is nothing of theirs in the popup to lose. `closeAttempt`, further
  // down, is the only path that asks first, and it is the one wired to Close
  // and to Escape.
  function teardown() {
    if (closed) return;
    closed = true;
    DRAWING_OPEN = false;
    if (root) root.unmount();
    overlay.remove();
    document.removeEventListener('keydown', onKey);
    button.focus();
  }

  // What "unsaved" means, decided on purpose rather than left to
  // Excalidraw's `onChange`: it fires on mount, on pointer-move, on
  // selection and on scroll, so a flag set by onChange firing AT ALL would
  // ask on a popup nobody touched as readily as on ten minutes of real
  // strokes. A guard that cries wolf trains people to dismiss it on reflex,
  // and then it is not there the one time it matters — the failure this
  // whole function exists to prevent, and the one a naive dirty flag would
  // reintroduce.
  //
  // So there is no running flag. A close attempt instead compares the scene
  // AS IT STANDS against the array Excalidraw was mounted with — by count
  // first (an element added or removed), then, element by element, on the
  // fields an actual stroke, drag, resize, restyle or reorder would move:
  // position, size, angle, the point list a line or freedraw carries, its
  // text, and the handful of style fields a person can change without moving
  // anything. Left out on purpose: each element's own `version`/
  // `versionNonce`/`updated` bookkeeping, which Excalidraw bumps on more than
  // a content change (normalising on mount, for one) — keying dirt to those
  // would be exactly the false-positive failure this exists to avoid. Array order is
  // kept, deliberately: bringing a shape to front or back changes nothing
  // this list reads, but it is still a real edit and it does move the
  // element's position in the array `getSceneElements()` returns.
  function signature(elements) {
    return elements.map(el => JSON.stringify([
      el.id, el.type, el.x, el.y, el.width, el.height, el.angle, el.points,
      el.text, el.fontSize, el.fontFamily, el.strokeColor, el.backgroundColor,
      el.fillStyle, el.strokeWidth, el.strokeStyle, el.roughness, el.opacity,
      el.groupIds,
    ]));
  }
  function isDirty() {
    // Nothing mounted yet — Close pressed while the bundle was still
    // loading, or while a fetch for an existing drawing was still in
    // flight. Nothing of the person's is in the popup to lose either way.
    if (!api) return false;
    const now = signature(api.getSceneElements());
    return now.length !== mounted.length || now.some((sig, i) => sig !== mounted[i]);
  }

  // Shown in place of Save and Close, hidden in place of the question — the
  // same shape `detail.py`'s delete flow uses for `.confirming`, and the same
  // reason: an in-page question can say which popup this is (there can only
  // ever be one, `DRAWING_OPEN` sees to that, but the wording still names the
  // drawing) and does not stop the CDP harness's own commands the way a
  // native `confirm()` would.
  const asking = state => {
    ask.hidden = !state;
    said.hidden = state;
    save.hidden = state;
    close.hidden = state;
    if (state) keep.focus();
  };
  // Backing out of the question hands the keyboard back to the drawing, not to
  // a button that has just been hidden — without this, `document.activeElement`
  // falls to `<body>` and the next Escape is nobody's.
  keep.onclick = () => { asking(false); focusDrawing(); };
  discard.onclick = () => teardown();

  // The close a person actually presses: Close, or Escape with no question
  // already up. Asks once, if there is unsaved work; answering "discard" or
  // finding nothing dirty goes straight to `teardown`.
  function closeAttempt() {
    if (isDirty()) { asking(true); return; }
    teardown();
  }
  function onKey(event) {
    if (event.key !== 'Escape') return;
    // **Escape belongs to Excalidraw, except on this popup's own chrome.**
    //
    // jcanton, 2026-08-26: "sometimes the excalidraw editor seems to crash and
    // close without warning". It is not a crash and there is nothing in the
    // console — it is this listener. Reproduced in headless Chrome: open a
    // drawing, touch nothing, press Escape once, and the popup is gone. The
    // guard below never even runs, because `isDirty` is honestly false — an
    // untouched drawing has nothing to lose — so `closeAttempt` goes straight
    // to `teardown` and the editor vanishes with no question and no sentence.
    //
    // Escape is a key a person presses CONSTANTLY inside Excalidraw: it drops a
    // selection, leaves a tool, closes Excalidraw's own panels. While the
    // pointer is in the canvas Excalidraw takes the key itself and this never
    // fired, which is exactly why it read as random — the popup only died when
    // focus happened to be somewhere else, which is where it lands after a
    // click on the dark backdrop, and where it starts out on the drawings
    // button behind the overlay.
    //
    // So: the question first (below), then this. An Escape pressed on Save,
    // Close, or either answer to the question is somebody addressing the
    // dialog, and closes it. An Escape pressed anywhere else — in the drawing,
    // on the backdrop, on the page behind — is not this listener's, and the
    // popup stays. `activeElement` and not `event.target`: the question is
    // "where is this person working", and a synthetic event dispatched on
    // `document` (which is how `tests/test_editor.py` drives every other
    // two-level Escape in this app) has a target that answers nothing.
    if (!ask.hidden) { asking(false); return; }
    if (!head.contains(document.activeElement)) return;
    // Two levels, matching the delete flow's own Escape (`detail.py:1959-1962`):
    // with the question up, Escape backs OUT OF THE QUESTION rather than out
    // of the popup — a single reflexive Escape must not both dismiss the
    // question and lose the drawing. That branch is above the focus guard on
    // purpose: the question hides Save and Close and focuses `keep`, so it is
    // reachable either way, but reading it first says which of the two rules
    // wins if they ever disagree.
    //
    // Still the one `keydown` listener `openDrawing` binds on `document`, and
    // it still calls neither `stopPropagation` nor `preventDefault`: Excalidraw
    // sees every Escape this page ever gets, exactly as it did before any of
    // this existed.
    closeAttempt();
  }
  document.addEventListener('keydown', onKey);
  close.onclick = closeAttempt;

  // A control that visibly does nothing is worse than no control: this file's
  // own rule, applied here for the one fetch in `openDrawing` that used to
  // have no `try`/`catch` at all. Left bare, a dropped connection or a 5xx
  // on 5.5 MB left the popup reading "loading the drawing editor…" for ever,
  // `Save` still disabled, and an unhandled rejection wherever `lib` was next
  // used — the same failure the other three fetches below already tear down
  // for.
  let lib;
  try {
    lib = await excalidraw(status);
  } catch (error) {
    say(`the drawing editor could not be loaded — ${error.message}`);
    teardown();
    return;
  }
  if (closed) return; // Close was pressed while the bundle was still loading.

  let initial = {elements: [], appState: {}, files: {}};
  if (entry) {
    say(`opening ${entry.id}…`);
    let response;
    try {
      response = await fetch(`/${entry.path}`);
    } catch (error) {
      say(`${entry.path} could not be opened — ${error.message}`);
      teardown();
      return;
    }
    if (closed) return;
    if (!response.ok) {
      say(`${entry.path} could not be opened`);
      teardown();
      return;
    }
    // Load-bearing twice for the price of once, exactly as `design/drawings.md`
    // ("Serving") says: the same string is both the cache token this fetch
    // just revalidated against and the compare-and-swap token the next PUT
    // sends back as `If-Match`.
    etag = response.headers.get('etag');
    const blob = await response.blob();
    let loaded;
    try {
      loaded = await lib.loadSceneOrLibraryFromBlob(blob, null, null);
    } catch (error) {
      say(`${entry.path} does not read back as a drawing — ${error.message}`);
      teardown();
      return;
    }
    if (loaded.type !== lib.MIME_TYPES.excalidraw) {
      say(`${entry.path} is a library file, not a drawing`);
      teardown();
      return;
    }
    initial = loaded.data;
  }
  if (closed) return;

  root = lib.createRoot(stage);
  root.render(lib.React.createElement(lib.Excalidraw, {
    initialData: initial,
    excalidrawAPI: a => { api = a; },
    // On, and the `blob:` in `shell.py`'s `img-src` is the half that makes it
    // honest — the two are one change and neither works alone.
    //
    // This was `false` from 2026-08-26 to 2026-09-16, on a reading of the
    // policy that turned out to name the wrong directive. The refusal on
    // record was that pica and image-blob-reduce build Workers this policy
    // blocks. Measured, dropping a real file into a real popup under the real
    // CSP: **zero Workers are constructed on this path**, in either direction.
    // What actually failed was `image-blob-reduce`'s first step — it mints a
    // `URL.createObjectURL(blob)` and assigns it to an `Image()`, which
    // `img-src 'self' data:` refuses, so the resize threw
    // `ImageBlobReduce: failed to create Image() from blob` before any Worker
    // was reached.
    //
    // And the resize is not optional the way "it only downscales" suggests.
    // Excalidraw catches that throw, logs `Error trying to resizing image file
    // on insertion`, and carries on with the ORIGINAL bytes — then measures
    // them against its own 4 MB ceiling. So on the policy as it stood, a small
    // image inserted and a photograph did not: a 4000x3000 JPEG came in at
    // 9.9 MB and was rejected, which is the one case a person dropping an
    // image into a drawing is most likely to be in. Turning the tool on
    // WITHOUT the `img-src` grant would have been exactly the control that
    // lies that turning it off was meant to avoid.
    //
    // With the grant, the same 9.9 MB source is downscaled to 1440px and the
    // saved drawing lands at 1.86 MB — inside `MAX_DRAWING_BYTES`, and that is
    // the worst case rather than a typical one, because the source was pure
    // noise. A gradient-and-shapes image of the same dimensions saved at
    // 555 KB. Both numbers come from `tests/test_editor.py`'s
    // `test_a_dropped_image_is_resized_and_saved_into_the_drawing`, which is
    // parametrised over exactly those two sources.
    UIOptions: {tools: {image: true}},
    // The keyboard goes into the drawing, which is where somebody who just
    // opened a drawing editor is going to use it. Two things follow, and both
    // were bugs without it: Excalidraw's own single-key tool shortcuts (`r`,
    // `o`, `d`) work from the moment the popup is up rather than after a first
    // click on the canvas, and Escape is Excalidraw's — see `onKey`, where the
    // popup used to die on one.
    //
    // Focus was on `#drawing` until this, a button now sitting UNDER the
    // overlay: a modal whose focus is outside itself is one whose Tab walks the
    // page behind it, which `aria-modal="true"` on the overlay claims is not
    // there.
    //
    // Excalidraw's own prop and not `api.focusContainer()` after the render
    // call, which was written first and measured doing nothing at all:
    // `root.render` is React 18's, so it returns before the tree commits and
    // `api` is still `null` on the next line. `document.activeElement` was
    // `<body>` and `r` did not pick the rectangle. (Nor would it have later:
    // `api` has no `focusContainer` at all — see `focusDrawing`.)
    autoFocus: true,
    // "saved" stops being true at the first real stroke after it, and a bar
    // that goes on saying it is the bar lying. Gated on `isDirty` and not on
    // `onChange` firing at all, which it does on pointer-move, selection and
    // scroll too (see `isDirty`'s own comment). Skipped entirely unless the
    // sentence is up, so a long session pays for the comparison once per
    // save, not once per pointer-move.
    onChange: () => {
      if (!savedShown || !isDirty()) return;
      savedShown = false;
      said.textContent = '';
    },
  }));
  // The baseline `isDirty` compares against: `initial.elements` is exactly
  // what Excalidraw was just told to mount — `[]` for a new drawing,
  // `loaded.data.elements` for one just fetched — not a second read taken
  // back off `api`, which would be answering "did mounting change anything"
  // rather than "did the PERSON change anything".
  mounted = signature(initial.elements);
  save.disabled = false;
  say(entry ? `editing ${entry.id}` : 'drawing a new picture');

  // One save in flight at a time. While a successful save closed the popup a
  // second press had nothing to land on; now that the drawing stays open, a
  // double click on a NEW drawing would POST twice — two files, two embeds
  // spliced at the caret — before the first answer turned `entry` into the
  // drawing it made.
  save.onclick = async () => {
    save.disabled = true;
    try {
      await saveScene();
    } finally {
      save.disabled = false;
    }
  };

  async function saveScene() {
    const elements = api.getSceneElements();
    // Read now, before any `await`: Excalidraw mutates its elements in place,
    // so a signature taken after the round trip would count strokes drawn
    // DURING it as saved.
    const saving = signature(elements);
    const files = api.getFiles();
    const blob = await lib.exportToBlob({
      elements, files, mimeType: 'image/png',
      appState: {...api.getAppState(), exportEmbedScene: true},
    });
    // Checked here, client-side, before the POST: `MAX_ASSET_BYTES` is
    // checked again on the server, but by then the answer is a 413 and the
    // strokes are gone. A vector scene is nowhere near this — the spike
    // measured 5.6% of the ceiling for a 30-element drawing with ten text
    // labels — so for a drawing that is only strokes this guards the unusual
    // case. Images changed what it is for: one downscaled photograph is a
    // quarter to most of the ceiling on its own, so a drawing with a few in it
    // meets this the ordinary way rather than the pathological one, which is
    // why the sentence below leads with them.
    if (blob.size > MAX_DRAWING_BYTES) {
      // Images are what puts a drawing over this — strokes are nowhere near it
      // — so the advice names them first. A dropped photograph is downscaled to
      // 1440px on the way in and one of those fits with room to spare; three or
      // four in one drawing do not.
      say(`that drawing is ${Math.ceil(blob.size / 1024)} KB; the limit `
        + `is ${MAX_DRAWING_BYTES / 1024} KB — use fewer or smaller images, simplify it, `
        + `or ask for the ceiling to be raised`);
      return;
    }
    // The drawing stays open and unsaved in the editor; nothing is lost.
    const offline = OUTBOX.needs('Saving a drawing');
    if (offline) { say(offline); return; }
    say('saving…');
    // An upload is a commit like any other, so the shell's banner is told
    // before it starts and told its sha afterwards — both save paths commit,
    // a re-save of an existing drawing as much as a new one, and without this
    // a save announced itself to every tab including this one, landing "The
    // plan changed." over the very popup that made the change.
    dispatchEvent(new Event('openproj:writing'));
    let committed = null;
    try {
      const response = entry
        ? await fetch(`/api/drawing/${entry.id}`, {
            method: 'PUT',
            headers: {'content-type': 'image/png', 'if-match': etag},
            body: blob,
          })
        : await fetch('/api/drawing', {
            method: 'POST', headers: {'content-type': 'image/png'}, body: blob,
          });
      const answer = await answerOf(response);
      if (response.status === 409) {
        // The loser is refused in one sentence, verbatim, and their strokes
        // are gone from the file — but not from the screen. The popup stays
        // open with the drawing still in it: a conflict dialog that also
        // throws away the work it refused would be the worse of the two
        // losses, and there is nothing else here that could show it again.
        say(refusal(answer, 409));
        return;
      }
      if (!response.ok) {
        say(refusal(answer, response.status));
        return;
      }
      committed = answer.commit;
      if (!entry) {
        // No splice on a re-save, ever: the path is stable, so the second and
        // every later save rewrites the same file and the body is not touched
        // at all — see "Where the bytes live" in `design/drawings.md`. Only a
        // brand-new drawing needs a line written for it to be found by, and
        // it goes in at the caret through `surface.splice`, the same
        // undo-safe boundary `attachUploads` writes an upload's path through.
        const {from, to} = surface.caret();
        surface.splice(from, to, `![](${answer.path})`);
        // From here on this popup is editing an EXISTING drawing: the next
        // Save is a PUT against the version just written, and splices nothing.
        entry = {id: answer.id, path: answer.path};
        overlay.setAttribute('aria-label', `Editing ${answer.id}`);
      }
      etag = `"${answer.etag}"`;
      // **Save saves; it does not close.** jcanton, 2026-10-20: "clicking
      // 'save' on an excalidraw drawing closes the drawing and goes back to
      // the record. can we only make it save instead?" A save mid-drawing is a
      // checkpoint, and closing on it made every checkpoint cost a reopen
      // through the menu. Close is still the one way out.
      //
      // What was saved is the new baseline for `isDirty`, so Close straight
      // after a save asks nothing — there is nothing left to lose — and
      // strokes drawn after it are unsaved again.
      mounted = saving;
      say(`${answer.path} saved`);
      savedShown = true;
      // For both arms rather than only the re-save that needs it: a brand-new
      // drawing has no picture on the page yet, so this finds nothing and
      // costs a walk of `document.images`. One call at the one place the bytes
      // change beats a condition that has to stay true.
      refreshDrawing(answer.path);
      // The press left the keyboard on Save; the person saving mid-drawing
      // wants it back in the drawing, for the same reason the size toggle
      // hands it back.
      focusDrawing();
    } catch (error) {
      say(`that drawing was not saved — ${error.message}`);
    } finally {
      dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
    }
  }
}

// Every picture on the page showing `path`, asked for again.
//
// A re-save writes the same file and deliberately does not touch the body —
// the path is stable, which is the whole point of it (`design/drawings.md`,
// "Where the bytes live"). So nothing on the page has any reason to re-render:
// the preview beside the writing re-renders when the TEXT changes, the text did
// not change, and the `<img>` it drew earlier is still the same element holding
// the bitmap it decoded the first time. `/drawings/` answers `cache-control:
// no-cache` with an ETag and would serve the new bytes to anybody who asked
// (`web.py:3861`). The bug was never the bytes or the headers. Nobody asked.
//
// **The `?v=` is what makes this an ask rather than a hope.** Assigning an
// identical `src` is a no-op, and even a freshly built element with the same
// URL may be answered from the memory cache without a revalidation — which is
// a thing browsers are allowed to differ on, and this had to work rather than
// work here (`design/probes/` has the house rule; a measured zero beats a
// reasoned one). A query string the server never reads cannot be answered from
// anywhere but the network. It lives only until the pane next re-renders and
// builds a clean `<img>`, by which time the fetch has already happened.
function refreshDrawing(path) {
  // Matched on the file NAME against the resolved URL, not on the `src`
  // attribute against `path`. `_image` writes `links.repo + <path>`
  // (`render/markdown.py:361`), so the attribute on the page is `/drawings/…`
  // while `path` off the wire is `drawings/…`, and comparing the two strings
  // matches nothing at all. A `data:` src — what the static export and the deck
  // carry — has no pathname to match and nothing to refresh, and falls out
  // here rather than being special-cased.
  const name = path.slice(path.lastIndexOf('/') + 1);
  if (!name) return;
  const stamp = Date.now();
  for (const img of document.images) {
    let at;
    try {
      at = new URL(img.src, location.href);
    } catch {
      continue;
    }
    // `endsWith` on a slash-prefixed name, so `draw-a1b2c3.png` cannot match
    // something that merely ends in those characters, and the comparison is
    // made on the pathname so an existing `?v=` from a previous save in this
    // same session does not stop the next one finding it.
    if (at.protocol === 'data:' || !at.pathname.endsWith('/' + name)) continue;
    at.search = 'v=' + stamp;
    img.src = at.href;
  }
}

// The drawings button and the menu it opens, and now the popup a press
// mounts. The button is already in the markup (`.editbar`'s own, not a
// seventeenth `FORMATS` entry, because a menu is page chrome and not a
// formatting mark), and nothing outside this function builds the popover,
// fills it or reads what was pressed in it.
// **A few words under the button that opens them.** The drawings menu and the
// template menu are the same control, and this is the one copy of it: where it
// hangs, how it stays on the screen, what closes it and where the keyboard goes
// afterwards. The drawings menu had it to itself until the template menu came,
// and each of those was a defect once in a menu that lacked it — the menu that
// ran off the right of a phone, and the one that never really closed — so a
// second menu written beside the first is a second place for both to come back.
//
// `rows` is asked every time the menu opens, never at setup, so nothing here can
// drift from a body somebody has just typed into. Each row is `{text, choose}`;
// a press closes the menu, hands the keyboard back to the button, and only then
// runs `choose` — which is free to move the focus somewhere else again.
function menuUnder(button, className, label, rows) {
  const menu = document.createElement('div');
  // `barmenu` is what the stylesheet draws; the other class is the menu's own
  // name, which a reader or a test asks for.
  menu.className = `${className} barmenu`;
  menu.hidden = true;
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', label);

  // Under the button, in the page's coordinates — parked on the body for the
  // reason every list `park` carries one is: an ancestor with `overflow` would
  // otherwise clip it, and nothing about a toolbar's home promises there is none.
  function place() {
    const at = button.getBoundingClientRect();
    // Kept on the screen. Hung from the button's left edge, the menu opened
    // from the right half of a phone's toolbar ran past the right edge — 230 to
    // 392 on a 390px screen — and the page grew a sideways scroll to reach it.
    // A hidden menu measures 0 wide and is placed as before.
    const room = document.documentElement.clientWidth - menu.offsetWidth - 8;
    menu.style.left = (Math.max(8, Math.min(at.left, room)) + scrollX) + 'px';
    menu.style.top = (at.bottom + scrollY) + 'px';
  }

  park(button, menu, () => { if (!menu.hidden) place(); });

  function close() {
    if (menu.hidden) return;
    menu.hidden = true;
    menu.replaceChildren();
    button.setAttribute('aria-expanded', 'false');
  }

  function open() {
    menu.replaceChildren(...rows().map(row => {
      const item = document.createElement('button');
      item.type = 'button';
      item.setAttribute('role', 'menuitem');
      item.textContent = row.text;
      item.onclick = () => {
        close();
        button.focus();
        row.choose();
      };
      return item;
    }));
    menu.hidden = false;
    button.setAttribute('aria-expanded', 'true');
    place();
    menu.querySelector('button').focus();
  }

  button.setAttribute('aria-haspopup', 'true');
  button.setAttribute('aria-expanded', 'false');
  button.onclick = () => (menu.hidden ? open() : close());

  // Anywhere outside the button and the menu itself closes it — `mousedown`,
  // to match the moment `park`'s other lists close on rather than waiting for
  // a `click` that a dismissed popover would never get to see.
  document.addEventListener('mousedown', event => {
    if (menu.hidden || event.target === button || menu.contains(event.target)) return;
    close();
  });
  // The arrows walk the items, wrapping at either end, and Home and End go to
  // the first and the last: the keys a `role="menu"` promises a screen reader,
  // and the only way through a menu that Tab would leave.
  menu.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      close();
      button.focus();
      return;
    }
    const items = [...menu.querySelectorAll('button')];
    const at = items.indexOf(document.activeElement);
    const to = {ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: items.length - 1}[event.key];
    if (to === undefined || !items.length) return;
    event.preventDefault();
    items[(to + items.length) % items.length].focus();
  });

  // For a button that decides for itself when its menu opens, which the Table
  // button does: it opens one only when the caret is in a table, so it binds its
  // press again over the toggle above.
  return {open, close, shown: () => !menu.hidden};
}

function attachDrawing(surface, status) {
  const button = document.getElementById('drawing');
  // Withheld from a reader the server would refuse a write from, on both pages
  // that draw it — a page with no button is the ordinary case, not a null this
  // wiring could walk into.
  if (!button) return;

  // Recomputed every time the menu opens: no stored state, and nothing this
  // popover owns can drift from a body somebody just finished typing a
  // drawing's markdown into by hand. `null` is "+ drawing", first.
  menuUnder(button, 'drawmenu', 'Drawings in this document', () => {
    const found = drawingsIn(surface.text());
    announce(found.length
      ? `${found.length} drawing${found.length === 1 ? '' : 's'} in this document. `
        + '+ drawing to start another.'
      : 'No drawings in this document yet. + drawing to start one.');
    return [null, ...found].map(entry => ({
      text: entry ? entry.id : '+ drawing',
      choose: () => surface.el.dispatchEvent(new CustomEvent('openproj:draw', {detail: entry})),
    }));
  });

  // `openDrawing` owns everything from here: the fetch-on-press loader, the
  // popup, both save paths. `entry` is the row that was pressed, or `null`
  // for "+ drawing" — the same detail the menu dispatched above.
  surface.el.addEventListener('openproj:draw', event => {
    openDrawing(surface, status, event.detail);
  });
}

// Whether a body is still one nobody has written in: empty, or one of the plan's
// templates word for word. The create form's kind switch asks it before it swaps
// one template for another, and the Template menu asks it before it decides
// between replacing the box and adding to the end of it — the same question, so
// one answer, rather than the two copies of it that would disagree about
// whitespace the first time somebody changed one.
function untouchedBody(text, templates) {
  const said = text.trim();
  return !said || templates.some(template => template.text.trim() === said);
}

// **A template goes in at the end of what is there**, and in place of it only
// when what is there is nobody's writing — jcanton, 2026-10-09: "in those where
// the body already contains text the template can be added at the bottom".
//
// A person's edit and not the page's: a plain `splice`, never under `apply`, so
// it is one step on whichever undo stack owns the box, it fires the `input` the
// gutter and the status strip redraw on, and in a room it reaches everybody else
// as typing — which is what it is. `apply` is the create form's kind switch,
// where the page swaps a template it put there itself.
//
// Separated from the text above it by exactly one blank line, however the body
// happened to end: a heading that runs on from the last line of a paragraph is
// not a heading in markdown. The caret lands at the start of what arrived, so
// the box scrolls to it rather than leaving it below the fold.
function insertTemplate(surface, template, templates) {
  const text = surface.text();
  if (untouchedBody(text, templates)) {
    surface.splice(0, text.length, template.text);
    surface.setCaret(0);
    return false;
  }
  const kept = text.replace(/\s+$/, '');
  surface.splice(kept.length, text.length, '\n\n' + template.text);
  surface.setCaret(kept.length + 2);
  return true;
}

function attachTemplates(surface, button, templates) {
  menuUnder(button, 'tplmenu', 'Templates', () => templates.map(template => ({
    text: template.label,
    choose: () => {
      const name = template.label.toLowerCase();
      announce(insertTemplate(surface, template, templates)
        ? `The ${name} template is added at the end of the document.`
        : `The document is the ${name} template now.`);
    },
  })));
}

// --- what is open right now, as against what the corpus cites --------------
//
// jcanton, 2026-08-25: "would it be possible to have a page connect to the
// network to get the actual list of PRs from the repos?" The completion has
// always offered what some record already names, which answers "which of the
// ones we have written down" and never "which are open right now".
//
// **The page does not connect to the network, and that rule did not move.**
// `/api/prs` is same-origin, on this server, which then asks GitHub with the
// repositories the PLAN names and a five-minute cache in front of them. Every
// page here is still inlined and still reaches no third-party host; what changed
// is that one of this app's own routes has something new to say.
//
// Asked ONCE per page and only when a pull request is actually being typed —
// not at load, where it would be a network call on every record anybody opened
// for a completion most of them never use.
let PRS_ASKED = false;
let PRS_SETTLED = false;
const PRS_WAITING = [];

function widenPullRequests(redraw) {
  // A rendered file has no server to ask. `SUGGEST.live` is the server saying
  // so, rather than a failed fetch saying it a moment later.
  if (!SUGGEST.live || PRS_SETTLED) return;
  if (redraw) PRS_WAITING.push(redraw);
  if (PRS_ASKED) return;
  PRS_ASKED = true;
  fetch('/api/prs', {headers: {accept: 'application/json'}})
    .then(answer => (answer.ok ? answer.json() : {prs: []}))
    .then(said => foldInPullRequests(said.prs || []))
    // Every refusal is the same answer: the corpus's list, which is already on
    // the page. A completion that is briefly narrower is a completion; an error
    // in a popup is not.
    .catch(() => {})
    .finally(() => {
      PRS_SETTLED = true;
      // Spliced, so a redraw that arrives after this cannot be queued behind a
      // promise nothing will settle — the guard at the top sends it straight
      // back, because by then the list it wanted is already merged.
      for (const again of PRS_WAITING.splice(0)) again();
    });
}

// What `/api/prs` said is open, kept apart from `SUGGEST.prs`: that one is the
// bare `owner/repo#` per repository, and the table's menu reads it as it is.
const OPEN_REFS = [];

function foldInPullRequests(live) {
  OPEN_REFS.push(...live);
}

// A link pasted into a pull request or issue box is the reference it names, so
// the file holds one spelling: `prReference` in the shell, which the table draws
// stored URLs with too. `null` and not '' for "not a link", the callers' contract.
//
// Only a reference that can still be linked. On a forge openproj cannot read,
// `owner/repo#N` has nowhere to go (`pr_href`), so tidying the paste threw away
// the one spelling that could: the URL. Kept as pasted, it is drawn short anyway.
function asReference(text) {
  const named = prReference(text);
  return named && prHref(named) ? named : null;
}

// What a pull request or issue box offers for what has been typed in it.
//
// jcanton, 2026-11-11: "`icon4py PRnr`" — the half of the name somebody
// remembers, and the number. So what was typed is cut into words at spaces,
// slashes and hashes; a word of digits is the number, every other word has to
// find the repository (or, for an open one, its title), and the repositories are
// the plan's own `repositories:` and no others. A repository not listed is
// typed in full, and then offered exactly as typed.
//
// **The number is written whether or not anything is known about it.** The
// open list is the hundred most recently touched, and the pull request somebody
// is citing is as likely merged as open; `icon4py 1210` is `C2SM/icon4py#1210`
// either way, with a title beside it when the server had one.
//
// **Nothing typed that cannot be searched for opens anything.** `#` and `##` are
// headings in the body, and a lone `#1` is prose: fewer than three digits with
// no name beside them offer nothing, because Enter would take the first row.
function referencesFor(said) {
  const repos = SUGGEST.repos || [];
  const title = new Map(OPEN_REFS.map(one => [one.value, one.label]));
  const known = value => ({value, label: title.get(value) || ''});
  const text = String(said).trim();
  const pasted = asReference(text);
  if (pasted) return [known(pasted)];
  if (!text) {
    return [...repos.map(r => ({value: r + '#', label: 'pull request or issue'})), ...OPEN_REFS];
  }
  const words = text.toLowerCase().split(/[\s/#,]+/).filter(Boolean);
  const number = words.filter(w => /^[0-9]+$/.test(w)).pop() || '';
  const names = words.filter(w => !/^[0-9]+$/.test(w)).map(sought);
  if (names.some(n => !n)) return [];
  if (!names.length && number.length < 3) return [];
  // The worst of the words' ranks, so a repository every word found as a
  // substring sorts above one that one word found only as a subsequence.
  const rank = hay => names.reduce((worst, n) => {
    const r = found(n, hay);
    return r && worst ? Math.max(worst, r) : 0;
  }, 1);
  const named = repos
    .map(r => ({r, rank: rank(plain(r))}))
    .filter(m => m.rank)
    .sort((a, b) => a.rank - b.rank)
    .map(m => m.r);
  const offered = number
    ? named.map(r => known(`${r}#${number}`))
    // Not the half reference the box already holds: choosing one reopens the
    // list on it, and offering it again first would make Enter a no-op.
    : named.filter(r => (r + '#').toLowerCase() !== text.toLowerCase())
      .map(r => ({value: r + '#', label: 'pull request or issue'}));
  const open = OPEN_REFS
    .map(one => {
      const [repo, n] = one.value.split('#');
      if (number && !n.startsWith(number)) return null;
      return {one, rank: rank(plain(repo) + ' ' + plain(one.label))};
    })
    .filter(m => m && m.rank)
    .sort((a, b) => a.rank - b.rank)
    .map(m => m.one)
    .filter(one => !offered.some(o => o.value === one.value));
  const all = [...offered, ...open];
  // Written in full for a repository the plan does not list: offered as it is,
  // so Enter takes it rather than nothing.
  if (!all.length && /^[\w.-]+\/[\w.-]+#[0-9]+$/.test(text)) return [known(text)];
  return all;
}

// --- where the cited pull requests stand ------------------------------------
//
// jcanton, 2026-11-11: a record whose pull requests have all merged is done, and
// one whose pull requests were all closed unmerged is shelved — offered, never
// written. `/api/pr-states` lists only the records whose status disagrees with
// GitHub; the table draws a mark beside the status, and the record page a line
// with a button that fills Status (and End date) for Save. See the route for why
// it is not automatic.
//
// Asked once per page, after it has drawn, and only where there is a server and
// somebody signed in who could act on it: the route is writers-only, and a
// rendered file has nobody to ask.
let PR_STATES = {};

function askPullRequestStates(then) {
  // And not on a plan that names no repositories, which has nothing to look up:
  // the route would answer an empty map for a request every page load made.
  if (!SUGGEST.live || !(SUGGEST.repos || []).length) return;
  fetch('/api/pr-states', {headers: {accept: 'application/json'}})
    .then(answer => (answer.ok ? answer.json() : null))
    .then(said => {
      if (!said) return;
      PR_STATES = said.records || {};
      then(PR_STATES);
    })
    // A mark that is not drawn is the page as it was yesterday, and nothing to
    // report: the question was the page's own and nobody asked it.
    .catch(() => {});
}

// What the mark and the line say, in one place so the two pages agree.
function prStateSentence(state) {
  const one = state.count === 1;
  const day = state.at ? longDate(state.at) : '';
  const when = !day ? '' : one ? ` on ${day}` : `, the last on ${day}`;
  const each = one ? 'Its PR' : `All ${state.count} of its PRs`;
  return state.verdict === 'landed'
    ? `${each} ${one ? '' : 'have '}landed${when}. Is it done?`
    : `${each} ${one ? 'was' : 'were'} closed without landing${when}. Is it shelved?`;
}

// GitHub's mark (Octicons' `mark-github`, MIT), filled for landed and struck
// through for dropped. Struck as well as coloured: green against red is the one
// pair a dichromat cannot tell apart, which is the argument the status ladder is
// built on.
const GITHUB_MARK = 'M8 0c4.42 0 8 3.58 8 8a8.013 8.013 0 0 1-5.45 7.59c-.4.08-.55-.17'
  + '-.55-.38 0-.27.01-1.13.01-2.2 0-.75-.25-1.23-.54-1.48 1.78-.2 3.65-.88 3.65-3.95 '
  + '0-.88-.31-1.59-.82-2.15.08-.2.36-1.02-.08-2.12 0 0-.67-.22-2.2.82-.64-.18-1.32-.27'
  + '-2-.27-.68 0-1.36.09-2 .27-1.53-1.03-2.2-.82-2.2-.82-.44 1.1-.16 1.92-.08 2.12'
  + '-.51.56-.82 1.28-.82 2.15 0 3.06 1.86 3.75 3.64 3.95-.23.2-.44.55-.51 1.07-.46.21'
  + '-1.61.55-2.33-.66-.15-.24-.6-.83-1.23-.82-.67.01-.27.38.01.53.34.19.73.9.82 1.13'
  + '.16.45.68 1.31 2.69.94 0 .67.01 1.3.01 1.49 0 .21-.15.45-.55.38A7.995 7.995 0 0 1 '
  + '0 8c0-4.42 3.58-8 8-8Z';

function prStateMark(state) {
  if (!state) return '';
  const said = esc(prStateSentence(state));
  const strike = state.verdict === 'dropped'
    ? '<path class="ghgap" d="M0 16 16 0"/><path class="ghstrike" d="M0 16 16 0"/>' : '';
  return `<span class="ghmark gh-${esc(state.verdict)}" role="img" aria-label="${said}"`
    + ` title="${said}"><svg viewBox="0 0 16 16" aria-hidden="true">`
    + `<path d="${GITHUB_MARK}"/>${strike}</svg></span>`;
}

// Type-to-filter, not a picker beside the field. A datalist only completes a whole
// value, so on a comma-separated field it stops helping after the first name — and
// a separate "add" control is a second place to look for one job.
const SUGGEST = JSON.parse(document.getElementById('suggest').textContent);

// One counter for the whole page, because `aria-controls` and
// `aria-activedescendant` are references by id and a page can carry a dozen of
// these — every fact on the detail form, every cell of the betting table.
let SUGGEST_N = 0;

// Every list currently parked on the body, with the input it belongs to.
//
// A list used to be the input's own next sibling, which meant `overflow` on any
// ancestor cut it off: the table's rows scroll inside `.table-scroll` and nine
// of its fourteen columns carry one of these, so a list opened on a low row was
// clipped against the bottom of the box — the normal case, not an edge. The
// frozen columns made it worse: `position: sticky` with a z-index is a stacking
// context, so a list opened in the title column was also painted under the
// sticky header. The body has neither problem, and nothing has to be given
// `position: relative` to anchor it any more.
//
// The price is that a list is no longer removed with the input it belongs to,
// and the table replaces its whole tbody after every save. An input taken off
// the page while it still holds focus never fires blur, so closing on blur is
// not enough to clean up after it — every list parked here is swept the next
// time one is. The scroll listener goes with it: it is what keeps the list under
// a box that moves, and forty cell edits would otherwise leave forty of them
// measuring inputs that are no longer on the page.
const PARKED = [];

function park(input, list, follow) {
  for (let i = PARKED.length - 1; i >= 0; i--) {
    const stale = PARKED[i];
    if (stale.input.isConnected) continue;
    stale.list.remove();
    removeEventListener('scroll', stale.follow, true);
    removeEventListener('resize', stale.follow);
    PARKED.splice(i, 1);
  }
  PARKED.push({input, list, follow});
  document.body.append(list);
  // Anything that moves the input moves the list: the page scrolling, the table
  // scrolling inside its own box, the window resizing. Capture, because a scroll
  // event on an element does not bubble up to the window.
  addEventListener('scroll', follow, true);
  addEventListener('resize', follow);
}

function attachSuggest(input) {
  const source = SUGGEST[input.dataset.suggest] || [];
  const multi = input.dataset.type === 'list';
  // A box of record ids reads as their titles (`refChips`, in the shell). First,
  // so its own `input` listener has turned a finished id into a chip before
  // `open` below asks what is being typed. Folded inside a record's own page —
  // the record page and the create form — which is where the stylesheet that
  // folds it is (`_DETAIL_STYLE`), and where every field is on screen at once.
  const refs = input.dataset.suggest === 'records'
    ? refChips(input, source, multi, !!input.closest('article.record'))
    : null;
  const list = document.createElement('ul');
  const id = 'suggest-' + (++SUGGEST_N);
  list.className = 'suggest';
  list.hidden = true;
  // The combobox contract, none of which this widget had. The keyboard already
  // worked — arrows moved a highlight, Enter picked it — but a highlight drawn
  // with a class is a highlight only a sighted reader can follow, and a popup
  // that is a bare <ul> is a popup nobody is told opened. The four attributes
  // below are the whole of the difference: what this control is, whether its
  // list is open, which list, and which option is current.
  list.id = id;
  list.setAttribute('role', 'listbox');
  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-controls', id);
  input.setAttribute('aria-expanded', 'false');

  // Where the input is, in the page's coordinates rather than the viewport's:
  // the list hangs off the body now, so it is positioned against the document.
  // Declared inside `attachSuggest` and not beside it, because the detail page
  // already has a global `place` — the one that puts the width grip against the
  // article — and two classic scripts on a page share one scope.
  function place() {
    const box = input.getBoundingClientRect();
    const under = innerHeight - box.bottom;
    // Above the box when there is no room under it. Parking the list on the body
    // stops it being clipped, but a list hanging off the bottom of the window
    // still has to be scrolled to, and the row somebody is editing is the row
    // they are looking at.
    const over = under < list.offsetHeight && box.top > under;
    list.style.left = (box.left + scrollX) + 'px';
    list.style.top = (over ? box.top + scrollY - list.offsetHeight
                           : box.bottom + scrollY) + 'px';
  }

  park(input, list, () => { if (!list.hidden) place(); });
  let active = -1;

  // `aria-activedescendant` is how a combobox says which option is current
  // without moving focus off the input — which it must not do, because the
  // input is still being typed into.
  function highlight() {
    const items = [...list.children];
    items.forEach((item, i) => {
      item.classList.toggle('on', i === active);
      item.setAttribute('aria-selected', String(i === active));
    });
    if (active >= 0) input.setAttribute('aria-activedescendant', items[active].id);
    else input.removeAttribute('aria-activedescendant');
  }

  const tokens = () => input.value.split(',').map(s => s.trim());
  function typed() {
    if (refs) return refs.typed().trim().toLowerCase();
    return (multi ? tokens()[tokens().length - 1] : input.value).trim().toLowerCase();
  }
  // What the box already holds, so it is not offered again.
  const taken = () => (refs ? refs.ids() : tokens().slice(0, -1));

  function choose(value) {
    if (refs) {
      refs.add(value);
      input.focus();
      close();
      return;
    }
    // `kilnlab/kiln4py#` is half a reference. Appending the separator after one would
    // end the entry at the point where the number still has to be typed.
    const partial = value.endsWith('#');
    if (multi) {
      const held = tokens();
      held[held.length - 1] = value;
      input.value = held.filter(Boolean).join(', ') + (partial ? '' : ', ');
    } else {
      input.value = value;
    }
    input.dispatchEvent(new Event('input', {bubbles: true}));
    input.focus();
    if (partial) { open(); return; }
    close();
  }

  function close() {
    list.hidden = true;
    list.innerHTML = '';
    active = -1;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
  }

  function open() {
    // The one field whose vocabulary is not only the corpus's. Asked here rather
    // than at attach time: this runs when somebody starts typing into the box,
    // which is exactly when the answer is about to be looked at.
    if (input.dataset.suggest === 'prs') widenPullRequests(open);
    // The same `found` the table's box uses, so `smcl` finds a record here and
    // in the Parent picker on that record's own page.
    //
    // `said` is what is in the box and `needle` is what can be searched for, and
    // the split is `betSearch`'s in `cycles.py`, for the reason written there. An
    // EMPTY BOX owes the reader the vocabulary; a box holding `?` or `[^` owes
    // them nothing, because `sought` has nothing left to look for. Reading
    // `!needle` for both is what made typing `?` into the Parent combobox list
    // eight records in source order with the first preselected, so Enter wrote a
    // record id nobody had asked for into Parent.
    //
    // Every item is plained on every keystroke: `open()` IS the input handler, so
    // this is per item per character over one source list, and it is not hoisted
    // because `widenPullRequests` above appends to this very array — a haystack
    // cached at attach time would be the shorter, older list.
    const said = typed();
    const needle = sought(said);
    const ranked = input.dataset.suggest === 'prs'
      // Its own search, for the reasons over `referencesFor`; ranked already,
      // so every row it gives is rank 1 to the sort below and keeps its place.
      ? referencesFor(said).map(item => ({item, rank: 1}))
      : source
        .map(item => ({item, rank: found(needle, plain(item.value) + ' ' + plain(item.label))}))
        .filter(m => !said || m.rank);
    const matches = ranked
      .filter(m => !multi || !taken().includes(m.item.value))
      // Eight are shown, so the cap already throws matches away and the eighth
      // used to be decided by the id. A substring before a subsequence — the one
      // place where a weak match can evict a strong one, and the reason `found`
      // answers a rank rather than yes or no. The rank is the WHOLE key, and
      // `sort` is stable, so inside a tier the source's own order survives:
      // that order is not alphabetical everywhere and must not be described as
      // such — of the six sources `_suggestions` builds, `prs` runs newest
      // number first inside each repository and `cycles` runs highest number
      // first, because the reference and the cycle somebody wants are the recent
      // ones. A tie broken alphabetically would undo both.
      .sort((a, b) => a.rank - b.rank)
      .slice(0, 8)
      .map(m => m.item);
    // Everything but the counter is stored text. For the `records` source the
    // value is an id and the label IS a record title, so before this, opening
    // the Parent list on the detail page inserted whatever the last person to
    // rename a record had typed — as markup, into a page that then offers a
    // Save button. `esc` is the shell's, so this widget uses the same one the
    // table and the timeline do rather than being the one script with none.
    list.innerHTML = matches
      .map((m, i) => `<li id="${id}-${i}" role="option" data-value="${esc(m.value)}">` +
        `${esc(m.value)}${m.label ? ` <span class="dim">${esc(m.label)}</span>` : ''}</li>`)
      .join('');
    active = matches.length ? 0 : -1;
    list.hidden = !matches.length;
    // After it is shown and filled, because `place` measures how tall it is to
    // decide whether it fits under the box.
    if (!list.hidden) place();
    input.setAttribute('aria-expanded', String(!list.hidden));
    highlight();
  }

  // Not over a chip's removal: the list opening on the rest of the plan because
  // somebody took one reference away is a popup nobody asked for.
  input.addEventListener('input', event => { if (!event.fromRefs) open(); });
  input.addEventListener('focus', () => {
    // A list that already holds a name needs a separator before the next one, or
    // the first thing typed lands inside the previous value and matches nothing.
    // Not a box of chips, whose text is only ever the one being added.
    if (multi && !refs && input.value.trim() && !input.value.trim().endsWith(',')) {
      input.value = input.value.trim() + ', ';
      input.setSelectionRange(input.value.length, input.value.length);
    }
    open();
  });
  input.addEventListener('blur', () => setTimeout(close, 150));
  // A link pasted and never chosen from the list is still the reference it names,
  // so the file holds one spelling. On `change`, which fires before the blur that
  // a form or a table cell saves on, and without an `input` event of its own,
  // which would reopen the list on a box being left.
  if (input.dataset.suggest === 'prs') {
    input.addEventListener('change', () => {
      const tidied = input.value.split(',').map(one => {
        const ref = asReference(one);
        return ref ? (one.match(/^\s*/)[0] + ref) : one;
      }).join(',');
      if (tidied !== input.value) input.value = tidied;
    });
  }
  list.addEventListener('mousedown', event => {
    const item = event.target.closest('li');
    if (item) { event.preventDefault(); choose(item.dataset.value); }
  });
  input.addEventListener('keydown', event => {
    if (list.hidden) return;
    const items = [...list.children];
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      active = (active + (event.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length;
      highlight();
    } else if (event.key === 'Enter' && active >= 0) {
      event.preventDefault();
      choose(items[active].dataset.value);
    } else if (event.key === 'Escape') {
      // Marked consumed, the way the Enter above already is. The gate panel and
      // the cell editor both answer Escape one listener later on the same trip
      // up, and without the mark one press closed this list AND threw away the
      // edit it was completing — two dismissals for one key.
      event.preventDefault();
      close();
    }
  });
}


// --- completing a reference inside a document -------------------------------
//
// jcanton, 2026-08-25: "I'd like to have links to other records in the body of a
// record, with autofill functioning when adding the link, possibly as
// [some_doc_tit]() autofilling the title as the handle and the record id as
// url?" — and then, of pull requests, "ideally both in the PRs field as well as
// in the body". The field has completed a PR reference since `_suggestions` was
// written; the body completed nothing at all.
//
// So: one popup, two things it completes, and each is recognised by the shape of
// what is being typed rather than by a mode anybody has to be in.
//
//   `[Port`        → the records it could point at, completing on the TITLE,
//                    because that is the half a person knows. Accepting writes
//                    `[Title](pitch-0c0001)` — the id is the half nobody
//                    remembers. `_link` in `markdown.py` is what makes that a
//                    link to the record rather than to a file that is not there.
//   `kilnlab/kiln` → the pull requests already cited anywhere in this plan, and
//                    the bare `org/repo#` of each repository they are in.
//                    `_pr_refs` in `markdown.py` already turns the finished
//                    reference into a link.
//
// **Ace only**, by his answer when asked which surface. The plain box carries no
// `caretBox`, so this returns without drawing anything there.

// The open bracket the caret is inside, and what has been typed since it.
//
// **The current line only.** A `[` two paragraphs up is not a link somebody is
// in the middle of writing, and scanning back to it would open this popup on
// every stray bracket in a document — a checklist body is full of them. `]`
// closes the handle, so a caret past one is not inside it; a `!` in front makes
// it an image, which this has nothing to offer.
function openHandle(text, at) {
  const line = text.lastIndexOf('\n', at - 1) + 1;
  const open = text.lastIndexOf('[', at - 1);
  if (open < line) return null;
  if (open > 0 && text[open - 1] === '!') return null;
  const typed = text.slice(open + 1, at);
  return typed.includes(']') ? null : {open, typed};
}

// And the word the caret is in the middle of, when that word is shaped like a
// pull request reference.
//
// **A slash or a hash, and that is the whole test.** `org/repo#123` is the
// notation `_pr_refs` renders and the one the field completes, and neither
// character turns up in ordinary prose often enough to be worth guarding
// against: a token that is not a reference matches nothing in the list and the
// popup closes itself on the next keystroke. Anything looser — every word of
// three letters or more — would put a popup over somebody's writing.
//
// Back to whitespace rather than to a word boundary, because both halves of a
// reference are things a `\b` would stop at.
function openRef(text, at) {
  const line = text.lastIndexOf('\n', at - 1) + 1;
  let from = at;
  while (from > line && !/\s/.test(text[from - 1])) from--;
  const typed = text.slice(from, at);
  return /[/#]/.test(typed) ? {from, typed} : null;
}

// And the `@login` the caret is at the end of. jcanton, 2026-11-27: "can we
// add autocompleted tags a-la @jcanton in the editor?" The `@` starts a line or
// follows something that is not part of a word, the same test `_MENTION` in
// `markdown.py` draws the chip by, so `ann@example.org` opens nothing.
function openMention(text, at) {
  const line = text.lastIndexOf('\n', at - 1) + 1;
  let from = at;
  while (from > line && /[\w-]/.test(text[from - 1])) from--;
  if (from <= line || text[from - 1] !== '@') return null;
  const sign = from - 1;
  if (sign > line && /[\w@.+-]/.test(text[sign - 1])) return null;
  return {from: sign, typed: text.slice(from, at)};
}

// A record title, as the text of a markdown link.
//
// `[` and `]` end a handle and a backslash escapes whatever follows one, so all
// three are escaped rather than stripped: a title is what somebody named the
// record, and the link should read as that name. This is markdown's own escape
// and not markup escaping — what goes in here is document text, which reaches
// the page through `_markdown` and `html: false` like every other character
// somebody types.
//
// A record with no title at all is cited by its id, because a link with no text
// is a link nobody can see or click.
function linkText(item) {
  return String(item.label || item.value).replace(/[\\\[\]]/g, mark => '\\' + mark);
}

// What the caret is in the middle of writing, as {source, from, typed, wrap}.
// `wrap` is what accepting writes; `null` when there is nothing to complete.
//
// The bracket wins where both could match, and it has to: `[kilnlab/kiln4py#1403]`
// is a handle containing a slash, and the reader who typed the bracket asked for
// the records.
function bodyToken(text, at) {
  const handle = openHandle(text, at);
  if (handle) {
    return {
      source: SUGGEST.linkable || [],
      from: handle.open,
      typed: handle.typed,
      lead: item => item.label || item.value,
      // Whatever was typed to close the link goes with it. `[some_doc_tit]()`
      // is the shape jcanton described typing, and inserting in front of that
      // tail would leave `[Title](task-0a1001)]()` behind the caret — the
      // feature writing the defect it was asked for.
      eats: /^\](\(\s*\))?/,
      wrap: item => '[' + linkText(item) + '](' + item.value + ')',
    };
  }
  const mention = openMention(text, at);
  if (mention) {
    return {
      source: SUGGEST.people || [],
      from: mention.from,
      typed: mention.typed,
      lead: item => item.value,
      eats: null,
      wrap: item => '@' + item.value,
    };
  }
  const ref = openRef(text, at);
  if (ref) {
    return {
      // Searched by `referencesFor`, which reads the plan's repositories and
      // `OPEN_REFS` as they are at that keystroke — so a popup that opened before
      // the server's answer landed reads the wider list on the next one.
      search: referencesFor,
      source: SUGGEST.repos || [],
      // The one shape whose vocabulary the server can widen.
      live: true,
      from: ref.from,
      typed: ref.typed,
      lead: item => item.value,
      eats: null,
      wrap: item => item.value,
    };
  }
  return null;
}

function attachBodyCompletion(surface) {
  // Two capabilities, and their absence is ordinary rather than news: the plain
  // box answers neither, so this is Ace's popup and nothing else's.
  if (!surface.caretBox || !surface.keys) return;

  const list = document.createElement('ul');
  const id = 'suggest-' + (++SUGGEST_N);
  list.className = 'suggest';
  list.id = id;
  list.hidden = true;
  list.setAttribute('role', 'listbox');
  list.setAttribute('aria-label', 'What this reference could point at');
  let matches = [];
  let active = -1;
  // What was just accepted, so that accepting it does not immediately offer it
  // again. A finished `org/repo#1877` is still a token this popup recognises —
  // it is the shape it completes — so the splice that inserts one fires the
  // input that reopens the list on it, and the reader is left choosing the thing
  // they have already chosen. Cleared by the next keystroke that changes the
  // token, which is what makes this a suppression of one redraw rather than a
  // mode. Null after a half reference, which is the one case where staying open
  // is the point.
  let settled = null;

  // Under the caret, in the page's coordinates — the list hangs off the body
  // for the reason every list here does, that an ancestor with `overflow` clips
  // one that does not. Above the caret when there is no room under it, which on
  // a 60vh box being typed in near the bottom of the window is the ordinary
  // case rather than the edge.
  function place() {
    const at = surface.caretBox();
    const under = innerHeight - at.bottom;
    const over = under < list.offsetHeight && at.top > under;
    list.style.left = (at.left + scrollX) + 'px';
    list.style.top = (over ? at.top + scrollY - list.offsetHeight
                           : at.bottom + scrollY) + 'px';
  }

  park(surface.el, list, () => { if (!list.hidden) place(); });

  function close() {
    if (list.hidden) return;
    list.hidden = true;
    list.replaceChildren();
    matches = [];
    active = -1;
  }

  function highlight(said) {
    [...list.children].forEach((item, i) => {
      item.classList.toggle('on', i === active);
      item.setAttribute('aria-selected', String(i === active));
    });
    if (said && active >= 0) announce(matches[active].label || matches[active].value);
  }

  function open() {
    const text = surface.text();
    const caret = surface.caret().from;
    const token = bodyToken(text, caret);
    if (!token) return close();
    // `kilnlab/kiln` is somebody reaching for a pull request, which is the moment
    // to find out which ones are open. The list it merges into is the one this
    // call is about to read, so a redraw is asked for.
    if (token.live) widenPullRequests(open);
    if (!token.source.length) return close();
    // Against the token's whole text and not `typed`, which a mention reads
    // after its `@`: `@bo` just written is `bo` typed, and was offered back.
    const whole = text.slice(token.from, caret);
    if (settled && settled.from === token.from && settled.typed === whole) {
      return close();
    }
    settled = null;
    // `said` is what was typed and `needle` is what can be searched for — the
    // same split `attachSuggest` and `betSearch` make, and the same failure it
    // prevents. `[` with NOTHING after it is the moment this popup exists for,
    // and the reader is owed every record; `[^`, a footnote, is a needle
    // `sought` has emptied, and the reader is owed nothing — before this it
    // popped eight records with the first preselected, so Enter spliced a link
    // into the document on the way to typing a footnote.
    const said = token.typed.trim();
    const needle = sought(said);
    matches = (token.search
      ? token.search(said).map(item => ({item, rank: 1}))
      : token.source
        .map(item => ({item, rank: found(needle, plain(item.value) + ' ' + plain(item.label))}))
        .filter(m => !said || m.rank))
      // Eight, so the cap throws matches away: substring before subsequence,
      // and the source's own order inside each tier. The same sort the field
      // combobox does, because a reader who has learned one of these lists has
      // learned the other.
      .sort((a, b) => a.rank - b.rank)
      .slice(0, 8)
      .map(m => m.item);
    if (!matches.length) return close();
    const opening = list.hidden;
    // What leads is what the person is typing: a title where a record is being
    // named, the reference itself where a pull request is. The other half is
    // beside it, quieter.
    //
    // **Built, not written as markup.** Every other list on these pages is an
    // `innerHTML` with `esc` around each value, and the census in
    // `test_injection.py` is what holds those honest — by running the shipped
    // script in node and handing what it assigns to `innerHTML` back to a
    // parser. This widget is out of that census's reach, because in node the
    // surface is a textarea and it returns before drawing anything. Where no
    // harness can watch, the construction has to be the guarantee rather than
    // half of it.
    list.replaceChildren(...matches.map((m, i) => {
      const item = document.createElement('li');
      item.id = `${id}-${i}`;
      item.setAttribute('role', 'option');
      item.dataset.value = m.value;
      const lead = token.lead(m);
      item.append(lead);
      const beside = lead === m.value ? m.label : m.value;
      if (beside) {
        const dim = document.createElement('span');
        dim.className = 'dim';
        dim.textContent = ' ' + beside;
        item.append(dim);
      }
      return item;
    }));
    active = 0;
    list.hidden = false;
    // After it is filled, because `place` measures how tall it is to decide
    // whether it fits under the caret.
    place();
    highlight(false);
    // **Said in words, once, when it appears.** The combobox attributes the
    // field completions carry go on the input they belong to, and the input
    // here is Ace's own hidden textarea, whose `aria-label` Ace rewrites —
    // writing `aria-controls` onto the editor host would be a claim about the
    // whole editor rather than about this popup. So the live region carries
    // what the tree would have: that the list is open, how many are in it, and
    // the three keys. Not on every keystroke after, because this filters as
    // somebody types and a live region that repeats itself per character is one
    // people turn off.
    if (opening) {
      announce(`${matches.length} match${matches.length === 1 ? '' : 'es'}. `
               + 'Arrow keys to choose, Enter to insert, Escape to dismiss.');
    }
  }

  function choose(item) {
    if (!item) return close();
    const text = surface.text();
    const at = surface.caret().from;
    const token = bodyToken(text, at);
    close();
    if (!token) return;
    const tail = token.eats && token.eats.exec(text.slice(at));
    const put = token.wrap(item);
    surface.splice(token.from, at + (tail ? tail[0].length : 0), put);
    surface.setCaret(token.from + put.length);
    // Announced, because the whole of what just happened is text appearing in a
    // box somebody is not looking at character by character.
    announce((item.label && item.label !== 'any pull request'
              ? item.label : item.value) + ' inserted.');
    // `kilnlab/kiln4py#` is half a reference and the number still has to be typed,
    // so the popup stays up to filter it — the same branch the field completion
    // takes, for the same reason. A whole one is finished, and the splice that
    // wrote it is about to fire the input that would offer it back.
    if (put.endsWith('#')) open();
    else settled = {from: token.from, typed: put};
  }

  // The editor scrolling moves the caret and does not move this list, and Ace's
  // scrolling is its OWN — it positions layers rather than scrolling an element,
  // so no DOM `scroll` event fires and the `park` follow handler above never
  // hears it. Measured: a list drawn and then scrolled past sat 80px up and to
  // the left of the caret it belonged to, on one run in three. `onScroll` is the
  // surface's answer to exactly this question and both surfaces have it.
  surface.onScroll(() => { if (!list.hidden) place(); });
  surface.onInput(open);
  // A caret that leaves the token closes the list, and one that moves inside it
  // refilters — `open` answers both, because `bodyToken` is what decides.
  // Guarded on the list being open so that clicking about in a document nobody
  // is writing a reference in does no work at all.
  surface.onCaret(() => { if (!list.hidden) open(); });
  // `focusout` and not `blur`: the caret is Ace's hidden textarea's and blur
  // does not bubble. The delay is what lets a click on the list win the race,
  // exactly as the field completions' does — and the `preventDefault` below
  // means the race is usually not run at all.
  surface.el.addEventListener('focusout', () => setTimeout(close, 150));
  list.addEventListener('mousedown', event => {
    const item = event.target.closest('li');
    if (!item) return;
    event.preventDefault();
    choose(matches[[...list.children].indexOf(item)]);
  });
  // Claimed only while the list is open, which is what lets this sit in front of
  // Ace's whole command table without taking a single key away from writing.
  surface.keys(key => {
    if (list.hidden) return false;
    if (key === 'esc') { close(); return true; }
    if (key === 'return') { choose(matches[active]); return true; }
    if (key === 'up' || key === 'down') {
      active = (active + (key === 'down' ? 1 : matches.length - 1)) % matches.length;
      highlight(true);
      return true;
    }
    return false;
  });
}

for (const input of document.querySelectorAll('[data-suggest]')) attachSuggest(input);
</script>
"""


# Every branch carries an `id`, and every `<dt>` that renders one of these carries
# a `<label for>` pointing at it. A `<dt>`/`<dd>` pair is a name and a value to a
# reader and nothing at all to the accessibility tree, so before this not one
# control on the detail page or the create page had a name.
_CONTROL = """
{% if f.type == "priority" %}
{#- The meter in front of the word, the same one the table draws in a cell —
    jcanton, 2026-08-20: "can we have the status and priority icons and colours
    also in the dropdowns for editing a record". The app's own picker
    (`rung_picker`), whose face is the chip the read view shows and whose list
    the page draws, so the meter is in it in every browser. -#}
{{ rungpick("priority", f.value, name=f.name, id=f.id, classes="field", disabled=f.disabled,
           extra={"aria-describedby": describedby,
                  "data-required-at": (f.gates or [])|join(' ')}) }}
{% elif f.type == "bool" %}
<input type="checkbox" name="{{ f.name }}" id="{{ f.id }}" data-type="bool" class="field"
       {% if describedby %}aria-describedby="{{ describedby }}"{% endif %}
       {% if f.disabled %}disabled{% endif %}
       {% if f.value %}checked{% endif %}>
{% elif f.type == "date" %}
<input type="date" name="{{ f.name }}" id="{{ f.id }}" data-type="date" value="{{ f.text }}"
       class="field"
       {% if describedby %}aria-describedby="{{ describedby }}"{% endif %}
       {% if f.disabled %}disabled{% endif %}
       {% if f.gates %}data-required-at="{{ f.gates|join(' ') }}"{% endif %}>
{% else %}
<input name="{{ f.name }}" id="{{ f.id }}" data-type="{{ f.type }}" value="{{ f.text }}"
       class="field" autocomplete="off"
       {% if describedby %}aria-describedby="{{ describedby }}"{% endif %}
       {% if f.placeholder %}placeholder="{{ f.placeholder }}"{% endif %}
       {% if f.disabled %}disabled{% endif %}
       {% if f.list %}data-suggest="{{ f.list }}"{% endif %}
       {% if f.gates %}data-required-at="{{ f.gates|join(' ') }}"{% endif %}>
{% endif %}
"""

# One script for both forms that carry a status. Written once because the create
# page and the detail page ask the same question of the same controls, and two
# copies of a validation courtesy is one copy that quietly stops matching.
_REQUIRED_JS = Markup(
    """
// The status a form with no status control is read as. Handed over from the
// model rather than typed here: `Record.status`'s default is the one place a new
// record's opening word is written, and this was a second copy of it — with
// `createRecord` on the create page a third — that would have gone on saying
// `shaping` after the ladder grew a rung below it, in silence, because the two
// scripts that read it only ever ask which labels to mark.
//
// A form has no status control when its kind does not read one (a product), and
// the gates at the opening status are empty either way, so nothing visible turns
// on the value. What turns on it is that a wrong word here is a word no
// `data-required-at` list contains, which marks nothing and says nothing.
const OPENS = """
    + json.dumps(Record.model_fields["status"].default)
    + """;

// The word printed beside a control, which is the word somebody is looking at.
// The `<dt>` holds the label and then the mark, so its first node is the name.
function labelOf(control) {
  const dt = control.closest('dd')?.previousElementSibling;
  return dt ? dt.childNodes[0].textContent.trim() : control.name;
}

// What the server refused a write with, in the words on this page. A Problem
// carries its field as an identifier because that is what marks the control;
// printing that identifier is how `person_weeks` ended up in a sentence under
// a label reading "Appetite (weeks)". The field is named by the same `labelOf`
// the form's own check uses, so the two refusals cannot drift apart.
function refusals(answer, status) {
  const problems = answer.problems || [];
  // The shell's `refusal`, which is the one place that knows a 409 answers with
  // a report rather than with a `detail` — creating a record against a moved
  // HEAD is a conflict like any other, and this line printed "refused" for it.
  if (!problems.length) return [refusal(answer, status)];
  return problems.map(problem => {
    // `CSS.escape` because the field arrives over the wire: an unescaped one
    // would be a malformed selector, and a DOMException here would swallow the
    // whole refusal rather than one line of it.
    const control = problem.field
      && document.querySelector(`[data-type][name="${CSS.escape(problem.field)}"]`);
    // `drawn` and not `message`: this is prose drawn into the page, beside a
    // form whose date boxes and whose "Why then" row read day-first. `message`
    // is the same sentence with its dates ISO, which is what the CLI and
    // `/api/index.json` take.
    return control ? `${labelOf(control)}: ${problem.drawn}` : problem.drawn;
  });
}

// Whether this form has switched off the gate on `field`: by the switch's own box
// where the form draws one (`review_waived`), and otherwise by what the record
// holds — `data-waived`, for `prs_waived`, which no box carries because answering
// the done-without-a-PR question is what sets it. `WAIVERS` is the shell's.
function waivedOn(form, field) {
  const switchName = WAIVERS[field];
  if (!switchName) return false;
  const control = form.querySelector(`[name="${switchName}"]`);
  if (control) return !!control.checked;
  return (form.dataset.waived || '').split(' ').includes(switchName);
}

// What the chosen status will make the server refuse this form without. Marked
// on the label rather than announced after a rejected save: which fields a
// status demands is the thing you need before you fill the form in, and the
// rules change under you the moment the status select does.
function markRequired(form) {
  const status = form.querySelector('[name=status]')?.value || OPENS;
  for (const control of form.querySelectorAll('[data-required-at]')) {
    // A waived field is the escape hatch from its rule, so honouring it here is
    // the difference between a mark and a nag.
    const demanded = control.dataset.requiredAt.split(' ').includes(status)
      && !waivedOn(form, control.name);
    if (demanded) control.setAttribute('aria-required', 'true');
    else control.removeAttribute('aria-required');
    const mark = control.closest('dd')?.previousElementSibling?.querySelector('.req');
    if (mark) mark.hidden = !demanded;
  }
}

// `change` and not `input`: the two controls that move the gates are a select
// and a checkbox, and both report on change. It listens on the form so a control
// that appears later — a kind switch unhides three — is covered without rewiring.
function watchRequired(form) {
  form.addEventListener('change', () => markRequired(form));
  markRequired(form);
}
"""
)


def _control_html(
    field: dict,
    *,
    ladder: str = "record",
    live: bool = True,
    shown: str | None = None,
    describedby: str = "",
) -> Markup:
    # Status is the one field whose control is not a box. It is the hill, and the
    # `<select>` that was here is gone rather than kept beside it: `render.py`'s
    # header already carries the note about what the same word in the same colour
    # twice costs, and a dropdown under a hill that sets the same field is that
    # note again with an extra control.
    #
    # The hidden input, and not the radios, is what the form serialises. `CONTROLS`
    # is `querySelectorAll('[data-type]')` keyed by `name`, so five radios sharing
    # one name would leave `ORIGINAL` holding a single entry and `changed()`
    # answering for whichever radio it read last. `markRequired` and the create
    # form's refusal both ask `[name=status]` for a value and neither has to know
    # that the thing behind it became a picture.
    #
    # `shown` is the word the picture draws; the input keeps the stored one. They
    # differ only on a locked control, where the state is derived from a link —
    # the read view already shows the derived word, and "pressing Edit moves
    # nothing" is a promise this row makes two comments up.
    if field["type"] == "status":
        return Markup(
            # No `.field`: that class is what `.record.editing .field { display:
            # block }` switches on, and a hidden input is the one control that must
            # not gain a box when the form opens. `CONTROLS` reads `[data-type]`,
            # which is the attribute that matters here.
            '<input type="hidden" name="{}" id="{}" data-type="text" value="{}" data-word="{}"{}>{}'
        ).format(
            field["name"],
            field["id"],
            field["value"],
            _human(field["value"]),
            # `disabled` on the input as well as no stops on the hill. The form's
            # own serialiser never sends an unchanged field, so this submits
            # nothing differently — it is the DOM saying what the page means, so
            # a test can ask the input rather than inferring the lock from an
            # absence of radios.
            Markup(" disabled") if not live else Markup(""),
            # Grouped by the control's own id. The static export puts every record
            # in one file, and one group name would have made four hundred records
            # share a single radio group — pressing a stop on one moves the ball on
            # all of them.
            _hill_html(
                shown if shown is not None else field["value"],
                ladder,
                live=live,
                control=True,
                group=f"hill-{field['id']}",
                describedby=describedby,
            ),
        )
    # Every branch takes it, not only the two fields that carry one today:
    # `aria-describedby` is a property of a control, and a template where
    # three of four branches silently drop it is the copy that goes stale the
    # day a fourth hint is written.
    return _fragment(_CONTROL, f=field, describedby=describedby)


def people_of(index: Index) -> list[str]:
    """Everybody this plan knows by login, sorted: what a person field offers and
    what an `@login` in a document is drawn as a mention for.
    """
    people: set[str] = set()
    # Records, not the plan: `reported_by` and `written_by` names belong in the
    # datalists like anybody else's.
    for record in index.records.values():
        for name in PEOPLE_FIELDS:
            value = getattr(record, name, None)
            people.update(value if isinstance(value, list) else [value] if value else [])
    # And everybody known without a record naming them yet: the roster, whoever
    # has a `people/` file, and whoever this server lets write. Built from the
    # records alone, plan-d's Owner offered `agnese` and not `jacopo` — jcanton,
    # 2026-10-10 — on a plan with no roster whose records had not yet named him,
    # which is the moment a typo is likeliest and the list most needed.
    people.update(index.known_people)
    people.update(index.icons)
    people.update(index.writers)
    # A login has no comma and no space in it. An early version of the table wrote
    # a whole comma-separated string into a list field, and the picker then offered
    # "jcanton, halungge" as if it were one person — garbage in the corpus became
    # garbage suggested to the next person, which is how it spreads.
    return sorted(p for p in people if p and "," not in p and " " not in p)


def _suggestions(index: Index, linkable: bool = False, live: bool = False) -> dict:
    """What already exists, offered rather than remembered.

    A reviewer who is not in this list is a typo far more often than a new
    colleague, and an id typed from memory is a dangling reference the validator
    will reject after the save rather than before it.

    `linkable` adds the list the body's link completion reads, and only the two
    pages that carry a body ask for it. See the key itself for why it is a
    second list rather than a wider `records`.
    """
    people = people_of(index)
    tags: set[str] = set()
    # Records, not the plan: an inbox record's tags belong in the datalists like
    # anybody else's.
    for record in index.records.values():
        tags.update(record.tags)
    tags = {g for g in tags if g and "," not in g}
    # {value, label}: the value is what gets written to the file, the label is the
    # human hint beside it. An id typed from memory is a dangling reference the
    # validator rejects after the save; offered, it cannot be mistyped at all.
    # The repositories the PLAN names, and nothing read out of the corpus. This
    # offered every reference some record already cited, and a repository for
    # each — jcanton, 2026-11-11, on why that was the wrong list: a pull request
    # cited by one record almost always belongs to that record and not the next,
    # and anything somebody had pasted into `prs:` came back as a suggestion,
    # which on icon4py's plan was a page of the knowledge base. A repository not
    # in `config/defaults.yaml` is typed in full; `referencesFor` in the page is
    # what turns `icon4py 1403` into `C2SM/icon4py#1403` for one that is.
    #
    # `prs` is the bare `owner/repo#` of each, for the table's menu, which
    # completes through a native datalist and a prefix and has nothing to run a
    # search with. The field and the body read `repos` and the live list.
    names = [repository_name(url) for url in index.repositories]
    return {
        "prs": [{"value": f"{r}#", "label": "pull request or issue"} for r in names],
        "repos": list(names),
        "people": [{"value": p, "label": ""} for p in sorted(people)],
        # Named `records`, filled from the PLAN, deliberately: these complete
        # `parent` and `depends_on`, and offering an issue or a note there
        # would offer an edge the model refuses.
        "records": [{"value": i, "label": e.title} for i, e in sorted(index.plan.items())],
        "tags": [{"value": t, "label": ""} for t in sorted(tags)],
        # Whether there is a server behind this page to ask what is open right
        # now. False on a rendered file, where `/api/prs` is a path to nothing —
        # said here rather than discovered by a fetch that fails, because a
        # completion is not the place to learn what kind of copy of the page you
        # are looking at.
        "live": live,
        # Every record, plan and inbox, for the one control that completes a
        # LINK rather than a field — jcanton, 2026-08-25, asked for issues and
        # notes to be linkable from a shaping document, which is the ordinary
        # case: a pitch cites the issue that started it.
        #
        # **A second list and not a wider `records`, and he asked for the
        # wider one.** Two things read `records` and both would break: `parent`
        # and `depends_on` would start offering an edge the model refuses (the
        # comment above says so and predates this), and the blob ships to
        # /table, /graph and /timeline, where an inbox id in the bytes is the
        # leak the exclusion sweep exists to catch. So the widening is here,
        # under its own name, and it reaches only the pages that draw a body.
        # One function still builds the whole blob, which is what "use that"
        # was asking for.
        **(
            {"linkable": [{"value": i, "label": e.title} for i, e in sorted(index.records.items())]}
            if linkable
            else {}
        ),
        # Newest first: the cycle being bet into is nearly always the latest
        # one, and the label is the window, because 37 means nothing and
        # "2026-08-24 → 2026-10-04" is the thing being agreed to.
        "cycles": [
            {
                "value": str(number),
                # In the app's own format, not the files': this label is read
                # by a person choosing a cycle from a popup, and every other
                # date they can see beside it is `dd.mm.YYYY`.
                "label": (
                    f"{_read_date(index.cycles[number][0])} → {_read_date(index.cycles[number][1])}"
                    if number in index.cycles
                    else "no dates"
                ),
            }
            for number in _newest_first(index, _cycle_numbers(index))
        ],
    }


def _cycle_numbers(index: Index) -> set[int]:
    """Every cycle the plan names.

    Three sets that are not the same set: the cycles with a record, the cycles
    config/cycles.yaml dates, and the cycles records point at. A page that asks
    only one of them loses exactly the cycle somebody is looking for — the one
    holding work with nothing written down behind it.
    """
    return (
        set(index.plans)
        | set(index.cycles)
        | {e.cycle for e in index.plan.values() if e.cycle is not None}
    )


def _newest_first(index: Index, numbers: set[int]) -> list[int]:
    """The undated first, then latest start first.

    By date and not by number, because a cool cycle's 9001 would otherwise sit
    above every proper cycle for ever. A cycle with no dates is one bet into
    before anybody planned it, which is the newest thing there is.
    """
    return sorted(
        numbers,
        key=lambda n: (n not in index.cycles, index.cycles.get(n, (date.min,))[0], n),
        reverse=True,
    )


_NO_ASIDE = Markup("")


# What is wrong with the plan, and how much of it is on screen — the far end of
# the search box's line on all three plan views.
#
# **One function because it was three copies and they had already come apart.**
# The table said "1 blocking problem on 1 record · 37 of 37 shown" in a row of
# its own; the graph said "37 of 37 shown" in the corner of the canvas and knew
# nothing about problems; the timeline said "37 of 37 drawn" beside its key, in a
# fourth word for the same thing. jcanton, 2026-08-25, asked for one row on all
# three, and one row means one spelling.
#
# `#context` is the graph's own extra sentence — how many nodes are faded because
# something on screen depends on them — and it is emitted everywhere and written
# only there. Empty is the honest state of it on the other two, and giving the
# graph a summary of its own to hold one span is how these three came apart the
# first time.
_SUMMARY = """
<div id="summary">
  {#- Two numbers, because the count is of problems and the link filters records:
      "3 blocking problems" opening a table of 2 rows is the exact way a count
      stops being believed. The second number is the one the link keeps its
      promise about. -#}
  {#- `none` from the server, because the count is of the whole plan and not of
      what the filters left — so on two of the three views nothing ever writes it
      again. The table's script re-toggles it after a save, which is when a
      record really can gain or lose a problem. Rendered rather than left to a
      script for the same reason the numbers are: a page that is right only once
      its JavaScript has run is a page that is wrong for a moment. -#}
  <a id="blockers"{% if not blockers %} class="none"{% endif %}
     href="?predicate=has_blocker"><strong id="blocker-count">{{
    blockers }}</strong> <span id="blocker-word">blocking problem{{
    "" if blockers == 1 else "s" }}{% if blockers %} on {{ blocked }} {{
    "record" if blocked == 1 else "records" }}{% endif %}</span></a> ·
  {# Both numbers are written by each view's script as well as rendered here.
     The second used to be the table template's alone, which was true until the
     page could add a row to the plan without reloading: creating one read
     "18 of 17 shown", and a count that contradicts itself inside one sentence
     is the whole of what a count is for.
     Neither delimiter here strips the whitespace around it, unlike every other
     comment in this file: the separator above is a lone middle dot at the end of
     its line, and eating that newline glues it to the digit — the bar read
     "0 blocking problems ·9". A comment must not be able to do that. #}
  <span id="shown" class="num">{{ total }}</span> of <span
    id="total">{{ total }}</span> shown<span id="context"></span></div>
"""


def _plan_blockers(index: Index) -> tuple[int, int]:
    """How many blocking problems the plan has, and on how many records.

    Plan members only, like every payload these views ship: the count links to a
    filter over the plan, and a blocker on an issue would inflate a number whose
    filter can never show the row — the count-versus-filter mismatch the table
    was already fixed for once, now shared by the two views that inherited the
    sentence.
    """
    blocking = [
        problem
        for problem in index.problems
        if problem.severity == "blocker" and problem.record_id in index.plan
    ]
    return len(blocking), len({problem.record_id for problem in blocking})


def _summary_html(index: Index, total: int, state: bool = False) -> Markup:
    """The count and the blocker link, for the far end of the control bar.

    `total` is what this view can draw rather than what the plan holds: the graph
    draws every planned record and the timeline draws only the ones with dates,
    and a timeline saying "37 of 37" over eleven bars is a number about a
    different page.

    `state` is the live region a view writes a receipt into, and it is a
    parameter because the graph and the cycle pages already have one in their
    commit bar — two elements cannot share an id. The table has no commit bar and
    is the one page that needs it here.
    """
    blockers, blocked = _plan_blockers(index)
    said = _fragment(_SUMMARY, blockers=blockers, blocked=blocked, total=total)
    if not state:
        return said
    return Markup('<span id="state" role="status"></span>') + said


def _facets_html(
    facets: dict,
    fields: tuple[str, ...] = _PLAN_FACETS,
    search: str = "Search titles, tags, PRs, people",
    aside: Markup = _NO_ASIDE,
    titles: dict[str, str] | None = None,
    summary: Markup = _NO_ASIDE,
) -> Markup:
    """The control bar, for any view that filters anything.

    One bar and one `matches()` in `_FILTER_JS`, rather than a copy per page: the
    table's dropdowns and the graph's have to mean the same thing, or a link
    somebody pasted filters differently depending on which view it opens in. The
    people page had written its own, over its own three fields, and had already
    drifted — same markup, a different search box.

    `titles` is what a value is called where the value itself is not a word: the
    Project menu's values are record ids, because that is what the filter matches
    and what the URL has to carry, and a menu of `proj-370001` asks a reader to
    know the plan by heart. Given per page rather than looked up here, because
    this function is handed facets and not an index — the people page's three
    fields have no titles at all.

    `aside` rides at the far end of the search box's line. It is here rather than
    on each page because the sentence a view writes about itself was a full row on
    every one of them, and a row above the drawing is the most expensive place on
    these pages to put twelve words.

    `summary` rides at the very end of it — the blocker count and how much of the
    plan is on screen, which the three plan views now say in one place and one
    wording. See `_summary_html`; the people page and the records list pass none,
    because neither counts problems and both draw a count of their own.
    """
    return _fragment(
        _FACETS,
        facets=facets,
        fields=fields,
        search=search,
        aside=aside,
        titles=titles or {},
        summary=summary,
    )


def _offered_templates(index: Index) -> list[dict[str, str]]:
    """What the editor's Template button offers: one body per kind that has one.

    Only the kinds this plan has switched on, off `index.kinds` — the set the
    create form's kind picker is drawn from. A template is named by its kind, so
    offering a product's skeleton on a plan with products switched off is a menu
    naming a thing that plan does not have. `blank` is not one: inserting nothing
    is not a choice a menu should offer, and the empty body it stood for on the
    create form is what switching to a kind with no template now gives.

    One list for both pages that draw the bar — the record page (and with it the
    create form) and the slide editor — handed to `attachEditing` by each. Not
    shipped inside the shared block below: the table and the cycle page inline
    that block too, and draw no bar for the list to be offered from.
    """
    return [
        {"kind": kind, "label": _human(kind), "text": TEMPLATES[kind]}
        for kind in KINDS
        if kind in index.kinds and TEMPLATES.get(kind)
    ]


def _combobox_html(index: Index | None, linkable: bool = False, live: bool = False) -> Markup:
    """The suggestion data and the widget that filters it, for any page with inputs.

    `linkable` is "this page has a document being written in it", which is the
    record page and the create form and nothing else. `live` is "there is a
    server behind this page", which is every served page and no rendered file.
    Each decides one key of the blob — see `_suggestions`.
    """
    data = (
        _suggestions(index, linkable, live)
        if index
        else {
            "people": [],
            "records": [],
            "tags": [],
            "prs": [],
            "repos": [],
            "cycles": [],
            "linkable": [],
            "live": False,
        }
    )
    return _fragment(
        _COMBOBOX,
        suggest=data,
        max_body_bytes=MAX_BODY_BYTES,
        history_art=HISTORY_MARKS,
        draw_art=DRAWING_ART,
        size_art=DRAWING_SIZE_MARKS,
        template_art=TEMPLATE_ART,
    )
