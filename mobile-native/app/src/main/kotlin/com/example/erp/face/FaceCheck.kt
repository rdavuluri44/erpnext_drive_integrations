package com.example.erp.face

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.erp.app.CaptureRun
import com.example.erp.app.Look
import com.example.erp.app.FaceShot
import com.example.erp.app.FaceVerdict
import com.example.erp.app.FaceWho
import com.example.erp.app.QuieterMusic
import com.example.erp.app.SettingsInUse
import com.example.erp.app.SoundOff
import com.example.erp.app.StepAsk
import com.example.erp.core.Attendance
import com.example.erp.core.StepWatch
import com.example.erp.core.HeldStep
import android.os.SystemClock
import androidx.compose.material3.LinearProgressIndicator
import com.example.erp.core.Capture
import com.example.erp.core.Cue
import com.example.erp.core.CaptureStep
import com.example.erp.core.FaceDecision
import com.example.erp.core.FaceIdentify
import com.example.erp.core.FaceMark
import com.example.erp.core.FaceOutcome
import com.example.erp.core.FacePicks
import com.example.erp.core.Identified
import com.example.erp.core.TeamCapture
import kotlinx.coroutines.launch

/**
 * The face trial's capture screen inside check-in and team marking (MD, 1 Dec 2026: live, like the trial, no "take a
 * photo" button). The ring, the steps, the voice and the light are the trial's own ([FaceCapture], [Session]); what a
 * result means here follows the rules of `core` `FacePicks` (K1-K17, M1-M6) and `FaceIdentify` (I1-I11):
 * - [who] with [selfie]: one's own check-in, checked against oneself;
 * - [who] without [selfie]: the worker the supervisor opened, checked by the server; a hand mark after the session's
 *   failed checks;
 * - [who] null with [candidates]: marking by face; the server recognises, or after the session's failed checks the
 *   supervisor picks a name, which the server checks;
 * - [face] false: a photo only (a correction's selfie): a live face is enough.
 *
 * Team marking is the server's word (P155; `core` `FaceIdentify`, I1-I11): every live capture of the team goes to
 * `face_identify` with its own attempt ID ([CaptureRun.server]); a capture the server does not recognise is a failed
 * check of the capture session [run]; the names to pick (and any hand mark) appear only once the session has
 * `failed_checks_mark_by_hand` of them. "Again" keeps the session; a recognition ends its run of failed checks.
 * Without the server path nothing is marked present by face (I10). One's own check-in keeps the phone's rules; the
 * server checks the selfie again.
 */
