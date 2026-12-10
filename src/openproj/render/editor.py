"""The two editing surfaces — Ace and the plain textarea — and the co-editing script."""

from __future__ import annotations

import json

from markupsafe import Markup

# The inline markdown both editor scripts have to read alike, as JavaScript regex
# sources: the Ace mode colours these runs, and the selection menu refuses a
# selection that cuts one (`_SELECTION_JS`), because wrapping it in a link would
# break what the renderer draws there. One copy, handed to both, because the two
# had already drifted — the bare address stopped at `[` in one and ran through it
# in the other.
#
# `url` is a bare address, an autolink and an `org/repo#12`, which the renderer
# links too. `link` and `reference` carry the groups the Ace mode tokenises; a
# caller that wants the whole run reads the match.
_MD_INLINE = {
    "code": r"``(?:[^`]|`(?!`))+``|`[^`]+`",
    "link": r"(!?\[)([^\]]*)(\]\()([^)]*)(\))",
    "reference": r"(!?\[)([^\]]*)(\]\[)([^\]]*)(\])",
    "url": r"<https?:\/\/[^>\s]+>|https?:\/\/[^\s<>()\]]+|\b[\w.-]+\/[\w.-]+#\d+\b",
    "fence": r"^\s*(?:```+|~~~+)",
}

