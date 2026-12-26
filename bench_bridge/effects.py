# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""What a computer does to the sound of the bench's own microphones, taken off them (1.2.0).

Windows, and whoever made a computer's sound hardware, can have programs of theirs work on the sound
of every microphone plugged into it, whoever made the microphone. They are for calls: they take out
what is no voice, and even out the rest. A watch's tick is no voice. And they run inside Windows' one
sound engine (engine.py), so one that goes wrong ends every recording on the computer.

Both were found on one computer with Windows 11. Such a program of its maker's was on every
microphone, and the engine crashed at about one opening in sixteen; with it taken off, at none of 730.
Windows' own noise suppression was on for each of them too. Of three watches timed with it on and off
by turns, one read 4 to 5 seconds a day fast and 11 degrees high with it, and the others the same.

So before the bridge opens a stand's microphone, and as `run` starts, Windows is asked what it does
to that microphone's sound (winmic.py), and where it does anything:

1. What that is, is written down beside the bridge's log, so that it can be put back as it was
   (`bench-bridge effects back`).
2. "Audio enhancements", as Windows calls all of it, are turned off for the microphone. Windows'
   own then leave the sound alone. That is not enough for a maker's: it is told to let the sound
   through, and is loaded all the same, which is where it crashed.
3. So whatever is attached to the microphone is taken off it, whoever's it is, while the microphone is
   switched off for a moment. Without that Windows goes on with what it had read.

It is asked again each time, since whoever attached a program can do so again when the computer
starts or the microphone is plugged in. Where nothing is done to the sound, which is nearly every
time, this costs a twentieth of a second (on that computer).

