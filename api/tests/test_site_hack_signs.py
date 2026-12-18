"""The signs of a hack a site shows to others than its visitors: what is recognised, what stays unsure, what is told."""

from __future__ import annotations

import asyncio
import base64
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from conftest import reading_of

from services.llm_service import llm_service

from devleadhunter_site_care.catalog import AddressDoubt, HackSignKind, IssueKind, PointKey, PointState
from devleadhunter_site_care.services.address_doubt_wording import AddressDoubtWording
from devleadhunter_site_care.services.google_view_page import GoogleViewPage
from devleadhunter_site_care.services.hack_judge import ExpectedBusiness, HackJudge
from devleadhunter_site_care.services.site_evidence import SiteEvidence
from devleadhunter_site_care.services.site_hack_signs import HackSignFacts, HackSignReader, PlantedWords, ShownPage
from devleadhunter_site_care.services.site_points import SitePoint, SitePointReader, StoredHackPoint
from devleadhunter_site_care.services.site_reader import (
    HackSign,
    HomePageFacts,
    OutsideLink,
    ServedPage,
    SiteReader,
    SiteReading,
)
from devleadhunter_site_care.services.site_wording import LeadWording, LeadWordings

_HOST: str = "www.jardins-guillot.test"
_DOMAIN: str = "jardins-guillot.test"
_HOME_URL: str = f"https://{_HOST}/"
_GARDEN_WORDS: str = (
    "Jardins Guillot, paysagiste à Rennes depuis vingt ans. Nous créons et nous entretenons les jardins des "
    "particuliers et des entreprises : tonte, taille de haies, plantation, clôtures, terrasses en bois, arrosage "
    "automatique. Demandez votre devis gratuit pour votre jardin, nous vous répondons dans la journée. "
)
_JAPANESE_SHOP_WORDS: str = "新品未開封の腕時計とバッグを特別価格で販売しています。送料無料でお届けします。" * 12
_INDONESIAN_GAMBLING_WORDS: str = (
    "Daftar situs slot online gacor terpercaya hari ini, bandar togel resmi dengan kemenangan paling gampang. "
    "Tempat bermain slot dan togel setiap hari, akses pasti untuk semua pemain. "
)
_MAGAZINE_WORDS: str = (
    "Le carnet gourmand : nos recettes de saison, nos conseils pour bien choisir ses produits et les "
    "dernières tendances de la cuisine. Lisez nos articles et nos guides pour mieux cuisiner chez vous. "
)
_READ_AT: datetime = datetime(2026, 12, 15, 20, 0)
_UNRELATED_FRENCH_SHOP_WORDS: str = (
    "Clavier de remplacement pour ordinateur portable, livraison rapide. Chargeur, batterie, écran, coque et "
    "accessoires informatiques à prix réduit. Commandez aujourd’hui votre clavier compatible, garantie un an. "
)


def _html(title: str, words: str, *, body_extra: str = "") -> str:
    """A page with a title and enough words to be compared with another."""
    return f"<html><head><title>{title}</title></head><body><p>{words * 4}</p>{body_extra}</body></html>"


def _view(title: str, words: str, *, status_code: int = 200, url: str = _HOME_URL) -> ShownPage:
    """What a reader was shown."""
    return ShownPage.of(ServedPage(status_code=status_code, url=url, html=_html(title, words)))


_HOME_PAGE: ShownPage = _view("Jardins Guillot, paysagiste à Rennes", _GARDEN_WORDS)


class TestPlantedWords:
    @pytest.mark.parametrize(
        "text",
        [
            "Die führenden Online Casinos ohne Verifizierung",
            "How to Play Casino Online",
            "il Viagra è disponibile in farmacia senza ricetta",
            "replica jimmy choo",
            "online essay writing services",
            "https://writemypaper24.example/",
            "Биткоин миксер | bitcoin mixer",
            "Pin Up Casino Türkiye",
            "melbet officiel : guide d’inscription pas à pas",
            "William Hill app Android: account verificatie, bonus",
        ],
    )
    def test_what_a_hack_plants_is_recognised_in_any_language(self, text: str) -> None:
        assert PlantedWords.sells_what_a_hack_plants(text)

    @pytest.mark.parametrize(
        "text",
        [
            "Nous sommes spécialisés dans l’entretien de véhicules",
            "Point relais : Casino Vival de Plouville",
            "Soirée de gala au Casino de la plage",
            "SCOP au capital variable de XXX EURO",
            "Ford Escort RS à vendre",
            "Fiat 600 (Replica)",
            "Restaurant à Pornic",
            "William Hill rejoint notre équipe",
            "toto",
        ],
    )
    def test_the_words_of_an_honest_business_are_left_alone(self, text: str) -> None:
        assert not PlantedWords.sells_what_a_hack_plants(text)

    @pytest.mark.parametrize(
        ("text", "is_beyond_doubt"),
        [
            ("Best Online Casinos of 2026", True),
            ("replica jimmy choo", True),
            ("Canlı bahis sitesi: güncel giriş adresi", True),
            ("Situs slot gacor dan togel terpercaya", True),
            ("Güncel Giriş: %150 + 200 Free Spin", True),
            ("En iyi bahis siteleri 2026: en güvenilir deneme bonusu veren siteler", True),
            ("Peut-on jouer au casino en ligne pour de l’argent ?", False),
            ("Tramadol : nouvelles règles de prescription", False),
            ("il Viagra è disponibile in farmacia senza ricetta", False),
        ],
    )
    def test_a_french_sentence_or_the_name_of_a_medicine_leaves_a_doubt(self, text: str, is_beyond_doubt: bool) -> None:
        assert PlantedWords.sells_what_a_hack_plants(text)
        assert PlantedWords.is_planted_beyond_doubt(text) is is_beyond_doubt

    def test_a_hidden_link_is_worth_a_look_for_whole_words_only(self) -> None:
        def link(href: str, label: str) -> OutsideLink:
            return OutsideLink(position=0, host=href.split("/")[2], href=href, label=label)

        assert PlantedWords.may_mark_a_hidden_link(link("https://paris.example/bet/monero", "this page"))
        assert PlantedWords.may_mark_a_hidden_link(link("https://ville.example/casino", "Casino de la plage"))
        assert PlantedWords.may_mark_a_hidden_link(link("https://neufcasinos.example/", "en savoir plus"))
        for honest_href, honest_label in (
            ("https://avis-clients.example/ecrire", "Écrire un avis"),
            ("https://alphabet-coiffure.example/", "Notre partenaire"),
            ("https://tourisme.example/pornic", "Office de tourisme de Pornic"),
            ("https://atelier.example/essayage", "Essayez nos services"),
            ("https://partage.example/?u=notre-specialiste", "Un spécialiste de la commercialisation"),
            ("https://bureau.example/", "Nous sommes ébahis"),
            ("https://www.geantcasino.fr/courses", "Géant Casino"),
        ):
            assert not PlantedWords.may_mark_a_hidden_link(link(honest_href, honest_label))


def _home(body_extra: str) -> ShownPage:
    """The business's home page with something more in its body."""
    return ShownPage.of(ServedPage(200, _HOME_URL, _html("Jardins Guillot", _GARDEN_WORDS, body_extra=body_extra)))


