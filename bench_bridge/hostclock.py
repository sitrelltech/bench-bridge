# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""How fast this computer's own clock runs, learned from the server's answers (1.2.0).

Timegrapher corrects a rate for the microphone's clock: by the USB lines it hears in the sound, by a
correction stored for the input, or, for a Power Reserve Test, by the take's clock log. Each of them
times the microphone against this computer, and nothing corrects for that. A computer's clock is off
by a steady few parts per million, up to some tens. Windows sets the time of day right now and then,
which leaves the clock running as fast as before. On a computer whose clock runs 12 ppm fast every
corrected rate reads 1.0 s/d low, and no plus-or-minus says so.

The server's clock is kept by network time, and its health answer says what it reads. `run` asks for
that answer every 20 seconds while it waits for work and sees how far this computer is ahead of it.
An answer takes a while to come back and is never early, so of each ten minutes the one that came
back quickest counts, and how those move over the hours is how fast the clock here runs.

The network can change in the middle, and every answer takes longer from then on. That looks like a
clock, and is the reason for the five hours it takes: with so many, one change lies between less than
half of what is compared, wherever it comes, and does not move the middle of it. Only time in which
the server was heard counts: an hour of it after a night of nothing is an hour.

What is timed is the computer's counter, which nobody sets or steers, and not the time of day. The
USB lines run with the counter where the microphone is plugged into the computer itself: they were
within 0.2 ppm of each other on the one computer where that was looked at. A port with a clock of its
own shows only beside another measure of the microphone, and Timegrapher then says so itself
(`clock_sources_disagree`).

The ten minutes are kept on this computer (clock.json in the data folder), so that a computer that
is on for part of the day learns over several, and a rate is corrected from the bridge's next start
on. Nothing of it is sent but the corrected rate and, in words beside a reading's, what was added.
Where it is not known, or what was heard is not of one mind, a rate goes as Timegrapher gave it.
"""

import json
import logging
import math
import socket
import statistics
import time
from datetime import datetime, timezone

from . import backoffice, config

log = logging.getLogger("bench_bridge")       # the bridge's one log (cli.py sets it up)

S_PER_DAY = 0.0864          # what one ppm is to a rate

LOOK_S, LATER_S = 20.0, 600.0       # how often the server is asked, and after it did not say
BLOCK_S = 600.0             # of each ten minutes the answer that came back quickest counts,
LEAST_LOOKS = 10            # where there were so many: of a few, the quickest may be a slow one
NEAR_S, FAR_S = 3000.0, 7200.0      # two of them say something where they lie so far apart: nearer, a few
#                                     milliseconds are too many ppm; further, one change lies between too many
LEAST_S = 18000.0           # it is known from five hours of such on,
SURE_PPM = 1.5              # where the middle half of what they say lies within so much of its middle
KEEP = 144                  # a day of listening
KEPT_S = 90 * 86400.0       # and none older than this
MOST_PPM = 200.0            # no computer's clock is further off: it is not believed
JUMP_S = 0.5                # more than that at once is no clock running fast: the computer slept or was started
#                             again, or the server's clock was set
STEERED_PPM = 0.5           # the time of day runs with the counter, unless something steers it by more than this

FILE = "clock.json"

_blocks = []                # one for each ten minutes: [the counter, how far it is ahead of the server, the time of
#                             day less the counter]
_open = None                # the ten minutes now: [which, looks, and the block so far]
_next = None                # when the server is asked again, by the counter
_known = None               # what they say (_work_out), or None
_loaded = False


def _counter() -> float:
    raw = getattr(time, "CLOCK_MONOTONIC_RAW", None)        # not on Windows, whose counter is not steered
    return time.perf_counter() if raw is None else time.clock_gettime(raw)


def forget() -> None:
    """As when the program starts."""
    global _open, _next, _known, _loaded
    _blocks.clear()
    _open, _next, _known, _loaded = None, None, None, False


# ─── what is corrected ───

def error_ppm(*, by_the_counter: bool) -> float | None:
    """How fast this computer's clock runs, in parts per million (negative: slow), or None: not known.
    What was not timed by the counter, or may not have been, was timed by the time of day; where
    something steers that, it runs apart from the counter, and its own error is not known."""
    known = _what_is_known()
    return None if known is None or (known["steered"] and not by_the_counter) else known["ppm"]


def correct_reading(payload: dict) -> None:
    """Put a reading (reading.from_timegrapher) that Timegrapher corrected for the microphone's clock
    on true time. A fast clock's second is short, so a watch read by one reads slow. A correction
    stored for the input was measured against the time of day."""
    source = payload.get("clock_source", "")
    ppm = error_ppm(by_the_counter="USB lines" in source)
    if ppm is None or payload.get("rate_corrected") is not True:
        return
    for name, by in (("rate_s_per_day", S_PER_DAY), ("clock_ppm", 1.0)):
        if name in payload:
            payload[name] += ppm * by
    added = f"; this computer's own clock {_in_words(ppm)}"
    payload["clock_source"] = source[:120 - len(added)] + added


def correct_hours(hours) -> None:
    """Put the hours of a finished Power Reserve Test, as Timegrapher gave them, on true time. It
    corrects them by the USB lines or by the take's clock log, and does not say which. An hour it had
    neither for says so, and stays on the microphone's clock."""
    ppm = error_ppm(by_the_counter=False)
    for hour in hours if ppm is not None and isinstance(hours, list) else []:
        rate = hour.get("rate_s_per_day") if isinstance(hour, dict) else None
        if isinstance(rate, (int, float)) and not isinstance(rate, bool) and not _uncorrected(hour):
            hour["rate_s_per_day"] = rate + ppm * S_PER_DAY


