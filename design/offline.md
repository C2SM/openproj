# Working without the network

Designed 2026-11-29 with jcanton, in one grilling session. Nothing here is built
yet. What follows is the decision and the reasons the alternatives lost, written
before the code so the code has something to be held against.

The ask was: a laptop's connection drops, for a tunnel or for a day — can the
plan and the app be cached, the work go on, and everything be pushed when the
network comes back, with conflicts settled on the side that was offline?

## What already existed, and why that decides most of it

Most of the hard half was already built, for a different reason.

- A save is a commit on a local clone that answers at once; `pusher.py` lands it
  on the remote afterwards (`deferred-push.md`).
- An unreachable remote is not a rejection: the backlog stays and the pusher
  backs off. Idle, it fetches every 60s to pick up everybody else.
- A rejected push is recovered by rebase-by-recommit — fetch, replay every
  local-only commit through the same per-key frontmatter and per-line body merge
  a save uses — and a genuine overlap is never dropped: it is parked on
  `openproj/stranded-<sha>` with a pull request.
- `PATCH /api/record` takes a base older than HEAD by design, because a restored
  draft carries the commit it was drafted against, and the compare-and-swap
  merges it.
- Record ids are `mint_id`'s six random hex characters, not a counter, so two
  laptops creating records offline cannot mint the same one.

So `openproj serve` on a laptop, against its own bare clone, is very nearly
offline mode already: git is the cache and the pusher is the sync loop. What it
lacks is identity, credentials, a ceiling that suits a laptop, and somewhere for
the author to settle a conflict.

## Two problems, not one

**A drop under the hosted app** — thirty seconds or a train ride of tunnels,
with the tab already open — is a browser problem: keep the failed save, with its
base commit, and send it again.

**Being offline from the start** — opening openproj with no network at all — is
a question of where the server runs, and the answer is on the laptop.

They are built as two tracks, and the first ships first because it needs no
install.

## Track one: the hosted tab keeps its saves

### The 10-minute ceiling is not what stops you

It was proposed during the session to "extend the temporary drop past the 10
minutes and 50 commits". That ceiling — `PILE_CEILING_COMMITS` and
`PILE_CEILING_SECONDS` in `store.py` — belongs to the hosted *server*, and is
about the server failing to reach GitHub, where the disk is memory and a recycle
loses the backlog. When the laptop drops, the browser cannot reach the hosted
server at all, so that ceiling never comes into it. The queue below lives in the
browser and has no ceiling of its own.

### The queue

- A save that fails for want of a network is kept in `localStorage`, through
  `remembered`, with the commit it was based on.
- Edits coalesce: one newest value per record per field. Replaying each
  keystroke's save would write intermediate values into the decision log.
- On the browser's `online` event, and on the next page load if the tab was
  closed, each record's queue goes as one ordinary PATCH. The server's merge
  already reconciles a stale base per key and per line, so the browser keeps
  intent and nothing else.
- A clash is the ordinary 409, with your value still in the control.
- A 401 on the resend — the GitHub session lapsed during a long drop — keeps the
  queue, says "signed out — sign in to send 3 saved edits", and sends after the
  callback. A refusal for being signed out must not empty the queue; that is
  AGENTS.md's "branch that decides not to act" again.

### What works without the network, said in words

In an open tab: fields and bodies of the records on screen — table cells, the
hill, cycle fields. Not create, delete, promote or rekind: each needs the
server's answer before the page knows what exists, and a create replayed after a
silent drop is how a plan gets two of the same record. Those controls stay on
screen and answer "Creating a record needs the network" rather than vanishing,
because hidden controls make a working page look broken.

The header pill says "Offline — 7 edits waiting in this tab". When some of those
clash, it says "2 of 7 clashed" and links to the resolve page below. Accepting
that "there may be conflicts when back online" is only honest if each conflict
has somewhere to be seen; otherwise it is a lost edit.

### No service worker, in v1

A service worker would let a closed tab be reopened offline. It lost because
every page it served would be a page of dates and rollups derived before your
queued edits, plus a cache to keep in step with every release — a stale-data
feature that looks like it works. The queued edits already survive the closed
tab; what is missing is a page to see them on until the network returns, and
track two is the honest answer to that. Revisit if "I closed the tab in a tunnel
and could not get back" actually happens.

## The resolve page, shared by both tracks

