# Working on openproj

Git-backed appetite planning, pointed at a plan repository. `README.md` has the shape of the thing:
one markdown file per record, the shaping document *is* the record, every date derived from one
typed `start_date` and one size the tool never invents, the tool and the plan kept in two
repositories on purpose. Read it first. This file is the part it does not say — the invariants
that fail loudly when you step on them, the rules that nine rounds of audit paid for, and how to
find the bug that is already here.

**Keep this file specific.** A rule earns its place here by naming the failure it prevents, and
there is a real one for nearly every rule below. Every generic sentence added makes the specific
ones cheaper to skip: six hundred words that could only be about this repository beat three
thousand that could be about any.

## Work in a worktree, never at the root

`git worktree add .worktrees/<branch> -b <branch> origin/main`, and do everything there. **The
repository root stays on `main` and stays clean.** It is where releases are cut from and where a
deploy builds its image, and it is the one checkout more than one session reaches for.

This is written down because it has now gone wrong twice in one night, in both directions:

- A shell's working directory resets between commands more often than it looks like it does — twice
  a `python3 - <<PY` heredoc meant for a branch edited the root's copy of a file instead, and the
  test it was fixing went on failing for the same reason it had failed before.
- The root had another session's unfinished work in it — 320 uncommitted lines of a half-drawn
  feature — at the moment a release was being tagged. `gcloud_deploy.sh` builds `./Dockerfile` from
  the working tree it is run in, so deploying from the root would have shipped somebody else's
  half-finished code to Cloud Run. The tag went on the merge commit by sha and the deploy ran from
  a clean checkout of the tag in a spare worktree.

So: `pwd` before an edit if a command has just failed, and `git status` in the root before a
release. A root that is not clean is somebody else's work, not yours to stash — and never `git checkout` a file there to "fix" a diff you did not write.

## This branch's history does not move

`review_design` has two other worktrees based on it — `shapeup_feats` and `two_feats`, both
branched from `ca18d60`. **No rebase, no amend, no force-push, no squash, ever.** A rewrite here
does not inconvenience one person; it detaches two other people's work from the commits it was cut
from. Corrections are new commits. If you have concluded that history needs rewriting, that is the
conclusion that is wrong.

## The invariants

Each is load-bearing and each has one place that enforces it. Break one and the damage is not local.

**Only `depends_on` is stored, on the dependent.** `blocks` is the reverse, built in `build_index`
(`index.py`) and never read from a file. A stored copy is stale by construction and lets one record
contradict the graph. Edges to records that do not exist are dropped from both maps at once, so
the forward and reverse views always agree.

**Derived data never reaches frontmatter.** No computed date in a record file, ever — rescheduling
one blocker would rewrite fifty files. `serialise` and `patch_text` (`model.py`) round-trip rather
than re-serialise: only keys whose value actually changed are rewritten, and comments, key order,
blank lines and list style survive a save. "Edit it in git if you prefer" stops being true the
first time a save reformats somebody's file, and nobody comes back after that.

**Parse permissively, validate strictly.** Every field is optional at the type level; `status` and
`priority` are plain `str` and deliberately not `Literal`. Requiredness lives in `validate_all`
(`model.py`) and nowhere else. One file written before a vocabulary change took every page down
with a 500 instead of showing a problem beside the record that caused it — a record that fails to
load is worse than a record that is wrong, because it takes the other four hundred with it.

**A file that is not a record costs that file and nothing else.** Permissive parsing covers the
values *inside* a record that loads; it said nothing about a file that will not load at all, and
every plan file was parsed with nothing around the parse. Fifteen ways of writing one — no `---`, a
flow sequence that never closes, `effort_weeks: three`, `start_date: next tuesday`, a frontmatter
written as a list, a cycle numbered `forty-one`, `holidays: [not-a-day]` — each answered 500 on ten
of the eleven routes, for everybody, until somebody with a terminal fixed it, while `/healthz` went
on answering. Every plan file now goes through `readable` (`model.py`), which returns what loaded and
one `Unreadable` per file that did not, and the shell draws those on every page by path and reason.
Skipping them silently would have been worse than the 500: a table that draws fifteen of sixteen
tasks and looks completely normal is a thing you cannot act on. `readable` catches `Exception`, and
it is the only place that does — the failures are a ValueError, a ruamel ParserError, a pydantic
ValidationError, a UnicodeDecodeError and an AttributeError, and a tuple of the ones seen so far is
the denylist this file refuses to write everywhere else.

**A plan directory is flat, and one place decides that for both halves of the app.**
`record_paths_in` (`model.py`) turns a tree — `store.paths` at a commit, or an `rglob` of the disk —
into the record paths plus one `Unreadable` per markdown file below them. Every reader in `web.py`
had a filter of its own asking whether the *first* path segment was `people`, which is true of
`people/team/ann.md`: `login_of` read `ann` off the filename and handed back a second record for a
login that already had one, drawn on every served page, invisible to `openproj check`, and picked
between by which of the two paths sorted last. Nested files are named rather than skipped, for the
same reason the fifteen above are.

**A rule blocks only records created after it existed.** Each rule carries the `schema_version`
that introduced it, and `validate_all` demotes a rule newer than the record it is judging to a
warning. Without grandfathering, adding one required field invalidates the whole corpus at once and
the rule gets reverted rather than adopted. The somebody-assigned rule at `ready` (version 2) is the
live example.

**A status reaches a class attribute through `_status_class` (`render.py`) and no other way.**
Because `status` is permissive it holds whatever is in the file. Escaping it would have been enough
to stop the injection and would still have written `class="chip st-ready&#34; onmouseover"` into the
page; folding it to a rung means the attribute names a rule the stylesheet actually has.

**Colours are tokens, defined in three blocks.** Bare `:root`, `:root[data-theme="dark"]`, and
`@media (prefers-color-scheme: dark)` guarded by `:root:not([data-theme="light"])`. Most readers
never touch the toggle and match the media query alone, so a value right in one block and wrong in
another is wrong for most of the people who will ever see it. Nothing may have its only definition
inside a block half the readers never match. The five status fills are a *luminance ladder* and not
five hues at one lightness: hue is the channel a dichromat loses, and on the graph and the timeline
the fill used to be the only channel there was.

