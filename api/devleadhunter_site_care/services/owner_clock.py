"""An instant the database stores, said the way the owner reads it on a screen: on the clock of Paris, in words."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo

from services.french_date_formatter import FrenchDateFormatter

from devleadhunter_site_care.services.night_hours import NightHours
from devleadhunter_site_care.services.site_points import FrenchDates


class OwnerClock:
    """Writes the days and the hours of the lists, the sheet and the proof's caption."""

    TIME_ZONE: ClassVar[ZoneInfo] = ZoneInfo("Europe/Paris")
    _DAYS_NAMED_BY_THEIR_WEEKDAY: ClassVar[int] = 6

    @classmethod
    def local(cls, moment: datetime) -> datetime:
        """
        An instant on the owner's clock.

        Args:
            moment: The instant (naive UTC).

        Returns:
            The same instant in Paris time.
        """
        return moment.replace(tzinfo=UTC).astimezone(cls.TIME_ZONE)

    @classmethod
    def hour(cls, moment: datetime) -> str:
        """
        The hour of an instant.

        Args:
            moment: The instant (naive UTC).

        Returns:
            « 9 h » or « 12 h 49 ».
        """
        local_moment: datetime = cls.local(moment)
        return f"{local_moment.hour} h {local_moment.minute:02d}" if local_moment.minute else f"{local_moment.hour} h"

    @classmethod
    def found_day(cls, moment: datetime, now: datetime) -> str:
        """
        The day a site was found, as the title of its group in a list.

        Args:
            moment: When it was found (naive UTC).
            now: The current instant (naive UTC).

        Returns:
            « Cette nuit », « Aujourd’hui », or the day in full (« Dimanche 6 décembre »).
        """
        if NightHours.is_of_latest_night(moment, now):
            return "Cette nuit"
        found_on: date = cls.local(moment).date()
        today: date = cls.local(now).date()
        if found_on == today:
            return "Aujourd’hui"
        return cls.capitalized(cls._full_day(found_on, today))

    @classmethod
    def past_moment(cls, moment: datetime, now: datetime) -> str:
        """
        When something happened, as a line says it after its verb.

        Args:
            moment: When it happened (naive UTC).
            now: The current instant (naive UTC).

        Returns:
            « cette nuit à 2 h 14 », « aujourd’hui à 9 h », « hier à 12 h 49 », « samedi à 9 h », then
            « le 28 novembre » once the weekday alone would not tell the day.
        """
        hour: str = cls.hour(moment)
        if NightHours.is_of_latest_night(moment, now):
            return f"cette nuit à {hour}"
        happened_on: date = cls.local(moment).date()
        today: date = cls.local(now).date()
        days_ago: int = (today - happened_on).days
        if days_ago <= 0:
            return f"aujourd’hui à {hour}"
        if days_ago == 1:
            return f"hier à {hour}"
        if days_ago <= cls._DAYS_NAMED_BY_THEIR_WEEKDAY:
            return f"{FrenchDateFormatter.WEEKDAYS[happened_on.weekday()]} à {hour}"
        return f"le {cls._day_month(happened_on, today)}"

    @classmethod
    def a_week_ago(cls, now: datetime) -> datetime:
        """
        Where « la semaine » begins for the owner: the same weekday as today, a week before.

        Args:
            now: The current instant (naive UTC).

        Returns:
            Midnight in Paris seven days before today (naive UTC).
        """
        first_day: date = cls.local(now).date() - timedelta(days=7)
        return datetime.combine(first_day, time.min, tzinfo=cls.TIME_ZONE).astimezone(UTC).replace(tzinfo=None)

    @classmethod
    def weekday(cls, moment: datetime) -> str:
        """
        The weekday of an instant.

        Args:
            moment: The instant (naive UTC).

        Returns:
            « lundi », « mardi »…
        """
        return FrenchDateFormatter.WEEKDAYS[cls.local(moment).weekday()]

    @staticmethod
    def capitalized(label: str) -> str:
        """A label with its first letter in upper case, the rest untouched."""
        return label[:1].upper() + label[1:]

    @classmethod
    def _full_day(cls, day: date, today: date) -> str:
        """« dimanche 6 décembre », with the year when it is not this one."""
        return f"{FrenchDateFormatter.WEEKDAYS[day.weekday()]} {cls._day_month(day, today)}"

    @staticmethod
    def _day_month(day: date, today: date) -> str:
        """« 6 décembre », « 1er décembre », with the year when it is not this one."""
        if day.year != today.year:
            return FrenchDates.full(day)
        return FrenchDates.day(day)
