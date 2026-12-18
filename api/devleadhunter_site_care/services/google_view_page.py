"""
The page the core photographs to show what a hacked site serves to Google and to no visitor.

It shows the title and the first words of the site's own answer to Google's robot, as it is served now: its home
page when that one differs for the robot, else a page that does not exist for visitors. Nothing in it runs, and
search engines never index it.
"""

from __future__ import annotations

import html
from typing import ClassVar

from devleadhunter_site_care.services.hidden_links_page import HiddenLinksPage
from devleadhunter_site_care.services.site_hack_signs import HackSignFacts, HackSignReader, ShownPage
from devleadhunter_site_care.services.site_reader import HackSign, ServedPage, SiteAddress, SiteReader


class GoogleViewPage:
    """Builds the page that shows what a site serves to Google's robot."""

    FRAME_TITLE: ClassVar[str] = "Ce que {host} montre à Google, et que ses visiteurs ne voient pas"
    FRAME_LEAD: ClassVar[str] = "Le titre et le début de la page que le site sert au robot de Google :"
    _TEXT_SHOWN_LENGTH: ClassVar[int] = 450

    async def build(self, website_url: str) -> str | None:
        """
        The page a site serves to Google's robot and to no visitor, read from the site now.

        Args:
            website_url: The site.

        Returns:
            The page to photograph, None when the site does not answer or now serves the robot
            nothing that proves a hack.
        """
        async with SiteReader() as reader:
            home: tuple[str, str] | None = await reader.read_home_page_html(website_url)
            if home is None:
                return None
            home_page: ShownPage = ShownPage.of(ServedPage(status_code=200, url=home[1], html=home[0]))
            sign_reader: HackSignReader = HackSignReader(reader)
            shown_to_google: ShownPage | None = await self._home_page_planted_for_google(reader, sign_reader, home_page)
            if shown_to_google is None:
                ghost: tuple[HackSign, ShownPage] | None = await sign_reader.ghost_page(home_page)
                shown_to_google = ghost[1] if ghost is not None and await sign_reader.proves_a_hack(ghost[0]) else None
        if shown_to_google is None:
            return None
        return self.render(shown_to_google, home_page, host=SiteAddress.host_of(website_url))

    def render(self, shown_to_google: ShownPage, shown_to_visitors: ShownPage, *, host: str) -> str:
        """
        The title and the first words of a page served to Google's robot, beside the title visitors see.

        Words are shown, not the page itself: without its scripts and its pictures, such a page is often blank.

        Args:
            shown_to_google: The page the robot is served.
            shown_to_visitors: The home page a visitor is served.
            host: The site's host, named in the title.

        Returns:
            The page's HTML, in which nothing runs.
        """
        text: str = shown_to_google.text[: self._TEXT_SHOWN_LENGTH]
        lines: list[tuple[str, str]] = [
            ("Titre de la page servie à Google", shown_to_google.title),
            ("Titre que voient ses visiteurs", shown_to_visitors.title),
            ("Début de la page servie à Google", f"{text}…" if len(shown_to_google.text) > len(text) else text),
        ]
        contents: str = "".join(
            f"<p><strong>{html.escape(label)} :</strong> {html.escape(value)}</p>" for label, value in lines if value
        )
        return HiddenLinksPage.framed(
            self.FRAME_TITLE.format(host=host), self.FRAME_LEAD, contents, page_url=shown_to_google.url
        )

    @staticmethod
    async def _home_page_planted_for_google(
        reader: SiteReader, sign_reader: HackSignReader, home_page: ShownPage
    ) -> ShownPage | None:
        """The home page as the robot is served it, None when it is not another page that proves a hack."""
        served: ServedPage | None = await reader.read_page_as(home_page.url, HackSignReader.GOOGLE_ROBOT_HEADERS)
        if served is None:
            return None
        shown_to_google: ShownPage = ShownPage.of(served)
        sign: HackSign | None = HackSignFacts.other_page_sign(home_page, shown_to_google)
        return shown_to_google if sign is not None and await sign_reader.proves_a_hack(sign) else None


google_view_page = GoogleViewPage()
