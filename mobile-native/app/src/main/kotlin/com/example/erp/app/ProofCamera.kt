package com.example.erp.app

import android.os.Handler
import android.os.Looper
import android.util.Size
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * The proof photo for finishing a task (cleanup 2.63a): the rear camera, no face check, one "Take the photo" button.
 * A full-screen dialog of its own that no screenshot or recent-apps picture shows, as every camera of the app. The
 * photo is taken in memory only (never a file, never the gallery), at most `photo_max_side_px` a side, and handed on
 * as a data URL; [onDone] gets it, or null on Back.
 */
@Composable
fun ProofCamera(onDone: (String?) -> Unit) = Dialog(
    onDismissRequest = { onDone(null) },
    properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false, securePolicy = SecureFlagPolicy.SecureOn),
) {
    CameraAllowed({ onDone(null) }) { ProofViewfinder(onDone) }
}

@Composable
private fun ProofViewfinder(onDone: (String?) -> Unit) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    var line by remember { mutableStateOf("Starting the camera.") }
    var ready by remember { mutableStateOf(false) }
    var taking by remember { mutableStateOf(false) }
    // False once the screen is left: a late photo then goes nowhere.
    val alive = remember { AtomicBoolean(true) }
    val main = remember { Handler(Looper.getMainLooper()) }
    val worker = remember { Executors.newSingleThreadExecutor() }
    val view = remember { PreviewView(context).apply { scaleType = PreviewView.ScaleType.FILL_CENTER } }
    val shot = remember {
        ImageCapture.Builder()
            .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
            // Sites and tunnels are often dark: the flash where the phone has one and the light asks for it.
            .setFlashMode(ImageCapture.FLASH_MODE_AUTO)
            .setResolutionSelector(ResolutionSelector.Builder().setResolutionStrategy(ResolutionStrategy(Size(PHOTO_SIDE, PHOTO_SIDE * 3 / 4), ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER)).build())
            .build()
    }
    DisposableEffect(Unit) {
        val future = ProcessCameraProvider.getInstance(context)
        future.addListener({
            if (!alive.get()) return@addListener
            val provider = runCatching { future.get() }.getOrElse {
                line = "The camera could not be opened."
                return@addListener
            }
            val preview = Preview.Builder().build().also { it.setSurfaceProvider(view.surfaceProvider) }
            try {
                provider.unbindAll()
                provider.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, preview, shot)
                ready = true
                line = "Point the camera at the finished work."
            } catch (e: IllegalArgumentException) {
                line = "This phone has no rear camera."
            } catch (e: IllegalStateException) {
                line = "The camera could not be opened."
            }
        }, ContextCompat.getMainExecutor(context))
        onDispose {
            alive.set(false)
            if (future.isDone) runCatching { future.get().unbindAll() }
            worker.shutdown()
        }
    }

    fun take() {
        if (!ready || taking) return
        taking = true
        line = "Taking the photo."
        shot.takePicture(worker, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                val photo = runCatching { dataUrl(upright(image)) }.getOrNull()
                image.close()
                main.post {
                    if (!alive.get()) return@post
                    taking = false
                    if (photo == null) line = "The photo could not be used. Take it again." else onDone(photo)
                }
            }

            override fun onError(exception: ImageCaptureException) {
                main.post {
                    if (!alive.get()) return@post
                    taking = false
                    line = "The photo could not be taken. Try again."
                }
            }
        })
    }

    Column(Modifier.fillMaxSize().padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Text("Photo of the work", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
            Box(Modifier.fillMaxWidth().aspectRatio(0.75f).semantics { contentDescription = "Camera" }) {
                AndroidView({ view }, Modifier.fillMaxSize())
            }
        }
        Status(if (ready) StatusKind.OK else StatusKind.WAIT, line)
        MainButton("Take the photo", ::take, enabled = ready && !taking)
        OutlineButton("Back", { onDone(null) })
    }
}
