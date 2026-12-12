from redflags.util import days_between, iso, parse_amount, parse_currency, parse_date


def test_dates_in_the_forms_the_portal_and_documents_use():
    assert iso(parse_date("2025-11-03 14:00:00")) == "2025-11-03 14:00"
    assert iso(parse_date("22.09.2025")) == "2025-09-22 00:00"
    assert iso(parse_date("03/11/2025 2.00 p.m.")) == "2025-11-03 14:00"
    assert iso(parse_date("on or before 3rd November 2025")) == "2025-11-03 00:00"
    assert iso(parse_date("27 April 2026")) == "2026-04-27 00:00"
    assert iso(parse_date("September 22, 2025")) == "2025-09-22 00:00"
    assert parse_date("no date here") is None


def test_days_between():
    assert round(days_between("2025-09-22 11:00", "2025-11-03 14:00"), 2) == 42.12
    assert days_between(None, "2025-11-03") is None


def test_amounts_and_currencies():
    assert parse_amount("Rs. 200,000.00") == 200000.0
    assert parse_amount("Rs.200.000.00") == 200000.0   # dots used as thousands separators
    assert parse_amount("4,925,000.00 (excluding taxes)") == 4925000.0
    assert parse_amount("1.5 million") == 1500000.0
    assert parse_amount("none") is None
    assert parse_currency("Rs. 200,000") == "LKR"
    assert parse_currency("US$ 25 million") == "USD"
    assert parse_currency("EUR") == "EUR"


def test_calendar_days_ignore_the_time_of_day():
    from redflags.util import calendar_days
    # Seen on promise.lk: an ICB tender open 14:30 on 8 Dec to 14:00 on 19 Jan is 42 days, not 41.98.
    assert calendar_days("2026-12-08 14:30", "2027-01-19 14:00") == 42
    assert calendar_days("2026-12-08", None) is None
