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

from ..comments import Comments, Located, located, open_count
from ..model import Record, _read_date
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


_PANEL = """
<section id="comments" class="comments" aria-labelledby="comments-heading"
         data-record="{{ record_id }}" data-open="{{ open }}"{% if hidden %} hidden{% endif %}>
  <h2 id="comments-heading">Comments</h2>
  {% if may_write %}
  <p class="hint cm-how">Select words in the document to comment on them or suggest a
    change.</p>
  <form class="cm-form cm-new-whole">
    <label for="cm-whole">Comment on the whole record</label>
    <textarea id="cm-whole" name="body" rows="2"></textarea>
    <button type="submit">Comment</button>
  </form>
  {% endif %}
  {% if not threads %}<p class="cm-empty">No comments yet.</p>{% endif %}
  {% for item in threads if item.state != "resolved" %}{{ card(item) }}{% endfor %}
  {% if resolved %}
  <details class="cm-resolved-fold">
    <summary>{{ resolved|length }} resolved</summary>
    {% for item in resolved %}{{ card(item) }}{% endfor %}
  </details>
  {% endif %}
</section>
"""

_CARD = """
{%- set thread = item.thread -%}
<article class="cm-thread" id="thread-{{ thread.id }}" data-thread="{{ thread.id }}"
         data-state="{{ item.state }}" tabindex="-1">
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
  <div class="cm-comment" id="comment-{{ one.id }}" data-comment="{{ one.id }}">
    <p class="cm-by"><strong>{{ one.by }}</strong>
      <time datetime="{{ one.at.isoformat() }}">{{ day(one.at) }}</time>
      {%- if one.edited %} · edited{% endif %}</p>
    <div class="cm-body doc">{{ rendered(one.body) }}</div>
    {% if may_write %}
    <p class="cm-own">
      <button type="button" class="cm-edit" aria-label="Edit this comment">Edit</button>
      <button type="button" class="cm-delete"
              aria-label="{{ 'Delete this thread' if loop.first else 'Delete this comment' }}">
        Delete</button>
    </p>
    {% endif %}
  </div>
  {% endfor %}
  {% if thread.resolved %}
  <p class="cm-resolution">{{ "Accepted" if thread.resolved.how == "accepted" else "Resolved" }}
    by {{ thread.resolved.by }} · {{ day(thread.resolved.at) }}</p>
  {% elif may_write %}
  <p class="cm-actions">
    <button type="button" class="cm-reply">Reply</button>
    {% if item.state == "open" and thread.suggestion is not none %}
    <button type="button" class="cm-accept">Accept</button>
    {% endif %}
    <button type="button" class="cm-resolve">Resolve</button>
  </p>
  {% endif %}
</article>
"""


def comments_panel(
    record_id: str,
    threads: list[Located],
    links: Links,
    may_write: bool,
    hidden: bool = True,
) -> Markup:
    """Every thread on one record, in the panel's order, as one `<section>`."""
    card_template = _compiled(_CARD)

    def card(item: Located) -> Markup:
        return Markup(
            card_template.render(
                item=item,
                may_write=may_write,
                shortened=_shortened,
                day=lambda when: _read_date(when.date()),
                rendered=lambda text: _markdown(text, links),
            )
        )

    return Markup(
        _compiled(_PANEL).render(
            record_id=record_id,
            threads=threads,
            resolved=[item for item in threads if item.state == "resolved"],
            open=sum(item.state != "resolved" for item in threads),
            card=card,
            may_write=may_write,
            hidden=hidden,
        )
    )


def comments_toggle(count: int) -> Markup:
    return Markup(
        '<button type="button" id="comments-toggle" class="cm-toggle" aria-controls="comments"'
        ' aria-expanded="false" data-keys="comments">Comments <span class="cm-n">{}</span>'
        "</button>"
    ).format(count)


__all__ = ["comments_panel", "comments_toggle", "marks_of", "open_count", "threads_of"]


# The panel's stylesheet, inlined after the record page's own. Colours are the
# page's tokens; the one new token, `--comment-mark`, is a wash derived from the
# accent in the shell (defined once, like `--row-hover`, because a wash over the
# theme's own ground is right in every theme by construction).
COMMENTS_STYLE = """
.cm-togglerow { margin: 0 0 .4rem; }
.cm-toggle .cm-n { font-variant-numeric: tabular-nums; }
mark.cm { background: var(--comment-mark); color: inherit; padding: 0;
          border-bottom: 2px solid var(--accent); cursor: pointer; }
mark.cm.cm-lit { outline: 2px solid var(--accent); outline-offset: 1px; }
.comments { font-size: .92rem; }
.comments h2 { font-size: 1rem; margin: 0 0 .4rem; }
.cm-how { margin: 0 0 .6rem; }
.cm-form { display: grid; gap: .3rem; margin: 0 0 .9rem; }
.cm-form textarea { width: 100%; font: inherit; resize: vertical; }
.cm-form .cm-row { display: flex; gap: .4rem; }
.cm-thread { border: 1px solid var(--line); border-radius: 6px; padding: .5rem .7rem;
             margin: 0 0 .7rem; }
.cm-thread:focus-visible { outline: 2px solid var(--focus); }
.cm-thread.cm-lit { border-color: var(--accent); }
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
.cm-body > :first-child { margin-top: .2rem; }
.cm-body > :last-child { margin-bottom: .2rem; }
.cm-own, .cm-actions { margin: .2rem 0 0; display: flex; gap: .4rem; flex-wrap: wrap; }
.cm-own button { font-size: .85em; }
.cm-resolution { color: var(--muted); margin: .3rem 0 0; }
.cm-resolved-fold > summary { cursor: pointer; color: var(--muted); margin: .3rem 0 .6rem; }
.cm-chooser { position: absolute; z-index: 40; display: flex; gap: .3rem; padding: .25rem;
              background: var(--surface); border: 1px solid var(--line);
              border-radius: 6px; box-shadow: 0 2px 8px rgb(0 0 0 / .15); }
/* Beside the document when there is room: a third column, its own scrollport, as
   the facts are. Which way the cascade resolves: `.panes > .comments` inside the
   query is (0,2,0), the same weight as the facts' placement, and nothing else
   places it. */
@container (min-width: 56rem) {
  .panes > .comments { grid-column: 3; grid-row: 1 / -1; border-left: 1px solid var(--line);
                       padding-left: 1.5rem; overflow: auto; min-height: 0; }
}
/* Room for that column: the measure is the document's width, and three columns
   do not fit in it. (0,3,0) against the base `.panes` (0,1,0). */
article.record.with-comments .panes { width: 100%; }
"""
