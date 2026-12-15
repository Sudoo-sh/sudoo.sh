"""Deploy windows, the maths (projects/deploy_policy.py): when a policy lets a push be applied, when it opens next,
windows that cross midnight, freezes with their reason, and the days the clocks change (DST)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from sudoo.projects import deploy_policy as policy

UTCZ = ZoneInfo("UTC")
BERLIN = ZoneInfo("Europe/Berlin")
NEW_YORK = ZoneInfo("America/New_York")
EVERY_DAY = list(range(7))
WEEKDAYS = [0, 1, 2, 3, 4]


def at(text: str, zone: ZoneInfo = UTCZ) -> datetime:
    """A moment given as local wall-clock time in `zone`, as UTC."""
    return datetime.fromisoformat(text).replace(tzinfo=zone).astimezone(UTC)


def window(start: str, end: str, days: list[int] | None = None) -> dict[str, object]:
    return {"days": EVERY_DAY if days is None else days, "start": start, "end": end}


def make(windows: list[dict[str, object]] | None = None, freezes: list[dict[str, str]] | None = None) -> dict:
    return policy.clean({"windows": windows or [], "freezes": freezes or []})


# ---------------------------------------------------------------- cleaning what is sent


def test_an_empty_policy_restricts_nothing() -> None:
    empty = make()
    assert not policy.restricted(empty)
    assert policy.state_at(empty, UTCZ, at("2026-12-15T03:00"))["open"] is True
    assert policy.next_opening(empty, UTCZ, at("2026-12-15T03:00")) == at("2026-12-15T03:00")


def test_clean_keeps_a_valid_policy_in_order() -> None:
    found = policy.clean(
        {
            "timezone": "Africa/Cairo",
            "windows": [{"days": [4, 0, 0], "start": "22:00", "end": "24:00"}],
            "freezes": [{"start": "2026-12-24", "end": "2026-12-26", "reason": " Holidays "}],
        }
    )
    assert found == {
        "timezone": "Africa/Cairo",
        "windows": [{"days": [0, 4], "start": "22:00", "end": "24:00"}],
        "freezes": [{"start": "2026-12-24", "end": "2026-12-26", "reason": "Holidays"}],
    }
    assert policy.restricted(found)
    assert policy.clean({"windows": []}) == {"timezone": None, "windows": [], "freezes": []}


@pytest.mark.parametrize(
    "raw",
    [
        "not a dict",
        {"timezone": "Mars/Base"},
        {"timezone": 5},
        {"windows": "daily"},
        {"windows": [{"days": [], "start": "22:00", "end": "23:00"}]},
        {"windows": [{"days": [7], "start": "22:00", "end": "23:00"}]},
        {"windows": [{"days": [True], "start": "22:00", "end": "23:00"}]},
        {"windows": [{"days": [1], "start": "25:00", "end": "23:00"}]},
        {"windows": [{"days": [1], "start": "22:00", "end": "23:60"}]},
        {"windows": [{"days": [1], "start": "24:00", "end": "23:00"}]},
        {"windows": [{"days": [1], "start": "9:00", "end": "23:00"}]},
        {"windows": [{"days": [1], "start": "22:00"}]},
        {"windows": [window("01:00", "02:00")] * (policy.MAX_WINDOWS + 1)},
        {"freezes": [{"start": "2026-12-26", "end": "2026-12-24", "reason": "x"}]},
        {"freezes": [{"start": "2026-02-30", "end": "2026-03-01", "reason": "x"}]},
        {"freezes": [{"start": "2026-12-24", "end": "2026-12-26", "reason": " "}]},
        {"freezes": [{"start": "2026-12-24", "end": "2026-12-26", "reason": "x" * (policy.REASON_MAX + 1)}]},
        {"freezes": [{"start": "2026-12-24", "end": "2026-12-26", "reason": "a\x00b"}]},
        {"freezes": [{"start": "2026-12-24", "end": "2026-12-26", "reason": "x"}] * (policy.MAX_FREEZES + 1)},
        {"windows": [], "other": 1},
    ],
)
def test_clean_refuses_what_is_not_a_policy(raw: object) -> None:
    with pytest.raises(ValueError):
        policy.clean(raw)


def test_clean_accepts_the_largest_policy() -> None:
    found = policy.clean(
        {
            "windows": [window("01:00", "02:00")] * policy.MAX_WINDOWS,
            "freezes": [{"start": "2026-12-24", "end": "2026-12-24", "reason": "x" * policy.REASON_MAX}]
            * policy.MAX_FREEZES,
        }
    )
    assert len(found["windows"]) == policy.MAX_WINDOWS and len(found["freezes"]) == policy.MAX_FREEZES


# ---------------------------------------------------------------- windows


def test_a_window_on_the_same_day() -> None:
    nightly = make([window("22:00", "23:59")])
    assert not policy.state_at(nightly, UTCZ, at("2026-12-15T21:59"))["open"]
    assert policy.state_at(nightly, UTCZ, at("2026-12-15T22:00"))["open"]
    assert policy.state_at(nightly, UTCZ, at("2026-12-15T23:58"))["open"]
    assert not policy.state_at(nightly, UTCZ, at("2026-12-15T23:59"))["open"]  # the end is not inside
    assert policy.next_opening(nightly, UTCZ, at("2026-12-15T10:00")) == at("2026-12-15T22:00")
    assert policy.next_opening(nightly, UTCZ, at("2026-12-15T23:59")) == at("2026-12-16T22:00")
    assert policy.next_opening(nightly, UTCZ, at("2026-12-15T22:30")) == at("2026-12-15T22:30")  # open now


def test_a_window_that_crosses_midnight_belongs_to_the_day_it_starts() -> None:
    friday_night = make([window("22:00", "02:00", [4])])  # Friday 22:00 to Saturday 02:00
    assert policy.state_at(friday_night, UTCZ, at("2026-12-18T23:00"))["open"]  # Friday
    assert policy.state_at(friday_night, UTCZ, at("2026-12-19T01:59"))["open"]  # Saturday morning
    assert not policy.state_at(friday_night, UTCZ, at("2026-12-19T02:00"))["open"]
    assert not policy.state_at(friday_night, UTCZ, at("2026-12-19T23:00"))["open"]  # Saturday night: no
    assert not policy.state_at(friday_night, UTCZ, at("2026-12-18T01:00"))["open"]  # Friday morning: Thursday's
    assert policy.next_opening(friday_night, UTCZ, at("2026-12-15T12:00")) == at("2026-12-18T22:00")


def test_weekdays_after_six_and_until_midnight() -> None:
    evenings = make([window("18:00", "24:00", WEEKDAYS)])
    assert policy.state_at(evenings, UTCZ, at("2026-12-18T23:59"))["open"]  # Friday
    assert not policy.state_at(evenings, UTCZ, at("2026-12-19T00:00"))["open"]  # Saturday
    assert not policy.state_at(evenings, UTCZ, at("2026-12-19T19:00"))["open"]
    assert policy.next_opening(evenings, UTCZ, at("2026-12-19T19:00")) == at("2026-12-21T18:00")  # Monday


def test_never_on_friday() -> None:
    not_friday = make([window("00:00", "00:00", [0, 1, 2, 3, 5, 6])])  # the whole day, every day but Friday
    assert policy.state_at(not_friday, UTCZ, at("2026-12-17T23:59"))["open"]  # Thursday
    assert not policy.state_at(not_friday, UTCZ, at("2026-12-18T00:00"))["open"]
    assert not policy.state_at(not_friday, UTCZ, at("2026-12-18T23:59"))["open"]
    assert policy.state_at(not_friday, UTCZ, at("2026-12-19T00:00"))["open"]
    assert policy.next_opening(not_friday, UTCZ, at("2026-12-18T09:00")) == at("2026-12-19T00:00")


def test_one_window_closing_as_the_next_opens_stays_open() -> None:
    joined = make([window("20:00", "22:00"), window("22:00", "23:00")])
    assert policy.state_at(joined, UTCZ, at("2026-12-15T22:00"))["open"]
    assert policy.state_at(joined, UTCZ, at("2026-12-15T21:59"))["open"]
    assert not policy.state_at(joined, UTCZ, at("2026-12-15T23:00"))["open"]


def test_windows_follow_the_policy_time_zone() -> None:
    nightly = make([window("22:00", "23:00")])
    assert policy.state_at(nightly, BERLIN, at("2026-12-15T21:30"))["open"]  # 22:30 in Berlin (UTC+1)
    assert not policy.state_at(nightly, BERLIN, at("2026-12-15T22:30"))["open"]
    assert policy.next_opening(nightly, BERLIN, at("2026-12-15T10:00")) == at("2026-12-15T22:00", BERLIN)


# ---------------------------------------------------------------- freezes


HOLIDAYS = {"start": "2026-12-24", "end": "2026-12-26", "reason": "Holidays"}


def test_a_freeze_closes_whole_days_and_wins_over_windows() -> None:
    frozen = make([window("00:00", "00:00")], [HOLIDAYS])
    before = policy.state_at(frozen, UTCZ, at("2026-12-23T23:59"))
    assert before == {"open": True, "freeze": None}
    first = policy.state_at(frozen, UTCZ, at("2026-12-24T00:00"))
    assert first == {"open": False, "freeze": HOLIDAYS}
    assert policy.state_at(frozen, UTCZ, at("2026-12-26T23:59"))["freeze"] == HOLIDAYS
    assert policy.state_at(frozen, UTCZ, at("2026-12-27T00:00")) == {"open": True, "freeze": None}
    assert policy.next_opening(frozen, UTCZ, at("2026-12-25T12:00")) == at("2026-12-27T00:00")


def test_a_freeze_alone_restricts_only_its_days() -> None:
    frozen = make(freezes=[HOLIDAYS])
    assert policy.restricted(frozen)
    assert policy.state_at(frozen, UTCZ, at("2026-12-20T03:00"))["open"]
    assert not policy.state_at(frozen, UTCZ, at("2026-12-25T03:00"))["open"]


def test_after_a_freeze_the_next_window_opens() -> None:
    nightly = make([window("22:00", "02:00")], [HOLIDAYS])
    # the night of the 26th starts inside the freeze: the window opens when the freeze ends, at midnight
    assert policy.next_opening(nightly, UTCZ, at("2026-12-25T12:00")) == at("2026-12-27T00:00")
    daytime = make([window("09:00", "17:00")], [HOLIDAYS])
    assert policy.next_opening(daytime, UTCZ, at("2026-12-25T12:00")) == at("2026-12-27T09:00")


def test_freezes_follow_the_policy_time_zone() -> None:
    frozen = make(freezes=[HOLIDAYS])
    assert not policy.state_at(frozen, BERLIN, at("2026-12-23T23:30"))["open"]  # already the 24th in Berlin
    assert policy.state_at(frozen, BERLIN, at("2026-12-26T23:30"))["open"]  # already the 27th


def test_no_opening_within_the_horizon() -> None:
    frozen = make(freezes=[{"start": "2026-01-01", "end": "2028-12-31", "reason": "Closed"}])
    assert policy.next_opening(frozen, UTCZ, at("2026-12-15T12:00")) is None
    never = make([window("10:00", "11:00", [0])], [{"start": "2026-12-14", "end": "2028-12-31", "reason": "x"}])
    assert policy.next_opening(never, UTCZ, at("2026-12-15T12:00")) is None
    later = make([window("10:00", "11:00")], [{"start": "2026-12-14", "end": "2027-01-04", "reason": "x"}])
    assert policy.next_opening(later, UTCZ, at("2026-12-15T12:00")) == at("2027-01-05T10:00")


# ---------------------------------------------------------------- the days the clocks change


def test_a_window_starting_in_the_hour_skipped_in_spring_opens_when_the_clock_jumps() -> None:
    # Berlin, 29 March 2026: 02:00 becomes 03:00 (UTC 01:00)
    early = make([window("02:30", "04:00")])
    assert policy.next_opening(early, BERLIN, at("2026-03-29T00:00", BERLIN)) == datetime(2026, 3, 29, 1, 0, tzinfo=UTC)
    assert policy.state_at(early, BERLIN, datetime(2026, 3, 29, 1, 0, tzinfo=UTC))["open"]  # 03:00 local
    assert not policy.state_at(early, BERLIN, datetime(2026, 3, 29, 0, 59, tzinfo=UTC))["open"]  # 01:59 local
    # the next day it opens at 02:30 again
    assert policy.next_opening(early, BERLIN, at("2026-03-29T05:00", BERLIN)) == at("2026-03-30T02:30", BERLIN)


def test_a_window_inside_the_skipped_hour_does_not_open_that_day() -> None:
    lost = make([window("02:10", "02:50")])
    assert policy.next_opening(lost, BERLIN, at("2026-03-29T00:00", BERLIN)) == at("2026-03-30T02:10", BERLIN)


def test_a_window_in_the_hour_repeated_in_autumn_opens_at_its_first_time() -> None:
    # Berlin, 25 October 2026: 03:00 becomes 02:00 again (UTC 01:00); 02:30 happens twice
    repeated = make([window("02:30", "02:45")])
    first = datetime(2026, 10, 25, 0, 30, tzinfo=UTC)  # 02:30 CEST
    assert policy.next_opening(repeated, BERLIN, at("2026-10-25T00:00", BERLIN)) == first
    assert policy.state_at(repeated, BERLIN, first)["open"]
    assert policy.state_at(repeated, BERLIN, datetime(2026, 10, 25, 1, 30, tzinfo=UTC))["open"]  # 02:30 CET too
    assert not policy.state_at(repeated, BERLIN, datetime(2026, 10, 25, 1, 0, tzinfo=UTC))["open"]  # 02:00 CET


def test_a_window_across_midnight_on_a_clock_change_day() -> None:
    nightly = make([window("22:00", "06:00")])
    # New York, 8 March 2026 at 02:00 the clock jumps to 03:00: the night still ends at 06:00 local
    assert policy.state_at(nightly, NEW_YORK, at("2026-03-08T05:59", NEW_YORK))["open"]
    assert not policy.state_at(nightly, NEW_YORK, at("2026-03-08T06:00", NEW_YORK))["open"]
    assert policy.next_opening(nightly, NEW_YORK, at("2026-03-08T12:00", NEW_YORK)) == at("2026-03-08T22:00", NEW_YORK)
    assert at("2026-03-08T22:00", NEW_YORK) - at("2026-03-07T22:00", NEW_YORK) == timedelta(hours=23)


# ---------------------------------------------------------------- describing it


def test_describe_says_when_and_why() -> None:
    nightly = make([window("22:00", "23:00")], [HOLIDAYS])
    found = policy.describe(nightly, BERLIN, at("2026-12-15T10:00", BERLIN))
    assert found == {
        "restricted": True,
        "open": False,
        "status": "waiting",
        "freeze": None,
        "next_opening": at("2026-12-15T22:00", BERLIN),
        "timezone": "Europe/Berlin",
        "utc_offset": "+01:00",
    }
    frozen = policy.describe(nightly, BERLIN, at("2026-12-25T10:00", BERLIN))
    assert frozen["status"] == "frozen" and frozen["freeze"] == HOLIDAYS
    assert frozen["next_opening"] == at("2026-12-27T22:00", BERLIN)
    inside = policy.describe(nightly, BERLIN, at("2026-12-15T22:10", BERLIN))
    assert inside["status"] == "open" and inside["open"] is True
    free = policy.describe(make(), NEW_YORK, at("2026-07-01T10:00", NEW_YORK))
    assert free["status"] == "open" and not free["restricted"] and free["utc_offset"] == "-04:00"
    stuck = policy.describe(make(freezes=[{"start": "2026-01-01", "end": "2028-12-31", "reason": "x"}]), UTCZ,
                            at("2026-12-15T10:00"))  # fmt: skip
    assert stuck["status"] == "frozen" and stuck["next_opening"] is None
    none = policy.describe(make([window("10:00", "11:00", [0])], [{"start": "2026-12-20", "end": "2028-12-31",
                                                                     "reason": "x"}]), UTCZ, at("2026-12-15T12:00"))  # fmt: skip
    assert none["status"] == "no_opening" and none["next_opening"] is None


# ---------------------------------------------------------------- what the mutation check asked for


@pytest.mark.parametrize(
    "raw,where",
    [
        ("policy", r"^policy: \{"),
        ({"other": 1}, r"^policy: unknown key 'other'"),
        ({"windows": "x"}, r"^windows: a list of at most 20"),
        ({"freezes": "x"}, r"^freezes: a list of at most 50"),
        ({"timezone": 5}, r"^timezone: a time zone name"),
        ({"timezone": "Mars/Base"}, r"^timezone: unknown time zone"),
        ({"windows": [window("01:00", "02:00"), {"days": [1]}]}, r"^windows\[1\]: \{"),
        ({"windows": [{"days": [], "start": "01:00", "end": "02:00"}]}, r"^windows\[0\]\.days: "),
        ({"windows": [{"days": [1], "start": "1:00", "end": "02:00"}]}, r"^windows\[0\]\.start: "),
        ({"windows": [{"days": [1], "start": "01:00", "end": "25:00"}]}, r"^windows\[0\]\.end: "),
        ({"freezes": [HOLIDAYS, {"start": "2026-12-24"}]}, r"^freezes\[1\]: \{"),
        ({"freezes": [{"start": 20261224, "end": "2026-12-24", "reason": "x"}]}, r"^freezes\[0\]\.start: a date"),
        ({"freezes": [{"start": "2026-12-24", "end": "2026-13-01", "reason": "x"}]}, r"^freezes\[0\]\.end: a date"),
        ({"freezes": [{"start": "2026-12-25", "end": "2026-12-24", "reason": "x"}]}, r"^freezes\[0\]: the end"),
        ({"freezes": [{"start": "2026-12-24", "end": "2026-12-24", "reason": "a\x7fb"}]}, r"^freezes\[0\]\.reason: "),
    ],
)
def test_a_refusal_says_where(raw: object, where: str) -> None:
    with pytest.raises(ValueError, match=where):
        policy.clean(raw)


def test_an_empty_time_zone_is_the_servers() -> None:
    assert policy.clean_timezone("") is None and policy.clean_timezone(None) is None
    assert policy.clean_timezone("Africa/Cairo") == "Africa/Cairo"


def test_windows_alone_restrict() -> None:
    assert policy.restricted({"windows": [window("01:00", "02:00")], "freezes": []})
    assert not policy.restricted({"windows": [], "freezes": []})


def test_sunday_night_runs_into_monday_morning() -> None:
    sunday_night = make([window("22:00", "02:00", [6])])
    assert policy.state_at(sunday_night, UTCZ, at("2026-12-21T01:00"))["open"]  # Monday 01:00
    assert not policy.state_at(sunday_night, UTCZ, at("2026-12-22T01:00"))["open"]  # Tuesday 01:00


def test_the_horizon_is_counted_in_whole_days() -> None:
    start = at("2026-12-15T12:00")
    last = (start + timedelta(days=policy.HORIZON_DAYS - 1)).date().isoformat()
    beyond = (start + timedelta(days=policy.HORIZON_DAYS)).date().isoformat()
    just_in = make(freezes=[{"start": "2026-12-01", "end": last, "reason": "x"}])
    assert policy.next_opening(just_in, UTCZ, start) == at(
        f"{(start + timedelta(days=policy.HORIZON_DAYS)).date()}T00:00"
    )
    too_far = make(freezes=[{"start": "2026-12-01", "end": beyond, "reason": "x"}])
    assert policy.next_opening(too_far, UTCZ, start) is None


def test_the_offset_of_utc_is_zero() -> None:
    assert policy.describe(make(), UTCZ, at("2026-12-15T10:00"))["utc_offset"] == "+00:00"
    assert policy.describe(make(), ZoneInfo("Asia/Kolkata"), at("2026-12-15T10:00"))["utc_offset"] == "+05:30"
