"""Let the module look for new sites by itself each night: a search gains its origin, an owner his two settings.

A search notes who launched it (``origin``) and when its owner was told how it ended (``announced_at``). An owner's
settings gain the switch of the nightly search and how many départements a night goes through; both columns take
their default, so the owners who saved their settings before have the nightly search switched on like the others. A
column that exists already is left as it is, so the migration can run again.

Run alone from the core's ``api/``: ``python -m devleadhunter_site_care.migrations.add_site_care_night_search``.
"""

from __future__ import annotations

from sqlalchemy.engine import Engine

from core.database import engine as core_engine

from devleadhunter_site_care.catalog import SearchOrigin
from devleadhunter_site_care.migrations.schema_changes import SiteCareSchemaChanges
from devleadhunter_site_care.models.owner_settings import DEFAULT_NIGHT_SEARCH_DEPARTMENT_COUNT, SiteCareOwnerSettings
from devleadhunter_site_care.models.search import SiteCareSearch

_SEARCH_COLUMNS: dict[str, str] = {
    "origin": f"VARCHAR(8) NOT NULL DEFAULT '{SearchOrigin.OWNER.value}'",
    "announced_at": "DATETIME NULL",
}
_OWNER_SETTINGS_COLUMNS: dict[str, str] = {
    "is_night_search_on": "BOOLEAN NOT NULL DEFAULT 1",
    "night_search_department_count": f"INTEGER NOT NULL DEFAULT {DEFAULT_NIGHT_SEARCH_DEPARTMENT_COUNT}",
}


def run_migration(engine: Engine | None = None) -> None:
    """
    Add the columns of the nightly search, whichever are missing.

    Args:
        engine: The database to migrate, the core's when omitted.
    """
    changes: SiteCareSchemaChanges = SiteCareSchemaChanges(engine or core_engine)
    added: list[str] = [
        *changes.add_missing_columns(SiteCareSearch.__tablename__, _SEARCH_COLUMNS),
        *changes.add_missing_columns(SiteCareOwnerSettings.__tablename__, _OWNER_SETTINGS_COLUMNS),
    ]
    print(f"add_site_care_night_search: added {', '.join(added) or 'no column'}")


if __name__ == "__main__":
    run_migration()
