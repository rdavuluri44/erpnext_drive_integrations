"""A hash of the site's cache with its keys as text, and a set with its members as text.

Frappe's `cache.hgetall` answers the values as they were written, but the keys as Redis has them: bytes. A look-up by text
then finds nothing, without an error (P366: no thin client passed its TPM proof). So every hash is read here, and
`tests/test_cache_hash.py` fails for a read of a hash's keys anywhere else in the app.

Written with AI assistance (Claude Code).
"""


def read(name):
    """{key as text: value}; empty when there is no such hash."""
    import frappe
    return {key.decode() if isinstance(key, bytes) else key: value for key, value in (frappe.cache.hgetall(name) or {}).items()}


def members(name):
    """The members of a set as text, in order; empty when there is no such set."""
    import frappe
    return sorted(member.decode() if isinstance(member, bytes) else member for member in frappe.cache.smembers(name) or ())
