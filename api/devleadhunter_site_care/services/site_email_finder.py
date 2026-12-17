"""
Finds the email address of the business behind a site.

The home page first, then the contact, legal and policy pages it links to, then the addresses such pages usually
have. Only public pages a visitor would open to write to the business, read one after another; nothing is
submitted.

An address is kept when it is the business's own: on the site's domain, on a domain of the same name, on a public
mailbox, or on a domain that leads to the site. The agency that built the site and its host sign its pages too, and
a site now served under another name may be a network's or a platform's: a public mailbox read there is left out.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Collection
from html import unescape
from typing import ClassVar
from urllib.parse import unquote, urldefrag, urljoin

from services.prospect_search.contact_finder import EmailDomainCheck

from devleadhunter_site_care.services.site_reader import HomePageFacts, SiteAddress, SiteReader, SiteReading

logger = logging.getLogger(__name__)


class PageEmails:
    """Reads the email addresses a page gives, however it writes them to keep robots away."""

    _SPELLED_AT_SIGN: ClassVar[re.Pattern[str]] = re.compile(
        r"\s*(?:[\[({]\s*(?:at|arobase)\s*[\])}]|\sarobase\s)\s*", flags=re.IGNORECASE
    )
    _SPELLED_DOT: ClassVar[re.Pattern[str]] = re.compile(r"\s*[\[({]\s*(?:dot|point)\s*[\])}]\s*", flags=re.IGNORECASE)
    _CLOUDFLARE_CODE: ClassVar[re.Pattern[str]] = re.compile(
        r"(?:data-cfemail=[\"']|/cdn-cgi/l/email-protection#)([0-9a-fA-F]{6,})"
    )
    _STRUCTURED_DATA: ClassVar[re.Pattern[str]] = re.compile(
        r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", flags=re.IGNORECASE | re.DOTALL
    )
    _STRUCTURED_EMAIL: ClassVar[re.Pattern[str]] = re.compile(r'"email"\s*:\s*"([^"]+)"', flags=re.IGNORECASE)
    _JOINED_TEXTS: ClassVar[re.Pattern[str]] = re.compile(r"[\"']\s*\+\s*[\"']")
    _JOOMLA_CLOAK: ClassVar[re.Pattern[str]] = re.compile(
        r"var\s+(?P<name>addy\w*)\s*=\s*'(?P<mailbox>[^']*)'\s*;\s*(?P=name)\s*=\s*(?P=name)\s*\+\s*'(?P<domain>[^']*)'"
    )

    @classmethod
    def of(cls, html: str) -> list[str]:
        """
        The email addresses of a page.

        Args:
            html: The page's HTML.

        Returns:
            The addresses in lower case and in alphabetical order: those shown plainly, those encoded as HTML entities
            or as « %XX » (in a link, or in a script that writes the link once the page shows), those Cloudflare hides
            from robots, those spelled « contact [at] domaine.fr », those a script writes from pieces (Joomla's
            protection among them) and those of the page's structured data.
        """
        percent_decoded_html: str = unquote(html)
        decoded: str = unescape(percent_decoded_html)
        visible: str = unescape(HomePageFacts.visible_text(percent_decoded_html))
        kept_from_robots: list[str] = [
            cls._with_signs_restored(visible),
            *cls._cloudflare_addresses(html),
            *cls._addresses_written_from_pieces(html),
            *cls._structured_data_emails(decoded),
        ]
        return sorted(
            {*HomePageFacts.emails_of(decoded, visible), *HomePageFacts.emails_in(" ".join(kept_from_robots))}
        )

    @classmethod
    def _with_signs_restored(cls, text: str) -> str:
        """A text whose spelled signs (« [at] », « (arobase) », « [dot] », « (point) ») are written « @ » and « . »."""
        return cls._SPELLED_DOT.sub(".", cls._SPELLED_AT_SIGN.sub("@", text))

    @classmethod
    def _cloudflare_addresses(cls, html: str) -> list[str]:
        """The addresses Cloudflare's email protection encoded: each byte is combined with the first one of the code."""
        addresses: list[str] = []
        for code in cls._CLOUDFLARE_CODE.findall(html):
            key: int = int(code[:2], 16)
            addresses.append(
                "".join(chr(int(code[index : index + 2], 16) ^ key) for index in range(2, len(code) - 1, 2))
            )
        return addresses

    @classmethod
    def _addresses_written_from_pieces(cls, html: str) -> list[str]:
        """The addresses a script of the page joins from pieces (« 'contact' + '@' + 'domaine.fr' »), Joomla's too."""
        addresses: list[str] = []
        for script in HomePageFacts.INLINE_SCRIPT.findall(html):
            joined: str = unescape(cls._JOINED_TEXTS.sub("", script))
            written_whole: list[str] = HomePageFacts.emails_in(unescape(script))
            addresses += [
                email for email in HomePageFacts.emails_in(joined) if not any(whole in email for whole in written_whole)
            ]
            addresses += [
                cloak.group("mailbox") + cloak.group("domain") for cloak in cls._JOOMLA_CLOAK.finditer(joined)
            ]
        return addresses

    @classmethod
    def _structured_data_emails(cls, html: str) -> list[str]:
        """The « email » fields of the page's structured data (JSON-LD), where a business declares its address."""
        return [email for block in cls._STRUCTURED_DATA.findall(html) for email in cls._STRUCTURED_EMAIL.findall(block)]


