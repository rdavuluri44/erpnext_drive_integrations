package com.example.erp.app

import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import java.util.concurrent.ConcurrentHashMap

/**
 * P331 (the owner, #225, 21 Dec 2026, 10:38Z): the parts of a screen that work as keys (a password or other hidden
 * field, an invitation link, a QR code reader, a one-time code) are marked here by the screen itself, never found by
 * their words, and the screen part of a phone report ([ScreenCapture]) blanks them in every picture. Only a marker:
 * nothing is changed on the screen. tests/test_mobile_native.py pins every such field to carry [keyField].
 */
object KeyFields {
    private val shown = ConcurrentHashMap<Any, Rect>()

    /** Where each marked part is now, in window pixels. */
    fun now(): List<Rect> = shown.values.toList()

    internal fun at(key: Any, where: Rect) {
        shown[key] = where
    }

    internal fun forget(key: Any) {
        shown.remove(key)
    }
}

/** Marks this part as one that works as a key: it is blanked in a phone report's picture. */
fun Modifier.keyField(): Modifier = composed {
    val key = remember { Any() }
    DisposableEffect(key) { onDispose { KeyFields.forget(key) } }
    onGloballyPositioned { KeyFields.at(key, it.boundsInWindow()) }
}
