# Plan news: when a page updates itself, and when it says so

Decided with jcanton, 2026-12-11.

## Why

Every commit this tab did not make puts up "The plan changed. reload"
(`showMoved`, `render/shell.py`). The ids in the frame only choose between two
wordings. So the banner fires when you are editing one record and somebody saves
another, when you are on the graph and somebody edits a body, and over the
betting table, which has been refreshing itself every thirty seconds the whole
time. A banner that is up for everything is a banner nobody reads, which is the
failure `movedOurs` was written against one level down.

It protects nothing either. A save is compared file by file and merged three
ways against whatever is current (`_attempt`, `store.py`), so a page drawn from
an older commit saves a record somebody else did not touch exactly as it would
have from the newest one. The banner says one thing: what is on screen is out of
date. That is worth saying only when it is true of something on screen, and only
when the page cannot simply fix it.

And reloading the record page in reading mode lands you at the top. `keepView`
(`render/detail.py`) keeps your line in the editor and returns early otherwise,
and the reading view scrolls inside a pane, which a browser does not restore.

## The rule

A page updates itself whenever that does not get in the way. It puts up the
banner only when something it draws has changed and it cannot redraw that
quietly. "Could this conflict" is not a reason: the merge answers that.

What jcanton ruled out by name: a tick in a child task moving the progress panel
on the pitch you are editing is not news. Neither are dates or chips around the
editor.

## Page by page

| Page                        | Redrawn quietly                                                         | Banner                                                      |
| --------------------------- | ----------------------------------------------------------------------- | ----------------------------------------------------------- |
| Records table (`/table`)    | everything, through `refreshRows`; held while a cell editor is open     | never                                                       |
| Cycle page, bets            | already, through `betRefresh`                                           | the cycle's own record changed by somebody else (its setup) |
| Deck                        | its slides, their bets, `cycle-N`, work bet in or filed under a bet, a drawing it inlines, came or went, news it cannot read | never |
| Graph                       | title, status, priority, badges: node data replaced in place, no layout | records added or removed, a parent, a dependency, or a node moving into or out of the current filter |
| Timeline                    | nothing (it has no client-side redraw)                                  | any key but `body`, `comments` or `slide` on a bar it draws, `start` or `end` on any record, a planned record that came or went |
| Records list (`/`, `/issues`, `/notes`) | the rows, re-fetched from its own URL and swapped; search and sort kept; held while the pointer or focus is in the list | never |
| Cycles index (`/cycles`)    | nothing                                                                 | a cycle record changed                                      |
| Record page, editing        | nothing                                                                 | this record's file changed outside your room                |
| Record page, reading; `/detail` | fields, chips, derived panels, problems                             | the body of a record it shows changed                       |
| Slide view                  | a drawing either pane draws                                             | anything but a comment on its own record                    |
| Help, `/new`, people        | nothing                                                                 | never                                                       |
| Image uploaded              | —                                                                       | never                                                       |
| Drawing saved               | the image re-stamped wherever it is embedded, or the page redrawn where it is inlined | never                         |
| Icon changed (an avatar)    | the People page's avatars; nothing anywhere else                        | never                                                       |
| Tab was hidden, missed news | as above, from the server's account of what it missed                   | as above                                                    |

The body is the one thing on the reading view that is not redrawn quietly: text
you are halfway through should not move under you without your asking. Ticking a
box is a body change, so it shows on that record's own page and nowhere else.

The slide view is noisier than the reading rule on purpose: it has no redraw of
its own, so any news about its record but a comment is the banner, and a field
changing under a presenter says so rather than staying stale.

A page served to somebody who cannot write registers the same way. The table
reads `/api/table.json` for a reader too, and the cycle page is served editable
to everybody (its saves are what refuse a reader).

The editing row needs no new data: `changed` already lists the records whose
files a commit wrote, and the room's own commits are already filtered
(`openproj:ours`).

A node moving into or out of the graph's filter is loud because the graph cannot
take it quietly: `applyFilter` (`render/graph.py`) re-lays out the canvas when
the visible set changes, and a node that newly matches has no position until it
does.

The table holds a refresh while a cell editor is open, as it already does,
because `draw()` replaces the whole body; it refreshes when the cell closes. A
held refresh is not a failed one and puts up no banner.

The records list is sorted by last edit by default, so a quiet swap lifts the
record somebody just saved to the top, and that is the point of the list (jcanton
chose it over a banner and over leaving it stale). It waits while the pointer or
the focus is in the list, the way `betHeld` keeps a betting row, so a row never
moves out from under a click.

A comment-only commit sends only the typed `comments` frame. Pages whose rows
draw review counts treat it as quiet news for that record.

## Approaches considered

1. **One manager in the shell, each page keeping its own redraw.** Chosen. The
   rules live in one place, and the four redraws stay as different as they
   really are.
