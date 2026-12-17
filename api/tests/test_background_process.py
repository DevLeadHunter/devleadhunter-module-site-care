"""The background work apart from the API: what the API watches over, what the process does, when each stops."""

from __future__ import annotations

import asyncio
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import reading_of
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from core.clock import naive_utc_now
from core.product_modules.module_at_work import ModuleAtWork
from models.user import User

from devleadhunter_site_care import background_process
from devleadhunter_site_care.background_process import MemoryCeiling, SingleProcessLock, StartingApi
from devleadhunter_site_care.catalog import KeepRule, SearchSource
from devleadhunter_site_care.models.search import SiteCareSearch
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services import background_work as background_work_module
from devleadhunter_site_care.services import night_search_service as night_search_service_module
from devleadhunter_site_care.services import worker as worker_module
from devleadhunter_site_care.services.background_process_keeper import BackgroundProcessKeeper
from devleadhunter_site_care.services.background_work import BackgroundWork, WorkOutcome, background_work
from devleadhunter_site_care.services.open_map import OpenMapAnswer
from devleadhunter_site_care.services.search_service import SearchRequest, search_service
from devleadhunter_site_care.services.site_reader import SiteReader, SiteReading
from devleadhunter_site_care.services.watch_service import WatchService, watch_service
from devleadhunter_site_care.services.worker import SiteCareWorker

_NOON_IN_PARIS: datetime = datetime(2026, 12, 2, 11, 0)
_MIDNIGHT_IN_PARIS: datetime = datetime(2026, 12, 1, 23, 0)


class FakeProcess:
    """A process the keeper started, ended by the test or when it is asked to."""

    def __init__(self, *, ends_when_asked: bool = True) -> None:
        self.exit_code: int | None = None
        self.was_asked_to_end: bool = False
        self.was_killed: bool = False
        self._ends_when_asked: bool = ends_when_asked

    def poll(self) -> int | None:
        return self.exit_code

    def terminate(self) -> None:
        self.was_asked_to_end = True
        if self._ends_when_asked:
            self.exit_code = -15

    def kill(self) -> None:
        self.was_killed = True
        self.exit_code = -9

    def wait(self, timeout: float | None = None) -> int:
        if self.exit_code is None:
            raise subprocess.TimeoutExpired("background_process", timeout or 0.0)
        return self.exit_code


class StartedProcesses:
    """Starts fake processes for a keeper and remembers them, on a clock the test moves."""

    def __init__(self, *, ends_when_asked: bool = True) -> None:
        self.started: list[FakeProcess] = []
        self.seconds: float = 1000.0
        self._ends_when_asked: bool = ends_when_asked

    def start(self) -> FakeProcess:
        self.started.append(FakeProcess(ends_when_asked=self._ends_when_asked))
        return self.started[-1]

    def seconds_now(self) -> float:
        return self.seconds

    def keeper(self) -> BackgroundProcessKeeper:
        return BackgroundProcessKeeper(start_process=self.start, seconds_now=self.seconds_now)


@pytest.fixture
def work_sessions(engine: Engine, monkeypatch: pytest.MonkeyPatch, background_sessions: None) -> None:
    """The background work opens its own sessions: they go to the test's database."""
    session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(background_work_module, "SessionLocal", session_factory)
    monkeypatch.setattr(night_search_service_module, "SessionLocal", session_factory)
    monkeypatch.setattr(BackgroundWork, "_is_night_now", staticmethod(lambda: True))


@pytest.fixture
def healthy_sites(monkeypatch: pytest.MonkeyPatch, emails_found_on_sites: dict[str, str]) -> dict[str, SiteReading]:
    """What each site answers when it is read; a host missing here is a healthy site."""
    answer_by_host: dict[str, SiteReading] = {}

    async def read(_self: SiteReader, website: str) -> SiteReading:
        host: str = website.split("//")[-1].strip("/").removeprefix("www.")
        return answer_by_host.get(host, reading_of(host, read_at=naive_utc_now()))

    monkeypatch.setattr(SiteReader, "read", read)
    return answer_by_host


def _two_plumbers() -> str:
    """The open map's answer for a département with two plumbers who have a site."""
    lines: list[str] = ["\t".join(OpenMapAnswer.COLUMNS)]
    for number, (name, host) in enumerate(
        (("Plomberie Guillot", "plomberie-guillot.test"), ("Plomberie Morel", "plomberie-morel.test")), start=1
    ):
        cells: dict[str, str] = {
            "::type": "node",
            "::id": str(number),
            "name": name,
            "craft": "plumber",
            "website": f"https://www.{host}",
            "addr:city": "Rennes",
        }
        lines.append("\t".join(cells.get(column, "") for column in OpenMapAnswer.COLUMNS))
    return "\n".join(lines) + "\n"


