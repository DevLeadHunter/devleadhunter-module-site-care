"""
The emails of a site as the core's writer is asked for them: the first one (what was seen, what it risks, the offer
and the page), then its one follow-up.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.product_modules.notification_detail import ProspectEmailBrief, ProspectEmailSender, WrittenProspectEmail
from models.email_log import EmailLog
from services.conversation_service import html_to_text

from devleadhunter_site_care.catalog import PointKey
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.owner_clock import OwnerClock
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings, Presenter
from devleadhunter_site_care.services.send_service import send_service
from devleadhunter_site_care.services.site_message import Money, OutgoingMessage
from devleadhunter_site_care.services.site_points import FrenchDates, SitePoint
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
    The first email of a site or its follow-up, as the core's writer is asked for it.

    Attributes:
        recipient_email: Where it goes.
        recipient_name: Who receives it.
        brief: What it must say, with the module's own message to fall back on.
        is_first_email: False for a follow-up.
    """

    recipient_email: str
    recipient_name: str
    brief: ProspectEmailBrief
    is_first_email: bool


class FirstEmailEssentials:
    """The words every first email carries, whoever wrote it: who writes, the terms of the price, how to say no."""

    REFUSAL: ClassVar[str] = "un simple non suffit"
    NO_FOLLOW_UP: ClassVar[str] = "je ne relancerai pas"
    PAID_ONCE: ClassVar[str] = "une seule fois"
    PAID_AFTERWARDS: ClassVar[str] = "après la correction"
    _REFUSAL_AS_WRITTEN: ClassVar[re.Pattern[str]] = re.compile(r"simple non (?:me |vous )?suffit")
    _NO_FOLLOW_UP_AS_WRITTEN: ClassVar[re.Pattern[str]] = re.compile(r"je ne (?:vous )?relancerai pas")

    @classmethod
    def missing_from(cls, body: str, brief: ProspectEmailBrief) -> list[str]:
        """
        What an email written for a brief forgot of all a first email must say.

        Args:
            body: The text of the email.
            brief: The brief it answers.

        Returns:
            The words missing, in French: the sender's name, the way to say no, the terms of a price the brief
            gives; empty when the email says them all.
        """
        folded_body: str = re.sub(r"[\u00a0\u202f]", " ", body.lower()).replace("«", "").replace("»", "")
        folded_body = re.sub(r" +", " ", folded_body.replace('"', ""))
        is_said: dict[str, bool] = {
            brief.sender.name: brief.sender.name.lower() in folded_body,
            cls.REFUSAL: bool(cls._REFUSAL_AS_WRITTEN.search(folded_body)),
            cls.NO_FOLLOW_UP: bool(cls._NO_FOLLOW_UP_AS_WRITTEN.search(folded_body)),
        }
        if brief.offer:
            is_said |= {words: words in folded_body for words in (cls.PAID_ONCE, cls.PAID_AFTERWARDS)}
        return [words for words, said in is_said.items() if not said]


