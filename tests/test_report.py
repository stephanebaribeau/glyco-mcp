""" Tests for the printable report. """
from ctypes.wintypes import LANGID
import re
from datetime import date, datetime, timedelta, timezone
import pytest
from glyco_mcp.analysis.findings import Finding, FindingCode, Severity, detect_findings
from glyco_mcp.analysis.stats import TimeOfDay, Zone, summarize
from glyco_mcp.models import GlucoseReading, MealContext
from glyco_mcp.report import (
    CONTEXT_LABELS,
    CONTEXT_PHRASES,
    FINDING_TEXTS,
    LABELS,
    LANGUAGES,
    TIME_LABELS,
    TIME_PHRASES,
    ZONE_LABELS,
    finding_text,
    fmt,
    fmt_short,
    render_report,
)

EST = timezone(timedelta(hours=-5))

def reading(day, hour, value, context):
    return GlucoseReading(datetime(2026,11,day, hour, tzinfo=EST), value, context=context)


@pytest.fixture
def summary():
    readings = [
        reading(d,h,v,c)
        for d in range(1,8)
        for h,v,c in [
            (7,6.8,MealContext.FASTING),
            (16,3.5, MealContext.BEFORE_MEAL),
            (20,12.4,MealContext.AFTER_MEAL),
        ]
    ]
    return summarize(readings)


# Every text exists in every language
@pytest.mark.parametrize("lang", LANGUAGES)
def test_every_text_is_translated(lang):
    assert set(LABELS[lang]) == set(LABELS["en"])
    assert set(FINDING_TEXTS[lang]) == set(FindingCode)
    assert set(ZONE_LABELS[lang]) == set(Zone)
    assert set(CONTEXT_LABELS[lang]) == set(MealContext)
    assert set(CONTEXT_PHRASES[lang]) == set(MealContext)
    assert set(TIME_LABELS[lang]) == set(TimeOfDay)
    assert set(TIME_PHRASES[lang]) == set(TimeOfDay)

# Number formatting
def test_fmt_decimal_separator():
    assert fmt(6.8, "fr") == "6,8"
    assert fmt(6.8, "en") == "6.8"
    assert fmt(10.0, "fr") == "10,0"


def test_fmt_short():
    assert fmt_short(4.0, "fr") == "4"
    assert fmt_short(13.9, "fr") == "13,9"
    assert fmt_short(8, "en") == "8"


# Findings as sentences
def test_lows_cluster_sentence(summary):
    finding = next(f for f in detect_findings(summary) if f.code is FindingCode.LOWS_CLUSTER)
    assert finding_text(finding, summary, "fr") == ("7 des 7 lectures basses ont été prises avant un repas, l'après-midi.")
    assert finding_text(finding, summary, "en") == ("7 of 7 low readings were taken before a meal, in the afternoon.")


def test_singular_and_plural():
    one = Finding(FindingCode.VERY_LOW_READINGS, Severity.ATTENTION, {"count": 1})
    two = Finding(FindingCode.VERY_LOW_READINGS, Severity.ATTENTION, {"count": 2})
    s = summarize([reading(1,7,2.5, MealContext.FASTING)])
    assert finding_text(one, s, "fr").startswith("1 lecture sous 3,0 mmol/L")
    assert finding_text(two, s, "fr").startswith("2 lectures sous 3,0 mmol/L")
    assert finding_text(one, s, "en").startswith("1 reading below 3.0 mmol/L")
    assert finding_text(two, s, "en").startswith("2 readings below 3.0 mmol/L")



@pytest.mark.parametrize("lang", LANGUAGES)
def test_no_placeholder_left_in_any_sentence(summary, lang):
    for finding in detect_findings(summary):
        text = finding_text(finding, summary, lang)
        assert "{" not in text and "}" not in text, text


# The full report
@pytest.mark.parametrize("lang", LANGUAGES)
def test_report_is_html_with_key_numbers(summary, lang):
    html = render_report(summary, detect_findings(summary), lang, generated_on=date(2026, 12, 2))
    assert html.startswith("<!DOCTYPE html>")
    assert f'<html lang="{lang}">' in html
    assert "2026-11-01 → 2026-11-07" in html
    assert "2026-12-02" in html
    assert "{" not in re.sub(r"<style>.*?</style>", "", html, flags=re.S)

def test_french_report_uses_decimal_comma(summary):
    html = render_report(summary, detect_findings(summary), "fr")
    assert "Résumé des glycémies" in html
    assert fmt(summary.mean, "fr") in html
    assert "," in fmt(summary.mean, "fr")

def test_user_text_is_escaped(summary):
    html = render_report(
        summary,
        [],
        "en",
        patient_name="<script>alert('x')</script>",
        source_name="a&b.csv",
    )
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "a&amp;b.csv" in html


def test_no_findings_message(summary):
    html = render_report(summary, [], "en")
    assert "Nothing in particular" in html


def test_unknown_language_rejected(summary):
    with pytest.raises(ValueError, match="language"):
        render_report(summary, [], "es")