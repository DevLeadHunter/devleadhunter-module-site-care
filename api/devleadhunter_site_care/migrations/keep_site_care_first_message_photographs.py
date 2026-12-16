"""Give each page kept with a first message its own copy of the photograph of its proof.

Until the middle of December 2026 a kept page read the photograph the core took of its site's problem. The core
deletes that photograph when it takes it again (the site was cleaned, the hack shows another sign) or purges it:
the page a message links to then showed a broken picture. Pages kept from now on copy their photograph as the
message leaves; this gives a copy to the pages already kept.

A page that already reads a copy is left alone, so running the migration again changes nothing more. A photograph
that is not in the bucket is told and left as it is. A bucket that does not answer stops the migration, so the
deployment fails before the core takes the photographs again and deletes those the pages read; the copies already
made are kept, and the next run goes on from there.

Run alone from the core's ``api/``:
``python -m devleadhunter_site_care.migrations.keep_site_care_first_message_photographs``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.database import engine as core_engine

from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.services.kept_proof_photo import KeptProofPhoto
from devleadhunter_site_care.services.site_evidence import SiteEvidence


def run_migration(engine: Engine | None = None) -> None:
    """
    Copy the photograph of each kept page that still reads the core's.

    Args:
        engine: The database to migrate, the core's when omitted.
    """
    database: Engine = engine or core_engine
    if not inspect(database).has_table(SiteCareSite.__tablename__):
        print("keep_site_care_first_message_photographs: no site yet")
        return
    copied_count: int = 0
    with Session(database) as db:
        sites_with_a_kept_page: list[SiteCareSite] = list(
            db.execute(select(SiteCareSite).where(SiteCareSite.first_message_page.is_not(None))).scalars()
        )
        for site in sites_with_a_kept_page:
            page: dict[str, Any] = site.first_message_page or {}
            proof_photo: Any = page.get("proof_photo")
            if not KeptProofPhoto.is_to_copy(proof_photo, site.user_id):
                continue
            try:
                kept_photo: dict[str, str] = KeptProofPhoto.of(
                    proof_photo, user_id=site.user_id, case_key=SiteEvidence.case_key(site)
                )
            except ValueError as error:
                print(f"keep_site_care_first_message_photographs: site {site.id} keeps the core's photograph ({error})")
                continue
            site.first_message_page = {**page, "proof_photo": kept_photo}
            db.commit()
            copied_count += 1
    print(f"keep_site_care_first_message_photographs: {copied_count} photographs copied")


if __name__ == "__main__":
    run_migration()
