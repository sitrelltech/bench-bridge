# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""What settles the beat rate a Power Reserve Test is held at (1.1.0).

Its first read listens for 45 seconds on Auto, and the recorder then holds the rate that read found for
the whole run, up to 80 hours. A noise in the read's first ten seconds can make Timegrapher name a rate
the watch does not beat at, or hear no watch where one runs, and a watch with one side far quieter is
named at half its rate (test_real_timegrapher.py shows the real program doing so).

What these hold:

  * a read that measured the watch whole settles it at once, as it always did: nothing takes longer;
  * one that gave a beat rate with no amplitude, with no rate in seconds a day or with one hardly any
    watch is out by, or that heard no watch, is read again from its own sound: from its 10th second, from
    its 20th, and at twice the rate named. The first of them that is whole settles it, no microphone is
    opened for it, and the bridge goes on asking for work meanwhile;
  * where none is, or a Timegrapher before 1.1.0 cannot cut a sound, it is followed by another first read,
    in a take of its own. What two of three agree on is the answer: a rate, which is held, or none, which
    ends the test;
  * a start again for the microphone's sake, or for a recording that broke off, uses up none of the
    three; and listening again uses up nothing of what the microphone may ask for;
  * what the listens before gave is kept with the run, so a bridge started again goes on from there;
  * the window and the log say why it listens again.
