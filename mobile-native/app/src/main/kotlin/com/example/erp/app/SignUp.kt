package com.example.erp.app

import android.content.Context
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.util.Base64
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.edit
import com.example.erp.core.Asserted
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.FlowRefusal
import com.example.erp.core.GetRequest
import com.example.erp.core.Invitation
import com.example.erp.core.KeyScope
import com.example.erp.core.RekeyCue
import com.example.erp.core.RekeyForm
import com.example.erp.core.RekeyNext
import com.example.erp.core.Signup
import com.example.erp.core.SignupAnswer
import com.example.erp.core.SignupForm
import com.example.erp.core.SignupRecord
import com.example.erp.core.SignupState
import com.example.erp.core.WebAuthn
import com.example.erp.core.Welcome
import java.security.SecureRandom
import java.time.Instant
import java.time.LocalDate
import java.util.UUID
import kotlin.concurrent.thread

/**
 * The install ID (API.md "Phone sign-up", step 1): made once, at the first sign-up, from the phone's secure random
 * source, kept in the app's private storage (never in a backup: `no_backup.xml`), never shown, and wiped only by
 * uninstalling the app (no sign-out, wipe or key loss touches its file). The server keeps only its hash.
 */
object InstallId {
    private const val FILE = "install"
    private const val ID = "id"

    @Synchronized
    @android.annotation.SuppressLint("UseKtx") // the suggested form hides whether the ID was written
    fun of(context: Context): String {
        val prefs = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)
        prefs.getString(ID, null)?.takeIf(Signup::installIdOk)?.let { return it }
        // None yet (or a damaged one, which no request can use): a new one; earlier requests are then not this install's.
        val made = Signup.installId(ByteArray(32).also { SecureRandom().nextBytes(it) })
        check(prefs.edit().putString(ID, made).commit()) { "the install ID could not be kept" }
        return made
    }
}

/**
 * What the sign-up keeps on the phone, in a private plain file (no backup): the request (`SignupRecord`: its ID, the
 * check code, the state, the end; never the invitation link), and after the key step the user name the key was made
 * for and the key's ID (both public details, as in [AppKey]'s records), and whether the service took it. Wiped at
 * sign-out and when a different person signs in ([Account.wipe]).
 */
class SignupStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    val record: SignupRecord? get() = SignupRecord.parse(prefs.getString(RECORD, null))

    /** The user name the sign-in key signs in with (the registration's `user.name`). */
    val name: String? get() = prefs.getString(NAME, null)

    val keyId: ByteArray? get() = prefs.getString(KEY, null)?.let { decodeId(it) }

    /** The sign-in key was taken by the sign-in service: the phone signs in with it. */
    val enrolled: Boolean get() = prefs.getBoolean(ENROLLED, false) && name != null

    fun keep(record: SignupRecord) = prefs.edit(commit = true) { putString(RECORD, record.kept()) }

    fun forgetRequest() = prefs.edit(commit = true) { remove(RECORD) }

    /** Before the key is sent: whose it is and its ID, so a lost last answer can still be confirmed (`status` enrolled). */
    fun making(name: String, credentialId: ByteArray) = prefs.edit(commit = true) {
        putString(NAME, name)
        putString(KEY, WebAuthn.b64url(credentialId))
        putBoolean(ENROLLED, false)
    }

    fun taken() = prefs.edit(commit = true) {
        putBoolean(ENROLLED, true)
        remove(RECORD)
    }

    /** The key cannot sign in (refused, gone): the person asks for access again. */
    fun forgetKey() = prefs.edit(commit = true) { remove(NAME); remove(KEY); remove(ENROLLED) }

    /** P323: false when the file could not be emptied. */
    @android.annotation.SuppressLint("UseKtx") // the suggested form hides whether the file was emptied
    fun forget(): Boolean = prefs.edit().clear().commit()

    private fun decodeId(text: String): ByteArray? = try {
        java.util.Base64.getUrlDecoder().decode(text).takeIf { WebAuthn.b64url(it) == text }
    } catch (e: IllegalArgumentException) {
        null
    }

    companion object {
        const val FILE = "signup"
        private const val RECORD = "record"
        private const val NAME = "name"
        private const val KEY = "key"
        private const val ENROLLED = "enrolled"

        fun forget(context: Context) = SignupStore(context).forget()

        /** b109: the ID of this person's enrolled sign-in key, or null: the one record [AppKey] may sign documents with. */
        fun enrolledKey(context: Context): ByteArray? = SignupStore(context).let { if (it.enrolled) it.keyId else null }

        /**
         * b109: the key records the start's clean-up ([AppKey.keepOnly]) keeps: the enrolled key, and the key the sign-up
         * names but has not marked taken (a stop between its confirmation and `taken`: repaired by the next `status`).
         */
        fun keysToKeep(context: Context): List<ByteArray> = listOfNotNull(enrolledKey(context), SignupStore(context).keyId)
    }
}

/** What the sign-up needs from the phone's screen: the fingerprint and the sign-in key ([AppKey]); a stand-in in tests. */
interface KeyAsk {
    /** The SOP's confirmation with the fingerprint; makes the lock's key first when the phone has none. */
    fun confirm(what: String, done: (Boolean, String?) -> Unit)

    /** Makes the key; the fingerprint question names [userName], the account it is for. */
    fun make(request: CreateRequest, userName: String, done: (KeyOutcome<Created>) -> Unit)

    fun sign(request: GetRequest, done: (KeyOutcome<Asserted>) -> Unit)

    fun confirmed(credentialId: ByteArray): Boolean

    fun discard(credentialId: ByteArray): Boolean

    /** b109: an enrolled key the sign-up gives up ([AppKey.giveUp]): it never signs again. */
    fun giveUp(credentialId: ByteArray): Boolean
}

/** b102: what More → Test builds only needs to make a key from an invitation; a real build never draws its screen. */
class InviteHere(val desk: SignupDesk, val keys: KeyAsk)

/**
 * The Welcome screens' side of the P82 sign-up, enrolment and the app's own sign-in, while nobody is signed in: the
 * form sent once per request ID, the waiting screen's `status` polls, the invitation run at once, the key made, the
 * attestation sent again, the key confirmed, and the sign-in (3a) up to [Account.returned]. The decisions are core
 * `Signup`, `AuthFlow` and `signedOut`; this carries them out. The network runs on its own threads; what the screens
 * read is Compose state, changed on the main thread only. The invitation and the sessions live in memory only.
 */
