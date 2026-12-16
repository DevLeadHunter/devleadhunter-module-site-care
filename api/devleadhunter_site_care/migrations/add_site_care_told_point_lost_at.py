"""Date the last time a check took off a sheet a point it told, so an email written before it does not leave.

Run alone from the core's ``api/``: ``python -m devleadhunter_site_care.migrations.add_site_care_told_point_lost_at``.
"""

from __future__ import annotations

from sqlalchemy.engine import Engine

from core.database import engine as core_engine

from devleadhunter_site_care.migrations.schema_changes import SiteCareSchemaChanges
from devleadhunter_site_care.models.site import SiteCareSite

_SITE_COLUMNS: dict[str, str] = {"told_point_lost_at": "DATETIME NULL"}


def run_migration(engine: Engine | None = None) -> None:
    """
    Add the column; it can run again.

    Args:
        engine: The database to migrate, the core's when omitted.
    """
    added: list[str] = SiteCareSchemaChanges(engine or core_engine).add_missing_columns(
        SiteCareSite.__tablename__, _SITE_COLUMNS
    )
    print(f"add_site_care_told_point_lost_at: added {', '.join(added) or 'no column'}")


if __name__ == "__main__":
    run_migration()
