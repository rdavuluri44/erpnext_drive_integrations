package com.example.erp.face

import android.content.Context
import android.util.Log
import com.example.erp.app.OutboxStore
import com.example.erp.app.Session
import com.example.erp.core.CaptureAnswer
import com.example.erp.core.Pending
import com.example.erp.core.Settled
import com.example.erp.core.Transport
import com.example.erp.core.WholeSync
import com.example.erp.core.MarkRow
import com.example.erp.core.MarkState
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.Seal
import com.example.erp.core.TeamMark
import com.example.erp.core.TeamOffline
import java.io.File
import java.io.IOException
import java.util.UUID
import kotlinx.coroutines.flow.MutableStateFlow

/**
 * The team marks made without signal, on this phone (core `TeamOffline`, X rows): one sealed file per waiting mark
 * with exactly what its sync sends, the photo included (I3), and one sealed file of the rows that are checking or
 * still to be told. Both sealed with the app's data key (the fingerprint) and bound to their names, in the no-backup
 * folder. They go only at a sign-out, another person's sign-in, a key erase ([PhoneFaces.wipe] with the files) and
 * `no_access` (the outbox's [Sender.forget]); never at a withdrawal of the faces (a bare 403, a second 401, the role's
 * end: MD's rule). The time limit only hides a waiting mark (X7); it goes at its age limit when it is sent (X17). A
 * mark refused with `marks_final` (X32) is kept apart, never sent, and goes at its age limit on the outbox's trusted
 * clock, also after a withdrawal or past `wipe_after_days`. Nothing is readable while the app is locked
 * (X27). Every write goes through [PhoneFaces.unlessWiped] with the token taken before it, so nothing lands after a wipe.
 *
 * Sending is b35's outbox (one queue for the whole app): each waiting mark is one `Pending` there (C12) holding only
 * its `capture_id`; the outbox orders it, asks `request_status` before a resend, keeps it across restarts and lists
 * it at sign-out. [Sender] sends the exact kept bytes and reads the answer per capture. Here: keeping, reading, the
 * answers of a sync and of `face_capture_states`, and what My team shows.
 */
object TeamMarks {
    private const val TAG = "TeamMarks"
    private const val DIR = "team-marks"
    private const val ROWS = "rows"
    private const val SEALED = ".sealed"

    /**
     * X32 (TM-W1): a mark the server refused with `marks_final` is kept under this prefix with its age limit: never sent
     * again and not deleted by the refusal (a server's mistake must not cost real attendance); shown until OK, and gone
     * at its age limit ([finals]) or at the normal wipes.
     */
    private const val FINAL = "final-"

    /** The running time (ms) of the last failed check without signal; a session is open for [SESSION_MS] after it. */
    @Volatile
    internal var lastFailedCheck: Long? = null
    private const val SESSION_MS = 30 * 60_000L

    /** A failed check without signal was made now (X2): the closing sync waits ([markingNow]). */
    fun failedCheck() {
        lastFailedCheck = System.nanoTime() / 1_000_000
    }

    /**
     * A marking session without signal is open: its failed checks would be older than a complete sync sent now, so
     * the server would refuse them (`attempt_too_old`). ponytail: a fixed 30 minutes; tie it to the screen if needed.
     */
    fun markingNow(): Boolean = lastFailedCheck?.let { System.nanoTime() / 1_000_000 - it < SESSION_MS } == true

    /** Goes up with every change, so My team draws its rows again. */
    val changes = MutableStateFlow(0)

    /** Beside PhoneFaces' folder, not in it: a withdrawal of the faces keeps the team's unsent marks (B2). */
    private fun dir(context: Context) = File(context.applicationContext.noBackupFilesDir, DIR)

    /**
     * Every kept mark and row goes (sign-out, another person, a key erase, `no_access`). Under PhoneFaces' lock, and it
     * counts as a wipe there, so a send on its way writes no row or mark afterwards ([PhoneFaces.unlessWiped]).
     */
    fun wipe(context: Context) {
        synchronized(PhoneFaces) {
            PhoneFaces.countWipe()
            dir(context).deleteRecursively()
        }
        changes.value++
    }

