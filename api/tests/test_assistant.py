"""The assistant: a conversation the language model holds with tools, or one tool picked by the words alone."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import CHECK_DAY, reading_of
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from models.email_log import EmailLog
from models.user import User
from services.module_assistant_engine import (
    AssistantTool,
    AssistantToolArguments,
    AssistantToolResult,
    ModuleAssistantEngine,
)

from devleadhunter_site_care.catalog import IssueKind, SiteStatus
from devleadhunter_site_care.models.care_plan import SiteCarePlan
from devleadhunter_site_care.models.sent_message import SiteCareSentMessage
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.schemas.site import SiteListItem
from devleadhunter_site_care.services.assistant_service import AssistantService
from devleadhunter_site_care.services.owner_settings_service import owner_settings_service
from devleadhunter_site_care.services.send_service import FIRST_MESSAGE
from devleadhunter_site_care.services.site_reader import HiddenGamblingLink
from devleadhunter_site_care.services.site_service import SiteService, site_service

_API: str = "/api/v1/site-care/assistant"
_HACKED: dict[str, Any] = {
    "gambling_links": ["x.com"],
    "has_hidden_gambling_link": True,
    "hidden_gambling_links": [HiddenGamblingLink(words="bahis siteleri", address="x.com/compte")],
}
_OLD_PHP: dict[str, Any] = {"powered_by": "PHP/7.4.33"}


@pytest.fixture(autouse=True)
def language_model_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """The language model is off: the words of a question alone pick the tool."""
    monkeypatch.setattr(ModuleAssistantEngine, "is_available", property(lambda _self: False))


def _site(
    db: Session,
    owner: User,
    *,
    host: str,
    kinds: tuple[IssueKind, ...],
    city: str = "Rennes",
    written_at: datetime | None = None,
    page_opened_at: datetime | None = None,
) -> SiteCareSite:
    """A site to write to, with its kinds of issue."""
    site = SiteCareSite(
        user_id=owner.id,
        business_name=f"Entreprise {host}",
        trade="paysagiste",
        city=city,
        website=f"https://{host}",
        host=host,
        email=f"contact@{host}",
        status=SiteStatus.TO_WRITE.value,
        kinds_filter="," + ",".join(kind.value for kind in kinds) + ",",
        search_text=SiteService.search_text_of(f"Entreprise {host}", city, host),
        checked_at=CHECK_DAY,
        page_slug=host,
        written_at=written_at,
        page_opened_at=page_opened_at,
    )
    db.add(site)
    db.commit()
    return site


def _read_site(
    db: Session, owner: User, *, host: str, found_at: datetime = CHECK_DAY, city: str = "Rennes", **facts: Any
) -> SiteCareSite:
    """A site a check read at ``found_at``, its home page healthy but for ``facts``: an email can be written to it."""
    site = SiteCareSite(
        user_id=owner.id,
        business_name=f"Entreprise {host}",
        trade="paysagiste",
        city=city,
        website=f"https://{host}",
        host=host,
        status="",
        page_slug=host,
        search_text=SiteService.search_text_of(f"Entreprise {host}", city, host),
    )
    db.add(site)
    asyncio.run(
        site_service.apply_reading(
            db, site, reading_of(host, read_at=found_at, **facts), owner_settings_service.get(db, owner.id)
        )
    )
    db.commit()
    return site


def _first_email(db: Session, owner: User, site: SiteCareSite, *, replied_at: datetime | None = None) -> None:
    """The first email of a site, as the send keeps it."""
    log = EmailLog(
        user_id=owner.id,
        recipient_email=site.email or "",
        subject="Votre site",
        body_html="",
        provider="resend",
        replied_at=replied_at,
    )
    db.add(log)
    db.flush()
    db.add(
        SiteCareSentMessage(
            user_id=owner.id,
            site_id=site.id,
            email_log_id=log.id,
            kind=FIRST_MESSAGE,
            subject="Votre site",
            with_page_link=True,
            sent_at=site.written_at or CHECK_DAY,
        )
    )
    site.last_email_log_id = log.id
    db.commit()


def _claude_saying(monkeypatch: pytest.MonkeyPatch, replies: list[SimpleNamespace]) -> list[dict[str, Any]]:
    """Make Claude give these messages in order; each request is returned as it left."""
    received: list[dict[str, Any]] = []

    async def create_message(
        _self: ModuleAssistantEngine, *, messages: list[dict[str, Any]], **request: object
    ) -> SimpleNamespace:
        received.append({**request, "messages": list(messages)})
        return replies[len(received) - 1]

    monkeypatch.setattr(ModuleAssistantEngine, "is_available", property(lambda _self: True))
    monkeypatch.setattr(ModuleAssistantEngine, "_create_message", create_message)
    return received


def _tool_call(name: str, arguments: dict[str, Any]) -> SimpleNamespace:
    """A message of Claude that calls one tool."""
    return SimpleNamespace(
        stop_reason="tool_use", content=[SimpleNamespace(type="tool_use", id="call_1", name=name, input=arguments)]
    )


def _final_answer(answer: str, next_questions: list[str]) -> SimpleNamespace:
    """A final message of Claude, in the JSON format the engine asks for."""
    text: str = json.dumps(
        {"answer": answer, "next_questions": next_questions, "needs_no_data": False}, ensure_ascii=False
    )
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


def _run(db: Session, owner: User, tool_name: str, arguments: AssistantToolArguments) -> AssistantToolResult:
    """Run one of the assistant's tools the way the language model calls it."""
    tool: AssistantTool = next(tool for tool in AssistantService().tools(CHECK_DAY) if tool.name == tool_name)
    return tool.run(db, owner.id, arguments)


