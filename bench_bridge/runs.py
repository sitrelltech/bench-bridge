# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""Power Reserve Tests: one Timegrapher recorder per run, watched until it ends.

A Power Reserve Test (bridge 0.5.0) runs Timegrapher's
recorder in power reserve mode, `record FOLDER --position P --power-reserve --json
--live FILE` (since 0.9.0 with `--bph` at the rate the test's first read found,
below), until the watch stops (the last beat before 10 minutes with none) or
80 hours pass. So the bridge cannot sit and wait for it as it does for an 80 second
check. It starts the recorder as its own process, detached from the bridge, with
its output going to files, and keeps a small state file beside the run's folder:
the request, the process's id and when the process was made, and the folder.
`run` then goes on asking the server for work, and on every round (cli.py):

  * while the recorder runs, at the back office's pace it sends the run's summary: the
    latest reading and the trend, from Timegrapher's live file (live.py);
  * when the recorder has ended, it reads the document the recorder printed and
    posts its power-reserve/1 result, or says the run ended with none;
  * when the server says the run was abandoned, it ends the recorder. The sound
    stays on this computer;
  * when the server says staff stopped it (Stop test, 0.7.0), it asks the recorder
    to end early through Timegrapher's own stop file (`--stop-file`, Timegrapher
    1.1.0). The recorder then ends "by hand" with the hours so far and its
    power-reserve.json, as the app's Stop does, and the next round posts that
    result as for any other ending. Only a run whose recorder was started with a
    stop file can be stopped (an older Timegrapher has none); every summary says
    whether this one can (`stoppable`), so the shop offers Stop only then.

