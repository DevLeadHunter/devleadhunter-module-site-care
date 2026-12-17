"""
What the module tells of one of its notifications, for the page that opens when the owner taps it.

A notification of the module is about one site: found hacked, with a point that got worse, or whose owner opened the
page prepared for him. The page shows the site at a glance (what was found, how to check it, the address, the price)
and offers the first message, written by the core from the brief built here, then sent like any first message of the
module. A notification raised before the module said which site it was about is read from its link and its words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, ClassVar

from sqlalchemy.orm import Session

from core.product_modules.notification_detail import (
    NotificationActionError,
    NotificationCase,
    NotificationDetail,
    NotificationEmailAction,
    NotificationEmailRequest,
    NotificationFact,
    NotificationLink,
    NotificationProblemView,
    NotificationTag,
    StoredNotification,
)

from devleadhunter_site_care.catalog import KIND_LABELS, KIND_TONES, IssueKind, PointKey
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.google_view_page import google_view_page
from devleadhunter_site_care.services.hidden_links_page import hidden_links_page
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings, owner_settings_service
from devleadhunter_site_care.services.revealed_home_page import revealed_home_page
from devleadhunter_site_care.services.send_service import send_service
from devleadhunter_site_care.services.site_email_requests import SiteEmailRequest, site_email_requests
from devleadhunter_site_care.services.site_evidence import SiteEvidence
from devleadhunter_site_care.services.site_message import Money, OutgoingMessage
from devleadhunter_site_care.services.site_points import FrenchDates, SitePoint
from devleadhunter_site_care.services.site_service import SiteCareError, site_service
from devleadhunter_site_care.services.site_summary import SiteSummary
from devleadhunter_site_care.services.site_views import site_views
from devleadhunter_site_care.services.spam_posts_page import spam_posts_page
from devleadhunter_site_care.services.spam_sitemaps_page import spam_sitemaps_page


class NotificationKind:
    """What a notification of the module is about, as its payload names it."""

    HACKED: ClassVar[str] = "hacked"
    WORSE: ClassVar[str] = "worse"
    PAGE_EVENT: ClassVar[str] = "page_event"
    BOUNCED: ClassVar[str] = "bounced"


@dataclass(frozen=True)
class _NotifiedSite:
    """The site a notification is about, and what the notification said of it."""

    site: SiteCareSite
    kind: str
    point_keys: list[str]


class SiteNotificationCases:
    """Describes a notification of the module and turns its case into a message."""

    SITE_PATH: ClassVar[re.Pattern[str]] = re.compile(r"^/dashboard/site-care/sites/(\d+)")
    SITE_OPEN_LABEL: ClassVar[str] = "Voir la fiche du site"
    _EMAIL_SOURCE_LABELS: ClassVar[dict[str, str]] = {
        "listing": "trouvée dans la fiche de l’entreprise",
        "site": "trouvée sur son site",
        "facebook": "trouvée sur sa page Facebook",
        "search": "trouvée par une recherche sur Internet",
        "manual": "saisie à la main",
    }

    @staticmethod
    def case_key(site: SiteCareSite) -> str:
        """The key of a site's case within a notification."""
        return SiteEvidence.case_key(site)

    def detail(self, db: Session, notification: StoredNotification) -> NotificationDetail | None:
        """
        Describe a notification of the module.

        Args:
            db: Active database session.
            notification: The notification.

        Returns:
            The site's case, None when the notification names no site of the owner (the watch's « more » one).
        """
        notified: _NotifiedSite | None = self._notified_site(db, notification)
        if notified is None:
            return None
        site: SiteCareSite = notified.site
        settings: OwnerSettings = owner_settings_service.get(db, site.user_id)
        summary: SiteSummary = site_service.summary_of(site, settings.writing_rules)
        point: SitePoint | None = self._notified_point(notified, summary, notification)
        problem_view: NotificationProblemView | None = SiteEvidence.problem_view_of(summary.lead)
        case: NotificationCase = NotificationCase(
            key=self.case_key(site),
            title=site.business_name,
            subtitle=" · ".join(part for part in (site_views.trade_label_of(site), site.city) if part) or None,
            tag=self._tag_of(point, notified.kind),
            summary=self._summary_of(point, notified.kind, notification, site),
            facts=self._facts_of(db, site, summary, point, settings),
            links=[NotificationLink(label="Ouvrir le site", url=site.website)],
            evidence=SiteEvidence.of(site, point),
            website_url=SiteEvidence.page_to_photograph(site, problem_view),
            problem_view=problem_view,
            open_url=f"/dashboard/site-care/sites/{site.id}",
            email=self._email_action_of(db, site, settings),
        )
        stored_payload: dict[str, Any] | None = (
            None
            if notification.payload
            else {"kind": notified.kind, "site_id": site.id, "point_keys": notified.point_keys}
        )
        return NotificationDetail(
            cases=[case],
            open_url=f"/dashboard/site-care/sites/{site.id}",
            open_label=self.SITE_OPEN_LABEL,
            payload=stored_payload,
        )

    def email_request(self, db: Session, notification: StoredNotification, case_key: str) -> NotificationEmailRequest:
        """
        The first message the notification's site asks for, as a brief for the core's writer.

        Args:
            db: Active database session.
            notification: The notification.
            case_key: The case, which must be the notification's site.

        Returns:
            The recipient and the brief, with the module's own message as the fallback.

        Raises:
            NotificationActionError: No message can leave for the site; the reason is in French.
        """
        notified: _NotifiedSite = self._notified_site_or_refuse(db, notification, case_key)
        site: SiteCareSite = notified.site
        settings: OwnerSettings = owner_settings_service.get(db, site.user_id)
        summary: SiteSummary = site_service.summary_of(site, settings.writing_rules)
        try:
            request: SiteEmailRequest = site_email_requests.of(
                db, site, settings, point=self._notified_point(notified, summary, notification)
            )
        except SiteCareError as error:
            raise NotificationActionError(str(error)) from error
        return NotificationEmailRequest(
            recipient_email=request.recipient_email, recipient_name=request.recipient_name, brief=request.brief
        )

    async def send(
        self, db: Session, notification: StoredNotification, case_key: str, *, subject: str, body: str
    ) -> str:
        """
        Send the first message of the notification's site, as the owner kept it.

        Args:
            db: Active database session.
            notification: The notification.
            case_key: The case.
            subject: The subject kept.
            body: The text kept, paragraphs separated by a blank line.

        Returns:
            What left, in French.

        Raises:
            NotificationActionError: The message cannot leave; the reason is in French.
        """
        notified: _NotifiedSite = self._notified_site_or_refuse(db, notification, case_key)
        site: SiteCareSite = notified.site
        settings: OwnerSettings = owner_settings_service.get(db, site.user_id)
        page_url: str = send_service.page_url(site)
        try:
            await send_service.refuse_a_missing_mailbox(db, site, settings)
            await send_service.send_first_message(
                db,
                site,
                settings,
                with_page_link=page_url in body,
                message=OutgoingMessage.of_text(subject, body),
                message_written_since=notification.emails_written_at.get(case_key, notification.created_at),
            )
        except SiteCareError as error:
            raise NotificationActionError(str(error)) from error
        return f"Mail envoyé à {site.email}"

    async def problem_page(self, website_url: str, problem_view: NotificationProblemView) -> str | None:
        """
        The page the core photographs to show a case's problem: what the home page hides, what Google is shown,
        the posts a hack published, or the site maps it announces in ``robots.txt``.

        Args:
            website_url: The site of the case.
            problem_view: What the case asked to show.

        Returns:
            The page's HTML, None when the site was cleaned since, does not answer, or the view is not the module's.
        """
        if problem_view.data.get("point_key") != PointKey.HACKED.value:
            return None
        if problem_view.data.get("view") == SiteEvidence.GOOGLE_VIEW:
            return await google_view_page.build(website_url)
        if problem_view.data.get("view") == SiteEvidence.SPAM_POSTS_VIEW:
            told_posts: object = problem_view.data.get("posts")
            return await spam_posts_page.build(
                website_url, [str(post) for post in told_posts] if isinstance(told_posts, list) else []
            )
        if problem_view.data.get("view") == SiteEvidence.SPAM_SITEMAPS_VIEW:
            return await spam_sitemaps_page.build(website_url)
        return await hidden_links_page.build(website_url)

    async def site_page(self, website_url: str, problem_view: NotificationProblemView) -> str | None:
        """
        The site's home page with what it hides in view, which the core photographs in place of the site as it looks.

        Args:
            website_url: The site of the case.
            problem_view: What the case asked to show.

        Returns:
            The page's HTML, None for a problem the home page does not hide, or when the site no longer hides anything
            or does not answer.
        """
        if problem_view.data.get("point_key") != PointKey.HACKED.value or problem_view.data.get("view") is not None:
            return None
        return await revealed_home_page.build(website_url)

    def _notified_site(self, db: Session, notification: StoredNotification) -> _NotifiedSite | None:
        """The site a notification names, from its payload or, for an older one, from its link and its words."""
        payload: dict[str, Any] = notification.payload
        site_id: object = payload.get("site_id")
        if not isinstance(site_id, int):
            match: re.Match[str] | None = self.SITE_PATH.match(notification.url)
            site_id = int(match.group(1)) if match is not None else None
        if not isinstance(site_id, int):
            return None
        site: SiteCareSite | None = db.get(SiteCareSite, site_id)
        if site is None or site.user_id != notification.user_id:
            return None
        kind: object = payload.get("kind")
        point_keys: object = payload.get("point_keys")
        return _NotifiedSite(
            site=site,
            kind=kind if isinstance(kind, str) else self._kind_of_older(notification.body),
            point_keys=[str(key) for key in point_keys] if isinstance(point_keys, list) else [],  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        )

    def _notified_site_or_refuse(self, db: Session, notification: StoredNotification, case_key: str) -> _NotifiedSite:
        """The site of a notification's case, or the reason there is none."""
        notified: _NotifiedSite | None = self._notified_site(db, notification)
        if notified is None or self.case_key(notified.site) != case_key:
            raise NotificationActionError("Ce site n’est plus dans vos prospects.")
        return notified

    @staticmethod
    def _kind_of_older(body: str) -> str:
        """What a notification raised before the payload existed is about, read from its words."""
        if "site piraté" in body:
            return NotificationKind.HACKED
        if "à corriger" in body:
            return NotificationKind.WORSE
        return NotificationKind.PAGE_EVENT

    @staticmethod
    def _notified_point(
        notified: _NotifiedSite, summary: SiteSummary, notification: StoredNotification
    ) -> SitePoint | None:
        """The point the notification told of: the hack, the point that got worse, or the site's lead for the others."""
        points: list[SitePoint] = [*summary.fixes, *summary.watches]
        if notified.kind == NotificationKind.HACKED:
            return next((point for point in points if point.key == PointKey.HACKED), None)
        if notified.kind == NotificationKind.WORSE:
            by_key: SitePoint | None = next((point for point in points if point.key.value in notified.point_keys), None)
            return by_key or next((point for point in points if point.fact and point.fact in notification.body), None)
        return summary.lead

    @staticmethod
    def _tag_of(point: SitePoint | None, kind: str) -> NotificationTag | None:
        """The label of the case: what the notified point is."""
        if point is None or point.kind is None:
            return (
                NotificationTag(label=KIND_LABELS[IssueKind.HACK], tone="red")
                if kind == NotificationKind.HACKED
                else None
            )
        label: str = KIND_LABELS[point.kind] + (f" ({point.tech})" if point.tech else "")
        return NotificationTag(label=label, tone=KIND_TONES[point.kind])

    @staticmethod
    def _summary_of(point: SitePoint | None, kind: str, notification: StoredNotification, site: SiteCareSite) -> str:
        """What happened, in one to three sentences."""
        checked: str = f"Contrôlé le {FrenchDates.full(site.checked_at.date())}."
        if kind in (NotificationKind.PAGE_EVENT, NotificationKind.BOUNCED):
            event: str = notification.body.split(" · ", 1)[-1].strip()
            return f"{site.business_name} {event}. " + (f"Le point relevé : {point.fact}" if point is not None else "")
        if point is None:
            return f"Le dernier contrôle ne relève plus ce point : il a peut-être été corrigé depuis. {checked}"
        return f"{point.fact} {checked}"

    def _facts_of(
        self,
        db: Session,
        site: SiteCareSite,
        summary: SiteSummary,
        point: SitePoint | None,
        settings: OwnerSettings,
    ) -> list[NotificationFact]:
        """The facts that matter to decide whether to write."""
        facts: list[NotificationFact] = [NotificationFact(label="Site", value=site.host)]
        state_label: str = site_views.states_of(db, [site])[site.id].label
        facts.append(NotificationFact(label="Où vous en êtes", value=state_label))
        if site.email:
            source: str | None = self._EMAIL_SOURCE_LABELS.get(site.email_source or "")
            facts.append(
                NotificationFact(label="Adresse e-mail", value=f"{site.email} ({source})" if source else site.email)
            )
        else:
            facts.append(NotificationFact(label="Adresse e-mail", value="Aucune adresse trouvée"))
        if site.phone:
            facts.append(NotificationFact(label="Téléphone", value=site.phone))
        if point is not None and point.kind is not None:
            price_cents: int | None = settings.price_of(summary.correction_of(point))
            facts.append(NotificationFact(label="Prix de la correction", value=Money.label(price_cents)))
        others: list[str] = [
            KIND_LABELS[other.kind] + (f" ({other.tech})" if other.tech else "")
            for other in summary.fixes
            if other.kind is not None and (point is None or other.key != point.key)
        ]
        if others:
            facts.append(NotificationFact(label="Autres points à corriger", value=", ".join(others)))
        return facts

    def _email_action_of(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> NotificationEmailAction:
        """Whether the first message can leave: already sent, refused (why), or possible."""
        if site.written_at is not None:
            return NotificationEmailAction(
                recipient_email=site.email,
                sent_label=f"Message envoyé le {FrenchDates.day(site.written_at.date())}"
                + (f" à {site.email}" if site.email else ""),
            )
        return NotificationEmailAction(
            recipient_email=site.email, refusal=site_email_requests.refusal_of(db, site, settings)
        )


site_notification_cases = SiteNotificationCases()