def _uncorrected(hour: dict) -> bool:
    caveats = hour.get("caveats")
    return isinstance(caveats, list) and any(isinstance(caveat, dict) and caveat.get("code") == "clock_unknown"
                                             for caveat in caveats)


def words() -> str:
    """What `status` says of it."""
    known = _what_is_known()
    if known is None:
        return (f"how fast this computer's runs is not known yet: `run` learns it from the server in "
                f"{LEAST_S / 3600:.0f} hours or more, and until then rates go as Timegrapher gives them")
    return (f"this computer's runs {_in_words(known['ppm'])}, so {known['ppm'] * S_PER_DAY:+.1f} s/d is added to a "
            f"corrected rate (to {known['within']:.1f} ppm, from {known['hours']:.0f} hours)")


def _in_words(ppm: float) -> str:
    return f"{abs(ppm):.1f} ppm {'slow' if ppm < 0 else 'fast'}"


# ─── what is heard ───

def look(client: backoffice.Client) -> None:
    """On a round of `run` with nothing else to do: ask the server what time it is, when it is time to."""
    global _next
    if _next is None:
        _next = _counter() + LOOK_S
    if _counter() < _next:
        return
    wait = LATER_S
    try:
        answer = client.health()
        at, of_day = _counter(), time.time()
        theirs = _time(answer.get("timestamp"))
        if theirs is not None:
            _hear([at, at - theirs, of_day - at])
            wait = LOOK_S
    except (backoffice.Unreachable, backoffice.ServerError):
        pass                                 # `run` says so when a call of its own fails
    except Exception as exc:                 # noqa: BLE001 - nobody thought of it, and `run` must go on
        log.warning("this computer's clock could not be looked at (%s: %s)", type(exc).__name__, exc)
    _next = _counter() + wait


def _time(stamp) -> float | None:
    if not isinstance(stamp, str):
        return None
    try:
        when = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()


def _hear(block: list) -> None:
    """One answer. The way back is in it, so this computer was at most so far ahead."""
    global _open
    which = block[0] // BLOCK_S
    if _open is None or _open[0] != which:
        done, _open = _open, [which, 1, block]
        if done and done[1] >= LEAST_LOOKS:
            _add(done[2])
        return
    _open[1] += 1
    if block[1] < _open[2][1]:
        _open[2] = block


def _add(block: list) -> None:
    """Ten minutes are over."""
    global _known
    before = _what_is_known()
    _blocks.append(block)
    del _blocks[:-KEEP]
    _known = _work_out(_blocks)
    if (before is None) != (_known is None) or (_known and (abs(before["ppm"] - _known["ppm"]) >= 1.0
                                                          or before["steered"] != _known["steered"])):
        _log_it()
    try:
        config._write_atomic(config.data_dir() / FILE, json.dumps(
            {"computer": socket.gethostname(), "blocks": _blocks}).encode("utf-8"))
    except OSError as exc:
        log.warning("what was learned of this computer's clock could not be kept (%s)", exc)


def _log_it() -> None:
    if _known is None:
        log.info("this computer's clock: what was heard is not of one mind any more, and no rate is corrected for it")
    else:
        log.info("this computer's clock runs %s (to %.1f ppm, from %.1f hours)%s: %+.2f s/d is added to a corrected "
                 "rate", _in_words(_known["ppm"]), _known["within"], _known["hours"],
                 ", and something steers its time of day" if _known["steered"] else "", _known["ppm"] * S_PER_DAY)


# ─── what it says ───

def _what_is_known() -> dict | None:
    """What the ten minutes say so far, those of earlier days on this computer included."""
    global _known, _loaded
    if not _loaded:
        _loaded = True
        _blocks[:] = _kept()
        _known = _work_out(_blocks)
        if _known:
            _log_it()
    return _known


def _kept() -> list:
    try:
        raw = json.loads((config.data_dir() / FILE).read_text(encoding="utf-8"))
        blocks = [[float(figure) for figure in block] for block in raw["blocks"]]
        if raw["computer"] != socket.gethostname() or not all(len(b) == 3 and all(map(math.isfinite, b))
                                                              for b in blocks):
            return []
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [b for b in blocks if 0 <= time.time() - (b[0] - b[1]) <= KEPT_S][-KEEP:]


def _jumped(a: list, b: list) -> bool:
    """Whether something other than time passed from `a` to `b`: neither says anything of the other."""
    return b[0] <= a[0] or abs(b[1] - a[1]) > JUMP_S + MOST_PPM * 1e-6 * (b[0] - a[0])


def _work_out(blocks: list) -> dict | None:
    """How fast the clock runs, or None: too little was heard, or it is not of one mind."""
    stretches = [[]]
    for block in blocks:
        if stretches[-1] and _jumped(stretches[-1][-1], block):
            stretches.append([])
        stretches[-1].append(block)
    pairs = [(a, b) for s in stretches for i, a in enumerate(s) for b in s[i + 1:]
             if NEAR_S <= b[0] - a[0] <= FAR_S]
    heard = BLOCK_S * len({id(block) for pair in pairs for block in pair})
    if heard < LEAST_S:
        return None
    low, ppm, high = statistics.quantiles([(b[1] - a[1]) / (b[0] - a[0]) * 1e6 for a, b in pairs], n=4)
    within = (high - low) / 2
    if within > SURE_PPM or abs(ppm) > MOST_PPM:
        return None
    # Against its neighbour, so that a time of day set in between spoils one of them and not half.
    of_day = statistics.median((b[2] - a[2]) / (b[0] - a[0]) * 1e6 for s in stretches for a, b in zip(s, s[1:]))
    return {"ppm": ppm, "within": within, "hours": heard / 3600, "steered": abs(of_day) > STEERED_PPM}