**A page reaches this server and nothing else — and the server may reach GitHub.**
The two halves of that are one rule and they are worth writing apart. `connect-src 'self'` is the whole of what a page may talk to, which is why the live update, the
preview and `/api/prs` are all this app's own routes; a page that fetched
api.github.com would be a page whose content depends on a host we do not serve, and
`test_no_page_reaches_the_network` is the tripwire. The SERVER already talks to
GitHub — it pushes the plan with an App token — so "which pull requests are open
right now" is answered where the credential already lives, behind a five-minute
cache, over the repositories `config/defaults.yaml` names and no others.
**That route takes no input on purpose**: a `?repo=` parameter would make this a
proxy that fetches any path on api.github.com that anybody can name, from an IP
inside the project, with our token on it. The allowlist is a file somebody
committed to the plan.
Since `repositories:` became URLs, that file can name any host, and the server asks
each non-GitHub host once whether it is a Forgejo (`forge_of`). So the token rides
only to a host the DEPLOYMENT names, `OPENPROJ_PLAN_URL` or the remote
(`token_for` in `create_app`), and never to one the plan names: the plan is
writable by everybody who can commit to it, the environment is not.

**A view that is off is off everywhere, `Links` is the seam, and nothing reads server mode off a
link.** `views` and `kinds` are resolved once, in `read_config` (`resolve_switches`, `model.py`),
and nothing past it reads either as the file wrote it. `links_for` (`render/shell.py`) blanks the
field of every view that is off, and every template asks the field before drawing a link — the
convention `Links.deck` already had in the export. `SWITCHED` and `SWITCHED_BY_QUERY` in `web.py`
are the only list of switched routes, and `test_every_page_route_is_gated_or_always_on` holds them
against `app.routes`, so a page route nobody decided about fails on the commit that adds it.
A kind has one predicate, `Config.allows`, and one sentence, `kind_refusal`, at every door that
writes one; a PATCH may not change `kind` at all, because it could, straight past the gate and past
Change kind. `Links.served` exists because three places once decided whether a server was behind
a page by asking whether `links.table` or `links.cycle` began with a slash, so the first plan to
switch its Table off would have lost live updates and diagrams on every page without a word.

**No npm, no build step, no CDN.** A Node toolchain that rots is the most common way a small
internal tool becomes unbuildable in two years. Libraries are vendored, checksummed and inlined
(`static/VENDOR.md`); the typeface is a `data:` URI, and because every rendered page is therefore a
copy of Inter, the OFL notice ships inside the `@font-face` block rather than only in the
repository. `test_no_page_reaches_the_network` and `test_no_page_asks_the_network_for_a_font` are
the only things that would notice a regression.

**Comments are a sidecar, and the quote is the anchor.** A record's threads live in
`comments/<id>.yaml` and never in the record: a comment in the frontmatter would be a save that
rewrites somebody's shaping document to say something about it, and a comment in the body would be
read by every page that reads the body. `comments.py` is the whole model. A thread is anchored the
way GitHub anchors a review comment — the commit it was written against, the words it quotes and a
little context either side — and the line and column are the fallback, never the key, because line
numbers are the first thing an edit moves. A thread whose quote can no longer be found is
**outdated** and still drawn, with the commit it was written against: losing it would lose the
argument the quote was the subject of. Two people answering the same record at once meet in
`_merge` (`store.py`), which hands a `comments/` path to `merge_comments` rather than to the text
merge, so two replies to one thread are two replies and not a conflict. Accepting a suggestion is
judged at commit time by `accepted_in`, against the text that is actually committed, so an accept
that was undone in the editor before Save resolves nothing.

**The bot owns `derived/` and nothing else.** If CI starts patching frontmatter, bot and humans
fight over the same files forever.

## How to write code here

**One escaping boundary per language.** Python builds markup through `Markup(...).format(...)` or
autoescaped Jinja (`_ENV = Environment(autoescape=True)`); JavaScript through `esc` or
`textContent`, and `esc` is declared once, in the shell, for every page. Six injection sites existed
at once because six places each decided for themselves. Fix the seam, then sweep every crossing —
the sweep is the work, not the fix.

**Never assemble a page by substituting into finished markup.** Pages were rendered and then
`str.replace`d over the result. A title that merely *equalled* `BARS_JSON` was substituted, and an
owner of `x onmouseover=alert(1) y` put a live handler on every bar link on the timeline, using no
character any escaper touches. Every JSON block is a template variable now, and
`test_no_page_is_assembled_by_substitution` parses `render.py` and `web.py` as syntax — not as text
— to keep `.replace(` and `.sub(` out of them.

**Allowlists, not denylists.** An image counted as remote if it started with `http://` or
`https://` — two spellings out of an unbounded set. `//host/a.png` and `HTTP://host/a.png` both drew
live `<img>` tags, referer included, which in a plan anybody can write to is one line of markdown
turning a shaping document into a tracking pixel aimed at everyone who opens it. It survived into
the static export, where there is no origin to appeal to. `_image` (`render.py`) now draws an image
only if it matches an asset this tool stored. There is no denylist of URL spellings that is ever
finished.

**A write the model cannot read back must be refused.** `PATCH /api/record` committed `title: 5`,
and eleven bodies like it, and every page then answered 500 forever — on a protected branch, so the
commit cannot be force-pushed away and the 500ing pages will not hand over the sha to craft a repair
against. `web.py` parses the patched text before writing and answers 422 naming the field and why.

