package com.example.erp.face

import android.annotation.SuppressLint
import android.content.Context
import android.util.AtomicFile
import android.util.Log
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.core.content.edit
import com.example.erp.app.Account
import com.example.erp.app.Look
import com.example.erp.app.MainButton
import com.example.erp.app.Notice
import com.example.erp.app.OutlineButton
import com.example.erp.app.Panel
import com.example.erp.app.R
import com.example.erp.app.Safe
import com.example.erp.app.Session
import com.example.erp.app.StatusKind
import com.example.erp.core.Door
import com.example.erp.core.FacePhone
import com.example.erp.core.OwnFace
import com.example.erp.core.Reply
import com.example.erp.core.Seal
import java.io.File
import java.io.IOException
import java.util.UUID
import java.util.concurrent.Executors
import kotlinx.coroutines.flow.MutableStateFlow

/**
 * P349: the signed-in person's own registered face, kept on their phone for the check-in hint only (core [OwnFace],
 * rows OF1-OF16). Sealed with the app's data key (the fingerprint) in the no-backup folder, as [PhoneFaces] keeps the
 * markers' faces; no key, lock or clock of the app is changed.
 *
 * Fetched only when the server offers it (`own_face` in bootstrap) and the person said yes on the consent card. A yes
 * also brings the face files (the P324 model download, [FaceFiles]) to a phone without face work, Wi-Fi only; the hint
 * needs them, since without them no reading of the selfie exists (owner, 21 Dec: every phone that shows the hint
 * downloads the model once). Deleted at every [PhoneFaces.wipe] (sign-out, another person, a deactivation, a key erase or
 * a new fingerprint, all through FaceKit; with face work also the server's wipe order) and at every [com.example.erp.app.Safe]
 * wipe, when the server says `registered: false` or sends a new version, when the person says no, when the sign-in ends
 * by itself (the yes stays, so the same person's next sign-in fetches it again), and when the proven time since the last
 * good answer passes `wipe_after_days`: looked at when the app's process starts and whenever its screen comes to the front
 * ([check], also with no signal, locked, signed out or at "update needed"), when a start finds the offline limit passed,
 * at every start answer that lets the person in and at every use. A time that cannot be trusted only locks it (rule 7).
 *
 * A withdrawal ("Remove my face", a no) that the phone could not finish is marked by an empty file ([removal]) and
 * finished by the next [check]; until then the yes does not count: nothing is fetched and nobody asked.
 *
 * A copy or an answer of another face model than this app's (OF16; owner's agent, 22 Dec 2026) is never compared and
 * nothing is shown. The usual path when the server changes its model: it first says `registered: false` (nobody is
 * registered with the new model yet), so the copy goes and the yes stays; once HR registered the person again the answer
 * is of the other model, and the yes is noted as [OTHER_MODEL] at once: no card, no fetch and no download, until the app
 * has a new model, the server a new sentence, or the person signs in anew. Only when the other model's answer finds a
 * copy still here, or an updated app finds its old one, do the copy and the yes go together, as with "Remove my face
 * from this phone": the card asks once more, and a yes then is noted the same way.
 */
// Holds only the application's context, which lives as long as the process.
@SuppressLint("StaticFieldLeak")
object OwnFaceKeep {
    private const val TAG = "OwnFace"
    private const val DIR = "own-face"
    private const val FILE = "own.sealed"
    // An empty file: a full storage that refuses a write still takes a name (a plain file's write needs room).
    private const val REMOVAL = "own-face-removal"
    /** Under this much free storage a refused write is said to be the full phone. */
    private const val FULL_BYTES = 1_000_000L
    private const val PREFS = "own-face"
    // Plain: one yes or no about the person's role, nothing about their face.
    private const val WORK_PREFS = "own-face-work"
    private const val FACE_WORK = "face_work"
    // Plain, as PhoneFaces' own: times and a version say nothing about a person.
    private const val ANSWERED_UP = "answered_up"
    private const val ANSWERED_BOOT = "answered_boot"
    private const val ANCHOR = "answered_true"
    private const val SEEN = "seen"
    private const val SEEN_BOOT = "seen_boot"
    private const val SEEN_UP = "seen_up"
    private const val WIPE_DAYS = "wipe_after_days"
    private const val VERSION = "version"
    /** In the safe (sealed, gone with it at every wipe): "yes" or "no", a line break, the sentence answered. */
    internal const val CONSENT = "own_face.consent"
    /** In place of the "yes" or "no": a yes the server had no face of this app's model for, with that model's name. */
    private const val OTHER_MODEL = "other model than "

