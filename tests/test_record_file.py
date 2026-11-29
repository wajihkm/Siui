"""The record's file between its two writers: the plugin's hooks, which write through the launcher, and the board's
server. What one wrote must never be undone by the other, and a file that cannot be read must never be written over.

The merge is tried on records of the test's own; the lock and the launcher by real programs writing at once; the
server by the real one, asked over HTTP while the launcher writes beside it. Standard library only.

    python3 -m unittest discover -s tests -v
"""
import copy
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hostile  # noqa: E402
from test_board_server import LAUNCH, Running  # noqa: E402

sys.path.insert(0, os.path.abspath(hostile.BOARD))
import recordfile  # noqa: E402


def decision(level, key, **more):
    return dict({"level": level, "id": key, "title": key, "answer": "yes", "isOther": False, "at": "2026-11-27T09:00:00.000Z", "sources": []}, **more)


def record():
    """A record as the plugin reads it: one open world with three answers and a chat note, one mark."""
    return {"format": 1, "runs": [{
        "id": "demo/world-1", "target": "demo", "pack": "scaffold", "world": 1, "startedAt": "2026-11-27", "finishedAt": None,
        "levels": {"1-1": "done", "1-2": "open"}, "levelTitles": {"1-1": "Start"}, "levelCounts": {"1-1": 2},
        "decisions": [decision("1-1", "name"), decision("1-1", "stack"), decision("1-2", "tests"),
                      decision("1-2", "said-in-chat", via="chat")]}],
        "events": [{"id": "enemy-leak-090000", "kind": "enemy", "title": "A leak", "world": 1, "level": "1-1", "at": "2026-11-27T09:00:00Z", "status": "open"}]}


def find(data, level, key):
    return next((one for run in data["runs"] if isinstance(run, dict) for one in run["decisions"]
                 if isinstance(one, dict) and one["level"] == level and one["id"] == key), None)


