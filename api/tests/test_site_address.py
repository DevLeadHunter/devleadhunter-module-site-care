"""What counts as a business's own site: never an email address written in its place, nor its mailbox's provider."""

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
        ],
    )
    def test_a_business_s_own_site_stays_its_own(self, website: str) -> None:
        assert not SiteAddress.is_a_mailbox(website)
        assert _is_own_site(website)
