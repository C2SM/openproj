# Plan news: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use
> superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** a page redraws itself after somebody else's save whenever that does
not get in the way, and says "the plan changed" only when something it draws
changed and it cannot redraw it.

**Architecture:** the server diffs `_row` per record (plus the body) between a
commit's parent and the commit, off the request path, and puts the result on the
plan-changed frame. One manager in the shell (`live`) owns the stream, the poll,
the catch-up and the decision. Each page registers once with what it shows, what
it can redraw quietly, what needs the banner, and its own `refresh`.

**Tech stack:** Python 3.12, FastAPI, pygit2, vanilla JS in Jinja templates,
node-driven page scripts (`tests/js/drive.js` via `run_js`), headless Chrome
(`tests/browser.py`) for the scroll claim.

**Spec:** `design/plan-news.md`. Read it first; this plan does not repeat its
reasons.

## Global constraints

- Work in `.worktrees/quiet-refresh`, branch `quiet-refresh`. Never at the root.
  No rebase, amend or force-push.
- Local tests: one file or a `-k` selection, never the whole suite, never two
  pytest processes at once. `uv run ruff check .` before every commit. The suite
  is CI's.
- No npm, no build step, no CDN, no new dependency.
- The plan-changed frame stays untyped (no `"t"`), and keeps `commit` and
  `changed` exactly as today.
- A frame without `moved` (old server, failed diff) and `{"unknown": true}` from
  the catch-up mean "everything changed".
- Defaults fail noisy: an unregistered page, an unknown frame, or a `refresh`
  that returns `false` puts up the banner.
- JS: through `esc` or `textContent` only. No `.replace(`/`.sub(` on pages in
  `render/*.py` or `web.py`.
- Commits: product-fact subject, body says why, ends with
  `🤖 Written by an agent on behalf of @jcanton`. No `Co-Authored-By`.
- Comments say why. Names, not line numbers, in comments and docs.

## Review Focus

1. Two saves landing within milliseconds: frames must reach pages in commit
   order, or a page redraws to the older one. Task 2 pins it.
2. A save by this tab: still never a banner, even though its frame now arrives
   after the response (later than today). Task 3 pins it.
3. A record moving into or out of the graph's filter by a status change: banner,
   never a silent relayout. Task 6 pins it.
4. A tab hidden across several saves, shown again: one catch-up, one decision,
   not a burst of refreshes. Task 3 pins it.
5. A table cell open while news arrives: the cell keeps its typing, and the
   refresh happens when the cell closes. Task 4 pins it.

---

### Task 1: What a commit moved, as the pages draw it

**Files:**

- Create: `src/openproj/render/news.py`
- Modify: `src/openproj/render/__init__.py` (re-export `news_between`)
- Test: `tests/test_news.py`

**Interfaces:**

- Produces: `news_between(before: Index, after: Index) -> dict` returning
  `{"moved": dict[str, list[str]], "came": list[str], "went": list[str]}`.
  `moved` keys are record ids, values sorted key names. Row keys come from
  `_row` (`render/rows.py`) for ids in both `before.plan` and `after.plan`.
  `"body"` is added for any id in both `before.records` and `after.records`
  whose `.body` differs (plan or not). An id with nothing moved is absent.
  `came`/`went` are sorted ids in `after.records` but not `before.records`, and
  the reverse, plus ids entering or leaving `.plan` (a kind switched on or off).

- [ ] **Step 1: Write the failing tests** in `tests/test_news.py`, building two
      indexes from the seed corpus (`load_repo(Path("seed"))`, `build_index`)
      with one record edited in memory:

  - `test_an_edit_to_one_record_moves_nothing_on_an_unrelated_one`: change a
    task's `priority`. `moved == {task: ["priority"]}`, `came == went == []`.
  - `test_a_ticked_box_moves_the_body_here_and_the_rollup_above`: tick one
    `## Progress` item in a leaf task with a sized parent.
    `"body" in moved[task]`, `moved[parent]` is non-empty and
    `"body" not in moved[parent]`.
  - `test_a_new_record_came_and_a_deleted_one_went`.
  - `test_an_issue_body_is_named_although_it_has_no_row`: an issue's body
    changed gives `moved[issue] == ["body"]`.
  - `test_the_same_index_twice_is_no_news`: `news_between(i, i)` is all empty.