    internal var clock: FaceClock = PhoneClock
    /** Whether the face files are on this phone (a seam for the tests). */
    internal var filesHere: (Context) -> Boolean = { FaceKit.available(it) }
    /** Starts the face files' download (a seam for the tests). */
    internal var startFiles: (Context, FaceLine) -> Unit = { c, l -> FaceFiles.start(c, l) }
    /** The model's 512 numbers for a check-in photo (a data URL), or null (a seam for the tests). */
    internal var photoFace: (Context, String) -> FloatArray? = ::readPhoto
    /** The face engine for the hint (a seam for the tests): the engine alone, never the voice, Kokoro or the stores. */
    internal var engineFor: (Context) -> Engine? = { FaceKit.engineOnly(it) }
    /** The phone's free storage (a seam for the tests). */
    @SuppressLint("UsableSpace") // nothing is to be written, only the reason is chosen; the other count adds what the cache could give
    internal var freeBytes: (Context) -> Long = { it.noBackupFilesDir.usableSpace }
    /** True while a copy is kept: the "Remove my face from this phone" row shows. */
    val hasCopy = MutableStateFlow(false)
    /** Why the last "Remove my face" is not finished (the row stays with this sentence); null: nothing is left to do. */
    val notRemoved = MutableStateFlow<String?>(null)
    /** A withdrawal of this process is not finished, should even its mark ([removal]) not be on the storage. */
    @Volatile internal var removing = false
    @Volatile internal var upAtAnswer: Long? = null
    @Volatile private var wipes = 0
    private val worker = Executors.newSingleThreadExecutor()
    private val checkWaits = java.util.concurrent.atomic.AtomicBoolean()

    /** What the last start answer offered (null: nothing), for whom, and the line bound to that sign-in. */
    @Volatile var offer: OwnFace.Offer? = null
        private set
    @Volatile private var user: String? = null
    @Volatile private var line: FaceLine? = null

    /** The last own capture's hint, shown on My attendance while it sends; false at every new capture and every wipe. */
    val shown = MutableStateFlow(false)

    private fun prefs(c: Context) = c.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private fun dir(c: Context) = File(c.applicationContext.noBackupFilesDir, DIR)
    private fun file(c: Context) = AtomicFile(File(dir(c), FILE))
    private fun removal(c: Context) = File(c.applicationContext.noBackupFilesDir, REMOVAL)
    private fun unfinished(c: Context) = removing || removal(c).exists()

    /** At every start answer that let the person in (Account): what the server offers now, then a fetch off the main thread. */
    fun started(context: Context, account: Account) {
        val app = context.applicationContext
        val person = (account.door as? Door.In)?.person
        set(app, person?.ownFace, person?.user, FaceLine.of(account))
        worker.execute { startCheck(app) }
    }

    /**
     * When the app's process starts (ErpApp), whenever its screen comes to the front (MainActivity) and when a start finds
     * the offline limit passed (Account): a removal not finished is finished, and a copy past its days goes, whatever the
     * sign-in. Needs no key and no signal. Never called while a sign-out's wipe is due: that deletes it all.
     * Cheap to repeat: nothing without a copy, and never more than one waiting behind a slow fetch.
     */
    fun check(context: Context) {
        val app = context.applicationContext
        if ((unfinished(app) || dir(app).exists()) && checkWaits.compareAndSet(false, true)) worker.execute {
            checkWaits.set(false) // before the look: a call from here on gets its own
            checkNow(app)
        }
    }

    /** [check]'s step on the calling thread, never throwing. */
    internal fun checkNow(app: Context) {
        try {
            if (unfinished(app)) remove(app)
            inTime(app)
            hasCopy.value = held(app)
        } catch (e: RuntimeException) {
            Log.e(TAG, "the own face's time check: ${e.javaClass.simpleName}")
        }
    }

    /** At each start answer: as [checkNow], also for a copy that is damaged or of another model; then the fetch. */
    internal fun startCheck(context: Context) {
        val app = context.applicationContext
        checkNow(app)
        usable(app)
        hasCopy.value = held(app)
        refreshNow(app)
    }

