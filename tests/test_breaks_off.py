# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""What breaks off starts again by itself (1.1.0): a take, and a Power Reserve Test in its first
minutes; and Windows' own word on whether its sound engine crashed (engine.py).

What these hold:

  * a take Timegrapher stopped with an error is taken again, three times at most, in a folder of its
    own again, while the server goes on hearing from the bench: whoever asked for it gets a reading
    and never knows. A check staff cancel meanwhile is called off;
  * what would only fail again is not tried again: a microphone that is not there, a command line
    Timegrapher does not take, a recording played back;
  * a Power Reserve Test whose first read or whose recorder broke off starts over from its first read,
    where its microphone is set, and only in the test's first ten minutes: a test that has recorded
    longer ends with no result, and one that broke off while the computer was off is let be;
  * one crash ends every recording on the computer, and each starts again, one after the other: no
    reading or test opens a microphone within five seconds of another, or within ten of a recording
    that broke off. Four that started again together crashed the engine again each time;
  * where Windows' log shows a crash of its sound engine at that moment, that is said, at the bench
    and (as `sound_crashed`, to a server that knows it) in the shop. The log is asked only then, and
    nothing of it but the times is kept, said or sent.
"""

import json
import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import support
from bench_bridge import cli, config, engine, gain, runs, timegrapher, trend
from test_power_reserve import PowerReserveCase
from test_run import RunCase

AGAIN = "The recording broke off. The 80 seconds start again in a moment."
AGAIN_CRASHED = "Windows' sound crashed, which ended the recording. The 80 seconds start again in a moment."
OVER = "The test starts over in a moment, with its first 45 seconds."


class TestATakeThatBreaksOff(RunCase):
    def ask(self, *extra):
        self.server.queue.append(support.a_request())
        code, text = self.run_for(1, *extra)
        self.assertEqual(code, 0, text)
        return text

    def test_it_starts_again_by_itself_and_its_reading_is_posted(self):
        self.bench.breaks_off(takes=1)
        session, there = timegrapher.session, []

        def report(cmd, folder, **kwargs):              # what Timegrapher's report is made of
            there.extend(sorted(path.parent.name for path in folder.glob("*/*")))
            return session(cmd, folder, **kwargs)

        with mock.patch.object(timegrapher, "session", report):
            text = self.ask()
        self.assertEqual((len(self.posted()), self.server.failed), (1, []), text)
        first, second = self.records()
        self.assertEqual(first, second)
        self.assertEqual(there, ["2026-11-13T15-00-00_DU"])             # the take that stood, alone
        self.assertIn("         " + AGAIN, text)
        self.assertNotIn("Windows'", text)
        # The server heard from the bench every second while nothing listened, so it went on waiting for it.
        waited = self.bench.pauses.count(1.0)
        self.assertIn(waited, range(7, 11))                              # ten, by a clock that also really runs
        self.assertGreaterEqual(len(self.server.progress), waited)
        self.assertIn("a take broke off (1)", self.bench.log_text())

    def test_a_crash_of_windows_sound_is_said_and_an_older_one_is_not_blamed(self):
        for ago, words in ((2.0, AGAIN_CRASHED), (3600.0, AGAIN)):
            with self.subTest(ago=ago):
                self.bench.breaks_off(takes=1)
                self.bench.sound_crashed(ago)
                text = self.ask()
                self.assertIn(words, text)
        self.assertEqual(self.bench.log_text().count("a take broke off as Windows' sound engine crashed (1)"), 1)
        self.assertEqual(self.server.failed, [])

    def test_the_log_is_asked_once_the_crash_is_written_there(self):
        """That is a moment after the recording ended: asked at once, the log knows of none."""
        self.bench.breaks_off(takes=1)
        ended, broke_off = [], engine.broke_off

        def breaks_off():
            ended.append(engine._clock())
            broke_off()

        def says():                                                      # from two seconds on, by the bridge's clock
            return [time.time()] if ended and engine._clock() - ended[0] > 1.9 else []

        with mock.patch.object(engine, "broke_off", breaks_off), mock.patch.object(engine, "_ask_log", says):
            text = self.ask()
        self.assertEqual((len(ended), len(self.posted())), (1, 1), text)
        self.assertIn(AGAIN_CRASHED, text)

    def test_it_is_taken_four_times_at_most(self):
        self.bench.breaks_off(takes=100)
        text = self.ask()
        self.assertEqual((len(self.records()), self.posted()), (1 + cli.TAKE_AGAIN_AT_MOST, []))
        self.assertEqual(self.server.failed, [(support.REQUEST_ID, "timegrapher_failed")])
        self.assertEqual(text.count(AGAIN), 3)
        self.assertIn("Timegrapher stopped with an error (record, exit 1).", text)

    def test_when_windows_sound_goes_on_crashing_the_server_is_told_so_where_it_knows_the_word(self):
        self.bench.sound_crashed(1.0)
        for knows, code in ((True, "sound_crashed"), (False, "timegrapher_failed")):
            with self.subTest(knows=knows):
                self.server.takes_microphones, self.server.failed = knows, []
                self.bench.breaks_off(takes=100)
                text = self.ask()
                self.assertEqual(self.server.failed, [(support.REQUEST_ID, code)])
                self.assertIn("Windows' sound crashed, which ended the recording. It was tried 4 times. "
                              "Try again in a moment.", text)
                self.assertNotIn("Timegrapher stopped with an error", text)

    def test_a_check_cancelled_while_it_waits_is_called_off(self):
        self.bench.breaks_off(takes=1)
        self.server.cancel_after = 1
        with mock.patch.object(timegrapher, "WATCH_EVERY_S", 60.0):      # so only the wait asks
            text = self.ask()
        self.assertEqual((len(self.records()), len(self.server.progress)), (1, 1))
        self.assertEqual((self.posted(), self.server.failed, self.bench.takes()), ([], [], []))
        self.assertIn("Cancelled from the shop's server. Nothing was read.", text)

    def test_what_would_only_fail_again_is_not_tried_again(self):
        for scenario, extra in (("usage", ()), ("garbage", ()), ("fail", ("--file", "a take.wav"))):
            with self.subTest(scenario=scenario):
                self.server.failed = []
                before = len(self.records())
                self.bench.scenario(scenario)
                self.ask(*extra)
                self.assertEqual(len(self.records()) - before, 1)
                self.assertEqual(self.server.failed, [(support.REQUEST_ID, "timegrapher_failed")])

    def test_one_by_hand_starts_again_too(self):
        self.bench.breaks_off(takes=2)
        code, text = self.bench.run("read", "3001", "1")
        self.assertEqual((code, text.count(AGAIN), len(self.records())), (0, 2, 3), text)
        self.assertEqual(len(self.posted()), 1)


class ATestThatBreaksOff(PowerReserveCase):
    def setUp(self):
        super().setUp()
        self.server.takes_microphones = True
        os.environ["FAKE_TG_PR_S"] = "0.5"
        os.environ["FAKE_TG_VERSION"] = "1.2.0"

    def begin(self, **changes):
        self.server.queue.append(support.a_run(**changes))

    def over(self) -> bool:
        return bool(self.server.results or self.server.failed)

    def forget(self):
        """A new bridge process: nothing of the last one's memory."""
        cli._unsent_fails.clear()
        cli._fail_said.clear()
        cli._held_state.clear()
        cli._handed.clear()
        cli._handed_state.clear()
        cli._being_set.clear()
        runs._children.clear()
        runs._broken_off.clear()
        runs.start_again.clear()
        engine._not_before = 0.0