- [ ] **Step 2: Run them and see them fail**

  Run: `uv run pytest tests/test_news.py -ra` Expected: ImportError on
  `news_between`.

- [ ] **Step 3: Implement `news_between`** in `render/news.py`. Compare rows
      with `==` key by key over the union of keys.

- [ ] **Step 4: Run them and see them pass.** Same command, all pass.

- [ ] **Step 5: Mutation check.** Drop the `body` comparison, run
      `-k ticked_box`, see it fail, put it back.

- [ ] **Step 6: Commit** (`uv run ruff check .` first).

### Task 2: The frame carries the news, after the response

**Files:**

- Modify: `src/openproj/store.py` (add `Store.parent`)
- Modify: `src/openproj/web.py` (`announce`, a news worker, `/api/news`, the
  four `about` callers)
- Test: `tests/test_web.py`

**Interfaces:**

- Consumes: `news_between` (Task 1), `_build_index_at(commit, drawn)` in
  `create_app`.
- Produces:
  - `Store.parent(commit: str) -> str | None`, the first parent.
  - `announce(commit: str, changed: list[str], about: dict | None = None)`
    returns at once. The frame
    `{"commit", "changed", "moved", "came", "went", **about}` is broadcast
    later, by one worker on the loop that takes announcements in order and
    builds both indexes in `asyncio.to_thread`. If the diff raises, it
    broadcasts the bare `{"commit", "changed", **about}` and logs.
  - `about` values: `{"about": "asset"}` (`/api/asset`), `{"about": "icon"}`
    (`/api/icon`), `{"about": "drawing", "drawing": <id>}` (both drawing
    routes).
  - `GET /api/news?since=<sha>` answers `news_between` between `since` and the
    head, plus `"commit": <head>`. A `since` the store does not have
    (`Store.has`), or not a 40-hex sha, answers `{"unknown": true}`. `since`
    equal to the head answers empty news.

- [ ] **Step 1: Write the failing tests** in `tests/test_web.py`:

  - `test_a_frame_names_what_the_save_moved` (pattern of
    `test_a_write_is_broadcast_to_everybody_watching`, `live_server`): after
    `save(TASK, {"priority": "high"})` the frame has
    `moved == {TASK: ["priority"]}` and `changed == [TASK]`.
  - `test_two_quick_saves_are_announced_in_the_order_they_landed`: two saves
    back to back, two frames, commits in save order.
  - `test_the_news_since_a_commit_is_what_moved_after_it` (`client`): `since` =
    the commit before a save; answers the save's `moved`.
  - `test_news_since_a_commit_nobody_has_is_unknown`: `"0"*40` and `"x"` both
    answer `{"unknown": true}`.
  - `test_an_upload_says_what_it_was`: the asset frame has `about == "asset"`.

- [ ] **Step 2: Run them and see them fail**

  Run:
  `uv run pytest tests/test_web.py -ra -k "frame_names or quick_saves or news_since or upload_says"`

- [ ] **Step 3: Implement.** The worker is an `asyncio.Queue` started with the
      app (the same lifespan the pusher hook uses) and stopped by `closing`.

- [ ] **Step 4: Run them and see them pass.** Then rerun
      `-k "broadcast_to_everybody or landing_is_announced"` to see the old frame
      tests still pass.

- [ ] **Step 5: Commit.**

### Task 3: One manager in the shell

**Files:**

- Modify: `src/openproj/render/shell.py` (the `{% if live %}` script holding
  `showMoved`, `onPlanNews`, `heardOf`, `readPile`)
- Test: `tests/test_live.py` (new)

**Interfaces:**

