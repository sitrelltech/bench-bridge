# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""A stand's microphone, set as a take begins so that the watch does not clip (1.0.0).

A tick louder than the microphone's input can take has its top cut flat. The amplitude and the
beat error are then read from what is left of it, and nothing done afterwards repairs the
recording. 0.9.9 said so once a take was over; this sets the microphone as one begins.

The sound listened to is the take's own, in the file Timegrapher writes it to as it records, in
the seconds it leaves out of its reading for the watch to settle: the first 20, or the first half
of a take under 40 (Setting).

1. The microphone's automatic gain is turned off, where it has that switch and it is on. First,
   and alone: Timegrapher's user guide says a level measured while it acts means little. Some
   microphones have it on again each time they get power, so every take looks.
2. The sound is listened to two seconds at a time, and the level is moved by what it asks for:
   12 dB down while it clips, and to a peak of -10 dBFS when it is just short of it (over -6).
   What was taken for one watch is given back for another that is too quiet to time well (under
   -30), also to -10, and never more than was taken: the level the bridge first found a
   microphone at is the highest it ever sets it to (found_at). Those are the figures of
   Timegrapher's own level check (`timegrapher doctor`), but for the 12: it asks for 6 at a
   time. Anything between is left as it is, so a microphone set once is right for most watches
   after it.
3. Once anything was changed and the sound is right, the take starts again (again). Timegrapher
   learns a watch's sound from a take's first seconds: when they are much louder than the rest,
   1.0.1 and 1.1.0 hear no watch in it at all, and 1.2.0 can lose its amplitude. So a take that
   stands is one in which nothing was changed.

A take whose microphone needed nothing takes no longer than it ever did, and opens the
microphone no more often than it did. That matters: on one computer Windows' own sound engine
crashed at one opening in sixteen, whoever opened it (engine.py), and that ends every recording on
the computer, those of the tests on the other stands with it.

A knock on the bench decides nothing: two seconds count as five pieces, by the middle one of
them, and it can be in two at most. What lasts longer (a person still putting the watch on, a
machine beside the bench) can move the level. These seconds are too few to say whether a watch
is there (Timegrapher needs 10), so a level moved for a reading that then heard none goes back to
where it was (finish).

Nothing here stops a take for good or is raised: a microphone whose controls Windows will not
show or change is recorded as it is. Nothing is changed after those first seconds, nor on a
microphone a test records from, or may (cli._recorded_from). A stand on the default input has it left
alone, since that can be a headset as well as the stand's microphone, unless it can be no other (own,
1.2.0).