def test_the_words_alone_tell_the_kind_of_issue_and_the_tab() -> None:
    assert AssistantService.tool_call_of_words("Les sites piratés à contacter") == ("chercher_sites", {"kind": "hack"})
    assert AssistantService.tool_call_of_words("Les sites déjà contactés") == ("chercher_sites", {"tab": "ecrits"})


def test_the_words_alone_tell_a_count_the_replies_and_the_watch() -> None:
    assert AssistantService.tool_call_of_words("Combien de sites par type de souci ?")[0] == "compter_sites"
    assert AssistantService.tool_call_of_words("Qui m’a répondu ou a ouvert sa page ?")[0] == "suivi_sites_contactes"
    assert AssistantService.tool_call_of_words("Quoi de neuf dans la veille ?")[0] == "veille"


def test_the_words_alone_ask_for_the_emails_before_the_kind_of_issue_mail() -> None:
    assert AssistantService.tool_call_of_words("Écrire les mails de ces sites") == ("preparer_mails", {})
    assert AssistantService.tool_call_of_words("Les sites dont les e-mails sont mal réglés") == (
        "chercher_sites",
        {"kind": "mail"},
    )
    assert AssistantService.tool_call_of_words("Les sites piratés sans adresse e-mail") == (
        "chercher_sites",
        {"kind": "hack", "tab": "sans_email"},
    )


def test_the_words_alone_read_the_questions_the_home_offers() -> None:
    assert AssistantService.tool_call_of_words(AssistantService.WRITE_TO_HACKED_QUESTION) == (
        "preparer_mails",
        {"kind": "hack"},
    )
    assert AssistantService.tool_call_of_words(AssistantService.OUTDATED_OF_THE_WEEK_QUESTION) == (
        "chercher_sites",
        {"kind": "outdated", "periode": "semaine"},
    )
    assert AssistantService.tool_call_of_words(AssistantService.OPENED_QUESTION)[0] == "suivi_sites_contactes"
    assert AssistantService.tool_call_of_words(AssistantService.COUNT_QUESTION)[0] == "compter_sites"
    for writing_question in ("Écris aux 3 sites piratés", "Écris au site piraté"):
        assert AssistantService.tool_call_of_words(writing_question) == ("preparer_mails", {"kind": "hack"})


def test_sites_to_contact_come_with_the_button_that_writes_their_emails(db: Session, owner: User) -> None:
    site = _read_site(db, owner, host="pirate.test", **_HACKED)

    result = _run(db, owner, "chercher_sites", {})
    questions = AssistantService()._next_questions(
        db, owner.id, ["Prépare les mails de ces sites", "Ouvrir sa fiche"], has_action=True
    )

    assert [(row.title, row.to) for row in result.rows] == [
        ("Entreprise pirate.test", f"/dashboard/site-care/sites/{site.id}")
    ]
    assert result.rest_label is None
    assert result.action is not None
    assert (result.action.label, result.action.to) == (
        "Écrire au plus récent",
        f"/dashboard/site-care/assistant/writing?sites={site.id}",
    )
    assert questions == ["Ouvrir sa fiche"]


