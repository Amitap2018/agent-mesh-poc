import datetime
import types

import pytest

import schedule
from schedule import (
    CancelJob,
    IntervalError,
    Job,
    ScheduleError,
    ScheduleValueError,
    Scheduler,
)


# --------------------------------------------------------------------------
# helpers / fixtures
# --------------------------------------------------------------------------


def noop():
    pass


class _Meta(type):
    """Makes isinstance(real_datetime, MockDatetime) work."""

    def __instancecheck__(cls, obj):
        return isinstance(obj, datetime.datetime)


class Clock:
    def __init__(self, now):
        self.now = now

    def set(self, now):
        self.now = now

    def advance(self, **kwargs):
        self.now += datetime.timedelta(**kwargs)


@pytest.fixture(autouse=True)
def _clean_default_scheduler():
    schedule.clear()
    yield
    schedule.clear()


@pytest.fixture
def sched():
    return Scheduler()


@pytest.fixture
def clock(monkeypatch):
    """Freeze schedule's notion of 'now' at Wed 2020-01-15 10:30:15."""
    clk = Clock(datetime.datetime(2020, 1, 15, 10, 30, 15))

    class MockDatetime(datetime.datetime, metaclass=_Meta):
        @classmethod
        def now(cls, tz=None):
            return clk.now

    fake = types.SimpleNamespace(
        datetime=MockDatetime,
        timedelta=datetime.timedelta,
        time=datetime.time,
    )
    monkeypatch.setattr(schedule, "datetime", fake)
    return clk


def dt(*args):
    return datetime.datetime(*args)


class Counter:
    def __init__(self, ret=None):
        self.calls = 0
        self.ret = ret

    def __call__(self):
        self.calls += 1
        return self.ret


# --------------------------------------------------------------------------
# exceptions
# --------------------------------------------------------------------------


def test_exception_hierarchy():
    assert issubclass(IntervalError, ScheduleValueError)
    assert issubclass(ScheduleValueError, ScheduleError)
    assert issubclass(ScheduleError, Exception)


# --------------------------------------------------------------------------
# unit properties and interval errors
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "singular,plural",
    [
        ("second", "seconds"),
        ("minute", "minutes"),
        ("hour", "hours"),
        ("day", "days"),
        ("week", "weeks"),
    ],
)
def test_unit_properties(sched, singular, plural):
    job = sched.every()
    assert getattr(job, singular) is job
    assert job.unit == plural
    job2 = sched.every(3)
    assert getattr(job2, plural) is job2
    assert job2.unit == plural


@pytest.mark.parametrize(
    "prop",
    [
        "second",
        "minute",
        "hour",
        "day",
        "week",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    ],
)
def test_singular_unit_with_interval_not_one_raises(sched, prop):
    job = sched.every(2)
    with pytest.raises(IntervalError):
        getattr(job, prop)


def test_every_default_interval_and_scheduler(sched):
    job = sched.every()
    assert job.interval == 1
    assert job.scheduler is sched
    assert isinstance(job, Job)


def test_weekday_sets_start_day_and_weeks_unit(sched):
    job = sched.every().monday
    assert job.start_day == "monday"
    assert job.unit == "weeks"


# --------------------------------------------------------------------------
# next run calculation
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "build,expected",
    [
        (lambda s: s.every().second, dt(2020, 1, 15, 10, 30, 16)),
        (lambda s: s.every(5).seconds, dt(2020, 1, 15, 10, 30, 20)),
        (lambda s: s.every().minute, dt(2020, 1, 15, 10, 31, 15)),
        (lambda s: s.every(5).minutes, dt(2020, 1, 15, 10, 35, 15)),
        (lambda s: s.every().hour, dt(2020, 1, 15, 11, 30, 15)),
        (lambda s: s.every(3).hours, dt(2020, 1, 15, 13, 30, 15)),
        (lambda s: s.every().day, dt(2020, 1, 16, 10, 30, 15)),
        (lambda s: s.every(2).days, dt(2020, 1, 17, 10, 30, 15)),
        (lambda s: s.every().week, dt(2020, 1, 22, 10, 30, 15)),
        (lambda s: s.every(2).weeks, dt(2020, 1, 29, 10, 30, 15)),
    ],
)
def test_next_run_simple_intervals(sched, clock, build, expected):
    job = build(sched).do(noop)
    assert job.next_run == expected


