"""
Finds the email address of a business away from its site, when its own pages give none.

The Facebook page the site links to comes first: a business writes its address there. Then the searches the core
runs for a prospect: the business's Facebook page, a wider search whose addresses a judge gives to the business or
not, its phone number in directories. An address whose domain receives no mail is left out, and so is an address on
someone else's domain, read on a Facebook page or found by a search: the agency that built the site or runs its page,
a supplier, or a press agency, is cited next to its name.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, ClassVar

from enums.prospect_search import EmailProofLevel
from enums.website_status import WebsiteStatus
from scrappers.brightdata_client import BrightDataClient
from scrappers.facebook_page_urls import FacebookPageUrl
from services.decision_maker.normalize import fold
from services.prospect_search.candidate_facts import CandidateFacts
from services.prospect_search.candidate_verifier import CandidateVerifier
from services.prospect_search.contact_finder import ContactFinder, EmailDomainCheck
from services.prospect_search.name_in_address import NameInAddress
from services.prospect_search.search_judge import SearchResultLine, search_judge
from services.prospect_search.trade_catalog import TradeCatalog

from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.site_email_finder import BusinessEmail
from devleadhunter_site_care.services.site_reader import HomePageFacts, SiteAddress

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BusinessLookedFor:
    """
    What is known of the business whose address is looked for, read from its site before the search starts.

    Attributes:
        name: The business's name.
        trade: Its trade, as the site holds it.
        city: Its town, None when unknown.
        country: Its country code.
        phone: Its phone number, None when unknown.
        website: The address of its site.
        host: The host of its site.
    """

    name: str
    trade: str
    city: str | None
    country: str
    phone: str | None
    website: str
    host: str

    @classmethod
    def of(cls, site: SiteCareSite) -> BusinessLookedFor:
        """The business of a site."""
        return cls(
            name=site.business_name,
            trade=site.trade,
            city=site.city,
            country=site.country,
            phone=site.phone,
            website=site.website,
            host=site.host,
        )


@dataclass(frozen=True)
class EmailAwayFromSite:
    """
    An address found away from the business's site.

    Attributes:
        email: The address.
        source: Where it was read: ``facebook`` or ``search``.
    """

    email: str
    source: str


class FacebookPageEmails:
    """Reads the address a business gives on its Facebook page."""

    _LINK: ClassVar[re.Pattern[str]] = re.compile(r"""href\s*=\s*["']([^"']*facebook\.com/[^"']*)["']""", re.IGNORECASE)
    _ESCAPED_CHARACTER: ClassVar[re.Pattern[str]] = re.compile(r"\\u([0-9a-fA-F]{4})")
    _ESCAPED_LINE_BREAK: ClassVar[str] = "\\n"
    _SHORTEST_NAME_COMPARED: ClassVar[int] = 5
    _NOT_A_LETTER: ClassVar[re.Pattern[str]] = re.compile(r"[^a-z]")
    _FACEBOOK_DOMAINS: ClassVar[tuple[str, ...]] = ("facebook.com", "fb.com", "meta.com")

    @classmethod
    def page_linked_by(cls, home_html: str, site_host: str, business_name: str) -> str | None:
        """
        The business's own Facebook page among those its home page links to.

        Args:
            home_html: The home page's HTML.
            site_host: The host of the business's site.
            business_name: The business's name.

        Returns:
            The address of the first page named like the site or the business; None when there is none (a share
            button is not a page, and the agency that built the site links to its own).
        """
        for link in cls._LINK.findall(home_html):
            page: str | None = FacebookPageUrl.canonical(link)
            if page is not None and cls.is_page_of(link, site_host, business_name):
                return page
        return None

    @classmethod
    def is_page_of(cls, page_link: str, site_host: str, business_name: str) -> bool:
        """
        Whether a Facebook page is named like a site or its business: a namesake's page gives a stranger's address.

        Args:
            page_link: The address of the page, as it was written.
            site_host: The host of the business's site.
            business_name: The business's name.

        Returns:
            True when the page's address carries the site's name or the business's, names too short to tell left out.
        """
        own_domain: str = SiteAddress.mail_domain_of(site_host)
        is_on_own_domain: bool = site_host.removeprefix("www.") == own_domain
        site_name: str = cls._letters_of(own_domain.rsplit(".", 1)[0]) if is_on_own_domain else ""
        own_names: list[str] = [
            name for name in (site_name, cls._letters_of(business_name)) if len(name) >= cls._SHORTEST_NAME_COMPARED
        ]
        page_name: str = cls._letters_of(page_link.lower().split("facebook.com/", 1)[-1])
        return any(
            name in page_name or (len(page_name) >= cls._SHORTEST_NAME_COMPARED and page_name in name)
            for name in own_names
        )

    @classmethod
    def _letters_of(cls, name: str) -> str:
        """A name reduced to its unaccented lower-case letters, to compare it however it is written."""
        return cls._NOT_A_LETTER.sub("", fold(name))

    @classmethod
    def of(cls, page_html: str, site_host: str) -> str | None:
        """
        The business's address among those a Facebook page holds.

        Args:
            page_html: The HTML of the page, or of its « À propos » tab.
            site_host: The host of the business's site.

        Returns:
            The only address the page gives, or the one on the site's domain when it gives several; None otherwise.
        """
        readable: str = cls._ESCAPED_CHARACTER.sub(
            lambda escaped: chr(int(escaped.group(1), 16)), page_html.replace(cls._ESCAPED_LINE_BREAK, " ")
        )
        emails: list[str] = [
            email
            for email in HomePageFacts.emails_in(readable)
            if not any(email.endswith((f"@{domain}", f".{domain}")) for domain in cls._FACEBOOK_DOMAINS)
        ]
        if len(emails) == 1:
            return emails[0]
        return BusinessEmail.on_domain(emails, SiteAddress.mail_domain_of(site_host))


