# Design records

Not documentation. `docs/` is the user guide — what the app and the CLI are and how to find your way
around them — and everything here is the other thing: how a subsystem came to be the way it is, what
was measured, and what was refused. It is written for somebody with a checkout who is about to change
that subsystem, and it is kept because a decision whose reason is lost is a decision that gets
re-opened.

The records name what they measured. Several of them measured the first real plan this tool
served — `icon4py-plan`, a team's wiki export, one repository's branch protection — and say so by
name, because a measurement of an unnamed corpus is not a record. The tool names no team: `docs/`
and the source do not, and this directory is the one place that history is kept.

None of it reaches the running service. `docs/` is copied into the container because the Help page
reads those files off the disk; this directory is excluded in `.gcloudignore` and is not copied by
the `Dockerfile`.

| file                 | what it records                                                                                      |
| -------------------- | ---------------------------------------------------------------------------------------------------- |
| `EDITOR.md`          | the library audit behind the markdown editor, and the dated decisions that followed it               |
| `drawings.md`        | the drawing subsystem: the spike, the five helpers, and why a PNG never touches the merge            |
| `deferred-push.md`   | why a commit lands locally before it goes out, and what the page says while it has not               |
| `offline.md`         | working without the network: the hosted tab's queue, a server on the laptop, and the switch between |
| `context-menus.md`   | the right-click menu and the popup it opens: two boxes, one host contract, five cuts                 |
| `views-and-kinds.md` | the two settings a plan switches views and kinds off with, and what was kept always on               |
| `cycle-calendar.md`  | why the date picker is a widget and not a rule, the library audit behind it, and the timeline's half |
| `body-tables-links-selection.md` | five features decided together: tables aligned on save, a card for every record, a record from a selection, done without a PR, forge references |
| `keyboard-shortcuts.md` | the one registry behind every shortcut, the `g` sequences and their badges, and the `?` sheet |
| `cool-cycles.md` | a cycle numbered 9000 or more: all build, labelled `cool01`, and out of the counter's way |
| `plan-news.md` | when a page redraws itself after somebody else's save, when it says "the plan changed", and the one manager that decides |
| `hackmd-observed.md` | what the team's HackMD actually contained, measured before this tool existed                         |
| `QUEUE.md`           | the work queue: what is next, and what was accepted as a gap                                         |
| `probes/`            | measurements — CI timings, load runs, the concurrency audit                                          |

`AGENTS.md` is the entry point for changing this code, and holds the rules that are still binding.
This directory is the reasoning underneath them.

🤖 Written by an agent on behalf of @jcanton
