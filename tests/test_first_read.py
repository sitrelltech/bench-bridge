# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""What settles the beat rate a Power Reserve Test is held at (1.1.0).

Its first read listens for 45 seconds on Auto, and the recorder then holds the rate that read found for
the whole run, up to 80 hours. A noise in the read's first ten seconds can make Timegrapher name a rate
the watch does not beat at, or hear no watch where one runs, and a watch with one side far quieter is
named at half its rate (test_real_timegrapher.py shows the real program doing so).

What these hold:

  * a read that measured the watch whole at a usual rate settles it at once, as it always did;
  * a rate counts only with seconds a day, no more of them than a watch is out by, and most of the beats
    it makes. What a noise names has one of these missing;
  * a rate with no amplitude, a slow one, and none are looked into in the read's own sound: from its 10th
    second, from its 20th, and at twice and at one and a half times the best rate, since a noise or one
    side far quieter makes a watch read as a slower one, even with an amplitude. A faster rate whose
    beats are nearly all there settles it, once none faster still is found from there. One that has only
    some of them is looked for from the 20th second too, and if it is no clearer there the sound tells
    neither rate, unless the watch was measured whole at 18,000 bph or more, as many older ones are;
  * where none is there, a watch measured whole settles it, and so does one rate from all three places
    that is not a slow one, as on a watch Timegrapher finds no amplitude on. No microphone is opened for
    any of it, what records on the other stands goes first, and the bridge goes on asking for work
    meanwhile;
  * where its sound settles nothing, or a Timegrapher before 1.1.0 cannot cut a sound, it is followed by
    another first read, in a take of its own. What two of three agree on is the answer: a rate, which is
    held, or none, which ends the test. A slow rate that is not sure is none, however often it comes, and
    a slow one is not sure with a smaller amplitude than a watch wound up has;
  * one abandoned while its sound is read again is over at once, and another test on its stand starts
    only then;
  * a start again for the microphone's sake, or for a recording that broke off, uses up none of the
    three; and listening again uses up nothing of what the microphone may ask for;
  * what the listens before gave is kept with the run, so a bridge started again goes on from there;
  * the window and the log say why it listens again.
