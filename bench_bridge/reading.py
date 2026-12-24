# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sitrell Tech LLC

"""Translate Timegrapher's JSON into the reading the server stores.

The server never reads Timegrapher's format: this module is the one place that
does. If Timegrapher's JSON gains or moves a field, the change is here alone.

Sources (Timegrapher v1.0.1, docs/reference/agent-interface.md and sessions.md):

  * `timegrapher record <folder> --position P --seconds N --json` prints one
    document. Its `check` figures are on the sound card's clock, uncorrected,
    so they are NOT used.
  * `timegrapher session <folder> --json` prints the report, run on the SAME
    folder the recorder was given, never on the take inside it. The take's own
    session file names its short clock log, and Timegrapher puts a named log
    ahead of a stored correction: an 80 second log is too short to correct
    anything, so the report on the take comes back uncorrected even after the
    microphone's clock was measured. The folder's session file names no log, so
    the report on the folder uses the recording's USB lines, else the stored
    correction. Each check gets a fresh folder, so `readings[0]` is its take.
  * `readings[0].measurement` holds the figures, each with its standard error
    under `confidence` (null as a whole when no watch is heard) and its
    conditions under `caveats`.

Open Timegrapher 1.2.0 prints `session/5`, with fields only added where the
bridge reads them; where no watch is heard on Auto its reading's `bph` is null
(its #2566 and #2738: a rate guessed from noise is no rate heard), so the
reading goes with no beat rate.

Two rules, the same as the server's:

  * a figure Timegrapher did not give is left out. With no regular beat it
    gives none; on a reading under 30 seconds it gives the rate no standard
    error. Nothing is ever filled in.
  * only a finite number is a number. NaN, an infinity, a string or a bool is
    treated as absent.

Sound that clipped (0.9.9) is here too, for every document the bridge reads: a tick louder
than the microphone's input can take has its top cut flat, which moves the drop, so the
amplitude and the beat error move and the rate does not (Timegrapher's user guide, chapter
3). Turning the level down afterwards repairs nothing already recorded.
"""

import math

# Timegrapher's reports name a position by Witschi's code; the server takes the
# common one. A common code is passed through.
WITSCHI = {"CH": "DU", "CB": "DD", "3H": "CU", "9H": "CD", "6H": "CL", "12H": "CR"}
COMMON = ("DU", "DD", "CU", "CD", "CL", "CR")

# What counts as clipped is Timegrapher's rule and no other: its caveat `clipped`, which a
# reading, a live reading and an hour of a run each carry where more than 1% of the beats
# clipped, with the share as `fraction` (docs/reference/agent-interface.md, the same at v1.0.1,
# v1.1.0 and v1.2.0). A take's own check gives its share with no caveat beside it
# (`check.clipping`, over the whole take), so that 1% is asked of it here, and only here.
CLIPPED_NOTED = 0.01
# Past this share most of the beats clipped, and the bench is told to look at its microphone
# (cli.WHERE_TO_LOOK). Half is Timegrapher's own line for a watch "far too loud" (`clipped_out`
# in its live reading, at all three versions). At or under it the share is said and no more.
MOSTLY_CLIPPED = 0.5


class NoReading(Exception):
    """Timegrapher's report holds no reading for the take. The message says why."""


def position_code(value, fallback: str = "") -> str:
    text = str(value or "").strip().upper()
    if text in COMMON:
        return text
    return WITSCHI.get(text, fallback)


