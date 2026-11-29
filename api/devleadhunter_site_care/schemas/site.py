"""What the routes of « Mes prospects » receive and return (see ``docs/API.md``)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class SiteLead(BaseModel):
    """The tag and the sentence that lead a line of the list."""

    kind: str
    kind_label: str
    tone: str
    tech: str | None = None
    sentence: str


class SiteState(BaseModel):
    """Where the owner stands with a site."""

    key: str
    label: str
    tone: str


class SiteListItem(BaseModel):
    """One line of « Mes prospects »; ``price_label`` is the price the message names, None when there is none to write."""

    id: int
    business_name: str
    trade_label: str
    city: str | None = None
    country: str
    domain: str
    website: str
    email: str | None = None
    tab: str
    state: SiteState
    lead: SiteLead
    also: str | None = None
    price_label: str | None = None
    checked_at: datetime


class SitePointView(BaseModel):
    """A point of a sheet, to fix or to watch."""

    key: str
    kind: str
    kind_label: str
    tone: str
    tech: str | None = None
    fact: str


class OfferLineView(BaseModel):
    """A correction offered, with its price."""

    label: str
    price_label: str


class MessageView(BaseModel):
    """The first message, with and without the link of the page prepared for the owner."""

    subject: str
    paragraphs: list[str]
    paragraphs_with_link: list[str]


class EvidenceView(BaseModel):
    """What proves the point that leads the sheet: the links a hacked page hides, how to check it oneself."""

    title: str
    items: list[str]


class SentMessageView(BaseModel):
    """A message that left about the site."""

    kind: str
    kind_label: str
    subject: str
    sent_at: datetime
    status_label: str


class CarePlanBrief(BaseModel):
    """The running care plan of a site."""

    id: int
    monthly_price_cents: int
    started_at: datetime


class SiteDetail(SiteListItem):
    """The sheet of a site."""

    email_source_label: str | None = None
    phone: str | None = None
    google_rating: float | None = None
    google_reviews_count: int | None = None
    google_maps_url: str | None = None
    unread_text: str | None = None
    fixes: list[SitePointView] = Field(default_factory=list)
    watches: list[SitePointView] = Field(default_factory=list)
    good_points: list[str] = Field(default_factory=list)
    good_line: str | None = None
    hidden_line: str | None = None
    evidence: list[EvidenceView] = Field(default_factory=list)
    offer: list[OfferLineView] = Field(default_factory=list)
    monthly_label: str
    message: MessageView | None = None
    page_url: str | None = None
    can_send: bool
    send_refusal: str | None = None
    scheduled_message_label: str | None = None
    sent_messages: list[SentMessageView] = Field(default_factory=list)
    care_plan: CarePlanBrief | None = None


class SiteCounts(BaseModel):
    """The four figures above the list."""

    total: int
    with_email: int
    to_fix: int
    written: int


class TradeOption(BaseModel):
    """A trade of the list's filter."""

    key: str
    label: str


class SiteListResponse(BaseModel):
    """
    A page of « Mes prospects » with the counts of the whole list.

    ``watch_date_label`` names the date of the watch the page is narrowed to (« PHP 8.2 s’arrête le 31 décembre
    2026 »), None when the page was not asked for a date or when the date concerns no site any more.
    """

    counts: SiteCounts
    summary_line: str | None = None
    writing_queue_label: str | None = None
    watch_date_label: str | None = None
    tab_counts: dict[str, int]
    trades: list[TradeOption]
    matching_count: int
    sites: list[SiteListItem]


class SiteEmailBody(BaseModel):
    """The address the owner types for a site; empty removes it."""

    email: str = Field(default="", max_length=255)


class SiteSendBody(BaseModel):
    """
    How the first message leaves.

    Attributes:
        with_page_link: Whether the module's own message carries the link of the page prepared for the prospect.
        subject: The subject of a message written elsewhere and read again by the owner, None for the module's own.
        body: Its text, paragraphs separated by a blank line.
        send_at: When to send it (naive UTC), None to send it now.
    """

    with_page_link: bool = False
    subject: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = Field(default=None, min_length=1, max_length=12000)
    send_at: datetime | None = None


class CarePlanStartBody(BaseModel):
    """The price of a site's monthly care."""

    monthly_price_cents: int = Field(..., ge=100, le=100_000)
