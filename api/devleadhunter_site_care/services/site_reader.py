"""
Reads a business website the way a visitor does: one request for its home page, and the public DNS of its domain.

Nothing is submitted, no hidden path is requested, no login is tried. What is read is kept as plain facts
(:class:`SiteReading`); the twelve points they add up to are decided elsewhere
(:mod:`devleadhunter_site_care.services.site_points`). Looking for a business's email address opens a few more
public pages (:mod:`devleadhunter_site_care.services.site_email_finder`), and so does reading the signs of a hack,
which also asks for the home page as other readers than a visitor
(:mod:`devleadhunter_site_care.services.site_hack_signs`).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
import re
import ssl
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime
from html import unescape
from types import TracebackType
from typing import Any, ClassVar
from urllib.parse import urlparse

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx

from core.clock import naive_utc_now
from scrappers.email_candidate_scoring import GENERIC_EMAIL_PROVIDERS
from services.prospect_search.trade_catalog import TradeCatalog, TradeProfile
from services.public_url_guard import PublicOnlyAsyncTransport
from services.text_normalizer import TextNormalizer
from services.website_liveness_service import WebsiteLivenessService

from devleadhunter_site_care.catalog import NOT_AN_OWN_SITE_HOSTS, OUTLET_LIST_PAGES, AddressDoubt

logger = logging.getLogger(__name__)

_CERTIFICATE_DATE_FORMAT: str = "%b %d %H:%M:%S %Y %Z"
_STORED_DATE_FORMAT: str = "%Y-%m-%dT%H:%M:%S"


@dataclass(frozen=True)
class GamblingLink:
    """
    A link of a page whose address or words sell gambling.

    Attributes:
        position: Where it starts in the page.
        host: The host it leads to.
        address: Where it leads, host and path without the scheme (« x.com/bahis-hesabi »).
        words: The words it shows, empty when it shows none.
    """

    position: int
    host: str
    address: str
    words: str


@dataclass(frozen=True)
class OutsideLink:
    """
    A link of a page that leaves the site.

    Attributes:
        position: Where it starts in the page.
        host: The host it leads to, without « www. ».
        href: Its address as the page writes it.
        label: The words it shows as the page writes them, empty when it shows none.
    """

    position: int
    host: str
    href: str
    label: str

    @property
    def address(self) -> str:
        """Where it leads, host and path without the scheme (« x.com/bahis-hesabi »)."""
        return f"{self.host}{urlparse(self.href).path.rstrip('/')}"[: HomePageFacts.LINK_ADDRESS_LONGEST]

    @property
    def words(self) -> str:
        """The words it shows, as a visitor would read them."""
        return re.sub(r"\s+", " ", unescape(self.label)).strip()


@dataclass(frozen=True)
class HiddenGamblingLink:
    """
    A gambling link a page hides, as it is kept with the reading.

    Attributes:
        words: The words it shows, empty when it shows none.
        address: Where it leads, host and path without the scheme.
    """

    words: str
    address: str


@dataclass(frozen=True)
class HackSign:
    """
    A sign that someone else writes on a site, as it is kept with the reading.

    Attributes:
        kind: Which sign (a :class:`HackSignKind` value).
        details: What was seen, in the words shown to the owner: a title, links with where they lead, addresses.
        is_sure: False while only a difference was seen, which may have an honest reason; such a sign is kept for
            the record and never told to the owner.
        search_word: A word of the hidden text that the browser's page search (Ctrl + F) finds, None when there is
            none.
        compared_with: The business's own page, as the visitor sees it, next to which an unsure sign was seen.
    """

    kind: str
    details: list[str] = field(default_factory=list)
    is_sure: bool = True
    search_word: str | None = None
    compared_with: str | None = None


@dataclass(frozen=True)
class ServedPage:
    """
    A page as a site served it to one of its readers.

    Attributes:
        status_code: Its HTTP status.
        url: The address it was finally served from.
        html: Its text.
    """

    status_code: int
    url: str
    html: str


@dataclass
class SiteReading:
    """
    What one read of a site's home page and DNS showed.

    Attributes:
        host: The site's host, as typed in its address.
        read_at: When it was read (naive UTC).
        error: Why the site could not be reached at all, None when a page came back.
        timed_out: Whether the site was too slow to answer, which says nothing about its being online.
        status_code: HTTP status of the home page.
        https: ``ok``, ``absent`` (the site only answers in http), ``invalid_certificate`` or ``redirects_to_http``.
        certificate_end: When the certificate expires (naive UTC).
        powered_by: The ``X-Powered-By`` header, where a server names its PHP version.
        generators: The ``generator`` meta tags.
        cms: The software or builder recognised on the page.
        has_viewport: Whether the page declares a mobile viewport.
        has_description: Whether the page has a meta description.
        has_structured_data: Whether the page carries JSON-LD.
        has_tel_link: Whether a phone number is a ``tel:`` link.
        shows_phone: Whether a phone number is written on the page.
        page_digits: Every digit of the visible text and the ``tel:`` links, to look a known number up in.
        emails: The email addresses shown on the page, six at most.
        copyright_years: The years written next to a copyright mark.
        gambling_links: The outside gambling sites the page links to.
        has_hidden_gambling_link: Whether one of those links is hidden from the visitor, the mark of a hacked page.
        hidden_gambling_links: The hidden ones, with their words and where they lead, five at most.
        hidden_gambling_word: A gambling word the hidden text holds and the rest of the page does not, which the
            browser's page search (Ctrl + F) finds; None when the hidden text cannot be found that way.
        has_gambling_title: Whether the page's own title sells gambling.
        has_title_in_another_alphabet: Whether the page's own title is written in an alphabet no French business
            writes its name in (Chinese, Japanese, Korean, Thai, Cyrillic).
        is_foreign_page_with_planted_content: Whether the home page is not written in French and the site
            shows what hacks plant: the address is then someone else's site rather than a hacked one.
        is_articles_page_with_planted_content: Whether the home page is only a site of articles that presents no
            business, and the site shows what hacks plant: the address is then someone else's site as well.
        hack_signs: The signs that someone else writes on the site, other than hidden gambling links.
        home_html: The home page's text, kept only until the signs of a hack are read.
        home_url: The address the home page was served from, kept only until the signs of a hack are read.
        host_on_another_domain: The host the home page was finally served from, when it is on another domain.
        leads_to_a_page_inside_another_domain: Whether the address led to a page inside a site on another domain
            (a hotel's page in a directory, a shelf in a chain's shop) rather than to its home page.
        has_mail_server: Whether the domain receives mail (MX); None when the lookup failed.
        has_spf: Whether the domain declares its senders; None when the lookup failed.
        has_dmarc: Whether the domain has a DMARC rule; None when the lookup failed.
        shown_mail_domains: For each domain of a shown address, whether it receives mail (None: lookup failed).
    """

    host: str
    read_at: datetime
    error: str | None = None
    timed_out: bool = False
    status_code: int | None = None
    https: str | None = None
    certificate_end: datetime | None = None
    powered_by: str | None = None
    generators: list[str] = field(default_factory=list)
    cms: str | None = None
    has_viewport: bool = False
    has_description: bool = False
    has_structured_data: bool = False
    has_tel_link: bool = False
    shows_phone: bool = False
    page_digits: str = ""
    emails: list[str] = field(default_factory=list)
    copyright_years: list[int] = field(default_factory=list)
    gambling_links: list[str] = field(default_factory=list)
    has_hidden_gambling_link: bool = False
    hidden_gambling_links: list[HiddenGamblingLink] = field(default_factory=list)
    hidden_gambling_word: str | None = None
    has_gambling_title: bool = False
    has_title_in_another_alphabet: bool = False
    is_foreign_page_with_planted_content: bool = False
    is_articles_page_with_planted_content: bool = False
    hack_signs: list[HackSign] = field(default_factory=list)
    home_html: str = ""
    home_url: str = ""
    host_on_another_domain: str | None = None
    leads_to_a_page_inside_another_domain: bool = False
    has_mail_server: bool | None = None
    has_spf: bool | None = None
    has_dmarc: bool | None = None
    shown_mail_domains: dict[str, bool | None] = field(default_factory=dict)

    @property
    def was_reached(self) -> bool:
        """Whether the site is there: a page came back, or it was only too slow to answer in time."""
        return self.timed_out or (self.error is None and self.status_code is not None)

    @property
    def was_read(self) -> bool:
        """Whether the home page itself was read (a refusal or an error page is not the home page)."""
        return self.error is None and self.status_code is not None and 200 <= self.status_code < 300

    @property
    def address_doubt(self) -> AddressDoubt | None:
        """Why the address may no longer be the business's own, None when nothing says so."""
        if not self.was_read:
            return None
        if self.host_on_another_domain is not None and (
            self.gambling_links
            or self.has_gambling_title
            or HomePageFacts.is_gambling_host(self.host_on_another_domain)
        ):
            return AddressDoubt.LEADS_TO_GAMBLING_SITE
        if (
            self.host_on_another_domain is not None
            and self.leads_to_a_page_inside_another_domain
            and not SiteAddress.carries_the_name_of(self.host_on_another_domain, self.host)
        ):
            return AddressDoubt.LEADS_TO_PAGE_ON_ANOTHER_SITE
        if self.has_gambling_title:
            return AddressDoubt.TITLE_SELLS_GAMBLING
        if self.has_title_in_another_alphabet:
            return AddressDoubt.TITLE_IN_ANOTHER_ALPHABET
        if self.is_foreign_page_with_planted_content:
            return AddressDoubt.FOREIGN_PAGE_WITH_PLANTED_CONTENT
        if self.is_articles_page_with_planted_content:
            return AddressDoubt.ARTICLES_PAGE_WITH_PLANTED_CONTENT
        if self.gambling_links and not self.has_hidden_gambling_link:
            return AddressDoubt.VISIBLE_GAMBLING_LINK
        return None

    @property
    def shows_a_hack(self) -> bool:
        """Whether the reading holds what a sheet tells as a hack: hidden gambling links, or a sure sign."""
        return self.has_hidden_gambling_link or any(sign.is_sure for sign in self.hack_signs)

    @property
    def emails_that_can_be_written_to(self) -> list[str]:
        """The addresses the page shows, without those on a domain that has no mail server."""
        return self.without_addresses_that_receive_no_mail(self.emails)

    def without_addresses_that_receive_no_mail(self, emails: list[str]) -> list[str]:
        """
        Addresses found for the site, without those on a domain the check found without a mail server.

        Args:
            emails: The addresses.

        Returns:
            Those that can be written to, in the same order.
        """
        return [email for email in emails if not self.has_no_mail_server_for(email)]

    def has_no_mail_server_for(self, email: str) -> bool:
        """
        Whether the check found that the domain of an address receives no mail.

        Args:
            email: The address.

        Returns:
            True when the domain was looked up and has no mail server: the site's own, or the domain of an address
            its home page shows. False when it has one, when the lookup failed, and for a domain never looked up.
        """
        domain: str = email.split("@")[-1]
        if domain == SiteAddress.mail_domain_of(self.host):
            return self.has_mail_server is False
        return self.shown_mail_domains.get(domain) is False

    def to_json(self) -> dict[str, Any]:
        """The reading as a JSON-ready dictionary."""
        stored: dict[str, Any] = asdict(self)
        stored["read_at"] = self.read_at.strftime(_STORED_DATE_FORMAT)
        stored["certificate_end"] = self.certificate_end.strftime(_STORED_DATE_FORMAT) if self.certificate_end else None
        # The digits and the home page only serve what is read right after it.
        for unstored in ("page_digits", "home_html", "home_url"):
            stored.pop(unstored)
        return stored

    @classmethod
    def from_json(cls, stored: dict[str, Any]) -> SiteReading:
        """
        Read a stored reading back.

        Args:
            stored: What :meth:`to_json` wrote.

        Returns:
            The reading, without the page's digits.
        """
        values: dict[str, Any] = {key: value for key, value in stored.items() if key in cls.__dataclass_fields__}
        values["read_at"] = datetime.strptime(stored["read_at"], _STORED_DATE_FORMAT)
        certificate_end: str | None = stored.get("certificate_end")
        values["certificate_end"] = datetime.strptime(certificate_end, _STORED_DATE_FORMAT) if certificate_end else None
        values["hidden_gambling_links"] = [
            HiddenGamblingLink(words=str(link.get("words", "")), address=str(link.get("address", "")))
            for link in stored.get("hidden_gambling_links") or []
            if isinstance(link, dict)
        ]
        values["hack_signs"] = [
            HackSign(
                kind=str(sign.get("kind", "")),
                details=[str(detail) for detail in sign.get("details") or []],
                is_sure=bool(sign.get("is_sure", True)),
                search_word=sign.get("search_word") or None,
                compared_with=sign.get("compared_with") or None,
            )
            for sign in stored.get("hack_signs") or []
            if isinstance(sign, dict)
        ]
        return cls(**values)