class SiteEmailRequests:
    """Builds the brief of a site's first email and of its follow-up for the core's writer."""

    _QUOTED_FIRST_EMAIL_LENGTH: int = 2000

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
        price_cents: int | None = settings.price_of(summary.correction_of(written_point))
        sender: ProspectEmailSender = self._sender_of(settings)
        instructions: list[str] = [
            f"Après « Bonjour, », la première phrase te présente en entier, seule : « Je suis {sender.name}, "
            f"{sender.presentation}. ».",
            "Dis ce qui a été vu en une phrase simple, puis ce que cela risque de lui coûter s’il ne fait rien, "
            "avec ce que les faits en disent.",
            "Dis ce que tu fais pour lui et ce qu’il y gagne. S’il a déjà quelqu’un pour son site, il peut lui "
            "transmettre ce mail.",
            "Donne la page préparée pour lui, où tout est expliqué avec la façon de le vérifier lui-même, en "
            "recopiant son adresse telle quelle, à la fin de sa phrase.",
            f"Juste avant « Bonne journée, », la phrase pour dire non, avec ces mots : « {FirstEmailEssentials.REFUSAL} » "
            f"et « {FirstEmailEssentials.NO_FOLLOW_UP} ».",
        ]
        if outdated_software is not None:
            instructions.append(
                "Dis que la mise à jour fait partie de la correction : c’est elle qui referme la porte au pirate."
            )
        if price_cents is None:
            instructions.append("Dis que tu donnes le prix de la correction avant de commencer.")
        else:
            instructions.append(
                f"Le prix garde ses deux conditions, avec ces mots : « {FirstEmailEssentials.PAID_ONCE} » et "
                f"« {FirstEmailEssentials.PAID_AFTERWARDS} »."
            )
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
            sender=sender,
            facts=[
                *self._business_facts(site),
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
        return SiteEmailRequest(
            recipient_email=site.email, recipient_name=site.business_name, brief=brief, is_first_email=True
        )

    def follow_up_of(
        self, db: Session, site: SiteCareSite, settings: OwnerSettings, *, rewrite: SiteEmailRewrite | None = None
    ) -> SiteEmailRequest:
        """
        The recipient and the brief of the one follow-up to a site's first email.

        Args:
            db: Active database session.
            site: The site, already written to.
            settings: The owner's settings.
            rewrite: The follow-up the owner did not keep and why, when he asks for another one.

        Returns:
            The recipient and the brief; the follow-up answers the first email (« Re : … ») and stays short.

        Raises:
            SiteCareError: No follow-up can leave for the site; the reason is in French.
        """
        refusal: str | None = (
            "Ce site a été retiré de vos prospects."
            if site.archived_at is not None
            else send_service.follow_up_refusal(db, site)
        )
        if refusal is not None or not site.email or site.written_at is None:
            raise SiteCareError(refusal or "Pas d’adresse e-mail pour ce prospect.")
        lead: SitePoint | None = site_service.summary_of(site, settings.writing_rules).lead
        first_log: EmailLog | None = send_service.first_message_log(db, site)
        first_subject: str = first_log.subject if first_log is not None else f"Votre site {site.host}"
        fallback_message: OutgoingMessage | None = send_service.writer_for(site, settings).follow_up(first_subject)
        if lead is None or fallback_message is None:
            raise SiteCareError("Rien à écrire pour ce site.")
        first_text: str = html_to_text(first_log.body_html)[: self._QUOTED_FIRST_EMAIL_LENGTH] if first_log else ""
        page_fact: str = (
            f"Il a ouvert la page préparée pour lui {OwnerClock.past_moment(site.page_last_opened_at, naive_utc_now())}."
            if site.page_last_opened_at is not None
            else "Il n’a pas encore ouvert la page préparée pour lui."
        )
        instructions: list[str] = [
            f"L’objet est exactement « {fallback_message.subject} ».",
            "Écris une relance courte, trois ou quatre phrases entre « Bonjour, » et « Bonne journée, » : rappelle en "
            "une phrase ce qui a été vu sur son site, sans recopier le premier mail.",
            "Redonne la page préparée pour lui, où tout est expliqué avec la façon de le vérifier lui-même, en "
            "recopiant son adresse telle quelle.",
            "Ne t’excuse pas de relancer et ne mets aucune pression. S’il a déjà quelqu’un pour son site, il peut lui "
            "transmettre ce mail.",
            "Juste avant « Bonne journée, », la phrase pour dire non.",
        ]
        if rewrite is not None:
            instructions.extend(
                [
                    f"Il a relu une première relance et ne l’a pas gardée. Sa remarque : « {rewrite.feedback} ».",
                    f"La relance qu’il n’a pas gardée, à ne pas reprendre telle quelle : {rewrite.body}",
                    "Écris une nouvelle relance qui tient compte de sa remarque, avec les mêmes règles.",
                ]
            )
        facts: list[str] = [
            *self._business_facts(site),
            f"Ton premier mail est parti le {FrenchDates.day(site.written_at.date())}, sans réponse depuis. "
            f"Son objet : « {first_subject} »",
        ]
        if first_text:
            facts.append(f"Le texte de ce premier mail : {first_text}")
        facts.extend([f"Ce qui a été vu sur son site, en le regardant comme un visiteur : {lead.fact}", page_fact])
        brief: ProspectEmailBrief = ProspectEmailBrief(
            purpose="Relancer une entreprise prévenue d’un problème vu sur son site, restée sans réponse.",
            recipient_name=site.business_name,
            sender=self._sender_of(settings),
            facts=facts,
            instructions=instructions,
            link_url=send_service.page_url(site),
            fallback=WrittenProspectEmail(subject=fallback_message.subject, paragraphs=fallback_message.paragraphs),
        )
        return SiteEmailRequest(
            recipient_email=site.email, recipient_name=site.business_name, brief=brief, is_first_email=False
        )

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
    def _sender_of(settings: OwnerSettings) -> ProspectEmailSender:
        """Who writes: the owner as he presented himself in his settings."""
        presenter: Presenter = settings.presenter
        return ProspectEmailSender(
            name=presenter.name or "Le propriétaire du compte",
            presentation=presenter.role or "je m’occupe de sites internet",
            website=presenter.site_url or None,
        )

    @staticmethod
    def _business_facts(site: SiteCareSite) -> list[str]:
        """What every email of a site knows of its business: its name, its trade, its town and its site."""
        return [
            f"Entreprise : {site.business_name}"
            + (f", {site_views.trade_label_of(site).lower()}" if site.trade else "")
            + (f" à {site.city}" if site.city else ""),
            f"Son site : {site.host}",
        ]

    @staticmethod
    def _outdated_software_facts(outdated_software: SitePoint | None, host: str) -> list[str]:
        """What the brief tells of a hacked site's software left without security fixes, the likely way in."""
        if outdated_software is None:
            return []
        risk: str = LeadWordings.of(outdated_software, host).changes[0]
        return [f"Autre point relevé sur son site, lié au piratage : {outdated_software.fact} {risk}"]


site_email_requests = SiteEmailRequests()
