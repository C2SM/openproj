"""Review comments: the sidecar file, its operations, anchoring and merging.

See `design/review-comments.md`. The file is `comments/<record id>.yaml`, one
per record; the anchor is a quote re-found on every read, and a quote that can
no longer be found makes its thread outdated rather than gone.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path

import pygit2
import pytest
from fastapi.testclient import TestClient
from pages import unreadable_in
from pydantic import ValidationError
from test_coedit import Session, open_room
from test_gitdoor import ROUTES
from test_rekind_cli import plan  # noqa: F401 — the fixture
from test_store import commit_directly
from test_web import CLIENT_ID, CLIENT_SECRET, ORG, SECRET, SEED, SESSION_COOKIE, TASK

from openproj.auth import User, sign_session
from openproj.cli import main
from openproj.comments import (
    Anchor,
    Comment,
    Comments,
    Resolution,
    Thread,
    accepted_in,
    add_reply,
    add_thread,
    anchor_for,
    comments_path,
    delete_comment,
    edit_comment,
    edit_suggestion,
    fits,
    locate,
    located,
    merge_comments,
    mint,
    open_count,
    parse_comments,
    resolve,
    split_suggestion,
    unique_span,
    with_suggestion,
)
from openproj.model import MAX_BODY_BYTES, Record
from openproj.render.markdown import UNMATCHED, _body_html, _markdown, span_for
from openproj.render.shell import STATIC
from openproj.store import Store, _verdict
from openproj.web import create_app

WHEN = datetime(2026, 12, 8, 9, 12, tzinfo=UTC)

HAND_WRITTEN = """\
threads:
  # the appetite question, raised at the review
  - id: t0000001
    comments:
      - id: c0000001
        by: ann
        at: 2026-12-08T09:12:00Z
        body: "Is two weeks enough?"
  - id: t0000002
    comments:
      - id: c0000002
        by: bo
        at: 2026-12-08T09:13:00Z
        body: Fine by me.