Since 0.9.0 a test starts with a first read, and the beat rate comes from it:
`record FOLDER.bridge/
first-read --position P --seconds 45 --json --live FILE`, on Auto, as its own
process like the recorder. When it ends, the next round reads the beat rate it
found and starts the recorder with `--bph` at that rate, which Timegrapher then
holds for the whole run. On Auto the recorder's live reading could let go of the
watch on noise at the bench (loud voices) and lock another rate, and its stop
check, counting runs of beats at the rate it held, then ended the test "stopped"
while the watch ran (Timegrapher issue #2496: a watch still reading 236 degrees
ended at 30 hours). A held rate cannot be let go of. A
first read that heard no regular beat, or heard only 72,000 bph, which is what a
timing microphone's own hum reads as with no watch on it (Timegrapher #2112),
starts no recording: the test fails as `no_rate`, so a stand with no watch, or a
stopped one, is said instead of recording an empty stand for days. A noise in the
read can hide a watch that runs, or give a rate it does not beat at, which would
then be held for days. So since 1.1.0 the sound of a read that leaves the rate in
doubt is read again without its first seconds (_read_again); where that settles
nothing the bench listens a second time, and a third where two gave two rates
(settled). While the first read listens, its latest reading is the run's summary
(never `done`, and no trend: the run's own trend starts with the recording), and
each summary says whether the recorder will be stoppable (stoppable()).

Open Timegrapher 1.2.0 prints `record/3`: where a take hears no watch, its check's
`bph` is the rate set, or null on Auto (so a first read of an empty stand gives no
rate at all, its #2738), `beats_found` 0 and `beats_expected` null. It gives no
figures where no watch is heard, on a second or two of beats, and at a rate the watch
does not beat at; so a run held at a wrong rate reads no rate, and mostly no figures at
all, for the whole run (live.py sends the rate Timegrapher names as heard, `bph_heard`),
its hours have none, and figures go blank for moments in a good run too. Every such
figure is left out of a summary's latest reading and goes as null in its trend and in
the result, as an hour of silence always has, and the run and its result go on as for
any other.

Since 0.9.1 the run's own trend (trend.py) is folded from the live file about every
half second, by a thread of its own (Sampler), as well as with each summary.
Timegrapher after 1.1.0 (its #2320) keeps the live file's trend as the whole take in
at most 300 points, the first reading of each step, the step doubling as the take
grows (8 seconds from 20 minutes), with only the newest reading always there: a
bridge that read the file only for its summary, every 15 seconds, had too few
readings for a quarter minute's point from about 20 minutes on, and the running
chart froze there. Read every half second it has each reading, on either
Timegrapher, and also while a Read from Bench check or a server that cannot be
reached holds the round up. A result's figures outside what the shop's server
keeps are left out (null) before it is posted, rather than have the whole result
refused, which lost the test's hours; one refused all the same fails as
`result_refused`.

Since 0.9.9 a run says how much of its sound clipped (reading.py says what counts): its first
read's share, kept in its state file, goes with every summary and with the result; each
summary carries the latest reading's; and the result carries the whole run's, from the
recorder's own check, and each hour's where that hour has one. The run records whatever the
share: the bench is warned, and the amplitude and the beat error are read knowing it.

Because the recorder is its own process and its output goes to files, a run
survives the bridge being stopped and started again: on start the bridge reads
the state files and carries on. While a recorder runs it asks Windows not to sleep
(the standard Windows call; it lets go when none runs). It refuses to start a run
with less than 30 GB free where runs are kept, since an 80 hour run can write
27.6 GB of sound. A run's folder, with its sound, is deleted keep_run_days after
its result was posted; the result stays on the shop's server. Since 0.9.3 a run
whose result the server refused for good is kept until a person deletes it: its
folders hold the only copy of the test. Since 0.9.4 `bench-bridge resend` sends such a
result again once the cause is put right (resent): taken, the run is a posted one.

Since 1.1.0 a run whose recording breaks off as it begins starts again by itself: Timegrapher
stopped with an error, as it does when Windows' sound engine crashes (engine.py), in the run's
first ten minutes (cli._starts_again says when, and how often). One crash ends the runs of every
stand, so each waits for its turn, and they start one after the other (opens_in). It starts from its
first read whichever broke off, that read or the recorder after it (start_over), because its
microphone is set in that read, and one that lost its power for a moment comes back with its
automatic gain on. So the run time counts from the recording that stood, and is short by the minutes
before it. A run that has recorded for longer ends with no result, as before: a recorder that stops
with an error prints none, and what it heard is only in its sound.

Each run's own folder is a clean Timegrapher session folder (FOLDER), outside
Timegrapher's library. The bridge's files sit beside it, in FOLDER.bridge:
state.json, record.json (what the recorder printed), record.err, live.json,
trend.json (the run's own trend, 0.8.0), once staff stop the run, the stop file
`stop`, and since 0.9.0 the first read: its own Timegrapher folder `first-read`
(a session file of its own, since Timegrapher refuses a `--bph` that disagrees
with the session file in the folder it records into) and first-read.json,
first-read.err and first-read-live.json.

Nothing the server sends becomes part of a command line except a position from
the fixed list and a lift angle inside Timegrapher's own range; the microphone is
the one this computer's station names, the stop file's path is this bridge's
own, and the beat rate is the one Timegrapher's own first read printed, checked
here. Source for every flag and field: Timegrapher v1.0.1,
docs/reference/agent-interface.md (`record`, its `--seconds` and `--bph`, and
its `check`) and app.md (Power Reserve, power-reserve.json), and for
`--stop-file` Timegrapher v1.1.0's `record --help` and docs/reference/long-runs.md.
"""

import contextlib
import copy
import errno
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path

from . import config, engine, hostclock, live, timegrapher, trend
from .reading import _dig, clipped_share, clipped_share_of_take, number, software_text

log = logging.getLogger("bench_bridge")       # the bridge's one log (cli.py sets it up)

STATE_FILE, RESULT_FILE, ERROR_FILE, LIVE_FILE = "state.json", "record.json", "record.err", "live.json"
STOP_FILE = "stop"                       # 0.7.0: made when staff stop the run (Timegrapher's --stop-file)
MIN_FREE_BYTES = 30 * 1000 ** 3          # an 80 hour run writes up to 27.6 GB of sound
RUN_MAX_BYTES = int(27.6 * 1000 ** 3)    # 80 hours at 48 kHz, one file an hour
SUMMARY_EVERY_S = 30.0                   # the server's own pace when it says none
RESULT_SCHEMA = "power-reserve/1"
MAX_HOURS, MAX_PAUSES = 81, 500
RESULT_PATIENCE_S = 600.0                # a result file that cannot be read is tried for this long
SAVE_RETRY_S = 0.5                       # a new run's first save, refused, is tried again this soon
# 0.9.0: a test's first read finds the beat rate the recorder then holds.
FIRST_READ_S = 45                        # the first read: 45 seconds on Auto
FIRST_READ_DIR = "first-read"            # its own Timegrapher folder, in FOLDER.bridge
FIRST_FILE, FIRST_ERROR_FILE, FIRST_LIVE_FILE = "first-read.json", "first-read.err", "first-read-live.json"
HUM_BPH = 72000                          # a timing microphone's own 1 kHz line, with no watch (Timegrapher #2112)
MIN_BPH, MAX_BPH = 3600, 144000          # a beat rate the server keeps (as a result's `bph`)
FIRST_READ, RECORDING = "first_read", "recording"
LISTENS_AT_MOST = 3                      # 1.1.0: how often a first read listens for one beat rate (settled)
AGAIN_DIR = "read-again"                 # where its sound is read again, in FOLDER.bridge (_read_again),
AGAIN_FROM_S = (10, 20)                  # from these seconds on,
AGAIN_WITHIN_S = 300.0                   # and for how long at most, in all: seconds, and minutes on a slow and busy one
SAME_S_PER_DAY = 30.0                    # two readings of the same beats differ by a few seconds a day at most
SURE_S_PER_DAY = 1000.0                  # few watches are further out than this; a beat rate read wrong is
SLOW_BPH = 18000                         # few beat slower, and a faster one can be read as one of these
FASTEST_BPH = 36000                      # few beat faster
MOST_BEATS = 0.8                         # a rate counts where so many of the beats it makes are found,
NEARLY_ALL = 0.93                        # and a faster one than was named where so many are;
SOME_BEATS = 0.6                         # where only so many are, a noise can have hidden the others
SMALL_DEG = 150.0                        # a watch wound up swings wider, so a slow one that does not is in doubt
# 0.9.1: how often a recording test's live file is read for its own trend (Sampler). Timegrapher
# replaces the file about once a second of sound, and after 1.1.0 keeps only the newest reading
# of each second for sure, so it is read twice as often and no reading is missed.
SAMPLE_EVERY_S = 0.5
# 0.9.1: what the shop's server keeps of a result. A figure outside it is left out (null),
# as the trend's are (trend._BOUNDS);
# before, the server refused the whole result, and the test's hours were lost.
RUN_MAX_S = 81 * 3600.0
_HOUR_BOUNDS = {"span_s": (0.0, 3700.0), "rate_s_per_day": (-9999.0, 9999.0),
                "amplitude_deg": (0.0, 400.0), "beat_error_ms": (-100.0, 100.0), "read_s": (0.0, 3700.0)}
_LIFT_BOUNDS = (10.0, 90.0)
_CAVEAT_RE = re.compile(r"\A[a-z0-9_]{1,40}\Z")


class RunError(Exception):
    """A run that cannot start. `code` is the short reason the server is told."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


class ListenAgain(Exception):
    """A run's first read settled no beat rate yet, for the reason given, and is to listen once
    more (1.1.0: settled)."""


class NoResult(Exception):
    """The recorder ended and left no power-reserve/1 document to post."""


class NotYet(Exception):
    """The recorder's document is there and cannot be read this instant (another
    program has it): not the same as no document. It is read again on a later round. So is
    (1.1.0) a first read's whose sound is being read again."""


@dataclass
class Run:
    id: str                       # the server's id for the run
    reading_key: str
    station: str
    position: str
    folder: str                   # Timegrapher's session folder for this run
    lift: float | None = None
    label: str = ""
    pid: int = 0
    created: int | None = None    # when the process was made, as the system reports it
    started_at: str = ""
    state: str = "running"        # running | posted | failed | abandoned
    ended_at: str = ""
    sent_summary_at: float = 0.0  # time.time() the next summary is due (0.8.4; before it, when the last one went)
    stop_file: str = ""           # 0.7.0: the recorder's --stop-file; "" = it cannot be stopped early
    stop_asked_at: str = ""       # 0.7.0: when this bridge made the stop file, as staff asked
    # 0.9.0. A state file from before has neither, and its recorder already records.
    phase: str = RECORDING        # first_read while the first read listens (pid is its), then recording
    bph: int | None = None        # the beat rate the first read found, which the recorder holds
    audio_file: str = ""          # `run --file`: the recording both are played from, in place of the microphone
    # 0.9.9: the share of the first read's beats whose sound clipped, or None (reading.clipped_share_of_take).
    first_clipped: float | None = None
    # 0.9.3: the server refused its result for good, so its folders hold the only copy of the
    # test: prune never deletes them, and `bench-bridge status` lists them for a person.
    result_refused: bool = False
    broke_off: int = 0            # 1.1.0: how often its recording broke off and was started again
    # 1.1.0: the beat rate each listen of its first read gave so far, None where it gave none (settled).
    heard: list = field(default_factory=list)

    @property
    def bridge_dir(self) -> Path:
        folder = Path(self.folder)
        return folder.with_name(folder.name + ".bridge")

    @property
    def active(self) -> bool:
        return self.state == "running"

    @property
    def first_reading(self) -> bool:
        """Whether this run is still at its first read (0.9.0): no recorder yet."""
        return self.phase == FIRST_READ


def folder_bytes(path: Path) -> int:
    """What a run's folder holds on disk now, in bytes (0 when it cannot be read)."""
    total = 0
    try:
        for entry in os.scandir(path):
            if entry.is_file(follow_symlinks=False):
                total += entry.stat(follow_symlinks=False).st_size
            elif entry.is_dir(follow_symlinks=False):
                total += folder_bytes(Path(entry.path))
    except OSError:
        return total
    return total


def still_to_write(settings: config.Settings) -> int:
    """Bytes the runs recording on this computer may still write, at most: each
    one's 80 hours of sound less what it has written (0.6.0, for several at once).
    A run at its first read (0.9.0) will record all of its 80 hours."""
    return sum(max(0, RUN_MAX_BYTES - folder_bytes(Path(run.folder)))
               for run in active(settings) if busy(run))


def busy(run: "Run") -> bool:
    """Whether a run still holds its station, its room and its folder: its process
    runs, or it is at its first read (0.9.0), which a round later, once the read has
    ended, becomes a recorder (or a test failed for want of a rate), or it waits to
    start again (1.1.0)."""
    return running(run) or run.first_reading or run.id in start_again


def opens_in() -> float:
    """In how many seconds a microphone may be opened, for a test or a take (1.1.0: engine.opens_in). It
    looks first whether the recording of a test has broken off since it was last asked: what ended that
    one can have ended the others too, and they are seen to in the next round only."""
    for rid, child in _children.items():
        if rid not in _broken_off and child.poll() not in (None, 0):
            _broken_off.add(rid)
            engine.broke_off()
    return engine.opens_in()


def free_bytes(path: Path) -> int:
    """Free space on the drive that holds `path` (tests replace it)."""
    probe = Path(path)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return shutil.disk_usage(probe).free


# ─────────────────────────── The process ───────────────────────────

_children = {}       # run id -> Popen, for the recorders this process started
_broken_off = set()  # the ones of them that ended with an error, once opens_in has seen it (1.1.0)
start_again = set()  # the runs whose recording broke off and that wait for their turn to start again (1.1.0)

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    _k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.SetThreadExecutionState.argtypes = [wintypes.DWORD]
    _k32.SetThreadExecutionState.restype = wintypes.DWORD
    _QUERY, _TERMINATE, _STILL_ACTIVE = 0x1000, 0x0001, 259
    _ES_CONTINUOUS, _ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001

    def _created(handle) -> int | None:
        times = [wintypes.FILETIME() for _ in range(4)]
        if not _k32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return None
        return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime

    def process_created(pid: int) -> int | None:
        handle = _k32.OpenProcess(_QUERY, False, pid)
        if not handle:
            return None
        try:
            return _created(handle)
        finally:
            _k32.CloseHandle(handle)

    def _still_running(pid: int, created) -> bool:
        handle = _k32.OpenProcess(_QUERY, False, pid)
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not _k32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != _STILL_ACTIVE:
                return False
            return created is None or _created(handle) == created
        finally:
            _k32.CloseHandle(handle)

    def _terminate(pid: int, created) -> None:
        handle = _k32.OpenProcess(_TERMINATE | _QUERY, False, pid)
        if not handle:
            return
        try:
            if created is None or _created(handle) == created:
                _k32.TerminateProcess(handle, 1)
        finally:
            _k32.CloseHandle(handle)

    def awake(on: bool) -> None:
        """Ask Windows not to sleep while a run records, or let go."""
        _k32.SetThreadExecutionState(_ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if on else 0))

    _DETACHED = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | timegrapher.NOT_BEHIND)
    _BREAKAWAY = 0x01000000      # CREATE_BREAKAWAY_FROM_JOB: outlive a job the bridge runs in
else:
    def process_created(pid: int) -> int | None:
        try:
            with open(f"/proc/{pid}/stat", encoding="ascii") as handle:
                return int(handle.read().rsplit(")", 1)[1].split()[19])
        except (OSError, ValueError, IndexError):
            return None

    def _still_running(pid: int, created) -> bool:
        # A recorder this very process started and then lost track of has ended
        # as a zombie, which kill(0) still answers for: reap it first. One started
        # by a bridge that has since stopped is not our child (the system reaps
        # it), so waitpid refuses and kill(0) decides as before.
        try:
            done, _status = os.waitpid(pid, os.WNOHANG)
            if done == pid:
                return False
        except ChildProcessError:
            pass
        except OSError:
            return False
        try:
            os.kill(pid, 0)
        except (ProcessLookupError, PermissionError, OSError):
            return False
        return created is None or process_created(pid) in (None, created)

    def _terminate(pid: int, created) -> None:
        if _still_running(pid, created):
            try:
                os.kill(pid, 9)
            except OSError:
                pass

    def awake(on: bool) -> None:
        """Keeping the computer awake is a Windows call; elsewhere it is bench setup."""


def running(run: Run) -> bool:
    """Is this run's recorder still running? The process this bridge started is
    asked directly; one from before a restart is found by its id and the time it
    was made, so a new process that happens to get the same id is never taken
    for it."""
    child = _children.get(run.id)
    if child is not None:
        return child.poll() is None
    return bool(run.pid) and _still_running(run.pid, run.created)


def answered(run: Run) -> int | None:
    """The exit code of a run's Timegrapher, its first read's or its recorder's (1.1.0), or None
    where nobody can say: it still runs, or a bridge before this one started it."""
    child = _children.get(run.id)
    return None if child is None else child.poll()


def last_words(run: Run) -> tuple:
    """When a run's Timegrapher that has ended last wrote to its error file (time.time(); now when
    that cannot be read), and the last line there (1.1.0): why it stopped, for the bridge's log."""
    path = run.bridge_dir / (FIRST_ERROR_FILE if run.first_reading else ERROR_FILE)
    try:
        with open(path, "rb") as file:
            file.seek(max(0, file.seek(0, os.SEEK_END) - 2000))
            lines = file.read().decode("utf-8", errors="replace").split("\n")
        when = path.stat().st_mtime
    except OSError:
        return time.time(), ""
    said = next((line.strip() for line in reversed(lines) if line.strip()), "")
    return when, "".join(ch if ch.isprintable() else " " for ch in said)[:200]


def end(run: Run) -> None:
    """End this run's recorder, if it still runs. Its sound stays on this computer."""
    child = _children.pop(run.id, None)
    if child is not None:
        if child.poll() is None:
            child.kill()
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pass
        return
    if run.pid:
        _terminate(run.pid, run.created)


def stoppable(run: Run, cmd) -> bool:
    """Whether a summary says this run can be stopped by hand (0.7.0: its recorder has a
    stop file). At its first read (0.9.0) it says whether its recorder will have one: the
    card offers Stop test from the start, as before the first read, and never says for its
    first minute that a bench that can stop a test cannot. A stop asked meanwhile is the
    server's to keep, and is acted on once the recorder records (the next summary's answer
    still says so), so the test ends by hand moments after the first read."""
    if run.first_reading:
        return cmd is not None and timegrapher.can_stop(cmd)
    return bool(run.stop_file)


def recording_begun(run: Run) -> bool:
    """Whether the run's recorder has begun recording (0.9.8): its live file is there.
    Timegrapher writes it only once it records, after its own checks, and one of those
    refuses a stop file that is already there ("is already there; remove it first"). So
    the stop file waits for this (cli._supervise)."""
    return (run.bridge_dir / LIVE_FILE).is_file()


def stop(run: Run) -> bool:
    """Stop this run by hand and keep it (Stop test, 0.7.0): make the recorder's
    stop file, which Timegrapher answers as its app's Stop: the recording ends
    "by hand", the take is checked and power-reserve.json is written with the
    hours so far, and the next round posts that result as for any other ending.
    Only a run started with a stop file can be stopped. Asked again, it changes
    nothing. Returns whether the run is now stopping."""
    if not run.stop_file:
        return False
    if run.stop_asked_at:
        return True
    try:
        # Always the run's own stop file beside its folder, the one the recorder
        # was given; never a path read from anywhere else.
        with open(run.bridge_dir / STOP_FILE, "xb"):
            pass
    except FileExistsError:
        pass
    except OSError:
        return False
    # The stop file is made, so the run is stopping whether or not this is kept: asked
    # again on a later round, the file is found there and the state is kept then.
    run.stop_asked_at = datetime.now(timezone.utc).isoformat()
    keep(run)
    return True


# ─────────────────────────── State files ───────────────────────────

def save(run: Run) -> None:
    path = run.bridge_dir / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(run), indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


_unsaved = set()       # the runs whose state could not be kept at the last try
_unread = {}           # run id -> when its result file first could not be read
_ended = {}            # run id -> (state, ended_at) of an ending that could not be kept yet (0.8.5)
_unread_said = set()   # the runs the log has said so of


def keep(run: Run) -> bool:
    """save(), for the rounds of `run`: says whether the state was kept and never
    raises (0.8.3). A state file that cannot be replaced at that instant (a virus
    scanner, a backup, another program reading it, a full disk) raised out of the
    round and ended `bench-bridge run` with a traceback, from 0.5.0 to 0.8.2: the
    recorders went on, but nothing more was reported and no Stop test was acted on,
    for ANY run, until a person started the bridge again. On a test that runs for
    days with nobody watching, that could cost a night.

    What was not kept is kept on a later round, and each step that ends in a save can
    be done twice: a summary's time is held in memory for the pace, a stop file is
    found already there, and a result posted again is one the server answers it
    already has."""
    try:
        save(run)
    except OSError as exc:
        if run.id not in _unsaved:
            _unsaved.add(run.id)
            log.warning("run %s: its state could not be saved (%s); it is tried again",
                        run.id, type(exc).__name__)
        return False
    if run.id in _unsaved:
        _unsaved.discard(run.id)
        log.info("run %s: its state is saved again", run.id)
    return True


def load_all(settings: config.Settings) -> list:
    """Every run this computer has a state file for, oldest first. A state file
    that cannot be read is skipped (and left where it is)."""
    root = config.runs_dir(settings)
    if not root.is_dir():
        return []
    known = {f.name for f in fields(Run)}
    out = []
    for path in sorted(root.glob(f"*.bridge/{STATE_FILE}")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            out.append(Run(**{k: v for k, v in raw.items() if k in known}))
        except (OSError, ValueError, TypeError):
            continue
    return out


STILL_S = 600.0         # a recorder writes its live file about once a second


def load_all_known(settings: config.Settings, *, but_still: bool = False) -> list | None:
    """Every run this computer has a state file for, as load_all, or None when one of
    those files cannot be read at this instant or is damaged (0.8.6). Asked which tests
    this computer has (cli._reconcile), the answer is never made from part of them: a run
    whose file another program held for an instant would be taken for one it has no
    record of, failed on the server, and its recorder ended at its next summary.

    The folder is listed with os.scandir, and any trouble listing it, or one of its runs'
    folders, is None too (0.8.7): Path.glob drops a folder it cannot list without a word.
    A runs folder that is not there is None when this install has kept runs in it (a
    drive unplugged, a share offline, a letter not mapped yet: config.runs_folder_made),
    and an empty list only when it never has.

    Asked which of them may be recording (1.0.0, `but_still`), a file that cannot be read is
    passed over once nothing in its run's folder was written for STILL_S. A damaged one stays
    where it is for good: a computer that lost its power as a test's state was written."""
    root = config.runs_dir(settings)
    try:
        entries = sorted(e.name for e in _scan(root) if e.name.endswith(".bridge") and e.is_dir())
    except FileNotFoundError:
        return None if config.runs_folder_made(root) else []
    except OSError:
        return None
    known = {f.name for f in fields(Run)}
    out = []
    for name in entries:
        path = root / name / STATE_FILE
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            out.append(Run(**{k: v for k, v in raw.items() if k in known}))
        except FileNotFoundError:
            if not (root / name).is_dir():
                return None                 # its folder went while it was listed
            continue                        # a run's folder with no state file: no run
        except (OSError, ValueError, TypeError):
            if but_still and _still(root / name):
                continue
            return None
    return out


def _still(folder: Path) -> bool:
    """Whether nothing in a run's folder was written for STILL_S. What goes as it is looked at is
    being written."""
    try:
        return all(abs(time.time() - os.stat(entry.path).st_mtime) > STILL_S for entry in _scan(folder))
    except OSError:
        return False


def _scan(root: Path) -> list:
    """The entries of the runs folder, read whole (raises as os.scandir does)."""
    with os.scandir(root) as found:
        return list(found)


def active(settings: config.Settings) -> list:
    return [run for run in load_all(settings) if run.active]


def finish(run: Run, state: str, *, result_refused: bool = False) -> None:
    """Record how a run ended on this computer: posted, failed or abandoned; with
    result_refused (0.9.3), failed because the server refused its result for good, so its
    folders are kept until a person deletes them (prune)."""
    run.state = state
    run.result_refused = run.result_refused or result_refused
    run.ended_at = datetime.now(timezone.utc).isoformat()
    _children.pop(run.id, None)
    _broken_off.discard(run.id)
    _unread.pop(run.id, None)
    _unread_said.discard(run.id)
    _again.pop(run.id, None)
    start_again.discard(run.id)
    _forget_trend(run.id)                 # 0.9.1: not read again, and not held in memory
    if not keep(run):
        _ended[run.id] = (run.state, run.ended_at, run.result_refused)


def resent(run: Run) -> bool:
    """A run whose refused result the server took when it was sent again (0.9.4, `bench-bridge
    resend`): from now it is a posted run like any other. It is no longer listed as kept, and its
    folders go keep_run_days after this moment (prune), since that is when its result reached the
    server. Says whether the state was kept; if not, it is still listed as kept, and the next
    resend is answered that the server has it already."""
    run.state = "posted"
    run.result_refused = False
    run.ended_at = datetime.now(timezone.utc).isoformat()
    return keep(run)


def retry_ending(run: Run) -> bool:
    """Whether this run has ended in this process with an ending that could not be kept
    (0.8.5); if so, only keeping it is tried again. Before, an ended run whose state file
    could not be written was worked out again every round from the file, which still said
    running: its result posted again, or recorder_ended again, a log and console line each
    round; and a run abandoned in the shop whose save was refused was next taken for one
    whose recorder ended without a result, and kept as failed, not abandoned."""
    ended = _ended.get(run.id)
    if ended is None:
        return False
    run.state, run.ended_at, run.result_refused = ended
    if keep(run):
        _ended.pop(run.id, None)
    return True


# ─────────────────────────── Starting one ───────────────────────────

def station_for(settings: config.Settings, key) -> dict | None:
    return next((s for s in config.stations_of(settings) if s.get("key") == key), None)


def _folder_name(label: str, key: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in label)[:40]
    return f"{stamp}_{safe}_power-reserve_{key[-8:]}"


def start(settings: config.Settings, cmd: list, request: dict, *, audio_file: str = "") -> Run:
    """Start one run the server handed over (already checked: cli._checked_run): since
    0.9.0 its first read, which listens FIRST_READ_S seconds on Auto for the beat rate
    the recorder then holds (begin_recording, on a later round of `run`). Raises
    RunError when it cannot start. With audio_file the first read and then the
    recorder play that recording back in real time in place of the microphone
    (Timegrapher does so whenever it keeps a live file), to try a run with no watch
    on the stand."""
    station = station_for(settings, request["station"])
    if station is None:
        raise RunError(f"This bench has no station {request['station']!r}.", "no_station")
    root = config.runs_dir(settings)
    try:
        root.mkdir(parents=True, exist_ok=True)
        config.mark_runs_folder(root)        # 0.8.7: out of sight later, it is "cannot tell"
        free = free_bytes(root)
    except OSError as exc:
        raise RunError(f"The folder for runs cannot be used ({exc}).", "disk_full") from None
    if free < MIN_FREE_BYTES:
        raise RunError(f"Only {free / 1e9:.1f} GB is free in {root}; a run needs 30 GB.", "disk_full")
    # Since 0.6.0 another run may be recording here: it may still write up to its
    # 80 hours, so its room is kept for it too.
    others = still_to_write(settings)
    if others and free < MIN_FREE_BYTES + others:
        raise RunError(f"Only {free / 1e9:.1f} GB is free in {root}; a run needs 30 GB, and the runs "
                       f"already recording here may still write {others / 1e9:.1f} GB.", "disk_full")
    folder = root / _folder_name(request["label"], request["reading_key"])
    run = Run(id=request["id"], reading_key=request["reading_key"], station=station["key"],
              position=request["position"], folder=str(folder), lift=request.get("lift"),
              label=request["label"], started_at=datetime.now(timezone.utc).isoformat(),
              phase=FIRST_READ, audio_file=audio_file)
    _first_read(run, cmd, station)
    # A first read with no state file would be followed by nothing, and no recorder would
    # start. Refused, the read is ended, the run's new folders are removed (left behind,
    # prune never saw them: they have no state file), and the run is said not to have
    # started.
    refused = _first_save(run)
    if refused is None:
        return run
    end(run)
    root = config.runs_dir(settings)
    for made in (run.bridge_dir, folder):
        if made.parent == root and made.is_dir() and not made.is_symlink():
            _remove_folder(made)
    raise RunError(f"The run's state could not be written ({refused}).", _refused_code(refused)) from None


def _first_read(run: Run, cmd: list, station: dict) -> None:
    """Start a run's first read: one ordinary take on Auto, in a folder of its own, kept with
    the run."""
    read_dir = run.bridge_dir / FIRST_READ_DIR
    read_dir.mkdir(parents=True, exist_ok=True)
    args = ["record", str(read_dir), "--position", run.position, "--seconds", str(FIRST_READ_S),
            "--json", "--live", str(run.bridge_dir / FIRST_LIVE_FILE)]
    args += _input(station, run.audio_file)
    if run.lift is not None:
        args += ["--lift", timegrapher.lift_words(run.lift)]
    _launch(run, cmd, args, FIRST_FILE, FIRST_ERROR_FILE)


def start_over(run: Run) -> None:
    """Make a run ready for another first read, its recorder having stopped with an error (1.1.0;
    cli._starts_again says when). What the recorder left, minutes at most, is removed, and the
    run's own trend starts anew with the next one, as its run time does. The live file must be
    gone: its readings would be taken for the next recorder's, and so would its being there
    (recording_begun). Raises RunError when another program holds it for good."""
    end(run)
    with _trend_lock:                           # Sampler reads it no more until a round finds the new one
        _sampled.pop(run.id, None)
    try:
        _remove(run.bridge_dir / LIVE_FILE)
    except OSError as exc:
        raise RunError(f"Another program holds what the recorder left ({exc}).", "failed") from None
    timegrapher.clear(Path(run.folder))
    with contextlib.suppress(OSError):          # the new trend's first point replaces it all the same
        (run.bridge_dir / trend.TREND_FILE).unlink()
    with _trend_lock:
        _saved_key.pop(run.id, None)
        _trends[run.id] = (run.bridge_dir, trend.new())
    run.phase, run.bph, run.first_clipped, run.stop_file, run.heard = FIRST_READ, None, None, "", []


def end_first_read(run: Run) -> None:
    """End a run's first read and remove it, for another in its place (1.0.0): its microphone
    was set while it listened (gain.py), and only a take of one loudness is read; or (1.1.0)
    it broke off, or the recorder after it did, or it settled no beat rate (settled)."""
    end(run)
    run.first_clipped = None
    _again.pop(run.id, None)
    timegrapher.clear(run.bridge_dir / FIRST_READ_DIR)
    with contextlib.suppress(OSError):          # the new read replaces it all the same
        (run.bridge_dir / FIRST_LIVE_FILE).unlink()


def first_read_again(settings: config.Settings, cmd: list, run: Run) -> None:
    """Start a run's first read anew once the one before was ended (end_first_read). Raises
    RunError, TimegrapherError or OSError when it cannot start, and nothing listens then."""
    station = station_for(settings, run.station)
    if station is None:
        raise RunError(f"This bench has no station {run.station!r} now.", "no_station")
    _first_read(run, cmd, station)
    refused = _first_save(run)
    if refused is not None:
        end(run)
        raise RunError(f"The run's state could not be written ({refused}).", _refused_code(refused))


def begin_recording(settings: config.Settings, cmd: list, run: Run) -> int:
    """Once a run's first read has ended (0.9.0): start its recorder at the beat rate
    the read found (`--bph`), which Timegrapher then holds for the whole run, and
    return that rate. Raises RunError when the read found none (`no_rate`, nothing is
    recorded), when Timegrapher printed no document for it (`timegrapher_failed`, or since
    0.9.7 `microphone_missing` when Timegrapher no longer lists the station's microphone),
    or when the recorder's state could not be written (the recorder is then ended);
    ListenAgain when it is to listen once more before anything is held (1.1.0: settled); and
    NotYet when the read's document is there but cannot be read this instant, or while its sound
    is read again (1.1.0: _surest), or another microphone was opened a moment ago (1.1.0: opens_in)."""
    station = station_for(settings, run.station)
    try:
        document = _first_document(run)
    except RunError as exc:
        if (exc.code == "timegrapher_failed" and not run.audio_file and station is not None
                and timegrapher.microphone_missing(cmd, station.get("device") or "")):
            name = station.get("name") or run.station
            raise RunError(f"Timegrapher does not see {name}'s microphone on this computer, so "
                           "the first read heard nothing.", "microphone_missing") from None
        raise
    document, sure = _surest(cmd, run, document)              # 1.1.0
    if opens_in():                           # from here on everything is done once, and what comes opens it
        raise NotYet("another microphone was opened a moment ago")
    run.first_clipped = clipped_share_of_take(document)       # 0.9.9: kept with the state below
    if run.first_clipped is not None:
        log.warning("run %s: its first read's sound clipped on %.0f%% of beats", run.id,
                    100.0 * run.first_clipped)
    rate = settled(document, run.heard, sure)
    if station is None:
        raise RunError(f"This bench has no station {run.station!r} now.", "no_station")
    args = ["record", str(run.folder), "--position", run.position, "--power-reserve", "--json",
            "--live", str(run.bridge_dir / LIVE_FILE)]
    args += _input(station, run.audio_file)
    args += ["--bph", str(rate)]
    if run.lift is not None:
        args += ["--lift", timegrapher.lift_words(run.lift)]
    # 0.7.0: a Timegrapher that can end a recording early when asked (1.1.0) gets
    # this run's own stop file, so staff can stop the run and keep its hours. It
    # refuses a stop file that is already there, so none is left from before.
    if timegrapher.can_stop(cmd):
        stop_path = run.bridge_dir / STOP_FILE
        stop_path.unlink(missing_ok=True)
        run.stop_file = str(stop_path)
        args += ["--stop-file", run.stop_file]
    _launch(run, cmd, args, RESULT_FILE, ERROR_FILE)
    run.phase, run.bph = RECORDING, rate
    # A recorder whose state file still says first_read would be taken, once it ends, for
    # a first read that has ended, and a second recorder started. Refused, it is ended.
    refused = _first_save(run)
    if refused is not None:
        end(run)
        raise RunError(f"The run's state could not be written ({refused}).", _refused_code(refused))
    return rate


def settled(document: dict, heard: list, sure: bool | None) -> int:
    """The beat rate a run is held at (1.1.0), from what its first read gave and whether that is sure
    (_surest), and from what the ones before it did (`heard`: a rate, or None for none; this one's is
    added). A rate that is not sure can be a wrong one, and it would be held for days. So the bench then
    listens again, in a take of its own, and what two listens agree on is the answer: a rate, or that
    there is none. A rate below SLOW_BPH that is not sure is none, however often it comes: few watches
    beat so slowly, and a faster one with noises about it, or with one side hardly heard, is read as such
    a one every time. So is any rate where the sound left open whether a faster one is the watch's (`sure`
    is None): that can come at every listen as well. Raises ListenAgain, or RunError `no_rate` where two
    gave none or three gave no two alike."""
    rate, odd = _rate_and_doubt(document)
    if rate is not None and not sure:
        odd = odd or f"gave {rate:,} bph"
        if sure is None or rate <= SLOW_BPH:
            odd += ", as a faster watch can in a noise or with one side hardly heard"
        if sure is None or rate < SLOW_BPH:
            rate = None
    twice = rate in heard
    heard.append(rate)
    if rate is not None and (sure or twice):
        return rate
    if twice:
        raise RunError(f"Two listens of {FIRST_READ_S} seconds gave no beat rate to hold: the last {odd}.", "no_rate")
    if len(heard) >= LISTENS_AT_MOST:
        each = ", ".join("none" if one is None else f"{one:,} bph" for one in heard)
        raise RunError(f"{len(heard)} listens of {FIRST_READ_S} seconds gave no two beat rates alike ({each}), so "
                       "there is none to hold.", "no_rate")
    raise ListenAgain(f"The {'first' if len(heard) == 1 else 'next'} {FIRST_READ_S} seconds {odd}.")


def _rate_and_doubt(document: dict) -> tuple:
    """The beat rate a read gave (None for none), and what it lacks to have measured the watch whole at
    it ("" for nothing).

    Timegrapher can name a rate for a noise, or for a watch that beats at another one. Then it gives no
    seconds a day, or more than a watch is out by, or it found far from all the beats that rate makes:
    that is no rate. A usual one so far out is one still, for a watch that needs a repair.

    And a watch heard from one side alone is measured at half its rate, with its seconds a day and twice its
    own amplitude: with none where it swings more than half a turn, as nearly every watch wound up does. One
    that swings less is measured whole so, and nothing Timegrapher gives tells it from a slow one that is
    wound up, which is taken at its word as before 1.1.0. As a test begins with the watch wound up, a smaller
    amplitude than SMALL_DEG at a slow rate is a doubt."""
    try:
        bph = first_rate(document)
    except RunError as exc:
        return None, str(exc)
    check = document["check"]
    rate = number(check.get("rate_s_per_day"))
    if rate is None:
        return None, f"gave {bph:,} bph with no rate in seconds a day"
    if _beats_found(check) < MOST_BEATS:
        return None, f"gave {bph:,} bph, but only {100 * _beats_found(check):.0f} of 100 beats that makes"
    if abs(rate) > SURE_S_PER_DAY:
        return (bph if bph >= SLOW_BPH else None,
                f"gave {bph:,} bph, {abs(rate):,.0f} seconds a day {'fast' if rate > 0 else 'slow'}")
    amplitude = number(check.get("amplitude_deg"))
    if amplitude is None:
        return bph, f"gave {bph:,} bph with no amplitude"
    if bph < SLOW_BPH and amplitude < SMALL_DEG:
        return bph, f"gave {bph:,} bph with an amplitude of only {amplitude:.0f} degrees"
    return bph, ""


def _beats_found(check: dict) -> float:
    """The share of the beats its rate makes that a read found, or 1.0 where Timegrapher does not say."""
    found, made = number(check.get("beats_found")), number(check.get("beats_expected"))
    return found / made if found is not None and made else 1.0


def _surest(cmd: list, run: Run, document: dict) -> tuple:
    """The document to take a run's beat rate from (1.1.0), and whether that rate is sure: its first
    read's own where that measured the watch whole at a rate faster than SLOW_BPH, and otherwise what
    the same sound gives read again (_read_again). That takes a few seconds, and more on a busy
    computer with several stands at it, since what made one stand's sound hard to read was heard by all
    of them. So it is done beside the loop, which goes on asking for work, and behind whatever records
    on the other stands (timegrapher.BEHIND): NotYet until it is there."""
    rate, doubt = _rate_and_doubt(document)
    if not doubt and rate > SLOW_BPH:
        return document, True
    if run.id not in _again:
        found = []
        thread = threading.Thread(target=lambda: found.append(_read_again(cmd, run, document)), daemon=True,
                                  name="read again")
        _again[run.id] = thread, found
        thread.start()
    thread, found = _again[run.id]
    if thread.is_alive():
        raise NotYet("its sound is read again")
    return found[0] if found else (document, None)


# run id -> (the thread that reads its first read's sound again, what it found), until another first
# read begins (end_first_read) or the run ends (finish).
_again = {}


def listens(run: Run) -> bool:
    """Whether a run's Timegrapher records, or (1.1.0) its first read has ended and its sound is being read
    again at this moment: both are watched alike (cli._supervise), so staff can abandon it and start another
    on its stand."""
    return running(run) or (run.id in _again and _again[run.id][0].is_alive())


def _read_again(cmd: list, run: Run, document: dict) -> tuple:
    """What the sound of a first read gives that does not settle the beat rate alone: the document to
    take the rate from, and whether that rate is sure, or None where a faster one can be the watch's. No
    microphone is opened for any of it.

    On Auto Timegrapher takes the rate from a take's first ten seconds. One loud noise in them, and
    1.2.0 read a 28,800 bph watch as 14,400 or 12,000 bph, or heard no watch, as 1.0.1 and 1.1.0 did,
    however long the take went on. So the sound is read again from its 10th second and from its 20th,
    as Timegrapher 1.1.0 and later can cut it, until one of them measured the watch whole. Where none
    did the highest rate named is the best one, as beats that were not heard make a rate too low.

    It can still be too low. A noise in each of the three places made 1.2.0 name 14,400 for a 21,600 bph
    watch, and a watch with one side far quieter is named at half its rate from wherever it is read, even
    with an amplitude: a 28,800 one that swings 150 degrees was measured at 14,400 with 299. So the sound is
    read at twice the best rate and at one and a half times it. Beats that are really there are nearly all
    found, and give the same seconds a day. But they are at a half, a third and two thirds
    of a watch's rate too, so a rate found that way is looked on from in the same way, until none faster
    is found: a 36,000 one was named 12,000, and has all the beats of 24,000. On Auto no watch was measured
    whole at a wrong rate faster than SLOW_BPH, but for 43,200 ones that swing little, and hardly any watch
    beats that fast. So such a rate is not looked into.

    At a watch's own rate 98 of 100 beats and more are found. At a faster one a real watch was not heard at
    all, or with 60 of 100 at most, and plain ticks made up with noises between them had 85. But a knock at
    just the wrong moment left 83 to 88 to a watch that is not loud, once with no seconds a day. So where
    only some are found the look is made once more, from the 20th second, and if nearly all are not found
    there either this sound tells no rate. That goes for no faster rate than FASTEST_BPH: of the beats of
    50,400 bph, which hardly any watch has, a 25,200 one showed 81 of 100 with no noise at all.

    Nor does it go for a watch that Timegrapher itself, on Auto, measured whole at SLOW_BPH or more, which is
    taken at its word as before 1.1.0. Noises left 65 to 84 of 100 beats of 36,000 bph to one that does beat
    at 18,000, as many older ones do, and far fewer beat at 36,000 and are heard from one side alone. It does
    for a slower one: 1.2.0 measured an 18,000 one whole at 12,000. And for a rate that a look found: read at
    a half or at two thirds of its rate, a watch that swings little is measured whole there too.

    What is left is sure where the watch was measured whole. On some watches Timegrapher never finds an
    amplitude: there one rate from all three places, with the same seconds a day, is as good as another
    listen, which would open the microphone once more. Not a rate below SLOW_BPH, though: that is what
    noises make of a faster watch.

    On any other it tells no rate either where one of these reads fails, or they take longer than
    AGAIN_WITHIN_S: what was still to be read could have shown a faster one. Only where no sound can be cut
    at all, as before 1.1.0, is every watch that was measured whole taken at its word."""
    folder, found, until = run.bridge_dir / AGAIN_DIR, [document], time.monotonic() + AGAIN_WITHIN_S
    sounds, unclear, shown = {}, False, False

    def read(from_s: int, bph: int | None = None) -> dict:
        name = f"from {from_s} s"
        if from_s not in sounds:
            sounds[from_s] = timegrapher.excerpt(cmd, str(document["take"]), folder / f"{name}.flac",
                                                 from_s=from_s, timeout=max(1.0, until - time.monotonic()))
        return timegrapher.record(cmd, folder / (f"{name} at {bph} bph" if bph else name), position=run.position,
                                  seconds=FIRST_READ_S, audio_file=sounds[from_s], bph=bph, lift=run.lift,
                                  quiet=True, timeout=max(1.0, until - time.monotonic()), behind=True)

    def rate(one: dict) -> int:
        return _rate_and_doubt(one)[0] or 0

    def whole(one: dict) -> bool:
        return not _rate_and_doubt(one)[1]

    def its_own(one: dict) -> bool:
        """Timegrapher named this rate, no slow one, and measured the watch whole at it: no look found it."""
        return not shown and whole(one) and rate(one) >= SLOW_BPH

    def the_same(*ones) -> bool:
        """They give the same seconds a day, as the same beats do, and no more than a watch is out by."""
        out_by = [number(one["check"].get("rate_s_per_day")) for one in ones]
        return (None not in out_by and max(map(abs, out_by)) <= SURE_S_PER_DAY
                and max(out_by) - min(out_by) <= SAME_S_PER_DAY)

    def best() -> dict:
        return max(found, key=lambda one: (whole(one), rate(one)))

    def beats_of(faster: int, look: dict, one: dict) -> float:
        """The share of the beats of this rate that a look for them found, or 0.0 where it heard no watch
        at this rate, or one with other seconds a day than the one it was looked for from."""
        check = look["check"]
        heard = check.get("watch_heard") is True and number(check.get("bph")) == faster
        the_watchs = heard and (number(check.get("rate_s_per_day")) is None or the_same(look, one))
        return _beats_found(check) if the_watchs else 0.0

    def faster_than(one: dict) -> dict | None:
        """The look that found nearly all the beats of twice this one's rate, or of one and a half times it.
        Where it found only some of them this sound is `unclear`, until a look finds nearly all."""
        nonlocal unclear
        for faster in (2 * rate(one), 3 * rate(one) // 2):
            if faster >= HUM_BPH:                                 # the most Timegrapher takes, and never held
                continue
            for from_s in AGAIN_FROM_S:
                look = read(from_s, faster)
                there = beats_of(faster, look, one)
                if there >= NEARLY_ALL and the_same(look, one):
                    log.info("run %s: its sound has the beats of %s bph, not only of %s", run.id, f"{faster:,}",
                             f"{rate(one):,}")
                    unclear = False
                    return look
                if there < SOME_BEATS or faster > FASTEST_BPH:
                    break
                log.info("run %s: its sound has %.0f of 100 beats of %s bph from its second %d on", run.id,
                         100 * there, f"{faster:,}", from_s)
                unclear = True
        return None

    log.info("run %s: its first read %s; its sound is read again", run.id,
             _rate_and_doubt(document)[1] or f"gave {rate(document):,} bph, which a faster watch can be read as")
    try:
        timegrapher.clear(folder)
        for from_s in AGAIN_FROM_S:
            if not whole(found[-1]):
                found.append(read(from_s))
        named = rate(best())
        if not (named and the_same(best())):
            return best(), False
        if whole(best()) and named > SLOW_BPH:
            return best(), True
        faster = faster_than(best())
        shown = faster is not None
        while faster:
            found = [faster]                                      # it stands, whatever was named before it
            faster = faster_than(faster)
        if unclear and not its_own(best()):
            return best(), None
        if shown:
            return best(), True
        alike = named >= SLOW_BPH and [rate(one) for one in found] == [named] * 3 and the_same(*found)
        if alike:
            log.info("run %s: its sound gives %s bph from all three places", run.id, f"{named:,}")
        return best(), alike or whole(best())
    except (timegrapher.TimegrapherError, LookupError, OSError, TypeError) as exc:
        log.info("run %s: its sound could not be read again%s (%s)", run.id,
                 " to the end" if sounds else ", as with a Timegrapher before 1.1.0",
                 getattr(exc, "code", type(exc).__name__))
        return best(), its_own(best()) or (None if sounds else whole(best()))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def first_rate(document) -> int:
    """The beat rate a run's first read found (0.9.0), from Timegrapher's own check of
    the take, on Auto. Only where it heard a regular beat (`watch_heard`, its timing
    scatter under 2% of a beat), as a whole number of beats an hour the server keeps,
    and never 72,000: a timing microphone's own 1 kHz USB line reads as a 72,000 beat
    with no watch on the stand (Timegrapher #2112, where the stand's noise alone gave
    72,000), and a rate held wrong spoils the whole run. Raises RunError `no_rate`, which says
    what the read did instead."""
    check = document.get("check") if isinstance(document, dict) else None
    if not isinstance(check, dict) or check.get("watch_heard") is not True:
        raise RunError("heard no regular beat", "no_rate")
    bph = number(check.get("bph"))
    if bph is None or not bph.is_integer() or not MIN_BPH <= bph <= MAX_BPH:
        raise RunError("gave no beat rate", "no_rate")
    if int(bph) == HUM_BPH:
        raise RunError("heard only 72,000 bph, which is what a timing microphone's own hum reads as with "
                       "no watch on the stand", "no_rate")
    return int(bph)


def _first_document(run: Run) -> dict:
    """What Timegrapher printed for a run's first read. Raises RunError when it printed
    none (it stopped with an error, or was ended), and NotYet when the file is there
    but cannot be read this instant, as for a result (RESULT_PATIENCE_S)."""
    try:
        raw = (run.bridge_dir / FIRST_FILE).read_bytes()
    except FileNotFoundError:
        raise RunError("Timegrapher printed nothing for the first read.", "timegrapher_failed") from None
    except OSError as exc:
        since = _unread.setdefault(run.id, time.time())
        if time.time() - since >= RESULT_PATIENCE_S:
            raise RunError("Timegrapher's first read could not be read.", "timegrapher_failed") from None
        if run.id not in _unread_said:
            _unread_said.add(run.id)
            log.warning("run %s: its first read could not be read (%s); it is tried again",
                        run.id, type(exc).__name__)
        raise NotYet(str(exc)) from None
    _unread.pop(run.id, None)
    _unread_said.discard(run.id)
    try:
        document = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise RunError(f"Timegrapher printed no document for the first read (its message is in "
                       f"{FIRST_ERROR_FILE}).", "timegrapher_failed") from None
    if not isinstance(document, dict):
        raise RunError("Timegrapher printed something unexpected for the first read.", "timegrapher_failed")
    return document


def _input(station: dict, audio_file: str) -> list:
    """Where Timegrapher listens: a recording played back, else the station's microphone
    (none named: the default input, which Timegrapher picks)."""
    if audio_file:
        return ["--file", audio_file]
    return ["--device", station["device"]] if station.get("device") else []


def _launch(run: Run, cmd: list, args: list, out_name: str, err_name: str) -> None:
    """Start a run's Timegrapher process (its first read, or its recorder) as its own
    process, its output in the run's files, and keep its id and when it was made."""
    if not run.audio_file:
        engine.opens()
    with open(run.bridge_dir / out_name, "wb") as out, open(run.bridge_dir / err_name, "wb") as err:
        child = _spawn([*cmd, *args], out, err)
    _children[run.id] = child
    _broken_off.discard(run.id)
    run.pid = child.pid
    run.created = process_created(child.pid)


def _first_save(run: Run):
    """Save a run's state just after its process started, and return None, or what
    refused it. Another program may hold the new file for an instant (a virus
    scanner): the save is tried three times (0.8.5)."""
    refused = None
    for attempt in range(3):
        try:
            save(run)
            return None
        except OSError as exc:
            refused = exc
            if attempt < 2:
                time.sleep(SAVE_RETRY_S)
    return refused


def _remove_folder(path: Path) -> None:
    """Remove a folder, tried three times too (1.1.0): what a program that was just ended wrote in it
    can be held for an instant more. One that stays is left."""
    for attempt in range(3):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        if attempt < 2:
            time.sleep(SAVE_RETRY_S)


def _remove(path: Path) -> None:
    """Remove a file, tried three times as a save is: another program may hold it for an instant.
    Raises OSError when it stays."""
    for attempt in range(3):
        try:
            return path.unlink(missing_ok=True)
        except OSError:
            if attempt == 2:
                raise
            time.sleep(SAVE_RETRY_S)


def _refused_code(exc) -> str:
    """disk_full only when the disk IS full."""
    return "disk_full" if getattr(exc, "errno", None) == errno.ENOSPC else "failed"


def _spawn(argv: list, out, err):
    """Start the recorder as its own process, so it outlives the bridge: on Windows
    detached from the bridge's console and, where allowed, from a job it runs in."""
    options = {"stdout": out, "stderr": err, "stdin": subprocess.DEVNULL, "shell": False}
    if sys.platform != "win32":
        return subprocess.Popen(argv, start_new_session=True, **options)
    try:
        return subprocess.Popen(argv, creationflags=_DETACHED | _BREAKAWAY, **options)
    except OSError:
        return subprocess.Popen(argv, creationflags=_DETACHED, **options)


# ─────────────────────────── While it runs, and after ───────────────────────────

def summary(run: Run, *, own_trend: bool = True, settling: bool = False) -> dict | None:
    """The run's summary right now, from Timegrapher's live file (live.py): the
    latest reading and, since 0.8.0, the run's own trend (trend.py) in place of
    Timegrapher's list, which keeps only the last few minutes in full: the last
    hour in quarter minutes (`trend`) and the whole run in quarter hours (`whole`),
    with the seconds one point of each stands for.

    The run's own trend is folded and kept every time, so it is whole whenever it
    is wanted. It is SENT only with own_trend (0.8.1: the server said it draws
    it). A back office from before that draws `trend` as the whole run from its
    start, so it is sent Timegrapher's own list, as every bridge before 0.8.0
    sent it, and its chart stays as it was.

    The trend is a view, and the run goes on whatever happens to it. A file that
    is there but cannot be read this instant is left as it is (0.8.2: it was
    taken for no trend at all, made again from Timegrapher's last minutes and
    saved over the good one); and a trend that could not be folded or could not
    be KEPT is not sent: Timegrapher's own list goes, as before 0.8.0. Each of
    those is said once in the log (0.8.3), and so is a trend that had to start
    again: the page then draws the older chart, and nothing said why.

    While the first read listens (0.9.0) it is that read's latest reading, so the
    card shows the watch heard and its rate from the start; never `done` (the
    server takes that for the recorder's end, and the run would move to checking)
    and with no trend: the run's own trend starts with the recording.

    Since 0.9.9 every summary of the recording also says the share of the first read's beats
    that clipped, where any worth noting did, beside the latest reading's own. A test that
    started over (start_over, 1.1.0) says None where none did, and while its new first read
    listens: it may have said a share of the one it had before. While the first read's
    microphone is being set (`settling`, 1.0.0: gain.Setting) the read's own share is left out:
    it is being seen to, so nobody else need."""
    if run.first_reading:
        out = live.summary_from_timegrapher(live.read_document(run.bridge_dir / FIRST_LIVE_FILE))
        if out is not None:
            out.update(done=False, trend=[])
            if settling:
                out.pop("clipped_fraction", None)
            if run.broke_off:
                out["first_read_clipped_fraction"] = None
        return out
    document = live.read_document(run.bridge_dir / LIVE_FILE)
    out = live.summary_from_timegrapher(document)
    if out is None:
        return None
    if run.first_clipped is not None or run.broke_off:
        out["first_read_clipped_fraction"] = run.first_clipped
    with _trend_lock:
        try:
            state = _folded(run, document)
        except trend.Unreadable:
            _trend_word(run, "its own trend could not be read this round; Timegrapher's list was sent")
            return out
        except (ArithmeticError, LookupError, TypeError, ValueError) as exc:
            _trend_word(run, f"its own trend could not be worked out ({type(exc).__name__}); "
                             "Timegrapher's list was sent")
            return out
        if not trend.save(run.bridge_dir, state):
            _trend_word(run, "its own trend could not be kept; Timegrapher's list was sent")
            return out
        _saved_key[run.id] = state["key"]
        _trend_word(run, "")
        if own_trend:
            out.update({"trend": trend.recent(state), "whole": trend.whole(state),
                        "trend_step_s": trend.STEP_S, "whole_step_s": trend.WHOLE_STEP_S})
    return out


# ─── The run's own trend, read every half second (0.9.1) ───
# Timegrapher after 1.1.0 keeps in its live file only the newest reading for sure (the
# trend is the whole take in at most 300 points, the first reading of each step, the step
# doubling as the take grows), so the file is read about every half second by a thread of
# its own (Sampler) and each reading is folded in as it comes; each summary folds it too.
# The trend is held in memory between reads and saved when a quarter minute closes and with
# each summary. One lock keeps the thread's reads and the round's in turn.
_trend_lock = threading.Lock()
_trends = {}           # run id -> (its trend folder, its own trend as last folded)
_saved_key = {}        # run id -> the quarter minute being filled when its trend was last saved
_sampled = {}          # run id -> Run: the tests recording now, as the last round found them
_sample_said = {}      # run id -> what the log last said of reading its trend between summaries


def _folded(run: Run, document) -> dict:
    """The run's own trend with `document` folded in (0.9.1: held in memory between
    reads, read from its file only when this process holds none for the run). Folded
    into a copy, so a fold that raises leaves the trend as it was. Call it holding
    _trend_lock. Raises trend.Unreadable when the file is there and cannot be read."""
    held = _trends.get(run.id)
    if held is None or held[0] != run.bridge_dir:
        loaded, came = trend.read(run.bridge_dir)
        if came == "damaged":
            log.warning("run %s: its trend file could not be used; the trend starts again from here", run.id)
        elif came == "older":
            log.info("run %s: its trend file was an older bridge's; its last hour is kept and its "
                     "quarter hours are made again", run.id)
        _saved_key.pop(run.id, None)              # so the next fold saves it, whatever its quarter minute
        _trends[run.id] = held = (run.bridge_dir, loaded)
    state = copy.deepcopy(held[1])
    trend.fold(state, document)
    _trends[run.id] = (run.bridge_dir, state)
    return state


def sample_these(found) -> None:
    """The tests recording now, as a round found them: the ones Sampler reads (0.9.1).
    A test at its first read is not one: its own trend starts with the recording."""
    with _trend_lock:
        _sampled.clear()
        _sampled.update({run.id: run for run in found if not run.first_reading})


def _forget_trend(run_id: str) -> None:
    """A run that ended on this computer: read no more, and its trend not held in memory."""
    with _trend_lock:
        for kept in (_sampled, _trends, _saved_key, _sample_said):
            kept.pop(run_id, None)


def sample(run: Run) -> bool:
    """Fold what the run's live file holds now into the run's own trend (0.9.1), and
    save the trend when a quarter minute has closed since it was last saved. Says
    whether it folded. A run Sampler no longer reads (it ended in the meantime) is
    left alone, so its trend is never made again after the run was let go of."""
    document = live.read_document(run.bridge_dir / LIVE_FILE)
    if not isinstance(document, dict):
        return False                     # not there yet, or being replaced: the next read
    with _trend_lock:
        if run.id not in _sampled:
            return False
        try:
            state = _folded(run, document)
        except trend.Unreadable:
            return False                 # another program has the file this instant
        except (ArithmeticError, LookupError, TypeError, ValueError) as exc:
            _sample_word(run, f"its live file could not be folded into its trend ({type(exc).__name__})")
            return False
        _sample_word(run, "")
        if state["key"] != _saved_key.get(run.id, -1) and trend.save(run.bridge_dir, state):
            _saved_key[run.id] = state["key"]
    return True


def sample_all() -> int:
    """Read every test recording now, once (Sampler's turn): how many were folded.
    Never raises, so one test's trouble never stops the reading of the others."""
    with _trend_lock:
        found = list(_sampled.values())
    folded = 0
    for run in found:
        try:
            folded += sample(run)
        except Exception as exc:                     # noqa: BLE001 - the thread must go on
            _sample_word(run, f"its trend could not be read ({type(exc).__name__})")
    return folded


def _sample_word(run: Run, word: str) -> None:
    """Say in the log once what became of reading a run's trend between its summaries."""
    if _sample_said.get(run.id, "") == word:
        return
    _sample_said[run.id] = word
    if word:
        log.warning("run %s: %s; it is read again in a moment", run.id, word)
    else:
        log.info("run %s: its trend is read again", run.id)


class Sampler:
    """The thread that reads each recording test's live file every SAMPLE_EVERY_S
    (0.9.1), between the rounds that send the summaries. `run` starts it and stops it.
    It only reads the live files and writes the runs' own trend files: it never asks
    the server anything, starts or ends nothing, and a round that is held up (an 80
    second check, a server that cannot be reached) does not hold it up."""

    def __init__(self, every: float = SAMPLE_EVERY_S):
        self.every = every
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="bench-bridge-trend", daemon=True)

    def start(self) -> "Sampler":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=10)

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    def _loop(self) -> None:
        while not self._stop.wait(self.every):
            sample_all()


_trend_said = {}       # run id -> what the log last said of its trend ("": all is well)


def _trend_word(run: Run, word: str) -> None:
    """Say in the log what became of a run's own trend, once per change."""
    if _trend_said.get(run.id, "") == word:
        return
    _trend_said[run.id] = word
    if word:
        log.warning("run %s: %s", run.id, word)
    else:
        log.info("run %s: its own trend is kept again", run.id)


def _caveat_codes(value) -> list:
    """An hour's conditions as the codes the server takes (0.9.1: a code it would refuse,
    and with it the whole result, is left out)."""
    codes = []
    for item in value if isinstance(value, list) else []:
        code = item.get("code") if isinstance(item, dict) else item
        if isinstance(code, str) and _CAVEAT_RE.fullmatch(code) and code not in codes:
            codes.append(code)
    return codes[:20]


def _within(value, bounds: tuple):
    """A figure the server keeps, or None (0.9.1): left out, never moved to the bound."""
    figure = number(value)
    return figure if figure is not None and bounds[0] <= figure <= bounds[1] else None


def _hour(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    hour = raw.get("hour")
    if isinstance(hour, bool) or not isinstance(hour, int) or not 0 <= hour < MAX_HOURS:
        return None
    source = raw.get("beat_error_source")
    out = {"hour": hour}
    for name in ("span_s", "rate_s_per_day", "amplitude_deg", "beat_error_ms"):
        out[name] = _within(raw.get(name), _HOUR_BOUNDS[name])
    out["beat_error_source"] = source if source in ("unlock", "drop") else None
    out["read_s"] = _within(raw.get("read_s"), _HOUR_BOUNDS["read_s"])
    out["caveats"] = _caveat_codes(raw.get("caveats"))
    clipped = clipped_share(raw.get("caveats"))      # 0.9.9: only where the hour has one
    if clipped is not None:
        out["clipped_fraction"] = clipped
    return out


def _in_order(hours: list) -> list:
    """Each hour once, in order, as the server takes them (0.9.1): the first of one given twice."""
    seen = {}
    for hour in hours:
        seen.setdefault(hour["hour"], hour)
    return [seen[number] for number in sorted(seen)]


def _left_out(reserve: dict, document, posted: dict) -> int:
    """How many figures Timegrapher gave that the result leaves out (0.9.1), for the log."""
    count = 0
    for name in ("first_beat_s", "last_beat_s", "run_s"):
        count += number(reserve.get(name)) is not None and posted[name] is None
    for raw in reserve.get("hours") or []:
        hour = _hour(raw)
        if hour is not None:
            count += sum(number(raw.get(name)) is not None and hour[name] is None for name in _HOUR_BOUNDS)
    count += number(_dig(document, "input", "settings", "lift_deg")) is not None and posted["lift_deg"] is None
    return count


_left_out_said = set()  # run ids whose result's left-out figures the log has named


def result(run: Run) -> dict:
    """The finished run to post: Timegrapher's power-reserve/1 document from what
    the recorder printed, with the lift angle it used and its version. Raises
    NoResult when the recorder left none: it was ended early, or its document is
    cut short or not the one expected.

    Raises NotYet when the document is there and cannot be read this instant
    (0.8.3). Any trouble reading it was taken for no document, so one moment of
    another program holding the file told the shop that a finished run of days
    had ended without a result, for good. It is read again on later rounds, for
    RESULT_PATIENCE_S; only then is it given up."""
    try:
        raw = (run.bridge_dir / RESULT_FILE).read_bytes()
    except FileNotFoundError:
        raise NoResult("the recorder printed no document") from None
    except OSError as exc:
        since = _unread.setdefault(run.id, time.time())
        if time.time() - since >= RESULT_PATIENCE_S:
            raise NoResult("the recorder's document could not be read") from None
        if run.id not in _unread_said:
            _unread_said.add(run.id)
            log.warning("run %s: its result could not be read (%s); it is tried again",
                        run.id, type(exc).__name__)
        raise NotYet(str(exc)) from None
    _unread.pop(run.id, None)
    _unread_said.discard(run.id)
    try:
        document = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise NoResult("the recorder printed no document") from None
    reserve = document.get("power_reserve") if isinstance(document, dict) else None
    if not isinstance(reserve, dict) or reserve.get("schema") != RESULT_SCHEMA:
        raise NoResult("the recorder's document holds no power reserve run")
    if not run.audio_file:                   # 1.2.0; a recording was not timed by this computer
        hostclock.correct_hours(reserve.get("hours"))
    hours = _in_order([h for h in (_hour(raw) for raw in reserve.get("hours") or []) if h is not None])
    seconds = (0.0, RUN_MAX_S)
    pauses = [{"from_s": _within(p.get("from_s"), seconds), "to_s": _within(p.get("to_s"), seconds)}
              for p in reserve.get("pauses") or [] if isinstance(p, dict)]
    # 0.8.0: the beat rate the run was read at, as the recorder's own check says it.
    bph = number(_dig(document, "check", "bph"))
    # Every figure as the server keeps it (0.9.1): one outside that is left out, null,
    # never moved to the bound, so one hour Timegrapher read oddly never costs the shop
    # the whole test. The ending goes as Timegrapher wrote it: the server keeps any.
    posted = {
        "schema": RESULT_SCHEMA,
        "started_utc": reserve.get("started_utc"),
        "position": reserve.get("position"),
        "sound_kept": reserve.get("sound_kept") if isinstance(reserve.get("sound_kept"), bool) else None,
        "ending": reserve.get("ending"),
        "first_beat_s": _within(reserve.get("first_beat_s"), seconds),
        "last_beat_s": _within(reserve.get("last_beat_s"), seconds),
        "run_s": _within(reserve.get("run_s"), seconds),
        "pauses": [p for p in pauses if p["from_s"] is not None and p["to_s"] is not None][:MAX_PAUSES],
        "hours": hours,
        "lift_deg": _within(_dig(document, "input", "settings", "lift_deg"), _LIFT_BOUNDS),
        "lift_default": run.lift is None,
        "software": software_text(document),
        "bph": int(round(bph)) if bph is not None and 3600 <= bph <= 144000 else None,
    }
    # 0.9.9: the share of the beats that clipped over the whole run (the recorder's own check
    # covers the whole take) and in the first read, each only where there is one to say.
    for name, share in (("clipped_fraction", clipped_share_of_take(document)),
                        ("first_read_clipped_fraction", run.first_clipped)):
        if share is not None:
            posted[name] = share
    left_out = _left_out(reserve, document, posted)
    if left_out and run.id not in _left_out_said:
        _left_out_said.add(run.id)
        log.warning("run %s: %d of its figures are outside what the shop's server keeps and are "
                    "left out of the result; record.json keeps them", run.id, left_out)
    return posted


def prune(settings: config.Settings) -> None:
    """Delete the folders (with their sound) of runs whose result was posted, or
    that ended with none, more than keep_run_days ago. Only a run's own two
    folders, named in its state file and directly inside the runs folder, are
    ever touched; a run still recording never is, and (0.9.3) neither is one whose
    result the server refused: the server keeps nothing of that test, and tells the
    shop the recording stays on this computer. Before, it went 14 days later."""
    root = config.runs_dir(settings)
    days = settings.keep_run_days
    if days <= 0:
        return
    cutoff = time.time() - days * 86400
    for run in load_all(settings):
        if run.active or not run.ended_at or run.result_refused:
            continue
        try:
            ended = datetime.fromisoformat(run.ended_at).timestamp()
        except ValueError:
            continue
        if ended > cutoff:
            continue
        for folder in (Path(run.folder), run.bridge_dir):
            if folder.parent == root and folder.is_dir() and not folder.is_symlink():
                shutil.rmtree(folder, ignore_errors=True)
