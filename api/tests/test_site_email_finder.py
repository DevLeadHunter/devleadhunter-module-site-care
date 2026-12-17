"""The search for a business's address on its site: how a page writes it, whose it is, which pages are opened."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from conftest import reading_of

from devleadhunter_site_care.services.site_email_finder import (
    BusinessEmail,
    ContactPageLinks,
    PageEmails,
    SiteEmailFinder,
)
from devleadhunter_site_care.services.site_reader import SiteAddress, SiteReader

_HOST: str = "www.jardins-guillot.test"
_HOME_URL: str = f"https://{_HOST}/"
_ADDRESS: str = "contact@jardins-guillot.test"
_MAILTO_LINK: str = f'<a href="mailto:{_ADDRESS}">{_ADDRESS}</a>'


def _as_entities(text: str) -> str:
    """A text as WordPress writes an address against robots: one HTML entity per character."""
    return "".join(f"&#{ord(character)};" for character in text)


def _percent_encoded(text: str) -> str:
    """A text as an old « unescape » script carries it: one « %XX » per character."""
    return "".join(f"%{ord(character):02x}" for character in text)


def _cloudflare_code(address: str, key: int = 0x5A) -> str:
    """An address as Cloudflare's email protection writes it: the key, then each byte combined with it."""
    return f"{key:02x}" + "".join(f"{ord(character) ^ key:02x}" for character in address)


class PagesServedFromMemory(SiteReader):
    """A reader that serves the pages a test wrote, and notes each page asked for."""

    def __init__(self, pages: dict[str, str], moved_hosts: dict[str, str] | None = None) -> None:
        """
        Args:
            pages: The pages, by address.
            moved_hosts: For a host that moved, the address its home page is finally served from.
        """
        super().__init__()
        self._pages: dict[str, str] = pages
        self._moved_hosts: dict[str, str] = moved_hosts or {}
        self.asked_pages: list[str] = []

    async def read_home_page_html(self, website: str) -> tuple[str, str] | None:
        host: str = SiteAddress.host_of(website)
        url: str = self._moved_hosts.get(host, f"https://{host}/")
        self.asked_pages.append(url)
        html: str | None = self._pages.get(url)
        return (html, url) if html is not None else None

    async def read_page_html(self, url: str) -> str | None:
        self.asked_pages.append(url)
        return self._pages.get(url)


def _found(reader: SiteReader, website: str = _HOME_URL, **read_facts: object) -> str | None:
    """What a search of one site's pages finds, after a reading of the site that found the given facts."""
    reading = reading_of(SiteAddress.host_of(website), **read_facts)
    return asyncio.run(SiteEmailFinder(reader).find(website, reading))