"""


def comment(id: str = "c1234567", by: str = "ann", body: str = "Looks good.") -> Comment:
    return Comment(id=id, by=by, at=WHEN, body=body)


def thread(id: str = "t1234567", **fields) -> Thread:
    return Thread(id=id, comments=[comment()], **fields)


def test_comments_live_in_one_flat_file_per_record():
    assert comments_path("pitch-b20000") == "comments/pitch-b20000.yaml"


def test_a_file_round_trips_untouched_threads_byte_for_byte():
    after = add_reply(HAND_WRITTEN, "t0000002", comment("c0000003", "cy", "Agreed."))
    first_thread = HAND_WRITTEN.split("  - id: t0000002")[0]
    assert after.startswith(first_thread)
    replies = parse_comments(after).threads[1].comments
    assert [c.id for c in replies] == ["c0000002", "c0000003"]


def test_a_new_thread_is_written_into_a_file_that_did_not_exist():
    text = add_thread(None, thread())
    assert [t.id for t in parse_comments(text).threads] == ["t1234567"]


def test_a_multi_line_comment_survives_the_trip():
    body = "First line.\n\nSecond paragraph, with: a colon and # a hash.\n"
    text = add_thread(None, Thread(id="t1234567", comments=[comment(body=body)]))
    assert parse_comments(text).threads[0].comments[0].body == body


def test_editing_a_comment_marks_it_edited():
    text = edit_comment(HAND_WRITTEN, "c0000002", "Fine by me, mostly.", WHEN)
    edited = parse_comments(text).threads[1].comments[0]
    assert (edited.body, edited.edited) == ("Fine by me, mostly.", WHEN)


def test_deleting_an_opening_comment_deletes_its_thread():
    text = delete_comment(HAND_WRITTEN, "c0000001")
    assert [t.id for t in parse_comments(text).threads] == ["t0000002"]


def test_deleting_a_reply_keeps_its_thread():
    text = add_reply(HAND_WRITTEN, "t0000001", comment("c0000009"))
    text = delete_comment(text, "c0000009")
    assert [c.id for c in parse_comments(text).threads[0].comments] == ["c0000001"]


def test_deleting_the_last_thread_leaves_an_empty_list():
    text = delete_comment(delete_comment(HAND_WRITTEN, "c0000001"), "c0000002")
    assert parse_comments(text).threads == []


def test_a_suggestion_cannot_be_edited_once_resolved():
    text = add_thread(None, thread(suggestion="three weeks"))
    text = resolve(text, "t1234567", Resolution(by="bo", at=WHEN, how="resolved"))
    with pytest.raises(ValueError):
        edit_suggestion(text, "t1234567", "four weeks", WHEN)


def test_an_unknown_id_is_a_lookup_error():
    with pytest.raises(LookupError):
        add_reply(HAND_WRITTEN, "t9999999", comment())
    with pytest.raises(LookupError):
        delete_comment(HAND_WRITTEN, "c9999999")


def test_minted_ids_have_the_shape_the_routes_accept():
    assert mint("t")[0] == "t" and len(mint("t")) == 8
    assert mint("c")[0] == "c" and int(mint("c")[1:], 16) >= 0


def test_parse_refuses_a_list_and_a_thread_without_comments():
    with pytest.raises(ValueError):
        parse_comments("- just\n- a list\n")
    with pytest.raises(ValidationError):
        parse_comments("threads:\n  - id: t1234567\n")


def test_parse_refuses_an_id_the_routes_would_not_take():
    for thread_id, comment_id in (("t1", "c1234567"), ("t1234567", "c1"), ("c1234567", "c7654321")):
        text = HAND_WRITTEN.replace("t0000001", thread_id).replace("c0000001", comment_id)
        with pytest.raises(ValidationError, match="seven hex digits"):
            parse_comments(text)


def test_a_merge_with_a_side_that_does_not_read_names_why():
    merged, problem = merge_comments(HAND_WRITTEN, "threads: [\n", HAND_WRITTEN)
    assert merged is None
    assert problem.startswith("a comments file did not read (") and "line" in problem, problem


# Anchoring. Offsets are Python string indices and never leave Python.

BODY = "The appetite is two weeks of build, then cool-down.\nTwo weeks is tight.\n"


def test_an_anchor_records_line_and_column():
    start = BODY.index("Two weeks")
    anchor = anchor_for(BODY, start, start + len("Two weeks"), "abc123")
    assert (anchor.quote, anchor.line, anchor.column) == ("Two weeks", 2, 1)
    assert anchor.before.endswith("cool-down.\n")


def test_locate_finds_a_unique_quote():
    anchor = anchor_for(BODY, 16, 25, "abc")
    assert BODY[slice(*locate(anchor, BODY))] == "two weeks"


def test_locate_picks_between_repeats_by_context():
    body = "alpha beta gamma\nzeta beta eta\n"
    second = body.index("beta", 10)
    anchor = anchor_for(body, second, second + 4, "abc")
    edited = "inserted line\n" + body
    assert locate(anchor, edited)[0] == edited.index("beta", 25)


def test_locate_falls_back_to_the_nearest_line():
    body = "x beta\nx beta\nx beta\n"
    third = body.rindex("beta")
    anchor = Anchor(commit="abc", quote="beta", line=3, column=3)
    assert locate(anchor, body) == (third, third + 4)


def test_locate_answers_none_when_the_quote_is_gone():
    anchor = anchor_for(BODY, 16, 25, "abc")
    assert locate(anchor, BODY.replace("two weeks", "three weeks")) is None


def test_a_quote_beside_an_emoji_round_trips():
    body = "👍 done — ok"
    start = body.index("done")
    anchor = anchor_for(body, start, start + 4, "abc")
    assert anchor.column == 3
    assert body[slice(*locate(anchor, body))] == "done"


def test_unique_span_names_the_count():
    assert unique_span(BODY, "two weeks") == (16, 25)
    assert "not in the record" in unique_span(BODY, "four weeks")
    assert "2 times" in unique_span("ab ab", "ab")


def test_located_orders_whole_open_outdated_resolved():
    gone = Anchor(commit="abc", quote="nowhere", line=1, column=1)
    late = anchor_for(BODY, BODY.index("tight"), BODY.index("tight") + 5, "abc")
    early = anchor_for(BODY, 16, 25, "abc")
    done = Resolution(by="ann", at=WHEN, how="resolved")
    text = None
    for each in (
        thread("t0000005", resolved=done),
        thread("t0000004", anchor=gone),
        thread("t0000003", anchor=late),
        thread("t0000002", anchor=early),
        thread("t0000001"),
    ):
        text = add_thread(text, each)
    comments = parse_comments(text)
    states = [(item.thread.id, item.state) for item in located(comments, BODY)]
    assert states == [
        ("t0000001", "whole"),
        ("t0000002", "open"),
        ("t0000003", "open"),
        ("t0000004", "outdated"),
        ("t0000005", "resolved"),
    ]
    assert open_count(comments) == 4


# The store merges a comments file by thread. Its record merge would line-merge
# the YAML and wrap it in `---` frontmatter delimiters — a clean merge,
# committed, that nothing can read back.

PLAN_COMMENTS = "comments/task-c00001.yaml"


@pytest.fixture
def plan_store(tmp_path):
    path = tmp_path / "plan.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(path, {PLAN_COMMENTS: HAND_WRITTEN}, "seed")
    store = Store(path)
    yield store
    store.close()


def test_two_new_threads_from_two_writers_both_survive(plan_store):
    base = plan_store.head()
    first = plan_store.write(
        PLAN_COMMENTS, add_thread(HAND_WRITTEN, thread("t000000a")), base, "ann", "c: comment"
    )
    second = plan_store.write(
        PLAN_COMMENTS, add_thread(HAND_WRITTEN, thread("t000000b")), base, "bo", "c: comment"
    )
    assert first.outcome == "committed" and second.outcome == "merged"
    stored = parse_comments(plan_store.read(plan_store.head(), PLAN_COMMENTS))
    assert [t.id for t in stored.threads] == ["t0000001", "t0000002", "t000000a", "t000000b"]


def test_a_resolve_and_a_reply_on_one_thread_both_survive(plan_store):
    base = plan_store.head()
    done = Resolution(by="ann", at=WHEN, how="resolved")
    plan_store.write(PLAN_COMMENTS, resolve(HAND_WRITTEN, "t0000001", done), base, "ann", "c")
    answer = plan_store.write(
        PLAN_COMMENTS, add_reply(HAND_WRITTEN, "t0000001", comment("c000000f")), base, "bo", "c"
    )
    assert answer.outcome == "merged"
    merged = parse_comments(plan_store.read(plan_store.head(), PLAN_COMMENTS)).threads[0]
    assert merged.resolved == done
    assert [c.id for c in merged.comments] == ["c0000001", "c000000f"]


def test_two_edits_of_one_comment_refuse(plan_store):
    base = plan_store.head()
    edited = edit_comment(HAND_WRITTEN, "c0000002", "A", WHEN)
    plan_store.write(PLAN_COMMENTS, edited, base, "a", "c")
    answer = plan_store.write(
        PLAN_COMMENTS, edit_comment(HAND_WRITTEN, "c0000002", "B", WHEN), base, "b", "c"
    )
    assert answer.outcome == "conflict"
    assert "t0000002" in answer.conflict


def test_a_delete_and_an_edit_of_one_comment_refuse():
    edited = edit_comment(HAND_WRITTEN, "c0000002", "changed", WHEN)
    deleted = delete_comment(HAND_WRITTEN, "c0000002")
    text, problem = merge_comments(HAND_WRITTEN, deleted, edited)
    assert text is None and "t0000002" in problem


def test_the_replay_merges_comments_the_way_a_write_does():
    mine = add_thread(HAND_WRITTEN, thread("t000000a"))
    theirs = add_reply(HAND_WRITTEN, "t0000002", comment("c000000e"))
    assert _verdict(PLAN_COMMENTS, HAND_WRITTEN, mine, theirs) == merge_comments(
        HAND_WRITTEN, mine, theirs
    )


def test_two_writers_creating_the_file_both_survive():
    mine = add_thread(None, thread("t000000a"))
    theirs = add_thread(None, thread("t000000b"))
    text, problem = _verdict(PLAN_COMMENTS, None, mine, theirs)
    assert problem is None
    assert [t.id for t in parse_comments(text).threads] == ["t000000b", "t000000a"]


def test_a_record_file_still_merges_as_before():
    base = "---\ntitle: a\nstatus: ready\n---\nbody\n"
    mine = "---\ntitle: b\nstatus: ready\n---\nbody\n"
    theirs = "---\ntitle: a\nstatus: done\n---\nbody\n"
    text, problem = _verdict("tasks/task-c00001.md", base, mine, theirs)
    assert problem is None and "title: b" in text and "status: done" in text


# Reading. A comments file that will not read costs that record's comments and
# nothing else, and says so on every page and in `openproj check` — the rule
# every plan file is held to.


@pytest.fixture
def door(tmp_path):
    path = tmp_path / "plan.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(path, SEED, "seed the corpus")

    def push(files: dict[str, str]) -> None:
        commit_directly(path, SEED | files, "a person edits comments")

    return path, push


def test_a_broken_comments_file_costs_that_file_and_nothing_else(door):
    path, push = door
    push({f"comments/{TASK}.yaml": "threads: [\n"})
    with TestClient(create_app(path, auth="dev")) as client:
        for route in ROUTES:
            assert client.get(route).status_code == 200, route
        for route in ROUTES:
            if route in ("/api/index.json", "/healthz"):
                continue
            named = unreadable_in(client.get(route).text)
            assert any(f"comments/{TASK}.yaml" in line for line in named), route


def test_a_nested_comments_file_is_named_not_read(door):
    path, push = door
    push({f"comments/old/{TASK}.yaml": HAND_WRITTEN})
    with TestClient(create_app(path, auth="dev")) as client:
        named = unreadable_in(client.get(f"/detail/{TASK}").text)
    assert any(f"comments/old/{TASK}.yaml" in line for line in named)


def test_index_carries_the_comments_of_each_record(door):
    path, push = door
    push({f"comments/{TASK}.yaml": HAND_WRITTEN})
    with TestClient(create_app(path, auth="dev")) as client:
        answer = client.get("/api/index.json").json()
    assert answer["unreadable"] == []
    assert [t["id"] for t in answer["comments"][TASK]["threads"]] == ["t0000001", "t0000002"]


def write_plan(root, files: dict[str, str]) -> None:
    for relative, text in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def test_check_names_a_broken_comments_file_as_a_blocker(tmp_path, capsys):
    write_plan(tmp_path, SEED | {f"comments/{TASK}.yaml": "threads: [\n"})
    code = main(["check", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 1
    assert f"blocker: comments/{TASK}.yaml: this comments file does not read" in out
    assert "not a record" not in out


def test_check_warns_about_comments_on_a_missing_record(tmp_path, capsys):
    write_plan(tmp_path, SEED | {"comments/task-ffffff.yaml": HAND_WRITTEN})
    main(["check", str(tmp_path)])
    out = capsys.readouterr().out
    assert "warning: comments/task-ffffff.yaml: " in out


# From a selection in the rendered page to the exact source, and from a source
# span to a highlight. Python does both, from one walk over the tokens.


def selected(body: str, text: str, before: str = "", lines: tuple[int, int] | None = None):
    first, last = lines or (1, body.count("\n") + 1)
    answer = span_for(body, first, last, text, before)
    return answer if isinstance(answer, str) else body[slice(*answer)]


def test_a_selection_across_bold_takes_the_bold_with_it():
    assert selected("foo **bar** baz\n", "foo bar") == "foo **bar**"


def test_a_selection_inside_bold_leaves_the_markers():
    assert selected("foo **bar baz** qux\n", "bar") == "bar"


def test_a_selection_of_a_link_takes_the_whole_link():
    body = "see [the docs](https://example.org/x) now\n"
    assert selected(body, "the docs") == "[the docs](https://example.org/x)"


def test_a_selection_in_a_code_span_takes_the_backticks():
    assert selected("run `make test` now\n", "make test") == "`make test`"


def test_a_selection_inside_a_list_item():
    body = "- first point\n- second point here\n"
    assert selected(body, "second point") == "second point"


def test_a_selection_inside_a_table_cell():
    body = "| a | b |\n|---|---|\n| one | two words |\n"
    assert selected(body, "two words") == "two words"


def test_a_selection_across_two_paragraphs():
    body = "First para ends here.\n\nSecond starts now.\n"
    assert selected(body, "ends here.\n\nSecond") == "ends here.\n\nSecond"


def test_a_selection_below_an_html_comment_maps_to_the_raw_body():
    body = "<!-- guidance\nfor the shaper -->\nThe real text is here.\n"
    assert selected(body, "real text") == "real text"


def test_a_selection_beside_an_emoji_maps_to_source():
    body = "👍 done — and **🎉 shipped**\n"
    assert selected(body, "done") == "done"
    assert selected(body, "🎉 shipped") == "**🎉 shipped**"


def test_the_text_before_tells_repeats_apart():
    body = "alpha beta. gamma beta.\n"
    span = span_for(body, 1, 1, "beta", "gamma ")
    assert span == (body.rindex("beta"), body.rindex("beta") + 4)


def test_an_ambiguous_selection_is_refused_with_a_sentence():
    answer = span_for("beta beta\n", 1, 1, "beta", "")
    assert isinstance(answer, str) and "select" in answer


def test_a_selection_that_is_not_there_is_refused():
    assert isinstance(span_for("alpha\n", 1, 1, "omega", ""), str)


class Nesting(HTMLParser):
    VOID = {"br", "hr", "img", "input", "meta", "link"}

    def __init__(self):
        super().__init__()
        self.stack: list[str] = []
        self.marks = 0

    def handle_starttag(self, tag, attrs):
        if tag == "mark":
            self.marks += 1
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack and self.stack[-1] == tag, (self.stack, tag)
        self.stack.pop()


def test_a_mark_across_bold_is_split_into_valid_markup():
    body = "foo **bar baz** qux\n"
    start = body.index("bar")
    html = str(_markdown(body, STATIC, marks=[(start - 4, start + 7, "t1234567")]))
    parser = Nesting()
    parser.feed(html)
    assert parser.stack == [] and parser.marks >= 2
    assert 'data-thread="t1234567"' in html


def test_a_mark_across_a_wrapped_line_is_one_mark():
    # The newline is a token of its own, and was left outside both halves: a
    # gap in the highlight wherever the body happened to wrap.
    body = "Metrics are computed\nin float64, as the other metrics are.\n"
    html = str(_markdown(body, STATIC, marks=[(0, len(body) - 1, "t1234567")]))
    parser = Nesting()
    parser.feed(html)
    assert parser.stack == [] and parser.marks == 1


def test_overlapping_marks_both_cover_the_words_they_share():
    # Only the first thread was drawn on a shared word, so the second quote
    # looked shorter than what its card said it was about.
    body = "foo bar baz qux\n"
    marks = [(0, 11, "t1111111"), (4, 15, "t2222222")]
    html = str(_markdown(body, STATIC, marks=marks))
    parser = Nesting()
    parser.feed(html)
    assert parser.stack == []
    assert (
        '<mark class="cm" data-thread="t1111111"><mark class="cm" data-thread="t2222222">'
        "bar baz</mark></mark>"
    ) in html
    assert '<mark class="cm" data-thread="t2222222"> qux</mark>' in html


def test_a_mark_below_an_html_comment_lands_on_its_words():
    body = "<!-- a\nb -->\nThe real text.\n"
    start = body.index("real")
    record_html = str(_body_html_of(body, [(start, start + 4, "t1234567")]))
    assert '<mark class="cm" data-thread="t1234567">real</mark>' in record_html


def test_a_mark_that_cannot_be_placed_does_not_break_the_page():
    body = "```\ncode here\n```\n"
    html = str(_markdown(body, STATIC, marks=[(4, 8, "t1234567")]))
    assert "code here" in html


def _body_html_of(body: str, marks):
    record = Record(id="task-c00001", kind="task", title="t", body=body)
    return _body_html(record, STATIC, marks=marks)


class Node:
    """A parsed element with its children — enough tree to ask what is inside what."""

    def __init__(self, tag: str, attrs: dict[str, str], parent: Node | None = None):
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children: list[Node | str] = []

    def text(self) -> str:
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)

    def words(self) -> str:
        return " ".join(self.text().split())

    def all(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> list[Node]:
        found = []
        for child in self.children:
            if isinstance(child, str):
                continue
            classes = child.attrs.get("class", "").split()
            if (
                (tag is None or child.tag == tag)
                and (cls is None or cls in classes)
                and all(child.attrs.get(k.replace("_", "-")) == v for k, v in attrs.items())
            ):
                found.append(child)
            found.extend(child.all(tag, cls, **attrs))
        return found

    def first(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> Node | None:
        found = self.all(tag, cls, **attrs)
        return found[0] if found else None


class _Tree(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.at = Node("#root", {})

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: v or "" for k, v in attrs}, self.at)
        self.at.children.append(node)
        if tag not in self.VOID:
            self.at = node

    def handle_endtag(self, tag):
        walk = self.at
        while walk is not None and walk.tag != tag:
            walk = walk.parent
        if walk is not None and walk.parent is not None:
            self.at = walk.parent

    def handle_data(self, data):
        self.at.children.append(data)


def tree(html: str) -> Node:
    parser = _Tree()
    parser.feed(html)
    return parser.root


# The panel, server side.

# The seed's own body for TASK, as `parse_text` hands it over.
TASK_BODY = (
    "The artefact shows up at the drum seam only, and only with two ranks.\n"
    "It is not visible in the tapdeck reference data.\n"
)


def review_of_task() -> str:
    def on(quote: str) -> Anchor:
        start = TASK_BODY.index(quote)
        return anchor_for(TASK_BODY, start, start + len(quote), "0" * 40)

    text = add_thread(None, Thread(id="t0000001", comments=[comment("c0000001", "bo", "Scope?")]))
    text = add_thread(
        text, Thread(id="t0000002", anchor=on("drum seam"), comments=[comment("c0000002")])
    )
    text = add_thread(
        text,
        Thread(
            id="t0000003",
            anchor=on("two ranks"),
            suggestion="two or more ranks",
            comments=[comment("c0000003", "cy", "Also three.")],
        ),
    )
    gone = Anchor(commit="abcdef1234", quote="four ranks", line=2, column=40)
    text = add_thread(text, Thread(id="t0000004", anchor=gone, comments=[comment("c0000004")]))
    done = Resolution(by="ann", at=WHEN, how="resolved")
    return add_thread(
        text, Thread(id="t0000005", resolved=done, comments=[comment("c0000005", "bo", "Ok")])
    )


def signed_in(client: TestClient, login: str = "ann") -> TestClient:
    client.cookies.set(SESSION_COOKIE, sign_session(User(login=login, member=True), SECRET))
    return client


@pytest.fixture
def reviewed(door):
    path, push = door
    push({f"comments/{TASK}.yaml": review_of_task()})
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        yield path, client


@pytest.fixture
def as_production(door):
    """The same plan behind a real sign-in, where nobody signed in is a reader:
    under `--auth dev` everybody may write, so a reader is only a reader here."""
    path, push = door
    push({f"comments/{TASK}.yaml": review_of_task()})
    app = create_app(
        path,
        auth="github",
        org=ORG,
        secret=SECRET,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )
    with TestClient(app) as client:
        yield path, client


def page_of(client: TestClient) -> Node:
    return tree(client.get(f"/detail/{TASK}").text)


def panel_of(page: Node) -> Node:
    return page.first(id="comments")


def card(page: Node, thread_id: str) -> Node:
    return panel_of(page).first(cls="cm-thread", data_thread=thread_id)


def test_the_record_page_draws_the_panel_and_its_marks(reviewed):
    _, client = reviewed
    page = page_of(signed_in(client))
    marks = {mark.attrs["data-thread"]: mark.text() for mark in page.all("mark", "cm")}
    assert marks == {"t0000002": "drum seam", "t0000003": "two ranks"}
    assert page.first(id="comments-toggle").words() == "Comments 4"
    cards = [one.attrs["data-thread"] for one in panel_of(page).all(cls="cm-thread")]
    assert cards == ["t0000001", "t0000002", "t0000003", "t0000004", "t0000005"]


def test_an_outdated_thread_shows_its_quote_and_no_link(reviewed):
    _, client = reviewed
    outdated = card(page_of(client), "t0000004")
    assert "four ranks" in outdated.first(cls="cm-quote").text()
    assert "abcdef1" in outdated.first(cls="cm-outdated").text()
    assert outdated.all("a") == []


def test_resolved_threads_are_folded(reviewed):
    _, client = reviewed
    fold = panel_of(page_of(client)).first("details", "cm-resolved-fold")
    assert "1 resolved" in fold.first("summary").text()
    assert fold.first(cls="cm-thread", data_thread="t0000005") is not None


def test_a_suggestion_offers_accept_to_a_writer_and_nothing_to_a_reader(as_production):
    _, client = as_production
    reader = page_of(client)
    assert panel_of(reader).all("button", "cm-accept") == []
    assert panel_of(reader).all("textarea") == []
    writer = page_of(signed_in(client))
    assert len(card(writer, "t0000003").all("button", "cm-accept")) == 1
    assert card(writer, "t0000004").all("button", "cm-accept") == []


def test_a_comment_body_is_markdown_and_escaped(door):
    path, push = door
    hostile = "**bold** <script>alert(1)</script> x onmouseover=alert(1) y"
    text = add_thread(None, Thread(id="t0000001", comments=[comment(body=hostile)]))
    push({f"comments/{TASK}.yaml": text})
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        body = panel_of(page_of(client)).first(cls="cm-body")
    assert body.first("strong").text() == "bold"
    # Drawn as words: no element, and the payload still there to read.
    assert body.all("script") == [] and "alert(1)" in body.text()


# The write API. Every route is a commit of one file — two when an accepted
# suggestion changes the record too — with a message made of server-minted ids
# and fixed words.

COMMENTS_OF_TASK = f"comments/{TASK}.yaml"


def git_file(path, commit: str, name: str) -> str | None:
    repo = pygit2.Repository(str(path))
    try:
        return repo.revparse_single(f"{commit}:{name}").data.decode("utf-8")
    except KeyError:
        return None


def last_commit(path) -> pygit2.Commit:
    repo = pygit2.Repository(str(path))
    return repo.get(repo.head.target)


def base_of(client: TestClient) -> str:
    return client.get("/healthz").json()["head"]


def post(client: TestClient, url: str, **payload):
    return client.post(url, json={"base_commit": base_of(client), **payload})


def stored_review(path) -> Comments:
    return parse_comments(git_file(path, str(last_commit(path).id), COMMENTS_OF_TASK))


def test_a_whole_record_comment_is_committed(reviewed):
    path, client = reviewed
    answer = post(signed_in(client), f"/api/comments/{TASK}", body="Looks right.")
    assert answer.status_code == 200, answer.text
    commit = last_commit(path)
    assert commit.message.splitlines()[0] == f"{TASK}: comment"
    assert commit.author.name == "ann"
    newest = stored_review(path).threads[-1]
    assert newest.anchor is None and newest.comments[0].body == "Looks right."
    assert newest.comments[0].by == "ann"


def test_a_selection_becomes_an_anchor_and_then_a_thread(reviewed):
    path, client = reviewed
    signed_in(client)
    anchor = post(
        client,
        f"/api/comments/{TASK}/anchor",
        selected="tapdeck reference",
        before="It is not visible in the ",
        # What the page sends: the paragraph's `data-startline`, both ends.
        startline=1,
        endline=1,
    )
    assert anchor.status_code == 200, anchor.text
    assert anchor.json()["quote"] == "tapdeck reference"
    made = post(
        client,
        f"/api/comments/{TASK}",
        body="Which data?",
        anchor=anchor.json(),
        suggestion="tapdeck v2 reference",
    )
    assert made.status_code == 200, made.text
    newest = stored_review(path).threads[-1]
    assert newest.anchor.quote == "tapdeck reference"
    assert newest.suggestion == "tapdeck v2 reference"


def test_a_selection_that_cannot_be_matched_is_a_sentence(reviewed):
    _, client = reviewed
    answer = post(
        signed_in(client),
        f"/api/comments/{TASK}/anchor",
        selected="not in this record",
        before="",
        startline=1,
        endline=3,
    )
    assert answer.status_code == 422
    assert "select" in answer.json()["detail"]


def test_an_anchor_that_no_longer_fits_is_refused(reviewed):
    _, client = reviewed
    forged = {"commit": "x", "quote": "drum seam", "line": 9, "column": 1}
    answer = post(signed_in(client), f"/api/comments/{TASK}", body="x", anchor=forged)
    assert answer.status_code == 422


def test_a_reply_an_edit_a_resolve_and_a_delete(reviewed):
    path, client = reviewed
    signed_in(client)
    assert post(client, f"/api/comments/{TASK}/t0000002/reply", body="Yes.").status_code == 200
    assert last_commit(path).message.splitlines()[0] == f"{TASK}: reply"
    edited = post(client, f"/api/comments/{TASK}/c0000002/edit", body="Edited.")
    assert edited.status_code == 200, edited.text
    assert last_commit(path).message.splitlines()[0] == f"{TASK}: comment edited"
    assert post(client, f"/api/comments/{TASK}/t0000002/resolve").status_code == 200
    assert last_commit(path).message.splitlines()[0] == f"{TASK}: comment resolved"
    gone = post(client, f"/api/comments/{TASK}/c0000001/delete")
    assert gone.status_code == 200, gone.text
    assert last_commit(path).message.splitlines()[0] == f"{TASK}: comment deleted"
    threads = {t.id: t for t in stored_review(path).threads}
    assert "t0000001" not in threads
    assert threads["t0000002"].resolved.by == "ann"
    assert [c.body for c in threads["t0000002"].comments] == ["Edited.", "Yes."]


def test_anyone_may_delete_anyones_comment(reviewed):
    path, client = reviewed
    gone = post(signed_in(client, "dee"), f"/api/comments/{TASK}/c0000003/delete")
    assert gone.status_code == 200
    assert "t0000003" not in {t.id for t in stored_review(path).threads}


@pytest.mark.parametrize("bad", ["T1234567", "c123", "t12345678", "x0000001", "t000000g"])
def test_comment_routes_refuse_an_id_that_is_not_one(reviewed, bad):
    _, client = reviewed
    answer = post(signed_in(client), f"/api/comments/{TASK}/{bad}/reply", body="x")
    assert answer.status_code == 404


def test_a_comment_cannot_forge_a_trailer(reviewed):
    path, client = reviewed
    sneaky = "fine\n\nCo-authored-by: Mallory <m@example.invalid>"
    post(signed_in(client), f"/api/comments/{TASK}", body=sneaky)
    assert last_commit(path).message.strip() == f"{TASK}: comment"


def test_accept_credits_the_suggester_and_changes_the_record(reviewed):
    path, client = reviewed
    answer = post(signed_in(client), f"/api/comments/{TASK}/t0000003/accept")
    assert answer.status_code == 200, answer.text
    commit = last_commit(path)
    lines = commit.message.splitlines()
    assert lines[0] == f"{TASK}: suggestion accepted"
    assert any(line.startswith("Co-authored-by: cy <") for line in lines)
    record = git_file(path, str(commit.id), f"tasks/{TASK}.md")
    assert "only with two or more ranks." in record
    assert stored_review(path).threads[2].resolved.how == "accepted"


def test_accept_refuses_an_outdated_suggestion(door):
    path, push = door
    gone = Anchor(commit="abc", quote="four ranks", line=2, column=1)
    text = add_thread(
        None, Thread(id="t0000009", anchor=gone, suggestion="five", comments=[comment()])
    )
    push({COMMENTS_OF_TASK: text})
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        answer = post(signed_in(client), f"/api/comments/{TASK}/t0000009/accept")
    assert answer.status_code == 409


def test_accept_refuses_while_a_room_is_open(reviewed):
    _, client = reviewed
    with open_room(client, "bo") as socket:
        Session(socket, "bo").hello()
        answer = post(signed_in(client), f"/api/comments/{TASK}/t0000003/accept")
    assert answer.status_code == 409
    assert "bo is editing this record" in answer.json()["detail"]



# Accept from the editor: the suggestion goes into the text, and the commit that
# writes the text resolves the thread — in a room or through PATCH alike.

ACCEPTED_BODY = TASK_BODY.replace("two ranks", "two or more ranks")


def test_an_accept_in_the_room_lands_with_the_text_in_one_commit(reviewed):
    path, client = reviewed
    with open_room(client, "bo") as socket:
        bo = Session(socket, "bo")
        bo.hello()
        bo.type(TASK_BODY.index("two ranks") + len("two"), " or more")
        socket.send_json({"t": "accept", "thread": "t0000003"})
        bo.save()
        bo.take("saved")
    commit = last_commit(path)
    lines = commit.message.splitlines()
    assert lines[0] == f"{TASK}: body, suggestion accepted"
    assert any(line.startswith("Co-authored-by: cy <") for line in lines)
    assert "two or more ranks" in git_file(path, str(commit.id), f"tasks/{TASK}.md")
    assert stored_review(path).threads[2].resolved.how == "accepted"


def test_an_accept_undone_before_the_commit_leaves_the_thread_open(reviewed):
    path, client = reviewed
    at = TASK_BODY.index("two ranks") + len("two")
    with open_room(client, "bo") as socket:
        bo = Session(socket, "bo")
        bo.hello()
        bo.type(at, " or more")
        socket.send_json({"t": "accept", "thread": "t0000003"})
        before = bo.doc.get_state()
        del bo.text[at : at + len(" or more")]
        bo.send(bo.doc.get_update(before))
        bo.type(0, "Note: ")
        bo.save()
        bo.take("saved")
    commit = last_commit(path)
    assert commit.message.splitlines()[0] == f"{TASK}: body"
    assert stored_review(path).threads[2].resolved is None


def test_an_accept_frame_for_a_resolved_thread_is_refused(reviewed):
    _, client = reviewed
    with open_room(client, "bo") as socket:
        bo = Session(socket, "bo")
        bo.hello()
        socket.send_json({"t": "accept", "thread": "t0000005"})
        refused = bo.take("accept-refused")
    assert refused["thread"] == "t0000005"
    assert "open suggestion" in refused["why"]


def test_an_accept_through_patch_lands_with_the_save(reviewed):
    path, client = reviewed
    answer = signed_in(client).patch(
        f"/api/record/{TASK}",
        json={"base_commit": base_of(client), "fields": {}, "body": ACCEPTED_BODY,
              "accepts": ["t0000003"]},
    )
    assert answer.status_code == 200, answer.text
    commit = last_commit(path)
    lines = commit.message.splitlines()
    assert lines[0] == f"{TASK}: body, suggestion accepted"
    assert any(line.startswith("Co-authored-by: cy <") for line in lines)
    assert stored_review(path).threads[2].resolved.how == "accepted"


def test_a_patch_without_the_suggestion_in_it_leaves_the_thread_open(reviewed):
    path, client = reviewed
    answer = signed_in(client).patch(
        f"/api/record/{TASK}",
        json={"base_commit": base_of(client), "fields": {}, "body": "Note: " + TASK_BODY,
              "accepts": ["t0000003"]},
    )
    assert answer.status_code == 200, answer.text
    assert last_commit(path).message.splitlines()[0] == f"{TASK}: body"
    assert stored_review(path).threads[2].resolved is None


def test_accepted_in_judges_by_position():
    committed = "Only with two ranks of the run.\n"
    thread = Thread(
        id="t0000001",
        anchor=anchor_for(committed, committed.index("two ranks"), committed.index(" of"), "a"),
        suggestion="ranks",
        comments=[comment()],
    )
    # A suggestion that is part of its own quote: counting it saw no change.
    assert accepted_in(thread, committed, committed.replace("two ranks", "ranks"))
    assert not accepted_in(thread, committed, committed)
    # The words somewhere else are not the suggestion where the quote was.
    assert not accepted_in(thread, committed, committed + "ranks\n")
    deletion = thread.model_copy(update={"suggestion": ""})
    assert accepted_in(deletion, committed, committed.replace("two ranks", ""))
    assert not accepted_in(deletion, committed, committed)


def test_an_open_thread_carries_its_lines_for_the_editor(reviewed):
    _, client = reviewed
    drum = card(page_of(signed_in(client)), "t0000002")
    assert drum.attrs["data-lines"] == "0 0"

def test_an_oversized_comment_is_413(reviewed):
    _, client = reviewed
    answer = post(signed_in(client), f"/api/comments/{TASK}", body="x" * (MAX_BODY_BYTES // 8 + 1))
    assert answer.status_code == 413


def test_a_comments_file_that_does_not_read_refuses_a_write_by_name(door):
    path, push = door
    push({COMMENTS_OF_TASK: "threads: [unclosed\n"})
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        answer = post(signed_in(client), f"/api/comments/{TASK}", body="Hello")
    assert answer.status_code == 422
    assert COMMENTS_OF_TASK in answer.json()["detail"]

def test_a_signed_out_reader_cannot_comment(as_production):
    _, client = as_production
    assert post(client, f"/api/comments/{TASK}", body="x").status_code in (401, 403)


def test_the_panel_comes_back_as_server_markup(reviewed):
    _, client = reviewed
    answer = signed_in(client).get(f"/api/comments/{TASK}").json()
    assert answer["open"] == 4
    assert 'data-thread="t0000002"' in answer["panel"]
    assert '<mark class="cm" data-thread="t0000002">drum seam</mark>' in answer["body"]



# The panel's script, driven. Every card is the server's markup: a press posts,
# asks for the panel again and swaps what came back in, so these follow one
# press through the wire and back onto the page.

PRESS = """
(async () => {
  const button = document.querySelector('%s');
  const press = new Event('click');
  press.target = button;
  button.closest('article.record').dispatchEvent(press);
  for (let i = 0; i < 50; i++) await Promise.resolve();
  return {
    panel: document.getElementById('comments').innerHTML,
    // The shim keeps a parsed element's markup as children, not as innerHTML,
    // so whether the card is still there is asked of the document.
    kept: !!document.getElementById('thread-t0000002'),
    count: document.querySelector('#comments-toggle .cm-n').textContent,
    // Where the shell's `announce` writes: the page's own `#state` when it has
    // one, which the record page does.
    said: (document.getElementById('state') || document.getElementById('announce'))
      .textContent,
  };
})()
"""


def review_calls(answer: dict) -> list[tuple[str, str]]:
    return [
        (call["method"], call["url"])
        for call in answer["calls"]
        if call["url"].startswith("/api/comments/")
    ]


def test_the_record_page_carries_the_panel_script_once(reviewed):
    _, client = reviewed
    page = signed_in(client).get(f"/detail/{TASK}").text
    scripts = [one.text() for one in tree(page).all("script")]
    assert sum("function reviewWrite" in one for one in scripts) == 1


def test_resolving_posts_then_swaps_in_the_server_panel(reviewed):
    from test_injection import run_js

    _, client = reviewed
    client = signed_in(client)
    page = client.get(f"/detail/{TASK}").text
    after = {"head": "f" * 40, "open": 3, "panel": "<h2>Comments</h2><p>swapped</p>",
             "body": "<p>the body</p>"}
    answer = run_js(
        page,
        PRESS % "#thread-t0000002 .cm-resolve",
        page=True,
        replies=[{"json": {"commit": "f" * 40}}, {"json": after}],
    )
    assert answer["settled"], answer["errors"]
    assert review_calls(answer) == [
        ("POST", f"/api/comments/{TASK}/t0000002/resolve"),
        ("GET", f"/api/comments/{TASK}"),
    ]
    sent = json.loads(answer["calls"][0]["body"])
    assert sent["base_commit"] == base_of(client)
    assert "swapped" in answer["value"]["panel"]
    assert answer["value"]["count"] == "3"
    assert answer["value"]["said"] == "Resolved"


def test_a_refused_press_says_why_and_leaves_the_panel(reviewed):
    from test_injection import run_js

    _, client = reviewed
    page = signed_in(client).get(f"/detail/{TASK}").text
    refused = {"status": 409, "json": {"detail": "that thread is already resolved"}}
    answer = run_js(page, PRESS % "#thread-t0000002 .cm-resolve", page=True, replies=[refused])
    assert answer["settled"], answer["errors"]
    assert review_calls(answer) == [("POST", f"/api/comments/{TASK}/t0000002/resolve")]
    assert "already resolved" in answer["value"]["said"]
    assert answer["value"]["kept"]


def test_every_action_is_in_the_menu_at_the_comments_corner(as_production):
    _, client = as_production
    # Asked first: `signed_in` leaves the client signed in.
    assert panel_of(page_of(client)).all("details", "cm-menu") == []
    writer = page_of(signed_in(client))
    menus = card(writer, "t0000003").all("details", "cm-menu")
    assert [one.words() for one in menus[0].all("button")] == [
        "Reply", "Accept suggestion", "Resolve", "Edit", "Delete thread",
    ]
    assert card(writer, "t0000003").all("p", "cm-actions") == []
    resolved = card(writer, "t0000005").first("details", "cm-menu")
    assert [one.words() for one in resolved.all("button")] == ["Edit", "Delete thread"]


def test_the_byline_and_its_menu_come_after_the_words(reviewed):
    _, client = reviewed
    page = page_of(signed_in(client))
    for comment_id in ("c0000002", "c0000003"):
        comment = panel_of(page).first(cls="cm-comment", data_comment=comment_id)
        order = [one.attrs.get("class", "").split()[0] for one in comment.children
                 if not isinstance(one, str)]
        assert order == ["cm-body", "cm-head"], (comment_id, order)


SHOWN_IN_EACH_VIEW = """
(async () => {
  const tick = async () => { for (let i = 0; i < 50; i++) await Promise.resolve(); };
  const panel = document.getElementById('comments');
  const article = panel.closest('article.record');
  const toggle = document.getElementById('comments-toggle');
  const press = new Event('click');
  press.target = toggle;
  toggle.onclick(press);
  await tick();
  const opened = !panel.hidden;
  article.classList.add('view-edit');
  dispatchEvent(new Event('openproj:editing'));
  await tick();
  const writing = !panel.hidden;
  article.classList.remove('view-edit');
  article.classList.add('view-both');
  dispatchEvent(new Event('openproj:editing'));
  await tick();
  return {opened, writing, both: !panel.hidden};
})()
"""


def test_the_panel_is_not_drawn_in_write_alone_and_comes_back_after(reviewed):
    from test_injection import run_js

    _, client = reviewed
    page = signed_in(client).get(f"/detail/{TASK}").text
    answer = run_js(page, SHOWN_IN_EACH_VIEW, page=True)
    assert answer["settled"], answer["errors"]
    assert answer["value"] == {"opened": True, "writing": False, "both": True}, answer["value"]


def test_edit_opens_a_suggestion_as_its_block_and_the_words_under_it(reviewed):
    _, client = reviewed
    page = page_of(signed_in(client))
    opening = card(page, "t0000003").first(cls="cm-comment", data_comment="c0000003")
    assert opening.attrs["data-raw"] == "```suggestion\ntwo or more ranks\n```\n\nAlso three."
    plain = card(page, "t0000002").first(cls="cm-comment", data_comment="c0000002")
    assert plain.attrs["data-raw"] == "Looks good."


def test_a_suggestion_is_a_block_in_the_comment_both_ways():
    for suggestion, body in (("two or more ranks", "Also three."), ("", ""),
                             ("a ```fence``` inside", "Why."), ("one\ntwo\n", "")):
        written = with_suggestion(suggestion, body)
        assert split_suggestion(written) == (suggestion, body), written
    assert split_suggestion("Just words.") == (None, "Just words.")
    with pytest.raises(ValueError, match="not closed"):
        split_suggestion("```suggestion\nhalf")
    with pytest.raises(ValueError, match="one suggestion"):
        split_suggestion(with_suggestion("a", "") + with_suggestion("b", ""))


def test_editing_the_block_edits_the_suggestion_and_taking_it_out_removes_it(reviewed):
    path, client = reviewed
    signed_in(client)
    url = f"/api/comments/{TASK}/c0000003/edit"
    changed = post(client, url, body="```suggestion\ntwo or three ranks\n```\n\nOr three.")
    assert changed.status_code == 200, changed.text
    thread = stored_review(path).threads[2]
    assert (thread.suggestion, thread.comments[0].body) == ("two or three ranks", "Or three.")
    gone = post(client, url, body="Never mind the wording.")
    assert gone.status_code == 200, gone.text
    assert stored_review(path).threads[2].suggestion is None
    added = post(client, f"/api/comments/{TASK}/c0000002/edit",
                 body="```suggestion\nthe drum seam\n```")
    assert added.status_code == 200, added.text
    assert stored_review(path).threads[1].suggestion == "the drum seam"


def test_a_block_starts_a_suggestion_and_is_refused_where_there_are_no_words(reviewed):
    path, client = reviewed
    signed_in(client)
    anchor = post(client, f"/api/comments/{TASK}/anchor", selected="two ranks",
                  before="and only with ", startline=1, endline=2).json()
    made = post(client, f"/api/comments/{TASK}", anchor=anchor,
                body="```suggestion\ntwo or more ranks\n```\n\nThree too.")
    assert made.status_code == 200, made.text
    newest = newest_thread(path)
    assert (newest.suggestion, newest.comments[0].body) == ("two or more ranks", "Three too.")
    whole = post(client, f"/api/comments/{TASK}", body="```suggestion\nx\n```")
    assert whole.status_code == 422, whole.text
    reply = post(client, f"/api/comments/{TASK}/t0000002/reply", body="```suggestion\nx\n```")
    assert reply.status_code == 422, reply.text
    half = post(client, f"/api/comments/{TASK}/c0000002/edit", body="```suggestion\nx")
    assert half.status_code == 422, half.text


def test_delete_asks_on_the_button_before_it_writes(reviewed):
    from test_injection import run_js

    _, client = reviewed
    page = signed_in(client).get(f"/detail/{TASK}").text
    answer = run_js(page, PRESS % "#comment-c0000002 .cm-delete", page=True)
    assert answer["settled"], answer["errors"]
    assert review_calls(answer) == []


# A record's comments follow it: deleted with it, moved when its kind changes
# (which mints a new id), and left on the source when it is promoted.


def test_deleting_a_record_deletes_its_comments_in_the_same_commit(reviewed):
    path, client = reviewed
    signed_in(client)
    also = client.get(f"/api/cascade/{TASK}").json()["also"]
    gone = client.request(
        "DELETE", f"/api/record/{TASK}", json={"base_commit": base_of(client), "also": also}
    )
    assert gone.status_code == 200, gone.text
    commit = str(last_commit(path).id)
    assert git_file(path, commit, f"tasks/{TASK}.md") is None
    assert git_file(path, commit, COMMENTS_OF_TASK) is None


def test_changing_kind_moves_the_comments_in_the_same_commit(door):
    # A note, because it has no parent and nothing an issue cannot read, so the
    # change is one the route allows and the move is what is being watched.
    path, _ = door
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        signed_in(client)
        made = client.post(
            "/api/record",
            json={"fields": {"kind": "note", "title": "An idea"}, "base_commit": base_of(client)},
        )
        assert made.status_code == 201, made.text
        note = made.json()["id"]
        assert post(client, f"/api/comments/{note}", body="Worth an issue.").status_code == 200
        held = git_file(path, str(last_commit(path).id), f"comments/{note}.yaml")
        asked = {"id": note, "kind": "issue", "base_commit": base_of(client)}
        answer = client.post("/api/rekind", json=asked)
        if answer.status_code == 409 and "drops" in answer.json():
            answer = client.post("/api/rekind", json={**asked, "drops": answer.json()["drops"]})
        assert answer.status_code == 200, answer.text
        new_id = answer.json()["id"]
    commit = str(last_commit(path).id)
    assert git_file(path, commit, f"comments/{note}.yaml") is None
    assert git_file(path, commit, f"comments/{new_id}.yaml") == held


def test_the_cli_rekind_moves_the_comments(plan):  # noqa: F811 — the imported fixture
    (plan / "comments").mkdir()
    (plan / "comments" / "pitch-ccc001.yaml").write_text(HAND_WRITTEN, encoding="utf-8")
    assert main(["rekind", "pitch-ccc001", "project", str(plan)]) == 0
    moved = sorted((plan / "comments").glob("*.yaml"))
    assert [one.name for one in moved] != ["pitch-ccc001.yaml"]
    assert len(moved) == 1 and moved[0].read_text(encoding="utf-8") == HAND_WRITTEN


def test_promotion_leaves_the_comments_on_the_source(door):
    path, push = door
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        signed_in(client)
        made = client.post(
            "/api/record",
            json={"fields": {"kind": "note", "title": "An idea"}, "base_commit": base_of(client)},
        )
        assert made.status_code == 201, made.text
        note = made.json()["id"]
        post(client, f"/api/comments/{note}", body="Worth a pitch.")
        promoted = client.post(
            "/api/promote", json={"source": note, "kind": "pitch", "base_commit": base_of(client)}
        )
        assert promoted.status_code == 201, promoted.text
        commit = str(last_commit(path).id)
    assert git_file(path, commit, f"comments/{note}.yaml") is not None
    assert git_file(path, commit, f"comments/{promoted.json()['id']}.yaml") is None


# Counts and `has:comments`: an open thread is visible from the lists, and the
# query language can ask for it, in the browser and on the server alike.


def test_has_comments_finds_records_with_open_threads(tmp_path):
    from datetime import date

    from openproj.comments import load_comments
    from openproj.index import apply_filters, build_index
    from openproj.model import load_repo

    write_plan(tmp_path, SEED | {COMMENTS_OF_TASK: review_of_task()})
    records, config, unreadable = load_repo(tmp_path)
    comments, _ = load_comments(tmp_path)
    index = build_index(records, config, date(2026, 8, 1), unreadable, comments=comments)
    assert apply_filters(index, {}, "has:comments", over=index.records) == [TASK]
    assert TASK not in apply_filters(index, {}, "-has:comments", over=index.records)


def test_a_record_whose_threads_are_all_resolved_has_none(tmp_path):
    from datetime import date

    from openproj.comments import load_comments
    from openproj.index import apply_filters, build_index
    from openproj.model import load_repo

    done = Resolution(by="ann", at=WHEN, how="resolved")
    text = add_thread(None, Thread(id="t0000001", resolved=done, comments=[comment()]))
    write_plan(tmp_path, SEED | {COMMENTS_OF_TASK: text})
    records, config, unreadable = load_repo(tmp_path)
    comments, _ = load_comments(tmp_path)
    index = build_index(records, config, date(2026, 8, 1), unreadable, comments=comments)
    assert apply_filters(index, {}, "has:comments", over=index.records) == []


def test_the_table_row_carries_the_open_count(reviewed):
    _, client = reviewed
    rows = client.get("/api/table.json").json()["rows"]
    assert rows[TASK]["comments"] == 4
    assert rows[TASK]["has"] == ["comments"]
    assert all(row["comments"] == 0 for key, row in rows.items() if key != TASK)


def test_the_betting_table_shows_the_count_outside_the_link(reviewed):
    _, client = reviewed
    page = tree(client.get("/cycle/41").text)
    named = [cell for cell in page.all("td", "betname") if cell.first("a") is not None]
    ours = [cell for cell in named if cell.first("a").attrs["href"].endswith(TASK)]
    # Under its pitch, which is ready and so on the table.
    assert ours, "the betting table drew no row for the record"
    badge = ours[0].first("span", "cm-count")
    assert badge is not None and badge.text() == "4"
    assert badge.attrs["aria-label"] == "4 open comments"
    assert ours[0].first("a").first("span", "cm-count") is None


def test_the_landing_list_shows_the_count_beside_the_title(reviewed):
    _, client = reviewed
    page = tree(client.get("/").text)
    row = page.first("tr", data_id=TASK)
    badge = row.first("span", "cm-count")
    assert badge is not None and badge.text() == "4"



def test_a_code_span_that_wraps_a_line_does_not_end_the_highlights_after_it():
    # markdown-it hands over the span's content with the line break as a space,
    # so it is not in the source as written; before `_found_in` every mark after
    # it in the paragraph was dropped, and every selection there was refused.
    body = "compare against `atol=1e-13,\nrtol=1e-14` derived from nothing.\n"
    start = body.index("derived from nothing")
    html = str(_markdown(body, STATIC, marks=[(start, start + 20, "t1234567")]))
    assert '<mark class="cm" data-thread="t1234567">derived from nothing</mark>' in html
    assert selected(body, "derived from nothing", "rtol=1e-14 ") == "derived from nothing"


# In a real browser: the claims here are about what is painted and where.

_PAINTED = """
const panel = document.getElementById('comments');
const shut = panel.hidden;
const doc = () => document.querySelector('.doc.read').getBoundingClientRect();
const closedWidth = doc().width;
if (shut) document.getElementById('comments-toggle').click();
// A timeout and not a frame: a headless run dumping the DOM paints no frames.
await new Promise(done => setTimeout(done, 50));
const mark = document.querySelector('mark.cm');
const box = mark.getBoundingClientRect();
const open = panel.getBoundingClientRect();
const body = doc();
const facts = document.querySelector('.panes > .facts').getBoundingClientRect();
const main = document.querySelector('.panes > .main').getBoundingClientRect();
const panesBox = document.querySelector('.panes').getBoundingClientRect();
// How many pairs the facts are drawn across: one caption column per pair.
const captions = new Set([...document.querySelectorAll('.panes > .facts dt')]
  .filter(dt => dt.offsetWidth > 0).map(dt => Math.round(dt.getBoundingClientRect().left)));
