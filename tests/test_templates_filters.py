"""The template filters that turn curriculum numbers into words."""

import pytest

from app.templates import duration, pace


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(40, "~40 min"), (60, "~1 h"), (150, "~2 h"), (1510, "~25 h")],
)
def test_duration_is_rough_on_purpose(minutes, expected):
    assert duration(minutes) == expected


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (1510, "about 5 weeks at 5 h a week"),  # Phase 1: 25 h
        (300, "about 1 week at 5 h a week"),  # singular
        (30, "about 1 week at 5 h a week"),  # never less than a week
        (2100, "about 7 weeks at 5 h a week"),
    ],
)
def test_pace_turns_minutes_into_weeks(minutes, expected):
    assert pace(minutes) == expected