class SiteAddress:
    """Reads the parts of a website address."""

    _LANGUAGE_PATH_SEGMENT: ClassVar[re.Pattern[str]] = re.compile(r"[a-z]{2}(?:[-_][a-z]{2})?")
    _HOME_PAGE_PATHS: ClassVar[frozenset[str]] = frozenset(
        {"", "fr", "en", "home", "accueil", "index.html", "index.php"}
    )
    _SHORTEST_NAME_HELD: ClassVar[int] = 4

    @staticmethod
    def host_of(website: str) -> str:
        """
        The host of a website address.

        Args:
            website: The address, with or without its scheme.

        Returns:
            The host in lower case, empty when the address has none.
        """
        return urlparse(website if "//" in website else f"https://{website}").netloc.lower().split("@")[-1]

    @staticmethod
    def is_a_mailbox(website: str) -> bool:
        """
        Whether an address given for a site is a mailbox (« contact@orange.fr », « mailto:… »).

        Args:
            website: The address, with or without its scheme.

        Returns:
            True when an « @ » stands before the host: what follows it is the mailbox's provider, never the
            business's site.
        """
        written: str = website.strip().lower()
        if written.startswith("mailto:"):
            return True
        return "@" in urlparse(written if "//" in written else f"https://{written}").netloc

    @classmethod
    def is_an_outlet_page(cls, website: str) -> bool:
        """
        Whether an address leads to one outlet's page on a network's site (« …/garages/dijon »).

        Args:
            website: The address, with or without its scheme.

        Returns:
            True when its path goes through the page that lists the network's outlets (« garages », « agences »…)
            on to one of them; a page of a business's own site (« /contact », « /agence/ ») is no outlet's.
        """
        path: str = urlparse(website if "//" in website else f"https://{website}").path.lower()
        segments: list[str] = [segment for segment in path.split("/") if segment]
        while segments and cls._LANGUAGE_PATH_SEGMENT.fullmatch(segments[0]):
            segments.pop(0)
        return len(segments) > 1 and segments[0] in OUTLET_LIST_PAGES

    @classmethod
    def is_a_home_page(cls, website: str) -> bool:
        """
        Whether an address leads to a site's home page, not to a page inside a site (« …/membres/guillot »).

        Args:
            website: The address, with or without its scheme.

        Returns:
            True when its path is empty or names the home page (« /fr/ », « /index.php »).
        """
        path: str = urlparse(website if "//" in website else f"https://{website}").path
        return path.strip("/").lower() in cls._HOME_PAGE_PATHS

    @staticmethod
    def bare_host(host: str) -> str:
        """The host without « www. », as a visitor names the site."""
        return host.removeprefix("www.")

    @staticmethod
    def folded_host(host: str) -> str:
        """
        A host the way the database compares two of them: neither capitals nor accents tell them apart.

        Args:
            host: A site's host.

        Returns:
            The host in lower case, its accents dropped (« café-guillot.test » → « cafe-guillot.test »): two hosts
            with the same answer are one site to the database, which refuses to store the second.
        """
        return TextNormalizer.fold(host)

    @staticmethod
    def page_of(url: str) -> str:
        """
        The page an address leads to, the same for two links to one page.

        Args:
            url: A page's address.

        Returns:
            The address without the section it points at nor its closing slash.
        """
        return url.split("#")[0].rstrip("/")

    @staticmethod
    def mail_domain_of(host: str) -> str:
        """
        The domain a business on this host sends its mail from.

        Args:
            host: The site's host.

        Returns:
            The last two labels of the host.
        """
        labels: list[str] = SiteAddress.bare_host(host).split(".")
        return ".".join(labels[-2:]) if len(labels) > 2 else ".".join(labels)

    @staticmethod
    def host_on_another_domain(host: str, page_url: str) -> str | None:
        """
        The host a page was served from, when the site's address led to another domain.

        Args:
            host: The site's host.
            page_url: The address the page finally came from, once the redirects were followed.

        Returns:
            That host without « www. », None when the page stayed on the site's own domain.
        """
        page_host: str = SiteAddress.bare_host(SiteAddress.host_of(page_url))
        is_same_domain: bool = SiteAddress.mail_domain_of(page_host) == SiteAddress.mail_domain_of(host)
        return None if is_same_domain or not page_host else page_host

    @staticmethod
    def carries_the_name_of(other_host: str, host: str) -> bool:
        """
        Whether the domain a site's address led to carries the site's name.

        Args:
            other_host: The host the address led to.
            host: The site's host.

        Returns:
            True when one name holds the other, hyphens apart: « restaurant-guillot.test » or « guillot.example »
            next to « guillot.test ». False for a name of its own, such as a directory's or a network's.
        """
        shorter, longer = sorted(
            (SiteAddress.mail_domain_of(each).split(".")[0].replace("-", "") for each in (other_host, host)), key=len
        )
        return shorter == longer or (len(shorter) >= SiteAddress._SHORTEST_NAME_HELD and shorter in longer)

    @staticmethod
    def is_own_site(
        website: str, host: str, business_name: str, typed_trade: str, google_category: str | None = None
    ) -> bool:
        """
        Whether an address is the business's own site.

        Args:
            website: The site's address.
            host: Its host without « www. ».
            business_name: The business.
            typed_trade: Its trade, as the source names it.
            google_category: The category of its Google listing, when it has one.

        Returns:
            False for an email address, a mailbox provider's own site (« orange.fr »), a page on someone else's
            platform, a directory's mini-site or a network's outlet.
        """
        if SiteAddress.is_a_mailbox(website) or host in HomePageFacts.PUBLIC_MAILBOX_DOMAINS:
            return False
        if SiteAddress.is_an_outlet_page(website) or any(marker in host for marker in NOT_AN_OWN_SITE_HOSTS):
            return False
        if WebsiteLivenessService.is_placeholder_host(WebsiteLivenessService.normalize_url(website)):
            return False
        profile: TradeProfile = TradeCatalog.resolve(typed_trade)
        return (
            profile.brand_of_site(website) is None and profile.brand_outlet_of(business_name, google_category) is None
        )


