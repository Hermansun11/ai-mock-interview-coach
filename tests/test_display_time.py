from review_view import format_time


def test_utc_turns_show_hong_kong_clock_time():
    assert format_time("2026-11-23T05:12:10Z") == "13:12"
    assert format_time("2026-11-23T05:12:10+00:00") == "13:12"
    assert format_time("2026-11-23T13:12:10+08:00") == "13:12"


def test_record_date_rolls_over_and_identifies_timezone():
    assert format_time("2026-11-22T20:12:10Z", date=True) == "2026-11-23 04:12 UTC+08:00"


def test_missing_invalid_and_legacy_naive_timestamps():
    assert format_time(None) == ""
    assert format_time("not a timestamp") == ""
    assert format_time("2026-11-23T13:12:00") == "13:12"
