package com.example.erp.core

import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** One test per row of the path table in HeldFaces.kt (H rows). Made-up workers and numbers only. */
class HeldFacesTest {
    private fun template(seed: Int) = FloatArray(512) { (it * 0.001f + seed) / 7f }

    private fun standing(employee: String) = Standing(
        employee, attempts = 1, attemptsNeeded = 3, reregistrationOpen = false, nextCountsAt = "2026-12-01 10:00:00", nextCountsInMinutes = null,
        reregistrationEarliestAt = null, firstAttemptAt = "2026-11-30 09:00:00", picks = 0, picksLimit = 2, pickBlocked = false,
        failedChecksRecent = 1, failedChecksLimit = 5, markByHand = true, handMarks = 2, handMarksLimit = 4,
        reregistrationByHandMarks = false, reregistrationRequested = true,
    )

    private val set = FaceSet(
        version = 42, modelId = "model-a",
        workers = linkedMapOf(
            "EMP-0001" to FaceWorker("EMP-0001", "Test Worker One", listOf(template(1), template(2)), listOf(template(3))),
            "EMP-0002" to FaceWorker("EMP-0002", null, listOf(template(4)), emptyList()),
        ),
        standing = linkedMapOf("EMP-0001" to standing("EMP-0001")),
    )

    @Test
    fun h1TheHeldSetComesBackAsItWas() {
        val back = HeldFaces.decode(HeldFaces.encode(set))!!
        assertEquals(42L, back.version)
        assertEquals("model-a", back.modelId)
        assertEquals(listOf("EMP-0001", "EMP-0002"), back.workers.keys.toList())
        val one = back.workers.getValue("EMP-0001")
        assertEquals("Test Worker One", one.name)
        assertNull(back.workers.getValue("EMP-0002").name)
        assertEquals(2, one.registration.size)
        assertArrayEquals(template(2), one.registration[1], 0f)
        assertArrayEquals(template(3), one.adaptive[0], 0f)
        assertEquals(0, back.workers.getValue("EMP-0002").adaptive.size)
        assertEquals(standing("EMP-0001"), back.standing.getValue("EMP-0001"))
        // The numbers as plain bytes: 2,048 a template, never Base64 in a text.
        assertEquals(true, HeldFaces.encode(set).size < 4 * 2048 + 1024)
        // A text of any length is written and read back: writing never fails on a long one.
        val long = FaceSet(1, "m".repeat(70_000), mapOf("EMP-0001" to FaceWorker("EMP-0001", "n".repeat(70_000), listOf(template(1)), emptyList())), emptyMap())
        assertEquals("n".repeat(70_000), HeldFaces.decode(HeldFaces.encode(long))!!.workers.getValue("EMP-0001").name)
    }

    @Test
    fun h2AnotherFormatOrNothingIsUnreadable() {
        assertNull(HeldFaces.decode(ByteArray(0)))
        assertNull(HeldFaces.decode("{\"version\":1}".toByteArray()))
        val other = ByteArrayOutputStream().also { DataOutputStream(it).apply { writeInt(13); write("held-faces.v0".toByteArray()) } }.toByteArray()
        assertNull(HeldFaces.decode(other + HeldFaces.encode(set).copyOfRange(17, HeldFaces.encode(set).size)))
    }

    @Test
    fun h3BytesCutShortOrWithMoreAfterTheEndAreUnreadable() {
        val bytes = HeldFaces.encode(set)
        assertNull(HeldFaces.decode(bytes.copyOf(bytes.size - 1)))
        assertNull(HeldFaces.decode(bytes.copyOf(bytes.size / 2)))
        assertNull(HeldFaces.decode(bytes + byteArrayOf(0)))
    }

    @Test
    fun h4ANumberThatIsNotFiniteIsUnreadable() {
        val bad = template(1).also { it[100] = Float.NaN }
        val damaged = FaceSet(1, "model-a", mapOf("EMP-0001" to FaceWorker("EMP-0001", null, listOf(bad), emptyList())), emptyMap())
        assertNull(HeldFaces.decode(HeldFaces.encode(damaged)))
        val infinite = template(1).also { it[0] = Float.POSITIVE_INFINITY }
        assertNull(HeldFaces.decode(HeldFaces.encode(FaceSet(1, "model-a", mapOf("EMP-0001" to FaceWorker("EMP-0001", null, emptyList(), listOf(infinite))), emptyMap()))))
    }

    @Test
    fun h5TheSameWorkerTwiceOrAStandingOfAWorkerNotHeldIsUnreadable() {
        // A map cannot hold one worker twice: the same worker under two keys writes it twice.
        val twice = FaceSet(1, "model-a", linkedMapOf("A" to FaceWorker("EMP-0001", null, listOf(template(1)), emptyList()), "B" to FaceWorker("EMP-0001", null, listOf(template(2)), emptyList())), emptyMap())
        assertNull(HeldFaces.decode(HeldFaces.encode(twice)))
        val stranger = FaceSet(1, "model-a", mapOf("EMP-0001" to FaceWorker("EMP-0001", null, listOf(template(1)), emptyList())), mapOf("EMP-0009" to standing("EMP-0009")))
        assertNull(HeldFaces.decode(HeldFaces.encode(stranger)))
    }

    @Test
    fun h6ACountThatDoesNotFitIsUnreadableAndNeverAllocated() {
        val bytes = HeldFaces.encode(set)
        // The worker count sits after the format word (4 + 13), the version (8) and the model (4 + 7).
        val at = 4 + 13 + 8 + 4 + 7
        for (count in listOf(-1, Int.MAX_VALUE)) {
            val damaged = bytes.copyOf()
            java.nio.ByteBuffer.wrap(damaged).putInt(at, count)
            assertNull(HeldFaces.decode(damaged))
        }
        // A template count far beyond the bytes: refused before any list is made.
        val first = at + 4 + 4 + 8 + 1 + 4 + 15
        val huge = bytes.copyOf().also { java.nio.ByteBuffer.wrap(it).putInt(first, 1_000_000) }
        assertNull(HeldFaces.decode(huge))
        // A text's length far beyond the bytes: refused the same way.
        val word = bytes.copyOf().also { java.nio.ByteBuffer.wrap(it).putInt(0, Int.MAX_VALUE) }
        assertNull(HeldFaces.decode(word))
    }
}
