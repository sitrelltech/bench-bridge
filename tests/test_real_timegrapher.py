# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""The contract test: the REAL Timegrapher, when it is on this computer.

Every other test uses a stand-in that prints documents written from
Timegrapher's published contract. This one runs the real command line, so a
change in what Timegrapher prints shows up here as a red test, not at the bench.

It needs no microphone: Timegrapher writes a synthetic recording and its
recorder reads that file (and a recording of an empty stand is quiet hiss these
tests write). It is skipped when Timegrapher is not found. Point it at the
program with TIMEGRAPHER_EXE, or put timegrapher on the PATH. From 1.2.0 the
program is Open Timegrapher; its command line is still `timegrapher`.
"""

import array
import json
import math
import os
import random
import re
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from bench_bridge import cli, config, gain, live, reading, runs, timegrapher

EXE = os.environ.get("TIMEGRAPHER_EXE") or timegrapher.find()


def _version(cmd) -> tuple:
    """(1, 1, 0) from "timegrapher 1.1.0 (6e94d23, built 2026-11-21)"."""
    words = timegrapher.version(cmd).split()
    try:
        return tuple(int(p) for p in words[1].split(".")[:3])
    except (IndexError, ValueError):
        return (0, 0, 0)


def _hiss(path: Path, seconds: int, rate: int = 48000) -> None:
    """A recording of an empty stand: quiet random hiss and no watch, 16-bit mono."""
    noise = random.Random(7)
    _write(path, (int(noise.gauss(0.0, 120.0)) for _ in range(seconds * rate)), rate)


def _write(path: Path, samples, rate: int) -> None:
    """A 16-bit mono recording of these samples, cut at full scale."""
    samples = array.array("h", (max(-32768, min(32767, round(s))) for s in samples))
    if sys.byteorder == "big":
        samples.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(samples.tobytes())


def _read(path: Path) -> tuple:
    """The samples of a 16-bit mono recording, and how many of them make a second."""
    with wave.open(str(path), "rb") as recording:
        channels, width, rate = recording.getnchannels(), recording.getsampwidth(), recording.getframerate()
        samples = array.array("h")
        samples.frombytes(recording.readframes(recording.getnframes()))
    if (channels, width) != (1, 2):
        raise ValueError(f"not 16-bit mono: {channels} channels of {width} bytes")
    if sys.byteorder == "big":
        samples.byteswap()
    return samples, rate


def _copy(source: Path, out: Path, times: float, *, until_s: float | None = None) -> None:
    """A copy of a 16-bit mono recording with every sample so many times over and cut at full
    scale, for its first `until_s` seconds or all of it. 30 times is far too loud for its
    input (0.9.9)."""
    samples, rate = _read(source)
    loud = len(samples) if until_s is None else int(until_s * rate)
    _write(out, (times * s if n < loud else s for n, s in enumerate(samples)), rate)


def _one_sided(source: Path, out: Path, bph: int, times: float) -> None:
    """A copy of a synthetic recording (at this rate, 5 seconds a day fast) with every second beat so
    many times as loud, all of it in one steady hiss: a watch with one side far quieter (1.1.0)."""
    samples, rate = _read(source)
    beat, peak = rate * 3600 / bph / (1 + 5 / 86400), max(map(abs, samples[:rate]))
    first = next(n for n, s in enumerate(samples) if abs(s) > 0.3 * peak)
    noise = random.Random(3)
    hiss = [noise.gauss(0.0, 100.0) for _ in range(3 * rate)]
    _write(out, (s * 10000 / peak * (times if (n - first + beat / 4) // beat % 2 else 1.0) + hiss[n % len(hiss)]
                 for n, s in enumerate(samples)), rate)


def _knocks(source: Path, out: Path, *at_s: float) -> None:
    """A quieter copy of a synthetic recording, with a tenth of a second 100 times louder from each of these
    seconds on: what a stand beside it sounds like while it is loaded (1.1.0)."""
    samples, rate = _read(source)
    samples = [0.3 * s for s in samples]
    for at in at_s:
        for n in range(int(at * rate), int((at + 0.1) * rate)):
            samples[n] *= 100
    _write(out, samples, rate)


def _hushed(path: Path, from_s: float, to_s: float) -> None:
    """Take the sound between these seconds out of a recording, as a noise there can hide the beats (1.1.0)."""
    samples, rate = _read(path)
    samples = list(samples)
    samples[int(from_s * rate):int(to_s * rate)] = [0] * (int(to_s * rate) - int(from_s * rate))
    _write(path, samples, rate)


def _plain_ticks(out: Path, bph: int, rate: int = 48000) -> None:
    """45 seconds of a watch at this rate, 5 seconds a day fast, whose beats are one plain tick each, so
    Timegrapher finds no amplitude on it (1.1.0)."""
    noise, beat, long = random.Random(3), rate * 3600 / bph / (1 + 5 / 86400), rate // 250
    hiss = [noise.gauss(0.0, 60.0) for _ in range(3 * rate)]
    tick = [12000 * math.exp(-5 * n / long) * math.sin(math.tau * 5000 * n / rate) for n in range(long)]
    samples = [hiss[n % len(hiss)] for n in range(45 * rate)]
    for at in range(int(45 * rate / beat) - 1):
        for n, sample in enumerate(tick, int(at * beat)):
            samples[n] += sample
    _write(out, samples, rate)


@unittest.skipUnless(EXE and Path(EXE).is_file(), "Timegrapher is not installed on this computer")
class TestTheRealProgram(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("BENCH_BRIDGE_TIMEGRAPHER_CMD", None)
        cls.cmd = timegrapher.command(EXE)
        cls._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(cls._tmp.name)
        cls.folder = root / "check"
        wav = root / "synthetic.wav"
        timegrapher.synth(cls.cmd, wav, seconds=80)
        cls.wav = wav
        cls.record_doc = timegrapher.record(cls.cmd, cls.folder, position="DU", seconds=80,
                                            audio_file=str(wav))
        cls.report = timegrapher.session(cls.cmd, cls.folder)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_it_says_which_version_it_is(self):
        self.assertIn("timegrapher", timegrapher.version(self.cmd).lower())

    def test_the_report_on_the_folder_holds_one_reading_with_the_fields_the_bridge_reads(self):
        self.assertTrue(str(self.report.get("schema", "")).startswith("timegrapher.session/"))
        readings = self.report["readings"]
        self.assertEqual(len(readings), 1)
        first = readings[0]
        measurement = first["measurement"]
        for key in ("position", "bph", "duration_s"):
            self.assertIn(key, first)
        for key in ("watch_heard", "rate_s_per_day", "amplitude_deg", "beat_error_ms",
                    "beat_error_unlock_ms", "beat_error_source", "start_s", "end_s",
                    "calibrated", "confidence", "caveats"):
            self.assertIn(key, measurement)
        self.assertIn("lift_deg", self.report)
        self.assertIn("version", self.report["software"])

    def test_the_bridge_translates_it_into_a_full_reading(self):
        out = reading.from_timegrapher(
            self.record_doc, self.report, work_order_id="o-1", watch_item_id="w-1",
            reading_key="take-contract-test", measured_at="2026-11-13T15:00:00+00:00",
            position="DU", seconds=80)
        self.assertTrue(out["watch_heard"])
        self.assertEqual((out["position"], out["seconds"]), ("DU", 80))
        for key in ("rate_s_per_day", "amplitude_deg", "amplitude_se", "beat_error_ms",
                    "bph", "lift_deg", "read_from_s", "read_to_s", "rate_corrected", "software"):
            self.assertIn(key, out)
        # 80 seconds: 20 to settle and 60 read. Timegrapher 1.0.1 gave the rate a
        # plus-or-minus from that; since 1.1.0 each plus-or-minus comes from at least
        # 30 values (its #1470), which an 80 second check does not hold, so the rate
        # has none and it stays absent: never filled in.
        self.assertGreaterEqual(out["read_to_s"] - out["read_from_s"], 50)
        if _version(self.cmd) >= (1, 1, 0):
            self.assertNotIn("rate_se", out)
        else:
            self.assertIn("rate_se", out)
        self.assertTrue(out["lift_default"])        # no lift angle was set

    def test_a_recording_that_clips_says_its_share_and_a_clean_one_nothing(self):
        # 0.9.9. The share comes from two places: a reading's own caveat, and the check of the
        # whole take, which has no caveat beside it. Of a recording too loud for its first 15
        # of 45 seconds the reading, taken from the 20th on, is clean, and a third of the
        # whole take's beats are not.
        self.assertEqual(self.record_doc["check"]["clipping"]["beat_fraction"], 0.0)
        self.assertIsNone(reading.clipped_share_of_take(self.record_doc))
        ids = dict(work_order_id="o-1", watch_item_id="w-1", reading_key="take-clipped-test",
                   measured_at="2026-12-24T15:00:00+00:00", position="DU", seconds=45)
        self.assertNotIn("clipped_fraction", reading.from_timegrapher(self.record_doc, self.report, **ids))
        root = Path(self._tmp.name)
        source = root / "first-read.wav"
        timegrapher.synth(self.cmd, source, seconds=45)
        for name, until_s, of_the_take, of_the_reading in (("all", None, 1.0, 1.0), ("a third", 15.0, 0.333, None)):
            with self.subTest(clipped=name):
                folder = root / f"clipped-{name.replace(' ', '-')}"
                wav = folder.with_suffix(".wav")
                _copy(source, wav, 30, until_s=until_s)
                document = timegrapher.record(self.cmd, folder, position="DU", seconds=45, audio_file=str(wav))
                self.assertAlmostEqual(reading.clipped_share_of_take(document), of_the_take, delta=0.02)
                self.assertEqual(runs.first_rate(document), 28800)          # its rate is found all the same
                out = reading.from_timegrapher(document, timegrapher.session(self.cmd, folder), **ids)
                self.assertTrue(out["watch_heard"])
                if of_the_reading is None:
                    self.assertNotIn("clipped_fraction", out)
                    self.assertNotIn("clipped", out["caveats"])
                else:
                    self.assertAlmostEqual(out["clipped_fraction"], of_the_reading, delta=0.02)
                    self.assertIn("clipped", out["caveats"])
                    self.assertIn("sound clipped on 100% of beats", reading.summary(out))

    def test_a_lift_angle_given_is_the_one_the_report_uses(self):
        # 0.4.0: --lift reaches Timegrapher, its report names that lift angle and drops
        # the lift_unknown condition, and the bridge's reading says it was not the default.
        folder = Path(self._tmp.name) / "lifted"
        timegrapher.record(self.cmd, folder, position="DU", seconds=40,
                           audio_file=str(self.wav), lift=53)
        report = timegrapher.session(self.cmd, folder)
        self.assertEqual(report["lift_deg"], 53.0)
        codes = [c.get("code") for c in report["readings"][0]["measurement"]["caveats"]]
        self.assertNotIn("lift_unknown", codes)
        out = reading.from_timegrapher(
            {}, report, work_order_id="o-1", watch_item_id="w-1", reading_key="take-lift-test",
            measured_at="2026-11-13T15:00:00+00:00", position="DU", seconds=40)
        self.assertEqual((out["lift_deg"], out["lift_default"]), (53.0, False))

    def test_a_take_played_at_its_real_speed_is_watched_and_can_be_stopped(self):
        # Read from Bench: while the recorder runs the bridge is called back every
        # couple of seconds, and a check staff cancelled is stopped by ending the
        # recorder. With a live file the real program plays a recording back at its
        # real speed, so this is a real 80 second take, stopped after about two.
        root = Path(self._tmp.name)
        wav = root / "real-time.wav"
        timegrapher.synth(self.cmd, wav, seconds=80)
        folder = root / "stopped"
        calls = []

        def watch():
            calls.append(time.monotonic())
            return len(calls) < 2

        saved, timegrapher.WATCH_EVERY_S = timegrapher.WATCH_EVERY_S, 1.0
        started = time.monotonic()
        try:
            with self.assertRaises(timegrapher.Stopped):
                timegrapher.record(self.cmd, folder, position="DU", seconds=80,
                                   audio_file=str(wav), real_time=True, watch=watch)
        finally:
            timegrapher.WATCH_EVERY_S = saved
        self.assertEqual(len(calls), 2)
        self.assertLess(time.monotonic() - started, 20)      # stopped, not played to the end

    def test_the_live_file_of_a_real_take_translates_into_a_strip_and_running_figures(self):
        # The live view: while the real recorder plays a 20 second recording at its
        # real speed, its live file is read about once a second, as `run` reads it.
        root = Path(self._tmp.name)
        wav = root / "live-view.wav"
        timegrapher.synth(self.cmd, wav, seconds=20)
        folder = root / "live-view"
        live_file = folder / "live.json"
        views = []

        def watch():
            view = live.read(live_file)
            if view is not None and (not views or view != views[-1]):
                views.append(view)
            return True

        saved, timegrapher.WATCH_EVERY_S = timegrapher.WATCH_EVERY_S, 1.0
        try:
            timegrapher.record(self.cmd, folder, position="DU", seconds=20, audio_file=str(wav),
                               live_file=live_file, watch=watch)
        finally:
            timegrapher.WATCH_EVERY_S = saved
        last = live.read(live_file)
        self.assertGreaterEqual(len(views), 5)                # about one a second for 20 seconds
        counts = [len(view["strip"]) for view in views]
        self.assertEqual(counts, sorted(counts))              # under 30 seconds it only grows
        self.assertGreater(last["beats_heard"], 100)          # 8 beats a second at 28,800 bph
        self.assertEqual((last["period_ms"], last["bph"]), (125.0, 28800))
        self.assertTrue(last["watch_heard"])
        for key in ("rate_s_per_day", "amplitude_deg", "beat_error_ms", "recorded_s"):
            self.assertIn(key, last)
        self.assertIn(last["beat_error_source"], ("unlock", "drop"))
        if _version(self.cmd) >= (1, 2, 0):
            # 0.9.6: the beat rate heard beside the rate, as 1.2 gives it (its #2223): the rate
            # listened at, read at that rate, unrounded.
            self.assertAlmostEqual(last["bph_measured"], 28800 * (1 + last["rate_s_per_day"] / 86400),
                                   delta=0.5)
        sides = {side for _at, _lead, side in last["strip"]}
        self.assertEqual(sides, {0, 1})                       # both beats of the escapement
        self.assertTrue(all(0 <= at <= 21 and abs(lead) < 1000 for at, lead, _side in last["strip"]))
        # The take itself is as it is without a live file: the report still reads it.
        report = timegrapher.session(self.cmd, folder)
        self.assertEqual(len(report["readings"]), 1)

    def test_a_takes_sound_is_read_while_it_records_and_the_take_starts_again(self):
        # 1.0.0. The bridge sets a stand's microphone by the sound of the take itself, read from
        # the file the real program is writing, and once it changed anything the take starts again
        # in the same folder. Here a recording played at its real speed stands for the watch, and
        # a made-up microphone has its automatic gain on. The take that was ended cannot be
        # removed, as when another program holds its file: the report is of the other alone.
        root = Path(self._tmp.name)
        source, wav, folder = root / "again.wav", root / "again-quieter.wav", root / "again"
        timegrapher.synth(self.cmd, source, seconds=30)
        _copy(source, wav, 0.3)
        asked, controls = [], {"automatic": True, "level_db": 3.0, "lowest_db": -12.0, "highest_db": 23.0,
                               "hardware": True}

        def windows(what, _, *level):
            asked.append((what, *level))
            controls["automatic"] = controls["automatic"] and what != "automatic-off"
            return dict(controls)

        setting = gain.Setting("wasapi:{made-up}", folder, 30)
        with mock.patch.object(gain, "_ask_windows", windows), mock.patch.object(cli, "say", lambda _: None), \
                mock.patch.object(timegrapher, "clear", lambda _: None):
            began = time.monotonic()
            payload = cli._measure(config.Settings(), self.cmd, folder, position="DU", seconds=30, setting=setting,
                                   audio_file=str(wav), real_time=True, live_file=folder / "live.json",
                                   work_order_id="o-1", watch_item_id="w-1", reading_key="take-again-test",
                                   measured_at="2026-11-13T15:00:00+00:00")
            took = time.monotonic() - began
        self.assertEqual(asked, [("read",), ("automatic-off",), ("read",)])
        self.assertEqual((setting.how, setting.takes, setting.clips), (gain.SET, 2, False), setting.note())
        self.assertGreaterEqual(setting.listens, 5)               # its first 15 seconds, two at a time
        self.assertLess(took, 30 + 12)
        self.assertTrue(payload["watch_heard"])
        self.assertNotIn("clipped_fraction", payload)
        # Reading the file did not stop the program packing it away.
        self.assertEqual(sorted(path.name for path in folder.glob("*/audio-001.*")), ["audio-001.flac", "audio-001.wav"])
        self.assertEqual(len(timegrapher.session(self.cmd, folder)["readings"]), 1)
        timegrapher.clear(folder)
        self.assertEqual(list(folder.iterdir()), [])

    def test_a_take_on_a_microphone_that_is_not_there_says_it_is_missing(self):
        # 0.9.7: a stand whose microphone is unplugged. Open Timegrapher 1.2.0 stops at once
        # ("no sound input matches"), opening no microphone, so this needs none. Where this
        # computer has no list of microphones to give, nobody can tell, and it stays as it was.
        gone = "wasapi:{0.0.1.00000000}.{00000000-0000-4000-8000-000000000000}"
        try:
            answered = not timegrapher.listed(gone, timegrapher.devices(self.cmd))
        except timegrapher.TimegrapherError:
            answered = False
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            with self.assertRaises(timegrapher.TimegrapherError) as raised:
                timegrapher.record(self.cmd, Path(tmp) / "gone", position="DU", seconds=20,
                                   device=gone, quiet=True)
        self.assertEqual(raised.exception.code, "microphone_missing" if answered else "timegrapher_failed")

    def test_an_empty_stand_is_no_regular_beat_and_a_first_read_of_it_gives_no_rate(self):
        # A Power Reserve Test's first read of a stand with no watch records nothing (0.9.0).
        # From 1.2.0 the check names no beat rate where no watch was heard on Auto, and counts
        # no beats (#2738); before, it named the rate it read at.
        root = Path(self._tmp.name)
        wav = root / "empty-stand.wav"
        _hiss(wav, 45)
        folder = root / "empty-stand"
        document = timegrapher.record(self.cmd, folder, position="DU", seconds=45, audio_file=str(wav))
        check = document["check"]
        self.assertIs(check["watch_heard"], False, check)
        with self.assertRaises(runs.RunError) as raised:
            runs.first_rate(document)
        self.assertEqual(raised.exception.code, "no_rate")
        if _version(self.cmd) >= (1, 2, 0):
            self.assertEqual(document["schema"], "timegrapher.record/3")
            self.assertEqual((check["bph"], check["beats_found"], check["beats_expected"]), (None, 0, None))
        out = reading.from_timegrapher(
            document, timegrapher.session(self.cmd, folder), work_order_id="o-1", watch_item_id="w-1",
            reading_key="take-empty-stand", measured_at="2026-12-06T15:00:00+00:00", position="DU",
            seconds=45)
        self.assertIs(out["watch_heard"], False)
        for key in ("rate_s_per_day", "amplitude_deg", "beat_error_ms", "beat_error_source"):
            self.assertNotIn(key, out)
        if _version(self.cmd) >= (1, 2, 0):
            self.assertNotIn("bph", out)                          # a rate guessed from noise is none

    def test_a_take_held_at_a_rate_the_watch_does_not_beat_at_names_the_rate_heard(self):
        # 0.9.6. A Power Reserve Test holds its first read's beat rate (`--bph`). A 21,600
        # watch held at 28,800: from 1.2.0 Timegrapher reads no rate at it and names the
        # rate it hears (#2338, #2656, #2843), which the bridge sends as bph_heard. Played
        # at its real speed, as a live file is kept.
        root = Path(self._tmp.name)
        wav = root / "21600.wav"
        timegrapher._run(self.cmd, ["synth", str(wav), "--duration", "25", "--bph", "21600"], timeout=300,
                         want_json=False)
        folder = root / "held-wrong"
        live_file = folder / "live.json"
        views = []

        def watch():
            view = live.read(live_file)
            if view is not None:
                views.append(view)
            return True

        folder.mkdir(parents=True, exist_ok=True)
        saved, timegrapher.WATCH_EVERY_S = timegrapher.WATCH_EVERY_S, 1.0
        try:
            document = timegrapher._run(
                self.cmd, ["record", str(folder), "--position", "DU", "--seconds", "25", "--json", "--file",
                           str(wav), "--live", str(live_file), "--bph", "28800"], timeout=300, watch=watch)
        finally:
            timegrapher.WATCH_EVERY_S = saved
        last = live.read(live_file)
        if last is not None:
            views.append(last)
        self.assertGreaterEqual(len(views), 5)
        for view in views:
            for key, value in view.items():
                if key != "strip":
                    self.assertTrue(isinstance(value, (int, float, bool)) or value in ("unlock", "drop"),
                                    (key, value))
        if _version(self.cmd) < (1, 2, 0):
            return
        named = [view for view in views if "bph_heard" in view]
        self.assertIn(21600, {view["bph_heard"] for view in named}, views)
        for view in named:
            self.assertEqual(view["bph"], 28800, view)
            self.assertNotIn("rate_s_per_day", view)
            self.assertNotIn("bph_measured", view)               # 1.2 gives none with no rate
        check = document["check"]
        self.assertEqual((check["watch_heard"], check["bph"], check["beats_found"], check["beats_expected"]),
                         (False, 28800, 0, None), check)


def _through_the_first_read(test, settings, cmd, run, summaries=None) -> int:
    """0.9.0: wait for a test's first read to end (a played-back recording runs in real
    time), keeping its summaries, then start the recorder at the rate it found."""
    from bench_bridge import runs
    deadline = time.monotonic() + 120
    while runs.running(run) and time.monotonic() < deadline:
        if summaries is not None:
            summary = runs.summary(run)
            if summary is not None:
                summaries.append(summary)
        time.sleep(1.0)
    test.assertFalse(runs.running(run), "the first read did not end")
    ends = time.monotonic() + runs.AGAIN_WITHIN_S + 30        # what else runs here goes first (timegrapher.BEHIND)
    while True:
        try:
            return runs.begin_recording(settings, cmd, run)
        except runs.NotYet:                                  # its sound is read again (1.1.0)
            test.assertLess(time.monotonic(), ends, "its sound was not read again")
            time.sleep(0.2)


@unittest.skipUnless(EXE and Path(EXE).is_file(), "Timegrapher is not installed on this computer")
class TestTheBeatRateOfARealSound(unittest.TestCase):
    """1.1.0: what the sound of a first read settles (runs._surest), read by the real program from sounds
    made here. One before 1.1.0 cannot cut a sound, so there the first read is all there is."""

    def setUp(self):
        os.environ.pop("BENCH_BRIDGE_TIMEGRAPHER_CMD", None)
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root, self.cmd = Path(folder.name), timegrapher.command(EXE)
        self.cuts = _version(self.cmd) >= (1, 1, 0)

    def synthetic(self, bph: int, *more: str) -> Path:
        out = self.root / "synthetic.wav"
        timegrapher._run(self.cmd, ["synth", str(out), "--duration", "45", "--bph", str(bph), *more],
                         timeout=120, want_json=False)
        return out

    def settles(self, sound: Path) -> tuple:
        """The rate its first read names and what that lacks, and the same of what settles in the end and
        whether it is sure."""
        folder = tempfile.mkdtemp(dir=self.root)
        run = runs.Run(id=folder, reading_key="run-" + "e" * 32, station="stand-1", position="DU",
                       folder=str(Path(folder) / "run"), started_at="2026-12-25T08:00:00+00:00", lift=52.0)
        run.bridge_dir.mkdir(parents=True)
        first = timegrapher.record(self.cmd, run.bridge_dir / runs.FIRST_READ_DIR, position="DU", seconds=45,
                                   audio_file=str(sound), lift=52.0)
        self.addCleanup(runs._again.pop, run.id, None)
        ends = time.monotonic() + runs.AGAIN_WITHIN_S + 30    # what else runs here goes first (timegrapher.BEHIND)
        while True:
            try:
                best, sure = runs._surest(self.cmd, run, first)
                break
            except runs.NotYet:
                self.assertLess(time.monotonic(), ends, "its sound was not read again")
                time.sleep(0.05)
        self.assertFalse((run.bridge_dir / runs.AGAIN_DIR).exists())
        return runs._rate_and_doubt(first), runs._rate_and_doubt(best), sure

    def test_a_watch_with_one_side_a_quarter_as_loud(self):
        _one_sided(self.synthetic(28800, "--snr", "80"), self.root / "sided.wav", 28800, 0.25)
        named = 14400, "gave 14,400 bph with no amplitude"
        self.assertEqual(self.settles(self.root / "sided.wav"),
                         (named, (28800, ""), True) if self.cuts else (named, named, False))

    def test_the_same_with_some_of_its_beats_hidden(self):
        # Where those of the sound from its 10th second are counted: 122 of 140. From its 20th all are there.
        _one_sided(self.synthetic(28800, "--snr", "80"), self.root / "sided.wav", 28800, 0.25)
        _hushed(self.root / "sided.wav", 28.0, 30.3)
        named = 14400, "gave 14,400 bph with no amplitude"
        with self.assertLogs("bench_bridge", "INFO") as said:
            self.assertEqual(self.settles(self.root / "sided.wav"),
                             (named, (28800, ""), True) if self.cuts else (named, named, False))
        some = re.findall(r"its sound has \d\d of 100 beats of 28,800 bph from its second (\d+) on", str(said.output))
        self.assertEqual(some, ["10"] if self.cuts else [], said.output)

    def test_a_watch_with_one_side_a_tenth_as_loud(self):
        # No read finds those beats, so nothing tells it from a slow one, and it is held at no rate.
        _one_sided(self.synthetic(28800, "--snr", "80"), self.root / "sided.wav", 28800, 0.1)
        named = 14400, "gave 14,400 bph with no amplitude"
        self.assertEqual(self.settles(self.root / "sided.wav"), (named, named, False))

    def test_a_watch_measured_whole_at_half_its_rate(self):
        # With one side half as loud, and an amplitude of 134 degrees at that. 1.0.1 finds none.
        _one_sided(self.synthetic(36000), self.root / "sided.wav", 36000, 0.5)
        named = 18000, "gave 18,000 bph with no amplitude"
        self.assertEqual(self.settles(self.root / "sided.wav"),
                         ((18000, ""), (36000, ""), True) if self.cuts else (named, named, False))

    def test_a_watch_that_is_that_slow(self):
        self.assertEqual(self.settles(self.synthetic(18000)), ((18000, ""), (18000, ""), True))

    def test_one_that_is_with_noises_about_it(self):
        # They leave it two thirds of the beats of 36,000 bph, from the 10th second and from the 20th.
        _knocks(self.synthetic(18000), self.root / "knocks.wav", 24.5, 35.5)
        with self.assertLogs("bench_bridge", "INFO") as said:
            self.assertEqual(self.settles(self.root / "knocks.wav"), ((18000, ""), (18000, ""), True))
        some = re.findall(r"its sound has 6\d of 100 beats of 36,000 bph from its second (\d+) on", str(said.output))
        self.assertEqual(some, ["10", "20"] if self.cuts else [], said.output)

    def test_watches_with_no_amplitude(self):
        for bph, sure in ((25200, self.cuts), (14400, False)):        # a slow one is listened to again
            with self.subTest(bph=bph):
                _plain_ticks(self.root / "plain.wav", bph)
                named = bph, f"gave {bph:,} bph with no amplitude"
                self.assertEqual(self.settles(self.root / "plain.wav"), (named, named, sure))

    def test_a_noise_in_each_of_the_three_places(self):
        # 1.2.0 then names 14,400 bph for this watch from all three of them, at its own seconds a day. 1.1.0
        # hears no watch, and listens again.
        _knocks(self.synthetic(21600), self.root / "knocks.wav", 1, 11, 21)
        named, held, sure = self.settles(self.root / "knocks.wav")
        self.assertTrue(held[0] == 21600 or not sure, (named, held))
        if _version(self.cmd) == (1, 2, 0):
            self.assertEqual((named[0], held, sure), (14400, (21600, ""), True))

    def test_a_fast_watch_named_at_a_third_of_its_rate(self):
        # The same as each ten seconds begin, on a 36,000 bph one: 1.2.0 names 12,000 bph from all three places,
        # and has all the beats of 24,000 bph too. 1.0.1 and 1.1.0 hear no watch, and listen again.
        _knocks(self.synthetic(36000), self.root / "thirds.wav", 0, 10, 20)
        named, held, sure = self.settles(self.root / "thirds.wav")
        self.assertTrue(held[0] == 36000 or not sure, (named, held))
        if _version(self.cmd) == (1, 2, 0):
            self.assertEqual((named[0], held, sure), (12000, (36000, ""), True))


@unittest.skipUnless(EXE and Path(EXE).is_file(), "Timegrapher is not installed on this computer")
class TestARealPowerReserveTest(unittest.TestCase):
    """A Power Reserve Test (0.5.0) through the real recorder: started detached by
    runs.start, watched until it ends, its live file read as a summary and its
    power-reserve/1 document translated. A 40 second recording played back in
    real time ends while the "watch" still runs, so Timegrapher says by_hand.
    Since 0.9.0 the test's first read plays the same recording first, and the
    recorder is then given the rate that read found."""

    def setUp(self):
        # runs.start notes the runs folder in the bridge's settings folder (0.8.7). A test
        # never writes into this computer's own: both of the bridge's folders are its own.
        from unittest import mock
        folders = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folders.cleanup)
        own = mock.patch.dict(os.environ, {"BENCH_BRIDGE_HOME": str(Path(folders.name) / "home"),
                                           "BENCH_BRIDGE_DATA": str(Path(folders.name) / "data")})
        own.start()
        self.addCleanup(own.stop)

    def test_a_played_back_run_ends_by_hand_and_translates_into_a_result(self):
        from bench_bridge import config, runs
        os.environ.pop("BENCH_BRIDGE_TIMEGRAPHER_CMD", None)
        cmd = timegrapher.command(EXE)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            wav = root / "synthetic.wav"
            timegrapher.synth(cmd, wav, seconds=40)
            settings = config.Settings(server="https://example.invalid", runs_dir=str(root / "runs"))
            request = {"id": "55555555-5555-4555-8555-555555555555", "reading_key": "run-" + "e" * 32,
                       "position": "CU", "station": "stand-1", "lift": 53.0, "label": "TST-3001_w1"}
            run = runs.start(settings, cmd, request, audio_file=str(wav))
            first = []
            self.assertEqual(_through_the_first_read(self, settings, cmd, run, first), 28800)
            # While the first read listened: its own figures, never done, no trend.
            self.assertTrue(first)
            self.assertTrue(all(s["done"] is False and s["trend"] == [] for s in first), first)
            self.assertTrue(any("amplitude_deg" in s for s in first), first)
            summaries, deadline = [], time.monotonic() + 120
            while runs.running(run) and time.monotonic() < deadline:
                summary = runs.summary(run)
                if summary is not None:
                    summaries.append(summary)
                time.sleep(1.0)
            self.assertFalse(runs.running(run), "the recorder did not end")
            result = runs.result(run)
            # The recorder was given the rate (Timegrapher's own settings say so).
            printed = json.loads((run.bridge_dir / runs.RESULT_FILE).read_text(encoding="utf-8"))
            self.assertEqual(printed["input"]["settings"]["bph"], 28800)
        self.assertEqual((result["schema"], result["position"], result["ending"]),
                         ("power-reserve/1", "CU", "by_hand"))
        self.assertEqual((result["lift_deg"], result["lift_default"]), (53.0, False))
        self.assertTrue(30 <= result["run_s"] <= 41, result["run_s"])
        self.assertEqual(len(result["hours"]), 1)
        hour = result["hours"][0]
        self.assertEqual(hour["beat_error_source"], "unlock")
        self.assertTrue(250 <= hour["amplitude_deg"] <= 300, hour)
        self.assertTrue(summaries)
        self.assertTrue(summaries[-1]["trend"])
        self.assertIn("amplitude_deg", summaries[-1])
        # 0.8.0: the beat rate the run was read at, from the real record document's own
        # check, and the same the live reading named while it ran.
        self.assertEqual(result["bph"], 28800)
        self.assertEqual(result["bph"], summaries[-1].get("bph"))
        # 0.8.2: the run's own trend of a real take: whole quarter minutes, each from at
        # least five of Timegrapher's readings, at the middle of its stretch.
        self.assertEqual(summaries[-1]["trend_step_s"], 15.0)
        self.assertTrue(all(point[0] % 15.0 == 7.5 for point in summaries[-1]["trend"]), summaries[-1]["trend"])

    def test_a_loud_noise_as_a_first_read_begins_does_not_give_the_run_its_beat_rate(self):
        # 1.1.0: a knock in a take's first half second, and the real program names a rate the watch does not
        # beat at (1.2.0: 14,400 bph, no amplitude) or hears no watch (before it). The same sound without its
        # start settles it. A Timegrapher that cannot cut a sound (before 1.1.0) listens again.
        os.environ.pop("BENCH_BRIDGE_TIMEGRAPHER_CMD", None)
        cmd = timegrapher.command(EXE)
        cuts = _version(cmd) >= (1, 1, 0)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            timegrapher.synth(cmd, root / "synthetic.wav", seconds=45 if cuts else 30)
            _copy(root / "synthetic.wav", root / "quiet.wav", 0.3)
            _copy(root / "quiet.wav", root / "knock.wav", 100, until_s=0.5)
            settings = config.Settings(server="https://example.invalid", runs_dir=str(root / "runs"))
            request = {"id": "88888888-8888-4888-8888-888888888888", "reading_key": "run-" + "d" * 32,
                       "position": "DU", "station": "stand-1", "lift": 53.0, "label": "TST-3004_w1"}
            run = runs.start(settings, cmd, request, audio_file=str(root / "knock.wav"))
            if not cuts:
                with self.assertRaises(runs.ListenAgain) as why:
                    _through_the_first_read(self, settings, cmd, run)
                self.assertEqual((str(why.exception), run.heard),
                                 ("The first 45 seconds heard no regular beat.", [None]))
                run.audio_file = str(root / "quiet.wav")
                runs.end_first_read(run)
                runs.first_read_again(settings, cmd, run)
            try:
                self.assertEqual(_through_the_first_read(self, settings, cmd, run), 28800)
            finally:
                runs.end(run)
            self.assertEqual((run.heard, run.bph), ([28800] if cuts else [None, 28800], 28800))

    def test_a_run_that_clips_says_so_from_its_first_read_to_its_result(self):
        # 0.9.9: the live file, the hour and the recorder's check of the whole run, each as the
        # real program writes it, from a recording too loud throughout.
        from bench_bridge import config, runs
        os.environ.pop("BENCH_BRIDGE_TIMEGRAPHER_CMD", None)
        cmd = timegrapher.command(EXE)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            timegrapher.synth(cmd, root / "synthetic.wav", seconds=40)
            wav = root / "clipped.wav"
            _copy(root / "synthetic.wav", wav, 30)
            settings = config.Settings(server="https://example.invalid", runs_dir=str(root / "runs"))
            request = {"id": "77777777-7777-4777-8777-777777777777", "reading_key": "run-" + "c" * 32,
                       "position": "DU", "station": "stand-1", "lift": 53.0, "label": "TST-3003_w1"}
            run = runs.start(settings, cmd, request, audio_file=str(wav))
            first = []
            self.assertEqual(_through_the_first_read(self, settings, cmd, run, first), 28800)
            self.assertAlmostEqual(run.first_clipped, 1.0, delta=0.02)
            # A second or two in the latest reading has no beats yet, and so no share.
            self.assertGreater(max(s.get("clipped_fraction", 0.0) for s in first), 0.9)
            summaries, deadline = [], time.monotonic() + 120
            while runs.running(run) and time.monotonic() < deadline:
                summary = runs.summary(run)
                if summary is not None:
                    summaries.append(summary)
                time.sleep(1.0)
            self.assertFalse(runs.running(run), "the recorder did not end")
            result = runs.result(run)
        self.assertTrue(summaries)
        self.assertEqual({s.get("first_read_clipped_fraction") for s in summaries}, {run.first_clipped})
        self.assertGreater(summaries[-1]["clipped_fraction"], 0.9)
        self.assertAlmostEqual(result["clipped_fraction"], 1.0, delta=0.02)
        self.assertEqual(result["first_read_clipped_fraction"], run.first_clipped)
        (hour,) = result["hours"]
        self.assertIn("clipped", hour["caveats"])
        self.assertAlmostEqual(hour["clipped_fraction"], 1.0, delta=0.02)
        self.assertIsNotNone(hour["rate_s_per_day"])                  # read all the same

    def test_a_run_stopped_by_its_stop_file_ends_by_hand_with_its_hours(self):
        # 0.7.0: Timegrapher 1.1.0's --stop-file, asked for by the shop (its #1570):
        # the run ends early, "by hand", with the hours so far and its document.
        from bench_bridge import config, runs
        os.environ.pop("BENCH_BRIDGE_TIMEGRAPHER_CMD", None)
        cmd = timegrapher.command(EXE)
        if not timegrapher.can_stop(cmd):
            self.skipTest("this Timegrapher cannot stop a recording early (before 1.1.0)")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            wav = root / "synthetic.wav"
            timegrapher.synth(cmd, wav, seconds=90)
            settings = config.Settings(server="https://example.invalid", runs_dir=str(root / "runs"))
            request = {"id": "66666666-6666-4666-8666-666666666666", "reading_key": "run-" + "d" * 32,
                       "position": "DU", "station": "stand-1", "lift": None, "label": "TST-3002_w1"}
            run = runs.start(settings, cmd, request, audio_file=str(wav))
            self.assertFalse(run.stop_file)                     # 0.9.0: no recorder yet
            self.assertEqual(_through_the_first_read(self, settings, cmd, run), 28800)
            self.assertTrue(run.stop_file)
            time.sleep(25)
            self.assertTrue(runs.running(run), "the recorder ended before it was stopped")
            self.assertTrue(runs.stop(run))
            asked, deadline = time.monotonic(), time.monotonic() + 60
            while runs.running(run) and time.monotonic() < deadline:
                time.sleep(0.5)
            self.assertFalse(runs.running(run), "the recorder did not answer its stop file")
            self.assertLess(time.monotonic() - asked, 30)
            result = runs.result(run)
        self.assertEqual((result["schema"], result["position"], result["ending"]),
                         ("power-reserve/1", "DU", "by_hand"))
        self.assertTrue(15 <= result["run_s"] <= 40, result["run_s"])
        self.assertEqual(len(result["hours"]), 1)
        self.assertTrue(250 <= result["hours"][0]["amplitude_deg"] <= 300, result["hours"][0])
        self.assertTrue(result["lift_default"])


if __name__ == "__main__":
    unittest.main()
