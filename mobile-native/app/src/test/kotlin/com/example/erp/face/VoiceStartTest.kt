package com.example.erp.face

import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * The PC has no ONNX Runtime native library, as a phone with a broken install would not: making the Voice must not
 * throw, and Kokoro's error is kept for the voice line while the phone's voice speaks (face port, 1 Dec, point 3).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class VoiceStartTest {
    @Test
    fun aKokoroThatCannotStartLeavesThePhonesVoice() {
        val voice = Voice(RuntimeEnvironment.getApplication())
        try {
            val until = System.currentTimeMillis() + 20_000
            while (voice.kokoro.error == null && System.currentTimeMillis() < until) Thread.sleep(50)
            assertNotNull("Kokoro's error is kept for the voice line", voice.kokoro.error)
            assertFalse(voice.kokoro.ready)
            assertTrue(voice.selfTest, voice.selfTest.startsWith("Voice self-test FAILED: "))
            voice.say("Recognised: EMP-W1") // the phone's voice path: must not throw
        } finally {
            voice.close()
        }
    }
}
