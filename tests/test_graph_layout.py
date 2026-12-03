"""What the graph actually draws, measured in a browser.

This file exists because the page shipped looking like the screenshots jcanton
sent on 2026-08-20 — boxes lying across each other, cards inside groups they do
not belong to, one project's rectangle stretched to eight times its contents —
with a green suite. Everything asserted about the layout was a string in a
script: `'elk.hierarchyHandling': 'INCLUDE_CHILDREN'` was present, `packComponents`
was present, and the drawing was wrong.

So nothing here reads the source. Every number comes from cytoscape's own
geometry after the layout has run, on the seed corpus, in Chrome.

The three properties are the complaint itself:

  1. no two boxes overlap
  2. no card is drawn inside a box it does not belong to
  3. a record's children are near it rather than scattered

`containmentViolations` — a child geometrically outside its own parent — is
deliberately NOT among them. A compound's rectangle in cytoscape is derived from
where its children are, so that number is structurally zero for every layout
anybody could write, and a test asserting it would pass forever while proving
nothing.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from urllib.parse import unquote

import pytest
from browser import chrome, measured_in
from pages import elements

from openproj.index import Index, build_index
from openproj.model import load_repo, unread_fields
from openproj.render import ROUTES, render_graph

HEAD = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture
def index(demo_root: Path) -> Index:
    records, config, _ = load_repo(demo_root)
    return build_index(records, config, date(2026, 8, 17))


# One pass over the finished drawing. Boxes and leaves are taken as arrays
# because a cytoscape collection is not iterable the way a browser's `for...of`
# wants, which is the sort of thing that turns a measurement into "the page
# reported nothing".
_GEOMETRY = """
const boxes = cy.nodes().filter(n => n.isParent()).toArray();
const leaves = cy.nodes().filter(n => n.isChildless()).toArray();
const rect = n => n.boundingBox({includeLabels: false});
const hits = (a, b) => a.x1 < b.x2 && b.x1 < a.x2 && a.y1 < b.y2 && b.y1 < a.y2;

// Two boxes overlap only if neither contains the other: a pitch's box inside its
// project's box is the drawing working, not failing.
const overlapping = [];
for (let i = 0; i < boxes.length; i++)
  for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], b = boxes[j];
    if (a.ancestors().anySame(b) || b.ancestors().anySame(a)) continue;
    if (hits(rect(a), rect(b))) overlapping.push(a.id() + ' x ' + b.id());
  }

const trespassing = [];
for (const leaf of leaves)
  for (const box of boxes) {
    if (leaf.ancestors().anySame(box)) continue;
    if (hits(rect(leaf), rect(box))) trespassing.push(leaf.id() + ' in ' + box.id());
  }

// How spread out one record's children are: the area their bounding box needs
// over the area they actually occupy. 1.0 is packed tight; 13 is what shipped.
let worst = 0, worstOf = null, total = 0, counted = 0;
for (const box of boxes) {
  const kids = box.children();
  if (kids.length < 2) continue;
  const bb = kids.boundingBox({includeLabels: false});
  let own = 0;
  kids.forEach(k => { const r = rect(k); own += (r.x2 - r.x1) * (r.y2 - r.y1); });
  if (!own) continue;
  const ratio = ((bb.x2 - bb.x1) * (bb.y2 - bb.y1)) / own;
  total += ratio; counted++;
  if (ratio > worst) { worst = ratio; worstOf = box.id(); }
}

// How many edges pass over a card that is neither of their two ends — and it is
// a COUNT and not a fault now. An edge is a straight line drawn beneath every
// box, so a line that crosses a card passes under it; the claim that used to be
// here ("no edge crosses a card") belonged to the router, and the claim that
// replaces it is `test_an_edge_that_crosses_a_card_is_drawn_under_it`, which
// reads pixels rather than geometry.
//
// Sampled along the straight line between the two ends rather than along the
// drawn path: a taxi edge turns once inside the same corridor, so the count is
// the same question asked more cheaply, and the arithmetic for a segment against
// a rectangle is where a measurement quietly starts measuring something else.
const crossesBox = (p, q, r) => {
  for (let i = 0; i <= 20; i++) {
    const x = p.x + (q.x - p.x) * i / 20, y = p.y + (q.y - p.y) * i / 20;
    if (x > r.x1 && x < r.x2 && y > r.y1 && y < r.y2) return true;
  }
  return false;
};
let under = 0;
cy.edges().forEach(edge => {
  const from = edge.source().position(), to = edge.target().position();
  for (const leaf of leaves) {
    // A card inside one of the two records an edge joins is not a card it is
    // crossing: cytoscape draws from the CENTRE of a box, so an edge attached to
    // a compound necessarily starts among its children. Only a stranger counts.
    if (leaf.same(edge.source()) || leaf.same(edge.target())) continue;
    if (leaf.ancestors().anySame(edge.source())) continue;
    if (leaf.ancestors().anySame(edge.target())) continue;
    if (crossesBox(from, to, rect(leaf))) { under++; break; }
  }
});

// Which way the arrows read. RIGHT is the direction asked of ELK, so a
// dependency whose source is right of its target is one drawn backwards.
let forward = 0, backward = 0;
cy.edges().forEach(e => {
  if (e.source().position().x <= e.target().position().x) forward++; else backward++;
});

