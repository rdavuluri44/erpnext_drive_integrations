package com.example.erp.app

import com.example.erp.core.DrawnFence
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import java.io.File
import java.nio.file.Files
import java.security.MessageDigest
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * The site maps on the phone (b144) against a pretend server: fetched once per version and checked, kept sealed (never
 * the plain bytes at rest), the kept one used without an answer, a damaged file refused, "not ready" removes the kept
 * one, close deletes the open copies, a locked app opens nothing.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SiteMapsTest {
    private val bytes = "PMTiles-pretend-site-picture".toByteArray()
    private val sha = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(java.util.Locale.ROOT, it) }
    private val key = ByteArray(32) { it.toByte() }
    private val dir: File = Files.createTempDirectory("site-maps").toFile()

    @Volatile
    private var answer: Reply = ready("v1")
    private var fetches = 0
    private var served = bytes
    private var locked = false

    private fun ready(version: String) = Reply.Answer(
        200,
        fields = mapOf(
            "ok" to "true", "site" to "SITE-A",
            "map" to org.json.JSONObject().put("url", "/api/method/m.site_map_file?site=SITE-A&v=$version").put("version", version)
                .put("bounds", org.json.JSONArray(listOf(77.5, 12.9, 77.6, 13.0))).put("made_at", "2026-11-12 10:00:00").put("size_bytes", bytes.size)
                .put("sha256", sha).toString(),
        ),
    )

    private val maps = ServerSiteMaps(
        Transport { method, args, _ -> assertEquals(DrawnFence.SITE_MAP, method); assertTrue(args["site"]!!.startsWith("SITE-")); answer },
        { method, args, part, size ->
            assertEquals("m.site_map_file", method)
            assertEquals(bytes.size.toLong(), size)
            assertEquals("SITE-A", args["site"])
            fetches++
            part.writeBytes(served)
            Fetched.Whole
        },
        dir,
        { use -> if (locked) null else use(key) },
    )

    private fun stored() = dir.listFiles().orEmpty().filter { it.isFile }

    @Test
    fun aMapIsFetchedOnceCheckedAndKeptSealed() {
        val got = maps.open("SITE-A") as SiteMapGot.Ready
        assertArrayEquals(bytes, got.file.readBytes())
        assertFalse(got.fromCopy)
        assertEquals("Contains modified Copernicus Sentinel data 2026", got.map.credit)
        assertEquals(2, stored().size)
        stored().forEach { f -> assertFalse("${f.name} is sealed", String(f.readBytes(), Charsets.ISO_8859_1).contains("PMTiles")) }
        maps.open("SITE-A")
        assertEquals("the same version is not fetched again", 1, fetches)
        answer = ready("v2")
        maps.open("SITE-A")
        assertEquals(2, fetches)
    }

    /** The buildings in the file reach the page, also from the kept copy; this test's other files have none. */
    @Test
    fun theFilesBuildingsComeWithTheMap() {
        assertEquals(null, (maps.open("SITE-A") as SiteMapGot.Ready).shapes)
        val file = SiteShapesTest.file(SiteShapesTest.ONE)
        val digest = MessageDigest.getInstance("SHA-256").digest(file).joinToString("") { "%02x".format(java.util.Locale.ROOT, it) }
        val fields = org.json.JSONObject((ready("v2") as Reply.Answer).fields["map"] as String).put("size_bytes", file.size).put("sha256", digest)
        var reply: Reply = Reply.Answer(200, fields = mapOf("ok" to "true", "site" to "SITE-A", "map" to fields.toString()))
        val other = ServerSiteMaps(Transport { _, _, _ -> reply }, { _, _, part, _ -> part.writeBytes(file); Fetched.Whole }, Files.createTempDirectory("blocks").toFile(), { use -> use(key) })
        assertTrue((other.open("SITE-A") as SiteMapGot.Ready).shapes != null)
        reply = Reply.NoConnection("timeout", sent = false)
        assertTrue((other.open("SITE-A") as SiteMapGot.Ready).let { it.fromCopy && it.shapes != null })
    }

    @Test
    fun withoutAnAnswerTheKeptMapIsUsed() {
        maps.open("SITE-A")
        answer = Reply.NoConnection("timeout", sent = false)
        val got = maps.open("SITE-A") as SiteMapGot.Ready
        assertTrue(got.fromCopy)
        assertArrayEquals(bytes, got.file.readBytes())
        assertEquals(SiteMapGot.NoAnswer, maps.open("SITE-B"))
    }

    @Test
    fun aDamagedFileIsRefused() {
        served = "something else".toByteArray()
        assertEquals(SiteMapGot.Failed(ServerSiteMaps.DAMAGED), maps.open("SITE-A"))
        assertTrue(stored().isEmpty())
    }

    @Test
    fun notReadyRemovesTheKeptMap() {
        maps.open("SITE-A")
        answer = Reply.Answer(200, fields = mapOf("ok" to "true", "site" to "SITE-A", "map" to null))
        assertEquals(SiteMapGot.NotReady, maps.open("SITE-A"))
        assertTrue(stored().isEmpty())
    }

    /** Only the server's own word removes the kept map: never a busy server, a limit or a page from something in between. */
    @Test
    fun aPassingAnswerKeepsTheMapAndTheServersOwnRefusalRemovesIt() {
        maps.open("SITE-A")
        for (passing in listOf(Reply.Answer(408), Reply.Answer(429), Reply.Answer(404), Reply.Answer(403), Reply.Answer(503), Reply.Answer(200), Reply.Answer(409, fields = mapOf("code" to "busy")))) {
            answer = passing
            val got = maps.open("SITE-A")
            assertTrue("$passing: $got", got is SiteMapGot.Ready && got.fromCopy)
            assertEquals("$passing", SiteMapGot.NoAnswer, maps.open("SITE-B"))
            assertEquals("$passing", 2, stored().size)
        }
        for ((status, code) in listOf(403 to "not_allowed", 409 to "site_unknown")) {
            answer = ready("v1")
            maps.open("SITE-A")
            answer = Reply.Answer(status, fields = mapOf("ok" to "false", "code" to code))
            assertEquals(code, SiteMapGot.NotReady, maps.open("SITE-A"))
            assertTrue(code, stored().isEmpty())
        }
    }

    @Test
    fun closeDeletesTheOpenCopiesAndRemoveTheKeptMap() {
        val got = maps.open("SITE-A") as SiteMapGot.Ready
        maps.close()
        assertFalse(got.file.exists())
        maps.remove("SITE-A")
        assertTrue(stored().isEmpty())
    }

    @Test
    fun aLockedAppOpensNothing() {
        locked = true
        assertEquals(SiteMapGot.Failed(ServerSiteMaps.LOCKED), maps.open("SITE-A"))
    }

    @Test
    fun leftoversGoAtOpenAndStorageTroubleIsSaid() {
        File(dir, "open").mkdirs()
        val stale = File(dir, "open/old.pmtiles").apply { writeText("x") }
        val part = File(dir, "cut.part").apply { writeText("x") }
        maps.open("SITE-A")
        assertFalse(stale.exists())
        assertFalse(part.exists())
        val full = ServerSiteMaps(Transport { _, _, _ -> answer }, { _, _, _, _ -> throw java.io.IOException("no space") }, Files.createTempDirectory("full").toFile(), { use -> use(key) })
        assertEquals(SiteMapGot.Failed(ServerSiteMaps.NO_ROOM), full.open("SITE-A"))
    }

    // The Opus review of 6e5997a0 (1): a wipe never waits for a download, and nothing is written after it.
    @Test
    fun aWipeNeverWaitsForADownloadAndNothingIsWrittenAfterIt() {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        val folder = ServerSiteMaps.dir(app)
        val inFetch = java.util.concurrent.CountDownLatch(1)
        val release = java.util.concurrent.CountDownLatch(1)
        val slow = ServerSiteMaps(
            Transport { _, _, _ -> answer },
            { _, _, part, _ ->
                inFetch.countDown()
                release.await(10, java.util.concurrent.TimeUnit.SECONDS)
                part.parentFile!!.mkdirs() // the download goes on writing after the wipe
                part.writeBytes(served)
                Fetched.Whole
            },
            folder,
            { use -> use(key) },
        )
        var got: SiteMapGot? = null
        val opening = Thread { got = slow.open("SITE-A") }.apply { start() }
        assertTrue(inFetch.await(10, java.util.concurrent.TimeUnit.SECONDS))
        val started = System.nanoTime()
        ServerSiteMaps.wipe(app)
        assertTrue("the wipe did not wait for the download", System.nanoTime() - started < 2_000_000_000L)
        release.countDown()
        opening.join(10_000)
        assertEquals(SiteMapGot.NoAnswer, got)
        assertEquals("no map, info, part or open copy after the wipe", emptyList<String>(), folder.walkTopDown().filter { it.isFile }.map { it.name }.toList())
    }

    // The Opus review of 894e9bb8 (6): a slow write (an old phone's storage) never holds back a wipe; nothing stays.
    @Test
    fun aSlowWriteNeverHoldsBackAWipe() {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        val folder = ServerSiteMaps.dir(app)
        val inWrite = java.util.concurrent.CountDownLatch(1)
        val release = java.util.concurrent.CountDownLatch(1)
        val slow = ServerSiteMaps(
            Transport { _, _, _ -> answer },
            { _, _, part, _ -> part.writeBytes(served); Fetched.Whole },
            folder,
            { use -> use(key) },
            { file, data ->
                if (file.name.endsWith(".map.tmp")) {
                    inWrite.countDown()
                    release.await(10, java.util.concurrent.TimeUnit.SECONDS)
                }
                file.writeBytes(data)
            },
        )
        var got: SiteMapGot? = null
        val opening = Thread { got = slow.open("SITE-A") }.apply { start() }
        assertTrue(inWrite.await(10, java.util.concurrent.TimeUnit.SECONDS))
        val started = System.nanoTime()
        ServerSiteMaps.wipe(app)
        assertTrue("the wipe did not wait for the write", System.nanoTime() - started < 2_000_000_000L)
        release.countDown()
        opening.join(10_000)
        assertEquals("a wipe during the opening is no answer, not a storage sentence", SiteMapGot.NoAnswer, got)
        assertEquals(emptyList<String>(), folder.walkTopDown().filter { it.isFile }.map { it.name }.toList())
    }

    /** B1 (the Opus review of P298): the phone's wipe takes every kept map, its sealed details and any open copy. */
    @Test
    fun theWipeTakesTheSiteMapsFolder() {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        val folder = ServerSiteMaps.dir(app)
        File(folder, "open").mkdirs()
        File(folder, "a.map").writeText("sealed")
        File(folder, "a.info").writeText("sealed")
        File(folder, "open/x.pmtiles").writeText("plain")
        DrawnWaiting.count = 1
        assertTrue("P323: the maps' part was done", Safe.wipe(app))
        assertEquals("the drawn fences that waited were in the safe", 0, DrawnWaiting.count)
        assertFalse(folder.exists())
    }
}
