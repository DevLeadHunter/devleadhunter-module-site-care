"""What proves a site's point, shown the same way on its notification and on its sheet."""

from __future__ import annotations

from typing import ClassVar

from core.product_modules.notification_detail import NotificationEvidence, NotificationProblemView

from devleadhunter_site_care.catalog import PointKey
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.site_points import SitePoint
from devleadhunter_site_care.services.site_reader import HiddenGamblingLink, SiteReading
from devleadhunter_site_care.services.site_wording import LeadWordings


class SiteEvidence:
    """The proof of a point and the photograph of the problem that goes with it."""

    HIDDEN_LINKS_VIEW_LABEL: ClassVar[str] = "Ce qui est caché dans la page d’accueil"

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

    @staticmethod
    def of(site: SiteCareSite, point: SitePoint | None) -> list[NotificationEvidence]:
        """
        What proves a point: the gambling links the home page hides, with their words, and how to check it oneself.

        Args:
            site: The site.
            point: The point, None when the site has none to show.

        Returns:
            The proofs, none when the point has nothing to show.
        """
        evidence: list[NotificationEvidence] = []
        if point is not None and point.key == PointKey.HACKED and site.reading:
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
        What the core photographs to show a point's problem: the hidden casino links of a hacked site.

        Args:
            point: The point, None when the site has none to show.

        Returns:
            The view to photograph, None when a plain photograph of the site shows the problem well enough.
        """
        if point is None or point.key != PointKey.HACKED:
            return None
        return NotificationProblemView(label=cls.HIDDEN_LINKS_VIEW_LABEL, data={"point_key": point.key.value})
