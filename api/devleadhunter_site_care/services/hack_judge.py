"""
Asks the core's language model whether an unsure sign of a hack shows something foreign to the business.

The rules recognise what hacks usually plant. But a page served to Google alone can be an honest page in another
language, a pharmacy writes about medicine, and a hotel links to the town's casino: telling them apart takes a
reader. Without an answer the sign stays unsure, and an unsure sign is never told to the owner.

A domain someone else took over shows planted content too, on a site of articles that no longer presents the
business: telling it from a hacked site takes a reader as well.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, ClassVar

from services.decision_maker.normalize import fold
from services.llm_service import llm_service
from services.prospect_search.trade_catalog import TradeCatalog

from devleadhunter_site_care.services.site_reader import HackSign

logger = logging.getLogger(__name__)

_WORD_SEPARATORS: re.Pattern[str] = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class ExpectedBusiness:
    """
    The business a site is listed for, as its home page should present it.

    Attributes:
        name: Its name.
        trade: Its trade, in words; empty when unknown.
        city: Its town, None when unknown.
    """

    name: str
    trade: str
    city: str | None

    @classmethod
    def of(cls, name: str, trade: str | None, city: str | None) -> ExpectedBusiness:
        """
        The business a site is listed for.

        Args:
            name: Its name.
            trade: Its trade as a site stores it: the core's key, else its French name.
            city: Its town, None when unknown.

        Returns:
            The business, its trade in words.
        """
        return cls(name=name, trade=TradeCatalog.resolve(trade).label if trade else "", city=city)

    def is_town_named_in(self, text: str) -> bool:
        """
        Whether a page names the business's town, whatever its case, accents and separators (« 35500 VITRE » for
        « Vitré », « Saint Malo » for « Saint-Malo »).

        Args:
            text: The words a page shows.

        Returns:
            True when the town's words follow one another in the page, False when the town is unknown.
        """
        town_words: str = _WORD_SEPARATORS.sub(" ", fold(self.city or "")).strip()
        return bool(town_words) and f" {town_words} " in f" {_WORD_SEPARATORS.sub(' ', fold(text))} "

    @property
    def line(self) -> str:
        """« Jardins Guillot, Paysagiste, Vitré »: the business in a line."""
        return ", ".join(part for part in (self.name, self.trade, self.city) if part)


class HackJudge:
    """Tells whether what an unsure sign found was planted, and whether a hacked site still shows its business."""

    _RULES: ClassVar[str] = (
        "You compare two things found on the website of a small French business. The first is its home page as a "
        "visitor sees it. The second was also found on that site: hidden in its page, published among its posts, "
        "or served to Google's robot only. Say whether the business could have put the second there itself. "
        'Answer with one JSON object: {"foreign": true} when the second clearly sells or promotes something that '
        "has nothing to do with the business (online gambling, an online shop of unrelated products, medicine "
        "sold without a prescription, adult content, essays for sale, a page aimed at another country). Answer "
        '{"foreign": false} when the business could have written it or linked to it: the same page in another '
        "language, a booking or ordering page, a partner or a place of its town (a casino, a supermarket), an "
        "article about its own trade (a pharmacy about a medicine), a news item, a short technical or error "
        'page. When you cannot tell, answer {"foreign": false}.'
    )
    _ANSWER_KEY: ClassVar[str] = "foreign"
    _ARTICLES_RULES: ClassVar[str] = (
        "You are given the business a website is listed for (its name, trade and town) and the website's home "
        "page. Say whether the page is only a site of articles. Answer with one JSON object. Answer "
        '{"articles": true} when the page is a magazine, a blog, a news site or a site of guides and advice, and '
        "never presents a business with its own offer: no shop, products, services, prices, booking, address or "
        "opening hours, under the listed name or any other. Articles about the business's own trade do not make "
        'it the business\'s site. Answer {"articles": false} when the page presents a business with its own '
        "offer, under any name or brand, even if it also publishes articles, and when the page is short, "
        'technical, under maintenance or empty. When you cannot tell, answer {"articles": false}.'
    )
    _ARTICLES_ANSWER_KEY: ClassVar[str] = "articles"
    _HOME_PAGE_LENGTH_READ: ClassVar[int] = 1000
    _SECONDS_TO_ANSWER: ClassVar[float] = 20.0
    _QUESTIONS_PER_PROCESS: ClassVar[int] = 300

    def __init__(self) -> None:
        self._question_count: int = 0

    async def is_foreign_to_the_business(self, sign: HackSign) -> bool | None:
        """
        Whether what an unsure sign found has nothing to do with the business.

        Args:
            sign: The sign, with what was found and the business's own page next to it.

        Returns:
            True when it was planted, False when it could be the business's, None when the model is off, failed,
            answered anything else, or was already asked as many questions as one process may ask (the model's
            daily quota is shared with the rest of the application).
        """
        if not sign.compared_with:
            return None
        return await self._verdict(
            self._RULES,
            f"Home page of the business: {sign.compared_with}\nFound on the same site: " + " | ".join(sign.details),
            self._ANSWER_KEY,
        )

    async def is_a_site_of_articles(self, title: str, text: str, business: ExpectedBusiness) -> bool | None:
        """
        Whether a hacked site's home page is only a site of articles that presents no business: its domain was then
        most likely taken over by someone who publishes there.

        Args:
            title: The home page's title.
            text: The words it shows.
            business: The business the site is listed for.

        Returns:
            True when the page is only articles, False when it presents a business, None when the model gave no
            answer (see :meth:`is_foreign_to_the_business`).
        """
        return await self._verdict(
            self._ARTICLES_RULES,
            f"Listed business: {business.line}\nHome page: {title} | {text[: self._HOME_PAGE_LENGTH_READ]}",
            self._ARTICLES_ANSWER_KEY,
        )

    async def _verdict(self, rules: str, question: str, answer_key: str) -> bool | None:
        """The model's true or false under the answer key, None when it gave none or may not be asked."""
        if not llm_service.is_configured or self._question_count >= self._QUESTIONS_PER_PROCESS:
            return None
        self._question_count += 1
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": rules},
            {"role": "user", "content": question},
        ]
        try:
            answer: dict[str, Any] | None = await llm_service.complete_json(
                messages, max_tokens=40, temperature=0.0, timeout=self._SECONDS_TO_ANSWER
            )
        except Exception as error:
            logger.warning("[SiteCare] the judge of hack signs failed: %s", error)
            return None
        verdict: object = (answer or {}).get(answer_key)
        return verdict if isinstance(verdict, bool) else None


hack_judge = HackJudge()
