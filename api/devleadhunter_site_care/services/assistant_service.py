"""
The assistant of the sites: a conversation in plain words, answered from the owner's own sites.

The language model holds the conversation and picks the tools below; each tool reads the database and hands back
facts, lines and charts. The model never reads the database itself and the page only draws what a tool found. While
the model is off, the words of the question alone pick one tool.

The sites to contact come from the lists the screens read (:mod:`site_lists`): the most recent first, the same counts
and the same batch of emails written in a row, so an answer never disagrees with « À contacter ».
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import ClassVar

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import Session

from schemas.module_assistant import (
    AssistantAction,
    AssistantBar,
    AssistantChart,
    AssistantEmailReview,
    AssistantHighlight,
    AssistantHome,
    AssistantPastExchange,
    AssistantRow,
    AssistantSuggestion,
)
from services.module_assistant_engine import (
    AssistantArgumentReader,
    AssistantOutcome,
    AssistantTool,
    AssistantToolArguments,
    AssistantToolResult,
    module_assistant_engine,
)
from services.prospect_search.trade_catalog import TradeCatalog

from devleadhunter_site_care.catalog import KIND_LABELS, ContactIssue, IssueKind, SiteTab
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.schemas.assistant import SiteCareAssistantAnswer
from devleadhunter_site_care.schemas.site import SiteDetail, SiteListItem
from devleadhunter_site_care.services.care_plan_service import care_plan_service
from devleadhunter_site_care.services.night_hours import NightHours
from devleadhunter_site_care.services.owner_clock import OwnerClock
from devleadhunter_site_care.services.owner_settings_service import OwnerSettings, owner_settings_service
from devleadhunter_site_care.services.send_service import send_service
from devleadhunter_site_care.services.site_list_views import Counts, SiteListViews, site_list_views
from devleadhunter_site_care.services.site_lists import (
    ContactCandidate,
    ContactedSite,
    SiteLists,
    ToContactPage,
    site_lists,
)
from devleadhunter_site_care.services.site_message import Money
from devleadhunter_site_care.services.site_service import SiteListing, site_service
from devleadhunter_site_care.services.site_views import site_views
from devleadhunter_site_care.services.watch_service import WatchLine, watch_service


class AssistantService:
    """Answers questions about the sites, with the language model's tools or the words of the question alone."""

    CARDS_SHOWN: ClassVar[int] = 6
    ROWS_SHOWN: ClassVar[int] = 3
    CONTACTED_ROWS_SHOWN: ClassVar[int] = 5
    BARS_SHOWN: ClassVar[int] = 6
    WATCH_LINES_SHOWN: ClassVar[int] = 8
    TEXT_MAXIMUM_LENGTH: ClassVar[int] = 60
    SITE_PATH: ClassVar[str] = "/dashboard/site-care/sites"
    CONTACTED_PATH: ClassVar[str] = "/dashboard/site-care/contacted"
    WRITING_PATH: ClassVar[str] = "/dashboard/site-care/assistant/writing"
    WATCH_PATH: ClassVar[str] = "/dashboard/site-care/watch"
    CARE_PLANS_PATH: ClassVar[str] = "/dashboard/site-care/care-plans"
    SUBJECT: ClassVar[str] = (
        "Ce module regarde de l’extérieur les sites d’entreprises (artisans, commerces) et relève leurs soucis : "
        "site piraté, sécurité, version de PHP à risque, mise à jour en retard, e-mails, affichage sur téléphone, "
        "coordonnées, site daté, présentation dans Google. Il propose d’écrire au propriétaire avec un prix pour "
        "la correction, surveille les sites (la veille) et suit les clients qui paient un entretien mensuel."
    )
    WRITE_TO_HACKED_QUESTION: ClassVar[str] = f"Écris à {SiteLists.WRITING_BATCH_SIZE} sites piratés"
    OUTDATED_OF_THE_WEEK_QUESTION: ClassVar[str] = "Les sites pas à jour de la semaine"
    OPENED_QUESTION: ClassVar[str] = "Qui a ouvert son mail ?"
    COUNT_QUESTION: ClassVar[str] = "Combien de sites par type de souci ?"
    EMAIL_WRITING_WORDS: ClassVar[tuple[str, ...]] = ("écri", "prépar", "rédig")
    WRITING_ORDER_STARTS: ClassVar[tuple[str, ...]] = ("écri", "ecri", "contacte")
    NO_EMAIL_WORDS: ClassVar[tuple[str, ...]] = ("sans adresse", "sans e-mail", "sans email", "sans mail")
    NEXT_QUESTIONS_SHOWN: ClassVar[int] = 3
    HOME_LEAD: ClassVar[str] = "Posez une question sur vos sites, ou touchez une suggestion pour l’envoyer."
    QUESTIONS_ALWAYS_OFFERED: ClassVar[tuple[AssistantSuggestion, ...]] = (
        AssistantSuggestion(label=OUTDATED_OF_THE_WEEK_QUESTION, tone="amber", icon="i-lucide-triangle-alert"),
        AssistantSuggestion(label=OPENED_QUESTION, tone="green", icon="i-lucide-mail-open"),
        AssistantSuggestion(label=COUNT_QUESTION, tone="violet", icon="i-lucide-chart-no-axes-column"),
    )
    QUESTIONS_AFTER_A_TOOL: ClassVar[dict[str, tuple[str, ...]]] = {
        "compter_sites": (WRITE_TO_HACKED_QUESTION, OUTDATED_OF_THE_WEEK_QUESTION),
        "suivi_sites_contactes": (COUNT_QUESTION,),
    }
    QUESTIONS_BY_DEFAULT: ClassVar[tuple[str, ...]] = (OPENED_QUESTION, COUNT_QUESTION)
    COUNTED_KINDS: ClassVar[tuple[IssueKind, ...]] = tuple(
        kind for kind in IssueKind if kind not in (IssueKind.OK, IssueKind.REVIEW)
    )
    SEARCHED_ISSUES: ClassVar[tuple[ContactIssue, ...]] = tuple(
        issue for issue in ContactIssue if issue != ContactIssue.ALL
    )
    MAIN_ISSUE_WORDS_IN_QUESTIONS: ClassVar[tuple[tuple[ContactIssue, tuple[str, ...]], ...]] = (
        (ContactIssue.HACK, ("pirat", "hack")),
        (ContactIssue.OUTDATED, ("pas à jour", "pas a jour")),
    )
    PRECISE_ISSUE_WORDS_IN_QUESTIONS: ClassVar[tuple[tuple[ContactIssue, tuple[str, ...]], ...]] = (
        (ContactIssue.RISK, ("risque", "php")),
        (ContactIssue.LATE, ("retard", "mise à jour", "mises à jour", "wordpress")),
        (ContactIssue.SECURITY, ("sécurité", "cadenas", "https")),
        (ContactIssue.MOBILE, ("téléphone", "mobile")),
        (ContactIssue.CONTACT, ("coordonnées",)),
        (ContactIssue.DATED, ("daté", "vieux", "ancien")),
        (ContactIssue.GOOGLE, ("google",)),
        (ContactIssue.MAIL, ("mail",)),
    )
    ISSUE_NOUNS: ClassVar[dict[ContactIssue, tuple[str, str]]] = {
        ContactIssue.HACK: ("site piraté", "sites piratés"),
        ContactIssue.OUTDATED: ("site pas à jour", "sites pas à jour"),
    }
    PLAIN_NOUNS: ClassVar[tuple[str, str]] = ("site", "sites")
    WEEK_PERIOD: ClassVar[str] = "semaine"
    NIGHT_PERIOD: ClassVar[str] = "nuit"
    PERIODS: ClassVar[tuple[str, ...]] = (WEEK_PERIOD, NIGHT_PERIOD)
    TAB_CHOICES: ClassVar[dict[str, SiteTab]] = {
        "a_ecrire": SiteTab.TO_WRITE,
        "ecrits": SiteTab.WRITTEN,
        "sans_email": SiteTab.NO_EMAIL,
        "rien_a_signaler": SiteTab.NOTHING,
        "a_revoir": SiteTab.REVIEW,
        "tous": SiteTab.ALL,
    }
    TAB_WORDINGS: ClassVar[dict[SiteTab, tuple[str, str]]] = {
        SiteTab.TO_WRITE: ("à contacter", "à contacter"),
        SiteTab.WRITTEN: ("déjà contacté", "déjà contactés"),
        SiteTab.NO_EMAIL: ("sans adresse e-mail", "sans adresse e-mail"),
        SiteTab.NOTHING: ("sans souci relevé", "sans souci relevé"),
        SiteTab.REVIEW: ("à revoir", "à revoir"),
        SiteTab.ALL: ("en tout", "en tout"),
    }
    GROUPINGS: ClassVar[tuple[str, ...]] = ("souci", "etat", "ville", "metier")

    def home(self, db: Session, user_id: int) -> AssistantHome:
        """
        The questions offered before the first one, each of them leading somewhere.

        Args:
            db: Active database session.
            user_id: The owner.

        Returns:
            The order to write to hacked sites first, worded with the sites it opens and left out when no hacked
            site is left to write to, then the questions always offered.
        """
        writing_question: str | None = self.writing_to_hacked_question(db, user_id)
        suggestions: list[AssistantSuggestion] = list(self.QUESTIONS_ALWAYS_OFFERED)
        if writing_question is not None:
            suggestions.insert(0, AssistantSuggestion(label=writing_question, tone="red", icon="i-lucide-shield-alert"))
        return AssistantHome(lead=self.HOME_LEAD, suggestions=suggestions)

    def writing_to_hacked_question(self, db: Session, user_id: int) -> str | None:
        """
        The order to write to the hacked sites, worded with the sites it opens, so it never promises ten emails
        when three are left.

        Args:
            db: Active database session.
            user_id: The owner.

        Returns:
            « Écris à 10 sites piratés » while ten or more are left, « Écris aux 3 sites piratés », « Écris au site
            piraté »; None when no hacked site is left to write to.
        """
        settings: OwnerSettings = owner_settings_service.get(db, user_id)
        batch_size: int = len(site_lists.writing_batch(db, user_id, settings, issue=ContactIssue.HACK))
        if batch_size == 0:
            return None
        if batch_size == 1:
            return "Écris au site piraté"
        if batch_size < SiteLists.WRITING_BATCH_SIZE:
            return f"Écris aux {batch_size} sites piratés"
        return self.WRITE_TO_HACKED_QUESTION

    async def answer(
        self, db: Session, user_id: int, question: str, history: Sequence[AssistantPastExchange], now: datetime
    ) -> SiteCareAssistantAnswer:
        """
        Answer a question of the conversation.

        Args:
            db: Active database session.
            user_id: The owner.
            question: His words.
            history: The conversation so far, oldest first.
            now: The moment, naive UTC.

        Returns:
            The answer: the language model's words on what its tools read, or one tool's own sentence while the
            model is off or gave nothing usable.
        """
        outcome: AssistantOutcome | None = await module_assistant_engine.answer(
            db, user_id, subject=self.SUBJECT, tools=self.tools(now), question=question, history=history
        )
        if outcome is None:
            return self.answer_from_words(db, user_id, question, now)
        return SiteCareAssistantAnswer(
            text=outcome.text,
            cards=[card for card in outcome.cards if isinstance(card, SiteListItem)],
            rows=list(outcome.rows),
            rest_label=outcome.rest_label,
            action=outcome.action,
            chart=outcome.chart,
            highlight=outcome.highlight,
            email_review=outcome.email_review,
            next_questions=self._next_questions(
                db,
                user_id,
                outcome.next_questions or list(self.QUESTIONS_BY_DEFAULT),
                has_action=outcome.action is not None,
            ),
            context=outcome.context,
        )

    def answer_from_words(self, db: Session, user_id: int, question: str, now: datetime) -> SiteCareAssistantAnswer:
        """
        Answer a question without the language model: its words pick one tool.

        Args:
            db: Active database session.
            user_id: The owner.
            question: His words.
            now: The moment, naive UTC.

        Returns:
            What the tool read, in its own sentence.
        """
        tool_name, arguments = self.tool_call_of_words(question)
        tool: AssistantTool = next(tool for tool in self.tools(now) if tool.name == tool_name)
        result: AssistantToolResult = tool.run(db, user_id, arguments)
        return SiteCareAssistantAnswer(
            text=result.sentence,
            cards=[card for card in result.cards if isinstance(card, SiteListItem)],
            rows=list(result.rows),
            rest_label=result.rest_label,
            action=result.action,
            chart=result.chart,
            highlight=result.highlight,
            email_review=result.email_review,
            next_questions=self._next_questions(
                db,
                user_id,
                list(self.QUESTIONS_AFTER_A_TOOL.get(tool_name, self.QUESTIONS_BY_DEFAULT)),
                has_action=result.action is not None,
            ),
        )

    @classmethod
    def asks_to_write(cls, question: str) -> bool:
        """
        Whether a question asks to write to some sites.

        Args:
            question: The owner's words, or a question offered to him.

        Returns:
            True when it is an order to write or to contact (« Écris à 10 sites piratés »), or speaks of emails to
            write, prepare or draft.
        """
        words: str = question.lower().strip()
        if words.startswith(cls.WRITING_ORDER_STARTS):
            return True
        return "mail" in words and any(word in words for word in cls.EMAIL_WRITING_WORDS)

    @classmethod
    def tool_call_of_words(cls, question: str) -> tuple[str, AssistantToolArguments]:
        """
        Read a question without the language model.

        Args:
            question: The owner's words.

        Returns:
            The tool its words ask for, and its arguments.
        """
        words: str = question.lower()
        arguments: AssistantToolArguments = {}
        if "cette nuit" in words:
            arguments["periode"] = cls.NIGHT_PERIOD
        elif "semaine" in words:
            arguments["periode"] = cls.WEEK_PERIOD
        main_issue: ContactIssue | None = cls._issue_in(words, cls.MAIN_ISSUE_WORDS_IN_QUESTIONS)
        if cls.asks_to_write(question):
            if main_issue is not None:
                arguments["kind"] = main_issue.value
            return "preparer_mails", arguments
        if any(word in words for word in ("répon", "ouvert", "relanc")):
            return "suivi_sites_contactes", {}
        if any(word in words for word in ("combien", "répartition", "par type")):
            return "compter_sites", {"group_by": "souci"}
        if "veille" in words or "changé" in words:
            return "veille", {}
        if "client" in words or "suivi" in words:
            return "clients_en_suivi", {}
        is_without_email: bool = any(word in words for word in cls.NO_EMAIL_WORDS)
        issue: ContactIssue | None = main_issue or cls._issue_in(
            words,
            tuple(
                (precise_issue, issue_words)
                for precise_issue, issue_words in cls.PRECISE_ISSUE_WORDS_IN_QUESTIONS
                if not (is_without_email and precise_issue == ContactIssue.MAIL)
            ),
        )
        if issue is not None:
            arguments["kind"] = issue.value
        if is_without_email:
            arguments["tab"] = "sans_email"
        elif "déjà" in words or "contactés" in words:
            arguments["tab"] = "ecrits"
        elif "tous les sites" in words:
            arguments["tab"] = "tous"
        return "chercher_sites", arguments

    def tools(self, now: datetime) -> list[AssistantTool]:
        """
        The ways of reading the sites the language model may call.

        Args:
            now: The moment, naive UTC.

        Returns:
            The tools, each closed over the moment of the question.
        """
        issue_parameter: dict[str, object] = {
            "type": "string",
            "enum": [issue.value for issue in self.SEARCHED_ISSUES],
            "description": (
                "Type de souci : hack (site piraté), outdated (site pas à jour : version à risque ou mise à jour "
                "en retard, hors sites piratés), risk (version de PHP à risque), late (WordPress ou autre logiciel "
                "pas à jour), security (cadenas, https), mail (e-mails, SPF, DMARC), mobile (affichage sur "
                "téléphone), contact (coordonnées), dated (allure ancienne), google (présentation dans Google)."
            ),
        }
        period_parameter: dict[str, object] = {
            "type": "string",
            "enum": list(self.PERIODS),
            "description": (
                "Pour les sites à contacter seulement : semaine (trouvés depuis sept jours), nuit (trouvés cette nuit)."
            ),
        }
        return [
            AssistantTool(
                name="chercher_sites",
                description=(
                    "Liste des sites qui passent les filtres, avec leur nombre. Sans filtre : les sites à "
                    "contacter, les plus récents d’abord ; la page affiche les trois premiers et un bouton qui "
                    "ouvre l’écriture de leurs mails."
                ),
                parameters={
                    "kind": issue_parameter,
                    "text": {
                        "type": "string",
                        "description": "Une ville, un nom d’entreprise ou une adresse de site, cherché tel quel.",
                    },
                    "tab": {
                        "type": "string",
                        "enum": list(self.TAB_CHOICES),
                        "description": (
                            "a_ecrire (défaut : à contacter), ecrits (déjà contactés), sans_email, "
                            "rien_a_signaler, a_revoir, tous."
                        ),
                    },
                    "periode": period_parameter,
                },
                run=lambda db, user_id, arguments: self._search(db, user_id, arguments, now),
            ),
            AssistantTool(
                name="preparer_mails",
                description=(
                    "Choisit les sites à qui écrire un premier mail (dix au plus, les plus récents) : la page les "
                    "montre avec un bouton qui ouvre l’écriture des mails, relus un par un avant tout envoi. À "
                    "appeler quand il demande d’écrire, de préparer des mails ou de contacter des sites ; pour les "
                    "sites d’un échange précédent, reprends leurs « id »."
                ),
                parameters={
                    "site_ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Les « id » des sites, tels que les outils les ont donnés.",
                    },
                    "kind": {
                        **issue_parameter,
                        "description": "Sans « site_ids » : le type de souci des sites à contacter (hack, outdated…).",
                    },
                    "periode": period_parameter,
                },
                run=lambda db, user_id, arguments: self._prepare_emails(db, user_id, arguments, now),
            ),
            AssistantTool(
                name="compter_sites",
                description=(
                    "Répartition que la page affiche en graphique à barres : les sites à contacter par type de "
                    "souci, ou tous les sites contrôlés par état (à contacter, contactés…), ville ou métier."
                ),
                parameters={"group_by": {"type": "string", "enum": list(self.GROUPINGS)}},
                run=self._count,
            ),
            AssistantTool(
                name="suivi_sites_contactes",
                description=(
                    "Où en sont les mails partis : combien, qui a répondu, qui a ouvert le lien de sa page ; la "
                    "page affiche ces prospects en lignes."
                ),
                run=lambda db, user_id, _arguments: self._contacted(db, user_id, now),
            ),
            AssistantTool(
                name="detail_site",
                description=(
                    "Fiche complète d’un site : ce qui est à corriger, à surveiller, ce qui va bien, l’offre et "
                    "son prix, l’entretien mensuel, les messages déjà envoyés et leur état. À appeler pour toute "
                    "question sur un site précis."
                ),
                parameters={
                    "text": {
                        "type": "string",
                        "description": "Nom de l’entreprise ou adresse du site, pour le retrouver.",
                    }
                },
                run=self._detail,
            ),
            AssistantTool(
                name="veille",
                description=(
                    "Ce que la veille a vu ces derniers jours (sites piratés, sites tombés, points qui se sont "
                    "dégradés) et les échéances qui approchent (fin de suivi d’une version de PHP, certificats)."
                ),
                run=lambda db, user_id, _arguments: self._watch(db, user_id, now),
            ),
            AssistantTool(
                name="clients_en_suivi",
                description=(
                    "Les clients qui paient l’entretien mensuel : leur nombre, le revenu par mois et leur liste."
                ),
                run=lambda db, user_id, _arguments: self._care_plans(db, user_id),
            ),
        ]

    def _search(
        self, db: Session, user_id: int, arguments: AssistantToolArguments, now: datetime
    ) -> AssistantToolResult:
        """
        The sites that match the filters: the sites to contact unless another tab is asked for.

        Args:
            db: Active database session.
            user_id: The owner.
            arguments: The filters the model or the words gave.
            now: The moment, naive UTC.

        Returns:
            Their count and their first lines; a town or a name no site to contact holds is looked for among every
            site.
        """
        settings: OwnerSettings = owner_settings_service.get(db, user_id)
        tab: SiteTab = self.TAB_CHOICES[
            AssistantArgumentReader.choice(arguments, "tab", list(self.TAB_CHOICES), default="a_ecrire")
        ]
        issue: ContactIssue = self._issue_of(arguments)
        text: str | None = AssistantArgumentReader.words(arguments, "text", longest=self.TEXT_MAXIMUM_LENGTH)
        if tab == SiteTab.TO_WRITE:
            period: str = AssistantArgumentReader.choice(arguments, "periode", self.PERIODS, default="")
            found_since: datetime | None = self._period_start(period, now)
            page: ToContactPage = site_lists.to_contact(
                db, user_id, issue=issue, text=text, limit=self.CARDS_SHOWN, offset=0, found_since=found_since
            )
            if page.matching_count > 0 or text is None:
                return self._to_contact_result(db, user_id, settings, page, issue, text, found_since, period)
            tab = SiteTab.ALL
        listing: SiteListing = self._listing(db, user_id, tab, issue, text)
        found: int = listing.matching_count
        one, several = self.TAB_WORDINGS[tab]
        described: str = (
            f"{self._counted_sites(found, issue)} {one if found <= 1 else several}{self._narrowed_by(issue, text)}"
        )
        cards: list[SiteListItem] = site_views.list_items(db, listing.sites, settings)
        return AssistantToolResult(
            facts={"nombre": found, "filtres": described, "affiches": self._card_facts(cards)},
            sentence=f"{described}.",
            cards=cards,
            rows=self._site_rows(listing.sites[: self.ROWS_SHOWN], settings),
            rest_label=Counts.others(found - min(found, self.ROWS_SHOWN)),
        )

    def _to_contact_result(
        self,
        db: Session,
        user_id: int,
        settings: OwnerSettings,
        page: ToContactPage,
        issue: ContactIssue,
        text: str | None,
        found_since: datetime | None,
        period: str,
    ) -> AssistantToolResult:
        """
        What a search among the sites to contact gives the page.

        Args:
            db: Active database session.
            user_id: The owner.
            settings: His settings.
            page: The first sites found, with their count.
            issue: The kind of issue they were narrowed to.
            text: The words they were narrowed to, None for none.
            found_since: The instant they were found from, None for every site.
            period: The period asked for, empty for none.

        Returns:
            Their count, their three most recent lines and the button that writes the most recent ones in a row.
        """
        found: int = page.matching_count
        when: str = "à contacter"
        if found_since is not None:
            found_word: str = "trouvés" if found > 1 else "trouvé"
            when = (
                f"{found_word} cette nuit"
                if period == self.NIGHT_PERIOD
                else f"{found_word} depuis {OwnerClock.weekday(found_since)}"
            )
        described: str = f"{self._counted_sites(found, issue)} {when}{self._narrowed_by(issue, text)}"
        if found == 0:
            return AssistantToolResult(facts={"nombre": 0, "filtres": described}, sentence=f"{described}.")
        cards: list[SiteListItem] = site_views.list_items(db, page.sites, settings)
        batch: list[SiteCareSite] = site_lists.writing_batch(
            db, user_id, settings, issue=issue, text=text, found_since=found_since
        )
        return AssistantToolResult(
            facts={"nombre": found, "filtres": described, "affiches": self._card_facts(cards)},
            sentence=f"{described}.",
            cards=cards,
            rows=self._site_rows(page.sites[: self.ROWS_SHOWN], settings),
            rest_label=Counts.others(found - min(found, self.ROWS_SHOWN)),
            action=self._writing_action(SiteListViews.writing_label(len(batch)), batch),
        )

    def _prepare_emails(
        self, db: Session, user_id: int, arguments: AssistantToolArguments, now: datetime
    ) -> AssistantToolResult:
        """
        The sites to write a first email to, ten at most: the ones the model named, else the most recent to contact.

        Args:
            db: Active database session.
            user_id: The owner.
            arguments: The sites the model named, or the kind of issue and the period of the sites to contact.
            now: The moment, naive UTC.

        Returns:
            Their lines and the button that opens the writing of their emails; only the sites a first email can
            leave for are kept.
        """
        settings: OwnerSettings = owner_settings_service.get(db, user_id)
        issue: ContactIssue = self._issue_of(arguments)
        named_sites: list[SiteCareSite] = [
            site
            for site in site_lists.sites_of(db, AssistantArgumentReader.whole_numbers(arguments, "site_ids"))
            if site.user_id == user_id and site.archived_at is None
        ]
        sites: list[SiteCareSite]
        if named_sites:
            sites = [site for site in named_sites if send_service.first_message_refusal(db, site, settings) is None][
                : SiteLists.WRITING_BATCH_SIZE
            ]
            if not sites:
                return AssistantToolResult(
                    facts={"nombre": 0}, sentence="Aucun de ces sites ne peut recevoir de premier mail pour l’instant."
                )
            sentence: str = (
                "Voici le site à qui écrire." if len(sites) == 1 else f"Voici les {len(sites)} sites à qui écrire."
            )
        else:
            period: str = AssistantArgumentReader.choice(arguments, "periode", self.PERIODS, default="")
            sites = site_lists.writing_batch(
                db, user_id, settings, issue=issue, found_since=self._period_start(period, now)
            )
            if not sites:
                return AssistantToolResult(
                    facts={"nombre": 0},
                    sentence=f"{self._counted_sites(0, issue)} à contacter{self._narrowed_by(issue, None)}.",
                )
            one, several = self.ISSUE_NOUNS.get(issue, self.PLAIN_NOUNS)
            sentence = (
                f"Voici le {one} le plus récent{self._narrowed_by(issue, None)}."
                if len(sites) == 1
                else f"Voici les {len(sites)} {several} les plus récents{self._narrowed_by(issue, None)}."
            )
        return AssistantToolResult(
            facts={"nombre": len(sites), "sites": [site.business_name for site in sites]},
            sentence=sentence,
            rows=self._site_rows(sites[: self.ROWS_SHOWN], settings),
            rest_label=Counts.others(len(sites) - self.ROWS_SHOWN),
            action=self._writing_action(
                "Écrire le mail de ce site" if len(sites) == 1 else f"Écrire les mails de ces {len(sites)} sites",
                sites,
            ),
            email_review=AssistantEmailReview(
                label=Counts.plural(len(sites), "mail", "mails"), record_ids=[site.id for site in sites]
            ),
        )

    def _next_questions(self, db: Session, user_id: int, questions: list[str], *, has_action: bool) -> list[str]:
        """
        The questions offered under an answer.

        Args:
            db: Active database session.
            user_id: The owner.
            questions: The questions the model or the words offered.
            has_action: Whether the answer already carries the button that writes the emails.

        Returns:
            The questions, three at most; none asks to write when the button does it, and the order to write to
            hacked sites says how many are left, or goes when none is.
        """
        kept: list[str] = []
        for question in questions:
            if has_action and self.asks_to_write(question):
                continue
            if question != self.WRITE_TO_HACKED_QUESTION:
                kept.append(question)
                continue
            writing_question: str | None = self.writing_to_hacked_question(db, user_id)
            if writing_question is not None:
                kept.append(writing_question)
        return kept[: self.NEXT_QUESTIONS_SHOWN]

    def _listing(self, db: Session, user_id: int, tab: SiteTab, issue: ContactIssue, text: str | None) -> SiteListing:
        """The first sites of a tab that match a kind of issue and some words."""
        return site_service.list_sites(
            db,
            user_id,
            tab=tab,
            trade=None,
            kind=None,
            text=text,
            limit=self.CARDS_SHOWN,
            offset=0,
            condition=site_lists.issue_filter(issue),
        )

    def _count(self, db: Session, user_id: int, arguments: AssistantToolArguments) -> AssistantToolResult:
        """
        The sites split one way: those to contact by kind of issue, else every site checked.

        Args:
            db: Active database session.
            user_id: The owner.
            arguments: How to split them.

        Returns:
            The total and the chart, largest first.
        """
        grouping: str = AssistantArgumentReader.choice(arguments, "group_by", self.GROUPINGS, default="souci")
        if grouping == "souci":
            candidates: list[ContactCandidate] = site_lists.candidates(db, user_id)
            if not candidates:
                return AssistantToolResult(facts={"nombre": 0}, sentence="Aucun site à contacter pour l’instant.")
            return self._chart_result(
                f"{Counts.plural(len(candidates), 'site', 'sites')} à contacter",
                len(candidates),
                "Sites à contacter par type de souci",
                {
                    KIND_LABELS[kind]: sum(
                        1
                        for candidate in candidates
                        if site_lists.has_issue(ContactIssue(kind.value), candidate.kinds_filter)
                    )
                    for kind in self.COUNTED_KINDS
                },
            )
        owned: ColumnElement[bool] = self._owned_sites_condition(user_id)
        total: int = self._count_sites(db, owned)
        if total == 0:
            return AssistantToolResult(facts={"nombre": 0}, sentence="Aucun site contrôlé pour l’instant.")
        counts: dict[str, int]
        if grouping == "etat":
            title: str = "Sites par état"
            counts = {
                OwnerClock.capitalized(several): self._count_sites(db, and_(owned, site_service.tab_filter(tab)))
                for tab, (_one, several) in self.TAB_WORDINGS.items()
                if tab != SiteTab.ALL
            }
        else:
            column = SiteCareSite.city if grouping == "ville" else SiteCareSite.trade
            title = "Sites par ville" if grouping == "ville" else "Sites par métier"
            rows = db.execute(
                select(column, func.count()).where(owned, column.is_not(None), column != "").group_by(column)
            ).all()
            counts = {
                (str(value) if grouping == "ville" else TradeCatalog.resolve(str(value)).label): int(count)
                for value, count in rows
            }
        return self._chart_result(f"{Counts.plural(total, 'site contrôlé', 'sites contrôlés')}", total, title, counts)

    def _chart_result(self, counted: str, total: int, title: str, counts: dict[str, int]) -> AssistantToolResult:
        """
        A split of some sites as the page draws it.

        Args:
            counted: The sites split, in words (« 48 sites à contacter »).
            total: How many they are.
            title: The title of the chart.
            counts: How many sites each bar holds.

        Returns:
            The total and the bars, largest first.
        """
        ranked: list[tuple[str, int]] = sorted(
            ((label, count) for label, count in counts.items() if count > 0), key=lambda item: (-item[1], item[0])
        )
        bars: list[AssistantBar] = [
            AssistantBar(label=label, value=count) for label, count in ranked[: self.BARS_SHOWN]
        ]
        if not bars:
            return AssistantToolResult(facts={"nombre": total}, sentence=f"{counted}, rien à répartir.")
        return AssistantToolResult(
            facts={"nombre": total, "repartition": title, "barres": dict(ranked[:20])},
            sentence=(
                f"{counted}. En tête : {bars[0].label.lower()}, sur {Counts.plural(bars[0].value, 'site', 'sites')}."
            ),
            chart=AssistantChart(title=title, bars=bars),
        )

    def _contacted(self, db: Session, user_id: int, now: datetime) -> AssistantToolResult:
        """
        Where the emails that left stand.

        Args:
            db: Active database session.
            user_id: The owner.
            now: The moment, naive UTC.

        Returns:
            The counts, and the lines of the businesses that answered then of those that opened the link.
        """
        contacted_sites: list[ContactedSite] = site_lists.contacted(db, user_id)
        sent_sites: list[ContactedSite] = [each for each in contacted_sites if not each.is_scheduled]
        scheduled_count: int = len(contacted_sites) - len(sent_sites)
        if not sent_sites:
            return AssistantToolResult(
                facts={"sites_contactes": 0, "mails_programmes": scheduled_count},
                sentence=(
                    "Aucun mail parti pour l’instant, "
                    f"{Counts.plural(scheduled_count, 'mail programmé', 'mails programmés')}."
                    if scheduled_count
                    else "Vous n’avez encore écrit à aucun site."
                ),
            )
        replied_sites: list[ContactedSite] = [each for each in sent_sites if SiteListViews.group_of(each) == "replied"]
        opened_sites: list[ContactedSite] = [each for each in sent_sites if SiteListViews.group_of(each) == "opened"]
        bounced_count: int = sum(1 for each in sent_sites if SiteListViews.group_of(each) == "bounced")
        noticed_sites: list[ContactedSite] = [*replied_sites, *opened_sites]
        return AssistantToolResult(
            facts={
                "sites_contactes": len(sent_sites),
                "reponses": [each.site.business_name for each in replied_sites[: self.CARDS_SHOWN]],
                "nombre_de_reponses": len(replied_sites),
                "liens_ouverts": [each.site.business_name for each in opened_sites[: self.CARDS_SHOWN]],
                "nombre_de_liens_ouverts": len(opened_sites),
                "adresses_en_erreur": bounced_count,
                "mails_programmes": scheduled_count,
            },
            sentence=self._contacted_sentence(len(replied_sites), len(opened_sites), len(sent_sites)),
            rows=[
                AssistantRow(
                    title=each.site.business_name,
                    fact=site_list_views.contacted_sentence(each, now),
                    to=f"{self.CONTACTED_PATH}/{each.site.id}",
                )
                for each in noticed_sites[: self.CONTACTED_ROWS_SHOWN]
            ],
            rest_label=Counts.others(len(noticed_sites) - self.CONTACTED_ROWS_SHOWN),
        )

    @staticmethod
    def _contacted_sentence(reply_count: int, opened_count: int, sent_count: int) -> str:
        """
        Where the emails stand, in one or two sentences.

        Args:
            reply_count: How many businesses answered.
            opened_count: How many opened the link without answering.
            sent_count: How many first emails left.

        Returns:
            « 4 prospects ont ouvert le lien, sur 24 mails partis. Aucune réponse pour l’instant. »
        """
        sent: str = f"sur {Counts.plural(sent_count, 'mail parti', 'mails partis')}"
        replied: str = Counts.plural(reply_count, "prospect a répondu", "prospects ont répondu")
        if reply_count and opened_count:
            opened_after_replies: str = Counts.plural(opened_count, "a ouvert le lien", "ont ouvert le lien")
            return f"{replied} et {opened_after_replies}, {sent}."
        if reply_count:
            return f"{replied}, {sent}."
        if opened_count:
            opened: str = Counts.plural(opened_count, "prospect a ouvert le lien", "prospects ont ouvert le lien")
            return f"{opened}, {sent}. Aucune réponse pour l’instant."
        return f"Ni réponse ni lien ouvert pour l’instant, {sent}."

    def _detail(self, db: Session, user_id: int, arguments: AssistantToolArguments) -> AssistantToolResult:
        """
        The whole sheet of one site.

        Args:
            db: Active database session.
            user_id: The owner.
            arguments: Words of its business name or of its address.

        Returns:
            What is to fix, to watch and fine, its offer and its messages, with the line that opens its sheet.
        """
        text: str | None = AssistantArgumentReader.words(arguments, "text", longest=self.TEXT_MAXIMUM_LENGTH)
        if text is None:
            return AssistantToolResult(facts={"trouve": False}, sentence="Dites-moi de quel site vous parlez.")
        listing: SiteListing = self._listing(db, user_id, SiteTab.ALL, ContactIssue.ALL, text)
        if not listing.sites:
            return AssistantToolResult(facts={"trouve": False}, sentence=f"Aucun site ne correspond à « {text} ».")
        settings: OwnerSettings = owner_settings_service.get(db, user_id)
        site: SiteCareSite = listing.sites[0]
        detail: SiteDetail = site_views.detail(db, site, settings)
        return AssistantToolResult(
            facts={
                "trouve": True,
                "entreprise": detail.business_name,
                "metier": detail.trade_label,
                "ville": detail.city,
                "site": detail.domain,
                "etat": detail.state.label,
                "adresse_email_connue": detail.email is not None,
                "a_corriger": [{"souci": point.kind_label, "constat": point.fact} for point in detail.fixes],
                "a_surveiller": [{"souci": point.kind_label, "constat": point.fact} for point in detail.watches],
                "ce_qui_va_bien": detail.good_line,
                "offre": [{"correction": line.label, "prix": line.price_label} for line in detail.offer],
                "prix_a_proposer": detail.price_label,
                "entretien_mensuel": detail.monthly_label,
                "messages_envoyes": [
                    {"objet": sent.subject, "etat": sent.status_label} for sent in detail.sent_messages
                ],
                "client_en_suivi": detail.care_plan is not None,
            },
            sentence=f"{detail.business_name} ({detail.domain}) : {detail.lead.sentence}",
            cards=site_views.list_items(db, [site], settings),
            rows=self._site_rows([site], settings),
        )

    def _watch(self, db: Session, user_id: int, now: datetime) -> AssistantToolResult:
        """
        What the watch saw lately and the dates coming up.

        Args:
            db: Active database session.
            user_id: The owner.
            now: The moment, naive UTC.

        Returns:
            The lines of the watch page, the most pressing as the highlight.
        """
        changes: list[WatchLine] = watch_service.recent_changes(
            watch_service.changes_that_still_hold(db, user_id, now), now
        )
        deadlines: list[WatchLine] = [watch_date.line for watch_date in watch_service.upcoming_dates(db, user_id, now)]
        if not changes and not deadlines:
            return AssistantToolResult(
                facts={"changements": [], "echeances": []}, sentence="Rien de nouveau dans la veille."
            )
        first: WatchLine = (changes or deadlines)[0]
        return AssistantToolResult(
            facts={
                "changements": [
                    {"titre": line.title, "detail": line.detail, "quand": line.when_label, "sites": line.site_count}
                    for line in changes[: self.WATCH_LINES_SHOWN]
                ],
                "echeances": [
                    {"titre": line.title, "detail": line.detail, "quand": line.when_label, "sites": line.site_count}
                    for line in deadlines[: self.WATCH_LINES_SHOWN]
                ],
            },
            sentence=(
                f"{len(changes)} changement{'s' if len(changes) > 1 else ''} vu{'s' if len(changes) > 1 else ''} "
                f"ces derniers jours, {len(deadlines)} échéance{'s' if len(deadlines) > 1 else ''} à venir."
            ),
            highlight=AssistantHighlight(
                title=first.title,
                badge=first.when_label,
                meta=first.detail,
                text=None,
                link_label="Ouvrir la veille",
                link_to=self.WATCH_PATH,
            ),
        )

    def _care_plans(self, db: Session, user_id: int) -> AssistantToolResult:
        """
        The clients under monthly care.

        Args:
            db: Active database session.
            user_id: The owner.

        Returns:
            Their count, what they bring each month and their list.
        """
        plans = care_plan_service.active_plans(db, user_id)
        if not plans:
            return AssistantToolResult(facts={"clients": 0}, sentence="Aucun client en suivi pour l’instant.")
        monthly_cents: int = sum(plan.monthly_price_cents for plan, _site in plans)
        return AssistantToolResult(
            facts={
                "clients": len(plans),
                "revenu_mensuel": Money.euros(monthly_cents),
                "liste": [
                    {
                        "entreprise": site.business_name,
                        "site": site.host,
                        "par_mois": Money.euros(plan.monthly_price_cents),
                    }
                    for plan, site in plans[:20]
                ],
            },
            sentence=(
                f"{len(plans)} client{'s' if len(plans) > 1 else ''} en suivi, {Money.euros(monthly_cents)} par mois."
            ),
            highlight=AssistantHighlight(
                title="Clients en suivi",
                badge=str(len(plans)),
                meta=f"{Money.euros(monthly_cents)} par mois",
                text=None,
                link_label="Ouvrir les clients en suivi",
                link_to=self.CARE_PLANS_PATH,
            ),
        )

    def _issue_of(self, arguments: AssistantToolArguments) -> ContactIssue:
        """The kind of issue a tool was asked for, every issue when it names none."""
        return ContactIssue(
            AssistantArgumentReader.choice(
                arguments,
                "kind",
                [issue.value for issue in self.SEARCHED_ISSUES],
                default=ContactIssue.ALL.value,
            )
        )

    def _period_start(self, period: str, now: datetime) -> datetime | None:
        """The instant a period asked for begins at (naive UTC), None when none is asked for."""
        if period == self.NIGHT_PERIOD:
            return NightHours.latest_opening(now)
        return OwnerClock.a_week_ago(now) if period == self.WEEK_PERIOD else None

    def _counted_sites(self, count: int, issue: ContactIssue) -> str:
        """Some sites in words: « Aucun site piraté », « 1 site », « 48 sites pas à jour »."""
        one, several = self.ISSUE_NOUNS.get(issue, self.PLAIN_NOUNS)
        return f"Aucun {one}" if count == 0 else Counts.plural(count, one, several)

    def _narrowed_by(self, issue: ContactIssue, text: str | None) -> str:
        """What follows the count when the sites are narrowed to one precise kind of issue or to some words."""
        narrowed: str = ""
        if issue != ContactIssue.ALL and issue not in self.ISSUE_NOUNS:
            narrowed += f" avec le souci « {KIND_LABELS[IssueKind(issue.value)]} »"
        if text is not None:
            narrowed += f" pour « {text} »"
        return narrowed

    def _site_rows(self, sites: list[SiteCareSite], settings: OwnerSettings) -> list[AssistantRow]:
        """The lines of some sites: the business, what was seen on its site, and the sheet a touch opens."""
        return [
            AssistantRow(
                title=site.business_name,
                fact=site_list_views.fact_of(site, settings),
                to=f"{self.CONTACTED_PATH if site.written_at is not None else self.SITE_PATH}/{site.id}",
            )
            for site in sites
        ]

    def _writing_action(self, label: str | None, sites: list[SiteCareSite]) -> AssistantAction | None:
        """The button that opens the emails of some sites written in a row, None when there is none to write."""
        if label is None or not sites:
            return None
        return AssistantAction(label=label, to=f"{self.WRITING_PATH}?sites={','.join(str(site.id) for site in sites)}")

    @staticmethod
    def _issue_in(
        words: str, issue_words_in_questions: tuple[tuple[ContactIssue, tuple[str, ...]], ...]
    ) -> ContactIssue | None:
        """The first kind of issue a question speaks of, None when it names none."""
        return next(
            (issue for issue, issue_words in issue_words_in_questions if any(word in words for word in issue_words)),
            None,
        )

    @staticmethod
    def _card_facts(cards: list[SiteListItem]) -> list[dict[str, object]]:
        """What the language model reads of the sites shown."""
        return [
            {
                "id": card.id,
                "entreprise": card.business_name,
                "metier": card.trade_label,
                "ville": card.city,
                "site": card.domain,
                "souci_principal": card.lead.kind_label,
                "constat": card.lead.sentence,
                "aussi": card.also,
                "prix_a_proposer": card.price_label,
                "etat": card.state.label,
            }
            for card in cards
        ]

    @staticmethod
    def _owned_sites_condition(user_id: int) -> ColumnElement[bool]:
        """The owner's sites still in his list."""
        return and_(SiteCareSite.user_id == user_id, SiteCareSite.archived_at.is_(None))

    @staticmethod
    def _count_sites(db: Session, condition: ColumnElement[bool]) -> int:
        """How many sites match a condition."""
        return int(db.execute(select(func.count()).select_from(SiteCareSite).where(condition)).scalar() or 0)


assistant_service: AssistantService = AssistantService()
