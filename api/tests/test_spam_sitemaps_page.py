"""The page the core photographs for the site maps a hack announces in ``robots.txt``: those lines, in view."""

from __future__ import annotations

import asyncio

import pytest

from devleadhunter_site_care.services.site_reader import ServedPage, SiteReader
from devleadhunter_site_care.services.spam_sitemaps_page import SpamSitemapsPage

_SITE_URL: str = "https://www.jardins-guillot.test/"
_HOME_PAGE: str = "<html><head><title>Jardins Guillot</title></head><body><h1>Jardins Guillot</h1></body></html>"
_PLANTED_LINES: list[str] = [f"Sitemap: {_SITE_URL}?sitemap{number}.xml" for number in range(1, 15)]
_PLANTED_FILE: str = "\n".join(["User-agent: *", "Disallow: /wp-admin/", *_PLANTED_LINES])
_HONEST_FILE: str = f"User-agent: *\nDisallow: /wp-admin/\nSitemap: {_SITE_URL}sitemap.xml"


def test_the_page_frames_the_first_lines_and_counts_them_all() -> None:
    page_html: str = SpamSitemapsPage().render(_PLANTED_LINES, host="jardins-guillot.test", page_url=_SITE_URL)

    assert "Dans le fichier robots.txt de jardins-guillot.test" in page_html
    assert "Ce fichier annonce à Google 14 plans de site de ce genre. Les 12 premiers :" in page_html
    assert f"<p><a>Sitemap: {_SITE_URL}?sitemap12.xml</a></p>" in page_html
    assert "?sitemap13.xml" not in page_html
    assert '<meta name="robots" content="noindex, nofollow">' in page_html


def test_a_few_lines_are_all_shown_and_what_they_hold_runs_nothing() -> None:
    lines: list[str] = [f"Sitemap: {_SITE_URL}?sitemap{number}.xml&lang=<b>" for number in range(1, 4)]

    page_html: str = SpamSitemapsPage().render(lines, host="jardins-guillot.test", page_url=_SITE_URL)

    assert "Ce fichier annonce à Google 3 plans de site de ce genre :" in page_html
    assert f"<p><a>Sitemap: {_SITE_URL}?sitemap3.xml&amp;lang=&lt;b&gt;</a></p>" in page_html


def test_a_file_that_announces_planted_site_maps_gives_its_page_and_a_cleaned_one_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served_files: list[ServedPage | None] = [
        ServedPage(200, f"{_SITE_URL}robots.txt", _PLANTED_FILE),
        ServedPage(200, f"{_SITE_URL}robots.txt", _HONEST_FILE),
        ServedPage(200, f"{_SITE_URL}robots.txt", "\n".join(_PLANTED_LINES[:2])),
        ServedPage(404, f"{_SITE_URL}robots.txt", ""),
        None,
    ]
    asked_addresses: list[str] = []

    async def home_page_served(reader: SiteReader, website: str) -> tuple[str, str]:
        return _HOME_PAGE, _SITE_URL

    async def file_served(reader: SiteReader, url: str, identity_headers: dict[str, str]) -> ServedPage | None:
        asked_addresses.append(url)
        return served_files.pop(0)

    monkeypatch.setattr(SiteReader, "read_home_page_html", home_page_served)
    monkeypatch.setattr(SiteReader, "read_page_as", file_served)

    hacked_page: str | None = asyncio.run(SpamSitemapsPage().build(_SITE_URL))
    other_pages: list[str | None] = [asyncio.run(SpamSitemapsPage().build(_SITE_URL)) for _ in range(4)]

    assert hacked_page is not None and f"<a>Sitemap: {_SITE_URL}?sitemap1.xml</a>" in hacked_page
    assert "Disallow" not in hacked_page
    assert other_pages == [None, None, None, None]
    assert asked_addresses == [f"{_SITE_URL}robots.txt"] * 5