class Merging(unittest.TestCase):
    """`merge(base, mine, disk)`: the file as it is now, with what the plugin changed since it read it."""

    def test_what_the_board_did_meanwhile_stays(self):
        base = record()
        disk = copy.deepcopy(base)
        disk["runs"][0]["decisions"] = [one for one in disk["runs"][0]["decisions"] if one["id"] != "tests"]  # Back on the board
        del disk["runs"][0]["levels"]["1-2"]
        disk["events"][0].update(status="done", doneAt="2026-11-27T09:05:00Z")  # a mark done
        find(disk, "1-1", "name")["notes"] = [{"at": "t1", "text": "first"}, {"at": "t2", "text": "second"}]  # a second note
        find(disk, "1-1", "stack")["queued"] = True  # queued
        disk["events"].append({"id": "powerup-idea-090600", "kind": "powerup", "title": "An idea", "world": 1, "level": "1-1", "at": "t", "status": "open"})
        mine = copy.deepcopy(base)
        find(mine, "1-1", "name")["notes"] = [{"at": "t1", "text": "first"}]  # as it was read: one note
        base = copy.deepcopy(mine)
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))  # an answer
        find(mine, "1-1", "name")["built"] = True  # upkeep on an older one
        mine["events"].append({"id": "check-ci-090700", "kind": "check", "title": "CI", "world": 1, "level": "1-2", "at": "t", "status": "open"})
        merged = recordfile.merge(base, mine, disk)
        self.assertIsNone(find(merged, "1-2", "tests"), "a card taken back on the board came back")
        self.assertEqual(merged["events"][0]["status"], "done", "a mark done on the board was opened again")
        self.assertEqual([one["text"] for one in find(merged, "1-1", "name")["notes"]], ["first", "second"], "the board's second note was lost")
        self.assertTrue(find(merged, "1-1", "stack")["queued"])
        self.assertTrue(find(merged, "1-1", "name")["built"], "the plugin's own change was lost")
        self.assertIsNotNone(find(merged, "1-2", "deploy"), "the plugin's answer was lost")
        self.assertEqual([one["id"] for one in merged["events"]], ["enemy-leak-090000", "powerup-idea-090600", "check-ci-090700"])

    def test_what_the_plugin_took_back_goes_whatever_the_board_wrote_on_it(self):
        base = record()
        mine = copy.deepcopy(base)
        mine["runs"][0]["decisions"] = [one for one in mine["runs"][0]["decisions"] if one["id"] != "tests"]
        del mine["runs"][0]["levels"]["1-2"]
        disk = copy.deepcopy(base)
        find(disk, "1-2", "tests")["note"] = "a note on it"
        merged = recordfile.merge(base, mine, disk)
        self.assertIsNone(find(merged, "1-2", "tests"))
        self.assertNotIn("1-2", merged["runs"][0]["levels"])
        self.assertIsNotNone(find(merged, "1-2", "said-in-chat"), "a decision nobody touched went with it")

    def test_upkeep_does_not_bring_back_a_card_the_board_took_back_but_a_new_answer_does(self):
        base = record()
        disk = copy.deepcopy(base)
        disk["runs"][0]["decisions"] = [one for one in disk["runs"][0]["decisions"] if one["id"] != "tests"]
        upkeep = copy.deepcopy(base)
        find(upkeep, "1-2", "tests").update(built=True, cost=0.12)
        self.assertIsNone(find(recordfile.merge(base, upkeep, disk), "1-2", "tests"))
        again = copy.deepcopy(base)
        find(again, "1-2", "tests").update(answer="no", at="2026-11-27T10:00:00.000Z")
        self.assertEqual(find(recordfile.merge(base, again, disk), "1-2", "tests")["answer"], "no")

    def test_an_answer_given_again_keeps_the_notes_written_on_the_board(self):
        """The plugin makes a card answered again anew, without what the board wrote on the old entry. Whether that
        was written before the plugin read the record (the usual case) or between its read and its write, it stays."""
        for when in ("before the read", "between the read and the write"):
            base = record()
            find(base, "1-2", "tests").update(via="skipped", answer="skipped", why="left for later")
            disk = copy.deepcopy(base)
            written = {"notes": [{"at": "t", "text": "think about CI"}], "note": "think about CI", "queued": True, "built": True}
            find(disk, "1-2", "tests").update(written)
            if when == "before the read":
                base = copy.deepcopy(disk)
            mine = copy.deepcopy(base)
            at = next(i for i, one in enumerate(mine["runs"][0]["decisions"]) if one["id"] == "tests")
            mine["runs"][0]["decisions"][at] = decision("1-2", "tests", answer="pytest")  # a new entry: no `via`, no `why`, no notes
            merged = find(recordfile.merge(base, mine, disk), "1-2", "tests")
            self.assertEqual(merged["answer"], "pytest", when)
            self.assertNotIn("via", merged, when)
            self.assertNotIn("why", merged, "a field of the plugin's own that it took out stayed")
            for field, value in written.items():
                self.assertEqual(merged.get(field), value, f"{field}, written on the board {when}, was lost")

    def test_after_git_brought_another_branchs_record_what_is_held_goes_over_it_whole(self):
        """A road switch or a merge puts the other road's record on disk, older than what the plugin holds. It then
        writes whole: each entry it holds goes over the file's, and what the file alone has stays."""
        held = record()  # the road worked on: a mark done, a note, a card answered that the other road has as skipped
        held["events"][0].update(status="done", doneAt="2026-11-27T10:00:00Z")
        find(held, "1-1", "name")["notes"] = [{"at": "t", "text": "written on this road"}]
        held["runs"][0]["decisions"].append(decision("1-2b", "on-this-road"))
        held["runs"].append({"id": "demo/side", "target": "demo", "pack": "side", "world": 0, "startedAt": "2026-11-27", "finishedAt": None,
                             "levels": {}, "decisions": [decision("0-202611", "aside", via="chat")]})
        other = record()  # the other road's file, as git brought it
        find(other, "1-2", "tests").update(via="skipped", answer="skipped", notes=[{"at": "t", "text": "a note on the other road"}])
        other["events"][0]["doneAt"] = "stale"
        other["runs"][0].update(finishedAt="2026-11-01", abandonedAt="2026-11-01")
        other["runs"][0]["levels"]["1-2a"] = "open"
        other["runs"][0]["decisions"].append(decision("1-2a", "on-the-other-road"))
        other["events"].append({"id": "check-other-090900", "kind": "check", "title": "Other", "world": 1, "level": "1-2a", "at": "t", "status": "open"})
        merged = recordfile.merge(copy.deepcopy(held), held, other, whole=True)
        self.assertEqual(merged["events"][0], held["events"][0])
        self.assertEqual(find(merged, "1-1", "name")["notes"][0]["text"], "written on this road")
        self.assertEqual(find(merged, "1-2", "tests")["answer"], "yes")
        self.assertNotIn("via", find(merged, "1-2", "tests"), "an answered card took the other road's skipped mark")
        self.assertEqual(find(merged, "1-2", "tests")["notes"][0]["text"], "a note on the other road")
        self.assertIsNone(merged["runs"][0]["finishedAt"])
        self.assertNotIn("abandonedAt", merged["runs"][0])
        self.assertEqual(merged["runs"][0]["levels"], {"1-1": "done", "1-2": "open", "1-2a": "open"})
        self.assertIsNotNone(find(merged, "1-2b", "on-this-road"))
        self.assertIsNotNone(find(merged, "1-2a", "on-the-other-road"), "what the other road alone had was lost")
        self.assertIsNotNone(find(merged, "0-202611", "aside"), "a side quest noted on this road was lost")
        self.assertEqual([one["id"] for one in merged["events"]], ["enemy-leak-090000", "check-other-090900"])

    def test_worlds_from_both_sides_and_the_stages_of_one_key_by_key(self):
        base = record()
        mine = copy.deepcopy(base)
        mine["runs"][0]["finishedAt"] = "2026-11-27"
        mine["runs"][0]["levels"]["1-2"] = "done"
        mine["runs"].append({"id": "demo/world-2", "target": "demo", "pack": "ad-hoc", "world": 2, "startedAt": "2026-11-27", "finishedAt": None,
                             "levels": {}, "decisions": [decision("2-1", "first")]})
        disk = copy.deepcopy(base)
        disk["runs"][0]["levelTitles"]["1-2"] = "Tests"
        disk["runs"].insert(0, {"id": "demo/side", "target": "demo", "pack": "side", "world": 0, "startedAt": "2026-11-27", "finishedAt": None,
                                "levels": {}, "decisions": [decision("0-202611", "aside", via="chat")]})
        merged = recordfile.merge(base, mine, disk)
        self.assertEqual([run["id"] for run in merged["runs"]], ["demo/side", "demo/world-1", "demo/world-2"])
        world = merged["runs"][1]
        self.assertEqual(world["finishedAt"], "2026-11-27")
        self.assertEqual(world["levels"], {"1-1": "done", "1-2": "done"})
        self.assertEqual(world["levelTitles"], {"1-1": "Start", "1-2": "Tests"})

    def test_what_the_file_holds_that_the_plugin_does_not_know_stays(self):
        base = record()
        disk = copy.deepcopy(base)
        disk["somethingNew"] = {"kept": True}
        disk["runs"].append("not a run")
        disk["runs"].append({"world": 9, "decisions": [decision("9-1", "no-id-on-its-run")]})
        disk["runs"][0]["decisions"].append("not a decision")
        disk["runs"][0]["decisions"][0]["fieldOfLater"] = 5
        mine = copy.deepcopy(base)
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))
        merged = recordfile.merge(base, mine, disk)
        self.assertEqual(merged["somethingNew"], {"kept": True})
        self.assertIn("not a run", merged["runs"])
        self.assertTrue(any(isinstance(run, dict) and run.get("world") == 9 for run in merged["runs"]))
        self.assertIn("not a decision", merged["runs"][0]["decisions"])
        self.assertEqual(find(merged, "1-1", "name")["fieldOfLater"], 5)
        self.assertIsNotNone(find(merged, "1-2", "deploy"))

    def test_nothing_changed_writes_the_file_as_it_is(self):
        base = record()
        disk = copy.deepcopy(base)
        disk["runs"][0]["decisions"].pop()
        self.assertEqual(recordfile.merge(base, copy.deepcopy(base), disk), disk)

    def test_with_no_file_what_is_held_is_written_whole(self):
        mine = record()
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))
        self.assertEqual(recordfile.merge(record(), mine, None), mine)

    def test_true_is_not_one(self):
        self.assertFalse(recordfile.same(True, 1))
        self.assertFalse(recordfile.same({"a": [1]}, {"a": [True]}))
        self.assertTrue(recordfile.same({"a": 1, "b": [2]}, {"b": [2], "a": 1}))


