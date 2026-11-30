"""The board's design, held to what it promises a reader with tired eyes: colours that can be read on what they stand
on, no text under thirteen pixels, a typeface that ships with the plugin and its licence, the world in hand first, an
empty board that says how to start, and a phone that shows the whole of it.

The first class reads the page's own rules and needs nothing. The second opens the page in a headless browser, as
`test_board_page.py` does, and is skipped with no browser.

    python3 -m unittest discover -s tests -v
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hostile  # noqa: E402
from test_board_page import BROWSER, LEAVE, PAGE, walk_page  # noqa: E402

FONTS = os.path.join(os.path.dirname(PAGE), "fonts")


def page_text():
    with open(PAGE, encoding="utf-8") as handle:
        return handle.read()


def tokens(text, scheme):
    """The colours of one scheme: the page's first `:root` block, with the dark block laid over it for dark."""
    def block(head):
        at = text.index(head)
        body = text[text.index("{", at) + 1:text.index("}", at)]
        return dict((name, value.strip()) for name, value in re.findall(r"(--[a-z-]+)\s*:\s*([^;]+);", body))

    found = block("  :root {")
    if scheme == "dark":
        found.update(block('  :root[data-scheme="dark"] {'))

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


class Rules(unittest.TestCase):
    def test_every_colour_can_be_read_on_what_it_stands_on(self):
        text = page_text()
        # What is written in each colour, what it is written on, and how far apart the two must be: 7 for the text
        # a person reads at length, 4.5 for every other text, 3 for a line or a mark that is no text.
        pairs = (("--text", "--bg", 7), ("--text", "--panel", 7), ("--dim", "--bg", 4.5), ("--dim", "--panel", 4.5),
                 ("--accent", "--panel", 4.5), ("--accent", "--bg", 4.5), ("--text", "--accent-soft", 7), ("--accent", "--accent-soft", 4.5),
                 ("--out", "--panel", 4.5), ("--out", "--bg", 4.5), ("--warn", "--warn-bg", 4.5), ("--warn", "--panel", 4.5),
                 ("--bug", "--panel", 4.5), ("--bug", "--bg", 4.5), ("--dash", "--panel", 3), ("--dash", "--bg", 3))
        for scheme in ("light", "dark"):
            found = tokens(text, scheme)
            for ink, ground, least in pairs:
                self.assertRegex(found[ink], r"^#[0-9a-f]{6}$", f"{scheme} {ink}")
                self.assertRegex(found[ground], r"^#[0-9a-f]{6}$", f"{scheme} {ground}")
                self.assertGreaterEqual(contrast(found[ink], found[ground]), least, f"{scheme}: {ink} {found[ink]} on {ground} {found[ground]}")
            # Done and waiting are told apart by more than a shade: one green, one accent, each named once.
            self.assertEqual(found["--done"], found["--out"])
            self.assertEqual(found["--wait"], found["--accent"])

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

    def test_no_rule_sets_text_under_thirteen_pixels(self):
        # The walk in a browser reads the sizes of what one record draws; the rules are read here, for what it does not.
        style = page_text().split("<style>", 1)[1].split("</style>", 1)[0]
        sizes = re.findall(r"font-size:\s*([0-9.]+)px", style) + re.findall(r"font:\s*(?:[a-z0-9]+\s+)*?([0-9.]+)px", style)
        self.assertGreater(len(sizes), 60, "the rules were not read")
        self.assertEqual([size for size in sizes if float(size) < 13], [])

    def test_the_page_names_one_command(self):
        self.assertEqual(re.findall(r"/game\b", page_text()), [], "the page still names the command by its old name")


# Waits for the board to be drawn: a card's options, or the welcome of an empty board.
READY = """
  for (let i = 0; i < 80 && !document.querySelector('#card .option, #map.welcome'); i += 1) await sleep(100);
  await sleep(600);
  const press = el => el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
"""


def driver(body):
    return "(async () => {" + LEAVE + "const out = { error: '' }; try {" + READY + body + "} catch (e) { out.error = String((e && e.stack) || e).slice(0, 500); } leave(out); })();"


