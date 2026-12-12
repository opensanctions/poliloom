"""Tests for Wikidata dates and their precision."""

from datetime import UTC, datetime

import pytest

from poliloom.wikidata.date import WikidataDate


@pytest.mark.parametrize("date_string", ["2020", "2020-06", "2020-06-15"])
def test_validate_date_format(date_string):
    assert WikidataDate.validate_date_format(date_string) == date_string


@pytest.mark.parametrize("date_string", ["06/15/2020", ""])
def test_validate_date_format_rejects_invalid_input(date_string):
    with pytest.raises(ValueError, match="Invalid date format"):
        WikidataDate.validate_date_format(date_string)


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("2025", "2025-03-10", True),
        ("2024-03", "2024-05-10", False),
        ("2025-03", "2025-03-15", True),
        ("2025", "2025", True),
        ("2025-03-10", "2025-03-10", True),
        ("2024", "2025-01-01", False),
    ],
)
def test_dates_could_be_same(first, second, expected):
    a = WikidataDate.from_date_string(first)
    b = WikidataDate.from_date_string(second)

    assert a is not None and b is not None
    assert WikidataDate.dates_could_be_same(a, b) is expected
    assert WikidataDate.dates_could_be_same(b, a) is expected


def test_dates_could_be_same_with_unspecified_dates():
    date = WikidataDate.from_date_string("2025")

    assert date is not None
    assert not WikidataDate.dates_could_be_same(None, date)
    assert not WikidataDate.dates_could_be_same(date, None)
    assert WikidataDate.dates_could_be_same(None, None)


@pytest.mark.parametrize(
    ("first", "first_precision", "second", "second_precision", "expected"),
    [
        # Year precision ignores month/day placeholders in stored timestamps.
        ("+1962-01-01", 9, "+1962-00-00", 9, True),
        ("+2010-00-00", 8, "+2010-00-00", 8, True),
        ("+1801-00-00", 7, "+1801-00-00", 7, True),
        ("+1500-00-00", 6, "+1500-00-00", 6, True),
        # Compare enrichment dates against coarser Wikidata periods.
        ("+2015-00-00", 9, "+2010-00-00", 8, True),
        ("+1850-00-00", 9, "+1801-00-00", 7, True),
        ("+2018-06-00", 10, "+2010-00-00", 8, True),
        ("+1875-03-15", 11, "+1801-00-00", 7, True),
        ("+2005-00-00", 9, "+2010-00-00", 8, False),
        ("+1750-00-00", 9, "+1801-00-00", 7, False),
        # Compare dates with different enrichment precisions.
        ("+2020-03-15", 11, "+2020-03-00", 10, True),
        ("+2019-07-20", 11, "+2019-00-00", 9, True),
        ("+2021-09-00", 10, "+2021-00-00", 9, True),
        ("+2020-03-15", 11, "+2020-04-00", 10, False),
        ("+2019-12-31", 11, "+2020-00-00", 9, False),
        ("+2018-11-00", 10, "+2019-00-00", 9, False),
        # Cross-precision comparisons with unsupported precisions never match.
        ("+2500000-01-01", 4, "+1801-00-00", 7, False),
        ("+5000000000-00-00", 0, "+2020-00-00", 9, False),
        ("+10000-01-01", 5, "+2020-03-00", 10, False),
        ("+13798000000-01-01", 3, "+100000000-01-01", 1, False),
    ],
)
def test_wikidata_times_could_be_same(
    first, first_precision, second, second_precision, expected
):
    a = WikidataDate.from_wikidata_time(f"{first}T00:00:00Z", first_precision)
    b = WikidataDate.from_wikidata_time(f"{second}T00:00:00Z", second_precision)

    assert a is not None and b is not None
    assert WikidataDate.dates_could_be_same(a, b) is expected
    assert WikidataDate.dates_could_be_same(b, a) is expected


@pytest.mark.parametrize(
    ("date_string", "expected"),
    [("1962", 9), ("1962-06", 10), ("1962-06-15", 11), (None, 0)],
)
def test_get_date_precision(date_string, expected):
    assert WikidataDate.get_date_precision(date_string) == expected


