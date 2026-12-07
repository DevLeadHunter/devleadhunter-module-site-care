"""The lists of the phone screens: the home page, « À contacter », the emails written in a row, « Contactés ».

The core closes every route (404) while the module is switched off.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from core.database import get_db
from models.user import User
from services.auth_service import get_current_active_user

from devleadhunter_site_care.catalog import ContactIssue
from devleadhunter_site_care.schemas.site_lists import (
    ContactedResponse,
    SiteHomeResponse,
    ToContactResponse,
    WritingBatchBody,
    WritingBatchResponse,
)
from devleadhunter_site_care.services.owner_settings_service import owner_settings_service
from devleadhunter_site_care.services.site_list_views import site_list_views

router = APIRouter(prefix="/site-care", tags=["site-care-lists"])


@router.get("/home", response_model=SiteHomeResponse)
async def get_home(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteHomeResponse:
    """The home page: the hacked sites, the sites out of date and the sites contacted, each with its latest lines."""
    return site_list_views.home(db, current_user.id, owner_settings_service.get(db, current_user.id))


@router.get("/to-contact", response_model=ToContactResponse)
async def list_sites_to_contact(
    issue: ContactIssue = Query(ContactIssue.ALL),
    q: str | None = Query(None, max_length=120),
    limit: int = Query(30, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ToContactResponse:
    """
    A page of the sites to contact, the most recently found first.

    A site is to contact when it deserves a message, has an address, no email waits for its time and its business
    did not ask to be left alone. Each choice of the selector comes with its own count.
    """
    return site_list_views.to_contact(
        db,
        current_user.id,
        owner_settings_service.get(db, current_user.id),
        issue=issue,
        text=q,
        limit=limit,
        offset=offset,
    )


@router.get("/writing-batch", response_model=WritingBatchResponse)
async def get_writing_batch(
    issue: ContactIssue = Query(ContactIssue.ALL),
    q: str | None = Query(None, max_length=120),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> WritingBatchResponse:
    """The most recent sites of a choice of the selector whose emails are written in a row, ten at most."""
    return site_list_views.writing_batch(
        db, current_user.id, owner_settings_service.get(db, current_user.id), issue=issue, text=q
    )


@router.post("/writing-batch", response_model=WritingBatchResponse)
async def get_writing_batch_of_sites(
    body: WritingBatchBody,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> WritingBatchResponse:
    """The sites picked by the assistant whose emails are written in a row: those an email can still leave for."""
    return site_list_views.writing_batch_of(
        db, current_user.id, owner_settings_service.get(db, current_user.id), body.site_ids
    )


@router.get("/contacted", response_model=ContactedResponse)
async def list_contacted_sites(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ContactedResponse:
    """The sites written to and those whose email waits for its time, grouped by where they stand."""
    return site_list_views.contacted(db, current_user.id)
