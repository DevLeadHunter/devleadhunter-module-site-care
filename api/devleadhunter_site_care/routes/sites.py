"""« Mes prospects »: the owner's sites, their sheet, their check, the message that leaves for them.

The core closes every route (404) while the module is switched off.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.database import get_db
from core.product_modules.notification_detail import NotificationProblemView
from core.server_sent_events import SERVER_SENT_EVENTS_HEADERS, server_sent_events
from models.user import User
from schemas.notification import NotificationScreenshotsOut
from services.auth_service import get_current_active_user
from services.case_screenshots_service import case_screenshots_service

from devleadhunter_site_care import MODULE_KEY
from devleadhunter_site_care.catalog import IssueKind, SiteTab
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.schemas.site import (
    CarePlanStartBody,
    SiteDetail,
    SiteEmailBody,
    SiteFollowUpBody,
    SiteListResponse,
    SiteMatchesResponse,
    SiteProof,
    SiteSendBody,
)
from devleadhunter_site_care.schemas.site_email import SiteEmailDraftBody, SiteEmailDraftChanges
from devleadhunter_site_care.services.care_plan_service import care_plan_service
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings, owner_settings_service
from devleadhunter_site_care.services.send_service import send_service
from devleadhunter_site_care.services.site_email_drafts import SiteEmailDrafts, site_email_drafts
from devleadhunter_site_care.services.site_email_requests import SiteEmailRequest, SiteEmailRewrite, site_email_requests
from devleadhunter_site_care.services.site_evidence import SiteEvidence
from devleadhunter_site_care.services.site_message import SiteMessageWriter
from devleadhunter_site_care.services.site_points import SitePoint
from devleadhunter_site_care.services.site_service import SiteCareError, site_service
from devleadhunter_site_care.services.site_views import site_views
from devleadhunter_site_care.services.watch_service import WatchDate, watch_service

router = APIRouter(prefix="/site-care/sites", tags=["site-care-sites"])


def _owned_site(db: Session, user: User, site_id: int) -> SiteCareSite:
    """
    The user's site, or a 404.

    Args:
        db: Active database session.
        user: The connected user.
        site_id: The site asked for.

    Returns:
        The site.
    """
    site: SiteCareSite | None = site_service.get(db, user.id, site_id)
    if site is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prospect introuvable")
    return site


@router.get("", response_model=SiteListResponse)
async def list_sites(
    tab: SiteTab = Query(SiteTab.TO_WRITE),
    trade: str | None = Query(None, max_length=80),
    kind: IssueKind | None = Query(None),
    q: str | None = Query(None, max_length=120),
    watch_date: str | None = Query(None, max_length=40),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteListResponse:
    """
    A page of the user's sites, with the counts of the whole list.

    ``watch_date`` narrows the page to the sites one date of the watch concerns; a date that concerns no site any
    more is ignored.
    """
    settings: OwnerSettings = owner_settings_service.get(db, current_user.id)
    narrowing_date: WatchDate | None = (
        watch_service.upcoming_date(db, current_user.id, watch_date, naive_utc_now()) if watch_date else None
    )
    listing = site_service.list_sites(
        db,
        current_user.id,
        tab=tab,
        trade=trade,
        kind=kind.value if kind else None,
        text=q,
        limit=limit,
        offset=offset,
        site_ids=[site.id for site in narrowing_date.sites] if narrowing_date else None,
    )
    return site_views.list_response(
        db, listing, settings, watch_date_label=narrowing_date.line.title if narrowing_date else None
    )


@router.get("/matching", response_model=SiteMatchesResponse)
async def list_matching_sites(
    q: str = Query(..., max_length=120),
    limit: int = Query(6, ge=1, le=20),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteMatchesResponse:
    """The user's sites whose name, city, address or phone number holds ``q``, every tab together."""
    sites: list[SiteCareSite] = site_service.list_matching_sites(db, current_user.id, q, limit)
    return site_views.matches_response(db, current_user.id, sites)


