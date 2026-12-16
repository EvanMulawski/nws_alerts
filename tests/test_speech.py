"""Tests for text-to-speech text."""

import pytest

from custom_components.nws_alerts.speech import clean_text, spoken_headline, spoken_text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (None, ""),
        ("", ""),
        (
            "* WHAT...Strong winds.\n\n* WHEN...Until 8 PM EDT.",
            "WHAT. Strong winds. WHEN. Until 8 PM.",
        ),
        ("From 10 AM CDT to 4 PM MST, then 6 AM AKDT", "From 10 AM to 4 PM, then 6 AM"),
        (
            "Gusts to 45mph and 60 MPH. Winds 25 kt. Seas 5 to 8 ft.",
            "Gusts to 45 miles per hour and 60 miles per hour. Winds 25 knots. Seas 5 to 8 feet.",
        ),
        ("Hampden MA, Hartford CT and Windham CT.", "Hampden, Hartford and Windham."),
        (
            "See https://www.weather.gov/box/winter. Or www.azdeq.gov/forecast/phoenix or call.",
            "See weather.gov. Or azdeq.gov or call.",
        ),
        (
            "AQAPSR\n\nThe Arizona Department of Environmental Quality",
            "The Arizona Department of Environmental Quality",
        ),
        ("Valley; Buckeye; Deer Valley", "Valley. Buckeye. Deer Valley"),
        ("Remains in effect... . ; until noon", "Remains in effect. until noon"),
        (
            "Rain totals of 1.5 inches. Heat stroke is an emergency! Call 9 1 1.",
            "Rain totals of 1.5 inches. Heat stroke is an emergency! Call 9 1 1.",
        ),
    ],
)
def test_clean_text(text, expected):
    """Test cleaning one block of text."""
    assert clean_text(text) == expected


def test_state_codes_need_a_place_name():
    """Upper-case words that look like state codes stay outside place lists."""
    assert (
        clean_text("FLOOD WATCH IN EFFECT, OR UNTIL NOON") == "FLOOD WATCH IN EFFECT, OR UNTIL NOON"
    )


@pytest.mark.parametrize(
    ("message_type", "verb"),
    [("Alert", "issued"), ("Update", "updated"), ("Cancel", "cancelled"), (None, "updated")],
)
def test_spoken_headline(message_type, verb):
    """Test the event, verb and headline."""
    alert = {
        "Event": "Flood Watch",
        "Type": message_type,
        "Headline": "FLOOD WATCH IN EFFECT UNTIL 8 PM EST...",
    }
    assert spoken_headline(alert) == f"Flood Watch {verb}. FLOOD WATCH IN EFFECT UNTIL 8 PM."


def test_spoken_text_cleans_every_part():
    """Description and instruction are both cleaned and joined as sentences."""
    alert = {
        "Event": "Wind Advisory",
        "Type": "Alert",
        "Headline": "WIND ADVISORY IN EFFECT UNTIL 6 PM EDT...",
        "Description": "* WHAT...Gusts up to 50 mph.\n\n* WHERE...Worcester MA.",
        "Instruction": "Use extra caution...\nsecure outdoor objects",
    }
    assert spoken_text(alert) == (
        "Wind Advisory issued. WIND ADVISORY IN EFFECT UNTIL 6 PM. "
        "WHAT. Gusts up to 50 miles per hour. WHERE. Worcester. "
        "Use extra caution. secure outdoor objects."
    )


def test_spoken_text_without_body():
    """Missing description and instruction leave just the headline."""
    alert = {"Event": "Special Weather Statement", "Type": "Alert", "Headline": None}
    assert spoken_text(alert) == "Special Weather Statement issued."
