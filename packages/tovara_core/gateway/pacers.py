"""Deterministic pacing primitives for Shopify cost floor and Meta rate limits."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, cast

from tovara_core.clock import Clock, UtcClock

SleepFn = Callable[[float], Awaitable[None]]

_WINDOW_SECONDS = 3600.0


def _as_mapping(value: object) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return cast(Mapping[str, Any], value)
    return {}


def _as_float(value: object) -> float:
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, int | float):
        return float(value)
    return 0.0


class ShopifyCostPacer:
    """Pause before the next Shopify call when GraphQL cost falls below a floor."""

    def __init__(self, floor_ratio: float = 0.2, *, sleep: SleepFn | None = None) -> None:
        if floor_ratio <= 0:
            raise ValueError("floor_ratio must be positive")
        self._floor_ratio = floor_ratio
        self._sleep: SleepFn = sleep if sleep is not None else asyncio.sleep

    def compute_refill_delay(self, throttle_status: Mapping[str, Any]) -> float:
        """Return seconds needed to restore points up to ``floor_ratio`` of maximum."""
        currently_available = _as_float(throttle_status.get("currentlyAvailable"))
        maximum_available = _as_float(throttle_status.get("maximumAvailable"))
        restore_rate = _as_float(throttle_status.get("restoreRate"))
        if maximum_available <= 0 or restore_rate <= 0:
            return 0.0
        floor = self._floor_ratio * maximum_available
        if currently_available >= floor:
            return 0.0
        return (floor - currently_available) / restore_rate

    async def pause_if_below_floor(self, payload: Mapping[str, Any]) -> float:
        """Inspect a GraphQL response payload, sleep if below floor, return the delay."""
        extensions = _as_mapping(payload.get("extensions"))
        cost = _as_mapping(extensions.get("cost"))
        throttle_status = _as_mapping(cost.get("throttleStatus"))
        delay = self.compute_refill_delay(throttle_status)
        if delay > 0:
            await self._sleep(delay)
        return delay


class MetaReadPacer:
    """Enforce a minimum interval between Meta Graph read requests."""

    def __init__(
        self,
        read_rps: float = 1.8,
        *,
        clock: Clock | None = None,
        sleep: SleepFn | None = None,
    ) -> None:
        if read_rps <= 0:
            raise ValueError("read_rps must be positive")
        self._min_interval = 1.0 / read_rps
        self._clock: Clock = clock if clock is not None else UtcClock()
        self._sleep: SleepFn = sleep if sleep is not None else asyncio.sleep
        self._last_read_at: float | None = None
        self._lock = asyncio.Lock()

    async def wait_for_read(self) -> float:
        """Sleep until the next read is permitted and return the awaited delay."""
        async with self._lock:
            now = self._clock.now_utc().timestamp()
            delay = 0.0
            if self._last_read_at is not None:
                elapsed = now - self._last_read_at
                if elapsed < self._min_interval:
                    delay = self._min_interval - elapsed
                    await self._sleep(delay)
            self._last_read_at = self._clock.now_utc().timestamp()
            return delay


class MetaCommentPacer:
    """Enforce a sliding one-hour cap on outbound Meta comment replies."""

    def __init__(
        self,
        hourly_cap: int = 700,
        *,
        clock: Clock | None = None,
        sleep: SleepFn | None = None,
    ) -> None:
        if hourly_cap <= 0:
            raise ValueError("hourly_cap must be positive")
        self._hourly_cap = hourly_cap
        self._clock: Clock = clock if clock is not None else UtcClock()
        self._sleep: SleepFn = sleep if sleep is not None else asyncio.sleep
        self._recorded: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def wait_for_slot(self) -> float:
        """Wait until a comment slot is free in the sliding window, then record it."""
        async with self._lock:
            total_slept = 0.0
            while True:
                now = self._clock.now_utc().timestamp()
                cutoff = now - _WINDOW_SECONDS
                while self._recorded and self._recorded[0] <= cutoff:
                    self._recorded.popleft()
                if len(self._recorded) < self._hourly_cap:
                    self._recorded.append(now)
                    return total_slept
                oldest = self._recorded[0]
                wait_seconds = oldest + _WINDOW_SECONDS - now
                if wait_seconds <= 0:
                    wait_seconds = 0.0
                await self._sleep(wait_seconds)
                total_slept += wait_seconds
