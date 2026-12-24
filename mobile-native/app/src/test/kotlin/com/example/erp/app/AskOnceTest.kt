package com.example.erp.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

/** b77: one decision's fingerprint question is answered exactly once (`askOnce`, used by MainActivity.sign), with a fake question. */
class AskOnceTest {
    private val got = mutableListOf<String>()
    private var answer: ((String) -> Unit)? = null
    private var closed = 0

    private fun ask(erasing: Boolean = false, open: ((String) -> Unit) -> () -> Unit) =
        askOnce(open, notOpened = "not opened", closed = "closed", erasing = { erasing }) { got += it }

    @Test
    fun aQuestionThatThrowsThenAnswersLateSignsNothing() {
        ask { answer = it; throw IllegalStateException("did not open") }
        assertEquals(listOf("not opened"), got)
        answer!!("confirmed")
        assertEquals("the late answer is dropped", listOf("not opened"), got)
    }

    @Test
    fun onlyTheFirstAnswerCounts() {
        ask { answer = it; { closed++ } }
        answer!!("cancelled")
        answer!!("confirmed")
        assertEquals(listOf("cancelled"), got)
    }

    @Test
    fun closingAnswersAtOnceAndDropsTheLateAnswer() {
        val close = ask { answer = it; { closed++ } }
        close()
        close()
        assertEquals(1, closed)
        assertEquals(listOf("closed"), got)
        answer!!("confirmed")
        assertEquals(listOf("closed"), got)
        // A question that throws when closed (already gone) still answers.
        val gone = ask { { throw IllegalStateException("gone") } }
        gone()
        assertEquals(listOf("closed", "closed"), got)
    }

    @Test
    fun closingAfterTheAnswerDoesNothing() {
        val close = ask { answer = it; { closed++ } }
        answer!!("confirmed")
        close()
        assertEquals(0, closed)
        assertEquals(listOf("confirmed"), got)
    }

    @Test
    fun aThrowWhileTheLockErasesOrAfterTheAnswerIsPassedOn() {
        assertThrows(IllegalStateException::class.java) { ask(erasing = true) { throw IllegalStateException("erase failed") } }
        assertEquals("never taken for a question that did not open", emptyList<String>(), got)
        assertThrows(IllegalStateException::class.java) { ask { it("confirmed"); throw IllegalStateException("the page's own trouble") } }
        assertEquals(listOf("confirmed"), got)
    }
}
