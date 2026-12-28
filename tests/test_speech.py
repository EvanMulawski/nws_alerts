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
            "* WHEN...Until 700 PM EST.\n\n* ADDITIONAL DETAILS...\n"
            "  - At 247 PM EST, Doppler radar indicated",
            "WHEN. Until 7 PM. ADDITIONAL DETAILS. - At 2:47 PM, Doppler radar indicated",
        ),
        (
            "1205 AM, 1200 PM, 0630 am, 1130\nPM, 247PM EST",
            "12:05 AM, 12 PM, 6:30 am, 11:30 PM, 2:47 PM",
        ),
        (
            "700-900 PM, 1030 AM to 115 PM, from 700 to 930 PM, between 200 and 300 AM",
            "7 to 9 PM, 10:30 AM to 1:15 PM, from 7 to 9:30 PM, between 2 and 3 AM",
        ),
        (
            "At 7 PM, 7:00 PM, 2:47PM, 1500 PM, 275 PM. Near 247 homes. Call 800-555-1234 PM.",
            "At 7 PM, 7:00 PM, 2:47PM, 1500 PM, 275 PM. Near 247 homes. Call 800-555-1234 PM.",
        ),
        (
            "Gusts to 45mph and 60 MPH. Winds 25 kt. Seas 5 to 8 ft.",
            "Gusts to 45 miles per hour and 60 miles per hour. Winds 25 knots. Seas 5 to 8 feet.",
        ),
        ("Hampden MA, Hartford CT and Windham CT.", "Hampden, Hartford and Windham."),
        (
            "Eastern Franklin MA, Eastern Hampden\nMA, Eastern Norfolk MA, Eastern Plymouth \n  MA.",
            "Eastern Franklin, Eastern Hampden, Eastern Norfolk, Eastern Plymouth.",
        ),
        ('Rainfall of 1-3" expected.', "Rainfall of 1 to 3 inches expected."),
        ('* WHAT...1"-3" of rain, locally 5".', "WHAT. 1 to 3 inches of rain, locally 5 inches."),
        (
            '0.5 - 1.5", 1 to\n2", 2\u20134 inches',
            "0.5 to 1.5 inches, 1 to 2 inches, 2 to 4 inches",
        ),
        ('1" or 1/4-1/2" or 1-1/2"', "1 inch or 1/4 to 1/2 inch or 1 1/2 inches"),
        (
            'Rates of 1-2"/hr, 1-2 in/hr or 1 inch/hour.',
            "Rates of 1 to 2 inches per hour, 1 to 2 inches per hour or 1 inch per hour.",
        ),
        (
            "Winds 10-15 mph, seas 5-8 ft, for 1-2 hours.",
            "Winds 10 to 15 miles per hour, seas 5 to 8 feet, for 1 to 2 hours.",
        ),
        (
            'Call 800-555-1234 about "Category 2" on 12-26-2026, I-90.',
            'Call 800-555-1234 about "Category 2" on 12-26-2026, I-90.',
        ),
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