    /** Whether a copy is kept on this phone (locked or not). */
    fun held(context: Context): Boolean = file(context).baseFile.exists()

    /**
     * P349: a person without face work whose face files are here only for the hint (not inside a field build) keeps the
     * plain camera at check-in: the hint never changes the check-in's camera, its live gate or its sentences.
     */
    fun plainCamera(context: Context): Boolean = !faceWork(context) && !FaceFiles.inApp(context)

    /**
     * Whether the signed-in person has face work, as the last start answer said (Account, at each start). Kept in its
     * own small file that a wipe of the copy keeps (the full wipe, [forgetWork], clears it), so the camera decides the same before this process's first start
     * answer; never written yet means no start ever said otherwise (old behaviour: the face check where files are).
     */
    fun faceWork(context: Context): Boolean = work(context).getBoolean(FACE_WORK, true)

    fun faceWork(context: Context, value: Boolean) = work(context).edit(commit = true) { putBoolean(FACE_WORK, value) }

    private fun work(c: Context) = c.applicationContext.getSharedPreferences(WORK_PREFS, Context.MODE_PRIVATE)

    /**
     * At the full wipe (FaceKit.forget): the role answer goes too, so the next person starts with the face check, and the
     * mark of a removal not finished (the wipe empties the safe and deletes the copy itself). False: one stays (P323).
     */
    @Synchronized
    @SuppressLint("UseKtx") // the suggested form hides whether the file was emptied
    fun forgetWork(context: Context): Boolean {
        val mark = removal(context)
        val gone = mark.delete() || !mark.exists()
        removing = false
        notRemoved.value = null
        return work(context).edit().clear().commit() && gone
    }

    /**
     * "Remove my face from this phone": the copy goes and the answer is forgotten, so the card asks again at the next
     * own check-in (the way back to a yes). Works while locked. False: not finished ([notRemoved] says why); done again
     * by itself ([checkNow]).
     */
    fun remove(context: Context): Boolean = takeBack(context.applicationContext, null)

    /**
     * The yes goes first, so nothing fetches the copy again, then the copy, then the yes once more when the storage
     * refused it: the deletion may have made room. [no]: the refusal kept in its place, or null for no answer at all.
     * Marked before, and the mark goes only when both are gone.
     */
    @Synchronized
    private fun takeBack(app: Context, no: String?): Boolean {
        // A no that could not be written matters only when it was to replace a yes; else the card just asks again.
        val hadYes = no == null || Safe(app).get(CONSENT)?.startsWith("yes") == true
        val mark = removal(app)
        fun marked() = try { mark.createNewFile() || mark.exists() } catch (e: IOException) { false }
        fun yesTaken() = if (no == null) Safe(app).put(emptyMap(), listOf(CONSENT)) else Safe(app).put(CONSENT, no)
        removing = true
        val noted = marked()
        var taken = yesTaken()
        wipe(app) // its times alone may stay (a full storage): they say nothing without the copy
        if (!taken) taken = yesTaken()
        val copyGone = !dir(app).exists()
        if (copyGone && (taken || !hadYes) && (mark.delete() || !mark.exists())) {
            removing = false
            notRemoved.value = null
            return true
        }
        if (!noted && !marked()) Log.e(TAG, "the removal's mark could not be written; only this run holds it")
        notRemoved.value = if (copyGone && !taken && freeBytes(app) < FULL_BYTES) OwnFace.NOT_REMOVED_FULL else OwnFace.NOT_REMOVED
        return false
    }

    /**
     * The hint for a photo of the plain camera: the model reads it off the main thread, after the photo was given to
     * the check-in, which does not wait for it. A match sets [shown]; anything else shows nothing.
     */
    fun hintFromPhoto(context: Context, employee: String, photo: String) {
        val app = context.applicationContext
        shown.value = false
        if (offer == null || !filesHere(app)) return
        worker.execute {
            val token = wipes
            // Throwable, as FaceKit.start: making the engine can throw IOException (files deleted meanwhile), an ONNX
            // error or OutOfMemoryError, and a hint must never crash the app while the check-in sends. Class name only.
            try {
                val face = photoFace(app, photo) // slow: a wipe meanwhile must win, so the token is checked after it
                if (token == wipes && OwnFace.hint(face, usable(app), employee)) shown.value = true
            } catch (t: Throwable) {
                Log.e(TAG, "the photo was not read: ${t.javaClass.simpleName}")
            }
        }
    }

