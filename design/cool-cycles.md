# Cool cycles

Asked for by jcanton on 2026-12-01. icon4py-plan opened cycle 40 for December,
and the team would rather that stretch were not counted as a cycle at all. It is
in effect a long cool-down after 39, but it still needs its own goal, roster,
capacity, bets and deck, so work for December has somewhere to go that is not
39.

## What a cool cycle is

A cycle whose number is 9000 or more, stored as `cycles/9001.md` like any other.
The number is the only marker, and one helper in `model.py` asks it. It is
labelled `cool01` (the number minus 9000, two digits) wherever a proper cycle
says "Cycle 40" or `C40`.

It is all build and no cool-down. Build runs from `starts_on` to the day before
the next cycle's `starts_on`. Until there is a next cycle it runs to its own
`reviews_on`, if the file has one, or for the default length. The cycle page
does not ask for a review meeting. Capacity is
the usual availability × build weeks, so nothing in that arithmetic changes. The
cycle before it ends its cool-down the day before the cool cycle starts, as it
already does for any next cycle.

It does not use up a number. The create form's proposed next number ignores cool
cycles, and the form gets a way to start a cool cycle instead, which proposes
the next free 9xxx.

Everything that orders cycles orders them by `starts_on`, never by number, so
9001 does not sit above 41 on the cycles page.

## Approaches

- The number as the marker (chosen). One fact in one place, and every link,
  chip, route and `cycle:` field keeps working. Switching a cycle between cool
  and proper means renaming its file and every record's `cycle:`.
- A `cool: true` field beside a free number. Switching is one field, but the
  number and the field can disagree, and a cool cycle still needs a number that
  stays out of the counter's way.
- Text ids such as `cycles/cool01.md`. `cycle` is an `int` in the model, the
  routes and every record, so this is a refactor of all of them.
- No cool cycle, just a longer cool-down of 39. It already stretches to the next
  betting table, but leaves December's work nowhere to go except 39.

## Not now

A `name:` for a cycle, and a button that turns a cool cycle into a proper one or
back. The rename is done by hand until it happens often.

## Moving icon4py-plan

After the release, by hand in the plan repository: `cycles/0040.md` becomes
`cycles/9001.md` with `cycle: 9001`, and `pitch-e95cf3` and `task-9e9507` move
from `cycle: 40` to `cycle: 9001`.
