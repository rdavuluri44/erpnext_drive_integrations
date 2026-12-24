package com.example.erp.core

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Base64
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row OF1-OF16 of [OwnFace]. Made-up users and employee IDs only. */
class OwnFaceTest {
    private inline fun <reified T> assertIs(v: Any?, why: String = ""): T {
        assertTrue("$why: $v", v is T)
        return v as T
    }

    private val me = "worker@example.com"

    private fun vector(seed: Int) = java.util.Random(seed.toLong()).let { r -> FloatArray(512) { r.nextGaussian().toFloat() } }

    private fun b64(v: FloatArray): String {
        val b = ByteBuffer.allocate(2048).order(ByteOrder.LITTLE_ENDIAN)
        v.forEach { b.putFloat(it) }
        return Base64.getEncoder().encodeToString(b.array())
    }

    /** A JSON list of texts, read back as the app's reader would. */
    private fun json(text: String): Any? = text.removePrefix("[").removeSuffix("]").split(",").filter { it.isNotBlank() }.map { it.trim().removeSurrounding("\"") }

    private fun answer(user: String = me, version: String = "7", templates: List<String> = listOf(b64(vector(1))), line: String = "0.6", days: String = "3") = mapOf(
        "user" to user, "registered" to "true", "employee" to "EMP-0001", "version" to version, "model_id" to OwnFace.MODEL_ID,
        "templates" to templates.joinToString(",", "[", "]") { "\"$it\"" }, "match_line" to line, "wipe_after_days" to days,
        "server_now_utc" to "2027-01-15T08:00:00+00:00",
    )

    private fun got(fields: Map<String, String?> = answer()) = (OwnFace.read(fields, me, null, ::json) as OwnFace.Answer.Got).data

    @Test fun of1_noOfferWithoutTheField() = assertNull(OwnFace.offer(null))

    @Test fun of2_theServersSentenceElseOurs() {
        assertEquals(OwnFace.CONSENT, OwnFace.offer(emptyMap<String, Any?>())!!.consentText)
        val o = OwnFace.offer(mapOf("consent_text" to "Keep it?", "consent_version" to 4))!!
        assertEquals("Keep it?", o.consentText)
        assertEquals("4", o.consentVersion)
        assertEquals(mapOf("version" to "7", "consent_version" to "4"), OwnFace.args("7", "4"))
        assertEquals(emptyMap<String, String?>(), OwnFace.args(null, null))
    }

    @Test fun of3_damagedOfferIsNone() {
        assertNull(OwnFace.offer(true))
        assertNull(OwnFace.offer(mapOf("consent_text" to 5)))
        assertNull(OwnFace.offer(mapOf("consent_version" to listOf(1))))
    }

    @Test fun of4_ownAnswerKept() {
        val d = got()
        assertEquals("EMP-0001", d.employee)
        assertEquals("7", d.version)
        assertEquals(3, d.wipeAfterDays)
        assertEquals(1, d.templates.size)
    }

    @Test fun of5_anotherPersonsDataIsNeverAccepted() {
        assertIs<OwnFace.Answer.Unreadable>(OwnFace.read(answer(user = "someone@example.com"), me, null, ::json))
        assertIs<OwnFace.Answer.Unreadable>(OwnFace.read(answer() - "user", me, null, ::json))
    }

    @Test fun of6_damagedFieldsAreUnreadable() {
        val bad = listOf(
            answer(templates = listOf("AAAA")), answer(templates = emptyList()), answer(templates = List(21) { b64(vector(it + 1)) }),
            answer(templates = listOf(b64(FloatArray(512)))), answer(line = "1.5"), answer(line = "0"), answer(days = "0"),
            answer(days = "x"), answer(days = "31"), answer() - "model_id", answer() - "version", answer() + ("registered" to "maybe"),
        )
        for (f in bad) assertIs<OwnFace.Answer.Unreadable>(OwnFace.read(f, me, null, ::json), f.toString())
    }