class Writing(unittest.TestCase):
    """The file itself: under a lock two programs share, whole, and never over one that cannot be read."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="siui-test-record-")
        self.path = os.path.join(self.folder, "project", ".claude", "decisions.json")
        self.lock = os.path.join(self.folder, "record.lock")
        os.makedirs(os.path.dirname(self.path))

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def on_disk(self, data=None, text=None):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(text if text is not None else json.dumps(data))

    def held(self):
        with open(self.path, encoding="utf-8") as handle:
            return handle.read()

    def launcher(self, base, mine, name="one"):
        """What the plugin does for a write: the two records into files, then the launcher. Returns its line of JSON."""
        files = [os.path.join(self.folder, f"record-{name}-{kind}.json") for kind in ("base", "mine")]
        for path, data in zip(files, (base, mine)):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(data if isinstance(data, str) else json.dumps(data))
        done = subprocess.run([sys.executable, "-I", LAUNCH, "record", self.lock, self.path, *files], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse([one for one in files if os.path.exists(one)], "the launcher left the files it was handed")
        return json.loads(done.stdout.strip().split("\n")[-1])

    def test_the_launcher_writes_the_plugins_change_into_the_file_as_it_is(self):
        base = record()
        disk = copy.deepcopy(base)
        find(disk, "1-1", "name")["note"] = "from the board"
        self.on_disk(disk)
        mine = copy.deepcopy(base)
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))
        self.assertEqual(self.launcher(base, mine), {"ok": True})
        after = json.loads(self.held())
        self.assertEqual(find(after, "1-1", "name")["note"], "from the board")
        self.assertIsNotNone(find(after, "1-2", "deploy"))
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["decisions.json"], "a temporary file was left beside the record")

    def test_the_launcher_lays_the_whole_record_over_another_branchs(self):
        held = record()
        held["events"][0]["status"] = "done"
        other = record()
        other["runs"][0]["decisions"].append(decision("1-2a", "on-the-other-road"))
        self.on_disk(other)
        files = [os.path.join(self.folder, f"record-whole-{kind}.json") for kind in ("base", "mine")]
        for path in files:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(held, handle)
        done = subprocess.run([sys.executable, "-I", LAUNCH, "record", self.lock, self.path, *files, "whole"], capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(done.stdout.strip()), {"ok": True}, done.stderr)
        after = json.loads(self.held())
        self.assertEqual(after["events"][0]["status"], "done", "with the same record read and held, nothing would be written but for `whole`")
        self.assertIsNotNone(find(after, "1-2a", "on-the-other-road"))
        # Any other sixth word is no verb of the launcher: nothing is written.
        for path in files:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(record(), handle)
        done = subprocess.run([sys.executable, "-I", LAUNCH, "record", self.lock, self.path, *files, "all"], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 2)
        self.assertEqual(json.loads(self.held()), after)
        for path in files:
            os.remove(path)

    def test_a_first_record_is_made_with_its_folder(self):
        shutil.rmtree(os.path.dirname(self.path))
        self.assertEqual(self.launcher({"format": 1, "runs": [], "events": []}, record()), {"ok": True})
        self.assertEqual(json.loads(self.held()), record())

    def test_a_file_that_cannot_be_read_is_never_written_over(self):
        mine = record()
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))
        for broken in ('{"format": 1, "runs": [', "<<<<<<< HEAD\n{}\n=======\n{}\n>>>>>>> road\n", '["a list"]', '{"runs": "not a list"}'):
            self.on_disk(text=broken)
            said = self.launcher(record(), mine)
            self.assertEqual((said["ok"], said["why"]), (False, "unreadable"), said)
            self.assertEqual(self.held(), broken, "a file that could not be read was written over")
        with self.assertRaises(recordfile.Unreadable):
            recordfile.put(self.path, record(), mine, self.lock)
        with open(self.path, "wb") as handle:
            handle.write(b'{"runs": ["\xff\xfe"]}')
        with self.assertRaises(recordfile.Unreadable):
            recordfile.read(self.path, pause=0)

    def test_an_empty_file_is_no_record_yet(self):
        self.on_disk(text="  \n")
        self.assertIsNone(recordfile.read(self.path))
        self.assertEqual(self.launcher({"format": 1, "runs": []}, record()), {"ok": True})
        self.assertEqual(json.loads(self.held()), record())

    def test_a_record_gone_for_a_moment_is_waited_for(self):
        """git takes a file away and writes it again: a write that lands in between waits, then lays its change over
        what came back. What it holds is written whole only when the file stays away."""
        base = record()
        mine = copy.deepcopy(base)
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))
        back = copy.deepcopy(base)
        find(back, "1-1", "name")["note"] = "came back with this"
        # The file comes back while the write waits for it: at the first of its pauses, not after a time of the
        # test's own, which a slow machine would stretch past the wait.
        pauses = []

        def comes_back(seconds):
            pauses.append(seconds)
            if len(pauses) == 1:
                self.on_disk(back)

        with mock.patch.object(recordfile.time, "sleep", comes_back):
            recordfile.put(self.path, base, mine, self.lock)
        self.assertEqual(len(pauses), 1, "the write did not wait for the file, or went on waiting once it was back")
        after = json.loads(self.held())
        self.assertEqual(find(after, "1-1", "name").get("note"), "came back with this")
        self.assertIsNotNone(find(after, "1-2", "deploy"))
        os.remove(self.path)
        recordfile.put(self.path, base, mine, self.lock)
        self.assertEqual(json.loads(self.held()), mine)

    def test_a_rename_windows_refuses_for_a_moment_is_tried_again(self):
        """On Windows a file another program has open to read cannot be renamed over; the page reads the record every
        moment. The rename is tried again there, and a refusal that lasts is still an error, the old file whole."""
        self.on_disk(record())
        real, calls = os.replace, []

        def refused_twice(source, target):
            calls.append(source)
            if len(calls) <= 2:
                raise PermissionError(13, "Access is denied")
            return real(source, target)

        mine = record()
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))
        with mock.patch.object(recordfile.os, "name", "nt"), mock.patch.object(recordfile.os, "replace", refused_twice):
            recordfile.put(self.path, record(), mine, self.lock)
        self.assertEqual(len(calls), 3)
        self.assertIsNotNone(find(json.loads(self.held()), "1-2", "deploy"))
        before = self.held()
        # Elsewhere a refusal is no passing thing, and one that lasts on Windows is an error too: nothing half-written, no file left.
        for name in ("posix", "nt"):
            with mock.patch.object(recordfile.os, "name", name), mock.patch.object(recordfile.os, "replace", side_effect=PermissionError(13, "denied")) as tried:
                with self.assertRaises(PermissionError):
                    recordfile.replace(self.path + ".x", self.path, tries=3, pause=0)
                self.assertEqual(tried.call_count, 1 if name == "posix" else 3)
        with mock.patch.object(recordfile.os, "replace", side_effect=PermissionError(13, "denied")):
            with self.assertRaises(PermissionError):
                recordfile.put(self.path, record(), mine, self.lock)
        self.assertEqual(self.held(), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["decisions.json"])

    def test_what_is_handed_in_must_be_a_record(self):
        self.on_disk(record())
        before = self.held()
        self.assertEqual(self.launcher(record(), "not json")["why"], "input")
        self.assertEqual(self.launcher(record(), {"runs": "no"})["why"], "input")
        self.assertEqual(self.held(), before)

    @unittest.skipIf(os.name == "nt", "file modes are Unix's")
    def test_the_file_keeps_its_mode_and_its_letters(self):
        base = record()
        self.on_disk(base)
        os.chmod(self.path, 0o600)
        mine = copy.deepcopy(base)
        mine["runs"][0]["decisions"].append(decision("1-2", "arabic", title="قرار النشر", answer="نعم"))
        self.assertEqual(self.launcher(base, mine), {"ok": True})
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)
        self.assertIn("قرار النشر", self.held())
        self.assertTrue(self.held().endswith("}\n"))
        # Half of a surrogate pair cannot be written as text: the file is then written with escapes, still whole.
        mine["runs"][0]["decisions"].append(decision("1-2", "half", title="\ud83d"))
        self.assertEqual(self.launcher(base, mine, "two"), {"ok": True})
        self.assertEqual(find(json.loads(self.held()), "1-2", "half")["title"], "\ud83d")

    def test_one_holder_at_a_time_and_none_left_by_a_program_that_died(self):
        hold = ("import sys, time; sys.path.insert(0, sys.argv[1]); import recordfile\n"
                "with recordfile.locked(sys.argv[2]):\n    print('held', flush=True); time.sleep(float(sys.argv[3]))\n")
        holder = subprocess.Popen([sys.executable, "-I", "-c", hold, os.path.abspath(hostile.BOARD), self.lock, "30"], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            started = time.monotonic()
            with self.assertRaises(recordfile.Busy):
                with recordfile.locked(self.lock, wait=0.3):
                    self.fail("the lock was given to two at once")
            self.assertGreaterEqual(time.monotonic() - started, 0.3)
            # The launcher says so in its line, and writes nothing.
            self.on_disk(record())
            before = self.held()
        finally:
            holder.kill()
            holder.wait()
            holder.stdout.close()
        # The holder died without letting go: the system dropped its lock with it.
        with recordfile.locked(self.lock, wait=2):
            pass
        self.assertEqual(self.held(), before)

    def test_a_folder_that_cannot_hold_a_lock_does_not_stop_a_write(self):
        self.on_disk(record())
        mine = record()
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))
        recordfile.put(self.path, record(), mine, os.path.join(self.folder, "no", "such", "folder", "record.lock"))
        self.assertIsNotNone(find(json.loads(self.held()), "1-2", "deploy"))

    def test_many_writers_at_once_lose_nothing(self):
        """Eight launchers each hand in one answer on the record as they read it at the start, while another writer
        (as the board's server does) adds notes under the same lock. Every answer and every note is in the file after."""
        base = record()
        self.on_disk(base)
        writers = []
        for n in range(8):
            mine = copy.deepcopy(base)
            mine["runs"][0]["decisions"].append(decision("1-2", f"answer-{n}"))
            files = [os.path.join(self.folder, f"record-{n}-{kind}.json") for kind in ("base", "mine")]
            for path, data in zip(files, (base, mine)):
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(data, handle)
            writers.append([sys.executable, "-I", LAUNCH, "record", self.lock, self.path, *files])
        notes = 12

        def board():
            for n in range(notes):
                with recordfile.locked(self.lock):
                    data = recordfile.read(self.path)
                    find(data, "1-1", "name").setdefault("notes", []).append({"at": str(n), "text": f"note {n}"})
                    time.sleep(0.005)  # the read-modify-write takes a moment: time for a launcher to try
                    recordfile.write_json(self.path, data)
                time.sleep(0.01)

        beside = threading.Thread(target=board)
        beside.start()
        running = [subprocess.Popen(one, stdout=subprocess.PIPE, text=True) for one in writers]
        said = [json.loads(one.communicate(timeout=60)[0].strip().split("\n")[-1]) for one in running]
        beside.join()
        self.assertEqual(said, [{"ok": True}] * 8)
        after = json.loads(self.held())
        self.assertEqual(sorted(one["id"] for one in after["runs"][0]["decisions"] if one["id"].startswith("answer-")), [f"answer-{n}" for n in range(8)])
        self.assertEqual([one["text"] for one in find(after, "1-1", "name")["notes"]], [f"note {n}" for n in range(notes)])
        self.assertEqual(len(after["runs"][0]["decisions"]), 4 + 8)


class BesideTheServer(unittest.TestCase):
    """The real server and the launcher on one record."""

    def setUp(self):
        self.board = Running()
        self.path = os.path.join(self.board.root, ".claude", "decisions.json")
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(record(), handle)

    def tearDown(self):
        self.board.close()

    def on_disk(self):
        with open(self.path, encoding="utf-8") as handle:
            return json.load(handle)

    def plugin_writes(self, base, mine, name="one"):
        files = [os.path.join(self.board.run, f"record-{name}-{kind}.json") for kind in ("base", "mine")]
        for path, data in zip(files, (base, mine)):
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
        done = self.board.launcher("record", os.path.join(self.board.run, "record.lock"), self.path, *files)
        return json.loads(done.stdout.strip().split("\n")[-1])

    def test_what_was_done_on_the_board_survives_the_plugins_write(self):
        base = self.on_disk()  # the plugin reads the record...
        for path, body in (("/note", {"level": "1-1", "id": "name", "note": "first"}), ("/note", {"level": "1-1", "id": "name", "note": "second"}),
                           ("/back", {}), ("/event", {"id": "enemy-leak-090000", "status": "done"}),
                           ("/queue", {"level": "1-1", "id": "stack", "queued": True})):
            status, answer, _ = self.board.call("POST", path, body)
            self.assertEqual((status, answer.get("ok")), (200, True), (path, answer))
        mine = copy.deepcopy(base)  # ...and writes it a moment later, with an answer of its own
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))
        self.assertEqual(self.plugin_writes(base, mine), {"ok": True})
        after = self.on_disk()
        self.assertEqual([one["text"] for one in find(after, "1-1", "name")["notes"]], ["first", "second"])
        self.assertIsNone(find(after, "1-2", "tests"), "the card taken back on the board came back")
        self.assertEqual(after["events"][0]["status"], "done")
        self.assertTrue(find(after, "1-1", "stack")["queued"])
        self.assertIsNotNone(find(after, "1-2", "deploy"))

    def test_the_board_waits_for_the_plugin_and_says_so_when_it_cannot(self):
        hold = ("import sys, time; sys.path.insert(0, sys.argv[1]); import recordfile\n"
                "with recordfile.locked(sys.argv[2]):\n    print('held', flush=True); time.sleep(float(sys.argv[3]))\n")
        lock = os.path.join(self.board.run, "record.lock")
        # Held for a moment: the board's change waits and lands.
        # Three seconds, of which the call must meet at least one: room for a slow machine between the two lines.
        holder = subprocess.Popen([sys.executable, "-I", "-c", hold, os.path.abspath(hostile.BOARD), lock, "3"], stdout=subprocess.PIPE, text=True)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        started = time.monotonic()
        _, answer, _ = self.board.call("POST", "/note", {"level": "1-1", "id": "name", "note": "waited"})
        self.assertEqual(answer.get("ok"), True, answer)
        self.assertGreaterEqual(time.monotonic() - started, 1.0)
        holder.wait()
        holder.stdout.close()
        # Held for too long: the board changes nothing and says why.
        holder = subprocess.Popen([sys.executable, "-I", "-c", hold, os.path.abspath(hostile.BOARD), lock, "30"], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            before = self.on_disk()
            _, answer, _ = self.board.call("POST", "/note", {"level": "1-1", "id": "name", "note": "never"})
            self.assertEqual(answer.get("ok"), False, answer)
            self.assertIn("another program", answer["error"])
            self.assertEqual(self.on_disk(), before)
        finally:
            holder.kill()
            holder.wait()
            holder.stdout.close()

    def test_a_record_that_cannot_be_read_is_said_and_left_alone(self):
        _, state, _ = self.board.call("GET", "/state")
        self.assertEqual(state["recordTrouble"], False)
        self.assertEqual(len(state["record"]["runs"]), 1)
        broken = '{"format": 1, "runs": [{"id": "demo/world-1", '
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(broken)
        head = self.board.call("GET", "/head")[1]["v"]
        _, state, _ = self.board.call("GET", "/state")
        self.assertEqual(state["recordTrouble"], False, "a file caught in the middle of a write was called broken")
        self.assertEqual(len(state["record"]["runs"]), 1, "the last copy read is what the page shows")
        time.sleep(2.2)
        self.assertNotEqual(self.board.call("GET", "/head")[1]["v"], head, "the page is not told to look again")
        _, state, _ = self.board.call("GET", "/state")
        self.assertEqual(state["recordTrouble"], True)
        for path, body in (("/note", {"level": "1-1", "id": "name", "note": "x"}), ("/back", {}), ("/event", {"kind": "bug", "title": "t", "world": 1}),
                           ("/abandon", {"world": 1}), ("/queue", {"level": "1-1", "id": "name", "queued": True})):
            _, answer, _ = self.board.call("POST", path, body)
            self.assertEqual(answer.get("ok"), False, (path, answer))
        mine = record()
        mine["runs"][0]["decisions"].append(decision("1-2", "deploy"))
        self.assertEqual(self.plugin_writes(record(), mine)["why"], "unreadable")
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), broken, "the broken file was written over")
        # A file that is JSON and not a record is the same trouble: the last copy stays on the page, not an empty board.
        for other in ('{"runs": "oops"}', '["a list"]', '{"name": "another file altogether"}'):
            with open(self.path, "w", encoding="utf-8") as handle:
                handle.write(other)
            _, state, _ = self.board.call("GET", "/state")
            self.assertEqual((state["recordTrouble"], len(state["record"]["runs"])), (True, 1), other)
            _, answer, _ = self.board.call("POST", "/note", {"level": "1-1", "id": "name", "note": "x"})
            self.assertEqual(answer.get("ok"), False, other)
            with open(self.path, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), other)
        # Mended, everything goes on.
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(record(), handle)
        _, state, _ = self.board.call("GET", "/state")
        self.assertEqual(state["recordTrouble"], False)
        self.assertEqual(self.plugin_writes(record(), mine, "two"), {"ok": True})


