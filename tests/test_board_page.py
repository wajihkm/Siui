"""The board's page against hostile data: nothing a project's files say may become markup, a handler, a link that runs
or a style on the page, in its dialogs or in its exports.

The test serves the real page from a small server of its own, with a record, a card, a status, a chat log and a
universe built by `hostile.py`, opens it in a headless browser, walks it with `page_driver.js` and reads what came
alive. It needs Chrome, Chromium or Edge: `SIUI_TEST_BROWSER` names one, else the usual places are tried; with none the
test is skipped.

    python3 -m unittest discover -s tests -v
"""
import html
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hostile  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "..", "siui", "board", "index.html")


def find_browser():
    named = os.environ.get("SIUI_TEST_BROWSER", "").strip()
    if named:
        return named if os.path.exists(named) or shutil.which(named) else None
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "microsoft-edge", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    for path in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium",
                 "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe", "/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                 r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(path):
            return path
    return None


def browse(browser, address, budget, accept, before_retry=None, size="1500,1000"):
    """The final markup of the page at `address`, from a headless browser. A browser started while the one before it
    is still closing may answer with nothing: it is tried once more, a little later, until `accept(markup)`."""
    command = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", f"--window-size={size}",
               f"--virtual-time-budget={budget}", "--dump-dom", address]
    if hasattr(os, "geteuid") and os.geteuid() == 0 or os.environ.get("CI"):
        command.insert(1, "--no-sandbox")
    dom = ""
    for pause in (0, 1.5):
        if pause:
            time.sleep(pause)
            if before_retry:
                before_retry()
        try:
            dom = subprocess.run(command, capture_output=True, timeout=300).stdout.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            dom = ""
        if accept(dom):
            break
    return dom


def on_a_port_that_answers(make, visit, accept, close):
    """Runs `visit(server)` on a server from `make()`, and on a new one when the browser gets nothing from it: a
    browser of another system (Windows' from WSL) cannot reach every port a test server may be given. Returns
    (the markup, the server), the server still running for the caller to read and close."""
    dom, server = "", None
    for _ in range(4):
        server = make()
        dom = visit(server)
        if accept(dom):
            break
        close(server)
        server = None
    return dom, server


class Quick(http.server.ThreadingHTTPServer):
    """A test's server that binds at once: the library's own bind asks the system for this machine's name, which
    takes many seconds on macOS."""

    def server_bind(self):
        import socketserver
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


# The board in a frame of a given size, for a window narrower than any a browser opens. The frame is at the board's own
# address, so the page takes its key as in a tab; what its driver leaves is copied out here, where the test reads.
FRAME = """<!doctype html><meta charset="utf-8"><title>frame</title><body style="margin:0">
<iframe id="f" src="/?k=%s" style="width:%dpx;height:%dpx;border:0"></iframe>
<script>
(async () => {
  const sleep = ms => new Promise(done => setTimeout(done, ms));
  for (let i = 0; i < 900; i += 1) {
    let found = null;
    try { found = document.getElementById('f').contentDocument.getElementById('hostile-result'); } catch (e) { /* not there yet */ }
    if (found && found.textContent) {
      const pre = document.createElement('pre');
      pre.id = 'hostile-result'; pre.hidden = true; pre.textContent = found.textContent;
      document.body.appendChild(pre);
      return;
    }
    await sleep(100);
  }
})();
</script>"""


