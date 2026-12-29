package com.example.erp.face

import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.SystemClock
import android.provider.Settings
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import android.util.Log
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.edit
import com.example.erp.app.Account
import com.example.erp.app.Look
import com.example.erp.app.MainButton
import com.example.erp.app.Notice
import com.example.erp.app.OutlineButton
import com.example.erp.app.Panel
import com.example.erp.app.Session
import com.example.erp.app.Status
import com.example.erp.app.StatusKind
import com.example.erp.core.Access
import com.example.erp.core.Door
import com.example.erp.core.FaceAddon
import com.example.erp.core.FaceNumbers
import com.example.erp.core.FacePage
import com.example.erp.core.FacePhone
import com.example.erp.core.FaceSet
import com.example.erp.core.HeldFaces
import com.example.erp.core.PhoneAnswer
import com.example.erp.core.Reply
import com.example.erp.core.Seal
import com.example.erp.core.Standing
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.ProviderException
import java.security.spec.ECGenParameterSpec
import java.security.spec.MGF1ParameterSpec
import java.security.spec.X509EncodedKeySpec
import java.util.UUID
import java.util.concurrent.Executors
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.spec.OAEPParameterSpec
import javax.crypto.spec.PSource
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject

/** This phone as the server last answered it: its record, its state and the server's limits, and when (phone's clock, for show only). */
class HeldPhone(val phone: String, val answer: PhoneAnswer, val answeredAtMs: Long)

/** The phone's face key (a seam: the secure chip in the app, a software key in the tests). */
interface FaceKey {
    /** A new key pair with [challenge] as its attestation challenge; its certificate chain, leaf first. [rsa]: never EC. */
    fun make(context: Context, challenge: ByteArray, rsa: Boolean): List<ByteArray>
    fun exists(): Boolean
    /** ECDH's shared secret with the server's one-time key (an EC key). */
    fun agree(ephemeral: ByteArray): ByteArray
    /** The content key, unwrapped with RSA-OAEP (an RSA key). */
    fun unwrap(wrapped: ByteArray): ByteArray
    fun delete()
}

/** The phone's clocks (a seam for the tests): the wall clock, the time since start, and which start this is. */
interface FaceClock {
    fun wall(context: Context): Long
    fun up(context: Context): Long
    /** The phone's start count (`Settings.Global.BOOT_COUNT`), or -1 when unknown. */
    fun boot(context: Context): Int
    /**
     * The network's own time (Android 13 and newer: `SystemClock.currentNetworkTimeClock`, the system's NTP time, not
     * the carrier's), or null before Android 13. Throws when none has come since the phone started (or the system
     * refuses): the caller takes any exception as "no trusted time". The switch for automatic time is never asked:
     * some sites' towers give a wrong time, so it is off on purpose there, and on it proves nothing.
     */
    fun networkNow(context: Context): Long?
}

/**
 * This phone's part of on-phone face attendance (P135; `core` FacePhone has the rules and their path table): the key
 * in the phone's secure hardware, the registration with its attestation, the state at every contact, and the faces of
 * the person's own sites (P159), opened with that key and kept sealed with the app's data key (the fingerprint) in the
 * no-backup folder. Who gets faces is the server's decision only.
 *
 * **For the offline marking (the next piece):** [faces] (the workers and their templates), [held] (the server's
 * `limits` and `phone_state`, never the app's own numbers), [markable] (no marking with nothing held, after a wipe,
 * while a wipe's last sync runs, past `wipe_after_days`, or while the time cannot be trusted after a restart: in each
 * of these [faces] gives nothing either, and for the days or the clock nothing is deleted, it is only locked (P4,
 * D1); a clock that is behind or ahead never deletes), [deviceId] (every `face_sync` sends it),
 * [standing] (`face_standing`), [wipe] (sign-out, a withdrawal, the server's order: also deletes what the next piece
 * registers in [onWipe], its waiting photos and entries; the time limit never does, see [lockIfTooOld]), and
 * [beforeRoleWipe] (G4: when the server says wipe, the outbox may send its last sync first), [wipeToken] and
 * [unlessWiped] (every write the outbox makes, so none lands after a wipe). The outbox's waiting captures are shown
 * only while [markable] says yes (P4: hidden past the days, as the faces), and are still sent at the next contact.
 */
// Holds only the application's context, which lives as long as the process.
@SuppressLint("StaticFieldLeak")
object PhoneFaces {
    private const val TAG = "PhoneFaces"
    private const val DIR = "face-phone"
    private const val PHONE = "phone.sealed"
    private const val FACES = "faces.sealed"
    // Plain, because they are needed while the app is locked and say nothing about a person: the install's own ID
    // (API.md: the same for the life of the installation), when the last answer came (the clock, the server's own time
    // of it, the time since start and which start), the days to the lock, and whether this phone's chip must use RSA.
    private const val PREFS = "face-phone"
    private const val DEVICE = "device_id"
    private const val ANSWERED = "answered_at"
    /** The answer's true time: the server's `server_now_utc`, else the network's time then; absent when neither came. */
    private const val ANCHOR = "answered_true"
    private const val ANSWERED_UP = "answered_up"
    private const val ANSWERED_BOOT = "answered_boot"
    private const val WIPE_DAYS = "wipe_after_days"
    private const val RSA_ONLY = "rsa_only"
    private const val SEEN = "seen_since_answer"
    private const val SEEN_BOOT = "seen_boot"
    private const val SEEN_UP = "seen_up"
    /** Committed first and cleared last by [wipe]: a wipe cut short (the app killed) is done again (N-1). */
    private const val WIPE_PENDING = "wipe_pending"
    /**
     * X8, X29: the true time ([ANCHOR]) of the answer to the last complete `face_sync`; the sync limit counts from it.
     * Plain, as [ANCHOR]: a time says nothing about a person.
     */
    private const val SYNCED = "synced_true"

    /** The person marks a team (a site's supervisor or engineer, not a project manager): only they close syncs. */
    private const val MARKS_TEAM = "marks_team"

    /**
     * S-c: a last-sync hook goes on while it reports progress at least every [hookQuietMs] (60 s), at most [hookCapMs]
     * (10 minutes) in all, so a slow site network does not lose a supervisor's waiting captures; then the wipe goes on.
     * Variables only for the tests.
     */
    internal var hookQuietMs = 60_000L
    internal var hookCapMs = 600_000L
    private val hooks = Executors.newCachedThreadPool()

    /** ponytail: 200 workers a page; 500 pages is 100,000 workers. A server that pages on beyond it is not trusted. */
    private const val MOST_PAGES = 500

    val now = MutableStateFlow(FilesNow(FilesNow.Kind.NONE, ""))
    private val worker = Executors.newSingleThreadExecutor()
    @Volatile private var running = false

    /** The key and the clocks: the phone's own; the tests put theirs here. */
    internal var key: FaceKey = ChipKey
    internal var clock: FaceClock = PhoneClock

    /**
     * Counts the wipes. A contact writes only while no wipe came since it began ([write], under the same lock as
     * [wipe]), so a download on its way can never put faces back after a wipe or a sign-out (second review, 2 Dec).
     */
    @Volatile private var wipes = 0
    @Volatile private var contactOf = -1

    /** For whom a call asked: [wipeToken] and the person when it began. */
    internal class Asked(val token: Int, val person: String?)

    /** The contact on its way asks for these ([contactNow]). */
    @Volatile private var contactFor = Asked(-1, null)

