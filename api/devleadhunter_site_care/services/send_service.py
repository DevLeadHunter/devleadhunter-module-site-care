"""
Sends the module's messages through the core: its sender, its signature, its unsubscribe footer, its reply capture.

A business becomes a prospect of the core the first time it is written to. From then on the core's rules apply to
it like to any prospect: « ne plus contacter », the lock between modules, the unsubscribe list. A first message left
without an answer can be followed up once.

A first message that gives the link of the page prepared for a hacked site never leaves before the core holds the
photograph that page shows as its proof. And no first message tells what an old check saw: the site is read again
first, and the message stays when the site no longer shows all its sheet told.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import ClassVar

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.config import settings as core_settings
from core.database import SessionLocal
from core.product_modules.notification_detail import NotificationProblemPhotograph, NotificationProblemView
from enums.email_status import EmailStatus
from enums.scheduled_email_status import ScheduledEmailStatus
from enums.source import Source
from enums.website_status import WebsiteStatus
from models.email_log import EmailLog
from models.email_signature import EmailSignature
from models.prospect import ProspectCreate
from models.prospect_db import ProspectDB
from models.prospect_search_candidate import ProspectSearchCandidate
from models.scheduled_email import ScheduledEmail
from services import reply_capture_service
from services.activity_log_service import activity_log_service
from services.campaign_queue_service import CampaignQueueService
from services.case_screenshots_service import case_screenshots_service
from services.contact_lock_service import contact_lock_service
from services.email_sending_service import EmailSendingService
from services.email_signatures import get_default_signature, render_default_signature_html
from services.notification_detail_service import notification_detail_service
from services.notification_service import notification_service
from services.organization_service import organization_service
from services.prospect_emails import set_prospect_emails
from services.prospect_search.contact_finder import EmailDomainCheck
from services.prospect_search.service import ProspectSearchError, prospect_search_service
from services.prospect_search.trade_catalog import TradeCatalog
from services.prospect_service import prospect_service
from services.reply_inbox_forward_service import inbox_copy_address
from services.scheduled_email_service import KIND_MODULE_EMAIL, ScheduledEmailError, scheduled_email_service
from services.sending_identity import SendingIdentity, SendingNotConfiguredError, resolve_sending_identity
from services.unsubscribe_service import unsubscribe_service

from devleadhunter_site_care import MODULE_KEY, NOTIFICATION_TAG
from devleadhunter_site_care.models.sent_message import SiteCareSentMessage
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.kept_proof_photo import KeptProofPhoto
from devleadhunter_site_care.services.mailbox_check import mailbox_check
from devleadhunter_site_care.services.owner_clock import OwnerClock
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings, owner_settings_service
from devleadhunter_site_care.services.site_evidence import SiteEvidence
from devleadhunter_site_care.services.site_message import OutgoingMessage, SiteMessageWriter, SiteSubject
from devleadhunter_site_care.services.site_points import FrenchDates, SitePoint, StoredHackPoint, ToldPoints
from devleadhunter_site_care.services.site_reader import SiteReading
from devleadhunter_site_care.services.site_service import SiteCareError, SiteCheck, site_service

logger = logging.getLogger(__name__)

ACTIVITY_CATEGORY: str = MODULE_KEY
FIRST_MESSAGE: str = "first"
FOLLOW_UP: str = "followup"
MONTHLY_REPORT: str = "report"
_FOLLOW_UP_RECORD_SUFFIX: str = ":follow-up"


@dataclass(frozen=True)
class PlannedEmails:
    """
    The emails an owner planned for later that have not left yet.

    Attributes:
        first_messages: The first message waiting for its time, by site.
        follow_ups: The follow-up waiting for its time, by site.
    """

    first_messages: dict[int, ScheduledEmail] = field(default_factory=dict)
    follow_ups: dict[int, ScheduledEmail] = field(default_factory=dict)


@dataclass(frozen=True)
class ReopenedSite:
    """
    A site whose first message did not arrive, counted as never written again.

    Attributes:
        site_id: The site.
        user_id: Its owner.
        business_name: The business.
        email_log_id: The core's log of the message.
        bounced_at: When its address refused it, None when the provider failed to send it.
    """

    site_id: int
    user_id: int
    business_name: str
    email_log_id: int
    bounced_at: datetime | None


class SendService:
    """Sends a site's first message, its one follow-up and a client's monthly report."""

    PROOF_PATIENCE: ClassVar[timedelta] = timedelta(seconds=45)
    PLANNED_PROOF_PATIENCE: ClassVar[timedelta] = timedelta(minutes=2)
    TOLD_BOUNCE_MAX_AGE: ClassVar[timedelta] = timedelta(days=1)
    MISSING_PROOF_REFUSAL: ClassVar[str] = (
        "La photo de la preuve n’a pas pu être prise. Relisez le site, puis réessayez."
    )
    CHECK_AGE_A_FIRST_MESSAGE_TRUSTS: ClassVar[timedelta] = timedelta(hours=12)
    UNREAD_SITE_REFUSAL: ClassVar[str] = (
        "Le site n’a pas pu être vérifié avant l’envoi. Rien n’est parti : réessayez dans un moment."
    )
    CHANGED_SITE_REFUSAL: ClassVar[str] = (
        "Le site vient d’être relu : il ne montre plus tout ce que sa fiche annonçait. Rien n’est parti, le mail "
        "est à réécrire."
    )
    MISSING_MAILBOX_REFUSAL: ClassVar[str] = (
        "La boîte {email} n’existe pas, d’après son serveur de mail : le message ne partirait nulle part. "
        "Cherchez une autre adresse."
    )
    NO_MAIL_SERVER_REFUSAL: ClassVar[str] = (
        "{email} ne reçoit pas de courrier : son domaine n’a pas de serveur de mail."
    )
    OUTDATED_MESSAGE_REFUSAL: ClassVar[str] = (
        "Depuis que ce mail est écrit, le site a été relu et sa fiche n’annonce plus la même chose. Rien n’est "
        "parti, le mail est à réécrire."
    )

    @staticmethod
    def page_url(site: SiteCareSite) -> str:
        """The public address of the page prepared for a site's owner."""
        return f"{core_settings.demo_host_base_url.rstrip('/')}/bilan/{site.page_slug}"

    def writer_for(self, site: SiteCareSite, settings: OwnerSettings) -> SiteMessageWriter:
        """
        The writer of a site's messages and page.

        Args:
            site: The site written about.
            settings: The owner's settings.

        Returns:
            The writer, on the site's stored check.
        """
        return SiteMessageWriter(
            SiteSubject(
                business_name=site.business_name,
                domain=site.host,
                page_url=self.page_url(site),
                checked_on=OwnerClock.local(site.checked_at).date(),
            ),
            site_service.summary_of(site, settings.writing_rules),
            settings,
        )

    def current_page_of(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> dict[str, object] | None:
        """
        The page prepared for a site's owner, as the site's check stands now.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.

        Returns:
            The page's content, with the photograph of its proof when one was taken of the problem as it stands
            now; None when no point leads the site.
        """
        problem_view: NotificationProblemView | None = self._problem_view_of(site, settings)
        return self.writer_for(site, settings).page(
            reply_address=self.reply_address(db, site),
            problem_photograph=self._photograph_of(db, site, problem_view) if problem_view is not None else None,
        )

    def shown_page_of(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> dict[str, object] | None:
        """
        The page a visitor of a site's link reads.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.

        Returns:
            The page kept when the first message left, so the link of that message never changes with a later
            check; the page of the check as it stands now for a site not written to yet, or written to before
            pages were kept.
        """
        return site.first_message_page or self.current_page_of(db, site, settings)

    def _page_to_keep(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> dict[str, object] | None:
        """
        The page of a site as its first message leaves, kept for the link of that message.

        Returns:
            None when the page cannot be written: the message already left and is recorded all the same, and its
            link follows the site's check.
        """
        try:
            return self.current_page_of(db, site, settings)
        except Exception:
            logger.warning("[SiteCare] the page of site %s was not kept with its first message", site.id, exc_info=True)
            return None

    async def _keep_proof_photo(self, db: Session, site: SiteCareSite) -> None:
        """Give the page kept with a first message its own copy of the photograph of its proof (never raises)."""
        page: dict[str, object] = site.first_message_page or {}
        proof_photo: object = page.get("proof_photo")
        if not isinstance(proof_photo, dict):
            return
        try:
            kept_photo: dict[str, str] = await asyncio.to_thread(
                KeptProofPhoto.of, proof_photo, user_id=site.user_id, case_key=SiteEvidence.case_key(site)
            )
            site.first_message_page = {**page, "proof_photo": kept_photo}
            db.commit()
        except Exception:
            logger.warning("[SiteCare] the page of site %s keeps the core's photograph", site.id, exc_info=True)

    def first_message_refusal(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> str | None:
        """
        Why the first message cannot leave, from what is already known without asking anything outside.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.

        Returns:
            The French reason, or None when the message can be tried.
        """
        if self.writer_for(site, settings).first_message(with_page_link=False) is None:
            return "Rien à écrire pour ce site."
        if site.written_at is not None:
            return f"Déjà écrit le {FrenchDates.day(site.written_at.date())}."
        scheduled_label: str | None = self.scheduled_first_message_label(db, site)
        if scheduled_label is not None:
            return f"Un mail est programmé pour {scheduled_label}."
        if not site.email:
            return "Pas d’adresse e-mail pour ce prospect."
        if SiteReading.from_json(site.reading).has_no_mail_server_for(site.email):
            return self.NO_MAIL_SERVER_REFUSAL.format(email=site.email)
        prospect: ProspectDB | None = db.get(ProspectDB, site.prospect_id) if site.prospect_id else None
        return self._prospect_refusal(prospect, site.email, naive_utc_now()) if prospect is not None else None

    async def prepare_proof(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> None:
        """
        Have the photograph of a site's problem taken in the background, so it is there when its email leaves.

        It never fails: the send checks again.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.
        """
        problem_view: NotificationProblemView | None = self._problem_view_of(site, settings)
        if problem_view is None:
            return
        try:
            await case_screenshots_service.page_screenshots(
                db,
                user_id=site.user_id,
                module_key=MODULE_KEY,
                case_key=SiteEvidence.case_key(site),
                website_url=SiteEvidence.page_to_photograph(site, problem_view),
                problem_view=problem_view,
            )
        except Exception:
            logger.warning("[SiteCare] proof photograph of site %s not started", site.id, exc_info=True)

    async def _require_recent_check(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> None:
        """
        Refuse a first message its sheet no longer backs: a site whose check is older than a first message trusts,
        or left its hack in doubt, is read again first.

        The database connection is given back while the site is read. A reading that settles nothing is not stored,
        and the sheet stays as it was: the site did not answer, the hack it tells is a doubt the judge left
        unanswered, or its domain settings did not answer for a point its sheet tells. A reading that doubts the
        site's address reads none of its points either, but it is stored: the sheet changed.

        Raises:
            SiteCareError: The site could not be checked, it no longer shows all its sheet told, or the message
                left from another screen meanwhile; the reason is in French.
        """
        is_check_recent: bool = naive_utc_now() - site.checked_at <= self.CHECK_AGE_A_FIRST_MESSAGE_TRUSTS
        last_reading: SiteReading = SiteReading.from_json(site.reading)
        if is_check_recent and StoredHackPoint.left_in_doubt_by(site.points, last_reading) is None:
            return
        told_points: list[SitePoint] = [SitePoint.from_json(point) for point in site.points or []]
        reading: SiteReading = await site_service.read_again(db, site)
        if not reading.was_read or StoredHackPoint.left_in_doubt_by(site.points, reading) is not None:
            raise SiteCareError(self.UNREAD_SITE_REFUSAL)
        check: SiteCheck = await site_service.check_of(
            reading, settings, google_listing_phone=site_service.google_listing_phone_of(site.phone, site.candidate_id)
        )
        if reading.address_doubt is None and ToldPoints.left_unread_between(told_points, check.points):
            raise SiteCareError(self.UNREAD_SITE_REFUSAL)
        has_lost_a_told_point: bool = bool(ToldPoints.lost_between(told_points, check.points))
        site_service.apply_check(db, site, reading, check)
        db.commit()
        if has_lost_a_told_point:
            raise SiteCareError(self.CHANGED_SITE_REFUSAL)
        refusal: str | None = self.first_message_refusal(db, site, settings)
        if refusal is not None:
            raise SiteCareError(refusal)

    @staticmethod
    def _has_forgotten_its_kept_email(site: SiteCareSite) -> bool:
        """
        Whether a check took a told point off the sheet and no email was kept for the site since: a text sent as
        its kept email was then read on a screen opened before that check.
        """
        return site.told_point_lost_at is not None and site.email_draft is None

    @staticmethod
    def _has_lost_a_told_point_since(site: SiteCareSite, moment: datetime) -> bool:
        """Whether a check took a told point off the sheet at that moment or later."""
        return site.told_point_lost_at is not None and moment <= site.told_point_lost_at

    async def _require_proof(
        self, db: Session, site: SiteCareSite, settings: OwnerSettings, patience: timedelta
    ) -> None:
        """
        Make sure the page prepared for a site can show its proof, taking the photograph on the spot when it is missing.

        The database connection is given back while the photograph is taken, so the site is read again afterwards.

        Raises:
            SiteCareError: The photograph could not be taken; the reason is in French.
        """
        problem_view: NotificationProblemView | None = self._problem_view_of(site, settings)
        if problem_view is None:
            return
        if self._photograph_of(db, site, problem_view) is not None:
            return
        photograph: object | None = await case_screenshots_service.problem_photograph_now(
            db,
            user_id=site.user_id,
            module_key=MODULE_KEY,
            case_key=SiteEvidence.case_key(site),
            website_url=SiteEvidence.page_to_photograph(site, problem_view),
            problem_view=problem_view,
            patience=patience,
        )
        db.refresh(site)
        if photograph is None:
            raise SiteCareError(self.MISSING_PROOF_REFUSAL)

    @staticmethod
    def _photograph_of(
        db: Session, site: SiteCareSite, problem_view: NotificationProblemView
    ) -> NotificationProblemPhotograph | None:
        """The core's newest photograph of a site's problem as it stands now, None when it took none of it."""
        return notification_detail_service.latest_problem_photograph(
            db,
            user_id=site.user_id,
            module_key=MODULE_KEY,
            case_key=SiteEvidence.case_key(site),
            problem_view=problem_view,
        )

    @staticmethod
    def _problem_view_of(site: SiteCareSite, settings: OwnerSettings) -> NotificationProblemView | None:
        """What the core photographs as the proof of a site's most pressing point, None when its page shows none."""
        return SiteEvidence.problem_view_of(site_service.summary_of(site, settings.writing_rules).lead)

    @staticmethod
    def default_signature_name(db: Session, user_id: int) -> str | None:
        """
        The signature added at the bottom of the owner's emails.

        Args:
            db: Active database session.
            user_id: The owner.

        Returns:
            Its name, None when the owner has no default signature with a content.
        """
        signature: EmailSignature | None = get_default_signature(db, user_id)
        return signature.name if signature is not None and signature.content_html else None

    @staticmethod
    def scheduled_first_message_label(db: Session, site: SiteCareSite) -> str | None:
        """
        When the first message planned for a site leaves.

        Args:
            db: Active database session.
            site: The site.

        Returns:
            The time in words (« lundi 30 novembre à 9 h »), None when no message is planned.
        """
        planned: ScheduledEmail | None = scheduled_email_service.pending_module_email(
            db, user_id=site.user_id, module_key=MODULE_KEY, record_key=str(site.id)
        )
        return None if planned is None else scheduled_email_service.send_time_label(planned.scheduled_at)

    @staticmethod
    def planned_emails(db: Session, user_id: int) -> PlannedEmails:
        """
        Every email of an owner that waits for its time, read in one query.

        Args:
            db: Active database session.
            user_id: The owner.

        Returns:
            The first messages and the follow-ups planned, each by its site.
        """
        planned: PlannedEmails = PlannedEmails()
        waiting_emails: list[ScheduledEmail] = list(
            db.execute(
                select(ScheduledEmail)
                .where(
                    ScheduledEmail.user_id == user_id,
                    ScheduledEmail.kind == KIND_MODULE_EMAIL,
                    ScheduledEmail.module_key == MODULE_KEY,
                    ScheduledEmail.status == ScheduledEmailStatus.PENDING.value,
                )
                .order_by(ScheduledEmail.scheduled_at.desc())
            ).scalars()
        )
        for waiting_email in waiting_emails:
            record_key: str = waiting_email.case_key or ""
            is_follow_up: bool = record_key.endswith(_FOLLOW_UP_RECORD_SUFFIX)
            site_key: str = record_key.removesuffix(_FOLLOW_UP_RECORD_SUFFIX)
            if not site_key.isdigit():
                continue
            site_id: int = int(site_key)
            if is_follow_up:
                planned.follow_ups[site_id] = waiting_email
            else:
                planned.first_messages[site_id] = waiting_email
        return planned

    @staticmethod
    def replied_site_ids(db: Session, site_ids: list[int]) -> set[int]:
        """
        Which sites answered one of the messages sent about them, the first as much as its follow-up.

        Args:
            db: Active database session.
            site_ids: The sites to look at.

        Returns:
            The ids of the sites with a reply.
        """
        if not site_ids:
            return set()
        return set(
            db.execute(
                select(SiteCareSentMessage.site_id)
                .join(EmailLog, EmailLog.id == SiteCareSentMessage.email_log_id)
                .where(SiteCareSentMessage.site_id.in_(site_ids), EmailLog.replied_at.is_not(None))
                .distinct()
            ).scalars()
        )

    def follow_up_refusal(self, db: Session, site: SiteCareSite) -> str | None:
        """
        Why a follow-up cannot leave for a site, from what is already known without asking anything outside.

        Args:
            db: Active database session.
            site: The site.

        Returns:
            The French reason, or None when a follow-up can be written: a first message left, no follow-up did or
            waits, the business did not answer, and the core allows writing to it.
        """
        if site.written_at is None:
            return "Aucun mail n’est encore parti pour ce site."
        if self._sent_message(db, site, FOLLOW_UP) is not None:
            return "Une relance est déjà partie pour ce site."
        scheduled_label: str | None = self.scheduled_follow_up_label(db, site)
        if scheduled_label is not None:
            return f"Une relance est programmée pour {scheduled_label}."
        if site.id in self.replied_site_ids(db, [site.id]):
            return "Ce prospect a répondu : la suite se passe dans la conversation."
        if not site.email:
            return "Pas d’adresse e-mail pour ce prospect."
        prospect: ProspectDB | None = db.get(ProspectDB, site.prospect_id) if site.prospect_id else None
        return self._prospect_refusal(prospect, site.email, naive_utc_now()) if prospect is not None else None

    @staticmethod
    def scheduled_follow_up_label(db: Session, site: SiteCareSite) -> str | None:
        """
        When the follow-up planned for a site leaves.

        Args:
            db: Active database session.
            site: The site.

        Returns:
            The time in words (« lundi 30 novembre à 9 h »), None when no follow-up is planned.
        """
        planned: ScheduledEmail | None = scheduled_email_service.pending_module_email(
            db, user_id=site.user_id, module_key=MODULE_KEY, record_key=f"{site.id}{_FOLLOW_UP_RECORD_SUFFIX}"
        )
        return None if planned is None else scheduled_email_service.send_time_label(planned.scheduled_at)

    def first_message_log(self, db: Session, site: SiteCareSite) -> EmailLog | None:
        """
        The core's log of the first message sent about a site.

        Args:
            db: Active database session.
            site: The site.

        Returns:
            The log, None when no first message left or the core no longer holds it.
        """
        sent: SiteCareSentMessage | None = self._sent_message(db, site, FIRST_MESSAGE)
        return db.get(EmailLog, sent.email_log_id) if sent is not None and sent.email_log_id is not None else None

    async def send_or_schedule_follow_up(
        self, db: Session, site: SiteCareSite, *, subject: str, body: str, send_at: datetime | None
    ) -> None:
        """
        Send the follow-up of a site now, or plan it for later, as the owner read it again.

        Args:
            db: Active database session.
            site: The site.
            subject: Its subject.
            body: Its text, paragraphs separated by a blank line; it leaves as it is.
            send_at: When to send it (naive UTC), None to send it now.

        Raises:
            SiteCareError: The follow-up cannot leave, or not at that time; the reason is in French.
        """
        message: OutgoingMessage = OutgoingMessage.of_text(subject, body)
        if send_at is None:
            await self.send_follow_up(db, site, message)
            return
        refusal: str | None = self.follow_up_refusal(db, site)
        if refusal is not None:
            raise SiteCareError(refusal)
        if not message.paragraphs or not site.email:
            raise SiteCareError("Rien à écrire pour ce site.")
        if unsubscribe_service.is_unsubscribed(db, site.email):
            raise SiteCareError(f"{site.email} s’est désabonné : plus aucun message ne part vers cette adresse.")
        try:
            scheduled_email_service.schedule_module_email(
                db,
                user_id=site.user_id,
                module_key=MODULE_KEY,
                record_key=f"{site.id}{_FOLLOW_UP_RECORD_SUFFIX}",
                recipient_email=site.email,
                subject=message.subject,
                body_text="\n\n".join(message.paragraphs),
                scheduled_at=send_at,
            )
        except ScheduledEmailError as error:
            raise SiteCareError(str(error)) from error
        if site.email_draft is not None:
            site.email_draft = {**site.email_draft, "subject": subject.strip(), "body": body.strip()}
            db.commit()

    async def send_follow_up(self, db: Session, site: SiteCareSite, message: OutgoingMessage) -> None:
        """
        Send the one follow-up of a site to its business; the email kept for the site is then forgotten.

        Args:
            db: Active database session.
            site: The site.
            message: The follow-up to send as it is.

        Raises:
            SiteCareError: The follow-up cannot leave; the reason is in French, ready to be shown.
        """
        refusal: str | None = self.follow_up_refusal(db, site)
        if refusal is not None:
            raise SiteCareError(refusal)
        if not message.paragraphs or not site.email:
            raise SiteCareError("Rien à écrire pour ce site.")
        identity: SendingIdentity = self._sending_identity(db, site.user_id)
        if unsubscribe_service.is_unsubscribed(db, site.email):
            raise SiteCareError(f"{site.email} s’est désabonné : plus aucun message ne part vers cette adresse.")
        prospect: ProspectDB = await self._prospect_of(db, site)
        now: datetime = naive_utc_now()
        prospect_refusal: str | None = self._prospect_refusal(prospect, site.email, now)
        if prospect_refusal is not None:
            raise SiteCareError(prospect_refusal)
        identification_refusal: str | None = EmailSendingService(db).sender_identification_refusal(
            site.user_id, str(prospect.id)
        )
        if identification_refusal:
            raise SiteCareError(identification_refusal)
        email_log_id: int = await self._send(
            db, site, identity, message, prospect_id=prospect.id, is_transactional=False
        )
        contact_lock_service.record_contact(prospect, MODULE_KEY, now)
        site.last_email_log_id = email_log_id
        site.email_draft = None
        db.add(
            SiteCareSentMessage(
                user_id=site.user_id,
                site_id=site.id,
                email_log_id=email_log_id,
                kind=FOLLOW_UP,
                subject=message.subject,
                body_text="\n\n".join(message.paragraphs),
                with_page_link=self.page_url(site) in "\n".join(message.paragraphs),
                sent_at=now,
            )
        )
        db.commit()
        activity_log_service.record(
            category=ACTIVITY_CATEGORY,
            action="follow_up_sent",
            title=f"Relance envoyée à {site.business_name}",
            detail=message.subject,
            user_id=site.user_id,
            entity_type="site_care_site",
            entity_id=site.id,
        )

    def cancel_scheduled_follow_up(self, db: Session, site: SiteCareSite) -> None:
        """
        Call off the follow-up planned for a site.

        Args:
            db: Active database session.
            site: The site.

        Raises:
            SiteCareError: No follow-up is waiting for its time; the reason is in French.
        """
        planned: ScheduledEmail | None = scheduled_email_service.pending_module_email(
            db, user_id=site.user_id, module_key=MODULE_KEY, record_key=f"{site.id}{_FOLLOW_UP_RECORD_SUFFIX}"
        )
        if planned is None or not scheduled_email_service.cancel(db, site.user_id, planned.id):
            raise SiteCareError("Aucune relance n’attend de partir pour ce site.")

    async def send_planned_email(self, db: Session, *, user_id: int, record_key: str, subject: str, body: str) -> str:
        """
        Send an email the owner planned for a site, now that its time has come, with every rule of a send.

        Args:
            db: Active database session.
            user_id: The owner.
            record_key: What was planned: the site's id for its first message, followed by « :follow-up » for its
                follow-up.
            subject: The subject the owner validated.
            body: The text the owner validated, paragraphs separated by a blank line.

        Returns:
            What left, in French.

        Raises:
            SiteCareError: The email cannot leave; the reason is in French.
        """
        site_key: str = record_key.removesuffix(_FOLLOW_UP_RECORD_SUFFIX)
        if not site_key.isdigit():
            raise SiteCareError("Ce mail ne correspond à aucun site.")
        if site_key == record_key:
            return await self.send_planned_first_message(
                db, user_id=user_id, site_id=int(site_key), subject=subject, body=body
            )
        site: SiteCareSite | None = site_service.get(db, user_id, int(site_key))
        if site is None:
            raise SiteCareError("Ce site n’est plus dans vos prospects.")
        await self.send_follow_up(db, site, OutgoingMessage.of_text(subject, body))
        return f"Relance envoyée à {site.email}"

    async def send_or_schedule_first_message(
        self,
        db: Session,
        site: SiteCareSite,
        settings: OwnerSettings,
        *,
        with_page_link: bool,
        subject: str | None,
        body: str | None,
        send_at: datetime | None,
    ) -> None:
        """
        Send the first message of a site now, or plan it for later; a planned email stays kept as it will leave.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.
            with_page_link: Whether the module's own message carries the link of the page prepared for the prospect.
            subject: The subject of a message written elsewhere and read again by the owner, None for the module's own.
            body: Its text, paragraphs separated by a blank line; it leaves as it is.
            send_at: When to send it (naive UTC), None to send it now.

        Raises:
            SiteCareError: The message cannot leave, or not at that time; the reason is in French.
        """
        await self.refuse_a_missing_mailbox(db, site, settings)
        message: OutgoingMessage | None = None
        has_page_link: bool = with_page_link
        if subject is not None and body is not None:
            message = OutgoingMessage.of_text(subject, body)
            has_page_link = self.page_url(site) in body
        if send_at is None:
            await self.send_first_message(db, site, settings, with_page_link=has_page_link, message=message)
        else:
            if message is not None and self._has_forgotten_its_kept_email(site):
                raise SiteCareError(self.OUTDATED_MESSAGE_REFUSAL)
            planned_message: OutgoingMessage | None = message or self.writer_for(site, settings).first_message(
                with_page_link=has_page_link
            )
            if planned_message is None:
                raise SiteCareError("Rien à écrire pour ce site.")
            self.schedule_first_message(db, site, settings, planned_message, send_at)
            site.email_draft = {
                **(site.email_draft or {"is_written_by_model": False}),
                "subject": planned_message.subject,
                "body": "\n\n".join(planned_message.paragraphs),
            }
            db.commit()
            await self.prepare_proof(db, site, settings)

    def schedule_first_message(
        self, db: Session, site: SiteCareSite, settings: OwnerSettings, message: OutgoingMessage, send_at: datetime
    ) -> str:
        """
        Plan the first message of a site, as the owner validated it, for the core to send at a later time.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.
            message: The message to send as it is.
            send_at: When to send it.

        Returns:
            What was planned, in French (« Mail à contact@… programmé pour lundi 30 novembre à 9 h »).

        Raises:
            SiteCareError: The message cannot leave, or not at that time; the reason is in French.
        """
        refusal: str | None = self.first_message_refusal(db, site, settings)
        if refusal is not None:
            raise SiteCareError(refusal)
        if not message.paragraphs or not site.email:
            raise SiteCareError("Rien à écrire pour ce site.")
        if unsubscribe_service.is_unsubscribed(db, site.email):
            raise SiteCareError(f"{site.email} s’est désabonné : plus aucun message ne part vers cette adresse.")
        try:
            planned: ScheduledEmail = scheduled_email_service.schedule_module_email(
                db,
                user_id=site.user_id,
                module_key=MODULE_KEY,
                record_key=str(site.id),
                recipient_email=site.email,
                subject=message.subject,
                body_text="\n\n".join(message.paragraphs),
                scheduled_at=send_at,
            )
        except ScheduledEmailError as error:
            raise SiteCareError(str(error)) from error
        return f"Mail à {site.email} programmé pour {scheduled_email_service.send_time_label(planned.scheduled_at)}"

    async def send_planned_first_message(
        self, db: Session, *, user_id: int, site_id: int, subject: str, body: str
    ) -> str:
        """
        Send the first message the owner planned for a site, now that its time has come, with every rule of a send.

        Args:
            db: Active database session.
            user_id: The owner.
            site_id: The site.
            subject: The subject the owner validated.
            body: The text the owner validated, paragraphs separated by a blank line.

        Returns:
            What left, in French.

        Raises:
            SiteCareError: The message cannot leave; the reason is in French.
        """
        site: SiteCareSite | None = site_service.get(db, user_id, site_id)
        if site is None:
            raise SiteCareError("Ce site n’est plus dans vos prospects.")
        await self.send_first_message(
            db,
            site,
            owner_settings_service.get(db, user_id),
            with_page_link=self.page_url(site) in body,
            message=OutgoingMessage.of_text(subject, body),
            proof_patience=self.PLANNED_PROOF_PATIENCE,
        )
        return f"Mail envoyé à {site.email}"

    def cancel_scheduled_first_message(self, db: Session, site: SiteCareSite) -> None:
        """
        Call off the first message planned for a site.

        Args:
            db: Active database session.
            site: The site.

        Raises:
            SiteCareError: No message is waiting for its time; the reason is in French.
        """
        planned: ScheduledEmail | None = scheduled_email_service.pending_module_email(
            db, user_id=site.user_id, module_key=MODULE_KEY, record_key=str(site.id)
        )
        if planned is None or not scheduled_email_service.cancel(db, site.user_id, planned.id):
            raise SiteCareError("Aucun mail n’attend de partir pour ce site.")

    async def refuse_a_typed_address_without_mail_server(self, db: Session, email: str) -> None:
        """
        Refuse an address typed by hand whose domain receives no mail, before it takes the place of the site's address.

        Its mail server is not asked about the mailbox here: it can take its time to answer, and the send asks it. The
        database connection is given back while the domain is looked up.

        Args:
            db: Active database session.
            email: The text typed; an empty one removes the site's address and is never refused.

        Raises:
            SiteCareError: The text is not an email address, or its domain receives no mail; the reason is in French.
        """
        typed_email: str = site_service.cleaned_email(email)
        if not typed_email:
            return
        db.commit()
        if not await EmailDomainCheck().receives_mail(typed_email):
            raise SiteCareError(self.NO_MAIL_SERVER_REFUSAL.format(email=typed_email))

    async def reopen_sites_whose_first_message_did_not_arrive(self) -> int:
        """
        Count as never written each site whose last email is a first message that did not arrive, and tell its owner
        of the ones its address refused.

        The owner gets the link of the site's sheet, as a site without an address shows in no list; the push takes
        the tag of the core's about the bounce, and replaces it on the phone. A bounce older than
        :attr:`TOLD_BOUNCE_MAX_AGE` is not told: the first check after a stop counts the old ones in silence. A push
        that fails is logged and leaves the others their turn: its site is not checked again.

        Returns:
            How many sites count as never written again.
        """
        reopened_sites: list[ReopenedSite] = await asyncio.to_thread(
            self._reopen_sites_whose_first_message_did_not_arrive
        )
        told_since: datetime = naive_utc_now() - self.TOLD_BOUNCE_MAX_AGE
        for reopened in reopened_sites:
            if reopened.bounced_at is None or reopened.bounced_at < told_since:
                continue
            try:
                await notification_service.notify_module_event(
                    user_id=reopened.user_id,
                    category=MODULE_KEY,
                    level="warning",
                    title=reopened.business_name,
                    body=f"{NOTIFICATION_TAG} · n’a pas reçu le premier mail : son adresse l’a refusé",
                    url=f"/dashboard/site-care/sites/{reopened.site_id}",
                    tag=f"email-{reopened.email_log_id}",
                    payload={"kind": "bounced", "site_id": reopened.site_id},
                )
            except Exception:
                logger.warning("[SiteCare] could not tell the bounce of site %s", reopened.site_id, exc_info=True)
        return len(reopened_sites)

    def _reopen_sites_whose_first_message_did_not_arrive(self) -> list[ReopenedSite]:
        """
        Count as never written each site whose last email is a first message its address refused or the provider
        failed to send.

        The business never received it, so nothing of that message stays: the follow-up planned after it is called off
        and the openings of its page are forgotten. An address that refused it is refused for the site for good, as a
        mailbox its server calls unknown before sending, and taken off the site while it is still its own: another
        address found or typed takes its place. An address the provider failed to write to stays. A first message can
        then leave again. A message answered by the time of the check stays written.

        Returns:
            The sites counted as never written again.
        """
        with SessionLocal() as db:
            not_arrived: Sequence[Row[tuple[SiteCareSite, int, str, str, datetime | None]]] = db.execute(
                select(SiteCareSite, EmailLog.id, EmailLog.recipient_email, EmailLog.status, EmailLog.bounced_at)
                .join(SiteCareSentMessage, SiteCareSentMessage.email_log_id == SiteCareSite.last_email_log_id)
                .join(EmailLog, EmailLog.id == SiteCareSite.last_email_log_id)
                .where(
                    SiteCareSite.written_at.is_not(None),
                    SiteCareSentMessage.kind == FIRST_MESSAGE,
                    EmailLog.status.in_((EmailStatus.BOUNCED.value, EmailStatus.FAILED.value)),
                )
            ).all()
            reopened_sites: list[ReopenedSite] = []
            for site, email_log_id, recipient_email, status, bounced_at in not_arrived:
                reopened_sites.append(
                    ReopenedSite(
                        site_id=site.id,
                        user_id=site.user_id,
                        business_name=site.business_name,
                        email_log_id=email_log_id,
                        bounced_at=bounced_at,
                    )
                )
                if status == EmailStatus.BOUNCED.value:
                    site.refused_emails = [*(site.refused_emails or []), recipient_email]
                    if site.email is not None and site.email.lower() == recipient_email.lower():
                        site.email, site.email_source = None, None
                site.written_at, site.first_message_page = None, None
                site.page_opened_at, site.page_last_opened_at, site.page_open_count = None, None, 0
                planned_follow_up: ScheduledEmail | None = scheduled_email_service.pending_module_email(
                    db, user_id=site.user_id, module_key=MODULE_KEY, record_key=f"{site.id}{_FOLLOW_UP_RECORD_SUFFIX}"
                )
                if planned_follow_up is not None:
                    scheduled_email_service.cancel(db, site.user_id, planned_follow_up.id)
            db.commit()
        return reopened_sites

    async def refuse_a_missing_mailbox(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> None:
        """
        Refuse a first message to an address whose domain receives no mail, or whose server calls the mailbox unknown.

        A site whose message is refused anyway is not asked about. The database connection is given back while
        the server answers. A refused address is taken off the site, which then waits for another one. An address the
        server calls unknown is never taken again for the site; a domain without mail is checked again by each search,
        as its name servers may be failing only for a while.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.

        Raises:
            SiteCareError: The domain receives no mail, or the server says the mailbox does not exist; the reason is
                in French.
        """
        recipient_email: str | None = site.email
        if not recipient_email or self.first_message_refusal(db, site, settings) is not None:
            return
        db.commit()
        if not await EmailDomainCheck().receives_mail(recipient_email):
            refusal: str = self.NO_MAIL_SERVER_REFUSAL
        elif await mailbox_check.is_missing(recipient_email):
            refusal = self.MISSING_MAILBOX_REFUSAL
            site.refused_emails = [*(site.refused_emails or []), recipient_email]
        else:
            return
        site.email, site.email_source = None, None
        db.commit()
        raise SiteCareError(refusal.format(email=recipient_email))

    async def send_first_message(
        self,
        db: Session,
        site: SiteCareSite,
        settings: OwnerSettings,
        *,
        with_page_link: bool,
        message: OutgoingMessage | None = None,
        message_written_since: datetime | None = None,
        proof_patience: timedelta | None = None,
    ) -> None:
        """
        Send the first message about a site to its business; the email kept for the site is then forgotten.

        A site whose check is older than a first message trusts is read again first, and a message written before a
        check took a point off the sheet does not leave.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.
            with_page_link: Whether the message carries the link of the page prepared for the owner.
            message: The message to send as it is (written from a notification and read again), None for the module's
                own wording.
            message_written_since: A moment the message is known to be written after (when a notification's email
                was written, else when the notification was raised), None when the message is the email kept for
                the site.
            proof_patience: How long to wait for the photograph of the proof when the page lacks it, the time a
                screen can wait when omitted.

        Raises:
            SiteCareError: The message cannot leave; the reason is in French, ready to be shown.
        """
        refusal: str | None = self.first_message_refusal(db, site, settings)
        if refusal is not None:
            raise SiteCareError(refusal)
        if message is not None:
            is_written_before_a_point_was_lost: bool = (
                self._has_forgotten_its_kept_email(site)
                if message_written_since is None
                else self._has_lost_a_told_point_since(site, message_written_since)
            )
            if is_written_before_a_point_was_lost:
                raise SiteCareError(self.OUTDATED_MESSAGE_REFUSAL)
        await self._require_recent_check(db, site, settings)
        if message is None:
            message = self.writer_for(site, settings).first_message(with_page_link=with_page_link)
        if message is None or not message.paragraphs or not site.email:
            raise SiteCareError("Rien à écrire pour ce site.")
        if self.page_url(site) in "\n".join(message.paragraphs):
            await self._require_proof(db, site, settings, proof_patience or self.PROOF_PATIENCE)
            refusal = self.first_message_refusal(db, site, settings)
            if refusal is not None:
                raise SiteCareError(refusal)
        identity: SendingIdentity = self._sending_identity(db, site.user_id)
        if unsubscribe_service.is_unsubscribed(db, site.email):
            raise SiteCareError(f"{site.email} s’est désabonné : plus aucun message ne part vers cette adresse.")
        prospect: ProspectDB = await self._prospect_of(db, site)
        now: datetime = naive_utc_now()
        prospect_refusal: str | None = self._prospect_refusal(prospect, site.email, now)
        if prospect_refusal is not None:
            raise SiteCareError(prospect_refusal)
        sending: EmailSendingService = EmailSendingService(db)
        identification_refusal: str | None = sending.sender_identification_refusal(site.user_id, str(prospect.id))
        if identification_refusal:
            raise SiteCareError(identification_refusal)

        email_log_id: int = await self._send(
            db, site, identity, message, prospect_id=prospect.id, is_transactional=False
        )
        contact_lock_service.record_contact(prospect, MODULE_KEY, now)
        site.written_at = now
        site.last_email_log_id = email_log_id
        site.email_draft = None
        site.first_message_page = self._page_to_keep(db, site, settings)
        db.add(
            SiteCareSentMessage(
                user_id=site.user_id,
                site_id=site.id,
                email_log_id=email_log_id,
                kind=FIRST_MESSAGE,
                subject=message.subject,
                body_text="\n\n".join(message.paragraphs),
                with_page_link=with_page_link,
                sent_at=now,
            )
        )
        db.commit()
        await self._keep_proof_photo(db, site)
        self._hold_back_campaigns(db, prospect.id)
        activity_log_service.record(
            category=ACTIVITY_CATEGORY,
            action="first_message_sent",
            title=f"Message envoyé à {site.business_name}",
            detail=message.subject,
            user_id=site.user_id,
            entity_type="site_care_site",
            entity_id=site.id,
        )

    async def send_monthly_report(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> datetime:
        """
        Send a client his monthly report.

        Args:
            db: Active database session.
            site: The client's site.
            settings: The owner's settings.

        Returns:
            When the report left.

        Raises:
            SiteCareError: The report cannot leave; the reason is in French.
        """
        if not site.email:
            raise SiteCareError("Pas d’adresse e-mail pour ce client.")
        identity: SendingIdentity = self._sending_identity(db, site.user_id)
        message: OutgoingMessage = self.writer_for(site, settings).monthly_report(site.checked_at)
        email_log_id: int = await self._send(
            db, site, identity, message, prospect_id=site.prospect_id, is_transactional=True
        )
        now: datetime = naive_utc_now()
        db.add(
            SiteCareSentMessage(
                user_id=site.user_id,
                site_id=site.id,
                email_log_id=email_log_id,
                kind=MONTHLY_REPORT,
                subject=message.subject,
                sent_at=now,
            )
        )
        db.commit()
        return now

    @staticmethod
    def reply_address(db: Session, site: SiteCareSite) -> str | None:
        """
        Where the page's « Me répondre » button writes to.

        Args:
            db: Active database session.
            site: The site the page is about.

        Returns:
            The reply address of the message that was sent (the answer then lands in the conversation), else the
            sender's own address; None when the owner has no sender yet.
        """
        if site.last_email_log_id is not None and db.get(EmailLog, site.last_email_log_id) is not None:
            return reply_capture_service.reply_address_for_log(site.last_email_log_id)
        try:
            return resolve_sending_identity(db, site.user_id).from_email
        except SendingNotConfiguredError:
            return None

    @staticmethod
    def sender_email(db: Session, user_id: int) -> str | None:
        """The address the owner's messages leave from, None while sending is not configured."""
        try:
            return resolve_sending_identity(db, user_id).from_email
        except SendingNotConfiguredError:
            return None

    async def _send(
        self,
        db: Session,
        site: SiteCareSite,
        identity: SendingIdentity,
        message: OutgoingMessage,
        *,
        prospect_id: int | None,
        is_transactional: bool,
    ) -> int:
        """
        Hand a message to the core's send path, signed like every email of the owner.

        Returns:
            The id of the core's email log.

        Raises:
            SiteCareError: The provider refused the message.
        """
        copy_to: str | None = inbox_copy_address(identity)
        try:
            result: dict = await EmailSendingService(db).send_via_user_identity(
                user_id=site.user_id,
                recipient_email=site.email or "",
                subject=message.subject,
                body_html=message.body_html + render_default_signature_html(db, site.user_id),
                recipient_name=site.business_name,
                prospect_id=str(prospect_id) if prospect_id is not None else None,
                bcc=[copy_to] if copy_to else None,
                is_transactional=is_transactional,
            )
        except Exception as exc:
            logger.warning("[SiteCare] message to site %s refused before sending: %s", site.id, exc)
            raise SiteCareError(f"Le message n’est pas parti : {exc}") from exc
        if not result.get("success") or result.get("email_log_id") is None:
            raise SiteCareError(f"Le message n’est pas parti : {result.get('error') or 'erreur inconnue'}")
        return int(result["email_log_id"])

    @staticmethod
    def _sent_message(db: Session, site: SiteCareSite, kind: str) -> SiteCareSentMessage | None:
        """The latest message of one kind that left about a site, None when none did."""
        return (
            db.execute(
                select(SiteCareSentMessage)
                .where(SiteCareSentMessage.site_id == site.id, SiteCareSentMessage.kind == kind)
                .order_by(SiteCareSentMessage.sent_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )

    @staticmethod
    def _sending_identity(db: Session, user_id: int) -> SendingIdentity:
        """The owner's sender, or the reason he has none yet."""
        try:
            return resolve_sending_identity(db, user_id)
        except SendingNotConfiguredError as exc:
            raise SiteCareError(str(exc)) from exc

    @staticmethod
    def _prospect_refusal(prospect: ProspectDB, email: str, now: datetime) -> str | None:
        """Why the core forbids writing to a prospect, None when it allows it."""
        if prospect.do_not_contact:
            return "Ce prospect a demandé à ne plus être contacté."
        if prospect.is_dismissed:
            return "Ce prospect est écarté."
        if prospect.email_undeliverable and (prospect.email or "").lower() == email.lower():
            return "Son adresse e-mail est en erreur : les messages n’y arrivent pas."
        if contact_lock_service.is_locked_for_module(prospect, MODULE_KEY, now):
            locked_until: datetime | None = contact_lock_service.locked_until(prospect, now)
            module_label: str = contact_lock_service.module_label(prospect.contacted_by_module)
            until: str = f" jusqu’au {FrenchDates.day(locked_until.date())}" if locked_until else ""
            return f"Déjà contacté par le module {module_label} : on ne lui écrit pas{until}."
        return None

    async def _prospect_of(self, db: Session, site: SiteCareSite) -> ProspectDB:
        """
        The core prospect of a site's business, created the first time the business is written to.

        A business that comes from a core search is kept there by hand, the core's own way of turning a discarded
        candidate into a prospect; one the core already knows is reused.

        Raises:
            SiteCareError: The core refused to make it a prospect.
        """
        if site.prospect_id is None:
            candidate: ProspectSearchCandidate | None = (
                db.get(ProspectSearchCandidate, site.candidate_id) if site.candidate_id else None
            )
            site.prospect_id = (
                await self._keep_candidate(db, site.user_id, candidate)
                if candidate is not None
                else await self._create_prospect(db, site)
            )
            db.commit()
        prospect: ProspectDB | None = db.get(ProspectDB, site.prospect_id)
        if prospect is None:
            raise SiteCareError("Ce prospect n’existe plus dans la base.")
        if site.email and (prospect.email or "").lower() != site.email.lower():
            set_prospect_emails(prospect, [site.email, *(prospect.emails or [])])
            db.commit()
        return prospect

    @staticmethod
    async def _keep_candidate(db: Session, user_id: int, candidate: ProspectSearchCandidate) -> int:
        """Make a discarded candidate a prospect through the core's search, or reuse the prospect it already is."""
        if candidate.prospect_id is None:
            try:
                await prospect_search_service.keep_candidate(db, user_id, candidate.search_id, candidate.id)
            except ProspectSearchError as exc:
                db.refresh(candidate)
                if candidate.prospect_id is None:
                    raise SiteCareError(str(exc)) from exc
            db.refresh(candidate)
        if candidate.prospect_id is None:
            raise SiteCareError("Le prospect n’a pas pu être créé.")
        return int(candidate.prospect_id)

    @staticmethod
    async def _create_prospect(db: Session, site: SiteCareSite) -> int:
        """Create the prospect of a site that no core search found (added by hand)."""
        created = await prospect_service.create_prospect(
            db=db,
            prospect=ProspectCreate(
                name=site.business_name,
                city=site.city,
                country=site.country,
                phone=site.phone,
                email=site.email,
                website=site.website,
                website_status=WebsiteStatus.LIVE,
                google_maps_url=site.google_maps_url,
                google_rating=site.google_rating,
                google_reviews_count=site.google_reviews_count,
                category=TradeCatalog.resolve(site.trade or "entreprise").prospect_category,
                source=Source.MANUAL,
                confidence=3,
            ),
            user_id=site.user_id,
            organization_id=organization_service.user_org_id(db, site.user_id),
        )
        return int(created.id)

    @staticmethod
    def _hold_back_campaigns(db: Session, prospect_id: int) -> None:
        """A message by hand supersedes the campaigns: hold back the pending sends of this prospect."""
        try:
            CampaignQueueService(db).skip_pending_for_prospect(prospect_id, label="Contacté par Entretien de sites")
        except Exception:
            logger.warning("[SiteCare] could not hold back campaign sends of prospect %s", prospect_id, exc_info=True)


send_service = SendService()