"""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import support
from bench_bridge import backoffice, cli, config, gain, runs, timegrapher
from test_power_reserve import PowerReserveCase



def whole(bph: int = 28800, **over) -> dict:
    """A read that measured a watch whole at this rate."""
    return {"watch_heard": True, "bph": bph, "rate_s_per_day": 5.0, "amplitude_deg": 270.0,
            "beats_found": bph // 240, "beats_expected": bph // 240, **over}


def doubtful(bph: int, **over) -> dict:
    """One that found no amplitude."""
    return whole(bph, **{"amplitude_deg": None, **over})


def no_rate(bph: int) -> dict:
    """A rate that a noise named, so it comes with no seconds a day."""
    return doubtful(bph, rate_s_per_day=None)


WHOLE = whole()
NO_WATCH = {"watch_heard": False, "bph": None, "rate_s_per_day": None, "amplitude_deg": None, "beats_found": 0,
            "beats_expected": None}
HUM = whole(72000)
AS_A_FASTER_ONE = ", as a faster watch can in a noise or with one side hardly heard"


class TestWhatSettlesIt(unittest.TestCase):
    def after(self, *checks, sure=False, others=False):
        """What comes of these reads, one after the other: the rate held or why there is none, how many
        it took, and what was said of each that did not settle it. The last is `sure` or not, or None, and
        so are the `others`."""
        heard, said = [], []
        for n, check in enumerate(checks, 1):
            try:
                return runs.settled({"check": check}, heard, sure if n == len(checks) else others), len(heard), said
            except runs.ListenAgain as exc:
                said.append(str(exc))
            except runs.RunError as exc:
                self.assertEqual(exc.code, "no_rate")
                return str(exc), len(heard), said
        return None, len(heard), said

    def test_a_sure_read_is_enough_and_otherwise_what_two_agree_on(self):
        for rate, sure, reads in (
                (28800, True, [WHOLE]),
                (25200, True, [doubtful(25200)]),
                (28800, True, [doubtful(14400), WHOLE]),
                (28800, True, [NO_WATCH, WHOLE]),
                (28800, True, [HUM, WHOLE]),
                (28800, True, [doubtful(18000), doubtful(21600), WHOLE]),
                (14400, True, [NO_WATCH, whole(14400)]),
                (18000, False, [doubtful(18000), doubtful(18000)]),         # a watch that always reads so
                (18000, False, [whole(18000), whole(18000)]),
                (28800, False, [NO_WATCH, doubtful(28800), doubtful(28800)]),
                (28800, False, [doubtful(28800), doubtful(14400), doubtful(28800)]),
                (21600, False, [whole(21600, rate_s_per_day=1500.0)] * 2)):   # far out, and so it is
            with self.subTest(reads=reads):
                held, listens, said = self.after(*reads, sure=sure)
                self.assertEqual((held, listens, len(said)), (rate, len(reads), len(reads) - 1))

    def test_two_that_gave_none_or_three_that_all_differ_give_no_rate(self):
        none = "Two listens of 45 seconds gave no beat rate to hold: the last "
        for why, reads in (
                (none + "heard no regular beat.", [NO_WATCH, NO_WATCH]),
                (none + "heard no regular beat.", [doubtful(18000), HUM, NO_WATCH]),
                (none + "heard only 72,000 bph, which is what a timing microphone's own hum reads as with no watch "
                        "on the stand.", [NO_WATCH, HUM]),
                # What a noise names, listen after listen.
                (none + "gave 18,000 bph with no rate in seconds a day.", [no_rate(18000), no_rate(18000)]),
                (none + "gave 12,000 bph, 4,317 seconds a day fast.",
                 [no_rate(17280), whole(12000, rate_s_per_day=4317.0)]),
                (none + "gave 43,200 bph, but only 66 of 100 beats that makes.",
                 [doubtful(43200, beats_found=119)] * 2),
                # A slow rate that is not sure is what noises, or a side hardly heard, make of a faster watch.
                (none + f"gave 14,400 bph with no amplitude{AS_A_FASTER_ONE}.", [doubtful(14400)] * 2),
                (none + f"gave 14,400 bph{AS_A_FASTER_ONE}.", [whole(14400)] * 2),
                (none + f"gave 17,280 bph with an amplitude of only 128 degrees{AS_A_FASTER_ONE}.",
                 [NO_WATCH, whole(17280, amplitude_deg=128.4)]),
                ("3 listens of 45 seconds gave no two beat rates alike (18,000 bph, none, 21,600 bph), so there is "
                 "none to hold.", [doubtful(18000), NO_WATCH, doubtful(21600)]),
                ("3 listens of 45 seconds gave no two beat rates alike (18,000 bph, 28,800 bph, 21,600 bph), so "
                 "there is none to hold.", [doubtful(18000), doubtful(28800), doubtful(21600)])):
            with self.subTest(reads=reads):
                self.assertEqual(self.after(*reads)[:2], (why, len(reads)))

    def test_one_whose_sound_left_a_faster_rate_open_gave_none_however_often_it_comes(self):
        # A 36,000 bph one can be read at 24,000 or 18,000 every time, and the look that would show it be cut
        # short, or spoilt by a noise, every time as well.
        none = "Two listens of 45 seconds gave no beat rate to hold: the last "
        for read, words in ((doubtful(24000), "gave 24,000 bph with no amplitude"), (whole(18000), "gave 18,000 bph"),
                            (whole(14400), "gave 14,400 bph")):
            with self.subTest(read=read):
                held, listens, said = self.after(read, read, sure=None, others=None)
                self.assertEqual((held, listens), (f"{none}{words}{AS_A_FASTER_ONE}.", 2))
                self.assertEqual(said, [f"The first 45 seconds {words}{AS_A_FASTER_ONE}."])
        self.assertEqual(self.after(doubtful(24000), WHOLE, sure=True, others=None)[:2], (28800, 2))
        self.assertEqual(self.after(whole(18000), NO_WATCH, others=None)[0], f"{none}heard no regular beat.")

    def test_what_a_rate_lacks(self):
        for over, rate, words in (
                ({}, 28800, ""),
                ({"rate_s_per_day": 1000.0}, 28800, ""),
                ({"rate_s_per_day": -1000.0}, 28800, ""),
                ({"rate_s_per_day": 0}, 28800, ""),
                ({"beats_found": 96}, 28800, ""),                           # of 120
                ({"beats_found": 121}, 28800, ""),
                ({"beats_found": None, "beats_expected": None}, 28800, ""),
                ({"amplitude_deg": None}, 28800, "gave 28,800 bph with no amplitude"),
                ({"amplitude_deg": float("nan")}, 28800, "gave 28,800 bph with no amplitude"),
                ({"amplitude_deg": 120.0}, 28800, ""),                      # one that needs a service
                ({"bph": 18000, "amplitude_deg": 120.0}, 18000, ""),
                ({"bph": 17280, "amplitude_deg": 150.0}, 17280, ""),
                ({"bph": 17280, "amplitude_deg": 149.4}, 17280,
                 "gave 17,280 bph with an amplitude of only 149 degrees"),
                ({"beats_found": 95}, None, "gave 28,800 bph, but only 79 of 100 beats that makes"),
                ({"rate_s_per_day": None}, None, "gave 28,800 bph with no rate in seconds a day"),
                ({"rate_s_per_day": None, "amplitude_deg": None}, None,
                 "gave 28,800 bph with no rate in seconds a day"),
                ({"bph": 18000, "rate_s_per_day": 20521.4}, 18000, "gave 18,000 bph, 20,521 seconds a day fast"),
                ({"bph": 21600, "rate_s_per_day": -7200.0}, 21600, "gave 21,600 bph, 7,200 seconds a day slow"),
                ({"bph": 17280, "rate_s_per_day": -7200.0}, None, "gave 17,280 bph, 7,200 seconds a day slow"),
                (NO_WATCH, None, "heard no regular beat"),
                ({"bph": 200000}, None, "gave no beat rate"),
                (HUM, None, "heard only 72,000 bph, which is what a timing microphone's own hum reads as with no "
                            "watch on the stand")):
            with self.subTest(over=over):
                self.assertEqual(runs._rate_and_doubt({"check": {**WHOLE, **over}}), (rate, words))
        without = {key: value for key, value in WHOLE.items() if key not in ("amplitude_deg", "beats_found")}
        self.assertEqual(runs._rate_and_doubt({"check": without}), (28800, "gave 28,800 bph with no amplitude"))
        self.assertEqual(self.after(doubtful(28800), NO_WATCH)[2],
                         ["The first 45 seconds gave 28,800 bph with no amplitude.",
                          "The next 45 seconds heard no regular beat."])
        self.assertEqual(self.after(whole(18000), doubtful(14400))[2],
                         [f"The first 45 seconds gave 18,000 bph{AS_A_FASTER_ONE}.",
                          f"The next 45 seconds gave 14,400 bph with no amplitude{AS_A_FASTER_ONE}."])

    def test_whose_sound_is_read_again_and_what_stands_where_that_came_to_grief(self):
        run, again = runs.Run(id="run-1", reading_key="run-" + "f" * 32, station="stand-1", position="DU",
                              folder="nowhere", started_at="2026-12-25T08:00:00+00:00"), []

        def gone(*_):
            again.append(True)
            raise SystemExit                                                # ends its thread with no word

        for check, sure, read in ((WHOLE, True, False), (whole(19800), True, False), (whole(18000), None, True),
                                  (whole(14400), None, True), (whole(14400, amplitude_deg=135.0), None, True),
                                  (doubtful(28800), None, True), (NO_WATCH, None, True)):
            with self.subTest(check=check), mock.patch.object(runs, "_read_again", gone):
                document, again[:] = {"check": check}, []
                while True:
                    try:
                        best, said = runs._surest(["timegrapher"], run, document)
                        break
                    except runs.NotYet:
                        time.sleep(0.001)
                runs._again.pop(run.id, None)
                self.assertIs(best, document)
                self.assertEqual((said, bool(again)), (sure, read))


class TestTheBestOfOneSound(unittest.TestCase):
    """runs._read_again, with Timegrapher's answers given here: first the read from the 10th second and from
    the 20th, until one is whole; then the best rate's sound at twice it and at one and a half times it."""

    def test_the_first_that_measured_the_watch_whole_settles_it(self):
        for first, answers in ((NO_WATCH, [WHOLE]), (doubtful(14400), [WHOLE]), (HUM, [whole(21600)]),
                               (NO_WATCH, [doubtful(14400), WHOLE]),
                               (doubtful(28800), [doubtful(12000), whole(25200)])):
            with self.subTest(first=first, answers=answers):
                best, sure, reads = self.read_again(first, answers)
                self.assertEqual((best, sure), (answers[-1], True))
                self.assertEqual(reads, [(None, 10), (None, 20)][:len(answers)])

    def test_a_faster_rate_whose_beats_are_there_is_the_watchs(self):
        half = [doubtful(14400)] * 3
        for reads, looks, held in (
                (half, [WHOLE], 28800),
                (half, [doubtful(28800)], 28800),                           # on a watch with no amplitude as well
                (half, [doubtful(28800, rate_s_per_day=34.0)], 28800),
                (half, [doubtful(28800, beats_found=112)], 28800),          # 93 of 100, and a little more
                # A noise in each of the three places names two thirds of the watch's rate.
                (half, [NO_WATCH, whole(21600)], 21600),
                ([doubtful(12000)] * 3, [NO_WATCH, doubtful(18000)], 18000),
                # Measured whole at half its rate: read once more only for that.
                ([whole(14400)], [doubtful(28800)], 28800),
                # So was one with a side a quarter as loud, but for its amplitude.
                ([whole(14400, amplitude_deg=135.0)] * 3, [doubtful(28800)], 28800),
                ([whole(18000, amplitude_deg=120.0)], [whole(36000)], 36000),
                ([NO_WATCH, whole(14400)], [WHOLE], 28800),
                ([NO_WATCH, NO_WATCH, doubtful(14400)], [WHOLE], 28800)):
            with self.subTest(reads=reads, looks=looks):
                best, sure, asked = self.read_again(reads[0], [*reads[1:], *looks, NO_WATCH, NO_WATCH])
                self.assertEqual((best, sure), (looks[-1], True))
                last = [(bph, 10) for bph in (held, 2 * held, 3 * held // 2) if bph < 72000]
                self.assertEqual(asked[-len(last):], last)                  # and none faster is there

    def test_a_rate_that_was_found_is_looked_on_from_until_none_faster_is(self):
        # A 36,000 one named at a third of its rate has all the beats of 24,000, of 18,000 and of 36,000.
        third = [doubtful(12000)] * 3
        some = doubtful(24000, beats_found=80)
        for reads, looks, best, sure, places in (
                (third, [doubtful(24000), NO_WATCH, whole(36000), NO_WATCH], whole(36000), True,
                 [(24000, 10), (48000, 10), (36000, 10), (54000, 10)]),
                (third, [NO_WATCH, doubtful(18000), doubtful(36000), NO_WATCH], doubtful(36000), True,
                 [(24000, 10), (18000, 10), (36000, 10), (54000, 10)]),
                ([whole(12000)], [doubtful(24000), NO_WATCH, doubtful(36000), NO_WATCH], doubtful(36000), True,
                 [(24000, 10), (48000, 10), (36000, 10), (54000, 10)]),
                # Only some of the beats of the first faster one, and nearly all of the next.
                (third, [some, some, doubtful(18000), NO_WATCH, NO_WATCH], doubtful(18000), True,
                 [(24000, 10), (24000, 20), (18000, 10), (36000, 10), (27000, 10)]),
                # Only some of those of the last one: it can be the watch's as well, so this sound tells no rate.
                (third, [doubtful(24000), NO_WATCH, whole(36000, beats_found=130), NO_WATCH], doubtful(24000), None,
                 [(24000, 10), (48000, 10), (36000, 10), (36000, 20)]),
                # Seconds a day are compared with the rate it was looked for from, not with the first one's.
                (third, [doubtful(24000, rate_s_per_day=25.0), NO_WATCH, whole(36000, rate_s_per_day=45.0), NO_WATCH],
                 whole(36000, rate_s_per_day=45.0), True, [(24000, 10), (48000, 10), (36000, 10), (54000, 10)])):
            with self.subTest(reads=reads, looks=looks):
                stands, said, asked = self.read_again(reads[0], [*reads[1:], *looks])
                self.assertEqual((stands, said), (best, sure))
                self.assertEqual(asked[-len(places):], places)

    def test_and_one_whose_beats_are_not_is_not(self):
        for look in (NO_WATCH, whole(watch_heard=False), whole(rate_s_per_day=-361.5), whole(rate_s_per_day=36.0),
                     whole(beats_found=71),                                 # 59 of 100: every second one, and some
                     whole(19800)):                                         # not the rate it was asked for
            for first, rest, sure in ((whole(14400), [], True), (whole(18000), [], True),
                                      (doubtful(14400), [doubtful(14400)] * 2, False),
                                      (doubtful(25200), [doubtful(25200)] * 2, True)):
                with self.subTest(look=look, first=first):
                    slow, as_asked = first["bph"], look["bph"] == 28800
                    looks = [{**look, "bph": rate if as_asked else look["bph"]} for rate in (2 * slow, 3 * slow // 2)]
                    best, said, asked = self.read_again(first, [*rest, *looks])
                    self.assertEqual((best, said), (first, sure))
                    self.assertEqual(asked[-2:], [(2 * slow, 10), (3 * slow // 2, 10)])

    def test_one_only_some_of_whose_beats_are_is_looked_at_from_the_20th_second_too(self):
        half, some = [doubtful(14400)] * 3, whole(beats_found=105)          # 88 of 100: a noise hid the others
        and_on = [(57600, 10), (43200, 10)]
        for reads, looks, best, sure, places in (
                (half, [some, WHOLE, NO_WATCH, NO_WATCH], WHOLE, True, [(28800, 10), (28800, 20), *and_on]),
                (half, [whole(beats_found=72), doubtful(28800), NO_WATCH, NO_WATCH], doubtful(28800), True,
                 [(28800, 10), (28800, 20), *and_on]),
                # Nor are they there: this sound tells no rate.
                (half, [some, NO_WATCH, NO_WATCH], half[0], None, [(28800, 10), (28800, 20), (21600, 10)]),
                (half, [some, some, NO_WATCH], half[0], None, [(28800, 10), (28800, 20), (21600, 10)]),
                # One with no seconds a day can be the watch as well, and is never taken for it.
                (half, [some, whole(rate_s_per_day=None, beats_found=100), NO_WATCH], half[0], None,
                 [(28800, 10), (28800, 20), (21600, 10)]),
                ([whole(12000)], [whole(24000, rate_s_per_day=None), NO_WATCH, NO_WATCH], whole(12000), None,
                 [(24000, 10), (24000, 20), (18000, 10)]),
                (half, [whole(rate_s_per_day=36.0, beats_found=105), NO_WATCH], half[0], False,
                 [(28800, 10), (21600, 10)]),
                (half, [some, whole(beats_found=111), NO_WATCH], half[0], None,         # 92.5 of 100
                 [(28800, 10), (28800, 20), (21600, 10)]),
                ([whole(12000)], [NO_WATCH, whole(18000, beats_found=66), NO_WATCH], whole(12000), None,
                 [(24000, 10), (18000, 10), (18000, 20)]),
                # But one measured whole at 18,000 bph or more is taken at its word, however wide it swings:
                # many older watches do beat there, and noises make some of the beats of 36,000 bph too.
                ([whole(18000)], [whole(36000, beats_found=110)] * 2 + [NO_WATCH], whole(18000), True,
                 [(36000, 10), (36000, 20), (27000, 10)]),
                ([whole(18000, amplitude_deg=137.0)], [NO_WATCH, whole(27000, beats_found=80), NO_WATCH],
                 whole(18000, amplitude_deg=137.0), True, [(36000, 10), (27000, 10), (27000, 20)]),
                ([NO_WATCH, NO_WATCH, whole(18000)], [whole(36000, beats_found=110)] * 2 + [NO_WATCH],
                 whole(18000), True, [(36000, 10), (36000, 20), (27000, 10)]),
                # Unless nearly all of a faster one's are there.
                ([whole(18000)], [whole(36000, beats_found=110), doubtful(36000), NO_WATCH], doubtful(36000), True,
                 [(36000, 10), (36000, 20), (54000, 10)]),
                # Nor is a slower one taken at it, however wide it swings.
                ([whole(14400)], [some, NO_WATCH, NO_WATCH], whole(14400), None,
                 [(28800, 10), (28800, 20), (21600, 10)]),
                # Nor one that a look found: asked for two thirds of its rate, a watch that swings little is
                # measured whole at it, a 36,000 one of 150 degrees at 24,000 with 224.
                ([whole(12000)], [whole(24000, amplitude_deg=224.0), NO_WATCH, whole(36000, beats_found=130),
                                  NO_WATCH], whole(24000, amplitude_deg=224.0), None,
                 [(24000, 10), (48000, 10), (36000, 10), (36000, 20)]),
                ([doubtful(18000)] * 3, [doubtful(36000, beats_found=127), NO_WATCH, NO_WATCH], doubtful(18000),
                 None, [(36000, 10), (36000, 20), (27000, 10)]),
                # The other faster one can still be the watch's.
                (half, [some, NO_WATCH, whole(21600), NO_WATCH, NO_WATCH], whole(21600), True,
                 [(28800, 10), (28800, 20), (21600, 10), (43200, 10), (32400, 10)]),
                # Hardly any watch beats faster than 36,000, and one that is slower shows some of those beats.
                ([doubtful(25200)] * 3, [doubtful(50400, beats_found=170), NO_WATCH], doubtful(25200), True,
                 [(50400, 10), (37800, 10)])):
            with self.subTest(reads=reads, looks=looks):
                stands, said, asked = self.read_again(reads[0], [*reads[1:], *looks])
                self.assertEqual((stands, said), (best, sure))
                self.assertEqual(asked[-len(places):], places)

    def test_where_none_is_whole_the_highest_rate_named_is_the_best(self):
        none = [NO_WATCH, NO_WATCH]
        for reads, looks, best in (
                ([doubtful(14400), doubtful(28800), doubtful(14400)], none, 1),
                ([doubtful(14400), NO_WATCH, doubtful(12000)], none, 0),
                ([no_rate(18000), doubtful(14400), no_rate(17280)], none, 1),   # with no seconds a day it is none
                ([doubtful(43200, beats_found=119), doubtful(21600), doubtful(21600)], none, 1),
                ([no_rate(18000)] * 3, [], 0),
                ([NO_WATCH] * 3, [], 0),
                ([HUM] * 3, [], 0),
                ([whole(25200, rate_s_per_day=1500.0)] * 3, [], 0)):            # not even looked for at another
            with self.subTest(reads=reads):
                stands, sure, asked = self.read_again(reads[0], [*reads[1:], *looks])
                self.assertEqual((stands, sure, len(asked)), (reads[best], False, 2 + len(looks)))

    def test_one_rate_from_all_three_places_is_enough(self):
        def out_by(*rates, bph=28800):
            return [doubtful(bph, rate_s_per_day=rate) for rate in rates]

        for sure, reads in (
                (True, out_by(5.0, 5.0, 5.0)),
                (True, out_by(5.0, 5.0, 5.0, bph=18000)),
                (True, out_by(-10.0, 20.0, 5.0)),                               # 30 apart
                (True, out_by(1000.0, 1000.0, 1000.0)),
                (False, out_by(-10.0, 21.0, 5.0)),
                (False, out_by(5.0, 5.0, None)),
                (False, [*out_by(5.0, 5.0), doubtful(14400)]),
                (False, [*out_by(5.0, 5.0), NO_WATCH]),
                (False, [NO_WATCH, *out_by(5.0, 5.0)]),
                # A slow one is what noises make of a faster one.
                (False, out_by(5.0, 5.0, 5.0, bph=17280)),
                (False, out_by(5.0, 5.0, 5.0, bph=14400))):
            with self.subTest(reads=reads):
                best, said, asked = self.read_again(reads[0], [*reads[1:], NO_WATCH, NO_WATCH])
                self.assertEqual((said, best["bph"], len(asked)), (sure, max(one["bph"] or 0 for one in reads), 4))

    def test_no_faster_rate_is_tried_than_timegrapher_takes(self):
        for bph, tried in ((36000, [(54000, 10)]), (43200, [(64800, 10)]), (57600, [])):
            with self.subTest(bph=bph):
                self.assertEqual(self.read_again(doubtful(bph), [doubtful(bph)] * 2 + [NO_WATCH])[2][2:], tried)

    def test_one_that_is_not_read_to_the_end_tells_no_rate_and_the_best_is_what_is_said_of_it(self):
        gone = timegrapher.TimegrapherError("it did not finish", "timed_out")
        for first, answers, best in ((doubtful(14400), [gone], doubtful(14400)),
                                     (NO_WATCH, [doubtful(28800), gone], doubtful(28800)),
                                     (doubtful(28800), [doubtful(28800)] * 2 + [gone], doubtful(28800)),
                                     (whole(14400), [gone], whole(14400)),
                                     (doubtful(14400), [doubtful(14400), whole(14400), NO_WATCH, gone], whole(14400)),
                                     (whole(14400), [whole(beats_found=105), gone], whole(14400)),
                                     (whole(14400), [WHOLE, gone], WHOLE),
                                     (doubtful(12000), [doubtful(12000), doubtful(12000), doubtful(24000), NO_WATCH,
                                                        gone], doubtful(24000))):
            with self.subTest(first=first, answers=answers):
                self.assertEqual(self.read_again(first, answers)[:2], (best, None))
        # One that Timegrapher itself measured whole at no slow rate is taken at its word all the same.
        for first, answers, best in ((whole(18000, amplitude_deg=137.0), [gone], whole(18000, amplitude_deg=137.0)),
                                     (whole(18000), [whole(36000, beats_found=110), gone], whole(18000)),
                                     (NO_WATCH, [NO_WATCH, whole(18000), gone], whole(18000))):
            with self.subTest(first=first, answers=answers):
                self.assertEqual(self.read_again(first, answers)[:2], (best, True))

    def test_where_no_sound_can_be_cut_a_watch_measured_whole_is_taken_at_its_word(self):
        # Timegrapher before 1.1.0 has no `excerpt`: there is nothing more to ask it.
        for first, sure in ((whole(18000), True), (whole(14400), True), (doubtful(28800), False), (NO_WATCH, False)):
            with self.subTest(first=first):
                self.assertEqual(self.read_again(first, None), (first, sure, []))

    def read_again(self, first: dict, answers: list | None) -> tuple:
        """What _read_again makes of a first read, and how each reading asked for was. With None no sound
        can be cut."""
        can_cut, answers, reads = answers is not None, list(answers or []), []

        def in_time(timeout):
            # To a millionth: on a computer that was switched on a few minutes ago (now + 300) - now can
            # come to 300.00000000000006.
            self.assertTrue(180 < round(timeout, 6) <= 300, timeout)

        def excerpt(_cmd, sound, out, *, from_s, timeout):
            if not can_cut:
                raise timegrapher.TimegrapherError("unrecognized subcommand", "timegrapher_failed")
            self.assertEqual(sound, "the take")
            in_time(timeout)
            return from_s

        def record(_cmd, folder, *, position, seconds, audio_file, bph, lift, quiet, timeout, behind):
            self.assertEqual((position, seconds, lift, quiet, behind), ("DU", 45, 38.0, True, True))
            in_time(timeout)
            reads.append((bph, audio_file))
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return {"check": answer}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(timegrapher, "excerpt", excerpt), \
                mock.patch.object(timegrapher, "record", record):
            run = runs.Run(id="run-1", reading_key="run-" + "f" * 32, station="stand-1", position="DU", lift=38.0,
                           folder=str(Path(tmp) / "run"), started_at="2026-12-25T08:00:00+00:00")
            best, sure = runs._read_again(["timegrapher"], run, {"take": "the take", "check": first})
            return best["check"], sure, reads


@unittest.skipUnless(sys.platform == "win32", "only Windows is told which goes first")
class TestWhatRecordsGoesFirst(unittest.TestCase):
    """One stand's sound is read again while the others record, and has time to spare; a recording has none."""

    # A Timegrapher that says how Windows was told to treat it.
    SAYS = ("import ctypes, json, sys; from pathlib import Path; k = ctypes.windll.kernel32; "
            "k.GetPriorityClass.argtypes = [ctypes.c_void_p]; said = json.dumps({'class': k.GetPriorityClass(-1)}); "
            "out = sys.argv[1:][sys.argv[1:].index('--out') + 1] if '--out' in sys.argv else ''; "
            "_ = Path(out).write_text(said) if out else None; print(said)")
    BEHIND, NOT_BEHIND = {"class": 0x4000}, {"class": 0x20}     # below normal, and normal

    def test_a_sound_is_read_behind_the_other_programs_and_a_recording_never(self):
        # Not even where the bridge is itself behind them, as one started by the task scheduler is: what a
        # program like that starts goes there too, unless it is told otherwise.
        kernel32, this = ctypes.WinDLL("kernel32"), ctypes.c_void_p(-1)
        kernel32.GetPriorityClass.argtypes = [ctypes.c_void_p]
        kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.addCleanup(kernel32.SetPriorityClass, this, kernel32.GetPriorityClass(this))
        self.assertTrue(kernel32.SetPriorityClass(this, self.BEHIND["class"]))
        cmd, take = [sys.executable, "-c", self.SAYS], {"position": "DU", "seconds": 45, "quiet": True}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertEqual(json.loads(subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout), self.BEHIND)
            self.assertEqual(timegrapher.record(cmd, folder / "take", **take), self.NOT_BEHIND)
            with open(folder / "said", "wb") as said:
                self.assertEqual(runs._spawn(cmd, said, subprocess.DEVNULL).wait(60), 0)
            self.assertEqual(json.loads((folder / "said").read_text()), self.NOT_BEHIND)
            sound = {**take, "audio_file": "sound.flac", "behind": True}
            self.assertEqual(timegrapher.record(cmd, folder / "again", **sound), self.BEHIND)
            cut = timegrapher.excerpt(cmd, "sound.flac", folder / "cut.flac", from_s=10, timeout=60)
            self.assertEqual(json.loads(Path(cut).read_text()), self.BEHIND)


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

    NONE_FASTER = ["from 10 s at 57600", "from 10 s at 43200"]     # asked for too, once 28,800 is found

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
        kept = self.awake_calls[self.awake_calls.index(True):]    # and the computer never let go in between
        self.assertNotIn(False, kept[:len(kept) - kept[::-1].index(True)], kept)

    def test_a_noise_that_went_on_is_left_out_too(self):
        self.bench.reads(NO_WATCH, again=[doubtful(14400), WHOLE])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 1), text)
        self.assertEqual(self.done(), ["cut from 10 s", "from 10 s", "cut from 20 s", "from 20 s"])

    def test_a_watch_named_at_half_its_rate_is_read_at_twice_that(self):
        self.bench.reads(doubtful(14400), again=[doubtful(14400), NO_WATCH, WHOLE])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 1), text)
        self.assertEqual(self.done()[-3:], ["from 10 s at 28800", *self.NONE_FASTER])

    def test_one_whose_beats_a_noise_hid_there_is_read_at_it_from_another_place(self):
        self.bench.reads(doubtful(14400), again=[doubtful(14400), doubtful(14400),
                                                 doubtful(28800, beats_found=105), WHOLE])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 1), text)
        self.assertEqual(self.done()[-4:], ["from 10 s at 28800", "from 20 s at 28800", *self.NONE_FASTER])
        self.assertIn(f"run {support.RUN_ID}: its sound has 88 of 100 beats of 28,800 bph from its second 10 on",
                      self.bench.log_text())

    def test_one_heard_from_one_side_alone_is_held_at_no_rate(self):
        half = whole(14400, amplitude_deg=135.0)
        self.bench.reads(half, half, again=[half, half, NO_WATCH, NO_WATCH] * 2)
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())),
                         ([], [(support.RUN_ID, "no_rate")], 2), text)
        self.assertEqual(self.states()[support.RUN_ID].heard, [None, None])
        gave = f"gave 14,400 bph with an amplitude of only 135 degrees{AS_A_FASTER_ONE}."
        self.assertIn(f"The first 45 seconds {gave} It listens for another", text)
        self.assertIn(f"Two listens of 45 seconds gave no beat rate to hold: the last {gave} Nothing is recording. "
                      "Check that the watch is wound, seat it on the stand again, keep the bench quiet, and start "
                      "the test again.", text)

    def test_one_measured_whole_at_half_its_rate_is_too(self):
        self.bench.reads(whole(14400), again=[doubtful(28800)])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 1), text)
        self.assertEqual(self.done(), ["cut from 10 s", "from 10 s at 28800", *self.NONE_FASTER])
        for said in ("its first read gave 14,400 bph, which a faster watch can be read as; its sound is read again",
                     "its sound has the beats of 28,800 bph, not only of 14,400"):
            self.assertIn(f"run {support.RUN_ID}: {said}", self.bench.log_text())

    def test_a_watch_that_truly_is_slow_is_held_at_its_own(self):
        self.bench.reads(whole(14400), again=[NO_WATCH, NO_WATCH])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["14400"], [], 1), text)
        self.assertEqual(len(self.done()), 3)

    def test_where_nothing_is_whole_the_highest_rate_named_stands_and_two_listens_agree_on_it(self):
        named = [NO_WATCH, doubtful(28800), NO_WATCH, NO_WATCH]   # and at 57,600 and 43,200 no watch
        self.bench.reads(doubtful(14400), doubtful(12000), again=named * 2)
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 2), text)
        self.assertEqual(self.done()[4:6] + self.done()[10:],
                         ["from 10 s at 57600", "from 10 s at 43200"] * 2)
        self.assertEqual(self.states()[support.RUN_ID].heard, [28800, 28800])
        self.assertIn("The first 45 seconds gave 28,800 bph with no amplitude. It listens for another", text)

    def test_a_rate_its_sound_gives_from_all_three_places_is_held_with_no_other_listen(self):
        self.bench.reads(doubtful(25200), again=[doubtful(25200), doubtful(25200), NO_WATCH, NO_WATCH])
        code, text = self.run_until(self.over, 3000)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["25200"], [], 1), text)
        self.assertEqual(self.done()[-1], "from 10 s at 37800")
        self.assertIn("25,200 bph found in the first 45 seconds. Recording at that rate until the watch stops.", text)
        self.assertIn(f"run {support.RUN_ID}: its sound gives 25,200 bph from all three places",
                      self.bench.log_text())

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
        self.assertEqual(self.states()[support.RUN_ID].heard, [None, 28800])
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

    def test_one_abandoned_meanwhile_is_over_at_once_and_records_nothing(self):
        self.bench.reads(NO_WATCH)
        read_again, meanwhile = runs._read_again, []

        def slowly(*args):
            self.server.abandoned.add(support.RUN_ID)
            ends = time.monotonic() + 30
            while self.states()[support.RUN_ID].active and time.monotonic() < ends:
                time.sleep(0.02)
            meanwhile.append(self.states()[support.RUN_ID].state)
            return read_again(*args)

        with mock.patch.object(runs, "_read_again", slowly):
            code, text = self.run_until(lambda: bool(meanwhile), 3000)
            for thread in threading.enumerate():
                if thread.name == "read again":
                    thread.join(30)
        self.assertEqual((meanwhile, self.records(), self.server.failed), (["abandoned"], [], []), text)
        self.assertEqual(runs._again, {})
        self.assertIn("ended from the shop's server. The sound stays on this computer.", text)


