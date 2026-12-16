"""
Asks the mail server of an address whether its mailbox exists, before a first email leaves for it.

A domain that receives mail says nothing of one mailbox: an owner who left, an address never opened. The server is
asked the way a sender would, up to naming the recipient, and nothing is sent.
"""

from __future__ import annotations

import asyncio
import logging
import re
import smtplib
from typing import ClassVar

import dns.exception
import dns.resolver

logger = logging.getLogger(__name__)


class MailboxCheck:
    """Tells a mailbox its own server refuses as unknown from one it accepts or says nothing sure about."""

    _SECONDS_PER_ANSWER: ClassVar[float] = 10.0
    _SECONDS_FOR_THE_WHOLE_CHECK: ClassVar[float] = 25.0
    _SERVERS_ASKED: ClassVar[int] = 2
    _MAIL_PORT: ClassVar[int] = 25
    _FIRST_TEMPORARY_REFUSAL: ClassVar[int] = 400
    _FIRST_PERMANENT_REFUSAL: ClassVar[int] = 500
    _UNKNOWN_MAILBOX_CODES: ClassVar[re.Pattern[str]] = re.compile(r"^\s*5\.(?:1\.1|1\.10|4\.1)\b", re.MULTILINE)
    _REFUSES_THE_SENDER: ClassVar[re.Pattern[str]] = re.compile(
        r"spam|block|blacklist|policy|reputation|\brbl\b|spamhaus|relay|greylist|\b5\.7\.\d+\b"
        r"|helo|ehlo|hostname|sender|reverse|\bdns\b|\bptr\b|client host|\bip\b",
        re.IGNORECASE,
    )
    _UNKNOWN_MAILBOX_WORDS: ClassVar[re.Pattern[str]] = re.compile(
        r"user unknown|unknown user|no such (?:user|mailbox|recipient|address)"
        r"|(?:account|user|mailbox|recipient|address)\b[^.\n]{0,60}does(?: not|n.t) exist"
        r"|invalid (?:recipient|mailbox|address)|mailbox not found|recipient not found"
        r"|undeliverable address|utilisateur inconnu|n.existe pas",
        re.IGNORECASE,
    )

    @classmethod
    def says_unknown_mailbox(cls, code: int, answer: str) -> bool:
        """
        Whether a server's answer to the naming of a recipient says that mailbox does not exist.

        Args:
            code: The SMTP code of the answer.
            answer: Its text.

        Returns:
            True for a permanent refusal that names the mailbox as unknown; False for an acceptance, a temporary
            answer, and a refusal of the sender (a blocklist, a policy), which says nothing of the mailbox.
        """
        if code < cls._FIRST_PERMANENT_REFUSAL or cls._REFUSES_THE_SENDER.search(answer):
            return False
        return bool(cls._UNKNOWN_MAILBOX_CODES.search(answer) or cls._UNKNOWN_MAILBOX_WORDS.search(answer))

    async def is_missing(self, email: str) -> bool:
        """
        Whether the mail server of an address says its mailbox does not exist; a check that fails never raises.

        Args:
            email: The address a first email is about to leave for.

        Returns:
            True only when a server said so; False when it accepts the mailbox, answers nothing sure, or cannot be
            reached.
        """
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._is_refused_as_unknown, email), timeout=self._SECONDS_FOR_THE_WHOLE_CHECK
            )
        except Exception as error:
            logger.info("[SiteCare] the mailbox of %s could not be checked: %s", email.rpartition("@")[2], error)
            return False

    def _is_refused_as_unknown(self, email: str) -> bool:
        """Name the recipient to the first mail servers of its domain that answer, and read what they say."""
        for server in self._mail_servers_of(email.rpartition("@")[2]):
            try:
                connection: smtplib.SMTP = smtplib.SMTP(server, self._MAIL_PORT, timeout=self._SECONDS_PER_ANSWER)
                connection.ehlo_or_helo_if_needed()
                sender_code, _ = connection.mail("")
                code, answer = connection.rcpt(email)
            except (OSError, smtplib.SMTPException):
                continue
            connection.close()
            said: str = answer.decode("utf-8", errors="replace")
            is_unknown: bool = sender_code < self._FIRST_TEMPORARY_REFUSAL and self.says_unknown_mailbox(code, said)
            if is_unknown:
                logger.info("[SiteCare] %s says the mailbox does not exist: %s %s", server, code, said)
            return is_unknown
        return False

    @classmethod
    def _mail_servers_of(cls, domain: str) -> list[str]:
        """The mail servers of a domain, the preferred ones first; none when the lookup fails."""
        resolver: dns.resolver.Resolver = dns.resolver.Resolver()
        resolver.lifetime = cls._SECONDS_PER_ANSWER
        try:
            records = sorted(resolver.resolve(domain, "MX"), key=lambda record: record.preference)
        except dns.exception.DNSException:
            return []
        return [str(record.exchange).rstrip(".") for record in records][: cls._SERVERS_ASKED]


mailbox_check = MailboxCheck()
