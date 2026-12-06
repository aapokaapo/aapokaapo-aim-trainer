"""Helpers for turning stored match rows into numbers an API client can use.

Durations are stored as ``str(timedelta)`` (e.g. ``"0:03:12.345000"``), which
is fine for display but awkward for overlays that need to do maths with them.
"""

import json
import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)

TARGET_KILLS = 100
"""Kills needed to finish a run in the Aim Trainer game mode."""

_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<d>\d+(?:\.\d+)?)D)?"
    r"(?:T(?:(?P<h>\d+(?:\.\d+)?)H)?(?:(?P<m>\d+(?:\.\d+)?)M)?(?:(?P<s>\d+(?:\.\d+)?)S)?)?$"
)


def duration_to_seconds(duration: str) -> Optional[float]:
    """Parse a stored duration string into seconds.

    Accepts ``str(timedelta)`` output (``"0:03:12.345000"``, ``"1 day, 0:00:01"``)
    and ISO-8601 durations (``"PT3M12.345S"``). Returns ``None`` if the value
    cannot be parsed.
    """
    if not duration:
        return None
    text = duration.strip()

    iso = _ISO_DURATION_RE.match(text)
    if iso and any(iso.groupdict().values()):
        parts = {k: float(v) if v else 0.0 for k, v in iso.groupdict().items()}
        return parts["d"] * 86400 + parts["h"] * 3600 + parts["m"] * 60 + parts["s"]

    days = 0.0
    if "day" in text:
        day_part, _, text = text.partition(",")
        try:
            days = float(day_part.split()[0])
        except (ValueError, IndexError):
            return None
        text = text.strip()

    pieces = text.split(":")
    if len(pieces) != 3:
        return None
    try:
        hours, minutes, seconds = float(pieces[0]), float(pieces[1]), float(pieces[2])
    except ValueError:
        return None
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def player_kills_from_raw(raw_match_stats: str, xuid: str) -> Optional[int]:
    """Return the player's kill count from the stored raw match JSON."""
    try:
        raw = json.loads(raw_match_stats)
    except (TypeError, ValueError):
        return None
    target_id = f"xuid({xuid})"
    for p in raw.get("Players") or []:
        if str(p.get("PlayerId", "")).lower() == target_id:
            for t in p.get("PlayerTeamStats") or []:
                kills = (t.get("Stats") or {}).get("CoreStats", {}).get("Kills")
                if kills is not None:
                    return int(kills)
    return None


def kills_per_minute(kills: Optional[int], seconds: Optional[float]) -> Optional[float]:
    if not kills or not seconds or seconds <= 0:
        return None
    return round(kills / (seconds / 60.0), 3)
