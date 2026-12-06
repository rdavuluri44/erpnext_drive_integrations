"""The few calls the business system's bot makes to the chat server (P73). No Frappe here.

The bot signs in with its own token (an application service registration on the chat server) and uses only the
ordinary client interface: find a room by its address, create it, read its members, invite, remove, post. It
holds no admin right. No token value is ever put into an error or a log line.
"""
import json
import urllib.parse


class ChatError(Exception):
    """The chat server refused or could not be reached; the message never contains a credential."""

    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.status, self.code = status, code


class Bot:
    def __init__(self, url, server_name, token, send=None, timeout=20):
        if not (url and server_name and token):
            raise ChatError('The chat connection is not set up.')
        self.url, self.server, self._token, self.timeout = url.rstrip('/'), server_name, token, timeout
        self._send = send or self._requests
        self.user_id = '@erp:' + server_name

    def _requests(self, method, url, headers, body, timeout):
        import requests
        try:
            answer = requests.request(method, url, headers=headers, data=body, timeout=timeout)
        except requests.RequestException:
            raise ChatError('The chat server could not be reached.')
        return answer.status_code, answer.content

    def call(self, method, path, body=None, missing_ok=False):
        headers = {'Authorization': 'Bearer ' + self._token}
        data = None
        if body is not None:
            data, headers['Content-Type'] = json.dumps(body).encode(), 'application/json'
        status, content = self._send(method, self.url + path, headers, data, self.timeout)
        try:
            answer = json.loads(content or b'{}')
        except ValueError:
            answer = {}
        if not isinstance(answer, (dict, list)):
            answer = {}
        if status == 404 and missing_ok:
            return None
        if status >= 400:
            code = answer.get('errcode') if isinstance(answer, dict) else None
            raise ChatError('The chat server answered %s (%s).' % (status, code or 'no code'), status, code)
        return answer

    def full_alias(self, alias):
        return '#%s:%s' % (alias, self.server)

    def room_id(self, alias):
        answer = self.call('GET', '/_matrix/client/v3/directory/room/' + urllib.parse.quote(self.full_alias(alias)),
                           missing_ok=True)
        return answer and answer.get('room_id')

    # Company rooms stay on this server even where the administrator lets people chat with other servers: the
    # flag cannot be changed after a room is made.
    LOCAL = {'m.federate': False}

    def create_room(self, alias, name, topic, levels, invite=()):
        return self.call('POST', '/_matrix/client/v3/createRoom', {
            'room_alias_name': alias, 'name': name, 'topic': topic, 'preset': 'private_chat',
            'creation_content': dict(self.LOCAL),
            'power_level_content_override': dict(levels), 'invite': list(invite)})['room_id']

    def create_space(self, alias, name, topic, levels):
        return self.call('POST', '/_matrix/client/v3/createRoom', {
            'room_alias_name': alias, 'name': name, 'topic': topic, 'preset': 'private_chat',
            'creation_content': dict(self.LOCAL, type='m.space'),
            'power_level_content_override': dict(levels)})['room_id']

    def create_child(self, alias, name, topic, levels, space_id):
        """A room inside a space, which only the space's members may join (Matrix's "restricted" rule)."""
        return self.call('POST', '/_matrix/client/v3/createRoom', {
            'room_alias_name': alias, 'name': name, 'topic': topic, 'preset': 'private_chat',
            'creation_content': dict(self.LOCAL), 'power_level_content_override': dict(levels),
            'initial_state': [
                {'type': 'm.room.join_rules', 'state_key': '',
                 'content': {'join_rule': 'restricted', 'allow': [{'type': 'm.room_membership', 'room_id': space_id}]}},
                {'type': 'm.space.parent', 'state_key': space_id, 'content': {'via': [self.server], 'canonical': True}}],
        })['room_id']

    def children(self, space_id):
        """The rooms a space lists."""
        answer = self.call('GET', self._room(space_id, '/state'))
        return {event['state_key'] for event in answer if isinstance(event, dict)
                and event.get('type') == 'm.space.child' and (event.get('content') or {}).get('via')}

    def add_child(self, space_id, room_id):
        self.call('PUT', self._room(space_id, '/state/m.space.child/' + urllib.parse.quote(room_id, safe='')),
                  {'via': [self.server]})

    def allow_calls(self, room_id, event_type, level=0):
        """Let members take part in calls in a room made before calls existed (P140): the one entry type a call
        needs, at the members' level, in the room's rules. Nothing else in the rules changes. Returns whether it
        had to be changed."""
        path = self._room(room_id, '/state/m.room.power_levels/')
        levels = self.call('GET', path)
        events = dict(levels.get('events') or {})
        if events.get(event_type) == level:
            return False
        events[event_type] = level
        self.call('PUT', path, dict(levels, events=events))
        return True

    def _room(self, room_id, rest):
        return '/_matrix/client/v3/rooms/%s%s' % (urllib.parse.quote(room_id), rest)

    def states(self, room_id):
        """Everyone joined or invited, as {user ID: 'join' or 'invite'}."""
        answer = self.call('GET', self._room(room_id, '/members'))
        return {event['state_key']: event['content']['membership'] for event in answer.get('chunk', [])
                if event.get('content', {}).get('membership') in ('join', 'invite')}

    def members(self, room_id):
        return sorted(self.states(room_id))

    def membership(self, room_id, user_id):
        """One person's place in a room the bot is in (P181): 'join', 'invite', 'leave', 'ban', or None for someone
        who was never in it. A room the bot is not in is refused by the chat server (ChatError, status 403)."""
        answer = self.call('GET', self._room(room_id, '/state/m.room.member/' + urllib.parse.quote(user_id, safe='')),
                           missing_ok=True)
        return (answer or {}).get('membership')

    def alias(self, room_id):
        """The room's fixed address (`#name:server`), as its rules name it (P181). Only the bot can change that
        entry (`state_default` 100); None for a room without one."""
        answer = self.call('GET', self._room(room_id, '/state/m.room.canonical_alias'), missing_ok=True)
        return (answer or {}).get('alias')

    def exists(self, user_id):
        """Whether this person has a chat account yet (it is made at their first sign-in). Checked on the test site
        (Synapse 1.166, 1 December 2026): a deactivated account still answers here, so it counts as taken. An account
        whose profile was erased would not; MAS refuses to link a taken name to anyone else in any case
        (`on_conflict: fail`, integrations/chat/configure.py), so a wrong "free" only means that person's chat
        sign-in fails, never that they reach someone else's account."""
        return self.call('GET', '/_matrix/client/v3/profile/' + urllib.parse.quote(user_id), missing_ok=True) is not None

    def invite(self, room_id, user_id):
        self.call('POST', self._room(room_id, '/invite'), {'user_id': user_id})

    def remove(self, room_id, user_id, reason):
        self.call('POST', self._room(room_id, '/kick'), {'user_id': user_id, 'reason': reason})

    def leave(self, room_id):
        self.call('POST', self._room(room_id, '/leave'), {})

    def delete_alias(self, alias):
        """The bot owns the room addresses of its namespace, so it may remove one; a missing one is not an error."""
        self.call('DELETE', '/_matrix/client/v3/directory/room/' + urllib.parse.quote(self.full_alias(alias)),
                  missing_ok=True)

    def name(self, room_id):
        answer = self.call('GET', self._room(room_id, '/state/m.room.name'), missing_ok=True)
        return (answer or {}).get('name')

    def rename(self, room_id, name):
        self.call('PUT', self._room(room_id, '/state/m.room.name'), {'name': name})

    def post(self, room_id, key, text, notice=False):
        """`key` makes a repeat harmless: the chat server keeps one message per key."""
        self.call('PUT', self._room(room_id, '/send/m.room.message/' + urllib.parse.quote(key, safe='')),
                  {'msgtype': 'm.notice' if notice else 'm.text', 'body': text})

    # ---- for the outside rooms (P178): threads, and reading what members wrote ----

    def send(self, room_id, key, content):
        """Post one message with the given content (for example inside a thread); answers its event ID. `key`
        makes a repeat harmless, as in `post`."""
        answer = self.call('PUT', self._room(room_id, '/send/m.room.message/' + urllib.parse.quote(key, safe='')),
                           content)
        return answer.get('event_id') if isinstance(answer, dict) else None

    def creator(self, room_id):
        """Who made the room (the sender of its first entry), whatever the room version keeps in that entry."""
        for event in self.call('GET', self._room(room_id, '/state')):
            if isinstance(event, dict) and event.get('type') == 'm.room.create':
                return event.get('sender') or (event.get('content') or {}).get('creator')
        return None

    def position(self, room_id):
        """A mark for "now" in the room's history: messages after it are read with `messages`."""
        answer = self.call('GET', self._room(room_id, '/messages?dir=b&limit=1'))
        return answer.get('start') if isinstance(answer, dict) else None

    def messages(self, room_id, since, limit=100, types=('m.room.message',)):
        """The room's messages after the mark `since`, oldest first: (events, the next mark). The next mark is
        `since` again when there is nothing new. `types`: the kinds of entry asked for (an edit is a message; a
        removal is `m.room.redaction`)."""
        query = urllib.parse.urlencode({'dir': 'f', 'from': since, 'limit': int(limit),
                                        'filter': json.dumps({'types': list(types)}, separators=(',', ':'))})
        answer = self.call('GET', self._room(room_id, '/messages?' + query))
        if not isinstance(answer, dict):
            return [], since
        return [e for e in answer.get('chunk') or [] if isinstance(e, dict)], answer.get('end') or since
