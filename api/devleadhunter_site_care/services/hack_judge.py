"""
Asks the core's language model whether an unsure sign of a hack shows something foreign to the business.

The rules recognise what hacks usually plant. But a page served to Google alone can be an honest page in another
language, a pharmacy writes about medicine, and a hotel links to the town's casino: telling them apart takes a
reader. Without an answer the sign stays unsure, and an unsure sign is never told to the owner.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

from services.llm_service import llm_service

from devleadhunter_site_care.services.site_reader import HackSign

logger = logging.getLogger(__name__)


class HackJudge:
    """Tells whether what an unsure sign found belongs to the business or was planted on its site."""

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
        if not llm_service.is_configured or not sign.compared_with:
            return None
        if self._question_count >= self._QUESTIONS_PER_PROCESS:
            return None
        self._question_count += 1
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._RULES},
            {
                "role": "user",
                "content": f"Home page of the business: {sign.compared_with}\nFound on the same site: "
                + " | ".join(sign.details),
            },
        ]
        try:
            answer: dict[str, Any] | None = await llm_service.complete_json(
                messages, max_tokens=40, temperature=0.0, timeout=self._SECONDS_TO_ANSWER
            )
        except Exception as error:
            logger.warning("[SiteCare] the judge of hack signs failed: %s", error)
            return None
        verdict: object = (answer or {}).get(self._ANSWER_KEY)
        return verdict if isinstance(verdict, bool) else None


hack_judge = HackJudge()