class BusinessEmail:
    """Tells a business's own address from a third party's, among those read on its site."""

    _PREFERRED_MAILBOXES: ClassVar[tuple[str, ...]] = ("contact", "info", "accueil")
    # « info@gmail.com »: on a public mailbox such a name is an example left in a form, never the business's address.
    _NAMES_OF_NO_ONE_ON_A_PUBLIC_MAILBOX: ClassVar[frozenset[str]] = frozenset(
        {
            "accueil", "admin", "adresse", "bonjour", "contact", "email", "exemple", "hello", "info", "infos",
            "mail", "support", "test", "votre", "votreadresse", "votreemail", "webmaster",
        }
    )  # fmt: skip
    # A privacy policy names the mailbox of the data protection officer: no one there looks after the site.
    _DATA_PROTECTION_MAILBOXES: ClassVar[frozenset[str]] = frozenset(
        {"cil", "cnil", "dpd", "dpo", "gdpr", "privacy", "rgpd", "vieprivee"}
    )
    _JOB_APPLICATION_MAILBOX_WORDS: ClassVar[frozenset[str]] = frozenset(
        {"alternance", "career", "careers", "cv", "drh", "emploi", "emplois", "hr", "job", "jobs", "rh", "stagiaire",
         "stagiaires"}
    )  # fmt: skip
    _JOB_APPLICATION_MAILBOX_STEMS: ClassVar[tuple[str, ...]] = ("candidat", "humaines", "recrut", "recruit")
    _MAILBOX_WORD_SEPARATOR: ClassVar[re.Pattern[str]] = re.compile(r"[._+\-\d]+")
    # « club.asso.fr »: the label before such an ending is shared by many sites, it names none of them.
    _SHARED_ENDING_LABELS: ClassVar[frozenset[str]] = frozenset(
        {"co", "com", "asso", "gouv", "tm", "nom", "org", "net"}
    )

    @classmethod
    def among(cls, emails: list[str], host: str, host_on_another_domain: str | None = None) -> str | None:
        """
        The address of a business among those its pages give.

        Args:
            emails: The addresses read on the site.
            host: The site's host.
            host_on_another_domain: The host the pages were finally served from, when the site's address led to
                another domain (:meth:`SiteAddress.host_on_another_domain`). Under another name than the site's, it
                may be a network's page, a platform or a domain that changed hands: only an address that carries the
                site's name is taken there.

        Returns:
            An address on the site's own domain first, then one on a domain of the same name (the mailbox of those
            who hire last on each), else the first one met on a public mailbox; never a third party's (the agency
            that built the site signs its pages too), nor an example left in a form (« info@gmail.com »), nor the
            mailbox of a data protection officer (« dpo@… »).
        """
        site_domain: str = SiteAddress.mail_domain_of(host)
        same_name: list[str] = [email for email in emails if cls.has_same_name(cls._domain_of(email), site_domain)]
        named_after_the_site: str | None = cls.on_domain(emails, site_domain) or cls._preferred(same_name)
        is_served_under_another_name: bool = host_on_another_domain is not None and not cls.has_same_name(
            SiteAddress.mail_domain_of(host_on_another_domain), site_domain
        )
        if named_after_the_site is not None or is_served_under_another_name:
            return named_after_the_site
        return next(
            (
                email
                for email in emails
                if cls._domain_of(email) in HomePageFacts.PUBLIC_MAILBOX_DOMAINS
                and cls._mailbox_of(email) not in cls._NAMES_OF_NO_ONE_ON_A_PUBLIC_MAILBOX
            ),
            None,
        )

    @classmethod
    def on_domain(cls, emails: list[str], domain: str) -> str | None:
        """
        The address to write to among those of one domain.

        Args:
            emails: The addresses read on the site.
            domain: The domain.

        Returns:
            Its « contact », « info » or « accueil » mailbox first, else the first one met, the mailbox of those who
            hire last and never the data protection officer's; None when it has none.
        """
        return cls._preferred([email for email in emails if cls._domain_of(email) == domain])

    @classmethod
    def is_for_job_applications(cls, email: str) -> bool:
        """
        Whether an address is the mailbox of those who hire.

        Args:
            email: The address.

        Returns:
            True for « recrutement@… », « rh2@… » or « ressourceshumaines@… »: a word of its mailbox, or a part
            of one such as « recrut », says so.
        """
        mailbox: str = cls._mailbox_of(email)
        return any(stem in mailbox for stem in cls._JOB_APPLICATION_MAILBOX_STEMS) or any(
            word in cls._JOB_APPLICATION_MAILBOX_WORDS for word in cls._MAILBOX_WORD_SEPARATOR.split(mailbox)
        )

    @classmethod
    def unexplained_domains(cls, emails: list[str], host: str) -> list[str]:
        """
        The domains of the addresses nothing ties to the business yet.

        Args:
            emails: The addresses read on the site.
            host: The site's host.

        Returns:
            The domains that are neither the site's, nor of the same name, nor a public mailbox, in the order met.
        """
        site_domain: str = SiteAddress.mail_domain_of(host)
        domains: list[str] = []
        for domain in map(cls._domain_of, emails):
            is_explained: bool = (
                domain == site_domain
                or cls.has_same_name(domain, site_domain)
                or domain in HomePageFacts.PUBLIC_MAILBOX_DOMAINS
            )
            if not is_explained and domain not in domains:
                domains.append(domain)
        return domains

    @classmethod
    def has_same_name(cls, domain: str, site_domain: str) -> bool:
        """
        Whether a domain carries the site's name under another ending or spelling.

        Args:
            domain: The domain of an address.
            site_domain: The site's domain.

        Returns:
            True for « atelier-morel.fr » and « ateliermorel.com », or « morel-atelier.fr », next to
            « atelier-morel.com »: the same words, hyphens and order apart. False for the site's own domain.
        """
        labels: list[str] = domain.split(".")
        site_name: str = site_domain.split(".")[0]
        if len(labels) != 2 or domain == site_domain or site_name in cls._SHARED_ENDING_LABELS:
            return False
        name: str = labels[0]
        return name.replace("-", "") == site_name.replace("-", "") or sorted(name.split("-")) == sorted(
            site_name.split("-")
        )

    @classmethod
    def _preferred(cls, emails: list[str]) -> str | None:
        """The mailbox a business reads first among its own addresses, None when it has none to write to."""
        read_by_the_business: list[str] = sorted(
            (email for email in emails if cls._mailbox_of(email) not in cls._DATA_PROTECTION_MAILBOXES),
            key=cls.is_for_job_applications,
        )
        return next(
            (email for email in read_by_the_business if cls._mailbox_of(email) in cls._PREFERRED_MAILBOXES),
            read_by_the_business[0] if read_by_the_business else None,
        )

    @staticmethod
    def _mailbox_of(email: str) -> str:
        """The name of an address's mailbox, before its « @ »."""
        return email.split("@")[0]

    @staticmethod
    def _domain_of(email: str) -> str:
        """The domain of an address."""
        return email.split("@")[-1]