# --- the second editor's adapter, and where it is NOT ------------------------
#
# Out of `_COMBOBOX` and into its own block, on a measurement: `_COMBOBOX` is
# emitted on the table, the create form, the record page and the cycle page
# (grep `combobox=_combobox_html`) — and the table and the cycle page have no
# body editor at all. Leaving this beside `textareaSurface` cost 12,978 B on
# every one of those pages including those two, for an adapter that can only be
# reached where 594 KB of library is also in the page. It goes out with the
# library or it does not go out.
#
# Inlined AFTER `ace.js`, so `ace.require` is there when it parses, and BEFORE
# the page script that calls `bodySurface`.
_ACE_SURFACE = Markup(r"""
<style>
/* Ace's own look, re-expressed in this page's tokens.
   `ace.js` carries 27 hex colours and 53 `rgb()` literals and injects them at
   runtime through `importCssString`, so the second editor arrives wearing a 2010
   TextMate theme on a page with a dark mode. **No new colour value is defined
   here**, and that is deliberate: every declaration below resolves a token that
   already exists in all three of the blocks this repository requires — bare
   `:root`, `:root[data-theme="dark"]` and the guarded `prefers-color-scheme`
   media query — so there is nothing that could be right in one block and wrong
   in another, which is the failure that rule exists to prevent.
   Ace's rules are `.ace-tm .ace_gutter` and the like, (0,2,0); these are the
   same or heavier, and they are inlined in the page while Ace's are injected
   into the head at construction — later in the document either way. */
/* The same box as `textarea.field`, because it is the same box: 3px, the app's
   corner, and not the 4px this was written with — the writing surface and the
   fifteen fields beside it are read together, and one of them rounder than the
   rest is the drift the shell's rule exists to stop. */
.acebox { position: relative; width: 100%; height: 100%; min-height: 0;
          box-sizing: border-box;
          border: 1px solid var(--line-strong); border-radius: 3px; }
.ace_editor { font-family: var(--font-mono); font-size: 13px; line-height: 1.55;
              border-radius: 3px; }
.ace-tm, .ace-tm .ace_scroller { background: var(--surface); color: var(--fg); }
.ace-tm .ace_gutter { background: var(--surface-2); color: var(--muted);
                      border-right: 1px solid var(--line); }
.ace-tm .ace_gutter-active-line { background: var(--surface); }
.ace-tm .ace_cursor { color: var(--fg); }
.ace-tm .ace_marker-layer .ace_selection { background: var(--band); }
.ace-tm .ace_marker-layer .ace_active-line { background: var(--surface-2); }
/* Where everybody else in the room is, drawn in Ace's own marker layer.
   `position` comes from the class because it has to: the layer writes each
   marker's whole `cssText` — height, top, left, right, and whatever this page
   appends — so a `position` written there would be replaced on the next frame,
   which is exactly why Ace's own selection rule supplies it here too.
   The login rides in on a custom property rather than in a child element, and
   that is not a flourish. The layer RECYCLES its divs between markers frame to
   frame and never clears their text, so a name written as a child node would
   sooner or later be drawn inside somebody's selection, with no code left that
   knows it is there. A custom property cannot outlive the recycling: `cssText`
   is replaced wholesale, so the div loses the name in the same instruction that
   takes it away from this feature. */
.ace-tm .ace_marker-layer .op-seat { position: absolute; }
.ace-tm .ace_marker-layer .op-seat-sel { position: absolute; }
.ace-tm .ace_marker-layer .op-seat::after {
  content: var(--seat-name, ""); background: var(--seat-ink, transparent);
  position: absolute; right: .25rem; top: 0; white-space: pre;
  font-size: 10px; line-height: 1.4; padding: 0 .3rem; border-radius: 3px;
  color: var(--bg); font-family: var(--font-sans); }
.ace-tm .ace_indent-guide { background: none; border-right: 1px solid var(--line); }
/* The keyboard ring, and the reason it needs a rule of its own. Ace's real input
   is a 2.5x1 CSS px `<textarea>` with `opacity: 0` parked at the caret, so the
   shell's floor — `:where(a, button, input, select, textarea, summary,
   [tabindex]) :focus-visible { outline: 2px solid var(--focus) }` — draws a
   two-pixel ring around a two-pixel box in the middle of the document. The ring
   belongs on the thing a person can see, which is the editor. */
.ace_text-input:focus, .ace_text-input:focus-visible { outline: none; }
.acebox:focus-within { outline: 2px solid var(--focus); outline-offset: 2px; }
/* The document's own colours — `markdownMode` below says which role each token
   is and why. Every value is a `--code-*` role or `--muted`, so a scheme recolours
   the editor exactly as it recolours the preview's code, and the app's own palette
   answers in all three of its blocks.
   Ace's TextMate theme colours these same classes in hex, injected into the head;
   each rule here repeats its selector's compound (`.ace_constant.ace_language` is
   (0,3,0), not (0,2,0)) and sits later in the document, so it wins the tie rather
   than a heavier rule by accident. */
.ace-tm .ace_heading { color: var(--code-function); font-weight: 600; }
.ace-tm .ace_list, .ace-tm .ace_md-link-text { color: var(--code-name); }
.ace-tm .ace_md-url { color: var(--code-number); }
.ace-tm .ace_md-link, .ace-tm .ace_md-pipe, .ace-tm .ace_md-rule,
.ace-tm .ace_md-fence { color: var(--muted); }
.ace-tm .ace_md-bold { color: var(--code-type); font-weight: 600; }
.ace-tm .ace_md-italic { color: var(--code-keyword); font-style: italic; }
.ace-tm .ace_md-strike { color: var(--muted); text-decoration: line-through; }
.ace-tm .ace_md-code { color: var(--code-string); }
.ace-tm .ace_md-math, .ace-tm .ace_md-quote { color: var(--code-escape); }
.ace-tm .ace_md-comment, .ace-tm .ace_comment,
.ace-tm .ace_comment.ace_doc { color: var(--code-comment); font-style: italic; }
/* Inside a fence: the roles the preview's Pygments spans take (`_CODE_COLOURS` in
   `styles.py`), so a line reads the same colour in both panes of the split. */
.ace-tm .ace_keyword, .ace-tm .ace_storage,
.ace-tm .ace_constant.ace_language { color: var(--code-keyword); }
.ace-tm .ace_keyword.ace_operator { color: var(--code-operator); }
.ace-tm .ace_string { color: var(--code-string); }
.ace-tm .ace_string.ace_regex,
.ace-tm .ace_constant.ace_character.ace_escape { color: var(--code-escape); }
.ace-tm .ace_constant, .ace-tm .ace_constant.ace_numeric, .ace-tm .ace_constant.ace_other,
.ace-tm .ace_constant.ace_buildin, .ace-tm .ace_constant.ace_library,
.ace-tm .ace_support.ace_constant { color: var(--code-number); }
.ace-tm .ace_support.ace_function, .ace-tm .ace_entity.ace_name.ace_function,
.ace-tm .ace_variable.ace_language { color: var(--code-function); }
.ace-tm .ace_support.ace_type, .ace-tm .ace_support.ace_class { color: var(--code-type); }
.ace-tm .ace_variable, .ace-tm .ace_meta.ace_tag { color: var(--code-name); }
.ace-tm .ace_invalid { background: none; color: var(--code-error); }
/* The split view needs no rule of its own any more: `height: 100%` above is the
   room the column has in every view, and the rendered pane beside it takes the
   same 100% of the same box. The pair cannot drift because neither carries a
   number. */
</style>
<script>
// --- the document's own colours --------------------------------------------
//
// jcanton, 2026-09-24, beside a screenshot of the same record in LazyVim: "the
// colours for syntax highlighting could be better ... can we do a little more on
// openproj? (or ideally achieve the same)". The editor pane had no mode at all,
// so a shaping document was one colour from its first heading to its last fence.
//
// **Our rules for the markdown, Ace's for the fences.** `mode-markdown.js` is
// still refused, for the reasons `static/VENDOR.md` gives; a markdown tokenizer is
// a list of regular expressions, and this one is the list. What a list here
// cannot be is Python, so the three languages the plan's fences are written in
// come from Ace's own modes, embedded between an opening fence that names them
// and the closing fence that ends it.
//
// **Every colour is the scheme's, by base16's own styling guide**: headings are
// base0D, list markers and link text base08, a link's address base09, bold
// base0A, italic base0E, code base0B, quotes base0C — each through the `--code-*`
// role that already wears that hue, so no scheme is asked for a value it does not
// have. What LazyVim does with a colourscheme, the picker does here.
//
// **And Python the way the preview draws it**: a keyword argument, a CapWords
// type, an ALL_CAPS constant and a call, by the same four patterns
// `_PythonShapes` in `render/markdown.py` applies to the preview's Pygments
// stream — tree-sitter's own Python query uses the first three, because the
// language itself does not say. The two panes of the split read the same colour
// for the same word.
//
// Built once per page: a mode is a tokenizer and every session may share it.
const MARKDOWN_INLINE = """ + json.dumps(_MD_INLINE) + r""";
let MARKDOWN_MODE = null;
function markdownMode() {
  if (MARKDOWN_MODE) return MARKDOWN_MODE;
  const oop = ace.require('ace/lib/oop');
  const TextRules = ace.require('ace/mode/text_highlight_rules').TextHighlightRules;
  const TextMode = ace.require('ace/mode/text').Mode;
  const src = pattern => pattern.source;
  const FENCE = MARKDOWN_INLINE.fence + '\\s*';
  const CLOSE = MARKDOWN_INLINE.fence + '\\s*$';
  // An info string's first word, the names people write for each; a language
  // whose file is not on the page stays code-coloured rather than breaking the
  // mode, which is a fence and not a tokenizer pointing at a state that is not
  // there.
  const EMBEDDED = [
    {prefix: 'py-', words: 'python3?|py', module: 'ace/mode/python_highlight_rules',
     rules: 'PythonHighlightRules'},
    {prefix: 'sh-', words: 'bash|sh|shell|zsh|console', module: 'ace/mode/sh_highlight_rules',
     rules: 'ShHighlightRules'},
    {prefix: 'yaml-', words: 'ya?ml', module: 'ace/mode/yaml_highlight_rules',
     rules: 'YamlHighlightRules'},
  ].filter(one => {
    const found = ace.require(one.module);
    return !!(found && found[one.rules]) && (one.Rules = found[one.rules]);
  });

  function shapesOfPython(state) {
    const words = (state.find(rule => typeof rule.token === 'function') || {}).token;
    if (!words) return [];
    // A shape only where Python's own rules call it a plain identifier: `None(`
    // is not a call and `True` is not a type.
    const unless = shape => value => (words(value) === 'identifier' ? shape : words(value));
    return [
      {token: 'variable.parameter', regex: src(/(?<=[(,]\s*)[A-Za-z_]\w*(?=\s*=(?!=))/)},
      {token: ['punctuation', 'support.type'], regex: src(/(\.)([A-Z]\w*[a-z]\w*)\b/)},
      {token: ['punctuation', 'entity.name.function'], regex: src(/(\.)([A-Za-z_]\w*)(?=\s*\()/)},
      {token: ['punctuation', 'constant.other'], regex: src(/(\.)([A-Z][A-Z0-9_]*)\b/)},
      // Ace draws EVERY attribute as a function, `ta.wpfloat` included; an
      // attribute is a name, and ink, as Pygments has it.
      {token: ['punctuation', 'identifier'], regex: src(/(\.)([A-Za-z_]\w*)/)},
      {token: unless('support.type'), regex: src(/[A-Z]\w*[a-z]\w*\b/)},
      {token: unless('constant.other'), regex: src(/[A-Z][A-Z0-9_]*\b/)},
      {token: unless('entity.name.function'), regex: src(/[A-Za-z_]\w*(?=\s*\()/)},
    ];
  }

  function Rules() {
    const inline = [
      // An escaped character is itself: `\*` opens no emphasis.
      {token: 'text', regex: src(/\\./)},
      {token: 'md-code', regex: MARKDOWN_INLINE.code},
      {token: 'md-math', regex: [
        src(/\$\$.+?\$\$/), src(/\$(?=[^\s$])[^$]*?[^\s$]\$(?!\d)/), src(/\$[^\s$]\$(?!\d)/),
      ].join('|')},
      {token: 'md-comment', regex: src(/<!--.*?-->/)},
      {token: 'md-comment', regex: src(/<!--/), next: 'comment'},
      {token: ['md-link', 'md-link-text', 'md-link', 'md-url', 'md-link'],
       regex: MARKDOWN_INLINE.link},
      {token: ['md-link', 'md-link-text', 'md-link', 'md-link', 'md-link'],
       regex: MARKDOWN_INLINE.reference},
      // A bare address, an autolink, and `org/repo#12`, which the renderer links.
      {token: 'md-url', regex: MARKDOWN_INLINE.url},
      {token: 'md-bold', regex: [
        src(/\*\*(?=\S)(?:[^*]|\*(?!\*))+?\*\*/), src(/(?<!\w)__(?=\S).+?__(?!\w)/),
      ].join('|')},
      // Underscores only at word edges, or every `default_task_effort` in a
      // plan would open an emphasis.
      {token: 'md-italic', regex: [
        src(/\*(?=[^\s*])[^*]*?[^\s*]\*/), src(/\*[^\s*]\*/),
        src(/(?<!\w)_(?=[^\s_])[^_]*?[^\s_]_(?!\w)/), src(/(?<!\w)_[^\s_]_(?!\w)/),
      ].join('|')},
      {token: 'md-strike', regex: src(/~~(?=\S).+?~~/)},
      {token: 'md-pipe', regex: src(/\|/)},
    ];
    this.$rules = {
      start: [
        ...EMBEDDED.map(one => ({token: 'md-fence', regex: FENCE + '(?:' + one.words + ')\\b.*$',
                                 next: one.prefix + 'start'})),
        {token: 'md-fence', regex: FENCE + '.*$', next: 'fence'},
        {token: 'md-math', regex: src(/^\s*\$\$\s*$/), next: 'math'},
        {token: 'heading', regex: src(/^#{1,6}(?=\s|$).*$/)},
        {token: 'md-quote', regex: src(/^\s*>.*$/)},
        {token: 'md-pipe', regex: src(/^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?\s*$/)},
        {token: 'md-rule', regex: src(/^\s*(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,})$/)},
        {token: ['text', 'list', 'text', 'list'],
         regex: src(/^(\s*)([-*+]|\d{1,9}[.)])(\s+)(\[[ xX]\])(?=\s|$)/)},
        {token: ['text', 'list'], regex: src(/^(\s*)([-*+]|\d{1,9}[.)])(?=\s|$)/)},
        ...inline,
      ],
      fence: [{token: 'md-fence', regex: CLOSE, next: 'start'}, {token: 'md-code', regex: '.+'}],
      math: [{token: 'md-math', regex: src(/^\s*\$\$\s*$/), next: 'start'},
             {token: 'md-math', regex: '.+'}],
      comment: [{token: 'md-comment', regex: src(/.*?-->/), next: 'start'},
                {token: 'md-comment', regex: '.+'}],
    };
    // The closing fence is put ahead of every rule of the language inside it, so
    // a string or a comment Python has left open cannot swallow the fence.
    for (const one of EMBEDDED) {
      this.embedRules(one.Rules, one.prefix, [{token: 'md-fence', regex: CLOSE, next: 'start'}]);
    }
    const python = this.$rules['py-start'];
    if (python) python.splice(1, 0, ...shapesOfPython(python));
    this.normalizeRules();
  }
  oop.inherits(Rules, TextRules);

  function Mode() { TextMode.call(this); this.HighlightRules = Rules; }
  oop.inherits(Mode, TextMode);
  Mode.prototype.$id = 'openproj/markdown';
  MARKDOWN_MODE = new Mode();
  return MARKDOWN_MODE;
}

// --- Ace, as the same surface ----------------------------------------------
//
// The second editor, and the only ask a textarea cannot have: ask 6, a vim
// keymap. `static/VENDOR.md` records the search and the price — 594,306 B for
// `ace.js` and `keybinding-vim.js`, the markdown mode deliberately dropped — and
// records that this is a HUMAN OVERRIDE of a written rule rather than evidence
// that the rule was wrong. Nobody has been measurably slowed down by the
// textarea, which was the condition written down for revisiting; somebody asked
// for vim, which is a different and legitimate reason.
//
// **j and k walk the screen, not the file.** jcanton, 2026-09-16: "can we also
// change the default behaviour of vim keys in the editor and have j/k send
// gj/gk?"
//
// Every document on this page is prose in a soft-wrapped box, so one line of the
// file is routinely six lines on the screen, and vim's `j` steps over all six at
// once. `gj` and `gk` are the display-line moves, and on wrapped prose they are
// what everybody actually means — which is why the mapping is in so many vimrcs.
// The file-line moves are not taken away: they are where they always are, on
// `gj`/`gk`, because `map` swaps the pair rather than rewriting one side.
//
// Normal and visual, and not operator-pending: `d j` deleting to the next SCREEN
// line would delete half a paragraph and leave a sentence cut mid-wrap, which is
// not what anybody means by `dj` even having asked for this. Vim's own advice on
// the mapping says the same, and it is the reason this is two lines and not one.
//
// `ace.require` and not a fetch: the vim module is the second vendored file and
// is already defined in this page. Guarded because a page that never loads it —
// and a re-vendoring that moves the export — must cost a keymap, not a script.
function vimWalksTheScreen() {
  const vim = ace.require('ace/keyboard/vim');
  const Vim = vim && vim.CodeMirror && vim.CodeMirror.Vim;
  if (!Vim || !Vim.map) return;
  for (const mode of ['normal', 'visual']) {
    Vim.map('j', 'gj', mode);
    Vim.map('k', 'gk', mode);
  }
}

// **`y` puts the text on the system clipboard as well as in vim's register.**
// jcanton, 2026-09-16: "in the editor with vim keys yanking with `y` doesn't copy
// to the system's clipboard, can this be done?"
//
// Vim's registers are vim's own: `y` fills the unnamed register, `p` reads it,
// and neither has ever had anything to do with the clipboard the rest of the
// machine shares. That is correct inside one editor and wrong the moment the
// thing you wanted the text FOR is a commit message, a chat window or the
// terminal next to this tab.
//
// Hooked at the register controller rather than by mapping `y` to `"*y`: every
// yank goes through `pushText`, including the ones inside `c`, `s` and a visual
// selection, so there is one place to hook and no list of key sequences to keep
// complete. `operator === 'yank'` and not every push, because `d` and `x` come
// through here too and a clipboard that changes every time somebody deletes a
// character is a clipboard nobody can hold something in.
//
// `writeText` needs a secure context and the document focused. A keystroke is a
// user gesture and this app is served over https (or localhost, which counts),
// so it resolves in the app; over `file://` it rejects, which is why the failure
// is swallowed. Vim's own register is filled either way — this is additive, and
// a rejected clipboard write must not cost somebody their yank.
function vimYanksToTheClipboard() {
  const vim = ace.require('ace/keyboard/vim');
  const Vim = vim && vim.CodeMirror && vim.CodeMirror.Vim;
  const registers = Vim && Vim.getRegisterController && Vim.getRegisterController();
  if (!registers) return;
  // **The PROTOTYPE and not the instance this call happens to be handed.** Vim
  // builds its global state lazily and rebuilds it, so the controller wrapped
  // when the keymap went on is not always the one a keystroke later reaches:
  // wrapped on the instance, `yy` filled the unnamed register with `alpha\n` and
  // the wrapper never ran once. Measured — the register had the text and the
  // recorder was empty, which is the shape of a hook on the wrong object.
  // Every controller shares this prototype, so there is one place to wrap and no
  // lifetime to track.
  const shared = Object.getPrototypeOf(registers);
  if (!shared || !shared.pushText || shared.openprojClipboard) return;
  shared.openprojClipboard = true;
  const pushed = shared.pushText;
  shared.pushText = function (name, operator, text, linewise, blockwise) {
    pushed.call(this, name, operator, text, linewise, blockwise);
    if (operator === 'yank' && text && navigator.clipboard) {
      navigator.clipboard.writeText(text).catch(() => {});
    }
  };
}

// **`:w` presses Save.** jcanton, 2026-09-18: "can we have :w in the editor on
// vim keys work as a [save] click?".
//
// Ace ships the command already and it does nothing: `defineEx("write", "w",
// ...)` in `keybinding-vim.js` logs ":write is not implemented" to a console
// nobody has open. So somebody who types `:w` out of thirty years of habit gets
// silence and an unsaved document, which is the worst of the three things that
// could happen — worse than no command at all, because the muscle memory reports
// success.
//
// Defined over Ace's, rather than mapped: `defineEx` replaces by name, so `:w`,
// `:wr`, `:writ` and `:write` all arrive here, which is what vim does and what a
// mapping of the two letters would not.
//
// **The BUTTON and not the save function**, and that is the whole shape of this.
// `#save` is the one name every page with an editor on it agrees about — the
// record page, the create form and the slide editor each build their own saver
// and hang it off that id — so pressing it is the one gesture that means "save
// this" on all three, and a `:w` that called one page's function would be a
// command that works on one page. Its disabled state is that page's answer to
// "is there anything to save", already computed, and the guards below read it
// rather than asking again.
//
// Said out loud in both refusals, because the alternative is the silence this
// was written to remove. `announce` is the shell's live region.
function vimWritesThroughSave() {
  const vim = ace.require('ace/keyboard/vim');
  const Vim = vim && vim.CodeMirror && vim.CodeMirror.Vim;
  if (!Vim || !Vim.defineEx) return;
  Vim.defineEx('write', 'w', () => {
    const save = document.getElementById('save');
    // A page with an editor and no Save is the room's own document being written
    // by somebody else's socket, and a static export has no button at all.
    if (!save || save.hidden) { announce('there is no Save on this page'); return; }
    if (save.disabled) { announce('nothing to save'); return; }
    save.click();
  });
}

// Everything this page changes about vim, in one call, because there are two
// ways into vim and each had its own list: the keymap a page is built with, and
// the one chosen in the status bar while it is open. The second list had two of
// the three, so choosing vim in the bar gave `j`, `k` and the clipboard and left
// `:w` logging "not implemented" to nobody until the next reload.
function vimAsHere() {
  vimWalksTheScreen();
  vimYanksToTheClipboard();
  vimWritesThroughSave();
}

// Everything between this banner and the one that closes it is the only code on
// these pages that knows the document may be being written in Ace. It builds the
// same ten members `textareaSurface` does, so `applyMark`, `indentLines`,
// `attachStatus`, `attachUploads`, the draft writer, the room and the toolbar
// reach it without knowing which one they got.
//
// **The textarea stays in the page and stays in the form**, hidden. `ace.edit`
// on the box itself REMOVES it from the DOM and from the form — measured — and
// every test in `tests/test_seats.py` and every page-mode shim test selects
// `textarea[name=body]` and would have gone on passing against a surface nothing
// reads. It is stale here and nothing reads it: the one place that could,
// `SURFACE.text()`, is this object.
// `seeded` is handed in rather than read off the box, and that is the one-place
// rule holding: `textareaSurface` is still the only code that knows a
// `<textarea>` has a `.value`, and this surface is given the document by it.
// A login, off a socket, put inside a CSS string. Two characters can end that
// string — a backslash and the quote — and a newline ends the declaration around
// it; everything else is inert between quotes. They are ESCAPED rather than
// stripped, because the name somebody chose is the name that should be drawn.
//
// This is the same question `_image`'s allowlist and the `BARS_JSON` title
// answer in their own contexts, and `AGENTS.md` records what happens when a
// value is allowed to equal the mechanism carrying it. Here the mechanism is one
// inline `style`, so the worst a hole would buy is a declaration on one div
// rather than a handler — which is a reason to write the escape, not a reason to
// skip it.
function cssString(text) {
  return String(text).replace(/[\\'\n\r\f]/g, character =>
    character === '\\' ? '\\\\' : character === "'" ? "\\'" : '\\A ');
}


function aceSurface(area, seeded) {
  const Range = ace.require('ace/range').Range;
  // Ace lays out an absolutely-positioned renderer inside a box it is given, so
  // it needs a box of its own rather than the textarea's place in the flow.
  // Inside `.bodywrap`, so the width, the split view's column and the seat
  // layer's containing block are all the ones the textarea had.
  const host = document.createElement('div');
  host.className = 'acebox field';
  area.after(host);
  area.hidden = true;
  const editor = ace.edit(host);
  const session = editor.session;
  const document_ = session.doc;

  // **One line ending, pinned.** Ace's `Document` autodetects a newline
  // sequence and `getValue()` then rejoins EVERY line with it, while a
  // `<textarea>` normalises CRLF to LF unconditionally in both directions — so
  // the two surfaces this application now ships normalise in OPPOSITE
  // directions, and `"a\nb\rc\nd"` is the case no length or index check can
  // see: same length, different bytes.
  //
  // **This is the second of two places, and the first one is the room.**
  // `coedit.one_newline` normalises where text ENTERS the room, so a surface
  // opening on it never sees a carriage return — that is what stops the two
  // rewriting each other's endings once a keystroke, and deleting this line
  // alone does not reintroduce it. What this line answers is the OTHER door:
  // `Document.insert` re-detects when the document is one line
  // (`getLength() <= 1 && this.$detectNewLine(t)`), so pasting Windows text into
  // a new record would set `$autoNewLine` and rejoin the whole document with
  // CRLF. `test_the_second_surface_holds_one_line_ending_whatever_is_pasted_
  // into_it` is that case and it fails without this.
  document_.setNewLineMode('unix');

  // The document's colours — see `markdownMode`. A mode OBJECT and not a name:
  // `setMode('ace/mode/…')` with a string is `config.loadModule`, which is the
  // network path this page refuses, and a mode handed over as an object is used
  // as it is. Its `createWorker` is `TextMode`'s, which returns null.
  session.setMode(markdownMode());

  // Seeded once, on construction, and this is the ONE `setValue` in the file.
  // It is not a binding operation: nothing observes this document yet and the
  // room has not been joined. `-1` puts the caret at the top. Every write after
  // this one goes through `splice`, and
  // `test_the_second_surface_never_sets_or_replaces_the_whole_document` holds it
  // to that by reading the shipped page.
  editor.setValue(seeded, -1);
  // **The seed is not an edit and does not go on the undo stack.** The comment
  // here used to say `-1` reset Ace's history. It does not: `editor.setValue` is
  // `session.doc.setValue`, an ordinary insert to the manager, while it is
  // `session.setValue` that calls `reset()`. Measured in Chrome the moment the
  // toolbar gained a button that reaches this stack from outside Ace's own key
  // handling — one press of undo on a freshly opened document took it from 119
  // characters to 0, which in a room goes out as an update frame and is
  // committed. There is nothing behind the seed to give anybody back.
  session.getUndoManager().reset();
  // And having seeded it, SAY if that changed anything, rather than silently
  // rewriting somebody's file the moment they opened it in the other editor.
  // Nothing should reach here — the room and `parse_text` both hand over LF —
  // and a branch that decides not to act in silence has shipped here three
  // times, so the one that decides it DID act says so.
  if (session.getValue() !== seeded) {
    announce('This document contains line endings the editor cannot hold, and they '
             + 'have been made ordinary newlines. Saving writes the change.');
  }

  // Ace's own affordances, set from the same preferences the textarea's are.
  editor.setOptions({
    // Ask 5, which Ace answers itself: soft tabs at the remembered width. The
    // page's own `indentLines` does not run here, and the reason is Ace's rather
    // than this page's — its `stopEvent` does `stopPropagation` as well as
    // `preventDefault`, so Tab never reaches the keydown listener `attachEditing`
    // put on this box. Measured, with a listener beside it.
    useSoftTabs: true,
    // **Two ambient globals, with defaults, and this is a seam being stated
    // rather than a convenience.** `INDENT` and `KEYMAPS` are declared by the
    // editor-preferences block in `controls.py`, which the record page inlines
    // and this surface simply assumed was on the page with it. It was, for as
    // long as the record page was the only page that mounted a surface — and
    // the moment the slide editor mounted one, `aceSurface` threw
    // `ReferenceError: INDENT is not defined` on its second line. The call sits
    // behind a `window.aceSurface &&` guard, so the box silently stayed a
    // `<textarea>` and the whole page script died with it.
    //
    // The defaults are what the preferences default to, so a page that supplies
    // the block behaves exactly as it did and a page that does not still gets an
    // editor. `typeof` and not `?? `: on the record page these are `let`
    // bindings in this same lexical scope, and a bare read before they are
    // initialised is a TDZ throw rather than `undefined`.
    tabSize: (typeof INDENT === 'string' ? INDENT : '  ').length,
    wrap: true,
    // **The last line can be scrolled to the top of the box, and this is the
    // whole of what a full-height editor needed.** Ace stops the scroll with the
    // last line against the FOOT of the scroller, so once a document is longer
    // than the window every newly typed line is written along the bottom edge of
    // the screen — the page does not scroll, the editor is the page, and there
    // is nowhere else for the caret to be.
    //
    // `1` is a MULTIPLE of the box's own height, not a pixel count:
    // `(scrollerHeight - lineHeight) * $scrollPastEnd` is the renderer's own
    // arithmetic, so one is "a screenful less a line" and the caret can reach
    // the top row at any window size with nothing recomputed on resize — which
    // matters here, where `openproj:room` changes that height on every one.
    //
    // The space below the document is not document. Ace's gutter is drawn from
    // the rows that exist, so it numbers none of it, and `getValue()` does not
    // grow by a character; this is the viewport being allowed further down, not
    // lines being added under the text.
    //
    // `$maxLines` is what would disable it — the renderer reads
    // `!this.$maxLines && this.$scrollPastEnd` — and this surface never sets it.
    scrollPastEnd: 1,
    showPrintMargin: false,
    // The default is a `<textarea>` 2.5x1 CSS px at the caret with opacity 0,
    // and Ace rewrites its `aria-label` — so the box that used to say "Shaping
    // document" to a screen reader says whatever Ace last put there.
    placeholder: '',
  });
  editor.renderer.setScrollMargin(0, 0);
  // The third and last ambient read — see the note on `tabSize` above for what
  // these are and why they are defaulted. `EDITOR` is the preferences object
  // `controls.py` builds; a page without that block has no stored keymap, which
  // is the same thing as the default one.
  //
  // Enumerated by parsing this file rather than by grepping it: a first pass
  // counted the WORD "EDITOR" in the prose above and concluded it was a comment,
  // which is how `INDENT` was fixed and this was not, and cost a second round of
  // exactly the same failure. Comments stripped, then identifiers — ask the
  // question in the medium where the answer lives.
  // `{keymap: 'default'}` and not `{}`: the guard asks whether the keymap is
  // something other than the default, and `{}.keymap` is `undefined`, which is
  // not `'default'` — so the empty object sent a page with no preferences INTO
  // the branch and threw on the very next line. The stand-in has to be the
  // default itself, not the absence of one. Measured in Chrome; the first
  // version of this line shipped the same ReferenceError it was written to fix.
  const KEPT = typeof EDITOR === 'undefined' ? {keymap: 'default'} : EDITOR;
  if (KEPT.keymap !== 'default') {
    editor.setKeyboardHandler(KEPT.keymap === 'vim' ? 'ace/keyboard/vim' : null);
    if (KEPT.keymap === 'vim') vimAsHere();
  }

  // **Ace measures its container when it is told to and never on its own.**
  // It is the same fact about cytoscape that `openproj:room` was added for, and
  // this is the second box to need it: the editor's height is the room the
  // record page has since that page stopped scrolling, so every window resize
  // changes it, and an Ace that was not told goes on drawing the number of lines
  // it had when the session opened — text under the status strip, a caret that
  // scrolls to a place the gutter disagrees about.
  //
  // `openproj:room` and not `resize`: the room is what actually sizes this box,
  // it is already computed, and it settles a frame or two after the resize a
  // listener here would hear. One event, one source of the number.
  addEventListener('openproj:room', () => editor.resize());
  // And its width, which the comments panel, the join and the width grip all
  // change and announce as `openproj:editing`. Ace's own ResizeObserver would
  // see it too, 50ms later, and for those 50ms the split view drew the preview
  // levelled against the new width beside an editor still wrapped at the old
  // one: measured, the heading under the caret 1,680px off. A resize at an
  // unchanged size changes nothing and signals nothing.
  //
  // **Only once Ace has measured itself.** The wrap column is the box's width
  // over a character's, and the session opening is also `openproj:editing`: a
  // resize then, before the font was measured, divided by zero, wrapped at
  // infinity, and nothing re-measured a box whose width had not changed. A
  // paragraph stayed one screen line (`test_j_and_k_walk_the_screen_line_under_vim`).
  addEventListener('openproj:editing', () => {
    const renderer = editor.renderer;
    if (renderer.characterWidth > 0 && renderer.$size.scrollerWidth > 0) editor.resize();
  });
  editor.textInput.getElement().setAttribute('aria-label', area.getAttribute('aria-label') || '');

  // **The five default commands that fetch a module over the network, removed.**
  // Ace's command table calls `config.loadModule`, which is
  // `createElement('script'); i.src = e; head.appendChild(i)` — measured under
  // this exact CSP: Cmd-F gives `defaultPrevented=true`, one injected
  // `ext-searchbox.js`, a `script-src-elem` violation, no searchbox in the DOM
  // and an EMPTY `window.error`. Ace takes Cmd-F away from the browser and gives
  // back nothing, in silence. Removing them hands the key back to Chrome, whose
  // own find works on this document and on the rendered pane beside it.
  //
  // This is application code and not upstream behaviour: the bytes are verbatim,
  // the behaviour deliberately is not, and `design/EDITOR.md` says why in-editor
  // find is not being bought.
  for (const name of ['find', 'replace', 'showSettingsMenu',
                      'goToNextError', 'goToPreviousError']) {
    editor.commands.removeCommand(name);
  }
  // Three more, because they took keys the toolbar's tooltips name: ⌘⇧E is
  // `replaymacro`, ⌘⇧L `expandtoline`, and Ctrl-K on Windows and Linux is
  // `findnext`, which keeps F3 and Ctrl-G. A key Ace handles never reaches the
  // toolbar's listener, so "Code block  Ctrl+Shift+E" replayed a macro.
  editor.commands.removeCommand('replaymacro');
  editor.commands.removeCommand('expandtoline');
  editor.commands.bindKey({win: 'Ctrl-K', mac: null}, null);

  let applying = false;

  // **Undo must never reach a delta this tab did not make**, and until this line
  // it did. Measured in Chrome against a real room: Ann types, Bob types, Ann
  // presses Ctrl+Z — and what came back out was BOB's sentence, not Ann's. Worse
  // than a wrong window: an undo is an ordinary edit as far as the change handler
  // is concerned, so it went out through `spliced` as an `update` frame and
  // deleted Bob's writing in Bob's window too, and then in the commit. One
  // keystroke of somebody else's, taken back for everybody, by the key people
  // press when they want their OWN last thing back.
  //
  // The cause is not this binding's: Ace's `UndoManager` records every delta the
  // session sees, and a delta applied from the socket is a delta the session
  // sees. `applying` already says which are which, so the manager is told to
  // ignore those and nothing else.
  //
  // The PUBLIC `add`, and not `session.$fromUndo` — which is the flag Ace itself
  // uses at this exact seam and which also works, measured. A private field that
  // a re-vendoring renames leaves this silently doing nothing again; `add`
  // missing throws on the line below, at construction, where somebody reads it.
  //
  // What this is NOT: S4. The `<textarea>` still loses its native undo history
  // on every remote keystroke — `splice` under `apply` assigns `.value` there,
  // which is what wipes it — and there are still no undo and redo buttons. This
  // stops the half that destroys somebody else's writing; `Y.UndoManager` is
  // still owed the half that gives you back your own.
  const history = session.getUndoManager();
  const remember = history.add.bind(history);
  history.add = (delta, merge, forSession) => {
    if (!applying) remember(delta, merge, forSession);
  };

  const heard = {input: [], caret: [], splice: []};
  const fire = (kind, ...args) => { for (const listener of heard[kind]) listener(...args); };

  // --- where everybody else is, in Ace's own layer -------------------------
  //
  // **ONE dynamic marker for the whole room, added once here.** A `who` frame
  // arrives every time anybody in the room moves their caret, so a marker added
  // per frame is a marker leaked per frame; `sitting` is the roster and this
  // reads it. `addDynamicMarker` is the API for exactly that shape — a marker
  // with no range of its own, asked to draw itself.
  //
  // The layer calls `update` on the frames it redraws itself on, which are the
  // frames Ace draws the selection and the active line on. So a scroll, a fold,
  // a rewrap, a window resize and somebody else's keystroke each land the band
  // without one line here subscribing to any of them — and that is the whole
  // reason this surface can draw a band at all. `static/VENDOR.md` holds this
  // feature to "a caret one line off is worse than no caret", and the way that
  // sentence is kept is that the screen row is worked out INSIDE `update`, from
  // the document position, every frame, and never remembered from the last one.
  //
  // What the other surface needs a mirror element for, this one gets from the
  // editor that is already laying the text out.
  //
  // **Each seat is an ANCHOR and not the index it arrived as.** An index is a
  // number about a document that has already changed by the time the next frame
  // paints: this surface repaints on its own frames, which are the frames Ace
  // paints a keystroke on, and those run BEFORE the room's own subscribers do —
  // `spliced` is a microtask away and the roster is corrected there. Measured:
  // three characters typed above somebody walked their band up three rows, one
  // per keystroke, before one line of this page's own code had run.
  //
  // An anchor is moved by `applyDelta` itself, in the same instruction that
  // moves the caret and every fold, so there is no window in which it is stale
  // and nothing here has to subscribe to anything to keep it. It is the reason
  // `splice` uses `Document`'s own `remove` and `insert`, applied to somebody
  // else's caret instead of this tab's.
  //
  // They are detached on the way out. An anchor is a listener on the document,
  // and a roster arrives every time anybody in the room moves.
  let sitting = [];
  session.addDynamicMarker({
    update(html, layer, session_, config) {
      for (const seat of sitting) {
        const at = seat.anchor.getPosition();
        // Clipped on the DOCUMENT row and drawn at the SCREEN one, which is the
        // same pair Ace's own `update` uses on a static marker: `config.firstRow`
        // and `lastRow` count lines of the file, while `$getTop` measures from
        // `firstRowScreen`. Ace renders only what is on screen, and a marker
        // outside that is a div in the layer with no text under it.
        // What they have selected, in their colour and a little stronger than
        // the band, so it reads as text picked out on the line picked out.
        // Clipped to the rows Ace is drawing, then put in screen rows, which is
        // what Ace's own static markers do before drawing a range.
        const end = seat.end.getPosition();
        if (end.row > at.row || end.column > at.column) {
          const range = new Range(at.row, at.column, end.row, end.column)
            .clipRows(config.firstRow, config.lastRow).toScreenRange(session_);
          const ink = `background:hsl(${seat.hue} 70% 60% / .35);`;
          if (range.isEmpty()) {
            // Nothing on screen
          } else if (range.isMultiLine()) {
            layer.drawTextMarker(html, range, 'op-seat-sel', config, ink);
          } else {
            layer.drawSingleLineMarker(html, range, 'op-seat-sel', config, 0, ink);
          }
        }
        if (at.row < config.firstRow || at.row > config.lastRow) continue;
        const row = session_.documentToScreenRow(at.row, at.column);
        layer.drawScreenLineMarker(
          html, new Range(row, 0, row, Infinity), 'op-seat', config,
          `background:hsl(${seat.hue} 70% 60% / .22);`
          + `--seat-ink:hsl(${seat.hue} 70% 60% / .85);`
          + `--seat-name:'${cssString(seat.login)}'`);
      }
    },
  }, false);

  const indexOf = position => document_.positionToIndex(position);
  const positionOf = index => document_.indexToPosition(index);

  // The keyboard handler `keys` adds, held because `setKeymap` has to put it
  // back — see both. Null until something claims a key, which is every page
  // that carries no link list.
  let claimed = null;

  // **Ace's own change deltas, converted at the moment they arrive.** This is
  // the binding, and the whole reason it is not `typed()`'s prefix/suffix walk
  // is written in `design/EDITOR.md`: `session.setValue` and `session.replace` are
  // both remove-then-insert with an EMPTY DOCUMENT between the two events, which
  // no prefix/suffix walk can recover a splice from, and the one measured
  // consequence was a passive tab pushing 97,890 characters up the socket under
  // its own name.
  //
  // A delta arrives AFTER it has been applied, and that is why `start` is
  // converted here and not at flush time: everything before `start` is untouched
  // by the delta, so its index is the same on both sides of it, while everything
  // after it has moved. The length is `lines.join('\n').length` — UTF-16 code
  // units, the same space `Y.Text`, `selectionStart` and `Room.sits` count in.
  const pending = [];
  session.on('change', delta => {
    if (applying) return;
    const at = indexOf(delta.start);
    const run = delta.lines.join('\n');
    pending.push(delta.action === 'insert'
      ? {from: at, to: at, put: run} : {from: at, to: at + run.length, put: ''});
    flush();
  });

  // Batched once per Ace operation, because one gesture is one edit: `:%s/x/y/g`
  // and multi-cursor each fire hundreds of deltas, and measured, one keystroke
  // under multi-cursor deleted 14,789 characters and reinserted 13,345. Sent as
  // one transaction they are one update on the wire; sent one at a time they are
  // hundreds, and `MAX_OUTBOX_BYTES` fills in three.
  //
  // Two ways out of the queue and they drain the same list, so whichever comes
  // first wins and the other finds it empty. `beforeEndOperation` is Ace's own
  // end-of-gesture; the microtask is for a programmatic edit made outside an
  // operation, and it is a MICROtask rather than a timeout because a frame off
  // the socket is a macrotask — a queue still holding this tab's keystrokes when
  // a remote update arrives is a queue `reflect()` would splice away.
  let queued = false;
  function flush() {
    if (queued) return;
    queued = true;
    Promise.resolve().then(drain);
  }
  editor.on('beforeEndOperation', drain);
  function drain() {
    queued = false;
    if (!pending.length) return;
    const runs = pending.splice(0, pending.length);
    fire('splice', runs);
    // ONE `input` for the gesture and not one per delta, and that is the same
    // argument as the transaction above rather than a separate optimisation.
    // `attachStatus`'s refresh splits the whole document to count its lines, the
    // gutter relays out every line, the draft writer serialises the body: a
    // substitution firing them seventy-four times does seventy-four documents'
    // worth of work for one press. The subscribers are all idempotent on the
    // result, which is what makes coalescing them correct rather than merely
    // cheaper.
    fire('input');
    fire('caret');
  }

  // **A caret moves without the document moving, and until this line only the
  // document said so.** `drain` above was the only source of `caret` on this
  // surface, so every subscriber to it heard about an arrow key, a click in the
  // text, `gotoLine` or a fold exactly never. Measured in Chrome on
  // `/detail/…?editor=ace`: `gotoLine(3, 4)` and then one line down left the
  // status bar reading `Line 1, Column 1` — ask 5's whole content — and it
  // corrected itself only at the next keystroke. The other subscriber is
  // `sit()`, so this tab's seat went up the socket once per burst of typing and
  // never on the move between them: everybody else in the room had a band
  // sitting where this person last typed rather than where they are, which is
  // the one thing a band exists to say.
  //
  // `changeCursor` on the selection and not `changeSelection`, which also fires
  // for a range that grew with the caret standing still. `sit()` sends `from`
  // and `attachStatus` reads both ends off `caret()`, so the cursor moving is
  // the event that means what these subscribers ask about.
  //
  // Coalesced onto a microtask for the reason `flush` is, and not as a
  // precaution: `:%s/cycle/bet/g` moves the cursor once per replacement, and
  // `attachStatus`'s refresh splits the whole document to count its lines. The
  // subscribers are idempotent on the position — `sit` compares against what it
  // last sent, `refresh` recomputes — which is what makes coalescing them
  // correct rather than merely cheaper.
  //
  // NOT gated on `applying`, exactly as the textarea's `caret` listeners are
  // not: a remote splice really does move this caret, because `applyDelta`
  // moves Ace's anchors, and a readout that says where it now is is the honest
  // answer.
  let caretQueued = false;
  editor.selection.on('changeCursor', () => {
    if (caretQueued) return;
    caretQueued = true;
    Promise.resolve().then(() => { caretQueued = false; fire('caret'); });
  });

  return {
    // The Ace container, for the questions that are about a box: class names,
    // `closest`, and the events the members below do not cover — keydown, paste
    // and drop, which bubble here from Ace's own hidden input.
    el: host,
    editor,

    text: () => session.getValue(),

    caret() {
      const range = editor.selection.getRange();
      return {from: indexOf(range.start), to: indexOf(range.end)};
    },

    setCaret(from, to) {
      editor.selection.setRange(
        Range.fromPoints(positionOf(from), positionOf(to === undefined ? from : to)));
      if (!applying) editor.renderer.scrollCursorIntoView();
      // **And the box follows it.** Ace scrolls the caret into view from inside
      // its own commands — `insertstring`, the arrow keys, the vim motions — and
      // from nowhere else, so a caret this page moves lands wherever it lands
      // and the view does not budge. jcanton, 2026-09-17: pressing Enter at the
      // end of a checklist item wrote the `- [ ] ` the page continues the list
      // with, put the caret on line 144, and left line 143 as the last one on
      // screen; the status strip said "Line 144, Column 7" about a line nobody
      // could see, and the box only jumped when the next character was typed —
      // by Ace's own command, not by this.
      //
      // Here and not in the callers, because every one of them is the same case:
      // `indentLines`, the toolbar's marks and Reset all move a caret this
      // person cannot see move. A caret put somewhere is a caret meant to be
      // typed at.
      //
      // Not while `applying`, which is the page writing rather than a person —
      // `reflect()` is the room putting somebody else's paragraph into this box,
      // and scrolling to it would drag the view away from whoever is reading.
    },

    // The only write, and NEVER `session.setValue` or `session.replace`. Both
    // are remove-then-insert as far as a change handler can see; `Document`'s
    // own `remove` and `insert` are the two halves said separately, in a bounded
    // range, which is what a person's edit is made of too. Ace's anchors — the
    // caret, every fold, every marker — are moved by `applyDelta` itself, so a
    // remote keystroke leaves this tab's caret where its owner put it without
    // anything here arithmetic-ing it.
    splice(from, to, put) {
      const run = () => {
        if (to > from) document_.remove(Range.fromPoints(positionOf(from), positionOf(to)));
        if (put) document_.insert(positionOf(from), put);
      };
      if (applying) { run(); return; }
      // A person's edit: one undo step, and Ace's history merges by operation
      // exactly as `execCommand` gives the textarea one. Focused first for the
      // same reason `replaceRange` focuses the box — a toolbar press is a
      // continuation of typing, not a departure from it.
      editor.focus();
      editor.startOperation({command: {name: 'openproj'}});
      try { run(); } finally { editor.endOperation(); }
      // **And here as well as in `setCaret`, because this is the path the report
      // was actually about.** The list continuation writes
      // `\n${indent}${bullet} ` and STOPS: it never touches the caret, because
      // `applyDelta` moves Ace's anchors for it — so the caret arrives on a new
      // line without `setCaret` having been called, and the guard one member up
      // never runs. Measured by jcanton twice, the second time on a build that
      // had the other half of this fix in it: line 48 of 48, "Line 48, Column 7"
      // in the strip, and line 47 the last one on screen.
      //
      // The `applying` branch above returns before this, which is the whole of
      // the discrimination: a page writing somebody else's text must not move
      // this reader's view.
      editor.renderer.scrollCursorIntoView();
    },

    onInput(listener) { heard.input.push(listener); },
    onCaret(listener) { heard.caret.push(listener); },

    // The eighth capability, and the one a textarea does not have: what changed,
    // as ranges, rather than the whole document to be diffed against. A surface
    // that can say gets asked; one that cannot is recovered from. `_COEDIT`
    // branches on the presence of this member and on nothing else.
    onSplice(listener) { heard.splice.push(listener); },

    // Where everybody else in the room is. A MEMBER and not a `provides` flag —
    // see the note on `textareaSurface`'s own `seats`, which says why the flag
    // that used to be here went away rather than flipping to true.
    //
    // Both halves go through the renderer's public `updateBackMarkers`, which is
    // `session._signal('changeBackMarker')` with a name on it. The private
    // spelling is the one a re-vendoring renames into silence, and this surface
    // has already paid that once — the comment on `history.add` above is the
    // receipt.
    seats: {
      draw(others) {
        for (const seat of sitting) { seat.anchor.detach(); seat.end.detach(); }
        sitting = others.map(seat => {
          const at = document_.indexToPosition(seat.at);
          const end = document_.indexToPosition(seat.to ?? seat.at);
          return {
            ...seat,
            anchor: document_.createAnchor(at.row, at.column),
            end: document_.createAnchor(end.row, end.column),
          };
        });
        editor.renderer.updateBackMarkers();
      },
      clear() {
        for (const seat of sitting) { seat.anchor.detach(); seat.end.detach(); }
        sitting = [];
        editor.renderer.updateBackMarkers();
      },
    },

    // `history: true`, and true only because of the four lines above that bind
    // `history.add`. Ace keeps its own stack across a remote change, that stack
    // is right about whose deltas are in it, and Ace's command table is what
    // Ctrl+Z reaches here — `stopEvent` stops propagation, so the key never gets
    // to `attachEditing`. Two histories with the key on one and the button on
    // the other is worse than either, so `historyOf` gives both to this one.
    provides: {gutter: true, history: true},

    // `canUndo`/`canRedo` and not the `hasUndo`/`hasRedo` aliases beside them,
    // for the reason `add` above is the public one: an alias is what a
    // re-vendoring drops. Through `editor` rather than the manager, so the caret
    // and the folds come back with the text.
    history: {
      can: what => what === 'undo' ? history.canUndo() : history.canRedo(),
      step(what) { editor.focus(); if (what === 'undo') editor.undo(); else editor.redo(); },
      keyed: false,
    },

    // Ask 6, and the whole reason 594 KB is in this page. `null` and not
    // `'ace'`: `setKeyboardHandler` with a string that is not `ace` goes through
    // `config.loadModule(['keybinding', name])`, which is the network path the
    // five removed commands were removed for — `ace/keyboard/vim` is the one
    // that is already defined here, by the second file, and every other name
    // would fetch.
    keymaps: typeof KEYMAPS === 'undefined' ? ['default'] : KEYMAPS,
    setKeymap(name) {
      editor.setKeyboardHandler(name === 'vim' ? 'ace/keyboard/vim' : null);
      if (name === 'vim') vimAsHere();
      // And the claimed keys go back on, which is not a courtesy: Ace's
      // `setKeyboardHandler` pops every handler above its default one before
      // adding the new keymap, so a keymap change takes the link popup's keys
      // away and nothing anywhere says so.
      if (claimed) editor.keyBinding.addKeyboardHandler(claimed, 1);
    },

    // What Tab types, changed without a reload — and the reason this member has
    // to exist is that the two surfaces hold the number in different places.
    //
    // `INDENT` is a page-level `let` that the status bar's picker moves, and
    // `indentLines` reads it on the press, so a textarea follows the picker
    // immediately. Nothing of that reaches here: Ace's own soft tab answers Tab
    // before the page's keydown listener ever sees it, out of `tabSize`, which
    // `setOptions` read ONCE at construction. So pressing "Spaces: 4" moved the
    // label, wrote the preference and left this box typing two — under an
    // announcement that says "Tab now types 4 spaces", which was a sentence that
    // only became true on the next page load.
    //
    // Only on this surface, like `setKeymap` above: a textarea has no second
    // copy of the number to keep in step, and the caller looks for the member
    // rather than being handed a flag saying the same thing twice.
    setIndent(width) { editor.setOption('tabSize', width); },

    // --- completing a link to another record ---------------------------------
    //
    // Two members, one caller — `attachBodyCompletion` in the shared block — and
    // they are Ace's alone. jcanton, 2026-08-25, asked for the completion in
    // "only ace editor", and the first of them is why that is the sensible
    // half: a textarea can only answer "where is the caret drawn" through the
    // mirror, and this file's own history says a mirror is where the answers go
    // quietly wrong. A surface without these is handled the way one without
    // `onSplice` is — the caller looks, and there is no flag beside the absence
    // saying the same thing a second time.

    // Where the caret is drawn, as a viewport rectangle.
    //
    // **Ace's own arithmetic, not this file's and not the drawing's.**
    // `textToScreenCoordinates` is one line of `static/ace.js` and it is worth
    // reading rather than trusting the names in it: it answers
    // `scroller.getBoundingClientRect().left + padding + column * characterWidth
    // - scrollLeft`, so `pageX` and `pageY` are VIEWPORT numbers wearing page
    // names. That is what this returns, and it is why nothing here adds a scroll
    // offset.
    //
    // This asked the drawn `.ace_cursor` element for its box instead, on the
    // argument that the library has already put the caret in the right place and
    // the drawing is the honest thing to ask. It is, and it is not always THERE:
    // the element has no rects until Ace has rendered a frame, and the popup
    // opens on the keystroke that made the frame necessary. The fallback then
    // handed back the scroller's own top-left, so the list drew 84px left of the
    // caret and 80px above it — once, on CI, on a run whose only change was a
    // version number. A branch that silently answers about a different box is
    // the shape of defect this repository keeps paying for; the arithmetic
    // above needs no frame and has no second answer.
    caretBox() {
      const at = editor.getCursorPosition();
      const drawn = editor.renderer.textToScreenCoordinates(at.row, at.column);
      return {
        left: drawn.pageX,
        top: drawn.pageY,
        bottom: drawn.pageY + editor.renderer.lineHeight,
      };
    },

    // Keys, claimed before Ace's command table sees them. `claim` is handed the
    // key's name and answers whether it took it.
    //
    // **A DOM `keydown` listener cannot do this**, and the reason is already
    // written in `attachEditing`: Ace's `stopEvent` calls `stopPropagation` as
    // well as `preventDefault`, so Return, Up and Down never reach a listener on
    // this host at all — measured in Chrome, with a listener beside it, when Tab
    // went the same way. `handleKeyboard` is the documented way in and is what
    // Ace's own completion extension uses.
    //
    // Returning a command whose `exec` answers true is what consumes the key:
    // Ace calls `event.stopEvent` only for a handler that says it did
    // something, and returning nothing at all falls through to every handler
    // under this one. A named `'null'` command was the other spelling and is
    // not used — it carries `passEvent` in Ace's own table, which is the
    // opposite of what this wants.
    //
    // `hashId === 0` is "no modifiers", which is the whole of what this claims:
    // a printable character arrives as `-1` and every chord as a bitmask, and
    // both of those belong to the editor.
    //
    // **Index 1 and never the end**, which is read off Ace's own source rather
    // than guessed. `$handlers` is `[commands, ...keymaps]`, it is walked from
    // the END down, and `getKeyboardHandler()` is defined as the last entry —
    // so pushing this on top made `editor.getKeyboardHandler()` answer with
    // this object instead of with the vim keymap somebody had just chosen,
    // which is a lie about a public API and was three red tests. At index 1 the
    // keymap stays last and stays the answer, this sits between it and the
    // command table, and the order that follows is the honest one: vim's
    // bindings get first refusal, then the popup, then everything Ace binds by
    // default.
    //
    // With no keymap chosen this IS the last handler and
    // `editor.getKeyboardHandler()` answers with it rather than with the
    // command table. Written down rather than worked around: nothing in Ace
    // reads that value except `setKeyboardHandler`'s own early return, which
    // only costs it the work it was about to skip.
    keys(claim) {
      claimed = {
        handleKeyboard(data, hashId, keyString) {
          if (hashId !== 0 || !claim(keyString)) return;
          return {command: {exec: () => true}};
        },
      };
      editor.keyBinding.addKeyboardHandler(claimed, 1);
    },

    scrolled: () => session.getScrollTop(),
    scrollTo(top) { session.setScrollTop(top); },
    onScroll(listener) { session.on('changeScrollTop', listener); },
    // Once, when Ace has measured its font and its box. Until then every row is
    // at zero, and a scroll is clamped back to the top by the next render, which
    // sizes the document from those zeroes. On Ace's own `afterRender` and not a
    // frame count: the reload's return to its line waited 60 frames and then
    // scrolled anyway, so on a busy machine it landed on line 1.
    onLaidOut(callback) {
      const renderer = editor.renderer;
      const ready = () => renderer.lineHeight > 0 && renderer.$size.scrollerHeight > 0;
      if (ready()) { callback(); return; }
      const check = () => {
        if (!ready()) return;
        renderer.off('afterRender', check);
        callback();
      };
      renderer.on('afterRender', check);
    },
    // Every time Ace re-measures its box, and it re-wraps inside that same call:
    // `$updateCachedSize` runs `adjustWrapLimit` and only then signals `resize`,
    // so a listener here reads the new rows. Nothing on the page can say when
    // that is, because Ace's own ResizeObserver waits 50ms before measuring, and
    // until it has, every row is where the old width put it.
    onReflow(listener) { editor.renderer.on('resize', () => listener()); },

    // **How far this surface scrolls past its last line**, which is
    // `scrollPastEnd: 1` said in pixels: the renderer's own
    // `(scrollerHeight - lineHeight) * $scrollPastEnd`.
    //
    // It is on the surface because the pane beside it has to match. The split
    // view scrolls the two together by interpolating between line tops, and a
    // source side that can scroll a screenful further than the rendered side
    // pins the preview at its own foot for the whole of that screenful — the
    // last line reaches the top of the editor and is still jammed against the
    // bottom of the preview. jcanton reported exactly that on 2026-09-18, the
    // day after this option went in.
    pastEnd() {
      const renderer = editor.renderer;
      const box = renderer.$size ? renderer.$size.scrollerHeight : 0;
      return Math.max(0, (box - renderer.lineHeight) * (editor.getOption('scrollPastEnd') || 0));
    },
    lineHeight: () => editor.renderer.lineHeight,

    apply(run) {
      const before = applying;
      applying = true;
      try { return run(); } finally { applying = before; }
    },
    applying: () => applying,

    lineCoords() {
      const height = editor.renderer.lineHeight;
      const tops = [];
      for (let row = 0; row < session.getLength(); row++) {
        tops.push(session.documentToScreenRow(row, 0) * height);
      }
      return tops;
    },
  };
}

// --- end of Ace as a surface -----------------------------------------------
</script>
""")


