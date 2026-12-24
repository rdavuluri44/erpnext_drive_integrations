package com.example.erp.app

import android.graphics.Bitmap
import androidx.activity.ComponentActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.size
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * P331 (the owner, #225, 21 Dec 2026, 10:38Z): in a captured screen, a password field, a QR reader's or invitation's
 * view and a one-time code come out black; the rest of the screen is drawn as it is.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ScreenCaptureTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    /** A camera view as the QR reader has: a TextureView whose last frame is red (the test's stand-in for the camera). */
    private class Camera(context: android.content.Context) : android.view.TextureView(context) {
        override fun isAvailable() = true
        override fun getBitmap(): Bitmap = androidx.core.graphics.createBitmap(width.coerceAtLeast(1), height.coerceAtLeast(1)).apply { eraseColor(android.graphics.Color.RED) }
    }

    private fun screen() {
        compose.setContent {
            Column(Modifier.background(Color.White)) {
                Text("Plain words on the screen", Modifier.testTag("plain"))
                OutlinedTextField("hidden-secret", {}, Modifier.keyField().testTag("password"), visualTransformation = PasswordVisualTransformation())
                // The QR reader's camera view (a TextureView): its frame is put on the picture, then blacked out.
                AndroidView({ Camera(it) }, Modifier.size(80.dp).keyField().testTag("qr"))
                // The same camera view without the mark: its frame is drawn, so the black above is the blanking.
                AndroidView({ Camera(it) }, Modifier.size(40.dp).testTag("frame"))
                Text("482 913", Modifier.keyField().testTag("code"))
            }
        }
        compose.waitForIdle()
    }

    private fun picture(scale: Float): Bitmap {
        var picture: Bitmap? = null
        compose.runOnUiThread { picture = ScreenCapture.paint(compose.activity.window.decorView, scale) }
        return picture!!
    }

    /** Every pixel inside [tag]'s box (scaled, one pixel in from each edge) is [color]; at least one pixel is checked. */
    private fun all(bitmap: Bitmap, tag: String, scale: Float, color: Int) {
        val box = compose.onNodeWithTag(tag).fetchSemanticsNode().boundsInWindow
        var pixels = 0
        for (x in (box.left * scale).toInt() + 1 until (box.right * scale).toInt() - 1) for (y in (box.top * scale).toInt() + 1 until (box.bottom * scale).toInt() - 1) {
            assertTrue("$tag at $x,$y", bitmap.getPixel(x, y) == color)
            pixels++
        }
        assertTrue(tag, pixels > 0)
    }

    private fun plainIsDrawn(bitmap: Bitmap, scale: Float) {
        val plain = compose.onNodeWithTag("plain").fetchSemanticsNode().boundsInWindow
        val drawn = ((plain.left * scale).toInt() until (plain.right * scale).toInt()).any { x -> ((plain.top * scale).toInt() until (plain.bottom * scale).toInt()).any { y -> bitmap.getPixel(x, y) != android.graphics.Color.BLACK } }
        assertTrue(drawn)
    }

    @Test
    fun theKeyPartsComeOutBlankAndTheRestIsDrawn() {
        screen()
        val bitmap = picture(1f)
        for (tag in listOf("password", "qr", "code")) all(bitmap, tag, 1f, android.graphics.Color.BLACK)
        all(bitmap, "frame", 1f, android.graphics.Color.RED)
        // The plain words are drawn (white and the text's ink), never painted over.
        plainIsDrawn(bitmap, 1f)
    }

    @Test
    fun aSmallerPictureIsBlankedInTheSamePlaces() {
        screen()
        val bitmap = picture(0.5f)
        for (tag in listOf("password", "qr", "code")) all(bitmap, tag, 0.5f, android.graphics.Color.BLACK)
        all(bitmap, "frame", 0.5f, android.graphics.Color.RED)
        plainIsDrawn(bitmap, 0.5f)
    }
}
