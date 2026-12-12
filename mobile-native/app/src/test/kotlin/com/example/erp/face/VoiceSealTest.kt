package com.example.erp.face

import com.example.erp.app.Session
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLog

/**
 * b64: a sentence the voice keeps can say a worker's name, so it is sealed like every other store (L2), and a word
 * left out of the voice never reaches the phone's log (S3).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class VoiceSealTest {
    private val app = RuntimeEnvironment.getApplication()
    private val dir get() = File(app.filesDir, "voice").also { it.mkdirs() }
    private val samples = FloatArray(300) { it / 300f }
    private val clear = ByteBuffer.allocate(samples.size * 4).order(ByteOrder.LITTLE_ENDIAN).also { it.asFloatBuffer().put(samples) }.array()

    @Before
    fun open() {
        Store.wipe(app)
        Session.open(ByteArray(32) { 7 })
    }

    @After
    fun lock() = Session.lock()

    @Test
    fun aKeptSentenceIsSealedReadBackAndWipedWithTheFaces() {
        val file = File(dir, "a.f32")
        Kokoro.writeMade(file, samples, Kokoro.madeToken())
        assertFalse("never the sound in the clear", file.readBytes().contentEquals(clear))
        assertArrayEquals(samples, Kokoro.readMade(file), 0f)
        Store.wipe(app)
        assertFalse("gone with every wipe of the face data", file.exists())
    }

    @Test
    fun lockedNothingIsKeptOrRead() {
        val file = File(dir, "b.f32")
        Kokoro.writeMade(file, samples, Kokoro.madeToken())
        Session.lock()
        assertNull("unreadable while locked", Kokoro.readMade(file))
        assertTrue("kept for later", file.exists())
        val other = File(dir, "c.f32")
        Kokoro.writeMade(other, samples, Kokoro.madeToken())
        assertFalse("not kept while locked: never in the clear", other.exists())
    }

    @Test
    fun anOtherKeyAClearOrAMovedFileIsDeleted() {
        val file = File(dir, "d.f32")
        Kokoro.writeMade(file, samples, Kokoro.madeToken())
        val moved = File(dir, "e.f32").also { file.copyTo(it) }
        assertNull("the name is bound into the seal", Kokoro.readMade(moved))
        assertFalse(moved.exists())
        Session.lock()
        Session.open(ByteArray(32) { 8 }) // the key made anew
        assertNull(Kokoro.readMade(file))
        assertFalse("sealed with an erased key: deleted", file.exists())
        val old = File(dir, "f.f32").also { it.writeBytes(clear) } // kept in the clear by an older version
        assertNull(Kokoro.readMade(old))
        assertFalse(old.exists())
    }

    @Test
    fun aWordLeftOutIsCountedNeverNamed() {
        ShadowLog.clear()
        Kokoro(app).sounds("Recognised, Zyxwqa Pqrvb. Thank you.") // no dictionary loaded: every word is left out
        val logs = ShadowLog.getLogsForTag("Kokoro").map { it.msg }
        assertTrue(logs.toString(), logs.any { it.startsWith("5 word(s) not in the dictionary") })
        assertTrue("no word in the log", logs.none { it.contains("Zyxwqa") || it.contains("Pqrvb") })
    }

    @Test
    fun aSentencesFileNameIsKeyedNotAPlainHashOfItsSounds() {
        val name = Kokoro.madeName("ˈbɑlə", "af_heart", 0.95f)
        assertNotNull(name)
        assertEquals("the same under the same key", name, Kokoro.madeName("ˈbɑlə", "af_heart", 0.95f))
        assertNotEquals(name, Kokoro.madeName("ˈɹʌvi", "af_heart", 0.95f))
        val plain = MessageDigest.getInstance("SHA-256").digest("af_heart|0.95|ˈbɑlə".toByteArray()).joinToString("") { "%02x".format(it) }
        assertFalse("no plain hash of the sounds", plain.startsWith(name!!.removeSuffix(".f32")))
        val data = ByteArray(32) { 7 }
        assertFalse("the names' key is drawn from the data key, never the data key", Kokoro.nameKey(data).contentEquals(data))
        val direct = javax.crypto.Mac.getInstance("HmacSHA256").apply { init(javax.crypto.spec.SecretKeySpec(data, "HmacSHA256")) }
            .doFinal("af_heart|0.95|ˈbɑlə".toByteArray()).take(16).joinToString("") { "%02x".format(it) } + ".f32"
        assertNotEquals("not keyed with the data key itself", direct, name)
        assertArrayEquals(com.example.erp.core.FacePhone.hkdf(data, ByteArray(0), "voice file names".toByteArray(), 32), Kokoro.nameKey(data))
        Session.lock()
        assertNull("no name while locked: made, not kept", Kokoro.madeName("ˈbɑlə", "af_heart", 0.95f))
        Session.open(ByteArray(32) { 8 })
        assertNotEquals("another key, another name", name, Kokoro.madeName("ˈbɑlə", "af_heart", 0.95f))
    }

    @Test
    fun aSentenceMadeDuringAWipeIsNotWrittenAfterIt() {
        val file = File(dir, "g.f32")
        val token = Kokoro.madeToken() // the sentence starts being made
        Store.wipe(app) // a sign-out meanwhile
        Kokoro.writeMade(file, samples, token)
        assertFalse("not kept after the wipe", file.exists())
        assertTrue("no part file left", dir.listFiles().orEmpty().none { it.name.endsWith(".part") })
        Kokoro.writeMade(file, samples, Kokoro.madeToken())
        assertTrue("a sentence begun after the wipe is kept", file.exists())
    }

    @Test
    fun anOldVersionsClearFilesGoAtLoadEvenWhenTheEngineCannotStart() {
        File(dir, "version").writeText("5.12")
        val old = File(dir, "0123456789abcdef01234567.f32").also { it.writeBytes(clear) }
        runCatching { Kokoro(app).load() } // the PC has no ONNX Runtime: load() fails after emptying
        assertFalse("the clear sentence of before is gone", old.exists())
        assertEquals(Kokoro.VERSION, File(dir, "version").readText())
        val kept = File(dir, "h.f32")
        Kokoro.writeMade(kept, samples, Kokoro.madeToken())
        runCatching { Kokoro(app).load() }
        assertTrue("the same version keeps its sentences", kept.exists())
    }
}