return {
  boxes: boxes.length, leaves: leaves.length, edges: cy.edges().length, under,
  overlapping, trespassing,
  sparseWorst: +worst.toFixed(2), sparseWorstOf: worstOf,
  sparseMean: +(total / (counted || 1)).toFixed(2),
  forward, backward, zoom: +cy.zoom().toFixed(2),
};
"""


@pytest.fixture
def drawn(index: Index, tmp_path: Path) -> dict:
    page = render_graph(index, ROUTES, base_commit=HEAD, may_write=True)
    return measured_in(
        chrome(), page, tmp_path / "layout.html", 1900, _GEOMETRY, height=820, patience=3500
    )


def test_the_corpus_is_worth_measuring(drawn: dict):
    """A plan with no boxes in it cannot fail any of the tests below, and would
    pass all of them silently the day somebody trimmed the demo corpus."""
    assert drawn["boxes"] >= 3, drawn
    assert drawn["leaves"] >= 5, drawn
    assert drawn["edges"] >= 1, drawn


def test_no_box_lies_across_another(drawn: dict):
    """The first thing wrong with the screenshots.

    Measured before and after `packComponents()` on the real plan: 0 overlapping
    pairs became 17 to 21. That function split the drawing by edge-connectivity
    and containment is deliberately not an edge here, so it took every group
    apart and each parent's rectangle — nothing but the bounding box of wherever
    its children landed — stretched across its neighbours.
    """
    assert drawn["overlapping"] == [], drawn["overlapping"]


def test_no_card_is_drawn_inside_a_group_it_does_not_belong_to(drawn: dict):
    """The second. A card sitting inside a box it has nothing to do with is the
    view lying about the one relationship it exists to show."""
    assert drawn["trespassing"] == [], drawn["trespassing"]


def test_a_records_children_are_drawn_near_it(drawn: dict):
    """The third: "nodes belonging to the same parent are not close to each
    other".

    The bound is generous on purpose. Grouping is the layout's primary objective
    BETWEEN boxes and still secondary INSIDE one, because a box lays its children
    out by their own dependencies — so siblings in a chain are genuinely spread,
    and that is the drawing being informative rather than being wrong. What is
    pinned is the order of magnitude: the shipped version measured 4.7 to 13.1
    and the recursive layout measures 1.3 to 2.2.
    """
    assert drawn["sparseMean"] < 2.5, drawn
    assert drawn["sparseWorst"] < 4, f"{drawn['sparseWorstOf']} is {drawn['sparseWorst']}x"


def test_the_arrows_read_the_way_the_layout_was_asked_for(drawn: dict):
    """`elk.direction: RIGHT`, so a dependency should point right.

    This one is also the canary for the ordering that ELK's recursive engine does
    NOT guarantee — see the queue entry about ghost edges. On this corpus it is
    6 of 6, and a plan shape exists where it would not be; if this ever fails on
    a corpus nobody touched, that is the thing to read.
    """
    assert drawn["backward"] == 0, f"{drawn['backward']} of {drawn['edges']} drawn backwards"


# A card dragged out of its box, and what happens to the box.
_DRAGGED = """
const leaf = cy.nodes().filter(n => n.isChildless() && n.parent().length)[0];
if (!leaf) return {error: 'no card has a box to be dragged out of'};
const box = leaf.parent();
const was = box.boundingBox({includeLabels: false});
// Copied. `position()` hands back a live object, so a "before" taken from it
// moves with the node and every measurement comes out zero.
const from = {...leaf.position()};

leaf.emit('grab');
leaf.position({x: from.x + 600, y: from.y + 400});
leaf.emit('dragfree');

return {
  moved: Math.round(leaf.position().x - from.x),
  grew: Math.round((box.boundingBox({includeLabels: false}).x2 - was.x2)),
  boxes: cy.nodes().filter(n => n.isParent()).length,
  grabbable: cy.nodes().filter(n => n.isParent() && n.grabbable()).length,
};
"""


def test_a_card_stays_where_it_was_dragged(index: Index, tmp_path: Path):
    """It used to be put back inside the box it came from, and the clamp is gone —
    jcanton, 2026-08-20, having watched it drop a card straight back onto the line
    it had been moved off: "let people drag".

    The clamp was there because a compound's rectangle follows its children, so a
    card dragged out stretches the box rather than leaving it. That is still true
    and is now the price: the alternative was an automatic layout that never puts
    a card on a line, and ELK cannot give one — it returns bend points for an edge
    whose obstacles are at the level it is working on, and none at all for one
    that spans the hierarchy, in each of its three routing modes.

    The clamp contributed nothing to the drawing you arrive at. It ran on
    `dragfree` and nowhere else, so the starting view is the layout alone.
    """
    page = render_graph(index, ROUTES, base_commit=HEAD, may_write=True)
    got = measured_in(
        chrome(), page, tmp_path / "drag.html", 1900, _DRAGGED, height=820, patience=3500
    )

    assert not got.get("error"), got
    assert got["moved"] > 500, "the card was moved back"
    # And a box can be picked up too, which is how two boxes drawn over each other
    # get pulled apart.
    assert got["grabbable"] == got["boxes"], (
        f"{got['boxes'] - got['grabbable']} of {got['boxes']} boxes cannot be dragged"
    )


@pytest.fixture
def big(tmp_path: Path) -> Index:
    """A plan four times the size of the real one, built by `tests/plans.py`.

    31 records is not a test of a layout. Four projects of three pitches of three
    tasks is 52 records in sixteen boxes with twenty dependencies — chains inside
    the groups and edges across them, which is the shape that matters, because a
    flat plan of any size exercises none of what goes wrong.

    Modest on purpose: this runs a real browser. Bigger plans are one command
    away (`uv run python tests/plans.py /tmp/big 14 6 5`) and the numbers measured
    at 208 and 518 records are in the `LAYOUT` comment.
    """
    from plans import build

    root = tmp_path / "big"
    build(root, 4, 3, 3)
    records, config, _ = load_repo(root)
    return build_index(records, config, date(2026, 8, 17))


def test_the_grouping_holds_on_a_plan_larger_than_the_real_one(big: Index, tmp_path: Path):
    """Everything above, on a corpus the demo does not flatter.

    The defect this file was written for got worse the more containment there
    was, because a packer blind to boxes has more boxes to take apart — and the
    seed corpus has eight. Measured at 52, 208 and 518 records the recursive
    layout holds all three properties; what degrades with size is the zoom, not
    the correctness.
    """
    page = render_graph(big, ROUTES, base_commit=HEAD, may_write=True)
    got = measured_in(
        chrome(), page, tmp_path / "big.html", 1900, _GEOMETRY, height=820, patience=6000
    )

    assert got["boxes"] >= 12, f"the corpus is not the shape this test needs: {got}"
    assert got["overlapping"] == [], got["overlapping"][:6]
    assert got["trespassing"] == [], got["trespassing"][:6]
    assert got["sparseMean"] < 2.5, got


_KEYS = """
const rows = [...document.querySelectorAll('.keys .legend')];
const widths = rows.map(r => Math.round(r.getBoundingClientRect().width));
// The space between one key's word and the next key's swatch, on every row.
const gaps = [];
rows.forEach(row => {
  const items = [...row.querySelectorAll('li:not(.legendname)')];
  for (let i = 0; i < items.length - 1; i++) {
    const a = items[i].getBoundingClientRect(), b = items[i + 1].getBoundingClientRect();
    gaps.push(Math.round(b.left - a.right));
  }
});
// Every swatch on both rows, and where each key's word sits. Two rows of keys
// that are not the same height are two rows that cannot be level, which is what
// a 34x17 priority swatch beside a 20x11 status one did.
const swatches = [...document.querySelectorAll('.keys .legend .swatch')].map(one => {
  const r = one.getBoundingClientRect();
  return {w: +r.width.toFixed(1), h: +r.height.toFixed(1), cls: one.className,
          pri: one.classList.contains('pri')};
});
// The mark inside the thickest border. A 6px border on a 12px swatch leaves
// nothing in the middle, so this is the rung that tells a mark drawn ON the
// border from one drawn inside it.
const thickest = document.querySelector('.keys .swatch.pri-very_high .primark');
const meter = thickest ? thickest.getBoundingClientRect() : null;
const rowtops = rows.map(row => Math.round(
  row.querySelector('li:not(.legendname)').getBoundingClientRect().height));
// Where each key STARTS, per row. Two rows of keys that line up are two rows
// whose nth key has the same left edge; the gap between one key's word and the
// next key's mark is then whatever each column's wider word makes it, which is
// the point rather than a fault.
const columns = rows.map(row => [...row.querySelectorAll('li')]
  .map(one => Math.round(one.getBoundingClientRect().left)));
