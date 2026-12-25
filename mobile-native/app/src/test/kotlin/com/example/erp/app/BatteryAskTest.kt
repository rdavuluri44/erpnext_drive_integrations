package com.example.erp.app

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.provider.Settings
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
import androidx.test.core.app.ApplicationProvider
import com.example.erp.core.Maker
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** P334: Android's battery question, then the maker's card, in the real frame and Cockpit, wired as MainActivity wires them. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class BatteryAskTest {
    @get:Rule
    val compose = createComposeRule()

    private val app = ApplicationProvider.getApplicationContext<Context>()
    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val none = Transport { _, _, _ -> Reply.NoConnection("test") }

    /** Every page the phone was asked to open; [refuses]: it opens none. */
    private val opened = mutableListOf<Intent>()
    private var refuses = false
    private lateinit var battery: BatteryAsk
    private var alerts by mutableStateOf(AlertsView(connected = true))
    private var goTo by mutableStateOf<Place?>(null)

    private fun open(pages: List<Intent>): Boolean {
        val ok = AlertCenter.openFirst(pages) { if (refuses) throw ActivityNotFoundException() else opened += it }
        alerts = alerts.copy(noPage = if (ok) null else Fix.BATTERY)
        return ok
    }

    private fun show(maker: Maker, palette: Palette = Palettes.LIGHT, free: Boolean = false, checkInOver: Place? = null) {
        battery = BatteryAsk(app)
        alerts = alerts.copy(maker = maker, batteryFree = free)
        goTo = checkInOver
        val attendance = ServerAttendance(none, none, Tracer())
        compose.setContent {
            ErpTheme(palette) {
                AppFrame(
                    FrameState(palette, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, alerts = alerts, battery = battery.step(alerts), attendance = attendance),
                    { _, done -> done(true, null) },
                    AlertActions({}, {}, {}, {}, { false }, {}, askBattery = { battery.ask { open(batteryQuestion(app.packageName)) } }, batteryCard = { page -> battery.card(!page || open(batteryPages(app.packageName))) }),
                    {}, {}, {}, goTo = goTo, goTool = if (goTo != null) Tool.ATTENDANCE else null, onWent = { goTo = null },
                )
            }
        }
        compose.waitForIdle()
    }

    private fun count(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().size
    private fun waitFor(text: String) = compose.waitUntil(30_000) { count(text) > 0 }
    private fun tap(label: String) = compose.onNode(hasText(label) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()

    /** Android's question was answered and the app is in front again; [allowed]: with "Allow". */
    private fun answered(allowed: Boolean) = compose.runOnIdle { alerts = alerts.copy(batteryFree = allowed); battery.back() }

    @Test
    fun aXiaomiIsAskedByAndroidOnceAndGetsTheCardAlsoAfterAllow() {
        show(Maker.XIAOMI)
        waitFor(LINE)
        assertEquals("never both", 0, count(TITLE))
        tap("OK")
        assertEquals(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, opened.single().action)
        assertEquals("package:${app.packageName}", opened.single().dataString)
        // Android's own pop-up is in front: neither the line nor the card is drawn under it.
        compose.waitForIdle()
        assertEquals(0, count(LINE) + count(TITLE))
        answered(allowed = true)
        waitFor(TITLE)
        for (text in listOf("This phone may stop the app to save battery, and then you can miss alerts for approvals.", "1. Settings, Apps, Manage apps, this app: switch Autostart on.", "Open this app's settings", "Not now")) compose.onNodeWithText(text).performScrollTo().assertIsDisplayed()
        tap("Not now")
        compose.waitForIdle()
        assertEquals(0, count(TITLE))
        assertEquals("the next start asks nothing", null, BatteryAsk(app).step(alerts.copy(batteryFree = false)))
        assertEquals(1, opened.size)
    }

    @Test
    fun aSamsungIsAskedByAndroidAndNeverSeesTheCard() {
        show(Maker.SAMSUNG)
        waitFor(LINE)
        tap("OK")
        answered(allowed = false)
        compose.waitForIdle()
        assertEquals(0, count(LINE) + count(TITLE))
        assertEquals(null, BatteryAsk(app).step(alerts))
    }

    @Test
    fun theCardsButtonOpensTheAppsPageAndThatSettlesItUnlessNoPageOpened() {
        show(Maker.VIVO, free = true)
        waitFor(TITLE)
        refuses = true
        tap("Open this app's settings")
        waitFor("This phone did not open a settings page. Open Settings, then Apps, then this app, by hand.")
        assertEquals("the card stays with the note", 1, count(TITLE))
        refuses = false
        tap("Open this app's settings")
        compose.waitForIdle()
        assertEquals(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, opened.single().action)
        assertEquals(0, count(TITLE))
        assertEquals(null, BatteryAsk(app).step(alerts))
    }

    /** No pop-up on this phone: the settings page opens in its place, and Android's question is not tried again. */
    @Test
    fun withoutAndroidsQuestionTheSettingsPageOpens() {
        battery = BatteryAsk(app)
        battery.ask {
            AlertCenter.openFirst(batteryQuestion(app.packageName)) { if (it.action == Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS) throw ActivityNotFoundException() else opened += it }
        }
        assertEquals(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, opened.single().action)
        assertEquals(null, BatteryAsk(app).step(AlertsView(maker = Maker.SAMSUNG)))
    }

    @Test
    fun neitherComesOverMyAttendance() = neitherOverTheCheckInOver(Place.MORE)

    /** My attendance opened from a Cockpit card is drawn over Cockpit's own place. */
    @Test
    fun neitherComesOverMyAttendanceOpenedFromCockpit() = neitherOverTheCheckInOver(Place.COCKPIT)

    private fun neitherOverTheCheckInOver(place: Place) {
        show(Maker.OPPO, checkInOver = place)
        compose.waitUntil(30_000) { goTo == null }
        compose.waitForIdle()
        assertEquals("over My attendance", 0, count(LINE) + count(TITLE))
        compose.onNode(hasText(Place.COCKPIT.label) and isSelectable()).performClick()
        // The bar opens Cockpit itself: now it is asked.
        waitFor(LINE)
    }

    @Test @Config(fontScale = 2.0f, qualifiers = "w360dp-h640dp") fun atDoubleFontSize() = layout(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f, qualifiers = "w360dp-h640dp") fun outdoorAtDoubleFontSize() = layout(Palettes.OUTDOOR)

    private fun layout(palette: Palette) {
        show(Maker.OPPO, palette)
        waitFor(LINE)
        compose.onNodeWithText(LINE).assertIsDisplayed()
        tall("OK")
        tap("OK")
        answered(allowed = true)
        waitFor(TITLE)
        for (label in listOf("Open this app's settings", "Not now")) tall(label)
        val root = compose.onRoot().fetchSemanticsNode()
        for (node in compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text)).fetchSemanticsNodes()) {
            assertTrue("${node.config[SemanticsProperties.Text]} runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= root.size.width + 1)
        }
    }

    private fun tall(label: String) {
        val node = compose.onNode(hasText(label) and SemanticsMatcher.keyIsDefined(SemanticsActions.OnClick)).also { runCatching { it.performScrollTo() } }.assertIsDisplayed().fetchSemanticsNode()
        assertTrue("$label is ${node.size.height} px tall", node.size.height >= with(node.layoutInfo.density) { 48.dp.toPx() } - 1)
    }

    private companion object {
        const val LINE = "Allow the app to run in the background, so approval alerts and check-ins arrive."
        const val TITLE = "Battery setting for alerts"
    }
}
