"""The address of a business looked for away from its site: its Facebook page, then the core's searches."""

from __future__ import annotations

import asyncio

import pytest

from enums.prospect_search import EmailProofLevel
from services.prospect_search.candidate_facts import CandidateFacts
from services.prospect_search.contact_finder import ContactFinder, EmailDomainCheck

from devleadhunter_site_care.services.email_away_from_site import (
    BusinessLookedFor,
    EmailAwayFromSite,
    EmailAwayFromSiteFinder,
    EmailsCitedOnTheWeb,
    FacebookPageEmails,
)

_HOST: str = "jardins-guillot.test"
_FACEBOOK_PAGE: str = "https://www.facebook.com/jardinsguillot"
_HOME_PAGE: str = (
    '<a href="https://www.facebook.com/sharer/sharer.php?u=https://jardins-guillot.test">Partager</a>'
    '<a href="https://www.facebook.com/jardinsguillot/">Notre page</a>'
)


class _Pages:
    """Stands for the client pages go through: gives the pages and the search results it was told."""

    is_configured: bool = True

    def __init__(
        self, html_by_url: dict[str, str], results_by_query: dict[str, list[dict[str, str]]] | None = None
    ) -> None:
        self._html_by_url: dict[str, str] = html_by_url
        self._results_by_query: dict[str, list[dict[str, str]]] = results_by_query or {}
        self.searches: list[str] = []
        self.readings: list[str] = []

    async def fetch(self, url: str) -> str:
        self.readings.append(url)
        return self._html_by_url.get(url, "")

    async def google_parsed(self, query: str, **_options: object) -> dict[str, list[dict[str, str]]] | None:
        self.searches.append(query)
        results: list[dict[str, str]] | None = self._results_by_query.get(query)
        return {"organic": results} if results is not None else None


def _business() -> BusinessLookedFor:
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
def domains_receive_mail_but_sans_courrier(monkeypatch: pytest.MonkeyPatch) -> None:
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

    found: EmailAwayFromSite | None = asyncio.run(EmailAwayFromSiteFinder(pages).find(_business(), _HOME_PAGE))

    assert found == EmailAwayFromSite(email="jardins.guillot@courriel-ouest.test", source="facebook")
    assert pages.searches == []


def test_a_page_without_an_address_leaves_the_searches_of_the_core_to_look() -> None:
    pages: _Pages = _Pages({})

    found: EmailAwayFromSite | None = asyncio.run(EmailAwayFromSiteFinder(pages).find(_business(), _HOME_PAGE))

    assert found is None
    assert pages.readings.count(_FACEBOOK_PAGE) == 2
    assert any(query.startswith("site:facebook.com") for query in pages.searches)


def test_an_address_whose_domain_receives_no_mail_is_left_out() -> None:
    pages: _Pages = _Pages({_FACEBOOK_PAGE: "jardins.guillot\\u0040sans-courrier.test"})

    assert asyncio.run(EmailAwayFromSiteFinder(pages).find(_business(), _HOME_PAGE)) is None


def test_an_address_after_an_escaped_line_break_is_read_whole() -> None:
    page: str = '{"text":"Ecrivez-nous\\ncontact\\u0040jardins-guillot.test\\u003c"}'

    assert FacebookPageEmails.of(page, "jardins-guillot.test") == "contact@jardins-guillot.test"
    assert FacebookPageEmails.of("contact@jardinsfb.com", "jardins-guillot.test") == "contact@jardinsfb.com"


