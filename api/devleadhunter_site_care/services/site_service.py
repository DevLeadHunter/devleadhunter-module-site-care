"""The sites of an owner: their list, their check, their email address."""

from __future__ import annotations

import re
import secrets
import unicodedata
from dataclasses import dataclass, field
from typing import Any, ClassVar

from sqlalchemy import ColumnElement, String, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from services.phone_number_search import PhoneNumberQuery, PhoneNumberSearch

from devleadhunter_site_care.catalog import (
    FIX_LEAD_ORDER,
    WATCH_LEAD_ORDER,
    IssueKind,
    PointKey,
    PointState,
    SiteStatus,
    SiteTab,
    WatchEventKind,
)
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.models.watch_event import SiteCareWatchEvent
from devleadhunter_site_care.services.email_away_from_site import (
    BusinessLookedFor,
    EmailAwayFromSite,
    EmailAwayFromSiteFinder,
)
from devleadhunter_site_care.services.hack_judge import ExpectedBusiness
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings
from devleadhunter_site_care.services.site_email_finder import BusinessEmail, SiteEmailFinder
from devleadhunter_site_care.services.site_hack_signs import HackSignReader
from devleadhunter_site_care.services.site_points import SitePoint, SitePointReader, StoredHackPoint, ToldPoints
from devleadhunter_site_care.services.site_reader import HomePageFacts, SiteReader, SiteReading
from devleadhunter_site_care.services.site_summary import SiteSummarizer, SiteSummary, WritingRules
from devleadhunter_site_care.services.wordpress_releases import wordpress_releases

_UNREAD_STATUSES: tuple[str, ...] = (SiteStatus.UNREACHABLE.value, SiteStatus.UNREADABLE.value)
_REVIEW_STATUSES: tuple[str, ...] = (*_UNREAD_STATUSES, SiteStatus.DOUBTFUL_ADDRESS.value)
_NO_LEAD_RANK: int = 999


class SiteCareError(ValueError):
    """Something the owner asked for cannot be done; the message says why, in French."""


@dataclass(frozen=True)
class SiteCheck:
    """
    What a reading says of a site.

    Attributes:
        points: The site's twelve points.
        summary: Their summary, with the owner's writing rules.
    """

    points: list[SitePoint]
    summary: SiteSummary


@dataclass
class SiteListing:
    """
    One page of « Mes prospects ».

    Attributes:
        total_count: Every site of the owner.
        with_email_count: Those with an address.
        to_fix_count: Those that deserve a message.
        written_count: Those already written to.
        hacked_to_write_count: The sites to write to that were hacked.
        to_write_count: Every site to write to, whatever the filters.
        tab_counts: How many sites each tab holds, with the filters asked for.
        trades: The trade keys present, for the filter.
        matching_count: How many sites the tab and the filters match.
        sites: The page's sites.
    """

    total_count: int = 0
    with_email_count: int = 0
    to_fix_count: int = 0
    written_count: int = 0
    hacked_to_write_count: int = 0
    to_write_count: int = 0
    tab_counts: dict[SiteTab, int] = field(default_factory=dict)
    trades: list[str] = field(default_factory=list)
    matching_count: int = 0
    sites: list[SiteCareSite] = field(default_factory=list)


