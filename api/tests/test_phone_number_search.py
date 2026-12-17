"""A phone number typed in a search finds the sites whose Google listing has it, however both are written.

The rules themselves are the core's (``services.phone_number_search``), tested there on every case.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from models.user import User
from services.scheduled_email_service import scheduled_email_service

from devleadhunter_site_care import MODULE_KEY
from devleadhunter_site_care.catalog import SiteStatus
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.site_service import site_service

_SITES: str = "/api/v1/site-care/sites"


def _site(
    db: Session,
    owner: User,
    business_name: str,
    *,
    phone: str | None,
    country: str = "FR",
    written_at: datetime | None = None,
) -> SiteCareSite:
    """A site of the owner with its Google listing's number, read in ``country``."""
    host: str = f"{site_service.folded(business_name).replace(' ', '-')}.test"
    site = SiteCareSite(
        user_id=owner.id,
        business_name=business_name,
        trade="paysagiste",
        city="Reims",
        country=country,
        website=f"https://www.{host}/",
        host=host,
        phone=phone,
        status=SiteStatus.TO_WRITE.value,
        page_slug=site_service.new_page_slug(business_name),
        search_text=site_service.search_text_of(business_name, "Reims", host),
        written_at=written_at,
    )
    db.add(site)
    db.commit()
    return site


@pytest.mark.usefixtures("site_care_module_switched_on")
class TestMatchingSites:
    @pytest.mark.parametrize("typed_text", ["06", "06 12", "0612345678", "+33 6 12 34 56 78", "0033612", "34 56 78"])
    def test_a_number_finds_its_site_however_it_is_typed(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User, typed_text: str
    ) -> None:
        _site(db, owner, "Jardins des Tilleuls", phone="06.12.34.56.78")
        _site(db, owner, "Plomberie des Roches", phone="+33 2 99 87 65 43")

        found = client.get(f"{_SITES}/matching", params={"q": typed_text}, headers=auth_headers).json()

        assert [site["business_name"] for site in found["sites"]] == ["Jardins des Tilleuls"]

    def test_a_number_stored_without_its_dial_code_is_read_in_the_country_of_its_business(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        _site(db, owner, "Garage du Lac", phone="079 123 45 67", country="CH")
        _site(db, owner, "Garage des Peupliers", phone="079 123 45 68", country="FR")

        found = client.get(f"{_SITES}/matching", params={"q": "+41 79 123"}, headers=auth_headers).json()

        assert [site["business_name"] for site in found["sites"]] == ["Garage du Lac"]

    def test_the_answer_says_the_number_and_whether_the_site_was_written_to(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        written = _site(
            db, owner, "Jardins des Tilleuls", phone="06 12 34 56 78", written_at=datetime(2026, 12, 16, 9, 0)
        )
        not_written = _site(db, owner, "Jardins des Tilleuls Fils", phone=None)

        found = client.get(f"{_SITES}/matching", params={"q": "tilleuls"}, headers=auth_headers).json()

        assert found["sites"] == [
            {
                "id": written.id,
                "business_name": "Jardins des Tilleuls",
                "city": "Reims",
                "phone": "06 12 34 56 78",
                "is_contacted": True,
            },
            {
                "id": not_written.id,
                "business_name": "Jardins des Tilleuls Fils",
                "city": "Reims",
                "phone": None,
                "is_contacted": False,
            },
        ]

    def test_a_site_whose_first_email_is_scheduled_counts_as_contacted(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        scheduled = _site(db, owner, "Jardins des Tilleuls", phone="06 12 34 56 78")
        scheduled_email_service.schedule_module_email(
            db,
            user_id=owner.id,
            module_key=MODULE_KEY,
            record_key=str(scheduled.id),
            recipient_email="contact@jardins-des-tilleuls.test",
            subject="Votre site",
            body_text="Bonjour,\n\nTexte relu.",
            scheduled_at=naive_utc_now() + timedelta(hours=20),
        )

        found = client.get(f"{_SITES}/matching", params={"q": "06 12"}, headers=auth_headers).json()

        assert [(site["business_name"], site["is_contacted"]) for site in found["sites"]] == [
            ("Jardins des Tilleuls", True)
        ]

    def test_a_site_taken_out_of_the_list_or_of_another_owner_is_not_found(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        archived = _site(db, owner, "Jardins des Tilleuls", phone="06 12 34 56 78")
        archived.archived_at = datetime(2026, 12, 1, 9, 0)
        someone_else = User(name="Autre", email="autre@example.com", hashed_password="x")
        db.add(someone_else)
        db.commit()
        _site(db, someone_else, "Jardins des Tilleuls Fils", phone="06 12 34 56 79")

        found = client.get(f"{_SITES}/matching", params={"q": "06 12"}, headers=auth_headers).json()

        assert found["sites"] == []

    def test_the_lists_search_finds_a_number_too(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        _site(db, owner, "Jardins des Tilleuls", phone="06 12 34 56 78")
        _site(db, owner, "Plomberie des Roches", phone="02 99 87 65 43")

        listing = client.get(_SITES, params={"tab": "all", "q": "+33 6 12"}, headers=auth_headers).json()

        assert [site["business_name"] for site in listing["sites"]] == ["Jardins des Tilleuls"]