const factsRule = getComputedStyle(document.querySelector('.panes > .facts')).borderBottomWidth;
const docRule = getComputedStyle(document.querySelector('.doc.read')).borderTopWidth;
const docFirst = !document.querySelector('.doc.read').previousElementSibling;
const grip = document.getElementById('grip');
const panes = () => document.querySelector('.panes').getBoundingClientRect().right;
const inner = el => {
  const style = getComputedStyle(el);
  return el.offsetWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
    - parseFloat(style.borderLeftWidth) - parseFloat(style.borderRightWidth);
};
const panelInner = inner(panel), factsInner = inner(document.querySelector('.panes > .facts'));
const gripOpen = grip.hidden ? null : parseFloat(grip.style.left), panesOpen = panes();
const right = selector => document.querySelector(selector).getBoundingClientRect().right;
const wholeRight = right('#cm-whole'), goRight = right('.cm-whole-go');
const cardRight = right('.cm-thread');
// Every menu, opened in turn: none may be cut off by a box that scrolls it.
const cut = [];
// The resolved threads' fold opened too, so their menus are asked about: shut,
// Chrome still lays them out and they only measure as somewhere nobody can see.
panel.querySelectorAll('.cm-resolved-fold').forEach(fold => { fold.open = true; });
await new Promise(done => setTimeout(done, 20));
for (const menu of panel.querySelectorAll('.cm-menu')) {
  // Into sight first, as a reader's pointer would have to be.
  menu.querySelector('summary').scrollIntoView({block: 'nearest'});
  menu.open = true;
  await new Promise(done => setTimeout(done, 20));
  const items = menu.querySelector('.cm-menu-items').getBoundingClientRect();
  let floor = innerHeight, ceiling = 0;
  for (let box = menu.parentElement; box; box = box.parentElement) {
    if (getComputedStyle(box).overflowY === 'visible') continue;
    floor = Math.min(floor, box.getBoundingClientRect().bottom);
    ceiling = Math.max(ceiling, box.getBoundingClientRect().top);
  }
  if (items.bottom > floor + 1 || items.top < ceiling - 1) {
    cut.push(menu.closest('[data-comment]').dataset.comment);
  }
  menu.open = false;
}
document.getElementById('comments-toggle').click();
await new Promise(done => setTimeout(done, 50));
const gripShut = grip.hidden ? null : parseFloat(grip.style.left), panesShut = panes();
return {
  gripOpen, panesOpen, gripShut, panesShut, panelInner, factsInner,
  wholeRight, goRight, cardRight, cut,
  shut,
  background: getComputedStyle(mark).backgroundColor,
  panelGround: getComputedStyle(panel).backgroundColor,
  pageGround: getComputedStyle(document.body).backgroundColor,
  width: box.width, height: box.height,
  panelLeft: open.left, panelRight: open.right, panelTop: open.top,
  panelWidth: open.width, panelHeight: open.height,
  bodyLeft: body.left, bodyRight: body.right, bodyTop: body.top, bodyBottom: body.bottom,
  bodyWidth: body.width, closedWidth,
  factsLeft: facts.left, factsRight: facts.right, factsBottom: facts.bottom,
  factsTop: facts.top, factsWidth: facts.width, mainBottom: main.bottom,
  panelBottom: open.bottom, mainTop: main.top, panesLeft: panesBox.left,
  panesRight: panesBox.right, pairs: captions.size, factsRule, docRule, docFirst,
};
"""


def demo_page(client: TestClient) -> str:
    return signed_in(client).get(f"/detail/{TASK}").text


def test_a_highlight_is_painted(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    got = measured_in(chrome(), demo_page(client), tmp_path / "mark.html", 1280, _PAINTED)
    assert got["background"] not in ("rgba(0, 0, 0, 0)", "transparent"), got
    assert got["width"] > 0 and got["height"] > 0, got


def test_the_panel_is_shut_until_somebody_opens_it(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    got = measured_in(chrome(), demo_page(client), tmp_path / "shut.html", 1440, _PAINTED)
    assert got["shut"], "four open threads, and the panel opened by itself"
    assert got["panelGround"] != got["pageGround"], got


def test_the_panel_is_a_column_between_the_document_and_the_facts(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    got = measured_in(chrome(), demo_page(client), tmp_path / "wide.html", 1600, _PAINTED)
    assert got["bodyRight"] <= got["panelLeft"] < got["panelRight"] <= got["factsLeft"], got
    # As wide as the facts, and the document keeps its width: the page grows by
    # the column instead of jumping to the window's width.
    assert abs(got["panelInner"] - got["factsInner"]) <= 2, got
    assert abs(got["bodyWidth"] - got["closedWidth"]) <= 2, got
    # The whole-record box is as wide as its button and the cards under it.
    assert abs(got["wholeRight"] - got["cardRight"]) <= 1, got
    assert abs(got["goRight"] - got["cardRight"]) <= 1, got


def test_no_comment_menu_is_cut_off_by_the_panel(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    for width, height in ((1600, 700), (1100, 700)):
        got = measured_in(chrome(), demo_page(client), tmp_path / f"menus-{width}.html",
                          width, _PAINTED, height=height)
        assert got["cut"] == [], (width, got["cut"])


def test_the_width_handle_follows_the_panel_open_and_shut(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    got = measured_in(chrome(), demo_page(client), tmp_path / "grip.html", 1600, _PAINTED)
    assert got["panesShut"] < got["panesOpen"] - 100, got
    assert abs(got["gripOpen"] - got["panesOpen"]) <= 1, got
    assert abs(got["gripShut"] - got["panesShut"]) <= 1, got


def test_narrower_the_facts_are_a_band_and_the_panel_sits_beside_the_document(
    reviewed, tmp_path
):
    """jcanton, 2026-12-11, with a screenshot: the panel ran up beside the fields,
    "but the comments refer to the body, not the fields"; the fields were one pair
    a line, scrolled inside their share of the height with half the width empty;
    and the only line between them and the text was the document's own top rule,
    which scrolled away with the first line of the document.

    So: the facts span the panel's column too and the panel starts under them;
    they are drawn more than one pair across; and the line is the facts' own
    bottom border, outside every scrollport, with the document's rule taken off
    where it would sit just under it."""
    from browser import chrome, measured_in

    _, client = reviewed
    got = measured_in(chrome(), demo_page(client), tmp_path / "mid.html", 1100, _PAINTED)
    assert got["factsBottom"] <= got["bodyTop"], got
    assert got["bodyRight"] <= got["panelLeft"], got
    assert abs(got["factsLeft"] - got["panesLeft"]) <= 2, got
    assert abs(got["factsRight"] - got["panesRight"]) <= 2, got
    assert got["panelTop"] >= got["factsBottom"] - 1, got
    assert abs(got["panelTop"] - got["mainTop"]) <= 2, got
    assert got["panelBottom"] >= got["mainBottom"] - 2, got
    assert got["pairs"] >= 2, got
    assert got["factsRule"] == "1px", got
    if got["docFirst"]:
        assert got["docRule"] == "0px", got


def test_on_a_phone_the_panel_is_under_the_document(reviewed, tmp_path):
    from browser import chrome, measured_on_a_phone

    _, client = reviewed
    phone = measured_on_a_phone(chrome(), {"record": demo_page(client)}, tmp_path / "phone",
                                _PAINTED)
    narrow = phone["record"]
    assert narrow["panelTop"] >= narrow["bodyBottom"], narrow
    assert narrow["panelWidth"] <= 390, narrow


_CHOOSER = """
const words = [...document.querySelectorAll('.doc.read p')]
  .find(p => p.textContent.includes('tapdeck reference'));