class EmailsCitedOnTheWeb:
    """Reads an address of a site's own domain that other pages cite: whoever holds the domain holds the address."""

    @staticmethod
    def query_for(website: str) -> str | None:
        """
        The search for the addresses of a site's domain.

        Args:
            website: The address of the business's site.

        Returns:
            « "@domain" », None when the site lives under a domain others share, or is a page inside another site.
        """
        host: str = SiteAddress.host_of(website)
        domain: str = SiteAddress.mail_domain_of(host)
        is_own_domain: bool = SiteAddress.bare_host(host) == domain and SiteAddress.is_a_home_page(website)
        if not is_own_domain or domain in HomePageFacts.PUBLIC_MAILBOX_DOMAINS:
            return None
        return f'"@{domain}"'

    @staticmethod
    def of(results: list[SearchResultLine], host: str) -> str | None:
        """
        The business's address among those the results of the search cite.

        Args:
            results: The results Google gave.
            host: The host of the business's site.

        Returns:
            The address of the site's domain to write to, None when no result cites one.
        """
        results_text: str = " ".join(result.text for result in results)
        return BusinessEmail.on_domain(HomePageFacts.emails_in(results_text), SiteAddress.mail_domain_of(host))


class EmailAwayFromSiteFinder:
    """Looks for a business's address on its Facebook page, by the core's contact searches, then where it is cited."""

    _SECONDS_PER_SITE: ClassVar[float] = 240.0
    _READINGS_OF_A_PAGE: ClassVar[int] = 2
    _ABOUT_TAB: ClassVar[str] = "/about"

    def __init__(self, client: BrightDataClient | None = None) -> None:
        """
        Args:
            client: The client pages and searches go through; the core's own by default.
        """
        self._client: BrightDataClient = client or BrightDataClient()
        self._domain_check: EmailDomainCheck = EmailDomainCheck()

    async def find(
        self, business: BusinessLookedFor, home_html: str | None, refused_emails: Collection[str] = ()
    ) -> EmailAwayFromSite | None:
        """
        Look for the address of a site's business away from the site; a search that fails never raises.

        Args:
            business: The business of the site without an address.
            home_html: The site's home page, None when it could not be read.
            refused_emails: The addresses the business's mail server called unknown: a source that gives one leaves
                the next to look.

        Returns:
            The address and where it was read, None when nothing sure was found or the search took too long.
        """
        if not self._client.is_configured:
            return None
        try:
            async with asyncio.timeout(self._SECONDS_PER_SITE):
                found: EmailAwayFromSite | None = await self._find(business, home_html, refused_emails)
        except TimeoutError:
            logger.info("[SiteCare] the email search away from %s took too long", business.host)
            return None
        except Exception as error:
            logger.warning("[SiteCare] the email search away from %s failed: %s", business.host, error)
            return None
        if found is None or not await self._domain_check.receives_mail(found.email):
            return None
        return found

    async def _find(
        self, business: BusinessLookedFor, home_html: str | None, refused_emails: Collection[str]
    ) -> EmailAwayFromSite | None:
        """The address of the Facebook page the site links to, else what the core's searches give."""
        facts: CandidateFacts = CandidateFacts(
            name=business.name,
            trade_key=business.trade,
            country=business.country,
            origin="site-care",
            city=business.city,
            phone=business.phone,
            website=business.website,
            website_status=WebsiteStatus.LIVE.value,
        )
        linked_page: str | None = (
            FacebookPageEmails.page_linked_by(home_html, business.host, business.name) if home_html else None
        )
        if linked_page is not None:
            on_linked_page: str | None = await self._email_of_facebook_page(linked_page, business.host)
            if (
                on_linked_page is not None
                and on_linked_page not in refused_emails
                and not self._belongs_to_a_third_party(on_linked_page, business, facts)
            ):
                return EmailAwayFromSite(email=on_linked_page, source="facebook")
        await ContactFinder(self._client, search_judge).find(facts, TradeCatalog.resolve(business.trade))
        if facts.refuses_advertising or facts.is_other_business:
            return None
        if (
            facts.email is not None
            and facts.email_proof_level != EmailProofLevel.GUESSED.value
            and facts.email not in refused_emails
            and not self._belongs_to_a_third_party(facts.email, business, facts)
        ):
            return EmailAwayFromSite(email=facts.email, source="search")
        found_page: str | None = facts.facebook_url
        if (
            found_page is not None
            and found_page != linked_page
            and FacebookPageEmails.is_page_of(found_page, business.host, business.name)
        ):
            on_found_page: str | None = await self._email_of_facebook_page(found_page, business.host)
            if (
                on_found_page is not None
                and on_found_page not in refused_emails
                and not self._belongs_to_a_third_party(on_found_page, business, facts)
            ):
                return EmailAwayFromSite(email=on_found_page, source="facebook")
        cited: str | None = await self._email_cited_on_the_web(business)
        if cited is None or cited in refused_emails:
            return None
        return EmailAwayFromSite(email=cited, source="search")

    @staticmethod
    def _belongs_to_a_third_party(email: str, business: BusinessLookedFor, facts: CandidateFacts) -> bool:
        """
        Whether an address is neither on the site's domain, nor on a public mailbox, nor named after the business:
        the agency that built the site or runs its Facebook page, a supplier, or a press agency, writes its own
        address on pages that name the business.
        """
        return (
            bool(BusinessEmail.unexplained_domains([email], business.host))
            and not NameInAddress.domain_names_business(email.rpartition("@")[2], facts)
            and not NameInAddress.email_names_business(email, facts)
        )

    async def _email_cited_on_the_web(self, business: BusinessLookedFor) -> str | None:
        """The address of the site's domain that the pages Google finds for it cite, None when none does."""
        query: str | None = EmailsCitedOnTheWeb.query_for(business.website)
        if query is None:
            return None
        page: dict[str, Any] | None = await self._client.google_parsed(query, country=business.country)
        return EmailsCitedOnTheWeb.of(CandidateVerifier.result_lines(page), business.host) if page else None

    async def _email_of_facebook_page(self, page_url: str, site_host: str) -> str | None:
        """
        The address of a Facebook page, read on the page and on its « À propos » tab at once.

        Facebook often answers a reading with a sign-in wall: the two are read again once before giving up.
        """
        for _ in range(self._READINGS_OF_A_PAGE):
            pages: list[str | BaseException] = await asyncio.gather(
                self._client.fetch(page_url),
                self._client.fetch(f"{page_url.rstrip('/')}{self._ABOUT_TAB}"),
                return_exceptions=True,
            )
            for page_html in pages:
                if isinstance(page_html, str):
                    email: str | None = FacebookPageEmails.of(page_html, site_host)
                    if email is not None:
                        return email
        return None
