// Run a rendered page's own <script> blocks and report every string they hand
// to innerHTML.
//
// Four of the injection defects this repository shipped were in markup that no
// rendered file contains: a table row, a tooltip, a combobox option and a
// roster row are all built by script at runtime, so a test that greps the page
// sees nothing. jsdom would do this, but a dev dependency downloaded from npm
// is a network fetch and a node_modules in a repository whose whole premise is
// that nothing is fetched — so this is a DOM shim that is exactly as big as the
// four scripts need and no bigger. It is not a browser and does not pretend to
// be one, and the markup the scripts produce goes back to the caller as *text*,
// to be parsed and judged by the same census the pages get. A shim that judged
// its own output would be a shim that could be wrong in the direction that
// matters.
//
// The same shim answers a second kind of question: what a write path *does*
// when the server says no. Those defects — a conflict report printed as
// "refused", a 500 that left Save disabled for ever, a typo that dropped
// somebody from a cycle — are not in any markup either, and they need three
// things a census does not: the page's own elements to query, a scripted
// answer from `fetch`, and a clock the test controls. Hence the options below.
// Without them the driver behaves exactly as it always did.
//
// Usage: node drive.js  < {"html": page, "expression": "...", "options": {...}}
// Options: {page: true}      the page's markup is parsed, so document queries
//                            answer from it instead of from a phantom;
//          {replies: [...]}  {status, json} or {status, text} per fetch, in
//                            order — a `text` that is not JSON rejects
//                            `response.json()`, exactly as a 500 does.
//                            {reject: "message"} makes the FETCH ITSELF reject
//                            rather than answer, which is the only way to drive
//                            a dropped connection: a scripted 500 exercises the
//                            `!response.ok` arm and says nothing at all about
//                            the `catch`, and eleven write paths had no `catch`
//                            under a green suite for exactly that reason.
//          {health: [...]}   what `/api/health` answers, one body per ask in
//                            order, the quiet day once the list runs out.
//          {prStates: {...}} what `/api/pr-states` answers; nothing to offer
//                            by default.
//          {parked: [...]}   what `/api/parked` answers; nothing by default.
//          {me: {...}}       what `/api/me` answers; a stranger on a GitHub
//                            server, `{org: 'kilnlab'}`, by default.
//          {storage: {...}}  localStorage starts holding these; "denied" makes
//                            reading the property itself throw, the way a
//                            private window and a blocked-cookies policy do —
//                            and it denies both stores, because one policy does.
//          {session: {...}}  the same for sessionStorage: what the TAB was
//                            already holding when this page opened, which is how
//                            a record page is asked what view it came from.
//          {here: "/t?x=1"}  the address the page is at; `/` by default.
//          `__reloads()`     how many times the page asked for `location.reload()`,
//                            which node cannot perform and a test has to be able
//                            to read.
//          `__hide()`, `__show()`  the tab going into the background and back.
//          `__streams()`     {opened, open} count of the page's event streams,
//                            and `__drop()` closes every open one from the
//                            server's side, as Cloud Run does at five minutes.
//          {socket: true}    a `WebSocket` the expression drives by hand,
//                            through `__socket.opened()`, `__socket.hear(frame)`,
//                            `__socket.refused(code, reason)` and
//                            `__socket.sent()`. Absent by default, which is
//                            the reader whose browser refuses the upgrade.
// The expression may be async; its promise is awaited, and one that never
// settles comes back as settled: false rather than as an empty answer.
// Prints {written: [...innerHTML strings...], value: <expression result>,
//         errors: [...], calls: [...requests...], settled: <bool>,
//         stored: {...localStorage as the run left it...},
//         tabbed: {...sessionStorage as the run left it...}} as JSON.

'use strict';

const vm = require('node:vm');
const nodeCrypto = require('node:crypto');

// --------------------------------------------------------------------------
// A very small HTML parser, so that a script which sets innerHTML and then
// walks the result — the combobox highlights its options, the cell editor finds
// the input it just wrote — keeps working. Its output is never asserted on.
// --------------------------------------------------------------------------

const VOID = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
  'link', 'meta', 'param', 'source', 'track', 'wbr']);

// The five names an escaper in this repository can emit, plus every numeric
// reference. `esc` (the shell) writes four of them and markupsafe writes those
// four as `&#34;`/`&#39;` instead, and `&#128465;` is in two templates — so a
// shim that hands text back undecoded answers `Ann&#39;s note` where a browser
// answers `Ann's note`. That is not a cosmetic difference: `ORIGINAL_BODY` is
// the marker the editor's `mine`/`theirs` branch is decided by, and it is
// compared for equality against the room's text, which has never been escaped.
// A named table and not an HTML entity list, because these are the only names
// this application produces and a list nobody derives goes stale — the numeric
// forms are general because they are a syntax rather than a vocabulary.
const NAMED = {amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' '};

function decoded(text) {
  return text.replace(/&(#\d+|#[xX][0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*);/g, (whole, ref) => {
    if (ref[0] === '#') {
      const point = ref[1] === 'x' || ref[1] === 'X'
        ? parseInt(ref.slice(2), 16) : parseInt(ref.slice(1), 10);
      // Beyond the last code point is not a character reference, it is text
      // that looks like one. Handing it to `fromCodePoint` is a RangeError.
      return Number.isFinite(point) && point <= 0x10ffff ? String.fromCodePoint(point) : whole;
    }
    // A name this application never writes stays as it was typed, which is what
    // a browser does with `&frobnicate;` too.
    return ref in NAMED ? NAMED[ref] : whole;
  });
}

// The elements whose *content* is their value, rather than an attribute. This
// is the whole list in HTML: everything else carries `value=`, which
// `setAttribute` below already reflects.
const CONTENT_IS_VALUE = new Set(['TEXTAREA', 'OPTION']);

