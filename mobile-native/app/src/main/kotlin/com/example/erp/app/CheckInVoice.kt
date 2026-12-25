package com.example.erp.app

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleStartEffect
import com.example.erp.face.voiceUsage

/**
 * What the own check-in's camera says on a phone without the face files (no Kokoro there): each sentence it can show as
 * a step or a hint, and its sound, made once with the same voice (tools/make_check_in_sounds.py). Never a person's name.
 * A sentence without its sound here is only shown; tests/test_mobile_native.py names it.
 */
internal val STEP_SOUNDS = mapOf(
    "Blink once." to R.raw.check_in_blink_once,
    "Turn your head to your left." to R.raw.check_in_turn_your_head_to_your_left,
    "Turn your head to your right." to R.raw.check_in_turn_your_head_to_your_right,
    "Once more. Blink once." to R.raw.check_in_once_more_blink_once,
    "Once more. Turn your head to your left." to R.raw.check_in_once_more_turn_your_head_to_your_left,
    "Once more. Turn your head to your right." to R.raw.check_in_once_more_turn_your_head_to_your_right,
)
internal val HINT_SOUNDS = mapOf(
    "Look at the camera." to R.raw.check_in_look_at_the_camera,
    "No face in view." to R.raw.check_in_no_face_in_view,
    "Only one face, please." to R.raw.check_in_only_one_face_please,
    "Come a little closer." to R.raw.check_in_come_a_little_closer,
    "Move back a little." to R.raw.check_in_move_back_a_little,
    "Move the face to the middle." to R.raw.check_in_move_the_face_to_the_middle,
    "More light, please." to R.raw.check_in_more_light_please,
    "Too bright. Move out of the direct light." to R.raw.check_in_too_bright_move_out_of_the_direct_light,
    "Hold the phone still." to R.raw.check_in_hold_the_phone_still,
)

/**
 * When a shown sentence is spoken, as the face trial's `Session` does: a step at once and again after 8 s, a hint only
 * once it has lasted 3 s, 1.5 s after anything else, and again after 3.5 s. Any other sentence is only shown.
 */
internal class SpokenTurns {
    private var shown = ""
    private var since = 0L
    private var said: String? = null
    private var saidAt = 0L

    /** [words] are on the screen at [nowMs] (the steady clock): true when they are to be spoken now. */
    fun due(words: String, nowMs: Long): Boolean {
        if (words != shown) {
            shown = words
            since = nowMs
        }
        val step = words in STEP_SOUNDS
        if (!step && words !in HINT_SOUNDS) return false
        if (!step && nowMs - since < 3_000) return false
        val gap = if (words == said) (if (step) 8_000 else 3_500) else if (step) 0 else 1_500
        if (said != null && nowMs - saidAt < gap) return false
        said = words
        saidAt = nowMs
        return true
    }
}

private val SPEECH: AudioAttributes = AudioAttributes.Builder().setUsage(voiceUsage(checkIn = true)).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()

/**
 * P381 (owner, 24 Dec 2026): other music gets quieter while this is on the page of an open camera of the own check-in,
 * and comes back by itself (Android's audio focus; the volume itself is never touched). Given back when the page closes,
 * when the app goes to the back, and at an error that ends the camera: the page then no longer draws this.
 */
@Composable
internal fun QuieterMusic() {
    val audio = LocalContext.current.getSystemService(AudioManager::class.java)
    LifecycleStartEffect(audio) {
        val ask = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(SPEECH).build()
        audio?.requestAudioFocus(ask)
        onStopOrDispose { audio?.abandonAudioFocusRequest(ask) }
    }
}

/** The camera's voice: one sentence at a time, a newer one stops the older. Used on the main thread only. */
internal class CheckInVoice(private val context: Context, private val lifecycle: Lifecycle) {
    private val turns = SpokenTurns()
    internal var player: MediaPlayer? = null
        private set

    /** [words] are on the screen now. */
    fun shown(words: String, nowMs: Long) {
        // A frame still under way when the app went to the back says nothing.
        if (!lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) return
        if (!turns.due(words, nowMs)) return
        stop()
        // The rule of the voice on a phone with the face files (`Voice.say`), read at every sentence.
        if (soundOff(context)) return
        // A phone that cannot play it shows the sentence all the same; the check never stops for its voice.
        player = runCatching {
            MediaPlayer.create(context, (STEP_SOUNDS + HINT_SOUNDS).getValue(words), SPEECH, AudioManager.AUDIO_SESSION_ID_GENERATE)?.apply { start() }
        }.getOrNull()
    }

    fun stop() {
        player?.release()
        player = null
    }
}