2. **The same, plus one generic redraw:** every page re-fetches its own URL and
   swaps the regions marked live. The deck and the betting table already do this
   by hand. Lost because a swapped region loses the listeners wired to it at
   load, so every page needs a re-wire hook anyway; keeping focus and scroll
   inside a swap wants a morphing library (idiomorph, about 10 KB); and the
   table and the graph build their contents in the browser from JSON, so they
   are special cases either way. The helper may still be offered to the pages
   that already redraw that way.
3. **A quiet full reload, keeping position and view.** Simplest, and it flashes
   the page, closes popups, and resets the presenter and the editor, which is
   the disruption ruled out above.

## The server half

**What changed, per record, as the pages draw it.** A plan-changed frame grows
two keys and stays untyped, because an untyped frame is how every shipped page
recognises a plan change (see `broadcast`, `web.py`):

```json
{
  "commit": "…",
  "parent": "…",
  "changed": ["task-0a01"],
  "moved": { "task-0a01": ["status", "person_weeks", "body"], "pitch-0a00": ["rollup"] },
  "came": ["task-0a02"],
  "went": []
}
```

`parent` is the commit's first parent. A tab whose last heard head is not that
parent missed commits nobody announced (the pusher absorbs the remote's without
a frame), and asks `/api/news` instead of trusting this frame's `moved`.

`moved` is computed by building `_row` (`render/rows.py`) for every record at
the commit before and at the commit after, and naming the keys whose values
differ. `_row` because the pages draw derived values: a new size on task B moves
pitch A's `rollup` and can move A's dates, and neither is a change to A's file.
`_row` is already the one row both the table and the graph are drawn from, so
this asks the question of the same function that answers it on screen, rather
than of a copy of the derivation rules written in JavaScript. A tick in B is not
one of those: `rollup` is size-based, so a tick moves B's `body`, `progress` and
`progress_text` and nothing on A.

Three more names join the row's keys. `body` when the stored body text differs.
`depends_on` when the record's edges differ (`blocked_by` on the row counts only
unfinished blockers, so a dependency on a finished record moved no key at all).
And every stored frontmatter field whose value differs, by its own name, because
a page draws more of a file than the row carries: the deck draws `slide`, which
is no column, and a deck asked only about row keys never heard a slide edited.

`came` and `went` are records that appear or disappear. A record that moves into
or out of the plan (a kind switched off, an inbox record) counts.

`_row` exists only for plan records, so an issue or a note is never in `moved`
by its row. It gets `body` like any record, from its file text, and its page
learns about its fields from `changed`, which the reading view answers by
refreshing quietly.

The reading view draws more than `_row`: `_fact_rows`, `_progress_view`, and
problems and hints that `_row` does not carry. So it does not filter by key at
all: any news naming it or a neighbour refreshes it quietly, and only `body` on
a record it shows is loud. A fetch per commit per open record page is cheap next
to keeping a second key list in step with that renderer.

The four writes that announce an empty `changed` today say what they were
instead: `"about": "asset"`, `"about": "icon"`, and
`"about": "drawing", "drawing": "<id>"` for both creating a drawing and saving
one.

**What a tab missed.** `GET /api/news?since=<sha>` answers the same diff between
the named commit and the head, and `changed` as the frames would have had it:
every record whose file differs, those that came or went, and `cycle-N` for
every cycle whose setup differs. It also answers `drawings`, the ids whose bytes
differ, and `icons`, the people whose file does, because a frame says those in
`about` and the catch-up has no frames to say them. The shell hears one drawing
news per id and one icon news after the catch-up itself. The stream is not
replayed (Cloud Run recycles it every 300 s) and a hidden tab stops listening, so this is how the catch-up after
`heardOf` knows what it missed instead of assuming everything. A sha the server
cannot resolve answers `{"unknown": true}`, and the page treats that as every
key on every record, which is today's behaviour. It takes a sha in the plan's
own repository and nothing else, so it is not the proxy `/api/prs` refuses to
be.

**The graph's rows.** `GET /api/graph.json` answers `_elements(index)` the way
`/api/table.json` answers the table's payload, so a quiet graph redraw reads a
few kilobytes rather than the whole page.

**Cost, and off the request path.** `announce` is awaited inside every write
handler today, the room's auto-commits included, and the diff needs an index at
each end — about 0.5 s of parsing apiece at 518 records (measured in the
comment over the index cache in `web.py`) plus `_row` twice per record. So the
frame is computed after the response has gone, as a task on the loop, and saves
do not get slower. A frame arriving a fraction of a second later costs nothing:
the shell already holds news that lands while its own write is in flight.

The whole plan is diffed, every time. Narrowing it to the records `changed`
names plus their ancestors and dependants was considered and refused: under the
capacity model two records sharing a developer move each other's dates while
being neither, and a page whose dates went stale without a word is the F1
failure.

## The browser half

**One registration per page**, in the shell, replacing `window.SHOWING`,
`betPoll`, the deck's `asked`/`POLL_MS`, and the table's ad hoc calls of
`refreshRows` on somebody else's news:

