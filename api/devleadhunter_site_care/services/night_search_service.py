"""
The search the module launches by itself each night, for the owners who left it switched on.

Once a night, from 23:30 in Paris, an owner who is not searching gets a search on the open map: every family of
businesses, the sites with a security issue kept, on the next départements. Those are first the ones that still
hold businesses nobody read, then the ones never gone through, the nearest to Rennes first. A search of the night
still running at dawn is stopped, the next night goes on from there, and its owner is told what it brought.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.database import SessionLocal
from services.notification_service import notification_service

from devleadhunter_site_care import MODULE_KEY, NOTIFICATION_TAG
from devleadhunter_site_care.catalog import (
    ACTIVE_SEARCH_STATUSES,
    BusinessFamily,
    IssueKind,
    KeepRule,
    SearchOrigin,
    SearchSource,
)
from devleadhunter_site_care.french_departments import FrenchDepartments
from devleadhunter_site_care.models.map_business import SiteCareMapBusiness
from devleadhunter_site_care.models.search import SiteCareSearch
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.owner_settings_service import NightSearchSettings, owner_settings_service
from devleadhunter_site_care.services.search_service import SearchRequest, SearchService, search_service
from devleadhunter_site_care.services.search_wording import SearchWording

logger = logging.getLogger(__name__)

SITES_PAGE_URL: str = "/dashboard/site-care"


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
        local_now: datetime = now.replace(tzinfo=UTC).astimezone(cls._OWNER_TIME_ZONE)
        if local_now.time() >= cls._FIRST_LAUNCH:
            opening_day: datetime = local_now
        elif local_now.time() < cls._LAST_LAUNCH:
            opening_day = local_now - timedelta(days=1)
        else:
            return None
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


@dataclass(frozen=True)
class NightReport:
    """
    What a search of the night brought, ready to be told to its owner.

    Attributes:
        user_id: The owner.
        search_id: The search.
        wording: The sentence told.
        hacked_site_count: How many of the sites it kept were hacked.
    """

    user_id: int
    search_id: int
    wording: str
    hacked_site_count: int


class NightSearchService:
    """Launches the searches of the night, stops them at dawn and tells their owners what they brought."""

    def launch_due_searches(self, now: datetime | None = None) -> list[int]:
        """
        Launch tonight's search of each owner who has none yet.

        Args:
            now: The current instant (naive UTC), the clock's when omitted.

        Returns:
            The searches launched; none outside the hours of a launch.
        """
        instant: datetime = now or naive_utc_now()
        night_opening: datetime | None = NightHours.launch_night_of(instant)
        if night_opening is None:
            return []
        launched_search_ids: list[int] = []
        with SessionLocal() as db:
            for user_id in self._owners(db):
                search: SiteCareSearch | None = self._launch_for(db, user_id, instant, night_opening)
                if search is not None:
                    launched_search_ids.append(search.id)
                    logger.info("[SiteCare] search of the night %s launched for owner %s", search.id, user_id)
        return launched_search_ids

    def stop_searches_at_dawn(self, now: datetime | None = None) -> int:
        """
        Stop the searches of the night still running once the day began; the next night goes on from there.

        Args:
            now: The current instant (naive UTC), the clock's when omitted.

        Returns:
            How many searches were stopped.
        """
        instant: datetime = now or naive_utc_now()
        if NightHours.is_night(instant):
            return 0
        with SessionLocal() as db:
            running_searches: list[SiteCareSearch] = list(
                db.execute(
                    select(SiteCareSearch).where(
                        SiteCareSearch.origin == SearchOrigin.NIGHT.value,
                        SiteCareSearch.status.in_(ACTIVE_SEARCH_STATUSES),
                    )
                ).scalars()
            )
            for search in running_searches:
                search.status = "completed"
                search.completed_at = instant
                search.note = SearchWording.STOPPED_AT_DAWN_NOTE
            db.commit()
            return len(running_searches)

    async def announce_finished_searches(self) -> int:
        """
        Tell each owner what his search of the night brought, once.

        Returns:
            How many searches were announced.
        """
        reports: list[NightReport] = await asyncio.to_thread(self._take_reports_to_send)
        for report in reports:
            await notification_service.notify_module_event(
                user_id=report.user_id,
                category=MODULE_KEY,
                level="warning" if report.hacked_site_count else "info",
                title=SearchWording.NIGHT_SEARCH_LABEL,
                body=f"{NOTIFICATION_TAG} · {report.wording}",
                url=SITES_PAGE_URL,
                tag=f"site-care-night-search-{report.search_id}",
                payload={"kind": "night_search", "search_id": report.search_id},
            )
        return len(reports)

    def next_departments(self, db: Session, user_id: int, department_count: int) -> list[str]:
        """
        The départements an owner's next search of the night goes through.

        Args:
            db: Active database session.
            user_id: The owner.
            department_count: How many départements a night goes through.

        Returns:
            Their codes: those that still hold businesses nobody read, then those never gone through, each group
            from the nearest to Rennes to the farthest; empty once every département was read.
        """
        listed: set[str] = set(self._listed_departments(db, user_id, only_unread=False))
        with_unread_businesses: set[str] = set(self._listed_departments(db, user_id, only_unread=True))
        fetched: set[str] = {
            code
            for fetched_by_one_search in db.execute(
                select(SiteCareSearch.collected_departments).where(SiteCareSearch.user_id == user_id)
            ).scalars()
            for code in fetched_by_one_search or []
        }
        gone_through: set[str] = listed | fetched
        in_order: tuple[str, ...] = FrenchDepartments.NEAREST_TO_RENNES_FIRST
        next_codes: list[str] = [code for code in in_order if code in with_unread_businesses]
        next_codes += [code for code in in_order if code not in gone_through]
        return next_codes[:department_count]

    def next_zone_label(self, db: Session, user_id: int, settings: NightSearchSettings) -> str:
        """
        Where an owner's next search of the night will look, in words.

        Args:
            db: Active database session.
            user_id: The owner.
            settings: His settings of the nightly search.

        Returns:
            The départements of the next night, or that every one was gone through.
        """
        return SearchWording.next_night_zone_of(self.next_departments(db, user_id, settings.department_count))

    def _launch_for(
        self, db: Session, user_id: int, instant: datetime, night_opening: datetime
    ) -> SiteCareSearch | None:
        """Launch an owner's search of the night, unless he switched it off, has it already or is searching."""
        settings: NightSearchSettings = owner_settings_service.get(db, user_id).night_search
        if not settings.is_on or self._has_search_of_night(db, user_id, night_opening):
            return None
        latest_search: SiteCareSearch | None = search_service.current(db, user_id)
        if latest_search is not None and latest_search.status in ACTIVE_SEARCH_STATUSES:
            return None
        departments: list[str] = self.next_departments(db, user_id, settings.department_count)
        if not departments:
            return None
        search: SiteCareSearch = search_service.create(
            db,
            user_id,
            SearchRequest(
                requested_count=SearchService.MAX_OPEN_MAP_REQUESTED_COUNT,
                source=SearchSource.OPEN_MAP,
                departments=departments,
                families=list(BusinessFamily),
                keep_rule=KeepRule.SECURITY_ISSUE,
            ),
        )
        search.origin = SearchOrigin.NIGHT.value
        search.created_at = instant
        db.commit()
        return search

    def _take_reports_to_send(self) -> list[NightReport]:
        """The searches of the night that ended and were not told yet, each noted as told so it is told once."""
        with SessionLocal() as db:
            finished_searches: list[SiteCareSearch] = list(
                db.execute(
                    select(SiteCareSearch)
                    .where(
                        SiteCareSearch.origin == SearchOrigin.NIGHT.value,
                        SiteCareSearch.status.not_in(ACTIVE_SEARCH_STATUSES),
                        SiteCareSearch.announced_at.is_(None),
                    )
                    .order_by(SiteCareSearch.id)
                ).scalars()
            )
            reports: list[NightReport] = []
            for search in finished_searches:
                hacked_site_count: int = self._hacked_site_count(db, search.id)
                reports.append(
                    NightReport(
                        user_id=search.user_id,
                        search_id=search.id,
                        wording=SearchWording.night_report_of(search, hacked_site_count),
                        hacked_site_count=hacked_site_count,
                    )
                )
                search.announced_at = naive_utc_now()
            db.commit()
            return reports

    @staticmethod
    def _owners(db: Session) -> list[int]:
        """The owners who use the module's search: those who launched one at least once."""
        return list(db.execute(select(SiteCareSearch.user_id).distinct().order_by(SiteCareSearch.user_id)).scalars())

    @staticmethod
    def _has_search_of_night(db: Session, user_id: int, night_opening: datetime) -> bool:
        """Whether an owner's search of the night was already launched since the night opened."""
        return (
            db.execute(
                select(SiteCareSearch.id)
                .where(
                    SiteCareSearch.user_id == user_id,
                    SiteCareSearch.origin == SearchOrigin.NIGHT.value,
                    SiteCareSearch.created_at >= night_opening,
                )
                .limit(1)
            ).first()
            is not None
        )

    @staticmethod
    def _listed_departments(db: Session, user_id: int, *, only_unread: bool) -> list[str]:
        """The départements the open map listed businesses in for an owner, or only those with a site left to read."""
        listed = select(SiteCareMapBusiness.department).where(SiteCareMapBusiness.user_id == user_id)
        if only_unread:
            listed = listed.where(SiteCareMapBusiness.read_at.is_(None))
        return list(db.execute(listed.distinct()).scalars())

    @staticmethod
    def _hacked_site_count(db: Session, search_id: int) -> int:
        """How many of the sites a search kept were hacked."""
        return int(
            db.execute(
                select(func.count(SiteCareSite.id)).where(
                    SiteCareSite.search_id == search_id,
                    SiteCareSite.kinds_filter.like(f"%,{IssueKind.HACK.value},%"),
                )
            ).scalar()
            or 0
        )


night_search_service = NightSearchService()