const node = [...words.childNodes].find(n => n.nodeType === 3 && n.data.includes('tapdeck'));
const range = document.createRange();
const at = node.data.indexOf('tapdeck');
range.setStart(node, at);
range.setEnd(node, at + 'tapdeck reference'.length);
getSelection().removeAllRanges();
getSelection().addRange(range);
document.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
await new Promise(done => setTimeout(done, 50));
const chooser = document.querySelector('.cm-chooser');
if (!chooser) return {chooser: false};
const buttons = [...chooser.querySelectorAll('button')];
buttons[0].focus();
const box = chooser.getBoundingClientRect();
return {
  chooser: true,
  words: buttons.map(b => b.textContent),
  focused: document.activeElement === buttons[0],
  visible: box.width > 0 && box.height > 0,
};
"""


def test_selecting_text_offers_comment_and_suggest(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    got = measured_in(chrome(), demo_page(client), tmp_path / "pick.html", 1280, _CHOOSER)
    assert got["chooser"], "selecting words drew no chooser"
    assert got["words"] == ["Comment", "Suggest a change"]
    assert got["visible"] and got["focused"], got


# Write and preview: the words are in the live preview, drawn by `/api/preview`
# from the box, and `.doc.read` is not on the screen. `PREVIEW` is what that
# route answered, put where the page would put it, since a file has no server.
# The page's fetch is caught so the anchor it asks for can be read back.
_IN_THE_PREVIEW = """
const asked = [];
window.fetch = (url, options) => {
  asked.push({url: String(url), body: JSON.parse(options.body || 'null')});
  return new Promise(() => {});
};
// Into Write and preview the way a reader goes, since the pane is inside the
// editing column and a selection in a box that is not drawn is empty.
document.getElementById('view-both').click();
await new Promise(done => setTimeout(done, 300));
const pane = document.getElementById('body-preview');
pane.innerHTML = PREVIEW;
const words = [...pane.querySelectorAll('p')]
  .find(p => p.textContent.includes('tapdeck reference'));
