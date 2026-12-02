package com.example.erp.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.location.LocationManager
import android.net.Uri
import android.os.CancellationSignal
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.util.Base64
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.core.location.LocationCompat
import androidx.core.location.LocationManagerCompat
import com.example.erp.core.NoPlace
import com.example.erp.core.PlaceRead
import java.io.ByteArrayOutputStream
import java.io.File
import java.time.LocalDateTime
import kotlin.concurrent.thread

/** Where the phone is and a fresh photo, as the attendance screens ask for them; [settings] opens the phone's location settings. */
class PhoneSenses(val place: PlaceReader, val photo: PhotoTaker, val settings: () -> Unit)

/** One question at a time waits for the phone's answer (a permission, the camera); a second waits for nothing. */
private class Waiting<T> {
    var done: ((T) -> Unit)? = null
}

/**
 * The phone's own location service and camera:
 * - the place: precise location while the app is in use, asked for when first needed; one fresh fix from the
 *   satellites (or the network where they are off), never a stored one, within [FIX_MS]; the phone's own "made up"
 *   mark; the time of the fix itself;
 * - the photo: the phone's camera app takes it into this app's private cache (never the gallery); it is turned
 *   upright, made smaller, handed on as a data URL and the file deleted at once. The front camera is asked for a
 *   selfie; a camera app that ignores the wish opens its last camera, and the person turns it.
 *   ponytail: the camera app's photo is not proven to be from the camera; the in-app camera (face plan, piece F-1)
 *   replaces it.
 */
@Composable
fun rememberPhoneSenses(): PhoneSenses {
    val context = LocalContext.current.applicationContext
    val placeWaits = remember { Waiting<PlaceRead>() }
    val photoWaits = remember { Waiting<String?>() }
    val camera = remember { Camera() }
    val askPlace = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        val done = placeWaits.done ?: return@rememberLauncherForActivityResult
        placeWaits.done = null
        if (granted[Manifest.permission.ACCESS_FINE_LOCATION] == true) readPlace(context, done) else done(PlaceRead.Missing(NoPlace.PERMISSION_REFUSED))
    }
    val takePhoto = rememberLauncherForActivityResult(camera) { taken ->
        val file = photoFile(context)
        // The screen that asked may be gone (the phone ended the app while the camera was open): the photo goes anyway.
        val done = photoWaits.done ?: run {
            file.delete()
            return@rememberLauncherForActivityResult
        }
        photoWaits.done = null
        // Decoding a camera photo takes a moment: off the main thread, the answer back on it.
        thread {
            val photo = if (taken) runCatching { dataUrl(file) }.getOrNull() else null
            file.delete()
            Handler(Looper.getMainLooper()).post { done(photo) }
        }
    }
    return remember {
        PhoneSenses(
            place = PlaceReader { done ->
                if (ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED) {
                    readPlace(context, done)
                } else if (placeWaits.done == null) {
                    placeWaits.done = done
                    askPlace.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
                }
            },
            photo = PhotoTaker { selfie, done ->
                if (photoWaits.done != null) return@PhotoTaker
                val file = photoFile(context).apply { parentFile?.mkdirs(); delete() }
                val uri: Uri = FileProvider.getUriForFile(context, context.packageName + PHOTO_AUTHORITY, file)
                camera.front = selfie
                photoWaits.done = done
                try {
                    takePhoto.launch(uri)
                } catch (e: ActivityNotFoundException) {
                    photoWaits.done = null
                    done(null) // no camera app on this phone
                }
            },
            // Not allowed: the app's own page, where precise location is switched on; otherwise the phone's location switch.
            settings = {
                val allowed = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
                val page = if (allowed) Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)
                else Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))
                context.startActivity(page.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            },
        )
    }
}

/** The phone's camera app, asked for the front camera for a selfie (the extras are the ones camera apps read). */
private class Camera : ActivityResultContracts.TakePicture() {
    var front = false

    override fun createIntent(context: Context, input: Uri): Intent = super.createIntent(context, input).apply {
        if (front) {
            putExtra("android.intent.extras.CAMERA_FACING", 1)
            putExtra("android.intent.extras.LENS_FACING_FRONT", 1)
            putExtra("android.intent.extra.USE_FRONT_CAMERA", true)
        }
    }
}

