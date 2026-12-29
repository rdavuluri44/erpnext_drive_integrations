package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.After
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.BackgroundSend
import com.example.erp.core.AttendanceRefusal
import com.example.erp.core.Doing
import com.example.erp.core.Capture
import com.example.erp.core.CheckInSite
import com.example.erp.core.Cue
import com.example.erp.core.CueAnswer
import com.example.erp.core.CueSeen
import com.example.erp.core.FaceMark
import com.example.erp.core.HeldStep
import com.example.erp.core.StepRenewals
import com.example.erp.core.Agreement
import com.example.erp.core.Enrolled
import com.example.erp.core.FacePerson
import com.example.erp.core.Identified
import com.example.erp.core.People
import com.example.erp.core.Unanswered
import com.example.erp.core.Unread
import com.example.erp.core.Fence
import com.example.erp.core.Format
import com.example.erp.core.HrRead
import com.example.erp.core.LateSave
import com.example.erp.core.LostNext
import com.example.erp.core.NoPlace
import com.example.erp.core.OwnAction
import com.example.erp.core.OwnEntry
import com.example.erp.core.OwnFacts
import com.example.erp.core.Outcome
import com.example.erp.core.Outbox
import com.example.erp.core.Pending
import com.example.erp.core.PlaceKind
import com.example.erp.core.PlaceLine
import com.example.erp.core.PlaceRead
import com.example.erp.core.Recovery
import com.example.erp.core.SaveResult
import com.example.erp.core.Tone
import java.time.LocalDateTime
import java.util.UUID

/**
 * Reads where the phone is, once, and answers with a place or with why there is none (permission refused, location
 * off, no fix in time). For the lead to wire: the platform's own LocationManager, "precise location while using the
 * app", a fresh fix (never a stored one), the phone's own "made up" mark, and the phone's clock at the fix.
 */
fun interface PlaceReader {
    fun read(done: (PlaceRead) -> Unit)
}

/**
 * Takes one photo inside the app (never from the gallery) and answers with it as a data URL
 * (`data:image/jpeg;base64,...`), or null when the person gave up or the camera is not allowed. [selfie]: the front
 * camera. For the lead to wire with the camera piece; until then a stand-in answers.
 */
fun interface PhotoTaker {
    fun take(selfie: Boolean, done: (photo: String?) -> Unit)

    /**
     * A live face capture (plan of 1 Dec 2026: the face trial's capture screen, no "take a photo" button): of [who]
     * (oneself, or the worker the supervisor opened), or, with [who] null and [candidates], of whichever of them the
     * phone recognises (marking the team by face). Answers with the photo and what the phone's face check said, or
     * null when the person gave up. Where the phone has no face check (a stand-in, the regular install), only a photo.
     * [run]: the team's capture session (P155), which the face check counts its failed checks into; null for oneself.
     */
    fun face(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, run: CaptureRun? = null, done: (FaceShot?) -> Unit) = take(selfie) { done(it?.let(::FaceShot)) }

    /**
     * P172 (O30): the own check-in's selfie and its [cue], of [who] (null: a live photo only). The shot names the cue
     * only when the camera saw it done; by default no camera judges a step, so nothing is ever sent from here. How the
     * photo and the step are bound differs (security review S2):
     * - without the face files (`FaceCamera`): the photo is taken after the step, while the same face has stayed in
     *   view without a break since it (`CueJudge`), within `CueJudge.HOLD_MS`;
     * - with the face files (`FaceCheck`, the trial's session): the photo is taken from the straight-on reading
     *   (LOOK) before the step; what binds it to the step is the last straight-on reading after the step (AGAIN),
     *   which must be the same face as the readings the photo came from.
     */
    /** P318: the face check of oneself at the self check-in (calm hints, the check-in's voice); a fake: [face]. */
    fun ownFace(who: FaceWho, done: (FaceShot?) -> Unit) = face(true, who, emptyList(), null, done)

    fun cued(cue: Cue, who: FaceWho?, done: (FaceShot?) -> Unit) = if (who == null) take(true) { done(it?.let(::FaceShot)) } else face(true, who, emptyList(), null, done)

    /**
     * b136 (O45-O48): the online check-in's selfie, camera first: the camera opens, finds one steady face, and only
     * then asks [ask] for the server's step; when the step runs out before the photo is handed on it asks again by
     * itself, the camera still open. The shot names the step it was taken for ([FaceShot.step]), only a photo taken
     * after that step's answer. [ask] answering null (no step, or no new one allowed) ends the capture with null.
     * By default (a stand-in) the step is asked first and the photo follows, as before.
     */
    fun stepped(ask: StepAsk, who: FaceWho?, done: (FaceShot?) -> Unit) = ask.ask(false) { held ->
        if (held == null) done(null) else cued(held.step.cue, who) { shot -> done(shot?.let { FaceShot(it.photo, it.verdict, it.cue, held) }) }
    }
}

/** b136: asks the server's step for the camera; answers on the main thread with the step, or null (the screen says why). */
fun interface StepAsk {
    /**
     * [byPerson]: asked because the person tapped "Again" after a failed face check; such a step is not one of the
     * automatic new steps of [StepRenewals].
     */
    fun ask(byPerson: Boolean, done: (HeldStep?) -> Unit)

    /** The face check's reason after a failed capture ([words]), said instead of the step's if the camera closes without a photo. */
    fun faceFailed(words: String) {}
}

/** Whose face a capture must be: the employee ID (the face record's label) and the name shown and spoken, if known. */
class FaceWho(val employee: String, val name: String?)

/** `face_identify` against the server (P155; `core` `FaceIdentify`), its answer on the main thread. */
fun interface FaceIdentifier {
    fun identify(site: String, photo: String, attemptId: String, employee: String?, sessionAttempts: List<String>, done: (Identified) -> Unit)
}

/**
 * A worker's face through the server (P155; `core` `FaceRegistration`), each answer on the main thread: [agreement]
 * (null: not loaded); [people] the workers of the caller's sites from `face_people` (null: not readable); [save] one
 * saving face call (`face_enrol`, `face_reregistration_request`) with its arguments.
 */
class FaceRegistrar(
    /** The agreement, or null; and why it could not be read (null: its answer could not be understood). */
    val agreement: (done: (Agreement?, unread: Unread?) -> Unit) -> Unit,
    val people: (done: (People) -> Unit) -> Unit,
    val save: (method: String, args: Map<String, String?>, done: (Enrolled) -> Unit) -> Unit,
)

/** The face saves not answered finally yet, each with its exact arguments and ID (R4): for the session, cleared at sign-out. */
internal val ServerFaceUnanswered: MutableMap<String, Unanswered> = androidx.compose.runtime.mutableStateMapOf()

/**
 * The capture session of My team (`core` `Capture`), held by the screen and counted into by the face check, with the
 * [site] and the [server] that decide each capture (null: not wired here, so nothing is marked present by face).
 */
class CaptureRun {
    var session by mutableStateOf(Capture())
    var site: String? = null
    var server: FaceIdentifier? = null

    /**
     * Without signal (X1-X3; `core` `TeamOffline`): the faces held on this phone, matched with the server's limits,
     * decide in place of [server]; null with signal, or where marking without signal is not open.
     */
    var phone: com.example.erp.core.HeldMatch? = null

    /** X2, X3: each failed check of the session without signal, on the phone's clock (sent as its `device_at`). */
    val failedAt: MutableMap<String, LocalDateTime> = mutableMapOf()
}

/** A face capture's answer: the photo, and what the phone's face check said (null where there is no face check). */
class FaceShot(
    val photo: String, val verdict: FaceVerdict? = null, /** O30: the check-in's step, only when the camera saw it done. */ val cue: Cue? = null,
    /** b136 (O48): the server's step this photo was taken after; null where none was asked. */
    val step: HeldStep? = null,
)

/**
 * What the phone's face check said (the rules for picks and one's own check-in, `core` `FacePicks`).
 * [accepted]: recorded as [employee]; otherwise it is not recorded as that person, and [words] say why and who sees it.
 * [toPm]: the capture goes to the project manager (and HR where [words] say so). The words never name another person.
 * [mark]: how an accepted team capture chose the worker (by face, or a hand mark with its failed attempt IDs).
 */
class FaceVerdict(val accepted: Boolean, val employee: String?, val words: String, val toPm: Boolean, val mark: FaceMark? = null)