class ContactPageLinks:
    """Finds, on a home page, the links to the site's own contact, legal and policy pages, where an address is written."""

    _LINK: ClassVar[re.Pattern[str]] = re.compile(
        r"<a\b[^>]*?\bhref=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", flags=re.IGNORECASE | re.DOTALL
    )
    _CONTACT_WORDS: ClassVar[re.Pattern[str]] = re.compile(r"contact|coordonn[eé]es", flags=re.IGNORECASE)
    _LEGAL_WORDS: ClassVar[re.Pattern[str]] = re.compile(r"mentions|l[eé]gal|impressum", flags=re.IGNORECASE)
    _POLICY_WORDS: ClassVar[re.Pattern[str]] = re.compile(
        r"confidentialit|cgv|conditions[- ]g[eé]n[eé]rales", flags=re.IGNORECASE
    )
    _PAGES_OF_EACH_KIND: ClassVar[int] = 2

    @classmethod
    def of(cls, html: str, page_url: str, host: str) -> list[str]:
        """
        The contact, legal and policy pages a home page links to, named by their address or by the words of the link.

        Args:
            html: The home page's HTML.
            page_url: The address it was served from: a site that moved to another domain links to that one.
            host: The site's host.

        Returns:
            At most two contact pages, then two legal notices, then two policies (privacy, general terms), each
            once, all on the site itself and other than the home page (a link to one of its own sections is left
            out).
        """
        own_hosts: set[str] = {SiteAddress.bare_host(host), SiteAddress.bare_host(SiteAddress.host_of(page_url))}
        seen_pages: set[str] = {SiteAddress.page_of(page_url)}
        pages_of_each_kind: tuple[tuple[re.Pattern[str], list[str]], ...] = (
            (cls._CONTACT_WORDS, []),
            (cls._LEGAL_WORDS, []),
            (cls._POLICY_WORDS, []),
        )
        for encoded_href, encoded_words in cls._LINK.findall(html):
            href: str = unescape(encoded_href).strip()
            if href.lower().startswith(("mailto:", "tel:", "javascript:")):
                continue
            named: str = f"{href} {unescape(HomePageFacts.visible_text(encoded_words))}"
            pages_of_its_kind: list[str] | None = next(
                (pages for words, pages in pages_of_each_kind if words.search(named)), None
            )
            if pages_of_its_kind is None:
                continue
            try:
                address: str = urldefrag(urljoin(page_url, href)).url
            except ValueError:
                continue
            page: str = SiteAddress.page_of(address)
            is_on_the_site: bool = SiteAddress.bare_host(SiteAddress.host_of(address)) in own_hosts
            if is_on_the_site and page not in seen_pages:
                seen_pages.add(page)
                pages_of_its_kind.append(address)
        return [page for _, pages in pages_of_each_kind for page in pages[: cls._PAGES_OF_EACH_KIND]]