class DuringAReturn(unittest.TestCase):
    """A return to a save point takes git a while. The record is the present's all through it: an answer the plugin
    writes meanwhile is in the file after, and so is the return's own mark."""

    def git(self, *args):
        done = subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", *args],
                              cwd=self.repo, capture_output=True, text=True, timeout=60)
        return done.stdout.strip()

    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="siui-test-repo-")
        self.git("init", "-q", "-b", "main")
        self.board = Running(inside=self.repo)
        self.path = os.path.join(self.board.root, ".claude", "decisions.json")
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(record(), handle)
        # Many files, so the return has work to do while the plugin writes.
        os.makedirs(os.path.join(self.board.root, "src"))
        for n in range(300):
            with open(os.path.join(self.board.root, "src", f"file-{n}.txt"), "w", encoding="utf-8") as handle:
                handle.write(f"{n}\n" * 50)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")

    def tearDown(self):
        self.board.close()

    def test_an_answer_written_during_a_return_is_not_lost(self):
        _, saved, _ = self.board.call("POST", "/checkpoint", {"title": "before", "world": 1, "level": "1-1", "newFiles": "all"})
        self.assertEqual(saved.get("ok"), True, saved)
        for n in range(300):
            with open(os.path.join(self.board.root, "src", f"file-{n}.txt"), "w", encoding="utf-8") as handle:
                handle.write("changed\n")
        with open(self.path, encoding="utf-8") as handle:
            base = json.load(handle)
        written, stop = [], threading.Event()

        def plugin():
            """Answers arriving one after another, each on the record as the plugin holds it."""
            held = copy.deepcopy(base)
            n = 0
            while not stop.is_set() and n < 60:
                mine = copy.deepcopy(held)
                mine["runs"][0]["decisions"].append(decision("1-2", f"answer-{n}"))
                files = [os.path.join(self.board.run, f"record-{n}-{kind}.json") for kind in ("base", "mine")]
                for path, data in zip(files, (held, mine)):
                    with open(path, "w", encoding="utf-8") as handle:
                        json.dump(data, handle)
                done = self.board.launcher("record", os.path.join(self.board.run, "record.lock"), self.path, *files)
                if json.loads(done.stdout.strip().split("\n")[-1]).get("ok"):
                    written.append(f"answer-{n}")
                    held = mine
                n += 1

        beside = threading.Thread(target=plugin)
        beside.start()
        time.sleep(0.2)
        _, back, _ = self.board.call("POST", "/revert", {"id": saved["id"], "world": 1, "level": "1-1"})
        time.sleep(0.2)
        stop.set()
        beside.join()
        self.assertEqual(back.get("ok"), True, back)
        with open(os.path.join(self.board.root, "src", "file-7.txt"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "7\n" * 50, "the return did not bring the files back")
        with open(self.path, encoding="utf-8") as handle:
            after = json.load(handle)
        self.assertTrue(written, "the plugin wrote nothing during the test")
        kept = [one["id"] for one in after["runs"][0]["decisions"] if one["id"].startswith("answer-")]
        self.assertEqual(kept, written, "an answer written during the return was lost")
        self.assertTrue([one for one in after["events"] if one["id"].startswith("pipe-return-")], "the return is not on the map")
        self.assertTrue([one for one in after["events"] if one["id"] == saved["id"]], "the save point's own mark was lost")


class OnARoad(unittest.TestCase):
    """A world is not abandoned from the board while the project stands on a road of its fork: the work would stay on
    a branch nothing merges."""

    def git(self, *args):
        done = subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", *args],
                              cwd=self.board.root, capture_output=True, text=True, timeout=60)
        return done.stdout.strip()

    def setUp(self):
        self.board = Running()
        self.path = os.path.join(self.board.root, ".claude", "decisions.json")
        forked = record()
        forked["runs"][0]["roads"] = {"1-2": {"level": "1-2", "at": "2026-11-27T09:00:00Z", "base": "main", "checkpoint": "0" * 40,
                                              "branches": {"a": "fork/1-2-a", "b": "fork/1-2-b"}, "onDisk": "a"}}
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(forked, handle)
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")
        self.git("branch", "fork/1-2-b")
        self.git("switch", "-q", "-c", "fork/1-2-a")

    def tearDown(self):
        self.board.close()

    def test_abandon_waits_until_the_project_is_off_the_road(self):
        _, answer, _ = self.board.call("POST", "/abandon", {"world": 1})
        self.assertEqual(answer.get("ok"), False, answer)
        self.assertIn("road a", answer["error"])
        with open(self.path, encoding="utf-8") as handle:
            self.assertIsNone(json.load(handle)["runs"][0]["finishedAt"])
        self.git("switch", "-q", "main")
        _, answer, _ = self.board.call("POST", "/abandon", {"world": 1})
        self.assertEqual(answer.get("ok"), True, answer)
        with open(self.path, encoding="utf-8") as handle:
            self.assertIsNotNone(json.load(handle)["runs"][0]["abandonedAt"])


if __name__ == "__main__":
    unittest.main()
