from __future__ import annotations
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
FACE_DIR = BASE_DIR / "data" / "faces"
BG = "#f2f2f2"
WHITE = "#ffffff"
TEXT = "#202124"
MUTED = "#667078"
BLUE = "#087ccc"
GREEN = "#20a64b"
TEAL = "#00a5b5"
DARK = "#555d64"


def review_date(value):
    try:
        d = date.fromisoformat(str(value)[:10])
        return f"{d:%b} {d.day}, {d.year}"
    except (ValueError, TypeError):
        return str(value or "")[:10]

def to_cents(value):
    try:
        amount = Decimal(str(value).replace("$", "").strip())
        if not amount.is_finite() or amount <= 0:
            raise ValueError
        return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Enter a valid positive amount, such as 10.00.") from exc