class TestPageEmails:
    def test_an_address_shown_plainly_or_in_a_link_is_read_without_the_technical_ones(self) -> None:
        html = f"""<p>Écrivez à Patron@Jardins-Guillot.test.</p>{_MAILTO_LINK}
        <a href="mailto:devis@jardins-guillot.test?subject=Devis">Devis</a>
        <img src="logo@2x.png"><p>abc123@sentry.io</p>"""

        assert PageEmails.of(html) == [_ADDRESS, "devis@jardins-guillot.test", "patron@jardins-guillot.test"]

    @pytest.mark.parametrize(
        "html",
        [
            f"<p>{_as_entities(_ADDRESS)}</p>",
            f'<a href="{_as_entities("mailto:" + _ADDRESS)}">Nous écrire</a>',
            '<a href="mailto:contact%40jardins-guillot.test">Nous écrire</a>',
            f'<a class="__cf_email__" data-cfemail="{_cloudflare_code(_ADDRESS)}">[email&#160;protected]</a>',
            f'<a href="/cdn-cgi/l/email-protection#{_cloudflare_code(_ADDRESS)}">Nous écrire</a>',
            "<p>contact [at] jardins-guillot.test</p>",
            "<p>contact(at)jardins-guillot [dot] test</p>",
            "<p>contact (arobase) jardins-guillot (point) test</p>",
            "<p>contact arobase jardins-guillot.test</p>",
            f'<script type="application/ld+json">{{"@type":"LocalBusiness","email":"mailto:{_ADDRESS}"}}</script>',
        ],
        ids=[
            "entities",
            "entities in a link",
            "percent sign in a link",
            "cloudflare attribute",
            "cloudflare link",
            "[at]",
            "(at) and [dot]",
            "(arobase) and (point)",
            "arobase",
            "structured data",
        ],
    )
    def test_an_address_written_to_keep_robots_away_is_read(self, html: str) -> None:
        assert PageEmails.of(html) == [_ADDRESS]

    @pytest.mark.parametrize(
        "script",
        [
            f"document.write(unescape('{_percent_encoded(_MAILTO_LINK)}'))",
            f"eval(unescape('{_percent_encoded('document.write(' + repr(_MAILTO_LINK) + ')')}'))",
            'var mails = []; mails[0] = "contact" + "@" + "jardins-guillot" + "." + "test";',
            "var addy81 = 'contact' + '&#64;'; addy81 = addy81 + 'jardins-guillot' + '&#46;' + 'test';"
            " var addy_text81 = 'Écrivez-nous';",
        ],
        ids=["document.write", "eval", "pieces", "joomla"],
    )
    def test_an_address_a_script_writes_on_the_page_is_read(self, script: str) -> None:
        assert PageEmails.of(f"<p>Contact :</p><script>{script}</script>") == [_ADDRESS]

    def test_an_address_written_between_encoded_angle_brackets_is_read(self) -> None:
        assert PageEmails.of(f"<p>Jardins Guillot &lt;{_ADDRESS}&gt;</p>") == [_ADDRESS]

    def test_an_address_that_only_sits_in_the_code_of_a_script_is_not_the_page_s(self) -> None:
        html = (
            '<script>/*! carousel.js, auteur@gmail.com */ var owner = "webmaster@studio-web.test";'
            ' var credit = "webmaster@studio-web.test" + "Studio";</script>'
        )

        assert PageEmails.of(html) == []


