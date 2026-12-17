"""The phone's screens: the home page, « À contacter », the emails written in a row, « Contactés », a sheet, a follow-up."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import reading_of
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.product_modules.contract import ModuleEmailRefusal
from core.product_modules.notification_detail import ProspectEmailBrief, WrittenProspectEmail
from models.email_log import EmailLog
from models.prospect_db import ProspectDB
from models.scheduled_email import ScheduledEmail
from models.user import User
from schemas.notification import NotificationScreenshotOut, NotificationScreenshotsOut
from services.case_screenshots_service import CaseScreenshotsService
from services.email_sending_service import EmailSendingService
from services.prospect_email_writer import (
    ProspectEmailProgressListener,
    ProspectEmailWriter,
    ProspectEmailWriting,
)

from devleadhunter_site_care.catalog import ContactIssue, HackSignKind
from devleadhunter_site_care.migrations import add_site_care_found_at, add_site_care_sent_message_body
from devleadhunter_site_care.models.care_plan import SiteCarePlan
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.module import SiteCareModule
from devleadhunter_site_care.services.owner_clock import OwnerClock
from devleadhunter_site_care.services.owner_settings_service import owner_settings_service
from devleadhunter_site_care.services.site_list_views import Counts, site_list_views
from devleadhunter_site_care.services.site_reader import HackSign, HiddenGamblingLink
from devleadhunter_site_care.services.site_service import site_service

_API: str = "/api/v1/site-care"
_SITES: str = f"{_API}/sites"
_MONDAY_NINE_IN_PARIS: datetime = datetime(2026, 12, 7, 8, 0)
_THAT_NIGHT: datetime = datetime(2026, 12, 7, 1, 14)
_SUNDAY_AFTERNOON: datetime = datetime(2026, 12, 6, 14, 0)
_SATURDAY_MORNING: datetime = datetime(2026, 12, 5, 8, 0)
_HACKED: dict[str, Any] = {
    "gambling_links": ["x.com"],
    "has_hidden_gambling_link": True,
    "hidden_gambling_links": [HiddenGamblingLink(words="bahis siteleri", address="x.com/compte")],
}
_OLD_PHP: dict[str, Any] = {"powered_by": "PHP/7.4.33"}


def _site(db: Session, owner: User, business_name: str, host: str, found_at: datetime, **facts: Any) -> SiteCareSite:
    """A site of the module read at ``found_at``, its home page healthy but for ``facts``; the core knows its business."""
    prospect = ProspectDB(
        user_id=owner.id,
        name=business_name,
        email=f"contact@{host}",
        category="paysagiste",
        source="manual",
        confidence=3,
    )
    db.add(prospect)
    db.flush()
    site = SiteCareSite(
        prospect_id=prospect.id,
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
        site_service.apply_reading(
            db, site, reading_of(host, read_at=found_at, **facts), owner_settings_service.get(db, owner.id)
        )
    )
    db.commit()
    return site


def _rows(lines: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """The business and the fact of each line."""
    return [(line["business_name"], line["fact"]) for line in lines]


@pytest.fixture
def three_sites(db: Session, owner: User) -> dict[str, SiteCareSite]:
    """A hacked site found that night, a site out of date found on Sunday, a hacked one found on Saturday."""
    return {
        "night": _site(db, owner, "Boulangerie Kerloch", "boulangerie-kerloch.test", _THAT_NIGHT, **_HACKED),
        "sunday": _site(db, owner, "Plomberie Guevel", "plomberie-guevel.test", _SUNDAY_AFTERNOON, **_OLD_PHP),
        "saturday": _site(db, owner, "Garage Lemoine", "garage-lemoine.test", _SATURDAY_MORNING, **_HACKED),
    }


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestToContact:
    def test_the_most_recent_come_first_under_the_day_they_were_found(
        self, db: Session, owner: User, three_sites: dict[str, SiteCareSite]
    ) -> None:
        page = site_list_views.to_contact(
            db,
            owner.id,
            owner_settings_service.get(db, owner.id),
            issue=ContactIssue.ALL,
            text=None,
            limit=30,
            offset=0,
            now=_MONDAY_NINE_IN_PARIS,
        )

        assert [(row.business_name, row.day_label) for row in page.rows] == [
            ("Boulangerie Kerloch", "Cette nuit"),
            ("Plomberie Guevel", "Dimanche 6 décembre"),
            ("Garage Lemoine", "Samedi 5 décembre"),
        ]
        assert page.rows[0].fact == "Liens cachés vers des sites de casino"
        assert page.rows[1].fact == "PHP 7.4, plus de correctif de sécurité depuis 2022"
        assert (page.matching_count, page.writing_label, page.empty_label) == (3, "Écrire aux 3 plus récents", None)

    def test_each_choice_of_the_selector_counts_its_own_sites(
        self, client: TestClient, auth_headers: dict[str, str], three_sites: dict[str, SiteCareSite]
    ) -> None:
        hacked = client.get(f"{_API}/to-contact?issue=hack", headers=auth_headers).json()
        outdated = client.get(f"{_API}/to-contact?issue=outdated", headers=auth_headers).json()

        assert [option["label"] for option in hacked["main_issues"]] == [
            "Tous les soucis (3)",
            "Sites piratés (2)",
            "Sites pas à jour (1)",
        ]
        assert hacked["precise_issues_label"] == "Plus précis"
        assert {option["key"]: option["label"] for option in hacked["precise_issues"]}["risk"] == "Version à risque (1)"
        assert (hacked["issue"], hacked["matching_count"]) == ("hack", 2)
        assert [row["business_name"] for row in hacked["rows"]] == ["Boulangerie Kerloch", "Garage Lemoine"]
        assert (outdated["matching_count"], outdated["writing_label"]) == (1, "Écrire au plus récent")
        assert [row["business_name"] for row in outdated["rows"]] == ["Plomberie Guevel"]

    def test_a_site_nobody_can_write_to_is_off_the_list(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        three_sites: dict[str, SiteCareSite],
    ) -> None:
        three_sites["night"].email = None
        db.get(ProspectDB, three_sites["saturday"].prospect_id).do_not_contact = True
        db.commit()
        client.post(
            f"{_SITES}/{three_sites['sunday'].id}/send",
            json={"send_at": (naive_utc_now() + timedelta(hours=20)).isoformat()},
            headers=auth_headers,
        )

        page = client.get(f"{_API}/to-contact", headers=auth_headers).json()

        assert (page["rows"], page["matching_count"]) == ([], 0)
        assert (page["writing_label"], page["empty_label"]) == (None, "Aucun site à contacter")
        assert page["main_issues"][0]["label"] == "Tous les soucis (0)"

    def test_words_narrow_the_list_and_take_the_button_away(
        self, client: TestClient, auth_headers: dict[str, str], three_sites: dict[str, SiteCareSite]
    ) -> None:
        found = client.get(f"{_API}/to-contact?q=guevel", headers=auth_headers).json()
        nothing = client.get(f"{_API}/to-contact?q=menuiserie", headers=auth_headers).json()

        assert ([row["business_name"] for row in found["rows"]], found["matching_count"]) == (["Plomberie Guevel"], 1)
        assert found["writing_label"] is None
        assert found["main_issues"][0]["label"] == "Tous les soucis (3)"
        assert (nothing["rows"], nothing["empty_label"]) == ([], "Aucun résultat")

    def test_a_software_and_its_version_narrow_the_list_to_the_sites_that_run_it(
        self, client: TestClient, auth_headers: dict[str, str], three_sites: dict[str, SiteCareSite]
    ) -> None:
        running_it = client.get(f"{_API}/to-contact?q=PHP 7.4", headers=auth_headers).json()
        running_another = client.get(f"{_API}/to-contact?q=php 8.2", headers=auth_headers).json()

        assert [row["business_name"] for row in running_it["rows"]] == ["Plomberie Guevel"]
        assert running_another["rows"] == []
        assert client.get(f"{_API}/to-contact?q=php7.4", headers=auth_headers).json()["matching_count"] == 1
        assert client.get(f"{_API}/to-contact?q=php", headers=auth_headers).json()["rows"] == []

    def test_the_count_of_each_tab_of_the_older_list_follows_the_filter(
        self, client: TestClient, auth_headers: dict[str, str], three_sites: dict[str, SiteCareSite]
    ) -> None:
        hacked = client.get(f"{_SITES}?kind=hack", headers=auth_headers).json()

        assert (hacked["tab_counts"]["to_write"], hacked["matching_count"]) == (2, 2)
        assert hacked["summary_line"] == "3 sites regardés de l’extérieur. 3 méritent un message, dont 2 sites piratés."


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestHome:
    def test_each_block_counts_its_sites_and_says_what_the_night_brought(
        self, db: Session, owner: User, three_sites: dict[str, SiteCareSite]
    ) -> None:
        home = site_list_views.home(db, owner.id, owner_settings_service.get(db, owner.id), now=_MONDAY_NINE_IN_PARIS)

        hacked, outdated, contacted = home.blocks
        assert (hacked.key, hacked.label, hacked.count_label) == ("hacked", "Sites piratés", "2")
        assert (hacked.pill.label, hacked.pill.tone) == ("+1 cette nuit", "neutral")
        assert [row.business_name for row in hacked.rows] == ["Boulangerie Kerloch", "Garage Lemoine"]
        assert hacked.writing_label == "Écrire aux 2 plus récents"
        assert (outdated.label, outdated.count_label, outdated.pill, outdated.writing_label) == (
            "Sites pas à jour",
            "1",
            None,
            None,
        )
        assert (contacted.label, contacted.count_label, contacted.pill, contacted.rows) == ("Contactés", "0", None, [])
        assert home.night_note is None

    def test_the_contacted_block_tells_the_best_news_and_the_latest_lines(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        three_sites: dict[str, SiteCareSite],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{three_sites['sunday'].id}/send", json={}, headers=auth_headers)
        client.post(
            f"{_SITES}/{three_sites['saturday'].id}/send",
            json={"send_at": (naive_utc_now() + timedelta(hours=20)).isoformat()},
            headers=auth_headers,
        )

        planned = client.get(f"{_API}/home", headers=auth_headers).json()["blocks"][2]
        db.refresh(three_sites["sunday"])
        three_sites["sunday"].page_last_opened_at = naive_utc_now()
        db.commit()
        opened = client.get(f"{_API}/home", headers=auth_headers).json()["blocks"][2]

        assert (planned["count_label"], planned["pill"]) == ("2", {"label": "1 programmé", "tone": "neutral"})
        assert [row["business_name"] for row in planned["rows"]] == ["Garage Lemoine", "Plomberie Guevel"]
        assert planned["rows"][0]["fact"].startswith("Programmé pour ")
        assert planned["rows"][1]["fact"].startswith("Envoyé ")
        assert opened["rows"][0]["fact"].startswith("A ouvert le lien ")
        assert client.get(f"{_API}/home", headers=auth_headers).json()["blocks"][0]["count_label"] == "1"

    def test_the_clients_come_back_with_the_first_client(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        three_sites: dict[str, SiteCareSite],
    ) -> None:
        without_client = client.get(f"{_API}/home", headers=auth_headers).json()
        db.add(SiteCarePlan(user_id=owner.id, site_id=three_sites["sunday"].id, monthly_price_cents=10000))
        db.commit()

        with_client = client.get(f"{_API}/home", headers=auth_headers).json()

        assert [block["key"] for block in without_client["blocks"]] == ["hacked", "outdated", "contacted"]
        assert [block["key"] for block in with_client["blocks"]] == ["hacked", "outdated", "contacted", "care"]
        assert (with_client["blocks"][3]["label"], with_client["blocks"][3]["count_label"]) == ("Clients en suivi", "1")

    def test_a_figure_keeps_its_thousands_apart(self) -> None:
        assert (Counts.label(48), Counts.label(2426)) == ("48", "2 426")
        assert (Counts.plural(1, "programmé", "programmés"), Counts.plural(3, "programmé", "programmés")) == (
            "1 programmé",
            "3 programmés",
        )

    def test_a_day_is_said_the_way_a_line_reads_it(self) -> None:
        assert OwnerClock.past_moment(_THAT_NIGHT, _MONDAY_NINE_IN_PARIS) == "cette nuit à 2 h 14"
        assert OwnerClock.past_moment(_SUNDAY_AFTERNOON, _MONDAY_NINE_IN_PARIS) == "hier à 15 h"
        assert OwnerClock.past_moment(_SATURDAY_MORNING, _MONDAY_NINE_IN_PARIS) == "samedi à 9 h"
        assert OwnerClock.past_moment(datetime(2026, 11, 28, 8, 0), _MONDAY_NINE_IN_PARIS) == "le 28 novembre"
        assert OwnerClock.found_day(datetime(2026, 12, 7, 7, 30), _MONDAY_NINE_IN_PARIS) == "Aujourd’hui"


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestEmailsWrittenInARow:
    def test_the_most_recent_sites_an_email_can_leave_for_ten_at_most(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        for number in range(12):
            _site(
                db,
                owner,
                f"Menuiserie Tanguy {number}",
                f"menuiserie-tanguy-{number}.test",
                _SATURDAY_MORNING + timedelta(minutes=number),
                **_OLD_PHP,
            )

        batch = client.get(f"{_API}/writing-batch?issue=outdated", headers=auth_headers).json()
        page = client.get(f"{_API}/to-contact?issue=outdated", headers=auth_headers).json()

        assert [row["business_name"] for row in batch["rows"]] == [
            f"Menuiserie Tanguy {number}" for number in range(11, 1, -1)
        ]
        assert page["writing_label"] == "Écrire aux 10 plus récents"

    def test_the_sites_the_assistant_picked_keep_their_order_without_those_already_written_to(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        three_sites: dict[str, SiteCareSite],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{three_sites['sunday'].id}/send", json={}, headers=auth_headers)
        picked: list[int] = [three_sites["saturday"].id, three_sites["sunday"].id, three_sites["night"].id]

        batch = client.post(f"{_API}/writing-batch", json={"site_ids": picked}, headers=auth_headers).json()

        assert [row["business_name"] for row in batch["rows"]] == ["Garage Lemoine", "Boulangerie Kerloch"]


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestContacted:
    def test_the_sites_are_grouped_by_where_they_stand(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        three_sites: dict[str, SiteCareSite],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        assert client.get(f"{_API}/contacted", headers=auth_headers).json() == {
            "groups": [],
            "empty_label": "Aucun mail parti pour l’instant",
        }
        client.post(f"{_SITES}/{three_sites['sunday'].id}/send", json={}, headers=auth_headers)
        client.post(f"{_SITES}/{three_sites['saturday'].id}/send", json={}, headers=auth_headers)
        client.post(
            f"{_SITES}/{three_sites['night'].id}/send",
            json={"send_at": (naive_utc_now() + timedelta(hours=20)).isoformat()},
            headers=auth_headers,
        )
        db.refresh(three_sites["sunday"])
        db.refresh(three_sites["saturday"])
        three_sites["sunday"].page_last_opened_at = naive_utc_now()
        db.get(EmailLog, three_sites["saturday"].last_email_log_id).bounced_at = naive_utc_now()
        db.commit()

        groups = client.get(f"{_API}/contacted", headers=auth_headers).json()["groups"]

        assert [(group["key"], group["label"]) for group in groups] == [
            ("scheduled", "Programmés · 1"),
            ("opened", "Ont ouvert le lien · 1"),
            ("bounced", "Adresse en erreur · 1"),
        ]
        assert [[row["business_name"] for row in group["rows"]] for group in groups] == [
            ["Boulangerie Kerloch"],
            ["Plomberie Guevel"],
            ["Garage Lemoine"],
        ]
        assert [(group["shown_count"], group["more_label"]) for group in groups] == [(1, None)] * 3

    def test_a_long_group_says_how_many_lines_wait(self, db: Session, owner: User) -> None:
        for number in range(7):
            site = _site(
                db, owner, f"Cycles Morvan {number}", f"cycles-morvan-{number}.test", _SATURDAY_MORNING, **_OLD_PHP
            )
            site.written_at = _SUNDAY_AFTERNOON
        db.commit()

        (group,) = site_list_views.contacted(db, owner.id, now=_MONDAY_NINE_IN_PARIS).groups

        assert (group.label, group.shown_count, group.more_label) == ("Pas encore ouvert · 7", 5, "et 2 autres")
        assert group.rows[0].fact == "Hier à 15 h"


@pytest.fixture
def written_follow_ups(monkeypatch: pytest.MonkeyPatch) -> list[ProspectEmailBrief]:
    """The core's writer hands an email at once; the briefs it was given are returned."""
    briefs: list[ProspectEmailBrief] = []

    async def write(
        _self: ProspectEmailWriter, brief: ProspectEmailBrief, on_progress: ProspectEmailProgressListener | None = None
    ) -> ProspectEmailWriting:
        briefs.append(brief)
        return ProspectEmailWriting(
            email=WrittenProspectEmail(subject="Un autre objet", paragraphs=["Bonjour,", "Je reviens vers vous."]),
            is_written_by_model=True,
        )

    monkeypatch.setattr(ProspectEmailWriter, "write", write)
    return briefs


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestSheetAndFollowUp:
    def test_a_site_to_contact_says_what_was_seen_and_what_is_offered(
        self, client: TestClient, auth_headers: dict[str, str], three_sites: dict[str, SiteCareSite]
    ) -> None:
        sheet = client.get(f"{_SITES}/{three_sites['sunday'].id}", headers=auth_headers).json()

        assert (sheet["stage"], sheet["place_label"]) == ("to_contact", "Paysagiste · Reims")
        assert sheet["title"] == "PHP 7.4, plus de correctif de sécurité depuis 2022"
        assert (sheet["offer_label"], sheet["price_label"]) == ("Passage à une version de PHP suivie", "190 €")
        assert (sheet["timeline"], sheet["mails"], sheet["can_follow_up"]) == ([], [], False)

    def test_a_planned_email_shows_as_it_will_leave(
        self, client: TestClient, auth_headers: dict[str, str], three_sites: dict[str, SiteCareSite]
    ) -> None:
        sheet = client.post(
            f"{_SITES}/{three_sites['sunday'].id}/send",
            json={
                "subject": "Votre site",
                "body": "Bonjour,\n\nTexte relu.",
                "send_at": (naive_utc_now() + timedelta(hours=20)).isoformat(),
            },
            headers=auth_headers,
        ).json()

        assert sheet["stage"] == "scheduled"
        assert [(step["label"], step["state"]) for step in sheet["timeline"]] == [("Mail programmé", "waiting")]
        assert sheet["mails"] == [
            {
                "kind": "first",
                "label": None,
                "recipient_email": "contact@plomberie-guevel.test",
                "subject": "Votre site",
                "body": "Bonjour,\n\nTexte relu.",
            }
        ]

    def test_a_contacted_site_tells_what_became_of_its_email_then_takes_one_follow_up(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        three_sites: dict[str, SiteCareSite],
        sender_configured: list[dict[str, Any]],
        written_follow_ups: list[ProspectEmailBrief],
    ) -> None:
        site_path: str = f"{_SITES}/{three_sites['sunday'].id}"
        sent = client.post(
            f"{site_path}/send", json={"subject": "Votre site", "body": "Bonjour,\n\nTexte relu."}, headers=auth_headers
        ).json()
        db.refresh(three_sites["sunday"])
        three_sites["sunday"].page_last_opened_at = naive_utc_now()
        db.commit()
        opened = client.get(site_path, headers=auth_headers).json()

        stream = client.post(f"{site_path}/follow-up/draft/stream", json={}, headers=auth_headers)
        followed = client.post(
            f"{site_path}/follow-up/send",
            json={"subject": "Re : Votre site", "body": "Bonjour,\n\nJe reviens vers vous."},
            headers=auth_headers,
        )
        again = client.post(
            f"{site_path}/follow-up/send", json={"subject": "Re : Votre site", "body": "Bonjour,"}, headers=auth_headers
        )

        assert (sent["stage"], sent["can_follow_up"]) == ("contacted", True)
        assert [(step["label"], step["state"]) for step in sent["timeline"]] == [
            ("Mail envoyé", "done"),
            ("Pas encore ouvert", "waiting"),
        ]
        assert sent["mails"][0]["body"] == "Bonjour,\n\nTexte relu."
        assert [(step["label"], step["state"]) for step in opened["timeline"]] == [
            ("Mail envoyé", "done"),
            ("Lien ouvert", "done"),
            ("Pas encore de réponse", "waiting"),
        ]
        assert stream.status_code == 200 and '"subject":"Re : Votre site"' in stream.text.replace('": "', '":"')
        assert "Son objet : « Votre site »" in "\n".join(written_follow_ups[0].facts)
        assert followed.status_code == 200, followed.text
        assert [step["label"] for step in followed.json()["timeline"]] == [
            "Mail envoyé",
            "Lien ouvert",
            "Relance envoyée",
            "Pas encore de réponse",
        ]
        assert [(mail["kind"], mail["label"], mail["subject"]) for mail in followed.json()["mails"]] == [
            ("first", None, "Votre site"),
            ("followup", "Relance", "Re : Votre site"),
        ]
        assert followed.json()["can_follow_up"] is False
        assert [message["kind_label"] for message in followed.json()["sent_messages"]] == ["Relance", "Premier message"]
        assert again.status_code == 409 and again.json()["detail"] == "Une relance est déjà partie pour ce site."
        assert [payload["subject"] for payload in sender_configured] == ["Votre site", "Re : Votre site"]
        contacted = client.get(f"{_API}/contacted", headers=auth_headers).json()["groups"][0]
        assert contacted["rows"][0]["fact"].endswith(" · relancé")

    def test_a_site_that_answered_without_opening_its_link_waits_for_nothing_more(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        three_sites: dict[str, SiteCareSite],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        site_path: str = f"{_SITES}/{three_sites['sunday'].id}"
        client.post(f"{site_path}/send", json={}, headers=auth_headers)
        db.refresh(three_sites["sunday"])
        db.get(EmailLog, three_sites["sunday"].last_email_log_id).replied_at = naive_utc_now()
        db.commit()

        answered = client.get(site_path, headers=auth_headers).json()

        assert [(step["label"], step["state"]) for step in answered["timeline"]] == [
            ("Mail envoyé", "done"),
            ("A répondu", "done"),
        ]

    def test_a_planned_follow_up_leaves_through_the_module_then_is_called_off_no_more(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        three_sites: dict[str, SiteCareSite],
        site_care_module_installed: SiteCareModule,
        sender_configured: list[dict[str, Any]],
    ) -> None:
        site_path: str = f"{_SITES}/{three_sites['sunday'].id}"
        client.post(f"{site_path}/send", json={}, headers=auth_headers)
        planned = client.post(
            f"{site_path}/follow-up/send",
            json={
                "subject": "Re : Votre site",
                "body": "Bonjour,\n\nJe reviens vers vous.",
                "send_at": (naive_utc_now() + timedelta(hours=20)).isoformat(),
            },
            headers=auth_headers,
        ).json()
        cancelled = client.delete(f"{site_path}/follow-up/scheduled", headers=auth_headers).json()

        sent_label: str = asyncio.run(
            site_care_module_installed.send_scheduled_email(
                db,
                user_id=owner.id,
                record_key=f"{three_sites['sunday'].id}:follow-up",
                subject="Re : Votre site",
                body="Bonjour,\n\nJe reviens vers vous.",
            )
        )

        assert planned["scheduled_follow_up_label"] is not None and planned["can_follow_up"] is False
        assert [step["label"] for step in planned["timeline"]][-1] == "Relance programmée"
        assert planned["mails"][1]["label"] == "Relance"
        assert (cancelled["scheduled_follow_up_label"], cancelled["can_follow_up"]) == (None, True)
        assert sent_label == "Relance envoyée à contact@plomberie-guevel.test"
        with pytest.raises(ModuleEmailRefusal, match="Une relance est déjà partie"):
            asyncio.run(
                site_care_module_installed.send_scheduled_email(
                    db,
                    user_id=owner.id,
                    record_key=f"{three_sites['sunday'].id}:follow-up",
                    subject="Re : Votre site",
                    body="Bonjour,",
                )
            )
        assert db.query(ScheduledEmail).filter(ScheduledEmail.status == "pending").count() == 0

    def test_a_follow_up_keeps_the_sender_identification_the_law_of_its_recipient_wants(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        three_sites: dict[str, SiteCareSite],
        sender_configured: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        site_path: str = f"{_SITES}/{three_sites['sunday'].id}"
        client.post(f"{site_path}/send", json={}, headers=auth_headers)
        monkeypatch.setattr(
            EmailSendingService,
            "sender_identification_refusal",
            lambda _service, _user_id, _prospect_id: "Ajoutez votre adresse postale à votre profil.",
        )

        refused = client.post(
            f"{site_path}/follow-up/send",
            json={"subject": "Re : Votre site", "body": "Bonjour,\n\nJe reviens vers vous."},
            headers=auth_headers,
        )

        assert refused.status_code == 409
        assert refused.json()["detail"] == "Ajoutez votre adresse postale à votre profil."
        assert len(sender_configured) == 1

    def test_no_follow_up_before_a_first_email(
        self, client: TestClient, auth_headers: dict[str, str], three_sites: dict[str, SiteCareSite]
    ) -> None:
        refused = client.post(
            f"{_SITES}/{three_sites['sunday'].id}/follow-up/send",
            json={"subject": "Re : Votre site", "body": "Bonjour,"},
            headers=auth_headers,
        )

        assert refused.status_code == 409
        assert refused.json()["detail"] == "Aucun mail n’est encore parti pour ce site."


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestProof:
    def test_no_email_with_the_page_of_a_hacked_site_leaves_without_its_photograph(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        three_sites: dict[str, SiteCareSite],
        sender_configured: list[dict[str, Any]],
        proof_photographs: dict[str, Any],
    ) -> None:
        site_path: str = f"{_SITES}/{three_sites['night'].id}"
        proof_photographs["photograph"] = None

        refused = client.post(f"{site_path}/send", json={"with_page_link": True}, headers=auth_headers)
        without_the_page = client.post(f"{site_path}/send", json={"with_page_link": False}, headers=auth_headers)

        assert refused.status_code == 409
        assert (
            refused.json()["detail"] == "La photo de la preuve n’a pas pu être prise. Relisez le site, puis réessayez."
        )
        assert proof_photographs["asked"] == [f"site-{three_sites['night'].id}"]
        assert without_the_page.status_code == 200 and len(sender_configured) == 1

    def test_the_photograph_is_taken_on_the_spot_then_the_email_leaves(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        three_sites: dict[str, SiteCareSite],
        sender_configured: list[dict[str, Any]],
        proof_photographs: dict[str, Any],
    ) -> None:
        hacked = client.post(
            f"{_SITES}/{three_sites['night'].id}/send", json={"with_page_link": True}, headers=auth_headers
        )
        outdated = client.post(
            f"{_SITES}/{three_sites['sunday'].id}/send", json={"with_page_link": True}, headers=auth_headers
        )

        assert (hacked.status_code, outdated.status_code) == (200, 200)
        assert proof_photographs["asked"] == [f"site-{three_sites['night'].id}"]
        assert len(sender_configured) == 2

    def test_a_planned_email_has_its_photograph_taken_ahead(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        three_sites: dict[str, SiteCareSite],
        proof_photographs: dict[str, Any],
    ) -> None:
        client.post(
            f"{_SITES}/{three_sites['night'].id}/send",
            json={"with_page_link": True, "send_at": (naive_utc_now() + timedelta(hours=20)).isoformat()},
            headers=auth_headers,
        )

        assert proof_photographs["started"] == [f"site-{three_sites['night'].id}"]

    def test_the_photographs_taken_for_an_email_show_the_post_a_hack_published(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        sender_configured: list[dict[str, Any]],
        proof_photographs: dict[str, Any],
    ) -> None:
        sent_now, planned = (
            _site(
                db,
                owner,
                business_name,
                host,
                _THAT_NIGHT,
                hack_signs=[
                    HackSign(kind=HackSignKind.SPAM_POSTS.value, details=[f"« Casinos » → https://{host}/casinos/"])
                ],
            )
            for business_name, host in (
                ("Jardins Guillot", "jardins-guillot.test"),
                ("Élagage Renaud", "elagage-renaud.test"),
            )
        )

        client.post(f"{_SITES}/{sent_now.id}/send", json={"with_page_link": True}, headers=auth_headers)
        client.post(
            f"{_SITES}/{planned.id}/send",
            json={"with_page_link": True, "send_at": (naive_utc_now() + timedelta(hours=20)).isoformat()},
            headers=auth_headers,
        )

        assert len(sender_configured) == 1
        assert proof_photographs["pages"] == [
            "https://jardins-guillot.test/casinos/",
            "https://elagage-renaud.test/casinos/",
        ]

    def test_the_sheet_shows_the_photograph_with_the_day_it_was_taken(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        three_sites: dict[str, SiteCareSite],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        async def page_screenshots(_self: Any, _db: Session, **_case: Any) -> NotificationScreenshotsOut:
            return NotificationScreenshotsOut(
                status="ready",
                items=[
                    NotificationScreenshotOut(
                        view="desktop", label="Sur ordinateur", url="https://photos.example/a.png"
                    ),
                    NotificationScreenshotOut(
                        view="problem",
                        label="Ce qui est caché dans la page d’accueil",
                        url="https://photos.example/b.png",
                        full_url="https://photos.example/b-full.png",
                    ),
                ],
                taken_at=datetime(2026, 11, 20, 1, 14),
            )

        monkeypatch.setattr(CaseScreenshotsService, "page_screenshots", page_screenshots)

        hacked = client.get(f"{_SITES}/{three_sites['night'].id}/proof", headers=auth_headers).json()
        outdated = client.get(f"{_SITES}/{three_sites['sunday'].id}/proof", headers=auth_headers).json()

        assert hacked == {
            "status": "ready",
            "title": "Ce qui est caché dans la page d’accueil",
            "url": "https://photos.example/b.png",
            "full_url": "https://photos.example/b-full.png",
            "caption": "Photo prise le 20 novembre",
        }
        assert outdated["status"] == "none"


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestDayASiteWasFound:
    def test_a_site_is_dated_again_the_day_it_is_found_hacked_or_takes_an_address(
        self, db: Session, owner: User
    ) -> None:
        site = _site(db, owner, "Optique Dupre", "optique-dupre.test", _SATURDAY_MORNING, **_OLD_PHP)
        settings = owner_settings_service.get(db, owner.id)

        asyncio.run(
            site_service.apply_reading(
                db, site, reading_of("optique-dupre.test", read_at=_SUNDAY_AFTERNOON, **_OLD_PHP), settings
            )
        )
        same_day = site.found_at
        asyncio.run(
            site_service.apply_reading(
                db, site, reading_of("optique-dupre.test", read_at=_THAT_NIGHT, **_OLD_PHP, **_HACKED), settings
            )
        )

        assert (same_day, site.found_at) == (_SATURDAY_MORNING, _THAT_NIGHT)

    def test_the_sites_of_before_are_dated_by_their_arrival_or_by_the_day_they_were_found_hacked(
        self, tmp_path: Path
    ) -> None:
        engine = create_engine(f"sqlite:///{tmp_path / 'before.db'}")
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE site_care_sites (id INTEGER PRIMARY KEY, created_at DATETIME)"))
            connection.execute(
                text(
                    "CREATE TABLE site_care_watch_events "
                    "(id INTEGER PRIMARY KEY, site_id INTEGER, kind VARCHAR(16), created_at DATETIME)"
                )
            )
            connection.execute(text("CREATE TABLE site_care_sent_messages (id INTEGER PRIMARY KEY)"))
            connection.execute(
                text(
                    "INSERT INTO site_care_sites (id, created_at) VALUES "
                    "(1, '2026-11-12 10:00:00'), (2, '2026-11-12 10:00:00')"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO site_care_watch_events (site_id, kind, created_at) VALUES "
                    "(2, 'hacked', '2026-11-30 02:00:00'), (2, 'worse', '2026-12-02 02:00:00')"
                )
            )

        for migration in (add_site_care_found_at, add_site_care_sent_message_body):
            migration.run_migration(engine)
            migration.run_migration(engine)

        with engine.connect() as connection:
            assert [
                str(found_at)[:19]
                for (found_at,) in connection.execute(text("SELECT found_at FROM site_care_sites ORDER BY id"))
            ] == ["2026-11-12 10:00:00", "2026-11-30 02:00:00"]
        assert "body_text" in {column["name"] for column in inspect(engine).get_columns("site_care_sent_messages")}
        assert "ix_site_care_sites_found_at" in {
            index["name"] for index in inspect(engine).get_indexes("site_care_sites")
        }