private const val PHOTO_AUTHORITY = ".photos"

/** A fix must come within this time, or the place is "none in time" (a technical limit, not a setting). */
private const val FIX_MS = 20_000L

/** The longest side of a photo that is sent; well within the server's 3 MB. */
private const val PHOTO_SIDE = 1600

/** Where the camera app writes the one photo being taken; the folder the FileProvider shares (res/xml/photo_paths.xml). */
private fun photoFile(context: Context) = File(File(context.cacheDir, "photos"), "attendance.jpg")

/** At the app's start and at sign-out: a photo left behind (the app ended while the camera was open) goes. */
internal fun forgetPhotos(context: Context) {
    File(context.applicationContext.cacheDir, "photos").deleteRecursively()
}

@SuppressLint("MissingPermission") // asked for just before; a refused permission never reaches here
private fun readPlace(context: Context, done: (PlaceRead) -> Unit) {
    val manager = context.getSystemService(LocationManager::class.java)
    if (manager == null || !LocationManagerCompat.isLocationEnabled(manager)) return done(PlaceRead.Missing(NoPlace.LOCATION_OFF))
    val provider = listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER).firstOrNull { manager.isProviderEnabled(it) }
        ?: return done(PlaceRead.Missing(NoPlace.LOCATION_OFF))
    val main = Handler(Looper.getMainLooper())
    val cancel = CancellationSignal()
    var answered = false
    fun answer(read: PlaceRead) {
        if (answered) return
        answered = true
        done(read)
    }
    main.postDelayed({ cancel.cancel(); answer(PlaceRead.Missing(NoPlace.NO_FIX)) }, FIX_MS)
    LocationManagerCompat.getCurrentLocation(manager, provider, cancel, ContextCompat.getMainExecutor(context)) { location ->
        answer(
            if (location == null) PlaceRead.Missing(NoPlace.NO_FIX)
            // A fix without an accuracy is never taken as exact: the rules then read it as too inexact.
            // The time of the fix itself, not of the answer: the phone may hand on a fix a few seconds old.
            else PlaceRead.Fix(
                location.latitude, location.longitude, if (location.hasAccuracy()) location.accuracy.toDouble() else UNKNOWN_ACCURACY_M,
                LocalDateTime.now().minusNanos(maxOf(0L, SystemClock.elapsedRealtimeNanos() - location.elapsedRealtimeNanos)), LocationCompat.isMock(location),
            ),
        )
    }
}

private const val UNKNOWN_ACCURACY_M = 100_000.0

/** The photo upright, its longest side at most [PHOTO_SIDE], as `data:image/jpeg;base64,...`. Nothing else of the file goes. */
// The platform's ExifInterface: the faults lint warns of were fixed in Android 7, below this app's 9, so no extra library.
@SuppressLint("ExifInterface")
private fun dataUrl(file: File): String? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(file.path, bounds)
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
    var sample = 1
    while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= PHOTO_SIDE) sample *= 2
    val decoded = BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = sample }) ?: return null
    val exif = android.media.ExifInterface(file.path)
    val turn = when (exif.getAttributeInt(android.media.ExifInterface.TAG_ORIENTATION, android.media.ExifInterface.ORIENTATION_NORMAL)) {
        android.media.ExifInterface.ORIENTATION_ROTATE_90 -> 90f
        android.media.ExifInterface.ORIENTATION_ROTATE_180 -> 180f
        android.media.ExifInterface.ORIENTATION_ROTATE_270 -> 270f
        else -> 0f
    }
    val scale = minOf(1f, PHOTO_SIDE.toFloat() / maxOf(decoded.width, decoded.height))
    val matrix = Matrix().apply { postRotate(turn); postScale(scale, scale) }
    val upright = Bitmap.createBitmap(decoded, 0, 0, decoded.width, decoded.height, matrix, true)
    val out = ByteArrayOutputStream()
    upright.compress(Bitmap.CompressFormat.JPEG, 85, out)
    return "data:image/jpeg;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
}