const node = [...words.childNodes].find(n => n.nodeType === 3 && n.data.includes('tapdeck'));
const range = document.createRange();
const at = node.data.indexOf('tapdeck');
range.setStart(node, at);
range.setEnd(node, at + 'tapdeck reference'.length);
getSelection().removeAllRanges();
getSelection().addRange(range);
document.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
await new Promise(done => setTimeout(done, 50));
const chooser = document.querySelector('.cm-chooser');
if (!chooser) return {chooser: false};
chooser.querySelector('button').click();
await new Promise(done => setTimeout(done, 50));
return {
  chooser: true,
  asked: asked.filter(one => one.url.endsWith('/anchor')).map(one => one.body),
  // Where `announce` speaks: the record page's own status line before the
  // shell's region.
  said: (document.getElementById('state') || document.getElementById('announce')).textContent,
};
"""


def in_the_preview(client: TestClient, body: str) -> str:
    html = client.post("/api/preview", json={"body": body}).json()["html"]
    return f"const PREVIEW = {json.dumps(html)};\n{_IN_THE_PREVIEW}"


def test_words_selected_in_the_preview_are_offered_and_anchored(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    script = in_the_preview(client, TASK_BODY)
    got = measured_in(chrome(), demo_page(client), tmp_path / "both.html", 1600, script)
    assert got["chooser"], "selecting words in the preview drew no chooser"
    [anchor] = got["asked"]
    assert anchor["selected"] == "tapdeck reference", got
    # One paragraph over both lines of the body.
    assert (anchor["startline"], anchor["endline"]) == (1, 2), got


# The box for a new thread opens where the thread will be once it is saved, so
# nothing jumps and the threads around it stay in sight. `ANCHORS` is what the
# server's `/anchor` answers for each selection, caught at the page's fetch.
_OPENED_AT = """
window.fetch = async (url, options) => {
  const asked = JSON.parse(options.body);
  return new Response(JSON.stringify(ANCHORS[asked.selected]), {status: 200});
};
const panel = document.getElementById('comments');
const found = {};
for (const words of Object.keys(ANCHORS)) {
  const block = [...document.querySelectorAll('.doc.read p')]
    .find(p => p.textContent.includes(words));
  const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode()) && !node.data.includes(words)) {}
  const range = document.createRange();
  const at = node.data.indexOf(words);
  range.setStart(node, at);
  range.setEnd(node, at + words.length);
  getSelection().removeAllRanges();
  getSelection().addRange(range);
  document.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
  await new Promise(done => setTimeout(done, 50));
  document.querySelector('.cm-chooser button').click();
  await new Promise(done => setTimeout(done, 100));
  const form = panel.querySelector('.cm-draft.cm-opening');
  const name = element => element ? (element.id || element.className) : null;
  found[words] = [name(form.previousElementSibling), name(form.nextElementSibling)];
}
return found;
"""


def test_a_new_thread_is_written_where_it_will_be(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed

    def anchor(words: str) -> dict:
        start = TASK_BODY.index(words)
        return anchor_for(TASK_BODY, start, start + len(words), base_of(client)).model_dump()

    # The open threads are on "drum seam" and then "two ranks", both on line 1.
    words = ["artefact", "only, and only", "tapdeck reference"]
    script = f"const ANCHORS = {json.dumps({one: anchor(one) for one in words})};\n{_OPENED_AT}"
    got = measured_in(chrome(), demo_page(client), tmp_path / "at.html", 1600, script)
    assert got["artefact"] == ["thread-t0000001", "thread-t0000002"], got
    assert got["only, and only"] == ["thread-t0000002", "thread-t0000003"], got
    # After the last open thread, before the outdated one.
    assert got["tapdeck reference"] == ["thread-t0000003", "thread-t0000004"], got


def test_words_not_saved_yet_are_refused_with_save_first(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    # A paragraph typed above moves every line under it, and the anchor is asked
    # for by line in the SAVED text, which would find nothing there.
    script = in_the_preview(client, "A paragraph not saved yet.\n\n" + TASK_BODY)
    got = measured_in(chrome(), demo_page(client), tmp_path / "unsaved.html", 1600, script)
    assert got["chooser"], "selecting words in the preview drew no chooser"
    assert got["asked"] == [], got
    assert "save" in got["said"].lower(), got


# A save that lands in place, as the page lands one: `settle` with the commit
# the server answered. The review the page then asks for is the server's real
# answer at that commit, caught at the page's fetch.
_SAVED_IN_PLACE = """
const asked = [];
window.fetch = (url, options) => {
  url = String(url);
  if (url.endsWith('/anchor')) {
    asked.push(JSON.parse(options.body));
    return new Promise(() => {});
  }
  if (url.endsWith('/api/comments/' + RECORD_ID)) {
    return Promise.resolve(new Response(JSON.stringify(REVIEW_NOW), {status: 200}));
  }
  return new Promise(() => {});
};
const settle_ = ms => new Promise(done => setTimeout(done, ms));
document.getElementById('view-both').click();
await settle_(300);
settle({commit: REVIEW_NOW.head, outcome: 'saved'}, {}, SAVED_BODY);
await settle_(200);
const pane = document.getElementById('body-preview');
pane.innerHTML = PREVIEW;
const words = [...pane.querySelectorAll('p')].find(p => p.textContent.includes('saved in place'));
const node = [...words.childNodes].find(n => n.nodeType === 3 && n.data.includes('saved in place'));
const range = document.createRange();
const at = node.data.indexOf('saved in place');
range.setStart(node, at);
range.setEnd(node, at + 'saved in place'.length);
getSelection().removeAllRanges();
getSelection().addRange(range);
document.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
await settle_(50);
const chooser = document.querySelector('.cm-chooser');
if (!chooser) return {chooser: false};
chooser.querySelector('button').click();
await settle_(50);
return {
  chooser: true,
  asked,
  said: (document.getElementById('state') || document.getElementById('announce')).textContent,
};
"""


# Typed the way a browser types into a textarea, `insertText`, which fires the
# `input` the completion listens for. Keys are pressed on the box itself, where
# the comment form's own Escape would hear them if the list did not claim them.
_COMPLETES = """
const sleep = ms => new Promise(done => setTimeout(done, ms));
document.getElementById('comments-toggle').click();
await sleep(200);
const box = document.getElementById('cm-whole');
box.focus();
const type = words => document.execCommand('insertText', false, words);
const press = key => box.dispatchEvent(
  new KeyboardEvent('keydown', {key, bubbles: true, cancelable: true}));