@unittest.skipUnless(BROWSER, "no Chrome, Chromium or Edge found; set SIUI_TEST_BROWSER")
class Design(unittest.TestCase):
    def classic(self):
        with open(os.path.join(hostile.BOARD, "universes", "classic.json"), encoding="utf-8") as handle:
            import json
            return json.load(handle)

    def honest(self):
        state = hostile.base_state()
        state["config"]["theme"]["universe"] = "classic"
        return state

    def look(self, body, state=None, **more):
        seen, board = walk_page(BROWSER, state or self.honest(), self.classic(), budget=more.pop("budget", 30000), driver=driver(body), **more)
        self.assertEqual(seen["error"], "", seen)
        return seen, board

    def test_the_world_in_hand_comes_first(self):
        seen, _ = self.look("""
          const top = id => { const el = document.getElementById(id); return el && el.getClientRects().length ? Math.round(el.getBoundingClientRect().top + scrollY) : null; };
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
          // A world that is over and in hand stays in sight, whatever the fold says.
          press(fold()); await sleep(400);
          out.kept = chips().includes('demo/world-1 here');
        """)
        self.assertNotIn(None, seen["order"], "a section of the board is not drawn")
        self.assertEqual(seen["order"], sorted(seen["order"]), "the worlds' strip, the map, the stage, the step, then the roadmap")
        self.assertEqual(seen["closed"], ["demo/world-2 here", "pack:world-4-page planned", "pack:release planned", "demo/side"])
        self.assertRegex(seen["fold"], r"^2 finished or abandoned")
        self.assertEqual(seen["foldSays"], ["false", "true"])
        self.assertEqual(seen["open"][:2], ["demo/world-1", "demo/world-3"])
        self.assertIn("demo/world-1 here", seen["picked"])
        self.assertNotIn("demo/world-2 here", seen["picked"])
        self.assertRegex(seen["stage"], r"^1-")
        self.assertTrue(seen["kept"], "the world in hand left the strip when its fold closed")

    def test_an_empty_board_says_how_to_start(self):
        state = self.honest()
        state["record"] = {"format": 1, "runs": [], "events": []}
        state["card"], state["packs"], state["chat"] = None, [], []
        state["status"] = {"state": "idle", "detail": "", "at": 1760000000000, "mode": "on", "model": "a model"}
        seen, _ = self.look("""
          const shown = id => { const el = document.getElementById(id); return !!el && el.getClientRects().length > 0; };
          const map = document.getElementById('map');
          out.welcome = map.classList.contains('welcome');
          out.words = map.textContent.replace(/\\s+/g, ' ').trim();
          out.buttons = map.querySelectorAll('button').length;
          const code = map.querySelector('code'), probe = document.createElement('i');
          probe.style.color = 'var(--accent)'; map.appendChild(probe);
          out.command = [code.textContent, getComputedStyle(code).color, getComputedStyle(probe).color, getComputedStyle(code.parentElement).color, getComputedStyle(code).whiteSpace];
          probe.remove();
          out.shown = ['map', 'stage', 'panel', 'roadmap', 'worldstrip'].filter(shown);
          press(map.querySelector('button[data-start]')); await sleep(400);
          out.asked = document.getElementById('newworld').open;
        """, state=state)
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

    def test_a_phone_shows_the_whole_board(self):
        for width in (390, 320):
            seen, _ = self.look("""
              const wide = () => document.documentElement.scrollWidth;
              const top = el => Math.round(el.getBoundingClientRect().top + scrollY);
              out.width = innerWidth;
              out.widest = [wide()];
              out.cardFirst = top(document.querySelector('aside.now')) < top(document.getElementById('map'));
              out.options = [...document.querySelectorAll('#card .option')].map(b => Math.round(b.getBoundingClientRect().right));
              out.pinned = getComputedStyle(document.querySelector('aside.now')).position;
              // Every world, with every fold open: nothing pushes the page wider than the window.
              const fold = document.querySelector('#worldstrip [data-fold]');
              if (fold) { press(fold); await sleep(300); }
              const runs = [...document.querySelectorAll('#worldstrip .wchip[data-run]')].map(b => b.dataset.run);
              for (const run of runs) {
                press(document.querySelector(`#worldstrip .wchip[data-run="${CSS.escape(run)}"]`)); await sleep(350);
                document.querySelectorAll('details:not([open])').forEach(d => { d.open = true; });
                await sleep(150);
                out.widest.push(wide());
              }
              out.worlds = runs.length;
            """, address=f"/frame?w={width}&h=800", budget=40000)
            self.assertEqual(seen["width"], width, "the frame is not as wide as asked, so the test proves nothing")
            self.assertGreaterEqual(seen["worlds"], 6)
            self.assertLessEqual(max(seen["widest"]), width, f"at {width} px the page runs off the side: {seen['widest']}")
            self.assertTrue(seen["cardFirst"], "on a phone the waiting card comes first")
            self.assertEqual(seen["pinned"], "static", "on a phone the controller is part of the page")
            self.assertEqual(len(seen["options"]), 2)
            self.assertLessEqual(max(seen["options"]), width, "an option of the card runs off the side")

    def test_no_text_is_smaller_than_thirteen_pixels(self):
        seen, _ = self.look("""
          const small = [], known = new Set();
          let read = 0;
          const look = where => {
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            for (let n = walker.nextNode(); n; n = walker.nextNode()) {
              if (!n.nodeValue.trim()) continue;
              const el = n.parentElement;
              if (!el || el.closest('script, style, title, #hostile-result, .sr') || !el.getClientRects().length) continue;
              let size = parseFloat(getComputedStyle(el).fontSize);
              // A drawing shown smaller than it was drawn shows its text smaller too.
              if (el.ownerSVGElement && el.getScreenCTM) { const m = el.getScreenCTM(); if (m) size *= Math.hypot(m.a, m.b); }
              read += 1;
              if (size >= 12.95) continue;
              const key = `${el.tagName.toLowerCase()}.${el.getAttribute('class') || ''} in #${(el.closest('[id]') || {}).id}`;
              if (!known.has(key) && small.length < 25) { known.add(key); small.push(`${key}: ${size.toFixed(1)} px "${n.nodeValue.trim().slice(0, 24)}" at ${where}`); }
            }
          };
          const unfold = async () => { document.querySelectorAll('details:not([open])').forEach(d => { d.open = true; }); await sleep(150); };
          look('load');
          await unfold(); look('load, unfolded');
          const fold = document.querySelector('#worldstrip [data-fold]');
          if (fold) { press(fold); await sleep(300); }
          const runs = [...document.querySelectorAll('#worldstrip .wchip[data-run]')].map(b => b.dataset.run);
          for (const run of runs) {
            press(document.querySelector(`#worldstrip .wchip[data-run="${CSS.escape(run)}"]`)); await sleep(350);
            await unfold(); look(run);
            const stops = document.querySelectorAll('#map .stop').length;
            for (let i = 0; i < stops && i < 6; i += 1) { const stop = document.querySelectorAll('#map .stop')[i]; if (!stop) break; press(stop); await sleep(250); await unfold(); look(`${run}, stage ${i}`); }
          }
          // The dialogs and the menus.
          for (const id of ['infoBtn', 'agent']) { const el = document.getElementById(id); if (el) { press(el); await sleep(250); await unfold(); look(id); document.querySelectorAll('dialog[open]').forEach(d => d.close()); } }
          const add = document.querySelector('#worldstrip [data-new]');
          if (add) { press(add); await sleep(300); look('new world'); document.querySelectorAll('dialog[open]').forEach(d => d.close()); }
          document.getElementById('searchBox').value = 'a'; document.getElementById('searchBox').dispatchEvent(new Event('input', { bubbles: true })); await sleep(250); look('search');
          out.small = small; out.read = read; out.worlds = runs.length;
        """, budget=60000)
        self.assertGreater(seen["read"], 800, "the walk read too little text to prove anything")
        self.assertGreaterEqual(seen["worlds"], 6)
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

    def test_a_new_card_is_said_aloud_and_a_closed_controller_takes_no_focus(self):
        seen, _ = self.look("""
          const say = document.getElementById('announce');
          out.said = say.textContent;
          out.polite = say.getAttribute('aria-live');
          out.box = [say.getBoundingClientRect().width, say.getBoundingClientRect().height].map(Math.round);
          const aside = document.querySelector('aside.now');
          const isOpen = () => document.body.classList.contains('now-open');
          out.states = [[isOpen(), aside.inert]];
          press(document.getElementById('nowtoggle')); await sleep(400);
          out.states.push([isOpen(), aside.inert]);
          press(document.getElementById('nowtoggle')); await sleep(400);
          out.states.push([isOpen(), aside.inert]);
          out.handle = document.getElementById('nowhandle') ? document.getElementById('nowhandle').getClientRects().length : 0;
        """)
        self.assertIn("Probing many services", seen["said"])
        self.assertEqual(seen["polite"], "polite")
        self.assertEqual(seen["box"], [1, 1], "the line for a screen reader is in sight")
        for is_open, is_inert in seen["states"]:
            self.assertEqual(is_inert, not is_open, f"open {is_open}, takes no focus {is_inert}: {seen['states']}")
        self.assertEqual(sorted(is_open for is_open, _ in seen["states"]), [False, True, True] if seen["states"][0][0] else [False, False, True])
        self.assertEqual(seen["handle"], 0, "two things open the controller")

    def test_the_keyboard_keeps_its_place_through_a_drawing(self):
        seen, _ = self.look("""
          const roles = selector => { const all = [...document.querySelectorAll(selector)]; return [all.length, all.filter(el => el.getAttribute('role') === 'button' && el.getAttribute('tabindex') === '0').length]; };
          out.roles = { stops: roles('#map .stop'), tiles: roles('#roadmap .tile[data-run]'), blocks: roles('#stage .block') };
          const names = ['searchBox', 'sendText'].map(id => document.getElementById(id).getAttribute('aria-label'));
          out.unnamed = names.filter(name => !name).length + [...document.querySelectorAll('#panel textarea, #panel input[type=text], #card input[type=text]')].filter(el => !el.getAttribute('aria-label') && !el.labels.length).length;
          const held = {};
          for (const [name, selector] of [['stop', '#map .stop'], ['tile', '#roadmap .tile[data-run]'], ['block', '#stage .block'], ['chip', '#worldstrip .wchip[data-run]']]) {
            const el = [...document.querySelectorAll(selector)].pop();
            el.focus();
            const mark = el.dataset.level || el.dataset.run || el.dataset.jump;
            const was = document.activeElement === el;
            // A change of the text size is one of the things every section is drawn again for.
            document.documentElement.style.setProperty('--base', name.length % 2 ? '19px' : '18px');
            window.dispatchEvent(new Event('resize'));
            await sleep(700);
            const now = document.activeElement;
            held[name] = [was, !document.contains(el), !!now && now.matches(selector) && (now.dataset.level || now.dataset.run || now.dataset.jump) === mark];
          }
          out.held = held;
          // The key a button answers to answers here too.
          const stop = document.querySelector('#map .stop');
          stop.focus();
          stop.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
          await sleep(400);
          out.entered = [(document.querySelector('#panel .stephead .lvl') || {}).textContent, stop.dataset.level];
        """, budget=40000)
        for name, (found, with_role) in seen["roles"].items():
            self.assertGreater(found, 0, name)
            self.assertEqual(with_role, found, f"{name}: something that is pressed is not a button to the keyboard and the reader")
        self.assertEqual(seen["unnamed"], 0, "a field with no name for a screen reader")
        for name, (was, redrawn, kept) in seen["held"].items():
            self.assertTrue(was, f"the {name} took no focus")
            self.assertTrue(kept, f"the {name} lost the keyboard's focus when its section was drawn again (drawn again: {redrawn})")
        self.assertTrue(any(redrawn for _, redrawn, _ in seen["held"].values()), "nothing was drawn again, so the test proves nothing")
        self.assertEqual(seen["entered"][0], seen["entered"][1])


if __name__ == "__main__":
    unittest.main()