**An invariant written twice will be guarded once.** The date arithmetic existed in three places and
one had the overflow guard: `Cycle.ends_on` and `_month_ticks` did not, so a build-weeks of 500000
typed into a form, or a `start_date` of 9999-12-31, killed nine routes permanently. It is one
function now — `days_after` and `within_the_calendar` (`model.py`), which bound *before* rounding,
because `round()` and `math.ceil()` both raise on infinity and `effort_weeks: .inf` is one
hand-edit away. If a guard is the same three lines in more than one place, it is one helper. Two
constants that are the same number are the same defect: `MAX_UPDATE_BYTES` and `MAX_BODY_BYTES` were
both written out as `256 * 1024` in two files, one bounding a socket frame and one bounding what may
be committed — and because a Yjs update is always larger than the text inside it, the transport
refused a body the policy would have taken, in silence. One is derived from the other now, and the
comment says which kind of bound each is.

**Empty must not look like broken, and neither must a failure.** A filter matching nothing, a plan
that failed to load, and a plan with no records are three different sentences, drawn inside the
table body with the control that gets you out of it. This is finding F1, and it keeps coming back
through new mechanisms.

**Assume the browser refuses.** `localStorage` throws on the property itself, before any method is
called — a private window, blocked cookies, an enterprise policy — and nine of twelve calls were
bare. The bare one at the top of the table's script killed it before the first row was drawn, so
the page in front of everybody was a heading and "17 of 17 shown" over nothing at all. Everything
goes through `remembered` in the shell now. A remembered width is a convenience; the rows are the
page.

**Comments say WHY** — what went wrong, or what the alternative was and why it lost. Nothing that
restates the line beneath it. `store.py`'s module docstring is the register: eight concurrent
writers sharing one worktree lost 87.5% of their commits to `index.lock` contention, which is why
there is no working copy, and why a single `repo.index` anywhere in that file gives it back.

## How to find bugs here

**This is the section worth the file.** Twelve rounds of adversarial audit ran on this branch, and a
green test suite missed every defect they found. Each round was cracked by exactly one question.

| Ask this                                                                              | What it found                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| What if a stylesheet meant for one page is loaded by another?                         | A capacity-meter `.bar` rule in the shared shell overrode the geometry of every timeline `<rect>`. The whole Gantt drew 140×8 and said nothing about dates.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| What if a value *equals* the mechanism instead of exploiting it?                      | Pages were assembled by `str.replace`. A title of `BARS_JSON` and an owner of `x onmouseover=alert(1) y` put a live handler on every bar link, using no character any escaper touches.                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| What if it is spelled a way the check did not enumerate?                              | `//host/a.png` and `HTTP://host/a.png` both drew live `<img>` tags past a `startswith(("http://", "https://"))`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| What does the write path accept that the read path cannot read back?                  | Eleven PATCH bodies committed and then 500ed every page permanently.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| The same arithmetic is written three times — which copies got the guard?              | Two of three date computations had none. A build-weeks of 500000 killed nine routes.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| Can the test tell the difference between the value resolving and the pixel appearing? | An outset `box-shadow` on a cell in a `border-collapse: collapse` table is never painted by Chrome. The test asserted the stylesheet resolved correctly, and it did, while nothing was drawn.                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| What do the diagnostic tools say when the thing is broken?                            | `openproj check` reported "0 blockers, 0 warnings" and `openproj render` wrote no files, on a plan that 500ed every page.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| What does a person with a terminal commit that this never tries to parse?             | Fifteen files that are not records — a pasted note with no `---` among them. Each took ten of eleven routes down permanently; `/healthz` alone answered, and `openproj check` died with a traceback on the first one and never mentioned the second.                                                                                                                                                                                                                                                                                                                                                                                                      |
| Two readers walk the same tree — do they agree on which files are records?            | `_people_at` matched on the first path segment while `load_repo` globbed one level, so a hand-committed `people/team/ann.md` was a second record for `ann` on every served page, invisible to the CLI, and `openproj check` said nothing.                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Which index space is that `int` in, and would anything say if it were the other one?  | `Room.absorb` measured a splice in Python code points and applied it to `pycrdt`, which addresses UTF-8 bytes. Both are `int`, an index inside a character silently appends at the end instead of raising, and every body with an em dash before the edit was rewritten in the wrong place — and committed.                                                                                                                                                                                                                                                                                                                                               |
| What has already run by the time this line reads that value?                          | The Yjs observer wrote the room's text over a restored draft *before* the branch that checks for one compared the textarea against what the server rendered. The check was therefore always false in exactly the case it was written for, and somebody's unsaved writing went into the box and then out of `localStorage`.                                                                                                                                                                                                                                                                                                                                |
| The invariant is written in two languages — which copy is guarded?                    | `byte_offset` fixed the server and a syntax test held it there. The browser's half of the same splice went on scanning UTF-16 code units, so a boundary between the halves of a surrogate pair spliced half a character: `👍 done` edited to `👎 done` left the browser holding one document and the room another, with nothing raising in either. Emoji were strictly worse with a socket than without one, and the mandated footer of this file is `🤖`.                                                                                                                                                                                                |
| What happens on the branch that decides *not* to act?                                 | Three of them said nothing at all. An update over the frame ceiling was dropped with `continue`, so a 263 kB paste produced no frame back and the room committed the text from before it. A Save with nothing to commit returned without answering, so the page stayed "saving" for ever and the shell queued every later banner behind it. And the two ceilings were the same number, so the transport refused a body the policy would have taken.                                                                                                                                                                                                       |
| What does the callee document itself as raising, and what does the handler name?      | `store.write` raises `StoreDiverged`, `StoreLocked` and `pygit2.GitError`; the room caught `(HTTPException, ValueError)`. An escape killed the timer task in `_watch`, and a dead timer has exactly one symptom: nothing is committed any more.                                                                                                                                                                                                                                                                                                                                                                                                           |
| Is the harness itself lying?                                                          | `tests/js/drive.js` handed this realm's `String` into the vm context it built, so `text.constructor === String` — how `YText.insert` tells a string from an embed — was false for every string the page made. Every insert became a one-unit embed with no text in it. A test written against that shim would have reported a defect the editor did not have, and passed one it did.                                                                                                                                                                                                                                                                      |
| What does *one* participant's socket do to everybody else's?                          | The room broadcast by awaiting `send_json` per member in turn. uvicorn's send begins `await self.writable.wait()`, cleared when a transport's buffer fills, so one member who stopped draining held that coroutine — and with it every other member's keystroke and the room's own timer, which reaches the same line. Three real sockets: the second member got nothing for thirty seconds, nothing was committed again, and `/healthz` answered 200 throughout.                                                                                                                                                                                         |
| Whose names end up in a line this server signs?                                       | Every write path built its commit message as `', '.join(fields)` — keys off the wire, verbatim. A field named `notes\n\nCo-authored-by: Mallory <…>` committed exactly that trailer, which git's parser, `git shortlog --group=trailer:co-authored-by` and GitHub all honour. On a branch whose whole point is that `Co-authored-by:` records who wrote a document.                                                                                                                                                                                                                                                                                       |
| Is the harness itself lying? (again)                                                  | `drive.js` copied a parsed element's text into `textContent` and never into `.value`, so a `<textarea>` answered `''` where a browser answers the record's body. `ORIGINAL_BODY` was therefore always empty in page mode, which flips the one branch in the editor that can lose unsaved work. Two of the three rounds before this one were misled by this same file.                                                                                                                                                                                                                                                                                     |
| Is the picture wrong, or is what we did to it wrong?                                  | The graph drew boxes lying across each other, and the question asked was whether cytoscape and ELK were the right libraries. They were. `packComponents` — written here — re-arranged the drawing afterwards by `cy.elements().components()`, which is edge-connectivity, and an edge on that page is a dependency and never containment. It took every group apart: 0 overlapping boxes became 17-21, 0 foreign cards became 29-70. Fifteen agents and forty-two library options later, the answer was to delete eight lines of ours. Measure immediately before and immediately after your own post-processing before you audit anybody else's library. |
| The page drew. Did the script finish?                                                 | Deleting that function took the `cytoscape()` constructor, `route()` and `paint()` with it, because the deleted range ran past the closing brace. The canvas still appeared, so it looked fine; everything after the throw simply never ran, and the error was thrown before any listener existed to report it. What caught it was a test written the same hour, failing for a reason that made no sense. `typeof x` throwing `TDZ` on a `let` is the tell: execution never reached that line.                                                                                                                                                            |
| Does the fix throw out the person who was working?                                    | The first version of the outbox evicted a member whose queue passed a byte ceiling. Three real tabs: a tab applying a burst of whole-document updates goes a megabyte behind for a moment and catches up completely, and it was thrown out beside the tab that was actually suspended — so the room emptied and committed nothing. *Behind* and *not draining* are different things, and only a clock can tell them apart.                                                                                                                                                                                                                                |

