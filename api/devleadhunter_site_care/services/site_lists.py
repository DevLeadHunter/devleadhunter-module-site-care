"""
The lists of the phone screens: the sites to contact, the most recent first, and the sites already contacted.

A site is « à contacter » when it deserves a message, has an address, no email waits for its time and the core
allows writing to its business. The home page, « À contacter », the emails written in a row and the assistant all
read that one rule here, so a figure and the list behind it never disagree.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import ClassVar

from sqlalchemy import ColumnElement, Row, and_, exists, func, or_, select
from sqlalchemy.orm import Session

from enums.email_status import EmailStatus
from models.email_log import EmailLog
from models.prospect_db import ProspectDB
from models.scheduled_email import ScheduledEmail

from devleadhunter_site_care.catalog import OUTDATED_ISSUE_KINDS, ContactIssue, IssueKind, SiteTab
from devleadhunter_site_care.models.sent_message import SiteCareSentMessage
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings
from devleadhunter_site_care.services.send_service import FIRST_MESSAGE, FOLLOW_UP, PlannedEmails, send_service
from devleadhunter_site_care.services.site_service import site_service


@dataclass(frozen=True)
class ContactCandidate:
    """
    A site to contact, as the counts read it.

    Attributes:
        site_id: The site.
        kinds_filter: Its kinds of issue, as the site stores them (« ,risk,mail, »).
        found_at: When it was found.
    """

    site_id: int
    kinds_filter: str
    found_at: datetime


@dataclass(frozen=True)
class ToContactPage:
    """
    One page of « À contacter ».

    Attributes:
        issue_counts: How many sites to contact each choice of the selector holds.
        matching_count: How many sites the choice and the words typed match.
        sites: The page's sites, the most recent first.
    """

    issue_counts: dict[ContactIssue, int]
    matching_count: int
    sites: list[SiteCareSite]


@dataclass
class ContactedSite:
    """
    A site written to, or whose first email waits for its time, with what became of its emails.

    Attributes:
        site: The site.
        first_log: The core's log of its first email, None while it has not left.
        follow_up_log: The core's log of its follow-up, None when none left.
        planned_first_message: Its first email waiting for its time, None when none waits.
        planned_follow_up: Its follow-up waiting for its time, None when none waits.
        replied_at: When the business answered one of them, None when it did not.
        logs: The core's logs of every email sent about it, the oldest first.
    """

    site: SiteCareSite
    first_log: EmailLog | None = None
    follow_up_log: EmailLog | None = None
    planned_first_message: ScheduledEmail | None = None
    planned_follow_up: ScheduledEmail | None = None
    replied_at: datetime | None = None
    logs: list[EmailLog] = field(default_factory=list, repr=False)

    @property
    def is_scheduled(self) -> bool:
        """Whether its first email waits for its time."""
        return self.site.written_at is None

    @property
    def has_bounced(self) -> bool:
        """Whether its address refused the latest email sent."""
        latest_log: EmailLog | None = self.follow_up_log or self.first_log
        return latest_log is not None and (
            latest_log.bounced_at is not None or latest_log.status == EmailStatus.BOUNCED.value
        )

    @property
    def link_opened_at(self) -> datetime | None:
        """When the business last opened the page prepared for it, or first clicked a link; None when it did not."""
        clicked_at: list[datetime] = [log.clicked_at for log in self.logs if log.clicked_at is not None]
        return self.site.page_last_opened_at or self.site.page_opened_at or (min(clicked_at) if clicked_at else None)

    @property
    def latest_activity_at(self) -> datetime:
        """The latest thing that happened about the site, to show the most recent first."""
        moments: list[datetime | None] = [
            self.site.written_at,
            self.replied_at,
            self.link_opened_at,
            self.follow_up_log.sent_at if self.follow_up_log is not None else None,
            self.planned_first_message.created_at if self.planned_first_message is not None else None,
            self.planned_follow_up.created_at if self.planned_follow_up is not None else None,
        ]
        return max((moment for moment in moments if moment is not None), default=self.site.created_at)


class SiteLists:
    """Reads the sites to contact and the sites contacted of an owner."""

    WRITING_BATCH_SIZE: ClassVar[int] = 10
    _WRITING_BATCH_SCAN_SIZE: ClassVar[int] = 60

    def to_contact_condition(
        self, db: Session, user_id: int, planned_emails: PlannedEmails | None = None
    ) -> ColumnElement[bool]:
        """
        The rule of a site to contact, as a query filter.

        Args:
            db: Active database session.
            user_id: The owner.
            planned_emails: His emails waiting for their time, read here when omitted.

        Returns:
            The filter: worth a message, with an address, no email planned, and a business the core lets him write to.
        """
        planned: PlannedEmails = planned_emails or send_service.planned_emails(db, user_id)
        is_closed_to_messages: ColumnElement[bool] = exists(
            select(ProspectDB.id).where(
                ProspectDB.id == SiteCareSite.prospect_id,
                or_(ProspectDB.do_not_contact.is_(True), ProspectDB.dismissed_at.is_not(None)),
            )
        )
        condition: ColumnElement[bool] = and_(
            SiteCareSite.user_id == user_id,
            SiteCareSite.archived_at.is_(None),
            site_service.tab_filter(SiteTab.TO_WRITE),
            ~is_closed_to_messages,
        )
        if planned.first_messages:
            condition = and_(condition, SiteCareSite.id.not_in(list(planned.first_messages)))
        return condition

    @staticmethod
    def issue_filter(issue: ContactIssue) -> ColumnElement[bool]:
        """
        The sites one choice of the selector keeps, as a query filter.

        Args:
            issue: The choice.

        Returns:
            The filter on the sites' kinds of issue.
        """

        def has_kind(kind: str) -> ColumnElement[bool]:
            return SiteCareSite.kinds_filter.like(f"%,{kind},%")

        if issue == ContactIssue.ALL:
            return SiteCareSite.id.is_not(None)
        if issue == ContactIssue.OUTDATED:
            return and_(or_(*(has_kind(kind.value) for kind in OUTDATED_ISSUE_KINDS)), ~has_kind(IssueKind.HACK.value))
        return has_kind(issue.value)

    @staticmethod
    def has_issue(issue: ContactIssue, kinds_filter: str) -> bool:
        """The same rule as :meth:`issue_filter`, on the kinds a site stores."""
        kinds: set[str] = {kind for kind in kinds_filter.split(",") if kind}
        if issue == ContactIssue.ALL:
            return True
        if issue == ContactIssue.OUTDATED:
            is_outdated: bool = any(kind.value in kinds for kind in OUTDATED_ISSUE_KINDS)
            return is_outdated and IssueKind.HACK.value not in kinds
        return issue.value in kinds

    def candidates(
        self, db: Session, user_id: int, planned_emails: PlannedEmails | None = None
    ) -> list[ContactCandidate]:
        """
        Every site to contact of an owner, light enough to count them all.

        Args:
            db: Active database session.
            user_id: The owner.
            planned_emails: His emails waiting for their time, read here when omitted.

        Returns:
            The sites to contact, the most recent first.
        """
        found_at: ColumnElement[datetime] = self._found_at()
        return [
            ContactCandidate(site_id=site_id, kinds_filter=kinds_filter or "", found_at=found)
            for site_id, kinds_filter, found in db.execute(
                select(SiteCareSite.id, SiteCareSite.kinds_filter, found_at)
                .where(self.to_contact_condition(db, user_id, planned_emails))
                .order_by(found_at.desc(), SiteCareSite.id.desc())
            ).all()
        ]

    def to_contact(
        self,
        db: Session,
        user_id: int,
        *,
        issue: ContactIssue,
        text: str | None,
        limit: int,
        offset: int,
        found_since: datetime | None = None,
    ) -> ToContactPage:
        """
        A page of « À contacter ».

        Args:
            db: Active database session.
            user_id: The owner.
            issue: The choice of the selector.
            text: Words of a name or a city to look for, None for every site.
            limit: How many sites at most.
            offset: How many to skip.
            found_since: Keeps the sites found from that instant on (naive UTC), None for every site.

        Returns:
            The count of each choice, the count of the page's own choice with the words typed, and the page.
        """
        planned: PlannedEmails = send_service.planned_emails(db, user_id)
        candidates: list[ContactCandidate] = self.candidates(db, user_id, planned)
        issue_counts: dict[ContactIssue, int] = {
            each: sum(1 for candidate in candidates if self.has_issue(each, candidate.kinds_filter))
            for each in ContactIssue
        }
        matching: ColumnElement[bool] = self._matching_condition(
            db, user_id, planned, issue=issue, text=text, found_since=found_since
        )
        has_words: bool = bool(text and text.strip())
        matching_count: int = (
            int(db.execute(select(func.count()).select_from(SiteCareSite).where(matching)).scalar() or 0)
            if has_words or found_since is not None
            else issue_counts[issue]
        )
        return ToContactPage(
            issue_counts=issue_counts,
            matching_count=matching_count,
            sites=self._most_recent(db, matching, limit=limit, offset=offset),
        )

    def sites_of(self, db: Session, site_ids: list[int]) -> list[SiteCareSite]:
        """
        Some sites, in the order asked for.

        Args:
            db: Active database session.
            site_ids: The sites, in order.

        Returns:
            The sites found, in that order.
        """
        if not site_ids:
            return []
        site_by_id: dict[int, SiteCareSite] = {
            site.id: site for site in db.execute(select(SiteCareSite).where(SiteCareSite.id.in_(site_ids))).scalars()
        }
        return [site_by_id[site_id] for site_id in site_ids if site_id in site_by_id]

    def writing_batch(
        self,
        db: Session,
        user_id: int,
        settings: OwnerSettings,
        *,
        issue: ContactIssue,
        text: str | None = None,
        found_since: datetime | None = None,
    ) -> list[SiteCareSite]:
        """
        The sites whose emails are written in a row: the most recent sites to contact an email can leave for.

        Args:
            db: Active database session.
            user_id: The owner.
            settings: His settings.
            issue: The choice of the selector the batch is taken from.
            text: Words of a name or a city the batch is narrowed to, None for every site.
            found_since: Keeps the sites found from that instant on (naive UTC), None for every site.

        Returns:
            Ten sites at most, the most recent first.
        """
        matching: ColumnElement[bool] = self._matching_condition(
            db, user_id, None, issue=issue, text=text, found_since=found_since
        )
        recent_sites: list[SiteCareSite] = self._most_recent(
            db, matching, limit=self._WRITING_BATCH_SCAN_SIZE, offset=0
        )
        batch: list[SiteCareSite] = []
        for site in recent_sites:
            if send_service.first_message_refusal(db, site, settings) is None:
                batch.append(site)
            if len(batch) == self.WRITING_BATCH_SIZE:
                break
        return batch

    def writable_among(
        self, db: Session, user_id: int, settings: OwnerSettings, site_ids: list[int]
    ) -> list[SiteCareSite]:
        """
        The sites picked elsewhere (by the assistant) a first email can leave for.

        Args:
            db: Active database session.
            user_id: The owner.
            settings: His settings.
            site_ids: The sites, in the order their emails are read.

        Returns:
            Those of the owner's list a first email can leave for, in that order.
        """
        return [
            site
            for site in self.sites_of(db, site_ids)
            if site.user_id == user_id
            and site.archived_at is None
            and send_service.first_message_refusal(db, site, settings) is None
        ]

    def contacted(self, db: Session, user_id: int) -> list[ContactedSite]:
        """
        The sites written to, and those whose first email waits for its time.

        Args:
            db: Active database session.
            user_id: The owner.

        Returns:
            Each site with what became of its emails, the latest activity first.
        """
        planned: PlannedEmails = send_service.planned_emails(db, user_id)
        concerned: ColumnElement[bool] = SiteCareSite.written_at.is_not(None)
        if planned.first_messages:
            concerned = or_(concerned, SiteCareSite.id.in_(list(planned.first_messages)))
        sites: list[SiteCareSite] = list(
            db.execute(
                select(SiteCareSite).where(
                    SiteCareSite.user_id == user_id, SiteCareSite.archived_at.is_(None), concerned
                )
            ).scalars()
        )
        contacted_sites: list[ContactedSite] = self._with_their_emails(db, sites, planned)
        return sorted(contacted_sites, key=lambda contacted: contacted.latest_activity_at, reverse=True)

    def contacted_site(self, db: Session, site: SiteCareSite) -> ContactedSite:
        """
        What became of the emails of one site.

        Args:
            db: Active database session.
            site: The site.

        Returns:
            The site with its logs and the emails that wait for their time.
        """
        planned: PlannedEmails = send_service.planned_emails(db, site.user_id)
        return self._with_their_emails(db, [site], planned)[0]

    def _matching_condition(
        self,
        db: Session,
        user_id: int,
        planned_emails: PlannedEmails | None,
        *,
        issue: ContactIssue,
        text: str | None,
        found_since: datetime | None,
    ) -> ColumnElement[bool]:
        """The sites to contact that a choice of the selector, words and a period keep, as a query filter."""
        matching: ColumnElement[bool] = and_(
            self.to_contact_condition(db, user_id, planned_emails), self.issue_filter(issue)
        )
        if text and text.strip():
            matching = and_(matching, site_service.text_filter(text))
        if found_since is not None:
            matching = and_(matching, self._found_at() >= found_since)
        return matching

    def _with_their_emails(self, db: Session, sites: list[SiteCareSite], planned: PlannedEmails) -> list[ContactedSite]:
        """
        Some sites with what became of their emails, read in one query for all of them.

        Args:
            db: Active database session.
            sites: The sites.
            planned: Their owner's emails waiting for their time.

        Returns:
            Each site with its logs and the emails that wait for their time, in the order of the sites.
        """
        contacted_by_site: dict[int, ContactedSite] = {
            site.id: ContactedSite(
                site=site,
                planned_first_message=planned.first_messages.get(site.id) if site.written_at is None else None,
                planned_follow_up=planned.follow_ups.get(site.id),
            )
            for site in sites
        }
        if not contacted_by_site:
            return []
        sent_rows: Sequence[Row[tuple[int, str, EmailLog]]] = db.execute(
            select(SiteCareSentMessage.site_id, SiteCareSentMessage.kind, EmailLog)
            .join(EmailLog, EmailLog.id == SiteCareSentMessage.email_log_id)
            .where(
                SiteCareSentMessage.site_id.in_(list(contacted_by_site)),
                SiteCareSentMessage.kind.in_((FIRST_MESSAGE, FOLLOW_UP)),
            )
            .order_by(SiteCareSentMessage.sent_at)
        ).all()
        for site_id, kind, log in sent_rows:
            self._note_log(contacted_by_site[site_id], kind, log)
        return list(contacted_by_site.values())

    @staticmethod
    def _note_log(contacted: ContactedSite, kind: str, log: EmailLog) -> None:
        """Add the log of an email sent to what is known of its site."""
        contacted.logs.append(log)
        if kind == FIRST_MESSAGE:
            contacted.first_log = log
        else:
            contacted.follow_up_log = log
        if log.replied_at is not None and (contacted.replied_at is None or log.replied_at > contacted.replied_at):
            contacted.replied_at = log.replied_at

    @staticmethod
    def _found_at() -> ColumnElement[datetime]:
        """When a site was found, as a query column: the sites dated before the column existed fall back on their creation."""
        return func.coalesce(SiteCareSite.found_at, SiteCareSite.created_at)

    def _most_recent(
        self, db: Session, condition: ColumnElement[bool], *, limit: int, offset: int
    ) -> list[SiteCareSite]:
        """The sites matching a condition, the most recently found first."""
        return list(
            db.execute(
                select(SiteCareSite)
                .where(condition)
                .order_by(self._found_at().desc(), SiteCareSite.id.desc())
                .limit(limit)
                .offset(offset)
            ).scalars()
        )


site_lists = SiteLists()
