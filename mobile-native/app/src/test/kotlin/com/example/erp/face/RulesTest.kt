package com.example.erp.face

import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Every row of the path table on the PC, with the real stranger numbers the phone uses (no pictures). */
class RulesTest {
    // The strangers are not in this repository: they come from the models folder (erpFaceModels), passed by
    // app/build.gradle.kts. Without it the test is skipped, and says so (plan of 1 Dec).
    private fun strangers(): Array<FloatArray> {
        val dir = System.getProperty("erpFaceModels").orEmpty()
        assumeTrue("SKIPPED: the face models folder is not set (run with -PerpFaceModels=<folder>); the 82 rule cases did not run", dir.isNotEmpty())
        val file = File(dir, "strangers.bin")
        assumeTrue("SKIPPED: strangers.bin is not in the face models folder; the 82 rule cases did not run", file.isFile)
        val b = ByteBuffer.wrap(file.readBytes()).order(ByteOrder.LITTLE_ENDIAN)
        val n = b.int
        val da = b.int
        val skip = 4 * b.int
        return Array(n) {
            b.get(); b.get(); b.short
            FloatArray(da) { b.float }.also { b.position(b.position() + skip) }
        }
    }

    @Test fun everyPath() {
        val cases = RulesCheck.run(strangers())
        for (c in cases) println((if (c.ok) "ok    " else "FAIL  ") + c.name + (if (c.ok) "" else ": " + c.detail))
        assertTrue(RulesCheck.summary(cases), cases.all { it.ok })
    }
}
