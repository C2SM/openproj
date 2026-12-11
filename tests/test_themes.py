"""Colour schemes: sixteen numbers in, fifty-five tokens out.

The app draws with fifty-five colour tokens and a base16 scheme supplies sixteen,
so the other thirty-nine are derived — once, for every scheme, in `_scheme_css`.
That is the only reason offering eighteen palettes is a small feature rather than
eighteen small features, and it is also the risk: one mapping that is wrong is
wrong everywhere.

So the numbers are asked of the schemes themselves. Twice, in two different
places, because they are two different questions. What a palette hands us is
arithmetic and is asked in Python. What the page ends up painting is `color-mix`
and cascade, and is asked of Chrome.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from browser import chrome, measured_in

from openproj.index import build_index
from openproj.model import load_repo
from openproj.render import (
    ROUTES,
    STATUS_SLOTS,
    STATUSES,
    _chosen,
    _scheme_css,
    render_graph,
    render_table,
)
from openproj.render.styles import _CODE_HUES, _readable
from openproj.themes import FAMILIES, SLOTS, contrast

HEAD = "0" * 40


def test_every_palette_is_sixteen_colours():
    """The format is a fixed list, and a palette missing one of them would be a
    page with an unresolvable `var()` on it — which draws as nothing rather than
    as an error."""
    assert FAMILIES, "no schemes at all"
    for family in FAMILIES:
        for palette in (family.light, family.dark):
            slots = palette.slots
            assert tuple(slots) == SLOTS, palette.source
            for slot, value in slots.items():
                assert re.fullmatch(r"#[0-9a-f]{6}", value), (palette.source, slot, value)


def test_a_family_is_a_light_and_a_dark():
    """The picker chooses the family and the switch still chooses the polarity, so
    a family that answers only one of them is a switch that does nothing on that
    scheme."""
    for family in FAMILIES:
        light = family.light.slots
        dark = family.dark.slots
        assert contrast(light["base00"], "#ffffff") < contrast(dark["base00"], "#ffffff"), (
            f"{family.key}: the light palette's background is not lighter than the dark one's"
        )
    assert len({family.key for family in FAMILIES}) == len(FAMILIES), "two families, one key"


def test_the_ink_a_scheme_is_read_in_clears_the_floor():
    """base05 is what the format calls the foreground and a terminal scheme is
    free to make it anything: Material Lighter's is a teal at 1.8:1 against its
    own background, which is why that family is not offered. The pick is by
    contrast, so this is the assertion the pick exists to satisfy — on every
    palette, including the ones added after today.
    """
    for family in FAMILIES:
        for palette in (family.light, family.dark):
            slots = palette.slots
            picked = _chosen(slots)
            ink = contrast(slots[picked["fg"]], slots["base00"])
            muted = contrast(slots[picked["muted"]], slots["base00"])
            link = contrast(slots[picked["accent"]], slots["base00"])
            assert ink >= 7.0, f"{palette.source}: ink at {ink:.1f}:1"
            assert muted >= 4.5, f"{palette.source}: secondary ink at {muted:.1f}:1"
            assert link >= 3.5, f"{palette.source}: links at {link:.1f}:1"
            assert muted < ink, (
                f"{palette.source}: the secondary ink is not quieter than the primary, "
                "so the page has one level of hierarchy where it draws two"
            )


def test_every_scheme_can_be_read_inside_a_code_fence():
    """The eight syntax hues, on the ground a fence is actually drawn on.

    **This is the measurement that decided the derivation.** The obvious mapping
    is the nominal one — base08 red for a variable, base0B green for a string, and
    so on, which is what those slots were put in the format for. Taken straight,
    over these nine families in both polarities, it put 95 of 144 combinations
    below AA: Default light's yellow at 1.25 against its own `--surface-2`,
    Silk's blue at 1.79, Tomorrow's orange at 1.90. A terminal palette's hues are
    chosen against a terminal's background, and most of these families have a
    light polarity with a near-white one.

    So `_readable` keeps the hue and takes the lightness, exactly as `_chosen`
    does for the ink. This asks the result, per family, per polarity, per role —
    against base01, because `--surface-2` is what a `<pre>` sits on and not
    base00.
    """
    for family in FAMILIES:
        for polarity, palette in (("light", family.light), ("dark", family.dark)):
            slots = palette.slots
            picks = _chosen(slots)
            ink, ground = slots[picks["fg"]], slots["base01"]
            for role, slot in _CODE_HUES.items():
                drawn = _readable(slots[slot], ground, ink)
                ratio = contrast(drawn, ground)
                assert ratio >= 4.5, (
                    f"{family.key} {polarity}: {role} ({slot}) is {ratio:.2f} on the "
                    f"ground a fence is drawn on"
                )


def test_the_app_s_own_code_palette_is_readable_too():
    """The app's own colours have no sixteen to derive from, so the eight are
    written by hand in the shell — which means nothing measures them unless this
    does.

    Read out of `shell.py` and not out of a rendered page, because a rendered
    page carries `_scheme_css` as well and its derived `--code-*` values match the
    same pattern: the first version of this test measured Solarized's blue
    against the app's grey ground and failed on a colour that was never meant to
    be drawn there. Which ground a value belongs to is decided by the `--bg` of
    the block it is written in, which is exactly what the cascade decides too.
    """
    source = (Path(__file__).resolve().parents[1] / "src/openproj/render/shell.py").read_text(
        encoding="utf-8"
    )
    grounds = {"#ffffff": "#f5f8f8", "#11181b": "#1c262a"}
    ground, measured = None, 0
    for line in source.splitlines():
        found = re.search(r"--bg: (#[0-9a-f]{6})", line)
        if found and found.group(1) in grounds:
            ground = grounds[found.group(1)]
        for value in re.findall(r"--code-\w+: (#[0-9a-f]{6})", line):
            assert ground, f"a code colour before any --bg told us its ground: {value}"
            ratio = contrast(value, ground)
            assert ratio >= 4.5, f"{value} is {ratio:.2f} on {ground}"
            measured += 1
    # Eight hues, two polarities, and the dark block is written twice — once for
    # `prefers-color-scheme` and once for the explicit `[data-theme="dark"]`.
    assert measured == 8 * 3, measured


def test_the_stylesheet_answers_all_three_states_of_the_switch():
    """A theme choice has three states — light, dark, and the default, which
    follows the system — and a scheme has to answer all of them or a reader who
    has never touched the switch gets a light palette on a dark desktop.
    """
    css = _scheme_css()
    for family in FAMILIES:
        assert f':root[data-scheme="{family.key}"] {{' in css
        assert f':root[data-scheme="{family.key}"][data-theme="dark"] {{' in css
        assert f'  :root[data-scheme="{family.key}"]:not([data-theme="light"]) {{' in css, (
            f"{family.key} does not follow a dark system"
        )
    # And the derivation is one block for all of them, not one per scheme.
    page = render_table(
        build_index(*_seed(), date(2026, 8, 17)), ROUTES, base_commit=HEAD, may_write=True
    )
    assert page.count(":root[data-scheme] {") == 1 + len(STATUS_SLOTS)


def _seed():
    records, config, _ = load_repo(Path(__file__).resolve().parents[1] / "seed")
    return records, config


# Every scheme, both polarities, in one page load: set the attributes, read what
# the page actually resolves, and hand back the ratios. `getComputedStyle` on a
# custom property returns the token stream it was written as, so a mix has to go
# through something that computes it — the same 1x1 canvas the graph uses to hand
# cytoscape a colour it can read.
_CONTRAST = """
const dye = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
const rgb = value => {
  dye.clearRect(0, 0, 1, 1);
  dye.fillStyle = '#000';
  dye.fillStyle = value;
  dye.fillRect(0, 0, 1, 1);
  const [r, g, b] = dye.getImageData(0, 0, 1, 1).data;
  return [r / 255, g / 255, b / 255];
};
const lum = value => {
  const [r, g, b] = rgb(value).map(one =>
    one <= 0.03928 ? one / 12.92 : Math.pow((one + 0.055) / 1.055, 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (one, two) => {
  const [a, b] = [lum(one), lum(two)].sort((x, y) => x - y);
  return (b + 0.05) / (a + 0.05);
};
const root = document.documentElement;
const token = name => getComputedStyle(root).getPropertyValue(name).trim();

const out = [];
for (const scheme of SCHEMES) {
  for (const polarity of ['light', 'dark']) {
    if (scheme) root.dataset.scheme = scheme; else delete root.dataset.scheme;
    root.dataset.theme = polarity;
    const bg = token('--bg');
    const worst = {};
    worst.fg = ratio(token('--fg'), bg);
    worst.muted = ratio(token('--muted'), bg);
    worst.accent = ratio(token('--accent'), bg);
    for (const status of STATUSES) {
      // The chip: its word on its own soft ground.
      worst['chip:' + status] = ratio(token(`--st-${status}-text`),
                                      token(`--st-${status}-soft`));
      // The node and the bar: the title on the fill it is drawn on.
      worst['fill:' + status] = ratio(token(`--st-${status}-ink`), token(`--st-${status}`));
    }
    out.push({scheme: scheme || 'openproj', polarity, worst});
  }
}
return out;
"""


def test_every_scheme_is_readable_where_the_page_paints_it(tmp_path: Path):
    """The derivation, measured where it happens.

    Python can check what a palette hands us; only a browser can check what the
    cascade and `color-mix` make of it. Every family, both polarities, every
    status chip and every status fill — which is 190 ratios, and the reason they
    are worth having is that the mapping is ONE mapping: a mix at the wrong
    proportion is unreadable on eighteen palettes at once, and pleasant on the
    one somebody happened to look at.

    4.5:1 is AA for body text and is what a chip's word and a node's title are.
    """
    page = render_table(
        build_index(*_seed(), date(2026, 8, 17)), ROUTES, base_commit=HEAD, may_write=True
    )
    keys = ["", *(family.key for family in FAMILIES)]
    # Both lists interpolated, and the second one used not to be: it was the
    # status ladder retyped as a JavaScript literal in a test file, which is the
    # "corpus that does not contain the one string that matters" failure with the
    # corpus written by hand. This is the ONE harness that measures what
    # `color-mix` actually paints per scheme, so a rung it does not know about is
    # a rung nobody has ever measured — and it stayed green through the commit
    # that added one, still reporting 190 ratios about five statuses.
    script = (
        f"const SCHEMES = {keys!r};\nconst STATUSES = {list(STATUSES)!r};\n" + _CONTRAST
    ).replace("'", '"')
    got = measured_in(
        chrome(), page, tmp_path / "contrast.html", 1200, script, height=900, patience=2500
    )

    # 4.5:1 is AA for body text, which is what a chip's word and a node's title
    # are. Links are held to 3.5 and the floor is argued where it is set
    # (`_LINK_FLOOR` in `render.py`): Solarized's blue on Solarized's cream is
    # 4.1, and refusing Solarized over that is refusing the scheme half the
    # people who asked for this meant by it.
    floor = {"accent": 3.5}
    bad = [
        f"{one['scheme']}/{one['polarity']} {what} {ratio:.1f}:1"
        for one in got
        for what, ratio in one["worst"].items()
        if ratio < floor.get(what, 4.5)
    ]
    assert not bad, bad


_PICKER = """
const select = document.getElementById('scheme');
const before = document.documentElement.dataset.scheme;
select.value = 'gruvbox';
select.dispatchEvent(new Event('change'));
const chosen = {scheme: document.documentElement.dataset.scheme,
                stored: localStorage.getItem('openproj:scheme'),
                bg: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()};
select.value = '';
select.dispatchEvent(new Event('change'));
const cleared = {scheme: document.documentElement.dataset.scheme ?? null,
                 stored: localStorage.getItem('openproj:scheme'),
                 bg: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()};
return {before: before ?? null, chosen, cleared,
        offered: [...document.querySelectorAll('#schemes [role=option]')]
          .map(o => o.dataset.value)};
"""


def test_the_picker_puts_the_scheme_on_the_page_and_takes_it_off_again(tmp_path: Path):
    """Choosing a scheme is one attribute on the root element, and choosing
    "openproj" is the absence of it — not a scheme named default.

    The whole stylesheet is written for a page with no `data-scheme` on it, and
    every rule that answers a scheme is one specificity step above that. A
    "default" scheme would be a second copy of the app's own palette, free to
    drift from the one every page without a choice is still drawn in.
    """
    page = render_table(
        build_index(*_seed(), date(2026, 8, 17)), ROUTES, base_commit=HEAD, may_write=True
    )
    got = measured_in(
        chrome(), page, tmp_path / "picker.html", 1200, _PICKER, height=900, patience=2000
    )

    assert got["before"] is None, "a page nobody has chosen for arrives with a scheme"
    assert got["offered"][0] == "", "the app's own colours are the first option"
    assert set(got["offered"][1:]) == {family.key for family in FAMILIES}
    assert got["chosen"]["scheme"] == "gruvbox"
    assert got["chosen"]["stored"] == "gruvbox"
    assert got["chosen"]["bg"] == "#fbf1c7", got["chosen"]
    assert got["cleared"]["scheme"] is None, "the attribute stayed on the page"
    assert got["cleared"]["stored"] == ""
    assert got["cleared"]["bg"] == "#ffffff", got["cleared"]


_OPENED_ON_THE_LAST = """
const button = document.getElementById('scheme');
const list = document.getElementById('schemes');
button.value = LAST;
button.dispatchEvent(new Event('change', {bubbles: true}));
button.focus();
button.click();
const at = button.getBoundingClientRect(), drawn = list.getBoundingClientRect();
const held = list.querySelector('[aria-selected="true"]');
const opened = {top: drawn.top, bottom: drawn.bottom, under: at.bottom, open: !list.hidden,
                held: held && held.dataset.value};
button.dispatchEvent(new KeyboardEvent('keydown', {key: 'Home', bubbles: true}));
button.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
await new Promise(done => setTimeout(done, 50));
return {opened, picked: document.documentElement.dataset.scheme ?? null,
        face: button.querySelector('.chipword').textContent.trim(), shut: list.hidden};
"""


def test_the_picker_opens_under_itself_whichever_scheme_is_chosen(tmp_path: Path):
    """jcanton, 2026-12-08: with a scheme near the bottom of the list chosen, the
    picker opened above the top of the page.

    It was a native select, and on macOS every browser opens a select's menu with
    the chosen option over the control. Nine rows of menu above a control in the
    page's top corner is nine rows above the window. The list is the status
    picker's now, placed under its button by `rungPlace` and inside the viewport.
    """
    page = render_table(
        build_index(*_seed(), date(2026, 8, 17)), ROUTES, base_commit=HEAD, may_write=True
    )
    last = FAMILIES[-1].key
    got = measured_in(
        chrome(),
        page,
        tmp_path / "opened.html",
        1200,
        _OPENED_ON_THE_LAST.replace("LAST", repr(last)),
        height=700,
        patience=2000,
    )

    opened = got["opened"]
    assert opened["open"], "clicking the picker opened nothing"
    assert opened["held"] == last, opened
    assert opened["top"] >= opened["under"], f"the list opened over its button: {opened}"
    assert opened["bottom"] <= 700, f"the list runs off the bottom of the window: {opened}"
    assert got["picked"] is None, "Home and Enter did not pick the app's own colours"
    assert got["face"] == "openproj", got
    assert got["shut"], "the list stayed open after a pick"


_WIDTHS = """
const button = document.getElementById('scheme');
const list = document.getElementById('schemes');
const widths = [];
for (const row of list.querySelectorAll('[role=option]')) {
  button.value = row.dataset.value;
  button.dispatchEvent(new Event('change', {bubbles: true}));
  await new Promise(done => setTimeout(done, 0));
  button.focus();
  button.click();
  widths.push({scheme: row.dataset.value,
               face: button.querySelector('.chipword').textContent.trim(),
               button: button.getBoundingClientRect().width,
               list: list.getBoundingClientRect().width});
  button.click();
}
return widths;
"""


def test_the_picker_is_one_width_whichever_scheme_is_chosen(tmp_path: Path):
    """jcanton, 2026-12-09: "the width of the menu changes depending on the
    selected scheme, let's fix it to the widest."

    The list is at least its button's width, and the button was its chosen
    label's. So `openproj` chosen drew a narrower button and a narrower menu than
    `Solarized` chosen. Every label now sits unseen under the chosen one.
    """
    page = render_table(
        build_index(*_seed(), date(2026, 8, 17)), ROUTES, base_commit=HEAD, may_write=True
    )
    got = measured_in(
        chrome(), page, tmp_path / "widths.html", 1200, _WIDTHS, height=900, patience=2000
    )

    assert len(got) == len(FAMILIES) + 1, got
    assert [one["face"] for one in got[1:]] == [family.label for family in FAMILIES], got
    assert len({round(one["button"], 1) for one in got}) == 1, got
    assert len({round(one["list"], 1) for one in got}) == 1, got


_GLYPH = """
const root = document.documentElement;
const button = document.getElementById('theme');
// How far the drawing's ink sits from the circle's centre, in CSS px. The ink's
// own box (`getBBox`) and not the svg's: the svg is centred by the flexbox
// whatever is drawn in it, and what was off centre was the ink.
const offBy = svg => {
  const box = svg.getBBox();
  const p = new DOMPoint(box.x + box.width / 2, box.y + box.height / 2)
    .matrixTransform(svg.getScreenCTM());
  const c = button.getBoundingClientRect();
  return Math.round(Math.hypot(p.x - (c.x + c.width / 2), p.y - (c.y + c.height / 2)) * 100) / 100;
};
const read = () => {
  const shown = [...button.querySelectorAll('svg')].filter(one => one.getClientRects().length);
  return {
    glyph: shown.map(one => one.getAttribute('class')).join(' '),
    offBy: shown.map(offBy),
    named: button.getAttribute('aria-label'),
    theme: root.dataset.theme ?? null,
    stored: localStorage.getItem('openproj:theme'),
  };
};
const following = read();
button.click();
const light = read();
button.click();
const dark = read();
button.click();
return {following, light, dark, again: read()};
"""


def test_the_switch_wears_the_mode_it_is_in_and_names_the_one_it_offers(tmp_path: Path):
    """A half circle while the page follows the browser, a sun while it is pinned
    light, a moon while it is pinned dark, and the third click follows again.

    The glyph was once the destination, "click here for dark", and jcanton,
    2026-09-16: "swap light/dark icons: currently the moon is shown in light mode
    and vice-versa." Read as a state, a moon on a light page says the page is
    dark, which it plainly is not. The `aria-label` keeps the destination, because
    a screen reader announces a button as something to press.

    Two states until 2026-12-04, and the first click pinned the page for good:
    nothing on it went back to following the browser. So the third state is
    asserted by what it leaves behind, no attribute and nothing stored, which is
    what the guarded media query answers.
    """
    page = render_table(
        build_index(*_seed(), date(2026, 8, 17)), ROUTES, base_commit=HEAD, may_write=True
    )
    got = measured_in(
        chrome(), page, tmp_path / "glyph.html", 1200, _GLYPH, height=900, patience=1500
    )

    # Centred to a quarter of a pixel, the ink and not the box. The characters
    # these replaced sat as far off as their fallback font put them.
    for state in ("following", "light", "dark"):
        off = got[state].pop("offBy")
        assert len(off) == 1 and off[0] <= 0.25, f"{state}: the ink is {off}px off centre"
    got["again"].pop("offBy")
    assert got["following"] == {
        "glyph": "follow",
        "named": "Light mode",
        "theme": None,
        "stored": None,
    }, got["following"]
    assert got["light"] == {
        "glyph": "light",
        "named": "Dark mode",
        "theme": "light",
        "stored": "light",
    }, got["light"]
    assert got["dark"] == {
        "glyph": "dark",
        "named": "Follow the browser",
        "theme": "dark",
        "stored": "dark",
    }, got["dark"]
    assert got["again"] == got["following"], got["again"]


_BOXES = """
const root = document.documentElement;
root.dataset.scheme = 'gruvbox';
root.dataset.theme = 'light';
const bg = getComputedStyle(document.body).backgroundColor;
const boxes = [...document.querySelectorAll('input[type="search"], input[type="text"], textarea')];
return {
  bg,
  count: boxes.length,
  odd: boxes.filter(one => getComputedStyle(one).backgroundColor !== bg)
    .map(one => one.id || one.name || one.type),
};
"""


def test_a_scheme_reaches_the_boxes_people_type_into(tmp_path: Path):
    """A search box is a `<input type=search>` with no background of its own, so
    it is drawn in the browser's Field colour — white on every light
    `color-scheme`, whatever the page around it is painted.

    jcanton, 2026-08-20, having switched schemes: "the search boxes backgrounds
    are still white/black". Buttons and selects had been given the app's colours
    when the controls were made consistent; the boxes had not, because nothing in
    the default palette made them look wrong.
    """
    page = render_table(
        build_index(*_seed(), date(2026, 8, 17)), ROUTES, base_commit=HEAD, may_write=True
    )
    got = measured_in(
        chrome(), page, tmp_path / "boxes.html", 1400, _BOXES, height=900, patience=1500
    )

    assert got["count"], "no typing boxes on the page at all"
    assert got["bg"] == "rgb(251, 241, 199)", f"the scheme did not apply: {got['bg']}"
    assert got["odd"] == [], f"drawn in the browser's colours, not the page's: {got['odd']}"


_CANVAS = """
const fills = {};
cy.nodes().filter(n => n.isChildless()).forEach(n => {
  fills[n.data('status')] = n.style('background-color');
});
return {fills, token: token('--st-done'), edge: cy.edges()[0].style('line-color')};
"""


def test_the_drawing_gets_colours_it_can_actually_read(tmp_path: Path):
    """cytoscape is handed strings, and a custom property's computed value is the
    token stream it was written as — so a scheme's `--st-done` arrives as
    `color-mix(in oklab, #859900 42%, #002b36)`, or as the `oklab(...)` that
    computes to, and cytoscape parses neither.

    It drew every node in its default grey with the borders still correct, which
    is a drawing that looks deliberate. So the tokens the canvas reads go through
    the browser's own conversion first, and what arrives is `rgb(...)`.
    """
    index = build_index(*_seed(), date(2026, 8, 17))
    page = render_graph(index, ROUTES, base_commit=HEAD, may_write=True).replace(
        "<html", '<html data-scheme="solarized" data-theme="dark"', 1
    )
    got = measured_in(
        chrome(), page, tmp_path / "canvas.html", 1500, _CANVAS, height=900, patience=3500
    )

    assert all(re.fullmatch(r"rgb\(\d+,\s*\d+,\s*\d+\)", one) for one in got["fills"].values()), (
        got["fills"]
    )
    assert len(set(got["fills"].values())) == len(got["fills"]), (
        f"the statuses are drawn in {len(set(got['fills'].values()))} colours: {got['fills']}"
    )
    assert re.fullmatch(r"rgb\(\d+,\s*\d+,\s*\d+\)", got["edge"]), got["edge"]
