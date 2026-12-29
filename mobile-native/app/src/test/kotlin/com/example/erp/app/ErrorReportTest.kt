package com.example.erp.app

import android.os.Looper
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.unit.dp
import com.example.erp.core.Cockpit
import com.example.erp.core.DriveView
import com.example.erp.core.NumberCard
import com.example.erp.core.Part
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.io.File
import java.util.concurrent.atomic.AtomicInteger
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** P388 (#225, 24 Dec 2026): which red sentences on the screen ask for a report ([reportError]), and how often. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE) // one test takes the picture: the icons are drawn into it
@Config(sdk = [35])
class ErrorReportTest {
    @get:Rule
    val compose = createComposeRule()

    /** Each report asks once who is signed in; here nobody is, so nothing is taken. */
    private val asked = AtomicInteger()
    private val signInBefore = PhoneReports.signIn
    private val contactBefore = Account.reportsContact
    private var page by mutableIntStateOf(0)

    @Before
    fun play() {
        PhoneReports.signIn = { _, _ -> asked.incrementAndGet(); null }
        Account.reportsContact = "A Person, 00000 00000"
    }

    @After
    fun restore() {
        reports()
        PhoneReports.signIn = signInBefore
        Account.reportsContact = contactBefore
    }

    private fun reports(): Int {
        compose.waitForIdle()
        val until = System.currentTimeMillis() + 10_000
        while (Thread.getAllStackTraces().keys.any { it.name == "phone-report" } && System.currentTimeMillis() < until) {
            shadowOf(Looper.getMainLooper()).idle() // the picture is drawn there
            Thread.sleep(10)
        }
        return asked.get()
    }

    @Test
    fun oncePerSentenceAndNotAtEachDrawing() {
        var words by mutableStateOf("One.")
        var other by mutableIntStateOf(0)
        compose.setContent { Column { Text("$other"); Notice(StatusKind.BAD, if (other >= 0) words else "") } }
        assertEquals(1, reports())
        repeat(3) { other++; compose.waitForIdle() }
        assertEquals("drawn again", 1, reports())
        words = "Two."
        assertEquals("another sentence", 2, reports())
    }

    @Test
    fun onlyOnceItWasDrawn() {
        compose.mainClock.autoAdvance = false
        compose.setContent { RefusalNotice("One.") }
        assertEquals("not before its first frame", 0, reports())
        repeat(8) { compose.mainClock.advanceTimeByFrame() }
        assertEquals(1, reports())
    }

    @Test
    fun anErrorWithItsActionAndAPartThatCouldNotBeRead() {
        compose.setContent { Column { ActionMessage(StatusKind.BAD, "One.", "Try again", {}); MissingRead(Why.SERVER_FAILED, {}, "Two.", auto = true) } }
        assertEquals(2, reports())
    }

    /** P412: a server that failed shows only the short line; while that line changes it stays one report. */
    @Test
    fun aServerThatFailedIsOneReportWhileItsLineChanges() {
        Recover.reset()
        Recover.known(true)
        try {
            compose.setContent { Column { MissingRead(Why.SERVER_FAILED, {}) } }
            assertEquals(1, reports())
            compose.onNodeWithText("Didn't work. Trying...").assertExists()
            compose.runOnIdle { Recover.network(false) }
            compose.waitForIdle()
            compose.onNodeWithText("Check your connection.").assertExists()
            assertEquals(1, reports())
        } finally {
            Recover.reset()
        }
    }

    /** One below the edge is not in the picture: it asks once the person has scrolled to it, and only once. */
    @Test
    fun oneScrolledAwayWaitsUntilItIsSeen() {
        val scroll = ScrollState(0)
        compose.setContent {
            Column(Modifier.height(200.dp).verticalScroll(scroll)) {
                Spacer(Modifier.height(600.dp))
                Notice(StatusKind.BAD, "One.")
            }
        }
        assertEquals("out of view", 0, reports())
        compose.runOnIdle { scroll.dispatchRawDelta(10_000f) }
        assertEquals("in view", 1, reports())
    }

    /** A row's red pill that says "could not be read" (Cockpit, the admin's queues). */
    @Test
    fun aRowThatCouldNotBeRead() {
        compose.setContent { Column { GroupRow(R.drawable.ic_trace, "One", "", pill = StatusKind.BAD to "Not read", report = true, onClick = {}); GroupRow(R.drawable.ic_trace, "Two", "", pill = StatusKind.BAD to "Rejected", onClick = {}) } }
        assertEquals(1, reports())
    }

    /** One fault of the server fails every card and queue: the same words for the hour's rule, never a card's own name. */
    @Test
    fun oneFaultOfAllCardsAndQueuesIsOneSentence() {
        var shown by mutableIntStateOf(0)
        val told = File(RuntimeEnvironment.getApplication().noBackupFilesDir, "phone-report-last-errors.txt")
        fun kept(row: Int): Set<String> {
            told.delete()
            shown = row
            reports()
            return told.takeIf { it.exists() }?.readLines().orEmpty().map { it.substringAfter(' ') }.toSet()
        }
        val transport = Transport { _, _, _ -> Reply.NoConnection("no signal") }
        PhoneReports.signIn = { _, _ -> PhoneReports.SignedIn("a", 1, { 1 }, transport) }
        val lockBefore = PhoneReports.lock
        PhoneReports.lock = PlayedReportLock()
        try {
            compose.setContent {
                key(shown) {
                    if (shown in 1..2) GroupRow(R.drawable.ic_trace, "Queue $shown", "", pill = StatusKind.BAD to "Not read", report = true, onClick = {})
                    if (shown > 2) Figure(NumberCard("card$shown", "Card $shown", null, false, "Count", Cockpit.GET_RESULT, emptyMap(), "User", emptyList<Any?>()), Part.Missing(Why.SERVER_FAILED), null) {}
                }
            }
            val queue = kept(1)
            assertEquals(1, queue.size)
            assertEquals("another queue, the same words", queue, kept(2))
            val card = kept(3)
            assertEquals(1, card.size)
            assertEquals("another card, the same words", card, kept(4))
        } finally {
            PhoneReports.forget(RuntimeEnvironment.getApplication())
            PhoneReports.lock = lockBefore
        }
    }

    /** The owner's review of #562: the page with the error is left, for one with pay, before the picture is drawn: the report has none. */
    @Test
    fun aPageLeftBeforeThePictureIsNotInIt() {
        val sent = java.util.Collections.synchronizedList(mutableListOf<Map<String, String?>>())
        val transport = Transport { _, args, _ -> sent += args; Reply.Answer(200) }
        val (lockBefore, screenBefore) = PhoneReports.lock to PhoneReports.screenNow
        PhoneReports.lock = PlayedReportLock()
        PhoneReports.screenNow = { PhoneReports.Shot("MORE.HR", "QUJD", null) }
        Crashes.at(RuntimeEnvironment.getApplication(), "MORE.HR")
        /** An error on a page, that is left ([leave]) before the picture, or stays; the note and the picture sent. */
        fun after(leave: Int?): List<String?> {
            PhoneReports.forget(RuntimeEnvironment.getApplication())
            page = 0
            compose.waitForIdle()
            val held = java.util.concurrent.CountDownLatch(1)
            PhoneReports.signIn = { _, _ -> held.await(10, java.util.concurrent.TimeUnit.SECONDS); PhoneReports.SignedIn("a", 1, { 1 }, transport) }
            page = 1
            compose.waitForIdle()
            if (leave != null) page = leave
            compose.waitForIdle()
            held.countDown()
            reports()
            return sent.last().let { listOf(it["screen_note"], it["screenshot"]) }
        }
        try {
            compose.setContent { Column { if (page == 1) Notice(StatusKind.BAD, "One.") else Text("Page $page"); if (page == 3) NoErrorPicture() } }
            assertEquals("it stays", listOf(null, "QUJD"), after(null))
            assertEquals("another page of the same place", listOf("not_open", null), after(2))
            assertEquals("a page with pay", listOf("private_screen", null), after(3))
            assertEquals(3, sent.size)
            page = 0
            compose.waitForIdle()
            assertEquals("the mark goes with its page", 0, PhoneReports.payShown.get())
        } finally {
            PhoneReports.forget(RuntimeEnvironment.getApplication())
            Crashes.at(RuntimeEnvironment.getApplication(), null)
            PhoneReports.lock = lockBefore
            PhoneReports.screenNow = screenBefore
        }
    }

    /** A Cockpit card with money may be pay; a count is not. */
    @Test
    fun aMoneyFigureIsNoPageForAPicture() {
        val counts = NumberCard("c", "Card", "INR", true, Cockpit.COUNT, Cockpit.GET_RESULT, emptyMap(), "User", emptyList<Any?>())
        var card by mutableStateOf(counts)
        compose.setContent { Figure(card, Part.Shown(java.math.BigDecimal("5")), null) {} }
        for ((shown, marks) in listOf(
            counts to 0, // a count is no money, whatever currency its card has
            counts.copy(function = "Sum") to 1,
            counts.copy(function = "Sum", currency = "", money = false) to 1, // a sum of pay may have no currency
            counts.copy(function = "", currency = "", money = false) to 1, // not known: the safe side
        )) {
            card = shown
            compose.waitForIdle()
            assertEquals("${shown.function} ${shown.currency}", marks, PhoneReports.payShown.get())
        }
    }

    /** The review of #562: an opened file may be a payslip (Files, a mail's attachment, an approval's). */
    @Test
    fun anOpenedFileIsNoPageForAPicture() {
        val file = File(RuntimeEnvironment.getApplication().cacheDir, "opened.txt").apply { writeText("Net pay") }
        var open by mutableStateOf(true)
        compose.setContent { if (open) InsideView(file, DriveView.TEXT, 100) }
        compose.waitForIdle()
        assertEquals(1, PhoneReports.payShown.get())
        open = false
        compose.waitForIdle()
        assertEquals(0, PhoneReports.payShown.get())
        file.delete()
    }

    /** The errors drawn as a plain red line say so themselves ("The team could not be loaded."). */
    @Test
    fun aStatusLineThatIsAnError() {
        compose.setContent { Column { Status(StatusKind.BAD, "The team could not be loaded.", report = true); Status(StatusKind.NONE, "No connection.", report = true) } }
        assertEquals(1, reports())
    }

    @Test
    fun plainStatesAndOtherKindsAskForNothing() {
        compose.setContent {
            Column {
                Status(StatusKind.BAD, "Rejected")
                Pill(StatusKind.BAD, "Failed")
                Notice(StatusKind.BAD, "Rejected by Management.", report = false)
                for (kind in StatusKind.entries - StatusKind.BAD) Notice(kind, "Fine.")
                RefusalNotice("This phone does not hold your key.", report = false)
                ActionMessage(StatusKind.BAD, "Alerts are blocked.", "Open settings", {}, report = false)
                ActionMessage(StatusKind.NONE, "No connection.", "Try again", {})
                MissingRead(Why.NO_CONNECTION, {}, auto = true)
            }
        }
        assertEquals(0, reports())
    }
}