# The two spellings the query string has, and the only two. `ace` is the second
# editor and `plain` is the box that was here before it.
ACE = "ace"
PLAIN = "plain"


def _ace_wanted(editor: str, base_commit: str | None, may_write: bool) -> bool:
    """All three halves, in one place, because the question is asked three times
    on the one template that ships an editor.

    **The parameter is an opt-OUT now, and that is jcanton's decision rather than
    a measurement's.** It was `?editor=ace` opting in; it is `?editor=plain`
    opting out, because "make ace the default, I think it's worth it" — 2026-08-20.
    Nothing in `static/VENDOR.md` moved to make that true: the revisit condition
    that file records is "when somebody is actually slowed down by a textarea",
    and nobody has produced that measurement. A person wanting the editor they
    want is a legitimate reason and it is a different one, and this is the line
    where the difference is decided, so it is written here.

    What did NOT change is who pays, and that is the whole of the rest of this
    docstring. There still has to be an editing surface to put it on, which is
    `editable`, which is `base_commit is not None` everywhere in this file. And
    this reader still has to be somebody the server would take a write from.

    **That second gate is the one the audit found missing, and it is not the same
    as the first.** `editable` is `base_commit is not None` and the served route
    passes a commit for EVERYONE, so a signed-out reader's detail page already
    carries the `<textarea>`, the toolbar and two `attachEditing(` calls. Gating
    594 KB on `editable` alone would have taken that page to 4.19x itself, for a
    keymap whose every save the server refuses. `yjs` and `coedit` already carry
    this same gate, for the same reason. Inverting the parameter is exactly the
    change that could have quietly removed it — the default arm is now the one
    that ships the library — so it is asserted rather than assumed:
    `test_a_reader_who_may_not_write_is_sent_no_editor_library` renders a reader's
    page with no parameter at all and with each of the two.

    `may_write` defaults to False at every caller, so a page rendered by anything
    that has not thought about it — the static export among them — still gets no
    library rather than getting one by omission. The default that flipped is the
    default of the *address*, not the default of this function's other two
    arguments.
    """
    return editor != PLAIN and _editing_possible(base_commit, may_write)


