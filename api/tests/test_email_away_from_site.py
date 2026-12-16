"""The address of a business looked for away from its site: its Facebook page, then the core's searches."""

from __future__ import annotations

import asyncio

import pytest

from services.prospect_search.contact_finder import EmailDomainCheck

from devleadhunter_site_care.services.email_away_from_site import (
    BusinessLookedFor,
    EmailAwayFromSite,
    EmailAwayFromSiteFinder,
    FacebookPageEmails,
)

_HOST: str = "jardins-guillot.test"
_FACEBOOK_PAGE: str = "https://www.facebook.com/jardinsguillot"
_HOME_PAGE: str = (
    '<a href="https://www.facebook.com/sharer/sharer.php?u=https://jardins-guillot.test">Partager</a>'
    '<a href="https://www.facebook.com/jardinsguillot/">Notre page</a>'
)


class _Pages:
    """Stands for the client pages go through: gives the pages it was told, and finds nothing by search."""

    is_configured: bool = True

    def __init__(self, html_by_url: dict[str, str]) -> None:
        self._html_by_url: dict[str, str] = html_by_url
        self.searches: list[str] = []
        self.readings: list[str] = []

    async def fetch(self, url: str) -> str:
        self.readings.append(url)
        return self._html_by_url.get(url, "")

    async def google_parsed(self, query: str, **_options: object) -> None:
        self.searches.append(query)


def _site() -> BusinessLookedFor:
    return BusinessLookedFor(
        name="Jardins Guillot",
        trade="paysagiste",
        city="Rennes",
        country="FR",
        phone=None,
        website="https://jardins-guillot.test/",
        host=_HOST,
    )


@pytest.fixture(autouse=True)
def every_domain_receives_mail(monkeypatch: pytest.MonkeyPatch) -> None:
    async def receives_mail(_self: EmailDomainCheck, email: str) -> bool:
        return not email.endswith("@sans-courrier.test")

    monkeypatch.setattr(EmailDomainCheck, "receives_mail", receives_mail)


@pytest.fixture(autouse=True)
def emails_found_away_from_sites() -> None:
    """The real search runs here, over pages given by the test."""


def test_the_page_a_site_links_to_is_not_its_share_button() -> None:
    agency_page: str = '<a href="https://facebook.com/AgenceDuPort/">Site réalisé par</a>'

    assert FacebookPageEmails.page_linked_by(agency_page + _HOME_PAGE, _HOST, "Jardins Guillot") == _FACEBOOK_PAGE
    assert FacebookPageEmails.page_linked_by(agency_page, _HOST, "Jardins Guillot") is None


def test_a_facebook_page_gives_its_only_address_or_the_one_of_the_site() -> None:
    one_address: str = '{"text":"jardins.guillot\\u0040courriel-ouest.test"}'
    several: str = "contact@jardins-guillot.test et autre@courriel-ouest.test"

    assert FacebookPageEmails.of(one_address, "jardins-guillot.test") == "jardins.guillot@courriel-ouest.test"
    assert FacebookPageEmails.of(several, "www.jardins-guillot.test") == "contact@jardins-guillot.test"
    assert FacebookPageEmails.of("un@courriel-ouest.test deux@courriel-ouest.test", "jardins-guillot.test") is None
    assert FacebookPageEmails.of("security@facebook.com", "jardins-guillot.test") is None


def test_the_address_is_read_on_the_about_tab_of_the_page_the_site_links_to() -> None:
    pages: _Pages = _Pages({f"{_FACEBOOK_PAGE}/about": "jardins.guillot\\u0040courriel-ouest.test"})

    found: EmailAwayFromSite | None = asyncio.run(EmailAwayFromSiteFinder(pages).find(_site(), _HOME_PAGE))

    assert found == EmailAwayFromSite(email="jardins.guillot@courriel-ouest.test", source="facebook")
    assert pages.searches == []


def test_a_page_without_an_address_leaves_the_searches_of_the_core_to_look() -> None:
    pages: _Pages = _Pages({})

    found: EmailAwayFromSite | None = asyncio.run(EmailAwayFromSiteFinder(pages).find(_site(), _HOME_PAGE))

    assert found is None
    assert pages.readings.count(_FACEBOOK_PAGE) == 2
    assert pages.searches != []


def test_an_address_whose_domain_receives_no_mail_is_left_out() -> None:
    pages: _Pages = _Pages({_FACEBOOK_PAGE: "jardins\\u0040sans-courrier.test"})

    assert asyncio.run(EmailAwayFromSiteFinder(pages).find(_site(), _HOME_PAGE)) is None
