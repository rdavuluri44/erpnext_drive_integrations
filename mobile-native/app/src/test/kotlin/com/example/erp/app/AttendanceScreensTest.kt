package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.filterToOne
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onChildren
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onParent
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.After
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.CheckInSite
import com.example.erp.core.Cue
import com.example.erp.core.HeldStep
import com.example.erp.core.CueAnswer
import com.example.erp.core.Format
import com.example.erp.core.HrRead
import com.example.erp.core.ServerCue
import com.example.erp.core.EntryPage
import com.example.erp.core.Fence
import com.example.erp.core.NoPlace
import com.example.erp.core.OwnEntry
import com.example.erp.core.Outbox
import com.example.erp.core.OwnFacts
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.PlaceRead
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.Saver
import com.example.erp.core.SentRecord
import com.example.erp.core.SiteAsset
import com.example.erp.core.SiteShift
import com.example.erp.core.TeamFacts
import com.example.erp.core.TeamSheet
import com.example.erp.core.TeamSite
import com.example.erp.core.TeamWorker
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Own and team attendance: every view in every look, at double font and on a tablet; every button leads somewhere;
 * nothing shows as recorded before the server's answer. The tests are named by the rows of the path table in
 * `core` Attendance.kt.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AttendanceScreensTest {
    @get:Rule
    val compose = createComposeRule()

    /** A Monday morning, on the pretend server's clock and the phone's. */
    private val now = LocalDateTime.of(2026, 11, 30, 9, 0)
    private val today: LocalDate = now.toLocalDate()
    private val signed = mutableListOf<String>()
    private var fingerprintMatches = true
    private var left = 0
    private var settingsNow by mutableStateOf(AppSettings.DEFAULTS)
    private val fingerprintOn = AppSettings.DEFAULTS.with(AppSettings.OWN_REQUEST_FINGERPRINT, true)!!
    /** What happens while the fingerprint is asked (a clock changed meanwhile, in a test). */
    private var onFingerprint: () -> Unit = {}
    private val sign: (String, (Boolean, String?) -> Unit) -> Unit = { what, done -> signed += what; onFingerprint(); done(fingerprintMatches, if (fingerprintMatches) null else "Not recognised. 4 tries left.") }

    // ---- The stand-in, as the test build shows it.

    private fun previewOwn(palette: Palette = Palettes.LIGHT, settings: AppSettings = AppSettings.DEFAULTS, at: LocalDateTime = now): PretendAttendance {
        val server = PretendAttendance { at }
        val draft = AttendanceDraft()
        settingsNow = settings
        compose.setContent { ErpTheme(palette) { AttendancePreviewScreen(sign, onLeave = { left++ }, server = server, draft = draft, settings = settingsNow) } }
        return server
    }

    private fun previewTeam(palette: Palette = Palettes.LIGHT, engineerCheck: Boolean = false): PretendAttendance {
        val server = PretendAttendance { now }.also { it.engineerCheck = engineerCheck }
        val draft = AttendanceDraft()
        compose.setContent { ErpTheme(palette) { TeamPreviewScreen(sign, onLeave = { left++ }, server = server, draft = draft) } }
        return server
    }

    // ---- The screens on their own, against answers given in turn.

    private val inside = PlaceRead.Fix(17.0, 78.0, 8.0, now)
    private val day = SiteShift("SHIFT-DAY", "Day", "08:00", "20:00", today)
    private val ownSite = CheckInSite("SITE-A", "Site A", Fence(17.0, 78.0, 100.0, 50.0), listOf(day), "SHIFT-DAY", selfPhotoRequired = false)

    /** ead47fb: a Poor GPS site, as `bootstrap` sends it (`no_location_face_required` true wherever allowed). */
    private val poorGps = ownSite.copy(noLocationAllowed = true, noLocationFaceRequired = true)
    private val teamSite = TeamSite("SITE-A", "Site A", supervisor = true, approver = false, verifier = false, shifts = listOf(day), shiftNow = "SHIFT-DAY", assets = listOf(SiteAsset("AST-1", "Excavator 1")))
    private val checkedIn = Reply.Answer(200, fields = mapOf("name" to "FAE-1", "state" to "Submitted", "check_in_time" to "2026-11-30 08:57:03", "location_missing" to "false"))
    private val drafted = Reply.Answer(200, fields = mapOf("name" to "FAE-7", "state" to "Draft", "revision" to "1"))

    private class Sent(val method: String, val id: String, val args: Map<String, String?>) {
        val payload: JSONObject get() = JSONObject(args.getValue("payload")!!)
    }

    private inner class Script(vararg replies: Reply, signing: Boolean = false, outbox: OutboxStore? = null, asks: Boolean = false) {
        /** b42: what `request_status` answers ([asks]), and the keys it was asked for. */
        var status: com.example.erp.core.RequestStatus? = null
        val asked = mutableListOf<String>()
        /** P172: the server's step, whether the camera saw it done, and what the key answers. */
        var cueReply = CueAnswer(ServerCue("cue-1", Cue.BLINK, 30), null)
        var cueDone = true
        var cuesAsked = 0
        /** b136: the phone's steady clock the step's time is counted on (ms). */
        var steadyNow = 0L
        /** b136: the camera of the online check-in in a test (null: the step first, then [cued], as a stand-in does). */
        var steppedBy: ((StepAsk, (FaceShot?) -> Unit) -> Unit)? = null
        /** What happens while the camera is open for the step (a clock changed meanwhile, in a test). */
        var onCamera: () -> Unit = {}
        /** The phone's time the screen reads; a test may move it on (while the camera is open). */
        var at = now
        var keyOutcome: KeyOutcome<ByteArray> = KeyOutcome.Done(byteArrayOf(1, 2, 3))
        val keySigned = mutableListOf<String>()
        /** b97: true: the key's question stays open until the page closes it. */
        var holdKey = false
        /** b107: whether this phone holds the person's sign-in key (`SignupStore.enrolled`). */
        var keyHeld = true
        /** b120: how often the screen read the phone's place. */
        var placeReads = 0
        var keyClosed = 0
        /** b97: true: the key signs a late document with the save's fingerprint; false: it cannot (the plain question). */
        var lateKey = false
        val lateSigned = mutableListOf<Pair<com.example.erp.core.LateSave, String>>()
        val answers = ArrayDeque(replies.toList())
        val sent = mutableListOf<Sent>()
        var place: PlaceRead = inside
        var photo: String? = "data:image/jpeg;base64,AAAA"
        var photos = 0
        /** How many of [photos] were face checks. */
        var faces = 0
        /** What the phone's face check says about the next capture (plan of 1 Dec); null: no face check. */
        var verdict: FaceVerdict? = FaceVerdict(true, null, "Recognised. Accepted.", toPm = false, mark = com.example.erp.core.FaceMark(com.example.erp.core.FaceMark.MATCHED, attemptId = "attempt-000000000001"))
        /** Whose face the last capture had to be. */
        var faceOf: String? = null
        /** The server's answer to `face_identify`. */
        var identified: com.example.erp.core.Identified = com.example.erp.core.Identified.NoMatch
        /** The capture session as the face check got it, at each capture. */
        val sessions = mutableListOf<com.example.erp.core.Capture>()
        /** What the face check does to the session at a capture: none by default; a failed check in a test. */
        var onCapture: (CaptureRun) -> Unit = {}
        /** True: a face answer waits in [lateFace] until the test sends it. */
        var holdFace = false
        var lateFace: (() -> Unit)? = null
        var refreshed = 0
        val more = mutableListOf<String>()
        var settingsOpened = 0
        /** b120: taps of "Open This phone". */
        var phoneOpened = 0
        var holding = false
        var held: (() -> Unit)? = null
        val pages = mutableMapOf<String, EntryPage>()
        private val codes = RefusalCodes { _, _, _ -> answers.removeFirst() }
        private val saver = Saver(Tracer(), codes)
        val actions = AttendanceActions(
            sign = sign,
            save = { id, action, method, args, done ->
                sent += Sent(method.substringAfterLast('.'), id, args)
                val deliver = { done(saver.save(id, action, method, args), codes.take(id)) }
                if (holding) held = deliver else deliver()
            },
            place = { done -> placeReads++; done(place) },
            photo = object : PhotoTaker {
                override fun take(selfie: Boolean, done: (photo: String?) -> Unit) { photos++; done(photo) }
                override fun face(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, run: CaptureRun?, done: (FaceShot?) -> Unit) {
                    photos++
                    faces++
                    faceOf = who?.employee
                    run?.let { sessions += it.session; onCapture(it) }
                    val shot = photo?.let { FaceShot(it, verdict) }
                    if (holdFace) lateFace = { done(shot) } else done(shot)
                }

                override fun cued(cue: Cue, who: FaceWho?, done: (FaceShot?) -> Unit) {
                    photos++
                    faceOf = who?.employee
                    onCamera()
                    done(photo?.let { FaceShot(it, verdict.takeIf { who != null }, cue.takeIf { cueDone }) })
                }

                override fun stepped(ask: StepAsk, who: FaceWho?, done: (FaceShot?) -> Unit) {
                    steppedBy?.let { return it(ask, done) }
                    super.stepped(ask, who, done)
                }
            },
            refresh = { refreshed++ },
            more = { site -> more += site },
            phoneSettings = { settingsOpened++ },
            identify = { _, _, _, _, _, done -> done(identified) },
            now = { at },
            key = if (!signing) null else CheckInKey(
                cue = { done -> cuesAsked++; done(cueReply) },
                sign = { text, done ->
                    keySigned += text
                    onFingerprint()
                    // b97: held open as MainActivity's guard holds it: leaving the page closes it (Cancelled).
                    if (holdKey) FingerprintQuestion.close = { keyClosed++; done(KeyOutcome.Cancelled) } else done(keyOutcome)
                },
                held = { keyHeld },
                steady = { steadyNow },
                // b97: MainActivity's late question: the key's where it can sign ([lateKey]), else the plain one (as `askSigned`).
                signLate = { what, late, text, done ->
                    if (!lateKey) sign(what) { ok, why -> done(if (ok) LateAnswer.Confirmed else LateAnswer.No(why ?: NOT_SIGNED)) }
                    else { lateSigned += late to text; onFingerprint(); done(LateAnswer.Signed(byteArrayOf(1, 2, 3))) }
                },
            ),
            status = if (!asks) null else { key -> asked += key; status },
            outbox = outbox,
            toPhone = { phoneOpened++ },
        )
        /** The entries whose photo loads (a plain square); every other photo cannot be loaded. */
        val photoEntries = mutableSetOf<String>()
        val entryPages = EntryPages(entry = { name, done -> done(pages[name]) }, photo = { name, done -> done(if (name in photoEntries) androidx.compose.ui.graphics.ImageBitmap(8, 8) else null) })
    }

    private var ownFacts by mutableStateOf(OwnFacts("EMP-ME", listOf(ownSite), emptyList(), online = true))
    private var onScreen by mutableStateOf(true)

    private fun showOwn(script: Script, facts: OwnFacts = ownFacts, settings: AppSettings = AppSettings.DEFAULTS, draft: AttendanceDraft = AttendanceDraft(), palette: Palette = Palettes.LIGHT) {
        ownFacts = facts
        settingsNow = settings
        compose.setContent { ErpTheme(palette) { if (onScreen) AttendanceScreen(ownFacts, script.actions, onLeave = { onScreen = false }, draft = draft, settings = settingsNow) } }
    }

    private fun worker(id: String, name: String, state: String = Attendance.NOT_RECORDED, entry: String? = null, capture: Boolean = true, edit: Boolean = false, machine: Boolean = false) =
        TeamWorker(id, name, "Helper", machine, entry, state, if (entry != null) 2 else null, capture, edit)

    private fun team(vararg workers: TeamWorker, site: TeamSite = teamSite, total: Int = workers.size, online: Boolean = true, records: List<SentRecord> = emptyList()) = TeamFacts(
        "EMP-ME", listOf(site), mapOf(site.name to TeamSheet(workers.toList(), total, total > workers.size, today, workers.count { it.state in listOf(Attendance.NOT_RECORDED, "Draft", "Returned") })), records, 0, online,
    )

    private fun showTeam(script: Script, facts: TeamFacts, draft: AttendanceDraft = AttendanceDraft(), faces: TeamFaces? = faces(), records: Boolean = false) {
        compose.setContent { ErpTheme(Palettes.LIGHT) { if (onScreen) TeamScreen(facts, script.actions, script.entryPages, onLeave = { onScreen = false }, draft = draft, faces = faces, openFaces = { facesOpened++ }, records = records) } }
    }

    /** How often My team asked for the server's Faces screen (walk F1). */
    private var facesOpened = 0

    /** Face marking on this phone (the face files and a role with face work), every worker registered unless said. */
    private val handMarked = mutableListOf<String>()
    private fun faces(vararg not: Pair<String, com.example.erp.core.WorkerFace>) =
        TeamFaces(face = { id -> not.toMap()[id] ?: com.example.erp.core.WorkerFace.REGISTERED }, handMarked = { handMarked += it })

    // ---- Team marking without signal (X rows of TeamOffline.kt).

    private val kept = mutableListOf<OfflineMark>()
    private val dismissed = mutableListOf<String>()
    private val limits = com.example.erp.core.FaceLimits(0.45, 0.05, 0.3, 0.8, 0.3, 3, 7, 1, 10, 5, 5, 3, 2, 7, 120, 120)

    /** The face part with marking without signal: [fresh] synced within the limit, [closed] the lock's sentence. */
    private fun offlineFaces(fresh: Boolean = true, closed: String? = null, rows: List<com.example.erp.core.MarkRow> = emptyList(), keep: Pair<Boolean, String> = true to "Saved on this phone: Worker One.") = TeamFaces(
        face = { com.example.erp.core.WorkerFace.REGISTERED }, handMarked = { handMarked += it },
        offline = OfflineMarks(fresh, closed, com.example.erp.core.HeldMatch(emptyMap(), emptyList(), limits, "model-1"), rows, keep = { m, done -> kept += m; done(keep.first, keep.second) }, dismiss = { dismissed += it }),
    )

    private fun savedRow(state: com.example.erp.core.MarkState, words: String, employee: String = "EMP-1") =
        com.example.erp.core.MarkRow("capture-000000000000000$state".take(40), "me@example.com", employee, "Worker One", teamSite.name, "SHIFT-DAY", today, 0L, state, words)

    /** A site (P155: every site is face-only; the server sends no face switch since #218 c27242c1). */
    private val faceSite = teamSite

    // ---- Helpers, as in the other screen tests.

    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    private fun buttons(label: String) = compose.onAllNodes(hasText(label) and hasClickAction()).fetchSemanticsNodes().size
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun heading(text: String) = reach(compose.onNode(hasText(text) and !hasClickAction())).assertIsDisplayed()
    private fun back() = reach(compose.onNodeWithContentDescription("Back")).performClick()
    private fun cannotBeTapped(text: String) = assertEquals("$text is not a button", 0, compose.onAllNodes(hasText(text, substring = true) and hasClickAction()).fetchSemanticsNodes().size)
    private fun canBeTapped(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).assertIsDisplayed()
    private fun type(text: String) = reach(compose.onNode(hasSetTextAction())).performTextInput(text)

    /** Everything that can be tapped is at least 48 dp tall, and no text reaches past the screen's side. */
    private fun checkLayout(where: String) {
        val root = compose.onRoot().fetchSemanticsNode()
        val min = with(root.layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
        val text = SemanticsMatcher("has text") { it.config.getOrNull(SemanticsProperties.Text) != null }
        for (node in compose.onAllNodes(text).fetchSemanticsNodes()) {
            val words = node.config[SemanticsProperties.Text].joinToString()
            assertTrue("$where: \"$words\" has no size", node.size.width > 0 && node.size.height > 0)
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= root.size.width + 1)
        }
    }

    private fun place(from: String) {
        tap("Place: $from (stand-in)")
        tap("Read the place again")
    }

    // ---- Every view, in every look.

    /** Own attendance: every view from the home and back by its own way; every place the stand-in can play. */
    private fun walkOwn(palette: Palette) {
        previewOwn(palette)
        val name = palette.name
        heading("My attendance")
        shown("Day shift, 08:00 to 20:00")
        shown("Counts for 30-Nov-26.")
        shown("Not checked in yet.")
        shown("Inside the site.")
        shown("This site asks for a selfie with the check-in.")
        checkLayout("$name / own home")
        place("inside")
        shown("About 140 m outside Site A.")
        checkLayout("$name / outside")
        place("outside")
        shown("No location: the phone's location is switched off.")
        // O24 (ead47fb): Site A is no Poor GPS site.
        shown("Turn on location to check in.")
        absent("You can go on without a location.")
        checkLayout("$name / no location")
        place("no location")
        shown("Your phone says this location is made up.")
        checkLayout("$name / made up")
        place("made up")
        shown("Inside the site.")

        tap("Signal: on (stand-in)")
        shown("No connection: this cannot be recorded now.")
        cannotBeTapped("heck in")
        checkLayout("$name / own home offline")
        tap("Signal: off (stand-in)")

        // The other site has no fence and wants no selfie.
        tap("Office")
        shown("Location found, exact to about 8 m.")
        absent("This site asks for a selfie")
        checkLayout("$name / office")
        tap("Site A")

        // No return for correction (P155): no day can be corrected, and a rejection shows no reason.
        cannotBeTapped("Correct")
        absent("reason:")

        tap("Take a selfie and check in")
        shown("Checked in at 09:00. Waiting for approval.")
        checkLayout("$name / result")
        tap("Back to my attendance")
        shown("Checked in at 09:00. Waiting for approval.")
        checkLayout("$name / checked in")
        tap("Check out")
        shown("Checked out at 09:00.")
        back()
        shown("Checked in at 09:00, checked out at 09:00. Waiting for approval.")
        cannotBeTapped("heck out")

        val before = left
        back()
        assertEquals("the home's back leads out", before + 1, left)
    }

    @Test fun ownEveryViewLight() = walkOwn(Palettes.LIGHT)

    @Test fun ownEveryViewDark() = walkOwn(Palettes.DARK)

    @Test fun ownEveryViewOutdoor() = walkOwn(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun ownEveryViewAtDoubleFontSize() = walkOwn(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f) fun ownEveryViewOutdoorAtDoubleFontSize() = walkOwn(Palettes.OUTDOOR)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun ownEveryViewOnATablet() = walkOwn(Palettes.DARK)

    /** The team: the list, a worker, the next worker, sending, my records, an entry and its photo. */
    private fun walkTeam(palette: Palette, wide: Boolean = false) {
        previewTeam(palette)
        val name = palette.name
        heading("My team")
        shown("Marked 1 of 3 for 30-Nov-26. Sent: 1.")
        shown("Nothing to send: none of your drafts is waiting.")
        checkLayout("$name / team")
        tap("Only those still to mark")
        absent("Worker C")
        tap("Only those still to mark")
        tap("Signal: on (stand-in)")
        shown("No connection: this cannot be recorded now.")
        cannotBeTapped("Worker A")
        checkLayout("$name / team offline")
        tap("Signal: off (stand-in)")

        tap("Worker A")
        heading("Worker A")
        tap("Present")
        tap("Operating a machine")
        tap("Excavator 1")
        shown("A present worker is marked by face: the photo is the face check.")
        tap("Take the worker's photo")
        shown("Photo taken. It goes with the save.")
        checkLayout("$name / mark")
        tap("Absent")
        shown("Add the reason for the absence.")
        checkLayout("$name / mark absent")
        tap("Do not save")
        heading("My team")

        // T13: no return for correction (P155): the rejected entry is opened, says so and offers nothing to change.
        tap("Worker C")
        // Walk F4: one line, said once.
        shown("Rejected. The day is not counted. The project manager reviews it.")
        absent("A rejection is final")
        for (button in listOf("Correct", "Change this entry", "Save as a draft")) absent(button)
        checkLayout("$name / rejected entry")
        if (wide) tap("Close") else back()

        // T22: after a save the next worker still to mark opens by itself.
        tap("Worker B")
        tap("Present")
        tap("Take the worker's photo")
        tap("Save as a draft")
        shown("Saved for Worker B as a draft. Not sent yet.")
        heading("Worker A")
        checkLayout("$name / next worker")
        tap("Do not save")
        shown("Marked 2 of 3 for 30-Nov-26. Sent: 1.")

        tap("Send 1 for approval")
        heading("Send for approval")
        shown("1 entry: Site A, Day shift, 08:00 to 20:00")
        shown("1 worker is not marked yet. They can be sent later.")
        checkLayout("$name / send")
        tap("Do not send")
        tap("Send 1 for approval")
        back()
        tap("Send 1 for approval")
        tap("Send with your fingerprint")
        heading("Sent for approval")
        shown("Worker B: waiting for approval.")
        checkLayout("$name / sent")
        tap("Back to the team")
        shown("Marked 2 of 3 for 30-Nov-26. Sent: 2.")

        // A sent entry is opened, not changed.
        tap("Worker B")
        heading("Worker B")
        shown("Waiting for approval.")
        absent("Change this entry")
        if (wide) tap("Close") else back()

        tap("My sent records")
        heading("My sent records")
        absent("reason:")
        checkLayout("$name / records")
        tap("Worker A")
        heading("Worker A")
        shown("Approved.")
        shown("Recorded: 29-Nov-26, 08:52")
        // Walk F12: the stand-in keeps no picture, and says so instead of an empty black area.
        shown("No photo was kept.")
        absent("Show the photo")
        checkLayout("$name / entry")
        if (wide) tap("Close") else back()
        heading("My sent records")
        back()

        val before = left
        back()
        assertEquals("the list's back leads out", before + 1, left)
    }

    @Test fun teamEveryViewLight() = walkTeam(Palettes.LIGHT)

    @Test fun teamEveryViewDark() = walkTeam(Palettes.DARK)

    @Test fun teamEveryViewOutdoor() = walkTeam(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun teamEveryViewAtDoubleFontSize() = walkTeam(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f) fun teamEveryViewOutdoorAtDoubleFontSize() = walkTeam(Palettes.OUTDOOR)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun teamEveryViewOnATablet() = walkTeam(Palettes.DARK, wide = true)

    // ---- Own attendance, row by row.

    @Test
    fun o1_insideTheFence_theCheckInShowsOnlyAfterTheServersAnswer() {
        val script = Script(checkedIn).apply { holding = true }
        showOwn(script)
        shown("Inside the site.")
        tap("Check in")
        shown("Sending. It counts only when the company system answers.")
        absent("Checked in")
        cannotBeTapped("heck in")
        compose.runOnIdle { script.held!!() }
        shown("Checked in at 08:57. Waiting for approval.")
        val sent = script.sent.single()
        assertEquals("self_check_in", sent.method)
        assertEquals(listOf("SITE-A", 17.0, 78.0, "2026-11-30 09:00:00"), listOf(sent.payload.get("site"), sent.payload.get("latitude"), sent.payload.get("longitude"), sent.payload.get("gps_captured_at")))
        assertEquals("the request ID goes in the payload and is the tracking number", sent.id, sent.payload.get("request_id"))
        assertFalse("the server chooses the shift", sent.payload.has("shift"))
        assertEquals("the screen asks for fresh facts after the answer", 1, script.refreshed)
    }

    @Test
    fun o2_outsideTheFence_isSentAndTheServersRefusalSaysHowFar() {
        previewOwn()
        place("inside")
        shown("About 140 m outside Site A.")
        tap("Take a selfie and check in")
        shown("You are about 140 m outside Site A. Go to the site and read the place again.")
        absent("Checked in")
        // Back inside, the same button records it.
        place("outside")
        place("no location")
        place("made up")
        tap("Take a selfie and check in")
        shown("Checked in at 09:00.")
    }

    @Test
    fun o3_noLocation_goesWithItsMarkAndTheApproverDecides() {
        val server = previewOwn()
        tap("Office")
        place("inside")
        place("outside")
        shown("No location: the phone's location is switched off.")
        // O25 (ead47fb): the office is a Poor GPS site: without a location, the selfie with the face check of oneself.
        tap("Take a selfie and check in without a location")
        // The office needs no approval, but without a location the approver always decides.
        shown("Checked in at 09:00. Waiting for approval. No location was recorded, so the approver decides.")
        assertEquals(1, server.myAttendance().first()["location_missing"])
        // The three reasons each have their own words.
        assertEquals(NoPlace.entries.size, NoPlace.entries.map { it.line }.toSet().size)
    }

    @Test
    fun o3_noLocation_everyReasonIsSaidAndThePhonesSettingsAreOffered() {
        val script = Script(checkedIn).apply { place = PlaceRead.Missing(NoPlace.PERMISSION_REFUSED); verdict = null }
        showOwn(script, OwnFacts("EMP-ME", listOf(poorGps), emptyList(), online = true))
        shown("No location: the app is not allowed to read it.")
        tap("Phone settings for location")
        assertEquals(1, script.settingsOpened)
        script.place = PlaceRead.Missing(NoPlace.NO_FIX)
        tap("Read the place again")
        // Walk R7: allowed and on, just no fix in time: no blame on the phone's settings; b42: looked for again by itself.
        shown("No location yet. Go outside or near a window, then try again.")
        absent("Phone settings for location")
        tap("Read the place again")
        shown("No location yet.")
        script.place = PlaceRead.Missing(NoPlace.LOCATION_OFF)
        tap("Read the place again")
        shown("No location: the phone's location is switched off.")
        canBeTapped("Phone settings for location")
        script.place = PlaceRead.Missing(NoPlace.NO_FIX)
        tap("Read the place again")
        tap("Take a selfie and check in without a location")
        val payload = script.sent.single().payload
        assertEquals(true, payload.get("no_location"))
        assertEquals("O25: the face check of oneself", 1, script.faces)
        assertEquals("EMP-ME", script.faceOf)
        assertTrue(payload.has("photo"))
        assertFalse("no invented numbers", payload.has("latitude") || payload.has("longitude") || payload.has("accuracy_m") || payload.has("gps_captured_at"))
    }

    /**
     * O38, O40, O42 (P174): an approved day of work from home: no fence warning far from the site, the place still sent,
     * the selfie with the own face check, and the answer's `work_from_home` on the result line. O41: a supervisor's refusal.
     */
    @Test
    fun o38_aWorkFromHomeDay_noFenceWarningAndTheLineShown() {
        val home = ownSite.copy(workFromHomeToday = true)
        val far = PlaceRead.Fix(17.05, 78.0, 8.0, now)
        val refused = Reply.Answer(417, "Not for supervisors.", mapOf("code" to "wfh_not_for_supervisors"))
        val script = Script(refused, Reply.Answer(200, fields = checkedIn.fields + ("work_from_home" to "true"))).apply { place = far }
        showOwn(script, OwnFacts("EMP-ME", listOf(home), emptyList(), online = true))
        shown("Work from home today (approved).")
        absent("outside")
        shown("Work from home: a selfie with your own face check is needed.")
        absent("This site asks for a selfie")
        tap("Take a selfie and check in")
        shown("Work from home is not for supervisors. Check in at your site.")
        tap("Take a selfie and check in")
        assertEquals("O40: the face check of oneself each time", 2, script.faces)
        assertEquals("EMP-ME", script.faceOf)
        val payload = script.sent.last().payload
        assertEquals(far.latitude, payload.getDouble("latitude"), 0.0)
        assertTrue(payload.has("photo"))
        shown("Checked in at 08:57. Work from home. Waiting for approval.")
    }

    /** O39 (P174): a Poor GPS site on a work-from-home day: no location means no check-in without one. */
    @Test
    fun o39_aWorkFromHomeDayAtAPoorGpsSite_offersNoCheckInWithoutALocation() {
        val script = Script(checkedIn).apply { place = PlaceRead.Missing(NoPlace.LOCATION_OFF) }
        showOwn(script, OwnFacts("EMP-ME", listOf(poorGps.copy(workFromHomeToday = true)), emptyList(), online = true))
        shown("Turn on location to check in.")
        absent("without a location")
        absent("You can go on without a location")
        // b101: location on, no fix yet: the no-fix words, never "Turn on location"; still nothing offered.
        script.place = PlaceRead.Missing(NoPlace.NO_FIX)
        tap("Read the place again")
        shown("No location yet. Go outside or near a window, then try again.")
        absent("Turn on location")
        absent("without a location")
        assertEquals(0, script.sent.size)
    }

    /** O38, O40 (P174) with the signed check-in (P172): the step, the selfie of oneself and the key's signature, no fence. */
    @Test
    fun o38_aWorkFromHomeDay_signed() {
        val far = PlaceRead.Fix(17.05, 78.0, 8.0, now)
        val script = Script(Reply.Answer(200, fields = checkedIn.fields + ("work_from_home" to "true")), signing = true).apply { place = far }
        showOwn(script, me.copy(sites = listOf(ownSite.copy(ownFaceRequired = true, workFromHomeToday = true))))
        shown("Work from home today (approved).")
        absent("outside")
        tap("Take a selfie and check in, with your fingerprint")
        shown("Checked in at 08:57. Work from home. Waiting for approval.")
        val payload = script.sent.single().payload
        assertEquals(listOf("cue-1", "blink", "passed"), listOf(payload.get("cue_id"), payload.get("cue"), payload.get("cue_result")))
        assertEquals("AQID", payload.get("signature"))
        assertEquals(far.latitude, payload.getDouble("latitude"), 0.0)
        assertEquals(far.latitude, signedJson(payload).getDouble("latitude"), 0.0)
        assertEquals("EMP-ME", script.faceOf)
        assertEquals(1, script.cuesAsked)
        assertEquals(1, script.keySigned.size)
    }

    /** O28 (S2): a place older than `location_max_age_minutes` is read again before a check-in; nothing is sent. */
    @Test
    fun o28_aPlaceTooOld_isReadAgainAndNothingIsSent() {
        val script = Script(checkedIn).apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now.minusMinutes(6)) }
        showOwn(script)
        tap("Check in")
        shown("The place is too old. Read the place again.")
        assertEquals(0, script.sent.size)
        // Read again (a fresh place): sent.
        script.place = inside
        tap("Read the place again")
        tap("Check in")
        shown("Checked in at 08:57.")
        assertEquals(1, script.sent.size)
    }

    /** O28 (second review): the place age at a check-out too. */
    @Test
    fun o28_aCheckOutWithAPlaceTooOld_isReadAgainFirst() {
        val script = Script().apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now.minusMinutes(6)) }
        showOwn(script, ownFacts.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now))))
        tap("Check out")
        shown("The place is too old. Read the place again.")
        assertEquals(0, script.sent.size)
    }

    /** O28: a longer `location_max_age_minutes` (10) takes a 6-minute-old place. */
    @Test
    fun o28_aLongerSettingTakesAnOlderPlace() {
        val script = Script(checkedIn).apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now.minusMinutes(6)) }
        showOwn(script, settings = AppSettings.DEFAULTS.with(AppSettings.LOCATION_MAX_AGE_MINUTES, 10)!!)
        tap("Check in")
        shown("Checked in at 08:57.")
        assertEquals(1, script.sent.size)
    }

    /** O28 (S2): the age is checked again after the selfie, just before the send. */
    @Test
    fun o28_aPlaceThatAgedDuringTheSelfie_isReadAgain() {
        var clock = now
        val script = Script(checkedIn).apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now.minusMinutes(4)) }
        val facts = OwnFacts("EMP-ME", listOf(ownSite.copy(selfPhotoRequired = true)), emptyList(), online = true)
        ownFacts = facts
        settingsNow = AppSettings.DEFAULTS
        val actions = AttendanceActions(
            script.actions.sign, script.actions.save, script.actions.place,
            object : PhotoTaker {
                // The selfie takes two minutes: the place is then six minutes old.
                override fun take(selfie: Boolean, done: (photo: String?) -> Unit) { clock = now.plusMinutes(2); done("data:image/jpeg;base64,AAAA") }
                override fun face(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, run: CaptureRun?, done: (FaceShot?) -> Unit) = take(selfie) { done(it?.let { p -> FaceShot(p, null) }) }
            },
            script.actions.refresh, script.actions.phoneSettings, identify = null, now = { clock },
        )
        compose.setContent { ErpTheme(Palettes.LIGHT) { AttendanceScreen(facts, actions, onLeave = {}, draft = AttendanceDraft(), settings = AppSettings.DEFAULTS) } }
        tap("Take a selfie and check in")
        shown("The place is too old. Read the place again.")
        assertEquals(0, script.sent.size)
    }

    /** b78: the page going while its own fingerprint question is open closes that question; one not asked closes nothing. */
    @Test
    fun thePageGoingClosesItsOpenFingerprintQuestion() {
        var closes = 0
        FingerprintQuestion.close = { closes++ }
        try {
            val script = Script(checkedIn).apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now) }
            val facts = OwnFacts("EMP-ME", listOf(ownSite), emptyList(), online = true)
            val signed = AppSettings.DEFAULTS.with(AppSettings.OWN_REQUEST_FINGERPRINT, true)!!
            var asked = 0
            val actions = AttendanceActions(
                { _, _ -> asked++ }, // the question stays open
                script.actions.save, script.actions.place, script.actions.photo, script.actions.refresh, script.actions.phoneSettings, identify = null, now = { now },
            )
            var open by mutableStateOf(true)
            compose.setContent { ErpTheme(Palettes.LIGHT) { if (open) AttendanceScreen(facts, actions, onLeave = {}, draft = AttendanceDraft(), settings = signed) } }
            tap("Check in, with your fingerprint")
            compose.waitForIdle()
            assertEquals(1, asked)
            open = false
            compose.waitForIdle()
            assertEquals(1, closes)
            assertEquals(0, script.sent.size)
            // Not asking: going away closes nothing.
            open = true
            compose.waitForIdle()
            open = false
            compose.waitForIdle()
            assertEquals(1, closes)
        } finally {
            FingerprintQuestion.close = {}
        }
    }

    /** b78: two quick taps while the fingerprint question is open ask once, so the page still knows its question is open. */
    @Test
    fun aSecondTapWhileTheFingerprintIsAskedAsksNothing() {
        var closes = 0
        FingerprintQuestion.close = { closes++ }
        try {
            val script = Script(checkedIn).apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now) }
            val facts = OwnFacts("EMP-ME", listOf(ownSite), emptyList(), online = true)
            val signed = AppSettings.DEFAULTS.with(AppSettings.OWN_REQUEST_FINGERPRINT, true)!!
            var asked = 0
            // The app refuses a second question while one is open, at once, as MainActivity.sign does.
            val actions = AttendanceActions(
                { _, done -> asked++; if (asked > 1) done(false, "Another fingerprint question is open. Try again.") },
                script.actions.save, script.actions.place, script.actions.photo, script.actions.refresh, script.actions.phoneSettings, identify = null, now = { now },
            )
            var open by mutableStateOf(true)
            compose.setContent { ErpTheme(Palettes.LIGHT) { if (open) AttendanceScreen(facts, actions, onLeave = {}, draft = AttendanceDraft(), settings = signed) } }
            val button = reach(compose.onNode(hasText("Check in, with your fingerprint") and hasClickAction()))
            val press = button.fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
            compose.runOnUiThread { repeat(2) { press() } }
            compose.waitForIdle()
            assertEquals("one question", 1, asked)
            open = false
            compose.waitForIdle()
            assertEquals("the first question is still known as open", 1, closes)
            assertEquals(0, script.sent.size)
        } finally {
            FingerprintQuestion.close = {}
        }
    }

    /** O28: with `own_request_fingerprint`, the age is checked again after the fingerprint question too. */
    @Test
    fun o28_aPlaceThatAgedDuringTheFingerprintQuestion_isReadAgain() {
        var clock = now
        val script = Script(checkedIn).apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now.minusMinutes(4)) }
        val facts = OwnFacts("EMP-ME", listOf(ownSite), emptyList(), online = true)
        val signed = AppSettings.DEFAULTS.with(AppSettings.OWN_REQUEST_FINGERPRINT, true)!!
        val actions = AttendanceActions(
            // The person takes two minutes over the fingerprint: the place is then six minutes old.
            { _, done -> clock = now.plusMinutes(2); done(true, null) },
            script.actions.save, script.actions.place, script.actions.photo, script.actions.refresh, script.actions.phoneSettings, identify = null, now = { clock },
        )
        compose.setContent { ErpTheme(Palettes.LIGHT) { AttendanceScreen(facts, actions, onLeave = {}, draft = AttendanceDraft(), settings = signed) } }
        tap("Check in, with your fingerprint")
        shown("The place is too old. Read the place again.")
        assertEquals(0, script.sent.size)
    }

    /** O28: a team mark with a place too old is read again first. */
    @Test
    fun o28_aTeamMarkWithAPlaceTooOld_isReadAgainFirst() {
        val script = Script().apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now.minusMinutes(6)) }
        showTeam(script, team(worker("EMP-1", "Worker One")))
        tap("Worker One")
        tap("Absent")
        type("Sick")
        tap("Save as a draft")
        shown("The place is too old. Read the place again.")
        assertEquals(0, script.sent.size)
    }

    /** S2 (`photo_max_side_px`): the photo sent has its long side at most the setting. */
    @Test
    fun thePhotoSentFollowsPhotoMaxSidePx() {
        val before = SettingsInUse.now
        try {
            SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.PHOTO_MAX_SIDE_PX, 640)!!
            val url = dataUrl(android.graphics.Bitmap.createBitmap(2000, 1500, android.graphics.Bitmap.Config.ARGB_8888))
            val bytes = android.util.Base64.decode(url.substringAfter("base64,"), android.util.Base64.DEFAULT)
            val sent = android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
            assertEquals(640 to 480, sent.width to sent.height)
            SettingsInUse.now = AppSettings.DEFAULTS
            val small = dataUrl(android.graphics.Bitmap.createBitmap(800, 600, android.graphics.Bitmap.Config.ARGB_8888))
            val kept = android.util.Base64.decode(small.substringAfter("base64,"), android.util.Base64.DEFAULT).let { android.graphics.BitmapFactory.decodeByteArray(it, 0, it.size) }
            assertEquals("never made larger", 800 to 600, kept.width to kept.height)
        } finally {
            SettingsInUse.now = before
        }
    }

    /** O24: a check-out without a location at a site that is not a Poor GPS site: nothing offered, the location asked for. */
    @Test
    fun o24_aCheckOutWithoutALocationAtANormalSite_offersNothing() {
        val script = Script().apply { place = PlaceRead.Missing(NoPlace.LOCATION_OFF) }
        showOwn(script, ownFacts.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now))))
        shown("Turn on location to check out.")
        absent("without a location")
        assertEquals(0, buttons("Check out"))
        assertEquals(0, script.sent.size)
    }

    /** O27: sent without a location, refused `location_needed` (the Poor GPS flag was out of date): never offered again. */
    @Test
    fun o27_aRefusedNoLocationCheckIn_saysTurnItOnAndReadsTheSiteAgain() {
        val script = Script(Reply.Answer(417, "Turn on location to check in", mapOf("code" to "location_needed"))).apply { place = PlaceRead.Missing(NoPlace.NO_FIX); verdict = null }
        showOwn(script, OwnFacts("EMP-ME", listOf(poorGps), emptyList(), online = true))
        tap("Take a selfie and check in without a location")
        shown("Turn on location to check in.")
        absent("Go on without a location")
        assertEquals("the site data is read again", 1, script.refreshed)
        assertEquals(true, script.sent.single().payload.get("no_location"))
    }

    /**
     * O24 (b101, the Samsung indoors): location on and allowed, no fix yet, at a normal site: the no-fix words and the app
     * keeps looking; never "Turn on location", no phone settings, nothing offered.
     */
    @Test
    fun o24_locationOnButNoFixYet_saysGoOutsideNotTurnOnLocation() {
        val script = Script(checkedIn).apply { place = PlaceRead.Missing(NoPlace.NO_FIX) }
        showOwn(script)
        shown("No location yet. Go outside or near a window, then try again.")
        absent("Turn on location")
        absent("Phone settings for location")
        absent("without a location")
        assertEquals(0, buttons("Check in"))
        assertEquals(0, script.sent.size)
    }

    /** O24 (ead47fb): at a site that is not a Poor GPS site nothing is offered without a location, in or out. */
    @Test
    fun o24_noLocationOutsideAPoorGpsSite_offersNothingAndSaysTurnItOn() {
        val script = Script(checkedIn).apply { place = PlaceRead.Missing(NoPlace.LOCATION_OFF) }
        showOwn(script)
        shown("Turn on location to check in.")
        absent("without a location")
        tap("Phone settings for location")
        assertEquals(1, script.settingsOpened)
        assertEquals(0, script.sent.size)
        // The server's `location_needed` says the same, with the phone's settings.
        script.place = inside
        script.answers.addFirst(Reply.Answer(417, "Turn on location to check in", mapOf("code" to "location_needed")))
        tap("Read the place again")
        tap("Check in")
        shown("Turn on location to check in.")
        absent("Go on without a location")
    }

    @Test
    fun o4_aMadeUpLocation_isSentWithItsMarkAndRefusedByTheServer() {
        previewOwn()
        tap("Office")
        place("inside")
        place("outside")
        place("no location")
        shown("Your phone says this location is made up. It is sent with that mark, and the company system refuses it.")
        tap("Check in")
        shown("Your phone says the location is made up. Switch off any app that changes the location")
        absent("Checked in")
    }

    @Test
    fun o4_aMadeUpLocation_carriesItsMarkInWhatIsSent() {
        val script = Script(Reply.Answer(417, "This phone reports a made-up location.", mapOf("code" to "mock_location"))).apply { place = inside.copy(mock = true) }
        showOwn(script)
        tap("Check in")
        assertEquals(true, script.sent.single().payload.get("mock_location"))
        tap("Phone settings")
        assertEquals(1, script.settingsOpened)
    }

    @Test
    fun o5_theSelfie_isTakenOnlyWhereTheSiteWantsOneAndGivingItUpSendsNothing() {
        val script = Script(checkedIn, checkedIn)
        showOwn(script)
        tap("Check in")
        assertEquals("no selfie where the site wants none", 0, script.photos)
        assertFalse(script.sent.single().payload.has("photo"))
        tap("Back to my attendance")

        ownFacts = ownFacts.copy(sites = listOf(ownSite.copy(selfPhotoRequired = true)))
        compose.waitForIdle()
        shown("This site asks for a selfie with the check-in.")
        script.photo = null
        tap("Take a selfie and check in")
        shown("No selfie was taken. Nothing was sent.")
        assertEquals(1, script.sent.size)
        script.photo = "data:image/jpeg;base64,BBBB"
        tap("Take a selfie and check in")
        shown("Checked in at 08:57.")
        assertEquals("data:image/jpeg;base64,BBBB", script.sent[1].payload.get("photo"))
    }

    @Test
    fun o6_alreadyCheckedIn_theButtonIsCheckOutAndTheServersRefusalLeadsToARefresh() {
        val script = Script(Reply.Answer(417, "You have already checked in for this shift.", mapOf("code" to "already_checked_in")))
        showOwn(script)
        tap("Check in")
        shown("You are already checked in for this shift.")
        tap("Refresh")
        assertEquals(1, script.refreshed)
        // The fresh facts have the entry: the one button is now "Check out".
        ownFacts = ownFacts.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Submitted", now)))
        compose.waitForIdle()
        cannotBeTapped("heck in")
        shown("Checked in at 09:00. Waiting for approval.")
        canBeTapped("Check out")
        assertEquals("self_check_in", script.sent.single().method)
    }

    @Test
    fun o7_checkOutWithoutACheckIn_isNotOfferedAndTheServersRefusalLeadsToARefresh() {
        val script = Script(Reply.Answer(417, "There is no open check-in to close.", mapOf("code" to "no_open_check_in")))
        showOwn(script)
        cannotBeTapped("heck out")
        ownFacts = ownFacts.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)))
        compose.waitForIdle()
        tap("Check out")
        shown("There is no open check-in to close.")
        absent("Checked out")
        assertEquals(listOf("self_check_out", "FAE-1"), listOf(script.sent.single().method, script.sent.single().payload.get("name")))
        tap("Refresh")
        assertEquals(1, script.refreshed)
    }

    @Test
    fun o23_aPmsCheckOutAwayFromTheSite_saysItWaitsForHr() {
        // Q5 (#218 c27242c1): accepted outside the fence, marked for HR's confirmation.
        val script = Script(Reply.Answer(200, fields = mapOf(
            "name" to "FAE-1", "check_out_time" to "2026-12-01 18:05:00", "checkout_method" to "Self check-out, outside the fence",
            "outside_fence" to "true", "hr_confirmation_required" to "true",
        )))
        showOwn(script, ownFacts.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now))))
        tap("Check out")
        shown("Checked out at 18:05. Waiting for HR to confirm (you were outside the site).")
    }

    @Test
    fun o8_aShiftOverMidnight_keepsTheDateTheServerGives() {
        previewOwn(at = LocalDateTime.of(2026, 12, 1, 1, 0))
        shown("Night shift, 20:00 to 08:00")
        shown("Counts for 30-Nov-26.")
        // The day shift of 30 November was worked and closed; it is not the night's entry.
        shown("Not checked in yet.")
        tap("Take a selfie and check in")
        shown("Checked in at 01:00.")
        tap("Back to my attendance")
        shown("Checked in at 01:00. Waiting for approval.")
        cannotBeTapped("heck in")
        tap("Check out")
        shown("Checked out at 01:00.")
    }

    @Test
    fun o9_everyRefusalCode_showsItsSentenceAndAWayOnAndNothingAsRecorded() {
        val server = "The server's own sentence."
        // `in_progress` is no refusal: the request waits for "Try again" as it was sent (o10_inProgress).
        val codes = Attendance.CODES - "in_progress"
        val script = Script(*codes.map { Reply.Answer(417, server, mapOf("code" to it)) }.toTypedArray())
        showOwn(script)
        for (code in codes) {
            reach(compose.onNode(hasText("heck in", substring = true) and hasClickAction())).performClick()
            val refusal = Attendance.refusal(code, server, "Site A")
            shown(refusal.sentence)
            absent("Checked in")
            when (refusal.after) {
                After.REFRESH -> tap("Refresh")
                After.WITHOUT_LOCATION -> {
                    tap("Go on without a location")
                    shown("No location: you chose to go on without one.")
                    absent("Phone settings for location")
                    tap("Read the place again")
                }
                After.PHONE_SETTINGS -> tap("Phone settings")
                // On the page already: reading the place again, the selfie on the main button, the way back.
                After.READ_PLACE -> tap("Read the place again")
                After.SELFIE -> shown("This site asks for a selfie with the check-in.")
                After.REASON, After.BACK -> reach(compose.onNodeWithContentDescription("Back")).assertIsDisplayed()
            }
        }
        assertEquals(codes.size, script.sent.size)
        // A refused request keeps its ID, except after `request_id_mismatch` or `request_id_used` (P157): a new one.
        for (i in 1 until codes.size) {
            assertEquals(codes[i - 1], !com.example.erp.core.Requests.newIdNeeded(codes[i - 1]), script.sent[i].id == script.sent[i - 1].id)
        }
    }

    /** P157: "still being carried out" (409) keeps the request exactly as sent: a payload made anew would be another request. */
    @Test
    fun o10_inProgress_isTriedAgainWithTheSameIdAndTheSamePayload() {
        val script = Script(Reply.Answer(409, "This request is still being carried out.", mapOf("code" to "in_progress")), checkedIn)
        showOwn(script)
        tap("Check in")
        heading("No answer yet")
        shown(com.example.erp.core.Requests.sentence("in_progress")!!)
        tap("Try again")
        shown("Checked in at 08:57.")
        assertEquals("the same request", script.sent[0].id, script.sent[1].id)
        assertEquals("exactly the same payload", script.sent[0].args, script.sent[1].args)
    }

    @Test
    fun aCheckInRefusedAsNotSafeSaysSoAndIsNeverAnAnswerThatMayHaveArrived() {
        val script = Script(Reply.Unsafe("SSLHandshakeException"), checkedIn)
        val draft = AttendanceDraft()
        showOwn(script, draft = draft)
        tap("Check in")
        shown(com.example.erp.core.UNSAFE)
        absent("No answer yet")
        absent("may already have arrived")
        assertNull("nothing left the phone: no unanswered request", draft.unanswered)
        tap("Check in")
        shown("Checked in at 08:57.")
        assertEquals("the same request", script.sent[0].id, script.sent[1].id)
    }

    @Test
    fun o10_afterALostAnswer_theRequestIsLockedAndTriedAgainUnderTheSameIdOrDiscarded() {
        val lost = Reply.NoConnection("test", sent = true) // the request went out; its answer was lost
        val script = Script(lost, checkedIn, lost, checkedIn)
        val draft = AttendanceDraft()
        showOwn(script, draft = draft)
        tap("Check in")
        heading("No answer yet")
        shown("Check in at Site A, Day shift, 08:00 to 20:00")
        shown("no answer came, so it may already have arrived")
        for (gone in listOf("Read the place again", "MY DAYS", "Not checked in yet.")) absent(gone)
        cannotBeTapped("heck in")
        checkLayout("unanswered check-in")
        // Leaving and coming back keeps it locked: the draft lives outside the screen.
        back()
        compose.waitForIdle()
        onScreen = true
        compose.waitForIdle()
        heading("No answer yet")
        tap("Try again")
        shown("Checked in at 08:57.")
        assertEquals("the same request", script.sent[0].id, script.sent[1].id)
        assertEquals("exactly the same payload", script.sent[0].args, script.sent[1].args)

        tap("Back to my attendance")
        tap("Check in")
        tap("Discard")
        shown("Discarded on this phone. The first request may already be recorded: check My days before you try again.")
        tap("Back to my attendance")
        tap("Check in")
        shown("Checked in at 08:57.")
        val ids = script.sent.map { it.id }
        assertTrue("after the server accepted, the next request is a new one", ids[2] != ids[0])
        assertTrue("after Discard the request is a new one", ids[3] != ids[2])
    }

    @Test
    fun o11_withoutAConnection_nothingIsOfferedAndItIsSaidPlainly() {
        val script = Script()
        showOwn(script, OwnFacts("EMP-ME", listOf(ownSite), listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Submitted", now)), online = false))
        shown("No connection: this cannot be recorded now. Nothing is kept on this phone to send later.")
        cannotBeTapped("heck out")
        cannotBeTapped("heck in")
        assertEquals(0, script.sent.size)
    }

    @Test
    fun o14_theEntrysState_decidesWhatIsOffered() {
        val script = Script()
        fun entry(state: String, out: LocalDateTime? = null) = OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, state, now, out, reviewRemarks = "Photo unclear", revision = 3)
        showOwn(script, ownFacts.copy(days = listOf(entry("Rejected"))))
        // No reason is shown on a rejection (P155), even when an older entry carries one.
        shown("Your check-in was rejected. A rejection is final: the day is not counted. The project manager reviews it.")
        absent("Photo unclear")
        for (button in listOf("heck in", "heck out", "Correct")) cannotBeTapped(button)
        ownFacts = ownFacts.copy(days = listOf(entry("Archived")))
        compose.waitForIdle()
        shown("The answer has a state this app does not know.")
        for (button in listOf("heck in", "heck out", "Correct")) cannotBeTapped(button)
        ownFacts = ownFacts.copy(days = listOf(entry("Approved", now.plusHours(9))))
        compose.waitForIdle()
        shown("Checked in at 09:00, checked out at 18:00. Approved.")
        for (button in listOf("heck in", "heck out", "Correct")) cannotBeTapped(button)
        // An older returned entry reads as rejected and offers nothing (P155).
        ownFacts = ownFacts.copy(days = listOf(entry("Returned")))
        compose.waitForIdle()
        shown("Your check-in was rejected. A rejection is final: the day is not counted. The project manager reviews it.")
        for (button in listOf("heck in", "heck out", "Correct")) cannotBeTapped(button)
        absent("Photo unclear")
        assertTrue("nothing was sent", script.sent.isEmpty())
    }

    /** O43 (S3, AT-1): the automatic check-out under the day, only when the server sends it. */
    @Test
    fun o43_theAutomaticCheckOutIsShownOnlyWhenTheServerSendsIt() {
        val day = OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Submitted", now)
        showOwn(Script(), ownFacts.copy(days = listOf(day)))
        absent("by itself")
        ownFacts = ownFacts.copy(days = listOf(day.copy(autoCheckOutAt = now.plusHours(12))))
        compose.waitForIdle()
        shown("Checks out by itself at 21:00.")
        ownFacts = ownFacts.copy(days = listOf(day.copy(autoCheckOutAt = now.plusHours(12), checkOutTime = now.plusHours(12), checkoutMethod = "Automatic (12 hours)")))
        compose.waitForIdle()
        shown("Checked out by itself at 21:00.")
        ownFacts = ownFacts.copy(days = listOf(day.copy(autoCheckOutAt = now.plusHours(12), checkOutTime = now.plusHours(9))))
        compose.waitForIdle()
        absent("by itself")
    }

    /** P24: a day HR cancelled, in My days: not counted, now a Half Day, or (an older server) only that HR changed it. */
    @Test
    fun cd11_aCancelledDayOfMyOwnSaysWhatItIsNow() {
        val day = OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today.minusDays(2), "Cancelled", now.minusDays(2), autoCheckOutAt = now.minusDays(2).plusHours(11))
        showOwn(Script(), ownFacts.copy(days = listOf(day.copy(halfDay = false))))
        shown("HR cancelled this approved day. It is not counted. If this is wrong, tell HR.")
        absent("by itself")
        ownFacts = ownFacts.copy(days = listOf(day.copy(halfDay = true)))
        compose.waitForIdle()
        shown("HR changed this day to a Half Day. If this is wrong, tell HR.")
        absent("not counted")
        ownFacts = ownFacts.copy(days = listOf(day))
        compose.waitForIdle()
        shown("HR changed this approved day. If this is wrong, tell HR.")
        absent("Half Day")
        absent("not counted")
    }

    /** P24: the same on My team, on the worker's row and on the entry. */
    @Test
    fun cd11_aCancelledDayOfMyTeamSaysWhatItIsNow() {
        val script = Script()
        val page = EntryPage("FAE-1", "Worker One", "SITE-A", "SHIFT-DAY", today, "Present", "Cancelled")
        script.pages["FAE-1"] = page.copy(halfDay = true)
        script.pages["FAE-2"] = page.copy(name = "FAE-2", employeeName = "Worker Two", halfDay = false)
        script.pages["FAE-3"] = page.copy(name = "FAE-3", employeeName = "Worker Three")
        showTeam(script, team(
            worker("EMP-1", "Worker One", "Cancelled", "FAE-1").copy(halfDay = true), worker("EMP-2", "Worker Two", "Cancelled", "FAE-2").copy(halfDay = false), worker("EMP-3", "Worker Three", "Cancelled", "FAE-3"),
        ))
        for ((name, words) in listOf(
            "Worker One" to "HR changed this day to a Half Day. You have nothing to do.",
            "Worker Two" to "HR cancelled this approved day. It is not counted. You have nothing to do.",
            "Worker Three" to "HR changed this approved day. You have nothing to do.",
        )) {
            shown(words)
            tap(name)
            absent("My sent records")
            shown(words)
            compose.onNodeWithContentDescription("Back").performClick()
            compose.waitForIdle()
        }
        assertTrue("nothing was sent", script.sent.isEmpty())
    }

    @Test
    fun o15_aCheckInNotYetApproved_isWordedAsTheSettingSays() {
        showOwn(Script(), ownFacts.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Submitted", now))))
        shown("Checked in at 09:00. Waiting for approval.")
        settingsNow = AppSettings.DEFAULTS.with(AppSettings.ATTENDANCE_UNAPPROVED, "present")!!
        compose.waitForIdle()
        shown("Checked in at 09:00. Present.")
        absent("Waiting for approval")
    }

    /** R4: "Show older days" shows the rest of the 100 days the server sent; past them, plain words and no web pointer. */
    @Test
    fun r4_showOlderDays_thenWordsWithoutAWebPointer() {
        val days = (0 until HrRead.ATTENDANCE_MOST).map { OwnEntry("FAE-$it", "SITE-A", "SHIFT-DAY", today.minusDays(it + 1L), "Approved", now.minusDays(it + 1L)) }
        showOwn(Script(), ownFacts.copy(days = days))
        val oldest = Format.date(today.minusDays(HrRead.ATTENDANCE_MOST.toLong()))
        absent(oldest)
        repeat(3) { tap("Show older days") }
        compose.waitForIdle()
        reach(compose.onNodeWithText(oldest)).assertIsDisplayed()
        assertEquals(0, compose.onAllNodesWithText("Show older days").fetchSemanticsNodes().size)
        shown(OLDER_NOT_SENT_DAYS)
        absent("web")
    }

    @Test
    fun o16_noDayIsCorrected_aRejectedOneIsFinal() {
        previewOwn()
        // 27 November was rejected: final, with no way to correct it (P155).
        cannotBeTapped("27-Nov-26")
        cannotBeTapped("Correct")
    }

    @Test
    fun o16_anOlderReturnedDay_readsAsRejectedWithNoReasonAndNoCorrection() {
        val script = Script()
        showOwn(script, ownFacts.copy(days = listOf(OwnEntry("FAE-5", "SITE-A", "SHIFT-DAY", today.minusDays(2), "Returned", now.minusDays(2), revision = 4, reviewRemarks = "Too dark"))))
        shown("Rejected")
        absent("Returned")
        absent("Too dark")
        cannotBeTapped("Correct")
        assertTrue("nothing was sent", script.sent.isEmpty())
    }

    @Test
    fun o17_theResult_isTheServersAnswer_approvedAtOnceAtASiteWithoutApproval() {
        previewOwn()
        tap("Office")
        tap("Check in")
        shown("Checked in at 09:00. Approved.")
        tap("Back to my attendance")
        // One word per state (walk R10): the same as My sent records.
        shown("Checked in at 09:00. Approved.")
    }

    @Test
    fun o18_onesOwnCheckIn_isSignedOnlyWhereTheSettingAsksForIt() {
        previewOwn()
        tap("Office")
        absent("with your fingerprint")
        tap("Check in")
        shown("Checked in at 09:00.")
        assertEquals("no fingerprint for one's own check-in by default (B33)", emptyList<String>(), signed)
        tap("Back to my attendance")

        settingsNow = fingerprintOn
        compose.waitForIdle()
        // A missed fingerprint sends nothing.
        fingerprintMatches = false
        tap("Check out, with your fingerprint")
        shown("Not recognised. 4 tries left.")
        absent("Checked out")
        fingerprintMatches = true
        tap("Check out, with your fingerprint")
        shown("Checked out at 09:00.")
        assertEquals(List(2) { "Check out at Office" }, signed)
    }

    @Test
    fun o19_nowhereToCheckIn_saysWhyAndOffersNothing() {
        val script = Script()
        showOwn(script, OwnFacts(null, emptyList(), emptyList(), online = true))
        shown("Your sign-in is not linked to an employee record. Ask HR.")
        cannotBeTapped("heck in")
        ownFacts = OwnFacts("EMP-ME", emptyList(), emptyList(), online = true)
        compose.waitForIdle()
        shown("Your sign-in has no site to check in at. If your supervisor records your attendance, nothing is needed here.")
        // The sites could not be loaded: said, with a way on.
        ownFacts = OwnFacts("EMP-ME", null, emptyList(), online = true)
        compose.waitForIdle()
        shown("Your check-in sites could not be loaded.")
        tap("Refresh")
        assertEquals(1, script.refreshed)
    }

    @Test
    fun o20_whenMyDaysCannotBeRead_nothingIsOfferedAndNothingIsClaimed() {
        val script = Script()
        showOwn(script, OwnFacts("EMP-ME", listOf(ownSite), null, online = true))
        shown("Your attendance could not be loaded, so nothing can be recorded from here just now.")
        absent("Not checked in yet.")
        cannotBeTapped("heck in")
        shown("Your days could not be loaded.")
        // Another site's entry of today is not this site's.
        ownFacts = OwnFacts("EMP-ME", listOf(ownSite), listOf(OwnEntry("FAE-9", "SITE-B", "SHIFT-DAY", today, "Submitted", now)), online = true)
        compose.waitForIdle()
        shown("Not checked in yet.")
    }

    @Test
    fun o21_notAllowedSignedOutAndAServerFailure_eachSayWhatHappened() {
        // b56 (opus B2): a refusal says so when the server named it; a codeless 403 waits instead (b56_aWaitingCheckIn...).
        val script = Script(Reply.Answer(403, "You cannot check in at this site.", mapOf("code" to "not_allowed")), Reply.Answer(401), Reply.Answer(500, "Traceback"))
        showOwn(script)
        tap("Check in")
        shown("You cannot check in at this site.")
        tap("Check in")
        shown("You are signed out. Sign in again; nothing was saved.")
        tap("Check in")
        // A failure on the way is no answer: the request may have arrived.
        heading("No answer yet")
        absent("Checked in at")
        assertEquals(1, script.sent.map { it.id }.toSet().size)
    }

    // ---- The face check (plan of 1 Dec; path table entry 449, rows M1 to M4 and K2 to K5): what the phone's face check
    // says decides whether the selfie or the worker's photo goes with the save. The check itself is `core` FacePicks.

    @Test
    fun m1_m4_aSelfieThePhoneDoesNotAcceptAsMe_isNotSent() {
        val script = Script(checkedIn)
        showOwn(script, ownFacts.copy(sites = listOf(ownSite.copy(selfPhotoRequired = true, ownFaceRequired = true))))
        script.verdict = FaceVerdict(false, "EMP-ME", "Not sent: the phone recognised someone else. The project manager and HR will check it.", toPm = true)
        tap("Take a selfie and check in")
        shown("Not sent: the phone recognised someone else.")
        shown("Nothing was sent.")
        assertEquals("the face asked for is my own", "EMP-ME", script.faceOf)
        assertEquals(0, script.sent.size)
        script.verdict = FaceVerdict(true, "EMP-ME", "Recognised. Sent with the photo.", toPm = false)
        tap("Take a selfie and check in")
        shown("Checked in at 08:57.")
        assertEquals("data:image/jpeg;base64,AAAA", script.sent.single().payload.get("photo"))
    }

    @Test
    fun o22_whereTheSiteAsksNoOwnFaceCheck_theSelfieIsAPhotoOnly() {
        val script = Script(checkedIn)
        showOwn(script, ownFacts.copy(sites = listOf(ownSite.copy(selfPhotoRequired = true))))
        tap("Take a selfie and check in")
        shown("Checked in at 08:57.")
        assertEquals("no face check", 0, script.faces)
        assertEquals(1, script.photos)
    }

    @Test
    fun k4_aWorkersPhotoThePhoneDoesNotAccept_isNotKeptForTheSave() {
        val script = Script(drafted)
        showTeam(script, team(one, site = faceSite), faces = faces())
        tap("Worker One")
        tap("Present")
        script.verdict = FaceVerdict(false, "EMP-1", "Not accepted: the photo does not resemble this worker. Sent to the project manager.", toPm = true)
        tap("Take the worker's photo")
        shown("Not accepted: the photo does not resemble this worker.")
        assertEquals("EMP-1", script.faceOf)
        shown("Take the worker's photo.")
        cannotBeTapped("Save as a draft")
        // I1: the server recognised the worker: the photo goes with the save, as a mark by face.
        script.verdict = FaceVerdict(true, "EMP-1", "Recognised. Accepted.", toPm = false, mark = com.example.erp.core.FaceMark(com.example.erp.core.FaceMark.MATCHED, attemptId = "attempt-000000000001"))
        tap("Take the worker's photo")
        shown("Photo taken. It goes with the save.")
        shown("Recognised. Accepted.")
        tap("Save as a draft")
        val sent = script.sent.single().payload
        assertEquals("data:image/jpeg;base64,AAAA", sent.get("photo"))
        assertEquals(listOf("matched", "attempt-000000000001"), listOf(sent.get("chosen_by"), sent.get("attempt_id")))
    }

    // ---- P155 (1 December): team marking by face, by role.

    @Test
    fun p155_aSupervisorWithTheFaceFiles_seesMarkByFace() {
        val script = Script()
        showTeam(script, team(one, site = faceSite), faces = faces())
        canBeTapped("Mark by face")
        canBeTapped("Worker One")
        // P159: a supervisor marks and no longer registers faces: no "Faces of the team" here.
        absent("Faces of the team")
    }

    /** b35 follow-up 3, item 2: a face mark that recorded nothing is said as a warning (the notice's mark), never as OK. */
    @Test
    fun p155_aFaceNotRecognisedIsAWarning() =
        faceMarksNothing(FaceVerdict(false, null, "Not recognised. Take it again.", toPm = false), "Not recognised. Take it again.", one)

    @Test
    fun p155_aFaceRecognisedButNotToMarkNowIsAWarning() =
        faceMarksNothing(FaceVerdict(true, "EMP-1", "Recognised. Accepted.", toPm = false), "cannot be marked here now", worker("EMP-1", "Worker One", "Draft", "FAE-1"), worker("EMP-2", "Worker Two"))

    @Test
    fun p155_aFaceNotOnTheTeamsListIsAWarning() =
        faceMarksNothing(FaceVerdict(true, "EMP-9", "Recognised. Accepted.", toPm = false), "not on this team's list for this shift. Nothing was marked.", one)

    /** [workers]: the team's list (one still to mark, so "Mark by face" is there). */
    private fun faceMarksNothing(verdict: FaceVerdict, says: String, vararg workers: TeamWorker) {
        val script = Script().apply { this.verdict = verdict }
        showTeam(script, team(*workers, site = faceSite), faces = faces())
        tap("Mark by face")
        saidAs(StatusKind.WARN, says)
        assertTrue("nothing was saved", script.sent.isEmpty())
    }

    /** The notice that says [text] carries [kind]'s mark beside it (status is icon + words, never colour alone). */
    private fun saidAs(kind: StatusKind, text: String) =
        compose.onNodeWithText(text, substring = true, useUnmergedTree = true).onParent().onChildren().filterToOne(hasText(kind.mark)).assertExists()

    /** P159: the site's HR Exec who also supervises registers there; the button opens the server's Faces screen (walk F1). */
    @Test
    fun p159_anHrExecWhoSupervises_opensTheServersFacesScreen() {
        showTeam(Script(), team(one, site = faceSite.copy(mayRegister = true)), faces = faces())
        tap("Faces of the team")
        assertEquals(1, facesOpened)
    }

    /** P159: another team's worker of one's department is marked as usual and flagged for the PM; a pending team request is said. */
    @Test
    fun p159_anotherTeamsWorker_isMarkedAndSaysItWaitsForThePm() {
        showTeam(Script(), team(one.copy(otherTeam = true), worker("EMP-2", "Worker Two").copy(teamRequestPending = true), site = faceSite), faces = faces())
        shown(com.example.erp.core.Attendance.OTHER_TEAM_ROW)
        shown("a team change waits for approval")
        canBeTapped("Worker One")
    }

    /** Coordinator A (T30): a project manager with drafts waiting is told why there is no "Send". */
    @Test
    fun t30_aProjectManagerWithDraftsWaiting_isToldWhyThereIsNoSend() {
        showTeam(Script(), team(worker("EMP-1", "Worker One", "Draft", "FAE-1", edit = true), site = faceSite).copy(marks = false), faces = faces())
        shown(PM_SENDS_NOTHING)
        absent("for approval")
    }

    /** Second review, 3: the worker's own supervisor asks for a re-registration on the worker's page, with a reason. */
    @Test
    fun aSupervisorAsksForAReRegistrationWithAReason() {
        val asked = mutableListOf<Pair<String, String>>()
        val faces = TeamFaces(face = { com.example.erp.core.WorkerFace.REGISTERED }, reregister = { employee, reason, done -> asked += employee to reason; done(com.example.erp.core.FaceRegistration.REREGISTRATION_ASKED) })
        // M1: only the worker's own supervisor as the team row names them, never for another team's worker.
        showTeam(Script(), team(one.copy(supervisor = "me@example.com"), worker("EMP-2", "Worker Two").copy(supervisor = "other@example.com"),
            worker("EMP-3", "Worker Three").copy(supervisor = "me@example.com", otherTeam = true), site = faceSite).copy(user = "me@example.com"), faces = faces)
        tap("Worker Two")
        heading("Worker Two")
        absent("Ask for re-registration")
        back()
        tap("Worker Three")
        heading("Worker Three")
        absent("Ask for re-registration")
        back()
        tap("Worker One")
        tap("Ask for re-registration")
        compose.onNode(hasText("Send the request") and hasClickAction()).assertIsNotEnabled()
        type("Failed again and again")
        tap("Send the request")
        assertEquals(listOf("EMP-1" to "Failed again and again"), asked)
        shown(com.example.erp.core.FaceRegistration.REREGISTRATION_ASKED)
    }

    /** Second review, 3: the workers' face states from `face_people`, read-only, and who left (removed[]). */
    @Test
    fun theTeamShowsTheFacesAsTheServerSaysThem() {
        val people = listOf(
            com.example.erp.core.FacePerson("EMP-1", "Worker One", com.example.erp.core.WorkerFace.REGISTERED, false, com.example.erp.core.FaceRegistration.REPLACED, today),
            com.example.erp.core.FacePerson("EMP-9", "Worker Nine", com.example.erp.core.WorkerFace.NOT_REGISTERED, false, com.example.erp.core.FaceRegistration.REMOVED, today, site = faceSite.name),
            // Another site's leaver is not listed here (S2).
            com.example.erp.core.FacePerson("EMP-8", "Worker Eight", com.example.erp.core.WorkerFace.NOT_REGISTERED, false, com.example.erp.core.FaceRegistration.REMOVED, today, site = "OTHER-SITE"),
        )
        showTeam(Script(), team(one, site = faceSite), faces = TeamFaces(face = { com.example.erp.core.WorkerFace.REGISTERED }, people = people))
        shown("face replaced on")
        shown("Worker Nine · face removed on")
        absent("Worker Eight")
    }

    /** Walk F12: a shown photo can be hidden again. */
    @Test
    fun aShownPhotoCanBeHidden() {
        val script = Script()
        script.pages["FAE-1"] = EntryPage("FAE-1", "Worker One", "SITE-A", "SHIFT-DAY", today, "Present", "Approved", hasPhoto = true)
        script.photoEntries += "FAE-1"
        showTeam(script, team(one, records = listOf(SentRecord("FAE-1", "EMP-1", "Worker One", "SITE-A", "SHIFT-DAY", today, "Approved"))))
        tap("My sent records")
        tap("Worker One")
        tap("Show the photo")
        reach(compose.onNodeWithContentDescription("The photo of this entry")).assertIsDisplayed()
        tap("Hide the photo")
        assertEquals(0, compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("The photo of this entry")).fetchSemanticsNodes().size)
        canBeTapped("Show the photo")
    }

    /** Walk F5: the Cockpit's "Rejected" card opens My team at "My sent records". */
    @Test
    fun myTeamCanOpenAtMySentRecords() {
        showTeam(Script(), team(one, records = listOf(SentRecord("FAE-1", "EMP-1", "Worker One", "SITE-A", "SHIFT-DAY", today, "Rejected"))), records = true)
        heading("My sent records")
        back()
        heading("My team")
    }

    @Test
    fun p155_withoutTheFaceFiles_noFaceButtonsAndNobodyIsMarked() {
        // Without the face files (or a role with face work): no face buttons, and nobody can be marked here.
        showTeam(Script(), team(one, site = faceSite), faces = null)
        absent("Mark by face")
        absent("Faces of the team")
        shown("Face marking needs the face files on this phone. Open More, then This phone, to download them.")
        // Absent stays as before (MD, 1 Dec): the worker opens, with Absent only.
        tap("Worker One")
        cannotBeTapped("Present")
        canBeTapped("Absent")
    }

    @Test
    fun p155_withoutTheServersFaceCheck_nobodyIsMarkedPresentAndItIsSaid() {
        val script = Script()
        val actions = AttendanceActions(script.actions.sign, script.actions.save, script.actions.place, script.actions.photo, script.actions.refresh, script.actions.phoneSettings, identify = null, now = script.actions.now)
        compose.setContent { ErpTheme(Palettes.LIGHT) { TeamScreen(team(one, site = faceSite), actions, script.entryPages, onLeave = {}, faces = faces()) } }
        shown("Face marking is not set up on this phone yet. Ask your admin.")
        absent("Mark by face")
        // Absent stays; Present is not offered.
        tap("Worker One")
        cannotBeTapped("Present")
        canBeTapped("Absent")
    }

    @Test
    fun p155_aSessionNeverCarriesOverToAnotherWorker() {
        val two = worker("EMP-2", "Worker Two")
        val script = Script()
        script.verdict = FaceVerdict(false, null, "Not recognised. Take it again.", toPm = false)
        // Each capture the face check would count: a failed check of the session.
        script.onCapture = { run -> run.session = run.session.failed("attempt-" + script.sessions.size) }
        showTeam(script, team(one, two, site = faceSite), faces = faces())
        tap("Worker One")
        tap("Present")
        tap("Take the worker's photo")
        tap("Take the worker's photo")
        back()
        tap("Worker Two")
        tap("Present")
        tap("Take the worker's photo")
        assertEquals(listOf("EMP-1", "EMP-1", "EMP-2"), script.sessions.map { it.person })
        assertEquals("Worker One's failed checks stay with Worker One", 1, script.sessions[1].failedAttempts.size)
        assertEquals("Worker Two starts with none", emptyList<String>(), script.sessions[2].failedAttempts)
    }

    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun p155_aLateFaceAnswer_neverLandsOnTheNextWorker_onATablet() {
        val two = worker("EMP-2", "Worker Two")
        val script = Script()
        showTeam(script, team(one, two, site = faceSite))
        tap("Worker One")
        tap("Present")
        script.holdFace = true
        tap("Take the worker's photo")
        // Beside the list: the next worker opened before Worker One's answer came.
        tap("Worker Two")
        tap("Present")
        script.lateFace!!.invoke()
        compose.waitForIdle()
        absent("Photo taken")
        shown("Take the worker's photo.")
    }

    /** b42: a team mark whose answer was lost is asked by its capture ID; arrived, it counts its hand mark once, sent once. */
    @Test
    fun aLostTeamMarkIsSettledByItsCaptureId_andItsHandMarkCountsOnce() {
        val script = Script(Reply.NoConnection("no signal"), asks = true)
        script.status = com.example.erp.core.RequestStatus(true, com.example.erp.core.RequestProgress.DONE, 90)
        showTeam(script, team(one, site = faceSite))
        tap("Worker One")
        tap("Present")
        script.verdict = FaceVerdict(true, "EMP-1", "Marked by hand: waiting for the project manager.", toPm = true,
            mark = com.example.erp.core.FaceMark(com.example.erp.core.FaceMark.BY_HAND, sessionAttempts = listOf("attempt-a")))
        tap("Take the worker's photo")
        tap("Save as a draft")
        compose.waitUntil(30_000) { compose.onAllNodesWithText(com.example.erp.core.Recovery.arrived("the team list"), substring = true).fetchSemanticsNodes().isNotEmpty() }
        val capture = org.json.JSONObject(script.sent.single().args["payload"]!!).getString("capture_id")
        assertEquals("asked by the capture ID, never the entry's request ID", listOf(capture), script.asked.toList())
        assertEquals(listOf("EMP-1"), handMarked)
        assertEquals("never sent twice", 1, script.sent.size)
    }

    /** Opus S3: a lost capture is asked by the `capture_id` its payload was sent with, even where the draft's differs. */
    @Test
    fun s3_aLostCaptureIsAskedByThePayloadsCaptureIdNotTheDraftsId() {
        val script = Script(Reply.NoConnection("no signal"), asks = true)
        script.status = com.example.erp.core.RequestStatus(false, com.example.erp.core.RequestProgress.NOT_RECEIVED, 90)
        val draft = AttendanceDraft()
        val key = "EMP-1|SITE-A"
        val drafts = draft.id("capture|$key")
        draft.noAnswer(Unsent(key, "req-0000000000000007", "Save", Attendance.SAVE_CAPTURE, mapOf("payload" to """{"capture_id": "cap-0000000000000009"}"""), "Worker One"))
        showTeam(script, team(one, site = faceSite), draft = draft)
        compose.waitUntil(30_000) { script.asked.isNotEmpty() }
        assertEquals(setOf("cap-0000000000000009"), script.asked.toSet())
        assertNotEquals(drafts, "cap-0000000000000009")
    }

    /**
     * b90 (cleanup 3.55; MD, 9 Dec: "automatic, no human retry"): with the outbox, a lost team mark is kept under its
     * capture ID and said so; no Try again, and the worker is not offered again while it waits (never a second ID).
     */
    @Test
    fun b90_aLostTeamMarkIsKeptInTheOutbox_noTryAgain_andTheWorkerIsNotMarkedTwice() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            val script = Script(Reply.NoConnection("no signal", sent = true), outbox = box)
            showTeam(script, team(one, site = faceSite))
            tap("Worker One")
            tap("Present")
            script.verdict = FaceVerdict(true, "EMP-1", "Marked by hand: waiting for the project manager.", toPm = true,
                mark = com.example.erp.core.FaceMark(com.example.erp.core.FaceMark.BY_HAND, sessionAttempts = listOf("attempt-a")))
            tap("Take the worker's photo")
            tap("Save as a draft")
            shown(LOST_KEPT)
            absent("Try again")
            absent("No answer yet")
            val capture = org.json.JSONObject(script.sent.single().args["payload"]!!).getString("capture_id")
            val item = box.waiting.single()
            assertEquals("kept under its capture ID", capture, item.id)
            assertEquals("exactly what was sent", script.sent.single().args, item.args)
            assertTrue(item.tried)
            shown(WAITING_TO_SEND)
            cannotBeTapped("Worker One")
            assertEquals("sent once from the screen", 1, script.sent.size)
            assertEquals("Opus 2: a kept hand mark is not counted yet", emptyList<String>(), handMarked)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** b90 (Opus 4, decided): an entry whose newer mark waits on this phone is not sent for approval, and says so. */
    @Test
    fun b90_sendForApprovalSkipsAnEntryWhoseNewerMarkWaitsOnThePhone() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            val key = markKey(teamSite.name, teamSite.shiftNow, today, "EMP-1")
            assertTrue(box.keep(com.example.erp.core.Pending("cap-0000000000000003", Attendance.SAVE_CAPTURE, mapOf("payload" to "{}"), "Worker One: present, Site A", key, key, "a@example.com", 0L, 600_000L, online = true)))
            val script = Script(drafted, outbox = box)
            showTeam(script, team(worker("EMP-1", "Worker One", "Draft", "FAE-1", edit = true), worker("EMP-2", "Worker Two", "Draft", "FAE-2", edit = true), site = faceSite))
            shown(WAITING_TO_SEND)
            tap("Send 2 for approval")
            shown(heldForSend("Worker One"))
            tap("Send with your fingerprint")
            shown(heldForSend("Worker One"))
            assertEquals("only Worker Two's entry", listOf("FAE-2"), script.sent.map { it.args["name"] })
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun p155_k15_aHandMarkSavedThroughTryAgain_countsOnce_andACorrectionNever() {
        val script = Script(Reply.NoConnection("no signal"), drafted)
        showTeam(script, team(one, site = faceSite))
        tap("Worker One")
        tap("Present")
        script.verdict = FaceVerdict(true, "EMP-1", "Marked by hand: waiting for the project manager.", toPm = true,
            mark = com.example.erp.core.FaceMark(com.example.erp.core.FaceMark.BY_HAND, sessionAttempts = listOf("attempt-a")))
        tap("Take the worker's photo")
        tap("Save as a draft")
        assertEquals("no answer: not counted yet", emptyList<String>(), handMarked)
        tap("Try again")
        assertEquals(listOf("EMP-1"), handMarked)
    }

    @Test
    fun p155_k15_aCorrectionOfAHandMarkedEntry_isNotCountedAgain() {
        val script = Script(drafted)
        showTeam(script, team(worker("EMP-1", "Worker One", "Draft", "FAE-1", edit = true), site = faceSite))
        tap("Worker One")
        tap("Present")
        script.verdict = FaceVerdict(true, "EMP-1", "Marked by hand: waiting for the project manager.", toPm = true,
            mark = com.example.erp.core.FaceMark(com.example.erp.core.FaceMark.BY_HAND, sessionAttempts = listOf("attempt-a")))
        tap("Take the worker's photo")
        tap("Save as a draft")
        assertEquals(1, script.sent.size)
        assertEquals(emptyList<String>(), handMarked)
    }

    @Test
    fun t30_theAdminWhoIsAlsoAPm_seesTheTeamAndMarksNobody() {
        // G1 (#218 c27242c1): My team stays for the admin (moving workers), with no marking and no face work.
        showTeam(Script(), team(one, site = faceSite).copy(marks = false), faces = faces())
        shown(com.example.erp.core.Attendance.PM_WORDS)
        absent("Mark by face")
        absent("Faces of the team")
        cannotBeTapped("Worker One")
    }

    @Test
    fun p155_aProjectManager_neverSeesFacesNorMarkByFace() {
        val pmSite = faceSite.copy(supervisor = false, approver = true)
        showTeam(Script(), team(one, site = pmSite), faces = faces())
        absent("Mark by face")
        absent("Faces of the team")
    }

    @Test
    fun p155_aWorkerNotRegisteredOrWaitingForThePm_isNeverMarked() {
        val two = worker("EMP-2", "Worker Two")
        showTeam(Script(), team(one, two, site = faceSite), faces = faces("EMP-1" to com.example.erp.core.WorkerFace.NOT_REGISTERED, "EMP-2" to com.example.erp.core.WorkerFace.WAITING_FOR_PM))
        shown("Face not registered yet: cannot be marked present. HR registers it.")
        shown("Not approved yet: waiting for the project manager.")
        // Nobody left to find by face.
        absent("Mark by face")
        // Opened for Absent only: never Present, never by hand.
        tap("Worker Two")
        cannotBeTapped("Present")
        canBeTapped("Absent")
        // Walk R6: only what is possible; no "mark the worker by face".
        shown("Only Absent can be chosen now.")
        absent("by face.")
    }

    @Test
    fun x8_pastTheSyncLimit_nobodyIsMarkedByFaceOrByHand() {
        showTeam(Script(), team(one, site = faceSite, online = false), faces = offlineFaces(fresh = false))
        shown("so nobody can be marked, by face or by hand. Go where there is signal and open the app.")
        cannotBeTapped("Worker One")
        absent("Mark by face")
    }

    /** X8: with signal the server decides; the phone's sync age stops nothing (`save_capture` has no such rule). */
    @Test
    fun p155_withSignal_theSyncAgeStopsNothing() {
        showTeam(Script(), team(one, site = faceSite), faces = offlineFaces(fresh = false))
        canBeTapped("Worker One")
        canBeTapped("Mark by face")
        absent("Go where there is signal and open the app")
    }

    @Test
    fun p155_withoutSignal_andNotWiredHere_nobodyIsMarked() {
        // Without signal and without marking on this phone (the face part has none): nobody is marked.
        showTeam(Script(), team(one, site = faceSite, online = false), faces = faces())
        cannotBeTapped("Worker One")
        absent("Mark by face")
    }

    @Test
    fun x1_withoutSignal_theRecognisedWorkerIsSavedOnThisPhone_nothingSent() {
        val script = Script()
        showTeam(script, team(one, worker("EMP-2", "Worker Two"), site = faceSite, online = false), faces = offlineFaces())
        canBeTapped("Mark by face")
        tap("Worker One")
        tap("Present")
        tap("Take the worker's photo")
        absent("Save as a draft")
        absent("Remarks")
        tap("Save on this phone")
        val m = kept.single()
        assertEquals(listOf("EMP-1", "SITE-A", "SHIFT-DAY"), listOf(m.worker.employee, m.site, m.shift))
        assertEquals("data:image/jpeg;base64,AAAA", m.photo)
        assertEquals(com.example.erp.core.FaceMark.MATCHED, m.mark.chosenBy)
        assertTrue("nothing is sent now", script.sent.isEmpty())
        // The next worker to mark opens.
        heading("Worker Two")
    }

    @Test
    fun x1_notKept_saysWhy_andStays() {
        showTeam(Script(), team(one, site = faceSite, online = false), faces = offlineFaces(keep = false to com.example.erp.core.TeamOffline.alreadyWords("Worker One")))
        tap("Worker One")
        tap("Present")
        tap("Take the worker's photo")
        tap("Save on this phone")
        shown("Worker One is already saved on this phone for this shift.")
        canBeTapped("Save on this phone")
    }

    @Test
    fun x10_aWorkerSavedOnThisPhone_isNotOfferedAgain_andTheRowsShowWithIconAndWords() {
        val rows = listOf(
            savedRow(com.example.erp.core.MarkState.WAITING, com.example.erp.core.TeamOffline.WAITING), savedRow(com.example.erp.core.MarkState.RECORDED, "Recorded for Worker Three.", "EMP-3"),
            // A mark that could not be read: no site known, shown on every site.
            savedRow(com.example.erp.core.MarkState.NOT_RECORDED, com.example.erp.core.TeamOffline.DAMAGED, "?").copy(captureId = "capture-damaged-000000001", site = com.example.erp.core.TeamOffline.ANY_SITE),
        )
        showTeam(Script(), team(one, worker("EMP-2", "Worker Two"), site = faceSite, online = false), faces = offlineFaces(rows = rows))
        cannotBeTapped("Worker One")
        canBeTapped("Worker Two")
        shown("Saved on this phone: 1 waiting to send, 0 checking.")
        shown("Worker One: Waiting to send")
        shown("Recorded for Worker Three.")
        shown(com.example.erp.core.TeamOffline.DAMAGED)
        reach(compose.onAllNodes(hasText("OK") and hasClickAction())[0]).performClick()
        assertEquals(listOf(rows[1].captureId), dismissed)
    }

    @Test
    fun x11_absentWithoutSignal_isNotOffered() {
        showTeam(Script(), team(one, site = faceSite, online = false), faces = offlineFaces())
        tap("Worker One")
        shown(com.example.erp.core.TeamOffline.ABSENT_NEEDS_SIGNAL)
        cannotBeTapped("Absent")
        canBeTapped("Present")
    }

    @Test
    fun x6_theFacesLocked_nobodyIsMarked_andTheLockSays() {
        showTeam(Script(), team(one, site = faceSite, online = false), faces = offlineFaces(closed = "The faces on this phone are locked."))
        shown("The faces on this phone are locked.")
        cannotBeTapped("Worker One")
    }

    @Test
    fun x30_aProjectManager_marksNobodyWithoutSignalEither() {
        showTeam(Script(), team(one, site = faceSite, online = false).copy(marks = false), faces = offlineFaces())
        cannotBeTapped("Worker One")
        absent("Mark by face")
    }

    @Test
    fun p155_everySiteIsFaceOnly_withoutTheFacePartAbsentOnly() {
        showTeam(Script(), team(one), faces = null)
        shown("Face marking needs the face files on this phone. Open More, then This phone, to download them.")
        tap("Worker One")
        cannotBeTapped("Present")
        canBeTapped("Absent")
    }

    @Test
    fun p155_aHandMark_carriesItsSessionAndWaitsForThePm() {
        val script = Script(drafted)
        showTeam(script, team(one, site = faceSite), faces = faces())
        tap("Worker One")
        tap("Present")
        script.verdict = FaceVerdict(true, "EMP-1", "Marked by hand: waiting for the project manager. The photo goes with it.", toPm = true,
            mark = com.example.erp.core.FaceMark(com.example.erp.core.FaceMark.BY_HAND, sessionAttempts = listOf("attempt-a", "attempt-b")))
        tap("Take the worker's photo")
        shown("Marked by hand: waiting for the project manager.")
        tap("Save as a draft")
        val sent = script.sent.single().payload
        assertEquals("by_hand", sent.get("chosen_by"))
        // K15: counted once, when saved.
        assertEquals(listOf("EMP-1"), handMarked)
        assertEquals("[\"attempt-a\",\"attempt-b\"]", sent.getJSONArray("session_attempts").toString())
        shown("Marked by hand: waiting for the project manager. Not sent yet.")
    }

    // ---- The team, row by row.

    private val one = worker("EMP-1", "Worker One")

    @Test
    fun t1_t5_aWorkerOfMyTeam_isMarkedPresentWithAPhotoAndThePlaceByHand() {
        val script = Script(drafted)
        showTeam(script, team(one))
        tap("Worker One")
        shown("Choose Present or Absent.")
        cannotBeTapped("Save as a draft")
        tap("Present")
        shown("Take the worker's photo.")
        cannotBeTapped("Save as a draft")
        tap("Take the worker's photo")
        tap("Save as a draft")
        assertEquals("a mark is a draft and is not signed", emptyList<String>(), signed)
        val sent = script.sent.single()
        val payload = sent.payload
        assertEquals("save_capture", sent.method)
        assertEquals(
            listOf<Any>("SITE-A", "SHIFT-DAY", "EMP-1", "Present", "Not applicable", "data:image/jpeg;base64,AAAA", 17.0, sent.id),
            listOf("site", "shift", "employee", "attendance_status", "work_mode", "photo", "latitude", "request_id").map { payload.get(it) },
        )
        assertTrue(payload.getString("capture_id") != sent.id)
        // By face at every site: the server's match, with its attempt ID.
        assertEquals(listOf("matched", "attempt-000000000001"), listOf(payload.get("chosen_by"), payload.get("attempt_id")))
        assertFalse(payload.has("name") || payload.has("revision") || payload.has("no_location") || payload.has("session_attempts"))
        shown("Saved for Worker One as a draft. Not sent yet.")
    }

    private fun others() = team(
        one, worker("EMP-2", "Worker Two", capture = false), worker("EMP-ME", "Myself"), worker("EMP-4", "Worker Four", "Submitted", entry = null),
        worker("EMP-5", "Worker Five", "Rejected", "FAE-5", edit = true), worker("EMP-6", "Worker Six", "Archived", "FAE-6", edit = true),
    )

    @Test
    fun t2_aWorkerNotOfMyTeam_cannotBeMarkedAndTheServersRefusalIsShown() {
        val script = Script(Reply.Answer(403, "This worker is no longer assigned to you. Refresh your team.", frappe = true))
        showTeam(script, others())
        shown("Not on your team: another supervisor marks this worker.")
        cannotBeTapped("Worker Two")
        // The server refuses also a worker the list still offered (moved away meanwhile).
        tap("Worker One")
        tap("Absent")
        type("Sick")
        tap("Save as a draft")
        shown("This worker is no longer assigned to you. Refresh your team.")
        absent("Saved for")
        tap("Refresh the team")
        assertEquals(1, script.refreshed)
        heading("My team")
    }

    @Test
    fun t3_myOwnRecord_isNeverMarkedHere() {
        showTeam(Script(), others())
        shown("This is you. Use your own check-in.")
        cannotBeTapped("Myself")
    }

    @Test
    fun t4_aWorkerRecordedByAnotherSupervisor_isShownAndNotOpened() {
        val script = Script(Reply.Answer(417, "Another supervisor has already recorded this worker for the shift.", frappe = true))
        showTeam(script, others())
        shown("Recorded by another supervisor.")
        cannotBeTapped("Worker Four")
        // Recorded by someone else between the list and the save: the server's sentence, nothing saved.
        tap("Worker One")
        tap("Absent")
        type("Sick")
        tap("Save as a draft")
        shown("Another supervisor has already recorded this worker for the shift.")
        absent("Saved for")
    }

    @Test
    fun t6_presentWithoutAPhoto_isNeverSent_alsoWhereTheSiteWantsNone() {
        val script = Script(drafted)
        showTeam(script, team(one, site = teamSite.copy(photoForPresent = false)))
        tap("Worker One")
        tap("Present")
        shown("A present worker is marked by face: the photo is the face check.")
        shown("Take the worker's photo.")
        cannotBeTapped("Save as a draft")
        assertEquals(0, script.sent.size)
    }

    @Test
    fun t7_absent_needsAReasonAndCarriesNoPhoto() {
        val script = Script(drafted)
        showTeam(script, team(one))
        tap("Worker One")
        tap("Absent")
        shown("Add the reason for the absence.")
        cannotBeTapped("Save as a draft")
        absent("Take the worker's photo")
        type("Sick")
        tap("Save as a draft")
        val payload = script.sent.single().payload
        assertEquals(listOf("Absent", "Sick", "Not applicable"), listOf(payload.get("attendance_status"), payload.get("remarks"), payload.get("work_mode")))
        assertFalse(payload.has("photo") || payload.has("asset"))
    }

    @Test
    fun t8_theWorkMode_isAskedOnlyForAWorkerWhoNeedsAMachine() {
        val script = Script(drafted, drafted)
        showTeam(script, team(worker("EMP-1", "Worker One", machine = true), worker("EMP-2", "Worker Two")))
        tap("Worker Two")
        tap("Present")
        absent("Operating a machine")
        tap("Do not save")
        tap("Worker One")
        tap("Present")
        tap("Take the worker's photo")
        shown("Choose Operating with a machine, or Standby.")
        tap("Operating a machine")
        shown("Choose the machine this worker operates.")
        tap("Excavator 1")
        tap("Save as a draft")
        assertEquals(listOf("Operating", "AST-1"), listOf(script.sent[0].payload.get("work_mode"), script.sent[0].payload.get("asset")))
    }

    @Test
    fun t9_counts_andATeamTooLargeToShowIsSaidPlainly() {
        showTeam(Script(), team(one, worker("EMP-2", "Worker Two", "Draft", "FAE-2", edit = true), worker("EMP-3", "Worker Three", "Submitted", "FAE-3"), total = 501))
        shown("Marked 2 of 501 for 30-Nov-26. Sent: 499.")
        // T34: an older server (no `next_offset`): the count only, nothing more to read, never "on the web desk".
        shown(shownOf(TeamSheet(List(3) { one }, 501, true, today, 0)))
        absent("web")
        assertEquals(0, buttons(SHOW_NEXT))
        shown("Send 1 for approval")
    }

    /** R6 (T33): "Show next 500" asks for the site's next page; the search says to look further while pages are left. */
    @Test
    fun t33_showNext500_readsTheNextPage() {
        val facts = team(one, total = 501)
        val paged = facts.copy(teams = facts.teams.mapValues { (_, sheet) -> sheet?.copy(nextOffset = 500) })
        val script = Script()
        showTeam(script, paged)
        tap(SHOW_NEXT)
        assertEquals(listOf(teamSite.name), script.more)
        type("Nobody of that name")
        shown(LOOK_FURTHER)
    }

    @Test
    fun t10_sendingTheSheet_isSignedOnceAndWhereItWentIsTheServersAnswer() {
        previewTeam(engineerCheck = true)
        tap("Worker B")
        tap("Present")
        tap("Take the worker's photo")
        tap("Save as a draft")
        tap("Do not save")
        tap("Send 1 for approval")
        // A missed fingerprint sends nothing.
        fingerprintMatches = false
        tap("Send with your fingerprint")
        shown("Not recognised. 4 tries left.")
        heading("Send for approval")
        fingerprintMatches = true
        tap("Send with your fingerprint")
        // This site has the engineer's check: the server says so, the app only repeats it.
        shown("Worker B: with the engineer, who checks it first.")
        assertEquals(List(2) { "Send 1 entry for approval: Site A, Day shift, 08:00 to 20:00" }, signed)
        tap("Back to the team")
        tap("Worker B")
        shown("With the engineer, who checks it first.")
    }

    /** P157 on Send: `in_progress` keeps the ID (the same request again); `request_id_mismatch` makes a new one. */
    @Test
    fun t11_stillRunningKeepsTheIdAndAMismatchGetsANewOne() {
        val sheet = team(worker("EMP-1", "Worker One", "Draft", "FAE-1", edit = true), worker("EMP-2", "Worker Two", "Draft", "FAE-2", edit = true))
        val sentOk = Reply.Answer(200, fields = mapOf("name" to "FAE-1", "state" to "Submitted"))
        val script = Script(
            Reply.Answer(409, "This request is still being carried out.", mapOf("code" to "in_progress")),
            Reply.Answer(417, "This request identifier was already used for a different request.", mapOf("code" to "request_id_mismatch")),
            sentOk, sentOk,
        )
        showTeam(script, sheet)
        tap("Send 2 for approval")
        tap("Send with your fingerprint")
        shown("Worker One: " + com.example.erp.core.Requests.sentence("in_progress")!!)
        shown("Worker Two: not sent. " + com.example.erp.core.Requests.sentence("request_id_mismatch")!!)
        tap("Back to the team")
        tap("Send 2 for approval")
        tap("Send with your fingerprint")
        assertEquals("still running: the same request", script.sent[0].id, script.sent[2].id)
        assertNotEquals("a mismatch: a new request", script.sent[1].id, script.sent[3].id)
        assertEquals(script.sent.map { it.id }, script.sent.map { it.args["request_id"] })
    }

    @Test
    fun t11_partSentPartRefused_eachSaysWhatHappenedAndARetryKeepsItsRequestIds() {
        val sheet = team(worker("EMP-1", "Worker One", "Draft", "FAE-1", edit = true), worker("EMP-2", "Worker Two", "Draft", "FAE-2", edit = true), worker("EMP-3", "Worker Three", "Draft", "FAE-3", edit = true))
        val sentOk = Reply.Answer(200, fields = mapOf("name" to "FAE-1", "state" to "Submitted"))
        val script = Script(sentOk, Reply.Answer(417, "A photograph is required.", frappe = true), Reply.NoConnection("test"), sentOk, sentOk, sentOk)
        showTeam(script, sheet)
        tap("Send 3 for approval")
        shown("3 entries: Site A, Day shift, 08:00 to 20:00")
        tap("Send with your fingerprint")
        shown("Worker One: waiting for approval.")
        shown("Worker Two: not sent. A photograph is required. It stays a draft.")
        shown("Worker Three: no answer came, so it may have been sent.")
        assertEquals(listOf("Send 3 entries for approval: Site A, Day shift, 08:00 to 20:00"), signed)
        assertEquals(listOf("FAE-1", "FAE-2", "FAE-3"), script.sent.map { it.args["name"] })
        assertEquals("each entry has its own request ID", 3, script.sent.map { it.id }.toSet().size)
        assertEquals(script.sent.map { it.id }, script.sent.map { it.args["request_id"] })
        // The list is as old as before (this test's facts do not change): sending again repeats the same requests.
        tap("Back to the team")
        tap("Send 3 for approval")
        tap("Send with your fingerprint")
        assertTrue("the accepted one would be new; the refused and the unanswered keep their IDs", script.sent[3].id != script.sent[0].id)
        assertEquals(script.sent[1].id, script.sent[4].id)
        assertEquals(script.sent[2].id, script.sent[5].id)
    }

    @Test
    fun t12_anOlderReturnedEntry_readsAsRejectedAndCannotBeCorrected() {
        val script = Script()
        script.pages["FAE-1"] = EntryPage("FAE-1", "Worker One", "SITE-A", "SHIFT-DAY", today, "Present", "Returned", reviewRemarks = "Photo unclear", hasPhoto = true)
        showTeam(script, team(worker("EMP-1", "Worker One", "Returned", "FAE-1", edit = true), records = listOf(SentRecord("FAE-1", "EMP-1", "Worker One", "SITE-A", "SHIFT-DAY", today, "Returned", "Photo unclear"))))
        // No return for correction (P155): even with can_edit, it is only opened.
        shown("Rejected: final. The day is not counted. The project manager reviews it.")
        absent("to correct")
        cannotBeTapped("for approval")
        tap("Worker One")
        shown("Rejected. The day is not counted. The project manager reviews it.")
        absent("A rejection is final")
        absent("Photo unclear")
        for (button in listOf("Correct", "Change this entry", "Save as a draft")) absent(button)
        assertTrue("nothing was sent", script.sent.isEmpty())
    }

    @Test
    fun t13_aRejectedEntry_isFinal() {
        val script = Script()
        script.pages["FAE-5"] = EntryPage("FAE-5", "Worker Five", "SITE-A", "SHIFT-DAY", today, "Present", "Rejected", reviewRemarks = "Was not on site", hasPhoto = false)
        showTeam(script, others())
        shown("Rejected: final. The day is not counted.")
        tap("Worker Five")
        shown("Rejected. The day is not counted. The project manager reviews it.")
        // A rejection shows no reason (P155), even when the server still sends one.
        absent("Was not on site")
        shown("No photo was kept.")
        for (button in listOf("Correct this entry", "Change this entry", "Save as a draft", "Show the photo")) absent(button)
    }

    @Test
    fun t14_anUnknownState_allowsNothing() {
        showTeam(Script(), others())
        shown("The answer has a state this app does not know.")
        cannotBeTapped("Worker Six")
    }

    @Test
    fun t15_withoutAPlaceNobodyIsMarkedAndAMadeUpPlaceGoesWithItsMarkAndIsRefused() {
        // The server refuses a mark with a made-up place, as it refuses one's own check-in (owner, 30 Nov: P136).
        val refused = Reply.Answer(417, "The location is made up.", mapOf("code" to "mock_location"))
        val script = Script(refused).apply { place = PlaceRead.Missing(NoPlace.LOCATION_OFF) }
        showTeam(script, team(one))
        tap("Worker One")
        tap("Absent")
        type("Sick")
        shown("A worker cannot be marked without a place: read it again.")
        cannotBeTapped("Save as a draft")
        script.place = inside.copy(mock = true)
        tap("Read the place again")
        shown("Your phone says this location is made up.")
        tap("Save as a draft")
        assertEquals(true, script.sent.single().payload.get("mock_location"))
        shown("Your phone says the location is made up. Switch off any app that changes the location")
        absent("Saved for Worker One")
    }

    @Test
    fun t16_aMarkWithoutAnAnswer_isLockedAndTriedAgainWithTheSameIdsAndPayload() {
        val script = Script(Reply.NoConnection("test", sent = true), drafted)
        val draft = AttendanceDraft()
        showTeam(script, team(one), draft)
        tap("Worker One")
        tap("Absent")
        type("Sick")
        tap("Save as a draft")
        heading("No answer yet")
        shown("Worker One: absent, Site A")
        for (gone in listOf("Present", "Save as a draft", "Send")) cannotBeTapped(gone)
        checkLayout("unanswered mark")
        back()
        compose.waitForIdle()
        onScreen = true
        compose.waitForIdle()
        heading("No answer yet")
        tap("Try again")
        shown("Saved as a draft. Not sent yet.")
        assertEquals(script.sent[0].id, script.sent[1].id)
        assertEquals("the same request ID, capture ID and payload", script.sent[0].args, script.sent[1].args)
        assertEquals(emptyList<String>(), signed)
    }

    @Test
    fun t17_withoutAConnection_nobodyIsMarkedAndNothingIsSent() {
        val script = Script()
        showTeam(script, team(one, worker("EMP-2", "Worker Two", "Draft", "FAE-2", edit = true), online = false))
        shown("No connection: this cannot be recorded now.")
        cannotBeTapped("Worker One")
        cannotBeTapped("Worker Two")
        cannotBeTapped("for approval")
        assertEquals(0, script.sent.size)
    }

    @Test
    fun t18_aSiteWithoutAShiftNow_saysSoAndListsNobody() {
        showTeam(Script(), team(one, site = teamSite.copy(shiftNow = null)))
        shown("Site A has no shift running now, so nobody can be marked. Ask the admin.")
        absent("Worker One")
    }

    @Test
    fun t19_aRecordThatChanged_showsTheServersSentenceAndRefreshes() {
        val script = Script(Reply.Answer(417, "This record changed. Refresh before editing.", frappe = true), drafted)
        showTeam(script, team(worker("EMP-1", "Worker One", "Draft", "FAE-1", edit = true)))
        tap("Worker One")
        tap("Absent")
        type("Sick")
        tap("Save as a draft")
        shown("This record changed. Refresh before editing.")
        absent("Saved for")
        val first = script.sent.single()
        tap("Refresh the team")
        assertEquals(1, script.refreshed)
        // The corrected save is a new attempt for the same entry: the same request ID, a new capture ID.
        tap("Worker One")
        tap("Absent")
        type("Sick")
        tap("Save as a draft")
        assertEquals(first.id, script.sent[1].id)
        assertTrue(first.payload.getString("capture_id") != script.sent[1].payload.getString("capture_id"))
    }

    @Test
    fun t23_aWorkerIsFoundByNameOrId() {
        showTeam(Script(), team(one, worker("EMP-2", "Worker Two"), worker("EMP-30", "Another Name")))
        type("emp-3")
        shown("Another Name")
        absent("Worker One")
        absent("Worker Two")
        reach(compose.onNode(hasSetTextAction())).performTextClearance()
        type("nobody")
        // Walk R11: said, never an empty list.
        shown("No worker matches \"nobody\".")
        canBeTapped("My sent records")
    }

    @Test
    fun t20_anEntrysPage_offersOnlyWhatTheServerAllowsAndSaysWhenItCannotBeLoaded() {
        val script = Script()
        script.pages["FAE-1"] = EntryPage("FAE-1", "Worker One", "SITE-A", "SHIFT-DAY", today.minusDays(3), "Absent", "Returned", remarks = "Sick", reviewRemarks = "Which day?", hasPhoto = true)
        val records = listOf(
            SentRecord("FAE-1", "EMP-1", "Worker One", "SITE-A", "SHIFT-DAY", today.minusDays(3), "Returned", "Which day?"),
            SentRecord("FAE-404", "EMP-2", "Worker Two", "SITE-A", "SHIFT-DAY", today.minusDays(4), "Approved"),
        )
        showTeam(script, team(one, records = records))
        tap("My sent records")
        tap("Worker One")
        shown("Marked: absent")
        // An older returned entry reads as rejected, with no reason and no correction (P155).
        absent("Which day?")
        shown("Rejected. The day is not counted. The project manager reviews it.")
        absent("Correct this entry")
        tap("Show the photo")
        shown("The photo could not be loaded.")
        back()
        tap("Worker Two")
        shown("This entry could not be loaded.")
        tap("Back")
        heading("My sent records")
    }

    // ---- The signed check-in (P172, P173; O29-O37 in core Attendance.kt).

    /** P172: every site sends `own_face_required` true, so the selfie is checked against oneself. */
    private val me = OwnFacts("EMP-ME", listOf(ownSite.copy(ownFaceRequired = true)), emptyList(), user = "a@example.com", online = true)
    private fun signedJson(payload: JSONObject) = JSONObject(String(java.util.Base64.getUrlDecoder().decode(payload.getString("signed")), Charsets.UTF_8))

    @Test
    fun o31_aSignedCheckInCarriesTheStepThePhotoAndTheKeysSignature_afterOneFingerprintOnly() {
        val script = Script(checkedIn, signing = true)
        showOwn(script, me, settings = fingerprintOn)
        tap("Take a selfie and check in, with your fingerprint")
        shown("Checked in at 08:57. Waiting for approval.")
        val sent = script.sent.single()
        val payload = sent.payload
        assertEquals(listOf("cue-1", "blink", "passed"), listOf(payload.get("cue_id"), payload.get("cue"), payload.get("cue_result")))
        assertEquals("data:image/jpeg;base64,AAAA", payload.get("photo"))
        assertEquals("AQID", payload.get("signature"))
        val json = signedJson(payload)
        assertEquals("a@example.com", json.get("user"))
        assertEquals(sent.id, json.get("request_id"))
        assertEquals(Attendance.photoSha256("data:image/jpeg;base64,AAAA"), json.get("photo_sha256"))
        for (key in listOf("site", "latitude", "longitude", "accuracy_m", "cue_id", "cue", "cue_result")) assertEquals(key, payload.get(key), json.get(key))
        assertEquals("the key was given `signed` itself (AppKey signs the bytes it decodes to: CI-2)", payload.getString("signed"), script.keySigned.single())
        assertEquals("O35: the key's fingerprint is the only one", 0, signed.size)
        assertEquals("EMP-ME", script.faceOf)
        assertEquals(1, script.cuesAsked)
    }

    /** b97 (Opus recheck): the page left while the check-in's key question is open closes it; nothing is sent. */
    @Test
    fun b97_aPageLeftDuringTheCheckInsKeyQuestionSendsNothing() {
        val script = Script(checkedIn, signing = true).apply { holdKey = true }
        try {
            showOwn(script, me, settings = fingerprintOn)
            tap("Take a selfie and check in, with your fingerprint")
            assertEquals(1, script.keySigned.size)
            onScreen = false
            compose.waitForIdle()
            assertEquals("the question was closed with its page", 1, script.keyClosed)
            assertTrue("nothing sent", script.sent.isEmpty())
        } finally {
            FingerprintQuestion.close = {}
        }
    }

    /** b97 (Opus): the same for a check-in without signal: the page left closes its key question; nothing is kept. */
    @Test
    fun b97_aPageLeftDuringTheOfflineCheckInsKeyQuestionKeepsNothing() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        val script = Script(signing = true, outbox = box).apply { holdKey = true }
        try {
            showOwn(script, me.copy(online = false), settings = fingerprintOn)
            tap("Take a selfie and check in without signal, with your fingerprint")
            assertEquals(1, script.keySigned.size)
            onScreen = false
            compose.waitForIdle()
            assertEquals("the question was closed with its page", 1, script.keyClosed)
            assertTrue("nothing kept", box.waiting.isEmpty())
            assertTrue("nothing sent", script.sent.isEmpty())
        } finally {
            FingerprintQuestion.close = {}
            box.forget()
            Session.lock()
        }
    }

    /** The phone's clocks, the same at the start answer and at the check-in (OB9). */
    private val steady = com.example.erp.core.ClockMark(1_000_000, 50_000, 3)

    private fun outbox(): OutboxStore = OutboxStoreTest.newStore().let { OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()) }
        .apply { forget(); user = { "a@example.com" }; phoneClock = { steady } }

    @Test
    fun ob9_withoutSignalAClockChangedSinceTheLastAnswerIsRefusedOnThePhone() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            box.phoneClock = { steady.copy(wallMs = steady.wallMs + 600_000) } // the wall clock moved 10 minutes, the running time not
            val script = Script(signing = true, outbox = box)
            showOwn(script, me.copy(days = null, online = false), settings = fingerprintOn)
            tap("Take a selfie and check in without signal, with your fingerprint")
            shown(Outbox.CLOCK_CHANGED)
            assertEquals("no selfie taken", 0, script.photos)
            assertTrue(box.waiting.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** Re-review 1: the check-out without signal checks the clock too (a clock moved forward would fake a later check-out). */
    @Test
    fun ob9_withoutSignalACheckOutWithAChangedClockIsRefused() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            box.phoneClock = { steady.copy(wallMs = steady.wallMs + 3_600_000) }
            val script = Script(signing = true, outbox = box)
            showOwn(script, me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)), online = false), settings = fingerprintOn)
            tap("Check out without signal, with your fingerprint")
            shown(Outbox.CLOCK_CHANGED)
            assertTrue(box.waiting.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** Re-review 1: a clock changed while the camera is open is seen where the time is read; nothing is signed or kept. */
    @Test
    fun ob9_aClockChangedWhileTheCameraIsOpenKeepsNothing() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            val script = Script(signing = true, outbox = box)
            script.onCamera = { box.phoneClock = { steady.copy(wallMs = steady.wallMs + 3_600_000) } }
            showOwn(script, me.copy(days = null, online = false), settings = fingerprintOn)
            tap("Take a selfie and check in without signal, with your fingerprint")
            shown(Outbox.CLOCK_CHANGED)
            assertEquals("the camera was open", 1, script.photos)
            assertTrue("nothing signed", script.keySigned.isEmpty())
            assertTrue(box.waiting.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** b35 follow-up 2: a clock changed during the key's fingerprint is seen just before the check-in is kept. */
    @Test
    fun ob9_aClockChangedDuringTheFingerprintKeepsNoCheckIn() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            onFingerprint = { box.phoneClock = { steady.copy(wallMs = steady.wallMs + 3_600_000) } }
            val script = Script(signing = true, outbox = box)
            showOwn(script, me.copy(days = null, online = false), settings = fingerprintOn)
            tap("Take a selfie and check in without signal, with your fingerprint")
            shown(Outbox.CLOCK_CHANGED)
            assertEquals("the fingerprint was asked", 1, script.keySigned.size)
            assertTrue(box.waiting.isEmpty())
        } finally {
            onFingerprint = {}
            box.forget()
            Session.lock()
        }
    }

    /** b35 follow-up 2: a clock changed during the fingerprint is seen just before the check-out is kept. */
    @Test
    fun ob9_aClockChangedDuringTheFingerprintKeepsNoCheckOut() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            onFingerprint = { box.phoneClock = { steady.copy(wallMs = steady.wallMs + 3_600_000) } }
            showOwn(Script(signing = true, outbox = box), me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)), online = false), settings = fingerprintOn)
            tap("Check out without signal, with your fingerprint")
            shown(Outbox.CLOCK_CHANGED)
            assertEquals("the fingerprint was asked", 1, signed.size)
            assertTrue(box.waiting.isEmpty())
        } finally {
            onFingerprint = {}
            box.forget()
            Session.lock()
        }
    }

    /** b35 follow-up 4: a start answer that came during the fingerprint gives a new offset: nothing is kept with the old one. */
    @Test
    fun ob9_aNewStartAnswerDuringTheFingerprintKeepsNothing() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            onFingerprint = { box.keepClock(40) }
            showOwn(Script(signing = true, outbox = box), me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)), online = false), settings = fingerprintOn)
            tap("Check out without signal, with your fingerprint")
            shown(SERVER_TIME_CHANGED)
            assertTrue(box.waiting.isEmpty())
        } finally {
            onFingerprint = {}
            box.forget()
            Session.lock()
        }
    }

    /** b35 follow-up2 4: a start answer that came during the key's fingerprint: no check-in is kept with the old offset. */
    @Test
    fun ob9_aNewStartAnswerDuringTheFingerprintKeepsNoCheckIn() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            onFingerprint = { box.keepClock(40) }
            val script = Script(signing = true, outbox = box)
            showOwn(script, me.copy(days = null, online = false), settings = fingerprintOn)
            tap("Take a selfie and check in without signal, with your fingerprint")
            shown(SERVER_TIME_CHANGED)
            assertEquals("the fingerprint was asked", 1, script.keySigned.size)
            assertTrue(box.waiting.isEmpty())
        } finally {
            onFingerprint = {}
            box.forget()
            Session.lock()
        }
    }

    /** b35 follow-up2 2: a place grown too old and a clock changed while the camera was open: the clock is said first. */
    @Test
    fun ob9_aChangedClockIsSaidBeforeAPlaceTooOld() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            val script = Script(signing = true, outbox = box).apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now.minusMinutes(4)) }
            script.onCamera = {
                script.at = now.plusMinutes(3) // the place is now seven minutes old
                box.phoneClock = { steady.copy(wallMs = steady.wallMs + 3_600_000) }
            }
            showOwn(script, me.copy(days = null, online = false), settings = fingerprintOn)
            tap("Take a selfie and check in without signal, with your fingerprint")
            shown(Outbox.CLOCK_CHANGED)
            absent("The place is too old. Read the place again.")
            assertTrue(box.waiting.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** b35 follow-up 3, item 3: a check-out says a changed clock before a place grown too old during the fingerprint. */
    @Test
    fun ob9_aChangedClockIsSaidBeforeAPlaceTooOldOnCheckOut() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            val script = Script(signing = true, outbox = box).apply { place = PlaceRead.Fix(17.0, 78.0, 8.0, now.minusMinutes(4)) }
            onFingerprint = {
                script.at = now.plusMinutes(3) // the place is now seven minutes old
                box.phoneClock = { steady.copy(wallMs = steady.wallMs + 3_600_000) }
            }
            showOwn(script, me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)), online = false), settings = fingerprintOn)
            tap("Check out without signal, with your fingerprint")
            shown(Outbox.CLOCK_CHANGED)
            absent("The place is too old. Read the place again.")
            assertTrue(box.waiting.isEmpty())
        } finally {
            onFingerprint = {}
            box.forget()
            Session.lock()
        }
    }

    /** b35 follow-up2 3: without the server's time (no start answer yet) no check-in is kept, and the person is told. */
    @Test
    fun ob9_withoutTheServersTimeNoCheckInIsKept() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            val script = Script(signing = true, outbox = box)
            showOwn(script, me.copy(days = null, online = false), settings = fingerprintOn)
            tap("Take a selfie and check in without signal, with your fingerprint")
            shown(NO_SERVER_TIME)
            assertEquals("no selfie taken", 0, script.photos)
            assertTrue(box.waiting.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** b97: an offline check-out's one fingerprint also signs its late document (BG-S6), so the background job may send it. */
    @Test
    fun b97_anOfflineCheckOutsOneFingerprintSignsItsLateDocument() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            val script = Script(signing = true, outbox = box).apply { lateKey = true }
            showOwn(script, me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)), online = false), settings = fingerprintOn)
            tap("Check out without signal, with your fingerprint")
            assertEquals("exactly one fingerprint question", 1, script.lateSigned.size)
            assertEquals("never the plain question beside it", 0, signed.size)
            val (late, document) = script.lateSigned.single()
            assertEquals(com.example.erp.core.LateSave.SELF_CHECK_OUT, late)
            val item = box.waiting.single()
            val payload = JSONObject(item.args.getValue("payload")!!)
            assertEquals("kept with the document signed", document, payload.getString("late_signed"))
            assertEquals("AQID", payload.getString("late_signature"))
            assertTrue("offline", payload.getBoolean("offline"))
            assertTrue("the job may send it", com.example.erp.core.BackgroundSend.may(item, item.user))
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** b97: where the key cannot sign, the one plain question: kept without a late signature, for the open app (L3). */
    @Test
    fun b97_withoutAKeyThatSignsTheCheckOutIsKeptForTheOpenApp() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            val script = Script(signing = true, outbox = box)
            showOwn(script, me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)), online = false), settings = fingerprintOn)
            tap("Check out without signal, with your fingerprint")
            assertEquals("exactly one fingerprint question", 1, signed.size)
            val item = box.waiting.single()
            assertFalse("no late signature", "late_signed" in JSONObject(item.args.getValue("payload")!!).keys().asSequence().toList())
            assertFalse("the job leaves it to the open app", com.example.erp.core.BackgroundSend.may(item, item.user))
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** b35 follow-up2 3: without the server's time no check-out is kept either. */
    @Test
    fun ob9_withoutTheServersTimeNoCheckOutIsKept() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            showOwn(Script(signing = true, outbox = box), me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)), online = false), settings = fingerprintOn)
            tap("Check out without signal, with your fingerprint")
            shown(NO_SERVER_TIME)
            assertTrue(box.waiting.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** b35 follow-up 5: a stored outbox that cannot be read is said in its own words on the attendance screen. */
    @Test
    fun ob10_anUnreadableOutboxIsSaidOnTheAttendanceScreen() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            Safe(org.robolectric.RuntimeEnvironment.getApplication()).put(OutboxStore.NAME, "not an outbox")
            showOwn(Script(signing = true, outbox = box), me.copy(days = null, online = false), settings = fingerprintOn)
            tap("Take a selfie and check in without signal, with your fingerprint")
            shown(Outbox.UNREADABLE)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun ob8_aLostOwnCheckInIsKeptForItsMinutesAndGoesWhenAnsweredOrDiscarded() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            val lost = Reply.NoConnection("lost", sent = true)
            val script = Script(lost, checkedIn, lost, signing = true, outbox = box)
            showOwn(script, me, settings = fingerprintOn.with(AppSettings.LOCATION_MAX_AGE_MINUTES, 5)!!)
            tap("Take a selfie and check in, with your fingerprint")
            shown("No answer yet")
            val kept = box.waiting.single()
            assertEquals(script.sent[0].id, kept.id)
            assertTrue("made online: no phone time, kept minutes only", kept.online && kept.tried)
            assertEquals(5 * 60_000L, kept.limitMs)
            // OB13 (b75): the phone sends it by itself; the page offers neither Try again nor Discard.
            absent("Try again")
            absent("Discard")
            val calls = outboxSends(box, Requests.STATUS to notReceived, Attendance.CHECK_IN to checkedIn)
            assertEquals(listOf(Requests.STATUS, Attendance.CHECK_IN), calls.map { it.first })
            sentWords("Check-in sent (made at 09:00).")
            assertTrue("answered: gone, its selfie with it", box.waiting.isEmpty())
            assertEquals("the same request ID", script.sent[0].id, JSONObject(calls.last().second.getValue("payload")!!).getString("request_id"))
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /**
     * b56 review B1, S2: "Try again" on a waiting check-in that gets "slow down" (429), a codeless 404 or a code the app
     * does not know never deletes it: it stays kept on the phone, said in the kept words, with no Discard.
     */
    @Test
    fun b56_aWaitingCheckInStaysAfterSlowDown() = waitingCheckInStaysAfter(Reply.Answer(429))

    @Test
    fun b56_aWaitingCheckInStaysAfterACodelessRefusal() = waitingCheckInStaysAfter(Reply.Answer(404))

    @Test
    fun b56_aWaitingCheckInStaysAfterACodeTheAppDoesNotKnow() = waitingCheckInStaysAfter(Reply.Answer(417, "x", mapOf("code" to "something_new")))

    private fun waitingCheckInStaysAfter(second: Reply) {
        run {
            Session.open(ByteArray(32) { 5 })
            val box = outbox()
            try {
                val draft = AttendanceDraft()
                val script = Script(Reply.NoConnection("lost", sent = true), second, signing = true, outbox = box)
                showOwn(script, me, settings = fingerprintOn, draft = draft)
                tap("Take a selfie and check in, with your fingerprint")
                shown("No answer yet")
                val id = box.waiting.single().id
                // OB13 (b75): no Try again: the outbox sends it by itself, and the page keeps saying it waits.
                val calls = outboxSends(box, Requests.STATUS to notReceived, Attendance.CHECK_IN to second)
                compose.waitForIdle()
                shown(Outbox.lostWaitingWords(Attendance.CHECK_IN, online = true))
                assertEquals("kept after $second", id, box.waiting.single().id)
                assertTrue(box.waiting.single().tried)
                absent("Discard")
                absent("Try again")
                absent("no answer came")
                assertEquals("the same request each time", setOf(id), (script.sent.map { it.id } + calls.filter { it.first == Attendance.CHECK_IN }.map { JSONObject(it.second.getValue("payload")!!).getString("request_id") }).toSet())
            } finally {
                box.forget()
                Session.lock()
            }
        }
    }

    /** b56 review S2: a new check-in tapped while the call is held is kept on the phone (nothing reached the server). */
    @Test
    fun b56_aNewCheckInDuringSlowDownWaitsOnThePhone() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            val draft = AttendanceDraft()
            showOwn(Script(Reply.Answer(429), signing = true, outbox = box), me, settings = fingerprintOn, draft = draft)
            tap("Take a selfie and check in, with your fingerprint")
            shown(Outbox.KEPT_ONLINE)
            val kept = box.waiting.single()
            assertFalse("nothing reached the server: its first send asks nothing first", kept.tried)
            assertTrue("kept for its minutes", kept.online)
            assertNull(draft.unanswered)
            absent("Please try again later.")
            // OB13 (b75): once the outbox sent it, the same page says so with the time it was made.
            outboxSends(box, Attendance.CHECK_IN to checkedIn)
            sentWords("Check-in sent (made at 09:00).")
            assertTrue(box.waiting.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    private val notReceived = Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90"))

    /** OB13: one outbox run against a pretend server, as the app's recovery pass runs it; the calls it made. */
    private fun outboxSends(box: OutboxStore, vararg script: Pair<String, Reply>): List<Pair<String, Map<String, String?>>> {
        val answers = script.groupBy({ it.first }, { it.second }).mapValues { ArrayDeque(it.value) }
        val calls = mutableListOf<Pair<String, Map<String, String?>>>()
        val server = com.example.erp.core.Transport { method, args, _ ->
            calls += method to args
            answers[method]?.let { if (it.size > 1) it.removeFirst() else it.first() } ?: Reply.NoConnection("no route")
        }
        // The wall clock of the screen's time (I8 judges the age on it).
        box.flush(server, server, Tracer(), now = { now.atZone(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli() }, pause = {})
        return calls
    }

    private fun sentWords(text: String) {
        compose.waitUntil(30_000) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
        shown(text)
    }

    /** OB13 (b75): a lost own check-out waits on the page, the way back goes home, and the screen still says when it was sent. */
    @Test
    fun ob13_aLostCheckOutWaitsGoesHomeAndIsSaidSent() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            val draft = AttendanceDraft()
            val script = Script(Reply.NoConnection("lost", sent = true), signing = true, outbox = box)
            showOwn(script, me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now))), draft = draft)
            tap("Check out")
            shown("No answer yet")
            shown(Outbox.lostWaitingWords(Attendance.CHECK_OUT, online = true))
            absent("Try again")
            absent("Discard")
            tap("Back to my attendance")
            absent("No answer yet")
            assertNull(draft.unanswered)
            assertEquals("the outbox holds its ID", script.sent.single().id, box.waiting.single().id)
            val calls = outboxSends(box, Requests.STATUS to notReceived, Attendance.CHECK_OUT to Reply.Answer(200, fields = mapOf("name" to "FAE-1", "check_out_time" to "2026-11-30 18:05:00")))
            sentWords("Check-out sent (made at 09:00).")
            assertEquals(listOf(Requests.STATUS, Attendance.CHECK_OUT), calls.map { it.first })
            assertTrue("told on the page, not again over the app", box.told.isEmpty())
            assertTrue(script.refreshed > 0)
            tap("Back to my attendance")
            absent("Check-out sent")
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** OB13: the company system still saving it past its minutes: the maybe-saved words stay, never "sent". */
    @Test
    fun ob13_aLostCheckInTheServerCannotSettleSaysItMayBeSaved() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            showOwn(Script(Reply.NoConnection("lost", sent = true), signing = true, outbox = box), me, settings = fingerprintOn)
            tap("Take a selfie and check in, with your fingerprint")
            shown(Outbox.lostWaitingWords(Attendance.CHECK_IN, online = true))
            box.phoneClock = { steady.copy(sinceBootMs = steady.sinceBootMs + 11 * 60_000) }
            outboxSends(box, Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "in_progress")))
            sentWords("This check-in may already be saved. Look at My days before you check in again.")
            absent("sent (made at")
            absent("No answer yet")
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** Review of b75: a lost check-in at Site A, its page shown (fingerprint on). */
    private fun lostAtSiteA(box: OutboxStore, draft: AttendanceDraft = AttendanceDraft(), vararg replies: Reply) {
        showOwn(Script(Reply.NoConnection("lost", sent = true), *replies, signing = true, outbox = box), me, settings = fingerprintOn, draft = draft)
        tap("Take a selfie and check in, with your fingerprint")
        shown(Outbox.lostWaitingWords(Attendance.CHECK_IN, online = true))
    }

    /** Past its minutes the outbox does not send it again: its too-old words on this page, never "sent". */
    @Test
    fun ob13_aLostCheckInPastItsMinutesSaysCheckInAgain() = withBox { box ->
        lostAtSiteA(box)
        box.phoneClock = { steady.copy(sinceBootMs = steady.sinceBootMs + 11 * 60_000) }
        outboxSends(box, Requests.STATUS to notReceived)
        sentWords("no answer came in time, so it was not sent again. Check in again.")
        absent("sent (made at")
        absent("Try again")
    }

    /** Refused for good when the outbox sent it: the refusal's own words on this page. */
    @Test
    fun ob13_aLostCheckInRefusedWhenSentSaysWhy() = withBox { box ->
        lostAtSiteA(box)
        outboxSends(box, Requests.STATUS to notReceived, Attendance.CHECK_IN to Reply.Answer(417, "x", mapOf("code" to "already_checked_in")))
        sentWords("You are already checked in for this shift.")
        absent("sent (made at")
        absent("No answer yet")
    }

    /** "for signal" only while the phone has none. */
    @Test
    fun ob13_theWaitingWordsSaySignalOnlyWithoutSignal() = withBox { box ->
        lostAtSiteA(box)
        absent("for signal")
        ownFacts = me.copy(online = false)
        compose.waitForIdle()
        shown(Outbox.lostWaitingWords(Attendance.CHECK_IN, online = false))
        absent("Try again")
    }

    /**
     * Review of b75: left with the top bar's back, closed by the outbox and its line read over the app: coming back shows
     * the home page, never Try again (which would skip the age limit and contradict what was told).
     */
    @Test
    fun ob13_closedWhileAwayAndReadIsSettledNotTriedAgain() = withBox { box ->
        val draft = AttendanceDraft()
        lostAtSiteA(box, draft)
        back()
        box.phoneClock = { steady.copy(sinceBootMs = steady.sinceBootMs + 11 * 60_000) }
        outboxSends(box, Requests.STATUS to notReceived)
        box.dismiss(box.told.single().id)
        onScreen = true
        compose.waitForIdle()
        compose.waitUntil(30_000) { draft.unanswered == null }
        absent("No answer yet")
        absent("Try again")
        heading("My attendance")
    }

    /** Review of b75: a followed check-in never replaces the result of a newer one at another site. */
    @Test
    fun ob13_aFollowedCheckInKeepsANewerResultOfAnotherSite() = withBox { box ->
        val a = me.sites!!.single()
        showOwn(Script(Reply.Answer(429), checkedIn, signing = true, outbox = box), me.copy(sites = listOf(a, a.copy(name = "SITE-B", label = "Site B"))), settings = fingerprintOn)
        tap("Take a selfie and check in, with your fingerprint")
        shown(Outbox.KEPT_ONLINE)
        tap("Back to my attendance")
        tap("Site B")
        tap("Take a selfie and check in, with your fingerprint")
        shown("Checked in at 08:57")
        outboxSends(box, Attendance.CHECK_IN to checkedIn)
        compose.waitForIdle()
        assertTrue(box.waiting.isEmpty())
        shown("Checked in at 08:57")
        absent("Check-in sent")
        assertTrue("left for the line over the app", box.told.single().ok)
    }

    private fun withBox(test: (OutboxStore) -> Unit) {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            test(box)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** OB13: the waiting page and the sent page in every look: 48 dp targets, no text off the side. */
    private fun waitingPageIn(palette: Palette) {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            showOwn(Script(Reply.NoConnection("lost", sent = true), signing = true, outbox = box), me, settings = fingerprintOn, palette = palette)
            tap("Take a selfie and check in, with your fingerprint")
            shown(Outbox.lostWaitingWords(Attendance.CHECK_IN, online = true))
            checkLayout("${palette.name} / waiting")
            outboxSends(box, Requests.STATUS to notReceived, Attendance.CHECK_IN to checkedIn)
            sentWords("Check-in sent (made at 09:00).")
            checkLayout("${palette.name} / sent")
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test fun ob13_theWaitingPageLight() = waitingPageIn(Palettes.LIGHT)

    @Test fun ob13_theWaitingPageDark() = waitingPageIn(Palettes.DARK)

    @Test fun ob13_theWaitingPageOutdoor() = waitingPageIn(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun ob13_theWaitingPageAtDoubleFontSize() = waitingPageIn(Palettes.OUTDOOR)

    @Test
    fun ob_whileACheckInWaitsOnThePhoneNoOtherIsOfferedOnline() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox()
        try {
            val waiting = com.example.erp.core.Pending(
                "req-0000000000000001", Attendance.CHECK_IN, mapOf("payload" to "{}"), "Check in at Site A, without signal", Outbox.ownDoc("SITE-A", today),
                "in|SITE-A|$today", "a@example.com", System.currentTimeMillis(), Outbox.ONE_DAY_MS,
            )
            assertTrue(box.keep(waiting))
            showOwn(Script(signing = true, outbox = box), me, settings = fingerprintOn)
            shown("Waiting to send: Check in at Site A, without signal.")
            assertEquals(0, buttons("Take a selfie and check in, with your fingerprint"))
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun o33_withoutSignalTheCheckInIsKeptSealedAndNothingIsSentNow() {
        Session.open(ByteArray(32) { 5 })
        val box = OutboxStoreTest.newStore().let { OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()) }.apply { forget(); user = { "a@example.com" }; phoneClock = { steady }; keepClock(-3) }
        try {
            val script = Script(signing = true, outbox = box)
            showOwn(script, me.copy(days = null, online = false), settings = fingerprintOn)
            shown(NO_CONNECTION_KEPT)
            tap("Take a selfie and check in without signal, with your fingerprint")
            shown(Outbox.KEPT)
            tap("Back to my attendance")
            shown("Waiting to send: Check in at Site A, without signal. Send by " + com.example.erp.core.Format.dateTime(now.plusDays(1), now) + ".")
            assertTrue("nothing is sent now", script.sent.isEmpty())
            assertEquals("no server step without signal", 0, script.cuesAsked)
            assertEquals("one waits, so no second check-in is offered", 0, buttons("Take a selfie and check in without signal, with your fingerprint"))
            val item = box.waiting.single()
            val payload = JSONObject(item.args.getValue("payload")!!)
            assertEquals(true, payload.get("offline"))
            assertEquals(-3, payload.getInt("clock_offset_s"))
            assertEquals("2026-11-30 09:00:00", payload.get("device_captured_at"))
            assertFalse("no cue_id offline", payload.has("cue_id"))
            assertTrue(payload.getString("cue") in listOf("blink", "turn_left", "turn_right"))
            assertEquals(Attendance.PASSED, payload.get("cue_result"))
            assertEquals(item.id, signedJson(payload).get("request_id"))
            assertEquals("AQID", payload.get("signature"))
            assertEquals(payload.getString("signed") + ".AQID", box.pendingCheckIn())
            assertEquals(Outbox.ownDoc("SITE-A", today), item.doc)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /**
     * b107 (MD, Samsung, 12 Dec): a phone without the person's sign-in key takes nothing for the own check-in and
     * check-out, with and without signal: no server step, no camera, no fingerprint, nothing sent, nothing kept.
     * b120 (Samsung, 15 Dec): it says so as soon as the screen opens, with no check-in or check-out button: only the one
     * plain way on, This phone.
     */
    private fun noKeyRefuses(online: Boolean) {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            val script = Script(checkedIn, signing = true, outbox = box).apply { keyHeld = false }
            showOwn(script, me.copy(days = if (online) emptyList() else null, online = online), settings = fingerprintOn)
            compose.waitForIdle()
            shown(NO_KEY_HERE_IN)
            assertEquals("no check-in button", 0, compose.onAllNodes(hasText("check in", substring = true, ignoreCase = true) and hasClickAction()).fetchSemanticsNodes().size)
            tap(OPEN_THIS_PHONE)
            assertEquals(1, script.phoneOpened)
            // The same screen, now with an open check-in: the check-out is refused the same way.
            ownFacts = me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)), online = online)
            compose.waitForIdle()
            shown(NO_KEY_HERE_OUT)
            assertEquals("no check-out button", 0, compose.onAllNodes(hasText("Check out", substring = true) and hasClickAction()).fetchSemanticsNodes().size)
            reach(compose.onNode(hasText(OPEN_THIS_PHONE) and hasClickAction())).assertIsDisplayed()
            assertEquals("no server step", 0, script.cuesAsked)
            assertEquals("no camera", 0, script.photos)
            assertTrue("no fingerprint", script.keySigned.isEmpty() && signed.isEmpty())
            assertTrue("nothing sent", script.sent.isEmpty())
            assertTrue("nothing kept", box.waiting.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** b120: the key comes back (made from This phone): the buttons are offered again, with no refusal left over. */
    @Test
    fun b120_withTheKeyBackTheCheckInIsOfferedAgain() {
        val script = Script(checkedIn, signing = true).apply { keyHeld = false }
        showOwn(script, me)
        compose.waitForIdle()
        shown(NO_KEY_HERE_IN)
        script.keyHeld = true
        // A new drawing (as when the person comes back from This phone) reads the key again.
        ownFacts = me.copy(clockOffsetS = 1)
        compose.waitForIdle()
        assertEquals(0, compose.onAllNodesWithText(NO_KEY_HERE_IN).fetchSemanticsNodes().size)
        tap("Take a selfie and check in, with your fingerprint")
        shown("Checked in at 08:57. Waiting for approval.")
    }

    /**
     * b107, kept by b120 (Opus review): the key is read again at the tap itself, not only when the screen is drawn. The
     * key goes while the buttons are on screen (no new drawing): the tap still refuses before the place, the server's
     * step, the camera or a fingerprint, and nothing is sent or kept. Fails if `noKeyHere` is taken out.
     */
    private fun theTapItselfRefuses(online: Boolean) {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            val script = Script(checkedIn, signing = true, outbox = box)
            showOwn(script, me.copy(days = if (online) emptyList() else null, online = online), settings = fingerprintOn)
            val checkIn = if (online) "Take a selfie and check in, with your fingerprint" else "Take a selfie and check in without signal, with your fingerprint"
            compose.waitUntil(30_000L) { buttons(checkIn) == 1 }
            val placesBefore = script.placeReads
            // The key goes; the screen is not drawn again (a plain value, not Compose state).
            script.keyHeld = false
            tap(checkIn)
            shown(NO_KEY_HERE_IN)
            // The same screen, now with an open check-in drawn while the key is there; then the key goes again.
            script.keyHeld = true
            ownFacts = me.copy(days = listOf(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Approved", now)), online = online)
            compose.waitForIdle()
            val checkOut = if (online) "Check out, with your fingerprint" else "Check out without signal, with your fingerprint"
            compose.waitUntil(30_000L) { buttons(checkOut) == 1 }
            script.keyHeld = false
            tap(checkOut)
            shown(NO_KEY_HERE_OUT)
            assertEquals("no server step", 0, script.cuesAsked)
            assertEquals("no camera", 0, script.photos)
            assertTrue("no fingerprint", script.keySigned.isEmpty() && signed.isEmpty())
            assertTrue("nothing sent", script.sent.isEmpty())
            assertTrue("nothing kept", box.waiting.isEmpty())
            assertTrue("the place was not asked at the taps", script.placeReads <= placesBefore + 1)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun b107_theTapItselfRefusesWithoutTheKeyWithSignal() = theTapItselfRefuses(online = true)

    @Test
    fun b107_theTapItselfRefusesWithoutTheKeyWithoutSignal() = theTapItselfRefuses(online = false)

    /** b120 (Opus review): without the key the place is neither read nor shown, with or without signal. */
    private fun placeNotRead(online: Boolean) {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            val script = Script(checkedIn, signing = true, outbox = box).apply { keyHeld = false }
            showOwn(script, me.copy(days = if (online) emptyList() else null, online = online), settings = fingerprintOn)
            compose.waitForIdle()
            shown(NO_KEY_HERE_IN)
            assertEquals("the place is not read", 0, script.placeReads)
            assertEquals(0, compose.onAllNodesWithText("Where you are", ignoreCase = true).fetchSemanticsNodes().size)
            assertEquals(0, compose.onAllNodesWithText("Read the place again").fetchSemanticsNodes().size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun b120_withoutTheKeyThePlaceIsNotReadWithSignal() = placeNotRead(online = true)

    @Test
    fun b120_withoutTheKeyThePlaceIsNotReadWithoutSignal() = placeNotRead(online = false)

    /** b120 (second Opus review): the key is held again: the tap's no-key words go, and the check-in is offered. */
    @Test
    fun b120_theNoKeyWordsGoOnceTheKeyIsHeldAgain() {
        val script = Script(checkedIn, signing = true)
        showOwn(script, me)
        val checkIn = "Take a selfie and check in, with your fingerprint"
        compose.waitUntil(30_000L) { buttons(checkIn) == 1 }
        script.keyHeld = false
        tap(checkIn)
        shown(NO_KEY_HERE_IN)
        script.keyHeld = true
        ownFacts = me.copy(clockOffsetS = 1)
        compose.waitForIdle()
        compose.waitUntil(30_000L) { buttons(checkIn) == 1 }
        assertEquals(0, compose.onAllNodesWithText(NO_KEY_HERE_IN).fetchSemanticsNodes().size)
    }

    /** b120 (Opus review): an earlier trouble that is not about the key is still said beside the no-key words. */
    @Test
    fun b120_anEarlierTroubleIsStillSaidWithoutTheKey() {
        val script = Script(checkedIn, signing = true).apply { photo = null }
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown(NO_SELFIE)
        script.keyHeld = false
        ownFacts = me.copy(clockOffsetS = 1)
        compose.waitForIdle()
        shown(NO_SELFIE)
        shown(NO_KEY_HERE_IN)
        assertEquals(1, compose.onAllNodesWithText(NO_KEY_HERE_IN).fetchSemanticsNodes().size)
    }

    @Test
    fun b107_withoutSignalAndWithoutTheSignInKeyNothingIsTakenOrKept() = noKeyRefuses(online = false)

    @Test
    fun b107_withSignalAndWithoutTheSignInKeyNothingIsTakenOrSent() = noKeyRefuses(online = true)

    /** b107: with the key, the same tap without signal goes on as before (the camera, the key's fingerprint, kept). */
    @Test
    fun b107_withTheSignInKeyAnOfflineCheckInIsKeptAsBefore() {
        Session.open(ByteArray(32) { 5 })
        val box = outbox().apply { keepClock(-3) }
        try {
            val script = Script(signing = true, outbox = box)
            showOwn(script, me.copy(days = null, online = false), settings = fingerprintOn)
            tap("Take a selfie and check in without signal, with your fingerprint")
            shown(Outbox.KEPT)
            assertEquals(1, script.photos)
            assertEquals(1, script.keySigned.size)
            assertEquals(1, box.waiting.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** b107: with the key and signal: the server's step, the camera, the key's fingerprint and the send, as before. */
    @Test
    fun b107_withTheSignInKeyAnOnlineCheckInIsSentAsBefore() {
        val script = Script(checkedIn, signing = true)
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown("Checked in at 08:57. Waiting for approval.")
        assertEquals(1, script.cuesAsked)
        assertEquals(1, script.keySigned.size)
        assertEquals(1, script.sent.size)
    }

    @Test
    fun o33_withoutSignalAndSwitchedOffNothingIsOffered() {
        Session.open(ByteArray(32) { 5 })
        val box = OutboxStoreTest.newStore().let { OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()) }.apply { forget(); user = { "a@example.com" }; phoneClock = { steady }; keepClock(0) }
        try {
            val script = Script(signing = true, outbox = box)
            showOwn(script, me.copy(days = null, online = false), settings = fingerprintOn.with(AppSettings.CHECK_IN_OFFLINE_ALLOWED, false)!!)
            // Re-review 4: the words follow what is offered: a check-out can still be kept, a check-in cannot.
            shown(NO_CONNECTION_OUT_KEPT)
            assertEquals(0, buttons("Take a selfie and check in without signal, with your fingerprint"))
            assertTrue(box.waiting.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun o30_anUnfinishedStepSendsNothing() {
        val script = Script(checkedIn, signing = true).apply { cueDone = false }
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown(Attendance.STEP_NOT_SEEN)
        assertTrue(script.sent.isEmpty())
        assertTrue("nothing signed", script.keySigned.isEmpty())
        // No selfie at all: nothing either.
        script.photo = null
        tap("Take a selfie and check in, with your fingerprint")
        shown(NO_SELFIE)
        assertTrue(script.sent.isEmpty())
    }

    @Test
    fun o29_withoutAStepNothingIsTakenOrSent() {
        val script = Script(checkedIn, signing = true).apply { cueReply = Attendance.cueAnswer(Reply.Answer(417, "x", mapOf("code" to "phone_only"))) }
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown("Check in only from the phone that holds your sign-in key. Nothing was recorded.")
        script.cueReply = Attendance.cueAnswer(Reply.NoConnection("timeout"))
        tap("Take a selfie and check in, with your fingerprint")
        shown(Attendance.NO_STEP)
        assertEquals("no camera without a step", 0, script.photos)
        assertTrue(script.sent.isEmpty())
    }

    @Test
    fun o31_withoutTheSignInIdNothingIsAskedOrSigned() {
        val unsigned = Script(checkedIn, signing = true)
        showOwn(unsigned, me.copy(user = null))
        tap("Take a selfie and check in, with your fingerprint")
        shown(Attendance.NOT_SIGNABLE)
        assertEquals(0, unsigned.cuesAsked)
        assertTrue(unsigned.sent.isEmpty())
    }

    @Test
    fun o35_noKeyACancelledFingerprintOrAChipFaultSendsNothing() {
        val script = Script(checkedIn, signing = true)
        showOwn(script, me)
        for ((outcome, words) in listOf(KeyOutcome.Cancelled to NOT_SIGNED, KeyOutcome.Gone to NO_KEY, KeyOutcome.Trouble(AppKey.CHIP) to AppKey.CHIP + " Nothing was sent.")) {
            script.keyOutcome = outcome
            tap("Take a selfie and check in, with your fingerprint")
            shown(words)
        }
        assertTrue(script.sent.isEmpty())
        assertEquals(3, script.keySigned.size)
    }

    @Test
    fun o37_aLostAnswerIsTriedAgainExactly_withNoNewStepOrFingerprint() {
        val script = Script(Reply.NoConnection("lost", sent = true), checkedIn, signing = true)
        showOwn(script, me, settings = fingerprintOn)
        tap("Take a selfie and check in, with your fingerprint")
        shown("No answer yet")
        tap("Try again")
        shown("Checked in at 08:57. Waiting for approval.")
        assertEquals(2, script.sent.size)
        assertEquals(script.sent[0].id, script.sent[1].id)
        assertEquals(script.sent[0].args, script.sent[1].args)
        assertEquals(1, script.cuesAsked)
        assertEquals(1, script.keySigned.size)
        assertEquals(0, signed.size)
    }

    /**
     * CI-2: an unanswered check-in signed the old way (over the ASCII of `signed`) is refused when tried again
     * (`signature_invalid`): the person reads why, the request is let go (never kept, never dropped unsaid), and the next
     * tap is a new check-in with a new step and a new signature.
     */
    @Test
    fun o37_ci2_aTriedAgainCheckInWhoseSignatureIsRefusedSaysSoAndAllowsANewCheckIn() {
        val script = Script(Reply.NoConnection("lost", sent = true), Reply.Answer(417, "Signature invalid.", mapOf("code" to "signature_invalid")), checkedIn, signing = true)
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown("No answer yet")
        tap("Try again")
        shown("The company system did not accept this phone's signature. Nothing was recorded. Check in again; if it happens again, tell your admin.")
        absent("No answer yet")
        tap("Take a selfie and check in, with your fingerprint")
        shown("Checked in at 08:57. Waiting for approval.")
        assertEquals(3, script.sent.size)
        assertEquals("a new step and a new signature", 2, script.cuesAsked)
        assertEquals(2, script.keySigned.size)
    }

    @Test
    fun o34_aStepOrSignatureRefusalSaysWhy() {
        // b136 (O47): the server's `cue_expired` gives a new step and a new photo by themselves, twice; the third is said.
        val expired = Reply.Answer(417, "Cue expired.", mapOf("code" to "cue_expired"))
        val script = Script(expired, expired, expired, signing = true)
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown("The step took too long. Nothing was recorded. Check in again: you get a new step.")
        assertEquals("the first step and 2 new ones", 3, script.cuesAsked)
        assertEquals(3, script.photos)
        assertEquals(3, script.sent.size)
        script.answers.addFirst(Reply.Answer(417, "Mismatch.", mapOf("code" to "signature_mismatch")))
        tap("Take a selfie and check in, with your fingerprint")
        shown("What was signed is not what arrived. Nothing was recorded. Check in again.")
        assertEquals("each tap a new step", 4, script.cuesAsked)
    }

    /** b136 (O47, O48): one `cue_expired`, then a new step and a new photo by themselves: checked in with no second tap. */
    @Test
    fun o47_anExpiredStepIsRenewedByItselfAndTheNewPhotoIsSent() {
        val script = Script(Reply.Answer(417, "Cue expired.", mapOf("code" to "cue_expired")), checkedIn, signing = true)
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown("Checked in at 08:57. Waiting for approval.")
        assertEquals(2, script.cuesAsked)
        assertEquals("a new photo for the new step", 2, script.photos)
        assertEquals(2, script.sent.size)
        absent("The step took too long. Nothing was recorded. Check in again: you get a new step.")
    }

    /** b136 (review 6c, O48): a photo naming an older step, or none, is never signed or sent. */
    @Test
    fun o48_aPhotoWithAnOlderStepOrNoneIsRefused() {
        val script = Script(checkedIn, signing = true)
        script.steppedBy = { ask, done ->
            ask.ask(false) { held ->
                val older = HeldStep(held!!.step, held.askedAtMs, held.gotAtMs)
                done(FaceShot("data:image/jpeg;base64,AAAA", null, held.step.cue, older))
            }
        }
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown(Attendance.STEP_NOT_SEEN)
        script.steppedBy = { ask, done -> ask.ask(false) { done(FaceShot("data:image/jpeg;base64,AAAA", null, Cue.BLINK, null)) } }
        tap("Take a selfie and check in, with your fingerprint")
        shown(Attendance.STEP_NOT_SEEN)
        assertTrue(script.keySigned.isEmpty())
        assertTrue(script.sent.isEmpty())
    }

    /** b136 (review 4): the person's "Again" after failed face checks is not one of the 2 automatic new steps. */
    @Test
    fun o47_thePersonsAgainIsNotCounted() {
        val script = Script(checkedIn, signing = true)
        script.steppedBy = { ask, done ->
            ask.ask(false) { _ ->
                ask.ask(true) { _ -> ask.ask(true) { _ -> ask.ask(true) { _ ->
                    ask.ask(false) { _ -> ask.ask(false) { last -> done(FaceShot("data:image/jpeg;base64,AAAA", null, last!!.step.cue, last)) } }
                } } }
            }
        }
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown("Checked in at 08:57. Waiting for approval.")
        assertEquals(6, script.cuesAsked)
        assertEquals(1, script.sent.size)
    }

    /** b136 (review 4): no new step left after failed face checks: the face's reason is said, not the step's. */
    @Test
    fun o47_closedAfterFailedFaceChecksSaysTheFacesReason() {
        val script = Script(checkedIn, signing = true)
        script.steppedBy = { ask, done ->
            ask.ask(false) { _ ->
                ask.faceFailed("No good live face was seen.")
                ask.ask(false) { _ -> ask.ask(false) { _ -> ask.ask(false) { none -> if (none == null) done(null) } } }
            }
        }
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        // The owner's agreed sentence, whole and exact (#225, 20 Dec); other face reasons keep "<reason> Nothing was sent.".
        reach(compose.onNodeWithText("No good live face was seen. Nothing was sent. Try again in good light, facing the camera.")).assertIsDisplayed()
        assertEquals("Too dark. Nothing was sent.", closedFace("Too dark."))
        absent("The step took too long. Nothing was recorded. Check in again: you get a new step.")
        assertEquals(3, script.cuesAsked)
        assertTrue(script.sent.isEmpty())
    }

    /** b136b: a failed face check, then an accepted photo, then the steps run out: the step's sentence, not the old face reason. */
    @Test
    fun o47_aRunOutAfterAnAcceptedPhotoSaysTheStepsReason() {
        val script = Script(checkedIn, signing = true)
        onFingerprint = { script.steadyNow += 40_000 }
        var first = true
        script.steppedBy = { ask, done ->
            ask.ask(false) { held ->
                if (held == null) done(null)
                else if (first) {
                    first = false
                    ask.faceFailed("No good live face was seen.")
                    ask.ask(true) { again -> done(FaceShot("data:image/jpeg;base64,AAAA", null, again!!.step.cue, again)) }
                } else done(FaceShot("data:image/jpeg;base64,AAAA", null, held.step.cue, held))
            }
        }
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown("The step took too long. Nothing was recorded. Check in again: you get a new step.")
        absent("No good live face was seen. Nothing was sent. Try again in good light, facing the camera.")
        assertEquals(4, script.cuesAsked)
        assertTrue(script.sent.isEmpty())
    }

    /** The server does not answer: My attendance, My team and Faces of the team each have a Back arrow while they read, and it leaves. */
    @Test
    fun aWaitingPageHasABackArrow() {
        val held = CountDownLatch(1)
        val silent = Transport { _, _, _ ->
            held.await(30, TimeUnit.SECONDS)
            Reply.NoConnection("test")
        }
        val server = ServerAttendance(silent, silent, Tracer())
        var page by mutableStateOf(0)
        try {
            compose.setContent {
                ErpTheme(Palettes.LIGHT) {
                    when (page) {
                        0 -> ServerAttendanceScreen(server, sign, onLeave = { left++ }, settings = AppSettings.DEFAULTS)
                        1 -> ServerTeamScreen(server, sign, onLeave = { left++ }, faces = null)
                        else -> FacesScreen(server, everywhere = true, onLeave = { left++ })
                    }
                }
            }
            for ((index, words) in listOf("Reading your attendance.", "Reading your team.", "Reading the workers.").withIndex()) {
                compose.runOnUiThread { page = index }
                compose.waitForIdle()
                compose.onNodeWithText(words).assertIsDisplayed()
                compose.onNodeWithContentDescription("Back").assertIsDisplayed().performClick()
                compose.waitForIdle()
                assertEquals(words, index + 1, left)
            }
        } finally {
            held.countDown()
        }
    }

    /** P349: "Remove my face from this phone" shows its sentence while the removal is not finished, and goes with it. */
    @Test
    fun p349_theRemovalRowSaysWhenItIsNotFinished() {
        val keep = com.example.erp.face.OwnFaceKeep
        try {
            keep.notRemoved.value = com.example.erp.core.OwnFace.NOT_REMOVED_FULL
            compose.setContent { ErpTheme(Palettes.LIGHT) { androidx.compose.foundation.layout.Column { com.example.erp.face.OwnFaceRemove() } } }
            compose.onNodeWithText("Not removed yet. This phone is full. Free some space; the app then removes it by itself.").assertIsDisplayed()
            compose.onNodeWithText("Remove my face from this phone").assertIsDisplayed()
            keep.notRemoved.value = null
            compose.waitForIdle()
            compose.onNodeWithText("Remove my face from this phone").assertDoesNotExist()
        } finally {
            keep.notRemoved.value = null
        }
    }

    /** b136 (O46, O47): the step ran out on the phone during the fingerprint: nothing is sent; a new step and photo, at most twice. */
    @Test
    fun o47_aStepRunOutOnThePhoneIsNeverSent() {
        val script = Script(checkedIn, signing = true)
        // Each fingerprint takes the step's whole time.
        onFingerprint = { script.steadyNow += 40_000 }
        showOwn(script, me)
        tap("Take a selfie and check in, with your fingerprint")
        shown("The step took too long. Nothing was recorded. Check in again: you get a new step.")
        assertTrue("nothing sent with a step run out", script.sent.isEmpty())
        assertEquals(3, script.cuesAsked)
        // The fingerprint quick again: the new step's photo is sent.
        onFingerprint = {}
        tap("Take a selfie and check in, with your fingerprint")
        shown("Checked in at 08:57. Waiting for approval.")
        assertEquals(1, script.sent.size)
    }
}