    /**
     * Matches an answer to its call by [Asked]: true only when both the count and the person differ. In every other case,
     * also when the person is not known, an order to delete is obeyed.
     */
    private fun unmatched(app: Context, asked: Asked): Boolean {
        if (asked.token == wipes || asked.person == null) return false
        val now = com.example.erp.app.OutboxStore.of(app).user() ?: return false
        return now != asked.person && !Account.samePerson(now, asked.person)
    }

    /**
     * The server's order to delete, for [asked]: false when it does not match ([unmatched]). Under the locks of
     * [FaceKit.withdraw], in its order, so the look and the delete are one step.
     * [more]: what else goes with this order, under the same locks.
     */
    private fun withdraw(app: Context, asked: Asked, more: () -> Unit = {}): Boolean {
        synchronized(FaceKit) {
            synchronized(this) {
                if (unmatched(app, asked)) return false
                FaceKit.withdraw(app)
                com.example.erp.app.PhoneReports.forget(app) // P331: the server's wipe order takes the phone reports too
                more()
            }
        }
        return true
    }

    /** N1: true while the last-sync hooks run before a wipe: nothing is marked from the faces meanwhile. */
    @Volatile private var wiping = false

    /** B1: a wipe a team sync's answer ordered, run on its own thread after that run (the tests wait for it). */
    @Volatile internal var wipeThread: Thread? = null

    /**
     * SF-4: the running time at the server's last answer, in memory only (never kept): a process cannot outlive a
     * restart of the phone, so while this is set the running time since it is trusted, whatever the start count says
     * (a phone whose count reads -1 would otherwise stay locked after every answer). Internal for the tests, which
     * play a new process by clearing it.
     */
    @Volatile internal var upAtAnswer: Long? = null

    /** Whether the answer's time was committed (a seam: the tests make it false, as a full storage does). */
    internal var committed: (Boolean) -> Boolean = { it }

    /** The line of the contact on its way (its sign-in), so a result of an earlier sign-in is never shown (S2). */
    @Volatile private var activeLine: FaceLine? = null

    /** A contact asked while one ran: it runs once more after it (a new sign-in meanwhile is never dropped, S2). */
    @Volatile private var again: Account? = null

    /**
     * What else goes at [wipe] (a sign-out, another person, a withdrawal, the server's order): the offline marking's
     * outbox registers here. Captures not yet sent are never wiped by the time limit, and never for the clock: both
     * only lock ([lockIfTooOld], [age]) and call no hook. Past the days they are not shown (gate: [markable]), and
     * are still sent at the next contact.
     *
     * A hook runs while the locks of the Account (a sign-out, an ended sign-in), of FaceKit and of this object are
     * held. It must take no lock that one of its own threads holds while that thread calls [unlessWiped] (which waits
     * for this object's lock): the two would wait for each other.
     */
    val onWipe: MutableList<(Context) -> Unit> = java.util.concurrent.CopyOnWriteArrayList()

    /** A last-sync hook (G4): [token] is [wipeToken] when it began; [progress] says it is still getting on. */
    fun interface LastSync {
        /**
         * [token]: [wipeToken] when the wait began; every write on the phone goes through [unlessWiped] with it.
         * [sameSignIn]: false once the person who was signed in has signed out (or another signed in): every send to
         * the server checks it first and sends nothing then. [progress]: the hook is still getting on (S-c).
         * Exceptions it throws are logged: their messages must never carry a name, an employee ID or a capture's details.
         */
        fun run(context: Context, token: Int, sameSignIn: () -> Boolean, progress: () -> Unit)
    }

    /**
     * G4 (owner, 1 Dec): the server's answer says wipe (`wipe: true` / `face_part: false`): each hook runs just before
     * the wipe, while the server answers, so the outbox can send its last `face_sync` (a removed supervisor's captures
     * taken before the removal are still accepted and go to the project manager). Each runs on its own thread with its
     * own error handling, as long as it reports progress at least every 60 s and at most 10 minutes in all (S-c); then
     * the wipe goes on whatever it did. Not run for a refusal code, a sign-out or the time limit (it only locks).
     *
     * **A hook may outlive the wipe** (it was stopped waiting, not stopped): every write it makes on the phone (the
     * outbox's file, a state) goes through [unlessWiped] with its token, so nothing it writes lands after the wipe.
     *
     * **For the outbox piece:** the state alone does not tell a removed phone (`face_phone_revoke`) from an ended role
     * (both answer `face_part: false`, `wipe: true`; a field that tells them apart is asked of the owner, 2 Dec). So the hook
     * first sends an empty `face_sync` batch (no captures, no attempts) and uploads the waiting captures only when that
     * is not refused `phone_revoked`; a removed phone uploads nothing.
     */
    val beforeRoleWipe: MutableList<LastSync> = java.util.concurrent.CopyOnWriteArrayList()

    /** S-b: the wipe count now; a writer that took it may write only while no wipe came since ([unlessWiped]). */
    fun wipeToken(): Int = wipes

    /** A wipe of the team's marks alone (TeamMarks.wipe): no writer that took an older token writes afterwards. */
    @Synchronized
    internal fun countWipe() {
        wipes++
    }

    /** S-b: [write] under the same lock as [wipe], only when no wipe came since [token] was taken; null otherwise. */
    @Synchronized
    fun <T> unlessWiped(token: Int, write: () -> T): T? = if (token == wipes) write() else null

    private fun prefs(context: Context) = context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private fun dir(context: Context) = File(context.applicationContext.noBackupFilesDir, DIR)

    /** The install's own identifier: 32 small hex letters, made once. */
    @Synchronized
    fun deviceId(context: Context): String = prefs(context).getString(DEVICE, null) ?: UUID.randomUUID().toString().replace("-", "").also { id ->
        prefs(context).edit(commit = true) { putString(DEVICE, id) }
    }

    // ---------- the sealed files ----------

    private fun write(context: Context, name: String, text: String) = write(context, name, text.toByteArray())

    @Synchronized
    private fun write(context: Context, name: String, plain: ByteArray) {
        if (contactOf != wipes) throw IOException("wiped while the contact ran")
        val dataKey = Session.withKey { it.copyOf() } ?: throw IOException("the app is locked")
        val sealed = try { Seal.seal(dataKey, name, plain) } finally { dataKey.fill(0) }
        val f = AtomicFile(File(dir(context).apply { mkdirs() }, name))
        val out = f.startWrite()
        try {
            out.write(sealed)
            f.finishWrite(out)
        } catch (e: IOException) {
            f.failWrite(out)
            throw e
        }
    }

    /** Null when there is nothing, the app is locked, or the file was not sealed with this key (then it is deleted). */
    private fun read(context: Context, name: String): String? = readBytes(context, name)?.let { String(it, Charsets.UTF_8) }

    /** [read], as the bytes that were sealed. */
    private fun readBytes(context: Context, name: String): ByteArray? {
        val f = AtomicFile(File(dir(context), name))
        if (!f.baseFile.exists()) return null
        val bytes = try { f.readFully() } catch (e: IOException) { Log.e(TAG, "$name unreadable", e); f.delete(); return null }
        val open = Session.withKey { k -> Seal.open(k, name, bytes) ?: ByteArray(0) } ?: return null
        if (open.isEmpty()) {
            Log.e(TAG, "$name not sealed with this key; deleted")
            f.delete()
            return null
        }
        return open
    }

