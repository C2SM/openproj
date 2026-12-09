# Quickstart

A plan is a git repository of markdown files, one per record, and openproj is the tool that serves
and edits it. There is no database behind the pages — every one of them is drawn from those files,
and every save is a commit on the plan repository with your name on it. Sign in with GitHub: a
server started with `--auth github` was started with an org, and being a member of that org is
what lets you write. Anybody can read.

If there is no plan yet, `openproj init <dir>` starts one — the four config files with nothing
invented in them, a README, a `.gitignore`, and one commit under your git identity, so the next
command is `openproj new`. The README's *A plan of your own* has the flags and what it asks at a
terminal.

**Records** is the landing page: every record in the plan, one line each, newest edit first, with the
search box above it. The tabs are the plan seen several ways — **Table** is where most people live,
**Graph** is the dependency diagram, **Timeline** the Gantt, **Cycles** one page per cycle with what
was bet in it and who has room, **People** who is on what. Clicking any record opens its own page,
which is where you edit it. Filters live in the URL, so the view in front of you is a link, and there
are no saved views to manage.

A new plan is empty, on purpose: `init` writes an empty cycle table and a roster of at most one,
because a calendar copied from somewhere else is somebody else's calendar forever. Start a cycle
from **Cycles**, then write the first pitch.

## The three things

A **pitch** is a bet: a problem, a solution shaped to fit an appetite, and the argument for spending
the time on it. It is one file — the fields at the top, the shaping document underneath — so the
thing being bet on and the reasoning never drift apart.

A **task** is a piece of a pitch, with its own size and its own people, taking its cycle from the
pitch it belongs to. A task with no parent is a chore nobody pitched, and is bettable in its own
right.

A **cycle** is the block of weeks the team bets in. It stores two dates, both of them meetings:
`starts_on` is the betting table and the first day of build, `reviews_on` is the review. Where build
ends, how many working weeks that is once the holidays are out, and where cool-down ends are all
derived from those two and from each person's availability.

Three more you will meet. A **project** groups pitches into a milestone: no size, never bet, its span
the rollup of what is inside it. An **issue** is somewhere to put something existing that is broken —
most issues will never be worked on, which is exactly what they are for. A **note** is an idea before
anybody knows what it is: no appetite, no owner, no size, and on no view of the plan. **Promote**
turns either into a project, a pitch or a task in one commit; the source stays, and points at what it
became.

## Appetite is person-weeks

A size is the work **one person** would need. It is not elapsed time, and that is the distinction
people get wrong first: six person-weeks is six weeks for one person at full availability, three for
two people, twelve for one person who is half on something else. The cycle's roster says what
fraction each person has.

A pitch that has tasks takes its dates and its load from them, so the pitch's own appetite stays
**the bet**, as the room agreed it. What the bet buys is a number of *calendar* weeks — eight
person-weeks with two people on it is four weeks — and that is the box the tasks have to fit in.
When the tasks as they are actually staffed need longer, the page says so and `openproj check`
warns. Who is on them is what decides it: a four-week task and a half-week task are four and a half
weeks if one person holds both and four if they run side by side. Nothing refuses the save, because
cutting scope, re-betting, and putting another person on it are all decisions for a person.

## Two dates, and both of them happened

The only dates anybody types are the two ends of work that is real. `start_date` is the day the work
began: on something that has not begun it is a day named in advance and has to still be ahead — a
start date already in the past is refused before `in_progress` — while from `in_progress` on a past
one is expected, because "I started this on Monday and it is now Wednesday" is the ordinary case and
the only thing the field can mean once work is under way. `end_date` is the day it finished, and
marking something Done asks for it with today already filled in.

**No forecast is ever stored.** The end a plan shows for work still in flight is derived, and it has
to be: it moves when a blocker slips, when somebody fills up, when a cycle's review date is set, and
at midnight. Written into the file it would be the one number nothing else agreed with. A recorded
end is the opposite — it is what happened, it never moves again, and it is the only reason the plan
can say afterwards whether a bet landed inside its cycle.