class TestATestThatBreaksOff(ATestThatBreaksOff):
    def test_its_first_read_starts_again_and_then_its_recorder_starts(self):
        self.bench.breaks_off(takes=2)
        self.begin()
        code, text = self.run_until(self.over)
        self.assertEqual((list(self.server.results), self.server.failed), ([support.RUN_ID], []), text)
        self.assertEqual((len(self.first_reads()), len(self.records())), (3, 1))
        self.assertEqual(len({json.dumps(argv) for argv in self.first_reads()}), 1)
        self.assertEqual(text.count("The recording broke off. The first 45 seconds start again in a moment."), 2)
        run = self.states()[support.RUN_ID]
        self.assertEqual((run.broke_off, run.state), (2, "posted"))
        # The first read that stood is alone in its folder, as one that never broke off is.
        reads = [path.name for path in (run.bridge_dir / runs.FIRST_READ_DIR).glob("*_*") if path.is_dir()]
        self.assertEqual(reads, [f"2026-11-13T15-00-00_{run.position}"])
        self.assertIn("its first read ended (exit 1): error: recording failed: OS Error -2004287484",
                      self.bench.log_text())

    def test_one_whose_recorder_broke_off_starts_over_from_its_first_read(self):
        os.environ["FAKE_TG_BPH"], os.environ["FAKE_TG_CLIPPED"] = "21600", "0.6"
        os.environ["FAKE_TG_PR_S"] = "1.5"
        self.bench.breaks_off(recorders=1, at_s=40)
        self.begin()
        start_over, phases, before = runs.start_over, [], []

        def starts_over(run):
            phases.append((run.phase, run.bph, run.first_clipped, bool(run.stop_file)))
            os.environ["FAKE_TG_BPH"], os.environ["FAKE_TG_CLIPPED"] = "18000", "0"     # what the new first read hears
            self.bench.scenario("slow", slow_s=2)                        # for long enough to send its figures
            before.append(len(self.server.summaries))
            start_over(run)
            phases.append((run.phase, run.bph, run.first_clipped, bool(run.stop_file)))

        with mock.patch.object(runs, "start_over", starts_over):
            code, text = self.run_until(self.over)
        self.assertEqual((list(self.server.results), self.server.failed), ([support.RUN_ID], []), text)
        self.assertEqual(phases, [(runs.RECORDING, 21600, 0.6, True), (runs.FIRST_READ, None, None, False)])
        self.assertEqual(self.states()[support.RUN_ID].heard, [18000])   # and nothing of the read before it
        # The server may have the share of the first read that is gone: it is told there is none now, from
        # the new one's first figures on.
        said = [body["summary"] for _, body in self.server.summaries[before[0]:] if body.get("summary")]
        self.assertEqual({one.get("first_read_clipped_fraction", "not said") for one in said}, {None}, said)
        self.assertGreater(len([one for one in said if one["trend"] == []]), 1, said)
        self.assertNotIn("first_read_clipped_fraction", self.server.results[support.RUN_ID])
        self.assertEqual(len(self.first_reads()), 2)
        held = [argv[argv.index("--bph") + 1] for argv in self.records()]
        self.assertEqual(held, ["21600", "18000"])                       # each what its own first read found
        self.assertIn("--stop-file", self.records()[1])
        self.assertIn(f"The recording broke off. {OVER}", text)
        run = self.states()[support.RUN_ID]
        self.assertEqual((run.broke_off, run.bph, run.state), (1, 18000, "posted"))
        self.assertEqual([path.name for path in Path(run.folder).glob("*_*")],
                         [f"2026-11-13T15-00-00_{run.position}"])        # what broke off is gone
        self.assertEqual(self.server.results[support.RUN_ID]["bph"], 18000)
        self.assertIn("its recorder ended (exit 1): error: recording failed", self.bench.log_text())

    def test_its_microphone_is_set_again_as_it_starts_over(self):
        """One that lost its power for a moment ends the recording, and is back with its automatic gain on."""
        self.bench.microphones(mic_a={"automatic": False, "level_db": -5.0, "watch_dbfs": -10.0})
        settings = config.load_settings()
        settings.stations = [{"key": "stand-1", "name": "Stand 1", "device": "wasapi:{mic_a}", "position": "DU"}]
        config.save_settings(settings.check())
        os.environ["FAKE_TG_PR_S"] = "1.5"
        self.bench.breaks_off(recorders=1)
        self.begin()
        begun, begin, start_over = [], gain.Setting.begin, runs.start_over

        def begins(setting):
            begun.append((setting.device, setting.takes, self.bench.microphone("mic_a")["automatic"]))
            return begin(setting)

        def power_lost(run):
            self.bench.microphones(mic_a={"automatic": True})
            start_over(run)

        with mock.patch.object(gain.Setting, "begin", begins), mock.patch.object(runs, "start_over", power_lost):
            code, text = self.run_until(self.over)
        self.assertEqual((list(self.server.results), self.server.failed), ([support.RUN_ID], []), text)
        self.assertEqual(begun[:2], [("wasapi:{mic_a}", 0, False), ("wasapi:{mic_a}", 0, True)])

    def test_a_crash_of_windows_sound_is_said_of_both(self):
        self.bench.sound_crashed(1.0)
        self.bench.breaks_off(takes=1, recorders=1)
        self.begin()
        code, text = self.run_until(self.over)
        self.assertEqual((list(self.server.results), self.server.failed), ([support.RUN_ID], []), text)
        crashed = "Windows' sound crashed, which ended the recording."
        self.assertIn(f"{crashed} The first 45 seconds start again in a moment.", text)
        self.assertIn(f"{crashed} {OVER}", text)
        for what in ("its first read", "its recorder"):
            self.assertIn(f"{what} ended (exit 1) as Windows' sound engine crashed: error: ", self.bench.log_text())

    def test_five_times_in_all(self):
        self.bench.breaks_off(takes=2, recorders=100)
        self.begin()
        code, text = self.run_until(self.over)
        self.assertEqual((self.server.results, self.server.failed), ({}, [(support.RUN_ID, "recorder_ended")]), text)
        self.assertEqual((len(self.first_reads()), len(self.records())), (6, 4))      # started again 2 and 3 times
        self.assertEqual(self.states()[support.RUN_ID].broke_off, cli.TEST_AGAIN_AT_MOST)
        self.assertIn("the recorder ended without a result.", text)

    def test_one_that_has_recorded_for_longer_ends_with_no_result(self):
        self.bench.sound_crashed(1.0)
        begin = runs.begin_recording

        def long_ago(settings, cmd, run):
            rate = begin(settings, cmd, run)
            run.started_at = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
            runs.save(run)
            return rate

        for knows, code in ((True, "sound_crashed"), (False, "timegrapher_failed")):
            with self.subTest(knows=knows), mock.patch.object(runs, "begin_recording", long_ago):
                self.server.takes_microphones, self.server.failed = knows, []
                self.bench.breaks_off(recorders=1)
                before = len(self.records())
                rid = support.RUN_ID if knows else "99999999-9999-4999-8999-999999999999"
                self.begin(id=rid)
                _code, text = self.run_until(self.over)
                self.assertEqual((self.server.results, self.server.failed), ({}, [(rid, code)]), text)
                self.assertEqual(len(self.records()) - before, 1)
                self.assertEqual((self.states()[rid].state, self.states()[rid].broke_off), ("failed", 0))
                self.assertIn("Windows' sound crashed, which ended the recording. There is no result: start the "
                              "test again.", text)

    def test_a_first_read_that_goes_on_breaking_off_ends_the_test(self):
        self.bench.sound_crashed(1.0)
        self.bench.breaks_off(takes=100)
        self.begin()
        code, text = self.run_until(self.over)
        self.assertEqual(self.server.failed, [(support.RUN_ID, "sound_crashed")], text)
        self.assertEqual((len(self.first_reads()), self.records()), (6, []))
        self.assertIn("Windows' sound crashed, which ended the recording. Nothing is recording. Start the test again.",
                      text)

    def test_a_microphone_that_was_pulled_out_is_said_and_nothing_starts_again(self):
        settings = config.load_settings()
        settings.stations = [{"key": "stand-1", "name": "Stand 1", "device": "mic-gone", "position": "DU"}]
        config.save_settings(settings.check())
        self.bench.breaks_off(recorders=1)
        self.begin()
        start_over = runs.start_over

        def pulled_out(run):
            self.bench.breaks_off(takes=100)                             # nothing can open it from here on
            start_over(run)

        with mock.patch.object(runs, "start_over", pulled_out):
            code, text = self.run_until(self.over)
        self.assertEqual(self.server.failed, [(support.RUN_ID, "microphone_missing")], text)
        self.assertEqual((len(self.first_reads()), len(self.records())), (2, 1))
        self.assertIn("Timegrapher does not see Stand 1's microphone on this computer", text)

    def test_one_that_broke_off_while_no_bridge_ran_starts_again_when_one_does(self):
        self.bench.breaks_off(recorders=1)
        self.begin()
        code, text = self.run_until(lambda: bool(self.records()))        # stopped as the recorder starts
        self.assertEqual(code, 130, text)
        run = self.states()[support.RUN_ID]
        self.forget()
        ends = time.monotonic() + 20
        while runs.running(run) and time.monotonic() < ends:
            time.sleep(0.02)
        opened, opens, began = [], engine.opens, engine._clock()
        with mock.patch.object(engine, "opens", lambda: (opened.append(engine._clock() - began), opens())):
            code, text = self.run_until(self.over)
        self.assertGreaterEqual(opened[0], engine.CALM_S)                # as for one it was running itself
        self.assertEqual((list(self.server.results), self.server.failed), ([support.RUN_ID], []), text)
        self.assertEqual((len(self.first_reads()), len(self.records())), (2, 2))
        self.assertIn("its recorder ended: error: recording failed", self.bench.log_text())      # by no exit code

    def test_a_first_read_that_broke_off_while_no_bridge_ran_starts_again_when_one_does(self):
        self.bench.breaks_off(takes=1)
        self.begin()
        code, text = self.run_until(lambda: bool(self.first_reads()))
        self.assertEqual(code, 130, text)
        run = self.states()[support.RUN_ID]
        self.forget()
        ends = time.monotonic() + 20
        while runs.running(run) and time.monotonic() < ends:
            time.sleep(0.02)
        code, text = self.run_until(self.over)
        self.assertEqual((list(self.server.results), self.server.failed), ([support.RUN_ID], []), text)
        self.assertEqual((len(self.first_reads()), len(self.records())), (2, 1))

    def test_one_that_cannot_start_again_fails_at_once_and_is_decided_once(self):
        self.bench.breaks_off(recorders=1)
        self.server.status_for_fail = [503, 503]
        self.begin()
        with mock.patch.object(runs, "start_over", side_effect=runs.RunError("It is held.", "failed")) as again:
            code, text = self.run_until(self.over)
        self.assertEqual(self.server.failed, [(support.RUN_ID, "failed")], text)
        self.assertEqual((again.call_count, len(self.first_reads()), len(self.records())), (1, 1, 1))
        self.assertEqual(text.count("the first read could not start again (It is held.). Nothing is recording."), 1)
        self.assertEqual(self.states()[support.RUN_ID].state, "failed")

    def test_when_it_starts_again_and_when_not(self):
        now = datetime.now(timezone.utc)

        def a_run(ago=60.0, code=1, **changes):
            run = runs.Run(id=support.RUN_ID, reading_key="k", station="stand-1", position="DU",
                           folder=str(self.bench.root / "a run"),
                           started_at=(now - timedelta(seconds=ago)).isoformat())
            for name, value in changes.items():
                setattr(run, name, value)
            runs._children.clear()
            if code is not None:
                runs._children[run.id] = mock.Mock(poll=lambda: code)
            return run

        for how in ({}, {"code": None}, {"code": -9}, {"ago": 590.0}, {"broke_off": 4}, {"phase": runs.FIRST_READ}):
            self.assertTrue(cli._starts_again(a_run(**how)), how)
        for how in ({"code": 0}, {"code": timegrapher.USAGE}, {"ago": 610.0}, {"ago": -3600.0}, {"broke_off": 5},
                    {"stop_asked_at": now.isoformat()}, {"audio_file": "a take.wav"}, {"started_at": "no time"}):
            self.assertFalse(cli._starts_again(a_run(**how)), how)
        runs._children.clear()

    def test_what_it_recorded_before_is_gone_and_its_trend_starts_anew(self):
        run = runs.Run(id=support.RUN_ID, reading_key="k", station="stand-1", position="DU", phase=runs.RECORDING,
                       bph=28800, first_clipped=0.4, stop_file="stop", folder=str(self.bench.root / "a run"))
        (Path(run.folder) / "2026-11-13T14-00-00_DU").mkdir(parents=True)
        run.bridge_dir.mkdir()
        old = trend.new()
        old["last_t"] = 480.0
        self.assertTrue(trend.save(run.bridge_dir, old))
        (run.bridge_dir / runs.LIVE_FILE).write_text("{}")
        runs._trends[run.id], runs._saved_key[run.id], runs._sampled[run.id] = (run.bridge_dir, old), 7, run
        runs.start_over(run)
        self.assertEqual((os.listdir(run.folder), os.listdir(run.bridge_dir)), ([], []))
        self.assertEqual((runs._trends[run.id], runs._saved_key, runs._sampled), ((run.bridge_dir, trend.new()), {}, {}))
        self.assertEqual((run.phase, run.bph, run.first_clipped, run.stop_file), (runs.FIRST_READ, None, None, ""))
        # A live file another program holds for good: its readings would be the new recording's.
        run.phase = runs.RECORDING
        (run.bridge_dir / runs.LIVE_FILE).write_text("{}")
        with mock.patch.object(Path, "unlink", side_effect=PermissionError("held")), \
                mock.patch.object(runs, "SAVE_RETRY_S", 0.0), self.assertRaises(runs.RunError) as held:
            runs.start_over(run)
        self.assertEqual((held.exception.code, run.phase), ("failed", runs.RECORDING))

    def test_its_last_words_are_one_line_of_the_log(self):
        run = runs.Run(id=support.RUN_ID, reading_key="k", station="stand-1", position="DU",
                       folder=str(self.bench.root / "a run"), phase=runs.RECORDING)
        self.assertEqual(runs.last_words(run)[1], "")                    # no file: nothing, and as of now
        self.assertAlmostEqual(runs.last_words(run)[0], time.time(), delta=5)
        run.bridge_dir.mkdir(parents=True)
        path = run.bridge_dir / runs.ERROR_FILE
        path.write_bytes(b"  10 min\nerror: it \x1b[31mfailed\x00 at 3\r\n\n")
        os.utime(path, (1000.0, 1000.0))
        self.assertEqual(runs.last_words(run), (1000.0, "error: it  [31mfailed  at 3"))
        path.write_bytes(b"x" * 5000 + b"\xff\xfe")
        self.assertEqual(len(runs.last_words(run)[1]), 200)


