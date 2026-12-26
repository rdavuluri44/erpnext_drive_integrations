"""The archive's engine (P397): moves, brings back, checks and deletes. Without Frappe.

The one rule behind every step: **an original goes only when two copies in two places have just been read back and were
the same as the original, byte for byte.** Whatever goes wrong before that leaves the original where it is. And the other way
round: **a copy that was proven right goes only when a newer version has left safely, or the file's own rule deletes it.**

The engine owns no list. It is given
* `ledger` (`ledger.py`): one entry for each file, changed only from a state it is expected to be in, and committed at
  once. A step that was cut off (power, a restart, a killed job) is taken up from the entry's state.
* `kinds`: {kind: adapter} (`kinds/__init__.py` says what an adapter does).
* `stores`: two of `stores.py`, with the ids the set-up remembered.
* `sealer` (`sealing.py`), `clock`, and `limits`.

Only one engine runs at a time (the caller holds the lock).

Written with AI assistance (Claude Code).
"""
import hashlib
import os
import secrets
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from erpnext_drive_integrations.file_archive import rules, sealing, stores as places
from erpnext_drive_integrations.file_archive.kinds import Busy, Changed, Gone

SPOOL_ENDING = '.sealed'
LONG_AGO = datetime(2000, 1, 1)     # `checked_at` of copies that the next check reads first
ROOM_LEFT = 1000 ** 3       # what a sealed copy on its way must leave free on this server's own disk


@dataclass
class Report:
    moved: int = 0
    returned: int = 0
    checked: int = 0
    deleted: int = 0
    bytes: int = 0              # of the originals moved in this step
    waiting: int = 0            # in use or just changed: the next night
    unmoved: list = field(default_factory=list)      # entries whose file could not be moved: (entry, code)
    undelivered: list = field(default_factory=list)  # entries that could not be brought back: (entry, code)
    damaged: list = field(default_factory=list)      # files whose bytes here are not the ones their record names
    gone: list = field(default_factory=list)         # files that had disappeared here; their copies are right
    undeleted: list = field(default_factory=list)    # entries whose copies could not be deleted yet
    mended: list = field(default_factory=list)       # entries whose one bad copy was made anew
    single: list = field(default_factory=list)       # entries with one good copy only, for now
    stores: list = field(default_factory=list)       # what is wrong with a store: (1 or 0, code)
    failed: list = field(default_factory=list)       # a part of the step that ended with an error: (part, code)
    finished: bool = True       # False: the time or the night's limit ended the step


class Mismatch(Exception):
    """What came back from a store is not the file."""


