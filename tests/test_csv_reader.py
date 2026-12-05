""" Tests du lecteur CSV. """
from datetime import timedelta, timezone
import pytest
from glyco_mcp.models import MealContext, ReadingFlag
from glyco_mcp.readers.csv_reader import CsvFormatError, read_csv

EST = timezone(timedelta(hours=-5))


def write(tmp_path, content: str, name: str="data.csv"):
    """ Écrit un petit CSV temporaire et retourne son chemin. """
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path

# Cas normaux
def test_lecture_simple(tmp_path):
    path = write(tmp_path, "timestamp,value,unit,context,note\n""2026-11-01T07:15:00-05:00,6.2,mmol/L,fasting,\n",)
    result = read_csv(path)
    assert result.ok
    assert len(result.readings) == 1
    r = result.readings[0]
    assert r.value_mmol == pytest.approx(6.2)
    assert r.context is MealContext.FASTING
    assert r.note is None


def test_conversion_mgdl(tmp_path):
    path = write(tmp_path, "timestamp,value,unit\n2026-11-01T07:15:00-05:00,180,mg/dL\n",)
    assert read_csv(path).readings[0].value_mmol == pytest.approx(10.0)


def test_lo_et_hi(tmp_path):
    path = write(tmp_path,"timestamp,value\n""2026-11-01T07:15:00-05:00,LO\n""2026-11-01T20:00:00-05:00,hi\n",)
    readings = read_csv(path).readings
    assert readings[0].flag is ReadingFlag.LOW
    assert readings[1].flag is ReadingFlag.HIGH


def test_format_excel_francais(tmp_path):
    """ Point-virgule, virgule décimale, BOM et en-têtes en majuscules. """
    path = tmp_path / "excel.csv"
    path.write_text("Timestamp;Value;Unit;Context\n2026-11-01T07:15:00-05:00;6,2;mmol/L;à jeun\n", encoding="utf-8-sig",)
    result = read_csv(path)
    assert result.ok, result.errors
    assert result.readings[0].value_mmol == pytest.approx(6.2)
    assert result.readings[0].context is MealContext.FASTING


def test_tri_par_date(tmp_path):
    path = write(tmp_path,"timestamp,value\n""2026-11-02T07:00:00-05:00,7.0\n""2026-11-01T07:00:00-05:00,6.0\n",)
    readings = read_csv(path).readings
    assert [r.value_mmol for r in readings] == [6.0, 7.0]


def test_fuseau_par_defaut(tmp_path):
    path = write(tmp_path, "timestamp,value\n2026-11-01 07:15,6.2\n")
    result = read_csv(path, default_tz=EST)
    assert result.readings[0].timestamp.utcoffset() == timedelta(hours=-5)


def test_lignes_vides_ignorees(tmp_path):
    path = write(tmp_path,"timestamp,value\n2026-11-01T07:15:00-05:00,6.2\n,\n\n",)
    result = read_csv(path)
    assert result.ok
    assert len(result.readings) == 1


# Erreurs : rapportées, jamais avalées
def test_mauvaises_lignes_rapportees_avec_numero(tmp_path):
    path=write(tmp_path,"timestamp,value,unit\n""2026-11-01T07:15:00-05:00,6.2,mmol/L\n""2026-11-01T12:00:00-05:00,abc,mmol/L\n""2026-11-01T18:00:00-05:00,99,mmol/L\n""pas-une-date,6.0,mmol/L\n""2026-11-01T22:00:00-05:00,7.1,gk\n",)
    result = read_csv(path)
    assert len(result.readings) == 1
    assert not result.ok
    assert [e.line_number for e in result.errors] == [3,4,5,6]


def test_timestamp_sans_fuseau_rejete_par_defaut(tmp_path):
    path=write(tmp_path,"timestamp,value\n2026-11-01 07:15,6.2\n")
    result = read_csv(path)
    assert not result.readings
    assert "fuseau" in result.errors[0].message


#def test_colonne_obligatoire_manquante(tmp_path):
#    path=write(tmp_path,"date,glycemie\n2026-11-01,6.2\n")
#    with pytest.raises(CsvFormatError, match="Colonnes manquantes"):
#        read_csv(path)
def test_colonne_glycemie_introuvable(tmp_path):
    path = write(tmp_path, "date,poids\n2026-11-01,72\n")
    with pytest.raises(CsvFormatError, match="No glucose column"):
        read_csv(path)

def test_colonne_date_introuvable(tmp_path):
    path = write(tmp_path, "glycemie,note\n6.2,ok\n")
    with pytest.raises(CsvFormatError, match="No date column"):
        read_csv(path)

def test_fichier_vide(tmp_path):
    path = write(tmp_path, "")
    with pytest.raises(CsvFormatError, match="vide"):
        read_csv(path)


# Le fichier généré doit être lisible à 100%

def test_fichier_genere_lisible(tmp_path):
    import csv
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
    from generate_sample import generate
    rows = generate(days=30, seed=42)
    path = tmp_path / "sample.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    result = read_csv(path)
    assert result.ok, result.errors
    assert len(result.readings) == len(rows)
    assert any(r.flag is ReadingFlag.LOW for r in result.readings)
    assert any(r.flag is ReadingFlag.HIGH for r in result.readings)