    /** [started]'s state (the tests set it directly). A server that stopped offering it: the copy goes. */
    @Synchronized
    internal fun set(context: Context, offer: OwnFace.Offer?, user: String?, line: FaceLine?) {
        if (offer == null || user == null || (this.user != null && this.user != user)) wipe(context)
        this.offer = offer
        this.user = user
        this.line = line
    }

    /** The person's answer to [offer]'s sentence; null when not asked yet (or the sentence changed); no while a removal is not finished. */
    fun consent(context: Context): Boolean? {
        val o = offer ?: return null
        if (unfinished(context)) return false
        val kept = Safe(context.applicationContext).get(CONSENT) ?: return null
        val answer = kept.substringBefore('\n')
        if (kept.substringAfter('\n', "") != o.consentText) return null
        // OF16: the app was updated to another model since: worth asking again.
        if (answer.startsWith(OTHER_MODEL) && answer != OTHER_MODEL + OwnFace.MODEL_ID) return null
        return answer == "yes"
    }

    /**
     * The consent card's answer: kept in the safe; a no deletes any copy, a yes fetches it and brings the face files
     * when they are not here (Wi-Fi only: on mobile data they wait for the next start on Wi-Fi).
     */
    fun answer(context: Context, yes: Boolean) {
        val app = context.applicationContext
        val o = offer ?: return
        if (!yes) {
            takeBack(app, "no\n" + o.consentText)
            return
        }
        Safe(app).put(CONSENT, "yes\n" + o.consentText)
        val l = line
        worker.execute {
            refreshNow(app)
            // Asked again: the fetch may have found another face model, and the yes went (OF16): then no files either.
            if (l != null && l.sameSignIn() && !filesHere(app) && consent(app) == true) startFiles(app, l)
        }
    }

    /**
     * For a person without face work, at each start (Account): true, bring the face files (the person said yes); false,
     * none are wanted (no offer, or not a yes); null, not known now (the app is locked): leave them as they are.
     */
    fun filesWanted(context: Context): Boolean? = when {
        offer == null -> false
        !Session.isOpen -> null
        else -> consent(context) == true
    }

    /** One fetch on the calling thread (the tests call it directly). Any failure keeps what is held; the days govern it. */
    internal fun refreshNow(context: Context) {
        try {
            fetch(context.applicationContext)
        } catch (e: IOException) {
            Log.e(TAG, "the own face could not be kept: ${e.javaClass.simpleName}")
        } catch (e: RuntimeException) {
            Log.e(TAG, "the own face fetch: ${e.javaClass.simpleName}")
        }
    }

    private fun fetch(app: Context) {
        val o = offer ?: return
        val me = user ?: return
        val l = line ?: return
        val token = wipes // before the yes is read: a removal between the two must win
        if (!l.sameSignIn() || !Session.isOpen || consent(app) != true) return
        val held = prefs(app).getString(VERSION, null)?.takeIf { file(app).baseFile.exists() }
        val reply = l.reader.call(OwnFace.CALL, OwnFace.args(held, o.consentVersion), UUID.randomUUID().toString())
        if (reply !is Reply.Answer || reply.status != 200) return
        when (val a = OwnFace.read(reply.fields, me, held, ::jsonOf)) {
            // Only when the answer matches the copy that is here.
            OwnFace.Answer.None -> synchronized(this) { if (token == wipes || user?.let { it == me || com.example.erp.app.Account.samePerson(it, me) } != false) wipe(app) }
            OwnFace.Answer.OtherModel -> otherModel(app, token, l, o)
            OwnFace.Answer.Unreadable -> Log.e(TAG, "the own face answer was not readable; nothing kept")
            is OwnFace.Answer.Unchanged -> keep(app, token, l, null, a.serverNowUtc, a.wipeAfterDays)
            is OwnFace.Answer.Got -> keep(app, token, l, a.data, a.serverNowUtc, a.data.wipeAfterDays)
        }
    }

    /**
     * OF16: the server's faces are of another model. With no copy held (the usual path, after `registered: false`) the
     * yes is noted: said nowhere and not asked again (no loop). A copy still held goes with the yes, and the card asks
     * once more; see the class comment.
     */
    @Synchronized
    private fun otherModel(app: Context, token: Int, l: FaceLine, o: OwnFace.Offer) {
        if (token != wipes || !l.sameSignIn()) return
        if (held(app)) {
            remove(app)
            return
        }
        Safe(app).put(CONSENT, OTHER_MODEL + OwnFace.MODEL_ID + "\n" + o.consentText)
    }

