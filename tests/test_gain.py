# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""The microphone is set as a take begins, so that the watch does not clip (1.0.0).

What these hold:

  * the automatic gain goes off first and alone, then the level is turned down as far as the
    take's own sound asks for; a level that is right is left as it was;
  * what was taken for a loud watch is given back for a quiet one, and never more than that: no
    microphone is turned up past where the bridge found it, or where a person has set it since;
  * a take in which anything was changed is started again, so the one that is read is of one
    loudness from its first second; one that needed nothing is the only one, and opens the
    microphone once, as ever;
  * nothing is changed after the seconds Timegrapher leaves out of its reading, and a take is not
    started again for ever;
  * a knock changes nothing; a watch put on late, or handled at first, is still set for; and a
    level moved in a take that heard no watch goes back to where it was found, unless someone
    else has set it since;
  * nothing here stops a take or is raised: a driver that hangs or refuses, a microphone that is
    not there, sound that cannot be read, someone at the level meanwhile. A change whose answer
    was lost is not taken for none, and a level the bridge took down stays known as its doing,
    whatever became of the answer or of the bridge. The default input is never touched;
  * while it is being set, the live view and a test's summary do not say that the sound clips;
  * a Power Reserve Test's microphone is set during its first read, never while one records from
    it, or may; and what the test is told of that read's clipping is how it ended;
  * `bench-bridge gain off` stops all of it, and stays off through a new setup;
  * the program that asks Windows does the three things it is for and no others.