    private fun file(context: Context, name: String) = File(dir(context), name + SEALED)

    /**
     * Sealed under "team-marks/<name>": a file moved to another name does not open. Written whole to a new file and
     * swapped in at once (as AppKey: `File.renameTo` refuses an existing target on some systems), so a stop half-way
     * leaves the old file whole.
     */
    private fun write(context: Context, name: String, text: String) {
        val key = Session.withKey { it.copyOf() } ?: throw IOException("the app is locked")
        val sealed = try { Seal.seal(key, "$DIR/$name", text.toByteArray()) } finally { key.fill(0) }
        dir(context).mkdirs()
        val f = file(context, name)
        val next = File(f.parentFile, f.name + ".new")
        try {
            java.io.FileOutputStream(next).use { out ->
                out.write(sealed)
                out.fd.sync()
            }
            java.nio.file.Files.move(next.toPath(), f.toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING, java.nio.file.StandardCopyOption.ATOMIC_MOVE)
        } catch (e: IOException) {
            next.delete()
            throw e
        }
    }

    /** The opened text; null when there is none, the app is locked, or it does not open ([damaged] is then called). */
    private fun read(context: Context, name: String, damaged: () -> Unit): String? {
        val f = file(context, name)
        if (!f.exists()) return null
        // A read that fails now (the storage busy) deletes nothing: it is read again next time.
        val bytes = try { f.readBytes() } catch (e: IOException) { Log.e(TAG, "a kept file could not be read now", e); return null }
        if (!Session.isOpen) return null
        val open = Session.withKey { Seal.open(it, "$DIR/$name", bytes) ?: ByteArray(0) } ?: return null
        if (open.isEmpty()) { damaged(); return null }
        return String(open, Charsets.UTF_8)
    }

    private fun names(context: Context): List<String> =
        dir(context).list().orEmpty().filter { it.endsWith(SEALED) }.map { it.removeSuffix(SEALED) }.filter { it != ROWS && !it.startsWith(FINAL) }.sorted()

    private fun finalNames(context: Context): List<String> =
        dir(context).list().orEmpty().filter { it.startsWith(FINAL) && it.endsWith(SEALED) }.map { it.removeSuffix(SEALED) }.sorted()

    /** P370: how many marks refused for good (X32) a sign-out would erase, OK'd or not; counted without opening them. */
    fun finalCount(context: Context): Int = finalNames(context).size

    /** X32: a final mark as kept: the mark and the age limit its outbox item had (null: the server's keep days). */
    private fun finalText(mark: TeamMark, limitMs: Long?): String =
        org.json.JSONObject().put("limit_ms", limitMs ?: org.json.JSONObject.NULL).put("mark", org.json.JSONObject(TeamOffline.text(mark))).toString()

    private fun finalOf(text: String): Pair<TeamMark, Long?>? = try {
        val o = org.json.JSONObject(text)
        TeamOffline.mark(jsonOf(o.getJSONObject("mark").toString()))?.let { it to (if (o.isNull("limit_ms")) null else o.getLong("limit_ms")) }
    } catch (e: org.json.JSONException) {
        null
    }

    /**
     * X32: the marks kept after a `marks_final` refusal; nothing while locked. Each goes at its age limit (its outbox
     * item's, at most [Requests.KEEP_DAYS]) judged on the outbox's clock (the server's offset of the last start answer,
     * trusted only while the phone's clock was neither changed nor restarted since), so a withdrawal or a long time
     * without contact never keeps it for good; an untrusted clock keeps it, hidden, until a start answer proves the time.
     * One that does not open goes too (X31). A seen mark whose final mark is gone goes with it.
     */
    private fun finals(context: Context, token: Int): List<TeamMark> {
        val now = OutboxStore.of(context).trustedNowMs()
        val names = finalNames(context)
        val kept = mutableListOf<TeamMark>()
        val gone = mutableListOf<String>()
        for (name in names) {
            var bad = false
            val text = read(context, name) { bad = true }
            val found = text?.let(::finalOf)
            when {
                bad || (text != null && found == null) -> gone += name.also { Log.e(TAG, "a mark that can't be sent could not be read; deleted") }
                found == null -> Unit
                now != null && TeamOffline.tooOld(found.first.takenAtMs, now, found.second) -> gone += name
                else -> kept += found.first
            }
        }
        val alive = (names - gone.toSet()).map { it.removePrefix(FINAL) }.toSet()
        try {
            PhoneFaces.unlessWiped(token) {
                for (name in gone) file(context, name).delete()
                val rows = storedRows(context)
                val next = rows.filterNot { it.words == TeamOffline.SEEN_FINAL && it.captureId !in alive }
                if (next.size != rows.size) write(context, ROWS, TeamOffline.rowsText(next))
            }
        } catch (e: IOException) {
            Log.e(TAG, "a seen mark could not be cleared now; it goes next time", e)
        }
        if (gone.isNotEmpty()) changes.value++
        return kept
    }