@dataclass(frozen=True)
class HiddenBlock:
    """
    A block of a page that its style hides from the visitor.

    Attributes:
        start: Where its opening tag starts in the page.
        content_start: Where its content starts, right after the opening tag.
        content_end: Where its content ends, at its closing tag (the page's end when it never closes).
        is_found_by_page_search: Whether the browser's page search (Ctrl + F) finds its text: true when it is only
            pushed off the screen, shrunk or transparent, false when the page does not draw it at all.
        is_hidden_by_a_coded_script: Whether a script of the page, coded so that no one reads it, pushes it off the
            screen, which no honest business does.
    """

    start: int
    content_start: int
    content_end: int
    is_found_by_page_search: bool
    is_hidden_by_a_coded_script: bool = False


class HomePageFacts:
    """Reads the facts of a home page out of its HTML."""

    PUBLIC_MAILBOX_DOMAINS: ClassVar[frozenset[str]] = GENERIC_EMAIL_PROVIDERS | frozenset(
        {
            "aol.fr",
            "libertysurf.fr",
            "aliceadsl.fr",
            "club-internet.fr",
            "cegetel.net",
            "nordnet.fr",
            "noos.fr",
            "9online.fr",
            "mac.com",
            "outlook.be",
            "live.be",
            "yahoo.be",
            "belgacom.net",
            "scarlet.be",
            "hotmail.ch",
            "netplus.ch",
            "vtxnet.ch",
            "swissonline.ch",
            "protonmail.ch",
            "pm.me",
            "tiscali.fr",
            "pandora.be",
            "gmx.de",
            "web.de",
        }
    )
    # Technical marks only (a path, a script host, a generator): a page that merely talks about a tool is not built with it.
    CMS_MARKERS: ClassVar[tuple[tuple[str, tuple[str, ...]], ...]] = (
        ("WordPress", ("wp-content/", "wp-includes/")),
        ("Joomla", ("/media/jui/", "/media/system/js/", 'content="joomla!')),
        ("Wix", ("static.wixstatic.com", "static.parastorage.com")),
        ("Jimdo", ("jimdofree.com", "jimstatic.com", "jimdosite.com")),
        ("Squarespace", ("static1.squarespace.com", "squarespace-cdn.com")),
        ("Webflow", ("data-wf-site", "assets.website-files.com")),
        ("PrestaShop", ("var prestashop", 'content="prestashop')),
        ("Drupal", ("drupal-settings-json", "/sites/default/files/")),
        ("Shopify", ("cdn.shopify.com",)),
        ("Solocal", ("site-privilege.pagesjaunes", "solocal.com/")),
        ("Local.fr", ("cdn.local.fr", "static.local.fr")),
        ("Simplébo", ("simplebo.net", "simplebo.fr")),
        ("e-monsite", ("e-monsite.com",)),
        ("Webador", ("webador.com", "jouwweb")),
        ("Odoo", ("/web/assets/", 'content="odoo')),
        ("Duda", ("dudaone.com", "multiscreensite.com")),
        ("Linkeo", ("linkeo.com",)),
        ("Webnode", ("webnode.page", "webnode.com")),
        ("GoDaddy", ("img1.wsimg.com",)),
        ("IONOS", ("website-start.de", "ionos-website")),
        ("Hostinger", ('content="hostinger', "zyrosite.com")),
    )
    # Words no honest local business uses; « casino » alone is left out on purpose (a supermarket, a town's casino).
    GAMBLING_PATTERNS: ClassVar[tuple[re.Pattern[str], ...]] = tuple(
        re.compile(pattern, re.IGNORECASE)
        for pattern in (
            r"(?<![éÉ])bahis",
            r"\b(?:bets10|betcio|casibom|cratosroyalbet|dedebet|dinamobet|grandpashabet|holiganbet|imajbet|jojobet"
            r"|matadorbet|matbet|meritking|romabet|sahabet|sekabet|ultrabet)\b",
            r"\btogel\b",
            r"\btoto\s+macau\b",
            r"\b(?:gacor|maxwin|terpercaya)\b",
            r"\bslot\s*gacor\b",
            r"\bslot\s+online\b",
            r"\bsitus\s+(?:slot|judi|togel|toto)\b",
            r"\bbandar\s+(?:slot|togel|toto)\b",
            r"\bjudi\s+(?:online|slot|bola)\b",
            r"\bdeneme\s+bonusu\b",
            r"\bsbobet\b",
            r"\bcasino\s+(?:online|en\s+ligne|siteleri)\b",
            r"\bonline\s+casino\b",
            r"\bmachines?\s+à\s+sous\s+en\s+ligne\b",
            r"\bpoker\s+online\b",
            r"\bbonus\s+veren\b",
        )
    )
    _OUTSIDE_LINK: ClassVar[re.Pattern[str]] = re.compile(
        r'<a[^>]+href=["\'](?P<href>https?://[^"\']+)["\'][^>]*>(?P<label>[^<]{0,120})', re.IGNORECASE
    )
    _STYLED_TAG: ClassVar[re.Pattern[str]] = re.compile(
        r"<(?P<tag>[a-z][a-z0-9]*)\b[^>]*?(?<![\w-])style\s*=\s*"
        r"(?P<quote>[\"'])(?P<style>(?:(?!(?P=quote)).)*)(?P=quote)[^>]*>",
        re.IGNORECASE,
    )
    _HIDING_STYLE: ClassVar[re.Pattern[str]] = re.compile(
        r"(?<![\w-])(?:display\s*:\s*none|visibility\s*:\s*hidden"
        r"|(?:left|top|right|bottom|text-indent|margin-left|margin-top)\s*:\s*-\d{3,}"
        r"|(?:width|height|max-width|max-height|font-size|opacity)\s*:\s*0(?![.\d]))",
        re.IGNORECASE,
    )
    _UNDRAWN_STYLE: ClassVar[re.Pattern[str]] = re.compile(
        r"(?<![\w-])(?:display\s*:\s*none|visibility\s*:\s*hidden)", re.IGNORECASE
    )
    INLINE_SCRIPT: ClassVar[re.Pattern[str]] = re.compile(
        r"<script\b(?![^>]*\bsrc\s*=)[^>]*>(?P<code>.*?)</script\s*>", re.IGNORECASE | re.DOTALL
    )
    _CODED_SCRIPT_CALL: ClassVar[re.Pattern[str]] = re.compile(r"\b(?:atob|fromCharCode)\s*\(")
    _BASE64_TEXT: ClassVar[re.Pattern[str]] = re.compile(r"[\"']([A-Za-z0-9+/]{40,}={0,2})[\"']")
    _CHARACTER_CODES: ClassVar[re.Pattern[str]] = re.compile(r"\d{1,7}(?:\s*[;,]\s*\d{1,7}){9,}")
    _ELEMENT_BY_ID: ClassVar[re.Pattern[str]] = re.compile(
        r"getElementById\(\s*[\"'](?P<by_id>[\w-]+)[\"']|querySelector\(\s*[\"'][a-z]*#(?P<by_selector>[\w-]+)[\"']",
        re.IGNORECASE,
    )
    HIDDEN_GAMBLING_LINKS_KEPT: ClassVar[int] = 5
    LINK_ADDRESS_LONGEST: ClassVar[int] = 80
    SEARCHABLE_GAMBLING_WORDS: ClassVar[tuple[str, ...]] = (
        "casino",
        "bahis",
        "poker",
        "jackpot",
        "roulette",
        "blackjack",
        "slot",
        "grandpashabet",
        "jojobet",
        "casibom",
        "matadorbet",
        "holiganbet",
    )
    _TAGS_WITHOUT_CONTENT: ClassVar[frozenset[str]] = frozenset(
        {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
    )
    _GAMBLING_HOST: ClassVar[re.Pattern[str]] = re.compile(r"casino|poker|togel|bahis|slot\d|bet\d|\dbet")
    _INDONESIAN_WORDS: ClassVar[frozenset[str]] = frozenset(
        {
            "resmi", "situs", "terbesar", "terbaik", "terpercaya", "paling", "bermain", "untuk", "akses", "pasti",
            "tempat", "setiap", "kemenangan", "gampang", "menang", "daftar", "bandar", "dengan", "yang", "megah",
            "gacor", "maxwin", "togel", "taruhan", "ramalan", "angka", "terlengkap", "tebak",
        }
    )  # fmt: skip
    _WORDS_A_SMALL_FRENCH_WORD_VOUCHES_FOR: ClassVar[int] = 20
    _SMALL_FRENCH_WORDS: ClassVar[frozenset[str]] = frozenset(
        {
            "le", "la", "les", "des", "et", "pour", "vous", "nous", "votre", "notre", "sur", "dans", "une", "du",
            "est", "au", "aux", "avec", "nos", "vos", "de", "en", "un", "à", "ou", "qui", "que",
        }
    )  # fmt: skip
    _SMALL_ENGLISH_WORDS: ClassVar[frozenset[str]] = frozenset(
        {
            "the", "and", "of", "to", "in", "for", "with", "your", "our", "is", "on", "at", "by", "this", "that",
            "you", "we", "are", "my", "from", "it", "as", "or", "be", "about",
        }
    )  # fmt: skip
    _WORDS_READ_TO_TELL_A_LANGUAGE: ClassVar[int] = 600
    _FEWEST_WORDS_TO_TELL_A_LANGUAGE: ClassVar[int] = 60
    _OTHER_ALPHABET: ClassVar[re.Pattern[str]] = re.compile(
        r"[\u0400-\u04ff\u0e00-\u0e7f\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]"
    )
    _EMAIL_ADDRESS: ClassVar[str] = r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
    _IGNORED_EMAIL_MARKS: ClassVar[tuple[str, ...]] = ("sentry", "wixpress", "example", "domaine.", "votre-", "nom@")
    _IMAGE_SUFFIXES: ClassVar[tuple[str, ...]] = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")
    _EMAILS_KEPT_WITH_A_READING: ClassVar[int] = 6

    @classmethod
    def read_into(cls, reading: SiteReading, html: str, page_url: str) -> None:
        """
        Fill a reading with what the home page shows.

        Args:
            reading: The reading being built.
            html: The page's HTML.
            page_url: The address the page was served from, to resolve its links.
        """
        lowered: str = html.lower()
        visible: str = cls.visible_text(html)
        tel_links: list[str] = re.findall(r'href=["\']tel:([^"\']+)', html, flags=re.IGNORECASE)
        reading.generators = sorted(set(cls._generators(html)))[:6]
        reading.cms = next(
            (name for name, markers in cls.CMS_MARKERS if any(marker in lowered for marker in markers)), None
        )
        reading.has_viewport = bool(re.search(r'name=["\']viewport["\']', lowered))
        reading.has_description = bool(
            re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']\s*[^"\'\s]', html, flags=re.IGNORECASE)
            or re.search(
                r'<meta[^>]+content=["\']\s*[^"\'\s][^>]+name=["\']description["\']', html, flags=re.IGNORECASE
            )
        )
        reading.has_structured_data = "application/ld+json" in lowered
        reading.has_tel_link = bool(tel_links)
        reading.shows_phone = bool(tel_links) or bool(
            re.search(r"(?:\+|00)?\d(?:[\s.\-]?\d){8,13}", visible) and cls._has_phone_like_number(visible)
        )
        reading.page_digits = re.sub(r"\D", "", visible + " " + " ".join(tel_links))
        reading.emails = cls.emails_of(html, visible)[: cls._EMAILS_KEPT_WITH_A_READING]
        reading.copyright_years = sorted(
            {
                int(year)
                for year in re.findall(r"(?:©|&copy;|copyright)[^<]{0,40}?(20\d{2})(?!\d)", html, flags=re.IGNORECASE)
            }
        )
        reading.gambling_links = cls.outside_gambling_links(html, reading.host)
        reading.has_hidden_gambling_link = cls.has_hidden_gambling_link(html, reading.host)
        reading.hidden_gambling_links = cls.hidden_gambling_links(html, reading.host)
        reading.hidden_gambling_word = cls.hidden_gambling_word(html, reading.host)
        title: str = unescape(cls.title_of(html))
        reading.has_gambling_title = cls.is_gambling_text(title) or cls.is_written_in_indonesian(title)
        reading.has_title_in_another_alphabet = cls.is_in_another_alphabet(title or visible[:300])
        reading.host_on_another_domain = SiteAddress.host_on_another_domain(reading.host, page_url)
        reading.leads_to_a_page_inside_another_domain = reading.host_on_another_domain is not None and not (
            SiteAddress.is_a_home_page(page_url)
        )

    @staticmethod
    def visible_text(html: str) -> str:
        """
        The text a visitor reads on a page.

        Args:
            html: The page's HTML.

        Returns:
            The text, without scripts, styles, comments and tags. A script or a style that never closes is code
            to the end of the page, as a browser reads it: a heavy page is cut short in the middle of one.
        """
        without_code: str = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.IGNORECASE | re.DOTALL)
        without_comments: str = re.sub(r"<!--.*?-->", " ", without_code, flags=re.DOTALL)
        shown: str = re.sub(r"<(?:script|style)[\s>].*", " ", without_comments, flags=re.IGNORECASE | re.DOTALL)
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", shown))

    @classmethod
    def emails_of(cls, html: str, visible: str) -> list[str]:
        """
        The email addresses a page shows, in its text or its ``mailto:`` links.

        Args:
            html: The page's HTML.
            visible: Its visible text.

        Returns:
            The addresses in lower case and in alphabetical order, without the technical ones.
        """
        mailto: list[str] = re.findall(r'href=["\']mailto:([^"\'?]+)', html, flags=re.IGNORECASE)
        return cls.emails_in(visible + " " + " ".join(mailto))

    @classmethod
    def emails_in(cls, text: str) -> list[str]:
        """
        The email addresses a text holds.

        Args:
            text: Words read on a page, or addresses decoded from it.

        Returns:
            The addresses in lower case and in alphabetical order, without the technical ones.
        """
        found: set[str] = {match.lower().strip(".") for match in re.findall(cls._EMAIL_ADDRESS, text)}
        return sorted(
            email
            for email in found
            if not email.endswith(cls._IMAGE_SUFFIXES) and not any(mark in email for mark in cls._IGNORED_EMAIL_MARKS)
        )

    @classmethod
    def is_email_address(cls, text: str) -> bool:
        """
        Whether a text is one email address and nothing else.

        Args:
            text: What was typed, or what a source gives as an address.

        Returns:
            True for a single well-formed address.
        """
        return re.fullmatch(cls._EMAIL_ADDRESS, text) is not None

    @classmethod
    def outside_gambling_links(cls, html: str, host: str) -> list[str]:
        """
        The links of a page to outside gambling sites.

        Args:
            html: The page's HTML.
            host: The site's own host, whose links never count.

        Returns:
            The hosts linked, at most five.
        """
        return sorted({link.host for link in cls._outside_gambling_links(html, host)})[:5]

    @classmethod
    def hidden_gambling_links(cls, html: str, host: str) -> list[HiddenGamblingLink]:
        """
        The gambling links a page hides from its visitor, with their words and where they lead.

        Args:
            html: The page's HTML.
            host: The site's own host, whose links never count.

        Returns:
            Each link once, in the page's order, five at most.
        """
        hidden_blocks: list[HiddenBlock] = cls.hidden_gambling_blocks(html, host)
        hidden_links: list[HiddenGamblingLink] = []
        for link in cls._outside_gambling_links(html, host):
            hidden_link: HiddenGamblingLink = HiddenGamblingLink(words=link.words, address=link.address)
            is_hidden: bool = any(block.start <= link.position < block.content_end for block in hidden_blocks)
            if is_hidden and hidden_link not in hidden_links:
                hidden_links.append(hidden_link)
        return hidden_links[: cls.HIDDEN_GAMBLING_LINKS_KEPT]

    @classmethod
    def has_hidden_gambling_link(cls, html: str, host: str) -> bool:
        """
        Whether a page hides a link to an outside gambling site from its visitor.

        Args:
            html: The page's HTML.
            host: The site's own host, whose links never count.

        Returns:
            True when such a link sits in a block its own style hides.
        """
        return bool(cls.hidden_gambling_blocks(html, host))

    @classmethod
    def hidden_gambling_blocks(cls, html: str, host: str) -> list[HiddenBlock]:
        """
        The blocks of a page that hide a link to an outside gambling site from its visitor.

        Args:
            html: The page's HTML.
            host: The site's own host, whose links never count.

        Returns:
            The outermost such blocks, in the page's order.
        """
        link_positions: list[int] = [link.position for link in cls._outside_gambling_links(html, host)]
        if not link_positions:
            return []
        return cls._outermost_blocks(
            [
                block
                for block in cls._hidden_blocks(html)
                if any(block.start <= position < block.content_end for position in link_positions)
            ]
        )

    @classmethod
    def hidden_gambling_word(cls, html: str, host: str) -> str | None:
        """
        A gambling word only the hidden blocks hold, for the owner to find with Ctrl + F though he sees it nowhere.

        Args:
            html: The page's HTML.
            host: The site's own host, whose links never count.

        Returns:
            The word (« casino »), None when the hidden blocks are not drawn at all or hold no such word.
        """
        searchable_text: str = " ".join(
            cls.visible_text(html[block.content_start : block.content_end])
            for block in cls.hidden_gambling_blocks(html, host)
            if block.is_found_by_page_search
        ).lower()
        shown_text: str = cls.shown_text(html).lower()
        return next(
            (word for word in cls.SEARCHABLE_GAMBLING_WORDS if word in searchable_text and word not in shown_text),
            None,
        )

    @classmethod
    def is_gambling_text(cls, text: str) -> bool:
        """
        Whether a text sells gambling.

        Args:
            text: A link with its label, or a page's title.

        Returns:
            True when it carries one of the words no honest local business uses.
        """
        return any(pattern.search(text.replace("-", " ")) for pattern in cls.GAMBLING_PATTERNS)

    @classmethod
    def is_gambling_host(cls, host: str) -> bool:
        """
        Whether a host names gambling.

        Args:
            host: A site's host.

        Returns:
            True for « slot7-casino-fr.example » and the like.
        """
        return cls._GAMBLING_HOST.search(host) is not None

    @classmethod
    def is_written_in_indonesian(cls, title: str) -> bool:
        """
        Whether a title is written in Indonesian, the language of the gambling sites that take over lost domains.

        Args:
            title: A page's title.

        Returns:
            True when it holds at least two words only Indonesian uses.
        """
        return len(cls._INDONESIAN_WORDS.intersection(re.findall(r"[a-z]+", title.lower()))) >= 2

    @classmethod
    def holds_french_small_words(cls, text: str) -> bool:
        """
        Whether a text is written in French rather than a list of names or a page in another language.

        Args:
            text: A title, the words of a link, the beginning of a page.

        Returns:
            True when it holds at least two different small words of French (« le », « de », « pour »…) and they
            are one word in twenty or more: a page in Turkish holds « de » and « en » a few times too.
        """
        words: list[str] = re.findall(r"[^\W\d_]+", text.lower())
        small_words: list[str] = [word for word in words if word in cls._SMALL_FRENCH_WORDS]
        return len(set(small_words)) >= 2 and len(small_words) * cls._WORDS_A_SMALL_FRENCH_WORD_VOUCHES_FOR >= len(
            words
        )

    @classmethod
    def is_written_for_another_country(cls, text: str) -> bool:
        """
        Whether the words of a page are written for readers of another country.

        Args:
            text: The words a page shows.

        Returns:
            True for a page in English, in Indonesian or in another alphabet. False as soon as the page writes
            some French (a French page often carries an English cookie notice, a menu lists names more than it
            writes sentences), and for a page too short to tell.
        """
        if cls.share_in_another_alphabet(text) >= 0.3:
            return True
        words: list[str] = re.findall(r"[^\W\d_]+", text.lower())[: cls._WORDS_READ_TO_TELL_A_LANGUAGE]
        if len(words) < cls._FEWEST_WORDS_TO_TELL_A_LANGUAGE:
            return False
        if sum(1 for word in words if word in cls._SMALL_FRENCH_WORDS) * 40 >= len(words):
            return False
        is_english: bool = sum(1 for word in words if word in cls._SMALL_ENGLISH_WORDS) * 8 >= len(words)
        return is_english or len(cls._INDONESIAN_WORDS.intersection(words)) >= 5

    @classmethod
    def is_in_another_alphabet(cls, text: str) -> bool:
        """
        Whether a text is mostly written in an alphabet no French business writes in.

        Args:
            text: A title, or the words of a page.

        Returns:
            True when at least half of its letters are Chinese, Japanese, Korean, Thai or Cyrillic.
        """
        return cls.share_in_another_alphabet(text) >= 0.5

    @classmethod
    def share_in_another_alphabet(cls, text: str) -> float:
        """
        How much of a text is written in an alphabet no French business writes in.

        Args:
            text: A title, or the words of a page.

        Returns:
            The share of its letters, from 0 to 1.
        """
        letter_count: int = sum(1 for character in text if character.isalpha())
        return len(cls._OTHER_ALPHABET.findall(text)) / letter_count if letter_count else 0.0

    @staticmethod
    def title_of(html: str) -> str:
        """
        The title of a page.

        Args:
            html: The page's HTML.

        Returns:
            The text of its ``<title>``, empty when it has none.
        """
        title: re.Match[str] | None = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.IGNORECASE | re.DOTALL)
        return re.sub(r"\s+", " ", title.group(1)).strip() if title else ""

    @classmethod
    def outside_links(cls, html: str, host: str) -> list[OutsideLink]:
        """
        The links of a page that leave the site.

        Args:
            html: The page's HTML.
            host: The site's own host, whose links never count.

        Returns:
            Each link to another domain, in the page's order.
        """
        own_domain: str = SiteAddress.mail_domain_of(host)
        links: list[OutsideLink] = []
        for link in cls._OUTSIDE_LINK.finditer(html):
            href: str = link.group("href")
            linked_host: str = SiteAddress.bare_host(SiteAddress.host_of(href))
            if not linked_host or linked_host == own_domain or linked_host.endswith(f".{own_domain}"):
                continue
            links.append(OutsideLink(position=link.start(), host=linked_host, href=href, label=link.group("label")))
        return links

    @classmethod
    def hidden_blocks(cls, html: str) -> list[HiddenBlock]:
        """
        The blocks of a page that their own style, or a coded script of the page, hides from the visitor.

        Args:
            html: The page's HTML.

        Returns:
            The outermost such blocks, in the page's order.
        """
        return cls._outermost_blocks(cls._hidden_blocks(html))

    @classmethod
    def shown_text(cls, html: str) -> str:
        """
        The text a visitor reads on a page, without what its hidden blocks hold.

        Args:
            html: The page's HTML.

        Returns:
            The text, without scripts, styles, tags and hidden blocks.
        """
        page_without_hidden_blocks: str = html
        for block in reversed(cls.hidden_blocks(html)):
            page_without_hidden_blocks = (
                page_without_hidden_blocks[: block.start] + page_without_hidden_blocks[block.content_end :]
            )
        return cls.visible_text(page_without_hidden_blocks)

    @classmethod
    def _outside_gambling_links(cls, html: str, host: str) -> list[GamblingLink]:
        """Each link to the outside whose address or words sell gambling, in the page's order."""
        return [
            GamblingLink(position=link.position, host=link.host, address=link.address, words=link.words)
            for link in cls.outside_links(html, host)
            if cls.is_gambling_text(f"{link.href} {link.label}")
        ]

    @classmethod
    def _hidden_blocks(cls, html: str) -> list[HiddenBlock]:
        """Each block of the page hidden by its own style or by a coded script, in the page's order."""
        return sorted(
            [*cls._blocks_hidden_by_their_own_style(html), *cls._blocks_hidden_by_a_coded_script(html)],
            key=lambda block: block.start,
        )

    @classmethod
    def _blocks_hidden_by_their_own_style(cls, html: str) -> list[HiddenBlock]:
        """Each block of the page hidden by its own style."""
        blocks: list[HiddenBlock] = []
        for opening in cls._STYLED_TAG.finditer(html):
            tag: str = opening.group("tag").lower()
            style: str = opening.group("style")
            closes_itself: bool = opening.group(0).rstrip().endswith("/>")
            if tag in cls._TAGS_WITHOUT_CONTENT or closes_itself or not cls._HIDING_STYLE.search(style):
                continue
            blocks.append(
                HiddenBlock(
                    start=opening.start(),
                    content_start=opening.end(),
                    content_end=cls._end_of_element(html, tag, opening.end()),
                    is_found_by_page_search=cls._UNDRAWN_STYLE.search(style) is None,
                )
            )
        return blocks

    @classmethod
    def _blocks_hidden_by_a_coded_script(cls, html: str) -> list[HiddenBlock]:
        """Each block that a coded script of the page (Base64, character codes) pushes off the screen once it runs."""
        blocks: list[HiddenBlock] = []
        for script in cls.INLINE_SCRIPT.finditer(html):
            code: str = script.group("code")
            if cls._CODED_SCRIPT_CALL.search(code) is None:
                continue
            for decoded in cls._decoded_texts(code):
                target: re.Match[str] | None = cls._ELEMENT_BY_ID.search(decoded)
                if (
                    target is None
                    or cls._HIDING_STYLE.search(decoded) is None
                    or cls._UNDRAWN_STYLE.search(decoded) is not None
                ):
                    continue
                element_id: str = target.group("by_id") or target.group("by_selector")
                opening: re.Match[str] | None = re.search(
                    rf"<(?P<tag>[a-z][a-z0-9]*)\b[^>]*?(?<![\w-])id\s*=\s*[\"']{re.escape(element_id)}[\"'][^>]*>",
                    html,
                    flags=re.IGNORECASE,
                )
                if opening is None or opening.group("tag").lower() in cls._TAGS_WITHOUT_CONTENT:
                    continue
                blocks.append(
                    HiddenBlock(
                        start=opening.start(),
                        content_start=opening.end(),
                        content_end=cls._end_of_element(html, opening.group("tag"), opening.end()),
                        is_found_by_page_search=True,
                        is_hidden_by_a_coded_script=True,
                    )
                )
                break
        return blocks

    @classmethod
    def _decoded_texts(cls, code: str) -> list[str]:
        """What a coded script says once decoded: its Base64 texts, and the texts its lists of character codes hold."""
        base64_texts: list[str] = []
        for base64_text in cls._BASE64_TEXT.findall(code):
            try:
                base64_texts.append(base64.b64decode(base64_text).decode("utf-8", errors="replace"))
            except (binascii.Error, ValueError):
                continue
        return base64_texts + [
            characters
            for text in (code, *base64_texts)
            for codes in cls._CHARACTER_CODES.findall(text)
            for characters in cls._characters_of(codes)
        ]

    @staticmethod
    def _characters_of(codes: str) -> list[str]:
        """The text a list of character codes stands for, read forwards then backwards; none when a code is too high."""
        numbers: list[int] = [int(number) for number in re.findall(r"\d+", codes)]
        if any(number > sys.maxunicode for number in numbers):
            return []
        characters: str = "".join(chr(number) for number in numbers)
        return [characters, characters[::-1]]

    @staticmethod
    def _outermost_blocks(blocks: list[HiddenBlock]) -> list[HiddenBlock]:
        """The blocks no other block of the list holds, in the page's order."""
        outermost_blocks: list[HiddenBlock] = []
        for block in blocks:
            is_inside_a_kept_block: bool = any(
                kept_block.start <= block.start < kept_block.content_end for kept_block in outermost_blocks
            )
            if not is_inside_a_kept_block:
                outermost_blocks.append(block)
        return outermost_blocks

    @staticmethod
    def _end_of_element(html: str, tag: str, content_start: int) -> int:
        """Where an element closes, skipping the same tag nested inside it; the page's end when it never closes."""
        depth: int = 1
        same_tag: re.Pattern[str] = re.compile(rf"<(?P<closing>/?){re.escape(tag)}\b", re.IGNORECASE)
        for edge in same_tag.finditer(html, content_start):
            is_closing_tag: bool = bool(edge.group("closing"))
            depth += -1 if is_closing_tag else 1
            if depth == 0:
                return edge.start()
        return len(html)

    @staticmethod
    def _generators(html: str) -> list[str]:
        """The contents of the page's ``generator`` meta tags, whichever attribute comes first."""
        return re.findall(
            r'<meta[^>]+name=["\']generator["\'][^>]+content=["\']([^"\']+)', html, flags=re.IGNORECASE
        ) + re.findall(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']generator["\']', html, flags=re.IGNORECASE)

    @staticmethod
    def _has_phone_like_number(visible: str) -> bool:
        """Whether the text holds a number written like a phone number, with its usual international or 0 prefix."""
        return bool(re.search(r"(?:\+\d{2,3}|00\d{2,3}|\b0)\s?[1-9](?:[\s.\-]?\d{2,3}){3,4}\b", visible))


