"""Week 11 (start): stop one customer from using too much.

Two different limits, for two different problems:
  - RateLimiter: how FAST (so a script cannot hammer the agent)
  - Budget:      how MUCH, in dollars per day (so one customer cannot run up the bill)

Both live in memory. That is fine for one copy of the service and it is NOT enough for a real
deployment: see the README.
"""

import time
from collections import deque
from dataclasses import dataclass
from datetime import date

from config import ConfigError
from usage import Meter


class RateLimiter:
    """At most max_requests per window_seconds for each key (a sliding window)."""

    def __init__(self, max_requests: int, window_seconds: float = 60.0, clock=time.monotonic):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.clock = clock
        self.seen: dict[str, deque] = {}

    def check(self, key: str) -> float:
        """Try to use one request. Returns 0.0 if it is allowed (and counts it),
        or the number of seconds to wait if it is not (and does not count it)."""
        # TODO 3: self.seen[key] is a deque of the times of this key's recent requests.
        #   1. now = self.clock()
        #   2. forget times that are window_seconds old or older (the oldest are on the left)
        #   3. if there are already max_requests left, return how long until the oldest one
        #      leaves the window: oldest + window_seconds - now. Do NOT count this request.
        #   4. otherwise remember now, and return 0.0
        now = self.clock()
        times = self.seen.setdefault(key, deque())
        while times and now - times[0] >= self.window_seconds:
            times.popleft()
        if len(times) >= self.max_requests:
            return times[0] + self.window_seconds - now
        times.append(now)
        return 0.0


class Budget:
    """A daily spending cap in dollars for each key. The count starts again each day."""

    def __init__(self, daily_limit_usd: float, today=lambda: date.today().isoformat()):
        self.daily_limit_usd = daily_limit_usd
        self.today = today
        self.spent_by_day: dict[tuple[str, str], float] = {}

    def spent(self, key: str) -> float:
        """Provided: what this key has spent today."""
        return self.spent_by_day.get((key, self.today()), 0.0)

    def allowed(self, key: str) -> bool:
        """Can this customer make another call today? (The call that crosses the line still runs.)

        TODO 4: True while what they spent today is below daily_limit_usd.
        """
        return self.spent(key) < self.daily_limit_usd

    def record(self, key: str, cost_usd: float) -> None:
        slot = (key, self.today())
        self.spent_by_day[slot] = self.spent_by_day.get(slot, 0.0) + cost_usd


@dataclass
class State:
    limiter: RateLimiter
    budget: Budget
    meter: Meter


def _positive_number(env, name: str, default: str, cast):
    raw = env.get(name) or default
    try:
        value = cast(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number, not {raw!r}")
    if value <= 0:
        raise ConfigError(f"{name} must be more than zero")
    return value


def make_state(env) -> State:
    """Build the limits from settings. RATE_LIMIT_PER_MINUTE (default 20), DAILY_BUDGET_USD (default 1.00)."""
    per_minute = _positive_number(env, "RATE_LIMIT_PER_MINUTE", "20", int)
    daily = _positive_number(env, "DAILY_BUDGET_USD", "1.00", float)
    return State(RateLimiter(per_minute), Budget(daily), Meter())
