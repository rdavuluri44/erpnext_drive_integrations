#!/usr/bin/env python3
"""The sign-in service refuses nothing for want of PKCE (authentik 2026.8.7 accepts a sign-in request for a public
client with no PKCE, with `plain`, or with `S256` but no challenge, by GET or by POST; with a parameter given twice
it keeps the last; checked read-only on the test sign-in service, 1 December 2026). So the proxy does it for the mail
client the phone app and the webmail share (P148, register AUTHENTIK-15; chat does the same, CHAT-13):

- every `/application/o/authorize` request that is not GET or HEAD is refused, for every client: the client and
  the challenge would be in a form body the proxy cannot read (none of our clients posts there: 356 GET and no
  other in a week of the test sign-in service's log);
- a GET for the mail client is refused unless every `code_challenge_method` value is exactly `S256` and every
  `code_challenge` value is 43 to 128 characters of the PKCE alphabet. "Every value" closes a second copy of the
  parameter (authentik reads the last one); Traefik decodes %-escapes as Django does, and both treat parameter
  names case-sensitively, so `Code_Challenge_Method` is ignored by authentik and refused here.
"""
import re

PATH = 'PathPrefix(`/application/o/authorize`)'
NOT_S256 = r'(?s)^(.{0,3}|[^S].*|S[^2].*|S2[^5].*|S25[^6].*|S256.+)$'
CHALLENGE = r'^[A-Za-z0-9._~-]{43,128}$'
NOT_CHALLENGE = r'(?s)^(.{0,42}|.{129,}|.*[^A-Za-z0-9._~-].*)$'


def rule(host, client_id):
    if not re.fullmatch(r'[a-z0-9.-]+', host) or not re.fullmatch(r'[A-Za-z0-9._-]+', client_id):
        raise ValueError('Invalid sign-in host or client ID')
    mail = ('(Query(`client_id`, `' + client_id + '`) && (!Query(`code_challenge_method`, `S256`)'
            ' || QueryRegexp(`code_challenge_method`, `' + NOT_S256 + '`)'
            ' || !QueryRegexp(`code_challenge`, `' + CHALLENGE + '`)'
            ' || QueryRegexp(`code_challenge`, `' + NOT_CHALLENGE + '`)))')
    return 'Host(`' + host + '`) && ' + PATH + ' && ((!Method(`GET`) && !Method(`HEAD`)) || ' + mail + ')'