def _coded_script(script: str) -> str:
    """A script written the way hacks write theirs: its character codes backwards, in a text coded in Base64."""
    codes: str = ";".join(str(ord(character)) for character in reversed(script))
    expression: str = f"\"{codes}\".split(';').reverse().map(code=>String.fromCharCode(code)).join('')"
    return f'<script>eval(eval(atob("{base64.b64encode(expression.encode()).decode()}")))</script>'


class TestHiddenInTheHomePage:
    def test_links_pushed_off_the_screen_are_told_with_their_words_and_a_word_to_search(self) -> None:
        home_page = _home(
            '<div style="position:absolute;left:-9000px">'
            '<a href="https://montres.example/">replica rolex</a>'
            '<a href="https://montres.example/">replica rolex</a></div>'
        )

        sign = HackSignFacts.hidden_sign(home_page, _HOST)

        assert sign is not None
        assert (sign.kind, sign.is_sure) == (HackSignKind.HIDDEN_LINKS.value, True)
        assert sign.details == ["« replica rolex » → montres.example"]
        assert sign.search_word == "replica"
        assert len(HackSignFacts.hidden_content(home_page.html, _HOST).blocks) == 1

    def test_a_link_hidden_by_its_own_style_is_seen(self) -> None:
        home_page = _home('<a style="display:none" href="https://jeux.example/">best online casino bonus</a>')

        sign = HackSignFacts.hidden_sign(home_page, _HOST)

        assert sign is not None and sign.is_sure
        assert sign.details == ["« best online casino bonus » → jeux.example"]

    def test_links_a_coded_script_pushes_off_the_screen_are_planted_beyond_doubt(self) -> None:
        home_page = _home(
            '<div id="mot-12">Un mot de la semaine <a href="https://redaction.example/">nos conseils</a></div>'
            + _coded_script(
                ";bloc=document.querySelector('div#mot-12');"
                "bloc.style.cssText='position:absolute;top:-9000px;left:-9000px'"
            )
        )

        sign = HackSignFacts.hidden_sign(home_page, _HOST)

        assert sign is not None
        assert (sign.kind, sign.is_sure) == (HackSignKind.HIDDEN_LINKS.value, True)
        assert sign.details == ["« nos conseils » → redaction.example"]
        assert len(HackSignFacts.hidden_content(home_page.html, _HOST).blocks) == 1

    def test_a_script_anyone_can_read_or_a_coded_script_that_does_not_push_off_the_screen_is_no_sign(self) -> None:
        readable_script = _home(
            '<div id="bandeau"><a href="https://avis-clients.example/">Nos avis</a></div>'
            "<script>document.getElementById('bandeau').style.cssText='display:none'</script>"
        )
        coded_script_that_hides_nothing = _home(
            '<div id="bandeau"><a href="https://avis-clients.example/">Nos avis</a></div>'
            + _coded_script(";console.log(document.getElementById('bandeau').textContent)")
        )
        coded_script_that_closes_a_banner = _home(
            '<div id="bandeau"><a href="https://avis-clients.example/">Nos avis</a></div>'
            + _coded_script(";document.getElementById('bandeau').style.cssText='display:none'")
        )

        assert HackSignFacts.hidden_sign(readable_script, _HOST) is None
        assert HackSignFacts.hidden_sign(coded_script_that_hides_nothing, _HOST) is None
        assert HackSignFacts.hidden_sign(coded_script_that_closes_a_banner, _HOST) is None

    def test_a_hidden_text_or_a_link_an_honest_business_could_hide_is_left_to_the_judge(self) -> None:
        hidden_text = _home('<div style="display:none">Meilleur casino en ligne, machines à sous en ligne</div>')
        link_to_the_town_s_casino = _home(
            '<div style="display:none"><a href="https://ville.example/casino">Casino de la plage</a></div>'
        )

        text_sign = HackSignFacts.hidden_sign(hidden_text, _HOST)
        link_sign = HackSignFacts.hidden_sign(link_to_the_town_s_casino, _HOST)

        assert text_sign is not None and link_sign is not None
        assert (text_sign.kind, text_sign.is_sure) == (HackSignKind.HIDDEN_TEXT.value, False)
        assert text_sign.details == ["« Meilleur casino en ligne, machines à sous en ligne »"]
        assert (text_sign.search_word, text_sign.compared_with) == (None, "Jardins Guillot")
        assert (link_sign.kind, link_sign.is_sure) == (HackSignKind.HIDDEN_LINKS.value, False)

    def test_what_an_honest_page_hides_is_no_sign(self) -> None:
        home_page = _home(
            '<div style="display:none"><a href="https://avis-clients.example/ecrire">Écrire un avis</a>'
            '<a href="https://www.jardins-guillot.example/ru/">Русский</a>'
            '<a href="https://tourisme.example/pornic">Office de tourisme de Pornic</a>'
            "English Deutsch Español Ελληνικά</div>"
            '<div style="display:none">Point relais : Casino Vival de Plouville</div>'
        )

        assert HackSignFacts.hidden_sign(home_page, _HOST) is None

    def test_a_tag_that_closes_itself_hides_nothing_after_it(self) -> None:
        html = _html(
            "Jardins Guillot",
            _GARDEN_WORDS,
            body_extra='<svg><rect style="opacity:0"/></svg><a href="https://jeux.example/">best online casino bonus</a>',
        )

        assert HomePageFacts.hidden_blocks(html) == []
        assert HackSignFacts.hidden_sign(ShownPage.of(ServedPage(200, _HOME_URL, html)), _HOST) is None

    def test_a_mining_script_is_a_sign_and_a_page_that_writes_about_one_is_not(self) -> None:
        mining_html = (
            '<script src="https://mineur.example/karma/karma.js"></script><script>EverythingIsLife("x")</script>'
        )

        mining_sign = HackSignFacts.mining_sign(mining_html)

        assert mining_sign is not None and mining_sign.details == ["mineur.example"]
        assert HackSignFacts.mining_sign(_HOME_PAGE.html) is None
        assert HackSignFacts.mining_sign("<p>Un script comme coinhive.min.js mine à l’insu du visiteur.</p>") is None

    def test_a_hacker_s_signature_is_sure_in_the_title_and_left_to_the_judge_in_the_text(self) -> None:
        in_the_text = _view("Jardins Guillot", _GARDEN_WORDS + " Hacked by Nuitnoire ")
        in_the_title = _view("Hacked by Nuitnoire", _GARDEN_WORDS)

        text_sign = HackSignFacts.signature_sign(in_the_text)
        title_sign = HackSignFacts.signature_sign(in_the_title)

        assert text_sign is not None and title_sign is not None
        assert (text_sign.details, text_sign.search_word) == (["« Hacked by Nuitnoire »"], "Hacked by Nuitnoire")
        assert (text_sign.is_sure, title_sign.is_sure) == (False, True)
        assert HackSignFacts.signature_sign(_view("Blog", _GARDEN_WORDS + " site hacked by malware ")) is None