def test_a_search_shows_three_lines_the_most_recent_first_and_counts_the_others(db: Session, owner: User) -> None:
    for day in range(1, 6):
        _read_site(db, owner, host=f"jour{day}.test", found_at=CHECK_DAY - timedelta(days=10 - day), **_HACKED)

    result = _run(db, owner, "chercher_sites", {"kind": "hack"})

    assert result.sentence == "5 sites piratés à contacter."
    assert [row.title for row in result.rows] == [
        "Entreprise jour5.test",
        "Entreprise jour4.test",
        "Entreprise jour3.test",
    ]
    assert result.rest_label == "et 2 autres"
    assert result.action is not None and result.action.label == "Écrire aux 5 plus récents"


def test_the_sites_of_the_week_leave_out_the_older_ones(db: Session, owner: User) -> None:
    _read_site(db, owner, host="ancien.test", found_at=CHECK_DAY - timedelta(days=9), **_OLD_PHP)
    recent = _read_site(db, owner, host="recent.test", found_at=CHECK_DAY - timedelta(days=2), **_OLD_PHP)
    _read_site(db, owner, host="pirate.test", **_HACKED, **_OLD_PHP)

    result = _run(db, owner, "chercher_sites", {"kind": "outdated", "periode": "semaine"})

    assert result.sentence == "1 site pas à jour trouvé depuis mercredi."
    assert [row.title for row in result.rows] == ["Entreprise recent.test"]
    assert result.action is not None and result.action.to.endswith(f"?sites={recent.id}")


def test_writing_to_hacked_sites_picks_the_most_recent_and_opens_their_emails(db: Session, owner: User) -> None:
    older = _read_site(db, owner, host="pirate1.test", found_at=CHECK_DAY - timedelta(days=3), **_HACKED)
    newer = _read_site(db, owner, host="pirate2.test", **_HACKED)
    _read_site(db, owner, host="vieux-php.test", **_OLD_PHP)

    result = _run(db, owner, "preparer_mails", {"kind": "hack"})

    assert result.sentence == "Voici les 2 sites piratés les plus récents."
    assert [row.title for row in result.rows] == ["Entreprise pirate2.test", "Entreprise pirate1.test"]
    assert result.action is not None
    assert (result.action.label, result.action.to) == (
        "Écrire les mails de ces 2 sites",
        f"/dashboard/site-care/assistant/writing?sites={newer.id},{older.id}",
    )
    assert result.email_review is not None and result.email_review.record_ids == [newer.id, older.id]


def test_writing_to_named_sites_keeps_those_an_email_can_leave_for(db: Session, owner: User) -> None:
    to_write = _read_site(db, owner, host="pirate.test", **_HACKED)
    written = _read_site(db, owner, host="ecrit.test", **_HACKED)
    written.written_at = CHECK_DAY
    db.commit()

    result = _run(db, owner, "preparer_mails", {"site_ids": [written.id, to_write.id]})
    refused = _run(db, owner, "preparer_mails", {"site_ids": [written.id]})

    assert result.sentence == "Voici le site à qui écrire."
    assert result.action is not None and result.action.label == "Écrire le mail de ce site"
    assert result.email_review is not None and result.email_review.record_ids == [to_write.id]
    assert refused.sentence == "Aucun de ces sites ne peut recevoir de premier mail pour l’instant."
    assert refused.action is None


def test_a_search_drops_the_arguments_it_does_not_know(db: Session, owner: User) -> None:
    _site(db, owner, host="mails.test", kinds=(IssueKind.MAIL,))

    result = _run(db, owner, "chercher_sites", {"kind": "ok", "text": "x" * 200, "tab": "nothing"})

    assert result.sentence == "1 site à contacter."


def test_a_name_the_tab_does_not_hold_is_looked_for_among_every_site(db: Session, owner: User) -> None:
    _site(db, owner, host="ecrit.test", kinds=(IssueKind.MAIL,), written_at=CHECK_DAY)

    result = _run(db, owner, "chercher_sites", {"text": "ecrit.test"})

    assert [card.domain for card in result.cards if isinstance(card, SiteListItem)] == ["ecrit.test"]
    assert result.sentence == "1 site en tout pour « ecrit.test »."
    assert result.rows[0].to.startswith("/dashboard/site-care/contacted/")
    assert result.action is None


def test_a_count_by_town_ranks_the_towns(db: Session, owner: User) -> None:
    _site(db, owner, host="a.test", kinds=(IssueKind.MAIL,), city="Rennes")
    _site(db, owner, host="b.test", kinds=(IssueKind.MAIL,), city="Rennes")
    _site(db, owner, host="c.test", kinds=(IssueKind.MAIL,), city="Vitré")

    result = _run(db, owner, "compter_sites", {"group_by": "ville"})

    assert result.chart is not None
    assert [(bar.label, bar.value) for bar in result.chart.bars] == [("Rennes", 2), ("Vitré", 1)]


