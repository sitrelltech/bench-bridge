# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""A stand-in for wevtutil, the program of Windows' own that reads its logs (engine.py).

No test ever reads this computer's own log, which may hold a crash of last night: support.Bench
puts this in its place for every test. It answers the one question the bridge asks, in the shape
Windows answers it, and refuses any other as Windows does a command line it does not take.

FAKE_CRASHES says when the sound engine crashed, as a JSON list of seconds before now, the newest
first; unset, it never did. Or one word:

    refused     the log may not be read: an error, and nothing on standard output
    odd         an answer that is not one
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

COMPUTER = "FRONT-DESK-PC"      # Windows' answer names the computer, which the bridge has no use for
EVENT = ("<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
         "<Provider Name='Application Error' Guid='{a0e9b465-b939-57d7-b27d-95d8e925ff57}'/>"
         "<EventID>1000</EventID><Version>0</Version><Level>2</Level><Task>100</Task><Opcode>0</Opcode>"
         "<Keywords>0x8000000000000000</Keywords><TimeCreated SystemTime='{when}'/>"
         "<EventRecordID>1234</EventRecordID><Correlation/><Execution ProcessID='1' ThreadID='2'/>"
         "<Channel>Application</Channel><Computer>{computer}</Computer><Security UserID='S-1-5-19'/></System>"
         "<EventData><Data Name='AppName'>AUDIODG.EXE</Data><Data Name='AppVersion'>10.0.0.1</Data>"
         "<Data Name='ModuleName'>ntdll.dll</Data><Data Name='ExceptionCode'>c0000374</Data>"
         "</EventData></Event>")


def main(argv) -> int:
    asked = dict(word.split(":", 1) for word in argv[2:] if ":" in word)
    if argv[:2] != ["qe", "Application"] or set(asked) != {"/q", "/rd", "/c", "/f"} or asked["/f"] != "xml" \
            or asked["/rd"] != "true" or not asked["/c"].isdigit() \
            or not all(word in asked["/q"] for word in ("AUDIODG.EXE", "EventID=1000", "Application Error")):
        sys.stderr.write("The parameter is incorrect.\n")
        return 87
    crashes = os.environ.get("FAKE_CRASHES", "[]")
    if crashes == "refused":
        sys.stderr.write("Failed to read events. Access is denied.\n")
        return 5
    if crashes == "odd":
        print("<Event><System><TimeCreated SystemTime='yesterday'/></System></Event> \x00 not a log")
        return 0
    now = datetime.now(timezone.utc)
    for ago in json.loads(crashes)[:int(asked["/c"])]:
        when = (now - timedelta(seconds=ago)).strftime("%Y-%m-%dT%H:%M:%S.%f") + "0Z"     # to 100 nanoseconds
        print(EVENT.replace("{when}", when).replace("{computer}", COMPUTER))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