class TestTheNextOnItsStand(FirstReadCase):
    """Staff abandon a test at its first read and start another on the same stand at once. Whatever the first
    is at, it is over before the other listens: two recordings on one microphone would be of one watch, and
    the other's microphone would not be set."""

    def handed_over(self, when) -> None:
        """The next one comes in the first round in which `when` says so."""
        other, claim, start, stood = "99999999-9999-4999-8999-999999999999", backoffice.Client.claim, runs.start, []

        def claims(client, **how):
            if self.states() and support.RUN_ID not in self.server.abandoned and when():
                self.server.abandoned.add(support.RUN_ID)
                self.server.queue.append(support.a_run(id=other, reading_key="run-" + "9" * 32))
            return claim(client, **how)

        def starts(settings, cmd, asked, **how):
            stood.append([run.state for run in self.states().values()])
            return start(settings, cmd, asked, **how)

        with mock.patch.object(backoffice.Client, "claim", claims), mock.patch.object(runs, "start", starts):
            code, text = self.run_until(self.over, 3000)
        self.assertEqual((stood, self.server.failed), ([[], ["abandoned"]], []), text)
        self.assertEqual({one: run.state for one, run in self.states().items()},
                         {support.RUN_ID: "abandoned", other: "posted"}, text)
        self.assertEqual(len(self.records()), 1, text)

    def once(self, it_holds) -> bool:
        ends = time.monotonic() + 30
        while not it_holds() and time.monotonic() < ends:
            time.sleep(0.01)
        return it_holds()

    def test_its_read_has_just_ended(self):
        self.handed_over(lambda: self.once(lambda: not runs.running(self.states()[support.RUN_ID])))

    def test_its_microphone_has_just_been_set(self):
        self.bench.microphones(mic_a={"automatic": True, "level_db": 0.0, "watch_dbfs": -12.0})
        settings = config.load_settings()
        settings.device = "wasapi:{mic_a}"
        settings.stations = [{"key": "stand-1", "name": "Stand 1", "device": "wasapi:{mic_a}", "position": "DU"}]
        config.save_settings(settings.check())
        os.environ["FAKE_TG_PACE"] = "2"                          # it listens for 10 seconds, so it is at it still

        def just_set() -> bool:
            held = self.once(lambda: cli._being_set[support.RUN_ID].again)
            self.bench.pauses.append(5.0)                         # and may be opened again by now
            os.environ["FAKE_TG_PACE"] = "20"                     # and the next one's for its usual one
            return held

        self.handed_over(just_set)

    def test_its_sound_is_being_read_again(self):
        os.environ["FAKE_TG_VERSION"] = "1.2.0"
        self.bench.reads(NO_WATCH, {})                            # the second is the next one's
        read_again, may = runs._read_again, threading.Event()

        def slowly(*args):
            may.wait(30)
            return read_again(*args)

        with mock.patch.object(runs, "_read_again", slowly):
            try:
                self.handed_over(lambda: support.RUN_ID in runs._again)
                self.assertEqual(runs._again, {})
            finally:
                may.set()
                self.once(lambda: not any(thread.name == "read again" for thread in threading.enumerate()))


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
        self.assertEqual((run.heard, run.bph, run.broke_off, run.state), ([None, 28800], 28800, 0, "posted"))
        why = f"The first 45 seconds gave 14,400 bph with no amplitude{AS_A_FASTER_ONE}."
        self.assertIn(f"{why} It listens for another 45 seconds, to be sure of the beat rate before it holds "
                      "one.", text)
        self.assertIn("28,800 bph found on listening again. Recording at that rate until the watch stops.", text)
        self.assertIn(f"run {support.RUN_ID}: it listens again (1): {why}", self.bench.log_text())

    def test_a_rate_found_twice_is_held_with_no_amplitude_too(self):
        self.bench.reads(doubtful(18000), NO_WATCH, doubtful(18000))
        code, text = self.run_until(self.over)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["18000"], [], 3), text)
        self.assertIn("18,000 bph found twice. Recording at that rate until the watch stops.", text)

    def test_the_server_is_told_of_it_only_while_it_listens(self):
        # Between two listens it is asked about it only where something else was handed over, which can be
        # for its stand (TestTheNextOnItsStand): in every round, it would be told nothing new.
        self.bench.reads(doubtful(18000), NO_WATCH, doubtful(18000))
        listens, summary, now, told = runs.listens, backoffice.Client.run_summary, {}, []

        def asked(run):
            now[run.id] = listens(run)
            return now[run.id]

        def tells(client, rid, *args, **how):
            told.append(now[rid])
            return summary(client, rid, *args, **how)

        with mock.patch.object(runs, "listens", asked), mock.patch.object(backoffice.Client, "run_summary", tells):
            code, text = self.run_until(self.over)
        self.assertEqual((self.held(), len(self.first_reads()), set(told)), (["18000"], 3, {True}), text)

    def test_three_that_all_differ_end_the_test(self):
        self.bench.reads(doubtful(18000), NO_WATCH, doubtful(21600))
        code, text = self.run_until(self.over)
        self.assertEqual((self.server.failed, self.records(), len(self.first_reads())),
                         ([(support.RUN_ID, "no_rate")], [], 3), text)
        self.assertEqual(self.states()[support.RUN_ID].state, "failed")
        self.assertIn("gave no two beat rates alike (18,000 bph, none, 21,600 bph), so there is none to hold. "
                      "Nothing is recording. Check that the watch is wound, seat it on the stand again, keep the "
                      "bench quiet, and start the test again.", text)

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
        self.bench.reads(doubtful(18000), NO_WATCH, {})
        again, before = runs.first_read_again, []

        def then_again(settings, cmd, run):
            before.append(list(run.heard))
            if len(before) == 1:
                self.bench.breaks_off(takes=1)                    # the one that begins now
            return again(settings, cmd, run)

        with mock.patch.object(runs, "first_read_again", then_again):
            code, text = self.run_until(self.over)
        self.assertEqual((self.held(), self.server.failed, len(self.first_reads())), (["28800"], [], 4), text)
        self.assertEqual(before, [[18000], [18000], [18000, None]])
        run = self.states()[support.RUN_ID]
        self.assertEqual((run.heard, run.broke_off), ([18000, None, 28800], 1))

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
        self.assertEqual((reasons, ends), ([[], [None]], [(3, 1, False)]))
        self.assertEqual(self.states()[support.RUN_ID].heard, [None, 28800])


if __name__ == "__main__":
    unittest.main()