/** Every tap in own and team attendance that reaches outside the screen. */
class AttendanceActions(
    /** The app's fingerprint question, showing what is signed; [done] gets true only after a real match. */
    val sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit,
    /**
     * Sends through the app's one [com.example.erp.core.Saver] and calls [done] with the server's answer, never
     * before, and with the refusal's `code` when the server gave one ([com.example.erp.core.RefusalCodes]).
     */
    val save: (id: String, action: String, method: String, args: Map<String, String?>, done: (SaveResult, code: String?) -> Unit) -> Unit,
    val place: PlaceReader,
    val photo: PhotoTaker,
    /** Asks the server again for what the screens show; called after every answer that changed something. */
    val refresh: () -> Unit,
    /** Opens the phone's own settings (location, clock); null where there is nothing to open. */
    val phoneSettings: (() -> Unit)?,
    /** The server's face check of the team (P155); null where it is not wired (a stand-in). */
    val identify: FaceIdentifier? = null,
    /** The phone's clock, for how old a place is (O28); a test holds it. */
    val now: () -> LocalDateTime = LocalDateTime::now,
    /** P172: the own check-in's step and the phone's key; null in a stand-in, which signs nothing. */
    val key: CheckInKey? = null,
    /** b42: `request_status` of a lost answer's key (a blocking call); null in a stand-in, which asks nothing. */
    val status: ((key: String) -> com.example.erp.core.RequestStatus?)? = null,
    /**
     * The outbox (core `Outbox`, I1-I8): an own check-in or check-out without signal, or one whose answer was lost, is
     * kept sealed and sent by itself later. Null where nothing is kept (a stand-in, My team).
     */
    val outbox: OutboxStore? = null,
    /** R6 (core T33): "Show next 500" of a site's team; null where the team has no more pages to read (a stand-in). */
    val more: ((site: String) -> Unit)? = null,
    /** b120: More, This phone (its sign-in key and Sign out); null where it is not wired (a stand-in). */
    val toPhone: (() -> Unit)? = null,
)

/**
 * P172 (O29-O35): what the signed own check-in needs from outside the screen: [cue] asks `check_in_cue`, answered on
 * the main thread; [sign] has the app's own sign-in key sign `unformat-check-in-v1\n` + the JSON bytes this `signed`
 * text decodes to (CI-2) after one fingerprint (`AppKey.sign`, purpose CHECK_IN), answered on the main thread.
 */
class CheckInKey(
    val cue: (done: (CueAnswer) -> Unit) -> Unit,
    val sign: (signed: String, done: (KeyOutcome<ByteArray>) -> Unit) -> Unit,
    /**
     * b107: whether this phone holds the person's sign-in key (the This phone row's `SignupStore.enrolled`), read at the
     * tap. False: the own check-in and check-out are refused before the place, the camera or a fingerprint, with or
     * without signal, and nothing is kept: the server takes them only from the phone that holds the key (P172).
     */
    val held: () -> Boolean,
    /**
     * b97: the one fingerprint of a save kept to send later ([KeyQuestions.late]): the late document signed under its
     * kind, or, where the key cannot sign, the plain question ([LateAnswer.Confirmed]). Null: the plain question only.
     */
    val signLate: ((what: String, late: LateSave, document: String, done: (LateAnswer) -> Unit) -> Unit)? = null,
    /** b136: the phone's steady clock (ms) the step's time is counted on; a test holds it. */
    val steady: () -> Long = { android.os.SystemClock.elapsedRealtime() },
)

/** O35: what the key's answer says when nothing was signed. */
internal fun keyTrouble(outcome: KeyOutcome<*>): String = when (outcome) {
    KeyOutcome.Cancelled -> NOT_SIGNED
    KeyOutcome.Gone -> NO_KEY
    is KeyOutcome.Trouble -> outcome.sentence + " Nothing was sent."
    else -> Attendance.NOT_SIGNABLE
}

internal const val NOT_SIGNED = "Not signed. Nothing was sent."
internal const val NO_KEY = "This phone holds no sign-in key for you, so the check-in cannot be signed. Nothing was sent. Ask your admin for a new key."
internal const val NO_SELFIE = "No selfie was taken. Nothing was sent."

/** P318 (owner, #225 20 Dec): the camera closed after failed face checks; the no-live-face case says how to do better. */
internal const val NO_LIVE_FACE_CLOSED = "No good live face was seen. Nothing was sent. Try again in good light, facing the camera."

internal fun closedFace(face: String): String =
    if (face == com.example.erp.face.NO_LIVE_FACE) NO_LIVE_FACE_CLOSED else "$face Nothing was sent."

/**
 * b107: said at the tap on a phone without the person's sign-in key; nothing was taken, signed or kept. b109: the way
 * that exists in a real build: This phone offers none (its invitation tool is test-only); the signed-out Welcome screen's
 * "I had the app before" makes a new key with the face check.
 */
internal const val NO_KEY_WAY = "Sign out, then choose \"I had the app before\", or ask your admin."
internal const val NO_KEY_HERE_IN = "This phone does not hold your sign-in key, so it cannot check you in. Nothing was kept. $NO_KEY_WAY"
internal const val NO_KEY_HERE_OUT = "This phone does not hold your sign-in key, so it cannot check you out. Nothing was kept. $NO_KEY_WAY"

/** b120: [trouble] is the tap's own no-key refusal (shown by [NoKeyHere] already when the screen knows it). */
private fun noKeyWords(trouble: String?) = trouble == NO_KEY_HERE_IN || trouble == NO_KEY_HERE_OUT

/** b120: the one plain button in place of a signed one on a phone without the key: More, This phone. */
internal const val OPEN_THIS_PHONE = "Open This phone"

/**
 * b120 (Samsung, 15 Dec): on a phone without the person's sign-in key ([CheckInKey.held]) the refusal shows as soon as
 * the screen opens, in place of the check-in or check-out button, with one way on: This phone. The tap's own refusal
 * (`noKeyHere`, before the place, the camera or a fingerprint) stays as it is.
 */
@Composable
private fun NoKeyHere(words: String, toPhone: (() -> Unit)?) {
    RefusalNotice(words, report = false) // P388: a state of this phone, shown at every opening
    if (toPhone != null) OutlineButton(OPEN_THIS_PHONE, toPhone)
}

/** The fingerprint question of the signed check-in (O35). */
internal const val SIGN_CHECK_IN = "Sign your check-in"

/** One request as it was sent: a retry sends exactly this again, under the same ID. [what] says it in words. */
class Unsent(
    val key: String, val id: String, val action: String, val method: String, val args: Map<String, String?>, val what: String,
    /** O27: sent with `no_location: true` (an own check-in or check-out without a place). */
    val noLocation: Boolean = false,
    /** O37: signed by the phone's key already: Try again sends it as it is, with no second fingerprint. */
    val signed: Boolean = false,
    /** I7: the document of an own check-in or check-out (`Outbox.ownDoc`): kept in the outbox after a lost answer. */
    val doc: String? = null,
    /** OB7: a signed check-in's `<signed>.<signature>`, for the header while it waits. */
    val header: String? = null,
    /** OB13 (b75): the phone's time when the person made it, for "Check-in sent (made at 08:57)." */
    val madeAt: LocalDateTime? = null,
    /** b90: a team mark's `capture_id`, the key the server keeps `save_capture` under (API.md), so the outbox's ID. */
    val captureId: String? = null,
)

/** b90: the ID the outbox keeps [this] under and asks `request_status` with: a team mark's capture ID, else the request ID. */
internal val Unsent.outboxId: String get() = captureId ?: id

/**
 * The request IDs of what the server has not accepted yet, and the one request that got no answer. Held outside the
 * screens by whoever shows them, so leaving and coming back keeps them: a retry is the same request, never a second
 * one. A new ID is made only after the server accepted. In memory only; an own check-in or check-out without its answer
 * is also sealed in the outbox (its selfie with it) until the server answered it or its minutes passed (core `Outbox` OB8).
 */
class AttendanceDraft(private val newId: () -> String = { UUID.randomUUID().toString() }) {
    private val ids = mutableMapOf<String, String>()

    /** A request that got no answer, so it may have arrived: only "Try again" and "Discard" until it is settled. */
    var unanswered by mutableStateOf<Unsent?>(null)
        private set

    /** OB13 (review of b75): the outbox took [unanswered] when its answer was lost, so the outbox settles it, not Try again. */
    var inOutbox by mutableStateOf(false)
        private set

