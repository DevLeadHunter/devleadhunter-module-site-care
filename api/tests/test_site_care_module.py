"""The module as the core runs it: its switch, a search, the list, a sheet, the message that leaves, the page."""

from __future__ import annotations

import asyncio
import tomllib
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import CHECK_DAY, reading_of
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.product_modules.contract import ENTRY_POINT_GROUP, ModuleEmailRefusal
from core.product_modules.notification_detail import ProspectEmailBrief, WrittenProspectEmail
from enums.email_status import EmailStatus
from enums.prospect_search import CandidateRejectReason, CandidateStatus
from enums.scheduled_email_status import ScheduledEmailStatus
from migrations.run_migrations import _all_migrations
from models.email_log import EmailLog
from models.email_reply import EmailReply
from models.prospect_db import ProspectDB
from models.prospect_search import ProspectSearch
from models.prospect_search_candidate import ProspectSearchCandidate
from models.scheduled_email import ScheduledEmail
from models.user import User
from schemas.notification import DemoEventIn, NotificationScreenshotsOut
from services.case_screenshots_service import CaseScreenshotsService
from services.module_assistant_engine import ModuleAssistantEngine
from services.product_module_service import product_module_service
from services.prospect_email_writer import (
    ProspectEmailProgress,
    ProspectEmailProgressListener,
    ProspectEmailWriter,
    ProspectEmailWriting,
)

from devleadhunter_site_care.catalog import HackSignKind, PointKey, PointState
from devleadhunter_site_care.migrations import add_site_care_page_last_opened_at
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.models.watch_event import SiteCareWatchEvent
from devleadhunter_site_care.module import SiteCareModule
from devleadhunter_site_care.services import owner_settings_service as owner_settings_service_module
from devleadhunter_site_care.services.assistant_service import AssistantService
from devleadhunter_site_care.services.email_away_from_site import EmailAwayFromSite
from devleadhunter_site_care.services.hack_judge import ExpectedBusiness
from devleadhunter_site_care.services.search_service import search_service
from devleadhunter_site_care.services.send_service import SendService
from devleadhunter_site_care.services.site_email_requests import FirstEmailEssentials
from devleadhunter_site_care.services.site_hack_signs import HackSignReader
from devleadhunter_site_care.services.site_reader import HackSign, HiddenGamblingLink, SiteReader, SiteReading
from devleadhunter_site_care.services.watch_service import watch_service
from devleadhunter_site_care.services.worker import site_care_worker

_API_ROOT = Path(__file__).resolve().parents[1]
_SITES = "/api/v1/site-care/sites"


def _candidate(db: Session, owner: User, search: ProspectSearch, name: str, host: str, **fields: Any) -> int:
    """A business the core's search discarded because it has a website."""
    row = ProspectSearchCandidate(
        search_id=search.id,
        user_id=owner.id,
        trade="paysagiste",
        origin="google",
        name=name,
        city="Reims",
        country="FR",
        phone="02 99 00 00 00",
        website=f"https://www.{host}/",
        website_status="live",
        status=CandidateStatus.REJECTED.value,
        reject_reason=CandidateRejectReason.HAS_WEBSITE.value,
        **fields,
    )
    db.add(row)
    db.commit()
    return row.id


@pytest.fixture
def core_search(db: Session, owner: User) -> ProspectSearch:
    """A finished search of the websites module, whose discarded businesses feed this module."""
    search = ProspectSearch(user_id=owner.id, trades=["paysagiste"], status="completed")
    db.add(search)
    db.commit()
    return search


@pytest.fixture
def readings(monkeypatch: pytest.MonkeyPatch, emails_found_on_sites: dict[str, str]) -> dict[str, SiteReading]:
    """What each site answers when it is read; a host missing here is a healthy site."""
    by_host: dict[str, SiteReading] = {}

    async def read(_self: SiteReader, website: str) -> SiteReading:
        host = website.split("//")[-1].strip("/")
        bare_host = host.removeprefix("www.")
        return by_host.get(bare_host, reading_of(bare_host))

    monkeypatch.setattr(SiteReader, "read", read)
    return by_host


def _run_search(client: TestClient, headers: dict[str, str], **body: Any) -> dict[str, Any]:
    """Launch a search and let the background loop finish it."""
    created = client.post("/api/v1/site-care/searches", json=body, headers=headers)
    assert created.status_code == 200, created.text
    for _ in range(20):
        if not asyncio.run(search_service.run_next_batch()):
            break
    return client.get("/api/v1/site-care/searches/current", headers=headers).json()