Behind all twelve is one habit: **ask the question in the medium where the answer lives.** In
practice that means:

- **Render pages and parse them in a real DOM.** A substring cannot tell markup from text; a parser
  can. Five escaping bugs shipped under tests that all asserted on substrings of the page.
- **Drive the shipped JavaScript rather than grepping it.** The table's rows, the timeline's
  tooltip, the combobox popup and the cycle roster are built at runtime and appear in no rendered
  file. `tests/test_injection.py` runs those exact scripts in node and hands what they assign to
  `innerHTML` back to the same parser. The room is driven the same way: `{socket: true}` gives
  `drive.js` a `WebSocket` the test moves frame by frame, and what the page puts on that wire is
  applied to a real `Room` — because the claim crosses two CRDT implementations and a copy of
  `typed()` written in the test would only prove the test agrees with itself.
- **A shim is a realm, and a realm is a thing libraries ask about.** `drive.js` builds its sandbox
  out of node's `vm`, and the context it makes already has every ECMAScript intrinsic; handing the
  outer realm's copies in shadows them. Nothing notices until a library compares one —
  `text.constructor === String` is how Yjs tells a string from an embed — and then every insert the
  page makes is stored as an embed with no text in it, silently, in a harness whose whole job is to
  say what the page really does.
- **Resolve the real cascade when the claim is about specificity.** `tests/cascade.py` weighs
  selectors the way § Selectors 4 does and answers which rule wins, by name. A rule being *in* the
  stylesheet says nothing about whether it wins, which is the only thing a reader sees.
- **Use a real browser when the claim is about pixels.** `tests/browser.py` drives headless Chrome.
  A resolved value is a promise about pixels that a stylesheet cannot keep on its own.
- **Use a real server and a real socket when the claim is about backpressure.** `TestClient` speaks
  ASGI directly and its send never blocks, so under it a member who stops draining is merely a
  member who is slower — and the whole defect is that uvicorn's send is not. There is no kernel in
  that harness and therefore no `writable` event to clear. `tests/test_coedit.py`'s `serving`
  fixture is a real uvicorn on a real port, and the unresponsive member is a real client with a
  small receive window that genuinely stops calling `recv`.
- **Attack through the API, not by editing files.** The eleven unreadable PATCH bodies went in
  through the write path; nothing you can do by hand-editing a fixture would have found them.
- **Mutation-test your own checker.** Two of the harnesses used here had bugs that made their checks
  pass vacuously. Break the thing on purpose, watch the test fail, then put it back.

And two things that look like evidence and are not:

- **A hostile-versus-benign comparison cannot see a defect that affects both.** The census in
  `test_injection.py` renders the same plan twice, once with a payload in every field and once with
  an ordinary sentence, and demands the same element tree. A marker substituted into both pages
  equally is invisible to it. That is why there is a second corpus.
- **A corpus that does not contain the one string that matters proves nothing.** `markers()` reads
  the marker list out of `render.py`'s own source with `ast`, so a tenth marker lands in the corpus
  on the commit that introduces it. A list written down by hand is a list that goes stale, and going
  stale is exactly how the nine shipped.

## Design

**When you qualify a selector to win a fight, work out what else it now beats.** Twice in one file
in one week. `dd, td.edit { position: relative }` in one page's stylesheet stole `position: sticky`
from the table's title column, so it kept the `left` meant for a sticky box and shifted 187px right
over priority and status. The `.table-scroll` qualifier added to fix *that* made the frozen columns
(0,2,0) and silently outranked all three rules written to correct them: both frozen headers dropped
to z-index 1 and were painted over by their own rows, the title header lost its bottom rule, and a
problem on either column lost its ground. CSS classes cancelling each other out is this file's
characteristic failure. Say in the comment which way the cascade resolves, and resolve it rather
than guessing.

