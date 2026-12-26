"""What the archive's engine asks of a kind of file (P397). One module for each kind; an adapter is an object with:

* `old_files(before, after, count)`: files made before `before` that are here and whose id is greater than `after`, in
  order of their id, at most `count`: `[{id, name, made_at, size, person, private}]`. `person` is whose file it is (may be
  empty); `private` keeps the name out of the administrators' list.
* `fixed`: True when a file of this kind never changes after it was made: other bytes are then damage, never a new version.
* `look(id)`: `{here, sha256}`: whether the bytes are in their place (True) or only the entry (False); None when the file's
  own rule has deleted it. `sha256`: what the kind's own record says the bytes are, where it knows.
  **None makes the engine delete both copies**, so any doubt is an error, never None.
* `read(id)`: the bytes in pieces. `Gone` when there is nothing.
* `leave_entry(id, sha256, size)`: remove the bytes and leave the entry, only if the bytes are these; `Changed` when they
  are others, or when its own record names another SHA-256; `Busy` when somebody works on the file now. Whole or not at all.
  Called again after a step that was cut off, also when the bytes have gone already: then only the kind's own mark is set.
* `put_back(id, source, sha256, size)`: put the bytes in their place, whole or not at all; the file's date, name and
  rights stay. `Changed` when its own record names another SHA-256. Called again after a step
  that was cut off: the bytes are there already, and are the source.
* `may_open(id, user)`: whether this person may open the file; only they may ask for it.
* `name(id)`: the file's name, for the person's own message.
* `open_path(id)`: where the signed-in person opens the file, a path on our own host such as `/received-file?id=...`, or ''.

A kind's own rule that deletes a file calls `service.forget(kind, id)` in the same transaction.
"""


class Gone(Exception):
    """The file is not there (any more)."""


class Changed(Exception):
    """The file holds other bytes than the copies."""


class Busy(Exception):
    """Somebody works on the file now."""


# Why a kind cannot be switched on (docs/guides/file-archive.md, "The trials").
NO_SAFE_WAY = ('mail', 'drive')


def adapters():
    """{kind: adapter} of every kind that has one."""
    from erpnext_drive_integrations.file_archive.kinds import links
    return {'links': links.Links()}