@pytest.mark.parametrize(
    ("proof_level", "refuses_advertising", "is_kept"),
    [
        (EmailProofLevel.PUBLISHED.value, False, True),
        (EmailProofLevel.GUESSED.value, False, False),
        (EmailProofLevel.PUBLISHED.value, True, False),
    ],
)
def test_only_a_proven_address_of_a_business_open_to_offers_is_kept_from_a_search(
    monkeypatch: pytest.MonkeyPatch, proof_level: str, refuses_advertising: bool, is_kept: bool
) -> None:
    async def find(_self: ContactFinder, facts: CandidateFacts, _trade: object) -> None:
        facts.email, facts.email_proof_level = "contact@jardins-guillot.test", proof_level
        facts.refuses_advertising = refuses_advertising

    monkeypatch.setattr(ContactFinder, "find", find)

    found: EmailAwayFromSite | None = asyncio.run(EmailAwayFromSiteFinder(_Pages({})).find(_business(), None))

    assert (found == EmailAwayFromSite(email="contact@jardins-guillot.test", source="search")) is is_kept


_CITED_ON_THE_WEB: dict[str, list[dict[str, str]]] = {
    '"@jardins-guillot.test"': [
        {
            "link": "https://www.facebook.com/jardinsguillot/posts/2",
            "title": "Jardins Guillot",
            "description": "Pour un devis : accueil@jardins-guillot.test",
        }
    ]
}


@pytest.mark.parametrize(
    ("email", "is_kept"),
    [
        pytest.param("contact@jardins-guillot.test", True, id="on the site's domain"),
        pytest.param("m.guillot@guillot-paysages.test", True, id="on a domain that spells the business's name"),
        pytest.param("jardins.guillot@courriel-ouest.test", True, id="whose mailbox spells the business's name"),
        pytest.param("patron@telenet.be", True, id="on a public mailbox"),
        pytest.param("service@createur-de-sites.test", False, id="of the agency that built the site"),
        pytest.param("contact@agence-de-presse.test", False, id="of a press office"),
        pytest.param("contact@jardins.test", False, id="on a domain that holds a word of the business's name only"),
    ],
)
def test_an_address_a_search_finds_on_someone_else_s_domain_gives_way_to_the_next_search(
    monkeypatch: pytest.MonkeyPatch, email: str, is_kept: bool
) -> None:
    async def find(_self: ContactFinder, facts: CandidateFacts, _trade: object) -> None:
        facts.email, facts.email_proof_level = email, EmailProofLevel.PUBLISHED.value

    monkeypatch.setattr(ContactFinder, "find", find)

    found: EmailAwayFromSite | None = asyncio.run(
        EmailAwayFromSiteFinder(_Pages({}, _CITED_ON_THE_WEB)).find(_business(), None)
    )

    assert found == EmailAwayFromSite(email=email if is_kept else "accueil@jardins-guillot.test", source="search")


@pytest.mark.parametrize(
    ("email", "is_kept"),
    [
        pytest.param("jardins.guillot@courriel-ouest.test", True, id="whose mailbox spells the business's name"),
        pytest.param("patron@orange.fr", True, id="on a public mailbox"),
        pytest.param("patron@protonmail.ch", True, id="on a swiss public mailbox"),
        pytest.param("service@createur-de-sites.test", False, id="of the agency that runs the page"),
        pytest.param("commandes@pieces-auto-ouest.test", False, id="of a supplier"),
    ],
)
def test_an_address_the_page_a_site_links_to_gives_on_someone_else_s_domain_gives_way_to_the_searches(
    email: str, is_kept: bool
) -> None:
    pages: _Pages = _Pages({f"{_FACEBOOK_PAGE}/about": email.replace("@", "\\u0040")}, _CITED_ON_THE_WEB)

    found: EmailAwayFromSite | None = asyncio.run(EmailAwayFromSiteFinder(pages).find(_business(), _HOME_PAGE))

    assert found == (
        EmailAwayFromSite(email=email, source="facebook")
        if is_kept
        else EmailAwayFromSite(email="accueil@jardins-guillot.test", source="search")
    )


