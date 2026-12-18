"""Read helpers for canonical Wikibase REST API statement documents.

Statements are stored as REST-shaped statement documents (one JSONB column
per statement) and read through these helpers instead of being decomposed.
Missing paths in a trusted document raise naturally; values of the wrong
type for a helper (e.g. a time content asked for as an entity ID) return
None.
"""

from .date import WikidataDate

_START_QUALIFIER_ID = "P580"
_END_QUALIFIER_ID = "P582"


def statement_property_id(document: dict) -> str:
    """Return the property ID (e.g. "P39") a statement belongs to."""
    return document["property"]["id"]


def statement_entity_id(document: dict) -> str | None:
    """Return the entity ID (e.g. "Q123") a statement points to.

    None when the main value is not a wikibase-item entity ID string
    (time values have dict content, somevalue/novalue have no content).
    """
    content = document["value"].get("content")
    if isinstance(content, str) and content.startswith("Q"):
        return content
    return None


def statement_time_value(document: dict) -> WikidataDate | None:
    """Return the main time value of a statement, or None if it is not a time value."""
    return _time_value(document["value"])


def find_qualifiers(document: dict, property_id: str) -> list[dict]:
    """Return the statement's qualifiers for a property, in document order."""
    return [
        qualifier
        for qualifier in document["qualifiers"]
        if qualifier["property"]["id"] == property_id
    ]


def qualifier_time_value(qualifier: dict) -> WikidataDate | None:
    """Return a qualifier's time value, or None if it is not a time value."""
    return _time_value(qualifier["value"])


def gregorian_date(value: dict) -> WikidataDate | None:
    """Return a CE Gregorian date for precision-aware comparisons."""
    date = _time_value(value)
    if date is None or date.is_bce:
        return None
    calendar = value["content"].get("calendarmodel", "").rsplit("/", 1)[-1]
    return date if calendar == "Q1985727" else None


def term_dates_reversed(start: dict, end: dict) -> bool:
    """Compare term qualifiers at their common precision; overlapping dates are valid."""
    start_date = gregorian_date(start["value"])
    end_date = gregorian_date(end["value"])
    if start_date is None or end_date is None:
        return False
    width = max(0, min(start_date.precision, end_date.precision, 11) - 8)
    first = start_date.extract_date_parts()[:width]
    last = end_date.extract_date_parts()[:width]
    return None not in (*first, *last) and first > last


def first_qualifier_time(document: dict, property_id: str) -> WikidataDate | None:
    """Time value of the first qualifier for a property, if any."""
    qualifiers = find_qualifiers(document, property_id)
    if not qualifiers:
        return None
    return qualifier_time_value(qualifiers[0])


def format_timeframe(document: dict) -> str:
    """Human-readable P580/P582 timeframe of a statement for display.

    Returns " (1949 - 1953)", " (1949 - present)", " (until 1953)", or
    "" when the statement carries no timeframe qualifiers. Dates render
    at their stored precision.
    """
    start = first_qualifier_time(document, _START_QUALIFIER_ID)
    end = first_qualifier_time(document, _END_QUALIFIER_ID)

    if start is not None:
        timeframe = f" ({start.to_display_string()}"
        if end is not None:
            return f"{timeframe} - {end.to_display_string()})"
        return f"{timeframe} - present)"
    if end is not None:
        return f" (until {end.to_display_string()})"
    return ""


def _time_value(value: dict) -> WikidataDate | None:
    """Parse a time value ({"type": "value", "content": {time, precision, ...}})."""
    content = value.get("content")
    if isinstance(content, dict) and "time" in content:
        return WikidataDate.from_wikidata_time(content["time"], content["precision"])
    return None