def number(value):
    """value as a float when it is a finite number, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _dig(mapping, *keys):
    for key in keys:
        if not isinstance(mapping, dict):
            return None
        mapping = mapping.get(key)
    return mapping


def _share(value):
    """A share of the beats, as Timegrapher gave it: over 0 and at most 1, else None."""
    share = number(value)
    return share if share is not None and 0.0 < share <= 1.0 else None


def clipped_share(caveats):
    """The share of the beats whose sound clipped (0.9.9), from Timegrapher's caveat `clipped`
    among the `caveats` of a reading, a live reading or an hour of a run; None where it raises
    none. It is raised whether or not a watch is heard."""
    for caveat in caveats if isinstance(caveats, list) else []:
        if isinstance(caveat, dict) and caveat.get("code") == "clipped":
            return _share(caveat.get("fraction"))
    return None


def clipped_share_of_take(document):
    """The same of a whole take (a test's first read, a listen, a finished run), from the
    recorder's own check of it, by Timegrapher's own rule (CLIPPED_NOTED)."""
    share = _share(_dig(document, "check", "clipping", "beat_fraction"))
    return share if share is not None and share > CLIPPED_NOTED else None


def mostly_clipped(share) -> bool:
    """Whether most of the beats clipped (MOSTLY_CLIPPED), so the bench is told where to look."""
    return share is not None and share > MOSTLY_CLIPPED


def clipped_words(share) -> str:
    """"sound clipped on 67% of beats", rounded as Timegrapher rounds it; "" with no share."""
    return "" if share is None else f"sound clipped on {share:.0%} of beats"


def _beat_error(measurement: dict):
    """(value, source): the beat error Timegrapher selects, by its own rule: from
    the unlock where it was found (`beat_error_unlock_ms`), else from the drop
    (`beat_error_ms`). Both are signed."""
    source = measurement.get("beat_error_source")
    unlock = number(measurement.get("beat_error_unlock_ms"))
    drop = number(measurement.get("beat_error_ms"))
    if source == "unlock" and unlock is not None:
        return unlock, "unlock"
    if source == "drop" and drop is not None:
        return drop, "drop"
    if unlock is not None:
        return unlock, "unlock"
    if drop is not None:
        return drop, "drop"
    return None, None


def software_text(document: dict):
    version = _dig(document, "software", "version")
    if not isinstance(version, str) or not version:
        return None
    git = _dig(document, "software", "git_hash")
    text = f"timegrapher {version}" + (f" ({git})" if isinstance(git, str) and git else "")
    return text[:80]


def from_timegrapher(record_doc: dict, session_doc: dict, *, work_order_id: str,
                     watch_item_id: str, reading_key: str, measured_at: str,
                     position: str, seconds: int) -> dict:
    """The reading to post, from the recorder's document and the session report.

    `position` and `seconds` are what the bridge asked the recorder for; the
    report's own values win where it gives them. Raises NoReading when the
    report holds no reading for the take."""
    readings = session_doc.get("readings") if isinstance(session_doc, dict) else None
    if not isinstance(readings, list) or not readings or not isinstance(readings[0], dict):
        left_out = _dig(session_doc, "left_out")
        why = _dig(left_out[0], "why") if isinstance(left_out, list) and left_out else None
        raise NoReading(str(why or "Timegrapher's report holds no reading for this take."))
    first = readings[0]
    measurement = first.get("measurement") if isinstance(first.get("measurement"), dict) else {}

    heard = measurement.get("watch_heard")
    heard = True if heard is None else bool(heard)
    caveats = [c.get("code") for c in measurement.get("caveats") or []
               if isinstance(c, dict) and isinstance(c.get("code"), str)]
    # The length actually recorded is the report's duration_s; the recorder's own
    # `seconds` is only the length that was asked for.
    took = number(first.get("duration_s"))
    took = int(round(took)) if took is not None and 20 <= round(took) <= 120 else int(seconds)
    out = {
        "work_order_id": work_order_id,
        "watch_item_id": watch_item_id,
        "reading_key": reading_key,
        "measured_at": measured_at,
        "position": position_code(first.get("position"), position_code(position, position)),
        "seconds": took,
        "watch_heard": heard,
        "lift_default": "lift_unknown" in caveats,
        "caveats": caveats[:20],
    }

    optional = {
        "read_from_s": number(measurement.get("start_s")),
        "read_to_s": number(measurement.get("end_s")),
        "bph": number(first.get("bph")),
        "lift_deg": number(session_doc.get("lift_deg")),
        "clock_ppm": number(measurement.get("clock_ppm")),
        "clipped_fraction": clipped_share(measurement.get("caveats")),       # 0.9.9
    }
    if heard:
        beat_error, source = _beat_error(measurement)
        optional.update({
            "rate_s_per_day": number(measurement.get("rate_s_per_day")),
            "rate_se": number(_dig(measurement, "confidence", "rate", "se")),
            "amplitude_deg": number(measurement.get("amplitude_deg")),
            "amplitude_se": number(_dig(measurement, "confidence", "amplitude", "se")),
            "beat_error_ms": beat_error,
            # Timegrapher works this standard error out from the unlock windows only,
            # so it belongs to an unlock value. A drop value goes without one.
            "beat_error_se": (number(_dig(measurement, "confidence", "beat_error", "se"))
                              if source == "unlock" else None),
        })
        if beat_error is not None:
            out["beat_error_source"] = source
    for key, value in optional.items():
        if value is not None:
            out[key] = int(round(value)) if key == "bph" else value

    if isinstance(measurement.get("calibrated"), bool):
        out["rate_corrected"] = measurement["calibrated"]
    source_words = measurement.get("clock_source")
    if isinstance(source_words, str) and source_words.strip():
        out["clock_source"] = " ".join(source_words.split())[:120]
    software = software_text(session_doc) or software_text(record_doc)
    if software:
        out["software"] = software
    return out


def summary(reading: dict) -> str:
    """One plain line for the console (ASCII only: a Windows console may not
    show a plus-or-minus or a degree sign)."""
    clipped = clipped_words(reading.get("clipped_fraction"))
    if not reading.get("watch_heard", True):
        return "no regular beat heard" + (f", {clipped}" if clipped else "")
    parts = []

    def pm(key):
        se = reading.get(key)
        return f" +/-{se:.1f}" if isinstance(se, (int, float)) else ""

    if "rate_s_per_day" in reading:
        parts.append(f"{reading['rate_s_per_day']:+.1f} s/d{pm('rate_se')}")
    if "amplitude_deg" in reading:
        parts.append(f"{reading['amplitude_deg']:.0f} deg{pm('amplitude_se')}")
    if "beat_error_ms" in reading:
        parts.append(f"beat error {abs(reading['beat_error_ms']):.1f} ms{pm('beat_error_se')}")
    if reading.get("lift_default"):
        parts.append("lift angle default")
    if reading.get("rate_corrected") is False:
        parts.append("rate not corrected for the microphone's clock")
    if clipped:
        parts.append(clipped)
    return ", ".join(parts) if parts else "no figures"
