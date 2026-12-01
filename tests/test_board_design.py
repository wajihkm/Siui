"""The board's design, held to what it promises a reader with tired eyes: colours that can be read on what they stand
on, no text under thirteen pixels, a typeface that ships with the plugin and its licence, the world in hand first, an
empty board that says how to start, and a narrow window that shows the whole of it.

The first class reads the page's own rules and the shipped universes, and needs nothing. The second opens the page
in a headless browser, as `test_board_page.py` does, and is skipped with no browser.

    python3 -m unittest discover -s tests -v
"""
import copy
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hostile  # noqa: E402
from test_board_page import BROWSER, LEAVE, PAGE, walk_page  # noqa: E402

FONTS = os.path.join(os.path.dirname(PAGE), "fonts")
UNIVERSES = os.path.join(hostile.BOARD, "universes")


def page_text():
    with open(PAGE, encoding="utf-8") as handle:
        return handle.read()


def tokens(text, scheme, own=None):
    """The colours of one scheme: the page's first `:root` block, with the dark block laid over it for dark, and
    over both a universe's own colours (`own`) with what the page makes of them: a set with an accent of its own
    has what is finished in that accent and what is at work now in its second colour."""
    def block(head):
        at = text.index(head)
        body = text[text.index("{", at) + 1:text.index("}", at)]
        return dict((name, value.strip()) for name, value in re.findall(r"(--[a-z-]+)\s*:\s*([^;]+);", body))

    found = block("  :root {")
    if scheme == "dark":
        found.update(block('  :root[data-scheme="dark"] {'))
    if own:
        found.update(own)
        if "--accent" in own and "--done" not in own:
            found["--done"] = "var(--accent)"
        if "--accent" in own and "--out" in own and "--now" not in own:
            found["--now"] = "var(--out)"

    def settle(value, depth=0):
        inner = re.fullmatch(r"var\((--[a-z-]+)\)", value)
        return settle(found[inner.group(1)], depth + 1) if inner and depth < 5 else value

    return {name: settle(value) for name, value in found.items()}


