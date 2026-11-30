"""Starts the process that does the module's background work, one at a time, and never in a loop of failures."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from collections.abc import Callable
from typing import ClassVar, Protocol

from devleadhunter_site_care.services.background_work import WorkOutcome

logger = logging.getLogger(__name__)


class StartedProcess(Protocol):
    """What the keeper asks of a process it started (a ``subprocess.Popen``)."""

    def poll(self) -> int | None:
        """The exit code of the process, None while it runs."""
        ...

    def terminate(self) -> None:
        """Ask the process to end."""
        ...

    def kill(self) -> None:
        """End the process at once."""
        ...

    def wait(self, timeout: float | None = None) -> int:
        """Wait for the process to end and return its exit code."""
        ...


class BackgroundProcessKeeper:
    """
    Keeps at most one background process alive for the API that owns it.

    A process that ends because nothing is left, or to hand over to a fresh one, can be started again at the next
    call. One that ended on an error, or right after it started, is left alone for a while: whatever broke it would
    break the next one too.
    """

    _SECONDS_TO_WAIT_AFTER_A_FAILURE: ClassVar[float] = 600.0
    _SECONDS_TO_WAIT_AFTER_AN_EMPTY_RUN: ClassVar[float] = 60.0
    _SECONDS_OF_AN_EMPTY_RUN: ClassVar[float] = 15.0
    _SECONDS_LEFT_TO_END: ClassVar[float] = 5.0
    _ENDINGS_WITHOUT_A_FAILURE: ClassVar[frozenset[int]] = frozenset(
        {int(WorkOutcome.NOTHING_LEFT), int(WorkOutcome.STOPPED_EARLY)}
    )

    def __init__(
        self,
        start_process: Callable[[], StartedProcess] | None = None,
        seconds_now: Callable[[], float] = time.monotonic,
    ) -> None:
        """
        Args:
            start_process: Starts the background process; the module's own entry point when omitted.
            seconds_now: A clock that only goes forward, in seconds.
        """
        self._start_process: Callable[[], StartedProcess] = start_process or self._start_module_process
        self._seconds_now: Callable[[], float] = seconds_now
        self._process: StartedProcess | None = None
        self._started_at: float = 0.0
        self._can_start_after: float = 0.0

    def keep_running(self) -> bool:
        """
        Make sure a background process is at work, starting one unless the last one just failed.

        Returns:
            True when a process is running once the call returns.
        """
        if self.is_running():
            return True
        if self._seconds_now() < self._can_start_after:
            return False
        self._process = self._start_process()
        self._started_at = self._seconds_now()
        logger.info("[SiteCare] background process started by the API")
        return True

    def is_running(self) -> bool:
        """
        Whether the process started last is still at work, noting how it ended when it did.

        Returns:
            True while it runs.
        """
        if self._process is None:
            return False
        exit_code: int | None = self._process.poll()
        if exit_code is None:
            return True
        self._note_the_end(exit_code)
        self._process = None
        return False

    def stop(self) -> None:
        """End the running process, if any: asked first, then forced when it does not end in a few seconds."""
        process: StartedProcess | None = self._process
        self._process = None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=self._SECONDS_LEFT_TO_END)
        except subprocess.TimeoutExpired:
            process.kill()
        logger.info("[SiteCare] background process stopped with the module's loop")

    def _note_the_end(self, exit_code: int) -> None:
        """Decide how long to wait before starting again, from how the last process ended."""
        seconds_it_ran: float = self._seconds_now() - self._started_at
        if exit_code not in self._ENDINGS_WITHOUT_A_FAILURE:
            self._can_start_after = self._seconds_now() + self._SECONDS_TO_WAIT_AFTER_A_FAILURE
            logger.error("[SiteCare] background process ended on an error (exit code %s)", exit_code)
        elif seconds_it_ran < self._SECONDS_OF_AN_EMPTY_RUN:
            self._can_start_after = self._seconds_now() + self._SECONDS_TO_WAIT_AFTER_AN_EMPTY_RUN

    @staticmethod
    def _start_module_process() -> StartedProcess:
        """
        Start ``python -m devleadhunter_site_care.background_process`` next to the API.

        Returns:
            The process: the API's own interpreter, folder, environment and import path, so it reads the same
            settings and the same database, below the API's priority where the system sets it at the start
            (Windows).
        """
        import_path: str = os.pathsep.join(entry for entry in sys.path if entry)
        return subprocess.Popen(
            [sys.executable, "-m", "devleadhunter_site_care.background_process"],
            env=os.environ | {"PYTHONPATH": import_path},
            creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
        )