    /** True when any mark waits to be sent (no key needed): no complete sync is sent then (X29). */
    fun anyWaiting(context: Context): Boolean = names(context).isNotEmpty()

    /**
     * The rows that are checking or still to be told; nothing while locked. A row that cannot be read, or a list that
     * cannot, becomes a told row that says so (P370), the same one at every read, so the next write keeps it in its place
     * and it goes with OK. Aged from the proven time, else the phone's clock.
     */
    private fun storedRows(context: Context): List<MarkRow> {
        var bad = false
        val text = read(context, ROWS) { bad = true }
        val list = text?.let(::jsonOf) as? List<*>
        val lost = if (bad || (text != null && list == null)) listOf<Any?>(null) else list.orEmpty().filter { TeamOffline.rows(listOf(it)).isNullOrEmpty() }
        val rows = TeamOffline.rows(list).orEmpty()
        if (lost.isEmpty()) return rows
        Log.e(TAG, "${lost.size} kept row(s) could not be read")
        val now = PhoneFaces.provenNowMs(context) ?: System.currentTimeMillis()
        return rows + lost.mapIndexed { i, it ->
            MarkRow(UUID.nameUUIDFromBytes("$i $it".toByteArray()).toString(), ANYONE, "?", "?", TeamOffline.ANY_SITE, "?", java.time.LocalDate.ofEpochDay(0), now, MarkState.NOT_RECORDED, TeamOffline.RESULT_DAMAGED)
        }
    }

    /** P370: the person of a row that could not be read: whoever is signed in (another person's sign-in wipes everything). */
    private const val ANYONE = "?"

    /** The waiting marks, oldest first, and the names of the files that do not open (X31); nothing while locked. */
    private fun storedMarks(context: Context): Pair<List<TeamMark>, List<String>> {
        val damaged = mutableListOf<String>()
        val marks = names(context).mapNotNull { name ->
            var bad = false
            val text = read(context, name) { bad = true }
            val mark = text?.let { TeamOffline.mark(jsonOf(it)) }
            if (bad || (text != null && mark == null)) damaged += name
            mark
        }
        return marks.sortedBy { it.takenAtMs } to damaged
    }

    /**
     * One read of both, with a row for each damaged mark (X31), written when the token still holds. [user]: the person
     * signed in (another person's sign-in wipes everything, so every kept mark is theirs), else that of another mark.
     */
    private fun stored(context: Context, token: Int, user: String?): Pair<List<TeamMark>, List<MarkRow>> {
        val (marks, damaged) = storedMarks(context)
        var rows = storedRows(context)
        val who = user ?: marks.firstOrNull()?.user ?: rows.firstOrNull()?.user
        // X31: a damaged mark goes only once a row says so (traced without names), timed on the proven clock; while the
        // time cannot be proven it stays as it is and is looked at again next time.
        val now = if (damaged.isEmpty() || who == null) null else PhoneFaces.provenNowMs(context)
        if (now != null && who != null) {
            // Only its words are shown, on every site (ANY_SITE); the rest of a damaged mark is unknown.
            val told = rows + damaged.map {
                MarkRow(UUID.randomUUID().toString(), who, "?", "?", TeamOffline.ANY_SITE, "?", java.time.LocalDate.ofEpochDay(0), now, MarkState.NOT_RECORDED, TeamOffline.DAMAGED)
            }
            val done = PhoneFaces.unlessWiped(token) {
                try {
                    write(context, ROWS, TeamOffline.rowsText(told))
                } catch (e: IOException) {
                    // Looked at again next time; the damaged files stay until a row says so.
                    Log.e(TAG, "the row of a damaged mark could not be written", e)
                    return@unlessWiped false
                }
                for (name in damaged) file(context, name).delete()
                true
            } == true
            if (done) {
                Log.e(TAG, "${damaged.size} waiting mark(s) could not be read; deleted")
                rows = told
                changes.value++
            }
        }
        return marks to rows
    }

