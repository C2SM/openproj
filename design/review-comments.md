# Review comments on records

Designed with jcanton on 2026-12-08. This reopens a decision `AGENTS.md`
recorded under _Never built_ — inline comments and resolved threads — on the
terms that answer the three costs it named.

## Why

A pitch being shaped is reviewed by two to five people before the betting table,
asynchronously. That review used to happen in HackMD comments
(`design/hackmd-observed.md` noted there was nothing behind the button here),
and today it has nowhere to go: the pull request is the review channel for
_code_, and a pitch is edited directly, never through a PR. So feedback ends up
in Slack, detached from the sentence it is about, or as edits nobody asked for.

Success: a reviewer selects words in a pitch, says something about them or
proposes a replacement, and the shaper sees every open point on the page,
answers it, accepts it or resolves it — and all of it is in git.

## The three costs, and how each is answered

The rule declined comments because they would be "the first piece of plan state
that is not a file — a second store, a second permission model and a second
notification path".

- **Store.** Comments are files in the plan repository, written through
  `Store.write_all` like every record. No database, nothing held only by the
  server.
- **Permissions.** None new. Whoever can sign in and edit can comment, suggest,
  reply, accept, resolve and delete — anybody's comment, not only their own,
  because git keeps every version and a comment-only role would be exactly the
  second model the rule warned about.
- **Notifications.** None. An `@login` in a comment renders as a mention chip,
  as in a body; the open-thread count and `has:comments` are how a person finds
  review waiting. Slack exists.

## Goals

- Comment on a span of a record's body (words, a sentence, paragraphs).
- Comment on a whole record, anchored to nothing.
- Suggest a replacement for a span; accept it in one click.
- Reply, edit, resolve, delete — anybody's comment, as git keeps every version.
- Comments survive edits to the body, and say honestly when they no longer can.
- A terminal and an agent can do all of this without hand-writing an anchor.

## Non-goals

- Notifications of any kind.
- A comment-only role.
- Starting a thread from the editor (source or preview pane). The preview shows
  an unsaved draft, so a quote taken from it matches nothing until the room
  commits — outdated at birth. The editor shows and acts on every thread; it
  cannot start one. A later round.
- Suggestions that touch several places, or structural rewrites. That is a
  comment, or an edit.
- Comments in the static export, slides or the deck. They present the plan;
  review is a working state.
- A per-plan switch. Comments are on in every plan.
- Reactions, emoji votes, assignment of threads.

## Anti-goals

- **A thread that disappears because somebody reworded a sentence.** An anchor
  that cannot be found makes the thread _outdated_, never gone.
- **Review marks leaking into the body.** The record stays the shaping document;
  slides, Progress counting, search and export never see a comment.
- **A suggestion applied to text it was not written against.** If the quoted
  text has changed, accept is refused.

## Approaches considered

