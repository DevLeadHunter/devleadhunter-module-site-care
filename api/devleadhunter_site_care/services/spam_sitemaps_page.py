"""
The page the core photographs to show the site maps a hack announces to Google in a site's ``robots.txt``: those
lines of the file, as it is served now, framed in red.

The page holds their words only, and search engines never index it.
"""

from __future__ import annotations

import html
from typing import ClassVar
from urllib.parse import urljoin

from devleadhunter_site_care.services.hidden_links_page import HiddenLinksPage
from devleadhunter_site_care.services.site_hack_signs import HackSignFacts
from devleadhunter_site_care.services.site_reader import ServedPage, SiteAddress, SiteReader


class SpamSitemapsPage:
    """Builds the page that shows the site maps a hack announces in a site's ``robots.txt``."""

    FRAME_TITLE: ClassVar[str] = "Dans le fichier robots.txt de {host}"
    FRAME_LEAD: ClassVar[str] = "Ce fichier annonce à Google {count} plans de site de ce genre :"
    FRAME_LEAD_OF_FIRST_LINES: ClassVar[str] = (
        "Ce fichier annonce à Google {count} plans de site de ce genre. Les {shown} premiers :"
    )
    _LINES_SHOWN: ClassVar[int] = 12

    async def build(self, website_url: str) -> str | None:
        """
        The page of the site maps a hack announces in a site's ``robots.txt``, read from the file now.

        Args:
            website_url: The site.

        Returns:
            The page's HTML, None when the site does not answer or its file no longer announces such site maps.
        """
        async with SiteReader() as reader:
            home: tuple[str, str] | None = await reader.read_home_page_html(website_url)
            if home is None:
                return None
            robots_file: ServedPage | None = await reader.read_page_as(urljoin(home[1], "/robots.txt"), {})
        if robots_file is None or robots_file.status_code != 200:
            return None
        if HackSignFacts.spam_sitemaps_sign(robots_file.html) is None:
            return None
        return self.render(
            HackSignFacts.spam_sitemap_lines(robots_file.html), host=SiteAddress.host_of(website_url), page_url=home[1]
        )

    def render(self, lines: list[str], *, host: str, page_url: str) -> str:
        """
        The page showing lines of a site's ``robots.txt``, framed and in view.

        Args:
            lines: The lines that announce the site maps of a hack, as the file writes them.
            host: The site's host, named in the frame's title.
            page_url: The address of the site's home page.

        Returns:
            The page's HTML.
        """
        lines_html: str = "".join(f"<p><a>{html.escape(line)}</a></p>" for line in lines[: self._LINES_SHOWN])
        lead: str = self.FRAME_LEAD if len(lines) <= self._LINES_SHOWN else self.FRAME_LEAD_OF_FIRST_LINES
        return HiddenLinksPage.framed(
            self.FRAME_TITLE.format(host=host),
            lead.format(count=len(lines), shown=self._LINES_SHOWN),
            lines_html,
            page_url=page_url,
        )


spam_sitemaps_page = SpamSitemapsPage()