    /**
     * X1, X10: keeps [mark] sealed, unless the same worker, site, shift and day is already waiting or checking. True
     * when kept now; false when not (locked, a wipe since [token], the phone could not write it, or already there).
     */
    fun keep(context: Context, mark: TeamMark, token: Int, limitDays: Int): Boolean {
        val written = PhoneFaces.unlessWiped(token) {
            val (marks, rows) = stored(context, token, mark.user)
            if (marks.any { it.key == mark.key } || TeamOffline.open(rows, mark.key) != null) return@unlessWiped false
            try {
                write(context, mark.captureId, TeamOffline.text(mark))
            } catch (e: IOException) {
                Log.e(TAG, "a mark could not be kept", e)
                return@unlessWiped false
            }
            true
        } == true
        // The outbox item, after PhoneFaces' lock (the outbox's lock is never taken inside it): the order, the resend
        // rules and the sign-out list are the outbox's. Not kept: the file goes too (a stop between: [Sender.mend]).
        val store = OutboxStore.of(context)
        val next = item(mark, limitDays * TeamOffline.DAY)
        var kept = written && store.keep(next).also { if (!it) file(context, mark.captureId).delete() }
        // The marks were wiped in between (a deactivation, a sign-out; never a withdrawal, which keeps them): the
        // worker's name never stays in the outbox. The outbox's forget() wipes the marks first, so a file still here
        // means its item was kept before the outbox went.
        if (kept && !file(context, mark.captureId).exists()) {
            store.remove(next.id)
            kept = false
        }
        if (kept) changes.value++
        return kept
    }

    /**
     * What My team shows of [user]'s marks: the waiting ones first, then checking and told. Nothing while locked (X27),
     * past the days without an answer or while the clock is not proven (X7: hidden and locked, still sent at the next
     * contact), and nothing of another person (X23). Off the main thread: it opens every kept file.
     */
    fun shown(context: Context, user: String?): List<MarkRow> {
        if (user == null || !Session.isOpen || !PhoneFaces.inTime(context)) return emptyList()
        val token = PhoneFaces.wipeToken()
        val (marks, rows) = stored(context, token, user)
        // X32: a final mark's row until OK is pressed on it (its seen mark); the mark itself stays either way.
        val seen = rows.filter { it.words == TeamOffline.SEEN_FINAL }.map { it.captureId }.toSet()
        val finals = finals(context, token).filter { it.captureId !in seen }
            .map { TeamOffline.row(it).copy(state = MarkState.NOT_RECORDED, words = TeamOffline.finalWords(it.name)) }
        return (marks.map(TeamOffline::row) + rows.filter { it.words != TeamOffline.SEEN_FINAL } + finals).filter { it.user == user || it.user == ANYONE }
    }

    /**
     * The person read a told row: it goes. A waiting or checking row stays. A final mark's row (X32) is hidden by a seen
     * mark in the rows; the mark itself stays until its limits or a wipe.
     */
    fun dismiss(context: Context, captureId: String) {
        val token = PhoneFaces.wipeToken()
        try {
            PhoneFaces.unlessWiped(token) {
                val rows = storedRows(context)
                if (file(context, FINAL + captureId).exists()) {
                    val mark = read(context, FINAL + captureId) {}?.let(::finalOf)?.first ?: return@unlessWiped
                    if (rows.none { it.captureId == captureId && it.words == TeamOffline.SEEN_FINAL }) {
                        write(context, ROWS, TeamOffline.rowsText(rows + TeamOffline.row(mark).copy(state = MarkState.NOT_RECORDED, words = TeamOffline.SEEN_FINAL)))
                    }
                    return@unlessWiped
                }
                val next = rows.filterNot { it.captureId == captureId && !it.open }
                if (next.size != rows.size) write(context, ROWS, TeamOffline.rowsText(next))
            }
        } catch (e: IOException) {
            Log.e(TAG, "a told row could not be cleared now; it shows again", e)
        }
        changes.value++
    }

