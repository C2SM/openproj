"""Plan news in the shell: one decision, per page, between nothing, a quiet
redraw by the page's own `refresh`, and the "The plan changed" banner.

Driven in node on a real page (`/people`, whose own registration `live()` clears), so
every test registers the spec it is about with `live(...)` — the last call wins —
and asserts on what was called. design/plan-news.md, "The browser half".
"""

from __future__ import annotations

import json
import re

import pygit2
import pytest
from fastapi.testclient import TestClient
from test_injection import run_js
from test_store import commit_directly
from test_web import (
    ANN,
    CLIENT_ID,
    CLIENT_SECRET,
    DONE,
    ORG,
    OTHER,
    PITCH,
    SECRET,
    SEED,
    SESSION_COOKIE,
    TASK,
)

from openproj.auth import sign_session
from openproj.web import create_app

A = "a" * 40
B = "b" * 40
C = "c" * 40
D = "d" * 40
Y = "e" * 40
QUIET_DAY = {"ok": True, "unpushed": 0, "oldest_unpushed_age": None, "parked": 0, "detail": None}

# Expression prelude: let the page's promises run, and put a frame on the stream
# the way the server does.
PRELUDE = (
    "const settle = async () => { for (let i = 0; i < 50; i++) await null; };"
    "const frame = news => source.onmessage({data: JSON.stringify(news)});"
    "const spied = [];"
    "const spec = more => ({ids: () => ['task-1'], refresh: async news => {"
    "  spied.push(news); return true; }, ...more});"
)


# The one page the shell tests borrow as a page of no opinion: set by the `page` fixture.
_BARE_PAGE: dict[str, str] = {}


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> str:
    path = tmp_path_factory.mktemp("live") / "plan.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(path, SEED, "seed the corpus")
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        _BARE_PAGE["page"] = text = client.get("/people").text
        return text


@pytest.fixture(scope="module")
def drawn(page: str) -> str:
    """The commit the page says it was drawn from, which is where its news starts."""
    found = re.search(r'id="moved"[^>]*data-drawn="([0-9a-f]{40})"', page)
    assert found, "the page does not say which commit it was drawn from"
    return found.group(1)


def live(
    page: str, body: str, own: bool = False, bare: bool | None = None, **options: object
) -> dict:
    """Run `body` inside an async function after the prelude and hand back its
    value, failing on any error the expression itself raised.

    `/people` registers for icons now, so the shell tests that use it as a page of no
    opinion start by clearing that registration, and say what they want with `live(...)`.
    `own` keeps the page's own, for the tests that are about it. `bare` is the explicit
    form of the same decision: pass `bare=False` on any other page to keep its own, and
    `bare=True` to clear it; left alone it is True only for the `/people` fixture `page`."""
    if bare is None:
        bare = page is _BARE_PAGE.get("page") and not own
    clear = "live(null);" if bare else ""
    answer = run_js(
        page,
        f"(async () => {{ {clear} {PRELUDE} await settle(); {body} }})()",
        page=True,
        **options,
    )
    assert not [e for e in answer["errors"] if e.startswith("expression:")], answer["errors"]
    assert answer["settled"], "the expression never finished"
    answer["news"] = [call for call in answer["calls"] if call["url"].startswith("/api/news")]
    return answer


def change(commit: str = B, **more: object) -> dict:
    return {"commit": commit, "changed": [], "moved": {}, "came": [], "went": [], **more}


def test_a_page_that_registers_nothing_hears_every_change_as_loud(page: str):
    got = live(
        page,
        "const said = planNews({moved: {}, came: [], went: []}, null);"
        f"frame({json.dumps(change())});"
        "await settle();"
        "return {said, banner: !moved.hidden, text: moved.textContent || moved.innerHTML};",
    )["value"]
    assert got["said"] == "loud"
    assert got["banner"], "an unregistered page heard a change and said nothing"


def test_a_key_the_page_draws_quietly_is_a_refresh(page: str):
    news = change(changed=["task-1"], moved={"task-1": ["status"]})
    got = live(
        page,
        "live(spec({quiet: ['status'], loud: ['parent']}));"
        f"const said = planNews({json.dumps(news)}, LIVE);"
        f"frame({json.dumps(news)});"
        "await settle();"
        "return {said, calls: spied.length, moved: spied[0] && spied[0].moved,"
        "        banner: !moved.hidden};",
    )["value"]
    assert got["said"] == "quiet"
    assert got["calls"] == 1, "a quiet key did not call the page's refresh"
    assert got["moved"] == {"task-1": ["status"]}
    assert not got["banner"]


def test_a_key_the_page_draws_loudly_is_a_banner(page: str):
    news = change(changed=["task-1"], moved={"task-1": ["parent", "status"]})
    got = live(
        page,
        "live(spec({quiet: ['status'], loud: ['parent']}));"
        f"frame({json.dumps(news)});"
        "await settle();"
        "return {calls: spied.length, banner: !moved.hidden, html: moved.innerHTML};",
    )["value"]
    assert got["banner"], "a loud key did not put up the banner"
    assert got["calls"] == 0, "a loud key was redrawn as well as announced"
    # The page's own record, so the banner says so, from the ids it registered.
    assert "This was just changed by somebody else." in got["html"]
    assert 'id="movedgo"' in got["html"]


def test_a_key_on_a_record_it_does_not_show_is_nothing(page: str):
    news = change(changed=["task-2"], moved={"task-2": ["parent", "status"]})
    got = live(
        page,
        "live(spec({quiet: ['status'], loud: ['parent']}));"
        f"const said = planNews({json.dumps(news)}, LIVE);"
        f"frame({json.dumps(news)});"
        "await settle();"
        "return {said, calls: spied.length, banner: !moved.hidden};",
    )["value"]
    assert got == {"said": "none", "calls": 0, "banner": False}


def test_came_and_went_are_keys_a_page_can_name(page: str):
    got = live(
        page,
        "const s = spec({loud: ['came'], quiet: ['went']});"
        "return [planNews({moved: {}, came: ['task-9'], went: []}, s),"
        "        planNews({moved: {}, came: [], went: ['task-9']}, s),"
        "        planNews({moved: {}, came: [], went: []}, s)];",
    )["value"]
    assert got == ["loud", "quiet", "none"]


def test_a_frame_without_moved_is_everything(page: str):
    got = live(
        page,
        "const s = spec({quiet: ['status'], loud: ['parent']});"
        "const q = spec({quiet: '*'});"
        "const bare = {commit: 'b', changed: ['task-2']};"
        "return {bare: planNews(bare, s), unknown: planNews({unknown: true}, s),"
        "        quietly: planNews(bare, q), nothingShown: planNews(bare, spec({ids: () => [],"
        "        loud: ['parent']})), cameToo: planNews(bare, spec({ids: () => [],"
        "        loud: ['came']}))};",
    )["value"]
    assert got == {
        "bare": "loud",
        "unknown": "loud",
        "quietly": "quiet",
        "nothingShown": "none",
        "cameToo": "loud",
    }


def test_the_judge_decides_alone(page: str):
    got = live(
        page,
        "const s = spec({loud: '*', judge: news => news.moved['task-1'] ? 'quiet' : 'none'});"
        "return [planNews({moved: {'task-1': ['x']}, came: [], went: []}, s),"
        "        planNews({moved: {}, came: ['task-2'], went: []}, s)];",
    )["value"]
    assert got == ["quiet", "none"]


@pytest.mark.parametrize("answer", ["undefined", "'Quiet'", "'loudly'", "null", "true"])
def test_a_judge_that_says_neither_quiet_nor_none_is_the_banner(page: str, answer: str):
    """A judge that falls off its end, or answers a word the shell does not know, has
    not said the page can take this news: silence there is a page gone stale."""
    got = live(
        page,
        f"live(spec({{judge: () => {answer}}}));"
        f"frame({json.dumps(change(changed=['task-1'], moved={'task-1': ['status']}))});"
        "await settle();"
        "return {banner: !moved.hidden, refreshed: spied.length};",
    )["value"]
    assert got == {"banner": True, "refreshed": 0}


def test_an_upload_is_never_news(page: str):
    news = change(about="asset")
    got = live(
        page,
        f"const bare = planNews({json.dumps(news)}, null);"
        f"const registered = planNews({json.dumps(news)}, spec({{loud: '*'}}));"
        f"frame({json.dumps(news)});"
        "await settle();"
        "return {bare, registered, banner: !moved.hidden, calls: spied.length};",
    )["value"]
    assert got == {"bare": "none", "registered": "none", "banner": False, "calls": 0}


def test_a_drawing_is_nothing_unless_the_page_judges_it(page: str):
    news = change(about="drawing", drawing="drawing-1")
    got = live(
        page,
        f"const bare = planNews({json.dumps(news)}, null);"
        f"const judged = planNews({json.dumps(news)},"
        "  spec({judge: news => news.drawing === 'drawing-1' ? 'quiet' : 'none'}));"
        "return {bare, judged};",
    )["value"]
    assert got == {"bare": "none", "judged": "quiet"}


def test_an_icon_is_nothing_unless_the_page_judges_it(page: str):
    """`about: icon` is a person's avatar, drawn on the People page alone."""
    news = change(about="icon")
    answer = live(
        page,
        f"const bare = planNews({json.dumps(news)}, null);"
        f"const judged = planNews({json.dumps(news)}, spec({{judge: () => 'quiet'}}));"
        f"const unjudged = planNews({json.dumps(news)}, spec({{loud: '*', quiet: '*'}}));"
        f"frame({json.dumps(news)});"
        "await settle();"
        "return {bare, judged, unjudged, banner: !moved.hidden, calls: spied.length};",
    )
    assert answer["value"] == {
        "bare": "none",
        "judged": "quiet",
        "unjudged": "none",
        "banner": False,
        "calls": 0,
    }
    assert answer["calls"] == [], "an icon change fetched something"


def test_a_comment_is_quiet_news_for_the_record_it_is_on(page: str):
    got = live(
        page,
        "let dispatched = null;"
        "addEventListener('openproj:comments', event => { dispatched = event.detail; });"
        "live(spec({quiet: '*'}));"
        f"frame({{t: 'comments', record: 'task-1', commit: {json.dumps(C)}}});"
        "await settle();"
        f"frame({{t: 'comments', record: 'task-2', commit: {json.dumps(D)}}});"
        "await settle();"
        "return {dispatched, heard: spied, banner: !moved.hidden, head: heardHead};",
    )["value"]
    drawn_head = got["head"]
    assert got["dispatched"] == {"t": "comments", "record": "task-2", "commit": D}
    assert got["heard"] == [
        {"commit": C, "changed": [], "moved": {"task-1": ["comments"]}, "came": [], "went": []}
    ], "a comment on the page's record was not a refresh, or one elsewhere was"
    assert not got["banner"]
    assert drawn_head not in (C, D), "a comment's commit became the head heard"


def test_a_change_in_a_commit_with_a_comment_is_still_heard(page: str, drawn: str):
    """An accepted suggestion is one commit that writes a thread and a record.
    The comments frame goes out at once; the untyped frame for the same commit
    comes after the diff, and it must not look already heard."""
    answer = live(
        page,
        "live(spec({quiet: ['comments'], loud: ['body']}));"
        f"frame({{t: 'comments', record: 'task-1', commit: {json.dumps(B)},"
        f"        parent: {json.dumps(drawn)}}});"
        "await settle();"
        f"frame({json.dumps(change(B, parent=drawn, moved={'task-1': ['body']}))});"
        "await settle();"
        "return {banner: !moved.hidden, calls: spied.length};",
    )
    assert answer["value"] == {"banner": True, "calls": 1}, answer["value"]
    assert answer["news"] == []