**Structure is information.** A structural device should encode something true rather than
decorate. The status ladder is the example: its order means "how far this is from the page's
ground", which is why it survives colour blindness instead of merely looking tidy. A device that
encodes nothing is a device to cut.

**Copy is design material.** Name things by what a person controls, never by how the system is
built — `missing_required_fields` was on screen for months, and `HUMAN` in `render.py` is now the
one map, because five pages inventing their own is how `in_progress` became "In progress", "in
progress" and "in_progress" on the same screen. A control says exactly what will happen and keeps
the same word through the flow. An error says what went wrong and how to fix it, without
apologising and without vagueness. An empty screen is an invitation to act.

**There is a quality floor, and you meet it without announcing it**: responsive, visible keyboard
focus (`:focus-visible` with `outline: 2px solid var(--focus)`, asserted on every page), reduced
motion respected. That last one is true of the code rather than aspirational. The shell carries one
`@media (prefers-reduced-motion: reduce)` block, blanket and `!important` — each page's own
stylesheet is inlined immediately after it and would otherwise take the tie on order. The app has
two animated rules and `test_the_app_moves_in_two_places` is their inventory — a tripwire rather
than a ban, and what a third has to pass is that it is inside the shell's reach and not on a canvas.
The first is `#grip::before`, the width handle on the record page and the create form, and those
are not the only pages that carry the rule: `_DETAIL_STYLE` is inlined by the record page, the
create form, the cycle page, the cycles index and the deck, so the last three ship a fade with no
`#grip` to move. Inert there, and exactly why the floor belongs in the shell rather than beside the
rule it switches off. The second is `.hill-ball`,
which rolls between its stops when a status changes; its duration is a `--roll` token so that a drag
can switch the roll off without writing a second `transition:` into the stylesheet. CSS cannot reach a canvas:
cytoscape's layout runs at `animate: false` and has to stay there, or the graph moves for a reader
who asked it not to. The floor covers the reader who is not looking at the screen as well. Every
control carries a name that reader can find — a real `<label for>` or an `aria-label`, and a
`<dt>`/`<dd>` pair is not one. A `placeholder` is not one either: it is the last thing the name
computation falls back to, and it is gone the moment anything is typed. Every editable surface has a
keyboard path as well as a pointer one, and what the app announces goes into a live region: a save
announced only visually has not announced itself. One audit found five of these at once — no control
named anywhere, the table dblclick-only, and not one live region in the rendered output.

**One save model per page, and it is visible.** The cycle page autosaved some fields while its
setup fields waited on a Save button parked off-screen at the top, and nothing said which was
which — so an edit you thought you had made was gone, and one you thought you still had to commit
was already committed. Nothing silently autosaves beside something that does not: a page picks one
model and shows it, in a bar that carries the dirty state and confirms the save landed.

**Take a screenshot.** The defects that survived longest are the ones no agent could see. The frozen
column's edge resolved to exactly the value every test asserted, on exactly the element they
asserted it on, and Chrome painted nothing — an outset `box-shadow` on a cell in a collapsed table
is not a dimmer line, it is no line. The Gantt drew every bar 140px wide for a whole round. If a
claim is about pixels, look at the pixels.

## Decided against, and not to be re-opened

These lived in `docs/` until the documentation was cut back to what a reader of a plan needs. They
are here because the reason is the whole value: without it each one gets proposed again.

`docs/` is now the user guide and nothing else — quickstart, the practice, the model, the
architecture. The design records that used to sit beside it are in `design/`, which has its own
index: the editor's library audit, the drawing subsystem, the deferred push, what HackMD actually
contained, the work queue, and the probes.

**Asked for at the tailoring pass, 2026-08-16, and declined.** `postponed` as a bet outcome —
leaving a pitch `ready` says the same thing, and it produced a better idea instead, the notes box on
the cycle page. Appetite in cycle units — appetite is person-week effort and the developers divide
it; "full cycle" on the team's own sheet is staffing shorthand, not a second unit. A roster grouped
by institution — if institutions turn out to matter, the answer is separate plans and separate
deployments, not a grouping column. An availability field that admits uncertainty — better a lie
that forces a good estimate than a field that accepts `some time > 0`. A `buggy` status — work that
is wrong does not get merged; it goes back to `in_progress` or is shelved.

**Never built.** Notification infrastructure is its own project, and Slack exists. User-defined
custom fields mean editing the model and running a migration — the honest cost of a field every page
has to know about. A PR-based editing workflow is what git already is, and the premise of this tool
is that a pull request is the wrong default for a plan. Time tracking, burndown charts and
per-project permissions were out of scope in the first requirements list and nobody has asked since;
no argument was ever recorded for them, and each would need a second source of truth before there
could be one. Inline comments and resolved threads were on this list as the first piece of plan
state that would not be a file — a second store, a second permission model and a second
notification path. They were built on 2026-12-08 by refusing all three: a thread is a file,
`comments/<id>.yaml`, committed like a record; whoever may edit the record may comment on it; and
there are no notifications, because Slack still exists. Real-time co-editing was on this list until
`coedit.py`, excluded on the grounds that compare-and-swap *is* the design, and that argument still
holds for everything except the body of one document two people are writing at once.

**The six status marks stay characters and are not small hills.** The reason used to be that the
same marks go inside `<option>` elements and an option is a string; that stopped being true when
status left the native `<select>` and became the hill, so what is left is the drawing itself. Mocked
against the real stylesheet at 26×11, `shelved` reads as a ball floating inside the hill instead of
resting on the ground under it, and `ready` and `shaping` are two dots a few pixels apart, in the
one column already under width pressure.

