"""
A hacked site's home page with what it hides from the visitor brought into view, which the core photographs on a
computer and on a phone in place of the site as it looks: what is hidden is shown at the top of the page, above
everything the site shows, and the core frames it in red and cuts each photograph around it.

What is hidden is shown as the site serves it, each block once, cut to the height of a photograph. Nothing in the page
runs (its scripts are removed and a security policy blocks any left), the loading screens a script would have taken
away are hidden, its addresses resolve against the site, and search engines never index it.
"""

from __future__ import annotations

import html
import re
from typing import ClassVar

from devleadhunter_site_care.services.hidden_links_page import HiddenLinksPage
from devleadhunter_site_care.services.site_reader import SiteAddress, SiteReader


class RevealedHomePage:
    """Builds a site's home page with what it hides in view at its top, marked for the core to frame."""

    _FRAME_CAPTION: ClassVar[str] = "Caché aux visiteurs, rendu visible ici"
    _COMMENT_OR_BODY_OPENING_TAG: ClassVar[re.Pattern[str]] = re.compile(
        r"<!--.*?-->|<body\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", re.IGNORECASE | re.DOTALL
    )
    _DOCTYPE: ClassVar[re.Pattern[str]] = re.compile(r"<!doctype\b[^>]*>", re.IGNORECASE)
    _HEAD_OPENING_TAG: ClassVar[re.Pattern[str]] = re.compile(r"<head\b[^>]*>", re.IGNORECASE)
    _HEAD_CLOSING_TAG: ClassVar[re.Pattern[str]] = re.compile(r"</head\s*>", re.IGNORECASE)
    _REFRESH_TAG: ClassVar[re.Pattern[str]] = re.compile(
        r"<meta\b[^>]*http-equiv\s*=\s*[\"']?refresh[^>]*>", re.IGNORECASE
    )
    _BLOCK_STYLE: ClassVar[str] = (
        "display:block!important;position:relative!important;z-index:2147483647!important;"
        "visibility:visible!important;opacity:1!important;max-height:480px!important;overflow:hidden!important;"
        "overflow-wrap:anywhere!important;text-align:left!important;color:#111!important;font-size:16px!important;"
        "line-height:1.5!important"
    )
    _PAGE_WITHOUT_SCRIPTS_STYLE: ClassVar[str] = (
        "html,body{visibility:visible!important;opacity:1!important;overflow:visible!important}"
        ":is([class*=preload],[id*=preload],[class*=loader],[id*=loader],[class*=spinner])"
        ":not(html,body,#dlh-revealed *){display:none!important}"
        "[class*=wow],[class*=animate],[data-aos]{visibility:visible!important;opacity:1!important;"
        "transform:none!important;animation:none!important}"
    )
    _BLOCK_CONTENTS_STYLE: ClassVar[str] = (
        "#dlh-revealed *{display:revert!important;visibility:visible!important;opacity:1!important;"
        "position:static!important;width:auto!important;height:auto!important;max-width:100%!important;"
        "max-height:none!important;overflow:visible!important;text-indent:0!important;margin-left:0!important;"
        "margin-top:0!important;transform:none!important;clip:auto!important;clip-path:none!important;"
        "color:#111!important;background:transparent!important;font-size:inherit!important;"
        "line-height:inherit!important}"
        "#dlh-revealed a{color:#b91c1c!important;text-decoration:underline!important}"
        "#dlh-revealed a[href]::after{content:' → ' attr(href)}"
    )

    async def build(self, website_url: str) -> str | None:
        """
        A site's home page with what it hides in view, read from it now.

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
        hidden_contents: list[str] = HiddenLinksPage.hidden_contents(page_html, SiteAddress.host_of(website_url))
        if not hidden_contents:
            return None
        return self.render(page_html, hidden_contents, page_url=page_url)

    @classmethod
    def render(cls, page_html: str, hidden_contents: list[str], *, page_url: str) -> str:
        """
        A home page with what it hides in view at its top and marked, in which nothing runs.

        Args:
            page_html: The home page, as the site serves it.
            hidden_contents: What its hidden blocks hold, as the site serves it.
            page_url: The address the home page was served from, which its own addresses resolve against.

        Returns:
            The page's HTML without its scripts or refresh tags: the hidden contents in a block placed before anything
            the site shows, and the tags and the style that make it safe to photograph in its head.
        """
        page: str = cls._without_scripts_or_refresh(page_html)
        block: str = (
            f'<div id="dlh-revealed" data-problem-frame="{html.escape(cls._FRAME_CAPTION)}" style="{cls._BLOCK_STYLE}">'
            f"{cls._without_scripts_or_refresh(''.join(hidden_contents))}</div>"
        )
        block_start: int = cls._block_start(page)
        page = page[:block_start] + block + page[block_start:]
        head_closing_tag: re.Match[str] | None = cls._HEAD_CLOSING_TAG.search(page)
        style_start: int = head_closing_tag.start() if head_closing_tag is not None else block_start + len(block)
        page_style: str = f"<style>{cls._PAGE_WITHOUT_SCRIPTS_STYLE}{cls._BLOCK_CONTENTS_STYLE}</style>"
        page = page[:style_start] + page_style + page[style_start:]
        head_opening_tag: re.Match[str] | None = cls._HEAD_OPENING_TAG.search(page)
        head_start: int = head_opening_tag.end() if head_opening_tag is not None else cls._doctype_end(page)
        return page[:head_start] + HiddenLinksPage.harmless_head_tags(page_url) + page[head_start:]

    @classmethod
    def _without_scripts_or_refresh(cls, page_html: str) -> str:
        """HTML without its scripts and without the tags that send the browser to another page."""
        return cls._REFRESH_TAG.sub("", HiddenLinksPage.without_scripts(page_html))

    @classmethod
    def _block_start(cls, page_html: str) -> int:
        """Where the block goes: right after the body's opening tag, else after the head, else after the doctype."""
        for tag in cls._COMMENT_OR_BODY_OPENING_TAG.finditer(page_html):
            if not tag.group().startswith("<!--"):
                return tag.end()
        head_closing_tag: re.Match[str] | None = cls._HEAD_CLOSING_TAG.search(page_html)
        return head_closing_tag.end() if head_closing_tag is not None else cls._doctype_end(page_html)

    @classmethod
    def _doctype_end(cls, page_html: str) -> int:
        """Where a page's doctype ends, 0 when it has none."""
        doctype: re.Match[str] | None = cls._DOCTYPE.search(page_html)
        return doctype.end() if doctype is not None else 0


revealed_home_page = RevealedHomePage()
