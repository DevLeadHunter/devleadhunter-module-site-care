"""The page the core photographs for the posts a hack published: each title with its address, in view."""

from __future__ import annotations

import asyncio

import pytest

from devleadhunter_site_care.services.site_reader import ServedPage, SiteReader
from devleadhunter_site_care.services.spam_posts_page import SpamPostsPage

_SITE_URL: str = "https://www.jardins-guillot.test/"
_HOME_PAGE: str = "<html><head><title>Jardins Guillot</title></head><body><h1>Jardins Guillot</h1></body></html>"
_CASINO_POST: str = f"« Best Online Casinos of 2026 » → {_SITE_URL}best-casinos/"
_BURST_POST: str = f"« Dix idées pour → votre terrasse » → {_SITE_URL}dix-idees/"
_PLANTED_FEED: str = (
    "<rss><channel>"
    f"<item><title>Best Online Casinos of 2026</title><link>{_SITE_URL}best-casinos/</link></item>"
    f"<item><title>Dix idées pour → votre terrasse</title><link>{_SITE_URL}dix-idees/</link></item>"
    f"<item><title>Taille des haies en mars</title><link>{_SITE_URL}taille-des-haies/</link></item>"
    "</channel></rss>"
)
_HONEST_FEED: str = (
    f"<rss><channel><item><title>Taille des haies en mars</title><link>{_SITE_URL}taille-des-haies/</link></item>"
    "</channel></rss>"
)


def test_the_page_frames_each_post_with_its_address_and_runs_nothing() -> None:
    page_html: str = SpamPostsPage().render(
        [f"« Best <b>Casinos</b> » → {_SITE_URL}best-casinos/", _BURST_POST],
        host="jardins-guillot.test",
        page_url=_SITE_URL,
    )

    assert "Des articles publiés sur jardins-guillot.test" in page_html
    assert f"<p>« Best &lt;b&gt;Casinos&lt;/b&gt; »<br><a>{_SITE_URL}best-casinos/</a></p>" in page_html
    assert f"<p>« Dix idées pour → votre terrasse »<br><a>{_SITE_URL}dix-idees/</a></p>" in page_html
    assert '<meta http-equiv="Content-Security-Policy" content="script-src \'none\'">' in page_html
    assert '<meta name="robots" content="noindex, nofollow">' in page_html


def test_the_page_shows_the_posts_the_sheet_tells_of_that_the_feed_still_lists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served_feeds: list[ServedPage | None] = [
        ServedPage(200, f"{_SITE_URL}feed/", _PLANTED_FEED),
        ServedPage(200, f"{_SITE_URL}feed/", _PLANTED_FEED),
        ServedPage(200, f"{_SITE_URL}feed/", _HONEST_FEED),
        ServedPage(404, f"{_SITE_URL}feed/", ""),
        None,
    ]
    asked_addresses: list[str] = []

    async def home_page_served(reader: SiteReader, website: str) -> tuple[str, str]:
        return _HOME_PAGE, _SITE_URL

    async def feed_served(reader: SiteReader, url: str, identity_headers: dict[str, str]) -> ServedPage | None:
        asked_addresses.append(url)
        return served_feeds.pop(0)

    monkeypatch.setattr(SiteReader, "read_home_page_html", home_page_served)
    monkeypatch.setattr(SiteReader, "read_page_as", feed_served)

    of_a_casino_post: str | None = asyncio.run(SpamPostsPage().build(_SITE_URL, [_CASINO_POST]))
    of_a_judged_burst: str | None = asyncio.run(SpamPostsPage().build(_SITE_URL, [_BURST_POST]))
    other_pages: list[str | None] = [
        asyncio.run(SpamPostsPage().build(_SITE_URL, [_CASINO_POST, _BURST_POST])) for _ in range(3)
    ]

    assert of_a_casino_post is not None and f"<a>{_SITE_URL}best-casinos/</a>" in of_a_casino_post
    assert "terrasse" not in of_a_casino_post and "Taille des haies" not in of_a_casino_post
    assert of_a_judged_burst is not None and f"<a>{_SITE_URL}dix-idees/</a>" in of_a_judged_burst
    assert "Casinos" not in of_a_judged_burst
    assert other_pages == [None, None, None]
    assert asked_addresses == [f"{_SITE_URL}feed/"] * 5