    /** This phone as the server last answered it; null when it is not registered (or the app is locked). */
    @Synchronized // the same lock as keep and wipe: never a half-written answer, never numbers stored after a wipe
    fun held(context: Context): HeldPhone? {
        val o = read(context, PHONE)?.let { JSONObject(it) } ?: return null
        val fields = mapOf("phone_state" to o.optString("phone_state"), "limits" to o.optString("limits"))
        val answer = FacePhone.answer(fields, ::jsonOf) ?: return null
        FaceNumbers.stored = answer.limits // P310: the face engine's numbers come from this one stored copy
        return HeldPhone(o.getString("phone"), answer, prefs(context).getLong(ANSWERED, 0))
    }

    @Synchronized
    private fun keep(context: Context, phone: String, fields: Map<String, String?>, answer: PhoneAnswer) {
        write(context, PHONE, JSONObject().put("phone", phone).put("phone_state", fields["phone_state"]).put("limits", fields["limits"]).toString())
        // B2: the answer's true time is the server's own, else the network's; never the phone's clock (it may be wrong).
        val anchor = FacePhone.utcMs(answer.state.serverNowUtc) ?: networkNow(context)
        val up = clock.up(context)
        // The time seen starts anew with the answer (no seen start or running time: the answer's own count, see [age]),
        // in the same commit and under the same lock as every check ([usableAge], [lockIfTooOld]).
        val written = prefs(context).edit()
            .putLong(ANSWERED, clock.wall(context)).putLong(ANSWERED_UP, up).putInt(ANSWERED_BOOT, clock.boot(context))
            .apply { if (anchor != null) putLong(ANCHOR, anchor) else remove(ANCHOR) }
            .putInt(WIPE_DAYS, answer.state.wipeAfterDays).putLong(SEEN, 0).remove(SEEN_BOOT).remove(SEEN_UP)
            .commit()
        val timed = committed(written)
        // N-3, SF-2 (rule 7; owner, 6 Dec 2026): a storage failure deletes nothing. In this process the failed answer's
        // own time may still count (a failed commit keeps the new values in memory; it is the server's real answer),
        // though [upAtAnswer] is not set. After the app or the phone restarts, the time on storage counts: an older
        // answer's (its limit comes no later) or none (the faces give nothing: [usableAge]). So faces are never held
        // without the time limit's clock.
        if (!timed) throw IOException("the answer's time could not be kept")
        upAtAnswer = up
        FaceNumbers.stored = answer.limits // P310
    }

    /**
     * P19: the faces this phone may use; null when none (or the app is locked, or the file is damaged: then deleted),
     * and whenever [markable] would say no for the time: no answer kept, a wipe's last sync running, past
     * `wipe_after_days` (P4), or the time not trusted after a restart (D1): locked, nothing deleted. SF-3.
     *
     * Call it off the main thread: it reads and decrypts the held faces while holding this object's lock (the one
     * [keep] and [wipe] hold), so it may wait for a contact's write or a wipe.
     */
    @Synchronized
    fun faces(context: Context): FaceSet? = usableAge(context)?.let { heldFaces(context) }

    /** The faces as they are kept, whatever the clock. */
    private fun heldFaces(context: Context): FaceSet? {
        val bytes = readBytes(context, FACES) ?: return null
        // ponytail: an earlier build kept the faces as JSON text (it starts with "{"); still read once, so a phone
        // updated without signal keeps its faces until its next download writes the new format. Remove after the field test.
        @Suppress("UNCHECKED_CAST")
        val set = if (bytes.firstOrNull() == '{'.code.toByte()) {
            (jsonOf(String(bytes, Charsets.UTF_8)) as? Map<String, Any?>)?.let(FacePhone::content)?.let { FacePhone.apply(null, listOf(it)) }
        } else HeldFaces.decode(bytes)
        if (set == null) {
            Log.e(TAG, "the held faces could not be read; deleted")
            File(dir(context), FACES).delete()
        }
        return set
    }

    /**
     * The held set as plain numbers (core `HeldFaces`, cleanup 2.65 c, h): sealed and kept as every file here. ponytail:
     * still one file, so the whole set is in memory twice while it is sealed or opened; split it by worker if a phone of
     * every site still runs short.
     */
    private fun keepFaces(context: Context, set: FaceSet) = write(context, FACES, HeldFaces.encode(set))

    /**
     * [since]: the time since the last answer, proven or trusted. [locked]: why the faces are not usable now.
     * [startOver]: the answer's start of the phone is seen to be over (or was never known).
     */
    private class Age(val since: Long, val locked: String? = null, val startOver: Boolean = false)

    /** The network's own time, or null: any exception (none since the start, the system refuses) is "no trusted time". */
    private fun networkNow(context: Context): Long? = try {
        clock.networkNow(context)
    } catch (e: RuntimeException) {
        Log.i(TAG, "no network time: ${e.javaClass.simpleName}")
        null
    }

    /**
     * P4, P5: the time since the last answer, by what the phone can prove or trust (owner, 5 Dec 2026); null when no
     * answer is kept. The rule is [FacePhone.sinceAnswer]:
     * - The server's answer is the anchor: within the start of the phone it came in, the running time since it
     *   decides, whatever the clock and whatever the switch for automatic time.
     * - The same while the app keeps running since the answer ([upAtAnswer]), even when the start count is unknown
     *   (-1): a server answer always unlocks.
     * - After a restart (a start count of -1 counts as one in every new process; so does a count that does not fit
     *   the time last seen) and until the next answer of the server,
     *   only the network's own time counts as "now" ([FaceClock.networkNow], Android 13 and newer), measured against
     *   the answer's true time (the server's `server_now_utc`, else the network's time at the answer). The phone's
     *   clock is never asked, behind or ahead, nor the switch for automatic time.
     * - Without both the faces are locked, never deleted: [Age.locked] says the step, and [Age.since] is only the time
     *   proven (the time already seen plus the running time since), so the real limit still locks them (P4).
     * ponytail: no background job keeps the time seen while the app is closed (WorkManager is not in the app), and
     * the days a phone was switched off are proven only by the network's time or the server's next answer: until then
     * the faces stay locked, not deleted. Before Android 13 there is no network time to ask: locked after every
     * restart until the server answers.
     */
    private fun age(context: Context): Age? {
        val p = prefs(context)
        if (!p.contains(ANSWERED)) return null
        val upNow = clock.up(context)
        // SF-4: the server answered in this very process: the running time since then, whatever the start count.
        upAtAnswer?.let { if (upNow >= it) return Age(upNow - it) }
        val upThen = p.getLong(ANSWERED_UP, Long.MAX_VALUE)
        val bootThen = p.getInt(ANSWERED_BOOT, -1)
        val since = FacePhone.sinceAnswer(
            upThen, bootThen, upNow, clock.boot(context), p.getLong(SEEN, 0),
            // Nothing seen since the answer yet: the answer's own start and running time.
            seenBoot = if (p.contains(SEEN_BOOT)) p.getInt(SEEN_BOOT, -1) else bootThen,
            seenUp = if (p.contains(SEEN_UP)) p.getLong(SEEN_UP, 0) else upThen,
            anchorMs = if (p.contains(ANCHOR)) p.getLong(ANCHOR, 0) else null,
        ) { networkNow(context) }
        return Age(since.ms, CLOCK_LOCKED.takeIf { since.locked }, startOver = !since.oneStart)
    }

    private const val CLOCK_LOCKED = "Connect once after the restart to check the time for face matching. Marking by hand stays open."

    /**
     * Marking from the held faces may go on: faces are held, the phone did not have to wipe, the time since the last
     * answer can be trusted (P5, D1) and is less than `wipe_after_days` (P4). The sync limit is [syncFresh]'s (X8).
     *
     * Call it off the main thread: it reads and decrypts the held faces while holding this object's lock (the one
     * [keep] and [wipe] hold), so it may wait for a contact's write or a wipe.
     */
    @Synchronized
    fun markable(context: Context): Boolean {
        usableAge(context) ?: return false
        val h = held(context) ?: return false
        return !h.answer.state.mustWipe && heldFaces(context) != null
    }

