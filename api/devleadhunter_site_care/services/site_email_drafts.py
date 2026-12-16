"""
A site's email written by the core's writer, sent to the page as it grows, so the owner reads it being written.

The brief is built before the stream starts, and the stream holds no database connection while Claude writes. The
email written is kept on its site until it leaves, so the sheet shows it again as the owner left it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any, ClassVar

from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.database import SessionLocal
from core.product_modules.notification_detail import WrittenProspectEmail
from services.prospect_email_writer import ProspectEmailProgress, ProspectEmailWriting, prospect_email_writer

from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.schemas.site_email import (
    SiteEmailDraft,
    SiteEmailDraftFailure,
    SiteEmailDraftProgress,
    SiteEmailDraftRecipient,
)
from devleadhunter_site_care.services.site_email_requests import FirstEmailEssentials, SiteEmailRequest
from devleadhunter_site_care.services.site_service import SiteCareError

logger = logging.getLogger(__name__)

SiteEmailDraftEvent = SiteEmailDraftRecipient | SiteEmailDraftProgress | SiteEmailDraft | SiteEmailDraftFailure


class SiteEmailDrafts:
    """Has the core write a site's first email and hands each step of the writing to the page."""

    EVENT_NAMES: ClassVar[dict[type[BaseModel], str]] = {
        SiteEmailDraftRecipient: "recipient",
        SiteEmailDraftProgress: "progress",
        SiteEmailDraft: "draft",
        SiteEmailDraftFailure: "failure",
    }
    FAILURE: ClassVar[str] = "Le mail n’a pas pu être écrit. Réessayez dans un instant."

    async def events(
        self,
        request: SiteEmailRequest,
        signature_name: str | None,
        *,
        site_id: int,
        kept_draft: dict[str, Any] | None = None,
        forced_subject: str | None = None,
    ) -> AsyncIterator[SiteEmailDraftEvent]:
        """
        The steps of the writing: who the email goes to, the email as it grows, then the email checked and kept.

        Args:
            request: The email asked for.
            signature_name: The owner's default signature, None when he has none.
            site_id: The site, on which the email written is kept until it leaves.
            kept_draft: The email kept for the site, handed back at once instead of a new one; None to write one.
            forced_subject: The subject the email must carry whatever was written (a follow-up answers the first
                email's), None to keep the writer's.

        Returns:
            The steps, the last one being the email or the failure; leaving early stops the writing.
        """
        yield SiteEmailDraftRecipient(
            recipient_email=request.recipient_email,
            recipient_name=request.recipient_name,
            signature_name=signature_name,
        )
        if kept_draft is not None:
            yield SiteEmailDraft(
                subject=str(kept_draft.get("subject") or ""),
                body=str(kept_draft.get("body") or ""),
                is_written_by_model=kept_draft.get("is_written_by_model") is not False,
                signature_name=signature_name,
            )
            return
        steps: asyncio.Queue[SiteEmailDraftEvent] = asyncio.Queue()
        writing: asyncio.Task[None] = asyncio.create_task(self._write(request, steps))
        try:
            while True:
                step: SiteEmailDraftEvent = await steps.get()
                if forced_subject is not None and isinstance(step, SiteEmailDraftProgress | SiteEmailDraft):
                    step = step.model_copy(update={"subject": forced_subject})
                if isinstance(step, SiteEmailDraft):
                    step = step.model_copy(update={"signature_name": signature_name})
                    await asyncio.to_thread(self._keep, site_id, step)
                yield step
                if isinstance(step, SiteEmailDraft | SiteEmailDraftFailure):
                    return
        finally:
            writing.cancel()

    @staticmethod
    def kept_draft_of(site: SiteCareSite) -> dict[str, Any] | None:
        """
        The email kept for a site.

        Args:
            site: The site.

        Returns:
            The email (subject, body, is_written_by_model), None when none is kept.
        """
        draft: object = site.email_draft
        if not isinstance(draft, dict) or not draft.get("subject") or not draft.get("body"):
            return None
        return {str(key): value for key, value in draft.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]

    def save_changes(self, db: Session, site: SiteCareSite, *, subject: str, body: str) -> None:
        """
        Keep the owner's changes to the email kept for a site, so reopening the sheet shows them.

        Args:
            db: Active database session.
            site: The site.
            subject: The subject as the owner left it.
            body: The text as the owner left it.

        Raises:
            SiteCareError: No email was written for the site.
        """
        kept: dict[str, Any] | None = self.kept_draft_of(site)
        if kept is None:
            raise SiteCareError("Ce mail n’a pas encore été écrit.")
        site.email_draft = {**kept, "subject": subject.strip(), "body": body.strip()}
        db.commit()

    @staticmethod
    def _keep(site_id: int, draft: SiteEmailDraft) -> None:
        """Keep the email just written on its site (own session: the stream holds no connection)."""
        with SessionLocal() as db:
            site: SiteCareSite | None = db.get(SiteCareSite, site_id)
            if site is None:
                return
            site.email_draft = {
                "subject": draft.subject,
                "body": draft.body,
                "is_written_by_model": draft.is_written_by_model,
                "written_at": naive_utc_now().isoformat(),
            }
            db.commit()

    @staticmethod
    def with_the_link_ending_its_paragraph(body: str, link_url: str | None) -> str:
        """
        An email whose link is the last thing of its paragraph: a full stop written after it would be read as part
        of the address, and words after it bury it.

        Args:
            body: The email as it was written.
            link_url: The address of the page the email links to, None when it links to none.

        Returns:
            The email, what followed the link in its paragraph moved to a paragraph of its own.
        """
        if not link_url or link_url not in body:
            return body
        before, after = body.split(link_url, 1)
        rest_of_paragraph, paragraph_break, following_paragraphs = after.partition("\n\n")
        words_after_link: str = rest_of_paragraph.lstrip(" .,;:!?)").strip()
        is_cut_inside_an_address: bool = rest_of_paragraph[:1] not in ("", " ", "\n", ".", ",", ";", ":", "!", "?", ")")
        if is_cut_inside_an_address or words_after_link[:1].islower():
            return body
        moved: str = f"\n\n{words_after_link}" if words_after_link else ""
        return f"{before.removesuffix('(')}{link_url}{moved}{paragraph_break}{following_paragraphs}"

    @classmethod
    async def _write(cls, request: SiteEmailRequest, steps: asyncio.Queue[SiteEmailDraftEvent]) -> None:
        """Have the core write the email, each step put on the queue, the email or the failure last."""

        async def show(progress: ProspectEmailProgress) -> None:
            await steps.put(SiteEmailDraftProgress(subject=progress.subject, body=progress.body))

        try:
            written: ProspectEmailWriting = await prospect_email_writer.write(request.brief, on_progress=show)
        except Exception:
            logger.warning("[SiteCare] the email to %s was not written", request.recipient_email, exc_info=True)
            await steps.put(SiteEmailDraftFailure(detail=cls.FAILURE))
            return
        email: WrittenProspectEmail = written.email
        forgotten: list[str] = (
            FirstEmailEssentials.missing_from(email.body, request.brief)
            if written.is_written_by_model and request.is_first_email
            else []
        )
        if forgotten:
            logger.warning("[SiteCare] the email to %s forgot %s", request.recipient_email, forgotten)
            email = request.brief.fallback
        await steps.put(
            SiteEmailDraft(
                subject=email.subject,
                body=cls.with_the_link_ending_its_paragraph(email.body, request.brief.link_url),
                is_written_by_model=written.is_written_by_model and not forgotten,
            )
        )


site_email_drafts = SiteEmailDrafts()