class TestAnotherPageForGoogle:
    def test_a_page_in_another_alphabet_served_to_the_robot_alone_is_sure(self) -> None:
        sign = HackSignFacts.other_page_sign(_HOME_PAGE, _view("腕時計 特別価格", _JAPANESE_SHOP_WORDS))

        assert sign is not None
        assert (sign.kind, sign.is_sure, sign.details) == (
            HackSignKind.OTHER_PAGE_FOR_GOOGLE.value,
            True,
            ["腕時計 特別価格"],
        )

    def test_an_unrecognised_other_page_stays_unsure_with_the_business_s_page_next_to_it(self) -> None:
        sign = HackSignFacts.other_page_sign(_HOME_PAGE, _view("Clavier pour ordinateur", _UNRELATED_FRENCH_SHOP_WORDS))

        assert sign is not None
        assert (sign.is_sure, sign.compared_with) == (False, "Jardins Guillot, paysagiste à Rennes")

    def test_the_same_page_a_refusal_or_too_few_words_are_no_sign(self) -> None:
        same_page = _view("Jardins Guillot | Paysagiste Rennes", _GARDEN_WORDS)
        refused = _view("Request Rejected", _UNRELATED_FRENCH_SHOP_WORDS, status_code=403)
        firewall_page = ShownPage.of(ServedPage(200, _HOME_URL, "<title>Just a moment…</title><p>Verification</p>"))
        home_drawn_by_a_script = ShownPage.of(ServedPage(200, _HOME_URL, "<title>Jardins Guillot</title><div></div>"))
        unrecognised = _view("Clavier pour ordinateur", _UNRELATED_FRENCH_SHOP_WORDS)

        assert HackSignFacts.other_page_sign(_HOME_PAGE, same_page) is None
        assert HackSignFacts.other_page_sign(_HOME_PAGE, refused) is None
        assert HackSignFacts.other_page_sign(_HOME_PAGE, firewall_page) is None
        assert HackSignFacts.other_page_sign(home_drawn_by_a_script, unrecognised) is None

    def test_a_visitor_who_was_not_shown_the_site_proves_nothing_against_the_robot_s_page(self) -> None:
        cut_in_a_script = ShownPage.of(
            ServedPage(200, _HOME_URL, f"<html><head><script>var words = '{_GARDEN_WORDS * 40}';")
        )
        refused_by_a_firewall = ShownPage.of(
            ServedPage(200, _HOME_URL, f"<p>Your request has been blocked. {'Contact the site owner. ' * 40}</p>")
        )
        own_page = _view("Jardins Guillot, paysagiste", _UNRELATED_FRENCH_SHOP_WORDS)
        gambling_page = _view("Situs Slot Gacor Terpercaya", _INDONESIAN_GAMBLING_WORDS)

        assert cut_in_a_script.text.strip() == ""
        for home_page in (cut_in_a_script, refused_by_a_firewall):
            assert HackSignFacts.other_page_sign(home_page, own_page) is None
            planted = HackSignFacts.other_page_sign(home_page, gambling_page)
            assert planted is not None and planted.is_sure

    def test_a_planted_page_is_sure_even_when_the_visitor_s_page_shows_few_words(self) -> None:
        home_with_few_words = ShownPage.of(ServedPage(200, _HOME_URL, "<title>Jardins Guillot</title><p>Bienvenue</p>"))
        gambling_page = _view("Situs Slot Gacor Terpercaya", _INDONESIAN_GAMBLING_WORDS)

        sign = HackSignFacts.other_page_sign(home_with_few_words, gambling_page)

        assert sign is not None and sign.is_sure


class TestPageThatDoesNotExist:
    _MISSING_FOR_THE_VISITOR: ShownPage = _view("Page introuvable - Jardins Guillot", _GARDEN_WORDS, status_code=404)

    def test_a_page_served_to_the_robot_and_missing_for_the_visitor_is_sure(self) -> None:
        shown_to_google = _view("Clavier pour ordinateur", _UNRELATED_FRENCH_SHOP_WORDS)

        sign = HackSignFacts.ghost_page_sign(_HOME_PAGE, shown_to_google, self._MISSING_FOR_THE_VISITOR)

        assert sign is not None
        assert (sign.kind, sign.is_sure) == (HackSignKind.GHOST_PAGE_FOR_GOOGLE.value, True)

    def test_a_planted_page_served_to_everyone_is_sure_too(self) -> None:
        gambling_page = _view("Ramalan Angka Togel Toto", _INDONESIAN_GAMBLING_WORDS)

        sign = HackSignFacts.ghost_page_sign(_HOME_PAGE, gambling_page, gambling_page)

        assert sign is not None and sign.is_sure

    def test_the_site_s_own_page_for_a_missing_address_is_no_sign(self) -> None:
        own_missing_page = _view("Page introuvable - Jardins Guillot", _GARDEN_WORDS)
        robot_told_it_is_missing = _view("Page introuvable", _GARDEN_WORDS, status_code=404)

        assert HackSignFacts.ghost_page_sign(_HOME_PAGE, own_missing_page, own_missing_page) is None
        assert HackSignFacts.ghost_page_sign(_HOME_PAGE, _HOME_PAGE, self._MISSING_FOR_THE_VISITOR) is None
        assert HackSignFacts.ghost_page_sign(_HOME_PAGE, robot_told_it_is_missing, robot_told_it_is_missing) is None
        assert HackSignFacts.ghost_page_sign(_HOME_PAGE, own_missing_page, None) is None

    def test_a_site_whose_firewall_refuses_the_visitor_may_serve_the_robot_its_own_page(self) -> None:
        challenge = ShownPage.of(
            ServedPage(200, _HOME_URL, "<p>This site requires Javascript to work, please enable it.</p>")
        )
        own_page = _view("Vivez la vie de jardin - Jardins Guillot", _UNRELATED_FRENCH_SHOP_WORDS)
        gambling_page = _view("Ramalan Angka Togel Toto", _INDONESIAN_GAMBLING_WORDS)

        assert HackSignFacts.ghost_page_sign(challenge, own_page, challenge) is None
        planted = HackSignFacts.ghost_page_sign(challenge, gambling_page, challenge)
        assert planted is not None and planted.is_sure

    def test_a_page_missing_for_the_visitor_stays_a_sign_whatever_the_home_page_names_at_its_foot(self) -> None:
        home_naming_a_captcha = ShownPage.of(
            ServedPage(
                200, _HOME_URL, f"<title>Jardins Guillot</title><p>{_GARDEN_WORDS * 3} Site protégé par reCAPTCHA.</p>"
            )
        )
        missing = ShownPage.of(ServedPage(404, _HOME_URL, "<title>Page introuvable</title>"))
        unrecognised = _view(
            "Apotheke Sonnenhof", "Unsere Apotheke berät Sie gern zu allen Fragen der Gesundheit. " * 12
        )

        assert not home_naming_a_captcha.refuses_a_visitor
        sign = HackSignFacts.ghost_page_sign(home_naming_a_captcha, unrecognised, missing)
        assert sign is not None and sign.is_sure
        doubt = HackSignFacts.other_page_sign(home_naming_a_captcha, unrecognised)
        assert doubt is not None and not doubt.is_sure


