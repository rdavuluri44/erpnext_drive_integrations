"""What the Desk's Mail shows a person without a mailbox (P294): the agreed text, in place of webmail.

The Desk opens this page in its Mail frame only for a person the ERP knows has no mailbox (portal/no_mailbox). The
page tells the Desk it is ready, so the loading cover goes and no unread count is shown."""
from erpnext_drive_integrations.portal.no_mailbox import TEXT

no_cache = 1


def get_context(context):
    context.message = TEXT
    return context
