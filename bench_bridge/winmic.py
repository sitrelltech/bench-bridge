# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""One microphone's own controls in Windows: its level and its automatic gain (1.0.0).

gain.py runs this file as a program of its own and reads the one JSON document it prints:

    python -I winmic.py read ID              the controls as they stand
    python -I winmic.py automatic-off ID     turn its automatic gain off
    python -I winmic.py level ID DB          set its level, in dB
    python -I winmic.py look ID [ID ...]     how each of them stands, changing nothing (1.1.0)

ID is Windows' own name for the microphone. Each prints how the controls stand once it is
done, {"automatic", "level_db", "lowest_db", "highest_db", "step_db", "hardware"}, a control
the microphone has not as null; or {"error": "..."} with exit code 1. `look` prints
{"microphones": [...]}, one for each ID in their order: its "state" (ready, missing, disabled or
unknown) and, of one that is ready, its controls, where Windows shows them.

It is a program of its own because it calls into Windows through ctypes. A sound driver that
never answers, or a call that goes wrong inside Windows, then ends this program, and not
`bench-bridge run`, which watches tests that record for days. It imports nothing of the
bridge, so it runs by its path alone.

It touches the one microphone it is given and nothing else: no other input, not which input is
the default, no mute. It can turn an automatic gain off and never on.

The interfaces are Windows' public Core Audio ones, as Microsoft documents them:
IAudioEndpointVolume holds the level (the slider in the input's Properties, here in dB), and
the automatic gain (the AGC box there) is an IAudioAutoGainControl on one of the parts of the
microphone's own hardware. They are found from its connector on, the way its sound goes, toward
the computer (IPart::EnumPartsOutgoing): nothing comes into a microphone, so the other way there
are none, and a walk that way finds no switch on any.
"""

import ctypes
import json
import math
import sys
import uuid

MOST_PARTS = 64          # a microphone has a handful; a driver whose parts go round in a ring ends here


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
# IMMDeviceEnumerator hands out an IMMDevice: Activate 3, GetState 6. What it answers there, and what the enumerator
# does to an ID Windows does not know (ERROR_NOT_FOUND). Unplugged is a socket on the computer with nothing in it.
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
    ole = ctypes.OleDLL("ole32")
    ole.CoInitializeEx(None, 0)
    out = ctypes.c_void_p()
    ole.CoCreateInstance(ctypes.byref(_ENUMERATOR), None, _EVERY_CONTEXT, ctypes.byref(_I_ENUMERATOR),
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


def _do(what: str, endpoint: str, level) -> dict:
    microphone = _microphone(_windows(), endpoint)
    automatic = _automatic_gain(microphone)
    if what == "automatic-off" and automatic is not None:
        automatic.call(4, (ctypes.c_int, ctypes.c_void_p), 0, None)
    elif what == "level":
        _open(microphone, _I_VOLUME).call(6, (ctypes.c_float, ctypes.c_void_p), level, None)
    return _stand(microphone, automatic)


def main(argv) -> int:
    level = None
    try:
        what, endpoint = argv[0], argv[1]
        if what == "level":
            level = float(argv[2])
        if what not in ("read", "automatic-off", "level", "look") \
                or (what != "look" and len(argv) != (3 if what == "level" else 2)) \
                or (level is not None and not math.isfinite(level)):
            raise ValueError
    except (IndexError, ValueError):
        answer = {"error": "not something this program does"}
    else:
        if sys.platform != "win32":
            answer = {"error": "a microphone's controls are only set on Windows"}
        else:
            try:
                if what == "look":
                    windows = _windows()
                    answer = {"microphones": [_look(windows, each) for each in argv[1:]]}
                else:
                    answer = _do(what, endpoint, level)
            except OSError as exc:
                answer = {"error": f"Windows answered 0x{_code(exc):08x}"}
            finally:
                _let_go()
    print(json.dumps(answer), flush=True)
    return 1 if "error" in answer else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