@pytest.mark.parametrize(
    ("first", "second", "second_is_more_precise"),
    [
        ("1962", "1962-06-15", True),
        ("1962", "1965", False),
        ("1962-06-15", "1965-12-31", False),
    ],
)
def test_more_precise_date(first, second, second_is_more_precise):
    a = WikidataDate.from_date_string(first)
    b = WikidataDate.from_date_string(second)

    assert a is not None and b is not None
    expected = b if second_is_more_precise else None
    assert WikidataDate.more_precise_date(a, b) == expected
    assert WikidataDate.more_precise_date(b, a) == expected


def test_more_precise_date_with_unspecified_dates():
    date = WikidataDate.from_date_string("1962")

    assert date is not None
    assert WikidataDate.more_precise_date(None, date) == date
    assert WikidataDate.more_precise_date(date, None) == date
    assert WikidataDate.more_precise_date(None, None) is None


@pytest.mark.parametrize(
    ("date_string", "time_string", "precision"),
    [("2020-06-15", "+2020-06-15T00:00:00Z", 11), ("2020", "+2020-00-00T00:00:00Z", 9)],
)
def test_to_rest_time_content(date_string, time_string, precision):
    date = WikidataDate.from_date_string(date_string)

    assert date.to_rest_time_content() == {
        "time": time_string,
        "precision": precision,
        "calendarmodel": "http://www.wikidata.org/entity/Q1985727",
    }


@pytest.mark.parametrize(
    ("time_string", "precision"),
    [
        ("-0347-00-00T00:00:00Z", 9),  # BCE
        ("+1990-00-00T00:00:00Z", 8),  # Decade
        ("+1800-00-00T00:00:00Z", 7),  # Century
        ("+1001-00-00T00:00:00Z", 6),  # Millennium
    ],
)
def test_wikidata_time_is_over_five_years_ago(time_string, precision):
    date = WikidataDate(time_string=time_string, precision=precision)

    assert date.is_over_years_ago(5)


@pytest.mark.parametrize(
    ("years_ago", "month_day_suffix", "expected"),
    [
        (0, "", False),
        (10, "", True),
        (10, "-06", True),
        (10, "-01-01", True),
        (0, "-01-01", False),
        (5, "", False),  # Exactly five years ago is not over the cutoff.
        (6, "", True),
    ],
)
def test_is_over_five_years_ago(years_ago, month_day_suffix, expected):
    year = datetime.now(UTC).year - years_ago
    date = WikidataDate.from_date_string(f"{year}{month_day_suffix}")

    assert date.is_over_years_ago(5) is expected


def test_sorting_order():
    dates = [WikidataDate.from_date_string(d) for d in ("2023", "2021-06-15", "2021")]

    assert [d.to_display_string() for d in sorted(dates)] == [
        "2021",
        "2021-06-15",
        "2023",
    ]


def test_less_than_orders_dates_chronologically():
    earlier = WikidataDate.from_date_string("2020")
    later = WikidataDate.from_date_string("2021")

    assert earlier < later
    assert not later < earlier


@pytest.mark.parametrize(
    ("end", "next_start", "expected"),
    [
        ("2021", "2022", True),
        ("2021", "2021", True),
        ("2022", "2021", False),
        ("2021", "2023", False),
        ("2019", "2022", False),
        ("2021-06", "2021-07", True),
        ("2021-06", "2021-06", True),
        ("2021-07", "2021-06", False),
        ("2021-06", "2021-08", False),
        ("2021-03", "2021-06", False),
        ("2021-12", "2022-01", True),  # Year rollover
        ("2021-10-26", "2021-10-27", True),
        ("2021-10-26", "2021-10-26", True),
        ("2021-10-27", "2021-10-26", False),
        ("2021-10-26", "2021-10-28", False),
        ("2021-01-01", "2021-06-15", False),
        ("2021-01-31", "2021-02-01", True),  # Month rollover
        ("2021", "2022-01-15", False),  # Mixed precision
    ],
)
def test_is_consecutive_with(end, next_start, expected):
    a = WikidataDate.from_date_string(end)
    b = WikidataDate.from_date_string(next_start)

    assert a.is_consecutive_with(b) is expected
