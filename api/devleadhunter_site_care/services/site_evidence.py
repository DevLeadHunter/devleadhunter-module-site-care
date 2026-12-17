"""What proves a site's point, shown the same way on its notification and on its sheet."""

from __future__ import annotations

from typing import ClassVar

from core.product_modules.notification_detail import NotificationEvidence, NotificationProblemView

from devleadhunter_site_care.catalog import HackSignKind, PointKey
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.site_points import SitePoint
from devleadhunter_site_care.services.site_reader import HiddenGamblingLink, SiteAddress, SiteReading
from devleadhunter_site_care.services.site_wording import LeadWordings


class SiteEvidence:
    """The proof of a point and the photograph of the problem that goes with it."""

    HIDDEN_LINKS_VIEW_LABEL: ClassVar[str] = "Ce qui est caché dans la page d’accueil"
    GOOGLE_VIEW_LABEL: ClassVar[str] = "Le titre et le début de la page servie à Google"
    GOOGLE_VIEW: ClassVar[str] = "shown_to_google"
    SPAM_POSTS_VIEW_LABEL: ClassVar[str] = "Les articles publiés sur le site"
    SPAM_POSTS_VIEW: ClassVar[str] = "spam_posts"
    SPAM_SITEMAPS_VIEW_LABEL: ClassVar[str] = "Les lignes ajoutées à son fichier robots.txt"
    SPAM_SITEMAPS_VIEW: ClassVar[str] = "spam_sitemaps"
    _SIGN_EVIDENCE_TITLES: ClassVar[dict[HackSignKind, str]] = {
        HackSignKind.OTHER_PAGE_FOR_GOOGLE: "Ce que le site montre à Google à la place de sa page d’accueil",
        HackSignKind.GHOST_PAGE_FOR_GOOGLE: "Une page que le site ne montre qu’à Google",
        HackSignKind.SENT_ELSEWHERE_FROM_GOOGLE: "Où arrive un visiteur venu de Google sur son téléphone",
        HackSignKind.HIDDEN_LINKS: "Liens cachés dans sa page d’accueil",
        HackSignKind.HIDDEN_TEXT: "Texte caché dans sa page d’accueil",
        HackSignKind.SPAM_POSTS: "Articles publiés sur le site",
        HackSignKind.MINING_SCRIPT: "Programme chargé par sa page d’accueil",
        HackSignKind.SIGNED_BY_HACKER: "Signature affichée sur sa page d’accueil",
        HackSignKind.SPAM_SITEMAPS: "Lignes ajoutées à son fichier robots.txt",
    }
    _SIGNS_SHOWN_TO_GOOGLE: ClassVar[frozenset[str]] = frozenset(
        {HackSignKind.OTHER_PAGE_FOR_GOOGLE.value, HackSignKind.GHOST_PAGE_FOR_GOOGLE.value}
    )
    _SIGNS_HIDDEN_IN_THE_HOME_PAGE: ClassVar[frozenset[str]] = frozenset(
        {HackSignKind.HIDDEN_LINKS.value, HackSignKind.HIDDEN_TEXT.value}
    )

    @staticmethod
    def case_key(site: SiteCareSite) -> str:
        """
        The key of a site's case, on its notifications and on its sheet.

        Args:
            site: The site.

        Returns:
            The key (« site-12 »).
        """
        return f"site-{site.id}"

    @classmethod
    def of(cls, site: SiteCareSite, point: SitePoint | None) -> list[NotificationEvidence]:
        """
        What proves a point: what a hacked site hides or shows to Google alone, and how to check it oneself.

        Args:
            site: The site.
            point: The point, None when the site has none to show.

        Returns:
            The proofs, none when the point has nothing to show.
        """
        evidence: list[NotificationEvidence] = []
        sign: object = point.data.get("sign") if point is not None else None
        if point is not None and point.key == PointKey.HACKED and isinstance(sign, str):
            seen: list[str] = [str(detail) for detail in point.data.get("details") or []]
            if seen:
                evidence.append(NotificationEvidence(title=cls._SIGN_EVIDENCE_TITLES[HackSignKind(sign)], items=seen))
        elif point is not None and point.key == PointKey.HACKED and site.reading:
            hidden_links: list[HiddenGamblingLink] = SiteReading.from_json(site.reading).hidden_gambling_links
            if hidden_links:
                evidence.append(
                    NotificationEvidence(
                        title="Liens de jeux d’argent cachés dans sa page d’accueil",
                        items=[
                            f"« {link.words} » → {link.address}" if link.words else link.address
                            for link in hidden_links
                        ],
                    )
                )
        if point is not None and point.kind is not None:
            evidence.append(
                NotificationEvidence(
                    title="Pour le vérifier vous-même", items=[LeadWordings.of(point, site.host).proof_sentence]
                )
            )
        return evidence

    @classmethod
    def problem_view_of(cls, point: SitePoint | None) -> NotificationProblemView | None:
        """
        What the core photographs to show a point's problem: what a hacked site hides, shows to Google alone,
        publishes that its business did not write, or announces to Google in its ``robots.txt``.

        Args:
            point: The point, None when the site has none to show.

        Returns:
            The view to photograph, None when a plain photograph of the site shows the problem well enough.
        """
        if point is None or point.key != PointKey.HACKED:
            return None
        sign: object = point.data.get("sign")
        if sign in cls._SIGNS_SHOWN_TO_GOOGLE:
            return NotificationProblemView(
                label=cls.GOOGLE_VIEW_LABEL, data={"point_key": point.key.value, "view": cls.GOOGLE_VIEW}
            )
        if sign == HackSignKind.SPAM_POSTS.value:
            return NotificationProblemView(
                label=cls.SPAM_POSTS_VIEW_LABEL,
                data={"point_key": point.key.value, "view": cls.SPAM_POSTS_VIEW, "posts": point.data.get("details")},
            )
        if sign == HackSignKind.SPAM_SITEMAPS.value:
            return NotificationProblemView(
                label=cls.SPAM_SITEMAPS_VIEW_LABEL,
                data={"point_key": point.key.value, "view": cls.SPAM_SITEMAPS_VIEW},
            )
        if sign is not None and sign not in cls._SIGNS_HIDDEN_IN_THE_HOME_PAGE:
            return None
        return NotificationProblemView(label=cls.HIDDEN_LINKS_VIEW_LABEL, data={"point_key": point.key.value})

    @staticmethod
    def page_to_photograph(site: SiteCareSite, problem_view: NotificationProblemView | None) -> str:
        """
        The page of a site the core photographs on a computer and on a phone, next to the photograph of its problem.

        A post a hack published shows the problem inside the site's own pages, where its home page looks as usual. A
        post whose address the feed gives in a form no browser opens is passed over.

        Args:
            site: The site.
            problem_view: The problem photographed with it, None when the site shows none.

        Returns:
            The address of the first of the problem's posts that is on the site, else the site's own address.
        """
        posts: object = problem_view.data.get("posts") if problem_view is not None else None
        if not isinstance(posts, list):
            return site.website
        site_host: str = SiteAddress.bare_host(SiteAddress.host_of(site.website))
        for post in posts:
            address: str = str(post).rpartition(" → ")[2]
            try:
                post_host: str = SiteAddress.bare_host(SiteAddress.host_of(address))
            except ValueError:
                continue
            if post_host == site_host:
                return address
        return site.website
