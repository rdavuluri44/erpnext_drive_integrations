"""The bot's connection to Telegram (P178): the site's private settings and the few Bot API calls.

Every call to Telegram goes through `http` below, so a test stands in for that one function. Telegram puts the
bot's token in the address of every call; so no address, no answer text of Telegram's and no error of the HTTP
library is ever put into an error, a log line or an answer here: only our own fixed sentences and codes.

Site config (private, from the deployment profile, never in Git), under `cloud_outside_chat`:
`bot_token_file` or `bot_token`, `webhook_secret_file` or `webhook_secret`, and on a test site `test_recipients`
(the Telegram user ids the bot may write to and hear from; everyone else is ignored). `bot_username` (the bot's
public name, not a secret) makes the link that a fallback mail carries.

Second part: `edit_message` (a member's edit inside the window; a consent message once it is answered or has
ended, without its buttons) and `delete_message` (a member's deletion inside the window).
"""
import hmac
import re

import frappe

CONFIG_KEY = 'cloud_outside_chat'
API = 'https://api.telegram.org'
HEADER = 'X-Telegram-Bot-Api-Secret-Token'
TOKEN = re.compile(r'\d{5,20}:[A-Za-z0-9_-]{30,80}')
SECRET = re.compile(r'[A-Za-z0-9_-]{32,256}')   # Telegram allows 1 to 256 of these; we take no short one
USERNAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{4,31}')
TIMEOUT = 10
# Telegram's own words for "there is nothing left to do": an edit that changes nothing (the same edit sent again
# after an answer was lost), a message that is already gone.
NOT_MODIFIED, ALREADY_GONE = 'message is not modified', 'message to delete not found'
UPDATES = ['message', 'edited_message', 'callback_query']
BLOCKED, UNREACHABLE, FAILED, NOT_CONFIGURED, NOT_TEST_RECIPIENT = (
    'telegram_blocked', 'telegram_unreachable', 'telegram_failed', 'not_configured', 'not_test_recipient')
MESSAGES = {
    BLOCKED: 'The person has blocked the bot or has not started it.',
    UNREACHABLE: 'Telegram could not be reached.',
    FAILED: 'Telegram refused the call.',
    NOT_CONFIGURED: 'The bot is not set up on this site.',
    NOT_TEST_RECIPIENT: 'This site sends only to its enrolled test recipients.',
}
PERMANENT = (BLOCKED, NOT_TEST_RECIPIENT)   # trying again changes nothing


class TelegramError(Exception):
    """A failed call, as one of our own sentences and a code. It never carries the token, the address or
    Telegram's own text."""

    def __init__(self, code, status=None):
        super().__init__(MESSAGES[code])
        self.code, self.status = code, status


def _read(conf, key, pattern):
    """A private value given directly or as the path of a file that holds it; None when missing or not in the
    expected form. Nothing about the value is reported."""
    value = conf.get(key)
    path = conf.get(key + '_file')
    if not value and path:
        try:
            with open(path, encoding='utf-8') as handle:
                value = handle.read().strip()
        except (OSError, ValueError):
            return None
    return value if isinstance(value, str) and pattern.fullmatch(value) else None


def config():
    """The bot's private settings, or None when the token or the secret is missing or malformed."""
    conf = frappe.conf.get(CONFIG_KEY)
    if not isinstance(conf, dict):
        return None
    token, secret = _read(conf, 'bot_token', TOKEN), _read(conf, 'webhook_secret', SECRET)
    if not token or not secret:
        return None
    only = conf.get('test_recipients')
    recipients = None
    if only is not None:
        recipients = {int(v) for v in only if isinstance(v, int) and not isinstance(v, bool)} if isinstance(only, list) else set()
    name = conf.get('bot_username')
    return {'token': token, 'secret': secret, 'test_recipients': recipients,
            'username': name if isinstance(name, str) and USERNAME.fullmatch(name) else None}


def configured():
    return config() is not None


def bot_link():
    """The public link that opens the bot, or None when the bot's name is not in the site config."""
    conf = config()
    return 'https://t.me/' + conf['username'] if conf and conf['username'] else None


def secret_matches(given):
    """Whether the call carries the secret we gave Telegram for our address. Compared in constant time; without
    a configured secret nothing matches."""
    conf = config()
    if not conf or not isinstance(given, str) or not given:
        return False
    return hmac.compare_digest(given.encode('utf-8', 'replace'), conf['secret'].encode())