"""

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import support
from bench_bridge import cli, config, gain, runs, timegrapher
from test_power_reserve import PowerReserveCase

WHOLE = {"watch_heard": True, "bph": 28800, "rate_s_per_day": 5.0, "amplitude_deg": 270.0}
NO_WATCH = {"watch_heard": False, "bph": None, "rate_s_per_day": None, "amplitude_deg": None}
HUM = {**WHOLE, "bph": 72000}


def doubtful(bph: int) -> dict:
    return {**WHOLE, "bph": bph, "amplitude_deg": None}


class TestWhatSettlesIt(unittest.TestCase):
    def after(self, *checks):
        """What comes of these reads, one after the other: the rate held or why there is none, how many
        it took, and what was said of each that did not settle it."""
        heard, said = [], []
        for check in checks:
            try:
                return runs.settled({"check": check}, heard), len(heard), said
            except runs.ListenAgain as exc:
                said.append(str(exc))
            except runs.RunError as exc:
                self.assertEqual(exc.code, "no_rate")
                return str(exc), len(heard), said
        return None, len(heard), said

    def test_one_whole_read_is_enough_and_otherwise_what_two_agree_on(self):
        for rate, reads in (
                (28800, [WHOLE]),
                (28800, [doubtful(14400), WHOLE]),
                (28800, [NO_WATCH, WHOLE]),
                (28800, [HUM, WHOLE]),
                (14400, [doubtful(14400), doubtful(14400)]),                # a watch that always reads so
                (28800, [doubtful(14400), doubtful(12000), WHOLE]),
                (28800, [NO_WATCH, doubtful(28800), doubtful(28800)]),
                (14400, [doubtful(14400), NO_WATCH, doubtful(14400)])):
            with self.subTest(reads=reads):
                held, listens, said = self.after(*reads)
                self.assertEqual((held, listens, len(said)), (rate, len(reads), len(reads) - 1))

    def test_two_that_gave_none_or_three_that_all_differ_give_no_rate(self):
        none = "Two listens of 45 seconds gave no beat rate to hold: the last heard "
        for why, reads in (
                (none + "no regular beat.", [NO_WATCH, NO_WATCH]),
                (none + "no regular beat.", [doubtful(14400), HUM, NO_WATCH]),
                (none + "only 72,000 bph, which is what a timing microphone's own hum reads as with no watch on "
                        "the stand.", [NO_WATCH, HUM]),
                ("3 listens of 45 seconds gave no two beat rates alike (14,400 bph, none, 12,000 bph), so there is "
                 "none to hold.", [doubtful(14400), NO_WATCH, doubtful(12000)]),
                ("3 listens of 45 seconds gave no two beat rates alike (14,400 bph, 12,000 bph, 21,600 bph), so "
                 "there is none to hold.", [doubtful(14400), doubtful(12000), doubtful(21600)])):
            with self.subTest(reads=reads):
                self.assertEqual(self.after(*reads)[:2], (why, len(reads)))

    def test_what_makes_a_rate_doubtful(self):
        for over, words in (
                ({"amplitude_deg": None}, "gave 28,800 bph with no amplitude"),
                ({"amplitude_deg": float("nan")}, "gave 28,800 bph with no amplitude"),
                ({"rate_s_per_day": None}, "gave 28,800 bph with no rate in seconds a day"),
                ({"rate_s_per_day": None, "amplitude_deg": None}, "gave 28,800 bph with no rate in seconds a day"),
                ({"bph": 21600, "rate_s_per_day": 20521.4}, "gave 21,600 bph, 20,521 seconds a day fast"),
                ({"bph": 21600, "rate_s_per_day": -7200.0}, "gave 21,600 bph, 7,200 seconds a day slow"),
                (NO_WATCH, "heard no regular beat"),
                ({"bph": 200000}, "gave no beat rate"),
                (HUM, "heard only 72,000 bph, which is what a timing microphone's own hum reads as with no watch on "
                      "the stand")):
            with self.subTest(over=over):
                self.assertEqual(self.after({**WHOLE, **over}), (None, 1, [f"The first 45 seconds {words}."]))
        missing = {key: value for key, value in WHOLE.items() if key != "amplitude_deg"}
        self.assertEqual(self.after(missing, NO_WATCH)[2][1], "The next 45 seconds heard no regular beat.")
        for rate in (1000.0, -1000.0, 0):                                   # far out, and believed
            self.assertEqual(self.after({**WHOLE, "rate_s_per_day": rate})[0], 28800)


class TestTheBestOfOneSound(unittest.TestCase):
    """runs._read_again, with Timegrapher's answers given here."""

    def test_which_reading_of_the_same_sound_stands(self):
        no_beats = {**WHOLE, "bph": 12000, "rate_s_per_day": None, "amplitude_deg": None}
        half, fast = [doubtful(14400), doubtful(14400)], {**WHOLE, "rate_s_per_day": 34.0}
        at_twice = {"bph": 28800, "from_s": 10}
        for first, answers, best, last in (
                (NO_WATCH, [WHOLE], WHOLE, {"bph": None, "from_s": 10}),
                (NO_WATCH, [doubtful(14400), WHOLE], WHOLE, {"bph": None, "from_s": 20}),
                (doubtful(14400), [*half, WHOLE], WHOLE, at_twice),
                (doubtful(14400), [*half, fast], fast, at_twice),
                # A 28,800 bph watch at one and a half times its rate, as 1.1.0 can read it: other beats.
                (doubtful(21600), [NO_WATCH, NO_WATCH, {**WHOLE, "bph": 43200, "rate_s_per_day": -361.5}],
                 doubtful(21600), {"bph": 43200, "from_s": 10}),
                (doubtful(14400), [*half, NO_WATCH], doubtful(14400), at_twice),
                (doubtful(14400), [doubtful(28800), doubtful(14400), NO_WATCH], doubtful(28800),
                 {"bph": 57600, "from_s": 10}),
                (no_beats, [no_beats, NO_WATCH], no_beats, {"bph": None, "from_s": 20}),
                (NO_WATCH, [NO_WATCH, HUM], NO_WATCH, {"bph": None, "from_s": 20})):
            with self.subTest(first=first, answers=answers):
                best_one, reads = self.read_again(first, answers)
                self.assertEqual((best_one, len(reads), reads[-1]), (best, len(answers), last))

    def test_one_that_cannot_be_read_leaves_the_best_there_is(self):
        gone = timegrapher.TimegrapherError("it did not finish", "timed_out")
        for first, answers, best in ((doubtful(14400), [gone], doubtful(14400)),
                                     (NO_WATCH, [doubtful(28800), gone], doubtful(28800))):
            with self.subTest(first=first):
                self.assertEqual(self.read_again(first, answers)[0], best)

    def read_again(self, first: dict, answers: list) -> tuple:
        """What _read_again makes of a first read, and how each reading asked for was."""
        answers, reads = list(answers), []

        def excerpt(_cmd, sound, out, *, from_s, timeout):
            self.assertEqual(sound, "the take")
            self.assertTrue(0 < timeout <= 60)
            return from_s

        def record(_cmd, folder, *, position, seconds, audio_file, bph, lift, quiet, timeout):
            self.assertEqual((position, seconds, lift, quiet), ("DU", 45, 38.0, True))
            self.assertTrue(0 < timeout <= 60)
            reads.append({"bph": bph, "from_s": audio_file})
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return {"check": answer}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(timegrapher, "excerpt", excerpt), \
                mock.patch.object(timegrapher, "record", record):
            run = runs.Run(id="run-1", reading_key="run-" + "f" * 32, station="stand-1", position="DU", lift=38.0,
                           folder=str(Path(tmp) / "run"), started_at="2026-12-25T08:00:00+00:00")
            return runs._read_again(["timegrapher"], run, {"take": "the take", "check": first})["check"], reads


