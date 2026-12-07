"""Date each site by when it was found, so the lists show the most recent first and say what the night brought.

``found_at`` starts as the day the site entered the module; a site found hacked by a later check takes the day of
that finding. Every step can run again: the column is added once, and only the sites without a date are dated.

Run alone from the core's ``api/``: ``python -m devleadhunter_site_care.migrations.add_site_care_found_at``.
"""

from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from core.database import engine as core_engine

from devleadhunter_site_care.catalog import WatchEventKind
from devleadhunter_site_care.migrations.schema_changes import SiteCareSchemaChanges
from devleadhunter_site_care.models.site import SiteCareSite
from devleadhunter_site_care.models.watch_event import SiteCareWatchEvent

_SITE_COLUMNS: dict[str, str] = {"found_at": "DATETIME NULL"}
_INDEX_NAME: str = "ix_site_care_sites_found_at"


def run_migration(engine: Engine | None = None) -> None:
    """
    Add the column and its index, then date the sites that have no date yet.

    Args:
        engine: The database to migrate, the core's when omitted.
    """
    migrated_engine: Engine = engine or core_engine
    sites_table: str = SiteCareSite.__tablename__
    events_table: str = SiteCareWatchEvent.__tablename__
    added: list[str] = SiteCareSchemaChanges(migrated_engine).add_missing_columns(sites_table, _SITE_COLUMNS)
    index_names: set[str | None] = {index["name"] for index in inspect(migrated_engine).get_indexes(sites_table)}
    with migrated_engine.begin() as connection:
        if _INDEX_NAME not in index_names:
            connection.execute(text(f"CREATE INDEX `{_INDEX_NAME}` ON `{sites_table}` (found_at)"))
        dated: int = connection.execute(
            text(
                f"UPDATE `{sites_table}` SET found_at = COALESCE("
                f"(SELECT MAX(created_at) FROM `{events_table}` "
                f"WHERE `{events_table}`.site_id = `{sites_table}`.id AND `{events_table}`.kind = :hacked), "
                "created_at) WHERE found_at IS NULL"
            ),
            {"hacked": WatchEventKind.HACKED.value},
        ).rowcount
    print(f"add_site_care_found_at: added {', '.join(added) or 'no column'}, dated {dated} site(s)")


if __name__ == "__main__":
    run_migration()