    /**
     * X12 to X16, X19, X20, X28: [answers] (of a sync or of `face_capture_states`) applied: a mark the server took
     * becomes a checking or told row and its file (the photo) goes; `limit_reached` keeps it with a new request ID.
     * [nowMs]: a true time (rows older than the server keeps requests go); null: none known, every row stays. Throws
     * [IOException] when the phone could not write (locked, full).
     */
    fun settle(context: Context, answers: List<CaptureAnswer>, token: Int, nowMs: Long?) {
        PhoneFaces.unlessWiped(token) {
            val (marks, rows) = stored(context, token, null)
            val applied = TeamOffline.apply(marks, rows, answers, nowMs) { UUID.randomUUID().toString() }
            // The rows first: a stop before the files go leaves a mark that is sent again and answered `repeated`.
            write(context, ROWS, TeamOffline.rowsText(applied.rows))
            val left = applied.waiting.associateBy { it.captureId }
            for (m in marks) {
                val now = left[m.captureId]
                if (now == null) file(context, m.captureId).delete()
                else if (now.requestId != m.requestId) write(context, m.captureId, TeamOffline.text(now))
            }
        }
        changes.value++
    }

    /**
     * X13, X14, X28: `face_capture_states` for the rows still checking (at most 100 at a time), then [settle]. Off the
     * main thread. Nothing changes without a readable answer.
     */
    fun check(context: Context, line: FaceLine, token: Int, nowMs: Long) {
        if (!Session.isOpen || !line.sameSignIn()) return
        val ids = storedRows(context).filter { it.state == MarkState.CHECKING }.map { it.captureId }.take(Requests.MOST_CAPTURES)
        val args = Requests.captureStatesArgs(ids) ?: return
        val reply = line.transport.call(Requests.CAPTURE_STATES, args, UUID.randomUUID().toString())
        if (reply !is Reply.Answer || reply.status !in 200..299) {
            Log.i(TAG, "face_capture_states: no answer to read (${(reply as? Reply.Answer)?.fields?.get("code")})")
            return
        }
        val answers = TeamOffline.states(reply.fields, ::jsonOf)
        if (answers == null) {
            Log.e(TAG, "face_capture_states: the answer could not be read")
            return
        }
        try {
            settle(context, answers, token, nowMs)
        } catch (e: IOException) {
            Log.e(TAG, "face_capture_states: the answer could not be kept now", e)
        }
    }

    private const val CAPTURE = "capture_id"

    /** A kept mark's outbox item (C12): only its capture ID; [limitMs]: how long it may wait (null: the server's keep days). */
    private fun item(mark: TeamMark, limitMs: Long?) = Pending(
        mark.requestId, TeamOffline.SYNC, mapOf(CAPTURE to mark.captureId), TeamOffline.what(mark.name), mark.key, mark.key, mark.user,
        System.currentTimeMillis(), limitMs = limitMs,
    )

    /**
     * The outbox's sender of team marks (C12): the kept bytes of one mark, sent as its `face_sync` (`complete: false`),
     * its answer read per capture (X12 to X21, TM-S2, TM-S3). Runs inside the outbox's run, off the main thread. Never
     * throws: a write that fails keeps the item (B3).
     */
    class Sender(private val context: Context) : OutboxStore.Sender {
        override fun send(item: Pending, writer: Transport): Settled = try {
            sendNow(item, writer)
        } catch (e: IOException) {
            Log.e(TAG, "a team mark could not be written on this phone now; it waits", e)
            Settled.Keep(stop = !Session.isOpen)
        }