const shown = () => [...document.querySelectorAll('ul.suggest')].find(list => !list.hidden);
const login = SUGGEST.people[0].value;
type('Asking @' + login.slice(0, 2));
await sleep(50);
const people = shown();
const offered = people ? [...people.children].map(item => item.textContent) : [];
// Under the caret and not somewhere else on the page: the box's own left edge
// is where a list measured off nothing would hang.
const hung = people ? parseFloat(people.style.left) - box.getBoundingClientRect().left : null;
press('ArrowDown');
press('Enter');
await sleep(50);
const mentioned = box.value;
type(' and [');
await sleep(50);
const records = shown();
const linkable = records ? records.children.length : 0;
press('Escape');
await sleep(50);
return {login, offered, hung, mentioned, linkable, closed: !shown(), kept: box.isConnected};
"""


def test_a_comment_box_completes_logins_and_records_as_the_editor_does(reviewed, tmp_path):
    """jcanton, 2026-12-10: "tagging users in comments `@us` doesn't autocomplete
    ... and linking records or similar too, can we have autocomplete in comments
    same as in the editor?" The editor's completion asks its surface where the
    caret is drawn and for first refusal on a key, and only Ace answered."""
    from browser import chrome, measured_in

    _, client = reviewed
    got = measured_in(chrome(), demo_page(client), tmp_path / "complete.html", 1600, _COMPLETES)
    assert got["login"] in " ".join(got["offered"]), f"`@` offered {got['offered']}"
    assert got["hung"] > 20, f"the list hangs {got['hung']}px in from the box, not at the caret"
    assert got["mentioned"] == f"Asking @{got['login']}", got["mentioned"]
    assert got["linkable"] > 0, "`[` offered no records"
    assert got["closed"], "Escape left the list open"
    assert got["kept"], "Escape closed the list and threw away the comment being written"


def test_words_saved_in_place_are_anchored_against_the_save(reviewed, tmp_path):
    """jcanton, 2026-12-10: "Those words are not saved yet" for words that were.
    A Save stays in place, and the read view the preview is compared with kept
    the text the page loaded with until leaving the editor reloaded it. The
    review's head stayed on the loaded commit as well, so the anchor would have
    been asked for against a body without the words in it."""
    from browser import chrome, measured_in

    _, client = reviewed
    page = demo_page(client)
    saved = "A paragraph saved in place.\n\n" + TASK_BODY
    answer = signed_in(client).patch(
        f"/api/record/{TASK}",
        json={"base_commit": base_of(client), "fields": {}, "body": saved},
    )
    assert answer.status_code == 200, answer.text
    review_now = client.get(f"/api/comments/{TASK}").json()
    preview = client.post("/api/preview", json={"body": saved}).json()["html"]
    script = (
        f"const RECORD_ID = {json.dumps(TASK)};\n"
        f"const REVIEW_NOW = {json.dumps(review_now)};\n"
        f"const SAVED_BODY = {json.dumps(saved)};\n"
        f"const PREVIEW = {json.dumps(preview)};\n{_SAVED_IN_PLACE}"
    )
    got = measured_in(chrome(), page, tmp_path / "saved.html", 1600, script)

    assert got["chooser"], "selecting words in the preview drew no chooser"
    assert "not saved" not in got["said"], f"saved words were refused: {got['said']!r}"
    [anchor] = got["asked"]
    assert anchor["selected"] == "saved in place", got
    assert anchor["base_commit"] == review_now["head"], (
        "the anchor was asked for against the commit the page loaded at, not the save"
    )


def test_the_preview_highlights_the_threads_where_the_draft_has_them(reviewed):
    _, client = reviewed
    # Moved down a paragraph, so a mark placed by the saved text's offsets
    # would land on the wrong words.
    draft = "A paragraph not saved yet.\n\n" + TASK_BODY
    html = client.post("/api/preview", json={"body": draft, "record": TASK}).json()["html"]
    marks = {mark.attrs["data-thread"]: mark.text() for mark in tree(html).all("mark", "cm")}
    assert marks == {"t0000002": "drum seam", "t0000003": "two ranks"}
    # The create form names no record and has nothing to highlight.
    bare = client.post("/api/preview", json={"body": draft}).json()["html"]
    assert tree(bare).all("mark", "cm") == []


# A card's quote pressed in Write and preview, with the words far enough down
# that both panes have to move to show them. `PREVIEW` is what the server's
# `/api/preview` answers for the draft, caught at the page's fetch.
_TO_THE_WORDS = """
window.fetch = async () => new Response(JSON.stringify({html: PREVIEW}), {status: 200});
const panel = document.getElementById('comments');
if (panel.hidden) document.getElementById('comments-toggle').click();
document.getElementById('view-both').click();
await new Promise(done => setTimeout(done, 300));
SURFACE.splice(0, 0, FILLER);
await new Promise(done => setTimeout(done, 600));
const pane = document.getElementById('body-preview');
const mark = pane.querySelector('mark.cm[data-thread="t0000003"]');
if (!mark) return {mark: false};
const before = {editor: SURFACE.scrolled(), pane: pane.scrollTop};
document.querySelector('#thread-t0000003 .cm-goto').click();
await new Promise(done => setTimeout(done, 100));
const caret = SURFACE.caret().from;
const line = SURFACE.text().slice(0, caret).split('\\n').length - 1;
const caretTop = SURFACE.lineCoords()[line] - SURFACE.scrolled();
const inPane = mark.getBoundingClientRect(), box = pane.getBoundingClientRect();
return {
  mark: true, before, caret, caretTop, editorHeight: SURFACE.el.clientHeight,
  markSeen: inPane.top >= box.top && inPane.bottom <= box.bottom,
  lit: mark.classList.contains('cm-lit'),
  markTop: inPane.top,
  cardTop: document.getElementById('thread-t0000003').getBoundingClientRect().top,
};
"""


def test_a_quote_pressed_in_write_and_preview_shows_the_words_on_both_sides(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    filler = "".join(f"Line {n} of words typed above the comments.\n\n" for n in range(80))
    draft = filler + TASK_BODY
    preview = client.post("/api/preview", json={"body": draft, "record": TASK}).json()["html"]
    script = (
        f"const PREVIEW = {json.dumps(preview)};\nconst FILLER = {json.dumps(filler)};\n"
        + _TO_THE_WORDS
    )
    got = measured_in(chrome(), demo_page(client), tmp_path / "goto.html", 1600, script)
    assert got["mark"], "the preview drew no highlight for the thread"
    assert got["caret"] == draft.index("two ranks"), got
    assert 0 <= got["caretTop"] < got["editorHeight"], got
    assert got["markSeen"] and got["lit"], got
    # Beside the card that was pressed, not centred in the pane: within a line,
    # since the panes are levelled by the caret's line and the mark sits inside it.
    assert abs(got["markTop"] - got["cardTop"]) < 30, got



# Searching the panel. The fixture's five threads: t0000001 by bo on the whole
# record ("Scope?"), t0000002 by ann on "drum seam", t0000003 by cy suggesting
# "two or more ranks" ("Also three."), t0000004 by ann and outdated, and
# t0000005 by bo and resolved ("Ok").


def test_the_search_box_is_drawn_over_threads(reviewed):
    _, client = reviewed
    panel = panel_of(page_of(signed_in(client)))
    box = panel.first("input", id="cm-find")
    assert box.attrs["type"] == "search"
    assert panel.first("label", cls="sr-only").attrs["for"] == "cm-find"
    # A broken query is said in a live region of its own; the page's `#state`
    # is where Save speaks.
    assert panel.first(cls="cm-why").attrs["role"] == "status"
    # `c` stays in the shortcut sheet with the line of instructions gone.
    assert panel.first(cls="cm-new-whole").attrs["data-keys"] == "comment"


def test_a_record_with_no_threads_has_no_search_box(door):
    path, _ = door
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        page = page_of(signed_in(client))
    assert not panel_of(page).all("input", id="cm-find")


# Each query typed into the box in turn, and what is left in sight after it.
_SEARCHED = """
const panel = document.getElementById('comments');
if (panel.hidden) document.getElementById('comments-toggle').click();
const box = document.getElementById('cm-find');
const fold = panel.querySelector('.cm-resolved-fold');
const clear = panel.querySelector('.cm-unfind');
// `checkVisibility` and not `offsetParent`: Chrome lays out a shut `<details>`
// under `content-visibility: hidden`, so a card in the shut fold still has one.
const seen = () => [...panel.querySelectorAll('.cm-thread')]
  .filter(card => card.checkVisibility())
  .map(card => card.dataset.thread);
