"""
Builds what the phone screens' lists return: the home page, « À contacter », the emails written in a row, « Contactés ».

Every list has one shape: the business, and one fact under it. Every label is written here, so two screens never
word the same thing differently.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import ClassVar, Literal

from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from models.email_log import EmailLog
from models.scheduled_email import ScheduledEmail
from services.scheduled_email_service import scheduled_email_service

from devleadhunter_site_care.catalog import (
    KIND_LABELS,
    MAIN_CONTACT_ISSUE_LABELS,
    PRECISE_CONTACT_ISSUES_LABEL,
    ContactIssue,
    IssueKind,
)
from devleadhunter_site_care.models.care_plan import SiteCarePlan
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.schemas.site_lists import (
    ContactedGroup,
    ContactedGroupKey,
    ContactedResponse,
    FoundSiteRow,
    HomeBlock,
    HomePill,
    IssueOption,
    SiteHomeResponse,
    SiteRow,
    ToContactResponse,
    WritingBatchResponse,
)
from devleadhunter_site_care.services.care_plan_service import care_plan_service
from devleadhunter_site_care.services.night_hours import NightHours
from devleadhunter_site_care.services.night_search_service import night_search_service
from devleadhunter_site_care.services.owner_clock import OwnerClock
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings
from devleadhunter_site_care.services.send_service import PlannedEmails, send_service
from devleadhunter_site_care.services.site_lists import (
    ContactCandidate,
    ContactedSite,
    SiteLists,
    ToContactPage,
    site_lists,
)
from devleadhunter_site_care.services.site_service import site_service
from devleadhunter_site_care.services.site_views import site_views


class Counts:
    """Figures and their nouns the way a French screen writes them."""

    _THOUSANDS_SEPARATOR: ClassVar[str] = " "

    @classmethod
    def label(cls, count: int) -> str:
        """
        A figure with its thousands apart.

        Args:
            count: The figure.

        Returns:
            « 48 », « 2 426 » (a narrow no-break space, so the figure never breaks over two lines).
        """
        return f"{count:,}".replace(",", cls._THOUSANDS_SEPARATOR)

    @staticmethod
    def plural(count: int, one: str, several: str) -> str:
        """« 1 mail », « 3 mails »: the figure, then the word that agrees with it."""
        return f"1 {one}" if count == 1 else f"{Counts.label(count)} {several}"

    @staticmethod
    def others(hidden_count: int) -> str | None:
        """
        What stands under the lines shown for the ones left out.

        Args:
            hidden_count: How many lines are not shown.

        Returns:
            « et 1 autre », « et 7 autres », None when every line is shown.
        """
        if hidden_count <= 0:
            return None
        return "et 1 autre" if hidden_count == 1 else f"et {Counts.label(hidden_count)} autres"


class SiteListViews:
    """Turns the sites to contact and the sites contacted into the lines of the phone screens."""

    HOME_ROWS: ClassVar[int] = 3
    CONTACTED_ROWS_SHOWN: ClassVar[int] = 5
    _CONTACTED_GROUPS: ClassVar[tuple[tuple[ContactedGroupKey, str], ...]] = (
        ("replied", "Ont répondu"),
        ("scheduled", "Programmés"),
        ("opened", "Ont ouvert le lien"),
        ("unopened", "Pas encore ouvert"),
        ("bounced", "Adresse en erreur"),
    )

    def home(self, db: Session, user_id: int, settings: OwnerSettings, now: datetime | None = None) -> SiteHomeResponse:
        """
        The home page: the hacked sites, the sites out of date and the sites contacted, each with its latest lines.

        Args:
            db: Active database session.
            user_id: The owner.
            settings: His settings.
            now: The current instant (naive UTC), the clock's when omitted.

        Returns:
            The response of ``GET /site-care/home``.
        """
        moment: datetime = now or naive_utc_now()
        planned: PlannedEmails = send_service.planned_emails(db, user_id)
        candidates: list[ContactCandidate] = site_lists.candidates(db, user_id, planned)
        blocks: list[HomeBlock] = [
            self._to_contact_block(db, "hacked", ContactIssue.HACK, candidates, settings, moment, has_writing=True),
            self._to_contact_block(
                db, "outdated", ContactIssue.OUTDATED, candidates, settings, moment, has_writing=False
            ),
            self._contacted_block(site_lists.contacted(db, user_id), moment),
        ]
        care_block: HomeBlock | None = self._care_block(db, user_id)
        if care_block is not None:
            blocks.append(care_block)
        return SiteHomeResponse(night_note=night_search_service.missed_night_note(db, user_id, moment), blocks=blocks)

    def to_contact(
        self,
        db: Session,
        user_id: int,
        settings: OwnerSettings,
        *,
        issue: ContactIssue,
        text: str | None,
        limit: int,
        offset: int,
        now: datetime | None = None,
    ) -> ToContactResponse:
        """
        A page of « À contacter », the most recently found first.

        Args:
            db: Active database session.
            user_id: The owner.
            settings: His settings.
            issue: The choice of the selector.
            text: Words of a name or a city to look for, None for every site.
            limit: How many sites at most.
            offset: How many to skip.
            now: The current instant (naive UTC), the clock's when omitted.

        Returns:
            The response of ``GET /site-care/to-contact``.
        """
        moment: datetime = now or naive_utc_now()
        page: ToContactPage = site_lists.to_contact(db, user_id, issue=issue, text=text, limit=limit, offset=offset)
        is_searching: bool = bool(text and text.strip())
        precise_issues: list[ContactIssue] = [each for each in ContactIssue if each not in MAIN_CONTACT_ISSUE_LABELS]
        return ToContactResponse(
            issue=issue.value,
            main_issues=[
                self._issue_option(each, label, page.issue_counts) for each, label in MAIN_CONTACT_ISSUE_LABELS.items()
            ],
            precise_issues_label=PRECISE_CONTACT_ISSUES_LABEL,
            precise_issues=[
                self._issue_option(each, KIND_LABELS[IssueKind(each.value)], page.issue_counts)
                for each in precise_issues
            ],
            matching_count=page.matching_count,
            writing_label=None if is_searching else self.writing_label(page.matching_count),
            empty_label=self._empty_label(page, is_searching=is_searching),
            rows=[
                FoundSiteRow(
                    id=site.id,
                    business_name=site.business_name,
                    fact=self.fact_of(site, settings),
                    day_label=OwnerClock.found_day(site.found_at or site.created_at, moment),
                )
                for site in page.sites
            ],
        )

    def writing_batch(
        self, db: Session, user_id: int, settings: OwnerSettings, *, issue: ContactIssue, text: str | None = None
    ) -> WritingBatchResponse:
        """
        The sites whose emails are written in a row from a list: the most recent ones an email can leave for.

        Args:
            db: Active database session.
            user_id: The owner.
            settings: His settings.
            issue: The choice of the selector the batch is taken from.
            text: Words of a name or a city the batch is narrowed to, None for every site.

        Returns:
            The response of ``GET /site-care/writing-batch``.
        """
        return self._batch_of(site_lists.writing_batch(db, user_id, settings, issue=issue, text=text), settings)

    def writing_batch_of(
        self, db: Session, user_id: int, settings: OwnerSettings, site_ids: list[int]
    ) -> WritingBatchResponse:
        """
        The sites picked elsewhere (by the assistant) whose emails are written in a row, those an email can leave for.

        Args:
            db: Active database session.
            user_id: The owner.
            settings: His settings.
            site_ids: The sites, in the order their emails are read.

        Returns:
            The response of ``POST /site-care/writing-batch``.
        """
        return self._batch_of(site_lists.writable_among(db, user_id, settings, site_ids), settings)

    def contacted(self, db: Session, user_id: int, now: datetime | None = None) -> ContactedResponse:
        """
        « Contactés »: the sites written to and those whose email waits for its time, grouped by where they stand.

        Args:
            db: Active database session.
            user_id: The owner.
            now: The current instant (naive UTC), the clock's when omitted.

        Returns:
            The response of ``GET /site-care/contacted``.
        """
        moment: datetime = now or naive_utc_now()
        contacted_sites: list[ContactedSite] = site_lists.contacted(db, user_id)
        groups: list[ContactedGroup] = []
        for key, label in self._CONTACTED_GROUPS:
            members: list[ContactedSite] = [each for each in contacted_sites if self.group_of(each) == key]
            if key == "scheduled":
                members.sort(key=lambda each: self._leaves_at(each))
            if not members:
                continue
            groups.append(
                ContactedGroup(
                    key=key,
                    label=f"{label} · {Counts.label(len(members))}",
                    rows=[
                        SiteRow(
                            id=each.site.id,
                            business_name=each.site.business_name,
                            fact=self._contacted_fact(each, key, moment),
                        )
                        for each in members
                    ],
                    shown_count=min(len(members), self.CONTACTED_ROWS_SHOWN),
                    more_label=Counts.others(len(members) - self.CONTACTED_ROWS_SHOWN),
                )
            )
        return ContactedResponse(groups=groups, empty_label=None if groups else "Aucun mail parti pour l’instant")

    @staticmethod
    def group_of(contacted: ContactedSite) -> ContactedGroupKey:
        """
        Where a contacted site stands, the most telling state first.

        Args:
            contacted: The site with what became of its emails.

        Returns:
            ``scheduled`` while its first email waits, then ``replied``, ``bounced``, ``opened``, else ``unopened``.
        """
        if contacted.is_scheduled:
            return "scheduled"
        if contacted.replied_at is not None:
            return "replied"
        if contacted.has_bounced:
            return "bounced"
        return "opened" if contacted.link_opened_at is not None else "unopened"

    def fact_of(self, site: SiteCareSite, settings: OwnerSettings) -> str:
        """
        The one fact a line shows under a business to contact: what was seen on its site.

        Args:
            site: The site.
            settings: The owner's settings.

        Returns:
            « Liens cachés vers des sites de casino », « PHP 7.4, plus de correctif de sécurité depuis 2022 ».
        """
        return site_views.heading_of(site_service.summary_of(site, settings.writing_rules).lead, site)

    def contacted_sentence(self, contacted: ContactedSite, now: datetime) -> str:
        """
        What became of a site's email, said in full where the lines of several states are mixed.

        Args:
            contacted: The site with what became of its emails.
            now: The current instant (naive UTC).

        Returns:
            « Programmé pour demain à 9 h », « A répondu hier à 12 h 49 », « A ouvert le lien samedi à 9 h »,
            « Adresse en erreur », else « Reçu samedi à 9 h » or « Envoyé samedi à 9 h ».
        """
        group: ContactedGroupKey = self.group_of(contacted)
        if group == "scheduled":
            return f"Programmé pour {scheduled_email_service.send_time_label(self._leaves_at(contacted))}"
        if group == "replied" and contacted.replied_at is not None:
            return f"A répondu {OwnerClock.past_moment(contacted.replied_at, now)}"
        if group == "bounced":
            return "Adresse en erreur"
        if group == "opened" and contacted.link_opened_at is not None:
            return f"A ouvert le lien {OwnerClock.past_moment(contacted.link_opened_at, now)}"
        return self._sent_sentence(contacted, now)

    @staticmethod
    def writing_label(count: int) -> str | None:
        """
        The label of the button that writes the most recent sites of a list in a row.

        Args:
            count: How many sites the list holds.

        Returns:
            « Écrire aux 10 plus récents », « Écrire au plus récent », None for an empty list.
        """
        if count <= 0:
            return None
        batch_size: int = min(count, SiteLists.WRITING_BATCH_SIZE)
        return "Écrire au plus récent" if batch_size == 1 else f"Écrire aux {batch_size} plus récents"

    def _batch_of(self, sites: list[SiteCareSite], settings: OwnerSettings) -> WritingBatchResponse:
        """The lines of the sites whose emails are written in a row."""
        return WritingBatchResponse(
            rows=[
                SiteRow(id=site.id, business_name=site.business_name, fact=self.fact_of(site, settings))
                for site in sites
            ]
        )

    def _to_contact_block(
        self,
        db: Session,
        key: Literal["hacked", "outdated"],
        issue: ContactIssue,
        candidates: list[ContactCandidate],
        settings: OwnerSettings,
        now: datetime,
        *,
        has_writing: bool,
    ) -> HomeBlock:
        """One block of sites to contact: how many, how many are new, and its three most recent."""
        members: list[ContactCandidate] = [
            candidate for candidate in candidates if site_lists.has_issue(issue, candidate.kinds_filter)
        ]
        latest_sites: list[SiteCareSite] = site_lists.sites_of(
            db, [candidate.site_id for candidate in members[: self.HOME_ROWS]]
        )
        return HomeBlock(
            key=key,
            label=MAIN_CONTACT_ISSUE_LABELS[issue],
            count_label=Counts.label(len(members)),
            pill=self._new_sites_pill(members, now),
            rows=[
                SiteRow(id=site.id, business_name=site.business_name, fact=self.fact_of(site, settings))
                for site in latest_sites
            ],
            writing_label=self.writing_label(len(members)) if has_writing else None,
        )

    @staticmethod
    def _new_sites_pill(members: list[ContactCandidate], now: datetime) -> HomePill | None:
        """« +2 cette nuit », else « +3 aujourd’hui », None when nothing was found since the night."""
        found_last_night: int = sum(1 for member in members if NightHours.is_of_latest_night(member.found_at, now))
        if found_last_night:
            return HomePill(label=f"+{Counts.label(found_last_night)} cette nuit", tone="neutral")
        today: date = OwnerClock.local(now).date()
        found_today: int = sum(1 for member in members if OwnerClock.local(member.found_at).date() == today)
        return HomePill(label=f"+{Counts.label(found_today)} aujourd’hui", tone="neutral") if found_today else None

    def _contacted_block(self, contacted_sites: list[ContactedSite], now: datetime) -> HomeBlock:
        """The block of the sites contacted: how many, the best news, and the three latest."""
        group_sizes: dict[ContactedGroupKey, int] = {key: 0 for key, _label in self._CONTACTED_GROUPS}
        for contacted in contacted_sites:
            group_sizes[self.group_of(contacted)] += 1
        pill: HomePill | None = None
        if group_sizes["replied"]:
            pill = HomePill(label=Counts.plural(group_sizes["replied"], "a répondu", "ont répondu"), tone="green")
        elif group_sizes["scheduled"]:
            pill = HomePill(label=Counts.plural(group_sizes["scheduled"], "programmé", "programmés"), tone="neutral")
        elif group_sizes["opened"]:
            pill = HomePill(
                label=Counts.plural(group_sizes["opened"], "a ouvert le lien", "ont ouvert le lien"), tone="green"
            )
        return HomeBlock(
            key="contacted",
            label="Contactés",
            count_label=Counts.label(len(contacted_sites)),
            pill=pill,
            rows=[
                SiteRow(
                    id=contacted.site.id,
                    business_name=contacted.site.business_name,
                    fact=self.contacted_sentence(contacted, now),
                )
                for contacted in contacted_sites[: self.HOME_ROWS]
            ],
        )

    @staticmethod
    def _care_block(db: Session, user_id: int) -> HomeBlock | None:
        """The block of the clients under care, None while the owner has none: it comes back with the first client."""
        plans: list[tuple[SiteCarePlan, SiteCareSite]] = care_plan_service.active_plans(db, user_id)
        if not plans:
            return None
        return HomeBlock(
            key="care",
            label="Clients en suivi",
            count_label=Counts.label(len(plans)),
            rows=[
                SiteRow(id=site.id, business_name=site.business_name, fact=site.host)
                for _plan, site in plans[: SiteListViews.HOME_ROWS]
            ],
        )

    @staticmethod
    def _sent_sentence(contacted: ContactedSite, now: datetime) -> str:
        """« Reçu samedi à 9 h » once the mailbox took the email, « Envoyé samedi à 9 h » until then."""
        first_log: EmailLog | None = contacted.first_log
        if first_log is not None and first_log.delivered_at is not None:
            return f"Reçu {OwnerClock.past_moment(first_log.delivered_at, now)}"
        sent_at: datetime = contacted.site.written_at or contacted.site.created_at
        return f"Envoyé {OwnerClock.past_moment(sent_at, now)}"

    def _contacted_fact(self, contacted: ContactedSite, group: ContactedGroupKey, now: datetime) -> str:
        """
        The fact of a line of « Contactés »: when, the group's title already telling what.

        A follow-up comes after the moment, « Aujourd’hui à 11 h 50 · relancé »: put first, it read as the moment of
        the follow-up.
        """
        if group == "scheduled":
            return OwnerClock.capitalized(scheduled_email_service.send_time_label(self._leaves_at(contacted)))
        moment: datetime | None = contacted.site.written_at
        if group == "replied":
            moment = contacted.replied_at
        elif group == "opened":
            moment = contacted.link_opened_at
        when: str = OwnerClock.capitalized(OwnerClock.past_moment(moment or contacted.site.created_at, now))
        if contacted.follow_up_log is not None:
            return f"{when} · relancé"
        return f"{when} · relance programmée" if contacted.planned_follow_up is not None else when

    @staticmethod
    def _leaves_at(contacted: ContactedSite) -> datetime:
        """When the first email planned for a site leaves."""
        planned: ScheduledEmail | None = contacted.planned_first_message
        return planned.scheduled_at if planned is not None else contacted.site.created_at

    @staticmethod
    def _issue_option(issue: ContactIssue, label: str, issue_counts: dict[ContactIssue, int]) -> IssueOption:
        """A choice of the selector with its count: « Sites piratés (48) »."""
        return IssueOption(key=issue.value, label=f"{label} ({Counts.label(issue_counts.get(issue, 0))})")

    @staticmethod
    def _empty_label(page: ToContactPage, *, is_searching: bool) -> str | None:
        """What an empty page says, None when it has lines."""
        if page.sites:
            return None
        return "Aucun résultat" if is_searching else "Aucun site à contacter"


site_list_views = SiteListViews()