const box = document.querySelector('[data-fills]').getBoundingClientRect();
const keys = document.querySelector('.keys').getBoundingClientRect();
// The corner's vertical order. Which row touches the corner is decided by
// document order in a top-pinned flex column, so the tops are the measurement
// that says whether the legend actually moved up when the count moved under it.
const grid = document.querySelector('.keys .legends').getBoundingClientRect();
const statusKey = document.querySelector(
  '.keys .legend li:not(.legendname)').getBoundingClientRect();
const priKey = document.querySelector(
  '.keys .legend.shorter li:not(.legendname)').getBoundingClientRect();
const stack = {
  legendDrop: +(grid.top - keys.top).toFixed(1),
  // The count is not in this box any more — it is in the control bar with the
  // other two views' since 2026-08-25 — so what is left in the corner is the
  // legend and nothing else. Asked rather than assumed: a second copy drawn
  // here would be the same number in two places.
  counted: document.querySelectorAll('.keys #summary').length,
  rowAir: +(priKey.top - statusKey.bottom).toFixed(1),
};
return {
  stack,
  rows: rows.length, gaps, swatches, rowtops, columns,
  meter: meter && {w: Math.round(meter.width), h: Math.round(meter.height)},
  spread: widths.length ? Math.max(...widths) - Math.min(...widths) : -1,
  inside: keys.top >= box.top - 1 && keys.right <= box.right + 1,
  // Every card and every box, each with the rung it is on — because WHICH marks
  // a node wears is a fact about its kind and not about its position in this
  // list. `slice(0, 3)` was here and read the first three boxes, which is a
  // sample that says nothing about the fourth; the whole drawing is 26 nodes and
  // reading a style off each is cheaper than the layout that produced them.
  //
  // `title` is `data('label')` — what the record is called — while `label` is
  // what cytoscape draws, which is `labelOf()`'s work. Both, so the test can say
  // what a box's name is made of rather than only what it starts with.
  //
  // A card's label should be its title and nothing else: its marks are the
  // drawing in `image`. A box's are characters in its own name, because a
  // drawing cannot be put on a compound's line.
  marked: cy.nodes().filter(n => n.isChildless()).map(n => ({
    kind: n.data('kind'),
    title: (n.data('label') || '').replace(/\s+/g, ''),
    label: (n.style('label') || '').replace(/\s+/g, ''),
    image: String(n.style('background-image') || ''),
  })),
  boxed: cy.nodes().filter(n => n.isParent()).map(n => ({
    kind: n.data('kind'),
    title: (n.data('label') || '').replace(/\s+/g, ''),
    label: (n.style('label') || '').replace(/\s+/g, ''),
  })),
};
"""


def test_the_two_key_rows_are_one_length_and_sit_on_the_drawing(index: Index, tmp_path: Path):
    """One gap between keys, and both rows anchored on the same edge.

    jcanton asked for the rows to be the same length, and then — having seen what
    that cost — for them not to be: "there is too much horizontal space between
    cards in the legend". Making them exactly equal means padding every key to the
    width of the widest word in either row, which put a hand's width of nothing
    between Done and Shelved. Two attempts did it by two routes, `min-width` on
    each key and a grid of equal columns, and both looked the same way.

    So a key is as wide as what is in it, the gap between keys is one number, and
    the rows line up on their right edge where the eye already is. What is pinned
    here is the gap, because that is the thing that was wrong.
    """
    page = render_graph(index, ROUTES, base_commit=HEAD, may_write=True)
    got = measured_in(
        chrome(), page, tmp_path / "keys.html", 1900, _KEYS, height=820, patience=3500
    )

    assert got["rows"] == 2, "priority and status are two rows"
    # The two rows line up key for key. jcanton, three times about this legend,
    # most recently: "still wonky: not aligned (make it a table with two rows
    # maybe?)". It is one grid now, so this is the claim — the nth key of one row
    # starts where the nth key of the other does.
    # Not equal LENGTHS: `thinking` reached every kind but an issue on 2026-08-24
    # and the status row earned a sixth key, which jcanton accepted in advance —
    # "the legend table in the graph page will earn one more cell for the status
    # row, which is ok". So the shorter row's columns must be a PREFIX of the
    # longer one's, which is the same claim about alignment and a stronger one
    # about the grid: the rows share their columns rather than each computing
    # their own and happening to agree.
    # From the RIGHT, because the rows are no longer the same length and are
    # deliberately paired from that end. `thinking` gave the status row a sixth
    # key on 2026-08-24; jcanton chose right-pairing knowingly — "we keep the
    # legend a little wider: pair from the right, with medium against in
    # progress" — so the last key of each row shares a column and the slack is
    # taken by the shorter row's NAME cell.
    #
    # Compared as a suffix rather than a prefix, and that is the whole claim: the
    # nth key from the right of one row starts where the nth from the right of
    # the other does. From the left it is 109px staggered and correctly so.
    assert len(got["columns"]) == 2
    shorter, longer = sorted(got["columns"], key=len)
    # The KEYS, not the name cells: the shorter row's name is what takes the
    # slack, so it is 64px wider than the other's by design and comparing it to a
    # key would be measuring the fix and calling it a fault.
    keys = len(shorter) - 1
    off = [
        abs(a - b)
        for a, b in zip(list(reversed(shorter))[:keys], list(reversed(longer))[:keys], strict=True)
    ]
    assert max(off) <= 1, f"the two rows are staggered by {max(off)}px: {got['columns']}"
    assert len(longer) - len(shorter) <= 1, (
        f"the rows differ by {len(longer) - len(shorter)} keys, not one: {got['columns']}"
    )
    # And the space between keys stays the width of a word, not of a hand — which
    # is the fault the equal-width version of this had.
    assert max(got["gaps"]) <= 40, f"{max(got['gaps'])}px between keys is too much air"
    assert got["inside"], "the keys are not over the drawing"

    # The legend is in the corner, and the corner holds nothing else. jcanton,
    # 2026-08-24 asked for the count to go under it ("this way the legend can
    # move a little upwards into the corner"), and on 2026-08-25 for the count to
    # leave the drawing altogether and share one bar with the table's and the
    # timeline's. The box's `top` is pinned, so what used to hold the legend down
    # was whatever was drawn before it: count-first held it 37px off the box's
    # top edge, measured at 1400x900. 7px is the box's .35rem padding plus a
    # pixel.
    assert got["stack"]["legendDrop"] <= 7, (
        f"the legend sits {got['stack']['legendDrop']}px below the corner box's "
        "top, so something is holding it out of the corner again"
    )
    assert got["stack"]["counted"] == 0, (
        "the count is drawn over the drawing as well as in the control bar, which "
        "is the same number in two places"
    )

    # One swatch, whichever row it is on. jcanton, 2026-08-20: "the legend is
    # again not vertically aligned and the boxes for priority are larger than
    # those for status" — which are one fault, because two rows of keys that are
    # not the same height cannot be level.
    sizes = {(one["w"], one["h"]) for one in got["swatches"]}
    assert len(sizes) == 1, (
        f"the two rows draw {len(sizes)} sizes of swatch: "
        f"{[(one['cls'], one['w'], one['h']) for one in got['swatches']]}"
    )
    assert len(set(got["rowtops"])) == 1, (
        f"the key rows are {got['rowtops']}px tall, so they cannot sit level"
    )
    # And the whole meter is drawn on the rung whose border would otherwise eat
    # it: 6px of border on an 11px swatch leaves nothing in the middle, so the
    # bars go over the border rather than inside it.
    assert got["meter"] and got["meter"]["h"] >= 8 and got["meter"]["w"] >= 5, (
        f"the very-high key has no room for its mark: {got['meter']}"
    )


def test_a_card_wears_both_its_marks_in_front_of_its_name(index: Index, tmp_path: Path):
    """Priority, then status, then the title — and each mark in its own colour.

    That last word is why they are a drawing rather than two characters in the
    label: cytoscape draws a label into a canvas with ONE `color` for the whole
    string, so two differently-coloured marks cannot be written into it. An SVG
    holds the priority meter as bars, lit in the rung's colour as a chip lights
    them, and the `STATUS_GLYPH` character in an ink of its own.

    A box gets them as characters in its own name instead, uncoloured: a
    compound's label sits on the box's top edge with an opaque background, and an
    image placed in a compound's rectangle is positioned against the rectangle —
    it lands in the corner, under the name and clipped by the box's radius.

    *Which* marks a node wears is off the ladder in `model.py`, not a constant
    here: a product reads neither priority nor status — both are in
    `unread_fields("product")`, and `_row` nulls them — so it has no mark to
    wear and its name is its title alone. This asserted that every box leads
    with a priority glyph, and passed for a year because every kind that could
    be a box happened to read one; the corpus grew a product on 2026-08-23 and
    the first box measured was `kiln4py`, whose label starts `ki`. The record is
    right and the assertion was over-claiming.
    """
    from openproj.render import PRIORITIES, PRIORITY_METER_CHAR, STATUS_GLYPH

    def marks_of(kind: str) -> tuple[bool, bool]:
        """Whether this rung reads a priority and a status, off the ladder."""
        unread = unread_fields(kind)
        return "priority" not in unread, "status" not in unread

    page = render_graph(index, ROUTES, base_commit=HEAD, may_write=True)
    got = measured_in(
        chrome(), page, tmp_path / "marks.html", 1900, _KEYS, height=820, patience=3500
    )

    assert got["marked"], "no card was measured"
    for card in got["marked"]:
        pri, stat = marks_of(card["kind"])
        # Whatever it wears, it does not write it into the label: the label is
        # the title, and only the title.
        assert card["label"] == card["title"], (
            f"a {card['kind']} card's label is {card['label']!r} and its title is "
            f"{card['title']!r}, so it is writing its marks into the name again"
        )
        drawn = unquote(card["image"]) if card["image"] and card["image"] != "none" else ""
        if drawn:
            assert card["image"].startswith("data:image/svg+xml"), card["image"][:40]
        # The marks the rung actually reads, and no invented ones: the whole
        # meter for a priority, every bar of it, and one `<text>` for a status.
        drawing = elements(drawn)
        bars = [one for one in drawing if one.tag == "rect"]
        texts = [one for one in drawing if one.tag == "text"]
        assert len(bars) == len(PRIORITIES) * pri, (
            f"a {card['kind']} card draws {len(bars)} bars: {drawn or '(no drawing)'}"
        )
        assert len(texts) == stat, (
            f"a {card['kind']} card draws {len(texts)} status marks: {drawn or '(no drawing)'}"
        )
        assert any(one in drawn for one in STATUS_GLYPH.values()) == stat, drawn
        # Lit bars and the glyph coloured apart: the point of the drawing is that
        # the marks are coloured apart from each other, which is the whole reason
        # they are an SVG instead of characters in the label. The track is the
        # glyph's ink made faint, so it is told apart by its opacity.
        lit = {one.attrs["fill"] for one in bars if "fill-opacity" not in one.attrs}
        if pri:
            assert len(lit) == 1, f"a {card['kind']} card's lit bars are {sorted(lit)}"
        if pri and stat:
            assert texts[0].attrs["fill"] not in lit, (
                f"a {card['kind']} card's meter and glyph share {texts[0].attrs['fill']}"
            )
    # Both branches of that rule were asked, or the loop above proves only that
    # the corpus is uniform. Every earlier version of this test measured five
    # cards off the top of one list and could not have said which kinds it saw.
    assert any(marks_of(card["kind"]) == (True, True) for card in got["marked"]), (
        "no card of a kind that reads both marks was measured"
    )

    # And a box says the same things in its own name, where a drawing cannot go.
    # Read off the label, which for a compound is what carries them.
    assert got["boxed"], "no box was measured"
    for box in got["boxed"]:
        pri, stat = marks_of(box["kind"])
        # Whitespace is stripped above, and the meter is one character, so the
        # marks are the label's first one or two characters.
        if pri:
            assert box["label"][0] in PRIORITY_METER_CHAR.values(), (
                f"a {box['kind']} box does not lead with its priority meter: {box['label']!r}"
            )
        if stat:
            assert box["label"][pri] in STATUS_GLYPH.values(), (
                f"a {box['kind']} box does not carry its status glyph: {box['label']!r}"
            )
        if not pri and not stat:
            # No mark to write, so nothing is written: the box's name is the
            # record's name. A glyph here would be a priority somebody would
            # then try to change.
            assert box["label"] == box["title"], (
                f"a {box['kind']} box reads neither mark and is labelled "
                f"{box['label']!r} over a title of {box['title']!r}"
            )
    assert any(marks_of(box["kind"]) == (True, True) for box in got["boxed"]), (
        "no box of a kind that reads both marks was measured"
    )
    assert any(marks_of(box["kind"]) == (False, False) for box in got["boxed"]), (
        "no box of a kind that reads neither mark is on this graph, so the rule "
        "that such a box is named by its title alone is untested"
    )


_UNDERNEATH = """
// Where an edge crosses a card it has nothing to do with, what is on top?
//
// Read off the drawing itself rather than from a style value: `cy.png()`
// composites the three canvases cytoscape paints on, and the pixel at a crossing
// is the answer to the only question worth asking — a reader looking at that
// point sees either the card or a line through it.
const cards = cy.nodes().filter(n => n.isChildless());
const rect = n => n.boundingBox({includeLabels: false});
const spots = [];
cy.edges().forEach(edge => {
  const a = edge.source().position(), b = edge.target().position();
  cards.forEach(card => {
    if (card.same(edge.source()) || card.same(edge.target())) return;
    if (card.ancestors().anySame(edge.source())) return;
    if (card.ancestors().anySame(edge.target())) return;
    const r = rect(card);
    // Walk the line and keep the points that fall well inside the card, away
    // from its border and from its own text: a pixel on the border is the
    // border's, and one under the title is the label's.
    const inset = 10;
    for (let i = 1; i < 40; i++) {
      const x = a.x + (b.x - a.x) * i / 40, y = a.y + (b.y - a.y) * i / 40;
      if (x > r.x1 + inset && x < r.x2 - inset && y > r.y1 + inset && y < r.y2 - inset) {
        // Model coordinates to rendered ones, which is what a pixel is in.
        const p = {x: x * cy.zoom() + cy.pan().x, y: y * cy.zoom() + cy.pan().y};
        spots.push({card: card.id(), edge: edge.source().id() + '->' + edge.target().id(),
                    x: p.x, y: p.y, fill: card.style('background-color')});
      }
    }
  });
});

