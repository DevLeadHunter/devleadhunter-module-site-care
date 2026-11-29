"""
The first email of a site as the core's writer is asked for it: what was seen, what it risks, the offer and the page.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from core.product_modules.notification_detail import ProspectEmailBrief, ProspectEmailSender, WrittenProspectEmail

from devleadhunter_site_care.catalog import POINT_BY_KEY, PointKey
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings
from devleadhunter_site_care.services.send_service import send_service
from devleadhunter_site_care.services.site_message import Money, OutgoingMessage
from devleadhunter_site_care.services.site_points import SitePoint
from devleadhunter_site_care.services.site_service import SiteCareError, site_service
from devleadhunter_site_care.services.site_summary import SiteSummary
from devleadhunter_site_care.services.site_views import site_views
from devleadhunter_site_care.services.site_wording import LeadWording, LeadWordings


@dataclass(frozen=True)
class SiteEmailRewrite:
    """
    An email the owner read and did not keep, with what he did not like, for the next one.

    Attributes:
        feedback: His remark, in his own words.
        subject: The subject of the email he did not keep.
        body: Its text.
    """

    feedback: str
    subject: str
    body: str


@dataclass(frozen=True)
class SiteEmailRequest:
    """
    The first email of a site, as the core's writer is asked for it.

    Attributes:
        recipient_email: Where it goes.
        recipient_name: Who receives it.
        brief: What it must say, with the module's own message to fall back on.
    """

    recipient_email: str
    recipient_name: str
    brief: ProspectEmailBrief


class SiteEmailRequests:
    """Builds the brief of a site's first email for the core's writer."""

    def of(
        self,
        db: Session,
        site: SiteCareSite,
        settings: OwnerSettings,
        *,
        point: SitePoint | None = None,
        rewrite: SiteEmailRewrite | None = None,
    ) -> SiteEmailRequest:
        """
        The recipient and the brief of a site's first email.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.
            point: The point the email is about, the site's leading point when None.
            rewrite: The email the owner did not keep and why, when he asks for another one.

        Returns:
            The recipient and the brief.

        Raises:
            SiteCareError: No email can leave for the site; the reason is in French.
        """
        refusal: str | None = self.refusal_of(db, site, settings)
        if refusal is not None or not site.email:
            raise SiteCareError(refusal or "Pas d’adresse e-mail pour ce prospect.")
        summary: SiteSummary = site_service.summary_of(site, settings.writing_rules)
        written_point: SitePoint | None = point or summary.lead
        fallback_message: OutgoingMessage | None = send_service.writer_for(site, settings).first_message(
            with_page_link=True
        )
        if written_point is None or fallback_message is None:
            raise SiteCareError("Rien à écrire pour ce site.")
        outdated_software: SitePoint | None = (
            summary.outdated_software if written_point.key == PointKey.HACKED else None
        )
        wording: LeadWording = LeadWordings.of(written_point, site.host, outdated_software=outdated_software)
        price_cents: int | None = settings.price_of(POINT_BY_KEY[written_point.key].correction)
        presenter = settings.presenter
        instructions: list[str] = [
            "Dis ce qui a été vu en une phrase simple, puis ce que cela risque de lui coûter s’il ne fait rien, "
            "avec ce que les faits en disent.",
            "Dis ce que tu fais pour lui et ce qu’il y gagne. S’il a déjà quelqu’un pour son site, il peut lui "
            "transmettre ce mail.",
            "Donne la page préparée pour lui, où tout est expliqué avec la façon de le vérifier lui-même, en "
            "recopiant son adresse telle quelle.",
            "Juste avant « Bonne journée, », la phrase pour dire non.",
        ]
        if outdated_software is not None:
            instructions.append(
                "Dis que la mise à jour fait partie de la correction : c’est elle qui referme la porte au pirate."
            )
        if price_cents is None:
            instructions.append("Dis que tu donnes le prix de la correction avant de commencer.")
        if rewrite is not None:
            instructions.extend(
                [
                    f"Il a relu un premier mail et ne l’a pas gardé. Sa remarque : « {rewrite.feedback} ».",
                    f"Le mail qu’il n’a pas gardé, à ne pas reprendre tel quel : objet « {rewrite.subject} », "
                    f"texte : {rewrite.body}",
                    "Écris un nouveau mail qui tient compte de sa remarque, avec les mêmes règles.",
                ]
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
                f"Ce qui a été vu sur son site, en le regardant comme un visiteur : {written_point.fact}",
                f"Ce que cela veut dire : {wording.seen_rest}",
                *(f"Ce que cela change pour lui : {change}" for change in wording.changes),
                *self._outdated_software_facts(outdated_software, site.host),
                f"Ce que tu fais pour lui : {wording.offer_label}",
            ],
            instructions=instructions,
            offer=(
                f"La correction coûte {Money.euros(price_cents)}, une seule fois, payée après la correction."
                if price_cents is not None
                else None
            ),
            link_url=send_service.page_url(site),
            fallback=WrittenProspectEmail(subject=fallback_message.subject, paragraphs=fallback_message.paragraphs),
        )
        return SiteEmailRequest(recipient_email=site.email, recipient_name=site.business_name, brief=brief)

    @staticmethod
    def refusal_of(db: Session, site: SiteCareSite, settings: OwnerSettings) -> str | None:
        """
        Why the first email of a site cannot leave.

        Args:
            db: Active database session.
            site: The site.
            settings: The owner's settings.

        Returns:
            The reason in French, None when the email can leave.
        """
        if site.archived_at is not None:
            return "Ce site a été retiré de vos prospects."
        return send_service.first_message_refusal(db, site, settings)

    @staticmethod
    def _outdated_software_facts(outdated_software: SitePoint | None, host: str) -> list[str]:
        """What the brief tells of a hacked site's software left without security fixes, the likely way in."""
        if outdated_software is None:
            return []
        risk: str = LeadWordings.of(outdated_software, host).changes[0]
        return [f"Autre point relevé sur son site, lié au piratage : {outdated_software.fact} {risk}"]


site_email_requests = SiteEmailRequests()