class SoundEngine:
    """Windows' sound engine as four stands met it. A crash ends every recording on the computer, and one
    comes when a microphone is opened within TOO_SOON_S of another or of a crash, or when `crashes`,
    given the recordings that run then, says so."""

    TOO_SOON_S = 4.0

    def __init__(self, crashes=lambda recordings: False):
        self.crashes, self.start = crashes, runs._spawn
        self.opened, self.crashed, self.recordings = [], [], []          # when, by the bridge's clock

    def spawn(self, argv, out, err):
        child = self.start(argv, out, err)
        now, before = engine._clock(), self.opened[-1:] + self.crashed[-1:]
        self.opened.append(now)
        self.recordings = [one for one in self.recordings if one[0].poll() is None] + [(child, argv, err.name)]
        if before and now - max(before) < self.TOO_SOON_S or self.crashes([argv for _, argv, _ in self.recordings]):
            self.crashed.append(now)
            for one, _, words in self.recordings:
                one.kill()
                one.wait()
                Path(words).write_text("error: recording failed: OS Error -2004287484\n", "ascii")
        return child


class TestTheirTurns(ATestThatBreaksOff):
    """One microphone is opened at a time, and none for a moment after a recording broke off."""

    def stands(self, count) -> list:
        """So many stands, and a test begun on each: the tests' ids."""
        settings = config.load_settings()
        settings.stations = [{"key": f"stand-{n}", "name": f"Stand {n}", "device": f"mic-{n}", "position": "DU"}
                             for n in range(1, count + 1)]
        config.save_settings(settings.check())
        ids = [f"{n}" * 8 + "-9999-4999-8999-999999999999" for n in range(1, count + 1)]
        for n, rid in enumerate(ids, 1):
            self.begin(id=rid, reading_key="run-" + f"{n}" * 32, station=f"stand-{n}")
        listed = mock.patch.object(timegrapher, "microphone_missing", return_value=False)
        listed.start()
        self.addCleanup(listed.stop)
        return ids

    def recording(self) -> list:
        """The tests whose recorder runs now."""
        return [run.id for run in self.states().values() if run.phase == runs.RECORDING and runs.running(run)]

    def apart(self, opened, crashed=()) -> None:
        """Each was opened five seconds after the one before it, or later, and ten after a crash."""
        between = [later - earlier for earlier, later in zip(opened, opened[1:])]
        self.assertGreaterEqual(min(between), engine.APART_S, opened)
        for crash in crashed:
            self.assertGreaterEqual(min(when for when in opened if when > crash) - crash, engine.CALM_S, opened)

    def test_four_that_one_crash_ended_start_again_one_after_the_other(self):
        """Two seconds after the crash all four started again at once, which crashed it again, and so on
        until each had used up its tries."""
        self.bench.scenario("slow", slow_s=1.5)
        self.bench.sound_crashed(1.0)
        os.environ["FAKE_TG_PR_S"] = "60"

        def once(recordings) -> bool:                                    # as the fourth stand's is opened
            return len(recordings) == 4 and not sound.crashed

        sound, ids = SoundEngine(once), self.stands(4)
        with mock.patch.object(runs, "_spawn", sound.spawn):
            code, text = self.run_until(lambda: len(self.recording()) == 4 or bool(self.server.failed), 3000)
        self.assertEqual((sorted(self.recording()), self.server.failed), (ids, []), text)
        self.assertEqual(len(sound.crashed), 1, text)
        self.assertEqual({run.id: run.broke_off for run in self.states().values()}, dict.fromkeys(ids, 1))
        self.apart(sound.opened, sound.crashed)
        self.assertEqual(text.count("Windows' sound crashed, which ended the recording. The "), 4)
        self.assertEqual((runs.start_again, runs._broken_off), (set(), set()))
        self.assertNotIn(False, self.awake_calls[self.awake_calls.index(True):-1])      # until the bridge stops

    def test_a_check_and_a_test_begun_together_open_theirs_one_after_the_other(self):
        opened, opens = [], engine.opens
        self.stands(1)
        self.server.queue.append(support.a_request())
        with mock.patch.object(engine, "opens", lambda: (opened.append(engine._clock()), opens())):
            code, text = self.run_until(lambda: bool(self.server.results and self.server.readings))
        self.assertEqual((len(self.server.results), len(self.server.readings), self.server.failed), (1, 1, []), text)
        self.assertEqual(len(opened), 3)                                 # the first read, the check, the recorder
        self.apart(opened)

    def test_a_check_that_staff_cancel_as_it_waits_opens_no_microphone(self):
        self.stands(1)
        self.server.queue.append(support.a_request())
        self.server.cancel_after = 1
        code, text = self.run_until(lambda: bool(self.server.results))
        self.assertEqual((len(self.server.results), self.server.readings, self.server.failed), (1, {}, []), text)
        self.assertEqual((len(self.first_reads()), len(self.records())), (1, 1))          # both of the test
        self.assertIn("Cancelled from the shop's server. Nothing was read.", text)

    def test_one_that_staff_abandon_as_it_waits_opens_no_microphone_again(self):
        self.bench.breaks_off(takes=1)
        waits, (rid,) = cli._waits_its_turn, self.stands(1)

        def abandoned(run, crashed):
            self.server.abandoned.add(run.id)
            return waits(run, crashed)

        with mock.patch.object(cli, "_waits_its_turn", abandoned):
            code, text = self.run_until(lambda: any(not run.active for run in self.states().values()))
        self.assertEqual((self.states()[rid].state, self.server.failed), ("abandoned", []), text)
        self.assertEqual((len(self.first_reads()), self.records(), runs.start_again), (1, [], set()))

    def test_another_begun_on_its_stand_meanwhile_finds_it_over(self):
        """Staff abandon it as it waits, and start another there at once."""
        self.bench.breaks_off(takes=1)
        waits, start, stood = cli._waits_its_turn, runs.start, []
        first, other = *self.stands(1), "99999999-9999-4999-8999-999999999999"

        def abandoned(run, crashed):
            self.server.abandoned.add(run.id)
            self.begin(id=other, reading_key="run-" + "9" * 32)
            return waits(run, crashed)

        def starts(settings, cmd, asked, **how):
            stood.append([run.state for run in self.states().values()])
            return start(settings, cmd, asked, **how)

        with mock.patch.object(cli, "_waits_its_turn", abandoned), mock.patch.object(runs, "start", starts):
            code, text = self.run_until(self.over)
        self.assertEqual((list(self.server.results), self.server.failed), ([other], []), text)
        self.assertEqual((stood, len(self.first_reads())), ([[], ["abandoned"]], 2), text)

    def test_the_computer_is_kept_awake_for_one_that_waits_as_another_is_abandoned(self):
        self.bench.breaks_off(takes=1)
        self.bench.scenario("slow", slow_s=2)
        start, (first, second) = runs.start, self.stands(2)

        def starts(settings, cmd, asked, **how):
            if asked["id"] == second:                                    # as soon as it listens
                self.server.abandoned.add(second)
            return start(settings, cmd, asked, **how)

        with mock.patch.object(runs, "start", starts):
            code, text = self.run_until(self.over)
        self.assertEqual((list(self.server.results), self.states()[second].state), ([first], "abandoned"), text)
        self.assertLess(text.index("ended from the shop's server"), text.index("bph found in the first"))
        self.assertNotIn(False, self.awake_calls[self.awake_calls.index(True):-1])

    def test_the_computer_is_kept_awake_for_the_only_one_as_its_recorder_breaks_off(self):
        """Nothing else records in that round, so what waits has to count for it."""
        self.bench.breaks_off(recorders=1)
        (rid,) = self.stands(1)
        code, text = self.run_until(self.over)
        self.assertEqual((list(self.server.results), len(self.records())), ([rid], 2), text)
        self.assertNotIn(False, self.awake_calls[self.awake_calls.index(True):-1])

    def test_a_recording_played_back_opens_none_and_waits_for_none(self):
        self.stands(2)
        self.server.queue.append(support.a_request())
        code, text = self.run_until(lambda: len(self.server.results) == 2 and bool(self.server.readings),
                                    600, "--file", "some.wav")
        self.assertEqual((len(self.server.results), len(self.server.readings), self.server.failed), (2, 1, []), text)
        self.assertEqual((engine._not_before, self.bench.pauses.count(1.0)), (0.0, 0))

    def test_one_that_waits_holds_its_stand_and_its_room(self):
        run = runs.Run(id="one", reading_key="k", station="stand-1", position="DU", phase=runs.RECORDING,
                       folder=str(self.bench.root / "a"))
        self.assertFalse(runs.busy(run))                                 # its process is over
        runs.start_again.add(run.id)
        self.assertTrue(runs.busy(run))

    def test_what_has_just_broken_off_is_seen_before_another_is_opened(self):
        self.assertEqual(runs.opens_in(), 0)
        ended = {"one": None}
        runs._children.update(one=mock.Mock(poll=lambda: ended["one"]), two=mock.Mock(poll=lambda: 0))
        self.assertEqual(runs.opens_in(), 0)                             # one records, and one is done
        ended["one"] = 1
        self.assertAlmostEqual(runs.opens_in(), engine.CALM_S, delta=1)
        self.bench.pauses.append(engine.CALM_S)
        self.assertEqual(runs.opens_in(), 0)                             # it is seen once
        self.assertEqual(runs._broken_off, {"one"})
        run = runs.Run(id="one", reading_key="k", station="stand-1", position="DU",
                       folder=str(self.bench.root / "a run"))
        run.bridge_dir.mkdir(parents=True)
        runs.finish(run, "failed")
        self.assertEqual((runs._broken_off, list(runs._children)), (set(), ["two"]))     # and forgotten with its test
        runs._children.clear()

    def test_the_last_of_two_waits_is_the_one_that_counts(self):
        engine.broke_off()
        engine.opens()
        self.assertAlmostEqual(engine.opens_in(), engine.CALM_S, delta=1)
        self.bench.pauses.append(engine.CALM_S - 1)
        engine.opens()
        self.assertAlmostEqual(engine.opens_in(), engine.APART_S, delta=1)