const line = cy.edges()[0] ? cy.edges()[0].style('line-color') : 'rgb(0,0,0)';
const rgb = value => {
  const m = String(value).match(/(\d+(?:\.\d+)?)/g) || [];
  return [Math.round(+m[0] || 0), Math.round(+m[1] || 0), Math.round(+m[2] || 0)];
};
const near = (one, two, slack) =>
  Math.abs(one[0] - two[0]) <= slack && Math.abs(one[1] - two[1]) <= slack
  && Math.abs(one[2] - two[2]) <= slack;

// The composite, read back through an image because that is the only way to get
// every layer's pixel at once. Answered from the continuation: the harness lets
// the second write of `data-report` win.
const url = cy.png({output: 'base64uri', full: false, scale: 1});
const img = new Image();
img.onload = () => {
  const sheet = document.createElement('canvas');
  sheet.width = img.width; sheet.height = img.height;
  const ink = sheet.getContext('2d', {willReadFrequently: true});
  ink.drawImage(img, 0, 0);
  // `cy.png()` is the canvas at device pixels; the spots are in CSS pixels.
  const scale = img.width / cy.container().clientWidth;
  const inked = [];
  for (const spot of spots.slice(0, 400)) {
    const x = Math.round(spot.x * scale), y = Math.round(spot.y * scale);
    if (x < 1 || y < 1 || x >= img.width - 1 || y >= img.height - 1) continue;
    const px = [...ink.getImageData(x, y, 1, 1).data].slice(0, 3);
    if (near(px, rgb(line), 24)) inked.push(`${spot.edge} shows through ${spot.card}`);
  }
  document.body.dataset.report = JSON.stringify(
    {spots: spots.length, sampled: Math.min(spots.length, 400), inked: inked.slice(0, 5),
     line: rgb(line), size: [img.width, img.height]});
};
img.src = url;
return {pending: true};
"""


def test_an_edge_that_crosses_a_card_is_drawn_under_it(big: Index, tmp_path: Path):
    """The whole design of the drawing, in one measurement.

    The edges turn at right angles — cytoscape's `round-taxi`, not a route of
    ours — and they are painted beneath every box, so an edge that passes over a
    card passes UNDER it. That is what replaced the router; jcanton, 2026-08-21,
    asked first for "straight edges drawn underneath the nodes. simplifies
    everything, removes our own edge drawing", then picked the rounded right
    angle off a gallery of every curve style on the real plan. Both halves of
    that are the same simplification: the shape is the library's either way.

    Read off the composited canvas rather than off a style value, because
    `z-compound-depth: bottom` in the stylesheet is a claim about what cytoscape
    will do and this is what it did: at every point where a line passes well
    inside a card that is not one of its ends, the pixel is the card's, not the
    line's.
    """
    # The generated plan and not the seed corpus: the demo is small enough that no
    # line passes inside a card it is unrelated to, so it cannot answer this.
    page = render_graph(big, ROUTES, base_commit=HEAD, may_write=True)
    got = measured_in(
        chrome(), page, tmp_path / "under.html", 1900, _UNDERNEATH, height=820, patience=4000
    )

    assert got.get("spots", 0) > 0, (
        "no edge on this corpus passes inside a card it is unrelated to, so this "
        f"measures nothing: {got}"
    )
    assert got["inked"] == [], f"an edge is painted over a card instead of under it: {got['inked']}"


def test_two_boxes_that_wait_on_each_other_are_ranked_by_the_majority(tmp_path: Path):
    """A cycle in the ghosts is not a cycle in the plan.

    Two projects can each hold work waiting on the other with nothing circular
    about any single record — legal, common, and the one shape no arrangement of
    two boxes on a line can express. ELK cannot rank both directions, so it used
    to break one arbitrarily: measured on a generated plan of 518 records, two
    arrows came out backwards between one such pair, which had two dependencies
    running one way and one the other.

    The weaker direction is now dropped before ELK sees it, so the majority ranks
    correctly and only the minority reads backwards. That last one is honest:
    those records really are waiting on each other.
    """
    from plans import build

    root = tmp_path / "mutual"
    # Without the generator's own edges between boxes: this test writes the pair
    # it is about, and a project waiting on a project elsewhere is one more
    # constraint on the same ranking than it asked for.
    build(root, 4, 3, 3, box_deps=False)

    records, config, _ = load_repo(root)
    index = build_index(records, config, date(2026, 8, 17))
    projects = sorted(e for e, one in index.plan.items() if one.kind == "project")
    under = {
        project: sorted(
            e for e, one in index.plan.items() if one.kind == "pitch" and one.parent == project
        )
        for project in projects
    }
    left = under[projects[0]]
    right = under[projects[1]]
    assert len(left) >= 2 and len(right) >= 2, "the corpus is not the shape this needs"

    def waits(record_id: str, on: str) -> None:
        """Add one dependency, keeping whatever the generator already wrote."""
        path = next(root.glob(f"*/{record_id}.md"))
        text = path.read_text()
        if "depends_on:" in text:
            text = text.replace("depends_on: [", f"depends_on: [{on}, ", 1)
        else:
            text = text.replace("---\n\n", f"depends_on: [{on}]\n---\n\n", 1)
        path.write_text(text)

    # Two dependencies from the second project's work to the first's, and one back
    # the other way: a mutual pair whose majority direction is unambiguous.
    waits(right[0], left[0])
    waits(right[1], left[1])
    waits(left[0], right[0])

    records, config, _ = load_repo(root)
    index = build_index(records, config, date(2026, 8, 17))
    page = render_graph(index, ROUTES, base_commit=HEAD, may_write=True)
    got = measured_in(
        chrome(), page, tmp_path / "mutual.html", 1900, _GEOMETRY, height=820, patience=3500
    )

    # One arrow may read backwards — the minority — and no more. Broken
    # arbitrarily it was two of three; ranked by weight it is one of three.
    assert got["backward"] <= 1, (
        f"{got['backward']} arrows read backwards where at most the minority direction should"
    )
    assert got["overlapping"] == [], got["overlapping"][:4]


_TYPING = """
const box = document.getElementById('q');
const shown = document.getElementById('shown');
const nap = ms => new Promise(resolve => setTimeout(resolve, ms));
// Counted here rather than inside the page: what is under test is how many times
// the drawing is arranged, and `relayout` is the only thing that arranges it.
let passes = 0;
const arrange = relayout;
relayout = (...args) => { passes++; return arrange(...args); };

