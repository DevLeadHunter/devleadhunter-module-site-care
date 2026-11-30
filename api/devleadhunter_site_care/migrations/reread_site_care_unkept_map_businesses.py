"""Have the sites read before the check knew every sign of a hack read once more.

Until the end of November 2026 a search kept a hacked site only when its home page hid a link to a gambling site.
The businesses of the open map it read and did not keep go back to « not read »: the next searches read them with
the signs added since, then never again. A business a search kept is left alone, the watch reads its site again.

Only the readings made before those signs existed are undone, so running the migration again changes nothing more.

Run alone from the core's ``api/``:
``python -m devleadhunter_site_care.migrations.reread_site_care_unkept_map_businesses``.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import inspect, or_, update
from sqlalchemy.engine import Engine

from core.database import engine as core_engine

from devleadhunter_site_care.models.map_business import SiteCareMapBusiness

_FIRST_DAY_OF_THE_NEW_SIGNS: datetime = datetime(2026, 11, 30)


def run_migration(engine: Engine | None = None) -> None:
    """
    Mark as not read the businesses read before the new signs and not kept.

    Args:
        engine: The database to migrate, the core's when omitted.
    """
    database: Engine = engine or core_engine
    if not inspect(database).has_table(SiteCareMapBusiness.__tablename__):
        print("reread_site_care_unkept_map_businesses: no business listed yet")
        return
    with database.begin() as connection:
        business_count: int = connection.execute(
            update(SiteCareMapBusiness)
            .where(
                SiteCareMapBusiness.read_at.is_not(None),
                SiteCareMapBusiness.read_at < _FIRST_DAY_OF_THE_NEW_SIGNS,
                or_(SiteCareMapBusiness.was_kept.is_(False), SiteCareMapBusiness.was_kept.is_(None)),
            )
            .values(read_at=None, was_kept=None)
        ).rowcount
    print(f"reread_site_care_unkept_map_businesses: {business_count} businesses to read again")


if __name__ == "__main__":
    run_migration()
