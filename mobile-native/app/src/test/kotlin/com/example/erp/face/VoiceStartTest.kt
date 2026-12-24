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

    /** b136 (review 1), P318: on the self check-in a phone set quiet hears nothing, the phone's own voice included; with the sound on it speaks. */
    @Test
    fun aQuietPhoneHearsNoVoice() {
        val app = RuntimeEnvironment.getApplication()
        val voice = Voice(app)
        try {
            val tts = org.robolectric.Shadows.shadowOf(org.robolectric.shadows.ShadowTextToSpeech.getLastTextToSpeechInstance())
            tts.onInitListener.onInit(android.speech.tts.TextToSpeech.SUCCESS)
            val until = System.currentTimeMillis() + 20_000
            while (voice.kokoro.error == null && System.currentTimeMillis() < until) Thread.sleep(50)
            val audio = app.getSystemService(android.media.AudioManager::class.java)
            audio.setStreamVolume(android.media.AudioManager.STREAM_MUSIC, 5, 0)
            audio.ringerMode = android.media.AudioManager.RINGER_MODE_VIBRATE
            voice.say("Blink once.", checkIn = true)
            org.junit.Assert.assertNull("vibrate: nothing said", tts.lastSpokenText)
            audio.ringerMode = android.media.AudioManager.RINGER_MODE_NORMAL
            audio.setStreamVolume(android.media.AudioManager.STREAM_MUSIC, 0, 0)
            voice.say("Blink once.", checkIn = true)
            org.junit.Assert.assertNull("media volume 0: nothing said", tts.lastSpokenText)
            audio.setStreamVolume(android.media.AudioManager.STREAM_MUSIC, 5, 0)
            voice.say("Blink once.", checkIn = true)
            org.junit.Assert.assertEquals("Blink once.", tts.lastSpokenText)
            // P318 (owner and MD 20 Dec): registration, team marking and the trial keep the old voice path: on vibrate
            // it still speaks, as before.
            audio.ringerMode = android.media.AudioManager.RINGER_MODE_VIBRATE
            voice.say("Look straight at the phone.")
            org.junit.Assert.assertEquals("Look straight at the phone.", tts.lastSpokenText)
        } finally {
            voice.close()
        }
    }
}