def _editing_possible(base_commit: str | None, may_write: bool) -> bool:
    """The two gates that are not the address: is there an editing session here
    at all.

    It was `_either_editor_possible` and it was named for the switch beside the
    three views — a control offering a choice this page could not honour either
    way is a control that lies about what the page can do. The switch is gone
    (2026-08-24, the plain box is `?editor=plain` and nothing else), and the name
    outlived it by one commit: what this actually gates is the view bar, whose
    three segments are the only door into an editing session, and the second half
    of `_ace_wanted`. Neither is about a choice between two editors any more.

    Still split out rather than written twice, for the reason it always was: two
    copies of one gate is how a control and the bytes come to disagree.
    """
    return base_commit is not None and may_write


# The join between the two panes of the split view, and the one control that
# moves it — jcanton, 2026-08-20: "in the side-by-side edit-preview view, can you
# make it possible to horizontally resize the editor vs the preview boxes?"
#
# **A real separator, not a div with a drag handler.** `role="separator"` with a
# `tabindex` is the window-splitter pattern: it is announced as what it is, it
# carries its position as a value, and it answers the arrow keys and Home and End
# as well as a pointer. A splitter that answers only a mouse is the same defect as
# the thirteen mouse-only toolbar buttons earlier in this branch, which jcanton's
# reviewers caught and which cost a commit each to put right.
#
# The three `aria-value*` numbers are the writing box's share of the two panes as
# a percentage, and they are corrected by `applySplit` the moment the split view
# opens — the floor is measured in pixels against the window, so what 0 and 100
# actually resolve to is not knowable from here. `aria-valuetext` because "62"
# read out on its own says nothing about what it is 62 of.
#
# One constant, emitted once, for the same reason `_VIEW_SEGMENTS` is one: every
# page that draws this surface draws the one template's copy, and a second copy
# of a control is a second place for it to drift.
_SPLIT_HANDLE = Markup(
    '<div id="splitter" role="separator" tabindex="0" aria-orientation="vertical"'
    ' aria-label="Split between the writing box and the preview"'
    ' aria-valuemin="0" aria-valuemax="100" aria-valuenow="50"'
    ' aria-valuetext="50% writing, 50% preview"'
    ' title="Drag, or use the arrow keys, to divide the two panes.'
    ' Double-click evens them."></div>'
)