class Engine:
    def __init__(self, ledger, kinds, stores, store_ids, sealer, spool, limits, clock, stop=lambda: False,
                 pause=time.sleep, tick=time.monotonic):
        """`limits`: after_days, back_days, check_days, step_bytes, speed (bytes a second). `stop()`: whether the time for
        this step is over; asked before each file."""
        self.ledger, self.kinds, self.stores, self.store_ids = ledger, kinds, stores, store_ids
        self.sealer, self.spool, self.limits, self.clock = sealer, spool, limits, clock
        self.stop, self._pause, self._tick = stop, pause, tick
        self.report = Report()

    # ---------- the step ----------

    def step(self, moving=(), asked_only=False):
        """One bounded piece of work: what was asked for first, then deletions, then what was cut off, then new moves for
        the kinds in `moving`, then the way back, then the regular check of old copies. `asked_only` (outside the quiet
        hours): only files whose 24 hours are running out. An error in one part never keeps the others from their turn."""
        self._part('spool', self._clean_spool)
        self.usable = [self._usable(index) for index in (0, 1)]
        both = all(self.usable) and self._apart()
        if any(self.usable):        # not held back by the night's GB: 24 hours are promised
            self._part('asked', lambda: self._each(self.ledger.asked(urgent=asked_only), self._bring_back, self._over))
        if asked_only:
            return self.report
        if not both:
            self._part('delete', lambda: [self._undeleted(entry) for entry in self.ledger.in_state(rules.DELETING)])
            return self.report
        parts = [('delete', lambda: self._each(self.ledger.in_state(rules.DELETING), self._delete, self._over)),
                 ('old copies', lambda: self._each(self.ledger.superseded(), self._drop_old, self._over)),
                 ('cut off', lambda: self._each(self.ledger.in_state(rules.COPYING, rules.LEAVING), self._move)),
                 *((kind, lambda kind=kind: self._move_old(kind)) for kind in moving),
                 ('way back', lambda: self._each(self.ledger.back_over(self.clock()), self._move)),
                 ('check', lambda: self._each(self.ledger.unchecked(
                     self.clock() - timedelta(days=self.limits['check_days'])), self._check))]
        for name, work in parts:
            self._part(name, work)
        return self.report

    def _part(self, name, work):
        try:
            work()
        except Exception as error:  # noqa: BLE001 - told to the administrators; the other parts still get their turn
            self.report.failed.append((name, f'failed_{type(error).__name__}'[:40]))
            self.report.finished = False
            self.ledger.undo()

    def _each(self, entries, work, ended=None):
        for entry in entries:
            if (ended() if ended else not self._time()):
                return
            work(entry)

    def _over(self):
        if self.stop():
            self.report.finished = False
            return True
        return False

    def _time(self):
        if self._over() or self.report.bytes >= self.limits['step_bytes']:
            self.report.finished = False
            return False
        return True

    def _usable(self, index):
        try:
            self._marked(index)
            return True
        except places.StoreError:
            self.report.stores.append((index, 'store_missing'))
            return False

    def _marked(self, index):
        if not self.store_ids[index]:
            raise places.StoreMissing('not set up')
        if self.stores[index].mark() != self.store_ids[index]:
            raise places.StoreMissing('another store')

    def _apart(self):
        try:
            places.ready(self.stores, self.store_ids)
            return True
        except (places.SamePlace, places.StoreError) as error:
            self.report.stores.append((1, 'same_place' if isinstance(error, places.SamePlace) else 'store_missing'))
            return False

    # ---------- which bytes are the right ones ----------

    @staticmethod
    def _wanted(adapter, file, entry):
        """The fingerprint the bytes of a file that never changes must have, or None. From the kind's own record; where it
        does not say, the entry's, once the file has left with it: the kind compared it with its record then."""
        if not adapter.fixed:
            return None
        return file.get('sha256') or (entry['sha256'] if entry['away_at'] else None)

    @staticmethod
    def _versions(entry):
        """The copies this entry holds, the current ones first: each as `{copy_name, sha256, size}`."""
        old = {'copy_name': entry['old_copy'], 'sha256': entry['old_sha256'], 'size': entry['old_size']}
        return [one for one in ({key: entry[key] for key in old}, old) if one['copy_name'] and one['sha256']]

    def _use(self, entry, version):
        """Make `version` the entry's current copies; the others are kept beside them."""
        if version['copy_name'] == entry['copy_name']:
            return True
        return self.ledger.move(entry, entry['state'], **version, old_copy=entry['copy_name'],
                                old_sha256=entry['sha256'], old_size=entry['size'])

    # ---------- into the archive ----------

    def _move_old(self, kind):
        adapter, after = self.kinds[kind], ''
        before = self.clock() - timedelta(days=self.limits['after_days'])
        while True:
            files = adapter.old_files(before, after, 50)
            for file in files:
                if not self._time():
                    return
                if file['id'] <= after:
                    raise ValueError('old_files: not in order')     # it would go round for ever
                after = file['id']
                if file['made_at'] >= before or file['size'] > rules.MAX_FILE_BYTES:
                    continue
                entry = self.ledger.begin(kind, file, secrets.token_hex(16))
                if entry:       # None: it has an entry already, which this step has dealt with
                    self._move(entry)
            if len(files) < 50:
                return

    def _move(self, entry):
        """From COPYING, LEAVING or HERE to AWAY; taken up wherever it was cut off."""
        adapter = self.kinds.get(entry['kind'])
        if adapter is None:
            return
        try:
            file = adapter.look(entry['item'])
            if file is None:
                self.ledger.move(entry, rules.DELETING)
                return
            if not file['here']:
                self._gone(entry, adapter)
                return
            digest, size = self._fingerprint(adapter.read(entry['item']))
            wanted = self._wanted(adapter, file, entry)
            if wanted and digest != wanted:
                self._damaged(entry, adapter, wanted)
                return
            if (digest, size) != (entry['sha256'], entry['size']):
                if not self._new_version(entry, digest, size):
                    return
            elif entry['state'] == rules.LEAVING and not self.ledger.move(entry, rules.COPYING):
                return
            self._make_copies(entry, adapter)
            self._leave(entry, adapter)
        except Gone:
            return          # deleted while we worked: its own rule has told us or the regular check finds it
        except Changed:
            if adapter.fixed:       # its bytes never change: they are not the ones its record names
                self.report.damaged.append((entry['name'], 'damaged_here'))
                self._stays(entry, adapter, 'damaged_here')
            else:
                self.report.waiting += 1
                self._stays(entry, adapter, 'in_use')
        except Busy:
            self.report.waiting += 1
            self._stays(entry, adapter, 'in_use')
        except places.StoreFull:
            self._unmoved(entry, adapter, 'store_full')
        except places.StoreMissing:
            self._unmoved(entry, adapter, 'store_missing')
        except places.StoreError:
            self._unmoved(entry, adapter, 'store_error')
        except sealing.NoKey:
            self._unmoved(entry, adapter, 'key_missing')
        except (sealing.Damaged, Mismatch):
            self._unmoved(entry, adapter, 'copy_wrong')
        except NoRoom:
            self._unmoved(entry, adapter, 'no_room_here')
        except Exception as error:  # noqa: BLE001 - one bad file never stops the others; the original is still there
            self._unmoved(entry, adapter, f'failed_{type(error).__name__}'[:40])

    def _new_version(self, entry, digest, size):
        """The file here holds other bytes than the copies. They get copies of their own; the copies that were proven stay
        until these have left safely (`_drop_old`)."""
        keep = {}
        if entry['checked_at'] and entry['sha256']:     # both were read back and right: these are the ones to keep
            if entry['old_copy']:
                self._delete_copy(entry['old_copy'])
            keep = {'old_copy': entry['copy_name'], 'old_sha256': entry['sha256'], 'old_size': entry['size']}
        elif entry['sha256']:
            self._delete_copy(entry['copy_name'])       # never finished
        return self.ledger.move(entry, rules.COPYING, copy_name=secrets.token_hex(16), sha256=digest, size=size,
                                checked_at=None, **keep)

    def _damaged(self, entry, adapter, wanted):
        """The file here is broken. No copy is touched; when one of them is right, the file is made whole from it. It goes
        to the archive in another night, so that the administrators find it where the message says it is."""
        self.report.damaged.append((entry['name'], 'damaged_here'))
        for version in self._versions(entry):
            if version['sha256'] != wanted:
                continue
            store, _ = self._good(version)
            if store:
                self._room(version['size'])
                adapter.put_back(entry['item'], self._opened(store, version), version['sha256'], version['size'])
                if self._same(adapter, entry, version):
                    self._use(entry, version)
                break
        self._stays(entry, adapter, 'damaged_here')

    def _gone(self, entry, adapter, asked=False):
        """The file is not here. True: it is in the archive now, because the copies are right."""
        if entry['state'] == rules.LEAVING:     # cut off after the original had gone; both copies were read back before
            adapter.leave_entry(entry['item'], entry['sha256'], entry['size'])      # its own mark may be missing
            return self.ledger.move(entry, rules.AWAY, away_at=self.clock(), here_until=None, problem='')
        why = []
        for version in self._versions(entry):
            good, reasons = self._good(version)
            if not good:
                why += reasons
                continue
            try:
                adapter.leave_entry(entry['item'], version['sha256'], version['size'])
            except Changed:         # copies of bytes the kind's own record does not know
                continue
            if self._use(entry, version) and self.ledger.move(
                    entry, rules.AWAY, away_at=self.clock(), here_until=None, checked_at=LONG_AGO, problem='gone_here'):
                self.report.gone.append((entry['name'], 'gone_here'))
                return True
            return False
        code, lost = self._reason(why, 'original_missing')
        self._undelivered(entry, code, asked and lost)
        return False

    def _reason(self, why, code):
        """(the code, whether nothing more can be hoped for). Nothing is given up while a store merely does not answer or a
        key is missing: `code` is for when every store answered and no copy is right."""
        if all(isinstance(error, WRONG) for error in why):
            return code, True
        return 'key_missing' if any(isinstance(error, sealing.NoKey) for error in why) else 'store_missing', False

    def _make_copies(self, entry, adapter):
        """Both stores hold a copy that opens and is the file. A copy that is there and right is not sent again."""
        missing = [store for store in self.stores if not self._right(store, entry)]
        if missing:
            with self._sealed(entry, adapter.read(entry['item'])) as (source, size):
                for store in missing:
                    source.seek(0)
                    store.put(entry['copy_name'], source, size)
            for store in missing:
                self._verify(store, entry)

    def _leave(self, entry, adapter):
        """The original goes. Asked for again just before: the stores are still the ones that were set up, and the adapter
        removes only the exact bytes the copies hold."""
        for index in (0, 1):
            self._marked(index)
        if not self.ledger.move(entry, rules.LEAVING, checked_at=self.clock()):
            return
        adapter.leave_entry(entry['item'], entry['sha256'], entry['size'])
        self.report.moved += 1
        self.report.bytes += entry['size']
        if self.ledger.move(entry, rules.AWAY, away_at=self.clock(), here_until=None, problem='') and entry['old_copy']:
            self._drop_old(entry)

    def _unmoved(self, entry, adapter, code):
        self.report.unmoved.append((entry['name'], code))
        self._stays(entry, adapter, code)

    def _stays(self, entry, adapter, code):
        """Tried again the next night. An original that did not leave after all is not "in the archive"."""
        self.ledger.later(entry, code)
        if entry['state'] != rules.LEAVING:
            return
        try:
            file = adapter.look(entry['item'])
        except Exception:  # noqa: BLE001 - it is looked at again when its turn comes
            return
        if file and file['here']:
            self.ledger.move(entry, rules.COPYING, next_try=entry['next_try'])

    # ---------- back ----------

    def _good(self, version):
        """(a store whose copy of `version` was just read and is right, or None; why the others did not serve)."""
        why = []
        for index, store in enumerate(self.stores):
            if not self.usable[index]:      # an empty folder where the share was: it has not answered
                why.append(places.StoreMissing('not ours'))
                continue
            try:
                self._verify(store, version)
                return store, why
            except (sealing.Damaged, sealing.NoKey, Mismatch, places.StoreError) as error:
                why.append(error)
        return None, why

    def _bring_back(self, entry):
        """To HERE, from any state in which the file is not here. Either store will do; a bad copy is made anew from the
        good one. Bytes that are here are only replaced when they are known to be broken."""
        adapter = self.kinds.get(entry['kind'])
        if adapter is None:
            return
        try:
            file, broken = adapter.look(entry['item']), False
            if file is None:
                self.ledger.move(entry, rules.DELETING)
                return
            if file['here']:
                digest, size = self._fingerprint(adapter.read(entry['item']))
                wanted = self._wanted(adapter, file, entry)
                broken = bool(wanted) and digest != wanted
                if not broken:      # cut off after it was put back, or it never left, or it is newer than the copies
                    # Its own mark may be missing; given its own bytes, so that no store is needed for it.
                    adapter.put_back(entry['item'], adapter.read(entry['item']), digest, size)
                    self._here(entry)
                    return
                self.report.damaged.append((entry['name'], 'damaged_here'))
            elif entry['state'] in (rules.COPYING, rules.HERE) and not self._gone(entry, adapter, asked=True):
                return
            good, why = self._good(entry)
            if good is None:
                code, lost = self._reason(why, 'both_copies_wrong')     # lost: the person is told at once
                self._undelivered(entry, code, lost and not broken)
                return
            self._room(entry['size'])
            if not self.ledger.move(entry, rules.RETURNING):
                return
            adapter.put_back(entry['item'], self._opened(good, entry), entry['sha256'], entry['size'])
            if not self._same(adapter, entry, entry):
                self._undelivered(entry, 'put_back_wrong', False)
                return
            self._here(entry)
            if broken:
                self.ledger.later(entry, 'damaged_here', hours=0)
            if why and isinstance(why[0], WRONG):
                self._mend(entry, self.stores[0], self.stores[1])
        except Gone:
            return
        except NoRoom:
            self._undelivered(entry, 'no_room_here', False)
        except Exception as error:  # noqa: BLE001 - tried again at the next step; the copies are untouched
            self._undelivered(entry, f'failed_{type(error).__name__}'[:40], False)

    def _here(self, entry):
        until = self.clock() + timedelta(days=self.limits['back_days'])
        if self.ledger.move(entry, rules.HERE, here_until=until, problem=''):
            self.ledger.served(entry, until)
            self.report.returned += 1

    def _undelivered(self, entry, code, lost):
        self.report.undelivered.append((entry['name'], code))
        if lost and self.ledger.move(entry, rules.AWAY):
            self.ledger.failed(entry)
        self.ledger.later(entry, code, hours=1)

    # ---------- the regular check, and the end ----------

    def _check(self, entry):
        """Copies lie for years: both are read again every `check_days`; a bad one is made anew from the good one."""
        adapter = self.kinds.get(entry['kind'])
        try:
            if adapter is None:
                return
            file = adapter.look(entry['item'])
            if file is None:
                self.ledger.move(entry, rules.DELETING)
                return
            if file['here']:        # the database was put back to an earlier day, or somebody put the file back by hand
                self._bring_back(entry)
                return
            right = [self._right(store, entry) for store in self.stores]
            if not any(right):
                self.report.undelivered.append((entry['name'], 'both_copies_wrong'))
                self.ledger.later(entry, 'both_copies_wrong', hours=24)
                return
            for index in (0, 1):
                if not right[index] and not self._mend(entry, self.stores[index], self.stores[1 - index]):
                    return
            self.report.checked += 1
            self.report.bytes += entry['size']
            self.ledger.checked(entry, self.clock(), problem='' if all(right) else 'copy_mended')
        except sealing.NoKey:
            self.report.undelivered.append((entry['name'], 'key_missing'))
            self.ledger.later(entry, 'key_missing', hours=24)
        except Exception as error:  # noqa: BLE001 - tried again the next night
            self.ledger.later(entry, f'failed_{type(error).__name__}'[:40])

    def _mend(self, entry, bad, good):
        """Send the good copy, as it is, over the bad one, and read it back. False: there is still only one good copy."""
        try:
            with self._spooled(good.get(entry['copy_name']), entry) as (source, size):
                bad.put(entry['copy_name'], source, size)
            self._verify(bad, entry)
            self.report.mended.append(entry['name'])
            self.ledger.later(entry, 'copy_mended', hours=0)
            return True
        except (places.StoreError, sealing.Damaged, sealing.NoKey, Mismatch, NoRoom):
            self.report.single.append(entry['name'])
            self.ledger.checked(entry, LONG_AGO)        # the next night's check begins with it
            self.ledger.later(entry, 'one_copy_only')
            return False

    def _delete(self, entry):
        try:
            for name in (entry['copy_name'], entry['old_copy']):
                self._delete_copy(name)
        except places.StoreError:
            self._undeleted(entry)
            return
        if self.ledger.move(entry, rules.DELETED, file_name='', problem='', old_copy=''):
            self.report.deleted += 1

    def _undeleted(self, entry):
        self.report.undeleted.append((entry['name'], 'not_deleted'))
        self.ledger.later(entry, 'not_deleted', hours=1)

    def _drop_old(self, entry):
        """The newer version is safe in both stores: the earlier one's copies go."""
        try:
            self._delete_copy(entry['old_copy'])
        except places.StoreError:
            self._undeleted(entry)
            return
        self.ledger.move(entry, rules.AWAY, old_copy='', old_sha256='', old_size=0, problem='')

    def _delete_copy(self, name):
        for store in self.stores if name else ():
            store.delete(name)

    # ---------- bytes ----------

    def _room(self, size):
        """Room for `size` bytes more on this server's own disk."""
        os.makedirs(self.spool, mode=0o700, exist_ok=True)
        if shutil.disk_usage(self.spool).free < size + ROOM_LEFT:
            raise NoRoom()

    def _slowly(self, source):
        """The bytes no faster than `speed` a second."""
        begun, done = self._tick(), 0
        for block in source:
            done += len(block)
            ahead = done / self.limits['speed'] - (self._tick() - begun)
            if ahead > 0.05:
                self._pause(ahead)
            yield block

    def _fingerprint(self, source):
        digest, size = hashlib.sha256(), 0
        for block in self._slowly(source):
            digest.update(block)
            size += len(block)
        return digest.hexdigest(), size

    def _same(self, adapter, entry, version):
        return self._fingerprint(adapter.read(entry['item'])) == (version['sha256'], version['size'])

    def _opened(self, store, entry):
        return self.sealer.open(entry['copy_name'], self._slowly(store.get(entry['copy_name'])))

    def _verify(self, store, entry):
        """Read the copy back from the store, open it and compare it with the original's SHA-256 and size."""
        digest, size = hashlib.sha256(), 0
        for block in self._opened(store, entry):
            digest.update(block)
            size += len(block)
        if (digest.hexdigest(), size) != (entry['sha256'], entry['size']):
            raise Mismatch(entry['copy_name'])

    def _right(self, store, entry):
        """Whether the store holds a right copy. A store that does not answer raises."""
        try:
            self._verify(store, entry)
            return True
        except (places.NoCopy, sealing.Damaged, Mismatch):
            return False

    # ---------- the sealed copy on its way (never the file in clear) ----------

    def _sealed(self, entry, source):
        """The file sealed into the spool; refused when its bytes are not the ones the entry names."""
        digest, read = hashlib.sha256(), [0]

        def counted():
            for block in self._slowly(source):
                digest.update(block)
                read[0] += len(block)
                if read[0] > entry['size']:
                    raise Changed('longer')
                yield block

        def whole():
            yield from self.sealer.seal(entry['copy_name'], counted())
            if (digest.hexdigest(), read[0]) != (entry['sha256'], entry['size']):
                raise Changed('other bytes')
        return self._spooled(whole(), entry)

    def _spooled(self, source, entry):
        return _Spooled(self.spool, source, sealing.sealed_size(entry['size']))

    def _clean_spool(self):
        """A copy left by a step that was cut off."""
        for name in os.listdir(self.spool) if os.path.isdir(self.spool) else ():
            if name.endswith(SPOOL_ENDING):
                os.unlink(os.path.join(self.spool, name))


WRONG = (sealing.Damaged, Mismatch, places.NoCopy)      # the store answered, and its copy is not the file


class NoRoom(Exception):
    """This server's own disk has no room for the copy on its way."""


class _Spooled:
    """The bytes of `source` in a file of the spool, open for reading; gone afterwards."""

    def __init__(self, folder, source, size):
        self.folder, self.source, self.size = folder, source, size

    def __enter__(self):
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        if shutil.disk_usage(self.folder).free < self.size + ROOM_LEFT:
            raise NoRoom()
        self.path = os.path.join(self.folder, secrets.token_hex(16) + SPOOL_ENDING)
        self.file = open(os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600), 'w+b')
        try:
            for block in self.source:
                self.file.write(block)
            if self.file.tell() != self.size:
                raise sealing.Damaged('size')
            self.file.seek(0)
            return self.file, self.size
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_):
        self.file.close()
        os.unlink(self.path)