@pytest.mark.parametrize("parented", [True, False], ids=["with-parent", "without-parent"])
def test_a_save_before_a_comment_is_heard_although_its_frame_comes_second(
    page: str, drawn: str, parented: bool
):
    """Save X, then comment C on top of it within the diff's time: C's frame
    arrives first, then X's. X is on the head heard. The next commit, on top of
    C, is heard as itself when C's frame said what it was made on, and asks what
    it missed since X when it did not."""
    parent = f", parent: {json.dumps(B)}" if parented else ""
    missed = change(D, moved={"task-1": ["title"]})
    answer = live(
        page,
        "live(spec({quiet: ['comments', 'status', 'title']}));"
        f"frame({{t: 'comments', record: 'task-2', commit: {json.dumps(C)}{parent}}});"
        "await settle();"
        f"frame({json.dumps(change(B, parent=drawn, moved={'task-1': ['status']}))});"
        "await settle();"
        f"frame({json.dumps(change(D, parent=C, moved={'task-1': ['title']}))});"
        "await settle();"
        "return {heard: spied.map(news => news.moved), banner: !moved.hidden};",
        replies=[{"json": missed}],
    )
    got = answer["value"]
    assert got["heard"][0] == {"task-1": ["status"]}, "the save before the comment was lost"
    asked = [] if parented else [f"/api/news?since={B}"]
    assert [call["url"] for call in answer["news"]] == asked, answer["news"]
    assert got["heard"][1] == {"task-1": ["title"]}
    assert not got["banner"]


def test_a_save_from_this_tab_is_not_news_although_its_frame_comes_late(page: str, drawn: str):
    answer = live(
        page,
        "live(spec({loud: '*', quiet: '*'}));"
        "dispatchEvent(new Event('openproj:writing'));"
        f"dispatchEvent(new CustomEvent('openproj:wrote', {{detail: {json.dumps(B)}}}));"
        f"frame({json.dumps(change(B, parent=drawn, moved={'task-1': ['status']}))});"
        "await settle();"
        "const head = heardHead;"
        # The next commit is somebody else's, made on top of ours: no gap.
        f"frame({json.dumps(change(C, parent=B, moved={'task-2': ['status']}))});"
        "await settle();"
        "return {banner: !moved.hidden, calls: spied.length, head};",
    )
    got = answer["value"]
    assert not got["banner"], "this tab's own save put up the banner"
    assert got["calls"] == 0, "this tab's own save refreshed the page"
    assert got["head"] == B, "an own frame was dropped without being heard"
    assert answer["news"] == [], "an own save made the next frame look like a gap"


def test_news_during_a_refresh_is_one_more_refresh_not_three(page: str):
    got = live(
        page,
        "let release; const gate = new Promise(done => { release = done; });"
        "live({ids: () => ['t1', 't2', 't3', 't4'], quiet: '*', refresh: async news => {"
        "  spied.push(news); if (spied.length === 1) await gate; return true; }});"
        f"frame({json.dumps(change('1', moved={'t1': ['status']}))});"
        "await settle();"
        f"frame({json.dumps(change('2', moved={'t2': ['status']}, came=['t5']))});"
        f"frame({json.dumps(change('3', moved={'t3': ['title']}, changed=['t3']))});"
        f"frame({json.dumps(change('4', moved={'t2': ['owner'], 't4': ['status']}))});"
        "await settle();"
        "const during = spied.length;"
        "release();"
        "await settle();"
        "return {during, calls: spied.length, second: spied[1], banner: !moved.hidden};",
    )["value"]
    assert got["during"] == 1, "a refresh started while another was running"
    assert got["calls"] == 2, "news during a refresh was not folded into one more"
    second = got["second"]
    assert second["moved"] == {"t2": ["owner", "status"], "t3": ["title"], "t4": ["status"]}
    assert second["came"] == ["t5"]
    assert second["changed"] == ["t3"]
    assert second["commit"] == "4"
    assert not got["banner"]


def test_a_failed_refresh_puts_up_the_banner(page: str):
    got = live(
        page,
        "live({ids: () => ['task-1'], quiet: '*', refresh: async () => false});"
        f"frame({json.dumps(change(moved={'task-1': ['status']}))});"
        "await settle();"
        "const refused = !moved.hidden;"
        "moved.hidden = true;"
        "live({ids: () => ['task-1'], quiet: '*',"
        "      refresh: async () => { throw new Error('gone'); }});"
        f"frame({json.dumps(change(C, moved={'task-1': ['status']}))});"
        "await settle();"
        "const threw = !moved.hidden;"
        "moved.hidden = true;"
        "live({ids: () => ['task-1'], quiet: '*'});"
        f"frame({json.dumps(change(D, moved={'task-1': ['status']}))});"
        "await settle();"
        "return {refused, threw, none: !moved.hidden};",
    )["value"]
    assert got == {"refused": True, "threw": True, "none": True}


def test_coming_back_asks_what_was_missed_once(page: str, drawn: str):
    missed = change(B, changed=["task-1"], moved={"task-1": ["status"]})
    answer = live(
        page,
        "live(spec({quiet: ['status'], loud: ['parent']}));"
        "const before = heardHead;"
        "__hide(); __show();"
        "await settle();"
        "await readPile();"
        "await settle();"
        "return {before, calls: spied.length, moved: spied[0] && spied[0].moved,"
        "        banner: !moved.hidden, head: heardHead};",
        health=[{**QUIET_DAY, "head": drawn}, {**QUIET_DAY, "head": B}, {**QUIET_DAY, "head": B}],
        replies=[{"json": missed}],
    )
    got = answer["value"]
    assert got["before"] == drawn
    assert [call["url"] for call in answer["news"]] == [f"/api/news?since={drawn}"]
    assert got["calls"] == 1, "what the tab missed was not redrawn quietly"
    assert got["moved"] == {"task-1": ["status"]}
    assert not got["banner"]
    assert got["head"] == B


def test_coming_back_hears_the_drawings_and_icons_it_missed(page: str, drawn: str):
    """A drawing saved and an icon chosen while the tab was away. The catch-up used to be
    the records' news alone, and heard as the whole span: the drawing was never re-stamped
    and the avatar never redrawn, and no banner said so."""
    missed = {**change(B), "drawings": ["draw-0a0b0c", "draw-111111"], "icons": ["ann"]}
    answer = live(
        page,
        "const judged = [];"
        "live({judge: news => { judged.push(news.about ? news.about + ':' + (news.drawing || '')"
        "  : 'plan'); return news.about ? 'quiet' : 'none'; }, refresh: async news => {"
        "  spied.push(news.about + ':' + (news.drawing || '')); return true; }});"
        "__hide(); __show(); await settle(); await readPile(); await settle();"
        "return {judged, refreshed: spied, banner: !moved.hidden};",
        health=[{**QUIET_DAY, "head": drawn}, {**QUIET_DAY, "head": B}, {**QUIET_DAY, "head": B}],
        replies=[{"json": missed}],
    )
    got = answer["value"]
    assert got["judged"] == ["plan", "drawing:draw-0a0b0c", "drawing:draw-111111", "icon:"]
    assert got["refreshed"] == ["drawing:draw-0a0b0c", "drawing:draw-111111", "icon:"]
    assert not got["banner"]


def test_a_poll_never_asks_about_a_head_this_tab_made(page: str, drawn: str):
    answer = live(
        page,
        "live(spec({loud: '*'}));"
        "dispatchEvent(new Event('openproj:writing'));"
        f"dispatchEvent(new CustomEvent('openproj:wrote', {{detail: {json.dumps(B)}}}));"
        "await readPile();"
        "await settle();"
        "return {banner: !moved.hidden};",
        health=[{**QUIET_DAY, "head": drawn}, {**QUIET_DAY, "head": B}],
    )
    assert answer["news"] == [], "the poll asked what moved in this tab's own save"
    assert not answer["value"]["banner"]


def test_a_frame_after_a_gap_asks_what_was_missed(page: str):
    """The pusher absorbs the remote's commits without a frame, so a frame whose
    parent is not the last head heard follows commits this tab never heard of,
    and its own `moved` says nothing about them."""
    missed = change(D, changed=["task-1"], moved={"task-1": ["status"]})
    answer = live(
        page,
        "live(spec({quiet: ['status'], loud: ['parent']}));"
        f"frame({json.dumps(change(A))});"
        "await settle();"
        f"frame({json.dumps(change(B, parent=A, moved={'task-1': ['status']}))});"
        "await settle();"
        "const chained = spied.length;"
        f"frame({json.dumps(change(D, parent=C, moved={'task-2': ['parent']}))});"
        "await settle();"
        "return {chained, calls: spied.length, last: spied[spied.length - 1],"
        "        banner: !moved.hidden};",
        replies=[{"json": missed}],
    )
    got = answer["value"]
    assert got["chained"] == 1, "a frame on the last head heard was not heard as itself"
    assert [call["url"] for call in answer["news"]] == [f"/api/news?since={B}"], answer["news"]
    assert got["calls"] == 2
    assert got["last"]["moved"] == {"task-1": ["status"]}, "the frame was heard, not the catch-up"
    assert not got["banner"]


def test_a_catch_up_the_server_cannot_answer_is_everything(page: str):
    answer = live(
        page,
        "live(spec({quiet: ['status'], loud: ['parent']}));"
        f"frame({json.dumps(change(A))});"
        "await settle();"
        f"frame({json.dumps(change(D, parent=C))});"
        "await settle();"
        "return {banner: !moved.hidden, calls: spied.length};",
        replies=[{"json": {"unknown": True}}],
    )
    assert answer["value"] == {"banner": True, "calls": 0}


def test_without_a_registration_the_page_falls_back_to_the_id_in_its_address(page: str):
    got = live(
        page,
        f"frame({json.dumps(change(changed=['task-1']))});"
        "await settle();"
        "return moved.innerHTML;",
        here="/detail/task-1",
    )["value"]
    assert "This was just changed by somebody else." in got


def test_a_shorter_poll_is_asked_for_by_the_page(page: str):
    """`__interval` fires every interval at once, so what is measured is that
    the poll was re-armed at the period asked for, not that one was added."""
    got = live(
        page,
        "live(spec({pollMs: 30000}));"
        "return {every: livePollMs(), longer: (live(spec({pollMs: 600000})), livePollMs()),"
        "        none: (live(null), livePollMs())};",
    )["value"]
    assert got == {"every": 30000, "longer": 60000, "none": 60000}


def test_a_commit_between_the_render_and_the_first_poll_is_heard(page: str, drawn: str):
    """The first health read used to be where the page's news started, so a
    commit that landed after the render and before it was taken as heard, and
    its frame, arriving later still, was dropped. The page starts from the commit
    it was drawn from, asks what moved since, and hears that frame once."""
    # Registered the way a page does, at the top level of a script that runs
    # before the shell's first health read. After `/people`'s own registration,
    # which would otherwise be the later call and win.
    registers = (
        "<script>live({ids: () => ['task-1'], quiet: ['status'], refresh: async news => {"
        " (window.refreshed ||= []).push(news); return true; }});</script>"
    )
    at = page.rindex("</body>")
    missed = change(B, moved={"task-1": ["status"]})
    answer = live(
        page[:at] + registers + page[at:],
        f"frame({json.dumps(change(B, parent=drawn, moved={'task-1': ['status']}))});"
        "await settle();"
        "return {calls: (window.refreshed || []).length, banner: !moved.hidden};",
        health=[{**QUIET_DAY, "head": B}],
        replies=[{"json": missed}],
        own=True,
    )
    assert [call["url"] for call in answer["news"]] == [f"/api/news?since={drawn}"]
    assert answer["value"] == {"calls": 1, "banner": False}


def test_a_guessed_head_never_hides_a_frame(page: str):
    """A page that does not know what it was drawn from starts from its first
    health read, and a frame for that head, made on a commit before it, is news
    that page has not had."""
    blind = re.sub(r' data-drawn="[0-9a-f]{40}"', "", page)
    answer = live(
        blind,
        "live(spec({quiet: ['status']}));"
        "await readPile();"
        "await settle();"
        "const guessed = heardHead;"
        f"frame({json.dumps(change(B, parent=A, moved={'task-1': ['status']}))});"
        "await settle();"
        "return {guessed, calls: spied.length, banner: !moved.hidden};",
        health=[{**QUIET_DAY, "head": B}],
    )
    assert answer["value"] == {"guessed": B, "calls": 1, "banner": False}
    assert answer["news"] == []