**A mistyped drawing path in a body is a silent broken image, and nothing here was built to notice.**
`drawings/` is flat and holds no records — one PNG per drawing, named by its id — and unlike
`assets/` it is mutable, rewritten in place by `Store.put_drawing`. It is invisible to the record
model by construction rather than by omission: `record_paths_in` drops every non-`.md` path before
the question is ever put to it, `_plan_files` only ever globs `*.md`, and `SEARCH_FIELDS` reads
record fields and never a blob. So there is no banner and no `openproj check` line for a bad path.
`seed/` ships no drawings either, because `cli.py`'s `_seed_files` filters to `.md` and `.yaml`.

**Names, and not line numbers, in every document here.** Three of the five references one paragraph
of `data-model.md` carried were already wrong within a fortnight — `_plan_files` had moved from 1611
to 1593 and `_seed_files` from 163 to 151 — and a stale line number is worse than none, because it
sends the reader to a line that says something else with every appearance of being the right one.

## How to test here

- **Test the behaviour in the medium where it happens.** If the claim is about pixels, the test has
  to tell painted from unpainted, or say in its own words why it cannot.
- **A test that would not have caught the defect it is written for is not a test.** Delete the fix,
  watch the test fail, put the fix back. Twelve rounds have each shipped one defect a green suite
  missed, and the last three all destroyed somebody's writing without a word: a splice measured in
  code points and applied in bytes, an observer that overwrote a restored draft before the line
  written to protect it could read the box, and the same splice in the browser cutting emoji in
  half. That last one went out under 1160 passing tests, and the reason is written down — **no test
  drove the editor with anything but ASCII.** A corpus that does not contain the one string that
  matters proves nothing, and "has an emoji in it somewhere" is not that string: the case is a
  splice boundary *inside* a surrogate pair, and two of the five bodies in
  `test_an_edit_across_an_emoji_reaches_the_room_as_the_character_it_was` are there as the controls
  that passed with the defect in place.
- **Derive fixtures from the code where the code is what varies.** `markers()` reads `render.py`;
  `required_at()` runs the gate over a blank record rather than restating it, so it cannot drift
  from the rule it mirrors — it *is* the rule.
- **State a property as narrowly as it is true.** The scheduler's third property is narrow on
  purpose: adding an item that shares no worker and no ancestor with an existing item never moves
  that item's span. The looser "adding an unrelated item never moves anything" is false under a
  capacity-1 resource model, and a test asserting it flakes and gets deleted by whoever meets it.
- **Report skips.** `addopts = "-ra"`, deliberately not `-q`: a `-q` there turned the documented
  `pytest -q` into `-qq`, which suppresses the summary line entirely, and thirty-four JS tests
  skipped silently when node was absent.
- **`node` and Chrome are needed to test, not to build or run.** The JS-driven tests and the pixel
  tests skip with a stated reason when the binary is missing, and a suite missing them is green for
  the wrong reason. A machine that gates a merge should have both.

**Do not run pytest on this machine. Commit, push, and read CI.** Not the whole suite, not one
file of it — jcanton, 2026-08-21: *"no running suite locally, commit and run on CI"*. The local
loop is one command:

```bash
uv sync
uv run ruff check .
```

Then push and open the PR. The whole suite is CI's, in `.github/workflows/ci.yml`, and it is what
gates the merge. See *The tests run in CI, not on the laptop* below for why, and do not talk
yourself back into a local run because you are nearly finished, or because the suite you have in
mind is a small one — that is exactly when it costs the most and tells you the least. **It answers
in about three minutes**, which is less time than reading the diff it is gating, so there is
nothing a local run buys you but a hot laptop.

The one thing this does not forbid: running **a single test function** (`-k one_exact_name`) to
reproduce a failure CI has already reported. That is debugging, and it is a few seconds. Two of
them is a suite, and a suite is CI's.

ruff: line length 100, target py312, `E,F,I,UP,B`.

## The tests run in CI, not on the laptop

`ruff check .`, then open the PR. Every test is CI's job — `.github/workflows/ci.yml` runs the
suite on every pull request, with real Chrome and real node, on hardware that is not somebody's
working machine.

**It is ten jobs, not one, and the shape is load-bearing.** `lint` is ruff alone and answers in ten
seconds, deliberately not depended on by anything: a lint error and a test failure are different
news and you should get both in one run rather than the first one twice. Then eight `suite` groups
run the tests in parallel on eight machines. Then `check` fans them in, and **`check` is the name
branch protection requires, so it must not move**: a `strategy.matrix` on a job named `check`
reports one differently-named check per leg, none of them called `check`, and the merge button goes
green while every leg is red.

**The groups are cut by measured duration, not by hand.** `pytest-split` reads `.test_durations` —
one recorded time per test — and divides the collected list into eight contiguous runs of roughly
equal cost. Nothing names a file anywhere. This replaced five hand-written lists in
`.github/shards/` on 2026-08-27, and the reason was arithmetic: `tests/test_editor.py` had grown to
**26.0% of the suite** against the 20.0% a perfect fifth would be, so one file needed more than a
whole leg and no arrangement of file lists could be balanced at all. Eight groups come out
113-124s against the 254s that one file costs, and the worst leg is 2s off the ideal.

Three things follow for anybody adding tests. **A new test needs no registration** — it is collected,
so it is in exactly one group whether or not it has ever been measured, and the old way of falling
out of the gate entirely is gone with the lists. An unmeasured test is given the average, so what a
stale table costs is balance and never coverage. **Re-measure when it drifts**, with one serial run:

```bash
uv run pytest --store-durations
```

`test_the_durations_table_still_knows_what_the_suite_is_made_of` in `tests/test_harness.py` is the
alarm — it fails when a whole test file has never been measured, or when the table knows less than
80% of the suite. And **the contiguous algorithm is the choice, not the default landing on us**:
the greedy one balances marginally better and scatters a file's tests across groups, which
`tests/test_coedit.py` cannot have — real sockets, a real uvicorn on a real port, literal
`sleep(0.5)` budgets, which need to stay serial and in order in one process.

This is not a licence to push carelessly. It is a decision about where eight minutes of CPU and
several gigabytes of RAM should be spent — jcanton, 2026-08-20, on a machine that has already been
taken down once by a runaway walk in this repository's own test corpus, and that regularly has two
agent sessions on it at once. A full local run competes with the thing you are trying to help with.

