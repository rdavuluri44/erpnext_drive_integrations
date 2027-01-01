package com.example.erp.app

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.SystemClock
import android.provider.Settings
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.dp
import androidx.core.content.edit
import androidx.test.core.app.ApplicationProvider
import com.example.erp.core.Maker
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.SelfUpdate
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.UpdateNews
import com.example.erp.core.UpdateOffer
import com.example.erp.core.UpdateSaid
import com.example.erp.core.UpdateStep
import com.example.erp.core.UpdateTap
import com.example.erp.core.UpdateWords
import com.example.erp.core.Welcome
import java.time.LocalDateTime
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** P384: the update's card on the first page and This phone, and the page "Update the app"; the download itself is AppUpdateTest's. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class UpdateCardTest {
    @get:Rule
    val compose = createComposeRule()

    private val app = ApplicationProvider.getApplicationContext<Context>()
    private val offer = UpdateOffer("1.0.2", "a".repeat(64))
    private val page = "https" + "://erp.example.com/app-download"
    private val line = "A newer version of the app is ready (1.0.2). Download it in the phone's browser from $page"
    private var day = 100L
    private var metered = false
    private var opens = true

    /** What was begun ("mobile", "anyway"), and what the phone was asked to open. */
    private val begun = mutableListOf<String>()
    private var beganWith: UpdateOffer? = null
    private val opened = mutableListOf<Intent>()

    /** The questions to the company system on their way (U40): called with its answer. */
    private val asked = mutableListOf<(Boolean) -> Unit>()

    private fun desk(news: UpdateNews? = UpdateNews(offer, line, page)) = UpdateDesk(app, { pages -> opens.also { if (it) opened += pages.first() } }, { day }, { metered }, ask = { then -> asked += then }) { given, mobile, anyway ->
        beganWith = given
        begun += listOfNotNull("begun", "mobile".takeIf { mobile }, "anyway".takeIf { anyway }).joinToString(" ")
    }.also { it.news = news }

    @Before
    @After
    fun clean() {
        displaySettings(app).edit(commit = true) { clear() }
        AppUpdate.forget(app)
        Recover.reset()
    }

    private fun wanted() = displaySettings(app).edit(commit = true) { putString("update-wanted", offer.sha256) }
    private fun step(step: UpdateStep, done: Long = 0, total: Long = 0, waiting: Int = 0, confirm: Intent? = null) { AppUpdate.now.value = UpdateNow(step, done, total, waiting, confirm) }
    private fun count(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().size
    private fun tap(label: String) = compose.onNode(hasText(label) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()

    private fun cockpit(desk: UpdateDesk, palette: Palette = Palettes.LIGHT, goTool: Tool? = null, updateNotice: String? = null, maker: Maker = Maker.SAMSUNG, silent: Boolean = false) {
        val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
        val none = Transport { _, _, _ -> Reply.NoConnection("test") }
        val attendance = ServerAttendance(none, none, Tracer())
        val alerts = AlertsView(connected = true, maker = maker, batteryFree = true, approvalsSilent = silent)
        var goTo by mutableStateOf(if (goTool != null) Place.MORE else null)
        compose.setContent {
            ErpTheme(palette) {
                AppFrame(
                    FrameState(palette, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, alerts = alerts, battery = BatteryAsk(app).step(alerts), attendance = attendance, updateNotice = updateNotice, update = desk),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {}, goTo = goTo, goTool = goTool, onWent = { goTo = null },
                )
            }
        }
        compose.waitForIdle()
        // Cockpit reads its lists first (another thread); its cards come after that.
        if (goTool == null) compose.waitUntil(30_000) { UpdateTap.entries.any { count(it.label) > 0 } }
    }

    private fun required(desk: UpdateDesk?, palette: Palette = Palettes.LIGHT) {
        val actions = WelcomeActions({}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, null, {}, {}, {}, {}, {}, {}, {})
        compose.setContent { ErpTheme(palette) { WelcomeScreen(Welcome.UpdateApp("1.0.1", "1.0.2"), WelcomeFacts("", LocalDateTime.of(2026, 12, 24, 9, 0), update = desk), actions) } }
        compose.waitForIdle()
    }

    /** Each target is 48 dp or more, no text runs off the side, and each sentence and button can be reached. */
    private fun checkLayout(where: String, texts: List<String>) {
        val root = compose.onRoot().fetchSemanticsNode()
        val min = with(root.layoutInfo.density) { 48.dp.toPx() }
        for (node in compose.onAllNodes(SemanticsMatcher("tappable") { it.config.getOrNull(SemanticsActions.OnClick) != null }).fetchSemanticsNodes()) assertTrue("$where: a target of ${node.size.height} px", node.size.height >= min - 1)
        for (node in compose.onAllNodes(SemanticsMatcher("text") { it.config.getOrNull(SemanticsProperties.Text) != null }).fetchSemanticsNodes()) {
            assertTrue("$where: ${node.config[SemanticsProperties.Text]} runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= root.size.width + 1)
        }
        for (text in texts) compose.onNodeWithText(text).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun theCardComesOnTheFirstPageAndLaterPutsItOffUntilTomorrow() {
        val desk = desk()
        cockpit(desk)
        val words = "A new version of the app is ready. The update keeps your sign-in and your work."
        checkLayout("the card", listOf(words, "Update now", "Later"))
        assertTrue("nothing begins without a tap", begun.isEmpty() && opened.isEmpty())
        tap("Later")
        compose.waitForIdle()
        assertEquals(0, count(words))
        assertFalse("kept over a restart", desk().onFirstPage(UpdateStep.OFFER))
        day++
        assertTrue("back the next day", desk().onFirstPage(UpdateStep.OFFER))
    }

    @Test
    fun onThisPhoneTheCardStaysAfterLaterInPlaceOfTheOldLine() {
        val desk = desk().also { it.tap(UpdateTap.LATER) }
        cockpit(desk, goTool = Tool.PHONE, updateNotice = line)
        compose.onNodeWithText("A new version of the app is ready. The update keeps your sign-in and your work.").performScrollTo().assertIsDisplayed()
        assertEquals(0, count(line))
        assertEquals(0, count("Later"))
        tap("Update now")
        assertEquals(listOf("begun"), begun)
    }

    @Test
    fun withoutTheOwnersSha256TodaysLineStaysAndNothingCanBeTapped() {
        cockpit(desk(UpdateNews(null, line, page)), goTool = Tool.PHONE, updateNotice = line)
        compose.onNodeWithText(line).performScrollTo().assertIsDisplayed()
        assertEquals(0, count("Update now"))
    }

    @Test
    fun theBatteryCardAndTheUpdateStandUnderEachOther() {
        displaySettings(app).edit(commit = true) { putBoolean(BatteryAsk.ASKED, true) }
        cockpit(desk(), maker = Maker.XIAOMI)
        for (text in listOf("Open this app's settings", "Update now")) compose.onNodeWithText(text).performScrollTo().assertIsDisplayed()
    }

    /** P382: the alerts line takes the battery card's place, never the update's. */
    @Test
    fun theAlertsLineAndTheUpdateStandUnderEachOther() {
        displaySettings(app).edit(commit = true) { putBoolean(BatteryAsk.ASKED, true) }
        cockpit(desk(), maker = Maker.XIAOMI, silent = true)
        for (text in listOf(RINGING_SILENT, "Update now")) compose.onNodeWithText(text).performScrollTo().assertIsDisplayed()
        assertEquals(0, count("Open this app's settings"))
    }

    @Test
    fun theFirstTimeThePhonesOwnSettingIsOpenedByATapOnly() {
        val desk = desk()
        step(UpdateStep.ALLOW)
        cockpit(desk)
        assertEquals(0, count(UpdateWords.CANNOT_SWITCH))
        tap("Open the phone's setting")
        compose.waitForIdle()
        assertEquals(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, opened.single().action)
        assertEquals("package:${app.packageName}", opened.single().dataString)
        // Back, and still off.
        assertEquals(1, count(UpdateWords.CANNOT_SWITCH))
        wanted()
        desk.goOn()
        assertEquals("back at the app it goes on by itself", listOf("begun"), begun)
    }

    @Test
    fun mobileDataIsUsedOnlyAfterAYesAndWiFiIsWaitedFor() {
        val desk = desk()
        metered = true
        wanted()
        step(UpdateStep.ASK_DATA, 0, 162_000_000)
        desk.goOn()
        assertTrue("on mobile data nothing goes on by itself", begun.isEmpty())
        desk.tap(UpdateTap.WIFI)
        assertFalse(desk.onFirstPage(UpdateStep.ASK_DATA))
        metered = false
        desk.goOn()
        assertEquals(listOf("begun"), begun)
        assertTrue("it runs again: shown", desk.onFirstPage(UpdateStep.DOWNLOADING))
        metered = true
        desk.tap(UpdateTap.MOBILE)
        assertEquals("begun mobile", begun.last())
        // The yes was for that release only.
        val next = UpdateOffer("1.0.3", "b".repeat(64))
        desk.news = UpdateNews(next, line, page)
        desk.tap(UpdateTap.NOW)
        assertEquals("another release asks again", "begun", begun.last())
        // Nor for the next person.
        desk.tap(UpdateTap.MOBILE)
        assertEquals("begun mobile", begun.last())
        AppUpdate.wipe(app)
        desk.tap(UpdateTap.NOW)
        assertEquals("after a sign-out it is asked again", "begun", begun.last())
    }

    @Test
    fun whenAndroidSaysNothingForThreeMinutesUpdateNowComesBack() {
        val desk = desk()
        step(UpdateStep.HANDED)
        AppUpdate.session = 7
        AppUpdate.handedAt = SystemClock.elapsedRealtime()
        desk.goOn()
        assertEquals("not too soon", UpdateStep.HANDED, AppUpdate.now.value.step)
        AppUpdate.handedAt -= SelfUpdate.ANSWER_MS
        desk.goOn()
        assertTrue(UpdateTap.NOW in desk.said(AppUpdate.now.value)!!.taps)
        assertTrue("nothing begins by itself", begun.isEmpty())
        // Android's question comes late: it still counts.
        val window = Intent("android.content.pm.action.CONFIRM_INSTALL")
        AppUpdate.answered(app, 6, PackageInstaller.STATUS_PENDING_USER_ACTION, window)
        assertEquals("another session's", UpdateStep.OFFER, AppUpdate.now.value.step)
        AppUpdate.answered(app, 7, PackageInstaller.STATUS_PENDING_USER_ACTION, window)
        assertEquals(UpdateStep.ASKED, AppUpdate.now.value.step)
    }

    @Test
    fun whatWasBegunGoesOnButNotWithoutSignalNorTooSoonNorAfterStop() {
        val desk = desk()
        desk.goOn()
        assertTrue("never begun", begun.isEmpty())
        wanted()
        Recover.known(false)
        desk.goOn()
        assertEquals("said, not tried", UpdateStep.LOST, AppUpdate.now.value.step)
        assertTrue(begun.isEmpty())
        Recover.known(true)
        desk.goOn()
        assertEquals(1, begun.size)
        step(UpdateStep.TOO_MANY)
        desk.goOn()
        assertEquals("a full download page is left alone", 1, begun.size)
        for (waits in listOf(UpdateStep.UNSENT, UpdateStep.ASKED, UpdateStep.CANCELLED, UpdateStep.BLOCKED, UpdateStep.FAILED, UpdateStep.NO_ROOM, UpdateStep.OTHER_KEY)) {
            step(waits)
            desk.goOn()
            assertEquals("$waits is the person's to answer", 1, begun.size)
        }
        desk.tap(UpdateTap.STOP)
        assertEquals(UpdateStep.OFFER, AppUpdate.now.value.step)
        desk.goOn()
        assertEquals("stopped", 1, begun.size)
    }

    @Test
    fun unsentWorkIsLeftBehindOnlyByTheSecondUpdateNow() {
        val desk = desk()
        step(UpdateStep.UNSENT, waiting = 2)
        desk.tap(UpdateTap.WAIT)
        assertEquals("begun", begun.last())
        desk.tap(UpdateTap.NOW)
        assertEquals("begun anyway", begun.last())
        step(UpdateStep.OFFER)
        desk.tap(UpdateTap.NOW)
        assertEquals("the first tap never skips it", "begun", begun.last())
    }

    @Test
    fun androidsQuestionOpensOnGoOnOnlyAndAPhoneThatWouldNotOpenItSaysSo() {
        val window = Intent("android.content.pm.action.CONFIRM_INSTALL")
        val desk = desk()
        step(UpdateStep.ASKED, confirm = window)
        cockpit(desk)
        assertTrue(opened.isEmpty())
        tap("Go on")
        assertEquals(listOf(window), opened)
        opens = false
        tap("Go on")
        compose.waitForIdle()
        assertEquals(1, count("Android could not install the update. Nothing was changed."))
        assertEquals(0, count(page))
        // The second failure offers the page's address too, as text.
        step(UpdateStep.ASKED, confirm = window)
        desk.tap(UpdateTap.ANDROID)
        compose.waitForIdle()
        compose.onNodeWithText(page).performScrollTo().assertIsDisplayed()
        assertFalse(compose.onNodeWithText(page).fetchSemanticsNode().config.contains(SemanticsActions.OnClick))
    }

    @Test
    fun afterTheUpdateItIsSaidOnce() {
        displaySettings(app).edit(commit = true) { putBoolean(AppUpdate.DONE, true) }
        cockpit(desk(UpdateNews(null, null, null)))
        compose.onNodeWithText("The app is updated. Your sign-in and your work are still here.").performScrollTo().assertIsDisplayed()
        tap("OK")
        compose.waitForIdle()
        assertEquals(0, count("OK"))
        assertFalse(desk(null).updated)
        // Android told of the update only after the app was opened again: said at the next look.
        val early = desk(null)
        displaySettings(app).edit(commit = true) { putBoolean(AppUpdate.DONE, true) }
        early.goOn()
        assertTrue(early.updated)
    }

    @Test
    fun theRequiredPageHasUpdateNowOnlyAndNoWayAround() {
        required(desk(UpdateNews(offer.copy(required = true), line, page)))
        checkLayout("required", listOf("Update the app", "This version of the app is too old. Update it to go on. Your sign-in and your work stay on this phone.", "Update now"))
        assertEquals("one thing to tap", 1, compose.onAllNodes(hasClickAction()).fetchSemanticsNodes().size)
        tap("Update now")
        assertEquals(listOf("begun"), begun)
        step(UpdateStep.CANCELLED)
        compose.waitForIdle()
        assertEquals(1, count("The update was not installed."))
        // A required update is never put off: "Later" stands nowhere on this page.
        for (step in UpdateStep.entries) {
            step(step, 45_000_000, 162_000_000, 2)
            compose.waitForIdle()
            assertEquals("$step", 0, count("Later"))
        }
    }

    @Test
    fun u40_tryAgainAfterAnotherFileAsksForTheReleaseFirst() {
        val desk = desk()
        val replaced = UpdateOffer("1.0.3", "b".repeat(64))
        step(UpdateStep.NOT_THE_RELEASE)
        desk.tap(UpdateTap.AGAIN)
        assertTrue("nothing is loaded before the answer", begun.isEmpty())
        assertEquals(UpdateStep.CHECKING, AppUpdate.now.value.step)
        // No answer: nothing is loaded, the row is there for another tap.
        asked.removeAt(0)(false)
        assertTrue(begun.isEmpty())
        assertEquals(UpdateStep.NOT_THE_RELEASE, AppUpdate.now.value.step)
        // The answer names the release that took its place.
        desk.tap(UpdateTap.AGAIN)
        desk.news = UpdateNews(replaced, line, page)
        asked.removeAt(0)(true)
        assertEquals(listOf("begun"), begun)
        assertEquals(replaced, beganWith)
        // It names none any more: the card goes.
        step(UpdateStep.NOT_THE_RELEASE)
        desk.tap(UpdateTap.AGAIN)
        desk.news = UpdateNews(null, null, page)
        asked.removeAt(0)(true)
        assertEquals(1, begun.size)
        assertFalse(desk.shown)
        // A sign-out meanwhile: a late answer begins nothing.
        desk.news = UpdateNews(offer, line, page)
        step(UpdateStep.NOT_THE_RELEASE)
        desk.tap(UpdateTap.AGAIN)
        AppUpdate.wipe(app)
        asked.removeAt(0)(true)
        assertEquals(1, begun.size)
        // Every other "Try again" goes at once.
        step(UpdateStep.DAMAGED)
        desk.tap(UpdateTap.AGAIN)
        assertTrue(asked.isEmpty())
        assertEquals(2, begun.size)
    }

    /** U41: [step] kept as refused for [sha256], as the app keeps it. */
    private fun refused(step: UpdateStep, sha256: String = offer.sha256) = displaySettings(app).edit(commit = true) { putString("update-refused", "$sha256 $step 35") }

    @Test
    fun u41_aRefusedReleaseComesBackAsItsSentenceOnly() {
        val words = "The file is not our app, so it was deleted. Nothing was changed. Please tell your admin."
        val desk = desk()
        step(UpdateStep.OTHER_KEY)
        refused(UpdateStep.OTHER_KEY)
        assertTrue("said on the first page until OK", desk.onFirstPage(UpdateStep.OTHER_KEY))
        desk.tap(UpdateTap.OK)
        for (later in 0..1) {
            day += later
            assertFalse("day $later", desk.onFirstPage(AppUpdate.now.value.step))
            assertEquals("day $later", UpdateSaid(words), desk.said(AppUpdate.now.value))
        }
        cockpit(desk, goTool = Tool.PHONE, updateNotice = line)
        compose.onNodeWithText(words).performScrollTo().assertIsDisplayed()
        assertEquals(0, count("Update now"))
        // Another release is offered as ever.
        compose.runOnIdle { desk.news = UpdateNews(UpdateOffer("1.0.3", "b".repeat(64)), line, page) }
        compose.waitForIdle()
        assertEquals(1, count("Update now"))
        assertTrue(desk.onFirstPage(UpdateStep.OFFER))
    }

    @Test
    fun u41_onTheRequiredPageARefusedReleaseHasNoButton() {
        val desk = desk(UpdateNews(offer.copy(required = true), line, page))
        required(desk)
        for (step in listOf(UpdateStep.OTHER_APP, UpdateStep.OTHER_KEY, UpdateStep.NOT_NEWER)) {
            wanted() // the person asked for it: OK ends that too
            refusedThenOk(step)
            assertEquals("$step", 1, count(UpdateWords.said(step).lines.single()))
            assertEquals("$step", 0, compose.onAllNodes(hasClickAction()).fetchSemanticsNodes().size)
            desk.goOn()
            assertTrue("$step", begun.isEmpty())
        }
    }

    /** Refused now, as the app says and keeps it, and the person's OK. */
    private fun refusedThenOk(step: UpdateStep) {
        refused(step)
        compose.runOnIdle { step(step) }
        compose.waitForIdle()
        assertEquals("$step", 0, count("Update now"))
        tap("OK")
        compose.waitForIdle()
    }

    /** Behind these two there may be a passing problem of the phone, and the page has no other way on. */
    @Test
    fun u41_onTheRequiredPageAReasonThatMayPassGivesTheButtonBack() {
        val desk = desk(UpdateNews(offer.copy(required = true), line, page))
        required(desk)
        for (step in listOf(UpdateStep.UNREADABLE, UpdateStep.NOT_FOR_PHONE)) {
            begun.clear()
            wanted() // the person asked for it: OK ends that too
            refusedThenOk(step)
            assertEquals("$step", 1, count("Update now"))
            desk.goOn()
            assertTrue("$step: nothing loads without a tap", begun.isEmpty())
            tap("Update now")
            assertEquals("$step", listOf("begun"), begun)
            assertEquals("$step, not required: as before", UpdateWords.said(step).copy(taps = emptyList()), desk(UpdateNews(offer, line, page)).said(AppUpdate.now.value))
        }
    }

    @Test
    fun theRequiredPageWithoutAReleaseTheAppCanInstall() {
        val desk = desk(UpdateNews(null, null, page))
        required(desk)
        assertEquals(1, count("This version of the app is too old, and the new one is not ready yet. Please ask your admin."))
        assertEquals(0, compose.onAllNodes(hasClickAction()).fetchSemanticsNodes().size)
        compose.runOnIdle { desk.news = UpdateNews(null, line, page) }
        compose.waitForIdle()
        assertEquals("no sum: today's line", 1, count(line))
        assertEquals(0, compose.onAllNodes(hasClickAction()).fetchSemanticsNodes().size)
    }

    /** Every step on both places, on a small phone. */
    private fun walk(palette: Palette) {
        val inApp = desk()
        val old = desk(UpdateNews(offer.copy(required = true), line, page))
        var page by mutableStateOf(false)
        val actions = WelcomeActions({}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, null, {}, {}, {}, {}, {}, {}, {})
        compose.setContent {
            ErpTheme(palette) {
                if (page) WelcomeScreen(Welcome.UpdateApp("1.0.1", "1.0.2"), WelcomeFacts("", LocalDateTime.of(2026, 12, 24, 9, 0), update = old), actions)
                else PhoneScreen(PhoneCheck(emptyList(), usable = true), "Test Phone", "1.0.1", update = inApp)
            }
        }
        inApp.tap(UpdateTap.SETTING) // the longest text of the setting's row
        old.tap(UpdateTap.SETTING)
        AppUpdate.notOpened(app)
        AppUpdate.notOpened(app)
        for (required in listOf(false, true)) {
            compose.runOnIdle { page = required }
            for (step in UpdateStep.entries) {
                compose.runOnIdle { step(step, 45_000_000, 162_000_000, 2) }
                compose.waitForIdle()
                val said = (if (required) old else inApp).said(AppUpdate.now.value)!!
                checkLayout("${palette.name} $step required=$required", said.lines + said.taps.map { it.label })
            }
        }
    }

    @Test @Config(qualifiers = "w320dp-h533dp", fontScale = 2f) fun everyStepOnASmallPhoneAtDoubleText() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w320dp-h533dp", fontScale = 2f) fun everyStepOutdoorAtDoubleText() = walk(Palettes.OUTDOOR)

    @Test fun everyStepInTheDarkLook() = walk(Palettes.DARK)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun everyStepOnATablet() = walk(Palettes.LIGHT)

    /** One of the three sentences of 25 December 2026 with its buttons, 12 as a long number, at a phone's largest text. */
    private fun longSentences(where: String) {
        for ((now, words, taps) in listOf(
            Triple(UpdateNow(UpdateStep.UNSAFE), "The new version was not downloaded, because the connection is not safe. Try again later, or tell your admin.", listOf("Try again")),
            Triple(UpdateNow(UpdateStep.UNSENT, waiting = 1), "At least 1 thing on this phone is not sent yet. It stays on this phone after the update.", listOf("Update now", "Wait")),
            Triple(UpdateNow(UpdateStep.UNSENT, waiting = 12), "At least 12 things on this phone are not sent yet. They stay on this phone after the update.", listOf("Update now", "Wait")),
        )) {
            compose.runOnIdle { AppUpdate.now.value = now }
            compose.waitForIdle()
            checkLayout("$where: $words", listOf(words) + taps)
            for (text in listOf(words) + taps) wholeOnTheScreen(where, text)
            for (tap in taps) compose.onNode(hasText(tap) and hasClickAction()).assertIsEnabled()
        }
    }

    /** Every line of [text] is laid out, none shortened or parted inside a word, and after scrolling to it all of it is on the screen at once. */
    private fun wholeOnTheScreen(where: String, text: String) {
        val node = compose.onNodeWithText(text).performScrollTo().fetchSemanticsNode()
        val words = compose.onNodeWithText(text, useUnmergedTree = true).fetchSemanticsNode()
        val laid = mutableListOf<TextLayoutResult>().also { words.config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single()
        val lines = (0 until laid.lineCount).map { text.substring(laid.getLineStart(it), laid.getLineEnd(it)) }
        assertEquals("$where: the phone's largest text", 2f, laid.layoutInput.density.fontScale)
        assertEquals("$where: all of it in $lines", text, lines.joinToString(""))
        // The layout asked for here is laid out at the full width it may take, so the lines themselves are compared, not its width.
        assertFalse("$where: cut: $lines", laid.didOverflowHeight || (0 until laid.lineCount).any { laid.isLineEllipsized(it) || laid.getLineRight(it) > words.size.width + 1 || laid.getLineBottom(it) > words.size.height + 1 })
        assertTrue("$where: parted inside a word: $lines", lines.dropLast(1).all { it.last().isWhitespace() })
        for (part in listOf(node, words)) assertTrue(
            "$where: \"$text\" is ${part.size} px, on the screen are ${part.boundsInRoot}",
            part.boundsInRoot.height >= part.size.height - 1 && part.boundsInRoot.width >= part.size.width - 1,
        )
    }

    @Test @Config(qualifiers = "w360dp-h640dp-xhdpi", fontScale = 2f)
    fun theLongSentencesAreWholeInCockpitAtDoubleText() {
        cockpit(desk())
        longSentences("Cockpit")
    }

    @Test @Config(qualifiers = "w360dp-h640dp-xhdpi", fontScale = 2f)
    fun theLongSentencesAreWholeOnThisPhoneAtDoubleText() {
        cockpit(desk(), goTool = Tool.PHONE)
        longSentences("This phone")
    }

    @Test @Config(qualifiers = "w360dp-h640dp-xhdpi", fontScale = 2f)
    fun theLongSentencesAreWholeOnTheRequiredPageAtDoubleText() {
        required(desk(UpdateNews(offer.copy(required = true), line, page)))
        longSentences("Update the app")
    }
}
