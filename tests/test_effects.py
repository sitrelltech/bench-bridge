# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""The sound effects a computer puts on a stand's microphone, turned off by the bridge (1.2.0; effects.py).

A program of a computer's maker ran on the sound of every microphone plugged into it, inside
Windows' one sound engine, and crashed it at about one opening in sixteen, which ends every
recording on the computer. Its class ids taken off the microphones, the crashes went on: Windows
had read them before. With each microphone switched off and on as well, none of 410 openings
crashed. Taken off while the microphone was on, it could still be loaded once more, by an engine
that had not had it. So: whoever made it, off, while the microphone is off. None of 320 did then.

The microphones are made up (fake_winmic.py), and so is Windows itself in TestWhatWindowsIsAsked:
no test touches a real one.
"""

import contextlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import fake_winmic
import support
from bench_bridge import cli, config, effects, gain, lock, runs, winmic
from test_power_reserve import PowerReserveCase

A, B = "wasapi:{mic_a}", "wasapi:{mic_b}"
ONE, TWO, THREE = (f"{{0F0F0F0F-0000-4000-8000-00000000000{n}}}" for n in (1, 2, 3))
CALLED = {ONE: "A maker's add-on", TWO: "Another of theirs", THREE: "A third"}
ATTACHED = {"13": [ONE], "15": [TWO]}
OFF_NOW = ("Stand 1's microphone: the sound effects this computer puts on it are off now ({}). They are for calls, "
           "and change how a watch sounds. To have them back: bench-bridge effects back\n")
ALL_OF_IT = OFF_NOW.format("A maker's add-on, Another of theirs, Audio enhancements")
NOT_OFF = "Stand 1's microphone: the bridge could not turn off the sound effects this computer puts on it ({})."


class EffectsCase(PowerReserveCase):
    """A bench whose first stand has a microphone of its own, with a maker's two programs on it and
    "Audio enhancements" on, as a new computer can have it."""

    def setUp(self):
        super().setUp()
        self.asked = []                                           # what winmic.py was asked to do
        patched = mock.patch.object(gain, "_ask_windows", self._answer)
        patched.start()
        self.addCleanup(patched.stop)
        os.environ["FAKE_TG_PACE"] = "200"
        self.has(effects=ATTACHED)
        self.stands(A)

    def _answer(self, *args):
        self.asked.append(args[0])
        said = fake_winmic.answer(args)
        if said is None:                                          # as gain._ask_windows has it
            raise gain.ControlError("the program that asks Windows ended without an answer (exit 1)")
        return said

    def has(self, name="mic_a", enhancements=True, **more):
        """This from now on, read by Windows as the microphone was plugged in."""
        self.bench.microphones(**{name: {"called": CALLED, "enhancements": enhancements, "switched": 0,
                                         "gone_on_with": more.get("effects", {}), **more}})

    def stands(self, *devices):
        settings = config.load_settings()
        settings.device = devices[0]
        settings.stations = [{"key": f"stand-{n}", "name": f"Stand {n}", "device": device, "position": "DU"}
                             for n, device in enumerate(devices, 1)]
        config.save_settings(settings.check())

    def stand(self, name="mic_a") -> tuple:
        """What is on its sound, whether the enhancements are on, how often it was switched off and on."""
        one = self.bench.microphone(name)
        return one.get("effects", {}), one["enhancements"], one["switched"]

    def reads(self) -> str:
        """A reading by hand, which must come to one."""
        code, text = self.bench.run("read", "3001", "1")
        self.assertEqual(code, 0, text)
        return text


class TestATake(EffectsCase):
    def test_what_a_computer_does_to_the_sound_is_off_before_the_microphone_opens(self):
        self.assertIn(ALL_OF_IT, self.reads())
        self.assertEqual((self.bench.opened(), self.stand()), ([("mic_a", [])], ({}, False, 1)))
        self.assertEqual(effects.kept(), {A: {"enhancements": True, "effects": ATTACHED,
                                              "names": ["A maker's add-on", "Another of theirs"]}})
        self.assertIn("Stand 1's microphone: sound effects turned off: A maker's add-on", self.bench.log_text())
        # And from then on it is only looked at.
        self.asked.clear()
        self.assertNotIn("sound effects", self.reads())
        self.assertEqual((self.asked.count("effects"), "effects-off" in self.asked), (1, False))
        self.assertEqual(self.stand(), ({}, False, 1))

    def test_windows_own_go_without_the_microphone_being_switched_off(self):
        self.has(effects={})
        self.assertIn(OFF_NOW.format("Audio enhancements"), self.reads())
        self.assertEqual((self.bench.opened(), self.stand()), ([("mic_a", [])], ({}, False, 0)))

    def test_what_is_attached_again_is_taken_off_again(self):
        self.reads()                                              # then it is plugged in anew, say
        self.has(effects={"13": [ONE], "6": THREE}, enhancements=False)
        self.assertIn(OFF_NOW.format("A maker's add-on, A third"), self.reads())
        self.assertEqual((self.bench.opened()[1:], self.stand()), ([("mic_a", [])], ({}, False, 1)))
        # What was found the first time is not forgotten over it.
        self.assertEqual(effects.kept()[A], {"enhancements": True, "effects": {**ATTACHED, "6": THREE},
                                             "names": ["A maker's add-on", "Another of theirs", "A third"]})

    def test_a_microphone_windows_will_not_have_changed_is_recorded_as_it_is(self):
        self.has(effects=ATTACHED, refuses=True)
        self.server.queue += [support.a_request(id=f"55555555-5555-4555-8555-55555555555{n}",
                                                reading_key=f"read-{n:032}") for n in range(3)]
        code, text = self.bench.run("run", "--polls", "3")
        self.assertEqual((code, len(self.server.readings), len(self.bench.opened())), (0, 3, 3), text)
        said = (NOT_OFF.format("Windows answered 0x80070005")
                + " Turn its Audio enhancements off in Windows' sound settings.\n")
        self.assertEqual((text.count("sound effects"), text.count(said)), (1, 1), text)      # once, not at every take
        self.assertEqual((self.bench.log_text().count("could not turn off"), self.asked.count("effects-off")), (1, 1))
        self.assertEqual(self.stand(), (ATTACHED, True, 0))

    def test_one_that_takes_the_change_and_goes_on_as_before_is_told_of_too(self):
        self.has(effects=ATTACHED, attached_again={"13": [ONE]})
        self.assertIn(NOT_OFF.format("Windows took the change, and nothing came of it"), self.reads())
        self.assertEqual(len(self.server.readings), 1)

    def test_a_program_that_ends_with_the_microphone_off_leaves_it_on_all_the_same(self):
        self.has(effects=ATTACHED, comes_off=1)
        self.assertIn(ALL_OF_IT, self.reads())
        self.assertEqual((self.bench.opened(), self.stand()), ([("mic_a", [])], ({}, False, 1)))
        self.assertEqual(self.bench.microphone("mic_a")["state"], "ready")

    def test_a_bridge_ended_with_the_microphone_off_switches_it_on_as_it_starts_again(self):
        def ended(*args):
            said = fake_winmic.answer(args)
            if args[0] == "effects-off":
                raise KeyboardInterrupt
            return said

        self.has(effects=ATTACHED, comes_off=1)
        with mock.patch.object(gain, "_ask_windows", ended), contextlib.suppress(KeyboardInterrupt):
            cli._effects_off(config.load_settings(), A)
        self.assertEqual((self.bench.microphone("mic_a")["state"], effects.kept()[A]["switching"]), ("disabled", True))
        code, text = self.bench.run("run", "--polls", "1")
        self.assertEqual((code, self.stand()), (0, ({}, False, 1)), text)
        self.assertEqual(self.bench.microphone("mic_a")["state"], "ready")
        self.assertEqual(effects.kept()[A], {"enhancements": True, "effects": ATTACHED,
                                             "names": ["A maker's add-on", "Another of theirs"]})

    def test_one_a_person_switched_off_stays_off(self):
        self.has(effects=ATTACHED, state="disabled")
        self.bench.run("run", "--polls", "1")
        self.assertEqual((self.bench.microphone("mic_a")["state"], self.stand(), effects.kept()),
                         ("disabled", (ATTACHED, True, 0), {}))

    def test_what_cannot_be_written_down_is_not_taken_off(self):
        (self.bench.data / "effects.json").mkdir(parents=True)
        self.assertIn(NOT_OFF.split("(")[0], self.reads())
        self.assertEqual((self.stand(), len(self.server.readings)), ((ATTACHED, True, 0), 1))

    def test_whatever_windows_does_the_take_goes_on(self):
        fails = (gain.ControlError("Windows did not answer within 10 seconds"), RuntimeError("a fault"))
        for n, fault in enumerate(fails, 1):
            effects._said.clear()
            with mock.patch.object(gain, "_ask_windows", side_effect=fault):
                self.assertIn(NOT_OFF.split("(")[0], self.reads())
            self.assertEqual(len(self.server.readings), n)

    def test_a_recording_played_in_its_place_touches_no_microphone(self):
        for argv in (("read", "3001", "1", "--file", "some.wav"), ("run", "--polls", "1", "--file", "some.wav")):
            self.assertEqual(self.bench.run(*argv)[0], 0)
        self.assertEqual((self.stand(), "effects" in self.asked), ((ATTACHED, True, 0), False))

    def test_another_maker_and_another_place_make_no_difference(self):
        everywhere = {str(place): [ONE, TWO] if place % 2 else THREE for place in winmic._EFFECTS}
        self.has(effects=everywhere, enhancements=False)
        self.reads()
        self.assertEqual((self.stand(), effects.kept()[A]["effects"]), (({}, False, 1), everywhere))


class TestTheOtherWaysItIsOpened(EffectsCase):
    def test_every_stands_as_the_bridge_starts(self):
        self.has("mic_b", effects={"5": TWO})
        self.stands(A, B)
        code, text = self.bench.run("run", "--polls", "1")
        self.assertEqual(code, 0, text)
        self.assertIn(ALL_OF_IT, text)
        self.assertIn("Stand 2's microphone: the sound effects this computer puts on it are off now", text)
        self.assertEqual((self.stand("mic_a"), self.stand("mic_b")), (({}, False, 1), ({}, False, 1)))

    def test_a_power_reserve_tests_before_its_first_read_and_before_that_starts_again(self):
        os.environ["FAKE_TG_PR_S"], os.environ["FAKE_TG_PACE"] = "1.0", "8"
        end, found = runs.end_first_read, []
        run = support.a_run(lift_deg=53.0)

        def ended(first):                                         # its level was wrong; and now this again
            end(first)
            self.has(effects=ATTACHED)

        def attached_once_it_runs(*_args, **_kwargs):
            if not found:
                found.append(self.stand())
                self.has(effects=ATTACHED, level_db=14.0, watch_dbfs=-4.0)
                self.server.queue.append(run)

        with mock.patch.object(runs, "prune", attached_once_it_runs), mock.patch.object(runs, "end_first_read", ended):
            code, text = self.run_until(lambda: bool(self.server.results))
        self.assertIn(code, (0, 130), text)
        self.assertEqual((found, len(self.first_reads()), self.stand()), ([({}, False, 1)], 2, ({}, False, 1)))
        self.assertEqual(self.bench.opened(), [("mic_a", [])] * 2)
        self.assertEqual((self.bench.log_text().count("sound effects turned off: "), text.count("are off now")), (3, 1))

    def test_not_one_a_power_reserve_test_records_from(self):
        settings = config.load_settings()
        run = runs.Run(id=support.RUN_ID, reading_key=support.RUN_KEY, station="stand-1", position="DU",
                       folder=str(config.runs_dir(settings) / "TST_power-reserve_a"), phase=runs.FIRST_READ)
        runs.save(run)
        cli._effects_off(settings, A)
        self.assertEqual((self.stand(), self.asked), ((ATTACHED, True, 0), []))
        cli._effects_off(settings, A, but=support.RUN_ID)         # but its own, as it starts
        self.assertEqual(self.stand(), ({}, False, 1))

    def test_the_default_input_only_where_it_can_be_no_other(self):
        self.stands("")
        for others, taken_off in (({"mic_b": {}}, False), ({"mic_b": {"state": "disabled"}}, True),
                                  ({"mic_b": {"built_in": True}}, True), ({"mic_b": {"headset": True}}, True),
                                  ({"mic_b": {"built_in": True, "default": True}}, False),
                                  ({"mic_a": {"headset": True}}, False), ({"mic_a": {"built_in": True}}, False)):
            Path(os.environ["FAKE_MICS"]).unlink()
            effects._said.clear()                                 # each is a program of its own, which has said nothing
            self.has(effects=ATTACHED)
            self.bench.microphones(**others)
            text = self.reads()
            self.assertEqual(self.stand()[0], {} if taken_off else ATTACHED, others)
            self.assertIs(ALL_OF_IT in text, taken_off)

    def test_an_input_that_is_not_windows_own_is_left_alone(self):
        cli._effects_off(config.load_settings(), "asio:something else")
        self.assertEqual(self.asked, [])

    def test_before_its_clock_is_measured_and_before_the_stands_are_listened_to(self):
        setup = ("setup", "--server", self.server.url, "--token-file", str(self.bench.token_file()), "--device", A)
        for argv in (("clock",), ("stations", "check"), setup):
            self.has(effects=ATTACHED)
            with mock.patch.object(cli, "_interactive", lambda: True), mock.patch.object(
                    cli, "_ask", lambda words, *_args, **_kwargs: "y" if "clock now?" in words else ""):
                code, text = self.bench.run(*argv)
            self.assertEqual((code, self.stand()), (0, ({}, False, 1)), text)
        self.assertEqual({tuple(on) for _, on in self.bench.opened()}, {()})


class TestTheCommand(EffectsCase):
    def test_it_shows_what_is_on_each_stand_and_changes_nothing(self):
        self.has("mic_b", effects={}, enhancements=False)
        self.stands(A, B, "", "mic-two")
        code, text = self.bench.run("effects")
        self.assertEqual(code, 0, text)
        self.assertIn("The sound effects this computer puts on a stand's microphone are turned off. Now:\n", text)
        self.assertIn("Stand 1 (USB Audio Device): on: A maker's add-on, Another of theirs, Audio enhancements\n", text)
        self.assertIn("Stand 2 (USB Audio Device): none on\n", text)
        self.assertIn("Stand 3 (the default input): left as it is, since it can be any microphone.", text)
        self.assertIn("Stand 4 (Stand-in Microphone): left as it is (only a microphone on Windows is set)", text)
        self.assertEqual(self.stand(), (ATTACHED, True, 0))
        self.reads()
        self.assertIn("Stand 1 (USB Audio Device): none on (the bridge turned off A maker's add-on, Another of theirs, "
                      "Audio enhancements)\n", self.bench.run("effects")[1])

    def test_a_name_in_letters_the_window_has_not_stops_nothing(self):
        self.has(effects={"13": [ONE]}, called={ONE: "\u97f3\u6548"})
        done = subprocess.run([sys.executable, "-m", "bench_bridge", "effects"], cwd=Path(cli.__file__).parents[1],
                              env={**os.environ, "PYTHONIOENCODING": "cp1252"}, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn(b"Stand 1 (USB Audio Device): on: ??, Audio enhancements", done.stdout)

    def test_back_puts_them_back_as_they_were_and_leaves_them(self):
        self.reads()
        code, text = self.bench.run("effects", "back")
        self.assertEqual(code, 0, text)
        self.assertIn("Stand 1's microphone: its sound effects are back as they were.\n", text)
        self.assertIn("The sound effects this computer puts on a microphone are left as they are. Now:", text)
        self.assertEqual((self.stand(), effects.kept()), ((ATTACHED, True, 2), {}))
        self.assertNotIn("sound effects", self.reads())           # and it opens with them on
        self.assertEqual(self.bench.opened()[-1],
                         ("mic_a", ["A maker's add-on", "Another of theirs", "Audio enhancements"]))
        self.assertIn("Effects      the sound effects this computer puts on a microphone are left as they are",
                      self.bench.run("status")[1])
        self.bench.setup(self.server)                             # a new setup keeps it so
        self.assertIs(config.load_settings().effects_off, False)
        self.stands(A)
        self.assertIn(ALL_OF_IT, self.bench.run("effects", "off")[1])
        self.assertEqual(self.stand(), ({}, False, 3))
        self.assertIn("Effects      the sound effects this computer puts on a stand's microphone are turned off",
                      self.bench.run("status")[1])

    def test_a_microphone_that_does_not_take_them_back_is_said_and_can_be_done_again(self):
        self.reads()
        self.bench.microphones(mic_a={"refuses": True})
        code, text = self.bench.run("effects", "back")
        self.assertEqual(code, 1, text)
        self.assertIn("Stand 1's microphone: its sound effects are off still (Windows answered 0x80070005).", text)
        self.assertEqual(effects.kept()[A]["effects"], ATTACHED)
        self.bench.microphones(mic_a={"refuses": False, "comes_off": 1})              # and now it is ended half-way
        self.assertEqual(self.bench.run("effects", "back")[0], 0)
        self.assertEqual((self.stand(), self.bench.microphone("mic_a")["state"], effects.kept()),
                         ((ATTACHED, True, 2), "ready", {}))

    def test_not_while_the_bridge_runs_nor_on_one_a_test_records_from(self):
        self.reads()
        settings = config.load_settings()
        with lock.held():
            code, text = self.bench.run("effects", "back")
        self.assertEqual((code, self.stand(), config.load_settings().effects_off), (2, ({}, False, 1), True), text)
        self.assertIn("Close its window, do this, and start it again.", text)
        run = runs.Run(id=support.RUN_ID, reading_key=support.RUN_KEY, station="stand-1", position="DU",
                       folder=str(config.runs_dir(settings) / "TST_power-reserve_a"), phase=runs.FIRST_READ)
        runs.save(run)
        code, text = self.bench.run("effects", "back")
        self.assertEqual((code, self.stand()), (1, ({}, False, 1)))
        self.assertIn("its sound effects are off still (a Power Reserve Test records from it, or may: do this again "
                      "once it is over).", text)

    def test_a_settings_file_that_says_something_else_is_refused(self):
        settings = config.load_settings()
        self.assertIs(settings.effects_off, True)                 # off from the start, with nobody asked
        settings.effects_off = "yes"
        with self.assertRaises(config.ConfigError):
            settings.check()


class _Made(winmic._Settings):
    """A microphone's settings in a Windows made up for a test: what was done to it, in `done`."""

    def __init__(self, attached: dict, enhancements_off=None):
        self.held = {(bytes(winmic._ATTACHED), int(place)): holds for place, holds in attached.items()}
        self.held[(bytes(winmic._ENHANCEMENTS[0]), winmic._ENHANCEMENTS[1])] = enhancements_off
        self.is_on, self.done, self.fails = True, [], []

    state = property(lambda self: "ready" if self.is_on else "disabled")

    def _get(self, group, number, of_effects=True):
        return self.held.get((bytes(group), number))

    def _put(self, group, number, holds):
        self.done.append((number if bytes(group) == bytes(winmic._ATTACHED) else "enhancements", holds, self.is_on))
        if "put" in self.fails:
            raise OSError("refused")
        self.held[(bytes(group), number)] = holds

    def _switch(self, on):
        what = "on" if on else "off"
        self.done.append(what)
        if what in self.fails:
            self.fails.remove(what)
            raise OSError("busy")
        self.is_on = on


