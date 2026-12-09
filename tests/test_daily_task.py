import datetime

from daily_task import done_today, run_with_retries


def test_done_today(tmp_path):
    marker = tmp_path / "daily_done.txt"
    today = datetime.date(2027, 1, 5)
    assert not done_today(marker, today)            # no file yet
    marker.write_text("2027-01-04")
    assert not done_today(marker, today)            # yesterday's run
    marker.write_text("2027-01-05\n")
    assert done_today(marker, today)


def test_retries_until_success():
    codes = iter([1, 1, 0])
    waits = []
    result = run_with_retries(lambda: next(codes), attempts=3, wait_seconds=60,
                              sleep=waits.append, report=lambda m: None)
    assert result == 0
    assert waits == [60, 60]


def test_gives_up_after_attempts():
    calls = []

    def fail():
        calls.append(1)
        return 2

    result = run_with_retries(fail, attempts=3, wait_seconds=1,
                              sleep=lambda s: None, report=lambda m: None)
    assert result == 2
    assert len(calls) == 3
