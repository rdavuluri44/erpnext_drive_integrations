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
import com.example.erp.app.FaceShot
import com.example.erp.app.FaceVerdict
import com.example.erp.app.FaceWho
import com.example.erp.app.SettingsInUse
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
fun FaceCheck(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, face: Boolean, run: CaptureRun?, onDone: (FaceShot?) -> Unit, cue: Cue? = null) {
    val context = LocalContext.current
    remember { FaceKit.start(context); true }
    val state by FaceKit.status.collectAsState()
    val broken = FaceKit.store.broken.collectAsState().value
    BackHandler { onDone(null) }
    if (!FaceKit.ready(state) || broken != null) {
        Column(Modifier.fillMaxSize().background(Color.White).padding(24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            val starting = state == "Loading the face models"
            Text(if (starting) "Getting the face check ready" else "The face check cannot run on this phone", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Color.Black)
            if (!starting) Text("Nobody can be marked by face on this phone now. Tell the person who looks after the app.", fontSize = 17.sp, color = Color.Black)
            // A damaged face store in a real build: the way out is a fresh sign-in, which deletes the face data.
            Text(if (broken != null && !com.example.erp.app.BuildConfig.DEBUG) "Sign out and sign in again; this deletes the face data on this phone." else broken ?: state, fontSize = 15.sp, color = if (starting) Color.Black else RED)
            OutlinedButton(onClick = { onDone(null) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Back", fontSize = 18.sp) }
        }
        return
    }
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
    fun newSession() = Session(false, "", tag, if (selfie) "front" else "back", FaceKit.engine!!, FaceKit.store, FaceKit.voice, speakResult = false, record = false, cue = cue?.let(::stepOf))
    var session by remember { mutableStateOf(newSession()) }
    key(session) {
        val s = session
        val check = rememberCheck(s, selfie, who, people, face, run)
        FaceCapture(
            s, selfie, onClose = { s.cancel(); onDone(null) }, onAgain = { s.cancel(); session = newSession() }, failed = {},
            card = { _ -> FaceCard(check, people, face, run, onAgain = { s.cancel(); session = newSession() }, onDone = onDone, cue = cue) },
            outcome = check.good, outcomeText = check.headline,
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
private class Check(val own: Boolean, val byName: Boolean, val team: TeamCheck?) {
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
private fun rememberCheck(s: Session, selfie: Boolean, who: FaceWho?, people: List<FaceWho>, face: Boolean, run: CaptureRun?): Check {
    val check = remember(s) { Check(own = selfie && who != null, byName = who == null, team = run?.takeIf { !(selfie && who != null) }?.let { TeamCheck(it, who?.employee) }) }
    ForgetWhenGone(s, check.team)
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
        FaceKit.voice.say(if (d.outcome == FaceOutcome.ACCEPTED && shown != null) "Recognised: $target" else if (d.outcome == FaceOutcome.ACCEPTED) "Recognised. Thank you." else d.words)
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
            picks = person?.let { FacePicks.picksSince(times, it.made, System.currentTimeMillis()) } ?: 0, limit = settings.picksBeforeBlock, floor = REREG_FLOOR,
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
            if (listOf("Recognised", "Not sure", "Already", "Wrong").none { r.title.startsWith(it) }) FaceKit.voice.say(r.title)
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

/** What a finished capture means, said on the trial's result card, with the one way on. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FaceCard(check: Check, people: List<FaceWho>, face: Boolean, run: CaptureRun?, onAgain: () -> Unit, onDone: (FaceShot?) -> Unit, cue: Cue?) {
    val d = check.decision
    val good = check.good == true
    Text(if (good) "✓" else "✗", fontSize = 64.sp, color = if (good) GREEN else RED)
    Text(check.headline ?: "Checking", fontSize = 28.sp, fontWeight = FontWeight.Bold, color = if (good) GREEN else if (check.good == false) RED else Color.Black)
    val toPm = d != null && (d.outcome == FaceOutcome.TO_PM || d.outcome == FaceOutcome.TO_PM_AND_HR || d.handMark)
    when {
        !check.live -> Text("No good live face was seen. Take it again.", fontSize = 17.sp, color = Color.Black)
        !face -> Text("The photo goes with the save.", fontSize = 17.sp, color = Color.Black)
        check.asking || d == null -> Text("Checking the face.", fontSize = 17.sp, color = Color.Black)
        namesOpen(check, run) -> {
            // After the failed checks of this session (P155 (b)): the supervisor picks the name, the server checks the
            // photo against that worker, and an accepted pick is a hand mark that waits for the project manager.
            Text("Pick the worker's name. The photo is checked against that worker. A pick is a mark by hand and waits for the project manager.", fontSize = 17.sp, color = Color.Black)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (p in people) OutlinedButton(onClick = { check.picked = p.employee }, modifier = Modifier.height(56.dp)) { Text(p.name ?: p.employee, fontSize = 16.sp) }
            }
        }
        else -> Text(d.words, fontSize = 17.sp, color = Color.Black)
    }
    check.note?.let { Text("⚠ $it", fontSize = 15.sp, color = RED) }
    val photo = check.photo
    val seen = cue?.takeIf { check.cueSeen }
    val answer: FaceShot? = when {
        !check.live || photo == null -> null
        !face -> FaceShot(photo, cue = seen)
        d == null || check.picked == null || check.asking -> null
        // How the worker was chosen goes with the save (T5): built by the rules (`TeamCapture`), never here.
        else -> FaceShot(photo, FaceVerdict(good, check.picked, d.words, toPm, mark = check.mark.takeIf { good && !check.own }), cue = seen)
    }
    if (answer != null && (good || d?.outcome == FaceOutcome.TO_PM || d?.outcome == FaceOutcome.TO_PM_AND_HR)) {
        Button(onClick = { onDone(answer) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text(if (good) "Use this" else "Done", fontSize = 18.sp) }
    }
    OutlinedButton(onClick = onAgain, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Again", fontSize = 18.sp) }
    OutlinedButton(onClick = { onDone(null) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Back", fontSize = 18.sp) }
}