function parseFragment(html, owner) {
  const root = {children: [], text: ''};
  const stack = [root];
  const token = /<\/?([a-zA-Z][-\w]*)((?:[^>"']|"[^"]*"|'[^']*')*)>|([^<]+)/g;
  let match;
  while ((match = token.exec(html)) !== null) {
    const [whole, tag, rest, text] = match;
    const top = stack[stack.length - 1];
    if (text !== undefined) {
      top.text = (top.text || '') + text;
      continue;
    }
    if (whole.startsWith('</')) {
      for (let i = stack.length - 1; i > 0; i--) {
        if (stack[i].tagName === tag.toUpperCase()) { stack.length = i; break; }
      }
      continue;
    }
    const element = new Element(tag, owner);
    for (const attr of (rest || '').matchAll(/([-\w:]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>]*))?/g)) {
      const value = decoded((attr[2] || '').replace(/^["']|["']$/g, ''));
      element.setAttribute(attr[1], value);
    }
    element.parentNode = top === root ? owner : top;
    top.children.push(element);
    if (!VOID.has(tag.toLowerCase()) && !whole.endsWith('/>')) stack.push(element);
  }
  // The words between the tags. A browser has them, and a page mode that did
  // not would make `#state` read as empty however much had been announced into
  // it — which is the one thing several of these tests are about.
  for (const element of root.children) settle(element);
  return root.children;
}

function settle(element) {
  if (element.text) element.textContent = decoded(element.text);
  // A `<textarea>`'s value IS its content — there is no `value` attribute to
  // reflect — and this copied the content into `textContent` alone. So a parsed
  // editing surface answered `''` to `.value` where a browser answers the
  // record's body, and in page mode `ORIGINAL_BODY` was therefore always empty.
  // That flips `welcomed()`'s `mine` from false to true on every first
  // connection, which is the one branch in this feature that can lose unsaved
  // work: the harness reported the draft path being taken over a page where
  // nobody had typed. Two of the last three rounds were misled by this file.
  //
  // `'value' in attributes` and not a truth test on it: `<option value="">`
  // means an empty value, and a falsy check would give that option its label
  // instead — which is the "any" row at the top of three of this app's filters.
  if (CONTENT_IS_VALUE.has(element.tagName) && !('value' in element.attributes)) {
    element.value = element.textContent;
  }
  for (const child of element.children) settle(child);
}

// --------------------------------------------------------------------------
// Selectors: tag, #id, .class, [attr], [attr=value], and comma-separated lists.
// --------------------------------------------------------------------------

function matchesOne(element, selector) {
  const parts = selector.trim().split(/(?=[.#[])/).filter(Boolean);
  return parts.every(part => {
    if (part.startsWith('#')) return element.id === part.slice(1);
    if (part.startsWith('.')) return element.classList.contains(part.slice(1));
    if (part.startsWith('[')) {
      const [, name, , value] = /\[([-\w]+)(=["']?([^\]"']*)["']?)?\]/.exec(part) || [];
      if (!name) return false;
      const held = element.getAttribute(name);
      return value === undefined ? held !== null : held === value;
    }
    // A descendant combinator is written in the pages ("#roster tr[data-login]")
    // but only ever against the document, which answers with a stub — so the
    // last simple selector is all that has to match here.
    return element.tagName === part.toUpperCase();
  });
}

// A descendant combinator, checked against the ancestors rather than dropped.
// With the page parsed, `#bets tbody tr` and `#roster tr` are two different sets
// of rows on the same page, and a matcher that read only the last simple
// selector answered with all of them.
function matchesComplex(element, selector) {
  const parts = selector.trim().split(/\s+/);
  if (!matchesOne(element, parts.pop())) return false;
  let want = parts.pop();
  let at = element.parentNode;
  while (want && at) {
    if (at instanceof Element && matchesOne(at, want)) want = parts.pop();
    at = at.parentNode;
  }
  return !want;
}

function selectorMatches(element, selector) {
  return selector.split(',').some(one => matchesComplex(element, one));
}

// The one thing a real querySelector does that this shim must not skip: refuse a
// selector that is not one. A page that builds `[data-login="${login}"]` out of
// typed text hands the browser an unterminated string the moment somebody's name
// holds a quote, and the browser throws — which is how the Add button on the
// cycle page comes to do nothing at all. A shim that shrugged at it would let
// that bug pass as working code.
function checkSelector(selector) {
  // Backslash escapes first, or `CSS.escape` — the fix for exactly this bug —
  // would look like the bug: it turns a quote into `\"`, which is a quote that
  // does not end anything and must not be counted as one.
  const bare = String(selector).replace(/\\./g, '');
  const count = character => (bare.match(character) || []).length;
  if (count(/"/g) % 2 || count(/'/g) % 2 || count(/\[/g) !== count(/\]/g)) {
    throw new SyntaxError(`'${selector}' is not a valid selector`);
  }
}

// The tag a phantom should claim, so that `closest('td')` answers with a TD.
function lastTag(selector) {
  const word = /([a-zA-Z][-\w]*)\s*(?:[.#[][^,]*)?$/.exec(selector.split(',')[0].trim());
  return word ? word[1] : 'div';
}

// --------------------------------------------------------------------------
// The elements themselves.
// --------------------------------------------------------------------------

const WRITTEN = [];

class Element {
  // `phantom` is the difference between an element the page really has and one
  // the shim invented because a script asked the document for it. A phantom
  // answers every further query with another phantom, so a chain like
  // `document.querySelector('.scroll').querySelector('svg')` keeps going
  // instead of throwing three lines into a script whose interesting part is
  // three hundred lines down. A real element — one `createElement` made, or one
  // `innerHTML` parsed — answers honestly, including with null, which is what
  // the cell editor asks of the cell it is about to fill.
  constructor(tag, owner, phantom) {
    this._phantom = !!phantom;
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.attributes = {};
    this.dataset = {};
    // A plain object takes `style.width = …`, which is most of what these pages
    // do, and not `style.setProperty('--sticky-1', …)` — which the table calls
    // while it measures its frozen columns, halfway down a script whose second
    // half is every write path on the page.
    this.style = {setProperty() {}, removeProperty() {}, getPropertyValue: () => ''};
    this.parentNode = null;
    this.ownerDocument = owner;
    this.hidden = false;
    this.value = '';
    this.textContent = '';
    this.selectedOptions = [];
    this._html = '';
    this._listeners = {};
    const self = this;
    this.classList = {
      add(...names) { names.forEach(n => self._classes().add(n)); self._writeClasses(); },
      remove(...names) { names.forEach(n => self._classes().delete(n)); self._writeClasses(); },
      toggle(name, on) {
        const held = self._classes();
        if (on === undefined ? held.has(name) : !on) held.delete(name); else held.add(name);
        self._writeClasses();
      },
      contains(name) { return self._classes().has(name); },
    };
  }

  _classes() {
    if (!this._classSet) this._classSet = new Set((this.className || '').split(/\s+/).filter(Boolean));
    return this._classSet;
  }

  _writeClasses() {
    this.attributes.class = [...this._classes()].join(' ');
  }

  get className() { return this.attributes.class || ''; }
  set className(value) { this.attributes.class = String(value); this._classSet = null; }

  get id() { return this.attributes.id || ''; }
  set id(value) { this.attributes.id = String(value); }

  // Reflected, as a browser does: `refreshDrawing` re-stamps a picture by setting
  // `.src`, and a test reads what the page now asks for off the attribute.
  get src() { return this.attributes.src || ''; }
  set src(value) { this.attributes.src = String(value); }

  get innerHTML() { return this._html; }
  set innerHTML(value) {
    this._html = String(value);
    WRITTEN.push(this._html);
    this.children = parseFragment(this._html, this.ownerDocument);
    for (const child of this.children) child.parentNode = this;
  }

  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === 'class') this._classSet = null;
    // The three attributes a browser reflects into a property that page scripts
    // read: an `<input value="0.5">` in the roster answers 0.5 to `.value`, the
    // conflict box the table renders with `hidden` starts out hidden, and
    // `.name` is the key every field a save sends is filed under — without it
    // the detail page's PATCH carried one field called "undefined".
    if (name === 'value') this.value = String(value);
    if (name === 'hidden') this.hidden = value !== 'false';
    if (name === 'name') this.name = String(value);
    if (name.startsWith('data-')) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      this.dataset[key] = String(value);
    }
  }

  getAttribute(name) {
    return name in this.attributes ? this.attributes[name] : null;
  }

  removeAttribute(name) { delete this.attributes[name]; }
  hasAttribute(name) { return name in this.attributes; }

  addEventListener(type, handler) { (this._listeners[type] ||= []).push(handler); }
  removeEventListener() {}

  dispatchEvent(event) {
    event.target = event.target || this;
    for (const handler of this._listeners[event.type] || []) handler.call(this, event);
    const named = 'on' + event.type;
    if (typeof this[named] === 'function') this[named].call(this, event);
    return true;
  }

  _descendants() {
    return this.children.flatMap(child => [child, ...child._descendants()]);
  }

  querySelector(selector) {
    checkSelector(selector);
    const found = this._descendants().find(el => selectorMatches(el, selector));
    if (found) return found;
    return this._phantom ? new Element(lastTag(selector), this.ownerDocument, true) : null;
  }

  querySelectorAll(selector) {
    checkSelector(selector);
    return this._descendants().filter(el => selectorMatches(el, selector));
  }

  // The table's own views, which the cycle page's betting table reads through.
  get tBodies() { return this._descendants().filter(el => el.tagName === 'TBODY'); }
  get rows() { return this._descendants().filter(el => el.tagName === 'TR'); }
  get cells() { return this.children.filter(el => el.tagName === 'TD' || el.tagName === 'TH'); }

  closest(selector) {
    checkSelector(selector);
    let at = this;
    while (at) {
      if (at instanceof Element && selectorMatches(at, selector)) return at;
      at = at.parentNode;
    }
    return this._phantom ? new Element(lastTag(selector), this.ownerDocument, true) : null;
  }

  // A string is a node here, because it is one in a browser. `ParentNode.append`
  // takes strings and turns each into a Text node, and the editor's conflict
  // report leans on that — it appends a sentence and then, only when there is
  // one, a `<details>` holding the draft. Against a shim that assumed every
  // argument was an object this threw `Cannot create property 'parentNode' on
  // string` and stopped the whole script: two tests about a socket giving up
  // failed, neither of them about a conflict report. Same shape as the missing
  // `prepend` below, and the same lesson — a shim that implements half of a
  // standard pair fails on the line the other half is called, a long way from
  // the page that called it.
  //
  // The text goes into `textContent` rather than into `children`, because that
  // is where this shim keeps an element's own text (see `childNodes`, which
  // synthesises the leading text node from it).
  append(...nodes) {
    for (const node of nodes) {
      if (typeof node === 'string') { this.textContent = (this.textContent || '') + node; continue; }
      node.parentNode = this;
      this.children.push(node);
    }
  }

  appendChild(node) { this.append(node); return node; }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }

  // Move a node to a new place among its siblings, which is what a reorder IS.
  // Missing entirely, and its absence is why the deck's rail — the one surface
  // on that page anybody can write from — could not be driven at all: both the
  // drag and the Alt+Arrow path insert the held thumbnail before another one,
  // and a shim without this stops on that line with the write never attempted.
  // Same shape as the missing `prepend` above, and the same lesson.
  //
  // It detaches first, because that is what the DOM does and because a reorder
  // that left the node where it was as well would report an order holding one id
  // twice — which is exactly what `save()` deduplicates against, so a shim that
  // produced it would hide the guard it is there to exercise.
  insertBefore(node, before) {
    const was = this.children.indexOf(node);
    if (was !== -1) this.children.splice(was, 1);
    const at = before ? this.children.indexOf(before) : -1;
    if (at === -1) this.children.push(node);
    else this.children.splice(at, 0, node);
    node.parentNode = this;
    return node;
  }

  // The other end of `append`, and it was missing. The status bar is built at
  // both ends of a row a page may have put something in the middle of, so the
  // page reaches for the standard pair — and a shim that has one and not the
  // other is a shim that stops the whole script on the line the second is
  // called, which is what it did: eleven tests about drafts and rooms failed on
  // `bar.prepend is not a function`, none of them about a status bar.
  prepend(...nodes) {
    const text = nodes.filter(n => typeof n === 'string').join('');
    if (text) this.textContent = text + (this.textContent || '');
    const kids = nodes.filter(n => typeof n !== 'string');
    for (const node of kids) node.parentNode = this;
    this.children.unshift(...kids);
  }

  // A structural copy. The icon picker is the one place these pages clone rather
  // than build: the row it just chose already holds the exact `<svg>` the server
  // would send back, so the new mark is a node this page rendered instead of a
  // string crossing an escaping boundary. Without this the shim stopped inside
  // `chooseRow`, one line after the write it was there to test and with the write
  // already sent — a driver failure that looks exactly like a page bug.
  cloneNode(deep) {
    const copy = new Element(this.tagName, this.ownerDocument);
    copy.attributes = {...this.attributes};
    copy.dataset = {...this.dataset};
    copy.textContent = this.textContent;
    copy.hidden = this.hidden;
    copy.value = this.value;
    if (deep) {
      copy.children = this.children.map(child => {
        const under = child.cloneNode(true);
        under.parentNode = copy;
        return under;
      });
    }
    return copy;
  }

  // The record page's quiet refresh swaps what it reads out of a fetched copy of
  // itself, element for element, and leaves every element it does not name where
  // it is with its listeners. Missing, and the swap stopped on its first line.
  // `remove` below stays a no-op: pages call it on paths these tests already
  // drive, and making it real is a change worth its own evidence.
  replaceWith(...nodes) {
    const parent = this.parentNode;
    const at = parent ? parent.children.indexOf(this) : -1;
    if (at === -1) return;
    const kids = nodes.filter(node => typeof node !== 'string');
    for (const node of kids) {
      const was = node.parentNode;
      if (was && node !== this) {
        const from = was.children.indexOf(node);
        if (from !== -1) was.children.splice(from, 1);
      }
      node.parentNode = parent;
    }
    parent.children.splice(parent.children.indexOf(this), 1, ...kids);
    this.parentNode = null;
  }

  insertAdjacentElement(_where, node) { node.parentNode = this.parentNode; return node; }
  insertAdjacentHTML(_where, html) { WRITTEN.push(String(html)); }
  // A no-op, and a page that takes an element out is not asked about here: a
  // removed element stays where it was. `redrawRecord`'s removal of the derived
  // fact rows is asked of Chrome instead
  // (`test_a_derived_row_the_plan_drops_leaves_the_page_in_chrome`). Made real,
  // this changes what every page script that calls it leaves behind, under a
  // suite that has only ever run against the no-op.
  remove() {}
  focus() {}
  blur() {}
  select() {}
  setSelectionRange() {}
  scrollIntoView() {}
  getBoundingClientRect() { return {top: 0, left: 0, width: 100, height: 100, bottom: 0, right: 0}; }
  // Empty, and that is the honest answer: this shim has no layout, so nothing in
  // it has a box. The shell asks before measuring the window into a page's one
  // sized box, and takes an empty list to mean "not laid out" — which is exactly
  // the state a run in here is in. Without the method at all the shell's script
  // stopped on a TypeError instead, taking the two lines after it with it.
  //
  // **It answers that for every element, which makes two functions no-ops in
  // here.** The gutter's `drawGutter` and the room's `drawSeats` both open with
  // `if (!area.getClientRects().length) return;` — "a box nothing is drawing has
  // no rows to sit on" — so under this shim neither ever draws anything. A test
  // written for either one in here would pass without executing the code it is
  // about, which is the vacuous green this file has produced three times. Line
  // numbers and seat bands are asked of Chrome, through `tests/browser.py`.
  getClientRects() { return []; }
  // The graph measures its labels against a canvas before it draws anything, so
  // without this the script stops above every line that saves a dependency.
  getContext() {
    return {font: '', measureText: text => ({width: String(text).length * 7})};
  }
  get firstElementChild() { return this.children[0] || null; }
  // The sibling after this one, which is what a reorder inserts before.
  //
  // Missing, and its absence did not stop any script: it read as `undefined`,
  // which `insertBefore` takes as "put it at the end" — so the deck's
  // Alt+ArrowDown appeared to work and sent the held slide to the BOTTOM of the
  // rail instead of down one. A shim that answers wrongly is worse than one that
  // throws, because the wrong answer is the one a test writes itself around.
  //
  // Elements only, which is exact here rather than approximate: this shim keeps
  // an element's own text in `textContent` and not as child nodes, so there are
  // no text siblings for a real `nextSibling` to have stepped over.
  //
  // Its `nextElementSibling` twin is still absent, deliberately. Two shipped
  // loops walk that one — the shell's heading scan and the mermaid caption
  // check — and both are written to stop at the first falsy answer, so giving it
  // one changes what they do on every page this shim runs. That is a change
  // worth making on its own evidence and not as a side effect of the deck.
  get nextSibling() {
    const kin = this.parentNode ? this.parentNode.children : [];
    const at = kin.indexOf(this);
    return at === -1 ? null : kin[at + 1] || null;
  }
  get previousElementSibling() { return null; }
  get childNodes() { return [{textContent: this.textContent}, ...this.children]; }
  get parentElement() { return this.parentNode; }
  contains() { return false; }
  setPointerCapture() {}
  matches(selector) { return selectorMatches(this, selector); }
}

// --------------------------------------------------------------------------
// The document. By default it knows nothing about the page except its script
// blocks: getElementById hands back a fresh stub for anything it has not been
// told about, and document.querySelector does the same, because a script asking
// the document for `#rows tbody` must get something it can write to or nothing
// downstream of it ever runs. An *element* asking its own children answers
// honestly from what innerHTML put there, which is what the cell editor needs.
//
// In page mode the markup is parsed and the document answers from it, honestly
// and including with null — which is what a test about a roster, a banner or a
// live region needs, since none of those is something a script wrote.
// --------------------------------------------------------------------------

function makeDocument(inlined, markup) {
  const byId = new Map();
  const bySelector = new Map();
  // The page, when the caller asked for it. A question about what a script
  // writes is answered by phantoms; a question about what it does to the page it
  // is on is not — `document.querySelectorAll('input.rate')` IS the roster, and
  // a shim that answers [] there tests nothing at all.
  let root = null;
  const document = {
    documentElement: null,
    body: null,
    activeElement: null,
    createElement(tag) { return new Element(tag, document); },
    createTextNode(text) { return {textContent: text}; },
    createDocumentFragment() { return new Element('fragment', document); },
    // **`const E = document.createRange()` is the third statement of the
    // vendored datepicker.** It runs at the top of that bundle rather than
    // inside a function, so without this the library throws before it defines
    // anything and every page with a date field came back with one more error
    // than it has — which is four tests in `tests/test_editor.py` asserting
    // `not answer["errors"]`, red for a reason that is not theirs.
    //
    // Parsed with this file's own parser and not stubbed: the library builds its
    // whole popup through `createContextualFragment`, and a fragment that always
    // comes back empty is a shim that would report a working calendar as a card
    // with nothing in it.
    createRange() {
      return {
        createContextualFragment(html) {
          const fragment = new Element('fragment', document);
          fragment.children = parseFragment(html, document);
          for (const child of fragment.children) child.parentNode = fragment;
          return fragment;
        },
      };
    },
    getElementById(id) {
      // Asked of the page every time, and never remembered. A script that writes
      // to `innerHTML` replaces the elements inside it, and a remembered answer
      // is an element that is no longer on the page: the table rebuilds its whole
      // body on every draw and the sticky row at the bottom of it is rebuilt with
      // it, so a shim that kept the first answer was reading and writing a
      // detached node while the page in front of the reader said something else
      // entirely. That is precisely the defect this had to be able to see, and it
      // could not see it — the cache made the check pass vacuously.
      const real = root && root._descendants().find(element => element.id === id);
      if (real) return real;
      // In page mode a miss is a miss, the way it is in a browser: the pages
      // ask for `#over` and `#strangers` and then check what came back. The
      // exception is a `<script type=application/json>` payload — `#suggest`,
      // `#payload` — which has been lifted out of the markup to be run and is
      // still on the page as far as the page is concerned.
      if (root && !inlined.has(id)) return null;
      // Phantoms and payloads stay remembered: a script asking twice for the
      // furniture it is about to write into has to get the same box back.
      if (!byId.has(id)) {
        const element = new Element('div', document, true);
        element.id = id;
        if (inlined.has(id)) element.textContent = inlined.get(id);
        byId.set(id, element);
      }
      return byId.get(id);
    },
    querySelector(selector) {
      checkSelector(selector);
      if (root) return root.querySelector(selector);
      // A selector that both descends and filters on an attribute value is a
      // page asking whether one particular record is already on screen —
      // `#roster tr[data-login="ann"]`. The shim never parsed the page, so the
      // honest answer is no, and answering "yes, here is an element" would stop
      // the cycle page adding the row this test exists to look at. Everything
      // else is furniture the script is about to write into, and gets a phantom.
      if (/\s/.test(selector.trim()) && /\[[-\w]+\s*=/.test(selector)) return null;
      if (!bySelector.has(selector)) {
        bySelector.set(selector, new Element(lastTag(selector), document, true));
      }
      return bySelector.get(selector);
    },
    querySelectorAll(selector) {
      if (!root) return [];
      checkSelector(selector);
      return root.querySelectorAll(selector);
    },
    // Visible, and only `__hide()` and `__show()` change that, because a hidden
    // tab is one that lets its connections go
    hidden: false,
    visibilityState: 'visible',
    _listeners: {},
    addEventListener(type, handler) { (document._listeners[type] ||= []).push(handler); },
    removeEventListener() {},
    dispatchEvent(event) {
      for (const handler of document._listeners[event.type] || []) handler(event);
      return true;
    },
  };
  if (markup !== null) {
    root = new Element('body', document);
    // Not `innerHTML`: that is the very thing the census reads, and the page
    // arriving in it would drown every string the scripts wrote.
    root.children = parseFragment(markup, document);
    for (const child of root.children) child.parentNode = root;
  }
  document.documentElement = new Element('html', document, true);
  document.body = new Element('body', document, true);
  return document;
}

// --------------------------------------------------------------------------

async function run(html, expression, options) {
  const inlined = new Map();
  const scripts = [];
  for (const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
    const [, attributes, source] = match;
    const id = (/\bid\s*=\s*["']([^"']+)["']/.exec(attributes) || [])[1];
    if (/type\s*=\s*["']application\/json["']/i.test(attributes)) {
      if (id) inlined.set(id, source);
      continue;
    }
    scripts.push(source);
  }

  const document = makeDocument(
    inlined,
    // Everything but the scripts: they have already been taken out to be run,
    // and the parser would take a `</div>` inside a template literal for markup.
    options.page ? html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, ' ') : null,
  );
  // A browser's `document.title` is always a string: the `<title>`'s text, in
  // either mode. Absent, it was `undefined`, and the export's record page, which
  // reads it at load, threw on a line no browser can throw on.
  document.title = decoded((/<title>([\s\S]*?)<\/title>/i.exec(html) || [])[1] || '');
  const listeners = {};

  // What the server said, in order, and what was asked of it. A write path is
  // mostly a set of answers to a refusal, and a `fetch` that always says yes can
  // only test the half where nothing goes wrong.
  const calls = [];
  const replies = (options.replies || []).slice();
  const healths = (options.health || []).slice();
  const me = options.me || {org: 'kilnlab'};

  function answer(url, init) {
    // The shell asks `/api/me` on every page load, to draw who is signed in.
    // That is not the write path any of these tests are about: recorded, it
    // shifts every assertion about `calls` by one, and answered from `replies`
    // it eats the refusal the test scripted for the save. Answered here, signed
    // out, which is what a driven page with no session is — unless the test
    // says who the page is, which is how the corner itself is asked about.
    if (String(url) === '/api/me') {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(me),
        text: () => Promise.resolve(JSON.stringify(me)),
      });
    }
    // And the shell's pile banner asks `/api/health` once at load, for the
    // same reason and with the same answer shape: recorded, it shifts every
    // assertion about `calls` by one; answered from `replies`, it eats the
    // refusal a test scripted for its save. The quiet day — no pile, nothing
    // parked — unless the test scripted `health` answers. Those exist because
    // the banner's WIRING (the load-time read, the minute poll, the landed
    // re-ask) can only be proved by a page that meets a loud pile without the
    // test touching `showPile` or `readPile` — replacing `fetch` whole runs
    // too late for the read the page makes at load.
    // And `/api/pr-states`, which the table and the record page ask once at load
    // on a plan that names repositories: the third read of its kind, answered
    // here for the reason the two above are — scripted, it took the reply a test
    // wrote for its save. Nothing disagrees with GitHub unless the test says so.
    // And `/api/parked`, which a laptop's corner asks on every health reading
    // and its record page once: answered here for the reason the reads above
    // are, so how many of them happen does not decide which reply a save gets.
    // Nothing parked unless the test says so.
    if (String(url) === '/api/parked') {
      const body = options.parked || [];
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(body),
        text: () => Promise.resolve(JSON.stringify(body)),
      });
    }
    if (String(url) === '/api/pr-states') {
      const body = options.prStates || {records: {}, pending: false};
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(body),
        text: () => Promise.resolve(JSON.stringify(body)),
      });
    }
    if (String(url) === '/api/health') {
      const body = healths.shift() || {ok: true, head: '', version: '', unpushed: 0,
                                       oldest_unpushed_age: null, parked: 0, detail: null};
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve(body),
        text: () => Promise.resolve(JSON.stringify(body)),
      });
    }
    calls.push({
      url: String(url),
      method: (init && init.method) || 'GET',
      body: init && init.body !== undefined ? String(init.body) : null,
    });
    const next = replies.shift() || {};
    // The connection went: wifi dropped, the laptop slept, the tab was offline
    // before the press. A browser answers that by REJECTING the fetch, with a
    // `TypeError` — never with a status — so nothing about the `!response.ok`
    // arm can be reached from here, and a page with no `catch` loses the whole
    // gesture in silence. Recorded in `calls` first, because the request really
    // was made: what a test needs to know is that it went out and came back with
    // nothing, and dropping it would make a rejected write indistinguishable
    // from one that was never sent.
    //
    // A `TypeError` of the PAGE's realm, not this file's: a page that asks
    // `error instanceof TypeError` is asking its own intrinsic, and one made out
    // here answers false where every browser answers true (`AGENTS.md`, "a shim
    // is a realm"). Looked up at call time, by when `context` exists.
    if (next.reject !== undefined) {
      const PageTypeError = vm.runInContext('TypeError', context);
      return Promise.reject(new PageTypeError(String(next.reject)));
    }
    const status = next.status === undefined ? 200 : next.status;
    const text = next.text !== undefined
      ? String(next.text)
      : JSON.stringify(next.json === undefined ? {} : next.json);
    return Promise.resolve({
      ok: status < 400,
      status,
      // Parsed from the body it was actually given, so a plain-text 500 rejects
      // here exactly as it does in a browser. That rejection is the defect: it
      // took the page's Save with it.
      //
      // By the PAGE's `JSON`, for the `TypeError` reason above. Cytoscape's
      // `data(object)` asks `object.constructor === Object`, and an object parsed
      // out here answers false, so the graph's repaint set nothing and said it
      // had: every node kept its old status under a test that called it redrawn.
      json: () => new Promise((resolve, reject) => {
        try { resolve(vm.runInContext('JSON', context).parse(text)); } catch (error) {
          reject(error);
        }
      }),
      text: () => Promise.resolve(text),
      // The body as the page would hand it on, e.g. a drawing to its PUT
      blob: () => Promise.resolve(text),
    });
  }

  // Where the page believes it is standing, split the way a browser splits it.
  const here = String(options.here || '/');
  // The fragment first, as a URL is read: `/?a=1#id` has the query `?a=1`.
  const [hereAddress, hereFragment] = here.split('#');
  const hereHash = hereFragment === undefined ? '' : '#' + hereFragment;
  const [herePath, hereRest] = hereAddress.split('?');
  const hereQuery = hereRest === undefined ? '' : '?' + hereRest;
  const location = {
    search: hereQuery, pathname: herePath, hash: hereHash, href: 'http://localhost' + here,
    reload: () => { reloads += 1; },
  };
  // `replaceState` moves the address, as it does in a browser. It was a no-op,
  // which was true of nothing a test asked until a page began reading its own
  // address back after writing it: a view re-stamps where "back" goes every
  // time it writes a query into the address (`stampOrigin`), and under a no-op
  // that stamp would name the address the page was opened at — the defect it was
  // written to fix — and the test for it would pass with the fix deleted.
  // Resolved against the current address the way a browser resolves it, so a
  // bare `?q=x` keeps the path.
  const history = {
    state: null,
    replaceState(state, title, url) {
      history.state = state;
      if (url === undefined || url === null) return;
      const moved = new URL(String(url), location.href);
      location.pathname = moved.pathname;
      location.search = moved.search;
      location.hash = moved.hash;
      location.href = moved.href;
    },
    pushState() {},
  };

  // Storage, in the three states a browser really has: empty, already holding
  // something, and denied. The third is the one worth having — a denied browser
  // does not answer null, it THROWS, and it throws on the `localStorage`
  // property itself rather than on the method call, which is why it is a getter
  // below and not a stub whose methods raise. A page that guards `getItem` and
  // not the property is still dead at its first read.
  //
  // Both stores, because the pages use both and one policy denies both: cookies
  // blocked takes `sessionStorage` with it, and a shim that offered a working
  // one would be a shim in which the record page's back link is never the thing
  // that breaks. They are separate maps for the same reason a browser keeps
  // them separate — a tab's store and a browser's store hold different things
  // and outlive different events.
  //
  // A real store and not a black hole: what a page writes it can read back, and
  // what it wrote comes home in the answer, which is how a test says what a
  // draft was saved *as*.
  const denied = options.storage === 'denied';
  const shelf = start => {
    const held = new Map(Object.entries(denied ? {} : start || {}));
    return [held, {
      getItem: key => (held.has(String(key)) ? held.get(String(key)) : null),
      setItem: (key, value) => { held.set(String(key), String(value)); },
      removeItem: key => { held.delete(String(key)); },
    }];
  };
  const [held, storage] = shelf(options.storage);
  const [tabHeld, tabStorage] = shelf(options.session);

  // A socket, driven by hand, and only when a test asks for one. The room's
  // whole protocol is frames in and frames out, so a shim that delivered them on
  // its own would be a shim deciding the order — and the order is where two of
  // this feature's defects lived. `__socket.opened()` fires the open the page
  // waits for, `__socket.hear(frame)` delivers one, and `__socket.sent()` is
  // every frame the page put on the wire, parsed. `__socket.made()` is how many
  // sockets the page has constructed, which is how a reconnect is seen.
  const wire = {sent: [], live: null, made: 0};
  class DriverSocket {
    constructor(url) {
      this.url = String(url);
      // Open on arrival: nothing in this shim is asynchronous, and a page that
      // could not send until a later tick would be a page this cannot drive.
      this.readyState = DriverSocket.OPEN;
      this.onopen = this.onmessage = this.onerror = this.onclose = null;
      wire.live = this;
      wire.made += 1;
    }
    send(data) { wire.sent.push(String(data)); }
    // A close ALWAYS carries an event, because a browser's does — `code` and
    // `reason` are the only thing a page has to tell a refusal from a drop, and
    // a shim that handed over nothing made every close look like the same close.
    // 1005 is what a browser reports for a close nobody gave a code to, which is
    // what `socket.close()` from the page is.
    close(code, reason) {
      this.readyState = DriverSocket.CLOSED;
      if (this.onclose) this.onclose({code: code || 1005, reason: reason || ''});
    }
  }
  const streams = [];
  function visibility(hidden) {
    document.hidden = hidden;
    document.visibilityState = hidden ? 'hidden' : 'visible';
    document.dispatchEvent(new DriverEvent('visibilitychange'));
  }

  DriverSocket.CONNECTING = 0;
  DriverSocket.OPEN = 1;
  DriverSocket.CLOSING = 2;
  DriverSocket.CLOSED = 3;

  // Queued, not run. A timer that fired by itself would set a page's autosave
  // going against an answer nobody scripted; `__tick()` runs what is pending, so
  // a test about a timer — the live region re-sets a repeated message on one —
  // says when the clock moves.
  const timers = new Map();
  const intervals = new Map();
  let ticket = 1;

  class DriverEvent {
    constructor(type, init) {
      this.type = type;
      this.defaultPrevented = false;
      Object.assign(this, init || {});
    }
    // Recorded, because on one of these events the call IS the behaviour: a row
    // says a drop may land on it by calling `preventDefault` on `dragover` and
    // refuses by not calling it. A shim that swallowed the call could not tell a
    // table that accepts every drop from one that accepts the legal ones, which
    // is the entire question about a move.
    preventDefault() { this.defaultPrevented = true; }
    stopPropagation() {}
  }

  let reloads = 0;
  const sandbox = {
    document,
    console,
    // Only what a V8 context does not already have. `Object`, `Array`, `String`,
    // `Map` and the rest are intrinsics of the context `vm` builds, and handing
    // this realm's copies in shadows them — which is invisible until a library
    // asks a value which realm it came from. Yjs asks exactly that:
    // `text.constructor === String` is how `YText.insert` tells a string from an
    // embed, and a string made inside the context answers with the context's
    // `String`, not with the one passed in here. Every insert was therefore
    // stored as a one-unit embed with no text in it, `toString()` skipped it,
    // and the page's document quietly stopped following the textarea — a defect
    // of the shim that would have read as a defect of the editor.
    URLSearchParams, URL,
    setTimeout: (fn, delay) => {
      timers.set(ticket, {fn, delay: Number(delay) || 0});
      return ticket++;
    },
    clearTimeout: id => { timers.delete(id); },
    // Every pending timer, soonest first, and the count for a test that wants to
    // say how many were left behind.
    __tick: () => {
      const due = [...timers.values()].sort((one, two) => one.delay - two.delay);
      timers.clear();
      for (const timer of due) timer.fn();
      return due.length;
    },
    __pending: () => timers.size,
    // Queued like the timeouts and never self-firing, for the same reason —
    // but recorded now rather than swallowed: the shell's pile poll is wiring
    // whose deletion a test has to be able to notice, and a `setInterval` that
    // returned 0 made a page with the poll indistinguishable from a page
    // without it. `__interval()` is the test saying the period elapsed once;
    // kept out of `__tick` so no existing clock test starts an autosave it
    // never scripted an answer for.
    setInterval: (fn, delay) => {
      intervals.set(ticket, {fn, delay: Number(delay) || 0});
      return ticket++;
    },
    clearInterval: id => { intervals.delete(id); },
    __interval: () => {
      const due = [...intervals.values()];
      for (const timer of due) timer.fn();
      return due.length;
    },
    requestAnimationFrame: () => 0,
    // Its pair, which was missing: a page that coalesces work onto a frame
    // cancels the frame when a timer beats it to the work, and a bare
    // identifier that is not on the sandbox is a ReferenceError that stops
    // the script on the line it appears in.
    cancelAnimationFrame: () => {},
    Event: DriverEvent,
    CustomEvent: DriverEvent,
    // A fetched page, parsed into a document of its own the way the deck's
    // `refresh` and the betting table's read one: queries
    // answer from that markup, and a miss is a miss. Its scripts are taken out
    // first, as they are from the page itself, because they are not run and the
    // parser would read a `</div>` inside a template literal as markup.
    DOMParser: class {
      parseFromString(text) {
        // A JSON payload is on the fetched page as far as a script is concerned,
        // the way `run` treats the page's own: lifted out and still answerable
        // by id, because the landing list reads its rows and stamps from one.
        const inlined = new Map();
        const markup = String(text).replace(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi,
          (all, attributes, source) => {
            const id = (/\bid\s*=\s*["']([^"']+)["']/.exec(attributes) || [])[1];
            if (id && /type\s*=\s*["']application\/json["']/i.test(attributes)) {
              inlined.set(id, source);
            }
            return ' ';
          });
        return makeDocument(inlined, markup);
      }
    },
    EventSource: class {
      constructor() {
        this.onmessage = this.onerror = null;
        this.closed = false;
        streams.push(this);
      }
      close() { this.closed = true; }
    },
    // How many event streams the page has opened and how many are still open
    __streams: () => ({opened: streams.length, open: streams.filter(one => !one.closed).length}),
    // Cloud Run closing every open stream at its request timeout. A browser
    // reports that as an error and reconnects unless the page closes the stream.
    __drop: () => {
      for (const one of streams.filter(each => !each.closed)) if (one.onerror) one.onerror({});
    },
    __hide: () => visibility(true),
    __show: () => visibility(false),
    fetch: answer,
    // `reload` counts rather than navigating: node has no page to fetch, and a
    // reload is a claim a test needs to make — "the read view under this editor
    // is the server's HTML and is now out of date, so go and get it again".
    // Reachable as `__reloads()`.
    // Where the page believes it is standing. `/` unless a test says otherwise,
    // which is what every run before this one was driven at — and named by the
    // one claim that is about the address itself: a view stamps the page you
    // were on, so that a filtered table is what a record page sends you back to
    // and not the bare view.
    location,
    __reloads: () => reloads,
    history,
    localStorage: storage,
    sessionStorage: tabStorage,
    // Yjs's lib0 reads `crypto.subtle` and binds `crypto.getRandomValues` at the
    // top of the module with nothing guarding either, so the detail page's
    // editor now stops on its fourth line without one. node's real one is handed
    // through rather than faked: a client id that is not actually random is a
    // document that collides with another tab's, which is the one failure a CRDT
    // cannot recover from.
    crypto: nodeCrypto.webcrypto,
    btoa: value => Buffer.from(value, 'binary').toString('base64'),
    atob: value => Buffer.from(value, 'base64').toString('binary'),
    // node's own, handed through rather than faked: the status bar weighs the
    // document in UTF-8 bytes against the ceiling a save is refused at, and a
    // hand-rolled counter here would be a second implementation of the one
    // arithmetic this repository has already got wrong in two index spaces. A
    // bare identifier that is not on the sandbox is a ReferenceError that stops
    // the script on the line it appears in — which is what this was: the whole
    // detail-page editor died on `new TextEncoder()`, three lines in, and eleven
    // tests about drafts and rooms failed for a reason none of them was about.
    TextEncoder,
    // Its pair, for the same reason: the shell reads the edits a laptop's link
    // carries with it, and without one that read threw, was caught as a link
    // with nothing in it, and asked nothing — exactly what a browser does not do.
    TextDecoder,
    // No `WebSocket` unless `{socket: true}` asks for one, and the default is
    // the point: this shim is then the reader whose browser refuses the socket —
    // a `file://` copy, a proxy that drops the upgrade, a session that may not
    // write — and every test that drives the editor without it is a test that
    // the page degrades to exactly what it was. Asked for, it is `DriverSocket`
    // above and the test moves every frame itself.
    matchMedia: () => ({matches: false, addEventListener() {}, addListener() {}}),
    // **The datepicker takes its two listener methods off `EventTarget.prototype`
    // and calls them with `.call(element, …)`**, at the top of the bundle rather
    // than inside a function, so without a class here the whole library throws
    // on line 25 and every page with a date field came back with one more error
    // than it has.
    //
    // Written here and NOT handed in from node's own realm, which does have an
    // `EventTarget`: the methods would then be the real ones, `this` would be
    // one of this file's `Element`s rather than a real EventTarget, and every
    // call would throw `Illegal invocation` — the realm mistake this file's
    // header is about, arriving by a door nobody had used yet. These two work
    // on an `Element`, because `_listeners` is where `Element` keeps them and
    // `dispatchEvent` is what reads it back.
    EventTarget: class {
      addEventListener(type, handler) { ((this._listeners ||= {})[type] ||= []).push(handler); }
      removeEventListener() {}
    },
    // The deck's rail marks which slide the reader has scrolled to, and it does
    // that by observing the sheets. A no-op recorder rather than nothing at all:
    // a bare identifier the sandbox has not got is a ReferenceError that stops
    // the script on the line it appears in, and `new IntersectionObserver` is
    // near the TOP of the deck's one script — above the drag handlers, above the
    // keyboard reorder, above `save()`. So the deck's entire write path was
    // unreachable from here, which is why the one change this branch made to
    // that page shipped with nothing driving it.
    //
    // It never fires, and it is not meant to. What a test asks of this page is
    // what a drop or an Alt+Arrow does; neither of those is a scroll, and a
    // stub that invented intersections would be answering a question nobody
    // asked in a shim that is not a viewport.
    IntersectionObserver: class {
      constructor(callback) { this.callback = callback; }
      observe() {}
      unobserve() {}
      disconnect() {}
    },
    // The same bargain for the calendar, which watches the document at load so
    // that a popup parked on the body goes when its date box does
    // (`dropOrphans`). Missing, it threw on the calendar's first lines on every
    // page that carries one. It never fires: whether a replaced row takes its
    // popup with it is asked in Chrome, by
    // `test_replacing_a_tbody_takes_its_calendars_with_it`.
    MutationObserver: class {
      constructor(callback) { this.callback = callback; }
      observe() {}
      disconnect() {}
      takeRecords() { return []; }
    },
    getComputedStyle: () => ({getPropertyValue: () => ''}),
    // The escape the pages reach for when a selector has to hold typed text.
    CSS: {escape: value => String(value).replace(/[^\w-]/g, c => '\\' + c)},
    // Every browser has one, and the shell reads its platform at load to write
    // ⌘ or Ctrl. Without it the shell's script threw there, and every `let`
    // after that line stayed uninitialised, which the later scripts reported as
    // a TDZ on `roomSlack` rather than as the missing global. No `clipboard`,
    // as in a page the browser has not granted it to.
    navigator: {platform: 'Linux x86_64'},
    innerWidth: 1280,
    innerHeight: 800,
    // How far the page has been scrolled. The suggestion popup is parked on the
    // body and positioned in page coordinates, so it reads these — and a bare
    // identifier that is not on the sandbox is a ReferenceError, which would have
    // stopped the script at the line the popup is built on.
    scrollX: 0,
    scrollY: 0,
    addEventListener(type, handler) { (listeners[type] ||= []).push(handler); },
    removeEventListener() {},
    dispatchEvent(event) {
      for (const handler of listeners[event.type] || []) handler(event);
      return true;
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  sandbox.self = sandbox;
  if (options.socket) {
    sandbox.WebSocket = DriverSocket;
    sandbox.__socket = {
      opened: () => { if (wire.live && wire.live.onopen) wire.live.onopen(); },
      hear: frame => { wire.live.onmessage({data: JSON.stringify(frame)}); },
      // The server turning this socket away, which is a close and never a frame:
      // a refusal that is accepted and then closed carries its reason in the
      // close event, and there is no other way for one to reach a page.
      refused: (code, reason) => {
        if (!wire.live) return;
        // CLOSED before the close event, as a browser has it: a page that asks
        // the socket whether it is open from inside its own `onclose` — or any
        // time after — must not be told yes.
        wire.live.readyState = DriverSocket.CLOSED;
        if (wire.live.onclose) wire.live.onclose({code, reason});
      },
      // Parsed, because every frame this application sends is JSON and a test
      // asserting on strings would be asserting on key order.
      sent: () => wire.sent.map(one => JSON.parse(one)),
      made: () => wire.made,
    };
  }

  const context = vm.createContext(sandbox);
  if (denied) {
    // Defined from inside the context, not with `Object.defineProperty` on the
    // sandbox out here: a throwing getter placed on the sandbox is swallowed by
    // node's global proxy and the name comes back as merely undefined, which is
    // a different failure from the one browsers make. Run in here it throws on
    // the property access — `localStorage`, `window.localStorage`, either — with
    // the error a denied browser raises.
    new vm.Script(
      "for (const store of ['localStorage', 'sessionStorage'])" +
      " Object.defineProperty(globalThis, store, {configurable: true," +
      " get() { throw new Error('SecurityError: The operation is insecure.'); }});"
    ).runInContext(context);
  }
  const errors = [];
  for (const source of scripts) {
    try {
      new vm.Script(source).runInContext(context, {timeout: 20000});
    } catch (error) {
      // Expected and deliberate. This shim is not a browser, so a page script
      // reaches for something it has not got sooner or later; a function
      // declaration is instantiated before any of that runs, so the thing under
      // test is defined either way. The caller asserts it got markup back,
      // which is what proves the run went far enough to matter.
      // The message as well as the line: `evalmachine.<anonymous>:69` alone says
      // nothing about which of the shim's gaps a page fell into.
      const where = error && error.stack ? error.stack.split('\n')[0] : '';
      errors.push(`${String(error)} at ${where}`);
    }
  }

  let value = null;
  let settled = true;
  try {
    value = new vm.Script(`(${expression})`).runInContext(context, {timeout: 20000});
    if (value && typeof value.then === 'function') {
      // A write path that hangs is one of the defects, not a driver failure:
      // `response.json()` on a plain-text 500 used to leave the cycle page's
      // `flush()` unresolved for ever, with Save disabled behind it. Raced
      // rather than awaited, so that comes back as an answer instead of as a
      // process that produced no output at all.
      const WAITING = {};
      let alarm = null;
      const raced = await Promise.race([value, new Promise(resolve => {
        alarm = setTimeout(() => resolve(WAITING), 2000);
      })]);
      // Held open by the alarm until it fires — nothing else is pending when the
      // page's promise is stuck, and a process that just ends prints nothing at
      // all — then cleared, so a run that settled at once does not wait for it.
      clearTimeout(alarm);
      settled = raced !== WAITING;
      value = settled ? raced : null;
    }
  } catch (error) {
    errors.push('expression: ' + String(error && error.message ? error.message : error));
  }
  return {written: WRITTEN, value, errors, calls, settled,
    stored: Object.fromEntries(held), tabbed: Object.fromEntries(tabHeld)};
}

let input = '';
process.stdin.setEncoding('utf-8');
process.stdin.on('data', chunk => { input += chunk; });
process.stdin.on('end', async () => {
  // Everything arrives on stdin, the expression and the options included. Linux
  // caps one argv string at 128 KiB (`MAX_ARG_STRLEN`) and macOS does not, so a
  // reply carrying a whole page went green on a laptop and answered `Argument
  // list too long: 'node'` on CI.
  const asked = JSON.parse(input);
  const answer = await run(asked.html, asked.expression || 'null', asked.options || {});
  // Written and then left to drain. `process.exit` here truncates the answer on
  // a pipe, and the table's is a hundred kilobytes of markup.
  process.stdout.write(JSON.stringify(answer));
});
