# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""The stands' microphones as this computer has them, for the shop's server (1.1.0).

So that staff see at their own desk why a stand hears nothing or reads oddly: whether its
microphone is plugged in, its level, whether its automatic gain is on; and whether Windows' sound
engine crashed on this computer in the last day (engine.py).

Windows is asked about all of them in one go every half minute, while `run` waits for work, by
winmic.py, which here changes nothing and opens no microphone: opening one is what can crash the
engine, and 300 looks at four microphones in a row did not. One a Power Reserve Test records from
is not asked about even so. It is there, and stands as the test's first read left it, which the
setting of it says (stands).

The server is told, for each station by its key, a state from a fixed list, a level in dB and yes
or no; and how often the engine crashed and how long ago. Which microphone it is, its id and its
name stay on this computer. It is told when something changed, and again once it could not be
reached; one whose hello does not say that it takes them is told nothing, and Windows is not asked.
Nothing here is raised or holds a round up for long: these are details, and `run` has readings to
take and tests to watch.
"""

import logging
import sys
import time

from . import backoffice, config, engine, gain, runs

log = logging.getLogger("bench_bridge")       # the bridge's one log (cli.py sets it up)

LOOK_S = 30.0               # how often Windows is asked
SLOW_S, LATER_S = 3.0, 600.0        # it answers within a quarter second; where it took so long it is asked so much later

# How a station's microphone stands. The first three are Windows' word for it (winmic.py).
READY, MISSING, DISABLED = "ready", "missing", "disabled"
DEFAULT = "default"         # the station has none of its own: whichever input is the computer's default
UNKNOWN = "unknown"         # Windows was not asked yet, or does not say

_known = {}                 # device -> (state, gain.Controls), as last known
_next = 0.0                 # when Windows is asked again (time.monotonic())
_told = None                # what the server has of them, or None: nothing, or nobody knows
_said = {}                  # the trouble the log has, by whose it is


def stands(device: str, now: gain.Controls) -> None:
    """What sets the microphone `device` as a take begins left it as `now`."""
    global _next
    _known[device], _next = (READY, now), 0.0


def forget_told() -> None:
    """The server could not be reached: it may be another by now, or an earlier copy of itself."""
    global _told, _next
    _told, _next = None, 0.0


def tell(client: backoffice.Client, settings: config.Settings) -> None:
    """On a round of `run` with nothing else to do: look, when it is time to, and tell the server
    what changed."""
    global _next
    if not client.takes_microphones or time.monotonic() < _next \
            or (sys.platform != "win32" and not gain.replaced()):
        return
    wait = LATER_S
    try:
        wait = _tell(client, settings)
    except Exception as exc:                 # noqa: BLE001 - nobody thought of it, and `run` must go on
        _trouble("the look", f"the microphones could not be looked at ({type(exc).__name__}: {exc})")
    _next = time.monotonic() + wait


def _tell(client: backoffice.Client, settings: config.Settings) -> float:
    """Returns how long until the next look: longer where Windows was slow or the server refused."""
    global _told
    began = time.monotonic()
    if _told is None:
        engine.crashes()
    _look(settings)
    wait = LOOK_S if time.monotonic() - began <= SLOW_S else LATER_S     # what the server takes is not counted
    crashed = engine.known()
    now = (_rows(settings), crashed)
    if now == _told:
        return wait
    try:
        client.microphones(now[0], crashes=len(crashed), crashed_s_ago=time.time() - crashed[0] if crashed else None)
    except backoffice.Unreachable:
        return wait                          # `run` says so, and it goes again once it is back (forget_told)
    except backoffice.ServerError as exc:
        _trouble("the server", f"the server did not take how the microphones stand, status {exc.status}")
        return LATER_S
    _trouble("the server")
    _told = now
    return wait


def _look(settings: config.Settings) -> None:
    """Ask Windows about every microphone no test records from, its first read and the moment
    between that and its recorder included."""
    at_work = {run.station for run in runs.active(settings) if runs.busy(run)}
    stations = config.stations_of(settings)
    recorded = {str(station.get("device") or "") for station in stations if station["key"] in at_work}
    asked = []
    for device in dict.fromkeys(str(station.get("device") or "") for station in stations):
        if device in recorded:
            if _known.get(device, (UNKNOWN,))[0] != READY:      # a bridge before this one set it
                _known[device] = (READY, gain.Controls())
        elif gain.endpoint_of(device):
            asked.append(device)
        else:                                # Windows has no such id: nothing is known once no test records from it
            _known.pop(device, None)
    if not asked:
        return
    try:
        found = gain.look(asked)
    except gain.ControlError as exc:
        _trouble("Windows", f"Windows could not be asked how the microphones stand ({exc})")
        found = [(UNKNOWN, gain.Controls())] * len(asked)
    else:
        _trouble("Windows")
    for device, (state, now) in zip(asked, found):
        _known[device] = (state if state in (READY, MISSING, DISABLED) else UNKNOWN, now)


def _rows(settings: config.Settings) -> list:
    rows = []
    for station in config.stations_of(settings):
        device = str(station.get("device") or "")
        state, now = _known.get(device, (UNKNOWN, gain.Controls())) if device else (DEFAULT, gain.Controls())
        rows.append({"key": station["key"], "state": state, "level_db": now.level, "automatic_gain": now.automatic})
    return rows


def _trouble(whose: str, words: str = "") -> None:
    """Said in the log once, however long it lasts. With no words it is over."""
    if words and _said.get(whose) != words:
        log.warning("%s", words)
    _said[whose] = words
