# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""One microphone's own controls in Windows: its level and its automatic gain (1.0.0), and what else
this computer does to its sound (1.2.0).

gain.py and effects.py run this file as a program of its own and read the one JSON document it prints:

    python -I winmic.py read ID              the controls as they stand
    python -I winmic.py automatic-off ID     turn its automatic gain off
    python -I winmic.py level ID DB          set its level, in dB
    python -I winmic.py look ID [ID ...]     how each of them stands, changing nothing (1.1.0)
    python -I winmic.py only                 the ID of the default input, if a stand can be on no other (1.2.0)
    python -I winmic.py effects ID           what is done to its sound, changing nothing (1.2.0)
    python -I winmic.py effects-off ID       have nothing done to it
    python -I winmic.py effects-back ID WAS  as it was, WAS being what `effects` printed of it then
    python -I winmic.py read-again ID        have Windows read anew what it does to its sound

ID is Windows' own name for the microphone. The first three print how the controls stand once it is
done, {"automatic", "level_db", "lowest_db", "highest_db", "step_db", "hardware"}, a control
the microphone has not as null; or {"error": "..."} with exit code 1. `look` prints
{"microphones": [...]}, one for each ID in their order: its "state" (ready, missing, disabled or
unknown) and, of one that is ready, its controls, where Windows shows them. `only` prints {"id"}, null
unless the default input is the one microphone on USB that is no headset. The last four print
{"state", "enhancements", "effects", "names"} as they stand once it is done: whether Windows'
"Audio enhancements" are on for it, the programs attached to its sound (by the number of the setting
each is in: _EFFECTS), and what their makers call them.

It is a program of its own because it calls into Windows through ctypes. A sound driver that
never answers, or a call that goes wrong inside Windows, then ends this program, and not
`bench-bridge run`, which watches tests that record for days. It imports nothing of the
bridge, so it runs by its path alone.

It touches the one microphone it is given and nothing else: no other input, not which input is
the default, no mute. It can turn an automatic gain off and never on.

Windows goes on with the programs it had read of a microphone, whichever are taken off it since, until
the microphone is plugged in or switched on again. So they are taken off, or put back, while it is
switched off, for a moment, which ends whatever records from it. Windows then gives it back its place
as the default input, where it had it.

