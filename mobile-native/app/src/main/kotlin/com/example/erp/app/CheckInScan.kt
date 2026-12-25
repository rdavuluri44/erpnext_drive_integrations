package com.example.erp.app

import android.provider.Settings
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.example.erp.core.Cue
import com.example.erp.face.FaceGuide
import com.example.erp.face.Guide
import com.example.erp.face.Step
import com.example.erp.face.stepOf

/** The empty ring: the camera is open and no face came into view yet. */
internal val EMPTY_RING = Guide(null, 0f, emptySet(), 0f, 0f, null, 0)

/** The green ring: the step was seen and its photo is being taken. No tick: that waits for the server's yes. */
internal val GREEN_RING = Guide(null, 1f, setOf(Step.UP, Step.RIGHT, Step.DOWN, Step.LEFT).map { it.name }.toSet(), 0f, 0f, null, 0)

/**
 * What the round scan draws for one frame of the own check-in's camera on a phone without the face files. A picture
 * only: `core` `StepWatch` and `CueJudge` decide, and nothing here is asked back. [asked]: the step being judged, null
 * before it (or while a new one is on its way); [seen]: its pass holds; [started]: its straight start was taken;
 * [lean]: how far the head is turned, in steps of the turn asked, above 0 to the person's own left (`CueJudge.lean`),
 * and [dot] the same, smoothed; [problem]: `PhotoCheck`'s words for this frame.
 */
internal fun scanOf(face: Boolean, asked: Cue?, seen: Boolean, started: Boolean, lean: Float, dot: Float, problem: String?): Guide = when {
    !face -> EMPTY_RING
    asked == null -> Guide(Step.LOOK, 0f, emptySet(), dot, 0f, ringWords(problem), 0)
    // The side asked stays green also while something is still to correct (the words say it); a blink has no side.
    seen -> Guide(null, 0f, setOf(stepOf(asked).name), dot, 0f, ringWords(problem).takeIf { asked == Cue.BLINK }, 0)
    // As with the face files: light and place are not drawn while the head is turning.
    else -> Guide(stepOf(asked), if (!started) 0f else when (asked) {
        Cue.BLINK -> 0f
        Cue.TURN_LEFT -> lean
        Cue.TURN_RIGHT -> -lean
    }.coerceIn(0f, 1f), emptySet(), dot, 0f, null, 0)
}

/** The ring knows the face trial's words for what is wrong; three of `PhotoCheck`'s say the same differently. Never shown. */
private fun ringWords(problem: String?): String? = when (problem) {
    "No face in view." -> "No face found"
    "Only one face, please." -> "Only one person, please."
    "Move the face to the middle." -> "Move your face to the middle."
    else -> problem
}

/**
 * The face trial's ring round the camera's picture, for the front camera. Always on white, in every look, from side to
 * side of the screen: the ring's colours are made for it, and in the dark it lights the face.
 */
@Composable
internal fun RoundScan(guide: Guide, picture: @Composable () -> Unit) {
    val context = LocalContext.current
    val reduced = remember { Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
    // The room at the sides is the arrow's, which stands outside the ring (a phone 320 dp wide still shows all of it).
    Box(Modifier.fillMaxSize().background(Look.ScreenLight).semantics { contentDescription = "Camera" }.padding(horizontal = 30.dp, vertical = 12.dp)) {
        FaceGuide(guide, front = true, success = null, dark = false, reduced = reduced, preview = picture)
    }
}

/**
 * The least height kept for the round scan. `FaceGuide`'s ring is 0.7 of the height left by [RoundScan]'s 12 dp above and
 * below, plus 60 dp of strokes: 164 dp across, and 169 at its widest ("Come a little closer." makes it 5 % wider).
 */
private val RING_ROOM = 172.dp

/**
 * The camera's page: its title, the [picture], what to do now ([line]) and Back. [scan]: the round scan of the own
 * check-in; null elsewhere (a worker's photo, the new phone's step): the plain picture. [slow]: O49's slim line.
 * With the round scan, large text on a small phone scrolls between the ring ([RING_ROOM]) and Back, which stays whole.
 */
@Composable
internal fun CameraPage(
    title: String, scan: Guide?, screenLight: Boolean, slow: Float?, kind: StatusKind, line: String, onBack: () -> Unit,
    below: @Composable ColumnScope.() -> Unit = {}, picture: @Composable () -> Unit,
) {
    Column(Modifier.fillMaxSize().padding(vertical = Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Text(title, Modifier.padding(horizontal = Look.Gap), style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        BoxWithConstraints(Modifier.weight(1f).fillMaxWidth()) {
            val room = maxOf(maxHeight - RING_ROOM - 12.dp, maxHeight / 2)
            Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Box(Modifier.weight(1f).fillMaxWidth().padding(horizontal = if (scan != null) 0.dp else Look.Gap), contentAlignment = Alignment.Center) {
                    if (scan != null) RoundScan(scan, picture) else {
                        // The screen light for a selfie in the dark: a white ring round the picture.
                        val ring = if (screenLight) Modifier.border(24.dp, Look.ScreenLight, CircleShape) else Modifier
                        Box(Modifier.fillMaxWidth().aspectRatio(0.75f).then(ring).semantics { contentDescription = "Camera" }) { picture() }
                    }
                }
                val scrolls = if (scan != null) Modifier.heightIn(max = room).verticalScroll(rememberScrollState()) else Modifier
                Column(Modifier.fillMaxWidth().then(scrolls).padding(horizontal = Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    // O49: little time left: a slim line, no number, no alarm colour.
                    slow?.let { share -> LinearProgressIndicator(progress = { share }, modifier = Modifier.fillMaxWidth().height(4.dp), color = Look.Accent, trackColor = Look.Track) }
                    Status(kind, line)
                    below()
                }
            }
        }
        // No "Take the photo" button (MD, cleanup 2.47): the photo is taken by itself when the frame is good.
        Box(Modifier.padding(horizontal = Look.Gap)) { OutlineButton("Back", onBack) }
    }
}