class SignupDesk internal constructor(
    context: Context,
    private val account: Account,
    private val http: HttpTransport?,
    private val scope: KeyScope?,
    private val bases: Pair<String, String>?,
    internal val erpHost: String,
    /** Runs a block on the main thread (the screens' state changes there only). */
    private val main: (() -> Unit) -> Unit,
    /** Runs a block off the main thread (the network). */
    private val worker: (() -> Unit) -> Unit = { block -> thread { block() } },
    /** The phone's date, for RK11's "not again today". */
    private val today: () -> LocalDate = LocalDate::now,
    /** b102: a test build also takes an administrator's first-enrolment invitation ([testInvitation]); a real build never. */
    private val invitations: Boolean = TestParts.invitations,
    /** b122: the steady clock (ms) that tells a double tap from a tap after a key's question went away unanswered. */
    private val clock: () -> Long = android.os.SystemClock::elapsedRealtime,
    /** P392: takes the cookies of the ERP sign-in that came back, for mail's and chat's own ([OneSignIn.keep]); by default they go. */
    private val keep: (SignInJar) -> Unit = SignInJar::end,
    /** P395: [KeyFlow]'s pause before it reads a step again after a lost answer. */
    private val rest: (ms: Long) -> Unit = Thread::sleep,
) {
    private val app = context.applicationContext
    private val store = SignupStore(app)

    init {
        account.onWipe = ::wiped
    }

    /** The phone can sign up at all: a server, a sign-in host and the connection. */
    val ready: Boolean get() = http != null && scope != null && bases != null

    var form by mutableStateOf(false)

    /** The re-key's form is open (P172), with the reason the phone knows; null: closed. */
    var rekeyForm by mutableStateOf<Welcome.ReKey?>(null)

    var record by mutableStateOf(ownRecord())
        private set

    /**
     * The re-key's cue while its camera is open (RK5); null: closed. Memory only: the nonce is never written, shown
     * or logged, and it goes with the camera, at its end, and with every wipe.
     */
    var cue by mutableStateOf<RekeyCue?>(null)
        private set

    /** RK8: the photos of a `rekey_face` whose answer was lost wait (in memory) to be sent again while their cue lives. */
    var photosWaiting by mutableStateOf(false)
        private set

    /** RK11: the server said "too many face checks today" on this date of the phone. */
    private var triesOverOn by mutableStateOf<LocalDate?>(null)

    /** RK11: no face check is offered again today. */
    val faceLocked: Boolean get() = triesOverOn == today()

    /** What the server's last answer means beyond the state's own words (SU13, SU14, a refused invitation). */
    var words by mutableStateOf<String?>(null)
        private set

    private var busyNow by mutableStateOf<String?>(null)

    /**
     * Something is on its way: its words ("Sending…"); the buttons wait. Every end of a wait and every new one comes through
     * here, so the second line of a long wait ([longWait]) never stands under the next one.
     */
    var busy: String?
        get() = busyNow
        private set(value) {
            busyNow = value
            longWait = false
            longWaits.removeCallbacksAndMessages(null)
        }

    /** P395: the app has waited [LONG_WAIT_MS] for an answer about the key it sent, and goes on by itself. */
    private var longWait by mutableStateOf(false)
    private val longWaits = Handler(Looper.getMainLooper())

    /** [busy] as every page says it: with a second line once the wait for the key's answer is long ([STILL_TRYING]). */
    val busyWords: String? get() = busy?.let { if (longWait) "$it\n$STILL_TRYING" else it }

    /** Why the last step did not work, in plain words. */
    var trouble by mutableStateOf<String?>(null)

    /** The field the trouble is about, on the form. */
    var problems by mutableStateOf<Map<String, String>>(emptyMap())
        private set

    var enrolling by mutableStateOf(false)
        private set

    /**
     * b102, test builds only: an invitation link opened while signed in, with no open request of this phone, waits here
     * for More → Test builds only (memory only: never kept, shown or logged). A real build never sets it.
     */
    var offered by mutableStateOf<Invitation?>(null)
        private set

    /** Whom the key being made is for (the registration's user name), shown before the fingerprint. */
    var enrolName by mutableStateOf<String?>(null)
        private set

    /**
     * The key is for someone other than the person whose data this phone holds: their user ID. Nothing is erased and
     * no key made until the person taps "Make my key" on the screen that says so.
     */
    var erases by mutableStateOf<String?>(null)
        private set

    /** When the waiting screen asks again; null: never. */
    var pollMs by mutableStateOf<Long?>(Signup.POLL_MS)
        private set

    /**
     * The last sign-in showed that the key on this phone can never sign in again (its count or its record is lost:
     * [AppKey.NO_COUNT], [AppKey.DAMAGED]), or the sign-in service said the account has no key it accepts
     * ([FlowRefusal.NO_KEY]) or asked for other keys than this phone's ([KeyOutcome.NotNamed]), so "Ask for a new key" is offered and the person decides.
     * Below Android 12 also when the look for an enrolled key got no answer ([KeyOutcome.Trouble.mayBeLost]): a lost key looks the same there. Else never after a failure the key
     * survives (no connection, suspended, an ended session, a rejected step, a full phone: [AppKey.NOT_KEPT]): giving
     * up an enrolled key locks the person out until an administrator removes it at the sign-in service (second review, B1).
     */
    var newKey by mutableStateOf(false)
        private set

    private var keyChanged by mutableStateOf(0)

    /** P395: the sign-in service said "Invalid invite" ([stopped]) while this phone holds an unconfirmed key ([tryKey]). */
    private var spent by mutableStateOf(false)

    /**
     * P395, point 2: the sign-in with the key on this phone is offered, although nobody confirmed that the service took it: the
     * page names its account ([name]), and only the person's tap ([signIn]) and fingerprint start it, never the app. Not for
     * a key the service gave its word on ([newKey]), nor while the phone holds another person's data.
     */
    val tryKey: Boolean get() = keyChanged >= 0 && spent && !newKey && unconfirmed()

    /** A key was made here for an account and nobody confirmed yet that the service took it; and no other person's data is here. */
    private fun unconfirmed(): Boolean {
        val name = store.name ?: return false
        return !store.enrolled && store.keyId != null && account.user?.let { Account.samePerson(it, name) } != false
    }

    /** W2: an enrolled key and its name. Read again after every change of the key ([keyChanged]). */
    val hasKey: Boolean get() = keyChanged >= 0 && store.enrolled

    val name: String? get() = if (keyChanged >= 0) store.name else null

    @Volatile private var sent: Pair<SignupForm, String>? = null
    @Volatile private var rekeySent: Pair<RekeyForm, String>? = null

    /** The two photos of one face check, for the cue they answer, and their request ID (RK8). Memory only. */
    private class Shot(val cue: RekeyCue, val photo: String, val cuePhoto: String, val id: String) {
        override fun toString(): String = "Shot(…)"
    }

    @Volatile private var shot: Shot? = null

    /** When the current cue ends, on the phone's clock since boot (RK5); the camera and the photos go then. */
    private var cueEnds = 0L
    private var faceMisses = 0

    /** Counts the wipes: an answer that left before one changes nothing after it. */
    @Volatile private var wipes = 0

    /** Counts the face check's stops (a lost lock key, the app in the background): a cue answer after one opens no camera. */
    private var faceStops = 0
    private val timer = Handler(Looper.getMainLooper())
    private var invitation: Invitation? = null
    @Volatile private var flow: KeyFlow? = null

    /** P395: the ID of the key that signed the sign-in under way: only that one is confirmed when it came back. */
    private var signedWith: ByteArray? = null

    /** P392: the cookies of the app's own sign-in under way ([signIn]); null: none. Emptied however it ends. */
    private var jar: SignInJar? = null

    private fun dropJar() {
        jar?.end()
        jar = null
    }

    /**
     * b122: a key's fingerprint question is open ([make]): cleared by its answer, a new start, an ended enrolment or a
     * lost key. A question can go away without any answer (the phone showed "Client activity was null"), so a tap more
     * than [DOUBLE_TAP_MS] after it opened drops it and starts over ([attempt]: its late answer, if any, is ignored).
     */
    private var making = false
    private var madeAt = 0L
    private var attempt = 0
    private var step: KeyFlow.Step? = null
    private var approvedPolls = 0
    private var polling = false

    /** b109: the request whose `status` answered (Got or Refused): only then may [startOver] give up a key made for it (memory only). */
    private var checkedBefore: String? = null

    /** The install ID, or null (and the trouble said) when the phone could not keep it. */
    private fun installId(): String? = try {
        InstallId.of(app)
    } catch (e: IllegalStateException) {
        main { trouble = NO_SPACE }
        null
    }

    private fun later(block: () -> Unit) = worker(block)

    /** SU2, SU3, SU4, SU6: the form, checked, confirmed with the fingerprint, sent once per request ID. */
    fun send(given: SignupForm, keys: KeyAsk, size: Pair<Int, Int> = photoSize(given.photo)) {
        if (busy != null || http == null) return
        if (wipeHolds()) return
        trouble = null // P323: no earlier "Sign-out is not finished" left next to the form's problems
        val (w, h) = size
        problems = Signup.problems(given, w, h)
        if (problems.isNotEmpty()) return
        trouble = null
        keys.confirm(Signup.CONFIRMATION) { confirmed, why ->
            if (!confirmed) {
                trouble = why
                return@confirm
            }
            // The same request ID while the content is the same (Try again after a lost answer, SU6): it is done once.
            val id = sent?.takeIf { it.first == given }?.second ?: UUID.randomUUID().toString()
            sent = given to id
            ask(Signup.REQUEST, id, rekey = false, { install -> Signup.requestArgs(given, install, id) }, spent = { sent = null })
        }
    }

    /**
     * RK1, RK2: the re-key's form, checked, confirmed with the fingerprint (the same SOP text as the sign-up), sent
     * once per request ID. Its answer is a re-key's record (no check code) waiting for the face check.
     */
    fun rekey(given: RekeyForm, keys: KeyAsk) {
        if (busy != null || http == null) return
        if (wipeHolds()) return
        trouble = null // P323: no earlier "Sign-out is not finished" left next to the form's problems
        problems = Signup.rekeyProblems(given)
        if (problems.isNotEmpty()) return
        trouble = null
        keys.confirm(Signup.CONFIRMATION) { confirmed, why ->
            if (!confirmed) {
                trouble = why
                return@confirm
            }
            val id = rekeySent?.takeIf { it.first == given }?.second ?: UUID.randomUUID().toString()
            rekeySent = given to id
            ask(Signup.REKEY_REQUEST, id, rekey = true, { install -> Signup.rekeyArgs(given, install, id) }, spent = { rekeySent = null })
        }
    }

    /** `request` or `rekey_request` with [id]; [spent]: the form's request ID is not used again. */
    private fun ask(method: String, id: String, rekey: Boolean, args: (String) -> Map<String, String?>, spent: () -> Unit) {
        busy = SENDING
        val at = wipes
        later {
            val install = installId() ?: return@later main { busy = null }
            val answer = Signup.answer(http!!.callAs(null, method, args(install), id), erpHost, rekey = rekey)
            main {
                busy = null
                if (at != wipes) return@main // a wipe came meanwhile: the answer is for nobody on this phone now
                when (answer) {
                    is SignupAnswer.Got -> {
                        store.keep(answer.record)
                        record = answer.record
                        spent()
                        form = false
                        rekeyForm = null
                        words = null
                        faceMisses = 0
                        pollMs = Signup.nextPollMs(answer)
                    }
                    is SignupAnswer.Refused -> {
                        if (answer.newId) spent()
                        trouble = answer.sentence
                    }
                    is SignupAnswer.Lost -> trouble = if (answer.sent) LOST else NO_CONNECTION
                    SignupAnswer.Unreadable -> trouble = UNREADABLE
                }
            }
        }
    }

    /**
     * RK4, RK5, RK11, RK12, RK22: "Take the face check": a new cue from the server (each replaces the last), and the
     * camera opens for it ([cue]) until its end. Never for a request that is not waiting for its face check.
     */
    fun faceCheck() {
        val asked = record ?: return
        if (http == null || busy != null || !asked.rekey || asked.state != SignupState.FACE_NEEDED || faceLocked) return
        if (polling) {
            trouble = CHECKING_NOW
            return
        }
        drop()
        trouble = null
        busy = ASKING_CUE
        val at = wipes
        val stops = faceStops
        later {
            val install = installId() ?: return@later main { busy = null }
            val got = Signup.cueAnswer(http.callAs(null, Signup.REKEY_CUE, Signup.cueArgs(asked, install), UUID.randomUUID().toString()))
            main {
                busy = null
                if (at != wipes || stops != faceStops || record?.signupId != asked.signupId) return@main
                val given = got.cue
                if (given == null) return@main faceTrouble(got.failed ?: SignupAnswer.Unreadable)
                val life = Signup.cueLifeMs(given.expiresAt, Instant.now())
                cueEnds = android.os.SystemClock.elapsedRealtime() + life
                cue = given
                timer.postDelayed({ ranOut(given) }, life)
            }
        }
    }

    /** The camera's Back: the cue goes with it (a new one next time). */
    fun closeCamera() {
        cue = null
    }

    /** RK8: the camera's two photos for the open cue, sent at once; the camera closes. */
    fun face(photo: String, cuePhoto: String) {
        val given = cue ?: return // the cue ran out or was dropped meanwhile: nothing is sent
        cue = null
        shot = Shot(given, photo, cuePhoto, UUID.randomUUID().toString())
        sendFace()
    }

    /** RK8: "Send the photos again" after a lost answer: the same photos and request ID, while their cue lives. */
    fun sendFace() {
        val asked = record ?: return
        val now = shot ?: return
        if (android.os.SystemClock.elapsedRealtime() > cueEnds) return ranOut(now.cue)
        // Something else is on its way (a `status`): the photos wait for "Send the photos again" while their cue lives.
        if (http == null || busy != null || polling) {
            photosWaiting = true
            if (polling) trouble = CHECKING_NOW
            return
        }
        photosWaiting = false
        trouble = null
        busy = SENDING_FACE
        val at = wipes
        val stops = faceStops
        later {
            val install = installId() ?: return@later main { busy = null; photosWaiting = shot === now }
            val answer = Signup.faceAnswer(http.callAs(null, Signup.REKEY_FACE, Signup.faceArgs(asked, install, now.cue, now.photo, now.cuePhoto, now.id), now.id), asked)
            main {
                busy = null
                // A stop meanwhile (background, lock key lost) already dropped the photos; the answer still counts.
                if (at != wipes || record?.signupId != asked.signupId) return@main
                when (answer) {
                    is SignupAnswer.Got -> {
                        drop()
                        faceMisses = 0
                        got(answer, null)
                        pollMs = Signup.nextPollMs(answer)
                    }
                    // RK8: kept for the same request ID while the cue lives (and while nothing dropped them meanwhile).
                    is SignupAnswer.Lost -> if (shot === now && android.os.SystemClock.elapsedRealtime() <= cueEnds) {
                        photosWaiting = true
                        trouble = FACE_LOST
                    } else if (stops != faceStops) {
                        // A stop meanwhile dropped the photos (and "Send the photos again"): only the buttons still there.
                        trouble = FACE_LOST_STOPPED
                    } else {
                        ranOut(now.cue)
                    }
                    else -> faceTrouble(answer)
                }
            }
        }
    }

    /** A cue or face answer that is not a cue or a match: its sentence and its step; the photos and the cue go. */
    @androidx.annotation.VisibleForTesting
    internal fun faceTrouble(answer: SignupAnswer) {
        drop()
        when (answer) {
            is SignupAnswer.Refused -> {
                if (answer.forget) {
                    store.forgetRequest()
                    record = null
                }
                // RK21: the face did not match a second time: where to turn when it never will (by the code, never the words).
                val miss = answer.code == "face_not_matched"
                if (miss) faceMisses++
                trouble = if (miss && faceMisses >= 2) "${answer.sentence} ${Signup.NEVER_MATCHES}" else answer.sentence
                when (answer.next) {
                    RekeyNext.TOMORROW -> triesOverOn = today()
                    RekeyNext.POLL -> pollMs = Signup.POLL_MS
                    null -> Unit
                }
            }
            is SignupAnswer.Lost -> trouble = if (answer.sent) CUE_LOST else NO_CONNECTION
            else -> trouble = UNREADABLE
        }
    }

    /** RK5: [given]'s time is over: its camera closes and its photos go, unless a newer cue replaced it. */
    private fun ranOut(given: RekeyCue) {
        if (cue !== given && shot?.cue !== given) return
        drop()
        trouble = CUE_RAN_OUT
    }

    /**
     * RK5: the cue's end checked on the phone's clock since boot, also when the app comes back to the front (a timer
     * may not run in deep sleep).
     */
    fun checkCue() {
        val open = cue ?: shot?.cue ?: return
        if (android.os.SystemClock.elapsedRealtime() > cueEnds) ranOut(open)
    }

    /** RK24: the phone erased its lock key itself (a new fingerprint, too many misses): the cue and photos go at once. */
    fun lockLost() = stopFace()

    /** The app went to the background: the camera's cue and any photos waiting go (a new face check when back). */
    fun left() = stopFace()

    private fun stopFace() {
        faceStops++
        drop()
    }

    /** The cue and the photos go from memory. */
    private fun drop() {
        timer.removeCallbacksAndMessages(null)
        cue = null
        shot = null
        photosWaiting = false
    }

    /** SU8 to SU15: one `status`, while the waiting screen is open. [keys] runs an invitation at once. */
    fun poll(keys: KeyAsk) {
        val asked = record ?: return
        // One `status` at a time: "Check now" and the timer never ask twice at once.
        if (http == null || busy != null || enrolling || polling || asked.state.closed) return
        polling = true
        later {
            val install = installId() ?: return@later main { polling = false }
            val answer = Signup.answer(http.callAs(null, Signup.STATUS, Signup.statusArgs(asked, install), UUID.randomUUID().toString()), erpHost, asked.signupId, asked.rekey)
            main {
                polling = false
                if (record?.signupId != asked.signupId || enrolling) return@main
                // b109: the service answered for this request, so a key made for it may be given up at the next Start again.
                if (answer is SignupAnswer.Got || answer is SignupAnswer.Refused) checkedBefore = asked.signupId
                pollMs = Signup.nextPollMs(answer)
                when (answer) {
                    is SignupAnswer.Got -> got(answer, keys)
                    is SignupAnswer.Refused -> {
                        if (answer.forget) {
                            store.forgetRequest()
                            record = null
                            spent = false // P395: the request ran out: its key is not offered
                        }
                        trouble = answer.sentence
                    }
                    is SignupAnswer.Lost -> trouble = CANNOT_CHECK
                    SignupAnswer.Unreadable -> trouble = UNREADABLE
                }
            }
        }
    }

    private fun got(answer: SignupAnswer.Got, keys: KeyAsk?) {
        trouble = null
        val now = answer.record
        val before = record?.state
        store.keep(now)
        record = now
        if (now.state.closed) spent = false // P395: a refused or expired request's key is not offered ("Ask again" gives it up)
        approvedPolls = if (now.state == SignupState.APPROVED && answer.invitation == null) approvedPolls + 1 else 0
        words = when {
            answer.linkLost -> Signup.words(now, linkLost = true)
            approvedPolls >= 3 -> Signup.words(now, waitedForLink = true)
            // RK26: a new phone accepted at once says so; a refused invitation's words stay until a new link comes.
            now.state == SignupState.APPROVED -> answer.said ?: words
            // RK27: the face check's own words stay while the state is the same.
            else -> answer.said ?: words.takeIf { before == now.state }
        }
        // The last answer of the enrolment was lost, but the server took the key: it is confirmed now.
        if (keys == null) return // a face check's answer: never an invitation
        if (now.state == SignupState.ENROLLED) store.keyId?.let { id -> if (store.name != null && keys.confirmed(id)) keyTaken() }
        answer.invitation?.let { enrol(it, keys) }
    }

    /** SU11: the invitation from `status`; never kept. Taken only while this phone's request waits and nothing runs. */
    fun enrol(given: Invitation, keys: KeyAsk) {
        val waiting = record?.state
        if (enrolling || busy != null) return // one enrolment at a time: a second invitation never replaces the first
        if (waiting == null || waiting.closed || !ready) {
            trouble = NOT_ASKED
            return
        }
        start(given, keys)
    }

    /**
     * b102, test builds only (More → Test builds only): the key made from an administrator's single-use first-enrolment
     * invitation (sign-in service contract 5), for a test site where no administrator has a key phone to approve a
     * sign-up. The same steps as [enrol], without this phone's own request; never while one is open. A real build
     * ([invitations] false) refuses it, and has no screen that calls it (checkReleaseContents).
     */
    fun testInvitation(given: Invitation, keys: KeyAsk) {
        offered = null
        when {
            // A real build refuses first, whatever else holds.
            !invitations || !ready -> trouble = NOT_ASKED
            enrolling || busy != null -> trouble = ALREADY_MAKING
            // Review of b102: a second invitation would overwrite the confirmed key's record and leave none confirmed.
            store.enrolled -> trouble = ALREADY_HOLDS
            record?.state?.closed == false -> trouble = NOT_ASKED
            else -> {
                trouble = null
                start(given, keys)
            }
        }
    }

    private fun start(given: Invitation, keys: KeyAsk) {
        val asked = record
        if (wipeHolds()) return
        // P323 (the owner's agent's review, 22 December 2026): a wipe that finished on its rerun took the open request this
        // invitation belongs to. It was the earlier person's, so it is never stored again and its invitation is not used.
        if (asked?.state?.closed == false && store.record == null) {
            trouble = NOT_ASKED
            return
        }
        invitation = given
        making = false
        attempt++ // a question still open answers into nothing
        // P395, point 1 (it changes the owner's b1b67a5): a key of an earlier attempt that nobody confirmed stays, because the
        // service may hold it. It goes when the service asks for a new one ([make]) or says it does not hold it.
        spent = false
        // P392: a sign-in beside a waiting request can still stand at its fingerprint: this session replaces it, and its cookies end here.
        dropJar()
        flow = session()
        enrolling = true
        words = null
        run(keys) { it.open(given) }
    }

    /**
     * L9: a link that opened the app. True when it was an invitation link (taken or not), so it goes nowhere else. The
     * app gets its invitation from `status` itself; a link from outside is taken only while this phone's own request
     * is approved and no key is being made (second review: an invitation for someone else could otherwise be slipped
     * in), and the fingerprint question names the account the key is for.
     */
    fun link(link: String, keys: KeyAsk): Boolean {
        if (!link.startsWith("https://$erpHost${Signup.INVITE_PATH}")) return false
        val found = Signup.invitation(link, erpHost)
        offered = null
        when {
            enrolling || busy != null -> trouble = ALREADY_MAKING
            // b102: a test build with no open request of its own: the link waits for More → Test builds only, or (b121, signed
            // out) for the same page in place of the Welcome screens. Nothing of it is used before the tap.
            invitations && found != null && record?.state?.closed != false -> offered = found
            found == null || record?.state != SignupState.APPROVED -> trouble = NOT_ASKED
            else -> enrol(found, keys)
        }
        return true
    }

    /** b121: Back from the invitation page in place of Welcome: the waiting link goes, unused. */
    fun dropOffered() {
        offered = null
    }

    /** "Make my key" again (after a cancelled fingerprint or a lost answer), on the same session. */
    fun makeAgain(keys: KeyAsk) {
        val now = step
        val given = invitation
        if (busy != null || flow == null) return
        if (wipeHolds()) return
        when {
            now is KeyFlow.Step.MakeKey -> {
                // The person saw whose data goes and tapped: the earlier person's data is wiped (Account S24), the
                // request kept, and only then the key made (the wipe takes every sign-in key of the phone).
                if (erases != null) {
                    val asked = record // the wipe clears it here too ([wiped])
                    // P323: an earlier person's wipe that cannot finish now: no key is made (the door says so).
                    if (!account.forgetEarlier(now.userName)) return
                    // Only a request still open is this person's own; a closed one of the earlier person goes with the wipe.
                    asked?.takeIf { !it.state.closed }?.let {
                        store.keep(it)
                        record = it
                    }
                    erases = null
                }
                make(now, keys)
            }
            given != null -> run(keys) { it.open(given) }
        }
    }

    /** 3a: the app signs itself in with its key, then [Account.returned] finishes as for every sign-in. */
    fun signIn(keys: KeyAsk) {
        val who = store.name ?: return
        if (busy != null || !ready) return
        val address = account.begin() ?: return
        dropJar()
        val made = SignInJar().also { jar = it }
        flow = session(made.cookies)
        signedWith = null
        trouble = null
        newKey = false
        run(keys) { it.signIn(address, who) }
    }

    /**
     * "Ask again" after a closed request, "Start again" on a waiting one, "Request access", and "Ask for a new key"
     * (after the person confirmed it). An enrolled key is given up only when it can never sign in again ([newKey]):
     * the sign-in service still holds it until the re-key's new key replaces it. [rekey]: the re-key's form opens
     * instead of the sign-up's; a re-key's own "Ask again" and "Start again" open it too (RK19).
     */
    fun startOver(keys: KeyAsk, rekey: Welcome.ReKey? = null) {
        if (busy != null || enrolling) return
        if (store.enrolled && !newKey) return
        // b109: a key made here and not marked taken while its request is still kept: the service may have taken it (the
        // app stopped between its confirmation and `taken`). `status` is asked first, which repairs it (ENROLLED); only
        // the next tap, once that request was checked, gives it up.
        val open = record
        if (!store.enrolled && store.name != null && open != null && !open.state.closed && checkedBefore != open.signupId) {
            trouble = null
            words = CHECKING
            poll(keys)
            return
        }
        val opens = rekey ?: if (record?.rekey == true) Welcome.ReKey() else null
        if (store.name != null) {
            // b109: the given-up key's record goes too (a re-key proves itself with its new key, never the old one). Its
            // name is forgotten only once the record is gone, so a failed removal is tried again at the next tap.
            if (store.keyId?.let { keys.giveUp(it) } == false) {
                trouble = NOT_GIVEN_UP
                return
            }
            store.forgetKey()
            keyChanged++
        }
        newKey = false
        store.forgetRequest()
        sent = null // the form's copy, with the photo
        rekeySent = null
        drop()
        faceMisses = 0
        record = null
        words = null
        trouble = null
        problems = emptyMap()
        form = opens == null
        rekeyForm = opens
    }

    /**
     * K1: the lock's key was erased (the set misses, a new fingerprint), and every sign-in key with it
     * (`PhoneLock.erase`, which also drops the store's record of it): nothing here still says a key is enrolled, no
     * sign-in or enrolment with the lost key goes on, and the person asks for access again.
     */
    fun keyLost() {
        offered = null
        store.forgetKey()
        keyChanged++
        newKey = false
        flow = null // an answer still on its way is dropped ([run])
        dropJar()
        step = null
        invitation = null
        enrolling = false
        making = false
        attempt++ // a question still open answers into nothing
        enrolName = null
        erases = null
        busy = null
        trouble = null
        drop() // RK24
    }

    /** One session with the sign-in service; [cookies]: the sign-in's own ([SignInJar], P392), a fresh jar for an enrolment. */
    private fun session(cookies: java.net.CookieManager = KeyFlow.newJar()) =
        KeyFlow(http!!, scope!!, bases!!.first, bases.second, account.config.returnAddress, cookies, rest = rest)

    private fun run(keys: KeyAsk, work: (KeyFlow) -> KeyFlow.Step) {
        val session = flow ?: return KeyFlow.note("no-session")
        busy = WORKING
        // P395: it reads again by itself only while it is the session in use and no wipe began.
        val at = wipes
        session.go = { flow === session && at == wipes && !Account.wipeDue(app) }
        // The wait started with [busy]: the line comes after its first minute, never for a step without a key on its way.
        longWaits.postDelayed({ longWait = flow === session && session.keySent }, LONG_WAIT_MS)
        later {
            val next = work(session)
            main { if (flow === session) handle(next, keys) else KeyFlow.note("answer-dropped") }
        }
    }

    private fun handle(next: KeyFlow.Step, keys: KeyAsk) {
        busy = null
        step = next
        val session = flow ?: return
        when (next) {
            is KeyFlow.Step.MakeKey -> {
                enrolName = next.userName
                // Another person's data on this phone: said first, erased only on the person's tap ([makeAgain]).
                val kept = account.user
                if (kept != null && !Account.samePerson(kept, next.userName)) erases = kept else make(next, keys)
            }
            is KeyFlow.Step.Enrolled -> {
                keys.confirmed(next.credentialId)
                keyTaken()
                flow = null
                step = null
                // The person is signed in at once (owner, 26 Nov): one more touch, with the key just made.
                signIn(keys)
            }
            is KeyFlow.Step.SignKey -> keys.sign(next.request) { outcome ->
                // P395: beside a waiting request a new invitation can start meanwhile: the answer is not that session's.
                if (flow !== session) return@sign KeyFlow.note("sign-in key: stale result ignored")
                when (outcome) {
                    is KeyOutcome.Done -> {
                        signedWith = outcome.value.credentialId
                        run(keys) { it.sendSignature(outcome.value) }
                    }
                    KeyOutcome.Gone -> {
                        KeyFlow.note("sign-in key: gone")
                        // P395: the new-phone check is only for a person whose key was in use.
                        val why = if (store.enrolled) KEY_GONE else KEY_LOST
                        store.forgetKey()
                        keyChanged++
                        stopSignIn(why)
                    }
                    // The service named other keys, not this one: as its "no key" refusal, the key is kept and giving
                    // it up is the person's own, confirmed choice ("Ask for a new key").
                    // P395, point 1: an unconfirmed key goes: the service names the account's keys, and this is none of them. Its
                    // name is forgotten, and "deleted" said, only once its record is gone: else the offer stays for another try.
                    KeyOutcome.NotNamed -> {
                        KeyFlow.note("sign-in key: not named")
                        if (store.enrolled) {
                            newKey = true
                            stopSignIn(NOT_NAMED)
                        } else if (store.keyId?.let { keys.giveUp(it) } == false) {
                            stopSignIn(NOT_GIVEN_UP)
                        } else {
                            store.forgetKey()
                            keyChanged++
                            stopSignIn(NOT_HELD)
                        }
                    }
                    KeyOutcome.Cancelled -> {
                        KeyFlow.note("sign-in key: cancelled")
                        stopSignIn(null)
                    }
                    is KeyOutcome.Trouble -> {
                        KeyFlow.note("sign-in key: trouble")
                        // Below Android 12 a lost key and a silent key store look the same (ChipKey.held): the person decides. By the mark,
                        // never by the sentence: a key that was found says the same one and is good.
                        newKey = outcome.sentence == AppKey.NO_COUNT || outcome.sentence == AppKey.DAMAGED || (outcome.mayBeLost && store.enrolled)
                        stopSignIn(outcome.sentence)
                    }
                    KeyOutcome.AlreadyRegistered, KeyOutcome.NotSupported -> stopSignIn(NOT_SIGNED)
                }
            }
            is KeyFlow.Step.Back -> {
                flow = null
                step = null
                val cookies = jar
                jar = null
                val signer = signedWith
                later {
                    // P392: before the code is exchanged, so the start answer that follows finds them.
                    cookies?.let(keep)
                    account.returned(next.link)
                    if (account.door is com.example.erp.core.Door.Out) cookies?.end() // not signed in after all
                    // A key whose enrolment answer was lost signed in, and the server took the code: it is the one now. P395:
                    // only the key that signed; also when just the start answer after it was lost (Stuck with a retry), or the
                    // person would be signed in on a phone that says it holds no key.
                    val id = store.keyId?.takeIf { it.contentEquals(signer) }
                    val door = account.door
                    if (id != null && (door is com.example.erp.core.Door.In || (door is com.example.erp.core.Door.Stuck && door.retry))) main { if (keys.confirmed(id)) keyTaken() }
                }
            }
            is KeyFlow.Step.Stop -> stopped(next, session, keys)
        }
    }

    /**
     * P323 (Opus re-reviews of 8d02ee56a and 798c37461): a sign-out's wipe not finished even when run again: nothing goes
     * to the sign-in service or the server, so the single-use invitation is never spent and no request is sent only to be
     * erased; the person reads the sign-out's own sentence. Finished on the rerun: false, and the tap goes on.
     */
    private fun wipeHolds(): Boolean {
        if (!account.wipeHolds()) return false
        trouble = Account.SIGNOUT_UNFINISHED
        return true
    }

    /** The key of an attempt the service never took (made, not confirmed): deleted, and its record with it. */
    private fun dropUnsent(keys: KeyAsk) {
        val id = store.keyId ?: return
        if (store.enrolled) return
        keys.discard(id)
        store.forgetKey()
        keyChanged++
    }

    private fun make(next: KeyFlow.Step.MakeKey, keys: KeyAsk) {
        if (wipeHolds()) return
        // b122: one key at a time. A tap while its fingerprint question is open makes no second key (a second question
        // would take over the first one's answer).
        if (making && clock() - madeAt < DOUBLE_TAP_MS) return KeyFlow.note("make-key: second tap ignored")
        if (making) KeyFlow.note("make-key: unanswered question dropped")
        making = true
        madeAt = clock()
        val mine = ++attempt
        trouble = null
        // FL18: a new registration in the same session (the first key's answer was lost): the unsent key goes first.
        dropUnsent(keys)
        keys.make(next.request, next.userName) { outcome ->
            if (mine != attempt) {
                // A dropped question answered after all: its key (if one was made) goes, nothing is sent.
                KeyFlow.note("make-key: stale result ignored")
                if (outcome is KeyOutcome.Done) keys.discard(outcome.value.credentialId)
                return@make
            }
            making = false
            when (outcome) {
                is KeyOutcome.Done -> {
                    KeyFlow.note("make-key: done")
                    store.making(next.userName, outcome.value.credentialId)
                    keyChanged++
                    newKey = false // P395: the service's word was on an earlier key
                    KeyFlow.note("send-key")
                    run(keys) { it.sendKey(outcome.value) }
                }
                // b121: one fixed-word line per outcome, so the next try shows whether the key was made at all.
                KeyOutcome.Cancelled -> {
                    KeyFlow.note("make-key: cancelled")
                    trouble = NOT_MADE
                }
                KeyOutcome.Gone -> {
                    KeyFlow.note("make-key: gone")
                    trouble = NOT_MADE
                }
                KeyOutcome.NotNamed -> {
                    KeyFlow.note("make-key: not-named")
                    trouble = NOT_MADE
                }
                // Nothing on this phone can change these: the enrolment ends and the person asks the admin.
                KeyOutcome.AlreadyRegistered -> {
                    KeyFlow.note("make-key: already")
                    endEnrolment(ALREADY)
                }
                KeyOutcome.NotSupported -> {
                    KeyFlow.note("make-key: not-supported")
                    endEnrolment(NOT_SUPPORTED)
                }
                is KeyOutcome.Trouble -> {
                    // AppKey.NOT_KEPT is the one trouble with its own word (the phone could not keep the key's record).
                    if (outcome.sentence == AppKey.NOT_KEPT) KeyFlow.note("make-key: not-kept") else KeyFlow.note("make-key: trouble")
                    trouble = outcome.sentence
                }
            }
        }
    }

    private fun endEnrolment(why: String?) {
        enrolling = false
        making = false
        attempt++ // a question still open answers into nothing
        invitation = null
        flow = null
        step = null
        erases = null
        words = why
        trouble = null
    }

    private fun stopped(stop: KeyFlow.Step.Stop, session: KeyFlow, keys: KeyAsk) {
        KeyFlow.note("stop enrolling=$enrolling refusal=${stop.refusal?.name ?: "none"} again=${stop.again} prompted=${session.prompted}")
        if (enrolling && stop.refusal == FlowRefusal.INVITE_UNKNOWN && unconfirmed()) {
            // The invitation is spent, and this phone holds a key nobody confirmed: the service may have taken it, and only
            // the answer was lost. `status` of an own request says so (enrolled), and the key is confirmed there. P395, point 2:
            // the sign-in with it is offered as well ([tryKey]): without an own request nothing else can tell.
            spent = true
            endEnrolment(if (record?.state?.closed == false) CHECKING else if (tryKey) null else stop.sentence)
            poll(keys)
            return
        }
        if (enrolling) {
            trouble = stop.sentence
            // APP_KEY_REFUSED: the key is deleted here too; the service deleted its copy and the invitation is spent.
            if (stop.refusal == FlowRefusal.KEY) store.keyId?.let { keys.discard(it); store.forgetKey(); keyChanged++ }
            // A refusal ends this invitation: the person waits for a new approval (the next status hands its link).
            if (stop.refusal != null || !stop.again) {
                endEnrolment(stop.sentence)
            } else {
                flow = session
            }
            return
        }
        when (stop.refusal) {
            // The contract's own word that the service no longer accepts this key: it is forgotten at once.
            // b109: its record on the phone goes too; while that fails, the name stays and the next refusal tries again.
            FlowRefusal.SIGN_IN -> if (store.keyId?.let { keys.giveUp(it) } != false) {
                store.forgetKey()
                keyChanged++
            }
            // The service's generic text, which it also says for other reasons than a dead key: the key is kept, and
            // giving it up is the person's own, confirmed choice ("Ask for a new key").
            FlowRefusal.NO_KEY -> newKey = true
            else -> Unit
        }
        flow = null
        stopSignIn(stop.sentence)
    }

    private fun stopSignIn(why: String?) {
        dropJar()
        flow = null
        step = null
        account.stopped(why)
        trouble = why
    }

    /** P323: the stored request; none while a wipe is unfinished: what the wipe could not delete is the earlier person's. */
    private fun ownRecord() = store.record.takeUnless { Account.wipeDue(app) }

    /**
     * [Account.wipe] ran (sign-out, another person): what this desk still held in memory of the sign-up goes too, the
     * form's copy with the photo at once, the request as the wiped store now says ([ownRecord]).
     */
    private fun wiped() {
        wipes++
        sent = null
        rekeySent = null
        shot = null // RK24: the photos at once
        main {
            record = ownRecord()
            offered = null // b102: a link the earlier person opened is not offered to the next
            spent = false // P395: nor the sign-in with a key of theirs that stayed
            newKey = false
            dropJar()
            drop()
            rekeyForm = null
            faceMisses = 0
        }
    }

    private fun keyTaken() {
        store.taken()
        KeyFlow.note("enrolled-saved")
        record = null
        words = null
        enrolling = false
        invitation = null
        keyChanged++
    }

    companion object {
        @android.annotation.SuppressLint("StaticFieldLeak") // the application's context only, as Account's
        @Volatile
        private var one: SignupDesk? = null

        /** The app's one desk: an invitation and a key being made outlive the screen that showed them (as [Account.of]). */
        fun of(context: Context, account: Account): SignupDesk = one ?: synchronized(this) {
            one ?: SignupDesk(
                context, account,
                KeyFlow.bases()?.let { (erp, sso) -> HttpTransport(erp, BuildConfig.VERSION_NAME, sso) },
                AppKey.scope(), KeyFlow.bases(), account.config.host,
                Handler(Looper.getMainLooper()).let { h -> { block: () -> Unit -> h.post(block) } },
                // P392: only a build with Chat and Mail has further sign-ins to make; any other drops the cookies at once.
                keep = if (BuildConfig.CHAT_AND_MAIL) OneSignIn.of(context, account)::keep else SignInJar::end,
            ).also { one = it }
        }

        const val SENDING = "Sending your request…"
        const val WORKING = "Talking to the login service…"

        /** P395: under [WORKING] after the first minute of a wait for the key's answer. */
        const val STILL_TRYING = "No answer yet. The app keeps trying for a few minutes. Please keep it open."
        const val LONG_WAIT_MS = 60_000L
        const val LOST = "No answer came back, so the app cannot tell whether your request arrived. Tap Send again: it is the same request, so it is counted once."
        const val NO_CONNECTION = "No connection, so nothing was sent. Send it when you have signal."
        const val UNREADABLE = "The answer could not be read, so nothing was changed. Try again; if it stays, ask your admin."
        const val CANNOT_CHECK = "Cannot check right now: no connection. The app asks again by itself while this screen is open."
        const val NOT_ASKED = "That link is not for a request sent from this phone, so it was not used."
        const val ALREADY_HOLDS = "This phone already holds your sign-in key."
        const val NOT_GIVEN_UP = "The old key could not be removed from this phone. Try again; if it stays, ask your admin."
        /** No key was made: the page's own [button] and Android's box are the way on (P386). */
        fun notMade(button: String) = "No key was made. Tap \"$button\", then use your finger when the fingerprint box opens."

        val NOT_MADE = notMade("Make my key")

        /** b122: taps closer than this to a key's question opening are one tap. */
        const val DOUBLE_TAP_MS = 1500L
        const val ALREADY = "The login service already holds a key from this phone for this account. Ask your admin to approve your request again."
        const val ALREADY_MAKING = "A key is being made already, so that link was not used."
        const val CHECKING = "Checking whether your key was taken…"
        const val NO_SPACE = "This phone could not keep the app's own number. Free some space on the phone and try again."
        const val NOT_SUPPORTED = "The login service does not take the kind of key this phone makes. Ask your admin."
        const val NOT_SIGNED = "The phone's key could not sign this. Try again; if it stays, ask your admin."
        const val NOT_NAMED = "The login service did not ask for this phone's key, so nothing was signed. Try again; if it stays, ask your admin."
        /** P395: an unconfirmed key that the phone's chip no longer has (a fingerprint was added). */
        const val KEY_LOST = "The key on this phone is gone. Ask your admin to approve your request again."

        /** P395: an unconfirmed key the service does not name. */
        const val NOT_HELD = "The login service does not have this phone's key, so the key was deleted from this phone. Ask your admin to approve your request again."
        const val KEY_GONE = "This phone has no sign-in key that the login service accepts any more. To get a new one, tap I had the app before and prove it's you with your face."
        const val ASKING_CUE = "Getting the face check…"
        const val CHECKING_NOW = "Still checking. Please wait a moment and try again."
        const val SENDING_FACE = "Sending the photos…"
        const val CUE_LOST = "No answer came back, so the face check did not start. Tap Take the face check again."
        // S8c (approved 8 Dec): "Check now" is on the waiting screen, "Send the photos again" no longer.
        const val FACE_LOST_STOPPED = "The answer did not arrive. Tap Check now to see if your photos arrived. If the face check is still needed, tap Take the face check."
        const val FACE_LOST = "No answer came back, so the app cannot tell whether your photos arrived. Tap Send the photos again: it is the same check, so it is counted once."
        const val CUE_RAN_OUT = "The time for the face check ran out, so nothing was sent. Tap Take the face check for a new one."

        /** The picture's own size, read from the data URL without making a bitmap. (0, 0) when it is not a picture. */
        fun photoSize(photo: String?): Pair<Int, Int> {
            val data = photo?.substringAfter(",", "") ?: return 0 to 0
            val bytes = try {
                Base64.decode(data, Base64.NO_WRAP)
            } catch (e: IllegalArgumentException) {
                return 0 to 0
            }
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            return maxOf(0, bounds.outWidth) to maxOf(0, bounds.outHeight)
        }
    }
}
