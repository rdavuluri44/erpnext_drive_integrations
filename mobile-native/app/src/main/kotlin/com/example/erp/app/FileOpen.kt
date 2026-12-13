package com.example.erp.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color as AndroidColor
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.unit.dp
import androidx.core.graphics.createBitmap
import com.example.erp.core.DriveFiles
import java.io.File
import java.io.IOException
import java.security.SecureRandom
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Where a project file opened on the phone lives, for the few minutes it is used (Drive plan section 4; core
 * DriveFiles DF9 to DF15): `filesDir/drive-open/<16 random bytes>/<clean name>`, the app's private storage (no backup,
 * no other app; the FileProvider hands one file at a time, read only). Deleted on return from the viewer or the other
 * app, at lock, at every start and in every wipe. Nothing is kept for later.
 */
object DriveOpen {
    const val FOLDER = "drive-open"

    /** The FileProvider's name (the manifest's `${applicationId}.files`); its paths file names only [FOLDER]. */
    fun authority(context: Context) = context.packageName + ".files"

    fun root(context: Context) = File(context.filesDir, FOLDER)

    /** DF14, DF15: every opened file goes (start, lock, sign-out, another person, key erase). */
    fun sweep(context: Context) {
        root(context).deleteRecursively()
    }

    /**
     * DF14: every opened file goes whenever the app locks, also while it is out of sight (the timer of B44), and at
     * every start, which begins locked. Collected by the activity for as long as it lives.
     */
    suspend fun sweepAtLock(context: Context) = snapshotFlow { Session.isOpen }.collect { open -> if (!open) sweep(context) }

    /** The most pixels a picture is decoded to, and a PDF page drawn at (about 64 MB at 4 bytes a pixel). */
    const val MAX_PIXELS = 16_000_000L

    /** A picture larger than this (its own pixels, before any scaling) is not shown: "Open it on a computer". */
    const val MAX_SOURCE_PIXELS = 200_000_000L

    /** A new random folder for one file. */
    internal fun folder(root: File): File {
        val name = ByteArray(16).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }
        return File(root, name).also { it.mkdirs() }
    }
}

/** A picture or a PDF, inside the app (DF9): nothing leaves the app; the caller deletes the file when this closes. */
@Composable
internal fun InsideView(file: File, pdf: Boolean, maxSide: Int) {
    if (pdf) PdfPages(file) else Picture(file, maxSide)
}

@Composable
private fun Picture(file: File, maxSide: Int) {
    val shown by produceState<Shown<ImageBitmap>>(Shown.Wait, file) { value = withContext(Dispatchers.IO) { picture(file, maxSide)?.let { Shown.Got(it.asImageBitmap()) } ?: Shown.Failed } }
    when (val now = shown) {
        Shown.Wait -> Status(StatusKind.WAIT, "Loading…")
        Shown.Failed -> RefusalNotice(DriveFiles.CANNOT_SHOW)
        is Shown.Got -> Image(now.value, contentDescription = file.name, Modifier.fillMaxWidth().verticalScroll(rememberScrollState()), contentScale = ContentScale.FillWidth)
    }
}

private sealed interface Shown<out T> {
    data object Wait : Shown<Nothing>
    data object Failed : Shown<Nothing>
    data class Got<T>(val value: T) : Shown<T>
}

/** The picture at most [maxSide] on its long side (the photo setting x 2), or null when it is no picture Android reads. */
internal fun picture(file: File, maxSide: Int): Bitmap? {
    // Read from the file both times (never whole into memory); each read closes it, so nothing holds it on Close.
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(file.path, bounds)
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
    val pixels = bounds.outWidth.toLong() * bounds.outHeight
    if (pixels > DriveOpen.MAX_SOURCE_PIXELS) return null
    var sample = 1
    while (maxOf(bounds.outWidth, bounds.outHeight) / sample > maxSide || pixels / (sample.toLong() * sample) > DriveOpen.MAX_PIXELS) sample *= 2
    return BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = sample })
}

/** Android's own PDF reader (no library): each page drawn when it comes into sight, one at a time. */
@Composable
private fun PdfPages(file: File) {
    val renderer = remember(file) { openPdf(file) }
    DisposableEffect(renderer) { onDispose { renderer?.let { synchronized(it) { it.close() } } } }
    if (renderer == null) return RefusalNotice(DriveFiles.CANNOT_SHOW)
    val width = LocalWindowInfo.current.containerSize.width.coerceIn(320, 2048)
    val pages = renderer.pageCount
    LazyColumn(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        items(pages) { index ->
            val page by produceState<Shown<ImageBitmap>>(Shown.Wait, index) { value = withContext(Dispatchers.IO) { page(renderer, index, width)?.let { Shown.Got(it.asImageBitmap()) } ?: Shown.Failed } }
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Page ${index + 1} of $pages", style = MaterialTheme.typography.labelMedium, color = Look.Muted)
                when (val now = page) {
                    Shown.Wait -> Status(StatusKind.WAIT, "Loading…", Modifier.heightIn(min = 120.dp))
                    Shown.Failed -> RefusalNotice(DriveFiles.CANNOT_SHOW)
                    // A page is drawn on white paper (the bitmap) in every look, so its own black text stays readable.
                    is Shown.Got -> Image(now.value, contentDescription = "Page ${index + 1} of $pages", Modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth)
                }
            }
        }
    }
}

/** Null: not a PDF Android reads (damaged, or locked with a password). */
private fun openPdf(file: File): PdfRenderer? {
    val descriptor = try {
        ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
    } catch (e: IOException) {
        return null
    }
    return try {
        PdfRenderer(descriptor)
    } catch (e: IOException) {
        descriptor.close()
        null
    } catch (e: SecurityException) {
        descriptor.close() // a PDF with a password
        null
    }
}

/** One page [width] pixels wide; null when it cannot be drawn (the viewer closed meanwhile, a damaged page). */
private fun page(renderer: PdfRenderer, index: Int, width: Int): Bitmap? = synchronized(renderer) {
    try {
        renderer.openPage(index).use { page ->
            // At most 4 widths tall and at most MAX_PIXELS in all, whatever shape the page has.
            val tallest = minOf(4L * width, DriveOpen.MAX_PIXELS / width).toInt()
            val height = (width.toLong() * page.height / page.width.coerceAtLeast(1)).coerceIn(1L, tallest.toLong()).toInt()
            createBitmap(width, height).also {
                it.eraseColor(AndroidColor.WHITE)
                page.render(it, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
            }
        }
    } catch (e: IllegalStateException) {
        null // closed, or another page still open
    } catch (e: IllegalArgumentException) {
        null
    }
}
