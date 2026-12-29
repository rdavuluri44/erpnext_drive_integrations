"""P17, P182 (owner, 29 December 2026): files that were sent or received before the mailbox rule get their mailboxes once, while their
addresses still mean the same people. Until then they answer "try again". `modified` is not touched; a second run changes nothing."""
from erpnext_drive_integrations.file_links import who_opens


def execute():
    who_opens.settle_old()