class FirstReadCase(PowerReserveCase):
    def over(self) -> bool:
        return bool(self.server.results or self.server.failed)

    def held(self) -> list:
        return [argv[argv.index("--bph") + 1] for argv in self.records()]

    def setUp(self):
        super().setUp()
        os.environ["FAKE_TG_PR_S"] = "1.5"
        self.server.queue.append(support.a_run())


class TestItsSoundIsReadAgain(FirstReadCase):
    """With a Timegrapher that can cut a sound (1.1.0 and later)."""

    def setUp(self):
        super().setUp()
        os.environ["FAKE_TG_VERSION"] = "1.2.0"

    def done(self) -> list:
        """What was done with the sound of the first reads, in short."""
        out = []
        for argv in self.read_again():
            sound = argv[argv.index("--out" if argv[0] == "excerpt" else "--file") + 1]
            rate = f" at {argv[argv.index('--bph') + 1]}" if "--bph" in argv else ""
            out.append(("cut " if argv[0] == "excerpt" else "") + Path(sound).stem + rate)
        return out

    def test_a_noise_as_it_began_is_left_out_and_nothing_is_listened_to_again(self):
        os.environ["FAKE_TG_CLIPPED"] = "0.02"                    # the noise itself
        self.server.queue[0]["lift_deg"] = 38.0
        self.bench.reads({**WHOLE, "bph": 12000, "rate_s_per_day": None, "amplitude_deg": None},
                         again=[{**WHOLE, "clipping": None}])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 1), text)
        self.assertEqual(self.done(), ["cut from 10 s", "from 10 s"])
        cut, read = self.read_again()
        self.assertEqual((cut[cut.index("--from") + 1], read[read.index("--lift") + 1]), ("10", "38"))
        for never in ("--device", "--live", "--bph"):
            self.assertNotIn(never, read)
        run = self.states()[support.RUN_ID]
        self.assertEqual((run.heard, run.first_clipped, run.state), ([28800], None, "posted"))
        self.assertNotIn("first_read_clipped_fraction", self.server.results[support.RUN_ID])
        self.assertFalse((run.bridge_dir / runs.AGAIN_DIR).exists())
        self.assertIn("28,800 bph found in the first 45 seconds. Recording at that rate until the watch stops.", text)
        self.assertNotIn("It listens for another", text)
        for said in ("its first read gave 12,000 bph with no rate in seconds a day; its sound is read again",
                     "the first read found 28800 bph; recording at that rate"):
            self.assertIn(f"run {support.RUN_ID}: {said}", self.bench.log_text())

    def test_a_noise_that_went_on_is_left_out_too(self):
        self.bench.reads(NO_WATCH, again=[doubtful(14400), WHOLE])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 1), text)
        self.assertEqual(self.done(), ["cut from 10 s", "from 10 s", "cut from 20 s", "from 20 s"])

    def test_a_watch_named_at_half_its_rate_is_read_at_twice_that(self):
        self.bench.reads(doubtful(14400), again=[doubtful(14400), NO_WATCH, WHOLE])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 1), text)
        self.assertEqual(self.done()[-1], "from 10 s at 28800")

    def test_where_nothing_is_whole_the_highest_rate_named_stands_and_two_listens_agree_on_it(self):
        named = [NO_WATCH, doubtful(28800), {}]                   # and at 57,600 no watch
        self.bench.reads(doubtful(14400), doubtful(12000), again=named * 2)
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 2), text)
        self.assertEqual(self.done()[4::5], ["from 10 s at 57600"] * 2)
        self.assertEqual(self.states()[support.RUN_ID].heard, [28800, 28800])
        self.assertIn("The first 45 seconds gave 28,800 bph with no amplitude. It listens for another", text)

    def test_an_empty_stand_stays_one(self):
        self.bench.reads(NO_WATCH, NO_WATCH)
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.server.failed, self.held(), len(self.first_reads())),
                         ([(support.RUN_ID, "no_rate")], [], 2), text)
        self.assertEqual(self.done(), ["cut from 10 s", "from 10 s", "cut from 20 s", "from 20 s"] * 2)

    def test_a_sound_that_cannot_be_read_again_is_listened_to_again(self):
        self.bench.reads(doubtful(14400), again=["fail"])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 2), text)
        self.assertEqual(self.states()[support.RUN_ID].heard, [14400, 28800])
        self.assertIn("its sound could not be read again", self.bench.log_text())
        self.assertNotIn("stand-in)", text)                       # Timegrapher's own words stay out of the window

    def test_the_bridge_goes_on_asking_for_work_meanwhile(self):
        self.bench.reads(NO_WATCH, again=[WHOLE])
        read_again, begun, may = runs._read_again, threading.Event(), threading.Event()
        meanwhile, awake, claims = [], [], []

        def slowly(*args):
            begun.set()
            meanwhile.append(may.wait(30))
            return read_again(*args)

        def over():
            if begun.is_set() and not may.is_set():
                claims.append(len(self.server.claims))
                if claims[-1] >= claims[0] + 3:
                    awake.append(kept.call_args.args[0])
                    may.set()
            return self.over()

        with mock.patch.object(runs, "_read_again", slowly), mock.patch.object(runs, "awake") as kept:
            code, text = self.run_until(over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 1), text)
        self.assertEqual((meanwhile, awake, runs._again), ([True], [True], {}))