        private fun sendNow(item: Pending, writer: Transport): Settled {
            if (!Session.isOpen) return Settled.Keep(stop = true)
            val token = PhoneFaces.wipeToken()
            val id = item.args[CAPTURE] ?: return Settled.Replaced(null)
            val mark = find(id, token, item.user) ?: return missing(id)
            // X17: too old by the true times only; a clock set ahead, or none proven, never deletes (the server judges).
            val now = PhoneFaces.provenNowMs(context)
            if (now != null && TeamOffline.tooOld(mark.takenAtMs, now, item.limitMs)) return gone(mark, token)
            // Sent under the item's ID: after `request_status` said answered, the server gives its first answer again.
            val reply = writer.call(TeamOffline.SYNC, TeamOffline.syncArgs(PhoneFaces.deviceId(context), mark.copy(requestId = item.id)), item.id)
            if (reply !is Reply.Answer) return Settled.Keep(stop = true)
            if (reply.status == 401 || reply.status in 300..399) return com.example.erp.core.Outbox.NOT_SIGNED_IN // OB5
            if (reply.status !in 200..299) {
                val code = reply.fields["code"]
                return when (TeamOffline.whole(reply.status, code, reply.fields[TeamOffline.MARKS_FINAL] == "true")) {
                    // A refusal for good of this mark (P8's codes): told, its photo deleted; the other items go on.
                    WholeSync.WIPE -> removed(mark, item, token).also { PhoneFaces.refusedFace(context, reply, PhoneFaces.Asked(token, item.user)) }
                    // X32 (TM-W1): `marks_final`: never tried again, told at once on the outbox, the mark itself kept.
                    WholeSync.FINAL -> final(mark, item, token).also { PhoneFaces.refusedFace(context, reply, PhoneFaces.Asked(token, item.user)) }
                    WholeSync.KEEP -> Settled.Keep(stop = false)
                    WholeSync.STOP -> Settled.Keep(stop = true)
                    WholeSync.NEW_ID -> again(mark, item, token).also { Log.e(TAG, "a team mark's request ID was refused: $code") }
                    WholeSync.DROP -> {
                        PhoneFaces.unlessWiped(token) {
                            write(context, ROWS, TeamOffline.rowsText(storedRows(context) + TeamOffline.dropped(mark, code, reply.fields["message"])))
                            file(context, mark.captureId).delete()
                        }
                        changes.value++
                        Settled.Replaced(null)
                    }
                }
            }
            // Nothing is decided from an answer that cannot be read: kept, and `request_status` is asked next time.
            val answer = TeamOffline.syncAnswer(reply.fields, ::jsonOf) ?: return Settled.Keep(stop = false).also { Log.e(TAG, "a team sync's answer could not be read") }
            // The captures' answers first, kept whatever the phone's part says; a wipe it orders runs after this run (B1).
            settle(context, answer.captures, token, PhoneFaces.provenNowMs(context))
            val who = item.user
            PhoneFaces.answered(context, reply.fields, PhoneFaces.Asked(token, who)) { OutboxStore.of(context).user() == who }
            // X19, X20: not named in the answer, or `limit_reached`: sent again with a new request ID, the same bytes.
            val left = find(mark.captureId, token, item.user) ?: return missing(mark.captureId)
            return if (left.requestId != item.id) Settled.Replaced(item.copy(id = left.requestId, tried = false)) else again(left, item, token)
        }

        /** The kept mark of [id]; null when it was not read (gone, locked, damaged or not readable now). */
        private fun find(id: String, token: Int, user: String): TeamMark? = stored(context, token, user).first.firstOrNull { it.captureId == id }

        /** B4: the item goes only when its file is gone (settled, wiped, or damaged and told); else it waits. */
        private fun missing(id: String): Settled = if (file(context, id).exists()) Settled.Keep(stop = !Session.isOpen) else Settled.Replaced(null)

        /** X17: too old to send: its file goes, and its row says who records the day (nothing kept past the limits). */
        private fun gone(mark: TeamMark, token: Int): Settled = told(mark, token, TeamOffline.tooOldWords(mark.name))

