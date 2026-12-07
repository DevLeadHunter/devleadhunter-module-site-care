"""The owners' night, in Paris time: when the module searches by itself, and what « cette nuit » means on a screen."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo


class NightHours:
    """Tells the owners' night, in Paris time, from the instants the database stores (naive UTC)."""

    _OWNER_TIME_ZONE: ClassVar[ZoneInfo] = ZoneInfo("Europe/Paris")
    _FIRST_LAUNCH: ClassVar[time] = time(23, 30)
    _LAST_LAUNCH: ClassVar[time] = time(5, 0)
    _DAWN: ClassVar[time] = time(7, 0)

    @classmethod
    def launch_night_of(cls, now: datetime) -> datetime | None:
        """
        The night a search can be launched in at a given instant.

        Args:
            now: The instant (naive UTC).

        Returns:
            The instant that night opened (naive UTC), None outside the hours a search of the night is launched.
        """
        local_time: time = now.replace(tzinfo=UTC).astimezone(cls._OWNER_TIME_ZONE).time()
        if cls._LAST_LAUNCH <= local_time < cls._FIRST_LAUNCH:
            return None
        return cls.latest_opening(now)

    @classmethod
    def latest_opening(cls, now: datetime) -> datetime:
        """
        The instant the latest night opened: 23:30 in Paris, today once that time is past, else yesterday's.

        Args:
            now: The instant (naive UTC).

        Returns:
            The opening of the night the owner calls « cette nuit » at that instant (naive UTC).
        """
        local_now: datetime = now.replace(tzinfo=UTC).astimezone(cls._OWNER_TIME_ZONE)
        opening_day: datetime = local_now if local_now.time() >= cls._FIRST_LAUNCH else local_now - timedelta(days=1)
        local_opening: datetime = datetime.combine(opening_day.date(), cls._FIRST_LAUNCH, tzinfo=cls._OWNER_TIME_ZONE)
        return local_opening.astimezone(UTC).replace(tzinfo=None)

    @classmethod
    def is_night(cls, now: datetime) -> bool:
        """
        Whether an instant falls in the night, when the background work runs without anyone waiting for the server.

        Args:
            now: The instant (naive UTC).

        Returns:
            True from 23:30 to dawn, in Paris time.
        """
        local_time: time = now.replace(tzinfo=UTC).astimezone(cls._OWNER_TIME_ZONE).time()
        return local_time >= cls._FIRST_LAUNCH or local_time < cls._DAWN

    @classmethod
    def is_of_latest_night(cls, moment: datetime, now: datetime) -> bool:
        """
        Whether something happened during the night the owner calls « cette nuit ».

        Args:
            moment: When it happened (naive UTC).
            now: The current instant (naive UTC).

        Returns:
            True from the latest opening of the night to its dawn.
        """
        return moment >= cls.latest_opening(now) and cls.is_night(moment)