class TestBusinessEmail:
    def test_the_site_s_own_domain_comes_first_and_its_contact_mailbox_before_a_person_s(self) -> None:
        emails = ["agence@studio-web.test", "jardins.guillot@gmail.com", "alice@jardins-guillot.test", _ADDRESS]

        assert BusinessEmail.among(emails, _HOST) == _ADDRESS
        assert BusinessEmail.among(emails[:3], _HOST) == "alice@jardins-guillot.test"

    @pytest.mark.parametrize(
        ("host", "email"),
        [
            ("www.atelier-morel.example", "contact@atelier-morel.test"),
            ("equip-sante.example", "contact@equipsante.example"),
            ("menuiseriemorel.test", "j.morel@menuiserie-morel.test"),
            ("www.demenagements-morel.example", "contact@morel-demenagements.test"),
            ("art-et-pierre-immobilier.example", "contact@artetpierreimmobilier.test"),
            ("laval.caves-morel.example", "laval@caves-morel.test"),
        ],
    )
    def test_a_domain_of_the_same_name_is_the_business_s_too(self, host: str, email: str) -> None:
        assert BusinessEmail.among(["support@hebergeur.test", email], host) == email

    @pytest.mark.parametrize(
        ("host", "email"),
        [
            ("batiment-morel.test", "support@hebergeur.test"),
            ("le-gourmand.test", "contact@agence-web.example"),
            ("etude-35-morel-associes.test", "am2c@am2c.example"),
            ("les-lodges-du-verger.test", "contact@studio-communication.example"),
            ("notaires-plouville.test", "cil@notaires.test"),
            ("morel-innovation.test", "communication@morel.test"),
            ("paysagiste-morel.test", "contact@morel.example"),
            ("garage-dupont.test", "contact@garage-durand.test"),
            ("club-de-voile-plouville.asso.fr", "contact@asso.test"),
            ("jardins-guillot.test", "contact@mail.jardins-guillot.example"),
        ],
    )
    def test_an_address_nothing_ties_to_the_business_is_never_taken(self, host: str, email: str) -> None:
        assert BusinessEmail.among([email], host) is None
        assert BusinessEmail.unexplained_domains([email], host) == [email.split("@")[1]]

    def test_a_public_mailbox_is_taken_when_the_business_has_no_domain_of_its_own_in_sight(self) -> None:
        emails = ["agence@studio-web.test", "jardins.guillot@orange.fr"]

        assert BusinessEmail.among(emails, _HOST) == "jardins.guillot@orange.fr"
        assert BusinessEmail.unexplained_domains(emails, _HOST) == ["studio-web.test"]

    def test_an_example_left_on_a_public_mailbox_is_nobody_s_address(self) -> None:
        assert BusinessEmail.among(["info@gmail.com", "contact@gmail.com"], _HOST) is None
        assert BusinessEmail.among(["info@gmail.com", "jardins.guillot@gmail.com"], _HOST) == (
            "jardins.guillot@gmail.com"
        )

    def test_the_mailbox_of_a_data_protection_officer_is_never_the_one_to_write_to(self) -> None:
        assert BusinessEmail.among(["dpo@jardins-guillot.test"], _HOST) is None
        assert BusinessEmail.among(["dpo@jardins-guillot.test", "alice@jardins-guillot.test"], _HOST) == (
            "alice@jardins-guillot.test"
        )

    def test_the_mailbox_of_those_who_hire_comes_after_any_other_of_the_site_s_domain(self) -> None:
        emails = ["service-recrutement@jardins-guillot.test", "alice@jardins-guillot.test"]

        assert BusinessEmail.among(emails, _HOST) == "alice@jardins-guillot.test"
        assert BusinessEmail.among(emails[:1], _HOST) == "service-recrutement@jardins-guillot.test"

    def test_a_public_mailbox_met_first_is_kept_whatever_its_name_says(self) -> None:
        emails = ["rh.renovation@gmail.com", "marie.webdesign@gmail.com"]

        assert BusinessEmail.among(emails, _HOST) == "rh.renovation@gmail.com"

    @pytest.mark.parametrize(
        ("email", "is_for_job_applications"),
        [
            ("recrutement35@jardins-guillot.test", True),
            ("candidatures.rennes@jardins-guillot.test", True),
            ("ressourceshumaines@jardins-guillot.test", True),
            ("rh2@jardins-guillot.test", True),
            ("cv@jardins-guillot.test", True),
            ("contact@jardins-guillot.test", False),
            ("rhum.arrange@jardins-guillot.test", False),
            ("stages-danse@jardins-guillot.test", False),
            ("carriere@jardins-guillot.test", False),
            ("talents.coiffure@jardins-guillot.test", False),
        ],
    )
    def test_the_mailbox_of_those_who_hire_is_told_by_its_words(
        self, email: str, is_for_job_applications: bool
    ) -> None:
        assert BusinessEmail.is_for_job_applications(email) is is_for_job_applications

    def test_where_a_site_leads_under_another_name_only_an_address_named_after_it_is_taken(self) -> None:
        emails = ["une.autre.agence@orange.fr"]

        assert BusinessEmail.among(emails, _HOST, "reseau-paysage.test") is None
        assert BusinessEmail.among([*emails, _ADDRESS], _HOST, "reseau-paysage.test") == _ADDRESS
        assert BusinessEmail.among(emails, _HOST, "jardinsguillot.test") == "une.autre.agence@orange.fr"