The interfaces are Windows' public Core Audio ones, as Microsoft documents them:
IAudioEndpointVolume holds the level (the slider in the input's Properties, here in dB), and
the automatic gain (the AGC box there) is an IAudioAutoGainControl on one of the parts of the
microphone's own hardware. They are found from its connector on, the way its sound goes, toward
the computer (IPart::EnumPartsOutgoing): nothing comes into a microphone, so the other way there
are none, and a walk that way finds no switch on any.

What is done to its sound stands in Windows' settings for it, which Microsoft documents too (the
PKEY_FX_ and PKEY_CompositeFX_ ones, and PKEY_AudioEndpoint_Disable_SysFx). How a program changes them
without an administrator it does not document: that is done as Windows' own Sound control panel does
(IPolicyConfig), and so is switching a microphone off and on. So before anything is changed that way
the microphone's name is read by it and by the documented one, and unless both give the same,
nothing is.
"""

import contextlib
import ctypes
import json
import math
import re
import sys
import time
import uuid

MOST_PARTS = 64          # a microphone has a handful; a driver whose parts go round in a ring ends here
SWITCHES_S = 3.0         # a microphone is off, and on again, in much less


class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16),
                ("d", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    return _GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


# What each is, and where its functions stand in its table (after IUnknown's three, 0 to 2).
_ENUMERATOR = _guid("bcde0395-e52f-467c-8e3d-c4579291692e")      # the MMDeviceEnumerator class
_I_ENUMERATOR = _guid("a95664d2-9614-4f35-a746-de8db63617e6")    # IMMDeviceEnumerator: GetDevice 5
_I_TOPOLOGY = _guid("2a07407e-6497-4a18-9787-32f79bd0d98f")      # IDeviceTopology: GetConnector 4
_I_PART = _guid("ae2de0e4-5bca-4f2d-aa46-5d13f8fdb3a9")          # IPart: GetLocalId 4, EnumPartsIncoming 10, Activate 13
_I_AUTOMATIC = _guid("85401fd4-6de4-4b9d-9869-2d6753a82f3c")     # IAudioAutoGainControl: GetEnabled 3, SetEnabled 4
_I_VOLUME = _guid("5cdf2c82-841e-4546-9722-0cf74078229a")        # IAudioEndpointVolume: SetMasterVolumeLevel 6,
#                                                                  GetMasterVolumeLevel 8, QueryHardwareSupport 19,
#                                                                  GetVolumeRange 20
_POLICY = _guid("870af99c-171d-4f9e-af0d-e63df40c2bc9")          # what the Sound control panel changes settings with
_I_POLICY = _guid("f8679f50-850a-41cf-9c72-430f290290c8")
# IPolicyConfig: GetPropertyValue 11, SetPropertyValue 12, SetEndpointVisibility 14
# IMMDeviceEnumerator hands out an IMMDevice: Activate 3, OpenPropertyStore 4 (its settings to read, an
# IPropertyStore: GetValue 5), GetId 5, GetState 6; a list of them, EnumAudioEndpoints 3 (GetCount 3, Item 4); and
# the default one, GetDefaultAudioEndpoint 4.
# What it answers there, and what the enumerator does to an ID Windows does not know (ERROR_NOT_FOUND). Unplugged is
# a socket on the computer with nothing in it.
_STATES = {1: "ready", 2: "disabled", 4: "missing", 8: "missing"}      # active, disabled, not present, unplugged
_NOT_FOUND = 0x80070490
_EVERY_CONTEXT = 23                                              # CLSCTX_ALL
_HARDWARE_VOLUME = 1                                             # ENDPOINT_HARDWARE_SUPPORT_VOLUME


class _Object:
    """One of Windows' objects: `call` runs the function at an index of its table, and `make`
    one whose last argument hands back another object. A call Windows refuses raises OSError."""

    held = []                            # every one handed out, for _let_go

    def __init__(self, pointer):
        self.pointer = pointer
        self.held.append(self)

    def function(self, index: int, answers, *types):
        table = ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(answers, ctypes.c_void_p, *types)(table[index])

    def call(self, index: int, types=(), *args) -> None:
        self.function(index, ctypes.HRESULT, *types)(self.pointer, *args)

    def make(self, index: int, types=(), *args) -> "_Object":
        out = ctypes.c_void_p()
        self.call(index, (*types, ctypes.POINTER(ctypes.c_void_p)), *args, ctypes.byref(out))
        return _Object(out.value)

    def value(self, index: int, kind):
        out = kind()
        self.call(index, (ctypes.POINTER(kind),), ctypes.byref(out))
        return out.value


def _let_go() -> None:
    """Hand everything back, the last taken first, and close Windows' side of it (CoUninitialize).
    A program that ends holding it leaves that to Windows, which does it a moment later, while a
    take records from the same microphone."""
    while _Object.held:
        thing = _Object.held.pop()
        thing.function(2, ctypes.c_ulong)(thing.pointer)          # IUnknown::Release
    done = ctypes.WinDLL("ole32").CoUninitialize        # it answers nothing: OleDLL would take what is
    done.restype = None                                 # left in its place for an error, and raise it
    done()


def _windows() -> _Object:
    """What knows every sound device of the computer (an IMMDeviceEnumerator)."""
    ctypes.OleDLL("ole32").CoInitializeEx(None, 0)
    return _new(_ENUMERATOR, _I_ENUMERATOR)


def _new(kind: _GUID, interface: _GUID) -> _Object:
    out = ctypes.c_void_p()
    ctypes.OleDLL("ole32").CoCreateInstance(ctypes.byref(kind), None, _EVERY_CONTEXT, ctypes.byref(interface),
                                            ctypes.byref(out))
    return _Object(out.value)


def _microphone(windows: _Object, endpoint: str) -> _Object:
    """The microphone Windows calls `endpoint` (an IMMDevice)."""
    return windows.make(5, (ctypes.c_wchar_p,), endpoint)


def _code(exc: OSError) -> int:
    return (getattr(exc, "winerror", None) or 0) & 0xFFFFFFFF


def _open(microphone: _Object, interface: _GUID) -> _Object:
    """IMMDevice::Activate: the microphone's level, or its parts."""
    return microphone.make(3, (ctypes.POINTER(_GUID), ctypes.c_uint, ctypes.c_void_p),
                           ctypes.byref(interface), _EVERY_CONTEXT, None)


