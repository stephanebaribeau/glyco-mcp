""" Find the unit of a glucose file when it is written nowhere. """

from __future__ import annotations
from collections.abc import Iterable
from multiprocessing import Value

MMOL = "mmol/L"
MGDL = "mg/dL"

ONLY_MMOL_BELOW = 20.0
ONLY_MGDL_ABOVE = 35.0

class AmbiguousUnitError(ValueError):
    """ The value do not say whether the file is in mmol/L or mg/dL. """

def _numbers(raw_value: Iterable[str]) -> list[float]:
    numbers = []
    for raw in raw_value:
        try:
            numbers.append(float(raw.strip().replace(",", ".")))
        except ValueError:
            continue
    return numbers

def infer_unit(raw_value: Iterable[str]) -> str | None:
    """ Guess the unit from the values, only when there is no doubt. """
    numbers = _numbers(raw_value)
    if not numbers:
        return None

    mmol_only = [v for v in numbers if v < ONLY_MMOL_BELOW]
    mgdl_only = [v for v in numbers if v > ONLY_MGDL_ABOVE]

    if mmol_only and mgdl_only:
        raise AmbiguousUnitError(f"values such as {mmol_only[0]:g} and {mgdl_only[0]:g} cannot be in " "the same unit (a mix of mmol/L and mgdL, or a type?)")
    if mmol_only:
        return MMOL
    if mgdl_only:
        return MGDL
    raise AmbiguousUnitError(
        f"every value is between {ONLY_MMOL_BELOW:g} and {ONLY_MGDL_ABOVE:g} "
        f"(from {min(numbers):g} to {max(numbers):g}), which could be mmol/L or mg/dL"
    )

def normalize_unit(unit: str) -> str:
    """'mg/dl', 'MGDL' -> 'mg/dD', 'mmol/l', 'mmol' -> 'mmol/L'. """
    compact = unit.strip().lower().replace(" ", "")
    if compact in {"mg/dl", "mgdl", "mg"}:
        return MGDL
    if compact in {"mmol/l", "mmol", "mmoll"}:
        return MMOL
    raise ValueError(f"unknown unit {unit!r}: use mmol/L or mg/dL")
