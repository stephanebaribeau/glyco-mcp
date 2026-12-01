""" Modèle de données pour les lectures de glycémies.

Tous les lecteurs (CSV, Nightscout, Dexcom...) produisent des glucoseReading
Le reste du programme ne sait jamais d'ou viennent les données.
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from platform import invalidate_caches

# Constantes

#Facteur de conversion standard : mmol/L = mg/dL / 18
MGDL_PER_MMOL = 18.0

# Plage physiologiquement plausible. En dehors, c'est une erreur de données
PLAUSIBLE_MIN_MMOL = 0.5
PLAUSIBLE_MAX_MMOL = 50.0

# Limites d'affichages typiques d'un glucomètre. Sous / au-dessus, l'appareil
# affiche "LO" / "HI" au lieu d'un chiffre. Value selon le modèle.
METER_LOW_LIMIT_MMOL = 1.1
METER_HIGH_LIMIT_MMOL = 33.3


# Énumérations

class MealContext(Enum):
    """ Moment de la mesure par  rapport aux repas. """
    FASTING = "fasting"  # à jeun
    BEFORE_MEAL = "before_meal"  # avant repas
    AFTER_MEAL = "after_meal" # après repas
    BEDTIME = "bedtime" # au coucher"
    UNKNOWN = "unknown" # non précisé


class ReadingFlag(Enum):
    """ Lecture hors de la plage de mesure de l'appareil. """

    LOW = "LO"
    HIGH = "HI"


class InvalidReadingError(ValueError):
    """ Une lecture ne respecte pas les règles de validation. """


# Conversions

def mgdl_to_mmol(value: float) -> float:
    """ Convertir des mg/dL  en mmol/L. """
    return value / MGDL_PER_MMOL

def mmol_to_mgdl(value: float) -> float:
    """ Convertit des mmol/L en mg/dL. """
    return value * MGDL_PER_MMOL


# Modèle 

@dataclass(frozen=True)
class GlucoseReading:
    """ Une mesure de glycémie. Immuable : Une mesure ne change pas après coup. """

    timestamp: datetime
    value_mmol: float
    context: MealContext = MealContext.UNKNOWN
    flag: ReadingFlag | None = None
    source: str = "fingerstick"
    note: str | None = None

    def __post_init__(self) -> None:
        #1. Le fuseau horaire est obligatoire.
        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise InvalidReadingError(f"Le timestamp {self.timestamp} n'a pas de fuseau horaire.")

        #2. La valeur doit être un vrai nombre.
        if isinstance(self.value_mmol, bool) or not isinstance(self.value_mmol, (int, float)):
            raise InvalidReadingError(f"Valeur non numérique : {self.value_mmol!r}")
        if not math.isfinite(self.value_mmol):
            raise InvalidReadingError(f"Valeur invalide : {self.value_mmol}")

        #3. La valeur doit être plausible.
        if not PLAUSIBLE_MIN_MMOL <= self.value_mmol <= PLAUSIBLE_MAX_MMOL:
            raise InvalidReadingError(f"Valeur impossible : {self.value_mmol} mmol/L " f"(plage accepté : {PLAUSIBLE_MIN_MMOL} - {PLAUSIBLE_MAX_MMOL})")

    
    # Constructeurs pour les lectures LO / HI

    @classmethod
    def below_range(cls, timestamp: datetime, limit_mmol: float=METER_LOW_LIMIT_MMOL, **kwargs) -> GlucoseReading:
        """ Lecture "LO": La vraie valeur est inférieur ou égale à la limite. """
        return cls(timestamp, limit_mmol, flag=ReadingFlag.LOW, **kwargs)

    @classmethod
    def above_range(cls, timestamp: datetime, limit_mmol: float=METER_HIGH_LIMIT_MMOL, **kwargs) -> GlucoseReading:
        """ Lecture "HI": La vraie valeur est supérieur ou égale à la l imite. """
        return cls(timestamp, limit_mmol, flag=ReadingFlag.HIGH, **kwargs)

    # Pratique
    @property
    def value_mgdl(self) -> float:
        """ La valeur en mg/dL, pour les utilisateurs américains. """
        return mmol_to_mgdl(self.value_mmol)

    @property
    def is_out_of_meter_range(self) -> float:
        """ Vraie si l'appareil a affiché LO ou HI. """
        return self.flag is not None



