"""Keep the text of each message sent about a site, so its sheet shows the email as it left.

The messages sent before keep no text: their sheet reads it back from the core's log.

Run alone from the core's ``api/``: ``python -m devleadhunter_site_care.migrations.add_site_care_sent_message_body``.
"""

from __future__ import annotations

from sqlalchemy.engine import Engine

from core.database import engine as core_engine

from devleadhunter_site_care.migrations.schema_changes import SiteCareSchemaChanges
from devleadhunter_site_care.models.sent_message import SiteCareSentMessage

_SENT_MESSAGE_COLUMNS: dict[str, str] = {"body_text": "TEXT NULL"}


def run_migration(engine: Engine | None = None) -> None:
    """
    Add the column the text of a sent message is kept in.

    Args:
        engine: The database to migrate, the core's when omitted.
    """
    added: list[str] = SiteCareSchemaChanges(engine or core_engine).add_missing_columns(
        SiteCareSentMessage.__tablename__, _SENT_MESSAGE_COLUMNS
    )
    print(f"add_site_care_sent_message_body: added {', '.join(added) or 'no column'}")


if __name__ == "__main__":
    run_migration()
