"""Units offered by the sheet, with factors and offsets to the base unit."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Unit:
    group: str
    factor: float = 1.0
    offset: float = 0.0


UNITS = {
    "mm/mm": Unit("Strain"),
    "%": Unit("Strain", 0.01),
    "µm": Unit("Length", 1e-6),
    "mm": Unit("Length", 1e-3),
    "m": Unit("Length"),
    "N": Unit("Force"),
    "kN": Unit("Force", 1e3),
    "Pa": Unit("Stress"),
    "kPa": Unit("Stress", 1e3),
    "MPa": Unit("Stress", 1e6),
    "GPa": Unit("Stress", 1e9),
    "s": Unit("Time"),
    "min": Unit("Time", 60),
    "°C": Unit("Temperature", offset=273.15),
    "K": Unit("Temperature"),
}


def conversion(source, target):
    """Return (scale, shift) for y = scale*x + shift between known units of the same quantity."""
    if source.group != target.group:
        raise ValueError("These units measure different quantities.")
    return source.factor / target.factor, (source.offset - target.offset) / target.factor