    /** The one ID for [key] (an entry, a check-out, a send) until the server accepted it. */
    fun id(key: String): String = ids.getOrPut(key, newId)

    fun noAnswer(request: Unsent, kept: Boolean = false) {
        unanswered = request
        inOutbox = kept
    }

    /** The server answered. Accepted: the next request for [key] is a new one. Refused: the ID is not used up. */
    fun answered(key: String, accepted: Boolean) {
        if (unanswered?.key == key) unanswered = null
        if (accepted) ids.remove(key)
    }

    fun forget(key: String) {
        ids.remove(key)
    }

    /** The person gave up an unanswered request on this phone; it may still exist on the server. */
    fun discard() {
        unanswered?.let { ids.remove(it.key) }
        unanswered = null
    }

    /** At sign-out. */
    fun clear() {
        unanswered = null
        ids.clear()
    }
}

internal const val NO_CONNECTION_NOW = "No connection: this cannot be recorded now. Nothing is kept on this phone to send later."

/** Without signal, with the outbox: a check-in or check-out is kept on the phone (I6). */
internal const val NO_CONNECTION_KEPT = "No connection. A check-in or check-out is saved on this phone and sent by itself when there is signal. It counts only when the company system answers."

/** Without signal, `check_in_offline_allowed` off: only a check-out is kept on the phone. */
internal const val NO_CONNECTION_OUT_KEPT = "No connection: a check-in cannot be recorded now. A check-out is saved on this phone and sent by itself when there is signal. It counts only when the company system answers."

/** The line without signal, from the same flags that decide the buttons offered. */
internal fun offlineWords(keepsIn: Boolean, keepsOut: Boolean): String = when {
    keepsIn && keepsOut -> NO_CONNECTION_KEPT
    keepsOut -> NO_CONNECTION_OUT_KEPT
    else -> NO_CONNECTION_NOW
}

/** A start answer came while the check-in or check-out was being made: its time no longer matches the server's. */
internal const val SERVER_TIME_CHANGED = "The time was checked again just now, so nothing was saved. Please check in or out again."

/** No start answer ever gave the server's time, so an offline time could not be corrected (API.md "A time"). */
internal const val NO_SERVER_TIME = "The phone has not checked the time with the company system yet, so nothing can be saved to send later. Check in once where there is signal."

/**
 * I1, I2: the outbox's item for [request], made now on the phone's clock [now]; null when it is not an own check-in or
 * check-out. [offsetS]: the server's clock minus the phone's then (offline); [online]: sent with a connection, its answer lost (OB8).
 */
internal fun pendingOf(request: Unsent, user: String, now: LocalDateTime, tried: Boolean, limitMs: Long, offsetS: Long? = null, online: Boolean = false): Pending? {
    val doc = request.doc ?: return null
    if (!Outbox.keeps(request.method)) return null
    val made = now.atZone(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli()
    return Pending(request.outboxId, request.method, request.args, request.what, doc, request.key, user, made, limitMs, tried, request.header, offsetS = offsetS, online = online)
}
internal const val ASKING_STEP = "Getting your check-in step."
internal const val SENDING = "Sending. It counts only when the company system answers."
private const val NO_ANSWER = "No answer came."

internal fun attendanceKind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

private fun placeKind(kind: PlaceKind) = when (kind) {
    PlaceKind.INSIDE -> StatusKind.OK
    PlaceKind.OUTSIDE, PlaceKind.INEXACT -> StatusKind.WARN
    PlaceKind.NO_FENCE, PlaceKind.WORK_FROM_HOME -> StatusKind.INFO
    PlaceKind.MISSING -> StatusKind.NONE
    PlaceKind.MADE_UP -> StatusKind.BAD
}

/**
 * Sends one request and sorts the answer: accepted, refused (the ID stays for the corrected request), or no answer
 * at all (kept as [AttendanceDraft.unanswered]). Nothing is reported as done before the server's answer.
 */
private fun refused(draft: AttendanceDraft, request: Unsent, answer: SaveResult, code: String?, onRefused: (SaveResult, String?) -> Unit) {
    draft.answered(request.key, accepted = false)
    // P157: an ID used for other content, or by someone else, is spent: the next try is a new request.
    if (com.example.erp.core.Requests.newIdNeeded(code)) draft.forget(request.key)
    onRefused(answer, code)
}

internal fun sendOnce(
    draft: AttendanceDraft, actions: AttendanceActions, request: Unsent, sign: Boolean,
    onSending: (Boolean) -> Unit, onTrouble: (String?) -> Unit, onRefused: (SaveResult, String?) -> Unit, onDone: (SaveResult) -> Unit,
    /** Checked just before the send, after any fingerprint question: false sends nothing (O28, the place's age). */
    stillGood: () -> Boolean = { true },
    /** OB8: how long a lost own check-in or check-out stays in the outbox (its place's age, `location_max_age_minutes`). */
    onlineLimitMs: Long = Outbox.onlineLimitMs(null),
    /**
     * b56 review S2: kept on this phone to be sent by itself (a slow-down, or a refusal without a lasting code): the
     * screen says so ([Outbox.KEPT]) instead of "no answer"; its words, when not the screen's own (P216: paused). Null:
     * shown as an unanswered request (the team's marks).
     */
    onKept: ((String?) -> Unit)? = null,
    /** b78: true while this request's fingerprint question is open, so a page left closes it (FingerprintQuestion). */
    onAsking: (Boolean) -> Unit = {},
    /** b78: this page's question is open now; a second tap asks nothing (and so never clears the flag of the first). */
    isAsking: () -> Boolean = { false },
    /**
     * b90 (cleanup 3.55: automatic, no human retry): a lost answer the outbox took is the screen's to say
     * (My team's marks), not a "No answer yet" page: the draft gives its ID up to the outbox, and this is called. Null:
     * the own check-in's page (OB13).
     */
    onLostKept: (() -> Unit)? = null,
) {
    onTrouble(null)
    val go = go@{
        if (!stillGood()) return@go
        onSending(true)
        actions.save(request.id, request.action, request.method, request.args) { answer, code ->
            onSending(false)
            // I2, I4, OB8: an own check-in or check-out without its answer is kept in the outbox for its place's minutes,
            // asked `request_status` and sent again by itself; a final answer here takes it out again.
            // [tried] false: nothing reached the server (b56: asked to slow down), so its first send asks nothing first.
            // True when the outbox took it and [onLostKept] said so (nothing more to show).
            val lost = { tried: Boolean ->
                val kept = actions.outbox?.let { box -> box.user()?.let { me -> pendingOf(request, me, actions.now(), tried = tried, limitMs = onlineLimitMs, online = true)?.let(box::keep) } } == true
                if (kept && onLostKept != null) {
                    draft.answered(request.key, accepted = false)
                    // I1: the outbox holds its ID now.
                    draft.forget(request.key)
                    onLostKept()
                    true
                } else {
                    draft.noAnswer(request, kept)
                    false
                }
            }
            // S2: kept and said so; the outbox looks again in a second, so the send is timed by itself (S1, OB12).
            val keep = { tried: Boolean, why: String?, words: String? ->
                val box = actions.outbox
                val item = box?.user()?.let { me -> pendingOf(request, me, actions.now(), tried = tried, limitMs = onlineLimitMs, online = true) }
                if (onKept != null && box != null && item != null && box.keep(item)) {
                    draft.answered(request.key, accepted = false)
                    // I1: the outbox holds its ID now.
                    draft.forget(request.key)
                    box.sendIn(com.example.erp.core.Spread.MIN_MS)
                    onKept(words)
                } else if (!lost(tried)) onTrouble(why)
            }
            // OB10 (opus B1): a refusal clears a waiting save only for a lasting code the server named; else it waits. A
            // new tap refused with a code the app does not know still shows the server's words (nothing waited yet).
            val waiting = actions.outbox?.waiting?.any { it.id == request.outboxId } == true
            val waits = Outbox.keeps(request.method) && !Outbox.lasting(request.method, code, answer.framed) && (code == null || waiting)
            when (answer.outcome) {
                Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                    actions.outbox?.remove(request.outboxId)
                    draft.answered(request.key, accepted = true)
                    onDone(answer)
                    actions.refresh()
                }
                // Refused as not safe: nothing left the phone, so it is no unanswered request ("may already have arrived"):
                // the person reads why; the request keeps its ID for the next try.
                Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> when {
                    answer.unsafe -> onTrouble(answer.sentence)
                    // P216: paused by the server (a refused renewal: nothing was done): kept, not tried, sent by itself, and
                    // said so (My team's marks too, b90). Where nothing keeps it (a stand-in): "Try again later", the ID kept.
                    answer.paused -> keep(false, answer.sentence, Outbox.PAUSED_KEPT)
                    else -> if (!lost(true)) onTrouble(NO_ANSWER)
                }
                // P157: the first call with this ID still runs. "Try again" resends this request exactly as it was, since
                // a payload made anew (a fresh place, a fresh time) would be another request (`request_id_mismatch`).
                Outcome.REFUSED -> when {
                    // b56 (review B1, S2): asked to slow down (a 429, or the phone's own hold): kept as waiting, sent later.
                    answer.slowDown -> keep(false, answer.sentence, null)
                    code == "in_progress" -> if (!lost(true)) onTrouble(com.example.erp.core.Requests.sentence(code))
                    waits -> keep(true, Outbox.NOT_TAKEN_YET, null)
                    else -> {
                        actions.outbox?.remove(request.outboxId)
                        refused(draft, request, answer, code, onRefused)
                    }
                }
                Outcome.NOT_ALLOWED -> if (waits) keep(true, Outbox.NOT_TAKEN_YET, null) else {
                    actions.outbox?.remove(request.outboxId)
                    refused(draft, request, answer, code, onRefused)
                }
                Outcome.NOT_SIGNED_IN -> refused(draft, request, answer, code, onRefused)
            }
        }
    }
    if (sign) {
        if (isAsking()) return
        onAsking(true)
        actions.sign(request.what) { signed, why -> onAsking(false); if (signed) go() else onTrouble(why ?: NOT_SIGNED) }
    } else go()
}

