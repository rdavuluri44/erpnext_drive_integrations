package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** One test per row of `CallLimits`' path table. */
class CallLimitsTest {
    @Test
    fun l1AReadAFormOrASignInStepHasTheReadLimit() {
        assertEquals(20_000L, CallLimits.READ_MS)
        assertEquals(CallLimits.READ_MS, CallLimits.totalMs(SignIn.BOOTSTRAP, save = false))
        assertEquals(CallLimits.READ_MS, CallLimits.totalMs(SignIn.REVOKE, save = false))
        assertEquals("a step of the app's own sign-in", CallLimits.READ_MS, CallLimits.totalMs("", save = false))
    }

    @Test
    fun l2ASaveHasTheSaveLimit() {
        assertEquals(60_000L, CallLimits.SAVE_MS)
        assertEquals(CallLimits.SAVE_MS, CallLimits.totalMs("custom_hr.api.self_check_in", save = true))
    }

    @Test
    fun l5AMailRequestHasTheMailLimit() {
        assertEquals(40_000L, CallLimits.MAIL_MS)
        assertEquals(CallLimits.MAIL_MS, CallLimits.totalMs(CallLimits.MAIL, save = false))
    }

    @Test
    fun l4TheTokenEndpointHasTheSaveLimit() {
        assertEquals(CallLimits.SAVE_MS, CallLimits.totalMs(SignIn.TOKEN, save = false))
    }

    @Test
    fun l3TheFaceDownloadsPagesHaveNoTotalLimit() {
        assertNull(CallLimits.totalMs(FacePhone.DOWNLOAD, save = true))
        assertNull(CallLimits.totalMs(FacePhone.DOWNLOAD, save = false))
    }

    @Test
    fun l6AFileHasALimitScaledByItsSizeWithACap() {
        val face = FaceAddon.FILE
        assertEquals(CallLimits.FILE_BASE_MS, CallLimits.fileMs(face, 0))
        assertEquals(CallLimits.FILE_BASE_MS, CallLimits.fileMs(face, -5))
        assertEquals(CallLimits.FILE_BASE_MS + 1_000, CallLimits.fileMs(face, 32L * 1024))
        assertEquals(CallLimits.FILE_BASE_MS + 1_024_000, CallLimits.fileMs(face, 32L * 1_048_576))
        assertEquals(CallLimits.FILE_CAP_MS, CallLimits.fileMs(face, Long.MAX_VALUE))
        // A Drive file and a mail attachment (no resume): 8 KiB a second, so a slow site link still finishes.
        assertEquals(CallLimits.FILE_BASE_MS + 1_000, CallLimits.fileMs(DriveFiles.FETCH, 8L * 1024))
        assertEquals(CallLimits.FILE_BASE_MS + 1_280_000, CallLimits.fileMs(CallLimits.MAIL, 10L * 1_048_576))
        assertEquals(CallLimits.FILE_CAP_MS, CallLimits.fileMs(DriveFiles.FETCH, 32L * 1_048_576))
    }

    /** b121: a key enrolment's step waits the save's total; the app's other reads keep theirs. */
    @Test
    fun anEnrolmentStepWaitsTheLongerTotal() {
        org.junit.Assert.assertEquals(CallLimits.SAVE_MS, CallLimits.totalMs(CallLimits.ENROL, save = false))
        org.junit.Assert.assertEquals(CallLimits.READ_MS, CallLimits.totalMs("", save = false))
    }
}