const asked = {};
for (const query of QUERIES) {
  box.value = query;
  box.dispatchEvent(new Event('input', {bubbles: true}));
  await new Promise(done => setTimeout(done, 20));
  const why = panel.querySelector('.cm-why');
  asked[query] = {
    seen: seen(),
    why: why.checkVisibility() ? why.textContent : '',
    clear: clear.checkVisibility(),
    boxWidth: box.getBoundingClientRect().width,
    fold: fold.hidden ? null : [fold.open, fold.querySelector('summary').textContent],
  };
}
// The `x` empties the box.
box.value = 'author:cy';
box.dispatchEvent(new Event('input', {bubbles: true}));
clear.click();
await new Promise(done => setTimeout(done, 20));
const afterClear = [box.value, seen(), clear.checkVisibility()];
// The words of a thread the search hid, pressed in the document.
box.value = 'author:cy';
box.dispatchEvent(new Event('input', {bubbles: true}));
document.querySelector('mark.cm[data-thread="t0000002"]').click();
await new Promise(done => setTimeout(done, 20));
return {asked, afterClear, afterMark: [box.value, seen()]};
"""


def test_the_search_box_narrows_the_threads_by_the_plan_language(reviewed, tmp_path):
    from browser import chrome, measured_in

    _, client = reviewed
    queries = [
        "author:bo", "by:ann", "by:an", "three", "more", "state:outdated", "state:out",
        "has:suggestion", "not author:ann and not author:bo", "author:nobody", "by:",
        'title:"', "",
    ]
    script = f"const QUERIES = {json.dumps(queries)};\n{_SEARCHED}"
    got = measured_in(chrome(), demo_page(client), tmp_path / "find.html", 1600, script)
    asked = got["asked"]
    every = ["t0000001", "t0000002", "t0000003", "t0000004"]
    # The resolved thread is found inside its fold, which opens and counts it.
    assert asked["author:bo"]["seen"] == ["t0000001", "t0000005"], asked
    assert asked["author:bo"]["fold"] == [True, "1 of 1 resolved"], asked
    assert asked["author:bo"]["clear"], asked
    assert asked["by:ann"]["seen"] == ["t0000002", "t0000004"], asked
    assert asked["by:ann"]["fold"] is None, "a fold with nothing found in it is still drawn"
    # The fields match loosely: a prefix of a login, a prefix of a state.
    assert asked["by:an"]["seen"] == ["t0000002", "t0000004"], asked
    assert asked["state:out"]["seen"] == ["t0000004"], asked
    # A bare word reads the comments and the suggested words.
    assert asked["three"]["seen"] == ["t0000003"], asked
    assert asked["more"]["seen"] == ["t0000003"], asked
    assert asked["state:outdated"]["seen"] == ["t0000004"], asked
    assert asked["has:suggestion"]["seen"] == ["t0000003"], asked
    assert asked["not author:ann and not author:bo"]["seen"] == ["t0000003"], asked
    assert asked["author:nobody"]["seen"] == [], asked
    # A query being typed says why it cannot be read, under the box, and the
    # box keeps its width: beside it, the sentence squeezed the box to nothing.
    # Nothing beside it moves its edge either, typed or not.
    for broken in ("by:", 'title:"'):
        assert asked[broken]["why"].startswith("That search cannot be read"), asked
        assert asked[broken]["boxWidth"] > 150, asked
    assert len({round(one["boxWidth"]) for one in asked.values()}) == 1, asked
    # Cleared, everything is back and the fold the search opened is shut again.
    assert asked[""]["seen"] == every, asked
    assert asked[""]["fold"] == [False, "1 resolved"], asked
    assert not asked[""]["clear"], asked
    assert got["afterClear"] == ["", every, False], got
    # Pressing the words of a thread the search hid clears the search.
    assert got["afterMark"] == ["", every], got


# What the final review found, each one through the door it was found at.


def two_sides(*threads: Thread) -> str:
    text = None
    for one in threads:
        text = add_thread(text, one)
    return text


def test_a_merge_takes_the_same_thread_on_both_sides_as_agreement():
    base = two_sides(thread("t0000001"))
    both = two_sides(thread("t0000001"), thread("t0000002"))
    merged, problem = merge_comments(base, both, both)
    assert problem is None
    assert [one.id for one in parse_comments(merged).threads] == ["t0000001", "t0000002"]


def test_a_merge_takes_a_resolve_of_a_thread_new_on_both_sides():
    base = two_sides(thread("t0000001"))
    theirs = two_sides(thread("t0000001"), thread("t0000002"))
    mine = resolve(theirs, "t0000002", Resolution(by="ann", at=WHEN, how="accepted"))
    merged, problem = merge_comments(base, mine, theirs)
    assert problem is None
    assert parse_comments(merged).threads[1].resolved.how == "accepted"


def test_a_merge_takes_a_resolve_on_both_sides_as_agreement():
    base = two_sides(thread("t0000001"))
    mine = resolve(base, "t0000001", Resolution(by="ann", at=WHEN, how="accepted"))
    theirs = resolve(base, "t0000001", Resolution(by="bo", at=WHEN, how="resolved"))
    merged, problem = merge_comments(base, mine, theirs)
    assert problem is None
    assert parse_comments(merged).threads[0].resolved.by == "bo"


def test_a_merge_drops_a_resolve_of_a_thread_deleted_there():
    base = two_sides(
        Thread(id="t0000001", comments=[comment("c0000001")]),
        Thread(id="t0000002", comments=[comment("c0000002")]),
    )
    mine = resolve(base, "t0000001", Resolution(by="ann", at=WHEN, how="accepted"))
    theirs = delete_comment(base, "c0000001")
    merged, problem = merge_comments(base, mine, theirs)
    assert problem is None
    assert [one.id for one in parse_comments(merged).threads] == ["t0000002"]


def test_a_save_carrying_an_accept_lands_when_somebody_resolved_the_thread_first(reviewed):
    path, client = reviewed
    signed_in(client)
    base = base_of(client)
    assert post(client, f"/api/comments/{TASK}/t0000003/resolve").status_code == 200
    answer = client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": base, "fields": {}, "body": ACCEPTED_BODY,
              "accepts": ["t0000003"]},
    )
    assert answer.status_code == 200, answer.text
    commit = last_commit(path)
    assert commit.message.splitlines()[0] == f"{TASK}: body"
    assert "two or more ranks" in git_file(path, str(commit.id), f"tasks/{TASK}.md")
    assert stored_review(path).threads[2].resolved.how == "resolved"


def test_a_room_carrying_an_accept_commits_when_somebody_resolved_the_thread_first(reviewed):
    path, client = reviewed
    with open_room(client, "bo") as socket:
        bo = Session(socket, "bo")
        bo.hello()
        bo.type(TASK_BODY.index("two ranks") + len("two"), " or more")
        socket.send_json({"t": "accept", "thread": "t0000003"})
        assert post(signed_in(client), f"/api/comments/{TASK}/t0000003/resolve").status_code == 200
        bo.save()
        bo.take("saved")
    commit = last_commit(path)
    assert commit.message.splitlines()[0] == f"{TASK}: body"
    assert "two or more ranks" in git_file(path, str(commit.id), f"tasks/{TASK}.md")


def suggest_on_tapdeck(client: TestClient) -> None:
    anchor = post(
        client, f"/api/comments/{TASK}/anchor", selected="tapdeck reference",
        before="It is not visible in the ", startline=1, endline=1,
    ).json()
    made = post(client, f"/api/comments/{TASK}", body="Which?", anchor=anchor,
                suggestion="tapdeck v2 reference")
    assert made.status_code == 200, made.text


def newest_thread(path) -> Thread:
    return stored_review(path).threads[-1]


def test_a_suggestion_made_after_the_editor_opened_is_accepted_with_the_save(reviewed):
    path, client = reviewed
    signed_in(client)
    base = base_of(client)
    suggest_on_tapdeck(client)
    made = newest_thread(path)
    answer = client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": base, "fields": {},
              "body": TASK_BODY.replace("tapdeck reference", "tapdeck v2 reference"),
              "accepts": [made.id]},
    )
    assert answer.status_code == 200, answer.text
    assert last_commit(path).message.splitlines()[0] == f"{TASK}: body, suggestion accepted"
    assert newest_thread(path).resolved.how == "accepted"


def test_a_room_accepts_a_suggestion_made_after_it_opened(reviewed):
    path, client = reviewed
    with open_room(client, "bo") as socket:
        bo = Session(socket, "bo")
        bo.hello()
        suggest_on_tapdeck(signed_in(client))
        made = newest_thread(path)
        at = TASK_BODY.index("tapdeck") + len("tapdeck")
        bo.type(at, " v2")
        socket.send_json({"t": "accept", "thread": made.id})
        bo.save()
        bo.take("saved")
    assert last_commit(path).message.splitlines()[0] == f"{TASK}: body, suggestion accepted"
    assert newest_thread(path).resolved.how == "accepted"


def test_a_shortening_suggestion_accepted_with_a_save_resolves_its_thread(reviewed):
    path, client = reviewed
    signed_in(client)
    edited = post(client, f"/api/comments/{TASK}/t0000003/edit", suggestion="ranks")
    assert edited.status_code == 200, edited.text
    answer = client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": base_of(client), "fields": {},
              "body": TASK_BODY.replace("two ranks", "ranks"), "accepts": ["t0000003"]},
    )
    assert answer.status_code == 200, answer.text
    assert stored_review(path).threads[2].resolved.how == "accepted"


def test_accepting_from_the_read_view_refuses_when_only_another_copy_is_left(reviewed):
    path, client = reviewed
    signed_in(client)
    twice = "Item: TBD here.\nOther: TBD there.\n"
    put = client.patch(f"/api/record/{TASK}",
                       json={"base_commit": base_of(client), "fields": {}, "body": twice})
    assert put.status_code == 200, put.text
    anchor = post(client, f"/api/comments/{TASK}/anchor", selected="TBD",
                  before="Item: ", startline=1, endline=2).json()
    assert anchor["line"] == 1, anchor
    made = post(client, f"/api/comments/{TASK}", body="Say it.", anchor=anchor,
                suggestion="done")
    assert made.status_code == 200, made.text
    filled = client.patch(
        f"/api/record/{TASK}",
        json={"base_commit": base_of(client), "fields": {},
              "body": twice.replace("Item: TBD", "Item: written")},
    )
    assert filled.status_code == 200, filled.text
    answer = post(client, f"/api/comments/{TASK}/{newest_thread(path).id}/accept")
    assert answer.status_code == 409, answer.text
    assert "changed since" in answer.json()["detail"]


def test_accepting_from_the_read_view_is_held_to_the_body_ceiling(reviewed):
    path, client = reviewed
    signed_in(client)
    head = "Item: TBD here.\n"
    full = head + "x" * (MAX_BODY_BYTES - len(head) - 1) + "\n"
    put = client.patch(f"/api/record/{TASK}",
                       json={"base_commit": base_of(client), "fields": {}, "body": full})
    assert put.status_code == 200, put.text
    anchor = post(client, f"/api/comments/{TASK}/anchor", selected="TBD",
                  before="Item: ", startline=1, endline=1).json()
    made = post(client, f"/api/comments/{TASK}", body="Longer.", anchor=anchor,
                suggestion="a great deal more than three letters")
    assert made.status_code == 200, made.text
    answer = post(client, f"/api/comments/{TASK}/{newest_thread(path).id}/accept")
    assert answer.status_code == 413, answer.text


def test_fits_wants_the_words_beside_the_quote():
    body = "Item: TBD here.\nOther: TBD there.\n"
    anchor = anchor_for(body, 6, 9, "a")
    assert fits(anchor, body, (6, 9))
    later = body.replace("Item: TBD", "Item: written")
    at = later.index("TBD")
    assert not fits(anchor, later, (at, at + 3))


def test_a_selection_after_words_the_walk_cannot_place_is_refused_not_moved():
    for body in ("GPU port, then **a &amp; b** and GPU port.\n",
                 "GPU port, then a \\* b and GPU port.\n"):
        for shown in ("a & b", "a * b"):
            assert span_for(body, 1, 1, "GPU port", f"GPU port, then {shown} and ") == UNMATCHED
    plain = "GPU port, then **a b** and GPU port.\n"
    assert span_for(plain, 1, 1, "GPU port", "GPU port, then a b and ") == (27, 35)


def test_half_an_emoji_in_what_a_page_sends_is_a_422(reviewed):
    _, client = reviewed
    # Sent as the page sends it, escaped: a client that encodes it itself
    # refuses the lone half before the server ever sees it.
    payload = {"base_commit": base_of(client), "selected": "tapdeck reference",
               "before": "\udc4d It is not visible in the ", "startline": 1, "endline": 1}
    answer = signed_in(client).post(
        f"/api/comments/{TASK}/anchor", content=json.dumps(payload),
        headers={"content-type": "application/json"},
    )
    assert answer.status_code == 422, answer.text


DRAFTING = """
(async () => {
  const tick = async () => { for (let i = 0; i < 50; i++) await Promise.resolve(); };
  const reply = document.querySelector('#thread-t0000002 .cm-reply');
  const press = new Event('click');
  press.target = reply;
  reply.closest('article.record').dispatchEvent(press);
  await tick();
  document.querySelector('.cm-draft textarea').value = 'Half a reply';
  document.getElementById('cm-whole').value = 'Half a comment';
  dispatchEvent(new CustomEvent('openproj:comments', {detail: {record: '%s'}}));
  await tick();
  const draft = document.querySelector('.cm-draft textarea');
  return {
    draft: draft ? draft.value : null,
    home: !!(draft && draft.closest('#thread-t0000002')),
    whole: document.getElementById('cm-whole').value,
  };
})()
"""


def test_somebody_elses_comment_does_not_take_away_what_is_being_written(reviewed):
    from test_injection import run_js

    _, client = reviewed
    client = signed_in(client)
    page = client.get(f"/detail/{TASK}").text
    fresh = client.get(f"/api/comments/{TASK}").json()
    answer = run_js(page, DRAFTING % TASK, page=True, replies=[{"json": fresh}])
    assert answer["settled"], answer["errors"]
    assert review_calls(answer) == [("GET", f"/api/comments/{TASK}")]
    assert answer["value"] == {"draft": "Half a reply", "home": True, "whole": "Half a comment"}


def test_a_diagram_is_drawn_again_after_the_panel_swaps_the_body():
    from openproj.render import shell

    source = Path(shell.__file__).read_text(encoding="utf-8")
    loader = source[source.index("const BLOCKS = () =>"):]
    loader = loader[: loader.index("})();")]
    assert "addEventListener('openproj:review'" in loader