- Produces, as top-level functions in that script (so `run_js` can reach them):
  - `live(spec)`, called at most once per page. `spec` is
    `{ids?: () => string[], quiet?: string[] | '*', loud?: string[] | '*', refresh?: async news => boolean, judge?: news => 'loud'|'quiet'|'none', pollMs?: number}`.
    `loud` and `quiet` may also name `'came'` and `'went'`.
  - `planNews(news, spec) -> 'loud' | 'quiet' | 'none'`, pure. No spec: `'loud'`
    for any news. No `moved` in `news`, or `news.unknown`: every record and
    every key moved. `spec.judge`, when given, decides alone. Otherwise the keys
    of `news.moved[id]` for `id` in `ids()`, plus `'came'`/`'went'` when
    non-empty, are checked against `loud` first and then `quiet`. `news.about`:
    `'asset'` is `'none'`, `'icon'` is `'quiet'` for every page (the shell swaps
    the icon itself, by fetching its own URL and replacing `link[rel=icon]`
    and the nav's icon element), `'drawing'` goes to `judge` or else
    `'none'`.
  - The typed `{t: 'comments', record, commit}` frame is still dispatched as
    `openproj:comments`. It is also heard as
    `{commit, changed: [], moved: {[record]: ['comments']}, came: [], went: []}`,
    so a page drawing review counts with `quiet: '*'` refreshes. Its commit
    becomes the last head heard, so the poll does not ask about it again.
  - The stream, the health poll and the catch-up all feed one `hear(news)`: drop
    it if `movedOurs` has its commit, hold it while a write is in flight (as
    today), then `planNews`. `'loud'` shows the banner as today. `'quiet'` calls
    `spec.refresh(news)`, and `false` shows the banner. At most one refresh
    runs, and news arriving meanwhile is merged (union of `moved`, `came`,
    `went`) into one more call.
  - The health poll compares `health.head` with the last head heard. On a
    difference it fetches `/api/news?since=<last heard>` and hears that. This
    replaces `heardOf`'s banner with `changed: []`. The poll runs every
    `min(PILE_POLL_MS, spec.pollMs)`.
  - `window.SHOWING` is gone. Its four writers (`detail.py`, `table.py` twice,
    `cycles.py` twice) move to `ids` in Tasks 4 to 8. Until then the shell falls
    back to it if no `live` call was made.

- [ ] **Step 1: Write the failing tests** in `tests/test_live.py`, on
      `client.get("/help").text` through `run_js(..., page=True)`:

  - `test_a_page_that_registers_nothing_hears_every_change_as_loud`:
    `planNews({moved: {}, came: [], went: []}, null) === 'loud'`.
  - `test_a_key_the_page_draws_quietly_is_a_refresh`, `..._loudly_is_a_banner`,
    `..._on_a_record_it_does_not_show_is_nothing`.
  - `test_a_frame_without_moved_is_everything`.
  - `test_an_upload_is_never_news`.
  - `test_a_new_icon_is_swapped_without_a_banner` (`replies` answers the
    page fetch with a page carrying a different icon).
  - `test_a_comment_is_quiet_news_for_the_record_it_is_on`.
  - `test_a_save_from_this_tab_is_not_news_although_its_frame_comes_late`:
    dispatch `openproj:writing`, `openproj:wrote` with the sha, then feed the
    frame through `source.onmessage`. Banner stays hidden, refresh not called.
  - `test_news_during_a_refresh_is_one_more_refresh_not_three`: a `refresh` that
    awaits a promise the test resolves. Three frames meanwhile, then exactly two
    calls in all, and the second carries all three frames' `moved`.
  - `test_a_failed_refresh_puts_up_the_banner`.
  - `test_coming_back_asks_what_was_missed_once`: set the last heard head,
    answer `/api/health` with a new head and `/api/news` with one quiet record
    (`replies`). One refresh call, no banner.

- [ ] **Step 2: Run and see them fail.** `uv run pytest tests/test_live.py -ra`

- [ ] **Step 3: Implement** in `shell.py`, keeping `movedOurs`,
      `movedWriting`/`movedHeld`, `openproj:ours`, the bfcache and the
      hidden-tab handling.

- [ ] **Step 4: Run and see them pass.** Also rerun
      `tests/test_web.py -k "banner_ignores_the_landed_frame"`.

- [ ] **Step 5: Commit.**

### Task 4: The records table, the betting table and the deck register

**Files:**

- Modify: `src/openproj/render/table.py`, `src/openproj/render/cycles.py`,
  `src/openproj/render/deck.py`
- Test: `tests/test_live.py`

**Interfaces:**

- Consumes: `live` (Task 3).
- `/table`: `live({ids: () => Object.keys(DATA.rows), quiet: '*', refresh})`.
  `refresh` calls `refreshRows()` then `draw()`, except while a cell editor is
  open (`tbody.querySelector('td input, td select')`). Then it marks itself
  pending, returns `true`, and runs when the cell closes.
- Cycle page: `ids` = `cycle-N` plus the bet rows. `judge`: `'loud'` iff
  `cycle-N` is in `news.changed`. Otherwise `'quiet'` if anything it shows
  moved, else `'none'`. `refresh` is `betRefresh`. `betPoll` and its
  `setInterval` go, and `pollMs: 30000` takes their place.
- Deck: `quiet: '*'`, `ids` = the records with slides, `refresh` is its
  `refresh`. `asked`, `POLL_MS` and its interval go.

- [ ] **Step 1: Write the failing tests:**
      `test_the_table_redraws_somebody_elses_save_without_a_banner`,
      `test_the_table_waits_for_an_open_cell_and_then_redraws` (open a cell,
      hear news: no fetch; close it: one fetch to `/api/table.json`),
      `test_the_betting_table_redraws_without_a_banner`,
      `test_the_cycles_own_setup_changing_is_a_banner`,
      `test_the_deck_redraws_without_a_banner`, and
      `test_the_betting_table_and_the_deck_keep_no_timer_of_their_own` (no
      `betPoll`, no `POLL_MS` in the pages).
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them, then the files they touch:**
      `uv run pytest tests/test_table.py -ra -k "refresh or landed"`, then
      `uv run pytest tests/test_deck.py -ra -k refresh`, one after the other.
- [ ] **Step 5: Commit.**

### Task 5: The records list redraws its rows

**Files:**

- Modify: `src/openproj/render/records.py`
- Test: `tests/test_live.py`

**Interfaces:**

- `/`, `/issues`, `/notes`: `live({ids, quiet: '*', refresh})`, with `ids` from
  the rows' `data-id`. `refresh` fetches `location.pathname + location.search`
  as HTML, replaces `#records tbody`, reapplies the current sort (the sorter the
  page already has) and the search box's filter. It is held while the pointer or
  the focus is in `#records` (flags set on `pointerenter`, `pointerleave`,
  `focusin`, `focusout`), and runs on leaving. `came` is quiet here: a new
  record appears as a row.

- [ ] **Step 1: Write the failing tests:**
      `test_the_records_list_takes_a_new_record_without_a_banner`,
      `test_the_records_list_keeps_its_search_across_a_redraw`, and
      `test_the_records_list_waits_while_the_pointer_is_in_it` (dispatch
      `pointerenter`, hear news: no fetch; `pointerleave`: one fetch).
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run and see them pass.**
- [ ] **Step 5: Commit.**

### Task 6: The graph repaints in place, and says so when it cannot

**Files:**

- Modify: `src/openproj/render/graph.py`
- Test: `tests/test_live.py`

**Interfaces:**

- `live({ids: () => cy.nodes().map(n => n.id()), quiet: '*', loud: ['parent', 'depends_on', 'came', 'went'], refresh})`.
  Check `_row` for the key names that hold the parent and the dependencies, and
  use those.
- `refresh` fetches its own URL, reads the `#elements` JSON, and for each moved
  node compares `matches()` on the old and the new data. Any difference returns
  `false`, so the banner goes up. Otherwise it sets `node.data(newData)` and
  updates the style. It does not call `layoutSoon` or `relayout`.

- [ ] **Step 1: Write the failing tests:**
      `test_a_new_status_is_repainted_where_the_node_already_is` (a status
      change: banner hidden, the node's `data('status')` is the new one, no
      layout ran: count `relayout` calls by wrapping it in the expression),
      `test_a_new_parent_is_a_banner`, and
      `test_a_status_that_takes_a_node_out_of_the_filter_is_a_banner` (filter to
      one status, change a shown node away from it).
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run and see them pass.**
- [ ] **Step 5: Commit.**

### Task 7: Every other page registers, and a census holds them to it

**Files:**

- Modify: `src/openproj/render/timeline.py`, `src/openproj/render/cycles.py`
  (the index), `src/openproj/render/help.py`, the `/people` and `/new` renderers
- Test: `tests/test_injection.py` (census), `tests/test_live.py`

**Interfaces:**

- Timeline: `live({ids: <the ids with bars>, loud: '*'})`.
- `/cycles`:
  `live({judge: news => news.changed.some(id => id.startsWith('cycle-')) ? 'loud' : 'none'})`.
- Help, people, `/new`: `live({judge: () => 'none'})`.
- Census `test_every_page_registers_for_plan_news`, built like
  `test_every_page_route_is_gated_or_always_on`: every GET page route in
  `app.routes` serves HTML that calls `live(`, or is on a named list of pages
  with no event stream (static export, login). The record page is registered in
  Task 8, so add it to the list now and remove it there.

- [ ] **Step 1: Write the failing tests:** the census, and
      `test_the_timeline_says_so_when_a_bar_moves`,
      `test_help_never_says_the_plan_changed`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.** Delete the shell's `window.SHOWING` fallback once
      no page writes it.
- [ ] **Step 4: Run and see them pass.** Mutation check: remove `live(` from the
      timeline and watch the census name it.
- [ ] **Step 5: Commit.**

### Task 8: The record page, reading and editing, and where a reload lands

**Files:**

- Modify: `src/openproj/render/detail.py`
- Test: `tests/test_live.py`, `tests/test_editor.py` (the Chrome test)

**Interfaces:**

- `live({ids: () => SHOWN, judge, refresh})`, where `SHOWN` is what `showing`
  holds today, plus the ids the chips name (the builder's call in the spec,
  taken: a renamed blocker is then redrawn quietly).
- `judge(news)`:
  - Editing (`VIEW` is `'edit'` or `'both'`): `'loud'` iff the page's own record
    is in `news.changed`, else `'none'`.
  - Reading: `'loud'` iff `'body'` is in `news.moved[id]` for an id the page
    shows as a body. `'quiet'` iff anything in `SHOWN` moved or is in `changed`,
    or `news.about === 'drawing'` and the body embeds that drawing. Else
    `'none'`. A `moved` naming only `'comments'` is `'none'` here, because
    `openproj:comments` already refreshes the panel.
  - The same template serves `/detail` (every record) and the slide view
    (`?view=slide`), so both get this rule with no code of their own. Add one
    test that `/detail` registers.
- `refresh` in reading mode fetches its own URL and swaps the field box, the
  chips and the derived panels (progress, problems, hints, contains) by id. It
  leaves the body and `#comments` alone, and re-stamps `?v=` on any embedded
  drawing named in `news.drawing`.
- `keepView()` in reading mode stores
  `lineOfPixel(previewMap(), VIEW_PANE.scrollTop)` under `RESUMED_AT` and
  `'view'` under `RESUMED`. Load restores it with
  `VIEW_PANE.scrollTo(0, pixelOfLine(previewMap(), RESUMING_AT))`. Check that
  `VIEW_PANE` is the reading view's scroller in reading mode, and use the one
  that is. `freshen` calls `keepView()` before its `location.reload()`.

- [ ] **Step 1: Write the failing tests:**
  - `test_editing_ignores_a_save_to_another_record` (in node).
  - `test_editing_hears_its_own_record_changed`.
  - `test_reading_redraws_a_new_status_without_a_banner`.
  - `test_reading_says_so_when_the_body_changed`.
  - In `tests/test_editor.py`, after
    `test_the_banners_reload_lands_back_in_the_view_it_was_pressed_from`:
    `test_the_banners_reload_keeps_the_reading_view_where_it_was`. Chrome, with
    a long body, scroll the reading pane to a heading, press reload. The same
    heading is at the top of the pane, within one line.
- [ ] **Step 2: Run and see them fail.** The Chrome test alone:
      `uv run pytest tests/test_editor.py -ra -k keeps_the_reading_view`.
- [ ] **Step 3: Implement.** Remove the record page from the census's list.
- [ ] **Step 4: Run and see them pass.** Mutation check: make `keepView` return
      early in reading mode again and watch the Chrome test fail.
- [ ] **Step 5: Commit.**

### Task 9: Push, open the PR, serve a demo

- [ ] **Step 1:** Update `design/plan-news.md` where the build settled a
      left-to-the-builder item (key names, `SHOWN` with chips). Add a line to
      `design/QUEUE.md` naming the pages a reload still sends to the top (the
      spec's non-goal says to say so).
- [ ] **Step 2:** `uv run ruff check .`, commit,
      `git push -u origin     quiet-refresh`, `gh pr create --base main`. Short
      house-style description, ending with the footer.
- [ ] **Step 3:** While CI runs, serve a demo plan from the worktree
      (`uv run openproj demo`) for jcanton to try in two tabs. Merge only on his
      word.
- [ ] **Step 4:** Read CI. A red group: reproduce the one test with `-k`, fix,
      push.

🤖 Written by an agent on behalf of @jcanton
