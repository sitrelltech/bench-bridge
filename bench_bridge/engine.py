# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""Windows' sound engine, and when it crashed (1.1.0).

Every sound a computer with Windows records goes through one program of Windows' own, its audio
engine (AUDIODG.EXE), and through whatever the makers of its sound hardware have added to that
program. When it crashes, every recording on the computer ends at once, whichever microphone it
is from and whoever makes it: Timegrapher stops with an error, a check of 80 seconds is lost, and
a Power Reserve Test ends with no result. Windows starts the engine again by itself, and what is
recorded from then on is whole. On one computer with such an addition it crashed at about one
opening of a microphone in sixteen, and each recording ended within three seconds of it. It no
longer did once the addition was taken off the microphones, which effects.py does since 1.2.0.

What broke off is started again by cli.py, whatever broke it off. This module knows whether it was
the engine. Windows writes each crash of a program to its Application log, which any user of the
computer may read, and the program that reads it comes with Windows (wevtutil). It is asked once
something broke off, and as `run` starts, never by the clock. Where the log cannot be read nothing
is known of a crash, and nothing else changes.

And it knows when the next microphone may be opened. A crash ends the recordings of every stand, and
each of them is to start again. Four tests that did so together, two seconds after a crash, crashed
the engine again, and then every two seconds until each had used up its tries; one that started again
alone went well. So for a reading or a test, and on whichever stand, this bridge opens one microphone
at a time (APART_S), and none for a moment after a recording broke off (CALM_S).
"""

import json
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

log = logging.getLogger("bench_bridge")       # the bridge's one log (cli.py sets it up)

KEPT_S = 86400.0            # a crash is known for a day
MOST = 500                  # and so many of them at most
ANSWERS_S = 10.0            # the log answers in a fifth of a second
# A recording ends at once, or 5 seconds after its sound stopped coming; its crash can be written down a
# moment later than that.
BEFORE_S, AFTER_S = 20.0, 5.0
# Windows' own record of a program that crashed: event 1000 of "Application Error", its first word the program.
_CRASHES = ("*[System[Provider[@Name='Application Error'] and (EventID=1000) and "
            f"TimeCreated[timediff(@SystemTime) <= {round(KEPT_S * 1000)}]] and "
            "EventData[Data='AUDIODG.EXE' or Data='audiodg.exe']]")
_WHEN_RE = re.compile(r"<TimeCreated SystemTime=['\"](\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)")

_known = []                 # when it crashed (time.time()), as the log said when it was last asked

APART_S = 5.0               # from one opening to the next: a crash that the first one brings shows within three
CALM_S = 10.0               # from a recording that broke off: others that record open theirs again meanwhile
_clock = time.monotonic     # tests replace it
_not_before = 0.0           # when the next one may be opened, by that clock


def _program() -> list:
    """The program that reads Windows' log, or [] where there is none. A test replaces it
    (BENCH_BRIDGE_CRASH_LOG_CMD, a JSON list), so no test ever reads this computer's own."""
    override = os.environ.get("BENCH_BRIDGE_CRASH_LOG_CMD")
    if override:
        return json.loads(override)
    if sys.platform != "win32":
        return []
    return [os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "wevtutil.exe")]


def _ask_log():
    """When it crashed in the last day, the newest first, or None when the log cannot say."""
    program = _program()
    if not program:
        return None
    try:
        answer = subprocess.run([*program, "qe", "Application", f"/q:{_CRASHES}", "/rd:true", f"/c:{MOST}", "/f:xml"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=ANSWERS_S, shell=False)
        if answer.returncode != 0:
            raise ValueError(f"exit {answer.returncode}")
        said = _WHEN_RE.findall(answer.stdout.decode("ascii", errors="replace"))
        return [datetime.fromisoformat(when).replace(tzinfo=timezone.utc).timestamp() for when in said]
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        log.info("Windows' log could not be asked about its sound engine (%s)", str(exc)[:80] or type(exc).__name__)
        return None


def crashes() -> list:
    """When the engine crashed in the last day (time.time()), the newest first, as Windows' log has
    it now. A log that cannot say changes nothing of what is known."""
    found = _ask_log()
    if found is not None:
        _known[:] = found
    return known()


def known() -> list:
    """The same, as the log had it when it was last asked."""
    since = time.time() - KEPT_S
    return [when for when in _known if when >= since]


def _wait_for(seconds: float) -> None:
    global _not_before
    _not_before = max(_not_before, _clock() + seconds)


def opens() -> None:
    """The bridge opens a microphone now."""
    _wait_for(APART_S)


def broke_off() -> None:
    """A recording was found to have broken off."""
    _wait_for(CALM_S)


def opens_in() -> float:
    """In how many seconds the bridge may open the next microphone: 0 where it may now."""
    return max(0.0, _not_before - _clock())


def ended_it(ended: float) -> bool:
    """Whether a recording that stopped with an error at `ended` (time.time()) was ended by a crash
    of the engine: there was one just then."""
    return any(-BEFORE_S <= when - ended <= AFTER_S for when in crashes())