        /**
         * The server refused the mark with a wipe code (`phone_revoked`, `face_part_not_granted`): refused for good, its
         * photo deleted, told on the outbox's bar (My team shows no rows once the faces went: no true time is left).
         * Only the server's code decides; a phone without its registration sends and is answered. A wipe since
         * [token]: nothing is told (the wipe took the mark).
         */
        private fun removed(mark: TeamMark, item: Pending, token: Int): Settled {
            val done = PhoneFaces.unlessWiped(token) { file(context, mark.captureId).delete(); true } == true
            if (!done) return Settled.Keep(stop = false)
            changes.value++
            return Settled.Done(com.example.erp.core.Told(item.id, TeamOffline.removedWords(mark.name), ok = false))
        }

        /**
         * X32: kept whole under [FINAL] (the new file first, then the waiting one goes), so nothing sends or re-makes its
         * outbox item ([mend]) and no complete sync waits for it; its row and the outbox say it can't be sent. A write
         * that fails keeps it waiting as it was.
         */
        private fun final(mark: TeamMark, item: Pending, token: Int): Settled {
            val done = PhoneFaces.unlessWiped(token) {
                write(context, FINAL + mark.captureId, finalText(mark, item.limitMs))
                file(context, mark.captureId).delete()
                true
            } == true
            if (!done) return Settled.Keep(stop = false)
            changes.value++
            return Settled.Done(com.example.erp.core.Told(item.id, TeamOffline.finalWords(mark.name), ok = false))
        }

        /** The mark is not recorded: its row says [words], its file goes, its item goes untold. */
        private fun told(mark: TeamMark, token: Int, words: String): Settled {
            PhoneFaces.unlessWiped(token) {
                write(context, ROWS, TeamOffline.rowsText(storedRows(context) + TeamOffline.row(mark).copy(state = MarkState.NOT_RECORDED, words = words)))
                file(context, mark.captureId).delete()
            }
            changes.value++
            return Settled.Replaced(null)
        }

        /** The same mark under a new request ID (its kept file rewritten first), for the outbox to send later. */
        private fun again(mark: TeamMark, item: Pending, token: Int): Settled {
            val next = TeamOffline.again(mark, UUID.randomUUID().toString())
            val done = PhoneFaces.unlessWiped(token) { write(context, mark.captureId, TeamOffline.text(next)); true } == true
            return if (done) Settled.Replaced(item.copy(id = next.requestId, tried = false)) else Settled.Replaced(null)
        }

        /**
         * B4: a kept mark without its outbox item (a stop between the two writes) gets it again, so it is sent or aged
         * out; the halves of a write cut short go. Nothing while locked or signed out.
         */
        override fun mend() {
            try {
                // Under PhoneFaces' lock: a write on its way holds it, so only the halves of a write cut short go.
                synchronized(PhoneFaces) { dir(context).listFiles()?.filter { it.name.endsWith("$SEALED.new") }?.forEach { it.delete() } }
                val store = OutboxStore.of(context)
                val me = store.user() ?: return
                if (!Session.isOpen) return
                // X32: the final marks past their limits go, also when nobody opens My team.
                finals(context, PhoneFaces.wipeToken())
                val have = store.waiting.filter { it.method == TeamOffline.SYNC }.mapNotNull { it.args[CAPTURE] }.toSet()
                val limitMs = PhoneFaces.held(context)?.answer?.limits?.let { TeamOffline.ageLimitDays(it) * TeamOffline.DAY }
                for (m in stored(context, PhoneFaces.wipeToken(), me).first) {
                    if (m.captureId in have || m.user != me) continue
                    if (store.keep(item(m, limitMs))) Log.i(TAG, "a kept mark was given its outbox item again")
                    else Log.e(TAG, "a kept mark's outbox item could not be made again")
                }
            } catch (e: IOException) {
                Log.e(TAG, "the kept marks could not be checked now", e)
            }
        }

        /** `no_access`: the outbox went, so the marks go too (counted with it). */
        override fun forget() = wipe(context)

