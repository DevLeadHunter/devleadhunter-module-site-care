"""Remember the addresses whose mailbox their server called unknown, so that no reading or search takes them again.

Run alone from the core's ``api/``: ``python -m devleadhunter_site_care.migrations.add_site_care_refused_emails``.
"""

from __future__ import annotations

from sqlalchemy.engine import Engine

from core.database import engine as core_engine

from devleadhunter_site_care.migrations.schema_changes import SiteCareSchemaChanges
from devleadhunter_site_care.models.site import SiteCareSite

_SITE_COLUMNS: dict[str, str] = {"refused_emails": "JSON NULL"}


def run_migration(engine: Engine | None = None) -> None:
    """
    Add the column of the addresses refused for a site; it can run again.

    Args:
        engine: The database to migrate, the core's when omitted.
    """
    added: list[str] = SiteCareSchemaChanges(engine or core_engine).add_missing_columns(
        SiteCareSite.__tablename__, _SITE_COLUMNS
    )
    print(f"add_site_care_refused_emails: added {', '.join(added) or 'no column'}")


if __name__ == "__main__":
    run_migration()