def test_a_page_whose_callbacks_throw_still_gets_the_banner(page: str):
    got = live(
        page,
        "live({ids: () => { throw new Error('ids'); }, loud: '*'});"
        f"frame({json.dumps(change(B, moved={'task-1': ['status']}))});"
        "await settle();"
        "const ids = !moved.hidden; moved.hidden = true;"
        "live({judge: () => { throw new Error('judge'); }});"
        f"frame({json.dumps(change(C, moved={'task-1': ['status']}))});"
        "await settle();"
        "const judge = !moved.hidden; moved.hidden = true;"
        # A refresh that fails, on a page whose ids throw when the banner asks.
        "let calls = 0;"
        "live({judge: () => 'quiet', ids: () => { throw new Error('ids'); },"
        "      refresh: async () => { calls++; return false; }});"
        f"frame({json.dumps(change(D, changed=['task-1'], moved={'task-1': ['status']}))});"
        "await settle();"
        "const failed = !moved.hidden && moved.innerHTML.includes('movedgo');"
        "moved.hidden = true; moved.innerHTML = '';"
        # Held behind a write, and the throw comes when the hold is let go.
        "live({judge: news => { if (news.commit === '1') throw new Error('held');"
        "                       return 'loud'; }});"
        "dispatchEvent(new Event('openproj:writing'));"
        f"frame({json.dumps(change('1'))});"
        f"frame({json.dumps(change('2'))});"
        "dispatchEvent(new CustomEvent('openproj:wrote', {detail: null}));"
        "await settle();"
        "return {ids, judge, failed, calls, held: !moved.hidden, last: movedShowing,"
        "        waiting: movedHeld.length};",
    )["value"]
    assert got == {
        "ids": True,
        "judge": True,
        "failed": True,
        "calls": 1,
        "held": True,
        "last": "2",
        "waiting": 0,
    }


def test_a_drawing_waiting_behind_a_refresh_keeps_its_id(page: str):
    got = live(
        page,
        "let release; const gate = new Promise(done => { release = done; });"
        "live({ids: () => ['t1'], judge: news => 'quiet', refresh: async news => {"
        "  spied.push(news); if (spied.length === 1) await gate; return true; }});"
        f"frame({json.dumps(change('1', moved={'t1': ['status']}))});"
        "await settle();"
        f"frame({json.dumps(change('2', about='drawing', drawing='drawing-a'))});"
        f"frame({json.dumps(change('3', moved={'t1': ['title']}))});"
        f"frame({json.dumps(change('4', about='drawing', drawing='drawing-b'))});"
        "release();"
        "await settle();"
        "return spied.map(news => news.drawing || news.commit);",
    )["value"]
    assert got == ["1", "drawing-a", "3", "drawing-b"]


def test_commenting_and_then_saving_is_not_news_to_the_tab_that_did_both(page: str, drawn: str):
    """The save is made on the comment's commit, which the head never moved to.
    Taken as a gap, the catch-up it asked for held this tab's own change and was
    never dropped as ours, so the banner went up over the tab's own save."""
    answer = live(
        page,
        "live(spec({loud: '*'}));"
        "dispatchEvent(new Event('openproj:writing'));"
        f"frame({{t: 'comments', record: 'task-1', commit: {json.dumps(C)},"
        f"        parent: {json.dumps(drawn)}}});"
        f"dispatchEvent(new CustomEvent('openproj:wrote', {{detail: {json.dumps(C)}}}));"
        "await settle();"
        "dispatchEvent(new Event('openproj:writing'));"
        f"frame({json.dumps(change(Y, parent=C, changed=['task-1'], moved={'task-1': ['body']}))});"
        f"dispatchEvent(new CustomEvent('openproj:wrote', {{detail: {json.dumps(Y)}}}));"
        "await settle();"
        "return {banner: !moved.hidden, head: heardHead};",
        replies=[{"json": change(Y, changed=["task-1"], moved={"task-1": ["body"]})}],
    )
    assert answer["news"] == [], "a save on top of this tab's own comment looked like a gap"
    assert answer["value"] == {"banner": False, "head": Y}


def test_a_poll_after_a_comment_asks_the_server_nothing(page: str, drawn: str):
    """A comment-only commit has no untyped frame, so the head never moved to it and the
    next poll in every open tab asked `/api/news` about it, which costs the server an
    index built at `since`. Comments alone lead from the head heard to the head polled,
    so there is nothing to ask. One more commit past them is still asked about."""
    answer = live(
        page,
        "live(spec({loud: '*'}));"
        f"frame({{t: 'comments', record: 'task-1', commit: {json.dumps(C)},"
        f"        parent: {json.dumps(drawn)}}});"
        f"frame({{t: 'comments', record: 'task-1', commit: {json.dumps(D)},"
        f"        parent: {json.dumps(C)}}});"
        "await settle(); await readPile(); await settle();"
        "const adopted = heardHead;"
        "await readPile(); await settle();"
        "return {adopted, banner: !moved.hidden};",
        health=[{**QUIET_DAY, "head": drawn}, {**QUIET_DAY, "head": D}, {**QUIET_DAY, "head": Y}],
        replies=[{"json": change(Y)}],
    )
    assert answer["value"]["adopted"] == D
    assert [call["url"] for call in answer["news"]] == [f"/api/news?since={D}"], answer["news"]


def test_somebody_elses_save_on_a_comment_is_heard_as_itself(page: str, drawn: str):
    answer = live(
        page,
        "live(spec({quiet: ['status', 'comments']}));"
        f"frame({{t: 'comments', record: 'task-2', commit: {json.dumps(C)},"
        f"        parent: {json.dumps(drawn)}}});"
        f"frame({{t: 'comments', record: 'task-2', commit: {json.dumps(D)},"
        f"        parent: {json.dumps(C)}}});"
        "await settle();"
        f"frame({json.dumps(change(Y, parent=D, moved={'task-1': ['status']}))});"
        "await settle();"
        "return spied.map(news => news.moved);",
    )
    assert answer["news"] == []
    assert answer["value"] == [{"task-1": ["status"]}]


def test_a_lost_frame_for_a_comment_that_changed_a_record_is_asked_for(page: str, drawn: str):
    """An accepted suggestion's comments frame has no parent, because its own
    untyped frame carries the chain. When that frame is lost, the next commit on
    top of it is a gap, and the record change is asked for rather than missed."""
    missed = change(D, changed=["task-1"], moved={"task-1": ["body", "status"]})
    answer = live(
        page,
        "live(spec({quiet: ['comments', 'status'], loud: ['body']}));"
        f"frame({{t: 'comments', record: 'task-1', commit: {json.dumps(C)}}});"
        "await settle();"
        f"frame({json.dumps(change(D, parent=C, moved={'task-1': ['status']}))});"
        "await settle();"
        "return {banner: !moved.hidden, head: heardHead};",
        replies=[{"json": missed}],
    )
    assert [call["url"] for call in answer["news"]] == [f"/api/news?since={drawn}"]
    assert answer["value"] == {"banner": True, "head": D}


