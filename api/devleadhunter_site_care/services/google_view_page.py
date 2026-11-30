"""
The page the core photographs to show what a hacked site serves to Google and to no visitor.

The page is the site's own answer to Google's robot, as it is served now: its home page when that one differs for
the robot, else a page that does not exist for visitors. Nothing in it runs (its scripts are removed and a security
policy blocks any left), its addresses resolve against the site, and search engines never index it.
"""

from __future__ import annotations

import html
import re
from typing import ClassVar

from devleadhunter_site_care.services.hidden_links_page import HiddenLinksPage
from devleadhunter_site_care.services.site_hack_signs import HackSignFacts, HackSignReader, ShownPage
from devleadhunter_site_care.services.site_reader import HackSign, ServedPage, SiteAddress, SiteReader


class GoogleViewPage:
    """Builds the page that shows what a site serves to Google's robot."""

    BANNER: ClassVar[str] = "Ce que {host} montre à Google, et que ses visiteurs ne voient pas"
    _REFRESH_TAG: ClassVar[re.Pattern[str]] = re.compile(r"<meta[^>]+http-equiv=[\"']refresh[\"'][^>]*>", re.IGNORECASE)
    _HEAD_START: ClassVar[re.Pattern[str]] = re.compile(r"<head\b[^>]*>", re.IGNORECASE)
    _BODY_START: ClassVar[re.Pattern[str]] = re.compile(r"<body\b[^>]*>", re.IGNORECASE)
    _BANNER_STYLE: ClassVar[str] = (
        "box-sizing:border-box;margin:0;padding:14px 20px;background:#b91c1c;color:#fff;"
        "font:700 18px/1.4 Arial,Helvetica,sans-serif;text-align:left"
    )

    async def build(self, website_url: str) -> str | None:
        """
        The page a site serves to Google's robot and to no visitor, read from the site now.

        Args:
            website_url: The site.

        Returns:
            The page's HTML with a banner on top, None when the site does not answer or now serves the robot
            nothing that is surely planted.
        """
        async with SiteReader() as reader:
            home: tuple[str, str] | None = await reader.read_home_page_html(website_url)
            if home is None:
                return None
            home_page: ShownPage = ShownPage.of(ServedPage(status_code=200, url=home[1], html=home[0]))
            shown_to_google: ShownPage | None = await self._home_page_planted_for_google(reader, home_page)
            if shown_to_google is None:
                ghost: tuple[HackSign, ShownPage] | None = await HackSignReader(reader).ghost_page(home_page)
                shown_to_google = ghost[1] if ghost is not None and ghost[0].is_sure else None
        if shown_to_google is None:
            return None
        return self.render(shown_to_google.html, host=SiteAddress.host_of(website_url), page_url=shown_to_google.url)

    def render(self, page_html: str, *, host: str, page_url: str) -> str:
        """
        A page served to Google's robot, harmless and under a banner that says what it is.

        Args:
            page_html: The page as the site served it.
            host: The site's host, named in the banner.
            page_url: The address the page was served from, which its addresses resolve against.

        Returns:
            The page's HTML, without scripts nor redirection.
        """
        harmless: str = self._REFRESH_TAG.sub("", HiddenLinksPage.without_scripts(page_html))
        head_tags: str = HiddenLinksPage.harmless_head_tags(page_url)
        banner: str = f'<p style="{self._BANNER_STYLE}">{html.escape(self.BANNER.format(host=host))}</p>'
        with_head_tags: str = (
            self._HEAD_START.sub(lambda start: start.group(0) + head_tags, harmless, count=1)
            if self._HEAD_START.search(harmless)
            else f"<head>{head_tags}</head>{harmless}"
        )
        if self._BODY_START.search(with_head_tags):
            return self._BODY_START.sub(lambda start: start.group(0) + banner, with_head_tags, count=1)
        return banner + with_head_tags

    @staticmethod
    async def _home_page_planted_for_google(reader: SiteReader, home_page: ShownPage) -> ShownPage | None:
        """The home page as the robot is served it, None when it is not surely another page planted for it."""
        served: ServedPage | None = await reader.read_page_as(home_page.url, HackSignReader.GOOGLE_ROBOT_HEADERS)
        if served is None:
            return None
        shown_to_google: ShownPage = ShownPage.of(served)
        sign: HackSign | None = HackSignFacts.other_page_sign(home_page, shown_to_google)
        return shown_to_google if sign is not None and sign.is_sure else None


google_view_page = GoogleViewPage()