_COEDIT = Markup(r"""
// Several people typing in one shaping document, arriving at one commit.
//
// The floor is a page with no socket at all, and it is the ordinary case rather
// than the edge: the static export is opened over `file://`, which has an opaque
// origin and no server; a proxy may drop the upgrade; Cloud Run tears every
// socket down at five minutes; and a reader who is not signed in is refused the
// handshake. Every path below ends at the same place — a `<textarea>`, a draft,
// a `base_commit`, Save, and a 409 — which is exactly this page without this
// script. Nothing here is allowed to be a prerequisite for editing.
//
// The socket needs no change to the policy. `connect-src 'self'` matches the
// `ws`/`wss` variant of this document's origin under CSP 3, which is a claim
// about browsers rather than about this code, so `tests/browser.py` asks Chrome
// instead of believing this comment.
const COEDIT = (() => {
  // What every refusal returns: an object that says it is not live, so `save()`
  // above takes the path it took before any of this existed.
  const asleep = {live: () => false, joined: () => false, save: () => {}, mark: () => null,
                  accept: () => {}};
  if (typeof YJS === 'undefined' || typeof WebSocket === 'undefined') return asleep;

  const doc = new YJS.Doc();
  // Never zero. The room seeds its document with client id 0 so that a browser
  // seeding itself from the same commit produces the same bytes — that equality
  // is what makes a server restart a reconnection rather than a document merged
  // into itself twice — and a second writer sharing that id would be
  // indistinguishable from the seed.
  if (doc.clientID === 0) doc.clientID = 1;
  const text = doc.getText('body');
  const together = document.getElementById('together');
  const box = document.getElementById('conflict');

  // One sentence in the box, and anything long folded behind a control.
  //
  // jcanton, 2026-08-24, on meeting the draft-versus-room refusal: the report
  // "pushes the editor window up and reduces its height... it may be better
  // have the old text available as a popup at the click of a button". It was
  // literal: `#conflict` is `white-space: pre-wrap` in the ordinary flow, so its
  // height IS the length of what it holds, and the one message that holds a
  // whole shaping document took nine hundred words of the editor's room. That
  // stopped being survivable when full page went (v0.23.0) and the box became
  // 60vh inside a page that scrolls.
  //
  // `<details>`, not a hover and not a script-driven popup. Hover has no
  // keyboard path and this file's floor demands one; a popup would need a
  // dismiss, a focus trap and an Escape that does not fight the editor's own.
  // The native element brings all of that and stays selectable, which is the
  // property that matters most here — what is folded away is the ONLY copy of
  // somebody's unsaved writing.
  //
  // Built from nodes rather than a template string: `textContent` is the other
  // escaping boundary this file is allowed to cross, and a draft is arbitrary
  // text that has never been near `esc`. It also keeps `#conflict`'s
  // `textContent` whole — the browser test that proves the draft was reported
  // rather than lost reads exactly that, and reads it with the fold shut.
  //
  // Shut is also what keeps the live region honest. `#conflict` is
  // `role="status" aria-live="polite"`, and a closed `<details>` renders
  // nothing, so a screen reader is told the sentence instead of being read a
  // document at it.
  function report(sentence, folded, label) {
    box.replaceChildren();
    box.hidden = false;
    box.append(sentence);
    if (!folded) return;
    const fold = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = label;
    const pre = document.createElement('pre');
    pre.textContent = folded;
    fold.append(summary, pre);
    box.append(fold);
  }

  let socket = null;
  let seed = null;      // the commit this tab's document was built from
  let me = '';
  let bound = false;    // the textarea and the document are wired together
  let dead = false;     // asked to reload, or given up on: stay degraded
  let saving = false;   // an `openproj:writing` this owes an `openproj:wrote`
  // **Whether THIS tab pressed Save**, which `saving` above is not and was read
  // as. `saving` is the shell's writing/wrote pairing, and it is set by the
  // room's `t: 'saving'` frame — a BROADCAST, sent to every member, including
  // for the commit the quiet window makes that nobody pressed at all. So
  // `const mine = saving` in the `saved` branch was true in every tab in the
  // room, and `location.reload()` ran in every one of them.
  //
  // jcanton, 2026-08-26: "I drew three shapes in a new drawing and the window
  // simply closed. I didn't touch escape nor any other key, nor did I click
  // outside the drawing window. I think the page gets auto-reloaded when this
  // happens!" It does. Reproduced against a live server: put anything in the
  // body, open the drawing popup, draw, and stop typing — twenty seconds later
  // (`coedit.QUIET_SECONDS`) the server commits the room on its own, and this
  // page reloaded out from under the editor. Nothing about it is specific to
  // drawings; a drawing popup is just the only thing on this page holding
  // unsaved state that a reload can take.
  //
  // The reload branch's own comment already said "Only the tab that asked:
  // everybody else in the room is still typing, and a commit somebody else made
  // is not a reason to reload the page in front of you." That was the contract;
  // this flag is what makes the code keep it.
  let asked = false;    // THIS tab pressed Save, as against the room writing
  let sent = null;      // the fields that press sent, for the `saved` that answers it
  let arrived = false;  // the socket has worked at least once
  let attempts = 0;

  // --- undo, in a document somebody else is also writing ---------------------
  //
  // **This defect needs no action from you at all — only somebody else typing.**
  // A remote keystroke reaches the box through `reflect()`, which splices under
  // `apply`, which assigns `.value` — the correct write for a change nobody here
  // made, since a remote change cannot be merged into a native undo stack. What
  // was never written down is the cost: in a live room every character somebody
  // else types destroys your undo history. And it does not come up empty, it
  // lies — measured in Chrome, `queryCommandEnabled('undo')` still answers TRUE
  // afterwards. That is `d6997e3`'s image-upload data loss by another road, and
  // worse, because that one at least needed you to do something.
  //
  // `trackedOrigins` is the whole design, in one line: `'typed'` is what
  // `typed()` and `spliced()` already pass to `doc.transact`, and a frame off the
  // socket arrives as `'remote'`. So one press gives back YOUR last thing and
  // never Bob's sentence, which is the failure `f7bde59` measured on the other
  // surface. The default `captureTimeout` of 500ms stands: it is what makes a
  // run of typing one step rather than one per character.
  //
  // Zero new vendored bytes — `UndoManager` is in the bundle's export clause and
  // `_yjs()` carries that clause over verbatim, asserted in
  // `test_the_yjs_bundle_inlines_as_a_classic_script`.
  const undos = new YJS.UndoManager(text, {trackedOrigins: new Set(['typed'])});
  // Said rather than polled, so the buttons are honest about an empty stack the
  // instant it becomes one.
  const toldHistory = () => dispatchEvent(new Event('openproj:history'));
  for (const when of ['stack-item-added', 'stack-item-popped', 'stack-cleared']) {
    undos.on(when, toldHistory);
  }

  // Who answers the toolbar's history buttons, handed over through the one `let`
  // the shared block declares for it.
  //
  // **Not gated on the socket being open.** A room that has bound has spliced
  // under `apply` at least once, so from then on the box's native stack is a
  // lying stack whether or not the connection survives — and Cloud Run closes
  // every socket at five minutes, so a down socket is ordinary rather than a
  // fault. `bound` is the condition; `stop()` is the one place that ends it.
  function ownHistory() {
    COEDIT_HISTORY = bound && !dead ? {
      can: what => what === 'undo' ? undos.canUndo() : undos.canRedo(),
      step(what) {
        // Anything typed since the last `input` event first, so the step taken
        // back is the whole of the last thing. `save()` opens with it too.
        typed();
        if (what === 'undo') undos.undo(); else undos.redo();
      },
      // Here the page HAS to take ⌘Z: the stack the browser would reach is the
      // one `reflect()` destroyed.
      keyed: true,
    } : null;
    dispatchEvent(new Event('openproj:history'));
  }

  // `btoa` over a spread argument list throws on a document of any size, and a
  // full state update is tens of kilobytes. In chunks, which is the only reason
  // this is not one line.
  function b64(bytes) {
    let out = '';
    for (let at = 0; at < bytes.length; at += 0x8000)
      out += String.fromCharCode.apply(null, bytes.subarray(at, at + 0x8000));
    return btoa(out);
  }
  const raw = held => Uint8Array.from(atob(held), letter => letter.charCodeAt(0));

  function send(message) {
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
  }

  function live() {
    return bound && !dead && socket !== null && socket.readyState === WebSocket.OPEN;
  }

  // Where an offset counted in characters lands in the document's index space.
  //
  // Two index spaces, and they are not the same one. `[...text]` walks code
  // points — characters, the things a person typed — while `Y.Text`, `.length`
  // and `.slice` are all counted in UTF-16 code units, and every emoji, every
  // flag and this repository's own robot is one of the first and two of the
  // second. This is the browser's `byte_offset` (`coedit.py`): the same rule
  // for the same reason, one conversion at one boundary rather than arithmetic
  // at each call site, and `test_the_browser_splices_on_a_whole_character`
  // holds every index handed to the document to coming from here.
  function units(chars, at) {
    let n = 0;
    for (let i = 0; i < at; i++) n += chars[i].length;
    return n;
  }

  // The textarea into the document. A textarea reports its whole value, so the
  // edit has to be recovered from it: the common prefix and suffix bound what
  // changed, which is one delete, one insert, or one of each. Recovered rather
  // than replaced wholesale, because replacing the text would delete every
  // character somebody else is standing in and reinsert it — their caret would
  // jump to the top of the document on every keystroke of mine, and the commit
  // would credit whoever typed last with the whole file.
  function typed() {
    const now = SURFACE.text(), was = text.toString();
    if (now === was) return;
    // Scanned a character at a time and not a code unit at a time. Two emoji
    // that share a leading half — a thumb up and a thumb down differ only in
    // their second unit — stop a unit-at-a-time scan *between* the halves of a
    // surrogate pair, and the splice then took out and put back half a
    // character at each end. This document was left holding one thing and the
    // room another, silently: a lone surrogate cannot be encoded, so the update
    // carried a replacement character where the half was, and the two copies
    // never converged again. An emoji picker, a flag, replacing one emoji or
    // backspacing one of two adjacent ones is all it takes — and a PATCH, which
    // sends the whole body, cannot do it, so the socket made emoji strictly
    // worse than the editor it replaced.
    const nowChars = [...now], wasChars = [...was];
    let head = 0;
    while (head < nowChars.length && head < wasChars.length
           && nowChars[head] === wasChars[head]) head++;
    let tail = 0;
    while (tail < nowChars.length - head && tail < wasChars.length - head
           && nowChars[nowChars.length - 1 - tail]
              === wasChars[wasChars.length - 1 - tail]) tail++;
    doc.transact(() => {
      // `wasChars.slice(0, head)` and `nowChars.slice(0, head)` are the same
      // characters by construction, so converting against either gives the same
      // unit — and the delete starts at it, so it is still where the insert goes.
      const cut = units(wasChars, wasChars.length - tail) - units(wasChars, head);
      if (cut > 0) text.delete(units(wasChars, head), cut);
      const put = nowChars.slice(head, nowChars.length - tail).join('');
      if (put) text.insert(units(nowChars, head), put);
    }, 'typed');
  }

  // A bulk gesture is announced before it goes to everybody, and the measure is
  // HOW MANY PLACES rather than how many characters — which is not the obvious
  // choice and is the right one.
  //
  // A keystroke is one run. A toolbar mark is two, a delete and an insert. A
  // paste is one, however long: it is a thing somebody did on purpose with
  // content they can see, and announcing it would be noise on the ordinary case.
  // `:%s/cycle/bet/g`, `gg=G`, Replace All and a multi-cursor edit are one press
  // and HUNDREDS of runs, in places nobody is looking at — one of them measured
  // deleting 14,789 characters and reinserting 13,345 on a 14,810-character
  // document, as one frame of 234,892 B, three of which fill the room's outbox.
  // That is the difference worth saying out loud.
  //
  // Said rather than refused: it is a legitimate thing to do to your own
  // document. The ceiling above it is the server's, and `web.py` answers it with
  // a `reload` frame rather than a bare `continue` — which it does because a
  // branch that decided not to act in silence has shipped here three times.
  //
  // Four, because a mark is two and an unwrap is two: five separate places in one
  // press is a gesture and not a keystroke.
  const BULK_PLACES = 4;

  function spliced(runs) {
    if (runs.length > BULK_PLACES) {
      const touched = runs.reduce((n, run) => n + (run.to - run.from) + run.put.length, 0);
      announce(`${touched.toLocaleString()} characters changed at once, in `
               + `${runs.length.toLocaleString()} places, and everybody in this document `
               + 'has them.');
    }
    doc.transact(() => {
      for (const run of runs) {
        if (run.to > run.from) text.delete(run.from, run.to - run.from);
        if (run.put) text.insert(run.from, run.put);
      }
    }, 'typed');
  }

  // The document back into the textarea, with the caret left where the reader
  // put it. Setting `.value` collapses the selection to the end, which on a page
  // where somebody else is typing means the caret walks to the bottom of the
  // document once a second.
  function reflect() {
    const want = text.toString(), was = SURFACE.text();
    if (want === was) return;
    // A SPLICE, bounded at BOTH ends, and never "set the text" — the whole of
    // the argument is on `textareaSurface`. Counted in UTF-16 code units, which
    // is what both of these strings and `Y.Text` are counted in.
    let head = 0;
    while (head < want.length && head < was.length && want[head] === was[head]) head++;
    let tail = 0;
    while (tail < want.length - head && tail < was.length - head
           && want[want.length - 1 - tail] === was[was.length - 1 - tail]) tail++;
    // Inside `apply`: this is the page writing, not a person. On a textarea that
    // is observably nothing, which is why the flag has a test of its own rather
    // than a behaviour to hide behind.
    SURFACE.apply(
      () => SURFACE.splice(head, was.length - tail, want.slice(head, want.length - tail)));
    dirty();
    // Assigning `.value` fires no `input` event, and everything drawn over this
    // box hangs off one. `heard` already calls `drawSeats(); sit();` here for
    // exactly that reason and says so; the gutter, the source line map and the
    // live preview were added later and were not given the same wake-up, so
    // somebody else adding a line left your numbers with the wrong count, the
    // scroll sync reading a stale map, and the rendered pane showing a document
    // nobody has any more. One event, dispatched from the one place that changes
    // the text without typing it, rather than a fourth call added here every time
    // something new listens.
    dispatchEvent(new Event('openproj:editing'));
    // And the rendered pane, asked for by name rather than folded into the event
    // above: this is the one caller of the four that changed a CHARACTER, and the
    // other three would each be paying for a render of a document the server has
    // already been sent. `_VIEWS` is a block above this one in the same scope, and
    // the guard is for the pages that do not carry it.
    if (typeof refreshPreview === 'function') refreshPreview();
  }

  doc.on('update', (update, origin) => {
    // What came down the socket does not go back up it.
    if (origin !== 'remote') send({t: 'update', u: b64(update)});
  });
  // Only once the box and the document have been wired together, which is what
  // `bound` means. The welcome carries the room's whole text, and applying it
  // fires this observer *synchronously* — so an unconditional reflect wrote the
  // room over a restored draft before `welcomed` had looked at it, and the
  // `mine` test below then read the value it had just been overwritten with.
  // `mine` was therefore always false on exactly the first connection it was
  // written for, the draft branch was unreachable, and somebody's unsaved
  // writing went into the box and then out of `localStorage` at the next
  // commit, silently. The document does not own this textarea until the one
  // decision that can lose work has been made.
  text.observe(event => {
    // **Everybody else's caret, carried across whatever just changed, BEFORE the
    // box is rewritten.** `seats` holds an absolute index — where the room last
    // said each person was — and `drawSeats` repaints on every keystroke this
    // tab makes, so without this line each of those keystrokes paints their band
    // against an index it has just invalidated. The correction was a full round
    // trip away (this update reaches them, their `splice` carries their caret,
    // their `sit()` goes to the server, a `who` comes back), so the band
    // alternated between the wrong row and the right one, once per character.
    //
    // Reported by two people in one document: "the other user's presence line
    // was jumping up and down 2-3 lines while I was typing, one jump per char".
    // Two to three lines and not two to three characters because a stale index
    // walks back through CHARACTERS: three of them are three characters of
    // prose, or the whole of a blank line, a `- one` and another blank line —
    // and a shaping document is made of the second kind.
    //
    // Here rather than in `typed` and `spliced`, which is where it was first
    // written, and the difference is not tidiness. This is the one place that
    // sees EVERY change to the document — this tab's, and everybody else's — so
    // a third person typing above the second one moves the second one's band
    // too, and neither of the other two sites could have said that.
    carry(event.delta);
    if (bound) reflect();
  });

  function names(people) {
    if (!together) return;
    const others = people.filter(login => login !== me);
    // `textContent`, so a login off the wire is text and stays text.
    together.textContent = others.length ? `also editing: ${others.join(', ')}` : '';
  }

  // --- where everybody is ---------------------------------------------------
  //
  // A name says somebody else is in the document. It does not say which
  // paragraph they are in, which is the thing you need in order not to rewrite
  // the sentence somebody is halfway through — and in a shaping document that is
  // the whole risk, because two people work on two sections of one file.
  //
  // A band on the line, not a caret. A caret drawn through a mirror element is
  // wrong by a pixel or two and reads as a claim about a character; a translucent
  // band is right about the line or visibly wrong about it, and being visibly
  // wrong is a state somebody can act on.

  let seats = [];

  // Where an index in the document as it WAS lands in the document as it now is.
  //
  // The rule is `splice`'s own `moved` — an index before the change does not
  // move, one after it moves by the difference, one inside a deletion lands
  // where the deletion started — applied op by op along a `Y.Text` delta rather
  // than to one splice, because a delta is what a transaction of several is.
  // Counted in UTF-16 code units at both ends: that is what a `Y.Text` delta
  // measures in a browser and what `Room.sits` relays.
  function carried(index, delta) {
    let was = 0, now = 0;
    for (const op of delta) {
      if (op.insert !== undefined) {
        // An index sitting exactly where the insert lands stays in FRONT of it,
        // which is `at <= from ? at` in `splice`, said the other way round.
        if (index <= was) return now;
        now += typeof op.insert === 'string' ? op.insert.length : 1;
      } else if (op.delete !== undefined) {
        if (index < was + op.delete) return now;
        was += op.delete;
      } else {
        if (index < was + op.retain) return now + (index - was);
        was += op.retain;
        now += op.retain;
      }
    }
    return now + (index - was);
  }

  function carry(delta) {
    if (!seats.length) return;
    seats = seats.map(seat => ({
      ...seat, at: carried(seat.at, delta), to: carried(seat.to ?? seat.at, delta),
    }));
  }

  // Drawn again when the box appears. See `showEditing`.
  addEventListener('openproj:editing', () => { drawSeats(); sit(); });
  // And again whenever the box changes shape, which no event on this page says.
  // Three ways it happens and one observer for all three, because all three are
  // the content box changing: the width grip writes `--measure` and dispatches
  // nothing, the gutter's column is the box's own left padding so switching it on
  // rewraps every line under the bands, and the box has a `resize: vertical`
  // handle. Measured before this: turning the gutter on left the band for a caret
  // below a wrapping paragraph a whole 20.15px row above where it belonged, and
  // it stayed there until something else forced a redraw.
  if (BODY && typeof ResizeObserver === 'function') {
    new ResizeObserver(() => drawSeats()).observe(BODY);
  }

  // One hue per login, from the name itself: no server-side allocation, no
  // colour that changes when somebody leaves and rejoins, and the same person is
  // the same colour in everybody's window. The other two channels are fixed, so
  // every band is equally light — a colour that also varies in lightness is one
  // that means "more" to a reader who cannot separate hues.
  function hueOf(login) {
    let hash = 0;
    for (const character of login) hash = (hash * 31 + character.charCodeAt(0)) % 360;
    return hash;
  }

  // The roster, and nothing about pixels. Which line somebody is on is drawn by
  // the surface they are being drawn over — through a mirror on the `<textarea>`
  // and through Ace's own marker layer on the other — and what is left here is
  // the part that is the same either way: who is in the room, who is not this
  // tab, what colour each of them is, and an index the document is long enough
  // to hold.
  //
  // It used to be the whole drawing, with a `provides.seats` flag deciding
  // whether to do it. See `textareaSurface`'s `seats` for why that flag is gone
  // rather than merely flipped to true.
  let saidNoSeats = false;
  function drawSeats() {
    if (!BODY) return;
    const others = seats.filter(seat => seat.login !== me);
    // A surface that cannot draw them says so, once, rather than leaving an
    // empty layer for somebody to report as broken. Neither shipped surface is
    // in this arm any more; it is here for the third one, and it is asked as
    // member presence for the same reason `onSplice` is.
    if (!SURFACE.seats) {
      if (!saidNoSeats && others.length) {
        saidNoSeats = true;
        announce('Who else is in this document is named beside the title. Which line they '
                 + 'are on is not drawn in this editor.');
      }
      return;
    }
    if (!others.length) { SURFACE.seats.clear(); return; }
    const length = SURFACE.text().length;
    SURFACE.seats.draw(others.map(seat => ({
      login: seat.login,
      // Clamped HERE and in neither surface: an index past the end is a roster
      // frame that arrived before this tab's copy of the text caught up, which
      // is a fact about the room rather than about a box.
      at: Math.min(seat.at, length),
      to: Math.min(Math.max(seat.to ?? seat.at, seat.at), length),
      hue: hueOf(seat.login),
    })));
  }

  // Where this tab's caret is, when it moves to a different place. Sent on the
  // index the two ends already agree on — UTF-16 code units, which is what
  // `selectionStart` counts and what a Yjs text is made of in a browser. The
  // server relays it and never reads it; see `Room.sits`.
  //
  // And where what it has selected ends, `to`, so the room can draw the
  // selection as well as the line. jcanton, 2026-11-27: "besides highlighting
  // the line number of another user when co-editing, we can also show what
  // chars the user is highlighting/selecting?"
  let sentAt = '';
  function sit() {
    if (!BODY || !bound) return;
    const {from, to} = SURFACE.caret();
    if (from + ':' + to === sentAt) return;
    sentAt = from + ':' + to;
    send({t: 'at', at: from, to});
  }

  // The shell counts these in pairs, so they are announced from one place each
  // and guarded by the same flag. Pressing Save both dispatches here and hears
  // the room say `saving` a moment later; two writings against one wrote left
  // the counter permanently above zero, which holds every later event back and
  // means the banner never appears again for the life of the page.
  function writing() {
    if (saving) return;
    saving = true;
    dispatchEvent(new Event('openproj:writing'));
  }

  function settle(commit) {
    if (!saving) return;
    saving = false;
    // Cleared with it, on every path: refused, dropped socket, "nothing to
    // commit" and success alike. A press that ends any other way than a commit
    // must not leave the next room-made commit looking like this tab's.
    asked = false;
    // Announced even when the write was refused, and from `onclose` when the
    // socket goes mid-write: this is what a `finally` is on the paths that have
    // a request to end.
    dispatchEvent(new CustomEvent('openproj:wrote', {detail: commit}));
  }

  function stop(why) {
    dead = true;
    bound = false;
    settle(null);
    names([]);
    // The room no longer answers for the document, so it no longer answers for
    // the undo buttons: they go back to the box's own stack rather than staying
    // pressable over a history nothing will send.
    ownHistory();
    if (why) {
      // Into its own box, never into the textarea: text put into the editing
      // surface is text somebody saves back.
      report(why);
    }
    if (socket) socket.close();
  }

  function welcomed(message) {
    const first = !bound;
    if (seed && seed !== message.seed) return stop(message.why || 'reload this page');
    seed = message.seed;
    BASE.value = message.base;
    me = message.you;
    if (message.update) YJS.applyUpdate(doc, raw(message.update), 'remote');
    if (first) {
      // The first arrival is the one moment there is no shared history to
      // reason with, so the three answers are decided by hand. `ORIGINAL_BODY`
      // is what the server rendered into this page, which is the only marker of
      // whether anything here is unsent work.
      const mine = SURFACE.text() !== ORIGINAL_BODY;
      const theirs = text.toString() !== ORIGINAL_BODY;
      if (mine && theirs) {
        // Two edits and no common base — a restored draft against a room that
        // has already moved. Refuse to guess: the room's text is what is in the
        // box, and the draft goes in the conflict report to be pasted back by
        // the person who wrote it.
        const draft = SURFACE.text();
        reflect();
        // The sentence is one line and the draft is folded under it. The draft
        // is not a detail — it is the only copy of what this person wrote, and
        // nothing else on the page holds it — so it is folded, never trimmed,
        // and the summary says what is inside rather than "details".
        report(
          'Somebody is editing this document, and it has moved since your unsaved draft '
          + 'was written. The document is what is in the box now.',
          draft,
          'Show the draft this replaced',
        );
      } else if (mine) {
        typed();
      } else {
        reflect();
      }
      bound = true;
      // **A surface that can say what changed is asked; one that cannot is
      // recovered from.** The branch is on the capability and never on a name,
      // and each side is the right answer for the surface it is on rather than
      // one being a workaround for the other:
      //
      // * A `<textarea>` reports its whole value and nothing else, so `typed()`
      //   recovers the splice from a common prefix and suffix. That is the path
      //   that has shipped since rooms existed and it is not touched here.
      // * Ace reports its own deltas, with a position and the lines, per edit.
      //   Diffing its value instead would throw that away and buy back the two
      //   measured failures `design/EDITOR.md` records: `:%s/x/y/g` and
      //   multi-cursor arrive as ONE splice of the whole document, credited to
      //   whoever pressed the key rather than to the characters they typed, and
      //   `typed()` materialises two full code-point arrays per call — 1.90ms on
      //   a 250 KB body, ~1.4s of blocked main thread for one Replace All.
      if (SURFACE.onSplice) SURFACE.onSplice(spliced); else SURFACE.onInput(typed);
      // Where this tab is sitting, and where everybody else's band should be
      // drawn. Four things move a band: the caret moving, the text moving under
      // it, the box scrolling, and the window changing the wrap. Two of those
      // are the surface's own subscriptions and two are the box's, and that
      // split is the boundary rather than an accident — a caret and a document
      // are the surface's, a scroll offset and a window are a box's.
      SURFACE.onInput(drawSeats);
      SURFACE.onCaret(sit);
      SURFACE.onScroll(drawSeats);
      addEventListener('resize', drawSeats);
      sit();
      // **The ground state is the document as you first see it.** Exactly one
      // thing above this line can have left a step on the stack: the `mine`
      // branch's `typed()`, which pushes a restored draft in as one tracked
      // transaction — so without this, the first press of undo throws that draft
      // away in one go. Undo is for what you type from here; the draft banner is
      // the control for the other thing.
      undos.clear();
      // And only NOW does the room own the buttons. `bound` is what makes
      // `reflect()` write to the box, and that write is what makes the native
      // stack untrustworthy; before this line the browser's own is correct.
      ownHistory();
    } else {
      // A reconnection. The document already merged everything typed while the
      // socket was down, so there is nothing to decide about the TEXT.
      reflect();
      // **What there is to decide is which commit that text belongs to.**
      //
      // A room commits on Save, after twenty seconds of quiet, and when the last
      // person leaves — so a socket that drops while somebody is writing (an
      // idle tunnel, Cloud Run's teardown, a lid) comes back to a room that has
      // committed in its absence. This arm used to take the text and nothing
      // else, and `ORIGINAL_BODY` went on holding what the SERVER RENDERED into
      // the page before any of it happened. Three things followed from that one
      // stale string, and jcanton reported all three from the deployed service
      // as separate complaints:
      //
      // * `dirty()` counts the body as unsaved whenever it differs from
      //   `ORIGINAL_BODY`, so the bar said "1 unsaved change" over a document
      //   that was already in git, for ever.
      // * Pressing Save sent no fields — none had changed — and the room had
      //   nothing pending, so the answer was the `t: 'nothing'` frame: "nothing
      //   changed", every time, with the counter still saying one. Nothing this
      //   page could do would clear it.
      // * The commit was announced to `/api/events` like any other, and with no
      //   `openproj:ours` for it the shell drew "This was just changed by
      //   somebody else" — naming the sha the footer's live `#planhead` was
      //   already showing, which is what made it look like a phantom.
      //
      // `committed` is the file's own text at `message.base`, sent only when the
      // `base` in the hello above says this page is behind. Never
      // `text.toString()`: the document at this instant is the room's text
      // merged with whatever this tab typed while it was disconnected, and that
      // offline work is exactly what must keep counting as unsaved.
      if (typeof message.committed === 'string') {
        ORIGINAL_BODY = message.committed;
        // The pair, as everywhere else: `BASELINE` is the commit `ORIGINAL_BODY`
        // belongs to, and Reset restores the two together.
        BASELINE = message.base;
        // A draft holding nothing that is not in git is a receipt for work that
        // has already landed — the same rule `saved` applies, for the same
        // reason.
        if (SURFACE.text() === ORIGINAL_BODY) forgetDraft();
        dirty();
        // And the banner, which is about a commit this room made while this tab
        // was away. The text it holds is in the box in front of you, which is
        // the argument the `saved` handler makes for every other member of the
        // room.
        dispatchEvent(new CustomEvent('openproj:ours', {detail: message.base}));
      }
    }
    // Whatever this tab has that the room has not seen: nothing on a first
    // connection to a room that seeded it, every keystroke made while the socket
    // was down on a reconnection.
    send({t: 'update', u: b64(YJS.encodeStateAsUpdate(doc, raw(message.sv)))});
  }

  // What the room has saved that GitHub has not confirmed, in answer order —
  // which is ancestry order, each commit made against the last. Three states
  // per save, never a boolean (design/deferred-push.md, "Confirmation cannot be
  // 'my sha is on main'"): the push happens behind the answer now, so
  // `pushed: false` is EVERY save, and the warning that used to hang on it —
  // "saved here, not yet pushed" — fired every time. A warning that always
  // fires warns nobody, so in flight is the quiet 'saved', a landing clears in
  // silence (a pile that is not draining is the shell banner's news), and the
  // alarm is kept for the one save the pusher PARKED on a branch: answered 200
  // long ago, on GitHub but not on main, and resolved by nothing in this room.
  // A plain object rather than a `Set`, and the reason is a test rather than a
  // preference. `test_the_browser_splices_on_a_whole_character` reads the shipped
  // scripts for every splice into the shared document and holds each one's index
  // to a named conversion, because a JS string and a `Y.Text` are both counted in
  // UTF-16 code units while a character can be two of them. It finds those
  // splices by their method names alone, with the RECEIVER DELIBERATELY UNNAMED —
  // the guard was once dodgeable by renaming a variable — and its docstring
  // records that the widening "costs nothing today" because the document's own
  // splices were the only calls of those names in these files.
  //
  // A `Set` of shas makes that false: its removal method shares a name with half
  // the splice pair, so three collection removals would arrive in front of a
  // guard about surrogate pairs, whose only ways out are a hole in its allowlist
  // or a denylist of receivers. So those method names stay the document's alone
  // here and this forgets with the `delete` operator instead. The scan reads raw
  // text, comments included — which is why this one describes the calls it is
  // avoiding rather than quoting them.
  //
  // Insertion order is iteration order for keys this shape — a sha is forty hex
  // characters, far past the array-index range that would reorder it — and the
  // clear pass below depends on that order being answer order.
  const unlanded = Object.create(null);

  // The parked half of both messengers — the frame listener and the poll's
  // `settleSaves` below — because the verdict is the same (sha, branch) pairs
  // on both, and a second copy would let the two drift into disagreeing about
  // what parked means. Only shas THIS room saved: every record page hears
  // every verdict, and a stranger's stranded commit is the pile banner's news,
  // not this document's.
  function strandSaves(parked) {
    for (const [sha, branch] of parked || []) {
      if (!(sha in unlanded)) continue;
      delete unlanded[sha];
      announce('saved here, but it could not land on GitHub’s main — the commit '
        + `is parked on ${branch}`);
    }
  }

  // Cleared by NAME — the landed tip, or the OLD half of the re-mint map,
  // which is the only name this tab ever saw — and never by "my sha is on
  // main": recovery re-mints shas, so a tab waiting for its own would wait
  // forever after any rejection. A named sha confirms every save up to it,
  // because the watch list is in answer order, which is ancestry order.
  function clearedThrough(named) {
    if (!(named in unlanded)) return;
    for (const held of Object.keys(unlanded)) {
      delete unlanded[held];
      if (held === named) break;
    }
  }

  addEventListener('openproj:landed', event => {
    const {landed, remapped, parked} = event.detail;
    // Parked first, and the order is load-bearing: the clear pass walks
    // everything up to a named sha, so a recovery frame that parks one save
    // and re-mints a later one would otherwise sweep the parked commit out as
    // landed before anybody was told.
    strandSaves(parked);
    for (const named of [landed, ...Object.keys(remapped || {})]) clearedThrough(named);
  });

  // The poll fallback, and it is an invariant rather than a comfort
  // (design/deferred-push.md, "Confirmation cannot be 'my sha is on main'"):
  // Cloud Run recycles the event stream every 300 seconds and it has NO
  // replay, so the frame carrying a save's verdict can be gone for good — and
  // the parked verdict is the one this room's whole watch list exists to
  // deliver. It asks the route the table's marks already poll, because that
  // payload carries the pusher's verdict — `landed`, `unpushed` and the
  // parked (sha, branch) pairs — and a second source of truth could disagree
  // with the first; the rows riding alongside are ignored. Unlike the table's
  // poll this one needs no is-somebody-typing guard: it redraws nothing and
  // writes nothing but the alarm.
  const LANDING_POLL_MS = 10000;
  let landingPoll = null;

  function armLandingPoll() {
    if (landingPoll !== null || !Object.keys(unlanded).length) return;
    landingPoll = setTimeout(async () => {
      landingPoll = null;
      if (!Object.keys(unlanded).length) return;
      // Which saves this read may settle: the ones that existed when it was
      // ASKED. A save answering while the request is in the air is not in the
      // payload's arithmetic, and clearing it off this answer would treat a
      // commit as landed while it exists only on this instance.
      const asked = Object.keys(unlanded);
      // Guarded, because the fetch rejects in exactly the conditions this
      // poll exists for — a laptop waking onto the tick, a moment offline, a
      // server mid-restart — and an escaped rejection would skip the re-arm
      // below and end polling for the life of the page.
      try {
        const response = await fetch('/api/table.json');
        if (response.ok) {
          const fresh = await response.json();
          if (fresh) settleSaves(fresh, asked);
        }
      } catch (error) {}
      armLandingPoll();
    }, LANDING_POLL_MS);
  }

  // The poll half of the verdict; the frame half is the listener above.
  // Parked FIRST, and off the payload by name, because a parked recovery
  // leaves the pile honestly drained — the sha left main for a branch, so
  // `unpushed` is 0 — and the drained-pile arm below would otherwise swallow
  // the one save that had to become the alarm. Then the confirmed tip clears
  // by name exactly as a frame's would, and `unpushed === 0` covers the tab
  // whose own sha will never be spoken again — the tip moved past it or a
  // recovery re-minted it, and either way a drained pile means the remote
  // holds it.
  function settleSaves(fresh, asked) {
    strandSaves(fresh.parked);
    if (typeof fresh.landed === 'string') clearedThrough(fresh.landed);
    if (fresh.unpushed === 0)
      for (const sha of asked) delete unlanded[sha];
  }

  function heard(message) {
    if (message.t === 'welcome') return welcomed(message);
    if (message.t === 'update') {
      YJS.applyUpdate(doc, raw(message.u), 'remote');
      // Somebody else's text arrived, so every band below the change is now on
      // the wrong line — including this tab's own idea of where it is sitting.
      drawSeats();
      sit();
      return;
    }
    if (message.t === 'who') {
      names(message.people);
      seats = Array.isArray(message.where) ? message.where : [];
      drawSeats();
      return;
    }
    if (message.t === 'reload') return stop(message.why);
    if (message.t === 'saving') {
      // The shell's banner has to know a write is in the air before it lands:
      // the server announces a commit to the event stream before this socket
      // hears about it, and without this a room commit that nobody pressed
      // arrives as news that a stranger moved the plan.
      writing();
      return;
    }
    if (message.t === 'nothing') {
      // A Save with nothing to commit. The room answers nothing else, and
      // without this the page stayed in `saving` for ever: `settle` never ran,
      // `openproj:wrote` never fired, and the shell's counter never came back to
      // zero — so every "somebody else changed this" banner after it was queued
      // and never drawn. Said only by the tab that pressed the button, because
      // this frame goes to everybody in the room and nobody else asked.
      if (saving) { settle(null); announce('nothing changed'); }
      return;
    }
    if (message.t === 'saved') {
      // Whether this tab is the one that asked, read BEFORE `settle` clears it:
      // the frame goes to everybody in the room, and only the tab that pressed
      // the button should be told anything or have its editor closed.
      //
      // `asked` and not `saving`, which is the whole of the bug this line used
      // to be: `saving` is set by the `t: 'saving'` frame, which is broadcast to
      // the room, so it was true in every tab — see `asked`'s own comment where
      // it is declared.
      const mine = asked;
      if (message.update) YJS.applyUpdate(doc, raw(message.update), 'remote');
      BASE.value = message.commit;
      ORIGINAL_BODY = text.toString();
      // The pair, kept together: this commit is what that text now belongs to,
      // and Reset restores the two of them. Moved here and not only in
      // `BASE.value` because every member of the room reaches this line, not
      // only the one who pressed Save — see `BASELINE`'s own comment.
      BASELINE = message.commit;
      // Through the page's own `forgetDraft` and not a bare `remembered.forget`:
      // the room committing this document is one of the three ways a draft stops
      // existing, and a receipt left saying "draft saved 4s ago" over a draft
      // that no longer exists is the counter claiming work is somewhere it is
      // not.
      forgetDraft();
      box.hidden = true;
      box.replaceChildren();
      settle(message.commit);
      dirty();
      // A commit the answer admits is not on GitHub yet goes on the watch list
      // above; the pusher's verdict is what takes it off, one way or the
      // other — by frame when this tab catches it, by the armed poll when it
      // does not. Saying so HERE would be the wallpaper this replaced: in
      // flight is the ordinary state of every save now, not the exception.
      if (message.pushed === false) { unlanded[message.commit] = true; armLandingPoll(); }
      const said = message.outcome === 'merged'
        ? 'saved, and somebody else’s change to this file was merged in'
        : 'saved';
      announce(said);
      // Everybody in the room, not only the tab that pressed the button: this
      // commit holds text that is already in every one of these editors, so the
      // shell's "somebody else changed this" banner is wrong about all of them.
      dispatchEvent(new CustomEvent('openproj:ours', {detail: message.commit}));
      // The committed text moved for every member, so every member's read view
      // is now behind — see `STALE` in `_VIEWS`. Only the tab that pressed Save
      // knows which FIELDS went with it, because they came from its form.
      //
      // **Nobody reloads.** The tab that asked used to, to redraw the read view
      // under the editor (jcanton, 2026-08-20: "it shows the un-edited text until
      // I refresh"), and the reload took the caret, the focus and the undo
      // history with it (jcanton, 2026-09-24: "`:w` ... reloads the page,
      // effectively interrupting editing"). The read view is redrawn on the way
      // out of the session now, by `freshen`, which is when anybody can see it.
      if (mine) savedHere(sent, true);
      else readViewBehind(true);
      sent = null;
      return;
    }
    if (message.t === 'accept-refused') {
      // About one card, never the room's box: the text is fine, the thread is
      // not acceptable any more. The panel's script puts it on the card.
      dispatchEvent(new CustomEvent('openproj:accept-refused', {detail: message}));
      return;
    }
    if (message.t === 'refused') {
      // No fold: the store's conflict report is a handful of lines naming the
      // file and each place two edits met, not a document — and every one of
      // those lines is the thing to act on.
      report(message.why);
      settle(null);
      announce('not saved');
    }
  }

  // **A draft written on another commit stays out of the room until it is saved.**
  //
  // The draft restore in `detail.py` pairs the draft with the commit it was
  // written on, in `BASE.value`, and a Save over PATCH sends that pair, so the
  // store merges the draft with whatever landed since or refuses it. The room
  // has no such pair. `welcomed` sets `BASE.value` to the room's base, and when
  // the plan moved in git rather than in a room, the room's text is what the
  // server rendered, so `theirs` is false and the draft goes in through
  // `typed()` as if it had been typed on top of today's file. The room then
  // commits it against today's base, the store sees theirs unchanged and mine
  // changed, and everything committed after the draft was written is reverted
  // with no conflict and no click. That is plan-d's `73c25a2` on 2026-11-28: a
  // draft left behind by a tab the room had already committed for, restored a
  // day later, wrote 27 Nov's text over a commit made twelve minutes earlier.
  //
  // Only before the first welcome. A reconnection carries a shared history and
  // the document merges it; this is about the one moment there is none.
  function draftedElsewhere() {
    return !bound && SURFACE.text() !== ORIGINAL_BODY && BASE.value !== BASELINE;
  }

  function connect() {
    if (dead || !wanted) return;
    if (draftedElsewhere()) return;
    const where =(location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host
      + '/api/coedit/' + encodeURIComponent(FORM.dataset.id);
    try {
      socket = new WebSocket(where);
    } catch (error) {
      return stop('');
    }
    // Which construction this closure belongs to. A session can end and the
    // next one connect before the ended session's socket has delivered its
    // queued events — every one of them is a task, and the reconnect is a click
    // apart — so a socket can speak for a room that has been replaced, or for a
    // session that has ended and not been replaced at all. A stale close must
    // neither wipe the live room's roster nor arm a reconnect BESIDE the live
    // socket (measured before this guard: two open sockets in one tab, one
    // person seated twice); and what is true of the close is true of every
    // frame in flight when the session ended: `heard()` against a landed page
    // is the silent-overwrite family by wire — a stale `update` splices
    // somebody's change into text Escape deliberately kept in the box, a stale
    // `saved` moves `base_commit` and `ORIGINAL_BODY` and drops the draft.
    //
    // Guarded IN the handlers (`opened !== socket || !wanted`) rather than by
    // nulling them at session end: the wiring stays in this one function, and
    // the guard does not rest on the browser's promise that no message follows
    // a close — a promise the suite's hand-driven sockets do not keep, and the
    // `!wanted` half of which nulling would need a second site to cover anyway.
    // `onclose` alone answers for the ended session's own socket, because its
    // settle-and-clear IS that session's cleanup; it stops before the reconnect.
    const opened = socket;
    socket.onopen = () => {
      if (opened !== socket || !wanted) return;
      arrived = true;
      attempts = 0;
      // `base` as well as the seed, and they answer different questions. The
      // seed decides whether these two documents share a history at all; the
      // base says which commit this page believes it is looking at, so a room
      // that has committed while this socket was down can say so in its
      // welcome. See `welcomed`'s reconnection arm.
      send({t: 'hello', seed: seed, base: BASE.value,
            sv: b64(YJS.encodeStateVector(doc))});
    };
    socket.onmessage = event => {
      if (opened !== socket || !wanted) return;
      let message;
      try { message = JSON.parse(event.data); } catch (error) { return; }
      heard(message);
    };
    // Nothing to say here: a failed handshake fires this and then `onclose`,
    // which is where the one decision lives.
    socket.onerror = () => {};
    socket.onclose = event => {
      if (opened !== socket) return;
      settle(null);
      names([]);
      if (dead) return;
      if (!wanted) return;
      // The server said why, so stop and say it. 4000-4999 is the range the
      // protocol reserves for an application, and every code the server sends in
      // it is permanent for this page: the session expired, this login may not
      // write here, the record is gone, two files claim its id. Read as a range
      // and not as a list, so a fifth reason added on the server reaches a tab
      // that shipped before it — see `_SOCKET_REFUSALS` in `web.py`, which is
      // also where it is written down that a refusal has to be *accepted* before
      // it can carry any of this.
      if (event && event.code >= 4000 && event.code <= 4999)
        return stop(event.reason || 'you can no longer edit this — reload the page');
      // An open socket is billed instance time on Cloud Run, the same as the
      // shell's event stream, so a hidden tab rejoins only once it is looked at
      // again (below). Back after the room's LINGER_SECONDS, it gets a new room
      // and `welcomed` asks for a reload. The old room committed on the way out.
      if (document.hidden) return;
      // A socket that has worked once and then closed is the normal case, not a
      // fault: Cloud Run closes every one of them at five minutes. A socket that
      // has never worked is a deployment without websockets, a proxy that drops
      // the upgrade, or a reader who may not write — and asking it again forever
      // is a red line in the console of a page that is working as designed.
      if (!arrived && attempts >= 4) return stop('');
      // And a ceiling that holds when nobody said anything at all. `arrived`
      // never resets, so the guard above stops covering a tab the moment its
      // first socket succeeds — which is how one tab came to spend 49 hours
      // knocking once a minute, roughly 2,900 refused handshakes, after its
      // session quietly passed 24 hours. `attempts` is only cleared in `onopen`,
      // so this counts consecutive failures rather than a lifetime, and a deploy
      // is still ridden out: ten tries on the schedule below — .5, 1, 2, 4, 8,
      // 16 seconds and then the 30-second cap four times — is about two and a
      // half minutes, which is longer than a Cloud Run revision takes to come up.
      if (attempts >= 10)
        return stop('the connection kept being refused — reload the page to edit again');
      retry = setTimeout(connect, Math.min(30000, 500 * Math.pow(2, attempts++)));
    };
  }

  // --- when a seat is taken --------------------------------------------------
  //
  // At session start, never at script load. `connect()` ran right here, at
  // load, and that was a shipped bug with a cost at both ends of the wire: a
  // signed-in person who merely OPENED a record took a co-editing seat, was
  // listed to everyone else as "also editing", and left the server holding a
  // Room, a `_watch` task and an outbox task per record they visited, kept
  // warm for LINGER_SECONDS after they had gone. The landing list is a page
  // whose whole purpose is opening records; it would have multiplied that.
  //
  // Deferring is safe because nothing above keys off "connected at load": the
  // draft-versus-room arbitration in `welcomed` keys off `ORIGINAL_BODY`, a
  // non-writer is refused at the handshake (and no longer even carries this
  // script), and a non-member learns of moves from the shell's events banner.
  let wanted = false;
  let retry = 0;

  addEventListener('openproj:session', event => {
    if (event.detail && !wanted) {
      wanted = true;
      connect();
    }
    if (!event.detail && wanted) {
      wanted = false;
      // A reconnect armed while the session was open would take the seat back.
      clearTimeout(retry);
      settle(null);
      names([]);
      if (socket) socket.close();
    }
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden || !wanted || dead) return;
    if (socket && socket.readyState !== WebSocket.CLOSED) return;
    clearTimeout(retry);
    connect();
  });
  // A session that began before this script ran, whose `openproj:session` had
  // no listener yet: a restored draft — the one place where landing does not
  // mean sessionless — or a `?edit`/`?both` link, which `_VIEWS` (inlined
  // above) answered at load. The ORDER is the load-bearing half: the restore
  // has already spliced the draft into the surface by the time this line
  // runs, so the room is joined by a page that is visibly holding unsent work
  // and `welcomed` can see two histories and refuse to guess. Restored lazily
  // on the Write press instead, the draft would be spliced in AFTER binding,
  // leave as ordinary typing, and bypass that refusal — the exact class of
  // silent overwrite this branch has shipped three times.
  if (FORM.closest('article.record').classList.contains('editing')) {
    wanted = true;
    connect();
  }
  // Whether this page has a room's document under the box that a save made
  // without the room would leave behind: it was seeded by a room and the room
  // may come back. A room that has stopped does not reconnect.
  const joined = () => seed !== null && !dead;

  // A range of the document, followed through every edit made to it from now
  // on, and the record page's selection menu holds one across a create — which
  // takes seconds, typed through by this person and by everybody else in the
  // room. Answers a function that says where the range is now, or `null` from
  // either when the room cannot say, and then the caller compares the text at
  // the old offsets instead: a link is written only around the words selected.
  //
  // **Yjs's own relative positions, because every edit already passes through
  // here.** The person's keystrokes reach `text` through `typed` or `spliced`
  // and everybody else's arrive as updates, all in UTF-16 code units, so one
  // pair of positions answers for both surfaces with no arithmetic of this
  // page's own. The start leans right (`assoc` 0) and the end left (-1): text
  // typed exactly at either edge is outside the range rather than in it.
  //
  // What it cannot be better than is `typed`: a textarea reports its whole
  // value, and between two identical copies of a run the common-prefix walk
  // places an edit in the later one whichever was typed into. A range at the
  // boundary of such a pair can be carried into its twin, and the comparison of
  // the words is what catches it.
  function mark(from, to) {
    if (!bound || dead || text.toString() !== SURFACE.text()) return null;
    const start = YJS.createRelativePositionFromTypeIndex(text, from, 0);
    const end = YJS.createRelativePositionFromTypeIndex(text, to, -1);
    return () => {
      if (!bound || dead || text.toString() !== SURFACE.text()) return null;
      const at = YJS.createAbsolutePositionFromRelativePosition(start, doc);
      const stop = YJS.createAbsolutePositionFromRelativePosition(end, doc);
      return at && stop ? {from: at.index, to: stop.index} : null;
    };
  }

  return {live, joined, mark, accept(thread) {
    // A suggestion this tab put into the text. The room remembers it, and its
    // next commit resolves the thread if the text still carries the words —
    // so the text goes up first, as `save` sends it, or a commit landing
    // between the two frames would judge the accept against the text before it.
    typed();
    send({t: 'accept', thread});
  }, save(fields) {
    // Anything typed since the last input event, then one commit over the
    // socket: the fields from this form, the body from the room, one
    // `store.write` against the room's base.
    typed();
    writing();
    // Set HERE and nowhere else: this is the one line in this file that runs
    // because a person pressed the button, which is exactly what `asked` means.
    asked = true;
    sent = fields;
    announce('saving…');
    send({t: 'save', fields});
  }};
})();
""")


