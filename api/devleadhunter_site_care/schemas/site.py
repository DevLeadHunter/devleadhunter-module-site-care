"""What the routes of « Mes prospects » receive and return (see ``docs/API.md``)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ContactStage = Literal["to_contact", "scheduled", "contacted", "other"]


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


class TimelineStep(BaseModel):
    """
    One step of what became of the emails of a site.

    Attributes:
        label: « Mail reçu », « Lien ouvert », « Pas encore de réponse ».
        when_label: When it happened or will (« Samedi à 9 h »), None for a step that has no time.
        state: ``done``, ``bad`` (the address refused the email) or ``waiting``.
    """

    label: str
    when_label: str | None = None
    state: Literal["done", "bad", "waiting"]


class SheetMail(BaseModel):
    """
    An email of a site as it left, or as it waits for its time.

    Attributes:
        kind: ``first`` or ``followup``.
        label: « Relance » over a follow-up, None over the first email.
        recipient_email: Where it went.
        subject: Its subject.
        body: Its text, paragraphs separated by a blank line.
    """

    kind: str
    label: str | None = None
    recipient_email: str
    subject: str
    body: str


class SheetReply(BaseModel):
    """
    What the business wrote back to an email about its site.

    Attributes:
        label: « Réponse · Aujourd’hui à 15 h 10 ».
        text: Its own words, without the email it quotes.
    """

    label: str
    text: str


class SiteProof(BaseModel):
    """
    The photograph that proves what was seen on a hacked site, with the day it was taken.

    Attributes:
        status: ``none`` (the site shows no proof), ``pending`` (being taken), ``ready`` or ``failed``.
        title: What the photograph shows.
        url: The top of the photographed page.
        full_url: The whole page, None when only the top is kept.
        caption: « Photo prise cette nuit à 2 h 14 ».
    """

    status: Literal["none", "pending", "ready", "failed"]
    title: str | None = None
    url: str | None = None
    full_url: str | None = None
    caption: str | None = None


class CarePlanBrief(BaseModel):
    """The running care plan of a site."""

    id: int
    monthly_price_cents: int
    started_at: datetime


class SiteDetail(SiteListItem):
    """
    The sheet of a site.

    ``stage`` tells where the site stands: to write to (``to_contact``), its first email waiting for its time
    (``scheduled``), or written to (``contacted``); ``other`` for a site that has nothing to write or no address.
    ``timeline`` and ``mails`` are filled for ``scheduled`` and ``contacted`` only, ``replies`` for ``contacted``.
    """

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
    place_label: str = ""
    title: str = ""
    offer_label: str | None = None
    stage: ContactStage = "other"
    timeline: list[TimelineStep] = Field(default_factory=list[TimelineStep])
    mails: list[SheetMail] = Field(default_factory=list[SheetMail])
    replies: list[SheetReply] = Field(default_factory=list[SheetReply])
    can_follow_up: bool = False
    scheduled_follow_up_label: str | None = None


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


class SiteMatch(BaseModel):
    """A site the search of the whole dashboard found; ``is_contacted`` says whether it shows in « Contactés »."""

    id: int
    business_name: str
    city: str | None = None
    phone: str | None = None
    is_contacted: bool


class SiteMatchesResponse(BaseModel):
    """The sites the search of the whole dashboard found, the most pressing first."""

    sites: list[SiteMatch]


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


class SiteFollowUpBody(BaseModel):
    """
    The one follow-up of a site, as the owner read it.

    Attributes:
        subject: Its subject.
        body: Its text, paragraphs separated by a blank line; it leaves as it is.
        send_at: When to send it (naive UTC), None to send it now.
    """

    subject: str = Field(..., min_length=1, max_length=300)
    body: str = Field(..., min_length=1, max_length=12000)
    send_at: datetime | None = None


class CarePlanStartBody(BaseModel):
    """The price of a site's monthly care."""

    monthly_price_cents: int = Field(..., ge=100, le=100_000)