@pytest.mark.parametrize(
    "day,expected_day",
    [
        ("monday", 20),
        ("tuesday", 21),
        ("wednesday", 22),  # today is wednesday: must be next week, not now
        ("thursday", 16),
        ("friday", 17),
        ("saturday", 18),
        ("sunday", 19),
    ],
)
def test_next_run_weekday(sched, clock, day, expected_day):
    job = getattr(sched.every(), day).do(noop)
    assert job.next_run == dt(2020, 1, expected_day, 10, 30, 15)


def test_weekday_at_time_today_still_in_future(sched, clock):
    job = sched.every().wednesday.at("11:00").do(noop)
    assert job.next_run == dt(2020, 1, 15, 11, 0, 0)


def test_weekday_at_time_today_already_passed(sched, clock):
    job = sched.every().wednesday.at("10:00").do(noop)
    assert job.next_run == dt(2020, 1, 22, 10, 0, 0)


def test_weekday_at_time_other_day(sched, clock):
    job = sched.every().monday.at("09:00").do(noop)
    assert job.next_run == dt(2020, 1, 20, 9, 0, 0)


@pytest.mark.parametrize(
    "at,expected",
    [
        ("12:00", dt(2020, 1, 15, 12, 0, 0)),
        ("09:00", dt(2020, 1, 16, 9, 0, 0)),
        ("10:30:15", dt(2020, 1, 16, 10, 30, 15)),  # equal to now -> tomorrow
        ("10:30:16", dt(2020, 1, 15, 10, 30, 16)),
        ("10:30:30", dt(2020, 1, 15, 10, 30, 30)),
    ],
)
def test_daily_at(sched, clock, at, expected):
    job = sched.every().day.at(at).do(noop)
    assert job.next_run == expected


def test_every_two_days_at(sched, clock):
    job = sched.every(2).days.at("12:00").do(noop)
    assert job.next_run == dt(2020, 1, 17, 12, 0, 0)


def test_daily_at_across_year_boundary(sched, clock):
    clock.set(dt(2020, 12, 31, 23, 59, 59))
    job = sched.every().day.at("10:00").do(noop)
    assert job.next_run == dt(2021, 1, 1, 10, 0, 0)


@pytest.mark.parametrize(
    "at,expected",
    [
        (":30", dt(2020, 1, 15, 11, 30, 0)),  # 10:30:00 already passed
        (":45", dt(2020, 1, 15, 10, 45, 0)),
        ("15:20", dt(2020, 1, 15, 11, 15, 20)),
        ("45:20", dt(2020, 1, 15, 10, 45, 20)),
    ],
)
def test_hourly_at(sched, clock, at, expected):
    job = sched.every().hour.at(at).do(noop)
    assert job.next_run == expected


def test_every_two_hours_at(sched, clock):
    job = sched.every(2).hours.at(":15").do(noop)
    assert job.next_run == dt(2020, 1, 15, 12, 15, 0)


@pytest.mark.parametrize(
    "at,expected",
    [
        (":20", dt(2020, 1, 15, 10, 30, 20)),
        (":10", dt(2020, 1, 15, 10, 31, 10)),
        (":15", dt(2020, 1, 15, 10, 31, 15)),
    ],
)
def test_minutely_at(sched, clock, at, expected):
    job = sched.every().minute.at(at).do(noop)
    assert job.next_run == expected


def test_at_clears_microseconds(sched, clock):
    clock.set(dt(2020, 1, 15, 10, 30, 15, 500000))
    job = sched.every().minute.at(":20").do(noop)
    assert job.next_run == dt(2020, 1, 15, 10, 30, 20, 0)


def test_next_run_unit_missing_raises(sched):
    job = sched.every(1)
    with pytest.raises(ScheduleValueError):
        job.do(noop)
    assert sched.jobs == []


def test_next_run_invalid_unit_raises(sched):
    job = sched.every()
    job.unit = "fortnights"
    with pytest.raises(ScheduleValueError):
        job.do(noop)


def test_start_day_with_non_week_unit_raises(sched):
    job = Job(1, sched)
    job.start_day = "monday"
    job.unit = "days"
    with pytest.raises(ScheduleValueError):
        job.do(noop)


def test_invalid_start_day_raises(sched):
    job = Job(1, sched)
    job.start_day = "funday"
    job.unit = "weeks"
    with pytest.raises(ScheduleValueError):
        job.do(noop)


def test_move_to_next_weekday_helpers():
    wed = dt(2020, 1, 15, 10, 0, 0)
    assert schedule._move_to_next_weekday(wed, "wednesday") == wed
    assert schedule._move_to_next_weekday(wed, "monday") == dt(2020, 1, 20, 10, 0, 0)
    assert schedule._move_to_next_weekday(wed, "friday") == dt(2020, 1, 17, 10, 0, 0)
    assert schedule._weekday_index("monday") == 0
    assert schedule._weekday_index("sunday") == 6
    with pytest.raises(ScheduleValueError):
        schedule._weekday_index("Monday")


