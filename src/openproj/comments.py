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

import re
import secrets
from collections.abc import Iterable
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString

from openproj.model import Unreadable, _round_trip_yaml, readable

COMMENTS_DIR = "comments"

# How much text either side of a quote is kept to tell repeats apart. Enough
# for a few words, short enough that an edit nearby rarely touches all of it.
CONTEXT = 32

# Thread `t…` and comment `c…` ids, as `mint` makes them. The routes take no
# other shape in a path, so a file holding another, written by hand, would draw
# threads nobody could reply to or resolve from the page.
REVIEW_ID = re.compile(r"\A[tc][0-9a-f]{7}\Z")


def _minted(kind: Literal["t", "c"]):
    def check(value: str) -> str:
        if not REVIEW_ID.match(value) or value[0] != kind:
            what = "thread" if kind == "t" else "comment"
            raise ValueError(
                f"{value!r} is not a {what} id, which is {kind} and seven hex digits; "
                "write comments with `openproj comment`"
            )
        return value

    return check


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
    _id = field_validator("id")(_minted("c"))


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

    _id = field_validator("id")(_minted("t"))


class Comments(BaseModel):
    threads: list[Thread] = []


def mint(prefix: Literal["t", "c"]) -> str:
    return prefix + secrets.token_hex(4)[:7]


# --- reading and writing -------------------------------------------------------


def _yaml():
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
    if not data["threads"]:
        # A YAML comment that sat above the last thread stays attached to the
        # emptied list, and ruamel then writes it between `threads:` and `[]` —
        # a file it cannot read back. An empty list has nothing to annotate.
        data["threads"] = CommentedSeq()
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


def _stamped(held: CommentedMap, when: datetime) -> None:
    if "edited" not in held:
        held.insert(list(held).index("body"), "edited", _stamp(when))
    else:
        held["edited"] = _stamp(when)


def edit_comment(text: str | None, comment_id: str, body: str, when: datetime) -> str:
    data = _load(text)
    thread, at = _comment_in(data, comment_id)
    held = thread["comments"][at]
    _stamped(held, when)
    held["body"] = _text_value(body)
    return _dump(data)


# --- a suggestion written the way GitHub has it ----------------------------------
#
# On the page a suggestion is a ```suggestion block in the opening comment, so
# writing one and editing one are writing markdown (jcanton, 2026-12-09: "the
# suggestion should work as github's"). In the file it stays the thread's own
# `suggestion:` field, which is what the merge, the accept and the editor's
# markers read; these two functions are the whole of the translation.

_SUGGESTION_BLOCK = re.compile(
    r"^(?P<fence>`{3,}|~{3,})suggestion[ \t]*\n(?P<text>.*?)^(?P=fence)[ \t]*$\n?",
    re.MULTILINE | re.DOTALL,
)
_SUGGESTION_OPENS = re.compile(r"^(`{3,}|~{3,})suggestion[ \t]*$", re.MULTILINE)


def split_suggestion(markdown: str) -> tuple[str | None, str]:
    """The ```suggestion block in a comment, if it has one, and the rest of it."""
    found = list(_SUGGESTION_BLOCK.finditer(markdown))
    if len(found) > 1:
        raise ValueError("a thread has one suggestion: keep one ```suggestion block")
    if not found:
        if _SUGGESTION_OPENS.search(markdown):
            raise ValueError("the ```suggestion block is not closed: end it with ``` on a line")
        return None, markdown
    block = found[0]
    text = block["text"].removesuffix("\n")
    return text, (markdown[: block.start()] + markdown[block.end() :]).strip()