Everything else is derived: starts, ends, the critical path, when a person frees up, whether
something runs past its cycle — all of it from the sizes, the dependencies and the roster. So when a
date is wrong, do not go looking for the date: change a size, change what the thing depends on, or
change an availability.

A date wildly outside the cycles the plan has dated is refused when you type it and reported by
`openproj check` if it got in another way. A year typed wrong parses perfectly and then belongs to no
cycle at all, so the record silently stops counting towards anybody's capacity — which is the one
kind of wrong date that leaves nothing to chase.

Only `depends_on` is stored, and on the thing that is waiting; what a record blocks is derived by
reversing it, so the two can never contradict each other. Any kind may depend on any kind — a task
can wait on a whole pitch — and a dependency written on a pitch is what every task inside it waits
for.

## Finding one

Type into the box above any view. It searches the fields a record is known by — id, title, tags, PR
references and the people on it — and never the shaping document underneath: a nine-hundred-word
pitch would make every long word in the plan a match for something.

Capitals do not count, and neither do the separators — anywhere, in a bare word and in a
`field:value` alike. A record called `some_cool_title` is found by `some cool`, `Some Cool`,
`some-cool`, `somecool` and `title:some.cool`; `tag:bed-heat` and `tag:bedheat` are the same
question, and so are `id:pitch-0a0001` and `id:pitch0a0001`.

A record is also found by the letters of its name when they sit close together: `smcl` finds
`some_cool_title`, and `prtng` finds "Porting throughflow". Four letters at least, and it reads only
the title and the id that way — three letters read loosely can pull back half a plan, and a tag, a login
or a PR number is something you copy off a screen rather than half-remember. A search made only of
punctuation, or of so much punctuation that fewer than three letters are left of it — `#`, `C++`,
`I/O` — matches nothing rather than matching whatever is left of it.

`field:value` narrows to one field — `owner:jackdawrie`, `tag:gpu`, `status:ready`, `cycle:37`. A
field is still matched whole, so `cycle:3` answers nothing at all rather than standing for every
cycle whose number starts with a 3, and `status:done` is not a way of asking for every status with
"done" in it; `title:`, `pr:` and the three below are the ones that look inside.

`product:`, `project:` and `pitch:` ask about an ancestor rather than about the record in front of
you, so each returns the record named and everything filed under it, however deep:
`project:warm_bubble` is the project, its pitches and their tasks, and `pitch:reproducibility` is
that bet and the work under it. Either name works — the title, as the menu above the box draws it,
or the id it submits. A bare word never does this: `warm_bubble` on its own finds the project
record and nothing else, which is how you ask for the one rather than the hundred.

Two terms beside each other mean both; `or`, `not` and brackets are there when you want them. One
thing to know about `not`: it takes away whatever its word finds, and its word finds a little more
than the letters you
typed, so `not smcl` hides a little more too. A query the box cannot read matches nothing and says
why, under the box, while you type the rest of it.

## Writing one

**New record**, then choose the kind. The body starts as that kind's template, with its guidance in
comments that never render: Problem, Appetite, Solution, Rabbit holes, No-gos, For later. Those are
the headings of a pitch note in a wiki, kept as the team it was tailored for already wrote them, so
a pitch drafted in either place is the same document.

The **Template** button on the editor's toolbar, beside undo and redo, offers every kind's template
on any record. Over an empty body, or one that is still a template, it replaces it; over anything
you have written it goes on the end, and one undo takes it back out.

Write prose; nothing validates it. Three headings are read rather than judged:

- `## Progress` on a **task** is its checklist, and so is `## Solution` — a pitch writes the work it
  is proposing there, and those boxes get ticked as it is done. **Only those two sections are
  counted**: a box under `## Rabbit holes`, or one quoted in the prose above the headings, is not
  work anybody is doing. A record with neither section reports no progress at all rather than zero.
  A pitch's progress is its tasks instead, weighted by their sizes — so `4/7.5 wk` means four weeks
  of a seven-and-a-half-week bet, not four ticks out of seven.
- `## For later` on a pitch is scope cut to fit the appetite. It is the only record the plan keeps of
  a bet that was trimmed, and it was invisible until it had a name.

