"""What a reading means: the twelve points, their kind of issue, their technology, and what they add up to."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from conftest import CHECK_DAY, reading_of

from devleadhunter_site_care.catalog import AddressDoubt, IssueKind, PointKey, PointState, SiteStatus, WritingTrigger
from devleadhunter_site_care.services.site_points import SitePoint, SitePointReader
from devleadhunter_site_care.services.site_reader import HiddenGamblingLink, HomePageFacts, SiteAddress, SiteReading
from devleadhunter_site_care.services.site_summary import SiteSummarizer, SiteSummary, WritingRules


def _points(reading: SiteReading, *, today: date = CHECK_DAY.date(), listing_phone: str | None = "02 99 00 00 00"):
    reader = SitePointReader(today=today, wordpress_branch=(7, 1), listing_phone=listing_phone)
    return {point.key: point for point in reader.points_of(reading)}


def _summary(reading: SiteReading, rules: WritingRules | None = None) -> SiteSummary:
    return SiteSummarizer.summarize(
        list(_points(reading).values()),
        rules or WritingRules(),
        was_reached=reading.was_reached,
        was_read=reading.was_read,
        is_address_doubtful=reading.address_doubt is not None,
    )


class TestPhp:
    def test_a_branch_without_fixes_is_a_version_at_risk(self) -> None:
        php = _points(reading_of(powered_by="PHP/7.4.33"))[PointKey.PHP]

        assert (php.state, php.kind, php.tech) == (PointState.FIX, IssueKind.RISK, "PHP 7.4")
        assert php.sentence == "Plus de correctif de sécurité depuis 2022"
        assert "novembre 2022" in php.fact

    def test_a_branch_ending_soon_is_a_date_coming_up(self) -> None:
        php = _points(reading_of(powered_by="PHP/8.2.20"))[PointKey.PHP]

        assert (php.state, php.kind, php.tech) == (PointState.WATCH, IssueKind.LATE, "PHP 8.2")
        assert php.data["end_date"] == "31 décembre 2026"

    def test_the_same_branch_is_fine_a_year_before_its_end(self) -> None:
        php = _points(reading_of(powered_by="PHP/8.2.20"), today=date(2025, 12, 1))[PointKey.PHP]

        assert php.state == PointState.OK

    def test_a_server_that_hides_its_version_is_not_judged(self) -> None:
        assert _points(reading_of(powered_by=None))[PointKey.PHP].state == PointState.UNKNOWN


class TestSoftware:
    def test_wordpress_one_branch_behind_is_late(self) -> None:
        cms = _points(reading_of(generators=["WordPress 6.5.2"]))[PointKey.CMS]

        assert (cms.state, cms.kind, cms.tech) == (PointState.WATCH, IssueKind.LATE, "WordPress 6.5")
        assert cms.sentence == "La version actuelle est la 7.1"

    def test_an_old_wordpress_is_at_risk(self) -> None:
        cms = _points(reading_of(generators=["WordPress 4.9.8"]))[PointKey.CMS]

        assert (cms.state, cms.kind) == (PointState.FIX, IssueKind.RISK)

    def test_a_hosted_builder_updates_itself(self) -> None:
        assert _points(reading_of(generators=[], cms="Wix"))[PointKey.CMS].state == PointState.OK


class TestPadlock:
    def test_a_site_without_https_is_to_fix(self) -> None:
        https = _points(reading_of(https="absent", certificate_end=None))[PointKey.HTTPS]

        assert (https.state, https.kind, https.data["variant"]) == (PointState.FIX, IssueKind.SECURITY, "absent")

    def test_a_certificate_about_to_expire_is_to_watch(self) -> None:
        https = _points(reading_of(certificate_end=datetime(2026, 11, 29)))[PointKey.HTTPS]

        assert (https.state, https.data["end_date"], https.data["days"]) == (PointState.WATCH, "29 novembre", 18)

    def test_a_certificate_valid_for_months_is_fine(self) -> None:
        assert _points(reading_of())[PointKey.HTTPS].state == PointState.OK


class TestHackedPage:
    def test_an_outside_gambling_link_is_found(self) -> None:
        html = '<a href="https://guncel-bahis-siteleri.example/giris">deneme bonusu veren siteler</a>'

        assert HomePageFacts.outside_gambling_links(html, "bellanger-electricite.test") == [
            "guncel-bahis-siteleri.example"
        ]

    def test_a_link_to_a_slot_or_lottery_site_is_found(self) -> None:
        html = (
            '<a href="https://jeux.example/">Situs Slot Online terpercaya</a>'
            '<a href="https://loterie.example/">Bandar Togel</a>'
            '<a href="https://machines-a-sous.test/">Réparation de machines à sous anciennes</a>'
        )

        assert HomePageFacts.outside_gambling_links(html, "bellanger-electricite.test") == [
            "jeux.example",
            "loterie.example",
        ]

    def test_a_supermarket_or_a_town_called_casino_is_not_a_hack(self) -> None:
        html = (
            '<a href="https://www.supermarche-casino.test/magasin">Géant Casino, notre partenaire</a>'
            '<a href="https://www.ville-betton.test">Mairie de Betton</a>'
        )

        assert HomePageFacts.outside_gambling_links(html, "garage-fabre.test") == []

    def test_the_site_s_own_links_never_count(self) -> None:
        html = '<a href="https://www.bahis-club.test/slot-gacor">slot gacor</a>'

        assert HomePageFacts.outside_gambling_links(html, "www.bahis-club.test") == []

    def test_a_link_in_a_block_sized_to_nothing_is_hidden(self) -> None:
        html = (
            "<p>Notre atelier</p><marquee style='position: absolute; width: 0px;'>"
            '<a href="https://paris.example/">autre lien</a><a href="https://jeux.example/">deneme bonusu</a></marquee>'
        )

        assert HomePageFacts.has_hidden_gambling_link(html, "bellanger-electricite.test") is True

    @pytest.mark.parametrize(
        ("html", "expected_word"),
        [
            (
                '<h1>Garage Fabre</h1><div style="position:absolute; left:-7766px">'
                '<p>Le meilleur casino</p><a href="https://bahis.example/">bahis siteleri</a></div>',
                "casino",
            ),
            (
                '<p>Partenaire : Géant Casino</p><div style="width:0px; position:absolute">'
                '<a href="https://bahis.example/">bahis siteleri</a> casino</div>',
                "bahis",
            ),
            (
                '<h1>Garage Fabre</h1><div style="position:absolute; left:-8232px"><p>Le casino du mois</p></div>'
                '<div style="position:absolute; left:-7766px"><p>Le meilleur casino</p>'
                '<a href="https://bahis.example/">bahis siteleri</a></div>',
                "casino",
            ),
            (
                '<h1>Garage Fabre</h1><div style="display:none"><a href="https://bahis.example/">casino bahis</a></div>',
                None,
            ),
            (
                '<h1>Garage Fabre</h1><div style="position:absolute; top:-9000px">'
                '<a href="https://online-casino.example/">τα καλυτερα καζινο</a></div>',
                None,
            ),
        ],
        ids=["off-screen", "word-also-shown", "word-also-in-a-block-without-link", "not-drawn", "no-latin-word"],
    )
    def test_the_word_to_search_is_one_only_the_hidden_text_holds_and_a_page_search_finds(
        self, html: str, expected_word: str | None
    ) -> None:
        assert HomePageFacts.hidden_gambling_word(html, "garage-fabre.test") == expected_word

    def test_a_hidden_link_is_kept_with_its_words_and_where_it_leads(self) -> None:
        html = (
            '<a href="https://jeux.example/">casino en ligne</a>'
            '<div style="position:absolute; left:-8000px">'
            '<a href="https://x.com/compte-de-paris" title="bahis siteleri">bahis  siteleri</a>'
            '<a href="https://x.com/compte-de-paris/">bahis siteleri</a>'
            '<a href="https://casino.example/">best online casino &amp; slots</a></div>'
        )

        hidden_links = HomePageFacts.hidden_gambling_links(html, "garage-fabre.test")

        assert hidden_links == [
            HiddenGamblingLink(words="bahis siteleri", address="x.com/compte-de-paris"),
            HiddenGamblingLink(words="best online casino & slots", address="casino.example"),
        ]

    def test_a_hidden_list_of_betting_brands_is_a_hack_whatever_the_words_of_the_day(self) -> None:
        html = (
            "<p>Notre atelier</p><marquee style='position: absolute; width: 0px;'>"
            '<a href="https://x.com/compte-un" title="grandpashabet giriş">grandpashabet giriş</a>'
            '<a href="https://x.com/compte-deux">Marsbahis</a>'
            '<a href="https://annuaire.example/">dayı tatilde</a></marquee>'
        )

        assert HomePageFacts.hidden_gambling_links(html, "garage-fabre.test") == [
            HiddenGamblingLink(words="grandpashabet giriş", address="x.com/compte-un"),
            HiddenGamblingLink(words="Marsbahis", address="x.com/compte-deux"),
        ]
        assert HomePageFacts.hidden_gambling_word(html, "garage-fabre.test") == "bahis"

    def test_amazed_customers_are_not_gambling(self) -> None:
        assert HomePageFacts.is_gambling_text("https://avis.example/ Des clients ébahis par le résultat") is False

    def test_the_hidden_links_come_back_from_a_stored_reading(self) -> None:
        reading = reading_of("garage-fabre.test")
        reading.hidden_gambling_links = [HiddenGamblingLink(words="bahis siteleri", address="x.com/compte")]

        stored_back = SiteReading.from_json(reading.to_json())

        assert stored_back.hidden_gambling_links == reading.hidden_gambling_links

    def test_a_link_in_a_block_pushed_off_the_screen_is_hidden(self) -> None:
        html = (
            '<div style="position:absolute;top: -9999px;"><div>Jeux en ligne</div>'
            '<p>Nos experts sur <a href="https://online-casino.example/">online-casino.example</a></p></div>'
        )

        assert HomePageFacts.has_hidden_gambling_link(html, "bellanger-electricite.test") is True

    def test_a_link_shown_to_the_visitor_is_not_hidden(self) -> None:
        html = (
            '<img style="display:none" src="/pixel.png"><div style="display:none"><div>menu</div></div>'
            '<h2>Nos partenaires</h2><p>Un <a href="https://jeux.example/">casino en ligne</a> à découvrir</p>'
        )

        assert HomePageFacts.outside_gambling_links(html, "bellanger-electricite.test") == ["jeux.example"]
        assert HomePageFacts.has_hidden_gambling_link(html, "bellanger-electricite.test") is False

    def test_a_title_that_sells_gambling_is_recognised(self) -> None:
        gambling_title = HomePageFacts.title_of("<html><title>\n Situs Slot Online | Bandar Toto 4D </title></html>")
        business_title = HomePageFacts.title_of("<title>Bellanger Électricité, électricien à Reims</title>")

        assert HomePageFacts.is_gambling_text(gambling_title) is True
        assert HomePageFacts.is_gambling_text(business_title) is False

    def test_a_hacked_page_leads_everything_else(self) -> None:
        summary = _summary(
            reading_of(gambling_links=["bahis.example"], has_hidden_gambling_link=True, powered_by="PHP/7.4.33")
        )

        assert summary.lead is not None and summary.lead.key == PointKey.HACKED
        assert summary.also_words == ["version à risque (PHP 7.4)"]


class TestDoubtfulAddress:
    def test_an_address_that_leads_to_a_gambling_site_elsewhere_is_doubtful(self) -> None:
        assert SiteAddress.host_on_another_domain("jardins-guillot.test", "https://www.jeux.example/") == "jeux.example"
        assert SiteAddress.host_on_another_domain("jardins-guillot.test", "https://www.jardins-guillot.test/fr") is None
        moved = reading_of(host_on_another_domain="jeux.example", gambling_links=["jeux.example"])
        renamed = reading_of(host_on_another_domain="jardins-guillot-paysage.test")

        assert (moved.address_doubt, renamed.address_doubt) == (AddressDoubt.LEADS_TO_GAMBLING_SITE, None)

    def test_an_address_that_leads_to_a_page_inside_another_site_is_doubtful(self) -> None:
        directory = reading_of(
            host_on_another_domain="annuaire-hotels.example", leads_to_a_page_inside_another_domain=True
        )
        moved = reading_of(
            host_on_another_domain="restaurant-jardins-guillot.example", leads_to_a_page_inside_another_domain=True
        )
        renamed = reading_of(host_on_another_domain="paysages-du-lac.example")

        assert directory.address_doubt == AddressDoubt.LEADS_TO_PAGE_ON_ANOTHER_SITE
        assert (moved.address_doubt, renamed.address_doubt) == (None, None)

    @pytest.mark.parametrize(
        ("page_url", "leads_inside"),
        [
            ("https://annuaire-hotels.example/hotel-du-lac/?ref=18", True),
            ("https://www.paysages-du-lac.example/", False),
            ("https://www.jardins-guillot.test/tarifs", False),
        ],
        ids=["a page inside another domain", "the home page of another domain", "a page of its own domain"],
    )
    def test_a_home_page_served_from_inside_another_domain_is_told(self, page_url: str, leads_inside: bool) -> None:
        reading = SiteReading(host="www.jardins-guillot.test", read_at=CHECK_DAY, status_code=200)

        HomePageFacts.read_into(reading, "<html><head><title>Hôtel du Lac</title></head></html>", page_url)

        assert reading.leads_to_a_page_inside_another_domain is leads_inside

    @pytest.mark.parametrize(
        ("other_host", "host", "carries_it"),
        [
            ("guillot.example", "www.guillot.test", True),
            ("restaurant-guillot.test", "guillot.test", True),
            ("jardinsguillot.example", "jardins-guillot.test", True),
            ("annuaire-hotels.example", "guillot.test", False),
            ("abcd-hotels.example", "abc.test", False),
        ],
        ids=["another ending", "a longer name", "hyphens apart", "a name of its own", "too short a name"],
    )
    def test_a_domain_carries_the_site_name_when_one_name_holds_the_other(
        self, other_host: str, host: str, carries_it: bool
    ) -> None:
        assert SiteAddress.carries_the_name_of(other_host, host) is carries_it

    def test_gambling_shown_openly_is_doubtful_where_hidden_links_are_a_hack(self) -> None:
        replaced = reading_of(has_gambling_title=True)
        link_for_sale = reading_of(gambling_links=["jeux.example"])
        hacked = reading_of(gambling_links=["jeux.example"], has_hidden_gambling_link=True)

        assert (replaced.address_doubt, link_for_sale.address_doubt, hacked.address_doubt) == (
            AddressDoubt.TITLE_SELLS_GAMBLING,
            AddressDoubt.VISIBLE_GAMBLING_LINK,
            None,
        )

    def test_a_doubtful_address_gets_no_message_whatever_else_was_read(self) -> None:
        reading = reading_of(gambling_links=["jeux.example"], powered_by="PHP/5.6.40")

        summary = _summary(reading)

        assert (summary.status, summary.lead, summary.fixes) == (SiteStatus.DOUBTFUL_ADDRESS, None, [])
        assert {point.state for point in _points(reading).values()} == {PointState.UNKNOWN}


class TestListingPhone:
    def test_the_listing_number_is_found_whatever_its_prefix(self) -> None:
        points = _points(reading_of(page_digits="33299000000"), listing_phone="02 99 00 00 00")

        assert points[PointKey.GOOGLE_PHONE].state == PointState.OK

    def test_another_number_on_the_page_is_to_watch(self) -> None:
        points = _points(reading_of(page_digits="0612345678"), listing_phone="02 99 00 00 00")

        assert (points[PointKey.GOOGLE_PHONE].state, points[PointKey.GOOGLE_PHONE].kind) == (
            PointState.WATCH,
            IssueKind.CONTACT,
        )


class TestSummary:
    def test_a_healthy_site_has_nothing_to_report(self) -> None:
        summary = _summary(reading_of())

        assert (summary.status, summary.lead, summary.kinds) == (SiteStatus.NOTHING, None, [])
        assert summary.lead_kind == IssueKind.OK

    def test_a_point_to_fix_deserves_a_message(self) -> None:
        summary = _summary(reading_of(has_spf=False, has_dmarc=False))

        assert summary.status == SiteStatus.TO_WRITE
        assert summary.lead is not None and summary.lead.key == PointKey.SPF
        # The other e-mail issue says the same words as the lead: it is not repeated.
        assert summary.also_line is None
        assert summary.kinds_filter_value == ",mail,"

    def test_points_to_watch_are_only_worth_a_message_on_request(self) -> None:
        reading = reading_of(has_dmarc=False, copyright_years=[2015], has_description=False)

        assert _summary(reading).status == SiteStatus.NOTHING
        assert _summary(reading, WritingRules(trigger=WritingTrigger.WATCH)).status == SiteStatus.TO_WRITE

    def test_a_point_the_owner_switched_off_is_not_looked_at(self) -> None:
        rules = WritingRules(disabled_points=frozenset({PointKey.SPF}))

        assert _summary(reading_of(has_spf=False), rules).status == SiteStatus.NOTHING

    def test_a_site_that_does_not_answer_waits_for_a_look_by_hand(self) -> None:
        gone = SiteReading(host="jardins-hubert.test", read_at=CHECK_DAY, error="ConnectError")
        refused = SiteReading(host="garage-thibault.test", read_at=CHECK_DAY, status_code=403)

        assert _summary(gone).status == SiteStatus.UNREACHABLE
        assert _summary(refused).status == SiteStatus.UNREADABLE

    def test_a_point_survives_its_storage(self) -> None:
        php = _points(reading_of(powered_by="PHP/7.4.33"))[PointKey.PHP]

        assert SitePoint.from_json(php.to_json()) == php


class TestHomePage:
    def test_the_facts_of_a_home_page_are_read_from_its_html(self) -> None:
        html = """
        <html><head><title>Jardins Guillot</title>
        <meta name="viewport" content="width=device-width">
        <meta name="generator" content="WordPress 6.5.2">
        <meta name="description" content="Paysagiste à Metz">
        <script type="application/ld+json">{"@type":"LocalBusiness"}</script></head>
        <body><a href="tel:+33387000000">03 87 00 00 00</a>
        <a href="mailto:contact@jardins-guillot.test">Écrire</a>
        <a href="/contact">Contact</a><a href="/mentions-legales">Mentions légales</a>
        <a href="https://studio-web.test/contact">Agence</a>
        <footer>© 2019 Jardins Guillot - site réalisé par agence@studio-web.test</footer></body></html>
        """
        reading = SiteReading(host="www.jardins-guillot.test", read_at=CHECK_DAY, status_code=200)

        HomePageFacts.read_into(reading, html, "https://www.jardins-guillot.test/")

        assert reading.generators == ["WordPress 6.5.2"]
        assert (reading.has_viewport, reading.has_description, reading.has_structured_data) == (True, True, True)
        assert (reading.has_tel_link, reading.shows_phone) == (True, True)
        assert "33387000000" in reading.page_digits
        assert reading.emails == ["agence@studio-web.test", "contact@jardins-guillot.test"]
        assert reading.copyright_years == [2019]

    def test_a_reading_survives_its_storage(self) -> None:
        reading = reading_of(certificate_end=datetime(2026, 11, 29))

        restored = SiteReading.from_json(reading.to_json())

        assert (restored.certificate_end, restored.read_at, restored.emails) == (
            reading.certificate_end,
            reading.read_at,
            reading.emails,
        )


class TestAddressesThatReceiveMail:
    def test_an_address_on_a_domain_without_a_mail_server_is_left_out_of_a_reading_s_choice(self) -> None:
        reading = reading_of(
            "jardins-guillot.test",
            emails=["contact@ancien-domaine.test", "jardins.guillot@orange.fr", "contact@jardins-guillot.test"],
            shown_mail_domains={"ancien-domaine.test": False},
        )

        assert reading.emails_that_can_be_written_to == ["jardins.guillot@orange.fr", "contact@jardins-guillot.test"]

    def test_the_site_s_own_domain_without_a_mail_server_takes_no_address_wherever_it_was_read(self) -> None:
        reading = reading_of(
            "jardins-guillot.test",
            emails=["contact@jardins-guillot.test"],
            has_mail_server=False,
            shown_mail_domains={},
        )

        assert reading.emails_that_can_be_written_to == []
        assert reading.has_no_mail_server_for("alice@jardins-guillot.test")
        assert not reading.has_no_mail_server_for("jardins.guillot@orange.fr")

    def test_a_domain_whose_settings_did_not_answer_keeps_its_addresses(self) -> None:
        reading = reading_of("jardins-guillot.test", has_mail_server=None, shown_mail_domains={"orange.fr": None})

        assert not reading.has_no_mail_server_for("contact@jardins-guillot.test")
        assert not reading.has_no_mail_server_for("jardins.guillot@orange.fr")


class TestVisibleText:
    def test_comments_and_a_script_never_closed_are_not_what_a_page_shows(self) -> None:
        html = (
            "<p>Paysagiste à Reims</p><!-- <a href='https://casino.example'>casino</a> -->"
            "<styles-list>Nos jardins</styles-list><script>var casino = 'bonus';"
        )

        assert HomePageFacts.visible_text(html).split() == ["Paysagiste", "à", "Reims", "Nos", "jardins"]
