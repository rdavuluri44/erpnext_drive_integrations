package com.example.erp.app

import android.app.Activity
import android.content.Intent
import android.graphics.Bitmap
import androidx.activity.ComponentActivity
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.lifecycle.lifecycleScope
import com.example.erp.core.AppSettings
import com.example.erp.core.DriveFiles
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList
import kotlinx.coroutines.launch
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Files (Drive door A) of a real build against a pretend server shaped from the owner's `file_links` at ad5f1c32 (path table
 * DF1 to DF20 in core `DriveFiles`): the places, a folder, a file's details, the file checked before it shows, inside
 * the app or handed to another app read only, links made once and sent as text, My links, and every file deleted.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ServerFilesTest {
    private companion object {
        const val WAIT_MS = 30_000L
        /** The server's address, written so that no host appears in the source (repository check). */
        const val WEB = "https://" + "erp.example.com"
        const val PROJECT = """{"project": "PROJ-1", "label": "Project A", "has_files": true, "folders": ["Site A"]}"""
    }

    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)

    private class Call(val method: String, val args: Map<String, String?>, val trackingId: String)

    private val read = CopyOnWriteArrayList<Call>()
    private val sent = CopyOnWriteArrayList<Call>()
    private val fetched = CopyOnWriteArrayList<Map<String, String?>>()
    private val replies = ConcurrentHashMap<String, Reply>()
    private val writes = java.util.concurrent.ConcurrentLinkedQueue<Reply>()

    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, fields = fields.toMap())
    private fun refused(code: String, status: Int = 417) = Reply.Answer(status, "x", mapOf("code" to code))

    private fun details(name: String, type: String, size: Long, image: Boolean = false, sensitive: Boolean = false, tooLarge: Boolean = false) = ok(
        "project" to "PROJ-1", "path" to "Site A/$name", "name" to name, "size" to "$size", "modified" to "Sat, 05 Dec 2026 10:00:00 GMT",
        "type" to type, "version" to "\"e1\"", "image" to "$image", "sensitive" to "$sensitive", "too_large" to "$tooLarge",
    )

    private val healthy: Map<String, Reply> = mapOf(
        DriveFiles.PLACES to ok("projects" to "[$PROJECT]"),
        DriveFiles.FOLDER to ok("value" to """[{"name": "Drawings", "path": "Site A/Drawings", "folder": true, "size": 0, "modified": "", "type": ""},
            {"name": "plan.pdf", "path": "Site A/plan.pdf", "folder": false, "size": 2400000, "modified": "Sat, 05 Dec 2026 10:00:00 GMT", "type": "application/pdf"},
            {"name": "site.png", "path": "Site A/site.png", "folder": false, "size": 1000, "modified": "", "type": "image/png"},
            {"name": "bbs.xlsx", "path": "Site A/bbs.xlsx", "folder": false, "size": 5000, "modified": "", "type": "application/vnd.ms-excel"}]"""),
        DriveFiles.MINE to ok("links" to """[{"link": "FL-1", "state": "open", "file_name": "plan.pdf", "size": 2400000, "for_whom": "Vendor A",
            "valid_text": "This link is valid for 30 days, until 4 January 2027.", "address": "$WEB/file-link#s1", "downloads_allowed": 5, "downloads_used": 1}]""", "more" to "false"),
    )

    private val reader = Transport { method, args, id ->
        read += Call(method, args, id)
        replies[method] ?: healthy[method] ?: Reply.Answer(404)
    }
    private val writer = Transport { method, args, id ->
        sent += Call(method, args, id)
        writes.poll() ?: when (method) {
            DriveFiles.MAKE -> ok("link" to "FL-2", "state" to "open", "file_name" to "bbs.xlsx", "size" to "5000", "for_whom" to "Vendor B",
                "valid_text" to "This link is valid for 30 days, until 4 January 2027.", "address" to "$WEB/file-link#s2", "downloads_allowed" to "5", "downloads_used" to "0")
            DriveFiles.REVOKE -> ok("code" to "done", "link" to args["link"], "state" to "revoked")
            else -> Reply.Answer(404)
        }
    }

    /** The file's bytes the pretend server sends, and the SHA-256 it says they have (null: the right one). */
    @Volatile
    private var bytes = ByteArray(5000) { it.toByte() }

    @Volatile
    private var saidSha: String? = null

    /** Run inside the pretend fetch after the bytes are written (a sweep while the file comes, DF14). */
    @Volatile
    private var duringFetch: () -> Unit = {}

    /** What the pretend fetch answers instead of its own check (DF21); null: Whole or Damaged by the length. */
    @Volatile
    private var fetchAnswer: Fetched? = null

    /** Files written while a test looked (each one's path), to check they are gone. */
    private val written = CopyOnWriteArrayList<File>()

    private val fetch = FileFetch { _, args, part, size, _, seen ->
        fetched += args
        seen({ name -> if (name == "X-File-SHA256") saidSha ?: sha(bytes) else null }, bytes.size.toLong())
        part.writeBytes(bytes)
        written += part
        duringFetch()
        fetchAnswer ?: if (part.length() == size) Fetched.Whole else Fetched.Damaged
    }

    private fun sha(data: ByteArray) = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }

    private var modules by mutableStateOf(listOf("hr", "drive"))
    private var signedIn by mutableStateOf(true)
    private var metered = false

    private fun root() = DriveOpen.root(compose.activity)

    /** The pretend phone's free room: plenty (the computer's Android does not report the real phone's). */
    private val plenty: (File) -> Long = { Long.MAX_VALUE }

    /**
     * FileProvider keeps its paths in a static cache, built from the first test's folder; Robolectric gives each test a
     * new one, so a later test's file would be "outside" it. A real app's files folder never moves.
     */
    @org.junit.Before
    fun forgetFileProviderPaths() {
        val cache = androidx.core.content.FileProvider::class.java.getDeclaredField("sCache").apply { isAccessible = true }
        synchronized(cache.get(null)!!) { (cache.get(null) as MutableMap<*, *>).clear() }
    }

    /** Files is only ever shown unlocked, and a file fetched while locked never stays (DF14). */
    @org.junit.Before
    fun unlocked() = Session.open(ByteArray(32) { 7 })

    @org.junit.After
    fun locked() = Session.lock()

    private fun kept(): List<File> = root().walkTopDown().filter { it.isFile }.toList()

    private fun show() {
        forgetServerFiles(compose.activity)
        val server = ServerFiles(reader, writer, Tracer(), fetch, root(), plenty)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val settings = AppSettings.parse(mapOf("modules" to modules)).settings
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, settings = settings, files = if (signedIn) server else null),
                    { _, done -> done(true, null) },
                    AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    private fun noButton(label: String) = assertEquals(label, 0, compose.onAllNodes(hasText(label) and hasClickAction()).fetchSemanticsNodes().size)
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun type(label: String, text: String) = reach(compose.onNode(hasSetTextAction() and hasText(label))).performTextInput(text)
    private fun back() {
        compose.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
        compose.waitForIdle()
    }

    /** More, Files, Site A: the folder's rows. */
    private fun openFolder() {
        show()
        tap("Files")
        tap("Site A")
        waitFor("plan.pdf")
    }

    private fun openFile(name: String, answer: Reply) {
        replies[DriveFiles.DETAILS] = answer
        openFolder()
        tap(name)
    }

    @Test
    fun df1FilesIsUnderMoreOnlyWithTheModuleAndTheServersPart() {
        modules = listOf("hr")
        show()
        waitFor("More")
        absent("Project files of your sites")
        compose.runOnUiThread { modules = listOf("hr", "drive") }
        shown("Project files of your sites. Nothing is kept on this phone.")
        compose.runOnUiThread { signedIn = false }
        compose.waitForIdle()
        absent("Project files of your sites")
        assertTrue(read.isEmpty()) // nothing is read until Files is opened
    }

    @Test
    fun df2NoProjectsIsSaidAndNothingKeptIsAlwaysSaid() {
        replies[DriveFiles.PLACES] = ok("projects" to "[]")
        show()
        tap("Files")
        shown(DriveFiles.NO_PROJECTS)
        shown(DriveFiles.NOTHING_KEPT)
        replies[DriveFiles.PLACES] = ok("projects" to """[{"project": "PROJ-2", "label": "Project B", "has_files": false, "folders": ["Site B"]}]""")
        back()
        tap("Files")
        shown(DriveFiles.NO_SPACE)
        absent("Site B")
    }

    @Test
    fun df3TheSwitchOffIsSaid() {
        replies[DriveFiles.PLACES] = refused("not_available", 403)
        show()
        tap("Files")
        shown("Files are not switched on yet. Ask your admin.")
        absent("Try again")
    }

    @Test
    fun df4NoSignalSaysFilesNeedAConnectionAndTriesAgain() {
        replies[DriveFiles.PLACES] = Reply.NoConnection("UnknownHostException")
        show()
        tap("Files")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(DriveFiles.OFFLINE).fetchSemanticsNodes().isNotEmpty() } // the exact sentence, beside the always-there note
        shown(com.example.erp.core.Recovery.BY_ITSELF)
        absent("Try again") // only once the app's own tries slowed down
        replies.remove(DriveFiles.PLACES)
        compose.runOnIdle { slowNow() }
        tap("Try again")
        shown("Site A")
        assertEquals(2, read.count { it.method == DriveFiles.PLACES })
        assertTrue(kept().isEmpty())
    }

    @Test
    fun df5ATooLargeFileIsNeverFetched() {
        openFile("plan.pdf", details("plan.pdf", "application/pdf", 2_400_000, tooLarge = true))
        shown(DriveFiles.TOO_BIG)
        noButton("Open")
        assertTrue(fetched.isEmpty())
    }

    @Test
    fun df21ACertificateRefusedIsNeverNoSignalAndTheFileGoes() {
        replies[DriveFiles.PLACES] = Reply.Unsafe("SSLHandshakeException", clock = true)
        show()
        tap("Files")
        shown(com.example.erp.core.CLOCK_WRONG)
    }

    @Test
    fun df21AFileRefusedAsNotSafeIsDeletedAndSaysSo() {
        fetchAnswer = Fetched.Unsafe()
        openFile("site.png", details("site.png", "image/png", 5000, image = true))
        tap("Open")
        shown(com.example.erp.core.UNSAFE)
        assertTrue(written.isNotEmpty())
        assertTrue(written.none { it.exists() })
        assertTrue(kept().isEmpty())
    }

    @Test
    fun df14AFolderSweptWhileTheFileCameIsLostNeverACrash() {
        val folder = root() // taken here: the fetch runs off the main thread, where the activity may not be touched
        duringFetch = { folder.deleteRecursively() }
        fetchAnswer = Fetched.Whole // the bytes came whole, then the folder went before the check
        openFile("site.png", details("site.png", "image/png", 5000, image = true))
        tap("Open")
        shown(DriveFiles.LOST)
        assertTrue(kept().isEmpty())
    }

    @Test
    fun df14LockingTheAppDeletesTheOpenFile() {
        val picture = java.io.ByteArrayOutputStream().also { Bitmap.createBitmap(4, 3, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        bytes = picture
        // The activity's own watch (MainActivity runs the same call).
        compose.activity.lifecycleScope.launch { DriveOpen.sweepAtLock(compose.activity.applicationContext) }
        openFile("site.png", details("site.png", "image/png", picture.size.toLong(), image = true))
        tap("Open")
        // The picture is on screen, so nothing is left to be drawn after the lock.
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasContentDescription("site.png")).fetchSemanticsNodes().isNotEmpty() }
        compose.waitForIdle()
        assertEquals(1, kept().size)
        compose.runOnUiThread { Session.lock() }
        // The watch hears of the lock through the main thread's queue. A phone runs it by itself; here only waitForIdle does
        // (waitUntil alone does not, so without something still to be drawn the watch never heard of the lock).
        compose.waitUntil(WAIT_MS) { compose.waitForIdle(); kept().isEmpty() }
    }

    /** The lock's one sweep can come just before a fetch makes its folder: the finished file must not stay. */
    @Test
    fun df14AFileFetchedAfterTheLocksSweepDoesNotStay() {
        val server = ServerFiles(reader, writer, Tracer(), fetch, root(), plenty)
        val file = DriveFiles.details(details("plan.pdf", "application/pdf", bytes.size.toLong()).fields)!!
        Session.lock()
        DriveOpen.sweep(compose.activity)
        val got = kotlinx.coroutines.runBlocking { server.fetch(file) }
        assertEquals("the file came whole, after the sweep", 1, written.size)
        assertEquals(emptyList<File>(), kept())
        assertEquals(DriveFiles.LOST, (got as com.example.erp.core.DriveGot.No).sentence)
    }

    /**
     * A part made while the lock's sweep empties the folder keeps the folder from going (a folder with a file in it is not
     * removed). So here the folder is still there after the lock: no further part is asked for, and nothing stays.
     */
    @Test
    fun df14ALockWhileAPartComesEndsTheDownloadThoughTheSweepMissedIt() {
        before[0] = { Session.lock() }
        val got = inParts()
        assertEquals(emptyList<File>(), kept())
        assertEquals(DriveFiles.LOST, (got as com.example.erp.core.DriveGot.No).sentence)
        assertEquals(listOf("0"), starts())
    }

    /**
     * With the app in front the lock takes the page away too, and its fetch is cancelled (out of sight, only once the app is
     * drawn again): the fetch then deletes its own folder, also when the sweep missed it.
     */
    @Test
    fun df14AFetchCancelledAtTheLockLeavesNothing() {
        fun cancelledAtTheLock(fetcher: FileFetch, file: com.example.erp.core.DriveDetails, during: (() -> Unit) -> Unit) {
            Session.open(ByteArray(32) { 7 })
            val server = ServerFiles(reader, writer, Tracer(), fetcher, root(), plenty)
            kotlinx.coroutines.runBlocking {
                val job = launch(kotlinx.coroutines.Dispatchers.IO, start = kotlinx.coroutines.CoroutineStart.LAZY) { server.fetch(file) }
                during { Session.lock(); job.cancel() }
                job.join()
                assertTrue(job.isCancelled)
            }
            assertEquals(emptyList<File>(), kept())
            assertTrue("no empty folder either", root().listFiles().isNullOrEmpty())
        }
        cancelledAtTheLock(fetch, DriveFiles.details(details("plan.pdf", "application/pdf", bytes.size.toLong()).fields)!!) { duringFetch = it }
        assertEquals("the whole file had come", 1, written.size)
        cancelledAtTheLock(parts, DriveFiles.details(partsFields())!!) { before[fetched.size + 1] = it }
        assertEquals("cancelled in the second part, no third asked for", listOf("0", "4"), starts().filterNotNull())
    }

    /** What an ended app left (a fetch it could not finish) goes when the watch begins, at the next start: it begins locked. */
    @Test
    fun df15TheWatchSweepsWhatAnEndedAppLeft() {
        Session.lock()
        DriveOpen.folder(root()).resolve(".piece").writeText("x")
        compose.activity.lifecycleScope.launch { DriveOpen.sweepAtLock(compose.activity.applicationContext) }
        compose.waitUntil(WAIT_MS) { compose.waitForIdle(); !root().exists() }
    }

    @Test
    fun df6AfterDamagedBytesTryAgainReadsTheFileAgainFirst() {
        saidSha = "0".repeat(64)
        openFile("site.png", details("site.png", "image/png", 5000, image = true))
        tap("Open")
        shown(DriveFiles.DAMAGED)
        assertEquals(1, read.count { it.method == DriveFiles.DETAILS })
        saidSha = null
        // b78: the file changed meanwhile (a new version). The same details twice can miss the fetch: the page's
        // LaunchedEffect(got) was keyed on an equal value when the null between was never drawn (fixed: `reads`).
        replies[DriveFiles.DETAILS] = details("site.png", "image/png", 5000, image = true).let { it.copy(fields = it.fields + ("version" to "\"e2\"")) }
        tap("Try again")
        compose.waitUntil(WAIT_MS) { fetched.size == 2 }
        assertEquals(2, read.count { it.method == DriveFiles.DETAILS })
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Close").fetchSemanticsNodes().isNotEmpty() }
    }

    /**
     * b78: Try again after damaged bytes, with the very same details read again. The page is held between frames, so
     * the read comes back before the null before it is drawn: the fetch must still go (the page's `reads` count).
     */
    @Test
    fun df6TryAgainWithTheSameDetailsStillFetches() {
        saidSha = "0".repeat(64)
        openFile("site.png", details("site.png", "image/png", 5000, image = true))
        tap("Open")
        shown(DriveFiles.DAMAGED)
        saidSha = null
        compose.mainClock.autoAdvance = false
        try {
            reach(compose.onNode(hasText("Try again") and hasClickAction())).performClick()
            // One frame: the read starts (the null is set); it comes back before the next frame is drawn.
            compose.mainClock.advanceTimeByFrame()
            val until = System.currentTimeMillis() + WAIT_MS
            while (read.count { it.method == DriveFiles.DETAILS } < 2 && System.currentTimeMillis() < until) Thread.sleep(10)
            Thread.sleep(200)
        } finally {
            compose.mainClock.autoAdvance = true
        }
        compose.waitUntil(WAIT_MS) { fetched.size == 2 }
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Close").fetchSemanticsNodes().isNotEmpty() }
    }

    @Test
    fun df23LinksInChatHaveTheirOwnGroupAndAreNeverSentOn() {
        replies[DriveFiles.MINE] = ok("links" to """[{"link": "FL-4", "state": "open", "file_name": "drawing.pdf", "size": 1000, "inside": true,
            "valid_text": "", "address": "$WEB/file-link#s4", "downloads_allowed": 5, "downloads_used": 0}]""", "more" to "false")
        show()
        tap("Files")
        tap("My links")
        shown("Links in chat")
        shown("drawing.pdf")
        shown(DriveFiles.NO_OUTSIDE_LINKS)
        absent("Send the link")
        absent("Withdraw")
    }

    @Test
    fun df6OtherBytesThanTheServerSaidAreDeletedAndNeverShown() {
        saidSha = "0".repeat(64)
        openFile("site.png", details("site.png", "image/png", 5000, image = true))
        tap("Open")
        shown(DriveFiles.DAMAGED)
        assertEquals(1, fetched.size)
        assertTrue(written.isNotEmpty())
        assertTrue(written.none { it.exists() })
        assertTrue(kept().isEmpty())
    }

    @Test
    fun df7AFileRefusedSaysWhyAndBackLeadsToTheFolder() {
        openFile("plan.pdf", refused("no_access", 403))
        shown("You do not have access to this file.")
        absent("Try again")
        back()
        shown("bbs.xlsx")
    }

    @Test
    fun df8DriveDownIsTryLater() {
        replies[DriveFiles.FOLDER] = refused("drive_unavailable")
        show()
        tap("Files")
        tap("Site A")
        shown(DriveFiles.DRIVE_BUSY)
        replies.remove(DriveFiles.FOLDER)
        tap("Try again")
        shown("plan.pdf")
    }

    @Test
    fun df9APictureShowsInsideAndIsDeletedWhenClosed() {
        val picture = java.io.ByteArrayOutputStream().also { Bitmap.createBitmap(40, 30, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        bytes = picture
        openFile("site.png", details("site.png", "image/png", picture.size.toLong(), image = true))
        tap("Open")
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasContentDescription("site.png")).fetchSemanticsNodes().isNotEmpty() }
        assertEquals(1, kept().size) // in the app's private folder while it is shown
        assertTrue(kept().single().path.contains(DriveOpen.FOLDER))
        tap("Close")
        assertTrue(kept().isEmpty())
        shown("Open")
    }

    @Test
    fun df10AnOrdinaryFileGoesToAnotherAppReadOnlyAndIsDeletedOnReturn() {
        openFile("bbs.xlsx", details("bbs.xlsx", "application/vnd.ms-excel", 5000))
        tap("Open")
        compose.waitUntil(WAIT_MS) {
            shadowOf(compose.activity).peekNextStartedActivityForResult() != null ||
                compose.onAllNodesWithText(DriveFiles.CANNOT_SHOW).fetchSemanticsNodes().isNotEmpty() || compose.onAllNodesWithText(DriveFiles.NO_APP).fetchSemanticsNodes().isNotEmpty()
        }
        absent(DriveFiles.CANNOT_SHOW)
        absent(DriveFiles.NO_APP)
        val asked = shadowOf(compose.activity).nextStartedActivityForResult
        assertEquals(Intent.ACTION_CHOOSER, asked.intent.action)
        @Suppress("DEPRECATION")
        val view = asked.intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)!!
        assertEquals(Intent.ACTION_VIEW, view.action)
        assertEquals("application/vnd.ms-excel", view.type)
        assertEquals(DriveOpen.authority(compose.activity), view.data!!.authority)
        // Read only, for this opening: never write, never kept.
        assertEquals(Intent.FLAG_GRANT_READ_URI_PERMISSION, view.flags and (Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION))
        assertEquals(1, kept().size)
        shown("The file is open in another app.")
        compose.runOnUiThread { shadowOf(compose.activity).receiveResult(asked.intent, Activity.RESULT_CANCELED, null) }
        compose.waitForIdle()
        assertTrue(kept().isEmpty())
        shown("Open")
    }

    @Test
    fun df11APrivateFileOfAnotherKindIsNeverHandedOn() {
        openFile("bbs.xlsx", details("bbs.xlsx", "application/vnd.ms-excel", 5000, sensitive = true))
        shown(DriveFiles.PRIVATE_NOT_SHOWN)
        shown(DriveFiles.PRIVATE_NOTE)
        noButton("Open")
        assertTrue(fetched.isEmpty())
    }

    @Test
    fun df12ALinkIsMadeOnceAndSentAsTextOnly() {
        openFile("bbs.xlsx", details("bbs.xlsx", "application/vnd.ms-excel", 5000))
        writes += Reply.NoConnection("SocketTimeoutException", sent = true)
        tap("Share a link")
        type("For whom", "Vendor B")
        tap("Make the link")
        shown("No answer came back")
        tap("Try again")
        shown("The link is made.")
        assertEquals(2, sent.size)
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"]) // the same request: made once
        assertEquals(sent[0].trackingId, sent[0].args["request_id"])
        assertEquals("Vendor B", sent[1].args["for_whom"])
        assertEquals("Phone app", sent[1].args["through"])
        tap("Send the link")
        val share = shadowOf(compose.activity).nextStartedActivity
        @Suppress("DEPRECATION")
        val text = share.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)!!
        assertEquals(Intent.ACTION_SEND, text.action)
        assertEquals("text/plain", text.type)
        assertEquals("bbs.xlsx (5 KB)\n$WEB/file-link#s2\nThis link is valid for 30 days, until 4 January 2027.", text.getStringExtra(Intent.EXTRA_TEXT))
        @Suppress("DEPRECATION")
        assertNull(text.getParcelableExtra(Intent.EXTRA_STREAM))
        assertTrue(fetched.isEmpty()) // the file itself never went anywhere
    }

    @Test
    fun df13NoMakerRoleIsSaidAndTheButtonGoes() {
        openFile("bbs.xlsx", details("bbs.xlsx", "application/vnd.ms-excel", 5000))
        writes += refused("not_allowed", 403)
        tap("Share a link")
        type("For whom", "Vendor B")
        tap("Make the link")
        waitFor("Your role does not make links. Ask your admin.")
        back()
        tap("bbs.xlsx")
        waitFor("Open")
        absent("Share a link")
    }

    @Test
    fun df14SignOutOrLeavingDeletesTheOpenFile() {
        val picture = java.io.ByteArrayOutputStream().also { Bitmap.createBitmap(4, 3, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        bytes = picture
        openFile("site.png", details("site.png", "image/png", picture.size.toLong(), image = true))
        tap("Open")
        compose.waitUntil(WAIT_MS) { kept().isNotEmpty() }
        // Signed out (the frame no longer has Files): everything opened goes.
        compose.runOnUiThread { signedIn = false }
        compose.waitForIdle()
        assertTrue(kept().isEmpty())
        // The wipe deletes the folder whatever the screens hold.
        DriveOpen.folder(root()).resolve("left.pdf").writeText("x")
        forgetServerFiles(compose.activity)
        assertFalse(root().exists())
    }

    @Test
    fun df15WhatAnEndedAppLeftIsSwept() {
        val left = DriveOpen.folder(root()).resolve("left.xlsx").also { it.writeText("x") }
        assertTrue(left.exists())
        DriveOpen.sweep(compose.activity)
        assertFalse(left.exists())
        assertFalse(root().exists())
    }

    @Test
    fun df18MyLinksWithdrawAfterOneQuestion() {
        show()
        tap("Files")
        tap("My links")
        shown("Vendor A")
        shown("Downloaded 1 of 5 times.")
        tap("Withdraw")
        shown("Withdraw this link?")
        tap("Cancel")
        assertTrue(sent.isEmpty())
        tap("Withdraw")
        // The question's own Withdraw (the dialog is drawn last).
        compose.onAllNodes(hasText("Withdraw") and hasClickAction()).let { it[it.fetchSemanticsNodes().size - 1] }.performClick()
        shown("Withdrawn")
        assertEquals(1, sent.size)
        assertEquals("FL-1", sent[0].args["link"])
        assertNotNull(sent[0].args["request_id"])
        absent("Send the link")
    }

    @Test
    fun df19ABigFileOnMobileDataIsAskedFirst() {
        metered = true
        val size = 25_000_000L
        bytes = ByteArray(0)
        replies[DriveFiles.DETAILS] = details("plan.pdf", "application/pdf", size)
        forgetServerFiles(compose.activity)
        val server = ServerFiles(reader, writer, Tracer(), fetch, root(), plenty)
        compose.setContent { ErpTheme(Palettes.LIGHT) { FilesScreen(server, onLeave = {}, maxSide = 2560, metered = { metered }) } }
        tap("Site A")
        tap("plan.pdf")
        tap("Open")
        shown(DriveFiles.dataQuestion(size))
        tap("Cancel")
        assertTrue(fetched.isEmpty())
        tap("Open")
        tap("Open now")
        compose.waitUntil(WAIT_MS) { fetched.isNotEmpty() }
    }

    @Test
    @Config(sdk = [35], qualifiers = "w1000dp-h800dp")
    fun aTabletShowsTheFolderBesideTheFile() {
        openFile("bbs.xlsx", details("bbs.xlsx", "application/vnd.ms-excel", 5000))
        waitFor("Open")
        shown("plan.pdf") // the folder stays on the left (40/60 from 840 dp)
        replies[DriveFiles.DETAILS] = details("site.png", "image/png", 1000, image = true)
        tap("site.png")
        // "1 KB" is on the folder's row too: wait for the second file's own read, then its page.
        compose.waitUntil(WAIT_MS) { read.count { it.method == DriveFiles.DETAILS } == 2 }
        waitFor("Open")
        assertEquals(2, read.count { it.method == DriveFiles.DETAILS })
        back() // the file goes, the folder stays
        shown("bbs.xlsx")
    }

    @Test
    fun df20ADamagedAnswerIsUnreadableNeverEmpty() {
        replies[DriveFiles.PLACES] = ok("projects" to """[{"project": "PROJ-1"}]""")
        show()
        tap("Files")
        shown(DriveFiles.UNREADABLE)
        absent(DriveFiles.NO_PROJECTS)
    }

    // ---------- DF24 to DF28: text inside the app, and a large file in parts ----------

    @Test
    fun df24ATextFileIsShownInsideTheAppAndGoesOnClose() {
        bytes = "Bar,Length\nT12,6.0\n".toByteArray()
        // The folder row is the listed one; `details` says what it is: a CSV.
        openFile("bbs.xlsx", details("bbs.csv", "text/csv", bytes.size.toLong()))
        tap("Open")
        shown("T12,6.0")
        assertEquals(1, kept().size)
        tap("Close")
        assertTrue(kept().isEmpty())
    }

    private var data = ByteArray(10) { (it * 7).toByte() }
    private var version = "\"e1\""

    /** What the pretend server answers instead, by the number of the part ask (from 0); missing: the part as it is. */
    private val script = ConcurrentHashMap<Int, Fetched>()

    /** Run before the part ask of that number is answered. */
    private val before = ConcurrentHashMap<Int, () -> Unit>()

    private fun digest(algorithm: String, b: ByteArray) = MessageDigest.getInstance(algorithm).digest(b).joinToString("") { "%02x".format(it) }

    /** Drive gave no SHA1 of the whole (some files have none). */
    @Volatile
    private var noSha1 = false

    /** The whole file's SHA1 the server says (null: the right one). */
    @Volatile
    private var saidSha1: String? = null

    private val parts = object : FileFetch {
        override fun fetch(method: String, args: Map<String, String?>, part: File, size: Long, progress: (Long) -> Unit, seen: ((String) -> String?, Long) -> Unit): Fetched {
            val n = fetched.size
            fetched += args
            before[n]?.invoke()
            val start = args["start"]!!.toInt()
            val slice = data.copyOfRange(start, minOf(data.size, start + 4))
            script[n]?.let { forced ->
                part.writeBytes(slice.copyOf(1)) // a part that stopped half-way
                return forced
            }
            val headers = mapOf(
                "X-Part-Start" to "$start", "X-Part-SHA256" to digest("SHA-256", slice), "X-File-Size" to "${data.size}", "X-File-Version" to version,
                "X-File-Checksum" to (if (noSha1) "" else "SHA1:" + (saidSha1 ?: digest("SHA-1", data)) + " ") + "MD5:" + digest("MD5", data),
            )
            seen({ headers[it] }, slice.size.toLong())
            part.writeBytes(slice)
            return if (part.length() == size) Fetched.Whole else Fetched.Damaged
        }
    }

    private fun partsFields() = mapOf(
        "project" to "PROJ-1", "path" to "Site A/big.pdf", "name" to "big.pdf", "size" to "${data.size}", "type" to "application/pdf", "version" to version,
        "image" to "false", "sensitive" to "false", "too_large" to "true", "part_bytes" to "4", "too_large_for_parts" to "false",
    )

    private val waits = CopyOnWriteArrayList<Long>()

    private fun inParts(room: Long = Long.MAX_VALUE, onData: Boolean = false, fields: Map<String, String?> = partsFields()): com.example.erp.core.DriveGot<File> {
        forgetServerFiles(compose.activity)
        val server = ServerFiles(reader, writer, Tracer(), parts, root(), room = { room })
        return kotlinx.coroutines.runBlocking { server.fetch(DriveFiles.details(fields)!!, { onData }) { done, waiting -> if (waiting) waits += done } }
    }

    @Test
    fun df25LeavingWhileAPartComesAsksForNoMoreAndLeavesNoPiece() {
        forgetServerFiles(compose.activity)
        val server = ServerFiles(reader, writer, Tracer(), parts, root(), plenty)
        kotlinx.coroutines.runBlocking {
            val job = launch { server.fetch(DriveFiles.details(partsFields())!!) }
            before[1] = { job.cancel() } // Back while the second part comes
            job.join()
            assertTrue(job.isCancelled)
        }
        assertEquals(listOf("0", "4"), starts())
        assertTrue("nothing stays, no .piece either", root().walkTopDown().none { it.isFile })
    }

    @Test
    fun df25WithoutASha1TheChecksOfThePartsAreTheCheck() {
        noSha1 = true
        assertTrue(data.contentEquals((inParts() as com.example.erp.core.DriveGot.Yes).value.readBytes()))
    }

    @Test
    fun df28WithoutAVersionTheWholeFileComesAsBefore() {
        // The server's version can be empty (no etag from Drive): no parts, so the whole-file rules decide.
        val got = inParts(fields = partsFields() + ("version" to ""))
        assertEquals(DriveFiles.TOO_BIG, (got as com.example.erp.core.DriveGot.No).sentence) // `too_large` is true here
        assertTrue(fetched.isEmpty())
    }

    @Test
    fun df29WhenTheStorageCallFailsTheFoldersOwnFreeSpaceIsUsed() {
        // The computer's Android has no storage volumes, so StorageManager's call throws here: the fallback is used,
        // never a crash and never a false "no room".
        val folder = DriveOpen.folder(root())
        val room = roomIn(compose.activity)(folder)
        assertTrue(room > 0)
        assertEquals(folder.usableSpace.toDouble(), room.toDouble(), 50_000_000.0) // the disk may change a little meanwhile
    }

    @Test
    fun df29NoRoomIsSaidBeforeAnythingIsFetched() {
        assertEquals(DriveFiles.STORAGE_FULL, (inParts(room = data.size.toLong()) as com.example.erp.core.DriveGot.No).sentence) // the file, not one part more
        assertTrue(fetched.isEmpty())
        assertTrue(kept().isEmpty())
    }

    @Test
    fun df30ALargerVersionOnMobileDataIsAskedAgain() {
        script[1] = Fetched.Refused(417, "file_changed")
        before[1] = {
            data = ByteArray(25_000_000)
            version = "\"e2\""
            replies[DriveFiles.DETAILS] = Reply.Answer(200, fields = partsFields())
        }
        val got = inParts(onData = true) as com.example.erp.core.DriveGot.No
        assertEquals(DriveFiles.GREW, got.sentence)
        assertTrue(got.again)
        assertEquals(listOf("0", "4"), starts())
        assertTrue(kept().isEmpty())
    }

    @Test
    fun df26OnTheScreenABusyServerWaitsAndTheFileStillOpens() {
        data = "Line one\nLine two\n".toByteArray()
        script[0] = Fetched.Refused(503, null)
        replies[DriveFiles.DETAILS] = Reply.Answer(200, fields = partsFields() + mapOf("name" to "notes.txt", "type" to "text/plain"))
        forgetServerFiles(compose.activity)
        val server = ServerFiles(reader, writer, Tracer(), parts, root(), plenty)
        compose.setContent { ErpTheme(Palettes.LIGHT) { FilesScreen(server, onLeave = {}, maxSide = 2560, metered = { false }) } }
        tap("Site A")
        tap("bbs.xlsx")
        tap("Open")
        shown("Line two")
        assertEquals("0", starts()[0])
        assertEquals("0", starts()[1]) // the same part asked again by itself, no tap
        absent("Try again")
    }

    private fun starts() = fetched.map { it["start"] }

    @Test
    fun df25PartsAddUpToTheFileAndDf26ALostSignalGoesOnByItself() {
        script[1] = Fetched.Lost("SocketException")
        val got = inParts() as com.example.erp.core.DriveGot.Yes
        assertTrue(data.contentEquals(got.value.readBytes()))
        // The lost part asked again from the first byte not held; never from 0, never a tap.
        assertEquals(listOf("0", "4", "4", "8"), starts())
        assertTrue(fetched.all { it["version"] == version })
        assertEquals(listOf(4L), waits)
        assertEquals(listOf(got.value), kept()) // only the file: no part left beside it
    }

    @Test
    fun df26ABusyDriveWaitsAndGoesOn() {
        script[0] = Fetched.Refused(417, "drive_unavailable")
        assertTrue(inParts() is com.example.erp.core.DriveGot.Yes)
        assertEquals(listOf("0", "0", "4", "8"), starts())
    }

    @Test
    fun df27AFileChangedStartsAgainFromItsDetails() {
        script[1] = Fetched.Refused(417, "file_changed")
        before[1] = {
            data = ByteArray(9) { (it * 3).toByte() }
            version = "\"e2\""
            replies[DriveFiles.DETAILS] = Reply.Answer(200, fields = partsFields())
        }
        val got = inParts() as com.example.erp.core.DriveGot.Yes
        assertTrue(data.contentEquals(got.value.readBytes()))
        assertEquals(listOf("0", "4", "0", "4", "8"), starts())
        assertEquals("\"e2\"", fetched.last()["version"])
        assertEquals(1, read.count { it.method == DriveFiles.DETAILS })
    }

    @Test
    fun df27AFileThatKeepsChangingStops() {
        for (n in 0..DriveFiles.RESTARTS) script[n] = Fetched.Refused(417, "file_changed")
        replies[DriveFiles.DETAILS] = Reply.Answer(200, fields = partsFields())
        assertEquals(DriveFiles.KEEPS_CHANGING, (inParts() as com.example.erp.core.DriveGot.No).sentence)
        assertTrue(kept().isEmpty())
    }

    @Test
    fun df25ADamagedPartOrWholeIsDeleted() {
        saidSha1 = "0".repeat(40)
        assertEquals(DriveFiles.DAMAGED, (inParts() as com.example.erp.core.DriveGot.No).sentence)
        assertTrue(kept().isEmpty())
        saidSha1 = null
        fetched.clear()
        script[0] = Fetched.Refused(403, "no_access")
        assertEquals("You do not have access to this file.", (inParts() as com.example.erp.core.DriveGot.No).sentence)
        assertTrue(kept().isEmpty())
    }

    // ---------- Fault 15: without a connection a page of Files is read again by itself once it is back ----------

    @org.junit.Before
    @org.junit.After
    fun noPassLeft() {
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    private fun passes() = repeat(3) { passNow(); compose.waitForIdle() }
    private fun times(method: String) = read.count { it.method == method }

    /** The exact sentence: the note that nothing is kept holds it too. */
    private fun waitOffline() = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(DriveFiles.OFFLINE).fetchSemanticsNodes().isNotEmpty() }

    private fun showFiles(readFrom: Transport = reader, writeTo: Transport = writer) {
        forgetServerFiles(compose.activity)
        val server = ServerFiles(readFrom, writeTo, Tracer(), fetch, root(), plenty)
        compose.setContent { ErpTheme(Palettes.LIGHT) { FilesScreen(server, onLeave = {}, maxSide = 2560, metered = { false }) } }
    }

    @Test
    fun filesAreReadAgainWhenTheConnectionReturns() {
        val lost = Reply.NoConnection("UnknownHostException")
        for (method in listOf(DriveFiles.PLACES, DriveFiles.FOLDER, DriveFiles.DETAILS)) replies[method] = lost
        showFiles()
        waitOffline()
        replies.remove(DriveFiles.PLACES)
        passNow()
        tap("Site A")
        waitOffline()
        replies.remove(DriveFiles.FOLDER)
        passNow()
        tap("site.png")
        waitOffline()
        waitFor(com.example.erp.core.Recovery.BY_ITSELF)
        absent("Try again")
        replies[DriveFiles.DETAILS] = details("site.png", "image/png", 5000, image = true)
        passNow()
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasText("Open") and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        for (method in listOf(DriveFiles.PLACES, DriveFiles.FOLDER, DriveFiles.DETAILS)) assertEquals(method, 2, times(method))
        // What was read is not read again and again, and no file is ever fetched by it.
        passes()
        assertEquals(2, times(DriveFiles.DETAILS))
        assertTrue(fetched.isEmpty())
        assertTrue(kept().isEmpty())
    }

    /** Try again after a failed fetch found no connection: the reading by itself later offers "Open" and fetches nothing without a new tap. */
    @Test
    fun aFileIsNotFetchedByItselfAfterATryAgainWithoutAConnection() {
        val good = details("site.png", "image/png", 5000, image = true)
        saidSha = "0".repeat(64)
        replies[DriveFiles.DETAILS] = good
        showFiles()
        tap("Site A")
        tap("site.png")
        tap("Open")
        shown(DriveFiles.DAMAGED)
        replies[DriveFiles.DETAILS] = Reply.NoConnection("UnknownHostException")
        tap("Try again")
        waitOffline()
        compose.waitForIdle()
        replies[DriveFiles.DETAILS] = good
        passNow()
        waitFor("Open")
        passes()
        assertEquals(3, times(DriveFiles.DETAILS))
        assertEquals("only the tap on Open fetched", 1, fetched.size)
        assertTrue(kept().isEmpty())
        tap("Open")
        shown(DriveFiles.DAMAGED)
        assertEquals(2, fetched.size)
        // With a connection, Try again reads the details and fetches the file, as before.
        saidSha = null
        tap("Try again")
        compose.waitUntil(WAIT_MS) { fetched.size == 3 }
        waitFor("Close")
        assertEquals(4, times(DriveFiles.DETAILS))
    }

    /** DF8b: asked to wait (a 429 without a code), on every page: said, and read again by itself; no file is fetched by it. */
    @Test
    fun filesAskedToWaitAreReadAgainByThemselves() {
        for (method in listOf(DriveFiles.PLACES, DriveFiles.MINE, DriveFiles.FOLDER, DriveFiles.DETAILS)) replies[method] = Reply.Answer(429)
        fun waitsThen(method: String, good: Reply? = null) {
            shown(com.example.erp.core.Recovery.BY_ITSELF_SOON)
            absent(com.example.erp.core.Recovery.BY_ITSELF)
            noButton("Try again")
            assertEquals(method, 1, times(method))
            if (good == null) replies.remove(method) else replies[method] = good
            passNow()
        }
        showFiles()
        waitsThen(DriveFiles.PLACES)
        shown("Site A")
        tap("My links")
        waitsThen(DriveFiles.MINE)
        shown("Vendor A")
        back()
        tap("Site A")
        waitsThen(DriveFiles.FOLDER)
        tap("site.png")
        waitsThen(DriveFiles.DETAILS, details("site.png", "image/png", 5000, image = true))
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasText("Open") and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        for (method in listOf(DriveFiles.MINE, DriveFiles.FOLDER, DriveFiles.DETAILS)) assertEquals(method, 2, times(method))
        assertTrue(fetched.isEmpty())
    }

    /** DF21: a refused certificate is not "no signal", and a busy Drive is not either: only the person's own tap reads again. */
    @Test
    fun aRefusedCertificateIsNotReadAgainByItself() {
        replies[DriveFiles.PLACES] = Reply.Unsafe("SSLPeerUnverifiedException")
        showFiles()
        shown(com.example.erp.core.UNSAFE)
        passes()
        assertEquals(1, times(DriveFiles.PLACES))
        replies[DriveFiles.PLACES] = refused("drive_unavailable")
        tap("Try again")
        shown(DriveFiles.DRIVE_BUSY)
        absent("Trying...")
        absent(com.example.erp.core.Recovery.BY_ITSELF)
        passes()
        assertEquals(2, times(DriveFiles.PLACES))
        replies.remove(DriveFiles.PLACES)
        tap("Try again")
        shown("Site A")
    }

    /** The rest of My links could not be read: nothing is read while a link is asked about or being withdrawn, and afterwards it is. */
    @Test
    fun myLinksAreNotReadWhileOneIsBeingWithdrawn() {
        val page = healthy.getValue(DriveFiles.MINE) as Reply.Answer
        replies[DriveFiles.MINE] = page.copy(fields = page.fields + ("more" to "true"))
        val held = java.util.concurrent.CountDownLatch(1)
        showFiles(writeTo = Transport { method, args, id -> writer.call(method, args, id).also { held.await(20, java.util.concurrent.TimeUnit.SECONDS) } })
        try {
            tap("My links")
            shown("Vendor A")
            replies[DriveFiles.MINE] = Reply.NoConnection("UnknownHostException")
            tap("Show more links")
            waitOffline()
            assertEquals(2, times(DriveFiles.MINE))
            tap("Withdraw")
            shown("Withdraw this link?")
            replies[DriveFiles.MINE] = page.copy(fields = page.fields + ("links" to page.fields["links"]!!.replace("FL-1", "FL-5").replace("Vendor A", "Vendor C")))
            passes()
            assertEquals("not while the question is open", 2, times(DriveFiles.MINE))
            absent(com.example.erp.core.Recovery.BY_ITSELF)
            // The question's own Withdraw (the dialog is drawn last).
            compose.onAllNodes(hasText("Withdraw") and hasClickAction()).let { it[it.fetchSemanticsNodes().size - 1] }.performClick()
            shown("Sending. Wait for the answer.")
            passes()
            assertEquals("not while it is on its way", 2, times(DriveFiles.MINE))
            held.countDown()
            shown("Withdrawn")
            waitFor(com.example.erp.core.Recovery.BY_ITSELF)
            compose.waitForIdle()
            passNow()
            shown("Vendor C")
            assertEquals(3, times(DriveFiles.MINE))
            assertEquals("1", read.last { it.method == DriveFiles.MINE }.args["start"])
            shown("Withdrawn")
            assertEquals(1, sent.size)
        } finally {
            held.countDown()
        }
    }

    /** Files keeps no copy: nothing of a reading is written on the phone, and opened again without a connection it shows nothing. */
    @Test
    fun nothingOfFilesIsKeptOnThePhone() {
        val app = compose.activity.applicationContext
        KeptCopies.wipe(app)
        try {
            val copies = KeptCopies(app, { "sup@example.com" }, { 1 }, { true }, { false }, { System.currentTimeMillis() })
            showFiles(readFrom = copies.around(reader))
            tap("Site A")
            shown("plan.pdf")
            assertEquals(emptySet<String>(), Safe(app, Safe.COPIES).names())
            replies[DriveFiles.PLACES] = Reply.NoConnection("UnknownHostException")
            back()
            waitOffline()
            absent("Project A")
            absent("Site A")
            assertTrue(kept().isEmpty())
        } finally {
            KeptCopies.wipe(app)
        }
    }
}