    /**
     * X7, X27: the time since the last answer may be trusted now and is within `wipe_after_days`: the waiting team marks
     * may be shown (TeamMarks). Off the main thread, as [markable].
     */
    @Synchronized
    fun inTime(context: Context): Boolean = usableAge(context) != null

    /**
     * X6: now as a true time (the answer's true time plus the proven time since it), or null when it cannot be proven:
     * no answer kept, no true time of it, past `wipe_after_days`, or after a restart without the network's time. Never
     * the phone's clock. Off the main thread.
     */
    @Synchronized
    fun provenNowMs(context: Context): Long? {
        val age = usableAge(context) ?: return null
        val p = prefs(context)
        return if (p.contains(ANCHOR)) p.getLong(ANCHOR, 0) + age.since else null
    }

    /**
     * The server's clock now (its `time_zone`, by [provenNowMs]), for an offline capture's `clock_offset_s` (API.md
     * "A time"): a wrong phone clock never moves the capture's time. Null when either is not known.
     */
    fun serverNow(context: Context): java.time.LocalDateTime? {
        val now = provenNowMs(context) ?: return null
        val zone = held(context)?.answer?.state?.timeZone ?: return null
        return try {
            java.time.LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(now), java.time.ZoneId.of(zone))
        } catch (e: java.time.DateTimeException) {
            Log.e(TAG, "the server's time zone is not one")
            null
        }
    }

    /**
     * X8 (T26, the second fix of the plan): this phone completed a sync within `days_without_sync_stop`, by true times
     * only: the server's time of the last complete sync's answer against the proven now ([provenNowMs]). So the limit
     * survives a restart and a phone clock set back or ahead; a phone that cannot prove the time marks nobody.
     */
    @Synchronized
    fun syncFresh(context: Context): Boolean {
        val now = provenNowMs(context) ?: return false
        val p = prefs(context)
        if (!p.contains(SYNCED)) return false
        val days = held(context)?.answer?.limits?.daysWithoutSyncStop ?: return false
        return com.example.erp.core.FacePicks.synced(p.getLong(SYNCED, 0), now, days)
    }

    /**
     * The one check of [markable] and [faces] for the time: the age of the last answer when the held faces may be used
     * now; null when no answer is kept, while a wipe's last sync runs, past `wipe_after_days`, or locked. Its callers
     * hold the lock [keep] holds, so the time seen of an old answer is never written over a fresh answer's.
     */
    private fun usableAge(context: Context): Age? {
        if (wiping) return null
        val age = age(context) ?: return null
        if (FacePhone.contactTooOld(age.since, prefs(context).getInt(WIPE_DAYS, 1))) return null
        // The capture path asks this before every capture: the time seen is kept here too (B1), locked or not.
        noteSeen(context, age)
        return age.takeIf { it.locked == null }
    }

    /**
     * P3, P8, sign-out (never the time limit: it only locks, [lockIfTooOld]): everything face of this phone goes: the
     * faces, the registration, the key, what the next piece registered in [onWipe] (its waiting captures), and the
     * choice of RSA (the next person's chip is asked anew). Works while locked. A mark that a wipe is on its way is
     * committed first and, with the answer's time (the time limit's clock), removed last, so a wipe cut short is
     * done again (N-1). The downloaded face files are not this: a sign-out or another person deletes them too
     * (FaceKit.forget; MD, 2 Dec), a withdrawal keeps them.
     */
    @Synchronized
    fun wipe(context: Context, files: Boolean = false): Boolean {
        val app = context.applicationContext
        // N-1: the mark first, before anything is deleted; with [files] it says the face files go too (N5).
        if (!prefs(app).edit().putString(WIPE_PENDING, if (files) ALL else FACES_ONLY).commit()) Log.e(TAG, "the wipe mark could not be written; the wipe goes on")
        wipes++
        upAtAnswer = null
        FaceNumbers.stored = null // P310: back to the values fixed before, with every wipe
        if (files) FaceFiles.deleteAll(app)
        val folder = dir(app).deleteRecursively()
        val gone = deleteKey()
        val own = OwnFaceKeep.wipe(app) // P349: the person's own face copy goes on every path that wipes the faces
        // B2 (MD's rule): the team's unsent marks go only at a sign-out, another person or a key erase (the files go
        // too), never at a withdrawal (a bare 403, a second 401, the role's end).
        if (files) TeamMarks.wipe(app)
        for (more in onWipe) {
            // Each on its own: one failing hook never keeps the rest (or the wipe) from happening.
            try {
                more(app)
            } catch (e: Exception) {
                Log.e(TAG, "a wipe hook failed; the wipe goes on", e)
            }
        }
        // P349 review: a part that stayed keeps the mark, so the next start's check or contact deletes it ([redoWipe]). As a
        // wipe of the faces only: the team's marks and the files went above, and those made since are not this wipe's.
        val whole = folder && gone && own
        val end = prefs(app).edit().run { if (whole) remove(WIPE_PENDING) else putString(WIPE_PENDING, FACES_ONLY) }
        val done = end.remove(RSA_ONLY).remove(SEEN).remove(SEEN_BOOT).remove(SEEN_UP).remove(WIPE_DAYS).remove(SYNCED).remove(MARKS_TEAM)
            .remove(ANSWERED_UP).remove(ANSWERED_BOOT).remove(ANCHOR).remove(ANSWERED).commit()
        if (!done) Log.e(TAG, "the wipe's last step could not be written; it is done again at the next start")
        return done && whole // P323: false when the last step was not written, a folder stays (P349: the own face's too) or the key is still in the chip
    }

    private const val ALL = "all"
    private const val FACES_ONLY = "faces"
    /** An earlier build's drop of only the downloads (the time limit, storage full); no longer made. */
    private const val DOWNLOADED = "downloaded"

    /**
     * N-1, N5: a wipe that was cut short is done again, the face files too when it was a sign-out. An earlier build's
     * drop of the downloads cut short is not finished (nothing is deleted for the days or for storage: owner, 6 Dec
     * 2026): only its mark goes; a face key or registration it already took is made again at the next contact.
     */
    private fun redoWipe(app: Context) {
        when (prefs(app).getString(WIPE_PENDING, null)) {
            null -> Unit
            ALL -> wipe(app, files = true)
            // Not removed (storage full): only removed again at the next start, and still nothing deleted.
            DOWNLOADED -> prefs(app).edit(commit = true) { remove(WIPE_PENDING) }
            else -> wipe(app)
        }
    }

    /**
     * B1: the time seen since the answer, with the start and running time it was seen at; kept at every check.
     * SF-1: once a check saw that the answer's start of the phone is over, the answer's start count is forgotten
     * (-1), so a count set back later (adb) never reads as "the same start" again: locked until the network's time or
     * the server's next answer, check after check. An honest phone's count only grows, so nothing changes for it.
     */
    private fun noteSeen(context: Context, age: Age) {
        // Written in the background (apply), its result not checked: the capture path asks this before every capture.
        // A time not kept only makes the next check count less time seen.
        prefs(context).edit {
            putLong(SEEN, age.since); putInt(SEEN_BOOT, clock.boot(context)); putLong(SEEN_UP, clock.up(context))
            if (age.startOver) putInt(ANSWERED_BOOT, -1)
        }
    }

    /** False: the key is still in the chip, or the chip did not answer. */
    private fun deleteKey(): Boolean = try {
        key.delete()
        true
    } catch (e: GeneralSecurityException) {
        Log.e(TAG, "the face key could not be deleted", e)
        false
    } catch (e: IOException) {
        Log.e(TAG, "the face key could not be deleted", e)
        false
    }

    /**
     * S-4: registering again (`phone_not_registered`, a lost key, the switch to RSA): only the faces, the registration
     * and the key go. The outbox's waiting captures ([onWipe]) stay, so do the choice of RSA and the time limit's clock.
     * Refused when a wipe came since the contact began (N4); under the same lock as [wipe].
     */
    @Synchronized
    private fun dropRegistration(context: Context) {
        if (contactOf != wipes) throw IOException("wiped while the contact ran")
        File(dir(context), PHONE).delete()
        File(dir(context), FACES).delete()
        deleteKey()
    }

    /**
     * P4 (owner, 6 Dec 2026): past `wipe_after_days` without an answer the held faces are hidden and locked, never
     * deleted: [usableAge] gives nothing to match with or show until the server's next good answer ([keep]) starts the
     * time anew. True when past the limit. Called at every start of the app's screen (MainActivity, through
     * [checkAge]), whatever the sign-in, and before each contact; it needs no key and no signal. Only a proven or
     * trusted time counts: the running time (with the time seen before), or the network's time against the answer's
     * true time ([age]); the phone's clock never does. The time seen is kept, so the time proven grows over restarts.
     * Under [keep]'s lock, as every writer of the time seen.
     */
    @Synchronized
    internal fun lockIfTooOld(context: Context): Boolean {
        // Nothing answered yet (a new install, after a wipe): nothing to lock.
        val age = age(context) ?: return false
        noteSeen(context, age)
        return FacePhone.contactTooOld(age.since, prefs(context).getInt(WIPE_DAYS, 1))
    }

    /** [lockIfTooOld] off the main thread (it may also redo a wipe cut short). */
    fun checkAge(context: Context) {
        val app = context.applicationContext
        worker.execute { checkAgeNow(app) }
    }

    /** [checkAge]'s step on the calling thread, never throwing (the tests call it directly). */
    internal fun checkAgeNow(app: Context) {
        try {
            redoWipe(app)
            lockIfTooOld(app)
            sayLocked(app)
        } catch (e: RuntimeException) {
            Log.e(TAG, "the time limit check", e)
            said(FilesNow.Kind.STOPPED, "The phone could not check how old its faces are. It checks again at the next start.")
        }
    }

    /** P4, D1: while the faces are locked for the time the card says the cause and the step; past the days first. */
    private fun sayLocked(app: Context) {
        val age = age(app) ?: return
        val words = if (FacePhone.contactTooOld(age.since, prefs(app).getInt(WIPE_DAYS, 1))) OLD else age.locked
        words?.let { said(FilesNow.Kind.STOPPED, it) }
    }

    private const val OLD = "This phone has not been online for too long, so face matching is locked. Connect to the internet to open it again."
    private const val LOCKED = "The app locked, so the phone check stopped. Open the app with your fingerprint: it continues then."

    // ---------- the contact ----------

    /** What the card shows; nothing of a contact whose sign-in has changed meanwhile (S2). */
    private fun said(kind: FilesNow.Kind, words: String) = FilesNow(kind, words).also { if (activeLine?.sameSignIn?.invoke() != false) now.value = it }

    /**
     * At every start with a person whose role does face work, once the app is open: the time limit first, then the
     * phone's state (or its registration), then the faces, then the face files. Off the main thread; once at a time.
     * While locked nothing is registered or kept: the start after the fingerprint runs it (Account.start).
     */
    fun contact(context: Context, account: Account) {
        val app = context.applicationContext
        val line = FaceLine.of(account)
        synchronized(this) {
            if (running) {
                again = account
                return
            }
            running = true
        }
        worker.execute {
            try {
                contactNow(app, line)
            } finally {
                running = false
            }
            if (line.sameSignIn()) FaceFiles.start(app, line)
            val next = synchronized(this) { again.also { again = null } }
            // S-a: only while that person is signed in with face work (a new line binds it to that sign-in).
            if (next != null && (next.door as? Door.In)?.facts?.let(Access::faceWork) == true) contact(app, next)
        }
    }

    /** The contact's steps on the calling thread (the tests call it directly). */
    internal fun contactNow(app: Context, line: FaceLine) {
        activeLine = line
        try {
            redoWipe(app)
            if (lockIfTooOld(app)) said(FilesNow.Kind.STOPPED, OLD)
            if (!Session.isOpen) return
            synchronized(this) {
                contactOf = wipes
                contactFor = Asked(wipes, com.example.erp.app.OutboxStore.of(app).user())
            }
            if (phoneStep(app, line)) {
                facesStep(app, line)
                syncStep(app, line)
            }
            // Still locked and no connection (or the faces came, on a phone that cannot prove the time): the cause and
            // the step. A refusal or an unreadable answer keeps its own sentence (S2).
            if (now.value.words == FacePhone.NO_CONNECTION || now.value.kind == FilesNow.Kind.READY) sayLocked(app)
        } catch (e: OutOfMemoryError) {
            // ponytail: the held faces are one sealed file (cleanup 2.65 c); said, never a crash of the app.
            Log.e(TAG, "contact", e)
            said(FilesNow.Kind.STOPPED, "The faces of your sites are too many for this phone's memory. Ask your admin.")
        } catch (e: org.json.JSONException) {
            Log.e(TAG, "contact: ${e.javaClass.simpleName}")
            said(FilesNow.Kind.STOPPED, "The phone check could not be finished. It runs again at the next start.")
        } catch (e: IOException) {
            Log.e(TAG, "contact", e)
            said(FilesNow.Kind.STOPPED, if (!Session.isOpen) LOCKED else "This phone could not keep the faces (no space, or a wipe came meanwhile). It runs again at the next start.")
        } catch (e: GeneralSecurityException) {
            Log.e(TAG, "contact", e)
            said(FilesNow.Kind.STOPPED, "This phone's secure chip could not be used for the faces. Ask your admin.")
        } catch (e: RuntimeException) {
            Log.e(TAG, "contact: ${e.javaClass.simpleName}")
            said(FilesNow.Kind.STOPPED, "The phone check could not be finished. It runs again at the next start.")
        } finally {
            activeLine = null
        }
    }

    /** My team says, with signal, whether this person marks a team (X30, opus review 8 Dec); read by the closing sync. */
    fun marksTeam(context: Context, marks: Boolean) {
        val p = prefs(context)
        if (p.getBoolean(MARKS_TEAM, false) != marks) p.edit(commit = true) { putBoolean(MARKS_TEAM, marks) }
    }

    /** A team sync refused as a whole with a wipe code (P8): as any refusal of a phone call. */
    internal fun refusedFace(app: Context, reply: Reply.Answer, asked: Asked) = refused(app, reply, asked)

    /**
     * The phone's part of a team sync's answer (every answer to a phone carries it): kept, or a wipe (G4 first). True
     * when the phone may go on; false when it is not registered (any more) or the answer said wipe. [sameSignIn]: the
     * sign-in of the run that got the answer; the wipe's last sync sends only while it holds. [asked]: for whom it asked.
     */
    internal fun answered(app: Context, fields: Map<String, String?>, asked: Asked, sameSignIn: () -> Boolean): Boolean {
        // B1: the last sync's own answers say wipe too; they never start another one.
        if (wiping) return true
        if (unmatched(app, asked)) return false
        val phone = held(app)?.phone ?: return false
        return try {
            val answer = FacePhone.answer(fields, ::jsonOf)
            if (answer?.state?.mustWipe ?: FacePhone.saysWipe(fields, ::jsonOf)) {
                // B1: the wipe (its last sync first) runs once the run that got this answer has ended, so the last
                // sync sends every mark, this one too. One at a time.
                if (wipeThread?.isAlive != true) wipeThread = kotlin.concurrent.thread(name = "face-role-wipe") {
                    try {
                        taken(app, phone, fields, sameSignIn, asked)
                    } catch (e: Exception) {
                        Log.e(TAG, "the wipe a team sync's answer ordered failed (${e.javaClass.simpleName}); the next contact does it")
                    }
                }
                return false
            }
            taken(app, phone, fields, asked = asked)
        } catch (e: IOException) {
            // A wipe since the last contact, a locked app or full storage: the next contact keeps the phone's state.
            Log.e(TAG, "a team sync's phone state could not be kept", e)
            true
        } catch (e: org.json.JSONException) {
            Log.e(TAG, "a team sync's phone state could not be kept: ${e.javaClass.simpleName}")
            true
        }
    }

    /**
     * X6, X7: why the faces on this phone cannot be used without signal now, in the card's own words; null when they
     * can ([markable]). Off the main thread.
     */
    fun closedWords(context: Context): String? {
        if (markable(context)) return null
        val age = synchronized(this) { age(context) } ?: return NOT_HERE
        return if (FacePhone.contactTooOld(age.since, prefs(context).getInt(WIPE_DAYS, 1))) OLD else age.locked ?: NOT_HERE
    }

    private const val NOT_HERE = "The faces of your sites are not on this phone yet. Connect to the internet to get them."

    /** X8 on a phone that never sent its closing sync (a fresh install, or My team never opened with signal). */
    const val NEVER_SYNCED = "Open My team once with signal first, so this phone can mark without signal."

    /**
     * X8: why nobody can be marked without signal although the faces may be there; null when the last complete sync is
     * recent enough (or the days' own sentence applies: FacePicks.stopWords). Off the main thread.
     */
    fun stopWords(context: Context): String? {
        if (syncFresh(context)) return null
        return closedWords(context) ?: NEVER_SYNCED.takeIf { !prefs(context).contains(SYNCED) }
    }

    /** A refusal of a phone call: P8 wipes for `phone_revoked` and `face_part_not_granted`. */
    private fun refused(app: Context, reply: Reply.Answer, asked: Asked = contactFor) {
        if (unmatched(app, asked)) return
        val code = reply.fields["code"]
        if (FacePhone.wipeCode(code)) {
            // BG-1: a revoked phone uploads nothing in the background either (its marks stay sealed for the open app).
            if (!withdraw(app, asked) { com.example.erp.app.SendBox.removeMethod(app, com.example.erp.core.TeamOffline.SYNC) }) return
        }
        said(FilesNow.Kind.STOPPED, FacePhone.refusal(code))
    }

    /** True when the phone may download faces after this step. */
    private fun phoneStep(app: Context, line: FaceLine): Boolean {
        val device = deviceId(app)
        val held = held(app)
        if (held == null) return register(app, line, device)
        said(FilesNow.Kind.WORKING, "Checking this phone")
        if (!line.sameSignIn()) return false
        val reply = line.reader.call(FacePhone.STATUS, FacePhone.deviceArgs(device), UUID.randomUUID().toString())
        if (reply is Reply.NoConnection) return false.also { said(FilesNow.Kind.STOPPED, FacePhone.NO_CONNECTION) }
        if (reply is Reply.Unsafe) return false.also { said(FilesNow.Kind.STOPPED, reply.sentence) }
        reply as Reply.Answer
        if (reply.status !in 200..299) {
            // The server forgot this phone: register again now.
            if (reply.fields["code"] == "phone_not_registered") {
                dropRegistration(app)
                return register(app, line, device)
            }
            return false.also { refused(app, reply) }
        }
        return taken(app, held.phone, reply.fields)
    }

    /** A phone answer that may say wipe (P3, P2a): kept, or wiped. True when faces may come. */
    private fun taken(app: Context, phone: String, fields: Map<String, String?>, signIn: (() -> Boolean)? = null, asked: Asked = contactFor): Boolean {
        if (unmatched(app, asked)) return false
        val answer = FacePhone.answer(fields, ::jsonOf)
        if (answer == null || answer.state.mustWipe) {
            if (answer == null && !FacePhone.saysWipe(fields, ::jsonOf)) return false.also { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE) }
            // G4: the outbox may send its last sync first ([beforeRoleWipe]); the wipe follows whatever the hooks do.
            val token = wipeToken() // N3: one token for all the hooks
            // The sign-in of the run whose answer this is ([signIn], from a team sync), else of the contact on its way.
            val sameSignIn = signIn ?: activeLine?.sameSignIn ?: { true }
            wiping = true
            var done = false
            try {
                if (beforeRoleWipe.isNotEmpty()) said(FilesNow.Kind.WORKING, "Sending the last attendance captures before face work is removed from this phone")
                for (last in beforeRoleWipe) lastSync(app, last, token, sameSignIn)
            } finally {
                try {
                    done = withdraw(app, asked)
                } finally {
                    wiping = false
                }
            }
            return false.also { if (done) said(FilesNow.Kind.STOPPED, "Face work was removed from this phone. Its faces were deleted. Ask HR if this is wrong.") }
        }
        keep(app, phone, fields, answer)
        return true
    }

    /**
     * One [beforeRoleWipe] hook on its own thread, waited for while it reports progress (S-c); its failure is logged,
     * never kept. A hook stopped waiting for may still run: its writes go through [unlessWiped].
     */
    private fun lastSync(app: Context, hook: LastSync, token: Int, sameSignIn: () -> Boolean) {
        val began = System.nanoTime()
        val heard = java.util.concurrent.atomic.AtomicLong(began)
        val job = hooks.submit { hook.run(app, token, sameSignIn) { heard.set(System.nanoTime()) } }
        try {
            while (true) {
                val now = System.nanoTime()
                val quiet = hookQuietMs - (now - heard.get()) / 1_000_000
                val left = hookCapMs - (now - began) / 1_000_000
                if (quiet <= 0 || left <= 0) {
                    job.cancel(true)
                    Log.e(TAG, "a last-sync hook made no progress or took too long; the wipe goes on")
                    return
                }
                try {
                    job.get(minOf(quiet, left), java.util.concurrent.TimeUnit.MILLISECONDS)
                    return
                } catch (e: java.util.concurrent.TimeoutException) {
                    // Look again: it may have reported progress meanwhile.
                }
            }
        } catch (e: java.util.concurrent.ExecutionException) {
            // Only the cause's kind: a JSON error's message holds the server's text (b64, S3).
            Log.e(TAG, "a last-sync hook failed (${e.cause?.javaClass?.simpleName}); the wipe goes on")
        } catch (e: java.util.concurrent.CancellationException) {
            Log.e(TAG, "a last-sync hook was cancelled; the wipe goes on", e)
        } catch (e: InterruptedException) {
            job.cancel(true)
            Thread.currentThread().interrupt()
            Log.e(TAG, "interrupted while the last sync ran; the wipe goes on", e)
        }
    }

    private fun register(app: Context, line: FaceLine, device: String, retried: Boolean = false): Boolean {
        said(FilesNow.Kind.WORKING, "Registering this phone for face work")
        // S-a: never a registration for nobody, or for a sign-in that has ended.
        if (!line.sameSignIn()) return false
        val challenge = line.transport.call(FacePhone.CHALLENGE, FacePhone.deviceArgs(device), UUID.randomUUID().toString())
        if (challenge is Reply.NoConnection) return false.also { said(FilesNow.Kind.STOPPED, FacePhone.NO_CONNECTION) }
        if (challenge is Reply.Unsafe) return false.also { said(FilesNow.Kind.STOPPED, challenge.sentence) }
        challenge as Reply.Answer
        if (challenge.status !in 200..299) return false.also { refused(app, challenge) }
        val bytes = FacePhone.challenge(challenge.fields) ?: return false.also { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE) }
        // N5: the app locked meanwhile: no new key is made; the next opening goes on.
        if (!Session.isOpen) return false.also { said(FilesNow.Kind.STOPPED, LOCKED) }
        // S-a: the sign-in ended while the challenge was on its way: no key is made, nothing is registered.
        if (!line.sameSignIn()) return false
        val request = UUID.randomUUID().toString()
        val chain = key.make(app, bytes, rsa = prefs(app).getBoolean(RSA_ONLY, false))
        val args = FacePhone.registerArgs(device, chain, request) ?: return false.also { said(FilesNow.Kind.STOPPED, "This phone's secure chip gave no usable key. It cannot do face work. Ask your admin.") }
        // One request ID for this registration; a lost answer is sent once more with the same ID and content (P157).
        var reply = line.transport.call(FacePhone.REGISTER, args, request)
        if (reply is Reply.NoConnection && reply.sent) reply = line.transport.call(FacePhone.REGISTER, args, request)
        if (reply is Reply.NoConnection) return false.also { said(FilesNow.Kind.STOPPED, FacePhone.NO_CONNECTION) }
        if (reply is Reply.Unsafe) return false.also { said(FilesNow.Kind.STOPPED, reply.sentence) }
        reply as Reply.Answer
        if (reply.status !in 200..299) {
            // S3: the EC key cannot receive faces on this chip: once more with RSA.
            if (reply.fields["code"] == "phone_key_unsupported" && !retried && rsaFromNowOn(app)) return register(app, line, device, retried = true)
            return false.also { refused(app, reply) }
        }
        // A wipe in the answer counts first, even when the record's name is missing or damaged.
        if (FacePhone.saysWipe(reply.fields, ::jsonOf)) return taken(app, reply.fields["phone"].orEmpty(), reply.fields)
        val (phone, _) = FacePhone.registered(reply.fields, ::jsonOf) ?: return false.also { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE) }
        return taken(app, phone, reply.fields)
    }

    /** True when this phone was not yet on RSA only: from now on it is. */
    private fun rsaFromNowOn(app: Context): Boolean {
        if (prefs(app).getBoolean(RSA_ONLY, false)) return false
        prefs(app).edit(commit = true) { putBoolean(RSA_ONLY, true) }
        return true
    }

    /**
     * X13, X28, X29 (after the phone's state and the faces): the checking marks are asked `face_capture_states`; then,
     * when no mark of this phone waits to be sent, one empty `face_sync` with `complete: true` (a fresh request ID, not
     * kept) closes the sync, and its readable answer is the new start of the sync limit ([SYNCED]). Its answer carries
     * the phone's state as every answer to a phone does ([taken]: a wipe in it wipes). No connection or a refusal says
     * nothing on the card (the phone check's own line stays); `phone_revoked` and `face_part_not_granted` wipe (P8).
     */
    private fun syncStep(app: Context, line: FaceLine) {
        val phone = held(app)?.phone ?: return
        if (!Session.isOpen || !line.sameSignIn()) return
        TeamMarks.check(app, line, wipeToken(), provenNowMs(app) ?: return)
        if (TeamMarks.anyWaiting(app) || !line.sameSignIn()) return
        // Not for people who mark nobody (HR, admin: no face_sync calls used up), and not while a marking session
        // without signal is open: its failed checks must lie after the last complete sync (opus review, 8 Dec).
        if (!prefs(app).getBoolean(MARKS_TEAM, false) || TeamMarks.markingNow()) return
        val id = UUID.randomUUID().toString()
        val reply = line.transport.call(com.example.erp.core.TeamOffline.SYNC, com.example.erp.core.TeamOffline.emptySync(deviceId(app), id), id)
        if (reply !is Reply.Answer) return
        if (reply.status !in 200..299) {
            val code = reply.fields["code"]
            if (FacePhone.wipeCode(code)) refused(app, reply) else Log.i(TAG, "the closing sync was refused: $code")
            return
        }
        if (com.example.erp.core.TeamOffline.syncAnswer(reply.fields, ::jsonOf) == null && !FacePhone.saysWipe(reply.fields, ::jsonOf)) {
            Log.e(TAG, "the closing sync's answer could not be read")
            return
        }
        if (!taken(app, phone, reply.fields)) return
        synchronized(this) {
            val p = prefs(app)
            // Only with the answer's true time, and never after a wipe since the contact began. A write that fails keeps
            // the older time: the stop comes sooner, never later (the safe side).
            if (contactOf == wipes && p.contains(ANCHOR)) p.edit(commit = true) { putLong(SYNCED, p.getLong(ANCHOR, 0)) }
        }
    }

    /**
     * P11 to P17: every page, opened and checked, then applied at once. The server marks a version delivered when it
     * sends the last page, not when the phone keeps it; so a last page that came but was not kept drops the held faces
     * and the next download is a full one (`since` 0): a phone never keeps faces of a site the person left (second
     * review). A lost connection before the last page keeps what the phone held (the server delivered nothing).
     */
    private fun facesStep(app: Context, line: FaceLine, again: Boolean = false) {
        val phone = held(app)?.phone ?: return
        if (!key.exists()) {
            // The key is gone (a wipe raced, the chip was reset): register again with a new one.
            if (again) return
            dropRegistration(app)
            if (register(app, line, deviceId(app))) facesStep(app, line, again = true)
            return
        }
        val device = deviceId(app)
        val before = heldFaces(app)
        said(FilesNow.Kind.WORKING, "Getting the faces of your sites")
        val pages = mutableListOf<FacePage>()
        var after: String? = null
        var version: Long? = null
        // The server took the version as delivered: from here on the phone keeps it, or drops what it held.
        var served = false
        var kept = false
        try {
            while (true) {
                // N5: the app locked meanwhile: nothing more is asked; the next opening goes on.
                if (!Session.isOpen) { said(FilesNow.Kind.STOPPED, LOCKED); return }
                if (!line.sameSignIn()) return
                val reply = line.transport.call(FacePhone.DOWNLOAD, FacePhone.downloadArgs(device, before?.version ?: 0, after, version), UUID.randomUUID().toString())
                if (reply is Reply.NoConnection) { said(FilesNow.Kind.STOPPED, FacePhone.NO_CONNECTION); return }
                if (reply is Reply.Unsafe) { said(FilesNow.Kind.STOPPED, reply.sentence); return }
                reply as Reply.Answer
                if (reply.status !in 200..299) {
                    // "Register the phone again" (the server's sentence): the key cannot receive faces; RSA from now on.
                    if (reply.fields["code"] == "phone_key_unsupported" && !again && rsaFromNowOn(app)) {
                        dropRegistration(app)
                        if (register(app, line, device)) facesStep(app, line, again = true)
                        return
                    }
                    return refused(app, reply)
                }
                // P13: the phone state first: the short answer of a phone that must wipe has no page in it.
                if (!taken(app, phone, reply.fields)) { kept = true; return }
                val page = FacePhone.page(reply.fields, ::jsonOf) ?: run { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE); return }
                val envelope = page.envelope ?: run { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE); return }
                if (page.next == null) served = true
                val opened = FacePhone.open(envelope, FacePhone.aad(phone, page.version, after), key::agree, key::unwrap)
                @Suppress("UNCHECKED_CAST")
                val content = opened?.let { jsonOf(String(it, Charsets.UTF_8)) as? Map<String, Any?> }?.let(FacePhone::content)
                if (content == null || !FacePhone.fits(content, page, after, pages.firstOrNull())) { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE); return }
                pages += content
                val next = page.next ?: break
                if (!FacePhone.movesOn(after, next) || pages.size >= MOST_PAGES) { said(FilesNow.Kind.STOPPED, FacePhone.UNREADABLE); return }
                after = next
                version = page.version
            }
            val set = FacePhone.apply(before, pages)
            if (set == null) {
                // P17: another model, not a full download: the next download asks for everything.
                said(FilesNow.Kind.STOPPED, "The faces changed in the company system. They download again at the next start.")
                return
            }
            keepFaces(app, set)
            kept = true
            said(FilesNow.Kind.READY, "This phone holds the faces of ${set.workers.size} workers of your sites.")
        } finally {
            if (served && !kept) synchronized(this) { File(dir(app), FACES).delete() }
        }
    }

    /** P18: `face_standing` for one worker (off the main thread); null when there is no readable answer. */
    fun standing(account: Account, employee: String): Standing? {
        val reply = account.reader.call(FacePhone.STANDING, mapOf("employee" to employee), UUID.randomUUID().toString())
        return (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.let { FacePhone.standingAnswer(it.fields) }
    }
}

