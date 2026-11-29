"""The record's file, kept whole between its two writers.

The plugin's hooks and the board's server both change `.claude/decisions.json`. Every change is one
read-modify-write under a lock the two share: a lock file in the run folder, which the system drops when its holder
ends, so a crash leaves nothing locked. The file lands through one rename, so a reader never sees half of it.

The hooks hand in the record as they read it and as they changed it. Only what they changed is laid over the file
as it is now (`merge`), so whatever the board wrote meanwhile stays: a card taken back, a mark done, a second note.

A file that is there but cannot be read as a record is never written over: the change is refused and says why.

Standard library only.
"""

import contextlib
import errno
import json
import os
import stat
import threading
import time

LOCK_WAIT = 5.0  # seconds a writer waits for the other; a change takes a few milliseconds
# What "somebody holds it" looks like: flock says EWOULDBLOCK, Windows' byte lock EACCES or EDEADLK.
HELD = {errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES, errno.EDEADLK}

try:
    import fcntl

    def _take(handle):
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _free(handle):
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
except ImportError:  # Windows
    import msvcrt

    def _take(handle):
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

    def _free(handle):
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


class Busy(OSError):
    """The other writer held the lock for longer than a change takes."""


class Unreadable(ValueError):
    """The file is there and is not a record that can be read."""


@contextlib.contextmanager
def locked(path, wait=LOCK_WAIT):
    """Holds the lock file for the block: one holder at a time, across programs and across the threads of one. Where
    the folder cannot hold a lock (no such file can be made, or its filesystem has no locks) the block runs without
    one, as every change did before there was a lock."""
    handle, held = None, False
    try:
        handle = open(path, "a+b")
    except OSError:
        handle = None
    if handle is not None:
        deadline = time.monotonic() + wait
        while True:
            try:
                _take(handle)
                held = True
                break
            except OSError as error:
                if error.errno not in HELD:
                    break
                if time.monotonic() >= deadline:
                    handle.close()
                    raise Busy("another program has been writing the decisions file for too long") from None
                time.sleep(0.02)
    try:
        yield
    finally:
        if handle is not None:
            if held:
                try:
                    _free(handle)
                except OSError:
                    pass
            handle.close()


def read(path, tries=3, pause=0.1):
    """The record the file holds; None when there is no file, or an empty one. A file that is there and is not a
    record is tried again after a moment (git, or an editor, may be in the middle of writing it), then raises
    Unreadable with the reason in plain words."""
    why = "it cannot be read"
    for attempt in range(tries):
        if attempt:
            time.sleep(pause)
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        except FileNotFoundError:
            return None
        except UnicodeDecodeError:
            why = "it is not text in UTF-8"
            continue
        except OSError as error:
            why = f"it cannot be read ({error.strerror or error.__class__.__name__})"
            continue
        if not text.strip():
            return None
        try:
            data = json.loads(text)
        except ValueError as error:
            why = f"it is not valid JSON ({error})"
            continue
        if isinstance(data, dict) and isinstance(data.get("runs"), list):
            return data
        why = "it is not a record of decisions"
    raise Unreadable(why)


def replace(source, target, tries=40, pause=0.025):
    """One rename over the file. Windows refuses it for as long as another program has the file open to read it
    (the board's page asks for the state every moment): tried again for a second there, then the refusal stands."""
    for attempt in range(tries):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != "nt" or attempt == tries - 1:
                raise
            time.sleep(pause)


def write_json(path, data):
    """Writes the file whole: a temp file of its own beside it, then one rename, so a reader never sees half of it.
    Text is written as it is, not as escapes, so a title in Arabic reads as one in the file; the file keeps the
    permissions it had."""
    try:
        payload = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    except UnicodeEncodeError:  # half of a surrogate pair, which UTF-8 cannot hold: escapes then
        payload = (json.dumps(data, indent=2) + "\n").encode("ascii")
    # The name is one the ignore file beside the record knows (`decisions.json.tmp-*`), should one ever be left.
    tmp = f"{path}.tmp-{os.getpid()}-{threading.get_ident()}-{time.time_ns()}"
    done = False
    try:
        with open(tmp, "xb") as handle:
            handle.write(payload)
        try:
            os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
        except OSError:
            pass  # a new file: the mode the system gives
        replace(tmp, path)
        done = True
    finally:
        if not done:
            try:
                os.remove(tmp)
            except OSError:
                pass


def same(a, b):
    """Whether two values read from JSON are the same; true and 1 are not."""
    if a is b:
        return True
    if isinstance(a, (dict, list)) or isinstance(b, (dict, list)) or type(a) is not type(b):
        return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    return a == b