class _Inputs:
    """Windows, with these inputs ready: each its name, what it is plugged into and its kind."""

    def __init__(self, ready, default):
        self.ready, self.default = ready, default

    def make(self, index, _types, *args):
        if (index, args) == (3, (1, 1)):                          # the list of those that record and are ready
            return mock.Mock(value=lambda _index, _kind: len(self.ready),
                             make=lambda _index, _types, at: _Input(*self.ready[at]))
        if (index, args) == (4, (1, 0)) and self.default:         # the default one, to a program that records
            return _Input(*self.default)
        raise OSError("not found")


class _Input:
    def __init__(self, name, plugged_into, kind):
        self.name, self.settings = name, {winmic._BUS[1]: plugged_into, winmic._KIND[1]: kind}

    def value(self, _index, _kind):
        return self.name


class TestWhatWindowsIsAsked(unittest.TestCase):
    def setUp(self):
        for patched in (mock.patch.object(winmic, "_called", lambda program: CALLED.get(program, program)),
                        mock.patch.object(winmic.time, "sleep")):
            patched.start()
            self.addCleanup(patched.stop)

    def test_programs_are_changed_while_the_microphone_is_off_and_it_is_on_after(self):
        # One taken off while the microphone was on was loaded once more by an engine that had not had it.
        made = _Made(ATTACHED)
        self.assertEqual(made.stand(), {"state": "ready", "enhancements": True, "effects": ATTACHED,
                                        "names": ["A maker's add-on", "Another of theirs"]})
        self.assertEqual(made.change(dict.fromkeys(ATTACHED), False),
                         {"state": "ready", "enhancements": False, "effects": {}, "names": []})
        self.assertEqual(made.done, [("enhancements", 1, True), "off", (13, None, False), (15, None, False), "on"])
        made.done.clear()
        self.assertEqual(made.change(ATTACHED, True)["effects"], ATTACHED)
        self.assertEqual(made.done, [("enhancements", 0, True), "off", (13, [ONE], False), (15, [TWO], False), "on"])

    def test_the_switch_alone_is_turned_with_the_microphone_on(self):
        made = _Made({})
        made.change({}, False)
        self.assertEqual(made.done, [("enhancements", 1, True)])
        made = _Made(ATTACHED)
        made.is_on = False                                        # a person switched it off: it stays off
        made.change(dict.fromkeys(ATTACHED), False)
        self.assertEqual((made.done, made.is_on),
                         ([("enhancements", 1, False), (13, None, False), (15, None, False)], False))

    def test_it_comes_on_whatever_is_refused_and_is_asked_again_until_it_does(self):
        made = _Made(ATTACHED)
        made.fails = ["put", "on", "on"]
        with self.assertRaises(OSError):
            made.change(dict.fromkeys(ATTACHED), None)
        self.assertEqual((made.is_on, made.done), (True, ["off", (13, None, False), "on", "on", "on"]))
        made.done, made.fails = [], ["off"]                       # one that cannot be switched off: the switch at least
        with self.assertRaises(OSError):
            made.change(dict.fromkeys(ATTACHED), False)
        self.assertEqual((made.is_on, made.done, made.stand()["enhancements"]),
                         (True, [("enhancements", 1, True), "off", "on"], False))
        made.fails = ["on"] * 10 ** 6
        with mock.patch.object(winmic, "SWITCHES_S", 0.05), self.assertRaisesRegex(OSError, "busy"):
            made.read_again()

    def test_one_place_can_hold_several_and_what_is_no_program_is_none(self):
        none = "{00000000-0000-0000-0000-000000000000}"
        made = _Made({"5": ONE, "6": none, "7": "", "8": 3, "13": [ONE, TWO, none], "14": [], "3": [THREE], "0": THREE})
        self.assertEqual(made.stand()["effects"], {"5": ONE, "13": [ONE, TWO, none]})
        self.assertEqual(made.stand()["names"], ["A maker's add-on", "Another of theirs"])

    def test_the_default_input_is_a_stands_where_it_is_the_only_one_on_usb_and_no_headset(self):
        stick, other, headset, inside = ("stick", "USB", 4), ("other", "USB", 4), ("headset", "USB", 5), \
            ("inside", "HDAUDIO", 4)
        for ready, default, only in (([stick], stick, "stick"), ([inside, stick, headset], stick, "stick"),
                                     ([inside, stick], inside, None), ([headset, stick], headset, None),
                                     ([stick, other], stick, None), ([headset], headset, None),
                                     ([inside], inside, None), ([("unknown", None, 4)], ("unknown", None, 4), None),
                                     ([], None, None)):
            windows = _Inputs(ready, default)
            with mock.patch.object(winmic, "_windows", lambda: windows), \
                    mock.patch.object(winmic, "_setting_of", lambda one, _group, number: one.settings[number]):
                self.assertEqual(winmic._only(), {"id": only}, (ready, default))


