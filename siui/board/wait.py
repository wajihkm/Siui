#!/usr/bin/env python3
"""Waits for the board's answer to one card.

The plugin's card hook runs this in place of the chat dialog while the board is
open: a host command in flight costs the hook none of its time budget. Polls the
answer inbox until it holds an answer for the card, prints it as JSON and exits 0.
Exits 4 when the page stops polling (its liveness mark goes stale: the card goes
back to the chat), 6 when the person switches cards to the chat on the page, 3
when the wait runs out (the plugin runs it again), 2 on a bad argument. With a
fourth argument "auto" it is auto-pilot's countdown: it ends 5 when auto-pilot is
switched off, and ignores a dead page. A fifth names the beat file of the session
whose card this is (`session-<id>` in the run folder): the wait renews it, so
other sessions of the project see whose card is on the board for as long as it
waits.

A machine that slept wakes with a stale mark: the page has not polled yet. So
after a gap in this program's own loop the mark is given a moment before it is
judged, and the card stays on the board. A sleep begins wherever the loop happens
to be, not only in its pause: the gap is looked for at the top of a turn and again
where the mark is judged.
"""

import json
import os
import sys
import time

STALE_SECONDS = 12
POLL_SECONDS = 0.1
GAP_SECONDS = 5  # a loop that took this long was not running: the machine slept, or was stopped
GRACE_SECONDS = 20  # how long the page has to poll again after such a gap


USAGE = "usage: wait.py <run folder> <card id> [seconds] [auto|board] [beat file]"
BEAT_SECONDS = 20


def beat_path(run, given):
    """The beat file to renew: one of the run folder's own `session-` files, or nothing."""
    if not given:
        return None
    path = os.path.abspath(given)
    if os.path.dirname(path) != os.path.abspath(run) or not os.path.basename(path).startswith("session-"):
        return None
    return path


def renew(path):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(str(int(time.time() * 1000)))
    except OSError:
        pass



def main():
    if len(sys.argv) < 3:
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    run, card_id = sys.argv[1], sys.argv[2]
    try:
        seconds = float(sys.argv[3]) if len(sys.argv) > 3 else 590.0
    except ValueError:
        seconds = -1.0
    if not seconds >= 0:  # a word, or NaN, or a negative number
        print(f"{USAGE}\nseconds must be a number of seconds, not {sys.argv[3]!r}", file=sys.stderr)
        sys.exit(2)
    watching_auto = len(sys.argv) > 4 and sys.argv[4] == "auto"
    beat = beat_path(run, sys.argv[5] if len(sys.argv) > 5 else "")
    last_beat = 0.0
    inbox = os.path.join(run, "inbox-answer.json")
    alive = os.path.join(run, "alive")
    auto = os.path.join(run, "auto.json")
    chat_first = os.path.join(run, "chat-first.json")
    deadline = time.time() + seconds
    last_turn, judged_from = time.time(), 0.0

    while True:
        # The gap first: a sleep longer than what was left of the wait must not end it before the page had its moment.
        now = time.time()
        if now - last_turn > GAP_SECONDS:
            judged_from = now + GRACE_SECONDS
            deadline += now - last_turn  # the time asleep is not the wait's
        last_turn = now
        if now >= deadline:
            break
        if beat and now - last_beat >= BEAT_SECONDS:
            renew(beat)
            last_beat = now
        try:
            with open(inbox, encoding="utf-8") as handle:
                found = json.load(handle)
        except (OSError, ValueError):
            found = None
        if isinstance(found, dict):
            if found.get("id") == card_id and (str(found.get("answer") or "").strip() or found.get("dismiss")):
                try:
                    os.remove(inbox)
                except OSError:
                    pass
                print(json.dumps({"dismissed": True} if found.get("dismiss") else {"answer": str(found["answer"]).strip()}))
                sys.exit(0)
            # an answer to another card is stale: drop it, and say so
            try:
                os.remove(inbox)
                print(f"wait.py: dropped an answer to another card ({found.get('id')!r}) while waiting for {card_id!r}", file=sys.stderr)
            except OSError:
                pass
        if watching_auto:
            # The countdown of auto-pilot: a switch-off ends it (5); a dead page does not, the pick still happens.
            try:
                with open(auto, encoding="utf-8") as handle:
                    if not json.load(handle).get("on"):
                        sys.exit(5)
            except (OSError, ValueError):
                sys.exit(5)
        else:
            # Cards switched to the chat while this one waited: the chat's dialog takes it now.
            try:
                with open(chat_first, encoding="utf-8") as handle:
                    if json.load(handle).get("on") is True:
                        sys.exit(6)
            except (OSError, ValueError, AttributeError):
                pass
            # The page's mark first, the time after it: in that order a sleep that begins between the two shows as a
            # gap in this turn, never as a mark gone stale. (Read the other way round, or with the time read twice,
            # a machine that slept just there woke to a card sent back to the chat at once.)
            try:
                marked = os.path.getmtime(alive)
            except OSError:
                marked = None
            seen = time.time()
            if seen - now > GAP_SECONDS:
                # The sleep the top of the loop looks for, met in the middle of a turn: the same moment for the page.
                judged_from = seen + GRACE_SECONDS
                deadline += seen - now
                last_turn = seen
            elif seen >= judged_from and (marked is None or seen - marked > STALE_SECONDS):
                sys.exit(4)
        time.sleep(POLL_SECONDS)
    sys.exit(3)


if __name__ == "__main__":
    main()
