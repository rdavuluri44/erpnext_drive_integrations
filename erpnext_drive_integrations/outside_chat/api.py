"""The bot's address (P178): where Telegram delivers the bot's updates.

Accepted only with the secret we gave Telegram when the address was registered, sent by Telegram in the header
`X-Telegram-Bot-Api-Secret-Token` and compared in constant time, before the body is read. The body is never stored
as it came and never logged; what goes wrong after the secret check is logged as a fixed text with the error's
type only. Refusals are answered without raising, so what the request wrote (a count, an alert) is kept.

Second part: `send_from_record`, for a signed-in member of a department's outside room, in the Desk.
"""
import json

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.outside_chat import rules, service
from erpnext_drive_integrations.outside_chat import telegram as bot_api

IGNORED = {'ok': True, 'ignored': True}


def _limit():
    return service.settings()['webhook_calls_per_minute']


def _refuse(status, code):
    frappe.local.response['http_status_code'] = status
    frappe.local.response['code'] = code
    return {'ok': False, 'code': code}


@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=_limit, seconds=60)
def telegram():
    """One update from Telegram. Answers `{ok: true}` for everything it took or deliberately ignored, so Telegram
    does not send it again; `not_available` while the feature is off; `not_permitted` without the right secret (the
    same answer whether the bot is set up or not); `failed` when it could not be saved (Telegram sends it again)."""
    if not service.feature_on():
        return _refuse(403, 'not_available')
    if not bot_api.secret_matches(frappe.get_request_header(bot_api.HEADER)):
        service.refused_call()
        return _refuse(403, 'not_permitted')
    body = frappe.request.get_data(cache=False) or b''
    if len(body) > rules.BODY_MAX:
        del body
        return _refuse(413, 'too_large')
    try:
        payload = json.loads(body)
    except ValueError:
        return dict(IGNORED)   # it will not read better the next time
    finally:
        del body
    update = rules.read_update(payload)
    del payload
    if not update or not bot_api.may_reach(update['user_id']):
        return dict(IGNORED)
    frappe.db.savepoint('outside_chat_update')
    try:
        return service.receive(update)
    except Exception as error:  # noqa: BLE001 - no traceback with the message in it; Telegram delivers it again
        frappe.db.rollback(save_point='outside_chat_update')
        frappe.log_error(title='Outside chat: an update could not be saved', message=type(error).__name__)
        return _refuse(500, 'failed')


@frappe.whitelist(methods=['POST'])
def send_from_record(reference_doctype, reference_name, party_type, party, text, room, link=None, number=None):
    """A member of a department's outside room sends one short message about a record to its supplier or
    customer, from the Desk. Through the bot when the person has verified a number, else by mail with the bot's
    link; a sensitive text is refused unless a link to a secure page is given, and then only the link is sent.
    Refusals: `not_available`, `not_a_member`, `record_needed`, `record_not_permitted`, `rate_limited`,
    `room_unknown`, `party_unknown`, `sensitive_text`, `link_invalid`, `text_empty`, `text_too_long`,
    `file_attach_again`."""
    return service.send_from_record(reference_doctype, reference_name, party_type, party, text, room, link=link,
                                    number=number)
