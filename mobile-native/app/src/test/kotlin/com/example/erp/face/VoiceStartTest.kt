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

    /** P318, P381: the self check-in speaks on silent and vibrate; at media volume 0 nothing, the phone's own voice included. */
    @Test
    fun aSilentPhoneSpeaksAndMediaVolumeZeroIsQuiet() {
        val app = RuntimeEnvironment.getApplication()
        val voice = Voice(app)
        try {
            val tts = org.robolectric.Shadows.shadowOf(org.robolectric.shadows.ShadowTextToSpeech.getLastTextToSpeechInstance())
            tts.onInitListener.onInit(android.speech.tts.TextToSpeech.SUCCESS)
            val until = System.currentTimeMillis() + 20_000
            while (voice.kokoro.error == null && System.currentTimeMillis() < until) Thread.sleep(50)
            val audio = app.getSystemService(android.media.AudioManager::class.java)
            audio.setStreamVolume(android.media.AudioManager.STREAM_MUSIC, 0, 0)
            for (mode in listOf(android.media.AudioManager.RINGER_MODE_NORMAL, android.media.AudioManager.RINGER_MODE_VIBRATE, android.media.AudioManager.RINGER_MODE_SILENT)) {
                audio.ringerMode = mode
                voice.say("Blink once.", checkIn = true)
                org.junit.Assert.assertNull("media volume 0: nothing said", tts.lastSpokenText)
            }
            org.junit.Assert.assertEquals("the volume is never changed", 0, audio.getStreamVolume(android.media.AudioManager.STREAM_MUSIC))
            audio.setStreamVolume(android.media.AudioManager.STREAM_MUSIC, 5, 0)
            voice.say("Blink once.", checkIn = true)
            org.junit.Assert.assertEquals("silent: spoken", "Blink once.", tts.lastSpokenText)
            audio.ringerMode = android.media.AudioManager.RINGER_MODE_VIBRATE
            voice.say("Look at the phone again.", checkIn = true)
            org.junit.Assert.assertEquals("vibrate: spoken", "Look at the phone again.", tts.lastSpokenText)
            // Owner, 25 Dec 2026: how the check ended is not heard there, and an earlier sentence stops; with the sound on it is.
            for (mode in listOf(android.media.AudioManager.RINGER_MODE_VIBRATE, android.media.AudioManager.RINGER_MODE_SILENT)) {
                audio.ringerMode = mode
                voice.say("Recognised. Thank you.", checkIn = true, result = true)
                org.junit.Assert.assertEquals("a result on silent: only shown", "Look at the phone again.", tts.lastSpokenText)
                assertTrue(tts.isStopped)
            }
            audio.ringerMode = android.media.AudioManager.RINGER_MODE_NORMAL
            voice.say("Recognised. Thank you.", checkIn = true, result = true)
            org.junit.Assert.assertEquals("sound on: spoken", "Recognised. Thank you.", tts.lastSpokenText)
            // P318 (owner and MD 20 Dec): registration, team marking and the trial keep the old voice path: on vibrate
            // it still speaks, as before.
            audio.ringerMode = android.media.AudioManager.RINGER_MODE_VIBRATE
            voice.say("Look straight at the phone.")
            org.junit.Assert.assertEquals("Look straight at the phone.", tts.lastSpokenText)
            voice.say("Registration complete.", result = true)
            org.junit.Assert.assertEquals("elsewhere a result is spoken as before", "You are registered. Thank you.", tts.lastSpokenText)
        } finally {
            voice.close()
        }
    }
}
