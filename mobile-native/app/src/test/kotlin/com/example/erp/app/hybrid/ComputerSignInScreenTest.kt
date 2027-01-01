package com.example.erp.app.hybrid

import android.bluetooth.BluetoothManager
import android.content.ClipboardManager
import android.content.pm.PackageManager
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.Text
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.assertHasNoClickAction
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.dp
import com.example.erp.app.AppKey
import com.example.erp.app.ErpTheme
import com.example.erp.app.KeyOutcome
import com.example.erp.core.Asserted
import com.example.erp.core.KeyScope
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.hybrid.Answer
import com.example.erp.core.hybrid.Ask
import com.example.erp.core.hybrid.Hybrid
import com.example.erp.core.hybrid.HybridWords
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * More, "Sign in on a computer", with a pretend reader and a pretend sign-in (no camera, no Bluetooth, no relay): the
 * steps, Bluetooth off, the permission refused, a code read and each state, a refusal and the end, leaving the screen;
 * and the CTAP answer for each way the key's use ends (H11, H13, H19).
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ComputerSignInScreenTest {
    @get:Rule
    val compose = createComposeRule()

    private val scope = KeyScope.of("login.example.org")!!
    private val code = "FIDO:/0123"

    /** A reader that hands back [text] at once, as a camera screen would after a scan. */
    private fun reader(text: String?): QrReader = { onRead -> Text("Reading"); androidx.compose.runtime.LaunchedEffect(Unit) { onRead(text) } }

    private class Pretend(val problem: String? = null, val permission: Boolean = false) {
        var started: String? = null
        var stopped = false
        var report: ((RunState) -> Unit)? = null
        val parts = ComputerParts(
            bluetoothProblem = { problem },
            needsPermission = { permission },
            start = { _, _, text, onState ->
                started = text
                report = onState
                onState(RunState.Connecting)
                ({ stopped = true })
            },
        )
    }

    private fun show(pretend: Pretend, reader: QrReader = reader(code), shown: androidx.compose.runtime.MutableState<Boolean>? = null, name: String? = this.name, palette: Palette = Palettes.LIGHT) =
        compose.setContent { ErpTheme(palette) { if (shown == null || shown.value) ComputerSignInScreen(scope, name, reader, pretend.parts) } }

    private val name = "user.a@example.com"
    private val clipboard get() = RuntimeEnvironment.getApplication().getSystemService(ClipboardManager::class.java)

    private fun noCard() {
        for (words in listOf(name, ComputerWords.NAME_LEAD, ComputerWords.NAME_NEXT, ComputerWords.NAME_UNKNOWN, ComputerWords.COPY)) compose.onNodeWithText(words).assertDoesNotExist()
    }

    /** P383, the agreed words, exactly as in the table (#225, 8033442715). */
    @Test
    fun p383TheWordsAreTheAgreedOnes() {
        assertEquals("On the computer, open the sign-in page and type exactly this name:", ComputerWords.NAME_LEAD)
        assertEquals("Then press \"Log in\" on the computer and go on with the steps below.", ComputerWords.NAME_NEXT)
        assertEquals("This phone has not been told your sign-in name. Ask your admin for it.", ComputerWords.NAME_UNKNOWN)
        assertEquals("Copy", ComputerWords.COPY)
        assertEquals("Copied.", ComputerWords.COPIED)
    }

    /** The card between the title and the steps; "Copy" copies only the name, marked private; Android 13 and newer says so itself. */
    @Test
    fun p383TheNameIsShownFirstAndCopyMarksItPrivate() {
        show(Pretend())
        fun top(words: String) = compose.onNodeWithText(words).fetchSemanticsNode().positionInRoot.y
        val order = listOf(ComputerWords.TITLE, ComputerWords.NAME_LEAD, name, ComputerWords.COPY, ComputerWords.NAME_NEXT, ComputerWords.STEPS).map(::top)
        assertEquals(order.sorted(), order)
        compose.onNodeWithText(ComputerWords.COPY).performScrollTo().assertHeightIsAtLeast(48.dp).performClick()
        compose.waitForIdle()
        val clip = clipboard.primaryClip!!
        assertEquals(1, clip.itemCount)
        assertEquals(name, clip.getItemAt(0).text.toString())
        assertEquals("nothing beside the name", "", clip.description.label.toString())
        assertTrue(clip.description.extras.getBoolean(android.content.ClipDescription.EXTRA_IS_SENSITIVE))
        compose.onNodeWithText(ComputerWords.COPIED).assertDoesNotExist()
    }

    /** Android 12 and older may show nothing by itself: the app's own line, under the button. */
    @Test
    @Config(sdk = [29])
    fun p383OnAnOlderPhoneTheAppSaysCopied() {
        show(Pretend())
        compose.onNodeWithText(ComputerWords.COPIED).assertDoesNotExist()
        compose.onNodeWithText(ComputerWords.COPY).performScrollTo().performClick()
        compose.onNodeWithText(ComputerWords.COPIED).performScrollTo().assertIsDisplayed()
        assertEquals(name, clipboard.primaryClip!!.getItemAt(0).text.toString())
        assertTrue(clipboard.primaryClip!!.description.extras.getBoolean("android.content.extra.IS_SENSITIVE"))
    }

    /**
     * A long press copies nothing, and the name is no text that can be selected: Compose builds a text inside a
     * [SelectionContainer], however far outside it stands, from other parts than a plain one. Both kinds stand beside the
     * name, so the test shows that it sees the difference. The selectable one is not pressed: a real selection opens
     * Android's own magnifier and menu, which the played phone has only in part.
     */
    @Test
    fun p383TheNameIsNoButtonAndALongPressDoesNothing() {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                Column {
                    SelectionContainer { Column { Text("Selectable") } }
                    Text("Plain")
                    ComputerSignInScreen(scope, name, reader(code), Pretend().parts)
                }
            }
        }
        fun parts(text: String) = compose.onNodeWithText(text).fetchSemanticsNode().layoutInfo.getModifierInfo().map { it.modifier.javaClass.name }
        assertNotEquals("this check sees a text that can be selected", parts("Plain"), parts("Selectable"))
        assertEquals("the name cannot be selected", parts("Plain"), parts(name))
        compose.onNodeWithText(name).performScrollTo().assertHasNoClickAction().performTouchInput { longClick() }
        compose.waitForIdle()
        assertNull(clipboard.primaryClip)
        compose.onNodeWithText(name).assertIsDisplayed()
    }

    /** "Copied." is said of the name that was copied: with another name on the card it is gone. */
    @Test
    @Config(sdk = [29])
    fun p383CopiedIsNotSaidOfAnotherName() {
        val shownName = androidx.compose.runtime.mutableStateOf(name)
        compose.setContent { ErpTheme(Palettes.LIGHT) { ComputerSignInScreen(scope, shownName.value, reader(code), Pretend().parts) } }
        compose.onNodeWithText(ComputerWords.COPY).performScrollTo().performClick()
        compose.onNodeWithText(ComputerWords.COPIED).assertExists()
        compose.runOnIdle { shownName.value = "user.b@example.com" }
        compose.onNodeWithText("user.b@example.com").assertExists()
        compose.onNodeWithText(ComputerWords.COPIED).assertDoesNotExist()
    }

    /** Not told yet, or an older server: only the one sentence; the steps and the scan work as before. */
    @Test
    fun p383WithoutANameTheCardSaysWhomToAsk() {
        val pretend = Pretend()
        show(pretend, name = null)
        compose.onNodeWithText(ComputerWords.NAME_UNKNOWN).assertIsDisplayed()
        for (words in listOf(ComputerWords.NAME_LEAD, ComputerWords.NAME_NEXT, ComputerWords.COPY)) compose.onNodeWithText(words).assertDoesNotExist()
        compose.onNodeWithText(ComputerWords.STEPS).assertExists()
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().performClick()
        compose.waitForIdle()
        assertEquals(code, pretend.started)
        noCard()
    }

    /** From the tap on Scan to the end sentence only the state is seen; the card is back when the page is opened again. */
    @Test
    fun p383TheCardIsGoneFromTheScanOnAndBackWhenThePageIsOpenedAgain() {
        val pretend = Pretend()
        val shown = androidx.compose.runtime.mutableStateOf(true)
        var read: ((String?) -> Unit)? = null
        show(pretend, reader = { onRead -> read = onRead; Text("Reading") }, shown = shown)
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().performClick()
        compose.onNodeWithText("Reading").assertIsDisplayed()
        noCard()
        compose.runOnIdle { read!!(code) }
        compose.onNodeWithText(ComputerWords.CONNECTING).assertIsDisplayed()
        noCard()
        for (state in listOf(RunState.Waiting, RunState.Connected, RunState.Fingerprint, RunState.Answered, RunState.Ended(HybridWords.STRANGER, done = false), RunState.Ended(HybridWords.SIGNED, done = true))) {
            compose.runOnIdle { pretend.report!!(state) }
            compose.waitForIdle()
            noCard()
        }
        compose.runOnIdle { shown.value = false }
        compose.waitForIdle()
        compose.runOnIdle { shown.value = true }
        compose.onNodeWithText(name).assertExists()
    }

    /** Bluetooth off: its sentence without the card; "Back" brings the card back. */
    @Test
    fun p383BluetoothOffHidesTheCardUntilBack() {
        show(Pretend(problem = HybridWords.BLUETOOTH_OFF))
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().performClick()
        compose.onNodeWithText(HybridWords.BLUETOOTH_OFF).assertIsDisplayed()
        noCard()
        compose.onNodeWithText(ComputerWords.BACK).performScrollTo().performClick()
        compose.onNodeWithText(name).assertExists()
    }

    /** Where the route is not offered: today's sentence and no card, also with a known name. */
    private fun noCardButSays(sentence: String, on: Boolean) {
        HybridRoute.ON = on
        try {
            compose.setContent { ErpTheme(Palettes.LIGHT) { ComputerScreen(scope, name) } }
            compose.onNodeWithText(sentence).assertIsDisplayed()
            noCard()
        } finally {
            HybridRoute.ON = false
        }
    }

    @Test fun p383NoCardInABuildWithoutTheComputerSignIn() = noCardButSays(com.example.erp.app.COMPUTER_LATER, on = false)

    @Test @Config(qualifiers = "sw600dp-w600dp-h960dp") fun p383NoCardOnATablet() = noCardButSays(ComputerWords.TABLET, on = true)

    @Test
    fun p383NoCardOnAPhoneThatCannotSendOverBluetooth() {
        shadowOf(RuntimeEnvironment.getApplication().packageManager).setSystemFeature(PackageManager.FEATURE_BLUETOOTH_LE, false)
        noCardButSays(HybridWords.NO_BLUETOOTH, on = true)
    }

    @Test @Config(qualifiers = "w320dp-h640dp") fun p383ALongNameIsWhole() = longNameIsWhole(Palettes.LIGHT)

    @Test @Config(qualifiers = "w320dp-h640dp", fontScale = 2.0f) fun p383ALongNameIsWholeAtDoubleFontSize() = longNameIsWhole(Palettes.LIGHT)

    @Test @Config(qualifiers = "w320dp-h640dp", fontScale = 2.0f) fun p383ALongNameIsWholeOutdoorAtDoubleFontSize() = longNameIsWhole(Palettes.OUTDOOR)

    /** The longest name the server keeps (150 characters), in one word: every letter there, nothing cut, the buttons still reached. */
    private fun longNameIsWhole(palette: Palette) {
        val long = "user." + "abcdefghij".repeat(13) + "abc@example.com"
        assertEquals(150, long.length)
        show(Pretend(), name = long, palette = palette)
        val laid = mutableListOf<TextLayoutResult>()
        compose.onNodeWithText(long).performScrollTo().fetchSemanticsNode().config[SemanticsActions.GetTextLayoutResult].action!!(laid)
        val text = laid.single()
        val last = text.lineCount - 1
        assertTrue("one line only", last > 0)
        assertEquals(long.length, text.getLineEnd(last))
        assertTrue((0..last).none { text.isLineEllipsized(it) || text.getLineRight(it) > text.size.width + 1 } && text.size.height >= text.getLineBottom(last) - 1)
        for (words in listOf(ComputerWords.COPY, ComputerWords.NAME_NEXT, ComputerWords.SCAN)) compose.onNodeWithText(words).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun theStepsArePlainAndScanReadsTheCodeThenEachStateShows() {
        val pretend = Pretend()
        show(pretend)
        compose.onNodeWithText(ComputerWords.STEPS).performScrollTo().assertIsDisplayed()
        compose.onNodeWithText(ComputerWords.NEAR).performScrollTo().assertIsDisplayed()
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().performClick()
        compose.waitForIdle()
        assertEquals(code, pretend.started)
        compose.onNodeWithText(ComputerWords.CONNECTING).assertIsDisplayed()
        for ((state, words) in listOf(RunState.Waiting to ComputerWords.WAITING, RunState.Connected to ComputerWords.CONNECTED, RunState.Fingerprint to ComputerWords.FINGERPRINT, RunState.Answered to ComputerWords.ANSWERED)) {
            compose.runOnIdle { pretend.report!!(state) }
            compose.onNodeWithText(words).assertIsDisplayed()
        }
        compose.runOnIdle { pretend.report!!(RunState.Ended(HybridWords.SIGNED, done = true)) }
        compose.onNodeWithText(HybridWords.SIGNED).assertIsDisplayed()
        compose.onNodeWithText(ComputerWords.AGAIN).assertIsDisplayed()
    }

    @Test
    fun aRefusalIsSaidInPlainWordsAndANewCodeCanBeScanned() {
        val pretend = Pretend()
        show(pretend)
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().performClick()
        compose.runOnIdle { pretend.report!!(RunState.Ended(HybridWords.STRANGER, done = false)) }
        compose.onNodeWithText(HybridWords.STRANGER).assertIsDisplayed()
        compose.onNodeWithText(ComputerWords.AGAIN).performScrollTo().performClick()
        compose.waitForIdle()
        compose.onNodeWithText(ComputerWords.CONNECTING).assertIsDisplayed() // read and started again
    }

    @Test
    fun bluetoothOffIsSaidBeforeTheCameraWithTheWayToTheSettings() {
        val pretend = Pretend(problem = HybridWords.BLUETOOTH_OFF)
        show(pretend, reader = { Text("Reading") ; error("the reader must not open") })
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().performClick()
        compose.onNodeWithText(HybridWords.BLUETOOTH_OFF).assertIsDisplayed()
        compose.onNodeWithText(ComputerWords.BLUETOOTH_SETTINGS).assertIsDisplayed()
        compose.onNodeWithText(ComputerWords.BACK).performScrollTo().performClick()
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().assertIsDisplayed()
        assertNull(pretend.started)
    }

    @Test
    fun aPhoneWithoutBluetoothAdvertisingHasNoFix() {
        val pretend = Pretend(problem = HybridWords.NO_BLUETOOTH)
        show(pretend)
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().performClick()
        compose.onNodeWithText(HybridWords.NO_BLUETOOTH).assertIsDisplayed()
        assertTrue(compose.onAllNodes(androidx.compose.ui.test.hasText(ComputerWords.BLUETOOTH_SETTINGS)).fetchSemanticsNodes().isEmpty())
    }

    @Test
    fun theReaderGivenUpStartsNothing() {
        val pretend = Pretend()
        show(pretend, reader = reader(null))
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().performClick()
        compose.waitForIdle()
        assertNull(pretend.started)
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun leavingTheScreenEndsTheSignIn() {
        val pretend = Pretend()
        val shown = androidx.compose.runtime.mutableStateOf(true)
        show(pretend, shown = shown)
        compose.onNodeWithText(ComputerWords.SCAN).performScrollTo().performClick()
        compose.waitForIdle()
        assertFalse(pretend.stopped)
        compose.runOnIdle { shown.value = false }
        compose.waitForIdle()
        assertTrue(pretend.stopped)
    }

    /**
     * Where the route is offered (2.74): a build with the reader and a sign-in host, on a phone that can send Bluetooth
     * adverts. Bluetooth switched off is no reason (the screen says how to switch it on); no sign-in host, a tablet
     * (K15c) or no Bluetooth LE advertising each have their sentence, which the Cockpit's QR button shows.
     */
    @Test
    fun theRouteIsOfferedOnAPhoneThatCanAdvertiseAndNeverOnATablet() {
        val app = RuntimeEnvironment.getApplication()
        // Switched off until the live test with real Chrome passes (b66): offered nowhere, whatever the phone.
        assertEquals(com.example.erp.app.COMPUTER_LATER, HybridRoute.why(app, scope))
        HybridRoute.ON = true
        try {
            offeredWhereThePhoneCan(app)
        } finally {
            HybridRoute.ON = false
        }
    }

    private fun offeredWhereThePhoneCan(app: android.app.Application) {
        assertNotNull("the reader is in every build", HybridRoute.reader)
        assertEquals(com.example.erp.app.COMPUTER_LATER, HybridRoute.why(app, scope = null))
        // No Bluetooth LE on this phone.
        shadowOf(app.packageManager).setSystemFeature(PackageManager.FEATURE_BLUETOOTH_LE, false)
        assertEquals(HybridWords.NO_BLUETOOTH, HybridRoute.why(app, scope))
        // Bluetooth LE, switched off: offered (the screen asks to switch it on); switched on with adverts: offered.
        shadowOf(app.packageManager).setSystemFeature(PackageManager.FEATURE_BLUETOOTH_LE, true)
        val adapter = app.getSystemService(BluetoothManager::class.java).adapter
        shadowOf(adapter).setEnabled(false)
        assertNull(HybridRoute.why(app, scope))
        shadowOf(adapter).setEnabled(true)
        assertNull(HybridRoute.why(app, scope))
        // A tablet (smallest side 600 dp): refused before anything else of the phone.
        RuntimeEnvironment.setQualifiers("sw600dp")
        assertEquals(ComputerWords.TABLET, HybridRoute.why(app, scope))
        assertEquals("no sign-in host says that first", com.example.erp.app.COMPUTER_LATER, HybridRoute.why(app, scope = null))
    }

    @Test
    fun eachWayTheKeyEndsHasItsCtapStatus() {
        val asserted = Asserted(ByteArray(16), null, ByteArray(37), byteArrayOf(1), byteArrayOf(2))
        assertTrue(answerOf(KeyOutcome.Done(asserted)) is Answer.Signed)
        for ((outcome, status, sentence) in listOf(
            Triple(KeyOutcome.Cancelled, Hybrid.STATUS_OPERATION_DENIED, HybridWords.CANCELLED),
            Triple(KeyOutcome.Gone, Hybrid.STATUS_NO_CREDENTIALS, HybridWords.NO_KEY),
            Triple(KeyOutcome.NotNamed, Hybrid.STATUS_NO_CREDENTIALS, com.example.erp.app.SignupDesk.NOT_NAMED),
            // Outcomes of making a key: never reached (no key is made on this route, H11), refused as a fault if ever.
            Triple(KeyOutcome.AlreadyRegistered, Hybrid.STATUS_OPERATION_DENIED, HybridWords.FAULT),
            Triple(KeyOutcome.NotSupported, Hybrid.STATUS_OPERATION_DENIED, HybridWords.FAULT),
            Triple(KeyOutcome.Trouble(AppKey.CHIP), Hybrid.STATUS_OPERATION_DENIED, AppKey.CHIP),
            Triple(KeyOutcome.Trouble(AppKey.WRONG_SERVICE), Hybrid.STATUS_NO_CREDENTIALS, HybridWords.NOT_OUR_SITE),
        )) {
            val refused = answerOf(outcome) as Answer.Refused
            assertEquals(status, refused.status)
            assertEquals(sentence, refused.sentence)
        }
    }

    @Test
    fun eachAskBecomesTheKeysOwnRequestOnlyForThisSite() {
        val request = requestOf(scope, Ask.Sign("login.example.org", ByteArray(32) { 1 }, emptyList()))!!
        assertNull(request.clientData.json) // the computer's browser wrote the client data; the app invents none
        assertNull(requestOf(scope, Ask.Sign("example.org", ByteArray(32), emptyList())))
    }
}
