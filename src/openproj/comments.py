"""Review comments on a record: one YAML file per record, beside the records.

A pitch is reviewed by a handful of people before the betting table, and that
review used to live in HackMD's comments, on HackMD's server. Here it is a file
in the plan repository — `comments/<record id>.yaml` — written through the same
store as every record, so there is no second store, no second permission model
and nothing that exists only on the server. `design/review-comments.md` has the
whole argument; this module owns the format, the operations on it, anchoring
and the three-way merge, and nothing here touches git or HTTP.

**The anchor is a quote, not an offset.** A comment on a span stores the source
text that was selected, some context either side, and the line and column it
was at in the commit it was made on. Every read looks for the quote in the
current body. Found once, it is anchored there; found several times, context
and then the old position pick; not found, the thread is *outdated* — shown
with its quote, never dropped. That is what HackMD and GitHub both do, and the
alternative, tracking offsets through every edit, would need to know about
every edit, including the ones made in a coedit room or in a terminal.

**Offsets never leave Python.** Every index here is a Python string index, in
code points. The browser counts UTF-16 units and the CRDT counts UTF-8 bytes,
and `AGENTS.md` records two defects that came from mixing those spaces. So the
page is handed finished spans and the API takes text, never an integer offset.

**Operations rewrite the file through ruamel's round trip**, so a write that
adds one reply keeps every other thread's key order, comments and quoting. It
does not keep idiosyncratic spacing inside a line: ruamel normalises that, and
a file this tool writes is in ruamel's own style anyway.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from io import StringIO
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString

COMMENTS_DIR = "comments"

# How much text either side of a quote is kept to tell repeats apart. Enough
# for a few words, short enough that an edit nearby rarely touches all of it.
CONTEXT = 32


def comments_path(record_id: str) -> str:
    return f"{COMMENTS_DIR}/{record_id}.yaml"


def _aware(value: datetime | None) -> datetime | None:
    # The safe loader reads `…Z` as a naive datetime already shifted to UTC.
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


class Anchor(BaseModel):
    commit: str
    quote: str
    before: str = ""
    after: str = ""
    line: int
    column: int


class Comment(BaseModel):
    id: str
    by: str
    at: datetime
    body: str
    edited: datetime | None = None

    _utc = field_validator("at", "edited")(_aware)


class Resolution(BaseModel):
    by: str
    at: datetime
    # `accepted` or `resolved`. A plain `str`, for the reason `status` is one.
    how: str

    _utc = field_validator("at")(_aware)


class Thread(BaseModel):
    id: str
    anchor: Anchor | None = None
    suggestion: str | None = None
    resolved: Resolution | None = None
    comments: list[Comment] = Field(min_length=1)


class Comments(BaseModel):
    threads: list[Thread] = []


def mint(prefix: Literal["t", "c"]) -> str:
    return prefix + secrets.token_hex(4)[:7]


# --- reading and writing -------------------------------------------------------


def _yaml():
    # Imported here to keep the one tuned round-trip parser in one place.
    from openproj.model import _round_trip_yaml

    return _round_trip_yaml()


def parse_comments(text: str) -> Comments:
    """The comments in this file, or an exception saying why it is not one.

    Strict about the shape — a top-level mapping with `threads`, every thread
    with at least one comment — because a file that half-reads would draw half
    a review. The caller wraps this in `readable`, so a file that fails costs
    that record's comments and nothing else.
    """
    data = _yaml().load(text) if text.strip() else {}
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("a comments file is a mapping with `threads:` in it")
    return Comments.model_validate(_plain(data))


def _plain(value: Any) -> Any:
    """ruamel's round-trip types as plain Python, for pydantic."""
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, datetime):
        return datetime(*value.timetuple()[:6], tzinfo=value.tzinfo)
    if isinstance(value, str):
        return str(value)
    return value