class TestIdentity:
    def test_the_module_ships_switched_off(self, db: Session) -> None:
        assert (SiteCareModule.key, SiteCareModule.label) == ("site-care", "Entretien de sites")
        assert SiteCareModule.enabled_by_default is False
        assert product_module_service.is_enabled(db, "site-care") is False

    def test_its_entry_point_names_the_module_class(self) -> None:
        project = tomllib.loads((_API_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]

        assert project["entry-points"][ENTRY_POINT_GROUP] == {
            "site-care": "devleadhunter_site_care.module:SiteCareModule"
        }

    def test_its_migration_runs_after_the_core_s(self, site_care_module_installed: SiteCareModule) -> None:
        assert ("add_site_care_tables", "devleadhunter_site_care.migrations.add_site_care_tables") in _all_migrations()

    def test_its_routes_are_closed_while_it_is_switched_off(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = client.get(_SITES, headers=auth_headers)

        assert (response.status_code, response.json()) == (404, {"detail": "Module désactivé"})

    def test_its_routes_ask_for_the_connected_user(
        self, client: TestClient, site_care_module_switched_on: SiteCareModule
    ) -> None:
        assert client.get(_SITES).status_code in (401, 403)

    def test_the_core_runs_its_worker(self, site_care_module_installed: SiteCareModule) -> None:
        assert site_care_module_installed.background_loops() == [site_care_worker.run_forever]


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestSearch:
    def test_the_options_count_what_the_base_holds(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User, core_search: ProspectSearch
    ) -> None:
        _candidate(db, owner, core_search, "Jardins Guillot", "jardins-guillot.test")
        _candidate(db, owner, core_search, "Jardins Imbert", "jardins-imbert.test")

        options = client.get("/api/v1/site-care/search-options", headers=auth_headers).json()

        assert options["countries"] == [{"code": "FR", "label": "France", "available_count": 2}]
        assert options["trades"] == [{"key": "paysagiste", "label": "Paysagiste", "available_by_country": {"FR": 2}}]

    def test_a_search_brings_the_discarded_businesses_in_with_their_check(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        _candidate(db, owner, core_search, "Jardins Guillot", "jardins-guillot.test")
        _candidate(db, owner, core_search, "Jardins Imbert", "jardins-imbert.test")
        _candidate(db, owner, core_search, "Jardins Hubert", "jardins-hubert.test")
        readings["jardins-guillot.test"] = reading_of("jardins-guillot.test", powered_by="PHP/7.4.33")
        readings["jardins-hubert.test"] = SiteReading(
            host="jardins-hubert.test", read_at=CHECK_DAY, error="ConnectError"
        )

        search = _run_search(client, auth_headers, trades=["paysagiste"], country="FR", cities=[], count=10)
        listing = client.get(_SITES, headers=auth_headers).json()

        assert (search["status"], search["imported_count"]) == ("completed", 3)
        assert search["note"].startswith("La base n’avait que 3 entreprises")
        assert listing["counts"] == {"total": 3, "with_email": 2, "to_fix": 1, "written": 0}
        assert listing["tab_counts"] == {
            "to_write": 1,
            "written": 0,
            "no_email": 0,
            "nothing": 1,
            "review": 1,
            "all": 3,
        }
        assert [site["business_name"] for site in listing["sites"]] == ["Jardins Guillot"]
        assert listing["summary_line"] == "3 sites regardés de l’extérieur. 1 mérite un message."
        assert listing["writing_queue_label"] == "Traiter le site à écrire"
        assert listing["sites"][0]["lead"] == {
            "kind": "risk",
            "kind_label": "Version à risque",
            "tone": "amber",
            "tech": "PHP 7.4",
            "sentence": "Plus de correctif de sécurité depuis 2022",
        }
        assert listing["sites"][0]["state"] == {"key": "to_write", "label": "À écrire", "tone": "ink"}
        assert listing["sites"][0]["email"] == "contact@jardins-guillot.test"
        assert listing["sites"][0]["price_label"] == "190 €"

    def test_a_network_s_site_and_a_platform_page_are_left_out(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        _candidate(db, owner, core_search, "Jardins Guillot", "jardins-guillot.test")
        row_id = _candidate(db, owner, core_search, "Jardins Noël", "facebook.com")
        db.get(ProspectSearchCandidate, row_id).website = "https://www.facebook.com/jardinsnoel"
        db.commit()

        search = _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)

        assert search["imported_count"] == 1

    def test_an_email_address_or_a_mailbox_provider_given_as_the_site_is_left_out(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        _candidate(db, owner, core_search, "Jardins Guillot", "jardins-guillot.test")
        mailbox_written_as_site_id = _candidate(db, owner, core_search, "Jardins Noël", "orange.fr")
        db.get(ProspectSearchCandidate, mailbox_written_as_site_id).website = "https://jardins.noel@orange.fr"
        db.commit()
        _candidate(db, owner, core_search, "Jardins Imbert", "wanadoo.fr")

        search = _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
        listing = client.get(f"{_SITES}?tab=all", headers=auth_headers).json()

        assert search["imported_count"] == 1
        assert [site["domain"] for site in listing["sites"]] == ["jardins-guillot.test"]

    def test_a_network_s_page_for_one_outlet_is_left_out(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        _candidate(db, owner, core_search, "Jardins Guillot", "jardins-guillot.test")
        outlet_page_id = _candidate(db, owner, core_search, "Réseau Jardins Reims", "reseau-jardins.test")
        db.get(ProspectSearchCandidate, outlet_page_id).website = "https://www.reseau-jardins.test/agences/reims/"
        db.commit()

        search = _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
        listing = client.get(f"{_SITES}?tab=all", headers=auth_headers).json()

        assert search["imported_count"] == 1
        assert [site["domain"] for site in listing["sites"]] == ["jardins-guillot.test"]

    def test_a_business_already_in_the_module_is_never_brought_twice(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        _candidate(db, owner, core_search, "Jardins Guillot", "jardins-guillot.test")
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)

        second = _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)

        assert (second["imported_count"], second["note"]) == (0, "Aucune entreprise disponible pour ces critères.")

    def test_a_second_search_waits_for_the_first(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        client.post("/api/v1/site-care/searches", json={"count": 5}, headers=auth_headers)

        refused = client.post("/api/v1/site-care/searches", json={"count": 5}, headers=auth_headers)

        assert refused.status_code == 409 and "tourne déjà" in refused.json()["detail"]


@pytest.fixture
def site_to_write(
    client: TestClient,
    auth_headers: dict[str, str],
    db: Session,
    owner: User,
    core_search: ProspectSearch,
    readings: dict[str, SiteReading],
) -> dict[str, Any]:
    """The sheet of a site whose PHP is no longer fixed, with an email address."""
    _candidate(db, owner, core_search, "Jardins Guillot", "jardins-guillot.test")
    readings["jardins-guillot.test"] = reading_of("jardins-guillot.test", powered_by="PHP/7.4.33", has_dmarc=False)
    _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
    site_id = client.get(_SITES, headers=auth_headers).json()["sites"][0]["id"]
    return client.get(f"{_SITES}/{site_id}", headers=auth_headers).json()


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestSheet:
    def test_the_sheet_sorts_what_was_seen_and_writes_the_message(self, site_to_write: dict[str, Any]) -> None:
        assert [point["kind_label"] for point in site_to_write["fixes"]] == ["Version à risque"]
        assert [point["kind_label"] for point in site_to_write["watches"]] == ["E-mails"]
        assert site_to_write["also"] == "Aussi : e-mails"
        assert site_to_write["good_line"].startswith("10 points sont bons : le cadenas,")
        assert len(site_to_write["good_points"]) == 10
        assert site_to_write["good_points"][:2] == ["Le cadenas", "Le logiciel du site"]
        assert site_to_write["price_label"] == "190 €"
        assert site_to_write["email_source_label"] == "Trouvée sur son site"
        assert [point["tone"] for point in site_to_write["fixes"] + site_to_write["watches"]] == ["amber", "neutral"]
        assert site_to_write["offer"] == [{"label": "Passage à une version de PHP suivie", "price_label": "190 €"}]
        assert site_to_write["monthly_label"] == "100 € par mois"
        assert site_to_write["message"]["subject"] == "La version de PHP de votre site"
        assert site_to_write["page_url"].endswith(f"/bilan/{site_to_write['page_url'].rsplit('/', 1)[-1]}")
        assert site_to_write["page_url"] in site_to_write["message"]["paragraphs_with_link"][3]
        assert (site_to_write["can_send"], site_to_write["send_refusal"]) == (True, None)

    def test_the_first_message_leaves_through_the_core_and_makes_a_prospect(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert sent.status_code == 200, sent.text
        sheet = sent.json()
        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        prospect = db.get(ProspectDB, site.prospect_id)
        log = db.get(EmailLog, site.last_email_log_id)
        assert len(sender_configured) == 1
        assert sender_configured[0]["to_email"] == "contact@jardins-guillot.test"
        assert "PHP 7.4" in sender_configured[0]["html_body"]
        assert (prospect.name, prospect.email, prospect.contacted_by_module) == (
            "Jardins Guillot",
            "contact@jardins-guillot.test",
            "site-care",
        )
        assert (log.prospect_id, log.subject) == (prospect.id, "La version de PHP de votre site")
        assert sheet["tab"] == "written" and sheet["state"]["key"] == "written"
        assert (sheet["can_send"], sheet["send_refusal"].startswith("Déjà écrit le")) == (False, True)
        assert [message["kind_label"] for message in sheet["sent_messages"]] == ["Premier message"]

    def test_a_second_message_is_refused(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        again = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert again.status_code == 409 and again.json()["detail"].startswith("Déjà écrit le")
        assert len(sender_configured) == 1

    @pytest.fixture
    def bounces_told(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        """What the check of the bounces hands to the core's notifications, instead of a real push."""
        from services.notification_service import NotificationService

        told: list[dict[str, Any]] = []

        async def notify(_self: NotificationService, **notification: Any) -> None:
            told.append(notification)

        monkeypatch.setattr(NotificationService, "notify_module_event", notify)
        return told

    @staticmethod
    def _bounce_last_email(db: Session, site_id: int, **columns: Any) -> SiteCareSite:
        """The site, its last email refused by its address as the core records it, a minute ago unless told."""
        site = db.get(SiteCareSite, site_id)
        db.refresh(site)
        log = db.get(EmailLog, site.last_email_log_id)
        bounce: dict[str, Any] = {
            "status": EmailStatus.BOUNCED.value,
            "bounced_at": naive_utc_now() - timedelta(minutes=1),
        }
        for column, value in (bounce | columns).items():
            setattr(log, column, value)
        db.commit()
        return site

    @staticmethod
    def _fail_last_email(db: Session, site_id: int) -> SiteCareSite:
        """The site, its last email failed by the provider after taking it, as the core records it."""
        site = db.get(SiteCareSite, site_id)
        db.refresh(site)
        log = db.get(EmailLog, site.last_email_log_id)
        log.status, log.failed_at = EmailStatus.FAILED.value, naive_utc_now()
        db.commit()
        return site

    @staticmethod
    def _reopen_sites() -> int:
        """One check of the sites whose first message did not arrive."""
        return asyncio.run(SendService().reopen_sites_whose_first_message_did_not_arrive())

    def test_a_first_message_its_address_refused_does_not_count_as_written(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        site = self._bounce_last_email(db, site_to_write["id"])
        bounced_log_id: int = site.last_email_log_id

        reopened_count = self._reopen_sites()
        db.refresh(site)
        given_back = (site.written_at, site.email, site.refused_emails)
        sheet = client.get(f"{_SITES}/{site.id}", headers=auth_headers).json()
        client.patch(f"{_SITES}/{site.id}", json={"email": "accueil@jardins-guillot.test"}, headers=auth_headers)
        sent_again = client.post(f"{_SITES}/{site.id}/send", json={}, headers=auth_headers)

        assert reopened_count == 1
        assert given_back == (None, None, ["contact@jardins-guillot.test"])
        assert (sheet["tab"], sheet["stage"]) == ("no_email", "other")
        assert [(told["title"], told["url"], told["tag"], told["payload"]) for told in bounces_told] == [
            (
                "Jardins Guillot",
                f"/dashboard/site-care/sites/{site.id}",
                f"email-{bounced_log_id}",
                {"kind": "bounced", "site_id": site.id},
            )
        ]
        assert sent_again.status_code == 200, sent_again.text
        assert [payload["to_email"] for payload in sender_configured] == [
            "contact@jardins-guillot.test",
            "accueil@jardins-guillot.test",
        ]
        assert self._reopen_sites() == 0

    def test_a_first_message_the_provider_failed_to_send_gives_the_site_back_with_its_address(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        site = self._fail_last_email(db, site_to_write["id"])

        reopened_count = self._reopen_sites()
        db.refresh(site)
        given_back = (site.written_at, site.email, site.refused_emails)
        sent_again = client.post(f"{_SITES}/{site.id}/send", json={}, headers=auth_headers)

        assert reopened_count == 1
        assert given_back == (None, "contact@jardins-guillot.test", None)
        assert bounces_told == []
        assert sent_again.status_code == 200, sent_again.text
        assert [payload["to_email"] for payload in sender_configured] == ["contact@jardins-guillot.test"] * 2

    def test_a_delivery_seen_before_the_bounce_does_not_keep_the_site_written(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        self._bounce_last_email(db, site_to_write["id"], delivered_at=naive_utc_now() - timedelta(minutes=2))

        assert self._reopen_sites() == 1

    def test_an_old_bounce_gives_the_site_back_without_telling_it(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        self._bounce_last_email(db, site_to_write["id"], bounced_at=naive_utc_now() - timedelta(days=2))

        assert self._reopen_sites() == 1
        assert bounces_told == []

    def test_an_address_typed_in_place_of_the_refused_one_stays_when_the_site_is_given_back(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        client.patch(
            f"{_SITES}/{site_to_write['id']}", json={"email": "accueil@jardins-guillot.test"}, headers=auth_headers
        )
        site = self._bounce_last_email(db, site_to_write["id"])

        self._reopen_sites()
        db.refresh(site)

        assert (site.written_at, site.email, site.email_source, site.refused_emails) == (
            None,
            "accueil@jardins-guillot.test",
            "manual",
            ["contact@jardins-guillot.test"],
        )

    def test_the_follow_up_planned_and_the_openings_of_the_page_go_with_the_refused_message(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        client.post(
            f"{_SITES}/{site_to_write['id']}/follow-up/send",
            json={
                "subject": "Re : La version de PHP de votre site",
                "body": "Bonjour,\n\nJe reviens vers vous.",
                "send_at": (naive_utc_now() + timedelta(days=3)).isoformat(),
            },
            headers=auth_headers,
        )
        site = self._bounce_last_email(db, site_to_write["id"])
        site.page_opened_at = site.page_last_opened_at = naive_utc_now() - timedelta(minutes=5)
        site.page_open_count = 2
        db.commit()
        kept_page_before = site.first_message_page is not None

        self._reopen_sites()
        db.refresh(site)
        planned_follow_up = db.execute(select(ScheduledEmail)).scalar_one()

        assert kept_page_before
        assert (site.page_opened_at, site.page_last_opened_at, site.page_open_count, site.first_message_page) == (
            None,
            None,
            0,
            None,
        )
        assert planned_follow_up.status == ScheduledEmailStatus.CANCELLED.value

    def test_a_site_followed_up_after_its_first_message_bounced_stays_written(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        site = self._bounce_last_email(db, site_to_write["id"])
        client.post(
            f"{_SITES}/{site.id}/follow-up/send",
            json={"subject": "Re : La version de PHP de votre site", "body": "Bonjour,\n\nJe reviens vers vous."},
            headers=auth_headers,
        )

        reopened_count = self._reopen_sites()
        db.refresh(site)

        assert len(sender_configured) == 2
        assert (reopened_count, site.email) == (0, "contact@jardins-guillot.test")
        assert site.written_at is not None

    def test_a_first_message_answered_after_its_bounce_stays_written(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        site = self._bounce_last_email(db, site_to_write["id"], status=EmailStatus.REPLIED.value)

        reopened_count = self._reopen_sites()
        db.refresh(site)

        assert (reopened_count, site.email) == (0, "contact@jardins-guillot.test")
        assert site.written_at is not None

    def test_a_site_whose_follow_up_bounced_after_its_first_message_arrived_stays_written(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        self._bounce_last_email(db, site_to_write["id"], status=EmailStatus.DELIVERED.value, bounced_at=None)
        client.post(
            f"{_SITES}/{site_to_write['id']}/follow-up/send",
            json={"subject": "Re : La version de PHP de votre site", "body": "Bonjour,\n\nJe reviens vers vous."},
            headers=auth_headers,
        )
        site = self._bounce_last_email(db, site_to_write["id"])

        reopened_count = self._reopen_sites()
        db.refresh(site)

        assert len(sender_configured) == 2
        assert (reopened_count, site.email) == (0, "contact@jardins-guillot.test")
        assert site.written_at is not None

    def test_a_first_email_planned_again_after_a_bounce_shows_on_the_sheet_in_place_of_the_one_refused(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        bounces_told: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        site = self._bounce_last_email(db, site_to_write["id"])
        self._reopen_sites()
        client.patch(f"{_SITES}/{site.id}", json={"email": "accueil@jardins-guillot.test"}, headers=auth_headers)
        send_at: str = (naive_utc_now() + timedelta(hours=9)).isoformat()

        planned = client.post(
            f"{_SITES}/{site.id}/send",
            json={"subject": "Objet relu", "body": "Bonjour,\n\nTexte.", "send_at": send_at},
            headers=auth_headers,
        ).json()

        assert [(mail["recipient_email"], mail["subject"]) for mail in planned["mails"]] == [
            ("accueil@jardins-guillot.test", "Objet relu")
        ]

    def test_an_address_on_a_domain_without_a_mail_server_is_not_written_to(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, site_to_write: dict[str, Any]
    ) -> None:
        site = db.get(SiteCareSite, site_to_write["id"])
        site.email = "contact@ancien-domaine.test"
        site.reading = {**site.reading, "shown_mail_domains": {"ancien-domaine.test": False}}
        db.commit()

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (
            409,
            "contact@ancien-domaine.test ne reçoit pas de courrier : son domaine n’a pas de serveur de mail.",
        )

    def test_a_reply_shows_on_the_line(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        db.get(EmailLog, site.last_email_log_id).replied_at = datetime(2026, 11, 12, 9, 0)
        db.commit()

        line = client.get(_SITES, params={"tab": "written"}, headers=auth_headers).json()["sites"][0]

        assert line["state"] == {"key": "replied", "label": "A répondu", "tone": "violet"}

    def test_the_sheet_shows_what_the_business_wrote_back_without_the_email_it_quotes(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        log = db.get(EmailLog, site.last_email_log_id)
        log.replied_at = datetime(2026, 11, 12, 9, 0)
        answers = [
            ("Non merci.\n\nLe 12 nov. 2026 à 08:00, Léo Guillaume a écrit :\n> Bonjour,", False),
            ("Absent jusqu’au 20 novembre.", True),
        ]
        for index, (body, is_auto_reply) in enumerate(answers):
            db.add(
                EmailReply(
                    email_log_id=log.id,
                    user_id=log.user_id,
                    from_email="patron@jardins-guillot.test",
                    body_text=body,
                    resend_email_id=f"reponse-{index}",
                    matched_by="in_reply_to",
                    is_auto_reply=is_auto_reply,
                    received_at=datetime(2026, 11, 12, 9, index),
                )
            )
        db.commit()

        replies = client.get(f"{_SITES}/{site_to_write['id']}", headers=auth_headers).json()["replies"]

        assert [reply["text"] for reply in replies] == ["Non merci."]
        assert replies[0]["label"].startswith("Réponse · ")

    def test_the_address_can_be_typed_by_hand(
        self, client: TestClient, auth_headers: dict[str, str], site_to_write: dict[str, Any]
    ) -> None:
        url = f"{_SITES}/{site_to_write['id']}"

        assert client.patch(url, json={"email": "pas une adresse"}, headers=auth_headers).status_code == 422
        removed = client.patch(url, json={"email": ""}, headers=auth_headers).json()
        typed = client.patch(url, json={"email": "Patron@Jardins-Guillot.test"}, headers=auth_headers).json()

        assert (removed["tab"], removed["send_refusal"]) == ("no_email", "Pas d’adresse e-mail pour ce prospect.")
        assert (typed["tab"], typed["email"]) == ("to_write", "patron@jardins-guillot.test")

    def test_an_address_typed_by_hand_whose_domain_receives_no_mail_leaves_the_address_of_the_site_in_place(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        domains_without_mail: set[str],
    ) -> None:
        url = f"{_SITES}/{site_to_write['id']}"
        mistyped_email = "Contact@Jardins-Guilot.test"
        domains_without_mail.add("jardins-guilot.test")

        typed = client.patch(url, json={"email": mistyped_email}, headers=auth_headers)

        assert (typed.status_code, typed.json()["detail"]) == (
            422,
            "contact@jardins-guilot.test ne reçoit pas de courrier : son domaine n’a pas de serveur de mail.",
        )
        assert client.get(url, headers=auth_headers).json()["email"] == site_to_write["email"]

    def test_the_address_is_looked_for_on_the_pages_of_the_site(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        emails_found_on_sites: dict[str, str],
    ) -> None:
        url = f"{_SITES}/{site_to_write['id']}"
        client.patch(url, json={"email": ""}, headers=auth_headers)

        nothing_found = client.post(f"{url}/find-email", headers=auth_headers).json()
        emails_found_on_sites["jardins-guillot.test"] = "contact@jardinsguillot.test"
        found = client.post(f"{url}/find-email", headers=auth_headers).json()
        emails_found_on_sites["jardins-guillot.test"] = "autre@jardins-guillot.test"
        kept = client.post(f"{url}/find-email", headers=auth_headers).json()

        assert (nothing_found["tab"], nothing_found["email"]) == ("no_email", None)
        assert (found["tab"], found["email"]) == ("to_write", "contact@jardinsguillot.test")
        assert kept["email"] == "contact@jardinsguillot.test"

    def test_an_address_the_site_does_not_give_is_looked_for_on_its_facebook_page(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        emails_found_on_sites: dict[str, str],
        emails_found_away_from_sites: dict[str, EmailAwayFromSite],
    ) -> None:
        url = f"{_SITES}/{site_to_write['id']}"
        client.patch(url, json={"email": ""}, headers=auth_headers)
        emails_found_away_from_sites["jardins-guillot.test"] = EmailAwayFromSite(
            email="jardins.guillot@courriel-ouest.test", source="facebook"
        )

        found = client.post(f"{url}/find-email", headers=auth_headers).json()

        assert (found["tab"], found["email"]) == ("to_write", "jardins.guillot@courriel-ouest.test")
        assert found["email_source_label"] == "Trouvée sur sa page Facebook"

    def test_an_address_of_the_source_whose_domain_has_no_mail_server_gives_way_to_the_one_found_on_the_pages(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
        emails_found_on_sites: dict[str, str],
    ) -> None:
        host, address_without_mail = "bellanger-electricite.test", "contact@ancien-domaine.test"
        _candidate(db, owner, core_search, "Bellanger Électricité", host, email=address_without_mail)
        readings[host] = reading_of(
            host,
            powered_by="PHP/7.4.33",
            emails=[address_without_mail],
            shown_mail_domains={"ancien-domaine.test": False},
        )
        emails_found_on_sites[host] = "bellanger.electricite@orange.fr"

        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)

        site = db.scalars(select(SiteCareSite)).one()
        assert (site.email, site.email_source) == ("bellanger.electricite@orange.fr", "site")

    def test_an_address_of_the_source_on_a_domain_that_does_not_exist_gives_way_to_the_one_found_on_the_pages(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
        emails_found_on_sites: dict[str, str],
        domains_without_mail: set[str],
    ) -> None:
        host = "bellanger-electricite.test"
        _candidate(db, owner, core_search, "Bellanger Électricité", host, email="contact@belanger-electricite.test")
        readings[host] = reading_of(host, powered_by="PHP/7.4.33")
        domains_without_mail.add("belanger-electricite.test")
        emails_found_on_sites[host] = "contact@bellanger-electricite.test"

        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)

        site = db.scalars(select(SiteCareSite)).one()
        assert (site.email, site.email_source) == ("contact@bellanger-electricite.test", "site")

    def test_a_site_taken_out_of_the_list_is_gone(
        self, client: TestClient, auth_headers: dict[str, str], site_to_write: dict[str, Any]
    ) -> None:
        url = f"{_SITES}/{site_to_write['id']}"

        assert client.delete(url, headers=auth_headers).status_code == 204
        assert client.get(url, headers=auth_headers).status_code == 404
        assert client.get(_SITES, params={"tab": "all"}, headers=auth_headers).json()["counts"]["total"] == 0

    def test_another_user_never_sees_the_site(
        self, client: TestClient, db: Session, site_to_write: dict[str, Any]
    ) -> None:
        from services.auth_service import AuthService

        db.add(User(name="Marc Dupont", email="marc@example.com", hashed_password="x"))
        db.commit()
        stranger = {"Authorization": f"Bearer {AuthService.create_access_token({'sub': 'marc@example.com'})}"}

        assert client.get(f"{_SITES}/{site_to_write['id']}", headers=stranger).status_code == 404
        assert client.get(_SITES, params={"tab": "all"}, headers=stranger).json()["counts"]["total"] == 0


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestEmailsReadAgainInTheAssistant:
    @pytest.fixture
    def written_briefs(self, monkeypatch: pytest.MonkeyPatch) -> list[ProspectEmailBrief]:
        """The core's writer streams an email in one step then hands it; the briefs it was given are returned."""
        briefs: list[ProspectEmailBrief] = []

        async def write(
            _self: ProspectEmailWriter,
            brief: ProspectEmailBrief,
            on_progress: ProspectEmailProgressListener | None = None,
        ) -> ProspectEmailWriting:
            briefs.append(brief)
            if on_progress is not None:
                await on_progress(ProspectEmailProgress(subject="Votre site", body="Bonjour,"))
            return ProspectEmailWriting(
                email=WrittenProspectEmail(subject="Votre site", paragraphs=["Bonjour,", "Texte.", "Bonne journée,"]),
                is_written_by_model=True,
            )

        monkeypatch.setattr(ProspectEmailWriter, "write", write)
        return briefs

    def test_the_email_streams_and_a_remark_is_handed_to_the_writer(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        written_briefs: list[ProspectEmailBrief],
    ) -> None:
        stream_path: str = f"{_SITES}/{site_to_write['id']}/email-draft/stream"

        first = client.post(stream_path, json={}, headers=auth_headers)
        rewritten = client.post(
            stream_path,
            json={"feedback": "Trop long", "previous_subject": "Votre site", "previous_body": "Bonjour,"},
            headers=auth_headers,
        )

        event_names: list[str] = [line[7:] for line in first.text.splitlines() if line.startswith("event: ")]
        assert (first.status_code, first.headers["content-type"].split(";")[0]) == (200, "text/event-stream")
        assert event_names == ["recipient", "progress", "draft"]
        assert '"recipient_email":"contact@jardins-guillot.test"' in first.text
        assert rewritten.status_code == 200
        assert not any("Trop long" in instruction for instruction in written_briefs[0].instructions)
        assert any("Trop long" in instruction for instruction in written_briefs[1].instructions)

    def test_an_email_that_forgets_what_a_first_email_says_gives_way_to_the_module_s_own_which_says_it(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        written_briefs: list[ProspectEmailBrief],
    ) -> None:
        stream_path: str = f"{_SITES}/{site_to_write['id']}/email-draft/stream"

        draft_line: str = client.post(stream_path, json={}, headers=auth_headers).text.split("event: draft")[1]

        fallback: WrittenProspectEmail = written_briefs[0].fallback
        assert '"is_written_by_model":false' in draft_line
        assert "Texte." not in draft_line and fallback.paragraphs[1][:40] in draft_line
        assert FirstEmailEssentials.missing_from(fallback.body, written_briefs[0]) == []

    def test_a_first_email_is_told_what_it_forgot(self) -> None:
        brief = SimpleNamespace(sender=SimpleNamespace(name="Léo Guillaume"), offer="La correction coûte 190 €.")
        complete: str = (
            "Je suis Léo Guillaume, développeur web. Pour 190\u00a0€, une seule fois, payés après la correction. "
            "Un simple « non » me suffit, et je ne vous relancerai pas."
        )

        assert FirstEmailEssentials.missing_from(complete, brief) == []
        assert FirstEmailEssentials.missing_from(complete.replace("une seule fois, ", ""), brief) == ["une seule fois"]
        assert FirstEmailEssentials.missing_from(complete.replace(" après la correction", ""), brief) == [
            "après la correction"
        ]
        assert FirstEmailEssentials.missing_from(complete.replace("Je suis Léo Guillaume, d", "D"), brief) == [
            "Léo Guillaume"
        ]
        assert FirstEmailEssentials.missing_from(
            "Je suis Léo Guillaume.", SimpleNamespace(sender=brief.sender, offer=None)
        ) == [
            "un simple non suffit",
            "je ne relancerai pas",
        ]

    def test_the_email_written_is_kept_with_the_owner_s_changes_until_another_is_asked_or_it_leaves(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        written_briefs: list[ProspectEmailBrief],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        site_path: str = f"{_SITES}/{site_to_write['id']}"

        client.post(f"{site_path}/email-draft/stream", json={}, headers=auth_headers)
        saved = client.put(
            f"{site_path}/email-draft", json={"subject": "Objet retouché", "body": "Bonjour,"}, headers=auth_headers
        )
        reopened = client.post(f"{site_path}/email-draft/stream", json={}, headers=auth_headers)
        rewritten = client.post(f"{site_path}/email-draft/stream", json={"rewrite": True}, headers=auth_headers)
        client.post(f"{site_path}/send", json={"subject": "Votre site", "body": "Bonjour,"}, headers=auth_headers)
        after_sending = client.put(
            f"{site_path}/email-draft", json={"subject": "Objet", "body": "Bonjour,"}, headers=auth_headers
        )

        reopened_events: list[str] = [line[7:] for line in reopened.text.splitlines() if line.startswith("event: ")]
        assert saved.status_code == 204
        assert reopened_events == ["recipient", "draft"]
        assert '"subject":"Objet retouché"' in reopened.text
        assert '"subject":"Votre site"' in rewritten.text
        assert len(written_briefs) == 2
        assert after_sending.status_code == 409

    def test_a_planned_email_stays_kept_as_it_will_leave_so_cancelling_it_loses_nothing(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        written_briefs: list[ProspectEmailBrief],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        site_path: str = f"{_SITES}/{site_to_write['id']}"
        send_at: str = (naive_utc_now() + timedelta(hours=9)).isoformat()

        client.post(f"{site_path}/email-draft/stream", json={}, headers=auth_headers)
        client.post(
            f"{site_path}/send",
            json={"subject": "Objet programmé", "body": "Bonjour,\n\nTexte retouché.", "send_at": send_at},
            headers=auth_headers,
        )
        client.delete(f"{site_path}/scheduled-email", headers=auth_headers)
        reopened = client.post(f"{site_path}/email-draft/stream", json={}, headers=auth_headers)

        assert '"subject":"Objet programmé"' in reopened.text
        assert len(written_briefs) == 1
        assert sender_configured == []

    def test_the_sheet_shows_the_proof_and_photographs_the_hidden_links_of_a_hacked_site(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        photographed: list[tuple[str, str]] = []

        async def page_screenshots(_self: Any, _db: Session, **case: Any) -> NotificationScreenshotsOut:
            photographed.append((case["case_key"], case["problem_view"].label if case["problem_view"] else ""))
            return NotificationScreenshotsOut(status="pending")

        monkeypatch.setattr(CaseScreenshotsService, "page_screenshots", page_screenshots)
        _candidate(db, owner, core_search, "Bellanger Électricité", "bellanger-electricite.test")
        readings["bellanger-electricite.test"] = reading_of(
            "bellanger-electricite.test",
            gambling_links=["x.com"],
            has_hidden_gambling_link=True,
            hidden_gambling_links=[HiddenGamblingLink(words="bahis siteleri", address="x.com/compte")],
        )
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
        site_id: int = client.get(_SITES, headers=auth_headers).json()["sites"][0]["id"]

        sheet: dict[str, Any] = client.get(f"{_SITES}/{site_id}", headers=auth_headers).json()
        screenshots = client.get(f"{_SITES}/{site_id}/screenshots", headers=auth_headers)

        assert sheet["evidence"][0] == {
            "title": "Liens de jeux d’argent cachés dans sa page d’accueil",
            "items": ["« bahis siteleri » → x.com/compte"],
        }
        assert screenshots.json()["status"] == "pending"
        assert photographed == [(f"site-{site_id}", "Ce qui est caché dans la page d’accueil")]

    def test_the_sheet_and_its_proof_photograph_a_post_a_hack_published_in_place_of_the_home_page(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        photographed_pages: list[str] = []

        async def page_screenshots(_self: Any, _db: Session, **case: Any) -> NotificationScreenshotsOut:
            photographed_pages.append(case["website_url"])
            return NotificationScreenshotsOut(status="pending")

        monkeypatch.setattr(CaseScreenshotsService, "page_screenshots", page_screenshots)
        _candidate(db, owner, core_search, "Bellanger Électricité", "bellanger-electricite.test")
        readings["bellanger-electricite.test"] = reading_of(
            "bellanger-electricite.test",
            hack_signs=[
                HackSign(
                    kind=HackSignKind.SPAM_POSTS.value,
                    details=["« Best Online Casinos » → https://bellanger-electricite.test/best-casinos/"],
                )
            ],
        )
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
        site_id: int = client.get(_SITES, headers=auth_headers).json()["sites"][0]["id"]

        client.get(f"{_SITES}/{site_id}/screenshots", headers=auth_headers)
        client.get(f"{_SITES}/{site_id}/proof", headers=auth_headers)

        assert photographed_pages == ["https://bellanger-electricite.test/best-casinos/"] * 2

    def test_an_email_read_again_leaves_as_it_was_kept(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        body: str = f"Bonjour,\n\nTout est sur {site_to_write['page_url']}\n\nBonne journée,"

        sent = client.post(
            f"{_SITES}/{site_to_write['id']}/send",
            json={"subject": "Objet relu", "body": body},
            headers=auth_headers,
        )

        assert sent.status_code == 200, sent.text
        assert sender_configured[0]["subject"] == "Objet relu"
        assert "Tout est sur" in sender_configured[0]["html_body"]
        assert sent.json()["tab"] == "written"

    def test_no_first_email_leaves_or_is_planned_for_a_mailbox_its_server_says_missing(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        missing_mailboxes: set[str],
    ) -> None:
        site_path: str = f"{_SITES}/{site_to_write['id']}"
        missing_mailboxes.add(site_to_write["email"])
        send_at: str = (naive_utc_now() + timedelta(hours=9)).isoformat()

        sent_now = client.post(f"{site_path}/send", json={}, headers=auth_headers)
        planned = client.post(f"{site_path}/send", json={"send_at": send_at}, headers=auth_headers)

        assert (sent_now.status_code, planned.status_code) == (409, 409)
        assert sent_now.json()["detail"].startswith(f"La boîte {site_to_write['email']} n’existe pas")
        assert sender_configured == [] and db.query(ScheduledEmail).count() == 0
        assert client.get(site_path, headers=auth_headers).json()["tab"] == "no_email"

    def test_no_first_email_leaves_or_is_planned_for_an_address_whose_domain_receives_no_mail(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
        domains_without_mail: set[str],
    ) -> None:
        site_path: str = f"{_SITES}/{site_to_write['id']}"
        db.get(SiteCareSite, site_to_write["id"]).email = "contact@ancienne-adresse.test"
        db.commit()
        domains_without_mail.add("ancienne-adresse.test")
        send_at: str = (naive_utc_now() + timedelta(hours=9)).isoformat()

        sent_now = client.post(f"{site_path}/send", json={}, headers=auth_headers)
        planned = client.post(f"{site_path}/send", json={"send_at": send_at}, headers=auth_headers)

        assert (sent_now.status_code, planned.status_code) == (409, 409)
        assert sent_now.json()["detail"] == (
            "contact@ancienne-adresse.test ne reçoit pas de courrier : son domaine n’a pas de serveur de mail."
        )
        assert sender_configured == [] and db.query(ScheduledEmail).count() == 0
        assert client.get(site_path, headers=auth_headers).json()["tab"] == "no_email"

    def test_an_address_its_mail_server_called_unknown_is_never_taken_again_for_its_site(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        missing_mailboxes: set[str],
        emails_found_on_sites: dict[str, str],
        emails_found_away_from_sites: dict[str, EmailAwayFromSite],
    ) -> None:
        site_path: str = f"{_SITES}/{site_to_write['id']}"
        refused_email: str = site_to_write["email"]
        missing_mailboxes.add(refused_email)
        client.post(f"{site_path}/send", json={}, headers=auth_headers)
        emails_found_on_sites["jardins-guillot.test"] = refused_email
        emails_found_away_from_sites["jardins-guillot.test"] = EmailAwayFromSite(email=refused_email, source="search")

        rechecked = client.post(f"{site_path}/recheck", headers=auth_headers).json()
        searched = client.post(f"{site_path}/find-email", headers=auth_headers).json()

        assert (rechecked["email"], searched["email"], searched["tab"]) == (None, None, "no_email")

    def test_an_address_refused_for_its_domain_is_taken_again_once_the_domain_receives_mail(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        domains_without_mail: set[str],
        emails_found_on_sites: dict[str, str],
    ) -> None:
        site_path: str = f"{_SITES}/{site_to_write['id']}"
        db.get(SiteCareSite, site_to_write["id"]).email = "contact@ancienne-adresse.test"
        db.commit()
        domains_without_mail.add("ancienne-adresse.test")
        client.post(f"{site_path}/send", json={}, headers=auth_headers)
        domains_without_mail.clear()
        emails_found_on_sites["jardins-guillot.test"] = "contact@ancienne-adresse.test"

        searched = client.post(f"{site_path}/find-email", headers=auth_headers).json()

        assert searched["email"] == "contact@ancienne-adresse.test"

    def test_a_planned_email_blocks_another_send_until_it_is_called_off(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        site_path: str = f"{_SITES}/{site_to_write['id']}"
        send_at: str = (naive_utc_now() + timedelta(hours=9)).isoformat()

        planned = client.post(
            f"{site_path}/send",
            json={"subject": "Objet relu", "body": "Bonjour,\n\nTexte.", "send_at": send_at},
            headers=auth_headers,
        ).json()
        again = client.post(f"{site_path}/send", json={}, headers=auth_headers)
        cancelled = client.delete(f"{site_path}/scheduled-email", headers=auth_headers).json()

        assert planned["scheduled_message_label"] is not None
        assert (planned["can_send"], planned["send_refusal"].startswith("Un mail est programmé pour ")) == (False, True)
        assert again.status_code == 409 and sender_configured == []
        assert (cancelled["scheduled_message_label"], cancelled["can_send"]) == (None, True)
        assert db.query(ScheduledEmail).one().status == "cancelled"

    def test_a_planned_email_leaves_through_the_module_when_its_time_comes(
        self,
        db: Session,
        owner: User,
        site_to_write: dict[str, Any],
        site_care_module_installed: SiteCareModule,
        sender_configured: list[dict[str, Any]],
    ) -> None:
        sent_label: str = asyncio.run(
            site_care_module_installed.send_scheduled_email(
                db, user_id=owner.id, record_key=str(site_to_write["id"]), subject="Objet relu", body="Bonjour,"
            )
        )

        with pytest.raises(ModuleEmailRefusal, match="Déjà écrit le"):
            asyncio.run(
                site_care_module_installed.send_scheduled_email(
                    db, user_id=owner.id, record_key=str(site_to_write["id"]), subject="Objet relu", body="Bonjour,"
                )
            )
        assert sent_label == "Mail envoyé à contact@jardins-guillot.test"
        assert [payload["subject"] for payload in sender_configured] == ["Objet relu"]

    def test_the_module_s_own_message_planned_for_later_is_kept_as_it_will_leave(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        site_to_write: dict[str, Any],
        site_care_module_installed: SiteCareModule,
        sender_configured: list[dict[str, Any]],
    ) -> None:
        site = db.get(SiteCareSite, site_to_write["id"])
        site.told_point_lost_at = CHECK_DAY
        db.commit()
        send_at: str = (naive_utc_now() + timedelta(hours=9)).isoformat()

        client.post(f"{_SITES}/{site.id}/send", json={"send_at": send_at}, headers=auth_headers)
        db.refresh(site)
        kept_email: dict[str, Any] = dict(site.email_draft)
        planned: ScheduledEmail = db.query(ScheduledEmail).one()
        planned.status = ScheduledEmailStatus.SENDING.value
        db.commit()
        asyncio.run(
            site_care_module_installed.send_scheduled_email(
                db, user_id=owner.id, record_key=str(site.id), subject=planned.subject, body=planned.body_text
            )
        )

        assert (kept_email["subject"], kept_email["body"]) == (planned.subject, planned.body_text)
        assert [payload["subject"] for payload in sender_configured] == [planned.subject]

    def test_the_assistant_offers_to_write_the_emails_then_prepares_them(
        self, db: Session, owner: User, site_to_write: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(ModuleAssistantEngine, "is_available", property(lambda _self: False))
        service: AssistantService = AssistantService()

        listed = asyncio.run(service.answer(db, owner.id, "Les sites à contacter", [], CHECK_DAY))
        prepared = asyncio.run(service.answer(db, owner.id, "Écris à ces sites", [], CHECK_DAY))

        writing_path: str = f"/dashboard/site-care/assistant/writing?sites={site_to_write['id']}"
        assert listed.action is not None and (listed.action.label, listed.action.to) == (
            "Écrire au plus récent",
            writing_path,
        )
        assert prepared.action is not None and (prepared.action.label, prepared.action.to) == (
            "Écrire le mail de ce site",
            writing_path,
        )
        assert prepared.email_review is not None
        assert (prepared.email_review.record_ids, prepared.cards) == ([site_to_write["id"]], [])


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestCheckBeforeTheFirstMessage:
    _HOST: str = "jardins-guillot.test"
    _READ_AGAIN_AT: datetime = CHECK_DAY + timedelta(days=1)

    @pytest.fixture(autouse=True)
    def check_age_a_first_message_trusts(self) -> None:
        """Here a check is trusted as long as in production: the sites of these tests were checked long ago."""

    def test_a_site_that_no_longer_shows_its_problem_is_read_again_and_not_written_to(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        readings[self._HOST] = reading_of(self._HOST, read_at=self._READ_AGAIN_AT)

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (409, SendService.CHANGED_SITE_REFUSAL)
        assert sender_configured == []
        site = db.get(SiteCareSite, site_to_write["id"])
        assert (site.written_at, site.lead_point) == (None, None)

    def test_a_site_whose_software_changed_is_not_written_to_and_its_kept_email_is_forgotten(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        db.get(SiteCareSite, site_to_write["id"]).email_draft = {"subject": "PHP 7.4", "body": "Votre PHP 7.4…"}
        db.commit()
        readings[self._HOST] = reading_of(
            self._HOST, powered_by="PHP/8.0.30", has_dmarc=False, read_at=self._READ_AGAIN_AT
        )

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (409, SendService.CHANGED_SITE_REFUSAL)
        assert sender_configured == []
        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        assert (site.lead_point, site.email_draft) == (PointKey.PHP.value, None)

    def test_a_site_that_does_not_answer_is_not_written_to_and_keeps_its_sheet(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        readings[self._HOST] = reading_of(self._HOST, status_code=503, read_at=self._READ_AGAIN_AT)

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (409, SendService.UNREAD_SITE_REFUSAL)
        assert sender_configured == []
        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        assert (site.checked_at, site.lead_point) == (CHECK_DAY, PointKey.PHP.value)

    def test_a_message_written_before_the_sheet_lost_a_point_never_leaves_and_one_written_since_does(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        send_path: str = f"{_SITES}/{site_to_write['id']}/send"
        old_message: dict[str, str] = {"subject": "PHP 7.4", "body": "Bonjour,\n\nVotre PHP 7.4…"}
        new_message: dict[str, str] = {"subject": "PHP 8.0", "body": "Bonjour,\n\nVotre PHP 8.0…"}
        in_nine_hours: str = (naive_utc_now() + timedelta(hours=9)).isoformat()
        readings[self._HOST] = reading_of(
            self._HOST, powered_by="PHP/8.0.30", has_dmarc=False, read_at=self._READ_AGAIN_AT
        )

        refusals = [
            client.post(send_path, json=message, headers=auth_headers).json()["detail"]
            for message in (old_message, old_message, {**old_message, "send_at": in_nine_hours})
        ]
        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        site.email_draft = new_message
        db.commit()
        sent = client.post(send_path, json=new_message, headers=auth_headers)

        assert refusals == [SendService.CHANGED_SITE_REFUSAL, *[SendService.OUTDATED_MESSAGE_REFUSAL] * 2]
        assert sent.status_code == 200, sent.text
        assert [payload["subject"] for payload in sender_configured] == ["PHP 8.0"]

    def test_reading_a_site_again_forgets_its_kept_email_only_when_a_point_leaves_its_sheet(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
    ) -> None:
        recheck_path: str = f"{_SITES}/{site_to_write['id']}/recheck"
        site = db.get(SiteCareSite, site_to_write["id"])
        site.email_draft = {"subject": "PHP 7.4", "body": "Votre PHP 7.4…"}
        db.commit()

        readings[self._HOST] = reading_of(
            self._HOST, powered_by="PHP/7.4.33", has_dmarc=False, read_at=self._READ_AGAIN_AT
        )
        client.post(recheck_path, headers=auth_headers)
        db.refresh(site)
        kept_while_the_sheet_tells_the_same = (site.email_draft is not None, site.told_point_lost_at)
        readings[self._HOST] = reading_of(self._HOST, has_dmarc=False, read_at=self._READ_AGAIN_AT)
        client.post(recheck_path, headers=auth_headers)
        db.refresh(site)

        assert kept_while_the_sheet_tells_the_same == (True, None)
        assert (site.email_draft, site.told_point_lost_at) == (None, self._READ_AGAIN_AT)

    def test_a_kept_email_does_not_outlive_a_check_that_could_not_read_the_site(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        site_path: str = f"{_SITES}/{site_to_write['id']}"
        old_message: dict[str, str] = {"subject": "PHP 7.4", "body": "Bonjour,\n\nVotre PHP 7.4…"}
        site = db.get(SiteCareSite, site_to_write["id"])
        site.email_draft = old_message
        db.commit()

        readings[self._HOST] = reading_of(self._HOST, status_code=503, read_at=self._READ_AGAIN_AT)
        client.post(f"{site_path}/recheck", headers=auth_headers)
        db.refresh(site)
        after_the_silent_check = (site.email_draft, site.told_point_lost_at)
        readings[self._HOST] = reading_of(
            self._HOST, powered_by="PHP/8.0.30", has_dmarc=False, read_at=naive_utc_now().replace(microsecond=0)
        )
        client.post(f"{site_path}/recheck", headers=auth_headers)
        sent = client.post(f"{site_path}/send", json=old_message, headers=auth_headers)

        assert after_the_silent_check == (None, self._READ_AGAIN_AT)
        assert (sent.status_code, sent.json()["detail"]) == (409, SendService.OUTDATED_MESSAGE_REFUSAL)
        assert sender_configured == []

    def test_an_email_planned_before_the_sheet_lost_a_point_does_not_leave_at_its_hour(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        site_care_module_installed: SiteCareModule,
        sender_configured: list[dict[str, Any]],
    ) -> None:
        site_path: str = f"{_SITES}/{site_to_write['id']}"
        in_nine_hours: str = (naive_utc_now() + timedelta(hours=9)).isoformat()
        client.post(f"{site_path}/send", json={"send_at": in_nine_hours}, headers=auth_headers)
        planned: ScheduledEmail = db.query(ScheduledEmail).one()
        readings[self._HOST] = reading_of(
            self._HOST, powered_by="PHP/8.0.30", has_dmarc=False, read_at=self._READ_AGAIN_AT
        )

        client.post(f"{site_path}/recheck", headers=auth_headers)
        planned.status = ScheduledEmailStatus.SENDING.value
        db.commit()
        with pytest.raises(ModuleEmailRefusal) as refusal:
            asyncio.run(
                site_care_module_installed.send_scheduled_email(
                    db,
                    user_id=owner.id,
                    record_key=str(site_to_write["id"]),
                    subject=planned.subject,
                    body=planned.body_text,
                )
            )

        assert str(refusal.value) == SendService.OUTDATED_MESSAGE_REFUSAL
        assert sender_configured == []

    def test_a_site_whose_address_became_doubtful_is_a_sheet_that_changed_not_one_left_unread(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        readings[self._HOST] = reading_of(
            self._HOST, powered_by="PHP/7.4.33", has_gambling_title=True, read_at=self._READ_AGAIN_AT
        )

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (409, SendService.CHANGED_SITE_REFUSAL)
        assert sender_configured == []
        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        assert (site.checked_at, site.status) == (self._READ_AGAIN_AT, "doubtful_address")

    def test_domain_settings_that_do_not_answer_leave_the_sheet_as_it_was(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        readings[self._HOST] = reading_of(
            self._HOST, powered_by="PHP/7.4.33", has_dmarc=None, read_at=self._READ_AGAIN_AT
        )

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (409, SendService.UNREAD_SITE_REFUSAL)
        assert sender_configured == []
        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        assert (site.checked_at, site.told_point_lost_at) == (CHECK_DAY, None)

    def test_a_version_the_site_stopped_showing_is_a_point_its_sheet_lost(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        readings[self._HOST] = reading_of(self._HOST, powered_by=None, has_dmarc=False, read_at=self._READ_AGAIN_AT)

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (409, SendService.CHANGED_SITE_REFUSAL)
        assert sender_configured == []
        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        assert (site.checked_at, site.told_point_lost_at) == (self._READ_AGAIN_AT, self._READ_AGAIN_AT)

    def test_a_hack_read_again_and_left_in_doubt_stays_on_the_sheet_and_is_not_written_about(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        host = "bellanger-electricite.test"
        _candidate(db, owner, core_search, "Bellanger Électricité", host)
        readings[host] = reading_of(host, gambling_links=["bahis.example"], has_hidden_gambling_link=True)
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
        site_id: int = client.get(_SITES, headers=auth_headers).json()["sites"][0]["id"]
        just_now: datetime = naive_utc_now().replace(microsecond=0)
        readings[host] = reading_of(
            host, hack_signs=[HackSign(kind=HackSignKind.OTHER_PAGE_FOR_GOOGLE.value, is_sure=False)], read_at=just_now
        )

        client.post(f"{_SITES}/{site_id}/recheck", headers=auth_headers)
        sent = client.post(f"{_SITES}/{site_id}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (409, SendService.UNREAD_SITE_REFUSAL)
        assert sender_configured == []
        site = db.get(SiteCareSite, site_id)
        db.refresh(site)
        assert (site.checked_at, site.lead_point) == (just_now, PointKey.HACKED.value)

    def test_a_hack_the_judge_left_in_doubt_is_neither_written_about_nor_taken_off_the_sheet(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        host = "bellanger-electricite.test"
        _candidate(db, owner, core_search, "Bellanger Électricité", host)
        readings[host] = reading_of(host, gambling_links=["bahis.example"], has_hidden_gambling_link=True)
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
        site_id: int = client.get(_SITES, headers=auth_headers).json()["sites"][0]["id"]
        readings[host] = reading_of(
            host,
            hack_signs=[HackSign(kind=HackSignKind.OTHER_PAGE_FOR_GOOGLE.value, is_sure=False)],
            read_at=self._READ_AGAIN_AT,
        )

        sent = client.post(f"{_SITES}/{site_id}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (409, SendService.UNREAD_SITE_REFUSAL)
        assert sender_configured == []
        site = db.get(SiteCareSite, site_id)
        db.refresh(site)
        assert (site.checked_at, site.lead_point) == (CHECK_DAY, PointKey.HACKED.value)

    def test_a_site_that_still_shows_it_is_written_to_once_read_again(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        readings[self._HOST] = reading_of(
            self._HOST, powered_by="PHP/7.4.33", has_dmarc=False, read_at=self._READ_AGAIN_AT
        )

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert sent.status_code == 200, sent.text
        assert len(sender_configured) == 1
        assert db.get(SiteCareSite, site_to_write["id"]).checked_at == self._READ_AGAIN_AT

    def test_an_address_whose_domain_lost_its_mail_server_is_not_written_to_once_the_site_is_read_again(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        email = "contact@ancien-domaine.test"
        db.get(SiteCareSite, site_to_write["id"]).email = email
        db.commit()
        readings[self._HOST] = reading_of(
            self._HOST,
            powered_by="PHP/7.4.33",
            has_dmarc=False,
            emails=[email],
            shown_mail_domains={"ancien-domaine.test": False},
            read_at=self._READ_AGAIN_AT,
        )

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert (sent.status_code, sent.json()["detail"]) == (
            409,
            f"{email} ne reçoit pas de courrier : son domaine n’a pas de serveur de mail.",
        )
        assert sender_configured == []

    def test_a_site_checked_an_hour_ago_is_written_to_without_another_reading(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        checked_an_hour_ago = naive_utc_now() - timedelta(hours=1)
        db.get(SiteCareSite, site_to_write["id"]).checked_at = checked_an_hour_ago
        db.commit()
        readings[self._HOST] = reading_of(self._HOST, read_at=self._READ_AGAIN_AT)

        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)

        assert sent.status_code == 200, sent.text
        assert db.get(SiteCareSite, site_to_write["id"]).checked_at == checked_an_hour_ago


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestSettings:
    def test_the_owner_s_rules_are_applied_to_the_sites_already_checked(
        self, client: TestClient, auth_headers: dict[str, str], site_to_write: dict[str, Any]
    ) -> None:
        settings = client.get("/api/v1/site-care/settings", headers=auth_headers).json()
        assert settings["presenter"]["name"] == "Léo Guillaume"
        for price in settings["prices"]:
            if price["key"] == "php":
                price["price_cents"] = 24900
        for point in settings["points"]:
            if point["key"] == "php":
                point["is_enabled"] = False
        settings["presenter"]["role"] = "développeur web à Rennes"

        saved = client.put("/api/v1/site-care/settings", json=settings, headers=auth_headers)

        assert saved.status_code == 200, saved.text
        assert [p["price_cents"] for p in saved.json()["prices"] if p["key"] in ("php", "mobile")] == [24900, None]
        sheet = client.get(f"{_SITES}/{site_to_write['id']}", headers=auth_headers).json()
        # Without the PHP point, only the DMARC rule is left to watch: nothing to write about.
        assert (sheet["tab"], sheet["fixes"], sheet["lead"]["kind"]) == ("nothing", [], "mail")
        assert sheet["price_label"] is None

    def test_the_name_the_site_and_the_photo_come_from_the_profile(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            owner_settings_service_module, "core_settings", SimpleNamespace(r2_public_base_url="https://media.test")
        )
        monkeypatch.setattr(
            owner_settings_service_module.r2_storage, "public_url", lambda key: f"https://media.test/{key}"
        )
        owner.company_website_url = "https://dibodev.test"
        owner.profile_photo_path = "profile-photos/leo.jpg"
        db.commit()
        settings = client.get("/api/v1/site-care/settings", headers=auth_headers).json()
        settings["presenter"].update(
            name="Quelqu’un d’autre", site_url="https://ailleurs.test", role="développeur web à Rennes"
        )

        saved = client.put("/api/v1/site-care/settings", json=settings, headers=auth_headers).json()

        assert saved["presenter"] == {
            "name": "Léo Guillaume",
            "role": "développeur web à Rennes",
            "tagline": "Je travaille seul, à distance, pour des entreprises comme la vôtre.",
            "site_url": "https://dibodev.test",
            "photo_url": "https://media.test/profile-photos/leo.jpg",
        }


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestPage:
    def test_the_page_is_public_and_never_indexed(self, client: TestClient, site_to_write: dict[str, Any]) -> None:
        slug = site_to_write["page_url"].rsplit("/", 1)[-1]

        response = client.get(f"/api/v1/site-care/public/pages/{slug}")

        assert response.status_code == 200
        assert response.headers["X-Robots-Tag"] == "noindex, nofollow"
        assert response.json()["business_name"] == "Jardins Guillot"
        assert response.json()["title"]["mark"] == "depuis 2022"
        assert client.get("/api/v1/site-care/public/pages/jardins-guillot").status_code == 404

    @staticmethod
    def _checked_again_with_nothing_left(db: Session, site_id: int) -> None:
        """A later check of the site that finds nothing to tell anymore."""
        site = db.get(SiteCareSite, site_id)
        site.points = [{**point, "state": PointState.OK.value} for point in site.points]
        site.lead_point, site.status = None, "ok"
        db.commit()

    def test_the_page_names_the_day_of_the_check(self, client: TestClient, site_to_write: dict[str, Any]) -> None:
        slug = site_to_write["page_url"].rsplit("/", 1)[-1]

        page = client.get(f"/api/v1/site-care/public/pages/{slug}").json()

        assert (
            "J’ai regardé votre site jardins-guillot.test le 11 novembre 2026 comme le ferait un visiteur"
            in page["intro"]
        )

    def test_the_link_of_a_sent_message_keeps_showing_what_the_message_told(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        page_path = f"/api/v1/site-care/public/pages/{site_to_write['page_url'].rsplit('/', 1)[-1]}"
        sent = client.post(f"{_SITES}/{site_to_write['id']}/send", json={}, headers=auth_headers)
        assert sent.status_code == 200, sent.text
        sent_page = client.get(page_path).json()

        self._checked_again_with_nothing_left(db, site_to_write["id"])

        assert sent_page["title"]["mark"] == "depuis 2022"
        assert client.get(page_path).json() == sent_page

    def test_the_page_of_a_site_never_written_to_follows_its_check(
        self, client: TestClient, db: Session, site_to_write: dict[str, Any]
    ) -> None:
        self._checked_again_with_nothing_left(db, site_to_write["id"])

        slug = site_to_write["page_url"].rsplit("/", 1)[-1]

        assert client.get(f"/api/v1/site-care/public/pages/{slug}").status_code == 404

    @pytest.fixture
    def page_notifications(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        """The bodies of the notifications the page's events raise."""
        from services.notification_service import NotificationService

        notified: list[str] = []

        async def notify(_self: NotificationService, **kwargs: Any) -> None:
            notified.append(kwargs["body"])

        monkeypatch.setattr(NotificationService, "notify_module_event", notify)
        return notified

    @staticmethod
    def _written_site(db: Session, site_id: int) -> SiteCareSite:
        """The site, as if its first message had left."""
        site = db.get(SiteCareSite, site_id)
        site.written_at = datetime(2026, 11, 30, 8, 0)
        db.commit()
        return site

    def test_an_opened_page_is_counted_once_per_visit_and_robots_are_ignored(
        self,
        db: Session,
        site_to_write: dict[str, Any],
        site_care_module_installed: SiteCareModule,
        page_notifications: list[str],
    ) -> None:
        site = self._written_site(db, site_to_write["id"])
        slug = site_to_write["page_url"].rsplit("/", 1)[-1]
        opened = DemoEventIn(demo_slug=slug, event="site_care_page_opened")
        robot = DemoEventIn(demo_slug=slug, event="site_care_page_opened", is_automated_browser=True)

        for event in (robot, opened, opened):
            asyncio.run(site_care_module_installed.handle_demo_beacon(db, event))

        db.refresh(site)
        assert site.page_open_count == 2 and site.page_opened_at is not None
        assert page_notifications == ["🛠️ Entretien de sites · a ouvert la page préparée pour lui"]

    def test_an_opening_before_the_message_left_is_the_owner_s_own(
        self,
        db: Session,
        site_to_write: dict[str, Any],
        site_care_module_installed: SiteCareModule,
        page_notifications: list[str],
    ) -> None:
        slug = site_to_write["page_url"].rsplit("/", 1)[-1]

        asyncio.run(
            site_care_module_installed.handle_demo_beacon(
                db, DemoEventIn(demo_slug=slug, event="site_care_page_opened")
            )
        )

        site = db.get(SiteCareSite, site_to_write["id"])
        db.refresh(site)
        assert (site.page_open_count, site.page_opened_at, page_notifications) == (0, None, [])

    def test_a_return_after_a_quiet_half_hour_is_told_again(
        self,
        db: Session,
        site_to_write: dict[str, Any],
        site_care_module_installed: SiteCareModule,
        page_notifications: list[str],
    ) -> None:
        site = self._written_site(db, site_to_write["id"])
        opened = DemoEventIn(demo_slug=site_to_write["page_url"].rsplit("/", 1)[-1], event="site_care_page_opened")
        asyncio.run(site_care_module_installed.handle_demo_beacon(db, opened))
        site.page_last_opened_at = naive_utc_now() - timedelta(minutes=31)
        db.commit()

        for _reload in range(2):
            asyncio.run(site_care_module_installed.handle_demo_beacon(db, opened))

        assert page_notifications == [
            "🛠️ Entretien de sites · a ouvert la page préparée pour lui",
            "🛠️ Entretien de sites · est revenu sur la page préparée pour lui",
        ]

    def test_the_migration_forgets_only_the_openings_made_before_the_message_left(self, tmp_path: Path) -> None:
        engine = create_engine(f"sqlite:///{tmp_path / 'before.db'}")
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE site_care_sites (id INTEGER PRIMARY KEY, written_at DATETIME, "
                    "page_opened_at DATETIME, page_open_count INTEGER NOT NULL DEFAULT 0)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO site_care_sites VALUES (1, NULL, '2026-11-28 22:00:00', 3), "
                    "(2, '2026-11-20 08:00:00', '2026-11-21 10:00:00', 2)"
                )
            )

        add_site_care_page_last_opened_at.run_migration(engine)
        add_site_care_page_last_opened_at.run_migration(engine)

        with engine.connect() as connection:
            rows = connection.execute(
                text("SELECT id, page_opened_at, page_open_count, page_last_opened_at FROM site_care_sites ORDER BY id")
            ).all()
        assert rows == [(1, None, 0, None), (2, "2026-11-21 10:00:00", 2, None)]


@pytest.mark.usefixtures("site_care_module_switched_on", "background_sessions")
class TestCareAndWatch:
    def test_a_client_under_care_gets_his_monthly_report_once(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        site_to_write: dict[str, Any],
        sender_configured: list[dict[str, Any]],
    ) -> None:
        started = client.post(
            f"{_SITES}/{site_to_write['id']}/care-plan", json={"monthly_price_cents": 15000}, headers=auth_headers
        ).json()
        plans = client.get("/api/v1/site-care/care-plans", headers=auth_headers).json()
        plan_id = plans["plans"][0]["id"]

        report = client.post(f"/api/v1/site-care/care-plans/{plan_id}/report", headers=auth_headers)
        again = client.post(f"/api/v1/site-care/care-plans/{plan_id}/report", headers=auth_headers)

        assert started["state"] == {"key": "care", "label": "En suivi", "tone": "green"}
        assert plans["stats"] == {"client_count": 1, "monthly_revenue_label": "150 €", "reports_due_count": 1}
        assert (plans["plans"][0]["report_label"], plans["plans"][0]["can_send_report"]) == ("Rapport à envoyer", True)
        assert plans["summary_line"] == "1 client, 150 € par mois. 1 rapport attend d’être envoyé."
        assert (report.status_code, report.json()["report_label"]) == (200, "Rapport envoyé")
        assert sender_configured[0]["subject"] == "Le rapport du mois pour jardins-guillot.test"
        assert (again.status_code, again.json()["detail"]) == (409, "Le rapport de ce mois est déjà parti.")
        assert client.delete(f"/api/v1/site-care/care-plans/{plan_id}", headers=auth_headers).status_code == 204
        assert client.get("/api/v1/site-care/care-plans", headers=auth_headers).json()["plans"] == []

    def test_the_watch_tells_a_hacked_site_and_the_dates_coming_up(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        _candidate(db, owner, core_search, "Bellanger Électricité", "bellanger-electricite.test")
        _candidate(db, owner, core_search, "Garage Jacquet", "garage-jacquet.test")
        _candidate(db, owner, core_search, "Auto Daniel", "auto-daniel.test")
        readings["bellanger-electricite.test"] = reading_of(
            "bellanger-electricite.test", gambling_links=["bahis.example"], has_hidden_gambling_link=True
        )
        readings["garage-jacquet.test"] = reading_of("garage-jacquet.test", powered_by="PHP/8.2.20")
        readings["auto-daniel.test"] = reading_of("auto-daniel.test", powered_by="PHP/8.2.12")
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)

        watch = client.get("/api/v1/site-care/watch", headers=auth_headers).json()

        assert [(line["title"], line["tone"], line["target"]["site_id"] is not None) for line in watch["today"]] == [
            ("Un site piraté", "red", True)
        ]
        assert watch["today"][0]["detail"].startswith("Bellanger Électricité, à Reims :")
        deadline = watch["deadlines"][0]
        assert deadline["title"] == "PHP 8.2 s’arrête le 31 décembre 2026"
        assert (deadline["site_count"], deadline["action_label"]) == (2, "Voir ces 2 prospects")
        assert deadline["target"] == {"site_id": None, "tab": "all", "kind": "late"}

    def test_the_watch_shows_each_site_that_changed_and_narrows_the_list_to_a_date(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        read_today: datetime = datetime.utcnow().replace(microsecond=0)
        _candidate(db, owner, core_search, "Bellanger Électricité", "bellanger-electricite.test")
        _candidate(db, owner, core_search, "Garage Jacquet", "garage-jacquet.test")
        _candidate(db, owner, core_search, "Auto Daniel", "auto-daniel.test")
        _candidate(db, owner, core_search, "Jardins Guillot", "jardins-guillot.test")
        readings["bellanger-electricite.test"] = reading_of(
            "bellanger-electricite.test",
            read_at=read_today,
            gambling_links=["bahis.example"],
            has_hidden_gambling_link=True,
        )
        readings["garage-jacquet.test"] = reading_of("garage-jacquet.test", read_at=read_today, powered_by="PHP/8.2.20")
        readings["auto-daniel.test"] = reading_of(
            "auto-daniel.test", read_at=read_today, powered_by="PHP/8.2.12", emails=[]
        )
        readings["jardins-guillot.test"] = reading_of("jardins-guillot.test", read_at=read_today)
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)

        watch = client.get("/api/v1/site-care/watch", headers=auth_headers).json()
        narrowed = client.get(f"{_SITES}?tab=all&watch_date=php-8.2", headers=auth_headers).json()
        date_gone_by = client.get(f"{_SITES}?tab=all&watch_date=php-9.9", headers=auth_headers).json()

        assert watch["summary_line"].startswith(
            "4 sites relus ces sept derniers jours. 1 nouveau souci. Prochaine date dans "
        )
        assert [
            (card["business_name"], card["kind_label"], card["sentence"], card["seen_label"], card["state"]["label"])
            for card in watch["new_issues"]
        ] == [
            (
                "Bellanger Électricité",
                "Site piraté",
                "Des liens cachés vers des casinos sur la page d’accueil",
                "Vu aujourd’hui",
                "À écrire",
            )
        ]
        assert watch["gone_sites"] == []
        date_card = watch["upcoming_dates"][0]
        assert (date_card["key"], date_card["title"], date_card["site_id"]) == (
            "php-8.2",
            "PHP 8.2 s’arrête le 31 décembre 2026",
            None,
        )
        assert (date_card["sites_label"], date_card["action_label"]) == (
            "2 sites, dont 1 avec une adresse email",
            "Voir les sites à contacter",
        )
        assert date_card["detail"] == "Après cette date, ces sites ne reçoivent plus de correctifs de sécurité."
        assert (narrowed["watch_date_label"], narrowed["matching_count"]) == (
            "PHP 8.2 s’arrête le 31 décembre 2026",
            2,
        )
        assert sorted(site["business_name"] for site in narrowed["sites"]) == ["Auto Daniel", "Garage Jacquet"]
        assert (date_gone_by["watch_date_label"], date_gone_by["matching_count"]) == (None, 4)

    def test_an_address_that_shows_gambling_openly_waits_for_a_look_by_hand(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        _candidate(db, owner, core_search, "Bellanger Électricité", "bellanger-electricite.test")
        _candidate(db, owner, core_search, "Garage Jacquet", "garage-jacquet.test")
        readings["bellanger-electricite.test"] = reading_of(
            "bellanger-electricite.test",
            host_on_another_domain="jeux.example",
            gambling_links=["jeux.example"],
            powered_by="PHP/5.6.40",
        )
        readings["garage-jacquet.test"] = reading_of("garage-jacquet.test", gambling_links=["casino.example"])
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)

        review = client.get(f"{_SITES}?tab=review", headers=auth_headers).json()["sites"]
        sheets = {
            site["business_name"]: client.get(f"{_SITES}/{site['id']}", headers=auth_headers).json() for site in review
        }

        assert {site["business_name"]: site["lead"]["sentence"] for site in review} == {
            "Bellanger Électricité": "L’adresse renvoie vers un site de jeux d’argent",
            "Garage Jacquet": "Lien visible vers un site de jeux d’argent",
        }
        assert sheets["Bellanger Électricité"]["unread_text"].startswith(
            "L’adresse du site renvoie aujourd’hui vers jeux.example, un site de jeux d’argent."
        )
        assert sheets["Garage Jacquet"]["unread_text"].startswith(
            "La page d’accueil montre des liens de jeux d’argent vers casino.example."
        )
        assert [
            (sheet["can_send"], sheet["message"], sheet["fixes"], sheet["good_line"]) for sheet in sheets.values()
        ] == [(False, None, [], None), (False, None, [], None)]

    def test_the_watch_drops_a_hacked_site_a_later_check_rules_out(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        _candidate(db, owner, core_search, "Bellanger Électricité", "bellanger-electricite.test")
        readings["bellanger-electricite.test"] = reading_of(
            "bellanger-electricite.test", gambling_links=["bahis.example"], has_hidden_gambling_link=True
        )
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
        lines_while_hacked = client.get("/api/v1/site-care/watch", headers=auth_headers).json()["today"]
        site = db.execute(select(SiteCareSite)).scalars().one()
        site.checked_at = datetime.utcnow() - timedelta(days=30)
        db.commit()
        readings["bellanger-electricite.test"] = reading_of(
            "bellanger-electricite.test", gambling_links=["jeux.example"], host_on_another_domain="jeux.example"
        )
        watch_service._next_pass_after = 0.0

        asyncio.run(watch_service.recheck_due_sites())

        db.refresh(site)
        assert [line["title"] for line in lines_while_hacked] == ["Un site piraté"]
        assert site.status == "doubtful_address"
        assert client.get("/api/v1/site-care/watch", headers=auth_headers).json()["today"] == []

    def test_a_hack_the_watch_reads_again_and_leaves_in_doubt_stays_on_the_sheet(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
    ) -> None:
        host = "bellanger-electricite.test"
        _candidate(db, owner, core_search, "Bellanger Électricité", host)
        readings[host] = reading_of(host, gambling_links=["bahis.example"], has_hidden_gambling_link=True)
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
        site = db.execute(select(SiteCareSite)).scalars().one()
        site.checked_at = naive_utc_now() - timedelta(days=30)
        db.commit()
        read_again_at: datetime = naive_utc_now().replace(microsecond=0)
        readings[host] = reading_of(
            host,
            hack_signs=[HackSign(kind=HackSignKind.OTHER_PAGE_FOR_GOOGLE.value, is_sure=False)],
            read_at=read_again_at,
        )
        watch_service._next_pass_after = 0.0

        asyncio.run(watch_service.recheck_due_sites())

        db.refresh(site)
        assert (site.checked_at, site.lead_point) == (read_again_at, PointKey.HACKED.value)

    def test_each_reading_of_a_site_knows_the_business_it_is_listed_for(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        core_search: ProspectSearch,
        readings: dict[str, SiteReading],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        businesses_read_for: list[ExpectedBusiness | None] = []
        read_site = HackSignReader.read_site

        async def read_site_noting_its_business(
            reader: SiteReader, website: str, business: ExpectedBusiness | None = None
        ) -> SiteReading:
            businesses_read_for.append(business)
            return await read_site(reader, website, business)

        monkeypatch.setattr(HackSignReader, "read_site", read_site_noting_its_business)
        host = "bellanger-electricite.test"
        _candidate(db, owner, core_search, "Bellanger Électricité", host)
        readings[host] = reading_of(host, gambling_links=["bahis.example"], has_hidden_gambling_link=True)
        _run_search(client, auth_headers, trades=[], country="FR", cities=[], count=10)
        site = db.execute(select(SiteCareSite)).scalars().one()
        client.post(f"{_SITES}/{site.id}/recheck", headers=auth_headers)
        site.checked_at = naive_utc_now() - timedelta(days=30)
        db.commit()
        watch_service._next_pass_after = 0.0

        asyncio.run(watch_service.recheck_due_sites())

        assert businesses_read_for == [ExpectedBusiness.of("Bellanger Électricité", "paysagiste", "Reims")] * 3

    def test_an_old_check_is_refreshed_and_a_site_that_fell_is_noted(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        site_to_write: dict[str, Any],
        readings: dict[str, SiteReading],
    ) -> None:
        site = db.get(SiteCareSite, site_to_write["id"])
        site.checked_at = datetime.utcnow() - timedelta(days=30)
        db.commit()
        readings["jardins-guillot.test"] = SiteReading(
            host="jardins-guillot.test", read_at=datetime.utcnow().replace(microsecond=0), error="ConnectError"
        )
        watch_service._next_pass_after = 0.0

        asyncio.run(watch_service.recheck_due_sites())

        db.refresh(site)
        kinds = list(db.execute(select(SiteCareWatchEvent.kind).where(SiteCareWatchEvent.site_id == site.id)).scalars())
        assert (site.status, kinds) == ("unreachable", ["unreachable"])
        sheet = client.get(f"{_SITES}/{site.id}", headers=auth_headers).json()
        assert sheet["tab"] == "review" and sheet["unread_text"].startswith("L’adresse du site ne mène plus nulle part")
        watch = client.get("/api/v1/site-care/watch", headers=auth_headers).json()
        assert watch["summary_line"] == "1 site relu ces sept derniers jours. 1 site disparu."
        assert [
            (card["site_id"], card["kind_label"], card["sentence"], card["seen_label"], card["state"]["label"])
            for card in watch["gone_sites"]
        ] == [(site.id, "Site disparu", "Son adresse ne mène plus nulle part", "Vu aujourd’hui", "À revoir")]
        assert watch["new_issues"] == []
