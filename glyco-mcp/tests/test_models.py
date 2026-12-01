""" Tests du modèle GlucoseReading. """

import dataclasses
from datetime import datetime, timedelta, timezone
from multiprocessing import context
import pytest

from glyco_mcp.models import (
    METER_LOW_LIMIT_MMOL,
    GlucoseReading,
    InvalidReadingError,
    MealContext,
    ReadingFlag,
    mgdl_to_mmol,
    mmol_to_mgdl,
)

EST = timezone(timedelta(hours=-5))
NOW = datetime(2026, 11,30, 8, 0, tzinfo=EST)

# Conversions

def test_conversion_mgdl_vers_mmol():
    assert mgdl_to_mmol(180) == pytest.approx(10.0)

def test_conversion_aller_retour():
    assert mgdl_to_mmol(mmol_to_mgdl(5.6)) == pytest.approx(5.6)


# Création valide.

def test_lecture_normale():
    r = GlucoseReading(NOW, 5.8, context=MealContext.FASTING)
    assert r.value_mmol == 5.8
    assert r.context is MealContext.FASTING
    assert r.flag is None
    assert r.value_mgdl == pytest.approx(104.4)


def test_lecture_lo():
    r = GlucoseReading.below_range(NOW)
    assert r.flag is ReadingFlag.LOW
    assert r.value_mmol == METER_LOW_LIMIT_MMOL
    assert r.is_out_of_meter_range


def test_lecture_hi():
    r = GlucoseReading.above_range(NOW, note="après le gâteau")
    assert r.flag is ReadingFlag.HIGH
    assert r.note == "après le gâteau"



# Rejets

def test_rejette_datetime_sans_fuseau():
    with pytest.raises(InvalidReadingError, match="fuseau"):
        GlucoseReading(datetime(2026, 11, 30, 8, 0), 5.8)

@pytest.mark.parametrize("valeur", [-1.0, 0.0, 80.0, float("nan"), float("inf")])
def test_rejette_valeurs_absurdes(valeur):
    with pytest.raises(InvalidReadingError):
        GlucoseReading(NOW, valeur)

@pytest.mark.parametrize("valeur", ["5.8", None, True])
def test_rejette_valeurs_non_numeriques(valeur):
    with pytest.raises(InvalidReadingError):
        GlucoseReading(NOW, valeur)



# Immuabilité
def test_lecture_immuable():
    r = GlucoseReading(NOW, 5.8)
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.value_mmol = 3.0
