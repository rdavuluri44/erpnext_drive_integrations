package com.example.erp.app

import android.Manifest
import android.app.Application
import android.app.NotificationManager
import android.media.AudioManager
import androidx.activity.OnBackPressedDispatcher
import androidx.activity.compose.LocalOnBackPressedDispatcherOwner
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import com.example.erp.core.BatteryStep
import com.example.erp.core.Maker
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Screen
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * P382, the table the owner agreed on 24 December 2026: the app's own page about alerts, the phone's question and
 * Cockpit's line, in the real frame, with what this (pretend) phone itself says about its alerts, wired as MainActivity
 * wires them ([SigningOutTest.p382_theAppAsksForAlertsAndSaysWhileTheyAreOff] runs MainActivity's own wiring).
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AlertAskTest {
    @get:Rule
    val compose = createComposeRule()

    private val app: Application = RuntimeEnvironment.getApplication()
    private val manager = app.getSystemService(NotificationManager::class.java)
    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val none = Transport { _, _, _ -> Reply.NoConnection("test") }
    private val ask = AlertAsk(app)
    private val battery = BatteryAsk(app)

    /** How often the phone's own question was opened, and every other repair the person asked for. */
    private var questions = 0
    private val fixes = mutableListOf<Fix>()
    private var maker = Maker.SAMSUNG
    private var batteryFree = true
    private var alerts by mutableStateOf(AlertsView())
    private var goTo by mutableStateOf<Place?>(null)
    private var line by mutableStateOf<String?>(null)
    private var backs: OnBackPressedDispatcher? = null

    @Before
    fun aPhoneWithoutAlerts() {
        allow(false)
        AlertCenter.prepare(app)
        read()
    }

    private fun allow(yes: Boolean) = shadowOf(app).run { if (yes) grantPermissions(Manifest.permission.POST_NOTIFICATIONS) else denyPermissions(Manifest.permission.POST_NOTIFICATIONS) }

    /** MainActivity's reading, from the phone itself. */
    private fun read(noPage: Fix? = null) {
        val blocked = AlertCenter.blocked(app)
        alerts = AlertsView(
            blocked = blocked?.first, fix = ask.fix(blocked?.second), connected = true, maker = maker, batteryFree = batteryFree, noPage = noPage,
            allowed = AlertCenter.allowed(app), approvalsSilent = AlertCenter.approvalsSilent(app),
        )
    }

    private fun show(palette: Palette = Palettes.LIGHT, checkInOver: Place? = null, screens: Set<Screen>? = null) {
        goTo = checkInOver
        val attendance = ServerAttendance(none, none, Tracer())
        compose.setContent {
            backs = LocalOnBackPressedDispatcherOwner.current?.onBackPressedDispatcher
            ErpTheme(palette) {
                AppFrame(
                    FrameState(
                        palette, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, alerts = alerts, attendance = attendance, screens = screens,
                        battery = if (ask.inFront) null else battery.step(alerts), askAlerts = ask.pageDue(alerts),
                    ),
                    { _, done -> done(true, null) },
                    AlertActions(
                        { fix -> if (fix == Fix.ALLOW) ask.button { questions++ } else fixes += fix }, {}, {}, {}, { false }, {},
                        askBattery = { battery.ask { false } }, batteryCard = { battery.card(true) }, askAlerts = { allow -> ask.page(allow) { questions++ } },
                    ),
                    {}, {}, {}, goTo = goTo, goTool = if (goTo != null) Tool.ATTENDANCE else null, onWent = { goTo = null },
                    line = line, onLine = { line = null },
                )
            }
        }
        compose.waitForIdle()
    }

    /** The phone's question closed; [allowed] null: dismissed, which for the phone is no answer. */
    private fun answered(allowed: Boolean?) = compose.runOnIdle { if (allowed != null) allow(allowed); ask.back(); read() }

    private fun count(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().size
    private fun waitFor(text: String) = compose.waitUntil(30_000) { count(text) > 0 }
    private fun tap(label: String) = compose.onNode(hasText(label) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
    private fun gone(text: String) { compose.waitForIdle(); assertEquals(text, 0, count(text)) }

    @Test
    fun firstSignInOurPageThenThePhonesQuestionOnce() {
        show()
        for (text in listOf(TITLE, WHY, "Next, the phone asks you. Tap Allow.", "Allow alerts", "Not now")) compose.onNodeWithText(text).assertIsDisplayed()
        assertEquals("nothing of the app beside it", 0, count(Place.COCKPIT.label))
        assertEquals("the page asks nothing by itself", 0, questions)
        tap("Allow alerts")
        gone(TITLE)
        assertEquals(1, questions)
        // Every later opening, also of another person on this phone: kept per install.
        assertFalse(AlertAsk(app).pageDue(alerts))
    }

    /** An approval arrives while the page is open: its line waits for the page to close, then stays its full 15 seconds, and goes. */
    @Test
    fun anArrivingAlertsLineWaitsForThePageAndThenGoes() {
        show()
        compose.mainClock.autoAdvance = false
        compose.runOnUiThread { line = ARRIVED }
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(60_000)
        compose.waitForIdle()
        assertEquals("the page is still open", 1, count(TITLE))
        assertEquals("not drawn over it", 0, count(ARRIVED))
        compose.mainClock.autoAdvance = true
        tap("Not now")
        compose.waitForIdle()
        compose.mainClock.autoAdvance = false
        compose.mainClock.advanceTimeBy(500)
        compose.waitForIdle()
        assertEquals(0, count(TITLE))
        assertEquals("shown once the page is closed", 1, count(ARRIVED))
        compose.mainClock.advanceTimeBy(13_000)
        compose.waitForIdle()
        assertEquals("its full time", 1, count(ARRIVED))
        compose.mainClock.advanceTimeBy(3_000)
        compose.waitForIdle()
        assertEquals("it does not stay for ever", 0, count(ARRIVED))
        assertNull(line)
        compose.mainClock.autoAdvance = true
    }

    @Test
    fun answeredYesThePageIsGoneAndNothingMoreIsSaid() {
        show()
        tap("Allow alerts")
        answered(allowed = true)
        waitFor(Place.COCKPIT.label)
        gone(TITLE)
        gone(OFF)
        gone(OFF_PAGE)
    }

    @Test
    fun answeredNoCockpitSaysItAndTheButtonAsksOneMoreTimeThenOpensTheSetting() {
        show()
        tap("Allow alerts")
        answered(allowed = false)
        waitFor(OFF)
        compose.onNodeWithText("!").assertIsDisplayed() // the warning's own mark, never colour alone
        tap("Allow alerts")
        assertEquals("the person asked for it", 2, questions)
        answered(allowed = false)
        waitFor(OFF_PAGE)
        gone(OFF)
        gone("Allow alerts")
        tap("Open the phone's setting")
        assertEquals(listOf(Fix.APP_SETTING), fixes)
        assertEquals("never a third time", 2, questions)
        assertEquals("nor after the next start", Fix.APP_SETTING, AlertAsk(app).fix(Fix.ALLOW))
        // Switched on there: the line goes by itself at the return.
        answered(allowed = true)
        gone(OFF_PAGE)
    }

    /** Dismissed, or already refused for good (the phone then answers without showing anything): our app goes on as after "no". */
    @Test
    fun aDismissedQuestionIsAsAfterNo() {
        show()
        tap("Allow alerts")
        answered(allowed = null)
        waitFor(OFF)
        gone(TITLE)
        assertEquals(1, questions)
        assertEquals("the phone can still show its question", Fix.ALLOW, AlertAsk(app).fix(Fix.ALLOW))
    }

    @Test
    fun notNowDoesNotUseThePhonesQuestionUp() {
        show()
        tap("Not now")
        waitFor(OFF)
        assertEquals(0, questions)
        assertFalse(AlertAsk(app).pageDue(alerts))
        assertEquals(Fix.ALLOW, AlertAsk(app).fix(Fix.ALLOW))
    }

    @Test
    fun backIsNotNow() {
        show()
        compose.runOnIdle { backs!!.onBackPressed() }
        waitFor(OFF)
        gone(TITLE)
        assertEquals(0, questions)
        assertFalse(AlertAsk(app).pageDue(alerts))
    }

    /** The app closed while the page was open: not answered, so it comes again; the app installed again starts anew too. */
    @Test
    fun anUnansweredPageComesAgainAndSoDoesANewInstall() {
        show()
        assertEquals(1, count(TITLE))
        assertTrue(AlertAsk(app).pageDue(alerts))
        tap("Not now")
        compose.waitForIdle()
        assertFalse(AlertAsk(app).pageDue(alerts))
        displaySettings(app).edit().clear().commit() // the removed app's own files
        assertTrue(AlertAsk(app).pageDue(alerts))
    }

    @Test
    fun alertsAllowedAlreadyNoPageAndNoLine() {
        allow(true)
        read()
        show()
        waitFor(Place.COCKPIT.label)
        gone(TITLE)
        assertNull(alertLine(alerts))
    }

    /** Android 12 and older has no such question: never the page; switched off for the app: the line with the setting. */
    @Test
    @Config(sdk = [29])
    fun android12OrOlderHasNoPageAndTheLineLeadsToTheSetting() {
        assertFalse(ask.pageDue(alerts))
        assertNull(alertLine(alerts))
        shadowOf(manager).setNotificationsEnabled(false)
        read()
        assertFalse(ask.pageDue(alerts))
        assertEquals(OFF_PAGE to Fix.APP_SETTING, alertLine(alerts))
    }

    @Test
    fun neverOverMyAttendance() = waitsForTheFirstPage(Place.MORE)

    /** My attendance opened from a Cockpit card is drawn over Cockpit's own place. */
    @Test
    fun neverOverMyAttendanceOpenedFromCockpit() = waitsForTheFirstPage(Place.COCKPIT)

    private fun waitsForTheFirstPage(place: Place) {
        show(checkInOver = place)
        compose.waitUntil(30_000) { goTo == null }
        gone(TITLE)
        compose.onNode(hasText(Place.COCKPIT.label) and isSelectable()).performClick()
        waitFor(TITLE)
    }

    /** Asked already by the button, before the page had its turn (Alerts under More): the page has nothing left to ask. */
    @Test
    fun thePageNeverAsksAgainAfterTheButton() {
        ask.button { questions++ }
        assertFalse(ask.pageDue(alerts))
        assertFalse(AlertAsk(app).pageDue(alerts))
    }

    @Test
    fun alertsFirstThenTheBatteryNeverBothAtOnce() {
        batteryFree = false
        read()
        assertEquals("the battery question is due as well", BatteryStep.ASK, battery.step(alerts))
        show()
        assertEquals(1, count(TITLE))
        gone(BATTERY_LINE)
        tap("Allow alerts")
        gone(BATTERY_LINE) // the phone's question is in front
        answered(allowed = false)
        waitFor(BATTERY_LINE)
        gone(TITLE)
    }

    /** One place on Cockpit: the alerts line wins; the battery card waits, is not counted as shown, and comes after the repair. */
    @Test
    fun theAlertsLineWinsOverTheBatteryCardWhichComesAfterTheRepair() {
        maker = Maker.XIAOMI
        ask.page(false) {}
        read()
        show()
        waitFor(OFF)
        gone("Battery setting for alerts")
        answered(allowed = true)
        waitFor("Battery setting for alerts")
        gone(OFF)
    }

    /** The kind itself, in the phone's own settings: switched off, set to silent, and its sound taken away. */
    @Test
    fun theRingingKindSwitchedOffOrSilentHasItsOwnLine() {
        allow(true)
        read()
        show()
        waitFor(Place.COCKPIT.label)
        fun kind(change: android.app.NotificationChannel.() -> Unit) = compose.runOnIdle { manager.getNotificationChannel(AlertKind.APPROVALS.id).change(); read() }
        kind { importance = NotificationManager.IMPORTANCE_NONE }
        waitFor("Approvals cannot ring on this phone: \"Approvals: ringing\" is switched off. Switch it on in the page that opens.")
        tap("Open the phone's setting")
        kind { importance = NotificationManager.IMPORTANCE_LOW }
        waitFor(SILENT)
        tap("Open the phone's setting")
        assertEquals(listOf(Fix.KIND_SETTING, Fix.KIND_SETTING), fixes)
        kind { importance = NotificationManager.IMPORTANCE_DEFAULT } // no pop-up on the screen, but it still sounds
        gone(SILENT)
        val sound = manager.getNotificationChannel(AlertKind.APPROVALS.id).sound
        kind { importance = NotificationManager.IMPORTANCE_HIGH; setSound(null, null) }
        waitFor(SILENT)
        kind { setSound(sound, null) }
        gone(SILENT)
    }

    @Test
    fun thePhonesOwnSilentAndDoNotDisturbSayNothing() {
        allow(true)
        app.getSystemService(AudioManager::class.java).ringerMode = AudioManager.RINGER_MODE_SILENT
        manager.setInterruptionFilter(NotificationManager.INTERRUPTION_FILTER_NONE)
        read()
        assertNull(alertLine(alerts))
    }

    @Test
    fun aPhoneThatOpensNoSettingsPageSaysSoUnderTheLine() {
        ask.button {}
        read(noPage = Fix.APP_SETTING)
        show()
        waitFor(OFF_PAGE)
        compose.onNodeWithText("This phone did not open a settings page. Open Settings, then Apps, then this app, by hand.").performScrollTo().assertIsDisplayed()
    }

    /** The known limit: the line is Cockpit's; the Alerts page still says it. */
    @Test
    fun withoutCockpitThereIsNoLineAndTheAlertsPageStillSaysIt() {
        ask.page(false) {}
        show(screens = setOf(Screen.TASKS, Screen.MORE, Screen.ALERTS))
        waitFor(Place.MORE.label)
        gone(OFF)
        compose.onNode(hasText(Place.MORE.label) and isSelectable()).performClick()
        compose.onAllNodes(hasText("Alerts") and hasClickAction())[0].performScrollTo().performClick()
        waitFor("Alerts are blocked: the phone has not been allowed to show this app's alerts.")
        tap("Allow alerts")
        assertEquals("the same one more time", 1, questions)
        assertEquals(Fix.APP_SETTING, ask.fix(Fix.ALLOW))
    }

    @Test @Config(qualifiers = "w1100dp-h800dp")
    fun onATabletTheSameWordsAsWideAsCockpitsTopPart() {
        show()
        for (text in listOf(TITLE, WHY, "Allow alerts", "Not now")) narrow(text)
        tap("Not now")
        waitFor(OFF)
        narrow(OFF)
        narrow("Allow alerts")
    }

    private fun narrow(text: String) {
        val node = compose.onNodeWithText(text).fetchSemanticsNode()
        assertTrue("$text: ${node.boundsInRoot}", node.size.width <= with(node.layoutInfo.density) { 640.dp.toPx() } + 1)
    }

    @Test @Config(fontScale = 2.0f, qualifiers = "w360dp-h640dp") fun atDoubleFontSize() = layout(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f, qualifiers = "w360dp-h640dp") fun outdoorAtDoubleFontSize() = layout(Palettes.OUTDOOR)

    private fun layout(palette: Palette) {
        show(palette)
        for (label in listOf("Allow alerts", "Not now")) tall(label)
        inside()
        tap("Not now")
        waitFor(OFF)
        tall("Allow alerts")
        inside()
    }

    private fun inside() {
        val root = compose.onRoot().fetchSemanticsNode()
        for (node in compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text)).fetchSemanticsNodes()) {
            assertTrue("${node.config[SemanticsProperties.Text]} runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= root.size.width + 1)
        }
    }

    private fun tall(label: String) {
        val node = compose.onNode(hasText(label) and SemanticsMatcher.keyIsDefined(SemanticsActions.OnClick)).performScrollTo().assertIsDisplayed().fetchSemanticsNode()
        assertTrue("$label is ${node.size.height} px tall", node.size.height >= with(node.layoutInfo.density) { 48.dp.toPx() } - 1)
    }

    /** The agreed sentences, written out here on purpose: a changed word in the app fails. */
    private companion object {
        const val TITLE = "Alerts on this phone"
        const val WHY = "This phone rings when an approval waits for you. It also tells you when an entry comes back or you get a task. Without alerts nothing shows and nothing rings."
        const val OFF = "Alerts are off on this phone. Nothing shows and nothing rings, not even an approval."
        const val OFF_PAGE = "$OFF In the page that opens, switch on alerts for this app."
        const val SILENT = "Approvals cannot ring on this phone: \"Approvals: ringing\" is set to silent. Let it make a sound in the page that opens."
        const val ARRIVED = "An approval's line" // the frame draws what it is given: no sentence of the app
        const val BATTERY_LINE = "Allow the app to run in the background, so approval alerts and check-ins arrive."
    }
}