def test_the_detail_of_a_site_links_to_its_sheet(db: Session, owner: User) -> None:
    site = _site(db, owner, host="mails.test", kinds=(IssueKind.MAIL,))

    result = _run(db, owner, "detail_site", {"text": "mails"})

    assert (result.facts["entreprise"], result.facts["site"]) == ("Entreprise mails.test", "mails.test")
    assert [row.to for row in result.rows] == [f"/dashboard/site-care/sites/{site.id}"]
    assert result.highlight is None


def test_the_clients_under_care_are_counted_with_what_they_bring(db: Session, owner: User) -> None:
    site = _site(db, owner, host="client.test", kinds=(IssueKind.MAIL,))
    db.add(SiteCarePlan(user_id=owner.id, site_id=site.id, monthly_price_cents=10000))
    db.commit()

    result = _run(db, owner, "clients_en_suivi", {})

    assert result.sentence == "1 client en suivi, 100 € par mois."


def test_the_watch_says_so_when_nothing_changed(db: Session, owner: User) -> None:
    assert _run(db, owner, "veille", {}).sentence == "Rien de nouveau dans la veille."


def test_the_assistant_is_off_with_the_module(client: TestClient, auth_headers: dict[str, str]) -> None:
    assert client.get(_API, headers=auth_headers).status_code == 404


