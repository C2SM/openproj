# Review comments — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans
> to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** comment on, and suggest replacements for, spans of a record's body and
whole records, stored as a git sidecar per record.

**Architecture:** a pure module `src/openproj/comments.py` owns the file format,
the operations on it, anchoring and the three-way merge. The store's `_merge`
dispatches `comments/*.yaml` to it, so writes and the deferred-push replay
agree. The server reads comments beside records into `Index`, renders highlights
inside markdown-it as tokens, and draws a panel server-side. The page's JS only
posts and swaps server-rendered fragments, so there is one escaping boundary
(Python) and one anchoring implementation (Python).

**Tech stack:** Python 3.12, FastAPI, pygit2, ruamel.yaml (rt), pydantic,
markdown-it-py, vendored Ace, Yjs room (`coedit.py`).

**Spec:** `design/review-comments.md`. Read it first; this plan does not repeat
its reasons.

## Global constraints

- Work in `.worktrees/review-comments`, branch `review-comments`. Never at the
  root. No rebase, amend or force-push.
- Local tests: one file or a `-k` selection, **never the whole suite**, never
  two pytest processes at once. `uv run ruff check .` before every commit. The
  suite is CI's.
- No npm, no build step, no CDN. No new dependency.
- No `.replace(`/`.sub(` in `render/` or `web.py`
  (`test_no_page_is_assembled_by_substitution`).
- Every store write outside `_commit_room` is the first argument of
  `_write_or_refuse` (`test_no_write_route_escapes_the_refusal`).
- Commit messages built from server-minted ids and fixed words only, never wire
  keys or values.
- New colours: one token derived with `color-mix` from an existing token (as
  `--row-hover` is), or defined in all four blocks in `shell.py`.
- Copy through `HUMAN` (`render/tokens.py`). Controls named; live region via
  `announce()`.
- Commits: subject a fact about the product; body says what and why; last line
  `🤖 Written by an agent on behalf of @jcanton`, preceded by the
  `Claude-Session:` line. No `Co-Authored-By`.
- Ids: thread `t` + 7 lowercase hex, comment `c` + 7 hex,
  `ID = re.compile(r"\A[tc][0-9a-f]{7}\Z")`, minted with `secrets.token_hex`.
- `CONTEXT = 32` characters of `before`/`after`.
- `MAX_COMMENT_BYTES = MAX_BODY_BYTES // 8`, imported from `model`, never
  written as a number.

## Review focus

1. **A quote or a selection beside an emoji or an accented letter.** All offsets
   stay in Python strings; nothing crosses the wire as an integer offset. Pinned
   in Task 1 and Task 6.
2. **Two people, or a CLI push and a browser, commenting on one record at
   once.** Both comments survive; the file still parses. Pinned in Task 2.
3. **Hostile text in every comment field and in URL ids** (`</script>`,
   `x onmouseover=alert(1) y`, every marker, `../`). Pinned in Task 4 (ids) and
   Task 11 (census).
4. **A comments file hand-edited broken, nested, or for a record that does not
   exist.** Named on every page and by `openproj check`; the record and its
   other pages unaffected. Pinned in Task 3.
5. **A selection across bold, a link, a code span, list items or table cells, or
   inside a body with `<!-- -->` guidance.** Maps to the exact source or is
   refused with a sentence; never approximate. Pinned in Task 6.

---

### Task 1: the file, its operations, anchoring

**Files:**

- Create: `src/openproj/comments.py`
- Create: `tests/test_comments.py`

**Interfaces — produces:**

- `COMMENTS_DIR = "comments"`; `comments_path(record_id: str) -> str` returns
  `f"comments/{record_id}.yaml"`.
- pydantic models, permissive (`status`-style plain `str` where a vocabulary
  exists):
  `Anchor(commit: str, quote: str, before: str = "", after: str = "", line: int, column: int)`,
  `Comment(id: str, by: str, at: datetime, body: str, edited: datetime | None = None)`,
  `Resolution(by: str, at: datetime, how: str)`,
  `Thread(id: str, anchor: Anchor | None = None, suggestion: str | None = None, resolved: Resolution | None = None, comments: list[Comment])`,
  `Comments(threads: list[Thread] = [])`.
