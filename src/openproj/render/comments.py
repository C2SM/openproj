"""The review panel on a record page: every thread, and the words they are on.

Drawn here, in Python, through autoescaped Jinja, and nowhere else. The page's
script never builds a card: after a write it asks `GET /api/comments/{id}` for
this same markup and swaps it in, so the escaping boundary for a comment is the
one every other piece of a record page goes through. See
`design/review-comments.md` for the shape of the thing and `comments.py` for
the file and the anchoring.
"""

from __future__ import annotations

from markupsafe import Markup

from ..comments import Comments, Located, located, open_count, with_suggestion
from ..model import Record, _read_date
from .controls import _QUERY_JS
from .env import _compiled
from .markdown import _markdown
from .shell import Links

# How much of a quote a card shows before it trails off. The whole quote is on
# the page already, highlighted; the card only has to say which words.
QUOTE_SHOWN = 160


def threads_of(record: Record, comments: Comments | None) -> list[Located]:
    return located(comments or Comments(), record.body)


def marks_of(threads: list[Located]) -> list[tuple[int, int, str]]:
    return [(*item.span, item.thread.id) for item in threads if item.span is not None]


def _shortened(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= QUOTE_SHOWN else flat[: QUOTE_SHOWN - 1] + "…"


# The section and what is inside it, apart: a refresh swaps the inside and keeps
# the element, so the page's handle on it and its `hidden` survive the swap.
_PANEL = """
<section id="comments" class="comments" aria-labelledby="comments-heading"
         data-record="{{ record_id }}" data-open="{{ open }}"{% if hidden %} hidden{% endif %}>
{{ inside }}
</section>
"""

_PANEL_INSIDE = """
  <h2 id="comments-heading">Comments</h2>
  {#- The search box speaks the language the plan's boxes speak, over threads
      rather than records (jcanton, 2026-12-10). Drawn with the rest of the
      inside, so a record with no threads has no box to search nothing with;
      a refresh carries what was typed across the swap. The count is the live
      region and not the page's `#state`, which is where Save says it saved. -#}
  {% if threads %}
  <div class="hint cm-search">
    <span class="cm-findwrap">
      <label for="cm-find" class="sr-only">Search the comments</label>
      <input type="search" id="cm-find" data-keys="search" placeholder="Search comments"
        autocomplete="off">
      <button type="button" class="cm-unfind" aria-label="Clear the search"
        title="Clear the search" hidden>×</button>
    </span>
  </div>
  {#- Its own line: beside the box, a sentence about a half-typed `by:` took the
      line's width from the box until there was no box left to type in. -#}
  <p class="cm-why" role="status" hidden></p>
  {% endif %}
  {% if may_write %}
  {#- A group and not a form: the record page is one <form>, and a parser drops a
      <form> start tag met inside another, so this one never existed in a browser
      and with it went every way to start a thread. -#}
  {#- `data-keys` here keeps `c` in the shortcut sheet for anybody who may
      comment: the line of instructions that carried it is gone (jcanton,
      2026-12-10, "cleaner overall"). -#}
  <div class="cm-form cm-new-whole" role="group" aria-labelledby="cm-whole-label"
       data-keys="comment">
    <label id="cm-whole-label" for="cm-whole">Comment on the whole record</label>
    <textarea id="cm-whole" name="body" rows="2" autocomplete="off"></textarea>
    <button type="button" class="cm-whole-go">Comment</button>
  </div>
  {% endif %}
  {% if not threads %}<p class="cm-empty">No comments yet.</p>{% endif %}
  {% for item in threads if item.state != "resolved" %}{{ card(item) }}{% endfor %}
  {% if resolved %}
  <details class="cm-resolved-fold">
    <summary>{{ resolved|length }} resolved</summary>
    {% for item in resolved %}{{ card(item) }}{% endfor %}
  </details>
  {% endif %}
"""

_CARD = """
{%- set thread = item.thread -%}
<article class="cm-thread" id="thread-{{ thread.id }}" data-thread="{{ thread.id }}"
         data-state="{{ item.state }}" tabindex="-1"
         {%- if thread.suggestion is not none %}
         data-suggestion="{{ thread.suggestion }}"{% endif %}
         {%- if thread.anchor %} data-quote="{{ thread.anchor.quote }}"{% endif %}
         {%- if item.lines %} data-lines="{{ item.lines[0] }} {{ item.lines[1] }}"{% endif %}
         {%- if item.place %} data-place="{{ item.place|join(' ') }}"{% endif %}>
  {% if thread.anchor %}
  <blockquote class="cm-quote">
    {% if item.state == "open" -%}
    <button type="button" class="cm-goto" aria-label="Show these words in the document">
      {{- shortened(thread.anchor.quote) }}</button>
    {%- else %}{{ shortened(thread.anchor.quote) }}{% endif %}
  </blockquote>
  {% endif %}
  {% if item.state == "outdated" %}
  <p class="cm-outdated">Outdated — as of <code>{{ thread.anchor.commit[:7] }}</code>, line
    {{ thread.anchor.line }}. The words it was on have changed.</p>
  {% endif %}
  {% if thread.suggestion is not none %}
  <div class="cm-suggestion" aria-label="Suggested change">
    <del>{{ thread.anchor.quote if thread.anchor else "" }}</del>
    <ins>{{ thread.suggestion }}</ins>
  </div>
  {% endif %}
  {% for one in thread.comments %}
  {#- What Edit opens. The opening comment of a suggestion is edited with its
      ```suggestion block, as on GitHub, and the server splits it back out. -#}
  <div class="cm-comment" id="comment-{{ one.id }}" data-comment="{{ one.id }}"
       data-raw="{{ with_suggestion(thread.suggestion, one.body)
                    if loop.first and thread.anchor and thread.suggestion is not none
                    else one.body }}">
    <div class="cm-body doc">{{ rendered(one.body) }}</div>
    <div class="cm-head">
      <p class="cm-by"><strong>{{ one.by }}</strong>
        <time datetime="{{ one.at.isoformat() }}">{{ day(one.at) }}</time>
        {%- if one.edited %} · edited{% endif %}</p>
      {#- Under the words, so a suggestion's diff and its reason read as one
          thing (jcanton, 2026-12-09). Every action in one `⋯` beside it:
          a row of buttons under every comment was most of the panel. The first
          comment's carries the thread's actions too. A `<details>` and buttons,
          not a `role="menu"`, which would promise arrow keys this does not
          have; it is how the footer folds its own overflow away. -#}
      {% if may_write %}
      <details class="cm-menu">
        <summary aria-label="Actions on {{ 'this thread' if loop.first else 'this comment' }}"
                 title="Actions">⋯</summary>
        <div class="cm-menu-items">
          {% if loop.first and not thread.resolved %}
          <button type="button" class="cm-reply">Reply</button>
          {% if item.state == "open" and thread.suggestion is not none %}
          <button type="button" class="cm-accept">Accept suggestion</button>
          {% endif %}
          <button type="button" class="cm-resolve">Resolve</button>
          {% endif %}
          <button type="button" class="cm-edit">Edit</button>
          <button type="button" class="cm-delete">Delete
            {{- ' thread' if loop.first else ' comment' }}</button>
        </div>
      </details>
      {% endif %}
    </div>
  </div>
  {% endfor %}
  {% if thread.resolved %}
  <p class="cm-resolution">{{ "Accepted" if thread.resolved.how == "accepted" else "Resolved" }}
    by {{ thread.resolved.by }} · {{ day(thread.resolved.at) }}</p>
  {% endif %}
</article>
"""


def comments_panel(
    record_id: str,
    threads: list[Located],
    links: Links,
    may_write: bool,
    hidden: bool = True,
    inside_only: bool = False,
) -> Markup:
    """Every thread on one record, in the panel's order, as one `<section>` —
    or only what goes inside it, which is what a refresh swaps in."""
    card_template = _compiled(_CARD)

    def card(item: Located) -> Markup:
        return Markup(
            card_template.render(
                item=item,
                may_write=may_write,
                shortened=_shortened,
                day=lambda when: _read_date(when.date()),
                rendered=lambda text: _markdown(text, links),
                with_suggestion=with_suggestion,
            )
        )

    inside = Markup(
        _compiled(_PANEL_INSIDE).render(
            threads=threads,
            resolved=[item for item in threads if item.state == "resolved"],
            card=card,
            may_write=may_write,
        )
    )
    if inside_only:
        return inside
    return Markup(
        _compiled(_PANEL).render(
            record_id=record_id,
            open=sum(item.state != "resolved" for item in threads),
            hidden=hidden,
            inside=inside,
        )
    )


def comments_toggle(count: int) -> Markup:
    return Markup(
        '<button type="button" id="comments-toggle" class="cm-toggle" aria-controls="comments"'
        ' aria-expanded="false" data-keys="comments">Comments <span class="cm-n">{}</span>'
        "</button>"
    ).format(count)


# The panel's behaviour. Every card and every highlight is the server's markup:
# after any write this asks `GET /api/comments/{id}` and swaps the answer in. The
# only elements built here are the short-lived forms, and they are built with
# `textContent`, never with markup. Every write is one POST through `reviewWrite`,
# which tells the shell a write is in the air so its own news is not reported
# back as somebody else's.
COMMENTS_JS = Markup(
    r"""
<script>
(() => {
"""
    # The query language, inside this function and not beside it: its `const`s
    # and its `class QueryError` are top-level lexical names, and a second
    # classic script declaring one of them on a page is a SyntaxError that
    # takes that whole script with it. Scoped here, the record page holds one
    # copy and nothing else on it can collide.
    + _QUERY_JS
    + r"""
const REVIEW = document.getElementById('comments');
if (!REVIEW) return;
const RECORD = REVIEW.dataset.record;
const ARTICLE = REVIEW.closest('article.record');
const TOGGLE = document.getElementById('comments-toggle');
const WRITES = !!REVIEW.querySelector('.cm-new-whole');
const REVIEW_KEY = 'openproj.comments.shown';
// The head the panel and the highlighted body were drawn at. Anchors are asked
// for against it, because that is the body the reader is selecting in.
let reviewHead = (ARTICLE.querySelector('[name=base_commit]') || {}).value || '';
const reading = () => ARTICLE.querySelector('.doc.read');

// Whether the reader has the panel open, and whether it is drawn: not in Write
// alone, where the box is the whole of the page (jcanton, 2026-12-09), and back
// as they left it in Write and preview or the reading view.
let reviewWanted = false;
function drawReview() {
  const open = reviewWanted && !ARTICLE.classList.contains('view-edit');
  if (REVIEW.hidden === !open && ARTICLE.classList.contains('with-comments') === open) return;
  REVIEW.hidden = !open;
  TOGGLE.setAttribute('aria-expanded', String(open));
  ARTICLE.classList.toggle('with-comments', open);
  // `.panes` is a column wider or narrower now, and the width handle is parked
  // on its edge: left where it was, it sat between the panel and the facts. The
  // editor's line numbers and seat bands are measured against the box as well.
  // Heard by the listener below too, which finds nothing changed and stops.
  if (typeof place === 'function') place();
  dispatchEvent(new Event('openproj:editing'));
}
function showReview(open) {
  reviewWanted = open;
  remembered.set(REVIEW_KEY, open ? 'yes' : 'no');
  drawReview();
}
// A view change is announced as `openproj:editing` (`reshaped` in the editor).
addEventListener('openproj:editing', drawReview);
TOGGLE.onclick = () => showReview(!reviewWanted);
{
  const said = remembered.get(REVIEW_KEY, '');
  // Shut until somebody opens it, and then as they left it, on every record:
  // jcanton, 2026-12-09, the same as the search boxes.
  showReview(said === 'yes');
}

async function refreshReview() {
  try {
    const response = await fetch(`/api/comments/${encodeURIComponent(RECORD)}`);
    if (!response.ok) return;
    const answer = await response.json();
    // Whatever is being written in the panel survives the swap: the news that
    // triggers this is somebody else's comment, and taking a reader's half-typed
    // reply away for it would lose the reply without a word.
    const drafts = [...REVIEW.querySelectorAll('.cm-draft')]
      .filter(form => !form.dataset.sent)
      .map(form => ({
        form,
        comment: form.closest('.cm-comment')?.dataset.comment,
        thread: form.closest('.cm-thread')?.dataset.thread,
      }));
    const whole = document.getElementById('cm-whole');
    const kept = whole ? whole.value : '';
    const asking = findBox() ? findBox().value : '';
    const focused = document.activeElement;
    const searching = focused === findBox();
    REVIEW.innerHTML = answer.panel;
    for (const {form, comment, thread} of drafts) {
      const home = (comment && REVIEW.querySelector(`[data-comment="${comment}"]`))
        || (thread && REVIEW.querySelector(`.cm-thread[data-thread="${thread}"]`));
      if (home) home.append(form);
      else placeDraft(form);
    }
    const again = document.getElementById('cm-whole');
    if (again && kept) again.value = kept;
    if (findBox()) {
      findBox().value = asking;
      if (searching) findBox().focus();
    }
    if (focused && focused.isConnected && focused.focus) focused.focus();
    searchReview();
    REVIEW.dataset.open = String(answer.open);
    reading().innerHTML = answer.body;
    TOGGLE.querySelector('.cm-n').textContent = String(answer.open);
    reviewHead = answer.head;
    dispatchEvent(new CustomEvent('openproj:review', {detail: answer}));
  } catch (error) {
    // The panel stays as it was; the next write or news tries again.
  }
}

async function reviewWrite(path, payload) {
  dispatchEvent(new Event('openproj:writing'));
  let committed = null;
  try {
    const response = await fetch(`/api/comments/${encodeURIComponent(RECORD)}${path}`, {
      method: 'POST', headers: {'content-type': 'application/json'},
      body: JSON.stringify({base_commit: reviewHead, ...payload}),
    });
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) {
      announce(refusal(answer, response.status));
      return null;
    }
    committed = answer.commit || null;
    return answer;
  } catch (error) {
    announce('That did not reach the server. Nothing was written; try again.');
    return null;
  } finally {
    dispatchEvent(new CustomEvent('openproj:wrote', {detail: committed}));
  }
}
window.reviewWrite = reviewWrite;
window.refreshReview = refreshReview;

async function wrote(path, payload, said) {
  const answer = await reviewWrite(path, payload);
  if (answer === null) return false;
  await refreshReview();
  announce(said);
  return true;
}

// A small form: a label, a box, and the buttons. Built with textContent.
function draftForm(label, value, submitWords, onSubmit, extra) {
  const form = document.createElement('form');
  form.className = 'cm-form cm-draft';
  const id = 'cm-draft-' + Math.random().toString(36).slice(2, 8);
  if (extra) form.append(extra);
  const name = document.createElement('label');
  name.htmlFor = id;
  name.textContent = label;
  const box = document.createElement('textarea');
  box.id = id;
  // Tall enough for what it opens with: a suggestion's block and its words.
  box.rows = Math.min(12, Math.max(3, value.split('\n').length + 1));
  box.autocomplete = 'off';
  box.value = value;
  // Rows count newlines, and a comment is one long line wrapped in a narrow
  // panel: an edit opened on three rows of a paragraph. Measured once it is on
  // the page, and grown as it is typed into, never shrunk under a drag.
  const fit = () => {
    if (!box.isConnected || box.scrollHeight <= box.clientHeight) return;
    box.style.height = 'auto';
    box.style.height = box.offsetHeight - box.clientHeight + box.scrollHeight + 'px';
  };
  box.addEventListener('input', fit);
  requestAnimationFrame(fit);
  const row = document.createElement('p');
  row.className = 'cm-row';
  const go = document.createElement('button');
  go.type = 'submit';
  go.textContent = submitWords;
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.textContent = 'Cancel';
  cancel.onclick = () => form.remove();
  row.append(go, cancel);
  form.append(name, box, row);
  form.onsubmit = async event => {
    event.preventDefault();
    go.disabled = true;
    // Sent: the refresh its own write sets off must not carry it across.
    form.dataset.sent = '1';
    if (await onSubmit(box.value, form)) {
      form.remove();
    } else {
      delete form.dataset.sent;
      go.disabled = false;
    }
  };
  form.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.stopPropagation(); form.remove(); }
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) form.requestSubmit();
  });
  return {form, box};
}

// --- from a selection in the document to a new thread -------------------------

let chooser = null;
function dropChooser() { if (chooser) { chooser.remove(); chooser = null; } }

function blockOf(node) {
  const element = node.nodeType === 1 ? node : node.parentElement;
  return element ? element.closest('[data-startline]') : null;
}

// The words on the screen: the reading view, or in Write and preview the live
// preview, which is drawn from the box and not from what is saved.
function shownDocument() {
  const pane = document.getElementById('body-preview');
  return pane && !pane.hidden ? pane : reading();
}

// Whether a preview block is the saved one: the anchor is asked for by line in
// the saved text, so a block typed above it moves it to lines that hold
// something else there.
function unchanged(block) {
  const flat = element => element.textContent.replace(/\s+/g, ' ').trim();
  const there = [...reading().querySelectorAll('[data-startline]')].find(one =>
    one.dataset.startline === block.dataset.startline && one.tagName === block.tagName);
  return !!there && flat(there) === flat(block);
}

function selectionInDocument() {
  const selection = getSelection();
  if (!selection.rangeCount || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  const doc = shownDocument();
  if (!doc || !doc.contains(range.commonAncestorContainer)) return null;
  const first = blockOf(range.startContainer), last = blockOf(range.endContainer);
  if (!first || !last) return null;
  const before = document.createRange();
  before.selectNodeContents(first);
  before.setEnd(range.startContainer, range.startOffset);
  return {
    selected: selection.toString(),
    // By code points: a UTF-16 slice can start on the second half of an emoji.
    before: Array.from(before.toString()).slice(-64).join(''),
    startline: Number(first.dataset.startline),
    endline: Number(last.dataset.endline || last.dataset.startline),
    rect: range.getBoundingClientRect(),
    unsaved: doc !== reading() && !(unchanged(first) && unchanged(last)),
  };
}

// A new thread's box goes where the panel's order will put the thread (whole
// record, open by place in the text, outdated, resolved), so the threads around
// it are in sight and nothing jumps when it is saved. A box for the whole
// record, or one with no place, goes under the heading.
function placeDraft(form) {
  const key = (form.dataset.place || '').split(' ').filter(Boolean).map(Number);
  if (!key.length) {
    REVIEW.insertBefore(form, REVIEW.querySelector('h2').nextSibling);
    return;
  }
  const later = card => {
    const at = card.dataset.place.split(' ').map(Number);
    const differs = at.findIndex((value, index) => value !== key[index]);
    return differs !== -1 && at[differs] > key[differs];
  };
  const next = [...REVIEW.children].find(child =>
    child.matches('.cm-thread[data-state=outdated], .cm-resolved-fold')
    || (child.matches('.cm-thread[data-place]') && later(child)));
  REVIEW.insertBefore(form, next || null);
}

async function begin(kind, picked) {
  dropChooser();
  if (!picked || !picked.selected.trim()) {
    announce('Select some words in the document first.');
    return;
  }
  if (picked.unsaved) {
    announce('Those words are not saved yet. Save, then comment on them.');
    return;
  }
  let response;
  try {
    response = await fetch(`/api/comments/${encodeURIComponent(RECORD)}/anchor`, {
      method: 'POST', headers: {'content-type': 'application/json'},
      body: JSON.stringify({
        base_commit: reviewHead, selected: picked.selected, before: picked.before,
        startline: picked.startline, endline: picked.endline,
      }),
    });
  } catch (error) {
    announce('That did not reach the server; try again.');
    return;
  }
  const anchor = await response.json().catch(() => ({}));
  if (!response.ok) {
    announce(refusal(anchor, response.status));
    return;
  }
  showReview(true);
  // Only an earlier new thread: a reply being written elsewhere is kept.
  REVIEW.querySelectorAll('.cm-draft.cm-opening').forEach(old => old.remove());
  const quote = document.createElement('blockquote');
  quote.className = 'cm-quote';
  quote.textContent = anchor.quote;
  // A suggestion is a ```suggestion block holding the selected words, in the
  // one box, as on GitHub: change them there and say why under it. The fence is
  // longer than any run of backticks in the words, or they would close it.
  const fence = '`'.repeat(Math.max(3, ...(anchor.quote.match(/`+/g) || [])
    .map(run => run.length + 1)));
  const opening = `${fence}suggestion\n`;
  const start = kind === 'suggest' ? `${opening}${anchor.quote}\n${fence}\n\n` : '';
  const {form, box} = draftForm(
    kind === 'suggest' ? 'Suggestion, then why' : 'Comment', start,
    kind === 'suggest' ? 'Suggest' : 'Comment',
    async text => wrote('', {body: text, anchor},
      kind === 'suggest' ? 'Suggestion added' : 'Comment added'),
    quote,
  );
  form.classList.add('cm-opening');
  // By code points, as the server measures the threads' own.
  form.dataset.place = `${anchor.line} ${anchor.column} ${Array.from(anchor.quote).length}`;
  placeDraft(form);
  box.focus();
  if (kind === 'suggest') {
    const end = opening.length + anchor.quote.length;
    box.setSelectionRange(end, end);
  }
}

function offerChooser() {
  if (!WRITES) return;
  const picked = selectionInDocument();
  dropChooser();
  if (!picked || !picked.selected.trim()) return;
  chooser = document.createElement('div');
  chooser.className = 'cm-chooser';
  chooser.setAttribute('role', 'toolbar');
  chooser.setAttribute('aria-label', 'Comment on the selected words');
  for (const [kind, words] of [['comment', 'Comment'], ['suggest', 'Suggest a change']]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = words;
    if (kind === 'comment') button.dataset.keys = 'comment';
    // Down, not click: a click would first collapse the selection it is about.
    button.addEventListener('mousedown', event => event.preventDefault());
    button.onclick = () => begin(kind, picked);
    chooser.append(button);
  }
  chooser.style.left = `${Math.max(8, picked.rect.left + scrollX)}px`;
  chooser.style.top = `${picked.rect.bottom + scrollY + 6}px`;
  document.body.append(chooser);
}

document.addEventListener('mouseup', event => {
  if (chooser && chooser.contains(event.target)) return;
  setTimeout(offerChooser, 0);
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') dropChooser();
  if (quiet(event) || shortcutsOff()) return;
  if (event.key === 'c' && WRITES) {
    const picked = selectionInDocument();
    if (picked) { event.preventDefault(); begin('comment', picked); }
  } else if (event.key === 'C') {
    event.preventDefault();
    showReview(!reviewWanted);
  }
});

// --- searching the panel -------------------------------------------------------
//
// The plan's query language over this record's threads: `author:ann`, words,
// `and`, `or`, `not` and brackets, parsed by the same `queryTree` the table
// and the betting table use. A thread is the unit, because a reply read
// without the comment it answers is half an argument. `author:ann` shows
// every thread ann wrote in, whole.
//
// The fields are read off the cards the server drew rather than shipped beside
// them: the card already holds every value, and a second copy is a copy a
// refresh could leave behind. `by` and `status` are spelled as second names
// here rather than in `ALIASES`, which is the plan's list and would teach the
// table's box words that mean nothing to a record.
const findBox = () => document.getElementById('cm-find');

function threadFields(card) {
  const authors = [...card.querySelectorAll('.cm-by strong')]
    .map(name => name.textContent.trim().toLowerCase());
  const state = [card.dataset.state];
  const has = [];
  if ('suggestion' in card.dataset) has.push('suggestion');
  if ('quote' in card.dataset) has.push('quote');
  return {author: authors, by: authors, state, status: state, has};
}

// A bare word reads the comments, the words they are on and the suggested
// ones, each plained whole and joined on the space `found` stops at. Substring
// only: the loose tier is for an id or a title somebody half remembers, and
// over paragraphs of prose it answers nearly anything of four letters.
function threadText(card) {
  return [
    ...[...card.querySelectorAll('.cm-body')].map(body => body.textContent),
    card.dataset.quote || '',
    card.dataset.suggestion || '',
  ].map(plain).filter(Boolean).join(' ');
}

// `answers` with every field matched loosely, as `title:` is in the plan's
// language: `by:mer` finds merganserly and `state:out` the outdated threads
// (jcanton, 2026-12-10). The plan matches a login whole because `owner:ann`
// must not answer for joanna across four hundred records; over the handful of
// people in one record's threads, a prefix is what somebody types.
function threadAnswers(node, fields, text) {
  if (node === null) return true;
  if ('word' in node) return !!bare(node.word, text, '');
  if ('not' in node) return !threadAnswers(node.not, fields, text);
  if ('both' in node)
    return threadAnswers(node.both[0], fields, text) && threadAnswers(node.both[1], fields, text);
  if ('either' in node)
    return threadAnswers(node.either[0], fields, text)
      || threadAnswers(node.either[1], fields, text);
  // A field a thread has not got answers nothing, as in the plan's language.
  const held = fields[node.field];
  if (!held) return false;
  const needle = sought(node.value);
  return held.some(value => found(needle, plain(value)));
}

// Every card asked again: on a keystroke, and after a refresh has drawn the
// panel anew. A thread somebody is replying to stays in sight whatever the
// search says, so a reply being typed is never hidden from the person typing.
function searchReview() {
  const box = findBox();
  if (!box) return;
  const said = box.value.trim();
  let tree = null, error = '';
  try {
    tree = queryTree(said);
  } catch (problem) {
    if (!(problem instanceof QueryError)) throw problem;
    error = problem.message;
  }
  const cards = [...REVIEW.querySelectorAll('.cm-thread')];
  for (const card of cards) {
    const hit = !error && threadAnswers(tree, threadFields(card), threadText(card));
    card.hidden = !hit && !card.querySelector('.cm-draft');
  }
  // The resolved fold counts what is left in it, opens while a search has
  // found something there and shuts again when the box is cleared, but only
  // if it was the search that opened it.
  const fold = REVIEW.querySelector('.cm-resolved-fold');
  if (fold) {
    const folded = [...fold.querySelectorAll('.cm-thread')];
    const left = folded.filter(card => !card.hidden).length;
    fold.querySelector('summary').textContent =
      said ? `${left} of ${folded.length} resolved` : `${folded.length} resolved`;
    fold.hidden = !!said && !left;
    if (said && left && !fold.open) { fold.open = true; fold.dataset.bySearch = 'yes'; }
    if (!said && fold.dataset.bySearch) { fold.open = false; delete fold.dataset.bySearch; }
  }
  // No count: beside the box it moved the box's edge on every keystroke, and
  // the threads left are in sight (jcanton, 2026-12-10). The `×` is the way
  // out of a search that found nothing or cannot be read.
  const why = REVIEW.querySelector('.cm-why');
  why.textContent = error ? `That search cannot be read: ${error}.` : '';
  why.hidden = !error;
  REVIEW.querySelector('.cm-unfind').hidden = !box.value;
}

REVIEW.addEventListener('input', event => {
  if (event.target === findBox()) searchReview();
});

function unsearch() {
  if (!findBox() || !findBox().value) return;
  findBox().value = '';
  searchReview();
}

// --- the panel's own controls --------------------------------------------------

// What scrolls `element`: the nearest box that overflows, else the page.
function scrollerOf(element) {
  for (let box = element.parentElement; box; box = box.parentElement) {
    const overflow = getComputedStyle(box).overflowY;
    if ((overflow === 'auto' || overflow === 'scroll') && box.scrollHeight > box.clientHeight) {
      return box;
    }
  }
  return document.scrollingElement;
}

// `element` scrolled to stand at the height `y` on screen, so a card and the
// words it quotes sit side by side whichever of the two was pressed. Kept inside
// its scroller, and as near as the scroller reaches at either end.
function levelAt(element, y) {
  const scroller = scrollerOf(element);
  const box = scroller === document.scrollingElement
    ? {top: 0, bottom: innerHeight} : scroller.getBoundingClientRect();
  const {top, height} = element.getBoundingClientRect();
  const at = Math.min(Math.max(y, box.top), Math.max(box.top, box.bottom - height));
  scroller.scrollBy(0, top - at);
}

function flash(element) {
  element.classList.add('cm-lit');
  setTimeout(() => element.classList.remove('cm-lit'), 1400);
}

// Every piece of a quote: one stops at the first `code` or **bold** in it. The
// first and last close the box at its ends.
function flashWords(thread) {
  const marks = [...shownDocument().querySelectorAll(`mark.cm[data-thread="${thread}"]`)];
  marks.forEach((mark, n) => {
    mark.classList.toggle('cm-lit-first', n === 0);
    mark.classList.toggle('cm-lit-last', n === marks.length - 1);
    flash(mark);
  });
}

ARTICLE.addEventListener('click', async event => {
  const mark = event.target.closest('mark.cm');
  if (mark && shownDocument() && shownDocument().contains(mark)) {
    showReview(true);
    const card = document.getElementById('thread-' + mark.dataset.thread);
    // Pressing the words is asking for that thread, by name: a search that
    // hid it gives way rather than leave the press with nothing to show.
    if (card && card.hidden) unsearch();
    if (card) {
      levelAt(card, mark.getBoundingClientRect().top);
      card.focus({preventScroll: true});
      flash(card);
    }
    return;
  }
  const button = event.target.closest('#comments button');
  if (!button) return;
  const menu = button.closest('.cm-menu');
  // Shut once an action is chosen, except the first press of Delete, which
  // asks on the button and has to stay in sight to be pressed again.
  if (menu && !(button.classList.contains('cm-delete') && button.dataset.sure !== 'yes')) {
    menu.open = false;
  }
  if (button.classList.contains('cm-unfind')) {
    unsearch();
    findBox().focus();
    return;
  }
  const card = button.closest('.cm-thread');
  const thread = card && card.dataset.thread;
  const comment = button.closest('.cm-comment');
  if (button.classList.contains('cm-goto')) {
    // In Write and preview the words are in the preview pane and in the editor,
    // and the reading view holding the other copy is hidden.
    const doc = shownDocument();
    const first = doc.querySelector(`mark.cm[data-thread="${thread}"]`);
    const block = first && first.closest('[data-startline]');
    const y = card.getBoundingClientRect().top;
    if (first && doc !== reading() && block && window.showDraftLine) {
      window.showDraftLine(Number(block.dataset.startline), card.dataset.quote, y);
      flashWords(thread);
    } else if (first) {
      levelAt(first, y);
      flashWords(thread);
    }
  } else if (button.classList.contains('cm-reply')) {
    card.querySelectorAll('.cm-draft').forEach(old => old.remove());
    const {form, box} = draftForm('Reply', '', 'Reply',
      text => wrote(`/${thread}/reply`, {body: text}, 'Reply added'));
    card.append(form);
    box.focus();
  } else if (button.classList.contains('cm-edit')) {
    comment.querySelectorAll('.cm-draft').forEach(old => old.remove());
    const {form, box} = draftForm('Edit the comment', comment.dataset.raw, 'Save',
      text => wrote(`/${comment.dataset.comment}/edit`, {body: text}, 'Comment edited'));
    comment.append(form);
    box.focus();
  } else if (button.classList.contains('cm-delete')) {
    // Asked on the button itself, the second press doing it: git keeps the
    // comment either way, and a dialog would stop the page.
    if (button.dataset.sure !== 'yes') {
      const was = button.textContent;
      button.dataset.sure = 'yes';
      button.textContent = 'Delete — press again';
      setTimeout(() => { button.dataset.sure = ''; button.textContent = was; }, 4000);
      return;
    }
    await wrote(`/${comment.dataset.comment}/delete`, {}, 'Deleted');
  } else if (button.classList.contains('cm-resolve')) {
    await wrote(`/${thread}/resolve`, {}, 'Resolved');
  } else if (button.classList.contains('cm-accept')) {
    const inEditor = ARTICLE.classList.contains('editing');
    if (inEditor && window.acceptIntoDraft) {
      window.acceptIntoDraft(card);
    } else {
      await wrote(`/${thread}/accept`, {}, 'Suggestion accepted');
    }
  }
});

async function commentOnTheWhole(group) {
  const box = group.querySelector('textarea');
  const text = box.value;
  if (!text.trim()) { announce('Write the comment first.'); return; }
  // Emptied first, so the refresh this write sets off does not carry it back.
  box.value = '';
  if (!(await wrote('', {body: text}, 'Comment added'))) {
    document.getElementById('cm-whole').value = text;
  }
}
ARTICLE.addEventListener('click', event => {
  const go = event.target.closest('.cm-whole-go');
  if (go) commentOnTheWhole(go.closest('.cm-new-whole'));
});
ARTICLE.addEventListener('keydown', event => {
  const group = event.target.closest && event.target.closest('.cm-new-whole');
  if (group && event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
    event.preventDefault();
    commentOnTheWhole(group);
  }
});

// A menu opens upward when the box that scrolls it would cut it off below,
// which is where the last comment's is. `toggle` does not bubble, so it is
// heard on the way down.
REVIEW.addEventListener('toggle', event => {
  const menu = event.target;
  if (!menu.classList || !menu.classList.contains('cm-menu') || !menu.open) return;
  shutMenus(menu);
  menu.classList.remove('cm-up');
  const items = menu.querySelector('.cm-menu-items').getBoundingClientRect();
  let floor = innerHeight, ceiling = 0;
  for (let box = menu.parentElement; box; box = box.parentElement) {
    if (getComputedStyle(box).overflowY === 'visible') continue;
    const edge = box.getBoundingClientRect();
    floor = Math.min(floor, edge.bottom);
    ceiling = Math.max(ceiling, edge.top);
  }
  const head = menu.getBoundingClientRect();
  if (items.bottom > floor && head.top - ceiling > floor - head.bottom) {
    menu.classList.add('cm-up');
  }
}, true);

// One menu open at a time, and Escape or a press anywhere else shuts it.
function shutMenus(except) {
  REVIEW.querySelectorAll('.cm-menu[open]').forEach(menu => {
    if (menu !== except) menu.open = false;
  });
}
document.addEventListener('click', event => {
  shutMenus(event.target.closest && event.target.closest('.cm-menu'));
});
REVIEW.addEventListener('keydown', event => {
  const menu = event.target.closest && event.target.closest('.cm-menu[open]');
  if (event.key === 'Escape' && menu) {
    event.stopPropagation();
    menu.open = false;
    menu.querySelector('summary').focus();
  }
});

// Every box in the panel completes `@login`, `[title` and `org/repo#` as the
// editor does. On first focus rather than once at load: the panel's markup is
// replaced whenever the review is drawn again, and a reply's or an edit's box
// is made when somebody asks for it.
REVIEW.addEventListener('focusin', event => {
  const box = event.target;
  if (!box.matches || !box.matches('textarea') || box.dataset.completes) return;
  if (typeof completingSurface !== 'function' || typeof attachBodyCompletion !== 'function') return;
  box.dataset.completes = '1';
  attachBodyCompletion(completingSurface(box));
});

addEventListener('openproj:comments', event => {
  if (event.detail && event.detail.record === RECORD) refreshReview();
});
})();
</script>
"""
)


__all__ = [
    "COMMENTS_JS",
    "comments_panel", "comments_toggle", "marks_of", "open_count", "threads_of"]


# The panel's stylesheet, inlined after the record page's own. Colours are the
# page's tokens; the one new token, `--comment-mark`, is a wash derived from the
# accent in the shell (defined once, like `--row-hover`, because a wash over the
# theme's own ground is right in every theme by construction).
COMMENTS_STYLE = """
.cm-togglerow { margin: 0 0 .4rem; }
/* No panel in Write alone (`drawReview`), so no switch for one. `visibility`
   and not `display`, so the header keeps its height and nothing under it moves
   when a session opens. (0,3,0). */
article.record.view-edit .cm-togglerow { visibility: hidden; }
.cm-toggle .cm-n { font-variant-numeric: tabular-nums; }
mark.cm { background: var(--comment-mark); color: inherit; padding: 0;
          border-bottom: 2px solid var(--accent); cursor: pointer; }
/* A box over the whole quote, its bottom the underline. Shadows and not an
   outline, which would close every piece and draw a wall at each `code`. */
mark.cm.cm-lit { box-shadow: 0 -2px var(--accent); }
mark.cm.cm-lit.cm-lit-first { box-shadow: 0 -2px var(--accent), -2px 0 var(--accent),
                                          -2px -2px var(--accent); }
mark.cm.cm-lit.cm-lit-last { box-shadow: 0 -2px var(--accent), 2px 0 var(--accent),
                                         2px -2px var(--accent); }
mark.cm.cm-lit.cm-lit-first.cm-lit-last {
  box-shadow: 0 -2px var(--accent), -2px 0 var(--accent), -2px -2px var(--accent),
              2px 0 var(--accent), 2px -2px var(--accent); }
/* The editor's band on a commented line: Ace draws a `fullLine` marker as a div
   with this class, under the text. */
.ace_editor .cm-line { position: absolute; background: var(--comment-mark); }
.cm-pending { margin: .3rem 0 0; color: var(--muted); }
.comments { font-size: .92rem; }
/* Its own ground, so the panel reads as a place apart from the document:
   --surface-2 is the one token that differs from the page's ground in every
   scheme (base01 in the base16 ones), and the cards sit on the page's ground
   inside it, which keeps a code span in a comment on the colour it has in the
   document. */
.panes > .comments { background: var(--surface-2); padding: .9rem 1rem; border-radius: 6px; }
.comments h2 { font-size: 1rem; margin: 0 0 .4rem; }
/* The box takes the line and the count keeps its end of it, as the betting
   table's does; `.hint`'s 12px is for the count, and the box keeps the panel's
   type so what is typed is as large as the comments it searches. */
.cm-search { display: flex; margin: 0 0 .6rem; }
.cm-findwrap { position: relative; display: flex; flex: 1; min-width: 8rem; }
.cm-findwrap input { flex: 1; min-width: 0; box-sizing: border-box; font: inherit;
                     font-size: .92rem; padding-right: 1.6rem; }
/* Chrome's own clear button shows only under the pointer and Firefox has none,
   so there is one `×` of ours for both. */
.cm-findwrap input::-webkit-search-cancel-button { -webkit-appearance: none; display: none; }
.cm-unfind { position: absolute; right: .2rem; top: 50%; transform: translateY(-50%);
             border: 0; background: none; padding: 0 .3rem; cursor: pointer;
             color: var(--muted); font-size: 1rem; line-height: 1; }
.cm-unfind:hover { color: var(--fg); }
.cm-unfind:focus-visible { outline: 2px solid var(--focus); }
.cm-why { margin: -.3rem 0 .6rem; font-size: 12px; color: var(--sev-warn); }
.cm-form { display: grid; gap: .3rem; margin: 0 0 .9rem; }
/* `border-box`, or the border and padding go on top of the 100% and the box
   stands out past the cards and its own button. */
.cm-form textarea { width: 100%; box-sizing: border-box; font: inherit; resize: vertical;
                   max-height: 60vh; }
.cm-form .cm-row { display: flex; gap: .4rem; }
.cm-thread { border: 1px solid var(--line); border-radius: 6px; padding: .5rem .7rem;
             margin: 0 0 .7rem; background: var(--bg); }
.cm-thread:focus-visible { outline: 2px solid var(--focus); }
/* As thick as a mark's underline, and drawn outside the border so the card
   does not move. */
.cm-thread.cm-lit { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
.cm-thread[data-state="outdated"] { border-style: dashed; }
.cm-quote { margin: 0 0 .4rem; padding-left: .6rem; color: var(--muted);
            border-left: 3px solid var(--accent); }
.cm-goto { all: unset; cursor: pointer; }
.cm-goto:focus-visible { outline: 2px solid var(--focus); }
.cm-outdated { color: var(--muted); margin: 0 0 .4rem; }
.cm-suggestion { display: grid; gap: .15rem; margin: 0 0 .4rem;
                 font-family: var(--font-mono); font-size: 12px; white-space: pre-wrap; }
.cm-suggestion del::before { content: "− "; }
.cm-suggestion ins::before { content: "+ "; }
.cm-suggestion ins { text-decoration: none; background: var(--comment-mark); }
.cm-comment + .cm-comment { border-top: 1px solid var(--line); margin-top: .4rem;
                            padding-top: .4rem; }
.cm-by { margin: 0; color: var(--muted); }
.cm-by strong { color: var(--fg); }
/* A comment is a `.doc` for its markdown and not for its frame: the document's
   rule and gap above it are (0,1,0), and this (0,2,0) takes them off. */
.cm-body.doc { border-top: 0; padding-top: 0; }
.cm-body > :first-child { margin-top: .2rem; }
.cm-body > :last-child { margin-bottom: .2rem; }
/* The byline under the words, with the `⋯` at its right end. */
.cm-head { display: flex; align-items: center; gap: .4rem; margin-top: .25rem; }
.cm-head .cm-by { flex: 1; }
.cm-menu { position: relative; }
.cm-menu > summary { list-style: none; cursor: pointer; color: var(--muted);
                     min-width: 24px; min-height: 22px; display: flex;
                     align-items: center; justify-content: center;
                     border-radius: 4px; line-height: 1; }
.cm-menu > summary::-webkit-details-marker { display: none; }
.cm-menu > summary:hover, .cm-menu[open] > summary { color: var(--accent); }
.cm-menu > summary:focus-visible { outline: 2px solid var(--focus); }
.cm-menu-items { position: absolute; right: 0; top: calc(100% + 2px); z-index: 20;
                 display: grid; min-width: 11rem; padding: .25rem;
                 background: var(--surface); border: 1px solid var(--line);
                 border-radius: 6px; box-shadow: 0 2px 8px rgb(0 0 0 / .15); }
.cm-menu.cm-up > .cm-menu-items { top: auto; bottom: calc(100% + 2px); }
.cm-menu-items button { all: unset; box-sizing: border-box; cursor: pointer;
                        padding: .3rem .55rem; border-radius: 4px; white-space: nowrap; }
.cm-menu-items button:hover { background: var(--surface-2); }
.cm-menu-items button:focus-visible { outline: 2px solid var(--focus); }
.cm-resolution { color: var(--muted); margin: .3rem 0 0; }
.cm-resolved-fold > summary { cursor: pointer; color: var(--muted); margin: .3rem 0 .6rem; }
.cm-chooser { position: absolute; z-index: 40; display: flex; gap: .3rem; padding: .25rem;
              background: var(--surface); border: 1px solid var(--line);
              border-radius: 6px; box-shadow: 0 2px 8px rgb(0 0 0 / .15); }
/* **Open, it is a column as wide as the facts, between the document and them**,
   jcanton, 2026-12-09. `.panes` grows by that column rather than jumping to the
   window's width, so the document keeps its measure whether the panel is open or
   not. Not in the split view, which is the window's width already, and not on
   the whole page, whose (0,4,1) hides every pane but the document.
   (0,4,1) against the base `.panes` (0,1,0) and the split's (0,3,1). */
article.record.with-comments:not(.view-both) .panes {
  width: calc(var(--measure) + var(--side) + var(--seam));
}
/* Three columns when they fit: document, comments, facts. 76rem leaves the
   document 31rem, about what it has beside the facts alone at the measure. The
   `:has` selectors are (0,4,0) and more, over the facts' own (0,2,0) placement;
   the document and the facts span every row, so the row template below is inert
   here. */
/* As a column the panel is the whole height and its edges are seams, the same
   rule and room as every other join in `.panes`. Its ground runs from its own
   rule to the facts' rule: the negative margin takes it over the gap, and the
   padding gives the room back, so its text is as wide as the facts'. Both are
   (0,3,0) over the box above at (0,2,0). */
@container (min-width: 76rem) {
  .panes > .comments:not([hidden]) {
    grid-column: 2; grid-row: 1 / -1; overflow: auto; min-height: 0;
    border-left: 1px solid var(--line); border-radius: 0;
    padding: .9rem var(--seam); margin-right: calc(-1 * var(--seam));
  }
  .panes:has(> .comments:not([hidden])) > .facts { grid-column: 3; }
  .panes:has(> .comments:not([hidden])) > :is(.main, .facts) { grid-row: 1 / -1; }
}
/* Narrower, the facts are a band across the top, over the document AND the
   panel, and the panel is a column beside the document only. jcanton,
   2026-12-11: the panel ran up beside the fields, "but the comments refer to
   the body, not the fields", and the fields were one pair a line down a third of
   the height with room for two across. Written with the record and the class
   weight, (0,6,1), because the editor's own "both span every row" is (0,4,1)
   and this has to undo it.

   **The band's edge is the facts' own bottom border**, and not the document's
   top rule. `.doc` carries that rule inside `.main`, which scrolls, so the first
   line scrolled took the only line between the fields and the text away with
   it. A border on a scrollport is outside what it scrolls, so this one stays
   put; the document's rule is taken off where it would sit just under it, and
   only there — under the progress list it still separates the two. (0,6,2) and
   (0,7,1) against `.doc`'s (0,1,0).

   The `dl` and `dt` rules undo the sidebar's caption-over-value, which the
   wide query in `styles.py` still applies from 56rem, and put back the base
   spacing for pairs drawn side by side.

   `span 2` and not `1 / -1`: the panel's track is implicit (see `.panes`), and
   `-1` counts explicit lines only, so it is the end of column 1. */
@container (44rem <= width < 76rem) {
  article.record.with-comments .panes:has(> .comments:not([hidden])) > .facts {
    grid-column: 1 / span 2; grid-row: 1; border-left: 0; padding-left: 0;
    border-bottom: 1px solid var(--line); padding-bottom: .6rem;
    overflow: auto; min-height: 0;
  }
  article.record.with-comments .panes:has(> .comments:not([hidden])) > .facts dl {
    grid-template-columns: var(--pairs); gap: .45rem 1rem;
  }
  article.record.with-comments .panes:has(> .comments:not([hidden])) > .facts dt {
    padding-top: .35rem;
  }
  article.record.with-comments .panes:has(> .comments:not([hidden])) > .main {
    grid-column: 1; grid-row: 2; overflow: auto; min-height: 0;
  }
  article.record.with-comments .panes:has(> .comments:not([hidden])) > .main
    > .doc:first-child { border-top: 0; }
  .panes > .comments:not([hidden]) {
    grid-column: 2; grid-row: 2; overflow: auto; min-height: 0;
    border-left: 1px solid var(--line); border-radius: 0; padding: .9rem var(--seam);
  }
}
/* The rows that layout needs, for the reading view: the editor has had them
   since 2026-09-25. On the viewport and not the container, because a container
   cannot answer a query about itself, and 50rem and not 44 so that wherever
   this applies the container is wide enough for the placement above; between
   the two the column is as tall as its content and scrolls with the page. */
@media (min-width: 50rem) {
  article.record.with-comments:not(.editing) .panes {
    grid-template-rows: fit-content(30%) minmax(0, 1fr);
  }
}
"""