def with_suggestion(suggestion: str, body: str) -> str:
    """The opening comment as its writer edits it: the block, then the words."""
    longest = max((len(run) for run in re.findall(r"`+", suggestion)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}suggestion\n{suggestion}\n{fence}\n" + (f"\n{body}" if body else "")


NOWHERE_TO_SUGGEST = (
    "a suggestion goes in the first comment on some words: select them in the "
    "document and choose Suggest a change"
)


def edit_markdown(text: str | None, comment_id: str, markdown: str, when: datetime) -> str:
    """A comment edited as the page shows it, its ```suggestion block included:
    the block sets the thread's suggestion, and taking it out takes that away."""
    suggestion, body = split_suggestion(markdown)
    data = _load(text)
    thread, at = _comment_in(data, comment_id)
    held = thread["comments"][at]
    if at != 0 or not thread.get("anchor"):
        if suggestion is not None:
            raise ValueError(NOWHERE_TO_SUGGEST)
    elif suggestion != thread.get("suggestion"):
        if thread.get("resolved") is not None:
            raise ValueError("that thread is resolved, so its suggestion can no longer change")
        if suggestion is None:
            del thread["suggestion"]
        elif "suggestion" in thread:
            thread["suggestion"] = _text_value(suggestion)
        else:
            after = "resolved" if "resolved" in thread else "comments"
            thread.insert(list(thread).index(after), "suggestion", _text_value(suggestion))
    if suggestion is None and not body.strip():
        raise ValueError("a comment cannot be empty")
    _stamped(held, when)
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
    _stamped(thread["comments"][0], when)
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


# --- finding the files ---------------------------------------------------------


def comment_paths_in(paths: Iterable[str]) -> tuple[list[str], list[Unreadable]]:
    """The comments files among these plan paths, and one `Unreadable` for every
    other file under `comments/`.

    The served pages and `openproj check` both ask this, for the reason
    `record_paths_in` exists: two readers of one tree must agree on which files
    count. A file one directory down, or one that is not YAML, was put there on
    purpose by somebody who is waiting to see it, so it is named, not skipped.
    """
    found: list[str] = []
    refused: list[Unreadable] = []
    for path in paths:
        if not path.startswith(f"{COMMENTS_DIR}/"):
            continue
        name = path.removeprefix(f"{COMMENTS_DIR}/")
        if "/" in name or not name.endswith(".yaml"):
            refused.append(
                Unreadable(
                    path=path,
                    why=f"comments are one file per record, directly in {COMMENTS_DIR}/ and "
                    f"named <record id>.yaml — move it to {COMMENTS_DIR}/"
                    f"{Path(name).stem}.yaml",
                )
            )
        else:
            found.append(path)
    return found, refused


def record_of(path: str) -> str:
    return Path(path).stem


def load_comments(root: Path) -> tuple[dict[str, Comments], list[Unreadable]]:
    """Every comments file in a plan on disk, the CLI's half of `_comments_at`."""
    folder = root / COMMENTS_DIR
    found = sorted(path for path in folder.rglob("*") if path.is_file()) if folder.is_dir() else []
    wanted, nested = comment_paths_in(path.relative_to(root).as_posix() for path in found)

    def parsed(relative: str) -> tuple[str, Comments]:
        return record_of(relative), parse_comments((root / relative).read_text("utf-8"))

    held, refused = readable(wanted, parsed)
    return dict(held), [*refused, *nested]


# --- merging ------------------------------------------------------------------


def _models(text: str) -> dict[str, Thread]:
    return {thread.id: thread for thread in parse_comments(text).threads}


def merge_comments(base: str, mine: str, theirs: str) -> tuple[str | None, str | None]:
    """Three-way merge of one comments file: (merged_text, conflict_sentence).

    The store's record merge would line-merge this file and wrap it in `---`
    delimiters — a clean merge that ruamel then refuses to load, committed with
    a real sha. So `store._merge` sends `comments/` here, and the deferred-push
    replay gets the same answer because it goes through the same `_verdict`.

    Adding a comment never depends on what else was added, so what this side
    did since `base` is replayed onto `theirs`: threads and comments added,
    resolutions and suggestions set, comments edited or deleted. Two sides
    changing the same field differently, or one deleting what the other
    changed, is the only refusal, and it names the thread.
    """
    sides = {"base": base, "mine": mine, "theirs": theirs}
    read, refused = readable(sides, lambda side: _models(sides[side]))
    if refused:
        return None, f"a comments file did not read ({refused[0].why}); nothing was merged"
    was, now, stored = read
    data = _load(theirs)

    def clash(thread_id: str) -> tuple[None, str]:
        return None, f"somebody changed thread {thread_id} before you, in the same place"

    for thread_id, thread in now.items():
        if thread_id not in was and thread_id not in stored:
            data["threads"].append(_thread_map(thread))
            continue
        # New since `base` on both sides is one side having read the other: a
        # save reads the file at the tip, and resolves a thread it found there.
        # What this side did is then measured from their copy.
        before = was[thread_id] if thread_id in was else stored[thread_id]
        if thread == before:
            continue
        if thread_id not in stored:
            # Deleted there and only resolved here: the resolution is moot, and
            # refusing it would refuse the record text it was committed with.
            if thread.model_copy(update={"resolved": before.resolved}) == before:
                continue
            return clash(thread_id)
        held = _thread_in(data, thread_id)
        there = stored[thread_id]
        if thread.suggestion != before.suggestion:
            if there.suggestion not in (before.suggestion, thread.suggestion):
                return clash(thread_id)
            held["suggestion"] = _text_value(thread.suggestion or "")
        if thread.resolved != before.resolved:
            if before.resolved is None and None not in (thread.resolved, there.resolved):
                pass  # resolved on both sides: they agree, and theirs was first
            elif there.resolved not in (before.resolved, thread.resolved):
                return clash(thread_id)
            elif thread.resolved is None:
                held.pop("resolved", None)
            elif "resolved" in held:
                held["resolved"] = _resolution_map(thread.resolved)
            else:
                at = list(held).index("comments")
                held.insert(at, "resolved", _resolution_map(thread.resolved))
        if _merge_replies(held, before, thread, there) is False:
            return clash(thread_id)

    for thread_id, before in was.items():
        if thread_id in now or thread_id not in stored:
            continue
        if stored[thread_id] != before:
            return clash(thread_id)
        data["threads"].remove(_thread_in(data, thread_id))
    return _dump(data), None


def _merge_replies(held: CommentedMap, before: Thread, mine: Thread, there: Thread) -> bool:
    """Replay one thread's comment changes onto `held`; False on a clash."""
    was = {comment.id: comment for comment in before.comments}
    now = {comment.id: comment for comment in mine.comments}
    stored = {comment.id: comment for comment in there.comments}
    seq = held["comments"]

    def index_of(comment_id: str) -> int:
        return next(at for at, item in enumerate(seq) if item.get("id") == comment_id)

    for comment_id, comment in now.items():
        if comment_id not in was:
            if comment_id in stored:
                if stored[comment_id] == comment:
                    continue
                return False
            seq.append(_comment_map(comment))
        elif comment != was[comment_id]:
            if comment_id not in stored or stored[comment_id] not in (was[comment_id], comment):
                return False
            seq[index_of(comment_id)] = _comment_map(comment)
    for comment_id, comment in was.items():
        if comment_id in now or comment_id not in stored:
            continue
        if stored[comment_id] != comment:
            return False
        del seq[index_of(comment_id)]
    return True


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


# How much of the stored context has to be where it was for an accept: enough
# to tell two copies of one word apart, little enough that an edit a sentence
# away does not refuse it.
NEAR = 12


def fits(anchor: Anchor, body: str, span: tuple[int, int]) -> bool:
    """Whether the words beside `span` are the ones the anchor was written beside.

    `locate` finds a quote wherever it is, which is right for drawing a thread
    and wrong for changing the text: with one of two `TBD`s filled in by hand,
    the one left is found, and accepting would rewrite the wrong one. Either
    side fitting is enough, so an edit on one side does not refuse it.
    """
    at, end = span
    left, right = anchor.before[-NEAR:], anchor.after[:NEAR]
    return (body[:at].endswith(left) if left else at == 0) or (
        body[end:].startswith(right) if right else end == len(body)
    )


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
    # The first and last line of `span`, counted from 0 — what the editor marks.
    lines: tuple[int, int] | None = None
    # Line, column and length of `span` as an `Anchor` counts them, so the page
    # can open a new thread's box where the panel's order will put the thread.
    place: tuple[int, int, int] | None = None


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
            rows = (body.count("\n", 0, span[0]), body.count("\n", 0, max(span[1] - 1, span[0])))
            column = span[0] - body.rfind("\n", 0, span[0])
            place = (rows[0] + 1, column, span[1] - span[0])
            open_.append(Located(thread=thread, state="open", span=span, lines=rows, place=place))
    open_.sort(key=lambda item: item.span)
    return [*whole, *open_, *outdated, *resolved]


def accepted_in(thread: Thread, committed: str, body: str) -> bool:
    """Whether `body` carries the suggestion where the quote was in `committed`.

    Asked when the text is committed, not when Accept was pressed: an accept
    undone before the save is a thread that stays open, and nothing has to
    watch the undo to know it. Judged by position, with the words either side
    of the quote: counting the suggestion missed every one that is part of its
    own quote, `two ranks` cut to `ranks` among them.
    """
    if thread.suggestion is None or thread.anchor is None:
        return False
    span = locate(thread.anchor, committed)
    if span is None:
        return False
    at, end = span
    placed = committed[max(0, at - NEAR) : at] + thread.suggestion + committed[end : end + NEAR]
    return body.count(placed) > committed.count(placed)


def open_count(comments: Comments | None) -> int:
    return sum(thread.resolved is None for thread in comments.threads) if comments else 0
