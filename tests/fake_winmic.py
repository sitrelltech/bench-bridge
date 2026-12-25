# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""A stand-in for winmic.py, and the made-up microphones it and fake_timegrapher.py share.

No test ever reads or sets a real microphone: support.Bench puts this in winmic.py's place for
every test. FAKE_MICS names a JSON file of microphones, by Windows' id of each. Both stand-ins
read it afresh each time, so a take's sound follows a level the moment it is set:

    automatic, level_db, lowest_db, highest_db, step_db, hardware    as winmic.py gives them
    watch_dbfs      the watch's peak with the level at 0 dB (null: no watch on the stand)
    noise_dbfs      the noise's, likewise
    automatic_db    what the automatic gain adds while it is on
    refuses         Windows takes no change to it
    stuck           a change is taken, and the level stays where it was
    comes_back      its automatic gain is on again after each change (a switch that does nothing)
    hangs_s         its driver answers only after so many seconds
    state           what `look` says of it (ready unless given)
    no_controls     `look` finds none

With no FAKE_MICS there is no microphone here, as on a computer with none.
"""

import array
import json
import os
import struct
import sys
import time

RATE = 8000             # samples a second of the sound a take on one of them is written with
WAV_HEAD = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 0, b"WAVE", b"fmt ", 16, 1, 1, RATE, 2 * RATE, 2, 16,
                       b"data", 0)      # as a file still being written has it: no lengths yet


def microphones() -> dict:
    path = os.environ.get("FAKE_MICS")
    if not path or not os.path.isfile(path):
        return {}
    for _ in range(200):
        try:
            with open(path, encoding="utf-8") as file:
                return json.load(file)
        except OSError:                 # it is being replaced this instant
            time.sleep(0.005)
    raise SystemExit("the made-up microphones cannot be read")


def keep(found: dict) -> None:
    """Replaced whole, since a take may read it at any instant."""
    path = os.environ["FAKE_MICS"]
    with open(path + ".new", "w", encoding="utf-8") as file:
        json.dump(found, file, indent=2)
    for _ in range(200):
        try:
            os.replace(path + ".new", path)
            return
        except OSError:                 # a take reads it this instant
            time.sleep(0.005)
    raise SystemExit("the made-up microphones cannot be written")


def peak(microphone: dict) -> float:
    """What its loudest sound comes to now, in dBFS. From 0 up it clips."""
    added = microphone["level_db"] + (microphone.get("automatic_db", 0.0) if microphone["automatic"] else 0.0)
    watch, noise = microphone["watch_dbfs"], microphone["noise_dbfs"]
    return (noise if watch is None else max(watch, noise)) + added


def sound(microphone: dict, seconds: float) -> bytes:
    """So much of what it gives now, in eighths of a second, each a tick (28,800 bph) and quiet
    after it: 16-bit samples, cut flat where they are over full scale."""
    tick = min(32767, round(32768 * 10 ** (peak(microphone) / 20)))
    beat = array.array("h", [tick] * 4 + [-tick] * 4 + [0] * (RATE // 8 - 8))
    return (beat * round(seconds * 8)).tobytes()


def answer(argv) -> dict:
    """What winmic.py would print for the same arguments."""
    what, endpoint = argv[0], argv[1]
    found = microphones()
    if what == "look":
        return {"microphones": [_look(found.get(each)) for each in argv[1:]]}
    microphone = found.get(endpoint)
    if microphone is None:
        return {"error": "Windows answered 0x80070490"}
    time.sleep(microphone.get("hangs_s", 0))
    if what != "read":
        if microphone.get("refuses"):
            return {"error": "Windows answered 0x80070005"}
        if what == "automatic-off" and microphone["automatic"] is not None:
            microphone["automatic"] = bool(microphone.get("comes_back"))
        if what == "level" and not microphone.get("stuck"):       # to its own steps, as a driver does
            lowest, step = microphone["lowest_db"], microphone["step_db"]
            level = lowest + round((float(argv[2]) - lowest) / step) * step
            microphone["level_db"] = min(microphone["highest_db"], max(lowest, level))
        keep(found)
    return _controls(microphone)


def _controls(microphone: dict) -> dict:
    return {key: microphone[key] for key in
            ("automatic", "level_db", "lowest_db", "highest_db", "step_db", "hardware")}


def _look(microphone) -> dict:
    if microphone is None:
        return {"state": "missing"}
    time.sleep(microphone.get("hangs_s", 0))
    state = microphone.get("state", "ready")
    return {"state": state, **({} if state != "ready" or microphone.get("no_controls") else _controls(microphone))}


def main(argv) -> int:
    said = answer(argv)
    print(json.dumps(said))
    return 1 if "error" in said else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
