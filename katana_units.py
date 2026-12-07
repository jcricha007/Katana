"""Length conversion for CAD; geometry is always built in millimeters."""
from decimal import Decimal, DecimalException

UNITS = ("mm", "in")
MM_PER_INCH = Decimal("25.4")


def to_mm(value, unit):
    if unit not in UNITS:
        raise ValueError("Use mm or in.")
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            raise ValueError("Enter a finite dimension.")
        return float(number * MM_PER_INCH if unit == "in" else number)
    except DecimalException as exc:
        raise ValueError("Enter a numeric dimension.") from exc


def format_length(mm, unit):
    if unit not in UNITS:
        raise ValueError("Use mm or in.")
    value = Decimal(str(mm))
    return format(value / MM_PER_INCH if unit == "in" else value, ".15g")