const type = word => {
  const counts = [];
  for (let at = 1; at <= word.length; at++) {
    box.value = word.slice(0, at);
    box.dispatchEvent(new Event('input'));
    counts.push(Number(shown.textContent));
  }
  return counts;
};

// A word typed the way a word is typed, with no pause inside it.
passes = 0;
const counts = type(WORD);
const duringWord = passes;
await nap(600);
const afterWord = passes;

// The box cleared: the whole plan comes back, and it is arranged once the hand
// has stopped rather than not at all.
passes = 0;
box.value = '';
box.dispatchEvent(new Event('input'));
const beforeSettling = passes;
await nap(600);
const afterClearing = passes;
// Read here and not at the end: the loop below finishes on the whole word,
// which this corpus matches nothing for.
const arranged = cy.nodes(':visible').length;

// And the same word with a pause after every character. Each pause is its own
// pause, so every change of the visible set gets its own arrangement — the wait
// delays a layout and never drops one.
passes = 0;
for (let at = 1; at <= WORD.length; at++) {
  box.value = WORD.slice(0, at);
  box.dispatchEvent(new Event('input'));
  await nap(300);
}
return {counts, duringWord, afterWord, beforeSettling, afterClearing, arranged,
        slow: passes};
"""


def test_the_drawing_is_arranged_once_the_typing_stops_and_not_during_it(
    index: Index, tmp_path: Path
):
    """A search box that rearranges the graph under the hand that is typing.

    `applyFilter` lays out only when the VISIBLE SET changed, which was enough
    while a bare word was a substring: a substring can only narrow as a word
    grows, so the set moved once or twice per word and then stopped. The
    subsequence tier does not behave that way. Typing `otherwise` into this
    corpus keeps 27, 2, 2, 11, 3, 0, 0, 0, 0 records as the characters go in —
    the drawing expanded to eleven boxes on the fourth character and collapsed to
    three on the fifth — and each of those is an `await elk.layout` over the whole
    visible subgraph, run while the reader is four characters into a nine
    character word.

    So the ARRANGEMENT waits and the filter does not. Which nodes are faded, how
    many are shown and whether the empty-canvas box is up are all cheap, and they
    are what somebody is looking at while they type; the layout is the expensive
    half and the half that has to hold still. `counts` below is the proof that
    only one of the two was delayed.

    In Chrome for the reason the rest of this file is: cytoscape and ELK need a
    real document, and the question is what the drawing did.
    """
    page = render_graph(index, ROUTES, base_commit=HEAD, may_write=True)
    got = measured_in(
        chrome(),
        page,
        tmp_path / "typing.html",
        1900,
        _TYPING.replace("WORD", '"otherwise"'),
        height=820,
        patience=9000,
    )

    # The corpus has to actually move under this word, or every count below is
    # zero for the wrong reason.
    assert len(set(got["counts"])) >= 3, (
        f"typing this word never changes what is shown here: {got['counts']}"
    )
    # And the filter itself answered on every keystroke, which is the half that
    # must not be delayed.
    assert got["counts"][0] != got["counts"][1], got["counts"]

    assert got["duringWord"] == 0, (
        f"the drawing was arranged {got['duringWord']} times while the word was still "
        f"being typed: {got['counts']}"
    )
    assert got["afterWord"] == 1, (
        f"{got['afterWord']} arrangements landed after the typing stopped, where the "
        "collapsed changes are worth exactly one"
    )
    assert got["beforeSettling"] == 0 and got["afterClearing"] == 1, got
    assert got["arranged"] == len(index.plan), (
        "clearing the box did not bring the plan back"
    )
    # Typed slowly, every change of the set is arranged: the timer delays a
    # layout and never swallows one.
    assert got["slow"] > got["afterWord"], (
        f"a word typed with a pause after every character was arranged {got['slow']} "
        "times, which is no more than typing it at speed — the wait is dropping layouts "
        "rather than collapsing them"
    )


# --------------------------------------------------------------------------- #
# Who the page is drawn for
# --------------------------------------------------------------------------- #

_READS_ANYWAY = """
const box = document.getElementById('q');
const shown = document.getElementById('shown');
const nap = ms => new Promise(resolve => setTimeout(resolve, ms));

