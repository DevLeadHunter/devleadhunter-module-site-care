"""What counts as a business's own site: never an email address, its mailbox's provider or a network's outlet page."""

from __future__ import annotations

import pytest

from devleadhunter_site_care.services.site_reader import SiteAddress


def _is_own_site(website: str) -> bool:
    """Whether a plumber's address, as a source writes it, is taken for the business's own site."""
    host: str = SiteAddress.bare_host(SiteAddress.host_of(website))
    return SiteAddress.is_own_site(website, host, "Plomberie Guillot", "plombier")


class TestSiteAddress:
    @pytest.mark.parametrize(
        "website",
        [
            "https://plomberie.guillot@orange.fr",
            "plomberie.guillot@wanadoo.fr",
            "mailto:plomberie.guillot@gmail.com",
            "HTTP://Plomberie.Guillot@Orange.fr/",
        ],
    )
    def test_an_email_address_written_as_the_site_is_no_site(self, website: str) -> None:
        assert SiteAddress.is_a_mailbox(website)
        assert not _is_own_site(website)

    @pytest.mark.parametrize("website", ["https://www.orange.fr", "http://wanadoo.fr/", "gmail.com", "http://free.fr"])
    def test_a_mailbox_provider_s_own_site_is_no_business_s(self, website: str) -> None:
        assert not SiteAddress.is_a_mailbox(website)
        assert not _is_own_site(website)

    @pytest.mark.parametrize(
        "website",
        [
            "https://www.plomberie-guillot.test/",
            "http://plomberie-guillot.free.fr/",
            "https://plomberie-guillot.test/@actualites",
            "https://plomberie-guillot.test/contact",
            "https://plomberie-guillot.test/agence/",
            "https://plomberie-guillot.test/realisations/salle-de-bain",
        ],
    )
    def test_a_business_s_own_site_stays_its_own(self, website: str) -> None:
        assert not SiteAddress.is_a_mailbox(website)
        assert not SiteAddress.is_an_outlet_page(website)
        assert _is_own_site(website)

    @pytest.mark.parametrize(
        "website",
        [
            "https://www.reseau-auto.test/garages/dijon?utm_source=google",
            "https://reseau-auto.test/centres/reseau-auto-chartres-ouest-b11.html",
            "https://recrutement.reseau-paysage.test/agence/atlantique-la-rochelle/",
            "https://reseau-auto.test/fr/fr/agences/mulhouse",
        ],
    )
    def test_a_network_s_page_for_one_outlet_is_no_business_s_site(self, website: str) -> None:
        assert SiteAddress.is_an_outlet_page(website)
        assert not _is_own_site(website)

    @pytest.mark.parametrize(
        ("host", "folded_host"),
        [
            ("café-guillot.test", "cafe-guillot.test"),
            ("Plomberie-Guillot.test", "plomberie-guillot.test"),
            ("plomberie-guillot.test", "plomberie-guillot.test"),
        ],
    )
    def test_two_hosts_an_accent_or_a_capital_apart_are_compared_as_one(self, host: str, folded_host: str) -> None:
        assert SiteAddress.folded_host(host) == folded_host