Equations are LaTeX between dollars: `$\Delta t$` inline, `$$ … $$` on its own line. They are drawn
by the browser as MathML — nothing is fetched, so they survive a static export and a printed deck.
A dollar with a space or a digit after it is a dollar (`$5 and $7` is money), and an equation that
does not parse is left as the text you typed, marked, rather than swallowed.

## The statuses

Six, in the order work moves through them. What each one additionally requires is checked when you
save and by `openproj check`.

| status        | what it means                                                     | what it then requires                                                  |
| ------------- | ----------------------------------------------------------------- | ---------------------------------------------------------------------- |
| `thinking`    | nobody has looked at this yet, and it is where a new record opens | nothing                                                                |
| `shaping`     | an idea nobody has bet on                                         | nothing — it has no owner and no size by definition                    |
| `ready`       | shaped, and bettable                                              | an owner, a developer, a reviewer or `review_waived`, and a size |
| `in_progress` | being built                                                       | `start_date`, a size, and a reviewer who is not the owner              |
| `done`        | finished                                                          | at least one PR, and `end_date` — the day it finished                  |
| `shelved`     | parked                                                            | nothing — parked work is not broken work                               |

An issue has four of them: no `shaping`, because a shaped issue is a pitch, and no `thinking`,
because an issue is something somebody reported. A note has `thinking` and `dropped` and nothing
between them.

A record that is missing something still saves and still loads; the page says what is wrong, beside
the record it is wrong on. A rule only *blocks* records written after that rule existed — older ones
warn instead.

## Editing a record

Clicking a record opens its page, and that page is the editor. It lands on the reading view; the
writing box and a live preview sit side by side, and the split between them is draggable. The fields
at the top are the frontmatter and the box below is the shaping document — one form, one **Save**,
one commit. **Reset** puts everything back to what was on the page when you arrived and leaves you
in the editor.

The keymap button on the status strip turns vim keys on, and the editor keeps three things about
them: `j` and `k` walk the wrapped line rather than the file, `y` also puts what you yanked on the
system clipboard, and **`:w` presses Save**. Ace ships `:w` doing nothing at all, which is worse
than not having it.

The status control is the hill beside the title: drag the ball to the stop you want. Changing a
record's kind is the chip beside it — a pitch that turns out to be a task does not have to be
rewritten. **Promote** on an issue or a note writes the pitch, the task or the project it becomes,
in the same commit that marks the source. **Delete** asks first.

The button beside the image button opens a drawing canvas; what you draw is saved as a PNG in the
plan repository and referenced from the body, so a sketch on a pitch is versioned with the pitch.
Save keeps the canvas open, so you can save as you go; Close takes you back to the record.
You can drop or paste a picture straight into the canvas and draw on top of it — a photograph is
scaled down to 1440px on the way in, so one fits comfortably inside the 2 MB a drawing may weigh.
Three or four full-size pictures in the same drawing will not, and the Save button says so and
keeps your work on screen rather than losing it.

Several people can have the same document open and type in it at once. It still ends as one commit,
authored by whoever wrote the most of it, with a `Co-authored-by:` for everybody else. If somebody
committed to the same record while you were writing, the page says so in one line and keeps your
draft rather than throwing it away.

## Reviewing a pitch