def _search_on_the_open_map(db: Session, owner: User) -> SiteCareSearch:
    return search_service.create(
        db,
        owner.id,
        SearchRequest(
            requested_count=10, source=SearchSource.OPEN_MAP, departments=["35"], keep_rule=KeepRule.EVERY_SITE
        ),
    )


class TestKeeper:
    def test_one_process_is_started_and_no_second_while_it_runs(self) -> None:
        processes = StartedProcesses()
        keeper = processes.keeper()

        assert keeper.keep_running() and keeper.keep_running()
        assert len(processes.started) == 1 and keeper.is_running()

    def test_a_process_that_ended_with_nothing_left_is_started_again_when_asked(self) -> None:
        processes = StartedProcesses()
        keeper = processes.keeper()
        keeper.keep_running()
        processes.seconds += 3600
        processes.started[0].exit_code = int(WorkOutcome.NOTHING_LEFT)

        assert not keeper.is_running()
        assert keeper.keep_running()
        assert len(processes.started) == 2

    def test_a_process_that_stopped_to_hand_over_is_started_again_at_once(self) -> None:
        processes = StartedProcesses()
        keeper = processes.keeper()
        keeper.keep_running()
        processes.seconds += 3600
        processes.started[0].exit_code = int(WorkOutcome.STOPPED_EARLY)

        assert keeper.keep_running()
        assert len(processes.started) == 2

    @pytest.mark.parametrize("exit_code", [1, int(WorkOutcome.MADE_NO_PROGRESS), -9])
    def test_a_process_that_failed_is_left_alone_for_ten_minutes(self, exit_code: int) -> None:
        processes = StartedProcesses()
        keeper = processes.keeper()
        keeper.keep_running()
        processes.seconds += 3600
        processes.started[0].exit_code = exit_code

        assert not keeper.keep_running()
        processes.seconds += 599
        assert not keeper.keep_running()
        processes.seconds += 2
        assert keeper.keep_running()
        assert len(processes.started) == 2

    def test_a_process_that_found_nothing_to_do_is_not_started_again_right_away(self) -> None:
        processes = StartedProcesses()
        keeper = processes.keeper()
        keeper.keep_running()
        processes.seconds += 2
        processes.started[0].exit_code = int(WorkOutcome.NOTHING_LEFT)

        assert not keeper.keep_running()
        processes.seconds += 61
        assert keeper.keep_running()

    def test_stopping_asks_the_process_to_end(self) -> None:
        processes = StartedProcesses()
        keeper = processes.keeper()
        keeper.keep_running()

        keeper.stop()

        assert processes.started[0].was_asked_to_end and not processes.started[0].was_killed
        assert not keeper.is_running()

    def test_a_process_that_does_not_end_when_asked_is_killed(self) -> None:
        processes = StartedProcesses(ends_when_asked=False)
        keeper = processes.keeper()
        keeper.keep_running()

        keeper.stop()

        assert processes.started[0].was_killed

    def test_stopping_with_no_process_does_nothing(self) -> None:
        processes = StartedProcesses()

        processes.keeper().stop()

        assert processes.started == []


