package com.example.erp.app

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.Context
import com.example.erp.core.CrashReport
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowActivityManager.ApplicationExitInfoBuilder

/**
 * The phone's side of crash reports (path table in core `CrashReport`): C14 each end of the app mapped to its kind or
 * passed over, C15 nothing private from a freeze's trace file, C16 the same end never twice and none from before a
 * sign-out, C17 nothing below Android 11; and the screen's code name in a crash report (C11).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class CrashesTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()

    @Before
    fun clean() {
        Crashes.forget(app, now = 1_000)
        Crashes.at(app, null)
    }

    @After
    fun after() = clean()

    private fun end(reason: Int, at: Long, trace: String? = null, screen: String? = null) = shadowOf(app.getSystemService(ActivityManager::class.java)).addApplicationExitInfo(
        ApplicationExitInfoBuilder.newBuilder().setProcessName(app.packageName).setPid(at.toInt()).setReason(reason).setTimestamp(at).apply {
            if (trace != null) setTraceInputStream(trace.byteInputStream())
            if (screen != null) setProcessStateSummary(screen.toByteArray())
        }.build(),
    )

    private fun report(): JSONObject? = Crashes.kept(app)?.let { JSONObject(it.second) }

    @Test
    fun c14_eachEndMappedToItsKindOrPassedOver() {
        end(ApplicationExitInfo.REASON_ANR, at = 2_000)
        Crashes.readExits(app)
        assertEquals("anr", report()?.getString("kind"))
        assertEquals("1970-01-01T00:00:02Z", report()?.getString("occurred_at"))
        assertEquals(CrashReport.ANR, report()?.getString("stack"))

        end(ApplicationExitInfo.REASON_CRASH_NATIVE, at = 3_000)
        Crashes.readExits(app)
        assertEquals("native", report()?.getString("kind"))
        assertEquals(CrashReport.NATIVE, report()?.getString("stack"))

        // A crash is the uncaught handler's own report: the kept one stays as it is.
        val before = Crashes.kept(app)
        end(ApplicationExitInfo.REASON_CRASH, at = 4_000)
        Crashes.readExits(app)
        assertEquals(before, Crashes.kept(app))

        // Ends without a kind the server takes: passed over.
        Crashes.forget(app, now = 4_000)
        for ((i, reason) in listOf(ApplicationExitInfo.REASON_LOW_MEMORY, ApplicationExitInfo.REASON_USER_REQUESTED, ApplicationExitInfo.REASON_SIGNALED, ApplicationExitInfo.REASON_OTHER).withIndex()) end(reason, at = 5_000L + i)
        Crashes.readExits(app)
        assertNull(Crashes.kept(app))

        // Only the newest that counts: a freeze, then a low-memory end: the freeze.
        end(ApplicationExitInfo.REASON_ANR, at = 6_000)
        end(ApplicationExitInfo.REASON_LOW_MEMORY, at = 6_001)
        Crashes.readExits(app)
        assertEquals("anr", report()?.getString("kind"))
    }

    @Test
    fun c15_nothingPrivateFromAFreeze() {
        val trace = """
            ----- pid 4321 at 2026-12-08 10:15:42 -----
            Cmd line: com.example.erp
            "main" prio=5 tid=1 Blocked
              | group="main" sCount=1 obj=0x72a1b4e8
              at com.example.erp.app.TeamScreen.saveMark(TeamScreen.kt:212)
              - waiting to lock <0x0a1b2c3d> (a Worker A, +91 98765 43210) held by thread 12
              native: #00 pc 000000000004e0a8  /data/app/~~x1/lib/libface.so (Site A)

            "a@example.com token=abc" prio=5 tid=12 Runnable
              at com.example.erp.app.Upload.send(Upload.kt:40)
        """.trimIndent()
        end(ApplicationExitInfo.REASON_ANR, at = 2_000, trace = trace, screen = "MORE.TEAM")
        Crashes.readExits(app)
        val (id, text) = Crashes.kept(app)!!
        val report = JSONObject(text)
        assertEquals(id, report.getString("report_id"))
        assertEquals("${CrashReport.ANR}\n\tat com.example.erp.app.TeamScreen.saveMark(TeamScreen.kt:212)", report.getString("stack"))
        assertEquals("MORE.TEAM", report.getString("screen"))
        assertEquals(setOf("report_id", "kind", "app_version", "app_build", "android_sdk", "device", "occurred_at", "screen", "stack"), report.keys().asSequence().toSet())
        for (secret in listOf("Worker A", "98765", "Site A", "a@example.com", "token", "0x", "libface", "Upload")) assertFalse(secret, secret in text)

        // A screen the phone kept that is not a code name is left out.
        Crashes.forget(app, now = 2_000)
        end(ApplicationExitInfo.REASON_ANR, at = 3_000, screen = "Worker A 1234")
        Crashes.readExits(app)
        assertFalse(report()!!.has("screen"))
    }

    @Test
    fun c16_theSameEndOnceAndNoneFromBeforeASignOut() {
        end(ApplicationExitInfo.REASON_ANR, at = 2_000)
        Crashes.readExits(app)
        val first = Crashes.kept(app)!!
        Crashes.forget(app, now = 2_500) // sent or signed out: gone
        Crashes.readExits(app)
        Crashes.readExits(app)
        assertNull("read already: not again", Crashes.kept(app))

        end(ApplicationExitInfo.REASON_CRASH_NATIVE, at = 2_400) // before the sign-out
        Crashes.readExits(app)
        assertNull("from before the sign-out: never", Crashes.kept(app))
        assertTrue(first.first.isNotEmpty())
    }

    @Test
    fun c16_aSentReportIsNotReadAgain() {
        end(ApplicationExitInfo.REASON_ANR, at = 2_000)
        Crashes.readExits(app)
        assertTrue(Crashes.kept(app) != null)
        // As a successful send does: only the report file goes, the last-read time stays.
        java.io.File(app.noBackupFilesDir, "crash-report.txt").delete()
        Crashes.readExits(app)
        assertNull("the last-read time moved on: the same freeze is not read again", Crashes.kept(app))
    }

    @Test
    fun c16_aSignOutWithTheClockSetBackStillCutsAtTheNewestEnd() {
        end(ApplicationExitInfo.REASON_ANR, at = 5_000)
        Crashes.forget(app, now = 3_000) // the clock is behind the newest recorded end
        end(ApplicationExitInfo.REASON_CRASH_NATIVE, at = 4_000)
        Crashes.readExits(app)
        assertNull("from before the sign-out: never", Crashes.kept(app))
        end(ApplicationExitInfo.REASON_ANR, at = 6_000)
        Crashes.readExits(app)
        assertEquals("anr", report()?.getString("kind"))
    }

    @Test
    fun c15_aFaultyOrHugeTraceFileStillReportsTheFreeze() {
        val broken = object : java.io.InputStream() {
            override fun read(): Int = throw IllegalStateException("broken")
        }
        shadowOf(app.getSystemService(ActivityManager::class.java)).addApplicationExitInfo(
            ApplicationExitInfoBuilder.newBuilder().setProcessName(app.packageName).setPid(2).setReason(ApplicationExitInfo.REASON_ANR).setTimestamp(2_000).setTraceInputStream(broken).build(),
        )
        Crashes.readExits(app)
        assertEquals(CrashReport.ANR, report()?.getString("stack"))

        // The main thread after more than the byte cap: never reached, the first line only.
        Crashes.forget(app, now = 2_000)
        val huge = "x".repeat(CrashReport.TRACE_BYTES) + "\n\"main\" prio=5 tid=1 Blocked\n  at com.example.erp.app.Late.run(Late.kt:1)\n"
        end(ApplicationExitInfo.REASON_ANR, at = 3_000, trace = huge)
        Crashes.readExits(app)
        assertEquals(CrashReport.ANR, report()?.getString("stack"))
    }

    @Test
    fun c16_theFirstReadEverOnlyMarksTheTime() {
        java.io.File(app.noBackupFilesDir, "crash-exits-seen.txt").delete()
        end(ApplicationExitInfo.REASON_ANR, at = 2_000)
        Crashes.readExits(app, now = 3_000)
        assertNull(Crashes.kept(app))
        end(ApplicationExitInfo.REASON_ANR, at = 4_000)
        Crashes.readExits(app)
        assertEquals("anr", report()?.getString("kind"))
    }

    @Test
    @Config(sdk = [29])
    fun c17_belowAndroid11Nothing() {
        Crashes.readExits(app)
        assertNull(Crashes.kept(app))
        Crashes.at(app, "COCKPIT") // the code name still goes with a crash
        Crashes.keep(app, RuntimeException("x"))
        assertEquals("COCKPIT", report()?.getString("screen"))
    }

    @Test
    fun c11_aCrashCarriesTheScreenOnShow() {
        Crashes.at(app, "MORE.ATTENDANCE")
        Crashes.keep(app, IllegalStateException("Worker A").apply { stackTrace = arrayOf(StackTraceElement("com.example.erp.app.AttendanceScreen", "checkIn", "AttendanceScreen.kt", 12)) })
        assertEquals("MORE.ATTENDANCE", report()?.getString("screen"))
        Crashes.at(app, null)
        Crashes.keep(app, RuntimeException("x"))
        assertFalse(report()!!.has("screen"))
    }
}
