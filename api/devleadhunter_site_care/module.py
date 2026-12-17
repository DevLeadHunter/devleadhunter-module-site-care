"""The « Entretien de sites » module as the core sees it, through the ``devleadhunter.product_modules`` entry point.

Everything the hooks hand over is imported here, when the registry loads the module: the registry catches a module
that fails to import and runs without it, whereas a hook failing later (while the core mounts its routes) would take
the core down.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, ClassVar

from sqlalchemy import select

from core.clock import naive_utc_now
from core.product_modules.contract import BackgroundLoop, ModuleEmailRefusal, ProductModule
from services.notification_service import notification_service

from devleadhunter_site_care import MODULE_KEY, MODULE_LABEL, NOTIFICATION_TAG
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.routes import (
    assistant,
    care_plans,
    owner_settings,
    public_pages,
    searches,
    site_lists,
    sites,
    watch,
)
from devleadhunter_site_care.services.notification_cases import site_notification_cases
from devleadhunter_site_care.services.send_service import send_service
from devleadhunter_site_care.services.site_service import SiteCareError
from devleadhunter_site_care.services.worker import site_care_worker

if TYPE_CHECKING:
    from fastapi import APIRouter
    from sqlalchemy.orm import Session

    from core.product_modules.notification_detail import (
        NotificationDetail,
        NotificationEmailRequest,
        NotificationProblemView,
        StoredNotification,
    )
    from schemas.notification import DemoEventIn

logger = logging.getLogger(__name__)

_MIGRATIONS_PACKAGE: str = "devleadhunter_site_care.migrations"
PAGE_OPENED_EVENT: str = "site_care_page_opened"
PAGE_REPLY_CLICKED_EVENT: str = "site_care_page_reply_clicked"
PAGE_FORWARD_CLICKED_EVENT: str = "site_care_page_forward_clicked"
_CLICK_WORDINGS: dict[str, str] = {
    PAGE_REPLY_CLICKED_EVENT: "a cliqué sur « Me répondre » depuis sa page",
    PAGE_FORWARD_CLICKED_EVENT: "a cliqué sur « Ce n’est pas moi qui gère le site » depuis sa page",
}
_FIRST_OPEN_WORDING: str = "a ouvert la page préparée pour lui"
_RETURN_WORDING: str = "est revenu sur la page préparée pour lui"
_QUIET_TIME_BEFORE_A_RETURN: timedelta = timedelta(minutes=30)


class SiteCareModule(ProductModule):
    """
    Entretien de sites: businesses that already have a website, checked from the outside and written to one by one.

    Installed in production switched off (``enabled_by_default``): its routes answer 404 and its loop stays stopped
    until the super admin switches it on. It sells nothing through the campaigns: each message leaves by hand,
    from a site's sheet.
    """

    key: ClassVar[str] = MODULE_KEY
    label: ClassVar[str] = MODULE_LABEL
    description: ClassVar[str] = (
        "Les entreprises qui ont déjà un site : contrôle du site vu de l'extérieur, message à son propriétaire "
        "sur le point à corriger, veille et suivi mensuel."
    )
    enabled_by_default: ClassVar[bool] = False
    notification_tag: ClassVar[str] = NOTIFICATION_TAG
    demo_beacon_prefix: ClassVar[str | None] = "site_care_"

    # Tracked by name in schema_migrations: a name never changes once it ran in production.
    MIGRATION_NAMES: ClassVar[tuple[str, ...]] = (
        "add_site_care_tables",
        "add_site_care_open_map_search",
        "add_site_care_page_last_opened_at",
        "add_site_care_email_draft",
        "add_site_care_night_search",
        "reread_site_care_unkept_map_businesses",
        "add_site_care_found_at",
        "add_site_care_sent_message_body",
        "add_site_care_first_message_page",
        "add_site_care_told_point_lost_at",
        "keep_site_care_first_message_photographs",
        "add_site_care_refused_emails",
    )

    def load(self) -> None:
        """Register the module's tables on the core's metadata, before ``init_db()`` creates the missing ones."""
        import devleadhunter_site_care.models  # noqa: F401

    def routers(self) -> list[APIRouter]:
        """
        The phone's lists, the sites and their sheets, the searches, the watch, the care plans, the settings, the
        public page and the assistant.

        Returns:
            The eight routers, mounted under the API prefix.
        """
        return [
            site_lists.router,
            sites.router,
            searches.router,
            watch.router,
            care_plans.router,
            owner_settings.router,
            public_pages.router,
            assistant.router,
        ]

    def background_loops(self) -> list[BackgroundLoop]:
        """
        The worker that launches the searches of the night and keeps the background process at work.

        Returns:
            Its loop.
        """
        return [site_care_worker.run_forever]

    def migrations(self) -> list[tuple[str, str]]:
        """
        The module's tracked migrations, run after the core's.

        Returns:
            (name, dotted module path) pairs, in order.
        """
        return [(name, f"{_MIGRATIONS_PACKAGE}.{name}") for name in self.MIGRATION_NAMES]

    def notification_detail(self, db: Session, notification: StoredNotification) -> NotificationDetail | None:
        """
        Describe a notification of the module: its site at a glance, and whether its first message can leave.

        Args:
            db: Active database session.
            notification: The notification.

        Returns:
            The site's case, None for a notification that names no site.
        """
        return site_notification_cases.detail(db, notification)

    def notification_email_request(
        self, db: Session, notification: StoredNotification, case_key: str
    ) -> NotificationEmailRequest:
        """
        The first message the notification's site asks for, as a brief for the core's writer.

        Args:
            db: Active database session.
            notification: The notification.
            case_key: The case.

        Returns:
            The recipient and the brief.
        """
        return site_notification_cases.email_request(db, notification, case_key)

    async def notification_problem_page(self, website_url: str, problem_view: NotificationProblemView) -> str | None:
        """
        The page of a hacked site's hidden casino links, framed and in view, for the core to photograph.

        Args:
            website_url: The site of the case.
            problem_view: What the case asked to show.

        Returns:
            The page's HTML, None when the problem can no longer be shown.
        """
        return await site_notification_cases.problem_page(website_url, problem_view)

    async def notification_site_page(self, website_url: str, problem_view: NotificationProblemView) -> str | None:
        """
        The home page of a hacked site with what it hides in view, for the core to photograph in place of the site.

        Args:
            website_url: The site of the case.
            problem_view: What the case asked to show.

        Returns:
            The page's HTML, None to photograph the site as it looks.
        """
        return await site_notification_cases.site_page(website_url, problem_view)

    async def send_notification_email(
        self, db: Session, notification: StoredNotification, case_key: str, *, subject: str, body: str
    ) -> str:
        """
        Send the first message of the notification's site, as the owner kept it.

        Args:
            db: Active database session.
            notification: The notification.
            case_key: The case.
            subject: The subject kept.
            body: The text kept.

        Returns:
            What left.
        """
        return await site_notification_cases.send(db, notification, case_key, subject=subject, body=body)

    async def send_scheduled_email(self, db: Session, *, user_id: int, record_key: str, subject: str, body: str) -> str:
        """
        Send the email of a site the owner planned for later, now that its time has come.

        Args:
            db: Active database session.
            user_id: The owner.
            record_key: The site's id for its first message, followed by « :follow-up » for its follow-up.
            subject: The subject the owner validated.
            body: The text the owner validated, paragraphs separated by a blank line.

        Returns:
            What left, in French.

        Raises:
            ModuleEmailRefusal: The message cannot leave; the reason is in French.
        """
        try:
            return await send_service.send_planned_email(
                db, user_id=user_id, record_key=record_key, subject=subject, body=body
            )
        except SiteCareError as error:
            raise ModuleEmailRefusal(str(error)) from error

    async def handle_demo_beacon(self, db: Session, payload: DemoEventIn) -> None:
        """
        Note that a business owner opened the page prepared for him, and tell the module's owner.

        Until the first message leaves, only the owner holds the link: an event of that time is his own visit and is
        left out. Then the first opening is told, and so is a return after a quiet half hour, never a reload.

        Args:
            db: Active database session.
            payload: The event the page beaconed.
        """
        if payload.is_automated_browser or payload.event not in (PAGE_OPENED_EVENT, *_CLICK_WORDINGS):
            return
        site: SiteCareSite | None = db.execute(
            select(SiteCareSite).where(SiteCareSite.page_slug == payload.demo_slug, SiteCareSite.archived_at.is_(None))
        ).scalar_one_or_none()
        if site is None or site.written_at is None:
            return
        click_wording: str | None = _CLICK_WORDINGS.get(payload.event)
        wording: str | None = click_wording if click_wording is not None else self._note_opening(db, site)
        if wording is None:
            return
        try:
            await notification_service.notify_module_event(
                user_id=site.user_id,
                category=MODULE_KEY,
                level="success" if click_wording is not None else "info",
                title=site.business_name,
                body=f"{self.notification_tag} · {wording}",
                url=f"/dashboard/site-care/sites/{site.id}",
                tag=f"site-care-page-{site.id}",
                payload={"kind": "page_event", "site_id": site.id},
            )
        except Exception:
            logger.warning("[SiteCare] could not notify the page event of site %s", site.id, exc_info=True)

    @staticmethod
    def _note_opening(db: Session, site: SiteCareSite) -> str | None:
        """
        Count an opening of a site's page.

        Args:
            db: Active database session.
            site: The site whose page was opened.

        Returns:
            What to tell the owner: the first opening, or a return after a quiet half hour; None for a reload.
        """
        now: datetime = naive_utc_now()
        last_opened_at: datetime | None = site.page_last_opened_at or site.page_opened_at
        wording: str | None = None
        if last_opened_at is None:
            wording = _FIRST_OPEN_WORDING
        elif now - last_opened_at >= _QUIET_TIME_BEFORE_A_RETURN:
            wording = _RETURN_WORDING
        site.page_opened_at = site.page_opened_at or now
        site.page_last_opened_at = now
        site.page_open_count += 1
        db.commit()
        return wording
