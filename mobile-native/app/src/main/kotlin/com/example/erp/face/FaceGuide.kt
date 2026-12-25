package com.example.erp.face

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.erp.app.color
import com.example.erp.core.CameraLook
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.min
import kotlin.math.sin

private const val STROKES = 60
internal val NOW = Color(0xFF137461) // the step to do now
internal val DONE = Color(0xFF16A34A)
internal val FIX = Color(0xFFD97706)

/**
 * The face guide (MD, 30 November 2026; our own design, not Apple's): a round camera window, a ring of 60 strokes in
 * four sectors (up, right, down, left). The sector to do next breathes with a chevron and fills from its centre as the
 * head turns; done, it turns green. A head dot shows where the head points. Straight on and at attendance the ring
 * fills or scans all around. At the end the ring turns green and a tick draws itself; "registered" is said only after
 * the server. With the phone's "remove animations" setting, nothing breathes, scans or moves.
 *
 * `success`: null while working, true or false at the end. `front`: the front camera's picture is mirrored, so the
 * person's own left is on the screen's left; with the rear camera it is on the right.
 */
@Composable
fun FaceGuide(guide: Guide, front: Boolean, success: Boolean?, dark: Boolean, reduced: Boolean, preview: @Composable () -> Unit) {
    val base = if (dark) Color(0x40FFFFFF) else Color(0xFFD5DDD9)
    val motion = rememberInfiniteTransition(label = "guide")
    val breath by motion.animateFloat(0.35f, 1f, infiniteRepeatable(tween(700, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "breath")
    val bob by motion.animateFloat(0f, 1f, infiniteRepeatable(tween(700, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "bob")
    val scan by motion.animateFloat(0f, 1f, infiniteRepeatable(tween(1600, easing = LinearEasing)), label = "scan")
    val problem = guide.problem
    val far = problem?.startsWith("Come a little closer") == true || problem == "No face found"
    val close = problem?.startsWith("Move back") == true
    val window by animateFloatAsState(if (reduced) 1f else if (far) 1.05f else if (close) 0.95f else 1f, spring(stiffness = 120f), label = "window")
    val shake = remember { Animatable(0f) }
    LaunchedEffect(problem == "Only one person, please.") {
        if (problem == "Only one person, please." && !reduced) for (x in listOf(10f, -10f, 6f, -6f, 0f)) shake.animateTo(x, tween(60))
    }
    val endSweep = remember { Animatable(0f) }
    val tick = remember { Animatable(0f) }
    LaunchedEffect(success) {
        if (success == true) {
            if (reduced) { endSweep.snapTo(1f); tick.snapTo(1f) } else {
                endSweep.animateTo(1f, tween(450, easing = FastOutSlowInEasing))
                tick.animateTo(1f, tween(400, easing = FastOutSlowInEasing))
            }
        }
    }

    BoxWithConstraints(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        val side = min(maxWidth.value, maxHeight.value)
        val d = (side * 0.70f).dp // the window
        Box(Modifier.size(d).scale(window).clip(CircleShape)) { preview() }
        Canvas(Modifier.size((side * 0.96f).dp)) {
            val c = Offset(size.width / 2 + shake.value, size.height / 2)
            val r = d.toPx() / 2 * window
            val r1 = r + 10.dp.toPx()
            val r2 = r1 + 18.dp.toPx()
            val step = guide.step
            val sector = sectorOf(step, front) // 0 up, 1 right, 2 down, 3 left; null: all around
            val all = sector == null && success == null
            for (i in 0 until STROKES) {
                val deg = -90.0 + i * 360.0 / STROKES
                val s = sectorAt(deg)
                val color = when {
                    success == true -> if (i < endSweep.value * STROKES) DONE else base
                    success == false -> base
                    problem != null && all -> FIX.copy(alpha = if (reduced) 1f else 0.5f + 0.5f * breath)
                    doneSector(s, guide.done, front) -> DONE
                    all && (step == Step.LOOK || step == Step.AGAIN) && !reduced -> {
                        val dist = abs(((i.toFloat() / STROKES - scan + 1.5f) % 1f) - 0.5f) // the scanning light
                        if (i < guide.progress * STROKES) NOW else NOW.copy(alpha = (0.15f + 0.85f * (1f - dist * 6f).coerceIn(0f, 1f)))
                    }
                    all -> if (i < guide.progress * STROKES) NOW else base
                    s == sector -> {
                        val off = abs(((deg - centreOf(s) + 540) % 360) - 180) // degrees from the sector's centre
                        if (off <= guide.progress * 45.0) NOW else NOW.copy(alpha = if (reduced) 0.35f else 0.2f + 0.45f * breath)
                    }
                    else -> base
                }
                val a = deg * PI / 180
                drawLine(color, c + Offset((cos(a) * r1).toFloat(), (sin(a) * r1).toFloat()),
                    c + Offset((cos(a) * r2).toFloat(), (sin(a) * r2).toFloat()), strokeWidth = 4.dp.toPx(), cap = StrokeCap.Round)
            }
            if (sector != null && success == null) { // the chevron, pointing outwards
                val a = centreOf(sector) * PI / 180
                val out = r2 + (14 + (if (reduced) 0f else 8f * bob)).dp.toPx()
                val tip = c + Offset((cos(a) * (out + 14.dp.toPx())).toFloat(), (sin(a) * (out + 14.dp.toPx())).toFloat())
                val back = c + Offset((cos(a) * out).toFloat(), (sin(a) * out).toFloat())
                val side2 = Offset((-sin(a) * 12.dp.toPx()).toFloat(), (cos(a) * 12.dp.toPx()).toFloat())
                val chevron = Path().apply { moveTo(back.x + side2.x, back.y + side2.y); lineTo(tip.x, tip.y); lineTo(back.x - side2.x, back.y - side2.y) }
                drawPath(chevron, NOW, style = Stroke(width = 5.dp.toPx(), cap = StrokeCap.Round))
            }
            if (success == null) { // the head dot: where the head points
                val sx = if (front) -1f else 1f // the person's own left: screen left in the mirrored front picture
                val p = c + Offset(sx * guide.x * r * 0.62f, -guide.y * r * 0.62f)
                drawCircle(Brush.radialGradient(listOf(Color.White, Color.White.copy(alpha = 0f)), p, 16.dp.toPx()), 16.dp.toPx(), p)
                drawCircle(NOW, 6.dp.toPx(), p)
                drawCircle(Color.White, 6.dp.toPx(), p, style = Stroke(2.dp.toPx()))
            }
            if (success == true && tick.value > 0f) { // the tick draws itself
                drawCircle(Color.White.copy(alpha = 0.85f * tick.value), r, c)
                val t = Path().apply { moveTo(c.x - r * 0.32f, c.y + r * 0.02f); lineTo(c.x - r * 0.08f, c.y + r * 0.26f); lineTo(c.x + r * 0.36f, c.y - r * 0.24f) }
                val m = PathMeasure().apply { setPath(t, false) }
                val part = Path()
                m.getSegment(0f, m.length * tick.value, part, true)
                drawPath(part, DONE, style = Stroke(width = 12.dp.toPx(), cap = StrokeCap.Round))
            }
        }
        val symbol = when {
            success != null -> null
            problem?.startsWith("More light") == true -> "☀"
            problem?.startsWith("Too bright") == true -> "☀"
            problem?.startsWith("Hold") == true -> "✋"
            problem?.startsWith("Move your face to the middle") == true -> "✛"
            else -> null
        }
        // The mark sits on the capture's ground, not on the ring: its own pair per ground (core CameraLook, LookTest).
        if (symbol != null) Text(symbol, fontSize = 40.sp, color = (if (dark) CameraLook.HINT_ON_DARK else CameraLook.HINT_ON_LIGHT).color, modifier = Modifier.align(Alignment.TopCenter))
    }
}

/** The screen sector of a step: the person's own left is on the screen's left with the front camera. */
private fun sectorOf(step: Step?, front: Boolean): Int? = when (step) {
    Step.UP -> 0
    Step.DOWN -> 2
    Step.LEFT, Step.LITTLE_LEFT -> if (front) 3 else 1
    Step.RIGHT, Step.LITTLE_RIGHT -> if (front) 1 else 3
    else -> null
}

private fun doneSector(sector: Int, done: Set<String>, front: Boolean): Boolean = done.any { name ->
    runCatching { Step.valueOf(name) }.getOrNull()?.let { sectorOf(it, front) == sector } == true
}

private fun sectorAt(deg: Double): Int {
    val d = ((deg + 360 + 45) % 360) // 0 at -45 degrees
    return when {
        d < 90 -> 1 // right (-45..45)
        d < 180 -> 2 // down
        d < 270 -> 3 // left
        else -> 0 // up
    }
}

private fun centreOf(sector: Int): Double = when (sector) { 0 -> -90.0; 1 -> 0.0; 2 -> 90.0; else -> 180.0 }
