"""DataUpdateCoordinator for the everHome EcoTracker integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EcoTrackerApiClient, EcoTrackerConnectionError
from .const import (
    AGE_FIELD,
    AGE_KI,
    AGE_KP,
    AGE_MAX_CORRECTION_FRACTION,
    DOMAIN,
    MAX_PLAUSIBLE_AGE,
    MIN_EFFECTIVE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


class EcoTrackerDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the EcoTracker and shares the result with all sensor entities.

    Using a single coordinator means the device is queried only once per update
    interval, regardless of how many sensor entities are created from the data.

    On top of the fixed polling interval, the coordinator runs a small, bounded
    feedback loop that nudges *when* (within the interval) the next poll fires so
    that the values we read are roughly ``target_age_ms`` milliseconds old. The
    device reports the age of each reading in its ``agePower`` field; by shifting
    the poll phase a little each cycle we lock onto fresh readings without ever
    polling more than once per cycle.

    The loop is deliberately conservative: every adjustment is clamped, a missing
    or out-of-range age simply disables the correction for that cycle, and any
    unexpected error falls back to the plain fixed interval. It can therefore
    never spiral, never hammer the device, and never stall waiting on the target.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        client: EcoTrackerApiClient,
        update_interval: timedelta,
        target_age_ms: int,
    ) -> None:
        """Initialize the coordinator.

        Args:
            hass: Home Assistant instance.
            client: The EcoTracker API client.
            update_interval: The configured (base) polling interval.
            target_age_ms: Desired age, in milliseconds, of the values we read.
        """
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=update_interval,
        )
        self.client = client
        # The configured interval is the anchor we always nudge *around*; the
        # live ``self.update_interval`` may differ by at most the clamped nudge.
        self._base_interval = update_interval
        self._target_age_ms = target_age_ms
        # Integral accumulator (ms) for the PI controller. Bounded by anti-windup.
        self._age_integral_ms = 0.0

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the latest data from the device."""
        try:
            data = await self.client.async_get_data()
        except EcoTrackerConnectionError as err:
            # UpdateFailed marks all entities unavailable and lets the
            # coordinator retry automatically on the next interval.
            raise UpdateFailed(str(err)) from err

        # Freshness correction must never break data delivery: on any problem we
        # quietly revert to the plain fixed interval and return the data as-is.
        try:
            self._adjust_interval_for_age(data)
        except Exception:  # noqa: BLE001 - correction is best-effort only
            _LOGGER.debug("agePower correction failed; using base interval", exc_info=True)
            self.update_interval = self._base_interval

        return data

    def _adjust_interval_for_age(self, data: dict[str, Any]) -> None:
        """Nudge the next poll's timing to aim for ``target_age_ms`` old values.

        A small PI controller shifts the next poll's phase: the proportional term
        reacts to the current error while the integral term cancels the residual
        drift that exists when the device's refresh period does not evenly divide
        the poll interval. The combined nudge (and the integral itself) is clamped
        to a fraction of the interval, so the effective interval always stays
        within ``base ± max_nudge`` — it can neither spiral nor stall. The base
        interval itself never changes, so the average cadence stays put.

        When the device cannot be tracked to the target (e.g. it refreshes more
        slowly than we poll) the loop simply settles at its bounds and keeps
        polling normally instead of waiting indefinitely.
        """
        age = data.get(AGE_FIELD)

        # Firmware without the field, or a non-numeric / implausible value: fall
        # back to plain fixed-interval polling and skip the correction. ``bool``
        # is excluded explicitly since it is a subclass of ``int``.
        if (
            isinstance(age, bool)
            or not isinstance(age, (int, float))
            or not 0 <= age <= MAX_PLAUSIBLE_AGE
        ):
            if self.update_interval != self._base_interval:
                self.update_interval = self._base_interval
            return

        base_ms = self._base_interval.total_seconds() * 1000.0
        max_nudge = base_ms * AGE_MAX_CORRECTION_FRACTION

        # Positive error means the reading was too old, so we want to shift the
        # phase earlier (a negative interval nudge), and vice versa.
        error = self._target_age_ms - age

        # Integrate with anti-windup: clamping the accumulator to the same bound
        # as the nudge is what stops the loop from winding up / spiralling when
        # the target simply cannot be reached.
        self._age_integral_ms = max(
            -max_nudge, min(max_nudge, self._age_integral_ms + error * AGE_KI)
        )

        nudge = error * AGE_KP + self._age_integral_ms
        nudge = max(-max_nudge, min(max_nudge, nudge))

        next_ms = base_ms + nudge
        # Keep the effective interval bounded: never below the hard floor (don't
        # hammer the device) and never beyond base + max_nudge (don't stall).
        floor_ms = max(MIN_EFFECTIVE_INTERVAL * 1000.0, base_ms - max_nudge)
        next_ms = max(floor_ms, min(base_ms + max_nudge, next_ms))

        self.update_interval = timedelta(milliseconds=next_ms)