The microphones are made up (fake_winmic.py): no test touches a real one.
"""

import contextlib
import json
import os
import random
import shutil
import struct
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import fake_winmic
import support
from bench_bridge import cli, config, gain, runs, timegrapher, winmic
from test_power_reserve import PowerReserveCase

A, B = "wasapi:{mic_a}", "wasapi:{mic_b}"


class GainCase(unittest.TestCase):
    def setUp(self):
        self.bench = support.Bench()
        self.bench.__enter__()
        self.addCleanup(self.bench.__exit__, None, None, None)

    def take(self, seconds=80, heard=True, then=(), device=A, over=0.0, **microphone):
        """A reading driven by hand: a look after each quarter second of a take's sound, and a new
        take each time it is to start again. `then` is what changes about the microphone meanwhile,
        as (second, changes), the seconds counted over all of them; Windows takes `over` seconds
        over each change it is asked for. self.levels are the changes of its level, as (take, its
        own second, level), and self.touched the takes it changed anything in; of each take that
        started again self.changes is what was said, self.notes what the log was told, and
        self.lasted its seconds."""
        self.bench.microphones(mic_a=microphone)
        self.readings = getattr(self, "readings", 0) + 1
        folder = self.bench.root / f"reading {self.readings}"
        setting = gain.Setting(device, folder, seconds, "Stand 1's microphone")
        self.levels, self.touched, self.changes, self.notes, self.lasted, then = [], set(), [], [], [], list(then)
        clock, second, ask = 0.0, 0.0, gain._ask_windows

        def records():
            nonlocal clock, second
            while then and then[0][0] <= clock:
                self.bench.microphones(mic_a=then.pop(0)[1])
            file.write(fake_winmic.sound(self.bench.microphone("mic_a"), 0.25))
            file.flush()
            clock, second = clock + 0.25, second + 0.25

        def asked(*args):
            for _ in range(0 if args[0] == "read" else round(4 * over)):
                records()
            return ask(*args)

        with mock.patch.object(gain, "_ask_windows", asked):
            while not self.lasted or setting.again:
                take, second, more = folder / f"take {setting.takes + 1}", 0.0, True
                setting._ready()
                take.mkdir(parents=True)
                with open(take / gain.SOUND_FILE, "wb") as file:
                    file.write(fake_winmic.WAV_HEAD)
                    while more and second < seconds:
                        records()
                        before = self.bench.microphone("mic_a")
                        more = not setting.how and setting.look()
                        if self.level() != before["level_db"]:
                            self.levels.append((setting.takes, second, self.level()))
                        if self.bench.microphone("mic_a") != before:
                            self.touched.add(setting.takes)
                self.lasted.append(second)
                if setting.again:
                    self.changes.append(setting.changes())
                    self.notes.append(setting.note())
        return setting.finish(heard)

    def level(self, name="mic_a"):
        return self.bench.microphone(name)["level_db"]


class TestTheRule(GainCase):
    def test_a_level_that_is_right_is_left_as_it_was(self):
        done = self.take(level_db=3.0, watch_dbfs=-12.0)
        self.assertEqual((done.how, done.takes, self.level(), self.levels), (gain.SET, 1, 3.0, []))
        self.assertGreater(done.listens, 5)                       # to the end of the seconds it has
        self.assertEqual(done.words(), "")

    def test_a_watch_that_clips_is_turned_down_until_it_does_not(self):
        done = self.take(level_db=23.0, watch_dbfs=-15.0)         # 8 dB over full scale
        # 23 clips, and goes 12 dB down; 11 is hot at -4 dBFS, and goes to -10 exactly.
        self.assertEqual([(take, level) for take, _, level in self.levels], [(1, 11.0), (1, 5.0)])
        self.assertLess(self.levels[-1][1], 6)
        # Then once more from the start, and that take is right as it is.
        self.assertEqual(self.changes, ["level down 18 dB to 5 dB"])
        self.assertEqual((done.how, done.takes, done.clips, round(done.peak, 1)), (gain.SET, 2, False, -10.0))
        self.assertEqual(done.words(), "")
        self.assertIn("Stand 1's microphone: set; level 5 dB; ", done.note())

    def test_the_automatic_gain_goes_off_first_and_alone(self):
        asked, ask = [], gain._ask_windows
        with mock.patch.object(gain, "_ask_windows", lambda *args: asked.append(args) or ask(*args)):
            done = self.take(automatic=True, automatic_db=30.0, level_db=0.0, watch_dbfs=-14.0, lowest_db=0.0)
        self.assertEqual(asked, [("read", "{mic_a}"), ("automatic-off", "{mic_a}"),    # and no level at all
                                 ("read", "{mic_a}")])                                  # each take looks
        self.assertEqual((done.how, done.takes, self.changes), (gain.SET, 2, ["automatic gain off"]))
        self.assertIs(self.bench.microphone("mic_a")["automatic"], False)

    def test_a_quiet_watch_is_never_turned_up_past_where_the_microphone_was_found(self):
        done = self.take(automatic=True, automatic_db=30.0, level_db=0.0, watch_dbfs=-35.0)
        self.assertEqual((done.how, self.changes, self.levels), (gain.QUIET, ["automatic gain off"], []))
        self.assertEqual(done.words(), "Stand 1's microphone: The first seconds were quiet, and the bridge turns "
                                       "no level up past where it found it.")
        self.assertEqual(self.take(heard=False, watch_dbfs=None).words(), "")        # an empty stand is quiet too
        self.assertEqual((self.levels, gain._levels()), ([], {}))

    def test_what_a_loud_watch_took_a_quiet_one_gets_back_and_no_more(self):
        self.take(level_db=20.0, watch_dbfs=-4.0)
        self.assertEqual((self.level(), gain._levels()), (-4.0, {A: {"found_db": 20.0, "left_db": -4.0}}))
        self.take(watch_dbfs=-5.0)                                # the next as loud needs nothing
        self.assertEqual((self.levels, self.level()), ([], -4.0))
        done = self.take(watch_dbfs=-15.0)                        # nor does one 19 dB under full scale
        self.assertEqual((self.levels, round(done.peak, 1)), ([], -19.0))
        done = self.take(watch_dbfs=-27.0)                        # 31 under it: up, as far as it needs
        self.assertEqual((done.how, round(done.peak, 1), self.changes), (gain.SET, -10.0, ["level up 21 dB to 17 dB"]))
        self.assertEqual(gain._levels(), {A: {"found_db": 20.0, "left_db": 17.0}})
        self.take(watch_dbfs=-4.0)
        self.assertEqual(gain._levels(), {A: {"found_db": 20.0, "left_db": -7.0}})
        done = self.take(watch_dbfs=-60.0)                        # and never more than was taken
        self.assertEqual((done.how, self.level(), len(self.levels), gain._levels()), (gain.QUIET, 20.0, 1, {}))

    def test_a_level_a_person_sets_is_where_it_is_found_from_then_on(self):
        self.take(level_db=14.0, watch_dbfs=-4.0)
        done = self.take(level_db=3.0, watch_dbfs=-60.0)
        self.assertEqual((done.how, self.levels, self.level()), (gain.QUIET, [], 3.0))
        self.take(level_db=20.0, watch_dbfs=-4.0)
        self.assertEqual(gain._levels(), {A: {"found_db": 20.0, "left_db": -4.0}})

    def test_what_was_taken_is_kept_for_each_microphone_and_outlives_a_file_that_is_not_there(self):
        self.take(level_db=14.0, watch_dbfs=-4.0)
        self.bench.microphones(mic_b={"level_db": 10.0})
        gain._keep(B, 10.0, -2.0)
        self.assertEqual(gain._levels(), {A: {"found_db": 14.0, "left_db": -6.0}, B: {"found_db": 10.0, "left_db": -2.0}})
        gain._keep(B, 10.0, 10.0)                                 # all of it given back
        self.assertEqual((list(gain._levels()), gain.found_at(A, -6.0), gain.found_at(B, -2.0)), ([A], 14.0, -2.0))
        # A driver gives a level back a little off; what is further off was set by a person.
        self.assertEqual((gain.found_at(A, -5.96), gain.found_at(A, -5.8)), (14.0, -5.8))
        # Held by another program for an instant: read again. For good, or damaged: found where it was left,
        # and the others' stay.
        read, held = Path.read_text, [1, 1]
        with mock.patch.object(gain.time, "sleep") as waited, mock.patch.object(Path, "read_text", lambda *args: (
                held and held.pop() and (_ for _ in ()).throw(PermissionError(13, "busy")), read(*args))[1]):
            self.assertEqual((gain.found_at(A, -6.0), held), (14.0, []))
        self.assertEqual(waited.call_args_list, 2 * [mock.call(gain.HELD_S)])
        with mock.patch.object(gain, "HELD_S", 0), \
                mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "busy")):
            self.assertEqual(gain.found_at(A, -6.0), -6.0)
            with self.assertLogs("bench_bridge", "WARNING") as logged:
                gain._keep(B, 10.0, -2.0)
            self.assertIn("a microphone was turned from 10 dB to -2 dB, and that could not be written down "
                          "(PermissionError)", logged.output[0])
        self.assertEqual(list(gain._levels()), [A])
        for damaged in ("", "[1]", '{"%s": 5}' % A, '{"%s": {"found_db": "loud", "left_db": -6}}' % A):
            gain._levels_path().write_text(damaged, encoding="utf-8")
            self.assertEqual(gain.found_at(A, -6.0), -6.0, damaged)
            gain._keep(B, 10.0, -2.0)
            self.assertEqual(gain.found_at(B, -2.0), 10.0, damaged)

    def test_what_was_taken_is_looked_up_with_no_other_stand_writing_it_down(self):
        # On Windows the file cannot be read at the instant it is replaced: 14 dB would be forgotten for good.
        gain._keep(A, 14.0, 2.0)
        found = []
        looks = threading.Thread(target=lambda: found.append(gain.found_at(A, 2.0)), daemon=True)
        with gain._levels_kept:                                   # as _keep holds it, for another stand
            looks.start()
            looks.join(0.3)
            self.assertEqual(found, [])
        looks.join(20)
        self.assertEqual(found, [14.0])

    def test_two_stands_that_write_it_down_at_once_do_not_write_over_each_other(self):
        # Each writes the whole file: one that read it before the other wrote would take the other's out again.
        read = gain._levels
        with mock.patch.object(gain, "_levels", lambda: (read(), time.sleep(0.3))[0]):
            stands = [threading.Thread(target=gain._keep, args=(mic, 14.0, 2.0), daemon=True) for mic in (A, B)]
            for stand in stands:
                stand.start()
            for stand in stands:
                stand.join(20)
        self.assertEqual([gain.found_at(mic, 2.0) for mic in (A, B)], [14.0, 14.0])

    def test_nothing_is_changed_once_the_reading_is_near(self):
        # Timegrapher reads from 20 seconds on, or from half of a shorter take.
        for seconds, until in ((80, 20), (45, 20), (30, 15), (20, 10)):
            done = self.take(seconds=seconds, level_db=0.0, watch_dbfs=-12.0,
                             then=[(until - 1, {"watch_dbfs": 20.0})])     # it begins to clip just before
            self.assertEqual((self.levels, done.how, done.takes, self.level()), ([], gain.SET, 1, 0.0), seconds)

    def test_one_changed_as_the_time_runs_out_is_listened_to_in_the_next_take(self):
        done = self.take(level_db=0.0, watch_dbfs=-12.0, then=[(15.5, {"watch_dbfs": 2.0})])
        self.assertEqual((done.how, done.takes, self.level(), len(self.changes)), (gain.SET, 2, -12.0, 1))

    def test_a_take_is_not_started_again_for_ever(self):
        # A bench where the loudness keeps changing: after the third time the next take stands.
        done = self.take(level_db=0.0, watch_dbfs=5.0, then=[(5.0, {"watch_dbfs": -40.0}), (10.0, {"watch_dbfs": 5.0})])
        self.assertEqual((done.how, done.takes, len(self.changes)), (gain.OFTEN_ENOUGH, gain.AGAIN_AT_MOST + 1, 3))
        self.assertEqual((done.listens, done.settling, done.words()), (0, False, ""))

    def test_a_take_that_broke_off_is_not_counted_and_undoes_nothing(self):
        """Three takes in a row that end with an error leave the next as many to be set in as the first had."""
        self.bench.microphones(mic_a={"level_db": 23.0, "watch_dbfs": -15.0})
        folder = self.bench.root / "a take"
        setting = gain.Setting(A, folder, 80, "Stand 1's microphone")
        for broken in range(1, gain.AGAIN_AT_MOST + 1):
            setting._ready()
            self.assertEqual(setting.how, "")
            if broken == 1:                                       # the first breaks off as its level was changed
                (folder / "take 1").mkdir(parents=True)
                (folder / "take 1" / gain.SOUND_FILE).write_bytes(
                    fake_winmic.WAV_HEAD + fake_winmic.sound(self.bench.microphone("mic_a"), 5.0))
                self.assertTrue(setting.look())
                self.assertEqual((self.level(), setting.changes()), (11.0, "level down 12 dB to 11 dB"))
            with self.assertLogs("bench_bridge", "INFO") if broken == 1 else contextlib.nullcontext() as said:
                setting.take_lost()
            if broken == 1:
                self.assertIn("level down 12 dB to 11 dB", said.output[0])
                self.assertTrue(said.output[0].endswith("; the take came to nothing"))
            self.assertEqual((setting.lost, self.level()), (broken, 11.0))        # nothing is put back
        setting._ready()                                          # and this one is set as a first one is
        self.assertEqual((setting.takes, setting.how, setting.changed), (4, "", False))
        setting.lost = 0
        setting._ready()
        self.assertEqual(setting.how, gain.OFTEN_ENOUGH)
        # The reading that comes of it heard no watch: the level goes back to where it was found.
        setting.finish(False)
        self.assertEqual(self.level(), 23.0)

    def test_a_knock_on_the_bench_changes_nothing(self):
        # A quarter of a second far over full scale, wherever it falls in what is listened to at once.
        for at in (4.5, 4.75, 5.0, 5.25, 5.5, 5.75, 6.0, 6.25):
            done = self.take(level_db=0.0, watch_dbfs=-12.0,
                             then=[(at, {"watch_dbfs": 20.0}), (at + 0.25, {"watch_dbfs": -12.0})])
            self.assertEqual((done.how, done.takes, self.levels), (gain.SET, 1, []), at)

    def test_a_watch_handled_at_first_or_put_on_late_is_still_set_for(self):
        done = self.take(level_db=0.0, watch_dbfs=20.0, then=[(4.0, {"watch_dbfs": -12.0})])
        self.assertEqual((done.how, -30 <= done.peak <= -6), (gain.SET, True))
        done = self.take(level_db=0.0, watch_dbfs=None, noise_dbfs=-60.0, then=[(6.0, {"watch_dbfs": 2.0})])
        self.assertEqual([(take, level) for take, _, level in self.levels], [(1, -12.0)])
        self.assertGreater(self.levels[0][1], 6)                  # the empty stand moved nothing
        self.assertEqual((done.how, -30 <= done.peak <= -6), (gain.SET, True))

    def test_a_level_that_went_up_and_down_again_starts_the_take_again_too(self):
        # Given back over a stand that is still empty, and taken again for the watch then put on it: the
        # level ends where it began, but the watch was 12 dB louder for a while in that take.
        self.take(level_db=14.0, watch_dbfs=-14.0, noise_dbfs=-75.0)
        self.assertEqual(gain._levels(), {A: {"found_db": 14.0, "left_db": 2.0}})
        done = self.take(seconds=45, watch_dbfs=None, then=[(3.0, {"watch_dbfs": -14.0})])
        self.assertEqual((self.levels, self.changes), ([(1, 2.5, 14.0), (1, 5.0, 2.0)], ["level back at 2 dB"]))
        self.assertEqual((done.how, done.takes, done.changed, done.changes()), (gain.SET, 2, False, ""))

    def test_what_a_driver_shows_once_its_automatic_gain_is_off_is_not_said_as_the_bridges(self):
        ask = gain._ask_windows
        with mock.patch.object(gain, "_ask_windows", lambda *args: {
                **(said := ask(*args)), "level_db": said["level_db"] + (0.0 if said["automatic"] else 4.0)}):
            self.take(automatic=True, automatic_db=30.0, level_db=5.0, watch_dbfs=-20.0)
            self.assertEqual((self.changes, self.levels), (["automatic gain off"], []))
            # Nor is it counted where the bridge then moves the level: from the 9 it shows, and not from 5.
            self.take(automatic=True, automatic_db=30.0, level_db=5.0, watch_dbfs=0.0)
        self.assertEqual(self.changes[0], "automatic gain off, level down 11 dB to -2 dB")

    def test_what_was_recorded_before_a_change_was_made_is_not_listened_to_after_it(self):
        # Windows takes two seconds over it. Three clip at 23 dB; at 11 the watch is right.
        done = self.take(level_db=23.0, watch_dbfs=-20.0, over=2.0)
        self.assertEqual((self.levels, done.how, done.takes), ([(1, 4.5, 11.0)], gain.SET, 2))
        self.assertEqual(self.lasted[0], 7.0)                     # half a second on, two more were listened to
        # Its file cannot be read just then: nothing more is made of that take, and the next is heard.
        ask, of, busy = gain._ask_windows, gain._Sound.of, []

        def held(folder, but=()):
            if busy and busy.pop():
                raise PermissionError(13, "in use")
            return of(folder, but)

        with mock.patch.object(gain._Sound, "of", held), mock.patch.object(gain, "_ask_windows", lambda *args: (
                args[0] == "level" and busy.append(1), ask(*args))[1]):
            done = self.take(level_db=23.0, watch_dbfs=-20.0, over=2.0)
        self.assertEqual((self.levels, done.how, done.takes, self.lasted[0]), ([(1, 4.5, 11.0)], gain.SET, 2, 20.25))

    def test_a_take_that_heard_no_watch_leaves_the_level_where_it_was_found(self):
        done = self.take(heard=False, level_db=2.0, watch_dbfs=None, noise_dbfs=5.0)         # a noise, not a watch
        self.assertEqual([level for _, _, level in self.levels], [-10.0, -12.0])
        self.assertEqual((done.how, done.takes, self.level(), done.words()), (gain.PUT_BACK, 2, 2.0, ""))
        self.assertEqual(gain._levels(), {})
        # Given back over an empty stand, it is taken again: the next watch put there may be the loud one.
        self.take(level_db=14.0, watch_dbfs=-4.0, noise_dbfs=-60.0)
        done = self.take(heard=False, watch_dbfs=None)
        self.assertEqual(([level for _, _, level in self.levels], done.how, self.level()), ([14.0], gain.PUT_BACK, -6.0))
        self.assertEqual(gain._levels(), {A: {"found_db": 14.0, "left_db": -6.0}})

    def test_a_level_someone_else_sets_meanwhile_is_theirs(self):
        # At the slider, or another program's. The bridge had moved nothing: there is nothing to put back.
        done = self.take(heard=False, automatic=True, level_db=5.0, watch_dbfs=-20.0, then=[(2.75, {"level_db": 8.0})])
        self.assertEqual((done.how, done.takes, self.level(), self.levels), (gain.SET, 2, 8.0, []))
        # It had, and the level is not where it left it: as the next take begins (7.5 seconds in),
        loud = {"heard": False, "automatic": False, "level_db": 12.0, "watch_dbfs": 0.0, "noise_dbfs": -75.0}
        done = self.take(**loud, then=[(7.5, {"level_db": -11.0})])
        self.assertEqual(([(take, level) for take, _, level in self.levels], done.takes, self.level()),
                         ([(1, 0.0), (1, -12.0)], 2, -11.0))
        # or once the last one is over.
        put_back = gain.Setting._put_back
        for theirs in (3.0, -11.5):                               # half a dB from where Windows said it was, too
            with mock.patch.object(gain.Setting, "_put_back", lambda setting: (
                    self.bench.microphones(mic_a={"level_db": theirs}), put_back(setting))):
                done = self.take(**loud)
            self.assertEqual((done.how, self.level()), (gain.SET, theirs))
        # Moved again from where they put it, it goes back there, and not to where the first take found it.
        done = self.take(**{**loud, "watch_dbfs": -3.0}, then=[(7.5, {"level_db": 10.0})])
        self.assertEqual(([(take, level) for take, _, level in self.levels], done.how, self.level()),
                         ([(1, 0.0), (1, -7.0), (2, -2.0), (2, -7.0)], gain.PUT_BACK, 10.0))

    def test_whatever_happens_meanwhile_nothing_is_raised_and_no_level_goes_past_where_it_was_put(self):
        chance, lost = random.Random(20), []

        def ask(*args):                                           # in this process, for its speed
            if chance.random() < (0.5 if lost else 0.02):
                lost.clear()
                raise gain.ControlError("Windows was busy")
            said = fake_winmic.answer(args)
            lost[:] = [1] if chance.random() < 0.06 else []
            if lost:                                              # it was done, and the answer is lost
                raise gain.ControlError("Windows did not answer within 10 seconds")
            return {**said, **({"level_db": None} if chance.random() < 0.01 else {})}

        def meanwhile():
            return chance.uniform(0, 30), chance.choice((
                {"level_db": chance.randint(-12, 23)}, {"watch_dbfs": chance.uniform(-60, 12)}, {"watch_dbfs": None},
                {"noise_dbfs": chance.uniform(-80, 3)}, {"automatic": True}, {"refuses": chance.random() < 0.5}))

        with mock.patch.object(gain, "_ask_windows", ask):
            for _ in range(60):
                # Half the time an earlier watch had it turned down.
                level, then = chance.randint(-12, 23), sorted((meanwhile() for _ in range(chance.randrange(5))), key=str)
                found = min(23, level + chance.choice((0, 12)))
                gain._levels_path().unlink(missing_ok=True)
                gain._keep(A, found, level)
                then.sort(key=lambda one: one[0])
                how = {"seconds": chance.choice((5, 20, 45)), "heard": chance.random() < 0.6, "level_db": level,
                       "automatic": chance.random() < 0.3, "automatic_db": 9.0, "watch_dbfs": chance.uniform(-50, 12),
                       "noise_dbfs": -75.0, "refuses": False, "stuck": chance.random() < 0.05}
                with self.subTest(then=then, found=found, **how):
                    done = self.take(then=then, **how)
                    self.assertNotEqual(done.how, gain.WENT_WRONG)
                    self.assertLessEqual(max([self.level()] + [level for _, _, level in self.levels]),
                                         0.01 + max([found] + [change.get("level_db", -12) for _, change in then]))
                    if not any("level_db" in change for _, change in then):          # what was taken stays known
                        self.assertEqual(gain.found_at(A, self.level()), found)
                    self.assertLessEqual(done.takes, gain.AGAIN_AT_MOST + 1)
                    self.assertNotIn(done.takes, self.touched)    # the take that is read is of one loudness
                    self.assertTrue(done.note() + done.words() + done.changes())

    def test_what_nobody_thought_of_is_logged_and_the_take_goes_on(self):
        with mock.patch.object(gain.Setting, "_look", side_effect=TypeError("no")), \
                self.assertLogs("bench_bridge", "ERROR") as said:
            done = self.take(level_db=12.0, watch_dbfs=0.0)
        self.assertEqual((done.how, done.trouble, done.takes, done.words(), self.level()),
                         (gain.WENT_WRONG, "TypeError", 1, "", 12.0))
        self.assertIn("Stand 1's microphone: setting it went wrong", said.output[0])
        asked, controls = [], gain.controls

        def once_over(device):                                    # after the first take began, and the second
            asked.append(device)
            return controls(device) if len(asked) < 3 else {}["no"]

        with mock.patch.object(gain, "controls", once_over), self.assertLogs("bench_bridge", "ERROR"):
            done = self.take(heard=False)
        self.assertEqual((done.how, done.trouble, done.takes, self.level()), (gain.WENT_WRONG, "KeyError", 2, -12.0))

    def test_the_bottom_of_the_range_is_as_far_as_it_goes_and_that_is_said(self):
        done = self.take(level_db=0.0, watch_dbfs=30.0)
        self.assertEqual((done.how, done.takes, self.level()), (gain.LOWEST, 2, -12.0))
        self.assertEqual(done.words(), "Stand 1's microphone: The sound still clips with its level as low as it goes.")

    def test_a_level_that_is_only_windows_own_is_not_taken_under_0(self):
        # What clips before it only looks better turned down: the cut tops come down with the rest.
        done = self.take(hardware=False, lowest_db=-96.0, highest_db=30.0, level_db=6.0, watch_dbfs=3.0)
        self.assertEqual((done.how, [level for _, _, level in self.levels]), (gain.LOWEST, [0.0]))
        done = self.take(hardware=False, lowest_db=-96.0, highest_db=30.0, level_db=-3.0, watch_dbfs=9.0)
        self.assertEqual((done.how, self.levels), (gain.LOWEST, []))                 # and never up while it clips

    def test_whatever_windows_does_nothing_is_raised(self):
        asked, ask = [], gain._ask_windows
        with mock.patch.object(gain, "_ask_windows", lambda *args: asked.append(args[0]) or ask(*args)):
            self.assertEqual(self.take(heard=False, level_db=20.0, watch_dbfs=0.0, refuses=True).how, gain.REFUSED)
        self.assertEqual(asked, ["read", "level", "read"])       # known not to have been made: nothing to put back
        done = self.take(level_db=20.0, watch_dbfs=0.0, refuses=True)
        self.assertEqual((done.how, done.takes, done.words()),
                         (gain.REFUSED, 1, "Stand 1's microphone: Windows did not take a change to it "
                                           "(Windows answered 0x80070005)."))
        done = self.take(refuses=False, stuck=True)
        self.assertEqual((done.how, done.takes, done.words()),
                         (gain.STUCK, 1, "Stand 1's microphone: Its level does not move."))
        done = self.take(stuck=False, automatic=True, comes_back=True)
        self.assertEqual((done.how, done.takes), (gain.REFUSED, 1))
        self.assertIn("its automatic gain stayed on", done.words())
        self.assertEqual(self.take(device="wasapi:{gone}").how, gain.NO_ANSWER)      # not there
        with mock.patch.object(gain, "WINDOWS_ANSWERS_S", 0.5):
            began = time.monotonic()
            self.assertEqual(self.take(hangs_s=60).how, gain.NO_ANSWER)
            self.assertLess(time.monotonic() - began, 20)
        for program in ([sys.executable, "-c", "print('not json')"], ["no-such-program"]):
            os.environ["BENCH_BRIDGE_WINMIC_CMD"] = json.dumps(program)
            done = self.take(hangs_s=0)
            self.assertEqual((done.how, done.words()), (gain.NO_ANSWER, ""))

    def test_a_level_nobody_answered_for_is_still_the_bridges_to_give_back(self):
        ask, silent = gain._ask_windows, []

        def unanswered(*args):                                    # done, and not said; nor how it stands then
            said = ask(*args)
            if silent and args[0] == silent[0]:
                silent.pop(0)
                if failed:
                    return {"error": "Windows answered 0x88890004"}
                raise gain.ControlError("Windows did not answer within 10 seconds")
            return said

        loud, quiet = {"watch_dbfs": -14.0}, {"watch_dbfs": -40.0}
        with mock.patch.object(gain, "_ask_windows", unanswered):
            for failed in (True, False):                          # an error once it is made is no refusal either
                silent[:] = ["level", "read"]
                done = self.take(level_db=14.0, **loud)
                self.assertEqual((done.how, done.takes, self.level(), silent), (gain.SET, 2, 2.0, []))
                done = self.take(**quiet)                         # to the next watch, as after any other change
                self.assertEqual((done.how, done.takes, self.level(), gain._levels()), (gain.SET, 2, 14.0, {}))
            silent[:] = ["level", "read"]                         # at once, where no watch was heard
            done = self.take(heard=False, **loud)
            self.assertEqual((done.how, self.level(), gain._levels()), (gain.PUT_BACK, 14.0, {}))
            self.take(**loud)                                     # 14, taken down to 2; a louder one takes 12 more
            silent[:] = ["level"]                                 # (told how it stands), and its reading hears none:
            done = self.take(heard=False, watch_dbfs=0.0)
            self.assertEqual((done.how, self.level(), gain.found_at(A, 2.0)), (gain.PUT_BACK, 2.0, 14.0))
            down = iter((False, True))                            # that one goes back unanswered, and nobody looks again
            silent[:] = [""]
            with mock.patch.object(gain, "_ask_windows", lambda *args: (
                    args[0] == "level" and next(down) and silent.__setitem__(slice(None), ["level", "read"]),
                    unanswered(*args))[1]):
                done = self.take(heard=False, watch_dbfs=0.0)
            self.assertEqual((done.how, self.level(), gain.found_at(A, 2.0), silent), (gain.REFUSED, 2.0, 14.0, []))
        # The bridge is closed at that very moment.
        with mock.patch.object(gain, "_ask_windows", lambda *args: (
                ask(*args), args[0] == "level" and (_ for _ in ()).throw(KeyboardInterrupt))[0]):
            with self.assertRaises(KeyboardInterrupt):
                self.take(level_db=14.0, **loud)
        self.assertEqual(self.level(), 2.0)
        self.assertEqual((self.take(**quiet).takes, self.level(), gain._levels()), (2, 14.0, {}))
        # A driver rounds what it is asked for; what is a step or more away from it was set by a person.
        gain._keep(A, 14.0, 14.0, 2.0)
        self.assertEqual([gain.found_at(A, level) for level in (1.5, 2.5, 3.0, 14.0)], [14.0, 14.0, 3.0, 14.0])

    def test_a_change_windows_refused_was_never_asked_for(self):
        # It is known not to have been made: a level a person sets near it afterwards is theirs.
        done = self.take(level_db=14.0, watch_dbfs=-14.0, refuses=True)
        self.assertEqual((done.how, done.asked, self.level(), gain._levels()), (gain.REFUSED, None, 14.0, {}))
        for theirs in (2.0, 2.5):
            done = self.take(level_db=theirs, watch_dbfs=-40.0, refuses=False)
            self.assertEqual((done.how, self.levels, self.level()), (gain.QUIET, [], theirs))
        # What was taken before it stays known: 14, taken down to 2, and no 12 more for a louder watch.
        self.take(level_db=14.0, watch_dbfs=-14.0)
        done = self.take(watch_dbfs=0.0, refuses=True)
        self.assertEqual((done.how, self.level(), gain._levels()),
                         (gain.REFUSED, 2.0, {A: {"found_db": 14.0, "left_db": 2.0}}))
        done = self.take(watch_dbfs=-40.0, refuses=False)
        self.assertEqual((done.how, self.level(), gain._levels()), (gain.SET, 14.0, {}))

    def test_a_change_made_after_its_time_is_still_the_bridges_to_give_back(self):
        # Windows does not answer in time, says that the level is where it was, and changes it only then.
        ask, late = gain._ask_windows, []

        def slow(*args):
            if args[0] == "level" and not late:
                late.append(args)
                raise gain.ControlError("Windows did not answer within 10 seconds")
            said = ask(*args)
            if args[0] == "read" and late[-1:] not in ([], [None]):
                ask(*late[-1])
                late.append(None)
            return said

        with mock.patch.object(gain, "_ask_windows", slow):
            done = self.take(level_db=14.0, watch_dbfs=-14.0)
            self.assertEqual((done.how, self.level(), gain._levels()),
                             (gain.REFUSED, 2.0, {A: {"found_db": 14.0, "left_db": 14.0, "asked_db": 2.0}}))
            done = self.take(watch_dbfs=-40.0)
            self.assertEqual((done.how, done.takes, self.level(), gain._levels()), (gain.SET, 2, 14.0, {}))
            late.clear()                                          # and at once, where no watch was heard
            done = self.take(heard=False, watch_dbfs=-14.0)
            self.assertEqual((done.how, self.level(), gain._levels()), (gain.PUT_BACK, 14.0, {}))
        # Or only once that reading is over: there was nothing to put back yet, and it stays known.
        with mock.patch.object(gain, "_ask_windows", lambda *args: ask(*args) if args[0] == "read" else (
                _ for _ in ()).throw(gain.ControlError("Windows did not answer within 10 seconds"))):
            done = self.take(heard=False, watch_dbfs=-14.0)
        self.assertEqual((done.how, self.level()), (gain.REFUSED, 14.0))
        ask("level", "{mic_a}", "2.000")
        done = self.take(watch_dbfs=-40.0)
        self.assertEqual((done.how, self.level(), gain._levels()), (gain.SET, 14.0, {}))

    def test_a_change_whose_answer_is_lost_is_not_taken_for_none(self):
        ask, silent = gain._ask_windows, []

        def unanswered(*args):                                    # what is asked for is done, and not said
            said = ask(*args)
            if silent and args[0] in silent[0]:
                silent.pop(0)
                raise gain.ControlError("Windows did not answer within 10 seconds")
            return said

        loud = {"automatic": True, "automatic_db": 9.0, "level_db": 20.0, "watch_dbfs": -4.0}
        with mock.patch.object(gain, "_ask_windows", unanswered):
            # Windows is asked how the microphone stands, and it goes on as if it had been told.
            silent[:] = ["automatic-off", "level", "level"]
            done = self.take(**loud)
            self.assertEqual((done.how, done.takes, self.level(), self.changes, silent),
                             (gain.SET, 2, -4.0, ["automatic gain off, level down 24 dB to -4 dB"], []))
            self.assertEqual(gain._levels(), {A: {"found_db": 20.0, "left_db": -4.0}})
            silent[:] = ["level", "level", "level"]               # and so where one is put back
            done = self.take(heard=False, **{**loud, "automatic": False})
            self.assertEqual((done.how, self.level(), silent), (gain.PUT_BACK, 20.0, []))
            # Not that either: it may have been made, so the take does not stand, and the next one looks.
            for what in ("automatic-off", "level"):
                silent[:] = [what, "read"]
                done = self.take(**{**loud, "automatic": what == "automatic-off"})
                self.assertEqual((done.how, done.takes, self.level(), self.changes[0], silent),
                                 (gain.SET, 3, -4.0, "", []), what)
                self.assertEqual(self.notes[0].split("; ")[0], "Stand 1's microphone: Windows refused the change")
                self.assertIn("; Windows did not answer within 10 seconds; the take starts again", self.notes[0])
        # A level that cannot be read back is one it cannot tell either.
        unread = [1]
        with mock.patch.object(gain, "_ask_windows", lambda *args: {
                **ask(*args), **({"level_db": None} if args[0] == "level" and unread and unread.pop() else {})}):
            done = self.take(**{**loud, "automatic": False})
        self.assertEqual((done.how, done.takes, self.level(), self.changes[0]), (gain.SET, 3, -4.0, ""))
        self.assertIn("; its level could not be read back; the take starts again", self.notes[0])

    def test_a_microphone_with_nothing_to_set_is_not_listened_to(self):
        done = self.take(lowest_db=0.0, highest_db=0.0, automatic=False)
        self.assertEqual((done.how, done.listens), (gain.NO_CONTROLS, 0))
        done = self.take(automatic=True)                          # only the switch: turned off, and no more
        self.assertEqual((done.how, done.takes, done.listens, self.changes, self.lasted[0]),
                         (gain.NO_CONTROLS, 2, 0, ["automatic gain off"], 0.25))
        # One whose level shows only once the switch is off is set as any other.
        self.bench.microphones(mic_a={"automatic": True, "lowest_db": -12.0, "highest_db": 23.0})
        ask = gain._ask_windows
        hidden = {"level_db": None, "lowest_db": None, "highest_db": None}
        with mock.patch.object(gain, "_ask_windows", lambda *args: {
                **(said := ask(*args)), **(hidden if said["automatic"] else {})}):
            done = self.take(level_db=20.0, watch_dbfs=-4.0)
        self.assertEqual((done.how, self.level(), done.most), (gain.SET, -4.0, 20.0))

    def test_the_default_input_and_an_id_that_is_not_windows_are_never_asked_about(self):
        with mock.patch.object(gain, "_ask_windows", side_effect=AssertionError("Windows was asked")):
            for device in ("", "mic-two", "alsa:hw:1,0"):
                setting = gain.Setting(device, self.bench.root, 80).begin()
                self.assertEqual((setting.how, setting.settling, setting.again), (gain.LEFT_ALONE, False, False))
                self.assertEqual((setting.finish(False).how, setting.words()), (gain.LEFT_ALONE, ""))

    def test_clipping_is_not_said_of_a_take_that_will_not_stand(self):
        said, look = [], gain.Setting.look
        with mock.patch.object(gain.Setting, "look", lambda setting: (look(setting), said.append(
                (setting.takes, setting.settling)))[0]):
            self.assertFalse(self.take(level_db=12.0, watch_dbfs=0.0).settling)
            self.assertEqual({settling for take, settling in said if take == 1}, {True})
            second = [settling for take, settling in said if take == 2]
            # Not listened to for the first 2.5 seconds; from then on what clips is the take's own.
            self.assertEqual(second, [True] * 9 + [False] * (len(second) - 9))
            said.clear()
            self.take(level_db=0.0, watch_dbfs=30.0)              # as low as it goes, and too loud still
            self.assertIn((2, False), said)

    def test_a_take_that_is_over_while_windows_still_makes_a_change_does_not_stand(self):
        self.bench.microphones(mic_a={"level_db": 12.0, "watch_dbfs": 0.0})
        ask, asked, go = gain._ask_windows, threading.Event(), threading.Event()

        def slow(*args):
            if args[0] == hangs_on and not asked.is_set():
                asked.set()
                go.wait(20)
            return ask(*args)

        folder, hangs_on = self.bench.root / "slow", "read"
        with mock.patch.object(gain, "_ask_windows", slow), mock.patch.object(gain, "LOOK_S", 0.01):
            (folder / "a take").mkdir(parents=True)
            (folder / "a take" / gain.SOUND_FILE).write_bytes(
                fake_winmic.WAV_HEAD + fake_winmic.sound(self.bench.microphone("mic_a"), 3.0))
            setting = gain.Setting(A, folder, 20).begin()         # over as Windows shows how it stands: left so
            self.assertTrue(asked.wait(20))
            threading.Timer(0.2, go.set).start()
            self.assertFalse(setting.stop())
            self.assertEqual((self.level(), setting.finish(False).how), (12.0, gain.NO_SOUND))
            hangs_on = "level"
            asked.clear(), go.clear()
            setting = gain.Setting(A, folder, 20).begin()
            self.assertTrue(asked.wait(20))
            threading.Timer(0.2, go.set).start()
            self.assertTrue(setting.stop())                       # waits for it, and says that it was made
            self.assertEqual((self.level(), setting.again, setting._thread.is_alive()), (0.0, False, False))
            setting.begin()                                       # the take that follows is listened to again
            (folder / "another").mkdir()
            (folder / "another" / gain.SOUND_FILE).write_bytes(
                fake_winmic.WAV_HEAD + fake_winmic.sound({**self.bench.microphone("mic_a"), "watch_dbfs": -12.0}, 3.0))
            ends = time.monotonic() + 20
            while not setting.listens and time.monotonic() < ends:
                time.sleep(0.01)
            self.assertEqual((setting.stop(), setting.takes, setting.how), (False, 2, gain.SET))
            setting.finish(True)
            asked.clear(), go.clear()                             # it hangs for longer than anyone waits: nobody
            setting = gain.Setting(A, folder, 20).begin()         # can say that this one was not changed
            self.assertTrue(asked.wait(20))
            with mock.patch.object(gain, "WINDOWS_ANSWERS_S", 0.01):
                self.assertTrue(setting.stop())
            go.set()
            setting._thread.join(20)
            self.assertEqual((self.level(), setting._thread.is_alive()), (-12.0, False))

    def test_a_take_called_off_while_it_is_set_is_not_started_again(self):
        self.bench.microphones(mic_a={"level_db": 12.0, "watch_dbfs": 0.0})
        folder = self.bench.root / "called-off"
        setting = gain.Setting(A, folder, 80)
        setting._ready()
        (folder / "a take").mkdir(parents=True)
        (folder / "a take" / gain.SOUND_FILE).write_bytes(
            fake_winmic.WAV_HEAD + fake_winmic.sound(self.bench.microphone("mic_a"), 3.0))
        self.assertTrue(setting.look())
        self.assertEqual((self.level(), setting.changed), (0.0, True))
        setting.finish(False)
        self.assertEqual((setting.how, setting.again, self.level()), (gain.PUT_BACK, False, 12.0))


class TestTheTakesSound(GainCase):
    def write(self, raw: bytes) -> Path:
        take = self.bench.root / "folder" / "a take"
        take.mkdir(parents=True, exist_ok=True)
        (take / gain.SOUND_FILE).write_bytes(raw)
        return take.parent

    def sound(self, raw: bytes):
        return gain._Sound.of(self.write(raw))

    def test_it_is_read_while_it_is_written(self):
        three_seconds = 3 * fake_winmic.sound({"level_db": 0.0, "automatic": None, "watch_dbfs": -20.0, "noise_dbfs": -75.0}, 1.0)
        self.assertIsNone(gain._Sound.of(self.bench.root / "not there yet"))
        for raw in (b"", fake_winmic.WAV_HEAD[:20], fake_winmic.WAV_HEAD, fake_winmic.WAV_HEAD + b"\x01"):
            self.assertIsNone(self.sound(raw), len(raw))          # no sound in it yet
        sound = self.sound(fake_winmic.WAV_HEAD + three_seconds + b"\x01")           # a sample half written
        self.assertEqual(sound.seconds, 3.0)
        self.assertEqual([(round(peak, 1), clips) for peak, clips in sound.pieces(0.5)], [(-20.0, False)] * 5)

    def test_a_longer_head_and_two_channels_are_read_too(self):
        head = (b"RIFF\0\0\0\0WAVE" + b"LIST" + struct.pack("<I", 5) + b"notes\0"
                + b"fmt " + struct.pack("<IHHIIHH", 40, 0xFFFE, 2, 48000, 192000, 4, 16) + b"\0" * 24
                + b"data" + struct.pack("<I", 0))
        loud = struct.pack("<hh", 0, -32768)                      # all of it in the second channel
        sound = self.sound(head + loud * 144000)
        self.assertEqual((sound.seconds, sound.pieces(0.5)), (3.0, [(0.0, True)] * 5))

    def test_two_samples_at_full_scale_are_no_clipping_and_three_are(self):
        for count, clips in ((2, False), (3, True)):
            raw = (struct.pack("<h", 32500) * count + bytes(2 * (3200 - count))) * 5
            self.assertEqual([c for _, c in self.sound(fake_winmic.WAV_HEAD + raw).pieces(0.0)], [clips] * 5)

    def test_sound_that_cannot_be_read_leaves_the_microphone_as_it_is(self):
        self.bench.microphones(mic_a={"level_db": 20.0, "watch_dbfs": 0.0})
        folder = self.write(fake_winmic.WAV_HEAD[:34] + struct.pack("<H", 24) + fake_winmic.WAV_HEAD[36:] + bytes(9000))
        setting = gain.Setting(A, folder, 80)
        self.assertFalse(setting.look())
        self.assertEqual((setting.how, setting.trouble), (gain.NO_SOUND, "a sound file of 24 bits"))
        setting = gain.Setting(A, self.write(fake_winmic.WAV_HEAD + bytes(9000)), 80)
        with mock.patch.object(gain, "open", side_effect=PermissionError(13, "busy"), create=True):
            self.assertTrue(setting.look())                       # another program has it this instant
        self.assertEqual((setting.how, setting.trouble), ("", "PermissionError"))
        with mock.patch.object(gain, "STARTS_S", -20.0), mock.patch.object(gain, "LOOK_S", 0.01):
            setting = gain.Setting(A, self.bench.root / "no take at all", 80).begin()
            setting._thread.join(5)
            self.assertEqual((setting.how, setting.finish(False).words()), (gain.NO_SOUND, ""))
        self.assertEqual(self.level(), 20.0)

    def test_a_take_already_recording_is_the_one_listened_to_and_never_the_one_before(self):
        self.bench.microphones(mic_a={"automatic": True})
        folder = self.bench.root / "first-read"

        def recording(name, seconds):
            (folder / name).mkdir(parents=True, exist_ok=True)
            (folder / name / gain.SOUND_FILE).write_bytes(
                fake_winmic.WAV_HEAD + fake_winmic.sound(self.bench.microphone("mic_a"), seconds))

        # A test's first read has started, and may have its file, a moment before its setting begins.
        setting = gain.Setting(A, folder, 45)
        recording("take 1", 0.3)
        setting._ready()
        self.assertTrue(setting.look())
        self.assertTrue(setting.changed)
        recording("take 1", 3.0)
        self.assertFalse(setting.look())
        self.assertTrue(setting.again)
        # It is ended, but another program holds its file: the next is the one listened to.
        setting._ready()
        self.assertTrue(setting.look())
        self.assertIsNone(setting.began)
        recording("take 2", 0.4)
        self.assertTrue(setting.look())
        self.assertEqual((setting.began.automatic, setting.listens), (False, 0))
        # Removed, the next may have its name, when it starts within the same second.
        shutil.rmtree(folder)
        setting._ready()
        recording("take 1", 3.0)
        self.assertTrue(setting.look())
        self.assertEqual((setting.takes, setting.listens), (3, 1))

    def test_the_file_is_not_held_open(self):
        # Timegrapher removes it once the take is over, which an open file would stop on Windows.
        sound = self.sound(fake_winmic.WAV_HEAD + bytes(40000))
        sound.pieces(0.0)
        sound.path.unlink()
        self.assertFalse(sound.path.exists())


class InATake:
    """A take in a test runs twenty times faster than the clock, so the bridge looks faster too,
    and asks this process about the made-up microphones rather than a program each time."""

    def faster(self):
        for patched in (mock.patch.object(gain, "LOOK_S", 0.005),
                        mock.patch.object(gain, "_ask_windows", lambda *args: fake_winmic.answer(args))):
            patched.start()
            self.addCleanup(patched.stop)

    def level(self, name="mic_a"):
        return self.bench.microphone(name)["level_db"]


class TestReadFromBench(InATake, unittest.TestCase):
    def setUp(self):
        self.server = support.FakeServer()
        self.addCleanup(self.server.close)
        self.bench = support.Bench()
        self.bench.__enter__()
        self.addCleanup(self.bench.__exit__, None, None, None)
        self.faster()
        timegrapher.WATCH_EVERY_S = 0.05
        self.bench.microphones(mic_a={"level_db": 14.0, "watch_dbfs": -4.0})         # 10 dB over full scale
        code, text = self.bench.run("setup", "--server", self.server.url, "--token-file",
                                    str(self.bench.token_file()), "--no-clock", "--device", A)
        self.assertEqual(code, 0, text)

    def ask(self):
        self.server.queue.append(support.a_request())
        code, text = self.bench.run("run", "--polls", "1")
        self.assertEqual(code, 0, text)
        return text

    def test_the_microphone_is_set_in_the_take_and_the_reading_does_not_clip(self):
        text = self.ask()
        self.assertIn("         Stand 1's microphone was set: level down 20 dB to -6 dB. "
                      "The 80 seconds start again.\n", text)
        [reading] = self.server.readings.values()
        self.assertNotIn("clipped_fraction", reading)
        self.assertNotIn(cli.WHERE_TO_LOOK, text)
        # Two takes, and the report read is of the second alone: the first is gone.
        self.assertEqual([argv[0] for argv in self.bench.timegrapher_runs()].count("record"), 2)
        [folder] = self.bench.takes()
        self.assertEqual(len(list((self.bench.data / "takes" / folder).glob("*/audio-001.*"))), 1)
        self.assertIn("Stand 1's microphone: set; level down 20 dB to -6 dB; ", self.bench.log_text())
        self.assertIn("; the take starts again", self.bench.log_text())
        # And nobody watching was told to see to what was being seen to.
        self.assertGreater(len(self.server.lives), 3)
        self.assertFalse([view for view in self.server.lives if "clipped_fraction" in view])

        # The next watch as loud needs nothing: one take, and the microphone is opened once.
        before = len(self.bench.timegrapher_runs())
        self.assertNotIn("microphone was set", self.ask())
        self.assertEqual([argv[0] for argv in self.bench.timegrapher_runs()[before:]].count("record"), 1)

    def test_switched_off_the_same_watch_clips_and_everyone_is_told(self):
        code, text = self.bench.run("gain", "off")
        self.assertEqual(code, 0, text)
        text = self.ask()
        [reading] = self.server.readings.values()
        self.assertEqual((reading["clipped_fraction"], self.level()), (1.0, 14.0))
        self.assertIn(cli.WHERE_TO_LOOK, text)
        self.assertIn(1.0, [view.get("clipped_fraction") for view in self.server.lives])
        self.assertNotIn("microphone was set", text)

    def test_what_the_level_could_not_help_is_said_by_the_reading_as_before(self):
        self.bench.microphones(mic_a={"level_db": 0.0, "watch_dbfs": 30.0})
        text = self.ask()
        self.assertIn("level down 12 dB to -12 dB. The 80 seconds start again.", text)
        self.assertIn("Stand 1's microphone: The sound still clips with its level as low as it goes.", text)
        [reading] = self.server.readings.values()
        self.assertEqual(reading["clipped_fraction"], 1.0)

    def test_an_empty_stand_and_a_check_cancelled_leave_the_level_where_it_was(self):
        self.bench.microphones(mic_a={"watch_dbfs": None, "noise_dbfs": 5.0, "level_db": 2.0})
        self.ask()
        self.assertEqual(self.level(), 2.0)
        self.assertIn("put back, no watch heard", self.bench.log_text())
        self.bench.microphones(mic_a={"watch_dbfs": -4.0, "noise_dbfs": -75.0, "level_db": 14.0})
        os.environ["FAKE_TG_PACE"] = "10"
        moved, take_over = [], threading.Event()

        def until_it_moves():                                     # then staff cancel it
            while not take_over.is_set():
                if self.level() < 14.0:
                    moved.append(self.level())
                    self.server.cancel_after = 0
                    return
                time.sleep(0.01)

        watching = threading.Thread(target=until_it_moves, daemon=True)
        watching.start()
        text = self.ask()
        take_over.set()
        watching.join(5)
        self.assertIn("Cancelled from the shop's server. Nothing was read.", text)
        self.assertEqual((len(moved), self.level(), len(self.bench.takes())), (1, 14.0, 1))

    def test_a_reading_by_hand_is_set_too_and_a_recording_never(self):
        code, text = self.bench.run("read", "3001", "1", "--file", "some.wav")
        self.assertEqual((code, self.level()), (0, 14.0), text)
        self.server.queue.append(support.a_request())
        code, text = self.bench.run("run", "--polls", "1", "--file", "some.wav")
        self.assertEqual((code, self.level(), len(self.server.readings)), (0, 14.0, 2), text)
        self.assertEqual(len(list((self.bench.data / "takes").glob("*/*/audio-001.*"))), 2)       # each had its sound
        code, text = self.bench.run("read", "3001", "1")
        self.assertEqual(code, 0, text)
        self.assertIn("\nStand 1's microphone was set: level down 20 dB to -6 dB. The 80 seconds start again.\n", text)

    def test_a_change_windows_does_not_answer_for_is_said_so(self):
        ask, silent = gain._ask_windows, ["automatic-off", "read"]

        def unanswered(*args):
            said = ask(*args)
            if silent and args[0] == silent[0]:
                silent.pop(0)
                raise gain.ControlError("Windows did not answer within 10 seconds")
            return said

        self.bench.microphones(mic_a={"automatic": True, "level_db": -4.0})
        with mock.patch.object(gain, "_ask_windows", unanswered):
            text = self.ask()
        self.assertIn("         Stand 1's microphone may have been changed, and Windows does not say. "
                      "The 80 seconds start again.\n", text)
        [reading] = self.server.readings.values()
        self.assertNotIn("clipped_fraction", reading)

    def test_a_reading_that_is_over_while_windows_still_makes_a_change_is_taken_again(self):
        ask, record, over, takes = gain._ask_windows, timegrapher.record, threading.Event(), []

        def slow(*args):
            if args[0] != "read":
                over.wait(30)
                time.sleep(0.2)
            return ask(*args)

        def recorded(*args, **kwargs):
            takes.append(self.level())
            try:
                return record(*args, **kwargs)
            finally:
                over.set()

        self.bench.microphones(mic_a={"level_db": 0.0, "watch_dbfs": 0.0})
        with mock.patch.object(gain, "_ask_windows", slow), mock.patch.object(timegrapher, "record", recorded):
            text = self.ask()
        self.assertEqual(takes, [0.0, -12.0], text)
        self.assertIn("was set: level down 12 dB to -12 dB. The 80 seconds start again.\n", text)
        [reading] = self.server.readings.values()
        self.assertNotIn("clipped_fraction", reading)

    def test_a_microphone_that_is_not_there_fails_as_it_did_before(self):
        settings = config.load_settings()
        settings.device = "wasapi:{gone}"
        config.save_settings(settings)
        self.bench.scenario("fail")
        text = self.ask()
        self.assertEqual(self.server.failed, [(support.REQUEST_ID, "microphone_missing")], text)


class TestAPowerReserveTest(InATake, PowerReserveCase):
    def setUp(self):
        super().setUp()
        self.faster()
        os.environ["FAKE_TG_PR_S"] = "1.0"
        self.bench.microphones(mic_a={"automatic": True, "automatic_db": 30.0, "level_db": 8.0, "watch_dbfs": -4.0},
                               mic_b={"level_db": 20.0, "watch_dbfs": 0.0})
        settings = config.load_settings()
        settings.device = A
        settings.stations = [{"key": "stand-1", "name": "Stand 1", "device": A, "position": "DU"},
                             {"key": "stand-2", "name": "Stand 2", "device": B, "position": "DU"}]
        config.save_settings(settings.check())
        self.server.queue.append(support.a_run())

    def test_its_microphone_is_set_in_its_first_read_and_never_again(self):
        os.environ["FAKE_TG_PACE"] = "8"                          # it listens for longer than the setting takes
        again, end, before = runs.first_read_again, runs.end_first_read, []

        def ended(run):                                           # at once, and not when its 45 seconds are over
            before.append(runs.running(run))
            end(run)

        def then_again(settings, cmd, run):                       # what is left of the one before it
            before.append((runs.running(run), list((run.bridge_dir / runs.FIRST_READ_DIR).glob("*")),
                           (run.bridge_dir / runs.FIRST_LIVE_FILE).exists()))
            return again(settings, cmd, run)

        with mock.patch.object(runs, "first_read_again", then_again), mock.patch.object(runs, "end_first_read", ended):
            code, text = self.run_until(lambda: bool(self.server.results))
        self.assertIn(code, (0, 130), text)
        self.assertEqual(before, [True, (False, [], False)])
        self.assertIn("Stand 1's microphone was set: automatic gain off, level down 12 dB to -4 dB. "
                      "The 45 seconds start again.", text)
        self.assertLess(text.index("microphone was set"), text.index("bph found in the first"))
        self.assertEqual((len(self.first_reads()), len(self.records())), (2, 1))
        self.assertEqual([argv[1:] for argv in self.first_reads()][0], [argv[1:] for argv in self.first_reads()][1])
        self.assertNotIn("first_read_clipped_fraction", self.server.results[support.RUN_ID])
        self.assertNotIn("clipped", text)
        said = [body["summary"] for _, body in self.server.summaries if body.get("summary")]
        self.assertFalse([one for one in said if "clipped_fraction" in one])
        self.assertEqual((self.level("mic_a"), self.level("mic_b")), (-4.0, 20.0))   # another stand's: not touched
        self.assertEqual(cli._being_set, {})

    def test_one_played_from_a_recording_sets_nothing(self):
        code, text = self.run_until(lambda: bool(self.server.results), 600, "--file", "some.wav")
        self.assertIn(code, (0, 130), text)
        self.assertEqual((len(self.first_reads()), self.level(), self.bench.microphone("mic_a")["automatic"]),
                         (1, 8.0, True))
        [run] = self.states().values()
        self.assertEqual(len(list((run.bridge_dir / runs.FIRST_READ_DIR).glob("*/audio-001.*"))), 1)

    def test_nothing_is_changed_once_its_recorder_runs(self):
        # Windows hangs on the change until the first read is over. That one does not count: the next is
        # listened to, and is right, and only then does the recorder start.
        ask, happened, begin = gain._ask_windows, [], runs.begin_recording

        def slow(*args):
            if args[0] != "read":
                runs._children[support.RUN_ID].wait(30)           # its first read's process
                time.sleep(0.3)
                happened.append(args[0])
            return ask(*args)

        def recorder(*args):
            happened.append("the recorder starts")
            return begin(*args)

        self.bench.microphones(mic_a={"level_db": 0.0, "watch_dbfs": -12.0})         # only the switch is wrong
        with mock.patch.object(gain, "_ask_windows", slow), mock.patch.object(runs, "begin_recording", recorder):
            code, text = self.run_until(lambda: bool(self.server.results))
        self.assertIn(code, (0, 130), text)
        self.assertEqual(happened, ["automatic-off", "the recorder starts"], text)
        self.assertEqual((len(self.first_reads()), len(self.records())), (2, 1))
        self.assertIn("Stand 1's microphone was set: automatic gain off. The 45 seconds start again.", text)
        self.assertNotIn("first_read_clipped_fraction", self.server.results[support.RUN_ID])

    def test_left_as_it_is_its_first_read_says_what_clipped(self):
        self.bench.run("gain", "off")
        code, text = self.run_until(lambda: bool(self.server.results))
        self.assertIn(code, (0, 130), text)
        self.assertEqual(self.server.results[support.RUN_ID]["first_read_clipped_fraction"], 1.0)
        self.assertEqual((self.level(), self.bench.microphone("mic_a")["automatic"]), (8.0, True))

    def test_a_first_read_waits_to_start_again_while_two_stands_share_a_microphone(self):
        # 0.9.4's rule for its recorder: on the default input it could hear another stand's watch.
        starts, sharing = [], []
        again = runs.first_read_again

        def rounds(*args, **more):
            shared = bool(cli._being_set) and len(sharing) < 5
            if shared and any(setting.again for setting in cli._being_set.values()):
                sharing.append(len(starts))
            more["start_recorders"] = not shared
            return supervise(*args, **more)

        supervise = cli._supervise
        with mock.patch.object(cli, "_supervise", rounds), \
                mock.patch.object(runs, "first_read_again", lambda *a: (starts.append(1), again(*a))[1]):
            code, text = self.run_until(lambda: bool(self.server.results))
        self.assertIn(code, (0, 130), text)
        self.assertEqual((sharing, len(starts)), ([0] * 5, 1), text)

    def test_a_first_read_that_was_set_waits_for_its_turn_to_start_again(self):
        # 1.1.0: here another microphone is opened just then, until its 45 seconds are over and a while longer.
        again, opens_in, waited, starts = runs.first_read_again, runs.opens_in, [], []

        def another_was() -> float:
            if not starts and support.RUN_ID in cli._being_set and cli._being_set[support.RUN_ID].changed:
                waited.append(runs._children[support.RUN_ID].poll() is None)
                if waited.count(False) < 5:
                    return 1.0
            return opens_in()

        with mock.patch.object(runs, "opens_in", another_was), \
                mock.patch.object(runs, "first_read_again", lambda *a: (starts.append(len(waited)), again(*a))[1]):
            code, text = self.run_until(lambda: bool(self.server.results))
        self.assertIn(code, (0, 130), text)
        self.assertEqual((starts, waited.count(False)), ([len(waited)], 5), text)
        self.assertIn(True, waited)
        self.assertEqual((len(self.first_reads()), len(self.records())), (2, 1))

    def test_one_that_broke_off_is_none_of_the_times_its_microphone_may_ask_for(self):
        # 1.1.0: each broke off in its first second, and the microphone is set in the one that did not.
        self.bench.breaks_off(takes=gain.AGAIN_AT_MOST + 1)
        begun, begin = [], gain.Setting.begin

        def begins(setting):
            begun.append((setting.takes, setting.lost))
            return begin(setting)

        with mock.patch.object(gain.Setting, "begin", begins):
            code, text = self.run_until(lambda: bool(self.server.results or self.server.failed))
        self.assertEqual((list(self.server.results), self.server.failed), ([support.RUN_ID], []), text)
        broke_off = self.states()[support.RUN_ID].broke_off
        self.assertEqual(begun[-1], (gain.AGAIN_AT_MOST + 2, broke_off), begun)    # each it started again for, once
        self.assertGreaterEqual(broke_off, gain.AGAIN_AT_MOST)       # the first can have been set by then: that counts
        self.assertEqual((self.level(), self.bench.microphone("mic_a")["automatic"]), (-4.0, False))
        self.assertEqual(len(self.first_reads()), gain.AGAIN_AT_MOST + 3)          # one was set, and one stood

    def test_a_first_read_that_cannot_start_again_fails_the_test(self):
        with mock.patch.object(runs, "first_read_again", side_effect=runs.RunError("No room.", "disk_full")):
            _, text = self.run_until(lambda: bool(self.server.failed))
        self.assertEqual(self.server.failed, [(support.RUN_ID, "disk_full")])
        self.assertIn("the first read could not start again (No room.). Nothing is recording.", text)
        self.assertEqual((self.states()[support.RUN_ID].state, cli._being_set, self.level()), ("failed", {}, 8.0))

    def test_a_microphone_a_test_records_from_is_left_alone(self):
        settings = config.load_settings()
        run = runs.Run(id=support.RUN_ID, reading_key=support.RUN_KEY, station="stand-1", position="DU",
                       folder=str(config.runs_dir(settings) / "TST_power-reserve_a"), phase=runs.FIRST_READ)
        runs.save(run)                                            # at its first read: busy, with no process

        def left_alone(device, **more):
            return cli._setting(settings, device, self.bench.root, 80, **more).how == gain.LEFT_ALONE

        self.assertTrue(left_alone(A))
        self.assertFalse(left_alone(B))                           # another stand's is free
        self.assertFalse(left_alone(A, but=support.RUN_ID))       # and so is its own, as it starts
        # A test that cannot be told may be on it: its state file is held by another program, or damaged.
        state, read, held = run.bridge_dir / runs.STATE_FILE, Path.read_text, []

        def read_text(path, *args, **kwargs):
            if path == state and len(held) < holds:
                held.append(1)
                raise PermissionError(13, "in use")
            return read(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", read_text), mock.patch.object(cli.time, "sleep"):
            for holds, a, b in ((10 ** 6, True, True), (2, True, False)):            # for good; and for an instant
                self.assertEqual((left_alone(A), held.clear(), left_alone(B), held.clear())[::2], (a, b), holds)
        whole, live = state.read_bytes(), run.bridge_dir / runs.LIVE_FILE
        state.write_bytes(whole[:40])
        live.write_bytes(b"{}")
        waits = "A Power Reserve Test on this computer cannot be read now, and it may be recording."
        with mock.patch.object(cli.time, "sleep"):
            self.assertTrue(left_alone(B))
            self.assertIn(waits, self.bench.run("gain")[1])
            # Damaged for good, it does not stand in the way for good: a recorder writes there every second.
            for path, written, still in ((state, 660, False), (live, 540, False), (live, 660, True),
                                         (live, -3600, True)):    # by a clock that was set back since
                os.utime(path, (time.time() - written,) * 2)
                self.assertEqual(left_alone(B), not still, (path.name, written))
            self.assertNotIn(waits, self.bench.run("gain")[1])
            with mock.patch.object(runs, "_scan", side_effect=PermissionError(13, "in use")):
                self.assertFalse(runs._still(run.bridge_dir))     # nobody can say
            self.assertIsNone(runs.load_all_known(settings))      # what the server is told of waits for all of them
        state.write_bytes(whole)
        # So may one on the default input, which can be any microphone, or on a stand that is no longer known.
        settings.stations = [{**station, "device": ""} if station["key"] == "stand-1" else station
                             for station in settings.stations]
        self.assertEqual((left_alone(A), left_alone(B)), (True, True))
        settings.stations = [station for station in settings.stations if station["key"] != "stand-1"]
        self.assertTrue(left_alone(B))
        run.state = "posted"                                      # over: nothing records from anywhere
        runs.save(run)
        self.assertFalse(left_alone(B))

    def test_an_empty_stand_and_a_test_ended_from_the_shop_leave_the_level_where_it_was(self):
        self.bench.microphones(mic_a={"automatic": False, "watch_dbfs": None, "noise_dbfs": 5.0, "level_db": 2.0})
        self.run_until(lambda: bool(self.server.failed))
        self.assertEqual((self.server.failed, self.level()), ([(support.RUN_ID, "no_rate")], 2.0))
        self.bench.microphones(mic_a={"watch_dbfs": -4.0, "noise_dbfs": -75.0, "level_db": 14.0})
        os.environ["FAKE_TG_PACE"] = "4"                          # its first 20 seconds take 5
        again = support.a_run(id="55555555-5555-4555-8555-555555555555", reading_key="run-" + "e" * 32)
        self.server.queue.append(again)
        moved = []

        def abandoned():
            if self.level() < 14.0 and not moved:
                moved.append(self.level())
                self.server.abandoned.add(again["id"])
            return bool(moved) and self.states()[again["id"]].state == "abandoned"

        self.run_until(abandoned)
        self.assertEqual((len(moved), self.level(), cli._being_set), (1, 14.0, {}))

    def test_listening_to_the_stands_says_the_bridge_sets_them(self):
        self.server.queue.clear()
        os.environ["FAKE_TG_PACE"] = "100"
        for state, words, other in (("on", cli.SET_IN_A_TAKE, cli.WHERE_TO_LOOK),
                                    ("off", cli.WHERE_TO_LOOK, cli.SET_IN_A_TAKE)):
            self.bench.run("gain", state)
            code, text = self.bench.run("stations", "check")
            self.assertEqual(code, 0, text)
            self.assertIn("sound clipped on 100% of beats", text)
            self.assertIn(words, text)
            self.assertNotIn(other, text)
        self.assertEqual((self.level("mic_a"), self.level("mic_b")), (8.0, 20.0))    # it only listens


class TestTheCommand(PowerReserveCase):
    def test_it_shows_each_stands_microphone_and_changes_nothing(self):
        self.bench.microphones(mic_a={"automatic": True, "level_db": 8.0}, mic_c={})
        settings = config.load_settings()
        settings.stations = [{"key": "stand-1", "name": "Stand 1", "device": "", "position": "DU"},
                             {"key": "stand-2", "name": "Stand 2", "device": A, "position": "DU"},
                             {"key": "stand-3", "name": "Stand 3", "device": B, "position": "DU"},
                             {"key": "stand-4", "name": "Stand 4", "device": "mic-two", "position": "DU"}]
        config.save_settings(settings.check())
        code, text = self.bench.run("gain")
        self.assertEqual(code, 0, text)
        self.assertIn("Each stand's microphone is set as a take begins. Now:", text)
        self.assertIn("Stand 1 (the default input): left as it is, since it can be any microphone. To have it set, "
                      "give the stand its own: bench-bridge stations set stand-1", text)
        self.assertIn("Stand 2 (USB Audio Device): level 8 dB (the bridge takes it down to -12 dB), "
                      "automatic gain ON", text)
        self.assertIn("Windows would not show its controls (Windows answered 0x80070490)", text)
        self.assertIn("Stand 4 (Stand-in Microphone): left as it is (only a microphone on Windows is set)", text)
        self.assertIs(self.bench.microphone("mic_a")["automatic"], True)
        for level, words in ((-4.0, "level -4 dB (found at 8 dB; the bridge takes it down to -12 dB)"),
                             (-12.0, "level -12 dB (found at 8 dB; as low as it goes)")):
            self.bench.microphones(mic_a={"level_db": level})     # as the bridge left it
            gain._keep(A, 8.0, level)
            self.assertIn(words, self.bench.run("gain")[1])

    def test_off_and_on_are_kept_and_a_new_setup_keeps_them(self):
        self.assertIs(config.load_settings().adjust_gain, True)                      # on from the start
        code, text = self.bench.run("gain", "off")
        self.assertIn("From now on the microphones are left as they are.", text)
        self.assertIn("start it again", text)
        self.bench.setup(self.server)
        self.assertIs(config.load_settings().adjust_gain, False)
        self.assertIn("Gain         the microphones are left as they are", self.bench.run("status")[1])
        self.bench.run("gain", "on")
        self.assertIs(config.load_settings().adjust_gain, True)
        self.assertIn("Gain         each stand's microphone is set as a take begins", self.bench.run("status")[1])

    def test_a_settings_file_that_says_something_else_is_refused(self):
        settings = config.load_settings()
        settings.adjust_gain = "no"
        with self.assertRaises(config.ConfigError):
            settings.check()

    def test_the_default_input_is_the_stands_own_microphone_where_the_computer_has_no_other(self):
        # 1.2.0: so a bench with one microphone, whose stand nobody gave it, has it set like any other.
        self.bench.microphones(mic_a={"level_db": 14.0, "watch_dbfs": -4.0}, mic_b={"state": "missing"})
        os.environ["FAKE_TG_PACE"] = "100"
        self.assertIn("Stand 1 (the default input): level 14 dB (the bridge takes it down to -12 dB)",
                      self.bench.run("gain")[1])
        folder = self.bench.root / "a take"
        self.assertEqual(cli._setting(config.load_settings(), "", folder, 80).device, A)
        self.assertEqual(cli._setting(config.load_settings(), None, folder, 80).how, gain.LEFT_ALONE)     # a recording
        for others in ({"mic_b": {"state": "ready"}}, {"mic_b": {"state": "missing"}, "mic_a": {"headset": True}},
                       {"mic_a": {"headset": False, "built_in": True}}):       # the stand's is unplugged
            self.bench.microphones(**others)
            self.assertEqual(cli._setting(config.load_settings(), "", folder, 80).how, gain.LEFT_ALONE, others)
        with mock.patch.object(gain, "_ask_windows", side_effect=gain.ControlError("no answer")):
            self.assertEqual(gain.own(""), "")

    @unittest.skipUnless(sys.platform == "win32", "only a microphone on Windows is set")
    def test_run_says_which_stand_it_cannot_set(self):
        words = ("Stand 1 listens to the default input, which can be any microphone, so that is left as it is. "
                 "To have the bridge set it for each watch, give the stand its own: bench-bridge stations set stand-1")
        self.assertIn(words, self.bench.run("run", "--polls", "1")[1])
        self.bench.run("gain", "off")
        self.assertIn(words, self.bench.run("run", "--polls", "1")[1])        # 1.2.0: its sound effects are, still
        self.bench.run("effects", "back")
        self.assertNotIn(words, self.bench.run("run", "--polls", "1")[1])
        self.bench.run("gain", "on")
        self.assertIn(words, self.bench.run("run", "--polls", "1")[1])
        self.bench.microphones(mic_a={})
        self.assertNotIn(words, self.bench.run("run", "--polls", "1")[1])     # there is no other
        self.bench.microphones(mic_b={})
        self.bench.run("stations", "set", "stand-1", "--device", A)
        self.assertNotIn("default input", self.bench.run("run", "--polls", "1")[1])
        settings = config.load_settings()                         # and it names the one it is
        settings.stations = [{"key": "stand-1", "name": "Stand 1", "device": A, "position": "DU"},
                             {"key": "stand-2", "name": "Stand 2", "device": "", "position": "DU"}]
        config.save_settings(settings.check())
        self.assertIn(words.replace("Stand 1", "Stand 2").replace("stand-1", "stand-2"),
                      self.bench.run("run", "--polls", "1")[1])

    def test_picking_a_microphone_that_clips_says_the_bridge_sets_it(self):
        self.bench.microphones(mic_a={"level_db": 23.0, "watch_dbfs": 0.0})
        os.environ["FAKE_TG_PACE"] = "100"
        cli._interactive = lambda: True
        answers = iter(["", "2"])                                 # the watch is on; the second free one
        with mock.patch.object(cli, "_ask", lambda *_args, **_kwargs: next(answers)):
            code, text = self.bench.run("stations", "set", "stand-1")
        self.assertEqual(code, 0, text)
        self.assertIn(cli.SET_IN_A_TAKE, text)
        self.assertNotIn(cli.WHERE_TO_LOOK, text)


class TestTheProgramThatAsksWindows(unittest.TestCase):
    """winmic.py itself, given only a microphone that cannot be there."""

    PROGRAM = Path(gain.__file__).with_name("winmic.py")
    NOBODY = "{0.0.1.00000000}.{00000000-0000-4000-8000-000000000000}"

    def ask(self, *args):
        done = subprocess.run([sys.executable, "-I", str(self.PROGRAM), *args], capture_output=True, timeout=60)
        self.assertEqual(done.stderr, b"")
        return done.returncode, json.loads(done.stdout)

    def test_it_is_what_the_bridge_runs_when_nothing_replaces_it(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("BENCH_BRIDGE_WINMIC_CMD", None)
            self.assertEqual(gain._program(), [sys.executable, "-I", str(self.PROGRAM)])

    def test_a_microphone_that_is_not_there_is_an_answer_not_a_crash(self):
        for args in (("read", self.NOBODY), ("automatic-off", self.NOBODY), ("level", self.NOBODY, "0")):
            code, answer = self.ask(*args)
            self.assertEqual((code, list(answer)), (1, ["error"]))
            self.assertRegex(answer["error"], r"\A(Windows answered 0x[0-9a-f]{8}|a microphone's controls are "
                                              r"only set on Windows)\Z")

    def test_what_closing_windows_side_leaves_behind_is_not_taken_for_an_error(self):
        # CoUninitialize answers nothing. Through OleDLL what is left where an answer would be is read as
        # one, and can be raised: after a change was made, and before that was said.
        class Ole:
            def __init__(self, name, **_):
                self.CoUninitialize = mock.Mock(restype="an answer", side_effect=lambda: closed.append(
                    (name, self.CoUninitialize.restype)))

        closed = []
        with mock.patch.object(winmic.ctypes, "WinDLL", Ole, create=True), mock.patch.object(
                winmic.ctypes, "OleDLL", side_effect=AssertionError("read as an answer"), create=True):
            winmic._let_go()
        self.assertEqual(closed, [("ole32", None)])

    def test_a_look_answers_for_each_microphone_whether_it_is_there(self):
        code, answer = self.ask("look", self.NOBODY, self.NOBODY)
        if sys.platform == "win32":
            self.assertIn((code, answer), [(0, {"microphones": [{"state": state}] * 2}) for state in
                                           ("missing", "unknown")])
        else:
            self.assertEqual((code, list(answer)), (1, ["error"]))

    def test_it_does_four_things_and_turning_the_automatic_gain_on_is_not_one(self):
        for args in ((), ("read",), ("look",), ("automatic-on", self.NOBODY), ("mute", self.NOBODY),
                     ("level", self.NOBODY), ("level", self.NOBODY, "nan"), ("level", self.NOBODY, "loud"),
                     ("read", self.NOBODY, "0")):
            self.assertEqual(self.ask(*args), (1, {"error": "not something this program does"}), args)


if __name__ == "__main__":
    unittest.main()
