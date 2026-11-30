"""
The process that does the module's background work, apart from the API.

``python -m devleadhunter_site_care.background_process``: the API starts it in its own folder, with its own
environment, when work is waiting (:mod:`devleadhunter_site_care.services.worker`), and it ends by itself once
nothing is left. It gives way to everything else on the server (lowest priority), lets a single process work on a
database at a time, stops when its own memory grows past a ceiling so a fresh process takes over, and stops when
the API that started it is gone.

Environment:
    SITE_CARE_BACKGROUND_MEMORY_MB  The ceiling of the process's memory, in megabytes (default: 700).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import IO, ClassVar

from core.database import engine
from core.product_modules.module_at_work import ModuleAtWork

from devleadhunter_site_care import MODULE_KEY
from devleadhunter_site_care.services.background_work import WorkOutcome, background_work

logger = logging.getLogger("devleadhunter_site_care.background_process")


class MemoryCeiling:
    """Watches the memory the process holds, where the system tells it (Linux)."""

    _DEFAULT_MEGABYTES: ClassVar[int] = 700
    _OWN_STATUS: ClassVar[Path] = Path("/proc/self/status")

    def __init__(self, megabytes: int | None = None) -> None:
        """
        Args:
            megabytes: The ceiling, read from ``SITE_CARE_BACKGROUND_MEMORY_MB`` when omitted.
        """
        self.megabytes: int = megabytes or self._megabytes_asked_for()

    def is_reached(self) -> bool:
        """
        Whether the process holds more memory than its ceiling.

        Returns:
            True past the ceiling; always False where the system does not tell (Windows).
        """
        held_megabytes: int | None = self.megabytes_held(self._OWN_STATUS)
        if held_megabytes is None or held_megabytes <= self.megabytes:
            return False
        logger.warning("[SiteCare] background process holds %s MB, past its %s MB", held_megabytes, self.megabytes)
        return True

    @staticmethod
    def megabytes_held(own_status: Path) -> int | None:
        """
        The memory a process holds, from the status the system keeps of it.

        Args:
            own_status: The process's status file (``/proc/self/status``).

        Returns:
            Its resident memory in megabytes, None when the file is missing or does not say.
        """
        try:
            lines: list[str] = own_status.read_text(encoding="utf-8").splitlines()
        except OSError:
            return None
        resident: str | None = next((line for line in lines if line.startswith("VmRSS:")), None)
        if resident is None:
            return None
        kilobytes: str = resident.split(":", 1)[1].strip().split(" ")[0]
        return int(kilobytes) // 1024 if kilobytes.isdigit() else None

    @classmethod
    def _megabytes_asked_for(cls) -> int:
        """The ceiling the environment asks for, the default when it asks for none or for nonsense."""
        asked: str = os.environ.get("SITE_CARE_BACKGROUND_MEMORY_MB", "").strip()
        return int(asked) if asked.isdigit() and int(asked) > 0 else cls._DEFAULT_MEGABYTES


class SingleProcessLock:
    """Lets one background process at a time work on a database, even when two APIs share a machine."""

    def __init__(self, lock_path: Path | None = None) -> None:
        """
        Args:
            lock_path: The file locked, one per database when omitted.
        """
        self._lock_path: Path = lock_path or self._path_for_this_database()
        self._locked_file: IO[str] | None = None

    def take(self) -> bool:
        """
        Take the lock for as long as the process lives.

        Returns:
            True when this process may work, False when another one already does.
        """
        locked_file: IO[str] = self._lock_path.open("a+", encoding="utf-8")
        try:
            if sys.platform == "win32":
                import msvcrt

                locked_file.seek(0)
                msvcrt.locking(locked_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(locked_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            locked_file.close()
            return False
        self._locked_file = locked_file
        return True

    @staticmethod
    def _path_for_this_database() -> Path:
        """A lock file named after the database the core is connected to, without anything secret in its name."""
        database_address: str = engine.url.render_as_string(hide_password=True)
        database_mark: str = hashlib.sha256(database_address.encode("utf-8")).hexdigest()[:16]
        return Path(tempfile.gettempdir()) / f"devleadhunter-site-care-background-{database_mark}.lock"


class StartingApi:
    """Tells whether the API that started the process is still there, where the system tells it (Linux, macOS)."""

    def __init__(self) -> None:
        self._parent_process_id: int = os.getppid()

    def is_gone(self) -> bool:
        """
        Whether the process was left alone.

        Returns:
            True once the system handed the process to another parent; always False on Windows, where a process
            left alone finishes its work and ends.
        """
        return sys.platform != "win32" and os.getppid() != self._parent_process_id


def log_like_the_api() -> None:
    """
    Log warnings and above like the API does, and what the module itself tells of its work.

    The process's own logger is named after the module, not « __main__ », so its lines follow the module's level.
    """
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    logging.getLogger("devleadhunter_site_care").setLevel(logging.INFO)


def give_way_to_everything_else() -> None:
    """Lower the process to the lowest priority, where the system has one to give (Linux, macOS)."""
    lower_priority = getattr(os, "nice", None)
    if lower_priority is not None:
        lower_priority(19)


async def work(memory_ceiling: MemoryCeiling, starting_api: StartingApi) -> WorkOutcome:
    """
    Do the background work as the module, then let the notifications it raised finish leaving.

    Args:
        memory_ceiling: The memory the process may hold.
        starting_api: The API that started the process.

    Returns:
        How the work ended.
    """
    ModuleAtWork.begin(MODULE_KEY)
    outcome: WorkOutcome = await background_work.run_until_nothing_is_left(
        lambda: memory_ceiling.is_reached() or starting_api.is_gone()
    )
    unfinished_tasks: list[asyncio.Task[object]] = [
        task for task in asyncio.all_tasks() if task is not asyncio.current_task()
    ]
    if unfinished_tasks:
        await asyncio.wait(unfinished_tasks, timeout=120)
    return outcome


def main() -> int:
    """
    Run the background work until nothing is left.

    Returns:
        The process's exit code (:class:`WorkOutcome`): 0 once nothing is left or when another process works already.
    """
    log_like_the_api()
    process_lock: SingleProcessLock = SingleProcessLock()
    if not process_lock.take():
        logger.info("[SiteCare] another background process is at work: this one ends")
        return int(WorkOutcome.NOTHING_LEFT)
    give_way_to_everything_else()
    logger.info("[SiteCare] background process started")
    outcome: WorkOutcome = asyncio.run(work(MemoryCeiling(), StartingApi()))
    logger.info("[SiteCare] background process ended: %s", outcome.name)
    return int(outcome)


if __name__ == "__main__":
    raise SystemExit(main())
