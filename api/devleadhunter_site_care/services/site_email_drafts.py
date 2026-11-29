"""
A site's first email written by the core's writer, sent to the page as it grows, so the owner reads it being written.

The brief is built before the stream starts, and the stream holds no database connection while Claude writes.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import ClassVar

from pydantic import BaseModel

from services.prospect_email_writer import ProspectEmailProgress, ProspectEmailWriting, prospect_email_writer

from devleadhunter_site_care.schemas.site_email import (
    SiteEmailDraft,
    SiteEmailDraftFailure,
    SiteEmailDraftProgress,
    SiteEmailDraftRecipient,
)
from devleadhunter_site_care.services.site_email_requests import SiteEmailRequest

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

    async def events(self, request: SiteEmailRequest, signature_name: str | None) -> AsyncIterator[SiteEmailDraftEvent]:
        """
        The steps of the writing: who the email goes to, the email as it grows, then the email checked.

        Args:
            request: The email asked for.
            signature_name: The owner's default signature, None when he has none.

        Returns:
            The steps, the last one being the email or the failure; leaving early stops the writing.
        """
        yield SiteEmailDraftRecipient(
            recipient_email=request.recipient_email,
            recipient_name=request.recipient_name,
            signature_name=signature_name,
        )
        steps: asyncio.Queue[SiteEmailDraftEvent] = asyncio.Queue()
        writing: asyncio.Task[None] = asyncio.create_task(self._write(request, steps))
        try:
            while True:
                step: SiteEmailDraftEvent = await steps.get()
                yield step
                if isinstance(step, SiteEmailDraft | SiteEmailDraftFailure):
                    return
        finally:
            writing.cancel()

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
        await steps.put(
            SiteEmailDraft(
                subject=written.email.subject,
                body=written.email.body,
                is_written_by_model=written.is_written_by_model,
            )
        )


site_email_drafts = SiteEmailDrafts()