def _automatic_gain(microphone: _Object):
    """The microphone's automatic gain switch, or None when it has none. Its hardware is on the
    other side of its connector, and the switch is on one of the parts its sound goes through."""
    try:
        connector = _open(microphone, _I_TOPOLOGY).make(4, (ctypes.c_uint,), 0)
        waiting = [connector.make(8).make(0, (ctypes.POINTER(_GUID),), ctypes.byref(_I_PART))]
    except OSError:
        return None                      # nothing behind it to look through: no switch
    seen = set()
    while waiting and len(seen) < MOST_PARTS:
        part = waiting.pop(0)
        try:
            name = part.value(4, ctypes.c_uint)
        except OSError:
            continue
        if name in seen:
            continue
        seen.add(name)
        try:
            return part.make(13, (ctypes.c_uint, ctypes.POINTER(_GUID)), _EVERY_CONTEXT,
                             ctypes.byref(_I_AUTOMATIC))
        except OSError:
            pass                         # this part is not one that has it
        try:
            found = part.make(11)        # EnumPartsOutgoing
            waiting += [found.make(4, (ctypes.c_uint,), at) for at in range(found.value(3, ctypes.c_uint))]
        except OSError:
            pass                         # the sound goes no further: the end of the way to the computer
    return None


def _stand(microphone: _Object, automatic) -> dict:
    """How the microphone's controls stand now."""
    level = _open(microphone, _I_VOLUME)
    lowest, highest, step = ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
    pointer = ctypes.POINTER(ctypes.c_float)
    level.call(20, (pointer, pointer, pointer), ctypes.byref(lowest), ctypes.byref(highest), ctypes.byref(step))
    return {
        "automatic": None if automatic is None else bool(automatic.value(3, ctypes.c_int)),
        "level_db": round(level.value(8, ctypes.c_float), 3),
        "lowest_db": round(lowest.value, 3), "highest_db": round(highest.value, 3),
        "step_db": round(step.value, 3),
        "hardware": bool(level.value(19, ctypes.c_uint) & _HARDWARE_VOLUME),
    }


def _look(windows: _Object, endpoint: str) -> dict:
    """How one microphone stands. One that is ready and shows no controls is ready all the same."""
    try:
        microphone = _microphone(windows, endpoint)
        state = _STATES.get(microphone.value(6, ctypes.c_uint), "unknown")
    except OSError as exc:
        return {"state": "missing" if _code(exc) == _NOT_FOUND else "unknown"}
    try:
        return {"state": state, **(_stand(microphone, _automatic_gain(microphone)) if state == "ready" else {})}
    except OSError:
        return {"state": state}


def _only() -> dict:
    windows, stands = _windows(), []
    found = windows.make(3, (ctypes.c_int, ctypes.c_uint), 1, 1)                # what records, and is ready
    for at in range(found.value(3, ctypes.c_uint)):
        microphone = found.make(4, (ctypes.c_uint,), at)
        if _setting_of(microphone, *_BUS) == "USB" and _setting_of(microphone, *_KIND) not in _FOR_CALLS:
            stands.append(microphone.value(5, ctypes.c_wchar_p))
    if len(stands) != 1:
        return {"id": None}
    default = windows.make(4, (ctypes.c_int, ctypes.c_int), 1, 0).value(5, ctypes.c_wchar_p)    # Timegrapher's too
    return {"id": default if default == stands[0] else None}


_CONTROLS = ("read", "automatic-off", "level")


def _do(what: str, endpoint: str, level) -> dict:
    microphone = _microphone(_windows(), endpoint)
    automatic = _automatic_gain(microphone)
    if what == "automatic-off" and automatic is not None:
        automatic.call(4, (ctypes.c_int, ctypes.c_void_p), 0, None)
    elif what == "level":
        _open(microphone, _I_VOLUME).call(6, (ctypes.c_float, ctypes.c_void_p), level, None)
    return _stand(microphone, automatic)


# ─────────────────────────── What is done to its sound (1.2.0) ───────────────────────────
#
# Windows names a setting by its group and its number in that (a PROPERTYKEY). One holds nothing, a number, a text or
# a list of texts (a PROPVARIANT). The programs attached to a microphone's sound are in one group: each setting is a
# place on the way of the sound, and holds the class id of the program there, or a list of them.

_ATTACHED = _guid("d04e05a6-594b-4fb6-a80d-01af5eed7d1d")
_EFFECTS = (1, 2, *range(5, 21))         # the places; the group's other numbers say how the programs are shown
_ENHANCEMENTS = (_guid("1da5d803-d492-4edd-8c23-e0c0ffee7f0e"), 5)      # "Audio enhancements": 1 is off, all else on
_NAME = (_guid("a45c254e-df1c-4efd-8020-67d146a850e0"), 14)             # the microphone's own name
_BUS = (_guid("a45c254e-df1c-4efd-8020-67d146a850e0"), 24)              # what it is plugged into
_KIND = (_guid("1da5d803-d492-4edd-8c23-e0c0ffee7f0e"), 0)              # what kind of thing it is
_FOR_CALLS = (3, 5, 6)                                                  # headphones, a headset, a handset
_NUMBER, _TEXT, _TEXTS = 19, 31, 0x101F                                 # VT_UI4, VT_LPWSTR, a VT_VECTOR of those
_CLASS_RE = re.compile(r"\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}")


