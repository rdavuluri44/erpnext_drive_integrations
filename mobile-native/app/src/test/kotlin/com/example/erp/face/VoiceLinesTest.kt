package com.example.erp.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

/** What the voice says for each result title (inventory rows 59 and 61) and which name it says (face port, 1 Dec). */
class VoiceLinesTest {
    private fun braced(label: String) = "{$label}"

    @Test
    fun theSpokenNameIsSayItAsThenTheDisplayNameThenTheLabel() {
        val names = mapOf("EMP-W1" to "Worker A")
        assertEquals("Wurker Ay", Voice.spokenName("EMP-W1", mapOf("EMP-W1" to "Wurker Ay"), names))
        assertEquals("Worker A", Voice.spokenName("EMP-W1", emptyMap(), names))
        assertEquals("Worker A", Voice.spokenName("EMP-W1", mapOf("EMP-W1" to "  "), names)) // a blank spelling is not set
        assertEquals("Worker A", Voice.spokenName("Worker A", emptyMap(), emptyMap())) // the trial's typed name
        assertEquals("EMP-W2", Voice.spokenName("EMP-W2", emptyMap(), mapOf("EMP-W2" to " ")))
    }

    @Test
    fun everyResultTitleBecomesItsSentence() {
        val cases = listOf(
            "Registration complete: Worker A" to "You are registered, {Worker A}. Thank you.",
            "Recognised: Worker A" to "Recognised, {Worker A}. Thank you.",
            "Registration of Worker A sent to the PM for approval." to
                "The registration of {Worker A} is sent to the project manager for approval.",
            "Re-registration of Worker A sent to the PM for approval." to
                "The new registration of {Worker A} is sent to the project manager for approval.",
            "This is not the same person as Worker A. Not saved." to "This is not the same person as {Worker A}. Not saved.",
            "Already registered as Worker B. Not saved." to "This face is already registered under another name.",
            "Wrong: taken for stranger #17" to "Sorry, I took you for someone else.",
            "Not a live face" to "This does not look like a live face.",
            "Register again first (new model)" to "Please register again first.",
            "Not sure: Worker A or Worker B" to "I am not sure who you are. Please look at the phone and try again.",
            "Not sure: Worker A or a stranger" to "I am not sure who you are. Please look at the phone and try again.",
            "Error: IllegalStateException. Not saved." to "Something went wrong. Nothing was saved.",
            "Not saved: Worker A exists already" to "Something went wrong. Nothing was saved.",
            "Not saved: the request could not be kept" to "Something went wrong. Nothing was saved.",
            // Others are said as written.
            "Not registered. Try again." to "Not registered. Try again.",
            "Not recognised. If you wear a mask, take it off and try again." to
                "Not recognised. If you wear a mask, take it off and try again.",
            "The face changed during registration. Not saved." to "The face changed during registration. Not saved.",
            "Re-registration is not open yet. Not saved." to "Re-registration is not open yet. Not saved.",
        )
        for ((title, said) in cases) assertEquals(title, said, Voice.sentence(title, ::braced))
    }

    @Test
    fun anotherPersonsNameIsNeverSpoken() {
        val names = mapOf("EMP-W1" to "Worker A", "EMP-W2" to "Worker B")
        for (title in listOf("Already registered as EMP-W2. Not saved.", "Not sure: EMP-W1 or EMP-W2", "Wrong: taken for stranger #3")) {
            val asked = mutableListOf<String>()
            val said = Voice.sentence(title) { asked += it; "{" + Voice.spokenName(it, emptyMap(), names) + "}" }
            assertEquals(title, emptyList<String>(), asked) // no name is looked up at all
            for (n in listOf("EMP-W1", "EMP-W2", "Worker A", "Worker B", "3")) assertFalse(said, said.contains(n))
        }
    }

    @Test
    fun anEmployeeIdIsSpokenAsTheDisplayName() {
        val names = mapOf("EMP-W1" to "Worker A")
        val name = { label: String -> "{" + Voice.spokenName(label, emptyMap(), names) + "}" }
        for ((title, said) in listOf(
            "Recognised: EMP-W1" to "Recognised, {Worker A}. Thank you.",
            "Registration complete: EMP-W1" to "You are registered, {Worker A}. Thank you.",
            "Registration of EMP-W1 sent to the PM for approval." to "The registration of {Worker A} is sent to the project manager for approval.",
        )) {
            val s = Voice.sentence(title, name)
            assertEquals(said, s)
            assertFalse(s.contains("EMP"))
        }
    }
}