const all = cy.nodes(':visible').length;
box.value = WORD;
box.dispatchEvent(new Event('input'));
await nap(600);
const filtered = cy.nodes(':visible').length;
const said = Number(shown.textContent);
box.value = '';
box.dispatchEvent(new Event('input'));
await nap(600);

// Whether the script got as far as the write half at all. `connecting` is a
// top-level `let`, so reading it before its declaration is evaluated throws
// rather than answering `undefined` — which is the tell AGENTS.md records for a
// script that died somewhere above. It catches a throw ANYWHERE above that
// declaration, which is the whole cytoscape construction — including a future
// bare dereference of `CONNECT`, `SAVE` or `DISCARD`, the three constants that
// now bind to null on this page. The assignments themselves cannot throw; a
// `.something` on one of them can, and that is what this is standing over.
let reached;
try { reached = typeof connecting; } catch (error) { reached = 'threw ' + error.name; }

return {
  all, filtered, said, reached,
  back: cy.nodes(':visible').length,
  // Asked of the document rather than of the page's text: the words "Edit
  // dependencies" are still in the script, because the rendered-file export has
  // always shipped them with nothing to reach them. What must be gone is the
  // element somebody can press.
  bar: !!document.getElementById('commitbar'),
  connect: !!document.getElementById('connect'),
  save: !!document.getElementById('save'),
  discard: !!document.getElementById('discard'),
  base: !!document.getElementById('base'),
};
"""


def test_a_served_graph_for_a_reader_offers_no_edit_mode_and_still_draws(
    index: Index, tmp_path: Path
):
    """A signed-out visitor was served "Edit dependencies", drew edges on the
    canvas, pressed Save and collected a 403 for every one of them.

    `editable` here was `base_commit is not None` — "there is a server behind this
    page" standing in for "this person may write" — which is the exact conflation
    `/table` was cured of on the `reader-table` branch, immediately above this
    route in `web.py` and never carried across to it.

    `design/QUEUE.md` predicted for the table that the flag would have to SPLIT
    rather than narrow, because the reader still sorts, filters and follows links.
    On the table it narrowed; here it narrows further, because the flag has only
    ever drawn `#commitbar`. So the claim below is in two halves: nothing a person
    can press to write, and a drawing that still arranges itself and still
    filters.

    Not driven through a dbltap into a record, which is this canvas's way in: it
    sets `location.href`, and the DOM of the page the harness is standing on is
    the only channel out of a headless run. `test_render.py` holds the rest of
    what the writer's page must carry.
    """
    a_record = sorted(index.plan)[0]

    # The control, and the reason it is one line of text rather than a second
    # browser run: without it every assertion below would also pass on a page
    # that had lost its commit bar for everybody.
    assert 'id="connect"' in render_graph(index, ROUTES, base_commit=HEAD, may_write=True)

    got = measured_in(
        chrome(),
        render_graph(index, ROUTES, base_commit=HEAD),
        tmp_path / "reader.html",
        1900,
        _READS_ANYWAY.replace("WORD", json.dumps(a_record)),
        height=820,
        patience=3500,
    )

    assert got["reached"] == "boolean", (
        f"the script stopped before the write half: `typeof connecting` said {got['reached']}"
    )
    for key, element in (
        ("bar", "commitbar"),
        ("connect", "connect"),
        ("save", "save"),
        ("discard", "discard"),
        ("base", "base"),
    ):
        assert got[key] is False, f"a reader is offered #{element}, which can only refuse them"

    # And still a graph: every planned record drawn, the filter narrowing it and
    # the count agreeing with the canvas, the whole plan back when the box empties.
    assert got["all"] == len(index.plan)
    assert 0 < got["filtered"] < got["all"], (
        f"searching for {a_record} left {got['filtered']} of {got['all']} nodes drawn"
    )
    # The bar counts what MATCHED (`keep.size`); the canvas also keeps what those
    # depend on, faded, and every box they sit in — so the two numbers are not the
    # same number and never were.
    assert 0 < got["said"] <= got["filtered"], (
        f"the bar says {got['said']} shown over a canvas drawing {got['filtered']}"
    )
    assert got["back"] == got["all"], "clearing the box did not bring the plan back"


# A real pointer, because cytoscape answers the canvas's own `mousemove` with
# its own hit test and nothing else: a `mouseover` dispatched on the node from
# a script would skip exactly the part that decides which element is under the
# pointer.
_A_MOUSE = (
    "--blink-settings=primaryHoverType=2,availableHoverTypes=2,"
    "primaryPointerType=4,availablePointerTypes=4",
)

# A card with edges, and where on the screen its middle is. Childless only: a
# box answers the pointer from its label band and nowhere else, which is the
# card's rule and has its own handling. Cards whose middle another card covers
# are skipped, since the pointer would be asking about that one instead.
_A_CARD_WITH_EDGES = """(() => {
  const area = CYBOX.getBoundingClientRect();
  const leaves = cy.nodes().filter(n => n.isChildless() && n.visible());
  for (const node of leaves.toArray()) {
    if (!node.connectedEdges().length) continue;
    const at = node.renderedPosition();
    const x = Math.round(area.left + at.x), y = Math.round(area.top + at.y);
    if (x < area.left + 5 || x > area.right - 5 || y < area.top + 5 || y > area.bottom - 5)
      continue;
    const covered = leaves.some(other => other !== node && (() => {
      const b = other.renderedBoundingBox({includeLabels: false});
      return at.x >= b.x1 && at.x <= b.x2 && at.y >= b.y1 && at.y <= b.y2;
    })());
    if (covered) continue;
    return {id: node.id(), x, y, edges: cy.edges().length};
  }
  return null;
})()"""

_WHAT_IS_LIT = """(() => {
  const ids = c => c.map(e => e.id()).sort();
  const node = cy.getElementById(%s);
  const lit = cy.edges('.lit');
  return {
    own: ids(node.connectedEdges()),
    lit: ids(lit),
    unlit: cy.edges('.unlit').length,
    width: lit.length ? lit[0].style('width') : null,
    weight: lit.length ? edgeWidth(lit[0]) : null,
    depth: lit.length ? lit[0].style('z-compound-depth') : null,
    faded: cy.edges('.unlit').length ? cy.edges('.unlit')[0].style('opacity') : null,
  };
})()"""


def test_pointing_at_a_card_lights_its_own_edges_and_fades_the_rest(
    index: Index, tmp_path: Path
):
    """jcanton, 2026-10-12: "highlight edges connected to a node when hovering over
    a node" — and every other edge faded, which was his pick over leaving them.

    Asked twice, on the way in and on the way out, because the way out is the half
    that goes wrong silently: a drawing left with one card's edges lit and the
    rest at a quarter opacity after the pointer has gone looks like a drawing that
    is broken, not like a highlight that stuck.
    """
    import time

    from browser import _devtools, _evaluated

    where = tmp_path / "lit.html"
    where.write_text(render_graph(index, ROUTES, base_commit=HEAD, may_write=True))
    with _devtools(chrome(), where.as_uri(), tmp_path / "lit-profile", _A_MOUSE) as (call, _):
        call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1600, "height": 900, "deviceScaleFactor": 1, "mobile": False},
        )
        time.sleep(3.5)
        card = _evaluated(call, _A_CARD_WITH_EDGES)
        assert card, "the drawing has no uncovered card with an edge to point at"
        call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": card["x"], "y": card["y"]})
        time.sleep(0.3)
        during = _evaluated(call, _WHAT_IS_LIT % json.dumps(card["id"]))
        # Off every node: the canvas's top-left corner, inside its padding.
        area = _evaluated(call, "(() => { const b = CYBOX.getBoundingClientRect(); "
                                "return [Math.round(b.left + 2), Math.round(b.top + 2)]; })()")
        call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": area[0], "y": area[1]})
        time.sleep(0.3)
        after = _evaluated(call, _WHAT_IS_LIT % json.dumps(card["id"]))

    assert during["lit"] == during["own"], (
        f"pointing at {card['id']} lit {during['lit']}, and its own edges are {during['own']}"
    )
    assert during["unlit"] == card["edges"] - len(during["own"]), (
        "the edges that are not the card's were not all faded"
    )
    # A step thicker than its own weight, not one width for all: the weight is
    # the second channel telling two edges apart, and they are lit to be read.
    lit_width = float(during["width"].removesuffix("px"))
    assert lit_width == pytest.approx(during["weight"] + 1.5), during
    assert during["depth"] == "top", during
    assert float(during["faded"] or 1) < 0.5, during
    assert after["lit"] == [] and after["unlit"] == 0, (
        f"the pointer left and the drawing stayed lit: {after}"
    )


_THE_CARD = """(() => {
  const card = document.getElementById('card');
  const title = card.querySelector('.card-title');
  return {shown: !card.hidden, title: title ? title.textContent : null};
})()"""

# A point on the canvas that is neither a node nor the card: a press there is a
# press "somewhere else". Each corner of the canvas, inside its padding, and the
# first one the card is not covering.
_OFF_EVERYTHING = """(() => {
  const area = CYBOX.getBoundingClientRect();
  const card = document.getElementById('card').getBoundingClientRect();
  const corners = [[area.left + 3, area.top + 3], [area.right - 3, area.top + 3],
                   [area.left + 3, area.bottom - 3], [area.right - 3, area.bottom - 3]];
  const inside = ([x, y]) => x >= card.left && x <= card.right && y >= card.top && y <= card.bottom;
  const free = corners.find(corner => !inside(corner));
  return free.map(Math.round);
})()"""


def test_the_graph_card_opens_on_a_click_and_not_on_a_hover(index: Index, tmp_path: Path):
    """jcanton, 2026-10-12: "let's not make the pop-up card show up on hover, only
    when clicking a record/node".

    A real pointer, for the reason `_A_MOUSE` gives, and a real press: the card
    is closed by a capture-phase `pointerdown` in the shell before cytoscape's
    `tap` opens the next one, and an emitted `tap` has no `pointerdown` in front
    of it — so only a real click can show that order works.

    Four questions, each the way the old card would have answered wrongly:
    pointing and waiting past the hover delay opens nothing; a click opens this
    node's card; the pointer leaving the node does not close it, because a card
    you clicked for that vanished when the pointer moved off it would be a hover
    card with an extra step; and a press anywhere else, or Escape, does.
    """
    import time

    from browser import _devtools, _evaluated

    def click(call, x, y):
        for kind in ("mousePressed", "mouseReleased"):
            call(
                "Input.dispatchMouseEvent",
                {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1},
            )

    where = tmp_path / "clickcard.html"
    where.write_text(render_graph(index, ROUTES, base_commit=HEAD, may_write=True))
    with _devtools(chrome(), where.as_uri(), tmp_path / "click-profile", _A_MOUSE) as (call, _):
        call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1600, "height": 900, "deviceScaleFactor": 1, "mobile": False},
        )
        time.sleep(3.5)
        node = _evaluated(call, _A_CARD_WITH_EDGES)
        assert node, "the drawing has no uncovered card to point at"
        title = _evaluated(call, f"cy.getElementById({json.dumps(node['id'])}).data('title')")

        call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": node["x"], "y": node["y"]})
        # Past the 600ms the hover card used to wait for.
        time.sleep(0.9)
        hovered = _evaluated(call, _THE_CARD)

        click(call, node["x"], node["y"])
        time.sleep(0.3)
        clicked = _evaluated(call, _THE_CARD)

        away = _evaluated(call, _OFF_EVERYTHING)
        call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": away[0], "y": away[1]})
        time.sleep(0.5)
        left = _evaluated(call, _THE_CARD)

        click(call, away[0], away[1])
        time.sleep(0.3)
        pressed_elsewhere = _evaluated(call, _THE_CARD)

        # Far enough from the last press that the two are not one double-click.
        time.sleep(0.6)
        click(call, node["x"], node["y"])
        time.sleep(0.3)
        again = _evaluated(call, _THE_CARD)
        _evaluated(
            # `bubbles`, as a real key's event does: without it the event stops at
            # the document and never reaches the window the shell listens on.
            call,
            "document.dispatchEvent("
            "new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})), 0",
        )
        escaped = _evaluated(call, _THE_CARD)

    assert not hovered["shown"], "pointing at a node and waiting opened its card"
    assert clicked == {"shown": True, "title": title}, clicked
    assert left["shown"], "the clicked card closed when the pointer left the node"
    assert not pressed_elsewhere["shown"], "a press off the card and off every node left it up"
    assert again["shown"], "a second click on the node did not open its card again"
    assert not escaped["shown"], "Escape left the card up"


_WHERE_IT_IS = """(() => {
  const node = cy.getElementById(%s).position();
  return {pan: cy.pan(), node: {x: node.x, y: node.y},
          card: !document.getElementById('card').hidden, cursor: getComputedStyle(CYBOX).cursor};
})()"""


def test_space_and_a_drag_from_a_card_pans_instead_of_moving_the_card(
    index: Index, tmp_path: Path
):
    """jcanton, 2026-12-03: "space+mouse click and drag = pan in the graph".

    A plain drag pans only from empty ground, so the question is a drag that
    starts ON a card, asked twice: with Space held it moves the view and leaves
    the card where the layout put it; without, the same drag moves the card. The
    second is the control, since without it a drag that missed the card would pass the
    first half. A real pointer and a real key, because what decides grab or pan is
    cytoscape's own hit test and the window's own `keydown`.
    """
    import time

    from browser import _devtools, _evaluated

    def drag(call, x, y):
        call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        call("Input.dispatchMouseEvent",
             {"type": "mousePressed", "x": x, "y": y, "button": "left", "buttons": 1,
              "clickCount": 1})
        for step in range(1, 7):
            call("Input.dispatchMouseEvent",
                 {"type": "mouseMoved", "x": x + 20 * step, "y": y + 10 * step,
                  "button": "left", "buttons": 1})
            time.sleep(0.03)
        call("Input.dispatchMouseEvent",
             {"type": "mouseReleased", "x": x + 120, "y": y + 60, "button": "left",
              "buttons": 0, "clickCount": 1})
        time.sleep(0.3)

    space = {"key": " ", "code": "Space", "windowsVirtualKeyCode": 32}
    where = tmp_path / "spacepan.html"
    where.write_text(render_graph(index, ROUTES, base_commit=HEAD, may_write=True))
    with _devtools(chrome(), where.as_uri(), tmp_path / "pan-profile", _A_MOUSE) as (call, _):
        call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1600, "height": 900, "deviceScaleFactor": 1, "mobile": False},
        )
        time.sleep(3.5)
        node = _evaluated(call, _A_CARD_WITH_EDGES)
        assert node, "the drawing has no uncovered card to drag"
        asked = _WHERE_IT_IS % json.dumps(node["id"])

        call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": node["x"], "y": node["y"]})
        before = _evaluated(call, asked)
        call("Input.dispatchKeyEvent", {"type": "keyDown", "text": " ", **space})
        held = _evaluated(call, asked)
        drag(call, node["x"], node["y"])
        call("Input.dispatchKeyEvent", {"type": "keyUp", **space})
        panned = _evaluated(call, asked)

        # Where the card is now, which is where the pan took it
        at = _evaluated(call, f"(() => {{ const p = cy.getElementById({json.dumps(node['id'])})"
                              ".renderedPosition(); const b = CYBOX.getBoundingClientRect();"
                              " return [Math.round(b.left + p.x), Math.round(b.top + p.y)]; })()")
        drag(call, at[0], at[1])
        moved = _evaluated(call, asked)

    assert held["cursor"] == "grab", f"holding Space over the canvas showed {held['cursor']}"
    assert panned["node"] == before["node"], (
        f"with Space held the drag moved the card: {before['node']} -> {panned['node']}"
    )
    shift = (panned["pan"]["x"] - before["pan"]["x"], panned["pan"]["y"] - before["pan"]["y"])
    assert abs(shift[0] - 120) < 5 and abs(shift[1] - 60) < 5, (
        f"with Space held a drag of (120, 60) panned the view by {shift}"
    )
    assert not panned["card"], "a pan with Space held opened the card it started on"
    assert panned["cursor"] != "grab", "letting go of Space left the grab cursor up"
    assert moved["pan"] == panned["pan"] and moved["node"] != panned["node"], (
        f"without Space the same drag should move the card and not the view: {moved}"
    )