def may_reach(user_id):
    """On a test site only the enrolled test recipients are written to and heard."""
    conf = config()
    return bool(conf) and (conf['test_recipients'] is None or user_id in conf['test_recipients'])


def too_long():
    """What a job that ran too long is stopped with: never one message's error, so it is let through. Asked for only when
    something was raised: rq is there wherever Frappe runs, not in the tests."""
    from rq.timeouts import JobTimeoutException
    return JobTimeoutException


def http(url, payload, timeout):
    """The one place a request leaves for Telegram: (HTTP status, the answer as a dict)."""
    import requests
    try:
        answer = requests.post(url, json=payload, timeout=timeout)
    except requests.RequestException:
        # The library's error text holds the address, and the address holds the token: it is dropped here.
        raise TelegramError(UNREACHABLE) from None
    try:
        data = answer.json()
    except ValueError:
        data = {}
    return answer.status_code, data if isinstance(data, dict) else {}


def call(method, payload, done=()):
    """One Bot API method; its `result`, or a TelegramError with our own code. `done`: answers of Telegram that
    mean the thing asked for is already so (compared with Telegram's description, which is never kept)."""
    conf = config()
    if not conf:
        raise TelegramError(NOT_CONFIGURED)
    try:
        status, data = http(f'{API}/bot{conf["token"]}/{method}', payload, TIMEOUT)
    except TelegramError:
        raise
    except too_long():
        raise
    except Exception:  # noqa: BLE001 - whatever it is, its text may hold the address with the token
        raise TelegramError(UNREACHABLE) from None
    if status == 200 and data.get('ok') is True:
        return data.get('result')
    description = str(data.get('description') or '').lower()
    if status == 400 and any(words in description for words in done):
        return True
    if status == 403 or (status == 400 and 'chat not found' in description):
        raise TelegramError(BLOCKED, status)
    if status >= 500 or status == 429:
        raise TelegramError(UNREACHABLE, status)
    raise TelegramError(FAILED, status)


def send_message(chat_id, text, markup=None, protect=False):
    """Send one text; answers Telegram's id of the message. `protect`: Telegram lets nobody forward or save it."""
    if not may_reach(chat_id):
        raise TelegramError(NOT_TEST_RECIPIENT if configured() else NOT_CONFIGURED)
    payload = {'chat_id': chat_id, 'text': text, 'disable_web_page_preview': True}
    if markup:
        payload['reply_markup'] = markup
    if protect:
        payload['protect_content'] = True
    result = call('sendMessage', payload)
    message_id = result.get('message_id') if isinstance(result, dict) else None
    if not isinstance(message_id, int):
        raise TelegramError(FAILED)
    return message_id


def _reachable(chat_id):
    if not may_reach(chat_id):
        raise TelegramError(NOT_TEST_RECIPIENT if configured() else NOT_CONFIGURED)


def edit_message(chat_id, message_id, text, markup=None):
    """Change the text of a message the bot sent; Telegram shows it as edited. `markup` replaces its buttons (an
    empty set of buttons removes them). The same edit sent twice counts as done."""
    _reachable(chat_id)
    payload = {'chat_id': chat_id, 'message_id': message_id, 'text': text, 'disable_web_page_preview': True}
    if markup is not None:
        payload['reply_markup'] = markup
    call('editMessageText', payload, done=(NOT_MODIFIED,))


def delete_message(chat_id, message_id):
    """Remove a message the bot sent from the outsider's chat. One that is already gone counts as done."""
    _reachable(chat_id)
    call('deleteMessage', {'chat_id': chat_id, 'message_id': message_id}, done=(ALREADY_GONE,))


def answer_callback(callback_id):
    """Tell Telegram a menu button was handled (its wait mark stops). Never important enough to fail anything."""
    try:
        call('answerCallbackQuery', {'callback_query_id': callback_id})
    except TelegramError:
        pass


def set_webhook(url):
    """Give Telegram our address and our secret (the operator's one-time step, see the SOP). Only private
    messages, their edits and menu buttons are asked for."""
    conf = config()
    if not conf:
        raise TelegramError(NOT_CONFIGURED)
    call('setWebhook', {'url': url, 'secret_token': conf['secret'], 'allowed_updates': UPDATES,
                        'drop_pending_updates': False})
    return {'ok': True, 'updates': list(UPDATES)}