class SiteService:
    """Lists, checks and edits the sites of an owner."""

    _SOFTWARE_VERSION: ClassVar[re.Pattern[str]] = re.compile(r"(?:php|wordpress) ?\d+(?:\.\d+)*")

    def list_sites(
        self,
        db: Session,
        user_id: int,
        *,
        tab: SiteTab,
        trade: str | None,
        kind: str | None,
        text: str | None,
        limit: int,
        offset: int,
        site_ids: list[int] | None = None,
        condition: ColumnElement[bool] | None = None,
    ) -> SiteListing:
        """
        A page of the owner's sites.

        Args:
            db: Active database session.
            user_id: The owner.
            tab: The tab asked for.
            trade: A trade key to keep, None for every trade.
            kind: A kind of issue to keep, None for every kind.
            text: Words of a name, a city or an address, or a phone number, to look for.
            limit: How many sites at most.
            offset: How many to skip.
            site_ids: The only sites to keep (those a date of the watch concerns), None for every site.
            condition: One more filter the sites must pass, None for none.

        Returns:
            The counts of the whole list and the page asked for, the most pressing sites first.
        """
        owned: ColumnElement[bool] = and_(SiteCareSite.user_id == user_id, SiteCareSite.archived_at.is_(None))
        listing: SiteListing = SiteListing(
            total_count=self._count(db, owned),
            with_email_count=self._count(db, and_(owned, SiteCareSite.email.is_not(None))),
            to_fix_count=self._count(db, and_(owned, SiteCareSite.status == SiteStatus.TO_WRITE.value)),
            written_count=self._count(db, and_(owned, SiteCareSite.written_at.is_not(None))),
            hacked_to_write_count=self._count(
                db,
                and_(
                    owned,
                    self.tab_filter(SiteTab.TO_WRITE),
                    SiteCareSite.kinds_filter.like(f"%,{IssueKind.HACK.value},%"),
                ),
            ),
            to_write_count=self._count(db, and_(owned, self.tab_filter(SiteTab.TO_WRITE))),
            trades=sorted(
                trade_key
                for trade_key in db.execute(select(SiteCareSite.trade).where(owned).distinct()).scalars()
                if trade_key
            ),
        )
        filtered: ColumnElement[bool] = owned
        if trade:
            filtered = and_(filtered, SiteCareSite.trade == trade)
        if kind:
            filtered = and_(filtered, SiteCareSite.kinds_filter.like(f"%,{kind},%"))
        if text and text.strip():
            filtered = and_(filtered, self.text_filter(text))
        if site_ids is not None:
            filtered = and_(filtered, SiteCareSite.id.in_(site_ids))
        if condition is not None:
            filtered = and_(filtered, condition)
        listing.tab_counts = {each: self._count(db, and_(filtered, self.tab_filter(each))) for each in SiteTab}
        matching: ColumnElement[bool] = and_(filtered, self.tab_filter(tab))
        listing.matching_count = listing.tab_counts[tab]
        listing.sites = list(
            db.execute(
                select(SiteCareSite)
                .where(matching)
                .order_by(SiteCareSite.lead_rank, SiteCareSite.id)
                .limit(limit)
                .offset(offset)
            ).scalars()
        )
        return listing

    def get(self, db: Session, user_id: int, site_id: int) -> SiteCareSite | None:
        """
        One of the owner's sites.

        Args:
            db: Active database session.
            user_id: The owner.
            site_id: The site.

        Returns:
            The site, or None when it is not his or was taken out of the list.
        """
        site: SiteCareSite | None = db.get(SiteCareSite, site_id)
        if site is None or site.user_id != user_id or site.archived_at is not None:
            return None
        return site

    def list_matching_sites(self, db: Session, user_id: int, text: str, limit: int) -> list[SiteCareSite]:
        """
        The owner's sites whose name, city, address or phone number holds what was typed, whatever their tab.

        Args:
            db: Active database session.
            user_id: The owner.
            text: The words or the number typed.
            limit: How many sites at most.

        Returns:
            The sites, the most pressing first, or none for an empty text.
        """
        if not text.strip():
            return []
        return list(
            db.execute(
                select(SiteCareSite)
                .where(SiteCareSite.user_id == user_id, SiteCareSite.archived_at.is_(None), self.text_filter(text))
                .order_by(SiteCareSite.lead_rank, SiteCareSite.id)
                .limit(limit)
            ).scalars()
        )

    @staticmethod
    def tab_of(site: SiteCareSite) -> SiteTab:
        """The tab a site falls under."""
        if site.written_at is not None:
            return SiteTab.WRITTEN
        if site.status in _REVIEW_STATUSES:
            return SiteTab.REVIEW
        if site.status == SiteStatus.NOTHING.value:
            return SiteTab.NOTHING
        return SiteTab.TO_WRITE if site.email else SiteTab.NO_EMAIL

    @staticmethod
    def tab_filter(tab: SiteTab) -> ColumnElement[bool]:
        """The same rule as :meth:`tab_of`, as a query filter."""
        if tab == SiteTab.ALL:
            return SiteCareSite.id.is_not(None)
        if tab == SiteTab.WRITTEN:
            return SiteCareSite.written_at.is_not(None)
        not_written: ColumnElement[bool] = SiteCareSite.written_at.is_(None)
        if tab == SiteTab.REVIEW:
            return and_(not_written, SiteCareSite.status.in_(_REVIEW_STATUSES))
        if tab == SiteTab.NOTHING:
            return and_(not_written, SiteCareSite.status == SiteStatus.NOTHING.value)
        deserves_message: ColumnElement[bool] = and_(not_written, SiteCareSite.status == SiteStatus.TO_WRITE.value)
        if tab == SiteTab.TO_WRITE:
            return and_(deserves_message, SiteCareSite.email.is_not(None))
        return and_(deserves_message, SiteCareSite.email.is_(None))

    @classmethod
    def text_filter(cls, text: str) -> ColumnElement[bool]:
        """
        The sites whose name, city, address or phone number holds what was typed, as a query filter.

        Args:
            text: The words or the number typed.

        Returns:
            The filter, on the form the list's search compares; a software and its version (« PHP 8.2 ») is
            looked for in what was seen on the sites instead.
        """
        folded_text: str = cls.folded(text)
        software_version: re.Match[str] | None = cls._SOFTWARE_VERSION.fullmatch(folded_text)
        if software_version is not None:
            spaced: str = re.sub(r"(?<=[a-z])(?=\d)", " ", folded_text)
            return func.lower(cast(SiteCareSite.points, String)).like(f"%{spaced}%")
        words_filter: ColumnElement[bool] = SiteCareSite.search_text.like(f"%{folded_text}%")
        phone_number_query: PhoneNumberQuery | None = PhoneNumberSearch.parse_query(text)
        if phone_number_query is None:
            return words_filter
        return or_(
            words_filter,
            PhoneNumberSearch.build_filter(phone_number_query, SiteCareSite.phone, SiteCareSite.country),
        )

    @staticmethod
    def summary_of(site: SiteCareSite, rules: WritingRules) -> SiteSummary:
        """
        A site's stored check, summed up with the owner's writing rules.

        Args:
            site: The site.
            rules: The owner's choices.

        Returns:
            The summary.
        """
        return SiteSummarizer.summarize(
            [SitePoint.from_json(point) for point in site.points or []],
            rules,
            was_reached=site.status != SiteStatus.UNREACHABLE.value,
            was_read=site.status not in _UNREAD_STATUSES,
            is_address_doubtful=site.status == SiteStatus.DOUBTFUL_ADDRESS.value,
        )

    async def check_of(
        self,
        reading: SiteReading,
        settings: OwnerSettings,
        *,
        google_listing_phone: str | None,
        last_points: list[dict[str, Any]] | None = None,
    ) -> SiteCheck:
        """
        What a reading says of a site, without storing anything.

        Args:
            reading: What was just read.
            settings: The owner's settings.
            google_listing_phone: The number of the business's Google listing, None when it has none.
            last_points: The points of the site's last check, as stored, None for a site never checked: the hack
                they tell stays told while the reading leaves it in doubt.

        Returns:
            The twelve points and their summary.
        """
        points: list[SitePoint] = SitePointReader(
            today=reading.read_at.date(),
            wordpress_branch=await wordpress_releases.current_branch(),
            listing_phone=google_listing_phone,
        ).points_of(reading)
        hack_left_in_doubt: SitePoint | None = StoredHackPoint.left_in_doubt_by(last_points, reading)
        if hack_left_in_doubt is not None:
            points = [hack_left_in_doubt if point.key == PointKey.HACKED else point for point in points]
        return SiteCheck(
            points=points,
            summary=SiteSummarizer.summarize(
                points,
                settings.writing_rules,
                was_reached=reading.was_reached,
                was_read=reading.was_read,
                is_address_doubtful=reading.address_doubt is not None,
            ),
        )

    async def apply_reading(
        self, db: Session, site: SiteCareSite, reading: SiteReading, settings: OwnerSettings
    ) -> SiteSummary:
        """
        Store what a check read on a site, and note what changed since the previous check (the caller commits).

        Args:
            db: Active database session.
            site: The site, new or already stored.
            reading: What was just read.
            settings: The owner's settings.

        Returns:
            The check, summed up.
        """
        check: SiteCheck = await self.check_of(
            reading,
            settings,
            google_listing_phone=self.google_listing_phone_of(site.phone, site.candidate_id),
            last_points=site.points,
        )
        self.apply_check(db, site, reading, check)
        return check.summary

    def apply_check(self, db: Session, site: SiteCareSite, reading: SiteReading, check: SiteCheck) -> None:
        """
        Store a check on a site, and note what changed since the previous one (the caller commits).

        The email kept for the site is forgotten when its sheet no longer tells a point it told, whether the site
        changed or could not be read: it was written from that sheet.

        Args:
            db: Active database session.
            site: The site, new or already stored.
            reading: What was read.
            check: What the reading says.
        """
        previous_points: list[SitePoint] = [SitePoint.from_json(point) for point in site.points or []]
        if ToldPoints.lost_between(previous_points, check.points):
            site.email_draft = None
            site.told_point_lost_at = reading.read_at
        previous_states: dict[str, str] = {point["key"]: point["state"] for point in site.points or []}
        was_reached_before: bool = bool(site.points) and site.status != SiteStatus.UNREACHABLE.value
        is_first_check: bool = not site.points
        was_worth_a_message: bool = not is_first_check and site.status == SiteStatus.TO_WRITE.value
        site.points = [point.to_json() for point in check.points]
        site.reading = reading.to_json()
        site.checked_at = reading.read_at
        self._store_summary(site, check.summary)
        refused_emails: list[str] = site.refused_emails or []
        has_taken_an_address: bool = self.store_found_email(
            site,
            BusinessEmail.among(
                [email for email in reading.emails_that_can_be_written_to if email not in refused_emails],
                site.host,
                reading.host_on_another_domain,
            ),
        )
        was_found_hacked: bool = self._note_changes(
            db,
            site,
            check.points,
            previous_states,
            is_first_check=is_first_check,
            stopped_answering=not reading.was_reached and (is_first_check or was_reached_before),
        )
        is_newly_worth_a_message: bool = site.status == SiteStatus.TO_WRITE.value and not was_worth_a_message
        if is_first_check or was_found_hacked or is_newly_worth_a_message or has_taken_an_address:
            site.found_at = reading.read_at

    @staticmethod
    def google_listing_phone_of(phone: str | None, candidate_id: int | None) -> str | None:
        """
        The number of a business's Google listing, the one its home page is compared with.

        Args:
            phone: The business's number, as its source gives it.
            candidate_id: The core candidate the business comes from, when a core search found it.

        Returns:
            The number when the business comes from a Google listing (a core search), None when its number comes
            from elsewhere: the open map's number says nothing of the listing.
        """
        return phone if candidate_id is not None else None

    def apply_rules_to_all(self, db: Session, user_id: int, rules: WritingRules) -> None:
        """
        Sum every site of an owner up again after he changed his writing rules.

        Args:
            db: Active database session.
            user_id: The owner.
            rules: His new choices.
        """
        sites = db.execute(
            select(SiteCareSite).where(SiteCareSite.user_id == user_id, SiteCareSite.archived_at.is_(None))
        ).scalars()
        for site in sites:
            if site.status not in _REVIEW_STATUSES:
                self._store_summary(site, self.summary_of(site, rules))
        db.commit()

    async def recheck(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> None:
        """
        Read a site again and store the new check.

        The database connection is given back while the site is read: a slow site never holds one.

        Args:
            db: Active database session.
            site: The site to check again.
            settings: The owner's settings.
        """
        await self.apply_reading(db, site, await self.read_again(db, site), settings)
        db.commit()

    async def read_again(self, db: Session, site: SiteCareSite) -> SiteReading:
        """
        Read a site again, without storing anything; a hack its last check found is looked for twice.

        The database connection is given back while the site is read: a slow site never holds one.

        Args:
            db: Active database session.
            site: The site.

        Returns:
            What was just read.
        """
        website: str = site.website
        business: ExpectedBusiness = ExpectedBusiness.of(site.business_name, site.trade, site.city)
        was_found_hacked: bool = StoredHackPoint.is_told(site.points)
        db.commit()
        async with SiteReader() as reader:
            reading: SiteReading = await HackSignReader.read_site_again(
                reader, website, was_found_hacked=was_found_hacked, business=business
            )
        db.refresh(site)
        return reading

    async def find_email(self, db: Session, site: SiteCareSite) -> bool:
        """
        Look for the business's email address on the site's home, contact, legal and policy pages, then away
        from the site: its Facebook page and the core's contact searches.

        The database connection is given back while the pages are read: a slow site never holds one.

        Args:
            db: Active database session.
            site: The site without an address.

        Returns:
            True when an address was found and stored.
        """
        website: str = site.website
        reading: SiteReading = SiteReading.from_json(site.reading)
        business: BusinessLookedFor = BusinessLookedFor.of(site)
        refused_emails: list[str] = site.refused_emails or []
        db.commit()
        home_page: tuple[str, str] | None = None
        async with SiteReader() as reader:
            found_email: str | None = await SiteEmailFinder(reader).find(website, reading, refused_emails)
            if found_email is None:
                home_page = await reader.read_home_page_html(website)
        found_away: EmailAwayFromSite | None = (
            await EmailAwayFromSiteFinder().find(business, home_page[0] if home_page else None, refused_emails)
            if found_email is None
            else None
        )
        db.refresh(site)
        has_found_one: bool = self.store_found_email(site, found_email)
        if found_away is not None and site.email is None:
            site.email, site.email_source = found_away.email, found_away.source
            has_found_one = True
        if has_found_one:
            site.found_at = naive_utc_now()
        db.commit()
        return has_found_one

    @staticmethod
    def store_found_email(site: SiteCareSite, found_email: str | None) -> bool:
        """
        Give a site without an address the one found for its business on its pages (the caller commits).

        Args:
            site: The site.
            found_email: The business's address, None when the pages read gave none.

        Returns:
            True when the site took it; a site that already has an address keeps it.
        """
        if site.email is not None or found_email is None:
            return False
        site.email, site.email_source = found_email, "site"
        return True

    def set_email(self, db: Session, site: SiteCareSite, email: str) -> None:
        """
        Store the address the owner typed for a site.

        Args:
            db: Active database session.
            site: The site.
            email: The address; an empty one removes the site's address.

        Raises:
            SiteCareError: The text is not an email address.
        """
        cleaned: str = self.cleaned_email(email)
        if cleaned and site.email is None:
            site.found_at = naive_utc_now()
        site.email, site.email_source = (cleaned, "manual") if cleaned else (None, None)
        db.commit()

    @staticmethod
    def cleaned_email(email: str) -> str:
        """
        An address as the owner typed it, trimmed and in lower case.

        Args:
            email: The text typed.

        Returns:
            The address, empty when nothing was typed.

        Raises:
            SiteCareError: The text is not an email address.
        """
        cleaned: str = email.strip().lower()
        if cleaned and not HomePageFacts.is_email_address(cleaned):
            raise SiteCareError("Cette adresse e-mail n’est pas valide.")
        return cleaned

    def archive(self, db: Session, site: SiteCareSite) -> None:
        """
        Take a site out of the list. Its host stays known, so no search brings it back.

        Args:
            db: Active database session.
            site: The site.
        """
        site.archived_at = naive_utc_now()
        db.commit()

    @staticmethod
    def folded(text: str) -> str:
        """Text in lower case without accents, the form the list's search compares."""
        plain: str = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
        return re.sub(r"\s+", " ", plain.lower()).strip()

    @classmethod
    def new_page_slug(cls, business_name: str) -> str:
        """
        The address of the page prepared for a business: its name, then a part nobody can guess.

        Args:
            business_name: The business.

        Returns:
            A slug such as « jardins-guillot-x7k2m9qa ».
        """
        name_part: str = re.sub(r"[^a-z0-9]+", "-", cls.folded(business_name)).strip("-")[:60] or "site"
        return f"{name_part}-{secrets.token_hex(4)}"

    @classmethod
    def search_text_of(cls, business_name: str, city: str | None, host: str) -> str:
        """What the list's search field looks into for a site."""
        return cls.folded(f"{business_name} {city or ''} {host}")[:600]

    @staticmethod
    def lead_rank_of(summary: SiteSummary) -> int:
        """How pressing a site's leading point is: fixes first, in the catalogue's lead order."""
        lead: SitePoint | None = summary.lead
        if lead is None:
            return _NO_LEAD_RANK
        if lead.state == PointState.FIX and lead.key in FIX_LEAD_ORDER:
            return FIX_LEAD_ORDER.index(lead.key)
        if lead.key in WATCH_LEAD_ORDER:
            return 100 + WATCH_LEAD_ORDER.index(lead.key)
        return _NO_LEAD_RANK - 1

    def _store_summary(self, site: SiteCareSite, summary: SiteSummary) -> None:
        """Copy onto a site what the list filters and sorts on."""
        site.status = summary.status.value
        site.lead_point = summary.lead.key.value if summary.lead else None
        site.lead_rank = self.lead_rank_of(summary)
        site.kinds_filter = summary.kinds_filter_value

    @staticmethod
    def _note_changes(
        db: Session,
        site: SiteCareSite,
        points: list[SitePoint],
        previous_states: dict[str, str],
        *,
        is_first_check: bool,
        stopped_answering: bool,
    ) -> bool:
        """
        Record what a check found that the previous one had not: a hack, a site gone, a point that got worse.

        A point the previous check could not read (the site did not answer that day, or hides the fact) is not said
        to have got worse: nothing tells it was fine before. A hack is recorded all the same, once per site.

        Returns:
            True when the check recorded the site as hacked.
        """
        if site.id is None:
            db.flush()
        if stopped_answering:
            db.add(SiteCareWatchEvent(user_id=site.user_id, site_id=site.id, kind=WatchEventKind.UNREACHABLE.value))
            return False
        was_found_hacked: bool = False
        for point in points:
            previous_state: str | None = previous_states.get(point.key.value)
            if point.state != PointState.FIX or previous_state == PointState.FIX.value:
                continue
            is_previous_state_unknown: bool = previous_state == PointState.UNKNOWN.value
            if point.key == PointKey.HACKED:
                if not (is_previous_state_unknown and SiteService._has_earlier_hacked_event(db, site.id)):
                    db.add(SiteCareWatchEvent(user_id=site.user_id, site_id=site.id, kind=WatchEventKind.HACKED.value))
                    was_found_hacked = True
            elif not is_first_check and not is_previous_state_unknown:
                db.add(
                    SiteCareWatchEvent(
                        user_id=site.user_id,
                        site_id=site.id,
                        kind=WatchEventKind.WORSE.value,
                        point_key=point.key.value,
                    )
                )
        return was_found_hacked

    @staticmethod
    def _has_earlier_hacked_event(db: Session, site_id: int) -> bool:
        """Whether an earlier check already recorded this site as hacked."""
        return (
            db.execute(
                select(SiteCareWatchEvent.id)
                .where(SiteCareWatchEvent.site_id == site_id, SiteCareWatchEvent.kind == WatchEventKind.HACKED.value)
                .limit(1)
            ).first()
            is not None
        )

    @staticmethod
    def _count(db: Session, condition: ColumnElement[bool]) -> int:
        """How many sites match a condition."""
        return int(db.execute(select(func.count()).select_from(SiteCareSite).where(condition)).scalar() or 0)


site_service = SiteService()
