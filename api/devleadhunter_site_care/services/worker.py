"""
The module's loop inside the API: it reads no site, it watches over the work done elsewhere.

Every few seconds it launches the searches of the night that are due, stops those the day caught up with, tells the
owners what theirs brought, counts as never written the sites whose first message did not arrive, and starts the
background process when work is waiting
(:mod:`devleadhunter_site_care.background_process`). Each of its checks is a few short queries, run off the API's
event loop.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable
from typing import ClassVar

from devleadhunter_site_care.services.background_process_keeper import BackgroundProcessKeeper
from devleadhunter_site_care.services.background_work import background_work
from devleadhunter_site_care.services.night_search_service import night_search_service
from devleadhunter_site_care.services.send_service import send_service

logger = logging.getLogger(__name__)


class SiteCareWorker:
    """
    Runs while the module is switched on: the core starts :meth:`run_forever` and cancels it with the switch.

    Cancelled, it ends the background process it started: a module switched off reads no site.
    """

    _SECONDS_BETWEEN_CHECKS: ClassVar[float] = 20.0

    def __init__(self, process_keeper: BackgroundProcessKeeper | None = None) -> None:
        """
        Args:
            process_keeper: Starts and ends the background process; the module's own when omitted.
        """
        self._process_keeper: BackgroundProcessKeeper = process_keeper or BackgroundProcessKeeper()

    async def run_forever(self) -> None:
        """Check until the core cancels the task, then end the background process."""
        try:
            while True:
                await self.run_once()
                await asyncio.sleep(self._SECONDS_BETWEEN_CHECKS)
        finally:
            self._process_keeper.stop()

    async def run_once(self) -> bool:
        """
        One check of the loop.

        Returns:
            True when a background process is at work once the check is done.
        """
        await self._without_stopping_the_loop(asyncio.to_thread(night_search_service.launch_due_searches))
        await self._without_stopping_the_loop(asyncio.to_thread(night_search_service.stop_searches_at_dawn))
        await self._without_stopping_the_loop(night_search_service.announce_finished_searches())
        await self._without_stopping_the_loop(send_service.reopen_sites_whose_first_message_did_not_arrive())
        try:
            if await asyncio.to_thread(background_work.is_waiting):
                return self._process_keeper.keep_running()
            return self._process_keeper.is_running()
        except Exception:
            logger.exception("[SiteCare] background check failed")
            return False

    @staticmethod
    async def _without_stopping_the_loop(step: Awaitable[object]) -> None:
        """Run one step of a check; its failure is logged and leaves the next steps their turn."""
        try:
            await step
        except Exception:
            logger.exception("[SiteCare] a step of the background check failed")


site_care_worker = SiteCareWorker()
