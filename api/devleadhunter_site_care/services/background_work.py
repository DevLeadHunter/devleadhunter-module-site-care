"""
The module's background work: the searches first, then the checks grown old, then the towns left unnamed.

It reads thousands of sites, and one odd page can keep a reading busy for seconds: it runs in a process of its own
(:mod:`devleadhunter_site_care.background_process`), never in the API's. What is left to do is all in the database,
so a process started again goes on where the last one stopped.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from enum import IntEnum
from typing import ClassVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.database import SessionLocal

from devleadhunter_site_care.catalog import ACTIVE_SEARCH_STATUSES
from devleadhunter_site_care.models.search import SiteCareSearch
from devleadhunter_site_care.services.map_business_service import map_business_service
from devleadhunter_site_care.services.night_search_service import NightHours
from devleadhunter_site_care.services.open_map import town_locator
from devleadhunter_site_care.services.search_service import search_service
from devleadhunter_site_care.services.watch_service import watch_service

logger = logging.getLogger(__name__)


class WorkOutcome(IntEnum):
    """How a run of the background work ended, which is also the exit code of its process."""

    NOTHING_LEFT = 0
    STOPPED_EARLY = 3
    MADE_NO_PROGRESS = 4


class BackgroundWork:
    """Does the module's background work pass after pass, and tells whether some is waiting."""

    _TOWN_PASSES_PER_RUN: ClassVar[int] = 50

    def is_waiting(self, now: datetime | None = None) -> bool:
        """
        Whether some work is worth starting a process for.

        Args:
            now: The current instant (naive UTC), the clock's when omitted.

        Returns:
            True for a search queued or running, at any hour, and for checks grown old during the night; by day
            the old checks wait, so the server stays free for the people who use it.
        """
        with SessionLocal() as db:
            if self._has_active_search(db):
                return True
            return NightHours.is_night(now or naive_utc_now()) and watch_service.due_site_count(db) > 0

    async def run_until_nothing_is_left(self, must_stop_early: Callable[[], bool]) -> WorkOutcome:
        """
        Work until no search is active and, during the night, no check is old.

        Args:
            must_stop_early: Asked between two passes; True ends the run there, the rest waiting for a next one.

        Returns:
            How the run ended.
        """
        town_pass_count: int = 0
        while not must_stop_early():
            if await search_service.run_next_batch():
                continue
            if self._is_night_now() and self._due_site_count() > 0:
                pass_started_at: datetime = naive_utc_now().replace(microsecond=0)
                await watch_service.recheck_due_sites_at_once()
                if self._checked_site_count_since(pass_started_at) == 0:
                    logger.error("[SiteCare] a pass over the old checks made none again: the work stops there")
                    return WorkOutcome.MADE_NO_PROGRESS
                continue
            if town_pass_count < self._TOWN_PASSES_PER_RUN and self._has_town_to_name():
                town_pass_count += 1
                await search_service.name_missing_towns()
                continue
            return WorkOutcome.NOTHING_LEFT
        return WorkOutcome.STOPPED_EARLY

    @staticmethod
    def _is_night_now() -> bool:
        """Whether the old checks may be made now: by day they wait, even for a process a search started."""
        return NightHours.is_night(naive_utc_now())

    @staticmethod
    def _has_active_search(db: Session) -> bool:
        """Whether a search is queued or running, for any owner."""
        return (
            db.execute(
                select(SiteCareSearch.id).where(SiteCareSearch.status.in_(ACTIVE_SEARCH_STATUSES)).limit(1)
            ).first()
            is not None
        )

    @staticmethod
    def _due_site_count() -> int:
        """How many sites wait for their check to be made again."""
        with SessionLocal() as db:
            return watch_service.due_site_count(db)

    @staticmethod
    def _checked_site_count_since(instant: datetime) -> int:
        """How many sites were checked since an instant."""
        with SessionLocal() as db:
            return watch_service.checked_site_count_since(db, instant)

    @staticmethod
    def _has_town_to_name() -> bool:
        """Whether a site still waits for the town of its business, while the list of communes answers."""
        if town_locator.is_resting:
            return False
        with SessionLocal() as db:
            return bool(map_business_service.sites_placed_without_a_town(db, 1))


background_work = BackgroundWork()
