"""Shared helpers: settings, dates, money, text."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS = ROOT / "config" / "settings.yaml"


def load_settings(path: str | Path | None = None) -> dict:
    with open(path or DEFAULT_SETTINGS, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def read_json(path: str | Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: str | Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)


def clean(text: Any) -> str:
    """Collapse whitespace, including non-breaking spaces."""
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).replace("\xa0", " ")).strip()


def label_key(text: Any) -> str:
    """Normalise a field label so 'Bid Closing :' and 'bid closing' match."""
    return re.sub(r"[^a-z0-9]+", " ", clean(text).lower()).strip()


def safe_name(text: str, limit: int = 120) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._")
    return name[:limit] or "file"


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("jan", "january"), ("feb", "february"), ("mar", "march"),
            ("apr", "april"), ("may",), ("jun", "june"), ("jul", "july"),
            ("aug", "august"), ("sep", "sept", "september"),
            ("oct", "october"), ("nov", "november"), ("dec", "december"),
        ],
        start=1,
    )
    for m in names
}

_TIME = r"(?:[ T]+(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?\s*([ap]\.?m\.?)?)?"
_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})" + _TIME, re.I)
_DMY = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})" + _TIME, re.I)
_DMONY = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?[ \-,]+(?:of\s+)?([A-Za-z]{3,9})\.?[ \-,]+(\d{4})" + _TIME,
    re.I,
)
_MONDY = re.compile(
    r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})" + _TIME, re.I
)


def _build(y, mo, d, h=None, mi=None, s=None, ampm=None) -> datetime | None:
    try:
        hour = int(h) if h else 0
        if ampm:
            tag = ampm.lower().replace(".", "")
            if tag == "pm" and hour < 12:
                hour += 12
            if tag == "am" and hour == 12:
                hour = 0
        return datetime(int(y), int(mo), int(d), hour, int(mi) if mi else 0, int(s) if s else 0)
    except (ValueError, TypeError):
        return None


def parse_date(text: Any) -> datetime | None:
    """Parse the first date found in ``text``.

    Day comes before month for numeric dates (Sri Lankan convention); ISO
    dates (as the portal prints them) are tried first.
    """
    if isinstance(text, datetime):
        return text
    s = clean(text)
    if not s:
        return None
    m = _ISO.search(s)
    if m:
        y, mo, d, h, mi, sec, ap = m.groups()
        return _build(y, mo, d, h, mi, sec, ap)
    m = _DMY.search(s)
    if m:
        d, mo, y, h, mi, sec, ap = m.groups()
        return _build(y, mo, d, h, mi, sec, ap)
    m = _DMONY.search(s)
    if m and m.group(2).lower() in MONTHS:
        d, mon, y, h, mi, sec, ap = m.groups()
        return _build(y, MONTHS[mon.lower()], d, h, mi, sec, ap)
    m = _MONDY.search(s)
    if m and m.group(1).lower() in MONTHS:
        mon, d, y, h, mi, sec, ap = m.groups()
        return _build(y, MONTHS[mon.lower()], d, h, mi, sec, ap)
    return None


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat(sep=" ", timespec="minutes") if dt else None


def days_between(start: Any, end: Any) -> float | None:
    a, b = parse_date(start), parse_date(end)
    if not a or not b:
        return None
    return (b - a).total_seconds() / 86400.0


def calendar_days(start: Any, end: Any) -> int | None:
    """Whole calendar days from one date to another, ignoring the time of day.

    Minimum bidding periods are counted in days: bidding that opens at 14:30
    on 8 December and closes at 14:00 on 19 January has been open 42 days.
    """
    a, b = parse_date(start), parse_date(end)
    if not a or not b:
        return None
    return (b.date() - a.date()).days


# ---------------------------------------------------------------------------
# Money
# ---------------------------------------------------------------------------

_CURRENCY_WORDS = [
    (r"\bLKR\b|\bRs\b\.?|\bSLR\b|rupees", "LKR"),
    (r"\bUSD\b|US\s?\$|\bUS dollars?\b", "USD"),
    (r"\bEUR\b|€|\beuros?\b", "EUR"),
    (r"\bGBP\b|£", "GBP"),
    (r"\bJPY\b|¥", "JPY"),
]


def parse_currency(text: Any) -> str | None:
    s = clean(text)
    for pattern, code in _CURRENCY_WORDS:
        if re.search(pattern, s, re.I):
            return code
    m = re.fullmatch(r"[A-Z]{3}", s)
    return s if m else None


def parse_amount(text: Any) -> float | None:
    """Parse '4,925,000.00', 'Rs. 200,000/-' or '1.5 million'.

    Some Sri Lankan documents write 'Rs.200.000.00' with dots as thousands
    separators, so several dots are treated as separators except the last
    one when it is followed by exactly two digits.
    """
    s = clean(text)
    m = re.search(r"(\d[\d,.]*\d|\d)\s*(million|mn|billion|bn)?\b", s, re.I)
    if not m:
        return None
    num = m.group(1).replace(",", "")
    if num.count(".") > 1:
        head, _, tail = num.rpartition(".")
        num = head.replace(".", "") + ("." + tail if len(tail) == 2 else tail)
    try:
        value = float(num)
    except ValueError:
        return None
    scale = (m.group(2) or "").lower()
    if scale in ("million", "mn"):
        value *= 1e6
    elif scale in ("billion", "bn"):
        value *= 1e9
    return value


def parse_int(text: Any) -> int | None:
    m = re.search(r"\d+", clean(text).replace(",", ""))
    return int(m.group()) if m else None


def to_lkr(amount: float | None, currency: str | None, settings: dict) -> float | None:
    if amount is None:
        return None
    if not currency or currency == "LKR":
        return amount
    rate = (settings.get("thresholds", {}).get("fx_to_lkr") or {}).get(currency)
    return amount * rate if rate else None


def money(amount: float | None, currency: str | None = "LKR") -> str:
    if amount is None:
        return "not published"
    return f"{currency or ''} {amount:,.0f}".strip()