# --------------------------------------------------------------------------
# randomized intervals: to()
# --------------------------------------------------------------------------


def test_to_returns_job_and_sets_latest(sched):
    job = sched.every(5)
    assert job.to(10) is job
    assert job.latest == 10


def test_to_uses_randint_with_bounds(sched, clock, monkeypatch):
    calls = []

    def fake_randint(a, b):
        calls.append((a, b))
        return 8

    monkeypatch.setattr(schedule.random, "randint", fake_randint)
    job = sched.every(5).to(10).seconds.do(noop)
    assert calls == [(5, 10)]
    assert job.next_run == clock.now + datetime.timedelta(seconds=8)


def test_to_next_run_within_bounds(sched, clock):
    for _ in range(30):
        job = sched.every(5).to(10).seconds.do(noop)
        delta = (job.next_run - clock.now).total_seconds()
        assert 5 <= delta <= 10


def test_to_latest_smaller_than_interval_raises(sched):
    with pytest.raises(ScheduleError):
        sched.every(10).to(5).seconds.do(noop)
    assert sched.jobs == []


def test_to_equal_bounds_ok(sched, clock):
    job = sched.every(5).to(5).seconds.do(noop)
    assert job.next_run == clock.now + datetime.timedelta(seconds=5)


# --------------------------------------------------------------------------
# at() validation
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "unit,time_str,expected",
    [
        ("days", "12:34", datetime.time(12, 34, 0)),
        ("days", "01:02:03", datetime.time(1, 2, 3)),
        ("days", "00:00", datetime.time(0, 0, 0)),
        ("days", "23:59:59", datetime.time(23, 59, 59)),
        ("hours", ":15", datetime.time(0, 15, 0)),
        ("hours", "15:20", datetime.time(0, 15, 20)),
        ("minutes", ":45", datetime.time(0, 0, 45)),
    ],
)
def test_at_parses_time(sched, unit, time_str, expected):
    job = getattr(sched.every(), unit)
    assert job.at(time_str) is job
    assert job.at_time == expected


def test_at_with_weekday_parses_time(sched):
    job = sched.every().monday.at("12:00")
    assert job.at_time == datetime.time(12, 0)


@pytest.mark.parametrize(
    "unit,time_str",
    [
        ("days", "1:30"),
        ("days", "10:60"),
        ("days", "10:3"),
        ("days", "ab:cd"),
        ("days", "10:30:60"),
        ("days", "30:00"),
        ("days", "24:00"),
        ("days", "29:00"),
        ("days", "10"),
        ("days", ""),
        ("days", ":30"),
        ("hours", "10:60"),
        ("hours", "1:20"),
        ("hours", ":5"),
        ("hours", "10:30:00"),
        ("hours", "abc"),
        ("minutes", "10:20"),
        ("minutes", "20"),
        ("minutes", ":60"),
        ("minutes", ":5"),
    ],
)
def test_at_invalid_format_raises(sched, unit, time_str):
    job = getattr(sched.every(), unit)
    with pytest.raises(ScheduleValueError):
        job.at(time_str)


def test_at_invalid_format_for_weekday_raises(sched):
    with pytest.raises(ScheduleValueError):
        sched.every().monday.at("25:00")
    with pytest.raises(ScheduleValueError):
        sched.every().monday.at(":30")


@pytest.mark.parametrize("unit", ["seconds", "weeks"])
def test_at_invalid_unit_raises(sched, unit):
    job = getattr(sched.every(), unit)
    with pytest.raises(ScheduleValueError):
        job.at("10:00")


def test_at_without_unit_raises(sched):
    with pytest.raises(ScheduleValueError):
        sched.every().at("10:00")


def test_at_non_string_raises_type_error(sched):
    with pytest.raises(TypeError):
        sched.every().day.at(1030)


# --------------------------------------------------------------------------
# timezone support (requires pytz)
# --------------------------------------------------------------------------


def test_at_invalid_timezone_type_raises(sched):
    pytest.importorskip("pytz")
    with pytest.raises(ScheduleValueError):
        sched.every().day.at("10:00", tz=123)


def test_at_unknown_timezone_name_raises(sched):
    pytz = pytest.importorskip("pytz")
    with pytest.raises(pytz.UnknownTimeZoneError):
        sched.every().day.at("10:00", tz="Not/AZone")