class _Key(ctypes.Structure):
    _fields_ = [("group", _GUID), ("number", ctypes.c_uint32)]


class _Texts(ctypes.Structure):
    _fields_ = [("many", ctypes.c_uint32), ("first", ctypes.POINTER(ctypes.c_wchar_p))]


class _Held(ctypes.Union):
    _fields_ = [("number", ctypes.c_uint32), ("text", ctypes.c_wchar_p), ("texts", _Texts)]


class _Value(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint16), ("unused", ctypes.c_uint16 * 3), ("held", _Held)]

    def taken(self):
        """What it holds: None for nothing (and for a kind no setting here has), a number, a text or a
        list of texts. What Windows lent for it is given back."""
        held = None
        if self.kind == _NUMBER:
            held = self.held.number
        elif self.kind == _TEXT:
            held = self.held.text
        elif self.kind == _TEXTS:
            held = [self.held.texts.first[at] or "" for at in range(self.held.texts.many)]
        ctypes.OleDLL("ole32").PropVariantClear(ctypes.byref(self))
        return held

    @classmethod
    def of(cls, holds) -> "_Value":
        value = cls()                    # of kind 0: nothing
        if isinstance(holds, int):
            value.kind, value.held.number = _NUMBER, holds
        elif isinstance(holds, str):
            value.kind, value.held.text = _TEXT, holds
        elif holds:
            value.kind = _TEXTS
            value.held.texts = _Texts(len(holds), (ctypes.c_wchar_p * len(holds))(*holds))
        return value


def _setting_of(microphone: _Object, group: _GUID, number: int):
    """One of a microphone's settings, read the way Microsoft documents."""
    value = _Value()
    microphone.make(4, (ctypes.c_uint,), 0).call(5, (ctypes.POINTER(_Key), ctypes.POINTER(_Value)),
                                                 ctypes.byref(_Key(group, number)), ctypes.byref(value))
    return value.taken()


class _NotThisWay(Exception):
    """This Windows does not keep a microphone's settings the way this program knows."""


class _Settings:
    """What Windows does to the sound of the microphone it calls `endpoint`."""

    def __init__(self, windows: _Object, endpoint: str):
        self.endpoint, self.microphone = endpoint, _microphone(windows, endpoint)
        self.policy = _new(_POLICY, _I_POLICY)
        name = _setting_of(self.microphone, *_NAME)
        if not name or name != self._get(*_NAME, of_effects=False):
            raise _NotThisWay("this Windows keeps a microphone's settings in a way the bridge does not know")

    def _get(self, group: _GUID, number: int, of_effects: bool = True):
        value = _Value()
        self._at(11, group, number, value, of_effects)
        return value.taken()

    def _put(self, group: _GUID, number: int, holds) -> None:
        self._at(12, group, number, _Value.of(holds))

    def _at(self, index: int, group: _GUID, number: int, value: _Value, of_effects: bool = True) -> None:
        """Get or set one, among the settings of the microphone's effects or its own."""
        self.policy.call(index, (ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(_Key), ctypes.POINTER(_Value)),
                         self.endpoint, of_effects, ctypes.byref(_Key(group, number)), ctypes.byref(value))

    @property
    def state(self) -> str:
        return _STATES.get(self.microphone.value(6, ctypes.c_uint), "unknown")

    def stand(self) -> dict:
        attached, names = {}, []
        for number in _EFFECTS:
            holds = self._get(_ATTACHED, number)
            programs = [one for one in ([holds] if isinstance(holds, str) else holds if isinstance(holds, list) else [])
                        if _CLASS_RE.fullmatch(one) and one.strip("{}-0")]          # one of zeros only is none
            if programs:
                attached[str(number)] = holds
                names += [_called(one) for one in programs]
        return {"state": self.state, "enhancements": self._get(*_ENHANCEMENTS) != 1, "effects": attached,
                "names": list(dict.fromkeys(names))}

    def change(self, effects: dict, enhancements: bool | None) -> dict:
        """The switch, which counts from the next recording on, and then the programs in these places, None
        for none, while the microphone is off (_off_and_on). Where Windows will not switch it off, the
        switch at least is turned."""
        if enhancements is not None:
            self._put(*_ENHANCEMENTS, 0 if enhancements else 1)
        with self._off_and_on() if effects and self.state == "ready" else contextlib.nullcontext():
            for number, holds in effects.items():
                self._put(_ATTACHED, int(number), holds)
        return self.stand()

    def read_again(self) -> dict:
        with self._off_and_on():
            pass
        return self.stand()

    @contextlib.contextmanager
    def _off_and_on(self):
        """The microphone is off meanwhile, and on after it, wherever it was. Windows reads its programs as it
        comes on. While it is on, a change of them can have Windows' sound engine load the old ones once more."""
        try:
            if self.state == "ready":
                self._switch(False)
            yield
        finally:
            self._come_on()

    def _come_on(self) -> None:
        """Windows is asked until the microphone is on, for SWITCHES_S: once at least, since one it was told to
        switch off a moment ago may only now be going off."""
        ends = time.monotonic() + SWITCHES_S
        while True:
            try:
                self._switch(True)
                refused = _NotThisWay("the microphone was switched off and does not come on again")
            except OSError as exc:
                refused = exc
            if self.state == "ready":
                return
            if time.monotonic() > ends:
                raise refused
            time.sleep(0.1)

    def _switch(self, on: bool) -> None:
        """Switch the microphone on, or off, and wait a second at most until it is."""
        self.policy.call(14, (ctypes.c_wchar_p, ctypes.c_int), self.endpoint, on)
        ends = time.monotonic() + 1.0
        while (self.state == "ready") is not on and time.monotonic() < ends:
            time.sleep(0.05)


