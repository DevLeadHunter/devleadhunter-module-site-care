"""Tell a return to a prepared page from a reload, and forget the openings that were the owner's own.

``page_last_opened_at`` keeps when the page was last opened, so a visitor coming back after a while is told again. An
opening counted while the site's first message had not left yet was the owner looking at the page (nobody else holds
the link before it): it is forgotten, so the business's own first opening is told. Both steps can run again.

Run alone from the core's ``api/``: ``python -m devleadhunter_site_care.migrations.add_site_care_page_last_opened_at``.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Engine

from core.database import engine as core_engine

from devleadhunter_site_care.migrations.schema_changes import SiteCareSchemaChanges
from devleadhunter_site_care.models.site import SiteCareSite

_SITE_COLUMNS: dict[str, str] = {"page_last_opened_at": "DATETIME NULL"}


def run_migration(engine: Engine | None = None) -> None:
    """
    Add the column of the last opening, then forget the openings counted before a site's first message left.

    Args:
        engine: The database to migrate, the core's when omitted.
    """
    migrated_engine: Engine = engine or core_engine
    added: list[str] = SiteCareSchemaChanges(migrated_engine).add_missing_columns(
        SiteCareSite.__tablename__, _SITE_COLUMNS
    )
    with migrated_engine.begin() as connection:
        forgotten: int = connection.execute(
            text(
                f"UPDATE `{SiteCareSite.__tablename__}` SET page_opened_at = NULL, page_last_opened_at = NULL, "
                "page_open_count = 0 WHERE written_at IS NULL AND page_open_count > 0"
            )
        ).rowcount
    print(
        f"add_site_care_page_last_opened_at: added {', '.join(added) or 'no column'}, "
        f"forgot the owner's openings of {forgotten} site(s)"
    )


if __name__ == "__main__":
    run_migration()