def test_at_timezone_utc_string(sched):
    pytz = pytest.importorskip("pytz")
    job = sched.every().day.at("10:00", tz="UTC")
    assert job.at_time_zone == pytz.timezone("UTC")
    job.do(noop)
    assert job.next_run.tzinfo is None  # backwards compatible naive timestamp
    now = datetime.datetime.now()
    assert now < job.next_run <= now + datetime.timedelta(hours=25)
    in_utc = job.next_run.astimezone(pytz.utc)
    assert (in_utc.hour, in_utc.minute, in_utc.second) == (10, 0, 0)


def test_at_timezone_object(sched):
    pytz = pytest.importorskip("pytz")
    tz = pytz.timezone("Europe/Amsterdam")
    job = sched.every().day.at("10:00", tz=tz)
    assert job.at_time_zone is tz
    job.do(noop)
    assert job.next_run.tzinfo is None
    now = datetime.datetime.now()
    assert now < job.next_run <= now + datetime.timedelta(hours=26)
    local = job.next_run.astimezone(tz)
    assert (local.hour, local.minute, local.second) == (10, 0, 0)


# --------------------------------------------------------------------------
# until()
# --------------------------------------------------------------------------


def test_until_datetime(sched, clock):
    target = dt(2020, 1, 16, 12, 0, 0)
    job = sched.every().day
    assert job.until(target) is job
    assert job.cancel_after == target


def test_until_timedelta(sched, clock):
    job = sched.every().day.until(datetime.timedelta(hours=2))
    assert job.cancel_after == dt(2020, 1, 15, 12, 30, 15)


def test_until_time_uses_today(sched, clock):
    job = sched.every().day.until(datetime.time(23, 0))
    assert job.cancel_after == dt(2020, 1, 15, 23, 0, 0)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("2020-01-16 12:30:45", dt(2020, 1, 16, 12, 30, 45)),
        ("2020-01-16 12:30", dt(2020, 1, 16, 12, 30, 0)),
        ("2020-01-16", dt(2020, 1, 16, 0, 0, 0)),
        ("23:00:00", dt(2020, 1, 15, 23, 0, 0)),
        ("23:00", dt(2020, 1, 15, 23, 0, 0)),
    ],
)
def test_until_string_formats(sched, clock, text, expected):
    job = sched.every().day.until(text)
    assert job.cancel_after == expected


@pytest.mark.parametrize("text", ["foo", "", "25:00", "2020/01/16", "12"])
def test_until_invalid_string_raises(sched, clock, text):
    with pytest.raises(ScheduleValueError):
        sched.every().day.until(text)


def test_until_invalid_type_raises(sched, clock):
    with pytest.raises(TypeError):
        sched.every().day.until(123)


@pytest.mark.parametrize(
    "value",
    [
        dt(2020, 1, 14, 0, 0, 0),
        datetime.timedelta(seconds=-5),
        datetime.time(9, 0),
        "2020-01-14",
        "09:00",
    ],
)
def test_until_in_past_raises(sched, clock, value):
    with pytest.raises(ScheduleValueError):
        sched.every().day.until(value)


def test_until_now_exactly_is_allowed(sched, clock):
    job = sched.every().day.until(clock.now)
    assert job.cancel_after == clock.now


def test_job_cancelled_when_next_run_after_deadline(sched, clock):
    func = Counter()
    sched.every(10).seconds.until(datetime.timedelta(seconds=25)).do(func)
    # deadline 10:30:40; first run at :25
    clock.advance(seconds=10)
    sched.run_pending()
    assert func.calls == 1
    assert len(sched.jobs) == 1  # next run :35 is before the deadline
    clock.advance(seconds=10)
    sched.run_pending()
    assert func.calls == 2
    assert sched.jobs == []  # next run :45 is after the deadline


def test_job_not_run_when_already_overdue(sched, clock):
    func = Counter()
    sched.every(10).seconds.until(datetime.timedelta(seconds=25)).do(func)
    clock.advance(minutes=1)
    sched.run_pending()
    assert func.calls == 0
    assert sched.jobs == []


def test_job_runs_at_exact_deadline(sched, clock):
    func = Counter()
    sched.every(10).seconds.until(datetime.timedelta(seconds=10)).do(func)
    clock.advance(seconds=10)
    sched.run_pending()
    assert func.calls == 1
    assert sched.jobs == []


def test_run_returns_cancel_job_when_overdue(sched, clock):
    func = Counter(ret="value")
    job = sched.every(10).seconds.until(datetime.timedelta(seconds=5)).do(func)
    clock.advance(seconds=6)
    assert job.run() is CancelJob
    assert func.calls == 0


