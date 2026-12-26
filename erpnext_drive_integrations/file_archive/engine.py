"""The archive's engine (P397): moves, brings back, checks and deletes. Without Frappe.

The one rule behind every step: **an original goes only when two copies in two places have just been read back and were
the same as the original, byte for byte.** Whatever goes wrong before that leaves the original where it is.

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
from datetime import timedelta

from erpnext_drive_integrations.file_archive import rules, sealing, stores as places
from erpnext_drive_integrations.file_archive.kinds import Busy, Changed, Gone

SPOOL_ENDING = '.sealed'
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
    mended: list = field(default_factory=list)       # entries whose one bad copy was made anew
    single: list = field(default_factory=list)       # entries with one good copy only, for now
    stores: list = field(default_factory=list)       # (0 or 1, code) of a store that cannot be used
    finished: bool = True       # nothing was left for want of time or of the night's GB


class Mismatch(Exception):
    """A copy opens, but is not the file."""


class Engine:
    def __init__(self, ledger, kinds, stores, store_ids, sealer, spool, limits, clock, stop=lambda: False,
                 pause=time.sleep, tick=time.monotonic):
        """`limits`: {after_days, back_days, check_days, step_bytes, speed}. `stop()` true: begin nothing new."""
        self.ledger, self.kinds, self.sealer = ledger, kinds, sealer
        self.stores, self.store_ids = stores, store_ids
        self.spool, self.limits, self.clock, self.stop = spool, limits, clock, stop
        self._pause, self._tick = pause, tick
        self.report = Report()

    # ---------- the step ----------

    def step(self, moving=(), asked_only=False):
        """One bounded piece of work: what was asked for first, then deletions, then what was cut off, then new moves for
        the kinds in `moving`, then the way back, then the regular check of old copies. `asked_only` (outside the quiet
        hours): only files whose 24 hours are running out."""
        self._clean_spool()
        self.usable = [self._usable(index) for index in (0, 1)]
        both = all(self.usable) and self._apart()
        if any(self.usable):
            for entry in self.ledger.asked(urgent=asked_only):      # not held back by the night's GB: 24 hours are promised
                if self._over():
                    return self.report
                self._bring_back(entry)
        if asked_only or not both:
            return self.report
        for entry in self.ledger.in_state(rules.DELETING):
            if self._over():
                return self.report
            self._delete(entry)
        for entry in self.ledger.in_state(rules.COPYING, rules.LEAVING):
            if not self._time():
                return self.report
            self._move(entry)
        for kind in moving:
            self._move_old(kind)
        for entry in self.ledger.back_over(self.clock()):
            if not self._time():
                return self.report
            self._move(entry)
        for entry in self.ledger.unchecked(self.clock() - timedelta(days=self.limits['check_days'])):
            if not self._time():
                return self.report
            self._check(entry)
        return self.report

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
            if not self.store_ids[index]:
                raise places.StoreMissing('not set up')
            if self.stores[index].mark() != self.store_ids[index]:
                raise places.StoreMissing('another store')
            return True
        except places.StoreError:
            self.report.stores.append((index, 'store_missing'))
            return False

    def _apart(self):
        try:
            places.ready(self.stores, self.store_ids)
            return True
        except (places.SamePlace, places.StoreError) as error:
            self.report.stores.append((1, 'same_place' if isinstance(error, places.SamePlace) else 'store_missing'))
            return False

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
                # The step was cut off after the original had gone. It can only have gone from LEAVING.
                if entry['state'] == rules.LEAVING:
                    adapter.leave_entry(entry['item'], entry['sha256'], entry['size'])      # its own mark may be missing
                    self.ledger.move(entry, rules.AWAY, away_at=self.clock())
                else:       # taken away by something else: no "nothing was lost" for this one
                    self._undelivered(entry, 'original_missing', False)
                return
            digest, size = self._fingerprint(adapter.read(entry['item']))
            if (digest, size) != (entry['sha256'], entry['size']):
                if entry['sha256']:         # another version than the copies hold: those are worth nothing now
                    self._drop_copies(entry)
                if not self.ledger.move(entry, rules.COPYING, copy_name=secrets.token_hex(16), sha256=digest, size=size):
                    return
            elif entry['state'] == rules.LEAVING and not self.ledger.move(entry, rules.COPYING):
                return
            self._make_copies(entry, adapter)
            self._leave(entry, adapter, file)
        except Gone:
            return          # deleted while we worked: its own rule has told us or the regular check finds it
        except (Busy, Changed):
            self.report.waiting += 1
            self.ledger.later(entry, 'in_use')
        except places.StoreFull:
            self._unmoved(entry, 'store_full')
        except places.StoreMissing:
            self._unmoved(entry, 'store_missing')
        except places.StoreError:
            self._unmoved(entry, 'store_error')
        except (sealing.Damaged, sealing.NoKey, Mismatch):
            self._unmoved(entry, 'copy_wrong')
        except NoRoom:
            self._unmoved(entry, 'no_room_here')
        except Exception as error:  # noqa: BLE001 - one bad file never stops the others; the original is still there
            self._unmoved(entry, f'failed_{type(error).__name__}'[:40])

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

    def _leave(self, entry, adapter, file):
        """The original goes. Asked for again just before: the adapter removes only the exact bytes the copies hold."""
        if not self.ledger.move(entry, rules.LEAVING, checked_at=self.clock()):
            return
        adapter.leave_entry(entry['item'], entry['sha256'], entry['size'])
        self.report.moved += 1
        self.report.bytes += entry['size']
        self.ledger.move(entry, rules.AWAY, away_at=self.clock(), here_until=None, problem='')

    def _unmoved(self, entry, code):
        self.report.unmoved.append((entry['name'], code))
        self.ledger.later(entry, code)

    # ---------- back ----------

    def _bring_back(self, entry):
        """From AWAY or RETURNING to HERE. Either store will do; a bad copy is made anew from the good one."""
        adapter = self.kinds.get(entry['kind'])
        if adapter is None:
            return
        try:
            file = adapter.look(entry['item'])
            if file is None:
                self.ledger.move(entry, rules.DELETING)
                return
            if file['here'] and self._same(adapter, entry):     # cut off after it was put back, or it never left
                # Its own mark may be missing; given its own bytes, so that no store is needed for it.
                adapter.put_back(entry['item'], adapter.read(entry['item']), entry['sha256'], entry['size'])
                self._here(entry)
                return
            if not self.ledger.move(entry, rules.RETURNING):
                return
            good, why = None, []
            for index, store in enumerate(self.stores):
                if not self.usable[index]:      # an empty folder where the share was: it has not answered
                    why.append(places.StoreMissing('not ours'))
                    continue
                try:
                    self._verify(store, entry)      # the whole copy first: half a file is never put in its place
                    good = index
                    break
                except (sealing.Damaged, sealing.NoKey, Mismatch, places.StoreError) as error:
                    why.append(error)
            if good is None:
                # Nothing is given up while a store merely does not answer. Both answered and neither copy is right:
                # the person is told that it could not be brought back.
                lost = all(isinstance(e, (sealing.Damaged, Mismatch, places.NoCopy)) for e in why)
                self._undelivered(entry, 'both_copies_wrong' if lost else 'store_missing', lost)
                return
            adapter.put_back(entry['item'], self._opened(self.stores[good], entry), entry['sha256'], entry['size'])
            if not self._same(adapter, entry):
                self._undelivered(entry, 'put_back_wrong', False)
                return
            self._here(entry)
            if why and isinstance(why[0], (sealing.Damaged, Mismatch, places.NoCopy)):
                self._mend(entry, self.stores[0], self.stores[1])
        except Gone:
            return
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
            if adapter.look(entry['item']) is None:
                self.ledger.move(entry, rules.DELETING)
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
            self.ledger.checked(entry, self.clock())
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
            self.ledger.checked(entry, self.clock() - timedelta(days=36500))     # the next night's check begins with it
            self.ledger.later(entry, 'one_copy_only')
            return False

    def _delete(self, entry):
        try:
            self._drop_copies(entry)
        except places.StoreError:
            self.ledger.later(entry, 'not_deleted')
            return
        if self.ledger.move(entry, rules.DELETED, file_name='', problem=''):
            self.report.deleted += 1

    def _drop_copies(self, entry):
        for store in self.stores:
            store.delete(entry['copy_name'])

    # ---------- bytes ----------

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

    def _same(self, adapter, entry):
        return self._fingerprint(adapter.read(entry['item'])) == (entry['sha256'], entry['size'])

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
