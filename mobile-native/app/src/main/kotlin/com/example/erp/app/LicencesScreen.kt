package com.example.erp.app

import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** The notices file the build bundles (mobile-native/THIRD-PARTY-NOTICES.md, copied by the build's copyNotices task). */
const val NOTICES_ASSET = "THIRD-PARTY-NOTICES.md"

/** One block of the notices: a heading ([heading] = its level, 1 to 6), a fenced block ([code], word for word) or a paragraph. */
data class NoticePart(val text: String, val heading: Int = 0, val code: Boolean = false)

/** The notices as blocks, so a long file scrolls without drawing all of it at once. */
fun noticeParts(context: Context): List<NoticePart> =
    runCatching { context.assets.open(NOTICES_ASSET).bufferedReader().use { it.readText() } }.getOrNull()?.let(::parseNotices)
        ?: listOf(NoticePart("The notices are missing from this build. They are in THIRD-PARTY-NOTICES.md of the app's source."))

/**
 * The Markdown of the notices into blocks (walk F17: no raw `#`, `**` or backticks on screen): `#` lines are headings,
 * text between ``` fences is kept word for word, the rest is split into paragraphs at blank lines. No library.
 */
fun parseNotices(text: String): List<NoticePart> {
    val out = mutableListOf<NoticePart>()
    val block = StringBuilder()
    var fence = false
    fun flush() {
        val part = block.toString().trim('\n')
        block.clear()
        if (part.isNotBlank()) out += NoticePart(part, code = fence)
    }
    for (line in text.lines()) {
        val level = line.takeWhile { it == '#' }.length
        when {
            line.trimStart().startsWith("```") -> { flush(); fence = !fence }
            fence -> if (line.isBlank()) flush() else block.append(line).append('\n')
            level in 1..6 && line.getOrNull(level) == ' ' -> { flush(); out += NoticePart(line.drop(level).trim(), heading = level) }
            line.isBlank() -> flush()
            else -> block.append(line).append('\n')
        }
    }
    flush()
    return out
}

private val INLINE = Regex("""\*\*(.+?)\*\*|`([^`]+)`""")

/** A paragraph's `**bold**` and `code` as text styles, their marks taken away. */
fun inlineStyles(text: String): AnnotatedString = buildAnnotatedString {
    var at = 0
    for (match in INLINE.findAll(text)) {
        append(text, at, match.range.first)
        val (bold, code) = match.destructured
        if (bold.isNotEmpty()) withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(bold) }
        else withStyle(SpanStyle(fontFamily = FontFamily.Monospace)) { append(code) }
        at = match.range.last + 1
    }
    append(text, at, text.length)
}

/**
 * Licences: the open-source licences and notices of everything in this app, word for word. Headings, bold and code of
 * the notices' Markdown are shown as text styles; the licence files themselves in a fixed-width font, as they are
 * written. The app's own code is AGPL-3.0-or-later; the libraries, the code ported from OpenCV and the face add-on's
 * files keep theirs. The file is 4.5 MB, so it is read and split away from the main thread (the IO dispatcher).
 */
@Composable
fun LicencesScreen() {
    val context = LocalContext.current
    val parts by produceState<List<NoticePart>?>(null) { value = withContext(Dispatchers.IO) { noticeParts(context) } }
    LazyColumn(
        Modifier.fillMaxSize(),
        contentPadding = PaddingValues(Look.Gap),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item { Text("Licences", style = MaterialTheme.typography.headlineMedium, color = Look.Ink) }
        item {
            Text(
                "This app is free software (AGPL-3.0 or later). It is built with the open-source work below, each under its own licence; their notices follow, word for word.",
                Modifier.widthIn(max = 640.dp), style = MaterialTheme.typography.bodyLarge, color = Look.Ink,
            )
        }
        val shown = parts
        if (shown == null) {
            item { Text("Loading the licences…", style = MaterialTheme.typography.bodyLarge, color = Look.Muted) }
        } else {
            items(shown) { part ->
                val modifier = Modifier.widthIn(max = 640.dp).padding(bottom = 2.dp)
                when {
                    part.heading == 1 -> Text(part.text, modifier, style = MaterialTheme.typography.headlineSmall, color = Look.Ink)
                    part.heading == 2 -> Text(part.text, modifier, style = MaterialTheme.typography.titleLarge, color = Look.Ink)
                    part.heading > 2 -> Text(part.text, modifier, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                    part.code -> Text(part.text, modifier, style = MaterialTheme.typography.bodyMedium, fontFamily = FontFamily.Monospace, color = Look.Ink)
                    else -> Text(inlineStyles(part.text), modifier, style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
                }
            }
        }
    }
}
