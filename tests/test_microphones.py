# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""How the stands' microphones stand, as the shop's server is told (1.1.0; microphones.py).

What these hold:

  * each station's microphone by the station's key: there, missing, switched off, or the computer's
    default; its level and its automatic gain. Never which microphone it is;
  * said as `run` starts, when something changed, at once after a take set one, and again after the
    server was away; and not otherwise;
  * one a test records from is not asked about, and stands as the test's first read left it;
  * a server that does not say it takes them is told nothing, and then Windows is not asked;
  * Windows not answering, answering late, a server that refuses them, or a fault nobody thought of
    costs a line in the log and never a round of `run`.
"""

import json
import os
import sys
import time
import unittest
from unittest import mock

import support
from bench_bridge import backoffice, cli, config, engine, gain, microphones, runs, winmic
from test_gain import InATake
from test_power_reserve import PowerReserveCase

A, B = "wasapi:{mic_a}", "wasapi:{mic_b}"


def row(key="stand-1", state="ready", level_db=0.0, automatic_gain=False) -> dict:
    return {"key": key, "state": state, "level_db": level_db, "automatic_gain": automatic_gain}


class MicrophonesCase(InATake, PowerReserveCase):
    def setUp(self):
        super().setUp()
        self.server.takes_microphones = True
        self.bench.microphones(mic_a={"automatic": False}, mic_b={"level_db": 8.0})
        self.stands(A, B)
        self.asked = []                     # every look's microphones
        look = gain.look
        patched = mock.patch.object(gain, "look", lambda devices: self.asked.append(list(devices)) or look(devices))
        patched.start()
        self.addCleanup(patched.stop)

    def stands(self, *devices) -> None:
        settings = config.load_settings()
        settings.device = devices[0]        # the first stand is where Read from Bench listens
        settings.stations = [{"key": f"stand-{n}", "name": f"Stand {n}", "device": device, "position": "DU"}
                             for n, device in enumerate(devices, 1)]
        config.save_settings(settings.check())

    def rounds(self, *steps, look_s=0.0):
        """Run the bridge for a round, and one more after each of `steps`, done while it waits. It
        looks on every one unless `look_s` says otherwise."""
        left = iter(steps)

        def pause(_seconds):
            step = next(left, None)
            if step is not None:
                step()

        with mock.patch.object(cli, "_pause", pause), mock.patch.object(microphones, "LOOK_S", look_s):
            code, text = self.bench.run("run", "--polls", str(len(steps) + 1))
        self.assertEqual(code, 0, text)
        return text

    def told(self) -> list:
        """What the server was told of the microphones, each time."""
        return [body["microphones"] for body in self.server.microphones]


class TestWhatTheServerIsTold(MicrophonesCase):
    def test_each_stands_state_its_level_and_its_automatic_gain_and_never_which_one_it_is(self):
        self.rounds()
        self.assertEqual(self.server.microphones, [
            {"microphones": [row(), row("stand-2", level_db=8.0, automatic_gain=None)], "sound_crashes": 0}])
        self.assertEqual(self.asked, [[A, B]])                 # all in one go
        for private in ("mic_a", "mic_b", "wasapi"):
            self.assertNotIn(private, self.server.everything_sent())

    def test_every_way_a_microphone_can_stand(self):
        for device, given, expected in (
                (B, {"state": "disabled"}, row("stand-2", "disabled", None, None)),
                (B, {"state": "ready", "no_controls": True}, row("stand-2", "ready", None, None)),
                (B, {"state": "a word of its own"}, row("stand-2", "unknown", None, None)),
                ("wasapi:{unplugged}", {}, row("stand-2", "missing", None, None)),
                ("asio:something else", {}, row("stand-2", "unknown", None, None)),
                ("", {}, row("stand-2", "default", None, None))):
            with self.subTest(device=device, given=given):
                self.bench.microphones(mic_b=given)
                self.stands(A, device)
                self.server.microphones = []
                microphones.forget_told()                      # as a bridge that has just started
                self.rounds()
                self.assertEqual(self.told(), [[row(), expected]])

    def test_it_is_told_again_only_when_something_changed(self):
        def nothing():
            pass

        self.rounds(nothing, nothing, lambda: self.bench.microphones(mic_a={"state": "missing"}), nothing,
                    lambda: self.bench.microphones(mic_a={"state": "ready", "automatic": True}), nothing)
        self.assertEqual([one[0] for one in self.told()],
                         [row(), row(state="missing", level_db=None, automatic_gain=None), row(automatic_gain=True)])
        self.assertEqual(len(self.asked), 7)

    def test_windows_is_asked_every_half_minute_and_not_on_every_round(self):
        self.assertEqual(microphones.LOOK_S, 30.0)
        self.rounds(lambda: self.bench.microphones(mic_a={"state": "missing"}), lambda: None, look_s=30.0)
        self.assertEqual((len(self.asked), len(self.told())), (1, 1))

    def test_a_take_says_at_once_how_it_left_the_microphone(self):
        self.faster()
        self.bench.microphones(mic_a={"level_db": 9.0, "watch_dbfs": -4.0})       # 5 dB over full scale
        self.rounds(lambda: self.server.queue.append(support.a_request()), lambda: None, look_s=30.0)
        self.assertLess(self.level(), 9.0)
        self.assertEqual([one[0]["level_db"] for one in self.told()], [9.0, self.level()])
        self.assertEqual(len(self.server.readings), 1)

    def test_a_server_that_was_away_is_told_again(self):
        self.rounds(lambda: self.server.status_for_claim.append(503), lambda: None, look_s=30.0)
        first, second = self.told()
        self.assertEqual(first, second)

    def test_one_that_could_not_be_told_is_told_at_the_next_look(self):
        self.server.cut_short.append(("/api/v1/bench/microphones", 200))
        self.rounds(lambda: None, lambda: None)
        self.assertEqual(len(self.told()), 1)                  # the first was lost on the way to it

    def test_a_server_that_does_not_ask_is_told_nothing_and_windows_is_not_asked(self):
        self.server.takes_microphones = False
        with mock.patch.object(engine, "crashes", side_effect=AssertionError("asked")):
            self.rounds(lambda: None)
        self.assertEqual((self.server.microphones, self.asked), ([], []))

    def test_one_that_asks_after_an_update_is_told_once_it_is_back(self):
        self.server.takes_microphones = False

        def updated():
            self.server.takes_microphones = True
            self.server.status_for_claim.append(503)

        self.rounds(updated, lambda: None, look_s=30.0)
        self.assertEqual(len(self.told()), 1)

    def test_a_bench_whose_stations_the_server_did_not_take_says_nothing_of_them(self):
        self.server.status_for_stations = 422
        self.rounds(lambda: None)
        self.assertEqual((self.server.microphones, self.asked), ([], []))


class TestWhileATestRecords(MicrophonesCase):
    def setUp(self):
        super().setUp()
        self.faster()
        os.environ["FAKE_TG_PR_S"] = "30"                      # it goes on until it is ended

    def test_its_microphone_is_not_asked_about_and_stands_as_its_first_read_left_it(self):
        self.bench.microphones(mic_a={"level_db": 9.0, "watch_dbfs": -4.0, "automatic": True, "automatic_db": 0.0})
        self.server.queue.append(support.a_run(lift_deg=53.0))
        with mock.patch.object(microphones, "LOOK_S", 0.0):
            self.run_until(lambda: self.records() and self.told()
                           and self.told()[-1][0]["automatic_gain"] is False)
        self.assertLess(self.level(), 9.0)
        self.assertEqual(self.told()[-1][0], row(level_db=self.level()))
        self.asked.clear()
        self.rounds(lambda: None)
        self.assertEqual(self.asked, [[B], [B]])

    def test_nor_between_its_first_read_and_its_recorder(self):
        self.server.queue.append(support.a_run(lift_deg=53.0))
        listens, seen = runs.running, []

        def running(run):
            seen.append((run.first_reading, listens(run)))
            return listens(run)

        with mock.patch.object(microphones, "LOOK_S", 0.0), mock.patch.object(runs, "running", running), \
                mock.patch.object(cli, "_begin_recording", lambda *_: False):    # its first read has ended, and no more
            self.run_until(lambda: seen[-1:] == [(True, False)] and len(self.server.claims) > 3)
            self.asked.clear()
            self.rounds(lambda: None)
        self.assertEqual(self.asked, [[B], [B]])

    def test_one_windows_has_no_id_for_is_known_only_as_long_as_the_test_records(self):
        self.stands("asio:something else", B)
        os.environ["FAKE_TG_PR_S"] = "1"
        self.server.queue.append(support.a_run(lift_deg=53.0))
        with mock.patch.object(microphones, "LOOK_S", 0.0):
            self.run_until(lambda: self.server.results and self.told()[-1][0]["state"] != "ready")
        states = [one[0]["state"] for one in self.told()]
        self.assertEqual([state for n, state in enumerate(states) if states[n - 1:n] != [state]], ["ready", "unknown"])

    def test_one_a_bridge_before_this_one_set_is_there_and_no_more_is_known(self):
        self.server.queue.append(support.a_run(lift_deg=53.0))
        self.run_until(lambda: bool(self.records()))
        microphones.forget_told()
        microphones._known.clear()
        self.server.microphones, self.asked = [], []
        self.rounds()
        self.assertEqual(self.told(), [[row(level_db=None, automatic_gain=None),
                                        row("stand-2", level_db=8.0, automatic_gain=None)]])
        self.assertEqual(self.asked, [[B]])


class TestWindowsSound(MicrophonesCase):
    def crashes(self) -> list:
        return [(body["sound_crashes"], body.get("sound_crashed_s_ago")) for body in self.server.microphones]

    def test_how_often_it_crashed_in_the_last_day_and_how_long_ago(self):
        self.bench.sound_crashed(600, 7200)
        self.rounds(lambda: None)
        [(count, ago)] = self.crashes()
        self.assertEqual(count, 2)
        self.assertTrue(600 <= ago <= 660, ago)

    def test_one_that_ended_a_take_is_told_with_it_and_the_log_is_not_asked_by_the_clock(self):
        asked, ask = [], engine._ask_log
        with mock.patch.object(engine, "_ask_log", lambda: asked.append(1) or ask()):
            self.rounds(lambda: None, lambda: None)
            self.assertEqual(len(asked), 1)

            def breaks_off():
                self.bench.breaks_off(takes=1)
                self.bench.sound_crashed(1)
                self.server.queue.append(support.a_request())

            microphones.forget_told()
            self.server.microphones = []
            self.rounds(breaks_off, lambda: None)
        [none, (count, ago)] = self.crashes()
        self.assertEqual((none, count), ((0, None), 1))
        self.assertLess(ago, 60)

    def test_one_of_more_than_a_day_ago_is_gone(self):
        self.bench.sound_crashed(600)
        kept = mock.patch.object(engine, "KEPT_S", 300)
        self.addCleanup(mock.patch.stopall)
        self.rounds(lambda: None, kept.start)
        self.assertEqual([count for count, _ago in self.crashes()], [1, 0])


class TestTrouble(MicrophonesCase):
    def warnings(self) -> list:
        return [line.split("WARNING", 1)[1].strip(" :") for line in self.bench.log_text().splitlines()
                if "WARNING" in line]

    def test_windows_that_does_not_say_is_unknown_and_the_log_has_it_once(self):
        os.environ["BENCH_BRIDGE_WINMIC_CMD"] = json.dumps([sys.executable, "-c", "print('nothing of use')"])
        self.rounds(lambda: None, lambda: None)
        self.assertEqual(self.told(), [[row("stand-1", "unknown", None, None), row("stand-2", "unknown", None, None)]])
        self.assertEqual(len(self.asked), 3)
        effects = [said for said in self.warnings() if "sound effects" in said]
        self.assertEqual(len(effects), 2)                      # 1.2.0: each stand's, before it is listened to
        [said] = [said for said in self.warnings() if said not in effects]
        self.assertIn("Windows could not be asked how the microphones stand", said)

    def test_what_windows_said_before_does_not_stand_once_it_says_no_more(self):
        def says_no_more():
            os.environ["BENCH_BRIDGE_WINMIC_CMD"] = json.dumps([sys.executable, "-c", "print('nothing of use')"])

        self.rounds(says_no_more)
        self.assertEqual([one[0] for one in self.told()], [row(), row(state="unknown", level_db=None, automatic_gain=None)])

    def test_one_that_answers_late_is_asked_again_only_after_ten_minutes(self):
        self.assertEqual((microphones.SLOW_S, microphones.LATER_S), (3.0, 600.0))
        with mock.patch.object(microphones, "SLOW_S", -1.0):
            self.rounds(lambda: None, lambda: None)
        self.assertEqual((len(self.asked), len(self.told())), (1, 1))

    def test_a_server_that_answers_late_changes_nothing(self):
        clock, late = time.monotonic, [0.0]
        tell = backoffice.Client.microphones

        def takes_its_time(client, *args, **kwargs):
            late[0] += 60.0
            return tell(client, *args, **kwargs)

        with mock.patch.object(backoffice.Client, "microphones", takes_its_time), \
                mock.patch.object(microphones.time, "monotonic", lambda: clock() + late[0]):
            self.rounds(lambda: self.bench.microphones(mic_a={"state": "missing"}), lambda: None)
        self.assertEqual((len(self.asked), len(self.told())), (3, 2))

    def test_a_server_that_refuses_them_is_asked_again_only_after_ten_minutes(self):
        self.server.status_for_microphones = [422]
        self.rounds(lambda: None, lambda: None)
        self.assertEqual((len(self.asked), len(self.told()), len(self.server.claims)), (1, 1, 3))
        with mock.patch.object(microphones, "LATER_S", 0.0):
            microphones.forget_told()
            self.server.status_for_microphones = [422, 422]
            self.rounds(lambda: None, lambda: None, lambda: None)
        self.assertEqual(len(self.told()), 4)                  # twice refused, then taken, and no more
        self.assertEqual(self.warnings(), ["the server did not take how the microphones stand, status 422"])

    def test_a_fault_nobody_thought_of_never_ends_the_bridge(self):
        with mock.patch.object(microphones, "_rows", side_effect=RuntimeError("a fault")):
            self.rounds(lambda: self.server.queue.append(support.a_request()), lambda: None)
        self.assertEqual((len(self.server.readings), self.server.microphones), (1, []))
        self.assertIn("the microphones could not be looked at (RuntimeError: a fault)", self.warnings())


class TestTheLookItself(unittest.TestCase):
    """winmic.py's `look`, with stand-ins for Windows' objects: it is one answer for each, whatever
    any of them does."""

    def look(self, state, *, controls=None, code=0):
        microphone, windows = mock.Mock(), mock.Mock()
        microphone.value.return_value = state
        windows.make.return_value = microphone
        if code:
            refused = OSError("no")
            refused.winerror = code - (1 << 32)
            windows.make.side_effect = refused
        stand = mock.Mock(return_value={"level_db": 1.0}) if controls is None else mock.Mock(side_effect=controls)
        with mock.patch.object(winmic, "_stand", stand), mock.patch.object(winmic, "_automatic_gain"):
            return winmic._look(windows, "an id")

    def test_an_error_or_an_answer_for_fewer_than_were_asked_says_nothing_of_any(self):
        there, other = {"state": "ready", "level_db": 0.0}, "the program that asks Windows answered something else"
        for answer, words in (({"microphones": [there]}, other), ({"microphones": [there, "ready"]}, other), ({}, other),
                              ({"error": "Windows answered 0x80070005", "microphones": [there, there]},
                               "Windows answered 0x80070005")):
            with self.subTest(answer=answer), mock.patch.object(gain, "_ask_windows", lambda *_: answer):
                with self.assertRaises(gain.ControlError) as no:
                    gain.look([A, B])
                self.assertEqual(str(no.exception), words)

    def test_windows_words_for_how_a_microphone_stands(self):
        for state, expected in ((1, {"state": "ready", "level_db": 1.0}), (2, {"state": "disabled"}),
                                (4, {"state": "missing"}), (8, {"state": "missing"}), (3, {"state": "unknown"})):
            with self.subTest(state=state):
                self.assertEqual(self.look(state), expected)

    def test_one_windows_does_not_know_is_missing_and_any_other_refusal_says_nothing_of_it(self):
        self.assertEqual(self.look(1, code=0x80070490), {"state": "missing"})
        self.assertEqual(self.look(1, code=0x80070005), {"state": "unknown"})

    def test_one_that_shows_no_controls_is_there_all_the_same(self):
        self.assertEqual(self.look(1, controls=OSError("no level")), {"state": "ready"})


if __name__ == "__main__":
    unittest.main()