One page per conflicting record: the original, yours and theirs, side by side,
per field and per body hunk. It draws what `_merge_frontmatter` and
`_merge_body` already report, and adds no merge of its own. Resolving is an
ordinary save on top of the current tip. Drawings are PNGs and cannot be merged:
both images, and "keep mine" or "keep theirs".

## Track two: a local server on the laptop

### Rejected: rebuilding the server in the browser

The alternative was a service worker and IndexedDB in front of the hosted app.
Every derived date, the scheduler, `validate_all` and the renderers are Python;
an offline page either re-implements them in JavaScript or shows dates that
ignore your own edits. "An invariant written twice will be guarded once" is the
whole argument against it.

### What changes on the server

- **The ceiling follows the disk, not the deployment.** The pile ceiling exists
  because Cloud Run's disk dies with the instance. On a laptop it would refuse
  every save ten minutes into a tunnel. It is decided once at startup, by the
  server being `--auth local`, and not by a flag somebody has to remember. As
  built, that is the whole test: a laptop's server is the one whose disk is
  known to outlive it, and guessing persistence from the environment (Cloud
  Run's `K_SERVICE`) would have switched the ceiling off for every test and
  every Docker deployment along with it. The fork
  guard stays exactly as it is: a remote that lost a commit it held is a fork
  wherever the server runs.
- **`--auth local --as <login>`.** No sign-in screen, refuses to bind anything
  but 127.0.0.1, and authors every commit with exactly the signature the hosted
  server would give that login, so `git log --format=%an` cannot tell offline
  from online. The login is the plan's and is never guessed from `git config`,
  for the reason `openproj new --as` already gives. `--auth dev` lost because it
  signs everybody in.
- **`Saved-offline: <hostname>` trailer.** jcanton asked for a label. The author
  must stay the person, and the committer does not survive: rebase-by-recommit
  keeps author and message verbatim and re-mints the committer as the bot. So it
  is a trailer, readable with `git log --format='%(trailers:key=Saved-offline)'`.
  It means "made on a local server", which the server knows for certain, rather
  than "made while unreachable", which flickers. It is a constant written by the
  server, never anything off the wire — the forged `Co-authored-by:` of
  AGENTS.md is what a trailer built from input becomes.
- **Credentials.** Push through the existing `OPENPROJ_REMOTE_USER` /
  `OPENPROJ_REMOTE_TOKEN` pair: on GitHub a fine-grained token scoped to the
  plan repository with contents and pull-requests write; on a Forgejo, its own
  token. `C2SM/icon4py-plan`'s `main` protection, checked 2026-11-29, requires
  no pull request and no status check, only no force-push, so a member's token
  may push to it. SSH lost: the credential callbacks only know `UserPass`, and a
  second credential path in `store.py` for one mode is a second thing to
  guard — while a token scoped to one repository is a smaller key than an SSH
  key that opens everything. `gh auth token` is a documented fallback only,
  because it is broad. Opening the stranded branch's pull request goes through
  this token too; the GitHub App never reaches a laptop.
- **Version.** The local server refuses to start on a plan whose
  `schema_version` is newer than it knows: writing to a plan it cannot fully
  read is how one record comes to fail for everybody. Online, it reads the
  hosted `/api/health` `version` and says "this laptop runs 0.85, the team runs
  0.87 — `uv tool upgrade openproj`". That is server-to-server, which the
  network rule allows.

### Setup and lifecycle

`openproj offline setup --plan <url> --as <login>`:

- a bare clone under `~/Library/Application Support/openproj/<plan>.git`;
- the token in `~/.config/openproj/<plan>.env`, mode `0600`, the same shape as
  `deploy/example.env` rather than a format of its own;
- a launchd agent on macOS, a `systemd --user` unit on Linux, and the `serve`
  line printed anywhere else;
- opens the hosted page with `?local=<port>`, which arms the switch below.

The server runs always, so the clone stays fresh through the 60s fetch. It is
the one you *use* only when offline; online, you stay on the hosted app. Using
it always lost on co-editing: two people "co-editing" would be in two rooms on
two servers, writing apart and clashing at push.

### The switch, and carrying the queue across

A hosted page cannot detect a server on `localhost` — `connect-src 'self'`, and
it should not probe your machine anyway — but it may link to one. So the switch
is a link to the same path on the other server, in the header on the right:

- **Hosted:** "Work offline", drawn only in a browser that opted in. The opt-in
  is the first time the local server sends you to the hosted URL with
  `?local=<port>`; nobody else sees a link that leads nowhere.
- **Local:** a pill always on screen, in a colour of its own defined in all
  three token blocks — "Offline · on this laptop · 14 not sent", then "Back
  online — all saved, switch to <hosted>", or "2 to resolve" linking to the
  resolve page. It never redirects by itself: you may be mid-sentence.

jcanton's case: you notice the drop in the first tunnel, more are coming, and
the hosted tab holds unsent edits. They come with you. "Work offline" opens
`http://127.0.0.1:<port>/import#<the queued edits>`; the fragment never reaches
any server, the local page reads it and asks "Apply these 7 edits from the
hosted tab?", and only that click writes. The click is not optional: without it
any website could navigate you to the same link and write to your plan as you.
Each edit keeps its base commit, which the clone has because it was fetching
until the drop, so it merges exactly as it would have on the hosted server.

### Conflicts, settled on the laptop

On the hosted server a commit that conflicts at replay has nobody to ask. On the
laptop the author is sitting there. In order:

1. Push the stranded branch and open its pull request, so the work is on the
   remote before anything else happens — the laptop may die.
2. Show the resolve page.
3. The resolution is an ordinary save on top of the remote; it closes the pull
   request and deletes the branch. If you never get to it, the pull request is
   the record.

## Out of scope

- **Co-editing across a drop** is left to the editor's own reconnect and draft
  handling, the most audited code here. If it does not survive a long drop,
  that is its own fix.
- **Windows** gets the `serve` command printed, not a service.

## Order of work

Stacked pull requests, each useful alone; stopping after 2 is a fine outcome if
the train is the whole use case.

1. The hosted tab's queue, the offline pill, and the "needs the network"
   sentences.
2. The resolve page, shared, starting with the queue's clashes.
3. The local server: ceiling by disk, `--auth local --as`, the trailer, the
   version check and the schema stop.
4. `openproj offline setup`, launchd and systemd.
5. The switch, the fragment hand-off with its confirmation, the local pill.
6. The resolve page on the laptop, drawings included.

## As built, and where it moved from the plan

Built in six pull requests in the order above, #317 to #323, on 2026-11-29.
Where the plan and the code part, the code is the record and the reasons are
here.

- **The resolve page is the record page.** A panel at the top of it, not a page
  of its own: the pill's list already linked there, it already shows what is
  stored, and a new page route would have needed the view switches every page
  route has. The clashes come from `store.clashes`, which `_merge_frontmatter`
  and `_merge_body` now read their own conflict lines from.
- **A clash is a stretch, not a pair.** One edit of yours can collide with two
  of theirs; offered a side per pair, "stored" for one and "yours" for the
  other kept neither.
- **There is no `/import` page.** "Work offline" opens the same page on the
  laptop with `#kept=<edits>`, and the shell's sender, on every page, asks
  before applying them, and only when `/api/me` says the server is a laptop's.
- **A bulk edit is kept as one entry per record**, and lands as one commit per
  record rather than one for the batch: a late write that clashes on one record
  no longer holds the others back.
- **"Needs the network" is asked before a create is sent**, from
  `navigator.onLine`, so "nothing was sent" is true by construction. Asked after
  a failure it would be false exactly when a create's answer was lost and the
  record made.
- **The ceiling follows `--auth local`**, as noted above.
- **A parked drawing is settled on the record that draws it.** A drawing is no
  record's file, so `/api/parked` lists a parked redraw under every record whose
  body draws it. The panel shows the stored PNG beside the parked one, and
  keeping yours is the drawing's own save, naming the stored blob, so a third
  redraw in the meantime is refused rather than overwritten.

## How it is tested

The claim is about two servers and the network between them, so the test has
two of each kind of thing that matters: a "hosted" and a "laptop" store against
one real bare remote, the remote made unreachable by moving its directory away,
edits on both sides, the remote put back, and an assertion that they converge or
that the clash is parked and then resolved on the laptop. Real Chrome for the
pills. `drive.js` for the queue, firing `online` and serving 401 and 409 on the
resend. And each fix deleted once to watch its test fail.

As built, `tests/test_offline_roundtrip.py` is that test, twice: once for a
record, where one edit converges and one parks, and once for a drawing.

🤖 Written by an agent on behalf of @jcanton