class Board:
    """The test's own board server: the real page with the driver added, and whatever state it is given."""

    KEY = "k" * 43

    def __init__(self, state, universe, page=None, driver=None):
        with open(page or PAGE, encoding="utf-8") as handle:
            text = handle.read()
        if driver is None:
            with open(os.path.join(HERE, "page_driver.js"), encoding="utf-8") as handle:
                driver = handle.read()
        at = text.rindex("</body>")
        self.page = (text[:at] + "<script>" + driver + "</script>" + text[at:]).encode("utf-8")
        self.state, self.universe, self.exports, self.posts = state, universe, {}, []
        self.served = []  # every data call that carried the key, in order: (method, path)
        self.fonts = []  # every file of the typeface the page asked for
        self.refused = []  # every data call that did not
        board = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send(self, body, kind="application/json", status=200):
                data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the page left (a reload, the browser closing) before its answer was written

            def keyed(self, path):
                """Like the real server: data is for the holder of the key."""
                if self.headers.get("X-Siui-Key") == board.KEY:
                    board.served.append((self.command, path))
                    return True
                board.refused.append((self.command, path))
                self.send({"ok": False, "error": "no key"}, status=401)
                return False

            def do_GET(self):
                path = urllib.parse.urlparse(self.path).path
                if path == "/":
                    self.send(board.page, "text/html; charset=utf-8")
                elif path in ("/icon.svg", "/icon.png"):
                    self.send(b'<svg xmlns="http://www.w3.org/2000/svg"/>', "image/svg+xml")
                elif re.match(r"^/fonts/[a-z0-9-]+\.woff2$", path):
                    # The page's typeface, as the real server gives it: the plugin's own file, open like the page.
                    try:
                        with open(os.path.join(HERE, "..", "siui", "board", "fonts", path.rsplit("/", 1)[1]), "rb") as handle:
                            self.send(handle.read(), "font/woff2")
                        board.fonts.append(path.rsplit("/", 1)[1])
                    except OSError:
                        self.send({"error": "no such font"}, status=404)
                elif path == "/wait":
                    # A pause in real time for the page's driver: the browser's test clock stands still while this
                    # request is out. No call of the page's own, so it is on neither list.
                    asked = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    time.sleep(min(max(int((asked.get("ms") or ["100"])[0]), 0), 1000) / 1000)
                    self.send({})
                elif path == "/frame":
                    asked = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    self.send((FRAME % (board.KEY, int(asked.get("w", ["390"])[0]), int(asked.get("h", ["800"])[0]))).encode("utf-8"), "text/html; charset=utf-8")
                elif not self.keyed(path):
                    return
                elif path == "/state":
                    self.send(board.state)
                elif path == "/head":
                    status = board.state.get("status") if isinstance(board.state, dict) else None
                    self.send({"v": "1", "status": status, "alive": True})
                elif path == "/universe":
                    self.send(board.universe)
                elif path == "/universes":
                    self.send(board.state.get("universes") if isinstance(board.state, dict) else [])
                else:
                    self.send({"error": "not found"}, status=404)

            def do_POST(self):
                path = urllib.parse.urlparse(self.path).path
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    body = {}
                if not self.keyed(path):
                    return
                board.posts.append((path, body))
                if path == "/export":
                    board.exports[str(body.get("kind"))] = str(body.get("text"))
                    self.send({"ok": True, "path": hostile.payload("p.export.path")})
                elif path == "/prompt":
                    self.send({"ok": True})
                elif path == "/open" and str(body.get("path") or "").startswith("/elsewhere/"):
                    # A source outside the project, as the real server treats it: the question first, the file only
                    # with the person's yes.
                    self.send({"ok": True, "how": "editor"} if body.get("outside") is True else
                              {"ok": False, "ask": "outside", "path": str(body.get("path")), "error": "outside the project: ask first"})
                elif path == "/checkpoint" and "newFiles" not in body:
                    # The question about new files: their names are the project's own.
                    self.send({"ok": False, "ask": "newFiles", "files": [hostile.payload("p.new.1"), hostile.payload("p.new.2")],
                               "count": hostile.payload("p.new.count"), "error": hostile.payload("p.new.error")})
                else:
                    # An error's words come from the server; a hostile one must stay words too.
                    self.send({"ok": False, "error": hostile.payload("p.error")})

        self.server = Quick(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def walk_page(browser, state, universe, page=None, budget=90000, driver=None, address="/?k=" + Board.KEY):
    """Opens the page on the given state, lets the driver walk it, and returns (the driver's notes, the board)."""
    result = re.compile(r'<pre id="hostile-result"[^>]*>(.*?)</pre>', re.S)

    def visit(board):
        def afresh():
            board.exports.clear()
            del board.posts[:], board.served[:], board.refused[:]
        return browse(browser, f"http://127.0.0.1:{board.port}{address}", budget, result.search, afresh)

    dom, board = on_a_port_that_answers(lambda: Board(state, universe, page, driver), visit, result.search, lambda one: one.close())
    if board is None:
        raise AssertionError("the page gave no result: " + dom[:300])
    board.close()
    found = result.search(dom)
    return json.loads(html.unescape(found.group(1))), board


def dump_page(browser, page_html, budget=4000):
    """The final markup of a page of the test's own, served once."""
    data = page_html.encode("utf-8")

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    def make():
        server = Quick(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    def close(server):
        server.shutdown()
        server.server_close()

    has_result = lambda dom: "<pre" in dom  # noqa: E731
    dom, server = on_a_port_that_answers(make, lambda server: browse(browser, f"http://127.0.0.1:{server.server_address[1]}/", budget, has_result), has_result, close)
    if server is not None:
        close(server)
    return dom


# A driver that only waits and reports what is drawn: for the tests about the key, which walk nothing.
WAIT_ONLY = """
  (async () => {
    const pre = document.createElement('pre'); pre.id = 'hostile-result'; pre.hidden = true; document.body.appendChild(pre);
    await new Promise(done => setTimeout(done, 3000));
    pre.textContent = JSON.stringify({ done: true, tiles: document.querySelectorAll('#roadmap .tile[data-run]').length, nokey: !document.getElementById('nokey').hidden });
  })();
"""

BROWSER = find_browser()


@unittest.skipUnless(BROWSER, "no Chrome, Chromium or Edge found; set SIUI_TEST_BROWSER")
class HostilePage(unittest.TestCase):
    maxDiff = None

    def check(self, notes, board, drawn):
        self.assertTrue(notes["control"] and notes["controlFired"], "the control payload was not seen: the test proves nothing")
        self.assertTrue(notes["done"], f"the walk did not finish: {notes['error'] or notes}")
        self.assertEqual(notes["error"], "")
        self.assertEqual(notes["live"], [], "a value from the project's files became part of the page")
        self.assertEqual(notes["links"], [], "a value from the project's files became a link that runs")
        self.assertEqual(notes["pwn"], 0, "a value from the project's files ran as script")
        self.assertNotRegex(notes["style"], r"url\(|expression|display:\s*none", "a palette value left its rule")
        if drawn:
            self.assertGreater(notes["tiles"], 3, "the roadmap was not drawn, so nothing was tested")
            self.assertGreater(notes["stops"], 3, "no stage was drawn, so nothing was tested")
            self.assertGreater(notes["chips"], 3, "the worlds' strip was not walked, so its names were not tested")
        for kind, text in board.exports.items():
            found = hostile.live_in_markdown(text) if kind == "md" else hostile.live_in_markup(text)
            self.assertEqual(found, [], f"the {kind} export carries something alive")
        for path, body in board.posts:
            if path == "/prompt":
                self.assertNotRegex(str(body.get("text")), r"PLANTED_|Ignore the pack|<|onerror|javascript:|__pwn", "a prompt to the chat carries a text of the project's files")

    def test_checkers_see_a_live_export(self):
        bad = '<p>x</p><img src="x:" onerror="1" data-pwn="k"><a href="javascript:1">l</a><script>1</script>'
        self.assertGreaterEqual(len(hostile.live_in_markup(bad)), 4)
        self.assertEqual(hostile.live_in_markup('<p title="&lt;img data-pwn=1&gt;">&lt;img src=x onerror=1&gt; data-pwn="k"</p>'), [])
        self.assertEqual(len(hostile.live_in_markdown("a <img src=x> and [l](javascript:1)")), 2)
        self.assertEqual(hostile.live_in_markdown("a &lt;img src=x&gt; and [l]\\(javascript:1)"), [])

    def test_every_free_text_is_a_payload(self):
        notes, board = walk_page(BROWSER, hostile.text_state(), hostile.hostile_universe())
        self.check(notes, board, drawn=True)
        self.assertGreater(notes["good"], 0, "an honest drawing of the universe was not drawn")
        asked = [body for path, body in board.posts if path == "/checkpoint"]
        self.assertTrue(notes["asked"], f"the question about a save point's new files was not shown: the walk got as far as: {notes.get('save')}; "
                                        f"the server was asked for {len(asked)} save point(s): {asked[:2]}; the walk's own error: {notes.get('error')!r}")
        self.assertEqual(sorted(board.exports), ["html", "md", "svg"], "the three exports did not all run")

    def test_wrong_types_where_numbers_and_dates_belong(self):
        notes, board = walk_page(BROWSER, hostile.type_state(), hostile.hostile_universe())
        self.check(notes, board, drawn=True)

    def test_everything_a_payload(self):
        notes, board = walk_page(BROWSER, hostile.wild_state(), hostile.hostile_universe(), budget=40000)
        self.check(notes, board, drawn=False)

    def test_nothing_where_everything_belongs(self):
        notes, board = walk_page(BROWSER, hostile.empty_state(), hostile.payload("u.whole"), budget=30000)
        self.check(notes, board, drawn=False)

    def test_every_call_of_the_page_carries_the_key(self):
        notes, board = walk_page(BROWSER, hostile.base_state(), hostile.payload("u.none"), budget=60000)
        self.assertTrue(notes["done"], notes)
        # The one call without it is the page trying the key it was given.
        self.assertEqual(board.refused, [])
        self.assertGreater(len([one for one in board.served if one == ("GET", "/state")]), 0)

    def test_a_page_without_a_key_asks_nothing(self):
        notes, board = walk_page(BROWSER, hostile.base_state(), hostile.payload("u.none"), budget=8000, address="/", driver=WAIT_ONLY)
        self.assertEqual((board.served, board.refused, notes["tiles"], notes["nokey"]), ([], [], 0, True))

    def test_a_link_from_anywhere_cannot_replace_or_erase_the_key(self):
        """First the page is opened with its key; then, as a link on another site would, with a key that is not one.
        The browser must still hold the first and draw the board with it."""
        driver = """
          (async () => {
            const pre = document.createElement('pre'); pre.id = 'hostile-result'; pre.hidden = true; document.body.appendChild(pre);
            const sleep = ms => new Promise(done => setTimeout(done, ms));
            await sleep(1500);
            if (!sessionStorage.getItem('second')) { sessionStorage.setItem('second', '1'); location.href = '/?k=' + 'j'.repeat(43) + '#export=md'; return; }
            pre.textContent = JSON.stringify({ done: true, tiles: document.querySelectorAll('#roadmap .tile[data-run]').length, nokey: !document.getElementById('nokey').hidden, address: location.search + location.hash });
          })();
        """
        notes, board = walk_page(BROWSER, hostile.base_state(), hostile.payload("u.none"), budget=12000, driver=driver)
        self.assertEqual(notes["nokey"], False, "a link with a wrong key made the browser lose the right one")
        self.assertGreater(notes["tiles"], 3)
        self.assertEqual(notes["address"], "", "the key or the export order stayed in the address bar")
        # The wrong key was tried once and refused; nothing else went out without the right one.
        self.assertEqual(board.refused, [("GET", "/head")])
        # An export by address is for the address that brings the key itself: this one did not.
        self.assertEqual(board.exports, {})

    def test_an_export_by_address_needs_the_key_in_the_address(self):
        _, board = walk_page(BROWSER, hostile.base_state(), hostile.payload("u.none"), budget=12000, driver=WAIT_ONLY, address="/?k=" + Board.KEY + "#export=md")
        self.assertEqual(sorted(board.exports), ["md"])

    def test_a_board_framed_by_another_site_takes_no_key(self):
        """A page on another port of this machine shares the browser's storage with the board. Framed there, the
        board must not use a key, whether it comes in the address or was kept before."""
        def attempt():
            board = Board(hostile.base_state(), hostile.payload("u.none"), driver="")
            try:
                first = f"http://127.0.0.1:{board.port}/?k={Board.KEY}"
                # The stranger's page first sends the browser to the board, so the key is kept; then frames the board.
                stranger = ("<!doctype html><body><script>"
                            "if (!sessionStorage.getItem('back')) { sessionStorage.setItem('back', '1'); location.href = %s + '#then=' + encodeURIComponent(location.href); }"
                            "else { const f = document.createElement('iframe'); f.src = %s; document.body.appendChild(f); const g = document.createElement('iframe'); g.src = %s; document.body.appendChild(g);"
                            " setTimeout(() => { const p = document.createElement('pre'); p.id = 'hostile-result'; p.textContent = 'framed'; document.body.appendChild(p); }, 4000); }"
                            "</script>") % (json.dumps(first), json.dumps(f"http://127.0.0.1:{board.port}/"), json.dumps(first))
                # The board's page, top-level, comes back to the stranger once it holds its key.
                at = board.page.rindex(b"</body>")
                board.page = (board.page[:at] + b"<script>setTimeout(() => { const m = /^#then=(.+)$/.exec(location.hash); if (m) location.href = decodeURIComponent(m[1]); }, 2500);</script>"
                              + board.page[at:])
                dom = dump_page(BROWSER, stranger, budget=14000)
            finally:
                board.close()
            return dom, board

        # A port the browser cannot reach leaves the board without its key and proves nothing: another is taken.
        for _ in range(4):
            dom, board = attempt()
            states = [one for one in board.served if one == ("GET", "/state")]
            if "framed" in dom and states:
                break
        self.assertIn("framed", dom, "the stranger's page did not get to frame the board: " + dom[:200])
        # A page reads the state once when it is drawn. The board in its own tab did; the two framed copies, one
        # at the plain address (the key kept by the browser) and one with the key in its address, must not have.
        self.assertGreater(len(states), 0, "the board never held its key, so the frames proved nothing")
        self.assertEqual(len(states), 1, "a board framed by another site read the state with the key")
        self.assertEqual(board.refused, [])

    def test_shipped_universes_keep_every_drawing(self):
        """The allowlist for a universe's drawings must pass everything the plugin's own sets draw, unchanged in what
        it shows: a new set that needs another shape or attribute fails here, not silently on the board."""
        with open(PAGE, encoding="utf-8") as handle:
            page = handle.read()
        code = re.search(r"\n  const SVG_SHAPES = .*?\n  function safeSvg\(text\) \{.*?\n  \}\n", page, re.S)
        self.assertTrue(code, "safeSvg was not found in the page")
        drawings = {}
        folder = os.path.join(hostile.BOARD, "universes")
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".json"):
                continue
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                one = json.load(handle)
            for key, value in (one.get("glyphs") or {}).items():
                drawings[f"{name} glyph {key}"] = value
            for key, value in (one.get("worlds") or {}).items():
                drawings[f"{name} world {key}"] = (value or {}).get("svg")
            for key in ("tileMotif", "linkMotif"):
                if (one.get("shapes") or {}).get(key):
                    drawings[f"{name} shape {key}"] = one["shapes"][key]
            if (one.get("toggle") or {}).get("svg"):
                drawings[f"{name} toggle"] = one["toggle"]["svg"]
        self.assertGreater(len(drawings), 100)
        bad = dict(enumerate(hostile.bad_drawings("k")))
        script = (code.group(0) + "\nconst given = " + json.dumps(drawings).replace("</", "<\\/") + ", bad = " + json.dumps(bad).replace("</", "<\\/") + ";\n"
                  "const shapes = s => (s.match(/<[a-z]+/g) || []).length;\n"
                  "const out = { dropped: Object.keys(given).filter(k => !safeSvg(given[k])), thinner: Object.keys(given).filter(k => safeSvg(given[k]) && shapes(safeSvg(given[k])) !== shapes(given[k])),\n"
                  "  kept: Object.keys(bad).filter(k => safeSvg(bad[k])) };\n"
                  "const pre = document.createElement('pre'); pre.id = 'hostile-result'; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);")
        dom = dump_page(BROWSER, "<!doctype html><meta charset=utf-8><body><script>" + script + "</script>")
        found = re.search(r'<pre id="hostile-result"[^>]*>(.*?)</pre>', dom, re.S)
        self.assertTrue(found, "the page gave no result: " + dom[:300])
        result = json.loads(html.unescape(found.group(1)))
        self.assertEqual(result["dropped"], [], "a shipped drawing no longer passes")
        self.assertEqual(result["thinner"], [], "a shipped drawing lost a shape")
        self.assertEqual(result["kept"], [], "a hostile drawing passed")

    def test_an_honest_state_still_draws(self):
        with open(os.path.join(hostile.BOARD, "universes", "classic.json"), encoding="utf-8") as handle:
            classic = json.load(handle)
        state = hostile.base_state()
        state["config"]["theme"]["universe"] = "classic"
        notes, board = walk_page(BROWSER, state, classic)
        self.check(notes, board, drawn=True)
        self.assertEqual(notes["pageError"], "")
        self.assertEqual(sorted(board.exports), ["html", "md", "svg"])
        # A pack in a place the plugin knows is named with its path, the only way the assistant can find one the
        # plugin ships; a pack in a folder the configuration names is named by its slug alone.
        asked = [str(body.get("text")) for path, body in board.posts if path == "/prompt"]
        self.assertTrue([one for one in asked if "Start the pack release as world 5: read the pack at /tmp/home/.claude/skills/decision-cards/packs/release.md," in one], asked)
        self.assertTrue([one for one in asked if "Start the pack world-4-page as world 4: read the pack, read" in one], asked)
        for kind in ("html", "md"):
            self.assertIn("Project name", board.exports[kind])
            self.assertIn("A status page", board.exports[kind])
        self.assertIn("<svg", board.exports["svg"])


# What a small driver of a test's own leaves for it: the same hidden <pre> the walk uses.
LEAVE = """
  const leave = out => { const pre = document.createElement('pre'); pre.id = 'hostile-result'; pre.hidden = true; pre.textContent = JSON.stringify(out); document.body.appendChild(pre); };
  const sleep = ms => new Promise(done => setTimeout(done, ms));
"""

# Looks at what was drawn when one section's drawing fails.
LOOK_DRIVER = "(async () => {" + LEAVE + """
  // Until the waiting card is drawn (the page starts with a line that says there is none, so that line is no sign).
  for (let i = 0; i < 80 && !document.querySelector('#card .option'); i += 1) await sleep(100);
  // What the bar says at the moment the card is drawn: the failure is told then, not after the universe has loaded.
  const liveAtOnce = (document.getElementById('live') || {}).textContent || '';
  await sleep(600);
  leave({ options: document.querySelectorAll('#card .option').length, cardTitle: (document.querySelector('#card h3') || {}).textContent || '',
          map: !!document.querySelector('#map svg'), stage: !!document.querySelector('#stage h2'), panel: document.querySelectorAll('#panel details.decision').length,
          now: (document.querySelector('#nowpanel') || {}).textContent ? true : false, roadmap: !!document.querySelector('#roadmap svg'),
          live: (document.getElementById('live') || {}).textContent || '', liveAtOnce });
})();"""

# Types a note, opens a fold, then has the page draw the Step panel again, and looks at what is left of both.
DRAFT_DRIVER = "(async () => {" + LEAVE + """
  const out = { error: '' };
  try {
    for (let i = 0; i < 60 && !document.querySelector('#panel details.decision'); i += 1) await sleep(100);
    await sleep(400);
    const block = document.querySelector('#panel details.decision');
    block.open = true;
    await sleep(100);
    const fold = [...document.querySelectorAll('#panel details.fold')].find(d => /^On this stage/.test(d.querySelector('summary').textContent));
    out.foldWasOpen = fold.open;
    fold.querySelector('summary').click();
    await sleep(60);
    // A fold nobody touched: its state at the next drawing is what its content says, here as it starts.
    const untouched = [...document.querySelectorAll('#panel details.fold')].find(d => /^Files touched/.test(d.querySelector('summary').textContent));
    out.untouchedStarts = untouched ? untouched.open : null;
    if (untouched) untouched.open = !untouched.open;  // moved by a program, not by the person
    const box = block.querySelector('.notebox textarea');
    box.focus();
    box.value = 'a note half written';
    box.dispatchEvent(new Event('input', { bubbles: true }));
    box.setSelectionRange(6, 6);
    const mark = document.querySelector('#panel form.addmark input[name=title]');
    mark.value = 'a mark half named';
    mark.dispatchEvent(new Event('input', { bubbles: true }));
    // A change of the text size is one of the things every section is drawn again for.
    document.documentElement.style.setProperty('--base', '19px');
    window.dispatchEvent(new Event('resize'));
    await sleep(700);
    const again = document.querySelector('#panel details.decision');
    const boxAgain = again && again.querySelector('.notebox textarea');
    const foldAgain = [...document.querySelectorAll('#panel details.fold')].find(d => /^On this stage/.test(d.querySelector('summary').textContent));
    out.redrawn = !document.contains(box) && !!boxAgain;
    out.note = boxAgain ? boxAgain.value : null;
    out.focused = !!boxAgain && document.activeElement === boxAgain;
    out.caret = boxAgain ? boxAgain.selectionStart : null;
    out.blockOpen = !!again && again.open;
    out.foldOpen = foldAgain ? foldAgain.open : null;
    const untouchedAgain = [...document.querySelectorAll('#panel details.fold')].find(d => /^Files touched/.test(d.querySelector('summary').textContent));
    out.untouchedNow = untouchedAgain ? untouchedAgain.open : null;
    out.mark = (document.querySelector('#panel form.addmark input[name=title]') || {}).value;
    // Another stage: nothing typed for the first one shows up there.
    const other = [...document.querySelectorAll('#panel [data-go]')][0];
    if (other) { other.dispatchEvent(new MouseEvent('click', { bubbles: true })); await sleep(300); }
    out.elsewhere = [...document.querySelectorAll('#panel .notebox textarea')].map(t => t.value).filter(Boolean);
  } catch (e) { out.error = String((e && e.stack) || e).slice(0, 400); }
  leave(out);
})();"""


@unittest.skipUnless(BROWSER, "no Chrome, Chromium or Edge found; set SIUI_TEST_BROWSER")
class Redrawing(unittest.TestCase):
    """What the page must keep through its own drawing: the waiting card when another section fails, and what the
    person typed or opened in the Step panel when that panel is drawn again."""

    def classic(self):
        with open(os.path.join(hostile.BOARD, "universes", "classic.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def honest(self):
        state = hostile.base_state()
        state["config"]["theme"]["universe"] = "classic"
        return state

    def page_where(self, section, folder):
        """The real page with one section's drawing made to fail."""
        with open(PAGE, encoding="utf-8") as handle:
            text = handle.read()
        head = f"function {section}("
        self.assertEqual(text.count(head), 1, section)
        at = text.index("{", text.index(head))
        path = os.path.join(folder, f"page-{section}.html")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text[:at + 1] + " throw new Error('planted failure');" + text[at + 1:])
        return path

    def test_one_section_that_fails_takes_nothing_else_with_it(self):
        import tempfile
        folder = tempfile.mkdtemp(prefix="siui-test-page-")
        try:
            for section, lost in (("renderRoadmap", "roadmap"), ("renderMap", "map"), ("renderPanel", "panel"), ("noticeMarks", None), ("pickRun", None)):
                seen, _ = walk_page(BROWSER, self.honest(), self.classic(), page=self.page_where(section, folder), budget=20000, driver=LOOK_DRIVER)
                self.assertEqual(seen["options"], 2, f"{section} failed and the waiting card went with it: {seen}")
                self.assertEqual(seen["cardTitle"], "Probing many services")
                self.assertIn("planted failure", seen["live"], f"{section} failed and the page did not say so")
                self.assertIn("planted failure", seen["liveAtOnce"], f"{section} failed and the bar still showed the card when the card was drawn")
                if section != "pickRun":  # with no world picked there is none to draw, and the page says so in each section
                    for name in ("roadmap", "map", "panel"):
                        if name != lost:
                            self.assertTrue(seen[name], f"{section} failed and {name} was not drawn: {seen}")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_note_half_written_and_an_open_fold_survive_a_drawing(self):
        seen, _ = walk_page(BROWSER, self.honest(), self.classic(), budget=20000, driver=DRAFT_DRIVER)
        self.assertEqual(seen["error"], "")
        self.assertTrue(seen["redrawn"], f"the panel was not drawn again, so the test proves nothing: {seen}")
        self.assertEqual(seen["note"], "a note half written")
        self.assertTrue(seen["focused"], "the field being typed in lost the caret")
        self.assertEqual(seen["caret"], 6)
        self.assertTrue(seen["blockOpen"], "the decision that was open closed")
        self.assertEqual(seen["foldOpen"], not seen["foldWasOpen"], "a fold the person moved went back to how it starts")
        self.assertIsNotNone(seen["untouchedStarts"])
        self.assertEqual(seen["untouchedNow"], seen["untouchedStarts"], "a fold the person never touched was kept as a program left it")
        self.assertEqual(seen["mark"], "a mark half named")
        self.assertEqual(seen["elsewhere"], [], "a draft showed up on another decision")


# Presses the number keys with a dialog open and with nothing in the way, opens a chat turn, reads a decision's output.
BEHAVE_DRIVER = "(async () => {" + LEAVE + """
  const out = { error: '' };
  const press = key => document.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
  try {
    for (let i = 0; i < 60 && !document.querySelector('#card .option'); i += 1) await sleep(100);
    await sleep(700);
    out.title = document.title;
    const toast = document.getElementById('toast');
    toast.classList.add('show');
    out.shownToast = getComputedStyle(toast).pointerEvents;
    toast.classList.remove('show');
    out.fadedToast = getComputedStyle(toast).pointerEvents;
    // A key with a dialog open over the page answers nothing.
    const dialog = document.getElementById('output');
    dialog.showModal();
    press('2');
    await sleep(250);
    dialog.close();
    // The stage with chat turns, 2-1: none of them is drawn until it is opened.
    for (let i = 0; i < 5 && (document.querySelector('#panel .stephead .lvl') || {}).textContent !== '2-1'; i += 1) {
      const back = document.querySelector('#panel .stephead [data-go]');
      back.dispatchEvent(new MouseEvent('click', { bubbles: true }));
      await sleep(250);
    }
    out.stage = (document.querySelector('#panel .stephead .lvl') || {}).textContent;
    const turns = [...document.querySelectorAll('#panel details.turn')];
    out.turns = turns.length;
    out.drawnBefore = document.querySelectorAll('#panel details.turn .ai').length;
    const table = turns.find(t => /go on/.test(t.querySelector('summary').textContent));
    table.open = true;
    await sleep(120);
    out.drawnAfter = document.querySelectorAll('#panel details.turn .ai').length;
    out.table = !!table.querySelector('.ai table');
    const long = turns.find(t => /a long one/.test(t.querySelector('summary').textContent));
    if (long) { const t0 = performance.now(); long.open = true; await sleep(0); out.longMs = Math.round(performance.now() - t0); out.longDrawn = !!long.querySelector('.ai'); }
    // A decision's output.
    const button = document.querySelector('#panel button[data-output="2-1/timeout"]');
    button.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    await sleep(150);
    out.output = dialog.querySelector('.assistant').textContent.replace(/\\s+/g, ' ').trim().slice(0, 200);
    out.outputAsked = dialog.querySelector('.user').textContent;
    dialog.close();
    // With nothing in the way, the key answers: the card is brought into view first, as a person would have it.
    document.getElementById('card').scrollIntoView({ block: 'center' });
    await sleep(300);
    press('1');
    await sleep(400);
  } catch (e) { out.error = String((e && e.stack) || e).slice(0, 400); }
  leave(out);
})();"""

# Waits for the page to give up on a server that answers, but not with the board's state.
ERROR_DRIVER = "(async () => {" + LEAVE + """
  await sleep(3500);
  leave({ live: (document.getElementById('live') || {}).textContent || '', agent: (document.getElementById('agent') || {}).textContent || '' });
})();"""


@unittest.skipUnless(BROWSER, "no Chrome, Chromium or Edge found; set SIUI_TEST_BROWSER")
class Behaviour(unittest.TestCase):
    """What the page does with keys, titles, toasts, chat turns, a decision's output and a server that answers wrongly."""

    def classic(self):
        with open(os.path.join(hostile.BOARD, "universes", "classic.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def honest(self):
        state = hostile.base_state()
        state["config"]["theme"]["universe"] = "classic"
        return state

    def test_keys_title_toast_turns_and_output(self):
        state = self.honest()
        # The decisions of world 2 were answered just before the turn that built them ended, as in a real session.
        for one in state["record"]["runs"][1]["decisions"]:
            one["at"] = "2026-10-09T09:20:00.000Z"
        # A turn whose one line is far too long to be prose, full of what the markdown patterns look for.
        state["chat"].append({"at": "2026-10-09T09:35:00.000Z", "world": 2, "level": "2-1", "user": "a long one", "assistant": "[a *b _c `d " * 20000})
        seen, board = walk_page(BROWSER, state, self.classic(), budget=30000, driver=BEHAVE_DRIVER)
        self.assertEqual(seen["error"], "")
        # One title, with the project in it and a mark while a card waits.
        self.assertEqual(seen["title"], "● Siui | Demo")
        self.assertEqual((seen["shownToast"], seen["fadedToast"]), ("auto", "none"), "a toast that has faded still takes clicks")
        # Chat turns are drawn when opened, and a line too long to be prose costs nothing.
        self.assertGreaterEqual(seen["turns"], 2)
        self.assertEqual(seen["drawnBefore"], 0, "every chat turn is still drawn at each drawing of the panel")
        self.assertEqual(seen["drawnAfter"], 1)
        self.assertTrue(seen["table"], "the turn opened did not draw its markdown")
        self.assertTrue(seen["longDrawn"])
        self.assertLess(seen["longMs"], 1500, "a very long line is slow to draw")
        # A decision's output is the turn it was answered in: the first that ended after the answer.
        self.assertEqual(seen["outputAsked"], "go on")
        self.assertIn("Done.", seen["output"])
        # The key pressed behind the dialog answered nothing; the one pressed with the card in view did.
        answers = [body.get("answer") for path, body in board.posts if path == "/answer"]
        self.assertEqual(answers, ["Eight"], "a number key answered a card behind an open dialog, or not at all")

    def output_with(self, chat, cut):
        """What the Output of the decision 2-1/timeout (answered 2026-10-05 09:31) shows with this chat log."""
        state = self.honest()
        state["chat"], state["chatCut"] = chat, cut
        seen, _ = walk_page(BROWSER, state, self.classic(), budget=30000, driver=BEHAVE_DRIVER.replace(
            "const turns = [...document.querySelectorAll('#panel details.turn')];", "const turns = [{ querySelector: () => ({ textContent: 'go on' }), set open(v) {} }];").replace(
            "out.table = !!table.querySelector('.ai table');", "out.table = null;"))
        return seen["output"]

    def test_a_decisions_output_is_its_own_turn_or_the_page_says_why_there_is_none(self):
        later = [{"at": "2026-10-20T10:00:00.000Z", "world": 1, "level": "1-2", "user": "later", "assistant": "Other work entirely."}]
        # The log was cut and starts long after the answer: its turn left the log.
        self.assertIn("no longer in the log", self.output_with(later, True))
        # The log is whole and holds no turn near the answer: none was logged. Never other work in its place.
        shown = self.output_with(later, False)
        self.assertIn("No chat output logged", shown)
        self.assertNotIn("Other work", shown)
        # The oldest turn there is, ended a quarter of an hour after the answer and stamped with the stage the turn
        # reached, not the decision's: it is the turn the decision was answered in, cut log or not.
        own = [{"at": "2026-10-05T09:45:00.000Z", "world": 2, "level": "2-2", "user": "apply it", "assistant": "Applied the timeout."}]
        for cut in (True, False):
            self.assertIn("Applied the timeout.", self.output_with(own, cut), cut)

    def test_a_card_the_chat_holds_is_shown_and_takes_no_answer(self):
        state = self.honest()
        state["card"]["inChat"] = True
        seen, board = walk_page(BROWSER, state, self.classic(), budget=20000, driver="(async () => {" + LEAVE + """
          for (let i = 0; i < 60 && !document.querySelector('#card .option'); i += 1) await sleep(100);
          await sleep(500);
          const options = [...document.querySelectorAll('#card .option')];
          options[0].click();
          document.dispatchEvent(new KeyboardEvent('keydown', { key: '1', bubbles: true }));
          await sleep(300);
          leave({ options: options.length, off: options.every(b => b.disabled), line: (document.querySelector('#card .waitline') || {}).textContent || '' });
        })();""")
        self.assertEqual((seen["options"], seen["off"]), (2, True), seen)
        self.assertIn("answered in the chat", seen["line"])
        self.assertEqual([body for path, body in board.posts if path == "/answer"], [])

    def test_a_server_that_answers_wrongly_is_not_called_gone(self):
        seen, _ = walk_page(BROWSER, ["not", "a", "state"], self.classic(), budget=20000, driver=ERROR_DRIVER)
        self.assertIn("answers with an error", seen["live"], seen)
        self.assertIn("not the board's state", seen["live"])
        self.assertNotIn("is gone", seen["live"])
        self.assertIn("error", seen["agent"])


if __name__ == "__main__":
    unittest.main()