/** The phone's own clocks. */
internal object PhoneClock : FaceClock {
    override fun wall(context: Context) = System.currentTimeMillis()
    override fun up(context: Context) = SystemClock.elapsedRealtime()
    override fun boot(context: Context) = Settings.Global.getInt(context.contentResolver, Settings.Global.BOOT_COUNT, -1)
    override fun networkNow(context: Context): Long? =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) SystemClock.currentNetworkTimeClock().millis() else null
}

/** The face key in the phone's secure chip (Android keystore). */
internal object ChipKey : FaceKey {
    internal const val ALIAS = "face-phone"
    private const val TAG = "PhoneFaces"

    private fun store() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    /**
     * S3: EC P-256 for key agreement only on Android 12 and newer with KeyMint (`FEATURE_HARDWARE_KEYSTORE` 100) or a key
     * that is really in the chip (KeyInfo: trusted environment or StrongBox); otherwise RSA 2048 for OAEP with SHA-256.
     */
    override fun make(context: Context, challenge: ByteArray, rsa: Boolean): List<ByteArray> {
        val store = store()
        store.deleteEntry(ALIAS)
        if (!rsa && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && ec(context, challenge)) return store.getCertificateChain(ALIAS).map { it.encoded }
        store.deleteEntry(ALIAS)
        KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_RSA, "AndroidKeyStore").apply {
            initialize(
                KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_DECRYPT).setKeySize(2048)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_RSA_OAEP).setDigests(KeyProperties.DIGEST_SHA256)
                    .setAttestationChallenge(challenge).build(),
            )
        }.generateKeyPair()
        return store.getCertificateChain(ALIAS).map { it.encoded }
    }

    @androidx.annotation.RequiresApi(Build.VERSION_CODES.S)
    private fun ec(context: Context, challenge: ByteArray): Boolean {
        val pair = try {
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
                initialize(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_AGREE_KEY).setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1")).setAttestationChallenge(challenge).build())
            }.generateKeyPair()
        } catch (e: ProviderException) {
            // An older chip without key agreement: RSA instead.
            Log.i(TAG, "no EC key agreement on this chip", e)
            return false
        } catch (e: GeneralSecurityException) {
            Log.i(TAG, "no EC key agreement on this chip", e)
            return false
        }
        if (context.packageManager.hasSystemFeature(PackageManager.FEATURE_HARDWARE_KEYSTORE, 100)) return true
        val info = KeyFactory.getInstance(pair.private.algorithm, "AndroidKeyStore").getKeySpec(pair.private, KeyInfo::class.java)
        return info.securityLevel == KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT || info.securityLevel == KeyProperties.SECURITY_LEVEL_STRONGBOX
    }

    override fun exists() = store().containsAlias(ALIAS)

    private fun key(): PrivateKey = store().getKey(ALIAS, null) as? PrivateKey ?: throw GeneralSecurityException("the face key is gone")

    override fun agree(ephemeral: ByteArray): ByteArray = KeyAgreement.getInstance("ECDH", "AndroidKeyStore").apply {
        init(key())
        doPhase(KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(ephemeral)), true)
    }.generateSecret()

    override fun unwrap(wrapped: ByteArray): ByteArray = Cipher.getInstance("RSA/ECB/OAEPPadding").apply {
        init(Cipher.DECRYPT_MODE, key(), OAEPParameterSpec("SHA-256", "MGF1", MGF1ParameterSpec.SHA1, PSource.PSpecified.DEFAULT))
    }.doFinal(wrapped)

    override fun delete() {
        if (!com.example.erp.app.ChipKey.gone(ALIAS)) throw GeneralSecurityException("the face key is still in the chip")
    }
}

