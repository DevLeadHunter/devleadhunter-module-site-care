"""
The page the core photographs to show a hacked site's problem: what its home page hides from the visitor, framed in
red, its links highlighted.

The page holds only the hidden blocks, as the site serves them. Nothing in it runs (their scripts are removed and a
security policy blocks any left), their addresses resolve against the site, and search engines never index it.
"""

from __future__ import annotations

import html
import re
from typing import ClassVar

from devleadhunter_site_care.services.site_hack_signs import HackSignFacts
from devleadhunter_site_care.services.site_reader import HiddenBlock, HomePageFacts, SiteAddress, SiteReader


class HiddenLinksPage:
    """Builds the page that shows what a home page hides: casino links, or the other things a hack plants."""

    FRAME_TITLE: ClassVar[str] = "Caché dans la page d’accueil de {host}"
    FRAME_LEAD: ClassVar[str] = (
        "Ce bloc est dans le code de la page, mais son style le cache. Ses liens sont en rouge, chacun suivi de "
        "l’adresse où il mène."
    )
    _LINK_OPENING_TAG: ClassVar[re.Pattern[str]] = re.compile(r"<a\s", re.IGNORECASE)
    _COMMENT_OR_SCRIPT: ClassVar[re.Pattern[str]] = re.compile(
        r"(<!--.*?-->)|<script\b.*?</script\s*>", re.IGNORECASE | re.DOTALL
    )
    _FRAME_STYLE: ClassVar[str] = (
        "body{margin:0;background:#fff}"
        "#dlh-revealed{box-sizing:border-box;max-width:440px;margin:24px;padding:24px 28px;border:4px solid #dc2626;"
        "border-radius:12px;color:#111;font:18px/1.5 Arial,Helvetica,sans-serif}"
        "#dlh-revealed *{display:revert!important;visibility:visible!important;position:static!important;"
        "opacity:1!important;width:auto!important;height:auto!important;max-width:100%!important;"
        "max-height:none!important;overflow:visible!important;overflow-wrap:anywhere!important;"
        "text-indent:0!important;margin-left:0!important;margin-top:0!important;transform:none!important;"
        "clip:auto!important;clip-path:none!important;"
        "color:#111!important;background:transparent!important;font-family:Arial,Helvetica,sans-serif!important;"
        "font-size:18px!important;line-height:1.5!important}"
        "#dlh-revealed .dlh-revealed__title{color:#b91c1c!important;font-size:24px!important;font-weight:700!important;"
        "margin:0 0 6px!important}"
        "#dlh-revealed .dlh-revealed__lead{color:#444!important;margin:0 0 18px!important}"
        "#dlh-revealed .dlh-revealed__content{border-top:1px solid #fecaca!important;padding-top:16px!important}"
        "#dlh-revealed h1,#dlh-revealed h2,#dlh-revealed h3,#dlh-revealed h4{font-size:20px!important;"
        "font-weight:700!important;margin:0 0 8px!important}"
        "#dlh-revealed p{margin:0 0 10px!important}"
        "#dlh-revealed a{color:#b91c1c!important;background:#fee2e2!important;font-weight:700!important;"
        "text-decoration:underline!important;padding:0 2px!important}"
        "#dlh-revealed a[href]::after{content:' → ' attr(href);font-weight:400}"
    )

    @classmethod
    def without_scripts(cls, page_html: str) -> str:
        """
        A page's HTML with every script taken out.

        Args:
            page_html: HTML as a site serves it.

        Returns:
            The same HTML, in which nothing runs.
        """
        return cls._COMMENT_OR_SCRIPT.sub(lambda found: found.group(1) or "", page_html)

    @staticmethod
    def harmless_head_tags(page_url: str) -> str:
        """
        The head tags of a page made to be photographed: nothing runs, nothing is indexed, addresses still resolve.

        Args:
            page_url: The address the content was served from.

        Returns:
            The security policy, the robots tag and the base address, as HTML.
        """
        return (
            '<meta http-equiv="Content-Security-Policy" content="script-src \'none\'">'
            '<meta name="robots" content="noindex, nofollow">'
            f'<base href="{html.escape(page_url, quote=True)}">'
        )

    @classmethod
    def hidden_contents(cls, page_html: str, host: str) -> list[str]:
        """
        What a hack hides in a home page: its blocks of casino links, or else the other things it hid there.

        Args:
            page_html: The home page's HTML.
            host: The site's host, whose own links never count.

        Returns:
            What each block holds (the whole link when the link itself is hidden), once, as the site serves it, in the
            page's order; empty when the page hides nothing planted.
        """
        blocks: list[HiddenBlock] = (
            HomePageFacts.hidden_gambling_blocks(page_html, host)
            or HackSignFacts.hidden_content(page_html, host).blocks
        )
        return list(dict.fromkeys(cls._shown(page_html, block) for block in blocks))

    async def build(self, website_url: str) -> str | None:
        """
        The page of what a site's home page hides, read from it now.

        Args:
            website_url: The site.

        Returns:
            The page's HTML, None when the site does not answer or no longer hides anything planted.
        """
        async with SiteReader() as reader:
            home_page: tuple[str, str] | None = await reader.read_home_page_html(website_url)
        if home_page is None:
            return None
        page_html, page_url = home_page
        host: str = SiteAddress.host_of(website_url)
        hidden_contents: list[str] = self.hidden_contents(page_html, host)
        if not hidden_contents:
            return None
        return self.render(hidden_contents, host=host, page_url=page_url)

    @classmethod
    def _shown(cls, page_html: str, block: HiddenBlock) -> str:
        """What the frame shows of a hidden block: its content, or the whole link when the link itself is hidden."""
        content: str = page_html[block.content_start : block.content_end]
        opening_tag: str = page_html[block.start : block.content_start]
        if cls._LINK_OPENING_TAG.match(opening_tag) is None:
            return content
        return f"<p>{opening_tag}{content}</a></p>"

    def render(self, hidden_contents: list[str], *, host: str, page_url: str) -> str:
        """
        The page showing hidden blocks of a home page, framed and in view.

        Args:
            hidden_contents: What each hidden block holds, as the site serves it.
            host: The site's host, named in the frame's title.
            page_url: The address the home page was served from, which the blocks' addresses resolve against.

        Returns:
            The page's HTML, without scripts.
        """
        contents_html: str = "".join(self.without_scripts(content) for content in hidden_contents)
        return self.framed(self.FRAME_TITLE.format(host=host), self.FRAME_LEAD, contents_html, page_url=page_url)

    @classmethod
    def framed(cls, title: str, lead: str, contents_html: str, *, page_url: str) -> str:
        """
        A page made to be photographed: contents in a red frame, under a title and a sentence, their links in red.

        Args:
            title: The frame's title.
            lead: The sentence under it.
            contents_html: What the frame shows, as HTML in which nothing runs.
            page_url: The address the contents' own addresses resolve against.

        Returns:
            The page's HTML.
        """
        return (
            '<!doctype html><html lang="fr"><head><meta charset="utf-8">'
            f"{cls.harmless_head_tags(page_url)}"
            f"<style>{cls._FRAME_STYLE}</style></head><body>"
            '<section id="dlh-revealed">'
            f'<p class="dlh-revealed__title">{html.escape(title)}</p>'
            f'<p class="dlh-revealed__lead">{html.escape(lead)}</p>'
            f'<div class="dlh-revealed__content">{contents_html}</div>'
            "</section></body></html>"
        )


hidden_links_page = HiddenLinksPage()