Windows is asked by winmic.py, a program of its own.
"""

import array
import json
import logging
import math
import os
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import config, timegrapher
from .reading import number

log = logging.getLogger("bench_bridge")       # the bridge's one log (cli.py sets it up)

WINDOWS_INPUT = "wasapi:"   # Timegrapher's id of a Windows input: this, then Windows' own id
SOUND_FILE = "audio-001.wav"        # what Timegrapher writes a take's sound to while it records
SETTLE_S = 20.0             # what it leaves out at the start of a take, at most half of it
AGAIN_AT_MOST = 3           # a take is started again so often for its microphone; the next one stands
LOOK_S = 0.25               # how often the file is looked at
AFTER_S = 0.5               # of sound not listened to after a change, and as the take begins
PIECE_S, PIECES = 0.4, 5    # a listen: so many pieces of sound, each two beats of a slow watch or more
# Timegrapher's own level check's figures (`timegrapher doctor`), in dB under full scale (dBFS).
TARGET_DBFS, HOT_DBFS, QUIET_DBFS = -10.0, -6.0, -30.0
CLIPPING_DB = -12.0         # while the sound clips, which hides how far over it is
FULL, FULL_SAMPLES = 0.99, 3        # what it calls clipping: so many samples this near full scale
SILENT_DBFS = -200.0        # a piece with no sound in it at all
LEAST_STEP_DB = 1.0         # less than this is no change: about one step of a microphone's level
STARTS_S = 15.0             # how long a take may be in having any sound, on a busy computer
WINDOWS_ANSWERS_S = 10.0    # Windows answers in a tenth of a second, or its driver is stuck
HELD_S, HELD_TRIES = 0.1, 3         # a file is read again where another program holds it for an instant (kept_in)

# How a take's setting ended (Setting.how); "" while it goes on.
LEFT_ALONE = "left alone"
OFTEN_ENOUGH = "not listened to again"      # the take after the last that may start again
SET = "set"                         # the sound asks for nothing more
LOWEST = "as low as it goes"        # too loud still, at the bottom of its range
QUIET = "quiet, and no lower than it was found"     # nothing was taken that could be given back
PUT_BACK = "put back, no watch heard"
STUCK = "the level does not move"
RAN_OUT = "out of time"             # changed, and the take's first seconds are over before it was heard
NO_SOUND = "the take's sound could not be read"
REFUSED = "Windows refused the change"
NO_CONTROLS = "no level and no automatic gain to set"
NO_ANSWER = "Windows would not show its controls"
WENT_WRONG = "setting it went wrong"


class ControlError(Exception):
    """Windows would not show a microphone's controls, or change one. The message is for the
    log and for `bench-bridge gain`; `unsure` says that the change may have been made (_change), and
    `refused` that Windows answered, and said no."""

    def __init__(self, what: str, unsure: bool = False, refused: bool = False):
        super().__init__(what)
        self.unsure, self.refused = unsure, refused


@dataclass(frozen=True)
class Controls:
    """A microphone's controls as Windows gives them; None for one it does not have."""
    automatic: bool | None = None       # its automatic gain: on, off, or no such switch
    level: float | None = None          # in dB
    lowest: float | None = None         # as low as the bridge takes it (_controls)
    highest: float | None = None

    @property
    def settable(self) -> bool:
        return None not in (self.level, self.lowest, self.highest) \
            and self.highest - self.lowest >= LEAST_STEP_DB


# ─────────────────────────── Windows ───────────────────────────

def endpoint_of(device: str) -> str:
    """Windows' own id of a stand's microphone, or "" for one the bridge cannot name to it:
    the default input (no id), or an id that is not a Windows input's."""
    return device[len(WINDOWS_INPUT):] if device.startswith(WINDOWS_INPUT) else ""


def own(device: str) -> str:
    """The microphone of a stand on `device`, for what the bridge does to it itself (1.2.0): "" for one it cannot name
    to Windows. A stand left on the default input ("") is on that one where it can be no other: where the default input
    is the only microphone on USB, and no headset. The computer's own is no stand's: it is what is left when the
    stand's is unplugged."""
    if device or (sys.platform != "win32" and not replaced()):
        return device if endpoint_of(device) else ""
    try:
        only = _ask_windows("only").get("id")
    except ControlError:
        return ""
    return WINDOWS_INPUT + only if only and isinstance(only, str) else ""


def replaced() -> str:
    """What a test runs in winmic.py's place (BENCH_BRIDGE_WINMIC_CMD, a JSON list), so no test ever
    touches a real microphone. "" where nothing does."""
    return os.environ.get("BENCH_BRIDGE_WINMIC_CMD") or ""


def _program() -> list:
    """winmic.py, run by its path and cut off from everything else (-I)."""
    return json.loads(replaced()) if replaced() else \
        [sys.executable, "-I", str(Path(__file__).with_name("winmic.py"))]