class TestWindowsOwnWord(unittest.TestCase):
    """engine.py: when Windows' sound engine crashed, as its log says."""

    def setUp(self):
        self.bench = support.Bench()
        self.bench.__enter__()
        self.addCleanup(self.bench.__exit__, None, None, None)

    def test_the_times_are_read_the_newest_first(self):
        self.bench.sound_crashed(5.0, 3600.0, 80000.0)
        now = time.time()
        found = engine.crashes()
        for when, ago in zip(found, (5.0, 3600.0, 80000.0), strict=True):
            self.assertAlmostEqual(when, now - ago, delta=30)            # to the second, however slow this computer is
        self.assertEqual(engine.known(), found)

    def test_one_is_known_for_a_day(self):
        engine._known[:] = [time.time() - 60.0, time.time() - 86000.0, time.time() - 87000.0]
        self.assertEqual(len(engine.known()), 2)

    def test_the_log_is_asked_once_for_the_last_day_and_named_so(self):
        asked, run = [], engine.subprocess.run

        def runs_it(argv, **kwargs):
            asked.append((argv[2:], kwargs["shell"], kwargs["timeout"]))
            return run(argv, **kwargs)

        with mock.patch.object(engine.subprocess, "run", runs_it):
            engine.crashes()
        [(argv, shell, timeout)] = asked
        self.assertEqual((argv[:2], argv[3:], shell, timeout),
                         (["qe", "Application"], ["/rd:true", "/c:500", "/f:xml"], False, 10.0))
        self.assertIn("timediff(@SystemTime) <= 86400000", argv[2])

    def test_a_log_that_cannot_say_changes_nothing_of_what_is_known(self):
        self.bench.sound_crashed(10.0)
        before = engine.crashes()
        for refused in ("refused", "a program that is not there"):
            with self.subTest(refused=refused):
                self.bench.sound_crashed("refused")
                if refused != "refused":
                    os.environ["BENCH_BRIDGE_CRASH_LOG_CMD"] = json.dumps([str(self.bench.root / "none.exe")])
                self.assertEqual(engine.crashes(), before)
        with mock.patch.object(engine.subprocess, "run",
                               side_effect=engine.subprocess.TimeoutExpired("wevtutil", 10)):
            self.assertEqual(engine.crashes(), before)

    def test_an_answer_that_is_not_one_is_no_crash(self):
        self.bench.sound_crashed("odd")
        self.assertEqual(engine.crashes(), [])

    def test_off_windows_nothing_is_asked(self):
        del os.environ["BENCH_BRIDGE_CRASH_LOG_CMD"]
        with mock.patch.object(engine.sys, "platform", "linux"), \
                mock.patch.object(engine.subprocess, "run", side_effect=AssertionError("asked")):
            self.assertEqual((engine.crashes(), engine.ended_it(time.time())), ([], False))
        with mock.patch.object(engine.sys, "platform", "win32"), mock.patch.dict(os.environ, SystemRoot=r"D:\Win"):
            [program] = engine._program()
        self.assertEqual(Path(program).parts[-2:], ("System32", "wevtutil.exe") if os.name == "nt" else
                         Path(program).parts[-2:])

    def test_a_recording_that_ended_with_a_crash_was_ended_by_it(self):
        ended = time.time() - 100.0
        for crashed, by_it in ((-2.1, True), (-19.0, True), (-21.0, False), (0.0, True), (4.0, True), (6.0, False)):
            with self.subTest(crashed=crashed), mock.patch.object(engine, "crashes", lambda: [ended + crashed]):
                self.assertIs(engine.ended_it(ended), by_it)

    def test_nothing_of_the_log_but_the_times_is_kept_or_sent(self):
        import fake_wevtutil
        server = support.FakeServer()
        self.addCleanup(server.close)
        self.bench.setup(server)
        self.bench.breaks_off(takes=1)
        self.bench.sound_crashed(1.0)
        server.queue.append(support.a_request())
        code, text = self.bench.run("run", "--polls", "1")
        self.assertIn(AGAIN_CRASHED, text)
        for where in (text, self.bench.log_text(), server.everything_sent()):
            for word in (fake_wevtutil.COMPUTER, "ntdll", "c0000374", "S-1-5"):
                self.assertNotIn(word, where)


if __name__ == "__main__":
    unittest.main()