def _stamp(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text_value(text: str) -> str:
    return LiteralScalarString(text) if "\n" in text else text


def _comment_map(comment: Comment) -> CommentedMap:
    out = CommentedMap()
    out["id"] = comment.id
    out["by"] = comment.by
    out["at"] = _stamp(comment.at)
    if comment.edited is not None:
        out["edited"] = _stamp(comment.edited)
    out["body"] = _text_value(comment.body)
    return out


def _resolution_map(resolution: Resolution) -> CommentedMap:
    out = CommentedMap()
    out["by"] = resolution.by
    out["at"] = _stamp(resolution.at)
    out["how"] = resolution.how
    return out


def _thread_map(thread: Thread) -> CommentedMap:
    out = CommentedMap()
    out["id"] = thread.id
    if thread.anchor is not None:
        anchor = CommentedMap()
        for key, value in thread.anchor.model_dump().items():
            anchor[key] = _text_value(value) if isinstance(value, str) else value
        out["anchor"] = anchor
    if thread.suggestion is not None:
        out["suggestion"] = _text_value(thread.suggestion)
    if thread.resolved is not None:
        out["resolved"] = _resolution_map(thread.resolved)
    out["comments"] = CommentedSeq(_comment_map(comment) for comment in thread.comments)
    return out


def _load(text: str | None) -> CommentedMap:
    data = _yaml().load(text) if text and text.strip() else None
    if data is None:
        data = CommentedMap()
    if "threads" not in data or data["threads"] is None:
        data["threads"] = CommentedSeq()
    return data


def _dump(data: CommentedMap) -> str:
    out = StringIO()
    _yaml().dump(data, out)
    text = out.getvalue()
    parse_comments(text)  # a write the reader cannot read back is never made
    return text


def _thread_in(data: CommentedMap, thread_id: str) -> CommentedMap:
    for thread in data["threads"]:
        if thread.get("id") == thread_id:
            return thread
    raise LookupError(f"there is no thread {thread_id} on this record")


def _comment_in(data: CommentedMap, comment_id: str) -> tuple[CommentedMap, int]:
    for thread in data["threads"]:
        for at, comment in enumerate(thread.get("comments") or ()):
            if comment.get("id") == comment_id:
                return thread, at
    raise LookupError(f"there is no comment {comment_id} on this record")


def add_thread(text: str | None, thread: Thread) -> str:
    data = _load(text)
    data["threads"].append(_thread_map(thread))
    return _dump(data)


def add_reply(text: str | None, thread_id: str, comment: Comment) -> str:
    data = _load(text)
    _thread_in(data, thread_id)["comments"].append(_comment_map(comment))
    return _dump(data)


def edit_comment(text: str | None, comment_id: str, body: str, when: datetime) -> str:
    data = _load(text)
    thread, at = _comment_in(data, comment_id)
    held = thread["comments"][at]
    if "edited" not in held:
        held.insert(list(held).index("body"), "edited", _stamp(when))
    else:
        held["edited"] = _stamp(when)
    held["body"] = _text_value(body)
    return _dump(data)


def edit_suggestion(text: str | None, thread_id: str, suggestion: str, when: datetime) -> str:
    data = _load(text)
    thread = _thread_in(data, thread_id)
    if thread.get("resolved") is not None:
        raise ValueError("that thread is resolved, so its suggestion can no longer change")
    if "suggestion" not in thread:
        raise ValueError("that thread has no suggestion to edit")
    thread["suggestion"] = _text_value(suggestion)
    opening = thread["comments"][0]
    if "edited" not in opening:
        opening.insert(list(opening).index("body"), "edited", _stamp(when))
    else:
        opening["edited"] = _stamp(when)
    return _dump(data)


def resolve(text: str | None, thread_id: str, resolution: Resolution) -> str:
    data = _load(text)
    thread = _thread_in(data, thread_id)
    if thread.get("resolved") is not None:
        raise ValueError("that thread is already resolved")
    thread.insert(list(thread).index("comments"), "resolved", _resolution_map(resolution))
    return _dump(data)


def delete_comment(text: str | None, comment_id: str) -> str:
    data = _load(text)
    thread, at = _comment_in(data, comment_id)
    if at == 0:
        # The opening comment carries the thread's anchor and suggestion; its
        # replies answer something that would no longer be on the page.
        data["threads"].remove(thread)
    else:
        del thread["comments"][at]
    return _dump(data)


# --- anchoring ----------------------------------------------------------------


def anchor_for(body: str, start: int, end: int, commit: str) -> Anchor:
    line_start = body.rfind("\n", 0, start) + 1
    return Anchor(
        commit=commit,
        quote=body[start:end],
        before=body[max(0, start - CONTEXT) : start],
        after=body[end : end + CONTEXT],
        line=body.count("\n", 0, start) + 1,
        column=start - line_start + 1,
    )


def _occurrences(body: str, quote: str) -> list[int]:
    found, at = [], body.find(quote)
    while quote and at != -1:
        found.append(at)
        at = body.find(quote, at + 1)
    return found


def locate(anchor: Anchor, body: str) -> tuple[int, int] | None:
    """Where this anchor's quote is in this body now, or None if it is gone."""
    width = len(anchor.quote)
    candidates = _occurrences(body, anchor.quote)
    if len(candidates) > 1:
        fitting = [
            at
            for at in candidates
            if body[:at].endswith(anchor.before) and body[at + width :].startswith(anchor.after)
        ]
        candidates = fitting or candidates
    if not candidates:
        return None

    def distance(at: int) -> tuple[int, int]:
        line = body.count("\n", 0, at) + 1
        column = at - (body.rfind("\n", 0, at) + 1) + 1
        return abs(line - anchor.line), abs(column - anchor.column)

    best = min(candidates, key=distance)
    return best, best + width


def unique_span(body: str, quote: str) -> tuple[int, int] | str:
    """The one place this text is in the body, or the sentence saying why not."""
    found = _occurrences(body, quote)
    if not found:
        return "that text is not in the record — quote it exactly as the file has it"
    if len(found) > 1:
        return f"that text appears {len(found)} times; quote more of it so it appears once"
    return found[0], found[0] + len(quote)


class Located(BaseModel):
    thread: Thread
    state: Literal["open", "outdated", "resolved", "whole"]
    span: tuple[int, int] | None = None


def located(comments: Comments, body: str) -> list[Located]:
    """Every thread with where it sits in this body, in the panel's order."""
    whole, open_, outdated, resolved = [], [], [], []
    for thread in comments.threads:
        if thread.resolved is not None:
            resolved.append(Located(thread=thread, state="resolved"))
        elif thread.anchor is None:
            whole.append(Located(thread=thread, state="whole"))
        elif (span := locate(thread.anchor, body)) is None:
            outdated.append(Located(thread=thread, state="outdated"))
        else:
            open_.append(Located(thread=thread, state="open", span=span))
    open_.sort(key=lambda item: item.span)
    return [*whole, *open_, *outdated, *resolved]


def open_count(comments: Comments | None) -> int:
    return sum(thread.resolved is None for thread in comments.threads) if comments else 0
