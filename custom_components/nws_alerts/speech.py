"""Build text-to-speech friendly text from NWS alerts."""

from __future__ import annotations

import re
from typing import Any

MESSAGE_TYPE_VERBS = {
    "Alert": "issued",
    "Update": "updated",
    "Cancel": "cancelled",
}

US_STATES = (
    "AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV"
    "|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|PR|RI|SC|SD|TN|TX|UT|VT|VA|VI|WA|WV|WI|WY|GU|AS|MP"
)

# Product identifier line some products start with, e.g. "AQAPSR".
_PRODUCT_ID = re.compile(r"\A\s*[A-Z]{3}[A-Z0-9]{3,6}[ \t]*\n")
# Domain names, with or without scheme, "www." and path: keep only the domain.
_URL = re.compile(
    r"(?:https?://)?(?:www\.)?"
    r"((?:[A-Za-z0-9-]+\.)+(?:gov|com|org|net|edu|us|mil))"
    r"(?:/[^\s]*[^\s.,;:!?)])?",
    re.IGNORECASE,
)
_TIME_ZONE = re.compile(r"\b(?:AK|[AECMPH])[SD]T\b|\b(?:HST|SST|CHST|UTC)\b")
# Times without a colon, e.g. 700 PM, 1205 AM, or both ends of 700-900 PM and 700 to 900 PM.
_CLOCK = r"(1[0-2]|0?[1-9])([0-5]\d)"
_TIME = re.compile(
    rf"(?<!\w)(?<!\d[.,:/-])(?:{_CLOCK}(\s*[-\u2013\u2014]\s*|\s+(?:to|and)\s+))?"
    rf"{_CLOCK}\s*([AP]M)\b",
    re.IGNORECASE,
)
# State codes after a county or place name, e.g. "Worcester MA, Hartford CT and Tolland CT."
# NWS wraps lines, so the code can also start the next line: "Eastern Hampden\nMA,".
_STATE_AFTER_PLACE = re.compile(
    rf"(?<=[a-z])(?:[ \t]+|[ \t]*\n[ \t]*)(?:{US_STATES})(?=[,.;]|\s+(?:and|or)\b|\s*$)",
    re.MULTILINE,
)
# A number such as 3, 0.5, .5, 1,000, 1/2 or 1 1/2, not starting inside another number or word.
_NUMBER = r"(?:\d+ \d+/\d+|\d+/\d+|\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?|(?<!\.)\.\d+)"
_NUMBER_START = r"(?<![\w/-])(?<!\d[.,])"
_INCH_MARK = '["\u201d\u2033]'
# Ranges of a measurement, e.g. 1-3", 1"-3", 10-15 mph. Other dashes (phone numbers, dates) stay.
_RANGE = re.compile(
    rf"{_NUMBER_START}({_NUMBER}){_INCH_MARK}?(\s*[-\u2013\u2014]\s*|\s+to\s+)({_NUMBER})"
    rf"(?=\s*(?:{_INCH_MARK}|%|(?:inch(?:es)?|in/hr|ft|feet|foot|mph|kts?|knots?|miles?"
    r"|degrees?|percent|hours?|hrs?)\b))",
    re.IGNORECASE,
)
# Quoted phrases are matched first so that "Category 2" does not become 2 inches.
_INCHES = re.compile(
    rf"(?<!\S)\"[A-Za-z][^\"]*\"|{_NUMBER_START}({_NUMBER})(?:{_INCH_MARK}|\s*in(?=/hr\b))"
)
_PER_HOUR = re.compile(r"\b(inch(?:es)?)\s*/\s*(?:hour|hr)\b", re.IGNORECASE)
_UNITS = (
    (re.compile(r"(\d)\s*mph\b", re.IGNORECASE), r"\1 miles per hour"),
    (re.compile(r"(\d)\s*kts?\b", re.IGNORECASE), r"\1 knots"),
    (re.compile(r"(\d)\s*ft\b", re.IGNORECASE), r"\1 feet"),
)


def _speak_clock(hour: str, minute: str) -> str:
    """Return '2:47' for 2 and 47, and '7' for 7 and 00."""
    hour = hour.lstrip("0")
    return hour if minute == "00" else f"{hour}:{minute}"


def _speak_time(match: re.Match[str]) -> str:
    """Return '2:47 PM' for '247 PM', and '7 to 9 PM' for '700-900 PM'."""
    start_hour, start_minute, separator, hour, minute, meridiem = match.groups()
    time = f"{_speak_clock(hour, minute)} {meridiem}"
    if separator is None:
        return time
    word = "and" if separator.strip().lower() == "and" else "to"
    return f"{_speak_clock(start_hour, start_minute)} {word} {time}"


def _speak_range(match: re.Match[str]) -> str:
    """Return '1 to 3' for '1-3', but '1 1/2' for the mixed number '1-1/2'."""
    low, separator, high = match.groups()
    if separator == "-" and low.isdigit() and re.fullmatch(r"\d+/\d+", high):
        return f"{low} {high}"
    return f"{low} to {high}"


def _speak_inches(match: re.Match[str]) -> str:
    """Return '3 inches' for '3"', and leave quoted phrases alone."""
    number = match.group(1)
    if number is None:
        return match.group()
    singular = number == "1" or re.fullmatch(r"\d+/\d+", number)
    return f"{number} {'inch' if singular else 'inches'}"


def clean_text(text: str | None) -> str:
    """Clean one block of NWS alert text for speech."""
    if not text:
        return ""
    text = _PRODUCT_ID.sub("", text)
    text = _URL.sub(r"\1", text)
    text = _TIME_ZONE.sub(" ", text)
    text = _TIME.sub(_speak_time, text)
    text = _STATE_AFTER_PLACE.sub("", text)
    text = _RANGE.sub(_speak_range, text)
    text = _INCHES.sub(_speak_inches, text)
    text = _PER_HOUR.sub(r"\1 per hour", text)
    for pattern, replacement in _UNITS:
        text = pattern.sub(replacement, text)
    text = text.replace("...", ". ").replace("*", "")
    return _normalize(text)


def _normalize(text: str) -> str:
    """Collapse whitespace and repeated sentence punctuation."""
    text = text.replace(";", ".")
    text = re.sub(r"\s+", " ", text)
    # Drop spaces before punctuation, then merge runs like ". ." or "!."
    text = re.sub(r"\s+([.,!?])", r"\1", text)
    text = re.sub(r"([.!?])(?:\s*[.,])+", r"\1", text)
    text = re.sub(r",(?:\s*,)+", ",", text)
    return text.strip(" ,")


def _join(*parts: str) -> str:
    """Join parts as sentences, skipping empty ones."""
    return _normalize(". ".join(part for part in parts if part) + ".")


def spoken_headline(alert: dict[str, Any]) -> str:
    """Return e.g. 'Flood Watch issued. <headline>.'."""
    verb = MESSAGE_TYPE_VERBS.get(alert.get("Type") or "", "updated")
    return _join(f"{alert.get('Event', 'Weather alert')} {verb}", clean_text(alert.get("Headline")))


def spoken_text(alert: dict[str, Any]) -> str:
    """Return the headline followed by the description and instruction."""
    return _join(
        spoken_headline(alert),
        clean_text(alert.get("Description")),
        clean_text(alert.get("Instruction")),
    )
