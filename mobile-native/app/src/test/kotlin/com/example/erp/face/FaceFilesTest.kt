package com.example.erp.face

import com.example.erp.app.Fetched
import com.example.erp.app.HttpTransport
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import java.net.URI
import java.nio.file.Files
import kotlin.concurrent.thread
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * The face files on the phone (P135; core FaceAddon A10 to A17): a file request against a pretend server on this
 * computer continues a part file, refuses what is not the asked bytes, keeps what came before a lost connection; and a
 * downloaded file that no longer has its checked sum is deleted, never loaded.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class FaceFilesTest {
    private val id = "req_0123456789abcdef"
    private val file = "0123456789".toByteArray()

    /** Answers one request with [head] and [body]; [cut] sends only that many bytes of the body, then closes. */
    private class Pretend(head: String, body: ByteArray, cut: Int = body.size) : AutoCloseable {
        private val socket = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))
        @Volatile var request = ""
        private val worker = thread {
            runCatching {
                socket.accept().use { client ->
                    val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                    val seen = StringBuilder()
                    while (true) {
                        val line = input.readLine() ?: break
                        if (line.isEmpty()) break
                        seen.appendLine(line)
                    }
                    request = seen.toString()
                    val out = client.getOutputStream()
                    out.write("$head\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n".toByteArray() + body.copyOf(cut))
                    out.flush()
                }
            }
        }
        val base: String get() = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()

        override fun close() {
            worker.join(3000)
            socket.close()
        }
    }

    private fun part(have: Int) = Files.createTempDirectory("part").toFile().let { File(it, "m.part").apply { writeBytes(file.copyOf(have)) } }

    private fun fetch(server: Pretend, part: File, size: Long = 10) =
        HttpTransport(server.base) { "token-abc" }.fetch("token-abc", "custom_hr.face_api.face_addon_file", mapOf("name" to "m"), part, size, id)

    @Test
    fun aPartFileIsContinuedWithTheExactRange() {
        val p = part(4)
        Pretend("HTTP/1.1 206 Partial\r\nContent-Range: bytes 4-9/10", file.copyOfRange(4, 10)).use { s ->
            assertEquals(Fetched.Whole, fetch(s, p))
            assertTrue(s.request, s.request.contains("Range: bytes=4-"))
            assertTrue(s.request, s.request.contains("Authorization: Bearer token-abc"))
            assertTrue(s.request, s.request.startsWith("GET /api/method/custom_hr.face_api.face_addon_file?name=m HTTP/1.1"))
        }
        assertArrayEquals(file, p.readBytes())
    }

    @Test
    fun aServerThatSendsTheWholeFileStartsThePartAgain() {
        val p = part(4).apply { writeBytes("XXXX".toByteArray()) }
        Pretend("HTTP/1.1 200 OK", file).use { s -> assertEquals(Fetched.Whole, fetch(s, p)) }
        assertArrayEquals(file, p.readBytes())
    }

    @Test
    fun aLostConnectionKeepsWhatCameAndTheNextTryAsksForTheRest() {
        val p = part(4)
        Pretend("HTTP/1.1 206 Partial\r\nContent-Range: bytes 4-9/10", file.copyOfRange(4, 10), cut = 3).use { s ->
            assertTrue(fetch(s, p) is Fetched.Lost)
        }
        assertArrayEquals(file.copyOf(7), p.readBytes())
        Pretend("HTTP/1.1 206 Partial\r\nContent-Range: bytes 7-9/10", file.copyOfRange(7, 10)).use { s ->
            assertEquals(Fetched.Whole, fetch(s, p))
            assertTrue(s.request.contains("Range: bytes=7-"))
        }
        assertArrayEquals(file, p.readBytes())
    }

    @Test
    fun anotherRangeOrMoreThanTheSizeIsDamagedAndDeleted() {
        val p = part(4)
        Pretend("HTTP/1.1 206 Partial\r\nContent-Range: bytes 5-9/10", file.copyOfRange(5, 10)).use { s -> assertEquals(Fetched.Damaged, fetch(s, p)) }
        assertFalse(p.exists())
        val q = part(0)
        Pretend("HTTP/1.1 200 OK", file + file).use { s -> assertEquals(Fetched.Damaged, fetch(s, q)) }
        assertFalse(q.exists())
    }

    @Test
    fun aRangeThatDoesNotFitDeletesThePart() {
        val p = part(4)
        Pretend("HTTP/1.1 416 Range Not Satisfiable", ByteArray(0)).use { s -> assertEquals(Fetched.RangeRefused, fetch(s, p)) }
        assertFalse(p.exists())
    }

    @Test
    fun aFileTheServerNoLongerOffersIsRefusedWithItsCode() {
        val p = part(0)
        Pretend("HTTP/1.1 404 Not Found\r\nContent-Type: application/json", """{"code": "file_not_found"}""".toByteArray()).use { s ->
            assertEquals(Fetched.Refused(404, "file_not_found"), fetch(s, p))
        }
    }

    @Test
    fun aDownloadedFileWithAnotherSumIsDeletedNeverLoaded() {
        val app = RuntimeEnvironment.getApplication()
        FaceFiles.deleteAll(app)
        val root = FaceFiles.dir(app)
        val dir = File(root, "files").apply { mkdirs() }
        val abc = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        File(dir, "MiniFASNetV2_float32.tflite").writeBytes("abd".toByteArray())
        File(root, "kept.json").writeText("""{"MiniFASNetV2_float32.tflite": {"sha256": "$abc", "size": 3}}""")
        assertThrows(IllegalStateException::class.java) { FaceFiles.bytes(app, "MiniFASNetV2_float32.tflite") }
        assertFalse(File(dir, "MiniFASNetV2_float32.tflite").exists())
        assertFalse(FaceFiles.kept(app).containsKey("MiniFASNetV2_float32.tflite"))
        // The right bytes are used.
        FaceFiles.deleteAll(app)
        dir.mkdirs()
        File(dir, "MiniFASNetV2_float32.tflite").writeBytes("abc".toByteArray())
        File(root, "kept.json").writeText("""{"MiniFASNetV2_float32.tflite": {"sha256": "$abc", "size": 3}}""")
        assertEquals(3, FaceFiles.bytes(app, "MiniFASNetV2_float32.tflite").remaining())
        assertFalse("the engine's other files are missing: not ready", FaceFiles.ready(app))
        FaceFiles.deleteAll(app)
    }

    @Test
    fun aWipeTakesTheFacesTheRegistrationAndWhatTheNextPieceKeeps() {
        val app = RuntimeEnvironment.getApplication()
        val id = PhoneFaces.deviceId(app)
        assertEquals("the install's ID is made once", id, PhoneFaces.deviceId(app))
        assertTrue(id.length in 16..80)
        val held = File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        File(held, "faces.sealed").writeText("x")
        var outbox = false
        val more = { _: android.content.Context -> outbox = true }
        PhoneFaces.onWipe += more
        PhoneFaces.wipe(app)
        PhoneFaces.onWipe -= more
        assertFalse(held.exists())
        assertTrue(outbox)
        assertFalse("nothing held: no marking", PhoneFaces.markable(app))
        assertEquals("the install's ID stays", id, PhoneFaces.deviceId(app))
    }
}