    @Test fun of7_notRegisteredIsNone() =
        assertEquals(OwnFace.Answer.None, OwnFace.read(mapOf("user" to me, "registered" to "false"), me, "7", ::json))

    @Test fun of8_unchangedOnlyForTheVersionHeld() {
        val f = mapOf("user" to me, "registered" to "true", "unchanged" to "true", "version" to "7", "wipe_after_days" to "3")
        assertEquals(OwnFace.Answer.Unchanged(3, null), OwnFace.read(f, me, "7", ::json))
        assertIs<OwnFace.Answer.Unreadable>(OwnFace.read(f, me, "6", ::json))
    }

    @Test fun of9_aNewVersionIsGot() {
        val a = OwnFace.read(answer(version = "8"), me, "7", ::json)
        assertEquals("8", assertIs<OwnFace.Answer.Got>(a).data.version)
    }

    @Test fun of10_aMatchSaysLooksLikeYou() = assertTrue(OwnFace.hint(vector(1), got(), "EMP-0001"))

    @Test fun of11_noMatchShowsNothingNeverRefuses() {
        val d = got()
        assertFalse(OwnFace.hint(vector(2), d, "EMP-0001"))
        assertFalse(OwnFace.hint(vector(1), d, "EMP-0002"))
        assertFalse(OwnFace.hint(null, d, "EMP-0001"))
        assertFalse(OwnFace.hint(FloatArray(512), d, "EMP-0001"))
        assertFalse(OwnFace.hint(vector(1), null, "EMP-0001"))
    }

    @Test fun of12_pastTheDaysDeletes() {
        assertEquals(OwnFace.Keep.DELETE, OwnFace.keep(FacePhone.Since(3 * 86_400_000L, false), 3))
        // A proven time already past the days deletes even while the clock is not trusted.
        assertEquals(OwnFace.Keep.DELETE, OwnFace.keep(FacePhone.Since(3 * 86_400_000L, true), 3))
    }

    @Test fun of13_anUntrustedClockLocks() = assertEquals(OwnFace.Keep.LOCK, OwnFace.keep(FacePhone.Since(1_000, true), 3))

    @Test fun of14_withinTheDaysIsUsed() = assertEquals(OwnFace.Keep.USE, OwnFace.keep(FacePhone.Since(86_400_000L, false), 3))

    @Test fun of15_keptBytesReadBackOrNothing() {
        val d = got()
        val back = OwnFace.decode(OwnFace.encode(d))!!
        assertEquals(listOf(d.user, d.employee, d.version, d.modelId), listOf(back.user, back.employee, back.version, back.modelId))
        assertTrue(d.templates[0].contentEquals(back.templates[0]))
        assertNull(OwnFace.decode(OwnFace.encode(d).copyOf(40)))
        assertNull(OwnFace.decode(OwnFace.encode(d) + 1))
        assertNull(OwnFace.decode(ByteArray(0)))
    }

    @Test fun of16_anotherModelIsNeverKeptOrCompared() {
        val other = answer() + ("model_id" to "another-model")
        assertIs<OwnFace.Answer.OtherModel>(OwnFace.read(other, me, "7", ::json))
        // Its templates may have another length: still "another model", not a damaged answer that leaves the copy.
        assertIs<OwnFace.Answer.OtherModel>(OwnFace.read(other + ("templates" to "[\"AAAA\"]"), me, "7", ::json))
        assertIs<OwnFace.Answer.Unreadable>(OwnFace.read(other + ("user" to "someone@example.com"), me, "7", ::json), "another person's answer decides nothing")
        assertEquals(OwnFace.Answer.None, OwnFace.read(other + ("registered" to "false"), me, "7", ::json))
        val d = got()
        val same = OwnFace.Data(d.user, d.employee, d.version, "another-model", d.templates, d.matchLine, d.wipeAfterDays)
        assertTrue(OwnFace.hint(vector(1), d, "EMP-0001"))
        assertFalse("the same numbers under another model's name", OwnFace.hint(vector(1), same, "EMP-0001"))
    }
}
