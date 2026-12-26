package com.example.erp.app

import com.example.erp.core.Page
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

/** b119: the one log line of every unknown-step stop in KeyFlow: the branch and the last answer's shape, never a value. */
class KeyFlowLineTest {
    private val branches = listOf(
        "executor-null", "registration-body", "signature-body", "post-no-executor", "identify-no-user", "register-not-enrolment",
        "prompt-before-key", "prompt-body", "consent-in-enrolment", "redirect-before-key", "redirect-off-executor", "unreadable",
        "flow-not-allowed", "signature-not-allowed", "consent-again", "consent-not-taken",
    )
    private val secret = "itoken=3fa85f64-5717-4562-b3fc-2c963f66afa6"

    @Test
    fun eachBranchSaysItsNameStatusBodyAndComponentOnly() {
        val page = Page(200, "/x/?$secret", mapOf("component" to "ak-stage-prompt", "token" to secret, "to" to "/if/flow/x/?$secret"))
        for (branch in branches) {
            val line = KeyFlow.unknownLine(branch, page)
            assertEquals("unknown step: branch=$branch status=200 body=yes component=ak-stage-prompt", line)
            assertFalse(line.contains(secret))
        }
    }

    @Test
    fun noPageNoBodyAndAStrangeComponentAreSaidPlainly() {
        assertEquals("unknown step: branch=executor-null status=none body=no", KeyFlow.unknownLine("executor-null", null))
        assertEquals("unknown step: branch=unreadable status=302 body=no", KeyFlow.unknownLine("unreadable", Page(302, "/x/?$secret", null)))
        assertEquals("a component that is not a plain stage name is never written", "unknown step: branch=unreadable status=200 body=yes component=other",
            KeyFlow.unknownLine("unreadable", Page(200, null, mapOf("component" to secret))))
        assertEquals("unknown step: branch=unreadable status=200 body=yes component=other", KeyFlow.unknownLine("unreadable", Page(200, null, mapOf("component" to 7))))
        assertEquals("unknown step: branch=unreadable status=200 body=yes", KeyFlow.unknownLine("unreadable", Page(200, null, mapOf("to" to secret))))
    }

    @Test
    fun theUnreadableBranchCarriesCoresShapeOfTheField() {
        val why = "registration.user.id: 87 chars, padding no, alphabet base64url"
        assertEquals("unknown step: branch=unreadable status=200 body=yes component=ak-stage-authenticator-webauthn why=$why",
            KeyFlow.unknownLine("unreadable", Page(200, null, mapOf("component" to "ak-stage-authenticator-webauthn")), why))
    }

    /** b121: the line of each step sent after the fingerprint: its fixed name and the answer's shape, never a value. */
    @Test
    fun aSentStepSaysItsNameAndTheAnswersShapeOnly() {
        assertEquals("sent: key status=200 body=yes component=ak-stage-prompt",
            KeyFlow.sentLine("key", Page(200, null, mapOf("component" to "ak-stage-prompt", "token" to secret))))
        val redirect = KeyFlow.sentLine("prompt", Page(302, "/if/flow/x/?$secret", null))
        assertEquals("sent: prompt status=302 body=no", redirect)
        assertFalse(redirect.contains(secret))
        assertEquals("sent: prompt status=none body=no", KeyFlow.sentLine("prompt", null))
        assertEquals("sent: key status=200 body=yes component=other", KeyFlow.sentLine("key", Page(200, null, mapOf("component" to secret))))
    }
}
