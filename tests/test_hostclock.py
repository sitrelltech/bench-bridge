# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""This computer's own clock, learned from the server's and taken out of a rate (1.2.0; hostclock.py).

One bench computer's clock was found 11.9 ppm fast. Timegrapher corrects a rate for the microphone's
clock against the computer's, so every corrected rate read 1.0 s/d low there, on whichever microphone,
and nothing said so.

The clocks in these tests are made up, and so are the server's answers: no test waits for hours, and
none of them asks what time it really is but for the date.
"""

import json
import os
import random
import socket
import time
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import support
from bench_bridge import backoffice, config, hostclock
from test_power_reserve import PowerReserveCase

ADDED = 11.9 * 0.0864               # what 11.9 ppm is to a rate: 1.03 s/d


def heard(ppm=11.9, hours=8.0, *, from_s=5000.0, ago_h=24.0, steered=0.0, late=()):
    """The ten minutes a computer whose counter runs `ppm` fast has written down over `hours`: its counter at
    `from_s` as they begin, `ago_h` hours ago. `late` are the seconds each answer took, over and over, and
    `steered` how much faster than the counter its time of day goes, in ppm."""
    began, blocks = time.time() - 3600 * ago_h, []
    for n in range(int(hours * 6) + 1):
        passed = 600.0 * n
        at = from_s + passed * (1 + ppm * 1e-6)
        ahead = at - (began + passed) + (late[n % len(late)] if late else 0.02)
        blocks.append([at, ahead, began - from_s + (at - from_s) * steered * 1e-6])
    return blocks


class TestWhatItSays(unittest.TestCase):
    def ppm(self, blocks):
        known = hostclock._work_out(blocks)
        return None if known is None else round(known["ppm"], 1)

    def test_a_clock_that_runs_fast_or_slow(self):
        for ppm in (11.9, -38.0, 0.0):
            known = hostclock._work_out(heard(ppm))
            self.assertAlmostEqual(known["ppm"], ppm, 2)
            self.assertAlmostEqual(known["hours"], 49 / 6, 2)
            self.assertIs(known["steered"], False)

    def test_answers_that_take_their_time_do_not_move_it_far(self):
        rnd = random.Random(1)
        for hours, off in ((5, 0.7), (8, 0.5), (24, 0.2)):
            late = [0.03 + abs(rnd.gauss(0, 0.004)) + (0.2 if rnd.random() < 0.05 else 0) for _ in range(200)]
            self.assertAlmostEqual(hostclock._work_out(heard(hours=hours, late=late))["ppm"], 11.9, delta=off)

    def test_too_little_says_nothing(self):
        self.assertIsNone(self.ppm([]))
        self.assertIsNone(self.ppm(heard(hours=4.7)))
        self.assertEqual(self.ppm(heard(hours=4.9)), 11.9)

    def test_only_time_in_which_the_server_was_heard_counts(self):
        # A `run` closed in the evening and started again in the morning: the network is slower from half
        # past nine on, and nothing longer than an hour is there to say that it was not the clock.
        night = heard(hours=22)
        for late in (0.0, 0.02, 0.04):
            morning = [[at, ahead + (late if n > 3 else 0.0), of_day]
                       for n, (at, ahead, of_day) in enumerate(night[121:129])]
            self.assertIsNone(self.ppm(night[:1] + morning))
            self.assertIsNone(self.ppm(night[:120:20] + morning))
        # Pieces of forty minutes say nothing, however many: a few milliseconds are too much over so short a time.
        pieces = [block for day in range(12)
                  for block in heard(hours=0.7, from_s=60.0 + 500 * day, ago_h=24.0 * (20 - day))]
        self.assertEqual((len(pieces), self.ppm(pieces)), (60, None))

    def test_the_hours_of_several_days_count_together_and_nothing_is_said_between_them(self):
        # Each time the computer starts, its counter starts from nothing.
        days = [heard(hours=2.0, from_s=60.0 + 500 * day, ago_h=24.0 * (5 - day)) for day in range(4)]
        self.assertIsNone(self.ppm(days[0]))
        self.assertEqual(self.ppm([block for day in days for block in day]), 11.9)
        self.assertEqual(self.ppm(days[0] + days[2] + days[3]), 11.9)

    def test_a_computer_that_slept_or_a_server_whose_clock_was_set_spoils_nothing(self):
        slept = heard(hours=4) + [[at, ahead - 3600.0, of_day] for at, ahead, of_day in heard(hours=4, from_s=30000.0)]
        self.assertEqual(self.ppm(slept), 11.9)
        in_the_middle = heard(hours=6)
        for block in in_the_middle[18:]:
            block[1] -= 3600.0
        self.assertEqual(self.ppm(in_the_middle), 11.9)

    def test_one_change_of_the_network_is_not_taken_for_the_clock(self):
        for hours in (5, 6, 8, 24):
            for late in (0.005, 0.015, 0.03, 0.1, 0.45):
                for change in range(1, 6 * hours, 1 if hours < 24 else 5):
                    blocks = heard(hours=hours)
                    for block in blocks[change:]:
                        block[1] += late
                    known = hostclock._work_out(blocks)
                    if known is not None or hours == 24:          # a day of it is always enough
                        self.assertAlmostEqual(known["ppm"], 11.9, delta=0.1, msg=(hours, late, change))

    def test_what_is_not_of_one_mind_is_not_believed(self):
        rnd = random.Random(2)
        self.assertIsNone(self.ppm(heard(late=[rnd.uniform(0, 0.4) for _ in range(49)])))
        self.assertIsNone(self.ppm(heard(5.0, 4) + heard(25.0, 4, from_s=1.0)))         # another at each start
        self.assertIsNone(self.ppm(heard(400.0)))                                       # no clock is so far off

    def test_whether_something_steers_the_time_of_day(self):
        self.assertIs(hostclock._work_out(heard(steered=-11.9))["steered"], True)       # kept right all the time
        now_and_then = heard()
        for block in now_and_then[20:]:
            block[2] -= 0.9                                                             # set right once
        self.assertIs(hostclock._work_out(now_and_then)["steered"], False)


class ClockCase(PowerReserveCase):
    def setUp(self):
        super().setUp()
        os.environ["FAKE_TG_PACE"] = "200"

    def keeps(self, blocks, computer=None) -> None:
        """What this computer has written down so far."""
        self.bench.data.mkdir(parents=True, exist_ok=True)
        (self.bench.data / hostclock.FILE).write_text(json.dumps(
            {"computer": computer or socket.gethostname(), "blocks": blocks}), encoding="utf-8")
        hostclock.forget()


class TestARate(ClockCase):
    def reading(self, *more) -> dict:
        self.server.readings.clear()
        code, text = self.bench.run("read", "3001", "1", *more)
        self.assertEqual(code, 0, text)
        [reading] = self.server.readings.values()
        return {**reading, "said": text}

    def test_a_reading_goes_out_on_true_time_and_says_so(self):
        reading = self.reading()                                  # not known yet
        self.assertEqual((reading["rate_s_per_day"], reading["clock_ppm"]), (4.2, -19.3))
        self.keeps(heard())
        reading = self.reading()
        self.assertAlmostEqual(reading["rate_s_per_day"], 4.2 + ADDED, 2)
        self.assertAlmostEqual(reading["clock_ppm"], -19.3 + 11.9, 2)
        self.assertEqual(reading["clock_source"],
                         "a stored correction for this input; this computer's own clock 11.9 ppm fast")
        self.assertIn("Reading: +5.2 s/d +/-0.8", reading["said"])                      # the bench sees the same
        self.keeps(heard(-11.9))
        reading = self.reading()
        self.assertAlmostEqual(reading["rate_s_per_day"], 4.2 - ADDED, 2)
        self.assertTrue(reading["clock_source"].endswith("; this computer's own clock 11.9 ppm slow"))

    def test_a_recording_was_not_timed_by_this_computer(self):
        self.keeps(heard())
        self.assertEqual(self.reading("--file", "some.wav")["rate_s_per_day"], 4.2)
        os.environ["FAKE_TG_PR_S"] = "1.0"
        self.server.queue.append(support.a_run())
        self.run_until(lambda: bool(self.server.results), 600, "--file", "some.wav")
        self.assertEqual(self.server.results[support.RUN_ID]["hours"][0]["rate_s_per_day"], -6.9)

    def test_a_power_reserve_tests_hours_go_out_on_true_time(self):
        self.keeps(heard())
        os.environ["FAKE_TG_PR_S"] = "1.0"
        self.server.queue.append(support.a_run())
        self.run_until(lambda: bool(self.server.results))
        hours = self.server.results[support.RUN_ID]["hours"]
        self.assertAlmostEqual(hours[0]["rate_s_per_day"], -6.9 + ADDED, 2)
        self.assertIsNone(hours[1]["rate_s_per_day"])             # one with no rate still has none

    def test_what_timegrapher_did_not_correct_is_left_alone(self):
        self.keeps(heard())
        for source in ({"rate_corrected": False}, {}, {"rate_corrected": "yes"}):
            payload = {"rate_s_per_day": 5.9, **source}
            hostclock.correct_reading(payload)
            self.assertEqual(payload, {"rate_s_per_day": 5.9, **source})
        payload = {"rate_corrected": True, "clock_source": "from 4 USB lines in the recording, 0.1 ppm apart"}
        hostclock.correct_reading(payload)                        # no watch was heard: there is no rate
        self.assertEqual(list(payload), ["rate_corrected", "clock_source"])

    def test_the_words_never_get_too_long_for_the_server(self):
        self.keeps(heard())
        payload = {"rate_corrected": True, "rate_s_per_day": 1.0, "clock_source": "x" * 120}
        hostclock.correct_reading(payload)
        self.assertEqual(len(payload["clock_source"]), 120)
        self.assertTrue(payload["clock_source"].endswith("x; this computer's own clock 11.9 ppm fast"))

    def test_where_the_time_of_day_is_steered_only_what_the_counter_timed_is_corrected(self):
        self.keeps(heard(steered=-11.9))
        for source, added in (("from 4 USB lines in the recording, 0.1 ppm apart", ADDED),
                              ("stored for 'A microphone'", 0.0)):
            payload = {"rate_corrected": True, "rate_s_per_day": 1.0, "clock_source": source}
            hostclock.correct_reading(payload)
            self.assertAlmostEqual(payload["rate_s_per_day"], 1.0 + added, 2)
        hours = [{"rate_s_per_day": 1.0}]
        hostclock.correct_hours(hours)
        self.assertEqual(hours, [{"rate_s_per_day": 1.0}])

    def test_hours_of_any_shape_do_no_harm(self):
        self.keeps(heard())
        for hours in (None, "many", [None, "one", {}, {"rate_s_per_day": True}, {"rate_s_per_day": "5"}]):
            before = json.dumps(hours)
            hostclock.correct_hours(hours)
            self.assertEqual(json.dumps(hours), before)

    def test_an_hour_timegrapher_could_not_correct_is_left_alone(self):
        self.keeps(heard())
        hours = [{"rate_s_per_day": 1.0, "caveats": caveats}
                 for caveats in ([{"code": "breaks", "count": 1}, {"code": "clock_unknown"}],
                                 [{"code": "breaks", "count": 1}], [], None, "clock_unknown", ["clock_unknown", None])]
        hostclock.correct_hours(hours)
        self.assertEqual(hours[0]["rate_s_per_day"], 1.0)
        for hour in hours[1:]:
            self.assertAlmostEqual(hour["rate_s_per_day"], 1.0 + ADDED, 2)

    def test_status_says_what_is_known(self):
        self.assertIn("  Clock        how fast this computer's runs is not known yet: `run` learns it from the server "
                      "in 5 hours or more, and until then rates go as Timegrapher gives them\n",
                      self.bench.run("status")[1])
        self.keeps(heard())
        self.assertIn("  Clock        this computer's runs 11.9 ppm fast, so +1.0 s/d is added to a corrected rate (to "
                      "0.0 ppm, from 8 hours)\n", self.bench.run("status")[1])

    def test_what_another_computer_wrote_down_or_long_ago_or_is_damaged_counts_for_nothing(self):
        for blocks, computer in ((heard(), "another-computer"), (heard(ago_h=24 * 100), None), ([[1.0, 2.0]], None),
                                 ([["a", "b", "c"]], None), ([[1.0, 2.0, float("nan")]], None), (7, None)):
            self.keeps(blocks, computer)
            self.assertIsNone(hostclock.error_ppm(by_the_counter=True))
        (self.bench.data / hostclock.FILE).write_bytes(b"\xff{")
        hostclock.forget()
        self.assertEqual(self.reading()["rate_s_per_day"], 4.2)


class TestHowItIsLearned(ClockCase):
    """`run` on a computer whose clock runs 11.9 ppm fast, its hours gone by in no time."""

    def setUp(self):
        super().setUp()
        self.true, self.began, self.asked, self.late = 0.0, datetime.now(timezone.utc), [], random.Random(3)
        of_day = SimpleNamespace(time=lambda: self.began.timestamp() + 0.4 + self.true * (1 + 11.9e-6))
        self.patched = [mock.patch.object(hostclock, "_counter", lambda: 777.0 + self.true * (1 + 11.9e-6)),
                        mock.patch.object(hostclock, "time", of_day),
                        mock.patch.object(backoffice.Client, "health", self._health)]
        for patched in self.patched:
            patched.start()
            self.addCleanup(patched.stop)
        self.answer = lambda: {"timestamp": (self.began + timedelta(seconds=self.true)).isoformat()}
        self.back = lambda: 0.03 + abs(self.late.gauss(0, 0.005))
        self.client = backoffice.Client(self.server.url, support.TOKEN)

    def _health(self, *_):
        self.asked.append(self.true)
        self.true += 0.05                                         # there
        answer = self.answer()
        self.true += self.back()                                  # and back
        if isinstance(answer, Exception):
            raise answer
        return answer

    def goes_on(self, hours, every_s=2.0):
        end = self.true + 3600 * hours
        while self.true < end:
            hostclock.look(self.client)
            self.true += every_s

    def test_it_is_known_after_a_few_hours_of_waiting_for_work(self):
        self.goes_on(4.5)
        self.assertIsNone(hostclock.error_ppm(by_the_counter=True))
        self.goes_on(1)
        self.assertAlmostEqual(hostclock.error_ppm(by_the_counter=False), 11.9, delta=0.5)
        apart = [b - a for a, b in zip(self.asked, self.asked[1:])]
        self.assertTrue(20 <= min(apart) and max(apart) < 23, (min(apart), max(apart)))
        self.assertRegex(self.bench.log_text(), r"this computer's clock runs 1[12]\.\d ppm fast \(to 0\.\d ppm, from "
                                                r"5\.\d hours\): \+1\.0\d s/d is added to a corrected rate")
        # The next start goes on from there, and so does `read` meanwhile.
        kept = json.loads((self.bench.data / hostclock.FILE).read_text("utf-8"))
        self.assertEqual((kept["computer"], len(kept["blocks"]) >= 31), (socket.gethostname(), True))
        hostclock.forget()
        self.assertAlmostEqual(hostclock.error_ppm(by_the_counter=False), 11.9, delta=0.5)

    def test_of_each_ten_minutes_the_quickest_answer_counts(self):
        # One of six comes straight back, and the others whenever they like.
        self.back = lambda: 0.03 if self.late.random() < 1 / 6 else self.late.uniform(0.1, 0.9)
        self.goes_on(8)
        self.assertAlmostEqual(hostclock.error_ppm(by_the_counter=True), 11.9, delta=0.5)

    def test_a_time_with_no_zone_is_the_worlds_and_not_this_computers(self):
        self.assertEqual(hostclock._time("2026-07-01T12:00:00.25"), 1782907200.25)
        self.assertEqual(hostclock._time("2026-07-01T08:00:00.25-04:00"), 1782907200.25)

    def test_no_more_than_a_day_is_kept(self):
        with mock.patch.object(config, "_write_atomic"):
            self.goes_on(30, every_s=21.0)
        self.assertEqual(len(hostclock._blocks), hostclock.KEEP)

    def test_ten_minutes_with_few_answers_say_nothing(self):
        self.goes_on(5, every_s=100.0)
        self.assertEqual((hostclock._blocks, len(self.asked) > 100), ([], True))

    def test_a_server_that_does_not_say_is_asked_again_only_after_ten_minutes(self):
        for answer in ({}, {"timestamp": 5}, {"timestamp": "noon"}, backoffice.Unreachable("away"),
                       backoffice.ServerError(503, "unwell"), RuntimeError("a fault"), ["what"]):
            hostclock.forget()
            self.asked.clear()
            self.answer = lambda answer=answer: answer
            self.goes_on(1)
            self.assertIn(len(self.asked), (6, 7), answer)
        self.assertIn("this computer's clock could not be looked at (RuntimeError: a fault)", self.bench.log_text())

    def test_a_folder_that_cannot_be_written_to_costs_only_the_next_start(self):
        with mock.patch.object(config, "_write_atomic", side_effect=PermissionError(13, "in use")):
            self.goes_on(6)
        self.assertAlmostEqual(hostclock.error_ppm(by_the_counter=True), 11.9, delta=0.5)

    def test_run_asks_while_it_waits_for_work_and_never_with_the_token(self):
        for patched in self.patched:                              # as it is, with the stand-in server
            patched.stop()
        self.server.now = lambda: datetime.now(timezone.utc).isoformat()
        with mock.patch.object(hostclock, "LOOK_S", 0.0):
            code, text = self.bench.run("run", "--polls", "4")
        self.assertEqual(code, 0, text)
        asked = [headers for method, path, headers, _ in self.server.requests if path == "/api/health"]
        self.assertEqual(len(asked), 5)                           # which copy it is, and then every round
        self.assertFalse([headers for headers in asked if "Authorization" in headers])
        self.assertEqual(hostclock._open[1], 4)


if __name__ == "__main__":
    unittest.main()