class TestContactPageLinks:
    def test_the_pages_are_named_by_their_address_or_by_the_words_of_their_link(self) -> None:
        html = """
        <a href="/nos-realisations">Réalisations</a>
        <a href="/mentions-legales#editeur">Mentions</a>
        <a href="/?page_id=1349"><span>Nous contacter</span></a>
        <a href="https://www.jardins-guillot.test/elementor-1606/">Mentions légales</a>
        <a href="/contact">Écrire</a><a href="/contact">Contact</a><a href="/#contact">Contact</a>
        <a href="mailto:contact@jardins-guillot.test">Contact</a>
        <a href="https://studio-web.test/contact">Agence</a>
        <a href="/contact-pro">Professionnels</a><a href="/cgv-mentions">CGV</a>
        """

        assert ContactPageLinks.of(html, _HOME_URL, _HOST) == [
            f"{_HOME_URL}?page_id=1349",
            f"{_HOME_URL}contact",
            f"{_HOME_URL}mentions-legales",
            f"{_HOME_URL}elementor-1606/",
        ]

    def test_a_link_written_with_html_entities_is_followed_at_its_real_address(self) -> None:
        html = """
        <a href="/index.php?option=com_contact&amp;view=contact">Écrire</a>
        <a href="/infos">Informations l&eacute;gales</a>
        """

        assert ContactPageLinks.of(html, _HOME_URL, _HOST) == [
            f"{_HOME_URL}index.php?option=com_contact&view=contact",
            f"{_HOME_URL}infos",
        ]

    def test_the_privacy_policy_and_the_terms_of_sale_come_after_the_legal_notice(self) -> None:
        html = """
        <a href="/politique-de-confidentialite">Vos données</a>
        <a href="/vente">Conditions générales de vente</a>
        <a href="/cookies">Cookies</a>
        <a href="/informations">Mentions légales</a>
        """

        assert ContactPageLinks.of(html, _HOME_URL, _HOST) == [
            f"{_HOME_URL}informations",
            f"{_HOME_URL}politique-de-confidentialite",
            f"{_HOME_URL}vente",
        ]

    def test_two_links_to_the_same_page_take_one_place(self) -> None:
        html = '<a href="/contact">Contact</a><a href="/contact/">Contact</a><a href="/nous-contacter">Contact</a>'

        assert ContactPageLinks.of(html, _HOME_URL, _HOST) == [f"{_HOME_URL}contact", f"{_HOME_URL}nous-contacter"]

    def test_a_site_that_moved_to_another_domain_links_to_that_one(self) -> None:
        html = '<a href="https://jardinsguillot.test/contact">Contact</a><a href="/mentions-legales">Mentions</a>'

        assert ContactPageLinks.of(html, "https://jardinsguillot.test/", _HOST) == [
            "https://jardinsguillot.test/contact",
            "https://jardinsguillot.test/mentions-legales",
        ]


