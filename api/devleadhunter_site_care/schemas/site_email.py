"""The first email of a site as the core's writer writes it, sent to the page step by step."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SiteEmailDraftBody(BaseModel):
    """
    What the owner asks for: the site's first email, or another one after he did not keep the previous one.

    Attributes:
        feedback: What he did not like in the previous email, None for the first one.
        previous_subject: The subject of that email.
        previous_body: Its text.
    """

    feedback: str | None = Field(default=None, min_length=1, max_length=500)
    previous_subject: str = Field(default="", max_length=300)
    previous_body: str = Field(default="", max_length=5000)


class SiteEmailDraftRecipient(BaseModel):
    """
    Who the email goes to, sent before its first words.

    Attributes:
        recipient_email: The address.
        recipient_name: The business.
        signature_name: The owner's default signature added at the bottom, None when he has none.
    """

    recipient_email: str
    recipient_name: str
    signature_name: str | None = None


class SiteEmailDraftProgress(BaseModel):
    """
    The email as written so far.

    Attributes:
        subject: The subject, empty until it starts.
        body: The paragraphs so far, a blank line between two.
    """

    subject: str
    body: str


class SiteEmailDraft(BaseModel):
    """
    The email once written and checked.

    Attributes:
        subject: Its subject.
        body: Its paragraphs, a blank line between two.
        is_written_by_model: False when Claude failed and the module's own message stands in.
    """

    subject: str
    body: str
    is_written_by_model: bool


class SiteEmailDraftFailure(BaseModel):
    """
    The email could not be written.

    Attributes:
        detail: Why, in French.
    """

    detail: str
