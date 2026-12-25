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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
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
import com.example.erp.core.DriveGot
import com.example.erp.core.DriveView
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
    fun sweep(context: Context): Boolean = root(context).deleteRecursively() // P323: false when something could not be deleted

    /**
     * DF14: every opened file goes whenever the app locks, also while it is out of sight (the timer of B44), and at
     * every start, which begins locked. Collected by the activity for as long as it lives.
     */
    suspend fun sweepAtLock(context: Context) = snapshotFlow { Session.isOpen }.collect { open -> if (!open) sweep(context) }

    /** The lock came while a file was fetched into [folder], or the folder was swept: nothing of it may stay (DF14). */
    internal fun gone(folder: File): Boolean = !Session.isOpen || !folder.isDirectory

    /**
     * DF14: the file [fetch] brings into [folder] is handed on only while the app is open; however else [fetch] ends (a
     * refusal, the lock, an error, cancelled between two parts), it deletes the folder itself. A whole file that came
     * though its page was left (Back) is handed on here, and the caller deletes it. [sweepAtLock] alone is not enough: it
     * sweeps once, and a folder or a file made at that moment is missed. [gone] is asked after the last byte: while the
     * app is still open then, a later lock's sweep finds everything.
     *
     * What remains: a download or part already on its way that the sweep missed keeps its bytes, in private storage only,
     * until that transfer ends, reaches its limit (at most 30 minutes of running time, plus waiting), or the app next
     * starts. The same for a mail attachment (MailLink).
     */
    internal inline fun keptOnlyOpen(folder: File, fetch: () -> DriveGot<File>): DriveGot<File> {
        var stays = false
        try {
            val got = fetch()
            stays = got is DriveGot.Yes && !gone(folder)
            return if (got is DriveGot.Yes && !stays) DriveGot.No(DriveFiles.LOST) else got
        } finally {
            if (!stays) folder.deleteRecursively() // blocks and never suspends, so it runs when cancelled too
        }
    }

    /** The most pixels a picture is decoded to, and a PDF page drawn at (about 64 MB at 4 bytes a pixel). */
    const val MAX_PIXELS = 16_000_000L

    /** A new random folder for one file. */
    internal fun folder(root: File): File {
        val name = ByteArray(16).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }
        return File(root, name).also { it.mkdirs() }
    }
}

/** A picture, a PDF or text, inside the app (DF9, DF24): nothing leaves the app; the caller deletes the file when this closes. */
@Composable
internal fun InsideView(file: File, view: DriveView, maxSide: Int, charset: java.nio.charset.Charset = Charsets.UTF_8) {
    NoErrorPicture() // an opened file may be a payslip
    when (view) {
        DriveView.PDF -> PdfPages(file)
        DriveView.TEXT -> Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) { TextPages(file, charset) }
        else -> Picture(file, maxSide)
    }
}

/**
 * Text shown a page at a time ([DriveFiles.PAGE_CHARS]), "Show the rest" for the next: [page] gives page n (from 0)
 * and whether more follows; null: it could not be read. [onEnd] runs once the last page is shown.
 */
@Composable
internal fun TextPages(key: Any, onEnd: () -> Unit = {}, page: suspend (Int) -> Pair<String, Boolean>?) {
    var shown by remember(key) { mutableStateOf("") }
    var pages by remember(key) { mutableIntStateOf(0) }
    var more by remember(key) { mutableStateOf(true) }
    var failed by remember(key) { mutableStateOf(false) }
    LaunchedEffect(key, pages) {
        if (!more) return@LaunchedEffect
        val got = page(pages)
        if (got == null) failed = true else {
            shown += got.first
            more = got.second
            if (!more) onEnd()
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (shown.isNotEmpty()) Text(shown, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        when {
            failed -> RefusalNotice(DriveFiles.CANNOT_SHOW)
            more && shown.isEmpty() -> Status(StatusKind.WAIT, "Loading…")
            more -> OutlineButton("Show the rest", { pages++ })
        }
    }
}

/** A text file a page at a time (DF24, J36): read from the file each time in [charset], never whole in memory. */
@Composable
internal fun TextPages(file: File, charset: java.nio.charset.Charset, onEnd: () -> Unit = {}) =
    TextPages(file, onEnd) { n -> withContext(Dispatchers.IO) { textPage(file, n, charset) } }

/** Page [n] of [file] in [charset] and whether more follows; null when it cannot be read (deleted meanwhile). */
internal fun textPage(file: File, n: Int, charset: java.nio.charset.Charset = Charsets.UTF_8): Pair<String, Boolean>? = try {
    file.bufferedReader(charset).use { reader ->
        var skip = n.toLong() * DriveFiles.PAGE_CHARS
        while (skip > 0) {
            val gone = reader.skip(skip)
            if (gone <= 0) break
            skip -= gone
        }
        val buffer = CharArray(DriveFiles.PAGE_CHARS)
        var have = 0
        while (have < buffer.size) {
            val got = reader.read(buffer, have, buffer.size - have)
            if (got < 0) break
            have += got
        }
        String(buffer, 0, have) to (reader.read() >= 0)
    }
} catch (e: IOException) {
    null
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
    // R26: however large the picture, a scaled-down copy is decoded (Android samples it while reading the file).
    val pixels = bounds.outWidth.toLong() * bounds.outHeight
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