def test_cancel_job_takes_priority_over_return_value(sched, clock):
    func = Counter(ret="value")
    job = sched.every(10).seconds.until(datetime.timedelta(seconds=15)).do(func)
    clock.advance(seconds=10)
    assert job.run() is CancelJob
    assert func.calls == 1


# --------------------------------------------------------------------------
# do()
# --------------------------------------------------------------------------


def test_do_registers_job_and_returns_it(sched, clock):
    job = sched.every().second
    assert job.do(noop) is job
    assert sched.jobs == [job]


def test_do_without_scheduler_raises(clock):
    job = Job(1).seconds
    with pytest.raises(ScheduleError):
        job.do(noop)


def test_do_passes_args_and_kwargs(sched, clock):
    got = []

    def func(a, b, c=None):
        got.append((a, b, c))
        return "done"

    job = sched.every().second.do(func, 1, 2, c=3)
    assert job.job_func.__name__ == "func"
    clock.advance(seconds=2)
    assert job.run() == "done"
    assert got == [(1, 2, 3)]


def test_do_accepts_callable_object_without_name(sched, clock):
    counter = Counter()
    job = sched.every().second.do(counter)
    clock.advance(seconds=2)
    job.run()
    assert counter.calls == 1


# --------------------------------------------------------------------------
# run / run_pending / should_run
# --------------------------------------------------------------------------


def test_should_run_requires_next_run():
    job = Job(1)
    with pytest.raises(AssertionError):
        job.should_run


def test_should_run_boundaries(sched, clock):
    job = sched.every(10).seconds.do(noop)
    assert job.should_run is False
    clock.advance(seconds=9)
    assert job.should_run is False
    clock.advance(seconds=1)
    assert job.should_run is True  # now == next_run counts
    clock.advance(seconds=1)
    assert job.should_run is True


def test_run_pending_runs_only_due_jobs(sched, clock):
    f1, f2 = Counter(), Counter()
    sched.every(5).seconds.do(f1)
    sched.every(30).seconds.do(f2)
    sched.run_pending()
    assert (f1.calls, f2.calls) == (0, 0)
    clock.advance(seconds=5)
    sched.run_pending()
    assert (f1.calls, f2.calls) == (1, 0)
    sched.run_pending()  # rescheduled, not due again
    assert (f1.calls, f2.calls) == (1, 0)
    clock.advance(seconds=25)
    sched.run_pending()
    assert (f1.calls, f2.calls) == (2, 1)


def test_run_pending_runs_in_next_run_order(sched, clock):
    order = []
    sched.every(10).seconds.do(lambda: order.append("ten"))
    sched.every(5).seconds.do(lambda: order.append("five"))
    sched.every(7).seconds.do(lambda: order.append("seven"))
    clock.advance(seconds=20)
    sched.run_pending()
    assert order == ["five", "seven", "ten"]


def test_run_pending_does_not_run_missed_jobs(sched, clock):
    func = Counter()
    job = sched.every(5).seconds.do(func)
    clock.advance(minutes=10)
    sched.run_pending()
    assert func.calls == 1
    assert job.last_run == clock.now
    assert job.next_run == clock.now + datetime.timedelta(seconds=5)


def test_run_updates_last_run_and_returns_value(sched, clock):
    func = Counter(ret=42)
    job = sched.every(10).seconds.do(func)
    assert job.last_run is None
    clock.advance(seconds=10)
    assert job.run() == 42
    assert job.last_run == clock.now
    assert job.next_run == clock.now + datetime.timedelta(seconds=10)


def test_run_pending_cancel_job_class(sched, clock):
    sched.every().second.do(lambda: CancelJob)
    assert len(sched.jobs) == 1
    clock.advance(seconds=2)
    sched.run_pending()
    assert sched.jobs == []


def test_run_pending_cancel_job_instance(sched, clock):
    sched.every().second.do(lambda: CancelJob())
    clock.advance(seconds=2)
    sched.run_pending()
    assert sched.jobs == []


def test_cancel_job_only_removes_that_job(sched, clock):
    keep = Counter()
    sched.every().second.do(keep)
    sched.every().second.do(lambda: CancelJob)
    clock.advance(seconds=2)
    sched.run_pending()
    assert len(sched.jobs) == 1
    assert sched.jobs[0].job_func.func is keep


def test_other_return_values_do_not_cancel(sched, clock):
    sched.every().second.do(lambda: 0)
    sched.every().second.do(lambda: None)
    sched.every().second.do(lambda: False)
    clock.advance(seconds=2)
    sched.run_pending()
    assert len(sched.jobs) == 3