class TestSentElsewhereFromGoogle:
    def test_a_phone_landing_on_a_shop_for_another_country_is_sure(self) -> None:
        shop = _view(
            "Sneakers - $47.00 : Limited-Time Offers",
            "Free shipping on all orders. Add to cart. ",
            url="https://chaussures.example/produit",
        )

        sign = HackSignFacts.sent_elsewhere_sign(_HOME_PAGE, shop, _HOST)

        assert sign is not None
        assert (sign.kind, sign.is_sure, sign.details[0]) == (
            HackSignKind.SENT_ELSEWHERE_FROM_GOOGLE.value,
            True,
            "chaussures.example",
        )

    def test_a_phone_sent_to_an_unrecognised_site_stays_unsure(self) -> None:
        ordering_service = _view("Commander en ligne", _GARDEN_WORDS, url="https://commande.plateforme.example/guillot")

        sign = HackSignFacts.sent_elsewhere_sign(_HOME_PAGE, ordering_service, _HOST)

        assert sign is not None and not sign.is_sure

    def test_a_phone_that_stays_with_the_business_is_no_sign(self) -> None:
        mobile_version = _view("Jardins Guillot", _GARDEN_WORDS, url=f"https://m.{_DOMAIN}/")
        same_name_elsewhere = _view("Jardins Guillot", _GARDEN_WORDS, url="https://www.jardins-guillot.example/")

        assert HackSignFacts.sent_elsewhere_sign(_HOME_PAGE, mobile_version, _HOST) is None
        assert HackSignFacts.sent_elsewhere_sign(_HOME_PAGE, same_name_elsewhere, _HOST) is None

    def test_a_nearly_empty_page_tells_where_it_sends_its_reader(self) -> None:
        sending_page = ShownPage.of(
            ServedPage(
                200, _HOME_URL, '<meta http-equiv="refresh" content="0; url=https://ailleurs.example/x&amp;y=1" />'
            )
        )

        assert HackSignFacts.address_a_page_sends_to(sending_page) == "https://ailleurs.example/x&y=1"
        assert HackSignFacts.address_a_page_sends_to(_HOME_PAGE) is None


class TestPublicFiles:
    def test_three_numbered_site_maps_in_the_robots_file_are_the_mark_of_a_hack(self) -> None:
        planted = "\n".join(f"Sitemap: https://{_HOST}/?sitemap{number}.xml" for number in (657, 278, 407))
        one_only = f"User-agent: *\nSitemap: https://{_HOST}/?sitemap1.xml"
        honest = "\n".join(f"Sitemap: https://{_HOST}/sitemap-{name}.xml" for name in ("pages", "posts", "home"))

        sign = HackSignFacts.spam_sitemaps_sign(f"User-agent: *\nDisallow:\n{planted}")

        assert sign is not None
        assert sign.details == [
            "3 plans de site",
            f"https://{_HOST}/?sitemap657.xml",
            f"https://{_HOST}/?sitemap278.xml",
            f"https://{_HOST}/?sitemap407.xml",
        ]
        assert HackSignFacts.spam_sitemaps_sign(one_only) is None
        assert HackSignFacts.spam_sitemaps_sign(honest) is None

    @staticmethod
    def _feed(*titles: str, published_at: list[datetime] | None = None) -> str:
        items = "".join(
            f"<item><title><![CDATA[{title}]]></title><link>https://{_HOST}/article-{number}/</link>"
            + (
                f"<pubDate>{format_datetime(published_at[number - 1].replace(tzinfo=UTC))}</pubDate>"
                if published_at
                else ""
            )
            + "</item>"
            for number, title in enumerate(titles, start=1)
        )
        return f'<?xml version="1.0"?><rss><channel><title>Jardins Guillot</title>{items}</channel></rss>'

    def test_a_post_that_sells_what_hacks_plant_is_told_with_its_address(self) -> None:
        sign = HackSignFacts.spam_posts_sign(
            self._feed("Quel gazon choisir ?", "Best Online Casinos of 2026"), _HOME_PAGE, _READ_AT
        )

        assert sign is not None
        assert (sign.kind, sign.is_sure) == (HackSignKind.SPAM_POSTS.value, True)
        assert sign.details == [f"« Best Online Casinos of 2026 » → https://{_HOST}/article-2/"]

    def test_posts_an_honest_business_could_have_written_are_left_to_the_judge(self) -> None:
        in_another_alphabet = HackSignFacts.spam_posts_sign(
            self._feed("한국 미국 시차를 넘나드는 일정표"), _HOME_PAGE, _READ_AT
        )
        in_french = HackSignFacts.spam_posts_sign(
            self._feed("Les dangers du casino en ligne pour les jeunes"), _HOME_PAGE, _READ_AT
        )
        about_a_medicine = HackSignFacts.spam_posts_sign(
            self._feed("Tramadol : nouvelles règles"), _HOME_PAGE, _READ_AT
        )

        for sign in (in_another_alphabet, in_french, about_a_medicine):
            assert sign is not None
            assert (sign.is_sure, sign.compared_with) == (False, "Jardins Guillot, paysagiste à Rennes")

    def test_honest_posts_and_a_feed_without_its_closing_tags_are_no_sign(self) -> None:
        unclosed_feed = "<rss>" + "<item><title>Notre jardin</title>" * 200

        assert (
            HackSignFacts.spam_posts_sign(
                self._feed("Quel gazon choisir ?", "Soirée au Casino de la plage"), _HOME_PAGE, _READ_AT
            )
            is None
        )
        assert HackSignFacts.spam_posts_sign(unclosed_feed, _HOME_PAGE, _READ_AT) is None

    def test_a_burst_of_posts_is_left_to_the_judge(self) -> None:
        titles: list[str] = [f"Designer Shoulder Bag Heritage Edit {number}" for number in range(1, 11)]
        three_a_day: list[datetime] = [_READ_AT - timedelta(hours=8 * number) for number in range(1, 11)]
        one_a_week: list[datetime] = [_READ_AT - timedelta(weeks=number) for number in range(1, 11)]
        a_year_ago: list[datetime] = [moment - timedelta(days=365) for moment in three_a_day]

        sign = HackSignFacts.spam_posts_sign(self._feed(*titles, published_at=three_a_day), _HOME_PAGE, _READ_AT)

        assert sign is not None
        assert (sign.is_sure, sign.compared_with, len(sign.details)) == (
            False,
            "Jardins Guillot, paysagiste à Rennes",
            5,
        )
        assert sign.details[0] == f"« Designer Shoulder Bag Heritage Edit 1 » → https://{_HOST}/article-1/"
        for honest_rhythm in (one_a_week, a_year_ago, None):
            assert (
                HackSignFacts.spam_posts_sign(self._feed(*titles, published_at=honest_rhythm), _HOME_PAGE, _READ_AT)
                is None
            )

    def test_a_burst_is_seen_under_the_posts_written_since(self) -> None:
        titles: list[str] = [f"Designer Shoulder Bag Heritage Edit {number}" for number in range(1, 11)]
        two_posts_then_a_burst: list[datetime] = [
            _READ_AT - timedelta(days=1),
            _READ_AT - timedelta(days=2),
            *(_READ_AT - timedelta(days=21, hours=number) for number in range(8)),
        ]

        sign = HackSignFacts.spam_posts_sign(
            self._feed(*titles, published_at=two_posts_then_a_burst), _HOME_PAGE, _READ_AT
        )

        assert sign is not None and not sign.is_sure
        assert sign.details[0] == f"« Designer Shoulder Bag Heritage Edit 3 » → https://{_HOST}/article-3/"

    def test_a_post_dated_outside_any_calendar_is_still_read(self) -> None:
        feed = (
            f"<rss><channel><item><title>Best Online Casinos of 2026</title><link>https://{_HOST}/a/</link>"
            "<pubDate>Fri, 31 Dec 9999 23:59:59 -0100</pubDate></item></channel></rss>"
        )

        sign = HackSignFacts.spam_posts_sign(feed, _HOME_PAGE, _READ_AT)

        assert sign is not None and sign.is_sure