@Composable
fun FaceCheck(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, face: Boolean, run: CaptureRun?, onDone: (FaceShot?) -> Unit, cue: Cue? = null, step: StepAsk? = null, calm: Boolean = false) {
    val context = LocalContext.current
    remember { FaceKit.start(context); true }
    val state by FaceKit.status.collectAsState()
    val broken = FaceKit.store.broken.collectAsState().value
    BackHandler { onDone(null) }
    if (!FaceKit.ready(state) || broken != null) {
        Column(Modifier.fillMaxSize().background(Look.Ground).padding(24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            val starting = state == "Loading the face models"
            Text(if (starting) "Getting the face check ready" else "The face check cannot run on this phone", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            if (!starting) Text("Nobody can be marked by face on this phone now. Tell the person who looks after the app.", fontSize = 17.sp, color = Look.Ink)
            // A damaged face store in a real build: the way out is a fresh sign-in, which deletes the face data.
            Text(if (broken != null && !com.example.erp.app.BuildConfig.DEBUG) "Sign out and sign in again; this deletes the face data on this phone." else broken ?: state, fontSize = 15.sp, color = if (starting) Look.Ink else Look.Bad)
            OutlinedButton(onClick = { onDone(null) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Back", fontSize = 18.sp) }
        }
        return
    }
    // Read once for this screen: a wipe between ready() and a later new session (a step's renew) makes it null (P349).
    val engineNow = remember { FaceKit.engine } ?: return
    val people = (listOfNotNull(who) + candidates).distinctBy { it.employee }
    remember(people) {
        // The voice says these people's names, never their IDs (plan of 1 Dec).
        FaceKit.names = FaceKit.names + people.mapNotNull { p -> p.name?.let { p.employee to it } }
        FaceKit.voice.prepareNames(people.map { it.employee })
        people
    }
    val tag = when {
        !face -> "Photo"
        selfie && who != null -> "My check-in"
        else -> "My team"
    }
    // speakResult false: the result is said here, by the rules below. record false: no attempts record (the face
    // points and every person's score) outside the trial's own page (second review, 1 Dec).
    // b136 (O45-O48): the online check-in's step, asked by the session once it holds a steady face ([step]).
    val watch = remember { StepWatch() }
    val main = remember { android.os.Handler(android.os.Looper.getMainLooper()) }
    // Review 3: once the camera closed, a late ask or answer asks, counts and changes nothing.
    val asker = remember { StepAsker(watch) }
    DisposableEffect(Unit) { onDispose { asker.alive = false } }
    var stepCue by remember { mutableStateOf<Cue?>(null) }
    var slow by remember { mutableStateOf<Float?>(null) }
    lateinit var renew: () -> Unit
    fun newSession(renewing: Boolean = false): Session = Session(
        false, "", tag, if (selfie) "front" else "back", engineNow, FaceKit.store, FaceKit.voice, speakResult = false, record = false,
        // The session asks on the face thread; the step is asked on the main thread.
        cue = cue?.let(::stepOf), stepWatch = watch.takeIf { step != null }, askStep = { main.post { renew() } },
        waitWords = if (renewing) Attendance.ONE_MOMENT else "Hold still.", checkInVoice = calm,
    ).also { s ->
        // Again with a step still usable: the new session reads after it at once (its readings come after its answer).
        watch.held?.takeIf { step != null && it.usable(SystemClock.elapsedRealtime()) }?.let { s.giveStep(stepOf(it.step.cue)) }
    }
    var session by remember { mutableStateOf(newSession()) }
    // b136 (O45, O47): the step asked (the session's steady face, or the held one ran out): a new session waits for it.
    renew = renew@{
        if (!asker.alive || step == null) return@renew
        if (stepCue != null) {
            session.cancel()
            session = newSession(renewing = true)
        }
        asker.ask(step, { held ->
            stepCue = held.step.cue
            session.giveStep(stepOf(held.step.cue))
        }) { onDone(null) }
    }
    /** "Again" (review 4): a step it has to ask for is the person's, not one of the automatic new steps. */
    fun again(s: Session) {
        s.cancel()
        asker.personAgain = watch.held?.usable(SystemClock.elapsedRealtime()) != true
        session = newSession()
    }
    // O47, O49: the held step's time, looked at four times a second while the camera is open.
    if (step != null) LaunchedEffect(Unit) {
        while (true) {
            val now = SystemClock.elapsedRealtime()
            slow = watch.held?.slowShare(now)
            if (watch.held != null && !session.done && watch.frame(true, now)) renew()
            kotlinx.coroutines.delay(250)
        }
    }
    key(session) {
        val s = session
        val check = rememberCheck(s, selfie, who, people, face, run, calm)
        val shownCue = cue ?: stepCue
        val crashed = s.ui.collectAsState().value.result != null && s.crashed
        // b136 (O48): an accepted capture of the online check-in goes on at once (the fingerprint follows), with the step
        // answered before its first reading; a step run out meanwhile: a new step and a new capture by themselves.
        if (step != null) LaunchedEffect(check.good) {
            // Review 4: a failed capture's reason, said if the camera closes without a photo.
            if (check.good == false) step.faceFailed(if (check.live) check.decision?.words ?: NO_LIVE_FACE else NO_LIVE_FACE)
            if (check.good != true) return@LaunchedEffect
            val answer = shotOf(check, face, shownCue) ?: return@LaunchedEffect
            val held = handOffStep(check, watch, s.firstReadingAt, shownCue, SystemClock.elapsedRealtime())
            if (held != null) onDone(FaceShot(answer.photo, answer.verdict, answer.cue, held))
            else if (watch.frame(true, SystemClock.elapsedRealtime())) renew()
        }
        FaceCapture(
            s, selfie, onClose = { s.cancel(); onDone(null) }, onAgain = { again(s) }, failed = {},
            card = { _ -> FaceCard(check, people, face, run, onAgain = { again(s) }, onDone = onDone, cue = shownCue, stepped = step != null, calm = calm) },
            // b136: a capture to take again is no refusal: no red ring and no buzz (P318: self check-in only).
            outcome = ringOutcome(check.good, check.live, calm), outcomeText = check.headline,
            // P381: the sound-off line at every own check-in, also without signal; the slim line only with an online step.
            below = if (!calm) null else { ink ->
                // O49: little time left: a slim line, no number, no alarm colour.
                slow?.let { share -> LinearProgressIndicator(progress = { share }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp).height(4.dp), color = ink, trackColor = Color.Transparent) }
                SoundOff(ink)
                if (!crashed) QuieterMusic()
            },
        )
    }
}

/**
 * The team's part of one capture (P155; `core` `FaceIdentify` I1-I10): what is asked of the server and what its answer
 * does to the capture session [run]. Plain, so it is tested without the face models (TeamCheckTest). [who]: the
 * worker opened; null while marking by face finds out who. [attempt]: this capture's ID, sent with its
 * `face_identify`; the server counts a failed check once by it, and a match names it on the mark.
 */
internal class TeamCheck(private val run: CaptureRun, private val who: String?, val attempt: String = java.util.UUID.randomUUID().toString()) {
    /** Set when the capture closed (Back, Again, the screen left): a late answer then changes nothing. */
    @Volatile var gone = false

    /** I10: the server path (or, without signal, the faces held on this phone) is wired here. */
    val wired: Boolean get() = (run.server != null || run.phone != null) && run.site != null

    /**
     * Sends one capture. [done] gets the step and the worker it is about, unless the answer came too late: after the
     * capture closed, or after the session moved on (another worker opened). False when not [wired] (I10).
     * Without signal (X1-X4) the faces held on this phone answer in place of the server, by the server's limits, with
     * [face] (this capture's face reading) and [live]; a failed check keeps its time ([CaptureRun.failedAt], X2) and
     * the step's mark carries the phone's score (`face_sync` `phone`).
     */
    fun capture(photo: String, face: FloatArray?, live: Boolean, after: Int, bands: (failedChecks: Int) -> FaceDecision, done: (CaptureStep, String?) -> Unit): Boolean {
        val site = run.site ?: return false
        val held = run.phone.takeIf { run.server == null }
        val server = run.server
        if (server == null && held == null) return false
        // A session is one person: another worker than the session's starts anew.
        if (who != null && run.session.person != who) run.session = Capture(who)
        val before = run.session
        if (held != null) {
            val m = if (face != null) held.match(face, live) else com.example.erp.core.PhoneMatch(null, null, false)
            val answer = m.employee?.takeIf { m.recognised }?.let { Identified.Match(it) } ?: Identified.NoMatch
            if (answer == Identified.NoMatch) {
                run.failedAt[attempt] = java.time.LocalDateTime.now()
                TeamMarks.failedCheck()
            }
            val step = TeamCapture.capture(before, attempt, who, answer, after, bands)
            run.session = step.session
            val target = who ?: (answer as? Identified.Match)?.employee
            val score = if (answer is Identified.Match) m.score else target?.let { t -> face?.let { held.score(it, t) } }
            done(CaptureStep(step.decision, step.session, step.mark?.copy(score = score)), target)
            return true
        }
        server!!.identify(site, photo, attempt, null, emptyList()) { answer ->
            if (gone || run.session !== before) return@identify
            val step = TeamCapture.capture(before, attempt, who, answer, after, bands)
            run.session = step.session
            done(step, who ?: (answer as? Identified.Match)?.employee)
        }
        return true
    }

    /**
     * A pick of [employee] with the same photo, after the session opened (I5-I8); a late answer is dropped too. Without
     * signal (X3) the faces held on this phone judge the pick, as the server would (`HeldMatch.pick`).
     */
    fun pick(photo: String, face: FloatArray?, employee: String, done: (CaptureStep) -> Unit): Boolean {
        val site = run.site ?: return false
        val before = run.session
        val held = run.phone.takeIf { run.server == null }
        if (held != null) {
            val answer = face?.let { held.pick(it, employee) } ?: Identified.Pick(accepted = false, otherWorker = false)
            val step = TeamCapture.pick(before, answer)
            done(CaptureStep(step.decision, step.session, step.mark?.copy(score = face?.let { held.score(it, employee) })))
            return true
        }
        val server = run.server ?: return false
        // A pick is a check of its own: its own attempt ID, so it never counts as one of the session's failed checks.
        server.identify(site, photo, "$attempt-pick", employee, before.failedAttempts) { answer ->
            if (gone || run.session !== before) return@identify
            done(TeamCapture.pick(before, answer))
        }
        return true
    }
}

/** Back, Again or the screen left: an answer still on its way changes nothing (second re-review, 1 Dec). */
@Composable
internal fun ForgetWhenGone(key: Any, team: TeamCheck?) {
    DisposableEffect(key) { onDispose { team?.gone = true } }
}

/** What one finished capture means, decided once, and the supervisor's pick when the server did not recognise anyone. */
internal class Check(val own: Boolean, val byName: Boolean, val team: TeamCheck?) {
    val attempt: String = team?.attempt ?: java.util.UUID.randomUUID().toString()
    var live by mutableStateOf(false)
    var photo: String? = null
    var picked by mutableStateOf<String?>(null)
    var decision by mutableStateOf<FaceDecision?>(null)
    var mark: FaceMark? = null
    var note by mutableStateOf<String?>(null)
    var notSure = false
    var finished by mutableStateOf(false)
    var good by mutableStateOf<Boolean?>(null)
    var headline by mutableStateOf<String?>(null)
    var asking by mutableStateOf(false)
    /** O30: the session saw the check-in's step done. */
    var cueSeen = false
    /** P349: the own copy matched ("Looks like you"); shown only, never sent or decided on. */
    var hint by mutableStateOf(false)
    /** P349: the person's own copy is kept here, so "not registered on this phone" would mislead. */
    var ownCopy by mutableStateOf(false)
}

/** P172 (O30): the check-in's step as the trial's session asks it (the trial's own words and measures). */
internal fun stepOf(cue: Cue): Step = when (cue) {
    Cue.BLINK -> Step.BLINK_ONCE
    Cue.TURN_LEFT -> Step.LEFT
    Cue.TURN_RIGHT -> Step.RIGHT
}

private val ACCEPTED = setOf(FaceOutcome.ACCEPTED, FaceOutcome.ACCEPTED_FAILED_ATTEMPT, FaceOutcome.HAND_MARK, FaceOutcome.BLOCKED_BY_HAND)

/** The names to pick: marking by face, nobody recognised, and the session has its failed checks (I4). */
private fun namesOpen(check: Check, run: CaptureRun?): Boolean = check.byName && check.picked == null && check.decision?.outcome == FaceOutcome.FAILED_CHECK &&
    run?.session?.handMarkOpen(SettingsInUse.now.failedChecksMarkByHand) == true

@Composable
private fun rememberCheck(s: Session, selfie: Boolean, who: FaceWho?, people: List<FaceWho>, face: Boolean, run: CaptureRun?, calm: Boolean = false): Check {
    val check = remember(s) {
        // P349: a new own capture starts without the last one's hint.
        if (selfie && who != null) OwnFaceKeep.shown.value = false
        Check(own = selfie && who != null, byName = who == null, team = run?.takeIf { !(selfie && who != null) }?.let { TeamCheck(it, who?.employee) })
    }
    ForgetWhenGone(s, check.team)
    val context = LocalContext.current
    val ui by s.ui.collectAsState()
    val result = ui.result
    fun name(label: String) = people.firstOrNull { Rules.key(it.employee) == Rules.key(label) }?.name

    /** The decision on the card, its headline and what is said aloud. */
    fun show(d: FaceDecision, target: String?) {
        check.decision = d
        val shown = target?.let(::name)
        check.good = d.outcome in ACCEPTED || (check.own && d.outcome == FaceOutcome.NOT_REGISTERED)
        check.headline = when (d.outcome) {
            FaceOutcome.ACCEPTED -> if (check.own || shown == null) "Recognised" else "Recognised: $shown"
            FaceOutcome.ACCEPTED_FAILED_ATTEMPT -> "Sent"
            FaceOutcome.HAND_MARK, FaceOutcome.BLOCKED_BY_HAND -> "Marked by hand: ${shown ?: "this worker"}"
            FaceOutcome.NOT_REGISTERED -> if (check.own) "Sent to be checked" else "Not registered"
            FaceOutcome.FAILED_CHECK -> if (check.notSure) "Not sure who this is" else "Not recognised"
            FaceOutcome.TO_PM, FaceOutcome.TO_PM_AND_HR -> "Not accepted"
            FaceOutcome.TAKE_AGAIN -> "Take it again"
        }
        // Said aloud: a name only from the list; never an ID or another person's name.
        FaceKit.voice.say(if (d.outcome == FaceOutcome.ACCEPTED && shown != null) "Recognised: $target" else if (d.outcome == FaceOutcome.ACCEPTED) "Recognised. Thank you." else d.words, calm, result = true)
    }

    /** The phone's own bands against [target] (a hand mark of the worker opened, and one's own check-in). */
    fun bands(target: String, recognised: String?, failedChecks: Int): FaceDecision {
        val store = FaceKit.store
        val template = s.template!!
        val settings = SettingsInUse.now
        val person = Rules.merged(store.people.value).firstOrNull { Rules.key(it.label) == Rules.key(target) }?.takeIf { Rules.usable(it) }
        val times = store.picks.value.filter { Rules.key(it.label) == Rules.key(target) }.map { it.at }
        return FacePicks.decide(
            // Without signal the worker's face is the one held on this phone (X3); the trial's store otherwise.
            live = true, recognised = recognised, picked = target, own = check.own,
            score = run?.phone?.takeIf { run.server == null && !check.own }?.score(template, target) ?: person?.let { Rules.score(template, it) },
            picks = person?.let { FacePicks.picksSince(times, it.made, System.currentTimeMillis()) } ?: 0, limit = settings.picksBeforeBlock, floor = com.example.erp.core.FaceNumbers.resemblesFloor, // P310: the stored resembles_floor, never below 0.30
            failedChecks = failedChecks, after = settings.failedChecksMarkByHand,
        )
    }

    /** A hand mark accepted: a failed attempt of that worker for the re-registration rule (B8), kept on this phone. */
    fun kept(d: FaceDecision, target: String?) {
        if (d.failedAttempt && target != null) check.note = FaceKit.store.addFailure(target, s.template!!).takeIf { it.startsWith("Not recorded") }
    }

    LaunchedEffect(result) {
        val r = result ?: return@LaunchedEffect
        // A session that ended in an error is never a live face (second review, 1 Dec).
        check.live = s.live == true && s.template != null && !s.failed && s.photo != null && !r.title.startsWith("Error:")
        check.photo = s.photo
        check.cueSeen = s.cueSeen
        check.notSure = r.title.startsWith("Not sure")
        check.finished = true
        if (!check.live) {
            check.good = false
            check.headline = "Take it again"
            // The trial's spoken result, except a title that carries a label (second review, 1 Dec).
            if (listOf("Recognised", "Not sure", "Already", "Wrong").none { r.title.startsWith(it) }) FaceKit.voice.say(r.title, calm, result = true)
            return@LaunchedEffect
        }
        if (!face) {
            check.good = true
            check.headline = "Live face"
            return@LaunchedEffect
        }
        if (check.own) {
            // One's own check-in: the phone's rules against oneself; the server checks the selfie again.
            val target = who!!.employee
            check.picked = target
            show(bands(target, s.check?.takeIf { it.recognised }?.scores?.firstOrNull()?.first?.label, 0), target)
            // P349: the hint from the person's own copy, on its own thread: it never waits for, changes or refuses the
            // check-in above (the server's match stays final); a mismatch shows nothing.
            val reading = s.template
            launch(kotlinx.coroutines.Dispatchers.IO) {
                check.ownCopy = OwnFaceKeep.held(context)
                if (OwnFaceKeep.looksLikeYou(context, target, reading)) {
                    check.hint = true
                    OwnFaceKeep.shown.value = true
                }
            }
            return@LaunchedEffect
        }
        // The team (P155): the server's word decides, through `face_identify` with this capture's attempt ID (I1-I4).
        val team = check.team
        val photo = s.photo
        check.asking = true
        val sent = team != null && photo != null && team.capture(photo, s.template, check.live, SettingsInUse.now.failedChecksMarkByHand, { n -> bands(who!!.employee, null, n) }) { step, target ->
            check.asking = false
            check.picked = target.takeIf { step.decision.outcome != FaceOutcome.FAILED_CHECK }
            check.mark = step.mark?.copy(live = s.liveReading, points = s.points) // sent only without signal (face_sync)
            kept(step.decision, target)
            show(step.decision, target)
        }
        if (!sent) {
            check.asking = false
            show(FaceDecision(FaceOutcome.TAKE_AGAIN, false, false, FaceIdentify.NOT_CONNECTED), null) // I10
        }
    }
    // A name picked after the session opened (I5-I8): the same photo, checked by the server against that worker.
    val pick = check.picked
    LaunchedEffect(pick) {
        if (pick == null || !check.byName || check.decision?.outcome != FaceOutcome.FAILED_CHECK) return@LaunchedEffect
        val team = check.team ?: return@LaunchedEffect
        val photo = check.photo ?: return@LaunchedEffect
        check.asking = true
        val sent = team.pick(photo, s.template, pick) { step ->
            check.asking = false
            check.mark = step.mark?.copy(live = s.liveReading, points = s.points) // sent only without signal (face_sync)
            kept(step.decision, pick)
            show(step.decision, pick)
        }
        if (!sent) {
            check.asking = false
            show(FaceDecision(FaceOutcome.TAKE_AGAIN, false, false, FaceIdentify.NOT_CONNECTED), pick)
        }
    }
    return check
}

/**
 * b136, P318: the camera's ring and buzz for a finished capture. On the self check-in ([calm]) a capture to take again
 * (no good live face) gets neither; team marking keeps the red ring and buzz for it, as before.
 */
internal fun ringOutcome(good: Boolean?, live: Boolean, calm: Boolean): Boolean? = good.takeIf { !calm || live || it != false }

/** b136 (review 4): what the panel says of a capture with no good live face. */
internal const val NO_LIVE_FACE = "No good live face was seen."

/**
 * b136 (review 3, 4): the camera's asks for the online step. None once the camera closed ([alive] false): nothing is
 * asked and nothing counted, and an answer that comes after it changes nothing. [personAgain]: the next ask follows the
 * person's "Again", so it is not one of the automatic new steps.
 */
internal class StepAsker(private val watch: StepWatch) {
    @Volatile var alive = true
    @Volatile var personAgain = false

    fun ask(step: StepAsk, answer: (HeldStep) -> Unit, none: () -> Unit) {
        if (!alive) return
        val byPerson = personAgain
        personAgain = false
        step.ask(byPerson) { held ->
            if (!alive) return@ask
            watch.got(held)
            if (held == null) none() else answer(held)
        }
    }
}

/**
 * b136 (O48): the step an accepted capture of the online check-in goes on with: the held step answered before the
 * capture's first reading, still usable and the step the session asked; null otherwise (then no hand-off).
 */
internal fun handOffStep(check: Check, watch: StepWatch, firstReadingAt: Long?, cue: Cue?, nowMs: Long): HeldStep? {
    if (check.good != true) return null
    return firstReadingAt?.let { watch.hands(it, nowMs) }?.takeIf { it.step.cue == cue }
}

/** The capture's answer: the photo, what the face check said and the step seen; null while there is none to hand on. */
private fun shotOf(check: Check, face: Boolean, cue: Cue?): FaceShot? {
    val d = check.decision
    val photo = check.photo
    val seen = cue?.takeIf { check.cueSeen }
    val good = check.good == true
    val toPm = d != null && (d.outcome == FaceOutcome.TO_PM || d.outcome == FaceOutcome.TO_PM_AND_HR || d.handMark)
    return when {
        !check.live || photo == null -> null
        !face -> FaceShot(photo, cue = seen)
        d == null || check.picked == null || check.asking -> null
        // How the worker was chosen goes with the save (T5): built by the rules (`TeamCapture`), never here.
        else -> FaceShot(photo, FaceVerdict(good, check.picked, d.words, toPm, mark = check.mark.takeIf { good && !check.own }), cue = seen)
    }
}

/** What a finished capture means, said on the trial's result card, with the one way on. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun FaceCard(check: Check, people: List<FaceWho>, face: Boolean, run: CaptureRun?, onAgain: () -> Unit, onDone: (FaceShot?) -> Unit, cue: Cue?, stepped: Boolean = false, calm: Boolean = false) {
    val d = check.decision
    val good = check.good == true
    // b136: the red cross only for a real refusal of a live face; while checking, and for a capture to take again, none.
    // P318 (owner and MD 20 Dec): self check-in only ([calm]); team marking and registration keep the cross as before.
    val refused = check.good == false && (check.live || !calm)
    if (good || refused || !calm) Text(if (good) "✓" else "✗", fontSize = 64.sp, color = if (good) Look.Ok else Look.Bad)
    Text(check.headline ?: "Checking", fontSize = 28.sp, fontWeight = FontWeight.Bold, color = if (good) Look.Ok else if (refused) Look.Bad else Look.Ink)
    when {
        !check.live -> Text("No good live face was seen. Take it again.", fontSize = 17.sp, color = Look.Ink)
        !face -> Text("The photo goes with the save.", fontSize = 17.sp, color = Look.Ink)
        check.asking || d == null -> Text("Checking the face.", fontSize = 17.sp, color = Look.Ink)
        namesOpen(check, run) -> {
            // After the failed checks of this session (P155 (b)): the supervisor picks the name, the server checks the
            // photo against that worker, and an accepted pick is a hand mark that waits for the project manager.
            Text("Pick the worker's name. The photo is checked against that worker. A pick is a mark by hand and waits for the project manager.", fontSize = 17.sp, color = Look.Ink)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (p in people) OutlinedButton(onClick = { check.picked = p.employee }, modifier = Modifier.height(56.dp)) { Text(p.name ?: p.employee, fontSize = 16.sp) }
            }
        }
        // P349: with the person's own copy kept, the phone does hold their face: not "not registered on this phone".
        else -> Text(if (check.own && check.ownCopy && d.outcome == FaceOutcome.NOT_REGISTERED) com.example.erp.core.OwnFace.SENT_FOR_CHECK else d.words, fontSize = 17.sp, color = Look.Ink)
    }
    check.note?.let { Text("⚠ $it", fontSize = 15.sp, color = Look.Bad) }
    if (check.own && check.hint) Text("✓ " + com.example.erp.core.OwnFace.LOOKS_LIKE_YOU, fontSize = 17.sp, color = Look.Ok)
    val answer = shotOf(check, face, cue)
    // b136: an accepted online check-in went on by itself; no "Use this" to tap.
    if (answer != null && !(stepped && good) && (good || d?.outcome == FaceOutcome.TO_PM || d?.outcome == FaceOutcome.TO_PM_AND_HR)) {
        Button(onClick = { onDone(answer) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text(if (good) "Use this" else "Done", fontSize = 18.sp) }
    }
    OutlinedButton(onClick = onAgain, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Again", fontSize = 18.sp) }
    OutlinedButton(onClick = { onDone(null) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Back", fontSize = 18.sp) }
}
