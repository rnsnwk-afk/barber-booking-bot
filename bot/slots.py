"""Pure scheduling logic: working hours, free slots, schedule parsing.

Times inside a day are minutes from midnight in the salon's timezone;
absolute moments are UNIX timestamps (UTC).
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, tzinfo

WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
WEEKDAYS_FULL = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря"]

# {weekday(0=Mon): [[start_min, end_min], ...]} — several intervals = breaks between them
Schedule = dict[int, list[list[int]]]


def day_start(d: date, tz: tzinfo) -> datetime:
    return datetime.combine(d, time(0), tzinfo=tz)


def to_ts(d: date, minute: int, tz: tzinfo) -> int:
    return int((day_start(d, tz) + timedelta(minutes=minute)).timestamp())


def free_slots(d: date, schedule: Schedule, busy: list[tuple[int, int]], duration: int, step: int,
               now_ts: int, lead_min: int, tz: tzinfo, day_off: bool = False) -> list[int]:
    """Start timestamps of every slot on day `d` where a service of `duration`
    minutes fits completely inside working hours, doesn't overlap `busy`
    intervals (start_ts, end_ts) and starts at least `lead_min` from now."""
    if day_off:
        return []
    out = []
    earliest = now_ts + lead_min * 60
    for start_m, end_m in schedule.get(d.weekday(), []):
        m = start_m
        while m + duration <= end_m:
            s = to_ts(d, m, tz)
            e = s + duration * 60
            if s >= earliest and not any(s < be and e > bs for bs, be in busy):
                out.append(s)
            m += step
    return out


# ---- "пн-пт 10:00-14:00 15:00-20:00; сб 11-17" ------------------------------------
_TIME = r"(\d{1,2})(?::(\d{2}))?"
_INTERVAL = re.compile(rf"{_TIME}\s*[-–]\s*{_TIME}")
_DAYS = re.compile(r"^(пн|вт|ср|чт|пт|сб|вс)(?:\s*[-–]\s*(пн|вт|ср|чт|пт|сб|вс))?$")


def parse_schedule(text: str) -> Schedule | None:
    """Parse a human schedule. Returns None if anything is malformed."""
    sched: Schedule = {}
    parts = [p.strip() for p in re.split(r"[;\n]", (text or "").lower()) if p.strip()]
    if not parts:
        return None
    for part in parts:
        m = re.match(r"^([а-я\s,–-]+?)\s+(\d.*)$", part)
        if not m:
            return None
        days: set[int] = set()
        for chunk in re.split(r"\s*,\s*", m[1].strip()):
            dm = _DAYS.match(chunk.strip())
            if not dm:
                return None
            a = WEEKDAYS.index(dm[1])
            b = WEEKDAYS.index(dm[2]) if dm[2] else a
            if b < a:
                return None
            days.update(range(a, b + 1))
        intervals = []
        for im in _INTERVAL.finditer(m[2]):
            s = int(im[1]) * 60 + int(im[2] or 0)
            e = int(im[3]) * 60 + int(im[4] or 0)
            if not (0 <= s < e <= 24 * 60):
                return None
            intervals.append([s, e])
        if not intervals:
            return None
        intervals.sort()
        if any(intervals[i][1] > intervals[i + 1][0] for i in range(len(intervals) - 1)):
            return None
        for d in days:
            sched[d] = intervals
    return sched


def hm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def format_schedule(s: Schedule) -> str:
    if not s:
        return "не задан"
    lines = []
    for d in range(7):
        iv = s.get(d)
        lines.append(f"{WEEKDAYS[d].capitalize()}: " + (", ".join(f"{hm(a)}–{hm(b)}" for a, b in iv) if iv else "выходной"))
    return "\n".join(lines)


def normalize_schedule(raw: dict) -> Schedule:
    """JSON keys are strings: {'0': [[600, 1200]]} -> {0: [[600, 1200]]}."""
    return {int(k): v for k, v in (raw or {}).items()}


def human_date(d: date, today: date) -> str:
    rel = {0: "сегодня", 1: "завтра"}.get((d - today).days)
    base = f"{d.day} {MONTHS[d.month - 1]}, {WEEKDAYS[d.weekday()]}"
    return f"{rel}, {base}" if rel else base


def fmt_time(ts: int, tz: tzinfo) -> str:
    return datetime.fromtimestamp(ts, tz).strftime("%H:%M")


def fmt_dt(ts: int, tz: tzinfo, today: date | None = None) -> str:
    dt = datetime.fromtimestamp(ts, tz)
    today = today or datetime.now(tz).date()
    return f"{human_date(dt.date(), today)} в {dt:%H:%M}"
