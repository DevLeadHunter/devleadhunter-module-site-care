"""Builds what the routes return about sites: every label of the list and of a sheet is written here."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.product_modules.notification_detail import NotificationProblemView
from enums.email_status import EmailStatus
from models.email_log import EmailLog
from models.email_reply import EmailReply
from models.prospect_db import ProspectDB
from models.scheduled_email import ScheduledEmail
from schemas.notification import NotificationScreenshotOut, NotificationScreenshotsOut
from services.case_screenshots_service import case_screenshots_service
from services.conversation_service import html_to_text, reply_display_text
from services.prospect_search.trade_catalog import TradeCatalog
from services.scheduled_email_service import scheduled_email_service

from devleadhunter_site_care import MODULE_KEY
from devleadhunter_site_care.catalog import (
    CORRECTION_BY_KEY,
    KIND_LABELS,
    KIND_TONES,
    IssueKind,
    PointKey,
    SiteStatus,
    SiteTab,
)
from devleadhunter_site_care.models.care_plan import SiteCarePlan
from devleadhunter_site_care.models.sent_message import SiteCareSentMessage
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.schemas.site import (
    CarePlanBrief,
    ContactStage,
    EvidenceView,
    MessageView,
    OfferLineView,
    SentMessageView,
    SheetMail,
    SheetReply,
    SiteCounts,
    SiteDetail,
    SiteLead,
    SiteListItem,
    SiteListResponse,
    SiteMatch,
    SiteMatchesResponse,
    SitePointView,
    SiteProof,
    SiteState,
    TimelineStep,
    TradeOption,
)
from devleadhunter_site_care.services.address_doubt_wording import AddressDoubtWording
from devleadhunter_site_care.services.care_plan_service import care_plan_service
from devleadhunter_site_care.services.owner_clock import OwnerClock
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings
from devleadhunter_site_care.services.send_service import (
    FIRST_MESSAGE,
    FOLLOW_UP,
    MONTHLY_REPORT,
    PlannedEmails,
    send_service,
)
from devleadhunter_site_care.services.site_evidence import SiteEvidence
from devleadhunter_site_care.services.site_lists import ContactedSite, site_lists
from devleadhunter_site_care.services.site_message import Money, OutgoingMessage, SheetLines, SiteMessageWriter
from devleadhunter_site_care.services.site_points import SitePoint
from devleadhunter_site_care.services.site_service import SiteListing, site_service
from devleadhunter_site_care.services.site_summary import SiteSummarizer, SiteSummary

_SHORT_MONTHS: tuple[str, ...] = (
    "janv.",
    "févr.",
    "mars",
    "avr.",
    "mai",
    "juin",
    "juil.",
    "août",
    "sept.",
    "oct.",
    "nov.",
    "déc.",
)
_UNREACHABLE_TEXT: str = (
    "L’adresse du site ne mène plus nulle part. C’est peut-être un prospect pour le module Sites web."
)
_UNREADABLE_TEXT: str = "Le site n’a pas pu être lu automatiquement. Il faut l’ouvrir à la main pour le regarder."
_EMAIL_SOURCE_LABELS: dict[str, str] = {
    "listing": "Trouvée dans la fiche de l’entreprise",
    "site": "Trouvée sur son site",
    "facebook": "Trouvée sur sa page Facebook",
    "search": "Trouvée par une recherche sur Internet",
    "manual": "Saisie à la main",
}
_NAMES_KEEPING_THEIR_CAPITAL: frozenset[str] = frozenset(
    {"Google", "Facebook", "Internet", "Joomla", "Drupal", "Wix", "Shopify", "Magento", "Apache", "Nginx"}
)
_SENT_KIND_LABELS: dict[str, str] = {
    FIRST_MESSAGE: "Premier message",
    FOLLOW_UP: "Relance",
    MONTHLY_REPORT: "Rapport du mois",
}
_EMAIL_STATUS_LABELS: dict[str, str] = {
    EmailStatus.PENDING.value: "En cours d’envoi",
    EmailStatus.SENDING.value: "En cours d’envoi",
    EmailStatus.SENT.value: "Envoyé",
    EmailStatus.DELIVERED.value: "Reçu",
    EmailStatus.DELIVERY_DELAYED.value: "Retardé",
    EmailStatus.OPENED.value: "Ouvert",
    EmailStatus.CLICKED.value: "Lien ouvert",
    EmailStatus.REPLIED.value: "A répondu",
    EmailStatus.BOUNCED.value: "Adresse en erreur",
    EmailStatus.FAILED.value: "Échec de l’envoi",
    EmailStatus.COMPLAINED.value: "Signalé comme spam",
    EmailStatus.SUPPRESSED.value: "Adresse bloquée",
}


class SiteViews:
    """Turns sites into the list's lines and the sheet."""

    def list_response(
        self, db: Session, listing: SiteListing, settings: OwnerSettings, *, watch_date_label: str | None = None
    ) -> SiteListResponse:
        """
        A page of the list as the dashboard shows it.

        Args:
            db: Active database session.
            listing: The page and the counts.
            settings: The owner's settings.
            watch_date_label: The date of the watch the page is narrowed to, None when it is not.

        Returns:
            The response of ``GET /site-care/sites``.
        """
        return SiteListResponse(
            counts=SiteCounts(
                total=listing.total_count,
                with_email=listing.with_email_count,
                to_fix=listing.to_fix_count,
                written=listing.written_count,
            ),
            summary_line=self._summary_line(listing),
            writing_queue_label=self._writing_queue_label(listing),
            watch_date_label=watch_date_label,
            tab_counts={tab.value: count for tab, count in listing.tab_counts.items()},
            trades=[TradeOption(key=key, label=TradeCatalog.resolve(key).label) for key in listing.trades],
            matching_count=listing.matching_count,
            sites=self.list_items(db, listing.sites, settings),
        )

    @staticmethod
    def matches_response(db: Session, user_id: int, sites: list[SiteCareSite]) -> SiteMatchesResponse:
        """
        The sites the search of the whole dashboard found, each saying whether it shows in « Contactés ».

        Args:
            db: Active database session.
            user_id: The owner.
            sites: The sites found, the most pressing first.

        Returns:
            The response of ``GET /site-care/sites/matching``.
        """
        planned: PlannedEmails = send_service.planned_emails(db, user_id)
        return SiteMatchesResponse(
            sites=[
                SiteMatch(
                    id=site.id,
                    business_name=site.business_name,
                    city=site.city,
                    phone=site.phone,
                    is_contacted=site.written_at is not None or site.id in planned.first_messages,
                )
                for site in sites
            ]
        )

    def list_items(self, db: Session, sites: list[SiteCareSite], settings: OwnerSettings) -> list[SiteListItem]:
        """
        The lines of some sites, in their order.

        Args:
            db: Active database session.
            sites: The sites.
            settings: The owner's settings.

        Returns:
            One line per site, with where the owner stands with it.
        """
        replied_site_ids, blocked_site_ids = self._contact_marks(db, sites)
        cared_site_ids: set[int] = care_plan_service.active_site_ids(db, [site.id for site in sites])
        return [
            self._list_item(
                site,
                site_service.summary_of(site, settings.writing_rules),
                settings,
                has_replied=site.id in replied_site_ids,
                is_blocked=site.id in blocked_site_ids,
                is_under_care=site.id in cared_site_ids,
            )
            for site in sites
        ]

    def detail(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> SiteDetail:
        """
        The sheet of a site.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.

        Returns:
            The response of the site routes.
        """
        summary: SiteSummary = site_service.summary_of(site, settings.writing_rules)
        replied_site_ids, blocked_site_ids = self._contact_marks(db, [site])
        plan: SiteCarePlan | None = care_plan_service.active_plan_of(db, site.id)
        item: SiteListItem = self._list_item(
            site,
            summary,
            settings,
            has_replied=site.id in replied_site_ids,
            is_blocked=site.id in blocked_site_ids,
            is_under_care=plan is not None,
        )
        writer: SiteMessageWriter = send_service.writer_for(site, settings)
        message: OutgoingMessage | None = writer.first_message(with_page_link=False)
        with_link: OutgoingMessage | None = writer.first_message(with_page_link=True)
        refusal: str | None = send_service.first_message_refusal(db, site, settings)
        contacted: ContactedSite = site_lists.contacted_site(db, site)
        stage: ContactStage = self._stage(site, contacted)
        now: datetime = naive_utc_now()
        return SiteDetail(
            **item.model_dump(),
            email_source_label=_EMAIL_SOURCE_LABELS.get(site.email_source or "") if site.email else None,
            phone=site.phone,
            google_rating=site.google_rating,
            google_reviews_count=site.google_reviews_count,
            google_maps_url=site.google_maps_url,
            unread_text=self._review_text(site),
            fixes=[self._point_view(point, is_watched=False) for point in summary.fixes],
            watches=[self._point_view(point, is_watched=True) for point in summary.watches],
            good_points=SheetLines.good_points(summary),
            good_line=SheetLines.good_line(summary),
            hidden_line=SheetLines.hidden_line(summary),
            evidence=[
                EvidenceView(title=proof.title, items=proof.items) for proof in SiteEvidence.of(site, summary.lead)
            ],
            offer=[
                OfferLineView(label=line.label, price_label=Money.label(line.price_cents))
                for line in SiteSummarizer.offer_lines(summary.corrections, settings.prices)
            ],
            monthly_label=f"{Money.euros(settings.monthly_price_cents)} par mois",
            message=(
                MessageView(
                    subject=message.subject,
                    paragraphs=message.paragraphs,
                    paragraphs_with_link=with_link.paragraphs,
                )
                if message is not None and with_link is not None
                else None
            ),
            page_url=send_service.page_url(site) if summary.lead is not None else None,
            can_send=refusal is None,
            send_refusal=refusal,
            scheduled_message_label=send_service.scheduled_first_message_label(db, site),
            sent_messages=self._sent_messages(db, site),
            care_plan=(
                CarePlanBrief(id=plan.id, monthly_price_cents=plan.monthly_price_cents, started_at=plan.started_at)
                if plan is not None
                else None
            ),
            place_label=" · ".join(part for part in (item.trade_label, site.city) if part),
            title=self.heading_of(summary.lead, site),
            offer_label=(
                CORRECTION_BY_KEY[summary.correction_of(summary.lead)].label if summary.lead is not None else None
            ),
            stage=stage,
            timeline=self._timeline(contacted, now) if stage in ("scheduled", "contacted") else [],
            mails=self._mails(db, site, contacted) if stage in ("scheduled", "contacted") else [],
            replies=self._replies(db, site, now) if stage == "contacted" else [],
            can_follow_up=stage == "contacted" and send_service.follow_up_refusal(db, site) is None,
            scheduled_follow_up_label=(
                scheduled_email_service.send_time_label(contacted.planned_follow_up.scheduled_at)
                if contacted.planned_follow_up is not None
                else None
            ),
        )

    async def proof(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> SiteProof:
        """
        The photograph that proves what was seen on a hacked site, taken when the site has none yet.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.

        Returns:
            The response of ``GET /site-care/sites/{id}/proof``; ``none`` for a site that was not hacked.
        """
        lead: SitePoint | None = site_service.summary_of(site, settings.writing_rules).lead
        if lead is None or lead.key != PointKey.HACKED:
            return SiteProof(status="none")
        problem_view: NotificationProblemView | None = SiteEvidence.problem_view_of(lead)
        screenshots: NotificationScreenshotsOut = await case_screenshots_service.page_screenshots(
            db,
            user_id=site.user_id,
            module_key=MODULE_KEY,
            case_key=SiteEvidence.case_key(site),
            website_url=SiteEvidence.page_to_photograph(site, problem_view),
            problem_view=problem_view,
        )
        if screenshots.status == "failed":
            return SiteProof(status="failed")
        if screenshots.status != "ready":
            return SiteProof(status="pending")
        photograph: NotificationScreenshotOut | None = self._proof_photograph(screenshots.items)
        if photograph is None:
            return SiteProof(status="failed")
        caption: str | None = None
        if screenshots.taken_at is not None:
            caption = f"Photo prise {OwnerClock.past_moment(screenshots.taken_at, naive_utc_now())}"
        return SiteProof(
            status="ready", title=photograph.label, url=photograph.url, full_url=photograph.full_url, caption=caption
        )

    @staticmethod
    def _proof_photograph(photographs: list[NotificationScreenshotOut]) -> NotificationScreenshotOut | None:
        """The photograph of the problem, else the one of the page on a computer; None when there is neither."""
        for preferred_view in ("problem", "desktop"):
            for photograph in photographs:
                if photograph.view == preferred_view:
                    return photograph
        return None

    @staticmethod
    def heading_of(lead: SitePoint | None, site: SiteCareSite) -> str:
        """
        What was seen on a site, as one line: the heading of its sheet and the fact of its line in a list.

        Args:
            lead: The site's most pressing point, None when it has none.
            site: The site.

        Returns:
            « Liens cachés vers des sites de casino », « PHP 7.4, plus de correctif de sécurité depuis 2022 »; the
            site's address when nothing was seen.
        """
        if lead is None or not lead.sentence:
            return site.host
        if not lead.tech or lead.sentence.startswith(lead.tech):
            return lead.sentence
        first_word: str = lead.sentence.split(" ", 1)[0]
        is_plain_word: bool = first_word[:1].isupper() and first_word[1:] == first_word[1:].lower()
        sentence: str = (
            lead.sentence[:1].lower() + lead.sentence[1:]
            if is_plain_word and first_word not in _NAMES_KEEPING_THEIR_CAPITAL
            else lead.sentence
        )
        return f"{lead.tech}, {sentence}"

    @staticmethod
    def _stage(site: SiteCareSite, contacted: ContactedSite) -> ContactStage:
        """Where a site stands: to write to, its first email waiting for its time, written to, or none of these."""
        if site.written_at is not None:
            return "contacted"
        if contacted.planned_first_message is not None:
            return "scheduled"
        return "to_contact" if site_service.tab_of(site) == SiteTab.TO_WRITE else "other"

    @staticmethod
    def _when(moment: datetime, now: datetime) -> str:
        """« Samedi à 9 h »: when a step of the timeline happened."""
        return OwnerClock.capitalized(OwnerClock.past_moment(moment, now))

    def _timeline(self, contacted: ContactedSite, now: datetime) -> list[TimelineStep]:
        """What became of the emails of a site, the oldest step first."""
        site: SiteCareSite = contacted.site
        if site.written_at is None:
            planned: ScheduledEmail | None = contacted.planned_first_message
            if planned is None:
                return []
            return [
                TimelineStep(
                    label="Mail programmé",
                    when_label=OwnerClock.capitalized(scheduled_email_service.send_time_label(planned.scheduled_at)),
                    state="waiting",
                )
            ]
        first_log: EmailLog | None = contacted.first_log
        if first_log is not None and self._has_bounced(first_log):
            return [
                TimelineStep(label="Mail envoyé", when_label=self._when(site.written_at, now), state="done"),
                TimelineStep(label="Adresse en erreur", state="bad"),
            ]
        steps: list[TimelineStep] = []
        if first_log is not None and first_log.delivered_at is not None:
            steps.append(
                TimelineStep(label="Mail reçu", when_label=self._when(first_log.delivered_at, now), state="done")
            )
        else:
            steps.append(TimelineStep(label="Mail envoyé", when_label=self._when(site.written_at, now), state="done"))
        opened_at: datetime | None = contacted.link_opened_at
        if opened_at is not None:
            steps.append(TimelineStep(label="Lien ouvert", when_label=self._when(opened_at, now), state="done"))
        elif contacted.replied_at is None:
            steps.append(TimelineStep(label="Pas encore ouvert", state="waiting"))
        follow_up_log: EmailLog | None = contacted.follow_up_log
        if follow_up_log is not None:
            steps.append(
                TimelineStep(
                    label="Relance envoyée",
                    when_label=self._when(follow_up_log.sent_at or follow_up_log.created_at, now),
                    state="done",
                )
            )
            if self._has_bounced(follow_up_log):
                steps.append(TimelineStep(label="Adresse en erreur", state="bad"))
                return steps
        elif contacted.planned_follow_up is not None:
            steps.append(
                TimelineStep(
                    label="Relance programmée",
                    when_label=OwnerClock.capitalized(
                        scheduled_email_service.send_time_label(contacted.planned_follow_up.scheduled_at)
                    ),
                    state="waiting",
                )
            )
        if contacted.replied_at is not None:
            steps.append(
                TimelineStep(label="A répondu", when_label=self._when(contacted.replied_at, now), state="done")
            )
        elif opened_at is not None or follow_up_log is not None:
            steps.append(TimelineStep(label="Pas encore de réponse", state="waiting"))
        return steps

    @staticmethod
    def _has_bounced(log: EmailLog) -> bool:
        """Whether an address refused an email."""
        return log.bounced_at is not None or log.status == EmailStatus.BOUNCED.value

    @staticmethod
    def _mails(db: Session, site: SiteCareSite, contacted: ContactedSite) -> list[SheetMail]:
        """
        The emails of a site as they left or as they wait for their time: the first one, then its follow-up.

        A first email planned again after the one sent did not arrive shows in its place.
        """
        recipient: str = site.email or ""
        mails: list[SheetMail] = []
        sent_by_kind: dict[str, SiteCareSentMessage] = {
            sent.kind: sent
            for sent in db.execute(
                select(SiteCareSentMessage)
                .where(SiteCareSentMessage.site_id == site.id, SiteCareSentMessage.kind.in_((FIRST_MESSAGE, FOLLOW_UP)))
                .order_by(SiteCareSentMessage.sent_at)
            ).scalars()
        }
        for kind, label, log, planned in (
            (FIRST_MESSAGE, None, contacted.first_log, contacted.planned_first_message),
            (FOLLOW_UP, "Relance", contacted.follow_up_log, contacted.planned_follow_up),
        ):
            sent: SiteCareSentMessage | None = sent_by_kind.get(kind)
            if sent is not None and planned is None:
                body: str = sent.body_text or (html_to_text(log.body_html) if log is not None else "")
                mails.append(
                    SheetMail(
                        kind=kind,
                        label=label,
                        recipient_email=log.recipient_email if log is not None else recipient,
                        subject=sent.subject,
                        body=body,
                    )
                )
            elif planned is not None:
                mails.append(
                    SheetMail(
                        kind=kind,
                        label=label,
                        recipient_email=planned.recipient_email,
                        subject=planned.subject or "",
                        body=planned.body_text or "",
                    )
                )
        return mails

    def states_of(self, db: Session, sites: list[SiteCareSite]) -> dict[int, SiteState]:
        """
        Where the owner stands with each of several sites, read in three queries for all of them.

        Args:
            db: Active database session.
            sites: The sites.

        Returns:
            The state of each site, by site id.
        """
        replied_site_ids, blocked_site_ids = self._contact_marks(db, sites)
        cared_site_ids: set[int] = care_plan_service.active_site_ids(db, [site.id for site in sites])
        return {
            site.id: self._state(
                site,
                site_service.tab_of(site),
                has_replied=site.id in replied_site_ids,
                is_blocked=site.id in blocked_site_ids,
                is_under_care=site.id in cared_site_ids,
            )
            for site in sites
        }

    @staticmethod
    def trade_label_of(site: SiteCareSite) -> str:
        """The trade a site was searched for, in words; empty when unknown."""
        return TradeCatalog.resolve(site.trade).label if site.trade else ""

    @staticmethod
    def _summary_line(listing: SiteListing) -> str | None:
        """« 28 sites regardés de l’extérieur. 11 méritent un message, dont 1 site piraté. », None for an empty list."""
        if listing.total_count == 0:
            return None
        looked_at: str = (
            f"{listing.total_count} sites regardés de l’extérieur."
            if listing.total_count > 1
            else "1 site regardé de l’extérieur."
        )
        to_write_count: int = listing.to_write_count
        if to_write_count == 0:
            return f"{looked_at} Aucun n’attend de message pour le moment."
        to_write: str = f"{to_write_count} méritent un message" if to_write_count > 1 else "1 mérite un message"
        hacked_count: int = listing.hacked_to_write_count
        if hacked_count == 0:
            return f"{looked_at} {to_write}."
        hacked: str = f"{hacked_count} sites piratés" if hacked_count > 1 else "1 site piraté"
        return f"{looked_at} {to_write}, dont {hacked}."

    @staticmethod
    def _writing_queue_label(listing: SiteListing) -> str | None:
        """The label of the button that opens the sites to write one by one: « Traiter les 11 sites », None when none waits."""
        to_write_count: int = listing.to_write_count
        if to_write_count == 0:
            return None
        return f"Traiter les {to_write_count} sites" if to_write_count > 1 else "Traiter le site à écrire"

    @staticmethod
    def short_day(moment: datetime) -> str:
        """A day as the state badge writes it: « 9 nov. »."""
        return f"{moment.day} {_SHORT_MONTHS[moment.month - 1]}"

    def _list_item(
        self,
        site: SiteCareSite,
        summary: SiteSummary,
        settings: OwnerSettings,
        *,
        has_replied: bool,
        is_blocked: bool,
        is_under_care: bool,
    ) -> SiteListItem:
        """One line of the list."""
        tab: SiteTab = site_service.tab_of(site)
        return SiteListItem(
            id=site.id,
            business_name=site.business_name,
            trade_label=self.trade_label_of(site),
            city=site.city,
            country=site.country,
            domain=site.host,
            website=site.website,
            email=site.email,
            tab=tab.value,
            state=self._state(site, tab, has_replied=has_replied, is_blocked=is_blocked, is_under_care=is_under_care),
            lead=self._lead(site, summary),
            also=summary.also_line,
            price_label=self._price_label(summary, settings),
            checked_at=site.checked_at,
        )

    @staticmethod
    def _price_label(summary: SiteSummary, settings: OwnerSettings) -> str | None:
        """The price the first message names, None when the site has nothing worth a message."""
        if summary.lead is None or summary.status != SiteStatus.TO_WRITE:
            return None
        return Money.label(settings.price_of(summary.correction_of(summary.lead)))

    def _state(
        self, site: SiteCareSite, tab: SiteTab, *, has_replied: bool, is_blocked: bool, is_under_care: bool
    ) -> SiteState:
        """Where the owner stands with a site, the most telling state first."""
        if is_under_care:
            return SiteState(key="care", label="En suivi", tone="green")
        if is_blocked:
            return SiteState(key="do_not_contact", label="Ne plus contacter", tone="neutral")
        if has_replied:
            return SiteState(key="replied", label="A répondu", tone="violet")
        if site.written_at is not None:
            return SiteState(key="written", label=f"Écrit le {self.short_day(site.written_at)}", tone="neutral")
        if tab == SiteTab.REVIEW:
            return SiteState(key="review", label="À revoir", tone="amber")
        if tab == SiteTab.NOTHING:
            return SiteState(key="nothing", label="Rien à faire", tone="neutral")
        if tab == SiteTab.NO_EMAIL:
            return SiteState(key="no_email", label="Sans email", tone="neutral")
        return SiteState(key="to_write", label="À écrire", tone="ink")

    @staticmethod
    def _lead(site: SiteCareSite, summary: SiteSummary) -> SiteLead:
        """The tag and the sentence of a line."""
        if site.status == SiteStatus.UNREACHABLE.value:
            return SiteViews._review_lead("Le site ne répond plus")
        if site.status == SiteStatus.UNREADABLE.value:
            return SiteViews._review_lead("Le site n’a pas pu être lu automatiquement")
        if site.status == SiteStatus.DOUBTFUL_ADDRESS.value:
            return SiteViews._review_lead(AddressDoubtWording.list_line_of(site))
        lead: SitePoint | None = summary.lead
        if lead is None or lead.kind is None:
            return SiteLead(
                kind=IssueKind.OK.value,
                kind_label=KIND_LABELS[IssueKind.OK],
                tone=KIND_TONES[IssueKind.OK],
                sentence="Tout ce qui se voit de l’extérieur est bon",
            )
        return SiteLead(
            kind=lead.kind.value,
            kind_label=KIND_LABELS[lead.kind],
            tone=KIND_TONES[lead.kind],
            tech=lead.tech or None,
            sentence=lead.sentence,
        )

    @staticmethod
    def _review_lead(sentence: str) -> SiteLead:
        """The tag and the sentence of a site that waits for a look by hand."""
        return SiteLead(
            kind=IssueKind.REVIEW.value,
            kind_label=KIND_LABELS[IssueKind.REVIEW],
            tone=KIND_TONES[IssueKind.REVIEW],
            sentence=sentence,
        )

    @staticmethod
    def _point_view(point: SitePoint, *, is_watched: bool) -> SitePointView:
        """A point of the sheet; a point to watch keeps a quiet tag."""
        kind: IssueKind = point.kind or IssueKind.REVIEW
        return SitePointView(
            key=point.key.value,
            kind=kind.value,
            kind_label=KIND_LABELS[kind],
            tone=KIND_TONES[IssueKind.REVIEW] if is_watched else KIND_TONES[kind],
            tech=point.tech or None,
            fact=point.fact,
        )

    @staticmethod
    def _review_text(site: SiteCareSite) -> str | None:
        """What the sheet says of a site that waits for a look by hand: not read, or showing gambling openly."""
        if site.status == SiteStatus.UNREACHABLE.value:
            return _UNREACHABLE_TEXT
        if site.status == SiteStatus.DOUBTFUL_ADDRESS.value:
            return AddressDoubtWording.sheet_text_of(site)
        return _UNREADABLE_TEXT if site.status == SiteStatus.UNREADABLE.value else None

    @staticmethod
    def _contact_marks(db: Session, sites: list[SiteCareSite]) -> tuple[set[int], set[int]]:
        """
        Which sites answered, and which the core forbids writing to, read in two queries for a whole page.

        Returns:
            The ids of the sites one of whose messages got a reply, and of those whose prospect asked not to be
            contacted.
        """
        prospect_ids: dict[int, int] = {site.prospect_id: site.id for site in sites if site.prospect_id is not None}
        replied: set[int] = send_service.replied_site_ids(
            db, [site.id for site in sites if site.written_at is not None]
        )
        blocked: set[int] = set()
        if prospect_ids:
            blocked = {
                prospect_ids[prospect_id]
                for prospect_id in db.execute(
                    select(ProspectDB.id).where(
                        ProspectDB.id.in_(list(prospect_ids)), ProspectDB.do_not_contact.is_(True)
                    )
                ).scalars()
            }
        return replied, blocked

    def _replies(self, db: Session, site: SiteCareSite, now: datetime) -> list[SheetReply]:
        """What the business wrote back to the emails about its site, the oldest first, automatic answers left out."""
        replies = db.execute(
            select(EmailReply)
            .join(SiteCareSentMessage, SiteCareSentMessage.email_log_id == EmailReply.email_log_id)
            .where(SiteCareSentMessage.site_id == site.id, EmailReply.is_auto_reply.is_(False))
            .order_by(EmailReply.received_at, EmailReply.id)
        ).scalars()
        return [
            SheetReply(label=f"Réponse · {self._when(reply.received_at or reply.created_at, now)}", text=text)
            for reply in replies
            if (text := reply_display_text(reply))
        ]

    @staticmethod
    def _sent_messages(db: Session, site: SiteCareSite) -> list[SentMessageView]:
        """The messages that left about a site, the latest first, with what became of each."""
        rows = db.execute(
            select(SiteCareSentMessage, EmailLog.status)
            .outerjoin(EmailLog, EmailLog.id == SiteCareSentMessage.email_log_id)
            .where(SiteCareSentMessage.site_id == site.id)
            .order_by(SiteCareSentMessage.sent_at.desc())
        ).all()
        return [
            SentMessageView(
                kind=sent.kind,
                kind_label=_SENT_KIND_LABELS.get(sent.kind, "Message"),
                subject=sent.subject,
                sent_at=sent.sent_at,
                status_label=_EMAIL_STATUS_LABELS.get(status or "", "Envoyé"),
            )
            for sent, status in rows
        ]


site_views = SiteViews()