def _ask_windows(*args) -> dict:
    """What winmic.py answers. Raises ControlError when it answers nothing."""
    try:
        process = subprocess.Popen([*_program(), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, shell=False)
    except OSError as exc:
        raise ControlError(f"its controls could not be asked for ({type(exc).__name__})") from None
    try:
        out, _ = process.communicate(timeout=WINDOWS_ANSWERS_S)
    except subprocess.TimeoutExpired:
        raise ControlError(f"Windows did not answer within {WINDOWS_ANSWERS_S:g} seconds") from None
    finally:
        if process.poll() is None:
            timegrapher._end(process)
    try:
        answer = json.loads(out.decode("utf-8", errors="replace"))
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        raise ControlError(f"the program that asks Windows ended without an answer (exit {process.returncode})")
    return answer


def _controls(answer: dict) -> Controls:
    if answer.get("error"):
        raise ControlError(str(answer["error"])[:200], refused=True)
    automatic, lowest = answer.get("automatic"), number(answer.get("lowest_db"))
    if lowest is not None and answer.get("hardware") is not True:
        # Not the microphone's own level but a number Windows multiplies its sound by. Under 0
        # dB it takes the tops that were cut before it down with the rest, and mends none.
        lowest = max(0.0, lowest)
    return Controls(automatic=automatic if isinstance(automatic, bool) else None,
                    level=number(answer.get("level_db")), lowest=lowest,
                    highest=number(answer.get("highest_db")))


def controls(device: str) -> Controls:
    """The controls of a stand's microphone as they stand. Raises ControlError."""
    return _controls(_ask_windows("read", endpoint_of(device)))


def look(devices: list) -> list:
    """How the microphones `devices` stand, each as (state, Controls), asked in one go and with
    nothing changed (1.1.0; microphones.py). Raises ControlError when Windows does not say."""
    answer = _ask_windows("look", *(endpoint_of(device) for device in devices))
    if answer.get("error"):
        raise ControlError(str(answer["error"])[:200], refused=True)
    found = answer.get("microphones")
    if not isinstance(found, list) or len(found) != len(devices) or not all(isinstance(one, dict) for one in found):
        raise ControlError("the program that asks Windows answered something else")
    return [(str(one.get("state")), _controls(one)) for one in found]


def _change(device: str, before: Controls, what: str, *args) -> Controls:
    """Have Windows change a microphone that stands as `before`, and how it stands after it. A change
    can be made and its answer lost (WINDOWS_ANSWERS_S over), so without one Windows is asked how the
    microphone stands."""
    try:
        return _controls(_ask_windows(what, endpoint_of(device), *args))
    except ControlError as exc:
        try:
            now = controls(device)
        except ControlError:
            raise ControlError(str(exc), unsure=True) from None
        if now.automatic is before.automatic and _same(now.level, before.level):
            raise                                            # it was not made
        return now


def _automatic_off(device: str, before: Controls) -> Controls:
    now = _change(device, before, "automatic-off")
    if now.automatic is not False:
        raise ControlError("its automatic gain stayed on")
    return now


def _set_level(device: str, before: Controls, level: float) -> Controls:
    now = _change(device, before, "level", f"{level:.3f}")
    if now.level is None:
        raise ControlError("its level could not be read back", unsure=True)
    return now


# ─────────────────────────── What was taken ───────────────────────────
#
# Beside the bridge's log, for each microphone it has turned down: the level it found it at, and the one it left.
# While a change is asked for, the level asked for too: it can be made and its answer lost, or the bridge closed.

_levels_kept = threading.Lock()         # two stands can be set at once


def _levels_path() -> Path:
    return config.data_dir() / "levels.json"


def _levels() -> dict:
    """With _levels_kept held: on Windows a file that is just being replaced cannot be read, nor one
    that is being read replaced."""
    return kept_in(_levels_path())


def kept_in(path: Path) -> dict:
    """What the bridge keeps in the file `path`: {} for none, or a damaged one. Raises OSError where it
    is there and cannot be read."""
    for tries in range(1, HELD_TRIES + 1):
        try:
            kept = json.loads(path.read_text("utf-8"))
        except (FileNotFoundError, ValueError):
            break
        except OSError:
            if tries == HELD_TRIES:
                raise
            time.sleep(HELD_S)
        else:
            return kept if isinstance(kept, dict) else {}
    return {}


def found_at(device: str, level: float) -> float:
    """The highest the bridge sets a microphone to: the level it was at before the bridge turned
    it down, or the one it is at now, when that is not where the bridge left it (a person has
    set it since) or nothing was taken."""
    try:
        with _levels_kept:
            kept = _levels().get(device)
    except OSError:
        kept = None
    found, left, asked = (number(kept.get(name)) for name in ("found_db", "left_db", "asked_db")) \
        if isinstance(kept, dict) else (None, None, None)
    return found if found is not None and found > level and _left_there(level, left, asked) else level


def _left_there(level: float | None, left: float | None, asked: float | None) -> bool:
    """Whether a microphone at `level` is where the bridge left it, or where it asked for it to be
    and was not told. A driver rounds what it is asked for to its own steps."""
    return _same(level, left) or None not in (level, asked) and abs(level - asked) < LEAST_STEP_DB


def _keep(device: str, found: float, left: float, asked: float | None = None) -> None:
    """A microphone found at `found` was left at `left`, and may now be at `asked`. Nothing is
    raised: one that could not be written is, from the next take on, one that was found where it
    was left."""
    try:
        with _levels_kept:
            kept = _levels()
            kept.pop(device, None)
            if found - min(left, left if asked is None else asked) >= 0.1:
                kept[device] = {"found_db": found, "left_db": left, **({} if asked is None else {"asked_db": asked})}
            config._write_atomic(_levels_path(), (json.dumps(kept, indent=2) + "\n").encode("utf-8"))
    except OSError as exc:
        if asked is None:                                    # else it is written again in a moment
            log.warning("a microphone was turned from %s to %s, and that could not be written down (%s)",
                        _db(found), _db(left), type(exc).__name__)


# ─────────────────────────── The take's sound ───────────────────────────

class _Sound:
    """What a take has recorded so far, from the WAV file Timegrapher is writing it to. The file
    is open only while it is read: Timegrapher packs it into a smaller one once the take is over
    and removes it, which an open file would stop."""

    def __init__(self, path: Path):
        self.path = path
        self.seconds = 0.0                      # recorded so far; 0 until the file's head is written
        with open(path, "rb") as file:
            head = file.read(4096)
            size = file.seek(0, os.SEEK_END)
        at, form = 12, None
        while at + 8 <= len(head):
            name, length = head[at:at + 4], int.from_bytes(head[at + 4:at + 8], "little")
            at += 8
            if name == b"data" and form is not None:
                # Its length is not final while the take records: the file's own size says it.
                _, channels, self._rate, _, self._frame, bits = form
                if bits != 16 or not self._rate or not channels or self._frame != 2 * channels:
                    raise ValueError(f"a sound file of {bits} bits")
                self._data = at
                self.seconds = (size - at) // self._frame / self._rate
                return
            if name == b"fmt " and at + 16 <= len(head):
                form = struct.unpack_from("<HHIIHH", head, at)
            at += length + length % 2

    @classmethod
    def of(cls, folder: Path, but=()) -> "_Sound | None":
        """The sound of the take recording into `folder`, or None while there is none yet.
        Timegrapher makes each take a folder of its own in it; `but` are the names of those of
        earlier takes, where one could not be removed."""
        for path in sorted(folder.glob(f"*/{SOUND_FILE}")):
            if path.parent.name not in but:
                sound = cls(path)
                return sound if sound.seconds else None
        return None

    def pieces(self, start: float) -> list:
        """The PIECES pieces from the take's second `start` on: the loudest sample of each, in
        dBFS, and whether the piece clips."""
        length = round(PIECE_S * self._rate) * self._frame
        out = []
        with open(self.path, "rb") as file:
            file.seek(self._data + round(start * self._rate) * self._frame)
            for _ in range(PIECES):
                piece = array.array("h", file.read(length))
                if sys.byteorder == "big":
                    piece.byteswap()
                loudest = max(max(piece), -min(piece)) / 32768 if piece else 0.0
                clips = loudest >= FULL \
                    and sum(1 for sample in piece if abs(sample) / 32768 >= FULL) >= FULL_SAMPLES
                out.append((20 * math.log10(loudest) if loudest else SILENT_DBFS, clips))
        return out


# ─────────────────────────── Setting one ───────────────────────────

class Setting:
    """One microphone, set by the first seconds of a take of `seconds` recorded from it into
    `folder`. `begin` it as the take starts, a moment before or after. When `again` comes true
    the microphone was changed, and the take is to be ended and started anew, with `begin` in
    between (what is in `folder` by then is of an earlier take, and not listened to); the one
    that stands is then recorded at one level. `finish` it once that is over. A thread of its
    own does the work, so a round of `run` held up by something else never leaves a level half
    way. For a `device` that has no name in Windows ("" is the default input) it does nothing at
    all."""

    def __init__(self, device: str, folder: Path, seconds: float, microphone: str = "The microphone"):
        self.device, self.folder, self.seconds = device, Path(folder), seconds
        self.microphone = microphone                         # as the person at the bench knows it: "Stand 1's microphone"
        self.until = min(SETTLE_S, seconds / 2)              # the last a change is made, by the take's own clock
        self.takes = 0                                       # begun so far,
        self.lost = 0                                        # and how many of them came to nothing (take_lost)
        self.how = "" if endpoint_of(device) else LEFT_ALONE
        self.again = False
        self.changed = False                                 # anything, since this take began, or it may have been
        self.trouble = ""                                    # what Windows said, or why the sound was not read
        self.began: Controls | None = None                   # as this take began
        self.now: Controls | None = None
        self.most: float | None = None                       # the highest its level is set to (found_at)
        self.found: float | None = None                      # its level before the bridge first moved it,
        self.left: float | None = None                       # and where the bridge last put it; None: not moved
        self.asked: float | None = None                      # where it was asked to be, until Windows says it is
        self.was: float | None = None                        # its level before it was first moved in this take
        self.listens, self.peak, self.clips = 0, None, False         # in this take, and what the last one heard
        self.watch_heard: bool | None = None                 # by the take that stood, once it is over
        self._stands = ""                                    # how it would end if the first seconds were over now
        self._from = AFTER_S                                 # where the next listen begins, by the take's own clock
        self._earlier = frozenset()                          # folders left of takes before this one
        self._over = threading.Event()
        self._thread: threading.Thread | None = None

    def begin(self) -> "Setting":
        """A take starts now."""
        if self._thread is not None:
            self._thread.join()                              # it asked for this take, and is done
        self._over.clear()
        self._ready()
        if not self.how:
            self._thread = threading.Thread(target=self._work, name="gain", daemon=True)
            self._thread.start()
        return self

    def _ready(self) -> None:
        self.takes += 1
        self.how = LEFT_ALONE if not endpoint_of(self.device) else \
            "" if self.takes - self.lost <= AGAIN_AT_MOST else OFTEN_ENOUGH
        self.again, self.changed, self.trouble, self.began, self.was = False, False, "", None, None
        self.listens, self.peak, self.clips = 0, None, False
        self._stands, self._from = "", AFTER_S
        if self.takes > 1:
            self._earlier = frozenset(path.name for path in self.folder.glob("*/"))

    def stop(self) -> bool:
        """The take is over: nothing is changed until another begins. Returns whether anything was
        in this one, or may still be, and it is then to be started anew."""
        self._over.set()
        if self._thread is not None:
            self._thread.join(4 * WINDOWS_ANSWERS_S)         # one look asks Windows three times at most
            if self._thread.is_alive():
                return True
        return self.changed

    def take_lost(self) -> None:
        """The take came to nothing by no doing of the microphone's, and another is to begin in its place
        (1.1.0): it broke off, or it was a test's first read and settled no beat rate. One more than its
        microphone may ask for. What was changed stays so, and the next goes on from there."""
        if self.stop():
            log.info("%s; the take came to nothing", self.note())
        self.lost += 1

    def finish(self, watch_heard: bool) -> "Setting":
        """The take that stands is over, or was called off. Nothing is changed from here on, but
        for a level moved for a reading that heard no watch (_put_back)."""
        self.stop()
        self.watch_heard, self.again = watch_heard, False
        if not self.how:
            self._ends()
        if not watch_heard and (self.asked is not None or not _same(self.found, self.left)):
            self._put_back()
        return self

    def _put_back(self) -> None:
        """Back to where the level was found, unless someone else has set it meanwhile."""
        try:
            self.now = controls(self.device)
            if _left_there(self.now.level, self.left, self.asked) and not _same(self.now.level, self.found):
                self._move(self.found)
                self.how = PUT_BACK
        except ControlError as exc:
            self.how, self.trouble = REFUSED, str(exc)
        except Exception as exc:
            self._went_wrong(exc)

    @property
    def settling(self) -> bool:
        """Whether clipping in Timegrapher's live reading says nothing yet: the take will not
        stand, or it has not been listened to."""
        return self.again or self.changed or not (self.how or self._stands)

    def _work(self) -> None:
        ends = time.monotonic() + self.until + STARTS_S
        while not self._over.wait(LOOK_S) and time.monotonic() < ends:
            if not self.look():
                return
        if not self.how:
            self._ends()

    def _ends(self, how: str = "") -> bool:
        """How it ended: with nothing given, as it stands with the first seconds over. Changed,
        the take is started again, unless it is over already or was called off."""
        self.how = how or self._stands or (RAN_OUT if self.changed else NO_SOUND)
        self.again = self.changed and not self._over.is_set()
        return False

    def look(self) -> bool:
        """One look at what the take has recorded so far, and what that asks for, done. Returns
        whether there is anything more to do. Nothing is raised."""
        try:
            more, self.trouble = self._look(), ""
        except ControlError as exc:
            self.trouble, self.changed = str(exc), self.changed or exc.unsure
            more = self._ends(REFUSED if self.began else NO_ANSWER)
        except OSError as exc:                               # it cannot be read this instant: at the next look
            more, self.trouble = True, type(exc).__name__
        except ValueError as exc:
            self.trouble = str(exc)
            more = self._ends(NO_SOUND)
        except Exception as exc:
            more = self._went_wrong(exc)
        return more

    def _went_wrong(self, exc: Exception) -> bool:
        """Something nobody thought of. It would end the bridge, and with it what watches the tests on the
        other stands; so it goes in the log, and the microphone stays as it is."""
        log.exception("%s: setting it went wrong", self.microphone)
        self.trouble = type(exc).__name__
        return self._ends(WENT_WRONG)

    def _look(self) -> bool:
        sound = _Sound.of(self.folder, self._earlier)
        if sound is None:
            return True
        if self.began is None:
            self.now = self.began = controls(self.device)
            if self.left is not None and not _left_there(self.now.level, self.left, self.asked):
                self.most = self.found = self.left = self.asked = None       # someone else has set it since
            if self.now.automatic is not True and not self.now.settable:
                return self._ends(NO_CONTROLS)
        if sound.seconds > self.until or self._over.is_set():
            return self._ends()
        if self.now.automatic is True:
            self.now, self.changed = _automatic_off(self.device, self.now), True
            self._listen_after_now()
            return True if self.now.settable else self._ends(SET)
        if sound.seconds < self._from + PIECES * PIECE_S:
            return True
        pieces = sound.pieces(self._from)
        self._from += PIECES * PIECE_S
        self.listens += 1
        self.peak = sorted(peak for peak, _ in pieces)[PIECES // 2]
        self.clips = sum(clips for _, clips in pieces) > PIECES // 2
        if not self.clips and QUIET_DBFS <= self.peak <= HOT_DBFS:
            return self._right(SET)
        change = CLIPPING_DB if self.clips else round((TARGET_DBFS - self.peak) * 2) / 2
        level = self.now.level
        if self.most is None:
            self.most = found_at(self.device, level)
        to = min(self.most, max(self.now.lowest, level + change))
        if (to - level) * change <= 0 or abs(to - level) < LEAST_STEP_DB:
            return self._right(LOWEST if change < 0 else QUIET)
        self.found = level if self.found is None else self.found
        self._move(to)
        self._stands = ""
        if _same(self.now.level, level):
            return self._ends(STUCK)
        # Said here, and not by comparing where the level is with where it began: up for an empty stand,
        # and down again for the watch then put on it, ends where it began in a take of two loudnesses.
        self.changed = True
        self.was = level if self.was is None else self.was
        self._listen_after_now()
        return True

    def _move(self, to: float) -> None:
        """Its level, to `to`. Written down before Windows is asked and again as it says where it is. Once
        it refused, nothing was asked for: a level someone then sets near it is theirs. While it only has
        not answered, the change can still be made, after its time, and is the bridge's to give back."""
        self.left, self.asked = self.now.level, to
        _keep(self.device, self.most, self.left, to)
        try:
            self.now = _set_level(self.device, self.now, to)
        except ControlError as exc:
            if exc.refused:
                self._stays()
            raise
        self._stays()

    def _stays(self) -> None:
        self.left, self.asked = self.now.level, None
        _keep(self.device, self.most, self.left)

    def _right(self, how: str) -> bool:
        """As right as it can be made. Reached by a change, the take starts again at once; found
        so, it goes on being listened to until the first seconds are over."""
        self._stands = how
        return self._ends() if self.changed else True

    def _listen_after_now(self) -> None:
        self._from = math.inf                                # not in this take, if its file cannot be read just now
        sound = _Sound.of(self.folder, self._earlier)
        if sound is not None:
            self._from = sound.seconds + AFTER_S

    # In words.

    def changes(self) -> str:
        """What the bridge changed in this take: "automatic gain off, level down 12 dB to 11 dB". ""
        for nothing, and for what it cannot tell."""
        did = ["automatic gain off"] if self.changed and self.now.automatic is not self.began.automatic else []
        if self.was is not None and self.now.level is not None:
            by = round(self.now.level - self.was, 1)
            did.append((f"level {'down' if by < 0 else 'up'} {_db(abs(by))} to " if by else "level back at ")
                       + _db(self.now.level))
        return ", ".join(did)

    def words(self) -> str:
        """What the person at the bench should know once the reading is over: what a level could
        not help. "" when there is nothing, or when it could not be asked (the log says so)."""
        but = {
            LOWEST: "The sound still clips with its level as low as it goes." if self.clips else "",
            QUIET: "The first seconds were quiet, and the bridge turns no level up past where it found it."
                   if self.watch_heard else "",             # the watch is, or it was put on after them
            STUCK: "Its level does not move.",
            REFUSED: f"Windows did not take a change to it ({self.trouble}).",
        }.get(self.how, "")
        return f"{self.microphone}: {but}" if but else ""

    def note(self) -> str:
        """How this take's setting went, for the log."""
        parts = [f"{self.microphone}: {self.how or 'not finished'}"]
        if self.changes():
            parts.append(self.changes())
        elif self.now is not None and self.now.level is not None:
            parts.append(f"level {_db(self.now.level)}")
        if self.peak is not None:
            parts.append(f"{self.listens} listen(s), the last with its peak at {self.peak:.1f} dBFS"
                         + (" and clipping" if self.clips else ""))
        if self.trouble:
            parts.append(self.trouble)
        if self.again:
            parts.append("the take starts again")
        return "; ".join(parts)


def _same(one: float | None, other: float | None) -> bool:
    """Whether two levels are one, both not known included: a driver gives one back a little off."""
    return one is other if None in (one, other) else abs(one - other) < 0.1


def _db(value: float) -> str:
    return f"{round(value, 1) + 0.0:g} dB"


def describe(device: str) -> str:
    """A microphone's controls as they stand, for `bench-bridge gain`. Raises ControlError."""
    now, level = controls(device), "no level to set"
    if now.settable:
        found = found_at(device, now.level)
        level = f"level {_db(now.level)} (" + (f"found at {_db(found)}; " if found > now.level else "") \
            + ("as low as it goes)" if now.level <= now.lowest else f"the bridge takes it down to {_db(now.lowest)})")
    automatic = {None: "no automatic gain", True: "automatic gain ON", False: "automatic gain off"}[now.automatic]
    return f"{level}, {automatic}"