    /** Written only when no wipe came since the fetch began and the same person is still signed in. */
    @Synchronized
    private fun keep(app: Context, token: Int, l: FaceLine, data: OwnFace.Data?, utc: String?, days: Int) {
        if (token != wipes || !l.sameSignIn()) return
        if (data != null) {
            val sealed = Session.withKey { Seal.seal(it, FILE, OwnFace.encode(data)) } ?: return
            val f = file(app).also { it.baseFile.parentFile?.mkdirs() }
            val out = f.startWrite()
            try {
                out.write(sealed)
                f.finishWrite(out)
            } catch (e: IOException) {
                f.failWrite(out)
                throw e
            }
            hasCopy.value = true
        }
        val up = clock.up(app)
        val anchor = FacePhone.utcMs(utc) ?: networkNow(app)
        prefs(app).edit(commit = true) {
            putLong(ANSWERED_UP, up); putInt(ANSWERED_BOOT, clock.boot(app)); putInt(WIPE_DAYS, days)
            if (anchor != null) putLong(ANCHOR, anchor) else remove(ANCHOR)
            putLong(SEEN, 0); remove(SEEN_BOOT); remove(SEEN_UP)
            if (data != null) putString(VERSION, data.version)
        }
        upAtAnswer = up
    }

    private fun networkNow(c: Context): Long? = try {
        clock.networkNow(c)
    } catch (e: RuntimeException) {
        null
    }

    /**
     * Whether a copy is kept within its days by a time that can be trusted. Deletes it when the proven time passed them,
     * and what a wipe or a write cut short left: a folder without its copy, a copy without its times. No key needed.
     */
    @Synchronized
    private fun inTime(app: Context): Boolean {
        if (!dir(app).exists()) return false
        val p = prefs(app)
        if (!held(app) || !p.contains(ANSWERED_UP)) {
            wipe(app)
            return false
        }
        val upNow = clock.up(app)
        val since = upAtAnswer?.takeIf { upNow >= it }?.let { FacePhone.Since(upNow - it, false, oneStart = true) } ?: run {
            val upThen = p.getLong(ANSWERED_UP, Long.MAX_VALUE)
            val bootThen = p.getInt(ANSWERED_BOOT, -1)
            FacePhone.sinceAnswer(
                upThen, bootThen, upNow, clock.boot(app), p.getLong(SEEN, 0),
                seenBoot = if (p.contains(SEEN_BOOT)) p.getInt(SEEN_BOOT, -1) else bootThen,
                seenUp = if (p.contains(SEEN_UP)) p.getLong(SEEN_UP, 0) else upThen,
                anchorMs = if (p.contains(ANCHOR)) p.getLong(ANCHOR, 0) else null,
            ) { networkNow(app) }
        }
        // The time seen is kept, so the proven time grows over restarts (as PhoneFaces' own).
        p.edit {
            putLong(SEEN, since.ms); putInt(SEEN_BOOT, clock.boot(app)); putLong(SEEN_UP, upNow)
            if (!since.oneStart) putInt(ANSWERED_BOOT, -1)
        }
        return when (OwnFace.keep(since, p.getInt(WIPE_DAYS, 1))) {
            OwnFace.Keep.DELETE -> { wipe(app); false }
            OwnFace.Keep.LOCK -> false
            OwnFace.Keep.USE -> true
        }
    }

    /**
     * The copy to compare with now: null when none, not [inTime], another person's, damaged (then deleted), or of
     * another model than this app's (then removed with the yes, OF16). Off the main thread.
     */
    @Synchronized
    internal fun usable(context: Context): OwnFace.Data? {
        val app = context.applicationContext
        if (!inTime(app)) return null
        val bytes = try { file(app).readFully() } catch (e: IOException) { null }
        val data = bytes?.let { b -> Session.withKey { Seal.open(it, FILE, b) } }?.let(OwnFace::decode)
        if (data == null) {
            // Locked app: nothing to compare now; a file not sealed with this key or damaged: deleted.
            if (Session.isOpen) wipe(app)
            return null
        }
        if (data.user != user) return null
        if (data.modelId != OwnFace.MODEL_ID) { remove(app); return null }
        return data
    }