# --- a record from a selection -------------------------------------------------
#
# `design/body-tables-links-selection.md` §3. Its own block rather than a part of
# `_COMBOBOX`, for `_ACE_SURFACE`'s reason: it is wanted by one page, the record
# page with an edit open, and the table and the cycle page carry `_COMBOBOX` with
# no editor at all. Emitted after `_pop_js` (the menu it hosts) and before the
# page script that calls `attachSelectionMenu`, because classic scripts share one
# scope and a function in a later block is not hoisted into an earlier one.
_SELECTION_JS = Markup(
    r"""
<script>
// --- a record from a selection ----------------------------------------------
//
// Writing a pitch, you name a piece of work that deserves its own record. This
// is the one gesture from the words on the page to that record: right-click
// them, pick a kind, Save, and the words become a link to what was made.
//
// The record page is the menu's fourth host (`popServes`, `pop.py`), and it is
// one only while an edit is open: what the menu is about is the editor's
// selection, which is the document's source and so has an exact range to wrap.
// A selection in the reading view is rendered text, and `bold word` selected out
// of `**bold** word` has no source range at all.
//
// Every offset here is a UTF-16 code unit, which is what both surfaces' `caret`
// answers, what a JavaScript string is indexed in and what the room's `Y.Text`
// counts. Nothing here converts, because nothing here leaves the page.

// The inline grammar, which is the Ace mode's: `_MD_INLINE` (`editor.py`) is the
// one copy, and both scripts are handed it. What the renderer links is what is
// refused here — an inline link or image, a reference link, an autolink, a bare
// address that spells its scheme and an `org/repo#12` — and code, inside which
// a link is drawn as the text it is.
const SELECTION_INLINE = """
    + json.dumps(_MD_INLINE)
    + r""";

// What a line may begin with that is the block's and not its words: a list item's
// bullet or number with its checkbox, a heading's hashes, a quote's `>`. The
// first line of a selection is not wrapped with it — `[- item](id)` is a
// paragraph where a list item was — and a line that begins with one, or with a
// fence, opens a block of its own.
const SELECTION_MARK = new RegExp('^[ \\t]*(?:(?:[-*+][ \\t]+(?:\\[[ xX]\\][ \\t]+)?'
  + '|\\d+[.)][ \\t]+|#{1,6}[ \\t]+|>[ \\t]?|\\|)[ \\t]*)*');
const SELECTION_FENCE = new RegExp(SELECTION_INLINE.fence);
function selectionOpensBlock(line) {
  return /\S/.test(SELECTION_MARK.exec(line)[0]) || SELECTION_FENCE.test(line);
}

// The range a press means, which is the selection less what is not words: the
// spaces and newline a triple-click takes in at either end, and the mark at the
// start of its first line. `[exact source](id)` is what is written, and a link
// around ` Port the transport\n` or around `- Port the transport` is not the link
// anybody selected those words to make.
function selectionPicked(text, from, to) {
  while (from < to && /\s/.test(text[from])) from++;
  while (to > from && /\s/.test(text[to - 1])) to--;
  const [line] = linesOf(text, from, from);
  const mark = SELECTION_MARK.exec(text.slice(line, to))[0].length;
  if (line + mark > from) from = Math.min(to, line + mark);
  return {from, to};
}

// The document's lines, each with where it starts and ends and whether it is
// code. A fence's lines are, the fences included. A line indented four is, where
// no paragraph can be continuing into it and no list can be holding it: after a
// blank line or more code, and not under a list item or its indented
// continuation — which is a heuristic, written down as one, and errs towards
// offering the item rather than refusing a sentence in a nested list.
function selectionLines(text) {
  const lines = [];
  let at = 0, fence = null, above = null;
  for (const line of text.split('\n')) {
    const blank = !line.trim();
    const fenced = SELECTION_FENCE.exec(line);
    let code = false;
    if (fence) {
      code = true;
      const run = fenced && fenced[0].trim();
      if (run && run[0] === fence[0] && run.length >= fence.length
          && !line.slice(fenced[0].length).trim()) fence = null;
    } else if (fenced) {
      fence = fenced[0].trim();
      code = true;
    } else if (!blank && /^(?: {4}|\t)/.test(line)) {
      const prev = lines[lines.length - 1];
      const listed = above && !above.code
        && (/^[ \t]*(?:[-*+]|\d+[.)])[ \t]/.test(above.line) || /^[ \t]{2,}/.test(above.line));
      code = (!prev || prev.blank || prev.code) && !listed;
    }
    const one = {start: at, end: at + line.length, line, blank, code};
    lines.push(one);
    if (!blank) above = one;
    at += line.length + 1;
  }
  return lines;
}

// Where a run `[start, end)` sits against the selection `[from, to)`: apart, held
// whole by it, holding it, or cut by it.
function selectionAgainst(start, end, from, to) {
  if (end <= from || start >= to) return '';
  if (start >= from && end <= to) return 'holds';
  if (start <= from && end >= to) return 'inside';
  return 'cuts';
}

const SELECTION_SAID = {
  words: 'There are no words in the selection to name a record by.',
  paragraphs: 'The selection runs across more than one paragraph, and a link cannot.',
  code: 'The selection is in code, where a link would be drawn as plain text.',
  codecut: 'The selection cuts across code.',
  holds: 'The selection already holds a link.',
  inside: 'The selection is inside a link.',
  cuts: 'The selection cuts across a link.',
  bracket: 'The selection holds a [ or a ], which would end the link it becomes.',
};

// Why this range cannot become `[words](id)`, or `''` when it can. Each answer
// is drawn on the greyed item, so it says what is wrong with the selection in
// the words of the gesture rather than of markdown's grammar.
//
// **Asked of the whole paragraph, not of the selection's lines.** A link whose
// text wraps a line is one link, and a word selected on its second line is as
// inside it as a word on its first.
function selectionRefusal(text, from, to) {
  if (!text.slice(from, to).trim()) return SELECTION_SAID.words;
  const lines = selectionLines(text);
  const first = lines.findIndex(one => one.end >= from);
  const last = lines.findIndex(one => one.end >= to);
  if (lines.slice(first, last + 1).some(one => one.code)) return SELECTION_SAID.code;
  // The paragraph: up to the line that opens its block or the one under a blank
  // line, a heading or code; down to the line before the next of those. A
  // heading is a block of one line.
  const heading = one => /^ {0,3}#{1,6}(?:[ \t]|$)/.test(one.line);
  const ends = one => one.blank || one.code;
  let top = first;
  while (top > 0 && !selectionOpensBlock(lines[top].line)
         && !ends(lines[top - 1]) && !heading(lines[top - 1])) top--;
  let bottom = first;
  while (bottom + 1 < lines.length && !heading(lines[bottom])
         && !ends(lines[bottom + 1]) && !selectionOpensBlock(lines[bottom + 1].line)) bottom++;
  if (last > bottom) return SELECTION_SAID.paragraphs;
  const head = lines[top].start;
  let block = text.slice(head, lines[bottom].end);
  // Code first, and then blanked out, so that `[a](b)` written inside backticks
  // is the text it is and not a link the selection holds.
  for (const found of block.matchAll(new RegExp(SELECTION_INLINE.code, 'g'))) {
    const against = selectionAgainst(head + found.index, head + found.index + found[0].length,
                                     from, to);
    if (against === 'inside') return SELECTION_SAID.code;
    if (against === 'cuts') return SELECTION_SAID.codecut;
    block = block.slice(0, found.index) + ' '.repeat(found[0].length)
      + block.slice(found.index + found[0].length);
  }
  for (const name of ['link', 'reference', 'url']) {
    for (const found of block.matchAll(new RegExp(SELECTION_INLINE[name], 'g'))) {
      const against = selectionAgainst(head + found.index,
                                       head + found.index + found[0].length, from, to);
      if (against) return SELECTION_SAID[against];
    }
  }
  // A bracket ends the link's text or starts another one, so `[a]b](id)` is drawn
  // as literal text with no link in it and nothing to say it failed. The toolbar's
  // Link button escapes them; this refuses instead, because the words are about to
  // become a record's title as well, and `a\]b` is not a title anybody typed.
  // Outside code: a bracket between backticks is the text it is, there too.
  if (/[[\]]/.test(block.slice(from - head, to - head))) return SELECTION_SAID.bracket;
  return '';
}

// What a record made of these words is called: the words, without the marks
// that make them bold or code or a heading, and with every run of spaces and
// newlines one space — `**Port** the   transport` is `Port the transport`. Only
// the box's first answer: the title is editable in the form like any other.
//
// An underscore goes only at the edge of a word, because `snake_case` is a word
// and `_italic_` is a mark.
function selectionTitle(source) {
  return source
    .split('\n').map(line => line.replace(SELECTION_MARK, '')).join(' ')
    .replace(/\*+|~~|`+/g, '')
    .replace(/(?<![\p{L}\p{N}])_+|_+(?![\p{L}\p{N}])/gu, '')
    .replace(/\s+/g, ' ')
    .trim();
}

// `about` is the server's: the record being edited, the kinds this plan has
// (`Config.allows`, the only kinds the create route takes) and every record a
// new one could be filed under. `page` is the two things this needs of the page
// around it: whether a session is open now, and the commit it was rendered at.
function attachSelectionMenu(surface, about, page) {
  // `rows` answers about the edited record and the records the parent picker
  // offers, and that is every id this host is ever asked about: the menu is
  // opened on the edited record, and a parent's title is asked by the card.
  const rows = new Map(about.holders.map(row => [row.id, row]));
  rows.set(about.id, about);

  // The selection this menu was opened on, read when it opened and never again:
  // by the time a kind is chosen the reader's focus is in the menu, and Ace dims
  // its selection while a textarea keeps one — but "what was selected when you
  // pressed" is the question, and only this answers it after the press.
  // `{from, to, source, range}`, where `range` is the room's `mark` of the same
  // words, or `null` when there is no room to follow them through.
  let pick = null;

  // **The record is made at once, and the link is written after it, in the
  // session.** Holding the create until the session is saved would mean writing
  // a link to an id the server has not handed out. So Save in the form commits
  // the record, on its own, and this is what happens when it lands: the words
  // become `[words](id)` as an ordinary edit in the open session — one undo
  // step, typed into the room like any other, and committed with the document.
  //
  // **Unless the words are not what they were.** Somebody in the room can edit
  // or delete them while the form is open, and so can the person who opened it.
  // The room follows the range through every edit; without a room the words are
  // looked for where they were. Either way, if the text there now is not the
  // text selected, the record is still made and nothing is written: a link
  // around somebody else's sentence is worse than no link, and the receipt names
  // the id so it can be linked by hand.
  //
  // Focus is already back in the editor — `popDone` hands it to whatever had it
  // when the menu opened — and the receipt goes to the live region as well as
  // the screen, because `announce` is both.
  const linked = (answer, chosen) => {
    const at = (chosen.range && chosen.range()) || chosen;
    if (!page.editing())
      return `Created ${answer.id}. The edit was closed, so it wasn't linked.`;
    if (surface.text().slice(at.from, at.to) !== chosen.source)
      return `Created ${answer.id}. The text you selected changed, so it wasn't linked.`;
    surface.splice(at.from, at.to, `[${chosen.source}](${answer.id})`);
    // What a keystroke would have told the form's unsaved count. The textarea's
    // splice is `execCommand`, which fires its own `input`; Ace writes through its
    // own document and fires none.
    if (surface.el.tagName !== 'TEXTAREA')
      surface.el.dispatchEvent(new Event('input', {bubbles: true}));
    return `Created ${answer.id} and linked it.`;
  };

  const kinds = () => about.kinds.map(kind => ({
    kind: 'from-selection-' + kind, text: popHuman(kind),
    // `stays`, because this run fills the box with a form; see `popRan`.
    stays: true,
    run: () => {
      const chosen = pick;
      // Filed under the record being edited where this kind may be, because the
      // words were written there — as an answer already in the box and NOT as
      // the form's `parent`, which is what locks one: `New child ▸` locks its
      // parent because choosing it again is the gesture said twice, and here
      // nobody has chosen anything yet. No dependency either way, and an empty
      // body.
      const values = {title: selectionTitle(chosen.source)};
      if (((POP_SCHEMA.child_kinds || {})[about.kind] || []).includes(kind))
        values.parent = about.id;
      popForm({
        mode: 'new', kind: kind, values: values,
        label: `New ${popHuman(kind).toLowerCase()} from the selection`,
        verb: `Create ${popHuman(kind).toLowerCase()}`,
        landed: answer => linked(answer, chosen),
      });
    },
  }));

  // **The item, and nothing but it.** `items` replaces the standard list rather
  // than adding to it — see the host contract in `pop.py` for why `Status ▸`,
  // `Edit…` and `Delete…` have no business on this page. A selection that cannot
  // become a link is the same item refused, with the reason on it: an item that
  // vanished would teach nothing about why.
  const host = {
    may: () => true,
    rows: id => rows.get(id) || null,
    all: () => about.holders,
    items: () => {
      const item = {kind: 'from-selection', text: 'New record from selection'};
      const why = pick ? selectionRefusal(surface.text(), pick.from, pick.to)
                       : 'Select the words to make a record of first.';
      if (why) item.why = why; else item.items = kinds;
      return [item];
    },
    // **A base of its own, which the create moves and nothing else reads.** The
    // page's `base_commit` is what this record's own save is compared against,
    // and a create advancing it would move the page past commits it never saw:
    // somebody else's change to this record, then this create, then the page's
    // Save sent against the create's commit — which writes over theirs with no
    // conflict. A new file cannot collide with anything, so the create needs no
    // newer base than the page has.
    base: () => ({value: page.base()}),
  };

  // Registered while a session is open and not otherwise, so a reader of the
  // record — or a writer who has not opened an edit — has the browser's own
  // menu everywhere on the page. A form already open stays registered to its
  // host until it is left, because the form asks the host for the parent's
  // title and for what it could be filed under.
  const session = open => {
    if (open) { popServes(host); return; }
    popClose();
    if (!POP_FORM) popServes(null);
  };
  addEventListener('openproj:session', event => session(event.detail));
  session(page.editing());

  // --- the gesture ---------------------------------------------------------
  //
  // **A selection that existed BEFORE the press**, and that is the whole rule.
  // On macOS a right-click on a word in a textarea selects that word before
  // `contextmenu` fires, so a selection read then would take the browser's menu
  // — and its spelling suggestions — away from nearly every right-click anybody
  // makes in the editor. So the selection is read on `pointerdown`, which runs
  // before the browser does anything with the press, and the menu is ours only
  // when that selection was not empty and the press left it as it was.
  //
  // **Every `pointerdown`, whichever button.** A Ctrl+click on a Mac and a
  // long-press on Android both open a context menu off the PRIMARY button, and
  // reading only a right press took them for the keyboard — which skipped the
  // check above and the Shift escape, and put this menu over the word the click
  // had just selected. The keyboard is the one path with no press since its own
  // keydown.
  //
  // Capture phase on the surface's own element, because on Ace the press lands
  // on its content and the menu event on its hidden input, both inside it — and
  // the listener has to have run before Ace's own does. Only `preventDefault`,
  // never `stopPropagation`: Ace's `contextmenu` handler is what puts its hidden
  // input back where the caret is after a right press moved it under the
  // pointer, and stopping it would leave Ace believing the mouse was still down.
  let pressed = null;
  surface.el.addEventListener('pointerdown', () => { pressed = surface.caret(); }, true);
  surface.el.addEventListener('keydown', () => { pressed = null; }, true);
  surface.el.addEventListener('contextmenu', event => {
    const press = pressed;
    pressed = null;
    if (POP_HOST !== host) return;
    // Shift+F10 is the keyboard path, so its Shift is not the pointer's way to
    // the browser's menu.
    const keyboard = press === null;
    if (!keyboard && theBrowsersMenu(event)) return;
    const now = surface.caret();
    if (now.from === now.to) return;
    if (!keyboard && (press.from !== now.from || press.to !== now.to)) return;
    // A right-click while a form is open does nothing — `popMenu` says why — and
    // must not take away the words that form's link is waiting on.
    if (POP_FORM) { event.preventDefault(); return; }
    const text = surface.text();
    const {from, to} = selectionPicked(text, now.from, now.to);
    pick = {from, to, source: text.slice(from, to),
            range: typeof COEDIT === 'undefined' ? null : COEDIT.mark(from, to)};
    // Beside the caret for the keyboard, where `popAt` would otherwise measure
    // the focused element: on Ace that is a two-pixel input already at the caret,
    // and on the textarea it is the whole box, whose foot can be below the window.
    let x = event.clientX, y = event.clientY;
    if (keyboard && surface.caretBox) {
      const box = surface.caretBox();
      x = box.left;
      y = box.bottom;
    } else if (keyboard) {
      const box = surface.el.getBoundingClientRect();
      x = box.left + 8;
      y = Math.max(8, Math.min(box.top + 8, innerHeight - 8));
    }
    if (popMenu(x, y, about.id)) event.preventDefault();
  }, true);
}
</script>
"""
)
