"""What the settings routes receive and return (see ``docs/API.md``)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from devleadhunter_site_care.models.owner_settings import DEFAULT_NIGHT_SEARCH_DEPARTMENT_COUNT
from devleadhunter_site_care.services.owner_settings_service import NightSearchSettings


class PriceLine(BaseModel):
    """A correction and its price; None for a correction that is quoted."""

    key: str
    label: str = ""
    price_cents: int | None = Field(default=None, ge=0, le=1_000_000)


class PointSwitch(BaseModel):
    """A point and whether the owner wants it looked at."""

    key: str
    family_label: str = ""
    label: str = ""
    is_enabled: bool = True


class PresenterView(BaseModel):
    """
    Who writes, as the message and the page show him.

    ``name``, ``site_url`` and ``photo_url`` are read from the owner's profile, common to every module: a ``PUT``
    ignores them and only stores ``role`` and ``tagline``.
    """

    name: str = Field(default="", max_length=120)
    role: str = Field(default="", max_length=160)
    tagline: str = Field(default="", max_length=300)
    site_url: str = Field(default="", max_length=300)
    photo_url: str = Field(default="", max_length=500)


class NightSearchView(BaseModel):
    """
    The search the module launches by itself each night.

    A ``PUT`` stores ``is_enabled`` and ``departments_per_night``; the labels, the choices and the next zone are
    written by the API and ignored when sent back.
    """

    is_enabled: bool = True
    departments_per_night: int = Field(
        default=DEFAULT_NIGHT_SEARCH_DEPARTMENT_COUNT,
        ge=NightSearchSettings.FEWEST_DEPARTMENTS,
        le=NightSearchSettings.MOST_DEPARTMENTS,
    )
    label: str = ""
    hint: str = ""
    departments_label: str = ""
    department_count_choices: list[int] = Field(default_factory=list)
    next_zone_label: str = ""


class OwnerSettingsView(BaseModel):
    """
    The owner's settings, read and written in the same shape.

    ``night_search`` left out of a ``PUT`` (an application older than the nightly search) keeps what is stored.
    """

    prices: list[PriceLine]
    monthly_price_cents: int = Field(..., ge=100, le=100_000)
    trigger: str = Field(..., pattern="^(fix|watch)$")
    points: list[PointSwitch]
    presenter: PresenterView
    sender_email: str | None = None
    night_search: NightSearchView | None = None
