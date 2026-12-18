"""Tests for the retry policy and loop."""

import pytest

from opskit.retry import Retryer, RetryPolicy


class TransientError(Exception):
    """An error worth retrying."""


class PermanentError(Exception):
    """An error that will not go away."""


def is_transient(error: Exception) -> bool:
    return isinstance(error, TransientError)


class RecordingSleep:
    """Stands in for the clock so that no test waits."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)


class Flaky:
    """Fails a set number of times, then succeeds."""

    def __init__(self, failures: list[Exception]) -> None:
        self._failures = failures
        self.calls = 0

    async def __call__(self) -> str:
        self.calls += 1
        if self._failures:
            raise self._failures.pop(0)
        return "done"


def make_retryer(policy: RetryPolicy, sleep: RecordingSleep) -> Retryer:
    return Retryer(policy, is_transient, sleep=sleep, random_source=lambda: 0.5)


def test_policy_delay_doubles_and_is_capped() -> None:
    policy = RetryPolicy(base_delay_seconds=0.5, max_delay_seconds=1.5, jitter_ratio=0.0)

    assert policy.delay_after(1, 0.0) == 0.5
    assert policy.delay_after(2, 0.0) == 1.0
    assert policy.delay_after(3, 0.0) == 1.5
    assert policy.delay_after(9, 0.0) == 1.5


def test_policy_jitter_stays_inside_its_band() -> None:
    policy = RetryPolicy(base_delay_seconds=1.0, max_delay_seconds=10.0, jitter_ratio=0.2)

    assert policy.delay_after(1, 0.0) == pytest.approx(0.8)
    assert policy.delay_after(1, 0.5) == pytest.approx(1.0)
    assert policy.delay_after(1, 1.0) == pytest.approx(1.2)


@pytest.mark.parametrize(
    "arguments",
    [
        {"max_attempts": 0},
        {"base_delay_seconds": -1.0},
        {"max_delay_seconds": -1.0},
        {"jitter_ratio": 1.5},
    ],
)
def test_policy_rejects_invalid_values(arguments: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must"):
        RetryPolicy(**arguments)  # type: ignore[arg-type]


@pytest.mark.anyio
async def test_success_on_first_try_makes_one_attempt() -> None:
    sleep = RecordingSleep()
    retryer = make_retryer(RetryPolicy(), sleep)

    result = await retryer.run(Flaky([]))

    assert result == "done"
    assert retryer.attempts == 1
    assert sleep.delays == []


@pytest.mark.anyio
async def test_transient_failures_are_retried_until_success() -> None:
    sleep = RecordingSleep()
    retryer = make_retryer(
        RetryPolicy(max_attempts=4, base_delay_seconds=0.1, jitter_ratio=0.0), sleep
    )
    operation = Flaky([TransientError("one"), TransientError("two")])

    result = await retryer.run(operation)

    assert result == "done"
    assert operation.calls == 3
    assert retryer.attempts == 3
    assert sleep.delays == [0.1, 0.2]


@pytest.mark.anyio
async def test_permanent_failure_is_raised_without_retry() -> None:
    sleep = RecordingSleep()
    retryer = make_retryer(RetryPolicy(max_attempts=5), sleep)

    with pytest.raises(PermanentError):
        await retryer.run(Flaky([PermanentError("no")]))

    assert retryer.attempts == 1
    assert sleep.delays == []


@pytest.mark.anyio
async def test_last_error_is_raised_when_attempts_run_out() -> None:
    sleep = RecordingSleep()
    retryer = make_retryer(RetryPolicy(max_attempts=3, jitter_ratio=0.0), sleep)

    with pytest.raises(TransientError, match="third"):
        await retryer.run(
            Flaky([TransientError("first"), TransientError("second"), TransientError("third")])
        )

    assert retryer.attempts == 3
    assert len(sleep.delays) == 2


@pytest.mark.anyio
async def test_listener_is_told_about_each_retry() -> None:
    seen: list[tuple[int, str, float]] = []
    retryer = Retryer(
        RetryPolicy(max_attempts=3, base_delay_seconds=0.1, jitter_ratio=0.0),
        is_transient,
        on_retry=lambda attempt, error, delay: seen.append((attempt, str(error), delay)),
        sleep=RecordingSleep(),
        random_source=lambda: 0.5,
    )

    await retryer.run(Flaky([TransientError("one"), TransientError("two")]))

    assert seen == [(1, "one", 0.1), (2, "two", 0.2)]


@pytest.mark.anyio
async def test_attempt_counter_resets_between_runs() -> None:
    retryer = make_retryer(RetryPolicy(max_attempts=3), RecordingSleep())

    await retryer.run(Flaky([TransientError("one")]))
    await retryer.run(Flaky([]))

    assert retryer.attempts == 1
