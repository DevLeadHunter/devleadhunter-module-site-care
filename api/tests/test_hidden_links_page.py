"""The page the core photographs for a hacked site: its hidden casino links in view, and nothing in it runs."""

from __future__ import annotations

import asyncio

import pytest

from devleadhunter_site_care.services.hidden_links_page import HiddenLinksPage
from devleadhunter_site_care.services.site_reader import HiddenBlock, HomePageFacts, SiteReader

_SITE_URL: str = "https://www.jardins-guillot.test/"
_HIDDEN_CONTENT: str = '<div><p>Les meilleurs bonus.</p><a href="https://bahis.example/">bahis siteleri</a></div>'
_HACKED_HOME_PAGE: str = (
    "<html><head><title>Jardins Guillot</title></head>"
    '<body class="home"><h1>Jardins Guillot</h1>'
    f'<div style="position:absolute; left: -7766px">{_HIDDEN_CONTENT}<script>alert(1)</script></div>'
    '<p style="display:none">Rien à voir.</p>'
    '<a href="https://www.jardins-guillot.test/contact">Contact</a></body></html>'
)
_HIDDEN_LINK: str = '<a href="https://bahis.example/" style="position: absolute; top: -9999px">casino siteleri</a>'
_HOME_PAGE_OF_HIDDEN_LINKS: str = (
    "<html><head><title>Jardins Guillot</title></head>"
    f'<body class="home"><h1>Jardins Guillot</h1><p>{_HIDDEN_LINK}</p><footer>{_HIDDEN_LINK}</footer></body></html>'
)


def test_the_hidden_block_of_a_gambling_link_is_found_once_with_its_content() -> None:
    blocks: list[HiddenBlock] = HomePageFacts.hidden_gambling_blocks(_HACKED_HOME_PAGE, "jardins-guillot.test")

    assert [_HACKED_HOME_PAGE[block.content_start : block.content_end] for block in blocks] == [
        f"{_HIDDEN_CONTENT}<script>alert(1)</script>"
    ]


def test_the_page_frames_the_hidden_content_alone_and_runs_nothing() -> None:
    page_html: str = HiddenLinksPage().render(
        [f"{_HIDDEN_CONTENT}<script>alert(1)</script>"], host="jardins-guillot.test", page_url=_SITE_URL
    )

    assert "Caché dans la page d’accueil de jardins-guillot.test" in page_html
    assert f'<div class="dlh-revealed__content">{_HIDDEN_CONTENT}</div></section>' in page_html
    assert "<script" not in page_html and "<h1>Jardins Guillot</h1>" not in page_html
    assert '<meta http-equiv="Content-Security-Policy" content="script-src \'none\'">' in page_html
    assert f'<base href="{_SITE_URL}">' in page_html
    assert '<meta name="robots" content="noindex, nofollow">' in page_html
    assert "a[href]::after{content:' → ' attr(href)" in page_html


def test_a_hacked_site_gives_its_page_and_a_cleaned_one_none(monkeypatch: pytest.MonkeyPatch) -> None:
    served_pages: list[str] = [_HACKED_HOME_PAGE, "<html><body><h1>Jardins Guillot</h1></body></html>"]

    async def home_page_served(reader: SiteReader, website: str) -> tuple[str, str]:
        return served_pages.pop(0), _SITE_URL

    monkeypatch.setattr(SiteReader, "read_home_page_html", home_page_served)

    hacked_page: str | None = asyncio.run(HiddenLinksPage().build(_SITE_URL))
    cleaned_page: str | None = asyncio.run(HiddenLinksPage().build(_SITE_URL))

    assert hacked_page is not None and _HIDDEN_CONTENT in hacked_page
    assert cleaned_page is None


def test_a_link_hidden_by_its_own_style_is_shown_whole_and_once(monkeypatch: pytest.MonkeyPatch) -> None:
    async def home_page_served(reader: SiteReader, website: str) -> tuple[str, str]:
        return _HOME_PAGE_OF_HIDDEN_LINKS, _SITE_URL

    monkeypatch.setattr(SiteReader, "read_home_page_html", home_page_served)

    page_html: str | None = asyncio.run(HiddenLinksPage().build(_SITE_URL))

    assert page_html is not None
    assert f'<div class="dlh-revealed__content"><p>{_HIDDEN_LINK}</p></div></section>' in page_html
