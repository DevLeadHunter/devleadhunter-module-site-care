"""What the phone screens' lists receive and return: the home page, « À contacter », « Contactés » (see ``docs/API.md``)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ContactedGroupKey = Literal["replied", "scheduled", "opened", "unopened", "bounced"]


class SiteRow(BaseModel):
    """
    One line of a list, the same on every screen: the business, and one fact under it.

    Attributes:
        id: The site.
        business_name: The business.
        fact: What was seen on its site, or what became of its email.
    """

    id: int
    business_name: str
    fact: str


class FoundSiteRow(SiteRow):
    """
    A line of « À contacter ».

    Attributes:
        day_label: The day the site was found, the title of its group (« Cette nuit », « Dimanche 6 décembre »).
    """

    day_label: str


class HomePill(BaseModel):
    """
    What is new in a block of the home page.

    Attributes:
        label: « +2 cette nuit », « 4 ont ouvert le lien ».
        tone: ``green`` for good news, ``neutral`` otherwise.
    """

    label: str
    tone: Literal["neutral", "green"]


class HomeBlock(BaseModel):
    """
    One block of the home page: a figure, what is new, and its latest lines.

    Attributes:
        key: ``hacked``, ``outdated``, ``contacted`` or ``care``.
        label: Its title.
        count_label: Its figure, written the French way (« 2 426 »).
        pill: What is new, None when nothing is.
        rows: Its latest lines.
        writing_label: The label of the button that writes its most recent sites in a row, None without one.
    """

    key: Literal["hacked", "outdated", "contacted", "care"]
    label: str
    count_label: str
    pill: HomePill | None = None
    rows: list[SiteRow] = Field(default_factory=list[SiteRow])
    writing_label: str | None = None


class SiteHomeResponse(BaseModel):
    """
    The home page of the module.

    Attributes:
        night_note: The line under the title when the search of the night brought nothing because it broke.
        blocks: The blocks, in the order they are shown.
    """

    night_note: str | None = None
    blocks: list[HomeBlock]


class IssueOption(BaseModel):
    """
    A choice of the selector of « À contacter ».

    Attributes:
        key: Its value, sent back as ``issue``.
        label: Its label with its count (« Sites piratés (48) »).
    """

    key: str
    label: str


class ToContactResponse(BaseModel):
    """
    A page of « À contacter ».

    Attributes:
        issue: The choice the page is narrowed to.
        main_issues: The first choices of the selector.
        precise_issues_label: The title of the group of the other choices.
        precise_issues: The other choices, one kind of issue each.
        matching_count: How many sites the choice and the words typed match.
        writing_label: The label of the button that writes the most recent ones in a row, None when there is none.
        empty_label: What the page says when it has no line.
        rows: The page's lines, the most recent first.
    """

    issue: str
    main_issues: list[IssueOption]
    precise_issues_label: str
    precise_issues: list[IssueOption]
    matching_count: int
    writing_label: str | None = None
    empty_label: str | None = None
    rows: list[FoundSiteRow]


class WritingBatchResponse(BaseModel):
    """
    The sites whose emails are written in a row.

    Attributes:
        rows: The sites, in the order their emails are read.
    """

    rows: list[SiteRow]


class WritingBatchBody(BaseModel):
    """
    The sites the assistant prepared, to read again in a row.

    Attributes:
        site_ids: The sites, in the order their emails are read.
    """

    site_ids: list[int] = Field(min_length=1, max_length=50)


class ContactedGroup(BaseModel):
    """
    The sites contacted that stand at the same point.

    Attributes:
        key: ``replied``, ``scheduled``, ``opened``, ``unopened`` or ``bounced``.
        label: Its title with its count (« Ont ouvert le lien · 4 »).
        rows: Its lines, the latest first.
        shown_count: How many lines are shown before the others are asked for.
        more_label: The label that shows the others (« et 13 autres »), None when every line is shown.
    """

    key: ContactedGroupKey
    label: str
    rows: list[SiteRow]
    shown_count: int
    more_label: str | None = None


class ContactedResponse(BaseModel):
    """
    « Contactés ».

    Attributes:
        groups: The groups that hold at least one site, in the order they are shown.
        empty_label: What the page says when nobody was contacted yet.
    """

    groups: list[ContactedGroup]
    empty_label: str | None = None
