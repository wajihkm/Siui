"""The board's behaviour around a waiting card and its own upkeep: which answers the server takes, when the wait for
one ends, what a file in another encoding does to the page, when the server leaves and when it hands its port on.

The real server and the real wait script, on folders of the test's own. Standard library only.

    python3 -m unittest discover -s tests -v
"""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hostile  # noqa: E402
from test_board_server import LAUNCH, SERVER, Running  # noqa: E402

WAIT = os.path.join(os.path.abspath(hostile.BOARD), "wait.py")


def load_server(name):
    spec = importlib.util.spec_from_file_location(name, SERVER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Answers(unittest.TestCase):
    """Only the card the board shows takes an answer."""

    @classmethod
    def setUpClass(cls):
        cls.board = Running()

    @classmethod
    def tearDownClass(cls):
        cls.board.close()

    def show(self, card):
        with open(os.path.join(self.board.run, "card.json"), "w", encoding="utf-8") as handle:
            json.dump(card, handle)

    def inbox(self):
        try:
            with open(os.path.join(self.board.run, "inbox-answer.json"), encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return None

    def test_an_answer_goes_to_the_card_that_is_up_and_to_no_other(self):
        # No card up: an answer sent late, after the chat took the card, is refused and leaves nothing in the inbox.
        self.show({})
        _, answer, _ = self.board.call("POST", "/answer", {"id": "stack", "answer": "Yes"})
        self.assertEqual(answer.get("ok"), False, answer)
        self.assertIn("no longer waiting", answer["error"])
        self.assertIsNone(self.inbox())
        # Another card is up.
        self.show({"id": "other", "title": "Other"})
        self.assertEqual(self.board.call("POST", "/answer", {"id": "stack", "answer": "Yes"})[1].get("ok"), False)
        self.assertIsNone(self.inbox())
        # The card itself: taken, an answer or a dismissal.
        self.show({"id": "stack", "title": "The stack", "owner": "a-session"})
        self.assertEqual(self.board.call("POST", "/answer", {"id": "stack", "answer": "Yes"})[1], {"ok": True})
        self.assertEqual((self.inbox()["id"], self.inbox()["answer"]), ("stack", "Yes"))
        self.assertEqual(self.board.call("POST", "/answer", {"id": "stack", "dismiss": True})[1], {"ok": True})
        self.assertTrue(self.inbox()["dismiss"])
        # A card the chat's dialog holds is only shown on the board: nothing reads the inbox for it.
        os.remove(os.path.join(self.board.run, "inbox-answer.json"))
        self.show({"id": "stack", "title": "The stack", "owner": "a-session", "inChat": True})
        _, answer, _ = self.board.call("POST", "/answer", {"id": "stack", "answer": "Yes"})
        self.assertEqual(answer.get("ok"), False, answer)
        self.assertIn("in the chat", answer["error"])
        self.assertIsNone(self.inbox())
        # A card file that is no card.
        for odd in ("[1]", "not json", '"text"'):
            with open(os.path.join(self.board.run, "card.json"), "w", encoding="utf-8") as handle:
                handle.write(odd)
            self.assertEqual(self.board.call("POST", "/answer", {"id": "stack", "answer": "Yes"})[1].get("ok"), False, odd)


class OddFiles(unittest.TestCase):
    """One file the server cannot read as text must not take the page away."""

    def test_a_pack_or_a_chat_log_in_another_encoding_still_gives_the_state(self):
        def prepare(root):
            packs = os.path.join(root, ".claude", "skills", "decision-cards", "packs")
            os.makedirs(packs)
            with open(os.path.join(packs, "world-2-latin.md"), "wb") as handle:
                handle.write("# World 2: caf\xe9 au lait\n\n## Level 2-1: D\xe9but\n".encode("latin-1"))
            with open(os.path.join(packs, "world-3-fine.md"), "w", encoding="utf-8") as handle:
                handle.write("# World 3: fine\n\n## Level 3-1: Start\n")
            with open(os.path.join(root, ".claude", "chat-log.jsonl"), "wb") as handle:
                handle.write(b'{"at": "2026-11-29T09:00:00.000Z", "world": 1, "level": "1-1", "user": "caf\xe9", "assistant": "ok"}\n')
                handle.write(b'\xff\xfe not a line at all\n')
                handle.write(b'{"at": "2026-11-29T09:01:00.000Z", "world": 1, "level": "1-1", "user": "second", "assistant": "ok"}\n')
        board = Running(prepare=prepare)
        try:
            status, state, _ = board.call("GET", "/state")
            self.assertEqual(status, 200, state)
            self.assertEqual(sorted(one["name"] for one in state["packs"] if one["name"].startswith("world-")), ["world-2-latin", "world-3-fine"])
            self.assertEqual([one["user"] for one in state["chat"]][-1], "second")
            self.assertEqual(len(state["chat"]), 2)
            self.assertEqual(board.call("GET", "/head")[0], 200)
            # The log is whole: nothing older exists than what the state carries.
            self.assertIs(state["chatCut"], False)
            # Rolled into a dated archive, or longer than the state carries: older turns exist.
            with open(os.path.join(board.root, ".claude", "chat-log-2026-10.jsonl"), "w", encoding="utf-8") as handle:
                handle.write('{"at": "2026-10-01T09:00:00.000Z", "user": "older", "assistant": "ok"}\n')
            self.assertIs(board.call("GET", "/state")[1]["chatCut"], True)
            os.remove(os.path.join(board.root, ".claude", "chat-log-2026-10.jsonl"))
            with open(os.path.join(board.root, ".claude", "chat-log.jsonl"), "w", encoding="utf-8") as handle:
                for n in range(450):
                    handle.write(json.dumps({"at": f"2026-11-29T09:{n // 60:02d}:{n % 60:02d}.000Z", "user": f"turn {n}", "assistant": "ok"}) + "\n")
            _, state, _ = board.call("GET", "/state")
            self.assertEqual((len(state["chat"]), state["chatCut"], state["chat"][0]["user"]), (400, True, "turn 50"))
        finally:
            board.close()


class Leaving(unittest.TestCase):
    """When the server ends by itself, and when it hands its port to newer code."""

    @classmethod
    def setUpClass(cls):
        cls.server = load_server("siui_board_server_leaving")

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="siui-test-leaving-")
        self.board = self.server.Board(argparse.Namespace(root=self.folder, run=os.path.join(self.folder, "run"), record=".claude/decisions.json",
                                                          chat=".claude/chat-log.jsonl", port=0, ipc=""), serving=False)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_a_machine_that_slept_does_not_end_the_server_but_a_stop_file_does(self):
        heartbeat = self.board.path("heartbeat")
        with open(heartbeat, "w", encoding="utf-8") as handle:
            handle.write("0")
        self.assertFalse(self.board.should_stop())
        # The heartbeat a sleeping machine wakes to: hours old.
        old = time.time() - 4 * 3600
        os.utime(heartbeat, (old, old))
        self.assertTrue(self.board.should_stop(), "a plugin that stopped beating no longer ends the server")
        self.assertFalse(self.board.should_stop(just_woke=True), "the server left before the plugin could beat again")
        # A sleep that began inside the watchdog's own turn, after it had looked at its clock: the turn began hours
        # ago by the clock read now, and the heartbeat is old for the same reason. The server stays.
        self.assertFalse(self.board.should_stop(turn_began=time.time() - 4 * 3600), "a machine that slept in the middle of the watchdog's turn woke to no server")
        # A turn that began just now and a heartbeat hours old: the plugin is gone, and so is the server.
        self.assertTrue(self.board.should_stop(turn_began=time.time()))
        # No heartbeat at all counts from the server's own start, as before.
        os.remove(heartbeat)
        self.assertFalse(self.board.should_stop(turn_began=time.time()))
        with mock.patch.object(self.board, "started", time.time() - 600):
            self.assertTrue(self.board.should_stop(turn_began=time.time()))
        with open(self.board.path("stop"), "w", encoding="utf-8"):
            pass
        self.assertTrue(self.board.should_stop(just_woke=True), "a stop file must end it at once")

    def test_the_server_binds_without_asking_for_the_machines_name(self):
        """The library's own bind looks this machine's name up, which takes many seconds on macOS: longer than the
        plugin waits for the board, so there it never started."""
        from unittest import mock
        import socket

        def slow(*_):
            raise AssertionError("the server asked the system for this machine's name")

        started = time.time()
        with mock.patch.object(socket, "getfqdn", slow), mock.patch.object(socket, "gethostbyaddr", slow):
            listener = self.server.BoardServer(("127.0.0.1", 0), self.server.make_handler(self.board))
        try:
            self.assertLess(time.time() - started, 1)
            self.assertEqual(listener.server_name, "127.0.0.1")
            self.assertEqual(listener.server_port, listener.server_address[1])
            self.assertGreater(listener.server_port, 0)
        finally:
            listener.server_close()

    def test_the_port_is_handed_only_to_code_that_compiles(self):
        self.assertTrue(self.server.code_is_sound())
        copy = os.path.join(self.folder, "board")
        os.makedirs(copy)
        for name in ("server.py", "recordfile.py", "launch.py"):
            shutil.copy(os.path.join(os.path.abspath(hostile.BOARD), name), copy)
        self.assertTrue(self.server.code_is_sound(copy))
        # A file caught in the middle of an update.
        with open(os.path.join(copy, "recordfile.py"), encoding="utf-8") as handle:
            whole = handle.read()
        with open(os.path.join(copy, "recordfile.py"), "w", encoding="utf-8") as handle:
            handle.write(whole[: len(whole) // 2] + "\ndef half(:\n")
        self.assertFalse(self.server.code_is_sound(copy))
        os.remove(os.path.join(copy, "recordfile.py"))
        self.assertFalse(self.server.code_is_sound(copy))


class Waiting(unittest.TestCase):
    """board/wait.py: the wait for the page's answer to one card."""

    def setUp(self):
        self.run_folder = tempfile.mkdtemp(prefix="siui-test-wait-")
        self.touch("alive")

    def tearDown(self):
        shutil.rmtree(self.run_folder, ignore_errors=True)

    def touch(self, name, age=0):
        path = os.path.join(self.run_folder, name)
        with open(path, "a", encoding="utf-8"):
            pass
        os.utime(path, (time.time() - age, time.time() - age))

    def write(self, name, data):
        with open(os.path.join(self.run_folder, name), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def start_wait(self, seconds):
        """Starts the wait and returns once its loop is surely turning: the wait renews its beat file at the loop's
        first turn. A fixed pause would do on a fast machine only; on a slow one the program would be paused while
        it still starts, and wake as one that never saw the sleep."""
        beat = os.path.join(self.run_folder, "session-of-this-test")
        waiting = subprocess.Popen([sys.executable, "-I", WAIT, self.run_folder, "stack", seconds, "board", beat], stdout=subprocess.PIPE, text=True)
        for _ in range(400):
            if os.path.exists(beat):
                break
            time.sleep(0.05)
        else:
            waiting.kill()
            waiting.stdout.close()
            self.fail("the wait did not start")
        time.sleep(0.3)
        return waiting

    def wait(self, *more, seconds="2"):
        return subprocess.run([sys.executable, "-I", WAIT, self.run_folder, "stack", seconds, *more], capture_output=True, text=True, timeout=60)

    def test_the_answer_ends_the_wait_and_is_taken_out_of_the_inbox(self):
        self.write("inbox-answer.json", {"id": "stack", "answer": " Yes "})
        done = self.wait()
        self.assertEqual((done.returncode, json.loads(done.stdout)), (0, {"answer": "Yes"}))
        self.assertFalse(os.path.exists(os.path.join(self.run_folder, "inbox-answer.json")))
        self.write("inbox-answer.json", {"id": "stack", "dismiss": True})
        self.assertEqual(json.loads(self.wait().stdout), {"dismissed": True})

    def test_a_page_that_went_away_ends_it_and_so_does_the_time(self):
        self.touch("alive", age=60)
        self.assertEqual(self.wait().returncode, 4)
        self.touch("alive")
        self.assertEqual(self.wait(seconds="0.3").returncode, 3)

    def test_cards_switched_to_the_chat_end_the_wait(self):
        self.write("chat-first.json", {"on": True})
        started = time.time()
        self.assertEqual(self.wait(seconds="60").returncode, 6)
        self.assertLess(time.time() - started, 30)
        # Switched off, or a file that says nothing: the wait goes on.
        for quiet in ({"on": False}, [1], "x"):
            self.write("chat-first.json", quiet)
            self.assertEqual(self.wait(seconds="0.3").returncode, 3, quiet)
        # Auto-pilot's countdown does not look at that switch.
        self.write("chat-first.json", {"on": True})
        self.write("auto.json", {"on": True})
        self.assertEqual(self.wait("auto", seconds="0.3").returncode, 3)

    @unittest.skipUnless(hasattr(signal, "SIGSTOP"), "no way to pause a program here")
    def test_a_machine_that_slept_keeps_the_card_on_the_board(self):
        """The wait is paused as a sleeping machine pauses it, long enough for the page's mark to go stale. Woken, it
        gives the page a moment to poll again instead of sending the card back to the chat at once."""
        waiting = self.start_wait("120")
        try:
            os.kill(waiting.pid, signal.SIGSTOP)
            time.sleep(6.5)
            self.touch("alive", age=3600)  # as old as the sleep was long
            os.kill(waiting.pid, signal.SIGCONT)
            time.sleep(1.5)
            self.assertIsNone(waiting.poll(), "the card left the board the moment the machine woke")
            # The page polls again, and the person answers.
            self.touch("alive")
            self.write("inbox-answer.json", {"id": "stack", "answer": "Yes"})
            out, _ = waiting.communicate(timeout=10)
            self.assertEqual((waiting.returncode, json.loads(out)), (0, {"answer": "Yes"}))
        finally:
            if waiting.poll() is None:
                waiting.kill()
            waiting.stdout.close()

    @unittest.skipUnless(hasattr(signal, "SIGSTOP"), "no way to pause a program here")
    def test_a_sleep_longer_than_what_was_left_of_the_wait_keeps_the_card_too(self):
        """Nearly every real sleep outlasts the wait's remaining time. The wait must see the gap before it looks at
        its clock, or it ends at once and its successor finds the stale mark."""
        waiting = self.start_wait("3")
        try:
            os.kill(waiting.pid, signal.SIGSTOP)
            time.sleep(6.5)
            self.touch("alive", age=3600)
            os.kill(waiting.pid, signal.SIGCONT)
            time.sleep(1.2)
            self.assertIsNone(waiting.poll(), "the wait ended the moment the machine woke")
            self.touch("alive")
            self.write("inbox-answer.json", {"id": "stack", "answer": "Yes"})
            out, _ = waiting.communicate(timeout=10)
            self.assertEqual((waiting.returncode, json.loads(out)), (0, {"answer": "Yes"}))
        finally:
            if waiting.poll() is None:
                waiting.kill()
            waiting.stdout.close()

    def with_a_sleep_before(self, reading, answered=True):
        """Runs the wait in this process on a clock of the test's own, which jumps an hour just before the wait reads
        the time for the `reading`-th time: a machine goes to sleep wherever the loop happens to be, not only in its
        pause. The page's mark keeps its real time, so after the jump it is an hour old, as after a sleep. Three
        pauses on, the page has polled again and the person answers (`answered`). Returns (exit code, output)."""
        spec = importlib.util.spec_from_file_location(f"siui_wait_{reading}", WAIT)
        waiting = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(waiting)
        clock = {"now": time.time(), "readings": 0, "pauses": 0}

        def told():
            clock["readings"] += 1
            if clock["readings"] == reading:
                clock["now"] += 3600
            return clock["now"]

        def paused(seconds):
            clock["now"] += seconds
            clock["pauses"] += 1
            if clock["pauses"] == 3 and answered:
                self.write("inbox-answer.json", {"id": "stack", "answer": "Yes"})
            if clock["pauses"] > 600:
                raise AssertionError("the wait never ended")

        said = io.StringIO()
        with mock.patch.object(waiting.time, "time", told), mock.patch.object(waiting.time, "sleep", paused), \
                mock.patch.object(sys, "argv", ["wait.py", self.run_folder, "stack", "120", "board"]), contextlib.redirect_stdout(said):
            with self.assertRaises(SystemExit) as ended:
                waiting.main()
        return ended.exception.code, said.getvalue(), clock

    def test_a_sleep_that_begins_anywhere_in_the_loop_keeps_the_card(self):
        # The first two readings are made before the loop turns. From the third on, every reading of four turns:
        # the top of a turn, and the look at the page's mark in its middle.
        for reading in range(3, 14):
            code, said, clock = self.with_a_sleep_before(reading)
            self.assertEqual((code, said.strip()), (0, '{"answer": "Yes"}'), f"the card left the board: the machine slept just before the wait's reading {reading} of the time")
            self.assertEqual(clock["pauses"], 3, reading)

    def test_after_a_sleep_the_page_has_its_moment_and_no_more(self):
        # The page never polls again: the card goes back to the chat once the moment has passed, not before, not never.
        for reading in (3, 4, 5, 6):
            code, _, clock = self.with_a_sleep_before(reading, answered=False)
            self.assertEqual(code, 4, reading)
            self.assertGreaterEqual(clock["pauses"], 195, f"reading {reading}: the card left after {clock['pauses'] / 10} seconds")
            self.assertLessEqual(clock["pauses"], 205, reading)

    def test_the_wait_renews_its_sessions_beat_and_no_other_file(self):
        beat = os.path.join(self.run_folder, "session-abc")
        self.assertEqual(self.wait("board", beat, seconds="0.4").returncode, 3)
        self.assertTrue(os.path.exists(beat))
        self.assertLess(time.time() - os.path.getmtime(beat), 5)
        # A path that is not one of the run folder's own beat files is left alone.
        outside = tempfile.mkdtemp(prefix="siui-test-elsewhere-")
        try:
            for path in (os.path.join(outside, "session-abc"), os.path.join(self.run_folder, "key"), os.path.join(self.run_folder, "..", "session-x")):
                self.assertEqual(self.wait("board", path, seconds="0.3").returncode, 3)
                self.assertFalse(os.path.exists(path), path)
        finally:
            shutil.rmtree(outside, ignore_errors=True)

    def test_the_launcher_clears_the_beats_of_sessions_long_gone(self):
        self.touch("session-old", age=2 * 86400)
        self.touch("session-fresh", age=60)
        self.touch("heartbeat", age=2 * 86400)
        done = subprocess.run([sys.executable, "-I", LAUNCH, "folder", self.run_folder], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        left = sorted(os.listdir(self.run_folder))
        self.assertNotIn("session-old", left)
        self.assertIn("session-fresh", left)
        self.assertIn("heartbeat", left)

    @unittest.skipUnless(hasattr(signal, "SIGSTOP"), "no way to pause a program here")
    def test_a_page_that_stays_away_after_the_sleep_still_ends_the_wait(self):
        waiting = self.start_wait("120")
        try:
            os.kill(waiting.pid, signal.SIGSTOP)
            time.sleep(6.5)
            self.touch("alive", age=3600)
            os.kill(waiting.pid, signal.SIGCONT)
            waiting.wait(timeout=40)
            self.assertEqual(waiting.returncode, 4)
        finally:
            if waiting.poll() is None:
                waiting.kill()
            waiting.stdout.close()


class WhatTheChatIsTold(unittest.TestCase):
    """The lines the board writes to the chat keep the assistant from needless work."""

    def git(self, *args):
        done = subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", *args],
                              cwd=self.repo, capture_output=True, text=True, timeout=60)
        return done.stdout.strip()

    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="siui-test-repo-")
        self.git("init", "-q", "-b", "main")
        self.board = Running(inside=self.repo)
        with open(os.path.join(self.board.root, "app.txt"), "w", encoding="utf-8") as handle:
            handle.write("one\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")

    def tearDown(self):
        self.board.close()

    def test_after_a_return_the_kept_entry_is_the_persons_and_nothing_is_asked_about_it(self):
        _, saved, _ = self.board.call("POST", "/checkpoint", {"title": "before", "world": 1, "level": "1-1", "newFiles": "all"})
        self.assertEqual(saved.get("ok"), True, saved)
        # Nothing changed since: nothing is kept, and nothing is said about a kept entry.
        self.assertEqual(self.board.call("POST", "/revert", {"id": saved["id"]})[1].get("ok"), True)
        self.assertNotIn("ask me nothing", self.board.prompts()[-1])
        with open(os.path.join(self.board.root, "app.txt"), "w", encoding="utf-8") as handle:
            handle.write("two\n")
        _, back, _ = self.board.call("POST", "/revert", {"id": saved["id"]})
        self.assertEqual(back.get("ok"), True, back)
        told = self.board.prompts()[-1]
        self.assertIn("kept as a git stash entry", told)
        self.assertIn("leave it as it is, and ask me nothing about it", told)
        self.assertIn("Re-read the files", told)


if __name__ == "__main__":
    unittest.main()