class TestItListensAgain(FirstReadCase):
    """With a Timegrapher that cannot (1.0.1): each read that leaves the rate in doubt is followed by another."""

    def test_a_doubtful_rate_is_listened_to_again_and_the_right_one_is_held(self):
        self.bench.reads(doubtful(14400))
        os.environ["FAKE_TG_CLIPPED"] = "0.02"                    # the noise it began with
        again, end, left = runs.first_read_again, runs.end_first_read, []

        def ended(run):
            left.append(run.first_clipped)
            end(run)

        def then_again(settings, cmd, run):                       # what is left of the one before it
            left.append((runs.running(run), run.first_clipped,
                         list((run.bridge_dir / runs.FIRST_READ_DIR).glob("*")),
                         (run.bridge_dir / runs.FIRST_LIVE_FILE).exists()))
            os.environ["FAKE_TG_CLIPPED"] = "0"
            return again(settings, cmd, run)

        with mock.patch.object(runs, "first_read_again", then_again), \
                mock.patch.object(runs, "end_first_read", ended):
            code, text = self.run_until(self.over)
        self.assertEqual((list(self.server.results), self.server.failed), ([support.RUN_ID], []), text)
        self.assertEqual((self.held(), left), (["28800"], [0.02, (False, None, [], False)]))
        said = [body["summary"] for _, body in self.server.summaries if body.get("summary")]
        self.assertFalse([one for one in (*said, self.server.results[support.RUN_ID])
                          if "first_read_clipped_fraction" in one])
        first, second = self.first_reads()
        self.assertEqual(first, second)                                      # the same again, on Auto
        self.assertNotIn("--bph", second)
        run = self.states()[support.RUN_ID]
        self.assertEqual((run.heard, run.bph, run.broke_off, run.state), ([14400, 28800], 28800, 0, "posted"))
        why = "The first 45 seconds gave 14,400 bph with no amplitude."
        self.assertIn(f"{why} It listens for another 45 seconds, to be sure of the beat rate before it holds "
                      "one.", text)
        self.assertIn("28,800 bph found on listening again. Recording at that rate until the watch stops.", text)
        self.assertIn(f"run {support.RUN_ID}: it listens again (1): {why}", self.bench.log_text())

    def test_a_rate_found_twice_is_held_with_no_amplitude_too(self):
        self.bench.reads(doubtful(18000), NO_WATCH, doubtful(18000))
        code, text = self.run_until(self.over)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["18000"], [], 3), text)
        self.assertIn("18,000 bph found twice. Recording at that rate until the watch stops.", text)

    def test_three_that_all_differ_end_the_test(self):
        self.bench.reads(doubtful(14400), NO_WATCH, doubtful(12000))
        code, text = self.run_until(self.over)
        self.assertEqual((self.server.failed, self.records(), len(self.first_reads())),
                         ([(support.RUN_ID, "no_rate")], [], 3), text)
        self.assertEqual(self.states()[support.RUN_ID].state, "failed")
        self.assertIn("gave no two beat rates alike (14,400 bph, none, 12,000 bph), so there is none to hold. "
                      "Nothing is recording. Check that the watch is wound and on the stand, keep the bench quiet, "
                      "and start the test again.", text)

    def test_what_it_heard_outlives_the_bridge(self):
        self.bench.reads(doubtful(18000), doubtful(18000))
        self.bench.scenario("slow", slow_s=2)
        code, text = self.run_until(lambda: len(self.first_reads()) == 2)
        self.assertEqual((code, self.states()[support.RUN_ID].heard), (130, [18000]), text)
        runs._children.clear()                                               # a new bridge process starts empty
        cli._being_set.clear()
        code, text = self.run_until(self.over)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["18000"], [], 2), text)

    def test_one_that_broke_off_is_not_counted_and_loses_nothing(self):
        self.bench.reads(doubtful(14400), NO_WATCH, {})
        again, before = runs.first_read_again, []

        def then_again(settings, cmd, run):
            before.append(list(run.heard))
            if len(before) == 1:
                self.bench.breaks_off(takes=1)                    # the one that begins now
            return again(settings, cmd, run)

        with mock.patch.object(runs, "first_read_again", then_again):
            code, text = self.run_until(self.over)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 4), text)
        self.assertEqual(before, [[14400], [14400], [14400, None]])
        run = self.states()[support.RUN_ID]
        self.assertEqual((run.heard, run.broke_off), ([14400, None, 28800], 1))

    def test_nor_one_its_microphone_was_set_in_and_it_is_set_as_often_as_ever(self):
        self.bench.microphones(mic_a={"automatic": True, "level_db": 0.0, "watch_dbfs": -12.0})
        settings = config.load_settings()
        settings.device = "wasapi:{mic_a}"
        settings.stations = [{"key": "stand-1", "name": "Stand 1", "device": "wasapi:{mic_a}", "position": "DU"}]
        config.save_settings(settings.check())
        again, finish, reasons, ends = runs.first_read_again, gain.Setting.finish, [], []

        def then_again(settings, cmd, run):
            reasons.append(list(run.heard))
            if len(reasons) == 1:                    # its microphone was set: this one is heard, and doubtful
                self.bench.reads(doubtful(14400), {})
            return again(settings, cmd, run)

        def finished(setting, watch_heard):
            ends.append((setting.takes, setting.lost, setting.how == gain.OFTEN_ENOUGH))
            return finish(setting, watch_heard)

        # With no more than two takes a microphone, a listen that counted as one would leave the third as it is.
        with mock.patch.object(runs, "first_read_again", then_again), mock.patch.object(gain, "AGAIN_AT_MOST", 2), \
                mock.patch.object(gain.Setting, "finish", finished):
            code, text = self.run_until(self.over)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 3), text)
        self.assertEqual((reasons, ends), ([[], [14400]], [(3, 1, False)]))
        self.assertEqual(self.states()[support.RUN_ID].heard, [14400, 28800])


if __name__ == "__main__":
    unittest.main()
