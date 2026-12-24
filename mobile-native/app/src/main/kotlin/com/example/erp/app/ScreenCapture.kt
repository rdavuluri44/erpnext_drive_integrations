package com.example.erp.app

import android.app.Activity
import android.app.Application
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.view.TextureView
import android.view.View
import android.view.ViewGroup
import androidx.core.graphics.createBitmap
import java.io.ByteArrayOutputStream
import java.lang.ref.WeakReference
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * P331, the screen part of a phone report ([PhoneReports] is the log part). The owner and the MD, #225, 21 Dec 2026:
 * every screen, sensitive ones included, for the first 3 months after the app first connects to production; then this
 * part goes, by a recorded exception, not by code: delete this file and the two lines marked "screen part" in
 * PhoneReports.kt (tests/test_mobile_native.py pins that nothing else uses it).
 *
 * The screen is drawn from this app's own window's views into a picture: never a screen recording, never a question to
 * the person, never another app, the lock screen or the notifications. The window's secure flag is never touched (a
 * view drawn into our own picture does not need it off). A camera's picture shows only where its view is a TextureView
 * (the face trial's round window); a SurfaceView (the in-app camera's default) draws black.
 *
 * Always, with no switch (the owner, 10:38Z): the parts that work as keys ([KeyFields]: password and other hidden
 * fields, invitation links, the QR code reader, one-time codes) are painted over in black. Faces, bank screens and
 * everything else stay as they are.
 */
object ScreenCapture {
    private const val WIDTH = 720

    @Volatile private var shown: WeakReference<Activity>? = null

    /** Once per process: which of the app's screens is in front. */
    fun install(app: Application) = app.registerActivityLifecycleCallbacks(object : Application.ActivityLifecycleCallbacks {
        override fun onActivityResumed(activity: Activity) {
            shown = WeakReference(activity)
        }

        override fun onActivityPaused(activity: Activity) {
            if (shown?.get() === activity) shown = null
        }

        override fun onActivityCreated(activity: Activity, state: Bundle?) = Unit
        override fun onActivityStarted(activity: Activity) = Unit
        override fun onActivityStopped(activity: Activity) = Unit
        override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) = Unit
        override fun onActivityDestroyed(activity: Activity) = Unit
    })

    /** The screen now, drawn on the main thread (at most 3 s waited for). */
    fun capture(): PhoneReports.Shot {
        val screen = Crashes.screenNow
        val activity = shown?.get() ?: return PhoneReports.Shot(screen, null, PhoneReports.NOT_OPEN)
        if (Looper.myLooper() == Looper.getMainLooper()) return draw(activity, screen)
        var shot = PhoneReports.Shot(screen, null, PhoneReports.BUSY)
        val done = CountDownLatch(1)
        Handler(Looper.getMainLooper()).post {
            try {
                shot = draw(activity, screen)
            } finally {
                done.countDown()
            }
        }
        return if (done.await(3, TimeUnit.SECONDS)) shot else PhoneReports.Shot(screen, null, PhoneReports.BUSY)
    }

    private fun draw(activity: Activity, screen: String?): PhoneReports.Shot = try {
        val root = activity.window.decorView
        if (activity.isFinishing || root.width <= 0 || root.height <= 0) {
            PhoneReports.Shot(screen, null, PhoneReports.NOT_OPEN)
        } else {
            val bitmap = paint(root, minOf(1f, WIDTH / root.width.toFloat()))
            try {
                val out = ByteArrayOutputStream()
                bitmap.compress(Bitmap.CompressFormat.JPEG, 60, out)
                PhoneReports.Shot(screen, Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP), null)
            } finally {
                bitmap.recycle()
            }
        }
    } catch (e: Exception) {
        PhoneReports.Shot(screen, null, PhoneReports.FAILED)
    }

    /** [root] drawn at [scale]: its views, the TextureViews' frames, then every key part blanked. Main thread. */
    internal fun paint(root: View, scale: Float): Bitmap {
        val bitmap = createBitmap((root.width * scale).toInt().coerceAtLeast(1), (root.height * scale).toInt().coerceAtLeast(1))
        val canvas = Canvas(bitmap).apply { scale(scale, scale) }
        root.draw(canvas)
        textures(root, canvas)
        val black = Paint().apply { color = Color.BLACK }
        for (key in KeyFields.now()) canvas.drawRect(key.left, key.top, key.right, key.bottom, black)
        return bitmap
    }

    /** A TextureView draws nothing into a picture by itself: its last frame is put where it is on the screen. */
    private fun textures(view: View, canvas: Canvas) {
        if (view is TextureView && view.isAvailable) {
            val at = IntArray(2).also(view::getLocationInWindow)
            view.bitmap?.let { frame ->
                canvas.drawBitmap(frame, at[0].toFloat(), at[1].toFloat(), null)
                frame.recycle()
            }
        }
        if (view is ViewGroup) for (i in 0 until view.childCount) textures(view.getChildAt(i), canvas)
    }
}
