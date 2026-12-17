"""What the module tells of its notifications: the site at a glance, the brief of its first message, the sending."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest
from conftest import reading_of
from fastapi import Response
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.product_modules.notification_detail import (
    NotificationActionError,
    NotificationCase,
    NotificationDetail,
    NotificationEmailRequest,
    NotificationProblemView,
    StoredNotification,
)
from models.notification import Notification
from models.prospect_db import ProspectDB
from models.user import User
from services.case_screenshots_service import CaseScreenshotsService

from devleadhunter_site_care.catalog import HackSignKind, PointKey
from devleadhunter_site_care.migrations import keep_site_care_first_message_photographs
from devleadhunter_site_care.models.sent_message import SiteCareSentMessage
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.module import SiteCareModule
from devleadhunter_site_care.routes.public_pages import get_public_page
from devleadhunter_site_care.schemas.public_page import PublicPage
from devleadhunter_site_care.services.owner_settings_service import owner_settings_service
from devleadhunter_site_care.services.site_evidence import SiteEvidence
from devleadhunter_site_care.services.site_reader import HackSign, HiddenGamblingLink
from devleadhunter_site_care.services.site_service import site_service
from devleadhunter_site_care.services.site_views import site_views
from devleadhunter_site_care.services.spam_posts_page import SpamPostsPage
from devleadhunter_site_care.services.spam_sitemaps_page import SpamSitemapsPage

_TAG: str = "🛠️ Entretien de sites"
_RAISED_AT: datetime = datetime(2026, 11, 28, 14, 43)


def _site(db: Session, owner: User, business_name: str, host: str, **facts: Any) -> SiteCareSite:
    """A site of the module, checked with a home page that is healthy but for ``facts``."""
    site = SiteCareSite(
        user_id=owner.id,
        business_name=business_name,
        trade="paysagiste",
        city="Reims",
        website=f"https://www.{host}/",
        host=host,
        status="",
        page_slug=site_service.new_page_slug(business_name),
        search_text=site_service.search_text_of(business_name, "Reims", host),
    )
    db.add(site)
    asyncio.run(
        site_service.apply_reading(db, site, reading_of(host, **facts), owner_settings_service.get(db, owner.id))
    )
    db.commit()
    return site


def _give_a_prospect(db: Session, site: SiteCareSite) -> None:
    """Tie a site to a prospect of the core, as a first message does for an address the core accepts."""
    prospect = ProspectDB(
        user_id=site.user_id,
        name=site.business_name,
        email=site.email,
        category="paysagiste",
        source="manual",
        confidence=3,
    )
    db.add(prospect)
    db.commit()
    site.prospect_id = prospect.id
    db.commit()


def _notification(site: SiteCareSite, body: str, payload: dict[str, Any] | None = None) -> StoredNotification:
    """A notification of the module about a site; without payload, as the ones raised before it existed."""
    return StoredNotification(
        id=1,
        user_id=site.user_id,
        category="site-care",
        title=site.business_name,
        body=f"{_TAG} · {body}",
        url=f"/dashboard/site-care/sites/{site.id}",
        payload=payload or {},
        created_at=_RAISED_AT,
    )


_HACKED_BODY: str = "site piraté. Des liens cachés vers des casinos sont apparus sur sa page d’accueil."


def _notified_with_a_photograph(db: Session, owner: User, site: SiteCareSite, problem_label: str) -> None:
    """A notification of a hacked site, whose problem the core photographed under that name."""
    db.add(
        Notification(
            user_id=owner.id,
            category="site-care",
            level="warning",
            title=site.business_name,
            body=f"{_TAG} · {_HACKED_BODY}",
            url=f"/dashboard/site-care/sites/{site.id}",
            attachments={
                f"site-{site.id}": {
                    "status": "ready",
                    "version": CaseScreenshotsService.CAPTURE_VERSION,
                    "started_at": "2026-11-28T22:00:00",
                    "items": [
                        {
                            "view": "problem",
                            "label": problem_label,
                            "url": "https://bucket.example/problem.webp",
                            "full_url": "https://bucket.example/problem-full.webp",
                        }
                    ],
                }
            },
        )
    )
    db.commit()


@pytest.mark.usefixtures("site_care_module_switched_on")
class TestTheNotificationOfASite:
    def test_an_old_hacked_notification_shows_the_site_the_hidden_links_and_its_email(
        self, db: Session, owner: User
    ) -> None:
        site = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            gambling_links=["casino.example", "x.com"],
            has_hidden_gambling_link=True,
            hidden_gambling_links=[
                HiddenGamblingLink(words="bahis siteleri", address="x.com/compte-de-paris"),
                HiddenGamblingLink(words="", address="casino.example/jouer"),
            ],
        )

        detail: NotificationDetail | None = SiteCareModule().notification_detail(db, _notification(site, _HACKED_BODY))

        assert detail is not None
        case: NotificationCase = detail.cases[0]
        assert (case.key, case.title, case.subtitle) == (
            f"site-{site.id}",
            "Bellanger Électricité",
            "Paysagiste · Reims",
        )
        assert case.tag is not None and (case.tag.label, case.tag.tone) == ("Site piraté", "red")
        assert case.summary.startswith("La page d’accueil contient des liens cachés vers des sites de casino")
        assert (case.evidence[0].title, case.evidence[0].items) == (
            "Liens de jeux d’argent cachés dans sa page d’accueil",
            ["« bahis siteleri » → x.com/compte-de-paris", "casino.example/jouer"],
        )
        assert case.problem_view == NotificationProblemView(
            label="Ce qui est caché dans la page d’accueil", data={"point_key": "hacked"}
        )
        assert (case.website_url, case.open_url) == (site.website, f"/dashboard/site-care/sites/{site.id}")
        assert case.email is not None and (case.email.recipient_email, case.email.refusal) == (
            "contact@bellanger-electricite.test",
            None,
        )
        assert detail.payload == {"kind": "hacked", "site_id": site.id, "point_keys": []}

    def test_a_reading_that_kept_only_the_hosts_shows_no_list_of_hidden_links(self, db: Session, owner: User) -> None:
        site = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            gambling_links=["x.com"],
            has_hidden_gambling_link=True,
        )

        detail: NotificationDetail | None = SiteCareModule().notification_detail(db, _notification(site, _HACKED_BODY))

        assert detail is not None
        assert [evidence.title for evidence in detail.cases[0].evidence] == ["Pour le vérifier vous-même"]

    def test_a_point_that_got_worse_is_found_by_its_key_or_by_its_words(self, db: Session, owner: User) -> None:
        site = _site(
            db, owner, "Jardins Guillot", "jardins-guillot.test", https="invalid_certificate", powered_by="PHP/7.4.33"
        )
        certificate_fact: str = next(point["fact"] for point in site.points if point["key"] == "https")

        by_words = SiteCareModule().notification_detail(
            db, _notification(site, f"nouveau point à corriger. {certificate_fact}")
        )
        by_key = SiteCareModule().notification_detail(
            db, _notification(site, "2 nouveaux points.", {"kind": "worse", "site_id": site.id, "point_keys": ["php"]})
        )

        assert by_words is not None and by_words.cases[0].summary.startswith(certificate_fact)
        assert by_words.cases[0].problem_view is None
        assert by_key is not None and by_key.cases[0].tag is not None
        assert by_key.cases[0].tag.label.startswith("Version à risque")
        assert by_key.payload is None

    def test_a_site_already_written_to_says_when_and_offers_no_new_message(self, db: Session, owner: User) -> None:
        site = _site(db, owner, "Jardins Guillot", "jardins-guillot.test", powered_by="PHP/7.4.33")
        site.written_at = datetime(2026, 11, 26, 9, 0)
        db.commit()
        notification: StoredNotification = _notification(site, "nouveau point à corriger.")

        detail = SiteCareModule().notification_detail(db, notification)

        assert detail is not None and detail.cases[0].email is not None
        assert detail.cases[0].email.sent_label == "Message envoyé le 26 novembre à contact@jardins-guillot.test"
        with pytest.raises(NotificationActionError, match="Déjà écrit"):
            SiteCareModule().notification_email_request(db, notification, f"site-{site.id}")

    def test_a_bounce_says_which_business_did_not_get_the_first_message(self, db: Session, owner: User) -> None:
        site = _site(db, owner, "Jardins Guillot", "jardins-guillot.test", powered_by="PHP/7.4.33")
        site.email = None
        db.commit()
        notification: StoredNotification = _notification(
            site,
            "n’a pas reçu le premier mail : son adresse l’a refusé",
            {"kind": "bounced", "site_id": site.id},
        )

        detail = SiteCareModule().notification_detail(db, notification)

        assert detail is not None and detail.open_url == f"/dashboard/site-care/sites/{site.id}"
        assert detail.cases[0].summary.startswith(
            "Jardins Guillot n’a pas reçu le premier mail : son adresse l’a refusé. Le point relevé :"
        )

    def test_a_notification_that_names_no_site_of_the_owner_has_no_case(self, db: Session, owner: User) -> None:
        stranger = User(name="Autre", email="autre@example.com", hashed_password="x")
        db.add(stranger)
        db.commit()
        site = _site(db, stranger, "Jardins Guillot", "jardins-guillot.test", powered_by="PHP/7.4.33")
        foreign = StoredNotification(
            id=2,
            user_id=owner.id,
            category="site-care",
            title="Jardins Guillot",
            body=f"{_TAG} · nouveau point à corriger.",
            url=f"/dashboard/site-care/sites/{site.id}",
            payload={},
            created_at=_RAISED_AT,
        )
        watch_page = StoredNotification(
            id=3,
            user_id=owner.id,
            category="site-care",
            title="D’autres points à corriger",
            body=f"{_TAG} · plus de 5 sites en ont un nouveau aujourd’hui.",
            url="/dashboard/site-care/watch",
            payload={"kind": "more"},
            created_at=_RAISED_AT,
        )

        assert SiteCareModule().notification_detail(db, foreign) is None
        assert SiteCareModule().notification_detail(db, watch_page) is None

    def test_a_post_a_hack_published_is_photographed_for_the_notification(self, db: Session, owner: User) -> None:
        site = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            hack_signs=[
                HackSign(
                    kind=HackSignKind.SPAM_POSTS.value,
                    details=["« Best Online Casinos » → https://bellanger-electricite.test/best-casinos/"],
                )
            ],
        )

        detail: NotificationDetail | None = SiteCareModule().notification_detail(db, _notification(site, _HACKED_BODY))

        assert detail is not None
        assert detail.cases[0].website_url == "https://bellanger-electricite.test/best-casinos/"

    def test_a_notification_of_another_point_photographs_the_page_of_the_hack_like_the_sheet(
        self, db: Session, owner: User
    ) -> None:
        site = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            https="absent",
            hack_signs=[
                HackSign(
                    kind=HackSignKind.SPAM_POSTS.value,
                    details=["« Best Online Casinos » → https://bellanger-electricite.test/best-casinos/"],
                )
            ],
        )
        worse: StoredNotification = _notification(
            site, "nouveau point à corriger.", {"kind": "worse", "site_id": site.id, "point_keys": ["https"]}
        )

        detail: NotificationDetail | None = SiteCareModule().notification_detail(db, worse)

        assert detail is not None
        assert detail.cases[0].website_url == "https://bellanger-electricite.test/best-casinos/"
        assert detail.cases[0].problem_view is not None
        assert detail.cases[0].problem_view.label == SiteEvidence.SPAM_POSTS_VIEW_LABEL

    @pytest.mark.parametrize(
        ("problem_view", "photographed_page"),
        [
            pytest.param(
                NotificationProblemView(
                    label=SiteEvidence.SPAM_POSTS_VIEW_LABEL,
                    data={"posts": ["« Casinos → les 10 meilleurs » → https://jardins-guillot.test/best-casinos/"]},
                ),
                "https://jardins-guillot.test/best-casinos/",
                id="a post on the site",
            ),
            pytest.param(
                NotificationProblemView(
                    label=SiteEvidence.SPAM_POSTS_VIEW_LABEL,
                    data={
                        "posts": [
                            "« Casino » → https://casino.test/bonus/",
                            "« Paris sportifs » → https://www.jardins-guillot.test/paris/",
                        ]
                    },
                ),
                "https://www.jardins-guillot.test/paris/",
                id="the first post that is on the site",
            ),
            pytest.param(
                NotificationProblemView(
                    label=SiteEvidence.SPAM_POSTS_VIEW_LABEL,
                    data={
                        "posts": [
                            "« Promo » → https://[promo/casino",
                            "« Paris sportifs » → https://jardins-guillot.test/paris/",
                        ]
                    },
                ),
                "https://jardins-guillot.test/paris/",
                id="a post whose address no browser opens is passed over",
            ),
            pytest.param(
                NotificationProblemView(
                    label=SiteEvidence.SPAM_POSTS_VIEW_LABEL,
                    data={"posts": ["« Casino » → https://casino.test/bonus/"]},
                ),
                "https://www.jardins-guillot.test/",
                id="no post on the site",
            ),
            pytest.param(
                NotificationProblemView(label=SiteEvidence.HIDDEN_LINKS_VIEW_LABEL, data={"point_key": "hacked"}),
                "https://www.jardins-guillot.test/",
                id="a problem hidden in the home page",
            ),
            pytest.param(None, "https://www.jardins-guillot.test/", id="no problem"),
        ],
    )
    def test_a_post_a_hack_published_on_the_site_is_photographed_in_place_of_its_home_page(
        self, problem_view: NotificationProblemView | None, photographed_page: str
    ) -> None:
        site = SiteCareSite(website="https://www.jardins-guillot.test/", host="jardins-guillot.test")

        assert SiteEvidence.page_to_photograph(site, problem_view) == photographed_page

    def test_a_problem_the_module_does_not_show_gives_no_page_to_photograph(self) -> None:
        other_view = NotificationProblemView(label="Le cadenas", data={"point_key": "https"})

        page_html: str | None = asyncio.run(
            SiteCareModule().notification_problem_page("https://www.jardins-guillot.test/", other_view)
        )

        assert page_html is None

    def test_published_posts_and_planted_site_maps_are_photographed_on_their_own_pages(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        told_post: str = "« Best Online Casinos » → https://www.jardins-guillot.test/best-casinos/"
        pages_asked: list[tuple[str, ...]] = []

        async def posts_page_built(page: SpamPostsPage, website_url: str, told_posts: list[str]) -> str:
            pages_asked.append(("posts", website_url, *told_posts))
            return "<html>articles</html>"

        async def site_maps_page_built(page: SpamSitemapsPage, website_url: str) -> str:
            pages_asked.append(("site maps", website_url))
            return "<html>robots.txt</html>"

        monkeypatch.setattr(SpamPostsPage, "build", posts_page_built)
        monkeypatch.setattr(SpamSitemapsPage, "build", site_maps_page_built)
        posts_view = NotificationProblemView(
            label=SiteEvidence.SPAM_POSTS_VIEW_LABEL,
            data={"point_key": PointKey.HACKED.value, "view": SiteEvidence.SPAM_POSTS_VIEW, "posts": [told_post]},
        )
        site_maps_view = NotificationProblemView(
            label=SiteEvidence.SPAM_SITEMAPS_VIEW_LABEL,
            data={"point_key": PointKey.HACKED.value, "view": SiteEvidence.SPAM_SITEMAPS_VIEW},
        )

        pages_html: list[str | None] = [
            asyncio.run(SiteCareModule().notification_problem_page("https://www.jardins-guillot.test/", view))
            for view in (posts_view, site_maps_view)
        ]

        assert pages_html == ["<html>articles</html>", "<html>robots.txt</html>"]
        assert pages_asked == [
            ("posts", "https://www.jardins-guillot.test/", told_post),
            ("site maps", "https://www.jardins-guillot.test/"),
        ]


@pytest.mark.usefixtures("site_care_module_switched_on")
class TestTheFirstMessageFromANotification:
    def test_the_brief_says_what_was_seen_what_it_risks_the_work_the_price_and_the_page(
        self, db: Session, owner: User
    ) -> None:
        site = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            gambling_links=["bahis.example"],
            has_hidden_gambling_link=True,
        )

        request: NotificationEmailRequest = SiteCareModule().notification_email_request(
            db, _notification(site, _HACKED_BODY), f"site-{site.id}"
        )

        assert (request.recipient_email, request.recipient_name) == (
            "contact@bellanger-electricite.test",
            "Bellanger Électricité",
        )
        assert any("liens cachés vers des sites de casino" in fact for fact in request.brief.facts)
        assert any("« Ce site a peut-être été piraté »" in fact for fact in request.brief.facts)
        assert any("je referme cet accès" in fact for fact in request.brief.facts)
        assert not any("ne les voit pas" in fact for fact in request.brief.facts)
        assert request.brief.offer is not None and "190 €" in request.brief.offer
        assert request.brief.link_url is not None and request.brief.link_url.endswith(f"/bilan/{site.page_slug}")
        assert request.brief.fallback.subject

    def test_a_case_of_another_site_is_refused(self, db: Session, owner: User) -> None:
        site = _site(db, owner, "Jardins Guillot", "jardins-guillot.test", powered_by="PHP/7.4.33")

        with pytest.raises(NotificationActionError, match="plus dans vos prospects"):
            SiteCareModule().notification_email_request(db, _notification(site, "point."), "site-999")

    def test_the_message_kept_by_the_owner_leaves_as_the_site_s_first_message(
        self, db: Session, owner: User, sender_configured: list[dict[str, Any]]
    ) -> None:
        site = _site(db, owner, "Jardins Guillot", "jardins-guillot.test", powered_by="PHP/7.4.33")
        _give_a_prospect(db, site)
        page_url: str = f"http://localhost:3001/bilan/{site.page_slug}"

        label: str = asyncio.run(
            SiteCareModule().send_notification_email(
                db,
                _notification(site, "nouveau point à corriger."),
                f"site-{site.id}",
                subject="La version de PHP de votre site",
                body=f"Bonjour,\n\nVotre site tourne avec PHP 7.4.\nTout est noté ici : {page_url}\n\nBonne journée,",
            )
        )

        db.refresh(site)
        sent: SiteCareSentMessage = db.execute(select(SiteCareSentMessage)).scalar_one()
        assert label == "Mail envoyé à contact@jardins-guillot.test"
        assert site.written_at is not None and site.prospect_id is not None
        assert (sent.subject, sent.with_page_link) == ("La version de PHP de votre site", True)
        assert sender_configured[0]["subject"] == "La version de PHP de votre site"
        assert sender_configured[0]["html_body"].startswith(
            "<p>Bonjour,</p><p>Votre site tourne avec PHP 7.4.<br>Tout est noté ici : "
        )

    def test_a_message_written_from_a_notification_older_than_the_point_the_sheet_lost_does_not_leave(
        self, db: Session, owner: User, sender_configured: list[dict[str, Any]]
    ) -> None:
        host = "jardins-guillot.test"
        site = _site(db, owner, "Jardins Guillot", host, powered_by="PHP/7.4.33")
        updated_since = reading_of(host, powered_by="PHP/8.0.30", read_at=_RAISED_AT + timedelta(days=1))
        asyncio.run(site_service.apply_reading(db, site, updated_since, owner_settings_service.get(db, owner.id)))
        db.commit()

        with pytest.raises(NotificationActionError, match="sa fiche n’annonce plus la même chose"):
            asyncio.run(
                SiteCareModule().send_notification_email(
                    db,
                    _notification(site, "nouveau point à corriger."),
                    f"site-{site.id}",
                    subject="La version de PHP de votre site",
                    body="Bonjour,\n\nVotre site tourne avec PHP 7.4.",
                )
            )
        assert sender_configured == []

    def test_a_message_written_since_the_sheet_lost_a_point_leaves_from_a_notification_raised_before(
        self, db: Session, owner: User, sender_configured: list[dict[str, Any]]
    ) -> None:
        host = "jardins-guillot.test"
        site = _site(db, owner, "Jardins Guillot", host, powered_by="PHP/7.4.33")
        _give_a_prospect(db, site)
        updated_at: datetime = _RAISED_AT + timedelta(days=1)
        updated_since = reading_of(host, powered_by="PHP/8.0.30", read_at=updated_at)
        asyncio.run(site_service.apply_reading(db, site, updated_since, owner_settings_service.get(db, owner.id)))
        db.commit()
        case_key: str = f"site-{site.id}"
        raised_before: StoredNotification = replace(
            _notification(site, "nouveau point à corriger."),
            emails_written_at={case_key: updated_at + timedelta(hours=1)},
        )

        label: str = asyncio.run(
            SiteCareModule().send_notification_email(
                db,
                raised_before,
                case_key,
                subject="La version de PHP de votre site",
                body="Bonjour,\n\nVotre site tourne avec PHP 8.0.",
            )
        )

        assert label == "Mail envoyé à contact@jardins-guillot.test"
        assert [payload["subject"] for payload in sender_configured] == ["La version de PHP de votre site"]

    def test_a_refusal_of_the_module_reaches_the_owner_in_french(
        self, db: Session, owner: User, sender_configured: list[dict[str, Any]]
    ) -> None:
        site = _site(db, owner, "Jardins Guillot", "jardins-guillot.test", powered_by="PHP/7.4.33")
        site.email = None
        db.commit()

        with pytest.raises(NotificationActionError, match="Pas d’adresse e-mail"):
            asyncio.run(
                SiteCareModule().send_notification_email(
                    db, _notification(site, "point."), f"site-{site.id}", subject="Objet", body="Bonjour,"
                )
            )
        assert sender_configured == []


@pytest.mark.usefixtures("site_care_module_switched_on")
class TestTheHackedSiteWithAnOldVersion:
    def test_the_brief_offers_the_update_with_the_cleaning_as_the_way_to_close_the_door(
        self, db: Session, owner: User
    ) -> None:
        site = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            gambling_links=["bahis.example"],
            has_hidden_gambling_link=True,
            powered_by="PHP/7.4.33",
        )

        request: NotificationEmailRequest = SiteCareModule().notification_email_request(
            db, _notification(site, _HACKED_BODY), f"site-{site.id}"
        )

        assert any(
            fact.startswith("Autre point relevé sur son site, lié au piratage : Le site tourne avec PHP 7.4")
            for fact in request.brief.facts
        )
        assert any("en passant votre site sur une version de PHP suivie" in fact for fact in request.brief.facts)
        assert any("la mise à jour fait partie de la correction" in rule for rule in request.brief.instructions)
        assert request.brief.offer is not None and "390 €" in request.brief.offer

    def test_the_cleaning_alone_and_the_cleaning_with_the_update_each_have_their_price(
        self, db: Session, owner: User
    ) -> None:
        hacked = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            gambling_links=["bahis.example"],
            has_hidden_gambling_link=True,
        )
        hacked_with_old_php = _site(
            db,
            owner,
            "Garage Fabre",
            "garage-fabre.test",
            gambling_links=["bahis.example"],
            has_hidden_gambling_link=True,
            powered_by="PHP/7.4.33",
        )
        settings = owner_settings_service.get(db, owner.id)

        cleaning = site_views.detail(db, hacked, settings)
        cleaning_with_update = site_views.detail(db, hacked_with_old_php, settings)

        assert (cleaning.price_label, [(line.label, line.price_label) for line in cleaning.offer]) == (
            "190 €",
            [("Nettoyage et sécurisation du site après piratage", "190 €")],
        )
        assert (
            cleaning_with_update.price_label,
            [(line.label, line.price_label) for line in cleaning_with_update.offer],
        ) == ("390 €", [("Nettoyage, sécurisation et mise à jour du site après piratage", "390 €")])

    def test_the_page_shows_the_photograph_its_notification_took_and_a_search_anyone_can_do(
        self, db: Session, owner: User
    ) -> None:
        site = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            gambling_links=["bahis.example"],
            has_hidden_gambling_link=True,
            hidden_gambling_word="casino",
        )
        _notified_with_a_photograph(db, owner, site, SiteEvidence.HIDDEN_LINKS_VIEW_LABEL)

        page: PublicPage = asyncio.run(get_public_page(site.page_slug, Response(), db))

        assert page.proof_photo is not None
        assert (page.proof_photo.url, page.proof_photo.full_url) == (
            "https://bucket.example/problem.webp",
            "https://bucket.example/problem-full.webp",
        )
        assert "trouvé le 28 novembre 2026" in page.proof_photo.caption
        assert page.proof_steps[1] == (
            "Appuyez en même temps sur les touches Ctrl et F (⌘ et F sur un Mac), puis tapez « casino »."
        )

    def test_the_page_leaves_out_a_photograph_taken_of_another_problem(self, db: Session, owner: User) -> None:
        site = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            gambling_links=["bahis.example"],
            has_hidden_gambling_link=True,
        )
        _notified_with_a_photograph(db, owner, site, SiteEvidence.SPAM_POSTS_VIEW_LABEL)

        page: PublicPage = asyncio.run(get_public_page(site.page_slug, Response(), db))

        assert page.proof_photo is None

    def test_the_page_kept_with_a_first_message_reads_its_own_copy_of_the_photograph(
        self,
        db: Session,
        owner: User,
        sender_configured: list[dict[str, Any]],
        proof_photographs: dict[str, Any],
    ) -> None:
        site = _site(
            db,
            owner,
            "Bellanger Électricité",
            "bellanger-electricite.test",
            gambling_links=["bahis.example"],
            has_hidden_gambling_link=True,
        )
        _give_a_prospect(db, site)
        _notified_with_a_photograph(db, owner, site, SiteEvidence.HIDDEN_LINKS_VIEW_LABEL)
        kept_folder: str = f"https://bucket.example/images/cases/site-care/{owner.id}/kept/site-{site.id}-problem-"

        asyncio.run(
            SiteCareModule().send_notification_email(
                db,
                _notification(site, _HACKED_BODY),
                f"site-{site.id}",
                subject="Des liens cachés sur votre site",
                body=f"Bonjour,\n\nTout est noté ici : http://localhost:3001/bilan/{site.page_slug}\n\nBonne journée,",
            )
        )
        page: PublicPage = asyncio.run(get_public_page(site.page_slug, Response(), db))

        assert len(sender_configured) == 1
        assert page.proof_photo is not None
        assert page.proof_photo.url.startswith(kept_folder) and page.proof_photo.full_url.startswith(kept_folder)
        assert page.proof_photo.url != page.proof_photo.full_url
        assert proof_photographs["copied"] == [
            "https://bucket.example/problem.webp",
            "https://bucket.example/problem-full.webp",
        ]

    def test_the_pages_kept_before_get_their_own_copy_of_the_photograph_once(
        self, db: Session, owner: User, engine: Engine, proof_photographs: dict[str, Any]
    ) -> None:
        in_the_bucket = _site(db, owner, "Bellanger Électricité", "bellanger-electricite.test")
        elsewhere = _site(db, owner, "Jardins Guillot", "jardins-guillot.test")
        without_a_photograph = _site(db, owner, "Élagage Renaud", "elagage-renaud.test")
        in_the_bucket.first_message_page = {
            "domain": "bellanger-electricite.test",
            "proof_photo": {
                "url": "https://bucket.example/problem.webp",
                "full_url": "https://bucket.example/problem.webp",
                "caption": "Le bloc caché dans votre page d’accueil.",
            },
        }
        elsewhere.first_message_page = {
            "proof_photo": {
                "url": "https://photos.example/problem.webp",
                "full_url": "https://photos.example/problem.webp",
                "caption": "Le bloc caché dans votre page d’accueil.",
            }
        }
        without_a_photograph.first_message_page = {"domain": "elagage-renaud.test", "proof_photo": None}
        db.commit()

        keep_site_care_first_message_photographs.run_migration(engine)
        keep_site_care_first_message_photographs.run_migration(engine)

        for site in (in_the_bucket, elsewhere, without_a_photograph):
            db.refresh(site)
        kept_photo: dict[str, str] = in_the_bucket.first_message_page["proof_photo"]
        assert proof_photographs["copied"] == ["https://bucket.example/problem.webp"]
        assert kept_photo["url"] == kept_photo["full_url"]
        assert kept_photo["url"].startswith(
            f"https://bucket.example/images/cases/site-care/{owner.id}/kept/site-{in_the_bucket.id}-problem-"
        )
        assert (in_the_bucket.first_message_page["domain"], kept_photo["caption"]) == (
            "bellanger-electricite.test",
            "Le bloc caché dans votre page d’accueil.",
        )
        assert elsewhere.first_message_page["proof_photo"]["url"] == "https://photos.example/problem.webp"
        assert without_a_photograph.first_message_page == {"domain": "elagage-renaud.test", "proof_photo": None}
