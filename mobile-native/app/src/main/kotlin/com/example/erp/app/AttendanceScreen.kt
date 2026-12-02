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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.After
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.AttendanceRefusal
import com.example.erp.core.CheckInSite
import com.example.erp.core.EntryState
import com.example.erp.core.Fence
import com.example.erp.core.Format
import com.example.erp.core.NoPlace
import com.example.erp.core.OwnAction
import com.example.erp.core.OwnEntry
import com.example.erp.core.OwnFacts
import com.example.erp.core.Outcome
import com.example.erp.core.PlaceKind
import com.example.erp.core.PlaceLine
import com.example.erp.core.PlaceRead
import com.example.erp.core.SaveResult
import com.example.erp.core.Tone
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
}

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
)

/** One request as it was sent: a retry sends exactly this again, under the same ID. [what] says it in words. */
class Unsent(val key: String, val id: String, val action: String, val method: String, val args: Map<String, String?>, val what: String)

/**
 * The request IDs of what the server has not accepted yet, and the one request that got no answer. Held outside the
 * screens by whoever shows them, so leaving and coming back keeps them: a retry is the same request, never a second
 * one. A new ID is made only after the server accepted. In memory only (a photo inside an unanswered request too).
 */
class AttendanceDraft(private val newId: () -> String = { UUID.randomUUID().toString() }) {
    private val ids = mutableMapOf<String, String>()

    /** A request that got no answer, so it may have arrived: only "Try again" and "Discard" until it is settled. */
    var unanswered by mutableStateOf<Unsent?>(null)
        private set

    /** The one ID for [key] (an entry, a check-out, a send) until the server accepted it. */
    fun id(key: String): String = ids.getOrPut(key, newId)

