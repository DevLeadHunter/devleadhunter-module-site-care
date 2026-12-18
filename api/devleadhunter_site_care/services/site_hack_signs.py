"""
Reads the signs that someone else writes on a site, beyond the casino links hidden in its home page.

A hacked site looks untouched to its owner: what was planted is hidden in the page, or shown only to Google. So the
home page is read again as Google's robot and as a phone coming from Google, a page that does not exist is asked for
as the robot, and two public files are opened: ``robots.txt`` and, on a WordPress site, its feed. Public pages only,
nothing is submitted.

A sign is sure when what was planted is recognised beyond doubt (gambling, counterfeits or a shop written for
another country), or when the site answers the robot with a page its visitors cannot open. Anything an honest
business could write stays unsure: a difference between two readers, words in French, the name of a medicine, a
burst of posts. An unsure sign is put to a judge, and never told to the owner without its answer.

A home page that shows something planted but neither a phone number nor the business's town is put to the judge
too: when it is only a site of articles, the domain was most likely taken over, and no hack is told.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from typing import ClassVar
from urllib.parse import urljoin

from devleadhunter_site_care.catalog import HackSignKind
from devleadhunter_site_care.services.hack_judge import ExpectedBusiness, HackJudge, hack_judge
from devleadhunter_site_care.services.site_reader import (
    HackSign,
    HiddenBlock,
    HomePageFacts,
    OutsideLink,
    ServedPage,
    SiteAddress,
    SiteReader,
    SiteReading,
)

logger = logging.getLogger(__name__)


class PlantedWords:
    """Recognises what a hack plants on a site: gambling, medicine, counterfeits, adult sites, bought essays."""

    _MEDICINE: ClassVar[re.Pattern[str]] = re.compile(
        r"\b(?:viagra|cialis|levitra|kamagra|tramadol|xanax|sildenafil|tadalafil)\b", re.IGNORECASE
    )
    _SOLD_BY_A_HACK: ClassVar[tuple[re.Pattern[str], ...]] = tuple(
        re.compile(pattern, re.IGNORECASE)
        for pattern in (
            r"\bcasinos?\s+(?:bonus|login|slots?|app|games?|ohne|uden|utan|zonder|not\s+on)\b",
            r"\b(?:new|best|top|no\s+kyc|crypto|live)\s+(?:online\s+)?casinos?\b",
            r"\bonline\s+(?:casinos?|slots?|slot\s+machines?|poker|betting|gambling)\b",
            r"\b(?:slot\s+machines?|sportsbook|paito)\b",
            r"\b(?:bahis|deneme\s+bonusu|slot\s+gacor|togel|judi\s+online|situs\s+(?:slot|judi)|bandar\s+slot)\b|güncel\s+giriş",
            r"\b(?:pin\s?up\s+(?:casino|bet)|1win|mostbet|lambabet|8xbet|bet88|betboo|king\s?billy|playamo"
            r"|7bit\s+casino|vegasnow|spinsy|cresus\s+casino|pinco\s+casino|nine\s+casino|melbet|1xbet|22bet"
            r"|betwinner|parimatch|vavada|william\s+hill\s+(?:app|casino|bet\w*|bonus\w*))\b",
            r"казино|пинко|ставки\s+на\s+спорт|카지노|토토\s?사이트|먹튀|カジノ|赌场|博彩|娱乐城|คาสิโน|สล็อต|แทงบอล",
            r"\breplica\s+(?:watch\w*|rolex|bags?|handbags?|shoes|jimmy|herm[eè]s|gucci|c[eé]line|armani)\b",
            r"\b(?:rolex|herm[eè]s|gucci|c[eé]line|armani|jimmy\s+choo)\s+replica\b|\bfake\s+(?:rolex|watches)\b",
            r"\bescorts?\s+(?:girls?|forum|agency|services?)\b|\bescortforum|\b(?:porno?|hentai|bokep)\b",
            r"\bsex\s+(?:cams?|videos?|chat|dolls?)\b",
            r"\bessay\s*writ\w+|\bwrite\s*my\s*(?:essays?|papers?)|\bpaper\s*writing\s*service",
            r"\bbitcoin\s+mixer\b|биткоин\s+миксер|\bpayday\s+loans?\b",
        )
    )
    _WORTH_A_LOOK_IN_A_HIDDEN_LINK: ClassVar[re.Pattern[str]] = re.compile(
        r"casino|\bpoker\b|\bbetting\b|\bbets?\b|\bbahis\b|\btogel\b|\bgambling\b|\breplica\b|\bescorts?\b"
        r"|\bporno?\b|\bessays?\b|\bpayday\b",
        re.IGNORECASE,
    )
    _SHOP_FOR_ANOTHER_COUNTRY: ClassVar[re.Pattern[str]] = re.compile(
        r"free\s+shipping|\b\d{1,2}\s?%\s+off\b|limited[- ]time\s+offers?|add\s+to\s+cart|\$\s?\d+\.\d\d\b"
        r"|\bwholesale\b",
        re.IGNORECASE,
    )
    _GAMBLING_BUSINESS: ClassVar[re.Pattern[str]] = re.compile(r"casino|poker|\bpmu\b|paris\s+sportifs", re.IGNORECASE)
    _CASINO_SUPERMARKET_DOMAINS: ClassVar[frozenset[str]] = frozenset(
        {
            "casino.fr",
            "casinodrive.fr",
            "casinomax.fr",
            "casinoproximites.fr",
            "geantcasino.fr",
            "groupe-casino.fr",
            "mescoursescasino.fr",
            "petitcasino.fr",
            "supercasino.fr",
        }
    )

    @classmethod
    def sells_what_a_hack_plants(cls, text: str) -> bool:
        """
        Whether a text sells what hacks plant on other people's sites.

        Args:
            text: Words as a reader sees them (HTML entities decoded).

        Returns:
            True for gambling, medicine, counterfeits, adult sites, bought essays; an honest business may still
            have written it (:meth:`is_planted_beyond_doubt`).
        """
        spaced: str = re.sub(r"[-_]+", " ", text)
        return (
            HomePageFacts.is_gambling_text(text)
            or cls._MEDICINE.search(spaced) is not None
            or any(pattern.search(spaced) for pattern in cls._SOLD_BY_A_HACK)
        )

    @classmethod
    def is_planted_beyond_doubt(cls, text: str) -> bool:
        """
        Whether a text sells what hacks plant, in words no honest French business would have written.

        Args:
            text: Words as a reader sees them (HTML entities decoded).

        Returns:
            True for gambling, counterfeits, adult sites or bought essays told in another language than French.
            False for a French sentence and for the mere name of a medicine: a pharmacy writes about tramadol, an
            association about the dangers of online casinos.
        """
        spaced: str = re.sub(r"[-_]+", " ", text)
        sells_more_than_medicine: bool = HomePageFacts.is_gambling_text(text) or any(
            pattern.search(spaced) for pattern in cls._SOLD_BY_A_HACK
        )
        return sells_more_than_medicine and not HomePageFacts.holds_french_small_words(text)

    @classmethod
    def may_mark_a_hidden_link(cls, link: OutsideLink) -> bool:
        """
        Whether a link that a page hides is worth a judge's look.

        Args:
            link: A link to another domain, sitting in a hidden block.

        Returns:
            True when its address or its words name gambling, counterfeits and the like, even in passing (a hidden
            list of partners may link to the town's casino). False for the supermarkets named « Casino », whose
            own sites are known.
        """
        if SiteAddress.mail_domain_of(link.host) in cls._CASINO_SUPERMARKET_DOMAINS:
            return False
        searched: str = f"{link.href} {link.words}"
        return cls.sells_what_a_hack_plants(searched) or cls._WORTH_A_LOOK_IN_A_HIDDEN_LINK.search(searched) is not None

    @classmethod
    def is_a_planted_word(cls, word: str) -> bool:
        """
        Whether a single word names what a hack plants.

        Args:
            word: One word of a hidden text.

        Returns:
            True for « casino », « viagra », « replica » and the like.
        """
        return cls._WORTH_A_LOOK_IN_A_HIDDEN_LINK.fullmatch(word) is not None or cls.sells_what_a_hack_plants(word)

    @classmethod
    def is_a_shop_for_another_country(cls, text: str) -> bool:
        """
        Whether a text is an online shop written for buyers of another country.

        Args:
            text: The words of a page.

        Returns:
            True for prices in dollars, free shipping, discounts in English.
        """
        return cls._SHOP_FOR_ANOTHER_COUNTRY.search(text) is not None

    @classmethod
    def is_a_gambling_business(cls, text: str) -> bool:
        """
        Whether a business honestly deals in gambling, whose pages then prove nothing.

        Args:
            text: The site's host and the title of its home page.

        Returns:
            True for a casino, a poker room, a betting shop.
        """
        return cls._GAMBLING_BUSINESS.search(text) is not None


@dataclass(frozen=True)
class ShownPage:
    """
    What one reader of a site was shown.

    Attributes:
        status_code: The page's HTTP status.
        url: The address it was finally served from.
        title: Its title.
        text: The words it shows, the first twenty thousand characters.
        html: Its HTML.
    """

    status_code: int
    url: str
    title: str
    text: str
    html: str

    _WORD: ClassVar[re.Pattern[str]] = re.compile(r"[^\W\d_]{4,}")
    _TEXT_LONGEST: ClassVar[int] = 20_000
    _SUBSTANTIAL_TEXT_LENGTH: ClassVar[int] = 600
    _SHARE_OF_COMMON_WORDS_OF_ONE_PAGE: ClassVar[float] = 0.3
    _REFUSAL_WORDS: ClassVar[tuple[str, ...]] = (
        "request rejected",
        "challenge validation",
        "access denied",
        "accès refusé",
        "just a moment",
        "attention required",
        "captcha",
        "are you a robot",
        "verification",
        "forbidden",
        "pardon our interruption",
    )
    _VISITOR_REFUSAL_WORDS: ClassVar[tuple[str, ...]] = ("has been blocked", "requires javascript")
    _LONGEST_REFUSAL_TEXT: ClassVar[int] = 2500
    _TEXT_READ_FOR_A_REFUSAL: ClassVar[int] = 1500
    _OPENING_LENGTH: ClassVar[int] = 400

    @classmethod
    def of(cls, page: ServedPage) -> ShownPage:
        """
        What a served page shows.

        Args:
            page: The page as the site served it.

        Returns:
            Its title and words, HTML entities decoded.
        """
        return cls(
            status_code=page.status_code,
            url=page.url,
            title=unescape(HomePageFacts.title_of(page.html))[:200],
            text=unescape(HomePageFacts.visible_text(page.html))[: cls._TEXT_LONGEST],
            html=page.html,
        )

    @property
    def domain(self) -> str:
        """The domain the page was served from."""
        return SiteAddress.mail_domain_of(SiteAddress.host_of(self.url))

    @property
    def is_substantial(self) -> bool:
        """Whether the page shows enough words to be compared with another."""
        return len(self.text) >= self._SUBSTANTIAL_TEXT_LENGTH

    @property
    def is_a_refusal(self) -> bool:
        """Whether the site refused this reader: an error status, or the short page of a firewall."""
        return self._is_refused_with(self._REFUSAL_WORDS, self._TEXT_READ_FOR_A_REFUSAL)

    @property
    def refuses_a_visitor(self) -> bool:
        """
        Whether the site refused a visitor: an error status, or a short page that opens on a firewall's words.

        Only its opening is read: a site's own short page names a captcha at its foot. « Has been blocked » and
        « requires javascript » count for a visitor only: a scam also tells the phone it is sent to that it « has
        been blocked ».
        """
        return self._is_refused_with((*self._REFUSAL_WORDS, *self._VISITOR_REFUSAL_WORDS), self._OPENING_LENGTH)

    def _is_refused_with(self, refusal_words: tuple[str, ...], read_length: int) -> bool:
        """Whether the page is an error, or a short one whose title or first characters hold a refusal's words."""
        if self.status_code >= 400:
            return True
        shown: str = f"{self.title} {self.text[:read_length]}".lower()
        return len(self.text) < self._LONGEST_REFUSAL_TEXT and any(words in shown for words in refusal_words)

    @property
    def excerpt(self) -> str:
        """The page in a line: its title, else its first words."""
        return self.title or re.sub(r"\s+", " ", self.text).strip()[:120]

    def is_the_same_page_as(self, other: ShownPage) -> bool:
        """
        Whether two readers were shown the same page.

        Args:
            other: What another reader was shown.

        Returns:
            True when the titles share half of their words, or the pages a third of theirs.
        """
        return self.has_the_title_of(other) or self._share_of_common_words(other) >= (
            self._SHARE_OF_COMMON_WORDS_OF_ONE_PAGE
        )

    def has_the_title_of(self, other: ShownPage) -> bool:
        """
        Whether two pages carry the same title, a suffix or a counter apart.

        Args:
            other: Another page.

        Returns:
            True when the titles share at least half of their words; False when either has none.
        """
        own_words: set[str] = set(re.findall(r"\w+", self.title.lower()))
        other_words: set[str] = set(re.findall(r"\w+", other.title.lower()))
        if not own_words or not other_words:
            return False
        return len(own_words & other_words) * 2 >= max(len(own_words), len(other_words))

    def _share_of_common_words(self, other: ShownPage) -> float:
        """The share of the shorter page's words that the other page shows too."""
        own_words: set[str] = set(self._WORD.findall(self.text.lower()))
        other_words: set[str] = set(self._WORD.findall(other.text.lower()))
        if not own_words or not other_words:
            return 0.0
        return len(own_words & other_words) / min(len(own_words), len(other_words))


@dataclass(frozen=True)
class HiddenContent:
    """
    What the hidden blocks of a home page hold that a hack may have planted.

    Attributes:
        blocks: The hidden blocks that hold any of it, in the page's order.
        links_planted_beyond_doubt: Their links that no honest business hides.
        links_worth_a_look: Their other links whose address or words name what hacks plant.
        texts: The words of the blocks that sell what hacks plant, a line per block.
    """

    blocks: list[HiddenBlock]
    links_planted_beyond_doubt: list[OutsideLink]
    links_worth_a_look: list[OutsideLink]
    texts: list[str]


@dataclass(frozen=True)
class FeedPost:
    """
    One post of a site's feed.

    Attributes:
        title: Its title.
        address: Its address on the site.
        published_at: When it was published (UTC), None when the feed does not say.
    """

    title: str
    address: str
    published_at: datetime | None

    @property
    def title_and_address(self) -> str:
        """The post as it is told: its title, then its address."""
        return f"« {self.title[:110]} » → {self.address}"


class HackSignFacts:
    """Reads each sign of a hack out of what the site's readers were shown."""

    _DETAILS_KEPT: ClassVar[int] = 5
    _TAGS_THAT_HIDE_NO_TEXT: ClassVar[frozenset[str]] = frozenset(
        {"svg", "path", "g", "template", "select", "option", "noscript", "iframe", "script", "style"}
    )
    _SCRIPT: ClassVar[re.Pattern[str]] = re.compile(r"<script\b[^>]*>.*?</script\s*>", re.IGNORECASE | re.DOTALL)
    _MINING_SCRIPT: ClassVar[re.Pattern[str]] = re.compile(
        r"EverythingIsLife\(|coinhive\.min\.js|CoinHive\.Anonymous|cryptonight|trustisimportant\.fun"
        r"|/karma/karma\.js|webminepool\.com|crypto-?loot\.com|coinimp\.com|minero\.cc",
        re.IGNORECASE,
    )
    _HACKER_SIGNATURE: ClassVar[re.Pattern[str]] = re.compile(
        r"\b(?:[Hh]acked|[Dd]efaced|[Hh][4a]ck[3e]d|[Pp]wn[e3]d)\s+[Bb]y\s+([A-Z0-9][\w.\-]{1,30})"
    )
    _SPAM_SITEMAP: ClassVar[re.Pattern[str]] = re.compile(
        r"(?im)^[ \t]*sitemap[ \t]*:[ \t]*(\S*(?:\?sitemap(?:index)?\d*\.xml|sitemap-hot-\d+\.xml)\S*)"
    )
    _SPAM_SITEMAPS_THAT_PROVE_A_HACK: ClassVar[int] = 3
    _FEED_ITEM: ClassVar[re.Pattern[str]] = re.compile(r"<item\b.*?</item>", re.IGNORECASE | re.DOTALL)
    _FEED_TITLE: ClassVar[re.Pattern[str]] = re.compile(r"<title>(.*?)</title>", re.IGNORECASE | re.DOTALL)
    _FEED_LINK: ClassVar[re.Pattern[str]] = re.compile(r"<link>(.*?)</link>", re.IGNORECASE | re.DOTALL)
    _FEED_DATE: ClassVar[re.Pattern[str]] = re.compile(r"<pubDate>(.*?)</pubDate>", re.IGNORECASE | re.DOTALL)
    _FEED_ITEMS_READ: ClassVar[int] = 30
    _POSTS_IN_A_BURST: ClassVar[int] = 8
    _BURST_SPAN: ClassVar[timedelta] = timedelta(weeks=1)
    _BURST_STAYS_WORTH_A_LOOK: ClassVar[timedelta] = timedelta(days=90)
    _REFRESH_TO_ANOTHER_ADDRESS: ClassVar[re.Pattern[str]] = re.compile(
        r"<meta[^>]+http-equiv=[\"']refresh[\"'][^>]+url=(?P<url>https?://[^\"'>\s]+)", re.IGNORECASE
    )
    _SHARE_OF_ANOTHER_ALPHABET_THAT_PROVES_A_HACK: ClassVar[float] = 0.3
    _SHARE_OF_ANOTHER_ALPHABET_OF_A_FRENCH_PAGE: ClassVar[float] = 0.05

    @classmethod
    def hidden_content(cls, html: str, host: str) -> HiddenContent:
        """
        What the hidden blocks of a page hold that a hack may have planted.

        Args:
            html: The page's HTML.
            host: The site's own host, whose links never count.

        Returns:
            The blocks, their links (planted beyond doubt, or worth a look) and their texts.
        """
        own_name: str = SiteAddress.mail_domain_of(host).split(".")[0]
        outside_links: list[OutsideLink] = HomePageFacts.outside_links(html, host)
        blocks: list[HiddenBlock] = []
        links_planted_beyond_doubt: list[OutsideLink] = []
        links_worth_a_look: list[OutsideLink] = []
        texts: list[str] = []
        for block in HomePageFacts.hidden_blocks(html):
            hidden_links: list[OutsideLink] = [
                link for link in outside_links if block.start <= link.position < block.content_end
            ]
            planted: list[OutsideLink] = [
                link
                for link in hidden_links
                if block.is_hidden_by_a_coded_script
                or PlantedWords.is_planted_beyond_doubt(f"{link.href} {link.words}")
            ]
            worth_a_look: list[OutsideLink] = [
                link for link in hidden_links if link not in planted and cls._is_worth_a_look(link, own_name)
            ]
            text: str | None = cls._planted_text_of(block, html)
            if planted or worth_a_look or text is not None:
                blocks.append(block)
                links_planted_beyond_doubt += planted
                links_worth_a_look += worth_a_look
                texts += [text] if text is not None else []
        return HiddenContent(
            blocks=blocks,
            links_planted_beyond_doubt=links_planted_beyond_doubt,
            links_worth_a_look=links_worth_a_look,
            texts=texts,
        )

    @classmethod
    def hidden_sign(cls, home_page: ShownPage, host: str) -> HackSign | None:
        """
        The sign of links or of a text that the home page hides from the visitor.

        Args:
            home_page: The home page as a visitor is served it.
            host: The site's own host.

        Returns:
            The hidden links with their words and where they lead, sure when no honest business hides such
            links; else the links or the text worth a judge's look, unsure. None when the page hides nothing
            planted.
        """
        hidden: HiddenContent = cls.hidden_content(home_page.html, host)
        told_links: list[OutsideLink] = hidden.links_planted_beyond_doubt or hidden.links_worth_a_look
        if not told_links and not hidden.texts:
            return None
        search_word: str | None = cls._word_only_the_hidden_text_holds(hidden.blocks, home_page.html)
        is_sure: bool = bool(hidden.links_planted_beyond_doubt)
        if told_links:
            details: list[str] = []
            for link in told_links:
                detail: str = f"« {link.words} » → {link.address}" if link.words else link.address
                if detail not in details:
                    details.append(detail)
            return HackSign(
                kind=HackSignKind.HIDDEN_LINKS.value,
                details=details[: cls._DETAILS_KEPT],
                is_sure=is_sure,
                search_word=search_word,
                compared_with=None if is_sure else home_page.excerpt,
            )
        return HackSign(
            kind=HackSignKind.HIDDEN_TEXT.value,
            details=[f"« {hidden.texts[0]} »"],
            is_sure=False,
            search_word=search_word,
            compared_with=home_page.excerpt,
        )

    @classmethod
    def mining_sign(cls, html: str) -> HackSign | None:
        """
        The sign of a script that makes the visitor's computer mine cryptocurrency.

        Args:
            html: The home page's HTML.

        Returns:
            The sign with the script's host when it is loaded from one, None when no script of the page mines (a
            page that only writes about such scripts runs none).
        """
        scripts: list[str] = cls._SCRIPT.findall(html)
        if not any(cls._MINING_SCRIPT.search(script) for script in scripts):
            return None
        mining_hosts: list[str] = [
            SiteAddress.host_of(source)
            for script in scripts
            for source in re.findall(r"<script[^>]+src=[\"'](https?://[^\"']+)", script, flags=re.IGNORECASE)
            if cls._MINING_SCRIPT.search(source)
        ]
        return HackSign(kind=HackSignKind.MINING_SCRIPT.value, details=mining_hosts[:1])

    @classmethod
    def signature_sign(cls, home_page: ShownPage) -> HackSign | None:
        """
        The sign of a page its hacker signed.

        Args:
            home_page: The home page as a visitor sees it.

        Returns:
            The signature (« Hacked by … »): sure in the page's title, unsure in its text, where a news item may
            tell of someone else's hack. None when the page carries none.
        """
        in_title: re.Match[str] | None = cls._HACKER_SIGNATURE.search(home_page.title)
        signature: re.Match[str] | None = in_title or cls._HACKER_SIGNATURE.search(home_page.text)
        if signature is None:
            return None
        return HackSign(
            kind=HackSignKind.SIGNED_BY_HACKER.value,
            details=[f"« {signature.group(0)} »"],
            is_sure=in_title is not None,
            search_word=signature.group(0),
            compared_with=None if in_title is not None else home_page.excerpt,
        )

    @classmethod
    def other_page_sign(cls, home_page: ShownPage, shown_to_google: ShownPage) -> HackSign | None:
        """
        The sign of a home page that is another page for Google's robot.

        Args:
            home_page: The home page as a visitor sees it.
            shown_to_google: The same address as Google's robot is served it.

        Returns:
            The sign with the robot's page in a line; unsure while nothing planted is recognised on it. None when
            both readers see the same page, when the robot is refused, or when the visitor was not shown the site
            (a page drawn by a script, a firewall's refusal): nothing then tells an unrecognised page from it.
        """
        if shown_to_google.is_a_refusal or not shown_to_google.is_substantial:
            return None
        if home_page.has_the_title_of(shown_to_google):
            return None
        if home_page.is_substantial and home_page.is_the_same_page_as(shown_to_google):
            return None
        is_planted: bool = cls._is_planted(shown_to_google, home_page, counts_a_shop=True)
        if not is_planted and (not home_page.is_substantial or home_page.refuses_a_visitor):
            return None
        return HackSign(
            kind=HackSignKind.OTHER_PAGE_FOR_GOOGLE.value,
            details=[shown_to_google.excerpt],
            is_sure=is_planted,
            compared_with=home_page.excerpt,
        )

    @classmethod
    def ghost_page_sign(
        cls, home_page: ShownPage, shown_to_google: ShownPage, shown_to_visitor: ShownPage | None
    ) -> HackSign | None:
        """
        The sign of a page the site serves at an address that does not exist, and that its owner never made.

        Args:
            home_page: The home page as a visitor sees it.
            shown_to_google: What the robot is served at an address no site has.
            shown_to_visitor: What a visitor is served at that same address, None when the site did not answer.

        Returns:
            The sign with the robot's page in a line, None when the robot is refused, told the page is missing, or
            served the site's own page. Sure when the visitor is told the page is missing while the robot is
            served one, or when what hacks plant is recognised on it (a shop's own page for a missing address
            says « add to cart » too: that alone proves nothing when the visitor is served the same). Where a
            firewall refuses the visitor that page, the robot may be served the site's own: only what hacks plant
            is a sign there.
        """
        if shown_to_visitor is None or shown_to_google.status_code != 200:
            return None
        if shown_to_google.is_a_refusal or not shown_to_google.is_substantial:
            return None
        if shown_to_google.has_the_title_of(home_page):
            return None
        is_missing_for_the_visitor: bool = shown_to_visitor.status_code in (404, 410)
        is_the_same_for_the_visitor: bool = not is_missing_for_the_visitor and (
            shown_to_google.has_the_title_of(shown_to_visitor) or shown_to_google.is_the_same_page_as(shown_to_visitor)
        )
        is_planted: bool = cls._is_planted(shown_to_google, home_page, counts_a_shop=not is_the_same_for_the_visitor)
        is_refused_to_the_visitor: bool = not is_missing_for_the_visitor and shown_to_visitor.refuses_a_visitor
        if (is_the_same_for_the_visitor or is_refused_to_the_visitor) and not is_planted:
            return None
        return HackSign(
            kind=HackSignKind.GHOST_PAGE_FOR_GOOGLE.value,
            details=[shown_to_google.excerpt],
            is_sure=is_missing_for_the_visitor or is_planted,
            compared_with=home_page.excerpt,
        )

    @classmethod
    def sent_elsewhere_sign(cls, home_page: ShownPage, shown_from_google: ShownPage, own_host: str) -> HackSign | None:
        """
        The sign of a visitor who comes from Google on a phone and lands on another site.

        Args:
            home_page: The home page as a visitor on a computer sees it.
            shown_from_google: What a phone coming from Google is finally shown.
            own_host: The site's own host.

        Returns:
            The sign with the other site's host and page in a line; unsure while nothing planted is recognised
            there (a booking or ordering service would explain it). None when the phone stays on the site.
        """
        own_domain: str = SiteAddress.mail_domain_of(own_host)
        landing_domain: str = shown_from_google.domain
        if landing_domain in (own_domain, home_page.domain) or shown_from_google.is_a_refusal:
            return None
        if landing_domain.split(".")[0] == own_domain.split(".")[0]:
            return None
        return HackSign(
            kind=HackSignKind.SENT_ELSEWHERE_FROM_GOOGLE.value,
            details=[landing_domain, shown_from_google.excerpt],
            is_sure=cls._is_planted(shown_from_google, home_page, counts_a_shop=True),
            compared_with=home_page.excerpt,
        )

    @classmethod
    def address_a_page_sends_to(cls, page: ShownPage) -> str | None:
        """
        The address a nearly empty page sends its reader to at once.

        Args:
            page: A page as one reader was shown it.

        Returns:
            The address of its ``refresh`` tag, None for a page with words of its own or without such a tag.
        """
        if page.is_substantial:
            return None
        refresh: re.Match[str] | None = cls._REFRESH_TO_ANOTHER_ADDRESS.search(page.html)
        return unescape(refresh.group("url")) if refresh is not None else None

    @classmethod
    def spam_sitemaps_sign(cls, robots_file: str) -> HackSign | None:
        """
        The sign of site maps that a hack announces to Google in ``robots.txt``.

        Args:
            robots_file: The file's text.

        Returns:
            The sign with the first of those lines and their count, None when the file announces fewer than three
            (« ?sitemap657.xml » is the mark of the « Japanese keyword » hack).
        """
        spam_sitemaps: list[str] = cls._SPAM_SITEMAP.findall(robots_file)
        if len(spam_sitemaps) < cls._SPAM_SITEMAPS_THAT_PROVE_A_HACK:
            return None
        return HackSign(
            kind=HackSignKind.SPAM_SITEMAPS.value,
            details=[f"{len(spam_sitemaps)} plans de site", *spam_sitemaps[:3]],
        )

    @classmethod
    def spam_sitemap_lines(cls, robots_file: str) -> list[str]:
        """
        The lines of ``robots.txt`` that announce the site maps of a hack, as the file writes them.

        Args:
            robots_file: The file's text.

        Returns:
            The lines, in the file's order.
        """
        return [line.group(0).strip() for line in cls._SPAM_SITEMAP.finditer(robots_file)]

    @classmethod
    def spam_posts_sign(cls, feed: str, home_page: ShownPage, read_at: datetime) -> HackSign | None:
        """
        The sign of posts a hack published on the site.

        Args:
            feed: The site's feed (RSS).
            home_page: The home page as a visitor sees it, next to which the unsure posts are judged.
            read_at: When the feed is read (UTC).

        Returns:
            The sign with each such post's title and address: sure for posts planted beyond doubt, unsure for
            those an honest business could have written (in French, about a medicine), written in another
            alphabet, or published in a burst, whatever they sell: eight or more within a week, in the last
            three months (a small business writes a post now and then, a hack fills the site). None when every
            post could plainly be the business's.
        """
        posts: list[FeedPost] = cls._feed_posts(feed)
        planted_beyond_doubt: list[FeedPost] = [
            post for post in posts if PlantedWords.is_planted_beyond_doubt(post.title)
        ]
        if planted_beyond_doubt:
            return HackSign(
                kind=HackSignKind.SPAM_POSTS.value,
                details=[post.title_and_address for post in planted_beyond_doubt[: cls._DETAILS_KEPT]],
            )
        worth_a_look: list[FeedPost] = [
            post
            for post in posts
            if PlantedWords.sells_what_a_hack_plants(post.title) or HomePageFacts.is_in_another_alphabet(post.title)
        ] or cls._burst_of_posts(posts, read_at)
        if not worth_a_look:
            return None
        return HackSign(
            kind=HackSignKind.SPAM_POSTS.value,
            details=[post.title_and_address for post in worth_a_look[: cls._DETAILS_KEPT]],
            is_sure=False,
            compared_with=home_page.excerpt,
        )

    @classmethod
    def posts_still_in_feed(cls, feed: str, told_posts: list[str]) -> list[str]:
        """
        Those of the posts a sheet tells of that the site's feed still lists.

        Args:
            feed: The site's feed (RSS), as it is now.
            told_posts: The posts as their sign told them: title, then address.

        Returns:
            Those posts, as told and in the same order.
        """
        listed_posts: set[str] = {post.title_and_address for post in cls._feed_posts(feed)}
        return [post for post in told_posts if post in listed_posts]

    @classmethod
    def _feed_posts(cls, feed: str) -> list[FeedPost]:
        """The latest posts of a feed, in its order."""
        return [
            FeedPost(
                title=cls._feed_text(cls._FEED_TITLE.search(item)),
                address=cls._feed_text(cls._FEED_LINK.search(item)),
                published_at=cls._feed_date(cls._FEED_DATE.search(item)),
            )
            for item in cls._FEED_ITEM.findall(feed)[: cls._FEED_ITEMS_READ]
        ]

    @classmethod
    def _burst_of_posts(cls, posts: list[FeedPost], read_at: datetime) -> list[FeedPost]:
        """The posts of the latest week that holds a burst of them, none when no recent week does."""
        dates: list[datetime] = sorted(
            (post.published_at for post in posts if post.published_at is not None), reverse=True
        )
        for last_date in dates:
            if read_at - last_date > cls._BURST_STAYS_WORTH_A_LOOK:
                break
            burst: list[FeedPost] = [
                post
                for post in posts
                if post.published_at is not None and timedelta(0) <= last_date - post.published_at <= cls._BURST_SPAN
            ]
            if len(burst) >= cls._POSTS_IN_A_BURST:
                return burst
        return []

    @staticmethod
    def _feed_date(found: re.Match[str] | None) -> datetime | None:
        """The date a feed's tag holds, in UTC; None when the tag is missing or holds no date."""
        if found is None:
            return None
        try:
            published_at: datetime = parsedate_to_datetime(found.group(1).strip())
            return published_at.astimezone(UTC).replace(tzinfo=None) if published_at.tzinfo else published_at
        except (TypeError, ValueError, OverflowError):
            return None

    @staticmethod
    def _feed_text(found: re.Match[str] | None) -> str:
        """The words of a feed's tag, without its CDATA wrapping; empty when the tag is missing."""
        if found is None:
            return ""
        return unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", found.group(1))).strip()

    @staticmethod
    def _is_worth_a_look(link: OutsideLink, own_name: str) -> bool:
        """Whether a hidden link names what hacks plant, or shows words in another alphabet on someone else's site."""
        leads_to_a_site_of_the_same_name: bool = link.host.split(".")[0] == own_name
        return PlantedWords.may_mark_a_hidden_link(link) or (
            HomePageFacts.is_in_another_alphabet(link.words) and not leads_to_a_site_of_the_same_name
        )

    @classmethod
    def _planted_text_of(cls, block: HiddenBlock, html: str) -> str | None:
        """The words of a hidden block that sell what a hack plants, in a line; None when it hides none."""
        opening_tag: re.Match[str] | None = re.match(
            r"<([a-zA-Z][a-zA-Z0-9]*)", html[block.start : block.content_start]
        )
        if opening_tag is not None and opening_tag.group(1).lower() in cls._TAGS_THAT_HIDE_NO_TEXT:
            return None
        text: str = unescape(HomePageFacts.visible_text(html[block.content_start : block.content_end]))
        if not PlantedWords.sells_what_a_hack_plants(text):
            return None
        return re.sub(r"\s+", " ", text).strip()[:160]

    @staticmethod
    def _word_only_the_hidden_text_holds(blocks: list[HiddenBlock], html: str) -> str | None:
        """A word of the hidden blocks that the page shows nowhere, for the owner to find with Ctrl + F."""
        hidden_text: str = " ".join(
            unescape(HomePageFacts.visible_text(html[block.content_start : block.content_end]))
            for block in blocks
            if block.is_found_by_page_search
        )
        shown_text: str = unescape(HomePageFacts.shown_text(html)).lower()
        return next(
            (
                word
                for word in re.findall(r"[^\W\d_]{5,}", hidden_text.lower())
                if PlantedWords.is_a_planted_word(word) and word not in shown_text
            ),
            None,
        )

    @classmethod
    def _is_planted(cls, shown_to_another_reader: ShownPage, home_page: ShownPage, *, counts_a_shop: bool) -> bool:
        """
        Whether what another reader was shown is recognised as planted: its words, its alphabet, a foreign shop.

        Args:
            shown_to_another_reader: The page that reader was served.
            home_page: The home page as a visitor sees it.
            counts_a_shop: Whether a shop written for another country proves it, which it does not on a page the
                visitor is served too.
        """
        head: str = f"{shown_to_another_reader.title} {shown_to_another_reader.text[:4000]}"
        is_in_another_alphabet: bool = (
            HomePageFacts.share_in_another_alphabet(shown_to_another_reader.text)
            >= cls._SHARE_OF_ANOTHER_ALPHABET_THAT_PROVES_A_HACK
            and HomePageFacts.share_in_another_alphabet(home_page.text)
            < cls._SHARE_OF_ANOTHER_ALPHABET_OF_A_FRENCH_PAGE
        )
        return (
            is_in_another_alphabet
            or PlantedWords.is_planted_beyond_doubt(head)
            or (counts_a_shop and PlantedWords.is_a_shop_for_another_country(head))
        )


class HackSignReader:
    """
    Reads a site as its other readers see it, over a site reader's open connections.

    Each reading of a site costs seven requests at most beyond its home page.
    """

    GOOGLE_ROBOT_HEADERS: ClassVar[dict[str, str]] = {
        "User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
    }
    PHONE_FROM_GOOGLE_HEADERS: ClassVar[dict[str, str]] = {
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/130.0.0.0 Mobile Safari/537.36"
        ),
        "Referer": "https://www.google.com/",
    }
    _SECONDS_PER_SITE: ClassVar[float] = 45.0

    def __init__(
        self, reader: SiteReader, judge: HackJudge = hack_judge, business: ExpectedBusiness | None = None
    ) -> None:
        """
        Args:
            reader: The open reader the pages are read with.
            judge: Who tells whether an unsure sign shows something foreign to the business, and whether a hacked
                home page still presents it.
            business: The business the site is listed for, None when unknown.
        """
        self._reader: SiteReader = reader
        self._judge: HackJudge = judge
        self._business: ExpectedBusiness | None = business

    @classmethod
    async def read_site(cls, reader: SiteReader, website: str, business: ExpectedBusiness | None = None) -> SiteReading:
        """
        Read a site: its home page, its DNS, and the signs that someone else writes on it.

        Args:
            reader: The open reader.
            website: The site's address.
            business: The business the site is listed for, None when unknown.

        Returns:
            The complete reading; a site that misbehaves never raises.
        """
        reading: SiteReading = await reader.read(website)
        await cls(reader, business=business).read_into(reading)
        return reading

    @classmethod
    async def read_site_again(
        cls, reader: SiteReader, website: str, *, was_found_hacked: bool, business: ExpectedBusiness | None = None
    ) -> SiteReading:
        """
        Read a site already checked.

        A hack that no longer shows is looked for a second time: one file the server refused that once must not
        take a hack off a sheet. A reading that finds the address is someone else's site is kept as it is.

        Args:
            reader: The open reader.
            website: The site's address.
            was_found_hacked: Whether the site's last check found it hacked.
            business: The business the site is listed for, None when unknown.

        Returns:
            The complete reading. When the first one lost the hack, the second one, unless it holds less of the
            hack than the first: the site did not answer, or none of the signs the first one kept shows any more.
        """
        reading: SiteReading = await cls.read_site(reader, website, business)
        if not was_found_hacked or reading.shows_a_hack or reading.address_doubt is not None:
            return reading
        second_reading: SiteReading = await cls.read_site(reader, website, business)
        holds_less_of_the_hack: bool = not second_reading.was_read or (
            bool(reading.hack_signs) and not second_reading.hack_signs
        )
        return reading if holds_less_of_the_hack else second_reading

    async def read_into(self, reading: SiteReading) -> None:
        """
        Add to a reading the signs of a hack the site shows, and forget the home page kept for it.

        Args:
            reading: What was just read of the site.
        """
        home_html, home_url = reading.home_html, reading.home_url
        reading.home_html = reading.home_url = ""
        if not home_url or not self._is_worth_reading(reading, home_html):
            return
        home_page: ShownPage = ShownPage.of(
            ServedPage(status_code=reading.status_code or 200, url=home_url, html=home_html)
        )
        signs: list[HackSign] = []
        try:
            async with asyncio.timeout(self._SECONDS_PER_SITE):
                await self._read_signs(reading, home_page, signs)
        except TimeoutError:
            logger.info("[SiteCare] the hack signs of %s took too long", reading.host)
        except Exception as error:
            logger.warning("[SiteCare] the hack signs of %s could not be read: %s", reading.host, error)
        judged_signs: list[HackSign] = [judged for sign in signs if (judged := await self._judged(sign)) is not None]
        shows_something_planted: bool = reading.has_hidden_gambling_link or any(sign.is_sure for sign in judged_signs)
        if shows_something_planted and HomePageFacts.is_written_for_another_country(home_page.text):
            reading.is_foreign_page_with_planted_content = True
            return
        if shows_something_planted:
            is_a_site_of_articles: bool | None = await self._is_a_site_of_articles(reading, home_page)
            if is_a_site_of_articles:
                reading.is_articles_page_with_planted_content = True
                return
            if is_a_site_of_articles is None:
                judged_signs = [replace(sign, is_sure=False) for sign in judged_signs]
        reading.hack_signs = judged_signs

    async def _is_a_site_of_articles(self, reading: SiteReading, home_page: ShownPage) -> bool | None:
        """
        Whether the judge finds a hacked home page to be only articles, None when it cannot tell: its signs then stay
        unsure. Asked only of a page that shows neither a phone number nor the town of the business the site is listed
        for, as a business's own page nearly always does.
        """
        business: ExpectedBusiness | None = self._business
        if business is None or reading.shows_phone:
            return False
        if business.is_town_named_in(home_page.text):
            return False
        return await self._judge.is_a_site_of_articles(home_page.title, home_page.text, business)

    async def ghost_page(self, home_page: ShownPage) -> tuple[HackSign, ShownPage] | None:
        """
        Ask for a page no site has, as Google's robot then as a visitor when the robot was served one.

        Args:
            home_page: The home page as a visitor sees it.

        Returns:
            The sign and the page the robot was served, None when that page is no sign.
        """
        missing_page_address: str = urljoin(home_page.url, f"/{secrets.token_hex(6)}.html")
        shown_to_google: ShownPage | None = await self._page_as(missing_page_address, self.GOOGLE_ROBOT_HEADERS)
        if shown_to_google is None or shown_to_google.status_code != 200:
            return None
        shown_to_visitor: ShownPage | None = await self._page_as(missing_page_address, {})
        sign: HackSign | None = HackSignFacts.ghost_page_sign(home_page, shown_to_google, shown_to_visitor)
        return (sign, shown_to_google) if sign is not None else None

    @staticmethod
    def _is_worth_reading(reading: SiteReading, home_html: str) -> bool:
        """Whether the home page was read, is still the business's own, and is not a gambling business's."""
        return (
            reading.was_read
            and bool(reading.host)
            and reading.address_doubt is None
            and not PlantedWords.is_a_gambling_business(f"{reading.host} {HomePageFacts.title_of(home_html)}")
        )

    async def _read_signs(self, reading: SiteReading, home_page: ShownPage, signs: list[HackSign]) -> None:
        """Read each sign in turn, the ones the home page already holds first; found signs are added as they come."""
        if not reading.has_hidden_gambling_link:
            self._add(signs, HackSignFacts.hidden_sign(home_page, reading.host))
        self._add(signs, HackSignFacts.mining_sign(home_page.html))
        self._add(signs, HackSignFacts.signature_sign(home_page))
        shown_to_google: ShownPage | None = await self._page_as(home_page.url, self.GOOGLE_ROBOT_HEADERS)
        if shown_to_google is not None:
            self._add(signs, HackSignFacts.other_page_sign(home_page, shown_to_google))
        self._add(signs, await self._sent_elsewhere_sign(reading, home_page))
        ghost: tuple[HackSign, ShownPage] | None = await self.ghost_page(home_page)
        self._add(signs, ghost[0] if ghost is not None else None)
        robots_file: ShownPage | None = await self._page_as(urljoin(home_page.url, "/robots.txt"), {})
        if robots_file is not None and robots_file.status_code == 200:
            self._add(signs, HackSignFacts.spam_sitemaps_sign(robots_file.html))
        if reading.cms == "WordPress":
            feed: ShownPage | None = await self._page_as(urljoin(home_page.url, "/feed/"), {})
            if feed is not None and feed.status_code == 200:
                self._add(signs, HackSignFacts.spam_posts_sign(feed.html, home_page, reading.read_at))

    async def _sent_elsewhere_sign(self, reading: SiteReading, home_page: ShownPage) -> HackSign | None:
        """What a phone coming from Google is shown, following the nearly empty page that sends it on at once."""
        shown_from_google: ShownPage | None = await self._page_as(home_page.url, self.PHONE_FROM_GOOGLE_HEADERS)
        if shown_from_google is None:
            return None
        next_address: str | None = HackSignFacts.address_a_page_sends_to(shown_from_google)
        if next_address is not None and HackSignFacts.address_a_page_sends_to(home_page) is None:
            shown_from_google = await self._page_as(next_address, self.PHONE_FROM_GOOGLE_HEADERS) or shown_from_google
        return HackSignFacts.sent_elsewhere_sign(home_page, shown_from_google, reading.host)

    async def _page_as(self, url: str, identity_headers: dict[str, str]) -> ShownPage | None:
        """What one reader is shown at an address, None when the site does not answer."""
        page: ServedPage | None = await self._reader.read_page_as(url, identity_headers)
        return ShownPage.of(page) if page is not None else None

    async def proves_a_hack(self, sign: HackSign) -> bool:
        """
        Whether a sign counts as a hack, as a reading of the site counts it.

        Args:
            sign: The sign, read from the site now.

        Returns:
            True when it is sure, or when the judge finds what it found foreign to the business.
        """
        judged: HackSign | None = await self._judged(sign)
        return judged is not None and judged.is_sure

    async def _judged(self, sign: HackSign) -> HackSign | None:
        """A sure sign as it is; an unsure one made sure or dropped by the judge, kept unsure when it cannot tell."""
        if sign.is_sure:
            return sign
        is_foreign_to_the_business: bool | None = await self._judge.is_foreign_to_the_business(sign)
        if is_foreign_to_the_business is None:
            return sign
        if not is_foreign_to_the_business:
            return None
        return HackSign(kind=sign.kind, details=sign.details, search_word=sign.search_word)

    @staticmethod
    def _add(signs: list[HackSign], sign: HackSign | None) -> None:
        """Keep a sign that was found."""
        if sign is not None:
            signs.append(sign)