Nothing is changed on a microphone a test records from, or may (cli._recorded_from), nor on the
default input, which can be a headset as well as a stand's microphone, unless the computer has no
other (gain.own). Nothing is raised: a microphone Windows will not have changed is recorded as it is,
and that is said, once.
"""

import json
import logging

from . import config, gain

log = logging.getLogger("bench_bridge")       # the bridge's one log (cli.py sets it up)

NAMES_AT_MOST = 6           # so many programs are named to the person at the bench

_said = {}                  # device -> what was last said of it, so trouble that lasts is said once
_refused = {}               # device -> what was on it as Windows refused to change it: that is not asked for again


def _path():
    return config.data_dir() / "effects.json"


def kept() -> dict:
    """What was found on each microphone and taken off it, by its device: {"enhancements", "effects",
    "names"} as winmic.py gives them, and "switching" while the microphone is being switched off
    and on. Raises OSError where it is there and cannot be read."""
    return {device: was for device, was in gain.kept_in(_path()).items() if isinstance(was, dict)}


def _keep(device: str, was: dict | None) -> None:
    """Raises OSError: what cannot be written down is not taken off."""
    all_of_them = kept()
    all_of_them.pop(device, None)
    if was is not None:
        all_of_them[device] = was
    config._write_atomic(_path(), (json.dumps(all_of_them, indent=2) + "\n").encode("utf-8"))


def _ask(what: str, device: str, *args) -> dict:
    """How what is done to the microphone's sound stands once winmic.py has done `what`. Raises
    gain.ControlError."""
    answer = gain._ask_windows(what, gain.endpoint_of(device), *args)
    if answer.get("error"):
        raise gain.ControlError(str(answer["error"])[:200], refused=True)
    if not isinstance(answer.get("effects"), dict) or not isinstance(answer.get("names"), list):
        raise gain.ControlError("the program that asks Windows answered something else")
    return answer


def take_off(device: str, microphone: str) -> str:
    """Before the microphone `device`, which a person knows as `microphone`, is opened: have nothing
    done to its sound. Returns what the person at the bench should know, "" for nothing new."""
    try:
        off, said = _take_off(device), ""
        if off:
            log.info("%s: sound effects turned off: %s", microphone, ", ".join(off))
            said = (f"{microphone}: the sound effects this computer puts on it are off now "
                    f"({', '.join(off[:NAMES_AT_MOST])}). They are for calls, and change how a watch sounds. "
                    "To have them back: bench-bridge effects back")
    except Exception as exc:                 # noqa: BLE001 - whatever it is, there is a watch to time
        why = str(exc) if isinstance(exc, gain.ControlError) else f"{type(exc).__name__}: {exc}"
        said = (f"{microphone}: the bridge could not turn off the sound effects this computer puts on it "
                f"({why[:200]}). Turn its Audio enhancements off in Windows' sound settings.")
        if _said.get(device) != said:
            log.warning("%s", said)
    new, _said[device] = _said.get(device) != said, said
    return said if new else ""


def _take_off(device: str) -> list:
    """Returns what was turned off, by name; [] for nothing."""
    now, was = _finished(device)
    if now.get("state") != "ready" or not (now["effects"] or now.get("enhancements")):
        return []
    if _refused.get(device, (None,))[0] == now:
        raise gain.ControlError(_refused[device][1], refused=True)
    # What was found before stays written down, beside anything attached since.
    was = {"enhancements": bool(now.get("enhancements") or was.get("enhancements")),
           "effects": {**(was.get("effects") or {}), **now["effects"]},
           "names": list(dict.fromkeys([*(was.get("names") or []), *now["names"]]))}
    after, trouble = _change(device, was, bool(now["effects"]), "effects-off")
    if after["effects"] or after.get("enhancements"):
        if trouble.refused:
            _refused[device] = (now, str(trouble))
        raise trouble
    return _names(now)


def _change(device: str, was: dict, switching: bool, what: str, *args) -> tuple:
    """Have winmic.py do `what` to the microphone, with `was` written down first. Returns how it stands
    then, looked at again where the answer was lost, and why it is not otherwise. The microphone is on
    after it, whatever became of the program that switched it off."""
    _keep(device, {**was, "switching": True} if switching else was)
    trouble = gain.ControlError("Windows took the change, and nothing came of it")
    try:
        after = _ask(what, device, *args)
    except gain.ControlError as exc:
        trouble, after = exc, _ask("effects", device)
        if after.get("state") == "disabled":
            after = _ask("read-again", device)
    _keep(device, was)
    return after, trouble


def _finished(device: str) -> tuple:
    """How it stands, and what was taken off it, once a change the bridge was ended in the middle of is
    finished: the microphone can be switched off still, or Windows not have read of the change."""
    now, was = _ask("effects", device), kept().get(device) or {}
    if was.get("switching") and now.get("state") in ("ready", "disabled"):
        now = _ask("read-again", device)
        del was["switching"]
        _keep(device, was)
        log.info("a microphone the bridge was ended over is as it should be again")
    return now, was


def _names(of: dict) -> list:
    """What is on, or was, by the names their makers gave them and Windows' own for all of it."""
    return [*map(str, of.get("names") or []), *(["Audio enhancements"] if of.get("enhancements") else [])]


def put_back(device: str) -> None:
    """What the bridge turned off on the microphone, as it was. Raises gain.ControlError, or OSError
    where what was there cannot be read."""
    _, was = _finished(device)
    enhancements, attached = bool(was.get("enhancements")), was.get("effects") or {}
    after, trouble = _change(device, was, bool(attached), "effects-back",
                             json.dumps({"enhancements": enhancements, "effects": attached}))
    if enhancements and not after.get("enhancements") or any(after["effects"].get(place) != holds
                                                             for place, holds in attached.items()):
        raise trouble
    _keep(device, None)
    _said.pop(device, None)


def describe(device: str) -> str:
    """The effects on a microphone's sound now, and those the bridge turned off, for `bench-bridge
    effects`. Raises gain.ControlError, or OSError."""
    now, was = _names(_ask("effects", device)), _names(kept().get(device) or {})
    return (f"on: {', '.join(now)}" if now else "none on") \
        + (f" (the bridge turned off {', '.join(was)})" if was else "")