        /**
         * BG-1 (MD, 11 Dec 2026): the sync this mark's item sends (its photos included), for the job's copy while it
         * waits; aged from the mark's proven time ([PhoneFaces.provenNowMs]). Read with the app open. Null when the mark
         * or the proven time cannot be read now: no copy, the open app sends it.
         */
        override fun sendCopy(item: Pending): Pending? = try {
            val proven = PhoneFaces.provenNowMs(context)
            val mark = item.args[CAPTURE]?.let { find(it, PhoneFaces.wipeToken(), item.user) }
            if (proven == null || mark == null) null
            else item.copy(
                args = TeamOffline.syncArgs(PhoneFaces.deviceId(context), mark.copy(requestId = item.id)),
                madeAt = mark.takenAtMs, mark = OutboxStore.of(context).phoneClock().copy(wallMs = proven),
            )
        } catch (e: IOException) {
            Log.e(TAG, "a team mark could not be read for its send copy; the open app sends it", e)
            null
        }
    }

    /**
     * G4 (X24): before a wipe the server ordered (the role ended), an empty probe first; the waiting marks go up only
     * when it is not refused `phone_revoked`, so a removed phone uploads nothing.
     */
    fun lastSync(context: Context, writer: Transport, reader: Transport, tracer: com.example.erp.core.Tracer, sameSignIn: () -> Boolean, progress: () -> Unit) {
        if (!sameSignIn() || !anyWaiting(context)) return
        val id = UUID.randomUUID().toString()
        val probe = writer.call(TeamOffline.SYNC, TeamOffline.emptySync(PhoneFaces.deviceId(context), id) + ("complete" to "false"), id)
        progress()
        if (!TeamOffline.uploadBeforeWipe((probe as? Reply.Answer)?.fields?.get("code")) || !sameSignIn()) return
        // B1: a run on its way (the one whose answer ordered this wipe) is waited for, then every mark goes up.
        OutboxStore.of(context).flush(writer, reader, tracer, progress = progress, wait = true)
    }

    /**
     * X1-X4: the faces held on this phone for the face check without signal, with the server's limits and the
     * strangers of the face files (none loaded: nobody is recognised, Rules C6); null when no faces may be used now.
     */
    fun heldMatch(context: Context): com.example.erp.core.HeldMatch? {
        val set = PhoneFaces.faces(context) ?: return null
        val limits = PhoneFaces.held(context)?.answer?.limits ?: return null
        val strangers = FaceKit.engine?.strangers?.aura?.toList().orEmpty()
        return com.example.erp.core.HeldMatch(set.workers.mapValues { it.value.templates }, strangers, limits, set.modelId, set.standing)
    }

    /**
     * X1, X9, X10, X17: one mark made without signal, frozen with the proven time and kept; the sentence to show.
     * Off the main thread.
     */
    fun keepOffline(context: Context, user: String, m: com.example.erp.app.OfflineMark): Pair<Boolean, String> {
        val name = m.worker.employeeName
        val limits = PhoneFaces.held(context)?.answer?.limits
        val set = PhoneFaces.faces(context)
        val serverNow = PhoneFaces.serverNow(context)
        val now = PhoneFaces.provenNowMs(context)
        if (limits == null || set == null || serverNow == null || now == null) return false to (PhoneFaces.closedWords(context) ?: TeamOffline.NOT_KEPT)
        if (!PhoneFaces.syncFresh(context)) return false to (PhoneFaces.stopWords(context) ?: com.example.erp.core.FacePicks.stopWords(limits.daysWithoutSyncStop))
        val mark = TeamOffline.freeze(
            UUID.randomUUID().toString(), UUID.randomUUID().toString(), user, m.worker.employee, name, m.site, m.shift, m.photo, m.place,
            java.time.LocalDateTime.now(), serverNow, now, m.mark, m.failedAt, set.modelId,
        ) ?: return false to TeamOffline.NOT_KEPT
        if (shown(context, user).any { it.open && it.key == mark.key }) return false to TeamOffline.alreadyWords(name)
        return if (keep(context, mark, PhoneFaces.wipeToken(), TeamOffline.ageLimitDays(limits))) true to TeamOffline.keptWords(name, mark.handMark) else false to TeamOffline.NOT_KEPT
    }
}