class TestTheProgramThatAsksWindows(unittest.TestCase):
    """winmic.py itself, given only a microphone that cannot be there."""

    NOBODY = "{0.0.1.00000000}.{00000000-0000-4000-8000-000000000000}"

    def ask(self, *args):
        done = subprocess.run([sys.executable, "-I", str(Path(gain.__file__).with_name("winmic.py")), *args],
                              capture_output=True, timeout=60)
        self.assertEqual(done.stderr, b"")
        return done.returncode, json.loads(done.stdout)

    def test_a_program_goes_by_the_name_its_maker_gave_it(self):
        def value(path, name):
            if (path, name) not in named:
                raise FileNotFoundError(path)
            return named[path, name], 1

        registry = mock.Mock(KEY_READ=1, KEY_WOW64_64KEY=2, QueryValueEx=value,
                             OpenKey=lambda _hive, path, *_how: contextlib.nullcontext(path.split("\\")[-2]))
        audio, all_of_them = ("AudioProcessingObjects", "FriendlyName"), ("CLSID", "")
        with mock.patch.dict(sys.modules, winreg=registry):
            for named, called in (({audio: "A maker's ", all_of_them: "x"}, "A maker's"), ({all_of_them: "x"}, "x"),
                                  ({audio: "@maker.dll,-5", all_of_them: "x"}, "x"), ({audio: " "}, ONE), ({}, ONE)):
                self.assertEqual(winmic._called(ONE), called)

    @unittest.skipUnless(sys.platform == "win32", "only Windows has any")
    def test_one_that_is_not_there_has_none_on_it_and_none_can_be_taken_off(self):
        code, answer = self.ask("effects", self.NOBODY)
        if "error" not in answer:                                 # a computer with no sound service answers with that
            self.assertEqual((code, answer), (0, {"state": "missing", "enhancements": False, "effects": {},
                                                  "names": []}))
        back = ("effects-back", json.dumps({"enhancements": True, "effects": {}}))
        for args in (("effects-off",), ("read-again",), back):
            code, answer = self.ask(args[0], self.NOBODY, *args[1:])
            self.assertEqual((code, list(answer)), (1, ["error"]), args)
            self.assertRegex(answer["error"], r"\AWindows answered 0x[0-9a-f]{8}\Z")

    def test_only_what_it_took_off_can_be_put_on(self):
        refused = (1, {"error": "not something this program does"})
        for was in ("", "[]", "{}", '{"enhancements": 1, "effects": {}}', '{"enhancements": true, "effects": []}',
                    '{"enhancements": true, "effects": {"3": ["%s"]}}' % ONE,
                    '{"enhancements": true, "effects": {"13": 7}}',
                    '{"enhancements": true, "effects": {"13": ["C:/a/program.dll"]}}'):
            self.assertEqual(self.ask("effects-back", self.NOBODY, was), refused, was)


if __name__ == "__main__":
    unittest.main()