def _called(program: str) -> str:
    """What its maker calls it, as Windows has it registered, or else its class id."""
    import winreg                        # there is none but on Windows
    for path, name in ((r"SOFTWARE\Classes\AudioEngine\AudioProcessingObjects", "FriendlyName"),
                       (r"SOFTWARE\Classes\CLSID", "")):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{path}\\{program}", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                said = winreg.QueryValueEx(key, name)[0]
        except OSError:
            continue
        if isinstance(said, str) and said.strip() and not said.startswith("@"):      # that says where a name is
            return said.strip()
    return program


def _effects(what: str, endpoint: str, was) -> dict:
    try:
        settings = _Settings(_windows(), endpoint)
    except OSError as exc:
        if what == "effects" and _code(exc) == _NOT_FOUND:
            return {"state": "missing", "enhancements": False, "effects": {}, "names": []}
        raise
    if what == "effects-off":
        return settings.change(dict.fromkeys(settings.stand()["effects"]), False)
    if what == "effects-back":
        return settings.change(was["effects"], was["enhancements"] or None)
    return settings.read_again() if what == "read-again" else settings.stand()


def _was(text: str) -> dict:
    """What `effects` printed once, as `effects-back` is given it. Anything else raises ValueError."""
    was = json.loads(text)
    if not isinstance(was, dict) or not isinstance(was.get("enhancements"), bool) \
            or not isinstance(was.get("effects"), dict):
        raise ValueError
    for number, holds in was["effects"].items():
        programs = [holds] if isinstance(holds, str) else holds
        if number not in map(str, _EFFECTS) or not isinstance(programs, list) \
                or not all(isinstance(one, str) for one in programs) or not any(map(_CLASS_RE.fullmatch, programs)):
            raise ValueError
    return was


_DOES = {"read": 1, "automatic-off": 1, "level": 2, "look": 1, "only": 0,      # and how many words follow each
         "effects": 1, "effects-off": 1, "effects-back": 2, "read-again": 1}


def main(argv) -> int:
    given = None
    try:
        what, endpoint = argv[0], "".join(argv[1:2])
        if len(argv) - 1 != _DOES[what] and (what != "look" or len(argv) == 1):
            raise ValueError
        if what == "level":
            given = float(argv[2])
        elif what == "effects-back":
            given = _was(argv[2])
        if isinstance(given, float) and not math.isfinite(given):
            raise ValueError
    except (IndexError, KeyError, ValueError):
        answer = {"error": "not something this program does"}
    else:
        if sys.platform != "win32":
            answer = {"error": "a microphone's controls are only set on Windows"}
        else:
            try:
                if what == "look":
                    windows = _windows()
                    answer = {"microphones": [_look(windows, each) for each in argv[1:]]}
                elif what == "only":
                    answer = _only()
                else:
                    answer = (_do if what in _CONTROLS else _effects)(what, endpoint, given)
            except OSError as exc:
                answer = {"error": f"Windows answered 0x{_code(exc):08x}"}
            except _NotThisWay as exc:
                answer = {"error": str(exc)}
            finally:
                _let_go()
    print(json.dumps(answer), flush=True)
    return 1 if "error" in answer else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