@pytest.mark.parametrize(
    ("email", "is_kept"),
    [
        pytest.param("jardins.guillot@courriel-ouest.test", True, id="whose mailbox spells the business's name"),
        pytest.param("service@createur-de-sites.test", False, id="of the agency that runs the page"),
    ],
)
def test_an_address_the_page_a_search_finds_gives_on_someone_else_s_domain_gives_way_to_the_next_search(
    monkeypatch: pytest.MonkeyPatch, email: str, is_kept: bool
) -> None:
    found_page: str = "https://www.facebook.com/jardins.guillot.rennes"

    async def find(_self: ContactFinder, facts: CandidateFacts, _trade: object) -> None:
        facts.facebook_url = found_page

    monkeypatch.setattr(ContactFinder, "find", find)
    pages: _Pages = _Pages({f"{found_page}/about": email.replace("@", "\\u0040")}, _CITED_ON_THE_WEB)

    found: EmailAwayFromSite | None = asyncio.run(EmailAwayFromSiteFinder(pages).find(_business(), None))

    assert found == (
        EmailAwayFromSite(email=email, source="facebook")
        if is_kept
        else EmailAwayFromSite(email="accueil@jardins-guillot.test", source="search")
    )


def test_an_address_the_mail_server_called_unknown_leaves_the_next_search_to_look(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def find(_self: ContactFinder, facts: CandidateFacts, _trade: object) -> None:
        facts.email, facts.email_proof_level = "contact@jardins-guillot.test", EmailProofLevel.PUBLISHED.value

    monkeypatch.setattr(ContactFinder, "find", find)
    pages: _Pages = _Pages({f"{_FACEBOOK_PAGE}/about": "jardins.guillot\\u0040courriel-ouest.test"})

    found: EmailAwayFromSite | None = asyncio.run(
        EmailAwayFromSiteFinder(pages).find(_business(), _HOME_PAGE, ["jardins.guillot@courriel-ouest.test"])
    )

    assert found == EmailAwayFromSite(email="contact@jardins-guillot.test", source="search")


def test_the_page_of_a_namesake_found_by_a_search_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    namesake_page: str = "https://www.facebook.com/guillotgroup"

    async def find(_self: ContactFinder, facts: CandidateFacts, _trade: object) -> None:
        facts.facebook_url = namesake_page

    monkeypatch.setattr(ContactFinder, "find", find)
    pages: _Pages = _Pages({namesake_page: "info\\u0040guillotgroup.test"})

    assert asyncio.run(EmailAwayFromSiteFinder(pages).find(_business(), None)) is None
    assert pages.readings == []


def test_an_address_of_the_site_s_domain_cited_by_another_page_is_taken_when_nothing_else_is_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def find(_self: ContactFinder, _facts: CandidateFacts, _trade: object) -> None:
        return None

    monkeypatch.setattr(ContactFinder, "find", find)
    cited: list[dict[str, str]] = [
        {
            "link": "https://annuaire-ouest.test/paysagistes",
            "title": "Annuaire des paysagistes",
            "description": "Email : voisin@courriel-ouest.test",
        },
        {
            "link": "https://www.facebook.com/jardinsguillot/posts/1",
            "title": "Jardins Guillot",
            "description": "Écrivez-nous à Contact@Jardins-Guillot.TEST pour un devis.",
        },
    ]
    pages: _Pages = _Pages({}, {'"@jardins-guillot.test"': cited})

    found: EmailAwayFromSite | None = asyncio.run(EmailAwayFromSiteFinder(pages).find(_business(), None))

    assert found == EmailAwayFromSite(email="contact@jardins-guillot.test", source="search")


def test_no_address_is_looked_for_under_a_domain_other_sites_share() -> None:
    assert EmailsCitedOnTheWeb.query_for("https://www.jardins-guillot.test/") == '"@jardins-guillot.test"'
    assert EmailsCitedOnTheWeb.query_for("https://jardins-guillot.pagesperso-ouest.test/") is None
    assert EmailsCitedOnTheWeb.query_for("https://artisans-ouest.test/membres/jardins-guillot") is None
    assert EmailsCitedOnTheWeb.query_for("https://gmail.com/") is None