# The pages that register for themselves. Each is its own page and its own
# fixture, because what is under test is what the page's script does with news,
# not the shell.
@pytest.fixture(scope="module")
def pages(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    from test_deck import BET, BET_FILE

    path = tmp_path_factory.mktemp("live-pages") / "plan.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(path, SEED | {BET: BET_FILE}, "seed the corpus")
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        return {
            "table": client.get("/table").text,
            "cycle": client.get("/cycle/37").text,
            "deck": client.get("/deck/37").text,
            "records": client.get("/").text,
            "graph": client.get("/graph").text,
        }


@pytest.fixture(scope="module")
def read_only(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """The same pages for somebody signed out of a GitHub deployment: served, live, and
    unable to write, which is the half of each template a writer never renders."""
    from test_deck import BET, BET_FILE

    path = tmp_path_factory.mktemp("live-readers") / "plan.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(path, SEED | {BET: BET_FILE}, "seed the corpus")
    app = create_app(
        path, auth="github", org=ORG, secret=SECRET, client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )
    with TestClient(app) as client:
        return {"table": client.get("/table").text, "cycle": client.get("/cycle/37").text}


def test_a_readers_table_redraws_somebody_elses_save_without_a_banner(
    pages: dict[str, str], read_only: dict[str, str]
):
    """`editing()` asked after `CREATING` and `#askfor`, and `refreshRows` lived beside
    them, all in the writer's half of the template: a reader's table threw on every
    frame, and the shell put the banner up for each."""
    assert "function adderHtml" not in read_only["table"], "this table is a writer's"
    record, rows = renamed_rows(read_only["table"])
    got = live(
        read_only["table"],
        f"{ASKED} frame({{commit: {json.dumps(B)}, changed: [{json.dumps(record)}],"
        f" moved: {{{json.dumps(record)}: ['title']}}, came: [], went: []}});"
        "await settle();"
        f"return {{banner: !moved.hidden, asked, title: DATA.rows[{json.dumps(record)}].title}};",
        replies=[{"json": {"rows": rows, "problems": []}}],
        here="/table",
    )
    assert got["value"] == {
        "banner": False, "asked": ["/api/table.json"], "title": "Retitled by somebody else"
    }


def test_a_readers_cycle_page_judges_its_news(read_only: dict[str, str]):
    """The registration sits in the template's editable half, and the served cycle page is
    rendered editable for everybody (the saves are what refuse a reader), so a reader is
    registered: a row moving is quiet and the cycle's own setup is the banner."""
    row = change(changed=["task-c00009"], moved={"task-c00009": ["status"]})
    setup = change(changed=["cycle-37"], moved={})
    got = live(
        read_only["cycle"],
        f"return [planNews({json.dumps(row)}, LIVE), planNews({json.dumps(setup)}, LIVE)];",
        here="/cycle/37",
    )["value"]
    assert got == ["quiet", "loud"]


# Counts what a page asks for from here on, which `calls` only says once it is over.
ASKED = (
    "const asked = []; const was = fetch;"
    " fetch = (u, o) => { asked.push(u); return was(u, o); };"
)


def payload_of(page: str) -> dict:
    found = re.search(r'<script[^>]*id="payload"[^>]*>(.*?)</script>', page, re.S)
    assert found, "the table page carries no payload"
    return json.loads(found.group(1))


def renamed_rows(page: str) -> tuple[str, dict]:
    """The page's own rows, with the first one retitled: an answer that is a real
    change and not an empty plan, so a redraw that did not happen is visible."""
    rows = payload_of(page)["rows"]
    first = sorted(rows)[0]
    rows[first] = {**rows[first], "title": "Retitled by somebody else"}
    return first, rows


def test_the_table_redraws_somebody_elses_save_without_a_banner(pages: dict[str, str]):
    record, rows = renamed_rows(pages["table"])
    got = live(
        pages["table"],
        f"{ASKED} frame({{commit: {json.dumps(B)}, changed: [{json.dumps(record)}],"
        f" moved: {{{json.dumps(record)}: ['title']}}, came: [], went: []}});"
        "await settle();"
        f"return {{banner: !moved.hidden, asked, title: DATA.rows[{json.dumps(record)}].title}};",
        replies=[{"json": {"rows": rows, "problems": []}}],
    )
    assert got["value"] == {
        "banner": False,
        "asked": ["/api/table.json"],
        "title": "Retitled by somebody else",
    }


@pytest.mark.parametrize(
    "hold",
    [
        "tbody.querySelector = s => (/td input/.test(s) ? {} : find(s));",
        "CREATING = true;",
        "WRITING = true;",
    ],
    ids=["a cell is open", "a row is being created", "a save is in flight"],
)
def test_the_table_waits_for_what_somebody_is_doing_and_then_redraws(
    pages: dict[str, str], hold: str
):
    record, rows = renamed_rows(pages["table"])
    release = (
        "tbody.querySelector = find; CREATING = false; WRITING = false;"
        " draw(); await settle();"
    )
    got = live(
        pages["table"],
        f"{ASKED} const find = tbody.querySelector.bind(tbody); {hold}"
        f"frame({{commit: {json.dumps(B)}, changed: [{json.dumps(record)}],"
        f" moved: {{{json.dumps(record)}: ['title']}}, came: [], went: []}});"
        "await settle();"
        "const during = asked.slice();"
        f"{release}"
        f"return {{during, after: asked, banner: !moved.hidden,"
        f" title: DATA.rows[{json.dumps(record)}].title}};",
        replies=[{"json": {"rows": rows, "problems": []}}],
    )
    assert got["value"] == {
        "during": [],
        "after": ["/api/table.json"],
        "banner": False,
        "title": "Retitled by somebody else",
    }


def test_the_table_is_not_redrawn_over_a_cell_opened_while_it_was_fetching(
    pages: dict[str, str],
):
    record, rows = renamed_rows(pages["table"])
    answer = {"json": {"rows": rows, "problems": []}}
    got = live(
        pages["table"],
        "const find = tbody.querySelector.bind(tbody); let open = false;"
        "tbody.querySelector = s => (open && /td input/.test(s) ? {} : find(s));"
        "const was = fetch; let drawn = 0; const real = draw;"
        "draw = () => { drawn += 1; return real(); };"
        "fetch = (u, o) => { open = true; return was(u, o); };"
        f"frame({{commit: {json.dumps(B)}, changed: [{json.dumps(record)}],"
        f" moved: {{{json.dumps(record)}: ['title']}}, came: [], went: []}});"
        "await settle();"
        "const during = drawn;"
        "open = false; fetch = was; real(); await settle();"
        "return {during, banner: !moved.hidden};",
        replies=[answer, answer],
    )
    assert got["value"] == {"during": 0, "banner": False}


def bets_of(page: str, new_row: bool = False) -> str:
    """Just the betting table, as a fresh page would carry it: the driver's parser
    recurses on a whole cycle page deeper than node's stack allows. With `new_row`,
    one more row than the page has, so a redraw that happened is visible."""
    table = re.search(r'<table[^>]*id="bets".*?</table>', page, re.S)
    assert table, "the cycle page has no betting table"
    html = table.group(0)
    if new_row:
        row = re.search(r'<tr[^>]*data-id="([^"]+)".*?</tr>', html, re.S)
        assert row, "the betting table has no row to copy"
        copy = row.group(0).replace(row.group(1), "task-zzzzzz")
        html = html.replace(row.group(0), row.group(0) + copy)
    return f'<input id="base" value="{"f" * 40}">{html}'


def test_the_betting_table_redraws_without_a_banner(pages: dict[str, str]):
    got = live(
        pages["cycle"],
        "const record = betRows()[0].dataset.id;"
        f"{ASKED} frame({{commit: {json.dumps(B)}, changed: [record],"
        " moved: {[record]: ['status']}, came: [], went: []});"
        "await settle();"
        "return {banner: !moved.hidden, asked, ids: betRows().map(row => row.dataset.id)};",
        replies=[{"text": bets_of(pages["cycle"], new_row=True)}],
        here="/cycle/37",
    )
    assert got["value"]["banner"] is False
    assert got["value"]["asked"] == ["/cycle/37"]
    assert "task-zzzzzz" in got["value"]["ids"], "the table was fetched and not redrawn"


def test_the_betting_table_holds_news_during_a_save_and_redraws_after(pages: dict[str, str]):
    """A real `flush`, over a stubbed PUT: it is flush's own finally that has to
    run the held refresh, so calling `betRefresh` from the test would pass without it."""
    got = live(
        pages["cycle"],
        "const record = betRows()[0].dataset.id;"
        f"{ASKED} GOAL_DIRTY = true;"
        # The PUT is held at a gate, so the news is heard while the Save is in the air.
        "let open; const gate = new Promise(resolve => { open = resolve; });"
        "const sent = fetch; fetch = (u, o) => {"
        " return /^\\/api\\/cycle\\//.test(u) ? gate.then(() => sent(u, o)) : sent(u, o); };"
        "const saving = flush(true);"
        f"frame({{commit: {json.dumps(B)}, changed: [record],"
        " moved: {[record]: ['status']}, came: [], went: []});"
        "await settle();"
        "const during = {asked: asked.slice(), banner: !moved.hidden};"
        "open(); await saving; await settle();"
        "return {during, asked, banner: !moved.hidden,"
        " ids: betRows().map(row => row.dataset.id)};",
        replies=[
            {"json": {"commit": C}},
            {"text": bets_of(pages["cycle"], new_row=True)},
        ],
        here="/cycle/37",
    )
    assert got["value"]["during"] == {"asked": [], "banner": False}
    assert got["value"]["asked"] == ["/api/cycle/37", "/cycle/37"]
    assert got["value"]["banner"] is False
    assert "task-zzzzzz" in got["value"]["ids"]


def test_the_cycles_own_setup_changing_is_a_banner(pages: dict[str, str]):
    got = live(
        pages["cycle"],
        f"{ASKED} frame({{commit: {json.dumps(B)}, changed: ['cycle-37'],"
        " moved: {'cycle-37': ['build_weeks']}, came: [], went: []});"
        "await settle();"
        "return {banner: !moved.hidden, asked};",
    )
    assert got["value"] == {"banner": True, "asked": []}


def test_somebodys_avatar_or_drawing_is_not_news_on_the_cycle_page(pages: dict[str, str]):
    got = live(
        pages["cycle"],
        "return ['icon', 'drawing'].map(about => planNews("
        "{commit: " + json.dumps(B) + ", about, changed: [], came: [], went: []}, LIVE));",
    )
    assert got["value"] == ["none", "none"]


def test_the_deck_redraws_without_a_banner(pages: dict[str, str]):
    extra = '<article class="slide" data-id="zzz" data-key="zzz:0"></article>'
    fresh = pages["deck"].replace('id="sheets">', f'id="sheets">{extra}', 1)
    assert fresh != pages["deck"], "the deck has no #sheets to add a slide to"
    got = live(
        pages["deck"],
        "const record = [...document.querySelectorAll('#sheets [data-id]')]"
        ".map(s => s.dataset.id).find(id => id !== 'title' && id !== 'empty');"
        f"{ASKED} frame({{commit: {json.dumps(B)}, changed: [record],"
        " moved: {[record]: ['status']}, came: [], went: []});"
        "await settle();"
        "return {banner: !moved.hidden, asked, record,"
        " added: !!document.querySelector('#sheets [data-id=\"zzz\"]')};",
        replies=[{"text": fresh}],
        here="/deck/37",
    )
    assert got["value"]["record"], "the deck showed no record"
    assert got["value"]["banner"] is False
    assert got["value"]["asked"] == ["/deck/37"]
    assert got["value"]["added"], "the deck was fetched and its slides not swapped"


def test_the_betting_table_and_the_deck_keep_no_timer_of_their_own(pages: dict[str, str]):
    for name in ("cycle", "deck"):
        for gone in (r"\bbetPoll\b", r"\bPOLL_MS\b", r"\basked\(\)"):
            assert not re.search(gone, pages[name]), f"{name} still carries {gone}"


def test_a_save_that_finishes_runs_the_refresh_it_was_holding(pages: dict[str, str]):
    """flush's own finally, with nothing else to run it: the shell replays held news
    on its own schedule, which would hide a finally that no longer re-ran."""
    got = live(
        pages["cycle"],
        f"{ASKED} GOAL_DIRTY = true; betWaiting = true;"
        "await flush(true); await settle();"
        "return {asked, banner: !moved.hidden, ids: betRows().map(row => row.dataset.id)};",
        replies=[
            {"json": {"commit": C}},
            {"text": bets_of(pages["cycle"], new_row=True)},
        ],
        here="/cycle/37",
    )
    assert got["value"]["asked"] == ["/api/cycle/37", "/cycle/37"]
    assert got["value"]["banner"] is False
    assert "task-zzzzzz" in got["value"]["ids"]


# What lets each page's kept news go, and the reply that lets it.
LET_GO = {
    "table": ("newsWaiting = true; draw();", []),
    "cycle": (
        "GOAL_DIRTY = true; betWaiting = true; await flush(true);",
        [{"json": {"commit": C}}],
    ),
    "records": ("recordsWaiting = true; recordsLeft();", []),
}


@pytest.mark.parametrize("name", list(LET_GO))
def test_news_a_page_kept_runs_through_the_shell_when_it_lets_go(
    pages: dict[str, str], name: str
):
    """The table, the betting table and the records list each wrote the deferred run out
    for themselves, outside the shell's one-at-a-time `quietly`, with a banner on failure
    copied three times. It is `liveAgain` now: the page's own refresh, as the shell runs
    it, and a refresh that fails is the shell's banner."""
    let_go, replies = LET_GO[name]
    here = {"table": "/table", "cycle": "/cycle/37", "records": "/"}[name]
    got = live(
        pages[name],
        "const asked = []; LIVE.refresh = async news => { asked.push(news); return false; };"
        f"{let_go} await settle();"
        "return {asked: asked.length, banner: !moved.hidden};",
        replies=replies,
        here=here,
    )["value"]
    assert got == {"asked": 1, "banner": True}


def records_answer(page: str, extra: str = "note-new") -> tuple[dict, str]:
    """What the server would answer for the records list after somebody added a
    record: only the table and its payload, because the driver overflows its stack
    parsing a whole page. The new record is stamped later than every other, which is
    what a save a moment ago is."""
    body = re.search(r"<tbody>.*?</tbody>", page, re.S)
    landing = re.search(r'<script id="landing"[^>]*>(.*?)</script>', page, re.S)
    assert body and landing, "the records page carries no table or payload"
    payload = json.loads(landing.group(1))
    first = sorted(payload["rows"])[0]
    payload["rows"][extra] = {
        **payload["rows"][first],
        "id": extra,
        "title": "Fresh note",
        "search": "freshnote",
        "name": "freshnote",
    }
    payload["edited"][extra] = max(payload["edited"].values()) + 100
    row = (
        f'<tr data-id="{extra}"><td data-col="kind">note</td>'
        '<td data-col="title"><a href="/detail/x">Fresh note</a></td>'
        '<td data-col="who">ann</td><td data-col="tags">—</td>'
        '<td data-col="edited">just now</td></tr>'
    )
    # Last, where the server's own order does not put it: the sort has to be what
    # brings it to the top.
    table = body.group(0).replace('<tr class="nothing"', row + '<tr class="nothing"', 1)
    html = (
        f'<table id="records"><thead></thead>{table}</table>'
        f'<script id="landing" type="application/json">{json.dumps(payload)}</script>'
    )
    return {"text": html}, extra


NEWS = (
    f"frame({{commit: {json.dumps(B)}, changed: [], moved: {{}}, came: ['note-new'], went: []}});"
)
SEEN = (
    "const seen = () => [...document.querySelectorAll('#records tbody tr[data-id]')]"
    ".filter(tr => !tr.hidden).map(tr => tr.dataset.id);"
)


def test_the_records_list_takes_a_new_record_without_a_banner(pages: dict[str, str]):
    reply, new = records_answer(pages["records"])
    got = live(
        pages["records"],
        f"{ASKED} {SEEN} {NEWS} await settle();"
        "return {banner: !moved.hidden, asked, rows: seen()};",
        replies=[reply],
    )
    assert got["value"]["banner"] is False
    assert got["value"]["asked"] == ["/"]
    assert new in got["value"]["rows"]


def test_the_records_list_keeps_its_search_and_sort_across_a_redraw(pages: dict[str, str]):
    reply, new = records_answer(pages["records"])
    got = live(
        pages["records"],
        f"{ASKED} {SEEN}"
        "const edited = RECORD_TABLE.querySelector('th[data-col=\"edited\"]');"
        "edited.dataset.sort = 'edited';"
        "edited.setAttribute('aria-sort', 'descending');"
        "recordsSort(edited, true);"
        "params.set('q', 'aroma'); recordsApply();"
        "const before = seen();"
        f"{NEWS} await settle();"
        "return {before, after: seen(), banner: !moved.hidden,"
        " sort: edited.getAttribute('aria-sort'),"
        " order: [...document.querySelectorAll('#records tbody tr[data-id]')]"
        "   .map(tr => tr.dataset.id)};",
        replies=[reply],
    )
    value = got["value"]
    assert value["banner"] is False
    # The new note does not mention the aroma port, so the search still hides it.
    assert value["after"] == value["before"] != []
    assert value["sort"] == "descending"
    # Newest edit first: the stamp came in with the payload, not just the row.
    assert value["order"][0] == new


def test_the_records_list_waits_while_the_pointer_is_in_it(pages: dict[str, str]):
    reply, new = records_answer(pages["records"])
    got = live(
        pages["records"],
        f"{ASKED} {SEEN}"
        "RECORD_TABLE.dispatchEvent(new Event('pointerenter'));"
        f"{NEWS} await settle();"
        "const during = asked.slice(), held = seen();"
        "RECORD_TABLE.dispatchEvent(new Event('pointerleave')); await settle();"
        "return {during, held, after: asked, rows: seen(), banner: !moved.hidden};",
        replies=[reply],
    )
    value = got["value"]
    assert value["during"] == []
    assert new not in value["held"]
    assert value["after"] == ["/"]
    assert new in value["rows"]
    assert value["banner"] is False


def test_the_records_list_waits_while_focus_is_in_it_and_banners_a_failed_late_run(
    pages: dict[str, str],
):
    got = live(
        pages["records"],
        f"{ASKED}"
        "const into = (type, target) => {"
        "  const event = new Event(type); event.target = target;"
        "  RECORD_TABLE.dispatchEvent(event); };"
        "const row = document.querySelector('#records tbody tr[data-id]');"
        "into('focusin', row);"
        f"{NEWS} await settle();"
        "const during = asked.slice(), banner = !moved.hidden;"
        "RECORD_TABLE.dispatchEvent(new Event('focusout')); await settle();"
        "return {during, banner, after: asked, late: !moved.hidden};",
        replies=[{"status": 500, "text": "no"}],
    )
    assert got["value"] == {"during": [], "banner": False, "after": ["/"], "late": True}


def test_a_focused_sort_button_does_not_hold_the_records_list(pages: dict[str, str]):
    reply, new = records_answer(pages["records"])
    got = live(
        pages["records"],
        f"{ASKED} {SEEN}"
        "const head = RECORD_TABLE.querySelector('th[data-col=\"edited\"]');"
        "const event = new Event('focusin'); event.target = head;"
        "RECORD_TABLE.dispatchEvent(event);"
        f"{NEWS} await settle();"
        "return {asked, rows: seen(), banner: !moved.hidden};",
        replies=[reply],
    )
    assert got["value"]["asked"] == ["/"]
    assert new in got["value"]["rows"]
    assert got["value"]["banner"] is False


def test_a_record_that_enters_the_list_without_coming_is_still_drawn(pages: dict[str, str]):
    """An issue rekinded to a note is in neither `came` nor `went` on /notes."""
    reply, new = records_answer(pages["records"])
    got = live(
        pages["records"],
        f"{ASKED} {SEEN}"
        f"frame({{commit: {json.dumps(B)}, changed: ['note-new'],"
        " moved: {'note-new': ['kind']}, came: [], went: []}); await settle();"
        "return {asked, rows: seen(), banner: !moved.hidden};",
        replies=[reply],
    )
    assert got["value"]["asked"] == ["/"]
    assert new in got["value"]["rows"]
    assert got["value"]["banner"] is False


def test_a_pointer_arriving_during_the_fetch_holds_the_redraw_until_it_leaves(
    pages: dict[str, str],
):
    reply, new = records_answer(pages["records"])
    got = live(
        pages["records"],
        f"{ASKED} {SEEN}"
        "const fetched = fetch;"
        "let once = true;"
        "fetch = (u, o) => { if (once) RECORD_TABLE.dispatchEvent(new Event('pointerenter'));"
        "  once = false; return fetched(u, o); };"
        f"{NEWS} await settle();"
        "const during = seen();"
        "RECORD_TABLE.dispatchEvent(new Event('pointerleave')); await settle();"
        "return {during, asked, after: seen(), banner: !moved.hidden};",
        replies=[reply, reply],
    )
    value = got["value"]
    assert new not in value["during"]
    assert value["asked"] == ["/", "/"]
    assert new in value["after"]
    assert value["banner"] is False


def test_news_that_names_nothing_does_not_redraw_the_records_list(pages: dict[str, str]):
    got = live(
        pages["records"],
        f"{ASKED} frame({json.dumps(change())}); await settle();"
        f"frame({json.dumps(change(C, about='drawing'))}); await settle();"
        "return {asked, banner: !moved.hidden};",
    )
    assert got["value"] == {"asked": [], "banner": False}


def test_a_redraw_does_not_say_the_same_no_match_again(pages: dict[str, str]):
    reply, _ = records_answer(pages["records"])
    got = live(
        pages["records"],
        f"{ASKED} const said = []; announce = message => said.push(message);"
        "params.set('q', 'zzzzqqqq'); recordsApply();"
        f"{NEWS} await settle();"
        "return {said};",
        replies=[reply],
    )
    assert len(got["value"]["said"]) == 1 and got["value"]["said"][0]


# The graph, built headless. The driver has no canvas, and cytoscape's renderer
# throws on its first `insertBefore` before `cy` exists, so nothing after the
# constructor ran and the page registered nothing. Headless keeps what the quiet
# path is about: the data, the styles computed from it, and which nodes are shown.
HEADLESS = (
    "<script>const drawsInto = cytoscape; cytoscape = options => drawsInto("
    "{...options, container: undefined, headless: true, styleEnabled: true});</script>"
)

# Every way this page could re-lay itself out, counted from here on.
LAID = (
    "let laid = 0; const laysOut = relayout, laysSoon = layoutSoon;"
    " relayout = (...a) => { laid += 1; return laysOut(...a); };"
    " layoutSoon = (...a) => { laid += 1; return laysSoon(...a); };"
)


def headless(page: str) -> str:
    at = page.index("The Cytoscape Consortium")
    end = page.index("</script>", at) + len("</script>")
    return page[:end] + HEADLESS + page[end:]


def elements_of(page: str) -> list[dict]:
    found = re.search(r'<script id="elements" type="application/json">(.*?)</script>', page, re.S)
    assert found, "the graph page carries no elements"
    return json.loads(found.group(1))


def graph_answer(page: str, edit) -> dict:
    """What `/api/graph.json` answers after somebody else's save: the page's own
    elements, edited."""
    elements = elements_of(page)
    edit(elements)
    return {"json": elements}


def node(elements: list[dict], record: str) -> dict:
    return next(e["data"] for e in elements if e["data"].get("id") == record)


def graph_news(**moved: list[str]) -> str:
    news = change(changed=sorted(moved), moved=moved)
    return f"frame({json.dumps(news)}); await settle();"


def test_a_new_status_is_repainted_where_the_node_already_is(pages: dict[str, str]):
    def edit(elements):
        node(elements, OTHER)["status"] = "in_progress"
        node(elements, PITCH).update(title="Renamed box", label="Renamed box")

    got = live(
        headless(pages["graph"]),
        f"{ASKED} {LAID}"
        f"const other = cy.getElementById({json.dumps(OTHER)}),"
        f" box = cy.getElementById({json.dumps(PITCH)});"
        "const marks = other.style('background-image');"
        + graph_news(**{OTHER: ["status"], PITCH: ["name", "search", "title"]})
        + "return {banner: !moved.hidden, asked, laid, status: other.data('status'),"
        " remarked: other.style('background-image') !== marks, label: box.style('label'),"
        " shown: cy.nodes(':visible').length, all: cy.nodes().length};",
        replies=[graph_answer(pages["graph"], edit)],
        here="/graph",
    )["value"]
    assert got["banner"] is False
    assert got["asked"] == ["/api/graph.json"]
    assert got["status"] == "in_progress"
    assert got["remarked"], "the node holds the new status and still draws the old marks"
    assert got["label"].endswith("Renamed box"), "a box's name was not redrawn"
    assert got["laid"] == 0, "a repaint laid the graph out again"
    assert got["shown"] == got["all"]


def test_a_key_that_left_the_row_leaves_the_node(pages: dict[str, str]):
    """`data()` merges, so without taking it off the node would go on carrying a
    value no file holds, for the card and for `matches()` to read."""

    def edit(elements):
        node(elements, OTHER)["status"] = "in_progress"
        del node(elements, OTHER)["tags"]

    got = live(
        headless(pages["graph"]),
        f"const other = cy.getElementById({json.dumps(OTHER)});"
        "const before = other.data('tags') !== undefined;"
        + graph_news(**{OTHER: ["status", "tags"]})
        # `removeData` leaves the key holding `undefined`, which is cytoscape's
        # removal: `data('tags')` and the JSON of the row both lose it.
        + "return {before, banner: !moved.hidden, after: other.data('tags') !== undefined,"
        " id: other.data('id'), status: other.data('status')};",
        replies=[graph_answer(pages["graph"], edit)],
        here="/graph",
    )["value"]
    assert got["before"], "the node never carried the key, so nothing could leave"
    assert got["banner"] is False
    assert got["after"] is False, "a key the row no longer carries is still on the node"
    assert (got["id"], got["status"]) == (OTHER, "in_progress")


def test_a_card_on_a_repainted_node_is_put_away_and_one_on_another_stays(
    pages: dict[str, str],
):
    def edit(elements):
        node(elements, OTHER)["status"] = "in_progress"

    # The card asks for the record's body as it opens, and only the first time,
    # so its answer is given by address and not by turn.
    shown = (
        "const sent = fetch; fetch = (u, o) => u === '/api/graph.json' ? sent(u, o)"
        " : Promise.resolve({ok: true, json: async () => ({html: '<p>body</p>'})});"
        "const card = async record => { pinCard(cy.getElementById(record).data(), 10, 10);"
        f" {graph_news(**{OTHER: ['status']})} return !CARD.hidden; }};"
    )
    got = live(
        headless(pages["graph"]),
        f"{shown} return {{on: await card({json.dumps(OTHER)}), banner: !moved.hidden}};",
        replies=[graph_answer(pages["graph"], edit)],
        here="/graph",
    )["value"]
    assert got == {"on": False, "banner": False}, "a card kept describing the old row"
    got = live(
        headless(pages["graph"]),
        f"{shown} const before = (pinCard(cy.getElementById({json.dumps(DONE)}).data(), 10,"
        " 10), !CARD.hidden); hideCardNow();"
        f" return {{before, on: await card({json.dumps(DONE)}), banner: !moved.hidden}};",
        replies=[graph_answer(pages["graph"], edit)],
        here="/graph",
    )["value"]
    assert got["before"], "the card never came up in the driver, so nothing was asked"
    assert got["banner"] is False
    assert got["on"], "a card on a node nobody changed was put away"


def test_a_new_parent_is_a_banner(pages: dict[str, str]):
    got = live(
        headless(pages["graph"]),
        f"{ASKED} {LAID}"
        + graph_news(**{OTHER: ["out_to", "parent", "pitch", "pitch_title"]})
        + f"return {{banner: !moved.hidden, asked, laid, html: moved.innerHTML,"
        f" parent: cy.getElementById({json.dumps(OTHER)}).data('parent')}};",
        here="/graph",
    )["value"]
    assert got["banner"], "a node changed box and the graph said nothing"
    assert "The plan changed." in got["html"]
    assert got["asked"] == [], "a change the graph cannot take quietly was fetched anyway"
    assert got["laid"] == 0
    assert got["parent"] == PITCH


def test_a_new_dependency_is_a_banner_even_beside_a_body(pages: dict[str, str]):
    """`news_between` names `depends_on` when the edges change, including onto a
    finished record, which moves no row key, and with a body edit beside it."""
    got = live(
        headless(pages["graph"]),
        f"{ASKED} {LAID}"
        + graph_news(**{OTHER: ["body", "depends_on"]})
        + "return {banner: !moved.hidden, asked, laid};",
        here="/graph",
    )["value"]
    assert got == {"banner": True, "asked": [], "laid": 0}


def test_a_plan_record_that_came_is_a_banner(pages: dict[str, str]):
    def edit(elements):
        elements.append({"data": {**node(elements, OTHER), "id": "task-zzzzzz"}})

    news = change(came=["task-zzzzzz"])
    got = live(
        headless(pages["graph"]),
        f"{ASKED} {LAID} frame({json.dumps(news)}); await settle();"
        "return {banner: !moved.hidden, asked, laid, nodes: cy.nodes().length};",
        replies=[graph_answer(pages["graph"], edit)],
        here="/graph",
    )["value"]
    assert got["banner"], "a node arrived and the graph said nothing"
    assert got["asked"] == ["/api/graph.json"]
    assert got["laid"] == 0
    assert got["nodes"] == len([e for e in elements_of(pages["graph"]) if "id" in e["data"]])


def test_a_record_that_came_off_the_plan_is_nothing(pages: dict[str, str]):
    news = change(came=["issue-zzzzzz"])
    got = live(
        headless(pages["graph"]),
        f"{ASKED} frame({json.dumps(news)}); await settle();"
        "return {banner: !moved.hidden, asked};",
        replies=[graph_answer(pages["graph"], lambda elements: None)],
        here="/graph",
    )["value"]
    assert got == {"banner": False, "asked": ["/api/graph.json"]}


def test_a_node_that_went_is_a_banner_and_a_record_elsewhere_is_not(pages: dict[str, str]):
    got = live(
        headless(pages["graph"]),
        f"{ASKED} frame({json.dumps(change(C, went=['issue-zzzzzz']))}); await settle();"
        "const elsewhere = !moved.hidden;"
        f"frame({json.dumps(change(D, went=[OTHER]))}); await settle();"
        "return {elsewhere, banner: !moved.hidden, asked};",
        here="/graph",
    )["value"]
    assert got == {"elsewhere": False, "banner": True, "asked": []}


def test_a_status_that_takes_a_node_out_of_the_filter_is_a_banner(pages: dict[str, str]):
    def edit(elements):
        node(elements, OTHER)["status"] = "in_progress"

    got = live(
        headless(pages["graph"]),
        f"{ASKED} {LAID}"
        f"const other = cy.getElementById({json.dumps(OTHER)});"
        "const before = other.visible();"
        + graph_news(**{OTHER: ["status"]})
        + "return {before, banner: !moved.hidden, asked, laid, status: other.data('status')};",
        replies=[graph_answer(pages["graph"], edit)],
        here="/graph?status=ready",
    )["value"]
    assert got["before"], "the filter does not show the node, so nothing leaves it"
    assert got["banner"], "a node left the filter and the graph said nothing"
    assert got["asked"] == ["/api/graph.json"]
    assert got["status"] == "ready", "the graph took part of a frame it could not take whole"
    assert got["laid"] == 0


def test_a_dependency_the_frame_did_not_name_is_still_a_banner(pages: dict[str, str]):
    """The refresh compares the edges itself and does not trust the frame's keys
    alone: news merged out of two frames, or a server older than `depends_on`."""

    def edit(elements):
        node(elements, OTHER)["depends_on"] = [DONE]
        elements.append({"data": {"source": DONE, "target": OTHER, "kind": "depends"}})

    got = live(
        headless(pages["graph"]),
        f"{ASKED} {LAID}"
        + graph_news(**{OTHER: ["status"]})
        + "return {banner: !moved.hidden, asked, laid, edges: cy.edges().length};",
        replies=[graph_answer(pages["graph"], edit)],
        here="/graph",
    )["value"]
    assert got["banner"], "a new edge reached the graph and was not drawn or announced"
    assert got["asked"] == ["/api/graph.json"]
    assert got["laid"] == 0
    assert got["edges"] == 0


def test_a_new_body_is_nothing_to_the_graph(pages: dict[str, str]):
    got = live(
        headless(pages["graph"]),
        f"{ASKED} " + graph_news(**{OTHER: ["body"]}) + "return {banner: !moved.hidden, asked};",
        here="/graph",
    )["value"]
    assert got == {"banner": False, "asked": []}


# In Chrome, after the first layout: where every box is, and the pixel just inside
# the right-hand edge of one card. Then somebody else's status change, answered by
# a stubbed fetch, and the same two readings once cytoscape has drawn a frame.
_REPAINT_IN_CHROME = """
<script>
setTimeout(async () => {
  const card = cy.getElementById(%(record)s);
  const frames = () => new Promise(done =>
    requestAnimationFrame(() => requestAnimationFrame(done)));
  const where = () => Object.fromEntries(cy.nodes().map(n => [n.id(), n.renderedPosition()]));
  const pixel = () => {
    const at = card.renderedPosition(), z = cy.zoom();
    const x = Math.round(at.x + 70 * z), y = Math.round(at.y);
    return [...document.querySelectorAll('#cy canvas')].map(canvas =>
      [...canvas.getContext('2d').getImageData(x, y, 1, 1).data].join(','));
  };
  await frames();
  const before = {where: where(), pixel: pixel()};
  window.fetch = () => Promise.resolve({ok: true, json: () => Promise.resolve(%(answer)s)});
  onPlanNews({data: JSON.stringify(%(news)s)});
  await new Promise(resolve => setTimeout(resolve, 300));
  await frames();
  window.REPORT = {before, after: {where: where(), pixel: pixel()}, banner: !moved.hidden,
                   status: card.data('status')};
}, 1500);
</script>
"""


def test_a_repaint_in_chrome_moves_no_box_and_changes_the_fill(
    pages: dict[str, str], tmp_path
):
    """The fill as painted, and not as resolved. Cytoscape paints on an animation
    frame, and `measured_in` cannot ask this: under its virtual clock no frame
    runs after load, so there the resolved fill was already the new colour over
    a canvas still holding the old one, and even a pan left every pixel where it
    was. `in_a_live_page` runs on a real clock."""
    from browser import chrome, in_a_live_page

    def edit(elements):
        node(elements, OTHER)["status"] = "in_progress"

    script = _REPAINT_IN_CHROME % {
        "record": json.dumps(OTHER),
        # Written `<\\/` in the script, or a `</script>` in a title would end it.
        "answer": json.dumps(graph_answer(pages["graph"], edit)["json"]).replace("</", "<\\/"),
        "news": json.dumps(change(changed=[OTHER], moved={OTHER: ["status"]})),
    }
    where = tmp_path / "graph.html"
    where.write_text(pages["graph"].replace("</body>", script + "</body>"))
    got, said = in_a_live_page(chrome(), where.as_uri(), "window.REPORT", tmp_path / "profile")
    assert got, f"the page reported nothing: {said}"
    assert got["status"] == "in_progress"
    assert got["banner"] is False
    assert got["after"]["where"] == got["before"]["where"], "a repaint moved a box"
    assert got["after"]["pixel"] != got["before"]["pixel"], (
        f"the card's fill was not repainted: {got['before']['pixel']}"
    )


# --- the other pages register what they are -----------------------------------


@pytest.fixture(scope="module")
def others(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    path = tmp_path_factory.mktemp("live-pages") / "plan.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(path, SEED, "seed the corpus")
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        got = {
            "timeline": client.get("/timeline").text,
            "cycles": client.get("/cycles").text,
            "help": client.get("/help").text,
            "new": client.get("/new?kind=task").text,
            "people": client.get("/people").text,
        }
        assert client.put("/api/icon", json={"icon": "fox"}).status_code == 200
        got["people after"] = client.get("/people").text
        return got


# What the timeline is asked about, keyed by what it is, with the answer it owes. BAR is a
# record it draws and ELSEWHERE one it does not. `effort_weeks` was the key the first version
# of this test moved, and no row has it: the keys are `_row`'s and the stored fields' names.
TIMELINE_NEWS = {
    "a drawn bar's size": ({"BAR": ["person_weeks", "end"]}, [], "loud"),
    "a drawn bar's status": ({"BAR": ["status"]}, [], "loud"),
    "a drawn bar's body": ({"BAR": ["body"]}, [], "none"),
    "a drawn bar's comment": ({"BAR": ["comments"]}, [], "none"),
    "a ticked box on a drawn bar": ({"BAR": ["body", "progress", "progress_text"]}, [], "none"),
    "a first thread on a drawn bar": ({"BAR": ["comments", "has"]}, [], "none"),
    "a record off the chart gains a bar": ({"ELSEWHERE": ["start", "end", "status"]}, [], "loud"),
    "a record off the chart, its body": ({"ELSEWHERE": ["body", "title"]}, [], "none"),
    "a task created": ({}, ["task-zzzzzz"], "loud"),
    "an issue created": ({}, ["issue-zzzzzz"], "none"),
    "a note created": ({}, ["note-zzzzzz"], "none"),
}


@pytest.mark.parametrize("name", list(TIMELINE_NEWS))
def test_the_timeline_says_so_when_what_it_draws_moves(others: dict[str, str], name: str):
    moved, came, said = TIMELINE_NEWS[name]
    drawn_ids = re.findall(r'<rect[^>]*data-id="([^"]+)"', others["timeline"])
    assert drawn_ids, "the timeline drew no bars, so nothing was asked about"
    named = {"BAR": drawn_ids[0], "ELSEWHERE": "task-zzzzzz"}
    moved = {named[key]: keys for key, keys in moved.items()}
    news = change(changed=sorted(moved), moved=moved, came=came)
    got = live(others["timeline"], f"return planNews({json.dumps(news)}, LIVE);")["value"]
    assert got == said


def test_the_timeline_says_so_when_a_bar_moves(others: dict[str, str]):
    drawn_ids = re.findall(r'<rect[^>]*data-id="([^"]+)"', others["timeline"])
    news = change(changed=[drawn_ids[0]], moved={drawn_ids[0]: ["start", "end"]})
    got = live(
        others["timeline"],
        "const unknown = planNews({unknown: true}, LIVE);"
        f"frame({json.dumps(news)});"
        "await settle();"
        "return {unknown, banner: !moved.hidden};",
    )["value"]
    assert got == {"unknown": "loud", "banner": True}, "a bar the chart draws moved in silence"


def test_help_never_says_the_plan_changed(others: dict[str, str]):
    """Run on the page's own registration. Help carries mermaid fences the node
    driver cannot load, so the call is lifted out of the served page and run on a
    page the driver can, which is the same `live(...)` text either way."""
    found = re.search(r"if \(typeof live === 'function'\) live\((\{judge: \(\) => 'none'\})\);",
                      others["help"])
    assert found, "Help does not register a page that is never about the plan"
    got = live(
        others["people"],
        f"live({found.group(1)});"
        f"const news = {json.dumps(change(changed=['task-1'], moved={'task-1': ['status']}))};"
        "frame(news); frame({unknown: true}); frame({commit: 'c', changed: []});"
        "await settle();"
        "return {banner: !moved.hidden, said: planNews(news, LIVE),"
        "        icon: planNews({about: 'icon', moved: {}, came: [], went: []}, LIVE)};",
    )["value"]
    assert got == {"banner": False, "said": "none", "icon": "none"}


def test_the_create_form_never_says_the_plan_changed(others: dict[str, str]):
    found = re.search(r"if \(typeof live === 'function'\) live\((\{judge: \(\) => 'none'\})\);",
                      others["new"])
    assert found, "/new does not register a page that is never about the plan"
    got = live(
        others["people"],
        f"live({found.group(1)});"
        f"const news = {json.dumps(change(changed=['task-1'], moved={'task-1': ['status']}))};"
        "frame(news); frame({unknown: true}); frame({commit: 'c', changed: []});"
        "await settle();"
        "return {banner: !moved.hidden, said: planNews(news, LIVE),"
        "        icon: planNews({about: 'icon', moved: {}, came: [], went: []}, LIVE)};",
    )["value"]
    assert got == {"banner": False, "said": "none", "icon": "none"}


def test_the_cycles_index_is_loud_only_for_a_cycle(others: dict[str, str]):
    found = re.search(r"live\((\{judge: news => \{.*?\n\}\})\);", others["cycles"], re.S)
    assert found, "the cycles index registers no judge"
    got = live(
        others["people"],
        f"const s = {found.group(1)};"
        "return {cycle: planNews({commit: 'b', changed: ['cycle-41'],"
        "          moved: {'cycle-41': ['starts_on']}, came: [], went: []}, s),"
        "        task: planNews({commit: 'b', changed: ['task-1'],"
        "          moved: {'task-1': ['status']}, came: [], went: []}, s),"
        "        unknown: planNews({unknown: true}, s),"
        "        bare: planNews({commit: 'b'}, s),"
        "        avatar: planNews({about: 'icon', changed: [], moved: {}}, s)};",
    )["value"]
    assert got == {"cycle": "loud", "task": "none", "unknown": "loud", "bare": "loud",
                   "avatar": "none"}


def test_people_redraw_a_new_icon_in_place_and_nothing_else_is_news(
    others: dict[str, str], drawn: str
):
    news = {"commit": B, "changed": [], "moved": {}, "came": [], "went": [], "about": "icon"}
    got = live(
        others["people"],
        "const before = [...document.querySelectorAll('tbody.person')];"
        "document.getElementById('pick').classList.contains('unset');"
        f"frame({json.dumps(news)});"
        "await settle();"
        "const mine = document.getElementById('pick');"
        "return {banner: !moved.hidden, art: mine.querySelectorAll('svg').length,"
        "        unset: mine.classList.contains('unset'),"
        "        same: before.every((row, i) =>"
        "          row === document.querySelectorAll('tbody.person')[i]),"
        "        fox: document.getElementById('pick-fox').getAttribute('aria-selected'),"
        "        other: planNews({commit: 'c', changed: ['task-1'],"
        "          moved: {'task-1': ['status']}, came: [], went: []}, LIVE)};",
        replies=[{"text": others["people after"]}],
        here="/people",
        own=True,
    )
    assert not got["calls"][-1]["url"].startswith("/api/news")
    got = got["value"]
    assert got["banner"] is False, "an icon change put up the banner"
    assert got["art"] == 1, "the new icon was not drawn"
    assert got["unset"] is False
    assert got["same"], "the rows were replaced, not just the marks"
    assert got["fox"] == "true"
    assert got["other"] == "none"


def test_people_with_an_unreadable_answer_get_the_banner(others: dict[str, str]):
    news = {"commit": B, "changed": [], "moved": {}, "came": [], "went": [], "about": "icon"}
    got = live(
        others["people"],
        f"frame({json.dumps(news)}); await settle(); return !moved.hidden;",
        replies=[{"status": 500, "text": "no"}],
        here="/people",
        own=True,
    )["value"]
    assert got is True


def test_people_given_a_page_that_is_not_theirs_get_the_banner(others: dict[str, str]):
    """A session that ran out answers 200 with the sign-in page: no roster in it, and
    swapping nothing in would have called the page up to date."""
    news = {"commit": B, "changed": [], "moved": {}, "came": [], "went": [], "about": "icon"}
    got = live(
        others["people"],
        f"frame({json.dumps(news)}); await settle(); return !moved.hidden;",
        replies=[{"text": "<!doctype html><title>Sign in</title><p>Sign in to continue</p>"}],
        here="/people",
        own=True,
    )["value"]
    assert got is True


# The record page: one record's own, signed in, and the same record after somebody
# else moved its status, which is what its quiet refresh fetches. `/detail` is the
# same template holding every record.
@pytest.fixture(scope="module")
def record_pages(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    path = tmp_path_factory.mktemp("live-record") / "plan.git"
    pygit2.init_repository(str(path), bare=True, initial_head="main")
    commit_directly(path, SEED, "seed the corpus")
    task = next(name for name in SEED if name.endswith(f"/{TASK}.md"))
    with TestClient(create_app(path, auth="dev", secret=SECRET)) as client:
        client.cookies.set(SESSION_COOKIE, sign_session(ANN, SECRET))
        # The plain box: Ace does not run in the driver, and the editor is not what
        # these are about.
        pages = {
            "record": client.get(f"/detail/{TASK}?editor=plain").text,
            "every": client.get("/detail").text,
            "slide": client.get(f"/detail/{TASK}?view=slide&editor=plain").text,
        }
        moved_on = SEED[task].replace("status: in_progress", "status: shaping")
        assert moved_on != SEED[task]
        commit_directly(path, SEED | {task: moved_on}, "somebody else moves it back to shaping")
        pages["shaping"] = client.get(f"/detail/{TASK}?editor=plain").text
        return pages


def article_of(page: str, record: str) -> str:
    """One record's article and nothing else, as the answer to a refresh: the driver
    overflows its stack parsing a whole record page, Ace and all."""
    found = re.search(rf'<article id="{record}".*?</article>', page, re.S)
    assert found, f"the page draws no article for {record}"
    return f"<!doctype html><html><body><main>{found.group(0)}</main></body></html>"


HILL = "(document.querySelector('#facts .read .hill') || {getAttribute: () => null})"


def test_editing_ignores_a_save_to_another_record(record_pages: dict[str, str]):
    news = change(changed=[OTHER], moved={OTHER: ["status", "body"], TASK: ["rollup"]})
    got = live(
        record_pages["record"],
        f"{ASKED} chooseView('edit');"
        f"frame({json.dumps(news)}); await settle();"
        "return {view: VIEW, banner: !moved.hidden, asked};",
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert got["view"] == "edit", "the page never opened a session, so this asked nothing"
    assert got["banner"] is False, "somebody else's save to another record was the banner"
    assert got["asked"] == [], "the page fetched itself while somebody was writing in it"


def test_editing_hears_its_own_record_changed(record_pages: dict[str, str]):
    news = change(changed=[TASK], moved={TASK: ["status"]})
    got = live(
        record_pages["record"],
        f"chooseView('both'); frame({json.dumps(news)}); await settle();"
        "return {view: VIEW, banner: !moved.hidden, said: moved.textContent || moved.innerHTML};",
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert got["view"] == "both"
    assert got["banner"] is True, "this record changed under the editor and nothing said so"
    assert "This was just changed by somebody else." in got["said"]


def test_editing_hears_a_comment_on_its_own_record_as_nothing(record_pages: dict[str, str]):
    """The comments panel redraws itself on `openproj:comments`; the banner over a
    thread somebody else opened would be noise about a document nobody changed."""
    news = change(moved={TASK: ["comments"]})
    got = live(
        record_pages["record"],
        f"chooseView('edit'); return {{writing: planNews({json.dumps(news)}, LIVE),"
        f" reading: (chooseView('view'), planNews({json.dumps(news)}, LIVE))}};",
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert got == {"writing": "none", "reading": "none"}


def test_reading_redraws_a_new_status_without_a_banner(record_pages: dict[str, str]):
    news = change(changed=[TASK], moved={TASK: ["status"]})
    got = live(
        record_pages["record"],
        f"{ASKED} chooseView('view');"
        f"const before = {HILL}.getAttribute('aria-label');"
        f"frame({json.dumps(news)}); await settle();"
        f"return {{view: VIEW, before, now: {HILL}.getAttribute('aria-label'),"
        " banner: !moved.hidden, asked,"
        " body: document.querySelector('.doc.read') === LANDING};",
        replies=[{"text": article_of(record_pages["shaping"], TASK)}],
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert got["view"] == "view"
    assert got["asked"] == [f"/detail/{TASK}?editor=plain"], "the page did not fetch itself"
    assert got["banner"] is False, "a new status on the record being read was the banner"
    assert got["before"].startswith("In progress"), got["before"]
    assert got["now"].startswith("Shaping"), f"the status was not redrawn: {got['now']}"
    assert got["body"], "the document was swapped as well as the facts"


_DERIVED_IN_CHROME = """
<script>
addEventListener('load', () => setTimeout(() => {
  const article = html => new DOMParser().parseFromString(html, 'text/html')
    .querySelector('article.record[id]');
  const here = document.querySelector('article.record[id]');
  const derived = box => [...box.querySelectorAll('aside.facts dt.derived')]
    .map(dt => dt.textContent.trim());
  const shaping = article(%(shaping)s);
  const again = article(%(again)s);
  // Read before the redraws, which move the fresh rows out of these copies.
  const wanted = [derived(shaping), derived(again)];
  const before = derived(here);
  const into = redrawRecord(here, shaping);
  const shaped = derived(here);
  const back = redrawRecord(here, again);
  window.REPORT = {before, shaped, after: derived(here), into, back, wanted,
    rows: [here.querySelectorAll('aside.facts dt').length,
           here.querySelectorAll('aside.facts dd').length]};
}, 300));
</script>
"""


def test_a_derived_row_the_plan_drops_leaves_the_page_in_chrome(
    record_pages: dict[str, str], tmp_path
):
    """`redrawRecord` takes the derived rows out and puts the fresh ones in, and the
    taking out had never run against a DOM that removes: `tests/js/drive.js` answers
    `remove()` by doing nothing. Asked of a browser, there and back again: a status
    moved back to shaping brings rows of its own, and moving it on must take them
    away rather than leave them stacked beside the ones that replace them."""
    from browser import chrome, in_a_live_page

    shaping, again = article_of(record_pages["shaping"], TASK), article_of(
        record_pages["record"], TASK
    )
    script = _DERIVED_IN_CHROME % {
        # Written `<\\/` in the script, or a `</script>` in a field would end it.
        "shaping": json.dumps(shaping).replace("</", "<\\/"),
        "again": json.dumps(again).replace("</", "<\\/"),
    }
    where = tmp_path / "record.html"
    where.write_text(record_pages["record"].replace("</body>", script + "</body>"))
    got, said = in_a_live_page(chrome(), where.as_uri(), "window.REPORT", tmp_path / "profile")
    assert got, f"the page reported nothing: {said}"
    assert got["into"] is True and got["back"] is True, "a redraw was refused"
    assert got["wanted"][0] != got["wanted"][1], "shaping draws the same derived rows"
    assert got["shaped"] == got["wanted"][0]
    assert got["after"] == got["wanted"][1] == got["before"], (
        f"the rows shaping brought were not taken away: {got['after']}"
    )
    assert got["rows"][0] == got["rows"][1], "a derived <dt> left without its <dd>, or the reverse"


def test_reading_says_so_when_the_body_changed(record_pages: dict[str, str]):
    news = change(changed=[TASK], moved={TASK: ["body"]})
    got = live(
        record_pages["record"],
        f"{ASKED} chooseView('view'); frame({json.dumps(news)}); await settle();"
        "return {banner: !moved.hidden, said: moved.textContent || moved.innerHTML, asked};",
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert got["banner"] is True, "the document being read changed and nothing said so"
    assert "This was just changed by somebody else." in got["said"]
    assert got["asked"] == [], "a body change was redrawn quietly as well as announced"


def test_reading_redraws_a_neighbour_named_in_a_chip(record_pages: dict[str, str]):
    """The parent is drawn on this page by its title, so a rename of it is news here
    and quiet; a record the page draws nowhere is not."""
    renamed = change(changed=[PITCH], moved={PITCH: ["title"]})
    elsewhere = change(changed=[OTHER], moved={OTHER: ["title"]})
    got = live(
        record_pages["record"],
        "chooseView('view');"
        f"return {{parent: planNews({json.dumps(renamed)}, LIVE),"
        f" other: planNews({json.dumps(elsewhere)}, LIVE), shown: LIVE.ids()}};",
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert PITCH in got["shown"], got["shown"]
    assert got["parent"] == "quiet"
    assert got["other"] == "none"


def test_a_change_heard_while_writing_is_redrawn_on_leaving(record_pages: dict[str, str]):
    """Writing, the facts beside the box are not news. They are still the reading view
    the session ends on, so what was held is redrawn on the way out rather than left."""
    news = change(changed=[PITCH], moved={PITCH: ["title"]})
    got = live(
        record_pages["record"],
        f"{ASKED} chooseView('edit'); frame({json.dumps(news)}); await settle();"
        "const writing = asked.length; chooseView('view'); await settle();"
        "return {writing, asked, banner: !moved.hidden};",
        replies=[{"text": article_of(record_pages["record"], TASK)}],
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert got["writing"] == 0, "the page fetched itself while somebody was writing in it"
    assert got["asked"] == [f"/detail/{TASK}?editor=plain"], "leaving left the facts behind"
    assert got["banner"] is False


def test_writing_after_a_quiet_redraw_of_this_record_says_the_form_is_behind(
    record_pages: dict[str, str],
):
    """The redraw swaps what is read, not the controls the fields are edited in, which
    hold the record as it was loaded. Opening them is when that matters."""
    news = change(changed=[TASK], moved={TASK: ["status"]})
    got = live(
        record_pages["record"],
        f"chooseView('view'); frame({json.dumps(news)}); await settle();"
        "const quiet = moved.hidden; chooseView('edit'); await settle();"
        "return {quiet, banner: !moved.hidden, said: moved.textContent || moved.innerHTML,"
        " spent: FORM_BEHIND === null};",
        replies=[{"text": article_of(record_pages["shaping"], TASK)}],
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert got["quiet"] is True, "the read view's redraw was the banner"
    assert got["banner"] is True, "the form opened on fields older than the page above it"
    assert "This was just changed by somebody else." in got["said"]
    assert got["spent"] is True, "the news that raised the banner is kept to raise it again"


def test_a_drawing_is_news_where_the_body_embeds_it(record_pages: dict[str, str]):
    news = {"commit": B, "changed": [], "came": [], "went": [], "about": "drawing"}
    got = live(
        record_pages["record"],
        "chooseView('view');"
        "LANDING.innerHTML = '<p><img src=\"/drawings/draw-0a0b0c.png?v=1\" alt=\"\"></p>';"
        f"const news = {json.dumps(news)};"
        "return {embedded: planNews({...news, drawing: 'draw-0a0b0c'}, LIVE),"
        " elsewhere: planNews({...news, drawing: 'draw-ffffff'}, LIVE)};",
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert got == {"embedded": "quiet", "elsewhere": "none"}


def test_every_record_on_one_page_registers(record_pages: dict[str, str]):
    """`/detail` is the record page's template holding the whole plan, read-only. Each
    record on it is a body it shows, so a body change anywhere is the banner, and a
    change of fields is redrawn from the page itself."""
    body = change(changed=[OTHER], moved={OTHER: ["body"]})
    field = change(changed=[OTHER], moved={OTHER: ["status"]})
    comment = change(moved={OTHER: ["comments"]})
    got = live(
        record_pages["every"],
        f"return {{body: planNews({json.dumps(body)}, LIVE),"
        f" field: planNews({json.dumps(field)}, LIVE),"
        f" comment: planNews({json.dumps(comment)}, LIVE)}};",
        here="/detail",
    )["value"]
    assert got == {"body": "loud", "field": "quiet", "comment": "none"}


def test_the_slide_view_hears_its_own_record_and_nothing_else(record_pages: dict[str, str]):
    """The slide editor is the record's address with `?view=slide`, drawn by its own
    renderer and with no redraw: its own record is the banner, another record is not."""
    other = change(changed=[OTHER], moved={OTHER: ["status", "body"]})
    own = change(moved={TASK: ["rollup"]})
    got = live(
        record_pages["slide"],
        f"frame({json.dumps(other)}); await settle(); const quiet = moved.hidden;"
        f"frame({json.dumps(own)}); await settle();"
        "return {quiet, banner: !moved.hidden,"
        f" comment: planNews({json.dumps(change(moved={TASK: ['comments']}))}, LIVE)}};",
        here=f"/detail/{TASK}",
    )["value"]
    assert got == {"quiet": True, "banner": True, "comment": "none"}


def every_article(page: str, extra: str = "") -> str:
    """`/detail` answered as its articles alone, plus `extra`: the driver overflows its
    stack on the whole page, and the articles are all the refresh reads."""
    found = re.findall(r'<article id="[^"]+".*?</article>', page, re.S)
    assert len(found) > 1, "the page holds one record or none, so this asks nothing"
    return f"<!doctype html><html><body><main>{''.join(found)}{extra}</main></body></html>"


NEW_ARTICLE = (
    '<article id="task-c0new0" class="record"><h1><span class="read">Fresh</span></h1>'
    '<p class="meta"><code>task-c0new0</code></p><div class="panes"><aside class="facts">'
    '<details class="factsfold" open><summary>1 field</summary><dl><dt>Status</dt>'
    '<dd><span class="read">shaping</span></dd></dl></details></aside><div class="main">'
    '<div class="doc read syntax"><p data-startline="1">New.</p></div></div></div></article>'
)


@pytest.mark.parametrize("came", [False, True], ids=["same records", "one more"])
def test_a_record_created_while_every_record_is_on_the_page_is_the_banner(
    record_pages: dict[str, str], came: bool
):
    """`/detail` draws a document per record and redraws the ones it already has. A
    record that came is one more document, which only a reload draws: taken as a
    quiet redraw, the page went on without it and said nothing."""
    news = change(changed=["task-c0new0"], came=["task-c0new0"])
    got = live(
        record_pages["every"],
        f"{ASKED} frame({json.dumps(news)}); await settle();"
        "return {said: planNews(" + json.dumps(news) + ", LIVE), asked, banner: !moved.hidden};",
        replies=[{"text": every_article(record_pages["every"], NEW_ARTICLE if came else "")}],
        here="/detail",
    )["value"]
    assert got["said"] == "quiet"
    assert got["asked"] == ["/detail"], "the page never fetched itself, so this drove nothing"
    assert got["banner"] is came, (
        "a record created elsewhere was passed over in silence" if came
        else "a redraw of the records already on the page put up the banner"
    )


def test_a_failed_fetch_after_a_session_opened_is_held_not_announced(
    record_pages: dict[str, str],
):
    """The redraw was asked for while reading; by the time it answers, somebody is
    writing, and the session's rule is that only this record's file is news."""
    news = change(changed=[PITCH], moved={PITCH: ["title"]})
    got = live(
        record_pages["record"],
        f"chooseView('view'); frame({json.dumps(news)}); chooseView('edit'); await settle();"
        "return {view: VIEW, banner: !moved.hidden, held: READ_HELD !== null};",
        replies=[{"status": 500, "text": "no"}],
        here=f"/detail/{TASK}?editor=plain",
    )["value"]
    assert got == {"view": "edit", "banner": False, "held": True}


DRAWING_NEWS = {"commit": B, "changed": [], "came": [], "went": [], "about": "drawing"}


def test_the_slide_view_redraws_a_drawing_its_slide_draws(record_pages: dict[str, str]):
    """The slide preview is drawn by the server with its pictures inlined as `data:`,
    so nothing on the page names the drawing by address: the slide's own text does,
    and the redraw is the server's, through `draw`."""
    inlined = '<div class="slide"><img src="data:image/png;base64,AAAA" alt=""></div>'
    got = live(
        record_pages["slide"],
        f"{ASKED} const restamped = []; refreshDrawing = path => restamped.push(path);"
        "document.getElementById('preview').innerHTML ="
        " '<img src=\"data:image/png;base64,AAAA\" alt=\"\">';"
        "document.getElementById('prose').value = 'Before.\\n\\n![](drawings/draw-0a0b0c.png)\\n';"
        f"const news = {json.dumps(DRAWING_NEWS)};"
        "const elsewhere = planNews({...news, drawing: 'draw-ffffff'}, LIVE);"
        "frame({...news, drawing: 'draw-0a0b0c'}); await settle();"
        "return {elsewhere, asked, restamped, banner: !moved.hidden,"
        " drawn: document.getElementById('preview').innerHTML};",
        replies=[{"json": {"html": inlined}}],
        here=f"/detail/{TASK}",
    )["value"]
    assert got["elsewhere"] == "none"
    assert got["asked"] == ["/api/slide/preview"], "the slide was not drawn again"
    assert got["drawn"] == inlined
    assert got["restamped"] == ["draw-0a0b0c"]
    assert got["banner"] is False


def test_a_drawing_is_found_by_its_path_wherever_and_however_a_page_draws_it(
    record_pages: dict[str, str],
):
    """`drawingImages` is the one answer to "does this page show drawing X", which three
    copies answered three ways. A `?v=` from an earlier save and an inlined picture's
    `data-src` are the same drawing; a name that only ends the same way is not."""
    got = live(
        record_pages["slide"],
        "document.querySelector('.doc.read').innerHTML ="
        " '<p><img src=\"/drawings/draw-0a0b0c.png?v=1\" alt=\"\"></p>'"
        " + '<p><img src=\"/drawings/xdraw-0a0b0c.png\" alt=\"\"></p>';"
        "document.getElementById('preview').innerHTML ="
        " '<img src=\"data:image/png;base64,AAAA\" data-src=\"/drawings/draw-111111.png\">';"
        "const before = document.querySelector('.doc.read img').getAttribute('src');"
        "refreshDrawing('draw-0a0b0c');"
        "return {linked: drawingImages('draw-0a0b0c').length,"
        " inlined: showsDrawing('draw-111111'), absent: showsDrawing('raw-0a0b0c'),"
        " before, after: document.querySelector('.doc.read img').getAttribute('src'),"
        " data: document.querySelector('#preview img').getAttribute('src')};",
        here=f"/detail/{TASK}",
    )["value"]
    assert got["linked"] == 1, "the ?v= of an earlier save hid the drawing, or a lookalike matched"
    assert got["inlined"] is True, "an inlined picture's own path was not read"
    assert got["absent"] is False
    assert got["after"] != got["before"] and "/drawings/draw-0a0b0c.png?v=" in got["after"]
    assert got["data"] == "data:image/png;base64,AAAA", "an inlined picture was re-addressed"


# What the deck is asked about, as `{name: news}`, and what it must answer. Each of the
# first three was 'none' while the deck registered `quiet: '*'` over its slides' ids, and
# each is a deck that went stale in front of the room: a slide edited (`slide` is no row
# key), the cycle's own goal or order, and work bet into the cycle (it has no slide yet).
DECK_NEWS = {
    "a slide edited": ({"changed": ["RECORD"], "moved": {"RECORD": ["slide"]}}, "quiet"),
    "a slide edited, told only in changed": ({"changed": ["RECORD"], "moved": {}}, "quiet"),
    "the cycle's goal": ({"changed": ["cycle-37"], "moved": {}}, "quiet"),
    "work bet in": ({"changed": ["task-zzzzzz"], "moved": {"task-zzzzzz": ["cycle"]}}, "quiet"),
    "work filed under a bet": (
        {"changed": ["task-zzzzzz"], "moved": {"task-zzzzzz": ["parent"]}},
        "quiet",
    ),
    "a bet renamed": ({"changed": ["UNDER"], "moved": {"UNDER": ["title"]}}, "quiet"),
    "another cycle": ({"changed": ["cycle-36"], "moved": {}}, "none"),
    "a record elsewhere": (
        {"changed": ["issue-zzzzzz"], "moved": {"issue-zzzzzz": ["body"]}},
        "none",
    ),
    "everything": ({"changed": [], "unknown": True}, "quiet"),
}


@pytest.mark.parametrize("name", list(DECK_NEWS))
def test_the_deck_hears_what_it_draws(pages: dict[str, str], name: str):
    news, said = DECK_NEWS[name]
    got = live(
        pages["deck"],
        # The fixture's one slide is its own bet; what a slide under a bet carries is
        # `test_a_slide_names_the_bet_it_is_under`'s (test_deck.py).
        "const slide = document.querySelector('#sheets .slide[data-at]');"
        "slide.dataset.under = 'pitch-zzzzzz';"
        "const swap = text => text.split('RECORD').join(slide.dataset.id)"
        ".split('UNDER').join(slide.dataset.under);"
        f"const news = JSON.parse(swap({json.dumps(json.dumps(news))}));"
        "return {said: planNews({commit: " + json.dumps(B) + ", came: [], went: [], ...news},"
        " LIVE), slide: slide.dataset.id, under: slide.dataset.under};",
        here="/deck/37",
    )["value"]
    assert got["slide"] and got["under"], "no slide on the deck is under a bet"
    assert got["said"] == said


def test_the_deck_redraws_a_drawing_it_inlines(pages: dict[str, str]):
    """The deck inlines every picture as `data:`, so only the path `_image` leaves in
    `data-src` says which drawing it is; without it a re-saved drawing stayed stale."""
    news = {"commit": B, "changed": [], "came": [], "went": [], "about": "drawing"}
    got = live(
        pages["deck"],
        "document.querySelector('#sheets .slide').innerHTML +="
        " '<img src=\"data:image/png;base64,AAAA\" data-src=\"/drawings/draw-0a0b0c.png\">';"
        f"const news = {json.dumps(news)};"
        "return {shown: planNews({...news, drawing: 'draw-0a0b0c'}, LIVE),"
        " elsewhere: planNews({...news, drawing: 'draw-ffffff'}, LIVE)};",
        here="/deck/37",
    )["value"]
    assert got == {"shown": "quiet", "elsewhere": "none"}
