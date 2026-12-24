package com.example.erp.face

import com.example.erp.core.FaceLimits
import com.example.erp.core.FaceNumbers
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest

/** Every row of the path table on the PC: on made-up strangers in every run, and on the real stranger numbers the phone
 *  uses (no pictures) where the models folder is set. */
class RulesTest {
    /** P312: made-up numbers from a fixed seed, never a face. The cases need only strangers unlike each other, so CI runs all of them. */
    private fun madeUpStrangers(): Array<FloatArray> {
        val r = java.util.Random(312)
        return Array(200) { unit(FloatArray(AURA_SIZE) { r.nextGaussian().toFloat() }) }
    }

    // The real strangers are not in this repository: they come from a models folder, passed by app/build.gradle.kts
    // (-PerpFaceModelsForTests=<folder>, else a field build's erpFaceModels). Not set: the test is skipped, and says so
    // (plan of 1 Dec; the one skip in allowed-skips.txt). Set: the file must be there and match the app's own pin (Trial.kt STRANGERS_SHA256), or the test
    // fails (P309).
    private fun strangers(): Array<FloatArray> {
        val dir = System.getProperty("erpFaceModelsForTests").orEmpty()
        assumeTrue("SKIPPED: the face models folder is not set (run with -PerpFaceModelsForTests=<folder>); the rule cases did not run on the real strangers", dir.isNotEmpty())
        val file = File(dir, "strangers.bin")
        assertTrue("strangers.bin is not in the face models folder $dir; the 82 rule cases cannot run", file.isFile)
        val bytes = file.readBytes()
        val sha = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        assertEquals("strangers.bin in $dir is not the pinned file", STRANGERS_SHA256, sha)
        val b = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        val n = b.int
        val da = b.int
        val skip = 4 * b.int
        return Array(n) {
            b.get(); b.get(); b.short
            FloatArray(da) { b.float }.also { b.position(b.position() + skip) }
        }
    }

    /** P310: the face engine's numbers come from the stored face download (core FaceNumbers); the fixed values until one is stored. */
    @Test fun theEngineReadsTheStoredFaceNumbers() {
        val aura = FloatArray(4) { 0.5f }
        val fails = listOf(0L, 3_600_000L, 7_200_000L).map { Failure("asha", aura, it) }
        try {
            FaceNumbers.stored = null
            assertTrue(Rules.reregistrationOpen(fails))
            assertEquals(listOf(0.45, 0.05, 0.45), listOf(MATCH_AURA, MARGIN, FAIL_MATCH))
            assertEquals(listOf(3L, 7L, 3_600_000L, 600_000L), listOf(FAILS_NEEDED.toLong(), FAIL_DAYS, FAIL_SPREAD_MS, ATTEMPT_GAP_MS))
            FaceNumbers.stored = FaceLimits(0.5, 0.1, 0.25, 0.8, 0.3, 4, 5, 2, 15, 5, 5, 3, 2, 7, 120, 120)
            assertEquals(listOf(0.5, 0.1, 0.5), listOf(MATCH_AURA, MARGIN, FAIL_MATCH))
            assertEquals(listOf(4L, 5L, 7_200_000L, 900_000L), listOf(FAILS_NEEDED.toLong(), FAIL_DAYS, FAIL_SPREAD_MS, ATTEMPT_GAP_MS))
            // Three attempts an hour apart no longer open re-registration when the server asks for four.
            assertFalse(Rules.reregistrationOpen(fails))
        } finally {
            FaceNumbers.stored = null
        }
    }

    /** P310: a stored match line of 0.55 makes recognition stricter but never lets a 0.50 look-alike of someone else through. */
    @Test fun aHigherStoredMatchLineStillRefusesTheSameFace() {
        val asha = unit(FloatArray(AURA_SIZE) { kotlin.random.Random(7).nextFloat() - 0.5f })
        val face = RulesCheck.at(asha, 0.50, 11)
        fun p(label: String, aura: FloatArray, deleted: String? = null) = Person(label, listOf(aura), DoubleArray(0), 0, deleted)
        try {
            FaceNumbers.stored = FaceLimits(0.55, 0.05, 0.30, 0.8, 0.3, 3, 7, 1, 10, 5, 5, 3, 2, 7, 120, 120)
            assertEquals(listOf(0.55, 0.45), listOf(MATCH_AURA, SAME_FACE_AURA))
            val reg = Rules.register("ravi", listOf(face, face), 0, DoubleArray(0), listOf(p("asha", asha)), emptyList(), emptyList())
            assertEquals("Already registered as asha. Not saved.", (reg as Rules.Reg.Refuse).title)
            assertTrue(Rules.wrongFaceAgain(face, Rules.key("ravi"), listOf(p("ravi", asha, WRONG_FACE))) != null)
            val problem = Rules.approvalProblem(Request("ravi", face, DoubleArray(0), 0, null), listOf(p("asha", asha)), emptyList(), emptyList())
            assertTrue(problem.orEmpty(), problem.orEmpty().startsWith("This face is asha's"))
        } finally {
            FaceNumbers.stored = null
        }
    }

    /** P310: a stored resembles_floor of 0.40 refuses a re-registration's face at 0.35 as "not the same person"; 0.30 does not. */
    @Test fun aHigherStoredFloorRefusesMoreAsNotTheSamePerson() {
        val ravi = unit(FloatArray(AURA_SIZE) { kotlin.random.Random(9).nextFloat() - 0.5f })
        val face = RulesCheck.at(ravi, 0.35, 13)
        val people = listOf(Person("ravi", listOf(ravi), DoubleArray(0), 0))
        val request = Request("ravi", face, DoubleArray(0), 0, 0.35)
        try {
            FaceNumbers.stored = null
            assertFalse(Rules.approvalProblem(request, people, emptyList(), emptyList()).orEmpty().startsWith("NOT the same person"))
            FaceNumbers.stored = FaceLimits(0.45, 0.05, 0.40, 0.8, 0.3, 3, 7, 1, 10, 5, 5, 3, 2, 7, 120, 120)
            assertTrue(Rules.approvalProblem(request, people, emptyList(), emptyList()).orEmpty().startsWith("NOT the same person"))
        } finally {
            FaceNumbers.stored = null
        }
    }

    @Test fun everyPathOnMadeUpStrangers() = everyCase(madeUpStrangers())

    @Test fun everyPath() = everyCase(strangers())

    private fun everyCase(strangers: Array<FloatArray>) {
        val cases = RulesCheck.run(strangers)
        for (c in cases) println((if (c.ok) "ok    " else "FAIL  ") + c.name + (if (c.ok) "" else ": " + c.detail))
        assertTrue(RulesCheck.summary(cases), cases.all { it.ok })
    }
}