class TestSiteEmailFinder:
    def test_an_address_of_the_home_page_is_taken_without_opening_another_page(self) -> None:
        reader = PagesServedFromMemory(
            {_HOME_URL: '<p>contact [at] jardins-guillot.test</p><a href="/contact">Contact</a>'}
        )

        assert _found(reader) == _ADDRESS
        assert reader.asked_pages == [_HOME_URL]

    def test_the_contact_and_legal_pages_the_home_page_links_to_are_read_before_choosing(self) -> None:
        reader = PagesServedFromMemory(
            {
                _HOME_URL: '<a href="/contact">Contact</a><a href="/mentions-legales">Mentions légales</a>',
                f"{_HOME_URL}contact": "<p>jardins.guillot@orange.fr</p>",
                f"{_HOME_URL}mentions-legales": f"<p>Éditeur : {_ADDRESS}. Création : agence@studio-web.test</p>",
            }
        )

        assert _found(reader) == _ADDRESS
        assert reader.asked_pages == [_HOME_URL, f"{_HOME_URL}contact", f"{_HOME_URL}mentions-legales"]

    @pytest.mark.parametrize(
        ("legal_page", "expected_address"),
        [
            pytest.param(
                "<p>communication@jardins-guillot.test</p>", "communication@jardins-guillot.test", id="another"
            ),
            pytest.param("<p>Éditeur : Jardins Guillot</p>", "rh@jardins-guillot.test", id="none other"),
        ],
    )
    def test_the_mailbox_of_those_who_hire_is_taken_only_once_the_pages_show_no_other(
        self, legal_page: str, expected_address: str
    ) -> None:
        reader = PagesServedFromMemory(
            {
                _HOME_URL: '<p>rh@jardins-guillot.test</p><a href="/mentions-legales">Mentions légales</a>',
                f"{_HOME_URL}mentions-legales": legal_page,
            }
        )

        assert _found(reader) == expected_address

    def test_the_mailbox_of_those_who_hire_found_before_the_time_runs_out_is_kept(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class SlowPages(PagesServedFromMemory):
            async def read_page_html(self, url: str) -> str | None:
                await asyncio.sleep(1)
                return await super().read_page_html(url)

        monkeypatch.setattr(SiteEmailFinder, "_SECONDS_PER_SITE", 0.05)
        reader = SlowPages(
            {_HOME_URL: '<p>rh@jardins-guillot.test</p><a href="/mentions-legales">Mentions légales</a>'}
        )

        assert _found(reader) == "rh@jardins-guillot.test"

    def test_the_usual_pages_are_tried_when_the_home_page_links_to_none(self) -> None:
        reader = PagesServedFromMemory(
            {_HOME_URL: "<h1>Jardins Guillot</h1>", f"{_HOME_URL}mentions-legales": f"<p>{_ADDRESS}</p>"}
        )

        assert _found(reader) == _ADDRESS
        assert reader.asked_pages == [_HOME_URL, f"{_HOME_URL}contact", f"{_HOME_URL}mentions-legales"]

    def test_a_site_that_moved_is_read_where_it_is_now_and_keeps_its_own_address(self) -> None:
        moved_home_url = "https://jardinsguillot.test/"
        reader = PagesServedFromMemory(
            {
                moved_home_url: '<a href="https://jardinsguillot.test/nous-ecrire">Contact</a>',
                f"{moved_home_url}nous-ecrire": f"<p>bonjour@jardinsguillot.test, {_ADDRESS}</p>",
            },
            moved_hosts={_HOST: moved_home_url},
        )

        assert _found(reader) == _ADDRESS

    def test_on_a_site_now_served_under_another_name_only_an_address_named_after_the_site_is_taken(self) -> None:
        network_page_url = "https://reseau-paysage.test/agences/jardins-guillot.html"
        pages = {
            network_page_url: '<p>siege@reseau-paysage.test</p><a href="/mentions-legales">Mentions légales</a>',
            "https://reseau-paysage.test/mentions-legales": "<p>Éditeur : une.autre.agence@orange.fr</p>",
        }
        moved_hosts = {_HOST: network_page_url}
        pages_with_its_own_address = {**pages, "https://reseau-paysage.test/contact": f"<p>{_ADDRESS}</p>"}

        assert _found(PagesServedFromMemory(pages, moved_hosts)) is None
        assert _found(PagesServedFromMemory(pages_with_its_own_address, moved_hosts)) == _ADDRESS

    def test_an_address_whose_domain_leads_to_the_site_is_the_business_s(self) -> None:
        reader = PagesServedFromMemory(
            {
                _HOME_URL: "<p>agence@studio-web.test, contact@guillot-paysage.test</p>",
                "https://studio-web.test/": "<h1>Studio Web</h1>",
                _HOME_URL.replace("www.", ""): "<h1>Jardins Guillot</h1>",
            },
            moved_hosts={"guillot-paysage.test": _HOME_URL.replace("www.", "")},
        )

        assert _found(reader) == "contact@guillot-paysage.test"

    def test_an_address_on_a_domain_without_a_mail_server_is_passed_over_for_the_one_of_another_page(self) -> None:
        reader = PagesServedFromMemory(
            {
                _HOME_URL: f'{_MAILTO_LINK}<a href="/contact">Contact</a>',
                f"{_HOME_URL}contact": "<p>jardins.guillot@orange.fr</p>",
            }
        )

        assert _found(reader, has_mail_server=False) == "jardins.guillot@orange.fr"
        assert _found(reader) == _ADDRESS

    def test_an_old_address_of_another_page_on_a_domain_that_receives_no_mail_is_passed_over(
        self, domains_without_mail: set[str]
    ) -> None:
        reader = PagesServedFromMemory(
            {
                _HOME_URL: '<a href="/contact">Contact</a><a href="/mentions-legales">Mentions légales</a>',
                f"{_HOME_URL}contact": "<p>contact@jardinsguillot.test</p>",
                f"{_HOME_URL}mentions-legales": "<p>Éditeur : jardins.guillot@orange.fr</p>",
            }
        )

        assert _found(reader) == "contact@jardinsguillot.test"
        domains_without_mail.add("jardinsguillot.test")
        assert _found(reader) == "jardins.guillot@orange.fr"

    def test_an_address_its_mail_server_called_unknown_is_passed_over(self) -> None:
        reader = PagesServedFromMemory(
            {
                _HOME_URL: '<a href="/contact">Contact</a><a href="/mentions-legales">Mentions légales</a>',
                f"{_HOME_URL}contact": f"<p>{_ADDRESS}</p>",
                f"{_HOME_URL}mentions-legales": "<p>Éditeur : jardins.guillot@orange.fr</p>",
            }
        )

        found = asyncio.run(SiteEmailFinder(reader).find(_HOME_URL, reading_of(_HOST), [_ADDRESS]))

        assert found == "jardins.guillot@orange.fr"

    def test_the_agency_that_signs_many_sites_is_looked_up_once_and_never_taken(self) -> None:
        other_home_url = "https://www.garage-jacquet.test/"
        reader = PagesServedFromMemory(
            {
                _HOME_URL: "<p>agence@studio-web.test</p>",
                other_home_url: "<p>agence@studio-web.test</p>",
                "https://studio-web.test/": "<h1>Studio Web</h1>",
            }
        )
        finder = SiteEmailFinder(reader)

        found = [
            asyncio.run(finder.find(url, reading_of(SiteAddress.host_of(url)))) for url in (_HOME_URL, other_home_url)
        ]

        assert found == [None, None]
        assert reader.asked_pages.count("https://studio-web.test/") == 1

    def test_a_site_that_does_not_answer_or_misbehaves_gives_no_address(self) -> None:
        class BrokenReader(PagesServedFromMemory):
            async def read_page_html(self, url: str) -> str | None:
                raise RuntimeError("page illisible")

        assert _found(PagesServedFromMemory({})) is None
        assert _found(BrokenReader({_HOME_URL: "<h1>Jardins Guillot</h1>"})) is None


class TestReadPage:
    @staticmethod
    def _read(monkeypatch: pytest.MonkeyPatch, answers: dict[bool, httpx.Response | Exception]) -> str | None:
        """Read a page over connections that answer as told, by whether the certificate is checked."""

        def new_client(_self: SiteReader, *, verify: bool) -> httpx.AsyncClient:
            def answer(_request: httpx.Request) -> httpx.Response:
                answered: httpx.Response | Exception = answers[verify]
                if isinstance(answered, Exception):
                    raise answered
                return answered

            return httpx.AsyncClient(transport=httpx.MockTransport(answer))

        monkeypatch.setattr(SiteReader, "_new_client", new_client)

        async def read() -> str | None:
            async with SiteReader() as reader:
                return await reader.read_page_html(f"{_HOME_URL}mentions-legales")

        return asyncio.run(read())

    def test_a_page_is_read_even_behind_a_bad_certificate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        bad_certificate = httpx.ConnectError("CERTIFICATE_VERIFY_FAILED")

        assert self._read(monkeypatch, {True: httpx.Response(200, html="<p>Mentions</p>")}) == "<p>Mentions</p>"
        assert (
            self._read(monkeypatch, {True: bad_certificate, False: httpx.Response(200, html="<p>Mentions</p>")})
            == "<p>Mentions</p>"
        )

    def test_a_missing_page_a_file_or_a_site_that_does_not_answer_gives_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        missing = httpx.Response(404, html="<p>contact@jardins-guillot.test</p>")
        file = httpx.Response(200, content=b"%PDF-1.7", headers={"content-type": "application/pdf"})

        assert self._read(monkeypatch, {True: missing}) is None
        assert self._read(monkeypatch, {True: file}) is None
        assert self._read(monkeypatch, {True: httpx.ConnectTimeout("trop lent")}) is None
