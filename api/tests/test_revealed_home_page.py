"""The home page of a hacked site with what it hides in view at its top, marked for the core to frame, and nothing in it
runs."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from core.product_modules.notification_detail import NotificationProblemView

from devleadhunter_site_care.module import SiteCareModule
from devleadhunter_site_care.services.hidden_links_page import HiddenLinksPage
from devleadhunter_site_care.services.revealed_home_page import RevealedHomePage
from devleadhunter_site_care.services.site_evidence import SiteEvidence
from devleadhunter_site_care.services.site_reader import SiteReader

_SITE_URL: str = "https://www.jardins-guillot.test/"
_HIDDEN_LINKS: str = '<a href="https://bahis.example/">bahis siteleri</a> <a href="https://bahis.example/2">casino</a>'
_HACKED_HOME_PAGE: str = (
    '<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Jardins Guillot</title>'
    '<meta http-equiv="refresh" content="0;url=https://bahis.example/"><script>window.loaded = true;</script></head>'
    "<body><h1>Jardins Guillot</h1><p>Entretien de jardins à Rennes.</p>"
    f'<div class="footer-links" style="position:absolute; left: -7766px">{_HIDDEN_LINKS}<script>alert(1)</script></div>'
    '<p style="display:none">Rien à voir.</p></body></html>'
)
_FRAME_MARK: str = 'data-problem-frame="Caché aux visiteurs, rendu visible ici"'


def _served(served_pages: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve these home pages, one per reading."""

    async def home_page_served(reader: SiteReader, website: str) -> tuple[str, str]:
        return served_pages.pop(0), _SITE_URL

    monkeypatch.setattr(SiteReader, "read_home_page_html", home_page_served)


def test_what_the_page_hides_opens_its_body_marked_for_the_frame_and_the_rest_of_the_page_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _served([_HACKED_HOME_PAGE], monkeypatch)

    page_html: str | None = asyncio.run(RevealedHomePage().build(_SITE_URL))

    assert page_html is not None
    assert page_html.count(_FRAME_MARK) == 1
    assert f'<body><div id="dlh-revealed" {_FRAME_MARK}' in page_html
    assert f"{_HIDDEN_LINKS}</div><h1>Jardins Guillot</h1>" in page_html
    assert f'<div class="footer-links" style="position:absolute; left: -7766px">{_HIDDEN_LINKS}</div>' in page_html
    assert '<p style="display:none">Rien à voir.</p>' in page_html


def test_nothing_in_the_page_runs_its_addresses_resolve_against_the_site_and_it_is_never_indexed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _served([_HACKED_HOME_PAGE], monkeypatch)

    page_html: str | None = asyncio.run(RevealedHomePage().build(_SITE_URL))

    assert page_html is not None
    assert "<script" not in page_html and "refresh" not in page_html
    assert page_html.startswith(
        '<!doctype html><html lang="fr"><head><meta http-equiv="Content-Security-Policy" content="script-src \'none\'">'
        '<meta name="robots" content="noindex, nofollow">'
        f'<base href="{_SITE_URL}"><meta charset="utf-8">'
    )
    assert page_html.index("#dlh-revealed *{") < page_html.index("</head>")


@pytest.mark.parametrize(
    ("page_start", "body_opening_tag"),
    [
        pytest.param(
            '<!--[if lt IE 9]><body class="ie8"><![endif]--><!--[if gt IE 8]><!--><body class="page"><!--<![endif]-->',
            '<body class="page">',
            id="old internet explorer comments",
        ),
        pytest.param(
            """<head><script>document.write("<body class='late'>")</script></head><body class="page">""",
            '<body class="page">',
            id="a script that writes a body",
        ),
        pytest.param(
            '<head><!-- <script src="/old.js"> --></head><body class="page">',
            '<body class="page">',
            id="a script left in a comment",
        ),
        pytest.param(
            '<body class="page" x-init="open => true">',
            '<body class="page" x-init="open => true">',
            id="an arrow in an attribute",
        ),
    ],
)
def test_what_the_page_hides_opens_the_body_a_browser_shows(page_start: str, body_opening_tag: str) -> None:
    page_html: str = (
        f"{page_start}<h1>Jardins Guillot</h1><script>window.ready = true;</script>"
        f'<p style="display:none">{_HIDDEN_LINKS}</p></body>'
    )

    revealed: str = RevealedHomePage.render(page_html, [_HIDDEN_LINKS], page_url=_SITE_URL)

    assert f'{body_opening_tag}<div id="dlh-revealed" {_FRAME_MARK}' in revealed


def test_a_page_without_a_head_or_a_body_gets_its_tags_and_what_it_hides_right_after_its_doctype() -> None:
    page_html: str = '<!doctype html><p style="display:none"><a href="https://bahis.example/">casino</a></p>'

    revealed: str = RevealedHomePage.render(
        page_html, HiddenLinksPage.hidden_contents(page_html, "jardins-guillot.test"), page_url=_SITE_URL
    )

    assert revealed.startswith('<!doctype html><meta http-equiv="Content-Security-Policy"')
    assert revealed.index(_FRAME_MARK) < revealed.index('<p style="display:none">')
    assert revealed.endswith('<p style="display:none"><a href="https://bahis.example/">casino</a></p>')


def test_a_page_that_declares_its_charset_only_in_its_tags_keeps_its_accents(monkeypatch: pytest.MonkeyPatch) -> None:
    served_page: bytes = _HACKED_HOME_PAGE.replace('<meta charset="utf-8">', '<meta charset="iso-8859-1">').encode(
        "latin-1"
    )

    def new_client(_reader: SiteReader, *, verify: bool) -> httpx.AsyncClient:
        def answer(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=served_page, headers={"Content-Type": "text/html"})

        return httpx.AsyncClient(transport=httpx.MockTransport(answer))

    monkeypatch.setattr(SiteReader, "_new_client", new_client)

    page_html: str | None = asyncio.run(RevealedHomePage().build(_SITE_URL))

    assert page_html is not None and "Entretien de jardins à Rennes." in page_html


def test_a_cleaned_site_gives_no_page(monkeypatch: pytest.MonkeyPatch) -> None:
    _served(["<html><body><h1>Jardins Guillot</h1></body></html>"], monkeypatch)

    assert asyncio.run(RevealedHomePage().build(_SITE_URL)) is None


@pytest.mark.parametrize(
    ("problem_view", "is_revealed"),
    [
        pytest.param(
            NotificationProblemView(label=SiteEvidence.HIDDEN_LINKS_VIEW_LABEL, data={"point_key": "hacked"}),
            True,
            id="links hidden in the home page",
        ),
        pytest.param(
            NotificationProblemView(
                label=SiteEvidence.SPAM_POSTS_VIEW_LABEL,
                data={"point_key": "hacked", "view": SiteEvidence.SPAM_POSTS_VIEW, "posts": []},
            ),
            False,
            id="posts a hack published",
        ),
        pytest.param(NotificationProblemView(label="Le cadenas", data={"point_key": "https"}), False, id="no hack"),
    ],
)
def test_only_a_problem_the_home_page_hides_is_photographed_on_the_revealed_home_page(
    problem_view: NotificationProblemView, is_revealed: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    _served([_HACKED_HOME_PAGE], monkeypatch)

    page_html: str | None = asyncio.run(SiteCareModule().notification_site_page(_SITE_URL, problem_view))

    assert (page_html is not None and _FRAME_MARK in page_html) is is_revealed