- `parse_comments(text: str) -> Comments`; raises on anything that is not that
  shape (the caller wraps it in `readable`).
- Operations, each `(text: str | None, ...) -> str`, round-tripping through
  `model._round_trip_yaml()` so untouched threads keep their bytes; unknown ids
  raise `LookupError`: `add_thread(text, thread)`,
  `add_reply(text, thread_id, comment)`,
  `edit_comment(text, comment_id, body, when)` (sets `edited`),
  `edit_suggestion(text, thread_id, suggestion, when)` (open threads only, else
  `ValueError`), `resolve(text, thread_id, resolution)`,
  `delete_comment(text, comment_id)` (an opening comment deletes its thread; the
  last thread deleted leaves `threads: []`).
- `mint(prefix: Literal["t", "c"]) -> str`.
- `anchor_for(body: str, start: int, end: int, commit: str) -> Anchor` — `line`
  1-based, `column` 1-based in code points.
- `locate(anchor: Anchor, body: str) -> tuple[int, int] | None`: all exact
  occurrences of `quote`; one → it; several → those whose `before` is a suffix
  of the text before and `after` a prefix of the text after (fall back to all if
  none match); still several → nearest to `line`, then `column`; none → `None`.
- `unique_span(body: str, quote: str) -> tuple[int, int] | str` — the CLI's and
  the API's "exactly once" check; returns the span or the sentence to show
  ("that text is not in the record" / "that text appears 3 times; quote more of
  it").
- `Located(thread: Thread, state: Literal["open", "outdated", "resolved", "whole"], span: tuple[int, int] | None)`
  and `located(comments: Comments, body: str) -> list[Located]`, ordered: whole
  record, open by `span[0]`, outdated, resolved.
- `open_count(comments: Comments) -> int` (unresolved threads, outdated
  included).

- [ ] **Step 1: Write the failing tests** in `tests/test_comments.py`:
      `test_a_file_round_trips_untouched_threads_byte_for_byte` (add a reply to
      thread 2 of a hand-formatted file with a YAML comment and odd spacing in
      thread 1; thread 1's lines are identical),
      `test_deleting_an_opening_comment_deletes_its_thread`,
      `test_a_suggestion_cannot_be_edited_once_resolved`,
      `test_an_unknown_id_is_a_lookup_error`,
      `test_locate_finds_a_unique_quote`,
      `test_locate_picks_between_repeats_by_context`,
      `test_locate_falls_back_to_the_nearest_line`,
      `test_locate_answers_none_when_the_quote_is_gone`,
      `test_a_quote_beside_an_emoji_round_trips` (body `"👍 done — ok"`, anchor
      on `"done"`, `column == 3`, `locate` returns the span whose slice is
      `"done"`), `test_unique_span_names_the_count`,
      `test_located_orders_whole_open_outdated_resolved`,
      `test_parse_refuses_a_list_and_a_thread_without_comments`.
- [ ] **Step 2: Run** `uv run pytest tests/test_comments.py -q` → fails on
      import.
- [ ] **Step 3: Implement** `comments.py`.
- [ ] **Step 4: Run** the same → passes. `uv run ruff check .` → clean.
- [ ] **Step 5: Add the new file to `.test_durations`** so
      `test_the_durations_table_still_knows_what_the_suite_is_made_of` holds
      until Task 13 measures it: a short script that runs
      `uv run pytest --collect-only -q tests/test_comments.py` and writes each
      node id with `0.05`. Commit.

### Task 2: the store merges comment files by thread

**Files:**

- Modify: `src/openproj/store.py` (`_merge`, ~711)
- Modify: `src/openproj/comments.py` (add `merge_comments`)
- Test: `tests/test_comments.py`

**Interfaces — produces:**
`merge_comments(base: str, mine: str, theirs: str) -> tuple[str | None, str | None]`
— the delta from `base` to `mine` (threads added, comments added, fields
changed, comments deleted) is replayed as Task 1 operations onto `theirs`' text.
A field changed differently on both sides, or a comment deleted on one side and
edited on the other, returns `(None, sentence)` naming the thread. The result is
parsed before it is returned.

- [ ] **Step 1: Failing tests:**
      `test_two_new_threads_from_two_writers_both_survive` (through
      `Store.write_all` against a stale base, `outcome == "merged"`, both
      threads in the committed file, file parses),
      `test_a_resolve_and_a_reply_on_one_thread_both_survive`,
      `test_two_edits_of_one_comment_refuse`,
      `test_the_replay_merges_comments_the_way_a_write_does` (call
      `store._verdict("comments/x.yaml", base, mine, theirs)` and assert it
      equals `merge_comments(...)`),
      `test_a_record_file_still_merges_as_before`. Use `commit_directly` from
      `test_store` for the repo.
- [ ] **Step 2: Run** them → the first fails with ruamel's "expected a single
      document" or a committed `---\n{}` file.
- [ ] **Step 3:** in `_merge`, before `_split`:
      `if path.startswith(f"{COMMENTS_DIR}/"): return merge_comments(base, mine, theirs)`.
      `_verdict`'s signature does not change.
- [ ] **Step 4: Run** → passes; also
      `uv run pytest tests/test_store.py -q -k merge`. Commit.

### Task 3: reading comments, beside records

**Files:**

- Modify: `src/openproj/comments.py` (add `comment_paths_in`)
- Modify: `src/openproj/web.py` (`_comments_at` near `_records_at` ~937;
  `_build_index_at` ~2404)
- Modify: `src/openproj/index.py` (`Index.comments`, `build_index(comments=)`)
- Modify: `src/openproj/model.py` (`load_repo` ~2759)
- Modify: `src/openproj/cli.py` (`_check` ~931: orphan warning)
- Test: `tests/test_comments.py`

**Interfaces — produces:**

- `comment_paths_in(paths: Iterable[str]) -> tuple[list[str], list[Unreadable]]`
  — `comments/<x>.yaml` only; anything nested below `comments/`, or a non-yaml
  file in it, is one `Unreadable` saying where the file should be.
- `Index.comments: dict[str, Comments]` keyed by record id (the filename stem);
  `build_index(..., comments: dict[str, Comments] | None = None)`.
- `_comments_at(store, commit) -> tuple[dict[str, Comments], list[Unreadable]]`,
  parse cached by `(blob_id, path)` like `_PARSED`; its `Unreadable`s join
  `unreadable=` in `_build_index_at`.
- `model.load_comments(root: Path) -> tuple[dict[str, Comments], list[Unreadable]]`,
  a sibling of `load_repo` (whose three-tuple stays). `_check`, `render` and
  `_demo` call it and pass `comments=` to `build_index`.
- `openproj check`: a comments file whose id is not a record prints
  `warning: comments/<id>.yaml: these comments are on a record that is not in the plan`.

- [ ] **Step 1: Failing tests:**
      `test_a_broken_comments_file_costs_that_file_and_nothing_else` (commit
      `comments/task-c00001.yaml` holding `threads: [`; every route in
      `test_gitdoor.ROUTES` answers 200 and `unreadable_in` names it on every
      HTML route), `test_a_nested_comments_file_is_named_not_read`,
      `test_check_names_a_broken_comments_file_as_a_blocker`,
      `test_check_warns_about_comments_on_a_missing_record`,
      `test_index_carries_the_comments_of_each_record`.
- [ ] **Step 2: Run** → fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → pass; `uv run pytest tests/test_gitdoor.py -q` (one
      file). Commit.

### Task 4: the write API

**Files:**

- Modify: `src/openproj/web.py` (new routes beside `PATCH /api/record`)
- Modify: `src/openproj/render/shell.py` (`onPlanNews`: re-dispatch
  `{t:"comments"}` as `CustomEvent('openproj:comments', {detail})`, like
  `landed`)
- Test: `tests/test_comments.py`

**Routes** (all: `writer(request)`, `_sent`, `_base_in`, `_path_for` for the
record, ids checked against `ID` → 404, bodies ≤ `MAX_COMMENT_BYTES` → 413, the
new comments text parsed before writing → 422,
`_write_or_refuse(store.write, …)` or `write_all`, answer
`_result(written, base)` plus `"open": n`; after a commit
`broadcast({"t": "comments", "record": id, "commit": sha})`, not `announce`, so
other tabs refresh the panel instead of showing "changed by somebody else"):

| Route                                                | Body                                                | Commit message                  |
| ---------------------------------------------------- | --------------------------------------------------- | ------------------------------- |
| `POST /api/comments/{record_id}/anchor`              | `base_commit, selected, before, startline, endline` | none — answers an `Anchor` dict |
| `POST /api/comments/{record_id}`                     | `base_commit, body, anchor?, suggestion?`           | `{id}: comment`                 |
| `POST /api/comments/{record_id}/{thread_id}/reply`   | `base_commit, body`                                 | `{id}: reply`                   |
| `PATCH /api/comments/{record_id}/{comment_id}`       | `base_commit, body?` or `suggestion?` (thread id)   | `{id}: comment edited`          |
| `POST /api/comments/{record_id}/{thread_id}/resolve` | `base_commit`                                       | `{id}: comment resolved`        |
| `DELETE /api/comments/{record_id}/{comment_id}`      | `base_commit`                                       | `{id}: comment deleted`         |
| `POST /api/comments/{record_id}/{thread_id}/accept`  | `base_commit`                                       | `{id}: suggestion accepted`     |
| `GET /api/comments/{record_id}`                      | —                                                   | answers `{panel, body, open}`   |

- `POST …/{record_id}` with an `anchor` re-checks it with `locate` against the
  body at `base_commit` and refuses (422) unless it resolves to the anchor's own
  `line`/`column`; a suggestion without an anchor is a 422.
- `accept`: 409 `"{who} is editing this record; accept after they save."` when
  `rooms.get(record_id)` has people; 409 when `locate` on the current body is
  `None`; else one `write_all` of the patched record (body spliced at the span,
  through `_patched`) and the resolved comments file, message plus
  `\n\nCo-authored-by: {login} <{store.address(login)}>` for the suggester when
  not the accepter; `announce(commit, [record_id])` too, since the record
  changed.
- `GET` renders with Task 7's functions at `plan_now()`; `panel` and `body` are
  server-rendered HTML.

- [ ] **Step 1: Failing tests** (`client`/`repo_path` pattern from
      `test_web.py`): one per route's happy path asserting the committed file
      and the fixed message; `test_comment_routes_refuse_an_id_that_is_not_one`
      (`../x`, `T1234567`, `c123` → 404);
      `test_a_comment_cannot_forge_a_trailer` (body containing
      `\n\nCo-authored-by: Mallory <m@x>`; the commit message is exactly
      `task-c00001: comment`); `test_accept_credits_the_suggester`;
      `test_accept_refuses_an_outdated_suggestion`;
      `test_accept_refuses_while_a_room_is_open` (open a room with
      `test_coedit.open_room`); `test_an_oversized_comment_is_413`;
      `test_anyone_may_delete_anyones_comment`;
      `test_a_signed_out_reader_cannot_comment` (401).
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass;
      `uv run pytest tests/test_writes.py -q -k refusal` (holds the
      `_write_or_refuse` rule). Commit.

### Task 5: a record's comments follow it

**Files:** Modify `src/openproj/web.py` (`remove` ~4439, `rekind` ~3886),
`src/openproj/cli.py` (`_rekind` ~557). Test: `tests/test_comments.py`.

- Delete: add `comments_path(x): None` to `files` for the record and every
  doomed id, only where the file exists at `base`.
- Rekind: `comments_path(new_id): text, comments_path(old_id): None` when it
  exists, in the same `write_all`; `openproj rekind` the same.
- Promotion: untouched.

- [ ] **Step 1: Failing tests:**
      `test_deleting_a_record_deletes_its_comments_in_the_same_commit`,
      `test_changing_kind_moves_the_comments_in_the_same_commit`,
      `test_the_cli_rekind_moves_the_comments`,
      `test_promotion_leaves_the_comments_on_the_source`.
- [ ] **Steps 2–4:** run → fail, implement, run → pass. Commit.

### Task 6: from rendered text to source, and back

**Files:**

- Modify: `src/openproj/render/markdown.py`
- Modify: `src/openproj/model.py` (beside `without_comments`)
- Test: `tests/test_comments.py`

**Interfaces — produces:**

- `model.without_comments_mapped(body: str) -> tuple[str, Callable[[int], int]]`
  — the stripped text, and a function from a stripped offset to the raw offset.
  Same `_COMMENT`/`_FENCED` pass as `without_comments`, which becomes
  `without_comments_mapped(body)[0]`.
- `markdown.text_pieces(body: str, first_line: int, last_line: int) -> list[Piece]`
  where `Piece(text: str, start: int, end: int)` is a rendered text run and its
  raw-body span. Built by parsing with `_MD.parse`, walking `inline` tokens in
  blocks whose `map` falls in the range, locating each `text`/`code_inline`
  child's content in the inline token's source by a forward cursor search, and
  translating through `without_comments_mapped`. A child that cannot be located
  ends the walk for that block (its pieces are left out).
- `markdown.span_for(body, first_line, last_line, selected, before) -> tuple[int, int] | str`
  — joins pieces, collapses `\s+` to one space on both sides, finds
  `before[-CONTEXT:] + selected` exactly once, maps back to raw offsets;
  otherwise the sentence
  `"That selection can't be matched to the text — select within one paragraph or list item."`.
- Highlights:
  `_markdown(text, links, assets=None, marks: Sequence[tuple[int, int, str]] = ())`
  and `_body_html(record, links, marks=())`; a core rule
  `openproj_comment_marks` (pushed after `openproj_mentions`) reads
  `env["marks"]` and wraps every text piece overlapping a mark in `html_inline`
  tokens `Markup('<mark class="cm" data-thread="{}">').format(id)` / `</mark>`,
  splitting text tokens at the boundaries, so a mark across bold is several
  `<mark>`s and nesting stays valid. Uses the same piece walk as `text_pieces`.
  A mark that cannot be placed is skipped; rendering never fails because of a
  mark.

- [ ] **Step 1: Failing tests:** `test_a_selection_across_bold_maps_to_source`
      (`"foo **bar** baz"`, selected `"foo bar"` → `"foo **bar**"`),
      `test_a_selection_in_a_link_maps_to_the_link_text`,
      `test_a_selection_in_a_code_span`,
      `test_a_selection_inside_a_list_item_and_a_table_cell`,
      `test_a_selection_below_an_html_comment_maps_to_the_raw_body`,
      `test_a_selection_beside_an_emoji_maps_to_source`,
      `test_an_ambiguous_selection_is_refused_with_a_sentence`,
      `test_a_mark_across_bold_is_split_into_valid_markup` (parse with
      `pages.tags` / a real parser, each `<mark>` closes inside its parent),
      `test_a_mark_that_cannot_be_placed_does_not_break_the_page`.
- [ ] **Steps 2–4:** run → fail, implement, run → pass;
      `uv run pytest tests/test_injection.py -q -k substitution`. Commit.

### Task 7: the panel, server side

**Files:**

- Create: `src/openproj/render/comments.py`
- Modify: `src/openproj/render/detail.py` (`render_detail` ~4974, `_DETAIL`
  template ~1616, row dict ~5039)
- Modify: `src/openproj/render/styles.py` (`_DETAIL_STYLE`,
  `_RECORD_ON_A_PHONE`)
- Modify: `src/openproj/render/tokens.py` (`HUMAN` entries for the states)
- Modify: `src/openproj/web.py` (`detail()` ~3105 passes `signed_in`, already
  does; comments come off `index`)
- Test: `tests/test_comments.py`

**Interfaces — produces:**
`comments_panel(record_id: str, threads: list[Located], links: Links, may_write: bool) -> Markup`
(autoescaped Jinja, comment bodies through `_markdown` so mentions chip), and
`marks_of(threads: list[Located]) -> list[tuple[int, int, str]]`.

- Panel is a third child of `.panes`,
  `<section id="comments" aria-label="Comments" hidden>`, placed in a third grid
  column inside `@container (min-width: 56rem)`; below that and on a phone
  (`PHONE`) it stacks after `.main`. Hidden in full page (the existing
  `.panes > :not(.main)` rule). Toggle button in the record's commit bar:
  `Comments 3` (`data-keys="comments"`), `aria-expanded`.
- Card: quote (for span threads) as a `<blockquote>`, comments with author, date
  and "edited", a suggestion as a two-line diff (`- quote` / `+ suggestion`),
  buttons Reply / Edit / Delete / Resolve / Accept (Accept only on an open,
  anchored thread with a suggestion). Outdated: "Outdated — as of `<sha7>`, line
  14", no link. Resolved folded under `<details>` "N resolved".
- Highlight colour:
  `--comment-mark: color-mix(in srgb, var(--accent) 22%, transparent)` in bare
  `:root` only (derived, like `--row-hover`).

- [ ] **Step 1: Failing tests:**
      `test_the_record_page_draws_the_panel_and_its_marks` (seed a comments
      file; parse the page; one `mark.cm[data-thread]` per anchored open thread,
      the toggle reads `Comments 2`),
      `test_an_outdated_thread_shows_its_quote_and_no_link`,
      `test_resolved_threads_are_folded`,
      `test_a_reader_sees_threads_but_no_buttons`.
- [ ] **Steps 2–4:** run → fail, implement, run → pass. Commit.

### Task 8: the panel, in the page

**Files:**

- Modify: `src/openproj/render/comments.py` (`_COMMENTS_JS`, inlined by
  `render_detail` when served)
- Modify: `src/openproj/render/keys.py`
  (`Key("comment", "Comment on the selection", "page", ("c",), own=True)`,
  `Key("comments", "Show comments", "page", ("Shift+C",), own=True)` — check
  neither letter is taken)
- Test: `tests/test_comments.py` (node via `test_injection.run_js`), browser
  check in Task 12

Behaviour (all fetches through the shell's existing helpers; refusals shown via
`refusal()`; every outcome `announce()`d):

- Selecting text inside `.doc.read` shows a small control at the selection with
  **Comment** and **Suggest**; `c` does the same for a keyboard selection.
  Startline/endline from the nearest `[data-startline]` ancestors; `before` is
  up to `CONTEXT` characters of the block's text before the selection.
- Comment/Suggest calls `…/anchor` first; Suggest prefills its textarea with the
  returned `quote`. Posting sends the returned anchor.
- After any write, `GET /api/comments/{id}` and replace the panel's and
  `.doc.read`'s children with the returned HTML (server markup; the same
  escaping boundary as the page itself). The same on `openproj:comments` for
  this record from another tab.
- Clicking a `mark.cm` opens the panel and focuses its card; clicking a card's
  quote scrolls to and flashes the first mark (no animation beyond the shell's
  reduced-motion reach).

- [ ] **Step 1: Failing tests:**
      `test_posting_a_comment_swaps_in_the_servers_panel` (drive with `replies`
      for anchor, post and GET), `test_a_refused_selection_says_why` (anchor
      answers 422), `test_suggest_prefills_the_markdown_source`.
- [ ] **Steps 2–4.** Commit.

### Task 9: the panel in the editor; accept into the draft

**Files:**

- Modify: `src/openproj/render/comments.py`, `src/openproj/render/editor.py`
  (Ace line markers), `src/openproj/render/detail.py` (`save()` ~3354 sends
  `accepts`)
- Modify: `src/openproj/coedit.py` (`Room.accepts`)
- Modify: `src/openproj/web.py` (`coedit_socket` frame `"accept"`;
  `_commit_room` ~5264; `save` PATCH ~3772 reads `accepts`)
- Test: `tests/test_comments.py`, using `test_coedit.Session`

**Interfaces — produces:**

- `Room.accepts: dict[str, Thread]`, cleared in `Room.settled`.
- `comments.accepted_in(thread: Thread, committed: str, body: str) -> bool` —
  for a non-empty suggestion,
  `body.count(suggestion) > committed.count(suggestion)`; for an empty one,
  `body.count(quote) < committed.count(quote)`.
- Frame `{"t": "accept", "thread": id}` → server loads the thread from the
  comments file at `room.base`, checks it is open, anchored and has a
  suggestion, stores it in `room.accepts`; else `{"t": "refused", "why"}` to
  that connection.
- `_commit_room`: if any `room.accepts` pass
  `accepted_in(thread, room.committed, body)`, write
  `write_all({room.path: content, comments_path(id): resolved})` instead of
  `write`, with each suggester added to the `Co-authored-by` lines; the failing
  ones are dropped. Still synchronous, still no `await` between the snapshot and
  `room.settled`.
- PATCH `save`: `accepts: [thread ids]` in the payload, the same check against
  the stored body at `base`, the same `write_all`.
- Editor: the panel is shown in `view-edit` and `view-both`. Accept there
  splices the suggestion into `SURFACE` at the quote, refused in the card when
  `SURFACE.text()` holds the quote other than exactly once ("the quoted text has
  changed in your draft"), then sends the frame (or remembers the id for the
  PATCH). The card shows "Accepted — lands with your next save". Reply, resolve,
  edit and delete post as in the read view. New threads cannot be started from
  the editor.
- Ace: `session.addMarker(new Range(l0, 0, l1, 1), "cm-line", "fullLine")` for
  each open anchored thread's lines as of the last save; markers are redrawn
  when the panel refreshes.

- [ ] **Step 1: Failing tests:**
      `test_an_accept_in_the_room_lands_with_the_text_in_one_commit` (Session
      types the suggestion, sends `accept`, saves; one commit holds both files;
      trailer names the suggester),
      `test_an_accept_undone_before_the_commit_leaves_the_thread_open`,
      `test_an_accept_through_patch_lands_with_the_save`,
      `test_an_accept_frame_for_a_resolved_thread_is_refused`.
- [ ] **Steps 2–4:** run with `-k accept` only → fail, implement, pass;
      `uv run pytest tests/test_coedit.py -q -k "save or commits"` (selection,
      not the file). Commit.

### Task 10: counts and `has:comments`

**Files:** Modify `src/openproj/index.py` (`query_fields` ~1372),
`src/openproj/query.py`, `src/openproj/render/controls.py` (`_QUERY_JS`:
`QUERY_FIELDS`, `queryFields`), `src/openproj/render/rows.py` (`_row` ~235:
`"comments": n`), `src/openproj/render/table.py` (`shown` ~680: badge after the
title link), `src/openproj/render/cycles.py` (`_bet_row` ~2686 and the
`td.betname` cell, badge outside the `<a>`), `src/openproj/render/records.py`
(`_record_row` mirrors `query_fields`). Test: `tests/test_comments.py`,
`tests/test_search.py` (`test_the_two_field_lists_are_the_same` must still
hold).

- `fields["has"] = ["comments"] if open_count > 0 else []`; `has` is added to
  both field lists.
- Badge: `<span class="cm-count" aria-label="2 open comments">2</span>`, only
  when > 0.

- [ ] **Step 1: Failing tests:**
      `test_has_comments_finds_records_with_open_threads` (Python `evaluate`),
      `test_the_table_row_carries_the_open_count`,
      `test_the_betting_table_shows_the_count_outside_the_link`.
- [ ] **Steps 2–4**, plus `uv run pytest tests/test_search.py -q -k same`.
      Commit.

### Task 11: `openproj comment`, the demo corpus, the census

**Files:**

- Modify: `src/openproj/cli.py` (parser beside `new` ~122; handlers `_comment`,
  `_comments`; the module docstring's first line names both)
- Create: `seed/comments/<pitch id>.yaml`, `seed/comments/<task id>.yaml`
- Modify: `tests/test_injection.py` (`corpus()` ~116 gains
  `comments/<first id>.yaml` with `text` in every free field: bodies, quote,
  before/after, suggestion, `by`)
- Test: `tests/test_cli.py`

CLI:

```
openproj comment ID MESSAGE [--on QUOTE [--suggest TEXT]] [--reply TID]
                 [--edit CID] [--delete CID] [--resolve TID] [--as LOGIN]
                 [--commit] [--json] [REPO]
openproj comments ID [--json] [REPO]
```

- `--as` defaults to `OPENPROJ_AS`; neither → exit 2,
  `"nothing says who is commenting. Pass --as with your login in the plan, or set OPENPROJ_AS."`.
- `--on` uses `unique_span` on the working-tree body and `anchor_for` with the
  repo's `HEAD`; its sentence on failure, exit 2. Writes the file; `--commit`
  commits through `_commit_one` with message `{id}: comment` (etc.).
- `openproj comments` prints one block per thread: state, quote, comments.
- Seed: one whole-record thread, one open span thread, one suggestion, one
  outdated thread (a quote not in the body), one resolved thread.
  `test_the_shipped_demo_corpus_validates_clean` still passes unchanged.

- [ ] **Step 1: Failing tests** in `tests/test_cli.py`:
      `test_comment_writes_a_thread_check_then_accepts`,
      `test_comment_on_an_ambiguous_quote_says_how_to_fix_it`,
      `test_comment_without_an_identity_refuses`,
      `test_comments_lists_the_threads`.
- [ ] **Steps 2–4**, plus `uv run pytest tests/test_injection.py -q -k hostile`
      and `uv run pytest tests/test_cli.py -q -k "demo or comment"`. Commit.

### Task 12: in a real browser

**Files:** Test: `tests/test_comments.py` (`browser.measured_in`,
`measured_on_a_phone`); screenshots to the scratchpad.

- [ ] `test_a_highlight_is_painted` — at 1280 wide, the `mark.cm` has a
      non-transparent computed background and a non-zero box.
- [ ] `test_the_panel_opens_beside_the_body_at_1280_and_below_it_on_a_phone`.
- [ ] `test_selecting_text_offers_comment_and_suggest` (synthesised selection in
      Chrome, control visible and focusable).
- [ ] Take screenshots (read view with the panel open, side by side, phone);
      look at them; fix what is wrong. Commit.

### Task 13: documentation, CI, durations, demo

- [ ] `AGENTS.md`: rewrite the _Never built_ sentence on inline comments (built
      on 2026-12-08, as a sidecar, and why that answers the three costs); add an
      invariant paragraph ("Comments are a sidecar, and the quote is the
      anchor", naming `comments.py`, `_merge`'s dispatch and the outdated rule);
      add an agent paragraph pointing at `openproj comment`.
- [ ] `docs/` guide: a "Reviewing a pitch" section (selecting, suggesting,
      accepting, outdated, the CLI).
- [ ] Push; open the PR (house-style body, footer). Read CI.
- [ ] Dispatch the `measure` job on the branch
      (`gh workflow run ci.yml --ref review-comments`), download the
      `test-durations` artifact, replace the placeholder entries, commit.
- [ ] Serve `openproj demo` from the worktree for jcanton's review; send him the
      URL. No merge until he says so.