```js
live({
  ids: () => [...],         // records this page shows; the record page: itself and its neighbours
  quiet: ['title', ...],    // row keys it can redraw without being in the way, or '*'
  loud: ['parent', ...],    // row keys, or 'came' / 'went', that need the banner
  judge: news => 'quiet',   // optional; decides alone, in place of quiet and loud
  refresh: async news => true,  // anything but true means "could not": the banner
  pollMs: 30000,            // optional; the shell polls at the shortest anybody asks
});
```

`judge` is given the news as heard: a frame, a comment as
`{moved: {id: ['comments']}}`, a catch-up, or `{about: 'drawing', drawing}` and
`{about: 'icon'}`. It answers `'quiet'`, `'none'` or `'loud'`, and anything else
is the banner. News `about` a drawing or an icon goes only to a page with a
judge; every other page hears it as nothing. Most pages register a judge, since
their rules do not fit two key lists: the cycle page, the deck, the graph, the
timeline, the records list, the record page, the slide view, the cycles index,
People, and Help and `/new`, which say `'none'` to everything. The last
registration wins, and the static export has no `live`, so a page registers
with `if (typeof live === 'function') live({...})`.

The shell keeps what it already does well (the in-flight write counter,
`movedOurs`, the room's commits, the bfcache and hidden-tab handling) and adds
the decision: from the frame, the keys that touch `ids()`; any of them in `loud`
puts up the banner; any in `quiet` calls `refresh` once, with the frame. News
that arrives while a refresh is running is folded into one more call afterwards
rather than queued per frame. A page that answered `true` and kept the news
while something held it (an open cell, a Save in flight, a pointer in the list)
runs it later through `liveAgain`, which goes through the same one-at-a-time
lock, and a failure there is the banner.

The shell keeps the last head it heard. A frame whose `parent` is not that head
is a gap and asks `/api/news` instead. A comment-only commit sends only its
typed `comments` frame, carrying its `parent`, and never moves the head: the
next frame made on top of it is not a gap when comments alone lead back, and a
health poll whose head only comments lead to is adopted without asking the
server.

**Defaults fail noisy, not stale.** A page that registers nothing behaves as
today: any news, banner. Unknown news (a frame the shell does not understand,
`unknown` from the catch-up) is treated as everything. A refresh that fails is a
banner. A page that silently shows yesterday's plan with nothing said is worse
than the noise this removes, and it is finding F1 coming back through a new
door.

**The record page, reading.** Quiet means: re-fetch its own URL and swap the
field box, the chips and the derived panels, leaving the body and the comments
alone. The banner's reload keeps the line at the top of the reading pane,
through the same `previewMap` the split view scrolls by, measured over the
reading pane's `data-startline` blocks. `keepView` stops returning early in
reading mode, and `freshen`'s reload keeps the line the same way. So does
Cmd-R: the `pagehide` that hands a session across any reload hands the reading
view across too, and counts only on a reload of the same path.

**The graph.** For each moved node, `node.data(row)` with the new row and a
style update; no layout. Before that, `matches()` is asked of the old and the
new row: a node whose answer differs is loud (see above), and the graph takes
none of that frame quietly.

**Drawings.** `drawingImages` in the shell is the one answer to "does this page
show drawing X", by resolved path, and for a picture inlined as `data:` (the deck
and the slide preview) by the `data-src` `_image` leaves beside it.
`refreshDrawing`, beside it in the shell and so on every page, re-stamps the
`?v=` of every linked copy. The record page and `/detail` re-stamp, the slide
view draws its preview again and re-stamps the document, and the deck fetches
itself again. A page that draws no copy hears nothing.

## Non-goals

- Re-laying out the graph quietly. Every box moving under the pointer is the
  disruption.
- Re-rendering a body quietly.
- A client-side redraw for the timeline. When it has one, it moves to the quiet
  column.
- Keeping position across a reload on pages other than the record page. Say in
  the PR which pages a reload still sends to the top.

## Testing

The decision lives in the shell's JavaScript, so it is driven in node
(`tests/js/drive.js`) with frames, per page, and the assertion is on what was
called: banner or refresh or neither. The server half is tested on real commits:
ticking a box in a child moves the child's `body` and `progress` and nothing on
the parent, a new size on the child moves the parent's `rollup`, a slide edit is
named as `slide`, and a write to an unrelated record moves nothing on the first. Delete
the `loud` check and watch the graph test fail; give a page no registration and
watch the census fail. A census, like
`test_every_page_route_is_gated_or_always_on`: every page route registers or is
listed as one that does not, asked as a writer and again as a signed-out reader.

## Left to the builder

- The exact key names in the frame, as long as an untyped frame stays a plan
  change and the old `changed` stays.
- Whether `ids()` on the record page includes the records its chips name (the
  answer decides whether a renamed blocker is redrawn quietly; either way it is
  never a banner).
- Where the registry's code sits in the shell, and whether `refreshRows`,
  `betRefresh` and the deck's `refresh` keep their names behind the one call.

🤖 Written by an agent on behalf of @jcanton