@router.get("/{site_id}", response_model=SiteDetail)
async def get_site(
    site_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteDetail:
    """The sheet of one site."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    return site_views.detail(db, site, owner_settings_service.get(db, current_user.id))


@router.patch("/{site_id}", response_model=SiteDetail)
async def set_site_email(
    site_id: int,
    body: SiteEmailBody,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteDetail:
    """Store the address the user typed for a site; 422 with the reason when it is not one or its domain gets no mail."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    try:
        await send_service.refuse_a_typed_address_without_mail_server(db, body.email)
        site_service.set_email(db, site, body.email)
    except SiteCareError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return site_views.detail(db, site, owner_settings_service.get(db, current_user.id))


@router.post("/{site_id}/find-email", response_model=SiteDetail)
async def find_site_email(
    site_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteDetail:
    """Look for an address on the site's own pages, then on its Facebook page and by a web search; the sheet comes back with it when one was found."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    await site_service.find_email(db, site)
    return site_views.detail(db, site, owner_settings_service.get(db, current_user.id))


@router.post("/{site_id}/recheck", response_model=SiteDetail)
async def recheck_site(
    site_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteDetail:
    """Read the site again and return its sheet with the new check."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    settings: OwnerSettings = owner_settings_service.get(db, current_user.id)
    await site_service.recheck(db, site, settings)
    return site_views.detail(db, site, settings)


@router.post("/{site_id}/send", response_model=SiteDetail)
async def send_first_message(
    site_id: int,
    body: SiteSendBody,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteDetail:
    """
    Send the first message about the site, now or at ``send_at``; 409 with the reason when it cannot leave.

    A message written elsewhere and read again by the owner (``subject`` and ``body``) leaves as it is; otherwise the
    module writes its own.
    """
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    settings: OwnerSettings = owner_settings_service.get(db, current_user.id)
    try:
        await send_service.send_or_schedule_first_message(
            db,
            site,
            settings,
            with_page_link=body.with_page_link,
            subject=body.subject,
            body=body.body,
            send_at=body.send_at,
        )
    except SiteCareError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return site_views.detail(db, site, settings)


@router.delete("/{site_id}/scheduled-email", response_model=SiteDetail)
async def cancel_scheduled_message(
    site_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteDetail:
    """Call off the first message planned for the site; 409 when none is waiting to leave."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    try:
        send_service.cancel_scheduled_first_message(db, site)
    except SiteCareError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return site_views.detail(db, site, owner_settings_service.get(db, current_user.id))


@router.post("/{site_id}/email-draft/stream")
async def stream_email_draft(
    site_id: int,
    body: SiteEmailDraftBody,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """
    Have Claude write the site's first email, sent to the page step by step as server-sent events.

    The events are ``recipient``, ``progress``, then ``draft`` or ``failure``. The email kept for the site comes at
    once; with ``rewrite`` or a ``feedback``, Claude writes another one in its place.

    Raises:
        HTTPException: 409 when no email can leave for the site, with the reason in French.
    """
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    settings: OwnerSettings = owner_settings_service.get(db, current_user.id)
    rewrite: SiteEmailRewrite | None = (
        SiteEmailRewrite(feedback=body.feedback, subject=body.previous_subject, body=body.previous_body)
        if body.feedback
        else None
    )
    try:
        request: SiteEmailRequest = site_email_requests.of(db, site, settings, rewrite=rewrite)
    except SiteCareError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    signature_name: str | None = send_service.default_signature_name(db, current_user.id)
    is_new_email_asked: bool = body.rewrite or rewrite is not None
    kept_draft: dict[str, Any] | None = None if is_new_email_asked else SiteEmailDrafts.kept_draft_of(site)
    await send_service.prepare_proof(db, site, settings)
    db.commit()
    return StreamingResponse(
        server_sent_events(
            site_email_drafts.events(request, signature_name, site_id=site.id, kept_draft=kept_draft),
            SiteEmailDrafts.EVENT_NAMES,
        ),
        media_type="text/event-stream",
        headers=SERVER_SENT_EVENTS_HEADERS,
    )


@router.post("/{site_id}/follow-up/draft/stream")
async def stream_follow_up_draft(
    site_id: int,
    body: SiteEmailDraftBody,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """
    Have Claude write the one follow-up of a site already written to, sent to the page step by step.

    Same events as the first email. The follow-up answers the first email: its subject is « Re : … » whatever was
    written.

    Raises:
        HTTPException: 409 when no follow-up can leave for the site, with the reason in French.
    """
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    settings: OwnerSettings = owner_settings_service.get(db, current_user.id)
    rewrite: SiteEmailRewrite | None = (
        SiteEmailRewrite(feedback=body.feedback, subject=body.previous_subject, body=body.previous_body)
        if body.feedback
        else None
    )
    try:
        request: SiteEmailRequest = site_email_requests.follow_up_of(db, site, settings, rewrite=rewrite)
    except SiteCareError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    signature_name: str | None = send_service.default_signature_name(db, current_user.id)
    is_new_email_asked: bool = body.rewrite or rewrite is not None
    kept_draft: dict[str, Any] | None = None if is_new_email_asked else SiteEmailDrafts.kept_draft_of(site)
    forced_subject: str = SiteMessageWriter.follow_up_subject(request.brief.fallback.subject)
    db.commit()
    return StreamingResponse(
        server_sent_events(
            site_email_drafts.events(
                request, signature_name, site_id=site.id, kept_draft=kept_draft, forced_subject=forced_subject
            ),
            SiteEmailDrafts.EVENT_NAMES,
        ),
        media_type="text/event-stream",
        headers=SERVER_SENT_EVENTS_HEADERS,
    )


@router.post("/{site_id}/follow-up/send", response_model=SiteDetail)
async def send_follow_up(
    site_id: int,
    body: SiteFollowUpBody,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteDetail:
    """Send the one follow-up of the site as the owner read it, now or at ``send_at``; 409 when it cannot leave."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    try:
        await send_service.send_or_schedule_follow_up(
            db, site, subject=body.subject, body=body.body, send_at=body.send_at
        )
    except SiteCareError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return site_views.detail(db, site, owner_settings_service.get(db, current_user.id))


@router.delete("/{site_id}/follow-up/scheduled", response_model=SiteDetail)
async def cancel_scheduled_follow_up(
    site_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteDetail:
    """Call off the follow-up planned for the site; 409 when none is waiting to leave."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    try:
        send_service.cancel_scheduled_follow_up(db, site)
    except SiteCareError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return site_views.detail(db, site, owner_settings_service.get(db, current_user.id))


@router.put("/{site_id}/email-draft", status_code=status.HTTP_204_NO_CONTENT)
async def save_email_draft(
    site_id: int,
    body: SiteEmailDraftChanges,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> Response:
    """Keep the owner's changes to the email kept for the site; 409 when none was written."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    try:
        site_email_drafts.save_changes(db, site, subject=body.subject, body=body.body)
    except SiteCareError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{site_id}/screenshots", response_model=NotificationScreenshotsOut)
async def get_site_screenshots(
    site_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> NotificationScreenshotsOut:
    """The photographs of the site its sheet shows (its problem first when it is hacked), taken when needed."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    settings: OwnerSettings = owner_settings_service.get(db, current_user.id)
    lead: SitePoint | None = site_service.summary_of(site, settings.writing_rules).lead
    problem_view: NotificationProblemView | None = SiteEvidence.problem_view_of(lead)
    return await case_screenshots_service.page_screenshots(
        db,
        user_id=current_user.id,
        module_key=MODULE_KEY,
        case_key=SiteEvidence.case_key(site),
        website_url=SiteEvidence.page_to_photograph(site, problem_view),
        problem_view=problem_view,
    )


@router.get("/{site_id}/proof", response_model=SiteProof)
async def get_site_proof(
    site_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteProof:
    """
    The photograph that proves what was seen on a hacked site, with the day it was taken.

    It is the one set of photographs of the site, the same its notification and its public page show; it is taken
    when the site has none yet. A site that was not hacked shows no proof.
    """
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    return await site_views.proof(db, site, owner_settings_service.get(db, current_user.id))


@router.post("/{site_id}/care-plan", response_model=SiteDetail)
async def start_care_plan(
    site_id: int,
    body: CarePlanStartBody,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> SiteDetail:
    """Put the site under monthly care."""
    site: SiteCareSite = _owned_site(db, current_user, site_id)
    try:
        care_plan_service.start(db, site, body.monthly_price_cents)
    except SiteCareError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return site_views.detail(db, site, owner_settings_service.get(db, current_user.id))


@router.delete("/{site_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_site(
    site_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> Response:
    """Take the site out of the list."""
    site_service.archive(db, _owned_site(db, current_user, site_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