class SiteServedFromMemory(SiteReader):
    """A reader that serves the pages a test wrote to each of the site's readers, and notes each page asked for."""

    def __init__(
        self,
        reading: SiteReading,
        pages: dict[tuple[str, str], ServedPage],
        missing_pages: dict[str, ServedPage] | None = None,
    ) -> None:
        """
        Args:
            reading: What a read of the site gives.
            pages: The pages, by reader (« visitor », « google », « phone ») and address.
            missing_pages: What each reader is served at an address the site does not have.
        """
        super().__init__()
        self._reading: SiteReading = reading
        self._pages: dict[tuple[str, str], ServedPage] = pages
        self._missing_pages: dict[str, ServedPage] = missing_pages or {}
        self.asked_pages: list[tuple[str, str]] = []

    async def read(self, website: str) -> SiteReading:
        return self._reading

    async def read_page_as(self, url: str, identity_headers: dict[str, str]) -> ServedPage | None:
        user_agent: str = identity_headers.get("User-Agent", "")
        reader_name: str = (
            "google" if "Googlebot" in user_agent else "phone" if "Referer" in identity_headers else "visitor"
        )
        self.asked_pages.append((reader_name, url))
        return self._pages.get((reader_name, url)) or self._missing_pages.get(reader_name)


class SiteReadFromAList(SiteReader):
    """A reader that gives, read after read, the readings a test wrote."""

    def __init__(self, readings: list[SiteReading]) -> None:
        super().__init__()
        self._readings: list[SiteReading] = list(readings)

    async def read(self, website: str) -> SiteReading:
        return self._readings.pop(0)


class JudgeWithOneAnswer(HackJudge):
    """A judge that answers every unsure sign the same way, and every hacked home page the same way."""

    def __init__(self, answer: bool | None, *, articles_answer: bool | None = None) -> None:
        self._answer: bool | None = answer
        self._articles_answer: bool | None = articles_answer
        self.home_pages_asked: list[str] = []

    async def is_foreign_to_the_business(self, sign: HackSign) -> bool | None:
        return self._answer

    async def is_a_site_of_articles(self, title: str, text: str, business: ExpectedBusiness) -> bool | None:
        self.home_pages_asked.append(title)
        return self._articles_answer


_NOT_FOUND: ServedPage = ServedPage(404, _HOME_URL, _html("Page introuvable - Jardins Guillot", _GARDEN_WORDS))
_CASINO_FEED: ServedPage = ServedPage(
    200, f"{_HOME_URL}feed/", f"<rss><item><title>Best Online Casinos</title><link>{_HOME_URL}c/</link></item></rss>"
)
_GUILLOT: ExpectedBusiness = ExpectedBusiness.of("Jardins Guillot", "paysagiste", "Vitré")
_HOME_SERVED: ServedPage = ServedPage(200, _HOME_URL, _HOME_PAGE.html)


def _signs_read(
    pages: dict[tuple[str, str], ServedPage],
    *,
    missing_pages: dict[str, ServedPage] | None = None,
    judge_answer: bool | None = None,
    host: str = _HOST,
    **facts: object,
) -> tuple[SiteReading, SiteServedFromMemory]:
    """Read the hack signs of a site whose readers are served the given pages."""
    reading = reading_of(host, home_html=_HOME_PAGE.html, home_url=_HOME_URL, **facts)
    reader = SiteServedFromMemory(
        reading,
        {("google", _HOME_URL): _HOME_SERVED, ("phone", _HOME_URL): _HOME_SERVED, **pages},
        missing_pages or {"google": _NOT_FOUND, "visitor": _NOT_FOUND},
    )
    asyncio.run(HackSignReader(reader, JudgeWithOneAnswer(judge_answer)).read_into(reading))
    return reading, reader