/** Every attendance screen is one scrolling page in one readable column, so nothing is squeezed at any size. */
@Composable
internal fun AttendancePage(content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

/** The place in words and the way to read it again. [place] null: still being read. */
@Composable
internal fun PlacePart(fence: Fence?, siteLabel: String, place: PlaceRead?, actions: AttendanceActions, onRead: () -> Unit, workFromHome: Boolean = false, next: com.example.erp.core.PlaceNext = com.example.erp.core.PlaceNext.DONE) {
    val line = place?.let { Attendance.placeLine(fence, siteLabel, it, workFromHome) }
    Eyebrow("Where you are")
    if (line == null) Status(StatusKind.WAIT, Recovery.FINDING) else Status(placeKind(line.kind), line.words)
    // b42: what the app is looking for by itself ([next] from keepFindingPlace, on its clock); a read by hand stays as a quiet action, the full
    // button only where the person must act first (the permission). Walk R7: no blame on the settings for no fix.
    Recovery.placeWaiting(next, place)?.let { Status(StatusKind.WAIT, it) }
    if (place is PlaceRead.Missing && place.why == NoPlace.PERMISSION_REFUSED) OutlineButton("Read the place again", onRead) else SmallAction("Read the place again", onRead)
    if (place is PlaceRead.Missing && place.why in setOf(NoPlace.PERMISSION_REFUSED, NoPlace.LOCATION_OFF) && actions.phoneSettings != null) OutlineButton("Phone settings for location", actions.phoneSettings)
}

/**
 * After a send without an answer: the request as it was sent, unchangeable, with only "Try again" and "Discard". OB13
 * (b75): while the outbox holds it ([held], an own check-in or check-out) the phone sends it by itself under the same
 * request ID: the page says so and offers only the way back ([onHome]).
 */
@Composable
internal fun UnansweredView(request: Unsent, trouble: String?, sending: Boolean, online: Boolean, signed: Boolean, checkWhere: String, onBack: () -> Unit, onRetry: () -> Unit, onDiscard: () -> Unit, lost: LostNext? = null, held: Boolean = false, onHome: () -> Unit = onBack) = AttendancePage {
    TopBar(onBack = onBack)
    Text("No answer yet", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    if (held) {
        Status(StatusKind.WAIT, Outbox.lostWaitingWords(request.method, online))
        Panel { Text(request.what, style = MaterialTheme.typography.titleMedium) }
        OutlineButton("Back to my attendance", onHome)
        return@AttendancePage
    }
    Notice(
        StatusKind.WARN,
        "This was sent, but no answer came, so it may already have arrived. Try again sends exactly the same request and cannot record it twice. " +
            "Discard forgets it on this phone only: it may still have arrived, so check $checkWhere.",
    )
    Panel { Text(request.what, style = MaterialTheme.typography.titleMedium) }
    if (trouble != null) RefusalNotice(trouble)
    // b42: what `request_status` said (A rows); nothing is sent by itself.
    when (lost) {
        LostNext.ASK_AGAIN -> Status(StatusKind.WAIT, Recovery.ASKING)
        LostNext.PERSON -> Notice(StatusKind.NONE, Recovery.NOT_RECEIVED)
        else -> Unit
    }
    when {
        sending -> Status(StatusKind.WAIT, SENDING)
        !online -> Notice(StatusKind.NONE, "No connection: you can try again when you have signal.")
        else -> MainButton(if (signed) "Try again with your fingerprint" else "Try again", onRetry)
    }
    OutlineButton("Discard", onDiscard, danger = true)
}

/**
 * My attendance: the site and the shift the server names (never chosen by the person), where the phone is ("inside
 * the site", "about N m outside", "no location": for the person to know; the server decides), one button "Check in"
 * or "Check out", a selfie only where the site wants one, the result as the server answered it, and "My days".
 * Built in: a place the phone marks as made up, or no place at all, is sent with its mark, never with invented
 * numbers; a rejected check-in (and an older returned one) is final: there is no return for correction (P155);
 * every save carries a request ID kept until the server answered, and after a lost answer the request is
 * locked to "Try again" and "Discard". The person's own check-in and check-out are their own act in an
 * app that is already unlocked: they are signed with the fingerprint only where the setting asks for it (B33, off by
 * default). How a check-in not yet approved is worded follows B30. Without a connection nothing is recorded and
 * nothing is kept to send later (the waiting list is a later piece).
 */
@Composable
fun AttendanceScreen(facts: OwnFacts, actions: AttendanceActions, onLeave: () -> Unit, draft: AttendanceDraft = remember { AttendanceDraft() }, settings: AppSettings = AppSettings.DEFAULTS) {
    var siteName by rememberSaveable { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<String?>(null) }
    // How [result] is shown: kept on this phone (WAIT), discarded (WARN), else recorded (OK). Never read from its words.
    var resultKind by remember { mutableStateOf(StatusKind.OK) }
    var refusal by remember { mutableStateOf<AttendanceRefusal?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var sending by remember { mutableStateOf(false) }
    var askingStep by remember { mutableStateOf(false) }
    // b78: the app's fingerprint question for an own check-in or check-out is open; a page left closes it.
    var asking by remember { mutableStateOf(false) }
    DisposableEffect(Unit) { onDispose { FingerprintQuestion.left(asking) } }
    var place by remember { mutableStateOf<PlaceRead?>(null) }
    // The server asked for a selfie the site's settings did not announce (`photo_needed`).
    var selfieAsked by remember { mutableStateOf(false) }
    // OB13 (b75): a lost own check-in or check-out the outbox sends by itself, followed after the page was left for home.
    var followed by remember { mutableStateOf<Unsent?>(null) }
    // The request ID whose words [result] shows (the kept words of a slow-down), so [followed] never replaces another's.
    var resultFor by remember { mutableStateOf<String?>(null) }
    val waiting = settings.attendanceUnapprovedWaiting
    val fingerprint = settings.ownRequestFingerprint
    val sites = facts.sites.orEmpty()
    val site = sites.firstOrNull { it.name == siteName } ?: sites.firstOrNull()

    fun readPlace() {
        place = null
        actions.place.read { place = it }
    }
    // b120: without the sign-in key nothing can be recorded here, so the place is neither read nor asked for.
    val noKey = actions.key?.held?.invoke() == false
    LaunchedEffect(noKey) { if (!noKey) readPlace() }
    // b120: the key is held again (made under This phone): an earlier tap's no-key words are no longer true.
    LaunchedEffect(noKey, trouble) { if (!noKey && noKeyWords(trouble)) trouble = null }

    fun home() {
        result = null
        resultFor = null
        resultKind = StatusKind.OK
        refusal = null
        trouble = null
    }

    /** O28: a place too old for `location_max_age_minutes` is read again first; nothing is sent. */
    fun tooOld(at: PlaceRead): Boolean {
        if (!Attendance.placeTooOld(at, actions.now(), settings.locationMaxAgeMinutes)) return false
        trouble = Attendance.PLACE_TOO_OLD
        readPlace()
        return true
    }

    /** [again] (b136): a refusal's code it takes over (true: handled there, nothing shown here). */
    fun send(request: Unsent, where: Pair<String?, PlaceLine?>, at: PlaceRead? = null, again: ((code: String?) -> Boolean)? = null, done: (SaveResult) -> Unit) {
        refusal = null
        sendOnce(
            draft, actions, request, fingerprint && !request.signed, { sending = it }, { trouble = it },
            // O28: the fingerprint question can take a while too (own_request_fingerprint): the place's age once more.
            // A retry of an unanswered request ([at] null) is sent exactly as it was.
            stillGood = { at == null || !tooOld(at) },
            onlineLimitMs = Outbox.onlineLimitMs(settings.locationMaxAgeMinutes),
            onKept = { words ->
                trouble = null
                // Kept online: only its minutes, and only while the app is open (OB12); Outbox.KEPT stays for offline items.
                result = words ?: Outbox.KEPT_ONLINE
                resultKind = StatusKind.WAIT
                // OB13: once the outbox sent it, this page says so (with the time it was made).
                followed = request
                resultFor = request.id
            },
            onAsking = { asking = it },
            isAsking = { asking },
            onRefused = { answer, code ->
                if (again?.invoke(code) == true) return@sendOnce
                val without = request.noLocation
                refusal = Attendance.refusal(
                    code, answer.sentence, where.first, where.second, site?.withoutLocation == true,
                    if (request.method == Attendance.CHECK_OUT) Doing.CHECK_OUT else Doing.CHECK_IN, sentWithout = without,
                )
                // O27: the phone's Poor GPS flag was out of date: the site data is read again, so it is not offered again.
                if (without && (code == "location_needed" || code == "location_invalid")) {
                    actions.refresh()
                    readPlace()
                }
                if (refusal?.after == After.SELFIE) selfieAsked = true
            },
            onDone = done,
        )
    }

    /**
     * P172 (O29-O35): the server's step, the selfie with the step seen, then the key's signature after one
     * fingerprint; nothing is sent without all three. The selfie stays inside the request: in memory, and sealed in the
     * outbox only while its answer is missing (OB8).
     * b136 (O45-O48): the camera opens first and asks the step once it holds a steady face; a step that runs out (on the
     * phone's count, or the server's `cue_expired`) is replaced by itself with a new step and a new photo, at most
     * [StepRenewals.MOST] times per tap; only a photo taken after the newest step is ever signed and sent.
     */
    fun signedCheckIn(target: CheckInSite, at: PlaceRead, key: CheckInKey) {
        val user = facts.user ?: run { trouble = Attendance.NOT_SIGNABLE; return }
        trouble = null
        refusal = null
        val renewals = StepRenewals()
        // The newest step handed to the camera, and why none came (said when the camera closes without a photo).
        var latest: HeldStep? = null
        var stepRefusal: AttendanceRefusal? = null
        // The face check's reason after a failed capture: said instead of the step's when the camera closes (review 4).
        var faceWhy: String? = null
        var ranOut = false
        val ask = object : StepAsk {
            override fun ask(byPerson: Boolean, done: (HeldStep?) -> Unit) {
                // The person's "Again" after a failed face check is no automatic new step: not counted (review 4).
                if (!byPerson && !renewals.ask()) {
                    ranOut = true
                    stepRefusal = Attendance.refusal("cue_expired", "")
                    return done(null)
                }
                val askedAt = key.steady()
                askingStep = true
                key.cue { answer ->
                    askingStep = false
                    val step = answer.cue
                    stepRefusal = answer.refusal
                    latest = step?.let { HeldStep(it, askedAt, key.steady()) }
                    done(latest)
                }
            }

            override fun faceFailed(words: String) {
                faceWhy = words
            }
        }

        fun photo() {
            val me = facts.employee?.takeIf { Attendance.ownFaceCheck(target, at is PlaceRead.Missing) }
            actions.photo.stepped(ask, me?.let { FaceWho(it, null) }) { shot ->
                // b136b: a photo came: an earlier face check's reason is over (a later run-out says the step's).
                if (shot != null) faceWhy = null
                val held = shot?.step
                when {
                    shot == null -> {
                        val face = faceWhy
                        val step = stepRefusal
                        when {
                            // Closed after failed face checks with no new step left: the face's reason, not the step's.
                            ranOut && face != null -> trouble = closedFace(face)
                            step != null -> refusal = step
                            face != null -> trouble = closedFace(face)
                            else -> trouble = NO_SELFIE
                        }
                    }
                    shot.verdict?.accepted == false -> trouble = shot.verdict.words + " Nothing was sent."
                    // O48: only the newest step, and only one the camera saw done.
                    held == null || held !== latest || shot.cue != held.step.cue -> trouble = Attendance.STEP_NOT_SEEN
                    // O47: run out meanwhile: a new step and a new photo by themselves (counted by `renewals`).
                    !held.usable(key.steady()) -> photo()
                    // O28: the step and the selfie can take a while: the place's age is checked again before signing.
                    tooOld(at) -> Unit
                    else -> {
                        val step = held.step
                        val keyName = "in|${target.name}|${target.shiftNow}|${Attendance.attendanceDate(target.shifts, target.shiftNow)}"
                        val id = draft.id(keyName)
                        // O44 (S7, OUT-2): the selfie's time, signed, so a resend after a lost answer keeps it.
                        val fields = Attendance.checkInFields(target.name, at, shot.photo, id, facts.clockOffsetS, CueSeen(step.cue, step.id)) + Attendance.onlineTimeFields(actions.now(), facts.clockOffsetS)
                        val signed = Attendance.signed(user, fields)
                        if (signed == null) trouble = Attendance.NOT_SIGNABLE
                        else {
                            // b97: the key's question is this page's: leaving the page closes it (FingerprintQuestion).
                            asking = true
                            key.sign(signed) { outcome ->
                                asking = false
                                if (outcome !is KeyOutcome.Done) {
                                    trouble = keyTrouble(outcome)
                                    return@sign
                                }
                                // O47: the fingerprint took the step's last seconds: nothing is sent; a new step and photo.
                                if (!held.usable(key.steady())) return@sign photo()
                                val shift = Attendance.shiftLine(target.shifts, target.shiftNow)?.let { ", $it" }.orEmpty()
                                val sent = Attendance.signedFields(fields, signed, outcome.value)
                                val request = Unsent(
                                    keyName, id, "Check in", Attendance.CHECK_IN, Attendance.payload(sent),
                                    "Check in at ${target.label}$shift", noLocation = at is PlaceRead.Missing, signed = true, madeAt = actions.now(),
                                    doc = Outbox.ownDoc(target.name, Attendance.attendanceDate(target.shifts, target.shiftNow) ?: actions.now().toLocalDate()),
                                    header = Outbox.pendingHeader(signed, sent["signature"] as? String),
                                )
                                // O47: the server's `cue_expired`: a new step and a new photo by themselves while any are left.
                                val again = { code: String? -> (code == "cue_expired" && renewals.asked <= StepRenewals.MOST).also { if (it) photo() } }
                                send(request, target.label to Attendance.placeLine(target.fence, target.label, at), at, again) {
                                    selfieAsked = false
                                    result = Attendance.checkedIn(it.fields, waiting)
                                }
                            }
                        }
                    }
                }
            }
        }
        photo()
    }

    /** OB9: the offset an offline time sends, from the same reading as the clock check; null (and said) when it cannot be trusted. */
    fun offsetNow(box: OutboxStore): Long? {
        val check = box.checked(NO_SERVER_TIME)
        check.trouble?.let { trouble = it }
        return check.offsetS
    }

    /** OB9 after the fingerprint: the clock still good and the offset still the one the item carries (no new start answer). */
    fun sameClock(box: OutboxStore, offset: Long): Boolean {
        val now = offsetNow(box) ?: return false
        if (now != offset) trouble = SERVER_TIME_CHANGED
        return now == offset
    }

    /** I2, I6: [item] kept in the outbox and said so; the draft gives its ID up, as the outbox holds it now (I1). */
    fun kept(box: OutboxStore, item: Pending) {
        if (box.keep(item)) {
            draft.forget(item.key)
            result = Outbox.KEPT
            resultKind = StatusKind.WAIT
        } else {
            trouble = if (box.unreadable) Outbox.UNREADABLE else Outbox.NOT_KEPT
        }
    }

    /**
     * O33 (b35): an own check-in without signal: the app's own random step (`passed` when the camera saw it, else
     * `failed`, for the approver), the selfie, the key's signature after one fingerprint, then kept sealed in the outbox
     * and sent by itself when the signal returns. Nothing is sent now.
     */
    fun offlineCheckIn(target: CheckInSite, at: PlaceRead, key: CheckInKey, box: OutboxStore) {
        val user = facts.user ?: run { trouble = Attendance.NOT_SIGNABLE; return }
        // OB9: a clock changed (or a restart) since the last start answer would put the check-in at the wrong time.
        offsetNow(box) ?: return
        trouble = null
        refusal = null
        val step = Cue.random(java.security.SecureRandom())
        val me = facts.employee?.takeIf { Attendance.ownFaceCheck(target, at is PlaceRead.Missing) }
        actions.photo.cued(step, me?.let { FaceWho(it, null) }) { shot ->
            when {
                shot == null -> trouble = NO_SELFIE
                shot.verdict?.accepted == false -> trouble = shot.verdict.words + " Nothing was sent."
                else -> {
                    // OB9 again where the time is read, the offset from the same check: the clock may have been changed
                    // while the camera was open. Before the place's age, so a changed clock is said as such.
                    val offset = offsetNow(box) ?: return@cued
                    if (tooOld(at)) return@cued
                    val taken = actions.now()
                    val day = taken.toLocalDate()
                    val keyName = "in|${target.name}|$day"
                    val id = draft.id(keyName)
                    val fields = Attendance.offlineCheckInFields(target.name, at, shot.photo, id, offset, step, taken, passed = shot.cue == step)
                    val signed = Attendance.signed(user, fields)
                    if (signed == null) trouble = Attendance.NOT_SIGNABLE
                    else {
                        // b97: the key's question is this page's: leaving the page closes it (FingerprintQuestion).
                        asking = true
                        key.sign(signed) { outcome ->
                            asking = false
                            if (outcome !is KeyOutcome.Done) {
                                trouble = keyTrouble(outcome)
                                return@sign
                            }
                            // OB9 once more after the fingerprint, just before it is kept with the time read above.
                            if (!sameClock(box, offset)) return@sign
                            val sent = Attendance.signedFields(fields, signed, outcome.value)
                            val request = Unsent(
                                keyName, id, "Check in", Attendance.CHECK_IN, Attendance.payload(sent), "Check in at ${target.label}, without signal",
                                noLocation = at is PlaceRead.Missing, signed = true, doc = Outbox.ownDoc(target.name, day), header = Outbox.pendingHeader(signed, sent["signature"] as? String),
                            )
                            pendingOf(request, user, taken, tried = false, limitMs = Outbox.ONE_DAY_MS, offsetS = offset)?.let { kept(box, it) }
                        }
                    }
                }
            }
        }
    }

    /** O33 (b35): an own check-out without signal: the phone's times, kept in the outbox; the fingerprint as online (B33). */
    fun offlineCheckOut(target: CheckInSite, entry: OwnEntry, at: PlaceRead, box: OutboxStore, checkInKey: CheckInKey?) {
        val user = facts.user ?: run { trouble = Attendance.NOT_SIGNABLE; return }
        // OB9: the phone's time is what the check-out says, so a changed clock (or a restart) keeps nothing.
        val offset = offsetNow(box) ?: return
        val taken = actions.now()
        val key = "out|${entry.name}"
        val id = draft.id(key)
        val fields = Attendance.offlineCheckOutFields(entry.name, at, id, offset, taken)
        val what = "Check out at ${target.label}, without signal"
        val keep = { extra: Map<String, Any?> ->
            val request = Unsent(
                key, id, "Check out", Attendance.CHECK_OUT, Attendance.payload(fields + extra), what,
                noLocation = at is PlaceRead.Missing, doc = Outbox.ownDoc(target.name, entry.attendanceDate),
            )
            pendingOf(request, user, taken, tried = false, limitMs = Outbox.ONE_DAY_MS, offsetS = offset)?.let { kept(box, it) }
        }
        trouble = null
        // OB9 again after the fingerprint, just before it is kept with the time read above; before the place's age, as for
        // a check-in, so a changed clock is said as such.
        val after = { ok: Boolean, why: String?, extra: Map<String, Any?> ->
            asking = false
            if (!ok) trouble = why ?: NOT_SIGNED else if (sameClock(box, offset) && !tooOld(at)) keep(extra)
        }
        if (fingerprint) {
            if (asking) return
            asking = true
            // b97: that one fingerprint also signs the late document (BG-S6), so the background job may send it; without
            // a key that can sign, the plain question, and the open app sends it (L3). Never two questions.
            val late = BackgroundSend.lateSigned(LateSave.SELF_CHECK_OUT, fields, user)
            val signer = checkInKey?.signLate
            if (late != null && signer != null) {
                signer(what, LateSave.SELF_CHECK_OUT, late) { answer ->
                    when (answer) {
                        is LateAnswer.Signed -> after(true, null, BackgroundSend.lateFields(late, answer.signature))
                        LateAnswer.Confirmed -> after(true, null, emptyMap())
                        is LateAnswer.No -> after(false, answer.why, emptyMap())
                    }
                }
            } else actions.sign(what) { ok, why -> after(ok, why, emptyMap()) }
        } else if (sameClock(box, offset)) keep(emptyMap())
    }

    /** b107: a phone without the person's sign-in key ([CheckInKey.held]) refuses at once with [words]; nothing else runs. */
    fun noKeyHere(words: String): Boolean {
        if (actions.key?.held?.invoke() != false) return false
        refusal = null
        trouble = words
        return true
    }

    fun checkIn(target: CheckInSite, at: PlaceRead) {
        if (noKeyHere(NO_KEY_HERE_IN)) return
        if (tooOld(at)) return
        // Without signal: kept on the phone, only signed and only with the outbox (a stand-in keeps nothing).
        if (!facts.online) {
            val key = actions.key
            val box = actions.outbox
            if (key != null && box != null && settings.checkInOfflineAllowed) offlineCheckIn(target, at, key, box)
            return
        }
        actions.key?.let { return signedCheckIn(target, at, it) }
        val begin = begin@{ photo: String? ->
            // O28: the selfie or the face check can take a while: the place's age is checked again just before the send.
            if (tooOld(at)) return@begin
            val key = "in|${target.name}|${target.shiftNow}|${Attendance.attendanceDate(target.shifts, target.shiftNow)}"
            val id = draft.id(key)
            val shift = Attendance.shiftLine(target.shifts, target.shiftNow)?.let { ", $it" }.orEmpty()
            val fields = Attendance.checkInFields(target.name, at, photo, id, facts.clockOffsetS)
            send(Unsent(key, id, "Check in", Attendance.CHECK_IN, Attendance.payload(fields), "Check in at ${target.label}$shift", noLocation = at is PlaceRead.Missing, madeAt = actions.now()), target.label to Attendance.placeLine(target.fence, target.label, at), at) {
                selfieAsked = false
                result = Attendance.checkedIn(it.fields, waiting)
            }
        }
        trouble = null
        // The selfie is the face check of oneself (plan of 1 Dec): sent only when the phone accepts it as this person.
        // Without an employee record there is no face to check against (second review, 1 Dec): a live photo only, and
        // the server decides (it refuses a check-in without an employee).
        val me = facts.employee
        // P155: the face check of oneself only where the site's `own_face_required`; elsewhere a photo with no face check.
        val noLocation = at is PlaceRead.Missing
        if (Attendance.needsSelfie(target, noLocation, selfieAsked)) {
            if (me == null || !Attendance.ownFaceCheck(target, noLocation)) actions.photo.take(true) { photo -> if (photo == null) trouble = "No selfie was taken. Nothing was sent." else begin(photo) }
            else actions.photo.ownFace(FaceWho(me, null)) { shot ->
                when {
                    shot == null -> trouble = "No selfie was taken. Nothing was sent."
                    shot.verdict?.accepted == false -> trouble = shot.verdict.words + " Nothing was sent."
                    else -> begin(shot.photo)
                }
            }
        }
        else begin(null)
    }

    fun checkOut(target: CheckInSite, entry: OwnEntry, at: PlaceRead) {
        if (noKeyHere(NO_KEY_HERE_OUT)) return
        if (tooOld(at)) return
        if (!facts.online) {
            actions.outbox?.takeIf { actions.key != null }?.let { offlineCheckOut(target, entry, at, it, actions.key) }
            return
        }
        val key = "out|${entry.name}"
        val id = draft.id(key)
        val fields = Attendance.checkOutFields(entry.name, at, id, facts.clockOffsetS)
        val request = Unsent(
            key, id, "Check out", Attendance.CHECK_OUT, Attendance.payload(fields), "Check out at ${target.label}", noLocation = at is PlaceRead.Missing,
            doc = Outbox.ownDoc(target.name, entry.attendanceDate), madeAt = actions.now(),
        )
        send(request, target.label to Attendance.placeLine(target.fence, target.label, at), at) {
            result = Attendance.checkedOut(it.fields)
        }
    }

    val unanswered = draft.unanswered
    // OB13 (b75): outbox state only. Held: it waits there and is sent by itself. Once its answer is told (and it no longer
    // waits: OB10's "not taken yet" is told while it still waits), this screen shows it in place of the outbox line.
    val watched = unanswered ?: followed
    val held = watched != null && actions.outbox?.waiting?.any { it.id == watched.id } == true
    val told = watched?.takeIf { !held }?.let { w -> actions.outbox?.told?.firstOrNull { it.id == w.id } }
    LaunchedEffect(told) {
        val w = watched ?: return@LaunchedEffect
        val t = told ?: return@LaunchedEffect
        // Review of b75: a newer result of another request (another site) keeps its words; the line over the app tells it.
        if (draft.unanswered !== w && result != null && resultFor != w.id) {
            followed = null
            return@LaunchedEffect
        }
        actions.outbox?.dismiss(t.id)
        // Answered (sent, or closed with words): the next check-in or check-out is a new request.
        draft.answered(w.key, accepted = true)
        followed = null
        trouble = null
        resultKind = if (t.ok) StatusKind.OK else StatusKind.WARN
        result = if (t.ok) w.madeAt?.let { Outbox.lostSentWords(w.method, it) } ?: t.sentence else t.sentence
        actions.refresh()
    }
    // b42: the place kept fresh by itself while the home page shows it.
    val placeNext = keepFindingPlace(place, site?.fence, site?.label.orEmpty(), actions.place, active = unanswered == null && result == null && site != null && !noKey) { place = it }
    // Review of b75: the outbox took it and it is neither waiting nor told any more (closed and read over the app while
    // the person was away): settled, never Try again (which would skip its age limit and contradict what was told).
    val closedAway = unanswered != null && draft.inOutbox && actions.outbox?.unreadable == false && !held && told == null
    when {
        closedAway -> LaunchedEffect(unanswered) {
            draft.answered(unanswered!!.key, accepted = true)
            trouble = null
            actions.refresh()
        }
        unanswered != null -> {
            BackHandler(onBack = onLeave)
            // b42: `request_status` asked by itself; once it arrived, it is settled without a second send.
            val lost = resolveLost(unanswered.id, sending, actions.status) {
                if (draft.unanswered === unanswered) {
                    // Opus M3: arrived, so the outbox holds it no longer (else it would be asked and told again).
                    actions.outbox?.remove(unanswered.id)
                    draft.answered(unanswered.key, accepted = true)
                    trouble = null
                    result = unanswered.madeAt?.let { Outbox.lostSentWords(unanswered.method, it) } ?: Recovery.arrived("My days")
                    actions.refresh()
                }
            }
            UnansweredView(
                unanswered, trouble, sending, facts.online, fingerprint && !unanswered.signed, "My days", onBack = onLeave, lost = lost, held = held,
                // OB13: home while the outbox holds its ID (I1); this screen still follows it until it is sent.
                onHome = {
                    followed = unanswered
                    draft.answered(unanswered.key, accepted = false)
                    draft.forget(unanswered.key)
                    trouble = null
                },

                onRetry = { send(unanswered, null to null) { result = if (unanswered.method == Attendance.CHECK_OUT) Attendance.checkedOut(it.fields) else Attendance.checkedIn(it.fields, waiting) } },
                onDiscard = {
                    actions.outbox?.remove(unanswered.id)
                    draft.discard()
                    trouble = null
                    resultKind = StatusKind.WARN
                    result = "Discarded on this phone. The first request may already be recorded: check My days before you try again."
                    actions.refresh()
                },
            )
        }
        result != null -> {
            BackHandler(onBack = ::home)
            AttendancePage {
                TopBar(onBack = ::home)
                Text("My attendance", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                result?.let { Notice(resultKind, it) }
                OutlineButton("Back to my attendance", ::home)
            }
        }
        else -> {
            BackHandler(onBack = onLeave)
            OwnHome(
                facts, site, place, waiting, fingerprint, selfieAsked, trouble, refusal, sending, actions, onLeave, askingStep,
                keepsIn = actions.outbox != null && actions.key != null && settings.checkInOfflineAllowed, keepsOut = actions.outbox != null && actions.key != null,
                onSite = { siteName = it; refusal = null; trouble = null },
                onRead = ::readPlace,
                onWithoutPlace = { place = PlaceRead.Missing(NoPlace.CHOSEN); refusal = null }.takeIf { site?.withoutLocation == true },
                onRefresh = { refusal = null; trouble = null; actions.refresh() },
                onCheckIn = ::checkIn, onCheckOut = ::checkOut, placeNext = placeNext,
            )
        }
    }
}

/** The one way on a refusal leads to, where the page does not already have it. */
@Composable
private fun AfterRefusal(refusal: AttendanceRefusal?, actions: AttendanceActions, onWithoutPlace: (() -> Unit)?, onRefresh: () -> Unit) {
    if (refusal == null) return
    RefusalNotice(refusal.sentence)
    when (refusal.after) {
        After.WITHOUT_LOCATION -> if (onWithoutPlace != null) OutlineButton("Go on without a location", onWithoutPlace)
        After.PHONE_SETTINGS -> if (actions.phoneSettings != null) OutlineButton("Phone settings", actions.phoneSettings)
        After.REFRESH -> OutlineButton("Refresh", onRefresh)
        // The page has these already: "Read the place again", the selfie on the main button, the reason field, the way back.
        After.READ_PLACE, After.SELFIE, After.REASON, After.BACK -> Unit
    }
}

@Composable
private fun OwnHome(
    facts: OwnFacts, site: CheckInSite?, place: PlaceRead?, waiting: Boolean, fingerprint: Boolean, selfieAsked: Boolean, trouble: String?, refusal: AttendanceRefusal?, sending: Boolean,
    actions: AttendanceActions, onBack: () -> Unit, askingStep: Boolean,
    /** Without signal, a check-in (or a check-out) can be kept in the outbox. */
    keepsIn: Boolean, keepsOut: Boolean,
    onSite: (String) -> Unit, onRead: () -> Unit, onWithoutPlace: (() -> Unit)?, onRefresh: () -> Unit,
    onCheckIn: (CheckInSite, PlaceRead) -> Unit, onCheckOut: (CheckInSite, OwnEntry, PlaceRead) -> Unit,
    placeNext: com.example.erp.core.PlaceNext = com.example.erp.core.PlaceNext.DONE,
) = AttendancePage {
    TopBar(onBack = onBack)
    val looksLikeYou by com.example.erp.face.OwnFaceKeep.shown.collectAsState()
    Text("My attendance", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    if (!facts.online) Notice(StatusKind.NONE, offlineWords(keepsIn, keepsOut))
    // b120: read at every drawing (a quick read of the phone's own record), so the screen says it before any tap.
    val noKey = actions.key?.held?.invoke() == false
    val sites = facts.sites
    val days = facts.days
    when {
        sites == null -> {
            Status(StatusKind.BAD, "Your check-in sites could not be loaded.", report = true)
            OutlineButton("Refresh", onRefresh)
        }
        site == null -> Notice(
            StatusKind.INFO,
            if (facts.employee == null) "Your sign-in is not linked to an employee record. Ask HR."
            else "Your sign-in has no site to check in at. If your supervisor records your attendance, nothing is needed here. Otherwise ask HR.",
        )
        else -> {
            if (sites.size > 1) {
                Eyebrow("Site")
                for (choice in sites) Choice(choice.label, choice.name == site.name, { onSite(choice.name) })
            }
            Panel {
                Text(site.label, style = MaterialTheme.typography.titleMedium)
                // Without signal the kept start answer's shift and day are old: the server takes them from the time sent.
                if (facts.online) {
                    Attendance.shiftLine(site.shifts, site.shiftNow)?.let { Text(it, style = MaterialTheme.typography.bodyLarge) }
                    Attendance.attendanceDate(site.shifts, site.shiftNow)?.let { Text("Counts for ${Format.date(it)}.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
                }
            }
            // I6: what waits for this site on the phone, until the server answers it.
            val waitingHere = actions.outbox?.waiting.orEmpty().filter { it.doc.startsWith("own|${site.name}|") }
            for (each in waitingHere) Status(StatusKind.WAIT, Outbox.waitingWords(each, java.time.ZoneId.systemDefault(), actions.now(), actions.outbox?.clockOffsetS))
            if (days == null && !facts.online && keepsIn) {
                // Without signal and without the days: a check-in can still be kept, unless one waits already.
                if (noKey) {
                    if (trouble != null && !noKeyWords(trouble)) RefusalNotice(trouble)
                    NoKeyHere(NO_KEY_HERE_IN, actions.toPhone)
                } else if (waitingHere.isEmpty()) {
                    PlacePart(site.fence, site.label, place, actions, onRead)
                    if (place is PlaceRead.Missing && !site.noLocationAllowed) Attendance.locationNeeded(place.why, Doing.CHECK_IN)?.let { Notice(StatusKind.WARN, it) }
                    if (trouble != null) RefusalNotice(trouble)
                    if (place != null && !(place is PlaceRead.Missing && !site.noLocationAllowed)) {
                        MainButton("Take a selfie and check in without signal" + (if (place is PlaceRead.Missing) " without a location" else "") + ", with your fingerprint", { onCheckIn(site, place) })
                    }
                }
            } else if (days == null) {
                // Without the person's days the app cannot tell whether they are checked in: it offers nothing.
                Status(StatusKind.BAD, "Your attendance could not be loaded, so nothing can be recorded from here just now.", report = true)
                OutlineButton("Refresh", onRefresh)
            } else {
                val now = Attendance.ownNow(site, days, waiting)
                Status(attendanceKind(now.tone), now.line)
                val acts = now.action == OwnAction.CHECK_IN || now.action == OwnAction.CHECK_OUT
                // b120: without the key the place is not read, so it is not shown either.
                if (acts && !noKey) {
                    PlacePart(site.fence, site.label, place, actions, onRead, site.workFromHomeToday, placeNext)
                    // O24, O25 (ead47fb): without a location only at a Poor GPS site; elsewhere the location must be on.
                    if (place is PlaceRead.Missing) {
                        if (site.withoutLocation) Notice(StatusKind.INFO, "You can go on without a location. It is marked, and the approver decides.")
                        else Attendance.locationNeeded(place.why, if (now.action == OwnAction.CHECK_OUT) Doing.CHECK_OUT else Doing.CHECK_IN)?.let { Notice(StatusKind.WARN, it) }
                    }
                }
                // P172: a signed check-in always takes the selfie with its step, and always the fingerprint of the key.
                val signing = actions.key != null && now.action == OwnAction.CHECK_IN
                val selfie = now.action == OwnAction.CHECK_IN && (signing || Attendance.needsSelfie(site, place is PlaceRead.Missing, selfieAsked))
                if (selfie) Status(StatusKind.INFO, if (site.workFromHomeToday) Attendance.WORK_FROM_HOME_SELFIE else "This site asks for a selfie with the check-in.")
                // P349: the one-time question about the own face hint; never in the way of the button below.
                if (selfie && !sending) com.example.erp.face.OwnFaceConsent()
                // b120: without the key its refusal stands in for the button below; an earlier tap's no-key words are not
                // said twice, any other trouble still is.
                if (trouble != null && !(noKey && noKeyWords(trouble))) RefusalNotice(trouble)
                AfterRefusal(refusal, actions, onWithoutPlace?.takeIf { acts }, onRefresh)
                val without = if (place is PlaceRead.Missing) " without a location" else ""
                val with = if (fingerprint || signing) ", with your fingerprint" else ""
                val entry = now.entry
                when {
                    sending -> {
                        Status(StatusKind.WAIT, SENDING)
                        // P349: the phone's own hint, shown only; the company system's answer decides.
                        if (looksLikeYou) Status(StatusKind.OK, com.example.erp.core.OwnFace.LOOKS_LIKE_YOU)
                    }
                    askingStep -> Status(StatusKind.WAIT, ASKING_STEP)
                    // b120: nothing signed is offered without the key, with or without signal; its way on instead.
                    noKey && now.action == OwnAction.CHECK_IN -> NoKeyHere(NO_KEY_HERE_IN, actions.toPhone)
                    noKey && now.action == OwnAction.CHECK_OUT && entry != null -> NoKeyHere(NO_KEY_HERE_OUT, actions.toPhone)
                    // Without signal only what the outbox keeps is offered, and nothing while one of this site waits.
                    // These buttons follow a kept copy that may be old (b34): the server's refusal when the item is sent is
                    // the safety net (a second check-in, a check-out without one, too old), told to the person then.
                    !facts.online -> when {
                        waitingHere.isNotEmpty() || place == null || (place is PlaceRead.Missing && !site.withoutLocation) -> Unit
                        now.action == OwnAction.CHECK_IN && keepsIn -> MainButton("Take a selfie and check in without signal$without, with your fingerprint", { onCheckIn(site, place) })
                        now.action == OwnAction.CHECK_OUT && entry != null && keepsOut -> MainButton("Check out without signal$without$with", { onCheckOut(site, entry, place) })
                    }
                    // One waits on this phone for this site: nothing new until the server answered it (it may be a check-in).
                    waitingHere.isNotEmpty() -> Unit
                    place == null -> Unit
                    place is PlaceRead.Missing && !site.withoutLocation -> Unit
                    now.action == OwnAction.CHECK_IN -> MainButton((if (selfie) "Take a selfie and check in" else "Check in") + without + with, { onCheckIn(site, place) })
                    now.action == OwnAction.CHECK_OUT && entry != null -> MainButton("Check out$without$with", { onCheckOut(site, entry, place) })
                }
            }
        }
    }

    Eyebrow("My days")
    var shownDays by rememberSaveable { mutableIntStateOf(SHOWN_DAYS) }
    when {
        days == null -> Text("Your days could not be loaded.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        days.isEmpty() -> Text("No check-ins yet.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        else -> {
            for (entry in days.take(shownDays)) {
                val (tone, word) = Attendance.ownWord(entry.state, waiting)
                val line = listOfNotNull(
                    sites.orEmpty().firstOrNull { it.name == entry.site }?.label ?: entry.site,
                    entry.checkInTime?.let { "in ${Attendance.clock(it)}" },
                    entry.checkOutTime?.let { "out ${Attendance.clock(it)}" },
                    "no location".takeIf { entry.locationMissing },
                    "sent later".takeIf { entry.capturedOffline },
                ).joinToString(" · ")
                RowCard(R.drawable.ic_today, Format.date(entry.attendanceDate), line, pill = attendanceKind(tone) to word)
                com.example.erp.core.ApprovedDays.ownLine(entry)?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
                // O43 (S3, AT-1): the automatic check-out, only when the server sends it.
                Attendance.autoCheckOut(entry)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
            }
            // R4: the rest of what the server sent, a month's worth at a time; past its newest 100, HR has them by month (R3).
            if (days.size > shownDays) OutlineButton("Show older days", { shownDays += SHOWN_DAYS })
            else if (days.size >= HrRead.ATTENDANCE_MOST) Text(OLDER_NOT_SENT_DAYS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
    }
    // P349: the person's own way to take back their yes, shown only while a copy of their face is kept.
    com.example.erp.face.OwnFaceRemove()
}

/** How many of the newest days the list shows at first and adds per "Show older days" (the server sends up to 100). */
private const val SHOWN_DAYS = 31

/** R4: past the newest 100 check-ins this list has: the older ones are in the app, in HR, month by month (R3). */
internal const val OLDER_NOT_SENT_DAYS = "Older days are in HR, under My attendance, month by month."