def test_job_exception_propagates_and_job_stays(sched, clock):
    def boom():
        raise RuntimeError("boom")

    job = sched.every().second.do(boom)
    clock.advance(seconds=2)
    with pytest.raises(RuntimeError):
        sched.run_pending()
    assert sched.jobs == [job]
    assert job.last_run is None


def test_job_ordering(sched, clock):
    a = sched.every(5).seconds.do(noop)
    b = sched.every(10).seconds.do(noop)
    assert a < b
    assert not (b < a)
    assert min([b, a]) is a


# --------------------------------------------------------------------------
# run_all
# --------------------------------------------------------------------------


def test_run_all_runs_every_job_regardless(sched, clock):
    f1, f2 = Counter(), Counter()
    sched.every(1).hours.do(f1)
    sched.every(1).days.do(f2)
    sched.run_all()
    assert (f1.calls, f2.calls) == (1, 1)
    assert len(sched.jobs) == 2


def test_run_all_delay_between_jobs(sched, clock, monkeypatch):
    sleeps = []
    monkeypatch.setattr(
        schedule, "time", types.SimpleNamespace(sleep=sleeps.append)
    )
    order = []
    sched.every().hour.do(lambda: order.append(1))
    sched.every().hour.do(lambda: order.append(2))
    sched.every().hour.do(lambda: order.append(3))
    sched.run_all(delay_seconds=7)
    assert order == [1, 2, 3]
    assert sleeps == [7, 7, 7]


def test_run_all_with_self_cancelling_jobs(sched, clock):
    f = Counter()
    sched.every().hour.do(lambda: CancelJob)
    sched.every().hour.do(f)
    sched.every().hour.do(lambda: CancelJob)
    sched.run_all()
    assert f.calls == 1  # removing jobs mid-iteration must not skip any
    assert len(sched.jobs) == 1


# --------------------------------------------------------------------------
# tags, get_jobs, clear, cancel_job
# --------------------------------------------------------------------------


def test_tag_returns_job_and_dedups(sched):
    job = sched.every().second
    assert job.tag("a", "b", "a") is job
    assert job.tags == {"a", "b"}
    job.tag("c")
    assert job.tags == {"a", "b", "c"}


def test_tag_accepts_various_hashables(sched):
    job = sched.every().second.tag(1, (1, 2), "x", None)
    assert job.tags == {1, (1, 2), "x", None}


def test_tag_unhashable_raises(sched):
    job = sched.every().second
    with pytest.raises(TypeError):
        job.tag("ok", [1, 2])
    with pytest.raises(TypeError):
        job.tag({"a": 1})


def test_get_jobs_all_and_by_tag(sched, clock):
    j1 = sched.every().second.tag("a").do(noop)
    j2 = sched.every().second.tag("b", "a").do(noop)
    j3 = sched.every().second.do(noop)
    assert sched.get_jobs() == [j1, j2, j3]
    assert sched.get_jobs("a") == [j1, j2]
    assert sched.get_jobs("b") == [j2]
    assert sched.get_jobs("zzz") == []


def test_get_jobs_returns_copy(sched, clock):
    sched.every().second.do(noop)
    jobs = sched.get_jobs()
    jobs.clear()
    assert len(sched.jobs) == 1


def test_clear_all(sched, clock):
    sched.every().second.do(noop)
    sched.every().second.tag("x").do(noop)
    sched.clear()
    assert sched.jobs == []


def test_clear_by_tag(sched, clock):
    j1 = sched.every().second.tag("a").do(noop)
    j2 = sched.every().second.tag("b").do(noop)
    j3 = sched.every().second.tag("a", "b").do(noop)
    j4 = sched.every().second.do(noop)
    sched.clear("a")
    assert sched.jobs == [j2, j4]
    assert j1 not in sched.jobs and j3 not in sched.jobs


def test_clear_unknown_tag_keeps_jobs(sched, clock):
    sched.every().second.do(noop)
    sched.clear("nope")
    assert len(sched.jobs) == 1


def test_clear_keeps_list_identity(sched, clock):
    jobs_ref = sched.jobs
    sched.every().second.do(noop)
    sched.every().second.tag("t").do(noop)
    sched.clear("t")
    assert sched.jobs is jobs_ref
    sched.clear()
    assert sched.jobs is jobs_ref


def test_cancel_job(sched, clock):
    j1 = sched.every().second.do(noop)
    j2 = sched.every().second.do(noop)
    sched.cancel_job(j1)
    assert sched.jobs == [j2]


def test_cancel_job_not_scheduled_is_silent(sched, clock):
    j1 = sched.every().second.do(noop)
    sched.cancel_job(j1)
    sched.cancel_job(j1)  # twice
    sched.cancel_job(Job(1))  # never scheduled
    assert sched.jobs == []