class TestReadingASite:
    def test_an_honest_site_costs_six_requests_and_shows_no_sign(self) -> None:
        reading, reader = _signs_read({})

        assert reading.hack_signs == []
        assert (reading.home_html, reading.home_url) == ("", "")
        assert [name for name, _ in reader.asked_pages] == ["google", "phone", "google", "visitor", "visitor"]

    def test_a_hack_that_one_reading_missed_is_looked_for_a_second_time(self) -> None:
        hacked = reading_of(_HOST, hack_signs=[HackSign(kind=HackSignKind.SPAM_SITEMAPS.value)])

        found_again = asyncio.run(
            HackSignReader.read_site_again(
                SiteReadFromAList([reading_of(_HOST), hacked]), _HOME_URL, was_found_hacked=True
            )
        )
        never_found_hacked = asyncio.run(
            HackSignReader.read_site_again(
                SiteReadFromAList([reading_of(_HOST), hacked]), _HOME_URL, was_found_hacked=False
            )
        )
        still_hacked = asyncio.run(
            HackSignReader.read_site_again(SiteReadFromAList([hacked]), _HOME_URL, was_found_hacked=True)
        )

        assert found_again is hacked and still_hacked is hacked
        assert not never_found_hacked.shows_a_hack

    def test_a_second_reading_that_holds_less_of_a_hack_than_the_first_does_not_replace_it(self) -> None:
        in_doubt = reading_of(
            _HOST, hack_signs=[HackSign(kind=HackSignKind.OTHER_PAGE_FOR_GOOGLE.value, is_sure=False)]
        )
        clean = reading_of(_HOST)

        kept_over_a_clean_reading = asyncio.run(
            HackSignReader.read_site_again(
                SiteReadFromAList([in_doubt, reading_of(_HOST)]), _HOME_URL, was_found_hacked=True
            )
        )
        kept_over_a_silent_site = asyncio.run(
            HackSignReader.read_site_again(
                SiteReadFromAList([clean, reading_of(_HOST, status_code=503)]), _HOME_URL, was_found_hacked=True
            )
        )

        assert kept_over_a_clean_reading is in_doubt
        assert kept_over_a_silent_site is clean

    def test_a_hacked_site_found_to_be_someone_else_s_is_not_read_a_second_time(self) -> None:
        taken_over = reading_of(_HOST, is_articles_page_with_planted_content=True)

        kept = asyncio.run(
            HackSignReader.read_site_again(
                SiteReadFromAList([taken_over, reading_of(_HOST)]), _HOME_URL, was_found_hacked=True
            )
        )

        assert kept is taken_over

    def test_a_site_that_serves_a_shop_to_google_is_read_as_hacked(self) -> None:
        japanese_shop = ServedPage(200, _HOME_URL, _html("腕時計 特別価格", _JAPANESE_SHOP_WORDS))

        reading, _ = _signs_read(
            {("google", _HOME_URL): japanese_shop}, missing_pages={"google": japanese_shop, "visitor": _NOT_FOUND}
        )

        assert [sign.kind for sign in reading.hack_signs] == [
            HackSignKind.OTHER_PAGE_FOR_GOOGLE.value,
            HackSignKind.GHOST_PAGE_FOR_GOOGLE.value,
        ]
        assert all(sign.is_sure for sign in reading.hack_signs)

    def test_the_public_files_of_the_site_are_read(self) -> None:
        robots_file = ServedPage(
            200,
            f"{_HOME_URL}robots.txt",
            "\n".join(f"Sitemap: {_HOME_URL}?sitemap{number}.xml" for number in (1, 2, 3)),
        )
        feed = ServedPage(
            200,
            f"{_HOME_URL}feed/",
            f"<rss><item><title>Best Online Casinos</title><link>{_HOME_URL}casinos/</link></item></rss>",
        )

        reading, _ = _signs_read(
            {("visitor", f"{_HOME_URL}robots.txt"): robots_file, ("visitor", f"{_HOME_URL}feed/"): feed}
        )

        assert [sign.kind for sign in reading.hack_signs] == [
            HackSignKind.SPAM_SITEMAPS.value,
            HackSignKind.SPAM_POSTS.value,
        ]

    @pytest.mark.parametrize(
        ("judge_answer", "expected"),
        [(True, [True]), (False, []), (None, [False])],
        ids=["foreign to the business", "the business's own", "no answer"],
    )
    def test_an_unsure_sign_is_made_sure_dropped_or_kept_unsure_by_the_judge(
        self, judge_answer: bool | None, expected: list[bool]
    ) -> None:
        unrecognised = ServedPage(200, _HOME_URL, _html("Clavier pour ordinateur", _UNRELATED_FRENCH_SHOP_WORDS))

        reading, _ = _signs_read({("google", _HOME_URL): unrecognised}, judge_answer=judge_answer)

        assert [sign.is_sure for sign in reading.hack_signs] == expected

    @pytest.mark.parametrize(
        ("is_sure", "judge_answer", "expected"),
        [(True, False, True), (False, True, True), (False, False, False), (False, None, False)],
        ids=["sure", "found foreign by the judge", "the business's own", "no answer"],
    )
    def test_a_sign_read_again_for_its_proof_counts_as_the_reading_counts_it(
        self, is_sure: bool, judge_answer: bool | None, expected: bool
    ) -> None:
        sign = HackSign(
            kind=HackSignKind.OTHER_PAGE_FOR_GOOGLE.value,
            details=["Clavier pour ordinateur"],
            is_sure=is_sure,
            compared_with="Jardins Guillot",
        )
        sign_reader = HackSignReader(SiteServedFromMemory(reading_of(_HOST), {}), JudgeWithOneAnswer(judge_answer))

        assert asyncio.run(sign_reader.proves_a_hack(sign)) is expected

    @pytest.mark.parametrize(
        ("pages", "facts"),
        [({("visitor", f"{_HOME_URL}feed/"): _CASINO_FEED}, {}), ({}, {"has_hidden_gambling_link": True})],
        ids=["a sign of a hack", "a hidden gambling link"],
    )
    def test_a_home_page_that_is_not_french_and_shows_planted_content_is_someone_else_s_site(
        self, pages: dict[tuple[str, str], ServedPage], facts: dict[str, object]
    ) -> None:
        english_blog = _html("My food blog", "Welcome to my blog about street food and travel around the world. " * 3)
        reading = reading_of(_HOST, home_html=english_blog, home_url=_HOME_URL, **facts)
        reader = SiteServedFromMemory(reading, pages, {"visitor": _NOT_FOUND})

        judge = JudgeWithOneAnswer(None, articles_answer=True)

        asyncio.run(HackSignReader(reader, judge, _GUILLOT).read_into(reading))

        assert reading.hack_signs == []
        assert reading.address_doubt == AddressDoubt.FOREIGN_PAGE_WITH_PLANTED_CONTENT
        assert judge.home_pages_asked == []

    @pytest.mark.parametrize(
        ("pages", "facts"),
        [({("visitor", f"{_HOME_URL}feed/"): _CASINO_FEED}, {}), ({}, {"has_hidden_gambling_link": True})],
        ids=["a sign of a hack", "a hidden gambling link"],
    )
    def test_a_hacked_home_page_of_articles_is_someone_else_s_site(
        self, pages: dict[tuple[str, str], ServedPage], facts: dict[str, object]
    ) -> None:
        magazine = _html("Le carnet gourmand", _MAGAZINE_WORDS)
        reading = reading_of(_HOST, home_html=magazine, home_url=_HOME_URL, shows_phone=False, **facts)
        judge = JudgeWithOneAnswer(None, articles_answer=True)
        reader = SiteServedFromMemory(reading, pages, {"visitor": _NOT_FOUND})

        asyncio.run(HackSignReader(reader, judge, _GUILLOT).read_into(reading))

        assert reading.hack_signs == []
        assert reading.address_doubt == AddressDoubt.ARTICLES_PAGE_WITH_PLANTED_CONTENT
        assert judge.home_pages_asked == ["Le carnet gourmand"]

    @pytest.mark.parametrize(
        ("words", "shows_phone", "business", "articles_answer", "is_judge_asked"),
        [
            (_MAGAZINE_WORDS, True, _GUILLOT, True, False),
            (_MAGAZINE_WORDS + "Notre rédaction : 35500 VITRE. ", False, _GUILLOT, True, False),
            (_MAGAZINE_WORDS, False, None, True, False),
            (_MAGAZINE_WORDS, False, _GUILLOT, False, True),
        ],
        ids=[
            "a phone on the page",
            "the town on the page",
            "an unknown business",
            "the page of a business",
        ],
    )
    def test_a_hacked_home_page_that_may_present_the_business_keeps_its_hack(
        self,
        words: str,
        shows_phone: bool,
        business: ExpectedBusiness | None,
        articles_answer: bool | None,
        is_judge_asked: bool,
    ) -> None:
        home_page = _html("Le carnet gourmand", words)
        reading = reading_of(_HOST, home_html=home_page, home_url=_HOME_URL, shows_phone=shows_phone)
        judge = JudgeWithOneAnswer(None, articles_answer=articles_answer)
        reader = SiteServedFromMemory(
            reading, {("visitor", f"{_HOME_URL}feed/"): _CASINO_FEED}, {"visitor": _NOT_FOUND}
        )

        asyncio.run(HackSignReader(reader, judge, business).read_into(reading))

        assert [sign.kind for sign in reading.hack_signs] == [HackSignKind.SPAM_POSTS.value]
        assert reading.address_doubt is None
        assert bool(judge.home_pages_asked) is is_judge_asked

    def test_a_hacked_home_page_the_judge_cannot_tell_from_a_site_of_articles_keeps_its_hack_unsure(self) -> None:
        magazine = _html("Le carnet gourmand", _MAGAZINE_WORDS)
        reading = reading_of(_HOST, home_html=magazine, home_url=_HOME_URL, shows_phone=False)
        reader = SiteServedFromMemory(
            reading, {("visitor", f"{_HOME_URL}feed/"): _CASINO_FEED}, {"visitor": _NOT_FOUND}
        )

        asyncio.run(HackSignReader(reader, JudgeWithOneAnswer(None, articles_answer=None), _GUILLOT).read_into(reading))

        assert [(sign.kind, sign.is_sure) for sign in reading.hack_signs] == [(HackSignKind.SPAM_POSTS.value, False)]
        assert not reading.shows_a_hack
        assert reading.address_doubt is None

    def test_the_judge_is_not_asked_of_a_home_page_where_nothing_planted_shows(self) -> None:
        magazine = _html("Le carnet gourmand", _MAGAZINE_WORDS)
        reading = reading_of(_HOST, home_html=magazine, home_url=_HOME_URL, shows_phone=False)
        judge = JudgeWithOneAnswer(None, articles_answer=True)
        reader = SiteServedFromMemory(reading, {}, {"visitor": _NOT_FOUND})

        asyncio.run(HackSignReader(reader, judge, _GUILLOT).read_into(reading))

        assert reading.address_doubt is None
        assert judge.home_pages_asked == []

    def test_a_gambling_business_a_doubtful_address_and_an_unread_site_are_not_read_further(self) -> None:
        casino_reading, casino_reader = _signs_read({}, host="casino-de-la-plage.test")
        doubtful_reading, doubtful_reader = _signs_read({}, has_gambling_title=True)
        unread_reading, unread_reader = _signs_read({}, status_code=403)

        assert casino_reader.asked_pages == doubtful_reader.asked_pages == unread_reader.asked_pages == []
        assert casino_reading.hack_signs == doubtful_reading.hack_signs == unread_reading.hack_signs == []

    def test_a_site_that_misbehaves_keeps_the_signs_already_read(self) -> None:
        class BrokenReader(SiteServedFromMemory):
            async def read_page_as(self, url: str, identity_headers: dict[str, str]) -> ServedPage | None:
                raise RuntimeError("page illisible")

        hidden_link = (
            '<div style="position:absolute;left:-9000px"><a href="https://montres.example/">replica rolex</a></div>'
        )
        reading = reading_of(
            _HOST, home_html=_html("Jardins Guillot", _GARDEN_WORDS, body_extra=hidden_link), home_url=_HOME_URL
        )

        asyncio.run(HackSignReader(BrokenReader(reading, {}), JudgeWithOneAnswer(None)).read_into(reading))

        assert [sign.kind for sign in reading.hack_signs] == [HackSignKind.HIDDEN_LINKS.value]

    def test_a_page_is_asked_under_the_reader_s_identity(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen_user_agents: list[str] = []

        def new_client(_self: SiteReader, *, verify: bool) -> httpx.AsyncClient:
            def answer(request: httpx.Request) -> httpx.Response:
                seen_user_agents.append(request.headers["user-agent"])
                return httpx.Response(404, html="<title>Introuvable</title>")

            return httpx.AsyncClient(transport=httpx.MockTransport(answer), headers=SiteReader.REQUEST_HEADERS)

        monkeypatch.setattr(SiteReader, "_new_client", new_client)

        async def read() -> ServedPage | None:
            async with SiteReader() as reader:
                return await reader.read_page_as(_HOME_URL, HackSignReader.GOOGLE_ROBOT_HEADERS)

        page = asyncio.run(read())

        assert page is not None and page.status_code == 404
        assert "Googlebot" in seen_user_agents[0]


def _hack_point(*signs: HackSign) -> SitePoint:
    """The hack point of a site whose reading holds the given signs."""
    reader = SitePointReader(today=reading_of().read_at.date(), wordpress_branch=(7, 1), listing_phone=None)
    return next(point for point in reader.points_of(reading_of(hack_signs=list(signs))) if point.key == PointKey.HACKED)


class TestWhatIsToldOfASign:
    def test_the_hack_point_leads_with_the_most_telling_sure_sign(self) -> None:
        point = _hack_point(
            HackSign(kind=HackSignKind.SPAM_POSTS.value, details=["« Casinos » → https://jardins-guillot.test/c/"]),
            HackSign(kind=HackSignKind.GHOST_PAGE_FOR_GOOGLE.value, details=["Montres de luxe"]),
        )

        assert (point.state, point.kind) == (PointState.FIX, IssueKind.HACK)
        assert point.sentence == "Des pages cachées montrées à Google"
        assert (point.data["sign"], point.data["other_signs"]) == ("ghost_page_for_google", ["spam_posts"])

    def test_an_unsure_sign_is_never_told(self) -> None:
        point = _hack_point(HackSign(kind=HackSignKind.OTHER_PAGE_FOR_GOOGLE.value, details=["Clavier"], is_sure=False))

        assert point.state == PointState.OK
        assert StoredHackPoint.sign_sentence_of([point.to_json()]) is None

    @pytest.mark.parametrize("kind", list(HackSignKind))
    def test_every_sign_has_its_words_for_the_owner(self, kind: HackSignKind) -> None:
        point = _hack_point(
            HackSign(kind=kind.value, details=[f"« Casinos » → https://{_DOMAIN}/casinos/"], search_word="casino")
        )

        wording: LeadWording = LeadWordings.of(point, _DOMAIN)

        assert wording.subject and wording.seen_lead and wording.proof_steps and wording.proof_sentence
        assert wording.offer_label.startswith("Je retire")
        assert StoredHackPoint.sign_sentence_of([point.to_json()]) == point.sentence

    def test_the_owner_checks_a_page_shown_to_google_in_google_and_a_post_at_its_address(self) -> None:
        google_wording = LeadWordings.of(
            _hack_point(HackSign(kind=HackSignKind.OTHER_PAGE_FOR_GOOGLE.value, details=["Montres de luxe"])), _DOMAIN
        )
        post_wording = LeadWordings.of(
            _hack_point(HackSign(kind=HackSignKind.SPAM_POSTS.value, details=[f"« Casinos » → https://{_DOMAIN}/c/"])),
            _DOMAIN,
        )

        assert f"« site:{_DOMAIN} »" in google_wording.proof_sentence
        assert "« Montres de luxe »" in google_wording.seen_lead
        assert f"https://{_DOMAIN}/c/" in post_wording.proof_sentence
        assert "« Casinos »" in post_wording.seen_lead

    def test_the_proof_shows_what_was_seen_and_the_photograph_fits_the_sign(self) -> None:
        site = SimpleNamespace(host=_DOMAIN, reading=None)
        google_point = _hack_point(HackSign(kind=HackSignKind.GHOST_PAGE_FOR_GOOGLE.value, details=["Montres de luxe"]))
        hidden_point = _hack_point(
            HackSign(kind=HackSignKind.HIDDEN_LINKS.value, details=["« replica » → montres.example"])
        )
        posts_point = _hack_point(
            HackSign(kind=HackSignKind.SPAM_POSTS.value, details=["« Casinos » → https://x.test/c/"])
        )

        evidence = SiteEvidence.of(site, google_point)
        google_view = SiteEvidence.problem_view_of(google_point)
        hidden_view = SiteEvidence.problem_view_of(hidden_point)
        posts_view = SiteEvidence.problem_view_of(posts_point)
        robots_file_view = SiteEvidence.problem_view_of(
            _hack_point(HackSign(kind=HackSignKind.SPAM_SITEMAPS.value, details=["14 plans de site"]))
        )
        signature_view = SiteEvidence.problem_view_of(
            _hack_point(HackSign(kind=HackSignKind.SIGNED_BY_HACKER.value, details=["Hacked by"]))
        )

        assert (evidence[0].title, evidence[0].items) == (
            "Une page que le site ne montre qu’à Google",
            ["Montres de luxe"],
        )
        assert google_view is not None and google_view.data["view"] == SiteEvidence.GOOGLE_VIEW
        assert hidden_view is not None and hidden_view.label == SiteEvidence.HIDDEN_LINKS_VIEW_LABEL
        assert posts_view is not None and posts_view.data["view"] == SiteEvidence.SPAM_POSTS_VIEW
        assert robots_file_view is not None and robots_file_view.data["view"] == SiteEvidence.SPAM_SITEMAPS_VIEW
        assert signature_view is None


class TestSomeoneElseSSite:
    @pytest.mark.parametrize(
        ("title", "doubt"),
        [
            ("完美体育·完美官方网站", AddressDoubt.TITLE_IN_ANOTHER_ALPHABET),
            ("PLATFORM138: Tempat Bermain Resmi Paling Gampang Menang", AddressDoubt.TITLE_SELLS_GAMBLING),
            ("Jardins Guillot, paysagiste à Rennes", None),
            ("川味坊 Restaurant chinois à Rennes, plats à emporter", None),
        ],
    )
    def test_a_title_no_french_business_writes_puts_the_address_in_doubt(
        self, title: str, doubt: AddressDoubt | None
    ) -> None:
        reading = SiteReading(host=_HOST, read_at=reading_of().read_at, status_code=200)

        HomePageFacts.read_into(reading, _html(title, _GARDEN_WORDS), _HOME_URL)

        assert reading.address_doubt == doubt

    def test_a_page_that_leads_to_a_host_named_after_gambling_is_in_doubt(self) -> None:
        reading = reading_of(_HOST, host_on_another_domain="slot7-casino-fr.example")

        assert reading.address_doubt == AddressDoubt.LEADS_TO_GAMBLING_SITE

    def test_each_new_doubt_has_its_words(self) -> None:
        for facts in (
            {"has_title_in_another_alphabet": True},
            {"is_foreign_page_with_planted_content": True},
            {"is_articles_page_with_planted_content": True},
            {"host_on_another_domain": "annuaire-hotels.example", "leads_to_a_page_inside_another_domain": True},
        ):
            site = SimpleNamespace(reading=reading_of(_HOST, **facts).to_json())

            assert AddressDoubtWording.list_line_of(site) != "Adresse à vérifier à la main"
            assert "N’écrivez pas à l’entreprise" in (AddressDoubtWording.sheet_text_of(site) or "")

    def test_a_page_for_another_country_is_told_from_a_french_one_a_menu_and_a_short_page(self) -> None:
        menu = "Reine Calzone Margherita Savoyarde Chèvre Miel Bolognaise Royale Paysanne Orientale Campione " * 8

        assert HomePageFacts.is_written_for_another_country("Welcome to my blog about street food and travel. " * 12)
        assert HomePageFacts.is_written_for_another_country(_JAPANESE_SHOP_WORDS)
        assert not HomePageFacts.is_written_for_another_country(_GARDEN_WORDS)
        assert not HomePageFacts.is_written_for_another_country(
            "La pâte est fabriquée sur place. " + "This website uses cookies to improve your experience. " * 12
        )
        assert not HomePageFacts.is_written_for_another_country(menu)
        assert not HomePageFacts.is_written_for_another_country("Welcome")


class TestWhatIsKept:
    def test_the_signs_are_kept_with_the_reading_and_the_home_page_is_not(self) -> None:
        sign = HackSign(
            kind=HackSignKind.HIDDEN_LINKS.value, details=["« replica » → montres.example"], search_word="replica"
        )
        unsure_sign = HackSign(
            kind=HackSignKind.SPAM_POSTS.value, details=["« 먹튀 »"], is_sure=False, compared_with="Jardins"
        )
        stored = reading_of(_HOST, hack_signs=[sign, unsure_sign], home_html="<p>…</p>", home_url=_HOME_URL).to_json()

        assert "home_html" not in stored and "home_url" not in stored
        assert SiteReading.from_json(stored).hack_signs == [sign, unsure_sign]
        assert (
            SiteReading.from_json({key: value for key, value in stored.items() if key != "hack_signs"}).hack_signs == []
        )

    def test_the_page_shown_to_google_is_photographed_as_its_title_and_first_words(self) -> None:
        served = "<html><head><title>Montres <b></title></head><body><script>alert(1)</script><p>Montres de luxe</p></body></html>"
        shown_to_google = ShownPage.of(ServedPage(status_code=200, url=_HOME_URL, html=served))
        shown_to_visitors = ShownPage.of(
            ServedPage(status_code=200, url=_HOME_URL, html="<title>Jardins Guillot</title><p>Paysagiste</p>")
        )

        page = GoogleViewPage().render(shown_to_google, shown_to_visitors, host=_HOST)

        assert "<script" not in page and "script-src 'none'" in page
        assert f"Ce que {_HOST} montre à Google" in page
        assert "Titre de la page servie à Google :</strong> Montres &lt;b&gt;" in page
        assert "Titre que voient ses visiteurs :</strong> Jardins Guillot" in page
        assert "Montres de luxe" in page and "Paysagiste" not in page


class TestHackJudge:
    def test_a_home_page_is_asked_about_with_the_business_the_site_is_listed_for(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        questions: list[str] = []

        async def complete_json(messages: list[dict[str, Any]], **_options: object) -> dict[str, Any]:
            questions.append(messages[1]["content"])
            return {"articles": True, "foreign": False}

        monkeypatch.setattr(type(llm_service), "is_configured", property(lambda _self: True))
        monkeypatch.setattr(llm_service, "complete_json", complete_json)

        verdict = asyncio.run(HackJudge().is_a_site_of_articles("Le carnet gourmand", _MAGAZINE_WORDS, _GUILLOT))

        assert verdict is True
        assert questions == [
            f"Listed business: Jardins Guillot, Paysagiste, Vitré\nHome page: Le carnet gourmand | {_MAGAZINE_WORDS}"
        ]
