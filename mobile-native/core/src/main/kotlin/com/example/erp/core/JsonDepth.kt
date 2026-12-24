package com.example.erp.core

/**
 * b64 (L3): a JSON text nested deeper than [LIMIT] is refused before it is read. The phone's JSON reader, and the
 * app's walk over what it read, go one level deeper per bracket on the thread's stack, so a reply nested a few
 * thousand deep would crash the app (StackOverflowError) instead of being an unreadable answer. No real answer of
 * the server comes near the limit.
 *
 * | Case | Answer |
 * |:--|:--|
 * | D1 nested up to [LIMIT] | not too deep |
 * | D2 nested one past [LIMIT] (objects or lists) | too deep |
 * | D3 brackets inside a string, escaped quotes too | not counted |
 * | D4 a cut-off or broken text | only the depth is judged; the reader refuses the rest |
 */
object JsonDepth {
    const val LIMIT = 64

    fun tooDeep(text: String, limit: Int = LIMIT): Boolean {
        var depth = 0
        var inString = false
        var escaped = false
        for (c in text) {
            if (inString) {
                when {
                    escaped -> escaped = false
                    c == '\\' -> escaped = true
                    c == '"' -> inString = false
                }
                continue
            }
            when (c) {
                '"' -> inString = true
                '{', '[' -> if (++depth > limit) return true
                '}', ']' -> depth--
            }
        }
        return false
    }
}
