"""
The photograph a page keeps of its proof once its first message left.

The core deletes the photographs of a case when it takes them again (the site was cleaned, the hack shows another
sign) and when it purges them. The page a message links to must go on showing what was found that day, so it reads
copies of its own, which nothing deletes.
"""

from __future__ import annotations

from services.r2_storage_service import r2_storage

from devleadhunter_site_care import MODULE_KEY


class KeptProofPhoto:
    """Copies the photograph of a page's proof for the page to keep."""

    @staticmethod
    def is_to_copy(proof_photo: object, user_id: int) -> bool:
        """
        Whether a kept page still reads its proof from the core's photograph.

        Args:
            proof_photo: What the page holds as its photograph (``url``, ``full_url``, ``caption``), or nothing.
            user_id: The owner of the site.

        Returns:
            False for a page without a photograph, or whose photograph is already a copy kept for that owner's pages.
        """
        if not isinstance(proof_photo, dict):
            return False
        url: object = proof_photo.get("url")
        if not isinstance(url, str) or not isinstance(proof_photo.get("full_url"), str):
            return False
        return f"/{r2_storage.kept_screenshots_folder(MODULE_KEY, user_id)}/" not in url

    @staticmethod
    def of(proof_photo: dict[str, str], *, user_id: int, case_key: str) -> dict[str, str]:
        """
        A page's photograph of its proof, read from copies the page keeps.

        Args:
            proof_photo: The photograph as the core took it (``url``, ``full_url``, ``caption``).
            user_id: The owner of the site.
            case_key: The site's case, which names the copies.

        Returns:
            The same photograph, with the addresses of its copies.

        Raises:
            ValueError: The photograph is not in the core's bucket.
        """
        folder: str = r2_storage.kept_screenshots_folder(MODULE_KEY, user_id)
        copy_urls: dict[str, str] = {
            url: r2_storage.copy_public_object(url, r2_storage.screenshot_key(folder, case_key, "problem"))
            for url in dict.fromkeys((proof_photo["url"], proof_photo["full_url"]))
        }
        return {**proof_photo, "url": copy_urls[proof_photo["url"]], "full_url": copy_urls[proof_photo["full_url"]]}