class TestWorker:
    @staticmethod
    def _worker(
        monkeypatch: pytest.MonkeyPatch, processes: StartedProcesses, *, is_work_waiting: bool
    ) -> SiteCareWorker:
        """A worker whose checks touch no database: the nightly search has nothing to do, work waits or not."""

        async def announce_nothing() -> int:
            return 0

        monkeypatch.setattr(worker_module.night_search_service, "launch_due_searches", lambda: [])
        monkeypatch.setattr(worker_module.night_search_service, "stop_searches_at_dawn", lambda: 0)
        monkeypatch.setattr(worker_module.night_search_service, "announce_finished_searches", announce_nothing)
        monkeypatch.setattr(
            worker_module.send_service, "reopen_sites_whose_first_message_did_not_arrive", announce_nothing
        )
        monkeypatch.setattr(worker_module.background_work, "is_waiting", lambda: is_work_waiting)
        return SiteCareWorker(processes.keeper())

    def test_the_process_is_started_when_work_is_waiting(self, monkeypatch: pytest.MonkeyPatch) -> None:
        processes = StartedProcesses()
        worker = self._worker(monkeypatch, processes, is_work_waiting=True)

        assert asyncio.run(worker.run_once())
        assert len(processes.started) == 1

    def test_no_process_is_started_while_nothing_waits(self, monkeypatch: pytest.MonkeyPatch) -> None:
        processes = StartedProcesses()
        worker = self._worker(monkeypatch, processes, is_work_waiting=False)

        assert not asyncio.run(worker.run_once())
        assert processes.started == []

    def test_each_check_gives_back_the_sites_whose_first_message_did_not_arrive(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        processes = StartedProcesses()
        worker = self._worker(monkeypatch, processes, is_work_waiting=False)
        checks: list[str] = []

        async def reopen_sites() -> int:
            checks.append("first messages that did not arrive")
            return 0

        monkeypatch.setattr(worker_module.send_service, "reopen_sites_whose_first_message_did_not_arrive", reopen_sites)

        asyncio.run(worker.run_once())

        assert checks == ["first messages that did not arrive"]

    def test_a_check_that_fails_is_logged_and_the_loop_goes_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        processes = StartedProcesses()
        worker = self._worker(monkeypatch, processes, is_work_waiting=True)

        def database_is_away() -> bool:
            raise RuntimeError("base injoignable")

        monkeypatch.setattr(worker_module.background_work, "is_waiting", database_is_away)

        assert not asyncio.run(worker.run_once())

    def test_the_process_ends_with_the_loop_the_core_cancels(self, monkeypatch: pytest.MonkeyPatch) -> None:
        processes = StartedProcesses()
        worker = self._worker(monkeypatch, processes, is_work_waiting=True)

        async def switch_the_module_off_after_a_check() -> None:
            loop_of_the_module = asyncio.create_task(worker.run_forever())
            while not processes.started:
                await asyncio.sleep(0.01)
            loop_of_the_module.cancel()
            await asyncio.gather(loop_of_the_module, return_exceptions=True)

        asyncio.run(switch_the_module_off_after_a_check())

        assert processes.started[0].was_asked_to_end


class TestWork:
    def test_a_search_is_worth_a_process_at_any_hour_an_old_check_only_at_night(
        self, db: Session, owner: User, work_sessions: None, open_map_answers: dict[str, str], healthy_sites: Any
    ) -> None:
        assert not background_work.is_waiting(_NOON_IN_PARIS)

        search = _search_on_the_open_map(db, owner)
        assert background_work.is_waiting(_NOON_IN_PARIS)

        open_map_answers["35"] = _two_plumbers()
        asyncio.run(background_work.run_until_nothing_is_left(lambda: False))
        db.refresh(search)
        assert search.status == "completed"
        assert not background_work.is_waiting(_MIDNIGHT_IN_PARIS)

        for site in db.execute(select(SiteCareSite)).scalars():
            site.checked_at = naive_utc_now() - timedelta(days=30)
        db.commit()
        assert not background_work.is_waiting(_NOON_IN_PARIS)
        assert background_work.is_waiting(_MIDNIGHT_IN_PARIS)

    def test_the_work_goes_on_until_no_search_runs_and_no_check_is_old(
        self, db: Session, owner: User, work_sessions: None, open_map_answers: dict[str, str], healthy_sites: Any
    ) -> None:
        open_map_answers["35"] = _two_plumbers()
        _search_on_the_open_map(db, owner)
        asyncio.run(background_work.run_until_nothing_is_left(lambda: False))
        sites = list(db.execute(select(SiteCareSite).order_by(SiteCareSite.id)).scalars())
        a_month_ago = naive_utc_now() - timedelta(days=30)
        for site in sites:
            site.checked_at = a_month_ago
        db.commit()
        _search_on_the_open_map(db, owner)

        outcome = asyncio.run(background_work.run_until_nothing_is_left(lambda: False))

        db.expire_all()
        assert outcome == WorkOutcome.NOTHING_LEFT
        assert list(db.execute(select(SiteCareSite.host).order_by(SiteCareSite.id)).scalars()) == [
            "plomberie-guillot.test",
            "plomberie-morel.test",
        ]
        assert all(site.checked_at > a_month_ago for site in sites)
        assert [search.status for search in db.execute(select(SiteCareSearch)).scalars()] == ["completed", "completed"]
        assert watch_service.due_site_count(db) == 0

    def test_by_day_the_old_checks_wait_even_for_a_process_at_work(
        self, db: Session, owner: User, work_sessions: None, healthy_sites: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        search = _search_on_the_open_map(db, owner)
        asyncio.run(background_work.run_until_nothing_is_left(lambda: False))
        for site in db.execute(select(SiteCareSite)).scalars():
            site.checked_at = naive_utc_now() - timedelta(days=30)
        db.commit()
        due_site_count: int = watch_service.due_site_count(db)
        monkeypatch.setattr(BackgroundWork, "_is_night_now", staticmethod(lambda: False))

        outcome = asyncio.run(background_work.run_until_nothing_is_left(lambda: False))

        db.refresh(search)
        assert outcome == WorkOutcome.NOTHING_LEFT
        assert watch_service.due_site_count(db) == due_site_count

    def test_the_work_stops_between_two_passes_when_asked(
        self, db: Session, owner: User, work_sessions: None, healthy_sites: Any
    ) -> None:
        search = _search_on_the_open_map(db, owner)

        outcome = asyncio.run(background_work.run_until_nothing_is_left(lambda: True))

        db.refresh(search)
        assert (outcome, search.status) == (WorkOutcome.STOPPED_EARLY, "pending")

    def test_old_checks_that_do_not_get_fewer_end_the_work_instead_of_spinning(
        self,
        db: Session,
        owner: User,
        work_sessions: None,
        open_map_answers: dict[str, str],
        healthy_sites: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        open_map_answers["35"] = _two_plumbers()
        _search_on_the_open_map(db, owner)
        asyncio.run(background_work.run_until_nothing_is_left(lambda: False))
        for site in db.execute(select(SiteCareSite)).scalars():
            site.checked_at = naive_utc_now() - timedelta(days=30)
        db.commit()

        async def read_nothing(_self: WatchService) -> None:
            return None

        monkeypatch.setattr(WatchService, "recheck_due_sites_at_once", read_nothing)

        assert asyncio.run(background_work.run_until_nothing_is_left(lambda: False)) == WorkOutcome.MADE_NO_PROGRESS


class TestProcess:
    def test_the_memory_held_is_read_from_the_system_s_status_of_the_process(self, tmp_path: Path) -> None:
        own_status = tmp_path / "status"
        own_status.write_text(
            "Name:\tpython\nVmPeak:\t  900000 kB\nVmRSS:\t  204800 kB\nThreads:\t4\n", encoding="utf-8"
        )

        assert MemoryCeiling.megabytes_held(own_status) == 200
        assert MemoryCeiling.megabytes_held(tmp_path / "missing") is None

    def test_the_ceiling_is_reached_only_past_the_megabytes_allowed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        own_status = tmp_path / "status"
        own_status.write_text("VmRSS:\t  204800 kB\n", encoding="utf-8")
        monkeypatch.setattr(MemoryCeiling, "_OWN_STATUS", own_status)

        assert MemoryCeiling(megabytes=150).is_reached()
        assert not MemoryCeiling(megabytes=200).is_reached()

    def test_a_system_that_does_not_tell_the_memory_never_stops_the_process(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(MemoryCeiling, "_OWN_STATUS", tmp_path / "missing")

        assert not MemoryCeiling(megabytes=1).is_reached()

    def test_the_ceiling_comes_from_the_environment_when_it_names_one(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SITE_CARE_BACKGROUND_MEMORY_MB", "450")
        asked = MemoryCeiling()
        monkeypatch.setenv("SITE_CARE_BACKGROUND_MEMORY_MB", "beaucoup")
        default = MemoryCeiling()

        assert (asked.megabytes, default.megabytes) == (450, 500)

    def test_a_single_process_works_on_a_database_at_a_time(self, tmp_path: Path) -> None:
        first = SingleProcessLock(tmp_path / "background.lock")
        second = SingleProcessLock(tmp_path / "background.lock")

        assert first.take()
        assert not second.take()

    def test_the_api_that_started_the_process_is_there_while_the_test_runs(self) -> None:
        assert not StartingApi().is_gone()

    def test_the_process_works_as_the_module_and_returns_how_the_work_ended(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        modules_at_work: list[str | None] = []

        async def nothing_to_do(_self: Any, must_stop_early: Any) -> WorkOutcome:
            modules_at_work.append(ModuleAtWork.key())
            return WorkOutcome.STOPPED_EARLY if must_stop_early() else WorkOutcome.NOTHING_LEFT

        monkeypatch.setattr(background_work_module.BackgroundWork, "run_until_nothing_is_left", nothing_to_do)
        monkeypatch.setattr(MemoryCeiling, "_OWN_STATUS", tmp_path / "missing")

        outcome = asyncio.run(background_process.work(MemoryCeiling(megabytes=1), StartingApi()))

        assert (outcome, modules_at_work) == (WorkOutcome.NOTHING_LEFT, ["site-care"])
