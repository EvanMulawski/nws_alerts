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
# State codes after a county or place name, e.g. "Worcester MA, Hartford CT and Tolland CT."
_STATE_AFTER_PLACE = re.compile(
    rf"(?<=[a-z]) (?:{US_STATES})(?=[,.;]|\s+(?:and|or)\b|\s*$)", re.MULTILINE
)
_UNITS = (
    (re.compile(r"(\d)\s*mph\b", re.IGNORECASE), r"\1 miles per hour"),
    (re.compile(r"(\d)\s*kts?\b", re.IGNORECASE), r"\1 knots"),
    (re.compile(r"(\d)\s*ft\b", re.IGNORECASE), r"\1 feet"),
)


def clean_text(text: str | None) -> str:
    """Clean one block of NWS alert text for speech."""
    if not text:
        return ""
    text = _PRODUCT_ID.sub("", text)
    text = _URL.sub(r"\1", text)
    text = _TIME_ZONE.sub(" ", text)
    text = _STATE_AFTER_PLACE.sub("", text)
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
