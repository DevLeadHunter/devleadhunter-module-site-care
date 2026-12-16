"""Tests of what a mail server's answer says about a mailbox."""

from __future__ import annotations

import pytest

from devleadhunter_site_care.services.mailbox_check import MailboxCheck


@pytest.mark.parametrize(
    ("code", "answer", "is_unknown"),
    [
        (250, "2.1.5 OK", False),
        (550, "5.1.1 The email account that you tried to reach does not exist.", True),
        (550, "5.4.1 Recipient address rejected: Access denied.", True),
        (550, "5.1.1 <someone@business.test>: Recipient address rejected: User unknown in virtual mailbox table", True),
        (550, "No such user here", True),
        (550, "Requested action not taken: mailbox unavailable", False),
        (550, "HELO hostname does not exist", False),
        (550, "Sender verify failed: domain does not exist", False),
        (554, "Client host [51.5.4.1] listed, access denied", False),
        (550, "5.1.1 Recipient rejected, blocked by policy", False),
        (451, "4.7.1 Greylisted, try again later: user unknown yet", False),
        (554, "5.7.1 Service unavailable; client host blocked using Spamhaus", False),
        (550, "5.7.1 Relaying denied", False),
        (550, "Message refused", False),
    ],
)
def test_only_a_permanent_refusal_that_names_the_mailbox_says_it_is_unknown(
    code: int, answer: str, is_unknown: bool
) -> None:
    assert MailboxCheck.says_unknown_mailbox(code, answer) is is_unknown
