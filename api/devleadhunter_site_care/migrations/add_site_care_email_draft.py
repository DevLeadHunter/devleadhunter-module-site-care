"""Keep the first email the AI wrote for a site until it leaves, so its sheet shows it again as the owner left it.

Run alone from the core's ``api/``: ``python -m devleadhunter_site_care.migrations.add_site_care_email_draft``.
"""

from __future__ import annotations

from sqlalchemy.engine import Engine

from core.database import engine as core_engine

from devleadhunter_site_care.migrations.schema_changes import SiteCareSchemaChanges
from devleadhunter_site_care.models.site import SiteCareSite

_SITE_COLUMNS: dict[str, str] = {"email_draft": "JSON NULL"}


def run_migration(engine: Engine | None = None) -> None:
    """
    Add the column of the email kept for a site; it can run again.

    Args:
        engine: The database to migrate, the core's when omitted.
    """
    added: list[str] = SiteCareSchemaChanges(engine or core_engine).add_missing_columns(
        SiteCareSite.__tablename__, _SITE_COLUMNS
    )
    print(f"add_site_care_email_draft: added {', '.join(added) or 'no column'}")


if __name__ == "__main__":
    run_migration()
