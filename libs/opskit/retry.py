"""Retry with exponential backoff and jitter.

The policy is a plain value object and the retry loop takes its clock and its
randomness as arguments, so behaviour is exact under test and no test ever
sleeps.
"""

import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import anyio

type Sleep = Callable[[float], Awaitable[None]]
type RetryListener = Callable[[int, Exception, float], None]


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """How often and how patiently to retry.

    Attributes:
        max_attempts: Total number of tries, including the first one.
        base_delay_seconds: Delay before the second try.
        max_delay_seconds: Upper bound for any single delay.
        jitter_ratio: Fraction of the delay that is randomised, so that many
            clients failing together do not retry in step.
    """

    max_attempts: int = 3
    base_delay_seconds: float = 0.2
    max_delay_seconds: float = 2.0
    jitter_ratio: float = 0.2

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.base_delay_seconds < 0 or self.max_delay_seconds < 0:
            raise ValueError("delays must not be negative")
        if not 0 <= self.jitter_ratio <= 1:
            raise ValueError("jitter_ratio must be between 0 and 1")

    def delay_after(self, failed_attempts: int, random_value: float) -> float:
        """Return the wait before the next try.

        Args:
            failed_attempts: How many tries have failed so far, starting at 1.
            random_value: A number in ``[0, 1)`` that positions the delay
                inside its jitter band.
        """
        exponential = self.base_delay_seconds * (2 ** (failed_attempts - 1))
        capped = min(exponential, self.max_delay_seconds)
        spread = capped * self.jitter_ratio
        return max(0.0, capped - spread + (2 * spread * random_value))


class Retryer:
    """Run an operation until it succeeds, stops being retryable, or runs out.

    ``attempts`` holds the number of tries made by the most recent ``run``,
    whether it returned or raised. Callers report it as the retry count.
    """

    def __init__(
        self,
        policy: RetryPolicy,
        is_retryable: Callable[[Exception], bool],
        *,
        on_retry: RetryListener | None = None,
        sleep: Sleep = anyio.sleep,
        random_source: Callable[[], float] = random.random,
    ) -> None:
        self._policy = policy
        self._is_retryable = is_retryable
        self._on_retry = on_retry
        self._sleep = sleep
        self._random_source = random_source
        self.attempts = 0

    async def run[T](self, operation: Callable[[], Awaitable[T]]) -> T:
        """Call ``operation`` and return its result, retrying as the policy allows.

        Raises:
            Exception: The last error raised by ``operation`` once it is not
                retryable or the attempts are used up.
        """
        self.attempts = 0
        while True:
            self.attempts += 1
            try:
                return await operation()
            except Exception as error:
                out_of_attempts = self.attempts >= self._policy.max_attempts
                if out_of_attempts or not self._is_retryable(error):
                    raise
                delay = self._policy.delay_after(self.attempts, self._random_source())
                if self._on_retry is not None:
                    self._on_retry(self.attempts, error, delay)
                await self._sleep(delay)