# --------------------------------------------------------------------------
# next_run / idle_seconds
# --------------------------------------------------------------------------


def test_next_run_none_when_empty(sched):
    assert sched.get_next_run() is None
    assert sched.next_run is None
    assert sched.idle_seconds is None


def test_next_run_is_minimum(sched, clock):
    sched.every(30).seconds.do(noop)
    sched.every(10).seconds.do(noop)
    sched.every(20).seconds.do(noop)
    expected = clock.now + datetime.timedelta(seconds=10)
    assert sched.next_run == expected
    assert sched.get_next_run() == expected


def test_next_run_with_tag(sched, clock):
    sched.every(5).seconds.do(noop)
    sched.every(60).seconds.tag("slow").do(noop)
    assert sched.get_next_run("slow") == clock.now + datetime.timedelta(seconds=60)
    assert sched.get_next_run("missing") is None


def test_idle_seconds(sched, clock):
    sched.every(10).seconds.do(noop)
    assert sched.idle_seconds == 10.0
    clock.advance(seconds=4)
    assert sched.idle_seconds == 6.0
    clock.advance(seconds=10)
    assert sched.idle_seconds == -4.0


# --------------------------------------------------------------------------
# __str__ / __repr__
# --------------------------------------------------------------------------


def test_str_before_do(sched):
    assert str(sched.every().second) == (
        "Job(interval=1, unit=seconds, do=None, args=(), kwargs={})"
    )


def test_str_after_do(sched, clock):
    def my_job():
        pass

    job = sched.every(2).minutes.do(my_job, 1, k=2)
    assert str(job) == (
        "Job(interval=2, unit=minutes, do=my_job, args=(1,), kwargs={'k': 2})"
    )


def test_repr_before_do(sched):
    assert repr(sched.every().second) == (
        "Every 1 second do [None] (last run: [never], next run: [never])"
    )


def test_repr_plural_and_latest(sched):
    assert repr(sched.every(5).to(10).seconds) == (
        "Every 5 to 10 seconds do [None] (last run: [never], next run: [never])"
    )
    assert repr(sched.every(2).hours) == (
        "Every 2 hours do [None] (last run: [never], next run: [never])"
    )


def test_repr_with_args(sched, clock):
    def my_job(*a, **k):
        pass

    job = sched.every(2).minutes.do(my_job, "a", 3, k="v")
    assert repr(job) == (
        "Every 2 minutes do my_job('a', 3, k='v') "
        "(last run: [never], next run: 2020-01-15 10:32:15)"
    )


def test_repr_with_at_time(sched, clock):
    def job():
        pass

    j = sched.every().day.at("10:30").do(job)
    assert repr(j) == (
        "Every 1 day at 10:30:00 do job() "
        "(last run: [never], next run: 2020-01-16 10:30:00)"
    )
    j2 = sched.every(2).days.at("08:00").do(job)
    assert repr(j2).startswith("Every 2 days at 08:00:00 do job()")


def test_repr_after_run_shows_last_run(sched, clock):
    def job():
        pass

    j = sched.every(10).seconds.do(job)
    clock.advance(seconds=10)
    j.run()
    assert repr(j) == (
        "Every 10 seconds do job() "
        "(last run: 2020-01-15 10:30:25, next run: 2020-01-15 10:30:35)"
    )


# --------------------------------------------------------------------------
# module-level API (default scheduler)
# --------------------------------------------------------------------------


def test_default_jobs_alias():
    assert schedule.jobs is schedule.default_scheduler.jobs
    schedule.every().second.do(noop)
    assert len(schedule.jobs) == 1
    schedule.clear()
    assert schedule.jobs is schedule.default_scheduler.jobs
    assert schedule.jobs == []


def test_module_every_uses_default_scheduler():
    job = schedule.every(3).seconds.do(noop)
    assert job.scheduler is schedule.default_scheduler
    assert schedule.default_scheduler.jobs == [job]
    assert schedule.every().interval == 1


def test_module_get_jobs_and_clear_by_tag():
    j1 = schedule.every().second.tag("t").do(noop)
    j2 = schedule.every().second.do(noop)
    assert schedule.get_jobs() == [j1, j2]
    assert schedule.get_jobs("t") == [j1]
    schedule.clear("t")
    assert schedule.get_jobs() == [j2]
    schedule.clear()
    assert schedule.get_jobs() == []


def test_module_cancel_job():
    j1 = schedule.every().second.do(noop)
    j2 = schedule.every().second.do(noop)
    schedule.cancel_job(j1)
    assert schedule.get_jobs() == [j2]


