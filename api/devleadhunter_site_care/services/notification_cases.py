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
    NotificationEvidence,
    NotificationFact,
    NotificationLink,
    NotificationProblemView,
    NotificationTag,
    ProspectEmailBrief,
    ProspectEmailSender,
    StoredNotification,
    WrittenProspectEmail,
)

from devleadhunter_site_care.catalog import KIND_LABELS, KIND_TONES, POINT_BY_KEY, IssueKind, PointKey
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.hidden_links_page import hidden_links_page
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings, owner_settings_service
from devleadhunter_site_care.services.send_service import send_service
from devleadhunter_site_care.services.site_message import Money, OutgoingMessage
from devleadhunter_site_care.services.site_points import FrenchDates, SitePoint
from devleadhunter_site_care.services.site_service import SiteCareError, site_service
from devleadhunter_site_care.services.site_summary import SiteSummary
from devleadhunter_site_care.services.site_views import site_views
from devleadhunter_site_care.services.site_wording import LeadWording, LeadWordings


class NotificationKind:
    """What a notification of the module is about, as its payload names it."""

    HACKED: ClassVar[str] = "hacked"
    WORSE: ClassVar[str] = "worse"
    PAGE_EVENT: ClassVar[str] = "page_event"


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
    HIDDEN_LINKS_VIEW_LABEL: ClassVar[str] = "Ce qui est caché dans la page d’accueil"
    _EMAIL_SOURCE_LABELS: ClassVar[dict[str, str]] = {
        "listing": "trouvée dans la fiche de l’entreprise",
        "site": "trouvée sur son site",
        "manual": "saisie à la main",
    }

    @staticmethod
    def case_key(site: SiteCareSite) -> str:
        """The key of a site's case within a notification."""
        return f"site-{site.id}"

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
        case: NotificationCase = NotificationCase(
            key=self.case_key(site),
            title=site.business_name,
            subtitle=" · ".join(part for part in (site_views.trade_label_of(site), site.city) if part) or None,
            tag=self._tag_of(point, notified.kind),
            summary=self._summary_of(point, notified.kind, notification, site),
            facts=self._facts_of(db, site, summary, point, settings),
            links=[NotificationLink(label="Ouvrir le site", url=site.website)],
            evidence=self._evidence_of(site, point),
            website_url=site.website,
            problem_view=self._problem_view_of(point),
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
        refusal: str | None = self._refusal_of(db, site, settings)
        if refusal is not None or not site.email:
            raise NotificationActionError(refusal or "Pas d’adresse e-mail pour ce prospect.")
        summary: SiteSummary = site_service.summary_of(site, settings.writing_rules)
        point: SitePoint | None = self._notified_point(notified, summary, notification) or summary.lead
        fallback_message: OutgoingMessage | None = send_service.writer_for(site, settings).first_message(
            with_page_link=True
        )
        if point is None or fallback_message is None:
            raise NotificationActionError("Rien à écrire pour ce site.")
        outdated_software: SitePoint | None = summary.outdated_software if point.key == PointKey.HACKED else None
        wording: LeadWording = LeadWordings.of(point, site.host, outdated_software=outdated_software)
        price_cents: int | None = settings.price_of(POINT_BY_KEY[point.key].correction)
        presenter = settings.presenter
        software_update_instructions: list[str] = []
        if outdated_software is not None:
            software_update_instructions.append(
                "Dis que la mise à jour fait partie de la correction : c’est elle qui referme la porte au pirate."
            )
        brief: ProspectEmailBrief = ProspectEmailBrief(
            purpose="Prévenir l’entreprise d’un problème vu sur son site et proposer de le corriger.",
            recipient_name=site.business_name,
            sender=ProspectEmailSender(
                name=presenter.name or "Le propriétaire du compte",
                presentation=presenter.role or "je m’occupe de sites internet",
                website=presenter.site_url or None,
            ),
            facts=[
                f"Entreprise : {site.business_name}"
                + (f", {site_views.trade_label_of(site).lower()}" if site.trade else "")
                + (f" à {site.city}" if site.city else ""),
                f"Son site : {site.host}",
                f"Ce qui a été vu sur son site, en le regardant comme un visiteur : {point.fact}",
                f"Ce que cela veut dire : {wording.seen_rest}",
                *(f"Ce que cela change pour lui : {change}" for change in wording.changes),
                *self._outdated_software_facts(outdated_software, site.host),
                f"Ce que tu fais pour lui : {wording.offer_label}",
            ],
            instructions=[
                "Dis ce qui a été vu en une phrase simple, puis ce que cela risque de lui coûter s’il ne fait rien, "
                "avec ce que les faits en disent.",
                "Dis ce que tu fais pour lui et ce qu’il y gagne. S’il a déjà quelqu’un pour son site, il peut lui "
                "transmettre ce mail.",
                "Donne la page préparée pour lui, où tout est expliqué avec la façon de le vérifier lui-même, en "
                "recopiant son adresse telle quelle.",
                "Juste avant « Bonne journée, », la phrase pour dire non.",
            ]
            + software_update_instructions
            + ([] if price_cents is not None else ["Dis que tu donnes le prix de la correction avant de commencer."]),
            offer=(
                f"La correction coûte {Money.euros(price_cents)}, une seule fois, payée après la correction."
                if price_cents is not None
                else None
            ),
            link_url=send_service.page_url(site),
            fallback=WrittenProspectEmail(subject=fallback_message.subject, paragraphs=fallback_message.paragraphs),
        )
        return NotificationEmailRequest(recipient_email=site.email, recipient_name=site.business_name, brief=brief)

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
        paragraphs: list[str] = [paragraph.strip() for paragraph in re.split(r"\n\s*\n", body) if paragraph.strip()]
        page_url: str = send_service.page_url(site)
        try:
            await send_service.send_first_message(
                db,
                site,
                settings,
                with_page_link=page_url in body,
                message=OutgoingMessage(subject=subject, paragraphs=paragraphs),
            )
        except SiteCareError as error:
            raise NotificationActionError(str(error)) from error
        return f"Mail envoyé à {site.email}"

    async def problem_page(self, website_url: str, problem_view: NotificationProblemView) -> str | None:
        """
        The page the core photographs to show a case's problem: the hidden casino links of the home page, framed.

        Args:
            website_url: The site of the case.
            problem_view: What the case asked to show.

        Returns:
            The page's HTML, None when the site was cleaned since, does not answer, or the view is not the module's.
        """
        if problem_view.data.get("point_key") != PointKey.HACKED.value:
            return None
        return await hidden_links_page.build(website_url)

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
        if kind == NotificationKind.PAGE_EVENT:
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
            price_cents: int | None = settings.price_of(POINT_BY_KEY[point.key].correction)
            facts.append(NotificationFact(label="Prix de la correction", value=Money.label(price_cents)))
        others: list[str] = [
            KIND_LABELS[other.kind] + (f" ({other.tech})" if other.tech else "")
            for other in summary.fixes
            if other.kind is not None and (point is None or other.key != point.key)
        ]
        if others:
            facts.append(NotificationFact(label="Autres points à corriger", value=", ".join(others)))
        return facts

    @staticmethod
    def _evidence_of(site: SiteCareSite, point: SitePoint | None) -> list[NotificationEvidence]:
        """What proves the case: the gambling sites the page links to in hiding, and how to check it oneself."""
        evidence: list[NotificationEvidence] = []
        if point is not None and point.key == PointKey.HACKED:
            reading: dict[str, Any] = site.reading or {}
            hosts: object = reading.get("gambling_links")
            linked_hosts: list[str] = (
                [str(host) for host in hosts if isinstance(host, str)] if isinstance(hosts, list) else []
            )  # pyright: ignore[reportUnknownVariableType]
            if linked_hosts:
                evidence.append(
                    NotificationEvidence(
                        title="Sites de jeux d’argent vers lesquels sa page d’accueil pointe en cachette",
                        items=linked_hosts,
                    )
                )
        if point is not None and point.kind is not None:
            evidence.append(
                NotificationEvidence(
                    title="Pour le vérifier vous-même", items=[LeadWordings.of(point, site.host).proof_sentence]
                )
            )
        return evidence

    @staticmethod
    def _outdated_software_facts(outdated_software: SitePoint | None, host: str) -> list[str]:
        """What the brief tells of a hacked site's software left without security fixes, the likely way in."""
        if outdated_software is None:
            return []
        risk: str = LeadWordings.of(outdated_software, host).changes[0]
        return [f"Autre point relevé sur son site, lié au piratage : {outdated_software.fact} {risk}"]

    def _problem_view_of(self, point: SitePoint | None) -> NotificationProblemView | None:
        """What the core photographs to show the case's problem: the hidden casino links of a hacked site."""
        if point is None or point.key != PointKey.HACKED:
            return None
        return NotificationProblemView(label=self.HIDDEN_LINKS_VIEW_LABEL, data={"point_key": point.key.value})

    def _email_action_of(self, db: Session, site: SiteCareSite, settings: OwnerSettings) -> NotificationEmailAction:
        """Whether the first message can leave: already sent, refused (why), or possible."""
        if site.written_at is not None:
            return NotificationEmailAction(
                recipient_email=site.email,
                sent_label=f"Message envoyé le {FrenchDates.day(site.written_at.date())}"
                + (f" à {site.email}" if site.email else ""),
            )
        return NotificationEmailAction(recipient_email=site.email, refusal=self._refusal_of(db, site, settings))

    @staticmethod
    def _refusal_of(db: Session, site: SiteCareSite, settings: OwnerSettings) -> str | None:
        """Why the first message cannot leave, None when it can."""
        if site.archived_at is not None:
            return "Ce site a été retiré de vos prospects."
        return send_service.first_message_refusal(db, site, settings)


site_notification_cases = SiteNotificationCases()