| Approach                            | For                                                                                                                                     | Against                                                                                                                                         |
| ----------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| Inline CriticMarkup in the body     | Anchors can never drift; a suggestion _is_ the edit; the coedit room merges it for free                                                 | Every body reader (preview, slides, deck, export, Progress, search, autofill) must render or strip it; authorship and threads need a convention |
| **Sidecar file, quote-anchored** ✔  | Body stays clean; threads and metadata are natural; matches HackMD and GitHub, so behaviour is familiar; git gives the old version free | Re-anchoring on every read; an edit can orphan a comment                                                                                        |
| Server-side store (HackMD's actual) | Simplest anchoring                                                                                                                      | Excluded: it is the second store                                                                                                                |

**Chosen: sidecar.** HackMD itself does not solve re-anchoring — its cards show
the originally selected text, and a suggestion whose selection has changed
cannot be accepted. GitHub marks a review comment _outdated_ when its line
changes. We do the same. The anchoring commit is stored for the record and for
tie-breaking, not as a promise that it can always be opened: the pusher's
recovery re-mints shas, and a CLI anchor made before a `pull --rebase` names a
commit that never reaches the remote.

## The file

`comments/<record-id>.yaml`, one per record holding every thread for it. A
non-record directory beside `drawings/`: `record_paths_in` already drops
non-`.md` paths, and it must keep doing so for `comments/`.

```yaml
threads:
  - id: t7f3a2c
    anchor: # absent on a whole-record thread
      commit: 1a2b3c4d5e6f… # the plan commit the selection was made on
      quote: "two weeks of **build**" # the SOURCE text selected
      before: "the appetite is " # up to ~32 chars of context
      after: ", then cool-down"
      line: 14 # 1-based, at `commit`
      column: 17 # 1-based, in Python code points, at `commit`
    suggestion: "three weeks of **build**" # optional; replaces `quote`
    resolved: # absent while open
      by: ann
      at: 2026-12-08T10:41:00Z
      how: accepted # accepted | resolved
    comments:
      - id: c91be04
        by: jcanton
        at: 2026-12-08T09:12:00Z
        body: |
          Is two weeks enough with the GPU port still open?
```

- Ids are minted by the server (and the CLI), never by the browser.
- A suggestion belongs to a thread's opening comment; replies cannot carry one.
- Comment bodies are markdown, rendered through the same renderer and the same
  escaping boundary as record bodies.
- Saving round-trips like `patch_text` does for records: changing one thread
  must not reformat the others.

**Reading it** goes through the same permissive path as a record file: a file
that does not parse becomes one `Unreadable`, drawn on every page by path and
reason, and named by `openproj check`. A comments file for a record that does
not exist is an `openproj check` warning, not a failure.

## Anchoring

On every read, for each open thread with an anchor, look for `quote` in the
current body:

1. **Found exactly once** → anchored there.
2. **Found more than once** → pick by `before`/`after` context; if that still
   ties, the occurrence nearest to `line`.
3. **Not found** → _outdated_. The card shows the quote with its context and "as
   of `<short sha>`, line 14" — **no link**. No route draws a record at an old
   commit, a plan may have no forge, and the commit may no longer exist; the
   quote is what makes an old comment readable, as on HackMD's cards.

Line and column are the fallback, never the primary anchor: any edit above the
quote moves them. They break ties and locate the spot in the old version.

An outdated thread stays open until somebody resolves it. A suggestion on an
outdated thread cannot be accepted; the card says why.

The match is against the source, because the quote is source text.

**Anchoring runs in Python and nowhere else.** The page is handed resolved
ranges; it never re-runs the match. A JavaScript copy would be the invariant
written in two languages and two index spaces that the audit table records
twice. So markers in the editor show positions as of the last saved version, not
live typing (the panel there is read-only; see _The page_).

## Selecting in the read view

The read view is rendered HTML; the anchor is source. A selection must map back
to an exact source range. `markdown-it-py` tokens carry source line ranges
(`token.map`); the renderer emits them on block elements, and the page maps the
selection's start and end to source offsets within those blocks.

Builder's call how far to take this in v1, with one floor: **a selection that
cannot be mapped exactly is refused with a sentence, never anchored somewhere
approximate.** Selecting inside one block, or across whole blocks, must work.

The quote stored is the source text of the selection, so the Suggest box is
prefilled with markdown — `foo **bar**`, not `foo bar` — as GitHub's suggestion
box is. Editing rendered text would drop bold, links and code marks on accept.

On the page a suggestion is written exactly as on GitHub (jcanton, 2026-12-09):
one box holding a ```` ```suggestion ```` block, then the comment. Edit opens
the opening comment the same way, and taking the block out takes the
suggestion away. The file still keeps `suggestion:` as the thread's own field,
which the merge, the accept and the editor read; the server splits the block
out (`split_suggestion`, `edit_markdown`). A block in a reply or a whole-record
comment is refused with a sentence.

**Highlights.** Anchored ranges are drawn as `<mark>` elements in the rendered
body. They must be produced inside the renderer (or by the page over DOM text
nodes) — **never by substituting into finished markup**, which
`test_no_page_is_assembled_by_substitution` forbids for the reason `AGENTS.md`
gives. This is the hardest piece of the build; markdown-it's line maps are
coarser than the character offsets needed.

## The page

A **Comments panel** in the split the record page already has for editing
(option B of the mockups). Closed, it takes no width; the toggle carries the
open-thread count, "Comments 3".

```
┌───────────────────────────┬──────────────────────┐
│ ## Problem                │ On the whole record  │
│ The appetite is ▒two weeks│  ann: appetite big?  │
│ of build▒, then cool-down │ Threads              │
│                           │  ▒ "two weeks of…"   │
│ ## Solution               │    jc: enough w/ GPU?│
│ ...                       │    [Accept] [Resolve]│
│                           │ Outdated (1)         │
│                           │ Resolved (4) ▸       │
└───────────────────────────┴──────────────────────┘
```

- Whole-record threads on top, then span threads in document order, then
  outdated ones, then "N resolved" folded.
- Clicking a highlight scrolls to and focuses its card; clicking a card scrolls
  to its highlight.
- Selecting text shows a small Comment / Suggest control at the selection.
- In the editor (edit and side-by-side) the same panel opens, with markers on
  the lines threads are anchored to as of the last save. It is **not
  read-only**: reply, edit, resolve and delete post at once to the comments
  file, as separate commits from the record. That fits _one save model per
  page_: the rule is against a field that saves silently beside one that waits
  on Save, and Post is an explicit action with its own confirmation, like
  commenting on a pull request while editing its description. Accept works
  differently there; see _Accepting a suggestion_.
- On a phone the panel becomes a section below the body (the existing phone
  layout's fold pattern).
- New comments arrive in other open tabs through the existing `/api/events` live
  update.

**The quality floor applies.** Every control named (`aria-label` or a real
label); a keyboard path from a selection to the Comment control, through the
`render/keys.py` registry; what the panel does announced in a live region
("Comment added", "Suggestion accepted"); colours as tokens in all three blocks.
Copy goes through `HUMAN`.

## Accepting a suggestion

One commit through `Store.write_all`: the body with `quote` replaced by
`suggestion` at the anchored range, and the thread marked
`resolved: {how: accepted}`. The commit carries the suggester as
`Co-authored-by`, because a suggestion is the suggester's words.

Refused (409/422 with a sentence) when the thread is outdated or the quote moved
since the page was drawn.

**Accepting from the editor** puts the replacement into the text as an edit, so
everyone in the room sees it at once, and the room remembers the pending accept.
The thread is marked `accepted` **in the same commit that lands that text** —
the Save, or the twenty-second quiet commit — through `write_all` with the body
and the comments file, the suggester as `Co-authored-by`. At commit time the
room checks the replacement is actually where the quote was; if it was undone
(Ctrl-Z, Reset) the accept is dropped and the thread stays open. One commit, no
window where the thread says accepted and the text disagrees, nobody's draft
forced out.

**From the read view, while somebody has the record open in a coedit room,
accept is refused**: "ann is editing this record; accept after they save."
`Room.absorb` only takes an outside commit in when a socket joins an idle room
or after the room's own write merged one; nothing pushes a commit into a room
people are in, so routing an accept there is new plumbing, and jcanton asked
that this not become a large piece of work.

## Other writes

- **New thread / reply / resolve / delete** are each one commit touching only
  `comments/<id>.yaml`.
- **Concurrent writes merge by thread, in the store.** `_verdict` falls through
  to `_merge`, which only understands records: on a comments file it line-merges
  cleanly and returns `---\n{}\n---\nthreads: …`, which ruamel refuses to load —
  committed with a real sha, every thread on the record behind a banner. (The
  builder check reproduced this; `put_drawing`'s docstring describes the same
  trap for PNGs.) So `_merge` dispatches **by path**: `comments/*.yaml` goes to
  a three-way merge over thread and comment ids — additions from both sides
  kept, deletions applied, the same field changed on both sides refused. The
  dispatch lives inside `_merge` so `_verdict`'s signature does not widen and
  the deferred-push replay, which is how a CLI comment meets a browser one, gets
  the same merge. The merged text is parsed before it is committed.
- **Editing a comment** (anybody's, as with delete) rewrites its `body`, or a
  thread's `suggestion` while it is open, and stamps `edited: <time>` shown on
  the card. Two people editing the same comment at once is the overlap the merge
  refuses. Deleting a thread's opening comment deletes the thread.
- **Commit messages are fixed sentences** built from ids the server minted,
  never from keys or values off the wire — the `Co-authored-by` injection in
  `AGENTS.md`'s audit table is the reason.
- **A write the model cannot read back is refused**, as for records: the server
  parses the comments file it is about to commit.
- **Size:** a comment body's ceiling is derived from `MAX_BODY_BYTES`, not
  written out again.
- **Deleting a record** removes its comments file in the same commit.
- **Changing a record's kind** mints a new id (`POST /api/rekind`), so the
  comments file moves to the new id in the same commit. **Promotion** does not
  move comments: the source record keeps its review, the new record starts
  clean.

The new routes are API routes; the census in
`test_every_page_route_is_gated_or_always_on` covers HTML GET routes only, so
they need no `SWITCHED` entry.

## Beyond the record page

- An open-thread count by the title in the table and on betting-table rows of
  the cycle page.
- `has:comments` in the query language (open threads only). `has:` does not
  exist yet, so it is added to both parsers, `query.py` and the browser's copy.
- Not in the export, slides or deck.

## From a terminal: `openproj comment`

Hand-written frontmatter is what `openproj new` exists to prevent; a
hand-written anchor would go wrong the same way. So:

```bash
openproj comment pitch-b20000 "Is this enough?"                  # whole record
openproj comment pitch-b20000 --on "two weeks of **build**" "…"  # span
openproj comment pitch-b20000 --on "two weeks" --suggest "three weeks" "…"
openproj comment pitch-b20000 --reply t7f3a2c "…"
openproj comment pitch-b20000 --resolve t7f3a2c
openproj comment pitch-b20000 --edit c91be04 "…"
openproj comment pitch-b20000 --delete c91be04
openproj comments pitch-b20000                                   # list threads
```

It anchors against the local checkout's HEAD, refuses a `--on` quote that is
absent or ambiguous (and says how to disambiguate), identifies the author the
way `openproj new` does (`--as` / `OPENPROJ_AS`), and commits like
`openproj new`. `AGENTS.md` and the user guide each get one paragraph pointing
at it — that is the "instructions for agents".

## The demo corpus

`seed/` gains a comments file or two (a span thread, a whole-record thread, a
suggestion, an outdated thread, a resolved one) so `openproj demo` shows every
state. `_seed_files` already carries `.yaml`. No `GOLDEN_SPANS` change: comments
do not touch the schedule.

## Testing, in the medium where each claim lives

- The injection census renders comment bodies, quotes, suggestions and authors
  carrying every marker, parsed in a real DOM; the panel's runtime JS is driven
  through `drive.js`.
- Anchoring: unique, repeated, removed and moved quotes; a quote containing an
  emoji and a selection boundary next to one.
- Write path attacked through the API: unreadable bodies, oversized bodies,
  hostile field names, accept on an outdated thread, accept with a room open.
- Unreadable comments file → named on every page, `openproj check` reports it.
- Rekind moves the file; record delete removes it; promotion leaves it.
- Highlights and the panel checked in real Chrome, with a screenshot, including
  at 1280px and on the phone harness.
- The CLI end to end on a scratch plan.

## Documentation

- `AGENTS.md`: rewrite the _Never built_ paragraph to say comments were built
  and on what terms; add the sidecar to the invariants (comments are files, the
  quote is the anchor, outdated not gone); the agent paragraph for
  `openproj comment`.
- `docs/`: a section in the guide on reviewing a pitch.

## Calls made in this document, for checking

- One file per record rather than per thread.
- Suggestions only on a thread's opening comment.
- ~32 characters of context each side.
- Selections that cannot be mapped exactly are refused rather than approximated.
- `has:comments` counts open threads only.
- Deleting a record deletes its comments; promotion does not carry them.
- `_merge` dispatches by path to a thread-level merge for `comments/`.
- Anchoring in Python only; editor markers as of the last save.
- Columns counted in Python code points.
- Accept from the read view refused while a room is open.

🤖 Written by an agent on behalf of @jcanton