"Targeted suites locally" is what this section used to say, and it did not hold: a targeted suite
here is `tests/test_render.py` or `tests/test_graph_layout.py`, each of which is three to five
minutes of a real browser. The rule was followed to the letter and cost exactly what it was written
to prevent, several times in one night. So the line is drawn where it cannot be argued with —
nothing, not even the one file you just edited.

A red CI is a normal thing to fix on a branch rather than a failure of process. It costs about
three minutes of somebody else's hardware and none of jcanton's.

**A pull request GitHub cannot merge gets no CI run at all.** The workflow triggers on
`pull_request`, which checks out `refs/pull/<n>/merge`, and that ref does not exist while GitHub
reports the PR `mergeable: CONFLICTING` — so the branch sits with nothing running and nothing red,
which is indistinguishable from a run that has not finished yet. If the answer has not arrived in
five minutes, ask `gh pr view <n> --json mergeable` before you ask anything else.

That question is the whole diagnostic again, and it was not for one night. `pull_request` carried a
`branches: [main]` filter, so a PR opened against any other branch matched no trigger and got no run
— with `gh pr checks` answering "no checks reported", the same words it uses while a run is queuing,
on a PR that reports `MERGEABLE`/`CLEAN`. **Stacking is therefore a supported thing to do here**: a
branch may be based on another branch's unmerged PR, its own PR gates the stack as it will actually
land, and it needs no retargeting to be verified. The filter is gone; `push` stays pinned to `main`,
which is the branch everything is cut from.

Two habits that follow from it. Push before you are certain rather than after, since the answer
costs you nothing and arrives in about three minutes — and while it runs, keep working on the next
thing rather than watching it. And if you ever do have a process to stop, look at what you are
stopping first: `pkill -f pytest` on this machine kills the OTHER session's suite too, and leaves
its headless Chrome orphaned.

**Screenshots and probes are not the suite.** Rendering a page and looking at it, or driving one in
Chrome to answer a specific question, is how a visual change gets checked at all; that is a single
short-lived browser, not a test run, and it stays welcome.

## Reviewing a plan as an agent

An agent reviewing a pitch writes what a person would, through the same file:

```bash
openproj comment pitch-0a0001 . "Is six person-weeks the appetite or the estimate?" --as LOGIN
openproj comment pitch-0a0001 . --on "hand-fitted" --suggest "hand-tuned" \
    "Nothing was fitted." --as LOGIN
openproj comments pitch-0a0001 . --json
```

`--as` is a login in the plan, or `OPENPROJ_AS`, and the command refuses without one rather than
inventing an author. `--on` takes the words exactly as the file has them, and enough of them to
appear once; an ambiguous quote is refused with that sentence, not anchored to the first match.
`--commit` commits; without it the file is written and the git commands printed, the same contract
as `openproj new`. Never write `comments/*.yaml` by hand — the anchor is computed from the record
at a commit, and a hand-written one is a thread that is outdated on arrival.

## Commits

A short imperative subject that states the change as a fact about the product rather than as a
description of a diff — "A status is a rung on a ladder and a shape, not a hue", "A page is
rendered, not rendered and then edited" — then a body saying what was wrong and why this is the fix.

Anything written on jcanton's behalf ends with exactly this line, and nothing after it:

```
🤖 Written by an agent on behalf of @jcanton
```

No `Co-Authored-By`, no `Claude-Session` trailers.

## Look for it before you write it

Before building a feature, look for the library or extension that already does it, and weigh
that against writing it. Write down what you found and why you chose as you did — in the commit
that builds it, so the next person inherits the search rather than repeating it.

This is not a preference for dependencies. `No npm, no build step, no CDN` is still the rule, and
it decides most of the answer: a candidate is only a candidate if it ships a file that can be
vendored into `static/`, checksummed in `SHA256SUMS`, inlined into a page, and read by a person —
and if its licence is compatible with BSD-3. What it costs is bytes on one page, and that is a
number you can put beside the alternative.

What it saves is usually not the happy path. The gestures this repository has hand-rolled and got
wrong are the ones a library gets right: drawing a dependency by clicking two nodes was written
here and works; dragging a node into another box to refile it was written here, shipped, and had
to be removed the same day because a compound's outline follows the child being dragged and there
was no point on the canvas that meant "outside". `cytoscape-compound-drag-and-drop` is 14 KB and
had solved that; it existed the whole time.

And the answer is allowed to be no. `cytoscape-edgehandles` draws exactly the connection preview
that was hand-rolled here, and it was refused in the same pass: it reaches for `lodash.memoize`
and `lodash.throttle` as globals, so taking it means vendoring lodash to draw a line. Written
down here because "we looked and it did not fit" is the finding somebody would otherwise spend an
afternoon re-discovering.

The same question applies to the layouts underneath: dagre knows nothing about compound nodes, so
it lays a nested plan out as though it were flat, which is why the graph fitted into 7% of its
canvas and drew edges through boxes. ELK's layered algorithm is hierarchy-aware. That is a 1.5 MB
answer to a problem no amount of parameter tuning here was going to solve.

It also returns routed bend points, and this said so for a fortnight while the page threw them
away: `cytoscape-elk` applies positions to the non-parent nodes and never reads an edge's
`sections`, so every edge on the graph is cytoscape's own `round-taxi`. Audit what a library
gives you, and then audit whether the adapter in between is passing it on — the second question
is the one nobody asks.

The same question was asked of a whole plugin and answered no. `frontend-design` was read and not
installed: it is written for greenfield work with an open visual brief, where the risk is looking
templated, and this is a dense internal tool with an identity already. Four of its points survived
the translation and are in *Design* above — what a qualified selector now beats, structure is
information, copy is design material, the quality floor — each kept because it named something
this repository had already got wrong or nearly did. The rest answered a question we do not have.

The audit is three questions: does something already do this; can it be vendored under the rules
above; and what does it cost against what it replaces. A "no" to any of them is a fine answer —
it is the unasked question that is expensive.

