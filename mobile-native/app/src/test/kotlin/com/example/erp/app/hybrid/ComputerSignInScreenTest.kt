package com.example.erp.app.hybrid

import android.bluetooth.BluetoothManager
import android.content.pm.PackageManager
import androidx.compose.material3.Text
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.app.AppKey
import com.example.erp.app.ErpTheme
import com.example.erp.app.KeyOutcome
import com.example.erp.core.Asserted
import com.example.erp.core.KeyScope
import com.example.erp.core.Palettes
import com.example.erp.core.hybrid.Answer
import com.example.erp.core.hybrid.Ask
import com.example.erp.core.hybrid.Hybrid
import com.example.erp.core.hybrid.HybridWords
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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

    private fun show(pretend: Pretend, reader: QrReader = reader(code), shown: androidx.compose.runtime.MutableState<Boolean>? = null) =
        compose.setContent { ErpTheme(Palettes.LIGHT) { if (shown == null || shown.value) ComputerSignInScreen(scope, reader, pretend.parts) } }

    @Test
    fun theStepsArePlainAndScanReadsTheCodeThenEachStateShows() {
        val pretend = Pretend()
        show(pretend)
        compose.onNodeWithText(ComputerWords.STEPS).assertIsDisplayed()
        compose.onNodeWithText(ComputerWords.NEAR).assertIsDisplayed()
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