class SiteEmailFinder:
    """
    Looks for a business's address on its site, over a reader's open connections.

    One finder serves the sites of a pass: it remembers where the domains it looked up lead and whether they receive
    mail, since the same agency signs many sites.
    """

    _USUAL_PAGE_PATHS: ClassVar[tuple[str, ...]] = ("/contact", "/mentions-legales", "/nous-contacter", "/contact.html")
    _DOMAINS_LOOKED_UP_PER_SITE: ClassVar[int] = 3
    _SECONDS_PER_SITE: ClassVar[float] = 60.0

    def __init__(self, reader: SiteReader) -> None:
        """
        Args:
            reader: The open reader the pages are read with.
        """
        self._reader: SiteReader = reader
        self._domain_reached_from: dict[str, str | None] = {}
        self._domain_check: EmailDomainCheck = EmailDomainCheck()

    async def find(self, website: str, reading: SiteReading, refused_emails: Collection[str] = ()) -> str | None:
        """
        Look for the business's address on its site; a site that misbehaves never raises.

        Args:
            website: The site's address.
            reading: The site's last reading: an address on a domain it found without a mail server is passed over.
            refused_emails: The addresses the business's mail server called unknown, passed over too.

        Returns:
            The address, None when the site gives none that is the business's own or takes too long; the mailbox
            of those who hire when it is all that was found in time.
        """
        job_mailboxes_found: list[str] = []
        try:
            async with asyncio.timeout(self._SECONDS_PER_SITE):
                return await self._find(website, reading, refused_emails, job_mailboxes_found)
        except TimeoutError:
            logger.info("[SiteCare] the email search of %s took too long", website)
        except Exception as error:
            logger.warning("[SiteCare] the email search of %s failed: %s", website, error)
        return job_mailboxes_found[-1] if job_mailboxes_found else None

    async def _find(
        self, website: str, reading: SiteReading, refused_emails: Collection[str], job_mailboxes_found: list[str]
    ) -> str | None:
        """
        Read the home page, then the pages it links to, then the usual ones, and stop once the business's address shows.

        The linked pages are all read before choosing, so that the site's own address on its legal page wins over a
        public mailbox on its contact page. The mailbox of those who hire does not stop the search: the pages go on
        being read, and it is kept only when they show no other address :meth:`BusinessEmail.among` prefers; each time
        it is chosen, it is noted in ``job_mailboxes_found`` for the caller to fall back on when time runs out. An
        address on a domain that receives no mail is passed over: an old one often stays on a page after its domain is
        gone.
        """
        host: str = SiteAddress.host_of(website)
        home_page: tuple[str, str] | None = await self._reader.read_home_page_html(website)
        if home_page is None:
            return None
        home_html, home_url = home_page
        host_on_another_domain: str | None = SiteAddress.host_on_another_domain(host, home_url)
        emails: list[str] = PageEmails.of(home_html)
        read_pages: set[str] = {SiteAddress.page_of(home_url)}
        pages_read_before_each_choice: list[list[str]] = [
            [],
            ContactPageLinks.of(home_html, home_url, host),
            *([urljoin(home_url, path)] for path in self._USUAL_PAGE_PATHS),
        ]
        found: str | None = None
        for urls in pages_read_before_each_choice:
            for url in urls:
                emails += await self._emails_of_page(url, read_pages)
            emails = reading.without_addresses_that_receive_no_mail(emails)
            emails = [
                email
                for email in emails
                if email not in refused_emails and await self._domain_check.receives_mail(email)
            ]
            found = BusinessEmail.among(emails, host, host_on_another_domain)
            if found is not None and not BusinessEmail.is_for_job_applications(found):
                return found
            if found is not None:
                job_mailboxes_found.append(found)
        return found or await self._email_on_a_domain_leading_to_the_site(emails, host)

    async def _emails_of_page(self, url: str, read_pages: set[str]) -> list[str]:
        """The addresses of one more page of the site, none for a page already read or that does not answer."""
        page: str = SiteAddress.page_of(url)
        if page in read_pages:
            return []
        read_pages.add(page)
        html: str | None = await self._reader.read_page_html(url)
        return PageEmails.of(html) if html is not None else []

    async def _email_on_a_domain_leading_to_the_site(self, emails: list[str], host: str) -> str | None:
        """
        An address whose domain is the business's too: its home page leads to this very site.

        Args:
            emails: The addresses read on the site.
            host: The site's host.

        Returns:
            The address, None when no domain of the addresses read leads to the site.
        """
        site_domain: str = SiteAddress.mail_domain_of(host)
        for domain in BusinessEmail.unexplained_domains(emails, host)[: self._DOMAINS_LOOKED_UP_PER_SITE]:
            if domain not in self._domain_reached_from:
                home_page: tuple[str, str] | None = await self._reader.read_home_page_html(domain)
                self._domain_reached_from[domain] = (
                    SiteAddress.mail_domain_of(SiteAddress.host_of(home_page[1])) if home_page is not None else None
                )
            if self._domain_reached_from[domain] == site_domain:
                return BusinessEmail.on_domain(emails, domain)
        return None