## Tag when you deploy

The running revision has to have a name. Cloud Run knows a container digest and the service page
shows a revision id; neither of those is something you can check out, and "which commit is live" was
answered for months by reading a sha out of a deploy log. So: bump `pyproject.toml` and
`src/openproj/__init__.py` — they are two files and they have already disagreed with each other and
with the newest tag — run `uv lock`, because CI installs `--locked` and a bump without it goes red,
then tag `main` and deploy that commit.

Versions are cheap here. The plan is on GitHub and this service holds no data, so a tag costs one
command and buys the ability to say what is running, and to put a release beside it saying what
changed. 1.0.0 waits for adoption, per jcanton.

**The order is merge, then tag, then deploy**, and it is that way round because a tag names a commit
on `main`. Tagging a branch and merging afterwards gives the release a sha that no longer exists as
anything you can check out.

**`main` is protected, so the bump is a pull request like any other change.** Pushing the version
commit straight to `main` is rejected — *"Required status check `check` is expected"* — and the tag
has to name the commit that ends up ON `main`, which is the merge, not the commit you wrote. So the
tag is cut after the merge and never before it.

```bash
gh pr merge <n> --merge          # only when `check` is green; jcanton says when
git checkout main && git pull
git checkout -b release-X.Y.Z
# bump pyproject.toml and src/openproj/__init__.py, then:
uv lock                          # CI installs --locked; a bump without it goes red
git commit -am "vX.Y.Z" && git push -u origin release-X.Y.Z
gh pr create --base main --title "vX.Y.Z"
# wait for `check`, merge it, and only then:
git checkout main && git pull
git tag vX.Y.Z && git push --tags
./gcloud_deploy.sh <env file>    # from the repository root; the file is in the PLAN repo
```

**Where it runs is not written here.** Which Google Cloud project, which region, which plan and
which org are facts about a deployment and not about the tool, so `gcloud_deploy.sh` reads every one
of them from an env file that lives in the plan repository: `./gcloud_deploy.sh <env file>`, where
`deploy/example.env` in this repository is the form with every value blank and every explanation
kept, and `openproj init` writes the filled-in one as `deploy/openproj.env` when asked. The tool's
source names no deployment, so a grep of this repository for a cloud project id or a service URL finds nothing —
the one known deployment is documented in its own plan repository's `deploy/README.md`, not here.
The script is idempotent — everything it creates it checks for first — so a second run redeploys
the current commit and leaves the service account, the registry and the three secrets alone. It
prompts for exactly one thing, the OAuth client secret, and only when
`openproj-oauth-client-secret` does not already exist; once it does, the deploy is unattended.

Afterwards, ask the service what it is running and check it against the tag. That is the whole
point of tagging, and it is two commands, with `SERVICE` and `REGION` from the env file and the URL
the deploy printed last:

```bash
gcloud run services describe "$SERVICE" --region="$REGION" \
  --format="value(status.url,status.latestReadyRevisionName)"
curl -s "$URL/api/health"
# {"ok": true, "head": "<the PLAN's commit>", "version": "0.12.0"}
```

`version` is this code's and moves only on a release; `head` is the plan's and moves whenever
anybody saves a record. Read one for the other and you will conclude a deploy landed because
somebody edited a pitch. And ask `/api/health`, not `/healthz`: on Cloud Run, Google's frontend
answers `/healthz` with its own 404 page and the request never reaches the container — so the one
URL that is meant to prove the service is alive is the one that cannot reach it.

**One region, and delete the ones you stop using.** The first deployment went to `europe-west6`
(Zurich) and moved to `europe-west1` for the free tier. The Zurich service was not deleted, and on
2026-08-20 it was still **live and serving** — a public URL answering 200 with three-day-old code,
on its second revision while west1 was on its fifteenth. Secrets in Secret Manager are project-wide,
so that forgotten copy held the same GitHub App key that can write to the plan repository. It and
its Artifact Registry repo (153.6 MB of images) were deleted that day. A region you have stopped
deploying to is not dormant; it is a second instance of the tool with nobody watching it.

## Type checking: measured, not adopted

Measured on 2026-08-18, with `ty` 0.0.72 and `mypy` 2.3.1:

```bash
uvx ty check src/     # 41 diagnostics
uvx ty check          # 419, once the tests are included
uvx mypy src/         # 44 errors in 9 files
```

Neither is in CI. The reason is not "too many to fix" — it is what the errors turn out to be when
you read them. They do not scatter across the code; they fall in two heaps, and the larger heap is a
rule this file argues for.

**Most of them are `validate_all` seen from outside.** Every field is optional at the type level and
requiredness lives in one function, so nothing reading a signature can know that a gate already ran.
`build_end` is `date | None` where `_matches_predicate` (`index.py`) compares it against `span.end`,
although that function returned already if the cycle's window was missing — the guard is real, it
just lives in a different expression than the call, and no checker connects the two. `Record` has no
`person_weeks` at all, because `kind` is a runtime discriminator rather than a tagged union.
Going green on this heap means an `assert` or a `cast` at each site, which takes the guarantee out
of the one place this file says it lives and scatters copies of it across the callers. That is the
trade the number is quietly asking for, and by the rule above — an invariant written twice will be
guarded once — it is the wrong one.

**The rest is the shape of other people's stubs.** Thirteen of the 41 are one call, in `app_jwt`
(`github.py`): `load_pem_private_key` returns a union of fifteen key types, and every one of them
files its own complaint about the `key.sign` beneath it. Most of what is left is pygit2's
`Tree | Blob` and `None | Object` in `store.py`, and a missing `uvicorn` stub in `cli.py`. Six files,
and nothing like 41 separate problems.

So: not wired in, and the number written down instead. A gate nobody can go green against is a gate
that gets switched off, and a config carrying a hundred ignores is a worse lie than an honest count.
Re-run the three commands before arguing about this — the first heap is the kind of narrowing `ty` is
still growing, and some of it will go away without anybody editing a line of `src/`.

🤖 Written by an agent on behalf of @jcanton