    /** OF10, OF11: "Looks like you" for a match of [employee]'s own copy, only with the face model here; false shows nothing. Off the main thread. */
    fun looksLikeYou(context: Context, employee: String, face: FloatArray?): Boolean =
        offer != null && filesHere(context) && OwnFace.hint(face, usable(context), employee)

    /**
     * The copy and its times go. Works while locked. The consent answer stays in the safe (it goes with the safe).
     * False when the copy's folder or its times could not be deleted: the full wipe is then not finished (P323). A copy
     * that stayed without its times is never used, and [check] deletes it at the next start.
     */
    @Synchronized
    @SuppressLint("UseKtx") // the suggested form hides whether the file was emptied
    fun wipe(context: Context): Boolean {
        val app = context.applicationContext
        wipes++
        upAtAnswer = null
        shown.value = false
        val folder = dir(app).deleteRecursively()
        hasCopy.value = held(app)
        return prefs(app).edit().clear().commit() && folder
    }
}

/**
 * P349: the one-time consent card on My attendance, while the server offers the hint and the person has not answered
 * its sentence. Either answer leaves the check-in exactly as it is; it never blocks the button. Texts: core [OwnFace].
 */
@Composable
internal fun OwnFaceConsent() {
    val context = LocalContext.current
    val offer = OwnFaceKeep.offer ?: return
    val kept by OwnFaceKeep.hasCopy.collectAsState()
    val unfinished by OwnFaceKeep.notRemoved.collectAsState()
    // Asked again after "Remove my face from this phone" (the copy and the answer went), not while that is unfinished.
    var open by remember(offer, kept, unfinished) { mutableStateOf(OwnFaceKeep.consent(context) == null) }
    if (!open) return
    Panel {
        Text(OwnFace.CONSENT_TITLE, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Text(offer.consentText, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        MainButton(OwnFace.CONSENT_YES, { OwnFaceKeep.answer(context, true); open = false })
        OutlineButton(OwnFace.CONSENT_NO, { OwnFaceKeep.answer(context, false); open = false })
    }
}

/**
 * The model's numbers for one still photo (a data URL), with the face engine alone ([OwnFaceKeep.engineFor]: never
 * the voice, Kokoro or the stores). The landmarker runs in VIDEO mode, which takes any single frame whose time is later
 * than the last one ([Engine.analyse] keeps the times rising), so one photo is read as a first frame. MediaPipe cannot
 * run in the unit tests; the phone check (a yes, a match) proves it on the device.
 */
internal fun readPhoto(context: Context, photo: String): FloatArray? {
    val bytes = android.util.Base64.decode(photo.substringAfter("base64,"), android.util.Base64.NO_WRAP)
    val bitmap = android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: return null
    try {
        val e = OwnFaceKeep.engineFor(context) ?: return null
        return synchronized(e) { e.read(bitmap, e.analyse(bitmap, android.os.SystemClock.uptimeMillis()))?.let { e.auraEmbed(it.face) } }
    } finally {
        bitmap.recycle()
    }
}

/**
 * P349: the person takes back their yes: the copy and the answer go at once, and the card asks again at the next own
 * check-in. Shown while a copy is kept, a 48 dp row with its icon and words, and with a sentence while a removal is
 * not finished (the app finishes it by itself; a tap tries at once).
 */
@Composable
internal fun OwnFaceRemove() {
    val context = LocalContext.current
    val kept by OwnFaceKeep.hasCopy.collectAsState()
    val unfinished by OwnFaceKeep.notRemoved.collectAsState()
    if (!kept && unfinished == null) return
    unfinished?.let { Notice(StatusKind.WARN, it) }
    OutlinedButton(
        { OwnFaceKeep.remove(context) },
        Modifier.fillMaxWidth().heightIn(min = Look.Touch),
        shape = RoundedCornerShape(Look.Touch / 2),
        border = BorderStroke(2.dp, Look.Bad),
        colors = ButtonDefaults.outlinedButtonColors(contentColor = Look.Bad),
    ) {
        Icon(painterResource(R.drawable.ic_cross_mark), contentDescription = null, modifier = Modifier.padding(end = 10.dp))
        Text(OwnFace.REMOVE, style = MaterialTheme.typography.labelLarge)
    }
}