    fun noAnswer(request: Unsent) {
        unanswered = request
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
internal const val SENDING = "Sending. It counts only when the server answers."
private const val NO_ANSWER = "No answer came from the server."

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
    PlaceKind.NO_FENCE -> StatusKind.INFO
    PlaceKind.MISSING -> StatusKind.NONE
    PlaceKind.MADE_UP -> StatusKind.BAD
}

/**
 * Sends one request and sorts the answer: accepted, refused (the ID stays for the corrected request), or no answer
 * at all (kept as [AttendanceDraft.unanswered]). Nothing is reported as done before the server's answer.
 */
internal fun sendOnce(
    draft: AttendanceDraft, actions: AttendanceActions, request: Unsent, sign: Boolean,
    onSending: (Boolean) -> Unit, onTrouble: (String?) -> Unit, onRefused: (SaveResult, String?) -> Unit, onDone: (SaveResult) -> Unit,
) {
    onTrouble(null)
    val go = {
        onSending(true)
        actions.save(request.id, request.action, request.method, request.args) { answer, code ->
            onSending(false)
            when (answer.outcome) {
                Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                    draft.answered(request.key, accepted = true)
                    onDone(answer)
                    actions.refresh()
                }
                Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> {
                    draft.noAnswer(request)
                    onTrouble(NO_ANSWER)
                }
                Outcome.REFUSED, Outcome.NOT_ALLOWED, Outcome.NOT_SIGNED_IN -> {
                    draft.answered(request.key, accepted = false)
                    onRefused(answer, code)
                }
            }
        }
    }
    if (sign) actions.sign(request.what) { signed, why -> if (signed) go() else onTrouble(why ?: "Not signed. Nothing was sent.") } else go()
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
internal fun PlacePart(fence: Fence?, siteLabel: String, place: PlaceRead?, actions: AttendanceActions, onRead: () -> Unit) {
    val line = place?.let { Attendance.placeLine(fence, siteLabel, it) }
    Eyebrow("Where you are")
    if (line == null) Status(StatusKind.WAIT, "Looking for your location.") else Status(placeKind(line.kind), line.words)
    OutlineButton("Read the place again", onRead)
    if (place is PlaceRead.Missing && place.why != NoPlace.CHOSEN && actions.phoneSettings != null) OutlineButton("Phone settings for location", actions.phoneSettings)
}

/** After a send without an answer: the request as it was sent, unchangeable, with only "Try again" and "Discard". */
@Composable
internal fun UnansweredView(request: Unsent, trouble: String?, sending: Boolean, online: Boolean, signed: Boolean, checkWhere: String, onBack: () -> Unit, onRetry: () -> Unit, onDiscard: () -> Unit) = AttendancePage {
    TopBar(onBack = onBack)
    Text("No answer yet", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Notice(
        StatusKind.WARN,
        "This was sent, but no answer came, so it may already have arrived. Try again sends exactly the same request and cannot record it twice. " +
            "Discard forgets it on this phone only: it may still exist on the server, so check $checkWhere.",
    )
    Panel { Text(request.what, style = MaterialTheme.typography.titleMedium) }
    if (trouble != null) Notice(StatusKind.BAD, trouble)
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
 * numbers; a returned check-in can be corrected only while the server's state is "Returned", and a rejected one
 * never; every save carries a request ID kept until the server answered, and after a lost answer the request is
 * locked to "Try again" and "Discard". The person's own check-in, check-out and correction are their own act in an
 * app that is already unlocked: they are signed with the fingerprint only where the setting asks for it (B33, off by
 * default). How a check-in not yet approved is worded follows B30. Without a connection nothing is recorded and
 * nothing is kept to send later (the waiting list is a later piece).
 */
@Composable
fun AttendanceScreen(facts: OwnFacts, actions: AttendanceActions, onLeave: () -> Unit, draft: AttendanceDraft = remember { AttendanceDraft() }, settings: AppSettings = AppSettings.DEFAULTS) {
    var siteName by rememberSaveable { mutableStateOf<String?>(null) }
    var correcting by rememberSaveable { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<String?>(null) }
    var refusal by remember { mutableStateOf<AttendanceRefusal?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var sending by remember { mutableStateOf(false) }
    var place by remember { mutableStateOf<PlaceRead?>(null) }
    // The server asked for a selfie the site's settings did not announce (`photo_needed`).
    var selfieAsked by remember { mutableStateOf(false) }
    val waiting = settings.attendanceUnapprovedWaiting
    val fingerprint = settings.ownRequestFingerprint
    val sites = facts.sites.orEmpty()
    val site = sites.firstOrNull { it.name == siteName } ?: sites.firstOrNull()
    val toCorrect = facts.days.orEmpty().firstOrNull { it.name == correcting && EntryState.of(it.state) == EntryState.RETURNED }

    fun readPlace() {
        place = null
        actions.place.read { place = it }
    }
    LaunchedEffect(Unit) { readPlace() }

    fun home() {
        correcting = null
        result = null
        refusal = null
        trouble = null
    }

    fun send(request: Unsent, where: Pair<String?, PlaceLine?>, done: (SaveResult) -> Unit) {
        refusal = null
        sendOnce(
            draft, actions, request, fingerprint, { sending = it }, { trouble = it },
            onRefused = { answer, code ->
                refusal = Attendance.refusal(code, answer.sentence, where.first, where.second)
                if (refusal?.after == After.SELFIE) selfieAsked = true
            },
            onDone = done,
        )
    }

    fun checkIn(target: CheckInSite, at: PlaceRead) {
        val begin = { photo: String? ->
            val key = "in|${target.name}|${target.shiftNow}|${Attendance.attendanceDate(target.shifts, target.shiftNow)}"
            val id = draft.id(key)
            val shift = Attendance.shiftLine(target.shifts, target.shiftNow)?.let { ", $it" }.orEmpty()
            val fields = Attendance.checkInFields(target.name, at, photo, id, facts.clockOffsetS)
            send(Unsent(key, id, "Check in", Attendance.CHECK_IN, Attendance.payload(fields), "Check in at ${target.label}$shift"), target.label to Attendance.placeLine(target.fence, target.label, at)) {
                selfieAsked = false
                result = Attendance.checkedIn(it.fields, waiting)
            }
        }
        trouble = null
        if (target.selfPhotoRequired || selfieAsked) actions.photo.take(true) { photo -> if (photo == null) trouble = "No selfie was taken. Nothing was sent." else begin(photo) }
        else begin(null)
    }

    fun checkOut(target: CheckInSite, entry: OwnEntry, at: PlaceRead) {
        val key = "out|${entry.name}"
        val id = draft.id(key)
        val fields = Attendance.checkOutFields(entry.name, at, id, facts.clockOffsetS)
        send(Unsent(key, id, "Check out", Attendance.CHECK_OUT, Attendance.payload(fields), "Check out at ${target.label}"), target.label to Attendance.placeLine(target.fence, target.label, at)) {
            result = Attendance.checkedOut(it.fields)
        }
    }

    fun correct(entry: OwnEntry, label: String, fence: Fence?, remarks: String, photo: String?, at: PlaceRead) {
        val key = "correct|${entry.name}|${entry.revision}"
        val id = draft.id(key)
        val fields = Attendance.correctFields(entry, remarks, at, photo, id, facts.clockOffsetS)
        val what = "Send the corrected check-in of ${Format.date(entry.attendanceDate)} again"
        send(Unsent(key, id, "Correct a check-in", Attendance.CORRECT, Attendance.payload(fields), what), label to Attendance.placeLine(fence, label, at)) {
            selfieAsked = false
            correcting = null
            result = Attendance.corrected(it.fields, waiting)
        }
    }

    val unanswered = draft.unanswered
    when {
        unanswered != null -> {
            BackHandler(onBack = onLeave)
            UnansweredView(
                unanswered, trouble, sending, facts.online, fingerprint, "My days", onBack = onLeave,
                onRetry = { send(unanswered, null to null) { result = if (unanswered.method == Attendance.CHECK_OUT) Attendance.checkedOut(it.fields) else if (unanswered.method == Attendance.CORRECT) Attendance.corrected(it.fields, waiting) else Attendance.checkedIn(it.fields, waiting) } },
                onDiscard = {
                    draft.discard()
                    trouble = null
                    result = "Discarded on this phone. The first request may already be recorded on the server: check My days before you try again."
                    actions.refresh()
                },
            )
        }
        result != null -> {
            BackHandler(onBack = ::home)
            AttendancePage {
                TopBar(onBack = ::home)
                Text("My attendance", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                result?.let { Notice(if (it.startsWith("Discarded")) StatusKind.WARN else StatusKind.OK, it) }
                OutlineButton("Back to my attendance", ::home)
            }
        }
        toCorrect != null -> {
            val entrySite = sites.firstOrNull { it.name == toCorrect.site }
            BackHandler(onBack = ::home)
            CorrectView(
                toCorrect, entrySite?.label ?: toCorrect.site, entrySite?.fence, entrySite?.selfPhotoRequired == true || selfieAsked, place, facts.online, trouble, refusal, sending, fingerprint, actions,
                onRead = ::readPlace, onBack = ::home, onRefresh = { home(); actions.refresh() },
                onSend = { remarks, photo, at -> correct(toCorrect, entrySite?.label ?: toCorrect.site, entrySite?.fence, remarks, photo, at) },
            )
        }
        else -> {
            BackHandler(onBack = onLeave)
            OwnHome(
                facts, site, place, waiting, fingerprint, selfieAsked, trouble, refusal, sending, actions, onLeave,
                onSite = { siteName = it; refusal = null; trouble = null },
                onRead = ::readPlace,
                onWithoutPlace = { place = PlaceRead.Missing(NoPlace.CHOSEN); refusal = null },
                onRefresh = { refusal = null; trouble = null; actions.refresh() },
                onCheckIn = ::checkIn, onCheckOut = ::checkOut,
                onCorrect = { refusal = null; trouble = null; correcting = it; readPlace() },
            )
        }
    }
}

/** The one way on a refusal leads to, where the page does not already have it. */
@Composable
private fun AfterRefusal(refusal: AttendanceRefusal?, actions: AttendanceActions, onWithoutPlace: (() -> Unit)?, onRefresh: () -> Unit) {
    if (refusal == null) return
    Notice(StatusKind.BAD, refusal.sentence)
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
    actions: AttendanceActions, onBack: () -> Unit, onSite: (String) -> Unit, onRead: () -> Unit, onWithoutPlace: () -> Unit, onRefresh: () -> Unit,
    onCheckIn: (CheckInSite, PlaceRead) -> Unit, onCheckOut: (CheckInSite, OwnEntry, PlaceRead) -> Unit, onCorrect: (String) -> Unit,
) = AttendancePage {
    TopBar(onBack = onBack)
    Text("My attendance", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    if (!facts.online) Notice(StatusKind.NONE, NO_CONNECTION_NOW)
    val sites = facts.sites
    val days = facts.days
    when {
        sites == null -> {
            Status(StatusKind.BAD, "Your check-in sites could not be loaded.")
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
                Attendance.shiftLine(site.shifts, site.shiftNow)?.let { Text(it, style = MaterialTheme.typography.bodyLarge) }
                Attendance.attendanceDate(site.shifts, site.shiftNow)?.let { Text("Counts for ${Format.date(it)}.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
            }
            if (days == null) {
                // Without the person's days the app cannot tell whether they are checked in: it offers nothing.
                Status(StatusKind.BAD, "Your attendance could not be loaded, so nothing can be recorded from here just now.")
                OutlineButton("Refresh", onRefresh)
            } else {
                val now = Attendance.ownNow(site, days, waiting)
                Status(attendanceKind(now.tone), now.line)
                val acts = now.action == OwnAction.CHECK_IN || now.action == OwnAction.CHECK_OUT
                if (acts) {
                    PlacePart(site.fence, site.label, place, actions, onRead)
                    if (place is PlaceRead.Missing) Notice(StatusKind.INFO, "You can go on without a location. It is marked, and the approver decides.")
                }
                val selfie = now.action == OwnAction.CHECK_IN && (site.selfPhotoRequired || selfieAsked)
                if (selfie) Status(StatusKind.INFO, "This site asks for a selfie with the check-in.")
                if (trouble != null) Notice(StatusKind.BAD, trouble)
                AfterRefusal(refusal, actions, onWithoutPlace.takeIf { acts }, onRefresh)
                val without = if (place is PlaceRead.Missing) " without a location" else ""
                val with = if (fingerprint) ", with your fingerprint" else ""
                val entry = now.entry
                when {
                    sending -> Status(StatusKind.WAIT, SENDING)
                    // Nothing is offered that cannot be sent now.
                    !facts.online -> Unit
                    now.action == OwnAction.CORRECT && entry != null -> MainButton("Correct and send again", { onCorrect(entry.name) }, forward = true)
                    place == null -> Unit
                    now.action == OwnAction.CHECK_IN -> MainButton((if (selfie) "Take a selfie and check in" else "Check in") + without + with, { onCheckIn(site, place) })
                    now.action == OwnAction.CHECK_OUT && entry != null -> MainButton("Check out$without$with", { onCheckOut(site, entry, place) })
                }
            }
        }
    }

    Eyebrow("My days")
    when {
        days == null -> Text("Your days could not be loaded.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        days.isEmpty() -> Text("No check-ins yet.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        else -> {
            for (entry in days.take(SHOWN_DAYS)) {
                val (tone, word) = Attendance.ownWord(entry.state, waiting)
                val state = EntryState.of(entry.state)
                val line = listOfNotNull(
                    sites.orEmpty().firstOrNull { it.name == entry.site }?.label ?: entry.site,
                    entry.checkInTime?.let { "in ${Attendance.clock(it)}" },
                    entry.checkOutTime?.let { "out ${Attendance.clock(it)}" },
                    "no location".takeIf { entry.locationMissing },
                    "sent later".takeIf { entry.capturedOffline },
                    entry.reviewRemarks?.takeIf { state == EntryState.RETURNED || state == EntryState.REJECTED }?.let { "reason: ${Format.short(it, 120)}" },
                ).joinToString(" · ")
                RowCard(R.drawable.ic_today, Format.date(entry.attendanceDate), line, pill = attendanceKind(tone) to word)
                // Only while the server's state is "Returned": a rejected check-in is final.
                if (state == EntryState.RETURNED) OutlineButton("Correct the check-in of ${Format.date(entry.attendanceDate)}", { onCorrect(entry.name) })
            }
            if (days.size > SHOWN_DAYS) Text("Older days are on the web desk.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
    }
}

/** How many of the newest days the list shows (the server sends up to 100). */
private const val SHOWN_DAYS = 31

@Composable
private fun CorrectView(
    entry: OwnEntry, siteLabel: String, fence: Fence?, selfie: Boolean, place: PlaceRead?, online: Boolean, trouble: String?, refusal: AttendanceRefusal?, sending: Boolean, fingerprint: Boolean,
    actions: AttendanceActions, onRead: () -> Unit, onBack: () -> Unit, onRefresh: () -> Unit, onSend: (remarks: String, photo: String?, at: PlaceRead) -> Unit,
) = AttendancePage {
    // In memory only, like everything a person types; the photo too.
    var remarks by remember(entry.name) { mutableStateOf("") }
    var photo by remember(entry.name) { mutableStateOf<String?>(null) }
    var noPhoto by remember(entry.name) { mutableStateOf(false) }
    TopBar(onBack = onBack)
    Text("Correct your check-in", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Text("${Format.date(entry.attendanceDate)}, $siteLabel", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    entry.reviewRemarks?.let { Notice(StatusKind.WARN, "Returned by the approver. Reason: $it") }
    Text("The check-in time stays the first one. The corrected check-in goes to the approver again.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    ReasonField(remarks, { remarks = it.take(Attendance.MAX_REMARKS) }, "What did you correct? (needed)")
    PlacePart(fence, siteLabel, place, actions, onRead)
    if (place is PlaceRead.Missing) Notice(StatusKind.INFO, "You can go on without a location. It is marked, and the approver decides.")
    if (selfie) {
        Status(if (photo == null) StatusKind.INFO else StatusKind.OK, if (photo == null) "A new selfie is needed only when the first check-in had none." else "A new selfie was taken and goes along.")
        OutlineButton(if (photo == null) "Take a selfie" else "Take the selfie again", { actions.photo.take(true) { taken -> if (taken == null) noPhoto = true else { photo = taken; noPhoto = false } } })
        if (noPhoto) Status(StatusKind.WARN, "No selfie was taken.")
    }
    if (trouble != null) Notice(StatusKind.BAD, trouble)
    AfterRefusal(refusal, actions, null, onRefresh)
    when {
        sending -> Status(StatusKind.WAIT, SENDING)
        !online -> Notice(StatusKind.NONE, NO_CONNECTION_NOW)
        remarks.isBlank() -> Status(StatusKind.INFO, "Say what you corrected. Then it can be sent.")
        place == null -> Unit
        else -> MainButton(if (fingerprint) "Send again with your fingerprint" else "Send again", { onSend(remarks, photo, place) })
    }
    OutlineButton("Do not send", onBack)
}