class SiteReader:
    """
    Reads sites one after another over shared connections, on the public internet only.

    Use as an async context manager; :meth:`read` never raises for a site that misbehaves.
    """

    REQUEST_HEADERS: ClassVar[dict[str, str]] = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/130.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "fr-FR,fr;q=0.9",
    }
    _MAX_PAGE_BYTES: ClassVar[int] = 700_000
    _TIMEOUT: ClassVar[httpx.Timeout] = httpx.Timeout(20.0, connect=10.0)
    _DECLARED_CHARSET: ClassVar[re.Pattern[bytes]] = re.compile(
        rb"<meta\b[^>]*?charset\s*=\s*[\"']?\s*([\w.:-]+)", re.IGNORECASE
    )

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._unverified_client: httpx.AsyncClient | None = None
        self._resolver: dns.asyncresolver.Resolver = dns.asyncresolver.Resolver()
        self._resolver.timeout = 5
        self._resolver.lifetime = 8

    async def __aenter__(self) -> SiteReader:
        """Open the connections: one client that checks certificates, one that reads a page behind a bad one."""
        self._client = self._new_client(verify=True)
        self._unverified_client = self._new_client(verify=False)
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        """Close the connections."""
        for client in (self._client, self._unverified_client):
            if client is not None:
                await client.aclose()
        self._client = self._unverified_client = None

    async def read(self, website: str) -> SiteReading:
        """
        Read a site's home page and the DNS of its domain.

        Args:
            website: The site's address.

        Returns:
            What was read; its ``error`` says why when nothing answered.
        """
        host: str = SiteAddress.host_of(website)
        reading: SiteReading = SiteReading(host=host, read_at=naive_utc_now())
        if not host:
            reading.error = "Adresse de site illisible"
            return reading
        try:
            await self._read_home_page(reading)
        except Exception as exc:  # one odd site never stops the others
            logger.warning("[SiteCare] %s could not be read: %s", host, exc)
            reading.error = f"{type(exc).__name__}: {exc}"[:200]
        try:
            await self._read_dns(reading)
        except Exception as exc:
            logger.warning("[SiteCare] DNS of %s could not be read: %s", host, exc)
        return reading

    async def read_home_page_html(self, website: str) -> tuple[str, str] | None:
        """
        A site's home page as a browser still shows it: in https, behind a bad certificate, or in http.

        Args:
            website: The site's address.

        Returns:
            The page's HTML and the address it was served from, None when the site does not answer.
        """
        host: str = SiteAddress.host_of(website)
        if not host:
            return None
        for url, should_verify in ((f"https://{host}/", True), (f"https://{host}/", False), (f"http://{host}/", True)):
            try:
                response, html, _ = await self._fetch(self._client_or_raise(verify=should_verify), url)
            except httpx.HTTPError:
                continue
            return html, str(response.url)
        return None

    async def read_page_html(self, url: str) -> str | None:
        """
        One public page of a site, as a browser still shows it behind a bad certificate.

        Args:
            url: The page's address.

        Returns:
            The page's HTML, None when the page does not answer, answers an error or is not a web page.
        """
        try:
            response, html, _ = await self._fetch(self._client_or_raise(verify=True), url)
        except httpx.ConnectError as error:
            if not self._is_certificate_error(error):
                return None
            try:
                response, html, _ = await self._fetch(self._client_or_raise(verify=False), url)
            except httpx.HTTPError:
                return None
        except httpx.HTTPError:
            return None
        is_web_page: bool = response.is_success and "html" in response.headers.get("content-type", "text/html")
        return html if is_web_page else None

    async def read_page_as(self, url: str, identity_headers: dict[str, str]) -> ServedPage | None:
        """
        One public page of a site, as it serves it to another reader than a visitor on a computer.

        Args:
            url: The page's address.
            identity_headers: The headers that reader sends in place of the visitor's (its browser, where it
                comes from).

        Returns:
            The page whatever its status, None when the site does not answer.
        """
        for should_verify in (True, False):
            try:
                response, html, _ = await self._fetch(
                    self._client_or_raise(verify=should_verify), url, identity_headers
                )
            except httpx.ConnectError as error:
                if should_verify and self._is_certificate_error(error):
                    continue
                return None
            except httpx.HTTPError:
                return None
            return ServedPage(status_code=response.status_code, url=str(response.url), html=html)
        return None

    async def _read_home_page(self, reading: SiteReading) -> None:
        """Fetch the home page in https, falling back to what a browser would still show, and read its facts."""
        host: str = reading.host
        response: httpx.Response | None = None
        html: str = ""
        try:
            response, html, reading.certificate_end = await self._fetch(
                self._client_or_raise(verify=True), f"https://{host}/"
            )
            reading.https = "ok"
        except httpx.ConnectError as exc:
            if self._is_certificate_error(exc):
                reading.https = "invalid_certificate"
                try:
                    response, html, _ = await self._fetch(self._client_or_raise(verify=False), f"https://{host}/")
                except httpx.HTTPError as second:
                    reading.error = f"{type(second).__name__}: {second}"[:200]
            else:
                try:
                    response, html, _ = await self._fetch(self._client_or_raise(verify=True), f"http://{host}/")
                    reading.https = "absent"
                except httpx.HTTPError as second:
                    reading.error = f"{type(second).__name__}: {second}"[:200]
        except httpx.HTTPError as exc:
            reading.error = f"{type(exc).__name__}: {exc}"[:200]
        reading.timed_out = response is None and "Timeout" in (reading.error or "")
        if response is None:
            return
        if reading.https == "ok" and str(response.url).startswith("http://"):
            reading.https = "redirects_to_http"
        reading.status_code = response.status_code
        reading.powered_by = response.headers.get("x-powered-by")
        if reading.was_read:
            HomePageFacts.read_into(reading, html, str(response.url))
            reading.home_html, reading.home_url = html, str(response.url)

    async def _fetch(
        self, client: httpx.AsyncClient, url: str, identity_headers: dict[str, str] | None = None
    ) -> tuple[httpx.Response, str, datetime | None]:
        """
        Read one page, stopping once it is larger than any home page.

        Args:
            client: The connection to read it over.
            url: The page's address.
            identity_headers: The headers of another reader than the visitor on a computer, None for the visitor.

        Returns:
            The response, the page's text and the end date of the certificate it was served with.
        """
        async with client.stream("GET", url, headers=identity_headers) as response:
            certificate_end: datetime | None = self._certificate_end_of(response)
            body: bytes = b""
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > self._MAX_PAGE_BYTES:
                    break
            return response, self._text_of(response, body), certificate_end

    @classmethod
    def _text_of(cls, response: httpx.Response, body: bytes) -> str:
        """
        A page's text, decoded as a browser does: with the charset its headers give, else the one its first tags declare.

        Args:
            response: The response the page came with.
            body: The page as it was served.

        Returns:
            The page's text, read as UTF-8 when no known charset is given.
        """
        charset: str = response.encoding or "utf-8"
        declared_charset: re.Match[bytes] | None = cls._DECLARED_CHARSET.search(body[:1024])
        if response.charset_encoding is None and declared_charset is not None:
            charset = declared_charset.group(1).decode("ascii")
        try:
            return body.decode(charset, "replace")
        except LookupError:
            return body.decode("utf-8", "replace")

    async def _read_dns(self, reading: SiteReading) -> None:
        """Read the mail records of the site's domain and of the domains of the addresses it shows."""
        domain: str = SiteAddress.mail_domain_of(reading.host)
        mail_servers, text_records, dmarc_records = await asyncio.gather(
            self._records(domain, "MX"), self._records(domain, "TXT"), self._records(f"_dmarc.{domain}", "TXT")
        )
        reading.has_mail_server = None if mail_servers is None else bool(mail_servers)
        reading.has_spf = (
            None if text_records is None else any(record.lower().startswith("v=spf1") for record in text_records)
        )
        reading.has_dmarc = (
            None if dmarc_records is None else any(record.lower().startswith("v=dmarc1") for record in dmarc_records)
        )
        shown_domains: list[str] = sorted(
            {
                email.split("@")[1]
                for email in reading.emails
                if email.split("@")[1] not in HomePageFacts.PUBLIC_MAILBOX_DOMAINS
            }
        )[:3]
        for shown_domain in shown_domains:
            if shown_domain == domain:
                reading.shown_mail_domains[shown_domain] = reading.has_mail_server
                continue
            records: list[str] | None = await self._records(shown_domain, "MX")
            reading.shown_mail_domains[shown_domain] = None if records is None else bool(records)

    async def _records(self, name: str, record_type: str) -> list[str] | None:
        """The records of a name: an empty list when it has none, None when the lookup failed."""
        try:
            answer = await self._resolver.resolve(name, record_type)
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            return []
        except (dns.exception.DNSException, OSError):
            return None
        if record_type == "TXT":
            return [b"".join(record.strings).decode("utf-8", "replace") for record in answer]
        return [record.to_text() for record in answer]

    def _client_or_raise(self, *, verify: bool) -> httpx.AsyncClient:
        """The open client of the asked kind."""
        client: httpx.AsyncClient | None = self._client if verify else self._unverified_client
        if client is None:
            raise RuntimeError("SiteReader is used outside its context manager")
        return client

    def _new_client(self, *, verify: bool) -> httpx.AsyncClient:
        """A client that follows redirects and only ever connects to public addresses."""
        return httpx.AsyncClient(
            headers=self.REQUEST_HEADERS,
            follow_redirects=True,
            timeout=self._TIMEOUT,
            transport=PublicOnlyAsyncTransport(httpx.AsyncHTTPTransport(verify=verify)),
        )

    @staticmethod
    def _is_certificate_error(error: httpx.ConnectError) -> bool:
        """Whether a connection failed on the site's certificate, which a browser shows as a warning."""
        cause: BaseException | None = error.__cause__
        while cause is not None:
            if isinstance(cause, ssl.SSLCertVerificationError):
                return True
            cause = cause.__cause__
        return "CERTIFICATE_VERIFY_FAILED" in str(error)

    @staticmethod
    def _certificate_end_of(response: httpx.Response) -> datetime | None:
        """The end date of the certificate a response was served with, when the connection exposes it."""
        stream: Any = response.extensions.get("network_stream")
        ssl_object: Any = stream.get_extra_info("ssl_object") if stream is not None else None
        if ssl_object is None:
            return None
        not_after: str | None = (ssl_object.getpeercert() or {}).get("notAfter")
        if not not_after:
            return None
        try:
            return datetime.strptime(not_after, _CERTIFICATE_DATE_FORMAT)
        except ValueError:
            return None