def _dict(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def merge_fields(was, mine, theirs, skip=(), keep=()):
    """One entry, field by field: a field changed here since it was read is this side's; every other is the file's.
    A field this side no longer has goes, unless it is one of `keep`."""
    out = dict(theirs)
    for key in list(dict.fromkeys([*was, *mine])):
        if key in skip:
            continue
        if key in mine:
            if key not in was or not same(mine[key], was[key]):
                out[key] = mine[key]
        elif key in out and key not in keep:
            del out[key]  # taken out here
    return out


# What the board writes on a decision, and the plugin's own mark that its work was done. The plugin never takes one
# out: a card answered again is made anew there, without them, and the notes written on it must stay.
BOARD_FIELDS = ("queued", "started", "built", "notes", "note")


def merge_decision(was, mine, theirs):
    return merge_fields(was, mine, theirs, keep=BOARD_FIELDS)


def _by_key(entries, key):
    found = {}
    for one in entries:
        if isinstance(one, dict):
            name = key(one)
            if name is not None and name not in found:
                found[name] = one
    return found


def merge_entries(was, mine, theirs, key, combine, renewed):
    """A list of entries, each known by its key: the file's list and order, with what this side did laid over.

    - An entry this side made or changed is combined with the file's.
    - An entry this side took out goes.
    - An entry the file alone has stays; one the file no longer has stays out, unless this side made it or
      `renewed` says its change here is worth more than the other side's taking it out.
    """
    had, own = _by_key(was, key), _by_key(mine, key)
    out, met = [], set()
    for one in theirs:
        name = key(one) if isinstance(one, dict) else None
        if name is None or name in met:
            out.append(one)  # nothing to know it by, or a second of its name: left as it is
            continue
        met.add(name)
        if name in own:
            out.append(one if name in had and same(own[name], had[name]) else combine(had.get(name, {}), own[name], one))
        elif name not in had:
            out.append(one)
    for name, one in own.items():
        if name not in met and (name not in had or renewed(one, had[name])):
            out.append(one)
    return out


def _decision_key(one):
    level, name = one.get("level"), one.get("id")
    return (level, name) if isinstance(level, str) and isinstance(name, str) else None


def _id_key(one):
    return one["id"] if isinstance(one.get("id"), str) else None


def _answered_anew(mine, was):
    """A decision answered again here: that stands even when the other side took the entry out meanwhile. A change
    of its upkeep alone (built, its cost) does not bring back a card the board took back."""
    return any(not same(mine.get(field), was.get(field)) for field in ("answer", "at", "via"))


RUN_MAPS = ("levels", "levelTitles", "levelCounts", "roads")  # merged key by key: one stage's entry at a time


def merge_run(was, mine, theirs):
    out = merge_fields(was, mine, theirs, skip=("decisions", *RUN_MAPS))
    for name in RUN_MAPS:
        if name in mine or name in theirs:
            out[name] = merge_fields(_dict(was.get(name)), _dict(mine.get(name)), _dict(theirs.get(name)))
    out["decisions"] = merge_entries(_list(was.get("decisions")), _list(mine.get("decisions")), _list(theirs.get("decisions")),
                                     _decision_key, merge_decision, _answered_anew)
    return out


def _never(mine, was):
    return False


def _whole_decision(was, mine, theirs):
    """This side's entry as it is, with what the board wrote on the file's when this side's lacks it."""
    return {**{key: value for key, value in theirs.items() if key in BOARD_FIELDS}, **mine}


def _whole_run(was, mine, theirs):
    out = dict(mine)
    for name in RUN_MAPS:
        if name in mine or name in theirs:
            out[name] = {**_dict(theirs.get(name)), **_dict(mine.get(name))}
    out["decisions"] = merge_entries([], _list(mine.get("decisions")), _list(theirs.get("decisions")), _decision_key, _whole_decision, _never)
    return out


def merge(base, mine, disk, whole=False):
    """The record to write: the file as it is now (`disk`) with what this side changed between `base`, the record as
    it read it, and `mine`, the record as it holds it. With no file, what this side holds is written whole: a record
    that was there a moment ago was not deleted on purpose in that moment.

    `whole` is for a file git has just replaced with another branch's (a road switched or merged), which is older
    than what this side holds: every entry this side holds goes over the file's as it is, keeping only what the
    board wrote on a decision; what the file alone has stays, so no road's answer is lost. `base` is not looked at."""
    if disk is None:
        return mine
    out = dict(disk)
    if whole:
        out["runs"] = merge_entries([], _list(mine.get("runs")), _list(disk.get("runs")), _id_key, _whole_run, _never)
        if "events" in mine or "events" in disk:
            out["events"] = merge_entries([], _list(mine.get("events")), _list(disk.get("events")), _id_key, lambda was, own, theirs: own, _never)
    else:
        out["runs"] = merge_entries(_list(base.get("runs")), _list(mine.get("runs")), _list(disk.get("runs")),
                                    _id_key, merge_run, lambda one, had: not same(one, had))
        if "events" in mine or "events" in disk:
            out["events"] = merge_entries(_list(base.get("events")), _list(mine.get("events")), _list(disk.get("events")),
                                          _id_key, merge_fields, _never)
    out.setdefault("format", 1)
    return out


def put(path, base, mine, lock, whole=False):
    """Writes what this side changed into the record's file, under the lock; with `whole`, all it holds (see
    `merge`). Raises Unreadable when the file is there and is not a record (it is left as it is), Busy when the
    lock was not free in time."""
    with locked(lock):
        disk = read(path)
        if disk is None and (_list(base.get("runs")) or _list(base.get("events"))):
            # It was there when it was read: git may be writing the tree again. A moment, then what is held goes whole.
            for _ in range(3):
                time.sleep(0.1)
                disk = read(path)
                if disk is not None:
                    break
        merged = merge(base, mine, disk, whole)
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        write_json(path, merged)
    return merged
