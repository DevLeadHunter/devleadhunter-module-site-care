"""The module's tests run on the core's fixtures, from the core's ``api/``.

``python -m pytest ../../devleadhunter-module-site-care/api/tests`` from the core's ``api/``: ``tests`` then names the
core's test package (this folder has no ``__init__.py``, so it never shadows it), whose fixtures give each test an
in-memory database with every table — the module's included, its models being loaded below — and keep the outside
world offline. The core's own autouse fixture leaves no module installed; the one here installs this module after
it, switched off as in production, until a test asks for ``site_care_module_switched_on``. No test reads a real
site: a check is given the reading it would have made.
"""

from collections.abc import Collection, Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import services.case_screenshots_service as case_screenshots_module
from api.v1.product_module_mounting import include_product_module_routers
from core.database import get_db
from core.product_modules.notification_detail import NotificationProblemPhotograph
from core.product_modules.registry import product_module_registry
from enums.sending_provider import SendingProvider
from models.user import User
from schemas.notification import NotificationScreenshotsOut
from services.auth_service import AuthService
from services.case_screenshots_service import CaseScreenshotsService
from services.product_module_service import product_module_service
from services.prospect_search.contact_finder import EmailDomainCheck
from services.r2_storage_service import r2_storage
from tests.conftest import *  # noqa: F403

from devleadhunter_site_care.catalog import BusinessFamily
from devleadhunter_site_care.module import SiteCareModule
from devleadhunter_site_care.services import search_service as search_service_module
from devleadhunter_site_care.services import send_service as send_service_module
from devleadhunter_site_care.services import site_email_drafts as site_email_drafts_module
from devleadhunter_site_care.services import watch_service as watch_service_module
from devleadhunter_site_care.services.email_away_from_site import (
    BusinessLookedFor,
    EmailAwayFromSite,
    EmailAwayFromSiteFinder,
)
from devleadhunter_site_care.services.mailbox_check import MailboxCheck
from devleadhunter_site_care.services.open_map import (
    ListedBusiness,
    OpenMapAnswer,
    OpenMapDirectory,
    TownLocator,
)
from devleadhunter_site_care.services.send_service import SendService
from devleadhunter_site_care.services.site_email_finder import SiteEmailFinder
from devleadhunter_site_care.services.site_reader import SiteAddress, SiteReading
from devleadhunter_site_care.services.wordpress_releases import WordPressReleases

_SITE_CARE_MODULE: SiteCareModule = SiteCareModule()
_SITE_CARE_MODULE.load()

CHECK_DAY: datetime = datetime(2026, 11, 11, 10, 0, 0)


@pytest.fixture(autouse=True)
def site_care_module_installed(no_product_module_installed: None) -> Iterator[SiteCareModule]:
    """The module installed next to the core and switched off, its production default."""
    product_module_registry.use([_SITE_CARE_MODULE])
    yield _SITE_CARE_MODULE


@pytest.fixture(autouse=True)
def wordpress_org_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """wordpress.org is never asked: the current branch is 7.1."""

    async def current_branch(_self: WordPressReleases) -> tuple[int, int]:
        return (7, 1)

    monkeypatch.setattr(WordPressReleases, "current_branch", current_branch)


