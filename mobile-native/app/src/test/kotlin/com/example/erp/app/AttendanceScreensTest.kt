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
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.After
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.CheckInSite
import com.example.erp.core.EntryPage
import com.example.erp.core.Fence
import com.example.erp.core.NoPlace
import com.example.erp.core.OwnEntry
import com.example.erp.core.OwnFacts
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.PlaceRead
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Saver
import com.example.erp.core.SentRecord
import com.example.erp.core.SiteAsset
import com.example.erp.core.SiteShift
import com.example.erp.core.TeamFacts
import com.example.erp.core.TeamSheet
import com.example.erp.core.TeamSite
import com.example.erp.core.TeamWorker
import com.example.erp.core.Tracer
import java.time.LocalDate
import java.time.LocalDateTime
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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
    private val sign: (String, (Boolean, String?) -> Unit) -> Unit = { what, done -> signed += what; done(fingerprintMatches, if (fingerprintMatches) null else "Not recognised. 4 tries left.") }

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
    private val teamSite = TeamSite("SITE-A", "Site A", supervisor = true, approver = false, verifier = false, shifts = listOf(day), shiftNow = "SHIFT-DAY", assets = listOf(SiteAsset("AST-1", "Excavator 1")))
    private val checkedIn = Reply.Answer(200, fields = mapOf("name" to "FAE-1", "state" to "Submitted", "check_in_time" to "2026-11-30 08:57:03", "location_missing" to "false"))
    private val drafted = Reply.Answer(200, fields = mapOf("name" to "FAE-7", "state" to "Draft", "revision" to "1"))

    private class Sent(val method: String, val id: String, val args: Map<String, String?>) {
        val payload: JSONObject get() = JSONObject(args.getValue("payload")!!)
    }

    private inner class Script(vararg replies: Reply) {
        val answers = ArrayDeque(replies.toList())
        val sent = mutableListOf<Sent>()
        var place: PlaceRead = inside
        var photo: String? = "data:image/jpeg;base64,AAAA"
        var photos = 0
        var refreshed = 0
        var settingsOpened = 0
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
            place = { done -> done(place) },
            photo = { _, done -> photos++; done(photo) },
            refresh = { refreshed++ },
            phoneSettings = { settingsOpened++ },
        )
        val entryPages = EntryPages(entry = { name, done -> done(pages[name]) }, photo = { _, done -> done(null) })
    }

    private var ownFacts by mutableStateOf(OwnFacts("EMP-ME", listOf(ownSite), emptyList()))
    private var onScreen by mutableStateOf(true)

    private fun showOwn(script: Script, facts: OwnFacts = ownFacts, settings: AppSettings = AppSettings.DEFAULTS, draft: AttendanceDraft = AttendanceDraft()) {
        ownFacts = facts
        settingsNow = settings
        compose.setContent { ErpTheme(Palettes.LIGHT) { if (onScreen) AttendanceScreen(ownFacts, script.actions, onLeave = { onScreen = false }, draft = draft, settings = settingsNow) } }
    }

    private fun worker(id: String, name: String, state: String = Attendance.NOT_RECORDED, entry: String? = null, capture: Boolean = true, edit: Boolean = false, machine: Boolean = false) =
        TeamWorker(id, name, "Helper", machine, entry, state, if (entry != null) 2 else null, capture, edit)

    private fun team(vararg workers: TeamWorker, site: TeamSite = teamSite, total: Int = workers.size, online: Boolean = true, records: List<SentRecord> = emptyList()) = TeamFacts(
        "EMP-ME", listOf(site), mapOf(site.name to TeamSheet(workers.toList(), total, total > workers.size, today, workers.count { it.state in listOf(Attendance.NOT_RECORDED, "Draft", "Returned") })), records, 0, online,
    )

    private fun showTeam(script: Script, facts: TeamFacts, draft: AttendanceDraft = AttendanceDraft()) {
        compose.setContent { ErpTheme(Palettes.LIGHT) { if (onScreen) TeamScreen(facts, script.actions, script.entryPages, onLeave = { onScreen = false }, draft = draft) } }
    }

    // ---- Helpers, as in the other screen tests.

    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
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
        shown("Counts for 30 Nov 2026.")
        shown("Not checked in yet.")
        shown("Inside the site.")
        shown("This site asks for a selfie with the check-in.")
        checkLayout("$name / own home")
        place("inside")
        shown("About 140 m outside Site A.")
        checkLayout("$name / outside")
        place("outside")
        shown("No location: the phone's location is switched off.")
        shown("You can go on without a location.")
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

        tap("Correct the check-in of 28 Nov 2026")
        heading("Correct your check-in")
        shown("Returned by the approver. Reason: The selfie is too dark.")
        shown("Say what you corrected. Then it can be sent.")
        checkLayout("$name / correct")
        tap("Take a selfie")
        shown("A new selfie was taken and goes along.")
        tap("Do not send")
        heading("My attendance")
        tap("Correct the check-in of 28 Nov 2026")
        back()
        heading("My attendance")

        tap("Take a selfie and check in")
        shown("Checked in at 09:00. With the approver: waiting for approval.")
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
        shown("Marked 1 of 3 for 30 Nov 2026. Sent: 0.")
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
        shown("This site wants a photo of a present worker.")
        tap("Take the worker's photo")
        shown("Photo taken. It goes with the save.")
        checkLayout("$name / mark")
        tap("Absent")
        shown("Add the reason for the absence.")
        checkLayout("$name / mark absent")
        tap("Do not save")
        heading("My team")

        // T12: the returned entry says why, and is corrected without a new photo.
        tap("Worker C")
        shown("Returned to correct. Reason: The photo shows another person. Take it again.")
        tap("Present")
        shown("The entry keeps its photo unless a new one is taken.")
        tap("Do not save")

        // T22: after a save the next worker still to mark opens by itself.
        tap("Worker B")
        tap("Present")
        tap("Take the worker's photo")
        tap("Save as a draft")
        shown("Saved for Worker B as a draft. Not sent yet.")
        heading("Worker A")
        checkLayout("$name / next worker")
        tap("Do not save")
        shown("Marked 2 of 3 for 30 Nov 2026. Sent: 0.")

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
        shown("Worker B: with the approver.")
        checkLayout("$name / sent")
        tap("Back to the team")
        shown("Marked 2 of 3 for 30 Nov 2026. Sent: 1.")

        // A sent entry is opened, not changed.
        tap("Worker B")
        heading("Worker B")
        shown("With the approver.")
        absent("Change this entry")
        if (wide) tap("Close") else back()

        tap("My sent records")
        heading("My sent records")
        shown("reason: Was not on site.")
        checkLayout("$name / records")
        tap("Worker A")
        heading("Worker A")
        shown("Approved.")
        shown("Recorded: 29 Nov 2026, 08:52")
        tap("Show the photo")
        reach(compose.onNodeWithContentDescription("The photo of this entry")).assertIsDisplayed()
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
        shown("Sending. It counts only when the server answers.")
        absent("Checked in")
        cannotBeTapped("heck in")
        compose.runOnIdle { script.held!!() }
        shown("Checked in at 08:57. With the approver: waiting for approval.")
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
        tap("Check in without a location")
        // The office needs no approval, but without a location the approver always decides.
        shown("Checked in at 09:00. With the approver: waiting for approval. No location was recorded, so the approver decides.")
        assertEquals(1, server.myAttendance().first()["location_missing"])
        // The three reasons each have their own words.
        assertEquals(NoPlace.entries.size, NoPlace.entries.map { it.line }.toSet().size)
    }

    @Test
    fun o3_noLocation_everyReasonIsSaidAndThePhonesSettingsAreOffered() {
        val script = Script(checkedIn).apply { place = PlaceRead.Missing(NoPlace.PERMISSION_REFUSED) }
        showOwn(script)
        shown("No location: the app is not allowed to read it.")
        tap("Phone settings for location")
        assertEquals(1, script.settingsOpened)
        script.place = PlaceRead.Missing(NoPlace.NO_FIX)
        tap("Read the place again")
        shown("No location: the phone found none in time.")
        tap("Check in without a location")
        val payload = script.sent.single().payload
        assertEquals(true, payload.get("no_location"))
        assertFalse("no invented numbers", payload.has("latitude") || payload.has("longitude") || payload.has("accuracy_m") || payload.has("gps_captured_at"))
    }

    @Test
    fun o4_aMadeUpLocation_isSentWithItsMarkAndRefusedByTheServer() {
        previewOwn()
        tap("Office")
        place("inside")
        place("outside")
        place("no location")
        shown("Your phone says this location is made up. It is sent with that mark, and the server refuses it.")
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
    fun o8_aShiftOverMidnight_keepsTheDateTheServerGives() {
        previewOwn(at = LocalDateTime.of(2026, 12, 1, 1, 0))
        shown("Night shift, 20:00 to 08:00")
        shown("Counts for 30 Nov 2026.")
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
        val script = Script(*Attendance.CODES.map { Reply.Answer(417, server, mapOf("code" to it)) }.toTypedArray())
        showOwn(script)
        for (code in Attendance.CODES) {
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
        assertEquals(Attendance.CODES.size, script.sent.size)
        assertEquals("a refused request keeps its ID", 1, script.sent.map { it.id }.toSet().size)
    }

    @Test
    fun o10_afterALostAnswer_theRequestIsLockedAndTriedAgainUnderTheSameIdOrDiscarded() {
        val lost = Reply.NoConnection("test")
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
        shown("Discarded on this phone. The first request may already be recorded on the server: check My days before you try again.")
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
        shown("Your check-in was rejected. A rejection is final: the day is not counted. Reason: Photo unclear")
        for (button in listOf("heck in", "heck out", "Correct")) cannotBeTapped(button)
        ownFacts = ownFacts.copy(days = listOf(entry("Archived")))
        compose.waitForIdle()
        shown("The server gave a state this app does not know.")
        for (button in listOf("heck in", "heck out", "Correct")) cannotBeTapped(button)
        ownFacts = ownFacts.copy(days = listOf(entry("Approved", now.plusHours(9))))
        compose.waitForIdle()
        shown("Checked in at 09:00, checked out at 18:00. Present.")
        for (button in listOf("heck in", "heck out", "Correct")) cannotBeTapped(button)
        ownFacts = ownFacts.copy(days = listOf(entry("Returned")))
        compose.waitForIdle()
        tap("Correct and send again")
        heading("Correct your check-in")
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

    @Test
    fun o16_aReturnedCheckIn_isCorrectedWithAReasonAndARejectedOneNever() {
        previewOwn()
        // 27 November was rejected: final.
        cannotBeTapped("27 Nov 2026")
        tap("Correct the check-in of 28 Nov 2026")
        absent("Send again")
        type("Took the selfie in the light")
        tap("Send again")
        shown("Sent again. With the approver: waiting for approval.")
        tap("Back to my attendance")
        cannotBeTapped("28 Nov 2026")
    }

    @Test
    fun o16_aCorrection_sendsTheEntryItsRevisionAndTheReasonAndARefusalKeepsTheForm() {
        val script = Script(Reply.Answer(417, "Only a returned check-in can be corrected.", mapOf("code" to "not_returned")))
        showOwn(script, ownFacts.copy(days = listOf(OwnEntry("FAE-5", "SITE-A", "SHIFT-DAY", today.minusDays(2), "Returned", now.minusDays(2), revision = 4, reviewRemarks = "Too dark"))))
        tap("Correct the check-in of 28 Nov 2026")
        type("Stood at the gate")
        tap("Send again")
        val payload = script.sent.single().payload
        assertEquals(listOf<Any>("self_correct", "FAE-5", 4, "Stood at the gate"), listOf(script.sent.single().method, payload.get("name"), payload.get("revision"), payload.get("remarks")))
        shown("Only a returned check-in can be corrected. This one is no longer returned.")
        absent("Sent again")
        tap("Refresh")
        assertEquals(1, script.refreshed)
    }

    @Test
    fun o17_theResult_isTheServersAnswer_approvedAtOnceAtASiteWithoutApproval() {
        previewOwn()
        tap("Office")
        tap("Check in")
        shown("Checked in at 09:00. Approved.")
        tap("Back to my attendance")
        shown("Checked in at 09:00. Present.")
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
        showOwn(script, OwnFacts(null, emptyList(), emptyList()))
        shown("Your sign-in is not linked to an employee record. Ask HR.")
        cannotBeTapped("heck in")
        ownFacts = OwnFacts("EMP-ME", emptyList(), emptyList())
        compose.waitForIdle()
        shown("Your sign-in has no site to check in at. If your supervisor records your attendance, nothing is needed here.")
        // The sites could not be loaded: said, with a way on.
        ownFacts = OwnFacts("EMP-ME", null, emptyList())
        compose.waitForIdle()
        shown("Your check-in sites could not be loaded.")
        tap("Refresh")
        assertEquals(1, script.refreshed)
    }

    @Test
    fun o20_whenMyDaysCannotBeRead_nothingIsOfferedAndNothingIsClaimed() {
        val script = Script()
        showOwn(script, OwnFacts("EMP-ME", listOf(ownSite), null))
        shown("Your attendance could not be loaded, so nothing can be recorded from here just now.")
        absent("Not checked in yet.")
        cannotBeTapped("heck in")
        shown("Your days could not be loaded.")
        // Another site's entry of today is not this site's.
        ownFacts = OwnFacts("EMP-ME", listOf(ownSite), listOf(OwnEntry("FAE-9", "SITE-B", "SHIFT-DAY", today, "Submitted", now)))
        compose.waitForIdle()
        shown("Not checked in yet.")
    }

    @Test
    fun o21_notAllowedSignedOutAndAServerFailure_eachSayWhatHappened() {
        val script = Script(Reply.Answer(403, "You cannot check in at this site."), Reply.Answer(401), Reply.Answer(500, "Traceback"))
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
            listOf<Any>("SITE-A", "SHIFT-DAY", "EMP-1", "Present", "Not applicable", "by_hand", "data:image/jpeg;base64,AAAA", 17.0, sent.id),
            listOf("site", "shift", "employee", "attendance_status", "work_mode", "chosen_by", "photo", "latitude", "request_id").map { payload.get(it) },
        )
        assertTrue(payload.getString("capture_id") != sent.id)
        assertFalse(payload.has("name") || payload.has("revision") || payload.has("no_location"))
        shown("Saved for Worker One as a draft. Not sent yet.")
    }

    private fun others() = team(
        one, worker("EMP-2", "Worker Two", capture = false), worker("EMP-ME", "Myself"), worker("EMP-4", "Worker Four", "Submitted", entry = null),
        worker("EMP-5", "Worker Five", "Rejected", "FAE-5", edit = true), worker("EMP-6", "Worker Six", "Archived", "FAE-6", edit = true),
    )

    @Test
    fun t2_aWorkerNotOfMyTeam_cannotBeMarkedAndTheServersRefusalIsShown() {
        val script = Script(Reply.Answer(403, "This worker is no longer assigned to you. Refresh your team."))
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
        val script = Script(Reply.Answer(417, "Another supervisor has already recorded this worker for the shift."))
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
    fun t6_presentWithoutAPhoto_isSentOnlyWhereTheSiteWantsNone() {
        val script = Script(drafted)
        showTeam(script, team(one, site = teamSite.copy(photoForPresent = false)))
        tap("Worker One")
        tap("Present")
        shown("A photo is not needed at this site.")
        tap("Save as a draft")
        assertFalse(script.sent.single().payload.has("photo"))
        assertEquals(0, script.photos)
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
        shown("Marked 2 of 501 for 30 Nov 2026. Sent: 499.")
        shown("Only the first 3 of 501 workers are shown here.")
        shown("Send 1 for approval")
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

    @Test
    fun t11_partSentPartRefused_eachSaysWhatHappenedAndARetryKeepsItsRequestIds() {
        val sheet = team(worker("EMP-1", "Worker One", "Draft", "FAE-1", edit = true), worker("EMP-2", "Worker Two", "Draft", "FAE-2", edit = true), worker("EMP-3", "Worker Three", "Draft", "FAE-3", edit = true))
        val sentOk = Reply.Answer(200, fields = mapOf("name" to "FAE-1", "state" to "Submitted"))
        val script = Script(sentOk, Reply.Answer(417, "A photograph is required."), Reply.NoConnection("test"), sentOk, sentOk, sentOk)
        showTeam(script, sheet)
        tap("Send 3 for approval")
        shown("3 entries: Site A, Day shift, 08:00 to 20:00")
        tap("Send with your fingerprint")
        shown("Worker One: with the approver.")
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
    fun t12_aReturnedEntry_isCorrectedWithItsNameAndRevision() {
        val script = Script(drafted)
        showTeam(script, team(worker("EMP-1", "Worker One", "Returned", "FAE-1", edit = true), records = listOf(SentRecord("FAE-1", "EMP-1", "Worker One", "SITE-A", "SHIFT-DAY", today, "Returned", "Photo unclear"))))
        shown("Returned to you to correct.")
        cannotBeTapped("for approval")
        tap("Worker One")
        shown("Returned to correct. Reason: Photo unclear")
        tap("Present")
        tap("Save as a draft")
        val payload = script.sent.single().payload
        assertEquals(listOf<Any>("FAE-1", 2), listOf(payload.get("name"), payload.get("revision")))
        assertFalse("the entry keeps its photo", payload.has("photo"))
    }

    @Test
    fun t13_aRejectedEntry_isFinal() {
        val script = Script()
        script.pages["FAE-5"] = EntryPage("FAE-5", "Worker Five", "SITE-A", "SHIFT-DAY", today, "Present", "Rejected", reviewRemarks = "Was not on site", hasPhoto = false)
        showTeam(script, others())
        shown("Rejected: final. The day is not counted.")
        tap("Worker Five")
        shown("A rejection is final. The day is not counted for this worker, and nothing can be changed here.")
        shown("Was not on site")
        shown("This entry has no photo.")
        for (button in listOf("Correct this entry", "Change this entry", "Save as a draft", "Show the photo")) absent(button)
    }

    @Test
    fun t14_anUnknownState_allowsNothing() {
        showTeam(Script(), others())
        shown("The server gave a state this app does not know.")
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
        val script = Script(Reply.NoConnection("test"), drafted)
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
        shown("Site A has no shift running now, so nobody can be marked. Ask the attendance manager.")
        absent("Worker One")
    }

    @Test
    fun t19_aRecordThatChanged_showsTheServersSentenceAndRefreshes() {
        val script = Script(Reply.Answer(417, "This record changed. Refresh before editing."), drafted)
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
        shown("Nobody on this list matches \"nobody\".")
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
        shown("Which day?")
        // Returned, but not in today's list: the server's fields allow no change from here.
        shown("This entry is not in today's team list, so it cannot be corrected from here.")
        absent("Correct this entry")
        tap("Show the photo")
        shown("The photo could not be loaded.")
        back()
        tap("Worker Two")
        shown("This entry could not be loaded.")
        tap("Back")
        heading("My sent records")
    }
}
