"""The search of each night: when it is launched, where it looks, when it stops and what its owner is told."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from models.user import User
from services.notification_service import NotificationService

from devleadhunter_site_care.catalog import SearchOrigin
from devleadhunter_site_care.french_departments import FrenchDepartments
from devleadhunter_site_care.migrations import add_site_care_night_search, reread_site_care_unkept_map_businesses
from devleadhunter_site_care.models.map_business import SiteCareMapBusiness
from devleadhunter_site_care.models.search import SiteCareSearch
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services import night_search_service as night_search_service_module
from devleadhunter_site_care.services.night_search_service import NightHours, night_search_service
from devleadhunter_site_care.services.owner_settings_service import NightSearchSettings, owner_settings_service

_SETTINGS = "/api/v1/site-care/settings"
_SEARCHES = "/api/v1/site-care/searches"
_QUARTER_TO_MIDNIGHT_IN_PARIS: datetime = datetime(2026, 12, 1, 22, 45)
_THREE_IN_THE_NIGHT_IN_PARIS: datetime = datetime(2026, 12, 2, 2, 0)
_HALF_PAST_SEVEN_IN_PARIS: datetime = datetime(2026, 12, 2, 6, 30)
_NOON_IN_PARIS: datetime = datetime(2026, 12, 2, 11, 0)
_OPENING_OF_THAT_NIGHT: datetime = datetime(2026, 12, 1, 22, 30)


@pytest.fixture(autouse=True)
def night_sessions(engine: Engine, monkeypatch: pytest.MonkeyPatch, background_sessions: None) -> None:
    """The nightly search opens its own sessions: they go to the test's database."""
    monkeypatch.setattr(night_search_service_module, "SessionLocal", sessionmaker(bind=engine))