@pytest.fixture(autouse=True)
def open_map_answers(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """
    OpenStreetMap and the list of communes are never asked.

    Returns:
        What the open map answers per département code, filled by a test; a département missing here has no
        business. A point is placed in no commune unless a test says otherwise.
    """
    answer_by_department: dict[str, str] = {}

    async def businesses_of(
        _self: OpenMapDirectory, department: str, families: list[BusinessFamily]
    ) -> list[ListedBusiness]:
        return OpenMapAnswer.businesses_of(answer_by_department.get(department, ""), families)

    async def town_at(_self: TownLocator, _latitude: float, _longitude: float) -> str | None:
        return None

    monkeypatch.setattr(OpenMapDirectory, "businesses_of", businesses_of)
    monkeypatch.setattr(TownLocator, "town_at", town_at)
    return answer_by_department


@pytest.fixture(autouse=True)
def proof_photographs(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """
    The core never photographs a site in a test.

    Returns:
        ``photograph``: what the core hands when the proof of a case is asked for on the spot (a test sets it to None
        for a photograph that cannot be taken); ``asked``: the cases it was asked for on the spot; ``started``: the
        cases whose photographs were started in the background; ``pages``: the page of the site photographed for each
        of them; ``copied``: the photographs of the bucket (``bucket.example``) copied for a page to keep.
    """
    photographs: dict[str, Any] = {
        "photograph": NotificationProblemPhotograph(
            url="https://photos.example/preuve.png", full_url=None, taken_at=CHECK_DAY
        ),
        "asked": [],
        "started": [],
        "pages": [],
        "copied": [],
    }

    async def problem_photograph_now(
        _self: CaseScreenshotsService, _db: Session, **case: Any
    ) -> NotificationProblemPhotograph | None:
        photographs["asked"].append(case["case_key"])
        photographs["pages"].append(case["website_url"])
        photograph: NotificationProblemPhotograph | None = photographs["photograph"]
        return replace(photograph, label=case["problem_view"].label) if photograph is not None else None

    async def page_screenshots(_self: CaseScreenshotsService, _db: Session, **case: Any) -> NotificationScreenshotsOut:
        photographs["started"].append(case["case_key"])
        photographs["pages"].append(case["website_url"])
        return NotificationScreenshotsOut(status="pending")

    def copy_public_object(url: str, key: str) -> str:
        if not url.startswith("https://bucket.example/"):
            raise ValueError(f"{url} n’est pas un fichier du bucket")
        photographs["copied"].append(url)
        return f"https://bucket.example/{key}"

    monkeypatch.setattr(CaseScreenshotsService, "problem_photograph_now", problem_photograph_now)
    monkeypatch.setattr(CaseScreenshotsService, "page_screenshots", page_screenshots)
    monkeypatch.setattr(r2_storage, "copy_public_object", copy_public_object)
    return photographs


@pytest.fixture(autouse=True)
def check_age_a_first_message_trusts(monkeypatch: pytest.MonkeyPatch) -> None:
    """No site is read again before its first message: the tests of that reading say how long a check is trusted."""
    monkeypatch.setattr(SendService, "CHECK_AGE_A_FIRST_MESSAGE_TRUSTS", timedelta.max)


@pytest.fixture
def site_care_module_switched_on(db: Session, site_care_module_installed: SiteCareModule) -> SiteCareModule:
    """The module switched on in the test database, the way the super admin does it."""
    product_module_service.set_enabled(db, SiteCareModule.key, True, user_id=1)
    return site_care_module_installed


@pytest.fixture
def owner(db: Session) -> User:
    """The user who owns the module's data."""
    user = User(name="Léo Guillaume", email="leo@example.com", hashed_password="x")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def auth_headers(owner: User) -> dict[str, str]:
    """The owner's bearer token, as the dashboard sends it."""
    return {"Authorization": f"Bearer {AuthService.create_access_token({'sub': owner.email})}"}


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    """The installed modules' routers mounted the way the core mounts them, on the test's database."""
    app = FastAPI()
    v1_router = APIRouter()
    include_product_module_routers(v1_router)
    app.include_router(v1_router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def background_sessions(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """The background loop and the email writing open their own sessions: they go to the test's database."""
    session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(search_service_module, "SessionLocal", session_factory)
    monkeypatch.setattr(watch_service_module, "SessionLocal", session_factory)
    monkeypatch.setattr(site_email_drafts_module, "SessionLocal", session_factory)
    monkeypatch.setattr(case_screenshots_module, "SessionLocal", session_factory)
    monkeypatch.setattr(send_service_module, "SessionLocal", session_factory)


@pytest.fixture
def sender_configured(monkeypatch: pytest.MonkeyPatch, resend_payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The owner has a working sender; the payloads handed to Resend are returned."""
    monkeypatch.setattr(
        send_service_module,
        "resolve_sending_identity",
        lambda _db, _user_id: SimpleNamespace(
            provider=SendingProvider.RESEND.value,
            gmail_account=None,
            from_email="leo@mail.example.com",
            from_name="Léo",
            resend_api_key="re_test",
        ),
    )
    monkeypatch.setattr(send_service_module, "inbox_copy_address", lambda _identity: None)
    return resend_payloads


@pytest.fixture(autouse=True)
def emails_found_away_from_sites(monkeypatch: pytest.MonkeyPatch) -> dict[str, EmailAwayFromSite]:
    """The address found away from a site for its business, by host; nothing outside is asked, and none by default."""
    found_by_host: dict[str, EmailAwayFromSite] = {}

    async def find(
        _self: EmailAwayFromSiteFinder,
        business: BusinessLookedFor,
        _home_html: str | None,
        refused_emails: Collection[str] = (),
    ) -> EmailAwayFromSite | None:
        found: EmailAwayFromSite | None = found_by_host.get(SiteAddress.bare_host(business.host))
        return None if found is not None and found.email in refused_emails else found

    monkeypatch.setattr(EmailAwayFromSiteFinder, "find", find)
    return found_by_host


@pytest.fixture
def emails_found_on_sites(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """The address the search of a site's pages finds for its business, by host; a host missing here gives none."""
    found_by_host: dict[str, str] = {}

    async def find(
        _self: SiteEmailFinder, website: str, _reading: SiteReading, refused_emails: Collection[str] = ()
    ) -> str | None:
        found: str | None = found_by_host.get(SiteAddress.bare_host(SiteAddress.host_of(website)))
        return None if found in refused_emails else found

    monkeypatch.setattr(SiteEmailFinder, "find", find)
    return found_by_host


def reading_of(host: str = "jardins-guillot.test", **facts: Any) -> SiteReading:
    """
    A reading of a healthy home page, with the facts a test changes.

    Args:
        host: The site's host.
        facts: The fields of :class:`SiteReading` to override.

    Returns:
        The reading a check of that site would have made on :data:`CHECK_DAY`.
    """
    healthy: dict[str, Any] = {
        "host": host,
        "read_at": CHECK_DAY,
        "status_code": 200,
        "https": "ok",
        "certificate_end": datetime(2027, 2, 1),
        "powered_by": "PHP/8.4.1",
        "generators": ["WordPress 7.1"],
        "cms": "WordPress",
        "has_viewport": True,
        "has_description": True,
        "has_structured_data": True,
        "has_tel_link": True,
        "shows_phone": True,
        "page_digits": "0299000000",
        "emails": [f"contact@{host}"],
        "copyright_years": [2026],
        "has_mail_server": True,
        "has_spf": True,
        "has_dmarc": True,
        "shown_mail_domains": {host: True},
    }
    healthy.update(facts)
    return SiteReading(**healthy)


@pytest.fixture(autouse=True)
def missing_mailboxes(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """The addresses whose mail server says the mailbox does not exist; no server is asked, and none by default."""
    missing: set[str] = set()

    async def is_missing(_self: MailboxCheck, email: str) -> bool:
        return email in missing

    monkeypatch.setattr(MailboxCheck, "is_missing", is_missing)
    return missing


@pytest.fixture(autouse=True)
def domains_without_mail(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """The domains that receive no mail; no name server is asked, and every domain receives mail by default."""
    domains: set[str] = set()

    async def receives_mail(_self: EmailDomainCheck, email: str) -> bool:
        return email.rpartition("@")[2] not in domains

    monkeypatch.setattr(EmailDomainCheck, "receives_mail", receives_mail)
    return domains
