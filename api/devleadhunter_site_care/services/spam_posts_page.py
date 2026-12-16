"""
The page the core photographs to show the posts a hack published on a site: their titles and addresses, as the
site's feed lists them now, framed in red.

The page holds their words only, and search engines never index it.
"""

from __future__ import annotations

import html
from typing import ClassVar
from urllib.parse import urljoin

from devleadhunter_site_care.services.hidden_links_page import HiddenLinksPage
from devleadhunter_site_care.services.site_hack_signs import HackSignFacts
from devleadhunter_site_care.services.site_reader import ServedPage, SiteAddress, SiteReader


class SpamPostsPage:
    """Builds the page that shows the posts a hack published on a site."""

    FRAME_TITLE: ClassVar[str] = "Des articles publiés sur {host}"
    FRAME_LEAD: ClassVar[str] = "Ils sont en ligne sur le site. Sous chaque titre, son adresse."

    async def build(self, website_url: str, told_posts: list[str]) -> str | None:
        """
        The page of the posts a site's sheet tells of, those its feed still lists now.

        Args:
            website_url: The site.
            told_posts: The posts as the sheet tells them: title, then address.

        Returns:
            The page's HTML, None when the site does not answer or its feed lists none of those posts any more.
        """
        async with SiteReader() as reader:
            home: tuple[str, str] | None = await reader.read_home_page_html(website_url)
            if home is None:
                return None
            feed: ServedPage | None = await reader.read_page_as(urljoin(home[1], "/feed/"), {})
        if feed is None or feed.status_code != 200:
            return None
        posts: list[str] = HackSignFacts.posts_still_in_feed(feed.html, told_posts)
        if not posts:
            return None
        return self.render(posts, host=SiteAddress.host_of(website_url), page_url=home[1])

    def render(self, posts: list[str], *, host: str, page_url: str) -> str:
        """
        The page showing posts of a site, framed and in view.

        Args:
            posts: Each post as its sign tells it: its title, then its address.
            host: The site's host, named in the frame's title.
            page_url: The address of the site's home page.

        Returns:
            The page's HTML.
        """
        posts_html: str = "".join(
            f"<p>{html.escape(title)}<br><a>{html.escape(address)}</a></p>"
            for title, _, address in (post.rpartition(" → ") for post in posts)
        )
        return HiddenLinksPage.framed(
            self.FRAME_TITLE.format(host=host), self.FRAME_LEAD, posts_html, page_url=page_url
        )


spam_posts_page = SpamPostsPage()