Select words in a record's reading view and choose **Comment** or **Suggest a change**; `c` does
the first from the keyboard. A suggestion is written as on GitHub: the box opens with a
` ```suggestion ` block holding the markdown under your selection, so you edit the source rather
than retype it, and say why under the block. The comments panel sits beside the document on a wide screen and
below it on a phone, and **Comments** above the body, or `Shift+C`, opens and closes it. A comment
on the record as a whole goes in the box at the top of the panel.

Every action on a comment is in the `⋯` at its corner. Anybody who may edit the record may reply,
edit, resolve or delete — deleting the first comment deletes the thread, and editing a suggestion's
comment edits its block too. **Accept** applies a suggestion in one commit, credits whoever suggested it with
a `Co-authored-by:` trailer and resolves the thread. In the editor, Accept puts the change into
your draft instead, and it lands with your next Save.

When the words a thread was about are edited away, the thread is not lost: it is shown as
**outdated**, with the commit it was written against. The table shows the open count beside the
title, and `has:comments` filters to records with something open. Comments live in
`comments/<id>.yaml` in the plan, so they are versioned with it, and `openproj comment` writes them
from a terminal.

## Keyboard shortcuts

Press `?` on any page, or Shortcuts at the foot of it, for the shortcuts that work on that
page. `g` and a letter go to another view, and the letters are drawn on the links while `g` waits;
`g b` goes back to the page before.
The same sheet has a switch for the single-key shortcuts, for anybody who would rather a stray key
did nothing.

## Editing it in git

Both directions are first class. The files are ordinary markdown, a save from the browser is one
commit, and a commit you push by hand is picked up within a minute of somebody using the service. A
save only rewrites the fields whose values changed, so comments, key order and list style survive it.
From a clone, with no service running:

```bash
openproj check .        # every rule, exits non-zero only on blockers
openproj schedule .     # the derived dates, one line per record, with the reason
openproj render . out/  # the pages as static files
```

`openproj render` writes the whole plan as static files, which is the copy to keep when there is no
service left to serve it. To run the editable server against a plan of your own, point it at a bare
clone:

```bash
git clone --bare <your plan repository> plan.git
openproj serve --repo plan.git --auth dev
```

`--auth dev` skips sign-in and is for a local run only. `--auth github` is the other, and it refuses
to start without an org — `--org`, or `OPENPROJ_ORG` — because membership of that org is the whole
of the write gate and there is no default that could stand in for it. On a server inside a tailnet,
`--auth tailscale` asks nobody to sign in at all: the tailnet says whose device you are on, and
`OPENPROJ_TAILSCALE_USERS` says which plan login that is. There is no default among the three —
`serve` refuses to start until one is named, by the flag or by `OPENPROJ_AUTH`. A deployment is described in
the plan repository, not here: `deploy/RUNBOOK.md` in the tool's repository is the walk-through.
To see the tool with no plan to point it at,
`openproj demo` serves a bundled corpus offline, in a temporary directory it builds for itself.

## Writing a record from a terminal

`openproj new` is the other door into the plan, and the one to use when there is no browser — a
script, a CI job, an agent working in the codebase the plan is about.

```bash
openproj new issue . --title "Burner emissivity is hard-coded in two places" \
    --tag burner --as jackdawrie --commit
```

It mints the id, files the record in its kind's directory, starts the body from that kind's shaping
template, and stamps the day and the schema version the repository is on. Then it holds the record to
every rule `check` holds it to, *before* anything reaches the disk: a blocker means nothing is
written at all, so there is never a bad file to `rm` your way out of. A warning is printed and the
record is written anyway, which is the case this exists for:

```
warning: issue-b71a56: prs: an issue is never scheduled, so its prs is not read
```

`prs` is a real field on the model, so nothing refuses it — it is simply never read on a record that
is never scheduled, and that is the kind of thing you cannot see by copying the record next door. The
six things `new` does not ask you for are the six that somebody copying gets wrong: the id, the
directory, the body template, the opening status, the date, and the schema version.

`--set field=value` writes any other field, repeatably, with the value read as YAML — `--set person_weeks=1.5` is a number, `--set review_waived=true` is a boolean, and a field that holds a list
takes one `--set` per entry. `--body-file` replaces the template and `-` reads the body from stdin.
`--json` prints the id and the path, for a caller that is not a person. Without `--commit` it writes
the file and prints the git commands; with it, the next command is `git push` and nothing else.

Nothing has to be installed first, and since 0.43.0 that is as true of `serve`, `render` and `demo`
as of `new`: the wheel carries the pages' static files and the demo corpus, so none of them needs a
checkout of the tool.

```bash
uvx openproj new issue . --title "…"                              # from PyPI
uvx --from git+https://github.com/C2SM/openproj openproj new …  # straight from this repository
```

🤖 Written by an agent on behalf of @jcanton