/**
 * The face work part of This phone, for whom the server's facts give face work (rule 5): the phone check and the face
 * files with their progress, the note on Wi-Fi and mobile data, and the one step the person may take.
 */
@Composable
fun FaceWorkCard() {
    val context = LocalContext.current
    val account = Account.of(context)
    val files by FaceFiles.now.collectAsState()
    val phone by PhoneFaces.now.collectAsState()
    Panel {
        Text("Face work on this phone", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        if (phone.words.isNotEmpty()) Status(kindOf(phone.kind), phone.words, report = true)
        val ready = remember(files.kind) { FaceFiles.ready(context) }
        val words = files.words.ifEmpty { if (ready) FaceAddon.READY else "The face files are not on this phone yet." }
        Status(kindOf(files.kind), words, report = true)
        if (files.total > 0 && files.kind != FilesNow.Kind.READY) {
            LinearProgressIndicator(progress = { (files.done.toFloat() / files.total).coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth())
        }
        if (!remember { FaceFiles.inApp(context) }) Notice(StatusKind.INFO, FaceAddon.WIFI_NOTE)
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            when {
                files.kind == FilesNow.Kind.ASK_DATA -> {
                    MainButton("Download on mobile data", { FaceFiles.start(context, FaceLine.of(account), mobileData = true) })
                    OutlineButton("Wait for Wi-Fi", { FaceFiles.now.value = files.copy(kind = FilesNow.Kind.NONE, words = "Waiting for Wi-Fi: the face files download at the next start on Wi-Fi.") })
                    if (phone.kind == FilesNow.Kind.STOPPED) OutlineButton("Try again", { PhoneFaces.contact(context, account) })
                }
                // Every stopped line has its tap, the phone check's too ("Connect to the internet to open it again").
                files.kind == FilesNow.Kind.STOPPED || phone.kind == FilesNow.Kind.STOPPED -> MainButton("Try again", { PhoneFaces.contact(context, account) })
            }
        }
    }
}

private fun kindOf(kind: FilesNow.Kind) = when (kind) {
    FilesNow.Kind.WORKING -> StatusKind.WAIT
    FilesNow.Kind.READY -> StatusKind.OK
    FilesNow.Kind.STOPPED -> StatusKind.BAD
    FilesNow.Kind.ASK_DATA -> StatusKind.WARN
    FilesNow.Kind.NONE -> StatusKind.INFO
}