def luminance(colour):
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one, other):
    a, b = sorted((luminance(one), luminance(other)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def mixed(colour, ground, share):
    """`color-mix(in srgb, colour share, ground)`, as the browser works it out."""
    pairs = zip((int(colour[i:i + 2], 16) for i in (1, 3, 5)), (int(ground[i:i + 2], 16) for i in (1, 3, 5)))
    return "#%02x%02x%02x" % tuple(round(a * share + b * (1 - share)) for a, b in pairs)


def universes():
    for name in sorted(os.listdir(UNIVERSES)):
        if name.endswith(".json"):
            with open(os.path.join(UNIVERSES, name), encoding="utf-8") as handle:
                yield name[:-5], json.load(handle)


class Rules(unittest.TestCase):
    def test_every_colour_can_be_read_on_what_it_stands_on(self):
        text = page_text()
        # What is written in each colour, what it is written on, and how far apart the two must be: 7 for the text
        # a person reads at length, 4.5 for every other text, 3 for a line or a mark that is no text.
        pairs = (("--text", "--bg", 7), ("--text", "--panel", 7), ("--dim", "--bg", 4.5), ("--dim", "--panel", 4.5),
                 ("--accent", "--panel", 4.5), ("--accent", "--bg", 4.5), ("--text", "--accent-soft", 7), ("--accent", "--accent-soft", 4.5),
                 ("--out", "--panel", 4.5), ("--out", "--bg", 4.5), ("--warn", "--warn-bg", 4.5), ("--warn", "--panel", 4.5),
                 ("--bug", "--panel", 4.5), ("--bug", "--bg", 4.5), ("--dash", "--panel", 3), ("--dash", "--bg", 3),
                 # The two roles, whatever colour a universe gives them: what is finished, and what is at work now.
                 ("--done", "--panel", 4.5), ("--done", "--bg", 4.5), ("--now", "--panel", 4.5), ("--now", "--bg", 4.5),
                 # What is written on a ground of the accent, of the done colour or of the one for now: a button's word, a tick.
                 ("--on-accent", "--accent", 4.5), ("--on-done", "--done", 4.5), ("--on-done", "--out", 4.5), ("--on-accent", "--now", 4.5))
        # The soft ground of a set that brings its own accent is made of that accent, by the page.
        share = re.search(r"root\.setProperty\('--accent-soft', 'color-mix\(in srgb, var\(--accent\) (\d+)%, var\(--panel\)\)'\)", text)
        self.assertTrue(share, "the page no longer makes a set's soft ground of its accent")
        # A status word's colour, as the page mixes it; and no tint under such a word is stronger than 14%.
        inked = re.findall(r"\{ color: color-mix\(in srgb, var\(--(?:tone, var\(--dash\)|now|wait)\) (\d+)%, var\(--text\)\); \}", text)
        self.assertEqual(inked, ["70", "70", "70"], "the rules that draw a word in a tone toward the text's colour")
        ink_share = 0.70
        self.assertEqual([share_ for share_ in re.findall(r"background: color-mix\(in srgb, var\(--(?:tone|now|wait)[^)]*\)?\) (\d+)%, var\(--panel\)\)", text) if int(share_) > 14], [])
        seen, seen_words = 0, 0
        for name, universe in universes():
            for scheme in ("light", "dark"):
                own = (universe.get("palette") or {}).get(scheme) or {}
                found = tokens(text, scheme, own)
                if "--accent" in own and "--accent-soft" not in own:
                    found["--accent-soft"] = mixed(found["--accent"], found["--panel"], int(share.group(1)) / 100)
                for ink, ground, least in pairs:
                    for token in (ink, ground):
                        self.assertRegex(found[token], r"^#[0-9a-f]{6}$", f"{name} {scheme} {token}")
                    self.assertGreaterEqual(contrast(found[ink], found[ground]), least, f"{name}, {scheme}: {ink} {found[ink]} on {ground} {found[ground]}")
                    seen += 1
                # Done and now are told apart by more than a shade, and waiting is "now".
                apart = sum((int(found["--done"][i:i + 2], 16) - int(found["--now"][i:i + 2], 16)) ** 2 for i in (1, 3, 5)) ** 0.5
                # Never one colour for both. (Cloud, Garden and Sea bring a blue or a green with a teal beside it: near, as
                # their makers drew them; there the tick, the ring and the words tell the two apart.)
                self.assertGreater(apart, 50, f"{name}, {scheme}: done {found['--done']} and now {found['--now']} are too close to tell apart")
                self.assertEqual(found["--wait"], found["--now"])
                # A word in a tone on a tint of that tone (a status pill, the chat's state): the word is the tone drawn
                # toward the text's colour, and it holds 4.5 to 1 on the strongest tint the page uses.
                for tone in ("--done", "--now", "--dash", "--warn"):
                    word, tint = mixed(found[tone], found["--text"], ink_share), mixed(found[tone], found["--panel"], 0.14)
                    self.assertGreaterEqual(contrast(word, tint), 4.5, f"{name}, {scheme}: a word in {tone} on its own tint ({word} on {tint})")
                    seen_words += 1
                # A colour a universe brings for one kind of mark (--k-...) is a drawing's colour: 3 to 1 on its grounds.
                for token in sorted(key for key in own if key.startswith("--k-")):
                    for ground in ("--panel", "--bg"):
                        self.assertGreaterEqual(contrast(own[token], found[ground]), 3, f"{name}, {scheme}: {token} {own[token]} on {ground}")
                if name == "classic":
                    # The page's own look: a quiet green for done, the accent for now.
                    self.assertEqual((found["--done"], found["--now"]), (found["--out"], found["--accent"]))
                else:
                    # A universe's own look: what is finished wears its colour, what is at work its second one.
                    self.assertEqual((found["--done"], found["--now"]), (found["--accent"], found["--out"]), name)
        self.assertEqual(seen, 12 * 2 * len(pairs), "not every shipped universe was read")
        self.assertEqual(seen_words, 12 * 2 * 4)

    def test_nothing_is_written_in_plain_white_on_a_colour_of_the_theme(self):
        # White on the accent reads in light and not in dark, where the accent is a light colour: the rules name the
        # colour that goes ON the accent, and the theme gives it per scheme.
        style = page_text().split("<style>", 1)[1].split("</style>", 1)[0]
        wrong = [rule.strip()[:90] for rule in re.findall(r"[^{}]+\{[^{}]*\}", style)
                 if re.search(r"background(?:-color)?:\s*var\(--(?:accent|wait|out|done)\)", rule) and re.search(r"(?<![-\w])color:\s*(?:#fff\b|#ffffff\b|white\b)", rule)]
        self.assertEqual(wrong, [])
        self.assertNotIn('fill="#fff" text-anchor="middle">✓', page_text())

    def test_the_legend_names_what_is_drawn(self):
        text = page_text()
        legend = text[text.index("'<h3>Colours</h3>'"):]
        legend = legend[:legend.index("';") + 2]
        rows = re.findall(r'background:var\((--[a-z]+)\);animation:none"></i></span><span class="n">([^<]+)</span><span class="g">([^<]+)</span>', legend)
        self.assertEqual([token for token, _, _ in rows], ["--done", "--now", "--warn", "--dash"])
        meaning = {token: words for token, _, words in rows}
        self.assertIn("finished", meaning["--done"])
        self.assertIn("you are here", meaning["--now"])
        self.assertIn("waiting", meaning["--now"])
        # No colour by name: another universe draws the same meanings in other colours.
        self.assertEqual(re.findall(r"\b(?:Blue|Green|Purple|Amber|Grey)\b", legend), [])

    def test_the_typeface_ships_with_the_plugin_and_its_licence(self):
        text = page_text()
        named = re.findall(r'@font-face \{[^}]*?url\("([^"]+)"\)', text)
        self.assertEqual(len(named), 2, "the page names two files of its typeface")
        for address in named:
            self.assertRegex(address, r"^/fonts/[a-z0-9-]{1,80}\.woff2$")
            with open(os.path.join(FONTS, address.rsplit("/", 1)[1]), "rb") as handle:
                self.assertEqual(handle.read(4), b"wOF2", address)
        # Nothing of the page comes from another machine: no face, no sheet, no script.
        self.assertEqual(re.findall(r"""(?:src|href)\s*=\s*["']https?://|url\(\s*["']?https?://|@import""", text), [])
        with open(os.path.join(FONTS, "OFL.txt"), encoding="utf-8") as handle:
            licence = handle.read()
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", licence)
        self.assertIn("Atkinson Hyperlegible Next", licence)
        self.assertEqual(sorted(os.listdir(FONTS)), ["OFL.txt"] + sorted(address.rsplit("/", 1)[1] for address in named), "a file in the fonts folder the page does not use")
        # The system's face stands behind it, for a script the files do not hold and for a reader who asks for it.
        self.assertRegex(text, r'--font: "Atkinson Hyperlegible Next", var\(--font-system\);')
        # A reader's choice of the system's face is in force before the first paint, as the colour scheme is.
        first = re.findall(r"<script>(.*?)</script>", text, re.S)[0]
        self.assertIn("localStorage.getItem('siui.font') === 'system'", first)

    def test_no_rule_sets_text_under_thirteen_pixels(self):
        # The walk in a browser reads the sizes of what one record draws; the rules are read here, for what it does not.
        style = page_text().split("<style>", 1)[1].split("</style>", 1)[0]
        sizes = re.findall(r"font-size:\s*([0-9.]+)px", style) + re.findall(r"font:\s*(?:[a-z0-9]+\s+)*?([0-9.]+)px", style)
        self.assertGreater(len(sizes), 60, "the rules were not read")
        self.assertEqual([size for size in sizes if float(size) < 13], [])

    def test_the_worlds_icons_are_one_set_in_one_colour(self):
        text = page_text()
        block = text[text.index("const BASE_WORLD_ICONS = {"):text.index("let WORLD_ICONS")]
        icons = dict(re.findall(r"^\s+(\w+): \{ name: '[^']+', svg: '(.*)' \},$", block, re.M))
        self.assertEqual(len(icons), 15, sorted(icons))
        for kind, drawing in icons.items():
            # One colour, the one of the words it stands beside or of the world's state; cuts in the ground's colour.
            self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(", drawing), [], f"{kind} carries a colour of its own")
            painted = set(re.findall(r'(?:fill|stroke)="([^"]+)"', drawing))
            self.assertLessEqual(painted, {"currentColor", "var(--ground)", "none"}, kind)
            self.assertIn("currentColor", painted, kind)
            # Nothing thinner than 2 units of the 24 grid: a stroke that is a line of the drawing, not a softened corner.
            for width in re.findall(r'fill="none" stroke="[^"]+" stroke-width="([0-9.]+)"', drawing) + re.findall(r'<path d="M[^"]*" stroke="[^"]+" stroke-width="([0-9.]+)"', drawing):
                self.assertGreaterEqual(float(width), 2, f"{kind} has a line of {width}")
        # Every kind the rule can name has a drawing, and the fallback too.
        named = re.findall(r"^\s+\['(\w+)', /\^", text[text.index("const WORLD_KINDS = ["):text.index("const worldIconOf")], re.M)
        self.assertEqual(len(named), 13)
        self.assertLessEqual(set(named) | {"adhoc", "side"}, set(icons))
        self.assertEqual(set(named) | {"adhoc", "side"}, set(icons), "a drawing no world can ever wear")

    def test_the_software_universe_draws_in_the_themes_colours_and_holds_at_small_sizes(self):
        with open(os.path.join(UNIVERSES, "software.json"), encoding="utf-8") as handle:
            software = json.load(handle)
        glyphs = software["glyphs"]
        self.assertEqual(sorted(glyphs), sorted(["enemy", "powerup", "powerup-big", "challenge", "check", "pipe", "checkpoint", "boss", "flag", "start", "swords", "skip", "queue", "side", "abandoned"]))
        # Its epics wear the plain set every universe falls back on: nine pages with a small badge told nothing apart.
        self.assertNotIn("worlds", software)
        # So do the worlds of every other shipped universe: each drew one motif nine times with a badge of 7 px, and
        # at the size the strip shows them no kind could be told from another.
        for name, universe in universes():
            self.assertNotIn("worlds", universe, f"{name} brings world icons of its own again")
        for kind, drawing in glyphs.items():
            # A colour of the theme or of the universe's own palette, never one written into the drawing: it follows light and dark.
            self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(", drawing), [], f"{kind} carries a colour of its own")
            for name in set(re.findall(r"var\((--[a-z-]+)\)", drawing)):
                if name.startswith("--k-"):
                    for scheme in ("light", "dark"):
                        self.assertIn(name, software["palette"][scheme], f"{kind} names {name}, which the {scheme} palette does not give")
                else:
                    self.assertIn(name, ("--bug", "--out", "--warn", "--accent", "--dim", "--ground"), kind)
            # Nothing thin: a line of the drawing is 2 units of the 24 grid or more (a stroke on a filled shape only softens its corners).
            for width in re.findall(r'fill="none" stroke="[^"]+" stroke-width="([0-9.]+)"', drawing):
                self.assertGreaterEqual(float(width), 2, f"{kind} has a line of {width}")
        # Two things, two drawings: a queued task was the side quests' tray.
        self.assertEqual(len(set(glyphs.values())), len(glyphs), "two kinds share one drawing")

    def test_every_universe_has_its_words_for_the_statuses_and_its_voice(self):
        # The classic look speaks the page's own words; every other set brings all of its own, so none falls back
        # to plain words half-way through a sentence in its voice.
        statuses = {"not-started", "planned", "here", "in-progress", "done", "abandoned"}
        voice = {"newCard", "waiting", "yourTurn", "building", "emptyStage", "answered", "dismissed", "here", "turn", "ready"}
        seen = 0
        for name, universe in universes():
            if name == "classic":
                continue
            seen += 1
            self.assertEqual(set(universe.get("statuses") or {}), statuses, name)
            self.assertEqual(set(universe.get("voice") or {}), voice, name)
            for word in list(universe["statuses"].values()) + list(universe["voice"].values()):
                self.assertTrue(isinstance(word, str) and 0 < len(word) <= 48 and "<" not in word, f"{name}: {word!r}")
        self.assertEqual(seen, 11)

    def test_what_the_page_keeps_is_under_the_plugins_name_and_older_choices_move(self):
        text = page_text()
        first = re.findall(r"<script>(.*?)</script>", text, re.S)[0]
        self.assertIn("name.indexOf('game-board.') === 0", first, "choices kept under the first name are no longer carried over")
        self.assertEqual(re.findall(r"getItem\('game-board|setItem\('game-board", text), [], "the page still keeps something under the first name")
        self.assertGreaterEqual(len(re.findall(r"'siui\.(?:scheme|run|selected\.|now|nowmode|sound|font)'", text)), 14)

    def test_the_page_never_glides_for_a_reader_who_asked_for_less_motion(self):
        text = page_text()
        # Every move of the page asks how to move; none says "smooth" by itself.
        self.assertEqual(re.findall(r"behavior:\s*'smooth'", text), [])
        self.assertGreaterEqual(len(re.findall(r"behavior: glide\(\)", text)), 7)
        self.assertIn("const glide = () => (lessMotion() ? 'auto' : 'smooth');", text)

    def test_the_page_names_one_command(self):
        self.assertEqual(re.findall(r"/game\b", page_text()), [], "the page still names the command by its old name")

    def test_the_sections_stand_in_the_markup_as_they_stand_on_the_page(self):
        # The keyboard walks the markup: an order made by a rule alone would send it from the top to the bottom and back.
        text = page_text()
        read = text[text.index('<div class="read">'):text.index('<aside class="now">')]
        self.assertEqual(re.findall(r'<(?:nav|section) id="([a-z]+)"', read), ["worldstrip", "map", "stage", "panel", "roadmap"])
        style = text.split("<style>", 1)[1].split("</style>", 1)[0]
        self.assertEqual(re.findall(r"#(?:worldstrip|map|stage|panel|roadmap)\s*\{[^}]*\border:", style), [])


# Waits for the board to be drawn: a card's options, or the welcome of an empty board.
READY = """
  for (let i = 0; i < 80 && !document.querySelector('#card .option, #map.welcome'); i += 1) await sleep(100);
  await sleep(600);
  const press = el => el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
  const shows = el => !!el && el.getClientRects().length > 0;
  // A pause in real time: `sleep` counts on the browser's test clock, which stands still while a request is out, so a
  // request the test's server holds lets real time pass. What a dialog's closing sets off comes in real time: a
  // test waits for it with `until`, for up to ten seconds, and never by counting sleeps.
  const realTime = ms => fetch('/wait?ms=' + ms, { cache: 'no-store' }).then(() => undefined, () => undefined);
  const until = async (isSo, tries = 100) => { for (let i = 0; i < tries && !isSo(); i += 1) await realTime(100); return !!isSo(); };
  const unfold = async () => { document.querySelectorAll('details:not([open])').forEach(d => { d.open = true; }); await sleep(180); };
  /** Goes through every world of the strip and the first stages of each, every fold open, calling `look(where)` at each stop. */
  const everywhere = async look => {
    look('load'); await unfold(); look('load, unfolded');
    const fold = document.querySelector('#worldstrip [data-fold]');
    if (fold) { press(fold); await sleep(300); }
    const runs = [...document.querySelectorAll('#worldstrip .wchip[data-run]')].map(b => b.dataset.run);
    for (const run of runs) {
      press(document.querySelector(`#worldstrip .wchip[data-run="${CSS.escape(run)}"]`)); await sleep(350);
      await unfold(); look(run);
      const stops = document.querySelectorAll('#map .stop').length;
      for (let i = 0; i < stops && i < 6; i += 1) { const stop = document.querySelectorAll('#map .stop')[i]; if (!stop) break; press(stop); await sleep(250); await unfold(); look(`${run}, stage ${i}`); }
    }
    return runs.length;
  };
  /** Notes every text under thirteen pixels as it is shown: a drawing shown smaller than it was drawn shows its text smaller too. */
  const small = [], smallKnown = new Set();
  let read = 0;
  const sizes = where => {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (!n.nodeValue.trim()) continue;
      const el = n.parentElement;
      if (!el || el.closest('script, style, title, #hostile-result, .sr') || !el.getClientRects().length) continue;
      let size = parseFloat(getComputedStyle(el).fontSize);
      if (el.ownerSVGElement && el.getScreenCTM) { const m = el.getScreenCTM(); if (m) size *= Math.hypot(m.a, m.b); }
      read += 1;
      if (size >= 12.95) continue;
      const key = `${el.tagName.toLowerCase()}.${el.getAttribute('class') || ''} in #${(el.closest('[id]') || {}).id}`;
      if (!smallKnown.has(key) && small.length < 25) { smallKnown.add(key); small.push(`${key}: ${size.toFixed(1)} px "${n.nodeValue.trim().slice(0, 24)}" at ${where}`); }
    }
  };
"""


def driver(body):
    return "(async () => {" + LEAVE + "const out = { error: '' }; try {" + READY + body + "} catch (e) { out.error = String((e && e.stack) || e).slice(0, 500); } leave(out); })();"


@unittest.skipUnless(BROWSER, "no Chrome, Chromium or Edge found; set SIUI_TEST_BROWSER")
class Design(unittest.TestCase):
    def classic(self):
        with open(os.path.join(UNIVERSES, "classic.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def honest(self):
        state = hostile.base_state()
        state["config"]["theme"]["universe"] = "classic"
        return state

    def empty(self, packs=()):
        state = self.honest()
        state["record"] = {"format": 1, "runs": [], "events": []}
        state["card"], state["packs"], state["chat"] = None, list(packs), []
        state["status"] = {"state": "idle", "detail": "", "at": 1760000000000, "mode": "on", "model": "a model"}
        return state

    def look(self, body, state=None, **more):
        seen, board = walk_page(BROWSER, state or self.honest(), self.classic(), budget=more.pop("budget", 30000), driver=driver(body), **more)
        self.assertEqual(seen["error"], "", seen)
        return seen, board

    def test_the_world_in_hand_comes_first(self):
        seen, _ = self.look("""
          const top = id => { const el = document.getElementById(id); return shows(el) ? Math.round(el.getBoundingClientRect().top + scrollY) : null; };
          out.order = ['worldstrip', 'map', 'stage', 'panel', 'roadmap'].map(top);
          const chips = () => [...document.querySelectorAll('#worldstrip .wchip[data-run]')].map(b => b.dataset.run + (b.getAttribute('aria-current') === 'true' ? ' here' : '') + (b.classList.contains('planned') ? ' planned' : ''));
          out.closed = chips();
          const fold = () => document.querySelector('#worldstrip [data-fold]');
          out.fold = fold().textContent.trim();
          out.foldSays = [fold().getAttribute('aria-expanded')];
          press(fold()); await sleep(400);
          out.open = chips();
          out.foldSays.push(fold().getAttribute('aria-expanded'));
          press(document.querySelector('#worldstrip .wchip[data-run="demo/world-1"]')); await sleep(500);
          out.picked = chips();
          out.stage = (document.querySelector('#panel .stephead .lvl') || {}).textContent;
          // The fold closes with a world of its own in hand: that one stays in sight beside it, the others go.
          press(fold()); await sleep(400);
          out.shut = chips();
          out.foldSays.push(fold().getAttribute('aria-expanded'));
          // And it opens again, on every world that is over.
          press(fold()); await sleep(400);
          out.again = chips();
          out.foldSays.push(fold().getAttribute('aria-expanded'));
          out.add = document.querySelector('#worldstrip [data-new]').textContent.trim();
        """)
        self.assertNotIn(None, seen["order"], "a section of the board is not drawn")
        self.assertEqual(seen["order"], sorted(seen["order"]), "the worlds' strip, the map, the stage, the step, then the roadmap")
        self.assertEqual(seen["closed"], ["demo/world-2 here", "pack:world-4-page planned", "pack:release planned", "demo/side"])
        self.assertRegex(seen["fold"], r"^2 finished or abandoned")
        self.assertEqual(seen["foldSays"], ["false", "true", "false", "true"])
        self.assertEqual(seen["open"][:2], ["demo/world-1", "demo/world-3"])
        self.assertIn("demo/world-1 here", seen["picked"])
        self.assertNotIn("demo/world-2 here", seen["picked"])
        self.assertRegex(seen["stage"], r"^1-")
        self.assertEqual(seen["shut"][0], "demo/world-1 here", "the world in hand left the strip when its fold closed")
        self.assertNotIn("demo/world-3", seen["shut"], "the fold does not close while a world of its own is in hand")
        self.assertEqual(len(seen["shut"]), len(seen["closed"]) + 1)
        self.assertEqual(seen["again"][:2], ["demo/world-1 here", "demo/world-3"])
        self.assertEqual(seen["add"], "+ New world")

    def test_a_world_wears_the_icon_of_its_kind(self):
        # A pack's name, and the icon its world wears. The last four are names that hold a kind's letters inside
        # another word: "build" in rebuild, "ui" in quickly, "test" in latest, "lock" in clock, "port" in portfolio.
        kinds = (("world-1-scaffold", "blocks"), ("init-laravel-proj", "blocks"), ("hardening", "shield"), ("world-4-theme", "palette"),
                 ("world-7-main-project-style", "palette"), ("world-5-ux", "cursor"), ("world-6-extra-ui-features", "cursor"), ("security-review", "magnifier"),
                 ("world-3-test", "flask"), ("privacy_and_auth", "lock"), ("world-13-release", "rocket"), ("world-9-forks", "branch"),
                 ("world-14-support-copilot-plugins", "puzzle piece"), ("world-15-windows", "screen"), ("write-the-docs", "page"), ("polish", "plant"),
                 ("ad-hoc", "bolt"), ("rebuild-quickly", "bolt"), ("latest-contest", "bolt"), ("blockchain-clock", "bolt"), ("portfolio-shipping", "bolt"))
        state = self.honest()
        for at, (pack, _) in enumerate(kinds):
            world = 10 + at
            state["record"]["runs"].append({"id": f"demo/world-{world}", "target": "demo", "pack": pack, "world": world, "startedAt": "2026-10-12", "finishedAt": "2026-10-13",
                                            "levels": {f"{world}-1": "done"}, "levelTitles": {f"{world}-1": "One"}, "levelCounts": {f"{world}-1": 1}, "plan": [], "decisions": []})
        seen, board = self.look("""
          press(document.querySelector('#worldstrip [data-fold]')); await sleep(400);
          const worn = el => ((el.querySelector('svg title') || {}).textContent || '');
          out.chips = [...document.querySelectorAll('#worldstrip .wchip[data-run]')].map(b => [b.dataset.run, worn(b)]);
          // In the strip the icon takes the colour of its place: dim, and the accent on the world in hand.
          const tone = b => getComputedStyle(b.querySelector('.ico')).color;
          const probe = name => { const i = document.createElement('i'); i.style.color = `var(${name})`; document.body.appendChild(i); const c = getComputedStyle(i).color; i.remove(); return c; };
          out.tones = [tone(document.querySelector('#worldstrip .wchip.here')) === probe('--accent'), tone(document.querySelector('#worldstrip .wchip:not(.here)[data-run]')) === probe('--dim')];
          // On the roadmap the colour and the ground are written into the drawing, so it stands alone in an export.
          const tiles = [...document.querySelectorAll('#roadmap .tile[data-run]')];
          out.tiles = tiles.length;
          out.icons = tiles.filter(t => t.querySelector('.wicon')).length;
          out.loose = tiles.filter(t => /currentColor|var\(--ground\)/.test((t.querySelector('.wicon') || t).innerHTML)).length;
          out.side = worn(document.querySelector('#worldstrip .wchip[data-run="demo/side"]'));
          press(document.querySelector('#exportMenu > summary')); await sleep(200);
          press(document.querySelector('[data-export="svg"]'));
          for (let i = 0; i < 40 && !document.getElementById('toast').classList.contains('show'); i += 1) await sleep(100);
          await sleep(300);
        """, state=state, budget=40000)
        worn = dict(seen["chips"])
        for at, (pack, icon) in enumerate(kinds):
            self.assertEqual(worn.get(f"demo/world-{10 + at}"), icon, pack)
        self.assertEqual(seen["side"], "signpost")
        self.assertEqual(seen["tones"], [True, True], "the strip's icons do not take the colour of their place")
        self.assertGreater(seen["tiles"], 20)
        self.assertEqual(seen["icons"], seen["tiles"], "a tile without its world's icon")
        self.assertEqual(seen["loose"], 0, "a tile's icon leaves its colour to the page: an export would lose it")
        poster = board.exports.get("svg", "")
        self.assertIn("<svg", poster)
        # The poster is that drawing, copied: no colour of it is left for a page to give (a mark that says "the colour
        # of my group" has its group's colour written beside it, and is not one of the worlds' icons).
        self.assertEqual(re.findall(r"var\(--|color-mix\(", poster), [], "the exported roadmap leans on the page for a colour")

    def test_a_universe_keeps_its_own_colour_for_what_is_finished(self):
        look = """
          const probe = name => { const i = document.createElement('i'); i.style.color = `var(${name})`; document.body.appendChild(i); const c = getComputedStyle(i).color; i.remove(); return c; };
          // A tile's own tone is the colour of its name (its outline is the accent while the tile is the one picked).
          const body = run => getComputedStyle(document.querySelector(`#roadmap .tile[data-run="${run}"] text`)).fill;
          out.universe = document.documentElement.dataset.universe;
          out.tokens = { accent: probe('--accent'), out: probe('--out'), done: probe('--done'), now: probe('--now'), wait: probe('--wait') };
          out.finished = body('demo/world-1'); out.here = body('demo/world-2');
          const stops = [...document.querySelectorAll('#map .stop .mark')].map(m => getComputedStyle(m).stroke);
          out.stops = [...new Set(stops)];
          out.hereMark = getComputedStyle(document.querySelector('#map .here-mark polygon') || document.body).fill;
          out.pill = getComputedStyle(document.querySelector('#card .waitline') || document.body).color;
        """
        for name in ("classic", "fire", "space"):
            with open(os.path.join(UNIVERSES, f"{name}.json"), encoding="utf-8") as handle:
                universe = json.load(handle)
            state = self.honest()
            state["config"]["theme"]["universe"] = name
            seen, _ = walk_page(BROWSER, state, universe, budget=30000, driver=driver(look))
            self.assertEqual(seen["error"], "", seen)
            self.assertEqual(seen["universe"], name)
            tokens_ = seen["tokens"]
            self.assertNotEqual(tokens_["accent"], tokens_["out"])
            if name == "classic":
                self.assertEqual((tokens_["done"], tokens_["now"]), (tokens_["out"], tokens_["accent"]))
            else:
                self.assertEqual((tokens_["done"], tokens_["now"]), (tokens_["accent"], tokens_["out"]), f"{name} lost its own colour for what is finished")
            self.assertEqual(tokens_["wait"], tokens_["now"])
            # On the drawings: a finished world in the colour for done, the world at work and the card that waits in the one for now.
            self.assertEqual(seen["finished"], tokens_["done"], name)
            self.assertEqual(seen["here"], tokens_["now"], name)
            self.assertIn(tokens_["done"], seen["stops"], name)
            self.assertEqual(seen["pill"], tokens_["now"], name)

    def test_a_world_picked_on_the_roadmap_is_brought_into_view(self):
        # The roadmap lies under everything else. Picking a world there changes every section above it; left where
        # it was, the window showed whatever the new world's sections happened to put there.
        for width, address in ((1500, None), (800, "/frame?w=800&h=900")):
            more = {"address": address} if address else {}
            seen, _ = self.look("""
              const at = el => Math.round(el.getBoundingClientRect().top);
              const header = Math.round(document.querySelector('header').getBoundingClientRect().bottom);
              out.header = header; out.height = innerHeight;
              out.places = [];
              for (const run of ['demo/world-1', 'demo/world-3', 'pack:release', 'demo/side', 'demo/world-2']) {
                const tile = document.querySelector(`#roadmap [data-run="${CSS.escape(run)}"]`);
                tile.scrollIntoView({ block: 'center' }); await sleep(250);
                const before = scrollY;
                tile.focus();
                press(tile); await sleep(900);
                const here = document.querySelector('#worldstrip .wchip.here');
                out.places.push({ run, moved: scrollY !== before, strip: at(document.getElementById('worldstrip')), map: at(document.getElementById('map')),
                                  chip: here ? here.dataset.run : null, focus: document.activeElement === here });
              }
            """, budget=60000, **more)
            for place in seen["places"]:
                where = f"at {width} px, after {place['run']} was picked on the roadmap"
                self.assertEqual(place["chip"], place["run"], where)
                # The strip stands just under the header, not behind it, and the world's map is in the window.
                self.assertGreaterEqual(place["strip"], seen["header"], f"{where} the worlds' strip is behind the header")
                self.assertLess(place["strip"], seen["header"] + 60, f"{where} the window is not at that world")
                self.assertLess(place["map"], seen["height"] - 100, f"{where} the world's map is out of the window")
                self.assertTrue(place["focus"], f"{where} the keyboard stayed behind on the roadmap")

    def test_every_universe_tells_the_kinds_of_world_apart(self):
        # In each shipped universe the same five worlds wear five different icons, and the side quests the universe's own.
        packs = (("world-1-scaffold", "blocks"), ("hardening", "shield"), ("world-4-theme", "palette"), ("world-13-release", "rocket"), ("world-9-forks", "branch"))
        for name, universe in universes():
            state = self.honest()
            state["config"]["theme"]["universe"] = name
            for at, (pack, _) in enumerate(packs):
                world = 10 + at
                state["record"]["runs"].append({"id": f"demo/world-{world}", "target": "demo", "pack": pack, "world": world, "startedAt": "2026-10-12", "finishedAt": "2026-10-13",
                                                "levels": {f"{world}-1": "done"}, "levelTitles": {f"{world}-1": "One"}, "levelCounts": {f"{world}-1": 1}, "plan": [], "decisions": []})
            seen, _ = walk_page(BROWSER, state, universe, budget=30000, driver=driver("""
              out.universe = document.documentElement.dataset.universe;
              press(document.querySelector('#worldstrip [data-fold]')); await sleep(400);
              const worn = el => ((el.querySelector('svg title') || {}).textContent || '');
              out.chips = [...document.querySelectorAll('#worldstrip .wchip[data-run]')].map(b => [b.dataset.run, worn(b), b.querySelector('svg').innerHTML.length]);
            """))
            self.assertEqual(seen["error"], "", seen)
            self.assertEqual(seen["universe"], name)
            worn = {run: icon for run, icon, _ in seen["chips"]}
            self.assertEqual([worn.get(f"demo/world-{10 + at}") for at in range(len(packs))], [icon for _, icon in packs], name)
            drawn = {run: size for run, _, size in seen["chips"]}
            self.assertGreater(drawn["demo/side"], 60, f"{name}: the side quests have no drawing")

    def test_software_epics_wear_the_plain_set_and_its_marks_are_drawn(self):
        with open(os.path.join(UNIVERSES, "software.json"), encoding="utf-8") as handle:
            software = json.load(handle)
        state = self.honest()
        state["config"]["theme"]["universe"] = "software"
        seen, board = walk_page(BROWSER, state, software, budget=40000, driver=driver("""
          out.universe = document.documentElement.dataset.universe;
          press(document.querySelector('#worldstrip [data-fold]')); await sleep(400);
          out.chips = [...document.querySelectorAll('#worldstrip .wchip[data-run]')].map(b => [b.dataset.run, (b.querySelector('svg title') || {}).textContent || '']);
          out.words = document.querySelector('#worldstrip .wchip.here').textContent.trim();
          // Every drawing of the universe reached the page whole: none was dropped for a shape or a value the page refuses.
          const probe = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
          out.kinds = [probe('--k-test'), probe('--k-release')];
          out.tiles = [...document.querySelectorAll('#roadmap .tile[data-run] .wicon')].length;
          out.loose = [...document.querySelectorAll('#roadmap .tile[data-run] .wicon')].filter(g => /currentColor|var\\(--ground\\)/.test(g.innerHTML)).length;
          press(document.querySelector('#exportMenu > summary')); await sleep(200);
          press(document.querySelector('[data-export="svg"]'));
          for (let i = 0; i < 40 && !document.getElementById('toast').classList.contains('show'); i += 1) await sleep(100);
          await sleep(300);
        """))
        self.assertEqual(seen["error"], "", seen)
        self.assertEqual(seen["universe"], "software")
        worn = dict(seen["chips"])
        self.assertEqual((worn["demo/world-1"], worn["demo/world-2"], worn["demo/world-3"], worn["demo/side"]), ("blocks", "shield", "bolt", "side quests"))
        self.assertIn("Epic 2", seen["words"])
        self.assertEqual(seen["kinds"], ["#0f766e", "#6d28d9"])
        self.assertGreater(seen["tiles"], 3)
        self.assertEqual(seen["loose"], 0)
        poster = board.exports.get("svg", "")
        self.assertIn("<svg", poster)
        self.assertEqual(re.findall(r"var\(--|color-mix\(", poster), [], "the exported backlog leans on the page for a colour")

    def test_choices_kept_under_the_first_name_are_carried_over(self):
        # A browser that chose dark and a world before the renaming: the page is opened again and finds both. (No
        # card waits: a new card takes the page to its own world, which is another matter.)
        state = self.honest()
        state["card"] = None
        state["status"] = {"state": "idle", "detail": "", "at": 1760000000000, "mode": "on", "model": "a model"}
        seen, _ = walk_page(BROWSER, state, self.classic(), budget=40000, driver="(async () => {" + LEAVE + """
          if (!sessionStorage.getItem('test.second')) {
            // The board is drawn first: by then this browser holds the board's key, which the page opened again
            // needs (the key came in the address, and the address no longer has it). Everything else kept here goes.
            for (let i = 0; i < 80 && !document.querySelector('#map svg'); i += 1) await sleep(100);
            await sleep(300);
            sessionStorage.setItem('test.second', '1');
            Object.keys(localStorage).filter(name => name !== 'siui.key').forEach(name => localStorage.removeItem(name));
            localStorage.setItem('game-board.scheme', 'dark');
            localStorage.setItem('game-board.run', 'demo/world-1');
            localStorage.setItem('game-board.selected.demo/world-1', '1-2');
            localStorage.setItem('game-board.sound', 'off');
            localStorage.setItem('game-board.now', 'closed');
            localStorage.setItem('game-board.nowmode', 'float');
            // Many worlds looked at over the months, and other things kept by this address: the move takes every one of the first and none of the second.
            for (let i = 10; i < 40; i += 1) localStorage.setItem('game-board.selected.demo/world-' + i, i + '-1');
            for (let i = 0; i < 12; i += 1) localStorage.setItem('other.' + i, 'kept');
            localStorage.setItem('siui.sound', 'on');
            location.reload();
            return;
          }
          for (let i = 0; i < 80 && !document.querySelector('#map svg'); i += 1) await sleep(100);
          await sleep(500);
          const keys = Object.keys(localStorage).sort();
          leave({ nokey: !document.getElementById('nokey').hidden, held: !!localStorage.getItem('siui.key'),
                  old: keys.filter(k => k.indexOf('game-board.') === 0), scheme: document.documentElement.dataset.scheme,
                  moved: keys.filter(k => /^siui\\.selected\\.demo\\/world-[1-3][0-9]$/.test(k)).length, others: keys.filter(k => k.indexOf('other.') === 0).length,
                  panel: [localStorage.getItem('siui.now'), localStorage.getItem('siui.nowmode')],
                  kept: [localStorage.getItem('siui.scheme'), localStorage.getItem('siui.run'), localStorage.getItem('siui.selected.demo/world-1'), localStorage.getItem('siui.sound')],
                  shown: (document.querySelector('#worldstrip .wchip.here') || {}).dataset ? document.querySelector('#worldstrip .wchip.here').dataset.run : null,
                  stage: (document.querySelector('#panel .stephead .lvl') || {}).textContent || '' });
        })();""")
        self.assertEqual((seen["held"], seen["nokey"]), (True, False), "the page opened again has no key, so the test proves nothing of the board")
        self.assertEqual(seen["old"], [], "a choice kept under the first name was left behind at the first load")
        self.assertEqual((seen["moved"], seen["others"]), (30, 12))
        self.assertEqual(seen["panel"], ["closed", "float"])
        # A choice already made under the present name wins over the older one of the same kind.
        self.assertEqual(seen["kept"], ["dark", "demo/world-1", "1-2", "on"])
        self.assertEqual(seen["scheme"], "dark", "the scheme chosen before the renaming is not in force at the first paint")
        self.assertEqual((seen["shown"], seen["stage"]), ("demo/world-1", "1-2"))

    def test_a_file_outside_the_project_is_opened_only_after_a_yes(self):
        state = self.honest()
        state["record"]["runs"][1]["decisions"][0]["sources"].append({"path": "/elsewhere/notes.txt", "role": "in", "use": "used"})
        state["files"]["/elsewhere/notes.txt"] = {"exists": True, "size": 2048, "mtime": 1760000000.0, "isDir": False}
        seen, board = self.look("""
          press(document.querySelectorAll('#map .stop')[0]); await sleep(400);
          await unfold();
          const link = () => document.querySelector('#panel [data-path="/elsewhere/notes.txt"]');
          out.found = !!link();
          const dialog = document.getElementById('ask');
          const toast = document.getElementById('toast');
          const answer = async how => { await until(() => dialog.open); const said = dialog.querySelector('.asktext').textContent; if (how === 'ok') dialog.querySelector('[value=ok]').click(); else dialog.close('cancel'); return said; };
          // A click: the question, with the whole path to read. No is no.
          press(link());
          out.asked = await answer('cancel');
          await until(() => false, 8);
          out.toastAfterNo = toast.classList.contains('show') ? toast.textContent : '';
          // A click again, and yes. What the yes sets off comes when the browser says the dialog closed.
          press(link());
          out.askedAgain = await answer('ok');
          out.okWord = dialog.querySelector('[value=ok]').textContent;
          out.opened = await until(() => toast.textContent === 'Opened in VS Code');
          out.toastAfterYes = toast.textContent;
          // A file of the project opens with no question (the test's server answers every other call with an error of its own).
          const inside = document.querySelector('#panel [data-path="README.md"]');
          if (inside) { press(inside); await sleep(400); }
          out.askedForInside = dialog.open;
        """, state=state, budget=40000)
        self.assertTrue(seen["found"], "the decision's source outside the project is not on the page")
        self.assertIn("outside the project", seen["asked"])
        self.assertIn("/elsewhere/notes.txt", seen["asked"], "the question does not show the path")
        self.assertEqual(seen["okWord"], "Open")
        self.assertFalse(seen["askedForInside"], "a file of the project was asked about")
        opens = [body for path, body in board.posts if path == "/open" and str(body.get("path")).startswith("/elsewhere/")]
        # The first click asked the server and got the question; after the no, nothing more; the second click asked again and then sent the yes.
        self.assertEqual([one.get("outside") for one in opens], [None, None, True], opens)
        self.assertNotIn("Opened", seen["toastAfterNo"], "a no opened something, or said so")
        self.assertTrue(seen["opened"], f"the yes opened nothing: the page said {seen['toastAfterYes']!r}")
        self.assertEqual(seen["toastAfterYes"], "Opened in VS Code")
    def test_no_label_chains_its_parts_with_middle_dots(self):
        # "World 3 · page-shape · 5 worlds" reads as a template and slowly: a label says its parts with a colon and
        # commas. One dot between two things may stand (the board's name and the project's; a mark and its line).
        seen, _ = self.look("""
          const chains = [], known = new Set();
          let dotted = 0;
          const look = where => {
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            for (let n = walker.nextNode(); n; n = walker.nextNode()) {
              if (n.nodeValue.indexOf('\u00b7') < 0) continue;
              const el = n.parentElement;
              if (!el || el.closest('script, style, title, #hostile-result, .sr') || !el.getClientRects().length) continue;
              dotted += 1;
              // The words of the label the text is part of: its own element, or the row it sits in when that is a short one.
              const row = el.closest('h2, button, summary, .sub, .kv > span, .mark, .sum, .agent, #meta, .place, option') || el;
              const words = row.textContent.replace(/\\s+/g, ' ').trim();
              const count = (words.match(/\u00b7/g) || []).length;
              if (count >= 2 && words.length < 240 && !known.has(words)) { known.add(words); chains.push(`${words.slice(0, 110)} at ${where}`); }
            }
          };
          out.worlds = await everywhere(look);
          for (const id of ['infoBtn']) { const el = document.getElementById(id); if (el) { press(el); await sleep(250); look(id); document.querySelectorAll('dialog[open]').forEach(d => d.close()); } }
          out.chains = chains.slice(0, 20); out.dotted = dotted;
          out.header = [document.getElementById('title').textContent, document.getElementById('meta').textContent];
          out.chip = document.querySelector('#worldstrip .wchip.here > span:not(.ico)').textContent.trim();
          out.bar = (document.getElementById('live') || {}).textContent;
        """, budget=60000)
        self.assertGreaterEqual(seen["worlds"], 6)
        self.assertEqual(seen["chains"], [], "a label chains its parts with middle dots")
        self.assertEqual(seen["header"][0], "Siui \u00b7 Demo")
        self.assertRegex(seen["header"][1], r"^(side quests|world \d+: [\w-]+)(, \d+ worlds)?$")
        self.assertRegex(seen["chip"], r"^(Side quests|World \d+: )")
        self.assertNotIn("\u00b7", seen["bar"])

    def test_a_question_asked_again_is_not_answered_by_the_closing_of_the_one_before(self):
        # The browser says in its own time that a dialog closed. A question put while that word is still on its way
        # (the same button pressed again at once, a slow machine) took the late word for its own answer, a no, and
        # the yes that followed did nothing.
        seen, board = self.look("""
          const abandon = () => document.querySelector('#map [data-abandon]');
          const dialog = document.getElementById('ask');
          press(abandon());
          out.first = dialog.open;
          dialog.close('cancel');
          press(abandon());                    // asked again before the browser has said the first one closed
          out.second = dialog.open;
          await until(() => false, 6);         // real time: the late word arrives now
          out.stillAsked = dialog.open;
          dialog.querySelector('[value=ok]').click();
          out.told = await until(() => document.getElementById('toast').classList.contains('show'), 60);
          // And a yes given just before a new question is still a yes: it is not turned into a no by the question after it.
          press(abandon());
          dialog.querySelector('[value=ok]').click();
          press(abandon());
          await until(() => false, 6);
          dialog.close('cancel');
          await until(() => false, 6);
        """, budget=40000)
        self.assertEqual((seen["first"], seen["second"], seen["stillAsked"]), (True, True, True), seen)
        abandoned = [body for path, body in board.posts if path == "/abandon"]
        self.assertGreaterEqual(len(abandoned), 1, "the yes to the question asked again did nothing")
        self.assertEqual(len(abandoned), 2, "one yes for the question asked again, one for the yes given just before a new question")
        self.assertEqual({one.get("world") for one in abandoned}, {2})

    def test_the_strip_speaks_the_universes_words(self):
        universe = self.classic()
        universe["words"] = dict(universe.get("words") or {}, world="voyage")
        seen, _ = walk_page(BROWSER, self.honest(), universe, budget=30000, driver=driver("""
          out.add = document.querySelector('#worldstrip [data-new]').textContent.trim();
          out.chip = document.querySelector('#worldstrip .wchip.here').textContent.trim();
        """))
        self.assertEqual(seen["error"], "", seen)
        self.assertEqual(seen["add"], "+ New voyage")
        self.assertIn("Voyage 2", seen["chip"])

    def test_an_empty_board_says_how_to_start(self):
        seen, _ = self.look("""
          const map = document.getElementById('map');
          out.welcome = map.classList.contains('welcome');
          out.words = map.textContent.replace(/\\s+/g, ' ').trim();
          out.buttons = map.querySelectorAll('button').length;
          const code = map.querySelector('code'), probe = document.createElement('i');
          probe.style.color = 'var(--accent)'; map.appendChild(probe);
          out.command = [code.textContent, getComputedStyle(code).color, getComputedStyle(probe).color, getComputedStyle(code.parentElement).color, getComputedStyle(code).whiteSpace];
          probe.remove();
          out.shown = ['map', 'stage', 'panel', 'roadmap', 'worldstrip'].filter(id => shows(document.getElementById(id)));
          press(map.querySelector('button[data-start]')); await sleep(400);
          out.asked = document.getElementById('newworld').open;
        """, state=self.empty())
        self.assertTrue(seen["welcome"], seen)
        self.assertEqual(seen["buttons"], 1, "an empty board offers one thing to press")
        self.assertIn("No world yet.", seen["words"])
        self.assertIn("Start a world", seen["words"])
        self.assertIn("/siui on", seen["words"])
        # The command is one piece in the accent, apart from the words around it.
        self.assertEqual(seen["command"][0], "/siui on")
        self.assertEqual(seen["command"][1], seen["command"][2], "the command is not in the accent")
        self.assertNotEqual(seen["command"][1], seen["command"][3], "the command is in the colour of the words around it")
        self.assertEqual(seen["command"][4], "nowrap")
        self.assertEqual(seen["shown"], ["map"], "an empty board draws its welcome and nothing under it")
        self.assertTrue(seen["asked"], "the welcome's button started nothing")

    def test_a_first_run_with_the_packs_a_project_always_has(self):
        # A real project is never without a pack: the plugin ships some. One is planned, one was hidden by the person.
        base = hostile.base_state()["packs"]
        planned, hidden = copy.deepcopy(base[2]), copy.deepcopy(base[1])
        look = """
          const map = document.getElementById('map');
          out.welcome = map.classList.contains('welcome');
          out.start = !!map.querySelector('button[data-start]');
          out.chips = [...document.querySelectorAll('#worldstrip .wchip[data-run]')].map(b => b.dataset.run + (b.classList.contains('planned') ? ' planned' : ''));
          out.shown = ['map', 'stage', 'panel', 'roadmap', 'worldstrip'].filter(id => shows(document.getElementById(id)));
          const unhide = [...document.querySelectorAll('[data-unhide]')].filter(shows);
          out.unhide = unhide.map(b => b.textContent.trim());
          if (unhide[0]) { press(unhide[0]); await sleep(400); out.asked = (document.querySelector('#ask[open] .asktext') || {}).textContent || ''; }
        """
        seen, _ = self.look(look, state=self.empty([planned, hidden]))
        self.assertTrue(seen["welcome"] and seen["start"], seen)
        self.assertEqual(seen["chips"], ["pack:release planned"])
        self.assertEqual(seen["shown"], ["map", "roadmap", "worldstrip"])
        self.assertEqual(seen["unhide"], ["1 hidden"])
        # Every pack hidden: the roadmap is out of sight, and the way to show them again is still there to press.
        seen, _ = self.look(look, state=self.empty([hidden]))
        self.assertTrue(seen["welcome"] and seen["start"], seen)
        self.assertEqual(seen["shown"], ["map"])
        self.assertEqual(seen["unhide"], ["1 hidden"], "with every pack hidden there is no way to show one again")
        self.assertIn("hidden-one", seen["asked"])

    def test_a_narrow_window_shows_the_whole_board(self):
        # 800: the editor's own browser beside the code. 390 and 320: phones.
        for width in (800, 390, 320):
            seen, _ = self.look("""
              const top = el => Math.round(el.getBoundingClientRect().top + scrollY);
              out.width = innerWidth;
              // The controller is part of the page: the card, the words to the chat, then the board, then where you are.
              out.parts = ['card', 'sendbox', 'worldstrip', 'map', 'nowpanel'].map(id => shows(document.getElementById(id)) ? top(document.getElementById(id)) : null);
              out.options = [...document.querySelectorAll('#card .option')].map(b => Math.round(b.getBoundingClientRect().right));
              out.send = shows(document.getElementById('sendText'));
              // What cuts a thing off: the nearest box above it that hides what runs past its edge.
              const cutter = el => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) { const o = getComputedStyle(p).overflowX; if (o === 'hidden' || o === 'clip') return p; if (o === 'auto' || o === 'scroll') return null; } return document.documentElement; };
              const cut = [], shrunk = [], known = new Set();
              let controls = 0, drawings = 0;
              out.widest = 0;
              const look = where => {
                sizes(where);
                out.widest = Math.max(out.widest, document.documentElement.scrollWidth);
                document.querySelectorAll('button, a, input, select, summary, textarea').forEach(el => {
                  const r = el.getBoundingClientRect(), box = cutter(el);
                  if (!r.width || !box) return;
                  controls += 1;
                  const edge = box === document.documentElement ? innerWidth : box.getBoundingClientRect().right;
                  const key = `${(el.textContent || el.id || el.name || '').trim().slice(0, 24)} in #${(el.closest('[id]') || {}).id}`;
                  if (r.right > edge + 1 && !known.has(key)) { known.add(key); cut.push(`${key}: ${Math.round(r.right - edge)} px past the edge at ${where}`); }
                });
                document.querySelectorAll('svg[width]').forEach(el => {
                  const r = el.getBoundingClientRect(), drawn = parseFloat(el.getAttribute('width'));
                  if (!r.width || !(drawn > 60)) return;
                  drawings += 1;
                  const key = `svg.${el.getAttribute('class') || ''} in #${(el.closest('section, [id]') || {}).id}: drawn ${Math.round(drawn)}, shown ${Math.round(r.width)}`;
                  if (r.width / drawn < 0.98 && !known.has(key)) { known.add(key); shrunk.push(`${key} at ${where}`); }
                });
              };
              out.worlds = await everywhere(look);
              out.cut = cut.slice(0, 20); out.shrunk = shrunk.slice(0, 20); out.small = small; out.read = read; out.controls = controls; out.drawings = drawings;
              // The header's button cannot open what is already on the page: it brings the card into view.
              scrollTo(0, document.documentElement.scrollHeight); await sleep(200);
              const before = scrollY;
              press(document.getElementById('nowtoggle')); await sleep(900);
              out.jumped = [before, scrollY, Math.round(document.getElementById('card').getBoundingClientRect().top)];
              out.inert = document.querySelector('aside.now').inert;
            """, address=f"/frame?w={width}&h=800", budget=60000)
            self.assertEqual(seen["width"], width, "the frame is not as wide as asked, so the test proves nothing")
            self.assertGreaterEqual(seen["worlds"], 6)
            self.assertGreater(seen["controls"], 300, "the walk met too few buttons and fields to prove anything")
            self.assertGreater(seen["drawings"], 20, "the walk met too few drawings to prove anything")
            self.assertGreater(seen["read"], 800, "the walk read too little text to prove anything")
            self.assertNotIn(None, seen["parts"], f"at {width} px a part of the controller or of the board is not on the page: {seen['parts']}")
            self.assertEqual(seen["parts"], sorted(seen["parts"]), f"at {width} px: the card, the words to the chat, the worlds, the map, where you are")
            self.assertTrue(seen["send"], "the words to the chat cannot be typed")
            self.assertLessEqual(seen["widest"], width, f"at {width} px the page runs off the side")
            self.assertEqual(seen["cut"], [], f"at {width} px something to press is cut off")
            self.assertEqual(seen["shrunk"], [], f"at {width} px a drawing is shown smaller than it was drawn")
            self.assertEqual(seen["small"], [], f"at {width} px there is text under thirteen pixels")
            self.assertEqual(len(seen["options"]), 2)
            self.assertLessEqual(max(seen["options"]), width, "an option of the card runs off the side")
            self.assertGreater(seen["jumped"][0], seen["jumped"][1], "the header's button did not bring the card into view")
            self.assertLess(abs(seen["jumped"][2]), 200, seen["jumped"])
            self.assertFalse(seen["inert"], "on a narrow window the controller is part of the page and takes focus")

    def test_no_text_is_smaller_than_thirteen_pixels(self):
        # Files of a few bytes: a file's node in a graph is drawn to its size, and its name must not shrink with it.
        state = self.honest()
        for info in state["files"].values():
            info["size"] = 12
        seen, _ = self.look("""
          out.worlds = await everywhere(sizes);
          // The dialogs and the menus.
          for (const id of ['infoBtn', 'agent']) { const el = document.getElementById(id); if (el) { press(el); await sleep(250); await unfold(); sizes(id); document.querySelectorAll('dialog[open]').forEach(d => d.close()); } }
          const add = document.querySelector('#worldstrip [data-new]');
          if (add) { press(add); await sleep(300); sizes('new world'); document.querySelectorAll('dialog[open]').forEach(d => d.close()); }
          document.getElementById('searchBox').value = 'a'; document.getElementById('searchBox').dispatchEvent(new Event('input', { bubbles: true })); await sleep(250); sizes('search');
          out.small = small; out.read = read;
          out.graphs = document.querySelectorAll('#panel .dgraph .gnode').length;
        """, budget=60000, state=state)
        self.assertGreater(seen["read"], 800, "the walk read too little text to prove anything")
        self.assertGreaterEqual(seen["worlds"], 6)
        self.assertGreater(seen["graphs"], 0, "no graph of a decision was drawn, so the files' names were not read")
        self.assertEqual(seen["small"], [], "text under thirteen pixels")

    def test_the_typeface_is_the_legible_one_until_the_reader_says_otherwise(self):
        # The theme's "font" is an old answer of the theme world's, "system" in most records: it switches nothing.
        state = self.honest()
        state["config"]["theme"]["font"] = "system"
        seen, board = self.look("""
          await document.fonts.ready;
          const family = () => getComputedStyle(document.body).fontFamily;
          const button = document.getElementById('fontBtn');
          out.first = [family(), button.getAttribute('aria-pressed'), localStorage.getItem('siui.font')];
          out.loaded = [...document.fonts].filter(face => face.status === 'loaded').map(face => face.family.replace(/"/g, ''));
          out.title = button.title;
          press(button); await sleep(300);
          out.system = [family(), button.getAttribute('aria-pressed'), localStorage.getItem('siui.font')];
          out.card = document.querySelectorAll('#card .option').length;
          press(button); await sleep(300);
          out.back = [family(), button.getAttribute('aria-pressed'), localStorage.getItem('siui.font')];
        """, state=state)
        self.assertRegex(seen["first"][0], r'^"?Atkinson Hyperlegible Next"?, ')
        self.assertEqual(seen["first"][1:], ["true", None])
        self.assertIn("Atkinson Hyperlegible Next", seen["loaded"], "the page names the typeface and never drew with it")
        self.assertIn("atkinson-hyperlegible-next-latin.woff2", board.fonts)
        self.assertIn("Atkinson Hyperlegible", seen["title"])
        self.assertNotIn("Atkinson", seen["system"][0])
        self.assertEqual(seen["system"][1:], ["false", "system"])
        self.assertEqual(seen["card"], 2, "the card did not survive the change of typeface")
        self.assertRegex(seen["back"][0], r'^"?Atkinson Hyperlegible Next"?, ')
        self.assertEqual(seen["back"][1:], ["true", "legible"])

    def test_the_typefaces_button_says_what_it_is_before_the_board_has_a_state(self):
        # A server that never gives a state: the button is drawn by the page alone, and must already say its part.
        seen, _ = walk_page(BROWSER, ["not", "a", "state"], self.classic(), budget=30000, driver=driver("""
          const button = document.getElementById('fontBtn');
          out.button = [button.getAttribute('aria-pressed'), button.title, button.getAttribute('aria-label')];
          out.drawn = !!document.querySelector('#card .option, #map.welcome');
        """))
        self.assertEqual(seen["error"], "", seen)
        self.assertFalse(seen["drawn"], "the board was drawn, so the test proves nothing")
        self.assertEqual(seen["button"][0], "true")
        self.assertIn("Atkinson Hyperlegible", seen["button"][1])
        self.assertEqual(seen["button"][2], "Typeface")

    def test_a_new_card_is_said_aloud_and_a_closed_controller_takes_no_focus(self):
        seen, _ = self.look("""
          const say = document.getElementById('announce');
          out.said = say.textContent;
          out.polite = say.getAttribute('aria-live');
          out.box = [say.getBoundingClientRect().width, say.getBoundingClientRect().height].map(Math.round);
          const aside = document.querySelector('aside.now');
          const isOpen = () => document.body.classList.contains('now-open');
          if (!isOpen()) { press(document.getElementById('nowtoggle')); await sleep(400); }
          out.states = [[isOpen(), aside.inert]];
          press(document.getElementById('nowtoggle')); await sleep(400);
          out.states.push([isOpen(), aside.inert]);
          // Closed, the key for the words to the chat opens it: a field that takes no focus cannot be typed in.
          document.dispatchEvent(new KeyboardEvent('keydown', { key: '/', bubbles: true })); await sleep(400);
          out.states.push([isOpen(), aside.inert]);
          out.typing = document.activeElement && document.activeElement.id;
          out.handle = shows(document.getElementById('nowhandle'));
        """)
        self.assertIn("Probing many services", seen["said"])
        self.assertEqual(seen["polite"], "polite")
        self.assertEqual(seen["box"], [1, 1], "the line for a screen reader is in sight")
        self.assertEqual(seen["states"], [[True, False], [False, True], [True, False]], "open, closed, and opened again by the key")
        self.assertEqual(seen["typing"], "sendText", "the key for the words to the chat reached no field")
        self.assertFalse(seen["handle"], "two things open the controller")

    def test_what_is_pressed_is_a_button_and_what_is_not_is_not(self):
        seen, _ = self.look("""
          const odd = [], known = new Set();
          const counts = { stops: 0, tiles: 0, blocks: 0, plain: 0 };
          const look = where => {
            for (const [name, selector] of [['stops', '#map .stop'], ['tiles', '#roadmap .tile[data-run]'], ['blocks', '#stage .block']]) {
              document.querySelectorAll(selector).forEach(el => {
                const isButton = el.getAttribute('role') === 'button', takesFocus = el.getAttribute('tabindex') === '0';
                const opens = name !== 'blocks' || !!el.dataset.jump;
                if (opens) counts[name] += 1; else counts.plain += 1;
                const title = ((el.querySelector('title') || {}).textContent || '').slice(0, 30);
                const key = `${name} "${title}"`;
                if ((isButton !== opens || takesFocus !== opens || (opens && !title)) && !known.has(key)) { known.add(key); odd.push(`${key}: opens ${opens}, button ${isButton}, focus ${takesFocus} at ${where}`); }
              });
            }
          };
          out.worlds = await everywhere(look);
          out.odd = odd.slice(0, 20); out.counts = counts;
          const fields = [...document.querySelectorAll('input:not([type=hidden]):not([type=radio]):not([type=checkbox]), textarea, select')].filter(shows);
          out.fields = fields.length;
          out.unnamed = fields.filter(el => !el.getAttribute('aria-label') && !(el.labels && el.labels.length) && !el.title).map(el => `${el.tagName.toLowerCase()}#${el.id || el.name} in #${(el.closest('[id]') || {}).id}`);
        """, budget=60000)
        self.assertGreaterEqual(seen["worlds"], 6)
        for name, least in (("stops", 5), ("tiles", 5), ("blocks", 5), ("plain", 0)):
            self.assertGreater(seen["counts"][name], least, f"the walk met too few {name} to prove anything")
        self.assertEqual(seen["odd"], [], "a thing that opens something is no button to the keyboard and the reader, or a thing that opens nothing is")
        self.assertGreater(seen["fields"], 5)
        self.assertEqual(seen["unnamed"], [], "a field with no name for a screen reader")

    def test_the_keyboard_keeps_its_place_through_a_drawing(self):
        seen, _ = self.look("""
          const held = {};
          let base = 17;
          for (const [name, selector] of [['stop', '#map .stop'], ['tile', '#roadmap .tile[data-run]'], ['block', '#stage .block[data-jump]:not([data-jump=""])'], ['chip', '#worldstrip .wchip[data-run]']]) {
            const el = [...document.querySelectorAll(selector)].pop();
            el.focus();
            const mark = el.dataset.level || el.dataset.run || el.dataset.jump;
            const was = document.activeElement === el;
            // A change of the text size is one of the things every section is drawn again for: a new size each time.
            base += 1;
            document.documentElement.style.setProperty('--base', base + 'px');
            window.dispatchEvent(new Event('resize'));
            // Until the section has been drawn again: the thing that had the focus is then no longer on the page.
            for (let i = 0; i < 60 && document.contains(el); i += 1) await sleep(100);
            await sleep(200);
            const now = document.activeElement;
            held[name] = [was, !document.contains(el), !!now && now !== el && now.matches(selector) && (now.dataset.level || now.dataset.run || now.dataset.jump) === mark];
          }
          out.held = held;
          // The key a button answers to answers here too.
          const stop = document.querySelector('#map .stop');
          stop.focus();
          stop.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
          await sleep(400);
          out.entered = [(document.querySelector('#panel .stephead .lvl') || {}).textContent, stop.dataset.level];
        """, budget=60000)
        self.assertEqual(sorted(seen["held"]), ["block", "chip", "stop", "tile"])
        for name, (was, redrawn, kept) in seen["held"].items():
            self.assertTrue(was, f"the {name} took no focus")
            self.assertTrue(redrawn, f"the {name}'s section was not drawn again, so the test proves nothing")
            self.assertTrue(kept, f"the {name} lost the keyboard's focus when its section was drawn again")
        self.assertEqual(seen["entered"][0], seen["entered"][1])


if __name__ == "__main__":
    unittest.main()