def test_module_run_pending_and_run_all(clock):
    func = Counter()
    schedule.every(10).seconds.do(func)
    schedule.run_pending()
    assert func.calls == 0
    clock.advance(seconds=10)
    schedule.run_pending()
    assert func.calls == 1
    schedule.run_all()
    assert func.calls == 2
    schedule.run_all(delay_seconds=0)
    assert func.calls == 3


def test_module_next_run_and_idle_seconds(clock):
    assert schedule.next_run() is None
    assert schedule.idle_seconds() is None
    schedule.every(10).seconds.tag("a").do(noop)
    schedule.every(20).seconds.tag("b").do(noop)
    assert schedule.next_run() == clock.now + datetime.timedelta(seconds=10)
    assert schedule.next_run("b") == clock.now + datetime.timedelta(seconds=20)
    assert schedule.next_run("zzz") is None
    assert schedule.idle_seconds() == 10.0


def test_repeat_decorator(clock):
    calls = []

    @schedule.repeat(schedule.every(10).seconds)
    def func():
        calls.append("x")
        return "result"

    assert func() == "result"  # decorated function is unchanged
    calls.clear()
    assert len(schedule.jobs) == 1
    clock.advance(seconds=10)
    schedule.run_pending()
    assert calls == ["x"]


def test_repeat_decorator_with_args(clock):
    got = []

    @schedule.repeat(schedule.every().second, "a", 2, key="v")
    def func(a, b, key=None):
        got.append((a, b, key))

    assert len(schedule.jobs) == 1
    clock.advance(seconds=2)
    schedule.run_pending()
    assert got == [("a", 2, "v")]


# --------------------------------------------------------------------------
# real clock sanity (no mocking)
# --------------------------------------------------------------------------


def test_real_clock_next_run_in_bounds(sched):
    before = datetime.datetime.now()
    job = sched.every(10).seconds.do(noop)
    after = datetime.datetime.now()
    assert before + datetime.timedelta(seconds=10) <= job.next_run
    assert job.next_run <= after + datetime.timedelta(seconds=10)
    assert 9 < sched.idle_seconds <= 10
    sched.run_pending()  # not due yet
    assert job.last_run is None


def test_real_clock_run_pending_runs_due_job(sched):
    func = Counter()
    job = sched.every().second.do(func)
    job.next_run = datetime.datetime.now() - datetime.timedelta(seconds=1)
    sched.run_pending()
    assert func.calls == 1
    assert job.last_run is not None
    assert job.next_run > datetime.datetime.now()


# --- mutation loop round 1, batch 1 ---
import datetime as _real_dt
import types as _types

import pytest


def _tz_now_patch(monkeypatch, utc_now):
    """Patch schedule's datetime so now(tz) is the given aware-UTC instant seen in tz."""

    class MockDatetime(_real_dt.datetime, metaclass=_Meta):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return utc_now.replace(tzinfo=None)
            return utc_now.astimezone(tz)

    fake = _types.SimpleNamespace(
        datetime=MockDatetime,
        timedelta=_real_dt.timedelta,
        time=_real_dt.time,
        timezone=_real_dt.timezone,
        date=_real_dt.date,
    )
    monkeypatch.setattr(schedule, "datetime", fake)


def test_r1b1_kill_job_lt_equal_next_run_is_not_less(sched, clock):
    j1 = sched.every(5).seconds.do(noop)
    j2 = sched.every(5).seconds.do(noop)
    assert j1.next_run == j2.next_run
    assert (j1 < j2) is False
    assert (j2 < j1) is False
    j3 = sched.every(50).seconds.do(noop)
    assert (j1 < j3) is True
    assert (j3 < j1) is False


def test_r1b1_kill_at_start_day_hours_hour_zero(sched):
    job = sched.every().monday.hours.at("10:30")
    assert job.at_time == _real_dt.time(0, 10, 30)


def test_r1b1_kill_run_all_default_delay_is_zero(monkeypatch):
    sleeps = []
    monkeypatch.setattr(schedule.time, "sleep", lambda s: sleeps.append(s))
    c = Counter()
    schedule.every().second.do(c)
    schedule.run_all()
    assert c.calls == 1
    assert sleeps == [0]


# --- mutation loop round 2, batch 1 ---
import types as _types

from schedule import Job as _Job


def _pytz():
    return pytest.importorskip("pytz")


def _dst_job():
    pytz = _pytz()
    ams = pytz.timezone("Europe/Amsterdam")
    job = _Job(1)
    job.at_time_zone = ams
    return ams, job