@pytest.fixture
def notifications_sent(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What the nightly search hands to the core's notifications, instead of a real push."""
    sent: list[dict[str, Any]] = []

    async def notify(_self: NotificationService, **notification: Any) -> None:
        sent.append(notification)

    monkeypatch.setattr(NotificationService, "notify_module_event", notify)
    return sent


def _past_search(db: Session, owner: User, **columns: Any) -> SiteCareSearch:
    """A search the owner launched by hand some day and that ended since, unless the columns say otherwise."""
    by_hand_and_ended: dict[str, Any] = {
        "source": "open_map",
        "departments": ["35"],
        "families": ["craft"],
        "collected_departments": ["35"],
        "keep_rule": "security",
        "requested_count": 10,
        "status": "completed",
    }
    search = SiteCareSearch(user_id=owner.id, **(by_hand_and_ended | columns))
    db.add(search)
    db.commit()
    return search


def _listed_business(db: Session, owner: User, host: str, department: str, **columns: Any) -> SiteCareMapBusiness:
    """A business the open map listed in a département, not read unless the columns say so."""
    business = SiteCareMapBusiness(
        user_id=owner.id,
        department=department,
        family="craft",
        map_reference=f"node/{host}"[:32],
        business_name=host,
        website=f"https://www.{host}",
        host=host,
        **columns,
    )
    db.add(business)
    db.commit()
    return business


def _searches_of_the_night(db: Session) -> list[SiteCareSearch]:
    db.expire_all()
    return list(
        db.execute(
            select(SiteCareSearch).where(SiteCareSearch.origin == SearchOrigin.NIGHT.value).order_by(SiteCareSearch.id)
        ).scalars()
    )


class TestNightHours:
    def test_a_search_is_launched_from_half_past_eleven_to_five_in_paris(self) -> None:
        assert NightHours.launch_night_of(datetime(2026, 12, 1, 22, 29)) is None
        assert NightHours.launch_night_of(datetime(2026, 12, 1, 22, 30)) == _OPENING_OF_THAT_NIGHT
        assert NightHours.launch_night_of(_THREE_IN_THE_NIGHT_IN_PARIS) == _OPENING_OF_THAT_NIGHT
        assert NightHours.launch_night_of(datetime(2026, 12, 2, 4, 0)) is None
        assert NightHours.launch_night_of(_NOON_IN_PARIS) is None

    def test_the_night_follows_paris_time_in_summer_too(self) -> None:
        assert NightHours.launch_night_of(datetime(2026, 7, 1, 21, 30)) == datetime(2026, 7, 1, 21, 30)
        assert NightHours.launch_night_of(datetime(2026, 7, 1, 21, 29)) is None

    def test_the_night_ends_at_seven(self) -> None:
        assert NightHours.is_night(_QUARTER_TO_MIDNIGHT_IN_PARIS)
        assert NightHours.is_night(datetime(2026, 12, 2, 5, 59))
        assert not NightHours.is_night(datetime(2026, 12, 2, 6, 0))
        assert not NightHours.is_night(_NOON_IN_PARIS)


class TestNextDepartments:
    def test_the_order_goes_through_every_departement_once_starting_from_rennes(self) -> None:
        order = FrenchDepartments.NEAREST_TO_RENNES_FIRST

        assert order[0] == "35"
        assert len(order) == len(set(order)) == len(FrenchDepartments.NAMES)
        assert set(order) == set(FrenchDepartments.NAMES)

    def test_the_departements_with_sites_left_to_read_come_before_those_never_gone_through(
        self, db: Session, owner: User
    ) -> None:
        _past_search(db, owner, collected_departments=["35", "53"])
        _listed_business(db, owner, "plomberie-guillot.test", "35", read_at=datetime(2026, 11, 12), was_kept=False)
        _listed_business(db, owner, "toiture-morel.test", "29")
        _listed_business(db, owner, "garage-jacquet.test", "22")
        _listed_business(db, owner, "menuiserie-dupont.test", "22", read_at=datetime(2026, 11, 12), was_kept=True)

        assert night_search_service.next_departments(db, owner.id, 4) == ["22", "29", "56", "44"]
        assert night_search_service.next_departments(db, owner.id, 1) == ["22"]

    def test_nothing_is_left_once_every_departement_was_read(self, db: Session, owner: User) -> None:
        _past_search(db, owner, collected_departments=list(FrenchDepartments.NAMES))

        assert night_search_service.next_departments(db, owner.id, 4) == []
        assert night_search_service.next_zone_label(db, owner.id, NightSearchSettings()) == (
            "Tous les départements ont été parcourus."
        )


class TestLaunch:
    def test_an_owner_who_searched_once_gets_a_search_each_night(self, db: Session, owner: User) -> None:
        _past_search(db, owner)

        launched = night_search_service.launch_due_searches(_QUARTER_TO_MIDNIGHT_IN_PARIS)

        (search,) = _searches_of_the_night(db)
        assert launched == [search.id]
        assert (search.source, search.keep_rule, search.status) == ("open_map", "security", "pending")
        assert search.departments == ["53", "22", "56", "44"]
        assert len(search.families) == 5 and search.requested_count == 2000

    def test_a_night_launches_one_search_only(self, db: Session, owner: User) -> None:
        _past_search(db, owner)
        night_search_service.launch_due_searches(_QUARTER_TO_MIDNIGHT_IN_PARIS)
        (search,) = _searches_of_the_night(db)
        search.status = "completed"
        db.commit()

        assert night_search_service.launch_due_searches(_THREE_IN_THE_NIGHT_IN_PARIS) == []
        assert len(_searches_of_the_night(db)) == 1

    def test_nothing_is_launched_by_day_nor_for_someone_who_never_searched(self, db: Session, owner: User) -> None:
        assert night_search_service.launch_due_searches(_QUARTER_TO_MIDNIGHT_IN_PARIS) == []
        _past_search(db, owner)

        assert night_search_service.launch_due_searches(_NOON_IN_PARIS) == []
        assert _searches_of_the_night(db) == []

    def test_an_owner_who_switched_it_off_gets_none(self, db: Session, owner: User) -> None:
        _past_search(db, owner)
        settings = owner_settings_service.get(db, owner.id)
        settings.night_search = NightSearchSettings(is_on=False)
        owner_settings_service.save(db, owner.id, settings)

        assert night_search_service.launch_due_searches(_QUARTER_TO_MIDNIGHT_IN_PARIS) == []

    def test_a_night_goes_through_as_many_departements_as_the_owner_asked(self, db: Session, owner: User) -> None:
        _past_search(db, owner)
        settings = owner_settings_service.get(db, owner.id)
        settings.night_search = NightSearchSettings.within_bounds(is_on=True, department_count=2)
        owner_settings_service.save(db, owner.id, settings)

        night_search_service.launch_due_searches(_QUARTER_TO_MIDNIGHT_IN_PARIS)

        assert _searches_of_the_night(db)[0].departments == ["53", "22"]

    def test_a_search_still_running_delays_the_one_of_the_night(self, db: Session, owner: User) -> None:
        running = _past_search(db, owner, status="running")

        assert night_search_service.launch_due_searches(_QUARTER_TO_MIDNIGHT_IN_PARIS) == []

        running.status = "completed"
        db.commit()
        assert len(night_search_service.launch_due_searches(_THREE_IN_THE_NIGHT_IN_PARIS)) == 1


class TestRetry:
    @staticmethod
    def _break_latest_search(db: Session, broke_at: datetime) -> SiteCareSearch:
        """The latest search of the night, broken at ``broke_at`` before reading a site."""
        latest_search: SiteCareSearch = _searches_of_the_night(db)[-1]
        latest_search.status = "failed"
        latest_search.completed_at = broke_at
        db.commit()
        return latest_search

    def test_a_search_of_the_night_that_broke_is_launched_again_twenty_minutes_later(
        self, db: Session, owner: User
    ) -> None:
        _past_search(db, owner)
        night_search_service.launch_due_searches(_QUARTER_TO_MIDNIGHT_IN_PARIS)
        broke_at: datetime = _QUARTER_TO_MIDNIGHT_IN_PARIS + timedelta(minutes=5)
        broken_search: SiteCareSearch = self._break_latest_search(db, broke_at)

        assert night_search_service.launch_due_searches(broke_at + timedelta(minutes=19)) == []
        launched = night_search_service.launch_due_searches(broke_at + timedelta(minutes=20))

        first_search, second_search = _searches_of_the_night(db)
        assert first_search.id == broken_search.id and launched == [second_search.id]
        assert second_search.departments == first_search.departments
        assert second_search.status == "pending"

    def test_a_night_stops_launching_after_eight_searches(self, db: Session, owner: User) -> None:
        _past_search(db, owner)
        instant: datetime = _QUARTER_TO_MIDNIGHT_IN_PARIS
        for _ in range(11):
            night_search_service.launch_due_searches(instant)
            self._break_latest_search(db, instant)
            instant += timedelta(minutes=20)

        assert len(_searches_of_the_night(db)) == 8

    def test_a_search_that_broke_before_reading_a_site_is_not_told_to_its_owner(
        self, db: Session, owner: User, notifications_sent: list[dict[str, Any]]
    ) -> None:
        _past_search(db, owner, origin="night", status="failed")

        assert asyncio.run(night_search_service.announce_finished_searches()) == 0
        assert notifications_sent == []


class TestMissedNight:
    def test_the_owner_reads_that_the_night_brought_nothing_once_it_is_over(self, db: Session, owner: User) -> None:
        _past_search(db, owner)
        _past_search(db, owner, origin="night", status="failed", created_at=_QUARTER_TO_MIDNIGHT_IN_PARIS)

        assert night_search_service.missed_night_note(db, owner.id, _THREE_IN_THE_NIGHT_IN_PARIS) is None
        assert night_search_service.missed_night_note(db, owner.id, _NOON_IN_PARIS) == (
            "Pas de recherche cette nuit, reprise ce soir"
        )

    def test_a_night_that_read_sites_says_nothing(self, db: Session, owner: User) -> None:
        _past_search(db, owner)
        _past_search(
            db, owner, origin="night", status="failed", checked_count=40, created_at=_QUARTER_TO_MIDNIGHT_IN_PARIS
        )

        assert night_search_service.missed_night_note(db, owner.id, _NOON_IN_PARIS) is None

    def test_nothing_is_said_to_an_owner_who_expects_no_search(self, db: Session, owner: User) -> None:
        assert night_search_service.missed_night_note(db, owner.id, _NOON_IN_PARIS) is None

        _past_search(db, owner)
        settings = owner_settings_service.get(db, owner.id)
        settings.night_search = NightSearchSettings(is_on=False)
        owner_settings_service.save(db, owner.id, settings)

        assert night_search_service.missed_night_note(db, owner.id, _NOON_IN_PARIS) is None


class TestDawn:
    def test_a_search_of_the_night_still_running_at_dawn_is_stopped(self, db: Session, owner: User) -> None:
        _past_search(db, owner)
        night_search_service.launch_due_searches(_QUARTER_TO_MIDNIGHT_IN_PARIS)

        assert night_search_service.stop_searches_at_dawn(_THREE_IN_THE_NIGHT_IN_PARIS) == 0
        assert night_search_service.stop_searches_at_dawn(_HALF_PAST_SEVEN_IN_PARIS) == 1

        (search,) = _searches_of_the_night(db)
        assert (search.status, search.completed_at) == ("completed", _HALF_PAST_SEVEN_IN_PARIS)
        assert search.note == "Recherche de la nuit arrêtée au lever du jour. La suite la nuit prochaine."

    def test_a_search_launched_by_hand_runs_on_by_day(self, db: Session, owner: User) -> None:
        by_hand = _past_search(db, owner, status="running")

        assert night_search_service.stop_searches_at_dawn(_NOON_IN_PARIS) == 0
        db.refresh(by_hand)
        assert by_hand.status == "running"


class TestReport:
    @staticmethod
    def _kept_site(db: Session, owner: User, search: SiteCareSearch, host: str, kinds_filter: str) -> None:
        db.add(
            SiteCareSite(
                user_id=owner.id,
                search_id=search.id,
                business_name=host,
                website=f"https://www.{host}",
                host=host,
                status="to_write",
                kinds_filter=kinds_filter,
                page_slug=host,
            )
        )
        db.commit()

    def test_the_owner_is_told_once_what_the_night_brought(
        self, db: Session, owner: User, notifications_sent: list[dict[str, Any]]
    ) -> None:
        search = _past_search(db, owner, origin="night", checked_count=196, imported_count=2)
        self._kept_site(db, owner, search, "jardins-guillot.test", ",hack,security,")
        self._kept_site(db, owner, search, "garage-jacquet.test", ",risk,")

        assert asyncio.run(night_search_service.announce_finished_searches()) == 1
        assert asyncio.run(night_search_service.announce_finished_searches()) == 0

        (notification,) = notifications_sent
        assert notification["title"] == "Recherche de la nuit"
        assert notification["body"] == "🛠️ Entretien de sites · Cette nuit : 196 sites lus, 2 gardés, dont 1 piraté."
        assert (notification["level"], notification["url"]) == ("warning", "/dashboard/site-care")
        assert notification["payload"] == {"kind": "night_search", "search_id": search.id}

    def test_a_night_without_a_hacked_site_or_cut_by_an_error_says_so(
        self, db: Session, owner: User, notifications_sent: list[dict[str, Any]]
    ) -> None:
        _past_search(db, owner, origin="night", checked_count=1, imported_count=0)
        _past_search(db, owner, origin="night", checked_count=40, imported_count=3, status="failed")

        asyncio.run(night_search_service.announce_finished_searches())

        assert [(notification["level"], notification["body"]) for notification in notifications_sent] == [
            ("info", "🛠️ Entretien de sites · Cette nuit : 1 site lu, 0 gardé, aucun piraté."),
            (
                "info",
                "🛠️ Entretien de sites · Cette nuit : 40 sites lus, 3 gardés, aucun piraté. "
                "La recherche s’est arrêtée sur une erreur.",
            ),
        ]

    def test_a_search_by_hand_or_still_running_is_not_announced(
        self, db: Session, owner: User, notifications_sent: list[dict[str, Any]]
    ) -> None:
        _past_search(db, owner)
        _past_search(db, owner, origin="night", status="running")

        assert asyncio.run(night_search_service.announce_finished_searches()) == 0
        assert notifications_sent == []


class TestSettings:
    def test_the_nightly_search_is_on_by_default_and_says_where_it_goes_next(
        self, client: TestClient, auth_headers: dict[str, str], site_care_module_switched_on: Any
    ) -> None:
        night_search = client.get(_SETTINGS, headers=auth_headers).json()["night_search"]

        assert (night_search["is_enabled"], night_search["departments_per_night"]) == (True, 4)
        assert night_search["label"] == "Chercher de nouveaux sites chaque nuit"
        assert night_search["departments_label"] == "Départements par nuit"
        assert night_search["department_count_choices"] == [1, 2, 3, 4, 5, 6, 7, 8]
        assert night_search["next_zone_label"] == (
            "Prochaine nuit : Ille-et-Vilaine (35), Mayenne (53), Côtes-d’Armor (22), Morbihan (56)."
        )

    def test_the_owner_switches_it_off_or_changes_how_far_a_night_goes(
        self, client: TestClient, auth_headers: dict[str, str], site_care_module_switched_on: Any
    ) -> None:
        settings = client.get(_SETTINGS, headers=auth_headers).json()
        settings["night_search"] = {"is_enabled": False, "departments_per_night": 2}

        saved = client.put(_SETTINGS, json=settings, headers=auth_headers)

        assert saved.status_code == 200, saved.text
        assert (saved.json()["night_search"]["is_enabled"], saved.json()["night_search"]["departments_per_night"]) == (
            False,
            2,
        )
        assert saved.json()["night_search"]["next_zone_label"] == "Prochaine nuit : Ille-et-Vilaine (35), Mayenne (53)."

    def test_an_application_that_does_not_know_the_nightly_search_leaves_it_as_it_is(
        self, client: TestClient, auth_headers: dict[str, str], site_care_module_switched_on: Any
    ) -> None:
        settings = client.get(_SETTINGS, headers=auth_headers).json()
        settings["night_search"] = {"is_enabled": False, "departments_per_night": 6}
        client.put(_SETTINGS, json=settings, headers=auth_headers)
        del settings["night_search"]

        saved = client.put(_SETTINGS, json=settings, headers=auth_headers).json()

        assert (saved["night_search"]["is_enabled"], saved["night_search"]["departments_per_night"]) == (False, 6)

    def test_a_night_cannot_go_through_more_than_eight_departements(
        self, client: TestClient, auth_headers: dict[str, str], site_care_module_switched_on: Any
    ) -> None:
        settings = client.get(_SETTINGS, headers=auth_headers).json()
        settings["night_search"] = {"is_enabled": True, "departments_per_night": 9}

        assert client.put(_SETTINGS, json=settings, headers=auth_headers).status_code == 422

    def test_a_search_of_the_night_is_shown_as_one_and_stopped_like_any_other(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        site_care_module_switched_on: Any,
    ) -> None:
        _past_search(db, owner)
        night_search_service.launch_due_searches(_QUARTER_TO_MIDNIGHT_IN_PARIS)

        current = client.get(f"{_SEARCHES}/current", headers=auth_headers).json()
        stopped = client.post(f"{_SEARCHES}/current/stop", headers=auth_headers).json()

        assert (current["origin_label"], current["status"]) == ("Recherche de la nuit", "pending")
        assert (stopped["status"], stopped["origin_label"]) == ("completed", "Recherche de la nuit")


class TestMigrations:
    def test_the_columns_of_the_nightly_search_are_added_once_with_their_defaults(self, tmp_path: Path) -> None:
        engine = create_engine(f"sqlite:///{tmp_path / 'before.db'}")
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE site_care_searches (id INTEGER PRIMARY KEY, user_id INTEGER)"))
            connection.execute(text("CREATE TABLE site_care_owner_settings (id INTEGER PRIMARY KEY, user_id INTEGER)"))
            connection.execute(text("INSERT INTO site_care_searches (id, user_id) VALUES (1, 1)"))
            connection.execute(text("INSERT INTO site_care_owner_settings (id, user_id) VALUES (1, 1)"))

        add_site_care_night_search.run_migration(engine)
        add_site_care_night_search.run_migration(engine)

        assert {"origin", "announced_at"} <= {
            column["name"] for column in inspect(engine).get_columns("site_care_searches")
        }
        with engine.connect() as connection:
            assert connection.execute(text("SELECT origin, announced_at FROM site_care_searches")).all() == [
                ("owner", None)
            ]
            assert connection.execute(
                text("SELECT is_night_search_on, night_search_department_count FROM site_care_owner_settings")
            ).all() == [(1, 4)]

    def test_the_sites_read_and_not_kept_before_the_new_signs_wait_to_be_read_again(
        self, db: Session, engine: Engine, owner: User
    ) -> None:
        before_the_new_signs = datetime(2026, 11, 12, 17, 0)
        not_kept = _listed_business(
            db, owner, "plomberie-guillot.test", "35", read_at=before_the_new_signs, was_kept=False
        )
        kept = _listed_business(db, owner, "toiture-morel.test", "35", read_at=before_the_new_signs, was_kept=True)
        never_read = _listed_business(db, owner, "garage-jacquet.test", "35")
        read_since = _listed_business(
            db, owner, "menuiserie-dupont.test", "35", read_at=datetime(2026, 12, 2, 1, 0), was_kept=False
        )

        reread_site_care_unkept_map_businesses.run_migration(engine)
        reread_site_care_unkept_map_businesses.run_migration(engine)

        db.expire_all()
        assert (not_kept.read_at, not_kept.was_kept) == (None, None)
        assert (kept.read_at, kept.was_kept) == (before_the_new_signs, True)
        assert never_read.read_at is None
        assert (read_since.read_at, read_since.was_kept) == (datetime(2026, 12, 2, 1, 0), False)

    def test_a_database_without_the_open_map_s_table_is_left_alone(self, tmp_path: Path) -> None:
        engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")

        reread_site_care_unkept_map_businesses.run_migration(engine)

        assert not inspect(engine).has_table("site_care_map_businesses")