@pytest.mark.usefixtures("site_care_module_switched_on")
class TestAnswers:
    def test_the_home_offers_to_write_to_ten_hacked_sites_while_ten_are_left(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        for number in range(11):
            _read_site(db, owner, host=f"pirate{number}.test", **_HACKED)

        home = client.get(_API, headers=auth_headers).json()

        assert [suggestion["label"] for suggestion in home["suggestions"]] == [
            "Écris à 10 sites piratés",
            "Les sites pas à jour de la semaine",
            "Qui a ouvert son mail ?",
            "Combien de sites par type de souci ?",
        ]

    @pytest.mark.parametrize(
        ("hacked_site_count", "writing_question"),
        [(3, "Écris aux 3 sites piratés"), (1, "Écris au site piraté")],
    )
    def test_the_home_offers_to_write_to_the_hacked_sites_left(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        hacked_site_count: int,
        writing_question: str,
    ) -> None:
        for number in range(hacked_site_count):
            _read_site(db, owner, host=f"pirate{number}.test", **_HACKED)

        home = client.get(_API, headers=auth_headers).json()

        assert home["suggestions"][0]["label"] == writing_question

    def test_the_home_offers_no_writing_once_every_hacked_site_is_written_to(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        _read_site(db, owner, host="vieux.test", **_OLD_PHP)

        home = client.get(_API, headers=auth_headers).json()

        assert [suggestion["label"] for suggestion in home["suggestions"]] == [
            "Les sites pas à jour de la semaine",
            "Qui a ouvert son mail ?",
            "Combien de sites par type de souci ?",
        ]

    def test_the_language_model_chains_the_tools_and_writes_the_answer(
        self,
        client: TestClient,
        auth_headers: dict[str, str],
        db: Session,
        owner: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _read_site(db, owner, host="pirate.test", city="Vitré", **_HACKED)
        _site(db, owner, host="mails.test", kinds=(IssueKind.MAIL,))
        received = _claude_saying(
            monkeypatch,
            [
                _tool_call("chercher_sites", {"text": "Vitré"}),
                _final_answer("Un seul site à Vitré, et il est piraté.", ["Ouvrir sa fiche"]),
            ],
        )

        answer = client.post(
            f"{_API}/questions",
            headers=auth_headers,
            json={
                "question": "Et à Vitré ?",
                "history": [{"question": "Les sites à contacter", "answer": "2 sites à contacter."}],
            },
        ).json()

        assert answer["text"] == "Un seul site à Vitré, et il est piraté."
        assert [card["domain"] for card in answer["cards"]] == ["pirate.test"]
        assert [row["title"] for row in answer["rows"]] == ["Entreprise pirate.test"]
        assert answer["action"]["label"] == "Écrire au plus récent"
        assert answer["next_questions"] == ["Ouvrir sa fiche"]
        assert received[0]["messages"][0]["content"] == "Les sites à contacter"

    def test_a_search_keeps_the_sites_of_its_kind(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        _site(db, owner, host="pirate.test", kinds=(IssueKind.HACK, IssueKind.MAIL))
        _site(db, owner, host="mails.test", kinds=(IssueKind.MAIL,))

        answer = client.post(
            f"{_API}/questions", headers=auth_headers, json={"question": "Les sites piratés à contacter"}
        ).json()

        assert [card["domain"] for card in answer["cards"]] == ["pirate.test"]
        assert answer["text"] == "1 site piraté à contacter."

    def test_a_count_draws_the_kinds_largest_first(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        _site(db, owner, host="pirate.test", kinds=(IssueKind.HACK, IssueKind.MAIL))
        _site(db, owner, host="mails.test", kinds=(IssueKind.MAIL,))

        answer = client.post(
            f"{_API}/questions", headers=auth_headers, json={"question": "Combien de sites par type de souci ?"}
        ).json()

        assert answer["chart"]["bars"] == [{"label": "E-mails", "value": 2}, {"label": "Site piraté", "value": 1}]
        assert answer["chart"]["title"] == "Sites à contacter par type de souci"
        assert answer["text"] == "2 sites à contacter. En tête : e-mails, sur 2 sites."

    def test_a_count_by_kind_leaves_out_the_sites_already_written_to(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        _read_site(db, owner, host="pirate.test", **_HACKED)
        _site(db, owner, host="ecrit.test", kinds=(IssueKind.HACK,), written_at=CHECK_DAY)

        answer = client.post(
            f"{_API}/questions", headers=auth_headers, json={"question": "Combien de sites par type de souci ?"}
        ).json()

        assert answer["chart"]["bars"] == [{"label": "Site piraté", "value": 1}]
        assert answer["next_questions"] == ["Écris au site piraté", "Les sites pas à jour de la semaine"]

    def test_a_count_offers_no_writing_once_every_hacked_site_is_written_to(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        _site(db, owner, host="ecrit.test", kinds=(IssueKind.HACK,), written_at=CHECK_DAY)

        answer = client.post(
            f"{_API}/questions", headers=auth_headers, json={"question": "Combien de sites par type de souci ?"}
        ).json()

        assert answer["next_questions"] == ["Les sites pas à jour de la semaine"]

    def test_the_replies_come_before_the_links_opened(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        opened = _site(
            db, owner, host="ouvert.test", kinds=(IssueKind.MAIL,), written_at=CHECK_DAY, page_opened_at=CHECK_DAY
        )
        replied = _site(db, owner, host="repondu.test", kinds=(IssueKind.MAIL,), written_at=CHECK_DAY)
        _first_email(db, owner, opened)
        _first_email(db, owner, replied, replied_at=CHECK_DAY)

        answer = client.post(
            f"{_API}/questions", headers=auth_headers, json={"question": "Qui a ouvert son mail ?"}
        ).json()

        assert answer["text"] == "1 prospect a répondu et 1 a ouvert le lien, sur 2 mails partis."
        assert [(row["title"], row["to"]) for row in answer["rows"]] == [
            ("Entreprise repondu.test", f"/dashboard/site-care/contacted/{replied.id}"),
            ("Entreprise ouvert.test", f"/dashboard/site-care/contacted/{opened.id}"),
        ]
        assert answer["rows"][0]["fact"].startswith("A répondu")
        assert answer["rows"][1]["fact"].startswith("A ouvert le lien")
        assert answer["highlight"] is None

    def test_the_links_opened_are_told_without_a_reply(
        self, client: TestClient, auth_headers: dict[str, str], db: Session, owner: User
    ) -> None:
        opened = _site(
            db, owner, host="ouvert.test", kinds=(IssueKind.MAIL,), written_at=CHECK_DAY, page_opened_at=CHECK_DAY
        )
        unopened = _site(db, owner, host="silence.test", kinds=(IssueKind.MAIL,), written_at=CHECK_DAY)
        _first_email(db, owner, opened)
        _first_email(db, owner, unopened)

        answer = client.post(
            f"{_API}/questions", headers=auth_headers, json={"question": "Qui a ouvert son mail ?"}
        ).json()

        assert answer["text"] == "1 prospect a ouvert le lien, sur 2 mails partis. Aucune réponse pour l’instant."
        assert [row["title"] for row in answer["rows"]] == ["Entreprise ouvert.test"]

    def test_the_replies_say_so_when_nothing_was_written(
        self, client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        answer = client.post(f"{_API}/questions", headers=auth_headers, json={"question": "Qui m’a répondu ?"}).json()

        assert answer["text"] == "Vous n’avez encore écrit à aucun site."
